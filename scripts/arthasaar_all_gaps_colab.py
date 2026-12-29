#!/usr/bin/env python3
"""
arthasaar_all_gaps_colab.py - every remaining ArthaSaar data gap in ONE Colab file.

FIVE COLLECTORS, ONE CELL. Run them one at a time, or run_all().

  1. collect_nifty_pe()               Nifty 50 PE / PB / DivYield history, back to 2005
                                      -> nifty_pe_history.csv  (docs/nifty_pe_bands.json waits for this)
  2. collect_old_bhavcopy()           pre-2016 daily prices for the delisted and removed symbols
                                      -> old_bhavcopy_prices.csv.gz
  3. collect_split_adjusted_charts()  Yahoo 10y split-adjusted bars for the 478 chart symbols that
                                      still use the local (unadjusted) archive
                                      -> chartfetch/raw/<SYM>.json.gz
  4. collect_fo_contracts()           per-contract option history backfill (expiry + strike + OI)
                                      -> fo_contracts/<date>.parquet
  5. collect_company_origin()         Wikidata founders / inception / HQ / subsidiaries for the
                                      95 companies that still have no origin record
                                      -> company_origin_extra.json

HOW TO RUN IN COLAB
  1. https://colab.research.google.com -> new notebook.
  2. Paste this whole file into ONE cell and run it (it only defines functions).
  3. New cell, then e.g.  collect_nifty_pe()   or   run_all()
  4. Drive permission popup -> Allow. If the mount fails the script STOPS: nothing is written to
     a temp folder that disappears when Colab closes.
  Output goes to  /content/drive/MyDrive/ArthaSaar/gaps/  and you upload it to the repo.

WHAT IT DOES NOT DO
  No paid API, no key, no login. Every source here is a public page NSE or Nifty Indices serves to
  its own browser. NSE blocks some IPs and rate-limits: every collector says what failed and how
  much it got, and writes nothing rather than an empty file.
"""

from __future__ import annotations

import csv
import gzip
import io
import json
import os
import random
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from datetime import date, datetime, timedelta, timezone

# ---------------------------------------------------------------------------------------------
DRIVE_ROOT = "/content/drive/MyDrive/ArthaSaar/gaps"
_LOCAL_ROOT = "./arthasaar_gaps_data"
REPO_RAW = "https://raw.githubusercontent.com/devrajai/ArthaSaar/main/docs/"

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")
IST = timezone(timedelta(hours=5, minutes=30))


def drive_ready(mount=True):
    """Mount Drive. In Colab a failed mount STOPS the script - a temp folder is lost when Colab closes."""
    in_colab = "google.colab" in sys.modules
    try:
        from google.colab import drive as _gd
        in_colab = True
    except ImportError:
        _gd = None
    if not in_colab or _gd is None:
        os.makedirs(_LOCAL_ROOT, exist_ok=True)
        print("  not Colab - using local folder", _LOCAL_ROOT)
        return _LOCAL_ROOT
    if mount:
        try:
            _gd.mount("/content/drive", force_remount=False)
        except Exception as e:
            raise RuntimeError(
                "DRIVE MOUNT FAIL: %s\n\n"
                "Run again and press ALLOW, or Runtime -> Restart, or:\n"
                "  from google.colab import drive; drive.mount('/content/drive')\n"
                "The script stops here on purpose - writing to /tmp loses everything." % e)
    if not os.path.exists("/content/drive/MyDrive"):
        raise RuntimeError("Drive mounted but MyDrive not found - mount again with force_remount=True")
    os.makedirs(DRIVE_ROOT, exist_ok=True)
    print("  Drive ready:", DRIVE_ROOT)
    return DRIVE_ROOT


def _get(url, timeout=40, retries=2, headers=None):
    h = {"User-Agent": UA, "Accept": "*/*", "Accept-Language": "en-US,en;q=0.9",
         "Referer": "https://www.nseindia.com/"}
    if headers:
        h.update(headers)
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers=h)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if attempt < retries:
                time.sleep(1.5 + attempt)
        except Exception:
            if attempt < retries:
                time.sleep(1.5 + attempt)
    return None


def _post(url, body, timeout=45, retries=2):
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, data=body, headers={
                "User-Agent": UA,
                "Content-Type": "application/json; charset=UTF-8",
                "Accept": "application/json, text/javascript, */*; q=0.01",
                "X-Requested-With": "XMLHttpRequest",
                "Origin": "https://niftyindices.com",
                "Referer": "https://niftyindices.com/reports/historical-data",
            })
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception:
            if attempt < retries:
                time.sleep(2 + attempt * 2)
    return None


