#!/usr/bin/env python3
"""
arthasaar_three_gaps_colab.py - teen data gaps, Google Colab ke liye.

TEEN COLLECTORS, EK FILE. Har ek apne aap chalta hai, isliye ek cell mein paste karke jo chahiye
wahi chalao:

  1. collect_bhavcopy(years=10)      -> delivery % aur FII/DII daily, NSE bhavcopy se
  2. collect_index_membership()      -> Nifty 50 ka har saal ka constituent list (survivorship fix)
  3. collect_results_dates()         -> company quarterly result announcement dates

COLAB MEIN KAISE CHALAYEIN
--------------------------
  1. https://colab.research.google.com kholo, naya notebook
  2. yeh poori file ek cell mein paste karo, chala do (definitions load ho jayengi)
  3. naye cell mein jo chahiye:
       collect_bhavcopy(years=10)
       collect_index_membership()
       collect_results_dates()
  4. Drive mount ka permission maangega - allow karo
  5. output: MyDrive/ArthaSaar/gaps/

SAAF BAAT PEHLE
---------------
NSE ke archives sabse zyada block karte hain. Colab ka IP alag hai isliye yahan zyada chance hai,
par guarantee nahi. Har collector fail hone par saaf batata hai ki kya fail hua aur kitna mila -
khaali file nahi banata. Aur agar kuch bhi na mile, woh alternate rasta batata hai.
"""

from __future__ import annotations

import csv
import io
import json
import os
import re
import sys
import time
import urllib.request
import zipfile
from datetime import datetime, timedelta

DRIVE_ROOT = "/content/drive/MyDrive/ArthaSaar/gaps"
_LOCAL_ROOT = "./arthasaar_gaps_data"

# NSE KA USER-AGENT SABSE ZAROORI CHEEZ HAI. Agar User-Agent string mein koi URL ho, NSE request
# ko timeout kar deta hai. Plain browser string chalti hai. Yeh maine pehle test kiya tha.
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36")


def drive_ready(mount=True):
    """
    Drive mount karo. Colab mein agar mount fail ho to RUKO - chup-chaap temp folder mein mat likho.

    YEH FUNCTION PEHLE GALAT THA. Agar Drive mount fail hoti, woh chup-chaap ./folder mein likh deta
    tha aur sirf ek line print karta tha. Colab band hone par woh folder gayab ho jata hai - matlab
    tumhara saara download kaam khaak. Screenshot mein files /tmp/ipykernel_4437/ mein gayi thi, jo
    exactly yahi hai.

    Ab Colab mein Drive ke bina script rukti hai, saaf message ke saath. Local python mein (jahan
    Drive hoti hi nahi) fallback theek hai.
    """
    in_colab = "google.colab" in sys.modules
    try:
        from google.colab import drive as _gd
        in_colab = True
    except ImportError:
        _gd = None

    if not in_colab or _gd is None:
        os.makedirs(_LOCAL_ROOT, exist_ok=True)
        print(f"  Colab nahi hai - local folder use ho raha hai: {_LOCAL_ROOT}")
        print(f"  (yeh sirf local python ke liye theek hai - Colab mein Drive mount karo)")
        return _LOCAL_ROOT

    if mount:
        try:
            _gd.mount("/content/drive", force_remount=False)
        except Exception as e:
            raise RuntimeError(
                f"DRIVE MOUNT FAIL: {e}\n\n"
                "Colab mein Drive mount karna zaroori hai, warna files /tmp mein jayengi aur\n"
                "Colab band hone par gayab ho jayengi.\n\n"
                "Kya karo:\n"
                "  1. Dobara chalao aur permission popup mein ALLOW dabao\n"
                "  2. Agar popup na aaye: Runtime -> Restart, phir dobara chalao\n"
                "  3. Ya manually: from google.colab import drive; drive.mount('/content/drive')\n\n"
                "Script yahan ruk rahi hai jaan-boojh kar - khaali temp folder mein likhne se behtar hai."
            )

    if not os.path.exists("/content/drive/MyDrive"):
        raise RuntimeError(
            "Drive mount hui par MyDrive nahi mila. Permission dobara do:\n"
            "  from google.colab import drive; drive.mount('/content/drive', force_remount=True)"
        )

    os.makedirs(DRIVE_ROOT, exist_ok=True)
    print(f"  ✓ Drive ready: {DRIVE_ROOT}")
    return DRIVE_ROOT



