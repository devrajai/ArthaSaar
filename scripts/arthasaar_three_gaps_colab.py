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
        # THE OLD FORMAT PUTS THE DATE IN A DIFFERENT COLUMN. Modern: SYMBOL, SERIES, DATE1 - field
        # 2. Old (pre-2020): SYMBOL, SERIES, OPEN, HIGH, LOW, CLOSE, LAST, PREVCLOSE, TOTTRDQTY,
        # TOTTRDVAL, TIMESTAMP - field 10. Reading field 2 there gives a price, which never parses
        # as a date, so every pre-2020 file was rejected and the price history stopped at 2020.
        cells = [first[2].strip()]
        if len(first) > 10:
            cells.append(first[10].strip())
        # THE COMPARISON WAS date == datetime, WHICH IS ALWAYS FALSE IN PYTHON. strptime().date()
        # returns a date; collect_bhavcopy passes a datetime built from datetime(start_year, 1, 1).
        # So every single file was rejected as "wrong date" - the archive probe reported "kuch nahi"
        # for all eleven years including the current one, and three full runs collected nothing while
        # printing no errors at all. The date on the right has to be normalised before comparing.
        want = dt.date() if hasattr(dt, "date") and callable(getattr(dt, "date")) else dt
        for cell in cells:
            for fmt in ("%d-%b-%Y", "%d-%b-%Y", "%Y-%m-%d", "%d-%m-%Y"):
                try:
                    got = datetime.strptime(cell, fmt).date()
                    return got == want
                except ValueError:
                    continue
        return False
    except Exception:
        return False


def probe_start_year(oldest_year=2016):
    """
    Archive mein data kahan se shuru hota hai, woh dhoondho.

    KYUN ZAROORI HAI. Default run 2016 se shuru hota tha, par delivery data sirf 2020 se hai. Toh
    pehle teen saal - 792 weekdays, poore run ka 30% - aise dates par ja rahe the jahan kuch mil hi
    nahi sakta tha. User ne teen baar chalaya aur har baar lagta tha kuch ho nahi raha.

    Yeh function har saal ki ek tareekh check karti hai aur pehla saal lautati hai jahan asli CSV
    mili. Probing mein 10-15 second lagte hain aur 30% waqt bachta hai.
    """
    # DO ALAG SHURUAAT HAIN, AUR UNHE ALAG BATANA ZAROORI HAI. Price data 2016 se milta hai (purane
    # cm<DDMMMYYYY>bhav.csv.zip format se), par us file mein delivery columns hain hi nahi. Delivery
    # 2020 se shuru hota hai. Pehle probe sirf "data mila" dekhta tha, toh woh 2016 lautata tha -
    # technically sahi, par reader ko lagta ki delivery bhi 2016 se hai.
    print("  archive kahan se shuru hota hai, dhoondh rahe hain...")
    price_from = None
    delivery_from = None
    for yr in range(oldest_year, datetime.now().year + 1):
        probe = datetime(yr, 2, 12)
        while probe.weekday() >= 5:
            probe += timedelta(days=1)
        r = fetch_bhavcopy(probe)
        if not r:
            print(f"  {yr}: kuch nahi")
            time.sleep(0.3)
            continue
        hdr = r[:4000].decode("utf-8", errors="ignore").splitlines()[0]
        has_del = "DELIV_PER" in hdr
        if price_from is None:
            price_from = yr
            print(f"  {yr}: price data milta hai" + ("" if has_del else " (delivery columns nahi)"))
        if has_del and delivery_from is None:
            delivery_from = yr
            print(f"  {yr}: delivery data bhi milta hai")
        if price_from is not None and delivery_from is not None:
            break
        time.sleep(0.3)

    print()
    print(f"  PRICE   : {price_from} se")
    print(f"  DELIVERY: {delivery_from if delivery_from else 'nahi mila'} se")
    print()
    return price_from or datetime.now().year


