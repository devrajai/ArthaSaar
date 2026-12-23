#!/usr/bin/env python3
"""build_piotroski_full.py - True 9-point Piotroski F-Score + CFO/PAT + ASM badge.

Reads docs/piotroski_raw_top100.json.gz (from Colab Pack #2) and optional
docs/nse_asm_list.json (NSE Long/Short-Term ASM surveillance list), writing
docs/piotroski_scores.json. Pure Python stdlib (zero pandas/pyarrow needed).

9 Standard Piotroski Signals (FY0 vs FY1):
  Profitability (4):
    1. ROA > 0                     (NI_0 / Assets_0 > 0)
    2. CFO > 0                     (Operating Cash Flow > 0)
    3. Delta ROA > 0               (ROA_0 > ROA_1)
    4. Accruals (CFO > NI)         (Cash quality: CFO_0 > NI_0)
  Leverage / Liquidity / Dilution (3):
    5. Delta Leverage <= 0         (LTD_0/Assets_0 <= LTD_1/Assets_1)
    6. Delta Current Ratio > 0     (CA_0/CL_0 > CA_1/CL_1)
    7. No Share Dilution           (Shares_0 <= Shares_1 * 1.005)
  Operating Efficiency (2):
    8. Delta Gross Margin > 0      (GP_0/Rev_0 > GP_1/Rev_1)
    9. Delta Asset Turnover > 0    (Rev_0/Assets_0 > Rev_1/Assets_1)
"""
from __future__ import annotations

import datetime as dt
import gzip
import json
import math
import sys
from pathlib import Path


def _num(arr, idx: int) -> float | None:
    if not isinstance(arr, list) or idx >= len(arr):
        return None
    v = arr[idx]
    if v is None or isinstance(v, bool):
        return None
    try:
        f = float(v)
        return f if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None


def _div(a: float | None, b: float | None) -> float | None:
    if a is None or b is None or b <= 0:
        return None
    return a / b


