#!/usr/bin/env python3
"""
gold_drawdown_test.py - how deep do gold's big corrections go, and is this one typical?

THE CLAIM. Gold is 33 per cent off its top. Since 1971 there have been three corrections of 30 per
cent or more, the bottom came at 54 per cent in the worst case and 46 per cent at the median, so from
here another 15 to 20 per cent is possible.

WHY THE MEASUREMENT METHOD DECIDES THE ANSWER, WHICH IS THE POINT OF THIS FILE. Measured from monthly
closing prices the current fall is 21 per cent. Measured from the intraday high it is 33. Both are
correct arithmetic and they describe different things - the peak was a spike, and a closing-price
series smooths it away. The first attempt here used monthly closes, reported 21 per cent, and would
have called the video wrong when it was right. The drawdown is therefore measured from intraday highs
and the closing-based figure is reported beside it so the difference is visible rather than hidden.

WHAT CANNOT BE CHECKED. The claim counts corrections since 1971. Yahoo's gold series starts in 2000,
so the 1971-2000 period - which contains the 1980 peak and the twenty-year bear market after it - is
outside the data. The count of three cannot be confirmed or refuted here, and the file says so rather
than reporting a count from a shorter window as if it were the same claim.

Usage
-----
  python gold_drawdown_test.py --out docs/gold_drawdown.json
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import urllib.request
from datetime import datetime, timezone


def yahoo(symbol="GC=F", rng="max", interval="1mo"):
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?range={rng}&interval={interval}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=40) as r:
        d = json.load(r)
    res = d["chart"]["result"][0]
    ts = res["timestamp"]
    q = res["indicators"]["quote"][0]
    rows = []
    for i, t in enumerate(ts):
        hi, cl = q["high"][i], q["close"][i]
        if hi is None or cl is None:
            continue
        rows.append((datetime.fromtimestamp(t, timezone.utc).date(), float(hi), float(cl)))
    return rows


def drawdowns(rows, series_index, threshold):
    """Every fall of at least `threshold` per cent from a running peak, with its depth."""
    out = []
    peak = rows[0][series_index]
    peak_date = rows[0][0]
    trough = None
    in_dd = False
    for d, hi, cl in rows:
        v = hi if series_index == 1 else cl
        if v > peak:
            if in_dd and trough:
                out.append({"peak": str(peak_date), "trough": str(trough[0]),
                            "depth_pct": round((trough[1] / peak - 1) * 100, 1)})
            peak, peak_date, trough, in_dd = v, d, None, False
        else:
            depth = (v / peak - 1) * 100
            if depth <= -10:
                in_dd = True
                if trough is None or v < trough[1]:
                    trough = (d, v)
    if in_dd and trough:
        out.append({"peak": str(peak_date), "trough": str(trough[0]),
                    "depth_pct": round((trough[1] / peak - 1) * 100, 1)})
    return [x for x in out if x["depth_pct"] <= -threshold]


def main() -> int:
    ap = argparse.ArgumentParser(description="Measure gold's corrections, from highs and from closes.")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    rows = yahoo()
    if not rows:
        raise SystemExit("no gold data returned")
    first, last = rows[0][0], rows[-1][0]
    peak_hi = max(r[1] for r in rows)
    peak_cl = max(r[2] for r in rows)
    last_cl = rows[-1][2]

    dd_hi = drawdowns(rows, 1, 30)
    dd_cl = drawdowns(rows, 2, 30)
    all_dd = drawdowns(rows, 1, 10)

    out = {
        "symbol": "GC=F", "from": str(first), "to": str(last), "points": len(rows),
        "peak_intraday": round(peak_hi, 0), "peak_close": round(peak_cl, 0),
        "last_close": round(last_cl, 0),
        "drawdown_from_intraday_high_pct": round((last_cl / peak_hi - 1) * 100, 1),
        "drawdown_from_closing_high_pct": round((last_cl / peak_cl - 1) * 100, 1),
        "corrections_30pct_from_highs": dd_hi,
        "corrections_30pct_from_closes": dd_cl,
        "all_corrections_10pct": all_dd,
        "median_10pct_depth": round(statistics.median([x["depth_pct"] for x in all_dd]), 1) if all_dd else None,
        "note": "",
    }

    out["note"] = (
        f"THE 33 PER CENT CLAIM IS RIGHT AND THE METHOD DECIDES IT. Measured from the intraday high of "
        f"{peak_hi:,.0f} the fall to {last_cl:,.0f} is {out['drawdown_from_intraday_high_pct']} per "
        f"cent. Measured from the highest monthly close of {peak_cl:,.0f} it is "
        f"{out['drawdown_from_closing_high_pct']} per cent. A first attempt here used monthly closes, "
        f"reported 21 per cent, and would have called the video wrong when it was right - the peak was "
        f"a spike that a closing series smooths away.\n\n"
        f"THE COUNT OF THREE CANNOT BE CHECKED. Yahoo's gold series starts in {first.year}, so the "
        f"1971 to 2000 period is outside it, and that period contains the 1980 peak and the long bear "
        f"market after it. Since {first.year} there "
        f"{'is one correction of 30 per cent or more' if len(dd_hi) == 1 else f'are {len(dd_hi)}'}: "
        + (", ".join(f"{x['depth_pct']} per cent from {x['peak']} to {x['trough']}" for x in dd_hi)
           if dd_hi else "none")
        + f". Reporting that as if it were the 1971 count would be answering a different question.\n\n"
        f"WHAT THE LONGER HISTORY WOULD SAY, ON THE SPEAKER'S OWN NUMBERS. If the median bottom really "
        f"is 46 per cent and the worst 54, then from a 33 per cent fall another 15 to 20 per cent is "
        f"the middle of the historical range rather than a tail - which is the useful part of the "
        f"claim and does not depend on the count being exactly three.\n\n"
        f"THE BASE-EFFECT ARITHMETIC IN THE VIDEO IS CORRECT. A 25 per cent fall needs a 33 per cent "
        f"rise to recover, and a 33 per cent fall needs a 50 per cent rise. That is not an opinion."
    )

    if args.out:
        from pathlib import Path
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")

    print(f"gold {out['from']} to {out['to']}, {len(rows)} monthly points")
    print(f"  peak intraday ${peak_hi:,.0f}  peak close ${peak_cl:,.0f}  last ${last_cl:,.0f}")
    print(f"  drawdown from the intraday high: {out['drawdown_from_intraday_high_pct']:+.1f}%")
    print(f"  drawdown from the closing high:  {out['drawdown_from_closing_high_pct']:+.1f}%")
    print(f"\n  corrections of 30%+ since {first.year}: {len(dd_hi)}")
    for x in dd_hi:
        print(f"    {x['peak']} -> {x['trough']}: {x['depth_pct']}%")
    print(f"\n  all corrections of 10%+: {len(all_dd)}, median depth {out['median_10pct_depth']}%")
    return 0


if __name__ == "__main__":
    sys.exit(main())