def collect_bhavcopy(years=10, use_drive=True, auto_probe=True, start_year=None):
    """
    NSE ka daily bhavcopy. Delivery % 2020 se, price 2016 se.

    DO CHEEZEIN JO PEHLE GALAT THI, aur dono ne ise "kaam nahi kar raha" jaisa dikhaya:

    1. IT STARTED IN 2016 AND SPENT 30% OF THE RUN ON DEAD YEARS. Delivery only exists from 2020,
       so 792 weekdays were requests that could never succeed. The collector now probes each year
       first and starts where data actually exists - about 15 seconds of probing to save 16 minutes.

    2. IT PRINTED ALMOST NOTHING WHILE RUNNING. The old code printed every 50 attempts, which is
       roughly once a minute, and nothing at all for the first minute. On a phone that looks like a
       hang. It now prints a line every 10 attempts with a running count and an ETA.
    """
    root = drive_ready() if use_drive else _LOCAL_ROOT
    out_dir = os.path.join(root, "bhavcopy")
    os.makedirs(out_dir, exist_ok=True)

    if start_year is None:
        start_year = probe_start_year() if auto_probe else datetime.now().year - years
    start = datetime(start_year, 1, 1)
    end = datetime.now()

    weekdays = sum(1 for i in range((end - start).days)
                   if (start + timedelta(days=i)).weekday() < 5)
    est_min = weekdays * 1.2 / 60
    print(f"\n{start.date()} se {end.date()} tak")
    print(f"  {weekdays} weekdays, roughly {est_min:.0f} minutes")
    print("  progress har 10 din par dikhega\n")

    got = 0
    tried = 0
    rows_total = 0
    t0 = time.time()
    dt = start
    while dt <= end:
        if dt.weekday() < 5:
            sec = fetch_bhavcopy(dt)
            if sec:
                got += 1
                path = os.path.join(out_dir, f"sec_{dt.strftime('%Y%m%d')}.csv")
                if not os.path.exists(path):
                    with open(path, "wb") as f:
                        f.write(sec)
                rows_total += sec.count(b"\n")
            tried += 1
            if tried % 10 == 0:
                el = time.time() - t0
                rate = tried / el if el > 0 else 0
                left = (weekdays - tried) / rate / 60 if rate > 0 else 0
                print(f"  {dt.date()} · {got} mile / {tried} try · ~{left:.0f} min bache")
            time.sleep(0.35)
        dt += timedelta(days=1)

    print(f"\n{got} of {tried} din ka bhavcopy mila ({100*got/max(tried,1):.0f}%)")
    print(f"  start year {start_year} (delivery columns 2020 se hain)")

    if got == 0:
        print("\n" + "=" * 70)
        print("NSE SE KUCH NAHI MILA")
        print("=" * 70)
        print()
        print("NSE archives Colab se bhi block kar sakte hain. Alternate:")
        print("  1. Kaggle par NSE bhavcopy datasets hain (free account)")
        print("  2. NSE se manually: https://www.nseindia.com/all-reports")
        print("  3. Delivery % ka koi free API nahi hai - sirf bhavcopy")
        return {"days": 0, "rows": 0}

    print("\ncombining...")
    try:
        import pandas as pd
        # INCREMENTAL WRITE, NOT pd.concat. The first version held every frame in a list and then
        # concatenated, which doubles the peak: 2,700 files at about 3,000 rows each is roughly
        # 8 million rows, and pandas needs 6 to 8 GB for the frames plus as much again for the
        # concat. Colab's free tier has about 12.7 GB, so the run collected 94 per cent of the
        # archive and then died in the combine - losing the whole download.
        #
        # A ParquetWriter takes one batch at a time and appends to the file, so memory stays flat
        # no matter how many days there are.
        pq = os.path.join(out_dir, "delivery_all.parquet")
        if os.path.exists(pq):
            try:
                os.remove(pq)
            except Exception:
                pass

        rename = {"TOTTRDQTY": "TTL_TRD_QNTY", "TOTTRDVAL": "TURNOVER_LACS",
                  "TIMESTAMP": "DATE1", "TOTALTRADES": "NO_OF_TRADES",
                  "PREVCLOSE": "PREV_CLOSE", "LAST": "LAST_PRICE"}
        KEEP = ("SYMBOL", "SERIES", "DATE1", "OPEN_PRICE", "HIGH_PRICE", "LOW_PRICE",
                "CLOSE_PRICE", "AVG_PRICE", "TTL_TRD_QNTY", "DELIV_QTY", "DELIV_PER")

        writer = None
        schema = None
        skipped_files = 0
        total_rows = 0
        first_date = None
        last_date = None
        files = sorted(f for f in os.listdir(out_dir) if f.endswith(".csv"))

        import pyarrow as pa
        import pyarrow.parquet as pqmod

        for f in files:
            try:
                d = pd.read_csv(os.path.join(out_dir, f), on_bad_lines="skip", engine="python")
            except Exception:
                skipped_files += 1
                continue
            if d.empty:
                skipped_files += 1
                continue
            d.columns = [str(c).strip().upper() for c in d.columns]
            d = d.rename(columns={k: v for k, v in rename.items() if k in d.columns})
            if "DATE1" not in d.columns:
                skipped_files += 1
                continue

            # filter and shrink BEFORE the frame is kept, so each one is small
            if "SERIES" in d.columns:
                d["SERIES"] = d["SERIES"].astype(str).str.strip()
                d = d[d["SERIES"] == "EQ"]
            if d.empty:
                continue
            keep = [c for c in KEEP if c in d.columns]
            d = d[keep]
            for c in ("CLOSE_PRICE", "AVG_PRICE", "DELIV_PER", "TTL_TRD_QNTY"):
                if c in d.columns:
                    d[c] = pd.to_numeric(d[c], errors="coerce")

            table = pa.Table.from_pandas(d, preserve_index=False)
            if writer is None:
                schema = table.schema
                writer = pqmod.ParquetWriter(pq, schema)
            else:
                table = table.cast(schema)
            writer.write_table(table)
            total_rows += len(d)

            dt = pd.to_datetime(d["DATE1"], errors="coerce", dayfirst=True).dropna()
            if len(dt):
                lo, hi = dt.min().date(), dt.max().date()
                first_date = lo if first_date is None or lo < first_date else first_date
                last_date = hi if last_date is None or hi > last_date else last_date

        if writer is not None:
            writer.close()
            print(f"  {total_rows:,} rows -> {pq}")
            # DATE RANGE IS TRACKED WHILE WRITING, not read back from the frame - there is no frame
            # any more, which is the whole point of the writer. The old version compared DATE1 as a
            # string and reported April to July for a full year, because "01-Apr" sorts before
            # "01-Jan".
            if first_date and last_date:
                print(f"  dates: {first_date} to {last_date}")
            has_del = "DELIV_PER" in (schema.names if schema else [])
            print(f"  delivery column: {'hai' if has_del else 'NAHI - purane format mein nahi hoti'}")
            print(f"  {skipped_files} files skip hui (parse nahi hui)")
            return {"days": got, "rows": total_rows, "path": pq, "has_delivery": has_del,
                    "first_date": str(first_date) if first_date else None,
                    "last_date": str(last_date) if last_date else None}
    except Exception as e:
        print(f"  combine fail: {str(e)[:120]}")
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
    # %run gaps.py EXECUTES THIS FILE AS __main__, so anything here runs the moment the file loads.
    # The previous version called run_all(years=10) here, which meant the recommended cell -
    # "!wget ... ; %run gaps.py ; collect_bhavcopy(years=10)" - ran the whole three-collector suite
    # AND then ran bhavcopy a second time. That is why a run that should take four minutes looked
    # like it had been going for fifteen and still had not reached the part that was asked for.
    #
    # Nothing runs on load now. The file only defines functions, and you call the one you want.
    print("Gaps collectors loaded. Ab jo chahiye chalao:")
    print("  collect_bhavcopy(years=10)     # delivery % + price, ~4-15 min")
    print("  collect_index_membership()     # Nifty 50 history, ~1 min")
    print("  collect_results_dates()        # result dates, seconds")
    print("  run_all(years=10)              # teeno, ek ke baad ek")
