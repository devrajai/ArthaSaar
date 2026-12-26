#!/usr/bin/env python3
"""
build_intraday_archive.py - compact 5-minute shards for the chart window.

WHY THIS EXISTS
---------------
The daily chart archive holds ten years for 3,552 stocks and 19 indices, but there is no free
ten-year intraday history. Yahoo serves 5-minute bars for roughly the last 60 days; the repo's
intraday_index collector already saves index bars every night into data/intraday_index/*.parquet,
and the pipeline publishes five recent sessions of 60 liquid names in docs/intraday_recent.json.
This script merges all three into small gzipped shards under docs/chart/i/ so the browser can draw
5m bars and derive 15m / 30m / 1h / 4h / 6h without loading a megabyte of JSON.

HONEST LIMITS
-------------
  * Source is Yahoo Finance's public chart endpoint (unofficial, delayed, not an exchange feed).
  * The window is rolling: 5m bars only exist from the day collection started. 15m/30m/1h/4h/6h
    are resampled in the browser from these 5m bars, session-anchored at 09:15 IST; the last 4h
    and 6h bucket of a session is partial and labelled.
  * Index volume is not published by the free source, so hasVolume stays 0 for indices.
  * One-minute and custom intervals (13m etc.) are NOT here. There is no free archive for them;
    use the Colab notebook in colab/ to collect what you need.

USAGE
-----
  python scripts/build_intraday_archive.py --out docs/chart/i --fetch-indices
  python scripts/build_intraday_archive.py --out docs/chart/i --parquet-dir data/intraday_index
  python scripts/build_intraday_archive.py --out docs/chart/i --raw-dir /path/to/colab_csv

Options
  --out DIR            output directory (default docs/chart/i)
  --recent FILE        docs/intraday_recent.json (default)
  --fetch-indices      fetch fresh 5m bars for the 19 indices from Yahoo (stdlib HTTP)
  --parquet-dir DIR    merge accumulated index bars from data/intraday_index/*.parquet (needs pyarrow)
  --raw-dir DIR        merge CSV bars from a Colab / custom collection (manifest.json or <ID>.csv)
  --timeout N          HTTP timeout seconds (default 25)
  --quiet              print only the final summary
"""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import math
import os
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

MAGIC = b"ASI1"
F_VOL = 1
IST = timezone(timedelta(hours=5, minutes=30))
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
SESSION_OPEN_MIN = 9 * 60 + 15          # 09:15 IST
SESSION_CLOSE_MIN = 15 * 60 + 30        # 15:30 IST

INDICES = [
    "^NSEI", "^NSEBANK", "^BSESN", "^INDIAVIX", "^CNX100", "^CNX200", "^NSEMDCP50",
    "^CNXIT", "^CNXPHARMA", "^CNXAUTO", "^CNXMETAL", "^CNXFMCG", "^CNXENERGY",
    "^CNXREALTY", "^CNXINFRA", "^CNXPSUBANK", "^CNXCONSUM", "^CNXPSE", "^CNXMNC",
]


# ----------------------------------------------------------------------------- varints

def uv(out: bytearray, n: int) -> None:
    if n < 0:
        raise ValueError("negative varint %r" % (n,))
    while n >= 0x80:
        out.append((n & 0x7F) | 0x80)
        n >>= 7
    out.append(n)


def sv(out: bytearray, n: int) -> None:
    uv(out, (n << 1) if n >= 0 else ((-n << 1) - 1))


def encode_asi(bars: list[tuple], has_volume: bool) -> bytes:
    """bars: sorted [(ts_min, o, h, l, c, v)] with prices in paise."""
    n = len(bars)
    if n < 1:
        raise ValueError("no bars")
    flags = F_VOL if has_volume else 0
    out = bytearray(MAGIC)
    out.append(flags)
    uv(out, n)
    uv(out, bars[0][0])
    for i in range(1, n):
        uv(out, bars[i][0] - bars[i - 1][0])
    closes = [b[4] for b in bars]
    uv(out, closes[0])
    for i in range(1, n):
        sv(out, closes[i] - closes[i - 1])
    for i, b in enumerate(bars):
        prev = closes[i - 1] if i else closes[0]
        sv(out, b[1] - prev)
    for b in bars:
        sv(out, b[2] - max(b[1], b[4]))
    for b in bars:
        sv(out, b[3] - min(b[1], b[4]))
    if has_volume:
        for b in bars:
            uv(out, max(0, int(b[5] or 0)))
    return bytes(out)


class _Reader:
    def __init__(self, data: bytes):
        self.d = data
        self.p = 5
        self.flags = data[4]

    def uv(self) -> int:
        shift = 0
        val = 0
        while True:
            b = self.d[self.p]
            self.p += 1
            val += (b & 0x7F) << shift
            if not (b & 0x80):
                return val
            shift += 7
            if shift > 63:
                raise ValueError("bad varint")

    def sv(self) -> int:
        n = self.uv()
        return -(n + 1) // 2 if (n & 1) else n // 2


