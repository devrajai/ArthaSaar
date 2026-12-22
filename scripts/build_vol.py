#!/usr/bin/env python3
"""build_vol.py - Historical volatility, exact, OHLC se.

KYUN HV AUR IV NAHI. IV ke liye strike-level premium chahiye (har strike, har expiry, har din)
- wo data repo mein nahi hai, aur NSE se 1,965 din ka option chain download karne par hi aata.
Aur uske baad bhi IV "approximate" hoti hai kyunki settlement price, risk-free rate aur dividend
chahiye.

HV ke liye sirf OHLC chahiye - jo data/stock_history mein 3,546 symbols ke liye hai. Yeh
APPROXIMATE NAHI HAI, yeh seedha hisaab hai. Isliye site IV ka jhootha wada nahi karti; jo
naap sakti hai wahi dikhati hai.

TEEN CHEEZEIN
  hv20 / hv60 / hv252   pichhle 20, 60, 252 session ka annualised volatility
  percentile            aaj ka hv20 apni 5-saal history mein kahan hai
  cone                  har stock ka typical hv20 range (10th-90th percentile) - usse pata
                        chalta hai ki aaj ki volatility us stock ke liye normal hai ya nahi

SAAF BAAT. Volatility naapna aasan hai, usse paisa kamana nahi. High HV ka matlab hai price
zyada hilti hai - kis taraf, yeh HV nahi kehti.
"""
from __future__ import annotations

import json
import math
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path

DOCS = Path("docs")
ARCH = Path("data/stock_history")
OUT = DOCS / "volatility.json"

MIN_ROWS = 260          # 1 saal se kam history par hv252 ka koi matlab nahi
ANNUAL = math.sqrt(252)
SPLIT_DIR = Path("data/corporate_actions")


def load_splits():
    """{SYMBOL: [(ex_date, factor), ...]} - dono files se.

    Pehle HV un symbols ko chhod deta tha jinka ek din ka move 50% se zyada tha (856 symbols,
    archive ka 24%). Wajah split adjustment ka toota hona tha, aur uska ilaaj symbol ko chhodna
    nahi - usse theek karna hai. Ab splits_inferred.csv se adjustment lagta hai, to wo symbols
    wapas aa jate hain.
    """
    import csv
    from datetime import datetime as dt

    out = {}
    for src in (SPLIT_DIR / "splits_bonuses.csv", SPLIT_DIR / "splits_inferred.csv"):
        if not src.exists():
            continue
        try:
            rows = list(csv.DictReader(open(src, encoding="utf-8")))
        except Exception:
            continue
        for r in rows:
            sym = (r.get("symbol") or "").strip().upper()
            try:
                f = float(r.get("factor") or "")
                d = dt.fromisoformat(str(r.get("ex_date"))[:10])
            except Exception:
                continue
            if not sym or not (0 < f < 1.5):
                continue
            out.setdefault(sym, []).append((d, f))
    for v in out.values():
        v.sort()
    return out


SPLITS = load_splits()


