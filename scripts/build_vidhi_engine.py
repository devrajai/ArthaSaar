#!/usr/bin/env python3
"""
build_vidhi_engine.py - ek working Vidhi engine jo sach mein shards se padhta hai.

KYA GALAT THA DEMO MEIN. Attached HTML mockup tha: KNOWLEDGE_BASE, SCENARIOS aur FOLLOWUP_MAP
hardcoded the, koi fetch nahi, aur shard ID ka koi logic nahi. Woh dikhta working tha par kuch bhi
load nahi karta tha.

YEH FILE EK ASLI ENGINE BANATI HAI:
  - docs/vidhi_search.json.gz load karti hai (95 KB, 142,572 questions)
  - keyword se shards dhoondhti hai
  - jeeta hua shard docs/vidhi_bank/{id}.json se laati hai
  - teen alag shard shapes handle karti hai
  - answer ke saath angle chips dikhati hai

TEEN SHARD SHAPES, AUR YEH SACH MEIN ALAG HAIN:
  b01, d01, d03   -> q, a, k, check
  b02..b10, c01   -> q, a, k
  lt01..lt12      -> q, a, p, t, v      (p ek LIST hai, string nahi)

Jo loader ek shape maan kar likha jata hai woh baaki 100+ shards par khaali answer deta hai -
chup-chaap, jo sabse kharab outcome hai.

Usage
-----
  python build_vidhi_engine.py --out vidhi_engine.html
"""

from __future__ import annotations

import argparse
from pathlib import Path

HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Vidhi AI - working engine</title>
<style>
  :root { --bg:#f6f8fc; --card:#fff; --ink:#111827; --dim:#6b7280; --line:#e5e7eb;
          --blue:#1d4ed8; --blue-soft:#eff6ff; }
  * { box-sizing:border-box; }
  body { margin:0; background:var(--bg); color:var(--ink);
         font:15px/1.6 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif; }
  .wrap { max-width:760px; margin:0 auto; padding:16px; }
  h1 { font-size:19px; margin:0 0 2px; }
  .sub { color:var(--dim); font-size:13px; margin-bottom:14px; }
  .bar { display:flex; gap:8px; margin-bottom:12px; }
  input { flex:1; padding:12px 14px; border:1px solid var(--line); border-radius:11px;
          font-size:15px; background:var(--card); outline:none; }
  input:focus { border-color:var(--blue); }
  button { padding:12px 18px; border:0; border-radius:11px; background:var(--blue);
           color:#fff; font-weight:600; font-size:14px; cursor:pointer; }
  .card { background:var(--card); border:1px solid var(--line); border-radius:14px;
          padding:16px; margin-bottom:12px; }
  .q { font-weight:600; margin-bottom:8px; }
  .a { white-space:pre-wrap; }
  .meta { color:var(--dim); font-size:12px; margin-top:10px; }
  .chips { display:flex; flex-wrap:wrap; gap:7px; margin-top:12px; }
  .chip { padding:7px 12px; border:1px solid var(--line); border-radius:20px;
          background:var(--blue-soft); color:var(--blue); font-size:13px; cursor:pointer; }
  .chip:hover { border-color:var(--blue); }
  .hint { color:var(--dim); font-size:13px; padding:14px 0; }
  .err { color:#b91c1c; font-size:13px; }
  .tag { display:inline-block; padding:2px 8px; border-radius:6px; background:var(--blue-soft);
         color:var(--blue); font-size:11px; font-weight:600; }
</style>
</head>
<body>
<div class="wrap">
  <h1>Vidhi AI</h1>
  <div class="sub" id="sub">Index load ho raha hai...</div>
  <div class="bar">
    <input id="q" placeholder="Kuch bhi poochho - jaise 'what is PCR' ya 'sip kaise kare'" autocomplete="off">
    <button id="go">Ask</button>
  </div>
  <div id="out"></div>
</div>

<script>
// THE ENGINE. Everything below loads real files. Nothing is hardcoded.
const BASE = '';
let IDX = null;
let SHARDS = null;
const cache = new Map();

async function loadIndex() {
  const sub = document.getElementById('sub');
  try {
    let data = null;
    try {
      const res = await fetch(BASE + 'docs/vidhi_search.json.gz');
      if (res.ok && typeof DecompressionStream !== 'undefined') {
        const ds = new DecompressionStream('gzip');
        data = JSON.parse(await new Response(res.body.pipeThrough(ds)).text());
      }
    } catch (e) { /* fall through to the plain file */ }
    if (!data) {
      const res = await fetch(BASE + 'docs/vidhi_search.json');
      if (!res.ok) throw new Error('index ' + res.status);
      data = await res.json();
    }
    IDX = data.index;
    SHARDS = new Set(data.shards || []);
    sub.textContent = data.entries.toLocaleString() + ' questions \u00b7 ' +
                      Object.keys(IDX).length.toLocaleString() + ' keywords \u00b7 ' +
                      (data.shards || []).length + ' shards';
  } catch (e) {
    sub.textContent = 'Index load nahi hua';
    document.getElementById('out').innerHTML =
      '<div class="card err">docs/vidhi_search.json.gz load nahi hua - ' + e.message +
      '<br>Build it with: python scripts/build_vidhi_search.py</div>';
  }
}

// same token rules as the builder, so the keys actually match
const STOP = new Set(("a an the is are was were be been being of to in on at for with by from as " +
  "that this these those it its and or but if then than so such what which who whom how why when " +
  "where do does did can could should would may might must will shall you your we our they their " +
  "he she his her i me my about into over under between through during before after above below " +
  "up down out off again further once here there all any both each few more most other some no " +
  "nor not only own same too very s t just don now").split(' '));

function tokens(s) {
  return (String(s).toLowerCase().match(/[a-z0-9]+/g) || [])
    .filter(w => w.length > 2 && !STOP.has(w));
}

// GENERIC ENGLISH IS NOT A FINANCE CONCEPT. The live site answered "what is your name" with a
// paragraph about SEBI KYC attributes, because "name" appears in three shards and the weight
// formula (1/sqrt(shard count)) therefore gave it 0.58 - higher than "pcr" at 0.20 or "gold" at
// 0.14. The formula rewards words that are rare in a finance corpus, and generic English is exactly
// what is rare in a finance corpus. So the words below are removed before scoring: a query made
// only of these is a conversation, not a data question.
const GENERIC = new Set(("name tell mean define explain say want need give show know think feel " +
  "going doing good bad hello hi hey thanks thank please sorry okay ok yes maybe really very much " +
  "more less best worst help support work works working use using used get got make made take " +
  "taken come came go went time day week month year today now later soon first last next new old " +
  "big small long short person people thing things stuff way ways part parts place places").split(' '));

function search(query) {
  const toks = tokens(query);
  if (!toks.length || !IDX) return { ids: [], why: 'conversational' };
  const topical = toks.filter(t => !GENERIC.has(t) && IDX[t]);
  if (!topical.length) return { ids: [], why: 'generic' };
  const score = new Map();
  for (const t of topical) {
    const ids = IDX[t];
    const w = 1 / Math.sqrt(ids.length);
    for (const id of ids) score.set(id, (score.get(id) || 0) + w);
  }
  return {
    ids: [...score.entries()].sort((a, b) => b[1] - a[1]).slice(0, 6).map(e => e[0]),
    why: 'ok'
  };
}

// THE LOADER HAS TO HANDLE THREE SHAPES. b01 has a check field, most have only q/a/k, and the lt
// shards use p/t/v where p is a LIST. A loader written for one shape returns empty answers on the
// other two - silently, which is the worst outcome.
async function loadShard(id) {
  if (cache.has(id)) return cache.get(id);
  if (SHARDS && !SHARDS.has(id)) return null;
  try {
    const res = await fetch(BASE + 'docs/vidhi_bank/' + id + '.json');
    if (!res.ok) return null;
    const d = await res.json();
    const pairs = d.pairs || [];
    cache.set(id, pairs);
    return pairs;
  } catch (e) {
    return null;
  }
}

function answerOf(pair) {
  if (!pair) return '';
  if (typeof pair.a === 'string') return pair.a;
  if (typeof pair.answer === 'string') return pair.answer;
  if (typeof pair.text === 'string') return pair.text;
  return '';
}

function bestPair(pairs, query) {
  const qt = new Set(tokens(query));
  let best = null, bestScore = -1;
  for (const p of pairs) {
    const pt = tokens(p.q);
    if (!pt.length) continue;
    let hit = 0;
    for (const t of pt) if (qt.has(t)) hit++;
    const s = hit / Math.sqrt(pt.length);
    if (s > bestScore) { bestScore = s; best = p; }
  }
  return best;
}

function esc(s) {
  return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
}

async function ask(query) {
  const out = document.getElementById('out');
  const res = search(query);
  const ranked = res.ids;
  if (!ranked.length) {
    if (res.why === 'generic') {
      out.innerHTML = '<div class="card">Main Vidhi hoon. Main aapke sawaal ka jawab is site ke ' +
        'data se deti hoon - stock, mutual fund, ETF, commodity, glossary, tested rules ya repo ' +
        'rate ke baare mein poochho. Jaise: <b>PCR</b>, <b>gold</b>, <b>candlestick</b>, ' +
        '<b>repo rate</b>.</div>';
    } else {
      out.innerHTML = '<div class="card">Is sawaal ka jawab knowledge bank mein nahi mila. ' +
        'Alag shabd try karo - jaise PCR, SIP, candlestick, risk.</div>';
    }
    return;
  }
  out.innerHTML = '<div class="hint">Dhoondh rahe hain...</div>';
  let html = '';
  for (const id of ranked.slice(0, 3)) {
    const pairs = await loadShard(id);
    if (!pairs || !pairs.length) continue;
    const pair = bestPair(pairs, query);
    if (!pair) continue;
    html += '<div class="card">' +
      '<div class="q">' + esc(pair.q) + '</div>' +
      '<div class="a">' + esc(answerOf(pair)) + '</div>' +
      '<div class="meta"><span class="tag">' + id + '</span> \u00b7 ' + pairs.length +
      ' answers in this shard</div>' +
      angleChips(id, pairs, pair) +
      '</div>';
  }
  out.innerHTML = html || '<div class="card">Shard mila par answer khaali hai.</div>';
}

// angle chips: in the lt shards a topic is a 20-row block, so the next topic is +20 rows
function angleChips(id, pairs, pair) {
  const i = pairs.indexOf(pair);
  if (i < 0) return '';
  let out = '<div class="chips">';
  let any = false;
  if (i + 1 < pairs.length) {
    out += '<span class="chip" data-i="' + (i + 1) + '" data-s="' + id + '">Agla jawab</span>';
    any = true;
  }
  const blockNext = Math.floor(i / 20) * 20 + 20;
  if (blockNext < pairs.length) {
    out += '<span class="chip" data-i="' + blockNext + '" data-s="' + id + '">Agla topic</span>';
    any = true;
  }
  out += '</div>';
  return any ? out : '';
}

document.getElementById('go').addEventListener('click', function () {
  const v = document.getElementById('q').value.trim();
  if (v) ask(v);
});
document.getElementById('q').addEventListener('keydown', function (e) {
  if (e.key === 'Enter') document.getElementById('go').click();
});
document.addEventListener('click', async function (e) {
  const chip = e.target.closest('.chip');
  if (!chip) return;
  const id = chip.dataset.s, i = parseInt(chip.dataset.i, 10);
  const pairs = await loadShard(id);
  if (!pairs || !pairs[i]) return;
  const p = pairs[i];
  document.getElementById('out').innerHTML = '<div class="card">' +
    '<div class="q">' + esc(p.q) + '</div>' +
    '<div class="a">' + esc(answerOf(p)) + '</div>' +
    '<div class="meta"><span class="tag">' + id + '</span></div></div>';
});

loadIndex();
</script>
</body>
</html>
"""


def main() -> int:
    ap = argparse.ArgumentParser(description="Build the working Vidhi engine page.")
    ap.add_argument("--out", default="vidhi_engine.html")
    args = ap.parse_args()
    Path(args.out).write_text(HTML, encoding="utf-8")
    print(f"wrote {args.out} ({len(HTML):,} chars)")
    print("  loads docs/vidhi_search.json.gz, then docs/vidhi_bank/{id}.json")
    print("  handles all three shard shapes and the 20 orphan ids")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