def decode_asi(data: bytes) -> list[tuple]:
    """Read back an ASI1 shard (used to merge the committed base with fresh bars)."""
    if data[:4] != MAGIC:
        raise ValueError("not an ASI1 shard")
    r = _Reader(data)
    n = r.uv()
    ts = []
    t = r.uv()
    for i in range(n):
        if i:
            t += r.uv()
        ts.append(t)
    c = [r.uv()]
    for _ in range(1, n):
        c.append(c[-1] + r.sv())
    o = [(c[i - 1] if i else c[0]) + r.sv() for i in range(n)]
    h = [max(o[i], c[i]) + r.sv() for i in range(n)]
    l = [min(o[i], c[i]) + r.sv() for i in range(n)]
    v = [r.uv() for _ in range(n)] if (r.flags & F_VOL) else [0] * n
    return list(zip(ts, o, h, l, c, v))


# ----------------------------------------------------------------------------- helpers

def safe_name(sym: str) -> str:
    return "".join(ch if (ch.isalnum() or ch in "-_") else "_" for ch in sym)


def ist_date(ts_min: int) -> str:
    return datetime.fromtimestamp(ts_min * 60, IST).strftime("%Y-%m-%d")


def ist_stamp(ts_min: int) -> str:
    return datetime.fromtimestamp(ts_min * 60, IST).strftime("%d/%m/%y %I:%M %p IST")


def to_bar(ts_sec, o, h, l, c, v) -> tuple | None:
    try:
        if o is None or h is None or l is None or c is None:
            return None
        o, h, l, c = float(o), float(h), float(l), float(c)
        if not all(math.isfinite(x) and x > 0 for x in (o, h, l, c)):
            return None
        vol = int(round(float(v or 0)))
        ts_min = int(float(ts_sec) // 60)
        return (ts_min, int(round(o * 100)), int(round(h * 100)), int(round(l * 100)),
                int(round(c * 100)), max(0, vol))
    except Exception:
        return None


def parse_ts_any(v) -> float | None:
    if v is None:
        return None
    if isinstance(v, (int, float)):
        x = float(v)
        return x / 1000.0 if x > 1e12 else x
    s = str(v).strip()
    if not s:
        return None
    try:
        return float(s) / 1000.0 if float(s) > 1e12 else float(s)
    except ValueError:
        pass
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=IST)
        return dt.timestamp()
    except ValueError:
        for fmt in ("%Y-%m-%d %H:%M:%S", "%d-%m-%Y %H:%M", "%Y-%m-%d %H:%M"):
            try:
                return datetime.strptime(s, fmt).replace(tzinfo=IST).timestamp()
            except ValueError:
                continue
    return None


def load_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


# ----------------------------------------------------------------------------- sources

def bars_from_recent(path: Path, verbose=True) -> dict[str, list[tuple]]:
    out: dict[str, list[tuple]] = {}
    d = load_json(path)
    if not isinstance(d, dict) or not isinstance(d.get("series"), dict):
        if verbose:
            print("  recent: %s missing or has no series" % path)
        return out
    if d.get("interval") not in (None, "5m"):
        if verbose:
            print("  recent: interval %r is not 5m - skipped" % d.get("interval"))
        return out
    for key, s in d["series"].items():
        if not isinstance(s, dict):
            continue
        ts = s.get("t") or []
        o, h, l, c, v = (s.get(k) or [] for k in ("o", "h", "l", "c", "v"))
        bars = []
        n = len(ts)
        for i in range(n):
            def g(arr):
                return arr[i] if i < len(arr) else None
            b = to_bar(ts[i], g(o), g(h), g(l), g(c), g(v))
            if b:
                bars.append(b)
        if not bars:
            continue
        cid = key[:-3] if key.upper().endswith((".NS", ".BO")) else key
        out.setdefault(cid, []).extend(bars)
    if verbose:
        print("  recent: %d symbols, %d bars from %s" % (len(out), sum(len(x) for x in out.values()), path))
    return out


