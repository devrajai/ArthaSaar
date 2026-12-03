#!/usr/bin/env python3
"""
hf_mirror.py - mirror the heavy data files to a public Hugging Face dataset.

WHY
The site is static. Its heaviest files - the indicator record, the per-stock table, the behaviour
snapshot, the index history - made the repository large and the first load slow. They are served
from the HF CDN instead, so the repository stays small enough to clone and the browser gets them
from an edge cache.

WHY PUBLIC, NOT PRIVATE
A public dataset is readable with no token. That is the only version that fits this site's rule: no
keys in the read path. A private dataset would need a token in the page, which is the thing the rule
exists to prevent.

WHAT IT DOES NOT DO
It does not touch the small files the first paint needs. Those stay in the repository, because a
CDN round trip for a 4KB file is slower than the file already being there.

Usage
-----
  HF_TOKEN=hf_xxx python scripts/hf_mirror.py
  HF_TOKEN=hf_xxx python scripts/hf_mirror.py --dry-run
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

REPO = "arthasaar-data"

# Only files big enough that a CDN round trip beats carrying them in the repository.
# Anything under about 200KB stays put.
FILES = [
    "stocks.json",
    "indicator_daily.json",
    "behaviour.json",
    "indices.json",
    "series.json",
    "stock_history.json",
    "option_contracts.json",
    "mf.json",
]


# Every name this token is commonly stored under. A workflow cannot list repository secrets, so the
# only way to find it is to look for all the plausible spellings rather than the one I guessed.
NAMES = ("HF_TOKEN", "HUGGINGFACE_TOKEN", "HUGGING_FACE_TOKEN", "HF_HUB_TOKEN",
         "HF_API_TOKEN", "HUGGINGFACEHUB_API_TOKEN", "HF_ACCESS_TOKEN",
         "HUGGINGFACE_ACCESS_TOKEN", "HF_WRITE_TOKEN", "HUGGINGFACE_HUB_TOKEN",
         "HF_HUB_ACCESS_TOKEN", "HUGGINGFACEHUB_TOKEN", "HUGGINGFACE_API_TOKEN",
         "HF_TOKEN_WRITE", "V_HF_TOKEN", "V_HUGGINGFACE_TOKEN", "V_HF_API_TOKEN",
         "V_HUGGINGFACE_HUB_TOKEN")


def token() -> str | None:
    for name in NAMES:
        v = os.environ.get(name)
        if v and v.strip():
            print(f"using token from {name}")
            return v.strip()
    return None


# Variables GitHub sets on every run. Everything else in the environment came from a secret or a
# variable the repository defines, so anything outside this list is worth naming.
GITHUB_BUILTIN = {
    "CI", "HOME", "PATH", "SHELL", "USER", "LANG", "TERM", "PWD", "HOSTNAME", "SHLVL", "OLDPWD",
    "GITHUB_ACTIONS", "GITHUB_WORKSPACE", "GITHUB_REPOSITORY", "GITHUB_SHA", "GITHUB_REF",
    "GITHUB_HEAD_REF", "GITHUB_BASE_REF", "GITHUB_EVENT_NAME", "GITHUB_EVENT_PATH",
    "GITHUB_ACTOR", "GITHUB_JOB", "GITHUB_RUN_ID", "GITHUB_RUN_NUMBER", "GITHUB_RUN_ATTEMPT",
    "GITHUB_WORKFLOW", "GITHUB_API_URL", "GITHUB_GRAPHQL_URL", "GITHUB_SERVER_URL",
    "GITHUB_OUTPUT", "GITHUB_ENV", "GITHUB_PATH", "GITHUB_STEP_SUMMARY", "GITHUB_TOKEN",
    "GITHUB_STATE", "GITHUB_ACTION", "GITHUB_ACTOR_ID", "GITHUB_REPOSITORY_ID",
    "GITHUB_REPOSITORY_OWNER", "GITHUB_REPOSITORY_OWNER_ID", "GITHUB_RETENTION_DAYS",
    "RUNNER_OS", "RUNNER_ARCH", "RUNNER_NAME", "RUNNER_TEMP", "RUNNER_TOOL_CACHE",
    "RUNNER_WORKSPACE", "RUNNER_ENVIRONMENT", "RUNNER_TRACKING_ID", "RUNNER_PERFLOG",
    "RUNNER_DEBUG", "ACTIONS_RUNNER_ACTION_ARCHIVE_CACHE", "ACTIONS_CACHE_URL",
    "ACTIONS_RUNTIME_URL", "ACTIONS_RUNTIME_TOKEN", "ACTIONS_RESULTS_URL", "ACTIONS_ID_TOKEN_REQUEST_URL",
    "ACTIONS_ID_TOKEN_REQUEST_TOKEN", "ACTIONS_STEP_DEBUG", "ImageOS", "ImageVersion",
}


def present_names() -> list[str]:
    """Every variable that is not one GitHub sets itself. Names only - never a value.

    Dumping the names is safe and it is the only way to answer 'did the secret arrive at all'
    when the workflow has no permission to list repository secrets.
    """
    out = []
    for k, v in os.environ.items():
        if k in GITHUB_BUILTIN:
            continue
        if not str(v).strip():
            continue
        out.append(k)
    return sorted(out)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--repo", default=REPO)
    args = ap.parse_args()

    tok = token()
    if not tok:
        found = present_names()
        print("No Hugging Face token found under any of these names:")
        print("  " + ", ".join(NAMES))
        if found:
            print("Variables that do exist (names only, no values): " + ", ".join(found))
            print("Rename one of those to HF_TOKEN, or add the token as a repository secret "
                  "named HF_TOKEN.")
        else:
            print("Nothing Hugging Face related is visible to this job at all. If you added the "
                  "secret, check it is a repository secret under Settings, Secrets and variables, "
                  "Actions - an environment secret is invisible to a job with no environment set.")
        return 1

    try:
        from huggingface_hub import HfApi
    except ImportError:
        print("huggingface_hub is not installed. pip install huggingface_hub")
        return 1

    api = HfApi(token=tok)
    try:
        who = api.whoami()
        user = who.get("name") or who.get("user")
    except Exception as e:
        print(f"Token rejected: {type(e).__name__}. Check that it has write scope.")
        return 1
    print(f"authenticated as {user}")

    repo_id = f"{user}/{args.repo}"
    present = [f for f in FILES if Path("docs", f).exists()]
    missing = [f for f in FILES if f not in present]
    total = sum(Path("docs", f).stat().st_size for f in present)
    print(f"{len(present)} files to mirror, {total/1024/1024:.1f} MB")
    for f in present:
        print(f"  {f:<26} {Path('docs', f).stat().st_size/1024:8.0f} KB")
    if missing:
        print(f"  not present, skipped: {', '.join(missing)}")
    if args.dry_run:
        print("\ndry run - nothing uploaded")
        return 0
    if not present:
        print("nothing to upload")
        return 1

    # create the dataset if it does not exist. Public, because a private one would need a token in
    # the page and that is exactly what this site's rule forbids.
    try:
        api.create_repo(repo_id=repo_id, repo_type="dataset", private=False, exist_ok=True)
        print(f"dataset ready: https://huggingface.co/datasets/{repo_id}")
    except Exception as e:
        print(f"could not create or reach the dataset: {type(e).__name__}: {e}")
        return 1

    # a README so the dataset explains itself to anyone who lands on it
    card = """---
