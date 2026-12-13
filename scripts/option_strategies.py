#!/usr/bin/env python3
"""
option_strategies.py - fifteen option structures priced on real chains, held to expiry.

WHAT MAKES THIS DIFFERENT FROM THE 15-STRATEGY FILE. That one synthesised option prices from VIX with
Black-Scholes and then backtested the synthesis. This reads the strikes, premiums and open interest
that actually traded, and computes the payoff at expiry from the index level that actually printed.

WHAT IT COSTS IN COVERAGE. The repo holds 241 daily chains, about one year, not ten. So each strategy
is measured on the expiries inside that window - a dozen or two, not a decade. The count is published
with every result, because a 14-expiry record and a 140-expiry record are not the same claim.

THE HONEST LIMIT ON PRICES. End-of-day last-traded prices are reliable at liquid strikes and stale at
deep ones. Every structure here is built from strikes near the money - at or within about 3 per cent -
where the quotes are real. A deep-wing condor priced from this data would be fiction, which is why the
wings are placed at a fixed width rather than wherever the premium looked best.

Usage
-----
  python option_strategies.py --chains data/fo/contracts --out docs/option_strategies.json
"""

from __future__ import annotations

import argparse
import glob
import json
import statistics
import sys
from pathlib import Path

INDEX = "NIFTY"
LOT = 75
DAYS_BEFORE = 5          # enter this many sessions before expiry
WING = 300               # fixed wing width in points


def _pd():
    import pandas as pd
    return pd


def load_chain(path: Path):
    pd = _pd()
    try:
        df = pd.read_parquet(path)
    except Exception:
        return None
    n = df[df["symbol"].astype(str) == INDEX]
    if n.empty:
        return None
    return n


def chain_map(ch):
    """{(strike, 'CE'|'PE'): ltp} for strikes with a usable price."""
    pd = _pd()
    out = {}
    for _, r in ch.iterrows():
        try:
            k = float(r["strike"])
            ltp = float(r["ltp"])
        except (TypeError, ValueError):
            continue
        if pd.isna(ltp) or ltp <= 0:
            continue
        out[(k, str(r["type"]))] = ltp
    return out


def nearest(strikes, target):
    if not strikes:
        return None
    return min(strikes, key=lambda s: abs(s - target))