def _load_asm_map(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    if not path.exists():
        return out
    try:
        j = json.loads(path.read_text(encoding="utf-8"))
        data = j.get("data") or {}
        for kind, label in (("longterm", "LT-ASM"), ("shortterm", "ST-ASM")):
            block = data.get(kind) or {}
            rows = block.get("data") if isinstance(block, dict) else (block if isinstance(block, list) else [])
            for r in rows or []:
                if not isinstance(r, dict):
                    continue
                sym = str(r.get("symbol") or r.get("SYMBOL") or "").strip().upper()
                stg = str(r.get("asmSurvIndicator") or r.get("survCode") or r.get("stage") or "").strip()
                if sym:
                    out[sym] = f"{label}" + (f" ({stg})" if stg else "")
    except Exception:
        pass
    return out


def score_row(r: dict, asm_map: dict[str, str]) -> dict:
    sym = str(r.get("sym") or "").strip().upper()
    cfo0 = _num(r.get("cfo"), 0)
    ni0, ni1 = _num(r.get("ni"), 0), _num(r.get("ni"), 1)
    rev0, rev1 = _num(r.get("rev"), 0), _num(r.get("rev"), 1)
    gp0, gp1 = _num(r.get("gp"), 0), _num(r.get("gp"), 1)
    a0, a1 = _num(r.get("assets"), 0), _num(r.get("assets"), 1)
    ca0, ca1 = _num(r.get("ca"), 0), _num(r.get("ca"), 1)
    cl0, cl1 = _num(r.get("cl"), 0), _num(r.get("cl"), 1)
    ltd0, ltd1 = _num(r.get("ltd"), 0), _num(r.get("ltd"), 1)
    rec0, rec1 = _num(r.get("rec"), 0), _num(r.get("rec"), 1)
    sh0, sh1 = _num(r.get("shares"), 0), _num(r.get("shares"), 1)

    roa0, roa1 = _div(ni0, a0), _div(ni1, a1)
    lev0, lev1 = _div(ltd0, a0), _div(ltd1, a1)
    cr0, cr1 = _div(ca0, cl0), _div(ca1, cl1)
    gm0, gm1 = _div(gp0, rev0), _div(gp1, rev1)
    at0, at1 = _div(rev0, a0), _div(rev1, a1)

    checks = [
        ("roa_pos", "ROA > 0", None if roa0 is None else roa0 > 0, f"{roa0*100:.1f}%" if roa0 is not None else "n/a"),
        ("cfo_pos", "CFO > 0", None if cfo0 is None else cfo0 > 0, f"₹{cfo0/1e7:,.0f} Cr" if cfo0 is not None else "n/a"),
        ("d_roa", "ROA improving", None if (roa0 is None or roa1 is None) else roa0 > roa1,
         f"{(roa0-roa1)*100:+.1f} pp" if (roa0 is not None and roa1 is not None) else "n/a"),
        ("accrual", "CFO > Net Profit", None if (cfo0 is None or ni0 is None) else cfo0 > ni0,
         f"{cfo0/ni0:.2f}x" if (cfo0 is not None and ni0 and ni0 > 0) else "n/a"),
        ("d_lev", "Debt/Assets <= prev", None if (lev0 is None or lev1 is None) else lev0 <= lev1 + 1e-4,
         f"{lev0*100:.1f}% (prev {lev1*100:.1f}%)" if (lev0 is not None and lev1 is not None) else "n/a"),
        ("d_cr", "Current Ratio up", None if (cr0 is None or cr1 is None) else cr0 > cr1,
         f"{cr0:.2f}x (prev {cr1:.2f}x)" if (cr0 is not None and cr1 is not None) else "n/a"),
        ("no_dil", "No share dilution", None if (sh0 is None or sh1 is None) else sh0 <= sh1 * 1.005,
         f"{(sh0/sh1 - 1)*100:+.2f}%" if (sh0 is not None and sh1 and sh1 > 0) else "n/a"),
        ("d_gm", "Gross Margin up", None if (gm0 is None or gm1 is None) else gm0 > gm1,
         f"{(gm0-gm1)*100:+.1f} pp" if (gm0 is not None and gm1 is not None) else "n/a"),
        ("d_at", "Asset Turnover up", None if (at0 is None or at1 is None) else at0 > at1,
         f"{at0:.2f}x (prev {at1:.2f}x)" if (at0 is not None and at1 is not None) else "n/a"),
    ]

    flags = []
    if cfo0 is not None and ni0 is not None and ni0 > 0 and cfo0 < ni0 * 0.6:
        flags.append(f"Low cash conversion (CFO/PAT {cfo0/ni0:.2f}x)")
    if rec0 is not None and rec1 and rec1 > 0 and rev0 is not None and rev1 and rev1 > 0:
        rec_g = (rec0 / rec1 - 1.0) * 100.0
        rev_g = (rev0 / rev1 - 1.0) * 100.0
        if rec_g > rev_g + 15.0:
            flags.append(f"Receivables +{rec_g:.0f}% vs Rev +{rev_g:.0f}%")
    if sh0 is not None and sh1 and sh1 > 0 and (sh0 / sh1 - 1.0) > 0.03:
        flags.append(f"Share dilution +{(sh0/sh1-1)*100:.1f}%")
    asm = asm_map.get(sym)
    if asm:
        flags.append(f"NSE {asm}")

    avail = sum(1 for _, _, ok, _ in checks if ok is not None)
    passed = sum(1 for _, _, ok, _ in checks if ok is True)
    return {
        "sym": sym,
        "f_score": passed,
        "out_of": avail,
        "asm": asm,
        "cfo_cr": round(cfo0 / 1e7, 1) if cfo0 is not None else None,
        "pat_cr": round(ni0 / 1e7, 1) if ni0 is not None else None,
        "cfo_pat": round(cfo0 / ni0, 2) if (cfo0 is not None and ni0 and ni0 > 0) else None,
        "flags": flags,
        "checks": [{"id": cid, "label": lbl, "pass": ok, "val": val} for cid, lbl, ok, val in checks],
    }


def build(docs: Path, out_path: Path) -> dict:
    raw_p = docs / "piotroski_raw_top100.json.gz"
    if not raw_p.exists():
        print(f"SKIP: {raw_p} missing")
        return {}
    raw = json.loads(gzip.decompress(raw_p.read_bytes()).decode("utf-8"))
    asm_map = _load_asm_map(docs / "nse_asm_list.json")
    rows = [score_row(r, asm_map) for r in raw.get("rows") or []]
    rows.sort(key=lambda r: (-r["f_score"] / max(1, r["out_of"]), -r["f_score"], len(r["flags"]), r["sym"]))
    payload = {
        "updated": dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source_updated": raw.get("updated"),
        "count": len(rows),
        "asm_tracked": len(asm_map),
        "rows": rows,
        "caveat": (
            "True 9-point Piotroski F-Score from Yahoo Finance FY0/FY1 statements. "
            "Banks/NBFCs lack standard Current Ratio/Gross Profit lines (scored out of available items). "
            "Cash-flow quality & surveillance tags are educational checks — not buy/sell advice."
        ),
    }
    out_path.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    return payload


def self_test() -> int:
    sample = {
        "sym": "TEST", "cfo": [120, 100], "ni": [100, 80], "rev": [500, 400], "gp": [200, 150],
        "assets": [1000, 950], "ca": [300, 250], "cl": [150, 150], "ltd": [100, 120],
        "rec": [50, 48], "shares": [100, 100],
    }
    r = score_row(sample, {"TEST": "ST-ASM I"})
    assert r["f_score"] == 9 and r["out_of"] == 9 and r["asm"] == "ST-ASM I", r
    print("build_piotroski_full self-test PASS")
    return 0


def main() -> int:
    args = sys.argv[1:]
    if "--self-test" in args:
        return self_test()
    docs = Path(args[args.index("--docs") + 1]) if "--docs" in args else Path("docs")
    out = Path(args[args.index("--out") + 1]) if "--out" in args else docs / "piotroski_scores.json"
    p = build(docs, out)
    if p:
        print(f"piotroski_scores.json: {p['count']} stocks, asm_tracked={p['asm_tracked']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