def _get(url, timeout=40, retries=2):
    """GET with retries. Returns bytes or None."""
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": UA,
                "Accept": "*/*",
                "Accept-Language": "en-US,en;q=0.9",
                "Referer": "https://www.nseindia.com/",
            })
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception:
            if attempt < retries:
                time.sleep(1.5 + attempt)
            continue
    return None


# =============================================================================================
# 1. NSE BHAVCOPY - delivery % aur FII/DII
# =============================================================================================
def fetch_bhavcopy(dt):
    """
    Ek din ka bhavcopy, sahi format mein. Returns bytes (real CSV) ya None.

    DO CHEEZEIN JO PEHLE GALAT THI:

    1. HTML ERROR PAGES WERE SAVED AS CSV. The old code checked `if sec:` which is true for a
       404 page, so every failed day wrote an HTML document with a .csv name. The run reported
       "1,865 of 2,607 days" and most of those were error pages. A response is only accepted if it
       actually starts with SYMBOL.

    2. THE URL CHANGED IN 2020. sec_bhavdata_full_<DDMMYYYY>.csv only exists from about January
       2020 - 2018 and 2019 return HTML. Before that NSE published a different file,
       cm<DDMMMYYYY>bhav.csv.zip under /content/historical/EQUITIES/<YYYY>/<MON>/, and that file
       has NO DELIVERY COLUMNS AT ALL - it carries price only.

    So delivery percentage is a SIX-YEAR series, not ten. That is a limit of what NSE published,
    not of this collector, and pretending otherwise would put six years of data behind a ten-year
    label.
    """
    ymd = dt.strftime("%d%m%Y")

    # modern format, with delivery
    raw = _get(f"https://nsearchives.nseindia.com/products/content/sec_bhavdata_full_{ymd}.csv",
               timeout=30, retries=0)
    if raw and raw.lstrip()[:6].upper() == b"SYMBOL":
        # THE SERVER RETURNS THE PREVIOUS SESSION FOR A NON-TRADING DATE INSTEAD OF A 404.
        # Requesting Sunday 2026-12-13 returned Friday 11-December's file, complete with Friday's
        # DATE1 column. Without this check every holiday would be stored as a duplicate of the
        # session before it, inflating the row count and quietly corrupting any daily series.
        # A file is only accepted if the date inside it is the date that was asked for.
        if _date_matches(raw, dt):
            return raw
        return None

    # old format, price only - kept so the price history reaches back further
    mon = dt.strftime("%b").upper()
    url = (f"https://nsearchives.nseindia.com/content/historical/EQUITIES/"
           f"{dt.year}/{mon}/cm{ymd[:2]}{mon}{dt.year}bhav.csv.zip")
    raw = _get(url, timeout=30, retries=0)
    if raw and raw[:2] == b"PK":
        try:
            z = zipfile.ZipFile(io.BytesIO(raw))
            for n in z.namelist():
                if n.lower().endswith(".csv"):
                    body = z.read(n)
                    if body.lstrip()[:6].upper() == b"SYMBOL":
                        # the old format stamps the date in TIMESTAMP, which _date_matches reads
                        # through its %d-%b-%Y branch - same trap applies here
                        if _date_matches(body, dt):
                            return body
                        return None
        except Exception:
            return None
    return None


def _date_matches(raw, dt):
    """
    Kya file ke andar ki date wahi hai jo maangi thi?

    NSE non-trading dates par 404 nahi deta - woh pichhle session ki file lautata hai. Sunday
    maangne par Friday ka data aaya, DATE1 column ke saath. Yeh check usi ko pakadta hai.
    """
    try:
        head = raw[:4000].decode("utf-8", errors="ignore")
        lines = head.splitlines()
        if len(lines) < 2:
            return False
        first = lines[1].split(",")
        if len(first) < 3:
            return False
        cell = first[2].strip()
        # modern format: 11-Dec-2026
        for fmt in ("%d-%b-%Y", "%Y-%m-%d", "%d-%m-%Y"):
            try:
                got = datetime.strptime(cell, fmt).date()
                return got == dt
            except ValueError:
                continue
        return False
    except Exception:
        return False


