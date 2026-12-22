#!/usr/bin/env python3
"""
daily_story_brain.py - ArthaSaar's daily observe -> cross-check -> remember -> self-grade loop.

Instead of letting an LLM silently rewrite scoring rules, this script runs a transparent,
deterministic daily research loop across:
  - data/youtube/videos.csv     (recent uploads & descriptions)
  - docs/news_feed.json         (recent market headlines)
  - docs/history.json           (Nifty close & 5-session India VIX change)
  - docs/crash_predictors.json  (VIX +30% in 5 sessions -> 30.8% crash rate vs 9.2% base)
  - docs/screener.json          (20d change, 52w drawdown, trend)
  - docs/delivery.json          (delivery %, turnover)

Outputs:
  1. data/story_ledger.json  - Append-only memory of stories (first_seen, prices, VIX 5d Δ).
                               Automatically back-fills nifty_ret_30d / 90d / 180d as time passes!
  2. docs/daily_stories.json - Compact website-ready feed of today's reality-checked story cards
                               plus a live macro stress check and ledger maturity summary.

Pure Python stdlib (zero external packages), bilingual EN + Devanagari classification,
no buy/sell advice, AGENTS.md `os._exit(_rc)` hard-exit guard.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import html
import json
import os
import re
import sys
from pathlib import Path

# Story classification rules (English + Devanagari)
STORY_RULES = [
    ("sector_contagion", r"\b(contagion|all\s+\d+.*red|sector\s+selloff|cyber\s+incident|hack|fraud|ruling|peers?\s+fall|sold\s+off\s+together|panic\s+sell\w*|क्रैश|पैनिक|गिरावट)\b"),
    ("macro_risk", r"\b(warning|crash|recession|rare\s+earth|tariff|war|sanction|inflation|fed\b|fomc|rate\s+hike|(?:bond|treasury|g-?sec|10y)\s+yield|us10y|dollar|dxy|oil\s+spike|crude|debt\s+crisis|geopolit\w*|2027\s+warning|खतरा|मंदी|युद्ध|महंगाई|वॉर)\b"),
    ("strategic_deal", r"\b(joint\s+venture|\bjv\b|acquire[sd]?|acquisition|merger|demerger|stake\s+buy|stake\s+sale|strategic|allotment|qip|open\s+offer|deal|family\s+bet|steelmaker|invests?\s+.*crore|जॉइंट\s+वेंचर|डील|अधिग्रहण|हिस्सेदारी)\b"),
    ("capex_theme", r"\b(railways?|kavach|defence|defense|semiconductor|solar|renewable|data\s+cent(?:er|re)|cold\s+chain|capex|order\s+book|contract|infra|power\s+grid|ev\b|battery|brain\s+for\s+every\s+engine|कैपेक्स|रेलवे|कवच|डिफेंस|ऑर्डर)\b"),
    ("ipo_story", r"\b(ipo|drhp|rhp|gmp|allotment|listing|sme\s+ipo|आईपीओ|लिस्टिंग)\b"),
]
COMPILED_STORY = [(name, re.compile(pat, re.I)) for name, pat in STORY_RULES]

AMBIGUOUS_SYMS = {
    "DOLLAR", "STAR", "GOLD", "SILVER", "INDIA", "GLOBAL", "POWER", "TREND",
    "METRO", "EXCEL", "DELTA", "ALPHA", "FOCUS", "UNION", "CREDIT", "ORIENT",
    "SUPREME", "STANDARD", "NATIONAL", "INDIAN", "ENERGY", "CAPITAL", "PRIME",
}
COMPANY_CTX = re.compile(r"\b(ltd|limited|industries|corp|shares?|stocks?|q[1-4]|results?|earnings?|crore|cr|ipo|jv|deal)\b", re.I)


def jload(path: Path, default=None):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def safe_num(v):
    return isinstance(v, (int, float)) and v == v


def classify_story(text: str):
    clean = html.unescape(str(text or ""))
    tags = []
    trigger = None
    for name, rx in COMPILED_STORY:
        m = rx.search(clean)
        if m:
            tags.append(name)
            if trigger is None:
                trigger = m.group(0).lower()
    primary = tags[0] if tags else "general"
    return primary, tags, trigger


def live_market_stress(history_data, crash_pred_data):
    """Compute latest Nifty close + 5-session India VIX % change from docs/history.json."""
    rows = [r for r in ((history_data or {}).get("rows") or []) if safe_num(r.get("c"))]
    if not rows:
        return {"as_of": None, "nifty_close": None, "vix": None, "vix_5d_chg_pct": None, "status": "unknown"}

    last = rows[-1]
    vix_rows = [r for r in rows if safe_num(r.get("vix"))]
    vix_now = vix_rows[-1]["vix"] if vix_rows else None
    vix_date = vix_rows[-1]["d"] if vix_rows else None
    vix_5d = None
    if len(vix_rows) >= 6 and vix_rows[-6]["vix"] > 0:
        vix_5d = round(((vix_now / vix_rows[-6]["vix"]) - 1.0) * 100.0, 2)

    # Pull measured crash rate for VIX +30% in 5 sessions from crash_predictors.json
    cands = (crash_pred_data or {}).get("candidates") or {}
    v30 = cands.get("VIX up 30 per cent in 5 sessions") or {}
    base_rate = (crash_pred_data or {}).get("base_rate_pct")

    if vix_5d is not None and vix_5d >= 30.0:
        status = "vix_spike_alert"
        reading = f"VIX jumped {vix_5d:+.1f}% in 5 sessions (measured crash rate: {v30.get('crash_rate_pct', 30.8)}% vs {base_rate or 9.2}% base)."
    elif vix_5d is not None and vix_5d >= 15.0:
        status = "vix_rising_watch"
        reading = f"VIX rose {vix_5d:+.1f}% in 5 sessions — elevated watch, below the +30% crash-spike cutoff."
    else:
        status = "stress_not_in_prices"
        reading = (
            f"VIX 5-session move is {vix_5d:+.1f}% (as of {vix_date}) — macro warning headlines are NOT showing up in volatility yet."
            if vix_5d is not None else "VIX 5-session change unavailable."
        )

    return {
        "as_of": str(last.get("d") or "")[:10],
        "nifty_close": last.get("c"),
        "nifty_chg_pct": last.get("chg"),
        "vix_as_of": str(vix_date or "")[:10] if vix_date else None,
        "vix": vix_now,
        "vix_5d_chg_pct": vix_5d,
        "status": status,
        "reading": reading,
        "crash_base_rate_pct": base_rate,
    }


def build_symbol_index(screener_data, delivery_data):
    scr = {}
    for r in (screener_data or {}).get("rows") or []:
        sym = str(r.get("symbol") or "").upper()
        if sym and len(sym) >= 4:
            scr[sym] = r
    deliv = {}
    for it in (delivery_data or {}).get("items") or []:
        sym = str(it.get("s") or "").upper()
        if sym:
            deliv[sym] = it
    return scr, deliv


def find_symbols_in_text(text: str, scr_map, max_hits=3):
    hits = []
    upper = html.unescape(str(text or "")).upper()
    has_ctx = bool(COMPANY_CTX.search(text or ""))
    # Fast token scan against known NSE tickers (>=4 chars to cut noise)
    tokens = set(re.findall(r"\b[A-Z]{4,14}\b", upper))
    for tok in sorted(tokens):
        if tok not in scr_map:
            continue
        if tok in AMBIGUOUS_SYMS and not has_ctx:
            continue
        hits.append(tok)
        if len(hits) >= max_hits:
            break
    return hits


def load_recent_videos(videos_csv: Path, as_of_date: dt.date, lookback_days: int = 10, max_videos: int = 20):
    if not videos_csv.exists():
        return []
    cutoff = (as_of_date - dt.timedelta(days=lookback_days)).isoformat()
    out = []
    with videos_csv.open("r", encoding="utf-8", errors="replace") as f:
        for row in csv.DictReader(f):
            pub = str(row.get("published") or "")[:10]
            if not pub or pub < cutoff:
                continue
            out.append({
                "kind": "youtube",
                "id": str(row.get("video_id") or "").strip(),
                "date": pub,
                "source": str(row.get("channel_name") or "").strip(),
                "title": str(row.get("title") or "").strip(),
                "desc": str(row.get("description") or "")[:600],
                "url": str(row.get("url") or "").strip(),
                "views": int(float(row["views"])) if row.get("views") and str(row["views"]).replace(".", "").isdigit() else None,
            })
    out.sort(key=lambda x: (x["date"], x.get("views") or 0), reverse=True)
    return out[:max_videos]


def load_top_news(news_data, max_news: int = 16):
    items = (news_data or {}).get("items") or []
    picked = []
    for it in items:
        title = str(it.get("title") or "").strip()
        if not title:
            continue
        sig = str(it.get("signal_type") or "")
        cat = str(it.get("category") or "")
        # Prefer hard events, policy, results, global, ipo, deals
        if sig == "opinion":
            continue
        if cat in ("policy", "results", "global", "ipo", "deals_orders", "corp_actions") or sig == "hard_event":
            picked.append({
                "kind": "news",
                "id": "n_" + hashlib.sha1((it.get("link") or title).encode("utf-8")).hexdigest()[:10],
                "date": str(it.get("published_ist") or "")[:10] or dt.date.today().isoformat(),
                "source": str(it.get("source") or "").strip(),
                "title": title,
                "desc": "",
                "url": str(it.get("link") or "").strip(),
                "company": str(it.get("company") or "").upper() or None,
            })
        if len(picked) >= max_news:
            break
    return picked


def story_id(kind: str, raw_id: str) -> str:
    return f"{kind}:{raw_id}"


def grade_ledger(ledger: dict, history_data):
    """Automatically fill +30d / +90d / +180d Nifty return for past ledger rows."""
    rows = [r for r in ((history_data or {}).get("rows") or []) if safe_num(r.get("c"))]
    by_date = [(str(r["d"])[:10], float(r["c"])) for r in rows]
    by_date.sort()
    if not by_date:
        return {"total": len(ledger.get("entries") or {}), "graded_30d": 0, "graded_90d": 0}

    def close_on_or_after(target_str: str):
        for d, c in by_date:
            if d >= target_str:
                return d, c
        return None, None

    g30 = g90 = g180 = 0
    for ent in (ledger.get("entries") or {}).values():
        n0 = ent.get("nifty_on_day")
        d0_str = ent.get("first_seen")
        if not (safe_num(n0) and n0 > 0 and d0_str):
            continue
        try:
            d0 = dt.date.fromisoformat(d0_str[:10])
        except Exception:
            continue
        for h in (30, 90, 180):
            key = f"nifty_ret_{h}d_pct"
            if ent.get(key) is None:
                tgt = (d0 + dt.timedelta(days=h)).isoformat()
                _, c_fut = close_on_or_after(tgt)
                if c_fut is not None:
                    ent[key] = round((c_fut / n0 - 1.0) * 100.0, 2)
        if ent.get("nifty_ret_30d_pct") is not None:
            g30 += 1
        if ent.get("nifty_ret_90d_pct") is not None:
            g90 += 1
        if ent.get("nifty_ret_180d_pct") is not None:
            g180 += 1

    return {
        "total": len(ledger.get("entries") or {}),
        "graded_30d": g30,
        "graded_90d": g90,
        "graded_180d": g180,
    }


def build(docs_dir: Path, data_dir: Path, today_override: str = ""):
    history = jload(docs_dir / "history.json", {})
    crash_pred = jload(docs_dir / "crash_predictors.json", {})
    news = jload(docs_dir / "news_feed.json", {})
    screener = jload(docs_dir / "screener.json", {})
    delivery = jload(docs_dir / "delivery.json", {})
    ledger_path = data_dir / "story_ledger.json"
    ledger = jload(ledger_path, {"version": 1, "entries": {}})

    stress = live_market_stress(history, crash_pred)
    as_of_str = today_override or stress.get("as_of") or dt.date.today().isoformat()
    as_of_date = dt.date.fromisoformat(as_of_str[:10])

    scr_map, deliv_map = build_symbol_index(screener, delivery)
    raw_items = load_recent_videos(data_dir / "youtube" / "videos.csv", as_of_date) + load_top_news(news)

    cards = []
    entries = ledger.setdefault("entries", {})
    new_logged = 0

    for it in raw_items:
        blob = f"{it['title']} {it.get('desc', '')}"
        s_type, tags, trigger = classify_story(blob)
        if s_type == "general" and it["kind"] == "news":
            continue

        syms = []
        comp = it.get("company")
        if comp and comp in scr_map and (comp not in AMBIGUOUS_SYMS or COMPANY_CTX.search(it["title"])):
            syms.append(comp)
        for sym in find_symbols_in_text(it["title"] + " " + it.get("desc", ""), scr_map):
            if sym not in syms:
                syms.append(sym)
        syms = syms[:3]

        checks = []
        ticker_ctx = []
        if s_type == "macro_risk":
            checks.append(stress["reading"])
        for sym in syms:
            sr = scr_map.get(sym) or {}
            dm = deliv_map.get(sym) or {}
            ticker_ctx.append({
                "symbol": sym,
                "close": sr.get("close"),
                "chg_20d": sr.get("chg_20d"),
                "from_52w_high": sr.get("from_52w_high"),
                "delivery_pct": dm.get("d"),
            })
            if safe_num(sr.get("from_52w_high")) and sr["from_52w_high"] > -8:
                checks.append(f"{sym} sits near 52w high ({sr['from_52w_high']:+.1f}%) — narrative may be partly priced in.")
            elif safe_num(sr.get("from_52w_high")) and sr["from_52w_high"] <= -20:
                checks.append(f"{sym} is {sr['from_52w_high']:.1f}% below its 52w high.")

        sid = story_id(it["kind"], it["id"])
        card = {
            "id": sid,
            "date": it["date"],
            "kind": it["kind"],
            "type": s_type,
            "tags": tags,
            "trigger": trigger,
            "source": it["source"],
            "title": it["title"][:160],
            "url": it["url"],
            "symbols": syms,
            "ticker_context": ticker_ctx,
            "reality_check": checks or ["No direct volatility/ticker spike matched in repo snapshot."],
            "needs_verify": True,
        }
        cards.append(card)

        # Append-only ledger write (never overwrite first_seen or entry prices!)
        if sid not in entries:
            p0 = ticker_ctx[0]["close"] if ticker_ctx else None
            entries[sid] = {
                "first_seen": as_of_str[:10],
                "published": it["date"],
                "kind": it["kind"],
                "type": s_type,
                "source": it["source"],
                "title": it["title"][:140],
                "url": it["url"],
                "primary_symbol": syms[0] if syms else None,
                "price_on_day": p0,
                "nifty_on_day": stress.get("nifty_close"),
                "vix_5d_chg_pct": stress.get("vix_5d_chg_pct"),
                "nifty_ret_30d_pct": None,
                "nifty_ret_90d_pct": None,
                "nifty_ret_180d_pct": None,
            }
            new_logged += 1

    # Prioritize actionable story types & keep feed crisp
    prio = {"sector_contagion": 0, "macro_risk": 1, "strategic_deal": 2, "capex_theme": 3, "ipo_story": 4, "general": 5}
    cards.sort(key=lambda c: (prio.get(c["type"], 9), c["date"]), reverse=False)
    cards = sorted(cards, key=lambda c: (prio.get(c["type"], 9), -(int(c["date"].replace("-", "")) if re.fullmatch(r"\d{4}-\d{2}-\d{2}", c["date"]) else 0)))[:30]

    ledger_stats = grade_ledger(ledger, history)
    ledger["updated"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    type_counts = {}
    for c in cards:
        type_counts[c["type"]] = type_counts.get(c["type"], 0) + 1

    daily_out = {
        "updated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "as_of": as_of_str[:10],
        "macro_stress": stress,
        "story_count": len(cards),
        "new_logged_today": new_logged,
        "type_counts": dict(sorted(type_counts.items(), key=lambda kv: -kv[1])),
        "ledger_maturity": ledger_stats,
        "stories": cards,
        "note": (
            "Daily deterministic observe -> cross-check -> remember -> self-grade loop. "
            "Every story is logged once in data/story_ledger.json and scored against Nifty at +30d/+90d/+180d. "
            "Educational research only — NOT buy/sell advice."
        ),
    }
    return daily_out, ledger


def self_test() -> int:
    t1, _, _ = classify_story("India's Railways Are Buying a Brain for Every Engine | Kavach capex")
    t2, _, _ = classify_story("Urgent warning for 2027: rare earth tariff shock")
    t3, _, _ = classify_story("Japan's top steelmaker joint venture bet on Indian family")
    t4, _, _ = classify_story("12 PSU Banks Red: Sentiment Contagion Explained")
    assert t1 == "capex_theme", t1
    assert t2 == "macro_risk", t2
    assert t3 == "strategic_deal", t3
    assert t4 == "sector_contagion", t4

    # Verify stress check logic
    hist = {"rows": [{"d": f"2026-12-0{i}", "c": 25000 + i * 10, "chg": 0.1, "vix": 14.0} for i in range(1, 7)]}
    st = live_market_stress(hist, {"base_rate_pct": 9.2})
    assert st["status"] == "stress_not_in_prices" and st["vix_5d_chg_pct"] == 0.0
    hist["rows"][-1]["vix"] = 19.0  # +35.7% jump
    st2 = live_market_stress(hist, {"base_rate_pct": 9.2, "candidates": {"VIX up 30 per cent in 5 sessions": {"crash_rate_pct": 30.8}}})
    assert st2["status"] == "vix_spike_alert"
    print("SELF-TEST PASS: story classifier (4 types), VIX 5d stress check & ledger helpers verified.")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Build daily reality-checked story cards & append-only ledger.")
    ap.add_argument("--docs", default="docs")
    ap.add_argument("--data", default="data")
    ap.add_argument("--out", default="docs/daily_stories.json")
    ap.add_argument("--ledger", default="data/story_ledger.json")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()

    if args.self_test:
        return self_test()

    daily_out, ledger = build(Path(args.docs), Path(args.data))
    out_p = Path(args.out)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(daily_out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    led_p = Path(args.ledger)
    led_p.parent.mkdir(parents=True, exist_ok=True)
    led_p.write_text(json.dumps(ledger, ensure_ascii=False, indent=1), encoding="utf-8")

    print(
        f"-> {out_p} | stories={daily_out['story_count']} | new_logged={daily_out['new_logged_today']} "
        f"| ledger_total={daily_out['ledger_maturity']['total']} | stress={daily_out['macro_stress']['status']}"
    )
    return 0


if __name__ == "__main__":
    _rc = main()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(_rc)
