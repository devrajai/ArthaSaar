#!/usr/bin/env python3
"""
build_chart_archive.py - compact daily OHLCV + open-interest shards for the chart window.

WHY A BINARY FORMAT
The chart window needs ten years of daily bars for every NSE symbol (plus indices). Stored as
JSON that is 18-20 bytes per bar even after gzip - roughly 90-100 MB for ~5 million bars, which
does not fit beside the rest of the static site inside Vercel's 100 MB source-upload limit.

This script stores one gzipped binary file per instrument under docs/chart/s/. Columns are
delta-encoded as varints:

    dates    epoch-day gaps
    close    delta from the previous close (zigzag)
    open     delta from the previous close (zigzag)
    high     high minus max(open, close) (zigzag)
    low      low minus min(open, close) (zigzag)
    volume   varint, only when the instrument has volume
    stock OI sparse (bar index delta, futures OI) when available
    index OI sparse (bar index delta, call OI, put OI, PCR x1000, max pain) when available

The browser fetches only the one instrument it is drawing (~8-20 KB), inflates it with the
native DecompressionStream('gzip') and decodes the varints in a few milliseconds. No chart
library, no third-party request.

PRICES ARE PAISE, NOT FLOATS. Every OHLC value is rounded to two decimals and stored as an
integer number of paise, so the decoder never inherits binary floating point drift.

SOURCES
  raw-dir      per-symbol JSON from scripts/fetch_chart_history.py (Yahoo daily 10y, split
               adjusted, 3,093 of 3,552 symbols + all indices on 25 Dec 2026).
  fallback     symbols Yahoo no longer knows (delisted / renamed / 478 extras): read from
               data/stock_history/<SYM>_NS.parquet. Those start in 2019 at best and are NOT
               split adjusted - the index marks them src="p" and the chart says so.
  OI           data/fo/stock_oi_history.json.gz (futures OI 2019-2026, 357 F&O symbols) and
               data/oi/oi_history.parquet (NIFTY / BANKNIFTY call OI, put OI, PCR, max pain).

MODES
  full build with Yahoo raw files:
      python scripts/build_chart_archive.py --raw-dir /path/to/chartfetch --out docs/chart

  nightly update (CI): keep the ten-year Yahoo history already in docs/chart and only append
  sessions that are newer in data/stock_history, plus refresh OI. Indices are refreshed from
  Yahoo when --refresh-indices is passed (a one-month daily fetch for the 19 indices, a few
  cheap requests) and otherwise only the three in docs/index_history.json can advance. A
  symbol whose new close jumps more than 30% away from the archive's previous close is left
  untouched: that is almost always a split/bonus the raw parquet has not adjusted, and mixing
  the two would draw a fake crash. With --repair-skipped those few symbols are re-fetched from
  Yahoo in full (split-adjusted), so a corporate action cannot freeze a chart forever.

      python scripts/build_chart_archive.py --update --out docs/chart \\
          --refresh-indices --repair-skipped

PyArrow is required for any mode that reads parquet (fallback symbols, --update). The script
exits non-zero with a clear message if it is missing instead of silently doing nothing.
"""

from __future__ import annotations

import argparse
import gzip
import json
import math
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

MAGIC = b"ASC1"
EPOCH_ORD = date(1970, 1, 1).toordinal()
F_VOL, F_SOI, F_IOI, F_FALLBACK = 1, 2, 4, 8
PAISE = 100.0
# Yahoo rejects the default urllib agent; the browser string is the one the rest of the repo uses.
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
IST = timezone(timedelta(hours=5, minutes=30))

INDICES = [
    ("^NSEI", "Nifty 50", "NSE", ["NIFTY", "NIFTY 50", "NIFTY50"]),
    ("^NSEBANK", "Bank Nifty", "NSE", ["BANKNIFTY", "BANK NIFTY", "NIFTY BANK"]),
    ("^BSESN", "Sensex", "BSE", ["SENSEX", "BSE SENSEX"]),
    ("^INDIAVIX", "India VIX", "NSE", ["INDIA VIX", "VIX"]),
    ("^CNX100", "Nifty 100", "NSE", []),
    ("^CNX200", "Nifty 200", "NSE", []),
    ("^NSEMDCP50", "Nifty Midcap 50", "NSE", ["MIDCAP 50"]),
    ("^CNXIT", "Nifty IT", "NSE", ["NIFTY IT"]),
    ("^CNXPHARMA", "Nifty Pharma", "NSE", ["NIFTY PHARMA"]),
    ("^CNXAUTO", "Nifty Auto", "NSE", ["NIFTY AUTO"]),
    ("^CNXMETAL", "Nifty Metal", "NSE", ["NIFTY METAL"]),
    ("^CNXFMCG", "Nifty FMCG", "NSE", ["NIFTY FMCG"]),
    ("^CNXENERGY", "Nifty Energy", "NSE", ["NIFTY ENERGY"]),
    ("^CNXREALTY", "Nifty Realty", "NSE", ["NIFTY REALTY"]),
    ("^CNXINFRA", "Nifty Infrastructure", "NSE", ["NIFTY INFRA"]),
    ("^CNXPSUBANK", "Nifty PSU Bank", "NSE", ["NIFTY PSU BANK"]),
    ("^CNXCONSUM", "Nifty Consumption", "NSE", ["NIFTY CONSUMPTION"]),
    ("^CNXPSE", "Nifty PSE", "NSE", ["NIFTY PSE"]),
    ("^CNXMNC", "Nifty MNC", "NSE", ["NIFTY MNC"]),
]
INDEX_META = {s: (n, e, a) for s, n, e, a in INDICES}