def main() -> int:
    try:
        import pandas as pd
        import numpy as np
    except ImportError:
        print("vol: pandas/numpy nahi")
        return 0
    if not ARCH.exists():
        print("vol: %s nahi mili" % ARCH)
        return 0

    files = sorted(ARCH.glob("*_NS.parquet"))
    print("vol: %d files" % len(files))

    rows = []
    skipped = 0
    for f in files:
        try:
            df = pd.read_parquet(f, columns=["date", "close"]).dropna()
        except Exception:
            continue
        if len(df) < MIN_ROWS:
            continue
        df = df.sort_values("date")
        sym0 = f.stem.replace("_NS", "").upper()
        c = df["close"].to_numpy("float64")
        # ADJUST PEHLE, PHIR RETURN. Split ke din price aadha ho jata hai; bina adjustment
        # wahi din poore saal ki volatility 1,520% bana deta hai (MELSTAR).
        acts = SPLITS.get(sym0) or []
        if acts:
            import math as _m
            dd = df["date"].astype(str).str[:10].to_numpy()
            for ex, fac in acts:
                exs = ex.isoformat()
                mask = dd < exs
                if mask.any():
                    c = c.copy()
                    c[mask] = c[mask] * fac
        if (c <= 0).any():
            continue
        r = np.diff(np.log(c))            # log returns
        if len(r) < MIN_ROWS:
            continue
        # SPLIT-ADJUSTMENT TOOTA HUA HAI. MELSTAR: 208.5 -> 4.25 (-98%) aur phir 4.25 -> 346.5
        # (+8053%). Wo ek corporate action hai jise adjust nahi kiya gaya, aur wo ek hi din
        # poore saal ki volatility 1,520% bana deta hai. Aise symbol par koi bhi HV ka number
        # jhooth hoga, isliye usse chhod dete hain aur gin ke batate hain.
        if np.abs(r).max() > 0.5:
            # adjustment ke BAAD bhi 50%+ ka step bacha hai - matlab wo split nahi tha, ya
            # inferred factor galat hai. Aise symbol par HV ka number jhooth hoga.
            skipped += 1
            continue

        def hv(n):
            if len(r) < n:
                return None
            return float(r[-n:].std() * ANNUAL * 100)

        hv20, hv60, hv252 = hv(20), hv(60), hv(252)
        if hv20 is None:
            continue

        # hv20 ki poori series - percentile aur cone ke liye
        roll = pd.Series(r).rolling(20).std() * ANNUAL * 100
        roll = roll.dropna().to_numpy("float64")
        if len(roll) < 100:
            continue
        pct = float((roll < hv20).mean() * 100)
        lo = float(np.percentile(roll, 10))
        hi = float(np.percentile(roll, 90))

        # PENNY STOCK NOISE. MELSTAR ka hv20 1,520% aa raha tha - annualised 1,520% matlab
        # roz ~96% move, jo ya data ki galti hai ya ek 5-rupee stock ka 4x jump. Aise symbols
        # poore panel par chha jaate hain aur asli volatility dikhne hi nahi dete. Isliye wahi
        # price floor jo baaki screens use karti hain: 20.
        if float(c[-1]) < 20:
            continue

        sym = f.stem.replace("_NS", "")
        rows.append({
            "symbol": sym,
            "hv20": round(hv20, 1),
            "hv60": None if hv60 is None else round(hv60, 1),
            "hv252": None if hv252 is None else round(hv252, 1),
            "pct": round(pct, 0),
            "lo": round(lo, 1),
            "hi": round(hi, 1),
            "close": round(float(c[-1]), 2),
            "days": int(len(c)),
            # cone ke bahar? 10 se neeche = is stock ke liye unusually shaant
            "state": ("calm" if hv20 < lo else "wild" if hv20 > hi else "normal"),
        })

    rows.sort(key=lambda x: -x["hv20"])
    counts = {}
    for x in rows:
        counts[x["state"]] = counts.get(x["state"], 0) + 1

    payload = {
        "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "count": len(rows),
        "states": counts,
        "rows": rows,
        "note": ("HV = daily log returns ka standard deviation, annualised. Sirf woh stocks jinka "
                 "close 20 se upar hai - penny stocks ke moves asli volatility ko dabaa dete hain. "
                 "hv20 pichhle 20 "
                 "session ka hai. Percentile batata hai aaj ki volatility us stock ki apni history "
                 "mein kahan hai - 10 ka matlab sirf 10% din isse kam thi. lo/hi us stock ka "
                 "typical 10th-90th percentile range hai. Yeh exact hisaab hai, approximate IV "
                 "nahi. Volatility zyada hone ka matlab sirf yeh hai ki price zyada hilti hai - "
                 "kis taraf, yeh nahi kehta."),
    }
    DOCS.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    print("vol: %d symbols, %.0f KB (skipped %d for a broken split step)"
          % (len(rows), OUT.stat().st_size / 1024, skipped))
    print("  states:", counts)
    for x in rows[:5]:
        print("   %-12s hv20 %.1f%% | 60d %.1f%% | pct %.0f | %s"
              % (x["symbol"], x["hv20"], x["hv60"] or 0, x["pct"], x["state"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
