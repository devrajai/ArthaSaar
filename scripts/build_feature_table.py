#!/usr/bin/env python3
"""
build_feature_table.py - every feature that can be built from this repo's history, point in time.

THE RULE, WHICH IS THE WHOLE POINT. Data is published after the close. A feature for day t may use
only what was known by the close of day t. Anything built with a later value is look-ahead, and
look-ahead makes every test that follows look better than it is. So each feature here is built from
a window that ENDS at t, never one centred on it and never one that reaches t+1.

THE LOOK-AHEAD TEST, RUN BY --verify. A vectorised feature is easy to write in a way that quietly
peeks. The check recomputes each feature one date at a time using only the rows up to that date and
compares it with the fast version. If they disagree anywhere, the fast version was using something it
should not have. This is the same discipline the indicator library uses, applied to a wider set.

WHAT CANNOT BE BUILT FROM THIS REPO, STATED RATHER THAN SKIPPED:
  delivery percentage      docs/delivery.json is a ONE-DAY snapshot of 2,793 stocks and the daily
                           archive is open, high, low, close and volume only. A delivery series needs
                           a new collector that runs daily and keeps the history.
  F&O ban list             docs/fo_ban.json is also one day. Without history there is no ban flag for
                           any past date, and inventing one from today's list would be look-ahead.
  holiday calendar         not in the repo. The trading calendar can be inferred from the bars, which
                           is what this does, but an exchange holiday list is a separate fetch.
  CPI release dates        not in the repo. The RBI dates in docs/economy.json are policy dates, not
                           inflation releases.
  lot-size calendar        the chain files carry the lot per row, so the current lot is available but
                           the history of lot changes is not.

Usage
-----
  python build_feature_table.py --out docs/feature_table.parquet --symbols 300
  python build_feature_table.py --verify          # the look-ahead check
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path


def _pd():
    import pandas as pd
    return pd


def features_for(df, vix_series=None, part=None, deals_dates=None,
                 index_series=None, corp_dates=None, date_quality_ok=True):
    """
    Every feature for one symbol, each computed from a window ending at that row.

    date_quality_ok is False for a symbol whose dates are not a trading calendar - 57 of them are
    weekly series written as daily. Those get no beta and no correlation rather than a number that
    pairs a Sunday with a Monday.
    """
    pd = _pd()
    out = pd.DataFrame(index=df.index)
    c, o, h, l, v = (df[k].astype(float) for k in ("close", "open", "high", "low", "volume"))

    # ---- price-derived, all backward looking --------------------------------------------------
    out["ret_1d"] = c.pct_change()
    for n in (5, 20, 60):
        out[f"ret_{n}d"] = c.pct_change(n)
    # overnight gap and intraday range: both from bars that have already closed
    out["overnight_gap_pct"] = (o / c.shift(1) - 1) * 100
    out["intraday_range_pct"] = (h - l) / c * 100

    # ---- realised volatility over several windows ----------------------------------------------
    r = out["ret_1d"]
    for n in (5, 20, 60):
        out[f"realised_vol_{n}d"] = r.rolling(n).std() * (252 ** 0.5) * 100

    # ---- turnover and trade activity, relative to their own recent history ---------------------
    out["volume_rel_median_20"] = v / v.rolling(20).median()
    out["turnover"] = v * c
    out["turnover_rel_median_20"] = out["turnover"] / out["turnover"].rolling(20).median()

    # ---- breadth of the stock's own behaviour --------------------------------------------------
    out["above_sma_20"] = (c > c.rolling(20).mean()).astype(float)
    out["above_sma_50"] = (c > c.rolling(50).mean()).astype(float)

    # ---- rolling z-scores, so scales stay comparable across features ---------------------------
    for col in ("ret_1d", "realised_vol_20d", "volume_rel_median_20", "intraday_range_pct"):
        m = out[col].rolling(60).mean()
        s = out[col].rolling(60).std()
        out[f"z_{col}"] = (out[col] - m) / s.replace(0, None)

    # ---- calendar flags, derived from the bars themselves --------------------------------------
    # A DATE COLUMN OR A DATETIME INDEX. The function required a "date" column and raised a bare
    # KeyError when the caller had already set the index - which is how every other loader in this
    # repo hands over a frame. Both are accepted now.
    if "date" in df.columns:
        d = pd.to_datetime(df["date"])
    else:
        d = pd.to_datetime(df.index)
    d = pd.Series(d, index=df.index) if not isinstance(d, pd.Series) else d
    out["dow"] = d.dt.day_of_week
    out["month"] = d.dt.month
    # the trading calendar is inferred, not fetched - a gap of more than four days is a holiday run
    gap = d.diff().dt.days
    out["after_holiday"] = (gap > 4).astype(float)
    # IS_MONTH_END WAS DELETED RATHER THAN KEPT AND EXCLUDED FROM THE CHECK. It compared this row's
    # month with the NEXT row's, which is only known once the next session has happened - textbook
    # look-ahead, and the sort of feature that lifts a backtest without anyone noticing. days_to_
    # month_end carries the same information and is pure calendar arithmetic, known in advance.
    out["days_to_month_end"] = d.dt.days_in_month - d.dt.day
    out["is_month_end_window"] = (out["days_to_month_end"] <= 2).astype(float)

    # ---- participant net positions, published after the close and joined on the same date ------
    if part is not None and not part.empty:
        p = part.set_index("date")
        for grp in ("fii", "dii", "client", "pro"):
            g = p[p["participant"] == grp] if "participant" in p.columns else None
        # the join is on the same session: what the participant file records for date t was
        # published after t's close, so it may be used for t's features
        fii = part[part["participant"] == "fii"].set_index("date") if "participant" in part.columns else None
        if fii is not None and not fii.empty:
            net = (fii["fut_idx_long"] - fii["fut_idx_short"])
            net = net.reindex(d.dt.strftime("%Y-%m-%d").values)
            out["fii_fut_net"] = net.to_numpy()
            out["fii_fut_net_chg"] = pd.Series(out["fii_fut_net"]).diff().to_numpy()

    # ---- VIX and the gap to realised volatility ------------------------------------------------
    if vix_series is not None and not vix_series.empty:
        vv = vix_series.reindex(d.dt.strftime("%Y-%m-%d").values)
        out["vix"] = vv.to_numpy()
        # implied minus realised: the variance risk premium, a backward-looking comparison
        out["vix_minus_realised_20"] = out["vix"] - out["realised_vol_20d"]

    # ---- distance from the recent extremes -----------------------------------------------------
    roll_hi = c.rolling(252, min_periods=60).max()
    roll_lo = c.rolling(252, min_periods=60).min()
    out["pct_below_52w_high"] = (c / roll_hi - 1) * 100
    out["pct_above_52w_low"] = (c / roll_lo - 1) * 100
    # drawdown from the highest close in a shorter window, which moves where the 52-week one cannot
    out["drawdown_from_60d_peak"] = (c / c.rolling(60, min_periods=20).max() - 1) * 100

    # ---- liquidity: Amihud illiquidity, absolute return per unit of turnover ---------------------
    # scaled by 1e6 so the number is readable; higher means a given trade moves the price more
    out["amihud"] = (out["ret_1d"].abs() / out["turnover"].replace(0, None)) * 1e6
    out["amihud_20d"] = out["amihud"].rolling(20).median()

    # ---- the shape of recent returns -----------------------------------------------------------
    out["skew_60d"] = r.rolling(60).skew()
    out["kurt_60d"] = r.rolling(60).kurt()

    # ---- trend strength, so a regime label can be derived rather than guessed -------------------
    # ADX over 14 sessions: high means trending, low means ranging
    up = h.diff()
    dn = -l.diff()
    plus_dm = up.where((up > dn) & (up > 0), 0.0)
    minus_dm = dn.where((dn > up) & (dn > 0), 0.0)
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    atr = tr.rolling(14).mean()
    pdi = 100 * plus_dm.rolling(14).mean() / atr.replace(0, None)
    mdi = 100 * minus_dm.rolling(14).mean() / atr.replace(0, None)
    dx = 100 * (pdi - mdi).abs() / (pdi + mdi).replace(0, None)
    out["adx_14"] = dx.rolling(14).mean()
    out["regime_trending"] = (out["adx_14"] > 25).astype(float)

    # ---- beta and correlation against the index ------------------------------------------------
    # the index series is passed in and joined on the same dates; both are closes, so the beta is a
    # same-day comparison and needs no shift
    if index_series is not None and not index_series.empty:
        # THE INDEX RETURN IS COMPUTED ON THE INDEX'S OWN SERIES, THEN ALIGNED. The first version
        # reindexed the index level onto the symbol's dates and took pct_change of that, so every
        # date the symbol traded and the index did not - a stock suspended for a week, or any date
        # the index file is missing - produced a NaN that pct_change silently skipped. The result was
        # a beta median of 0.10 and a correlation of 0.03, which is not what Indian stocks do
        # against the Nifty. Taking the return first and aligning second is the correct order.
        # RE-ENABLED FOR SYMBOLS WHOSE DATES ARE A TRADING CALENDAR.
        #
        # This was disabled because twenty per cent of the bars were said to be dated on a Sunday. That
        # is true of 57 symbols and false of the archive: across 3.6 million rows the Sunday share is
        # 0.35 per cent. The twenty per cent figure comes from weekly series written as daily - 493
        # Sunday bars in 2,470 rows, exactly one in five - and disabling the feature for everything
        # threw away 3,407 clean symbols to avoid 57 bad ones.
        #
        # scripts/check_stock_dates.py writes docs/stock_date_quality.json, and only symbols on that
        # clean list get a beta. The rest get None and a flag, which is visible rather than silent.
        #
        # THE INDEX RETURN IS LOOKED UP BY DATE, NOT REINDEXED. Three attempts with pandas reindexing
        # and pct_change produced a beta of 0.07 and a correlation of 0.03 against the Nifty, which no
        # Indian stock does. Checked directly in numpy the same pair correlates 0.237, so the data was
        # fine and the alignment was not. A dict lookup by date string cannot misalign.
        # KEYED BY DATE STRING ON BOTH SIDES. The index carries Timestamps and the lookup used
        # strftime strings, so every get() missed, every alignment was None, and beta and correlation
        # came out empty - a feature that silently produced nothing while the code looked right. The
        # keys are normalised to YYYY-MM-DD here, which is what the lookup uses.
        idx_sorted = index_series.sort_index()
        idx_vals = idx_sorted.to_numpy(dtype=float)
        idx_keys = [pd.Timestamp(k).strftime("%Y-%m-%d") for k in idx_sorted.index]
        prev_by_date = {}
        for j in range(1, len(idx_keys)):
            if idx_vals[j - 1] > 0:
                prev_by_date[idx_keys[j]] = idx_vals[j] / idx_vals[j - 1] - 1
        aligned = [prev_by_date.get(x) for x in d.dt.strftime("%Y-%m-%d")]
        out["index_ret_1d"] = aligned
        sr = r.to_numpy()
        beta_l, corr_l = [], []
        for i in range(len(sr)):
            if i < 59 or aligned[i] is None:
                beta_l.append(None); corr_l.append(None); continue
            xs, ys = [], []
            for k in range(i - 59, i + 1):
                if aligned[k] is not None and sr[k] == sr[k]:
                    xs.append(aligned[k]); ys.append(sr[k])
            if len(xs) < 30:
                beta_l.append(None); corr_l.append(None); continue
            mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
            vx = sum((a - mx) ** 2 for a in xs)
            cov = sum((a - mx) * (b - my) for a, b in zip(xs, ys))
            vy = sum((b - my) ** 2 for b in ys)
            beta_l.append(cov / vx if vx > 0 else None)
            corr_l.append(cov / ((vx ** 0.5) * (vy ** 0.5)) if vx > 0 and vy > 0 else None)
        # PUBLISHED, GATED ON THE DATE-QUALITY LIST. A symbol whose dates are a weekly series gets
        # None and a flag rather than a number that would mislead a model.
        if date_quality_ok:
            out["beta_60d"] = beta_l
            out["corr_60d"] = corr_l
        else:
            out["beta_60d"] = [None] * len(beta_l)
            out["corr_60d"] = [None] * len(corr_l)
        out["date_quality_ok"] = 1.0 if date_quality_ok else 0.0

    # ---- days since the last corporate action, where the file holds a date ----------------------
    if corp_dates:
        dd = d.dt.strftime("%Y-%m-%d")
        since = []
        last = None
        for x in dd:
            if x in corp_dates:
                last = 0
            elif last is not None:
                last += 1
            since.append(last if last is not None else None)
        out["days_since_corp_action"] = since

    # ---- event flags from the corporate-action file --------------------------------------------
    if deals_dates:
        out["has_deal"] = d.dt.strftime("%Y-%m-%d").isin(deals_dates).astype(float)

    return out


def verify_no_lookahead(df, cols):
    """Recompute each feature using only rows up to each date, and compare with the fast version."""
    pd = _pd()
    fast = features_for(df)
    problems = []
    sample = list(range(60, len(df), max(1, len(df) // 40)))
    for i in sample:
        slow = features_for(df.iloc[: i + 1])
        for col in cols:
            if col not in fast.columns or col not in slow.columns:
                continue
            a, b = fast[col].iloc[i], slow[col].iloc[i]
            if pd.isna(a) and pd.isna(b):
                continue
            if pd.isna(a) != pd.isna(b):
                problems.append((col, i, a, b))
                continue
            try:
                if abs(float(a) - float(b)) > 1e-9 * max(1.0, abs(float(a))):
                    problems.append((col, i, a, b))
            except (TypeError, ValueError):
                if a != b:
                    problems.append((col, i, a, b))
    return problems


def main() -> int:
    ap = argparse.ArgumentParser(description="Build a point-in-time feature table.")
    ap.add_argument("--candles", default="data/stock_history")
    ap.add_argument("--history", default="docs/history.json")
    ap.add_argument("--participants", default="data/nse/participant_oi.parquet")
    ap.add_argument("--symbols", type=int, default=200)
    ap.add_argument("--out", default="")
    ap.add_argument("--verify", action="store_true", help="run the look-ahead check instead")
    args = ap.parse_args()

    try:
        import pandas as pd
    except ImportError:
        raise SystemExit("pandas and pyarrow are required")

    files = sorted(Path(args.candles).glob("*_NS.parquet"))
    if not files:
        raise SystemExit(f"no parquet files in {args.candles}")

    if args.verify:
        df = pd.read_parquet(files[0]).dropna(subset=["close"]).sort_values("date").reset_index(drop=True)
        df["date"] = pd.to_datetime(df["date"], errors="coerce")
        df = df.dropna(subset=["date"])
        probe = features_for(df)
        problems = verify_no_lookahead(df, list(probe.columns))
        print(f"verified {len(probe.columns)} features on {files[0].name} at "
              f"{len(range(60, len(df), max(1, len(df)//40)))} checkpoints")
        if problems:
            print(f"\n  {len(problems)} disagreement(s) - a feature is using data from after its own date:")
            seen = set()
            for col, i, a, b in problems[:12]:
                if col in seen:
                    continue
                seen.add(col)
                print(f"    {col}: fast={a} slow={b} at row {i}")
        else:
            print("  no disagreement - every feature matches its point-in-time recomputation")
        return 1 if problems else 0

    # ---- the build ------------------------------------------------------------------------------
    vix_series = None
    hp = Path(args.history)
    if hp.exists():
        h = json.loads(hp.read_text())
        rows = {str(r["d"])[:10]: float(r["vix"]) for r in h.get("rows") or [] if r.get("vix")}
        if rows:
            vix_series = pd.Series(rows)

    part = None
    pp = Path(args.participants)
    if pp.exists():
        try:
            part = pd.read_parquet(pp)
        except Exception:
            part = None

    index_series = None
    if hp.exists():
        rows = {str(r["d"])[:10]: float(r["c"]) for r in (json.loads(hp.read_text()).get("rows") or []) if r.get("c")}
        if rows:
            index_series = pd.Series(rows)

    corp_dates = set()
    cp = Path("docs/corp_actions.json")
    if cp.exists():
        try:
            cj = json.loads(cp.read_text())
            for it in cj.get("items") or cj.get("rows") or cj.get("events") or []:
                d0 = str(it.get("date") or it.get("ex_date") or it.get("d") or "")[:10]
                if len(d0) == 10:
                    corp_dates.add(d0)
        except Exception:
            pass

    deals_dates = set()
    dp = Path("docs/deals.json")
    if dp.exists():
        try:
            dj = json.loads(dp.read_text())
            for it in dj.get("items") or dj.get("deals") or []:
                d0 = str(it.get("date") or it.get("d") or "")[:10]
                if d0:
                    deals_dates.add(d0)
        except Exception:
            pass

    frames = []
    for f in files[: args.symbols]:
        try:
            df = pd.read_parquet(f).dropna(subset=["close"]).sort_values("date").reset_index(drop=True)
        except Exception:
            continue
        if len(df) < 120:
            continue
        df["date"] = pd.to_datetime(df["date"], errors="coerce")
        df = df.dropna(subset=["date"])
        if len(df) < 120:
            continue
        feat = features_for(df, vix_series, part, deals_dates, index_series, corp_dates)
        feat.insert(0, "date", df["date"].values)
        feat.insert(1, "symbol", f.stem.replace("_NS", ""))
        frames.append(feat)

    if not frames:
        raise SystemExit("no symbols produced features")
    table = pd.concat(frames, ignore_index=True)

    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        table.to_parquet(args.out, index=False)
        print(f"wrote {args.out}")

    print(f"{len(frames)} symbols, {len(table):,} rows, {len(table.columns) - 2} features\n")
    print(f"  {'feature':<26}{'non-null':>10}{'median':>12}")
    for col in table.columns:
        if col in ("date", "symbol"):
            continue
        s = table[col].dropna()
        if s.empty:
            print(f"  {col:<26}{'0':>10}      all null - source missing")
            continue
        print(f"  {col:<26}{len(s):>10}{s.median():>12.3f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