# ----------------------------------------------------------------------------- encoding

def uv(out: bytearray, n: int) -> None:
    if n < 0:
        raise ValueError("unsigned varint got %r" % (n,))
    while n >= 0x80:
        out.append((n & 0x7F) | 0x80)
        n >>= 7
    out.append(n)


def sv(out: bytearray, n: int) -> None:
    uv(out, (n << 1) if n >= 0 else ((-n << 1) - 1))


def encode_record(rec: dict) -> bytes:
    dates = rec["dates"]
    n = len(dates)
    if n < 1:
        raise ValueError("record has no bars")
    o, h, l, c, v = rec["o"], rec["h"], rec["l"], rec["c"], rec["v"]
    flags = 0
    if rec.get("hasVolume"):
        flags |= F_VOL
    if rec.get("soi"):
        flags |= F_SOI
    if rec.get("ioi"):
        flags |= F_IOI
    if rec.get("src") == "p":
        flags |= F_FALLBACK

    out = bytearray(MAGIC)
    out.append(flags)
    uv(out, n)

    uv(out, dates[0])
    for i in range(1, n):
        uv(out, dates[i] - dates[i - 1])

    uv(out, c[0])
    for i in range(1, n):
        sv(out, c[i] - c[i - 1])

    for i in range(n):
        prev = c[i - 1] if i else c[0]
        sv(out, o[i] - prev)

    for i in range(n):
        sv(out, h[i] - max(o[i], c[i]))
    for i in range(n):
        sv(out, l[i] - min(o[i], c[i]))

    if flags & F_VOL:
        for x in v:
            uv(out, x)

    if flags & F_SOI:
        rows = sorted(rec["soi"])
        uv(out, len(rows))
        prev = 0
        for k, (idx, oi) in enumerate(rows):
            uv(out, idx if k == 0 else idx - prev)
            uv(out, oi)
            prev = idx

    if flags & F_IOI:
        rows = sorted(rec["ioi"])
        uv(out, len(rows))
        prev = 0
        for k, (idx, ce, pe, pcr_milli, mp_paise) in enumerate(rows):
            uv(out, idx if k == 0 else idx - prev)
            uv(out, ce)
            uv(out, pe)
            uv(out, pcr_milli)
            uv(out, mp_paise)
            prev = idx

    return gzip.compress(bytes(out), compresslevel=9, mtime=0)


def decode_record(buf: bytes) -> dict:
    if buf[:4] != MAGIC:
        raise ValueError("bad magic %r" % (buf[:4],))
    flags = buf[4]
    pos = 5
    blen = len(buf)

    def ruv() -> int:
        nonlocal pos
        shift = 0
        val = 0
        while True:
            if pos >= blen:
                raise ValueError("truncated varint")
            b = buf[pos]
            pos += 1
            val += (b & 0x7F) << shift
            if not (b & 0x80):
                return val
            shift += 7

    def rsv() -> int:
        n = ruv()
        return (n >> 1) if not (n & 1) else -((n + 1) >> 1)

    n = ruv()
    dates = [0] * n
    d = ruv()
    for i in range(n):
        if i:
            d += ruv()
        dates[i] = d

    closes = [0] * n
    c = ruv()
    closes[0] = c
    for i in range(1, n):
        c += rsv()
        closes[i] = c

    opens = [0] * n
    for i in range(n):
        prev = closes[i - 1] if i else closes[0]
        opens[i] = prev + rsv()

    highs = [0] * n
    for i in range(n):
        highs[i] = max(opens[i], closes[i]) + rsv()
    lows = [0] * n
    for i in range(n):
        lows[i] = min(opens[i], closes[i]) + rsv()

    vols = [ruv() for _ in range(n)] if (flags & F_VOL) else [0] * n

    soi = []
    if flags & F_SOI:
        m = ruv()
        idx = 0
        for k in range(m):
            idx = ruv() if k == 0 else idx + ruv()
            soi.append((idx, ruv()))

    ioi = []
    if flags & F_IOI:
        m = ruv()
        idx = 0
        for k in range(m):
            idx = ruv() if k == 0 else idx + ruv()
            ioi.append((idx, ruv(), ruv(), ruv(), ruv()))

    return {
        "flags": flags, "dates": dates, "o": opens, "h": highs, "l": lows, "c": closes,
        "v": vols, "hasVolume": bool(flags & F_VOL), "soi": soi, "ioi": ioi,
        "src": "p" if (flags & F_FALLBACK) else "y",
    }


# ----------------------------------------------------------------------------- helpers

