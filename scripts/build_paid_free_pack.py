#!/usr/bin/env python3
"""build_paid_free_pack.py - Pure-stdlib builders for 4 free "pro terminal" JSONs.

Writes (all derived strictly from existing docs/ files, zero fabricated values):
  1. docs/india_fci.json     - India Financial Conditions Index (0-100 monthly, 2017-present)
                               blending India VIX, 10Y G-Sec yield, USD/INR 12m change,
                               Gold (INR) 12m change, and Bank Nifty vs Nifty RS.
                               Also reports forward 3M/6M/12M Nifty returns by regime.
  2. docs/health_scores.json - Transparent 0-7 Financial Health Checklist & Red Flags
                               for ~220 NSE companies from docs/company_financials.json.
                               Honest caveat: CFO & receivables are not in the source file,
                               so this is NOT a full 9-point Piotroski F-Score.
  3. docs/theme_trees.json   - 6 "Pick-and-Shovel" Indian supply-chain theme maps joining
                               screener.json(.gz), company_financials.json and shareholding.json.
  4. docs/chart_quiz.json    - 10 anonymized real 10-year NSE episodes from docs/history.json
                               for "Spot the Bias" (60-day run-up hidden, reveals +20d/+60d).

Zero third-party dependencies (pure Python stdlib). Safe in Termux & CI.
"""
from __future__ import annotations

import datetime
import gzip
import json
import math
import statistics
import sys
from pathlib import Path

