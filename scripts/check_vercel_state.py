#!/usr/bin/env python3
"""
check_vercel_state.py - Vercel se poocho ki kuch build kyun nahi ho raha.

PROBLEM. Deploy hook har baar HTTP 201 deta hai aur job PENDING mein atak jata hai. Do alag hooks, do
alag job ids, dono PENDING - toh hook theek hai aur project nahi. Par workflow ke project-lookup steps
`if: steps.hook.outputs.used != '1'` par gated hain, matlab jab hook chalta hai tab Vercel se project
ka state kabhi poochha hi nahi jata.

YEH SCRIPT. Read-only. Token se poochti hai: token kis ka hai, kaunse projects dikhte hain, project
paused hai kya, aur aakhri deployments ka state kya hai.

Paused project ka jawab wahi hota hai jo yahan dikh raha hai: hook 201 deta hai, job PENDING rehta hai,
build kabhi shuru nahi hota.

Usage
-----
  VERCEL_TOKEN=... python3 check_vercel_state.py [project_id]
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request


def api(tok, path):
    req = urllib.request.Request("https://api.vercel.com" + path,
                                 headers={"Authorization": "Bearer " + tok})
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        return {"_http": e.code, "_body": e.read()[:200].decode("utf-8", "replace")}
    except Exception as e:
        return {"_err": str(e)[:160]}


def main() -> int:
    tok = os.environ.get("VERCEL_TOKEN", "").strip()
    if not tok:
        print("no VERCEL_TOKEN in the environment - cannot ask Vercel anything")
        return 0

    pinned = sys.argv[1] if len(sys.argv) > 1 else ""

    me = api(tok, "/v2/user")
    print("token belongs to:", (me.get("user") or {}).get("username") or me.get("_http") or me.get("_err"))

    # A TOKEN CAN SEE NOTHING AND STILL BE VALID. Zero projects usually means the token was created
    # for a team scope the request is not naming, so the teams are listed and each is retried.
    tm = api(tok, "/v2/teams?limit=20")
    teams = tm.get("teams") or []
    if teams:
        print("teams visible to this token:", len(teams))
        for t in teams[:8]:
            print("   %-24s id=%s" % (t.get("slug") or t.get("name"), t.get("id")))
    else:
        print("teams visible: 0", tm.get("_http", ""))

    pid = pinned
    if not pid and teams:
        for t in teams[:4]:
            ps = api(tok, "/v9/projects?limit=20&teamId=" + str(t.get("id")))
            got = ps.get("projects") or []
            print("  team %s -> %d projects" % (t.get("slug") or t.get("name"), len(got)))
            hit = [x for x in got if "artha" in str(x.get("name", "")).lower()]
            if hit:
                pid = hit[0]["id"]
                print("  using project:", hit[0].get("name"), "in that team")
                break

    if not pid:
        ps = api(tok, "/v9/projects?limit=20")
        projs = ps.get("projects") or []
        print("projects visible to this token:", len(projs))
        for p in projs[:10]:
            print("   %-28s id=%s paused=%s" % (p.get("name"), p.get("id"), p.get("paused")))
        hit = [p for p in projs if "artha" in str(p.get("name", "")).lower()]
        if hit:
            pid = hit[0]["id"]
            print("using project:", hit[0].get("name"))

    if pid:
        pr = api(tok, "/v9/projects/" + pid)
        print()
        print("PROJECT STATE")
        if "_http" in pr:
            print("  lookup failed: http", pr["_http"], str(pr.get("_body", ""))[:120])
        else:
            print("  name:   ", pr.get("name"))
            print("  paused: ", pr.get("paused"))
            print("  framework:", pr.get("framework"))
            if pr.get("paused"):
                print()
                print("  THE PROJECT IS PAUSED. That is why every deploy returns PENDING and never")
                print("  builds. A paused project still answers the deploy hook with 201, so the hook")
                print("  looks healthy while nothing runs.")
                print("  Fix: Vercel dashboard > this project > Settings > Resume Project.")

    ds = api(tok, "/v6/deployments?limit=10" + (("&projectId=" + pid) if pid else ""))
    deps = ds.get("deployments") or []
    print()
    print("RECENT DEPLOYMENTS")
    for d in deps[:8]:
        print("  %-14s %-10s %-8s %s" % (
            str(d.get("createdAt"))[:13],
            d.get("readyState") or d.get("state"),
            d.get("target") or "-",
            str(d.get("url"))[:46]))
    if not deps:
        print("  none visible to this token", ds.get("_http", ""), str(ds.get("_body", ""))[:100])
    return 0


if __name__ == "__main__":
    _rc = main()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(_rc if isinstance(_rc, int) else 0)
