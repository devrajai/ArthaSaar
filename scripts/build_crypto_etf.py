#!/usr/bin/env python3
"""build_crypto_etf.py - Crypto aur ETF ka fundamental + technical panel.

KYUN. Crypto page aur ETF page par abhi sirf price, RSI aur trend hai. Jo sawaal poochha jata
hai - "yeh mehnga hai ya sasta", "iski volatility kaisi hai", "ETF apne NAV se upar chal raha
hai ya neeche" - uska jawab wahan nahi tha.

CRYPTO FUNDAMENTAL. mcap, 24h volume, market rank, aur volume/mcap ratio. Ratio batata hai ki
market cap ke hisaab se kitna karobar ho raha hai - 0.05 normal hai, 0.5 matlab aaj us coin mein
asambhav halchal hai.
CRYPTO TECHNICAL. 120-point series se: 1w/1m/3m return, annualised volatility, 52-hafte range
mein position, RSI, trend.

ETF FUNDAMENTAL. Premium/discount - ETF ka market price uske NAV se kitna upar ya neeche hai.
Yeh sabse kaam ki cheez hai ETF mein, aur yahi kahin dikhti nahi thi.
ETF TECHNICAL. RSI, trend, volume multiple, 1m/3m return.

SAAF BAAT. Crypto ka koi "fundamental" us matlab mein nahi hai jo stock ka hota hai - na earnings,
na P/E, na balance sheet. Jo hai wo network aur market ke numbers hain, aur unhe fundamental
kehna apne aap mein ek stretch hai. Card par wahi likha jaata hai.
"""
from __future__ import annotations

import json
import math
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path

DOCS = Path("docs")
OUT = DOCS / "crypto_etf.json"
ANNUAL = math.sqrt(252)


def ret(series, n):
    if not series or len(series) <= n or series[-1 - n] <= 0:
        return None
    return (series[-1] / series[-1 - n] - 1) * 100


def hv(series, n=30):
    if not series or len(series) <= n + 1:
        return None
    c = series[-(n + 1):]
    r = [math.log(c[i] / c[i - 1]) for i in range(1, len(c)) if c[i - 1] > 0 and c[i] > 0]
    if len(r) < 5:
        return None
    return statistics.stdev(r) * ANNUAL * 100


def main() -> int:
    payload = {"updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}

    # ---------------------------------------------------------------- crypto
    coins = []
    try:
        d = json.loads((DOCS / "crypto.json").read_text(encoding="utf-8"))
        meta = d.get("coins") or {}
        for row in d.get("rows") or []:
            sym = row.get("symbol")
            m = meta.get(sym) or {}
            s = m.get("series") or []
            mcap = row.get("mcap")
            vol = row.get("volume_24h")
            coins.append({
                "symbol": sym,
                "name": row.get("name"),
                "close": row.get("close"),
                "chg": row.get("chg_pct"),
                "rsi": row.get("rsi_14"),
                "trend": row.get("trend"),
                "rank": row.get("rank"),
                "mcap": mcap,
                "vol24": vol,
                # volume / mcap - market cap ke hisaab se kitna karobar
                "turnover": round(vol / mcap, 4) if (vol and mcap) else None,
                "r1w": None if ret(s, 5) is None else round(ret(s, 5), 1),
                "r1m": None if ret(s, 21) is None else round(ret(s, 21), 1),
                "r3m": None if ret(s, 63) is None else round(ret(s, 63), 1),
                "hv": None if hv(s) is None else round(hv(s), 1),
                "pos": (round((s[-1] - min(s)) / ((max(s) - min(s)) or 1) * 100, 0)
                        if len(s) > 10 else None),
            })
        coins.sort(key=lambda x: (x["rank"] or 9999))
    except Exception as e:  # noqa: BLE001
        print("crypto_etf: crypto padhi nahi gayi:", e)

    # ---------------------------------------------------------------- etf
    prem = {}
    try:
        p = json.loads((DOCS / "etf_premium.json").read_text(encoding="utf-8"))
        for r in p.get("rows") or []:
            if r.get("premium_pct") is not None:
                prem[r["symbol"]] = r["premium_pct"]
    except Exception:
        pass

    etfs = []
    try:
        d = json.loads((DOCS / "etf.json").read_text(encoding="utf-8"))
        pages = d.get("pages") or {}
        for row in d.get("rows") or []:
            sym = row.get("symbol")
            pg = pages.get(sym) or {}
            s = pg.get("series") or []
            # ETF SERIES MEIN JUMP HAI. NV20 ka 1-mahine ka return 85,478% aa raha tha -
            # series mein split ya data error hai. Aise ETF ka return dikhana jhooth hoga,
            # isliye 300% se upar ka return null kar dete hain (ETF ke liye wo impossible hai).
            r1 = ret(s, 21)
            r3 = ret(s, 63)
            if r1 is not None and abs(r1) > 300:
                r1 = None
            if r3 is not None and abs(r3) > 500:
                r3 = None
            etfs.append({
                "symbol": sym,
                "name": row.get("name"),
                "underlying": row.get("underlying"),
                "close": row.get("close"),
                "chg": row.get("chg_pct"),
                "rsi": row.get("rsi_14"),
                "trend": row.get("trend"),
                "volx": row.get("vol_x"),
                "premium": prem.get(sym),   # etf_premium.json mein NAV hi nahi mila - 368 matched, 0 with NAV
                "r1m": None if r1 is None else round(r1, 1),
                "r3m": None if r3 is None else round(r3, 1),
                "hv": None if hv(s) is None else round(hv(s), 1),
            })
        etfs.sort(key=lambda x: -(x["r1m"] or -999))
    except Exception as e:  # noqa: BLE001
        print("crypto_etf: etf padhi nahi gayi:", e)

    payload["crypto"] = coins
    payload["etf"] = etfs
    payload["counts"] = {"crypto": len(coins), "etf": len(etfs),
                         "etf_with_premium": len(prem)}
    payload["note"] = 'Crypto assets do not have equity-style fundamentals (no earnings, P/E ratio, or balance sheet). The panel presents verifiable market-structure metrics instead: market capitalisation, 24-hour volume, market rank, and turnover ratio (volume / market cap). Technical indicators are computed from a 120-point price series: 1W/1M/3M returns, annualised volatility, and range position. For ETFs, the primary valuation metric is market-price premium/discount versus NAV, which is displayed when live NAV data is available. Elevated volatility indicates larger price swings, not directional bias.'

    DOCS.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    print("crypto_etf: %.0f KB | crypto %d | etf %d (premium %d)"
          % (OUT.stat().st_size / 1024, len(coins), len(etfs), len(prem)))
    for c in coins[:3]:
        print("   %-6s r1m %s%% hv %s%% turnover %s" % (c["symbol"], c["r1m"], c["hv"], c["turnover"]))
    for e in etfs[:3]:
        print("   %-12s r1m %s%% premium %s" % (e["symbol"], e["r1m"], e["premium"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