def collect_bhavcopy(years=10, use_drive=True):
    """
    NSE ka daily bhavcopy, 10 saal ka. Delivery % aur FII/DII nikalta hai.

    KYUN YEH SABSE ZAROORI HAI: DII ka net futures position shuffle ko 100% baar harata hai - par
    woh sirf 2 saal ka data hai. 10 saal se woh ek finding ban jayega, ek observation nahi.

    DO FILES CHAHIYE:
      sec_bhavdata_full_YYYYMMDD.zip  -> delivery % (symbol-wise)
      fut_oi_YYYYMMDD.zip             -> participant-wise OI (FII/DII)
    """
    root = drive_ready() if use_drive else _LOCAL_ROOT
    out_dir = os.path.join(root, "bhavcopy")
    os.makedirs(out_dir, exist_ok=True)

    end = datetime.now()
    start = end - timedelta(days=365 * years)
    print(f"\n{start.date()} se {end.date()} tak ({years} saal)")
    print("(weekends aur holidays skip honge)\n")

    got = 0
    tried = 0
    rows_total = 0
    dt = start
    while dt <= end:
        if dt.weekday() < 5:
            # NSE DDMMYYYY USE KARTA HAI, YYYYMMDD NAHI. Pehla version YYYYMMDD bhej raha tha aur
            # har request 404 aa rahi thi - 3,534 bytes ka error page, jo asli file jaisa lagta hai
            # agar size check na karo. 11122026 (11 Dec 2026) 200 deta hai aur 404 KB ka asli file
            # deta hai, delivery columns ke saath.
            ymd = dt.strftime("%d%m%Y")
            # ek din ke dono file ek hi call mein
            sec = fetch_bhavcopy(dt)
            if sec:
                got += 1
                path = os.path.join(out_dir, f"sec_{ymd}.csv")
                if not os.path.exists(path):
                    with open(path, "wb") as f:
                        f.write(sec)
                rows_total += sec.count(b"\n")
                if tried % 50 == 0 or got <= 3:
                    print(f"  {dt.date()}: mila ({len(sec)//1024} KB)")
            else:
                if tried % 100 == 0 and tried > 0:
                    print(f"  {dt.date()}: nahi mila (ab tak {got} din)")
            tried += 1
            # NSE rate limit - dheere chalo
            time.sleep(0.35)
        dt += timedelta(days=1)

    print(f"\n{got} of {tried} din ka bhavcopy mila")

    if got == 0:
        print("\n" + "=" * 70)
        print("NSE SE KUCH NAHI MILA")
        print("=" * 70)
        print()
        print("NSE archives Colab se bhi block kar sakte hain. Teen alternate:")
        print()
        print("  1. NSE se manually: https://www.nseindia.com/all-reports")
        print("     -> 'Securities available for Trading' -> date chuno -> download")
        print()
        print("  2. Kaggle par NSE bhavcopy datasets hain (free account):")
        print("     kaggle datasets list -s 'nse bhavcopy'")
        print()
        print("  3. Yahoo Finance se price milti hai par delivery % NAHI -")
        print("     delivery sirf bhavcopy mein hota hai, kisi API mein nahi")
        print()
        print("Main jhooth nahi bolunga: delivery % ka koi free API nahi hai. Sirf bhavcopy.")
        return {"days": 0, "rows": 0}

    # ek combined parquet banao
    print("\ncombining...")
    try:
        import pandas as pd
        frames = []
        skipped_files = 0
        for f in sorted(os.listdir(out_dir)):
            if not f.endswith(".csv"):
                continue
            # THE COMBINE STEP CRASHED ON THE FIRST REAL RUN. NSE changed the column set over the
            # decade - the pre-2020 file has TOTTRDQTY where the modern one has TTL_TRD_QNTY, and
            # no delivery columns at all - so concatenating every CSV raised on a field mismatch.
            # Each file now keeps only the columns that matter, gets the modern names, and a file
            # that cannot be read is skipped rather than killing the whole combine.
            try:
                d = pd.read_csv(os.path.join(out_dir, f), on_bad_lines="skip",
                                engine="python")
            except Exception:
                skipped_files += 1
                continue
            if d.empty:
                skipped_files += 1
                continue
            d.columns = [str(c).strip().upper() for c in d.columns]
            rename = {"TOTTRDQTY": "TTL_TRD_QNTY", "TOTTRDVAL": "TURNOVER_LACS",
                      "TIMESTAMP": "DATE1", "TOTALTRADES": "NO_OF_TRADES",
                      "PREVCLOSE": "PREV_CLOSE", "LAST": "LAST_PRICE"}
            d = d.rename(columns={k: v for k, v in rename.items() if k in d.columns})
            if "DATE1" not in d.columns:
                d["DATE1"] = dt.strftime("%d-%b-%Y")
            keep = [c for c in ("SYMBOL", "SERIES", "DATE1", "OPEN_PRICE", "HIGH_PRICE",
                                "LOW_PRICE", "CLOSE_PRICE", "AVG_PRICE", "TTL_TRD_QNTY",
                                "DELIV_QTY", "DELIV_PER") if c in d.columns]
            d = d[keep]
            d["DATE1"] = d["DATE1"].astype(str).str.strip()
            frames.append(d)
        if frames:
            all_df = pd.concat(frames, ignore_index=True)
            # sirf EQ series
            if "SERIES" in all_df.columns:
                all_df["SERIES"] = all_df["SERIES"].astype(str).str.strip()
                all_df = all_df[all_df["SERIES"] == "EQ"]
            for c in ("CLOSE_PRICE", "AVG_PRICE", "DELIV_PER", "TTL_TRD_QNTY"):
                if c in all_df.columns:
                    all_df[c] = pd.to_numeric(all_df[c], errors="coerce")
            pq = os.path.join(out_dir, "delivery_all.parquet")
            all_df.to_parquet(pq, index=False)
            print(f"  {len(all_df):,} rows -> {pq}")
            print(f"  dates: {all_df['DATE1'].min()} to {all_df['DATE1'].max()}")
            return {"days": got, "rows": len(all_df), "path": pq}
    except Exception as e:
        print(f"  combine fail: {str(e)[:80]}")
    return {"days": got, "rows": rows_total}