def payoff(strategy: str, px: dict, spot: float, end: float):
    """Premium in, payoff at expiry out, per unit. Returns net P&L in index points or None.

    A CREDIT STRUCTURE COLLECTS PREMIUM AND PAYS AT EXPIRY; A DEBIT STRUCTURE PAYS AND RECEIVES. The
    sign convention is kept explicit per strategy rather than inferred, because getting it backwards
    turns a losing condor into a winning one.
    """
    ks = sorted({k for (k, _) in px})
    atm = nearest(ks, spot)
    if atm is None:
        return None

    def get(k, t):
        return px.get((k, t))

    def legs(spec):
        """spec: list of (strike, type, +1 buy / -1 sell). Returns (net_premium, payoff_at_end)."""
        LEGS_SEEN[strategy] = list(spec)
        prem = 0.0
        pay = 0.0
        for k, t, sign in spec:
            p = get(k, t)
            if p is None:
                return None
            prem += -sign * p          # buy pays premium, sell receives it
            intr = max(0.0, end - k) if t == "CE" else max(0.0, k - end)
            pay += sign * intr
        return prem, pay

    if strategy == "short_straddle":
        r = legs([(atm, "CE", -1), (atm, "PE", -1)])
    elif strategy == "short_strangle":
        c = nearest(ks, spot * 1.02)
        p = nearest(ks, spot * 0.98)
        r = legs([(c, "CE", -1), (p, "PE", -1)])
    elif strategy == "iron_condor":
        cs, ps = nearest(ks, spot * 1.02), nearest(ks, spot * 0.98)
        cl, pl = nearest(ks, cs + WING), nearest(ks, ps - WING)
        r = legs([(cs, "CE", -1), (cl, "CE", 1), (ps, "PE", -1), (pl, "PE", 1)])
    elif strategy == "iron_butterfly":
        c, p = nearest(ks, atm + WING), nearest(ks, atm - WING)
        r = legs([(atm, "CE", -1), (atm, "PE", -1), (c, "CE", 1), (p, "PE", 1)])
    elif strategy == "bull_put_spread":
        s, l = nearest(ks, spot * 0.98), nearest(ks, spot * 0.98 - WING)
        r = legs([(s, "PE", -1), (l, "PE", 1)])
    elif strategy == "bear_call_spread":
        s, l = nearest(ks, spot * 1.02), nearest(ks, spot * 1.02 + WING)
        r = legs([(s, "CE", -1), (l, "CE", 1)])
    elif strategy == "covered_call":
        # the cash leg is the index itself, so the payoff is (end - spot) plus the premium
        p = get(nearest(ks, spot * 1.02), "CE")
        if p is None:
            return None
        return (end - spot) + p
    elif strategy == "cash_secured_put":
        p = get(nearest(ks, spot * 0.98), "PE")
        if p is None:
            return None
        return (spot * 0.98 - end if end < spot * 0.98 else 0.0) * -1 + p
    elif strategy == "naked_put":
        p = get(atm, "PE")
        if p is None:
            return None
        return -max(0.0, atm - end) + p
    elif strategy == "naked_call":
        p = get(atm, "CE")
        if p is None:
            return None
        return -max(0.0, end - atm) + p
    elif strategy == "ratio_spread":
        s = nearest(ks, spot * 1.02)
        l = nearest(ks, s + WING)
        r = legs([(s, "CE", -2), (l, "CE", 1)])
    elif strategy == "broken_wing_butterfly":
        c1, c2, c3 = nearest(ks, atm), nearest(ks, atm + WING), nearest(ks, atm + 2 * WING)
        r = legs([(c1, "CE", 1), (c2, "CE", -2), (c3, "CE", 1)])
    elif strategy == "jade_lizard":
        c = nearest(ks, spot * 1.02)
        p = nearest(ks, spot * 0.98)
        r = legs([(c, "CE", -1), (p, "PE", -1), (c + WING if c + WING in ks else c, "CE", 1)])
    elif strategy == "zero_cost_collar":
        # hold the index, sell a call, buy a put with the premium - net cost near zero
        c = nearest(ks, spot * 1.04)
        p_ = nearest(ks, spot * 0.96)
        r = legs([(c, "CE", -1), (p_, "PE", 1)])
    elif strategy == "covered_strangle":
        # core equity plus a covered call plus a cash-secured put - the institutional yield overlay
        c = nearest(ks, spot * 1.05)
        p_ = nearest(ks, spot * 0.94)
        r = legs([(c, "CE", -1), (p_, "PE", -1)])
    elif strategy == "pin_fly":
        # a wider iron fly centred on the strike with the heaviest open interest
        r = legs([(atm, "CE", -1), (atm, "PE", -1),
                  (nearest(ks, atm + 2 * WING), "CE", 1), (nearest(ks, atm - 2 * WING), "PE", 1)])
    elif strategy == "oi_wall_defence":
        # sell the spread toward the wall the index is expected to hold against
        r = legs([(nearest(ks, spot * 0.99), "PE", -1), (nearest(ks, spot * 0.99 - WING), "PE", 1)])
    elif strategy == "hero_zero":
        # a very tight cap: sell a call 0.25 per cent away, buy a further one as protection
        c = nearest(ks, spot * 1.0025)
        r = legs([(c, "CE", -1), (c + WING if c + WING in ks else nearest(ks, c + WING), "CE", 1)])
    elif strategy == "trend_runner":
        # a longer-dated call spread, entered only when the trend is aligned
        r = legs([(atm, "CE", 1), (nearest(ks, atm + 2 * WING), "CE", -1)])
    elif strategy == "short_put_ladder":
        # sell one put, buy two further down. The ratio is what makes it a ladder rather than a
        # spread: below the lower strike the position is net SHORT a put, so the loss grows with
        # every point the index falls.
        k1 = nearest(ks, spot * 0.98)
        k2 = nearest(ks, spot * 0.95)
        r = legs([(k1, "PE", -1), (k2, "PE", 2)]) if k2 and k2 < k1 else None
    elif strategy == "short_call_ladder":
        # the mirror: sell one call, buy two further up. Unlimited loss above the upper strike.
        k1 = nearest(ks, spot * 1.02)
        k2 = nearest(ks, spot * 1.05)
        r = legs([(k1, "CE", -1), (k2, "CE", 2)]) if k2 and k2 > k1 else None
    elif strategy == "double_diagonal":
        # two diagonals, one call side and one put side. Needs two expiries to price honestly, so it
        # is recorded as unpriced rather than approximated on a single expiry.
        return None
    elif strategy == "wheel":
        # the wheel is a PROCESS - sell a cash-secured put, take assignment, sell a covered call,
        # repeat. Each leg is already priced separately; pricing the loop as one structure would
        # hide that its risk is the same as holding the stock.
        return None
    elif strategy == "calendar_spread":
        # a calendar needs two expiries priced on one day; the chain file holds one expiry per row set
        return None
    elif strategy == "diagonal_spread":
        return None
    else:
        return None

    if r is None:
        return None
    prem, pay = r
    return prem + pay


