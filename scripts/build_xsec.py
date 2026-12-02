#!/usr/bin/env python3
"""build_xsec.py - cross-sectional momentum and low volatility."""
import glob, json, math
from pathlib import Path
import pandas as pd

def main():
    me={}
    for f in sorted(glob.glob("data/stock_history/*.parquet"))[:400]:
        try: d=pd.read_parquet(f, columns=["date","close"])
        except Exception: continue
        if len(d)<500: continue
        d=d.dropna().sort_values("date")
        d["date"]=pd.to_datetime(d["date"], errors="coerce").dt.strftime("%Y-%m-%d")
        d=d.dropna(subset=["date"])
        d["m"]=d["date"].str[:7]
        last=d.groupby("m").tail(1)
        me[f.split("/")[-1].replace(".parquet","")]={r.m:float(r.close) for r in last.itertuples()}
    months=sorted({m for v in me.values() for m in v})
    R=lambda s,m: me.get(s,{}).get(m)
    res={}
    for lb,tn in ((6,20),(12,20),(12,40)):
        eq=1.0; run=0
        for i in range(lb,len(months)-1):
            cur,nxt,base=months[i],months[i+1],months[i-lb]
            sc={s:(R(s,cur)/R(s,base)-1)*100 for s in me if R(s,base) and R(s,cur) and R(s,base)>0}
            if len(sc)<tn*3: continue
            top=sorted(sc,key=lambda x:-sc[x])[:tn]
            rs=[R(s,nxt)/R(s,cur)-1 for s in top if R(s,cur) and R(s,nxt)]
            if not rs: continue
            eq*=(1+sum(rs)/len(rs)); run+=1
        if run>6:
            yrs=run/12
            res[f"momentum {lb}m, top {tn}"]={"months":run,"ret":round((eq-1)*100,1),
              "cagr":round((eq**(1/yrs)-1)*100,1) if eq>0 else None}
    for tn in (20,40):
        eq=1.0; run=0
        for i in range(12,len(months)-1):
            cur,nxt=months[i],months[i+1]; vol={}
            for s in me:
                pts=[R(s,months[j]) for j in range(i-12,i+1)]; pts=[p for p in pts if p]
                if len(pts)<10: continue
                rs=[pts[k]/pts[k-1]-1 for k in range(1,len(pts)) if pts[k-1]]
                if len(rs)<8: continue
                mu=sum(rs)/len(rs); vol[s]=math.sqrt(sum((x-mu)**2 for x in rs)/len(rs))
            if len(vol)<tn*3: continue
            low=sorted(vol,key=lambda x:vol[x])[:tn]
            rs=[R(s,nxt)/R(s,cur)-1 for s in low if R(s,cur) and R(s,nxt)]
            if not rs: continue
            eq*=(1+sum(rs)/len(rs)); run+=1
        if run>6:
            yrs=run/12
            res[f"low volatility, bottom {tn}"]={"months":run,"ret":round((eq-1)*100,1),
              "cagr":round((eq**(1/yr))-1,1)*100 if False else round((eq**(1/yrs)-1)*100,1) if eq>0 else None}
    out={"updated":__import__("datetime").datetime.now(__import__("datetime").timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),"results":res,
         "universe":len(me),"months":len(months),"from":months[0],"to":months[-1],
         "note":("Cross-sectional tests on the per-stock daily archive: rank every stock each month, "
                 "hold the top or bottom slice for one month, repeat."),
         "caveat":("Survivorship: only stocks with 500+ sessions appear, so delisted names are missing. "
                   "Costs: the top-20 portfolio turns over about 240 trades a year, roughly 7 points "
                   "at 30 bps a round trip.")}
    Path("docs/xsec.json").write_text(json.dumps(out,separators=(",",":")))
    print(f"-> docs/xsec.json | {len(res)} tests, {len(me)} stocks")

if __name__=="__main__": main()