THEMES = [
    {
        "id": "defence_rail",
        "title": "Defence & Aerospace",
        "thesis": "Domestic order-book ecosystem spanning radar/avionics, aircraft, shipbuilding and energetics.",
        "nodes": [
            {"sym": "HAL", "stage": "OEM / Platforms", "role": "Aircraft & helicopters"},
            {"sym": "BEL", "stage": "Electronics", "role": "Radar, EW & missile electronics"},
            {"sym": "MAZDOCK", "stage": "Shipbuilding", "role": "Submarines & warships"},
            {"sym": "SOLARINDS", "stage": "Consumables", "role": "Explosives & ammunition"},
            {"sym": "MTARTECH", "stage": "Precision Mfg", "role": "Nuclear/aero/space parts"},
            {"sym": "LT", "stage": "EPC / Integration", "role": "Heavy engineering & defence systems"},
        ],
    },
    {
        "id": "power_grid_dc",
        "title": "Power Grid & Data Centres",
        "thesis": "Pick-and-shovel hardware behind grid expansion, electrification and hyperscale power loads.",
        "nodes": [
            {"sym": "NTPC", "stage": "Generation", "role": "Thermal + renewable capacity"},
            {"sym": "TATAPOWER", "stage": "Gen & Dist.", "role": "Utilities, solar & EV charging"},
            {"sym": "POWERGRID", "stage": "Transmission", "role": "National HV grid backbone"},
            {"sym": "SIEMENS", "stage": "Grid Gear", "role": "Switchgear, drives & automation"},
            {"sym": "ABB", "stage": "Grid Gear", "role": "Electrification & robotics"},
            {"sym": "CGPOWER", "stage": "Transformers", "role": "Motors, transformers & switchgear"},
            {"sym": "APARINDS", "stage": "Conductors", "role": "Conductors, cables & spec. oils"},
            {"sym": "POLYCAB", "stage": "Cables", "role": "Power cables & wires"},
            {"sym": "KEI", "stage": "Cables", "role": "EHV & industrial cables"},
            {"sym": "POWERINDIA", "stage": "HVDC", "role": "Grid automation & HVDC"},
            {"sym": "CUMMINSIND", "stage": "Backup Power", "role": "Data-centre gensets & engines"},
        ],
    },
    {
        "id": "ems_elec",
        "title": "EMS & Electronics Mfg",
        "thesis": "Contract manufacturing, components and industrial cabling riding import substitution.",
        "nodes": [
            {"sym": "DIXON", "stage": "EMS OEM", "role": "Phones, TVs & consumer electronics"},
            {"sym": "HAVELLS", "stage": "Consumer Elec", "role": "Switchgear, cables & appliances"},
            {"sym": "RRKABEL", "stage": "Wires & Cables", "role": "Building wires & exports"},
            {"sym": "VOLTAS", "stage": "Cooling", "role": "HVAC & commercial projects"},
            {"sym": "BLUESTARCO", "stage": "Cooling", "role": "HVAC / data-centre chillers"},
            {"sym": "BHEL", "stage": "Heavy Elec", "role": "Power & industrial equipment"},
        ],
    },
    {
        "id": "ev_auto",
        "title": "Auto, EV & Ancillaries",
        "thesis": "Vehicle OEMs plus tier-1 component suppliers exposed to drivetrain and sensor content growth.",
        "nodes": [
            {"sym": "M&M", "stage": "OEM", "role": "SUVs, tractors & EVs"},
            {"sym": "MARUTI", "stage": "OEM", "role": "Passenger vehicles & hybrids"},
            {"sym": "BAJAJ-AUTO", "stage": "OEM", "role": "2W/3W exports & EV scooters"},
            {"sym": "EICHERMOT", "stage": "OEM", "role": "Premium motorcycles & CVs"},
            {"sym": "MOTHERSON", "stage": "Tier-1", "role": "Wiring harnesses & assemblies"},
            {"sym": "UNOMINDA", "stage": "Tier-1", "role": "Switches, lighting & EV kits"},
            {"sym": "SONACOMS", "stage": "EV Drivetrain", "role": "Differential gears & traction motors"},
            {"sym": "SCHAEFFLER", "stage": "Bearings", "role": "Precision bearings & chassis"},
            {"sym": "MRF", "stage": "Tyres", "role": "Replacement & OEM tyres"},
        ],
    },
    {
        "id": "capex_infra",
        "title": "Railways, Ports & Infra",
        "thesis": "Core logistics, EPC, steel pipes and cement beneficiaries of public and private capex.",
        "nodes": [
            {"sym": "LT", "stage": "EPC Leader", "role": "Infra, metros, water & power"},
            {"sym": "RVNL", "stage": "Rail EPC", "role": "Tracks, electrification & stations"},
            {"sym": "IRFC", "stage": "Rail Finance", "role": "Rolling-stock leasing NBFC"},
            {"sym": "ADANIPORTS", "stage": "Ports", "role": "Cargo terminals & logistics"},
            {"sym": "JSWINFRA", "stage": "Ports", "role": "Captive & third-party cargo"},
            {"sym": "ULTRACEMCO", "stage": "Cement", "role": "Pan-India cement capacity"},
            {"sym": "APLAPOLLO", "stage": "Tubes", "role": "Structural steel tubes"},
            {"sym": "WELCORP", "stage": "Pipes", "role": "Water & gas line pipes"},
        ],
    },
    {
        "id": "digital_credit",
        "title": "Banks, NBFCs & Infra Lenders",
        "thesis": "Credit transmission chain from sovereign lenders and big banks to asset managers.",
        "nodes": [
            {"sym": "HDFCBANK", "stage": "Large Bank", "role": "Retail + corporate deposit moat"},
            {"sym": "ICICIBANK", "stage": "Large Bank", "role": "Balanced credit growth"},
            {"sym": "SBIN", "stage": "PSU Bank", "role": "Systemic deposit & capex lender"},
            {"sym": "KOTAKBANK", "stage": "Private Bank", "role": "Conservative retail/wealth mix"},
            {"sym": "BAJFINANCE", "stage": "Consumer NBFC", "role": "High-velocity retail lending"},
            {"sym": "CHOLAFIN", "stage": "Vehicle NBFC", "role": "CV/tractor & LAP lending"},
            {"sym": "PFC", "stage": "Power NBFC", "role": "Grid & renewable project finance"},
            {"sym": "HDFCAMC", "stage": "Asset Mgmt", "role": "Mutual fund SIP & fee pool"},
            {"sym": "JIOFIN", "stage": "FinTech", "role": "New-age lending & AMC JV"},
        ],
    },
]


def _load_json(path: Path):
    if path.suffix == ".gz":
        return json.loads(gzip.decompress(path.read_bytes()).decode("utf-8"))
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    gz = path.with_suffix(path.suffix + ".gz")
    if gz.exists():
        return json.loads(gzip.decompress(gz.read_bytes()).decode("utf-8"))
    raise FileNotFoundError(str(path))


def _pct_rank_expanding(vals: list[float], idx: int, min_history: int = 12) -> float | None:
    """Expanding percentile rank (0..100) using ONLY history <= idx (no look-ahead!)."""
    cur = vals[idx]
    if cur is None:
        return None
    hist = [v for v in vals[: idx + 1] if v is not None]
    if len(hist) < min_history:
        return None
    le = sum(1 for v in hist if v <= cur)
    return 100.0 * le / len(hist)


def _monthly_last(pairs: list[list]) -> dict[str, float]:
    out: dict[str, float] = {}
    for row in pairs:
        if len(row) < 2 or row[1] is None:
            continue
        d = str(row[0])[:7]
        try:
            out[d] = float(row[1])
        except (TypeError, ValueError):
            continue
    return out


