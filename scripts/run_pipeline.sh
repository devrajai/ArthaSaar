#!/usr/bin/env bash
# run_pipeline.sh - the whole hub in one sequence: collect -> analyse -> verify.
#
# This is the same order the GitHub workflow runs, so what you test locally is what
# runs in CI. Every step is independent: one failing does not abort the rest, and the
# script exits non-zero if anything failed, so the workflow can raise an alert.
#
# Optional steps run only when their credentials are present, so the pipeline works
# out of the box and grows as you add sources.
#
# Usage:
#   bash scripts/run_pipeline.sh              # everything configured
#   SKIP_YAHOO=1 bash scripts/run_pipeline.sh # skip a slow step
set -uo pipefail

cd "$(dirname "$0")/.." || exit 1

FAILED=0
STEPS_OK=0
STEPS_RUN=0

step()  { printf '\n\033[1m== %s ==\033[0m\n' "$*"; }
run()   {
  STEPS_RUN=$((STEPS_RUN + 1))
  if "$@"; then STEPS_OK=$((STEPS_OK + 1)); return 0
  else echo "  [warn] step failed: $*"; FAILED=$((FAILED + 1)); return 1; fi
}
skip()  { echo "  [skip] $* (not configured)"; }

echo "==================================================================="
echo " ArthaSaar pipeline  $(date -u +%Y-%m-%dT%H:%M:%SZ)  (UTC)"
echo "==================================================================="

# ---------------------------------------------------------------- 1. market data
step "1. NSE bhavcopy (equities + F&O)"
run python scripts/fetch_bhavcopy.py --latest || true

step "2. Yahoo Finance (indices, global)"
if [ "${SKIP_YAHOO:-0}" = "1" ]; then skip "yahoo"; else
  run python scripts/fetch_yahoo.py --group indices --period 10y || true
  # global indices, commodities and FX for the Global tab
  run python scripts/fetch_yahoo.py --group global --period 2y || true
  run python scripts/fetch_yahoo.py --group fx --period 2y || true
  # the NSE stock universe - powers the per-stock pages
  run python scripts/fetch_yahoo.py --group nse_stocks --period 2y || true
fi

# ---------------------------------------------------------------- 2. youtube
step "3. YouTube channels -> uploads"
run python scripts/fetch_youtube.py || true

step "4. YouTube analysis (the brain)"
run python scripts/analyze_youtube.py || true
run python scripts/build_astro_predictions.py || true
run python scripts/astro_vs_random.py --out docs/astro_vs_random.json || true
run python scripts/astro_calendar_test.py --history docs/history.json --out docs/astro_calendar.json || true

# ---------------------------------------------------------------- 3. derived data
step "5. Candle archive from bhavcopy"
run python scripts/candles_from_bhavcopy.py --from-local || true
# 5a. Restore the deep archive BEFORE any analysis. This used to run as step 8, after
# indicators, features, forecasts, patterns, backtest, relative strength and seasonality
# had all already run on a few days of bhavcopy.
if [ -n "${GOOGLE_SA_JSON:-}${GOOGLE_APPLICATION_CREDENTIALS:-}" ] && [ -n "${ARTHASAAR_DRIVE_FOLDER:-}" ]; then
  run python scripts/candles_from_drive.py --kind daily || true
else
  skip "deep candle archive (no Drive credentials)"
fi

step "5b. Corporate actions + price adjustment (BEFORE any analysis)"
run python scripts/corporate_actions.py --fetch || true
run python scripts/corporate_actions.py --adjust || true

step "6. Analytics (futures, breadth)"
run python scripts/build_analytics.py || true

step "7. Feature table (if the archive has enough history)"
if [ -f data/candles/cm_daily.parquet ] || [ -f data/candles/daily.parquet ]; then
  run python scripts/build_features.py || true
else
  skip "features (no candle archive yet)"
fi

# ---------------------------------------------------------------- 4. optional sources
step "7b. Indicators (verified library)"
run python scripts/build_indicators.py || true

step "7c. Forecasts (free models, walk-forward accuracy)"
run python scripts/forecast.py --models naive,drift,mean,seasonal_naive,ets,arima || true

step "7d. Crypto (Binance, Yahoo fallback)"
run python scripts/fetch_crypto.py || true

step "7f. Data quality check"
run python scripts/validate_data.py || true

step "7g. Patterns + relative strength + screens"
run python scripts/patterns.py --all || true
run python scripts/relative_strength.py || true
run python scripts/screen.py --rule trend_up || true
run python scripts/screen.py --rule oversold || true

step "7h. Reference backtest"
run python scripts/backtest.py --strategy sma_cross --fast 20 --slow 50 --stop 0.08 --target 0.20 || true

step "7i. NSE reference data (FII/DII, symbol master, indices)"
run python scripts/fetch_nse_extra.py || true

step "7j. Mutual fund NAVs (AMFI)"
run python scripts/fetch_amfi.py || true

step "7k. News headlines (RSS)"
run python scripts/fetch_news.py || true

step "7l. Spike detection (OI + volume)"
run python scripts/build_spikes.py || true

step "7m1. Full listed universe (all NSE symbols)"
run python scripts/build_universe.py || true

step "7m1b. Indices (constituents + points)"
run python scripts/build_indices.py || true

step "7m1c. Sector heat map"
run python scripts/build_sectors.py || true