def iso_to_epoch_day(s: str) -> int:
    return date(int(s[0:4]), int(s[5:7]), int(s[8:10])).toordinal() - EPOCH_ORD


def epoch_day_to_iso(d: int) -> str:
    return date.fromordinal(d + EPOCH_ORD).isoformat()


def gz_text(path: Path) -> str:
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return f.read()


def load_json_maybe_gz(path: Path):
    if not path.exists():
        return None
    if path.suffix == ".gz":
        return json.loads(gz_text(path))
    return json.loads(path.read_text(encoding="utf-8"))


def require_pyarrow():
    try:
        import pyarrow.parquet as pq  # type: ignore
        import pyarrow.compute as pc  # type: ignore
    except Exception as e:  # noqa: BLE001
        raise SystemExit(
            "build_chart_archive: pandas/pyarrow required for parquet input (%s). "
            "Install pyarrow or run the --raw-dir build with fallback JSON files." % e
        )
    return pq, pc


def sanitize_key(sym: str) -> str:
    return re.sub(r"[^A-Za-z0-9]", "_", sym)


def pick_key(rec_id: str, kind: str, used: set) -> str:
    base = "IX_" + sanitize_key(rec_id[1:] if rec_id.startswith("^") else rec_id) \
        if kind == "I" else sanitize_key(rec_id)
    key = base
    n = 2
    while key in used:
        key = base + "_" + str(n)
        n += 1
    used.add(key)
    return "s/" + key + ".bin.gz"


def clean_rows(rows):
    """Sort by date, dedupe, clamp inconsistent high/low. rows: [(iso, o, h, l, c, v)] paise."""
    fixed = 0
    by_date = {}
    for d, o, h, l, c, v in rows:
        if o <= 0 or h <= 0 or l <= 0 or c <= 0:
            continue
        hi = max(h, o, c)
        lo = min(l, o, c)
        if hi != h or lo != l:
            fixed += 1
        by_date[d] = (o, hi, lo, c, max(0, int(v)))
    dates = sorted(by_date)
    out = [(d,) + by_date[d] for d in dates]
    return out, fixed


def record_from_rows(rows, src: str, has_volume: bool = True, stock_oi=None, index_oi=None):
    """rows from clean_rows; stock_oi / index_oi are {iso_date: value} maps."""
    dates_iso = [r[0] for r in rows]
    rec = {
        "dates": [iso_to_epoch_day(d) for d in dates_iso],
        "o": [r[1] for r in rows], "h": [r[2] for r in rows],
        "l": [r[3] for r in rows], "c": [r[4] for r in rows],
        "v": [r[5] for r in rows], "src": src,
        "soi": [], "ioi": [],
    }
    rec["hasVolume"] = bool(has_volume and any(x > 0 for x in rec["v"]))
    if not rec["hasVolume"]:
        rec["v"] = [0] * len(rows)
    if stock_oi:
        rec["soi"] = [(i, int(stock_oi[d])) for i, d in enumerate(dates_iso)
                      if d in stock_oi and stock_oi[d] and stock_oi[d] > 0]
    if index_oi:
        out = []
        for i, d in enumerate(dates_iso):
            x = index_oi.get(d)
            if not x:
                continue
            ce, pe, pcr, mp = x
            out.append((i, int(ce), int(pe), int(round(float(pcr) * 1000)), int(round(float(mp) * 100))))
        rec["ioi"] = out
    return rec


def write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


# ----------------------------------------------------------------------------- loaders

def load_raw_dir(d: Path | None):
    """Returns {base_symbol: payload_dict} from raw/*.json.gz or fallback/*.json.gz."""
    out = {}
    if not d or not d.exists():
        return out
    for f in sorted(d.glob("*.json.gz")):
        try:
            payload = json.loads(gz_text(f))
        except Exception as e:  # noqa: BLE001
            print("  skip unreadable %s: %s" % (f.name, e))
            continue
        sym = str(payload.get("sym") or "")
        if not sym:
            continue
        base = sym[:-3] if sym.endswith(".NS") else sym
        out[base] = payload
    return out


def rows_from_payload(payload):
    ds = payload.get("d") or []
    o, h, l, c, v = payload.get("o") or [], payload.get("h") or [], payload.get("l") or [], payload.get("c") or [], payload.get("v") or []
    rows = []
    n = min(len(ds), len(o), len(h), len(l), len(c))
    for i in range(n):
        try:
            op, hi, lo, cl = float(o[i]), float(h[i]), float(l[i]), float(c[i])
        except (TypeError, ValueError):
            continue
        if not all(math.isfinite(x) for x in (op, hi, lo, cl)):
            continue
        vol = int(round(float(v[i]))) if i < len(v) and v[i] is not None else 0
        rows.append((str(ds[i])[:10],
                     int(round(op * PAISE)), int(round(hi * PAISE)),
                     int(round(lo * PAISE)), int(round(cl * PAISE)), vol))
    return rows