def build_india_fci(docs: Path, out_path: Path) -> dict:
    vix_raw = _load_json(docs / "vix.json")
    bond_raw = _load_json(docs / "india_bond.json")
    lh_raw = _load_json(docs / "long_history.json")
    ih_raw = _load_json(docs / "index_history.json")
    mcx_raw = _load_json(docs / "mcx_proxy.json") if (docs / "mcx_proxy.json").exists() else {}
    comm_raw = _load_json(docs / "commodities.json") if (docs / "commodities.json").exists() else {}
    yc_raw = _load_json(docs / "yield_curve.json") if (docs / "yield_curve.json").exists() else {}

    vix_m = _monthly_last(vix_raw.get("series") or [])
    bond_m = _monthly_last(bond_raw.get("series") or [])
    gold_m = _monthly_last(mcx_raw.get("gold_10g") or [])

    def lh_map(sym: str) -> dict[str, float]:
        s = (lh_raw.get("series") or {}).get(sym) or {}
        return {str(d)[:7]: float(c) for d, c in zip(s.get("d") or [], s.get("c") or []) if c is not None}

    nifty_m = lh_map("^NSEI")
    bank_m = lh_map("^NSEBANK")
    fx_m = lh_map("INR=X")

    # Fill Nifty/Bank Nifty from daily index_history if newer/missing months
    for entry in ih_raw.get("indices") or []:
        sym = entry.get("symbol")
        target = nifty_m if sym == "^NSEI" else (bank_m if sym == "^NSEBANK" else None)
        if target is None:
            continue
        for bar in entry.get("daily") or []:
            if len(bar) >= 5 and bar[4] is not None:
                ym = str(bar[0])[:7]
                if ym not in target:
                    target[ym] = float(bar[4])

    months = sorted(set(vix_m) & set(nifty_m) & set(fx_m))
    # Build aligned raw series
    s_vix = [vix_m.get(m) for m in months]
    # Forward-fill latest bond yield up to 2 months if bond file lags slightly
    s_bond: list[float | None] = []
    last_b = None
    last_b_idx = -99
    for i, m in enumerate(months):
        if m in bond_m:
            last_b = bond_m[m]
            last_b_idx = i
        s_bond.append(last_b if (last_b is not None and i - last_b_idx <= 2) else None)

    s_fx12: list[float | None] = []
    s_gold12: list[float | None] = []
    s_bn_rs: list[float | None] = []
    for i, m in enumerate(months):
        if i >= 12 and fx_m.get(months[i]) and fx_m.get(months[i - 12]):
            s_fx12.append((fx_m[m] / fx_m[months[i - 12]] - 1.0) * 100.0)
        else:
            s_fx12.append(None)
        if i >= 12 and gold_m.get(m) and gold_m.get(months[i - 12]):
            s_gold12.append((gold_m[m] / gold_m[months[i - 12]] - 1.0) * 100.0)
        else:
            s_gold12.append(None)
        if bank_m.get(m) and nifty_m.get(m) and i >= 6 and bank_m.get(months[i - 6]) and nifty_m.get(months[i - 6]):
            rs_now = bank_m[m] / nifty_m[m]
            rs_prev = bank_m[months[i - 6]] / nifty_m[months[i - 6]]
            # Invert so HIGHER = tighter (bank underperforming = tighter credit conditions)
            s_bn_rs.append(-(rs_now / rs_prev - 1.0) * 100.0)
        else:
            s_bn_rs.append(None)

    weights = {"vix": 0.30, "bond10y": 0.25, "usdinr_12m": 0.20, "bank_rs_inv": 0.15, "gold_inr_12m": 0.10}
    raw_map = {
        "vix": s_vix,
        "bond10y": s_bond,
        "usdinr_12m": s_fx12,
        "bank_rs_inv": s_bn_rs,
        "gold_inr_12m": s_gold12,
    }

    series_out = []
    for i, m in enumerate(months):
        num = 0.0
        den = 0.0
        comps = {}
        for k, w in weights.items():
            rk = _pct_rank_expanding(raw_map[k], i, min_history=12)
            if rk is not None:
                num += w * rk
                den += w
                comps[k] = round(rk, 1)
        fci = round(num / den, 1) if den >= 0.65 else None
        if fci is not None:
            series_out.append({
                "m": m,
                "fci": fci,
                "nifty": round(nifty_m[m], 2),
                "comps": comps,
            })

    # Forward Nifty return check by FCI regime (honest base rates!)
    regime_stats = {}
    nifty_by_m = {r["m"]: r["nifty"] for r in series_out}
    all_m_list = [r["m"] for r in series_out]
    for label, lo, hi in [("Loose (0-35)", 0, 35), ("Neutral (35-65)", 35, 65), ("Tight (65-100)", 65, 101)]:
        entry = {"months": 0, "horizons": {}}
        for h_name, h_step in [("3m", 3), ("6m", 6), ("12m", 12)]:
            rets = []
            base_rets = []
            for idx, row in enumerate(series_out):
                if idx + h_step >= len(series_out):
                    continue
                ret = (series_out[idx + h_step]["nifty"] / row["nifty"] - 1.0) * 100.0
                base_rets.append(ret)
                if lo <= row["fci"] < hi:
                    rets.append(ret)
            if h_name == "3m":
                entry["months"] = sum(1 for r in series_out if lo <= r["fci"] < hi)
            if rets:
                entry["horizons"][h_name] = {
                    "n": len(rets),
                    "mean_pct": round(sum(rets) / len(rets), 2),
                    "median_pct": round(statistics.median(rets), 2),
                    "up_pct": round(100.0 * sum(1 for x in rets if x > 0) / len(rets), 1),
                    "base_mean_pct": round(sum(base_rets) / len(base_rets), 2),
                    "base_up_pct": round(100.0 * sum(1 for x in base_rets if x > 0) / len(base_rets), 1),
                }
        regime_stats[label] = entry

    latest = series_out[-1] if series_out else None
    zone = None
    if latest:
        f = latest["fci"]
        zone = "Loose" if f < 35 else ("Neutral" if f < 65 else "Tight")

    # Component latest raw values + data ages
    latest_components = [
        {"key": "vix", "label": "India VIX", "weight_pct": 30, "raw": vix_raw.get("latest"), "unit": "",
         "pct_rank": (latest or {}).get("comps", {}).get("vix"), "updated": str(vix_raw.get("updated", ""))[:10],
         "meaning": "Higher VIX = tighter fear/options stress"},
        {"key": "bond10y", "label": "India 10Y G-Sec Yield", "weight_pct": 25, "raw": bond_raw.get("latest"), "unit": "%",
         "pct_rank": (latest or {}).get("comps", {}).get("bond10y"), "updated": str(bond_raw.get("updated", ""))[:10],
         "meaning": "Higher yield = higher cost of capital"},
        {"key": "usdinr_12m", "label": "USD/INR 12M Change", "weight_pct": 20,
         "raw": round(s_fx12[-1], 2) if s_fx12 and s_fx12[-1] is not None else None, "unit": "%",
         "pct_rank": (latest or {}).get("comps", {}).get("usdinr_12m"), "updated": months[-1] if months else None,
         "meaning": "Faster INR depreciation = tighter external conditions"},
        {"key": "bank_rs_inv", "label": "Bank Nifty vs Nifty (6M RS inv.)", "weight_pct": 15,
         "raw": round(-s_bn_rs[-1], 2) if s_bn_rs and s_bn_rs[-1] is not None else None, "unit": "pp",
         "pct_rank": (latest or {}).get("comps", {}).get("bank_rs_inv"), "updated": months[-1] if months else None,
         "meaning": "Banks lagging Nifty = tighter domestic credit proxy"},
        {"key": "gold_inr_12m", "label": "Gold (INR) 12M Change", "weight_pct": 10,
         "raw": round(s_gold12[-1], 2) if s_gold12 and s_gold12[-1] is not None else None, "unit": "%",
         "pct_rank": (latest or {}).get("comps", {}).get("gold_inr_12m"), "updated": str(mcx_raw.get("updated", ""))[:10],
         "meaning": "Rapid safe-haven bid often accompanies risk-off tightness"},
    ]

    # Attach latest crude snapshot (informational only; not in historical index since no daily series)
    crude_snap = None
    for row in comm_raw.get("rows") or []:
        if "crude" in str(row.get("label", "")).lower() or row.get("symbol") in ("CL=F", "BZ=F"):
            crude_snap = row
            break

    payload = {
        "updated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "as_of": latest["m"] if latest else None,
        "fci": latest["fci"] if latest else None,
        "zone": zone,
        "scale": "0 = loosest in expanding history, 100 = tightest",
        "components": latest_components,
        "crude_snapshot": crude_snap,
        "yield_curve_ref": {
            "inverted_pct_of_days": yc_raw.get("inverted_pct_of_days"),
            "episodes": yc_raw.get("episodes"),
            "note": yc_raw.get("note"),
        } if yc_raw else None,
        "series": series_out,
        "regime_forward_nifty": regime_stats,
        "caveat": (
            "Expanding-window percentile ranks only use history up to each month (no look-ahead). "
            "Crude oil is shown as a snapshot only because a 10Y daily Brent/INR series is not in docs/. "
            "Small sample of macro regimes (~10 years); do not treat FCI readings as a timing signal."
        ),
    }
    out_path.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    return payload


