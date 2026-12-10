#!/usr/bin/env python3
"""
Single-Source-of-Truth Lot Size Sync & Automated `needs_verify` Linter
======================================================================
1. Reads `public/data/lot_sizes.json` (or `lot_sizes.json`).
2. Replaces hardcoded Nifty/BankNifty/FinNifty/Sensex lot numbers inside F&O Q&A rows
   with live values from `lot_sizes.json` whenever SEBI/NSE/BSE revises lot sizes.
3. Automatically sets `needs_verify = "yes"` on any row containing time-sensitive
   numbers (lot sizes, STT, repo rate, tax slabs/rates, UPI caps, budget figures)
   so zero manual flagging is ever required.
"""

from __future__ import annotations

import csv
import glob
import json
import os
import re

VERIFY_RE = re.compile(
    r"(\b(lot size|lot\s*\d+|stt|repo rate|stcg|ltcg|section\s*\d+|80c|80ccd|87a|tds|tcs|"
    r"upi limit|5 lakh|2 lakh|1\.25 lakh|12\.5%|20%|0\.05%|0\.15%|6\.00%|7\.1%|"
    r"budget 2026|2026|2027|t\+3|t\+1|almm|ndcf|lock-in)\b)",
    flags=re.IGNORECASE,
)


def load_lots(path: str = "lot_sizes.json") -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)["indices"]


def patch_text_lots(text: str, lots: dict) -> str:
    n_lot = lots["NIFTY"]["lot_size"]
    bn_lot = lots["BANKNIFTY"]["lot_size"]
    fn_lot = lots["FINNIFTY"]["lot_size"]
    sx_lot = lots["SENSEX"]["lot_size"]

    # Replace template tokens if present
    text = (
        text.replace("{{NIFTY_LOT}}", str(n_lot))
        .replace("{{BANKNIFTY_LOT}}", str(bn_lot))
        .replace("{{FINNIFTY_LOT}}", str(fn_lot))
        .replace("{{SENSEX_LOT}}", str(sx_lot))
    )

    # Update explicit index lot references when SEBI revises lot_sizes.json
    text = re.sub(r"(Nifty(?:\s*50)?\s*(?:\(|ka\s+|—|:)?\s*lot(?:\s*size)?\s*(?:=|is|hai|ka)?\s*)\d+", rf"\g<1>{n_lot}", text, flags=re.I)
    text = re.sub(r"(Bank\s*Nifty\s*(?:\(|ka\s+|—|:)?\s*lot(?:\s*size)?\s*(?:=|is|hai|ka)?\s*)\d+", rf"\g<1>{bn_lot}", text, flags=re.I)
    text = re.sub(r"(Fin\s*Nifty\s*(?:\(|ka\s+|—|:)?\s*lot(?:\s*size)?\s*(?:=|is|hai|ka)?\s*)\d+", rf"\g<1>{fn_lot}", text, flags=re.I)
    text = re.sub(r"(Sensex\s*(?:\(|ka\s+|—|:)?\s*lot(?:\s*size)?\s*(?:=|is|hai|ka)?\s*)\d+", rf"\g<1>{sx_lot}", text, flags=re.I)
    return text


def sync_all_csvs(pattern: str = "*_qa*.csv", lot_file: str = "lot_sizes.json") -> None:
    lots = load_lots(lot_file)
    total_rows = 0
    flagged_verify = 0
    lot_rows_touched = 0

    for path in sorted(glob.glob(pattern)):
        if "index" in path:
            continue
        with open(path, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            fieldnames = reader.fieldnames or ["id", "section", "question", "answer", "paraphrases", "tags", "needs_verify"]
            rows = list(reader)

        changed = False
        for r in rows:
            total_rows += 1
            orig_a = r.get("answer", "")
            new_a = patch_text_lots(orig_a, lots)
            if new_a != orig_a:
                r["answer"] = new_a
                lot_rows_touched += 1
                changed = True

            nv = str(r.get("needs_verify", "")).strip().lower()
            if nv != "yes" and VERIFY_RE.search(r.get("question", "") + " " + r.get("answer", "")):
                r["needs_verify"] = "yes"
                changed = True
            if str(r.get("needs_verify", "")).strip().lower() == "yes":
                flagged_verify += 1

        if changed:
            with open(path, "w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=fieldnames)
                w.writeheader()
                w.writerows(rows)

    print(f"Synced {total_rows} rows: {lot_rows_touched} lot-size rows updated from {lot_file}, {flagged_verify} rows auto-flagged needs_verify='yes'.")


if __name__ == "__main__":
    sync_all_csvs()
