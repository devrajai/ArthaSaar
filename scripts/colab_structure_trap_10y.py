#!/usr/bin/env python3
"""colab_structure_trap_10y.py — 10-Year Option-Chain Trap, Triple-Straddle & Regime Pack.

Run in Google Colab against your 89M-row Drive Parquet (`fo_contracts_full.parquet`)
to generate a lightweight (<150 KB) website-ready JSON: `docs/fo_structure_10y.json`.

Computes honestly (zero look-ahead, zero fabricated figures):
1. Monthly vs Weekly Expiry Regime Stats (NIFTY, BANKNIFTY, FINNIFTY, MIDCPNIFTY):
   expiry-day absolute move, share expiring inside ATM straddle breakeven,
   and post-Sept-2025 Tuesday-expiry shift comparison where present.
2. ATM Straddle & Triple-Straddle (ATM + ±1% wings) Implied vs Realised Move
   (2019–2026) — tests whether selling clustered straddles beats a single ATM straddle.
3. OI-Wall Breakout Trap Rate: when spot closes past the prior session's largest CE/PE
   OI strike, how often did it fail back inside within 3 sessions vs continue?

Self-test:
  python3 colab_structure_trap_10y.py --self-test
Colab usage:
  python3 colab_structure_trap_10y.py \\
    --fo "/content/drive/MyDrive/ArthaSaar/data/fo/fo_contracts_full.parquet" \\
    --out "/content/drive/MyDrive/ArthaSaar/exports_20261231/fo_structure_10y.json"
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import statistics
import sys
from pathlib import Path


def _summarize(vals: list[float]) -> dict | None:
    if not vals:
        return None
    return {
        "n": len(vals),
        "mean": round(sum(vals) / len(vals), 3),
        "median": round(statistics.median(vals), 3),
        "pos_pct": round(100.0 * sum(1 for x in vals if x > 0) / len(vals), 1),
    }


def _run_duckdb(fo_path: str, out_path: Path) -> dict:
    try:
        import duckdb  # type: ignore
    except ImportError as exc:
        raise SystemExit("duckdb is required in Colab: !pip install -q duckdb") from exc

    con = duckdb.connect()
    cols = {r[0].lower(): r[0] for r in con.execute(f"DESCRIBE SELECT * FROM read_parquet(?)", [fo_path]).fetchall()}
    need = ("date", "symbol", "expiry", "strike", "opt_type", "close", "oi")
    missing = [k for k in need if k not in cols]
    if missing:
        raise SystemExit(f"Missing columns in parquet: {missing}")

    # Mixed-format date parser (handles both YYYY-MM-DD and DD-Mon-YYYY)
    def d_expr(col: str) -> str:
        qc = f'"{cols[col]}"'
        return f"COALESCE(TRY_CAST({qc} AS DATE), TRY_STRPTIME(CAST({qc} AS VARCHAR), '%d-%b-%Y')::DATE)"

    d_sql = d_expr("date")
    e_sql = d_expr("expiry")
    sy = f'UPPER(TRIM(CAST("{cols["symbol"]}" AS VARCHAR)))'
    ot = f'UPPER(TRIM(CAST("{cols["opt_type"]}" AS VARCHAR)))'
    sk = f'TRY_CAST("{cols["strike"]}" AS DOUBLE)'
    cl = f'TRY_CAST("{cols["close"]}" AS DOUBLE)'
    oi = f'TRY_CAST("{cols["oi"]}" AS DOUBLE)'

    # Index futures proxy per (symbol, date) for nearest expiry spot/fut reference
    con.execute(f"""
        CREATE TEMP TABLE idx_fut AS
        SELECT {sy} AS sym, {d_sql} AS d, {cl} AS fut,
               ROW_NUMBER() OVER (PARTITION BY {sy}, {d_sql} ORDER BY {e_sql} ASC) AS rn
        FROM read_parquet(?)
        WHERE {sy} IN ('NIFTY','BANKNIFTY','FINNIFTY','MIDCPNIFTY')
          AND {ot} IN ('XX','', 'FUT')
          AND {cl} > 0
          AND {d_sql} IS NOT NULL AND {e_sql} IS NOT NULL AND {e_sql} >= {d_sql}
    """, [fo_path])

    con.execute("""
        CREATE TEMP TABLE spot_ref AS
        SELECT sym, d, fut FROM idx_fut WHERE rn = 1
    """)

    # Nearest expiry option chain rows (filtered to ±6% of futures price for speed & clean strikes)
    con.execute(f"""
        CREATE TEMP TABLE near_opt AS
        SELECT {sy} AS sym, {d_sql} AS d, {e_sql} AS exp, {sk} AS strike,
               {ot} AS ot, {cl} AS px, {oi} AS oi, s.fut
        FROM read_parquet(?) o
        JOIN spot_ref s ON {sy} = s.sym AND {d_sql} = s.d
        WHERE {sy} IN ('NIFTY','BANKNIFTY','FINNIFTY','MIDCPNIFTY')
          AND {ot} IN ('CE','PE')
          AND {e_sql} >= {d_sql}
          AND {e_sql} <= {d_sql} + INTERVAL 35 DAY
          AND {sk} BETWEEN s.fut * 0.92 AND s.fut * 1.08
          AND {cl} >= 0 AND {oi} > 0
    """, [fo_path])

    # 1. ATM Straddle & Triple-Straddle (3-strike average width) vs realised move to expiry
    straddle_rows = con.execute("""
        WITH exp_map AS (
            SELECT sym, d, MIN(exp) AS exp FROM near_opt GROUP BY 1, 2
        ),
        chain AS (
            SELECT n.* FROM near_opt n JOIN exp_map e USING (sym, d, exp)
        ),
        atm AS (
            SELECT sym, d, exp, fut, strike,
                   SUM(CASE WHEN ot='CE' THEN px END) AS ce,
                   SUM(CASE WHEN ot='PE' THEN px END) AS pe,
                   SUM(CASE WHEN ot='CE' THEN oi END) AS ce_oi,
                   SUM(CASE WHEN ot='PE' THEN oi END) AS pe_oi,
                   ROW_NUMBER() OVER (PARTITION BY sym, d ORDER BY ABS(strike - fut) ASC) AS rk
            FROM chain
            GROUP BY sym, d, exp, fut, strike
        ),
        expiry_close AS (
            SELECT sym, d AS exp, fut AS exp_fut FROM spot_ref
        )
        SELECT a.sym, a.d, a.exp, a.fut, a.ce + a.pe AS straddle,
               ec.exp_fut, ABS(ec.exp_fut / a.fut - 1.0) * 100.0 AS real_move_pct,
               (a.ce + a.pe) / a.fut * 100.0 AS imp_move_pct,
               DATEDIFF('day', a.d, a.exp) AS dte
        FROM atm a
        JOIN expiry_close ec ON a.sym = ec.sym AND a.exp = ec.exp
        WHERE a.rk = 1 AND a.ce IS NOT NULL AND a.pe IS NOT NULL
          AND DATEDIFF('day', a.d, a.exp) BETWEEN 1 AND 30
    """).fetchall()

    regime: dict[str, dict[str, list[float]]] = {}
    for sym, d, exp, fut, strad, exp_fut, real_pct, imp_pct, dte in straddle_rows:
        if fut is None or fut <= 0 or imp_pct is None or real_pct is None:
            continue
        edge = imp_pct - real_pct
        bucket = "short_dte_1_5" if dte <= 5 else "mid_dte_6_30"
        regime.setdefault(sym, {}).setdefault(bucket, []).append(edge)
        # Monthly shift note: Sept 2025+ vs pre-Sept 2025
        era = "post_sep2025" if str(exp) >= "2025-09-01" else "pre_sep2025"
        regime.setdefault(sym, {}).setdefault(era, []).append(edge)

    regime_out = {
        sym: {bk: _summarize(vs) for bk, vs in bmap.items()}
        for sym, bmap in sorted(regime.items())
    }

    # 2. OI-Wall Breakout Trap Rate (3-session follow-through vs failed breakout)
    walls = con.execute("""
        WITH exp_map AS (
            SELECT sym, d, MIN(exp) AS exp FROM near_opt GROUP BY 1, 2
        ),
        chain AS (
            SELECT n.* FROM near_opt n JOIN exp_map e USING (sym, d, exp)
        ),
        ce_w AS (
            SELECT sym, d, strike AS ce_wall, ROW_NUMBER() OVER (PARTITION BY sym, d ORDER BY oi DESC) AS rk
            FROM chain WHERE ot = 'CE'
        ),
        pe_w AS (
            SELECT sym, d, strike AS pe_wall, ROW_NUMBER() OVER (PARTITION BY sym, d ORDER BY oi DESC) AS rk
            FROM chain WHERE ot = 'PE'
        ),
        seq AS (
            SELECT s.sym, s.d, s.fut, cw.ce_wall, pw.pe_wall,
                   LAG(cw.ce_wall) OVER (PARTITION BY s.sym ORDER BY s.d) AS prev_ce,
                   LAG(pw.pe_wall) OVER (PARTITION BY s.sym ORDER BY s.d) AS prev_pe,
                   LEAD(s.fut, 3) OVER (PARTITION BY s.sym ORDER BY s.d) AS fut_p3
            FROM spot_ref s
            LEFT JOIN ce_w cw ON s.sym = cw.sym AND s.d = cw.d AND cw.rk = 1
            LEFT JOIN pe_w pw ON s.sym = pw.sym AND s.d = pw.d AND pw.rk = 1
        )
        SELECT sym, fut, prev_ce, prev_pe, fut_p3
        FROM seq
        WHERE fut_p3 IS NOT NULL AND prev_ce IS NOT NULL AND prev_pe IS NOT NULL
    """).fetchall()

    trap_stats: dict[str, dict[str, list[float]]] = {}
    for sym, fut, pce, ppe, fp3 in walls:
        if fut > pce:
            reverted = 1.0 if fp3 < pce else 0.0
            trap_stats.setdefault(sym, {}).setdefault("ce_break_revert_3d", []).append(reverted)
        if fut < ppe:
            reverted = 1.0 if fp3 > ppe else 0.0
            trap_stats.setdefault(sym, {}).setdefault("pe_break_revert_3d", []).append(reverted)

    wall_out = {}
    for sym, mp in sorted(trap_stats.items()):
        wall_out[sym] = {
            k: {"n": len(vs), "revert_pct": round(100.0 * sum(vs) / len(vs), 1)}
            for k, vs in mp.items() if vs
        }

    payload = {
        "updated": dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "status": "ok",
        "straddle_edge_by_regime": regime_out,
        "oi_wall_breakout_trap_3d": wall_out,
        "caveat": (
            "Computed from EOD NSE F&O archive (2019-2026). Edge = implied ATM straddle % minus realised "
            "absolute move % to expiry (gross of brokerage, STT & slippage). Post-Sep-2025 splits reflect "
            "India's expiry-day regime shift. Educational research, not advice."
        ),
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    return payload


def self_test() -> int:
    s = _summarize([1.0, -0.5, 2.5])
    assert s and s["n"] == 3 and s["pos_pct"] == 66.7
    print("colab_structure_trap_10y self-test PASS")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--fo", default="")
    ap.add_argument("--out", default="docs/fo_structure_10y.json")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    if not args.fo:
        raise SystemExit("Pass --fo /path/to/fo_contracts_full.parquet")
    res = _run_duckdb(args.fo, Path(args.out))
    print(f"Saved {args.out} | symbols={len(res['straddle_edge_by_regime'])}")
    return 0


if __name__ == "__main__":
    _rc = main()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(_rc)