def _safe_num(arr, idx: int = 0) -> float | None:
    if not isinstance(arr, list) or idx >= len(arr):
        return None
    v = arr[idx]
    if v is None or isinstance(v, bool):
        return None
    try:
        fv = float(v)
        return fv if math.isfinite(fv) else None
    except (TypeError, ValueError):
        return None


def build_health_scores(docs: Path, out_path: Path) -> dict:
    cf = _load_json(docs / "company_financials.json")
    companies = cf.get("companies") or {}
    rows = []

    for key, c in companies.items():
        sym = str(key).replace(".NS", "").replace(".BO", "")
        rev0, rev1 = _safe_num(c.get("revenue"), 0), _safe_num(c.get("revenue"), 1)
        pat0, pat1 = _safe_num(c.get("profit"), 0), _safe_num(c.get("profit"), 1)
        eb0, eb1 = _safe_num(c.get("ebitda"), 0), _safe_num(c.get("ebitda"), 1)
        debt0, debt1 = _safe_num(c.get("debt"), 0), _safe_num(c.get("debt"), 1)
        eq0, eq1 = _safe_num(c.get("equity"), 0), _safe_num(c.get("equity"), 1)
        cash0 = _safe_num(c.get("cash"), 0)
        ins = c.get("insiders")

        q_rev0, q_rev4 = _safe_num(c.get("q_revenue"), 0), _safe_num(c.get("q_revenue"), 4)
        q_pat0 = _safe_num(c.get("q_profit"), 0)

        checks = []
        flags = []

        # 1. Revenue growth YoY
        rev_g = ((rev0 / rev1 - 1.0) * 100.0) if (rev0 is not None and rev1 is not None and rev1 > 0) else None
        checks.append(("rev_yoy", "Revenue growing YoY", None if rev_g is None else rev_g > 0,
                       f"{rev_g:+.1f}%" if rev_g is not None else "n/a"))
        if rev_g is not None and rev_g < -5.0:
            flags.append(f"Shrinking revenue ({rev_g:.1f}% YoY)")

        # 2. Profit positive & growing YoY
        pat_g = ((pat0 / pat1 - 1.0) * 100.0) if (pat0 is not None and pat1 is not None and pat1 > 0) else None
        pat_ok = None if pat0 is None else (pat0 > 0 and (pat_g is None or pat_g > 0))
        checks.append(("pat_yoy", "Profit positive & growing YoY", pat_ok,
                       f"{pat_g:+.1f}%" if pat_g is not None else ("loss" if pat0 is not None and pat0 <= 0 else "n/a")))
        if pat0 is not None and pat0 < 0:
            flags.append("Annual net loss")

        # 3. Net margin stable or expanding (>= -0.5 pp)
        nm0 = (pat0 / rev0 * 100.0) if (pat0 is not None and rev0 and rev0 > 0) else None
        nm1 = (pat1 / rev1 * 100.0) if (pat1 is not None and rev1 and rev1 > 0) else None
        nm_chg = (nm0 - nm1) if (nm0 is not None and nm1 is not None) else None
        checks.append(("net_margin", "Net margin steady/expanding", None if nm_chg is None else nm_chg >= -0.5,
                       f"{nm0:.1f}% ({nm_chg:+.1f}pp)" if nm_chg is not None else (f"{nm0:.1f}%" if nm0 is not None else "n/a")))
        if nm_chg is not None and nm_chg < -3.0:
            flags.append(f"Net margin squeeze ({nm_chg:.1f} pp)")

        # 4. EBITDA margin stable or expanding (>= -0.5 pp)
        em0 = (eb0 / rev0 * 100.0) if (eb0 is not None and rev0 and rev0 > 0) else None
        em1 = (eb1 / rev1 * 100.0) if (eb1 is not None and rev1 and rev1 > 0) else None
        em_chg = (em0 - em1) if (em0 is not None and em1 is not None) else None
        checks.append(("ebitda_margin", "EBITDA margin steady/expanding", None if em_chg is None else em_chg >= -0.5,
                       f"{em0:.1f}% ({em_chg:+.1f}pp)" if em_chg is not None else (f"{em0:.1f}%" if em0 is not None else "n/a")))

        # 5. Leverage low or declining (D/E <= 0.5 or falling YoY)
        de0 = (debt0 / eq0) if (debt0 is not None and eq0 and eq0 > 0) else None
        de1 = (debt1 / eq1) if (debt1 is not None and eq1 and eq1 > 0) else None
        lev_ok = None if de0 is None else (de0 <= 0.5 or (de1 is not None and de0 < de1))
        checks.append(("leverage", "D/E <= 0.5 or falling YoY", lev_ok,
                       f"{de0:.2f}x" + (f" (prev {de1:.2f}x)" if de1 is not None else "") if de0 is not None else "n/a"))
        # Skip D/E warning for banks/NBFCs where debt is inventory
        ind_low = str(c.get("industry", "")).lower()
        is_fin = any(w in ind_low for w in ("bank", "credit", "finance", "insurance", "asset management"))
        if not is_fin and de0 is not None and de0 > 1.5:
            flags.append(f"High Debt/Equity ({de0:.2f}x)")
        if not is_fin and debt0 is not None and debt1 is not None and debt1 > 0 and (debt0 / debt1 - 1.0) > 0.30 and (de0 or 0) > 0.3:
            flags.append(f"Debt jumped +{(debt0/debt1 - 1)*100:.0f}% YoY")

        # 6. Cash cushion (cash >= 10% of debt, or debt == 0)
        cash_ok = None
        cash_val = "n/a"
        if cash0 is not None and debt0 is not None:
            if debt0 <= 0:
                cash_ok = True
                cash_val = "Debt-free"
            else:
                ratio = cash0 / debt0
                cash_ok = ratio >= 0.10
                cash_val = f"{ratio*100:.0f}% of debt"
        checks.append(("cash_cushion", "Cash >= 10% of debt", cash_ok, cash_val))

        # 7. Latest quarter profit positive & YoY revenue up
        q_rev_g = ((q_rev0 / q_rev4 - 1.0) * 100.0) if (q_rev0 is not None and q_rev4 is not None and q_rev4 > 0) else None
        q_ok = None if q_pat0 is None else (q_pat0 > 0 and (q_rev_g is None or q_rev_g > 0))
        q_txt = f"Q rev {q_rev_g:+.1f}%" if q_rev_g is not None else ("Q profit > 0" if q_pat0 and q_pat0 > 0 else ("Q loss" if q_pat0 is not None and q_pat0 <= 0 else "n/a"))
        checks.append(("latest_q", "Latest quarter profitable & growing", q_ok, q_txt))

        if isinstance(ins, (int, float)) and ins < 0.10:
            flags.append(f"Low insider/promoter stake ({ins*100:.1f}%)")

        avail = sum(1 for _, _, ok, _ in checks if ok is not None)
        passed = sum(1 for _, _, ok, _ in checks if ok is True)
        years = c.get("annual_years") or []
        rows.append({
            "sym": sym,
            "name": c.get("name") or sym,
            "sector": c.get("sector") or "Other",
            "industry": c.get("industry") or "Other",
            "is_fin": is_fin,
            "score": passed,
            "out_of": avail,
            "latest_fy": years[0] if years else None,
            "rev_cr": round(rev0, 1) if rev0 is not None else None,
            "pat_cr": round(pat0, 1) if pat0 is not None else None,
            "ebitda_margin_pct": round(em0, 1) if em0 is not None else None,
            "net_margin_pct": round(nm0, 1) if nm0 is not None else None,
            "de": round(de0, 2) if de0 is not None else None,
            "insiders_pct": round(ins * 100.0, 1) if isinstance(ins, (int, float)) else None,
            "flags": flags,
            "checks": [{"id": cid, "label": lbl, "pass": ok, "val": val} for cid, lbl, ok, val in checks],
        })

    rows.sort(key=lambda r: (-r["score"] / max(1, r["out_of"]), -r["score"], len(r["flags"]), r["sym"]))
    payload = {
        "updated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source_updated": cf.get("updated"),
        "count": len(rows),
        "max_checks": 7,
        "missing_from_source": [
            "Operating Cash Flow (CFO vs PAT quality check)",
            "Trade Receivables & Inventory days",
            "Diluted share count YoY",
        ],
        "caveat": (
            "Transparent 0-7 checklist built from Yahoo Finance annual/quarterly statements in "
            "docs/company_financials.json. It is NOT a full 9-point Piotroski F-Score because CFO "
            "and working-capital lines are absent. Banks/NBFCs skip non-financial D/E red flags; "
            "note that Ind AS 116 lease liabilities inflate D/E for airlines and retail. "
            "Educational screening aid only — never a buy/sell rating."
        ),
        "rows": rows,
    }
    out_path.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    return payload