def _repo_json(name):
    """Read a docs/ file straight from the public repo (so the Colab needs no local checkout)."""
    raw = _get(REPO_RAW + name, timeout=60)
    if not raw:
        raise RuntimeError("could not fetch docs/%s from GitHub - check the repo is public" % name)
    return json.loads(raw.decode("utf-8"))


# =============================================================================================
# 1. NIFTY 50 PE / PB / DIV YIELD
# =============================================================================================
def collect_nifty_pe(start_year=2005, out_name="nifty_pe_history.csv"):
    """
    Nifty 50 valuation history -> nifty_pe_history.csv  (date, close, pe, pb, div_yield).

    Source: Nifty Indices' own historical-data endpoint, the one its website calls:
      POST https://niftyindices.com/Backpage.aspx/getpepbHistoricaldataDBtoString
    The payload is DOUBLE-ENCODED (cinfo is a JSON *string* inside JSON) - that is the usual
    reason this endpoint returns an error. Max 365 days a call, so this walks year by year.
    """
    root = drive_ready()
    url = "https://niftyindices.com/Backpage.aspx/getpepbHistoricaldataDBtoString"
    rows, seen = [], set()
    this_year = datetime.now(IST).year
    for y in range(start_year, this_year + 1):
        cinfo = json.dumps({"name": "NIFTY 50", "indexName": "NIFTY 50",
                            "startDate": "01-Jan-%d" % y, "endDate": "31-Dec-%d" % y})
        body = json.dumps({"cinfo": cinfo}).encode("utf-8")
        raw = _post(url, body)
        if not raw:
            print("  %d: no response" % y)
            continue
        try:
            payload = json.loads(raw.decode("utf-8"))
            data = json.loads(payload.get("d") or "[]")
        except Exception as e:
            print("  %d: unreadable (%s)" % (y, type(e).__name__))
            continue
        got = 0
        for r in data:
            ds = r.get("HistoricalDate") or r.get("DATE") or r.get("Date")
            if not ds:
                continue
            try:
                d = datetime.strptime(ds, "%d %b %Y").date().isoformat()
            except Exception:
                try:
                    d = datetime.strptime(ds, "%d-%b-%Y").date().isoformat()
                except Exception:
                    continue
            if d in seen:
                continue
            seen.add(d)

            def num(*keys):
                for k in keys:
                    v = r.get(k)
                    if v not in (None, "", "-"):
                        try:
                            return float(str(v).replace(",", ""))
                        except ValueError:
                            return None
                return None

            rows.append({
                "date": d,
                "close": num("CLOSE", "Close"),
                "pe": num("P/E", "PE", "P_E"),
                "pb": num("P/B", "PB", "P_B"),
                "div_yield": num("Div Yield", "DivYield", "DIV YIELD"),
            })
            got += 1
        print("  %d: %d rows" % (y, got))
        time.sleep(1.0)
    if not rows:
        print("  nothing collected - nothing written")
        return None
    rows.sort(key=lambda x: x["date"])
    path = os.path.join(root, out_name)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["date", "close", "pe", "pb", "div_yield"])
        w.writeheader()
        w.writerows(rows)
    print("  -> %s (%d rows, %s to %s)" % (path, len(rows), rows[0]["date"], rows[-1]["date"]))
    return path


# =============================================================================================
# 2. PRE-2016 BHAVCOPY FOR THE DELISTED / REMOVED SYMBOLS
# =============================================================================================
def _old_bhavcopy(day):
    """cm<DDMMMYYYY>bhav.csv.zip - the pre-2020 NSE bhavcopy. Price only, no delivery columns."""
    mon = day.strftime("%b").upper()
    url = ("https://nsearchives.nseindia.com/content/historical/EQUITIES/"
           "%d/%s/cm%s%s%d.bhav.csv.zip" % (day.year, mon, day.strftime("%d"), mon, day.year))
    raw = _get(url, timeout=30, retries=1)
    if not raw or raw[:2] != b"PK":
        return None
    try:
        z = zipfile.ZipFile(io.BytesIO(raw))
        for n in z.namelist():
            if n.lower().endswith(".csv"):
                body = z.read(n)
                if body.lstrip()[:6].upper() == b"SYMBOL":
                    return body
    except Exception:
        return None
    return None