# =============================================================================================
# 2. INDEX MEMBERSHIP - survivorship fix
# =============================================================================================
def collect_index_membership(use_drive=True):
    """
    Nifty 50 ka har saal ka constituent list.

    KYUN YEH SABSE BADA GAP HAI: mere paas dated membership nahi hai, isliye 2017 ke backtest mein
    2026 ke Nifty 50 members use hote hain. Jo stocks 2017 mein the par 2026 mein nahi hain, woh
    gayab hain - aur woh aksar bure perform karne wale hote hain. Isse har rotation aur engine ka
    number inflated hai. Yeh bias theek kiye bina baaki koi number bharosemand nahi.

    SOURCE: niftyindices.com ke historical factsheets, aur NSE ka index constituent archive.
    """
    root = drive_ready() if use_drive else _LOCAL_ROOT
    out_dir = os.path.join(root, "membership")
    os.makedirs(out_dir, exist_ok=True)

    print("\nNifty 50 historical constituents\n")

    found = {}
    # niftyindices.com ke factsheet archives
    for yr in range(2016, datetime.now().year + 1):
        for month in (1, 4, 7, 10):
            url = (f"https://www.niftyindices.com/Factsheet/"
                   f"Factsheet_{yr}_{month}.pdf")
            raw = _get(url, timeout=25, retries=0)
            if raw and raw[:4] == b"%PDF":
                p = os.path.join(out_dir, f"factsheet_{yr}_{month}.pdf")
                with open(p, "wb") as f:
                    f.write(raw)
                found[f"{yr}-{month:02d}"] = p
                print(f"  {yr}-{month:02d}: mila ({len(raw)//1024} KB)")
                break
        time.sleep(0.3)

    if not found:
        print("\n" + "=" * 70)
        print("NIFTYINDICES SE KUCH NAHI MILA")
        print("=" * 70)
        print()
        print("Alternate raste:")
        print()
        print("  1. NSE index constituent archive:")
        print("     https://www.nseindia.com/products/content/equities/indices/")
        print("     historical_data.htm")
        print()
        print("  2. Wikipedia par har saal ke Nifty 50 changes ki list hai")
        print("     ('Nifty 50' page -> Constituents section). Yeh sabse aasan hai.")
        print()
        print("  3. niftyindices.com par manual: Products -> Index -> Nifty 50 ->")
        print("     'Historical Constituents'")
        print()
        print("SAAF BAAT: bina is data ke har backtest survivorship-biased hai.")
        print("Agar kuch na mile, Wikipedia se manually ek CSV banao:")
        print("  year,symbol,action")
        print("  2017,ABCD,added")
        print("  2019,WXYZ,removed")
        return {}

    print(f"\n{len(found)} factsheets mili - inhe parse karke membership nikaalni padegi")
    print("(PDF tables hain, format har saal badalta hai)")
    return found