def build_theme_trees(docs: Path, health: dict, out_path: Path) -> dict:
    sc = _load_json(docs / "screener.json")
    sc_by = {r["symbol"]: r for r in sc.get("rows") or [] if r.get("symbol")}
    sh_raw = _load_json(docs / "shareholding.json") if (docs / "shareholding.json").exists() else {}
    sh_by = {r["symbol"]: r for r in sh_raw.get("rows") or [] if r.get("symbol")}
    h_by = {r["sym"]: r for r in health.get("rows") or []}

    out_themes = []
    for th in THEMES:
        nodes = []
        for n in th["nodes"]:
            sym = n["sym"].replace(" ", "")
            sr = sc_by.get(sym) or {}
            hr = h_by.get(sym) or {}
            sh = sh_by.get(sym) or {}
            if not sr and not hr:
                continue
            f52 = sr.get("from_52w_high")
            if isinstance(f52, (int, float)) and abs(f52) > 100:
                f52 = None  # guard corrupted penny/split outlier
            nodes.append({
                "sym": sym,
                "name": hr.get("name") or sr.get("name") or sym,
                "stage": n["stage"],
                "role": n["role"],
                "close": round(float(sr["close"]), 2) if isinstance(sr.get("close"), (int, float)) else None,
                "chg_20d": sr.get("chg_20d"),
                "from_52w_high": round(float(f52), 2) if isinstance(f52, (int, float)) else None,
                "rsi": sr.get("rsi"),
                "trend": sr.get("trend"),
                "rev_cr": hr.get("rev_cr"),
                "ebitda_margin_pct": hr.get("ebitda_margin_pct"),
                "de": hr.get("de"),
                "health_score": f"{hr['score']}/{hr['out_of']}" if hr else None,
                "promoter_pct": sh.get("promoter_pct"),
            })
        chg_vals = [x["chg_20d"] for x in nodes if isinstance(x["chg_20d"], (int, float))]
        out_themes.append({
            "id": th["id"],
            "title": th["title"],
            "thesis": th["thesis"],
            "count": len(nodes),
            "avg_chg_20d": round(sum(chg_vals) / len(chg_vals), 2) if chg_vals else None,
            "nodes": nodes,
        })

    payload = {
        "updated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "screener_updated": sc.get("updated"),
        "count": len(out_themes),
        "caveat": (
            "Illustrative supply-chain groupings built strictly from symbols present in repo files "
            "(screener.json, company_financials.json, shareholding.json). Not a recommendation or "
            "exhaustive industry list. Fundamentals reflect latest FY available in yfinance."
        ),
        "themes": out_themes,
    }
    out_path.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    return payload


