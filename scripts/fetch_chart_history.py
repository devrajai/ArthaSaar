#!/usr/bin/env python3
"""
fetch_chart_history.py - download raw ten-year daily bars for the chart archive.

This is the slow half of the full chart build and is NOT part of the nightly pipeline. Run it
once (or by hand when a full refresh is wanted), then hand its directory to the builder:

    python scripts/fetch_chart_history.py --out /tmp/chartfetch
    python scripts/build_chart_archive.py --raw-dir /tmp/chartfetch --out docs/chart

It asks Yahoo Finance's public chart endpoint for 10 years of daily OHLCV (split-adjusted) for
every symbol in docs/stock_history.json plus the 19 indices the site charts. Everything is
stdlib. Already-downloaded symbols are skipped, so an interrupted run resumes; a symbol Yahoo
does not know leaves a `.fail` marker (the builder falls back to data/stock_history parquet for
those). Nothing here needs an API key.

Options
    --out DIR          required; raw files land in DIR/raw/ (default layout)
    --repo DIR         repository root holding docs/stock_history.json (default: current dir)
    --shard I/N        only fetch every Nth symbol, e.g. 1/3 for three parallel shells
    --workers N        parallel requests (default 8; keep it modest, Yahoo rate-limits)
    --indices-only     fetch just the 19 indices (fast way to refresh them)
    --force            refetch symbols whose raw file already exists
    --symbols A,B,C    only these symbols (NSE bases like RELIANCE, or Yahoo ids like ^NSEI)
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
import queue
import random
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
IST = timezone(timedelta(hours=5, minutes=30))

INDICES = [
    ("^NSEI", "Nifty 50"), ("^NSEBANK", "Bank Nifty"), ("^BSESN", "Sensex"),
    ("^INDIAVIX", "India VIX"), ("^CNX100", "Nifty 100"), ("^CNX200", "Nifty 200"),
    ("^NSEMDCP50", "Nifty Midcap 50"), ("^CNXIT", "Nifty IT"), ("^CNXPHARMA", "Nifty Pharma"),
    ("^CNXAUTO", "Nifty Auto"), ("^CNXMETAL", "Nifty Metal"), ("^CNXFMCG", "Nifty FMCG"),
    ("^CNXENERGY", "Nifty Energy"), ("^CNXREALTY", "Nifty Realty"),
    ("^CNXINFRA", "Nifty Infrastructure"), ("^CNXPSUBANK", "Nifty PSU Bank"),
    ("^CNXCONSUM", "Nifty Consumption"), ("^CNXPSE", "Nifty PSE"), ("^CNXMNC", "Nifty MNC"),
]


def list_symbols(repo: Path):
    """[(yahoo_symbol, display_name)] for every stock_history symbol plus the indices."""
    syms, seen = [], set()

    def add(sym, name):
        if sym and sym not in seen:
            seen.add(sym)
            syms.append((sym, name))

    try:
        sh = json.loads((repo / "docs/stock_history.json").read_text(encoding="utf-8"))
        for x in sh.get("symbols") or []:
            k = str(x.get("symbol") or "")
            if k.endswith("_NS"):
                add(k[:-3] + ".NS", None)
            elif k.startswith("^"):
                add(k, None)
    except Exception as e:  # noqa: BLE001
        print("warning: could not read docs/stock_history.json (%s); fetching indices only" % e)
    for s, n in INDICES:
        add(s, n)
    return syms


def fetch_one(sym: str, timeout: int = 25):
    """Returns (payload_dict, None) or (None, error_string)."""
    for attempt in range(6):
        host = "query1" if attempt % 2 == 0 else "query2"
        u = ("https://%s.finance.yahoo.com/v8/finance/chart/%s?interval=1d&range=10y"
             "&events=div%%2Csplits&includeAdjustedClose=true"
             % (host, urllib.parse.quote(sym, safe="")))
        try:
            req = urllib.request.Request(u, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                d = json.loads(r.read().decode("utf-8"))
            err = (d.get("chart") or {}).get("error")
            if err:
                return None, "yahoo_err:" + str(err)[:60]
            res = (d["chart"].get("result") or [None])[0]
            if not res:
                return None, "no_result"
            ts = res.get("timestamp") or []
            q = ((res.get("indicators") or {}).get("quote") or [{}])[0]
            o, h, l, c, v = q.get("open"), q.get("high"), q.get("low"), q.get("close"), q.get("volume")
            if not ts or not c:
                return None, "empty"
            rows = {}
            for i, t in enumerate(ts):
                try:
                    if c[i] is None or o[i] is None or h[i] is None or l[i] is None:
                        continue
                    dstr = datetime.fromtimestamp(t, IST).date().isoformat()
                    rows[dstr] = [round(float(o[i]), 2), round(float(h[i]), 2),
                                  round(float(l[i]), 2), round(float(c[i]), 2),
                                  int(v[i] or 0) if v and i < len(v) else 0]
                except (TypeError, ValueError, IndexError):
                    continue
            if not rows:
                return None, "no_rows"
            dates = sorted(rows)
            meta = res.get("meta") or {}
            out = {
                "sym": sym,
                "name": meta.get("shortName") or meta.get("longName") or sym,
                "d": dates,
                "o": [rows[x][0] for x in dates], "h": [rows[x][1] for x in dates],
                "l": [rows[x][2] for x in dates], "c": [rows[x][3] for x in dates],
                "v": [rows[x][4] for x in dates],
            }
            return out, None
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None, "404"
            if e.code in (429, 999, 502, 503) and attempt < 5:
                time.sleep(2 + attempt * 3 + random.random() * 2)
                continue
            if attempt >= 5:
                return None, "http:" + str(e.code)
            time.sleep(0.6 + attempt * 1.2)
        except Exception as e:  # noqa: BLE001
            if attempt >= 5:
                return None, "err:" + str(e)[:80]
            time.sleep(0.6 + attempt * 1.2)
    return None, "rate_limited"


def main() -> int:
    ap = argparse.ArgumentParser(description="Fetch raw 10y daily bars for the chart archive.")
    ap.add_argument("--out", required=True, help="directory to write raw/*.json.gz into")
    ap.add_argument("--repo", default=".", help="repo root (for docs/stock_history.json)")
    ap.add_argument("--shard", default="0/1", help="i/n shard selector (default 0/1 = everything)")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--indices-only", action="store_true")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--symbols", default="", help="comma-separated symbols to fetch")
    args = ap.parse_args()

    base = Path(args.out)
    raw = base / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    try:
        shard_idx, shard_cnt = [int(x) for x in args.shard.split("/")]
        if shard_cnt < 1 or not (0 <= shard_idx < shard_cnt):
            raise ValueError
    except ValueError:
        print("bad --shard %r (expected i/n with 0 <= i < n)" % args.shard)
        return 1

    index_set = {s for s, _ in INDICES}
    if args.symbols:
        want = [x.strip() for x in args.symbols.split(",") if x.strip()]
        syms = []
        for w in want:
            if w.startswith("^"):
                nm = next((n for s, n in INDICES if s == w), None)
                syms.append((w, nm))
            else:
                syms.append((w if w.endswith(".NS") else w + ".NS", None))
    else:
        syms = list_symbols(Path(args.repo))
        if args.indices_only:
            syms = [x for x in syms if x[0] in index_set]

    todo = [x for i, x in enumerate(syms) if i % shard_cnt == shard_idx]
    q = queue.Queue()
    for s, n in todo:
        fp = raw / (urllib.parse.quote(s, safe="") + ".json.gz")
        if args.force:
            for old in (fp, fp.with_suffix(".fail")):
                try:
                    old.unlink()
                except FileNotFoundError:
                    pass
        elif fp.exists() or fp.with_suffix(".fail").exists():
            continue
        q.put((s, n))
    print("shard %d/%d: %d to fetch" % (shard_idx, shard_cnt, q.qsize()), flush=True)
    if q.qsize() == 0:
        return 0

    lock = threading.Lock()
    stats = {"ok": 0, "fail": 0, "bars": 0}
    fails = []
    t0 = time.time()

    def worker():
        while True:
            try:
                sym, _nm = q.get_nowait()
            except queue.Empty:
                return
            data, err = fetch_one(sym)
            fp = raw / (urllib.parse.quote(sym, safe="") + ".json.gz")
            if data:
                tmp = fp.with_name(fp.name + ".tmp")
                with gzip.open(tmp, "wt", encoding="utf-8") as f:
                    json.dump(data, f, separators=(",", ":"))
                os.replace(tmp, fp)
                with lock:
                    stats["ok"] += 1
                    stats["bars"] += len(data["d"])
            else:
                with lock:
                    stats["fail"] += 1
                    fails.append((sym, err))
                fp.with_suffix(".fail").write_text(str(err) + "\n", encoding="utf-8")
            with lock:
                n = stats["ok"] + stats["fail"]
                if n % 100 == 0:
                    print("  %d done (%d ok, %d failed, %.0fs)"
                          % (n, stats["ok"], stats["fail"], time.time() - t0), flush=True)
            time.sleep(0.015 + random.random() * 0.02)
            q.task_done()

    threads = [threading.Thread(target=worker, daemon=True) for _ in range(max(1, args.workers))]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    print("DONE ok=%d fail=%d bars=%d elapsed=%.0fs" %
          (stats["ok"], stats["fail"], stats["bars"], time.time() - t0), flush=True)
    if fails:
        print("  failed sample:", fails[:10])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