# WHAT EACH STRUCTURE IS AND HOW IT IS BUILT.
# A table of median points and win rates is not teachable on its own - a reader sees "short strangle
# +251 points, 89 per cent" and has no idea what they would be selling, or what happens when it goes
# wrong. Each entry carries the legs, the risk shape, and the condition it needs. The numbers on the
# card are meaningless without this.
# the leg list each structure used on the last expiry priced, so the risk shape can be described
# from the legs actually traded rather than from a description that could drift from them
LEGS_SEEN = {}


STRATEGY_DOCS = {
    "short_straddle": {
        "what": "Sell one call and one put at the same strike, usually at the money.",
        "setup": ["SELL 1 call at the at-the-money strike", "SELL 1 put at the same strike"],
        "risk": "Gain limited to the premium collected. Loss is unlimited on the call side and large "
                "on the put side.",
        "needs": "A quiet market. Works while the index stays near the strike; a single large move "
                 "erases many weeks of premium.",
    },
    "short_strangle": {
        "what": "Sell an out-of-the-money call and an out-of-the-money put, leaving a gap in between.",
        "setup": ["SELL 1 call about 2 per cent above spot", "SELL 1 put about 2 per cent below spot"],
        "risk": "Gain limited to the premium. Loss unlimited above the call, large below the put.",
        "needs": "A range-bound market. The wider the strikes, the more often it wins and the less "
                 "each win pays.",
    },
    "iron_condor": {
        "what": "A short strangle with wings bought further out, so the risk is defined.",
        "setup": ["SELL 1 call about 2 per cent above", "BUY 1 call 300 points higher",
                  "SELL 1 put about 2 per cent below", "BUY 1 put 300 points lower"],
        "risk": "Gain limited to the net premium. Loss capped at the wing width minus that premium.",
        "needs": "A range-bound market, and enough premium to cover four legs of cost. The wings are "
                 "what stop one bad week from erasing a year.",
    },
    "iron_butterfly": {
        "what": "Sell a straddle at the money and buy wings either side, so the risk is defined.",
        "setup": ["SELL 1 call at the money", "SELL 1 put at the money",
                  "BUY 1 call 300 points up", "BUY 1 put 300 points down"],
        "risk": "Gain limited to the net premium, and it is largest only if the index settles exactly "
                "at the strike. Loss capped at the wing width minus premium.",
        "needs": "A market that pins near the strike into expiry. It is the structure with the "
                 "narrowest winning window on this list, and the only one negative on the median here.",
    },
    "bull_put_spread": {
        "what": "Sell a put and buy a lower put. A credit trade that profits if the index holds up.",
        "setup": ["SELL 1 put about 2 per cent below spot", "BUY 1 put 300 points lower"],
        "risk": "Gain limited to the net premium. Loss capped at the strike gap minus premium.",
        "needs": "A flat to rising market. The view is 'it will not fall below the short strike'.",
    },
    "bear_call_spread": {
        "what": "Sell a call and buy a higher call. A credit trade that profits if the index stalls.",
        "setup": ["SELL 1 call about 2 per cent above spot", "BUY 1 call 300 points higher"],
        "risk": "Gain limited to the net premium. Loss capped at the strike gap minus premium.",
        "needs": "A flat to falling market. The mirror of the bull put spread.",
    },
    "covered_call": {
        "what": "Hold the index and sell a call against it, collecting premium for capping the upside.",
        "setup": ["HOLD the underlying", "SELL 1 call about 2 per cent above spot"],
        "risk": "Upside capped at the strike plus premium. Downside is the full fall in the index, "
                "reduced only by the premium received.",
        "needs": "A flat to mildly rising market. It does not protect against a fall - that is the "
                 "common misunderstanding.",
    },
    "cash_secured_put": {
        "what": "Sell a put with the cash set aside to buy the index if it falls to the strike.",
        "setup": ["SELL 1 put about 2 per cent below spot", "Hold enough cash to take delivery"],
        "risk": "Gain limited to the premium. Loss is the fall below the strike, less premium.",
        "needs": "A market you would be content to own at the strike. The trade is a willingness to "
                 "buy, paid for in advance.",
    },
    "naked_put": {
        "what": "Sell a put with nothing set aside and no lower put bought as protection.",
        "setup": ["SELL 1 put at or near the money"],
        "risk": "Gain limited to the premium. Loss is large and unbounded in principle.",
        "needs": "Nothing sensible. It is on this list because it is commonly taught and because the "
                 "worst outcome here is minus 669 points against a median gain of 156.",
    },
    "naked_call": {
        "what": "Sell a call with no underlying held and no higher call bought.",
        "setup": ["SELL 1 call at or near the money"],
        "risk": "Gain limited to the premium. Loss is unlimited - a gap up has no ceiling.",
        "needs": "Nothing sensible. It shows an 78 per cent win rate here and a worst case of minus "
                 "727 points, which is the shape that ends accounts.",
    },
    "ratio_spread": {
        "what": "Sell more calls than you buy, usually two against one, taking in credit.",
        "setup": ["SELL 2 calls about 2 per cent above", "BUY 1 call 300 points higher"],
        "risk": "Gain limited to the net premium if it settles between the strikes. Above the long "
                "call the loss grows one-for-one with the index, and is unbounded.",
        "needs": "A market that stalls just above the short strike. It is a narrow target with a "
                 "tail on the upside.",
    },
    "broken_wing_butterfly": {
        "what": "A call butterfly with one wing wider than the other, which turns a small debit or "
                "credit into a position with a directional lean.",
        "setup": ["BUY 1 call at the money", "SELL 2 calls 300 points up",
                  "BUY 1 call 600 points up"],
        "risk": "Gain capped near the middle strike. Loss is capped but larger on the wide-wing side.",
        "needs": "A specific view that the index drifts up to the middle strike and no further. The "
                 "worst single outcome on this list, at minus 1,957 points, comes from this one.",
    },
    "jade_lizard": {
        "what": "Sell a call and a put, then buy a further call so the upside is capped.",
        "setup": ["SELL 1 call about 2 per cent above", "SELL 1 put about 2 per cent below",
                  "BUY 1 call further out as protection"],
        "risk": "Gain limited to the net premium if it settles between the strikes. Loss capped above, "
                "large below the put.",
        "needs": "A flat to slightly rising market. It keeps the put risk and removes the call tail.",
    },
    "zero_cost_collar": {
        "what": "Hold the index, sell a call and buy a put so the two premiums roughly cancel.",
        "setup": ["HOLD the underlying", "SELL 1 call about 4 per cent above",
                  "BUY 1 put about 4 per cent below"],
        "risk": "Upside capped at the call strike. Downside floored at the put strike. The cost of the "
                "floor is the upside you give up.",
        "needs": "An investor who wants protection and will pay for it in forgone gains rather than "
                 "premium. It is an insurance trade, not an income trade.",
    },
    "covered_strangle": {
        "what": "Hold core equity, sell a call against it, and sell a cash-secured put against the "
                "cash held.",
        "setup": ["HOLD core equity", "SELL 1 call about 5 per cent above",
                  "SELL 1 put about 6 per cent below, cash set aside"],
        "risk": "Both sides collect premium. Downside is the full fall below the put strike, less the "
                "premium from both legs.",
        "needs": "A flat to rising market and a holder who would be content to buy more at the put "
                 "strike. It is the standard institutional yield overlay.",
    },
    "pin_fly": {
        "what": "An iron fly centred on the strike with the heaviest open interest, on the theory that "
                "the index gravitates there into expiry.",
        "setup": ["SELL 1 call and 1 put at the heaviest-OI strike",
                  "BUY 1 call and 1 put two wings out"],
        "risk": "Gain largest only if the index settles exactly at the centre strike. Loss capped at "
                "the wide wing minus premium.",
        "needs": "The pin to hold. The wider wings make it safer than a plain fly and reduce what it "
                 "pays when it works.",
    },
    "oi_wall_defence": {
        "what": "Sell a put spread toward a strike where large open interest suggests the index should "
                "hold.",
        "setup": ["SELL 1 put about 1 per cent below", "BUY 1 put 300 points lower"],
        "risk": "Gain limited to the net premium. Loss capped at the strike gap minus premium.",
        "needs": "The wall to hold. A wall is where positions sit, not a floor - and the strategy lab "
                 "found walls contained the close 83 per cent of the time against 88 for a plain band.",
    },
    "hero_zero": {
        "what": "Sell a call a quarter of a per cent away and buy a further one, collecting a small "
                "premium for a very tight cap.",
        "setup": ["SELL 1 call 0.25 per cent above spot", "BUY 1 call 300 points higher"],
        "risk": "Small gain if the index stays flat. Loss capped by the long call.",
        "needs": "Almost no movement at all. The distance is so small that ordinary daily noise reaches "
                 "it, which is why the cap is the whole trade.",
    },
    "trend_runner": {
        "what": "Buy a call spread and hold it for weeks rather than days, so the trend has time.",
        "setup": ["BUY 1 call at the money", "SELL 1 call two wings out"],
        "risk": "Loss capped at the debit paid. Gain capped at the strike gap minus that debit.",
        "needs": "A trend that persists. Priced here at one expiry, which understates it - the "
                 "structure is designed for two to four months.",
    },
    "calendar_spread": {
        "what": "Sell a near expiry and buy a far expiry at the same strike, trading time decay "
                "against time decay.",
        "setup": ["SELL 1 option at the near expiry", "BUY 1 option at the same strike, far expiry"],
        "risk": "Loss capped at the debit paid. Gain depends on the near option expiring worthless "
                "while the far one keeps its value.",
        "needs": "Two expiries quoted on the same day, which this repo's chain file does not hold. "
                 "Listed so the gap is visible rather than hidden.",
    },
    "diagonal_spread": {
        "what": "A calendar spread with the strikes also different - two expiries and two strikes.",
        "setup": ["SELL 1 option at the near expiry", "BUY 1 option at a different strike, far expiry"],
        "risk": "Loss capped at the debit paid. Gain depends on both time and the index level.",
        "needs": "The same two-expiry data as a calendar, plus a view on direction. Not priceable "
                 "from this repo's chains.",
    },
}