def build_chart_quiz(docs: Path, out_path: Path) -> dict:
    hist = _load_json(docs / "history.json")
    rows = [r for r in hist.get("rows") or [] if r.get("c") is not None]
    n = len(rows)
    if n < 200:
        raise RuntimeError("history.json too short for chart quiz")

    # Compute overall base rates for +20d and +60d across history.json
    f20_all = [(rows[i + 20]["c"] / rows[i]["c"] - 1.0) * 100.0 for i in range(n - 20)]
    f60_all = [(rows[i + 60]["c"] / rows[i]["c"] - 1.0) * 100.0 for i in range(n - 60)]
    base = {
        "n_20d": len(f20_all),
        "mean_20d": round(sum(f20_all) / len(f20_all), 2),
        "up_20d_pct": round(100.0 * sum(1 for x in f20_all if x > 0) / len(f20_all), 1),
        "n_60d": len(f60_all),
        "mean_60d": round(sum(f60_all) / len(f60_all), 2),
        "up_60d_pct": round(100.0 * sum(1 for x in f60_all if x > 0) / len(f60_all), 1),
    }

    # Score candidate decision points for diverse, memorable episodes (spaced >= 110 sessions apart)
    candidates = []
    for i in range(60, n - 65):
        c0 = rows[i]["c"]
        c_prev5 = rows[i - 5]["c"]
        c_prev20 = rows[i - 20]["c"]
        c_prev60 = rows[i - 60]["c"]
        v0 = rows[i].get("vix")
        v5 = rows[i - 5].get("vix")
        r5 = (c0 / c_prev5 - 1.0) * 100.0
        r20 = (c0 / c_prev20 - 1.0) * 100.0
        r60 = (c0 / c_prev60 - 1.0) * 100.0
        vix_5d = ((v0 / v5 - 1.0) * 100.0) if (v0 and v5 and v5 > 0) else 0.0
        f20 = (rows[i + 20]["c"] / c0 - 1.0) * 100.0
        f60 = (rows[i + 60]["c"] / c0 - 1.0) * 100.0

        tag = None
        bias = None
        priority = 0.0
        if vix_5d >= 35 and r5 <= -3.5:
            tag = "VIX spike + sharp selloff"
            bias = "Panic / recency bias: after a sudden fear spike, headlines feel terminal, yet future outcomes depend on whether stress resolves or compounds."
            priority = vix_5d + abs(r5) * 3
        elif r60 <= -12.0 and r20 <= -5.0:
            tag = "Deep 3-month drawdown"
            bias = "Anchoring to the recent peak: falling charts make further losses feel certain, while V-bounces and bear rallies both look identical beforehand."
            priority = abs(r60) * 2.5
        elif r60 >= 10.0 and r20 >= 4.0 and (v0 or 99) < 17:
            tag = "Strong calm uptrend"
            bias = "Extrapolation / FOMO bias: smooth rising curves feel safest right when expectations are already stretched."
            priority = r60 * 2.2
        elif abs(r20) <= 1.5 and abs(r60) <= 3.0 and (v0 or 20) < 14:
            tag = "Quiet sideways range"
            bias = "Action bias: boredom pushes traders to force breakouts inside low-volatility chop before direction is established."
            priority = 25.0 - abs(r60) * 3
        elif r5 >= 4.5 and r20 >= 0.0 and r60 < -2.0:
            tag = "Sharp bounce inside weak trend"
            bias = "Premature bottom-calling: steep 5-day bounces inside down-trends happen in both real recoveries and bear-market traps."
            priority = 30.0 + r5 * 2
        if tag:
            candidates.append((priority, i, tag, bias, round(r20, 2), round(r60, 2), round(vix_5d, 1), round(f20, 2), round(f60, 2)))

    candidates.sort(key=lambda x: -x[0])
    chosen = []
    used_idx: list[int] = []
    used_tags: dict[str, int] = {}
    for item in candidates:
        _, idx, tag, bias, r20, r60, vix5d, f20, f60 = item
        if any(abs(idx - u) < 110 for u in used_idx):
            continue
        if used_tags.get(tag, 0) >= 2:
            continue
        used_idx.append(idx)
        used_tags[tag] = used_tags.get(tag, 0) + 1
        pre_c = [round(rows[k]["c"] / rows[idx]["c"] * 100.0, 2) for k in range(idx - 60, idx + 1)]
        post_c = [round(rows[k]["c"] / rows[idx]["c"] * 100.0, 2) for k in range(idx, idx + 61)]
        pre_vix = [round(rows[k]["vix"], 1) if rows[k].get("vix") is not None else None for k in range(idx - 60, idx + 1)]
        direction = "up" if f20 >= 2.0 else ("down" if f20 <= -2.0 else "flat")
        chosen.append({
            "id": f"ep{len(chosen)+1:02d}",
            "setup_tag": tag,
            "decision_date": rows[idx]["d"],
            "nifty_at_decision": rows[idx]["c"],
            "vix_at_decision": rows[idx].get("vix"),
            "vix_5d_chg_pct": vix5d,
            "prev_20d_pct": r20,
            "prev_60d_pct": r60,
            "pre_norm": pre_c,
            "post_norm": post_c,
            "pre_vix": pre_vix,
            "actual_20d_pct": f20,
            "actual_60d_pct": f60,
            "outcome_20d": direction,
            "bias_lesson": bias,
        })
        if len(chosen) >= 10:
            break

    # Deterministic varied order (mix setup types instead of grouping)
    payload = {
        "updated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": f"docs/history.json (Nifty 50 & India VIX, {hist.get('first')} to {hist.get('last')})",
        "episodes_count": len(chosen),
        "baseline": base,
        "episodes": chosen,
        "caveat": (
            "Each chart is normalized to 100 on the decision day with dates hidden until you answer. "
            "Thresholds: Up >= +2% in 20 sessions, Down <= -2%, Stay out/Flat in between. "
            "This teaches how misleading short price shapes can be — not how to predict them."
        ),
    }
    out_path.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    return payload


