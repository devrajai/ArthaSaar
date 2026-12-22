#!/usr/bin/env python3
"""fetch_amfi_flows.py - AMFI monthly SIP & equity inflow archive builder.

Reads data/mf/amfi_sip_history.csv (columns: month,sip_cr,equity_net_cr,aum_cr)
when maintained by Colab/manual monthly export, AND attempts to fetch AMFI's public
SIP contribution page cleanly (no anti-bot bypass). Never invents numbers.
"""
from __future__ import annotations

import csv
import datetime
import json
import re
import sys
import urllib.request
from pathlib import Path

AMFI_SIP_URL = "https://www.amfiindia.com/mutual-fund"
UA = {"User-Agent": "Mozilla/5.0 (compatible; ArthaSaar/1.0; +https://github.com/devrajai/ArthaSaar)"}


def _parse_sip_rows_from_html(html: str) -> list[dict]:
    """Conservative extractor for table rows containing FY/month and INR Cr SIP values."""
    rows = []
    seen = set()
    for m in re.finditer(
        r"\b((?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*[\s\-]+20\d{2})\b[\s\S]{0,120}?([\d,]{4,7}(?:\.\d{1,2})?)",
        re.sub(r"<[^>]+>", " ", html),
        re.I,
    ):
        lbl = re.sub(r"\s+", " ", m.group(1)).strip()
        try:
            val = float(m.group(2).replace(",", ""))
        except ValueError:
            continue
        key = (lbl.lower(), val)
        if 3000 <= val <= 80000 and key not in seen:  # realistic India monthly SIP Cr sanity range
            seen.add(key)
            rows.append({"label": lbl, "sip_cr": val})
    return rows


def build(hist_csv: Path, out_path: Path, try_live: bool = True) -> dict:
    rows = []
    if hist_csv.exists():
        with hist_csv.open("r", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                m = (r.get("month") or "").strip()[:7]
                if not m:
                    continue
                def f(k: str) -> float | None:
                    v = (r.get(k) or "").strip()
                    try:
                        return float(v) if v else None
                    except ValueError:
                        return None
                rows.append({"month": m, "sip_cr": f("sip_cr"), "equity_net_cr": f("equity_net_cr"), "aum_cr": f("aum_cr")})
        rows.sort(key=lambda x: x["month"])

    live_found = []
    live_err = None
    if try_live:
        try:
            req = urllib.request.Request(AMFI_SIP_URL, headers=UA)
            with urllib.request.urlopen(req, timeout=20) as resp:
                html = resp.read().decode("utf-8", "replace")
            live_found = _parse_sip_rows_from_html(html)
        except Exception as e:
            live_err = type(e).__name__

    status = "ok" if rows else ("live_preview" if live_found else "awaiting_archive")
    payload = {
        "updated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "status": status,
        "expected_file": str(hist_csv),
        "expected_columns": ["month", "sip_cr", "equity_net_cr", "aum_cr"],
        "rows": rows,
        "live_preview_count": len(live_found),
        "live_preview": live_found[:24],
        "live_error": live_err,
        "note": (
            "AMFI publishes monthly SIP and equity inflow summaries in HTML/PDF tables. "
            "Upload data/mf/amfi_sip_history.csv for a verified multi-year SIP vs Nifty drawdown series; "
            "when missing, no figures are fabricated."
        ),
    }
    out_path.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    return payload


def self_test() -> int:
    sample = "<tr><td>November 2026</td><td>29,445</td></tr><tr><td>December 2026</td><td>30,120.5</td></tr>"
    parsed = _parse_sip_rows_from_html(sample)
    assert len(parsed) == 2 and parsed[0]["sip_cr"] == 29445.0
    print("fetch_amfi_flows self-test PASS")
    return 0


def main() -> int:
    args = sys.argv[1:]
    if "--self-test" in args:
        return self_test()
    no_live = "--no-live" in args
    src = Path(args[args.index("--in") + 1]) if "--in" in args else Path("data/mf/amfi_sip_history.csv")
    out = Path(args[args.index("--out") + 1]) if "--out" in args else Path("docs/amfi_flows.json")
    p = build(src, out, try_live=not no_live)
    print(f"amfi_flows.json: status={p['status']}, rows={len(p['rows'])}, live={p['live_preview_count']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
