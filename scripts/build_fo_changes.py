#!/usr/bin/env python3
"""build_fo_changes.py - Build docs/fo_changes.json for F&O inclusions & exits watch.

Pure stdlib (no pandas/pyarrow). Reads:
  - data/fo/fo_changes.json          (curated circular-cited additions & exits)
  - docs/stocks.json                 (latest repo snapshot price, RSI, trend, P/E, sector)
  - docs/fo_membership.json.gz       (auto-checked to flip pending -> active / exited)

Follows the repo table contract (columns, rows, total) and keeps missing metrics as null.
Never fabricates prices, lot sizes, or recommendations.
"""
from __future__ import annotations

import argparse
import gzip
import json
import math
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

COLUMNS = [
    "phase", "action", "effective", "symbol", "name", "status",
    "close", "rsi_14", "adx", "trend", "pe", "sector",
    "pre20_ret_pct", "pre20_ann_vol_pct", "pre20_avg_vol",
    "post_bars", "post_ret_pct", "post_ann_vol_pct", "post_avg_vol",
    "circular", "alias",
]


def _iso_from_day(day: int) -> str:
    return (datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(days=int(day))).strftime("%Y-%m-%d")


def decode_asc1_bytes(raw: bytes) -> dict:
    """Mirror of cwDecodeShard() in docs/app.js for daily OHLCV ASC1 shards."""
    if len(raw) < 5 or raw[:4] != b"ASC1":
        raise ValueError("not an ASC1 chart shard")
    flags = raw[4]
    pos = 5
    length = len(raw)

    def ruv() -> int:
        nonlocal pos
        shift = 0
        val = 0
        while True:
            if pos >= length:
                raise ValueError("truncated chart shard")
            b = raw[pos]
            pos += 1
            val += (b & 0x7F) << shift
            shift += 7
            if shift > 63:
                raise ValueError("bad varint")
            if not (b & 0x80):
                return val

    def rsv() -> int:
        n = ruv()
        return -((n + 1) >> 1) if (n & 1) else (n >> 1)

    n = ruv()
    if n <= 0:
        return {"dates": [], "c": [], "v": []}
    days = []
    d = ruv()
    for i in range(n):
        if i:
            d += ruv()
        days.append(d)
    closes = []
    c = ruv()
    closes.append(c)
    for _ in range(1, n):
        c += rsv()
        closes.append(c)
    # skip opens, highs, lows (each n signed varints)
    for _ in range(3 * n):
        rsv()
    vols = [ruv() for _ in range(n)] if (flags & 1) else [0] * n
    return {
        "dates": [_iso_from_day(x) for x in days],
        "c": [x / 100.0 for x in closes],
        "v": vols,
    }


def _window_stats(closes: list[float], vols: list[int]) -> dict:
    ret = None
    if len(closes) >= 2 and closes[0] > 0:
        ret = round((closes[-1] / closes[0] - 1.0) * 100.0, 2)
    ann_vol = None
    lrs = []
    for i in range(1, len(closes)):
        if closes[i - 1] > 0 and closes[i] > 0:
            lrs.append(math.log(closes[i] / closes[i - 1]))
    if len(lrs) >= 5:
        mean = sum(lrs) / len(lrs)
        var = sum((x - mean) ** 2 for x in lrs) / (len(lrs) - 1)
        ann_vol = round(math.sqrt(var) * math.sqrt(252.0) * 100.0, 2)
    nz_vols = [v for v in vols if v and v > 0]
    avg_vol = int(round(sum(nz_vols) / len(nz_vols))) if nz_vols else None
    return {"ret": ret, "vol": ann_vol, "avg_vol": avg_vol}


def compute_window_metrics(shard_path: Path, effective: str, window: int = 20) -> dict:
    empty = {
        "pre_bars": 0, "pre_end_date": None,
        "pre20_ret_pct": None, "pre20_ann_vol_pct": None, "pre20_avg_vol": None,
        "post_bars": 0, "post_end_date": None,
        "post_ret_pct": None, "post_ann_vol_pct": None, "post_avg_vol": None,
    }
    if not effective or not shard_path.exists():
        return empty
    try:
        raw = gzip.decompress(shard_path.read_bytes())
        sh = decode_asc1_bytes(raw)
    except Exception:
        return empty
    dates, cs, vs = sh["dates"], sh["c"], sh["v"]
    pre_idx = [i for i, dt in enumerate(dates) if dt < effective][-window:]
    post_idx = [i for i, dt in enumerate(dates) if dt >= effective][:window]
    if pre_idx:
        st = _window_stats([cs[i] for i in pre_idx], [vs[i] for i in pre_idx])
        empty["pre_bars"] = len(pre_idx)
        empty["pre_end_date"] = dates[pre_idx[-1]]
        empty["pre20_ret_pct"] = st["ret"]
        empty["pre20_ann_vol_pct"] = st["vol"]
        empty["pre20_avg_vol"] = st["avg_vol"]
    if post_idx:
        st = _window_stats([cs[i] for i in post_idx], [vs[i] for i in post_idx])
        empty["post_bars"] = len(post_idx)
        empty["post_end_date"] = dates[post_idx[-1]]
        empty["post_ret_pct"] = st["ret"]
        empty["post_ann_vol_pct"] = st["vol"]
        empty["post_avg_vol"] = st["avg_vol"]
    return empty


