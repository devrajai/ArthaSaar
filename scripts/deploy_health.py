#!/usr/bin/env python3
"""
deploy_health.py - roz subah deploy ki sehat check karo, aur jo tootne wala hai woh pehle batao.

KYUN. 19 December se 20 December tak har deploy fail hua aur kisi ko pata nahi chala. Pipeline green
thi, GitHub Actions green tha, GitHub Pages current thi, aur arthasaar.vercel.app purana build serve
karti rahi. Chaar din.

YEH SCRIPT. Roz chalti hai aur teen tarah ki cheezein batati hai:

  1. AB KYA HAL HAI. Site current hai ya nahi, kaunsa commit serve ho raha hai, kitne din se purana.
  2. KYA TOOTNE WALA HAI. Woh numbers jo dheere dheere kisi limit ki taraf badh rahe hain - repo size,
     file count, deploy frequency. Yeh woh cheezein hain jo ek din achanak tod deti hain.
  3. KYA KARNA HAI. Har problem ke saath ek line, taaki 2 baje raat ko koi sochna na pade.

Self-healing nahi hai. Yeh dekh sakti hai, theek nahi kar sakti. Par jo dikhta hai woh theek ho sakta hai.

Usage
-----
  python deploy_health.py
  python deploy_health.py --json
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

# Thresholds. Each one is a number that a slow drift crosses, not a guess.
LIMITS = {
    "repo_mb_warn": 700,        # GitHub warns over 1 GB; the clone is the first thing Vercel does
    "repo_mb_fail": 950,
    "files_warn": 12000,        # Vercel's deployment ceiling is 15,000
    "files_fail": 14500,
    "docs_mb_warn": 200,        # deployment upload size
    "docs_mb_fail": 280,
    "stale_days_warn": 1,       # a day behind is a problem
    "stale_days_fail": 3,
    "deploys_per_day_warn": 60, # free tier allows 100
    "deploys_per_day_fail": 90,
}


def sh(*args):
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=60).stdout.strip()
    except Exception:
        return ""


def gh_json(path):
    out = sh("gh", "api", path)
    try:
        return json.loads(out) if out else {}
    except Exception:
        return {}


def fetch(url, timeout=20):
    req = urllib.request.Request(url, headers={"Cache-Control": "no-cache",
                                               "User-Agent": "ArthaSaar-health"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, ""
    except Exception as e:
        return 0, str(e)[:120]


def main() -> int:
    ap = argparse.ArgumentParser(description="Daily deploy health, and what is about to break.")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    findings = []   # (level, area, message, action)

    def add(level, area, msg, action=""):
        findings.append({"level": level, "area": area, "message": msg, "action": action})

    # ---- 1. the repository, measured ----
    repo = gh_json("repos/devrajai/ArthaSaar")
    repo_mb = (repo.get("size") or 0) / 1024
    if repo_mb > LIMITS["repo_mb_fail"]:
        add("fail", "repo", f"repository is {repo_mb:.0f} MB", "move data/ to Hugging Face and stop tracking it")
    elif repo_mb > LIMITS["repo_mb_warn"]:
        add("warn", "repo", f"repository is {repo_mb:.0f} MB", "getting close to the 1 GB point where clones slow down")

    tree = gh_json("repos/devrajai/ArthaSaar/git/trees/HEAD?recursive=1").get("tree") or []
    blobs = [t for t in tree if t.get("type") == "blob"]
    n_files = len(blobs)
    docs_mb = sum(t.get("size", 0) for t in blobs if t["path"].startswith("docs/")) / 1048576
    if n_files > LIMITS["files_fail"]:
        add("fail", "files", f"{n_files} files in the repository", "Vercel refuses deployments over 15,000 files")
    elif n_files > LIMITS["files_warn"]:
        add("warn", "files", f"{n_files} files, approaching Vercel's 15,000 limit", "consolidate generated pages")
    if docs_mb > LIMITS["docs_mb_fail"]:
        add("fail", "docs", f"docs/ is {docs_mb:.0f} MB", "the deployment upload will be refused")
    elif docs_mb > LIMITS["docs_mb_warn"]:
        add("warn", "docs", f"docs/ is {docs_mb:.0f} MB", "consider gzipping the largest JSON files")

    # ---- 2. is the site current? ----
    local = Path("docs/sw.js")
    want = None
    if local.exists():
        m = re.search(r"arthasaar-v(\d+)", local.read_text(encoding="utf-8"))
        want = int(m.group(1)) if m else None

    for name, url in (("vercel", "https://arthasaar.vercel.app"),
                      ("pages", "https://devrajai.github.io/ArthaSaar")):
        code, body = fetch(url + "/sw.js")
        if code != 200:
            add("fail", name, f"site returns HTTP {code} - it is down, not stale",
                "check the project still exists and has a production deployment")
            continue
        m = re.search(r"arthasaar-v(\d+)", body)
        got = int(m.group(1)) if m else None
        if want and got and got < want:
            add("fail", name, f"serving v{got}, repository is v{want} - behind by {want - got}",
                "the deploy path is broken; read the newest deployment's state")

    # ---- 3. how many deployments today ----
    since = datetime.now(timezone.utc).strftime("%Y-%m-%dT00:00:00Z")
    runs = gh_json(f"repos/devrajai/ArthaSaar/actions/runs?created=>={since}&per_page=100").get("workflow_runs") or []
    n_deploys = len([r for r in runs if "vercel" in (r.get("name") or "").lower()])
    if n_deploys > LIMITS["deploys_per_day_fail"]:
        add("fail", "quota", f"{n_deploys} Vercel deploys today", "free tier allows 100; batch the commits")
    elif n_deploys > LIMITS["deploys_per_day_warn"]:
        add("warn", "quota", f"{n_deploys} Vercel deploys today", "getting close to the free-tier ceiling")

    failed = len([r for r in runs if r.get("conclusion") == "failure"])
    if failed:
        add("warn", "actions", f"{failed} failed workflow runs today",
            "gh run list --workflow=vercel-deploy.yml to see which")

    # ---- 4. what the last good deploy was ----
    lg = Path("docs/_ops/last-good-deploy.json")
    if lg.exists():
        try:
            d = json.loads(lg.read_text(encoding="utf-8")).get("last_good") or {}
            if d.get("recorded"):
                age = (datetime.now(timezone.utc) -
                       datetime.strptime(d["recorded"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)).days
                if age > LIMITS["stale_days_fail"]:
                    add("fail", "deploy", f"no recorded successful deploy for {age} days",
                        "the deploy path has been broken for days, not hours")
                elif age > LIMITS["stale_days_warn"]:
                    add("warn", "deploy", f"last recorded good deploy was {age} day(s) ago", "")
        except Exception:
            pass

    if not findings:
        add("ok", "all", "nothing is drifting and the site is current", "")

    order = {"fail": 0, "warn": 1, "ok": 2}
    findings.sort(key=lambda f: order.get(f["level"], 3))

    if args.json:
        print(json.dumps({"checked": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                          "repo_mb": round(repo_mb), "files": n_files, "docs_mb": round(docs_mb),
                          "findings": findings}, indent=2))
    else:
        print(f"deploy health  {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}")
        print(f"  repo {repo_mb:.0f} MB | {n_files} files | docs {docs_mb:.0f} MB | "
              f"{n_deploys} deploys today")
        print()
        for f in findings:
            mark = {"fail": "FAIL", "warn": "warn", "ok": "ok  "}[f["level"]]
            print(f"  [{mark}] {f['area']:<8} {f['message']}")
            if f["action"]:
                print(f"           -> {f['action']}")

    return 1 if any(f["level"] == "fail" for f in findings) else 0


if __name__ == "__main__":
    _rc = main()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(_rc if isinstance(_rc, int) else 0)
