#!/usr/bin/env python3
"""update_fo_membership.py - Append daily F&O symbol membership from data/parquet/fo/.

WHY THIS EXISTS
docs/fo_membership.json.gz tracks which underlyings had live NSE F&O contracts on each
session ([[YYYY-MM-DD, SYMBOL], ...]). Previously it stopped at 2026-12-21 because nothing
in the nightly pipeline appended newer daily F&O bhavcopy parquets from data/parquet/fo/.

Appends only sessions strictly newer than the latest date already stored (preserving
history immutably), deduplicates (date, symbol) pairs, keeps index underlyings alongside
stocks to match the existing archive format, and writes gzip level 9 with mtime=0 so
unchanged runs produce identical bytes.

Usage:
  python scripts/update_fo_membership.py
  python scripts/update_fo_membership.py --self-test
"""
from __future__ import annotations

import argparse
import gzip
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

SRC_GLOB = "data/parquet/fo/fo_*.parquet"
OUT_PATH = Path("docs/fo_membership.json.gz")
DATE_RE = re.compile(r"fo_(\d{4}-\d{2}-\d{2})\.parquet$")


def merge_sessions(
    existing_rows: list[list[str]],
    new_by_date: dict[str, set[str]],
) -> tuple[list[list[str]], list[str], dict]:
    """Merge strictly new session symbol sets into existing [[date, symbol], ...] rows."""
    clean = {(str(r[0])[:10], str(r[1]).strip().upper()) for r in existing_rows if len(r) >= 2 and r[0] and r[1]}
    max_have = max((d for d, _ in clean), default="")
    added_dates = []
    for day in sorted(new_by_date):
        if max_have and day <= max_have:
            continue
        syms = {str(s).strip().upper() for s in new_by_date[day] if str(s).strip()}
        if not syms:
            continue
        for s in syms:
            clean.add((day, s))
        added_dates.append(day)

    rows = [[d, s] for d, s in sorted(clean)]
    all_dates = sorted({d for d, _ in rows})
    diff = {"latest": all_dates[-1] if all_dates else None, "prev": None, "added": [], "removed": []}
    if len(all_dates) >= 2:
        prev_d, last_d = all_dates[-2], all_dates[-1]
        prev_s = {s for d, s in rows if d == prev_d}
        last_s = {s for d, s in rows if d == last_d}
        diff["prev"] = prev_d
        diff["added"] = sorted(last_s - prev_s)
        diff["removed"] = sorted(prev_s - last_s)
    return rows, added_dates, diff


def read_gz_json(path: Path) -> dict:
    if not path.exists():
        return {"generated_at": "", "rows": []}
    return json.loads(gzip.decompress(path.read_bytes()).decode("utf-8"))


def write_gz_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("wb") as fh:
        with gzip.GzipFile(filename="", mode="wb", fileobj=fh, mtime=0, compresslevel=9) as gz:
            gz.write(raw)
    tmp.replace(path)


def self_test() -> int:
    base = [["2026-12-21", "NIFTY"], ["2026-12-21", "POLYCAB"]]
    merged, added, diff = merge_sessions(
        base,
        {
            "2026-12-21": {"IGNORED_OLD"},
            "2026-12-22": {"NIFTY", "POLYCAB", "CUPID"},
            "2026-12-30": {"NIFTY", "CUPID", "GROWW"},
        },
    )
    assert added == ["2026-12-22", "2026-12-30"], added
    assert ["2026-12-21", "IGNORED_OLD"] not in merged
    assert diff["added"] == ["GROWW"] and diff["removed"] == ["POLYCAB"], diff
    assert len(merged) == 8, len(merged)
    print("update_fo_membership self-test PASS")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Append daily F&O symbols to docs/fo_membership.json.gz.")
    ap.add_argument("--src-dir", default="data/parquet/fo")
    ap.add_argument("--out", default=str(OUT_PATH))
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()

    if args.self_test:
        return self_test()

    out_path = Path(args.out)
    existing = read_gz_json(out_path)
    existing_rows = existing.get("rows") or []
    max_have = max((str(r[0])[:10] for r in existing_rows if len(r) >= 2), default="")

    src_dir = Path(args.src_dir)
    candidates = []
    if src_dir.is_dir():
        for p in sorted(src_dir.glob("fo_*.parquet")):
            m = DATE_RE.search(p.name)
            if not m:
                continue
            day = m.group(1)
            if args.force or not max_have or day > max_have:
                candidates.append((day, p))

    if not candidates:
        print(f"fo_membership: already up to date through {max_have or 'none'} ({len(existing_rows)} rows)")
        return 0

    import pandas as pd  # noqa: PLC0415

    new_by_date: dict[str, set[str]] = {}
    for day, p in candidates:
        try:
            df = pd.read_parquet(p, columns=["symbol"])
        except Exception:
            try:
                df = pd.read_parquet(p)
            except Exception as e:
                print(f"  skip {p.name}: {type(e).__name__}: {e}")
                continue
        if "symbol" not in df.columns or df.empty:
            continue
        syms = {str(x).strip().upper() for x in df["symbol"].dropna().unique() if str(x).strip()}
        if syms:
            new_by_date[day] = syms

    rows, added_dates, diff = merge_sessions(existing_rows, new_by_date)
    if not added_dates and not args.force:
        print(f"fo_membership: no usable new sessions after {max_have or 'none'}")
        return 0

    payload = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "rows": rows,
    }
    write_gz_json(out_path, payload)
    print(f"fo_membership: +{len(added_dates)} session(s) ({added_dates[0]} -> {added_dates[-1]}) | total rows={len(rows)}")
    if diff["added"] or diff["removed"]:
        print(f"  diff {diff['prev']} -> {diff['latest']}: +{len(diff['added'])} {diff['added']} | -{len(diff['removed'])} {diff['removed']}")
    return 0


if __name__ == "__main__":
    _rc = main()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(_rc)