def bars_from_parquet(dirpath: Path, verbose=True) -> dict[str, list[tuple]]:
    out: dict[str, list[tuple]] = {}
    if not dirpath or not dirpath.exists():
        return out
    try:
        import pyarrow.parquet as pq
    except Exception as e:  # noqa: BLE001
        if verbose:
            print("  parquet: pyarrow not available (%s) - accumulated index bars skipped" % type(e).__name__)
        return out
    for f in sorted(dirpath.glob("*.parquet")):
        try:
            t = pq.read_table(f)
            cols = {c: t.column(c).to_pylist() for c in t.column_names}
            syms = cols.get("symbol") or []
            ts = cols.get("ts") or []
            sym = ""
            for x in syms:
                if x:
                    sym = str(x)
                    break
            if not sym:
                continue
            bars = []
            n = len(ts)
            for i in range(n):
                tsec = parse_ts_any(ts[i])
                if tsec is None:
                    continue
                o = cols.get("open", [None] * n)[i]
                h = cols.get("high", [None] * n)[i]
                l = cols.get("low", [None] * n)[i]
                c = cols.get("close", [None] * n)[i]
                v = cols.get("volume", [0] * n)[i] if "volume" in cols else 0
                b = to_bar(tsec, o, h, l, c, v)
                if b:
                    bars.append(b)
            if bars:
                out.setdefault(sym, []).extend(bars)
        except Exception as e:  # noqa: BLE001
            if verbose:
                print("  parquet: %s unreadable (%s)" % (f.name, type(e).__name__))
    if verbose:
        print("  parquet: %d symbols, %d bars from %s" % (len(out), sum(len(x) for x in out.values()), dirpath))
    return out


def bars_from_raw_dir(dirpath: Path, verbose=True) -> dict[str, list[tuple]]:
    """Colab output: manifest.json {"files": {"RELIANCE": "RELIANCE.csv"}} or <SYMBOL>.csv.

    CSV columns (case-insensitive): ts/timestamp/datetime, open/o, high/h, low/l, close/c, volume/v.
    """
    out: dict[str, list[tuple]] = {}
    if not dirpath or not dirpath.exists():
        return out
    man = load_json(dirpath / "manifest.json") or {}
    files = man.get("files") if isinstance(man, dict) else None
    pairs: list[tuple[str, Path]] = []
    if isinstance(files, dict) and files:
        for sym, fn in files.items():
            p = dirpath / str(fn)
            if p.exists():
                pairs.append((str(sym), p))
    else:
        for p in sorted(dirpath.glob("*.csv")):
            pairs.append((p.stem, p))
    for sym, p in pairs:
        try:
            with p.open(newline="", encoding="utf-8-sig") as fh:
                rd = csv.DictReader(fh)
                fields = {k.strip().lower(): k for k in (rd.fieldnames or []) if k}
                def col(row, *names):
                    for nm in names:
                        if nm in fields:
                            return row.get(fields[nm])
                    return None
                bars = []
                for row in rd:
                    tsec = parse_ts_any(col(row, "ts", "timestamp", "datetime", "date", "time"))
                    if tsec is None:
                        continue
                    b = to_bar(tsec, col(row, "open", "o"), col(row, "high", "h"),
                               col(row, "low", "l"), col(row, "close", "c"),
                               col(row, "volume", "v", "vol") or 0)
                    if b:
                        bars.append(b)
            if bars:
                out.setdefault(sym, []).extend(bars)
        except Exception as e:  # noqa: BLE001
            if verbose:
                print("  raw-dir: %s unreadable (%s)" % (p.name, type(e).__name__))
    if verbose:
        print("  raw-dir: %d symbols, %d bars from %s" % (len(out), sum(len(x) for x in out.values()), dirpath))
    return out


def fetch_yahoo_5m(sym: str, range_: str = "60d", timeout: int = 25) -> list[tuple]:
    url = ("https://query1.finance.yahoo.com/v8/finance/chart/"
           + urllib.parse.quote(sym, safe="") + "?interval=5m&range=" + range_ + "&includePrePost=false")
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.loads(r.read().decode("utf-8", "replace"))
    res = ((data.get("chart") or {}).get("result") or [None])[0]
    if not res:
        return []
    ts = res.get("timestamp") or []
    q = (((res.get("indicators") or {}).get("quote") or [None])[0]) or {}
    o, h, l, c, v = (q.get(k) or [] for k in ("open", "high", "low", "close", "volume"))
    bars = []
    for i in range(len(ts)):
        def g(arr):
            return arr[i] if i < len(arr) else None
        b = to_bar(ts[i], g(o), g(h), g(l), g(c), g(v))
        if b:
            bars.append(b)
    return bars


# ----------------------------------------------------------------------------- build

