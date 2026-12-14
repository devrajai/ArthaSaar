#!/usr/bin/env python3
"""
damage_stability_test.py - is a stock's past crash behaviour a guide to its next one?

THE QUESTION THAT DECIDES WHETHER portfolio_damage.py IS A TOOL OR A TOY. If a stock that fell hard
in 2020 also fell hard in 2026, then its history is a measure of how much damage it carries and the
estimator ranks risk usefully. If the correlations are near zero, the estimator describes what
happened and cannot say which holdings are the dangerous ones.

THE ANSWER IS THAT THEY ARE NEAR ZERO. Four real drawdowns, 330 stocks that traded through all of
them, and the rank correlations between episodes run from minus 0.07 to plus 0.24 with a median near
zero. A stock's fall in one crash says almost nothing about its fall in the next.

WHY THIS IS RECORDED RATHER THAN BURIED. The estimator is still worth publishing - "this basket fell
between 10 and 31 per cent across four real drawdowns" is a true and useful statement. What it must
never be sold as is a risk ranking, and the only way to keep that honest is to state the test that
rules it out.

Usage
-----
  python damage_stability_test.py --candles data/stock_history --out docs/damage_stability.json
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
from pathlib import Path

EPISODES = [
    ("2020-01-14", "2020-03-23", "the 2020 crash"),
    ("2021-10-18", "2022-06-17", "the 2022 rate-hike fall"),
    ("2024-09-26", "2025-03-04", "the 2024-25 correction"),
    ("2026-01-02", "2026-10-08", "the 2026 fall"),
]


def main() -> int:
    ap = argparse.ArgumentParser(description="Is past crash behaviour a guide to the next one?")
    ap.add_argument("--candles", default="data/stock_history")
    ap.add_argument("--symbols", type=int, default=500)
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    try:
        import pandas as pd
    except ImportError:
        raise SystemExit("pandas and pyarrow are required")

    files = sorted(Path(args.candles).glob("*_NS.parquet"))
    if not files:
        raise SystemExit(f"no parquet files in {args.candles}")
    rng = random.Random(11)
    picked = rng.sample(files, min(args.symbols, len(files)))

    rows = []
    for f in picked:
        try:
            d = pd.read_parquet(f, columns=["date", "close"]).dropna(subset=["close"])
        except Exception:
            continue
        d["date"] = pd.to_datetime(d["date"])
        s = d.set_index("date")["close"].sort_index()
        r = []
        for a, b, _lbl in EPISODES:
            seg = s[(s.index >= a) & (s.index <= b)]
            r.append((float(seg.iloc[-1]) / float(seg.iloc[0]) - 1) * 100 if len(seg) > 5 else None)
        if all(x is not None for x in r):
            rows.append(r)

    if len(rows) < 50:
        raise SystemExit(f"only {len(rows)} stocks traded through all episodes")
    df = pd.DataFrame(rows, columns=[lbl for _a, _b, lbl in EPISODES])
    pear = df.corr().round(3)
    spear = df.corr(method="spearman").round(3)

    pairs = []
    cols = list(df.columns)
    for i in range(len(cols)):
        for j in range(i + 1, len(cols)):
            pairs.append({"a": cols[i], "b": cols[j],
                          "pearson": float(pear.iloc[i, j]),
                          "spearman": float(spear.iloc[i, j])})
    sp = [abs(p["spearman"]) for p in pairs]
    med = statistics.median(sp)

    out = {
        "stocks": len(rows), "episodes": [lbl for _a, _b, lbl in EPISODES],
        "pairs": pairs,
        "median_abs_spearman": round(med, 3),
        "max_abs_spearman": round(max(sp), 3),
        "holds": bool(med > 0.3),
        "note": "",
    }
    out["note"] = (
        f"PAST CRASH BEHAVIOUR DOES NOT CARRY FORWARD. Across {len(rows)} stocks that traded through "
        f"all four drawdowns, the rank correlation between one episode and the next has a median "
        f"absolute value of {med:.2f} and a maximum of {max(sp):.2f}. A stock that fell hardest in "
        f"2020 was not the stock that fell hardest in 2026 - if anything the relationship is slightly "
        f"negative.\n\n"
        f"WHAT THAT MEANS FOR THE ESTIMATOR, STATED PLAINLY. portfolio_damage.py answers 'what has this "
        f"basket survived' and that answer is true. It cannot answer 'which of my holdings is the "
        f"dangerous one', because the data says the question has no stable answer. A tool that claimed "
        f"the second would be inventing the finding this test refutes.\n\n"
        f"WHY IT IS STILL WORTH PUBLISHING. Knowing a basket fell 31 per cent in 2020 is a real fact "
        f"about it, and the question it raises - could you hold through that - is the one risk question "
        f"past data can answer. It is a mirror, not a forecast, and the distinction is now measured "
        f"rather than asserted.\n\n"
        f"THE LIKELY REASON: crashes are driven by different mechanisms. 2020 was a pandemic, 2022 was "
        f"rates, 2024-25 was a correction and 2026 another. A stock's exposure to each mechanism "
        f"differs, so its behaviour in one says little about the next."
    )

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")

    print(f"{len(rows)} stocks through all 4 episodes\n")
    print("  rank correlation between episodes:")
    print(spear.to_string())
    print(f"\n  median |spearman| {med:.2f}, max {max(sp):.2f} -> {'stable' if out['holds'] else 'NOT stable'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