def self_test() -> int:
    assert abs(_pct_rank_expanding([1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12], 11) - 100.0) < 1e-6
    assert _pct_rank_expanding([1, 2, 3], 2, min_history=12) is None
    assert _safe_num([10.5, None]) == 10.5
    assert _safe_num([float("nan")]) is None
    assert _monthly_last([["2025-01-02", 10], ["2025-01-30", 12], ["2025-02-01", 15]]) == {"2025-01": 12.0, "2025-02": 15.0}
    print("build_paid_free_pack self-test PASS")
    return 0


def main() -> int:
    args = sys.argv[1:]
    if "--self-test" in args:
        return self_test()
    docs = Path(args[args.index("--docs") + 1]) if "--docs" in args else Path("docs")
    out_dir = Path(args[args.index("--out-dir") + 1]) if "--out-dir" in args else docs
    out_dir.mkdir(parents=True, exist_ok=True)

    fci = build_india_fci(docs, out_dir / "india_fci.json")
    print(f"india_fci.json: FCI={fci['fci']} ({fci['zone']}), months={len(fci['series'])}")
    health = build_health_scores(docs, out_dir / "health_scores.json")
    print(f"health_scores.json: {health['count']} companies")
    themes = build_theme_trees(docs, health, out_dir / "theme_trees.json")
    print(f"theme_trees.json: {themes['count']} themes, {[t['count'] for t in themes['themes']]}")
    quiz = build_chart_quiz(docs, out_dir / "chart_quiz.json")
    print(f"chart_quiz.json: {quiz['episodes_count']} episodes, base +20d={quiz['baseline']['mean_20d']}% ({quiz['baseline']['up_20d_pct']}% up)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