def main() -> int:
    ap = argparse.ArgumentParser(description="Build compact 5-minute intraday chart shards (ASI1).")
    ap.add_argument("--out", default="docs/chart/i", help="output directory (default docs/chart/i)")
    ap.add_argument("--recent", default="docs/intraday_recent.json")
    ap.add_argument("--parquet-dir", default="")
    ap.add_argument("--raw-dir", default="")
    ap.add_argument("--fetch-indices", action="store_true")
    ap.add_argument("--range", default="60d")
    ap.add_argument("--timeout", type=int, default=25)
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()
    verbose = not args.quiet
    outdir = Path(args.out)
    outdir.mkdir(parents=True, exist_ok=True)
    idx_path = outdir / "index.json"
    old = load_json(idx_path) or {}
    old_entries = {e["id"]: e for e in (old.get("symbols") or []) if isinstance(e, dict) and e.get("id")}

    # existing base shards, so re-running keeps older accumulated bars
    merged: dict[str, dict[int, tuple]] = {}
    for sym, ent in old_entries.items():
        fn = outdir / Path(str(ent.get("f") or "")).name
        if not fn.exists():
            continue
        try:
            raw = fn.read_bytes()
            bars = decode_asi(gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw)
            merged.setdefault(sym, {}).update({b[0]: b for b in bars})
        except Exception:
            continue
    if verbose:
        print("  base: %d symbols, %d bars already in %s" % (len(merged), sum(len(x) for x in merged.values()), outdir))

    def add(src: dict[str, list[tuple]]):
        for sym, bars in src.items():
            d = merged.setdefault(sym, {})
            for b in bars:
                d[b[0]] = b

    # order matters: newer / preferred sources overwrite the same timestamp
    if args.parquet_dir:
        add(bars_from_parquet(Path(args.parquet_dir), verbose))
    add(bars_from_recent(Path(args.recent), verbose))
    if args.fetch_indices:
        ok_n = 0
        fail = []
        for sym in INDICES:
            try:
                bars = fetch_yahoo_5m(sym, args.range, args.timeout)
                if bars:
                    add({sym: bars})
                    ok_n += 1
                else:
                    fail.append(sym)
            except Exception as e:  # noqa: BLE001
                fail.append(sym + "(" + type(e).__name__ + ")")
            time.sleep(0.15)
        if verbose:
            print("  yahoo indices: %d/%d fetched%s" % (ok_n, len(INDICES), ("; failed: " + ", ".join(fail)) if fail else ""))
    if args.raw_dir:
        add(bars_from_raw_dir(Path(args.raw_dir), verbose))

    # write shards
    symbols = []
    total_bars = 0
    for sym in sorted(merged):
        d = merged[sym]
        if not d:
            continue
        bars = [d[k] for k in sorted(d)]
        has_vol = any(b[5] and b[5] > 0 for b in bars)
        fn = safe_name(sym) + ".bin.gz"
        payload = gzip.compress(encode_asi(bars, has_vol), compresslevel=9, mtime=0)
        (outdir / fn).write_bytes(payload)
        days = sorted({ist_date(b[0]) for b in bars})
        symbols.append({
            "id": sym,
            "f": "i/" + fn,
            "from": days[0],
            "to": days[-1],
            "bars": len(bars),
            "sessions": len(days),
            "v": 1 if has_vol else 0,
            "last": ist_stamp(bars[-1][0]),
            "bytes": len(payload),
        })
        total_bars += len(bars)

    # remove shards that are no longer in the catalog (never delete unrelated files)
    keep = {Path(e["f"]).name for e in symbols}
    for f in outdir.glob("*.bin.gz"):
        if f.name not in keep:
            try:
                f.unlink()
            except OSError:
                pass

    all_from = min((e["from"] for e in symbols), default="")
    all_to = max((e["to"] for e in symbols), default="")
    catalog = {
        "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "interval": "5m",
        "count": len(symbols),
        "bars": total_bars,
        "from": all_from,
        "to": all_to,
        "note": ("5-minute rolling archive: 19 indices (Yahoo 5m, merged with the accumulated "
                 "index parquet when available) and the 60 most-traded names from "
                 "intraday_recent.json, plus any custom Colab bars merged in. Not live, "
                 "unofficial, delayed; index volume is not published. 15m/30m/1h/4h/6h are "
                 "session-anchored resamples of these 5m bars; 1m and custom 13m are not collected."),
        "sources": ("base shards + parquet index history + intraday_recent.json"
                    + (" + Yahoo 5m index refresh" if args.fetch_indices else "")
                    + (" + custom raw-dir" if args.raw_dir else "")),
        "symbols": symbols,
    }
    tmp = idx_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(catalog, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    tmp.replace(idx_path)
    print("build_intraday_archive: %d symbols, %d bars (%s to %s) -> %s" % (
        len(symbols), total_bars, all_from or "-", all_to or "-", idx_path))
    return 0


if __name__ == "__main__":
    try:
        _rc = main()
    except SystemExit as _e:
        if isinstance(_e.code, str):
            print(_e.code, file=sys.stderr)
            _rc = 1
        else:
            _rc = _e.code if isinstance(_e.code, int) else (0 if _e.code is None else 1)
    import os as _os, sys as _sys
    _sys.stdout.flush(); _sys.stderr.flush()
    _os._exit(_rc)