def rows_from_parquet(path: Path):
    pq, _pc = require_pyarrow()
    t = pq.read_table(path, columns=["date", "open", "high", "low", "close", "volume"])
    d = t.to_pydict()
    rows = []
    for i in range(t.num_rows):
        dt = d["date"][i]
        if dt is None:
            continue
        if hasattr(dt, "date") and callable(getattr(dt, "date")):
            ds = dt.date().isoformat()
        elif hasattr(dt, "isoformat"):
            ds = dt.isoformat()[:10]
        else:
            ds = str(dt)[:10]
        try:
            op, hi, lo, cl = (float(d["open"][i]), float(d["high"][i]),
                              float(d["low"][i]), float(d["close"][i]))
        except (TypeError, ValueError):
            continue
        if not all(math.isfinite(x) for x in (op, hi, lo, cl)):
            continue
        vol = d["volume"][i]
        vol = int(round(float(vol))) if vol is not None else 0
        rows.append((ds, int(round(op * PAISE)), int(round(hi * PAISE)),
                     int(round(lo * PAISE)), int(round(cl * PAISE)), vol))
    rows, _ = clean_rows(rows)
    return rows


def parquet_max_date(path: Path):
    pq, pc = require_pyarrow()
    t = pq.read_table(path, columns=["date"])
    if t.num_rows == 0:
        return None
    mx = pc.max(t.column(0)).as_py()
    if mx is None:
        return None
    if hasattr(mx, "date") and callable(getattr(mx, "date")):
        return mx.date().isoformat()
    return str(mx)[:10]


def load_stock_oi(path: Path):
    d = load_json_maybe_gz(path) if path.exists() else None
    out = {}
    if not d:
        return out
    for r in d.get("rows") or []:
        try:
            s = str(r["symbol"])
            oi = r.get("oi")
            if oi is None:
                continue
            out.setdefault(s, {})[str(r["date"])[:10]] = int(round(float(oi)))
        except Exception:  # noqa: BLE001
            continue
    return out


def load_index_oi(json_path: Path | None, parquet_path: Path):
    out = {}
    rows = None
    if json_path and json_path.exists():
        rows = json.loads(json_path.read_text(encoding="utf-8"))
    elif parquet_path.exists():
        pq, _pc = require_pyarrow()
        t = pq.read_table(parquet_path, columns=["date", "index", "total_ce_oi", "total_pe_oi", "pcr", "max_pain"])
        d = t.to_pydict()
        rows = []
        for i in range(t.num_rows):
            rows.append({"d": str(d["date"][i])[:10], "i": d["index"][i],
                         "ce": d["total_ce_oi"][i], "pe": d["total_pe_oi"][i],
                         "pcr": d["pcr"][i], "mp": d["max_pain"][i]})
    if not rows:
        return out
    for r in rows:
        if None in (r.get("ce"), r.get("pe"), r.get("pcr"), r.get("mp")):
            continue
        idx = r["i"]
        if idx == "NIFTY":
            idx = "^NSEI"
        elif idx == "BANKNIFTY":
            idx = "^NSEBANK"
        out.setdefault(idx, {})[str(r["d"])[:10]] = (r["ce"], r["pe"], r["pcr"], r["mp"])
    return out


def load_names():
    names, active = {}, set()
    try:
        u = json.loads(Path("docs/universe.json").read_text(encoding="utf-8"))
        for r in u.get("rows") or []:
            s = str(r.get("symbol") or "")
            if s:
                active.add(s)
                if r.get("name"):
                    names[s] = str(r["name"])
    except Exception:  # noqa: BLE001
        pass
    etf = set()
    try:
        e = json.loads(Path("docs/etf.json").read_text(encoding="utf-8"))
        for r in e.get("rows") or []:
            s = str(r.get("symbol") or "")
            if s:
                etf.add(s)
                if s not in names and r.get("name"):
                    names[s] = str(r["name"])
    except Exception:  # noqa: BLE001
        pass
    try:
        sc = json.loads(Path("docs/screener.json").read_text(encoding="utf-8"))
        for r in sc.get("rows") or []:
            s = str(r.get("symbol") or "")
            if s and s not in names and r.get("name"):
                names[s] = str(r["name"])
    except Exception:  # noqa: BLE001
        pass
    return names, active, etf


def stock_symbols():
    d = json.loads(Path("docs/stock_history.json").read_text(encoding="utf-8"))
    out = []
    for x in d.get("symbols") or []:
        s = str(x.get("symbol") or "")
        if s.endswith("_NS"):
            out.append(s[:-3])
    return out


# ----------------------------------------------------------------------------- build