def load_stocks_map(path: Path) -> dict[str, dict]:
    if not path.exists():
        return {}
    raw = json.loads(path.read_text(encoding="utf-8")).get("stocks") or {}
    out = {}
    if isinstance(raw, dict):
        for k, v in raw.items():
            if not isinstance(v, dict):
                continue
            sym = str(v.get("symbol") or k.replace(".NS", "")).strip().upper()
            out[sym] = v
    return out


def load_membership_summary(path: Path) -> tuple[str | None, set[str], dict]:
    if not path.exists():
        return None, set(), {"prev": None, "latest": None, "added": [], "removed": []}
    obj = json.loads(gzip.decompress(path.read_bytes()).decode("utf-8"))
    rows = obj.get("rows") or []
    by_day: dict[str, set[str]] = {}
    for r in rows:
        if len(r) >= 2 and r[0] and r[1]:
            by_day.setdefault(str(r[0])[:10], set()).add(str(r[1]).strip().upper())
    dates = sorted(by_day)
    if not dates:
        return None, set(), {"prev": None, "latest": None, "added": [], "removed": []}
    last_d = dates[-1]
    diff = {"prev": None, "latest": last_d, "added": [], "removed": []}
    if len(dates) >= 2:
        prev_d = dates[-2]
        diff["prev"] = prev_d
        diff["added"] = sorted(by_day[last_d] - by_day[prev_d])
        diff["removed"] = sorted(by_day[prev_d] - by_day[last_d])
    return last_d, by_day[last_d], diff


def build(seed_path: Path, stocks_path: Path, mem_path: Path, out_path: Path, chart_dir: Path | None = None) -> dict:
    seed = json.loads(seed_path.read_text(encoding="utf-8"))
    stocks = load_stocks_map(stocks_path)
    mem_date, mem_syms, mem_diff = load_membership_summary(mem_path)
    shards_dir = (chart_dir or Path("docs/chart/s"))

    entries = []
    table_rows = []
    for ev in seed.get("events") or []:
        phase = ev.get("phase") or ""
        action = ev.get("action") or "add"
        eff = ev.get("effective") or ""
        circ = ev.get("circular") or ""
        lot_notice = ev.get("lot_size_notice")
        cond = ev.get("condition") or ""
        for item in ev.get("symbols") or []:
            sym = str(item.get("symbol") or "").strip().upper()
            if not sym:
                continue
            in_fo = sym in mem_syms
            if action == "add":
                status = "active_in_fo" if in_fo else "scheduled"
            else:
                status = "exited_fo" if not in_fo else "scheduled_exit"
            s = stocks.get(sym) or {}
            tech = s.get("tech") or {}
            fund = s.get("fund") or {}
            wm = compute_window_metrics(shards_dir / f"{sym}.bin.gz", eff, window=20)
            rec = {
                "phase": phase,
                "action": action,
                "effective": eff,
                "symbol": sym,
                "name": item.get("name") or s.get("name") or sym,
                "alias": item.get("alias"),
                "status": status,
                "in_fo_latest": in_fo,
                "close": s.get("close"),
                "rsi_14": tech.get("rsi_14"),
                "adx": tech.get("adx"),
                "trend": tech.get("trend"),
                "pe": fund.get("pe"),
                "sector": s.get("sector"),
                "circular": circ,
                "lot_size_notice": lot_notice,
                "condition": cond,
                **wm,
            }
            entries.append(rec)
            table_rows.append([rec.get(c) for c in COLUMNS])

    payload = {
        "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": seed.get("source") or "NSE F&O circulars",
        "membership_as_of": mem_date,
        "membership_count": len(mem_syms),
        "recent_membership_diff": mem_diff,
        "count": len(entries),
        "entries": entries,
        "columns": COLUMNS,
        "rows": table_rows,
        "total": len(table_rows),
        "window_sessions": 20,
        "caveat": (seed.get("caveat") or "") + " Pre/post 20-session return, annualized volatility and average volume are computed from daily chart shards; post-inclusion cells remain blank until sessions on or after the effective date exist.",
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    return payload


def _encode_asc1_test(dates: list[str], closes: list[float], vols: list[int]) -> bytes:
    def wuv(n: int) -> bytes:
        out = bytearray()
        while True:
            b = n & 0x7F
            n >>= 7
            if n:
                out.append(b | 0x80)
            else:
                out.append(b)
                return bytes(out)

    def wsv(x: int) -> bytes:
        return wuv((-x << 1) - 1 if x < 0 else (x << 1))

    buf = bytearray(b"ASC1")
    buf.append(1)  # volume flag
    buf += wuv(len(dates))
    epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)
    days = [(datetime.strptime(dt, "%Y-%m-%d").replace(tzinfo=timezone.utc) - epoch).days for dt in dates]
    for i, d in enumerate(days):
        buf += wuv(d if i == 0 else d - days[i - 1])
    paise = [int(round(c * 100)) for c in closes]
    buf += wuv(paise[0])
    for i in range(1, len(paise)):
        buf += wsv(paise[i] - paise[i - 1])
    for _ in range(3 * len(paise)):
        buf += wsv(0)
    for v in vols:
        buf += wuv(v)
    return bytes(buf)


