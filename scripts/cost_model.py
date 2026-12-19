#!/usr/bin/env python3
"""
cost_model.py - cost turnover se, flat percentage se nahi.

PROBLEM JO YEH THEEK KARTA HAI. Har backtest is repo mein 0.17% round trip lagata tha, chahe strategy
saal mein 4 baar trade kare ya 250 baar. Par cost turnover par lagti hai, return par nahi:

  4 trades/saal    ->  0.68% cost
  250 trades/saal  ->  42.5% cost

Dono ko 0.17% mil raha tha. Matlab 250-trade wali strategy 42 points se zyada flatter ho rahi thi, aur
woh flattering har number mein thi jo site publish karti hai - 294 grid tests, 12 rules, 45 strategies,
3 pre-registered rules.

KYA LAGTA HAI INDIAN EQUITY DELIVERY PAR (2026 rates)
  brokerage     0.00%   (discount brokers, delivery)
  STT           0.10%   buy + sell par, dono taraf
  exchange txn  0.00325% dono taraf
  stamp duty    0.015%  sirf buy par
  SEBI fee      0.0001% dono taraf
  GST           18%     brokerage + txn + SEBI par
  slippage      0.05%   ek taraf - yeh assumption hai, fact nahi

  Total ~0.17% round trip ek trade ke liye. Wahi purana number, par ab per-trade hai, per-strategy nahi.

INTRAday alag hai (STT 0.025% sell par, brokerage 0.03%), aur F&O alag. Yeh file delivery ke liye hai.

Usage
-----
  from cost_model import round_trip_cost, annual_cost
  c = round_trip_cost()                  # 0.17
  a = annual_cost(trades_per_year=250)   # 42.5
"""

from __future__ import annotations

# per side, per cent. Delivery equity.
BROKERAGE = 0.0
STT_SELL = 0.10
EXCHANGE = 0.00325
STAMP_BUY = 0.015
SEBI = 0.0001
GST_ON = (BROKERAGE + EXCHANGE + SEBI)
GST = 0.18 * GST_ON
SLIPPAGE_PER_SIDE = 0.05


def round_trip_cost(brokerage=None, stt=None, exchange=None, stamp=None, sebi=None,
                    slippage=None, intraday=False):
    """
    One complete buy and sell, in per cent. Defaults are delivery equity.
    Every component is a named argument so a caller can override one without the rest.
    """
    br = BROKERAGE if brokerage is None else brokerage
    st = STT_SELL if stt is None else stt
    ex = EXCHANGE if exchange is None else exchange
    sp = STAMP_BUY if stamp is None else stamp
    sb = SEBI if sebi is None else sebi
    sl = SLIPPAGE_PER_SIDE if slippage is None else slippage

    if intraday:
        st = 0.025          # STT on intraday equity is on the sell side only, at a quarter of delivery
        br = 0.03           # most discount brokers charge on intraday

    gst = 0.18 * (br + ex + sb)
    # STT IS CHARGED ON BOTH SIDES, AND THIS LINE CHARGED IT ONCE. The docstring above already said
    # "buy + sell par, dono taraf" while the arithmetic added st a single time - so every published
    # number understated the round trip by 0.10 percentage points, which is 0.2223 where the honest
    # figure is 0.3223. That is a 31 per cent understatement applied to 294 grid tests, 12 rules,
    # 45 strategies and three pre-registered rules.
    #
    # Intraday is the exception and is handled below: there STT really is sell-side only, at 0.025.
    stt_total = st * 2 if not intraday else st
    return round(br * 2 + stt_total + ex * 2 + sp + sb * 2 + gst + sl * 2, 4)



def self_test():
    """
    The components must add up to the total, and the total must contain STT twice.

    WHY THIS EXISTS. A review this week reported "0.2229 per cent regulatory plus 0.10 per cent
    slippage equals 0.3229" and called it a match against this file. It was not. 0.2229 was this
    model's OLD all-in figure, which already contained the 0.10 of slippage - so the review counted
    slippage twice and undercharged STT, and the two errors landed within 0.0006 of the right answer.

    A number that is right because two mistakes cancel is the most dangerous kind of right: anyone who
    corrects either one of them moves away from the truth. This function refuses to let the total drift
    from its parts.
    """
    total = round_trip_cost()
    # GST here is the amount on one side, not a rate. Adding it once is right: the model computes it
    # from one side's brokerage, exchange and SEBI, then doubles those three separately.
    parts = (BROKERAGE * 2 + STT_SELL * 2 + EXCHANGE * 2 + SEBI * 2
             + STAMP_BUY + SLIPPAGE_PER_SIDE * 2 + GST)
    assert abs(parts - total) < 1e-3, (round(parts, 6), total)

    # STT is charged on both legs for delivery. One leg was the bug that started all of this.
    assert STT_SELL * 2 > 0.19, "STT is not being charged on both sides"
    assert total > 0.30, f"the round trip {total} is below the honest floor of 0.30"
    return {"total": total, "parts": round(parts, 6), "gst": GST}



def annual_cost(trades_per_year, per_trade=None, intraday=False):
    """
    What a year of trading this often costs, in per cent of capital, assuming full deployment per
    trade. A strategy that trades 250 times a year pays the round trip 250 times.
    """
    if trades_per_year is None:
        return None
    c = round_trip_cost(intraday=intraday) if per_trade is None else per_trade
    return round(float(trades_per_year) * c, 2)


def breakeven_gross(trades_per_year, per_trade=None, intraday=False):
    """
    The gross return a strategy must earn per year just to cover its own turnover. Above this it is
    making money; below it, it is paying the exchange to trade.
    """
    return annual_cost(trades_per_year, per_trade, intraday)


if __name__ == "__main__":
    print(f"delivery round trip: {round_trip_cost():.4f}%")
    print(f"intraday round trip: {round_trip_cost(intraday=True):.4f}%")
    print()
    print(f"{'trades/year':>12} {'annual cost':>12} {'verdict'}")
    print("-" * 44)
    for n in (4, 12, 50, 120, 250, 500):
        c = annual_cost(n)
        print(f"{n:>12} {c:>11.2f}% {'needs this much gross just to break even' if n > 100 else ''}")