def cmd_build(args) -> int:
    base_dir = Path(args.raw_dir) if args.raw_dir else None
    if base_dir and (base_dir / "raw").is_dir():
        raw_dir = base_dir / "raw"
    else:
        raw_dir = base_dir
    if args.fallback_dir:
        fb_dir = Path(args.fallback_dir)
    elif base_dir and (base_dir / "fallback").is_dir():
        fb_dir = base_dir / "fallback"
    elif raw_dir:
        fb_dir = raw_dir / "fallback"
    else:
        fb_dir = None
    raw = load_raw_dir(raw_dir)
    fallback = load_raw_dir(fb_dir) if fb_dir and fb_dir != raw_dir else {}
    names, active, etf = load_names()
    stock_oi = load_stock_oi(Path(args.stock_oi)) if not args.no_oi else {}
    index_oi = {} if args.no_oi else load_index_oi(
        Path(args.index_oi_json) if args.index_oi_json else None,
        Path(args.index_oi_parquet))
    out_dir = Path(args.out)
    shard_dir = out_dir / "s"
    shard_dir.mkdir(parents=True, exist_ok=True)

    entries = []
    used = set()
    total_bars = 0
    total_bytes = 0
    anomalies = 0
    by_src = {"y": 0, "p": 0}
    kept_files = set()

    def add(rec_id, name, kind, exch, act, aliases, src, rows, soimap, ioidxmap, has_vol):
        nonlocal anomalies, total_bars, total_bytes
        rows, fixed = clean_rows(rows)
        anomalies += fixed
        n = len(rows)
        by_src[src] = by_src.get(src, 0) + 1
        if n == 0:
            # still list it so search finds every symbol; the chart says there are no bars
            ent = {"id": rec_id, "n": name, "k": kind, "e": exch, "u": 1 if act else 0,
                   "f": "", "b": 0, "from": "", "to": "", "v": 0, "oi": 0, "src": src}
            if aliases:
                ent["a"] = aliases
            entries.append(ent)
            return
        rec = record_from_rows(rows, src, has_volume=has_vol,
                               stock_oi=soimap.get(rec_id), index_oi=ioidxmap.get(rec_id))
        blob = encode_record(rec)
        rel = pick_key(rec_id, kind, used)
        write_atomic(out_dir / rel, blob)
        kept_files.add(Path(rel).name)
        total_bars += n
        total_bytes += len(blob)
        ent = {
            "id": rec_id, "n": name, "k": kind, "e": exch, "u": 1 if act else 0,
            "f": rel, "b": n, "from": rows[0][0], "to": rows[-1][0],
            "v": 1 if rec["hasVolume"] else 0,
            "oi": 2 if rec["ioi"] else (1 if rec["soi"] else 0),
            "src": src,
        }
        if aliases:
            ent["a"] = aliases
        entries.append(ent)

    # ----- stocks
    skipped = []
    for base in stock_symbols():
        p = raw.get(base) or fallback.get(base)
        src = "y" if base in raw else "p"
        if p is not None:
            rows = rows_from_payload(p)
        else:
            pqp = Path("data/stock_history") / (base + "_NS.parquet")
            if not pqp.exists():
                skipped.append(base)
                continue
            rows = rows_from_parquet(pqp)
        name = names.get(base) or (p or {}).get("name") or base
        add(base, str(name), "S", "NSE", base in active, None, src, rows, stock_oi, index_oi, True)

    # ----- indices
    idx_hist = {}
    try:
        ih = json.loads(Path("docs/index_history.json").read_text(encoding="utf-8"))
        for x in ih.get("indices") or []:
            idx_hist[x.get("symbol")] = x
    except Exception:  # noqa: BLE001
        pass
    for sym, disp, exch, aliases in INDICES:
        p = raw.get(sym)
        if p is not None:
            rows = rows_from_payload(p)
            src = "y"
            name = disp
        elif sym in idx_hist and idx_hist[sym].get("daily"):
            rows = [(r[0], int(round(float(r[1]) * PAISE)), int(round(float(r[2]) * PAISE)),
                     int(round(float(r[3]) * PAISE)), int(round(float(r[4]) * PAISE)), 0)
                    for r in idx_hist[sym]["daily"]]
            src = "p"
            name = disp
        else:
            skipped.append(sym)
            continue
        add(sym, name, "I", exch, True, aliases, src, rows, stock_oi, index_oi, False)

    # remove stale shards
    for f in shard_dir.glob("*.bin.gz"):
        if f.name not in kept_files:
            f.unlink()

    entries.sort(key=lambda e: (0 if e["k"] == "I" else 1, e["id"]))
    index = {
        "v": 1,
        "built": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "count": len(entries),
        "bars": total_bars,
        "bytes": total_bytes,
        "note": (
            "Daily EOD bars, not live. src=y: Yahoo Finance 10y, split-adjusted; src=p: local "
            "archive (shorter, splits not adjusted). OI: 1 = NSE futures OI (F&O symbols only), "
            "2 = NSE index option call/put OI + PCR + max pain (Nifty, Bank Nifty)."
        ),
        "symbols": entries,
    }
    write_atomic(out_dir / "index.json", json.dumps(index, separators=(",", ":")).encode("utf-8"))
    print("built %d instruments, %d bars, %.2f MB shards (+index %.0f KB)"
          % (len(entries), total_bars, total_bytes / 1e6,
             (out_dir / "index.json").stat().st_size / 1024))
    print("  sources: yahoo=%d parquet-fallback=%d skipped=%d | high/low anomalies clamped=%d"
          % (by_src.get("y", 0), by_src.get("p", 0), len(skipped), anomalies))
    if skipped:
        print("  skipped sample:", skipped[:12])
    return 0


# ----------------------------------------------------------------------------- update

