#!/usr/bin/env python3
"""Compact close series for the in-page strategy builder.

The browser cannot hold ten years across 2,657 symbols, so this ships 500 closes for the symbols the
builder covers. Five hundred sessions is about two years - enough for an idea to show whether it has
any shape, and not enough to call a result. The page says so.
"""
import argparse, json, random, sys
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--candles", default="data/stock_history")
    ap.add_argument("--out", default="docs/builder_series.json")
    ap.add_argument("--symbols", type=int, default=300)
    ap.add_argument("--bars", type=int, default=500)
    a = ap.parse_args()
    import pandas as pd
    d = Path(a.candles)
    if not d.exists():
        raise SystemExit(f"{d} not found")
    files = sorted(d.glob("*_NS.parquet"))
    rng = random.Random(11)
    picked = rng.sample(files, min(a.symbols, len(files)))
    out = {}
    for f in picked:
        sym = f.name.replace("_NS.parquet", "")
        try:
            df = pd.read_parquet(f, columns=["close"]).dropna()
        except Exception:
            continue
        if len(df) < a.bars:
            continue
        out[sym] = [round(float(x), 2) for x in df["close"].to_numpy()[-a.bars:]]
    if not out:
        raise SystemExit("no symbol had enough history")
    Path(a.out).write_text(json.dumps({"n": a.bars, "series": out}, separators=(",", ":")))
    print(f"wrote {a.out}: {len(out)} symbols x {a.bars} bars, "
          f"{Path(a.out).stat().st_size / 1024:.0f} KB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