def self_test() -> int:
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        t = Path(td)
        seed = t / "seed.json"
        seed.write_text(json.dumps({
            "source": "test",
            "caveat": "test",
            "events": [
                {"phase": "P1", "action": "add", "effective": "2026-12-30", "circular": "C1",
                 "symbols": [{"symbol": "CUPID", "name": "Cupid"}, {"symbol": "GROWW", "name": "Groww"}]},
                {"phase": "Exit", "action": "remove", "effective": "2026-12-30", "circular": "C2",
                 "symbols": [{"symbol": "POLYCAB", "name": "Polycab"}]},
            ],
        }), encoding="utf-8")
        st = t / "stocks.json"
        st.write_text(json.dumps({"stocks": {"CUPID.NS": {"symbol": "CUPID", "close": 400.0, "tech": {"rsi_14": 60.0}, "fund": {"pe": 300.0}}}}), encoding="utf-8")
        fm = t / "fo_membership.json.gz"
        fm.write_bytes(gzip.compress(json.dumps({"rows": [["2026-12-21", "POLYCAB"], ["2026-12-30", "CUPID"]]}).encode("utf-8")))
        cd = t / "shards"
        cd.mkdir()
        raw_cupid = _encode_asc1_test(
            ["2026-12-21", "2026-12-22", "2026-12-23", "2026-12-24", "2026-12-28", "2026-12-29", "2026-12-30", "2026-12-31"],
            [100.0, 102.0, 101.0, 104.0, 105.0, 110.0, 112.0, 115.0],
            [1000, 1200, 1100, 1300, 1400, 1500, 2000, 2200],
        )
        (cd / "CUPID.bin.gz").write_bytes(gzip.compress(raw_cupid))
        out = t / "out.json"
        p = build(seed, st, fm, out, chart_dir=cd)
        by_s = {e["symbol"]: e for e in p["entries"]}
        assert by_s["CUPID"]["status"] == "active_in_fo" and by_s["CUPID"]["close"] == 400.0
        assert by_s["CUPID"]["pre_bars"] == 6 and by_s["CUPID"]["pre20_ret_pct"] == 10.0
        assert by_s["CUPID"]["post_bars"] == 2 and by_s["CUPID"]["post_avg_vol"] == 2100
        assert by_s["GROWW"]["status"] == "scheduled" and by_s["GROWW"]["pre_bars"] == 0
        assert by_s["POLYCAB"]["status"] == "exited_fo"
        assert p["total"] == len(p["rows"]) == 3
        assert len(p["rows"][0]) == len(COLUMNS)
    print("build_fo_changes self-test PASS")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Build docs/fo_changes.json from curated NSE F&O circulars.")
    ap.add_argument("--seed", default="data/fo/fo_changes.json")
    ap.add_argument("--stocks", default="docs/stocks.json")
    ap.add_argument("--membership", default="docs/fo_membership.json.gz")
    ap.add_argument("--chart-dir", default="docs/chart/s")
    ap.add_argument("--out", default="docs/fo_changes.json")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    p = build(Path(args.seed), Path(args.stocks), Path(args.membership), Path(args.out), chart_dir=Path(args.chart_dir))
    print(f"fo_changes.json: count={p['count']} | membership_as_of={p['membership_as_of']} ({p['membership_count']} symbols)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
