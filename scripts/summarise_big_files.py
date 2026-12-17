#!/usr/bin/env python3
"""
summarise_big_files.py - bade parquet files se chhote JSON, jo site padh sakti hai.

PROBLEM. data/intraday/hourly_2y.parquet 165 MB hai aur crypto ke do files 72 MB. Site unhe nahi padh
sakti: GitHub unhe host nahi karega, aur browser mein 165 MB kheenchna kisi ke liye theek nahi.

GALAT HAL. Drive se seedha redirect karna. Drive ka file browser se fetch karne ke liye public
sharing chahiye, aur 165 MB phir bhi 165 MB hai - redirect size nahi badalta.

SAHI HAL. Pipeline bade file par chalti hai aur ek CHHOTA summary likhti hai. Site summary padhti hai.
Yeh script wahi karta hai: 165 MB se 2-3 MB.

KYA NIKALTA HAI
  hourly_summary.json   per stock: last 60 sessions ke bars, 20-din ka average range, gap frequency
  crypto_summary.json   per coin: last 200 bars, 30-din ka return, realised volatility

SEEMA. Summary summary hai. Site par chart pichhle 60 din ka dikhega, 2 saal ka nahi. 2 saal ka
analysis pipeline mein hota hai (tests usi par chalte hain), par browser tak sirf summary aati hai.

Usage
-----
  python summarise_big_files.py --hourly hourly_2y.parquet --crypto intraday_900.parquet --out-dir docs
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

RECENT_SESSIONS = 60
CRYPTO_BARS = 200


def summarise_hourly(path: Path, out_dir: Path) -> dict:
    import numpy as np
    import pandas as pd
    import pyarrow.parquet as pqmod

    pf = pqmod.ParquetFile(path)
    print(f"hourly: {pf.metadata.num_rows:,} rows")
    rows = []
    cur, buf = None, []

    def flush(sym, g):
        g = g.dropna(subset=["open", "high", "low", "close"]).sort_values("datetime")
        g = g[g["close"] > 0]
        if len(g) < 100:
            return
        g["date"] = g["datetime"].dt.date
        agg = g.groupby("date").agg(o=("open", "first"), h=("high", "max"),
                                    l=("low", "min"), c=("close", "last"), n=("close", "size"))
        agg = agg[agg["n"] >= 3]
        if len(agg) < 20:
            return
        rng = ((agg["h"] - agg["l"]) / agg["c"] * 100).tail(20)
        prev_c = agg["c"].shift(1)
        gap = ((agg["o"] - prev_c) / prev_c * 100).tail(20)
        last60 = agg.tail(RECENT_SESSIONS)
        rows.append({
            "symbol": sym,
            "sessions": int(len(agg)),
            "avg_range_pct": round(float(rng.mean()), 2),
            "gap_up_days_pct": round(100 * float((gap > 0.5).mean()), 1),
            "last_close": round(float(agg["c"].iloc[-1]), 2),
            "last_date": str(agg.index[-1]),
            # TWO COLUMNS, SO THE SECOND IS r[1]. This read r[2] and threw an IndexError on the
            # first symbol - the frame is [o, c], not [o, h, c].
            "bars": [[str(d), round(float(r[0]), 2), round(float(r[1]), 2)]
                     for d, r in zip(last60.index, last60[["o", "c"]].to_numpy())],
        })

    for b in pf.iter_batches(batch_size=300_000,
                             columns=["symbol", "datetime", "open", "high", "low", "close"]):
        d = b.to_pandas()
        for sym, g in d.groupby("symbol", sort=False):
            if sym != cur:
                if cur is not None:
                    flush(cur, pd.concat(buf, ignore_index=True))
                cur, buf = sym, []
            buf.append(g)
    if cur is not None:
        flush(cur, pd.concat(buf, ignore_index=True))

    rows.sort(key=lambda x: -x["avg_range_pct"])
    res = {
        "count": len(rows),
        "what": ("Per stock from two years of hourly bars. The range is the average of the last 20 "
                 "sessions, the gap figure is how often a session opened more than half a per cent "
                 "away from the previous close, and the bars are the last 60 sessions only - the full "
                 "two years stays in the pipeline, where the tests use it."),
        "stocks": rows,
    }
    (out_dir / "hourly_summary.json").write_text(json.dumps(res, separators=(",", ":")))
    print(f"  -> hourly_summary.json ({len(rows):,} stocks)")
    return res


def summarise_crypto(path: Path, out_dir: Path) -> dict:
    import numpy as np
    import pandas as pd
    import pyarrow.parquet as pqmod

    pf = pqmod.ParquetFile(path)
    print(f"crypto: {pf.metadata.num_rows:,} rows")
    coins = []
    cur, buf = None, []

    def flush(c, g):
        g = g.dropna(subset=["close"]).sort_values("datetime")
        g = g[g["close"] > 0]
        if len(g) < CRYPTO_BARS:
            return
        cl = g["close"].to_numpy("float64")
        ret = np.diff(cl) / cl[:-1]
        recent = g.tail(CRYPTO_BARS)
        coins.append({
            "coin": c,
            "bars": int(len(g)),
            "first": str(g["datetime"].iloc[0]),
            "last": str(g["datetime"].iloc[-1]),
            "last_close": round(float(cl[-1]), 4),
            "ret_30d_pct": round(float((cl[-1] / cl[-30 * 96] - 1) * 100), 2) if len(cl) > 30 * 96 else None,
            "vol_annual_pct": round(float(ret.std() * np.sqrt(96 * 365) * 100), 1),
            "series": [[str(d), round(float(v), 4)] for d, v in
                       zip(recent["datetime"], recent["close"])],
        })

    for b in pf.iter_batches(batch_size=300_000, columns=["coin", "datetime", "close"]):
        d = b.to_pandas()
        for c, g in d.groupby("coin", sort=False):
            if c != cur:
                if cur is not None:
                    flush(cur, pd.concat(buf, ignore_index=True))
                cur, buf = c, []
            buf.append(g)
    if cur is not None:
        flush(cur, pd.concat(buf, ignore_index=True))

    res = {
        "count": len(coins),
        "what": ("Per coin from 15-minute bars. Volatility is annualised from 15-minute returns and "
                 "assumes 96 bars a day, 365 days a year - which is right for crypto and would be "
                 "wrong for an equity. The series is the last 200 bars only."),
        "coins": coins,
    }
    (out_dir / "crypto_intraday_summary.json").write_text(json.dumps(res, separators=(",", ":")))
    print(f"  -> crypto_intraday_summary.json ({len(coins)} coins)")
    return res


def main() -> int:
    ap = argparse.ArgumentParser(description="Turn the big parquet files into JSON the site can load.")
    ap.add_argument("--hourly", default="")
    ap.add_argument("--crypto", default="")
    ap.add_argument("--out-dir", default="docs")
    args = ap.parse_args()

    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    did = 0

    if args.hourly and Path(args.hourly).exists():
        summarise_hourly(Path(args.hourly), out); did += 1
    elif args.hourly:
        print(f"{args.hourly} nahi mila")

    if args.crypto and Path(args.crypto).exists():
        summarise_crypto(Path(args.crypto), out); did += 1
    elif args.crypto:
        print(f"{args.crypto} nahi mila")

    if not did:
        print("kuch nahi kiya - --hourly ya --crypto do")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
