#!/usr/bin/env python3
"""
survivorship_measure.py - survivorship bias kitna bada hai, iska seedha measurement.

KYA PROBLEM HAI. Mere paas delisted stocks nahi hain. Matlab 2017 ke backtest mein sirf woh stocks
hain jo 2026 tak zinda rahe. Jo beech mein mar gaye woh gayab hain - aur woh aksar bure perform karne
wale hote hain. Isse har rotation aur engine ka number inflated hai.

YEH FILE BIAS KO THEEK NAHI KARTI - woh index membership aur delisted prices se hi hoga. YEH FILE
NAAPTI HAI KI BIAS KITNA BADA HAI, jo usse behtar hai. Agar bias 2% hai to baaki numbers theek hain;
agar 40% hai to sab kuch shak ke ghere mein hai.

TARIKA. Har stock ka pehla aur aakhri bar dekho:
  - jo 2017 mein tha aur 2026 mein bhi hai  -> survivor
  - jo 2017 mein tha par 2026 mein nahi     -> dropped out (delisted, merged, suspended)

Phir survivors ka return vs poore 2017 universe ka return compare karo. Farq = bias.

EK LIMIT JO CHHUPAI NAHI JA SAKTI. "Dropped out" ka matlab hamesha delisting nahi hota - kuch stocks
sirf ticker badal dete hain ya data feed se nikal jate hain. Toh yeh upper bound hai, exact figure
nahi. Par direction saaf hai: jo bhi drop hua, woh return mein shamil nahi hai.

Usage
-----
  python survivorship_measure.py --candles data/stock_history --out docs/survivorship.json
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser(description="Survivorship bias ka size.")
    ap.add_argument("--candles", default="data/stock_history")
    ap.add_argument("--start-year", type=int, default=2017)
    ap.add_argument("--end-year", type=int, default=2026)
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    try:
        import pandas as pd
    except ImportError:
        raise SystemExit("pandas aur pyarrow chahiye")

    files = sorted(Path(args.candles).glob("*_NS.parquet"))
    if not files:
        raise SystemExit(f"{args.candles} mein kuch nahi mila")
    print(f"{len(files):,} stocks")

    start_cut = pd.Timestamp(f"{args.start_year}-01-01")
    end_cut = pd.Timestamp(f"{args.end_year}-06-01")   # 2026 mein ab tak

    survivors, dropped, born_later = [], [], []
    for f in files:
        try:
            d = pd.read_parquet(f, columns=["date", "close"]).dropna(subset=["close"])
        except Exception:
            continue
        if len(d) < 100:
            continue
        d["date"] = pd.to_datetime(d["date"])
        d = d.sort_values("date")
        first, last = d["date"].iloc[0], d["date"].iloc[-1]

        # return from first bar on/after start_cut to last bar
        seg = d[d["date"] >= start_cut]
        if len(seg) < 60:
            # stock did not exist at the start - a new listing, not a survivor of the old universe
            if first > start_cut:
                born_later.append(f.stem.replace("_NS", ""))
            continue
        ret = (seg["close"].iloc[-1] / seg["close"].iloc[0] - 1) * 100
        rec = {"symbol": f.stem.replace("_NS", ""), "return_pct": float(ret),
               "first": str(first.date()), "last": str(last.date()), "bars": len(d)}
        if last >= end_cut:
            survivors.append(rec)
        else:
            dropped.append(rec)

    if not survivors:
        raise SystemExit("koi survivor nahi mila")

    def stats(v):
        if not v:
            return None
        r = [x["return_pct"] for x in v]
        return {"n": len(r), "median_pct": round(statistics.median(r), 1),
                "mean_pct": round(statistics.mean(r), 1),
                "p10_pct": round(sorted(r)[int(len(r) * 0.1)], 1),
                "p90_pct": round(sorted(r)[int(len(r) * 0.9)], 1),
                "negative_pct": round(sum(1 for x in r if x < 0) / len(r) * 100, 1)}

    s_surv = stats(survivors)
    s_drop = stats(dropped)
    total_universe = len(survivors) + len(dropped)

    # what the survivor-only universe reports vs what the true universe would
    all_returns = [x["return_pct"] for x in survivors] + [x["return_pct"] for x in dropped]
    true_median = statistics.median(all_returns) if all_returns else None
    survivor_median = statistics.median([x["return_pct"] for x in survivors])

    out = {
        "universe_at_start": total_universe,
        "survivors": s_surv,
        "dropped_out": s_drop,
        "born_after_start": len(born_later),
        "survivor_share_pct": round(len(survivors) / total_universe * 100, 1),
        "survivor_median_pct": round(survivor_median, 1),
        "true_universe_median_pct": round(true_median, 1) if true_median is not None else None,
        "bias_pts": round(survivor_median - true_median, 1) if true_median is not None else None,
        "worst_dropped": sorted(dropped, key=lambda x: x["return_pct"])[:15],
        "note": "",
    }

    if s_drop:
        out["note"] = (
            f"{total_universe:,} STOCKS {args.start_year} MEIN THE. Unme se {len(survivors):,} "
            f"({out['survivor_share_pct']}%) {args.end_year} tak zinda hain, aur {len(dropped):,} "
            f"beech mein nikal gaye.\n\n"
            f"SURVIVORS KA MEDIAN RETURN {s_surv['median_pct']:+.1f}% hai. Jo nikal gaye unka "
            f"{s_drop['median_pct']:+.1f}%. Poore universe ka median {true_median:+.1f}% hota.\n\n"
            f"MATLAB SURVIVORSHIP BIAS {out['bias_pts']:+.1f} POINTS HAI. Jo bhi backtest sirf "
            f"zinda stocks par chalta hai, woh itna zyada dikhata hai. Aur {s_surv['negative_pct']}% "
            f"survivors negative hain against {s_drop['negative_pct']}% of the dropped ones - "
            f"matlab nikalne wale zyada baar loss mein the, jo obvious lagta hai par ab measured hai.\n\n"
            f"SAAF BAAT: yeh upper bound hai, exact figure nahi. 'Nikal gaya' ka matlab hamesha "
            f"delisting nahi hota - kuch stocks ticker badalte hain ya data feed se nikal jate hain. "
            f"Par direction saaf hai: jo bhi drop hua woh return mein shamil nahi hai, toh har number "
            f"upar ki taraf jhuka hua hai."
        )
    else:
        # ZERO DROPPED STOCKS IS NOT GOOD NEWS - IT IS THE PROOF. If every stock in a 2,331-name
        # universe is still trading at the end of a nine-year window, the archive was built from a
        # list of symbols that are alive TODAY and backfilled. Every company that was delisted,
        # merged away or suspended in those nine years is absent from the file entirely - not
        # present with a bad return, absent.
        #
        # So the bias cannot be measured from inside this archive, because the evidence was never
        # collected. That is a stronger and more useful statement than a number would be.
        out["note"] = (
            f"ZERO OF {total_universe:,} STOCKS DROPPED OUT, AND THAT IS THE PROOF, NOT GOOD NEWS. "
            f"Every stock in a nine-year universe is still trading at the end - which does not happen "
            f"in a real market. Companies get delisted, merged, suspended and wound up every year. If "
            f"none of them are here, the archive was built from a list of symbols that are alive today "
            f"and backfilled, so the ones that died are absent from the file rather than present with "
            f"a bad return.\n\n"
            f"WHAT THAT MEANS FOR EVERY NUMBER ON THIS SITE: the bias cannot be measured from inside "
            f"the archive, because the evidence was never collected. Any backtest, rotation study or "
            f"engine result here is run on a universe that already knows which companies survived. "
            f"The returns are therefore inflated by an unknown amount - and the honest position is "
            f"that the size is unknown, not that it is small.\n\n"
            f"THE FIX IS DATA, NOT CODE: dated index membership plus prices for the stocks that left. "
            f"Until those arrive, treat every backtest here as an upper bound.\n\n"
            f"{len(born_later):,} stocks listed after {args.start_year} were excluded from the count, "
            f"since they were not part of the starting universe."
        )

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")

    print(f"\n{total_universe:,} stocks at start ({args.start_year})")
    print(f"  survivors      {len(survivors):>6,}  median {s_surv['median_pct']:>+8.1f}%")
    if s_drop:
        print(f"  dropped out    {len(dropped):>6,}  median {s_drop['median_pct']:>+8.1f}%")
        print(f"\n  true universe median  {true_median:>+8.1f}%")
        print(f"  survivor-only median  {survivor_median:>+8.1f}%")
        print(f"  BIAS                  {out['bias_pts']:>+8.1f} points")
    print(f"  born after {args.start_year}  {len(born_later):>6,}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
