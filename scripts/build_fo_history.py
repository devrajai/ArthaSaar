#!/usr/bin/env python3
"""build_fo_history.py - Colab ke chaar history files se site ka F&O panel.

KYA AAYA (Colab se, 22 Dec 2026):
    pcr_history.json.gz   6,388 rows   4 indices, 2019 se, 1,965 din
    max_pain.json.gz      6,604 rows   4 indices, har expiry
    ban_list.json.gz      2,394 rows   590 ban-days
    stock_oi.json.gz    361,787 rows   357 stocks, roz ka futures OI

KYA BANATA HAI
    docs/fo_history.json - ek compact file, ~200 KB, jo site padhti hai:
      pcr      har index: aaj ka PCR, uska percentile, aur poori history ka sparkline
      maxpain  har index: spot se max pain ki doori, aur "expiry par price wahan aaya?" ka record
      oi       screener: OI badla vs price badla, 20 session mein (357 stocks)
      ban      ban ke baad kya hota hai - 5 aur 20 session ka average

SAAF BAAT
    PCR ke aage "isliye market upar jayega" NAHI likha hai. Uske liye daily index closes chahiye
    2019 se, aur repo mein sirf weekly hain (charts.json). Jo hai wahi dikhaya hai: percentile,
    distribution, aur max pain ke liye weekly close ka test - label ke saath.
"""
from __future__ import annotations

import gzip
import json
import statistics
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

DOCS = Path("docs")
OUT = DOCS / "fo_history.json"
STOCK_HISTORY = Path("data/stock_history")
CHARTS = DOCS / "charts.json"

