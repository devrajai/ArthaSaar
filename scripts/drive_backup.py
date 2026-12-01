#!/usr/bin/env python3
"""
drive_backup.py - keep a copy of the daily record in Google Drive.

WHY A COPY AND NOT THE ONLY COPY
The repository is the data bank: versioned, public, free, and readable by anyone without a key.
Drive is a backup, not the source of truth. If the service-account secret is missing the script
says so and exits 0 - a backup that silently fails is worse than one that announces it is not
running.

FILES
  docs/indicator_daily.json   the daily reading and the running hit rate
  docs/rule_tests.json        the eight fixed rules and their results
  docs/astro_claims.json      what the prediction channel claimed, by date

Usage
-----
  GOOGLE_SA_JSON='{...}' ARTHASAAR_DRIVE_FOLDER='<folder id>' python scripts/drive_backup.py
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

FILES = [
    "docs/indicator_daily.json",
    "docs/rule_tests.json",
    "docs/astro_claims.json",
    "docs/indicators.json",
]
SCOPES = ["https://www.googleapis.com/auth/drive.file"]


def main() -> int:
    raw = (os.environ.get("GOOGLE_SA_JSON") or "").strip()
    folder = (os.environ.get("ARTHASAAR_DRIVE_FOLDER") or "").strip()
    if not raw or not folder:
        print("no Drive credentials - backup skipped, the repository copy is still current")
        return 0
    try:
        from google.oauth2 import service_account
        from googleapiclient.discovery import build
        from googleapiclient.http import MediaFileUpload
    except ImportError:
        print("google client libraries not installed - backup skipped")
        return 0

    try:
        info = json.loads(raw)
        creds = service_account.Credentials.from_service_account_info(info, scopes=SCOPES)
        svc = build("drive", "v3", credentials=creds, cache_discovery=False)
    except Exception as e:
        print(f"Drive auth failed: {type(e).__name__}: {str(e)[:90]}")
        return 0

    done = 0
    for rel in FILES:
        p = Path(rel)
        if not p.exists():
            print(f"  {p.name}: not present, skipped")
            continue
        name = p.name
        try:
            found = svc.files().list(
                q=f"name='{name}' and '{folder}' in parents and trashed=false",
                fields="files(id)", pageSize=1).execute().get("files", [])
            media = MediaFileUpload(str(p), mimetype="application/json", resumable=False)
            if found:
                svc.files().update(fileId=found[0]["id"], media_body=media).execute()
                print(f"  {name}: updated")
            else:
                svc.files().create(body={"name": name, "parents": [folder]},
                                   media_body=media, fields="id").execute()
                print(f"  {name}: uploaded")
            done += 1
        except Exception as e:
            print(f"  {name}: failed ({type(e).__name__}: {str(e)[:70]})")

    print(f"-> Drive backup: {done} of {len(FILES)} files")
    return 0


if __name__ == "__main__":
    sys.exit(main())