def decode_file(path: Path) -> dict:
    with gzip.open(path, "rb") as f:
        return decode_record(f.read())


def merge_continuity_ok(last_close_paise: int, first_new_close_paise: int) -> bool:
    if last_close_paise <= 0:
        return True
    ratio = first_new_close_paise / last_close_paise
    return 0.70 <= ratio <= 1.40


def keep_entry_fields(ent: dict) -> dict:
    return {k: ent[k] for k in ent if k not in ("f",)}


def chain_continuity_ok(prev_close_paise: int, rows) -> bool:
    """True when every row in `rows` is an ordinary daily move from the one before it."""
    last = prev_close_paise
    for r in rows:
        if not merge_continuity_ok(last, r[4]):
            return False
        last = r[4]
    return True


def yahoo_daily_rows(sym: str, rng: str = "10y", timeout: int = 20):
    """Fetch daily bars for one Yahoo symbol as paise rows. Raises when all retries fail."""
    last_err = None
    for attempt in range(3):
        host = "query1" if attempt % 2 == 0 else "query2"
        url = ("https://%s.finance.yahoo.com/v8/finance/chart/%s?interval=1d&range=%s"
               "&events=div%%2Csplits&includeAdjustedClose=true"
               % (host, urllib.parse.quote(sym, safe=""), rng))
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                d = json.loads(r.read().decode("utf-8"))
            err = (d.get("chart") or {}).get("error")
            if err:
                raise ValueError("yahoo error: %s" % (err,))
            res = (d["chart"].get("result") or [None])[0]
            if not res:
                raise ValueError("yahoo returned no result")
            ts = res.get("timestamp") or []
            q = ((res.get("indicators") or {}).get("quote") or [{}])[0]
            o, h, l, c, v = (q.get("open") or [], q.get("high") or [], q.get("low") or [],
                             q.get("close") or [], q.get("volume") or [])
            by_date = {}
            for i, t in enumerate(ts):
                try:
                    if i >= len(c) or None in (o[i], h[i], l[i], c[i]):
                        continue
                    ds = datetime.fromtimestamp(t, IST).date().isoformat()
                    vol = int(round(float(v[i] or 0))) if i < len(v) else 0
                    by_date[ds] = (ds, int(round(float(o[i]) * PAISE)), int(round(float(h[i]) * PAISE)),
                                   int(round(float(l[i]) * PAISE)), int(round(float(c[i]) * PAISE)), vol)
                except (TypeError, ValueError, IndexError):
                    continue
            if not by_date:
                raise ValueError("yahoo returned no rows")
            return [by_date[k] for k in sorted(by_date)]
        except Exception as e:  # noqa: BLE001
            last_err = e
            time.sleep(0.8 + attempt * 1.5)
    raise RuntimeError("yahoo fetch failed for %s: %s" % (sym, last_err))