# Colab se aayi files - docs/ mein hi rakhi jaati hain, gz ke roop mein
# INPUTS data/fo/ MEIN, docs/ MEIN NAHI. Yeh build ke kacche maal hain - site inhe padhti hi
# nahi, site fo_history.json padhti hai jo 48 KB hai. Inhe docs/ mein rakhna 6 MB ka bojh hota
# jo kisi page par nahi jaata, aur check_data unhe "published but not referenced" batata.
SRC = {
    "pcr": Path("data/fo/pcr_history.json.gz"),
    "maxpain": Path("data/fo/max_pain.json.gz"),
    "ban": Path("data/fo/ban_list.json.gz"),
    "oi": Path("data/fo/stock_oi_history.json.gz"),
}


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_gz(p: Path):
    if not p.exists():
        return None
    try:
        with gzip.open(p, "rt", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:  # noqa: BLE001
        print("  %s padhi nahi gayi: %s" % (p.name, e))
        return None


def pct_rank(values, v):
    """v ka percentile - kitne percent readings isse neeche the."""
    if not values or v is None:
        return None
    below = sum(1 for x in values if x < v)
    return round(below / len(values) * 100, 1)


def thin(series, n=60):
    """Sparkline ke liye series ko n points par chhota karo."""
    if len(series) <= n:
        return series
    step = len(series) / n
    return [series[int(i * step)] for i in range(n - 1)] + [series[-1]]


# ---------------------------------------------------------------- PCR

def build_pcr(d):
    if not d or not d.get("rows"):
        return None
    by = {}
    for r in d["rows"]:
        by.setdefault(r["symbol"], []).append(r)
    out = []
    for sym, rows in by.items():
        rows.sort(key=lambda x: x["date"])
        # PCR 71 AUR 0.00 ASLI READING NAHI HAIN. Shuruaati dino mein call OI lagbhag zero thi,
        # aur put/call ka ratio divide-by-near-zero ban kar 71.00 ya 0.00 de raha tha. Woh
        # percentile aur median dono ko tod deta hai, isliye sane band ke bahar wale reading
        # chhod diye jaate hain - aur kitne chhode, woh bhi batate hain.
        raw = [float(r["pcr"]) for r in rows if r.get("pcr") is not None]
        vals = [v for v in raw if 0.05 <= v <= 10]
        dropped = len(raw) - len(vals)
        if not vals:
            continue
        last = vals[-1]
        out.append({
            "symbol": sym,
            "pcr": round(last, 3),
            "percentile": pct_rank(vals, last),
            "min": round(min(vals), 3),
            "median": round(statistics.median(vals), 3),
            "max": round(max(vals), 3),
            "days": len(vals),
            "dropped": dropped,
            "first": rows[0]["date"],
            "last_date": rows[-1]["date"],
            "spark": thin([round(v, 3) for v in vals]),
        })
    out.sort(key=lambda x: x["symbol"])
    return {"rows": out, "count": len(out),
            "first": min(r["first"] for r in out) if out else None,
            "last": max(r["last_date"] for r in out) if out else None}


# ---------------------------------------------------------------- max pain

def weekly_index_closes():
    """charts.json se index ki weekly closes - expiry ke aas-paas ka test karne ke liye."""
    try:
        c = json.loads(CHARTS.read_text(encoding="utf-8"))
    except Exception:
        return {}
    out = {}
    # EXACT MATCH, NOT SUBSTRING. "NIFTY" ek substring hai jo NIFTYNXT50 aur NIFTYMIDCAP mein bhi
    # hai, aur loop ka aakhri match pehle ko overwrite kar deta tha - isliye Nifty ka test
    # Nifty Next 50 ke closes par chala aur 49% median gap dikhaya. Naam pehchan kar match karo.
    WANT = {"nifty index": "NIFTY", "nifty 50": "NIFTY",
            "banknifty index": "BANKNIFTY", "bank nifty": "BANKNIFTY"}
    for s in c.get("indices", []):
        nm = (s.get("symbol") or "").strip().lower()
        key = WANT.get(nm)
        if key and s.get("series") and key not in out:
            out[key] = [(p[0], float(p[1])) for p in s["series"]]
    return out


def load_null_test():
    """Site ki purani max_pain_expiry.json - usme null ke saath test hai.

    YEH ZAROORI HAI. Meri "59% baar 1% ke andar" wali line apne aap mein adhoori hai: random
    strike bhi 49.4% baar 1% ke andar girta hai. Yaani max pain random se sirf ~10 points behtar
    hai, aur null ke saath chala hua asli test kehta hai holds=False. Do number ek hi cheez ke
    liye site par nahi ho sakte - isliye null yahan aata hai aur card dono dikhata hai.
    """
    p = DOCS / "max_pain_expiry.json"
    if not p.exists():
        return None
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None
    return {"null_random_strike_pct": d.get("null_random_strike_pct"),
            "beats_null_pct": d.get("beats_null_pct"),
            "holds": d.get("holds"),
            "gap_start_median_pct": d.get("gap_start_median_pct"),
            "gap_end_median_pct": d.get("gap_end_median_pct"),
            "expiries": d.get("expiries"), "nulls": d.get("nulls")}


def build_maxpain(d, closes):
    if not d or not d.get("rows"):
        return None
    by = {}
    for r in d["rows"]:
        by.setdefault(r["symbol"], []).append(r)
    out = []
    for sym, rows in by.items():
        rows.sort(key=lambda x: x["date"])
        vals = [float(r["max_pain"]) for r in rows if r.get("max_pain") is not None]
        if not vals:
            continue
        entry = {
            "symbol": sym,
            "max_pain": round(vals[-1], 1),
            "last_date": rows[-1]["date"],
            "expiry": rows[-1].get("expiry"),
            "total_oi": rows[-1].get("total_oi"),
            "days": len(vals),
            "spark": thin([round(v) for v in vals]),
        }
        # EXPIRY-DAY TEST. Repo mein index ki sirf weekly closes hain, isliye test yahi hai:
        # expiry ki date ke sabse kareeb wali weekly close max pain se kitni door thi.
        ser = closes.get(sym) or []
        if ser:
            dists = []
            for r in rows:
                mp = r.get("max_pain")
                if mp is None or not r.get("date"):
                    continue
                d0 = r["date"]
                # nearest weekly close to the expiry date
                best = None
                for dt, cl in ser:
                    gap = abs((datetime.fromisoformat(dt) - datetime.fromisoformat(d0)).days)
                    if best is None or gap < best[0]:
                        best = (gap, cl)
                if best and best[0] <= 4 and cl:
                    dists.append(abs(best[1] - float(mp)) / float(mp) * 100)
            if dists:
                dists.sort()
                entry["test"] = {
                    "n": len(dists),
                    "median_gap_pct": round(statistics.median(dists), 2),
                    "within_1pct": round(sum(1 for x in dists if x <= 1) / len(dists) * 100, 1),
                    "within_2pct": round(sum(1 for x in dists if x <= 2) / len(dists) * 100, 1),
                    "note": "weekly close nearest the expiry date, not the expiry-day close",
                }
        out.append(entry)
    out.sort(key=lambda x: x["symbol"])
    return {"rows": out, "count": len(out), "null_test": load_null_test()}


# ---------------------------------------------------------------- OI divergence

def build_oi(d):
    """357 stocks: 20 session mein OI aur price, dono ka badlav - aur uska quadrant."""
    if not d or not d.get("rows"):
        return None
    by = {}
    for r in d["rows"]:
        by.setdefault(r["symbol"], []).append(r)
    out = []
    for sym, rows in by.items():
        rows.sort(key=lambda x: x["date"])
        if len(rows) < 21:
            continue
        last, back = rows[-1], rows[-21]
        try:
            oi0, oi1 = float(back["oi"]), float(last["oi"])
            cl0, cl1 = float(back["close"]), float(last["close"])
        except (TypeError, ValueError, KeyError):
            continue
        if not oi0 or not cl0:
            continue
        oi_pct = (oi1 - oi0) / oi0 * 100
        px_pct = (cl1 - cl0) / cl0 * 100
        # QUADRANT. OI badha + price chadha = long buildup. OI badha + price gira = short buildup.
        # OI ghata + price chadha = short covering. OI ghata + price gira = long unwinding.
        if oi_pct >= 2 and px_pct >= 1:
            q = "long buildup"
        elif oi_pct >= 2 and px_pct <= -1:
            q = "short buildup"
        elif oi_pct <= -2 and px_pct >= 1:
            q = "short covering"
        elif oi_pct <= -2 and px_pct <= -1:
            q = "long unwinding"
        else:
            q = "flat"
        out.append({"symbol": sym, "oi_pct": round(oi_pct, 1), "px_pct": round(px_pct, 1),
                    "oi": int(oi1), "close": round(cl1, 2), "quadrant": q,
                    "date": last["date"]})
    # SURVIVORSHIP. 357 symbols ka matlab "357 F&O stocks" NAHI hai - yeh 2019 se ab tak kabhi
    # bhi F&O mein rahe stocks hain. 123 ka aakhri row 2026 se pehle ka hai (ABFRL, ACC, ALBK...):
    # wo F&O se nikal gaye ya delist ho gaye. Unhe ek "20 session ka badlav" screener mein rakhna
    # galat hai - unka "aaj" saat saal purana hai. Isliye screener sirf un symbols ka hai jinka
    # data naya hai, aur poora count alag se batate hain.
    all_last = {}
    for sym, rows in by.items():
        all_last[sym] = rows[-1]["date"]
    newest = max(all_last.values())
    cutoff = (datetime.fromisoformat(newest) - timedelta(days=30)).date().isoformat()
    active = [r for r in out if r["date"] >= cutoff]
    active.sort(key=lambda x: -x["oi_pct"])
    counts = {}
    for r in active:
        counts[r["quadrant"]] = counts.get(r["quadrant"], 0) + 1
    return {"rows": active, "count": len(active), "quadrants": counts,
            "ever_in_fno": len(all_last), "stale": len(all_last) - len(active),
            "as_of": newest,
            "label": "ever in F&O 2019-2026, %d still reporting" % len(active)}


# ---------------------------------------------------------------- delivery (10 saal)

def build_delivery(oi_rows):
    """Delivery ka 10-saal trend, OI ke saath join.

    KYUN. Colab ne delivery ka sirf 120 din nikala tha yeh soch kar ki NSE purana data nahi deta.
    Galat: data/nse/delivery_adjusted.parquet mein 2016-01-01 se 2026-12-15 tak 47 lakh rows
    padi hain - date, symbol, close, vwap, traded_qty, deliv_qty, delivery_pct.

    Isse woh sawaal banta hai jo price aur OI dono se nahi banta: "delivery badh rahi hai AUR
    open interest badh raha hai" - yaani log shares actually le rahe hain aur futures mein naye
    position bhi bana rahe hain. Yeh dono ek saath kam dikhta hai.
    """
    src = Path("data/nse/delivery_adjusted.parquet")
    if not src.exists() or not oi_rows:
        return None
    try:
        import pandas as pd
    except ImportError:
        return None

    want = {r["symbol"] for r in oi_rows}
    df = pd.read_parquet(src, columns=["date", "symbol", "delivery_pct"])
    df = df.dropna(subset=["delivery_pct"])
    df = df[df["symbol"].isin(want)]
    if df.empty:
        return None
    df["date"] = pd.to_datetime(df["date"])
    df = df.sort_values(["symbol", "date"])

    oi_by = {r["symbol"]: r for r in oi_rows}
    out = []
    for sym, g in df.groupby("symbol", sort=False):
        v = g["delivery_pct"].to_numpy("float64")
        if len(v) < 60:
            continue
        last = float(v[-1])
        avg20 = float(v[-20:].mean())
        avg1y = float(v[-252:].mean()) if len(v) >= 252 else float(v.mean())
        rank = float((v < last).mean() * 100)
        o = oi_by.get(sym) or {}
        rising = avg20 > avg1y * 1.05          # 5% se zyada, noise se bachne ke liye
        oi_up = (o.get("oi_pct") or 0) >= 2
        out.append({
            "symbol": sym,
            "dlv": round(last, 1),
            "dlv20": round(avg20, 1),
            "dlv1y": round(avg1y, 1),
            "rank": round(rank, 0),
            "days": int(len(v)),
            "first": g["date"].iloc[0].date().isoformat(),
            "oi_pct": o.get("oi_pct"),
            "px_pct": o.get("px_pct"),
            "quadrant": o.get("quadrant"),
            "rising": bool(rising),
            "combo": bool(rising and oi_up),
        })
    out.sort(key=lambda x: -x["dlv20"])
    combo = [r for r in out if r["combo"]]
    return {
        "rows": out,
        "count": len(out),
        "combo_count": len(combo),
        "from": out[0]["first"] if out else None,
        "note": ("Delivery % = delivered quantity / traded quantity. dlv20 us stock ka pichhle 20 "
                 "session ka average hai, dlv1y pichhle saal ka. Rank batata hai aaj ka delivery "
                 "apni 10-saal history mein kahan hai. Combo = delivery 1-saal average se 5%+ upar "
                 "AUR futures OI 20 session mein 2%+ upar. Delivery zyada hone ka matlab yeh nahi "
                 "ki price jayega upar - yeh sirf batata hai ki log shares le rahe hain."),
    }


# ---------------------------------------------------------------- OI walls (8 saal)

def build_oi_walls():
    """OI walls: har index ka top-10 strike, aur wall ek expiry se doosri tak kahan shift hota hai.

    DATA. data/fo/oi_walls_history.json.gz - 6,604 rows (1,965 session x 4 indices), har row:
    [date, index, expiry, total_oi, [[strike, ce_oi, pe_oi], ...top 10]].

    SAWAAL. "Expiry week mein OI kis strike se kis strike par shift hota hai" - yeh koi free site
    nahi dikhati, kyunki wo sirf aaj ka ladder dikhati hain, 8 saal ka nahi.

    YEH KYA NAHI KEHTA. Wall shift ka matlab yeh nahi ki price wahan jayega. Yeh batata hai ki
    option sellers ne apna position kahan rakha aur kahan badla. Direction price se aata hai.
    """
    p = Path("data/fo/oi_walls_history.json.gz")
    if not p.exists():
        return None
    try:
        with gzip.open(p, "rt", encoding="utf-8") as f:
            d = json.load(f)
    except Exception as e:  # noqa: BLE001
        print("  oi_walls padhi nahi gayi:", e)
        return None
    rows = d.get("rows") or []
    if not rows:
        return None

    by = {}
    for r in rows:
        try:
            date, idx, expiry, tot, strikes = r[0], r[1], r[2], r[3], r[4]
        except (IndexError, TypeError):
            continue
        if not strikes:
            continue
        ce_wall = max(strikes, key=lambda x: x[1] or 0)
        pe_wall = max(strikes, key=lambda x: x[2] or 0)
        by.setdefault(idx, []).append({
            "date": date, "expiry": expiry, "total_oi": tot,
            "ce_wall": float(ce_wall[0]), "pe_wall": float(pe_wall[0]),
            "ce_oi": int(ce_wall[1] or 0), "pe_oi": int(pe_wall[2] or 0),
            "ladder": [[float(a), int(b or 0), int(c or 0)] for a, b, c in strikes],
        })

    out = []
    for idx, rs in by.items():
        rs.sort(key=lambda x: x["date"])
        # MIGRATION PER EXPIRY. Ek expiry ke andar, pehle session se aakhri session tak
        # CE wall aur PE wall kitna hila - strike ke percent mein.
        exps = {}
        for r in rs:
            exps.setdefault(r["expiry"], []).append(r)
        shifts_ce, shifts_pe, same_ce = [], [], 0
        for e, sess in exps.items():
            if len(sess) < 3:
                continue
            a, b = sess[0], sess[-1]
            if a["ce_wall"]:
                shifts_ce.append(abs(b["ce_wall"] - a["ce_wall"]) / a["ce_wall"] * 100)
                if b["ce_wall"] == a["ce_wall"]:
                    same_ce += 1
            if a["pe_wall"]:
                shifts_pe.append(abs(b["pe_wall"] - a["pe_wall"]) / a["pe_wall"] * 100)
        n_exp = len([1 for e, sess in exps.items() if len(sess) >= 3])
        last = rs[-1]
        out.append({
            "index": idx,
            "date": last["date"],
            "expiry": last["expiry"],
            "total_oi": last["total_oi"],
            "ce_wall": last["ce_wall"], "ce_oi": last["ce_oi"],
            "pe_wall": last["pe_wall"], "pe_oi": last["pe_oi"],
            "ladder": sorted(last["ladder"], key=lambda x: -x[0])[:10],
            "expiries": n_exp,
            "ce_shift_median_pct": round(statistics.median(shifts_ce), 2) if shifts_ce else None,
            "pe_shift_median_pct": round(statistics.median(shifts_pe), 2) if shifts_pe else None,
            "ce_wall_same_pct": round(same_ce / n_exp * 100, 1) if n_exp else None,
            "ce_series": thin([r["ce_wall"] for r in rs]),
            "pe_series": thin([r["pe_wall"] for r in rs]),
        })
    out.sort(key=lambda x: x["index"])
    return {
        "rows": out, "count": len(out), "days": d.get("days"),
        "from": min(r["date"] for rs in by.values() for r in rs),
        "to": max(r["date"] for rs in by.values() for r in rs),
        "note": ("Top ten strikes by open interest, nearest expiry, per index per session - 8 saal. "
                 "CE wall wo strike hai jahan call OI sabse zyada hai, PE wall wahi put ke liye. "
                 "ce_shift_median_pct batata hai ki ek expiry ke andar wall apni jagah se kitne "
                 "percent hila. Yeh position ka record hai, price ka forecast nahi."),
    }


# ---------------------------------------------------------------- ban aftermath

def build_ban(d):
    """Ban mein aane ke baad stock kaisa chalta hai - 5 aur 20 session baad."""
    if not d or not d.get("rows"):
        return None
    events = d["rows"]
    by_sym = {}
    for e in events:
        by_sym.setdefault(e["symbol"], []).append(e["date"])
    fwd5, fwd20 = [], []
    used = 0
    for sym, dates in by_sym.items():
        p = STOCK_HISTORY / (sym + "_NS.parquet")
        if not p.exists():
            continue
        try:
            import pandas as pd
            df = pd.read_parquet(p)
            if "date" not in df.columns or "close" not in df.columns:
                continue
            df = df.dropna(subset=["close"]).sort_values("date")
            df["d"] = pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d")
            idx = {d0: i for i, d0 in enumerate(df["d"])}
            cl = df["close"].to_numpy("float64")
            for d0 in dates:
                i = idx.get(d0)
                if i is None or not cl[i]:
                    continue
                used += 1
                if i + 5 < len(cl):
                    fwd5.append((cl[i + 5] - cl[i]) / cl[i] * 100)
                if i + 20 < len(cl):
                    fwd20.append((cl[i + 20] - cl[i]) / cl[i] * 100)
        except Exception:
            continue
    if not fwd5 and not fwd20:
        return {"events": len(events), "note": "price history nahi mili, forward returns nahi bane"}
    def summ(xs):
        if not xs:
            return None
        xs = sorted(xs)
        return {"n": len(xs), "median_pct": round(statistics.median(xs), 2),
                "mean_pct": round(statistics.fmean(xs), 2),
                "up_pct": round(sum(1 for x in xs if x > 0) / len(xs) * 100, 1),
                "p10": round(xs[int(len(xs) * 0.1)], 2),
                "p90": round(xs[int(len(xs) * 0.9)], 2)}
    return {"events": len(events), "matched": used,
            "fwd5": summ(fwd5), "fwd20": summ(fwd20),
            "days": d.get("days")}


# ---------------------------------------------------------------- main

def main() -> int:
    print("F&O history build")
    pcr = load_gz(SRC["pcr"])
    mp = load_gz(SRC["maxpain"])
    ban = load_gz(SRC["ban"])
    oi = load_gz(SRC["oi"])
    for name, d in (("pcr", pcr), ("maxpain", mp), ("ban", ban), ("oi", oi)):
        print("  %-8s %s" % (name, ("%d rows" % len(d.get("rows") or [])) if d else "MISSING"))

    payload_oi = build_oi(oi)
    payload = {
        "updated": now(),
        "note": ("Chaar history files se bana panel. PCR ka percentile batata hai aaj ka reading "
                 "historically kahan hai - yeh forecast nahi. Max pain ka test weekly close par "
                 "hai, expiry-day close par nahi, aur label wahi kehta hai. OI quadrants OI aur "
                 "price ke badlav se bante hain, direction ka pata nahi dete."),
        "pcr": build_pcr(pcr),
        "maxpain": build_maxpain(mp, weekly_index_closes()),
        "oi": payload_oi,
        "ban": build_ban(ban),
        "delivery": build_delivery((payload_oi or {}).get("rows") or []),
        "oiwalls": build_oi_walls(),
    }
    DOCS.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    kb = OUT.stat().st_size / 1024
    print("  -> %s  %.0f KB" % (OUT, kb))
    for k in ("pcr", "maxpain", "oi"):
        v = payload.get(k)
        print("     %-8s %s" % (k, ("%d rows" % v["count"]) if v else "none"))
    b = payload.get("ban") or {}
    if b.get("fwd5"):
        print("     ban      %d events, 5d median %+.2f%%" % (b["events"], b["fwd5"]["median_pct"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