step "7m2. Stock pages - deepen a slice of the universe"
run python scripts/build_stock_pages.py --rotate 300 || true

step "7m2b. ETF pages (all NSE-listed ETFs)"
run python scripts/build_etf_pages.py || true

step "7m2c. Mutual funds (NAV record + benchmark comparison)"
run python scripts/fetch_mutual_funds.py --limit 400 || true

step "7m3. Crypto pages (list + per-coin technicals)"
run python scripts/build_crypto_pages.py --top 120 || true

step "7m4. Global pages (stocks by country)"
run python scripts/build_global_pages.py || true

step "7n1. Screener metrics"
run python scripts/build_screener_universe.py || true

step "7n2. Search index"
run python scripts/build_search_index.py || true

step "7n. Website data (docs/data.json)"
run python scripts/fetch_shareholding.py || true
run python scripts/fetch_ipo.py || true
run python scripts/fetch_sebi.py || true
run python scripts/build_etf_premium.py || true
run python scripts/build_relative_strength.py || true
run python scripts/build_seasonality.py || true
run python scripts/build_scan.py || true
run python scripts/build_intraday_levels.py || true
run python scripts/build_multibag.py || true
run python scripts/build_min.py || true
run python scripts/gzip_docs.py || true
run python scripts/build_fo_history.py || true
run python scripts/build_chart_archive.py --update --out docs/chart --refresh-indices --repair-skipped || true
run python scripts/build_intraday_archive.py --out docs/chart/i --parquet-dir data/intraday_index --fetch-indices --quiet || true
run python scripts/build_delivery_scan.py || true
run python scripts/build_stock_fo.py || true
run python scripts/build_vol.py || true
run python scripts/build_movers.py || true
run python scripts/collect_fo_snapshot.py || true
run python scripts/build_opt_metrics.py || true
run python scripts/build_crypto_etf.py || true
run python scripts/build_rolling.py || true
run python scripts/build_card_meta.py || true
run python scripts/build_deals_followup.py || true
run python scripts/build_attention.py || true
run python scripts/build_correlation.py || true
run python scripts/fetch_watchlists.py || true
run python scripts/fetch_deals.py || true
run python scripts/fetch_insider.py || true
run python scripts/build_market_status.py || true
run python scripts/publish_fo_lab.py || true
run python scripts/build_site_data.py || true
run python scripts/build_daily_brief.py || true
run python scripts/build_calendar.py || true
run python scripts/build_feed.py || true
run python scripts/build_intraday_clock.py || true
run python scripts/build_paid_free_pack.py || true
run python scripts/build_real_macro.py || true
run python scripts/build_nifty_pe_band.py || true
run python scripts/fetch_amfi_flows.py || true
run python scripts/update_fo_membership.py || true
run python scripts/build_fo_changes.py || true
run python scripts/build_corp_action_study.py || true
run python scripts/refresh_pack2_daily.py || true
run python scripts/build_piotroski_full.py || true
run python scripts/build_news_source_rank.py || true
run python scripts/build_seo_pages.py || true

# (The Drive candle archive now runs as step 5a, before anything reads it.)

step "9. Google Sheets (if configured)"
if [ -n "${GOOGLE_SA_JSON:-}${GOOGLE_APPLICATION_CREDENTIALS:-}" ] && [ -n "${SHEET_SOURCE_ID:-}" ] && [ -n "${SHEET_SOURCE_RANGE:-}" ]; then
  run python scripts/fetch_from_sheets.py --spreadsheet-id "$SHEET_SOURCE_ID" --range "$SHEET_SOURCE_RANGE" || true
else
  skip "sheets (no credentials/range)"
fi

step "10. Notion (if configured)"
if [ -n "${NOTION_TOKEN:-}" ] && [ -n "${NOTION_DATABASE_ID:-}" ]; then
  run python scripts/fetch_notion.py --database-id "$NOTION_DATABASE_ID" --name "${NOTION_NAME:-notion}" || true
else
  skip "notion (no token/database)"
fi

step "11. ArthaSaar analytics JSONs (only if ARTHASAAR_TOKEN is set)"
# The default source (devrajai/ArthaSaar) is now THIS repo, which holds only a
# couple of the 16 files - so this step self-fetches unless pointed elsewhere.
# It runs only when a token is supplied, i.e. when you know the source is live.
if [ -n "${ARTHASAAR_TOKEN:-}" ]; then
  run python scripts/fetch_arthasaar_data.py || true
else
  skip "arthasaar data (no ARTHASAAR_TOKEN)"
fi

# ---------------------------------------------------------------- 5. verify
step "11b. Market Structure, Trap & Compression Engine"
run python scripts/build_structure_engine.py || true
run python scripts/build_intraday_trap.py || true

step "11c. Candlestick pattern study"
run python scripts/candle_study.py || true

step "11c2. Publish crypto funding & MCX spot snapshots"
run python scripts/build_crypto_funding.py || true
run python scripts/build_mcx_spot.py || true

step "11d. Re-sync gzipped twins"
run python scripts/gzip_docs.py || true

step "12. Freshness check (watchdog)"
run python scripts/check_freshness.py --max-age 4 || true

echo ""
echo "==================================================================="
echo " pipeline done: $STEPS_OK/$STEPS_RUN steps ok, $FAILED failed"
echo "==================================================================="
exit "$FAILED"
