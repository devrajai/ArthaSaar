#!/usr/bin/env python3
"""Site and repo security gate (stdlib only, no network).

Fails if a change weakens the public site's or the repository's security posture:

  * vercel.json and docs/index.html must carry the same strict CSP, and the header rule must
    add HSTS and the other baseline headers.
  * No third-party scripts and no third-party font hosts on the shipped pages.
  * No eval()/new Function() in the main app.
  * Every anchor opened in a new tab must use rel="noopener noreferrer"; no http:// anchors.
  * Every GitHub Action must be pinned to a 40-character commit SHA, and every workflow must
    declare top-level permissions.
  * Dependabot, CodeQL, SECURITY.md and RFC 9116 security.txt must exist; security.txt must not
    be expired.
  * No secret-shaped strings in shipped front-end files or workflow files.

Run directly or from tests.yml:  python scripts/check_site_security.py
"""
from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
WF = ROOT / ".github" / "workflows"
OK: list[str] = []
FAIL: list[str] = []


def pass_(msg: str) -> None:
    OK.append(msg)


def fail(msg: str) -> None:
    FAIL.append(msg)


def parse_csp(value: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for part in value.split(";"):
        part = part.strip()
        if not part:
            continue
        toks = part.split()
        out[toks[0].lower()] = " ".join(toks[1:]).strip()
    return out


# ---------------------------------------------------------------------------------------------
# 1. CSP + baseline security headers
# ---------------------------------------------------------------------------------------------
def check_headers() -> None:
    try:
        vc = json.loads((ROOT / "vercel.json").read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        fail(f"vercel.json unreadable: {exc}")
        return
    catch_all = [r for r in vc.get("headers", []) if r.get("source") == "/(.*)"]
    hdrs: dict[str, str] = {}
    for rule in catch_all:
        for h in rule.get("headers", []):
            hdrs[str(h.get("key", "")).lower()] = str(h.get("value", ""))
    if not catch_all:
        fail('vercel.json: no "/(.*)" header rule')
        return

    csp_header = hdrs.get("content-security-policy", "")
    if not csp_header:
        fail("vercel.json: Content-Security-Policy HTTP header missing on /(.*)")
        return

    hsts = hdrs.get("strict-transport-security", "")
    m = re.search(r"max-age=(\d+)", hsts)
    if not m or int(m.group(1)) < 15552000:
        fail(f"vercel.json: HSTS missing or max-age < 180 days ({hsts!r})")
    else:
        pass_(f"vercel.json: HSTS max-age={m.group(1)}")
    if hdrs.get("x-content-type-options", "").lower() != "nosniff":
        fail("vercel.json: X-Content-Type-Options: nosniff missing")
    if not hdrs.get("referrer-policy"):
        fail("vercel.json: Referrer-Policy missing")
    if hdrs.get("x-frame-options", "").upper() != "DENY":
        fail("vercel.json: X-Frame-Options: DENY missing")
    if not hdrs.get("permissions-policy"):
        fail("vercel.json: Permissions-Policy missing")
    pass_("vercel.json: baseline security headers present")

    index = (DOCS / "index.html").read_text(encoding="utf-8", errors="replace")
    meta_tag = next((t.group(0) for t in re.finditer(r"<meta[^>]*>", index, re.I)
                     if "content-security-policy" in t.group(0).lower()), "")
    m = re.search(r'content="([^"]*)"', meta_tag)
    if not m:
        fail("docs/index.html: CSP meta tag missing")
        return
    csp_meta = m.group(1)

    ph, pm = parse_csp(csp_header), parse_csp(csp_meta)
    if ph != pm:
        diff = sorted(set(ph) ^ set(pm)) + sorted(k for k in set(ph) & set(pm) if ph[k] != pm[k])
        fail("CSP differs between vercel.json header and docs/index.html meta: " + ", ".join(diff))
    else:
        pass_("CSP header and meta policy are identical")

    need = {
        "default-src": "'self'",
        "object-src": "'none'",
        "frame-ancestors": "'none'",
        "base-uri": "'self'",
        "form-action": "'none'",
    }
    for k, v in need.items():
        if pm.get(k) != v:
            fail(f"CSP: {k} must be {v!r} (found {pm.get(k)!r})")
    allow = {
        "script-src": {"'self'", "'unsafe-inline'"},
        "style-src": {"'self'", "'unsafe-inline'"},
        "font-src": {"'self'", "data:"},
        "img-src": {"'self'", "data:"},
        "connect-src": {"'self'", "https://arthasaar.vercel.app"},
        "worker-src": {"'self'"},
        "manifest-src": {"'self'"},
    }
    for k, tokens in allow.items():
        got = set(pm.get(k, "").split())
        extra = got - tokens
        if extra:
            fail(f"CSP: {k} allows unexpected sources: {sorted(extra)}")
        elif k in ("script-src", "connect-src", "worker-src") and "'self'" not in got:
            fail(f"CSP: {k} must include 'self'")
    if any("*" in v.split() for v in pm.values()):
        fail("CSP: wildcard source found")
    else:
        pass_("CSP directives are strict and allow-listed")


# ---------------------------------------------------------------------------------------------
# 2. Front-end invariants
# ---------------------------------------------------------------------------------------------
def check_frontend() -> None:
    index = (DOCS / "index.html").read_text(encoding="utf-8", errors="replace")
    app = (DOCS / "app.js").read_text(encoding="utf-8", errors="replace")
    sw = (DOCS / "sw.js").read_text(encoding="utf-8", errors="replace")

    for name, text in (("docs/index.html", index), ("docs/app.js", app), ("docs/sw.js", sw)):
        if "fonts.googleapis" in text or "fonts.gstatic" in text:
            fail(f"{name}: third-party font host reference remains")
    if not any("fonts.googleapis" in t or "fonts.gstatic" in t for t in (index, app, sw)):
        pass_("no third-party font hosts in shell")

    for f in sorted(DOCS.glob("*.html")):
        text = f.read_text(encoding="utf-8", errors="replace")
        for tag in re.finditer(r"<script\b[^>]*>", text, re.I):
            src = re.search(r'\bsrc\s*=\s*["\']([^"\']+)', tag.group(0), re.I)
            if src and re.match(r"(https?:)?//", src.group(1), re.I):
                fail(f"{f.name}: external script src {src.group(1)}")
    pass_("no external <script src> in shipped HTML")

    for name, text in (("docs/app.js", app), ("docs/app.min.js", (DOCS / "app.min.js").read_text(encoding="utf-8", errors="replace"))):
        if re.search(r"(?<![\w.$])eval\s*\(", text):
            fail(f"{name}: eval( found")
        if re.search(r"new\s+Function\s*\(", text):
            fail(f"{name}: new Function( found")
    pass_("no eval()/new Function() in app bundle")

    # Every new-tab anchor needs noopener AND noreferrer. The window check covers anchors built
    # by concatenating JS strings, which a tag-level parser would split apart.
    targets = 0
    for f in [*sorted(DOCS.glob("*.html")), DOCS / "app.js"]:
        text = f.read_text(encoding="utf-8", errors="replace")
        for m in re.finditer(r"""target\s*=\s*["']_blank["']""", text):
            targets += 1
            win = text[max(0, m.start() - 500): m.end() + 500]
            if "noopener" not in win or "noreferrer" not in win:
                line = text.count("\n", 0, m.start()) + 1
                fail(f"{f.relative_to(ROOT)}:{line}: target=_blank without rel=\"noopener noreferrer\"")
        for m in re.finditer(r"""<a\b[^>]*?href\s*=\s*["']http://""", text, re.I):
            line = text.count("\n", 0, m.start()) + 1
            fail(f"{f.relative_to(ROOT)}:{line}: insecure http:// anchor")
    pass_(f"external-link hardening checked ({targets} target=_blank links)")

    # Data-driven external links must pass through a scheme allow-list, not raw esc().
    extra = [ln for ln in app.splitlines() if re.search(r'href="\'\s*\+\s*esc\((?:r\.link|c\.website)\)', ln)]
    if extra:
        fail(f"docs/app.js: {len(extra)} data-driven external href(s) use esc() without a scheme check")
    else:
        pass_("data-driven external links use the http(s) allow-list")


# ---------------------------------------------------------------------------------------------
# 3. Repository security files + workflow pinning
# ---------------------------------------------------------------------------------------------
SECRET_PATTERNS = [
    ("AWS access key", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("GitHub token", re.compile(r"gh[pousr]_[A-Za-z0-9]{36}")),
    ("GitHub fine-grained token", re.compile(r"github_pat_[A-Za-z0-9_]{20,}")),
    ("Google API key", re.compile(r"AIza[0-9A-Za-z_-]{35}")),
    ("private key block", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----")),
    ("generic sk- secret", re.compile(r"sk-[A-Za-z0-9]{24,}")),
    ("Slack token", re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}")),
]


def check_repo() -> None:
    for rel, needles in (
        ("SECURITY.md", ["Reporting a vulnerability", "1930"]),
        (".github/dependabot.yml", ["package-ecosystem", "github-actions", "pip"]),
        (".github/workflows/codeql.yml", ["github/codeql-action/init@", "github/codeql-action/analyze@"]),
    ):
        p = ROOT / rel
        if not p.exists():
            fail(f"{rel} missing")
            continue
        text = p.read_text(encoding="utf-8", errors="replace")
        missing = [n for n in needles if n not in text]
        if missing:
            fail(f"{rel}: missing expected content {missing}")
    pass_("SECURITY.md, Dependabot and CodeQL workflow present")

    sec = DOCS / ".well-known" / "security.txt"
    if not sec.exists():
        fail("docs/.well-known/security.txt missing")
    else:
        text = sec.read_text(encoding="utf-8", errors="replace")
        contact = re.search(r"^Contact:\s*(\S+)", text, re.M)
        expires = re.search(r"^Expires:\s*(\S+)", text, re.M)
        canonical = re.search(r"^Canonical:\s*(\S+)", text, re.M)
        if not contact or not contact.group(1).startswith("https://"):
            fail("security.txt: Contact missing or not https")
        if not canonical:
            fail("security.txt: Canonical missing")
        if not expires:
            fail("security.txt: Expires missing")
        else:
            try:
                when = datetime.fromisoformat(expires.group(1).replace("Z", "+00:00"))
                now = datetime.now(timezone.utc)
                if when <= now:
                    fail(f"security.txt: Expires is in the past ({expires.group(1)})")
                elif when - now < timedelta(days=60):
                    print(f"WARN security.txt expires soon ({expires.group(1)})")
                else:
                    pass_("security.txt present and unexpired")
            except ValueError:
                fail(f"security.txt: unparseable Expires ({expires.group(1)})")

    wf_files = sorted([*WF.glob("*.yml"), *WF.glob("*.yaml")])
    if not wf_files:
        fail("no workflow files found")
    unpinned: list[str] = []
    no_perms: list[str] = []
    for f in wf_files:
        text = f.read_text(encoding="utf-8", errors="replace")
        if not re.search(r"^permissions:", text, re.M):
            no_perms.append(f.name)
        for i, line in enumerate(text.splitlines(), 1):
            s = line.strip()
            if s.startswith("#"):
                continue
            m = re.match(r"-?\s*uses:\s*(\S+)", s)
            if not m:
                continue
            action = m.group(1).strip("\"'")
            if action.startswith("./") or action.startswith("docker://"):
                continue
            if not re.search(r"@[0-9a-f]{40}$", action):
                unpinned.append(f"{f.name}:{i} {action}")
    if unpinned:
        fail("actions not pinned to a 40-char SHA: " + "; ".join(unpinned[:6]))
    else:
        pass_(f"all GitHub Actions pinned to SHA across {len(wf_files)} workflows")
    if no_perms:
        fail("workflows without top-level permissions: " + ", ".join(no_perms))
    else:
        pass_("every workflow declares top-level permissions")

    scan_files = [*sorted(DOCS.glob("*.html")), *sorted(DOCS.glob("*.js")),
                  *sorted(DOCS.glob("*.webmanifest")),
                  *wf_files, ROOT / ".github" / "dependabot.yml"]
    hits: list[str] = []
    for f in scan_files:
        if not f.exists():
            continue
        text = f.read_text(encoding="utf-8", errors="replace")
        for label, rx in SECRET_PATTERNS:
            for m in rx.finditer(text):
                line = text.count("\n", 0, m.start()) + 1
                hits.append(f"{f.relative_to(ROOT)}:{line} looks like a {label}")
    if hits:
        fail("secret-shaped strings found: " + "; ".join(hits[:6]))
    else:
        pass_(f"no secret-shaped strings in {len(scan_files)} shipped/workflow files")


def main() -> int:
    check_headers()
    check_frontend()
    check_repo()
    print(f"security gate: {len(OK)} checks passed")
    for msg in OK:
        print("  PASS", msg)
    if FAIL:
        print(f"security gate: {len(FAIL)} FAILED")
        for msg in FAIL:
            print("  FAIL", msg)
        return 1
    print("security gate: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
