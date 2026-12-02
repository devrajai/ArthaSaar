#!/usr/bin/env python3
"""build_behaviour.py - per-stock drawdown and recovery from the daily archive."""
import glob, json
from pathlib import Path
import pandas as pd

def main():
    beh={}
    for f in sorted(glob.glob("data/stock_history/*.parquet")):
        try: d=pd.read_parquet(f, columns=["date","close"])
        except Exception: continue
        if len(d)<500: continue
        d=d.dropna().sort_values("date").reset_index(drop=True)
        # the date column arrives as string, datetime or object depending on how the parquet was
        # written; normalise before slicing, which is what broke the first run
        d["date"]=pd.to_datetime(d["date"], errors="coerce").dt.strftime("%Y-%m-%d")
        d=d.dropna(subset=["date"]).reset_index(drop=True)
        c=d["close"].astype(float).tolist(); ds=d["date"].tolist()
        peak=0.0; mdd=0.0; pk_i=0; tr_i=0; cur=0
        for i,x in enumerate(c):
            if x>peak: peak=x; cur=i
            dd=(peak-x)/peak if peak else 0
            if dd>mdd: mdd=dd; pk_i=cur; tr_i=i
        rec=None
        for j in range(tr_i,len(c)):
            if c[j]>=c[pk_i]: rec=j; break
        w=252
        yr=sorted([(c[i+w]/c[i]-1)*100 for i in range(0,max(1,len(c)-w),21)]) if len(c)>w+21 else []
        beh[f.split("/")[-1].replace(".parquet","")]={
            "from":ds[0],"to":ds[-1],"bars":len(c),"mdd":round(mdd*100,1),
            "mdd_recover_days":(rec-tr_i) if rec else None,
            "mdd_peak":ds[pk_i],"mdd_trough":ds[tr_i],
            "yr_worst":round(yr[0],1) if yr else None,"yr_best":round(yr[-1],1) if yr else None,
            "yr_median":round(yr[len(yr)//2],1) if yr else None,
            "yr_positive":round(sum(1 for x in yr if x>0)/len(yr)*100,1) if yr else None,
            "total":round((c[-1]/c[0]-1)*100,1)}
    out={"updated":__import__("datetime").datetime.now(__import__("datetime").timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),"count":len(beh),
         "note":("Per-stock behaviour from the ten-year daily archive: worst fall, sessions to "
                 "recover, and the range of one-year outcomes. Only stocks with 500+ sessions appear, "
                 "so delisted names are absent and the worst cases are understated."),
         "rows":beh}
    Path("docs/behaviour.json").write_text(json.dumps(out,separators=(",",":")))
    print(f"-> docs/behaviour.json | {len(beh)} stocks")

if __name__=="__main__": main()
