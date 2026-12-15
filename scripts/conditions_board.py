#!/usr/bin/env python3
"""
conditions_board.py - roz ka conditions board: kaunsi tested condition on hai, aur kitna size.

KYA HAI YEH, AUR KYA NAHI. Yeh BUY ya SELL nahi kehta. Yeh sirf batata hai ki jo do cheezein is
repo mein cost ke baad tiki hain, woh abhi on hain ya off, aur agar on hain to position size kitna
hota. Decision reader ka hai.

DO CONDITIONS, AUR DONO MEASURED HAIN:

  1. STOCK 200-DMA - stock level par yahi ek signal hai jiska edge cost ke baad bacha:
     above the 200-day average, +8.56 per cent over sixty sessions against +3.55 below,
     4.84 points after costs. Har switch par, 10 saal.

  2. DII NET LONG + VIX ABOVE ITS MEDIAN - combination test mein yahi ek judta hai:
     dono on par +0.686 per cent over five sessions against MINUS 0.698 when neither is on.
     A 1.38-point spread, beating 2,000 shuffled runs every time. Caveat: participant OI is
     only two years old, so this is suggestive rather than settled.

POSITION SIZING. Inverse volatility, capped. Volatility forecasts magnitude reliably even though
it never forecasts direction, so it is the one input that earns its place in a size calculation.
A stock with 20 per cent annualised volatility gets twice the weight of one with 40.

STOP. 8 per cent, because the test said so: a 3 per cent stop improved the mean by truncating the
left tail and destroyed the median - 71 per cent of trades were stopped out. Wider held up better.

WHAT THIS DOES NOT DO: no target. The same breakout with a 6 per cent target returned minus 0.58
per cent in rule_harness; without a target it returned plus 2.83. A target that caps winners while
losers run to the stop is the single most expensive line in a trend rule.

Usage
-----
  python conditions_board.py --candles data/stock_history --history docs/history.json \
      --oi data/nse/participant_oi.parquet --out docs/conditions_board.json
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

STOP_PCT = 8.0
TARGET_VOL = 10.0        # annualised, the size anchor
MAX_WEIGHT = 5.0         # per cent of capital, cap
MIN_BARS = 260


def send_alert(out, dry=False):
    """
    Telegram par conditions bhejo. Sirf jab kuch badla ho ya conditions align hon.

    YEH "BUY" NAHI KEHTA. Yeh kehta hai ki jo tested conditions hain woh on hain ya off, aur kitna
    size historically laga hota. Reader decide karta hai.

    SPAM SE BACHNE KE LIYE: agar kal bhi yahi state thi, message nahi jata. Alert tabhi jata hai jab
    state badle - warna roz ka message ignore hone lagta hai.
    """
    import json as _json
    from pathlib import Path as _P
    state_file = _P("docs/conditions_state.json")
    prev = {}
    if state_file.exists():
        try:
            prev = _json.loads(state_file.read_text())
        except Exception:
            prev = {}

    cur = {
        "vix_above": (out.get("index_conditions", {}).get("vix") or {}).get("above_median"),
        "dii_long": (out.get("index_conditions", {}).get("dii") or {}).get("net_long"),
        "above_pct": out.get("above_200dma_pct"),
    }
    changed = (cur.get("vix_above") != prev.get("vix_above")
               or cur.get("dii_long") != prev.get("dii_long"))
    both = (out.get("combination") or {}).get("both_on")

    if not changed and not both:
        print("  state nahi badla - alert nahi bheja")
        state_file.write_text(_json.dumps(cur))
        return False

    L = ["<b>ArthaSaar · conditions</b>", ""]
    ic = out.get("index_conditions") or {}
    if "vix" in ic:
        v = ic["vix"]
        L.append(f"VIX <b>{v['value']}</b> vs median {v['median_252']} "
                 f"({'above' if v['above_median'] else 'below'})")
    if "dii" in ic and "error" not in ic["dii"]:
        d = ic["dii"]
        L.append(f"DII net <b>{d['net_contracts']:,}</b> vs median {d['median']:,} "
                 f"({'long' if d['net_long'] else 'short'})")
    c = out.get("combination") or {}
    if c:
        L.append("")
        L.append(f"<b>{'DONO CONDITIONS ON' if c['both_on'] else 'Conditions off'}</b>")
        L.append(c["reading"])
    L.append("")
    L.append(f"{out['above_200dma']:,} of {out['symbols']:,} stocks above 200-DMA "
             f"({out['above_200dma_pct']}%)")
    L.append("")
    L.append("<i>Conditions, not calls. Yeh buy/sell nahi kehta. Analysis, salah nahi.</i>")

    msg = "\n".join(L)
    if dry:
        print("=" * 60)
        print(msg)
        print("=" * 60)
        return True
    sys.path.insert(0, "scripts")
    try:
        from tghelp import send as tg_send
        ok = tg_send(msg)
        print(f"  alert bheja: {ok}")
    except Exception as e:
        print(f"  alert fail: {e}")
        ok = False
    state_file.write_text(_json.dumps(cur))
    return ok


def main() -> int:
    ap = argparse.ArgumentParser(description="Daily conditions board - states, not signals.")
    ap.add_argument("--candles", default="data/stock_history")
    ap.add_argument("--history", default="docs/history.json")
    ap.add_argument("--oi", default="data/nse/participant_oi.parquet")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--alert", action="store_true", help="Telegram par bhejo jab state badle")
    ap.add_argument("--alert-dry", action="store_true", help="bhejo mat, sirf dikhao")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    try:
        import pandas as pd
    except ImportError:
        raise SystemExit("pandas aur pyarrow chahiye")

    # ---- index-level conditions: DII and VIX --------------------------------------------
    index_state = {}
    hp = Path(args.history)
    if hp.exists():
        h = json.loads(hp.read_text())
        rows = [(str(r["d"])[:10], r.get("vix")) for r in h.get("rows") or []]
        vix = [(d, v) for d, v in rows if v is not None]
        if len(vix) > 300:
            vals = [v for _, v in vix]
            recent = vals[-252:]
            med = statistics.median(recent)
            today = vals[-1]
            index_state["vix"] = {
                "value": round(today, 2),
                "median_252": round(med, 2),
                "above_median": bool(today > med),
            }

    op = Path(args.oi)
    if op.exists():
        try:
            df = pd.read_parquet(op)
            df["date"] = pd.to_datetime(df["date"])
            dii = df[df["participant"] == "dii"].copy()
            dii["net"] = dii["fut_idx_long"] - dii["fut_idx_short"]
            dii = dii.sort_values("date")
            med = dii["net"].median()
            last = dii.iloc[-1]
            index_state["dii"] = {
                "as_of": str(last["date"].date()),
                "net_contracts": int(last["net"]),
                "median": int(med),
                "net_long": bool(last["net"] > med),
            }
        except Exception as e:
            index_state["dii"] = {"error": str(e)[:80]}

    # the combination, only when both are known
    combo = None
    if "vix" in index_state and "dii" in index_state and "error" not in index_state["dii"]:
        both = index_state["vix"]["above_median"] and index_state["dii"]["net_long"]
        combo = {
            "both_on": both,
            "reading": ("DII net long while volatility is above its median. Measured: +0.686 per "
                        "cent over the next five sessions, against -0.698 when neither is on."
                        if both else
                        "Conditions are not both on. When neither was on, the next five sessions "
                        "averaged -0.698 per cent in the same test."),
        }

    # ---- stock-level: 200-DMA and size --------------------------------------------------
    files = sorted(Path(args.candles).glob("*_NS.parquet"))
    if args.limit:
        files = files[: args.limit]
    if not files:
        raise SystemExit(f"{args.candles} mein kuch nahi mila")

    rows_out = []
    as_of = None
    for f in files:
        try:
            d = pd.read_parquet(f, columns=["date", "close", "high", "low"]).dropna(subset=["close"])
        except Exception:
            continue
        if len(d) < MIN_BARS:
            continue
        d["date"] = pd.to_datetime(d["date"])
        d = d.sort_values("date").reset_index(drop=True)
        c = d["close"].astype(float)
        last = float(c.iloc[-1])
        ma200 = float(c.rolling(200).mean().iloc[-1])
        if ma200 <= 0:
            continue
        rets = c.pct_change()
        vol = float(rets.rolling(20).std().iloc[-1] * (252 ** 0.5) * 100)

        above = last > ma200
        # inverse volatility weight, capped
        weight = round(min(MAX_WEIGHT, TARGET_VOL / vol * 2.0), 2) if vol > 0 else None

        rows_out.append({
            "symbol": f.stem.replace("_NS", ""),
            "close": round(last, 2),
            "above_200dma": bool(above),
            "pct_vs_200dma": round((last / ma200 - 1) * 100, 1),
            "vol_20d_pct": round(vol, 1),
            "suggested_weight_pct": weight,
            "stop_price": round(last * (1 - STOP_PCT / 100), 2),
            "stop_pct": STOP_PCT,
        })
        as_of = max(as_of or "", str(d["date"].iloc[-1].date()))

    if not rows_out:
        raise SystemExit("koi stock measure nahi hua")

    above = [r for r in rows_out if r["above_200dma"]]
    aligned = [r for r in rows_out if r["above_200dma"] and combo and combo["both_on"]]

    rows_out.sort(key=lambda r: (-(1 if r["above_200dma"] else 0), r["vol_20d_pct"] or 999))

    out = {
        "as_of": as_of,
        "symbols": len(rows_out),
        "above_200dma": len(above),
        "above_200dma_pct": round(len(above) / len(rows_out) * 100, 1),
        "index_conditions": index_state,
        "combination": combo,
        "fully_aligned": len(aligned),
        "rows": rows_out,
        "rules": {
            "signal_1": "close above the 200-day average - +4.84 points per switch after costs, 10 years",
            "signal_2": "DII net futures above its median while VIX is above its own median - +0.686 "
                        "per cent over five sessions against -0.698 when neither is on. Two years of "
                        "participant data, so suggestive rather than settled",
            "sizing": f"inverse volatility, anchored at {TARGET_VOL}% annualised, capped at {MAX_WEIGHT}% of capital",
            "stop": f"{STOP_PCT} per cent - a 3 per cent stop stopped out 71 per cent of trades and destroyed the median",
            "target": "none, deliberately - a 6 per cent target turned the same breakout from +2.83 to -0.58",
        },
        "disclaimer": ("Conditions, not calls. This board does not say buy, sell or hold, and it does "
                       "not forecast. Every number here comes from a test in this repo, and 9 of 45 "
                       "tested claims survived - none of which predicts direction."),
        "note": "",
    }

    lines = []
    if combo:
        lines.append(
            f"INDEX: {'DONO CONDITIONS ON' if combo['both_on'] else 'conditions off'}. "
            f"VIX {index_state['vix']['value']} against a one-year median of "
            f"{index_state['vix']['median_252']} "
            f"({'above' if index_state['vix']['above_median'] else 'below'}); "
            f"DII net {index_state['dii']['net_contracts']:,} contracts against a median of "
            f"{index_state['dii']['median']:,} "
            f"({'long' if index_state['dii']['net_long'] else 'short'}). {combo['reading']}"
        )
    lines.append(
        f"STOCKS: {len(above):,} of {len(rows_out):,} ({out['above_200dma_pct']} per cent) are above "
        f"their 200-day average, as of {as_of}. That is the one stock-level condition whose edge "
        f"survived costs here - and it is a condition, not a direction."
    )
    if combo and combo["both_on"]:
        lines.append(f"FULLY ALIGNED: {len(aligned):,} stocks are above their 200-day average while "
                     f"both index conditions are on.")
    else:
        lines.append("NO STOCK IS FULLY ALIGNED, because the index conditions are not both on. The "
                     "board still shows the 200-day state, because that is measured independently.")
    out["note"] = " ".join(lines)

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")

    print(f"as of {as_of} | {len(rows_out):,} stocks\n")
    if "vix" in index_state:
        v = index_state["vix"]
        print(f"  VIX {v['value']} vs median {v['median_252']} -> {'above' if v['above_median'] else 'below'}")
    if "dii" in index_state and "error" not in index_state["dii"]:
        dd = index_state["dii"]
        print(f"  DII net {dd['net_contracts']:,} vs median {dd['median']:,} -> {'long' if dd['net_long'] else 'short'}")
    if combo:
        print(f"  both conditions on: {combo['both_on']}")
    print(f"\n  above 200-DMA: {len(above):,} of {len(rows_out):,} ({out['above_200dma_pct']}%)\n")
    print(f"  {'symbol':<14}{'close':>10}{'vs 200':>8}{'vol':>7}{'weight':>8}{'stop':>10}")
    for r in rows_out[:12]:
        print(f"  {r['symbol']:<14}{r['close']:>10,.1f}{r['pct_vs_200dma']:>+7.1f}%"
              f"{r['vol_20d_pct']:>6.0f}%{(r['suggested_weight_pct'] or 0):>7.1f}%{r['stop_price']:>10,.1f}")

    if args.alert or args.alert_dry:
        print()
        send_alert(out, dry=args.alert_dry)
    return 0


if __name__ == "__main__":
    sys.exit(main())