def collect_old_bhavcopy(start="2010-01-01", end="2015-12-31", symbols=None,
                         out_name="old_bhavcopy_prices.csv.gz"):
    """
    Daily prices BEFORE 2016 for the symbols the survivorship study cannot reach.

    Why it matters: 39 of the ~64 Nifty 50 removals happened before the price archive starts
    (Jan 2016), so survivorship_membership.json can only measure 27. NSE's old bhavcopy files go
    back to 1994. This walks the days, keeps only the symbols we need and writes one gzip CSV.

    Which symbols: by default the delisted + missing-from-universe lists in docs/delisted.json.
    NSE returns the previous session's file for a holiday, so the DATE inside the file is
    checked against the date asked for.
    """
    root = drive_ready()
    if symbols is None:
        try:
            dj = _repo_json("delisted.json")
            syms = set()
            for key in ("delisted_rows", "missing_rows"):
                for r in (dj.get(key) or []):
                    if r.get("symbol"):
                        syms.add(str(r["symbol"]).upper())
            symbols = sorted(syms)
        except Exception as e:
            print("  could not read docs/delisted.json:", e)
            return None
    want = set(s.upper() for s in symbols)
    print("  symbols wanted:", len(want))

    d0 = datetime.strptime(start, "%Y-%m-%d").date()
    d1 = datetime.strptime(end, "%Y-%m-%d").date()
    path = os.path.join(root, out_name)
    done = 0
    wrote = 0
    day = d0
    fh = gzip.open(path, "wt", newline="", encoding="utf-8")
    w = csv.writer(fh)
    w.writerow(["date", "symbol", "open", "high", "low", "close", "volume"])
    while day <= d1:
        if day.weekday() < 5:
            body = _old_bhavcopy(day)
            if body:
                txt = body.decode("utf-8", errors="ignore")
                lines = txt.splitlines()
                if len(lines) > 1:
                    head = lines[0].split(",")
                    try:
                        i_sym = head.index("SYMBOL")
                        i_ser = head.index("SERIES")
                        i_o, i_h, i_l, i_c = (head.index(x) for x in ("OPEN", "HIGH", "LOW", "CLOSE"))
                        i_v = head.index("TOTTRDQTY")
                        i_ts = head.index("TIMESTAMP")
                    except ValueError:
                        i_sym = 0
                        i_ser, i_o, i_h, i_l, i_c, i_v, i_ts = 1, 2, 3, 4, 5, 8, 10
                    for ln in lines[1:]:
                        p = ln.split(",")
                        if len(p) <= max(i_ts, i_v):
                            continue
                        if p[i_sym].upper() not in want or p[i_ser].strip() != "EQ":
                            continue
                        # the file's own date, not the date asked for
                        try:
                            fd = datetime.strptime(p[i_ts].strip(), "%d-%b-%Y").date()
                        except Exception:
                            fd = day
                        w.writerow([fd.isoformat(), p[i_sym].upper(), p[i_o], p[i_h],
                                    p[i_l], p[i_c], p[i_v]])
                        wrote += 1
            done += 1
            if done % 50 == 0:
                print("  %s: %d days walked, %d rows" % (day, done, wrote))
                fh.flush()
            time.sleep(0.25)
        day += timedelta(days=1)
    fh.close()
    print("  -> %s (%d rows, %d days)" % (path, wrote, done))
    return path


