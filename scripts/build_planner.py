#!/usr/bin/env python3
"""build_planner.py - asset records, correlations and the crash study, from live series."""
import json, math
from pathlib import Path
import pandas as pd
import yfinance as yf

SYMS={"^NSEI":"Nifty 50","^BSESN":"Sensex","GC=F":"Gold (USD)","SI=F":"Silver (USD)",
      "^NSEBANK":"Bank Nifty","^CNXIT":"Nifty IT"}

def main():
    series={}
    for s,label in SYMS.items():
        try:
            d=yf.Ticker(s).history(period="10y", interval="1mo", auto_adjust=True)
            if d.empty: continue
            d=d.reset_index(); d["m"]=pd.to_datetime(d["Date"]).dt.strftime("%Y-%m")
            series[label]={r.m:float(r.Close) for r in d.itertuples()}
        except Exception: continue
    R={k:{sorted(v)[i]:(v[sorted(v)[i]]/v[sorted(v)[i-1]]-1)*100
          for i in range(1,len(v)) if v[sorted(v)[i-1]]} for k,v in series.items()}
    assets=[]
    for k,r in R.items():
        vals=list(r.values()); n=len(vals)
        if n<12: continue
        mu=sum(vals)/n; sd=math.sqrt(sum((x-mu)**2 for x in vals)/n)
        idx=1.0
        for x in vals: idx*=(1+x/100)
        cagr=(idx**(12/n)-1)*100 if idx>0 else None
        pk=1.0; cur=1.0; mdd=0
        for x in vals:
            cur*=(1+x/100); pk=max(pk,cur); mdd=max(mdd,(pk-cur)/pk)
        assets.append({"asset":k,"n":n,"cagr":round(cagr,2) if cagr else None,
                       "vol":round(sd*math.sqrt(12),2),"mdd":round(mdd*100,1),
                       "best":round(max(vals),1),"worst":round(min(vals),1)})
    def corr(a,b):
        k=[m for m in a if m in b]
        if len(k)<24: return None
        x=[a[m] for m in k]; y=[b[m] for m in k]
        mx=sum(x)/len(x); my=sum(y)/len(y)
        cov=sum((x[i]-mx)*(y[i]-my) for i in range(len(k)))/len(k)
        sx=math.sqrt(sum((v-mx)**2 for v in x)/len(x)); sy=math.sqrt(sum((v-my)**2 for v in y)/len(y))
        return cov/(sx*sy) if sx and sy else None
    cors=[{"asset":k,"corr":round(c,3)} for k in R if k!="Nifty 50"
          and (c:=corr(R["Nifty 50"],R[k])) is not None]
    payload={"updated":__import__("datetime").datetime.now(__import__("datetime").timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
             "assets":assets,"correlations":cors,
             "note":("Ten years of monthly returns from free Yahoo series. Equity, gold and silver only "
                     "- no Indian debt, NPS or APY series is available free.")}
    Path("docs/planner.json").write_text(json.dumps(payload,separators=(",",":")))
    print(f"-> docs/planner.json | {len(assets)} assets")

if __name__=="__main__": main()
