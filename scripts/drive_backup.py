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

# THE DAILY RECORD - what the pipeline collects every night, copied to Drive.
# Until now only the four indicator files above were backed up, so a new F&O stock's OI and
# volume lived in the repository alone. These are the files a rebuild would need: who was in
# F&O on which day, the stock and index open interest, and the day's bhavcopy (every listed
# stock: open, high, low, close, volume).
DAILY_FILES = [
    "docs/fo_membership.json.gz",
    "data/oi/stock_oi_history.parquet",
    "data/oi/oi_history.parquet",
    "docs/fii_dii.json",
    "docs/sector_leadlag.json",
]
# the newest bhavcopy CSV goes into a subfolder so the folder does not fill with 250 files a year
BHAVCOPY_GLOB = "data/csv/cm/cm_*.csv"
BHAVCOPY_FOLDER = "bhavcopy"

SCOPES = ["https://www.googleapis.com/auth/drive.file"]


def _subfolder(svc, parent: str, name: str) -> str:
    """Find or create a folder inside the parent, and return its id."""
    q = (f"name='{name}' and '{parent}' in parents and "
         "mimeType='application/vnd.google-apps.folder' and trashed=false")
    found = svc.files().list(q=q, fields="files(id)", pageSize=1).execute().get("files", [])
    if found:
        return found[0]["id"]
    made = svc.files().create(body={"name": name, "parents": [parent],
                                    "mimeType": "application/vnd.google-apps.folder"},
                              fields="id").execute()
    return made["id"]


def backup_daily(svc, folder: str) -> int:
    """Upload the daily record: membership, open interest, flows, and the day's bhavcopy."""
    from googleapiclient.http import MediaFileUpload

    done = 0
    todo = [(f, folder) for f in DAILY_FILES]
    try:
        import glob as _glob
        csvs = sorted(_glob.glob(BHAVCOPY_GLOB))
        if csvs:
            sub = _subfolder(svc, folder, BHAVCOPY_FOLDER)
            todo.append((csvs[-1], sub))       # only the newest session's file
    except Exception as e:  # noqa: BLE001
        print(f"  bhavcopy lookup failed: {type(e).__name__}: {str(e)[:70]}")

    for rel, parent in todo:
        p = Path(rel)
        if not p.exists():
            print(f"  {p.name}: not present, skipped")
            continue
        name = p.name
        try:
            found = svc.files().list(
                q=f"name='{name}' and '{parent}' in parents and trashed=false",
                fields="files(id)", pageSize=1).execute().get("files", [])
            mime = ("application/gzip" if name.endswith(".gz")
                    else "application/vnd.apache.parquet" if name.endswith(".parquet")
                    else "text/csv" if name.endswith(".csv") else "application/json")
            media = MediaFileUpload(str(p), mimetype=mime, resumable=False)
            if found:
                svc.files().update(fileId=found[0]["id"], media_body=media).execute()
                print(f"  {name}: updated")
            else:
                svc.files().create(body={"name": name, "parents": [parent]},
                                   media_body=media, fields="id").execute()
                print(f"  {name}: uploaded")
            done += 1
        except Exception as e:  # noqa: BLE001
            print(f"  {name}: failed ({type(e).__name__}: {str(e)[:70]})")
    print(f"-> daily record: {done} of {len(todo)} files")
    return done


def main() -> int:
    daily = "--daily" in sys.argv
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
    if daily:
        backup_daily(svc, folder)
    return 0


if __name__ == "__main__":
    sys.exit(main())