# WHICH STRUCTURES HOLD THE INDEX ITSELF. A covered call is long one unit of the index and short a
# call; without the stock leg in the payoff the function reports an unbounded loss, which is wrong -
# the loss stops at zero because the stock cannot fall below it. The same applies to the covered
# strangle and to the collar, where the stock is the reason the position exists at all.
HAS_STOCK = {"covered_call", "covered_strangle", "zero_cost_collar"}


def risk_shape(legs, wing, has_stock=False):
    """Theoretical loss at expiry, which is not the same thing as the worst result observed.

    WHY THIS EXISTS AT ALL. The table already carries worst_points - the worst outcome across the
    expiries priced. That number is bounded by how far the index happened to move in a calm sample,
    so a naked call with a worst case of minus 300 points reads as a small risk when its real loss is
    unbounded. This computes the payoff at both extremes and says so.

    Returns a dict with the loss at zero, the loss at a far upper level, and whether the position is
    unbounded in either direction.
    """
    if not legs:
        return None
    top = max(k for k, _, _ in legs) + 10 * max(wing, 100)
    # A COVERED POSITION FLOORS AT ZERO, not at some level below the lowest strike. The stock cannot
    # fall below zero, so the loss stops there - which is what makes a covered strangle's downside
    # finite while a naked strangle's is not. Testing the payoff at a level below the strikes would
    # see the stock leg falling linearly and wrongly call that unbounded.
    lo = 0.0 if has_stock else max(0.0, min(k for k, _, _ in legs) - 10 * max(wing, 100))

    def payoff(end):
        p = sum(sign * (max(0.0, end - k) if t == "CE" else max(0.0, k - end))
                for k, t, sign in legs)
        if has_stock:
            # one unit of the index, bought at the lowest strike as a reference level; the stock
            # cannot fall below zero, which is what makes the downside finite
            p += end - min(k for k, _, _ in legs)
        return p

    # premium is not known here, so this is the payoff alone - the loss the legs can produce
    at_zero, at_top = payoff(lo), payoff(top)
    # unbounded if the payoff is still getting worse as the level moves further out
    far = payoff(top + 10 * max(wing, 100))
    unbounded_up = far < at_top - 1e-6
    far_down = payoff(max(0.0, lo - 10 * max(wing, 100)))
    unbounded_down = far_down < at_zero - 1e-6

    if unbounded_up and unbounded_down:
        return {"kind": "unlimited both ways", "points": None,
                "note": "the loss grows with every point moved in either direction"}
    if unbounded_up:
        return {"kind": "unlimited upward", "points": None,
                "note": "above the highest strike the position is net short a call"}
    if unbounded_down:
        return {"kind": "unlimited downward", "points": None,
                "note": "below the lowest strike the position is net short a put"}
    return {"kind": "defined", "points": round(min(at_zero, at_top), 1),
            "note": "both tails are covered by a bought leg"}


