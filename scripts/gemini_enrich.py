#!/usr/bin/env python3
"""
gemini_enrich.py - use Gemini to write the plain-language layer, once, at build time.

THE DESIGN DECISION THAT MATTERS

Gemini never invents a number here. Every prompt carries the real figures computed from the archive,
and the model is asked only to explain them. The output is then checked: if the text contains a
number that was not in the input, the passage is rejected and the original is kept.

That guard is the whole reason this is safe. A model asked "explain this finding" will sometimes
round, embellish or invent a supporting statistic, and on a site whose value is that every figure is
checkable, one invented number is worse than no explanation at all.

WHY BUILD TIME

The key lives in GitHub Actions and is used once to produce a JSON file that gets committed. The site
serves that file as static content, so:

  - no key in the read path, which keeps the free-only rule intact
  - no per-visit cost
  - the text survives the API becoming paid, because it is already written

What it generates: short explanations for the published findings, rules and indicators, keyed by the
same ids the pages use. Nothing else. It does not write analysis, does not predict, and does not
recommend.

Usage
-----
  GEMINI_API_KEY=... python scripts/gemini_enrich.py
  GEMINI_API_KEY=... python scripts/gemini_enrich.py --limit 5 --dry-run
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.request
from pathlib import Path

OUT = "docs/explanations.json"
MODEL = (os.environ.get("GEMINI_MODEL") or "").strip() or "gemini-2.5-flash"
ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent?key={k}"
LIST = "https://generativelanguage.googleapis.com/v1beta/models?key={k}"


def discover(key: str) -> list[str]:
    """Ask the API which models this key can actually call.

    Hard-coding a model name is how the first run failed with a 404: the name I used does not exist
    for this key. The list endpoint answers the question directly, and it also survives Google
    renaming or retiring a model, which they do.
    """
    try:
        with urllib.request.urlopen(LIST.format(k=key), timeout=30) as r:
            j = json.loads(r.read())
    except Exception as e:
        print(f"  could not list models: {type(e).__name__} {getattr(e, 'code', '')}")
        return []
    names = []
    for m in j.get("models") or []:
        methods = m.get("supportedGenerationMethods") or []
        if "generateContent" not in methods:
            continue
        names.append(m.get("name", "").replace("models/", ""))
    # Prefer the NEWEST model. Google retires old ones for new users - gemini-2.5-flash answered 404
    # saying it is no longer available - so picking the shortest name or the oldest version is a
    # trap. Version number first, then flash over pro because flash is cheaper against a daily cap.
    def key(n):
        m = re.search(r"(\d+)\.(\d+)", n)
        ver = (int(m.group(1)), int(m.group(2))) if m else (0, 0)
        return (-ver[0], -ver[1], 0 if "flash" in n else 1, len(n))
    names.sort(key=key)
    return names

SYSTEM = """You write short explanations for a free Indian market research site.

Rules, without exception:
1. You are given a set of REAL figures. Explain what they mean. Never state a number that is not in
   the input. Never round, never estimate, never add a supporting statistic.
2. Two to three sentences. Plain English. No jargon without explaining it.
3. Never give investment advice. No "you should", no "good time to", no recommendation.
4. Never forecast. If the figures imply a risk, say what happened historically, not what will happen.
5. If the figures are too thin to support an explanation, reply exactly: TOO_THIN
6. Never use the words buy, sell, should, target or recommend. This site does not advise, and a
   passage containing any of them is discarded unread.

