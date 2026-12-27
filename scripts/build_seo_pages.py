#!/usr/bin/env python3
"""Shareable per-stock pages, sitemap and robots (Task 12).

Each stock gets docs/stock/<SYMBOL>.html with its own title, description and Open Graph
tags so it can be shared and indexed. The pages read ../stocks.json at runtime instead of
duplicating the data into every file, so they stay small.

Each page also renders its core facts with NO JavaScript, so a crawler that does not run
scripts still sees a real title, price and link rather than an empty shell.

WHY THE PAGES GREW. They used to carry three facts - last close, day change, data date -
and pull the technicals in from stocks.json at runtime. That made 2,252 pages of near
identical, three-line text in the sitemap, which is the shape search engines treat as thin
content. Everything below is data this build already holds: the technicals and fundamentals
from stocks.json, and the last 60 closes from data/stock_history. Rendering it server-side
costs nothing at runtime and gives each page a reason to be indexed. The stocks.json fetch
is gone with it, so a stock page now makes no data request at all.
"""
import json, os, sys, html
from urllib.parse import quote
from datetime import datetime, timezone

SITE = "https://arthasaar.vercel.app/"
OUTDIR = "docs/stock"
HISTDIR = "data/stock_history"

# Label and formatter per field. The order here is the order on the page.
TECH = [
    ("rsi_14", "RSI (14)", lambda v: "%.1f" % v),
    ("trend", "Trend", lambda v: str(v)),
    ("sma_20", "20-day average", lambda v: "%.2f" % v),
    ("sma_50", "50-day average", lambda v: "%.2f" % v),
    ("sma_200", "200-day average", lambda v: "%.2f" % v),
    ("macd_hist", "MACD histogram", lambda v: "%.2f" % v),
    ("adx", "ADX (trend strength)", lambda v: "%.1f" % v),
    ("bb_pctb", "Bollinger %B", lambda v: "%.2f" % v),
    ("atr_pct", "ATR %", lambda v: "%.2f" % v),
    ("vol_x", "Volume vs average", lambda v: "%.2fx" % v),
    ("high_52w", "52-week high", lambda v: "%.2f" % v),
    ("low_52w", "52-week low", lambda v: "%.2f" % v),
]

FUND = [
    ("pe", "P/E", lambda v: "%.2f" % v),
    ("pb", "P/B", lambda v: "%.2f" % v),
    ("eps", "EPS (₹)", lambda v: "%.2f" % v),
    ("roe", "ROE %", lambda v: "%.2f" % v),
    ("div_yield", "Dividend yield %", lambda v: "%.2f" % v),
    ("beta", "Beta", lambda v: "%.2f" % v),
]


def esc(t):
    return html.escape(str(t if t is not None else ""), quote=True)


def money(v):
    try:
        return "{:,.2f}".format(float(v))
    except Exception:
        return ""


def sparkline(sym):
    """Last 60 closes as an inline SVG. Returns (svg, change_pct) or ("", None).

    Reads the same archive the rest of the hub uses. Two schemas are in circulation in
    that folder - date as a timestamp with a ts column, and date as a string without one -
    so the column is chosen defensively rather than assumed.
    """
    path = os.path.join(HISTDIR, sym.replace("&", "_") + "_NS.parquet")
    if not os.path.exists(path):
        return "", None
    try:
        import pandas as pd

        df = pd.read_parquet(path)
        col = "close" if "close" in df.columns else None
        if not col or len(df) < 10:
            return "", None
        closes = [float(x) for x in df[col].tail(60).tolist() if x == x]
        if len(closes) < 10:
            return "", None
    except Exception:
        return "", None

    lo, hi = min(closes), max(closes)
    span = (hi - lo) or 1.0
    w, h = 320.0, 64.0
    step = w / max(1, len(closes) - 1)
    pts = " ".join(
        "%.1f,%.1f" % (i * step, h - 6 - ((c - lo) / span) * (h - 12))
        for i, c in enumerate(closes)
    )
    first, last = closes[0], closes[-1]
    pct = ((last - first) / first * 100.0) if first else None
    stroke = "#0b7a52" if (pct or 0) >= 0 else "#b42318"
    svg = (
        '<svg class="spark" viewBox="0 0 320 64" preserveAspectRatio="none" '
        'role="img" aria-label="Closing price, last %d sessions">'
        '<polyline fill="none" stroke="%s" stroke-width="1.6" points="%s"/></svg>'
        % (len(closes), stroke, pts)
    )
    return svg, pct


PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title>
<meta name="description" content="{desc}">
<link rel="canonical" href="{url}">
<meta property="og:type" content="website">
<meta property="og:title" content="{title}">
<meta property="og:description" content="{desc}">
<meta property="og:url" content="{url}">
<meta property="og:site_name" content="ArthaSaar">
<meta name="twitter:card" content="summary">
<style>
body{{font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;margin:0;background:#f7f8fa;color:#111827}}
.wrap{{max-width:760px;margin:0 auto;padding:24px}}
a{{color:#1d4ed8}}
h1{{font-size:24px;margin:0 0 4px}}
h2{{font-size:13px;letter-spacing:.1em;text-transform:uppercase;color:#6b7280;margin:26px 0 8px;font-weight:700}}
.sub{{color:#6b7280;font-size:14px;margin-bottom:18px}}
table{{border-collapse:collapse;width:100%;background:#fff;border:1px solid #e5e7eb;border-radius:10px;overflow:hidden}}
td{{padding:9px 12px;border-bottom:1px solid #eef0f3;font-size:14px}}
td:first-child{{color:#6b7280;width:44%}}
tr:last-child td{{border-bottom:none}}
.price{{font-size:30px;font-weight:700;letter-spacing:-.01em}}
.delta{{font-size:15px;font-weight:600;margin-left:10px}}
.up{{color:#0b7a52}}.down{{color:#b42318}}
.spark{{display:block;width:100%;height:64px;margin:12px 0 2px}}
.cap{{color:#6b7280;font-size:12px;margin-bottom:6px}}
.back{{display:inline-block;margin-top:18px;font-size:14px}}
.share{{margin:10px 0 4px;padding:8px 14px;border-radius:999px;border:1px solid #c3ddff;
  background:#eef4ff;color:#1d4ed8;font:inherit;font-size:13px;font-weight:700;cursor:pointer}}
.share.done{{background:#e8f7ee;border-color:#a7d8b8;color:#0b7a52}}
.note{{color:#6b7280;font-size:12px;margin-top:22px;line-height:1.5}}
</style>
</head>
<body>
<div class="wrap">
  <h1>{name}</h1>
  <div class="sub">{sym} &middot; {sector}</div>
  <button id="shareBtn" class="share" type="button">Copy link to this page</button>
  <div><span class="price">{close}</span><span class="delta {cls}">{chg}</span></div>
  {spark}
  {sparkcap}
  <h2>Technicals</h2>
  <table>{techrows}</table>
  {fundblock}
  <a class="back" href="/#stocks">&larr; Back to ArthaSaar</a>
  <div class="note">Last close {asof}, from the free NSE and Yahoo data this hub collects.
    Technicals are computed on the daily archive; nothing here is a recommendation.</div>
</div>
<script>
// Share: copy this page's URL. No external request, nothing loaded from a third party -
// navigator.clipboard is part of the browser. Falls back to a prompt on older browsers
// where the async clipboard needs a secure context.
document.getElementById("shareBtn").addEventListener("click", function(){{
  var btn=this, url=location.href.split("?")[0];
  function ok(){{ btn.textContent="Link copied"; btn.className="share done";
    setTimeout(function(){{ btn.textContent="Copy link to this page"; btn.className="share"; }}, 1800); }}
  if(navigator.clipboard && navigator.clipboard.writeText){{
    navigator.clipboard.writeText(url).then(ok, function(){{ window.prompt("Copy this link:", url); }});
  }} else {{ window.prompt("Copy this link:", url); }}
}});
</script>
</body>
</html>
"""


def rows_for(src, spec):
    """Only fields that carry a real number. AGENTS.md rule 8: omit, never show 0 or a guess."""
    out = []
    for key, label, fmt in spec:
        v = (src or {}).get(key)
        if v is None or isinstance(v, bool):
            continue
        try:
            txt = fmt(v)
        except Exception:
            continue
        if txt in ("", "None", "nan"):
            continue
        out.append("<tr><td>%s</td><td>%s</td></tr>" % (esc(label), esc(txt)))
    return "".join(out)


def main():
    try:
        stocks = json.load(open("docs/stocks.json"))["stocks"]
    except Exception:
        print("seo pages: no stocks.json")
        return 0
    asof = ""
    try:
        asof = json.load(open("docs/data.json")).get("generated_utc", "")[:10]
    except Exception:
        pass

    os.makedirs(OUTDIR, exist_ok=True)
    urls = []
    n = 0
    with_spark = 0
    for key, st in stocks.items():
        sym = st.get("symbol") or key.split(".")[0]
        name = st.get("name") or sym
        chg = st.get("chg_pct")
        techrows = rows_for(st.get("tech"), TECH)
        fundrows = rows_for(st.get("fund"), FUND)
        svg, spark_pct = sparkline(sym)
        if svg:
            with_spark += 1

        title = "%s share price and technicals - ArthaSaar" % sym
        desc = ("%s (%s): last close %s, day change %s. RSI, moving averages, trend and "
                "fundamentals, from free NSE and Yahoo data." % (name, sym, money(st.get("close")),
                ("%+.2f%%" % chg) if isinstance(chg, (int, float)) else "n/a"))
        # M&MFIN, M&M and J&KBANK contain "&", which is illegal raw in a URL and in XML.
        # Percent-encode the path segment, and XML-escape the whole URL when it is written.
        url = SITE + "stock/" + quote(sym, safe="") + ".html"
        body = PAGE.format(
            title=esc(title), desc=esc(desc), url=esc(url), name=esc(name), sym=esc(sym),
            sector=esc(st.get("sector") or "—"),
            close=esc(money(st.get("close"))) or "—",
            chg=esc(("%+.2f%%" % chg) if isinstance(chg, (int, float)) else "—"),
            cls=("up" if isinstance(chg, (int, float)) and chg >= 0 else "down"),
            spark=svg,
            sparkcap=(('<div class="cap">Last 60 sessions, %+.1f%%</div>' % spark_pct)
                      if svg and spark_pct is not None else ""),
            techrows=techrows or "<tr><td>Technicals</td><td>not yet computed for this symbol</td></tr>",
            fundblock=(("<h2>Fundamentals</h2><table>%s</table>" % fundrows) if fundrows else ""),
            asof=esc(asof or "—"))
        with open(os.path.join(OUTDIR, sym + ".html"), "w", encoding="utf-8") as fh:
            fh.write(body)
        urls.append((url, asof))
        n += 1

    now = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    sm = ['<?xml version="1.0" encoding="UTF-8"?>',
          '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
          "  <url><loc>%s</loc><lastmod>%s</lastmod></url>" % (esc(SITE), now)]
    # The standalone tool pages. They were never in the sitemap - the file listed only the home
    # page and the stock pages, so pro-tools, insurance-guide, chart-lab and the rest were
    # invisible to a crawler that starts from the sitemap. 404 is left out on purpose.
    for name in sorted(os.listdir("docs")):
        if not name.endswith(".html") or name in ("index.html", "404.html"):
            continue
        sm.append("  <url><loc>%s</loc><lastmod>%s</lastmod></url>" % (esc(SITE + name), now))
    for u, d in urls:
        sm.append("  <url><loc>%s</loc><lastmod>%s</lastmod></url>" % (esc(u), d or now))
    sm.append("</urlset>")
    with open("docs/sitemap.xml", "w", encoding="utf-8") as fh:
        fh.write("\n".join(sm))
    with open("docs/robots.txt", "w", encoding="utf-8") as fh:
        fh.write("User-agent: *\nAllow: /\nSitemap: %ssitemap.xml\n" % SITE)
    print("seo: %d stock pages (%d with sparkline) + sitemap (%d urls) + robots.txt"
          % (n, with_spark, len(urls) + 1))
    return 0


if __name__ == "__main__":
    _rc = main()
    import os as _os, sys as _sys
    _sys.stdout.flush(); _sys.stderr.flush()
    _os._exit(_rc)