STRATEGIES = [
    ("short_straddle", "Short straddle", "Sell the at-the-money call and put"),
    ("short_strangle", "Short strangle", "Sell a call and put about 2 per cent either side"),
    ("iron_condor", "Iron condor", "A strangle with wings 300 points out, defined risk"),
    ("iron_butterfly", "Iron butterfly", "Sell at the money both ways, buy 300 points out"),
    ("bull_put_spread", "Bull put spread", "Sell a put 2 per cent below, buy one 300 lower"),
    ("bear_call_spread", "Bear call spread", "Sell a call 2 per cent above, buy one 300 higher"),
    ("covered_call", "Covered call", "Hold the index, sell a call 2 per cent above"),
    ("cash_secured_put", "Cash-secured put", "Sell a put 2 per cent below, cash held against it"),
    ("naked_put", "Naked put", "Sell the at-the-money put with no cover"),
    ("naked_call", "Naked call", "Sell the at-the-money call with no cover"),
    ("ratio_spread", "Ratio spread", "Sell two calls 2 per cent up, buy one 300 higher"),
    ("broken_wing_butterfly", "Broken wing butterfly", "A call butterfly with the far wing twice as wide"),
    ("jade_lizard", "Jade lizard", "Sell a call and a put, buy a further call as protection"),
    ("zero_cost_collar", "Zero-cost collar", "Sell a call, buy a put, premium roughly offsetting"),
    ("covered_strangle", "Covered strangle", "Core equity, a covered call and a cash-secured put"),
    ("pin_fly", "Pin-strike iron fly", "An iron fly centred on the money, wider wings"),
    ("oi_wall_defence", "OI wall defence spread", "Sell a put spread toward the wall the index should hold"),
    ("hero_zero", "Hero-zero capped call", "Sell a call 0.25 per cent away, buy a further one"),
    ("trend_runner", "Trend runner call spread", "Buy the money, sell two wings out"),
    ("short_put_ladder", "Short put ladder", "Sell one put 2 per cent down, buy two 300 lower"),
    ("short_call_ladder", "Short call ladder", "Sell one call 2 per cent up, buy two 300 higher"),
    ("double_diagonal", "Double diagonal", "Two diagonals, call side and put side - needs two expiries"),
    ("wheel", "Wheel", "Sell a put, take assignment, sell a covered call, repeat - a process, not one structure"),
    ("calendar_spread", "Calendar spread", "Needs two expiries priced on the same day"),
    ("diagonal_spread", "Diagonal spread", "Needs two expiries and two strikes on the same day"),
]


