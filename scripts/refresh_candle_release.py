#!/usr/bin/env python3
"""
refresh_candle_release.py - re-publish the candles-2019-2026 release asset.

WHY. Step 5a restores data/candles/daily.parquet from the `candles-2019-2026` GitHub release
asset when the Drive path is not configured. That asset was uploaded by hand on 26 October 2026
and nothing has ever refreshed it, so every run starts from a snapshot ending 23 October 2026
and depends on the Yahoo self-heal (5b2) to catch up - which is rate-limited, and the symbols
it misses simply stop on that date (476 files did).

WHAT IT DOES. Writes the same format the restore reads - a zip of daily-XX.json.gz, each one
{"syms": {SYMBOL: {t: [...], o: [...], h: [...], l: [...], c: [...], v: [...]}}} - from the
current daily archive, and uploads it to the release with `gh release upload --clobber`.

IT SKIPS WHEN THE ASSET IS ALREADY CURRENT: the release asset's updated_at date is compared with
the archive's newest session, so a run that added no session uploads nothing.

Usage
-----
  python scripts/refresh_candle_release.py --parquet data/candles/daily.parquet --dry-run
  python scripts/refresh_candle_release.py --parquet data/candles/daily.parquet
"""
from __future__ import annotations

import argparse
import gzip
import json
import subprocess
import sys
import zipfile
from pathlib import Path

TAG = "candles-2019-2026"
ASSET = "candles-2019-2026.zip"
SHARDS = 40
REPO = "devrajai/ArthaSaar"


def gh(*args: str) -> str:
    r = subprocess.run(["gh", *args], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout or "gh failed")[:200])
    return r.stdout.strip()


def asset_updated() -> str | None:
    """The release asset's updated_at date (YYYY-MM-DD), or None if the release is missing."""
    try:
        out = gh("api", f"repos/{REPO}/releases/tags/{TAG}", "--jq",
                 f'.assets[]|select(.name=="{ASSET}")|.updated_at')
        return out[:10] if out else None
    except Exception:
        return None


def build(parquet: Path, out_zip: Path) -> str:
    import pandas as pd

    d = pd.read_parquet(parquet)
    cols = {c.lower(): c for c in d.columns}
    sym_c = cols.get("symbol") or cols.get("ticker")
    date_c = cols.get("date") or cols.get("dt")
    if not sym_c or not date_c:
        raise SystemExit(f"no symbol/date column in {parquet}: {list(d.columns)[:10]}")
    d = d.rename(columns={sym_c: "symbol", date_c: "date"})
    d["date"] = pd.to_datetime(d["date"])
    d = d.dropna(subset=["symbol", "date"]).sort_values(["symbol", "date"])

    syms = sorted(d["symbol"].astype(str).str.upper().unique())
    newest = d["date"].max().strftime("%Y-%m-%d")
    per = max(1, (len(syms) + SHARDS - 1) // SHARDS)

    tmp = out_zip.parent / (out_zip.stem + "_parts")
    tmp.mkdir(parents=True, exist_ok=True)
    for old in tmp.glob("daily-*.json.gz"):
        old.unlink()

    for i in range(0, len(syms), per):
        part = syms[i:i + per]
        payload = {"syms": {}}
        for sym in part:
            g = d[d["symbol"].astype(str).str.upper() == sym]
            payload["syms"][sym] = {
                "t": [int(x.timestamp()) for x in g["date"]],
                "o": [None if x != x else round(float(x), 4) for x in g["open"]],
                "h": [None if x != x else round(float(x), 4) for x in g["high"]],
                "l": [None if x != x else round(float(x), 4) for x in g["low"]],
                "c": [None if x != x else round(float(x), 4) for x in g["close"]],
                "v": [None if x != x else int(x) for x in g["volume"]],
            }
        n = i // per
        with gzip.open(tmp / f"daily-{n:02d}.json.gz", "wt", encoding="utf-8", compresslevel=6) as fh:
            json.dump(payload, fh, separators=(",", ":"))

    with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for p in sorted(tmp.glob("daily-*.json.gz")):
            z.write(p, p.name)
    for p in tmp.glob("daily-*.json.gz"):
        p.unlink()
    try:
        tmp.rmdir()
    except OSError:
        pass
    print(f"  built {out_zip.name}: {len(syms)} symbols, newest session {newest}, "
          f"{out_zip.stat().st_size / 1e6:.1f} MB")
    return newest


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--parquet", default="data/candles/daily.parquet")
    ap.add_argument("--out", default="data/candles/_release/candles-2019-2026.zip")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--force", action="store_true", help="upload even if the asset looks current")
    args = ap.parse_args()

    src = Path(args.parquet)
    if not src.exists():
        print(f"no archive at {src} - nothing to publish")
        return 0

    cur = asset_updated()
    print(f"release asset updated_at: {cur or 'missing'}")
    try:
        import pandas as pd
        newest = pd.read_parquet(src, columns=["date"])["date"].max()
        newest = pd.Timestamp(newest).strftime("%Y-%m-%d")
    except Exception as e:  # noqa: BLE001
        print("could not read the archive date:", type(e).__name__, e)
        return 1
    print(f"archive newest session: {newest}")

    if cur and not args.force and cur >= newest:
        print("asset is already at or ahead of the archive - nothing to upload")
        return 0

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    newest = build(src, out)
    if args.dry_run:
        print("dry run - not uploaded")
        return 0

    try:
        print(gh("release", "upload", TAG, str(out), "--clobber", "--repo", REPO) or "uploaded")
    except Exception as e:  # noqa: BLE001
        print("upload failed:", str(e)[:200])
        return 1
    print(f"uploaded {ASSET} ({newest}) to {TAG}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
