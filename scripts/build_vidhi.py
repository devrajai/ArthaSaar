#!/usr/bin/env python3
"""build_vidhi.py - the fund shortlists per horizon and risk, rebuilt from mf.json."""
import json, re
from pathlib import Path
import pandas as pd

LIMITS={"low":{"dd":40,"vol":18},"medium":{"dd":60,"vol":24},"high":None}

def base(n):
    n=re.sub(r'\s*-\s*(Regular|Direct)\s*Plan.*$','',n or '',flags=re.I)
    n=re.sub(r'\s*-\s*(IDCW|Growth Option|GROWTH|Growth).*$','',n,flags=re.I)
    return n.strip().lower()

def main():
    mf=json.loads(Path("docs/mf.json").read_text()).get("rows") or []
    out={}
    for bucket,yrs in (("1-3",3),("3-5",5),("5+",10)):
        for risk in ("low","medium","high"):
            seen=set(); scored=[]
            for f in mf:
                r5,r3,dd,vol=f.get("r5y"),f.get("r3y"),f.get("max_dd"),f.get("vol")
                base_r = r5 if yrs>=5 and r5 is not None else (r3 if r3 is not None else r5)
                if base_r is None: continue
                lim=LIMITS[risk]
                if lim:
                    if dd is not None and abs(dd)>lim["dd"]: continue
                    if vol is not None and vol>lim["vol"]: continue
                b=base(f.get("name"))
                if b in seen: continue
                seen.add(b)
                s=base_r+(2 if f.get("beats_nifty_5y") else 0)+(2 if f.get("beats_nifty_10y") else 0)
                scored.append((s,f))
            scored.sort(key=lambda x:-x[0])
            out[f"{bucket}|{risk}"]=[{
                "name":(f.get("name") or "")[:70],"category":(f.get("category") or "")[:38],
                "r1y":f.get("r1y"),"r3y":f.get("r3y"),"r5y":f.get("r5y"),"r10y":f.get("r10y"),
                "max_dd":f.get("max_dd"),"vol":f.get("vol"),
                "beats_nifty_5y":bool(f.get("beats_nifty_5y")),
                "beats_nifty_10y":bool(f.get("beats_nifty_10y")),"years":f.get("years")}
                for _,f in scored[:8]]
    payload={"updated":__import__("datetime").datetime.now(__import__("datetime").timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),"shortlists":out,
      "note":("Options that match your horizon and risk, ranked on their own past record. Nothing here "
              "is a recommendation to buy or sell."),
      "method":("Ranked on 3 or 5-year return by horizon, with a bonus for beating the Nifty over 5 "
                "and 10 years. Risk level applies a hard filter: low excludes anything past 40% "
                "drawdown or 18 volatility, medium 60% and 24, high none."),
      "caution":("Past returns are not a forecast, and closed or merged funds are absent, which "
                 "flatters any such list.")}
    Path("docs/vidhi.json").write_text(json.dumps(payload,separators=(",",":")))
    print(f"-> docs/vidhi.json | {len(out)} shortlists")

if __name__=="__main__": main()