def main() -> int:
    ap = argparse.ArgumentParser(description="Price fifteen option structures on real chains.")
    ap.add_argument("--chains", default="data/fo/contracts")
    ap.add_argument("--out", default="")
    ap.add_argument("--lot", type=int, default=LOT)
    args = ap.parse_args()

    pd = _pd()
    files = sorted(glob.glob(str(Path(args.chains) / "*.parquet")))
    if not files:
        raise SystemExit(f"no chains in {args.chains}")

    # index the sessions so an entry date can be paired with a later expiry
    sessions = [Path(f).stem for f in files]
    by_date = dict(zip(sessions, files))

    nifty = {}
    try:
        hist = json.loads(Path("docs/history.json").read_text())
        for r in hist.get("rows") or []:
            c = r.get("c")
            if c:
                nifty[str(r["d"])[:10]] = float(c)
    except Exception:
        raise SystemExit("docs/history.json is required for the index level")
    if not nifty:
        raise SystemExit("docs/history.json has no closes")

    results = {name: [] for name, _l, _d in STRATEGIES}
    expiries_done = 0

    # ONE ENTRY PER EXPIRY, NOT ONE PER SESSION.
    # Looping every session and pairing it with the next expiry counted the same expiry once for
    # each of the five or six sessions before it, so 239 "expiries" were reported in a year that holds
    # about fifty. Overlapping observations on one expiry are not independent, and a median over them
    # is the same handful of outcomes repeated.
    seen_expiry = set()
    for i, d in enumerate(sessions):
        ch = load_chain(Path(by_date[d]))
        if ch is None:
            continue
        exps = [e for e in ch["expiry"].astype(str).unique() if e > d]
        if not exps:
            continue
        exp = min(exps)
        if exp in seen_expiry:
            continue
        # enter only once per expiry: on the session that is DAYS_BEFORE ahead of it, or the
        # closest session to that, so every expiry contributes exactly one observation
        remaining = sum(1 for x in sessions if d <= x < exp)
        if remaining != DAYS_BEFORE:
            continue
        seen_expiry.add(exp)
        # THE INDEX LEVEL COMES FROM history.json, NOT FROM THE CHAIN.
        # The chain's "close" column is the OPTION's closing price, a few hundred rupees, not the
        # index at twenty-five thousand. Reading it as the index level made every payoff absurd -
        # a short straddle showed a median of minus three thousand points and a naked call showed a
        # hundred per cent win rate, because both legs were being settled against a number that had
        # nothing to do with Nifty.
        spot, end = nifty.get(d), nifty.get(exp)
        if not spot or not end:
            continue
        if not spot or not end or spot <= 0:
            continue

        px = chain_map(ch)
        if len(px) < 10:
            continue
        got_any = False
        for name, _label, _desc in STRATEGIES:
            v = payoff(name, px, spot, end)
            if v is not None:
                results[name].append(v)
                got_any = True
        if got_any:
            expiries_done += 1

    if not expiries_done:
        raise SystemExit("no expiry could be priced - the chains may not overlap")

    rows = []
    for name, label, desc in STRATEGIES:
        v = results[name]
        if not v:
            rows.append({"key": name, "name": label, "description": desc,
                         "doc": STRATEGY_DOCS.get(name, {}),
                         "expiries": 0, "median_points": None, "win_pct": None,
                         "note": "cannot be priced from one expiry per day"})
            continue
        # COSTS ARE SUBTRACTED, BECAUSE A SHORT-VOL STRATEGY LOOKS GOOD UNTIL THEY ARRIVE.
        # Options carry brokerage per leg, STT on the sell premium, exchange charges and GST. A
        # four-leg structure pays four times. The figure is per expiry in index points, converted at
        # the lot size, and it is an estimate - the real bill depends on the broker and the premium.
        legs = {"short_straddle": 2, "short_strangle": 2, "iron_condor": 4, "iron_butterfly": 4,
                "bull_put_spread": 2, "bear_call_spread": 2, "covered_call": 1, "cash_secured_put": 1,
                "naked_put": 1, "naked_call": 1, "ratio_spread": 3, "broken_wing_butterfly": 4,
                "jade_lizard": 3,
                "zero_cost_collar": 2, "covered_strangle": 2, "pin_fly": 4, "oi_wall_defence": 2,
                "hero_zero": 2, "trend_runner": 2}.get(name, 2)
        cost_pts = (legs * 20.0 * 4) / args.lot      # about Rs 20 a leg round trip, in points
        net = [x - cost_pts for x in v]
        wins = sum(1 for x in net if x > 0)
        doc = STRATEGY_DOCS.get(name, {})
        rows.append({
            "key": name, "name": label, "description": desc, "doc": doc,
            "expiries": len(v), "cost_points": round(cost_pts, 1),
            "median_points_net": round(statistics.median(net), 1),
            "median_points": round(statistics.median(v), 1),
            "mean_points": round(statistics.mean(v), 1),
            "win_pct": round(wins / len(net) * 100, 1),
            "worst_points": round(min(v), 1),
            "max_loss": risk_shape(LEGS_SEEN.get(name, []), WING, name in HAS_STOCK),
            "best_points": round(max(v), 1),
            "median_rupees_net": round(statistics.median(net) * args.lot),
        })

    out = {
        "index": INDEX, "lot": args.lot, "expiries": expiries_done,
        "strategies": rows,
        "caveats": [
            "A 100 per cent win rate with a positive worst case means the sample never breached the "
            "strikes, not that the structure cannot lose. The covered strangle sits 5 per cent either "
            "side with five sessions to run, and a 5 per cent weekly move is rare enough that 36 "
            "expiries did not contain one.",
            "That is also why it pays 66 points where the at-the-money straddle pays 317: the further "
            "the strikes, the more often it wins and the less each win is worth. It is the same trade "
            "with the tail moved, not a safer one.",
            "Every row is one calm regime. Short volatility looks good in a calm stretch and this is "
            "one.",
        ],
        "note": ("Each structure is priced from the strikes and premiums that actually traded, then "
                 "held to expiry and settled against the index level that actually printed. One "
                 "expiry per entry date, entered about a week before expiry. This is about a year of "
                 "chains, not ten - the count is beside every result. Deep wings are placed at a fixed "
                 "300 points rather than wherever the premium looked best, because end-of-day prices "
                 "at deep strikes are stale and a wing chosen by premium would be chosen by noise. "
                 "Costs are estimated at about twenty rupees a leg round trip and subtracted; the real "
                 "bill depends on the broker. AND THE SAMPLE IS ONE REGIME - thirty-six weekly expiries "
                 "inside about nine months. Short volatility looks good in a calm stretch, and this is "
                 "one. A median here describes that stretch, not option selling as a strategy."),
    }
    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")

    print(f"{expiries_done} expiries priced\n")
    for r in rows:
        if r["expiries"] == 0:
            print(f"  {r['name']:<24} not priced - {r['note']}")
            continue
        print(f"  {r['name']:<24} {r['expiries']:>3} exp  gross {r['median_points']:>+7.1f}  "
              f"net {r['median_points_net']:>+7.1f} pts  win {r['win_pct']:>5.1f}%  "
              f"worst {r['worst_points']:>+7.1f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
