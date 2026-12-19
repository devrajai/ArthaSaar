#!/usr/bin/env python3
"""
build_changes.py - kal se aaj kya badla, ek jagah.

KYUN. Site aaj ka state dikhati hai. Woh nahi dikhati ki kal se kya badla - aur ek returning reader ke
liye wahi sabse kaam ki cheez hai. "Nifty +1.2%, 3 naye signals, ek rule ka verdict badla" woh line hai
jo reader ko wapas laati hai; poora dashboard nahi.

YEH KYA COMPARE KARTA HAI
  market      index closes, home_facts se
  rules       kaunsa rule survive karta hai, rule_library se
  alerts      kitne alerts aaj, kal se zyada ya kam
  strategies  kaunsi testable hain, strategy_list se
  data        kitni files peeche hain, manifest se

PICHHLA SNAPSHOT. Har run ek snapshot likhta hai data/snapshots/ mein. Doosre din woh compare hota hai.
Pehle din koi change nahi dikhega - kyunki kuch compare karne ko nahi hai, aur woh sach hai.

Usage
-----
  python build_changes.py --out docs/changes.json
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

SNAP_DIR = "data/snapshots"


def read_json(p):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return None


def snapshot(docs):
    """What today looks like, in the few numbers worth comparing tomorrow."""
    s = {}

    hf = read_json(Path(docs) / "home_facts.json") or {}
    facts = hf.get("facts") or {}
    nif = facts.get("nifty") or {}
    if nif.get("v") is not None:
        s["nifty"] = {"v": nif.get("v"), "chg": nif.get("chg_pct"), "d": nif.get("d")}
    vix = facts.get("vix") or {}
    if vix.get("v") is not None:
        s["vix"] = {"v": vix.get("v"), "d": vix.get("d")}

    rl = read_json(Path(docs) / "rule_library.json") or {}
    if rl.get("rules"):
        s["rules"] = {
            "survived": rl.get("survived"),
            "total": len(rl["rules"]),
            "names": sorted(r["id"] for r in rl["rules"] if r.get("verdict") == "survives"),
        }

    al = read_json(Path(docs) / "alerts.json") or {}
    if al.get("today_count") is not None:
        s["alerts"] = {"count": al.get("today_count"), "as_of": al.get("as_of")}

    sl = read_json(Path(docs) / "strategy_list_results.json") or {}
    if sl.get("tested") is not None:
        s["strategies"] = {"tested": sl.get("tested"), "survived": sl.get("survived")}

    mf = read_json(Path(docs) / "data_manifest.json") or {}
    if mf.get("behind") is not None:
        s["data"] = {"behind": mf.get("behind"), "files": mf.get("files")}

    return s


def diff(prev, cur):
    """What changed, in sentences a reader can act on. Empty list means nothing did."""
    out = []

    if "nifty" in prev and "nifty" in cur:
        a, b = prev["nifty"].get("v"), cur["nifty"].get("v")
        if a and b and a != b:
            pc = (b / a - 1) * 100
            out.append(f"Nifty {b:,.0f} from {a:,.0f} ({pc:+.2f}%)")

    if "vix" in prev and "vix" in cur:
        a, b = prev["vix"].get("v"), cur["vix"].get("v")
        if a and b and abs(b - a) >= 0.5:
            out.append(f"India VIX {b:.2f} from {a:.2f} ({b - a:+.2f})")

    if "rules" in prev and "rules" in cur:
        pa, ca = set(prev["rules"].get("names") or []), set(cur["rules"].get("names") or [])
        for n in sorted(ca - pa):
            out.append(f"Rule {n} now survives")
        for n in sorted(pa - ca):
            out.append(f"Rule {n} no longer survives")

    if "alerts" in prev and "alerts" in cur:
        a, b = prev["alerts"].get("count"), cur["alerts"].get("count")
        if a is not None and b is not None and a != b:
            out.append(f"{b:,} alerts today, against {a:,} last time")

    if "strategies" in prev and "strategies" in cur:
        a, b = prev["strategies"].get("tested"), cur["strategies"].get("tested")
        if a is not None and b is not None and a != b:
            out.append(f"{b} strategies testable, up from {a}")

    if "data" in prev and "data" in cur:
        a, b = prev["data"].get("behind"), cur["data"].get("behind")
        if a is not None and b is not None and a != b:
            out.append(f"{b} files behind the newest session, against {a} last time")

    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="What changed since the last snapshot.")
    ap.add_argument("--docs", default="docs")
    ap.add_argument("--out", default="")
    ap.add_argument("--snap-dir", default=SNAP_DIR)
    args = ap.parse_args()

    snap_dir = Path(args.snap_dir)
    snap_dir.mkdir(parents=True, exist_ok=True)
    files = sorted(snap_dir.glob("snap_*.json"))

    cur = snapshot(args.docs)
    prev, prev_date = None, None
    if files:
        last = files[-1]
        prev = read_json(last)
        prev_date = last.stem.replace("snap_", "")

    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    changes = diff(prev, cur) if prev else []

    out = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "today": today,
        "previous_snapshot": prev_date,
        "changes": changes,
        "count": len(changes),
        "current": cur,
        "what": ("What moved since the last run: the index, the VIX, which rules survive, how many "
                 "alerts fired, how many strategies are testable, and how many files are behind."),
        "note": ("On the first run there is nothing to compare, and this file says so rather than "
                 "inventing a change. A diff with no previous snapshot is not a quiet day."),
    }

    Path(args.out or Path(args.docs) / "changes.json").write_text(
        json.dumps(out, separators=(",", ":")), encoding="utf-8")

    # write today's snapshot for tomorrow to compare against
    snap = snap_dir / f"snap_{today}.json"
    snap.write_text(json.dumps(cur, separators=(",", ":")), encoding="utf-8")

    if prev is None:
        print(f"first snapshot ({today}) - nothing to compare yet")
    else:
        print(f"{len(changes)} change(s) since {prev_date}")
        for c in changes:
            print(f"  {c}")
    print(f"snapshot -> {snap}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
