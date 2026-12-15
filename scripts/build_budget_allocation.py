#!/usr/bin/env python3
"""
build_budget_allocation.py - 10 saal ka ministry-wise budget data, indiabudget.gov.in se seedha.

KYA KAAM KARTA HAI. Har saal ka `stat6.pdf` (Expenditure Profile, Statement 6) utaarta hai aur
ministry-wise numbers nikaalta hai. Maine khud test kiya: 2017-18 se 2025-26 tak har saal ka PDF
milta hai, aur har PDF mein 40+ ministries hain, 4 saal ke columns ke saath.

KYA HAI YEH DATA, AUR KYA NAHI. Yeh "allocation under the object head grants for creation of capital
assets" hai - matlab capital asset banane ke liye diya gaya paisa, ministry-wise. Yeh TOTAL budget
allocation NAHI hai (jo revenue + capital + transfers sab jodta hai). Toh isse "kis ministry ko
kitna mila" ka seedha jawab nahi milega; milega "kis ministry ko capital asset ke liye kitna mila" -
jo phir bhi ek asli allocation measure hai aur ministry ke hisaab se badalta hai.

KYUN YEH PHIR BHI KAAM KA HAI. Sector rotation ka sawaal yeh hai ki budget ka paisa kis sector mein
gaya. Capital-asset grants infrastructure-heavy ministries (Railways, Roads, Defence, Power) ko zyada
jaate hain, toh yeh ek usable proxy hai - par main isko "total allocation" nahi kahunga.

Usage
-----
  python build_budget_allocation.py --out docs/budget_allocation.json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.request
from pathlib import Path

NUM = re.compile(r"^[0-9][0-9,]*(\.[0-9]+)?$")
SKIP = re.compile(r"^(STATEMENT|Expenditure Profile|MINISTRY/DEPARTMENT|Revenue|Capital|Total|"
                  r"Actuals|Budget|Revised|Estimates|Demand No|In |\(In|Notes)", re.I)
UA = "Mozilla/5.0 (compatible; ArthaSaar/1.0)"

YEARS = [f"{y}-{str(y + 1)[-2:]}" for y in range(2017, 2026)]
PATTERNS = ["budget{y}/doc/eb/stat6.pdf", "doc/eb/stat6.pdf"]

# ministry -> ArthaSaar sector. Sirf woh jahan mapping saaf hai.
SECTOR_MAP = {
    "railways": "Railways", "road transport": "Infrastructure", "highways": "Infrastructure",
    "defence": "Defence", "power": "Power", "renewable energy": "Power",
    "agriculture": "Agriculture", "health": "Healthcare", "education": "Education",
    "information technology": "Information Technology", "electronics": "Information Technology",
    "telecommunication": "Telecommunication", "shipping": "Infrastructure",
    "civil aviation": "Infrastructure", "housing": "Real Estate", "urban": "Real Estate",
    "water": "Utilities", "jal shakti": "Utilities", "steel": "Metals & Mining",
    "mines": "Metals & Mining", "coal": "Energy", "petroleum": "Oil & Gas",
    "chemicals": "Chemicals", "fertilisers": "Chemicals", "textiles": "Textiles",
    "food processing": "Fast Moving Consumer Goods", "consumer affairs": "Fast Moving Consumer Goods",
}


def fetch(url):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=45) as r:
            return r.read()
    except Exception:
        return None


def parse(raw):
    import pymupdf
    doc = pymupdf.open(stream=raw, filetype="pdf")
    rows = []
    for page in doc:
        lines = [l.strip() for l in page.get_text().splitlines() if l.strip()]
        i = 0
        while i < len(lines):
            line = lines[i]
            is_m = (line.startswith("Ministry of") or line.startswith("Department of")
                    or ("Ministry" in line and len(line) > 14))
            if is_m and not NUM.match(line) and not SKIP.match(line):
                nums, j = [], i + 1
                while j < len(lines) and len(nums) < 8:
                    if NUM.match(lines[j]):
                        nums.append(float(lines[j].replace(",", "")))
                        j += 1
                    elif lines[j] in ("...", "-", "\u2014"):
                        nums.append(0.0)
                        j += 1
                    else:
                        break
                if len(nums) >= 2:
                    rows.append({"ministry": line, "values": nums})
                    i = j
                    continue
            i += 1
    return rows


def map_sector(ministry):
    m = ministry.lower()
    for k, v in SECTOR_MAP.items():
        if k in m:
            return v
    return "Unclassified"


def main() -> int:
    ap = argparse.ArgumentParser(description="10 saal ka ministry-wise budget data.")
    ap.add_argument("--out", default="")
    ap.add_argument("--cache", default="/tmp/budget_pdfs")
    args = ap.parse_args()

    cache = Path(args.cache)
    cache.mkdir(parents=True, exist_ok=True)

    by_year = {}
    for yr in YEARS:
        pdf = cache / f"stat6_{yr}.pdf"
        raw = None
        if pdf.exists() and pdf.stat().st_size > 10000:
            raw = pdf.read_bytes()
        else:
            for pat in PATTERNS:
                url = "https://www.indiabudget.gov.in/" + pat.format(y=yr)
                raw = fetch(url)
                if raw and raw[:4] == b"%PDF":
                    pdf.write_bytes(raw)
                    break
                raw = None
        if not raw:
            print(f"  {yr}: PDF nahi mila")
            continue
        rows = parse(raw)
        by_year[yr] = rows
        print(f"  {yr}: {len(rows)} ministries")

    if not by_year:
        raise SystemExit("koi data nahi mila")

    # latest budget estimates column = last value in each row
    sector_totals = {}
    for yr, rows in by_year.items():
        agg = {}
        for r in rows:
            if not r["values"]:
                continue
            v = r["values"][-1]
            sec = map_sector(r["ministry"])
            agg[sec] = agg.get(sec, 0.0) + v
        sector_totals[yr] = {k: round(v, 1) for k, v in sorted(agg.items(), key=lambda x: -x[1])}

    out = {
        "source": "indiabudget.gov.in Expenditure Profile, Statement 6",
        "what_this_is": ("Allocation under the object head grants for creation of capital assets, "
                         "ministry-wise. NOT total budget allocation - revenue, capital and transfers "
                         "are not summed here. It is a capital-spend proxy, not the whole budget."),
        "years": sorted(by_year),
        "ministries_per_year": {k: len(v) for k, v in by_year.items()},
        "sector_totals_crore": sector_totals,
        "raw": {k: v for k, v in by_year.items()},
        "note": "",
    }

    # year-over-year change per sector
    yrs = sorted(sector_totals)
    if len(yrs) >= 2:
        a, b = sector_totals[yrs[-2]], sector_totals[yrs[-1]]
        changes = []
        for sec in set(a) | set(b):
            va, vb = a.get(sec, 0), b.get(sec, 0)
            if va > 100:
                changes.append((sec, round((vb / va - 1) * 100, 1), vb))
        changes.sort(key=lambda x: -x[1])
        out["yoy_change_pct"] = {c[0]: c[1] for c in changes}
        top = ", ".join(f"{c[0]} {c[1]:+.1f}%" for c in changes[:5])
        down = ", ".join(f"{c[0]} {c[1]:+.1f}%" for c in changes[-3:])
        out["note"] = (
            f"{len(by_year)} SAAL KA DATA, {len(out['sector_totals_crore'][yrs[-1]])} SECTORS. "
            f"{yrs[-1]} mein sabse zyada capital-asset allocation: "
            + ", ".join(f"{k} ({v:,.0f} cr)" for k, v in list(sector_totals[yrs[-1]].items())[:4])
            + f".\n\nSABSE ZYADA BADHOTRI {yrs[-2]} se {yrs[-1]}: {top}. Sabse zyada girawat: {down}."
            f"\n\nSAAF BAAT: yeh capital-asset grants hain, total budget allocation nahi. Sector "
            f"rotation ka test ab ho sakta hai, par yeh keh kar nahi ki 'budget mein is sector ko "
            f"zyada mila' - yeh keh kar ki 'capital asset ke liye is sector ko zyada mila'."
        )

    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"wrote {args.out}")

    print(f"\n{len(by_year)} years")
    if yrs:
        print(f"\n  {yrs[-1]} sector totals (crore):")
        for k, v in list(sector_totals[yrs[-1]].items())[:10]:
            print(f"    {k:<28} {v:>12,.0f}")
    if out.get("yoy_change_pct"):
        print(f"\n  YoY change {yrs[-2]} -> {yrs[-1]}:")
        for k, v in list(out["yoy_change_pct"].items())[:8]:
            print(f"    {k:<28} {v:>+8.1f}%")
    return 0


if __name__ == "__main__":
    sys.exit(main())