def cmd_update(args) -> int:
    out_dir = Path(args.out)
    idx_path = out_dir / "index.json"
    if not idx_path.exists():
        print("build_chart_archive --update: %s missing - run the full build first" % idx_path)
        return 1
    index = json.loads(idx_path.read_text(encoding="utf-8"))
    entries = index.get("symbols") or []
    by_id = {e["id"]: e for e in entries}
    stock_oi = {} if args.no_oi else load_stock_oi(Path(args.stock_oi))
    index_oi = {} if args.no_oi else load_index_oi(
        Path(args.index_oi_json) if args.index_oi_json else None, Path(args.index_oi_parquet))

    idx_hist = {}
    try:
        ih = json.loads(Path("docs/index_history.json").read_text(encoding="utf-8"))
        for x in ih.get("indices") or []:
            idx_hist[x.get("symbol")] = x
    except Exception:  # noqa: BLE001
        pass

    # docs/stock_history.json says how far each per-symbol parquet has got. Reading it first
    # keeps the nightly job from opening ~3,500 parquet files that have nothing new to add.
    hist_to = {}
    try:
        sh = json.loads(Path("docs/stock_history.json").read_text(encoding="utf-8"))
        for x in sh.get("symbols") or []:
            s = str(x.get("symbol") or "")
            if s.endswith("_NS") and x.get("to"):
                hist_to[s[:-3]] = str(x.get("to"))[:10]
    except Exception:  # noqa: BLE001
        pass

    # Full 10y fetch for the 19 indices. It is 19 small requests and the only free way to
    # keep sector indices (which no other file carries) current after the first build.
    fresh_index = {}
    if args.refresh_indices:
        for sym, _disp, _exch, _al in INDICES:
            try:
                fresh_index[sym] = yahoo_daily_rows(sym, "10y")
            except Exception as e:  # noqa: BLE001
                print("  index refresh failed for %s: %s" % (sym, e))
        print("  index refresh: Yahoo answered for %d/%d indices" % (len(fresh_index), len(INDICES)))

    changed = 0
    repaired = 0
    added = 0
    skipped_split = []
    skipped_repair = []

    def save_entry(ent, rec):
        blob = encode_record(rec)
        write_atomic(out_dir / ent["f"], blob)
        ent["b"] = len(rec["dates"])
        ent["from"] = epoch_day_to_iso(rec["dates"][0])
        ent["to"] = epoch_day_to_iso(rec["dates"][-1])
        ent["v"] = 1 if rec.get("hasVolume") else 0
        ent["oi"] = 2 if rec.get("ioi") else (1 if rec.get("soi") else 0)

    def repair_stock(ent):
        """A split or bad print broke continuity: re-fetch the whole 10y series from Yahoo."""
        nonlocal repaired
        sym = ent["id"]
        try:
            rows = yahoo_daily_rows(sym + ".NS", "10y")
        except Exception as e:  # noqa: BLE001
            skipped_repair.append(sym)
            print("  repair failed for %s: %s" % (sym, e))
            return
        rec = record_from_rows(rows, "y", has_volume=True, stock_oi=stock_oi.get(sym))
        ent["src"] = "y"
        save_entry(ent, rec)
        repaired += 1

    for ent in list(entries):
        try:
            if ent["k"] == "S":
                sym = ent["id"]
                if not ent.get("f"):
                    continue  # placeholder with no bars; only a full build can fill it
                if sym in hist_to and hist_to[sym] <= (ent.get("to") or ""):
                    continue
                pqp = Path("data/stock_history") / (sym + "_NS.parquet")
                if not pqp.exists():
                    continue
                maxd = hist_to.get(sym) or parquet_max_date(pqp)
                if not maxd or maxd <= (ent.get("to") or ""):
                    continue
                rows = rows_from_parquet(pqp)
                new_rows = [r for r in rows if r[0] > ent["to"]]
                if not new_rows:
                    continue
                rec = decode_file(out_dir / ent["f"])
                if not chain_continuity_ok(rec["c"][-1], new_rows):
                    skipped_split.append(sym)
                    if args.repair_skipped:
                        repair_stock(ent)
                    continue
                dates = [epoch_day_to_iso(x) for x in rec["dates"]]
                old_n = len(dates)
                old_oi = load_stock_oi_for(sym, {}, rec, dates)
                for r in new_rows:
                    dates.append(r[0])
                    rec["o"].append(r[1]); rec["h"].append(r[2])
                    rec["l"].append(r[3]); rec["c"].append(r[4])
                if rec.get("hasVolume"):
                    rec["v"].extend(r[5] for r in new_rows)
                else:
                    # an instrument whose old bars carried no volume can still gain one
                    had_vol = any(r[5] > 0 for r in new_rows)
                    rec["v"] = [0] * old_n + ([r[5] for r in new_rows] if had_vol else [0] * len(new_rows))
                    rec["hasVolume"] = had_vol
                rec["dates"] = [iso_to_epoch_day(d) for d in dates]
                dset = set(dates)
                merged = dict(old_oi)
                for d, oi in (stock_oi.get(sym) or {}).items():
                    if d in dset:
                        merged[d] = int(oi)
                rec["soi"] = [(i, int(merged[d])) for i, d in enumerate(dates)
                              if merged.get(d) and merged[d] > 0]
                save_entry(ent, rec)
                changed += 1

            elif ent["k"] == "I":
                sym = ent["id"]
                if not ent.get("f"):
                    continue
                rec = None
                dates = None
                touched = False

                def load_rec():
                    nonlocal rec, dates
                    if rec is None:
                        rec = decode_file(out_dir / ent["f"])
                        dates = [epoch_day_to_iso(x) for x in rec["dates"]]

                # New index sessions: Yahoo (when --refresh-indices answered) plus, for the three
                # headline indices, docs/index_history.json as an offline fallback.
                cand = {}
                for r in fresh_index.get(sym) or []:
                    if r[0] > ent["to"]:
                        cand[r[0]] = r
                if sym in ("^NSEI", "^NSEBANK", "^BSESN") and sym in idx_hist:
                    for r in idx_hist[sym].get("daily") or []:
                        ds = str(r[0])[:10]
                        if ds > ent["to"] and ds not in cand:
                            cand[ds] = (ds, int(round(float(r[1]) * PAISE)), int(round(float(r[2]) * PAISE)),
                                        int(round(float(r[3]) * PAISE)), int(round(float(r[4]) * PAISE)), 0)
                new_rows = [cand[k] for k in sorted(cand)]
                if new_rows:
                    load_rec()
                    if not chain_continuity_ok(rec["c"][-1], new_rows):
                        skipped_split.append(sym)
                        if args.repair_skipped:
                            try:
                                full = yahoo_daily_rows(sym, "10y")
                                newrec = record_from_rows(full, "y", has_volume=False,
                                                          index_oi=index_oi.get(sym))
                                ent["src"] = "y"
                                save_entry(ent, newrec)
                                repaired += 1
                            except Exception as e:  # noqa: BLE001
                                skipped_repair.append(sym)
                                print("  repair failed for %s: %s" % (sym, e))
                        continue
                    for r in new_rows:
                        dates.append(r[0])
                        rec["o"].append(r[1]); rec["h"].append(r[2])
                        rec["l"].append(r[3]); rec["c"].append(r[4]); rec["v"].append(0)
                    rec["dates"] = [iso_to_epoch_day(d) for d in dates]
                    touched = True

                oim = index_oi.get(sym)
                if oim is not None:
                    load_rec()
                    merged_ioi = {}
                    for row in rec.get("ioi") or []:
                        idx = row[0]
                        if 0 <= idx < len(dates):
                            merged_ioi[dates[idx]] = (int(row[1]), int(row[2]), int(row[3]), int(row[4]))
                    dset = set(dates)
                    for d, vals in oim.items():
                        if d in dset:
                            merged_ioi[d] = (int(vals[0]), int(vals[1]),
                                             int(round(float(vals[2]) * 1000)),
                                             int(round(float(vals[3]) * 100)))
                    new_ioi = [(i, merged_ioi[d][0], merged_ioi[d][1],
                                merged_ioi[d][2], merged_ioi[d][3])
                               for i, d in enumerate(dates) if d in merged_ioi]
                    if new_ioi != (rec.get("ioi") or []):
                        rec["ioi"] = new_ioi
                        touched = True
                if touched:
                    save_entry(ent, rec)
                    changed += 1
        except Exception as e:  # noqa: BLE001
            print("  update failed for %s: %s" % (ent.get("id"), e))

    # new symbols that appeared in stock_history.json but are not in the archive yet
    names, active, _etf = load_names()
    for base in stock_symbols():
        if base in by_id:
            continue
        pqp = Path("data/stock_history") / (base + "_NS.parquet")
        if not pqp.exists():
            continue
        rows = rows_from_parquet(pqp)
        if len(rows) < 2:
            continue
        rec = record_from_rows(rows, "p", has_volume=True, stock_oi=stock_oi.get(base))
        rel = pick_key(base, "S", {Path(e["f"]).name[:-7] for e in entries if e.get("f")})
        ent = {
            "id": base, "n": names.get(base) or base, "k": "S", "e": "NSE",
            "u": 1 if base in active else 0, "f": rel, "b": 0, "from": "", "to": "",
            "v": 0, "oi": 0, "src": "p",
        }
        save_entry(ent, rec)
        entries.append(ent)
        by_id[base] = ent
        added += 1

    if changed or added or repaired:
        entries.sort(key=lambda e: (0 if e["k"] == "I" else 1, e["id"]))
        index["v"] = 1
        index["symbols"] = entries
        index["count"] = len(entries)
        index["bars"] = sum(int(e.get("b") or 0) for e in entries)
        index["bytes"] = sum((out_dir / e["f"]).stat().st_size for e in entries
                             if e.get("f") and (out_dir / e["f"]).exists())
        index["built"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        write_atomic(idx_path, json.dumps(index, separators=(",", ":")).encode("utf-8"))
    print("chart archive update: %d refreshed, %d added, %d repaired from Yahoo, "
          "%d split discontinuities%s"
          % (changed, added, repaired, len(skipped_split),
             (" (" + ", ".join(skipped_split[:10]) + ")") if skipped_split else ""))
    if skipped_repair:
        print("  repair failed for: " + ", ".join(skipped_repair[:10]))
    return 0


def load_stock_oi_for(sym: str, stock_oi: dict, rec: dict, dates: list):
    out = {}
    for idx, oi in rec.get("soi") or []:
        if 0 <= idx < len(dates):
            out[dates[idx]] = int(oi)
    for d, oi in (stock_oi.get(sym) or {}).items():
        out[d] = int(oi)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="Build or update the compact chart archive.")
    ap.add_argument("--raw-dir", help="directory with raw/*.json.gz from fetch_chart_history.py")
    ap.add_argument("--fallback-dir", help="directory with fallback/*.json.gz (default raw-dir/fallback)")
    ap.add_argument("--out", default="docs/chart", help="output directory (default docs/chart)")
    ap.add_argument("--update", action="store_true", help="append fresh sessions to an existing archive")
    ap.add_argument("--refresh-indices", action="store_true",
                    help="update mode: fetch daily history for the 19 indices from Yahoo")
    ap.add_argument("--repair-skipped", action="store_true",
                    help="update mode: re-fetch a symbol from Yahoo when a split breaks continuity")
    ap.add_argument("--stock-oi", default="data/fo/stock_oi_history.json.gz")
    ap.add_argument("--index-oi-json", help="pre-converted index OI JSON (local builds without pyarrow)")
    ap.add_argument("--index-oi-parquet", default="data/oi/oi_history.parquet")
    ap.add_argument("--no-oi", action="store_true", help="skip open-interest data")
    args = ap.parse_args()
    if args.update:
        return cmd_update(args)
    if not args.raw_dir:
        print("build_chart_archive: pass --raw-dir (full Yahoo build) or --update (nightly append)")
        return 1
    return cmd_build(args)


if __name__ == "__main__":
    # HARD EXIT GUARD. pyarrow can abort during interpreter teardown on the CI runner
    # ("terminate called without an active exception" -> SIGABRT -> exit 134) AFTER main()
    # has already finished. _exit() skips the teardown that crashes and keeps the real code.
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
