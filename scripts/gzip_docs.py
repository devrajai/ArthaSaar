#!/usr/bin/env python3
"""gzip_docs.py - jo files sabse bhaari hain, unka .gz banao.

KYUN. Mobile par pehla page kholne se pehle hi 12 MB JSON utarta tha. Gzip se wahi data ~2 MB
mein aa jata hai, aur browser use native DecompressionStream se khol leta hai - koi library
nahi, koi CDN nahi.

SIRF WAHI FILES jo sach me badi hain. Har file ko gzip karna ulta nuksan hai: browser pehle
.json.gz maangta hai, 404 milta hai, phir .json - yaani har chhoti file ke liye do request.
Isliye list fixed hai, aur app.js me GZ set usi list se milta hai.

Fallback. .gz na mile ya browser purana ho (DecompressionStream nahi), to fetchGz plain .json
maang leta hai. Build ka faisla kabhi feature todne ki wajah nahi banna chahiye.
"""
from __future__ import annotations

import gzip
import os
import sys
from pathlib import Path

DOCS = Path("docs")

# name -> minimum bytes before it is worth compressing
FILES = [
    "charts.json",
    "hourly_summary.json",
    "indicator_daily.json",
    "transcript_index.json",
    "search_index.json",
    "series.json",
    "stocks.json",
    "screener.json",
    "levels.json",
    "forecast.json",
    "report_cards.json",
    "behaviour.json",
    "checklist.json",
    "rs.json",
    "pf_risk.json",
    "delivery_scan.json",
    "stock_fo.json",
    "volatility.json",
    "movers.json",
    "opt_metrics.json",
    "crypto_etf.json",
    "rolling_returns.json",
    "card_meta.json",
    # These six are in the app's GZ_FILES set - fetchGz asks for the .gz first - but they were
    # missing from this list, so their .gz twins were written once (24 Dec) and never rebuilt.
    # The app was serving the 24 Dec indices, sectors, history and vix while the plain .json was
    # three sessions newer: the indices heat map showed the 21 Dec close (25,562.55) as the
    # Nifty level. They are compressed here now, every night, like the rest.
    "indices.json",
    "sectors.json",
    "history.json",
    "vix.json",
    "delivery.json",
    "oi_walls.json",
    "charts_mf.json",
    "strategy_board.json",
    "intraday_recent.json",
    "builder_series.json",
    "devai_presets.json",
    "conditions_board.json",
    "mf_lookup.json",
    "ipo_history.json",
    "shareholding.json",
    "conditions_screen.json",
    "pair_ledger.json",
    "universe.json",
    "long_history.json",
    "etf.json",
    "company_financials.json",
    "index_history.json",
    "setup_history.json",
    "stock_history.json",
    "rule_btst.json",
    "seasonality.json",
    "timemachine.json",
]


def main() -> int:
    total_before = total_after = 0
    for name in FILES:
        src = DOCS / name
        if not src.exists():
            print("  skip %-24s (missing)" % name)
            continue
        raw = src.read_bytes()
        dst = DOCS / (name + ".gz")
        # mtime=0 so the bytes are identical run to run - a timestamp inside the gzip header
        # would make every run look like a change and commit a new file for nothing
        with gzip.GzipFile(filename="", mode="wb", fileobj=open(dst, "wb"), mtime=0,
                           compresslevel=9) as fh:
            fh.write(raw)
        before, after = len(raw), dst.stat().st_size
        total_before += before
        total_after += after
        print("  %-24s %7.0f KB -> %6.0f KB  (%2.0f%% smaller)"
              % (name, before / 1024, after / 1024, 100 * (1 - after / before)))
    if total_before:
        print("total: %.1f MB -> %.1f MB" % (total_before / 1e6, total_after / 1e6))
    return 0


if __name__ == "__main__":
    sys.exit(main())