license: other
pretty_name: ArthaSaar market data
---

# ArthaSaar data

Public mirror of the data files published at https://arthasaar.vercel.app

ArthaSaar is a free research and comparison platform for Indian markets. Every figure on the site is
arithmetic on prices collected by its own pipeline, or a count of how many times something happened.
It does not forecast and does not recommend.

## Why this exists

The site is served as static files. Its heaviest data files made the repository large and the first
load slow. They are mirrored here so the browser can fetch them from a CDN, and so the repository
stays small enough to clone.

Nothing here is bought or licensed. The source is public exchange data.

## What is not here

No personal data, no user questions, no analytics. The site has no accounts and no tracking.

## Caveats that apply to every file

- Past performance does not predict future returns.
- Delisted companies are missing from the history, so long-run returns look better than they were.
- A small number of series are known to be wrong. The site publishes a corrections page listing them.

## Licence

Published as-is for research and education. Not investment advice.
"""
    try:
        api.upload_file(path_or_fileobj=card.encode(), path_in_repo="README.md",
                        repo_id=repo_id, repo_type="dataset")
    except Exception as e:
        print(f"  README not uploaded: {type(e).__name__}")

    failed = 0
    for f in present:
        p = Path("docs", f)
        try:
            api.upload_file(path_or_fileobj=str(p), path_in_repo=f,
                            repo_id=repo_id, repo_type="dataset")
            print(f"  uploaded {f}")
        except Exception as e:
            failed += 1
            print(f"  FAILED {f}: {type(e).__name__}: {str(e)[:120]}")

    # a small manifest so the site knows what to fetch and when it was last mirrored
    manifest = {
        "repo": repo_id,
        "base": f"https://huggingface.co/datasets/{repo_id}/resolve/main/",
        "files": present,
        "note": "Public dataset, readable with no token. Fetched by the site for files too large to "
                "carry in the repository.",
    }
    try:
        api.upload_file(path_or_fileobj=json.dumps(manifest, indent=1).encode(),
                        path_in_repo="manifest.json", repo_id=repo_id, repo_type="dataset")
        Path("docs/hf_manifest.json").write_text(json.dumps(manifest, indent=1))
        print("  uploaded manifest.json")
    except Exception as e:
        print(f"  manifest not uploaded: {type(e).__name__}")

    print(f"\n{len(present) - failed} of {len(present)} files mirrored")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())

# Triggered again now that HF_TOKEN is present in the repository secrets.