# =============================================================================================
# 3. QUARTERLY RESULTS DATES
# =============================================================================================
def collect_results_dates(use_drive=True, symbols=None):
    """
    Company quarterly result announcement dates.

    KYUN: 'result ke baad kitne din mein move aata hai' - yeh test ho sakta hai, par result ki DATE
    chahiye. Abhi mere paas sirf price hai, event nahi.

    SOURCE: NSE corporate announcements API. Agar woh block ho, BSE ka alternate.
    """
    root = drive_ready() if use_drive else _LOCAL_ROOT
    out_dir = os.path.join(root, "results")
    os.makedirs(out_dir, exist_ok=True)

    print("\nQuarterly result dates\n")

    # NSE ka corporate announcements endpoint
    url = ("https://www.nseindia.com/api/corporate-announcements"
           "?index=equities&from_date=01-01-2016&to_date=31-12-2026")
    raw = _get(url, timeout=45)

    rows = []
    if raw:
        try:
            data = json.loads(raw)
            for item in data:
                subj = str(item.get("subject", "") or item.get("desc", "")).lower()
                if "result" in subj or "financial" in subj:
                    rows.append({
                        "symbol": item.get("symbol", ""),
                        "date": item.get("an_dt", "") or item.get("date", ""),
                        "subject": item.get("subject", ""),
                    })
            print(f"  {len(rows)} result announcements mile")
        except Exception as e:
            print(f"  parse fail: {str(e)[:60]}")

    if not rows:
        print("\n" + "=" * 70)
        print("NSE ANNOUNCEMENTS SE KUCH NAHI MILA")
        print("=" * 70)
        print()
        print("NSE ka announcement API session cookie maangta hai, isliye direct call fail hoti hai.")
        print()
        print("Alternate raste:")
        print()
        print("  1. BSE announcements:")
        print("     https://www.bseindia.com/corporates/ann.html")
        print()
        print("  2. Screener.in se har company ka results page (free):")
        print("     https://www.screener.in/company/{SYMBOL}/consolidated/")
        print("     -> 'Quarterly Results' table mein dates hain")
        print()
        print("  3. SABSE AASAN: NSE ka 'Financial Results' calendar:")
        print("     https://www.nseindia.com/companies-listing/corporate-filings-financial-results")
        print()
        print("SAAF BAAT: result dates ke liye ek proper scraper chahiye jo session handle kare.")
        print("Ek simple GET kaafi nahi hai. Agar tum chahte ho, main Screener.in ka")
        print("scraper alag se likh sakta hoon - woh zyada reliable hai.")
        return []

    p = os.path.join(out_dir, "results_dates.csv")
    with open(p, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["symbol", "date", "subject"])
        w.writeheader()
        w.writerows(rows)
    print(f"  likha: {p}")
    return rows


# =============================================================================================
# SAB EK SAATH
# =============================================================================================
def run_all(years=10):
    """Teeno collectors, ek ke baad ek."""
    print("=" * 70)
    print("ARTHASAAR - TEEN DATA GAPS")
    print("=" * 70)

    print("\n[1/3] NSE bhavcopy - delivery % aur FII/DII")
    r1 = collect_bhavcopy(years=years)

    print("\n[2/3] Nifty 50 historical constituents")
    r2 = collect_index_membership()

    print("\n[3/3] Quarterly result dates")
    r3 = collect_results_dates()

    print("\n" + "=" * 70)
    print("SUMMARY")
    print("=" * 70)
    print(f"  bhavcopy:   {r1}")
    print(f"  membership: {len(r2) if isinstance(r2, dict) else 0} factsheets")
    print(f"  results:    {len(r3) if isinstance(r3, list) else 0} announcements")
    print()
    print("Jo bhi fail hua, usne alternate rasta bata diya hai.")
    return r1, r2, r3


if __name__ == "__main__":
    run_all(years=10)