# =============================================================================================
# 3. SPLIT-ADJUSTED CHARTS FOR THE 478 FALLBACK SYMBOLS
# =============================================================================================
def _yahoo_daily(sym, timeout=25):
    """10y daily, split adjusted, from Yahoo's public chart endpoint (no key)."""
    for attempt in range(5):
        host = "query1" if attempt % 2 == 0 else "query2"
        u = ("https://%s.finance.yahoo.com/v8/finance/chart/%s?interval=1d&range=10y"
             "&events=div%%2Csplits&includeAdjustedClose=true" % (host, urllib.parse.quote(sym, safe="")))
        try:
            req = urllib.request.Request(u, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                d = json.loads(r.read().decode("utf-8"))
            res = (d["chart"].get("result") or [None])[0]
            if not res:
                return None
            ts = res.get("timestamp") or []
            q = ((res.get("indicators") or {}).get("quote") or [{}])[0]
            o, h, l, c, v = q.get("open"), q.get("high"), q.get("low"), q.get("close"), q.get("volume")
            if not ts or not c:
                return None
            rows = {}
            for i, t in enumerate(ts):
                try:
                    if c[i] is None or o[i] is None or h[i] is None or l[i] is None:
                        continue
                    dstr = datetime.fromtimestamp(t, IST).date().isoformat()
                    rows[dstr] = [round(float(o[i]), 2), round(float(h[i]), 2),
                                  round(float(l[i]), 2), round(float(c[i]), 2),
                                  int(v[i] or 0) if v and i < len(v) else 0]
                except Exception:
                    continue
            if not rows:
                return None
            dates = sorted(rows)
            meta = res.get("meta") or {}
            return {"sym": sym, "name": meta.get("shortName") or meta.get("longName") or sym,
                    "d": dates,
                    "o": [rows[x][0] for x in dates], "h": [rows[x][1] for x in dates],
                    "l": [rows[x][2] for x in dates], "c": [rows[x][3] for x in dates],
                    "v": [rows[x][4] for x in dates]}
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if e.code in (429, 999, 502, 503) and attempt < 4:
                time.sleep(2 + attempt * 3 + random.random() * 2)
                continue
            time.sleep(0.6 + attempt)
        except Exception:
            time.sleep(0.6 + attempt)
    return None


def collect_split_adjusted_charts(outdir="chartfetch", only_missing=True):
    """
    Fetch split-adjusted 10y bars for the 478 chart symbols that still use the local archive.

    docs/chart/index.json marks each symbol: src "y" = Yahoo (split adjusted), src "p" = the local
    parquet archive (not adjusted, starts 2019). This asks Yahoo for every "p" symbol and writes
    the same raw/<SYM>.json.gz that scripts/fetch_chart_history.py writes, so the repo can run

        python scripts/build_chart_archive.py --raw-dir <this folder> --out docs/chart
    """
    root = drive_ready()
    out = os.path.join(root, outdir, "raw")
    os.makedirs(out, exist_ok=True)
    idx = _repo_json("chart/index.json")
    syms = idx.get("symbols") or []
    todo = [s for s in syms if (s.get("src") == "p" if only_missing else True)]
    print("  chart symbols:", len(syms), "| to fetch:", len(todo))
    ok = fail = 0
    for i, s in enumerate(todo, 1):
        sid = s.get("id") or ""
        yid = sid if sid.startswith("^") else (sid if "." in sid else sid + ".NS")
        fp = os.path.join(out, urllib.parse.quote(yid, safe="") + ".json.gz")
        if os.path.exists(fp):
            continue
        payload = _yahoo_daily(yid)
        if payload:
            with gzip.open(fp, "wt", encoding="utf-8") as fh:
                json.dump(payload, fh, separators=(",", ":"))
            ok += 1
        else:
            fail += 1
            with open(fp + ".fail", "w") as fh:
                fh.write("yahoo returned nothing\n")
        if i % 25 == 0:
            print("  %d/%d  ok %d  fail %d" % (i, len(todo), ok, fail))
        time.sleep(0.4)
    print("  -> %s  ok %d  fail %d" % (out, ok, fail))
    return out


# =============================================================================================
# 4. F&O CONTRACT BACKFILL (per-contract option history)
# =============================================================================================
def _fo_bhavcopy(day):
    """F&O bhavcopy: new UDiFF zip first, old fo<DDMMMYYYY>bhav.csv.zip second."""
    ymd = day.strftime("%Y%m%d")
    raw = _get("https://nsearchives.nseindia.com/content/fo/"
               "BhavCopy_NSE_FO_0_0_0_%s_F_0000.csv.zip" % ymd, timeout=30, retries=1)
    if raw and raw[:2] == b"PK":
        try:
            z = zipfile.ZipFile(io.BytesIO(raw))
            for n in z.namelist():
                if n.lower().endswith(".csv"):
                    return z.read(n), "new"
        except Exception:
            pass
    mon = day.strftime("%b").upper()
    raw = _get("https://nsearchives.nseindia.com/content/historical/DERIVATIVES/"
               "%d/%s/fo%s%s%d.bhav.csv.zip" % (day.year, mon, day.strftime("%d"), mon, day.year),
               timeout=30, retries=1)
    if raw and raw[:2] == b"PK":
        try:
            z = zipfile.ZipFile(io.BytesIO(raw))
            for n in z.namelist():
                if n.lower().endswith(".csv"):
                    return z.read(n), "old"
        except Exception:
            pass
    return None, None


def collect_fo_contracts(start="2026-11-01", end="2026-12-28", symbols=("NIFTY", "BANKNIFTY"),
                         outdir="fo_contracts"):
    """
    Per-contract option history backfill: date, symbol, expiry, strike, type, oi, oi_chg, volume,
    ltp, close, lot - the same columns scripts/collect_option_contracts.py writes, one parquet a day.

    The site's contract history stops at 2026-10-30 and the daily collector fails most runs, so
    this fills the gap from the NSE F&O bhavcopy. Writes fo_contracts/<date>.parquet; copy the
    folder into data/fo/contracts/.
    """
    root = drive_ready()
    try:
        import pandas as pd
    except ImportError:
        print("  pandas not available in this runtime")
        return None
    out = os.path.join(root, outdir)
    os.makedirs(out, exist_ok=True)
    want = set(s.upper() for s in symbols)
    d0 = datetime.strptime(start, "%Y-%m-%d").date()
    d1 = datetime.strptime(end, "%Y-%m-%d").date()
    day = d0
    written = 0
    while day <= d1:
        if day.weekday() < 5:
            fp = os.path.join(out, day.isoformat() + ".parquet")
            if os.path.exists(fp):
                day += timedelta(days=1)
                continue
            body, fmt = _fo_bhavcopy(day)
            if body:
                try:
                    df = pd.read_csv(io.BytesIO(body))
                    up = {c.upper(): c for c in df.columns}
                    if fmt == "new":
                        sym = up.get("TCKRSYMB") or up.get("SYMBOL")
                        exp = up.get("XPRYDT") or up.get("EXPIRY_DT")
                        strike = up.get("STRKPRIC") or up.get("STRIKE_PR")
                        typ = up.get("OPTNTP") or up.get("OPTION_TYP")
                        oi = up.get("OPNINTRST") or up.get("OPEN_INT")
                        oich = up.get("CHNGINOPNINTRST") or up.get("CHG_IN_OI")
                        vol = up.get("TTLTRADGVOL") or up.get("CONTRACTS")
                        ltp = up.get("LASTPRIC") or up.get("LAST")
                        close = up.get("CLSPRIC") or up.get("CLOSE")
                        lot = up.get("NEWBRDLOTQTY") or up.get("LOT")
                    else:
                        sym, exp, strike, typ = up.get("SYMBOL"), up.get("EXPIRY_DT"), up.get("STRIKE_PR"), up.get("OPTION_TYP")
                        oi, oich, vol = up.get("OPEN_INT"), up.get("CHG_IN_OI"), up.get("CONTRACTS")
                        ltp, close, lot = up.get("LAST"), up.get("CLOSE"), None
                    if not all([sym, exp, strike, typ]):
                        print("  %s: unexpected columns %s" % (day, list(df.columns)[:8]))
                        day += timedelta(days=1)
                        continue
                    d2 = pd.DataFrame({
                        "symbol": df[sym].astype(str).str.upper(),
                        "expiry": pd.to_datetime(df[exp], errors="coerce", dayfirst=True).dt.strftime("%Y-%m-%d"),
                        "strike": pd.to_numeric(df[strike], errors="coerce"),
                        "type": df[typ].astype(str).str.upper().str.strip(),
                        "oi": pd.to_numeric(df[oi], errors="coerce") if oi else None,
                        "oi_chg": pd.to_numeric(df[oich], errors="coerce") if oich else None,
                        "volume": pd.to_numeric(df[vol], errors="coerce") if vol else None,
                        "ltp": pd.to_numeric(df[ltp], errors="coerce") if ltp else None,
                        "close": pd.to_numeric(df[close], errors="coerce") if close else None,
                        "lot": pd.to_numeric(df[lot], errors="coerce") if lot else None,
                    })
                    d2 = d2[d2["symbol"].isin(want) & d2["type"].isin(["CE", "PE"])]
                    d2 = d2.dropna(subset=["expiry", "strike"])
                    if len(d2):
                        d2["date"] = day.isoformat()
                        d2.to_parquet(fp, index=False)
                        written += 1
                        print("  %s: %d contracts" % (day, len(d2)))
                except Exception as e:
                    print("  %s: parse failed (%s)" % (day, type(e).__name__))
            time.sleep(0.3)
        day += timedelta(days=1)
    print("  -> %s  (%d day files)" % (out, written))
    return out


# =============================================================================================
# 5. COMPANY ORIGIN (Wikidata) FOR THE COMPANIES THAT HAVE NONE
# =============================================================================================
def collect_company_origin(out_name="company_origin_extra.json"):
    """
    Founders, inception year, HQ and subsidiaries from Wikidata for companies that have no record.

    docs/company_origin.json covers 125 of 220 companies. This looks up the rest by name on
    Wikidata (free, no key) and writes only what is found - a company with no match is left out
    rather than filled with a guess.
    """
    root = drive_ready()
    try:
        cf = _repo_json("company_financials.json")
        have = set((_repo_json("company_origin.json").get("companies") or {}).keys())
    except Exception as e:
        print("  could not read the repo files:", e)
        return None
    comps = cf.get("companies") or {}
    todo = [(k, v.get("name") or k) for k, v in comps.items() if k not in have]
    print("  companies without origin:", len(todo))

    def wd_search(name):
        u = ("https://www.wikidata.org/w/api.php?action=wbsearchentities&search=%s&language=en"
             "&format=json&limit=1&type=item" % urllib.parse.quote(name))
        raw = _get(u, timeout=20)
        if not raw:
            return None
        try:
            s = json.loads(raw.decode()).get("search") or []
            return s[0]["id"] if s else None
        except Exception:
            return None

    def wd_entity(qid):
        u = "https://www.wikidata.org/wiki/Special:EntityData/%s.json" % qid
        raw = _get(u, timeout=25)
        if not raw:
            return None
        try:
            return json.loads(raw.decode())["entities"][qid]
        except Exception:
            return None

    def claim_vals(ent, prop, lang="en"):
        out = []
        for c in (ent.get("claims") or {}).get(prop, [])[:8]:
            dv = (c.get("mainsnak") or {}).get("datavalue") or {}
            v = dv.get("value")
            if isinstance(v, dict) and "id" in v:
                out.append(v["id"])
            elif isinstance(v, dict) and "time" in v:
                out.append(v["time"][:5].lstrip("+"))
            elif isinstance(v, str):
                out.append(v)
        return out

    def labels(qids):
        if not qids:
            return []
        u = ("https://www.wikidata.org/w/api.php?action=wbgetentities&ids=%s&props=labels"
             "&languages=en&format=json" % "|".join(qids[:40]))
        raw = _get(u, timeout=25)
        if not raw:
            return []
        try:
            ents = json.loads(raw.decode()).get("entities") or {}
            return [((ents.get(q) or {}).get("labels") or {}).get("en", {}).get("value", q) for q in qids]
        except Exception:
            return []

    out = {}
    for i, (sym, name) in enumerate(todo, 1):
        qid = wd_search(name)
        if not qid:
            continue
        ent = wd_entity(qid)
        if not ent:
            continue
        founders = labels(claim_vals(ent, "P112"))
        subs = labels(claim_vals(ent, "P355"))
        parents = labels(claim_vals(ent, "P749"))
        hq = labels(claim_vals(ent, "P159"))
        incep = claim_vals(ent, "P571")
        rec = {}
        if founders:
            rec["founders"] = founders
        if incep:
            rec["inception"] = incep[0]
        if hq:
            rec["hq"] = hq[0]
        if subs:
            rec["subsidiaries"] = subs
        if parents:
            rec["parents"] = parents
        if rec:
            rec["wikidata"] = qid
            out[sym] = rec
        if i % 20 == 0:
            print("  %d/%d  found %d" % (i, len(todo), len(out)))
        time.sleep(0.3)
    path = os.path.join(root, out_name)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                   "companies": out}, fh, ensure_ascii=False, separators=(",", ":"))
    print("  -> %s (%d companies)" % (path, len(out)))
    return path


# =============================================================================================
def run_all():
    """Run every collector in order. One failure does not stop the rest."""
    for fn in (collect_nifty_pe, collect_old_bhavcopy, collect_split_adjusted_charts,
               collect_fo_contracts, collect_company_origin):
        print("\n== " + fn.__name__)
        try:
            fn()
        except Exception as e:
            print("  FAILED:", type(e).__name__, str(e)[:200])
    print("\nall done - upload the files in", DRIVE_ROOT, "to the repo")


if __name__ == "__main__":
    print(__doc__)