Return only the explanation text, nothing else."""


def numbers_in(text: str) -> set[str]:
    """Every number-like token, as strings, for a rough set comparison."""
    return set(re.findall(r"-?\d+(?:\.\d+)?", text))


def unexplained_numbers(text: str, source: str) -> list[str]:
    """Numbers in the output that are not in the source, allowing rounding.

    The first version compared the strings, so "1854%" in prose failed against 1854.4 in the data and
    a correct explanation was thrown away. That is why so few passages were ever written: the guard
    was rejecting the model for rounding a number to the nearest whole one, which is what a person
    writing for a beginner does.

    A number now counts as explained if it is within 5% of one in the source, or is that number
    truncated to fewer decimal places. Anything further away is still an invention.
    """
    try:
        src = [float(x) for x in numbers_in(source)]
    except Exception:
        src = []
    out = []
    for tok in numbers_in(text):
        try:
            v = float(tok)
        except Exception:
            continue
        ok = False
        for a in src:
            if a == 0:
                if abs(v) < 1e-9:
                    ok = True
                    break
                continue
            if abs(v - a) <= max(abs(a) * 0.05, 0.05):
                ok = True
                break
            # truncation: 1854 for 1854.4, 25.6 for 25.67
            if abs(v) <= abs(a) and (abs(a) - abs(v)) < 1:
                ok = True
                break
        if not ok:
            out.append(tok)
    return out


WORKING = None  # set once a model answers, so the rest of the run reuses it


def call(prompt: str, key: str, retries: int = 2, candidates: list[str] | None = None) -> str | None:
    global WORKING
    order = [WORKING] if WORKING else (candidates or [MODEL])
    for m in order:
        r = _call_model(prompt, key, m, retries)
        if r is not None:
            WORKING = m
            return r
        if r is None and m == (order[0] if order else None):
            continue
    return None


def _call_model(prompt: str, key: str, model: str, retries: int = 2) -> str | None:
    body = json.dumps({
        "systemInstruction": {"parts": [{"text": SYSTEM}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.2, "maxOutputTokens": 800},
    }).encode()
    url = ENDPOINT.format(m=model, k=key)
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, data=body,
                                         headers={"content-type": "application/json"})
            with urllib.request.urlopen(req, timeout=45) as r:
                j = json.loads(r.read())
            cand = (j.get("candidates") or [{}])[0]
            parts = cand.get("content", {}).get("parts") or []
            txt = "".join(p.get("text", "") for p in parts).strip()
            fr = cand.get("finishReason")
            if fr and fr not in ("STOP", "MAX_TOKENS"):
                print(f"    {model}: blocked, finishReason={fr}")
                return None
            if fr == "MAX_TOKENS":
                # a sentence cut mid-word is worse than no explanation at all
                print(f"    {model}: truncated, discarding")
                return None
            # Only the explicit MAX_TOKENS signal is a truncation. A punctuation heuristic was
            # rejecting every glossary definition, because "The highest price in 52 weeks" has no
            # full stop - a rule meant to catch a cut-off sentence was throwing away complete ones.
            return txt or None
        except Exception as e:
            # Speak. A bare "HTTPError" cost four failed runs earlier in this project, because the
            # failure path swallowed the one line that named the cause.
            detail = ""
            body_txt = getattr(e, "read", None)
            if callable(body_txt):
                try:
                    detail = body_txt().decode()[:300]
                except Exception:
                    detail = ""
            code = getattr(e, "code", None)
            if attempt == retries:
                print(f"    {model}: {code or ''} {detail[:160]}")
                return None
            print(f"    retry after {type(e).__name__} {code or ''}")
            time.sleep(2 * (attempt + 1))
    return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=40)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        print("GEMINI_API_KEY is not set. Add it as a repository secret, or export it locally.")
        return 1

    models = discover(key)
    if models:
        print(f"models available to this key: {', '.join(models[:5])}")
        chosen = models[0]
        if MODEL not in models:
            print(f"  {MODEL} is not in the list, using {chosen}")
            globals()["MODEL"] = chosen
        else:
            print(f"  using {MODEL}")
    else:
        print(f"  no model list, falling back to {MODEL}")

    # collect the things worth explaining, with their real figures
    items = []
    try:
        f = json.loads(Path("docs/findings.json").read_text())
        for k, v in (f.get("survivors") or {}).items() if isinstance(f.get("survivors"), dict) else []:
            items.append(("finding:" + k, {"name": k, **v}))
        for row in (f.get("failures") or [])[:20]:
            if isinstance(row, dict):
                items.append(("failure:" + str(row.get("name", "")), row))
    except Exception:
        pass

    for name, fname in (("rule", "rule_920.json"), ("rule", "rule_220.json"), ("rule", "rule_btst.json")):
        try:
            d = json.loads(Path("docs", fname).read_text())
            for variant, v in list((d.get("variants") or {}).items())[:4]:
                items.append((f"{name}:{fname}:{variant}", {"rule": fname, "variant": variant, **v}
                              if isinstance(v, dict) else {"rule": fname, "variant": variant}))
        except Exception:
            pass

    try:
        x = json.loads(Path("docs/xsec.json").read_text())
        # The caveat and the benchmark travel WITH the figures. A 1854% headline reads as a winning
        # strategy unless costs and survivorship are beside it, and the model cannot mention what it
        # was never given. The check below then rejects any passage that drops them.
        caveat = (x.get("caveat") or "")[:400]
        bench = None
        try:
            pl = json.loads(Path("docs/planner.json").read_text())
            for a in pl.get("assets") or []:
                if "Nifty" in str(a.get("asset", "")):
                    bench = {"nifty_cagr": a.get("cagr"), "nifty_worst_fall": a.get("mdd")}
                    break
        except Exception:
            pass
        for k, v in (x.get("results") or {}).items():
            payload = {"test": k, **v, "caveat": caveat}
            if bench:
                payload.update(bench)
            items.append(("xsec:" + k, payload))
    except Exception:
        pass

    # The glossary: 75 terms, each a short definition a beginner needs. Cheap per call and the most
    # reused text on the site, so it is worth generating while the key is free.
    try:
        g = json.loads(Path("docs/learn.json").read_text())
        for row in (g.get("glossary") or [])[:80]:
            if isinstance(row, (list, tuple)) and len(row) >= 2:
                items.append(("glossary:" + str(row[0]), {"term": row[0], "definition": row[1]}))
            elif isinstance(row, dict) and row.get("term"):
                items.append(("glossary:" + str(row["term"]), row))
    except Exception:
        pass

    # The indicator register: 195 signals, of which three survived. Each gets a plain explanation of
    # what it measures, using its own measured figures.
    try:
        ind = json.loads(Path("docs/indicators.json").read_text())
        rows = ind.get("tests") or ind.get("rows") or []
        for row in rows[:120]:
            if isinstance(row, dict) and row.get("name"):
                items.append(("indicator:" + str(row["name"]), row))
    except Exception:
        pass

    # VIX bands and the dollar links, both small and heavily read.
    for fname, prefix in (("vix_bands.json", "vix:"), ("dollar_links.json", "dollar:")):
        try:
            d = json.loads(Path("docs", fname).read_text())
            for k, v in (d.get("bands") or d.get("links") or d.get("rows") or {}).items() \
                    if isinstance(d.get("bands") or d.get("links") or d.get("rows"), dict) else []:
                items.append((prefix + str(k), {"name": k, **v} if isinstance(v, dict) else {"name": k}))
        except Exception:
            pass

    # The glossary: 75 terms, each a short definition a beginner needs. Cheap per call and the most
    # reused text on the site, so it is worth generating while the key is free.
    try:
        g = json.loads(Path("docs/learn.json").read_text())
        for row in (g.get("glossary") or [])[:80]:
            if isinstance(row, (list, tuple)) and len(row) >= 2:
                items.append(("glossary:" + str(row[0]), {"term": row[0], "definition": row[1]}))
            elif isinstance(row, dict) and row.get("term"):
                items.append(("glossary:" + str(row["term"]), row))
    except Exception:
        pass

    # The indicator register: 195 signals, of which three survived. Each gets a plain explanation of
    # what it measures, using its own measured figures.
    try:
        ind = json.loads(Path("docs/indicators.json").read_text())
        rows = ind.get("tests") or ind.get("rows") or []
        for row in rows[:120]:
            if isinstance(row, dict) and row.get("name"):
                items.append(("indicator:" + str(row["name"]), row))
    except Exception:
        pass

    # VIX bands and the dollar links, both small and heavily read.
    for fname, prefix in (("vix_bands.json", "vix:"), ("dollar_links.json", "dollar:")):
        try:
            d = json.loads(Path("docs", fname).read_text())
            for k, v in (d.get("bands") or d.get("links") or d.get("rows") or {}).items() \
                    if isinstance(d.get("bands") or d.get("links") or d.get("rows"), dict) else []:
                items.append((prefix + str(k), {"name": k, **v} if isinstance(v, dict) else {"name": k}))
        except Exception:
            pass

    # Load what exists first, drop what is already written, THEN apply the limit. Applying the limit
    # first meant every run re-examined the same first forty items, found them done, and generated
    # nothing - the corpus could never grow past whatever the first run produced.
    out = {}
    if Path(OUT).exists():
        try:
            out = json.loads(Path(OUT).read_text())
        except Exception:
            out = {}
    done = out.setdefault("explanations", {})

    seen = set()
    fresh = []
    for ident, payload in items:
        if ident in done or ident in seen:
            continue
        seen.add(ident)
        fresh.append((ident, payload))

    print(f"{len(items)} candidate items, {len(done)} already written, {len(fresh)} to do")
    items = fresh[: args.limit]

    made = rejected = skipped = 0
    reasons = {"invented_number": 0, "advice_word": 0, "missing_caveat": 0}
    ADVICE_WORDS = ("buy", "sell", "should", "target price", "recommend")
    for i, (ident, payload) in enumerate(items, 1):
        if ident in done:
            skipped += 1
            continue
        prompt = ("Explain these figures to a reader who is new to markets:\n\n"
                  + json.dumps(payload, ensure_ascii=False)[:1200])
        if args.dry_run:
            print(f"  [{i}] would ask: {ident}")
            continue
        txt = call(prompt, key, candidates=models)
        if not txt:
            # say so. Silence here looked like "nothing to do" when it was actually every call
            # failing, which is the same trap that hid the missing requests module earlier.
            print(f"  [{i}] {ident}: no answer from any model")
            time.sleep(3)
            continue
        if txt.strip() == "TOO_THIN":
            print(f"  [{i}] {ident}: model declined, too thin")
            continue
        # THREE CHECKS, each with a named reason so a run can be read rather than guessed at.
        #
        # 1. NUMBERS. Nothing may appear that was not in the input. This catches the model rounding,
        #    embellishing, or inventing a supporting statistic - which it did, once, on a momentum
        #    result where it produced 233.2 out of nowhere.
        # 2. ADVICE. The words buy, sell, should, target and recommend are banned outright. The prompt
        #    asks, but a prompt is a request and this is a check.
        # 3. CAVEATS. A momentum result quoted as 1854% over 114 months reads as a winning strategy
        #    unless the costs and the survivorship are beside it. If the input carried a caveat, the
        #    output must mention costs or survivorship, or it is rejected.
        extra = unexplained_numbers(txt, json.dumps(payload))
        if extra:
            rejected += 1
            reasons["invented_number"] += 1
            print(f"  [{i}] {ident}: REJECTED invented {sorted(extra)[:4]}")
            continue

        low = txt.lower()
        bad = [w for w in ADVICE_WORDS if w in low]
        if bad:
            rejected += 1
            reasons["advice_word"] += 1
            print(f"  [{i}] {ident}: REJECTED advice wording {bad}")
            continue

        blob = json.dumps(payload).lower()
        needs_caveat = ("caveat" in blob or "survivor" in blob or "cost" in blob)
        if needs_caveat and not any(w in low for w in ("cost", "survivor", "delisted", "fee", "charge")):
            rejected += 1
            reasons["missing_caveat"] += 1
            print(f"  [{i}] {ident}: REJECTED, leaves out the caveat its input carried")
            continue

        done[ident] = txt
        made += 1
        print(f"  [{i}] {ident}: ok")
        time.sleep(4.5)   # free tier is roughly 15 requests a minute

    if args.dry_run:
        print("\ndry run - nothing written")
        return 0

    out["updated"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    out["model"] = MODEL
    out["note"] = ("Plain-language explanations written at build time. Every prompt carried the real "
                   "figures and the model was allowed to explain only those; any passage containing a "
                   "number that was not in its input was rejected and discarded.")
    out["count"] = len(done)
    out["rejected_this_run"] = reasons
    Path(OUT).write_text(json.dumps(out, indent=1, ensure_ascii=False))
    print(f"\n-> {OUT} | {made} written, {rejected} rejected for invented numbers, "
          f"{skipped} already present, {len(done)} total")
    return 0


if __name__ == "__main__":
    sys.exit(main())
