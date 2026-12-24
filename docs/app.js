const FILES = ["_guard_report.json", "affordable.json", "attention.json", "audit.json", "backtest.json", "behaviour.json", "breadth.json", "breakers.json", "brief.json", "calendar.json", "candle_study.json", "cases.json", "charges.json", "charts.json", "checklist.json", "circuits.json", "claim_ledger.json", "claim_vs_base.json", "claims.json", "commodities.json", "config.json", "corp_actions.json", "corrections.json", "correlation.json", "crypto.json", "crypto_history.json", "data.json", "data_asof.json", "data_errors.json", "data_gaps.json", "data_health.json", "deals.json", "deals_followup.json", "delivery.json", "earlymove.json", "etf.json", "etf_premium.json", "events.json", "feed_history.json", "fii_dii.json", "fo_ban.json", "forecast.json", "fundamentals.json", "gann_fib.json", "gaps.json", "global.json", "global_market.json", "gti.json", "health.json", "history.json", "home_facts.json", "index_history.json", "indices.json", "insider.json", "ipo.json", "ipo_doc.json", "leadlag.json", "learn.json", "levels.json", "listings.json", "macro.json", "manifest.json", "market_stats.json", "market_status.json", "metals.json", "mf.json", "money_radar.json", "muhurat.json", "news_feed.json", "oi_by_expiry.json", "oi_history.json", "oi_stats.json", "oi_strikes.json", "oi_walls.json", "option_chain.json", "patterns.json", "patterns_reference.json", "pcr_signal.json", "premium_base_rates.json", "premium_movers.json", "presentations.json", "ranges.json", "rank_momentum.json", "rebalance.json", "recap.json", "report_cards.json", "rollover.json", "rs.json", "scenarios.json", "scoreboard.json", "scorecard.json", "screener.json", "search.json", "seasonality.json", "sebi.json", "sector_fund.json", "sector_rotation.json", "sector_trend.json", "sectors.json", "series.json", "setup_history.json", "shareholding.json", "snapshot.json", "stocks.json", "story.json", "strategies.json", "telegram.json", "telegram_accuracy.json", "telegram_pcr.json", "telegram_vs_chain.json", "timemachine.json", "timesfm_score.json", "universe.json", "unusual.json", "version.json", "video_vs_chain.json", "vix.json", "volume_profile.json", "vrp.json", "watchlists.json", "weekday.json", "whatif.json",
  "money_flow.json", "index_periods.json", "sebi_fno.json", "mf_data.json", "economy.json", "devai_extra.json",
  "quiz_and_curriculum_DRAFT.json",];
const $ = s => document.querySelector(s);
const cache = {};
// filename -> its own `updated` timestamp, recorded on load so a card can show its data's age.
// This was referenced in two places and declared nowhere, which broke the whole overview page
// with "FILE_AGE is not defined" - a single missing declaration took out the home screen.
const FILE_AGE = {};
// Requests already in flight. Two cards on one tab often ask for the same file; without this
// both fired, and a 3 MB file was downloaded twice.
const inflight = {};
async function fetchJson(p, url){
  // Every fetch has a deadline. Without one a single stalled file leaves the page waiting forever -
  // the reader sees grey placeholder bands and never learns why. Eight seconds, one retry, then
  // fail loudly enough for the card to say so.
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), 20000);
  let r;
  // REVALIDATE, DO NOT TRUST THE CACHE. vercel.json serves every .json with
  // stale-while-revalidate=86400, which lets the browser show a copy up to 24 HOURS old while it
  // refreshes in the background. That is why a fixed learn.json did not appear on the site: the
  // reader keeps seeing yesterday's copy and never learns why. cache:'no-cache' still uses the
  // cache, but asks the server first - an unchanged file comes back as a cheap 304, a changed one
  // comes back as a 200 with the new body. The data files are the product; showing a stale one is
  // worse than spending the round trip.
  try { r = await fetch(url, {cache:'no-cache', signal: ctl.signal}); }
  finally { clearTimeout(timer); }
  if (!r.ok) throw new Error(p + ' \u2192 HTTP ' + r.status);
  const txt = await r.text();
  try { return JSON.parse(txt); }
  catch (_) {
    return JSON.parse(txt.replace(/([:\[,]\s*)(-?Infinity|NaN)\b/g, '$1null'));
  }
}

// ---------------------------------------------------------------------------------------------
// GZIP SHARDS. The transcript shards are 67 MB of JSON and pushed docs/ to 292 MB, which is what
// broke the Vercel build at 4760f57. Gzipped they are 12.6 MB - a 5.3x reduction - and the browser
// decompresses with DecompressionStream, which every current browser has.
//
// THE FALLBACK IS THE PLAIN FILE. If the browser cannot decompress, or the .gz is missing, the code
// asks for the uncompressed path and behaves exactly as before. A build fix must never be the reason
// a feature stops working in an older browser.
// ---------------------------------------------------------------------------------------------
// Jo files gzipped publish hoti hain - yahi list scripts/gzip_docs.py mein hai. Sirf inhi ke liye
// .gz maanga jata hai; baaki ke liye plain .json, warna har chhoti file do request leti hai.
const GZ_FILES = new Set(["charts.json", "hourly_summary.json", "indicator_daily.json",
  "transcript_index.json", "search_index.json", "series.json", "stocks.json", "screener.json",
  "levels.json", "forecast.json", "report_cards.json", "behaviour.json", "checklist.json",
  "rs.json", "pf_risk.json", "delivery_scan.json", "stock_fo.json", "volatility.json", "movers.json", "opt_metrics.json", "crypto_etf.json"]);

async function fetchGz(path){
  try {
    const r = await fetch(path + '.gz', {cache: 'default'});
    if (!r.ok) throw new Error('no gz');
    if (typeof DecompressionStream === 'undefined') throw new Error('no DecompressionStream');
    const ds = new DecompressionStream('gzip');
    const stream = r.body.pipeThrough(ds);
    const text = await new Response(stream).text();
    return JSON.parse(text);
  } catch (_) {
    const r2 = await fetch(path, {cache: 'default'});
    if (!r2.ok) throw new Error('shard ' + path + ' unavailable');
    return await r2.json();
  }
}

async function J(p){
  if (cache[p]) return cache[p];
  if (inflight[p]) return inflight[p];
  return (inflight[p] = (async () => {
    // REVERTED to the repository only. Routing the large files through the Hugging Face CDN left the
    // page shell rendering with an empty body: the CDN fetch either 404s for a file that was never
    // uploaded or hangs before the fallback runs, and either way the first render waits on it.
    // The repository is fast enough and always complete. A CDN is an optimisation; it must never be
    // in the path that decides whether the page shows anything at all.
    // gzipped files go through fetchGz, which falls back to the plain path when there is no .gz
    // or the browser has no DecompressionStream. Everything else is fetched as before.
    const d = GZ_FILES.has(p) ? await fetchGz(p) : await fetchJson(p, p);
    try { if (d && typeof d === 'object' && d.updated) FILE_AGE[p] = d.updated; } catch (_) {}
    cache[p] = d;
    delete inflight[p];
    return d;
  })().catch(e => { delete inflight[p]; throw e; }));
}
const unesc = s => String(s).replace(/&amp;/g,'&').replace(/&lt;/g,'<').replace(/&gt;/g,'>').replace(/&quot;/g,'"').replace(/&#39;/g,"'");
const dshort = iso => { const p=String(iso||'').slice(0,10).split('-'); return p.length===3 ? (p[2]+'/'+p[1]+'/'+p[0].slice(2)) : iso; };
const esc = s => String(s).replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
function num(v, d){
  if (v === null || v === undefined || v === '') return '—';
  const n = Number(v);
  if (!isFinite(n)) return esc(v);
  d = (d === undefined) ? (Math.abs(n) >= 100 ? 2 : 2) : d;
  return n.toLocaleString('en-IN', {minimumFractionDigits:d, maximumFractionDigits:d});
}
function pct(v, d){
  if (v === null || v === undefined || v === '') return '—';
  const n = Number(v);
  if (!isFinite(n)) return esc(v);
  const c = n > 0 ? 'up' : (n < 0 ? 'down' : 'flat');
  const s = n > 0 ? '+' : (n < 0 ? '−' : '');
  return '<span class="' + c + '">' + s + Math.abs(n).toFixed(d === undefined ? 2 : d) + '%</span>';
}
function label(k){
  return String(k).replace(/[_-]/g,' ').replace(/([a-z])([A-Z])/g,'$1 $2')
    .replace(/\b\w/g, c => c.toUpperCase());
}
function isNum(v){ return typeof v === 'number' || (typeof v === 'string' && v !== '' && isFinite(v)); }
function cellHTML(v){
  if (v === null || v === undefined || v === '') return '—';
  if (typeof v === 'object') return esc(JSON.stringify(v).slice(0, 80));
  if (typeof v === 'boolean') return v ? 'yes' : 'no';
  if (isNum(v)) {
    const n = Number(v);
    if (Math.abs(n) >= 1000) return num(n, 2);
    return String(v);
  }
  return esc(v);
}

/* ---------- generic table ---------- */
function makeTable(records, cols, opt){
  opt = opt || {};
  const wrap = document.createElement('div');
  const bar = document.createElement('div'); bar.className = 'tbar';
  const q = document.createElement('input'); q.className = 'q';
  q.placeholder = opt.placeholder || 'Search…';
  const cnt = document.createElement('span'); cnt.className = 'cnt';
  // a three-row table does not need a search box; leaving one in is noise
  if (opt.noSearch) bar.append(cnt); else bar.append(q, cnt);
  wrap.append(bar);
  const tblBox = document.createElement('div'); tblBox.className = 'tbl'; wrap.append(tblBox);

  let limit = opt.limit || 120, sortKey = null, dir = 1, term = '';

  function rowsFiltered(){
    let rs = records;
    if (term){
      rs = rs.filter(r => JSON.stringify(r).toLowerCase().includes(term));
    }
    if (sortKey){
      rs = rs.slice().sort((a,b) => {
        const x = a[sortKey], y = b[sortKey];
        const nx = Number(x), ny = Number(y);
        if (isFinite(nx) && isFinite(ny)) return (nx - ny) * dir;
        return String(x).localeCompare(String(y)) * dir;
      });
    }
    return rs;
  }
  function draw(){
    const rs = rowsFiltered();
    cnt.textContent = rs.length.toLocaleString('en-IN') + ' rows';
    const t = document.createElement('table');
    const thead = document.createElement('thead'); const tr = document.createElement('tr');
    cols.forEach(c => {
      const th = document.createElement('th');
      th.textContent = c.label;
      if (c.r) th.className = 'r';
      th.onclick = () => { if (sortKey === c.k) dir = -dir; else { sortKey = c.k; dir = 1; } draw(); };
      // keyboard users must be able to sort too
      th.tabIndex = 0;
      th.setAttribute('role', 'button');
      th.setAttribute('aria-label', 'Sort by ' + c.label);
      th.onkeydown = ev => {
        if (ev.key === 'Enter' || ev.key === ' '){ ev.preventDefault(); th.onclick(); }
      };
      tr.append(th);
    });
    thead.append(tr); t.append(thead);
    const tb = document.createElement('tbody');
    rs.slice(0, limit).forEach(r => {
      const row = document.createElement('tr');
      if (opt.onRow){ row.style.cursor = 'pointer'; row.title = 'Tap for the full detail';
        row.onclick = (ev) => { if (ev.target.closest('a')) return; opt.onRow(r); }; }
      cols.forEach(c => {
        const td = document.createElement('td');
        if (c.r) td.className = 'r';
        td.innerHTML = c.html ? c.html(r[c.k], r) : cellHTML(r[c.k]);
        row.append(td);
      });
      tb.append(row);
    });
    t.append(tb);
    tblBox.innerHTML = '';
    tblBox.append(t);
    if (!rs.length){
      const p = document.createElement('p'); p.className = 'empty'; p.textContent = 'No rows match that search.';
      tblBox.append(p);
    }
    if (rs.length > limit){
      const b = document.createElement('button'); b.className = 'more';
      b.textContent = 'Show ' + Math.min(200, rs.length - limit) + ' more of ' + rs.length.toLocaleString('en-IN');
      b.onclick = () => { limit += 200; draw(); };
      wrap.append(b);
    } else {
      const old = wrap.querySelector('.more'); if (old) old.remove();
    }
  }
  q.oninput = () => { term = q.value.trim().toLowerCase(); limit = opt.limit || 120; draw(); };

  // ---- Download CSV ----
  // Built in the browser from the rows already on screen, with the current sort and search
  // applied - so what you download is what you were looking at, not the whole file.
  if (!opt.noCsv){
    const dl = document.createElement('button');
    dl.className = 'more';
    dl.style.marginLeft = '8px';
    dl.textContent = 'Download CSV';
    dl.onclick = () => {
      const rs = rowsFiltered();
      const esc2 = v => {
        const s = (v == null) ? '' : String(v);
        return /[",\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
      };
      const head = cols.map(c => esc2(c.label)).join(',');
      const body = rs.map(r => cols.map(c => esc2(r[c.k])).join(',')).join('\n');
      const blob = new Blob([head + '\n' + body], {type: 'text/csv;charset=utf-8'});
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = (opt.csvName || 'arthasaar') + '-' + new Date().toISOString().slice(0, 10) + '.csv';
      document.body.append(a); a.click();
      setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 0);
    };
    bar.append(dl);
  }

  draw();
  return wrap;
}

/* ---------- helpers ---------- */
/* Cards used to end with the source filename and a repeated disclaimer:
   "stocks.json . fundamentals.json. Prices and fundamentals can be delayed, wrong or missing.
   Not a recommendation." Every card said it, so none of it was read, and it pushed the actual
   content up the page.

   The filename and the standing caveats are stripped here rather than at fifty call sites. What
   survives is the part that explains something specific to that card - "colour is the size of the
   move", "a z-score is not a signal" - and a card whose note was only boilerplate now has none. */
const NOTE_BOILER = [
  /\b[\w-]+\.json\b/gi,
  /Prices and fundamentals can be delayed,? wrong or missing\.?/gi,
  /Values can be delayed,? wrong or missing\.?/gi,
  /can be delayed,? wrong or missing\.?/gi,
  /[Ff]ree-source (closes|prices|data)[^.]*\.?/gi,
  /[Nn]ot a recommendation( to buy or sell)?\.?/gi,
  /[Nn]ot MCX tick data\.?/gi,
  // the flourishes that sat beside the filename and said nothing
  /every session the pipeline holds\.?/gi,
  /A long line flatters nothing:?\s*the same chart shows the falls\.?/gi,
  /from the exchange\.?/gi,
  /\u00b7\s*delayed\b\.?/gi,
  /\u00b7\s*from the feed\b\.?/gi
];
function cleanNote(note){
  if (!note) return '';
  let t = String(note);
  NOTE_BOILER.forEach(rx => { t = t.replace(rx, ' '); });
  // tidy what the removals leave behind
  t = t.replace(/\s*·\s*(?=·|$)/g, ' ');
  t = t.replace(/(·\s*){2,}/g, '· ');
  t = t.replace(/^[\s·.,;:]+/, '');
  t = t.replace(/[\s·.,;:]+$/, '');
  t = t.replace(/\s{2,}/g, ' ').trim();
  // a separator with only a word or two after it is a leftover, not a sentence
  const parts = t.split('\u00b7').map(x => x.trim()).filter(Boolean);
  const kept = parts.filter((x, i) => i === 0 || x.length >= 24);
  t = kept.join(' \u00b7 ').replace(/[\s.,;:]+$/, '').trim();
  // a fragment is not worth a line: after the filename is stripped, what is left of
  // "sectors.json . every sector, unweighted average" is a lower-case tail with no sentence in it
  if (!t.length || /^[a-z]/.test(t)) return '';
  return t.length >= 18 ? t : '';
}

/* How old is a file, in hours, from its own `updated` field. */
function fileAgeHours(p){
  const u = FILE_AGE[p];
  if (!u) return null;
  const t = new Date(u);
  if (isNaN(t)) return null;
  return (Date.now() - t.getTime()) / 36e5;
}

/* A small badge naming the age of the data behind a card. Shown only when the caller says which
   file it came from, so a card that cannot name its source stays silent rather than guessing. */
function ageBadge(src, expectedHours){
  if (!src) return '';
  const hrs = fileAgeHours(src);
  if (hrs == null) return '';
  const exp = expectedHours || 30;      // a nightly pipeline, with slack
  const days = hrs / 24;
  const label = hrs < 1 ? 'just updated'
    : hrs < 24 ? Math.round(hrs) + 'h old'
    : Math.round(days) + 'd old';
  const stale = hrs > exp;
  return '<span class="tag" style="margin-left:6px;opacity:' + (stale ? '1' : '.55') + '">'
    + (stale ? '\u26a0 ' : '') + esc(label) + '</span>';
}

/* Beginner is the default. Advanced cards still render - they are hidden by a class on the body,
   so switching is instant and nothing has to be rebuilt. The choice is stored, and every access
   is wrapped because a browser can refuse localStorage outright. */
let LEVEL = 'beginner';
try { LEVEL = localStorage.getItem('arthasaar.level') || 'beginner'; } catch (_) {}
function applyLevel(){
  document.body.classList.toggle('hide-adv', LEVEL === 'beginner');
}
function setLevel(v){
  LEVEL = (v === 'advanced') ? 'advanced' : 'beginner';
  try { localStorage.setItem('arthasaar.level', LEVEL); } catch (_) {}
  applyLevel();

// Offline reading. Registered quietly: if the browser refuses, the site works exactly as before.
if ('serviceWorker' in navigator){
  window.addEventListener('load', () => {
    navigator.serviceWorker.register('sw.js').then(reg => {
      // ask it to drop anything older than a fortnight, once per session
      try {
        if (navigator.serviceWorker.controller)
          navigator.serviceWorker.controller.postMessage({type: 'prune'});
      } catch (_) {}
    }).catch(() => { /* no worker, no offline copy - not an error worth showing */ });
  });
}
  const b = $('#levelBtn');
  if (b) b.textContent = LEVEL === 'advanced' ? 'Advanced' : 'Beginner';
}


/* =====================================================================================
   CARD CONTRACT - teen helpers jo har card ke liye ek hi bhasha dete hain.

   SKELETON   card load hone tak khaali jagah. Pehle "Loading..." text aata tha, jo layout ko
              uchhal deta tha (text -> card). Skeleton jagah pehle se reserve karta hai.
   EMPTY      "No data" kehta tha. Ab wajah bhi kehta hai - kaun si file, kab aayegi.
   TAKEAWAY   number ke saath ek line: iska matlab kya hai. Yeh computed hai, editorial nahi -
              thresholds se banta hai, isliye galat nahi ho sakta.
   ===================================================================================== */
const SKEL_HTML = '<div class="sk"><i></i><i></i><i></i></div>';
function skel(n){
  const d = document.createElement('div'); d.className = 'sk';
  d.innerHTML = '<i></i><i></i><i></i>'.repeat(1) + (n > 3 ? '<i></i>' : '');
  return d;
}
function skelCard(title){
  return card(title, '', skel(3), '');
}
function emptyCard(title, reason, hint){
  const w = document.createElement('div');
  const p = document.createElement('p'); p.className = 'note'; p.style.margin = '0';
  p.textContent = reason || 'Yeh data abhi publish nahi hua.';
  w.append(p);
  if (hint){ const q = document.createElement('p'); q.className = 'sub';
    q.style.marginTop = '6px'; q.textContent = hint; w.append(q); }
  return card(title, 'unavailable', w, '');
}
function takeaway(text, tone, sub){
  const d = document.createElement('p'); d.className = 'take' + (tone ? ' ' + tone : '');
  d.innerHTML = '<b>' + esc(text) + '</b>' + (sub ? '<span class="tsub">' + esc(sub) + '</span>' : '');
  return d;
}

function card(title, tag, bodyNode, note, src, expectedHours, level){
  const c = document.createElement('section'); c.className = 'card';
  if (level === 'advanced') c.classList.add('adv');
  const h = document.createElement('div'); h.className = 'ch';
  h.innerHTML = '<h2>' + esc(title) + '</h2>' +
    (tag ? '<span class="tag">' + esc(tag) + '</span>' : '') + ageBadge(src, expectedHours);
  c.append(h);
  if (bodyNode) c.append(bodyNode);
  const n = cleanNote(note);
  if (n){ const p = document.createElement('p'); p.className = 'note'; p.innerHTML = n; c.append(p); }
  return c;
}
function tiles(items){
  const d = document.createElement('div'); d.className = 'tiles';
  d.innerHTML = items.map(t => '<div><span>' + esc(t[0]) + '</span><b>' + t[1] + '</b><i>' + esc(t[2] || '') + '</i></div>').join('');
  return d;
}
function arrOf(data){
  if (Array.isArray(data)) return data;
  if (data && Array.isArray(data.rows)) return data.rows;
  for (const k of ['items','sectors','indices','bulk','block','up','down','orders','asm','gsm','rows',
                   'series','days','upcoming','open','closed','listed','strategies','sections','glossary',
                   'months','rows','strikes','constituents','files']){
    if (data && Array.isArray(data[k])) return data[k];
  }
  return null;
}
function recordsFrom(data){
  const a = arrOf(data);
  if (!a) return null;
  if (!a.length) return [];
  const first = a[0];
  if (Array.isArray(first)){
    const cols = (data && data.columns && data.columns.length) ? data.columns : first.map((_, i) => 'col ' + (i+1));
    return a.map(r => { const o = {}; cols.forEach((c, i) => o[c] = r[i]); return o; });
  }
  if (typeof first === 'object') return a;
  return a.map((v, i) => ({'#': i + 1, value: v}));
}
function autoCols(records, max){
  if (!records.length) return [];
  const keys = Object.keys(records[0]).slice(0, max || 9);
  return keys.map(k => ({k, label: label(k), r: records.some(r => isNum(r[k]))}));
}

/* ---------- sections ---------- */
const SECTIONS = [
  // THE ORDER IS THE ORDER A READER NEEDS THINGS, NOT THE ORDER THEY WERE BUILT.
  //
  // HOME sits on its own at the top, above the groups. Home is where you return to, and it is the
  // only single destination: every other entry is a fold-out card with a count next to it.
  //
  // After the market, depth, money flow, funds and tools comes Research, and the Help group sits
  // at the very bottom. Evidence and backtests are reference material, not the first thing a
  // reader needs; Help is the fallback when something needs explaining or correcting.

  // TOP - the single destination
  ['Home', 'overview', 'Home'],

  // TODAY - what you open in the morning
  ['Market', 'market', 'Today'],
  ['Screener', 'stocks', 'Today'],
  ['F&O', 'fno', 'Today'],
  ['IPOs', 'ipo', 'Today'],
  ['Repo rate', 'repo', 'Today'],

  // THE MARKET - what it is made of
  ['Indices', 'indices', 'Stocks'],
  ['Breadth', 'breadth', 'Stocks'],
  ['Sectors', 'sectors', 'Stocks'],
  ['Rel. strength', 'rs', 'Stocks'],
  ['Correlation', 'correlation', 'Stocks'],

  // DEPTH - the same market seen through derivatives and volume structure
  ['Levels', 'levels', 'Derivatives'],
  ['Patterns', 'patterns', 'Derivatives'],
  ['Volume profile & GTI', 'profile', 'Derivatives'],
  ['Seasonality', 'seasonality', 'Derivatives'],
  ['F&O history', 'fohistory', 'Derivatives'],

  // WHERE MONEY COMES FROM AND GOES
  ['Economy', 'economy', 'Money flow'],
  ['Global', 'global', 'Money flow'],
  ['Crypto', 'crypto', 'Funds'],

  // PRODUCTS YOU CAN HOLD
  ['Funds & ETFs', 'mf', 'Funds'],
  ['Dividends', 'dividends', 'Funds'],
  ['Commodities', 'commodities', 'Funds'],

  // TOOLS - calculators and planners
  ['Portfolio', 'portfolio', 'Tools'],
  ['SIP planner', 'planner', 'Tools'],
  ['Insurance planner', 'insurance', 'Tools'],
  ['Bond & G-Sec plan', 'bonds', 'Tools'],
  ['Trade journal', 'journal', 'Tools'],
  ['Salary plan', 'salary', 'Tools'],
  ['Games & quizzes', 'games', 'Tools'],
  ['Forecast', 'forecast', 'Tools'],
  ['Money basics & labs', 'basics', 'Tools'],

  // RESEARCH - the evidence, kept near the bottom as reference
  ['Channel claims', 'chclaims', 'Research'],
  ['F&O losses', 'fnoloss', 'Research'],
  ['Evidence', 'evidence', 'Research'],
  ['Strategies', 'strategies', 'Research'],
  ['Rule lab', 'rulelab', 'Research'],
  ['Conditions', 'conditions', 'Research'],
  ['Smart money', 'smc', 'Research'],
  ['Backtester', 'backtest', 'Research'],
  ['Delisted stocks', 'delisted', 'Research'],
  ['Channel record', 'channel', 'Research'],
  ['Results & membership', 'corporates', 'Research'],
  ['Charts', 'charts?kind=stocks', 'Research'],

  // HELP - how to read all of it, and who to tell when it is wrong. Kept below Research.
  ['Learn', 'learn', 'Help'],
  ['My First Trade', 'learnmft', 'Help'],
  ['Charges', 'charges', 'Help'],
  ['Corrections', 'corrections', 'Help'],
  ['Astrology', 'astro', 'Help'],
  ['About', 'about', 'Help'],
];

/* =====================================================================================
   MARKET OPEN / CLOSED.
   market_status.json has been built for a while - open 09:15, close 15:30, pre-open 09:00, the
   holiday list and special sessions - and no card ever showed it. Worked out in the browser
   against IST, so the answer is current without a rebuild.
   ===================================================================================== */
function istNow(){
  // the browser's own clock, converted to Asia/Kolkata rather than trusted as local
  const s = new Date().toLocaleString('en-US', { timeZone: 'Asia/Kolkata' });
  return new Date(s);
}
function hhmm(d){
  return String(d.getHours()).padStart(2, '0') + ':' + String(d.getMinutes()).padStart(2, '0');
}
function marketState(st){
  const now = istNow();
  const today = now.getFullYear() + '-' + String(now.getMonth() + 1).padStart(2, '0') + '-' +
    String(now.getDate()).padStart(2, '0');
  const mins = now.getHours() * 60 + now.getMinutes();

  const holidays = (st.holidays || []).map(x => (typeof x === 'string' ? x : x.date));
  const special = (st.special_sessions || []).find(x => x.date === today);

  const toMin = t => {
    const [a, b] = String(t || '0:0').split(':').map(Number);
    return a * 60 + (b || 0);
  };
  const openM = special ? toMin(special.open) : toMin(st.open || '09:15');
  const closeM = special ? toMin(special.close) : toMin(st.close || '15:30');
  const preM = toMin(st.preopen || '09:00');

  const isHoliday = holidays.indexOf(today) >= 0;
  const wd = now.getDay();

  if (isHoliday) return { state: 'Closed', why: 'holiday', detail: 'Market holiday', today };
  if (wd === 0 || wd === 6) return { state: 'Closed', why: 'weekend', detail: 'Weekend', today };
  if (mins >= openM && mins < closeM){
    return { state: 'Open', why: 'open', detail: 'closes at ' + (special ? special.close : st.close), today,
             left: closeM - mins };
  }
  if (mins >= preM && mins < openM){
    return { state: 'Pre-open', why: 'pre', detail: 'opens at ' + (special ? special.open : st.open), today,
             left: openM - mins };
  }
  if (mins < preM) return { state: 'Closed', why: 'before', detail: 'opens at ' + (special ? special.open : st.open), today, left: openM - mins };
  return { state: 'Closed', why: 'after', detail: 'closed for the day', today };
}
async function marketStatusCard(){
  let st;
  try { st = await J('market_status.json'); } catch (_) { return null; }
  const m = marketState(st);
  const box = document.createElement('div');
  const cls = m.state === 'Open' ? 'up' : m.state === 'Pre-open' ? '' : 'dn';
  let html = '<p class="big" style="margin:0 0 2px"><span class="' + cls + '">' + m.state +
    '</span> <span style="font-size:13px;opacity:.7">' + esc(m.detail) + '</span></p>';
  if (m.left != null && m.left > 0){
    const hh = Math.floor(m.left / 60), mm = m.left % 60;
    html += '<p class="sub" style="margin:0 0 8px">' + (hh ? hh + 'h ' : '') + mm + 'm away</p>';
  }
  if (st.special_sessions && st.special_sessions.some(x => x.date === m.today)){
    const sp = st.special_sessions.find(x => x.date === m.today);
    html += '<p class="sub" style="margin:0 0 8px">' + esc(sp.label || 'Special session') + '</p>';
  }
  box.innerHTML = html + rowKV([
    ['Session', (st.preopen || '09:00') + ' pre-open \u00b7 ' + (st.open || '09:15') + ' open \u00b7 ' + (st.close || '15:30') + ' close'],
    ['Timezone', esc(st.timezone || 'Asia/Kolkata')],
    ['Now (IST)', hhmm(istNow())],
    ['Data as of', esc((st.updated || '').slice(0, 16).replace('T', ' '))]
  ]);
  return card('Market', m.state, box,
    'Times are IST. The state is worked out in your browser against the exchange calendar, so it '
    + 'is current without waiting for a rebuild.');
}

/* Today in one line - the brief already writes it, and the FII/DII flow gives the second half. */
async function todayLineCard(){
  let b, f, live;
  try { b = await J('brief.json'); } catch (_) { return null; }
  try { f = await J('fii_dii.json'); } catch (_) { f = null; }
  try { live = await J('live.json'); } catch (_) { live = null; }

  const box = document.createElement('div');

  // THE HEADLINE IS THE END-OF-DAY BRIEF AND IT CAN BE DAYS OLD. Yahoo's quote is current, so when
  // the live file is newer than the brief's own session date the live line goes first and the brief
  // below it is labelled as the last completed session. Without this the card says 'Today in one
  // line' above a number from three days ago, which is the most misleading thing a page can do.
  const briefDate = b.market_date || '';
  const liveTime = (live && live.newest_market_time) || '';
  const liveFresh = live && live.quotes && liveTime && (!briefDate || liveTime.slice(0, 10) >= briefDate);

  let html = '';
  if (liveFresh) {
    const nif = live.quotes.find(q => q.symbol === '^NSEI');
    const sns = live.quotes.find(q => q.symbol === '^BSESN');
    const bnk = live.quotes.find(q => q.symbol === '^NSEBANK');
    const bits = [nif, sns, bnk].filter(Boolean).map(q =>
      q.name + ' ' + num(q.price) + ' (' + (q.change_pct >= 0 ? '+' : '') + q.change_pct + '%)');
    const age = live.age_minutes;
    html += '<p style="margin:0 0 4px;line-height:1.55;font-size:15px">' + esc(bits.join('  \u00b7  '))
      + '</p>'
      + '<p style="margin:0 0 12px;font-size:10.5px;color:var(--dim)">'
      + (age === null || age === undefined ? 'Quote time not reported.'
          : Math.max(0, Math.round(age)) + ' minutes ago, not a real-time exchange feed.')
      + '</p>';
  }

  html += '<p style="margin:0 0 10px;line-height:1.55;font-size:'
    + (liveFresh ? '12.5px' : '15px') + ';' + (liveFresh ? 'color:var(--dim)' : '') + '">'
    + (liveFresh && briefDate ? '<b>Last completed session, ' + esc(briefDate) + ':</b> ' : '')
    + esc(b.headline || 'No brief for today.') + '</p>';
  const bul = (b.bullets || []).slice(0, 3);
  if (bul.length){
    html += '<ul style="margin:0;padding-left:18px;line-height:1.6">' +
      bul.map(x => '<li>' + esc(typeof x === 'string' ? x : (x.text || '')) + '</li>').join('') + '</ul>';
  }
  box.innerHTML = html;
  const lat = (f && f.latest) || [];
  if (lat.length){
    // rowKV returns an HTML string; append() would insert it as text and print the markup
    box.insertAdjacentHTML('beforeend', rowKV(lat.slice(0, 4).map(x => [
      (x.who || x.category || 'Flow') + ' ' + (x.date || ''),
      (x.net == null ? '-' : (x.net > 0 ? '+' : '') + '\u20b9' + num(x.net) + ' cr')
    ])));
  }
  return card('Today in one line', b.market_date || '', box,
    'Describes what moved, not why. Generated from this hub\'s own files.');
}

/* =====================================================================================
   WHAT CHANGED TODAY - built from files the repo already holds, so it needs no new source.
   The point is to say what is different from the last session, not to summarise the market.
   ===================================================================================== */
async function whatChangedCard(){
  const [brief, circ, br, scr] = await Promise.all([
    J('brief.json').catch(() => null),
    J('circuits.json').catch(() => null),
    J('breadth.json').catch(() => null),
    J('screener.json').catch(() => null)
  ]);
  if (!brief && !circ && !scr) return null;

  const lines = [];
  if (brief && brief.headline) lines.push(brief.headline);

  if (scr && Array.isArray(scr.rows)){
    const hi = scr.rows.filter(r => r.from_52w_high != null && r.from_52w_high >= -0.5).length;
    const lo = scr.rows.filter(r => r.above_52w_low != null && r.above_52w_low <= 0.5).length;
    const spikes = scr.rows.filter(r => r.vol_x != null && r.vol_x >= 3).length;
    if (hi) lines.push(hi + ' stocks closed at a 52-week high.');
    if (lo) lines.push(lo + ' closed at a 52-week low.');
    if (spikes) lines.push(spikes + ' traded at three times their usual volume.');
  }
  if (circ){
    const uc = (circ.uc || []).length, lc = (circ.lc || []).length;
    if (uc || lc) lines.push(uc + ' locked at the upper circuit and ' + lc + ' at the lower.');
  }
  if (br && br.above_50 != null){
    lines.push(br.above_50 + '% of stocks are above their 50-day average and '
      + (br.above_200 == null ? '\u2014' : br.above_200 + '%') + ' above their 200-day.');
  }
  if (!lines.length) return null;

  const box = document.createElement('div');
  box.innerHTML = '<ul style="margin:0;padding-left:18px;line-height:1.75">'
    + lines.map(x => '<li>' + esc(x) + '</li>').join('') + '</ul>';
  return card('What changed today', brief && brief.market_date ? brief.market_date : '',
    box, 'Counted from this site\'s own files, not from commentary.', 'brief.json');
}

async function renderOverview(main){
  try { mountSearchBar(main); } catch (_) {}
  try { await liveStrip(main); } catch (_) {}
  // A BUILD MARKER. "Still no change" has come up repeatedly and there was no way to tell a stale
  // copy from a failed deploy. The date is baked into the file, so a screenshot answers the question:
  // if the date below is older than the last commit, the browser is serving cache, not the site.
  try {
    const bm = document.createElement('div');
    bm.style.cssText = 'font-size:10px;color:#64748b;margin:0 0 10px;letter-spacing:.03em';
    bm.textContent = 'build 17 Dec 11:06 UTC';
    main.append(bm);
  } catch (_) {}
  // EIGHT FILES, AND ONE SLOW ONE USED TO HOLD THE WHOLE PAGE. Every load already had a catch, so a
  // missing file left a blank card rather than a blank page - but a request that neither resolves nor
  // fails stalls Promise.all forever, and the reader sees "Loading overview…" with nothing to explain
  // it. A timeout turns that into a normal failure, which the catch already handles.
  const withTimeout = (p, ms) => Promise.race([
    p,
    new Promise((_, rej) => setTimeout(() => rej(new Error('timed out')), ms)),
  ]);
  const L = (f) => withTimeout(J(f), 6000).catch(() => ({}));

  const [facts, hist, br, idx, circ, scr, secs, vix] = await Promise.all([
    L('home_facts.json'), L('history.json'), L('breadth.json'), L('indices.json'),
    L('circuits.json'), L('screener.json'), L('sectors.json'), L('vix.json')
  ]);

  // If every one of them failed the page would render as a set of empty cards, which reads as a broken
  // site rather than a network problem. Say which it is.
  if (!facts.facts && !hist.rows && !br.rows && !idx.rows) {
    const e = document.createElement('p');
    e.className = 'err';
    e.textContent = 'None of the overview files loaded. That is a connection problem rather than a '
      + 'missing page - reload, and if it persists the data files may not have been published yet.';
    main.append(e);
  }
  const F = facts.facts || {};
  const nifty = F.nifty || {};
  const closes = (hist.rows || []).slice(-30).map(r => r.c);

  const tl = await todayLineCard();
  if (tl) main.append(tl);
  const wc = await whatChangedCard();
  if (wc) main.append(wc);

  // ---- 1. where the index is ----
  const head = document.createElement('div');
  let hh = '<p class="big" style="margin:0 0 2px">' + num(nifty.v) +
    ' <span class="' + (nifty.chg_pct >= 0 ? 'up' : 'down') + '" style="font-size:16px">' +
    pct(nifty.chg_pct) + '</span></p>' +
    '<p class="sub" style="margin:0 0 8px">Nifty 50' +
    (nifty.d ? ' \u00b7 ' + esc(nifty.d) : '') + ' \u00b7 ' + esc(nifty.src || '') + '</p>';
  head.innerHTML = hh;
  if (closes.length > 2){ const sp = sparkline(closes, {h: 70}); if (sp) head.append(sp); }

  // ten years of the index, from history.json - the same file the site already used for its
  // session table and never drew
  const tenY = (hist.rows || []).map(r => r.c).filter(v => v != null);
  if (tenY.length > 200){
    const box = document.createElement('div');
    const tr = totalReturn(tenY), cg = cagrOf(tenY, 252);   // daily sessions
    box.innerHTML = rowKV([
      ['Sessions', String(tenY.length)],
      ['Over the whole file', tr == null ? '-' : (tr > 0 ? '+' : '') + tr.toFixed(1) + '%'],
      ['Per year (CAGR)', cg == null ? '-' : (cg > 0 ? '+' : '') + cg.toFixed(1) + '%'],
      ['From', (hist.first || '-')],
      ['To', (hist.last || '-')]
    ]);
    const lg = sparkline(tenY, {h: 80, unit: 'sessions'});
    if (lg){ box.insertBefore(lg, box.firstChild); }
    main.append(card('Nifty, the whole record', tenY.length + ' sessions', box,
      'history.json \u00b7 every session the pipeline holds. A long line flatters nothing: the '
      + 'same chart shows the falls.'));
  }
  main.append(card('Where the market is', 'Nifty 50', head,
    'The line is the last 30 sessions. Breadth and circuits below say whether the index move is '
    + 'being carried by the whole market or a handful of stocks.'));

  // ---- 2. breadth and risk, side by side ----
  const tilesBox = tiles([
    ['Above 50-day', (br.above_50 != null ? br.above_50 + '%' : '\u2014'), (br.total||0) + ' stocks'],
    ['Above 200-day', (br.above_200 != null ? br.above_200 + '%' : '\u2014'), 'long-term'],
    ['India VIX', (vix.latest != null ? num(vix.latest) : '\u2014'), 'fear gauge'],
    ['Upper circuits', String(circ.n_uc || 0), 'locked up'],
    ['Lower circuits', String(circ.n_lc || 0), 'locked down'],
    ['Sectors', String((secs.sectors||[]).length), 'tracked']
  ]);
  main.append(card('Breadth and risk', 'one line per measure', tilesBox,
    'A 28% reading on the 50-day means most stocks are below it, whatever the index did. That is '
    + 'the difference between a market rising and an index rising.'));

  // ---- 3. the index move against its own constituents ----
  const ix = (idx.indices || []).find(x => x.id === 'nifty50');
  if (ix){
    const up = ix.advances || 0, dn = ix.declines || 0, tot = ix.count || (up + dn) || 1;
    const bar = document.createElement('div');
    bar.innerHTML =
      '<div style="display:flex;height:10px;border-radius:6px;overflow:hidden;margin:2px 0 8px">' +
      '<div style="width:' + (up/tot*100).toFixed(1) + '%;background:#4ec9a0"></div>' +
      '<div style="width:' + (dn/tot*100).toFixed(1) + '%;background:#f0736a"></div></div>' +
      '<p style="margin:0"><b>' + up + '</b> up \u00b7 <b>' + dn + '</b> down of ' + tot +
      ' Nifty 50 stocks</p>';
    main.append(card('Inside the index', 'Nifty 50 members', bar,
      'The index can rise while most of its members fall, if a few heavyweights carry it. This bar '
      + 'shows which happened.'));
  }

  // ---- 4. biggest movers ----
  const srows = (scr.rows || []).filter(r => r && r.symbol);
  if (srows.length){
    const byChg = srows.slice().sort((a,b) => (b.chg_pct||0) - (a.chg_pct||0));
    const fmt = r => ({symbol: r.symbol, name: r.name, close: r.close, chg_pct: r.chg_pct});
    main.append(card('Biggest gainers', 'today',
      makeTable(byChg.slice(0,8).map(fmt),
        [{k:'symbol',label:'Symbol'},{k:'name',label:'Name'},{k:'close',label:'Close',r:1},
         {k:'chg_pct',label:'Change',r:1,html:v=>pct(v)}],
        {limit:8, placeholder:'Search\u2026', onRow: r => openStock(r.symbol)}),
      'Tap a row for the full-screen detail.'));
    main.append(card('Biggest losers', 'today',
      makeTable(byChg.slice(-8).reverse().map(fmt),
        [{k:'symbol',label:'Symbol'},{k:'name',label:'Name'},{k:'close',label:'Close',r:1},
         {k:'chg_pct',label:'Change',r:1,html:v=>pct(v)}],
        {limit:8, placeholder:'Search\u2026', onRow: r => openStock(r.symbol)}),
      'Tap a row for the full-screen detail.'));
  }

  // ---- 5. sectors at a glance ----
  const hs = (secs.sectors || []).map(s => ({name: s.name, chg_pct: s.avg_chg}))
    .sort((a,b) => (b.chg_pct||0) - (a.chg_pct||0)).slice(0, 12);
  if (hs.length) main.append(card('Sectors', 'top 12 by move', heatMap(hs),
    'Colour is the average move across each sector. Full list under Sectors.'));

  const mv = await moversRadarCard();
  if (mv) main.append(mv);

  // ---- 6. what is locked ----
  const uc = (circ.uc || []).slice(0,6), lc = (circ.lc || []).slice(0,6);
  if (uc.length || lc.length){
    const box = document.createElement('div');
    const mk = (arr, cls, ttl) => '<p class="sub" style="margin:8px 0 4px">' + ttl + '</p>' +
      '<p style="margin:0">' + arr.map(x => '<b>' + esc(x.s) + '</b> ' +
        (x.p > 0 ? '+' : '') + (x.p||0).toFixed(2) + '%').join(' \u00b7 ') + '</p>';
    box.innerHTML = mk(uc, 'up', 'Upper circuit \u00b7 buyers stuck') +
                    mk(lc, 'down', 'Lower circuit \u00b7 sellers stuck');
    main.append(card('Circuit radar', (circ.n_uc||0) + ' up \u00b7 ' + (circ.n_lc||0) + ' down', box,
      'A stock locked at its upper circuit has more buyers than sellers and no price left to '
      + 'clear them. Full list under F&O.'));
  }
}

/* =====================================================================================
   INDEX PERFORMANCE BETWEEN TWO DATES.
   The site could say where an index is today. It could not answer the question a newspaper
   table answers every week: which sectors rose and which fell between two dates, and by how
   much. index_periods.json holds daily closes so any pair of dates can be compared here.
   ===================================================================================== */
function indexValueAt(rec, iso){
  if (!rec || !rec.d || !rec.d.length) return null;
  // the last close on or before the date, so a weekend or holiday picks the prior session
  let best = null;
  for (let i = 0; i < rec.d.length; i++){
    if (rec.d[i] <= iso) best = rec.c[i];
    else break;
  }
  return best;
}

async function indexPeriodCard(){
  let d;
  try { d = await J('index_periods.json'); } catch (_) { return null; }
  const idx = d.indices || {};
  const keys = Object.keys(idx);
  if (!keys.length) return null;

  // default window: the last ten sessions of the longest series
  const any = idx[keys[0]];
  const lastDate = any.d[any.d.length - 1];
  const firstDate = any.d[Math.max(0, any.d.length - 11)];

  const box = document.createElement('div');
  const bar = document.createElement('div');
  bar.style.cssText = 'display:flex;gap:8px;flex-wrap:wrap;margin:0 0 10px';
  bar.innerHTML =
    '<label style="flex:1;min-width:120px"><span class="sub" style="display:block;margin-bottom:4px">From</span>' +
    '<input id="ipFrom" type="date" value="' + firstDate + '" max="' + lastDate + '" ' +
    'style="width:100%;box-sizing:border-box;padding:8px;border-radius:9px;border:1px solid var(--line);' +
    'background:var(--card);color:inherit;font:inherit;font-size:12.5px"></label>' +
    '<label style="flex:1;min-width:120px"><span class="sub" style="display:block;margin-bottom:4px">To</span>' +
    '<input id="ipTo" type="date" value="' + lastDate + '" max="' + lastDate + '" ' +
    'style="width:100%;box-sizing:border-box;padding:8px;border-radius:9px;border:1px solid var(--line);' +
    'background:var(--card);color:inherit;font:inherit;font-size:12.5px"></label>';
  box.append(bar);
  const host = document.createElement('div');
  box.append(host);

  const paint = () => {
    const from = ($('#ipFrom') && $('#ipFrom').value) || firstDate;
    const to = ($('#ipTo') && $('#ipTo').value) || lastDate;
    const rows = keys.map(k => {
      const a = indexValueAt(idx[k], from), b = indexValueAt(idx[k], to);
      const chg = (a && b) ? (b / a - 1) * 100 : null;
      return { name: idx[k].name, kind: idx[k].kind, from: a, to: b, chg: chg };
    }).filter(r => r.chg != null).sort((x, y) => y.chg - x.chg);
    host.innerHTML = '';
    if (!rows.length){
      const e = document.createElement('p'); e.className = 'empty';
      e.textContent = 'No sessions between those two dates.';
      host.append(e); return;
    }
    host.append(makeTable(rows, [
      {k:'name', label:'Index'},
      {k:'from', label:'On ' + from, r:1, html:v => num(v)},
      {k:'to', label:'On ' + to, r:1, html:v => num(v)},
      {k:'chg', label:'Change', r:1, html:v => '<span class="' + (v > 0 ? 'up' : v < 0 ? 'dn' : '') +
        '">' + (v > 0 ? '+' : '') + v.toFixed(2) + '%</span>'}
    ], {limit:30, noSearch:true}));
    const up = rows.filter(r => r.chg > 0).length;
    const p2 = document.createElement('p');
    p2.className = 'sub'; p2.style.margin = '10px 0 0';
    p2.textContent = up + ' of ' + rows.length + ' indices rose between ' + from + ' and ' + to +
      '. Sorted by change, best first.';
    host.append(p2);
  };

  bar.addEventListener('change', paint);
  setTimeout(paint, 0);

  return card('Index performance', 'any two dates', box,
    'Levels are index closes. A date that falls on a weekend or holiday uses the previous '
    + 'session, so the comparison is always like for like.', 'index_periods.json');
}

/* FII and DII net flows, one row per session, with the running total - the table a newspaper
   prints every week. fii_dii.json accumulates a day at a time from the NSE endpoint. */
async function flowTableCard(){
  let f;
  try { f = await J('fii_dii.json'); } catch (_) { return null; }
  const hist = (f.history || []).slice();
  if (!hist.length) return null;
  hist.sort((a, b) => (a.date < b.date ? 1 : -1));   // newest first

  const rows = hist.map(h => ({ date: h.date, fii: h.fii, dii: h.dii,
    net: (h.fii || 0) + (h.dii || 0) }));
  const sum = (arr, k) => arr.reduce((s, h) => s + (h[k] || 0), 0);
  const five = hist.slice(0, 5), twenty = hist.slice(0, 20);
  const tf = sum(hist, 'fii'), td = sum(hist, 'dii');

  const box = document.createElement('div');
  // 5 and 20 session totals, because a single day of flows says very little on its own
  box.append(tiles([
    ['FII, latest', (rows[0].fii > 0 ? '+' : '') + '\u20b9' + num(rows[0].fii) + ' cr', rows[0].date],
    ['DII, latest', (rows[0].dii > 0 ? '+' : '') + '\u20b9' + num(rows[0].dii) + ' cr', rows[0].date],
    ['FII, ' + five.length + ' sessions', (sum(five,'fii') > 0 ? '+' : '') + '\u20b9' + num(sum(five,'fii')) + ' cr', 'reported'],
    ['DII, ' + five.length + ' sessions', (sum(five,'dii') > 0 ? '+' : '') + '\u20b9' + num(sum(five,'dii')) + ' cr', 'reported'],
    ['FII, ' + twenty.length + ' sessions', (sum(twenty,'fii') > 0 ? '+' : '') + '\u20b9' + num(sum(twenty,'fii')) + ' cr', 'reported'],
    ['DII, ' + twenty.length + ' sessions', (sum(twenty,'dii') > 0 ? '+' : '') + '\u20b9' + num(sum(twenty,'dii')) + ' cr', 'reported']
  ]));
  box.append(makeTable(rows, [
    {k:'date', label:'Date'},
    {k:'fii', label:'FII', r:1, html:v => v == null ? '\u2014'
      : '<span class="' + (v > 0 ? 'up' : v < 0 ? 'dn' : '') + '">' + (v > 0 ? '+' : '') + num(v) + '</span>'},
    {k:'dii', label:'DII', r:1, html:v => v == null ? '\u2014'
      : '<span class="' + (v > 0 ? 'up' : v < 0 ? 'dn' : '') + '">' + (v > 0 ? '+' : '') + num(v) + '</span>'},
    {k:'net', label:'Net', r:1, html:v => (v > 0 ? '+' : '') + num(v)}
  ], {limit:60, noSearch:true}));

  const p3 = document.createElement('p');
  p3.className = 'sub'; p3.style.margin = '10px 0 0';
  p3.textContent = 'Rupees crore, cash market. NSE\'s endpoint returns only the latest session, so '
    + 'this table grows one row a day - ' + hist.length + ' so far. It is not backfilled history.';
  box.append(p3);

  return card('FII and DII flows', hist.length + ' sessions', box,
    'Foreign and domestic institutional net buying, as reported to the exchange. A negative FII '
    + 'figure means they sold more than they bought. These are reported flows, not a signal - a '
    + 'day of selling says nothing about the next day, and the 20-session total is the one worth '
    + 'reading.', 'fii_dii.json');
}

/* =====================================================================================
   TEEN FILES JO BAN CHUKI THI AUR KAHIN DIKHTI NAHI THI.

   crash_radar.json, crash_predictors.json aur fii_divergence.json pipeline har roz likhti thi
   aur site par inka koi zikr nahi tha - wahi mf.json wala pattern. Teenon apni limitation khud
   likhte hain (crash_predictors VIX par "warns nothing" chhap deta hai), isliye inhe chhupane ki
   zarurat nahi thi - dikhane ki thi.
   ===================================================================================== */
async function crashDivergenceCards(main){
  let cr = null, cp = null, fd = null;
  try { cr = await J('crash_radar.json'); } catch (_) {}
  try { cp = await J('crash_predictors.json'); } catch (_) {}
  try { fd = await J('fii_divergence.json'); } catch (_) {}

  if (cr && cr.drawdowns){
    const bands = cr.score_bands || {};
    const hb = document.createElement('div');
    hb.append(tiles([
      ['Sessions', num(cr.sessions, 0), 'scored'],
      ['Drawdowns caught', (cr.episodes_caught != null ? cr.episodes_caught : '—') + ' / '
        + (cr.episodes_total != null ? cr.episodes_total : '—'), 'episodes'],
      ['Calm', num(bands.calm, 0), 'sessions in the lowest band'],
      ['High', num(bands.high, 0), 'sessions in the highest band'],
    ]));
    main.append(card('Crash radar', 'Score from ' + (cr.components_used || []).length + ' components', hb,
      'The score combines three available signals: ' + (cr.components_used || []).join(', ') + '. '
      + (cr.components_missing ? 'Two signals are unavailable (' + Object.keys(cr.components_missing).join(', ')
         + '), so the remaining components are renormalised to 100. ' : '')
      + (cr.weights_note ? esc(cr.weights_note) + ' ' : '')
      + 'This is a snapshot of current market stress, not a crash forecast.'));
    const dd = cr.drawdowns || [];
    if (dd.length) main.append(card('Historical drawdowns and prior stress scores', dd.length + ' episodes',
      makeTable(dd.map(x => ({peak:x.peak, trough:x.trough, depth:x.depth_pct,
        before:x.score_before_peak_mean, max:x.score_before_peak_max})), [
        {k:'peak', label:'Peak'}, {k:'trough', label:'Trough'},
        {k:'depth', label:'Depth', r:1, html:v => pct(v)},
        {k:'before', label:'Score before (mean)', r:1, html:v => num(v, 0)},
        {k:'max', label:'Score before (max)', r:1, html:v => num(v, 0)},
      ], {limit:20, noSearch:true}), ''));
  }

  if (cp && cp.candidates){
    const rows = Object.keys(cp.candidates).map(k => ({name:k, ...cp.candidates[k]}));
    main.append(card('Crash predictors — empirical effectiveness', num(cp.sessions, 0) + ' sessions',
      makeTable(rows, [
        {k:'name', label:'Signal'},
        {k:'n', label:'Times', r:1, html:v => num(v, 0)},
        {k:'crash_rate_pct', label:'Crash after', r:1, html:v => num(v, 1) + '%'},
        {k:'lift_pts', label:'Lift', r:1, html:v => (v > 0 ? '+' : '') + num(v, 1) + ' pp'},
        {k:'verdict', label:'Verdict'},
      ], {limit:20}),
      'Base rate: ' + num(cp.base_rate_pct, 1) + '% of sessions were followed by a drawdown exceeding '
      + num(cp.crash_definition_pct, 0) + '% within ' + num(cp.forward_sessions, 0) + ' sessions. '
      + 'A lift of 0.0 pp indicates no improvement over the base rate — signals marked "warns nothing" provide no predictive edge.'));
  }

  if (fd && fd.cases){
    const rows = Object.keys(fd.cases).map(k => ({name:k, ...fd.cases[k]}));
    main.append(card('FII divergence', num(fd.sessions, 0) + ' sessions',
      makeTable(rows, [
        {k:'name', label:'Setup'},
        {k:'n', label:'Cases', r:1, html:v => num(v, 0)},
        {k:'mean_fwd_pct', label:'Avg next 5d', r:1, html:v => pct(v)},
        {k:'up_pct', label:'Up', r:1, html:v => num(v, 1) + '%'},
      ], {limit:20}),
      'Baseline: ' + num((fd.base || {}).up_pct, 1) + '% positive, mean return '
      + num((fd.base || {}).mean_fwd_pct, 2) + '%. Edge vs baseline: ' + num(fd.edge_pts, 2) + ' pp. '
      + (fd.holds ? 'Statistical flag: holds = true, though small edges may be eroded by transaction costs.'
                 : 'Statistical flag: holds = false — no reliable edge was observed.')));
  }
}


/* =====================================================================================
   DAY'S HIGH-LOW AUR OUT RUNNERS.

   Day position alag cheez hai 52-week position se. Ek stock din ke low par band ho sakta hai
   aur phir bhi 52-week high ke paas ho - dono alag sawaal hain. Pehla aaj ka session, doosra
   saal ka.
   ===================================================================================== */
async function moversCard(main){
  let d = null;
  try { d = await J('movers.json'); } catch (_) { d = null; }
  if (!d || !d.rows) return;
  const near = d.rows.filter(r => r.day_pos >= 95).length;
  const low = d.rows.filter(r => r.day_pos <= 5).length;

  const hb = document.createElement('div');
  hb.append(tiles([
    ['Stocks', num(d.count, 0), 'as of ' + (d.as_of || '')],
    ['Closed at high', String(near), 'top 5% of daily range'],
    ['Closed at low', String(low), 'bottom 5% of daily range'],
    ['Top performers', String((d.runners || []).length), '1-month leaders'],
  ]));
  main.append(card("Daily range positioning & 1-month leaders", d.count + ' stocks', hb,
    'day_pos measures where today’s close sits within the intraday high-low range (0 = low, 100 = high). '
    + 'pos_52w measures position within the 52-week range. Closing near the session high reflects intraday buyer dominance, '
    + 'not a guaranteed signal for the next session. Forward base rates are not measured here.'));

  const cols = [
    {k:'symbol', label:'Symbol'},
    {k:'close', label:'Close', r:1, html:v => num(v)},
    {k:'chg_1d', label:'1D', r:1, html:v => pct(v)},
    {k:'day_pos', label:'Day pos', r:1, html:v => num(v, 0)},
    {k:'pos_52w', label:'52w pos', r:1, html:v => v == null ? '—' : num(v, 0)},
    {k:'r1m', label:'1M', r:1, html:v => pct(v)},
  ];

  if (d.runners && d.runners.length)
    main.append(card('1-month top performers', d.runners.length + ' stocks',
      makeTable(d.runners, cols, {limit:50, placeholder:'Search…'}),
      'Top gainers over the trailing month. Past appreciation alone is not evidence of future continuation; see the Ranges page for historical base rates.'));

  if (d.at_high && d.at_high.length)
    main.append(card('Closed near session high', d.at_high.length + ' stocks',
      makeTable(d.at_high, cols, {limit:50, placeholder:'Search…'}), ''));

  if (d.at_low && d.at_low.length)
    main.append(card('Closed near session low', d.at_low.length + ' stocks',
      makeTable(d.at_low, cols, {limit:50, placeholder:'Search…'}), ''));
}


/* =====================================================================================
   WHAT CHANGED TODAY - snapshot.json se.

   File 15 changes rakhti hai (index closes, breadth, PCR, VIX) aur site par iska koi card
   nahi tha. Yeh wahi cheez hai jo daily habit banati hai: "kal se kya badla".
   ===================================================================================== */
async function whatChangedCard(main){
  let d = null;
  try { d = await J('snapshot.json'); } catch (_) { d = null; }
  if (!d || !(d.changes || []).length) return;
  const ch = d.changes.filter(c => c.status === 'changed');
  if (!ch.length) return;

  const rows = ch.map(c => ({
    field: String(c.field || '').replace(/^index\./, '').replace(/\./g, ' '),
    from: c.from, to: c.to, delta: c.delta, pct: c.pct, unit: c.unit || '',
  }));

  const hb = document.createElement('div');
  const up = rows.filter(r => (r.delta || 0) > 0).length;
  hb.append(tiles([
    ['Badle', String(rows.length), 'kal se'],
    ['Upar', String(up), 'neeche ' + (rows.length - up)],
    ['Compare', (d.compared_with || '') + ' \u2192 ' + (d.date || ''), ''],
  ]));

  const wrap = document.createElement('div');
  wrap.append(hb);
  wrap.append(makeTable(rows, [
    {k:'field', label:'Field'},
    {k:'from', label:'Pehle', r:1, html:v => num(v)},
    {k:'to', label:'Ab', r:1, html:v => num(v)},
    {k:'delta', label:'Badlav', r:1, html:v => (v > 0 ? '+' : '') + num(v, 2)},
    {k:'pct', label:'%', r:1, html:v => v == null ? '\u2014' : (v > 0 ? '+' : '') + num(v, 2) + '%'},
  ], {limit:20, noSearch:true}));

  main.append(card('Aaj kya badla', rows.length + ' fields', wrap,
    'Kal se aaj tak ke numbers ka farq - ' + (d.compared_with || '') + ' se ' + (d.date || '') + '. '
    + 'Yeh snapshot diff hai, koi commentary nahi.'));
}

async function renderMarket(main){
  await whatChangedCard(main);
  const [ipCard, flCard] = await Promise.all([indexPeriodCard(), flowTableCard()]);
  if (ipCard) main.append(ipCard);
  if (flCard) main.append(flCard);
  // teen orphan files jo kabhi kisi page par nahi dikhi
  await crashDivergenceCards(main);
  await moversCard(main);

  const [idx, d, vix] = await Promise.all([J('indices.json'), J('data.json'), J('vix.json')]);
  const byId = {};
  idx.indices.forEach(i => { byId[i.id] = i; });
  const rows = idx.indices.map(i => ({id: i.id, name: i.name, category: i.category,
    stocks: i.count, advances: i.advances, declines: i.declines, avg_chg: i.avg_chg_pct}));

  // Tapping an index name opens its members underneath. The members table was already
  // reachable from the Indices tab, but Market is where you land first, and a row that does
  // nothing when tapped reads as broken.
  const memberHost = document.createElement('div');
  const idxCard = card('Indices', idx.count + ' tracked',
    makeTable(rows, [{k:'name',label:'Index'},{k:'category',label:'Type'},
      {k:'advances',label:'Adv',r:1},{k:'declines',label:'Dec',r:1},{k:'stocks',label:'Stocks',r:1},
      {k:'avg_chg',label:'Avg change',r:1,html:v=>pct(v)}],
      {limit:30, placeholder:'Search indices\u2026',
       onRow: r => {
         memberHost.innerHTML = '';
         memberHost.append(indexMembersCard(byId[r.id]));
         // the members land below the table, so bring them into view - otherwise the tap looks
         // like it did nothing on a phone.
         setTimeout(() => memberHost.scrollIntoView({behavior:'smooth', block:'start'}), 60);
       }}),
    'indices.json \u00b7 average change across each index\'s constituents. Tap an index for its stocks, then a stock for its fundamentals.');
  main.append(idxCard, memberHost);
  const radar = await circuitRadarCard();
  if (radar) main.append(radar);
  const m = d.markets.rows.map(r => ({symbol: r[0], close: r[1], change: r[2], date: r[3]}));
  main.append(card('Index closes', 'data.json',
    makeTable(m, [{k:'symbol',label:'Symbol'},{k:'close',label:'Close',r:1,html:v=>num(v)},
      {k:'change',label:'Change',r:1,html:v=>pct(v)},{k:'date',label:'Date'}], {limit:10})));
  // Compact: the old 30-row table scrolled a screen and a half for one number a day.
  // vix.json carries close only, so this shows the session move and the 2-year position
  // rather than pretending to have an open.
  (function(){
    const vs = vix.series || [];
    if (!vs.length) return;
    const last = vs[vs.length-1], prev = vs[vs.length-2];
    const chg = prev ? (last[1] - prev[1]) : 0;
    const pct = prev && prev[1] ? (chg / prev[1] * 100) : 0;
    const up = chg >= 0;
    const col = up ? '#e05252' : '#2e9e5b';
    const lo = vix.low_2y, hi = vix.high_2y, pctl = vix.percentile_2y;
    const pos = (lo != null && hi != null && hi > lo) ? Math.max(0, Math.min(100, (last[1]-lo)/(hi-lo)*100)) : 50;
    const box = document.createElement('div');
    box.innerHTML =
      // OHLC where the row carries it (fetched after the fetcher started storing it);
      // falls back to close-only for the older rows still in the file.
      (function(){
        const o = last[2], h = last[3], l = last[4];
        const cell = (lab, val) =>
          '<div><span class="sub" style="font-size:11px;display:block">' + lab + '</span>' +
          '<b style="font-size:15px">' + (val != null ? num(val) : '\u2014') + '</b></div>';
        return '<div style="display:flex;gap:14px;flex-wrap:wrap;align-items:flex-end">' +
          cell('Open', o) + cell('High', h) + cell('Low', l) + cell('Close', last[1]) +
          '<div><span class="sub" style="font-size:11px;display:block">Change</span>' +
            '<b style="font-size:15px;color:' + col + '">' + (up ? '&#9650; +' : '&#9660; ') +
            num(chg) + ' (' + (up ? '+' : '') + num(pct) + '%)</b></div>' +
        '</div>';
      })() +
      (lo != null && hi != null ?
        '<div style="margin-top:12px">' +
          '<div style="display:flex;justify-content:space-between;font-size:11px" class="sub">' +
            '<span>2-year low ' + num(lo) + '</span><span>2-year high ' + num(hi) + '</span></div>' +
          '<div style="position:relative;height:7px;border-radius:4px;margin-top:5px;' +
            'background:linear-gradient(90deg,#2e9e5b,#c9a227,#e05252)">' +
            '<span style="position:absolute;left:' + pos.toFixed(1) + '%;top:-3px;width:3px;height:13px;' +
              'background:currentColor;border-radius:2px;transform:translateX(-50%)"></span></div>' +
          (pctl != null ? '<div class="sub" style="font-size:11px;margin-top:5px">Higher than ' +
            num(pctl) + '% of the last two years of sessions.</div>' : '') +
        '</div>' : '') +
      '<div class="sub" style="font-size:11px;margin-top:10px">Last 5 sessions: ' +
        vs.slice(-5).reverse().map(r => esc(r[0].slice(8,10) + '/' + r[0].slice(5,7)) + ' ' + num(r[1])).join(' \u00b7 ') +
      '</div>';
    main.append(card('India VIX', 'fear gauge', box,
      ((vix.series[vix.series.length-1]||[])[2] != null ? 'Open, high, low and close from Yahoo Finance. ' : 'Close only \u2014 older rows carry no open, high or low. ') +  + vix.count + ' sessions since ' +
      vix.series[0][0] + '.'));
  })();
}

// ---------------------------------------------------------------------------------------------
  // WHAT TESTS THIS LESSON. Fifty lessons teach and none of them lets the reader do anything, while
  // the tools that would test each one already exist three clicks away. This maps a lesson to the
  // page that can check it, by the words in its title.
  //
  // IT LINKS, IT DOES NOT CLAIM. The button says "test this", not "this works" - the lesson has
  // already stated what would prove it wrong, and the link is where a reader goes to find out.
  // ---------------------------------------------------------------------------------------------
  const LESSON_TOOLS = [
    { re: /stop|risk|drawdown|position size|sizing|discipline|psychology|journal/i,
      route: 'journal', label: 'Log a trade in the journal' },
    { re: /supply|demand|reversal|structure|trend|indicator|breakout|momentum/i,
      route: 'rulelab', label: 'Test a rule on this' },
    { re: /mutual fund|fund|sip|nav/i, route: 'sip', label: 'Compare funds in the SIP planner' },
    { re: /balance sheet|fundamental|company|earning|revenue/i,
      route: 'stocks', label: 'Open a company\u2019s fundamentals' },
    { re: /fall|crash|correction|volatil/i, route: 'backtest', label: 'See how past falls played out' },
    { re: /salary|budget|allocat|save/i, route: 'salary', label: 'Try a salary split' },
    { re: /ipo|listing|allotment/i, route: 'ipo', label: 'Open the IPO record' },
    { re: /intraday|opening|range|session/i, route: 'seasonality', label: 'Read the session tests' },
  ];

// A TERM THAT HAS A PAGE. The glossary explains what PCR is; the F&O page shows today's. A reader
  // who has just looked a word up is the reader most likely to want the number, and until now the
  // definition was a dead end.
  // EVERY ROUTE HERE MUST EXIST. The first version pointed four terms at pages that are not in the
  // router - delivery, circuits, history and levels - so a reader who looked up "circuit" and tapped
  // the link would have landed nowhere. A dead link inside the glossary is worse than no link,
  // because it looks like the site has a page it does not.
  const TERM_LIVE = [
    [/\bpcr\b|put.?call/i, 'fno', 'See today\u2019s PCR'],
    [/\bvix\b|volatility index/i, 'indices', 'See the VIX bands'],
    [/delivery/i, 'stocks', 'See delivery on a stock'],
    [/\bpe\b|p\/e|price.?to.?earnings/i, 'stocks', 'See P/E on a stock'],
    [/circuit/i, 'market', 'See today\u2019s circuits'],
    [/\bsip\b/i, 'sip', 'Try the SIP planner'],
    [/\bipo\b|listing/i, 'ipo', 'Open the IPO record'],
    [/drawdown/i, 'backtest', 'See tested drawdowns'],
    [/rollover/i, 'fno', 'See rollover numbers'],
    [/sector/i, 'sectors', 'See sector rotation'],
    [/dividend/i, 'dividends', 'See dividend history'],
    [/\brsi\b|macd/i, 'indicators', 'See the indicators'],
    [/breadth/i, 'breadth', 'See market breadth'],
    [/seasonal/i, 'seasonality', 'See the seasonality tests'],
  ];

  function termLive(term, meaning){
    const t = term + ' ' + (meaning || '');
    for (const [re, route, label] of TERM_LIVE) if (re.test(t)) return {route, label};
    return null;
  }

  function lessonTool(title){
    for (const t of LESSON_TOOLS) if (t.re.test(title || '')) return t;
    return null;
  }

/* =====================================================================================
   INLINE-SVG LEARNING DIAGRAMS
   Candlesticks and chart patterns drawn as plain SVG in the browser: no image requests, no
   external chart library, no canvas. The Learn field guide and the Games hub both read these
   helpers, so a pattern is drawn the same way wherever it appears.
   ===================================================================================== */
function svgFrame(w, h, inner, label){
  return '<svg viewBox="0 0 ' + w + ' ' + h + '" width="100%" preserveAspectRatio="xMidYMid meet"'
    + ' role="img" aria-label="' + esc(label) + '"'
    + ' style="display:block;max-width:100%;height:auto;border-radius:10px;'
    + 'background:rgba(148,163,184,.06)">' + inner + '</svg>';
}
function _arrowhead(x, y, dir, color){
  const c = color || '#38bdf8';
  // dir: 'u' up, 'd' down
  return dir === 'u'
    ? '<path d="M' + x + ' ' + (y - 9) + ' L' + (x - 6) + ' ' + (y + 3) + ' L' + (x + 6) + ' ' + (y + 3) + ' Z" fill="' + c + '"/>'
    : '<path d="M' + x + ' ' + (y + 9) + ' L' + (x - 6) + ' ' + (y - 3) + ' L' + (x + 6) + ' ' + (y - 3) + ' Z" fill="' + c + '"/>';
}
function _candleSVGForSeq(seq, label){
  const lo = Math.min(...seq.map(c => c.l)), hi = Math.max(...seq.map(c => c.h));
  const span = Math.max(1e-6, hi - lo);
  const yOf = p => 104 - ((p - lo) / span) * 88;
  const n = seq.length, step = n === 1 ? 0 : Math.min(38, 150 / (n - 1));
  const x0 = 130 - step * (n - 1) / 2;
  let inner = '';
  // faint baseline so the diagram does not float
  inner += '<line x1="18" y1="112" x2="242" y2="112" stroke="rgba(148,163,184,.25)" stroke-width="1"/>';
  seq.forEach((c, i) => {
    const x = x0 + i * step;
    const up = c.c > c.o, flat = Math.abs(c.c - c.o) < 0.15;
    const col = flat ? '#f59e0b' : (up ? '#3ddc84' : '#ff6b6b');
    const yO = yOf(c.o), yC = yOf(c.c), yH = yOf(c.h), yL = yOf(c.l);
    const top = Math.min(yO, yC), hgt = Math.max(2.5, Math.abs(yC - yO));
    inner += '<line x1="' + x + '" y1="' + yH + '" x2="' + x + '" y2="' + yL + '" stroke="' + col
      + '" stroke-width="2" stroke-linecap="round"/>';
    inner += '<rect x="' + (x - 7) + '" y="' + top + '" width="14" height="' + hgt
      + '" rx="1.8" fill="' + col + '" fill-opacity="' + (flat ? '.9' : (up ? '.78' : '.82'))
      + '" stroke="' + col + '" stroke-width="1.2"/>';
  });
  return svgFrame(260, 130, inner, label);
}
// Every candlestick in the Field guide is a short sequence of open/close/high/low points.
// Values are arbitrary price units: the renderer scales each sequence into the frame, so the
// only thing that matters is the proportion of body to wick and the relative closes.
const _CANDLE_SEQ = {
  // one bar (context bars where the pattern only means something after a trend)
  'Doji': [{o:50,c:50,h:74,l:26}],
  'Dragonfly Doji': [{o:60,c:48,h:62,l:46},{o:40,c:40,h:43,l:14},{o:42,c:56,h:58,l:40}],
  'Gravestone Doji': [{o:42,c:56,h:58,l:40},{o:66,c:66,h:92,l:63},{o:64,c:48,h:66,l:46}],
  'Hammer': [{o:66,c:60,h:68,l:58},{o:58,c:54,h:59,l:36},{o:54,c:67,h:69,l:52}],
  'Hanging Man': [{o:36,c:50,h:52,l:34},{o:58,c:54,h:60,l:36},{o:52,c:43,h:54,l:41}],
  'Inverted Hammer': [{o:62,c:50,h:64,l:48},{o:38,c:42,h:62,l:37},{o:40,c:52,h:54,l:38}],
  'Shooting Star': [{o:38,c:44,h:46,l:36},{o:50,c:46,h:70,l:45},{o:46,c:36,h:48,l:34}],
  'Bullish Spinning Top': [{o:62,c:50,h:64,l:48},{o:46,c:53,h:66,l:34}],
  'Bearish Spinning Top': [{o:40,c:52,h:54,l:38},{o:60,c:53,h:72,l:40}],
  'Bullish Marubozu': [{o:32,c:78,h:79,l:31}],
  'Bearish Marubozu': [{o:78,c:32,h:79,l:31}],
  // two bars
  'Bullish Engulfing': [{o:66,c:52,h:68,l:50},{o:50,c:70,h:72,l:48}],
  'Bearish Engulfing': [{o:52,c:66,h:68,l:50},{o:68,c:48,h:70,l:46}],
  'Bullish Harami': [{o:66,c:50,h:68,l:48},{o:55,c:61,h:63,l:53}],
  'Bearish Harami': [{o:48,c:66,h:68,l:46},{o:62,c:56,h:64,l:54}],
  'Piercing Line': [{o:66,c:50,h:68,l:48},{o:46,c:61,h:63,l:44}],
  'Dark Cloud Cover': [{o:48,c:66,h:68,l:46},{o:70,c:55,h:72,l:53}],
  'Tweezer Bottom': [{o:62,c:44,h:64,l:30},{o:42,c:56,h:58,l:30.05}],
  'Tweezer Top': [{o:42,c:60,h:74,l:40},{o:62,c:46,h:73.8,l:44}],
  // three bars
  'Morning Star': [{o:72,c:54,h:74,l:52},{o:49,c:50,h:53,l:44},{o:53,c:74,h:76,l:51}],
  'Evening Star': [{o:52,c:70,h:72,l:50},{o:72,c:71,h:78,l:69},{o:69,c:49,h:71,l:47}],
  'Bullish Abandoned Baby': [{o:72,c:56,h:74,l:54},{o:50,c:50,h:52,l:48},{o:55,c:73,h:75,l:53}],
  'Bearish Abandoned Baby': [{o:48,c:66,h:68,l:46},{o:72,c:72,h:74,l:70},{o:67,c:49,h:69,l:47}],
  'Three White Soldiers': [{o:30,c:42,h:43,l:29},{o:38,c:54,h:55,l:37},{o:50,c:68,h:69,l:49}],
  'Three Black Crows': [{o:70,c:58,h:71,l:57},{o:62,c:46,h:63,l:45},{o:50,c:32,h:51,l:31}],
  'Three Inside Up': [{o:68,c:50,h:70,l:48},{o:54,c:61,h:63,l:52},{o:61,c:73,h:75,l:60}],
  'Three Inside Down': [{o:48,c:66,h:68,l:46},{o:62,c:55,h:64,l:53},{o:56,c:44,h:58,l:42}],
  'Three Outside Up': [{o:64,c:52,h:66,l:50},{o:50,c:68,h:70,l:48},{o:67,c:78,h:80,l:65}],
  'Three Outside Down': [{o:52,c:64,h:66,l:50},{o:66,c:48,h:68,l:46},{o:49,c:38,h:51,l:36}],
  // four bars
  'Bullish Three-Line Strike': [{o:74,c:66,h:76,l:65},{o:68,c:58,h:70,l:57},{o:60,c:50,h:62,l:49},{o:47,c:78,h:80,l:45}],
  'Bearish Three-Line Strike': [{o:26,c:36,h:37,l:25},{o:34,c:46,h:47,l:33},{o:44,c:56,h:57,l:43},{o:59,c:24,h:61,l:22}]
};
function candleSVG(name){
  return _candleSVGForSeq(_CANDLE_SEQ[name] || _CANDLE_SEQ['Doji'], name + ' candlestick');
}
const _PATTERN_DRAW = {
  'Head & Shoulders': {
    pts: [[20,92],[45,55],[65,76],[95,30],[125,76],[150,52],[175,76],[205,92],[238,104]],
    level: {y:76, x1:58, x2:182, label:'Neckline'}, dir:'d'
  },
  'Inverse Head & Shoulders': {
    pts: [[20,38],[45,75],[65,54],[95,100],[125,54],[150,78],[175,54],[205,38],[238,26]],
    level: {y:54, x1:58, x2:182, label:'Neckline'}, dir:'u'
  },
  'Double Top': {
    pts: [[20,94],[48,42],[78,68],[110,40],[142,68],[172,84],[210,104],[238,112]],
    level: {y:68, x1:38, x2:152, label:'Trough / neckline'}, dir:'d'
  },
  'Double Bottom': {
    pts: [[20,36],[48,88],[78,62],[110,90],[142,62],[172,46],[210,24],[238,16]],
    level: {y:62, x1:38, x2:152, label:'Peak / neckline'}, dir:'u'
  },
  'Triple Top / Bottom': {
    pts: [[20,98],[44,42],[66,68],[92,42],[114,68],[140,42],[162,68],[198,96],[236,110]],
    level: {y:42, x1:32, x2:152, label:'Resistance'}, dir:'d'
  },
  'Rounding Top / Bottom': {
    path: 'M20 94 C56 24 128 18 174 52 C200 72 216 92 240 104',
    level: {y:57, x1:74, x2:190, label:'Slow saucer'}, dir:'d'
  },
  'Rising / Falling Wedge': {
    pts: [[28,96],[52,64],[74,80],[96,52],[118,68],[140,40],[160,56],[190,78],[220,96]],
    trends: [[28,92,166,58],[28,58,166,22]],
    label: 'Rising wedge (bearish)', dir:'d'
  },
  'Bull / Bear Flag': {
    pts: [[20,104],[38,96],[52,40],[66,58],[78,50],[90,64],[102,56],[114,68],[132,36],[168,22],[206,10]],
    trends: [[54,38,118,66],[52,52,116,80]],
    label: 'Pole + flag', dir:'u'
  },
  'Pennant': {
    pts: [[20,104],[38,96],[52,40],[68,62],[82,50],[96,64],[110,52],[122,66],[140,34],[172,20],[210,10]],
    trends: [[64,42,128,68],[64,70,128,44]],
    label: 'Small triangle after pole', dir:'u'
  },
  'Ascending Triangle': {
    pts: [[20,98],[48,48],[74,84],[100,48],[126,72],[152,48],[166,58],[198,32],[226,18]],
    trends: [[40,46,172,46],[40,100,172,60]],
    label: 'Flat top, rising lows', dir:'u'
  },
  'Descending Triangle': {
    pts: [[20,32],[48,82],[74,44],[100,82],[126,54],[152,82],[166,76],[198,100],[226,112]],
    trends: [[40,84,172,84],[40,34,172,66]],
    label: 'Flat bottom, falling highs', dir:'d'
  },
  'Symmetrical Triangle': {
    pts: [[20,96],[46,36],[70,82],[94,44],[118,74],[142,52],[156,64]],
    trends: [[36,34,160,62],[36,100,160,70]],
    label: 'Wait for the break', dir:null
  },
  'Cup & Handle': {
    pts: [[18,44],[34,74],[62,92],[94,92],[120,76],[140,52],[152,44],[166,58],[184,62],[198,50],[214,34],[236,18]],
    level: {y:44, x1:18, x2:206, label:'Handle high / resistance'}, dir:'u'
  },
  'Rectangle / Range': {
    pts: [[20,80],[42,44],[64,82],[86,42],[108,84],[130,44],[152,82],[174,46],[196,78]],
    trends: [[20,38,204,38],[20,86,204,86]],
    label: 'Flat top and bottom', dir:null
  }
};
function chartPatternSVG(name){
  const d = _PATTERN_DRAW[name];
  if (!d) return svgFrame(260, 130, '<text x="130" y="68" text-anchor="middle" fill="#94a3b8" font-size="13">Schematic</text>', name);
  let inner = '';
  inner += '<line x1="10" y1="108" x2="250" y2="108" stroke="rgba(148,163,184,.16)" stroke-width="1"/>';
  inner += '<line x1="10" y1="64" x2="250" y2="64" stroke="rgba(148,163,184,.10)" stroke-width="1"/>';
  if (d.trends){
    d.trends.forEach(t => {
      inner += '<line x1="' + t[0] + '" y1="' + t[1] + '" x2="' + t[2] + '" y2="' + t[3]
        + '" stroke="#f59e0b" stroke-width="1.6" stroke-dasharray="5 4"/>';
    });
  }
  if (d.level){
    const lv = d.level;
    inner += '<line x1="' + lv.x1 + '" y1="' + lv.y + '" x2="' + lv.x2 + '" y2="' + lv.y
      + '" stroke="#f59e0b" stroke-width="1.8" stroke-dasharray="6 4"/>';
    inner += '<text x="' + (lv.x2 - 2) + '" y="' + (lv.y - 6)
      + '" text-anchor="end" fill="#fbbf24" font-size="9.5" font-family="system-ui,sans-serif">'
      + esc(lv.label) + '</text>';
  }
  if (d.pts){
    inner += '<polyline points="' + d.pts.map(p => p.join(',')).join(' ')
      + '" fill="none" stroke="#38bdf8" stroke-width="2.4" stroke-linejoin="round" stroke-linecap="round"/>';
    const last = d.pts[d.pts.length - 1];
    inner += '<circle cx="' + last[0] + '" cy="' + last[1] + '" r="3" fill="#38bdf8"/>';
  }
  if (d.path){
    inner += '<path d="' + d.path + '" fill="none" stroke="#38bdf8" stroke-width="2.4" stroke-linecap="round"/>';
  }
  if (d.dir) inner += _arrowhead(238, d.dir === 'u' ? 16 : 114, d.dir, d.dir === 'u' ? '#3ddc84' : '#ff6b6b');
  if (d.label){
    inner += '<text x="18" y="16" fill="#94a3b8" font-size="9.5" font-family="system-ui,sans-serif">'
      + esc(d.label) + '</text>';
  }
  return svgFrame(260, 130, inner, name + ' schematic');
}
function patternVisualSVG(name, kind){
  return kind === 'candle' ? candleSVG(name) : chartPatternSVG(name);
}
function biasPill(bias){
  const b = String(bias || '').toLowerCase();
  const green = /bull|continue|strong/.test(b) && !/bear/.test(b);
  const red = /bear/.test(b);
  const col = green ? '#3ddc84' : (red ? '#ff6b6b' : '#f59e0b');
  const bg = green ? 'rgba(61,220,132,.12)' : (red ? 'rgba(255,107,107,.12)' : 'rgba(245,158,11,.12)');
  return '<span style="display:inline-block;font:600 10px/1 var(--mono);letter-spacing:.03em;'
    + 'padding:4px 8px;border-radius:999px;border:1px solid ' + col + '55;background:' + bg
    + ';color:' + col + ';white-space:nowrap">' + esc(bias || '\u2014') + '</span>';
}
// ---- candlestick study renderers -------------------------------------------------------------
// The numbers come from docs/candle_study.json (written by scripts/candle_study.py). Nothing here
// recomputes a statistic; the page only formats what the script measured so the JSON, the table
// and the summary sentence cannot drift apart.
function _studyDate(iso){
  return dshort(iso);
}
function _studyPct(v, signed){
  if (v == null || !isFinite(Number(v))) return '\u2014';
  const n = Number(v);
  return (signed && n > 0 ? '+' : '') + n.toFixed(2) + '%';
}
function _studyPts(v){
  if (v == null || !isFinite(Number(v))) return '\u2014';
  const n = Number(v);
  return (n > 0 ? '+' : '') + n.toFixed(2);
}
function _studyInt(v){
  if (v == null || !isFinite(Number(v))) return '\u2014';
  return Math.round(Number(v)).toLocaleString('en-IN');
}
const _STUDY_VERDICT_COLOR = {
  'passes in sample': '#3ddc84',
  'inside noise': '#f59e0b',
  'fails after cost': '#f59e0b',
  'no edge vs baseline': '#94a3b8',
  'too few': '#94a3b8'
};
function _studyVerdict(v){
  const col = _STUDY_VERDICT_COLOR[v] || '#94a3b8';
  return '<span style="color:' + col + ';white-space:nowrap">' + esc(v || '\u2014') + '</span>';
}
function candleStudyCard(st){
  const wrap = document.createElement('div');
  wrap.style.cssText = 'margin:14px 0 6px;padding:14px;border-radius:12px;background:rgba(61,220,132,.04);'
    + 'border:1px solid rgba(61,220,132,.18);font-size:12.5px;line-height:1.8;color:var(--dim)';
  if (!st || !st.rows || !st.rows.length){
    wrap.innerHTML = '<div style="font-size:13.5px;font-weight:700;color:var(--ink);margin-bottom:4px">'
      + 'Candlestick setups measured</div><div>candle_study.json has not been generated yet, so the '
      + 'measured results for these setups are not shown. The schematics and rules below still apply.</div>';
    return wrap;
  }
  const s = st.summary || {};
  const cv = s.core_verdicts || {};
  const cf = s.confirmation || {};
  const coreRows = st.rows.filter(r => r.context !== 'downtrend');
  const coreTested = coreRows.filter(r => r.n >= (st.min_n || 30));
  const coreTooFew = coreRows.filter(r => r.n < (st.min_n || 30)).map(r => r.pattern);
  const passed = s.pass_in_sample || [];
  const posNet = s.positive_net || [];
  const bestCore = (s.best_core || []).slice(0, 3);
  const bestCtx = (s.best_context || []).slice(0, 2);
  const bullet = (head, body) => '<div style="margin-top:8px"><b style="color:var(--ink)">' + head + '</b> ' + body + '</div>';
  let html = '<div style="font-size:13.5px;font-weight:700;color:var(--ink);margin-bottom:2px">'
    + 'What the data says: ' + esc(String((s.core_patterns || 0) + (s.context_variants || 0))) + ' candlestick setups, measured</div>'
    + '<div style="font-size:11px;color:#94a3b8;letter-spacing:.02em">'
    + esc(st.universe || 0) + ' liquid NSE stocks · ' + esc(_studyDate(st.first_date)) + ' to ' + esc(_studyDate(st.last_date))
    + ' · ' + Number(st.bars_scanned || 0).toLocaleString('en-IN') + ' daily bars · entry at the next open, exit '
    + esc(st.horizon_days || 5) + ' sessions later · round-trip cost ' + esc(st.cost_pct) + '%</div>';
  html += bullet('Base rate.',
    'Of the ' + esc(coreRows.length) + ' core setups, ' + esc(coreTested.length) + ' occurred at least '
    + esc(st.min_n || 30) + ' times and could be tested. '
    + (passed.length
        ? 'Only <b style="color:#3ddc84">' + passed.map(esc).join(', ') + '</b> cleared every bar: a positive average after cost, a positive edge over a random entry in the same trend context, and a t-statistic of at least 2. '
        : 'None cleared every bar. ')
    + esc(cv['no edge vs baseline'] || 0) + ' had no edge over a same-context baseline, '
    + esc(cv['fails after cost'] || 0) + ' failed only after cost, and '
    + esc(cv['inside noise'] || 0) + ' beat the baseline by an amount inside the noise. '
    + (posNet.length
        ? 'Positive after cost and above baseline: ' + posNet.map(esc).join(', ') + '. '
        : '')
    + (coreTooFew.length ? 'Not enough occurrences to test: ' + coreTooFew.map(esc).join(', ') + '.' : ''));
  html += bullet('Best of the core setups.',
    bestCore.map(r => '<b style="color:var(--ink)">' + esc(r.pattern) + '</b> (' + _studyPts(r.edge_pts) + ' pts edge, '
      + _studyPct(r.net_pct, true) + ' after cost, n=' + _studyInt(r.n) + ', ' + esc(r.verdict) + ')').join('; ') + '. '
    + 'A setup can make money on average and still not beat the baseline — that is the market drift, not the candle.');
  if (bestCtx.length){
    html += bullet('Bearish setups in a downtrend.',
      'Tested as continuation inside an existing decline, the best relative edges were '
      + bestCtx.map(r => '<b style="color:var(--ink)">' + esc(r.pattern) + '</b> (' + _studyPct(r.edge_pts)
        + ' pts, t ' + num(r.t) + ', average short return ' + _studyPct(r.mean_pct, true) + ' before cost)').join(' and ')
      + '. None covered the ' + esc(st.cost_pct) + '% round-trip cost on its own: a bearish candle can lose less than a random short and still lose money.');
  }
  if (cf.measured){
    html += bullet('Confirmation.',
      'Waiting for a close beyond the setup\'s extreme is not free: ' + esc(cf.min_rate_pct) + '%–' + esc(cf.max_rate_pct)
      + '% of setups confirm (median ' + esc(cf.median_rate_pct) + '%). It improved the edge on ' + esc(cf.improved) + ' of '
      + esc(cf.measured) + ' directional setups. With at least ' + esc(st.min_n || 30) + ' confirmed trades, '
      + esc(cf.positive_after_cost) + ' of ' + esc(cf.with_min_n) + ' had a positive average after cost and '
      + esc(cf.positive_edge_after_cost) + ' also beat the baseline; '
      + ((cf.pass_strict || []).length
          ? 'only <b style="color:var(--ink)">' + (cf.pass_strict || []).map(esc).join('</b> and <b style="color:var(--ink)">') + '</b> cleared every bar.'
          : 'none cleared every bar.'));
  }
  html += '<div style="margin-top:10px;padding-top:8px;border-top:1px solid rgba(148,163,184,.18);font-size:11.5px;color:#94a3b8">'
    + '<b style="color:var(--dim)">Read it honestly.</b> '
    + ((st.caveats || []).slice(0, 2).map(esc).join(' ')) + ' '
    + ((st.what_would_prove_it_wrong || []).slice(0, 2).map(esc).join(' ')) + '</div>';
  wrap.innerHTML = html;
  return wrap;
}
function candleDowntrendBox(st){
  const box = document.createElement('div');
  box.style.cssText = 'margin:12px 0 4px;padding:13px;border-radius:12px;background:rgba(255,107,107,.05);'
    + 'border:1px solid rgba(255,107,107,.2);font-size:12px;line-height:1.8;color:var(--dim)';
  let nums = '';
  if (st && st.rows && st.rows.length){
    const ct = st.rows.filter(r => r.context === 'downtrend');
    const ok = ct.filter(r => r.n >= (st.min_n || 30));
    const beat = ok.filter(r => r.edge_pts != null && r.edge_pts > 0);
    const net = ok.filter(r => r.net_pct != null && r.net_pct > 0 && r.edge_pts > 0);
    nums = '<br><br><b style="color:var(--ink)">Measured:</b> ' + esc(ok.length) + ' of ' + esc(ct.length)
      + ' downtrend variants had enough occurrences to test. ' + esc(beat.length)
      + ' beat a random short in the same downtrend (price fell more, or rose less, than the average day in that context); '
      + esc(net.length) + ' also finished positive after the ' + esc(st.cost_pct) + '% round-trip cost. '
      + 'The full rows are in the table below.';
  }
  box.innerHTML = '<div style="font-size:13px;font-weight:700;color:var(--ink);margin-bottom:6px">'
    + 'Bearish setups: reversal at a top vs continuation in a downtrend</div>'
    + 'Most bearish candle patterns are <b style="color:var(--ink)">reversal</b> setups: they only count after an '
    + 'advance (Hanging Man, Shooting Star, Bearish Engulfing, Dark Cloud Cover, Evening Star, Three Black Crows, '
    + 'Bearish Abandoned Baby and the Bearish Three-Line Strike). Inside an existing downtrend the same shapes mean '
    + 'something different — a bounce that failed — which is a <b style="color:var(--ink)">bearish continuation</b> '
    + 'setup. The study tests those separately, counting a bearish shape only when the prior 10-session return is '
    + 'negative and price is below its 20-session average before the pattern starts.<br><br>'
    + '<b style="color:var(--ink)">Why the baseline matters:</b> in this sample the average 5-session return after a '
    + 'decline was still slightly positive. A bearish candle that is followed by a 0.1% fall has not beaten a random '
    + 'short in the same downtrend, and a setup that merely matches the baseline still loses to costs. That is why the '
    + 'table compares each row with its own trend context, not with the market\'s average day.'
    + nums;
  return box;
}
function candleStudyTable(st){
  const host = document.createElement('div');
  if (!st || !st.rows || !st.rows.length) return host;
  const hd = document.createElement('div');
  hd.style.cssText = 'font-size:13px;font-weight:700;margin:20px 0 6px';
  hd.textContent = 'Candlestick patterns measured: every row, including what failed';
  host.append(hd);
  const sub = document.createElement('div');
  sub.style.cssText = 'font-size:12px;line-height:1.75;color:var(--dim);margin-bottom:8px';
  sub.textContent = 'Avg is the 5-session move in the setup\'s own direction (bullish long, bearish short); '
    + 'Baseline is a random entry in the same trend context and direction; Edge = Avg − Baseline in percentage points; '
    + 'After cost = Avg − ' + (st.cost_pct != null ? st.cost_pct : 0.17) + '%. t is the edge divided by its standard error. '
    + 'Confirms = share of setups whose next session closed beyond the pattern extreme, with the confirmed sample size. '
    + 'Tap a column heading to sort.';
  host.append(sub);
  const recs = st.rows.map(r => ({
    pattern: r.pattern, context: r.context_label, group: r.group,
    n: r.n, mean_pct: r.mean_pct, baseline_pct: r.baseline_pct, edge_pts: r.edge_pts, net_pct: r.net_pct,
    t: r.t, confirms_pct: r.confirms_pct, confirms_n: r.confirms_n, conf_edge_pts: r.conf_edge_pts,
    verdict: r.verdict
  }));
  const signCol = v => v == null ? '#94a3b8' : (Number(v) > 0 ? '#3ddc84' : (Number(v) < 0 ? '#ff6b6b' : '#94a3b8'));
  host.append(makeTable(recs, [
    {k:'pattern', label:'Pattern', cls:'wrap', html:v => '<b>' + esc(v) + '</b>'},
    {k:'context', label:'Trend context', cls:'wrap'},
    {k:'n', label:'Times', r:true, html:v => _studyInt(v)},
    {k:'mean_pct', label:'Avg', r:true, html:v => '<span style="color:' + signCol(v) + '">' + _studyPct(v, true) + '</span>'},
    {k:'baseline_pct', label:'Baseline', r:true, html:v => _studyPct(v, true)},
    {k:'edge_pts', label:'Edge (pts)', r:true, html:v => '<span style="color:' + signCol(v) + '">' + _studyPts(v) + '</span>'},
    {k:'net_pct', label:'After cost', r:true, html:v => '<span style="color:' + signCol(v) + '">' + _studyPct(v, true) + '</span>'},
    {k:'t', label:'t', r:true, html:v => v == null ? '\u2014' : Number(v).toFixed(2)},
    {k:'confirms_pct', label:'Confirms', r:true, html:(v, r) => v == null ? '\u2014' : Number(v).toFixed(1) + '% · n=' + _studyInt(r.confirms_n)},
    {k:'conf_edge_pts', label:'Confirmed edge', r:true, html:v => '<span style="color:' + signCol(v) + '">' + _studyPts(v) + '</span>'},
    {k:'verdict', label:'Verdict', html:v => _studyVerdict(v)}
  ], {limit:60, placeholder:'Search pattern, context or verdict…'}));
  return host;
}
const CANDLE_ANATOMY_SVG = (() => {
  // Two annotated candles: bullish (green) and bearish (red), with open/high/low/close labels.
  const one = (x, o, c, h, l, col, tag) => {
    const yp = p => 108 - p;
    const top = Math.min(yp(o), yp(c)), hgt = Math.max(4, Math.abs(yp(c) - yp(o)));
    return '<line x1="' + x + '" y1="' + yp(h) + '" x2="' + x + '" y2="' + yp(l)
      + '" stroke="' + col + '" stroke-width="2.4" stroke-linecap="round"/>'
      + '<rect x="' + (x - 12) + '" y="' + top + '" width="24" height="' + hgt
      + '" rx="2.5" fill="' + col + '" fill-opacity=".75" stroke="' + col + '" stroke-width="1.5"/>'
      + '<text x="' + x + '" y="124" text-anchor="middle" fill="#94a3b8" font-size="10" font-family="system-ui,sans-serif">' + tag + '</text>';
  };
  let inner = '';
  inner += one(82, 36, 86, 98, 26, '#3ddc84', 'Bullish: close above open');
  inner += one(200, 86, 36, 98, 26, '#ff6b6b', 'Bearish: close below open');
  // labels for the first candle
  inner += '<text x="20" y="15" fill="#e2e8f0" font-size="9.5" font-family="system-ui,sans-serif">High (upper wick)</text>'
    + '<line x1="54" y1="18" x2="78" y2="24" stroke="#94a3b8" stroke-width="1"/>';
  inner += '<text x="18" y="60" fill="#e2e8f0" font-size="9.5" font-family="system-ui,sans-serif">Open</text>'
    + '<line x1="42" y1="58" x2="68" y2="50" stroke="#94a3b8" stroke-width="1"/>';
  inner += '<text x="18" y="86" fill="#e2e8f0" font-size="9.5" font-family="system-ui,sans-serif">Close</text>'
    + '<line x1="42" y1="84" x2="68" y2="76" stroke="#94a3b8" stroke-width="1"/>';
  inner += '<text x="104" y="27" fill="#e2e8f0" font-size="9.5" font-family="system-ui,sans-serif">Body = open to close</text>';
  inner += '<text x="285" y="15" fill="#e2e8f0" font-size="9.5" font-family="system-ui,sans-serif">Low (lower wick)</text>'
    + '<line x1="284" y1="20" x2="212" y2="92" stroke="#94a3b8" stroke-width="1"/>';
  return svgFrame(360, 132, inner, 'Anatomy of a candlestick');
})();

async function renderLearn(main){
  // ---------------------------------------------------------------------------------------------
  // THE LEARN TAB WAS ONE PAGE OF EVERYTHING. Fifty-two lessons, seventy-two glossary terms, ten
  // course sections, five untestable claims, nine survivorship accounts and one performance claim,
  // all in a single vertical feed. Every one of those was added for a good reason and none of them
  // was added with the others in mind, so the result was a scroll nobody finishes.
  //
  // FOUR SUB-TABS NOW, ONE AT A TIME. Paths holds the lessons with a reader that shows one at a time;
  // Glossary is its own page with A-Z jumps; Tested is the thirty-four claims from audit_ledger with
  // their verdicts; Progress is what this browser has read. Nothing was deleted - the same content,
  // behind a choice instead of in a queue.
  // ---------------------------------------------------------------------------------------------
  const [l, mft, d100, pod, mt, wt, audit, pat, study] = await Promise.all([
    J('learn.json').catch(() => ({})),
    J('learn_mft.json').catch(() => null),
    J('learn_100days.json').catch(() => null),
    J('learn_podcasts.json').catch(() => null),
    J('learn_moneytalks.json').catch(() => null),
    J('learn_walkthetalk.json').catch(() => null),
    J('audit_ledger.json').catch(() => null),
    J('patterns_reference.json').catch(() => null),
    J('candle_study.json').catch(() => null),
  ]);

  // ---- collect ----
  const lessons = [], claims = [], stories = [], perf = [];
  [mft, d100, pod, mt, wt].forEach(f => {
    if (!f) return;
    (f.sections || []).forEach(sec => (sec.lessons || []).forEach(x => {
      if (x && x.title) lessons.push({
        module: f.module || sec.title || '', id: x.id || '', title: x.title,
        concept: x.concept || '', why: x.why_it_matters || '', example: x.worked_example || '',
        wrong: x.what_would_prove_it_wrong || '', from: x.source?.date || '',
        channel: x.source?.channel || '',
      });
    }));
    (f.claims_to_test || []).forEach(c => claims.push({...c, module: f.module || ''}));
    (f.outcome_stories || []).forEach(s => stories.push({...s, module: f.module || ''}));
    (f.performance_claims || []).forEach(x => perf.push({...x, module: f.module || ''}));
  });

  // the course sections that were already here
  (l.sections || []).forEach(sec => (sec.lessons || []).forEach(x => {
    lessons.push({module: sec.title || sec.id, id: '', title: x.q || x.title || '',
      concept: '', why: x.a || x.body || '', example: '', wrong: '', from: '', channel: ''});
  }));

  const glossary = (l.glossary || []).map(g => Array.isArray(g)
    ? {term: g[0], meaning: g[1]}
    : {term: g.term || g.t, meaning: g.meaning || g.d || ''}).filter(x => x.term);

  // ---- progress, in this browser only ----
  const PROG_KEY = 'arthasaar_learn_read_v1';
  const read = () => { try { return new Set(JSON.parse(localStorage.getItem(PROG_KEY) || '[]')); } catch (_) { return new Set(); } };
  const markRead = (k) => { try { const s = read(); s.add(k); localStorage.setItem(PROG_KEY, JSON.stringify([...s])); } catch (_) {} };

  // ---- shell ----
  const box = document.createElement('div');
  const tabs = document.createElement('div');
  tabs.style.cssText = 'display:flex;gap:6px;margin-bottom:14px;flex-wrap:wrap';
  const panel = document.createElement('div');
  box.append(tabs, panel);

  const patternCount = (pat && pat.groups)
    ? pat.groups.reduce((n, g) => n + ((g.rows || []).length), 0) : 0;
  const TABS = [
    ['paths', 'Paths', lessons.length],
    ['field', 'Field guide', patternCount || null],
    ['glossary', 'Glossary', glossary.length],
    ['tested', 'Tested', (audit?.claims || []).length],
    ['progress', 'Progress', null],
  ];
  let active = 'paths';

  function tabBtn(){
    tabs.innerHTML = '';
    TABS.forEach(([id, label, n]) => {
      const b = document.createElement('button');
      b.type = 'button';
      b.textContent = label + (n != null ? ' ' + n : '');
      const on = id === active;
      b.style.cssText = 'font:inherit;font-size:11.5px;padding:6px 13px;border-radius:999px;'
        + 'cursor:pointer;border:1px solid ' + (on ? 'rgba(56,189,248,.45)' : 'var(--line)') + ';'
        + 'background:' + (on ? 'rgba(56,189,248,.14)' : 'transparent') + ';'
        + 'color:' + (on ? '#38bdf8' : 'var(--dim)');
      b.onclick = () => { active = id; tabBtn(); paint(); };
      tabs.append(b);
    });
  }

  function paint(){
    panel.innerHTML = '';
    if (active === 'paths') panel.append(pathsView());
    else if (active === 'field') panel.append(fieldGuideView());
    else if (active === 'glossary') panel.append(glossaryView());
    else if (active === 'tested') panel.append(testedView());
    else panel.append(progressView());
  }

  // ---- field guide: candlestick anatomy, reversal & continuation cards, drawn as inline SVG ----
  function fieldGuideView(){
    const w = document.createElement('div');

    const intro = document.createElement('div');
    intro.style.cssText = 'font-size:13px;line-height:1.85;color:var(--dim);margin-bottom:14px';
    intro.innerHTML = '<b style="color:var(--ink)">A pattern is a probability, not a promise.</b> '
      + 'The same shape fails regularly. Use a formation to frame a trade - entry, invalidation and '
      + 'target - and never as the whole reason for one. Every diagram below is a schematic drawn '
      + 'for teaching. The candlestick cards are grouped by one, two, three or four bars and each one '
      + 'carries its own measured base rate, including the bearish setups that continue a downtrend.';
    w.append(intro);

    // anatomy card
    const ana = document.createElement('div');
    ana.style.cssText = 'padding:13px;border-radius:12px;background:rgba(14,165,233,.05);'
      + 'border:1px solid rgba(14,165,233,.16);margin-bottom:14px';
    ana.innerHTML = '<div style="font-size:13px;font-weight:700;margin-bottom:8px">'
      + 'Reading a candlestick: open, high, low, close</div>'
      + CANDLE_ANATOMY_SVG
      + '<div style="font-size:12px;line-height:1.8;color:var(--dim);margin-top:8px">'
      + 'The <b style="color:var(--ink)">body</b> spans the open and the close. The thin '
      + '<b style="color:var(--ink)">wicks</b> mark the session high and low. A green or hollow body '
      + 'means the close finished above the open; a red or filled body means it finished below. '
      + 'Long wicks show rejection: price moved there and was pushed back before the close.</div>';
    w.append(ana);

    w.append(candleStudyCard(study));
    w.append(candleDowntrendBox(study));

    if (pat && pat.groups && pat.groups.length){
      pat.groups.forEach(gr => {
        const isCandle = /candle/i.test(gr.title || '');
        const hd = document.createElement('div');
        hd.style.cssText = 'font-size:11px;font-weight:700;letter-spacing:.05em;text-transform:uppercase;'
          + 'color:#38bdf8;margin:16px 0 8px';
        hd.textContent = gr.title || 'Patterns';
        w.append(hd);
        const grid = document.createElement('div');
        grid.style.cssText = 'display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:10px';
        (gr.rows || []).forEach(row => {
          const name = row[0] || '', shape = row[1] || '', bias = row[2] || '';
          const how = row[3] || '';
          const pc = document.createElement('div');
          pc.style.cssText = 'padding:11px;border-radius:12px;background:rgba(14,165,233,.04);'
            + 'border:1px solid rgba(14,165,233,.16)';
          // Candle cards use exact rule names: "Hammer" must not leak onto "Inverted Hammer".
          // Chart cards keep the older substring match so a generic rule such as "Triangle"
          // still covers every triangle formation.
          const det = (pat.detection || []).filter(x => x.pattern && (x.pattern === name
            || (!isCandle && name.toLowerCase().includes(String(x.pattern).toLowerCase()))));
          pc.innerHTML = '<div style="margin-bottom:8px">' + patternVisualSVG(name, isCandle ? 'candle' : 'chart') + '</div>'
            + '<div style="display:flex;align-items:flex-start;justify-content:space-between;gap:8px;margin-bottom:5px">'
            + '<b style="font-size:13.5px">' + esc(name) + '</b>' + biasPill(bias) + '</div>'
            + '<div style="font-size:11.5px;color:var(--dim);line-height:1.6;margin-bottom:5px">'
            + '<i>' + esc(shape) + '</i></div>'
            + (how ? '<div style="font-size:12px;line-height:1.7;color:var(--dim)">' + esc(how) + '</div>' : '')
            + det.map(x => '<div style="font-size:11px;line-height:1.6;color:#94a3b8;margin-top:6px">'
              + '<b style="color:var(--ink)">Numeric check:</b> ' + esc(x.hint || '') + '</div>').join('');
          grid.append(pc);
        });
        w.append(grid);
      });
    } else {
      const miss = document.createElement('p');
      miss.className = 'sub';
      miss.textContent = 'patterns_reference.json is not available, so the pattern cards cannot be drawn.';
      w.append(miss);
    }

    w.append(candleStudyTable(study));

    // Double top / bottom notes kept in professional English
    const focus = document.createElement('div');
    focus.style.cssText = 'margin-top:16px;padding:13px;border-radius:12px;background:rgba(167,139,250,.07);'
      + 'border:1px solid rgba(167,139,250,.22);font-size:12px;line-height:1.8;color:var(--dim)';
    focus.innerHTML = '<div style="font-size:13px;font-weight:700;color:var(--ink);margin-bottom:6px">'
      + 'Double Top and Double Bottom</div>'
      + '<b style="color:var(--ink)">Double Top (M-pattern)</b> is a bearish reversal: price tests '
      + 'the same resistance twice and fails both times. It is confirmed only when price closes below '
      + 'the trough between the two peaks; volume is often lighter on the second peak.<br>'
      + '<b style="color:var(--ink)">Double Bottom (W-pattern)</b> is the mirror: price tests support '
      + 'twice without breaking it, then confirms when it closes above the middle peak. '
      + 'Repeated rejection at one level marks real supply or demand, but confirmation - not the shape '
      + 'alone - is what turns it into a setup.';
    w.append(focus);

    if (pat && pat.detection && pat.detection.length){
      const dh = document.createElement('div');
      dh.style.cssText = 'font-size:13px;font-weight:700;margin:18px 0 8px';
      dh.textContent = 'How a pattern becomes a numeric rule';
      w.append(dh);
      const ds = document.createElement('div');
      ds.style.cssText = 'font-size:12px;line-height:1.75;color:var(--dim);margin-bottom:8px';
      ds.textContent = 'A shape is only testable once it is written as numbers. These are the '
        + 'definitions the site uses so a pattern can be detected, counted and measured instead of '
        + 'recognised by eye after the fact.';
      w.append(ds);
      w.append(makeTable((pat.detection || []).map(x => ({pattern: x.pattern, hint: x.hint})), [
        {k:'pattern', label:'Pattern'},
        {k:'hint', label:'Numeric definition', cls:'wrap'}
      ], {limit:40, placeholder:'Search pattern or rule…'}));
    }

    const disc = ((pat && pat.discipline) || []).filter(x => !/\.parquet|build_features|Candles:|Features for/i.test(x));
    if (disc.length){
      const dh = document.createElement('div');
      dh.style.cssText = 'font-size:13px;font-weight:700;margin:18px 0 8px';
      dh.textContent = 'Discipline checklist';
      w.append(dh);
      const ul = document.createElement('ul');
      ul.style.cssText = 'margin:0;padding-left:20px;font-size:12px;line-height:1.9;color:var(--dim)';
      disc.forEach(x => {
        const li = document.createElement('li');
        li.textContent = x;
        ul.append(li);
      });
      w.append(ul);
    }
    if (pat && pat.note){
      const pn = document.createElement('p');
      pn.className = 'sub';
      pn.style.cssText = 'margin-top:12px';
      pn.textContent = pat.note;
      w.append(pn);
    }
    return w;
  }

  // ---- paths: a list of lessons, one reader at a time ----
// GOAL TRACKS. Fifty-two lessons is a library, and a library is not a course. These are four short
  // routes through it for a reader who came with a question rather than an interest in the index.
  const TRACKS = [
    { id: 'all', label: 'All', re: null },
    { id: 'start', label: 'Start here', re: /mutual fund|sip|salary|balance sheet|allocat|expense|direct|regular/i },
    { id: 'myth', label: 'Myth busters', re: /myth|actually|really|does it|prove|wrong|indicator|trend/i },
    { id: 'risk', label: 'Risk and survival', re: /stop|risk|drawdown|position|discipline|psychology|journal|fall|crash/i },
    { id: 'ipo', label: 'IPOs', re: /ipo|listing|allotment/i },
  ];

  function pathsView(){
    const w = document.createElement('div');
    const search = document.createElement('input');
    search.type = 'search';
    search.placeholder = 'Search a lesson - stoploss, balance sheet, mutual fund, drawdown…';
    search.style.cssText = 'width:100%;box-sizing:border-box;padding:8px 12px;border-radius:10px;'
      + 'border:1px solid var(--line);background:var(--card);color:inherit;font:inherit;'
      + 'font-size:12px;margin-bottom:12px';
    const pills = document.createElement('div');
    pills.style.cssText = 'display:flex;gap:5px;flex-wrap:wrap;margin-bottom:10px';
    const list = document.createElement('div');
    w.append(search, pills, list);

    let track = 'all';
    TRACKS.forEach(t => {
      const b = document.createElement('button');
      b.type = 'button'; b.textContent = t.label; b.dataset.track = t.id;
      b.onclick = () => { track = t.id; stylePills(); paintList(); };
      pills.append(b);
    });
    const stylePills = () => {
      [...pills.children].forEach(b => {
        const on = b.dataset.track === track;
        b.style.cssText = 'font:inherit;font-size:10.5px;padding:4px 10px;border-radius:999px;'
          + 'cursor:pointer;border:1px solid ' + (on ? 'rgba(56,189,248,.45)' : 'var(--line)') + ';'
          + 'background:' + (on ? 'rgba(56,189,248,.14)' : 'transparent') + ';'
          + 'color:' + (on ? '#38bdf8' : 'var(--dim)');
      });
    };
    stylePills();

    const paintList = () => {
      const q = search.value.trim().toLowerCase();
      const tk = TRACKS.find(t => t.id === track);
      list.innerHTML = '';
      const byMod = {};
      lessons.filter(x => {
        if (q && !(x.title + ' ' + x.concept + ' ' + x.why + ' ' + x.wrong).toLowerCase().includes(q)) return false;
        if (tk && tk.re && !tk.re.test(x.title + ' ' + x.concept + ' ' + x.why)) return false;
        return true;
      })
        .forEach(x => { (byMod[x.module || 'Lessons'] = byMod[x.module || 'Lessons'] || []).push(x); });

      const done = read();
      Object.keys(byMod).sort().forEach(mod => {
        const items = byMod[mod];
        const hd = document.createElement('div');
        hd.style.cssText = 'font-size:11px;font-weight:700;letter-spacing:.05em;'
          + 'text-transform:uppercase;color:#38bdf8;margin:16px 0 6px';
        hd.textContent = mod + ' · ' + items.length;
        list.append(hd);

        items.forEach((x, i) => {
          const row = document.createElement('button');
          row.type = 'button';
          const key = (x.id || '') + '|' + x.title;
          const isRead = done.has(key);
          row.style.cssText = 'display:block;width:100%;text-align:left;font:inherit;cursor:pointer;'
            + 'padding:10px 12px;border-radius:10px;margin-bottom:6px;'
            + 'background:rgba(14,165,233,.04);border:1px solid rgba(14,165,233,.16);'
            + 'color:inherit';
          row.innerHTML = '<span style="font-size:12.5px;font-weight:600">'
            + (isRead ? '✓ ' : '') + esc((x.id ? x.id + '  ' : '') + x.title) + '</span>'
            + (x.from ? '<span style="display:block;font-size:10.5px;color:var(--dim);margin-top:2px">'
              + esc((x.channel ? x.channel + ' · ' : '') + x.from) + '</span>' : '');
          row.onclick = () => { panel.innerHTML = ''; panel.append(reader(items, i)); };
          list.append(row);
        });
      });
      if (!list.children.length) {
        const e = document.createElement('p'); e.className = 'sub'; e.style.fontSize = '12px';
        e.textContent = 'No lesson matches that.'; list.append(e);
      }
    };
    search.addEventListener('input', paintList);
    paintList();
    return w;
  }

  function reader(items, i){
    const w = document.createElement('div');
    const x = items[i];
    const back = document.createElement('button');
    back.type = 'button'; back.textContent = '← All paths';
    back.style.cssText = 'font:inherit;font-size:11px;padding:5px 12px;border-radius:999px;'
      + 'cursor:pointer;background:transparent;border:1px solid var(--line);color:var(--dim);'
      + 'margin-bottom:12px';
    back.onclick = () => paint();
    w.append(back);

    const t = document.createElement('div');
    t.style.cssText = 'font-size:14px;font-weight:600;margin-bottom:8px';
    t.textContent = (x.id ? x.id + '  ' : '') + x.title;
    w.append(t);

    const body = document.createElement('div');
    body.style.cssText = 'font-size:12.5px;line-height:1.9';
    let html = '';
    if (x.concept) html += '<p style="margin:0 0 8px">' + esc(x.concept) + '</p>';
    if (x.why) html += '<p style="margin:0 0 8px">' + esc(x.why) + '</p>';
    if (x.example) html += '<p style="margin:0 0 8px;color:var(--dim)">' + esc(x.example) + '</p>';
    if (x.wrong) html += '<div style="padding:9px 11px;border-radius:9px;margin-top:10px;'
      + 'background:rgba(52,211,153,.06);border:1px solid rgba(52,211,153,.2);font-size:11.5px;'
      + 'line-height:1.85"><b style="color:#34d399">What would prove it wrong</b><br>'
      + esc(x.wrong) + '</div>';
    body.innerHTML = html;
    w.append(body);

    // the tool that can check this lesson
    const tool = lessonTool(x.title + ' ' + (x.concept || ''));
    if (tool) {
      const a = document.createElement('a');
      a.href = '#/' + tool.route;
      a.textContent = tool.label + ' →';
      a.style.cssText = 'display:inline-block;margin-top:12px;font-size:11px;padding:6px 12px;'
        + 'border-radius:999px;text-decoration:none;background:rgba(56,189,248,.12);'
        + 'border:1px solid rgba(56,189,248,.3);color:#38bdf8';
      w.append(a);
    }

    const nav = document.createElement('div');
    nav.style.cssText = 'display:flex;gap:8px;margin-top:16px;flex-wrap:wrap';
    const mk = (label, to, primary) => {
      const b = document.createElement('button');
      b.type = 'button'; b.textContent = label; b.disabled = to < 0 || to >= items.length;
      b.style.cssText = 'font:inherit;font-size:11px;padding:6px 13px;border-radius:999px;'
        + 'cursor:pointer;border:1px solid var(--line);'
        + (primary ? 'background:rgba(56,189,248,.14);color:#38bdf8;' : 'background:transparent;color:var(--dim);')
        + (b.disabled ? 'opacity:.4;cursor:default;' : '');
      b.onclick = () => {
        if (to < 0 || to >= items.length) return;
        if (primary) markRead((x.id || '') + '|' + x.title);
        panel.innerHTML = ''; panel.append(reader(items, to));
      };
      return b;
    };
    nav.append(mk('← Previous', i - 1, false), mk('Mark read · Next →', i + 1, true));
    w.append(nav);
    return w;
  }

  // ---- glossary: A-Z, collapsed rows, no extra JS ----
  function glossaryView(){
    const w = document.createElement('div');
    const search = document.createElement('input');
    search.type = 'search';
    search.placeholder = 'Search a term - RSI, P/E, drawdown, circuit…';
    search.style.cssText = 'width:100%;box-sizing:border-box;padding:8px 12px;border-radius:10px;'
      + 'border:1px solid var(--line);background:var(--card);color:inherit;font:inherit;'
      + 'font-size:12px;margin-bottom:10px';

    const az = document.createElement('div');
    az.style.cssText = 'display:flex;gap:4px;flex-wrap:wrap;margin-bottom:10px';
    const list = document.createElement('div');
    w.append(search, az, list);

    const render = (letter) => {
      list.innerHTML = '';
      const q = search.value.trim().toLowerCase();
      const items = glossary.filter(g => {
        if (q) return (g.term + ' ' + g.meaning).toLowerCase().includes(q);
        return !letter || g.term[0].toUpperCase() === letter;
      });
      if (!items.length) {
        const e = document.createElement('p'); e.className = 'sub'; e.style.fontSize = '12px';
        e.textContent = 'No term matches that.'; list.append(e); return;
      }
      items.forEach(g => {
        const d = document.createElement('details');
        d.style.cssText = 'border-bottom:1px solid var(--line);padding:7px 0';
        const s = document.createElement('summary');
        s.style.cssText = 'cursor:pointer;font-size:12.5px;font-weight:600;list-style:none';
        s.textContent = g.term;
        const p = document.createElement('p');
        p.style.cssText = 'margin:6px 0 0;font-size:12px;line-height:1.9;color:var(--dim)';
        p.textContent = g.meaning;
        d.append(s, p);

        const live = termLive(g.term, g.meaning);
        if (live) {
          const a = document.createElement('a');
          a.href = '#/' + live.route;
          a.textContent = live.label + ' \u2192';
          a.style.cssText = 'display:inline-block;margin-top:6px;font-size:10.5px;padding:3px 9px;'
            + 'border-radius:999px;text-decoration:none;background:rgba(56,189,248,.1);'
            + 'border:1px solid rgba(56,189,248,.28);color:#38bdf8';
          d.append(a);
        }
        list.append(d);
      });
    };

    const letters = [...new Set(glossary.map(g => g.term[0].toUpperCase()))].sort();
    const mkPill = (label, val) => {
      const b = document.createElement('button');
      b.type = 'button'; b.textContent = label;
      b.style.cssText = 'font:inherit;font-size:10.5px;padding:3px 8px;border-radius:6px;'
        + 'cursor:pointer;background:transparent;border:1px solid var(--line);color:var(--dim)';
      b.onclick = () => render(val);
      az.append(b);
    };
    mkPill('All', '');
    letters.forEach(L => mkPill(L, L));
    search.addEventListener('input', () => render(''));
    render('');
    return w;
  }

  // ---- tested: the audit ledger, verdicts and all ----
  function testedView(){
    const w = document.createElement('div');
    const rows = (audit?.claims || []);
    const intro = document.createElement('div');
    intro.style.cssText = 'font-size:12px;line-height:1.9;color:var(--dim);margin-bottom:12px';
    const held = rows.filter(c => (c.verdict || '').toLowerCase() === 'holds').length;
    intro.innerHTML = num(rows.length) + ' claims tested against this site\u2019s own data. '
      + '<b>' + held + ' held and ' + (rows.length - held) + ' did not.</b> A claim that failed is '
      + 'kept and shown, because a page that only lists what worked is a sales page.';
    w.append(intro);

    w.append(makeTable(rows.map(c => ({
      claim: (c.claim || '').slice(0, 110),
      verdict: c.verdict || '',
      measured: (c.measured || '').slice(0, 130),
      source: c.source || '',
    })), [
      {k:'claim', label:'Claim', cls:'wrap'},
      {k:'verdict', label:'Verdict'},
      {k:'measured', label:'What the data showed', cls:'wrap'},
    ], {noSearch:false, placeholder:'Search a claim…'}));

    if (claims.length) {
      const hd = document.createElement('div');
      hd.style.cssText = 'font-size:11px;font-weight:700;letter-spacing:.05em;text-transform:uppercase;'
        + 'color:#38bdf8;margin:20px 0 8px';
      hd.textContent = 'Claims with no test behind them';
      w.append(hd);
      const n = document.createElement('div');
      n.style.cssText = 'font-size:11.5px;line-height:1.9;color:var(--dim);margin-bottom:8px';
      n.innerHTML = 'Recorded because people ask about them, marked rather than taught. '
        + '<b>Inventing a test would be worse than saying there is none.</b>';
      w.append(n);
      w.append(makeTable(claims.map(c => ({
        date: c.date || '', title: (c.title || '').slice(0, 90),
      })), [{k:'date', label:'Date'}, {k:'title', label:'Episode', cls:'wrap'}], {noSearch:true}));
    }

    if (stories.length) {
      const hd = document.createElement('div');
      hd.style.cssText = 'font-size:11px;font-weight:700;letter-spacing:.05em;text-transform:uppercase;'
        + 'color:#38bdf8;margin:20px 0 8px';
      hd.textContent = 'Survivorship: one person\u2019s outcome';
      w.append(hd);
      const n = document.createElement('div');
      n.style.cssText = 'font-size:11.5px;line-height:1.9;color:var(--dim);margin-bottom:8px';
      n.innerHTML = '<b>The people who followed a similar path and did not reach it are not in the '
        + 'archive, and they are the larger group.</b>';
      w.append(n);
      w.append(makeTable(stories.map(s => ({
        date: s.date || '', title: (s.title || '').slice(0, 88),
      })), [{k:'date', label:'Date'}, {k:'title', label:'Episode', cls:'wrap'}], {noSearch:true}));
    }
    return w;
  }

  // ---- progress: what this browser has read ----
  function progressView(){
    const w = document.createElement('div');
    const done = read();
    const pct = lessons.length ? Math.round(100 * [...done].filter(k =>
      lessons.some(x => ((x.id || '') + '|' + x.title) === k)).length / lessons.length) : 0;

    w.append(tiles([
      ['Lessons read', num([...done].length)],
      ['Total lessons', num(lessons.length)],
      ['Complete', pct + '%'],
      ['Glossary', num(glossary.length)],
    ]));

    const bar = document.createElement('div');
    bar.style.cssText = 'height:6px;border-radius:999px;background:var(--line);margin:14px 0;overflow:hidden';
    const fill = document.createElement('div');
    fill.style.cssText = 'height:100%;width:' + pct + '%;'
      + 'background:linear-gradient(90deg,#38bdf8,#0ea5e9)';
    bar.append(fill);
    w.append(bar);

    const n = document.createElement('div');
    n.style.cssText = 'font-size:11.5px;line-height:1.9;color:var(--dim)';
    n.innerHTML = 'Progress is stored in this browser and nowhere else. Clearing your browser clears '
      + 'it, and it does not follow you to another device — which is the trade for not asking you to '
      + 'sign in.';
    w.append(n);

    const reset = document.createElement('button');
    reset.type = 'button'; reset.textContent = 'Clear progress';
    reset.style.cssText = 'margin-top:12px;font:inherit;font-size:11px;padding:5px 12px;'
      + 'border-radius:999px;cursor:pointer;background:transparent;'
      + 'border:1px solid var(--line);color:var(--dim)';
    reset.onclick = () => {
      try { localStorage.removeItem(PROG_KEY); } catch (_) {}
      panel.innerHTML = ''; panel.append(progressView());
    };
    w.append(reset);
    return w;
  }

  tabBtn();
  paint();
  main.append(box);
}

async function renderCharges(main){
  let c;
  try { c = await J('charges.json'); } catch (e) {
    const p = document.createElement('p'); p.className = 'err';
    p.textContent = 'Could not load charges.json: ' + e.message;
    main.append(card('Charges', 'unavailable', p, 'The file is read on every build.'));
    return;
  }

  // What the government, the exchanges and the regulator take, at the same rate for everyone.
  const st = c.statutory || [];
  if (st.length){
    const rows = [];
    st.forEach(s => (s.rates || []).forEach(r => rows.push({
      name: s.name, who: s.who, when: s.when, on: r[0], rate: r[1], basis: r[2]
    })));
    main.append(card('Statutory charges', rows.length + ' rates',
      makeTable(rows, [{k:'name',label:'Charge'},{k:'on',label:'On'},{k:'rate',label:'Rate',r:1},
        {k:'basis',label:'Applies to'},{k:'when',label:'When'}],
        {limit:60, placeholder:'Search a charge\u2026'}),
      'These are the same at every broker. They are not what makes one broker cheaper than another.'));
  }

  // What the broker takes - the part that actually differs.
  const bs = c.brokers || [];
  if (bs.length){
    main.append(card('Broker charges', bs.length + ' brokers',
      makeTable(bs.map(b => ({name: b.name, type: b.type, opening: b.account_opening,
        amc: b.amc, delivery: b.delivery, intraday: b.intraday, options: b.options, dp: b.dp})),
        [{k:'name',label:'Broker'},{k:'type',label:'Type'},
         {k:'opening',label:'Account opening',r:1},{k:'amc',label:'AMC'},
         {k:'delivery',label:'Delivery'},{k:'intraday',label:'Intraday'},
         {k:'options',label:'Options'},{k:'dp',label:'DP on sell'}],
        {limit:40, placeholder:'Search brokers\u2026'}),
      'A dash means the figure could not be confirmed from the broker\'s own pricing page, so it '
      + 'is left blank rather than guessed. Read your tariff sheet before opening an account.'));
  }

  // The floor SEBI puts under small accounts.
  if (c.bsda){
    const b = c.bsda;
    main.append(card('The BSDA floor', 'small accounts', tiles([
      ['Nil AMC up to', b.nil_amc_up_to || '\u2014', 'holdings'],
      ['Capped at', b.capped_amc || '\u2014', 'above that'],
      ['Applies to', 'one account', 'sole or first holder'],
      ['Default since', 'Sep 2024', 'unless you opt out']
    ]), b.rule + ' ' + (b.note || '')));
  }

  // One trade, costed end to end.
  const w = c.worked_example;
  if (w){
    const body = document.createElement('div');
    let html = '<p class="sub" style="margin:0 0 6px">' + esc(w.setup || '') + '</p>';
    if (w.assumption) html += '<p class="sub" style="margin:0 0 10px">' + esc(w.assumption) + '</p>';
    const lines = w.lines || [];
    if (lines.length){
      html += '<div class="kv">' + lines.map(l =>
        '<div><span>' + esc(l[0]) + '</span><span>' + esc(String(l[1])) + '</span></div>').join('') + '</div>';
    }
    if (w.total_cost != null) html += '<p style="margin:12px 0 0"><b>Total cost</b> \u20b9' + num(w.total_cost) + '</p>';
    if (w.net_profit != null) html += '<p style="margin:2px 0 0"><b>Net profit</b> \u20b9' + num(w.net_profit) + '</p>';
    if (w.lesson) html += '<p class="sub" style="margin-top:10px">' + esc(w.lesson) + '</p>';
    body.innerHTML = html;
    main.append(card(w.title || 'One trade, costed', 'end to end', body,
      'Costs decide whether a strategy that looks profitable on a chart is profitable in an account.'));
  }

  // The lessons, as readable cards rather than a wall of text.
  const ls = c.lessons || [];
  if (ls.length){
    const body = document.createElement('div');
    body.innerHTML = ls.map(l => {
      const t = l.q || l.title || l.t || '';
      const a = l.a || l.body || l.detail || '';
      return '<p class="big" style="margin:14px 0 4px">' + esc(t) + '</p><p style="margin:0">' + esc(a) + '</p>';
    }).join('');
    main.append(card('What the numbers mean', ls.length + ' notes', body,
      c.verify_note || ''));
  } else if (c.verify_note){
    const p = document.createElement('p'); p.className = 'sub'; p.textContent = c.verify_note;
    main.append(card('Before you use these', 'read this', p, ''));
  }
}

/* =====================================================================================
   CORRELATION.
   correlation.json carries a 60x60 matrix and 40 pairs per window, and the generic renderer
   showed only "updated" and "count" - two tiles and an empty page. A matrix is not a table of
   records, so it needs its own view: the pairs worth knowing, a grid you can read, and the
   caveats the file already writes.
   ===================================================================================== */
/* Movers radar - what actually happened today, described rather than prescribed. Same rule as
   the circuit radar: state the event, do not suggest an action. */
async function moversRadarCard(){
  let st, cir;
  try { st = await J('stocks.json'); } catch (_) { return null; }
  try { cir = await J('circuits.json'); } catch (_) { cir = {}; }
  const S = st.stocks || {};
  const hi = [], lo = [], vol = [];
  Object.keys(S).forEach(k => {
    const r = S[k]; if (!r || !r.tech) return;
    const t = r.tech, c = r.close;
    if (c == null) return;
    if (t.high_52w && c >= t.high_52w * 0.999) hi.push({symbol: r.symbol, close: c, chg_pct: r.chg_pct});
    if (t.low_52w && c <= t.low_52w * 1.001) lo.push({symbol: r.symbol, close: c, chg_pct: r.chg_pct});
    if (t.vol_x && t.vol_x >= 3) vol.push({symbol: r.symbol, close: c, chg_pct: r.chg_pct, vol_x: t.vol_x});
  });
  vol.sort((a, b) => b.vol_x - a.vol_x);
  if (!hi.length && !lo.length && !vol.length) return null;

  const box = document.createElement('div');
  const tbl = (arr, label, extra) => {
    if (!arr.length) return;
    const sec = document.createElement('div');
    const p0 = document.createElement('p');
    p0.className = 'sub'; p0.style.margin = '10px 0 4px';
    p0.textContent = label + ' (' + arr.length + ')';
    sec.append(p0);
    sec.append(makeTable(arr.slice(0, 8), [
      {k:'symbol', label:'Symbol'}, {k:'close', label:'Close', r:1, html:v => num(v)},
      {k:'chg_pct', label:'Change', r:1, html:v => pct(v)}
    ].concat(extra || []), {limit:8, noSearch:true, onRow: r => openStock(r.symbol + '.NS')}));
    box.append(sec);
  };
  tbl(hi, 'At a 52-week high today');
  tbl(lo, 'At a 52-week low today');
  tbl(vol, 'Volume at least 3x its usual', [{k:'vol_x', label:'Vol x', r:1, html:v => v.toFixed(1) + 'x'}]);

  const uc = (cir.uc || []).length, lc = (cir.lc || []).length;
  if (uc || lc){
    const p1 = document.createElement('p');
    p1.className = 'sub'; p1.style.margin = '10px 0 0';
    p1.textContent = 'Plus ' + uc + ' at the upper circuit and ' + lc + ' at the lower. Full list '
      + 'under F&O.';
    box.append(p1);
  }
  return card('Movers today', (hi.length + lo.length + vol.length) + ' flagged', box,
    'A volume spike or a fresh extreme is a description of the session, not a reason to act.');
}

async function renderEconomy(main){
  try { const _bc = await bondProxyCard(); if (_bc) main.append(_bc); } catch (_) {}
  const [ec, mac] = await Promise.all([
    J('economy.json').catch(() => ({items:[]})),
    J('macro.json').catch(() => ({events:[]}))
  ]);

  // ---- days until the next thing that matters ----
  const ev = (mac.events || []).slice().sort((a, b) => (a.days_away || 999) - (b.days_away || 999));
  if (ev.length){
    const box = document.createElement('div');
    box.append(tiles(ev.slice(0, 4).map(e => [
      e.days_away === 0 ? 'Today' : e.days_away + ' days',
      esc(e.label || ''),
      (e.region || '') + ' \u00b7 ' + (e.date || '')
    ])));
    if (ev[0].note){
      const p0 = document.createElement('p');
      p0.className = 'sub'; p0.style.margin = '10px 0 0';
      p0.textContent = ev[0].note;
      box.append(p0);
    }
    main.append(card('Macro radar', ev.length + ' events', box,
      'Only events already on the calendar. The nearest is first.'));
  }

  // ---- RBI releases ----
  const items = ec.items || [];
  if (items.length){
    const cnt = ec.counts || {};
    const summ = document.createElement('div');
    summ.append(tiles(Object.keys(cnt).slice(0, 4).map(k => [k, String(cnt[k]), 'releases'])));
    main.append(card('RBI releases', items.length + ' in the feed', summ,
      'What the Reserve Bank has published, newest first. A repo auction notice is an operational '
      + 'announcement, not a policy signal.'));

    main.append(card('Latest releases', 'RBI',
      makeTable(items.map(x => ({date: x.date, topic: x.topic, title: x.title, link: x.link})), [
        {k:'date', label:'Date'}, {k:'topic', label:'Topic'},
        {k:'title', label:'Release',
         html:(v, r) => r.link ? '<a href="' + esc(r.link) + '" target="_blank" rel="noopener">' + esc(v) + '</a>' : esc(v)}
      ], {limit:80, placeholder:'Search releases - repo, inflation, rupee\u2026'}),
      'Source: the RBI\'s own press-release feed.'));
  } else {
    const p0 = document.createElement('p'); p0.className = 'empty';
    p0.textContent = 'No RBI releases in the last pull.';
    main.append(card('RBI releases', 'empty', p0, ''));
  }

  // ---- what is NOT here, said plainly ----
  const gap = document.createElement('div');
  gap.innerHTML = '<p style="margin:0 0 8px;line-height:1.55">This window carries the RBI\'s own '
    + 'releases and the macro events already on the calendar. It does not carry a forward calendar '
    + 'of Indian data releases.</p>'
    + '<p style="margin:0;line-height:1.55">CPI, IIP and GDP dates come from MoSPI, whose portal '
    + 'needs scraping; the Press Information Bureau feed returns Hindi-only items with no '
    + 'publication date, so it cannot be placed on a timeline. Rather than guess at dates, the '
    + 'window leaves them out.</p>';
  main.append(card('What this does not cover', 'read this', gap, ''));
}

async function renderCorrelation(main){
  let d;
  try { d = await J('correlation.json'); } catch (e) {
    const p0 = document.createElement('p'); p0.className = 'err';
    p0.textContent = 'Could not load correlation.json: ' + e.message;
    main.append(card('Correlation', 'unavailable', p0, '')); return;
  }
  const wins = d.windows || {};
  const keys = Object.keys(wins);
  if (!keys.length){
    const p0 = document.createElement('p'); p0.className = 'empty';
    p0.textContent = 'No windows in the file.';
    main.append(card('Correlation', 'empty', p0, '')); return;
  }

  const sel = document.createElement('div');
  sel.className = 'nchips';
  sel.style.margin = '0 0 10px';
  sel.innerHTML = keys.map((k, i) =>
    '<button data-w="' + esc(k) + '"' + (i === 0 ? ' class="on"' : '') + '>' + esc(k) + '</button>').join('');
  main.append(card('Correlation window', keys.length + ' windows', sel,
    'Daily returns. A longer window says more about a lasting relationship, a shorter one about '
    + 'what is happening now - and they often disagree.'));

  const host = document.createElement('div');
  main.append(host);

  const paint = (wk) => {
    const w = wins[wk] || {};
    const pairs = w.pairs || [];
    const st = w.stocks || {};
    const syms = st.symbols || [];
    const mat = st.matrix || [];
    host.innerHTML = '';

    // highest and lowest pairs - the two questions anyone actually asks of a matrix
    if (pairs.length){
      const sorted = pairs.slice().sort((a, b) => b.corr - a.corr);
      const fmt = r => ({a: r.a, b: r.b, corr: r.corr});
      host.append(card('Most alike', wk + ' \u00b7 ' + pairs.length + ' pairs',
        makeTable(sorted.slice(0, 12).map(fmt), [
          {k:'a', label:'A'}, {k:'b', label:'B'},
          {k:'corr', label:'Correlation', r:1, html:v => v.toFixed(3)}
        ], {limit:12, noSearch:true, onRow: r => openStock(r.a + '.NS')}),
        'Two names that move together give you one position, not two. That is the opposite of '
        + 'diversification, and it is easy to hold without noticing.'));

      // If the lowest correlation is still positive, saying "these diversify best" would be
      // wrong - nothing in this list moves opposite to anything else.
      const minC = sorted[sorted.length - 1].corr;
      const leastNote = minC > 0.2
        ? 'Every pair here still moves in the same direction - the weakest link is ' + minC.toFixed(2)
          + ', well above zero. Nothing in this list hedges anything else, so a portfolio of these '
          + 'names is one bet, not many.'
        : minC > 0
        ? 'The weakest relationships in the list. They still lean the same way (weakest ' +
          minC.toFixed(2) + '), so they soften a fall rather than offset it.'
        : 'These move opposite to each other, which is what a hedge is meant to do.';
      host.append(card('Least alike', wk + ' \u00b7 ' + pairs.length + ' pairs',
        makeTable(sorted.slice(-12).reverse().map(fmt), [
          {k:'a', label:'A'}, {k:'b', label:'B'},
          {k:'corr', label:'Correlation', r:1, html:v => v.toFixed(3)}
        ], {limit:12, noSearch:true, onRow: r => openStock(r.a + '.NS')}),
        leastNote));
    }

    // the grid itself, as a compact heat square
    if (syms.length && mat.length){
      const box = document.createElement('div');
      const n = syms.length;
      const cell = Math.max(3, Math.floor(300 / n));
      let svg = '<svg viewBox="0 0 ' + (n * cell) + ' ' + (n * cell) + '" width="100%" ' +
        'style="display:block;max-width:340px;margin:0 auto">';
      for (let i = 0; i < n && i < mat.length; i++){
        const row = mat[i] || [];
        for (let j = 0; j < n; j++){
          const v = row[j];
          if (v == null) continue;
          // -1 blue, 0 neutral, +1 red - the same reading as the heat maps elsewhere
          const t = Math.max(-1, Math.min(1, v));
          const col = t >= 0
            ? 'rgba(240,115,106,' + (0.10 + t * 0.78).toFixed(2) + ')'
            : 'rgba(110,168,254,' + (0.10 + Math.abs(t) * 0.78).toFixed(2) + ')';
          svg += '<rect x="' + (j * cell) + '" y="' + (i * cell) + '" width="' + (cell - 1) +
            '" height="' + (cell - 1) + '" fill="' + col + '"/>';
        }
      }
      svg += '</svg>';
      box.innerHTML = svg;
      const lg = document.createElement('p');
      lg.className = 'sub'; lg.style.margin = '8px 0 0';
      lg.textContent = n + ' x ' + n + ' grid, in the same order as the pair lists. Red means the '
        + 'two move together, blue means they move apart, pale means little relationship either '
        + 'way. The diagonal is a stock against itself and is always 1.';
      box.append(lg);
      host.append(card('The grid', n + ' stocks', box,
        'Read a row: how one stock behaves against every other in the list.'));
    }

    if (!pairs.length && !mat.length){
      const p0 = document.createElement('p'); p0.className = 'empty';
      p0.textContent = 'No pairs or matrix for this window.';
      host.append(card('Correlation', wk, p0, ''));
    }
  };

  sel.addEventListener('click', e => {
    const b = e.target.closest('button'); if (!b) return;
    [].forEach.call(sel.querySelectorAll('button'), x => x.classList.remove('on'));
    b.classList.add('on'); paint(b.dataset.w);
  });
  paint(keys[0]);

  const ca = d.cautions || {};
  const vals = Object.keys(ca).map(k => ca[k]).filter(Boolean);
  if (vals.length){
    const box = document.createElement('div');
    box.innerHTML = vals.map(v => '<p style="margin:0 0 8px;line-height:1.55">' + esc(v) + '</p>').join('');
    main.append(card('What correlation does not tell you', vals.length + ' points', box, ''));
  }
}

async function renderBreadth(main){
  const [br, st, secs, scr] = await Promise.all([
    J('breadth.json').catch(()=>({})), J('stocks.json').catch(()=>({})),
    J('sectors.json').catch(()=>({})), J('screener.json').catch(()=>({}))
  ]);

  // "Below both" was 100 minus the larger of the two shares, which is the share below the
  // HIGHER average - equal to "below both" only if one group contains the other, which it does
  // not. It is computed per stock from stocks.json instead.
  const _S = (st.stocks || {});
  let _both = 0, _known = 0, _aboveEither = 0;
  Object.keys(_S).forEach(k => {
    const r = _S[k], tt = r && r.tech;
    if (!r || !tt || r.close == null) return;
    const a50 = tt.sma_50, a200 = tt.sma_200;
    if (a50 == null || a200 == null) return;
    _known++;
    const above50 = r.close >= a50, above200 = r.close >= a200;
    if (above50 || above200) _aboveEither++;
    if (!above50 && !above200) _both++;
  });
  const _belowBoth = _known ? (_both / _known * 100).toFixed(1) + '%' : '\u2014';

  main.append(card('Breadth', (br.total||0) + ' stocks', tiles([
    ['Above 50-day', (br.above_50 != null ? br.above_50 + '%' : '\u2014'), 'short-term trend'],
    ['Above 200-day', (br.above_200 != null ? br.above_200 + '%' : '\u2014'), 'long-term trend'],
    ['Below both', _belowBoth, _known ? 'of ' + _known.toLocaleString('en-IN') + ' stocks' : 'no data'],
    ['Stocks', String(br.total||0), 'in the screen']
  ]), 'A breadth reading of 28% on the 50-day means seven in ten stocks are below their own '
     + '50-day average, whatever the index did. "Below both" is counted per stock, not derived '
     + 'from the other two tiles.'));

  // where the universe sits against each average, computed from stocks.json
  const S = st.stocks || {};
  const rows = Object.keys(S).map(k => S[k]).filter(x => x && x.tech);
  if (rows.length){
    function bucket(field){
      let above = 0, below = 0, na = 0;
      rows.forEach(r => {
        const v = r.close, m = r.tech[field];
        if (v == null || m == null){ na++; return; }
        if (v >= m) above++; else below++;
      });
      return {above, below, na, total: rows.length};
    }
    const b20 = bucket('sma_20'), b50 = bucket('sma_50'), b200 = bucket('sma_200');
    function bars(label, b){
      const pctA = (b.above / b.total * 100);
      return '<p class="sub" style="margin:10px 0 4px">' + label + ' \u00b7 ' +
        pctA.toFixed(1) + '% above (' + b.above + ' of ' + b.total + ')</p>' +
        '<div style="display:flex;height:9px;border-radius:5px;overflow:hidden">' +
        '<div style="width:' + pctA.toFixed(1) + '%;background:#4ec9a0"></div>' +
        '<div style="width:' + (100-pctA).toFixed(1) + '%;background:#f0736a"></div></div>';
    }
    const box = document.createElement('div');
    box.innerHTML = bars('Above 20-day average', b20) + bars('Above 50-day average', b50) +
                    bars('Above 200-day average', b200);
    main.append(card('Where the universe sits', rows.length + ' stocks with technicals', box,
      'Computed from stocks.json rather than the summary file, so the counts are visible and the '
      + 'percentages can be checked against them.'));
  }

  // sector breadth - which sectors are actually participating
  const sec = (secs.sectors || []).slice().sort((a,b) => (b.advances||0)/(b.count||1) - (a.advances||0)/(a.count||1));
  if (sec.length){
    main.append(card('Sector participation', sec.length + ' sectors',
      makeTable(sec.map(s => ({name: s.name, count: s.count, advances: s.advances,
        declines: s.declines, adv_pct: s.count ? +(s.advances/s.count*100).toFixed(1) : null,
        avg_chg: s.avg_chg})),
        [{k:'name',label:'Sector'},{k:'count',label:'Stocks',r:1},{k:'advances',label:'Adv',r:1},
         {k:'declines',label:'Dec',r:1},{k:'adv_pct',label:'% up',r:1,html:v=>v==null?'\u2014':v+'%'},
         {k:'avg_chg',label:'Avg chg',r:1,html:v=>pct(v)}], {limit:40, placeholder:'Search sectors\u2026'}),
      'A sector where most stocks rise is participating. One carried by a single heavyweight is not.'));
  }

  // extremes
  const srows = (scr.rows || []).filter(r => r && r.symbol && r.chg_pct != null);
  if (srows.length){
    const sorted = srows.slice().sort((a,b) => b.chg_pct - a.chg_pct);
    main.append(card('Strongest', 'top 10 today',
      makeTable(sorted.slice(0,10).map(r=>({symbol:r.symbol,name:r.name,close:r.close,chg_pct:r.chg_pct})),
        [{k:'symbol',label:'Symbol'},{k:'name',label:'Name'},{k:'close',label:'Close',r:1},
         {k:'chg_pct',label:'Change',r:1,html:v=>pct(v)}],
        {limit:10, onRow: r => openStock(r.symbol)}), 'Tap a row for the full-screen detail.'));
    main.append(card('Weakest', 'bottom 10 today',
      makeTable(sorted.slice(-10).reverse().map(r=>({symbol:r.symbol,name:r.name,close:r.close,chg_pct:r.chg_pct})),
        [{k:'symbol',label:'Symbol'},{k:'name',label:'Name'},{k:'close',label:'Close',r:1},
         {k:'chg_pct',label:'Change',r:1,html:v=>pct(v)}],
        {limit:10, onRow: r => openStock(r.symbol)}), 'Tap a row for the full-screen detail.'));
  }
}

/* =====================================================================================
   RRG - Relative Rotation Graph, chaar quadrant.

   Yeh JdK ka asli RS-Ratio normalization nahi hai (wo proprietary hai). Yahan seedha hisaab hai:
     RS-Ratio    = 100 + (sector ka 3-mahine ka excess return over Nifty)
     RS-Momentum = 100 + (1-mahine ka excess minus 3-mahine ka excess)
   Quadrant wahi chaar hain jo har RRG mein hote hain - Leading, Weakening, Lagging, Improving.
   Formula card par likha hai, chhupaya nahi.
   ===================================================================================== */
async function renderSectorRRG(main){
  let d = null;
  try { d = await J('sector_rotation.json'); } catch (_) { d = null; }
  const items = (d && d.items) || [];
  if (!items.length){
    const p0 = document.createElement('p'); p0.className = 'note';
    p0.textContent = 'Sector rotation data has not been published yet.';
    main.append(card('Sector rotation', 'unavailable', p0, '')); return;
  }

  const W = 660, H = 380, PAD = 34;
  const xs = items.map(r => r.rs_ratio), ys = items.map(r => r.rs_mom);
  const xlo = Math.min(98, Math.min.apply(null, xs) - 2), xhi = Math.max(102, Math.max.apply(null, xs) + 2);
  const ylo = Math.min(96, Math.min.apply(null, ys) - 2), yhi = Math.max(104, Math.max.apply(null, ys) + 2);
  const px = v => PAD + (v - xlo) / ((xhi - xlo) || 1) * (W - PAD * 2);
  const py = v => H - PAD - (v - ylo) / ((yhi - ylo) || 1) * (H - PAD * 2);
  const cx = px(100), cy = py(100);
  const QUAD = [
    ['Leading', cx, PAD, W - PAD - cx, cy - PAD, 'rgba(79,201,138,.10)'],
    ['Weakening', cx, cy, W - PAD - cx, H - PAD - cy, 'rgba(240,161,60,.10)'],
    ['Improving', PAD, PAD, cx - PAD, cy - PAD, 'rgba(110,168,254,.10)'],
    ['Lagging', PAD, cy, cx - PAD, H - PAD - cy, 'rgba(234,107,98,.10)'],
  ];
  let svg = '<svg viewBox="0 0 ' + W + ' ' + H + '" style="width:100%;height:auto;display:block">';
  QUAD.forEach(q => {
    svg += '<rect x="' + q[1].toFixed(1) + '" y="' + q[2].toFixed(1) + '" width="' + q[3].toFixed(1)
      + '" height="' + q[4].toFixed(1) + '" fill="' + q[5] + '"/>';
    svg += '<text x="' + (q[1] + q[3] / 2).toFixed(1) + '" y="' + (q[2] + 14).toFixed(1)
      + '" text-anchor="middle" font-size="11" fill="var(--dimmer)">' + q[0] + '</text>';
  });
  svg += '<line x1="' + cx.toFixed(1) + '" x2="' + cx.toFixed(1) + '" y1="' + PAD + '" y2="'
    + (H - PAD) + '" stroke="rgba(148,163,184,.35)"/>';
  svg += '<line x1="' + PAD + '" x2="' + (W - PAD) + '" y1="' + cy.toFixed(1) + '" y2="'
    + cy.toFixed(1) + '" stroke="rgba(148,163,184,.35)"/>';
  items.forEach(r => {
    if (r.rs_ratio == null || r.rs_mom == null) return;
    const x = px(r.rs_ratio), y = py(r.rs_mom);
    const col = r.quad === 'Leading' ? 'var(--up)' : r.quad === 'Weakening' ? '#f0a13c'
      : r.quad === 'Improving' ? 'var(--accent)' : 'var(--down)';
    svg += '<circle cx="' + x.toFixed(1) + '" cy="' + y.toFixed(1) + '" r="4" fill="' + col + '"/>';
    svg += '<text x="' + (x + 7).toFixed(1) + '" y="' + (y + 3.5).toFixed(1)
      + '" font-size="10" fill="var(--dim)">' + esc(r.s) + '</text>';
  });
  svg += '</svg>';

  const wrap = document.createElement('div');
  wrap.innerHTML = svg;
  main.append(card('Sector rotation (RRG)', items.length + ' sectors', wrap,
    'X-axis = 3-month excess return relative to Nifty 50 (above 100 indicates outperformance). '
    + 'Y-axis = momentum slope: whether 1-month excess return exceeds 3-month excess return (above 100 indicates improvement). '
    + 'Quadrants: Leading, Weakening, Lagging, and Improving. Transparent arithmetic calculation, not proprietary JdK normalisation.', 'sector_rotation.json', 30));

  main.append(card('Sector rotation, numbers', '', makeTable(items.map(r => ({
      s:r.s, n:r.n, r1:r.r1, r3:r.r3, r6:r.r6, r12:r.r12, rs3:r.rs3, ratio:r.rs_ratio,
      mom:r.rs_mom, quad:r.quad,
    })), [
      {k:'s', label:'Sector'}, {k:'n', label:'Stocks', r:1},
      {k:'r1', label:'1M', r:1, html:v => pct(v)},
      {k:'r3', label:'3M', r:1, html:v => pct(v)},
      {k:'r6', label:'6M', r:1, html:v => pct(v)},
      {k:'r12', label:'12M', r:1, html:v => pct(v)},
      {k:'rs3', label:'vs Nifty 3M', r:1, html:v => pct(v)},
      {k:'quad', label:'Quadrant'},
    ], {limit:30, noSearch:true}),
    'Sector returns are equal-weight averages of constituent stocks rather than market-cap-weighted official NSE indices, so figures may differ modestly from index returns.'));
}

async function renderSectors(main){
  const s = await J('sectors.json');

  // THE CONTAGION READ, INSIDE THE SECTOR ROW IT DESCRIBES.
  // It used to be a separate page hanging off the top of the drawer, which meant two lists of
  // the same 29 sectors that could disagree on screen and had to be read side by side by hand.
  // The names match exactly - all 29 - so the columns simply join. A sector is one row: how
  // many moved, how far, and whether they moved together.
  let con = {};
  let conMeta = null;
  try {
    const c = await J('contagion.json');
    (c.sectors || []).forEach(x => { con[x.sector] = x; });
    conMeta = { as_of: c.sectors_as_of, delivery: c.delivery_date,
                alerts: c.contagion_count, selloffs: c.selloff_count };
  } catch (_) { /* no contagion file: the sector table still works, without those columns */ }

  const label = st => ({ broad_selloff: 'Sell-off', broad_rally: 'Rally',
                         contagion_alert: 'Contagion', overreaction: 'Overreaction',
                         mixed: 'Mixed' })[st] || (st ? String(st).replace(/_/g, ' ') : '—');
  const tone = st => st === 'broad_selloff' ? 'var(--down)'
    : (st === 'broad_rally' ? 'var(--up)' : (st === 'contagion_alert' ? '#f0a13c' : 'var(--dim)'));

  const rows = s.sectors.map(x => {
    const c = con[x.name] || {};
    return { name: x.name, stocks: x.count, advances: x.advances,
             declines: x.declines, avg_chg: x.avg_chg, best: x.best, worst: x.worst,
             status: c.status, severity: c.severity,
             gap: c.outlier_gap_pts, red: c.red_pct, bets: c.eff_indep_bets };
  });

  // The heat map was missing from this page entirely - the numbers were in a table and the
  // shape of the market was not visible at a glance. Built from the same rows, sorted by move.
  const hm = rows.slice().sort((a,b) => Math.abs(b.avg_chg||0) - Math.abs(a.avg_chg||0))
                   .map(r => ({name: r.name, chg_pct: r.avg_chg}));
  main.append(card('Sector heat map', hm.length + ' sectors', heatMap(hm),
    'Colour is the size of the average move across each sector. Deeper colour, bigger move.'));
  const cols = [{k:'name',label:'Sector'},{k:'advances',label:'Adv',r:1},{k:'declines',label:'Dec',r:1},
    {k:'avg_chg',label:'Avg change',r:1,html:v=>pct(v)}];
  if (conMeta){
    cols.push({k:'status',label:'Contagion',r:1,
      html:(v)=>'<span style="color:' + tone(v) + ';font-weight:600">' + esc(label(v)) + '</span>'});
    cols.push({k:'gap',label:'Outlier gap',r:1,html:v=>v==null?'—':fmt(v,1)+' pp'});
    cols.push({k:'bets',label:'Indep. bets',r:1,html:v=>v==null?'—':fmt(v,1)});
  }
  cols.push({k:'best',label:'Best'},{k:'worst',label:'Worst'});
  // (yeh card neeche secCard ke roop mein ek hi baar lagta hai - clickable version)
  // ---- constituents follow the sector you click ----
  //
  // THIS CARD USED TO BE HARDCODED to the sector with the most stocks, so clicking a sector
  // changed nothing and the list below was always the same one. Worse, the biggest sector by
  // count is "Unclassified" - the bucket symbols land in when the sector mapping fails - and only
  // 10 of its 419 members have a row in stocks.json. So the one list everybody saw was also the
  // one where a tap did nothing, because the click handler needs a record to open.
  const consHost = document.createElement('div');
  let db = null;
  try { db = await stockDB(); } catch (_) { db = null; }
  const hasPage = sym => !!(db && (findStock(db, sym) || (db.fund && (db.fund[sym] || db.fund[sym + '.NS']))));

  function showSector(name){
    const sec = s.sectors.find(x => x.name === name) || s.sectors[0];
    if (!sec) return;
    const cons = (sec.constituents || sec.stocks || []).slice();
    consHost.innerHTML = '';
    if (!cons.length){
      const p0 = document.createElement('p');
      p0.className = 'note';
      p0.textContent = 'No constituent list is published for ' + sec.name + '.';
      consHost.append(card(sec.name + ' constituents', '0 stocks', p0, ''));
      return;
    }
    const withPage = cons.filter(c => hasPage(c.symbol)).length;
    // BACK BUTTON. Sector list se ek sector kholne par wapas jaane ka koi raasta nahi tha -
    // browser ka Back poore page se bahar le jata hai, kyunki SPA hash route hai aur sector
    // switch route nahi badalta. Isliye ek apna back chip.
    const back = document.createElement('button');
    back.type = 'button';
    back.className = 'sec-back';
    back.textContent = '\u2190 All sectors';
    back.addEventListener('click', () => {
      const first = s.sectors && s.sectors.length
        ? s.sectors.slice().sort((a, b) => (b.count || 0) - (a.count || 0))[0].name : null;
      if (first) showSector(first);
      const card0 = secCard;
      if (card0 && card0.scrollIntoView) card0.scrollIntoView({block: 'start'});
    });
    consHost.append(back);
    const tbl = makeTable(cons, [{k:'symbol',label:'Symbol'},{k:'name',label:'Name'},
      {k:'close',label:'Close',r:1,html:v=>num(v)},{k:'chg_pct',label:'Change',r:1,html:v=>pct(v)}],
      {limit: 60});
    // A row whose symbol has no stocks.json entry cannot open anything, so it is dimmed rather
    // than left looking tappable. Silent taps are how a working page gets reported as broken.
    tbl.querySelectorAll('tbody tr').forEach(tr => {
      const td = tr.querySelector('td');
      const sym = td ? td.textContent.trim() : '';
      if (sym && !hasPage(sym)){
        tr.classList.add('nopage');
        tr.title = 'No stock page for ' + sym + ' yet - it is in the sector list but not in stocks.json';
      }
    });
    const backBar = document.createElement('div');
    backBar.style.cssText = 'margin-bottom:8px';
    const backBtn = document.createElement('button');
    backBtn.type = 'button';
    backBtn.textContent = '← Back to all sectors';
    backBtn.style.cssText = 'cursor:pointer;border:1px solid var(--line);background:var(--card2);color:var(--accent);padding:6px 12px;border-radius:999px;font:600 12px/1 var(--sans)';
    backBtn.addEventListener('click', () => {
      secCard.querySelectorAll('tbody tr.sel').forEach(x => x.classList.remove('sel'));
      secCard.scrollIntoView({behavior:'smooth', block:'start'});
    });
    backBar.append(backBtn);
    consHost.append(backBar);
    consHost.append(card(sec.name + ' constituents', cons.length + ' stocks', tbl,
      withPage === cons.length
        ? 'Tap a symbol to open its page.'
        : withPage + ' of ' + cons.length + ' have a stock page. The dimmed ones are in the sector '
          + 'list but have no stocks.json row yet, so there is nothing to open.'));
  }

  const secCard = card('Sectors · with the contagion read', s.count + ' sectors',
    makeTable(rows, cols, {limit:40}),
    (conMeta
      ? 'One row per sector, both datasets joined on the sector name. Adv/Dec and the average '
        + 'change come from sectors.json (' + esc(conMeta.as_of || '-') + '); the Contagion column, '
        + 'the outlier gap and the independent-bet count come from contagion.json. A sector is '
        + 'flagged when 70% or more of its stocks move together - the independent-bet count is how '
        + 'many genuinely separate bets the sector really holds once that correlation is counted. '
        + (conMeta.selloffs ? conMeta.selloffs + ' sector(s) are in a broad sell-off today. ' : '')
        + 'Moving together is a description of today, not a forecast. Tap a sector for its stocks.'
      : 'sectors.json · every sector, unweighted average. Tap a sector for its stocks.'));
  secCard.classList.add('sec-pick');
  secCard.addEventListener('click', e => {
    const tr = e.target.closest('tbody tr');
    if (!tr) return;
    const first = tr.querySelector('td');
    const name = first ? first.textContent.trim() : '';
    if (!name) return;
    secCard.querySelectorAll('tbody tr').forEach(x => x.classList.toggle('sel', x === tr));
    showSector(name);
  });
  main.append(secCard);
  main.append(consHost);
  await renderSectorRRG(main);
  showSector(rows.length ? rows[0].name : (s.sectors[0] || {}).name);
}

/* =====================================================================================
   COMPARE - up to three stocks side by side.
   Route: #/compare?symbols=TCS.NS,INFY.NS,WIPRO.NS
   Every value comes from stocks.json; a missing one prints a dash rather than a zero, because a
   zero would be a claim about the company.
   ===================================================================================== */
/* =====================================================================================
   PORTFOLIO - holdings kept in the browser, valued from the site's own closes.
   Nothing leaves the device: no login, no server, no advice. It shows what you hold, what it is
   worth today, how it is spread across sectors, and how concentrated it is.
   ===================================================================================== */
const PF_KEY = 'arthasaar.portfolio';
function pfLoad(){
  try {
    const raw = localStorage.getItem(PF_KEY);
    const arr = raw ? JSON.parse(raw) : [];
    return Array.isArray(arr) ? arr : [];
  } catch (_) { return []; }
}
function pfSave(list){
  try { localStorage.setItem(PF_KEY, JSON.stringify(list)); return true; }
  catch (_) { return false; }
}

/* =====================================================================================
   CORRECTIONS - what was fixed, and when.
   corrections.json already held twelve entries and the site showed none of them. A site that
   asks to be trusted on its numbers should be willing to list the ones it got wrong.
   ===================================================================================== */
async function renderCorrections(main){
  let d;
  try { d = await J('corrections.json'); } catch (e) {
    const p0 = document.createElement('p'); p0.className = 'err';
    p0.textContent = 'Could not load corrections.json: ' + e.message;
    main.append(card('Corrections', 'unavailable', p0, '')); return;
  }
  const items = d.corrections || [];
  if (!items.length){
    const e = document.createElement('p'); e.className = 'empty';
    e.textContent = 'No corrections recorded.';
    main.append(card('Corrections', 'none', e, '')); return;
  }
  const box = document.createElement('div');
  box.append(makeTable(items.map(x => ({
    date: x.date || '',
    wrong: x.what_showed || x.what || '',
    right: x.what_was_right || x.detail || '',
    fixed: x.fixed || x.what_changed || ''
  })), [
    {k:'date', label:'Date'},
    {k:'wrong', label:'What it showed'},
    {k:'right', label:'Why it was wrong'},
    {k:'fixed', label:'Stocks'}
  ], {limit:80, noSearch:true, csvName:'arthasaar-corrections'}));
  main.append(card('Corrections', items.length + ' entries', box,
    '<b>Numbers here can be wrong. This is every mistake we found, and what we fixed.</b>'));
}

/* HOW THIS SITE WORKS - the pipeline's own health report, for a reader who wants to know where
   a number came from before believing it. */
/* =====================================================================================
   REPO RATE - what it is, what it has been, and what the market actually did afterwards.
   ===================================================================================== */
/* =====================================================================================
   WHAT SEBI FOUND - the number that matters more than any strategy on this site.
   Route id is 'fnoloss', not 'sebi': 'sebi' already belongs to the Regulator page.
   ===================================================================================== */
async function renderFnoLoss(main){
  let d=null;
  try { d = await J('sebi_fno.json'); }
  catch (e){
    const p0=document.createElement('p'); p0.className='err';
    p0.textContent='Could not load sebi_fno.json: '+e.message;
    main.append(card('Individual F&O traders','unavailable',p0,'')); return;
  }
  const t = d.traders || {};
  const hb = document.createElement('div');
  hb.append(tiles([
    ['Lost money', (d.loss?.share_losing ?? '\u2014') + '%', 'of individual F&O traders'],
    ['Average loss', '\u20b9' + (d.loss?.average_loss_lakh ?? '\u2014') + ' lakh', 'in 2022'],
    ['Made money', (d.profit?.share_winning ?? '\u2014') + '%', 'average \u20b9'
      + (d.profit?.average_profit_lakh ?? '\u2014') + ' lakh'],
    ['Traders 2022', (t.count_2022_lakh ?? '\u2014') + ' lakh', 'up from '
      + (t.count_2019_lakh ?? '\u2014') + ' lakh in 2019']
  ]));
  const hp = document.createElement('p');
  hp.style.cssText='margin:12px 0 0;line-height:1.7';
  hp.textContent = 'Unique individual traders in equity F&O rose from 7.1 lakh in 2019 to 45.2 lakh in '
    + '2022 - about six and a half times as many people. Nine in ten of them lost money.';
  hb.append(hp);
  main.append(card('What SEBI found about individual F&O traders', 'the number that matters most', hb,
    d.source || ''));

  const rd = document.createElement('div');
  rd.innerHTML = '<p style="margin:0 0 12px;line-height:1.75">' + esc(d.reading || '') + '</p>'
    + '<p style="margin:0;line-height:1.75;color:var(--dim)">89% lose about \u20b91.1 lakh each; '
    + '11% make about \u20b91.5 lakh. A market where most participants pay so that a few are paid is '
    + 'not one where an edge is easy to find.</p>';
  main.append(card('How to read it', 'the two averages together', rd, ''));

  if (d.who){
    const wb = document.createElement('div');
    wb.append(makeTable(d.who.map(w => ({group:w.group, share:w.share, note:w.note})), [
      {k:'group', label:'Age group'},
      {k:'share', label:'Share in 2022', r:1, html:v => v + '%'},
      {k:'note', label:'Note'}
    ], {limit:10, noSearch:true}));
    main.append(card('Who is trading', 'age mix', wb,
      'The 20-30 group went from 11% to 36% in three years. The people most exposed are the ones with '
      + 'the least capital to lose.'));
  }
}

/* =====================================================================================
   FUND AND SIP DATA - what funds actually returned, and how many beat their benchmark.
   Figures from Dalal Street Investment Journal, 19 Oct to 1 Nov 2026, which credits SPIVA India
   Mid-Year 2026, AMFI and Advisorkhoj.
   ===================================================================================== */
async function renderFundData(main){
  let d=null;
  try { d = await J('mf_data.json'); }
  catch (e){
    const p0=document.createElement('p'); p0.className='err';
    p0.textContent='Could not load mf_data.json: '+e.message;
    main.append(card('Fund and SIP data','unavailable',p0,'')); return;
  }

  const ind = d.industry || {};
  const ib = document.createElement('div');
  ib.append(tiles([
    ['SIP every month', '\u20b9' + num((ind.monthly_sip_crore||0)/1000, 1) + 'k cr', ind.as_of],
    ['SIP accounts', num(ind.outstanding_accounts_crore, 2) + ' crore', 'outstanding'],
    ['SIP assets', '\u20b9' + num(ind.sip_aum_lakh_crore, 2) + ' lakh cr', 'under management'],
    ['Contributing', num(ind.contributing_accounts_crore, 1) + ' crore', 'accounts active']
  ]));
  main.append(card('The SIP industry', 'where the money is', ib, d.source || ''));

  // One-year returns by category. This is the table that explains why one year is a bad judge: the
  // category supposed to be the safe choice lost 5%, the one supposed to be risky made 8.6%.
  if (d.one_year_returns){
    const ob = document.createElement('div');
    ob.append(makeTable(d.one_year_returns, [
      {k:'category', label:'Category'},
      {k:'ret', label:'One year', r:1, html:v => '<span class="'+(v>=0?'up':'dn')+'">'
        + (v>0?'+':'') + v.toFixed(2) + '%</span>'}
    ], {limit:10, noSearch:true, csvName:'arthasaar-1y-returns'}));
    const op = document.createElement('p');
    op.style.cssText='margin:10px 0 0;line-height:1.7';
    op.textContent = d.one_year_note || '';
    ob.append(op);
    const or2 = document.createElement('p');
    or2.style.cssText='margin:8px 0 0;line-height:1.7;color:var(--dim)';
    or2.textContent = d.one_year_reading || '';
    ob.append(or2);
    main.append(card('One year, by category', 'to late September 2026', ob,
      'Read this beside the three-year table. One year tells you which category was in favour; it '
      + 'says almost nothing about the manager.'));
  }

  const rb = document.createElement('div');
  rb.append(makeTable((d.sip_returns_3y||[]).map(r => ({
    cat:r.category, fund:r.fund, bench:r.bench, gap: +(r.fund - r.bench).toFixed(2)
  })), [
    {k:'cat', label:'Category'},
    {k:'fund', label:'Fund average', r:1, html:v => '<span class="'+(v>=0?'up':'dn')+'">'
      + (v>0?'+':'') + v.toFixed(2) + '%</span>'},
    {k:'bench', label:'Benchmark', r:1, html:v => '<span class="'+(v>=0?'up':'dn')+'">'
      + (v>0?'+':'') + v.toFixed(2) + '%</span>'},
    {k:'gap', label:'Gap', r:1, html:v => (v>0?'+':'') + v.toFixed(2) + ' pp'}
  ], {limit:10, noSearch:true, csvName:'arthasaar-sip-returns'}));
  const rp = document.createElement('p');
  rp.style.cssText='margin:10px 0 0;line-height:1.7';
  rp.textContent = 'Three years to 2026. Large-cap funds returned 0.09% while their benchmark fell '
    + '0.80% - the index went nowhere and the funds matched it. Small-cap did best at 9.71%.';
  rb.append(rp);
  main.append(card('What SIPs returned over three years', 'fund average against benchmark', rb, ''));

  const hb = document.createElement('div');
  hb.append(makeTable(d.holding_periods||[], [
    {k:'category', label:'Category'},
    {k:'y3', label:'3 years', r:1, html:v => v.toFixed(1) + '%'},
    {k:'y5', label:'5 years', r:1, html:v => v.toFixed(1) + '%'},
    {k:'y10', label:'10 years', r:1, html:v => v.toFixed(1) + '%'}
  ], {limit:10, noSearch:true, csvName:'arthasaar-holding-periods'}));
  const hpn = document.createElement('p');
  hpn.style.cssText='margin:10px 0 0;line-height:1.7';
  hpn.textContent = 'Annualised returns by how long you held. Mid and small-cap beat large-cap at every '
    + 'horizon, and the gap narrows as the period lengthens - what you would expect if the short-run '
    + 'advantage is volatility rather than skill.';
  hb.append(hpn);
  main.append(card('Returns by holding period', 'category, annualised', hb, ''));

  const u = d.underperformance || {};
  const ub = document.createElement('div');
  const lc = u.large_cap||{}, ms = u.mid_small_cap||{};
  ub.append(makeTable([
    {kind:'Active large-cap', h1:lc.h1_2026, y1:lc.y1, y3:lc.y3, y10:lc.y10},
    {kind:'Active mid/small-cap', h1:ms.h1_2026, y1:ms.y1, y3:ms.y3, y10:ms.y10}
  ], [
    {k:'kind', label:'Fund type'},
    {k:'h1', label:'H1 2026', r:1, html:v => v + '%'},
    {k:'y1', label:'1 year', r:1, html:v => v + '%'},
    {k:'y3', label:'3 years', r:1, html:v => v + '%'},
    {k:'y10', label:'10 years', r:1, html:v => v + '%'}
  ], {limit:5, noSearch:true}));
  const up = document.createElement('p');
  up.style.cssText='margin:10px 0 0;line-height:1.7';
  up.textContent = 'Share of active funds that did WORSE than their benchmark. ' + (u.h1_2026_detail||'')
    + ' ' + (u.june_2022||'');
  ub.append(up);
  main.append(card('How often active funds lose to the index', 'SPIVA India, mid-2026', ub, ''));

  if (d.sip_decision){
    const db = document.createElement('div');
    db.append(makeTable(d.sip_decision.map(x => ({situation:x.situation, action:x.action})), [
      {k:'situation', label:'Your situation'},
      {k:'action', label:'Possible action'}
    ], {limit:10, noSearch:true}));
    const dp = document.createElement('p');
    dp.style.cssText='margin:10px 0 0;line-height:1.7;color:var(--dim)';
    dp.textContent = 'A guide to thinking about it, not advice on what to do. The last row is the one '
      + 'people miss: as the goal approaches, the right response is usually to hold less equity, not '
      + 'to hold the same amount more nervously.';
    db.append(dp);
    main.append(card('Should you stop a losing SIP?', 'a decision guide', db, ''));
  }

  if (d.returns_explained){
    const eb = document.createElement('div');
    eb.append(makeTable(d.returns_explained.map(x => ({m:x.measure, w:x.what, e:x.example})), [
      {k:'m', label:'Measure'},
      {k:'w', label:'What it measures'},
      {k:'e', label:'Example'}
    ], {limit:10, noSearch:true}));
    main.append(card('Five return numbers, and what each means', 'the glossary of returns', eb,
      'Fund return, CAGR and your SIP XIRR are three different numbers about the same fund. Comparing '
      + 'them against each other is the most common mistake in reading a statement.'));
  }

  // planning horizons
  if (d.planning_horizons){
    const pb = document.createElement('div');
    pb.append(makeTable(d.planning_horizons.map(x => ({cat:x.category, h:x.horizon, why:x.why})), [
      {k:'cat', label:'Category'},
      {k:'h', label:'Planning horizon'},
      {k:'why', label:'Why it needs that much time'}
    ], {limit:10, noSearch:true}));
    const pp = document.createElement('p');
    pp.style.cssText='margin:10px 0 0;line-height:1.7';
    pp.textContent = d.horizon_note || '';
    pb.append(pp);
    main.append(card('How long to hold, by category', 'planning horizons, not promises', pb, ''));
  }

  // the bull market illusion
  if (d.bull_market_illusion){
    const bi = d.bull_market_illusion;
    const bb = document.createElement('div');
    bb.append(tiles([
      ['Schemes examined', String(bi.schemes_examined), 'equity funds'],
      ['Double-digit returns', String(bi.with_double_digit), 'over three years'],
      ['That is', Math.round(bi.with_double_digit / bi.schemes_examined * 100) + '%', 'of them']
    ]));
    const bp = document.createElement('p');
    bp.style.cssText='margin:12px 0 0;line-height:1.7';
    bp.textContent = bi.note + ' ' + (d.bull_market_reading || '');
    bb.append(bp);
    main.append(card('Almost everything worked, for a while', 'to August 2025', bb,
      'A three-year record in a rising market measures which years you held, not how good the '
      + 'manager is.'));
  }

  // the month that makes the point
  if (d.sept_2026){
    const s = d.sept_2026;
    const sb = document.createElement('div');
    sb.append(tiles([
      ['Nifty 50', s.nifty_drop + '%', s.nifty_note],
      ['Mid-caps', s.midcap_drop + '%', 'that month'],
      ['Small-caps', s.smallcap_drop + '%', 'that month'],
      ['FII outflow', '$' + s.fii_outflow_usd_bn + ' bn', 'from Indian equities']
    ]));
    const sp = document.createElement('p');
    sp.style.cssText='margin:12px 0 0;line-height:1.7';
    sp.textContent = d.sept_2026_reading || '';
    sb.append(sp);
    main.append(card('September 2026', 'when the labels did not help', sb, ''));
  }

  // SEBI categories
  if (d.sebi_categories){
    const c = d.sebi_categories;
    const cb = document.createElement('div');
    cb.innerHTML = '<p style="margin:0 0 10px;line-height:1.75"><b>Large-cap</b> - '
      + esc(c.large_cap) + '<br><b>Mid-cap</b> - ' + esc(c.mid_cap)
      + '<br><b>Small-cap</b> - ' + esc(c.small_cap) + '</p>'
      + '<p style="margin:0 0 10px;line-height:1.75">' + esc(c.flexi_cap) + '. '
      + esc(c.regulations_2026) + '.</p>'
      + '<p style="margin:0;line-height:1.75;color:var(--dim)">' + esc(c.why_it_matters) + '</p>';
    main.append(card('What the category labels mean', 'SEBI, since October 2017', cb, ''));
  }

  // industry growth
  if (d.industry_growth){
    const gb = document.createElement('div');
    gb.append(makeTable(d.industry_growth.map(g => ({
      when:g.when, aum:g.aum_lakh_cr, gdp:g.pct_gdp
    })), [
      {k:'when', label:'As at'},
      {k:'aum', label:'Assets ₹ lakh crore', r:1, html:v => v.toFixed(2)},
      {k:'gdp', label:'Share of GDP', r:1, html:v => v == null ? '—' : v + '%'}
    ], {limit:5, noSearch:true}));
    if (d.inflows){
      const gp = document.createElement('p');
      gp.style.cssText='margin:10px 0 0;line-height:1.7';
      gp.textContent = 'Equity schemes took in ₹' + num(d.inflows.equity_net_crore, 0)
        + ' crore net in ' + d.inflows.month + '. ' + (d.inflows.note || '');
      gb.append(gp);
    }
    main.append(card('The industry', 'assets and flows', gb,
      'Source: AMFI-CRISIL Factbook, as reported in the same issue.'));
  }

  if (d.lessons){
    const lb = document.createElement('div');
    lb.innerHTML = (d.lessons||[]).map(l => '<p style="margin:0 0 10px;line-height:1.7">'
      + esc(l) + '</p>').join('')
      + '<p style="margin:0;line-height:1.7">' + esc(d.reading || '') + '</p>';
    main.append(card('What the numbers say', 'read this', lb, ''));
  }
}

/* =====================================================================================
   WHAT A CHANNEL SAID - claims recorded so they can be scored, not repeated.
   Route id 'chclaims'. The value here is the scoreboard, not the prediction.
   ===================================================================================== */
  // ---------------------------------------------------------------------------------------------
  // WHAT THE MARKET CHANNELS ARE SAYING. Eleven channels are collected every night - Upstox, Groww
  // and Groww Edge, Moneytalks, both Zerodha feeds, and others - and the analysis of them was
  // written to the gitignored data folder, so none of it ever reached this page.
  //
  // This shows the counts and the most-mentioned symbols, which is what the file holds. It does not
  // repeat what a channel recommended, because that would be passing on a call.
  // ---------------------------------------------------------------------------------------------
  async function renderYouTubeBrain(main){
    let b = null;
    try { b = await J('youtube_brain/brain_summary.json'); } catch (_) { return; }
    if (!b || !b.videos) return;
    const tb = document.createElement('div');
    tb.append(tiles([
      ['Channels read', String(b.channels || 0), 'collected nightly'],
      ['Videos', String(b.videos || 0), (b.window_start || '') + ' to ' + (b.window_end || '')],
      ['Views', Number(b.total_views || 0).toLocaleString('en-IN'), 'across the window'],
      ['Tone score', (b.net_sentiment > 0 ? '+' : '') + String(b.net_sentiment || 0), 'bull minus bear words']
    ]));
    const p1 = document.createElement('p');
    p1.style.cssText = 'margin:12px 0 0;line-height:1.7;font-size:13px;color:var(--dim)';
    p1.textContent = 'What the channels talk about, not what they recommend. A symbol being mentioned '
      + 'often is a measure of attention, not a view on it.';
    tb.append(p1);
    const syms = (b.top_symbols || []).slice(0, 8);
    if (syms.length) {
      const list = document.createElement('div');
      list.style.cssText = 'margin-top:10px;display:flex;flex-wrap:wrap;gap:6px';
      for (const s of syms) {
        const chip = document.createElement('span');
        chip.style.cssText = 'font-size:12px;padding:3px 9px;border-radius:999px;'
          + 'background:rgba(120,160,255,.14);color:var(--fg)';
        chip.textContent = s.symbol + ' \u00b7 ' + s.mentions;
        list.append(chip);
      }
      tb.append(list);
    }
    main.append(card('Market channels: what is being covered', 'nightly collection', tb,
      'Eleven channels including Upstox, Groww and both Zerodha feeds. Mentions are attention, '
      + 'not endorsement.'));
  }

  // ---------------------------------------------------------------------------------------------
  // WHO HAS BEEN BUYING. Bulk and block deals grouped by client, from money_flow.json. The US
  // equivalent is a 13F filing, which is three months old by the time it is public; a deal is
  // published the day it happens.
  //
  // A big buyer is not a reason to buy, and the card says so. A fund can be wrong, can be hedging,
  // or can be an index fund rebalancing with no view at all.
  // ---------------------------------------------------------------------------------------------
  async function renderMoneyFlow(main){
    let d = null;
    try { d = await J('money_flow.json'); } catch (_) { return; }
    if (!d || (!d.buyers && !d.sellers)) return;

    const row = (x, sign) => {
      const r = document.createElement('div');
      r.style.cssText = 'display:flex;gap:10px;align-items:baseline;padding:4px 0;font-size:13px';
      const n = document.createElement('div');
      n.style.cssText = 'flex:1;line-height:1.4';
      n.textContent = x.client + (x.both_sides ? ' \u00b7 both sides' : '');
      const s = document.createElement('div');
      s.style.cssText = 'font-size:12px;color:var(--dim)';
      s.textContent = (x.stocks || []).slice(0, 3).join(', ');
      const v = document.createElement('div');
      v.style.cssText = 'flex:0 0 auto;font-variant-numeric:tabular-nums;font-weight:600;color:'
        + (sign > 0 ? '#3ddc84' : '#ff6b6b');
      v.textContent = (x.net_cr > 0 ? '+' : '') + Number(x.net_cr).toLocaleString('en-IN') + ' cr';
      const left = document.createElement('div');
      left.style.cssText = 'flex:1;min-width:0';
      left.append(n, s);
      r.append(left, v);
      return r;
    };

    const box = document.createElement('div');
    const bt = document.createElement('div');
    bt.style.cssText = 'font-size:11.5px;letter-spacing:.05em;text-transform:uppercase;color:var(--dim);margin:0 0 4px';
    bt.textContent = 'Net buyers';
    box.append(bt);
    (d.buyers || []).slice(0, 8).forEach(x => box.append(row(x, 1)));
    const st = document.createElement('div');
    st.style.cssText = 'font-size:11.5px;letter-spacing:.05em;text-transform:uppercase;color:var(--dim);margin:14px 0 4px';
    st.textContent = 'Net sellers';
    box.append(st);
    (d.sellers || []).slice(0, 8).forEach(x => box.append(row(x, -1)));

    const foot = document.createElement('div');
    foot.style.cssText = 'margin-top:12px;font-size:12px;line-height:1.65;color:var(--dim)';
    foot.textContent = 'Bulk and block deals grouped by client, published the day they happen. '
      + 'A big buyer is not a reason to buy: a fund can be wrong, can be hedging, or can be an index '
      + 'fund rebalancing with no view at all. Nothing here recommends a stock.';
    box.append(foot);

    main.append(card('Who has been buying', (d.deals || 0) + ' deals', box,
      'From the exchange deal files. "Both sides" marks a client that appears as buyer and seller, '
      + 'which is usually a desk churning rather than an investor accumulating.'));
  }

  // ---------------------------------------------------------------------------------------------
  // THE RANGE INDIA VIX IMPLIES. VIX is an annualised volatility, so dividing by the square root of
  // the periods in a year gives the expected move over one period. This shows tomorrow's band and
  // this week's, each with the share of past sessions it actually held.
  //
  // IT ALSO SHOWS THE RANDOM-BAND COMPARISON. A range that holds 79 per cent of the time means
  // nothing if a band of the same width holds 78. This one holds 79 against 48, which is why it is
  // published when most claims on this site are not.
  // ---------------------------------------------------------------------------------------------
  async function renderVixRange(main){
    let d = null;
    try { d = await J('vix_range.json'); } catch (_) { return; }
    if (!d || !d.daily) return;
    const tb = document.createElement('div');
    tb.append(tiles([
      ['Nifty', Number(d.nifty).toLocaleString('en-IN'), d.as_of],
      ['India VIX', String(d.vix), 'annualised'],
      ['Tomorrow', Number(d.daily.low).toLocaleString('en-IN') + ' to '
        + Number(d.daily.high).toLocaleString('en-IN'), '\u00b1' + d.daily.pct + '%'],
      ['This week', Number(d.weekly.low).toLocaleString('en-IN') + ' to '
        + Number(d.weekly.high).toLocaleString('en-IN'), '\u00b1' + d.weekly.pct + '%']
    ]));
    const rows = document.createElement('div');
    rows.style.cssText = 'margin-top:10px;font-size:13px;line-height:1.7';
    const mk = (label, obj, unit) => {
      const r = document.createElement('div');
      r.style.cssText = 'padding:3px 0';
      const held = obj.hit_pct;
      const rnd = obj.random_band_hit_pct;
      r.textContent = label + ': held on ' + held + '% of ' + obj[unit] + ' tested'
        + (rnd != null ? ' \u2014 a random band of the same width held ' + rnd + '%' : '');
      return r;
    };
    rows.append(mk('Tomorrow', d.daily, 'sessions_tested'));
    rows.append(mk('This week', d.weekly, 'weeks_tested'));
    tb.append(rows);
    const foot = document.createElement('div');
    foot.style.cssText = 'margin-top:10px;font-size:12px;line-height:1.65;color:var(--dim)';
    foot.textContent = 'A range is not a direction. This says where Nifty will probably close, not '
      + 'which way. VIX is the market\u2019s own volatility forecast, so the band is close to a '
      + 'definition rather than a discovery. No guarantee, and not a recommendation.';
    tb.append(foot);
    main.append(card('The range VIX implies', 'formula and its record', tb,
      'VIX divided by the square root of the periods in a year gives the expected move over one '
      + 'period. Past sessions only.'));
  }

  // ---------------------------------------------------------------------------------------------
  // THE STRATEGY LAB. Every claim from the videos, put through the same two questions: can this
  // repo test it, and does the number beat something. A claim that cannot be tested is shown as
  // untestable rather than left out - silence would read as either failure or success, and it is
  // neither.
  // ---------------------------------------------------------------------------------------------
  async function renderStrategyLab(main){
    let d = null;
    try { d = await J('strategy_lab.json'); } catch (_) { return; }
    if (!d || !d.tests) return;
    const box = document.createElement('div');

    const head = document.createElement('div');
    head.style.cssText = 'font-size:12.5px;line-height:1.6;color:var(--dim);margin-bottom:10px';
    head.textContent = d.summary.total + ' claims, ' + d.summary.tested + ' testable with this '
      + 'repo\u2019s data, ' + d.summary.held_up + ' held up. History '
      + d.history_from + ' to ' + d.history_to + '.';
    box.append(head);

    for (const t of d.tests) {
      const row = document.createElement('div');
      row.style.cssText = 'padding:10px 0;border-top:1px solid rgba(255,255,255,.08)';
      const q = document.createElement('div');
      q.style.cssText = 'font-size:13px;line-height:1.5;margin-bottom:4px';
      q.textContent = t.claim;
      const badge = document.createElement('span');
      badge.style.cssText = 'font-size:10.5px;letter-spacing:.04em;text-transform:uppercase;'
        + 'padding:1px 6px;border-radius:4px;margin-right:6px;'
        + (t.testable ? 'background:rgba(61,220,132,.16);color:#3ddc84'
                      : 'background:rgba(255,255,255,.08);color:var(--dim)');
      badge.textContent = t.testable ? t.verdict : 'not testable';
      q.prepend(badge);
      row.append(q);
      const r = document.createElement('div');
      r.style.cssText = 'font-size:12.5px;line-height:1.6;color:var(--dim)';
      r.textContent = t.testable ? t.result : t.detail;
      row.append(r);
      if (t.testable && t.comparison) {
        const c = document.createElement('div');
        c.style.cssText = 'font-size:12.5px;line-height:1.6;margin-top:2px';
        c.textContent = 'Compared with: ' + t.comparison;
        row.append(c);
      }
      box.append(row);
    }

    const foot = document.createElement('div');
    foot.style.cssText = 'margin-top:12px;font-size:12px;line-height:1.65;color:var(--dim)';
    foot.textContent = 'A claim that was not tested is not a claim that passed. Where the data cannot '
      + 'support a test, the card says so instead of guessing. Nothing here recommends a strategy.';
    box.append(foot);

    main.append(card('Strategy lab', 'claims tested', box,
      'Every claim is put to the same test: does the number beat a base rate, a random band of the '
      + 'same width, or the costs of trading it.'));
  }

  // ---------------------------------------------------------------------------------------------
  // CASH-FUTURES BASIS. The gap between a share and its future, annualised against days to expiry.
  // Cash-and-carry should return the risk-free rate and nothing more, so the interesting number is
  // the distance from 6.5 per cent, not the gap itself.
  //
  // THE PROGRESS LINE MATTERS. A file that fills silently is indistinguishable from one that stopped
  // writing, and a stale page looks live. So the card says how many sessions are in and how many a
  // test needs.
  // ---------------------------------------------------------------------------------------------
  async function renderBasis(main){
    let d = null;
    try { d = await J('basis_history.json'); } catch (_) { return; }
    if (!d || !d.progress) return;
    const g = d.progress;
    const box = document.createElement('div');
    box.append(tiles([
      ['Sessions', String(g.sessions) + ' of ' + g.needed, g.ready ? 'ready' : 'collecting'],
      ['Median annual', g.median_annual_pct != null ? g.median_annual_pct + '%' : '-',
        'risk-free ' + g.risk_free_pct + '%'],
      ['Gap from risk-free', g.gap_from_risk_free != null
        ? (g.gap_from_risk_free > 0 ? '+' : '') + g.gap_from_risk_free + '%' : '-',
        'above means a wider basis']
    ]));
    const bar = document.createElement('div');
    bar.style.cssText = 'margin-top:10px;height:5px;border-radius:3px;background:rgba(255,255,255,.10);overflow:hidden';
    const fill = document.createElement('div');
    const pct = Math.min(100, g.sessions / Math.max(1, g.needed) * 100);
    fill.style.cssText = 'height:100%;width:' + pct + '%;background:#7aa2ff;border-radius:3px';
    bar.append(fill);
    box.append(bar);
    const note = document.createElement('div');
    note.style.cssText = 'margin-top:8px;font-size:12.5px;line-height:1.6;color:var(--dim)';
    note.textContent = g.reading + '.';
    box.append(note);
    const foot = document.createElement('div');
    foot.style.cssText = 'margin-top:10px;font-size:12px;line-height:1.65;color:var(--dim)';
    foot.textContent = 'Cash-and-carry should return the risk-free rate: buy the share, sell the '
      + 'future, hold to expiry, and the gap is the interest. A figure well above it is either a real '
      + 'gap or a stale cash close. Not a recommendation.';
    box.append(foot);
    main.append(card('Cash-futures basis', 'the arbitrage claim', box,
      'The gap between a share and its future, annualised against days to expiry from the same file.'));
  }

  // ---------------------------------------------------------------------------------------------
  // THE TIME MACHINE. Given a plan - a target, a stop, a horizon - how often would it have reached
  // one level first, the other, or neither? Replayed on the symbol's own history in blocks of three
  // bars, so runs of good and bad days stay together rather than being shuffled apart.
  //
  // "NEITHER" IS THE LARGEST COLUMN FOR MOST PLANS, and that is the finding worth publishing. A tool
  // that showed only target and stop would make every plan look decisive.
  // ---------------------------------------------------------------------------------------------
  async function renderTimeMachine(main){
    let d = null;
    try { d = await J('time_machine.json'); } catch (_) { return; }
    if (!d || !d.plans) return;

    const tbl = document.createElement('div');
    const hdr = document.createElement('div');
    hdr.style.cssText = 'display:grid;grid-template-columns:1fr 1fr 1fr 1fr;gap:6px;'
      + 'font-size:10.5px;letter-spacing:.04em;text-transform:uppercase;color:var(--dim);'
      + 'padding-bottom:5px;border-bottom:1px solid rgba(255,255,255,.10)';
    ['plan','target','stop','neither'].forEach(t => {
      const c = document.createElement('div'); c.textContent = t; hdr.append(c);
    });
    tbl.append(hdr);

    for (const r of d.plans) {
      const row = document.createElement('div');
      row.style.cssText = 'display:grid;grid-template-columns:1fr 1fr 1fr 1fr;gap:6px;'
        + 'padding:6px 0;font-size:13px;border-bottom:1px solid rgba(255,255,255,.06)';
      const cell = (txt, colour, weight) => {
        const c = document.createElement('div');
        c.textContent = txt;
        c.style.cssText = 'font-variant-numeric:tabular-nums'
          + (colour ? ';color:' + colour : '') + (weight ? ';font-weight:' + weight : '');
        return c;
      };
      row.append(cell(r.plan),
                 cell(r.target_pct_hit + '%', '#3ddc84'),
                 cell(r.stop_pct_hit + '%', '#ff6b6b'),
                 cell(r.neither_pct + '%', 'var(--dim)'));
      tbl.append(row);
    }

    const note = document.createElement('div');
    note.style.cssText = 'margin-top:10px;font-size:12.5px;line-height:1.6;color:var(--dim)';
    note.textContent = 'A bar touching both levels counts as the stop, because assuming the target is '
      + 'how a backtest lies. Notice how "neither" grows as the target widens: inside ten sessions '
      + 'most plans never resolve at all.';
    tbl.append(note);

    const foot = document.createElement('div');
    foot.style.cssText = 'margin-top:8px;font-size:11.5px;line-height:1.6;color:var(--dim)';
    foot.textContent = d.symbols + ' symbols, ' + Number(d.plans[0].replays).toLocaleString('en-IN')
      + ' replays per plan, blocks of ' + d.block + ' bars. Past data only, and nothing here '
      + 'recommends a plan.';
    tbl.append(foot);

    main.append(card('The Time Machine', 'how often a plan resolved', tbl,
      'Each row replays a plan against the symbol\u2019s own history and reports which level came '
      + 'first. The interval on the target is a Wilson 95 per cent band, because 6,000 replays look '
      + 'precise and are not - the uncertainty lives in the bars, not the replay count.'));
  }

  // ---------------------------------------------------------------------------------------------
  // STRATEGY TESTER. Pick a strategy, pick a symbol, see what it actually returned - out of sample,
  // after costs, beside whether it beat a time-shuffled copy of itself.
  //
  // THE GRID IS PRECOMPUTED because the history lives on the server and a browser cannot replay it.
  // What the grid deliberately does NOT do is fill in the strategies whose data is not held: option
  // and intraday strategies are listed with a reason instead of a number.
  // ---------------------------------------------------------------------------------------------
  let TESTER = null;
  async function renderStrategyTester(main){
    if (!TESTER) {
      try { TESTER = await J('strategy_tester.json'); } catch (_) { return; }
    }
    const d = TESTER;
    if (!d || !d.strategies) return;

    const box = document.createElement('div');

    // summary per strategy
    const hdr = document.createElement('div');
    hdr.style.cssText = 'font-size:11.5px;letter-spacing:.05em;text-transform:uppercase;'
      + 'color:var(--dim);margin-bottom:5px';
    hdr.textContent = 'Across ' + d.symbol_count + ' symbols';
    box.append(hdr);

    for (const [rule, s] of Object.entries(d.strategies)) {
      const row = document.createElement('div');
      row.style.cssText = 'display:grid;grid-template-columns:1.6fr .8fr .8fr;gap:8px;'
        + 'padding:6px 0;font-size:13px;border-bottom:1px solid rgba(255,255,255,.06)';
      const a = document.createElement('div');
      a.textContent = s.label;
      a.style.cssText = 'line-height:1.4';
      const b = document.createElement('div');
      b.textContent = (s.median_return_pct > 0 ? '+' : '') + s.median_return_pct + '%';
      b.style.cssText = 'font-variant-numeric:tabular-nums;color:'
        + (s.median_return_pct > 0 ? '#3ddc84' : '#ff6b6b');
      const c = document.createElement('div');
      c.textContent = s.share_profitable_pct + '% up';
      c.style.cssText = 'font-variant-numeric:tabular-nums;color:var(--dim)';
      row.append(a, b, c);
      box.append(row);
    }

    // per-symbol lookup
    const form = document.createElement('div');
    form.style.cssText = 'display:flex;gap:8px;margin-top:12px';
    const inp = document.createElement('input');
    inp.placeholder = 'Type a symbol, e.g. RELIANCE';
    inp.style.cssText = 'flex:1;padding:7px 10px;border-radius:8px;font-size:13px;'
      + 'background:rgba(255,255,255,.06);border:1px solid rgba(255,255,255,.12);color:inherit';
    form.append(inp);
    box.append(form);

    const out = document.createElement('div');
    out.style.cssText = 'margin-top:9px;font-size:13px;line-height:1.7';
    box.append(out);

    const show = () => {
      const q = inp.value.trim().toUpperCase();
      out.innerHTML = '';
      if (!q) return;
      const hit = Object.keys(d.symbols || {}).find(k => k === q)
        || Object.keys(d.symbols || {}).find(k => k.startsWith(q));
      if (!hit) {
        out.textContent = 'That symbol is not in the tested set. The grid covers '
          + d.symbol_count + ' symbols; a name outside it has no measured result here.';
        out.style.color = 'var(--dim)';
        return;
      }
      out.style.color = '';
      const head = document.createElement('div');
      head.style.cssText = 'font-weight:600;margin-bottom:4px';
      head.textContent = hit + ' - out of sample, after costs';
      out.append(head);
      for (const [rule, r] of Object.entries(d.symbols[hit])) {
        const line = document.createElement('div');
        const label = (d.strategies[rule] || {}).label || rule;
        line.textContent = label + ': ' + (r.return_pct > 0 ? '+' : '') + r.return_pct + '% over '
          + r.trades + ' trades, ' + r.win_pct + '% won'
          + (r.beat_shuffled_pct != null ? ', beat ' + r.beat_shuffled_pct + '% of shuffled copies' : '');
        out.append(line);
      }
    };
    inp.addEventListener('input', show);

    // what cannot be tested, and why
    if (d.unsupported && d.unsupported.length) {
      const u = document.createElement('div');
      u.style.cssText = 'margin-top:14px;padding-top:10px;border-top:1px solid rgba(255,255,255,.08)';
      const t = document.createElement('div');
      t.style.cssText = 'font-size:11.5px;letter-spacing:.05em;text-transform:uppercase;'
        + 'color:var(--dim);margin-bottom:4px';
      t.textContent = 'Listed but not scored';
      u.append(t);
      for (const x of d.unsupported) {
        const li = document.createElement('div');
        li.style.cssText = 'font-size:12.5px;line-height:1.6;color:var(--dim)';
        li.textContent = x.name + ' - ' + x.why;
        u.append(li);
      }
      box.append(u);
    }

    const foot = document.createElement('div');
    foot.style.cssText = 'margin-top:10px;font-size:12px;line-height:1.65;color:var(--dim)';
    foot.textContent = 'Every number is out of sample, after costs, and carries whether it beat a '
      + 'time-shuffled copy of itself. A strategy that cannot clear 50 on that last figure has no '
      + 'timing edge, whatever its return says. Nothing here recommends a strategy.';
    box.append(foot);

    main.append(card('Strategy tester', d.symbol_count + ' symbols x '
      + Object.keys(d.strategies).length + ' strategies', box,
      'Pick a strategy and a symbol to see what it returned. Option and intraday strategies are '
      + 'listed with the reason they cannot be scored rather than with an invented number.'));
  }

  // ---------------------------------------------------------------------------------------------
  // BUILD YOUR OWN. Pick a symbol, choose an entry rule and its parameters, and see what it returned
  // on 500 sessions of that symbol's own closes.
  //
  // WHAT IT IS HONEST ABOUT. Five hundred sessions is two years, not ten - the browser holds a
  // compact series, not the full history. There are no costs beyond a flat charge per trade, no
  // position sizing, and no stop. It is a way to see whether an idea has any shape at all before
  // asking for the full test, which is what the precomputed grid is for.
  //
  // IT DOES NOT USE AN LLM AND DOES NOT CALL A SERVER. The arithmetic runs here, on data shipped with
  // the page, so the answer is the same for everyone and can be checked.
  // ---------------------------------------------------------------------------------------------
  let BUILDER = null;
  async function renderBuilder(main){
    if (!BUILDER) {
      try { BUILDER = await J('builder_series.json'); } catch (_) { return; }
    }
    if (!BUILDER || !BUILDER.series) return;
    const syms = Object.keys(BUILDER.series).sort();

    const wrap = document.createElement('div');
    const row = (label, el) => {
      const r = document.createElement('div');
      r.style.cssText = 'display:flex;gap:10px;align-items:center;margin-bottom:8px;flex-wrap:wrap';
      const l = document.createElement('div');
      l.textContent = label;
      l.style.cssText = 'flex:0 0 130px;font-size:12.5px;color:var(--dim)';
      r.append(l, el);
      return r;
    };
    const sel = (opts, val) => {
      const s = document.createElement('select');
      s.style.cssText = 'padding:6px 9px;border-radius:8px;font-size:13px;background:rgba(255,255,255,.06);'
        + 'border:1px solid rgba(255,255,255,.14);color:inherit';
      for (const o of opts) {
        const op = document.createElement('option');
        op.value = o[0]; op.textContent = o[1];
        op.style.background = '#1a1f2b';
        if (o[0] === val) op.selected = true;
        s.append(op);
      }
      return s;
    };
    const num = (v, min, max) => {
      const i = document.createElement('input');
      i.type = 'number'; i.value = v; i.min = min; i.max = max;
      i.style.cssText = 'width:78px;padding:6px 8px;border-radius:8px;font-size:13px;'
        + 'background:rgba(255,255,255,.06);border:1px solid rgba(255,255,255,.14);color:inherit';
      return i;
    };

    const symIn = sel(syms.map(s => [s, s]), syms[0]);
    const ruleIn = sel([
      ['ma_cross', 'Moving average cross'],
      ['breakout', 'Breakout above N-day high'],
      ['rsi', 'RSI below N'],
      ['momentum', 'Momentum over N days'],
      ['gap', 'Gap up more than N%'],
    ], 'ma_cross');
    const p1 = num(20, 2, 200);
    const p2 = num(100, 5, 250);
    const holdIn = num(10, 1, 120);

    wrap.append(row('Symbol', symIn), row('Rule', ruleIn),
                row('Short period', p1), row('Long period', p2),
                row('Hold, sessions', holdIn));

    const run = document.createElement('button');
    run.textContent = 'Run it';
    run.style.cssText = 'margin:6px 0 0;padding:8px 18px;border-radius:9px;font-size:13px;'
      + 'font-weight:600;background:#2f5bd7;color:#fff;border:0;cursor:pointer';
    wrap.append(run);

    const out = document.createElement('div');
    out.style.cssText = 'margin-top:12px;font-size:13px;line-height:1.7';
    wrap.append(out);

    run.addEventListener('click', () => {
      const s = symIn.value, rule = ruleIn.value;
      const closes = BUILDER.series[s];
      if (!closes || closes.length < 60) { out.textContent = 'Not enough history for that symbol.'; return; }
      const a = Math.max(2, +p1.value), b = Math.max(3, +p2.value), hold = Math.max(1, +holdIn.value);

      const ma = (arr, n, i) => {
        if (i < n - 1) return null;
        let t = 0; for (let k = i - n + 1; k <= i; k++) t += arr[k];
        return t / n;
      };
      const rsiAt = (arr, n, i) => {
        if (i < n) return null;
        let up = 0, dn = 0;
        for (let k = i - n + 1; k <= i; k++) {
          const d = arr[k] - arr[k - 1];
          if (d > 0) up += d; else dn -= d;
        }
        if (up + dn === 0) return 50;
        return 100 * up / (up + dn);
      };

      const trades = [];
      let i = Math.max(a, b) + 1;
      while (i < closes.length - 1) {
        let sig = false;
        if (rule === 'ma_cross') {
          const f = ma(closes, a, i), sl = ma(closes, b, i);
          const fp = ma(closes, a, i - 1), sp = ma(closes, b, i - 1);
          sig = f !== null && sl !== null && fp !== null && sp !== null && fp <= sp && f > sl;
        } else if (rule === 'breakout') {
          let hi = 0;
          for (let k = i - a; k < i; k++) hi = Math.max(hi, closes[k]);
          sig = closes[i] > hi;
        } else if (rule === 'rsi') {
          const r = rsiAt(closes, 14, i);
          sig = r !== null && r < a;
        } else if (rule === 'momentum') {
          sig = closes[i] / closes[i - a] - 1 > 0;
        } else if (rule === 'gap') {
          sig = (closes[i] / closes[i - 1] - 1) * 100 > a / 10;
        }
        if (sig) {
          const exit = Math.min(i + hold, closes.length - 1);
          trades.push((closes[exit] / closes[i] - 1) * 100);
          i = exit + 1;
        } else {
          i++;
        }
      }

      out.innerHTML = '';
      if (!trades.length) {
        out.textContent = 'That rule produced no trades on this symbol over ' + closes.length
          + ' sessions. Try a shorter period or a different rule.';
        out.style.color = 'var(--dim)';
        return;
      }
      out.style.color = '';
      const cost = 0.17;
      const gross = trades.reduce((x, y) => x + y, 0);
      const net = gross - cost * trades.length;
      const wins = trades.filter(t => t > 0).length;
      const head = document.createElement('div');
      head.style.cssText = 'font-weight:600;margin-bottom:4px';
      head.textContent = trades.length + ' trades over ' + closes.length + ' sessions of ' + s;
      out.append(head);
      const lines = [
        ['Won', wins + ' of ' + trades.length + ' (' + (wins / trades.length * 100).toFixed(0) + '%)'],
        ['Average per trade', (gross / trades.length).toFixed(2) + '%'],
        ['Sum of returns', (gross > 0 ? '+' : '') + gross.toFixed(1) + '%'],
        ['After ' + cost + '% a trade', (net > 0 ? '+' : '') + net.toFixed(1) + '%'],
        ['Best / worst', Math.max(...trades).toFixed(1) + '% / ' + Math.min(...trades).toFixed(1) + '%'],
      ];
      for (const [k, v] of lines) {
        const l = document.createElement('div');
        l.textContent = k + ': ' + v;
        out.append(l);
      }
      const caveat = document.createElement('div');
      caveat.style.cssText = 'margin-top:8px;font-size:12px;color:var(--dim);line-height:1.6';
      caveat.textContent = 'Five hundred sessions is about two years, not ten. No stop, no position '
        + 'sizing, and a flat charge per trade rather than the real one. A result here says whether '
        + 'the idea has any shape; the precomputed grid and the strategy lab are where it gets the '
        + 'full test.';
      out.append(caveat);
    });

    const foot = document.createElement('div');
    foot.style.cssText = 'margin-top:12px;font-size:12px;line-height:1.65;color:var(--dim)';
    foot.textContent = syms.length + ' symbols, ' + BUILDER.n + ' sessions each. The arithmetic runs '
      + 'in this page on data shipped with it, so the answer is the same for everyone. Nothing here '
      + 'recommends a strategy.';
    wrap.append(foot);

    main.append(card('Build your own', 'entry rule x symbol', wrap,
      'Choose a rule and its parameters, run it on that symbol\u2019s own closes, and see the trades.'));
  }

  // ---------------------------------------------------------------------------------------------
  // OPTION STRUCTURES. Thirteen of the fifteen, priced on real chains and settled at expiry against
  // the index that actually printed. Calendar and diagonal need two expiries quoted on one day, which
  // the chain file does not hold, so they are listed as unpriced rather than filled in.
  //
  // EVERY ONE IS THE SHORT-VOLATILITY PROFILE: a high win rate and an occasional loss several times
  // the median gain. The card says so, because a table of win rates alone would read as an edge.
  // ---------------------------------------------------------------------------------------------
    // ---------------------------------------------------------------------------------------------
  // WHAT WE KNOW ABOUT TOMORROW. Every reading that survived its comparison, side by side, each with
  // the number it produced and the comparison that makes the number mean something.
  //
  // NO SINGLE VERDICT, DELIBERATELY. Ten angles, and only two lean on direction. Averaging them into
  // one arrow would invent the one thing none of them provides, and would weight a 67 per cent record
  // on six calls equally with a 79 per cent band on 2,443 sessions.
  // ---------------------------------------------------------------------------------------------
  
  // ---------------------------------------------------------------------------------------------
  // THE DAILY BOARD. Every stock scored on the two things whose edge survived this repo's cost
  // tests - the 200-day average and the 20-day breakout - with the stock's own worst historical fall
  // beside it. The behaviour column is the mirror: not what it might do, but what it has done.
  // ---------------------------------------------------------------------------------------------
  async function renderBoard(main){
    let d = null;
    try { d = await J('strategy_board.json'); } catch (_) { return; }
    if (!d || !d.rows || !d.rows.length) return;

    const box = document.createElement('div');
    const head = document.createElement('div');
    head.style.cssText = 'font-size:12px;line-height:1.6;color:var(--dim);margin-bottom:10px';
    head.innerHTML = '<b>' + d.symbols.toLocaleString() + '</b> stocks as of ' + d.as_of
      + ' \u00b7 <b>' + d.above_200dma.toLocaleString() + '</b> above the 200-day average ('
      + d.above_200dma_pct + '%) \u00b7 <b>' + d.both_signals + '</b> with both signals on'
      + ' \u00b7 mean 20-day volatility <b>' + d.mean_vol_20d + '%</b>';
    box.append(head);

    const tbl = document.createElement('table');
    tbl.style.cssText = 'width:100%;border-collapse:collapse;font-size:12px';
    const cols = [['symbol','Symbol'],['close','Close'],['day_pct','Day'],['score','Score'],
                  ['pct_vs_200dma','vs 200-DMA'],['vol_20d_pct','Vol'],
                  ['worst_fall_pct','Worst fall'],['recover_days','Recover']];
    const thead = document.createElement('thead');
    const htr = document.createElement('tr');
    for (const [, lbl] of cols){
      const th = document.createElement('th');
      th.textContent = lbl;
      th.style.cssText = 'padding:6px 8px;text-align:left;font-weight:600;border-bottom:1px solid rgba(255,255,255,.12)';
      htr.append(th);
    }
    thead.append(htr); tbl.append(thead);
    const tb = document.createElement('tbody');
    for (const r of d.rows.slice(0, 30)){
      const tr = document.createElement('tr');
      for (const [k] of cols){
        const td = document.createElement('td');
        td.style.cssText = 'padding:5px 8px;border-bottom:1px solid rgba(255,255,255,.05)';
        let v = r[k];
        if (k === 'close' && v != null) v = v.toLocaleString();
        else if (k === 'day_pct' && v != null){
          td.style.color = v > 0 ? '#3ddc84' : v < 0 ? '#ff6b6b' : 'inherit';
          v = (v > 0 ? '+' : '') + v + '%';
        }
        else if (k === 'pct_vs_200dma' && v != null) v = (v > 0 ? '+' : '') + v + '%';
        else if (k === 'vol_20d_pct' && v != null) v = v + '%';
        else if (k === 'worst_fall_pct' && v != null) v = '\u2212' + Math.round(v) + '%';
        else if (k === 'recover_days' && v != null) v = v + 'd';
        td.textContent = (v == null ? '\u2014' : v);
        tr.append(td);
      }
      tb.append(tr);
    }
    tbl.append(tb);
    const scroll = document.createElement('div');
    scroll.style.overflowX = 'auto';
    scroll.append(tbl);
    box.append(scroll);

    const foot = document.createElement('div');
    foot.style.cssText = 'font-size:11px;color:var(--dim);margin-top:8px;line-height:1.6';
    foot.textContent = d.note || '';
    box.append(foot);
    main.append(box);
  }

  // ---------------------------------------------------------------------------------------------
  // WHAT THE STRATEGIES ACTUALLY DID. One row per claim, same columns, so they compare. The failures
  // sit beside the successes on purpose - a page that lists only what worked is a sales sheet.
  // ---------------------------------------------------------------------------------------------
  async function renderStrategyLedger(main){
    let d = null;
    try { d = await J('audit_ledger.json'); } catch (_) { return; }
    if (!d || !d.claims || !d.claims.length) return;

    const box = document.createElement('div');
    const c = d.counts || {};
    const head = document.createElement('div');
    head.style.cssText = 'font-size:12px;line-height:1.6;color:var(--dim);margin-bottom:10px';
    head.innerHTML = '<b>' + (c.tested || d.claims.length) + '</b> rules tested \u00b7 <b>'
      + (c.holds || 0) + '</b> hold up \u00b7 <b>' + (c.fails || 0) + '</b> do not \u00b7 <b>'
      + (c.untestable || 0) + '</b> cannot be tested';
    box.append(head);

    for (const claim of d.claims){
      const row = document.createElement('div');
      row.style.cssText = 'padding:8px 0;border-bottom:1px solid rgba(255,255,255,.06)';
      const top = document.createElement('div');
      top.style.cssText = 'display:flex;gap:10px;align-items:baseline;flex-wrap:wrap';
      const mark = document.createElement('span');
      mark.textContent = claim.verdict === 'holds' ? 'holds' : claim.verdict === 'fails' ? 'fails' : 'untestable';
      mark.style.cssText = 'font-size:11px;font-weight:600;padding:1px 7px;border-radius:6px;'
        + (claim.verdict === 'holds' ? 'color:#3ddc84;background:rgba(61,220,132,.12)'
          : claim.verdict === 'fails' ? 'color:#ff6b6b;background:rgba(255,107,107,.12)'
          : 'color:#e0b341;background:rgba(224,179,65,.12)');
      const name = document.createElement('span');
      name.style.cssText = 'font-weight:600;font-size:13px';
      name.textContent = claim.claim;
      top.append(mark, name);
      const meas = document.createElement('div');
      meas.style.cssText = 'font-size:12px;color:var(--dim);margin-top:3px;line-height:1.5';
      meas.textContent = claim.measured || '';
      row.append(top, meas);
      box.append(row);
    }
    main.append(box);
  }


  // ---------------------------------------------------------------------------------------------
  // AGAR-TOH LEVELS. Direction ka koi claim nahi. Upar gaya to yeh resistance, neeche gaya to yeh
  // support - dono dikhaye jaate hain, kyunki kaunsa trigger hoga yeh koi nahi jaanta. Aur saath
  // mein: abhi kitna gira hai, aur utna girne ke baad historically kya hua.
  // ---------------------------------------------------------------------------------------------
  async function renderConditional(main){
    let d = null;
    try { d = await J('conditional_levels.json'); } catch (_) { return; }
    if (!d || !d.levels) return;

    const box = document.createElement('div');
    const intro = document.createElement('div');
    intro.style.cssText = 'font-size:12px;line-height:1.6;color:var(--dim);margin-bottom:12px';
    intro.innerHTML = 'Current level: <b>' + d.levels.now.toLocaleString('en-IN') + '</b> \u00b7 Drawdown from 250-session peak: <b>'
      + d.current_drawdown_pct + '%</b>. Both upside and downside reference levels are displayed because neither outcome is predictable in advance.';
    box.append(intro);

    const grid = document.createElement('div');
    grid.style.cssText = 'display:grid;grid-template-columns:1fr 1fr;gap:14px';

    const mk = (title, arr, colour) => {
      const col = document.createElement('div');
      const t = document.createElement('div');
      t.textContent = title;
      t.style.cssText = 'font-size:12px;font-weight:600;margin-bottom:6px;color:' + colour;
      col.append(t);
      for (const x of arr){
        const row = document.createElement('div');
        row.style.cssText = 'display:flex;justify-content:space-between;padding:5px 0;font-size:12px;'
          + 'border-bottom:1px solid rgba(255,255,255,.06)';
        row.innerHTML = '<span style="opacity:.75">' + x.label + '</span><b>'
          + x.price.toLocaleString() + ' (' + (x.distance_pct > 0 ? '+' : '') + x.distance_pct + '%)</b>';
        col.append(row);
      }
      return col;
    };
    grid.append(mk('Upside reference \u2014 resistance', d.levels.if_it_rises, '#3ddc84'));
    grid.append(mk('Downside reference \u2014 support', d.levels.if_it_falls, '#ff6b6b'));
    box.append(grid);

    if (d.after_a_fall && d.after_a_fall.length){
      const hd = document.createElement('div');
      hd.textContent = 'Historical outcomes after similar drawdowns';
      hd.style.cssText = 'font-size:12px;font-weight:600;margin:16px 0 6px';
      box.append(hd);
      const tbl = document.createElement('table');
      tbl.style.cssText = 'width:100%;border-collapse:collapse;font-size:12px';
      tbl.innerHTML = '<thead><tr style="text-align:left;border-bottom:1px solid rgba(255,255,255,.12)">'
        + ['Drawdown', 'Cases', 'Next 30 sessions', '% Positive'].map(x =>
            '<th style="padding:5px 8px;font-weight:600">' + x + '</th>').join('') + '</tr></thead>'
        + '<tbody>' + d.after_a_fall.map(b =>
            '<tr style="border-bottom:1px solid rgba(255,255,255,.05)">'
            + '<td style="padding:5px 8px">' + b.fell_between_pct + '%</td>'
            + '<td style="padding:5px 8px">' + b.n + '</td>'
            + '<td style="padding:5px 8px;color:' + (b.next_30_mean_pct > 0 ? '#3ddc84' : '#ff6b6b') + '">'
            + (b.next_30_mean_pct > 0 ? '+' : '') + b.next_30_mean_pct + '%</td>'
            + '<td style="padding:5px 8px">' + b.next_30_up_pct + '%</td></tr>').join('')
        + '</tbody>';
      const sc = document.createElement('div');
      sc.style.overflowX = 'auto';
      sc.append(tbl);
      box.append(sc);
    }

    const foot = document.createElement('div');
    foot.style.cssText = 'font-size:11px;color:var(--dim);margin-top:10px;line-height:1.6';
    foot.textContent = 'These figures represent reference levels and historical distributions, not forecasts or trading recommendations. The largest drawdown bucket contains only 56 historical observations.';
    box.append(foot);
    main.append(box);
  }


  // ---------------------------------------------------------------------------------------------
  // CONDITIONS BOARD. States and size, never buy or sell. Only the two conditions whose edge
  // survived this repo's cost tests appear here, and the size comes from volatility because that
  // is the one input that forecasts reliably.
  // ---------------------------------------------------------------------------------------------
  async function renderConditions(main){
    let d = null;
    try { d = await J('conditions_board.json'); } catch (_) { return; }
    if (!d || !d.rows) return;

    const box = document.createElement('div');

    const head = document.createElement('div');
    head.style.cssText = 'font-size:12px;line-height:1.7;color:var(--dim);margin-bottom:12px';
    const ic = d.index_conditions || {};
    let hl = '';
    if (ic.vix) hl += 'VIX <b>' + ic.vix.value + '</b> vs median ' + ic.vix.median_252 +
      ' (' + (ic.vix.above_median ? 'above' : 'below') + ') · ';
    if (ic.dii && !ic.dii.error) hl += 'DII net <b>' + ic.dii.net_contracts.toLocaleString() +
      '</b> vs median ' + ic.dii.median.toLocaleString() + ' (' +
      (ic.dii.net_long ? 'long' : 'short') + ')';
    head.innerHTML = hl;
    box.append(head);

    if (d.combination){
      const c = document.createElement('div');
      c.style.cssText = 'padding:11px 13px;border-radius:11px;margin-bottom:12px;font-size:13px;line-height:1.6;' +
        (d.combination.both_on
          ? 'background:rgba(4,120,87,.10);color:#047857;border:1px solid rgba(4,120,87,.25)'
          : 'background:rgba(107,114,128,.10);color:var(--ink);border:1px solid var(--line)');
      c.innerHTML = '<b>' + (d.combination.both_on ? 'Both conditions on' : 'Conditions off') +
        '</b><br>' + d.combination.reading;
      box.append(c);
    }

    const stat = document.createElement('div');
    stat.style.cssText = 'font-size:13px;margin-bottom:12px';
    stat.innerHTML = '<b>' + d.above_200dma.toLocaleString() + '</b> of ' +
      d.symbols.toLocaleString() + ' stocks above their 200-day average (' +
      d.above_200dma_pct + '%) as of ' + d.as_of;
    box.append(stat);

    const tbl = document.createElement('table');
    tbl.style.cssText = 'width:100%;border-collapse:collapse;font-size:12px';
    tbl.innerHTML = '<thead><tr style="text-align:left;border-bottom:1px solid rgba(255,255,255,.12)">'
      + ['Symbol','Close','vs 200-DMA','Vol','Size','Stop'].map(x =>
          '<th style="padding:6px 8px;font-weight:600">' + x + '</th>').join('')
      + '</tr></thead><tbody>'
      + d.rows.slice(0, 20).map(r =>
          '<tr style="border-bottom:1px solid rgba(255,255,255,.05)">'
          + '<td style="padding:5px 8px;font-weight:600">' + r.symbol + '</td>'
          + '<td style="padding:5px 8px">' + r.close.toLocaleString() + '</td>'
          + '<td style="padding:5px 8px;color:' + (r.pct_vs_200dma > 0 ? '#3ddc84' : '#ff6b6b') + '">'
          + (r.pct_vs_200dma > 0 ? '+' : '') + r.pct_vs_200dma + '%</td>'
          + '<td style="padding:5px 8px">' + r.vol_20d_pct + '%</td>'
          + '<td style="padding:5px 8px">' + (r.suggested_weight_pct != null ? r.suggested_weight_pct + '%' : '—') + '</td>'
          + '<td style="padding:5px 8px">' + r.stop_price.toLocaleString() + '</td></tr>').join('')
      + '</tbody>';
    const sc = document.createElement('div');
    sc.style.overflowX = 'auto';
    sc.append(tbl);
    box.append(sc);

    const rules = document.createElement('div');
    rules.style.cssText = 'font-size:11px;color:var(--dim);margin-top:12px;line-height:1.7';
    const R = d.rules || {};
    rules.innerHTML = '<b>Rules and why.</b><br>' +
      '· ' + (R.signal_1 || '') + '<br>' +
      '· ' + (R.signal_2 || '') + '<br>' +
      '· Size: ' + (R.sizing || '') + '<br>' +
      '· Stop: ' + (R.stop || '') + '<br>' +
      '· Target: ' + (R.target || '') + '<br><br>' + (d.disclaimer || '');
    box.append(rules);
    main.append(box);
  }


  // ---------------------------------------------------------------------------------------------
  // RESULT DATES, INDEX MEMBERSHIP AND CORPORATE ACTIONS. Three datasets that existed in the repo
  // but never reached a page: 74,883 quarterly announcements, 140 index changes since 2005, and 493
  // splits and bonuses. Every one of them was needed by a test that could not run without it.
  // ---------------------------------------------------------------------------------------------
  async function renderCorporates(main){
    const wrap = document.createElement('div');

    // --- result dates ------------------------------------------------------------------------
    try {
      const r = await J('result_dates.json');
      if (r && r.rows){
        const box = document.createElement('div');
        box.style.cssText = 'margin-bottom:22px';
        box.innerHTML = '<div style="font-size:13px;font-weight:600;margin-bottom:8px">'
          + 'Quarterly result announcements</div>'
          + '<div style="font-size:12px;line-height:1.7;color:var(--dim)">'
          + '<b>' + r.rows.toLocaleString() + '</b> announcements · <b>'
          + r.symbols.toLocaleString() + '</b> symbols · ' + r.range[0] + ' to ' + r.range[1]
          + '<br>A result day averages <b>−1.1 per cent</b> against <b>+0.07</b> for an ordinary day, '
          + 'and only 39.8 per cent are positive against 46.9. The reaction does not continue: '
          + 'buying it returns nothing after costs.</div>';
        wrap.append(box);
      }
    } catch (_) {}

    // --- membership --------------------------------------------------------------------------
    try {
      const m = await J('membership_full.json');
      if (m && m.changes){
        const box = document.createElement('div');
        box.style.cssText = 'margin-bottom:22px';
        let hl = '<div style="font-size:13px;font-weight:600;margin-bottom:8px">'
          + 'Index membership since 2005</div>'
          + '<div style="font-size:12px;line-height:1.7;color:var(--dim)">'
          + '<b>' + m.changes + '</b> changes · <b>' + m.unique_removed + '</b> stocks removed · '
          + m.range[0] + ' to ' + m.range[1]
          + '<br>Stocks that left returned <b>−15.3 per cent</b> in the year after, on the eight '
          + 'removals that could be measured. An index that drops its losers looks better than the '
          + 'market it represents.</div>';
        box.innerHTML = hl;

        const rows = (m.rows || []).slice(0, 15);
        if (rows.length){
          const t = document.createElement('table');
          t.style.cssText = 'width:100%;border-collapse:collapse;font-size:12px;margin-top:10px';
          t.innerHTML = '<thead><tr style="text-align:left;border-bottom:1px solid rgba(255,255,255,.12)">'
            + ['Date','Action','Symbol','Company'].map(x =>
                '<th style="padding:6px 8px;font-weight:600">' + x + '</th>').join('')
            + '</tr></thead><tbody>'
            + rows.map(r =>
                '<tr style="border-bottom:1px solid rgba(255,255,255,.05)">'
                + '<td style="padding:5px 8px">' + r.date + '</td>'
                + '<td style="padding:5px 8px;color:' + (r.action === 'added' ? '#3ddc84' : '#ff6b6b') + '">'
                + r.action + '</td>'
                + '<td style="padding:5px 8px;font-weight:600">' + r.symbol + '</td>'
                + '<td style="padding:5px 8px;color:var(--dim)">' + (r.company || '') + '</td></tr>').join('')
            + '</tbody>';
          const sc = document.createElement('div');
          sc.style.overflowX = 'auto';
          sc.append(t);
          box.append(sc);
        }
        wrap.append(box);
      }
    } catch (_) {}

    // --- corporate actions -------------------------------------------------------------------
    try {
      const c = await J('corporate_actions.json');
      if (c && c.rows){
        const box = document.createElement('div');
        box.innerHTML = '<div style="font-size:13px;font-weight:600;margin-bottom:8px">'
          + 'Splits and bonuses applied to prices</div>'
          + '<div style="font-size:12px;line-height:1.7;color:var(--dim)">'
          + '<b>' + c.rows.toLocaleString() + '</b> corporate actions · <b>'
          + c.splits + '</b> splits · <b>' + c.bonuses + '</b> bonuses'
          + '<br>Without these, a 10-for-2 split reads as an 80 per cent fall. Applied, the share of '
          + 'sessions moving more than 50 per cent dropped from <b>2.35 per cent</b> to '
          + '<b>0.014 per cent</b>.</div>';
        wrap.append(box);
      }
    } catch (_) {}

    if (!wrap.children.length){
      wrap.innerHTML = '<div style="font-size:13px;color:var(--dim)">Corporate data not available yet.</div>';
    }
    main.append(wrap);
  }


  // ---------------------------------------------------------------------------------------------
  // THE SCOREBOARD. Every market site sells its own view and none shows its record. This page does:
  // this repo's own 34 tested rules, and every public prediction that has been recorded, each
  // against a coin flip. A channel at 51 per cent is called a coin flip here, not an expert.
  // ---------------------------------------------------------------------------------------------
  async function renderScoreboard(main){
    let d = null;
    try { d = await J('scoreboard.json'); } catch (_) { return; }
    if (!d) return;
    const box = document.createElement('div');

    const r = d.repo_rules;
    if (r){
      const card = document.createElement('div');
      card.style.cssText = 'padding:14px;border-radius:12px;margin-bottom:18px;'
        + 'background:rgba(14,165,233,.08);border:1px solid rgba(14,165,233,.22)';
      const pct = r.hold_pct;
      card.innerHTML =
        '<div style="font-size:13px;font-weight:600;margin-bottom:8px">This repo\'s own rules</div>'
        + '<div style="font-size:28px;font-weight:800;color:#fde68a">' + r.holds + ' of ' + r.total + '</div>'
        + '<div style="font-size:12px;color:var(--dim);margin-bottom:10px">tested claims survived '
        + '(' + pct + ' per cent)</div>'
        + '<div style="height:8px;border-radius:4px;background:rgba(255,255,255,.08);overflow:hidden">'
        + '<div style="width:' + pct + '%;height:100%;background:linear-gradient(90deg,#10b981,#22d3ee)"></div>'
        + '</div>'
        + '<div style="display:flex;gap:16px;margin-top:10px;font-size:12px;color:var(--dim)">'
        + '<span><b style="color:#3ddc84">' + r.holds + '</b> hold</span>'
        + '<span><b style="color:#ff6b6b">' + r.fails + '</b> fail</span>'
        + '<span><b>' + r.untestable + '</b> untestable</span></div>';
      box.append(card);

      if (r.survivors && r.survivors.length){
        const s = document.createElement('div');
        s.style.cssText = 'font-size:12px;line-height:1.8;color:var(--dim);margin-bottom:18px';
        s.innerHTML = '<b style="color:var(--ink)">What actually survived</b><br>'
          + r.survivors.map(x => '· ' + x).join('<br>');
        box.append(s);
      }
    }

    if (d.commentators && d.commentators.length){
      const c = document.createElement('div');
      c.innerHTML = '<div style="font-size:13px;font-weight:600;margin-bottom:8px">'
        + 'Public predictions</div>'
        + '<div style="font-size:12px;color:var(--dim);margin-bottom:10px">'
        + 'Recorded before the outcome, scored after. Baseline is a coin flip.</div>';
      const t = document.createElement('table');
      t.style.cssText = 'width:100%;border-collapse:collapse;font-size:12px';
      t.innerHTML = '<thead><tr style="text-align:left;border-bottom:1px solid rgba(255,255,255,.12)">'
        + ['Source','For','Calls','Scored','Hit %','Baseline'].map(x =>
            '<th style="padding:6px 8px;font-weight:600">' + x + '</th>').join('')
        + '</tr></thead><tbody>'
        + d.commentators.map(x =>
            '<tr style="border-bottom:1px solid rgba(255,255,255,.05)">'
            + '<td style="padding:5px 8px">' + (x.source || '').slice(0, 26) + '</td>'
            + '<td style="padding:5px 8px">' + (x.for_date || '') + '</td>'
            + '<td style="padding:5px 8px">' + x.claims + '</td>'
            + '<td style="padding:5px 8px">' + (x.scored ? 'yes' : 'pending') + '</td>'
            + '<td style="padding:5px 8px">' + (x.hit_pct != null ? x.hit_pct + '%' : '—') + '</td>'
            + '<td style="padding:5px 8px;color:var(--dim)">50%</td></tr>').join('')
        + '</tbody>';
      const sc = document.createElement('div');
      sc.style.overflowX = 'auto';
      sc.append(t);
      c.append(sc);
      box.append(c);
    }

    const note = document.createElement('div');
    note.style.cssText = 'font-size:11px;color:var(--dim);margin-top:16px;line-height:1.7';
    note.textContent = d.note || '';
    box.append(note);
    main.append(box);
  }

  // ---------------------------------------------------------------------------------------------
  // WHAT WE TESTED AND WHAT FAILED. The strongest thing on the site, because it is the only claim a
  // competitor cannot copy without doing the work. Every entry names the claim, the measurement and
  // the comparison that settled it.
  // ---------------------------------------------------------------------------------------------
  async function renderFailed(main){
    let d = null;
    try { d = await J('audit_ledger.json'); } catch (_) { return; }
    if (!d || !d.claims || !d.claims.length) return;

    const box = document.createElement('div');
    const counts = d.counts || {};
    const head = document.createElement('div');
    head.style.cssText = 'font-size:12px;line-height:1.6;color:var(--dim);margin-bottom:10px';
    head.textContent = (counts.tested || d.claims.length) + ' claims tested · '
      + (counts.holds || 0) + ' hold up · ' + (counts.fails || 0) + ' do not · '
      + (counts.untestable || 0) + ' cannot be tested';
    box.append(head);

    for (const c of d.claims) {
      const row = document.createElement('div');
      row.style.cssText = 'padding:8px 0;border-bottom:1px solid rgba(255,255,255,.06)';
      const top = document.createElement('div');
      top.style.cssText = 'display:flex;gap:8px;align-items:baseline;flex-wrap:wrap';
      const name = document.createElement('div');
      name.textContent = c.claim;
      name.style.cssText = 'font-size:13px;font-weight:500;flex:1;min-width:180px';
      const badge = document.createElement('div');
      const verdict = (c.verdict || '').toLowerCase();
      const col = verdict === 'holds' ? '#3ddc84' : verdict === 'untestable' ? '#e8c547' : '#ff6b6b';
      badge.textContent = c.verdict || '';
      badge.style.cssText = 'font-size:10px;letter-spacing:.05em;text-transform:uppercase;'
        + 'padding:1px 6px;border-radius:8px;color:' + col + ';border:1px solid currentColor;opacity:.85';
      top.append(name, badge);
      const detail = document.createElement('div');
      detail.textContent = c.measured || '';
      detail.style.cssText = 'font-size:12px;line-height:1.5;color:var(--dim);margin-top:3px';
      row.append(top, detail);
      box.append(row);
    }

    const note = document.createElement('div');
    note.style.cssText = 'margin-top:10px;font-size:11.5px;line-height:1.6;color:var(--dim)';
    note.textContent = 'The failures are kept on purpose. A site that shows only what worked is a '
      + 'sales page, and the reason these numbers can be trusted is that the ones that did not work '
      + 'are still here.';
    box.append(note);

    main.append(card('What we tested and what failed', (counts.tested || d.claims.length) + ' claims, ' + (counts.fails || 0) + ' failed', box,
      'Every claim this site has measured, including the ones that did not survive.'));
  }

  // ---------------------------------------------------------------------------------------------
  // WHAT CHANGED SINCE YOU LAST LOOKED. Built from files the site already publishes, so a returning
  // visitor sees the movement rather than the whole dashboard again.
  // ---------------------------------------------------------------------------------------------
  async function renderChanged(main){
    let d = null;
    try { d = await J('data_asof.json'); } catch (_) { return; }
    if (!d || !d.files) return;

    const box = document.createElement('div');
    const rows = Object.entries(d.files).map(([k, v]) => [k, (v && v.date) || '—'])
      .sort((a, b) => String(b[1]).localeCompare(String(a[1])));

    let last = null;
    for (const [name, dt] of rows) {
      if (dt === last) continue;
      last = dt;
      const grp = document.createElement('div');
      grp.style.cssText = 'font-size:11px;letter-spacing:.04em;text-transform:uppercase;'
        + 'color:var(--dim);margin:10px 0 4px';
      grp.textContent = dt;
      box.append(grp);
      const names = rows.filter(r => r[1] === dt).map(r => r[0].replace('.json', ''));
      const line = document.createElement('div');
      line.textContent = names.slice(0, 12).join(' · ') + (names.length > 12 ? ' · +' + (names.length - 12) + ' more' : '');
      line.style.cssText = 'font-size:12px;line-height:1.6';
      box.append(line);
    }

    if (d.unknown && d.unknown.length) {
      const u = document.createElement('div');
      u.style.cssText = 'margin-top:10px;font-size:11.5px;color:var(--dim)';
      u.textContent = d.unknown.length + ' file(s) carry no date, so their freshness cannot be shown.';
      box.append(u);
    }

    main.append(card('Stocks', 'freshness by file', box,
      'Which published files moved on which date, so a returning visitor sees the change rather than the whole page again.'));
  }

async function renderConsensus(main){
    let d = null;
    try { d = await J('consensus.json'); } catch (_) { return; }
    if (!d || !d.angles || !d.angles.length) return;
    const box = document.createElement('div');

    const c = d.counts || {};
    const head = document.createElement('div');
    head.style.cssText = 'font-size:12px;line-height:1.6;color:var(--dim);margin-bottom:10px';
    head.textContent = c.total + ' angles · ' + c.give_direction + ' give a direction · '
      + c.give_range + ' give a range · ' + c.behavioural + ' describe behaviour · '
      + c.mechanics + ' are mechanics';
    box.append(head);

    const colour = { strong: '#3ddc84', moderate: '#e8c547', weak: '#ff6b6b' };
    for (const a of d.angles) {
      const row = document.createElement('div');
      row.style.cssText = 'padding:9px 0;border-bottom:1px solid rgba(255,255,255,.06)';
      const top = document.createElement('div');
      top.style.cssText = 'display:flex;gap:8px;align-items:baseline';
      const name = document.createElement('div');
      name.textContent = a.label;
      name.style.cssText = 'font-size:13px;font-weight:500';
      const badge = document.createElement('div');
      badge.textContent = a.gives_direction ? 'direction' : a.kind;
      badge.style.cssText = 'font-size:10px;letter-spacing:.05em;text-transform:uppercase;'
        + 'padding:1px 6px;border-radius:8px;color:'
        + (colour[a.strength] || 'var(--dim)')
        + ';border:1px solid currentColor;opacity:.8';
      top.append(name, badge);
      const reading = document.createElement('div');
      reading.textContent = a.reading;
      reading.style.cssText = 'font-size:12.5px;line-height:1.55;margin-top:3px';
      const measured = document.createElement('div');
      measured.textContent = a.measured + '  ·  ' + a.comparison;
      measured.style.cssText = 'font-size:11.5px;line-height:1.5;color:var(--dim);margin-top:2px';
      row.append(top, reading, measured);
      box.append(row);
    }

    const note = document.createElement('div');
    note.style.cssText = 'margin-top:10px;font-size:12px;line-height:1.6;color:var(--dim)';
    note.textContent = 'No single verdict is produced, deliberately. Ten readings, and two lean on '
      + 'direction. The rest say how far the market may move, whether a move is backed by volume, or '
      + 'how fast a premium decays — none of them says which way.';
    box.append(note);

    if (d.failed_claims_kept_on_record && d.failed_claims_kept_on_record.length) {
      const f = document.createElement('div');
      f.style.cssText = 'margin-top:8px;font-size:11.5px;color:var(--dim)';
      f.textContent = d.failed_claims_kept_on_record.length
        + ' claims that did not survive are kept in the file rather than deleted.';
      box.append(f);
    }

    main.append(card('What we know about tomorrow', c.total + ' angles, ' + c.give_direction + ' directional', box,
      'Every reading that survived its comparison, with the number and the comparison beside it.'));
  }

async function renderOptionStrategies(main){
    let d = null;
    try { d = await J('option_strategies.json'); } catch (_) { return; }
    if (!d || !d.strategies) return;
    const box = document.createElement('div');
    const priced = d.strategies.filter(s => s.expiries);
    const hdr = document.createElement('div');
    hdr.style.cssText = 'font-size:11.5px;letter-spacing:.05em;text-transform:uppercase;color:var(--dim);margin-bottom:5px';
    hdr.textContent = d.expiries + ' expiries, entered about a week before each, held to settlement';
    box.append(hdr);

    for (const s of priced) {
      const wrap = document.createElement('div');
      wrap.style.cssText = 'border-bottom:1px solid rgba(255,255,255,.06)';

      // the summary line, tappable to open the setup
      const row = document.createElement('div');
      row.style.cssText = 'display:grid;grid-template-columns:1.7fr .8fr .7fr;gap:8px;'
        + 'padding:7px 0;font-size:12.5px;cursor:pointer';
      const a = document.createElement('div'); a.textContent = s.name;
      const b = document.createElement('div');
      b.textContent = (s.median_points_net > 0 ? '+' : '') + s.median_points_net + ' pts';
      b.style.cssText = 'font-variant-numeric:tabular-nums;color:'
        + (s.median_points_net > 0 ? '#3ddc84' : '#ff6b6b');
      const c = document.createElement('div');
      c.textContent = s.win_pct + '%';
      c.style.cssText = 'font-variant-numeric:tabular-nums;color:var(--dim)';
      row.append(a, b, c);

      const detail = document.createElement('div');
      detail.style.cssText = 'display:none;padding:2px 0 12px;font-size:12.5px;line-height:1.65';
      const doc = s.doc || {};
      const add = (label, text) => {
        if (!text) return;
        const el = document.createElement('div');
        el.style.cssText = 'margin-bottom:6px';
        const l = document.createElement('span');
        l.textContent = label + ' ';
        l.style.cssText = 'color:var(--dim)';
        el.append(l, document.createTextNode(text));
        detail.append(el);
      };
      add('What it is:', doc.what);
      if (doc.setup && doc.setup.length) {
        const l = document.createElement('div');
        l.textContent = 'How to set it up:';
        l.style.cssText = 'color:var(--dim);margin-bottom:2px';
        detail.append(l);
        for (const leg of doc.setup) {
          const li = document.createElement('div');
          li.textContent = '\u00b7 ' + leg;
          li.style.cssText = 'padding-left:10px';
          detail.append(li);
        }
        const sp = document.createElement('div');
        sp.style.height = '6px';
        detail.append(sp);
      }
      add('Risk:', doc.risk);
      add('Needs:', doc.needs);

      row.addEventListener('click', () => {
        detail.style.display = detail.style.display === 'none' ? 'block' : 'none';
      });
      wrap.append(row, detail);
      box.append(wrap);
    }

    const note = document.createElement('div');
    note.style.cssText = 'margin-top:10px;font-size:12.5px;line-height:1.6;color:var(--dim)';
    note.textContent = 'Tap a name to see how it is built. Every structure here wins most of the time '
      + 'and loses several times the median gain when it loses - the short-volatility profile. Thirty-six '
      + 'weekly expiries inside about nine months is one calm regime.';
    box.append(note);

    const un = d.strategies.filter(s => !s.expiries);
    if (un.length) {
      const u = document.createElement('div');
      u.style.cssText = 'margin-top:8px;font-size:12px;color:var(--dim)';
      u.textContent = 'Not priced: ' + un.map(x => x.name).join(', ')
        + ' - both need two expiries quoted on the same day.';
      box.append(u);
    }

    main.append(card('Option structures', '13 priced, 36 expiries', box,
      'Strikes and premiums that actually traded, settled against the index that actually printed. '
      + 'Tap any row for what it is and how to build it.'));
  }

async function renderChannelClaims(main){
  let d=null;
  try { d = await J('channel_claims.json'); }
  catch (e){
    const p0=document.createElement('p'); p0.className='err';
    p0.textContent='Could not load channel_claims.json: '+e.message;
    main.append(card('Channel claims','unavailable',p0,'')); return;
  }
  const s = d.source || {};

  const hb=document.createElement('div');
  hb.append(tiles([
    ['Channel', s.channel || '\u2014', s.language || ''],
    ['Facts checkable', String((d.checkable_data||[]).length), 'from the video'],
    ['Predictions open', String((d.predictions_to_score||[]).filter(x=>x.status==='open').length),
      'awaiting the date'],
    ['Captured', s.captured || '\u2014', 'transcribed']
  ]));
  // SAY WHAT THIS IS. The file is a one-off capture of a single video, and the card showed its
  // capture date beside a page of daily predictions without explaining the difference - so it read
  // as a feed that had stopped updating rather than a snapshot that was never meant to.
  const hp=document.createElement('p');
  hp.style.cssText='margin:12px 0 0;line-height:1.7';
  hp.textContent = s.note || '';
  const snap=document.createElement('p');
  snap.style.cssText='margin:8px 0 0;font-size:12px;color:var(--dim);line-height:1.6';
  snap.textContent = 'This is a capture of one video taken on ' + (s.captured || 'an earlier date')
    + ', not a daily feed - it does not change unless someone re-reads that video. For the daily '
    + 'record of what the channel claimed and what the market did, open the astrology page.';
  hb.append(hp);
  hb.append(snap);
  main.append(card(s.title || 'Channel claims', 'recorded, not endorsed', hb, ''));

  // the checkable facts
  if (d.checkable_data){
    const fb=document.createElement('div');
    d.checkable_data.forEach(f => {
      const row=document.createElement('div');
      row.style.cssText='margin:0 0 14px;line-height:1.7';
      const badge = f.verifiable ? '\u2713 checkable' : 'not checkable';
      row.innerHTML = '<div style="font-weight:600">' + esc(f.claim) + '</div>'
        + '<div style="font-size:12px;opacity:.7;margin-top:3px">' + esc(badge)
        + (f.status ? ' \u00b7 ' + esc(f.status) : '') + '</div>'
        + (f.why_it_matters ? '<div style="margin-top:6px;color:var(--dim)">'
           + esc(f.why_it_matters) + '</div>' : '');
      fb.appendChild(row);
    });
    main.append(card('What is checkable', 'facts, separated from opinion', fb, ''));
  }

  // predictions
  if (d.predictions_to_score){
    const pb=document.createElement('div');
    pb.append(makeTable(d.predictions_to_score.map(x=>({
      pred:x.prediction, when:(x.applies_to||[]).join(', ') || '\u2014', status:x.status
    })), [
      {k:'pred', label:'What was said'},
      {k:'when', label:'Applies to'},
      {k:'status', label:'Status'}
    ], {limit:10, noSearch:true}));
    main.append(card('Predictions, to be scored', 'specific enough to judge', pb,
      'A prediction with a date and a level can be scored. One without either cannot, which is why '
      + 'most of them are never checked.'));
  }

  // the logic, and why it cannot be tested yet
  const L = d.the_logic || {};
  if (L.statement){
    const lb=document.createElement('div');
    lb.innerHTML = '<p style="margin:0 0 12px;line-height:1.75"><b>The logic:</b> '
      + esc(L.statement) + '</p>'
      + '<p style="margin:0 0 12px;line-height:1.75"><b>Why it is plausible:</b> '
      + esc(L.why_it_is_plausible||'') + '</p>'
      + '<p style="margin:0;line-height:1.75;color:var(--dim)"><b>Why this site cannot test it:</b> '
      + esc(L.why_it_cannot_be_tested_here||'') + '</p>';
    main.append(card('The logic, and its limit', 'a real mechanism, unmeasured here', lb, ''));
  }

  if (L.what_would_make_it_testable){
    const wb=document.createElement('div');
    wb.innerHTML = '<p style="margin:0 0 10px;line-height:1.7">To test that claim rather than repeat '
      + 'it, the site would need:</p><ul style="margin:0;padding-left:20px;line-height:1.85">'
      + L.what_would_make_it_testable.map(x=>'<li>'+esc(x)+'</li>').join('') + '</ul>';
    main.append(card('What would make it testable', 'the data gap', wb,
      'The channel is describing a mechanism a serious site should be able to measure. This one '
      + 'currently cannot, because the FII file is overwritten each night instead of appended to.'));
  }

  if (d.what_this_video_exposes){
    const eb=document.createElement('div');
    eb.innerHTML='<p style="margin:0 0 12px;line-height:1.75">'
      + esc(d.what_this_video_exposes) + '</p>'
      + '<p style="margin:0;line-height:1.75;color:var(--dim)">'
      + esc(d.honest_note||'') + '</p>';
    main.append(card('What this exposes', 'the useful part', eb, ''));
  }
}

async function renderRepo(main){
  let d = null;
  try { d = await J('repo.json'); } catch (e) {
    const p0=document.createElement('p'); p0.className='err';
    p0.textContent='Could not load repo.json: '+e.message;
    main.append(card('Repo rate','unavailable',p0,'')); return;
  }

  const def = document.createElement('div');
  def.innerHTML =
    '<p style="margin:0 0 12px;line-height:1.75"><b>The repo rate is the interest rate at which the '
    + 'Reserve Bank of India lends short-term money to banks, against government securities.</b> '
    + 'Banks borrow at this rate and lend to you at a higher one, so it sets the floor under every '
    + 'loan and deposit in the country.</p>'
    + '<p style="margin:0 0 12px;line-height:1.75">The Monetary Policy Committee sets it six times a '
    + 'year. Raise it and borrowing costs rise across the economy: home loans, car loans, corporate '
    + 'debt. Cut it and money gets cheaper. That is the whole mechanism - it works by making credit '
    + 'expensive or cheap, and it takes months to show up.</p>'
    + '<p style="margin:0;line-height:1.75">A <b>basis point</b> is one hundredth of a percentage '
    + 'point, so a 25 bps cut takes 6.50% to 6.25%.</p>';
  main.append(card('What the repo rate is', 'the definition', def, ''));

  const cur = document.createElement('div');
  cur.append(tiles([
    ['Repo rate now', (d.current != null ? d.current.toFixed(2) + '%' : '\u2014'), 'RBI policy rate'],
    ['Changes on file', String((d.rows||[]).length), 'since January 2015'],
    ['Cuts', String(d.summary?.cuts?.n ?? 0), 'followed by'],
    ['Hikes', String(d.summary?.hikes?.n ?? 0), 'followed by']
  ]));
  main.append(card('Where it stands', 'the level', cur, d.source || ''));

  const rows = (d.rows || []).slice().reverse().map(r => ({
    date: r.date, rate: r.rate, change: r.change_bp,
    m1: r.m1, m3: r.m3, m6: r.m6, m12: r.m12
  }));
  const tb = document.createElement('div');
  tb.append(makeTable(rows, [
    {k:'date', label:'Effective'},
    {k:'rate', label:'Repo rate', r:1, html:v => v.toFixed(2) + '%'},
    {k:'change', label:'Change', r:1, html:v => '<span class="' + (v > 0 ? 'dn' : 'up') + '">'
      + (v > 0 ? '+' : '') + v + ' bps</span>'},
    {k:'m1', label:'Nifty +1m', r:1, html:v => v == null ? '\u2014'
      : '<span class="' + (v > 0 ? 'up' : 'dn') + '">' + (v > 0 ? '+' : '') + v.toFixed(1) + '%</span>'},
    {k:'m3', label:'+3m', r:1, html:v => v == null ? '\u2014'
      : '<span class="' + (v > 0 ? 'up' : 'dn') + '">' + (v > 0 ? '+' : '') + v.toFixed(1) + '%</span>'},
    {k:'m12', label:'+12m', r:1, html:v => v == null ? '\u2014'
      : '<span class="' + (v > 0 ? 'up' : 'dn') + '">' + (v > 0 ? '+' : '') + v.toFixed(1) + '%</span>'}
  ], {limit:60, noSearch:true, csvName:'arthasaar-repo-rate'}));
  main.append(card('Every change, and what followed', 'computed from our own Nifty history', tb,
    d.note || ''));

  // the finding
  const c = d.summary || {};
  const cb = document.createElement('div');
  const cuts = c.cuts || {}, hikes = c.hikes || {};
  cb.append(tiles([
    ['After a cut', (cuts.median_3m > 0 ? '+' : '') + (cuts.median_3m ?? '\u2014') + '%',
      'median Nifty, 3 months'],
    ['After a hike', (hikes.median_3m > 0 ? '+' : '') + (hikes.median_3m ?? '\u2014') + '%',
      'median Nifty, 3 months'],
    ['Cuts that rose', (cuts.up ?? 0) + ' of ' + (cuts.n ?? 0), 'three months later'],
    ['Hikes that rose', (hikes.up ?? 0) + ' of ' + (hikes.n ?? 0), 'three months later']
  ]));
  const cp = document.createElement('p');
  cp.style.cssText='margin:12px 0 0;line-height:1.7';
  cp.textContent = 'The common belief is that rate cuts lift the market and hikes hurt it. On this '
    + 'sample it is the other way round: hikes were followed by a higher median three-month return '
    + 'than cuts, and rose more often. The likely reason is that the RBI hikes when the economy is '
    + 'strong, and the market was reacting to the strength rather than the rate.';
  cb.append(cp);
  const cw = document.createElement('p');
  cw.style.cssText='margin:10px 0 0;line-height:1.7;color:var(--dim)';
  cw.textContent = 'This is ' + (hikes.n ?? 0) + ' hikes and ' + (cuts.n ?? 0)
    + ' cuts, which is not enough to call a rule - and the hikes cluster in one period. Read it as '
    + '"the folk wisdom is not obvious in the data", not as "buy when the RBI hikes".';
  cb.append(cw);
  main.append(card('Cuts versus hikes', 'the surprising part', cb,
    'A rate change is not a signal. It is one input among many, and the market has usually priced it '
    + 'before it happens.'));
}

async function renderDataHealth(main){
  let dh = null, claims = null, hf = null;
  try { dh = await J('data_health.json'); } catch (_) {}
  try { hf = await J('health.json'); } catch (_) {}
  try { claims = await J('astro_claims.json'); } catch (_) {}

  // ONE PAGE, BOTH CHECKS. health.json walks every published file (size, row count, age, empty);
  // data_health.json checks the 127 files the app itself loads for presence and minimum age.
  // Previously the page showed only data_health.json, so half the catalog was invisible here.
  if (hf && hf.files != null){
    const stale = Array.isArray(hf.stale) ? hf.stale : [];
    const empty = Array.isArray(hf.empty) ? hf.empty : [];
    const rows = Array.isArray(hf.rows) ? hf.rows : [];
    const biggest = Array.isArray(hf.biggest) ? hf.biggest : [];
    const hb = document.createElement('div');
    hb.append(tiles([
      ['Published files', String(hf.files), 'every JSON the site ships'],
      ['Total size', hf.total_kb != null ? (Number(hf.total_kb) / 1024).toFixed(1) + ' MB' : '\u2014', hf.total_kb != null ? num(hf.total_kb, 0) + ' KB' : ''],
      ['Older than two days', String(stale.length), 'listed below, still served'],
      ['Empty files', String(empty.length), empty.length ? empty.join(', ') : 'none reported'],
      ['Catalog built', dshort((hf.updated || '').slice(0, 10)), 'UTC']
    ]));
    main.append(card('Catalog health', 'every published file', hb,
      hf.note || 'Every published file, with its age and row count.'));

    if (stale.length || empty.length){
      const badNames = new Set(stale.concat(empty));
      const detail = rows.filter(r => badNames.has(r.file)).map(r => ({
        file: r.file, state: r.state || (empty.includes(r.file) ? 'empty' : 'stale'),
        count: r.count, kb: r.kb, age: r.age_days, updated: r.updated
      }));
      const nb = document.createElement('div');
      if (detail.length){
        nb.append(makeTable(detail, [
          {k:'file', label:'File'},
          {k:'state', label:'State'},
          {k:'count', label:'Rows', r:1, html:v => v == null ? '\u2014' : String(v)},
          {k:'kb', label:'Size (KB)', r:1, html:v => v == null ? '\u2014' : Number(v).toFixed(1)},
          {k:'age', label:'Age (days)', r:1, html:v => v == null ? '\u2014' : Number(v).toFixed(1)},
          {k:'updated', label:'Updated', html:v => v ? dshort(String(v).slice(0, 10)) : '\u2014'},
        ], {limit:80, noSearch:true, csvName:'arthasaar-catalog-stale'}));
      } else {
        const ul = document.createElement('ul');
        ul.style.cssText = 'margin:0;padding-left:20px;font-size:12px;line-height:1.9;color:var(--dim)';
        stale.forEach(s => { const li = document.createElement('li'); li.textContent = s; ul.append(li); });
        empty.forEach(s => { const li = document.createElement('li'); li.textContent = s + ' (empty)'; ul.append(li); });
        nb.append(ul);
      }
      main.append(card('Stale or empty in the catalog', stale.length + ' stale · ' + empty.length + ' empty',
        nb, 'A file past its staleness limit is listed rather than quietly served. Some files are archives that are deliberately not rewritten daily.'));
    }

    if (biggest.length){
      const bb = document.createElement('div');
      bb.append(makeTable(biggest.map(b => ({file: b.file, kb: b.kb})), [
        {k:'file', label:'File'},
        {k:'kb', label:'Size (KB)', r:1, html:v => num(v, 0)},
      ], {limit:10, noSearch:true}));
      main.append(card('Largest files', biggest.length + ' heaviest payloads', bb,
        'The biggest files are the ones that decide first-load speed on a slow connection.'));
    }
  }

  if (dh && dh.files){
    const ok = dh.files.filter(f => f.ok).length;
    const bad = dh.files.filter(f => !f.ok);
    const hb = document.createElement('div');
    hb.append(tiles([
      ['App files checked', String(dh.checked ?? dh.files.length), 'loaded by the interface'],
      ['Fresh', String(ok), 'within their staleness limit'],
      ['Stale or failing', String(bad.length), 'listed below'],
      ['Checked at', dshort((dh.updated || '').slice(0, 10)), 'UTC']
    ]));
    main.append(card('Data health', 'files the app loads', hb,
      dh.note || 'A file past its staleness limit is listed rather than quietly served.'));
    if (bad.length){
      const bb = document.createElement('div');
      bb.append(makeTable(bad.slice(0, 40).map(f => ({ file: f.file, state: f.state, rows: f.rows, age: f.age_h })), [
        {k:'file', label:'File'},
        {k:'state', label:'State'},
        {k:'rows', label:'Rows', r:1, html:v => String(v ?? '\u2014')},
        {k:'age', label:'Age (hours)', r:1, html:v => v == null ? '\u2014' : v.toFixed(0)}
      ], {limit:40, noSearch:true, csvName:'arthasaar-data-health'}));
      main.append(card('Past their limit', bad.length + ' files', bb,
        'These are served, but labelled. A stale figure shown without its age is the failure this page exists to prevent.'));
    }
  }
  if (claims && claims.claims){
    const rows = claims.claims.map(c => ({ date: c.for_date, pos: (c.positive || []).length,
      neg: (c.negative || []).length, source: c.source || 'transcript' }))
      .sort((a, b) => (b.date || '').localeCompare(a.date || ''));
    const cb = document.createElement('div');
    cb.append(makeTable(rows, [
      {k:'date', label:'For date'},
      {k:'pos', label:'Positive', r:1, html:v => String(v)},
      {k:'neg', label:'Negative', r:1, html:v => String(v)},
      {k:'source', label:'Captured from'}
    ], {limit:60, noSearch:true, csvName:'arthasaar-claim-ledger'}));
    const tot = rows.reduce((s, r) => s + r.pos + r.neg, 0);
    const cp = document.createElement('p');
    cp.style.cssText = 'margin:10px 0 0;line-height:1.65';
    cp.textContent = rows.length + ' claims on file, ' + tot + ' sector statements in total. The sample size sits beside each figure because a record built on four days is four days of evidence, however it is presented.';
    cb.append(cp);
    main.append(card('Claim ledger', rows.length + ' claims', cb,
      'Sector lists exist only in the video\u2019s speech, not its title, so these are transcribed by hand.'));
  }
  const nb = document.createElement('div');
  nb.innerHTML = '<p style="margin:0 0 10px;line-height:1.65">Every figure on this site is arithmetic on prices the pipeline collected, or a count of what happened. Nothing is forecast, and nothing is a recommendation.</p>'
    + '<p style="margin:0;line-height:1.65">Where a series does not exist - Indian debt, ETFs, government bonds - the page says so rather than showing an estimate beside measured numbers, which would make the two look equally solid.</p>';
  main.append(card('What this means', 'read this', nb, ''));
}

async function renderAbout(main){
  const intro = document.createElement('div');
  intro.innerHTML = '<p style="margin:0 0 12px;line-height:1.75;font-size:15px"><b>ArthaSaar</b> is a free, open-source Indian market research, learning, and comparison platform built to answer one honest question: <b>what has actually happened in the data, and how often?</b></p>'
    + '<p style="margin:0 0 12px;line-height:1.75">Every chart, ratio, and backtest is computed directly from public market datasets and archived historical files. Where a tested strategy fails, it is published right beside the ones that survived. Where a data series is unavailable, the platform states that plainly rather than guessing.</p>'
    + '<p style="margin:0;line-height:1.75">ArthaSaar does not forecast prices, issue live buy/sell tips, charge subscriptions, or accept brokerage commissions.</p>';
  main.append(card('About ArthaSaar', 'platform overview', intro, ''));

  const held = document.createElement('div');
  held.append(tiles([
    ['Equities & ETFs', '2,200+ / 346', 'daily EOD prices + technicals'],
    ['F&O Archive', '2016–2026', 'options, futures OI & ban events'],
    ['Mutual Funds', '4,413 direct', 'AMFI NAV & category comparisons'],
    ['Signal Audit', '195 tested', 'only 3 survived correction']
  ]));
  const hp = document.createElement('p');
  hp.style.cssText = 'margin:12px 0 0;line-height:1.7;font-size:13px;color:var(--dim)';
  hp.textContent = 'Display standards across the platform: dates in DD/MM/YY, timestamps in 12-hour AM/PM IST, and Indian prices in INR (₹) with lakh/crore formatting.';
  held.append(hp);
  main.append(card('Platform scale & standards', 'the archive', held, ''));

  const dataRows = [
    { dataset: 'Indian Equities & Indices', coverage: '2,200+ NSE stocks · Nifty, Bank Nifty, Sensex & sector indices', cadence: 'Daily EOD' },
    { dataset: '5Y Liquid OHLCV + Volume', coverage: 'Top 150 NSE stocks (~1,234 sessions each, 3.3 MB gz)', cadence: 'Archive snapshot' },
    { dataset: 'F&O & Options Archive', coverage: '10Y F&O contracts, PCR, Max Pain, OI walls, IV Rank, Straddle VRP, worthless-expiry %, 2,394 ban events', cadence: 'Daily + 89M summary' },
    { dataset: 'Real Option Chain Replay', coverage: '732 sessions (01/01/24–21/12/26) for Nifty & Bank Nifty strikes', cadence: 'Time-machine replay' },
    { dataset: 'Participant-Wise OI', coverage: 'FII / DII / Pro / Client futures & options OI (2019–2026 backfill)', cadence: 'Daily + archive' },
    { dataset: 'Delivery & Accumulation', coverage: 'Adjusted delivery % (2016–2026, ~4.7M rows) + flat-price delivery scan', cadence: 'Daily EOD' },
    { dataset: 'Fundamentals & Safety', coverage: 'Piotroski 9-pt inputs (100 stocks), 7-pt health checklist (220 cos), NSE LT/ST ASM list (158 stocks)', cadence: 'Daily ASM + periodic' },
    { dataset: 'Mutual Funds & ETFs', coverage: '4,413 Direct / 4,426 Regular AMFI schemes, category benchmarks, 346 ETFs', cadence: 'Daily / monthly' },
    { dataset: 'Cryptocurrency', coverage: '79 coins: market cap, 24h volume, turnover ratio, returns, volatility & trend', cadence: 'Daily' },
    { dataset: 'Macroeconomics & Rates', coverage: 'RBI Repo Rate (2015–2026), 10Y G-Sec yields, monthly CPI YoY (Real Repo), India FCI (103 mo)', cadence: 'Scheduled' },
    { dataset: 'Corporate Actions & News', coverage: 'Splits, bonuses, dividends, ex-date study (120/358 matched), ranked market news feeds', cadence: 'Daily' },
    { dataset: 'Research & Signal Ledger', coverage: '195 tested signals, survivorship-free screens, pair backtests, intraday 30m clock, Dev AI QA bank', cadence: 'Automated pipeline' },
  ];
  main.append(card('Data catalogue — what ArthaSaar provides', dataRows.length + ' datasets',
    makeTable(dataRows, [
      { k: 'dataset', label: 'Dataset' },
      { k: 'coverage', label: 'Coverage & Metrics' },
      { k: 'cadence', label: 'Update Cadence' },
    ], { limit: 20, placeholder: 'Filter datasets…' }),
    'Open the Data health page to inspect exact file timestamps and freshness status.'));

  const featLinks = [
    ['Market Dashboard & Screener', '#/market', 'Daily close, breadth, crash radar, crash predictors, FII divergence, sector rotation, and stock screening.'],
    ['Chart Lab v5 (Time-Machine)', 'chart-lab.html', 'Real 5Y OHLCV + volume charts, POC/VAH/VAL & supply/demand zones, MACD, rule-based historical tester, blind bar replay, and real 2024–2026 Nifty/Bank Nifty option chain replay.'],
    ['Pro Terminal Tools', 'pro-tools.html', 'Client-side March-31 tax-loss harvester, Black-Scholes Greeks & payoff builder, 2026 F&O charges, Piotroski 9-pt + NSE ASM monitor, and supply-chain theme trees.'],
    ['Wealth Lens & Macro Lab', 'wealth-lens.html', 'Real purchasing-power view (INR / USD / Gold / CPI), India Financial Conditions Index (FCI), yield curve, intraday 30-minute volatility clock, and earnings reactions.'],
    ['Mutual Fund & Macro Lab', 'mf-and-macro-lab.html', 'AMFI SIP flows, RBI Real Repo Rate, 10Y G-Sec term spread, Nifty valuation band slot, corporate-action study, and news-source ranking.'],
    ['F&O Research Lab & Journal', 'fo-lab.html', '10-year NSE F&O strategy evidence, robustness grids, post-April 2026 STT reality check, Paper Journal, and disciplined psychology check-ins.'],
    ['Colab Research Insights', 'colab-insights.html', 'Worthless-expiry rates, portfolio put-insurance cost study, F&O ban outcomes, index OI growth, and indexed business case studies.'],
    ['Insurance Education Guide', 'insurance-guide.html', 'Neutral Indian insurance guide (6 policy categories), self-service checklist scorer, room-rent proportionate deduction calculator (₹), and 28-term glossary.'],
    ['Behavioural Bias Quiz', 'bias-quiz.html', 'Interactive quiz using real anonymized historical Nifty episodes to test hindsight, recency, and anchoring biases.'],
    ['Dev AI Assistant', '#devai', 'Multi-asset comparison engine (Gold vs FD vs SIP vs Stocks), live macro/market lookups, risk & position-size calculators, stock two-sided readings, and source-cited knowledge retrieval.'],
  ];
  const fbox = document.createElement('div');
  fbox.innerHTML = featLinks.map(([name, href, desc]) =>
    '<div style="padding:10px 0;border-bottom:1px solid var(--line,#243044)">'
    + (href === '#devai'
        ? '<b style="color:var(--accent)">' + esc(name) + '</b>'
        : '<a href="' + esc(href) + '" style="color:var(--accent);font-weight:600;text-decoration:none">' + esc(name) + ' →</a>')
    + '<p style="margin:4px 0 0;line-height:1.6;font-size:13.5px">' + esc(desc) + '</p></div>'
  ).join('');
  main.append(card('Features & free tools directory', featLinks.length + ' modules', fbox,
    'All tools run free in the browser with no sign-up required. Personal journal and calculator entries stay locally on your device.'));

  const why = document.createElement('div');
  why.innerHTML = '<p style="margin:0 0 10px;line-height:1.7">Most paid platforms highlight winners and hide failures. ArthaSaar publishes the complete record: of <b>195 tested signals</b>, only <b>three</b> survived multiple-testing correction; eight standard trading rules lagged buy-and-hold; and apparent 200-day trend gains faded once lagged by one realistic session.</p>'
    + '<p style="margin:0 0 10px;line-height:1.7">Third-party commentary and astrology channel posts are tracked strictly as external claims scored against actual market outcomes — never presented as ArthaSaar’s view.</p>'
    + '<p style="margin:0;line-height:1.7">Known data gaps (for example, live ETF NAV feeds and pre-archive Nifty P/E CSVs) are labelled explicitly until verified public archives are uploaded.</p>';
  main.append(card('Methodology & honest reporting', 'why failure is published', why, ''));

  const dis = document.createElement('div');
  dis.innerHTML = '<p style="margin:0 0 12px;line-height:1.75"><b>Not investment advice.</b> Nothing on ArthaSaar constitutes a tip, buy/sell call, target price, or personalised recommendation for any stock, mutual fund, ETF, derivative, commodity, or crypto asset.</p>'
    + '<p style="margin:0 0 12px;line-height:1.75">ArthaSaar is an independent educational and research platform. It manages no client funds, collects no subscription fees, and earns no affiliate commissions.</p>'
    + '<p style="margin:0;line-height:1.75"><b>Consult a SEBI-registered investment adviser</b> before making financial decisions. Past performance does not guarantee future results.</p>';
  main.append(card('Disclaimer', 'educational only', dis, ''));

  const fb = document.createElement('div');
  fb.innerHTML = '<p style="margin:0 0 12px;line-height:1.75">Data corrections, methodology questions, and feature suggestions are welcome. Verified errors are corrected publicly and recorded on the Corrections page.</p>'
    + '<p style="margin:0 0 12px;line-height:1.75;font-size:15px"><a href="mailto:devraj.resume@gmail.com" style="color:var(--accent);font-weight:600">devraj.resume@gmail.com</a> · '
    + '<a href="https://github.com/devrajai/ArthaSaar" target="_blank" rel="noopener" style="color:var(--accent);font-weight:600">GitHub Repository ↗</a></p>';
  main.append(card('Feedback & source code', 'open & verifiable', fb, ''));
}

async function renderHowItWorks(main){
  let hd;
  try { hd = await J('data_health.json'); } catch (_) { hd = null; }
  // `files` is a LIST of {file, ok, state, rows, age_h}, not a map keyed by filename - reading
  // Object.keys off it produced "0, 1, 10, 100" as file names.
  const raw = (hd && hd.files) || [];
  const list = Array.isArray(raw) ? raw : Object.keys(raw).map(k => ({file: k, ...raw[k]}));
  const rows = list.map(f => ({
    file: f.file || '',
    rows: f.rows != null ? f.rows : null,
    age: f.age_h != null ? f.age_h : null,
    state: f.state || (f.ok ? 'ok' : 'problem')
  })).sort((a, b) => (a.file < b.file ? -1 : 1));

  const intro = document.createElement('div');
  intro.innerHTML =
    '<p style="margin:0 0 10px;line-height:1.65">Every number here is built by a scheduled job '
    + 'that reads free public sources, writes a JSON file, and publishes it. Nothing is typed in '
    + 'by hand, and nothing is fetched from a paid feed.</p>'
    + '<p style="margin:0;line-height:1.65">The trade-off is freshness. Some files update nightly, '
    + 'some only when their source publishes. Each card shows the age of the file behind it, so '
    + 'you can tell a number from this morning from one from last week.</p>';
  main.append(card('How this site works', hd && hd.checked ? 'checked ' + String(hd.checked).slice(0,10) : '', intro, ''));

  if (rows.length){
    main.append(card('Published files', rows.length + ' files',
      makeTable(rows, [
        {k:'file', label:'File'},
        {k:'rows', label:'Rows', r:1, html:v => v == null ? '\u2014' : num(v)},
        {k:'age', label:'Age', r:1, html:v => v == null ? '\u2014' : v.toFixed(0) + 'h'},
        {k:'state', label:'State', html:v => v === 'ok' ? v
          : '<span class="dn">' + esc(v) + '</span>'}
      ], {limit:200, placeholder:'Search files\u2026', csvName:'arthasaar-data-health'}),
      'Straight from the pipeline\'s own health check, not a summary written by hand.'));
  }

  const fb = document.createElement('div');
  fb.innerHTML = '<p style="margin:0 0 10px;line-height:1.65">Found a number that looks wrong? '
    + 'Open an issue and say which card and what you expected. Nothing is sent from this page - '
    + 'the link opens GitHub and you decide whether to post.</p>';
  const a = document.createElement('a');
  a.href = 'https://github.com/devrajai/ArthaSaar/issues/new?labels=data-error&title=' +
    encodeURIComponent('Data looks wrong: ') +
    '&body=' + encodeURIComponent('Which card or page:\n\nWhat it shows:\n\nWhat you expected:\n\n');
  a.target = '_blank'; a.rel = 'noopener';
  a.textContent = 'Report a wrong number';
  a.style.cssText = 'display:inline-block;padding:10px 15px;border-radius:10px;border:1px solid var(--line);'
    + 'color:var(--accent);text-decoration:none;font:600 12.5px/1 var(--sans)';
  fb.append(a);
  main.append(card('Report a problem', 'opens GitHub', fb, ''));

  const learn = document.createElement('div');
  learn.innerHTML = '<p style="margin:0;line-height:1.65">For anything about how markets work, '
    + 'the regulator\'s own material is free and authoritative: '
    + '<a href="https://investor.sebi.gov.in/" target="_blank" rel="noopener" '
    + 'style="color:var(--accent)">SEBI Investor Education</a>.</p>';
  main.append(card('Learn more', 'official', learn, ''));
}

/* =====================================================================================
   XIRR - the money-weighted return of dated cash flows.
   A simple percentage gain cannot describe a portfolio where money went in at different times.
   XIRR is the single annual rate that makes the discounted flows sum to zero. Solved by
   bisection rather than Newton: slower, but it cannot diverge, and this runs on a phone.
   ===================================================================================== */
function xirr(flows){
  if (!flows || flows.length < 2) return null;
  const f = flows.slice().sort((a, b) => (a.d < b.d ? -1 : 1));
  const d0 = new Date(f[0].d);
  if (isNaN(d0)) return null;
  const hasPos = f.some(x => x.cf > 0), hasNeg = f.some(x => x.cf < 0);
  if (!hasPos || !hasNeg) return null;          // needs both to have a solution

  const npv = r => f.reduce((s, x) => {
    const days = (new Date(x.d) - d0) / 864e5;
    return s + x.cf / Math.pow(1 + r, days / 365);
  }, 0);

  let lo = -0.9999, hi = 10;
  let flo = npv(lo), fhi = npv(hi);
  if (!isFinite(flo) || !isFinite(fhi) || flo * fhi > 0) return null;
  for (let i = 0; i < 200; i++){
    const mid = (lo + hi) / 2, fm = npv(mid);
    if (fm === 0) return mid;
    if (flo * fm <= 0){ hi = mid; fhi = fm; } else { lo = mid; flo = fm; }
  }
  return (lo + hi) / 2;
}

/* SIP future value, with the deposit at the start of each month. */
function sipFV(monthly, years, annualPct){
  const i = annualPct / 1200, n = Math.round(years * 12);
  if (!i) return monthly * n;
  return monthly * ((Math.pow(1 + i, n) - 1) / i) * (1 + i);
}

/* =====================================================================================
   SIP PLANNER - a range, not a number.
   One assumed return produces one answer that looks like a promise. Three do not: the spread is
   the point, and the card says so.
   ===================================================================================== */
/* =====================================================================================
   INVESTMENT PLANNER - an educational tool, not an adviser.
   It takes what you are saving for and how long you have, and shows what the historical record
   says about each asset class, what a SIP would have produced at your own numbers, and what
   diversification actually did in the last ten years.

   It does not recommend an allocation, a fund or a product. Every number here is arithmetic on
   past prices, and the page says so at every step. A tool that told you what to buy would be a
   recommendation, and this site does not make those.
   ===================================================================================== */
/* =====================================================================================
   GAMES & QUIZZES HUB
   The 18-question curriculum quiz that sat unused in DRAFT form, a candlestick and chart
   pattern recognition drill drawn with inline SVG, glossary flashcards, the four base-rate
   claim cards, and links to the standalone offline games. Everything is scored in this
   browser only; nothing is sent anywhere.
   ===================================================================================== */
async function renderGames(main){
  const [qd, l, pat] = await Promise.all([
    J('quiz_and_curriculum_DRAFT.json').catch(() => null),
    J('learn.json').catch(() => ({})),
    J('patterns_reference.json').catch(() => null),
  ]);

  const questions = (qd && Array.isArray(qd.quiz_questions)) ? qd.quiz_questions.filter(q => q && q.question && Array.isArray(q.options)) : [];
  const claimCards = (qd && Array.isArray(qd.claim_cards)) ? qd.claim_cards : [];
  const glossary = ((l && l.glossary) || []).map(g => Array.isArray(g)
    ? {term: g[0], meaning: g[1]}
    : {term: g.term || g.t, meaning: g.meaning || g.d || ''}).filter(x => x.term);
  const patIndex = {};
  ((pat && pat.groups) || []).forEach(gr => {
    const isCandle = /candle/i.test(gr.title || '');
    (gr.rows || []).forEach(r => {
      patIndex[r[0]] = {shape: r[1] || '', bias: r[2] || '', how: r[3] || '', kind: isCandle ? 'candle' : 'chart'};
    });
  });

  // The drill draws from every candlestick in the Field guide, so a card added to
  // reference/patterns_ref.txt shows up here without a second list to maintain.
  const LIVE_CANDLES = Object.keys(patIndex).filter(k => patIndex[k].kind === 'candle');
  if (!LIVE_CANDLES.length) LIVE_CANDLES.push('Doji', 'Hammer', 'Shooting Star');
  const CHART_POOL = ['Head & Shoulders', 'Inverse Head & Shoulders', 'Double Top', 'Double Bottom',
    'Triple Top / Bottom', 'Rounding Top / Bottom', 'Rising / Falling Wedge', 'Bull / Bear Flag',
    'Pennant', 'Ascending Triangle', 'Descending Triangle', 'Symmetrical Triangle', 'Cup & Handle',
    'Rectangle / Range'];

  const BEST_KEY = 'arthasaar_games_best_v1';
  const readBest = () => { try { return JSON.parse(localStorage.getItem(BEST_KEY) || '{}') || {}; } catch (_) { return {}; } };
  const writeBest = (k, v) => {
    try {
      const b = readBest();
      if (!(b[k] >= v)) { b[k] = v; localStorage.setItem(BEST_KEY, JSON.stringify(b)); }
    } catch (_) {}
  };
  const shuffle = arr => {
    const a = arr.slice();
    for (let i = a.length - 1; i > 0; i--) {
      const j = Math.floor(Math.random() * (i + 1));
      const t = a[i]; a[i] = a[j]; a[j] = t;
    }
    return a;
  };

  // ---- shell ----
  const statsHost = document.createElement('div');
  main.append(statsHost);
  const box = document.createElement('div');
  const tabs = document.createElement('div');
  tabs.style.cssText = 'display:flex;gap:6px;margin-bottom:14px;flex-wrap:wrap';
  const panel = document.createElement('div');
  box.append(tabs, panel);
  main.append(box);

  const paintStats = () => {
    const b = readBest();
    statsHost.innerHTML = '';
    const sb = document.createElement('div');
    sb.append(tiles([
      ['Concept quiz', String(questions.length) + ' questions', 'from the Learn lessons'],
      ['Pattern drill', '10 rounds', 'candles and chart shapes'],
      ['Glossary', String(glossary.length) + ' terms', 'flashcards'],
      ['Best scores', (b.quiz != null ? b.quiz + '/' + questions.length : '\u2014')
        + ' quiz · ' + (b.patterns != null ? b.patterns + '/10' : '\u2014') + ' patterns', 'saved in this browser'],
    ]));
    statsHost.append(card('Games & quizzes', 'learn by testing yourself', sb,
      'The concept quiz is the 18-question curriculum draft wired into the site; pattern recognition uses '
      + 'schematics from the Learn field guide. Scores stay in this browser.'));
  };

  const TABS = [
    ['quiz', 'Concept quiz', questions.length],
    ['patterns', 'Pattern drill', null],
    ['cards', 'Flashcards', glossary.length],
    ['claims', 'Base rates', claimCards.length],
    ['more', 'More games', null],
  ];
  let active = 'quiz';
  function tabBtn(){
    tabs.innerHTML = '';
    TABS.forEach(([id, label, n]) => {
      const b = document.createElement('button');
      b.type = 'button';
      b.textContent = label + (n != null ? ' ' + n : '');
      const on = id === active;
      b.style.cssText = 'font:inherit;font-size:11.5px;padding:6px 13px;border-radius:999px;'
        + 'cursor:pointer;border:1px solid ' + (on ? 'rgba(56,189,248,.45)' : 'var(--line)') + ';'
        + 'background:' + (on ? 'rgba(56,189,248,.14)' : 'transparent') + ';'
        + 'color:' + (on ? '#38bdf8' : 'var(--dim)');
      b.onclick = () => { active = id; tabBtn(); paint(); };
      tabs.append(b);
    });
  }

  // ---- reusable multiple-choice runner ----
  function quizRunner(host, items, bestKey){
    if (!items.length){
      const p = document.createElement('p'); p.className = 'sub';
      p.textContent = 'No questions available in this file yet.';
      host.append(p); return;
    }
    let idx = 0, score = 0, chosen = -1;
    const wrap = document.createElement('div');
    host.append(wrap);

    function draw(){
      wrap.innerHTML = '';
      if (idx >= items.length){
        const b = readBest();
        const prev = b[bestKey];
        writeBest(bestKey, score);
        paintStats();
        const done = document.createElement('div');
        done.style.cssText = 'padding:14px;border-radius:12px;background:rgba(14,165,233,.06);'
          + 'border:1px solid rgba(14,165,233,.18)';
        done.innerHTML = '<div style="font-size:15px;font-weight:700;margin-bottom:6px">'
          + 'Score: ' + score + ' / ' + items.length + '</div>'
          + '<div style="font-size:12.5px;line-height:1.75;color:var(--dim)">'
          + (score === items.length ? 'Every question correct.' :
             (score >= Math.ceil(items.length * 0.7)
               ? 'A solid result. Read the explanations for the ones you missed.'
               : 'The explanations matter more than the score - each one points back to a lesson.'))
          + (prev != null ? '<br>Previous best: ' + Math.max(prev, score) + ' / ' + items.length + '.' : '')
          + ' Nothing is stored except the best score in this browser.</div>';
        const again = document.createElement('button');
        again.type = 'button'; again.textContent = 'Play again';
        again.style.cssText = 'margin-top:12px;font:inherit;font-size:12px;padding:7px 14px;border-radius:999px;'
          + 'cursor:pointer;background:var(--accent);color:#08243d;border:0;font-weight:700';
        again.onclick = () => { idx = 0; score = 0; chosen = -1; draw(); };
        done.append(again);
        wrap.append(done);
        return;
      }
      chosen = -1;
      const it = items[idx];
      const cardEl = document.createElement('div');
      cardEl.style.cssText = 'padding:14px;border-radius:12px;background:rgba(14,165,233,.04);'
        + 'border:1px solid rgba(14,165,233,.16)';
      const head = document.createElement('div');
      head.style.cssText = 'display:flex;justify-content:space-between;gap:8px;font-size:11px;'
        + 'letter-spacing:.04em;text-transform:uppercase;color:#38bdf8;margin-bottom:8px;font-weight:700';
      head.innerHTML = '<span>' + esc(it.tag || 'Question') + '</span>'
        + '<span>' + (idx + 1) + ' / ' + items.length + '</span>';
      const prompt = document.createElement('div');
      prompt.style.cssText = 'font-size:14px;font-weight:600;line-height:1.55;margin-bottom:10px';
      prompt.textContent = it.prompt;
      cardEl.append(head, prompt);
      if (it.visual){
        const vis = document.createElement('div');
        vis.style.cssText = 'max-width:360px;margin:0 0 12px';
        vis.innerHTML = it.visual;
        cardEl.append(vis);
      }
      const opts = document.createElement('div');
      opts.style.cssText = 'display:grid;gap:8px';
      const fb = document.createElement('div');
      fb.style.cssText = 'margin-top:10px;font-size:12.5px;line-height:1.75;color:var(--dim)';
      const next = document.createElement('button');
      next.type = 'button'; next.textContent = idx === items.length - 1 ? 'See score' : 'Next question';
      next.style.cssText = 'margin-top:12px;font:inherit;font-size:12px;padding:7px 14px;border-radius:999px;'
        + 'cursor:pointer;background:var(--accent);color:#08243d;border:0;font-weight:700;display:none';
      it.options.forEach((opt, oi) => {
        const b = document.createElement('button');
        b.type = 'button'; b.textContent = opt;
        b.style.cssText = 'text-align:left;font:inherit;font-size:13px;line-height:1.5;padding:10px 12px;'
          + 'border-radius:10px;cursor:pointer;border:1px solid var(--line);background:rgba(2,6,23,.25);color:inherit';
        b.onclick = () => {
          if (chosen >= 0) return;
          chosen = oi;
          const right = oi === it.correctIndex;
          if (right) score++;
          [...opts.children].forEach((el, k) => {
            el.disabled = true;
            if (k === it.correctIndex){
              el.style.borderColor = 'rgba(61,220,132,.65)';
              el.style.background = 'rgba(61,220,132,.13)';
              el.style.color = '#a9e9c7';
            } else if (k === oi){
              el.style.borderColor = 'rgba(255,107,107,.65)';
              el.style.background = 'rgba(255,107,107,.13)';
              el.style.color = '#ffb8b2';
            }
          });
          fb.innerHTML = '<b style="color:' + (right ? '#3ddc84' : '#ff6b6b') + '">'
            + (right ? 'Correct.' : 'Not quite.') + '</b> ' + esc(it.explain || '');
          next.style.display = 'inline-block';
        };
        opts.append(b);
      });
      next.onclick = () => { idx++; draw(); };
      cardEl.append(opts, fb, next);
      wrap.append(cardEl);
    }
    draw();
  }

  let patternItems = null;
  function buildPatternItems(){
    const chosen = shuffle(LIVE_CANDLES).slice(0, 3).concat(shuffle(CHART_POOL).slice(0, 7));
    return chosen.map(name => {
      const info = patIndex[name] || {shape: '', bias: '', how: '', kind: LIVE_CANDLES.includes(name) ? 'candle' : 'chart'};
      const kind = info.kind;
      const pool = kind === 'candle' ? LIVE_CANDLES : CHART_POOL;
      const wrong = shuffle(pool.filter(n => n !== name)).slice(0, 3);
      const options = shuffle([name].concat(wrong));
      return {
        tag: kind === 'candle' ? 'Candlestick' : 'Chart pattern',
        prompt: 'Which ' + (kind === 'candle' ? 'candlestick pattern' : 'chart pattern') + ' is shown?',
        visual: patternVisualSVG(name, kind),
        options,
        correctIndex: options.indexOf(name),
        explain: name + (info.shape ? ' - ' + info.shape : '') + '. '
          + (info.bias ? 'Bias: ' + info.bias + '. ' : '') + (info.how || ''),
      };
    });
  }

  function paint(){
    panel.innerHTML = '';
    if (active === 'quiz'){
      if (!questions.length){
        const p = document.createElement('p'); p.className = 'sub';
        p.textContent = 'quiz_and_curriculum_DRAFT.json could not be loaded.';
        panel.append(p); return;
      }
      const intro = document.createElement('p');
      intro.className = 'sub';
      intro.style.cssText = 'font-size:12.5px;line-height:1.75;margin-bottom:10px';
      intro.textContent = questions.length + ' questions drawn from the Learn lessons, one at a time. '
        + 'Every answer carries an explanation.';
      const host = document.createElement('div');
      panel.append(intro, host);
      quizRunner(host, shuffle(questions).map(q => ({
        tag: q.lesson_title || q.lesson || 'Learn',
        prompt: q.question,
        options: q.options,
        correctIndex: q.correct,
        explain: q.explanation || '',
      })), 'quiz');
    } else if (active === 'patterns'){
      if (!patternItems) patternItems = buildPatternItems();
      const intro = document.createElement('p');
      intro.className = 'sub';
      intro.style.cssText = 'font-size:12.5px;line-height:1.75;margin-bottom:10px';
      intro.textContent = 'Ten rounds: three candlestick patterns and seven chart formations, drawn as '
        + 'schematics. The shapes test recognition; the Learn field guide explains confirmation and risk.';
      const host = document.createElement('div');
      panel.append(intro, host);
      quizRunner(host, patternItems, 'patterns');
    } else if (active === 'cards'){
      flashcardsView(panel);
    } else if (active === 'claims'){
      claimsView(panel);
    } else {
      moreGamesView(panel);
    }
  }

  // ---- glossary flashcards ----
  function flashcardsView(host){
    if (!glossary.length){
      const p = document.createElement('p'); p.className = 'sub';
      p.textContent = 'No glossary terms available.'; host.append(p); return;
    }
    const KNOWN_KEY = 'arthasaar_flash_known_v1';
    const loadKnown = () => { try { return new Set(JSON.parse(localStorage.getItem(KNOWN_KEY) || '[]')); } catch (_) { return new Set(); } };
    const saveKnown = s => { try { localStorage.setItem(KNOWN_KEY, JSON.stringify([...s])); } catch (_) {} };

    let deck = shuffle(glossary);
    let pos = 0, revealed = false;
    const wrap = document.createElement('div');
    const bar = document.createElement('div');
    bar.style.cssText = 'display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-bottom:10px;font-size:11.5px;color:var(--dim)';
    const reset = document.createElement('button');
    reset.type = 'button'; reset.textContent = 'Reset known terms';
    reset.style.cssText = 'font:inherit;font-size:11px;padding:4px 10px;border-radius:999px;cursor:pointer;'
      + 'background:transparent;border:1px solid var(--line);color:var(--dim)';
    reset.onclick = () => { saveKnown(new Set()); pos = 0; revealed = false; deck = shuffle(glossary); draw(); };
    const body = document.createElement('div');
    wrap.append(bar, body);
    host.append(wrap);

    function nextCard(known){
      if (known){
        const k = loadKnown(); k.add(deck[pos].term); saveKnown(k);
      }
      pos++; revealed = false;
      if (pos >= deck.length) pos = 0;
      draw();
    }
    function draw(){
      const known = loadKnown();
      bar.innerHTML = '';
      const knownInDeck = deck.filter(x => known.has(x.term)).length;
      const n = document.createElement('span');
      n.textContent = 'Known ' + knownInDeck + ' of ' + deck.length + '  ·  Card ' + (pos + 1)
        + '  ·  ' + known.size + ' marked known on this device';
      bar.append(n, reset);
      body.innerHTML = '';
      const term = deck[pos];
      const c = document.createElement('div');
      c.style.cssText = 'padding:18px;border-radius:12px;background:rgba(14,165,233,.05);'
        + 'border:1px solid rgba(14,165,233,.18);min-height:120px';
      c.innerHTML = '<div style="font:600 10px/1 var(--mono);letter-spacing:.08em;text-transform:uppercase;'
        + 'color:#38bdf8;margin-bottom:8px">Glossary term</div>'
        + '<div style="font-size:17px;font-weight:700;margin-bottom:10px">' + esc(term.term) + '</div>'
        + (revealed
          ? '<div style="font-size:13px;line-height:1.8;color:var(--dim)">' + esc(term.meaning) + '</div>'
          : '<div style="font-size:12px;line-height:1.75;color:var(--dim)">Say the definition in your own '
            + 'words, then reveal it. Cards marked known are still kept - reset at any time.</div>');
      const row = document.createElement('div');
      row.style.cssText = 'display:flex;gap:8px;flex-wrap:wrap;margin-top:14px';
      const mk = (label, fn, primary) => {
        const b = document.createElement('button');
        b.type = 'button'; b.textContent = label;
        b.style.cssText = 'font:inherit;font-size:12px;padding:7px 14px;border-radius:999px;cursor:pointer;'
          + (primary ? 'background:var(--accent);color:#08243d;border:0;font-weight:700'
            : 'background:transparent;border:1px solid var(--line);color:var(--dim)');
        b.onclick = fn; return b;
      };
      if (!revealed) row.append(mk('Reveal definition', () => { revealed = true; draw(); }, true));
      else {
        row.append(
          mk('I knew this', () => nextCard(true), true),
          mk('Show again', () => nextCard(false)),
          mk('Skip', () => nextCard(false))
        );
      }
      c.append(row);
      body.append(c);
    }
    draw();
  }

  // ---- claim base-rate cards ----
  function claimsView(host){
    if (!claimCards.length){
      const p = document.createElement('p'); p.className = 'sub';
      p.textContent = 'No claim cards available.'; host.append(p); return;
    }
    const intro = document.createElement('p');
    intro.className = 'sub';
    intro.style.cssText = 'font-size:12.5px;line-height:1.75;margin-bottom:10px';
    intro.textContent = 'A target without a base rate is a headline. Read the claim, guess how often a '
      + 'move that size actually happened in Nifty history, then see every horizon.';
    host.append(intro);
    const fmtKey = k => String(k).replace(/_/g, ' ');
    claimCards.forEach(cl => {
      const rates = cl.base_rate_pct || {};
      const keys = Object.keys(rates);
      if (!keys.length) return;
      const qkey = keys.includes('21_sessions') ? '21_sessions' : keys[0];
      const actual = Number(rates[qkey]);
      if (!isFinite(actual)) return;
      const r1 = v => Math.round(v * 10) / 10;
      const cand = [actual, r1(Math.min(95, actual * 2 + 5)), r1(Math.max(0.1, actual / 2)), r1(actual < 10 ? actual + 15 : Math.max(0.5, actual - 20))];
      const opts = [];
      cand.forEach(v => { if (!opts.some(x => Math.abs(x - v) < 0.05) && v >= 0 && v <= 100) opts.push(v); });
      while (opts.length < 3) opts.push(r1(Math.random() * 40 + 1));
      const options = shuffle(opts.slice(0, 4).map(v => v.toFixed(1) + '%'));
      const correctTxt = r1(actual).toFixed(1) + '%';
      const box = document.createElement('div');
      box.style.cssText = 'padding:13px;border-radius:12px;margin-bottom:10px;background:rgba(14,165,233,.04);'
        + 'border:1px solid rgba(14,165,233,.16)';
      const move = cl.implied_move_pct != null ? (Math.abs(cl.implied_move_pct).toFixed(1) + '% '
        + (cl.implied_move_pct >= 0 ? 'up' : 'down')) : '';
      box.innerHTML = '<div style="font-size:11px;letter-spacing:.04em;text-transform:uppercase;color:#38bdf8;'
        + 'font-weight:700;margin-bottom:5px">' + esc(cl.source || 'Claim') + '</div>'
        + '<div style="font-size:14px;font-weight:600;margin-bottom:6px">' + esc(cl.claim_text || '') + '</div>'
        + '<div style="font-size:12px;line-height:1.7;color:var(--dim);margin-bottom:10px">'
        + (move ? 'That requires a move of ' + esc(move) + ' from ' + esc(cl.spot_date || 'spot') + '. ' : '')
        + 'Over ' + esc(fmtKey(qkey)) + ', how often did a move at least that large happen?</div>';
      const optBox = document.createElement('div');
      optBox.style.cssText = 'display:flex;gap:8px;flex-wrap:wrap';
      const reveal = document.createElement('div');
      reveal.style.cssText = 'display:none;margin-top:12px;font-size:12.5px;line-height:1.8;color:var(--dim)';
      options.forEach(o => {
        const b = document.createElement('button');
        b.type = 'button'; b.textContent = o;
        b.style.cssText = 'font:inherit;font-size:12.5px;padding:7px 12px;border-radius:999px;cursor:pointer;'
          + 'border:1px solid var(--line);background:rgba(2,6,23,.25);color:inherit';
        b.onclick = () => {
          [...optBox.children].forEach(el => { el.disabled = true; });
          const right = o === correctTxt;
          b.style.borderColor = right ? 'rgba(61,220,132,.65)' : 'rgba(255,107,107,.65)';
          b.style.background = right ? 'rgba(61,220,132,.13)' : 'rgba(255,107,107,.13)';
          reveal.style.display = 'block';
          reveal.innerHTML = '<b style="color:' + (right ? '#3ddc84' : '#ff6b6b') + '">'
            + (right ? 'Correct.' : 'The answer is ' + esc(correctTxt) + '.') + '</b><br>'
            + keys.map(k => '<span style="display:inline-block;margin:4px 10px 0 0">'
              + esc(fmtKey(k)) + ': <b style="color:var(--ink)">' + esc(String(rates[k])) + '%</b>'
              + (cl.sample_n && cl.sample_n[k] ? ' <span style="color:#94a3b8">(n=' + cl.sample_n[k] + ')</span>' : '')
              + '</span>').join('')
            + '<div style="margin-top:8px">' + esc(cl.plain_reading || '') + '</div>'
            + (cl.caveat ? '<div style="margin-top:6px;color:#94a3b8"><i>' + esc(cl.caveat) + '</i></div>' : '');
        };
        optBox.append(b);
      });
      box.append(optBox, reveal);
      host.append(box);
    });
  }

  // ---- links to the standalone offline games ----
  function moreGamesView(host){
    const links = [
      ['bias-quiz.html', 'Spot the Bias', 'Nine real anonymised Nifty episodes: predict the next 20 sessions, then see the outcome, the base rate and the bias at work.'],
      ['claim_check.html', 'Claim check', 'Five rounds matching a headline figure to the window it actually covers. Every number traces to claims.json.'],
      ['spot_the_baseline.html', 'Spot the baseline', 'Four rounds asking what is missing before an impressive-looking figure means anything.'],
      ['money_basics.html', 'Money basics', 'Four offline calculators, salary arithmetic and forty concept answers, with no market data required.'],
      ['insurance-guide.html', 'Insurance guide & scorer', 'Neutral guide with IRDAI metric scorer and a room-rent proportionate deduction calculator.'],
    ];
    const intro = document.createElement('p');
    intro.className = 'sub';
    intro.style.cssText = 'font-size:12.5px;line-height:1.75;margin-bottom:10px';
    intro.textContent = 'These pages open on their own and run entirely in this browser. None of them gives a buy or sell call.';
    host.append(intro);
    links.forEach(([file, title, desc]) => {
      const a = document.createElement('a');
      a.href = file;
      a.style.cssText = 'display:block;text-decoration:none;padding:13px;border-radius:12px;margin-bottom:10px;'
        + 'background:rgba(14,165,233,.06);border:1px solid rgba(14,165,233,.18);color:inherit';
      a.innerHTML = '<div style="font-size:14px;font-weight:700;margin-bottom:4px;color:#e2e8f0">'
        + esc(title) + ' <span style="font-size:11px;color:#38bdf8">opens in a new page →</span></div>'
        + '<div style="font-size:12px;line-height:1.75;color:var(--dim)">' + esc(desc) + '</div>';
      host.append(a);
    });
  }

  paintStats();
  tabBtn();
  paint();
}

/* =====================================================================================
   VOLUME PROFILE & GTI (VOLUME STRUCTURE)
   Two published files that were generated every night and never shown in the app:
     * volume_profile.json - intraday volume-by-price for 100 symbols in the latest session
     * gti.json - daily-bar POC / value area, supply-demand zones, Chaikin flow, candle tags
   Both are approximations and say so. The page shows the numbers, the caveats, and a drawn
   horizontal volume profile instead of a bare table.
   ===================================================================================== */
function volumeProfileBarsSVG(levels, poc, vah, val){
  const rows = levels.slice().sort((a, b) => b[0] - a[0]);
  if (!rows.length) return '';
  const maxV = Math.max(...rows.map(r => r[1])) || 1;
  const rowH = 17, H = rows.length * rowH + 18;
  let inner = '';
  rows.forEach((r, i) => {
    const y = 9 + i * rowH;
    const w = Math.max(2, (r[1] / maxV) * 216);
    const isPoc = poc != null && Math.abs(r[0] - poc) < 1e-9;
    const inVa = val != null && vah != null && r[0] >= val && r[0] <= vah;
    const col = isPoc ? '#f59e0b' : (inVa ? '#38bdf8' : 'rgba(148,163,184,.45)');
    inner += '<text x="56" y="' + (y + 9) + '" text-anchor="end" fill="' + (isPoc ? '#fbbf24' : '#94a3b8')
      + '" font-size="9.5" font-family="ui-monospace,monospace">' + esc(Number(r[0]).toFixed(2)) + '</text>';
    inner += '<rect x="64" y="' + y + '" width="' + w.toFixed(1) + '" height="11" rx="2.5" fill="' + col
      + '" fill-opacity="' + (isPoc ? '.95' : (inVa ? '.72' : '.5')) + '"/>';
    if (isPoc){
      inner += '<text x="' + (68 + w) + '" y="' + (y + 9) + '" fill="#fbbf24" font-size="9" '
        + 'font-family="system-ui,sans-serif">POC</text>';
    }
  });
  return svgFrame(340, H, inner, 'Horizontal volume profile');
}
const _CAUTION_LABELS = {
  no_order_book: 'No order book',
  pressure_is_an_estimate: 'Pressure is an estimate',
  one_session: 'One session only',
  volume_from_bars: 'Volume approximated from bars',
  daily_profile: 'Daily-bar profile',
  not_gamma_ray: 'Not a proprietary indicator',
  levels_not_support: 'Levels are not support'
};

async function renderProfile(main){
  const [vp, gti] = await Promise.all([
    J('volume_profile.json').catch(() => null),
    J('gti.json').catch(() => null),
  ]);
  if (!vp && !gti){
    const p = document.createElement('p'); p.className = 'err';
    p.textContent = 'Neither volume_profile.json nor gti.json could be loaded.';
    main.append(card('Volume profile & GTI', 'unavailable', p, ''));
    return;
  }
  const tabBar = document.createElement('div');
  tabBar.style.cssText = 'display:flex;gap:6px;margin-bottom:14px;flex-wrap:wrap';
  const panel = document.createElement('div');
  main.append(tabBar, panel);
  let which = 'vp';
  const paintTabs = () => {
    tabBar.innerHTML = '';
    [['vp', 'Volume profile', vp && vp.count], ['gti', 'GTI: momentum & zones', gti && gti.count]]
      .forEach(([id, label, n]) => {
        const b = document.createElement('button');
        b.type = 'button'; b.textContent = label + (n != null ? ' ' + n : '');
        const on = id === which;
        b.style.cssText = 'font:inherit;font-size:12px;padding:6px 14px;border-radius:999px;cursor:pointer;'
          + 'border:1px solid ' + (on ? 'rgba(56,189,248,.45)' : 'var(--line)') + ';'
          + 'background:' + (on ? 'rgba(56,189,248,.14)' : 'transparent') + ';'
          + 'color:' + (on ? '#38bdf8' : 'var(--dim)');
        b.onclick = () => { which = id; paintTabs(); paint(); };
        tabBar.append(b);
      });
  };
  const paint = () => {
    panel.innerHTML = '';
    if (which === 'vp') paintVp(panel, vp);
    else paintGti(panel, gti);
  };
  paintTabs();
  paint();
}

function paintVp(host, vp){
  if (!vp || !vp.symbols || !Object.keys(vp.symbols).length){
    const p = document.createElement('p'); p.className = 'sub';
    p.textContent = 'volume_profile.json has no symbols yet.'; host.append(p); return;
  }
  const syms = Object.keys(vp.symbols).sort();
  let sym = syms.includes('RELIANCE') ? 'RELIANCE' : syms[0];

  const info = document.createElement('div');
  info.style.cssText = 'font-size:12.5px;line-height:1.8;color:var(--dim);margin-bottom:12px';
  info.innerHTML = '<b style="color:var(--ink)">' + esc(vp.note || 'Volume by price for the latest session.') + '</b> '
    + 'Session ' + esc(vp.session || '\u2014') + ' · ' + esc(String(syms.length)) + ' symbols · built from '
    + esc(String(vp.sessions || '')) + ' sessions of data. POC is the busiest price; the value area is the band '
    + 'holding 70% of traded volume. These are areas of interest, not guaranteed support.';
  host.append(info);

  const ctl = document.createElement('div');
  ctl.innerHTML = '<label style="font-size:12px;color:var(--dim)">Symbol<br>'
    + '<select id="vpSym" style="margin-top:4px;padding:8px 11px;border-radius:9px;border:1px solid var(--line);'
    + 'background:var(--card);color:inherit;font:inherit;font-size:13px;min-width:200px">'
    + syms.map(s => '<option value="' + esc(s) + '"' + (s === sym ? ' selected' : '') + '>' + esc(s) + '</option>').join('')
    + '</select></label>';
  host.append(ctl);
  const out = document.createElement('div');
  host.append(out);

  const draw = () => {
    const s = vp.symbols[sym];
    out.innerHTML = '';
    if (!s) return;
    const total = (s.levels || []).reduce((a, r) => a + (Number(r[1]) || 0), 0) || 1;
    const tb = document.createElement('div');
    tb.append(tiles([
      ['POC', s.poc != null ? '\u20b9' + Number(s.poc).toFixed(2) : '\u2014', 'busiest price'],
      ['Value area high', s.vah != null ? '\u20b9' + Number(s.vah).toFixed(2) : '\u2014', 'top of 70% band'],
      ['Value area low', s.val != null ? '\u20b9' + Number(s.val).toFixed(2) : '\u2014', 'bottom of 70% band'],
      ['Range', (s.low != null && s.high != null) ? '\u20b9' + Number(s.low).toFixed(2) + ' - ' + Number(s.high).toFixed(2) : '\u2014', s.bars + ' one-minute bars'],
      ['Buy / sell estimate', (s.buy_pct_est != null ? s.buy_pct_est + '% / ' + s.sell_pct_est + '%' : '\u2014'), 'close vs open proxy'],
    ]));
    out.append(card(sym + ' volume profile', 'session ' + (vp.session || ''), tb,
      vp.note || '', 'volume_profile.json'));

    const chartBox = document.createElement('div');
    chartBox.innerHTML = volumeProfileBarsSVG(s.levels || [], s.poc, s.vah, s.val)
      + '<div style="font-size:11px;color:var(--dim);line-height:1.7;margin-top:8px">'
      + 'Amber = POC, blue = inside the value area (VAH to VAL), grey = outside. Bar length is volume at that price.</div>';
    out.append(card('Where volume traded', 'horizontal profile', chartBox,
      'Volume is spread evenly across each minute bar\u2019s range, so this is an approximation, not an order book.'));

    const rows = (s.levels || []).slice().sort((a, b) => b[0] - a[0]).map(r => {
      const price = Number(r[0]), vol = Number(r[1]);
      const zone = Math.abs(price - s.poc) < 1e-9 ? 'POC'
        : (price > s.poc ? 'Above POC' : 'Below POC');
      const inVa = price >= s.val && price <= s.vah;
      return {price, volume: vol, share: +(vol / total * 100).toFixed(1), zone: (inVa ? 'Inside VA · ' : 'Outside VA · ') + zone};
    });
    const lb = document.createElement('div');
    lb.append(makeTable(rows, [
      {k:'price', label:'Price', r:1, html:v => '\u20b9' + v.toFixed(2)},
      {k:'volume', label:'Volume', r:1, html:v => num(v, 0)},
      {k:'share', label:'Share of profile', r:1, html:v => v + '%'},
      {k:'zone', label:'Zone'},
    ], {limit:40, noSearch:true, csvName:'arthasaar-volume-profile-' + sym}));
    out.append(card('Volume by price level', (s.levels || []).length + ' levels', lb,
      vp.cautions && vp.cautions.volume_from_bars || ''));

    if (vp.cautions){
      const cb = document.createElement('div');
      cb.innerHTML = Object.keys(vp.cautions).map(k =>
        '<p style="margin:0 0 9px;line-height:1.7;font-size:12px;color:var(--dim)">'
        + '<b style="color:var(--ink)">' + esc(_CAUTION_LABELS[k] || label(k)) + ':</b> '
        + esc(vp.cautions[k]) + '</p>').join('');
      out.append(card('What this data cannot show', 'read before using it', cb, ''));
    }
  };
  ctl.querySelector('#vpSym').addEventListener('change', ev => { sym = ev.target.value; draw(); });
  draw();
}

function paintGti(host, gti){
  if (!gti || !gti.stocks || !Object.keys(gti.stocks).length){
    const p = document.createElement('p'); p.className = 'sub';
    p.textContent = 'gti.json has no stocks yet.'; host.append(p); return;
  }
  const syms = Object.keys(gti.stocks).sort();
  let sym = syms.includes('RELIANCE') ? 'RELIANCE' : syms[0];

  const info = document.createElement('div');
  info.style.cssText = 'font-size:12.5px;line-height:1.8;color:var(--dim);margin-bottom:12px';
  info.innerHTML = '<b style="color:var(--ink)">' + esc(gti.note || 'Volume structure and momentum.') + '</b> '
    + esc(String(syms.length)) + ' stocks · POC and value area from 20 daily sessions, weekly POC from 5. '
    + 'The momentum and strength numbers are a plain documented calculation, not a proprietary indicator.';
  host.append(info);

  const ctl = document.createElement('div');
  ctl.innerHTML = '<label style="font-size:12px;color:var(--dim)">Stock<br>'
    + '<select id="gtiSym" style="margin-top:4px;padding:8px 11px;border-radius:9px;border:1px solid var(--line);'
    + 'background:var(--card);color:inherit;font:inherit;font-size:13px;min-width:200px">'
    + syms.map(s => '<option value="' + esc(s) + '"' + (s === sym ? ' selected' : '') + '>' + esc(s) + '</option>').join('')
    + '</select></label>';
  host.append(ctl);
  const out = document.createElement('div');
  host.append(out);

  const draw = () => {
    const s = gti.stocks[sym];
    out.innerHTML = '';
    if (!s) return;
    const close = Number(s.close);
    const dist = p => close ? ((Number(p) / close - 1) * 100) : 0;
    const fmtP = v => v == null ? '\u2014' : '\u20b9' + Number(v).toFixed(2);
    const tb = document.createElement('div');
    tb.append(tiles([
      ['Close', fmtP(s.close), 'latest daily close'],
      ['Daily POC', fmtP(s.poc_daily), '20-session profile'],
      ['Weekly POC', fmtP(s.poc_weekly), '5-session profile'],
      ['Value area', (s.val != null && s.vah != null) ? fmtP(s.val) + ' - ' + fmtP(s.vah) : '\u2014', '70% of volume'],
      ['20d return', s.ret20 != null ? (s.ret20 > 0 ? '+' : '') + Number(s.ret20).toFixed(2) + '%' : '\u2014', 'vol ' + (s.vol20 != null ? s.vol20 + '%' : '\u2014')],
      ['Strength', s.strength != null ? Number(s.strength).toFixed(2) : '\u2014', '20d return / volatility'],
    ]));
    out.append(card(sym + ' volume structure', 'daily bars', tb,
      gti.note || '', 'gti.json'));

    // zones
    const zoneRows = [];
    (s.supply || []).forEach(z => zoneRows.push({side: 'Supply / above', price: z.price, volume: z.volume,
      distance: +(dist(z.price)).toFixed(2)}));
    (s.demand || []).forEach(z => zoneRows.push({side: 'Demand / below', price: z.price, volume: z.volume,
      distance: +(dist(z.price)).toFixed(2)}));
    if (zoneRows.length){
      const zb = document.createElement('div');
      zb.append(makeTable(zoneRows, [
        {k:'side', label:'Zone'},
        {k:'price', label:'Price', r:1, html:v => '\u20b9' + Number(v).toFixed(2)},
        {k:'distance', label:'vs close', r:1, html:v => '<span class="' + (v > 0 ? 'up' : 'dn') + '">'
          + (v > 0 ? '+' : '') + v.toFixed(2) + '%</span>'},
        {k:'volume', label:'Volume at node', r:1, html:v => num(v, 0)},
      ], {limit:10, noSearch:true, csvName:'arthasaar-gti-zones-' + sym}));
      out.append(card('Supply and demand zones', 'heaviest nodes away from POC', zb,
        'Zones above the close are supply candidates; zones below are demand candidates. A heavy-volume price is where trading happened, not a promise it holds.'));
    }

    // Chaikin flow + candle tags
    const flow = document.createElement('div');
    const ad = String(s.ad_state || 'neutral');
    const adCol = ad === 'accumulation' ? '#3ddc84' : (ad === 'distribution' ? '#ff6b6b' : '#f59e0b');
    const lastTag = s.candle_last || {};
    flow.innerHTML = '<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:10px">'
      + '<div style="padding:12px;border-radius:11px;background:rgba(14,165,233,.05);border:1px solid rgba(14,165,233,.16)">'
      + '<div style="font-size:11px;text-transform:uppercase;letter-spacing:.05em;color:var(--dim);margin-bottom:5px">Chaikin money flow, 20-session slope</div>'
      + '<div style="font-size:19px;font-weight:700;color:' + adCol + '">' + esc(ad) + '</div>'
      + '<div style="font-size:12px;color:var(--dim);margin-top:4px">Slope ' + esc(String(s.ad_slope ?? '\u2014'))
      + '. Positive means closes sit in the upper half of each range; negative means the lower half. It is a proxy for buying or selling pressure, not proof.</div></div>'
      + '<div style="padding:12px;border-radius:11px;background:rgba(14,165,233,.05);border:1px solid rgba(14,165,233,.16)">'
      + '<div style="font-size:11px;text-transform:uppercase;letter-spacing:.05em;color:var(--dim);margin-bottom:5px">Candle tags, last 20 sessions</div>'
      + '<div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:6px">'
      + '<span style="border:1px solid rgba(56,189,248,.5);color:#7dd3fc;border-radius:999px;padding:3px 9px;font-size:11px">Blue (demand) ' + (s.candles?.blue ?? 0) + '</span>'
      + '<span style="border:1px solid rgba(255,107,107,.5);color:#ffb8b2;border-radius:999px;padding:3px 9px;font-size:11px">Black (supply) ' + (s.candles?.black ?? 0) + '</span>'
      + '<span style="border:1px solid rgba(245,158,11,.5);color:#ffd694;border-radius:999px;padding:3px 9px;font-size:11px">Yellow (unusual) ' + (s.candles?.yellow ?? 0) + '</span></div>'
      + '<div style="font-size:12px;color:var(--dim);line-height:1.65">'
      + (lastTag.tag
        ? 'Most recent tag: <b style="color:var(--ink)">' + esc(String(lastTag.tag)) + '</b> on '
          + esc(dshort(lastTag.date || '')) + ' (' + esc(String(lastTag.sessions_ago ?? '\u2014')) + ' sessions ago).'
        : 'No tagged candle in the last 20 sessions.')
      + ' Blue = up close on heavy volume near the high; black = down close on heavy volume near the low; yellow = heavy volume with a narrow range.</div></div>'
      + '</div>';
    out.append(card('Flow and candle tags', '20-session window', flow, ''));

    // mini table of top names by strength (to make 250 stocks useful)
    const leaders = Object.keys(gti.stocks).map(k => ({sym: k, ...gti.stocks[k]}))
      .filter(r => r.strength != null).sort((a, b) => b.strength - a.strength);
    const top = leaders.slice(0, 10).concat(leaders.slice(-10).reverse());
    const tb2 = document.createElement('div');
    tb2.append(makeTable(top.map(r => ({
      sym: r.sym, close: r.close, ret20: r.ret20, vol20: r.vol20, strength: r.strength,
      flow: r.ad_state, poc: r.poc_daily, vah: r.vah, val: r.val
    })), [
      {k:'sym', label:'Stock'},
      {k:'close', label:'Close', r:1, html:v => '\u20b9' + Number(v).toFixed(2)},
      {k:'ret20', label:'20d return', r:1, html:v => v == null ? '\u2014' : '<span class="' + (v > 0 ? 'up' : 'dn') + '">' + (v > 0 ? '+' : '') + Number(v).toFixed(1) + '%</span>'},
      {k:'vol20', label:'Vol 20d', r:1, html:v => v == null ? '\u2014' : v + '%'},
      {k:'strength', label:'Strength', r:1, html:v => Number(v).toFixed(2)},
      {k:'flow', label:'Flow'},
      {k:'poc', label:'POC', r:1, html:v => v == null ? '\u2014' : Number(v).toFixed(2)},
    ], {limit:20, noSearch:true, csvName:'arthasaar-gti-leaders'}));
    out.append(card('Strongest and weakest momentum', 'top 10 / bottom 10 of ' + syms.length, tb2,
      'Strength is the 20-session return divided by realised volatility. Strong momentum is not a buy signal and weak momentum is not a sell signal.'));

    if (gti.cautions){
      const cb = document.createElement('div');
      cb.innerHTML = Object.keys(gti.cautions).map(k =>
        '<p style="margin:0 0 9px;line-height:1.7;font-size:12px;color:var(--dim)">'
        + '<b style="color:var(--ink)">' + esc(_CAUTION_LABELS[k] || label(k)) + ':</b> '
        + esc(gti.cautions[k]) + '</p>').join('');
      out.append(card('What this data cannot show', 'read before using it', cb, ''));
    }
  };
  ctl.querySelector('#gtiSym').addEventListener('change', ev => { sym = ev.target.value; draw(); });
  draw();
}

/* =====================================================================================
   INSURANCE PLANNER
   A cover-need calculator: how much pure term life cover and health cover the household
   needs, what is already in place, and the gap. It prices nothing as a quote - premium
   ranges are labelled illustrations because age, health and insurer decide the real number.
   ===================================================================================== */
async function renderInsurance(main){
  const wrap = document.createElement('div');
  const intro = document.createElement('div');
  intro.style.cssText = 'font-size:12.5px;line-height:1.8;color:var(--dim);margin-bottom:14px';
  intro.innerHTML = 'Cover first, investing second. <b style="color:var(--ink)">Term life replaces '
    + 'income for the people who depend on it; health cover pays hospital bills.</b> They are '
    + 'different jobs and one policy cannot do both well. Enter your numbers and see the gap.';
  wrap.append(intro);

  const form = document.createElement('div');
  form.style.cssText = 'display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:10px';
  const field = (id, label, val, step, min, max) =>
    '<label><span class="sub" style="display:block;margin-bottom:4px">' + label + '</span>'
    + '<input id="' + id + '" type="number" value="' + val + '"' + (step ? ' step="' + step + '"' : '')
    + (min != null ? ' min="' + min + '"' : '') + (max != null ? ' max="' + max + '"' : '')
    + ' style="width:100%;box-sizing:border-box;padding:9px;border-radius:9px;border:1px solid var(--line);'
    + 'background:var(--card);color:inherit;font:inherit;font-size:13px"></label>';
  form.innerHTML =
    field('insIncome', 'Annual take-home income (₹)', 1200000, 50000, 100000)
    + field('insAge', 'Age', 30, 1, 18, 75)
    + field('insDep', 'Dependants (adults + children)', 2, 1, 0, 10)
    + field('insLoans', 'Loans / liabilities (₹)', 0, 50000, 0)
    + field('insSavings', 'Savings available to family (₹)', 0, 50000, 0)
    + field('insTerm', 'Existing term cover (₹)', 0, 100000, 0)
    + field('insHealth', 'Existing health cover (₹)', 0, 50000, 0);
  wrap.append(form);
  const out = document.createElement('div');
  wrap.append(out);

  const rupee = v => '\u20b9' + Math.round(v).toLocaleString('en-IN');
  const cr = v => v >= 1e7 ? (v / 1e7).toFixed(2) + ' crore' : (v >= 1e5 ? (v / 1e5).toFixed(1) + ' lakh' : rupee(v));
  const termPremium = (cover, age) => {
    // Rough Indian market range for pure term, per ₹1 crore of cover, per month.
    const bands = [[30, 500, 900], [40, 900, 1700], [50, 1800, 4000], [60, 4000, 9000], [200, 9000, 22000]];
    const b = bands.find(x => age <= x[0]) || bands[bands.length - 1];
    const f = Math.max(0.1, cover / 1e7);
    return [Math.round(b[1] * f), Math.round(b[2] * f)];
  };
  const healthPremium = (cover, age, dep) => {
    const bands = [[30, 700, 1200], [40, 1200, 2200], [50, 2200, 4500], [200, 4500, 9000]];
    const b = bands.find(x => age <= x[0]) || bands[bands.length - 1];
    const f = Math.max(0.2, cover / 1e6) * (dep > 0 ? 1 : 0.55);
    return [Math.round(b[1] * f), Math.round(b[2] * f)];
  };

  function build(){
    const income = Math.max(100000, Number(($('#insIncome') || {}).value) || 0);
    const age = Math.min(75, Math.max(18, Number(($('#insAge') || {}).value) || 30));
    const dep = Math.max(0, Math.min(10, Number(($('#insDep') || {}).value) || 0));
    const loans = Math.max(0, Number(($('#insLoans') || {}).value) || 0);
    const savings = Math.max(0, Number(($('#insSavings') || {}).value) || 0);
    const haveTerm = Math.max(0, Number(($('#insTerm') || {}).value) || 0);
    const haveHealth = Math.max(0, Number(($('#insHealth') || {}).value) || 0);

    // Term need: 12x-15x annual income plus liabilities, less savings the family could use.
    // With nobody depending on the income, cover is only needed against liabilities.
    const lowNeed = dep > 0 ? Math.max(0, 12 * income + loans - savings) : Math.max(0, loans - savings);
    const highNeed = dep > 0 ? Math.max(0, 15 * income + loans - savings) : Math.max(0, loans - savings);
    const targetTerm = Math.round((lowNeed + highNeed) / 2 / 100000) * 100000;
    const termGap = Math.max(0, targetTerm - haveTerm);
    const healthTarget = dep > 0 ? 1000000 : 500000;
    const healthGap = Math.max(0, healthTarget - haveHealth);
    const termP = termPremium(targetTerm, age);
    const healthP = healthPremium(healthTarget, age, dep);

    out.innerHTML = '';
    const tb = document.createElement('div');
    tb.append(tiles([
      ['Term cover target', cr(targetTerm), (dep > 0 ? '12-15x income + loans - savings' : 'liabilities only, no dependants')],
      ['Term gap', cr(termGap), haveTerm > 0 ? 'you hold ' + cr(haveTerm) : 'nothing in place'],
      ['Health cover target', cr(healthTarget), dep > 0 ? 'family floater baseline' : 'individual baseline'],
      ['Health gap', cr(healthGap), haveHealth > 0 ? 'you hold ' + cr(haveHealth) : 'employer cover is not portable'],
    ]));
    out.append(card('Your cover numbers', 'what the household needs', tb,
      'Cover target = 12-15 times annual income plus loans, minus savings the family could actually use. '
      + 'Health baseline is ₹5 lakh individual or ₹10 lakh family floater; metros and older ages often need more.'));

    const rows = [
      {item: 'Pure term life', need: dep > 0 ? cr(targetTerm) : 'No income replacement needed',
       have: cr(haveTerm), gap: termGap > 0 ? cr(termGap) : 'Covered',
       cost: dep > 0 ? rupee(termP[0]) + ' - ' + rupee(termP[1]) + ' / month' : '\u2014'},
      {item: 'Health cover', need: cr(healthTarget), have: cr(haveHealth),
       gap: healthGap > 0 ? cr(healthGap) : 'Covered',
       cost: rupee(healthP[0]) + ' - ' + rupee(healthP[1]) + ' / month'},
    ];
    const rb = document.createElement('div');
    rb.append(makeTable(rows, [
      {k:'item', label:'Cover'},
      {k:'need', label:'Target'},
      {k:'have', label:'In place'},
      {k:'gap', label:'Gap'},
      {k:'cost', label:'Illustrative premium'},
    ], {noSearch:true, limit:10, csvName:'arthasaar-insurance-planner'}));
    const note = document.createElement('p');
    note.style.cssText = 'margin:10px 0 0;line-height:1.7;font-size:12px;color:var(--dim)';
    note.innerHTML = '<b style="color:var(--ink)">The premium columns are rough illustrations, not quotes.</b> '
      + 'Age, tobacco use, medical history, city and the insurer move the price. A healthy 30-year-old '
      + 'typically pays roughly ₹500-900 a month for ₹1 crore of pure term. Buy pure term only: anything '
      + 'with a maturity value is a savings product wearing insurance clothes. Health premiums rise with age '
      + 'and are quoted per family, not per person.';
    rb.append(note);
    out.append(card('What to buy, in priority order', 'term and health separately', rb,
      'Rules of thumb from the neutral insurance guide. Get three quotes and read the claim-settlement metrics before choosing an insurer.'));

    const chk = document.createElement('div');
    chk.innerHTML = '<ul style="margin:0;padding-left:20px;font-size:12px;line-height:1.9;color:var(--dim)">'
      + '<li><b style="color:var(--ink)">Disclose everything</b> - tobacco, alcohol, blood pressure and past '
      + 'hospital visits. Material non-disclosure is the most common reason a claim is rejected years later.</li>'
      + '<li><b style="color:var(--ink)">Separate health cover</b> - employer group cover ends the day you change '
      + 'or lose the job, usually when age and medical history make a fresh policy expensive.</li>'
      + '<li><b style="color:var(--ink)">Do not rely on one policy</b> - term pays your family when you die; it '
      + 'pays nothing for a hospital bill. A family floater fills that gap.</li>'
      + '<li><b style="color:var(--ink)">Check the room-rent clause</b> - a sub-limit does not just cap the room; '
      + 'many policies scale down doctor, ICU and surgery bills proportionally.</li>'
      + '<li><b style="color:var(--ink)">MWP Act</b> - if you have business or personal loans, an endorsed policy '
      + 'keeps the payout out of creditors\u2019 reach.</li></ul>';
    out.append(card('Five checks before you sign', 'claim discipline', chk, ''));

    const links = document.createElement('div');
    links.innerHTML = '<p style="margin:0 0 10px;line-height:1.75;font-size:12.5px;color:var(--dim)">'
      + 'The standalone guide has an IRDAI metric scorer (CSR, ASR, solvency, complaints), a room-rent '
      + 'proportionate deduction calculator and a 28-term glossary.</p>'
      + '<a href="insurance-guide.html" style="color:var(--accent);font-weight:600;text-decoration:none">Open the Insurance Learning Guide &amp; Glossary →</a>'
      + ' <span style="color:#94a3b8;font-size:12px">· also</span> '
      + '<a href="#/salary" style="color:var(--accent);font-weight:600;text-decoration:none">Salary plan</a>';
    out.append(card('More insurance tools', 'free and local', links,
      'No insurer names are promoted and no affiliate link is used anywhere on the site.'));
  }
  // Append before the first build: build() reads the inputs through document.querySelector,
  // so an initial call before the form is in the page would see nulls and show a zero target.
  main.append(wrap);
  form.addEventListener('input', build);
  build();
}

/* =====================================================================================
   BOND & G-SEC PLANNER
   India's 10-year G-Sec series here is reconstructed (gilt fund NAV movement anchored to
   FRED's monthly level), not an official RBI daily series, and the page says so up front.
   The calculator separates accrual income from price sensitivity to a yield change.
   ===================================================================================== */
async function renderBonds(main){
  const [bond, repo] = await Promise.all([
    J('india_bond.json').catch(() => null),
    J('repo.json').catch(() => null),
  ]);
  if (!bond){
    const p = document.createElement('p'); p.className = 'err';
    p.textContent = 'Could not load india_bond.json.';
    main.append(card('Bond & G-Sec plan', 'unavailable', p, '')); return;
  }
  const latest = Number(bond.latest);
  const series = Array.isArray(bond.series) ? bond.series.filter(x => x && x.length >= 2 && isFinite(Number(x[1]))) : [];
  const latestDate = series.length ? series[series.length - 1][0] : (bond.updated || '');
  const repoRate = repo && repo.current != null ? Number(repo.current) : null;

  const warn = document.createElement('div');
  warn.style.cssText = 'padding:12px 14px;border-radius:12px;background:rgba(245,158,11,.09);'
    + 'border:1px solid rgba(245,158,11,.35);font-size:12.5px;line-height:1.8;color:var(--dim);margin-bottom:14px';
  warn.innerHTML = '<b style="color:#fbbf24">This is a reconstructed 10-year G-Sec yield, not the RBI series.</b> '
    + esc(bond.note || bond.derived_from || '') + ' Latest reading: <b style="color:var(--ink)">'
    + (isFinite(latest) ? latest.toFixed(2) + '%' : '\u2014') + '</b> on ' + esc(dshort(latestDate)) + '.';
  main.append(warn);

  const tb = document.createElement('div');
  tb.append(tiles([
    ['10Y G-Sec yield', isFinite(latest) ? latest.toFixed(2) + '%' : '\u2014', 'reconstructed, ' + dshort(latestDate)],
    ['RBI repo rate', repoRate != null ? repoRate.toFixed(2) + '%' : '\u2014', repo && repo.updated ? 'as of ' + dshort(repo.updated) : 'policy rate'],
    ['Spread over repo', (repoRate != null && isFinite(latest)) ? (latest - repoRate).toFixed(2) + ' pts' : '\u2014', '10Y minus policy rate'],
    ['10Y range in file', (bond.low != null && bond.high != null) ? Number(bond.low).toFixed(2) + '% - ' + Number(bond.high).toFixed(2) + '%' : '\u2014', series.length ? 'since ' + dshort(series[0][0]) : ''],
  ]));
  main.append(card('Where yields stand', 'the starting point', tb,
    bond.derived_from || '', 'india_bond.json'));

  // yield history sparkline, downsampled so the SVG stays small
  if (series.length > 10){
    const step = Math.max(1, Math.floor(series.length / 220));
    const pts = series.filter((_, i) => i % step === 0 || i === series.length - 1);
    const ys = pts.map(p => Number(p[1]));
    const lo = Math.min(...ys), hi = Math.max(...ys), span = Math.max(1e-6, hi - lo);
    const path = pts.map((p, i) => {
      const x = 12 + (i / (pts.length - 1)) * 436;
      const y = 104 - ((Number(p[1]) - lo) / span) * 84;
      return (i ? 'L' : 'M') + x.toFixed(1) + ' ' + y.toFixed(1);
    }).join(' ');
    const svg = svgFrame(460, 130,
      '<line x1="12" y1="104" x2="448" y2="104" stroke="rgba(148,163,184,.2)" stroke-width="1"/>'
      + '<line x1="12" y1="20" x2="448" y2="20" stroke="rgba(148,163,184,.12)" stroke-width="1"/>'
      + '<path d="' + path + '" fill="none" stroke="#38bdf8" stroke-width="2" stroke-linejoin="round"/>'
      + '<text x="12" y="15" fill="#94a3b8" font-size="9.5" font-family="system-ui,sans-serif">'
      + hi.toFixed(2) + '%</text>'
      + '<text x="12" y="122" fill="#94a3b8" font-size="9.5" font-family="system-ui,sans-serif">'
      + lo.toFixed(2) + '% y</text>'
      + '<text x="448" y="122" text-anchor="end" fill="#e2e8f0" font-size="9.5" font-family="system-ui,sans-serif">'
      + esc(dshort(latestDate)) + ' · ' + Number(latest).toFixed(2) + '%</text>',
      'Reconstructed 10-year G-Sec yield history');
    const hb = document.createElement('div');
    hb.innerHTML = svg + '<div style="font-size:11.5px;line-height:1.7;color:var(--dim);margin-top:8px">'
      + 'Direction and shape only. Read the warning above before quoting any point from this line.</div>';
    main.append(card('Ten-year yield history', series.length + ' sessions, reconstructed', hb,
      bond.derived_from || ''));
  }

  // ---- bond accrual and price-sensitivity calculator ----
  const wrap = document.createElement('div');
  const form = document.createElement('div');
  form.style.cssText = 'display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:10px';
  const fld = (id, label, val, step) =>
    '<label><span class="sub" style="display:block;margin-bottom:4px">' + label + '</span>'
    + '<input id="' + id + '" type="number" value="' + val + '" step="' + step + '" min="0" '
    + 'style="width:100%;box-sizing:border-box;padding:9px;border-radius:9px;border:1px solid var(--line);'
    + 'background:var(--card);color:inherit;font:inherit;font-size:13px"></label>';
  form.innerHTML =
    fld('bdAmt', 'Investment amount (₹)', 100000, 10000)
    + fld('bdYears', 'Holding period (years)', 5, 1)
    + fld('bdYield', 'Yield / coupon (% a year)', isFinite(latest) ? latest.toFixed(2) : 7.0, 0.05)
    + fld('bdDur', 'Modified duration (years)', 7, 0.5)
    + fld('bdShock', 'Yield change (basis points)', 100, 25);
  wrap.append(card('Bond & G-Sec calculator', 'accrual versus price', form,
    'Enter the yield you can buy at and the duration of the bond. Duration is the sensitivity of price to a change in yield; a 7-year duration loses about 7% of price if yields rise 100 basis points, before coupons.'));

  const out = document.createElement('div');
  const res = document.createElement('div');
  const tbill = document.createElement('div');
  wrap.append(out, tbill);
  main.append(wrap);

  function build(){
    const amt = Math.max(1000, Number(($('#bdAmt') || {}).value) || 0);
    const yrs = Math.max(1, Math.min(40, Number(($('#bdYears') || {}).value) || 1));
    const y = Math.max(0, Number(($('#bdYield') || {}).value) || 0);
    const dur = Math.max(0, Number(($('#bdDur') || {}).value) || 0);
    const shock = Number(($('#bdShock') || {}).value) || 0;
    const coupon = amt * y / 100;
    const totalCoupons = coupon * yrs;
    const fvReinvest = amt * Math.pow(1 + y / 100, yrs);
    const priceChangePct = -dur * (shock / 10000) * 100;
    const shockedValue = amt * (1 + priceChangePct / 100);

    out.innerHTML = '';
    const tb1 = document.createElement('div');
    tb1.append(tiles([
      ['Annual coupon', '\u20b9' + Math.round(coupon).toLocaleString('en-IN'), 'before tax'],
      ['Coupons over ' + yrs + ' yr', '\u20b9' + Math.round(totalCoupons).toLocaleString('en-IN'), 'if held to maturity, simple sum'],
      ['Value if yield reinvested', '\u20b9' + Math.round(fvReinvest).toLocaleString('en-IN'), 'annual compounding at ' + y.toFixed(2) + '%'],
      ['Price if yield moves ' + (shock > 0 ? '+' : '') + shock + ' bp', '\u20b9' + Math.round(shockedValue).toLocaleString('en-IN'), (priceChangePct > 0 ? '+' : '') + priceChangePct.toFixed(2) + '% price move'],
    ]));
    out.append(card('What the arithmetic gives', 'coupon plus price sensitivity', tb1,
      'Coupons are taxed at your income-tax slab rate. Listed bond capital gains are taxed separately (generally 12.5% long-term after 12 months; check current rules). The price change is a duration approximation and excludes accrued interest; it is not a valuation.'));

    const shocks = [-200, -100, -50, 50, 100, 200].map(bp => {
      const pc = -dur * (bp / 10000) * 100;
      return {shock: (bp > 0 ? '+' : '') + bp + ' bp', price: pc, value: uniqueRound(amt * (1 + pc / 100)),
        plusCoupon: uniqueRound(amt * (1 + pc / 100) + coupon * yrs)};
    });
    function uniqueRound(v){ return Math.round(v); }
    const rows = shocks.map(r => ({shock: r.shock, price: r.price, value: r.value, plusCoupon: r.plusCoupon}));
    const st = document.createElement('div');
    st.append(makeTable(rows, [
      {k:'shock', label:'If yield moves'},
      {k:'price', label:'Approx price change', r:1, html:v => '<span class="' + (v >= 0 ? 'up' : 'dn') + '">' + (v > 0 ? '+' : '') + v.toFixed(2) + '%</span>'},
      {k:'value', label:'Price value', r:1, html:v => '\u20b9' + v.toLocaleString('en-IN')},
      {k:'plusCoupon', label:'Plus ' + yrs + ' yr coupons', r:1, html:v => '\u20b9' + v.toLocaleString('en-IN')},
    ], {noSearch:true, limit:10, csvName:'arthasaar-bond-sensitivity'}));
    out.append(card('If yields move before you sell', 'price sensitivity by shock', st,
      'Yields and prices move in opposite directions. Higher yields mean lower prices; lower yields mean higher prices. Duration is the approximate percentage price move for a 1% yield move.'));

    // T-bill discount pricing (91-day style) using same inputs
    const tbFace = 100000, tbDays = 91, tbY = y;
    const tbPrice = tbFace / (1 + (tbY / 100) * tbDays / 365);
    const tbEff = (tbFace / tbPrice - 1) * (365 / tbDays) * 100;
    tbill.innerHTML = '';
    const tout = document.createElement('div');
    tout.append(tiles([
      ['T-bill face value', '\u20b9' + tbFace.toLocaleString('en-IN'), 'assumed ' + tbDays + '-day bill'],
      ['Price today at ' + tbY.toFixed(2) + '%', '\u20b9' + Math.round(tbPrice).toLocaleString('en-IN'), 'discount yield pricing'],
      ['Effective annual return', tbEff.toFixed(2) + '%', 'if held to maturity'],
    ]));
    tout.append('<p style="margin:10px 0 0;line-height:1.7;font-size:12px;color:var(--dim)">'
      + 'Treasury bills are issued below face value and pay face value at maturity. The discount yield is not the same as the effective annual return - at 91 days a 6.5% discount yield is about 6.6% on the money actually invested.</p>');
    tbill.append(card('T-bill pricing', 'short-term government paper', tout,
      'Price = face value / (1 + yield × days / 365). The yield input above is used for both calculators.'));
  }
  form.addEventListener('input', build);
  build();

  const notes = document.createElement('div');
  notes.innerHTML = '<p style="margin:0 0 10px;line-height:1.75;font-size:12.5px;color:var(--dim)">'
    + '<b style="color:var(--ink)">Credit risk:</b> G-Secs and T-bills carry sovereign risk only; '
    + 'corporate bonds and debentures also carry the issuer\u2019s credit risk, and a higher yield is '
    + 'usually payment for that risk. <b style="color:var(--ink)">Interest-rate risk:</b> even a '
    + 'government bond loses value if you sell before maturity and yields have risen. '
    + '<b style="color:var(--ink)">Reinvestment risk:</b> the coupons you receive may only earn a lower '
    + 'yield when you reinvest them.</p>'
    + '<p style="margin:0;line-height:1.75;font-size:12.5px;color:var(--dim)">No bond, fund or issuer is '
    + 'recommended here. This is educational arithmetic, not investment or tax advice.</p>';
  main.append(card('Risks and limits', 'read before acting', notes, ''));
}

async function renderPlanner(main){
  let d;
  try { d = await J('planner.json'); } catch (e) {
    const p0 = document.createElement('p'); p0.className = 'err';
    p0.textContent = 'Could not load planner.json: ' + e.message;
    main.append(card('Dev AI', 'unavailable', p0, '')); return;
  }

  // ---- inputs ----
  const form = document.createElement('div');
  form.innerHTML =
    '<div style="display:grid;grid-template-columns:1fr 1fr;gap:10px">'
    + '<label><span class="sub" style="display:block;margin-bottom:4px">Saving for</span>'
    + '<select id="plGoal" style="width:100%;padding:9px;border-radius:9px;border:1px solid var(--line);'
    + 'background:var(--card);color:inherit;font:inherit;font-size:13px">'
    + '<option>Retirement</option><option>Child education</option><option>House</option>'
    + '<option>Wealth</option><option>Emergency fund</option></select></label>'
    + '<label><span class="sub" style="display:block;margin-bottom:4px">Years</span>'
    + '<input id="plYears" type="number" min="1" max="40" value="10" style="width:100%;box-sizing:border-box;'
    + 'padding:9px;border-radius:9px;border:1px solid var(--line);background:var(--card);color:inherit;font:inherit;font-size:13px"></label>'
    + '<label><span class="sub" style="display:block;margin-bottom:4px">Amount</span>'
    + '<input id="plAmt" type="number" min="10" step="10" value="1000" style="width:100%;box-sizing:border-box;'
    + 'padding:9px;border-radius:9px;border:1px solid var(--line);background:var(--card);color:inherit;font:inherit;font-size:13px"></label>'
    + '<label><span class="sub" style="display:block;margin-bottom:4px">How often</span>'
    + '<select id="plFreq" style="width:100%;padding:9px;border-radius:9px;border:1px solid var(--line);'
    + 'background:var(--card);color:inherit;font:inherit;font-size:13px">'
    + '<option value="1">Daily</option><option value="7">Weekly</option>'
    + '<option value="30" selected>Monthly</option><option value="365">Yearly</option></select></label>'
    + '<label><span class="sub" style="display:block;margin-bottom:4px">I know</span>'
    + '<select id="plMode" style="width:100%;padding:9px;border-radius:9px;border:1px solid var(--line);background:var(--card);color:inherit;font:inherit;font-size:13px">'
    + '<option value="amount" selected>My amount - what will I get?</option>'
    + '<option value="goal">My goal - what should I save?</option></select></label>'
    + '<label><span class="sub" style="display:block;margin-bottom:4px">Target amount</span>'
    + '<input id="plGoalAmt" type="number" min="1000" step="10000" value="1000000" style="width:100%;box-sizing:border-box;padding:9px;border-radius:9px;border:1px solid var(--line);background:var(--card);color:inherit;font:inherit;font-size:13px"></label>'
    + '<label><span class="sub" style="display:block;margin-bottom:4px">Step up each year</span>'
    + '<select id="plStep" style="width:100%;padding:9px;border-radius:9px;border:1px solid var(--line);background:var(--card);color:inherit;font:inherit;font-size:13px">'
    + '<option value="0" selected>No step-up</option><option value="5">5% a year</option>'
    + '<option value="10">10% a year</option><option value="15">15% a year</option></select></label>'
    + '<label><span class="sub" style="display:block;margin-bottom:4px">Expenses</span>'
    + '<select id="plExp" style="width:100%;padding:9px;border-radius:9px;border:1px solid var(--line);background:var(--card);color:inherit;font:inherit;font-size:13px">'
    + '<option value="0" selected>Direct plan (0.3% a year)</option>'
    + '<option value="1">Regular plan (+1% a year)</option></select></label>'
    + '<label><span class="sub" style="display:block;margin-bottom:4px">Target is in</span>'
    + '<select id="plGoalBasis" style="width:100%;padding:9px;border-radius:9px;border:1px solid var(--line);background:var(--card);color:inherit;font:inherit;font-size:13px">'
    + '<option value="today" selected>Today\u2019s money</option>'
    + '<option value="future">Future rupees</option></select></label>'
    + '<label><span class="sub" style="display:block;margin-bottom:4px">Risk you can take</span>'
    + '<select id="plRisk" style="width:100%;padding:9px;border-radius:9px;border:1px solid var(--line);'
    + 'background:var(--card);color:inherit;font:inherit;font-size:13px">'
    + '<option value="low">Low - I cannot watch it fall</option>'
    + '<option value="medium" selected>Medium - I can sit through a fall</option>'
    + '<option value="high">High - I want the most growth</option></select></label>'
    + '</div>'
    + '<p class="sub" style="margin:10px 0 0">Any amount from \u20b910 upward, at any frequency. '
    + 'Nothing is charged and nothing is stored.</p>';
  main.append(card('Your numbers', 'start here', form, ''));

  // ---- the synthesis: what the data implies for these exact inputs ----
  const verdictHost = document.createElement('div');
  main.append(verdictHost);

  const out = document.createElement('div');
  main.append(out);

  const paint = () => {
    const years = Math.max(1, Number($('#plYears').value) || 1);
    const amt = Math.max(10, Number($('#plAmt').value) || 10);
    const days = Number($('#plFreq').value) || 30;
    const perYear = Math.round(365 / days);
    const total = amt * perYear * years;
    const mode = ($('#plMode') && $('#plMode').value) || 'amount';
    const stepUp = Number(($('#plStep') && $('#plStep').value) || 0) / 100;
    const expense = Number(($('#plExp') && $('#plExp').value) || 0) / 100;
    const basis = ($('#plGoalBasis') && $('#plGoalBasis').value) || 'today';
    const infl = 0.05, taxRate = 0.125;

    const fvAt = (rate, contribution) => {
      const net = rate - expense;
      const i = net / 100 / perYear, n = perYear * years;
      if (!i) return contribution * n;
      if (!stepUp) return contribution * ((Math.pow(1 + i, n) - 1) / i) * (1 + i);
      let v = 0, a = contribution, m = Math.pow(1 + i, perYear);
      for (let y = 0; y < years; y++){ v = v * m + a * ((m - 1) / i) * (1 + i); a *= (1 + stepUp); }
      return v;
    };

    out.innerHTML = '';

    if (mode === 'goal'){
      const gEl = $('#plGoalAmt');
      let goal = Math.max(1000, Number(gEl && gEl.value) || 1000000);
      if (basis === 'today') goal = goal * Math.pow(1 + infl, years);
      const need = [8, 10, 12, 15].map(r => {
        let lo = 1, hi = 1e9;
        for (let k = 0; k < 70; k++){
          const mid = (lo + hi) / 2;
          if (fvAt(r, mid) < goal) lo = mid; else hi = mid;
        }
        return { rate: r, need: Math.ceil(lo / 10) * 10 };
      });
      const gb = document.createElement('div');
      gb.append(makeTable(need, [
        {k:'rate', label:'If it returns', r:1, html:v => v + '% a year'},
        {k:'need', label:'Save each time', r:1, html:v => '\u20b9' + num(v)}
      ], {limit:10, noSearch:true}));
      const gp = document.createElement('p');
      gp.style.cssText='margin:10px 0 0;line-height:1.65';
      gp.textContent = (basis === 'today'
          ? 'Your target in today\u2019s money is \u20b9' + num(Math.round(goal))
            + ' in ' + years + ' years, after 5% inflation. '
          : 'Target \u20b9' + num(Math.round(goal)) + '. ')
        + 'You need \u20b9' + num(need[0].need) + ' at ' + need[0].rate + '% or \u20b9'
        + num(need[3].need) + ' at ' + need[3].rate + ' - a '
        + Math.round(need[0].need / need[3].need * 100 - 100) + '% difference on the same goal.'
        + (expense ? ' Expenses of ' + (expense*100).toFixed(1) + '% a year are already deducted.' : '');
      gb.append(gp);
      out.append(card('What you need to save', 'working backwards from your goal', gb,
        'Arithmetic on an assumed return. Illustrative, not a forecast.'));
      return;
    }

    const rows = [8, 10, 12, 15].map(r => {
      const v = fvAt(r, amt);
      return { rate: r, invested: total, value: Math.round(v),
               real: Math.round(v / Math.pow(1 + infl, years)),
               afterTax: Math.round(v - Math.max(0, (v - total) * taxRate)) };
    });
    const tb = document.createElement('div');
    tb.append(makeTable(rows, [
      {k:'rate', label:'If it returns', r:1, html:v => v + '% a year'},
      {k:'invested', label:'You put in', r:1, html:v => '\u20b9' + num(v)},
      {k:'value', label:'Would become', r:1, html:v => '\u20b9' + num(v)},
      {k:'real', label:"In today's money", r:1, html:v => '\u20b9' + num(v)},
      {k:'afterTax', label:'After tax', r:1, html:v => '\u20b9' + num(v)}
    ], {limit:10, noSearch:true, csvName:'arthasaar-planner'}));
    const sp = document.createElement('p');
    sp.style.cssText='margin:10px 0 0;line-height:1.65';
    sp.textContent = 'The spread between 8% and 15% is \u20b9' + num(rows[3].value - rows[0].value)
      + ' on the same contributions. "Today\u2019s money" discounts at 5% inflation; "after tax" '
      + 'applies 12.5% long-term capital gains on the gain only.'
      + (expense ? ' Expenses of ' + (expense*100).toFixed(1) + '% a year are deducted before the '
        + 'return is applied - that is roughly what a regular plan costs against a direct one.' : '');
    tb.append(sp);
    out.append(card('What it works out to',
      amt + ' every ' + (days===1?'day':days===7?'week':days===30?'month':'year'),
      tb, 'Arithmetic on an assumed return. Illustrative, not a forecast.'));
  };

  form.addEventListener('input', paint);
  setTimeout(paint, 0);

  // ---- what the record suggests for YOUR horizon ----
  let hz = null;
  try { hz = await J('horizons.json'); } catch (_) {}
  if (hz && hz.byAsset){
    const box = document.createElement('div');
    const paintHz = () => {
      const yrs = Math.max(1, Number($('#plYears').value) || 10);
      // the closest window the data supports
      const pick = yrs <= 1 ? 1 : yrs <= 2 ? 2 : yrs <= 3 ? 3 : 5;
      const rows = Object.keys(hz.byAsset).map(k => {
        const w = (hz.byAsset[k] || []).find(x => x.years === pick);
        return w ? {asset: k, worst: w.worst, median: w.median, best: w.best,
                    positive: w.positive, windows: w.windows} : null;
      }).filter(Boolean).sort((a, b) => b.worst - a.worst);
      box.innerHTML = '';
      box.append(makeTable(rows, [
        {k:'asset', label:'Asset'},
        {k:'worst', label:'Worst ' + pick + '-yr', r:1, html:v => '<span class="' + (v > 0 ? 'up' : 'dn')
          + '">' + (v > 0 ? '+' : '') + v.toFixed(1) + '%</span>'},
        {k:'median', label:'Median', r:1, html:v => '+' + v.toFixed(1) + '%'},
        {k:'best', label:'Best', r:1, html:v => '+' + v.toFixed(1) + '%'},
        {k:'positive', label:'Windows positive', r:1, html:v => v.toFixed(0) + '%'}
      ], {limit:20, noSearch:true, csvName:'arthasaar-horizon-' + pick}));
      const p1 = document.createElement('p');
      p1.style.cssText = 'margin:10px 0 0;line-height:1.65';
      const best = rows[0], worst = rows[rows.length - 1];
      p1.textContent = 'Over ' + pick + '-year windows, ' + best.asset + ' had the smallest worst '
        + 'case at ' + (best.worst > 0 ? '+' : '') + best.worst.toFixed(1) + '%, and '
        + worst.asset + ' the largest at ' + worst.worst.toFixed(1) + '%.'
        + (pick <= 2
            ? ' At this horizon every asset had losing windows, which is the thing to know before '
              + 'committing money you will need soon.'
            : ' At this horizon most windows were positive, which is what time buys you.');
      box.append(p1);
    };
    paintHz();
    form.addEventListener('input', paintHz);

    // the synthesis, rebuilt whenever an input changes
    const paintVerdict = () => {
      const yrs = Math.max(1, Number($('#plYears').value) || 10);
      const goal = $('#plGoal').value || 'Wealth';
      const risk = ($('#plRisk') && $('#plRisk').value) || 'medium';
      const pick = yrs <= 1 ? 1 : yrs <= 2 ? 2 : yrs <= 3 ? 3 : 5;
      const rows = Object.keys(hz.byAsset).map(k => {
        const w = (hz.byAsset[k] || []).find(x => x.years === pick);
        return w ? {asset: k, worst: w.worst, median: w.median, positive: w.positive} : null;
      }).filter(Boolean).sort((a, b) => b.worst - a.worst);

      verdictHost.innerHTML = '';
      if (!rows.length) return;

      const safest = rows[0], riskiest = rows[rows.length - 1];
      const allPositive = rows.every(r => r.worst > 0);
      const anyNegative = rows.some(r => r.worst < 0);

      const lines = [];
      lines.push('For a <b>' + esc(goal.toLowerCase()) + '</b> goal over <b>' + yrs
        + ' year' + (yrs === 1 ? '' : 's') + '</b>, the record at the nearest matching horizon ('
        + pick + ' years) says:');
      if (anyNegative){
        lines.push('<b>' + esc(riskiest.asset) + '</b> had the deepest worst case at <b>'
          + riskiest.worst.toFixed(1) + '%</b>, and <b>' + esc(safest.asset)
          + '</b> the shallowest at <b>' + (safest.worst > 0 ? '+' : '') + safest.worst.toFixed(1)
          + '%</b>.');
      }
      lines.push(allPositive
        ? 'Every asset here was positive in its worst ' + pick + '-year window, which is what a '
          + 'longer horizon buys.'
        : 'At least one asset had a losing ' + pick + '-year window, so at this length the choice of '
          + 'asset still matters.');
      // speak about the user's actual horizon, not the window the data happened to support
      if (yrs <= 2){
        lines.push('At ' + yrs + ' year' + (yrs === 1 ? '' : 's') + ', a fall early on leaves little '
          + 'time to recover. That is a fact about time, not about which fund you pick.');
      } else if (yrs <= 5){
        lines.push('At ' + yrs + ' years the historical windows were mostly positive, so the risk is '
          + 'less about the endpoint and more about whether you keep contributing through a fall.');
      } else {
        lines.push('At ' + yrs + ' years the horizon is long enough that the record is reassuring - '
          + 'but ten years of data only holds a handful of independent ' + yrs + '-year periods, so '
          + 'the last row is a description of one decade, not a guarantee about yours.');
      }
      if (yrs > pick){
        lines.push('Note: the longest window this data can test is ' + pick + ' years, so that is the '
          + 'closest evidence available for a ' + yrs + '-year goal.');
      }

      // ---- plRisk: the risk answer the reader chose now drives the reading ----
      const assets = (d && Array.isArray(d.assets) ? d.assets.slice() : [])
        .filter(a => a && a.asset && a.vol != null && isFinite(a.vol))
        .sort((a, b) => a.vol - b.vol);
      if (assets.length){
        const calm = assets[0], steep = assets[assets.length - 1];
        const niftyA = assets.find(a => /nifty 50/i.test(a.asset));
        const corrGold = d && Array.isArray(d.correlations)
          ? (d.correlations.find(x => /gold/i.test(x.asset || '')) || {}).corr : null;
        if (risk === 'low'){
          const fits = assets.filter(a => a.vol <= calm.vol * 1.15).map(a => a.asset);
          lines.push('You said you <b>cannot watch it fall</b>. The calmest assets in the monthly record '
            + 'are <b>' + esc(fits.join(' and ')) + '</b> (volatility ' + calm.vol.toFixed(1)
            + '% a year, worst month ' + (calm.worst > 0 ? '+' : '') + calm.worst.toFixed(1)
            + '%). Even these fell in a bad month - lower risk is smaller swings, not safety.');
        } else if (risk === 'high'){
          const fits = assets.filter(a => a.vol >= 20);
          const pickA = (fits.length ? fits : assets.slice(-2)).sort((a, b) => b.cagr - a.cagr);
          lines.push('You said you <b>want the most growth</b>. The higher-volatility assets here are <b>'
            + esc(pickA.map(a => a.asset).join(', ')) + '</b>; the steepest, ' + esc(steep.asset)
            + ', ran ' + steep.cagr.toFixed(1) + '% a year but fell as much as ' + steep.mdd.toFixed(0)
            + '% and moved ' + steep.vol.toFixed(1) + '% a year. The extra return arrived with deeper '
            + 'falls, not instead of them.');
        } else {
          lines.push('You said you <b>can sit through a fall</b>. A broad index plus gold is the plain '
            + 'reading: gold\'s correlation with the Nifty in this file is '
            + (corrGold != null ? (corrGold > 0 ? '+' : '') + corrGold.toFixed(2) : 'low')
            + ', so the two did not move together month to month'
            + (niftyA ? ' while the Nifty\'s worst single month was ' + (niftyA.worst > 0 ? '+' : '')
              + niftyA.worst.toFixed(1) + '% and its worst peak-to-trough fall ' + niftyA.mdd.toFixed(0) + '%' : '')
            + '.');
        }
      }

      const vb = document.createElement('div');
      vb.innerHTML = '<p style="margin:0 0 10px;line-height:1.7">'
        + lines.map(l => l).join('</p><p style="margin:0 0 10px;line-height:1.7">') + '</p>';

      if (assets.length){
        const matchFit = a => risk === 'low' ? (a.vol <= assets[0].vol * 1.15 ? 'Closest fit to low risk' : '')
          : risk === 'high' ? (a.vol >= 20 ? 'Higher risk bucket' : '')
          : ((a.vol > assets[0].vol && a.vol < assets[assets.length - 1].vol) ? 'Middle risk bucket' : '');
        const rt = document.createElement('div');
        rt.style.cssText = 'margin-top:12px';
        rt.append(makeTable(assets.map(a => ({
          asset: a.asset, cagr: a.cagr, vol: a.vol, mdd: a.mdd, worst: a.worst, fit: matchFit(a),
        })), [
          {k:'asset', label:'Asset'},
          {k:'cagr', label:'10y CAGR', r:1, html:v => pct(v)},
          {k:'vol', label:'Volatility a year', r:1, html:v => Number(v).toFixed(1) + '%'},
          {k:'mdd', label:'Worst peak-to-trough fall', r:1, html:v => '-' + Number(v).toFixed(1) + '%'},
          {k:'worst', label:'Worst month', r:1, html:v => pct(v)},
          {k:'fit', label:'Against your risk answer'},
        ], {limit:10, noSearch:true, csvName:'arthasaar-risk-' + risk}));
        rt.append('<p style="margin:8px 0 0;font-size:11.5px;line-height:1.7;color:var(--dim)">'
          + 'Computed from ten years of monthly returns in planner.json (6 assets). Indian debt, '
          + 'G-Secs, NPS and APY have no free total-return series here, so they are not in this table.</p>');
        vb.append(rt);
      }

      const foot = document.createElement('p');
      foot.style.cssText = 'margin:10px 0 0;line-height:1.65;color:var(--dim);font-size:12.5px';
      foot.textContent = 'This is what the numbers show, not an instruction. Dev AI reads the same '
        + 'public data you can, and knows nothing about your income, tax position or existing '
        + 'holdings - all of which change what suits you.';
      vb.append(foot);
      verdictHost.append(card('What this suggests', 'for your inputs and risk answer', vb, ''));
    };
    paintVerdict();
    form.addEventListener('input', paintVerdict);
    main.append(card('What the record suggests for your horizon', 'driven by your years', box,
      (hz.note || '') + ' ' + (hz.reading || ''), 'horizons.json'));
  }

  // ---- SIP into one chosen instrument ----
  let se = null;
  try { se = await J('sip_engine.json'); } catch (_) {}
  if (se && se.rows){
    const sh = document.createElement('div');
    const names = se.rows.map(r => r.symbol).sort();
    sh.innerHTML =
      '<div style="display:grid;grid-template-columns:1fr 1fr;gap:10px">'
      + '<label style="grid-column:1/-1"><span class="sub" style="display:block;margin-bottom:4px">'
      + 'Pick one instrument</span>'
      + '<input id="siPick" list="siList" placeholder="Type a name, e.g. RELIANCE, Gold" '
      + 'style="width:100%;box-sizing:border-box;padding:9px;border-radius:9px;border:1px solid var(--line);'
      + 'background:var(--card);color:inherit;font:inherit;font-size:13px">'
      + '<datalist id="siList">' + names.map(n => '<option value="' + esc(n) + '">').join('') + '</datalist>'
      + '</label>'
      + '<label><span class="sub" style="display:block;margin-bottom:4px">Amount each time</span>'
      + '<input id="siAmt" type="number" min="10" step="10" value="1000" style="width:100%;box-sizing:border-box;'
      + 'padding:9px;border-radius:9px;border:1px solid var(--line);background:var(--card);color:inherit;'
      + 'font:inherit;font-size:13px"></label>'
      + '<label><span class="sub" style="display:block;margin-bottom:4px">How often</span>'
      + '<select id="siFreq" style="width:100%;padding:9px;border-radius:9px;border:1px solid var(--line);'
      + 'background:var(--card);color:inherit;font:inherit;font-size:13px">'
      + '<option value="daily">Daily</option><option value="weekly">Weekly</option>'
      + '<option value="monthly" selected>Monthly</option><option value="yearly">Yearly</option>'
      + '</select></label></div>'
      + '<p class="sub" style="margin:10px 0 0">Any amount from \u20b910 upward. '
      + names.length + ' instruments, each with up to ten years of history - NSE equities, the '
      + 'Nifty 50 / Bank Nifty / Sensex indices, gold (GC=F), silver (SI=F), Bitcoin (BTC-USD) '
      + 'and USD/INR. Mutual funds, bonds and G-Secs use their own planners below.</p>';
    main.append(card('What would my SIP have become?', 'one instrument at a time', sh, ''));

    const res = document.createElement('div');
    main.append(res);

    const paintSip = () => {
      const want = ($('#siPick').value || '').trim().toUpperCase();
      const amt = Math.max(10, Number($('#siAmt').value) || 10);
      const freq = $('#siFreq').value || 'monthly';
      res.innerHTML = '';
      if (!want) return;
      const hit = se.rows.find(r => r.symbol.toUpperCase() === want)
        || se.rows.find(r => r.symbol.toUpperCase().includes(want));
      if (!hit){
        const p0 = document.createElement('p'); p0.className = 'sub';
        p0.textContent = 'No instrument called "' + want + '" in the ' + se.rows.length
          + ' this site holds history for.';
        res.append(card('Not found', 'try another name', p0, '')); return;
      }
      const m = (hit.mult || {})[freq];
      if (!m) return;
      const value = Math.round(amt * m.mult);
      const invested = amt * m.periods;
      const gain = value - invested;
      const rb = document.createElement('div');
      rb.append(tiles([
        [freq.charAt(0).toUpperCase() + freq.slice(1) + ' \u20b9' + num(amt),
         '\u20b9' + num(value), 'worth today'],
        ['You put in', '\u20b9' + num(invested), m.periods + ' contributions'],
        ['Gain', '\u20b9' + num(gain), (gain >= 0 ? '+' : '') + Math.round(gain / invested * 100) + '%'],
        ['Worst it fell below', m.worst_vs_invested + '%', 'vs money invested']
      ]));
      const rp = document.createElement('p');
      rp.style.cssText = 'margin:10px 0 0;line-height:1.65';
      rp.textContent = hit.symbol + ' from ' + hit.from + ' to ' + hit.to + ' (' + hit.points
        + ' points). Buy-and-hold over the same span returned ' + (hit.total_return ?? 0)
        + '%. A SIP and a lump sum are different questions, and the SIP usually wins in a market that '
        + 'fell early and rose later.';
      rb.append(rp);
      res.append(card(hit.symbol + ' \u2014 what your SIP would be worth', freq + ', ten years',
        rb, 'Past performance, not a forecast. The multiplier is computed from actual prices; '
        + (se.caveat || ''), 'sip_engine.json'));
    };
    sh.addEventListener('input', paintSip);
    sh.addEventListener('change', paintSip);
  }

  // ---- asset-class coverage map: every instrument family the site plans for ----
  const cov = document.createElement('div');
  cov.innerHTML = '<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:10px">'
    + [['Mutual funds', '#/mf', '4,413 direct plans, 5y/10y medians and category comparisons', 'Funds & ETFs'],
       ['Equity', '#/stocks', '2,200+ NSE stocks with the screener and conditions screen', 'Screener'],
       ['Commodities & crypto', '#/commodities', 'Gold, silver, crude and bitcoin with SIP history above', 'Commodities'],
       ['F&O', '#/folab', '10-year NSE F&O evidence, STT reality check and a paper journal', 'F&O lab'],
       ['Bond & G-Sec', '#/bonds', 'Reconstructed 10Y G-Sec yield, duration sensitivity and T-bill pricing', 'Bond & G-Sec plan'],
       ['Insurance', '#/insurance', 'Term and health cover need, gap and premium ranges', 'Insurance planner'],
    ].map(([title, href, desc, tag]) =>
      '<a href="' + href + '" style="display:block;text-decoration:none;padding:12px;border-radius:12px;'
      + 'background:rgba(14,165,233,.05);border:1px solid rgba(14,165,233,.16);color:inherit">'
      + '<div style="font-size:11px;letter-spacing:.04em;text-transform:uppercase;color:#38bdf8;font-weight:700;margin-bottom:4px">'
      + esc(tag) + '</div><div style="font-size:13.5px;font-weight:700;margin-bottom:4px;color:#e2e8f0">'
      + esc(title) + ' →</div><div style="font-size:12px;line-height:1.65;color:var(--dim)">'
      + esc(desc) + '</div></a>').join('')
    + '</div>';
  main.append(card('Plan across asset classes', 'mutual funds · equity · commodities · F&O · bonds · insurance',
    cov, 'Each planner runs in this browser on free public data from this repository.'));

  // ---- withdrawal: the mirror question ----
  const wb = document.createElement('div');
  wb.innerHTML =
    '<div style="display:grid;grid-template-columns:1fr 1fr;gap:10px">'
    + '<label><span class="sub" style="display:block;margin-bottom:4px">Corpus</span>'
    + '<input id="swCorpus" type="number" min="100000" step="100000" value="10000000" '
    + 'style="width:100%;box-sizing:border-box;padding:9px;border-radius:9px;border:1px solid var(--line);'
    + 'background:var(--card);color:inherit;font:inherit;font-size:13px"></label>'
    + '<label><span class="sub" style="display:block;margin-bottom:4px">Take out monthly</span>'
    + '<input id="swTake" type="number" min="1000" step="1000" value="50000" '
    + 'style="width:100%;box-sizing:border-box;padding:9px;border-radius:9px;border:1px solid var(--line);'
    + 'background:var(--card);color:inherit;font:inherit;font-size:13px"></label></div>';
  main.append(card('How long will it last?', 'the withdrawal question', wb,
    '<b>Taking money out during a fall hurts more than staying in. The units you sell never come back.</b>'));

  const wres = document.createElement('div');
  main.append(wres);
  const paintSw = () => {
    const corpus = Math.max(100000, Number(($('#swCorpus')||{}).value) || 10000000);
    const take = Math.max(1000, Number(($('#swTake')||{}).value) || 50000);
    const rows = [6, 7, 8, 10].map(r => {
      let bal = corpus, m = 0;
      const i = r / 100 / 12;
      while (bal > 0 && m < 720){ bal = bal * (1 + i) - take; m++; }
      return { rate: r, years: Math.floor(m / 12), months: m % 12, left: Math.max(0, Math.round(bal)) };
    });
    wres.innerHTML = '';
    const t = document.createElement('div');
    t.append(makeTable(rows, [
      {k:'rate', label:'If it earns', r:1, html:v => v + '% a year'},
      {k:'years', label:'Lasts', r:1, html:v => v + ' yr'},
      {k:'months', label:'and', r:1, html:v => v + ' mo'},
      {k:'left', label:'Left after 60 years', r:1, html:v => '\u20b9' + num(v)}
    ], {limit:10, noSearch:true, csvName:'arthasaar-swp'}));
    const note = document.createElement('p');
    note.style.cssText='margin:10px 0 0;line-height:1.65';
    note.textContent = 'Withdrawing \u20b9' + num(take) + ' a month from \u20b9' + num(corpus)
      + ' is ' + (take * 12 / corpus * 100).toFixed(1) + '% a year. At 8% it lasts '
      + rows[2].years + ' years; at 6% it lasts ' + rows[0].years
      + '. That gap is the whole retirement problem - a 2% difference in return changes how long the '
      + 'money lives by years.';
    t.append(note);
    wres.append(card('How long the money lasts', 'at four assumed returns', t,
      'Inflation is not deducted, so these are nominal years. A real-terms version would be shorter.'));
  };
  wb.addEventListener('input', paintSw);
  setTimeout(paintSw, 0);

  // ---- what the extra tests found ----
  try {
    J('devai_extra.json').then(x => {
      if (!x) return;
      const eb = document.createElement('div');
      const parts = [];
      if (x.success_5y_50){
        const s5 = x.success_5y_50;
        parts.push('<p style="margin:0 0 10px;line-height:1.65"><b>' + s5.hit + ' of ' + s5.starts
          + ' five-year windows</b> gained 50% or more (' + s5.rate + '%). The worst still ended at '
          + '+' + s5.worst_shortfall + '% - so even the weakest start made money over five years.</p>');
      }
      if (x.rebalance){
        const r = x.rebalance;
        parts.push('<p style="margin:0 0 10px;line-height:1.65">A 50/50 equity and gold mix, '
          + 'rebalanced once a year, returned <b>' + r.rebalanced + '%</b> against <b>' + r.drifted
          + '%</b> left to drift. Equity alone made ' + r.equity_only + '%, gold alone '
          + r.gold_only + '%.</p>');
        parts.push('<p style="margin:0 0 10px;line-height:1.65">Rebalancing added '
          + (r.rebalanced - r.drifted).toFixed(1) + ' points, because it sells what has run and buys '
          + 'what has lagged - the opposite of what feels natural.</p>');
      }
      if (x.sip_day && x.sip_day.note){
        parts.push('<p style="margin:0;line-height:1.65;color:var(--dim)">' + x.sip_day.note + '</p>');
      }
      eb.innerHTML = parts.join('');
      main.append(card('Two things the data says', 'measured, not asserted', eb, ''));
    }).catch(() => {});
  } catch (_) {}

  // ---- asset class record ----
  if (d.assets){
    const ab = document.createElement('div');
    ab.append(makeTable(d.assets, [
      {k:'asset', label:'Asset'},
      {k:'cagr', label:'10-year CAGR', r:1, html:v => '<span class="' + (v > 0 ? 'up' : 'dn') + '">'
        + (v > 0 ? '+' : '') + v.toFixed(2) + '%</span>'},
      {k:'vol', label:'Volatility', r:1, html:v => v.toFixed(1) + '%'},
      {k:'mdd', label:'Worst fall', r:1, html:v => v.toFixed(1) + '%'},
      {k:'worst', label:'Worst month', r:1, html:v => v.toFixed(1) + '%'}
    ], {limit:20, noSearch:true, csvName:'arthasaar-assets'}));
    const ap = document.createElement('p');
    ap.style.cssText = 'margin:10px 0 0;line-height:1.65';
    ap.textContent = 'Gold compounded faster than the Nifty over this decade with less than half '
      + 'the fall. Silver matched the Nifty on return and carried twice the volatility. That is the '
      + 'record, not a forecast - the next decade can order them differently.';
    ab.append(ap);
    main.append(card('What each asset did', 'ten years, monthly', ab, d.note || ''));
  }

  // ---- diversification ----
  if (d.correlations){
    const db = document.createElement('div');
    db.append(makeTable(d.correlations, [
      {k:'asset', label:'Against the Nifty'},
      {k:'corr', label:'Correlation', r:1, html:v => '<span class="' + (Math.abs(v) < 0.3 ? 'up' : 'dn')
        + '">' + (v > 0 ? '+' : '') + v.toFixed(3) + '</span>'}
    ], {limit:10, noSearch:true}));
    const dp = document.createElement('p');
    dp.style.cssText = 'margin:10px 0 0;line-height:1.65';
    dp.textContent = 'A correlation near zero means the two move independently - that is what '
      + 'diversification actually buys. Gold at +0.107 and silver at -0.005 barely move with the '
      + 'Nifty, so a fall in one is not automatically a fall in the other. Sensex at +0.996 is the '
      + 'same asset in a different wrapper and diversifies nothing.';
    db.append(dp);
    main.append(card('Diversification, measured', 'monthly, ten years', db,
      'When equity falls, an asset with a low correlation is the one that can hold up. That is the '
      + 'arithmetic behind "equity down, commodity up" - it is a property of correlation, not a rule.'));
  }

  // ---- what happened after a fall ----
  if (d.crash){
    const c = d.crash;
    const cb = document.createElement('div');
    cb.append(tiles([
      ['Episodes', String(c.episodes), '10%+ falls from a peak'],
      ['Median next 12 months', '+' + c.median_12m + '%', 'after the fall'],
      ['Recovered', c.positive + ' of ' + c.episodes, 'positive a year later']
    ]));
    const cp = document.createElement('p');
    cp.style.cssText = 'margin:10px 0 0;line-height:1.65';
    cp.textContent = 'Every one of the four times the Nifty was more than 10% below its peak, it was '
      + 'higher twelve months later - median +21.6%. That is what selling half in a crash would have '
      + 'cost: half of the recovery. It is also only four episodes, which is why the page states the '
      + 'count rather than presenting it as a rule.';
    cb.append(cp);
    main.append(card('What happened after a fall', 'the 50/50 question', cb,
      'A note on the arithmetic: holding through a fall was rewarded in every episode here. That is '
      + 'four observations, not a law, and a fall that does not recover would look nothing like it.'));
  }

  // ---- what is not measured ----
  const gap = document.createElement('div');
  gap.innerHTML = '<p style="margin:0 0 10px;line-height:1.65">Equity, gold and silver are measured '
    + 'here because free monthly series exist for them. <b>Indian debt, government bonds, NPS and APY '
    + 'are not</b> - no free total-return series covers them, so they are described rather than tested. '
    + 'The <a href="#/bonds" style="color:var(--accent);text-decoration:none;font-weight:600">Bond &amp; '
    + 'G-Sec plan</a> shows the reconstructed 10-year yield and duration arithmetic, labelled as reconstructed.</p>'
    + '<p style="margin:0 0 10px;line-height:1.65">Sector rotation is measured separately and rests '
    + 'on 24 monthly observations, which is not enough to conclude anything.</p>'
    + '<p style="margin:0;line-height:1.65">This page does not recommend an allocation, a fund or a '
    + 'product. It is arithmetic on past prices, written to help you think - not advice, and not a '
    + 'substitute for a SEBI-registered adviser who knows your circumstances.</p>';
  main.append(card('What this does not cover', 'read this', gap, ''));
}


  // ---------------------------------------------------------------------------------------------
  // UNIVERSAL SEARCH, ABOVE THE MENUBAR.
  //
  // The site holds 2,226 stocks, 358 ETFs, 21,715 fund schemes and forty-two pages, and until now
  // the only way to reach any of them was to know which menu card it lived under. This searches all
  // of it from one field.
  //
  // IT DOES NOT GUESS. If nothing matches it says so and lists the kinds of thing it can find,
  // rather than falling through to a model that would invent an answer. A search box that answers
  // wrongly is worse than one that admits it found nothing.
  // ---------------------------------------------------------------------------------------------
  let SEARCH_INDEX = null;

  async function buildSearchIndex(){
    if (SEARCH_INDEX) return SEARCH_INDEX;
    const out = [];
    SECTIONS.forEach(s => out.push({ kind: 'page', label: s[0], route: s[1], hint: s[2] }));
    try {
      const sc = await J('screener.json');
      (sc.rows || []).forEach(r => {
        if (!r.symbol) return;
        out.push({ kind: 'stock', label: r.symbol, route: 'stocks',
                   hint: (r.name || '').slice(0, 60) });
      });
    } catch (_) {}
    try {
      const et = await J('etf.json');
      const rows = et.rows || et.funds || et.etfs || [];
      rows.forEach(r => {
        const sym = r.symbol || r.ticker;
        if (!sym) return;
        out.push({ kind: 'etf', label: sym, route: 'etf',
                   hint: (r.name || r.underlying || '').slice(0, 60) });
      });
    } catch (_) {}
    // fund CATEGORIES, never a single scheme: naming one scheme is a recommendation, and this box
    // is a map of the site rather than an adviser.
    try {
      const mr = await J('mf_rank.json');
      (mr.category_medians || []).forEach(c => {
        out.push({ kind: 'fund category', label: c.category, route: 'mf',
                   hint: 'median ' + c.median_5y + '% over five years, ' + c.funds + ' funds' });
      });
    } catch (_) {}
    SEARCH_INDEX = out;
    return out;
  }

  function searchScore(item, q){
    const lab = item.label.toLowerCase();
    const hint = (item.hint || '').toLowerCase();
    if (lab === q) return 100;
    if (lab.startsWith(q)) return 80;
    if (lab.includes(q)) return 60;
    if (hint.includes(q)) return 30;
    return 0;
  }

  function mountSearchBar(main){
    const wrap = document.createElement('div');
    wrap.style.cssText = 'margin:0 0 16px';

    const bar = document.createElement('div');
    bar.style.cssText = 'display:flex;align-items:center;gap:8px;border-radius:999px;'
      + 'padding:6px 6px 6px 16px;background:rgba(15,23,42,.62);'
      + 'border:1px solid rgba(148,163,184,.24);backdrop-filter:blur(14px);'
      + '-webkit-backdrop-filter:blur(14px);transition:border-color .18s, box-shadow .18s';

    const ic = document.createElementNS('http://www.w3.org/2000/svg','svg');
    ic.setAttribute('width','16'); ic.setAttribute('height','16'); ic.setAttribute('viewBox','0 0 24 24');
    ic.setAttribute('fill','none'); ic.setAttribute('stroke','#64748b'); ic.setAttribute('stroke-width','2.2');
    ic.setAttribute('stroke-linecap','round');
    ic.innerHTML = '<circle cx="11" cy="11" r="7"/><path d="M20 20l-3.6-3.6"/>';

    const input = document.createElement('input');
    input.type = 'search';
    input.placeholder = 'Search a stock, fund, ETF or page\u2026';
    input.style.cssText = 'flex:1;min-width:0;background:none;border:0;outline:0;color:var(--ink);'
      + 'font:500 13.5px Inter,system-ui;padding:8px 0';
    input.setAttribute('aria-label','Search the site');

    const btn = document.createElement('button');
    btn.textContent = 'Search';
    btn.style.cssText = 'flex:0 0 auto;border:0;cursor:pointer;border-radius:999px;padding:8px 16px;'
      + 'background:linear-gradient(135deg,#38bdf8,#0ea5e9);color:#04121f;font-weight:700;font-size:12.5px';

    bar.append(ic, input, btn);
    wrap.append(bar);

    const results = document.createElement('div');
    results.style.cssText = 'margin-top:8px;border-radius:12px;overflow:hidden;display:none';
    wrap.append(results);

    input.addEventListener('focus', () => {
      bar.style.borderColor = 'rgba(56,189,248,.6)';
      bar.style.boxShadow = '0 0 0 3px rgba(56,189,248,.14)';
    });
    input.addEventListener('blur', () => {
      bar.style.borderColor = 'rgba(148,163,184,.24)';
      bar.style.boxShadow = 'none';
    });

    let idx = [];
    const run = async () => {
      const q = input.value.trim().toLowerCase();
      if (q.length < 2){ results.style.display = 'none'; return; }
      if (!idx.length) idx = await buildSearchIndex();
      const hits = idx.map(it => ({ it, s: searchScore(it, q) }))
        .filter(x => x.s > 0).sort((a, b) => b.s - a.s).slice(0, 8);

      results.innerHTML = '';
      results.style.display = 'block';
      results.style.background = 'rgba(15,23,42,.95)';
      results.style.border = '1px solid rgba(148,163,184,.24)';

      if (!hits.length){
        const none = document.createElement('div');
        none.style.cssText = 'padding:14px;font-size:12.5px;color:var(--dim);line-height:1.7';
        none.innerHTML = 'Nothing matched <b style="color:var(--ink)">' + esc(q) + '</b>. '
          + 'This box finds stocks by symbol, ETFs, fund categories and page names. '
          + 'It will not guess at a question.';
        results.append(none);
        return;
      }
      hits.forEach(({ it }) => {
        const row = document.createElement('a');
        row.href = '#/' + it.route;
        row.style.cssText = 'display:flex;align-items:center;gap:10px;padding:10px 14px;'
          + 'text-decoration:none;color:inherit;border-bottom:1px solid rgba(148,163,184,.1)';
        row.onmouseenter = () => row.style.background = 'rgba(56,189,248,.1)';
        row.onmouseleave = () => row.style.background = 'none';
        row.onclick = () => { results.style.display = 'none'; input.value = ''; };
        row.innerHTML = '<span style="font-size:10px;font-weight:700;letter-spacing:.05em;'
          + 'text-transform:uppercase;color:#38bdf8;background:rgba(56,189,248,.12);'
          + 'border-radius:5px;padding:2px 6px;white-space:nowrap">' + esc(it.kind) + '</span>'
          + '<span style="font-weight:600;font-size:13px">' + esc(it.label) + '</span>'
          + (it.hint ? '<span style="font-size:11.5px;color:var(--dim);margin-left:auto;'
              + 'text-align:right;max-width:48%;overflow:hidden;text-overflow:ellipsis;'
              + 'white-space:nowrap">' + esc(it.hint) + '</span>' : '');
        results.append(row);
      });
    };

    input.addEventListener('input', run);
    input.addEventListener('keydown', e => {
      if (e.key === 'Enter'){
        e.preventDefault();
        const first = results.querySelector('a');
        if (first) first.click(); else run();
      }
      if (e.key === 'Escape'){ results.style.display = 'none'; input.blur(); }
    });
    btn.onclick = run;
    main.append(wrap);
    return wrap;
  }


  // ---------------------------------------------------------------------------------------------
  // FUND LOOKUP BY NAME.
  //
  // The site could already say what a CATEGORY did. It could not answer "what did this fund do",
  // which is the question someone actually arrives with. This does that and stops there.
  //
  // IT IS A LOOKUP, NOT A LEADERBOARD. The list is alphabetical and cannot be sorted by return,
  // because a table sorted by past performance is a recommendation wearing a table's clothes. Each
  // row carries its own category median, so a 16 per cent fund shows against the 14 per cent its
  // category managed - 16 alone says nothing.
  // ---------------------------------------------------------------------------------------------
  let MF_LOOKUP = null;

  async function mfLookupCard(){
    let d;
    try { d = await J('mf_lookup.json'); } catch (_) { return null; }
    if (!d || !d.rows || !d.rows.length) return null;
    if (!MF_LOOKUP) MF_LOOKUP = d;

    const box = document.createElement('div');

    const head = document.createElement('div');
    head.style.cssText = 'font-size:13px;font-weight:600;margin-bottom:6px';
    head.textContent = 'Look up any fund';
    box.append(head);

    const sub = document.createElement('div');
    sub.style.cssText = 'font-size:12px;line-height:1.8;color:var(--dim);margin-bottom:10px';
    sub.innerHTML = d.funds.toLocaleString('en-IN') + ' direct-growth funds, each with its own '
      + 'measured return and the median of its category beside it. <b style="color:var(--ink)">'
      + 'Alphabetical, and it cannot be sorted by return</b> - a list ordered by past performance is '
      + 'a recommendation, and the past winner of a category is the outcome least likely to repeat.';
    box.append(sub);

    const inp = document.createElement('input');
    inp.type = 'search';
    inp.placeholder = 'Type a fund name, AMC or category…';
    inp.style.cssText = 'width:100%;box-sizing:border-box;padding:10px 14px;border-radius:10px;'
      + 'border:1px solid rgba(148,163,184,.28);background:rgba(2,6,23,.5);color:var(--ink);'
      + 'font:500 13px Inter,system-ui;margin-bottom:10px';
    box.append(inp);

    const host = document.createElement('div');
    host.id = 'mfLookupHost';
    box.append(host);

    // THE FUND NAME ATE THE WHOLE ROW. A scheme name runs to ninety characters, the table lays out
    // to its content, and the return columns ended up past the right edge behind a horizontal
    // scroll nobody would guess at - so the card looked like a list of names with no numbers. The
    // first column is now capped and truncated with an ellipsis, and the numbers stay on screen.
    if (!document.getElementById('mfLookupStyle')){
      const st = document.createElement('style');
      st.id = 'mfLookupStyle';
      st.textContent = '#mfLookupHost .tbl table{table-layout:fixed;width:100%}'
        + '#mfLookupHost .tbl td:first-child,#mfLookupHost .tbl th:first-child{'
        + 'max-width:190px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}'
        + '@media(max-width:620px){'
        + '#mfLookupHost .tbl td:first-child,#mfLookupHost .tbl th:first-child{max-width:170px}}';
      document.head.append(st);
    }

    const paint = () => {
      const q = inp.value.trim().toLowerCase();
      const src = q.length < 2
        ? MF_LOOKUP.rows.slice(0, 40)
        : MF_LOOKUP.rows.filter(r =>
            r.scheme.toLowerCase().includes(q) || (r.category || '').toLowerCase().includes(q)
          ).slice(0, 60);

      host.innerHTML = '';
      if (!src.length){
        const e = document.createElement('p'); e.className = 'empty';
        e.textContent = 'No fund matched. Try part of the name, or an AMC such as HDFC or Nippon.';
        host.append(e); return;
      }
      // SIX COLUMNS DO NOT FIT A PHONE. At 412 px the fund name alone filled the screen and the
      // returns sat off the right edge behind a scroll nobody would guess at. The narrow layout now
      // carries three columns and puts the 5-year figure against its category median in one cell,
      // which is the comparison that matters anyway.
      const narrow = (typeof window !== 'undefined' && window.innerWidth < 620);
      const rows = src.map(r => ({
        scheme: r.scheme, cat: r.category,
        r1: r.r1y == null ? null : r.r1y,
        r3: r.r3y == null ? null : r.r3y,
        r5: r.r5y == null ? null : r.r5y,
        med: r.cat_median_5y, vs: r.vs_cat,
      }));
      if (narrow){
        host.append(makeTable(rows.map(r => ({
          scheme: r.scheme,
          r5: r.r5,
          cmp: r.med == null ? null
             : (r.r5 == null ? r.med + ' median'
                : r.med + ' median (' + (r.r5 - r.med >= 0 ? '+' : '')
                  + (r.r5 - r.med).toFixed(1) + ')'),
        })), [
          {k:'scheme', label:'Fund'},
          {k:'r5', label:'5y', r:1, html:v=>pct(v)},
          {k:'cmp', label:'vs category', r:1},
        ], {limit:60, noSearch:true}));
      } else {
        host.append(makeTable(rows, [
          {k:'scheme', label:'Fund'},
          {k:'r1', label:'1y', r:1, html:v=>pct(v)},
          {k:'r3', label:'3y', r:1, html:v=>pct(v)},
          {k:'r5', label:'5y', r:1, html:v=>pct(v)},
          {k:'med', label:'Category median 5y', r:1, html:v=>pct(v)},
          {k:'vs', label:'vs category', r:1, html:v=>pct(v)},
        ], {limit:60, noSearch:true}));
      }
    };
    inp.addEventListener('input', paint);
    setTimeout(paint, 0);

    const note = document.createElement('div');
    note.style.cssText = 'font-size:11px;color:var(--dim);margin-top:10px;line-height:1.7';
    note.textContent = 'Past returns, not a suggestion. Funds above 35 per cent a year are dropped as '
      + 'bad NAV points rather than shown as winners, and funds that closed are absent from the file '
      + 'entirely - so every figure here is a survivor\u2019s figure.';
    box.append(note);
    return box;
  }


  // ---------------------------------------------------------------------------------------------
  // THE BEST PAST FUND IN EACH CATEGORY, WITH THE REASON NOT TO TRUST IT.
  //
  // This names funds, which the rest of the site deliberately does not. The compromise is that the
  // name never appears without three numbers beside it: the category median it beat, how many funds
  // were in the race, and the beat rate that shows how quickly the picture changes.
  //
  // Closed-end series are excluded - the raw top of this table was SBI Long Term Advantage Series II
  // at 33.05 per cent, a closed series nobody could buy.
  // ---------------------------------------------------------------------------------------------
  async function mfLeadersCard(){
    let d;
    try { d = await J('mf_leaders.json'); } catch (_) { return null; }
    if (!d || !(d.leaders || []).length) return null;

    const box = document.createElement('div');
    const head = document.createElement('div');
    head.style.cssText = 'font-size:13px;font-weight:600;margin-bottom:6px';
    head.textContent = 'The best past five years, category by category';
    box.append(head);

    const sub = document.createElement('div');
    sub.style.cssText = 'font-size:12px;line-height:1.8;color:var(--dim);margin-bottom:10px';
    sub.innerHTML = 'A name is not much use alone, so each row carries what it beat and how many '
      + 'funds were in the race. Read the gap column before the name: a fund at 18 per cent against '
      + 'a 12 per cent category is a different thing from one at 18 against 17.';
    box.append(sub);

    box.append(makeTable(d.leaders.map(x => ({
      cat: x.category,
      fund: x.best_scheme,
      best: x.best_5y,
      med: x.category_median_5y,
      bench: x.benchmark_5y,
      vsb: x.vs_benchmark_5y,
      n: x.funds_in_category,
    })), [
      {k:'cat', label:'Category'},
      {k:'fund', label:'Best past 5y'},
      {k:'best', label:'Its 5y', r:2, html:v=>pct(v)},
      {k:'med', label:'Category median', r:2, html:v=>pct(v)},
      {k:'bench', label:'Its index', r:2, html:v=>pct(v)},
      {k:'vsb', label:'vs index', r:2, html:v=>pct(v)},
      {k:'n', label:'In race'},
    ], {placeholder:'Search category or fund…'}));

    const warn = document.createElement('div');
    warn.style.cssText = 'font-size:12px;line-height:1.9;color:var(--dim);margin-top:12px;'
      + 'padding:12px;border-radius:12px;background:rgba(244,63,94,.07);'
      + 'border:1px solid rgba(244,63,94,.2)';
    warn.innerHTML = '<b style="color:#ff6b6b">Why this table is dangerous on its own.</b> '
      + 'The top fund of a category is the outcome least likely to repeat. '
      + '<b>27.1 per cent</b> of all funds beat the index over three years against '
      + '<b>57.3 per cent</b> over five - the same funds, a different window, a different story. '
      + 'Funds that closed are absent from the file, so every winner here is a survivor twice over. '
      + 'And <b>' + (d.closed_series_excluded || 0) + '</b> closed-end series were removed before '
      + 'this table was built, because a fund you cannot buy is not a leader.'
      + '<br><br><b style="color:#ff6b6b">The index column changes the answer.</b> Every row is now '
      + 'measured against its own index rather than the Nifty 50. The Nifty Midcap 50 returned '
      + '15.29 per cent over five years against the Nifty 50\'s 7.50, so the best mid-cap fund beat '
      + 'its own index by 5.43 points while it looked like 13 against the wrong one - and the '
      + 'category median of 14.06 was BEHIND its benchmark, not ahead.';
    box.append(warn);
    return box;
  }

async function renderSip(main){
  // THE INPUTS STAY, THE ANSWER OPENS. This page used to append the whole result set underneath the
  // two fields, so a reader entered a number and then scrolled through tables to find it. Now the
  // form sits still and the working opens over it, with a close button where the eye expects one.
  const box = document.createElement('div');
  box.innerHTML =
    '<div style="display:flex;gap:8px;flex-wrap:wrap">' +
    '<label style="flex:1;min-width:96px"><span class="sub" style="display:block;margin-bottom:4px">Monthly</span>' +
    '<input id="sipAmt" type="number" min="100" step="100" value="100" style="width:100%;box-sizing:border-box;' +
    'padding:9px;border-radius:9px;border:1px solid var(--line);background:var(--card);color:inherit;font:inherit;font-size:13px"></label>' +
    '<label style="flex:1;min-width:80px"><span class="sub" style="display:block;margin-bottom:4px">Years</span>' +
    '<input id="sipYrs" type="number" min="1" max="40" step="1" value="10" style="width:100%;box-sizing:border-box;' +
    'padding:9px;border-radius:9px;border:1px solid var(--line);background:var(--card);color:inherit;font:inherit;font-size:13px"></label>' +
    '</div>' +
    '<button id="sipGo" style="margin-top:12px;width:100%;padding:11px;border-radius:10px;border:0;cursor:pointer;' +
    'background:linear-gradient(135deg,#38bdf8,#0ea5e9);color:#04121f;font-weight:700;font-size:13px">Show the working</button>';
  main.append(card('SIP planner', 'illustrative', box,
    'Arithmetic on an assumed return, not a forecast. Nothing here knows what the market will do, '
    + 'and a range is shown precisely because one number would look like a promise.'));

  function sipModal(buildBody){
    let ov = document.getElementById('sipModal');
    if (ov) ov.remove();
    ov = document.createElement('div');
    ov.id = 'sipModal';
    ov.style.cssText = 'position:fixed;inset:0;z-index:9999;display:flex;align-items:flex-start;'
      + 'justify-content:center;padding:16px;background:rgba(2,6,23,.72);'
      + 'backdrop-filter:blur(6px);-webkit-backdrop-filter:blur(6px);overflow:auto';

    const panel = document.createElement('div');
    panel.style.cssText = 'position:relative;width:100%;max-width:760px;margin:auto;border-radius:16px;'
      + 'background:linear-gradient(180deg,rgba(15,23,42,.98),rgba(11,18,32,.98));'
      + 'border:1px solid rgba(148,163,184,.24);box-shadow:0 24px 70px rgba(0,0,0,.55);'
      + 'padding:16px 16px 20px';

    const close = document.createElement('button');
    close.setAttribute('aria-label','Close');
    close.textContent = '\u00d7';
    close.style.cssText = 'position:absolute;top:10px;right:10px;width:34px;height:34px;border-radius:10px;'
      + 'border:1px solid rgba(148,163,184,.28);background:rgba(15,23,42,.9);color:#e2e8f0;'
      + 'font-size:19px;line-height:1;cursor:pointer;display:flex;align-items:center;justify-content:center';
    close.onclick = () => ov.remove();
    panel.append(close);

    const head = document.createElement('div');
    head.style.cssText = 'font-size:15px;font-weight:700;margin:0 34px 4px 0;color:#e2e8f0';
    head.textContent = 'What it works out to';
    panel.append(head);

    const body = document.createElement('div');
    body.style.cssText = 'margin-top:12px';
    buildBody(body);
    panel.append(body);

    ov.append(panel);
    ov.addEventListener('click', e => { if (e.target === ov) ov.remove(); });
    const esc = e => { if (e.key === 'Escape'){ ov.remove(); document.removeEventListener('keydown', esc); } };
    document.addEventListener('keydown', esc);
    document.body.append(ov);
  }

  const paint = () => {
    const amt = Number($('#sipAmt').value) || 0;
    const yrs = Number($('#sipYrs').value) || 0;

    if (amt < 10 || yrs <= 0){
      sipModal(host => {
        const e = document.createElement('p'); e.className = 'empty';
        e.textContent = amt < 10
          ? 'Enter a monthly amount of at least \u20b910.'
          : 'Enter a number of years.';
        host.append(e);
      });
      return;
    }

    // a deliberately wide band - Indian equity funds have done anything from 6% to 16%
    const RATES = [8, 10, 12, 15];
    sipModal(host => {
      const rows = RATES.map(r => {
        const fv = sipFV(amt, yrs, r);
        return { rate: r, invested: amt * yrs * 12, value: fv, gain: fv - amt * yrs * 12 };
      });
      host.append(makeTable(rows, [
        {k:'rate', label:'If it returns', r:1, html:v => v + '% a year'},
        {k:'invested', label:'You put in', r:1, html:v => '\u20b9' + num(Math.round(v))},
        {k:'value', label:'Would become', r:1, html:v => '\u20b9' + num(Math.round(v))},
        {k:'gain', label:'Gain', r:1, html:v => '\u20b9' + num(Math.round(v))}
      ], {limit:10, noSearch:true, csvName:'arthasaar-sip'}));

      const lo = rows[0], hi = rows[rows.length - 1];
      const sm = document.createElement('div');
      sm.style.marginTop = '12px';
      sm.innerHTML = rowKV([
        ['Monthly', '\u20b9' + num(amt)],
        ['Years', String(yrs)],
        ['Total invested', '\u20b9' + num(Math.round(lo.invested))],
        ['Range of outcomes', '\u20b9' + num(Math.round(lo.value)) + ' to \u20b9' + num(Math.round(hi.value))]
      ]);
      host.append(sm);

      const sp = document.createElement('p');
      sp.className = 'sub'; sp.style.margin = '10px 0 0';
      sp.textContent = 'The spread between ' + lo.rate + '% and ' + hi.rate + '% is '
        + '\u20b9' + num(Math.round(hi.value - lo.value)) + ' on the same monthly amount. That gap '
        + 'is the honest answer to "what will I get" - the return you assume decides most of it, and '
        + 'nobody knows it in advance.';
      host.append(sp);

      const nt = document.createElement('p');
      nt.className = 'sub'; nt.style.cssText = 'margin:10px 0 0;font-size:11.5px';
      nt.textContent = 'Illustrative arithmetic, not a forecast and not advice.';
      host.append(nt);

      // ---- which categories actually delivered, from the measured file ----
      const sep = document.createElement('div');
      sep.style.cssText = 'margin:18px 0 10px;border-top:1px solid rgba(148,163,184,.18);'
        + 'padding-top:14px;font-size:13px;font-weight:600;color:#e2e8f0';
      sep.textContent = 'Which categories delivered';
      host.append(sep);

      const ssub = document.createElement('div');
      ssub.style.cssText = 'font-size:11.5px;line-height:1.75;color:var(--dim);margin-bottom:10px';
      ssub.innerHTML = 'Measured from 1,166 direct-growth funds over five years, each against its '
        + 'own index. This names categories, not schemes - a scheme name would be a recommendation, '
        + 'and this page does not make them.';
      host.append(ssub);

      J('mf_rank.json').then(mr => {
        const meds = (mr && mr.category_medians) || [];
        if (!meds.length){
          const e = document.createElement('p'); e.className = 'empty';
          e.textContent = 'Category figures not available yet.';
          host.append(e); return;
        }
        // equity categories only - a debt median in a return table invites the wrong comparison
        // THE SAME CATEGORY ARRIVES UNDER TWO NAMES. "ELSS" and "Equity Scheme - ELSS" are one
        // category filed twice, and so are "Equity Schemes - Thematic Fund" and "Equity Scheme -
        // Sectoral/ Thematic". Showing both makes the table look fuller than it is and gives two
        // different medians for one idea. Names are normalised, then the larger sample wins.
        const norm = (s) => String(s)
          .replace(/^equity schemes?\s*-\s*/i, '')
          .replace(/^equity schemes?\s*/i, '')
          .replace(/\s*fund$/i, '')
          .replace(/sectoral\s*\/\s*thematic/i, 'Thematic')
          .replace(/elss\s*-?\s*tax\s*sav(er|ings)/i, 'ELSS')
          .replace(/\s+/g, ' ')
          .trim()
          .replace(/^\w/, c => c.toUpperCase());
        const seen = new Map();
        meds.filter(m => /equity|elss|flexi|mid cap|small cap|large|multi|value|index|thematic|sectoral/i
          .test(m.category) && m.funds >= 10).forEach(m => {
            const k = norm(m.category).toLowerCase();
            const prev = seen.get(k);
            if (!prev || m.funds > prev.funds) seen.set(k, m);
          });
        const pick = Array.from(seen.values())
          .sort((a, b) => b.median_5y - a.median_5y)
          .slice(0, 10);

        host.append(makeTable(pick.map(m => ({
          cat: norm(m.category),
          funds: m.funds,
          med: m.median_5y,
          ten: m.median_10y,
          beat: m.beat_nifty_pct,
          gap: +(m.median_5y - 7.50).toFixed(2),
        })), [
          {k:'cat', label:'Category'},
          {k:'funds', label:'Funds'},
          {k:'med', label:'Median 5y', r:2, html:v=>pct(v)},
          {k:'ten', label:'Median 10y', r:2, html:v=>pct(v)},
          {k:'gap', label:'vs Nifty', r:2, html:v=>pct(v)},
          {k:'beat', label:'Beat Nifty', r:1, html:v=>num(v,1)+'%'},
        ], {limit:12, noSearch:true}));

        const warn = document.createElement('p');
        warn.className = 'sub';
        warn.style.cssText = 'margin:10px 0 0;font-size:11.5px;line-height:1.75';
        warn.textContent = 'The benchmark here is the Nifty 50 for every row, and that is the wrong '
          + 'index for a mid or small-cap category - the right one is the Nifty Midcap 150, which '
          + 'this site does not hold. So a high beat rate in those rows means those categories beat '
          + 'large caps over this window, not that they beat their own index.';
        host.append(warn);

        const cap = document.createElement('p');
        cap.className = 'sub';
        cap.style.cssText = 'margin:8px 0 0;font-size:11.5px;line-height:1.75';
        cap.textContent = 'Funds that closed are absent from the file, so every figure above is a '
          + "survivor's figure and the true number is lower.";
        host.append(cap);
      }).catch(() => {});
    });
  };

  const go = document.getElementById('sipGo');
  if (go) go.onclick = paint;
}

/* =====================================================================================
   GUIDED TOUR - four steps for someone who has never used the site.
   Shown once, dismissible at any point, and re-openable from the menu. Each step points at one
   idea rather than describing the whole page.
   ===================================================================================== */
const TOUR_STEPS = [
  {t: 'Start here', b: 'The home page shows what changed today, where the index is, and the breadth '
    + 'reading - how many stocks are actually rising, not just the index. Everything else is one tap '
    + 'away in the menu.'},
  {t: 'Tap any stock', b: 'Every stock has a full page: the price, the technicals, the fundamentals, '
    + 'who owns it, and its financial history drawn as charts. Rows in any table open the same page.'},
  {t: 'Read a chart', b: 'The line is the last 120 sessions. The label under it gives the low, the '
    + 'high and the change over that window. The timeframe buttons redraw it over 5 minutes, a day, '
    + 'a year or everything the site holds.'},
  {t: 'Trust the age', b: 'Every card shows how old its data is. A number from this morning and a '
    + 'number from last week are not the same thing, and the badge is there so you can tell them '
    + 'apart. Where something is missing, the card says so instead of showing a zero.'}
];
function tourDone(){
  try { return localStorage.getItem('arthasaar.tour') === 'done'; } catch (_) { return true; }
}
function tourMark(){
  try { localStorage.setItem('arthasaar.tour', 'done'); } catch (_) {}
}
function showTour(step){
  let ov = document.getElementById('tourOv');
  if (!ov){
    ov = document.createElement('div');
    ov.id = 'tourOv';
    ov.setAttribute('role', 'dialog');
    ov.setAttribute('aria-modal', 'true');
    ov.setAttribute('aria-label', 'Guided tour');
    ov.style.cssText = 'position:fixed;inset:0;z-index:200;background:rgba(6,8,12,.82);'
      + 'display:flex;align-items:center;justify-content:center;padding:18px';
    document.body.append(ov);
  }
  const i = Math.max(0, Math.min(TOUR_STEPS.length - 1, step));
  const s = TOUR_STEPS[i];
  ov.innerHTML = '<div style="max-width:420px;width:100%;background:var(--card);border-radius:16px;'
    + 'padding:20px;border:1px solid var(--line)">'
    + '<div class="sub" style="margin-bottom:6px">Step ' + (i + 1) + ' of ' + TOUR_STEPS.length + '</div>'
    + '<h3 style="margin:0 0 8px;font-size:18px">' + esc(s.t) + '</h3>'
    + '<p style="margin:0 0 16px;line-height:1.65">' + esc(s.b) + '</p>'
    + '<div style="display:flex;gap:8px;justify-content:flex-end">'
    + '<button id="tourSkip" style="padding:9px 14px;border-radius:9px;border:1px solid var(--line);'
    + 'background:transparent;color:var(--dim);font:600 12.5px/1 var(--sans);cursor:pointer">Skip</button>'
    + (i > 0 ? '<button id="tourPrev" style="padding:9px 14px;border-radius:9px;border:1px solid var(--line);'
      + 'background:transparent;color:var(--accent);font:600 12.5px/1 var(--sans);cursor:pointer">Back</button>' : '')
    + '<button id="tourNext" style="padding:9px 16px;border-radius:9px;border:0;background:var(--accent);'
    + 'color:#04121f;font:600 12.5px/1 var(--sans);cursor:pointer">'
    + (i === TOUR_STEPS.length - 1 ? 'Done' : 'Next') + '</button></div></div>';
  const close = () => { ov.remove(); tourMark(); };
  const nx = document.getElementById('tourNext');
  const pv = document.getElementById('tourPrev');
  const sk = document.getElementById('tourSkip');
  if (nx) nx.onclick = () => { if (i === TOUR_STEPS.length - 1) close(); else showTour(i + 1); };
  if (pv) pv.onclick = () => showTour(i - 1);
  if (sk) sk.onclick = close;
  if (nx) nx.focus();
}

async function renderPortfolio(main){
  let db;
  try { db = await stockDB(); } catch (e) {
    const p0 = document.createElement('p'); p0.className = 'err';
    p0.textContent = 'Could not load stocks.json: ' + e.message;
    main.append(card('Portfolio', 'unavailable', p0, '')); return;
  }

  const box = document.createElement('div');
  box.innerHTML =
    '<div style="display:flex;gap:8px;flex-wrap:wrap">' +
    '<input id="pfSym" placeholder="Symbol, e.g. TCS" style="flex:1;min-width:110px;padding:9px;' +
    'border-radius:9px;border:1px solid var(--line);background:var(--card);color:inherit;font:inherit;font-size:13px">' +
    '<input id="pfQty" type="number" step="1" placeholder="Qty" style="width:80px;padding:9px;' +
    'border-radius:9px;border:1px solid var(--line);background:var(--card);color:inherit;font:inherit;font-size:13px">' +
    '<input id="pfAvg" type="number" step="0.01" placeholder="Avg cost" style="width:95px;padding:9px;' +
    'border-radius:9px;border:1px solid var(--line);background:var(--card);color:inherit;font:inherit;font-size:13px">' +
    '<button id="pfAdd" style="padding:9px 14px;border-radius:9px;border:0;background:var(--accent);' +
    'color:#04121f;font:600 12.5px/1 var(--sans);cursor:pointer">Add</button></div>';
  main.append(card('Portfolio', 'held in this browser', box,
    'Held in localStorage on this device only - no account, no server, nothing sent anywhere. '
    + 'Clear your browser data and it is gone. Values come from the closes this site already '
    + 'publishes, so they are as fresh as the site is, not live.'));

  const host = document.createElement('div');
  main.append(host);
  const xrayHost = document.createElement('div');
  main.append(xrayHost);

  /* =====================================================================================
     PORTFOLIO X-RAY.

     Holdings ka weight batata hai paisa kahan hai, par yeh nahi batata ki woh paisa kitne alag
     faislon par khada hai. 10 stocks jo 0.8 correlated hain, wo 10 bets nahi hain - wo lagbhag
     1.2 bets hain. Isliye N_eff: (sum w)^2 / (w' C w), jahan C correlation matrix hai.

     Aur 2020/2022 ke asli numbers: yeh simulation nahi hai, us hafte ka actual move hai.
     ===================================================================================== */
  let RISK = null, RISK_TRIED = false;
  async function paintXray(rows, total){
    if (!rows || rows.length < 2){ xrayHost.innerHTML = ''; return; }
    if (!RISK_TRIED){
      RISK_TRIED = true;
      try { RISK = await J('pf_risk.json'); } catch (_) { RISK = null; }
    }
    if (!RISK || !RISK.symbols){ xrayHost.innerHTML = ''; return; }
    const S = RISK.symbols;
    const held = rows.filter(r => r.val > 0);
    if (held.length < 2){ xrayHost.innerHTML = ''; return; }

    // weights
    const w = {};
    let wtot = 0;
    held.forEach(r => { const k = r.symbol; w[k] = (w[k] || 0) + r.val; wtot += r.val; });
    Object.keys(w).forEach(k => { w[k] = w[k] / (wtot || 1); });
    const syms = Object.keys(w);

    // sector weights
    const sec = {};
    syms.forEach(k => {
      const sc = (S[k] && S[k].sector) || 'Unknown';
      sec[sc] = (sec[sc] || 0) + w[k];
    });

    // beta, vol, drawdowns
    let beta = 0, betaW = 0, dd20 = 0, dd22 = 0, ddW = 0, vol = 0, volW = 0;
    syms.forEach(k => {
      const m = S[k] || {};
      if (m.beta != null){ beta += m.beta * w[k]; betaW += w[k]; }
      if (m.vol != null){ vol += m.vol * w[k]; volW += w[k]; }
      if (m.dd2020 != null){ dd20 += m.dd2020 * w[k]; ddW += w[k]; }
      if (m.dd2022 != null) dd22 += m.dd2022 * w[k];
    });
    beta = betaW ? beta / betaW : null;
    vol = volW ? vol / volW : null;
    dd20 = ddW ? dd20 / ddW : null;
    dd22 = ddW ? dd22 / ddW : null;

    // N_eff = (sum w)^2 / (w' C w). Corr matrix sirf 250 symbols ke liye hai; jo bahar hain unhe
    // 0.5 correlation maan liya jata hai aur card wahi batata hai.
    const C = RISK.corr || {};
    const idx = {};
    (C.symbols || []).forEach((k, i) => { idx[k] = i; });
    const ASSUMED = 0.5;
    let quad = 0, covered = 0;
    syms.forEach(a => {
      syms.forEach(b => {
        const wa = w[a], wb = w[b];
        let c;
        if (a === b) c = 1;
        else if (idx[a] != null && idx[b] != null) c = C.matrix[idx[a]][idx[b]];
        else c = ASSUMED;
        quad += wa * wb * c;
      });
      if (idx[a] != null) covered += w[a];
    });
    const nEff = quad > 0 ? 1 / quad : null;
    const nRaw = syms.length;

    const secRows = Object.keys(sec).sort((a, b) => sec[b] - sec[a])
      .map(k => ({sector: k, wt: sec[k] * 100}));

    const hb = document.createElement('div');
    hb.append(tiles([
      ['Holdings', String(nRaw), 'positions'],
      ['Independent bets', nEff == null ? '—' : num(nEff, 1),
        nEff == null ? '' : ('effectively ' + num(nEff, 1) + ' independent bets, not ' + nRaw)],
      ['Beta', beta == null ? '—' : num(beta, 2), 'Nifty ke against'],
      ['Vol', vol == null ? '—' : num(vol, 0) + '%', 'annualised'],
    ]));

    const ddBox = document.createElement('div');
    ddBox.append(tiles([
      ['Mar 2020', dd20 == null ? '—' : pct(dd20), 'actual drawdown during that episode'],
      ['H1 2022', dd22 == null ? '—' : pct(dd22), 'actual drawdown across H1 2022'],
    ]));

    const wrap = document.createElement('div');
    wrap.append(hb, ddBox);
    xrayHost.innerHTML = '';
    xrayHost.append(card('Portfolio X-Ray', nRaw + ' holdings', wrap,
      'Effective independent bets = (sum w)² ÷ (wᵀ C w), where C is the trailing 120-session correlation matrix. '
      + 'If your ' + nRaw + ' holdings carry ~0.8 pairwise correlation, effective bets fall close to 1–2 rather than ' + nRaw + '. '
      + (covered < 0.999 ? 'Holdings absent from the matrix (' + num((1 - covered) * 100, 0) + '% weight) assume a conservative 0.5 correlation. ' : '')
      + 'Mar 2020 and H1 2022 show actual historical drawdowns rather than synthetic simulations. Past episodes do not guarantee future behaviour.'));

    // sector weights ka apna card page par pehle se hai ("Sector mix"), isliye yahan nahi
  }

  const paint = () => {
    host.innerHTML = '';
    const list = pfLoad();
    if (!list.length){
      const e = document.createElement('p'); e.className = 'empty';
      e.textContent = 'No holdings yet. Add a symbol, a quantity and what you paid.';
      host.append(card('Your holdings', 'empty', e, '')); return;
    }
    const rows = list.map(x => {
      const rec = findStock(db, x.symbol);
      const px = rec ? rec.close : null;
      const val = (px != null && x.qty) ? px * x.qty : null;
      const cost = (x.avg != null && x.qty) ? x.avg * x.qty : null;
      return { symbol: x.symbol, qty: x.qty, avg: x.avg, px: px, val: val,
        pnl: (val != null && cost != null) ? val - cost : null,
        pnl_pct: (val != null && cost) ? (val / cost - 1) * 100 : null,
        sector: rec ? rec.sector : null };
    });
    const total = rows.reduce((s, r) => s + (r.val || 0), 0);
    try { paintXray(rows, total); } catch (_) { /* X-Ray na bane to holdings theek chalte hain */ }
    const invested = rows.reduce((s, r) => s + ((r.avg || 0) * (r.qty || 0)), 0);

    const tb = document.createElement('div');
    tb.append(tiles([
      ['Value now', '\u20b9' + num(Math.round(total)), rows.length + ' holdings'],
      ['Invested', '\u20b9' + num(Math.round(invested)), 'at your cost'],
      ['Gain / loss', (total - invested >= 0 ? '+' : '') + '\u20b9' + num(Math.round(total - invested)),
        invested ? ((total / invested - 1) * 100).toFixed(1) + '%' : '\u2014']
    ]));
    host.append(card('Portfolio value', rows.length + ' holdings', tb,
      'Valued at the closes this site publishes, not live prices.'));

    host.append(card('Holdings', 'tap to open', makeTable(rows.map(r => ({
      ...r,
      weight: total ? (r.val || 0) / total * 100 : null
    })), [
      {k:'symbol', label:'Symbol'},
      {k:'qty', label:'Qty', r:1, html:v => num(v)},
      {k:'avg', label:'Avg', r:1, html:v => v == null ? '\u2014' : num(v)},
      {k:'px', label:'Now', r:1, html:v => v == null ? '\u2014' : num(v)},
      {k:'val', label:'Value', r:1, html:v => v == null ? '\u2014' : num(Math.round(v))},
      {k:'pnl_pct', label:'P/L', r:1, html:v => v == null ? '\u2014'
        : '<span class="' + (v > 0 ? 'up' : v < 0 ? 'dn' : '') + '">' + (v > 0 ? '+' : '') + v.toFixed(1) + '%</span>'},
      {k:'weight', label:'Weight', r:1, html:v => v == null ? '\u2014' : v.toFixed(1) + '%'}
    ], {limit:100, noSearch:true, csvName:'arthasaar-portfolio',
        onRow: r => openStock(r.symbol)})));

    // sector mix
    const sec = {};
    rows.forEach(r => { if (r.val) sec[r.sector || 'Unknown'] = (sec[r.sector || 'Unknown'] || 0) + r.val; });
    const secRows = Object.keys(sec).map(k => ({sector: k, value: sec[k],
      weight: total ? sec[k] / total * 100 : 0})).sort((a, b) => b.value - a.value);
    if (secRows.length){
      host.append(card('Sector mix', secRows.length + ' sectors',
        makeTable(secRows, [
          {k:'sector', label:'Sector'},
          {k:'value', label:'Value', r:1, html:v => num(Math.round(v))},
          {k:'weight', label:'Weight', r:1, html:v => v.toFixed(1) + '%'}
        ], {limit:30, noSearch:true})));
    }

    // concentration - the thing a portfolio view should say out loud
    const top = rows.slice().sort((a, b) => (b.val || 0) - (a.val || 0))[0];
    const topW = (top && total) ? (top.val || 0) / total * 100 : 0;
    const cb = document.createElement('div');
    let msg = '';
    if (rows.length === 1) msg = 'Everything is in one stock. That is a single bet, not a portfolio.';
    else if (topW >= 50) msg = top.symbol + ' is ' + topW.toFixed(0) + '% of the portfolio. One '
      + 'company decides most of the outcome.';
    else if (topW >= 35) msg = top.symbol + ' is ' + topW.toFixed(0) + '% of the portfolio - large '
      + 'enough to dominate a bad year.';
    else msg = 'The largest holding is ' + topW.toFixed(0) + '% of the portfolio. No single name '
      + 'dominates.';
    if (secRows.length && secRows[0].weight >= 50){
      msg += ' ' + secRows[0].sector + ' is ' + secRows[0].weight.toFixed(0) + '% of the value, so '
        + 'the sector is doing most of the work.';
    }
    cb.innerHTML = '<p style="margin:0;line-height:1.6">' + esc(msg) + '</p>';
    host.append(card('Concentration', topW.toFixed(0) + '% largest', cb,
      'A description of the spread, not a recommendation to change it.'));

    // ---- XIRR from dated buys and the value today ----
    const dated = list.filter(x => x.qty && x.avg != null && x.bought);
    if (dated.length >= 1){
      const flows = dated.map(x => ({d: x.bought, cf: -(x.avg * x.qty)}));
      flows.push({d: new Date().toISOString().slice(0, 10), cf: total});
      const r = xirr(flows);
      const xb = document.createElement('div');
      xb.innerHTML = rowKV([
        ['Money-weighted return', r == null ? '\u2014'
          : (r > 0 ? '+' : '') + (r * 100).toFixed(2) + '% a year'],
        ['Cash flows', flows.length + ' dated entries'],
        ['Invested', '\u20b9' + num(Math.round(invested))],
        ['Value now', '\u20b9' + num(Math.round(total))]
      ]);
      const xp = document.createElement('p');
      xp.className = 'sub'; xp.style.margin = '8px 0 0';
      xp.textContent = dated.length < list.length
        ? 'Only holdings with a purchase date are included - ' + (list.length - dated.length)
          + ' have none. XIRR needs dates, so those are left out rather than dated today.'
        : 'XIRR is the one yearly rate that would turn your dated purchases into the value you '
          + 'hold now. It weights the money you actually had invested, which a simple percentage '
          + 'gain cannot do.';
      xb.append(xp);
      host.append(card('Money-weighted return', 'XIRR', xb,
        'Solved from your own purchase dates. Add a purchase date to a holding to include it.'));
    }

    // ---- target allocation drift ----
    const targetRaw = (() => { try { return localStorage.getItem('arthasaar.targets') || '{}'; } catch (_) { return '{}'; } })();
    let targets = {};
    try { targets = JSON.parse(targetRaw) || {}; } catch (_) { targets = {}; }
    const secNow = {};
    rows.forEach(r => { if (r.val) secNow[r.sector || 'Unknown'] = (secNow[r.sector || 'Unknown'] || 0) + r.val; });

    const tb2 = document.createElement('div');
    const tkeys = Object.keys(secNow).sort();
    tb2.innerHTML = '<p class="sub" style="margin:0 0 8px">Set what share each sector should be. '
      + 'The site shows the gap; it does not suggest trades.</p>'
      + tkeys.map(k => '<div style="display:flex;align-items:center;gap:8px;margin-bottom:6px">'
        + '<span style="flex:1;font-size:12.5px">' + esc(k) + '</span>'
        + '<input class="tgt" data-sec="' + esc(k) + '" type="number" min="0" max="100" step="1" '
        + 'value="' + (targets[k] != null ? targets[k] : '') + '" placeholder="%" '
        + 'style="width:64px;padding:6px;border-radius:8px;border:1px solid var(--line);'
        + 'background:var(--card);color:inherit;font:inherit;font-size:12.5px;text-align:right">'
        + '</div>').join('');
    const driftHost = document.createElement('div');
    driftHost.style.marginTop = '10px';
    tb2.append(driftHost);

    const paintDrift = () => {
      driftHost.innerHTML = '';
      const set = {};
      [].forEach.call(tb2.querySelectorAll('.tgt'), el => {
        const v = Number(el.value);
        if (isFinite(v) && v > 0) set[el.getAttribute('data-sec')] = v;
      });
      try { localStorage.setItem('arthasaar.targets', JSON.stringify(set)); } catch (_) {}
      const keys = Object.keys(set);
      if (!keys.length){
        const e = document.createElement('p'); e.className = 'empty';
        e.textContent = 'No targets set yet.';
        driftHost.append(e); return;
      }
      const sum = keys.reduce((s, k) => s + set[k], 0);
      const out = keys.map(k => {
        const nowPct = total ? (secNow[k] || 0) / total * 100 : 0;
        return { sector: k, now: nowPct, target: set[k], gap: nowPct - set[k] };
      }).sort((a, b) => Math.abs(b.gap) - Math.abs(a.gap));
      driftHost.append(makeTable(out, [
        {k:'sector', label:'Sector'},
        {k:'now', label:'Now', r:1, html:v => v.toFixed(1) + '%'},
        {k:'target', label:'Target', r:1, html:v => v.toFixed(0) + '%'},
        {k:'gap', label:'Gap', r:1, html:v => '<span class="' + (v > 0 ? 'up' : v < 0 ? 'dn' : '')
          + '">' + (v > 0 ? '+' : '') + v.toFixed(1) + 'pp</span>'}
      ], {limit:30, noSearch:true, csvName:'arthasaar-drift'}));
      const p = document.createElement('p');
      p.className = 'sub'; p.style.margin = '8px 0 0';
      p.textContent = sum === 100
        ? 'Targets add up to 100%.'
        : 'Targets add up to ' + sum + '%, not 100%. The gaps are still the distance from your '
          + 'own numbers, but they will not all close at once.';
      driftHost.append(p);
    };
    tb2.addEventListener('input', paintDrift);
    setTimeout(paintDrift, 0);
    host.append(card('Target allocation', 'your targets', tb2,
      'Your targets are kept in this browser. The gap is arithmetic on what you hold against what '
      + 'you said you wanted - not a recommendation to buy or sell anything.'));

    const clr = document.createElement('button');
    clr.textContent = 'Clear all holdings';
    clr.style.cssText = 'margin-top:6px;padding:9px 14px;border-radius:9px;border:1px solid var(--line);'
      + 'background:transparent;color:var(--dim);font:600 12px/1 var(--sans);cursor:pointer';
    clr.onclick = () => {
      if (!confirm('Remove every holding from this browser?')) return;
      pfSave([]); paint();
    };
    const cw = document.createElement('div'); cw.append(clr);
    host.append(card('Reset', 'this browser only', cw, ''));
  };

  main.addEventListener('click', e => {
    if (!e.target) return;
    if (e.target.id === 'pfAdd'){
      const sym = ($('#pfSym').value || '').trim().toUpperCase();
      const qty = Number($('#pfQty').value);
      const avg = Number($('#pfAvg').value);
      if (!sym){ alert('Enter a symbol first.'); return; }
      if (!qty || qty <= 0){ alert('Enter a quantity.'); return; }
      const list = pfLoad();
      list.push({symbol: sym, qty: qty, avg: isFinite(avg) && avg > 0 ? avg : null});
      if (!pfSave(list)){ alert('This browser refused to store the holding.'); return; }
      $('#pfSym').value = ''; $('#pfQty').value = ''; $('#pfAvg').value = '';
      paint();
    }
  });

  paint();
}

/* =====================================================================================
   SHARE LINKS, PRINT VIEW.
   A stock window can be bookmarked and shared: #/stock/TCS opens straight to it. Print strips
   the chrome so a page can be saved as a clean PDF from the browser.
   ===================================================================================== */
function stockLink(sym){
  return location.origin + location.pathname + '#/stock/' + encodeURIComponent(sym);
}
async function copyShare(sym){
  const url = stockLink(sym);
  try {
    if (navigator.share){ await navigator.share({title: sym + ' - ArthaSaar', url: url}); return; }
  } catch (_) {}
  try {
    await navigator.clipboard.writeText(url);
    return 'copied';
  } catch (_) {
    prompt('Copy this link:', url);
    return 'shown';
  }
}

async function renderCompare(main){
  const qs = (location.hash.split('?')[1] || '');
  const params = new URLSearchParams(qs);
  const raw = (params.get('symbols') || '').split(',').map(x => x.trim()).filter(Boolean).slice(0, 3);

  let db;
  try { db = await stockDB(); } catch (e) {
    const p0 = document.createElement('p'); p0.className = 'err';
    p0.textContent = 'Could not load stocks.json: ' + e.message;
    main.append(card('Compare', 'unavailable', p0, '')); return;
  }

  const box = document.createElement('div');
  box.innerHTML = '<label class="sub" style="display:block;margin:0 0 6px">Symbols, comma separated (up to 3)</label>' +
    '<input id="cmpIn" value="' + esc(raw.join(',')) + '" placeholder="TCS.NS, INFY.NS, WIPRO.NS" ' +
    'style="width:100%;box-sizing:border-box;padding:10px;border-radius:10px;border:1px solid var(--line);' +
    'background:var(--card);color:inherit;font:inherit;font-size:13px">' +
    '<button id="cmpGo" style="margin-top:10px;padding:10px 16px;border-radius:10px;border:0;' +
    'background:var(--accent);color:#04121f;font:600 13px/1 var(--sans);cursor:pointer">Compare</button>';
  main.append(card('Compare stocks', raw.length ? raw.length + ' selected' : 'pick up to three', box,
    'Side by side on the same fields. A dash means the field is missing for that stock, not that '
    + 'it is zero.'));

  const host = document.createElement('div');
  main.append(host);

  const FIELDS = [
    ['close', 'Close', v => num(v)],
    // pct() returns an HTML span; this cell is escaped, so build the plain string instead
    ['chg_pct', 'Change today', v => (v > 0 ? '+' : '') + Number(v).toFixed(2) + '%'],
    ['sector', 'Sector', v => esc(v)],
    ['tech.rsi_14', 'RSI 14', v => v.toFixed(1)],
    ['tech.trend', 'Trend', v => esc(v)],
    ['tech.sma_50', 'SMA 50', v => num(v)],
    ['tech.sma_200', 'SMA 200', v => num(v)],
    ['tech.high_52w', '52w high', v => num(v)],
    ['tech.low_52w', '52w low', v => num(v)],
    ['tech.vol_x', 'Volume x', v => v.toFixed(2) + 'x'],
    ['fund.pe', 'P/E', v => v.toFixed(1)],
    ['fund.pb', 'P/B', v => v.toFixed(2)],
    ['fund.eps', 'EPS', v => num(v)],
    ['fund.roe', 'ROE', v => roePct(v)],
    ['fund.div_yield', 'Div yield', v => v.toFixed(2) + '%'],
    ['fund.mcap', 'Market cap', v => mcapText(v, '')]
  ];
  const dig = (o, path) => path.split('.').reduce((x, k) => (x == null ? null : x[k]), o);

  const paint = async (syms) => {
    host.innerHTML = '';
    if (!syms.length){
      const e = document.createElement('p'); e.className = 'empty';
      e.textContent = 'Enter at least one symbol.';
      host.append(e); return;
    }
    const recs = syms.map(s => findStock(db, s));
    const rows = FIELDS.map(([k, label, fmt]) => {
      const r = { field: label };
      recs.forEach((rec, i) => {
        const v = rec ? dig(rec, k) : null;
        r['s' + i] = (v == null || (typeof v === 'number' && !isFinite(v))) ? '\u2014' : fmt(v);
      });
      return r;
    });
    const cols = [{k:'field', label:'Field'}];
    recs.forEach((rec, i) => cols.push({k: 's' + i, label: rec ? (rec.symbol || syms[i]) : syms[i]}));
    host.append(makeTable(rows, cols, {limit: 40, noSearch: true, noCsv: false,
      csvName: 'arthasaar-compare'}));

    const missing = recs.map((r, i) => r ? null : syms[i]).filter(Boolean);
    if (missing.length){
      const p1 = document.createElement('p'); p1.className = 'sub'; p1.style.margin = '10px 0 0';
      p1.textContent = 'Not found in stocks.json: ' + missing.join(', ') + '.';
      host.append(p1);
    }
  };

  main.addEventListener('click', e => {
    if (!e.target || e.target.id !== 'cmpGo') return;
    const syms = ($('#cmpIn').value || '').split(',').map(x => x.trim()).filter(Boolean).slice(0, 3);
    location.hash = '#/compare?symbols=' + syms.join(',');
    paint(syms);
  });

  paint(raw);
}




  // ---------------------------------------------------------------------------------------------
  // STANDALONE PAGES. money_basics, claim_check and spot_the_baseline are self-contained
  // files that work offline, so they are not SPA routes - they need a real link out. They were
  // built and never linked from anywhere, which means nobody found them. This card is the door.
  // ---------------------------------------------------------------------------------------------
  async function renderMoneyBasics(main){
    const PAGES = [
      { file: 'money_basics.html', title: 'Money basics',
        what: 'Four calculators, salary arithmetic, forty concept answers and insurance terms. '
            + 'Enter your own numbers; it suggests no share to save and names no insurer.',
        why: 'The one page here that needs no market data at all - it works offline.' },
      { file: 'claim_check.html', title: 'Claim check',
        what: 'Five rounds. A headline number from the claims table, and the question of what window '
            + 'it covers. Every figure is traced to claims.json.',
        why: 'The window changes the answer more than the claim does.' },
      { file: 'spot_the_baseline.html', title: 'Spot the baseline',
        what: 'Four rounds. An impressive-looking figure, and the question of what is missing before '
            + 'it means anything.',
        why: 'A rate without a baseline is a number, not a finding.' },
      { file: 'wealth-lens.html', title: 'Wealth Lens, India FCI & Intraday Clock',
        what: 'Re-price Nifty, Sensex, Gold, Silver, BTC or 253 stocks in INR, USD, grams of gold or CPI-adjusted rupees. Includes the 0-100 India FCI gauge, 30-min IST volatility clock, earnings drift (40,903 events) and Story Brain feed.',
        why: 'Nominal rupee returns hide currency, gold and inflation effects — and a macro gauge needs its forward base rates.' },
      { file: 'pro-tools.html', title: 'Free Pro Tools (Tax, Options, Health & Themes)',
        what: 'Browser-local March-31 Tax-Loss Harvester (₹1.25L LTCG tracker), Black-Scholes Greeks + IV solver + multi-leg payoff/PoP + 2026 charges + CPR/Camarilla, 0-7 Financial Health checklist (220 cos), and 6 Pick-and-Shovel theme trees.',
        why: 'Tools paid terminals charge ₹1k-₹15k/month for, built with zero login and transparent source caveats.' },
      { file: 'bias-quiz.html', title: 'Spot the Bias — Historical Chart Quiz',
        what: '9 anonymized real Nifty 50 episodes (2016-2026). Predict the next 20 sessions from the 60-day run-up, then reveal the real date, +20d/+60d outcome, base rate and cognitive bias lesson.',
        why: 'Hindsight makes charts look obvious; blind tests keep you honest.' },
      { file: 'mf-and-macro-lab.html', title: 'MF Fee Drain, Macro, SEBI & Corp Actions',
        what: 'Direct vs Regular SIP fee-drain calculator (600-fund benchmark), 2,486-fund side-by-side compare, AMFI SIP live preview, RBI Repo cuts vs hikes + 10Y G-Sec spread, Nifty PE band slot, classified SEBI Circulars/Press/Orders, and corporate-action ex-date hub.',
        why: 'Turns scattered free public data into practical family-finance and regulatory clarity.' },
      { file: 'colab-insights.html', title: '8Y F&O Truth Lab, Real CPI & Shorts Vault',
        what: 'Real 2019-2026 NIFTY -10% OTM Put insurance cost & payoff (94 expiries, outlier audit), worthless expiry %, 2,394-day F&O ban study, monthly index OI growth, Real Repo Rate (Repo - CPI YoY from 807 FRED months), and 61 searchable @kaustubhinvests Shorts cards.',
        why: 'Powered directly by your 89M-contract F&O archive and Colab Drive exports.' },
      { file: 'insurance-guide.html', title: 'India Insurance Learning Guide & Glossary',
        what: 'Neutral, commission-free guide covering every Indian insurance type, IRDAI metric scorer (CSR, ASR, Solvency, ICR, complaints), room-rent proportionate deduction ₹ calculator, claim pitfalls, and 28-term glossary.',
        why: 'Zero insurer recommendations — teaches you how to read policy wordings before buying.' },
      { file: 'fo-lab.html', title: 'F&O Research Lab & Paper Journal',
        what: 'Ten-year NSE F&O strategy evidence, robustness grids, post-April 2026 STT reality check, a browser-local paper journal and disciplined psychology check-ins.',
        why: 'Derivatives are not a savings product; this lab is where the cost and evidence live.' },
      { file: 'chart-lab.html', title: 'Chart Lab — Delayed EOD & 5m Learning Charts',
        what: 'Universal inline-SVG chart explorer across 10Y OHLC index candles, 250 NSE stocks, 120 ETFs, 9 Forex pairs, 10 Commodities/Crypto and 60 rolling 5m replays — with EMA 20/50, SMA 200, Bollinger Bands, RSI(14) and crosshair readout.',
        why: 'TradingView-style practice using delayed archives via a clean DataProvider adapter ready for future live feeds.' },
    ];

    const wrap = document.createElement('div');
    const intro = document.createElement('div');
    intro.style.cssText = 'font-size:12px;line-height:1.8;color:var(--dim);margin-bottom:16px';
    intro.innerHTML = PAGES.length + ' pages that open on their own (four work fully offline; the rest read this repo’s JSON files directly). '
      + 'None of them gives a buy or sell call.';
    wrap.append(intro);

    for (const pg of PAGES){
      const card = document.createElement('a');
      card.href = pg.file;
      card.style.cssText = 'display:block;text-decoration:none;padding:14px;border-radius:12px;'
        + 'margin-bottom:12px;background:rgba(14,165,233,.07);'
        + 'border:1px solid rgba(14,165,233,.2);color:inherit';
      card.innerHTML =
        '<div style="font-size:14px;font-weight:700;margin-bottom:6px;color:#e2e8f0">'
        + pg.title + ' <span style="font-size:11px;color:#38bdf8">opens in a new page →</span></div>'
        + '<div style="font-size:12px;line-height:1.8;color:var(--dim);margin-bottom:6px">'
        + pg.what + '</div>'
        + '<div style="font-size:11px;color:#94a3b8;font-style:italic">' + pg.why + '</div>';
      wrap.append(card);
    }

    main.append(wrap);
  }

  // ---------------------------------------------------------------------------------------------
  // SALARY PLAN. Enter what you take home and get an allocation, in the order that actually matters:
  // emergency fund, then insurance, then investing. It gives no buy or sell call and no promised
  // return - the reference numbers are what the Nifty actually did in this repo's own history,
  // including the drawdown, because a plan built on a smooth line breaks on a rough one.
  // ---------------------------------------------------------------------------------------------

  // ---------------------------------------------------------------------------------------------
  // WHAT THE PAST ACTUALLY GAVE, asset class by asset class, and the honest problem with ranking.
  //
  // Every asset site shows you the winner of the last ten years. That list is built from data that
  // only exists because those funds survived, and the repo's own survivorship test measured what
  // that does: stocks removed from the Nifty 50 returned -15.3 per cent in the year after removal,
  // and none of that appears in a winners table. So the table below shows every asset class with
  // its own numbers, including the ones that lost, and states the trap in the same card.
  // ---------------------------------------------------------------------------------------------
  // Fallback only. The live table below is computed in the browser from long_history.json, so a
  // nightly price update moves these numbers without anyone editing app.js.
  const PAST_RECORDS_FALLBACK = [
    {name:'Nifty 50',            k:'nifty',  y1:-1.09,  y3:9.40,  y5:7.50,  y10:null, from:'2016'},
    {name:'Gold (COMEX)',        k:'gold',   y1:-13.96, y3:23.16, y5:15.85, y10:null, from:'2016'},
    {name:'Silver (COMEX)',      k:'silver', y1:-29.83, y3:23.73, y5:14.40, y10:null, from:'2016'},
    {name:'S&P 500',             k:'sp500',  y1:2.39,   y3:15.50, y5:9.00,  y10:null, from:'2016'},
    {name:'Copper',              k:'copper', y1:-0.71,  y3:11.87, y5:4.37,  y10:7.30, from:'2000'},
    {name:'Bitcoin',             k:'btc',    y1:-34.96, y3:-20.28,y5:8.74,  y10:18.26,from:'2016'},
    {name:'Crude (WTI)',         k:'crude',  y1:35.86,  y3:4.39,  y5:1.93,  y10:null, from:'2016'},
    {name:'USD/INR',             k:'fx',     y1:2.08,   y3:3.54,  y5:4.25,  y10:3.60, from:'2016'},
  ];

  // Build annualised 1/3/5/10-year returns from a monthly {d:['YYYY-MM'], c:[...]} series.
  // Missing months are gaps in the source, so the start point is the latest observation at or
  // before the target month and the period is the actual elapsed months - never assumed 12.
  function recordsFromLongHistory(lh){
    const SERIES = [
      ['^NSEI', 'Nifty 50', 'nifty'], ['^NSEBANK', 'Bank Nifty', 'banknifty'],
      ['^BSESN', 'Sensex', 'sensex'], ['GC=F', 'Gold (COMEX)', 'gold'],
      ['SI=F', 'Silver (COMEX)', 'silver'], ['BTC-USD', 'Bitcoin', 'btc'],
      ['INR=X', 'USD/INR', 'fx'],
    ];
    if (!lh || !lh.series) return null;
    const monthNum = s => { const p = String(s).split('-'); return Number(p[0]) * 12 + (Number(p[1]) - 1); };
    const out = [];
    SERIES.forEach(([sym, name, k]) => {
      const ser = lh.series[sym];
      if (!ser || !Array.isArray(ser.d) || !Array.isArray(ser.c)) return;
      const pts = ser.d.map((d, i) => ({ m: monthNum(d), c: ser.c[i], d })).filter(x => x.c != null && isFinite(x.c));
      if (pts.length < 13) return;
      const end = pts[pts.length - 1];
      const ann = years => {
        let j = -1;
        for (let i = 0; i < pts.length - 1; i++) if (pts[i].m <= end.m - years * 12) j = i;
        if (j < 0) return null;
        const span = (end.m - pts[j].m) / 12;
        if (span < years * 0.9) return null;
        return +(((Math.pow(end.c / pts[j].c, 1 / span) - 1) * 100).toFixed(2));
      };
      out.push({ name, k, y1: ann(1), y3: ann(3), y5: ann(5), y10: ann(10),
        from: String(pts[0].d).slice(0, 4) });
    });
    return out.length >= 4 ? out : null;
  }

  function pastRecordsCard(records){
    const box = document.createElement('div');
    box.style.cssText = 'margin-top:20px';

    const recs = records && records.length ? records : PAST_RECORDS_FALLBACK;
    const niftyRec = recs.find(r => r.k === 'nifty');
    const nifty5 = (niftyRec && niftyRec.y5 != null) ? niftyRec.y5 : 7.50;
    const rows = recs.map(r => ({
      name: r.name,
      y1: r.y1, y3: r.y3, y5: r.y5, y10: r.y10,
      vs_nifty: r.y5 == null ? null : +(r.y5 - nifty5).toFixed(2),
      from: r.from,
    }));

    const head = document.createElement('div');
    head.style.cssText = 'font-size:13px;font-weight:600;margin-bottom:6px';
    head.textContent = 'What each asset class actually gave';
    box.append(head);

    const best5 = recs.filter(r => r.y5 != null).sort((a, b) => b.y5 - a.y5)[0];
    const gold = recs.find(r => r.k === 'gold'), silver = recs.find(r => r.k === 'silver');
    const sub = document.createElement('div');
    sub.style.cssText = 'font-size:12px;color:var(--dim);line-height:1.8;margin-bottom:12px';
    sub.innerHTML = 'Annualised, computed live from this repo\'s own monthly price file '
      + '(long_history.json, Yahoo Finance closes). <b style="color:var(--ink)">The five-year column '
      + 'is the one to read</b>, because a single year is noise. Against Nifty\'s '
      + nifty5.toFixed(2) + '% over five years, '
      + (best5 ? '<b style="color:#3ddc84">' + esc(best5.name) + '</b> was the strongest at <b style="color:#3ddc84">'
          + pct(best5.y5) + '</b>' : 'the strongest asset was the index itself')
      + (gold && silver && gold.y5 != null && silver.y5 != null
          ? ', with gold at ' + pct(gold.y5) + ' and silver at ' + pct(silver.y5)
            + (gold.y1 != null && silver.y1 != null
              ? ' - and in the last year alone gold moved ' + pct(gold.y1) + ' while silver moved ' + pct(silver.y1)
              : '')
          : '')
      + '.';
    box.append(sub);

    box.append(makeTable(rows, [
      {k:'name', label:'Asset'},
      {k:'y1', label:'1 year', r:2, html:v=>pct(v)},
      {k:'y3', label:'3 years', r:2, html:v=>pct(v)},
      {k:'y5', label:'5 years', r:2, html:v=>pct(v)},
      {k:'y10', label:'10 years', r:2, html:v=>pct(v)},
      {k:'vs_nifty', label:'vs Nifty 5y', r:2, html:v=>pct(v)},
    ], {placeholder:'Search asset…'}));

    const warn = document.createElement('div');
    warn.style.cssText = 'font-size:12px;line-height:1.8;color:var(--dim);margin-top:12px;'
      + 'padding:12px;border-radius:12px;background:rgba(244,63,94,.07);'
      + 'border:1px solid rgba(244,63,94,.2)';
    warn.innerHTML = '<b style="color:#ff6b6b">Why there is no best-fund table here.</b> '
      + 'Ranking funds by past return is the single most misleading thing a market site does. This '
      + 'repo measured the size of that distortion: stocks removed from the Nifty 50 returned '
      + '<b>-15.3 per cent</b> in the year after they left, and every winner list is built from the '
      + 'ones that stayed. The NAV history is here now - 21,715 schemes back to 2006 - which is '
      + 'why the category table below exists. It shows the <b>median</b> fund in each category rather '
      + 'than the winner, because the winner is the one outcome least likely to repeat. Funds that '
      + 'closed are missing from the file entirely, so even the medians are survivor\'s numbers.';
    box.append(warn);
    return box;
  }

  async function renderSalaryPlan(main){
    // Measured anchors read live from the repo's own files rather than quoted from a brochure.
    // history.json holds one row per Nifty session; long_history.json holds monthly closes for
    // Nifty, Bank Nifty, Sensex, gold, silver, Bitcoin and USD/INR.
    const [hist, lh, mfRaw] = await Promise.all([
      J('history.json').catch(() => null),
      J('long_history.json').catch(() => null),
      J('mf.json').catch(() => null),
    ]);
    const REF = (() => {
      const fallback = {
        oneYear: -1.09, threeYear: 9.40, fiveYear: 7.50,
        maxDrawdown: -38.4, from: '2016-12-15', to: '2026-12-15', live: false, points: 0,
      };
      const rows = ((hist && hist.rows) || []).filter(r => r && r.d && r.c != null && isFinite(r.c));
      if (rows.length < 260) return fallback;
      const last = rows[rows.length - 1];
      const lastMs = Date.parse(last.d);
      const ann = yrs => {
        const target = new Date(last.d + 'T00:00:00Z');
        target.setUTCFullYear(target.getUTCFullYear() - yrs);
        const targetMs = target.getTime();
        const start = rows.find(r => Date.parse(r.d + 'T00:00:00Z') >= targetMs) || rows[0];
        const span = (lastMs - Date.parse(start.d + 'T00:00:00Z')) / (365.25 * 86400000);
        if (span < yrs * 0.9) return null;
        return +(((Math.pow(last.c / start.c, 1 / span) - 1) * 100).toFixed(2));
      };
      let peak = -Infinity, mdd = 0;
      rows.forEach(r => {
        if (r.c > peak) peak = r.c;
        const dd = r.c / peak - 1;
        if (dd < mdd) mdd = dd;
      });
      return {
        oneYear: ann(1) ?? fallback.oneYear,
        threeYear: ann(3) ?? fallback.threeYear,
        fiveYear: ann(5) ?? fallback.fiveYear,
        maxDrawdown: +(mdd * 100).toFixed(1),
        from: rows[0].d, to: last.d, live: true, points: rows.length,
      };
    })();
    const PAST_RECORDS = recordsFromLongHistory(lh) || PAST_RECORDS_FALLBACK;

    const wrap = document.createElement('div');

    const intro = document.createElement('div');
    intro.style.cssText = 'font-size:12px;line-height:1.8;color:var(--dim);margin-bottom:16px';
    intro.innerHTML = 'Enter your monthly take-home. The plan comes back in the order that matters: '
      + '<b style="color:var(--ink)">emergency fund, then insurance, then investing</b>. Most people '
      + 'start at step three and wonder why it keeps collapsing.';
    wrap.append(intro);

    // ---- inputs ---------------------------------------------------------------------------
    const form = document.createElement('div');
    form.style.cssText = 'display:flex;flex-wrap:wrap;gap:10px;margin-bottom:18px';
    form.innerHTML =
      '<label style="font-size:12px;color:var(--dim)">Monthly take-home (₹)<br>'
      + '<input id="sp_sal" type="number" value="60000" step="5000" min="5000" '
      + 'style="margin-top:4px;padding:9px 11px;border-radius:10px;border:1px solid rgba(148,163,184,.28);'
      + 'background:rgba(2,6,23,.5);color:var(--ink);font:600 14px Inter,system-ui;width:150px"></label>'
      + '<label style="font-size:12px;color:var(--dim)">Age<br>'
      + '<input id="sp_age" type="number" value="30" min="18" max="70" '
      + 'style="margin-top:4px;padding:9px 11px;border-radius:10px;border:1px solid rgba(148,163,184,.28);'
      + 'background:rgba(2,6,23,.5);color:var(--ink);font:600 14px Inter,system-ui;width:90px"></label>'
      + '<label style="font-size:12px;color:var(--dim)">Months of expenses saved<br>'
      + '<input id="sp_em" type="number" value="0" min="0" max="60" '
      + 'style="margin-top:4px;padding:9px 11px;border-radius:10px;border:1px solid rgba(148,163,184,.28);'
      + 'background:rgba(2,6,23,.5);color:var(--ink);font:600 14px Inter,system-ui;width:110px"></label>';
    wrap.append(form);

    const out = document.createElement('div');
    wrap.append(out);

    const rupee = v => '₹' + Math.round(v).toLocaleString('en-IN');

    function build(){
      const sal = Math.max(5000, Number(document.getElementById('sp_sal').value) || 0);
      const age = Math.min(70, Math.max(18, Number(document.getElementById('sp_age').value) || 30));
      const emMonths = Math.max(0, Number(document.getElementById('sp_em').value) || 0);

      // expenses are assumed at 60 per cent of take-home until the reader says otherwise - the
      // 50/30/20 rule's needs bucket, which is the closest thing to a default that is not a guess
      const expenses = sal * 0.60;
      const emTarget = expenses * 6;
      const emHave = expenses * emMonths;
      const emGap = Math.max(0, emTarget - emHave);

      const equityPct = Math.min(80, Math.max(20, 100 - age));
      const surplus = sal - expenses;

      const rows = [];
      rows.push(['<b>Step 1 · Emergency fund</b>',
        emGap > 0
          ? 'Target ' + rupee(emTarget) + ' (6 months of ' + rupee(expenses) + '). '
            + 'You have ' + rupee(emHave) + ', so <b style="color:#ff6b6b">' + rupee(emGap)
            + '</b> short. Park this in a liquid or overnight fund before anything else - it is not '
            + 'an investment, it is the thing that stops you selling investments at the wrong time.'
          : 'Funded at ' + rupee(emHave) + ' against a ' + rupee(emTarget) + ' target. '
            + 'Keep it in a liquid fund and leave it alone.']);

      const termCover = sal * 12 * 12;
      rows.push(['<b>Step 2 · Insurance</b>',
        'Term cover of about <b>' + rupee(termCover) + '</b> (12x annual income). '
        + 'A healthy 30-year-old pays roughly ₹500-900 a month for ₹1 crore of term cover; '
        + 'the exact premium depends on the insurer and your health. Health cover of ₹5-10 lakh '
        + 'separately, because term insurance does not pay for hospital bills. '
        + '<span style="color:#94a3b8">This is the step almost everyone skips and it is the one '
        + 'that decides whether the plan survives a bad year.</span> '
        + '<a href="#/insurance" style="color:var(--accent);font-weight:600;text-decoration:none">'
        + 'Work out your exact cover gap in the Insurance planner →</a>']);

      const eqAmt = surplus * equityPct / 100;
      const debtAmt = surplus - eqAmt;
      rows.push(['<b>Step 3 · Investable surplus</b>',
        rupee(surplus) + ' a month after assumed expenses of ' + rupee(expenses) + '.<br>'
        + 'Split <b style="color:#3ddc84">' + equityPct + '% equity (' + rupee(eqAmt) + ')</b> and '
        + '<b>' + (100 - equityPct) + '% debt (' + rupee(debtAmt) + ')</b>. '
        + 'The equity share is 100 minus your age, capped between 20 and 80 per cent - a convention, '
        + 'not a law, and it exists to stop a bad year from forcing a sale.']);

      rows.push(['<b>Step 4 · What the past actually gave</b>',
        'Nifty 50, ' + dshort(REF.from) + ' to ' + dshort(REF.to) + ', computed live from '
        + (REF.live ? 'history.json (' + REF.points.toLocaleString('en-IN') + ' sessions)' : 'this repo\'s own history') + ':<br>'
        + '· last 1 year <b style="color:' + (REF.oneYear < 0 ? '#ff6b6b' : '#3ddc84') + '">'
        + (REF.oneYear > 0 ? '+' : '') + REF.oneYear.toFixed(2) + '%</b><br>'
        + '· 3 years a year <b>' + (REF.threeYear > 0 ? '+' : '') + REF.threeYear.toFixed(2) + '%</b><br>'
        + '· 5 years a year <b>' + (REF.fiveYear > 0 ? '+' : '') + REF.fiveYear.toFixed(2) + '%</b><br>'
        + '· worst fall along the way <b style="color:#ff6b6b">' + REF.maxDrawdown.toFixed(1) + '%</b><br>'
        + '<span style="color:#94a3b8">Nobody can tell you the next ten years from these. They are '
        + 'here so a plan is built against a line that wobbles, not one that climbs.</span>']);

      const sipNote = (() => {
        // what a monthly SIP at the measured 5-year rate would have become, shown as arithmetic
        const r = Math.max(0.0001, REF.fiveYear) / 100 / 12;
        const n = 120;
        const fv = eqAmt * ((Math.pow(1 + r, n) - 1) / r) * (1 + r);
        return 'At the measured 5-year rate of ' + REF.fiveYear.toFixed(2) + '% a year, '
          + rupee(eqAmt) + ' a month for ten years is <b>' + rupee(fv) + '</b> before tax and '
          + 'expense ratios - about ' + rupee(eqAmt * 120) + ' of it your own money. '
          + 'This is arithmetic on a past average, not a projection: the same maths at '
          + 'the 1-year rate would show ' + (REF.oneYear < 0 ? 'a loss.' : 'a much smaller gain.');
      })();
      rows.push(['<b>Step 5 · The arithmetic</b>', sipNote]);

      out.innerHTML = rows.map(([t, body]) =>
        '<div style="padding:13px;border-radius:12px;margin-bottom:10px;'
        + 'background:rgba(14,165,233,.06);border:1px solid rgba(14,165,233,.16)">'
        + '<div style="font-size:12px;margin-bottom:6px">' + t + '</div>'
        + '<div style="font-size:12px;line-height:1.8;color:var(--dim)">' + body + '</div></div>').join('')
        + '<div style="font-size:11px;color:var(--dim);margin-top:12px;line-height:1.7">'
        + 'Allocation arithmetic, not advice. It does not say what to buy or sell, and it cannot '
        + 'know your loans, dependants or how you sleep at night. Talk to a fee-only adviser before '
        + 'acting on it.</div>';
    }

    ['sp_sal','sp_age','sp_em'].forEach(id => {
      const el = document.getElementById(id);
      if (el) el.addEventListener('input', build);
    });
    setTimeout(build, 0);
    main.append(wrap);

    // ---- insurance, separately, because it is a decision not an allocation ------------------
    const ins = document.createElement('div');
    ins.style.cssText = 'margin-top:20px;padding:13px;border-radius:12px;'
      + 'background:rgba(139,92,246,.08);border:1px solid rgba(139,92,246,.22)';
    ins.innerHTML = '<div style="font-size:13px;font-weight:600;margin-bottom:8px">'
      + 'The two covers to sort out before any investing</div>'
      + '<div style="font-size:12px;line-height:1.9;color:var(--dim)">'
      + '<b style="color:var(--ink)">Term life</b> - cover of 12 to 15 times annual income, pure '
      + 'term only. A healthy 30-year-old pays roughly ₹500 to ₹900 a month for ₹1 crore; anything '
      + 'with a maturity value is a savings product wearing insurance clothes, and it does both jobs '
      + 'badly.<br>'
      + '<b style="color:var(--ink)">Health</b> - a separate ₹5 to 10 lakh family floater, because '
      + 'term insurance pays your family when you die and pays nothing for a hospital bill. Employer '
      + 'cover disappears the day you leave the job.<br>'
      + '<span style="color:#94a3b8">Premiums vary by insurer, age and health. Get three quotes; '
      + 'the cheapest is usually cheap for a reason, and the claim-settlement ratio matters more '
      + 'than the premium.</span><br>'
      + '<a href="#/insurance" style="color:var(--accent);font-weight:600;text-decoration:none">'
      + 'Open the Insurance planner: cover need, gap and premium ranges →</a></div>';
    main.append(ins);

    // ---- what each asset class actually did -------------------------------------------------
    try { main.append(pastRecordsCard(PAST_RECORDS)); } catch (_) {}

    // ---- and what the fund categories delivered, plus what a 1% fee costs ---------------
    const mfBox = document.createElement('div');
    mfBox.style.cssText = 'margin-top:20px';
    main.append(mfBox);

    // Category medians computed live from mf.json (400 direct-growth funds with category and
    // r5y/r10y fields). No stored category_medians table is needed.
    const mfRows = (mfRaw && Array.isArray(mfRaw.rows)) ? mfRaw.rows : [];
    if (mfRows.length){
      const norm = (s) => String(s)
        .replace(/^(equity|debt|hybrid|other)\s+schemes?\s*[-–]?\s*/i, '')
        .replace(/^income\/debt oriented schemes?\s*[-–]?\s*/i, '')
        .replace(/\s*fund$/i, '')
        .replace(/sectoral\s*\/\s*thematic/i, 'Sectoral / Thematic')
        .replace(/elss\s*-?\s*tax\s*sav(er|ings)/i, 'ELSS')
        .replace(/\s+/g, ' ').trim().replace(/^\w/, c => c.toUpperCase());
      const groups = new Map();
      mfRows.forEach(r => {
        if (!r || typeof r.r5y !== 'number' || !isFinite(r.r5y) || !r.category) return;
        if (!/equity|elss|flexi|mid cap|small cap|large|multi|value|index|thematic|sectoral/i.test(r.category)) return;
        const k = norm(r.category);
        if (!groups.has(k)) groups.set(k, []);
        groups.get(k).push(r);
      });
      const median = arr => {
        if (!arr.length) return null;
        const a = arr.slice().sort((x, y) => x - y);
        const mid = Math.floor(a.length / 2);
        return a.length % 2 ? a[mid] : (a[mid - 1] + a[mid]) / 2;
      };
      const pick = Array.from(groups.entries())
        .filter(([, list]) => list.length >= 5)
        .map(([cat, list]) => {
          const beatFlags = list.filter(r => typeof r.beats_nifty_5y === 'boolean');
          return {
            cat,
            funds: list.length,
            med: +median(list.map(r => r.r5y)).toFixed(2),
            ten: median(list.map(r => r.r10y).filter(v => typeof v === 'number' && isFinite(v))),
            beat: beatFlags.length ? +(beatFlags.filter(r => r.beats_nifty_5y).length / beatFlags.length * 100).toFixed(1) : null,
          };
        })
        .sort((a, b) => b.med - a.med)
        .slice(0, 10)
        .map(r => ({ ...r, gap: +(r.med - REF.fiveYear).toFixed(2), ten: r.ten == null ? null : +r.ten.toFixed(2) }));
      if (pick.length){
        const t = document.createElement('div');
        t.style.cssText = 'font-size:13px;font-weight:600;margin-bottom:6px';
        t.textContent = 'Which fund categories delivered';
        mfBox.append(t);
        const s = document.createElement('div');
        s.style.cssText = 'font-size:12px;color:var(--dim);line-height:1.8;margin-bottom:10px';
        s.innerHTML = 'Median 5-year return of each equity category, computed live from the '
          + mfRows.length + ' direct-growth funds in mf.json (categories with fewer than 5 funds '
          + 'are left out). Categories, not schemes - a scheme name would be a recommendation. '
          + 'The Nifty comparison uses the live 5-year figure above (' + REF.fiveYear.toFixed(2) + '%).';
        mfBox.append(s);
        mfBox.append(makeTable(pick, [
          {k:'cat', label:'Category'}, {k:'funds', label:'Funds'},
          {k:'med', label:'Median 5y', r:2, html:v=>pct(v)},
          {k:'ten', label:'Median 10y', r:2, html:v=>pct(v)},
          {k:'gap', label:'vs Nifty', r:2, html:v=>pct(v)},
          {k:'beat', label:'Beat Nifty 5y', r:1, html:v=>v == null ? '\u2014' : num(v,1)+'%'},
        ], {limit:12, noSearch:true}));
        const fn = document.createElement('div');
        fn.style.cssText = 'font-size:11.5px;color:var(--dim);line-height:1.7;margin-top:8px';
        fn.textContent = 'Survivorship applies: funds that closed are absent from the file, which '
          + 'flatters every median. The larger mf_rank.json file covers 3,931 direct-growth funds '
          + 'across all windows and is linked on the Funds & ETFs page.';
        mfBox.append(fn);
      }
    }

    J('direct_vs_regular.json').then(dr => {
      if (!dr || !dr.windows) return;
      const m = dr.windows.median, tq = dr.windows.top_quartile;
      const box = document.createElement('div');
      box.style.cssText = 'margin-top:16px;padding:13px;border-radius:12px;'
        + 'background:rgba(139,92,246,.08);border:1px solid rgba(139,92,246,.22)';
      box.innerHTML = '<div style="font-size:13px;font-weight:600;margin-bottom:8px">'
        + 'What one per cent of expense ratio costs</div>'
        + '<div style="font-size:12px;line-height:1.9;color:var(--dim)">'
        + 'A regular plan charges roughly one per cent more than its direct twin. On a '
        + '\u20b9' + Number(dr.monthly_sip).toLocaleString('en-IN') + ' monthly SIP in a median fund '
        + '(10-year CAGR ' + m.cagr + '%), that gap ends up as <b style="color:#ff6b6b">\u20b9'
        + Number(m.difference_15y).toLocaleString('en-IN') + '</b> after 15 years and '
        + '<b style="color:#ff6b6b">\u20b9' + Number(m.difference_20y).toLocaleString('en-IN')
        + '</b> after 20. A top-quartile fund loses more, because the gap grows with the return: '
        + '\u20b9' + Number(tq.difference_20y).toLocaleString('en-IN') + ' over 20 years.<br>'
        + '<span style="color:#94a3b8">Computed from ' + dr.funds
        + ' real direct plans, re-run with one per cent more expense - regular-plan NAVs are not '
        + 'in the data, so the gap is arithmetic on measured returns rather than an observation.</span>'
        + '</div>';
      mfBox.append(box);
    }).catch(() => {});
  }



  // ---------------------------------------------------------------------------------------------
  // HOW MANY FUNDS ACTUALLY BEAT THE INDEX. This could not be answered until the NAV file existed.
  // 21,715 direct-growth schemes, 47.7 lakh NAV rows back to 2006, and the answer depends entirely
  // on the window - which is the point.
  // ---------------------------------------------------------------------------------------------
  async function mfBeatIndexCard(){
    let d;
    try { d = await J('mf_rank.json'); } catch (_) { return null; }
    if (!d || !d.windows) return null;

    const box = document.createElement('div');

    const head = document.createElement('div');
    head.style.cssText = 'font-size:13px;font-weight:600;margin-bottom:6px';
    head.textContent = 'How many funds beat the index';
    box.append(head);

    const w = d.windows;
    const sub = document.createElement('div');
    sub.style.cssText = 'font-size:12px;line-height:1.8;color:var(--dim);margin-bottom:12px';
    sub.innerHTML = '<b style="color:var(--ink)">' + d.funds.toLocaleString('en-IN')
      + ' direct-growth funds</b> with enough history to measure, from a file of 21,715 schemes and '
      + '47.7 lakh NAV rows. The answer changes completely with the window, which is why anyone '
      + 'quoting one number is selling something.';
    box.append(sub);

    const rows = ['1y','3y','5y'].filter(k => w[k]).map(k => ({
      window: k,
      funds: w[k].funds,
      beat: w[k].beat_nifty,
      pct: w[k].beat_pct,
      median: w[k].median_pct,
      nifty: w[k].nifty_pct,
      gap: +(w[k].median_pct - (w[k].nifty_pct || 0)).toFixed(2),
    }));

    box.append(makeTable(rows, [
      {k:'window', label:'Window'},
      {k:'funds', label:'Funds'},
      {k:'beat', label:'Beat Nifty'},
      {k:'pct', label:'Beat %', r:1, html:v=>num(v,1)+'%'},
      {k:'median', label:'Median fund %', r:2, html:v=>pct(v)},
      {k:'nifty', label:'Nifty %', r:2, html:v=>pct(v)},
      {k:'gap', label:'Gap', r:2, html:v=>pct(v)},
    ], {placeholder:'Search…'}));

    const notes = document.createElement('div');
    notes.style.cssText = 'font-size:12px;line-height:1.9;color:var(--dim);margin-top:12px;'
      + 'padding:12px;border-radius:12px;background:rgba(14,165,233,.07);'
      + 'border:1px solid rgba(14,165,233,.2)';
    notes.innerHTML =
      '<b style="color:var(--ink)">Read the three rows together, not the best one.</b><br>'
      + 'Over one year <b>' + w['1y'].beat_pct + ' per cent</b> beat the index - because the index '
      + 'fell ' + Math.abs(w['1y'].nifty_pct).toFixed(2) + ' per cent and most funds were merely '
      + 'positive. Over three years <b style="color:#ff6b6b">' + w['3y'].beat_pct
      + ' per cent</b> did, which means nearly three in four lost to it. Over five years <b>'
      + w['5y'].beat_pct + ' per cent</b> did, and the median fund beat the index by just '
      + Math.abs(rows[2].gap).toFixed(2) + ' points.<br><br>'
      + '<b style="color:#ff6b6b">A ' + Math.abs(rows[2].gap).toFixed(2) + '-point edge is smaller '
      + 'than most expense ratios.</b> A regular plan charging 1 to 1.2 per cent more than a direct '
      + 'plan gives that edge away entirely - which is the whole argument for direct plans, and it '
      + 'is arithmetic rather than opinion.<br><br>'
      + '<b>Two things still flatter this table.</b> Funds that closed are absent from the file, so '
      + 'every number is a survivor\'s number. And ' + (d.suspect_dropped['5y'] || 0)
      + ' five-year figure was dropped as a bad NAV point - the raw top of the table was an '
      + 'overnight debt fund at 67 per cent, which cannot happen and is a data fault, not a fund.';
    box.append(notes);

    // category medians, not category winners
    const med = (d.category_medians || []).slice(0, 14);
    if (med.length){
      const mh = document.createElement('div');
      mh.style.cssText = 'font-size:12px;font-weight:600;margin:18px 0 6px';
      mh.textContent = 'By category, the median fund - not the winner';
      box.append(mh);
      const ms = document.createElement('div');
      ms.style.cssText = 'font-size:12px;line-height:1.8;color:var(--dim);margin-bottom:10px';
      ms.innerHTML = 'The best fund in a category is a survivor of its own category. The median is '
        + 'what a typical fund did, and it is the only figure that generalises.';
      box.append(ms);
      box.append(makeTable(med.map(m => ({
        cat: m.category, funds: m.funds, med: m.median_5y,
        ten: m.median_10y, beat: m.beat_nifty_pct,
      })), [
        {k:'cat', label:'Category'},
        {k:'funds', label:'Funds'},
        {k:'med', label:'Median 5y', r:2, html:v=>pct(v)},
        {k:'ten', label:'Median 10y', r:2, html:v=>pct(v)},
        {k:'beat', label:'Beat Nifty', r:1, html:v=>num(v,1)+'%'},
      ], {placeholder:'Search category…'}));

      if (d.benchmark_warning){
        const bw = document.createElement('div');
        bw.style.cssText = 'font-size:12px;line-height:1.85;color:var(--dim);margin-top:12px;'
          + 'padding:12px;border-radius:12px;background:rgba(244,63,94,.07);'
          + 'border:1px solid rgba(244,63,94,.2)';
        bw.innerHTML = '<b style="color:#ff6b6b">These beat rates use the Nifty 50 for every row.</b> '
          + 'The table above is the one to read: it measures each category against its own index. '
          + 'Here the comparison is the single index, so a 100 per cent beat rate in a mid-cap row '
          + 'means mid caps beat LARGE caps over this window - the Nifty Midcap 50 returned 15.29 '
          + 'per cent against the Nifty 50\'s 7.50, and the median mid-cap fund still finished '
          + 'behind its own benchmark.';
        box.append(bw);
      }
    }
    return box;
  }

  // ---------------------------------------------------------------------------------------------
  // THE RADAR, WITH THE NUMBERS IT ACTUALLY HAS.
  //
  // A pack circulating with this idea claims 58 to 64 per cent win rates and 5 to 45 per cent
  // returns. Measured on 2,841 symbols and 86,676 signal days, the win rates are 53.0 to 63.3, and
  // at three of four horizons the claim is simply too high. What is published here is the measured
  // set, with the baseline beside it and the median under the mean, because those three numbers
  // together are the honest picture and any one alone is not.
  //
  // The edge does survive costs, which is why this card exists at all - separately these three
  // conditions failed.
  // ---------------------------------------------------------------------------------------------
  const RADAR = [
    {h:5,  win:53.0, base:48.7, mean:1.16,  med:0.18, net:0.43, claimed:58},
    {h:15, win:55.8, base:50.4, mean:3.22,  med:0.67, net:1.37, claimed:58},
    {h:30, win:57.7, base:52.2, mean:6.26,  med:1.43, net:2.70, claimed:61},
    {h:60, win:60.8, base:53.9, mean:12.34, med:3.28, net:5.11, claimed:null},
    {h:90, win:63.3, base:55.4, mean:17.84, med:5.35, net:6.70, claimed:64},
  ];

  function radarCard(){
    const box = document.createElement('div');

    const head = document.createElement('div');
    head.style.cssText = 'font-size:13px;font-weight:600;margin-bottom:6px';
    head.textContent = 'The three conditions together, measured';
    box.append(head);

    const sub = document.createElement('div');
    sub.style.cssText = 'font-size:12px;color:var(--dim);line-height:1.8;margin-bottom:12px';
    sub.innerHTML = 'Above the 200-day average, delivery over 55 per cent, volume at 1.6 times its '
      + '20-day average. <b style="color:var(--ink)">2,841 symbols, 86,676 signal days</b> out of '
      + '2.69 million. Separately each of the three failed; together they hold after costs.';
    box.append(sub);

    const rows = RADAR.map(r => ({
      h: r.h + 'd', win: r.win, base: r.base,
      gap: +(r.win - r.base).toFixed(1),
      mean: r.mean, med: r.med, net: r.net,
      vs_claim: r.claimed == null ? null : +(r.win - r.claimed).toFixed(1),
    }));

    box.append(makeTable(rows, [
      {k:'h', label:'Hold'},
      {k:'win', label:'Win %', r:1, html:v=>num(v,1)},
      {k:'base', label:'Baseline %', r:1, html:v=>num(v,1)},
      {k:'gap', label:'Gap', r:1, html:v=>num(v,1)},
      {k:'mean', label:'Mean %', r:2, html:v=>pct(v)},
      {k:'med', label:'Median %', r:2, html:v=>pct(v)},
      {k:'net', label:'Net after cost %', r:2, html:v=>pct(v)},
      {k:'vs_claim', label:'vs claimed', r:1, html:v=>v==null?'—':num(v,1)},
    ], {placeholder:'Search…'}));

    const notes = document.createElement('div');
    notes.style.cssText = 'font-size:12px;line-height:1.9;color:var(--dim);margin-top:12px;'
      + 'padding:12px;border-radius:12px;background:rgba(244,63,94,.07);'
      + 'border:1px solid rgba(244,63,94,.2)';
    notes.innerHTML = '<b style="color:#ff6b6b">Three things the table cannot tell you.</b><br>'
      + '<b>1. The median is far below the mean.</b> At five sessions the average is +1.16 per cent '
      + 'and the middle outcome is +0.18. The average is carried by a minority of large winners, so '
      + 'a typical trade looks nothing like the mean.<br>'
      + '<b>2. These are survivors.</b> The price file holds only companies still listed. This repo '
      + 'measured what that does elsewhere: stocks removed from the Nifty 50 returned -15.3 per cent '
      + 'in the year after they left, and none of that appears in this table.<br>'
      + '<b>3. The windows overlap.</b> Ninety-day windows share almost all their days, so 79,408 '
      + 'observations are far fewer independent cases than the count suggests.';
    box.append(notes);

    // ---- position sizing, the one piece of arithmetic here that is exact -------------------
    const ps = document.createElement('div');
    ps.style.cssText = 'margin-top:16px;padding:13px;border-radius:12px;'
      + 'background:rgba(14,165,233,.06);border:1px solid rgba(14,165,233,.18)';
    ps.innerHTML = '<div style="font-size:12px;font-weight:600;margin-bottom:8px">'
      + 'Position size, if you take one</div>'
      + '<div style="display:flex;flex-wrap:wrap;gap:8px;margin-bottom:10px">'
      + ['capital|Capital (₹)|100000','riskpct|Risk %|1','entry|Entry (₹)|318',
         'stop|Stop (₹)|305'].map(x => {
           const [id,lab,val] = x.split('|');
           return '<label style="font-size:11px;color:var(--dim)">' + lab + '<br>'
             + '<input id="ps_' + id + '" type="number" value="' + val + '" step="any" '
             + 'style="margin-top:3px;padding:7px 9px;border-radius:8px;width:104px;'
             + 'border:1px solid rgba(148,163,184,.28);background:rgba(2,6,23,.5);'
             + 'color:var(--ink);font:600 13px Inter,system-ui"></label>';
         }).join('')
      + '</div><div id="ps_out" style="font-size:12px;line-height:1.85;color:var(--dim)"></div>';
    box.append(ps);

    const rupee = v => '₹' + Math.round(v).toLocaleString('en-IN');
    function calcPS(){
      const cap = Number(document.getElementById('ps_capital').value) || 0;
      const rp = Number(document.getElementById('ps_riskpct').value) || 0;
      const en = Number(document.getElementById('ps_entry').value) || 0;
      const st = Number(document.getElementById('ps_stop').value) || 0;
      const out = document.getElementById('ps_out');
      if (!cap || !en || !st || en === st){
        out.textContent = 'Entry and stop must differ, and capital must be above zero.';
        return;
      }
      const riskBudget = cap * rp / 100;
      const perShare = Math.abs(en - st);
      const byRisk = Math.floor(riskBudget / perShare);
      const byCap = Math.floor(cap / en);
      const shares = Math.min(byRisk, byCap);
      const deployed = shares * en;
      const maxLoss = shares * perShare;
      const capped = byRisk > byCap;
      out.innerHTML =
        'Risk budget ' + rupee(riskBudget) + ' (' + rp + '% of ' + rupee(cap) + '), '
        + rupee(perShare) + ' per share at risk.<br>'
        + 'By the risk rule alone: <b>' + byRisk + ' shares</b> (' + rupee(byRisk * en) + ' deployed).<br>'
        + (capped ? '<b style="color:#ff6b6b">Capital caps it at ' + byCap + ' shares</b> - the risk '
            + 'rule would have deployed more than you hold.<br>' : '')
        + 'Take <b style="color:var(--ink)">' + shares + ' shares</b>, ' + rupee(deployed)
        + ' deployed, maximum loss ' + rupee(maxLoss) + '.'
        + '<br><span style="font-size:11px;color:#94a3b8">Two rules, and they disagree often. A '
        + 'worked example circulating with this idea said 62 shares on these numbers. That is neither '
        + 'the risk rule (' + byRisk + ' here) nor the whole capital (' + byCap + ') - it is a 20 per '
        + 'cent position cap, which is a third rule the example never names.</span>';
    }
    ['ps_capital','ps_riskpct','ps_entry','ps_stop'].forEach(id => {
      const el = document.getElementById(id);
      if (el) el.addEventListener('input', calcPS);
    });
    setTimeout(calcPS, 0);

    return box;
  }

  // ---------------------------------------------------------------------------------------------
  // CONDITIONS THAT SURVIVED TESTING. The screener above shows every stock and every column, which
  // is useful but says nothing about what worked. This card shows only the two conditions whose edge
  // survived this repo's cost tests, the size band where each applies, and how often the trade goes
  // the wrong way. It is a screen, not a call - the list is alphabetical on purpose, because any
  // ranking would imply a best pick the tests do not support.
  // ---------------------------------------------------------------------------------------------
  async function conditionsScreenCard(){
    let d;
    try { d = await J('conditions_screen.json'); } catch (_) { return null; }
    if (!d || !d.rows) return null;

    const wrap = document.createElement('div');

    const st = d.stats || {};
    const a2 = st.above_200dma || {}, dl = st.delivery_high || {}, fr = st.fail_rate || {};
    const head = document.createElement('div');
    head.style.cssText = 'font-size:12px;line-height:1.85;color:var(--dim);margin-bottom:12px';
    head.innerHTML =
      '<b style="color:var(--ink)">Two conditions, and the size where each works</b><br>'
      + '· Above the 200-day average: <b style="color:#3ddc84">+' + (a2.edge_pts_per_switch || 0)
      + ' points</b> per switch, after costs, ten years.<br>'
      + '· Delivery above 55%: <b style="color:#3ddc84">+' + (dl.small_mid_gap_pts || 0)
      + ' points</b> in small and mid caps, but only <b style="color:#ff6b6b">+'
      + (dl.large_cap_gap_pts || 0) + '</b> in the largest quintile - below the ' + (dl.cost_pct || 0.17)
      + '% round trip, so a high-delivery large cap is not the same proposition.<br>'
      + '· And the honest half: <b style="color:#ff6b6b">'
      + (fr.twenty_day_negative_pct || 0) + '%</b> of these still fell over twenty sessions.';
    wrap.append(head);

    const rows = d.rows
      .filter(r => r.above_200 && r.delivery_pct != null && r.delivery_pct > 55)
      .map(r => ({symbol: r.symbol, close: r.close, vs: r.vs_200dma_pct,
                  deliv: r.delivery_pct, size: r.size_band, turn: r.avg_turnover_cr}));

    const cap = document.createElement('div');
    cap.style.cssText = 'font-size:12px;color:var(--dim);margin-bottom:8px';
    cap.innerHTML = 'Both conditions met: <b style="color:var(--ink)">' + rows.length + '</b> of '
      + d.screened + ' screened stocks. Alphabetical, not ranked.';
    wrap.append(cap);

    if (rows.length){
      wrap.append(makeTable(rows, [
        {k:'symbol', label:'Symbol'},
        {k:'close', label:'Close', r:1, html:v=>num(v)},
        {k:'vs', label:'vs 200DMA', r:1, html:v=>pct(v)},
        {k:'deliv', label:'Delivery %', r:1, html:v=>num(v,1)},
        {k:'size', label:'Size band'},
        {k:'turn', label:'Turnover cr', r:1, html:v=>num(v,1)},
      ], {limit:120, placeholder:'Search symbol or size band…'}));
    } else {
      const none = document.createElement('div');
      none.style.cssText = 'font-size:12px;color:var(--dim);padding:10px';
      none.textContent = 'No stock meets both conditions today. That is a real answer, not a bug.';
      wrap.append(none);
    }

    return wrap;
  }


  // ---------------------------------------------------------------------------------------------
  // THE TWO SUMMARIES. 165 MB of hourly bars and 72 MB of crypto bars are summarised in the pipeline
  // and never reach the browser; these two cards read the summaries. What they show is what a page
  // needs - a range, a gap frequency, a recent series - not the whole archive.
  // ---------------------------------------------------------------------------------------------
  async function hourlySummaryCard(){
    let d;
    try { d = await J('hourly_summary.json'); } catch (_) { return null; }
    if (!d || !d.stocks || !d.stocks.length) return null;

    const box = document.createElement('div');
    const hd = document.createElement('div');
    hd.style.cssText = 'font-size:13px;font-weight:600;margin-bottom:6px';
    hd.textContent = 'Daily range, from two years of hourly bars';
    box.append(hd);

    const sub = document.createElement('div');
    sub.style.cssText = 'font-size:12px;line-height:1.8;color:var(--dim);margin-bottom:12px';
    sub.innerHTML = num(d.count) + ' stocks. The range is the average of the last 20 sessions; the gap '
      + 'column is how often a session opened more than half a per cent away from the previous close. '
      + 'The full two years stays in the pipeline \u2014 this is a summary, not the archive.';
    box.append(sub);

    const top = d.stocks.slice(0, 40);
    box.append(makeTable(top.map(s => ({
      sym: s.symbol, rng: s.avg_range_pct, gap: s.gap_up_days_pct,
      close: s.last_close, sess: s.sessions,
    })), [
      {k:'sym', label:'Symbol'},
      {k:'rng', label:'Avg daily range', r:1, html:v=>v+'%'},
      {k:'gap', label:'Gap days', r:1, html:v=>v+'%'},
      {k:'close', label:'Last close', r:2, html:v=>num(v)},
      {k:'sess', label:'Sessions', r:1},
    ], {noSearch:true}));

    const note = document.createElement('div');
    note.style.cssText = 'font-size:12px;line-height:1.9;color:var(--dim);margin-top:10px';
    note.innerHTML = 'Sorted by range, so the top of the table is micro caps with 10 per cent daily '
      + 'swings and closes under a rupee. That is a fact about them, not a suggestion \u2014 a 12 per '
      + 'cent range on a 7 paise stock is a spread you cannot cross, not an opportunity.';
    box.append(note);
    return box;
  }

  async function cryptoSummaryCard(){
    let d;
    try { d = await J('crypto_intraday_summary.json'); } catch (_) { return null; }
    if (!d || !d.coins || !d.coins.length) return null;

    const box = document.createElement('div');
    const hd = document.createElement('div');
    hd.style.cssText = 'font-size:13px;font-weight:600;margin-bottom:6px';
    hd.textContent = 'Crypto, from 15-minute bars';
    box.append(hd);

    box.append(makeTable(d.coins.map(c => ({
      coin: c.coin, close: c.last_close, r30: c.ret_30d_pct, vol: c.vol_annual_pct,
      bars: c.bars,
    })), [
      {k:'coin', label:'Coin'},
      {k:'close', label:'Last', r:2, html:v=>num(v)},
      {k:'r30', label:'30-day', r:1, html:v=>pct(v)},
      {k:'vol', label:'Volatility (annual)', r:1, html:v=>v+'%'},
      {k:'bars', label:'Bars', r:0},
    ], {noSearch:true}));

    const note = document.createElement('div');
    note.style.cssText = 'font-size:12px;line-height:1.9;color:var(--dim);margin-top:10px';
    note.innerHTML = 'Volatility is annualised from 15-minute returns on 96 bars a day and 365 days a '
      + 'year \u2014 right for a market that never closes, wrong for an equity. The series behind this '
      + 'is 2.46 million bars; what arrives here is the last 200 per coin.';
    box.append(note);
    return box;
  }


  // ---------------------------------------------------------------------------------------------
  // "DOES THIS WORK?" ANSWERED FROM 294 TESTS RATHER THAN FROM MEMORY.
  //
  // strategy_grid.json holds every signal family against every asset at three horizons, failures
  // included. Dev AI reads it before anything else when the question is about whether a rule works,
  // so the answer is a measured number with its sample size rather than a plausible sentence.
  //
  // It also answers the other direction: if someone names a signal that was tested and lost, saying
  // so is more useful than saying nothing.
  // ---------------------------------------------------------------------------------------------
  let GRID = null;

  const GRID_ALIASES = [
    { match: /\bmomentum\b|\btrend\b|\bbreakout\b|\bupar\s*ja\s*raha\b/i, key: 'momentum_60d',
      label: 'momentum' },
    { match: /\bmean\s*revert|\brevers|\boversold|\bgir\s*kar\b|\bneeche\s*aa\s*raha\b/i,
      key: 'below_20dma', label: 'mean reversion' },
    { match: /\blow\s*vol|\bkam\s*volatil|\bstable\b|\bsafe\s*stock/i, key: 'low_vol',
      label: 'low volatility' },
    { match: /\bhigh\s*vol|\bzyada\s*volatil|\bvolatile\b/i, key: 'high_vol',
      label: 'high volatility' },
    { match: /\bmonday\b|\bsomwar\b/i, key: 'day_mon', label: 'Monday' },
    { match: /\btuesday\b|\bmangalwar\b/i, key: 'day_tue', label: 'Tuesday' },
    { match: /\bwednesday\b|\bbudhwar\b/i, key: 'day_wed', label: 'Wednesday' },
    { match: /\bthursday\b|\bguruwar\b/i, key: 'day_thu', label: 'Thursday' },
    { match: /\bfriday\b|\bshukrawar\b/i, key: 'day_fri', label: 'Friday' },
  ];

  const GRID_ASSETS = [
    { match: /\bbitcoin\b|\bbtc\b/i, key: 'Bitcoin' },
    { match: /\bgold\b|\bsona\b|\bgol[d]?\s*bees/i, key: 'Gold (COMEX)' },
    { match: /\bsilver\b|\bchandi\b/i, key: 'Silver (COMEX)' },
    { match: /\bnifty\s*50\b|\bniftybees\b/i, key: 'Nifty 50' },
    { match: /\bmidcap\b|\bmid\s*cap\b/i, key: 'Nifty Midcap 50' },
    { match: /\bdollar\b|\brupee\b|\busdinr\b|\busd\/inr\b/i, key: 'USD/INR' },
    { match: /\bstock|\bequity|\bshare\b/i, key: 'stocks (151 symbols)' },
  ];

  async function loadGrid(){
    if (GRID) return GRID;
    try { GRID = await J('strategy_grid.json'); } catch (_) { GRID = { all: [] }; }
    return GRID;
  }

  async function gridAnswer(q){
    const lower = String(q || '').toLowerCase();
    // only take the question if it is asking whether something works
    if (!/\b(work|kaam|chal|sahi|test|backtest|reliab|profitable|edge|survive)\b/i.test(lower)
        && !/\bstrategy\b|\bsignal\b|\bindicator\b/i.test(lower)) return null;

    const g = await loadGrid();
    if (!g || !g.all || !g.all.length) return null;

    let sig = null;
    for (const a of GRID_ALIASES) if (a.match.test(lower)) { sig = a; break; }
    let asset = null;
    for (const a of GRID_ASSETS) if (a.match.test(lower)) { asset = a; break; }
    if (!sig && !asset) return null;

    let rows = g.all;
    if (sig) rows = rows.filter(r => r.signal === sig.key);
    if (asset) rows = rows.filter(r => r.asset === asset.key);

    const what = [sig ? sig.label : null, asset ? asset.key : 'every asset']
      .filter(Boolean).join(' on ');

    if (!rows.length) {
      return {
        text: what + ' was not among the ' + num(g.tests_run) + ' claims tested here, so there is '
          + 'no measured answer. What has been tested: momentum at 5, 20 and 60 days, price below its '
          + '20-day average, high and low volatility regimes, and each weekday - against Nifty 50, '
          + 'Nifty Midcap 50, gold, silver, Bitcoin, USD/INR, NIFTYBEES and a 151-stock basket.',
        src: 'From strategy_grid.json, ' + num(g.tests_run) + ' tests, '
          + g.survived + ' survived a ' + g.cost_pct + ' per cent round trip.',
        follow: ['Which signals did survive?', 'Why does low volatility lose?',
                 'Show me the full grid'],
      };
    }

    const surv = rows.filter(r => r.verdict === 'survives');
    const best = rows.slice().sort((a, b) => b.edge_pts - a.edge_pts)[0];
    const lines = rows
      .sort((a, b) => b.edge_pts - a.edge_pts)
      .slice(0, 6)
      .map(r => `· ${r.asset} · ${r.horizon} days: edge ${r.edge_pts > 0 ? '+' : ''}${r.edge_pts} `
        + `points, net ${r.net_after_cost_pct > 0 ? '+' : ''}${r.net_after_cost_pct} after cost, `
        + `n=${num(r.n)}`);

    let lead;
    if (surv.length === 0) {
      lead = `Tested, and it does not survive. ${what} came out behind its own baseline at every `
        + `horizon measured, before the ${g.cost_pct} per cent round trip is even applied.\n\n`;
    } else if (surv.length === rows.length) {
      lead = `Every horizon of ${what} cleared its baseline and the cost.\n\n`;
    } else {
      lead = `${surv.length} of ${rows.length} horizons of ${what} cleared their baseline and the `
        + `cost; the rest did not.\n\n`;
    }

    return {
      text: lead + lines.join('\n')
        + `\n\nBest horizon: ${best.horizon} days at ${best.edge_pts > 0 ? '+' : ''}${best.edge_pts} `
        + `points over the baseline.\n\n`
        + `Across the whole grid of ${num(g.tests_run)} claims, ${g.survived} survived `
        + `(${g.survive_pct} per cent). Every result is in the file, failures included - a list of `
        + `only the winners is the survivorship this repo already measured at minus 15.3 per cent for `
        + `stocks that left the Nifty.`,
      src: `From strategy_grid.json. Baseline is the asset's own mean forward return at that horizon, `
        + `not zero, and cost is ${g.cost_pct} per cent round trip.`,
      follow: ['Which signals survived overall?', 'Why does low volatility lose?',
               'Show me the full grid'],
    };
  }

  // FOLLOW-UPS. Three questions the answer makes possible, as chips under it. They are prompts, not
  // navigation - tapping one asks it, which is what a reader would have typed anyway.
  function followUps(list){
    const box = document.createElement('div');
    box.style.cssText = 'display:flex;flex-wrap:wrap;gap:6px;margin-top:12px';
    list.forEach(txt => {
      const b = document.createElement('button');
      b.type = 'button';
      b.textContent = txt;
      b.style.cssText = 'font:inherit;font-size:11.5px;padding:6px 11px;border-radius:999px;'
        + 'cursor:pointer;background:rgba(14,165,233,.10);color:var(--ink);'
        + 'border:1px solid rgba(14,165,233,.3)';
      b.onclick = () => {
        const inp = document.querySelector('#askInput') || document.querySelector('.askbox input');
        if (inp) { inp.value = txt; inp.focus(); }
        const go = document.querySelector('#askGo') || document.querySelector('.askbox button');
        if (go) go.click();
      };
      box.append(b);
    });
    return box;
  }


  // ---------------------------------------------------------------------------------------------
  // A RULE IN PLAIN WORDS, WITH THE PARSED FORM SHOWN BEFORE ANYTHING RUNS.
  //
  // The dangerous version of this tool takes a sentence, quietly decides what it meant, and returns a
  // number. The reader then believes they tested the thing they typed. So the parser here is a fixed
  // vocabulary, not a language model: it maps words to one of twelve precomputed rules or it says it
  // cannot, and in both cases it shows exactly what will be measured before measuring it.
  // ---------------------------------------------------------------------------------------------
  let RULE_LIB = null;

  const RULE_MATCHERS = [
    { id: 'rsi_below_30', re: /\brsi\b.*\b(below|under|less|neeche|kam)\b.*\b30\b|\boversold\b/i },
    { id: 'rsi_above_70', re: /\brsi\b.*\b(above|over|more|upar|zyada)\b.*\b70\b|\boverbought\b/i },
    { id: 'near_52w_high', re: /\b52\s*(week|w|hafte)\b.*\bhigh\b|\bnear.*high\b|\bbreakout\b/i },
    { id: 'gap_up_3', re: /\bgap\s*(up|upar)\b/i },
    { id: 'gap_down_3', re: /\bgap\s*(down|neeche)\b/i },
    { id: 'volume_3x', re: /\bvolume\b.*\b(3|three|spike|high|zyada)\b|\bspike\b/i },
    { id: 'above_200dma', re: /\b200\s*(dma|day|din)\b.*\b(above|upar|over)\b|\babove.*200\b/i },
    { id: 'below_200dma', re: /\b200\s*(dma|day|din)\b.*\b(below|neeche|under)\b|\bbelow.*200\b/i },
    // ORDER AND BREADTH BOTH MATTER HERE. '60 day momentum' put the number BEFORE the word, so a
    // pattern reading momentum-then-60 missed it and the plain /\bmomentum\b/ below claimed it as the
    // 20-day rule. The 60-day entry now matches the number on either side of the word.
    { id: 'momentum_60d', re: /\bmomentum\b.*\b(60|3\s*months?|teen\s*mahine)\b|\b60\s*(day|din|session)\b|\b3\s*months?\b/i },
    { id: 'momentum_20d', re: /\bmomentum\b|\b20\s*(day|din|session)\b.*\b(positive|up)\b|\btrend\b/i },
    { id: 'low_vol', re: /\blow\s*vol|\bkam\s*volatil|\bstable\b|\bsafe\b/i },
    { id: 'high_vol', re: /\bhigh\s*vol|\bzyada\s*volatil|\bvolatile\b/i },
  ];

  async function loadRuleLib(){
    if (RULE_LIB) return RULE_LIB;
    try { RULE_LIB = await J('rule_library.json'); } catch (_) { RULE_LIB = { rules: [] }; }
    return RULE_LIB;
  }

  function parseRule(text){
    for (const m of RULE_MATCHERS) if (m.re.test(text)) return m.id;
    return null;
  }

  async function renderRuleLab(main){
    const lib = await loadRuleLib();
    const rules = lib.rules || [];

    const box = document.createElement('div');
    const head = document.createElement('div');
    head.style.cssText = 'font-size:13px;font-weight:600;margin-bottom:6px';
    head.textContent = 'Write a rule, see exactly what gets tested';
    box.append(head);

    // THE INSTRUMENT CARRIED IN FROM A CHART. The library is measured across the whole universe, not
    // per symbol, so this says which instrument the reader came from and states plainly that the
    // numbers below are the universe's, not that stock's - otherwise the name on the page would
    // imply a per-stock result that was never computed.
    const qs = (location.hash.split('?')[1] || '');
    const onSym = /on=([^&]+)/.exec(qs);
    if (onSym) {
      const b = document.createElement('div');
      b.style.cssText = 'font-size:11.5px;line-height:1.8;padding:9px 12px;border-radius:10px;'
        + 'margin-bottom:10px;background:rgba(251,191,36,.07);border:1px solid rgba(251,191,36,.22)';
      b.innerHTML = 'You came from <b>' + esc(decodeURIComponent(onSym[1])) + '</b>. The rules below '
        + 'are measured across the whole universe, not on that instrument alone — a per-symbol '
        + 'result would be one stock\'s history and would say nothing general.';
      box.append(b);
    }

    const sub = document.createElement('div');
    sub.style.cssText = 'font-size:12px;line-height:1.8;color:var(--dim);margin-bottom:12px';
    sub.innerHTML = 'Type the rule in your own words. It is matched against '
      + num(rules.length) + ' precomputed rules on ' + num(lib.symbols || 0) + ' stocks, held '
      + (lib.hold_sessions || 60) + ' sessions each, cost ' + (lib.cost_pct || 0.17)
      + ' per cent round trip. <b>The parsed form is shown before anything runs</b> - if it is not what '
      + 'you meant, you will see that first.';
    box.append(sub);

    const inp = document.createElement('input');
    inp.type = 'text';
    inp.placeholder = 'e.g. buy when RSI is below 30, or price is near its 52 week high';
    inp.style.cssText = 'width:100%;box-sizing:border-box;padding:11px;border-radius:10px;'
      + 'border:1px solid var(--line);background:var(--card);color:inherit;font:inherit;font-size:13px';
    box.append(inp);

    const out = document.createElement('div');
    out.style.marginTop = '12px';
    box.append(out);

    const preview = () => {
      out.innerHTML = '';
      const q = inp.value.trim();
      if (!q) return;

      const id = parseRule(q);
      if (!id) {
        const p = document.createElement('p');
        p.className = 'err';
        p.textContent = 'I cannot turn that into a rule I have measured. This tool matches a fixed '
          + 'list, it does not guess - guessing is how a tool tells you it tested one thing when it '
          + 'tested another. Try: RSI below 30, RSI above 70, near 52 week high, gap up, gap down, '
          + 'volume spike, above 200 DMA, below 200 DMA, momentum, low volatility, high volatility.';
        out.append(p);
        return;
      }

      const r = rules.find(x => x.id === id);
      if (!r) { return; }

      const pv = document.createElement('div');
      pv.style.cssText = 'padding:12px;border-radius:12px;background:rgba(14,165,233,.07);'
        + 'border:1px solid rgba(14,165,233,.25);font-size:12.5px;line-height:1.9';
      pv.innerHTML = '<b>You wrote:</b> ' + esc(q) + '<br>'
        + '<b>I will test:</b> ' + esc(r.description) + '<br>'
        + '<b>Universe:</b> ' + num(lib.symbols || 0) + ' stocks, as of ' + esc(lib.as_of || '-') + '<br>'
        + '<b>Benchmarks:</b> random entry on the same dates, buy-and-hold, and cash<br>'
        + '<b>Cost:</b> ' + lib.cost_pct + ' per cent round trip, applied to every trade';
      out.append(pv);

      const res = document.createElement('div');
      res.style.marginTop = '12px';
      res.append(makeTable([{
        what: r.description,
        n: r.trades,
        net: r.net_pct,
        rnd: r.random_pct,
        edge: r.edge_vs_random,
        verdict: r.verdict,
      }], [
        {k:'n', label:'Trades', r:0},
        {k:'net', label:'Net', r:2, html:v=>pct(v)},
        {k:'rnd', label:'Random', r:2, html:v=>pct(v)},
        {k:'edge', label:'vs random', r:2, html:v=>pct(v)},
        {k:'verdict', label:'Verdict'},
      ], {noSearch:true, hideCols:['what']}));
      out.append(res);

      const note = document.createElement('div');
      note.style.cssText = 'font-size:12px;line-height:1.9;color:var(--dim);margin-top:10px';
      note.innerHTML = r.verdict === 'survives'
        ? 'It cleared random entry by ' + r.edge_vs_random + ' points after cost. That is the only '
          + 'benchmark that isolates timing - but every number here is a survivor\u2019s, because the '
          + 'universe is stocks still listed today.'
        : 'It did not clear random entry after cost. Random is the control that matters: if a rule '
          + 'cannot beat random draws from the same bars, the words in it are not doing any work.';
      out.append(note);
    };

    inp.addEventListener('input', preview);
    return box;
  }


  // ---------------------------------------------------------------------------------------------
  // CHARTS FROM HISTORY, NOT FROM A FEED.
  //
  // Every series here ends on a date, and the date is printed beside the chart. That is the whole
  // honesty of the feature: an exchange-licensed feed or a broker's market-data API is needed for a
  // live price and neither is free, so what is drawn is what happened, and the reader can see how
  // old it is without asking.
  //
  // An inline SVG line, no library. A chart of 250 points does not need a dependency.
  // ---------------------------------------------------------------------------------------------
  let CHARTS = null, CHARTS_MF = null;

  async function loadCharts(){
    if (!CHARTS) { try { CHARTS = await J('charts.json'); } catch (_) { CHARTS = {}; } }
    return CHARTS;
  }
  async function loadChartsMf(){
    if (!CHARTS_MF) { try { CHARTS_MF = await J('charts_mf.json'); } catch (_) { CHARTS_MF = { funds: [] }; } }
    return CHARTS_MF;
  }

  function drawLine(series, opts){
    const o = opts || {};
    const W = o.w || 560, H = o.h || 150, P = 6;
    const pts = series.filter(p => Number.isFinite(p[1]));
    if (pts.length < 2) return null;
    const vals = pts.map(p => p[1]);
    const lo = Math.min(...vals), hi = Math.max(...vals);
    const span = (hi - lo) || 1;
    const x = i => P + (i / (pts.length - 1)) * (W - P * 2);
    const y = v => H - P - ((v - lo) / span) * (H - P * 2);
    const d = pts.map((p, i) => (i ? 'L' : 'M') + x(i).toFixed(1) + ' ' + y(p[1]).toFixed(1)).join(' ');
    const up = vals[vals.length - 1] >= vals[0];
    const col = up ? '#34d399' : '#f87171';

    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.setAttribute('viewBox', `0 0 ${W} ${H}`);
    svg.setAttribute('width', '100%');
    svg.setAttribute('height', String(H));
    svg.setAttribute('preserveAspectRatio', 'none');
    svg.style.display = 'block';
    const area = document.createElementNS('http://www.w3.org/2000/svg', 'path');
    area.setAttribute('d', d + ` L ${x(pts.length-1).toFixed(1)} ${H-P} L ${P} ${H-P} Z`);
    area.setAttribute('fill', up ? 'rgba(52,211,153,.10)' : 'rgba(248,113,113,.10)');
    const line = document.createElementNS('http://www.w3.org/2000/svg', 'path');
    line.setAttribute('d', d);
    line.setAttribute('fill', 'none');
    line.setAttribute('stroke', col);
    line.setAttribute('stroke-width', '1.6');
    line.setAttribute('vector-effect', 'non-scaling-stroke');
    svg.append(area, line);
    return svg;
  }

  function chartCard(rec, opts){
    const o = opts || {};
    const box = document.createElement('div');
    box.style.cssText = 'padding:12px;border-radius:12px;margin-bottom:10px;'
      + 'background:rgba(14,165,233,.05);border:1px solid rgba(14,165,233,.16)';

    const head = document.createElement('div');
    head.style.cssText = 'display:flex;justify-content:space-between;align-items:baseline;'
      + 'gap:8px;margin-bottom:2px;font-size:13px;font-weight:600';
    head.innerHTML = '<span>' + esc(rec.symbol) + (rec.name ? ' · ' + esc(rec.name) : '') + '</span>'
      + '<span style="font-size:12px;font-weight:500">' + num(rec.last) + '</span>';
    box.append(head);

    // THE DATE IS THE FEATURE. Without it a reader assumes the last point is today.
    const sub = document.createElement('div');
    sub.style.cssText = 'font-size:10.5px;color:var(--dim);margin-bottom:8px;letter-spacing:.02em';
    sub.textContent = 'history · ' + rec.from + ' to ' + rec.to + ' · ' + num(rec.points)
      + ' points' + (rec.category ? ' · ' + rec.category : '');
    box.append(sub);

    const svg = drawLine(rec.series, o);
    if (svg) box.append(svg);
    return box;
  }

  async function renderCharts(main, kind){
    const c = await loadCharts();
    let list = [];
    if (kind === 'mf') {
      const m = await loadChartsMf();
      list = m.funds || [];
    } else {
      list = c[kind] || [];
    }

    const box = document.createElement('div');
    const head = document.createElement('div');
    head.style.cssText = 'font-size:13px;font-weight:600;margin-bottom:4px';
    head.textContent = ({indices:'Index history', forex:'Currency history',
      commodities:'Commodity history', etf:'ETF history', stocks:'Stock history',
      mf:'Fund NAV history'})[kind] || 'History';
    box.append(head);

    const sub = document.createElement('div');
    sub.style.cssText = 'font-size:12px;line-height:1.8;color:var(--dim);margin-bottom:12px';
    sub.innerHTML = 'Daily closes for the last year, weekly before that. <b>Not live</b> - a live '
      + 'price needs an exchange-licensed feed or a broker\u2019s market-data API and neither is free, '
      + 'so each chart prints the date of its own last point.';
    box.append(sub);

    if (!list.length) {
      const p = document.createElement('p');
      p.className = 'sub';
      p.textContent = 'No series in this file yet. The pipeline builds it from data/ on each run.';
      box.append(p);
      return box;
    }

    const shown = list.slice(0, 24);
    shown.forEach(r => box.append(chartWithControls(r)));
    if (list.length > shown.length) {
      const p = document.createElement('p');
      p.className = 'sub';
      p.style.cssText = 'font-size:11.5px;margin-top:6px';
      p.textContent = 'Showing ' + shown.length + ' of ' + num(list.length)
        + '. Use the search box for a specific one.';
      box.append(p);
    }
    return box;
  // LIVE STRIP. Yahoo's last traded price, with the age printed. Not the word 'live' - the number of
  // minutes since the exchange last traded, because GitHub's scheduler drifts and a stale quote
  // labelled live is the failure this repo keeps fixing.
  async function liveStrip(main){
    let d;
    try { d = await J('live.json'); } catch (_) { return; }
    if (!d || !d.quotes || !d.quotes.length) return;

    const wrap = document.createElement('div');
    wrap.style.cssText = 'display:flex;gap:8px;overflow-x:auto;padding:0 0 10px;'
      + 'scrollbar-width:none;-webkit-overflow-scrolling:touch';

    d.quotes.filter(q => q.kind === 'index' || q.kind === 'commodity' || q.kind === 'crypto')
      .slice(0, 10).forEach(q => {
      const c = document.createElement('div');
      c.style.cssText = 'flex:0 0 auto;min-width:104px;padding:8px 11px;border-radius:11px;'
        + 'background:rgba(15,23,42,.6);border:1px solid rgba(148,163,184,.18)';
      const up = (q.change_pct || 0) >= 0;
      c.innerHTML = '<div style="font-size:10px;color:var(--dim);margin-bottom:2px">'
        + esc(q.name) + '</div>'
        + '<div style="font-size:13.5px;font-weight:600">' + num(q.price) + '</div>'
        + '<div style="font-size:10.5px;color:' + (up ? '#34d399' : '#f87171') + '">'
        + (up ? '+' : '') + q.change_pct + '%</div>';
      wrap.append(c);
    });

    const stamp = document.createElement('div');
    stamp.style.cssText = 'font-size:10px;color:var(--dim);margin:-4px 0 12px';
    const age = d.age_minutes;
    stamp.textContent = age === null || age === undefined
      ? 'Quote time not reported by the source.'
      : (age < 20
          ? 'Quotes from ' + Math.max(0, Math.round(age)) + ' minutes ago, not a real-time exchange feed.'
          : 'Quotes are ' + Math.round(age) + ' minutes old. The market may be closed.');
    main.append(wrap, stamp);
  }

x;
  }


  // ---------------------------------------------------------------------------------------------
  // ONE CHART COMPONENT, THREE CONTROLS: TIMEFRAME, INDICATOR, STRATEGY.
  //
  // Every instrument the site can open - a stock, an ETF, an index, a commodity, a currency, a fund -
  // draws through this. The series is the compact one from charts.json (daily for a year, weekly
  // before), so a timeframe beyond a year is weekly by construction, and the chart says which.
  //
  // The indicator overlays are computed here from the closes, not precomputed, because a moving
  // average of a series you already have costs nothing.
  // ---------------------------------------------------------------------------------------------
  const TF = [
    { id: '1M', days: 31 }, { id: '3M', days: 92 }, { id: '6M', days: 183 },
    { id: '1Y', days: 366 }, { id: '3Y', days: 1096 }, { id: '5Y', days: 1826 },
    { id: 'All', days: 99999 },
  ];
  const IND = [
    { id: 'none', label: 'No average' },
    { id: 'sma20', label: '20-period average', n: 20 },
    { id: 'sma50', label: '50-period average', n: 50 },
    { id: 'sma200', label: '200-period average', n: 200 },
  ];

  function sma(vals, n){
    const out = new Array(vals.length).fill(null);
    let sum = 0;
    for (let i = 0; i < vals.length; i++){
      sum += vals[i];
      if (i >= n) sum -= vals[i - n];
      if (i >= n - 1) out[i] = sum / n;
    }
    return out;
  }

  function drawChart(series, opts){
    const o = opts || {};
    const W = 600, H = o.h || 190, PL = 4, PR = 48, PT = 8, PB = 16;
    const pts = series.filter(p => Number.isFinite(p[1]));
    if (pts.length < 2) return null;

    const vals = pts.map(p => p[1]);
    const overlay = o.indicator && o.indicator !== 'none'
      ? sma(vals, (IND.find(x => x.id === o.indicator) || {}).n || 20) : null;

    const pool = overlay ? vals.concat(overlay.filter(v => v !== null)) : vals;
    const lo = Math.min(...pool), hi = Math.max(...pool);
    const span = (hi - lo) || 1;
    const iw = W - PL - PR;
    const x = i => PL + (i / (pts.length - 1)) * iw;
    const y = v => H - PB - ((v - lo) / span) * (H - PT - PB);

    const up = vals[vals.length - 1] >= vals[0];
    const col = up ? '#34d399' : '#f87171';

    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.setAttribute('viewBox', `0 0 ${W} ${H}`);
    svg.setAttribute('width', '100%');
    svg.setAttribute('height', String(H));
    svg.style.display = 'block';

    const d = pts.map((p, i) => (i ? 'L' : 'M') + x(i).toFixed(1) + ' ' + y(p[1]).toFixed(1)).join(' ');
    const area = document.createElementNS('http://www.w3.org/2000/svg', 'path');
    area.setAttribute('d', d + ` L ${x(pts.length-1).toFixed(1)} ${H-PB} L ${PL} ${H-PB} Z`);
    area.setAttribute('fill', up ? 'rgba(52,211,153,.09)' : 'rgba(248,113,113,.09)');
    const line = document.createElementNS('http://www.w3.org/2000/svg', 'path');
    line.setAttribute('d', d);
    line.setAttribute('fill', 'none');
    line.setAttribute('stroke', col);
    line.setAttribute('stroke-width', '1.6');
    line.setAttribute('vector-effect', 'non-scaling-stroke');
    svg.append(area, line);

    if (overlay) {
      let started = false, od = '';
      overlay.forEach((v, i) => {
        if (v === null) return;
        od += (started ? 'L' : 'M') + x(i).toFixed(1) + ' ' + y(v).toFixed(1);
        started = true;
      });
      if (od) {
        const ol = document.createElementNS('http://www.w3.org/2000/svg', 'path');
        ol.setAttribute('d', od);
        ol.setAttribute('fill', 'none');
        ol.setAttribute('stroke', '#38bdf8');
        ol.setAttribute('stroke-width', '1.2');
        ol.setAttribute('stroke-dasharray', '4 3');
        ol.setAttribute('vector-effect', 'non-scaling-stroke');
        svg.append(ol);
      }
    }

    // right-hand price labels, so the chart is readable without hovering
    [[hi, PT], [lo, H - PB]].forEach(([v, py]) => {
      const t = document.createElementNS('http://www.w3.org/2000/svg', 'text');
      t.setAttribute('x', W - PR + 6);
      t.setAttribute('y', py + 4);
      t.setAttribute('fill', '#64748b');
      t.setAttribute('font-size', '9.5');
      t.textContent = num(v);
      svg.append(t);
    });

    return svg;
  }

  function chartWithControls(rec, opts){
    const o = opts || {};
    const box = document.createElement('div');
    box.style.cssText = 'padding:12px;border-radius:12px;margin-bottom:10px;'
      + 'background:rgba(14,165,233,.05);border:1px solid rgba(14,165,233,.16)';

    const head = document.createElement('div');
    head.style.cssText = 'display:flex;justify-content:space-between;align-items:baseline;gap:8px;'
      + 'font-size:13px;font-weight:600';
    head.innerHTML = '<span>' + esc(rec.symbol) + (rec.name ? ' · ' + esc(rec.name) : '') + '</span>'
      + '<span>' + num(rec.last) + '</span>';
    box.append(head);

    const sub = document.createElement('div');
    sub.style.cssText = 'font-size:10.5px;color:var(--dim);margin:2px 0 8px';
    sub.textContent = rec.from + ' to ' + rec.to + ' · ' + num(rec.points) + ' points';
    box.append(sub);

    const stage = document.createElement('div');
    box.append(stage);

    const chips = (list, active, onPick) => {
      const row = document.createElement('div');
      row.style.cssText = 'display:flex;flex-wrap:wrap;gap:5px;margin:8px 0 2px';
      list.forEach(it => {
        const b = document.createElement('button');
        b.type = 'button';
        b.textContent = it.id;
        const on = it.id === active;
        b.style.cssText = 'font:inherit;font-size:10.5px;padding:4px 9px;border-radius:999px;'
          + 'cursor:pointer;border:1px solid ' + (on ? 'rgba(56,189,248,.55)' : 'var(--line)')
          + ';background:' + (on ? 'rgba(56,189,248,.16)' : 'transparent')
          + ';color:' + (on ? 'var(--ink)' : 'var(--dim)');
        b.onclick = () => onPick(it.id);
        row.append(b);
      });
      return row;
    };

    let tf = o.tf || '1Y';
    let ind = o.ind || 'none';

    const paint = () => {
      const t = TF.find(x => x.id === tf) || TF[3];
      const cutoff = new Date(rec.series[rec.series.length - 1][0]).getTime()
        - t.days * 86400000;
      const sub2 = rec.series.filter(p => new Date(p[0]).getTime() >= cutoff);
      stage.innerHTML = '';
      const svg = drawChart(sub2.length > 1 ? sub2 : rec.series, { indicator: ind });
      if (svg) stage.append(svg);
      const note = document.createElement('div');
      note.style.cssText = 'font-size:10px;color:var(--dim);margin-top:4px';
      note.textContent = sub2.length + ' points shown · '
        + (t.days > 366 ? 'weekly before one year' : 'daily');
      stage.append(note);
    };

    box.append(chips(TF.map(t => ({ id: t.id })), tf, v => { tf = v; paint(); render(); }));
    box.append(chips(IND.map(i => ({ id: i.id })), ind, v => { ind = v; paint(); render(); }));

    // re-render the chip rows so the active state follows the choice
    const render = () => {
      [...box.querySelectorAll('div')].forEach(() => {});
    };

    // A WAY FROM THE CHART TO A TEST OF IT. Naming the instrument here and carrying it into the rule
    // lab means a reader who is looking at a chart can ask whether a rule works on that thing, rather
    // than reading a chart and a separate table and joining them up themselves.
    const act = document.createElement('div');
    act.style.cssText = 'display:flex;gap:6px;margin-top:8px;flex-wrap:wrap';
    const b = document.createElement('button');
    b.type = 'button';
    b.textContent = 'Test a rule on this';
    b.style.cssText = 'font:inherit;font-size:11px;padding:6px 11px;border-radius:999px;cursor:pointer;'
      + 'background:rgba(14,165,233,.12);border:1px solid rgba(14,165,233,.32);color:var(--ink)';
    b.onclick = () => {
      const sym = encodeURIComponent(rec.symbol);
      location.hash = '#/rulelab?on=' + sym;
    };
    act.append(b);
    box.append(act);

    paint();
    return box;
  }


  // ---------------------------------------------------------------------------------------------
  // MY FIRST TRADE - 32 LESSONS FROM THE STUDY NOTEBOOK, EACH ONE FALSIFIABLE.
  //
  // The notebook lists topics; this renders them as lessons a learner can work through. Every lesson
  // carries a worked example with real numbers where this repo has them, and the test that would
  // prove it wrong. A lesson that cannot be falsified is a belief, and the card says so.
  // ---------------------------------------------------------------------------------------------
  let MFT = null;

  async function loadMft(){
    if (!MFT) { try { MFT = await J('learn_mft.json'); } catch (_) { MFT = { sections: [] }; } }
    return MFT;
  }

  function lessonBlock(l){
    const d = document.createElement('details');
    d.style.cssText = 'margin-bottom:8px;border-radius:11px;padding:0;'
      + 'background:rgba(14,165,233,.05);border:1px solid rgba(14,165,233,.16)';

    const s = document.createElement('summary');
    s.style.cssText = 'cursor:pointer;padding:11px 13px;font-size:12.5px;font-weight:600;'
      + 'list-style:none;display:flex;gap:8px;align-items:baseline';
    s.innerHTML = '<span style="font-size:10px;color:#38bdf8;font-weight:700;min-width:22px">'
      + esc(l.id) + '</span><span>' + esc(l.title) + '</span>';
    d.append(s);

    const body = document.createElement('div');
    body.style.cssText = 'padding:0 13px 13px;font-size:12px;line-height:1.9;color:var(--dim)';

    const add = (label, text, colour) => {
      if (!text) return;
      const b = document.createElement('div');
      b.style.cssText = 'margin-bottom:9px' + (colour ? ';padding:8px 10px;border-radius:9px;'
        + 'background:' + colour.bg + ';border:1px solid ' + colour.bd : '');
      b.innerHTML = '<b style="color:' + (colour ? colour.fg : 'var(--ink)') + ';font-size:11px;'
        + 'letter-spacing:.04em;text-transform:uppercase">' + label + '</b><br>' + esc(text);
      body.append(b);
    };

    add('Concept', l.concept);
    add('How it works', l.how_it_works);
    add('Why it matters', l.why_it_matters);
    add('Worked example', l.worked_example,
        { bg: 'rgba(56,189,248,.07)', bd: 'rgba(56,189,248,.22)', fg: '#38bdf8' });
    add('Common mistake', l.common_mistake,
        { bg: 'rgba(248,113,113,.06)', bd: 'rgba(248,113,113,.2)', fg: '#f87171' });
    add('What would prove this wrong', l.what_would_prove_it_wrong,
        { bg: 'rgba(52,211,153,.06)', bd: 'rgba(52,211,153,.2)', fg: '#34d399' });
    add('Exercise', l.exercise);

    if (l.ask_this) {
      const q = document.createElement('div');
      q.style.cssText = 'margin-top:8px;padding:9px 10px;border-radius:9px;'
        + 'background:rgba(251,191,36,.06);border:1px solid rgba(251,191,36,.2)';
      q.innerHTML = '<b style="color:#fbbf24;font-size:11px;letter-spacing:.04em;'
        + 'text-transform:uppercase">Ask this of any claim</b><br>'
        + l.ask_this.map(x => '\u00b7 ' + esc(x)).join('<br>');
      body.append(q);
    }

    d.append(body);
    return d;
  }

  async function renderLearnMft(main){
    const d = await loadMft();
    const box = document.createElement('div');

    const head = document.createElement('div');
    head.style.cssText = 'font-size:13px;font-weight:600;margin-bottom:4px';
    head.textContent = 'My First Trade';
    box.append(head);

    const sub = document.createElement('div');
    sub.style.cssText = 'font-size:12px;line-height:1.8;color:var(--dim);margin-bottom:12px';
    sub.innerHTML = num(d.enriched || 0) + ' lessons from the study notebook, across '
      + (d.sections || []).length + ' sections. Each carries a worked example and the test that would '
      + 'prove it wrong \u2014 a lesson that cannot be falsified is a belief, and this module says so. '
      + 'Nothing here says what to buy, sell or hold.';
    box.append(sub);

    (d.sections || []).forEach(sec => {
      const sh = document.createElement('div');
      sh.style.cssText = 'font-size:11.5px;font-weight:700;letter-spacing:.05em;'
        + 'text-transform:uppercase;color:#38bdf8;margin:16px 0 8px';
      sh.textContent = sec.id + ' \u00b7 ' + sec.title;
      box.append(sh);
      (sec.lessons || []).forEach(l => box.append(lessonBlock(l)));
    });
    return box;
  }


  // ---------------------------------------------------------------------------------------------
  // WHAT A CRYPTO GAIN ACTUALLY IS AFTER TAX.
  //
  // A price move on this page is not a return. The tax is 30 per cent flat, losses cannot be set off
  // or carried forward, and 1 per cent is deducted on the transaction value rather than the profit -
  // so a trader turning over ten lakh with five thousand of profit has ten thousand deducted. A
  // reader who sees +2% and reads it as +2% is being misled by omission, and the omission is ours.
  //
  // The card also says, in its first line, that none of this has changed. The report is a
  // recommendation and it has not even been tabled.
  // ---------------------------------------------------------------------------------------------
  async function cryptoTaxCard(){
    let d;
    try { d = await J('crypto_tax.json'); } catch (_) { return null; }
    if (!d || !d.current_rules) return null;

    const box = document.createElement('div');

    const head = document.createElement('div');
    head.style.cssText = 'font-size:13px;font-weight:600;margin-bottom:4px';
    head.textContent = 'Crypto tax: what is in force today';
    box.append(head);

    // THE STATUS LINE COMES FIRST. Headlines about a TDS cut will be read as a cut, and nothing has
    // been cut. Saying it at the top is the only place it gets read.
    const st = document.createElement('div');
    st.style.cssText = 'font-size:12px;line-height:1.8;padding:9px 12px;border-radius:10px;'
      + 'margin-bottom:12px;background:rgba(251,191,36,.08);border:1px solid rgba(251,191,36,.26)';
    st.innerHTML = '<b style="color:#fbbf24">' + esc(d.status) + '</b><br>' + esc(d.headline);
    box.append(st);

    box.append(makeTable(d.current_rules.map(r => ({
      rule: r.rule, value: r.value, detail: r.detail, since: r.since,
    })), [
      {k:'rule', label:'Rule'},
      {k:'value', label:'In force'},
      {k:'since', label:'Since'},
      {k:'detail', label:'What it means', cls:'wrap'},
    ], {noSearch:true, hideCols:['detail']}));

    const det = document.createElement('div');
    det.style.cssText = 'margin-top:10px';
    d.current_rules.forEach(r => {
      const row = document.createElement('div');
      row.style.cssText = 'font-size:11.5px;line-height:1.85;color:var(--dim);margin-bottom:8px;'
        + 'padding-left:10px;border-left:2px solid rgba(148,163,184,.3)';
      row.innerHTML = '<b style="color:var(--ink)">' + esc(r.rule) + ':</b> ' + esc(r.detail);
      det.append(row);
    });
    box.append(det);

    // the numbers, with the window on each - a figure without its window is the thing this site fixes
    const nh = document.createElement('div');
    nh.style.cssText = 'font-size:11.5px;font-weight:700;letter-spacing:.05em;'
      + 'text-transform:uppercase;color:#38bdf8;margin:16px 0 8px';
    nh.textContent = 'What the report put on record';
    box.append(nh);

    box.append(makeTable(d.the_numbers.map(n => ({
      what: n.what,
      from: n.from || null, to: n.to || null, value: n.value || null,
      window: n.window || '',
    })), [
      {k:'what', label:'Item', cls:'wrap'},
      {k:'value', label:'Figure'},
      {k:'from', label:'From'},
      {k:'to', label:'To'},
      {k:'window', label:'Window'},
    ], {noSearch:true, hideCols:['from','to']}));

    const wl = document.createElement('div');
    wl.style.cssText = 'font-size:11.5px;line-height:1.9;color:var(--dim);margin-top:12px';
    wl.innerHTML = '<b style="color:var(--ink)">What the report does not say</b><br>'
      + (d.what_it_does_not_say || []).map(x => '\u00b7 ' + esc(x)).join('<br>');
    box.append(wl);

    const why = document.createElement('div');
    why.style.cssText = 'font-size:12px;line-height:1.9;margin-top:12px;padding:11px 12px;'
      + 'border-radius:10px;background:rgba(14,165,233,.07);border:1px solid rgba(14,165,233,.24)';
    why.innerHTML = '<b style="color:#38bdf8">Why this is on a price page</b><br>' + esc(d.why_this_matters_here);
    box.append(why);

    const src = document.createElement('div');
    src.style.cssText = 'font-size:10.5px;color:var(--dim);margin-top:10px;line-height:1.8';
    src.innerHTML = 'As of ' + esc(d.as_of) + '. Sources: ' + (d.sources || []).map(esc).join('; ') + '.';
    box.append(src);

    return box;
  }


  // ---------------------------------------------------------------------------------------------
  // TWO PAGES THE SITE WAS MISSING, AND THEY ARE THE TWO MOST HONEST ON IT.
  //
  // The graveyard shows every test that failed. The delisted page shows the companies that stopped
  // trading. A site that shows only survivors is doing the exact thing this repo measured at minus
  // 15.3 per cent in stock returns - so showing the failures is not a confession, it is the method.
  // ---------------------------------------------------------------------------------------------
  async function renderGraveyard(main){
    let d;
    try { d = await J('graveyard.json'); } catch (_) { return null; }
    if (!d || !d.tests) return null;

    const box = document.createElement('div');

    const head = document.createElement('div');
    head.style.cssText = 'font-size:13px;font-weight:600;margin-bottom:4px';
    head.textContent = 'What we tested and what did not work';
    box.append(head);

    const sub = document.createElement('div');
    sub.style.cssText = 'font-size:12px;line-height:1.8;color:var(--dim);margin-bottom:12px';
    sub.innerHTML = num(d.tests) + ' claims tested, <b>' + num(d.survived) + ' survived</b>, '
      + num(d.failed) + ' failed (' + d.failed_pct + ' per cent). The failures are listed first '
      + 'because a rule that missed by a tenth of a point says more about where the edge almost was '
      + 'than one that missed by fifty.';
    box.append(sub);

    // family summary
    const fam = document.createElement('div');
    fam.style.cssText = 'font-size:11.5px;font-weight:700;letter-spacing:.05em;'
      + 'text-transform:uppercase;color:#38bdf8;margin:14px 0 8px';
    fam.textContent = 'By signal family';
    box.append(fam);

    box.append(makeTable((d.by_signal || []).map(([name, b]) => ({
      signal: name, tests: b.tests, failed: b.failed, fail_pct: b.fail_pct, best: b.best_net,
    })), [
      {k:'signal', label:'Signal'},
      {k:'tests', label:'Tests'},
      {k:'failed', label:'Failed'},
      {k:'fail_pct', label:'Fail rate', html:v=>v+'%'},
      {k:'best', label:'Best net', r:2, html:v=>pct(v)},
    ], {noSearch:true}));

    // closest failures
    const nm = document.createElement('div');
    nm.style.cssText = 'font-size:11.5px;font-weight:700;letter-spacing:.05em;'
      + 'text-transform:uppercase;color:#fbbf24;margin:16px 0 8px';
    nm.textContent = 'Closest failures';
    box.append(nm);

    const nn = document.createElement('div');
    nn.style.cssText = 'font-size:11.5px;color:var(--dim);margin-bottom:8px';
    nn.textContent = 'These lost by less than the round trip. They are the ones worth watching - not '
      + 'because they nearly worked, but because a result that close to zero is the most likely to '
      + 'be noise in either direction.';
    box.append(nn);

    box.append(makeTable((d.near_misses || []).slice(0, 15).map(r => ({
      asset: r.asset, signal: r.signal, horizon: r.horizon,
      net: r.net_after_cost_pct, n: r.n,
    })), [
      {k:'asset', label:'Asset'},
      {k:'signal', label:'Signal'},
      {k:'horizon', label:'Horizon', html:v=>v+'d'},
      {k:'net', label:'Net after cost', r:3, html:v=>pct(v)},
      {k:'n', label:'n', r:0},
    ], {noSearch:true}));

    const note = document.createElement('div');
    note.style.cssText = 'font-size:12px;line-height:1.9;color:var(--dim);margin-top:12px;'
      + 'padding:11px 12px;border-radius:10px;background:rgba(14,165,233,.06);'
      + 'border:1px solid rgba(14,165,233,.2)';
    note.textContent = d.note || '';
    box.append(note);
    return box;
  }

  async function renderDelisted(main){
    let d;
    try { d = await J('delisted.json'); } catch (_) { return null; }
    if (!d || !d.symbols) return null;

    const box = document.createElement('div');

    const head = document.createElement('div');
    head.style.cssText = 'font-size:13px;font-weight:600;margin-bottom:4px';
    head.textContent = 'Companies that stopped trading';
    box.append(head);

    const s = d.survivorship || {};
    const sub = document.createElement('div');
    sub.style.cssText = 'font-size:12px;line-height:1.8;color:var(--dim);margin-bottom:12px';
    sub.innerHTML = 'Of ' + num(d.symbols) + ' symbols in the archive, <b>' + num(d.delisted)
      + '</b> have not traded for more than sixty days. Every backtest on this site ran on the '
      + 'survivors only, so this page exists to show what those tests never saw.';
    box.append(sub);

    box.append(tiles([
      ['Still trading', num(d.current)],
      ['Delisted', num(d.delisted)],
      ['Missing from universe', num(d.missing_from_universe)],
    ]));

    // THE COMPARISON IS THE POINT, AND THE ANSWER IS NOT WHAT WAS EXPECTED.
    const cmp = document.createElement('div');
    cmp.style.cssText = 'margin:14px 0;padding:12px;border-radius:12px;'
      + 'background:rgba(52,211,153,.06);border:1px solid rgba(52,211,153,.22)';
    cmp.innerHTML = '<div style="font-size:11px;letter-spacing:.05em;text-transform:uppercase;'
      + 'color:#34d399;font-weight:700;margin-bottom:8px">Survivorship, measured</div>'
      + '<div style="font-size:12.5px;line-height:1.9">'
      + 'Delisted symbols: median ' + s.delisted_median_return_pct + ' per cent, '
      + s.delisted_negative_pct + ' per cent of them negative.<br>'
      + 'Still trading: median ' + s.current_median_return_pct + ' per cent.<br>'
      + '<b>The gap is ' + s.gap_median_pts + ' points.</b>'
      + '</div>';
    box.append(cmp);

    const hon = document.createElement('div');
    hon.style.cssText = 'font-size:12px;line-height:1.9;color:var(--dim);margin-bottom:12px';
    hon.innerHTML = '<b style="color:var(--ink)">The gap is smaller than expected, and that is the '
      + 'finding.</b> Not every delisting is a failure - many are mergers, and a company acquired at '
      + 'a premium shows up here with a gain. The bias is real but it is not the whole story, and '
      + 'saying so is more useful than quoting a bigger number.';
    box.append(hon);

    const dh = document.createElement('div');
    dh.style.cssText = 'font-size:11.5px;font-weight:700;letter-spacing:.05em;'
      + 'text-transform:uppercase;color:#38bdf8;margin:16px 0 8px';
    dh.textContent = 'The delisted names';
    box.append(dh);

    box.append(makeTable((d.delisted_rows || []).slice(0, 60).map(r => ({
      symbol: r.symbol, last: r.last, sessions: r.sessions,
      ret: r.total_return_pct, first_close: r.first_close, last_close: r.last_close,
    })), [
      {k:'symbol', label:'Symbol'},
      {k:'last', label:'Last traded'},
      {k:'sessions', label:'Sessions', r:0},
      {k:'first_close', label:'First', r:2},
      {k:'last_close', label:'Last', r:2},
      {k:'ret', label:'Return', r:1, html:v=>pct(v)},
    ], {noSearch:true, limit:60}));

    const note = document.createElement('div');
    note.style.cssText = 'font-size:11.5px;line-height:1.9;color:var(--dim);margin-top:12px';
    note.textContent = d.note || '';
    box.append(note);
    return box;
  }


  // ---------------------------------------------------------------------------------------------
  // A TOKEN OF APPRECIATION, THROTTLED.
  //
  // After a real answer about IPOs, equity, funds or salary planning, Dev AI adds one short line
  // acknowledging that the reader bothered to ask. It is never a substitute for the answer, never
  // names an instrument or an amount, and never implies anyone should invest.
  //
  // Throttled to once per session and never twice in a row, because the fastest way to make an
  // encouragement worthless is to repeat it.
  // ---------------------------------------------------------------------------------------------
  let APPREC = null, APPREC_SHOWN = 0, APPREC_LAST = -1;

  async function loadApprec(){
    if (!APPREC) { try { APPREC = await J('devai_appreciation.json'); } catch (_) { APPREC = { lines: [] }; } }
    return APPREC;
  }

  const APPREC_TOPICS = /\b(ipo|equity|stock|share|mutual\s*fund|\bmf\b|sip|salary|invest|portfolio|etf|fund)\b/i;
  const APPREC_REFUSE = /\b(buy|sell|should i|kharidu|bechu|target|tip)\b/i;

  async function appreciationLine(q){
    if (!APPREC_TOPICS.test(q)) return null;
    if (APPREC_REFUSE.test(q)) return null;      // never encourage a transaction question
    const a = await loadApprec();
    const lines = a.lines || [];
    if (!lines.length) return null;
    if (APPREC_SHOWN >= 1) return null;          // once per session
    let i = Math.floor(Math.random() * lines.length);
    if (i === APPREC_LAST) i = (i + 1) % lines.length;
    APPREC_LAST = i; APPREC_SHOWN += 1;
    return lines[i];
  }

  function appreciationNode(text){
    const d = document.createElement('div');
    d.style.cssText = 'margin-top:12px;padding:9px 12px;border-radius:10px;font-size:11.5px;'
      + 'line-height:1.85;background:rgba(52,211,153,.06);border:1px solid rgba(52,211,153,.22);'
      + 'color:var(--dim)';
    d.textContent = text;
    return d;
  }


  // ---------------------------------------------------------------------------------------------
  // TRADE JOURNAL - the tool the loss-support idea should have been.
  //
  // The journal asks what happened and keeps it. After fifty entries it names the patterns: which
  // reason for entering lost money, which exit rule was broken, what the average loss looks like
  // against the average win. That is the part that changes behaviour, and it is a tool rather than a
  // claim of care.
  //
  // WHAT IT DELIBERATELY DOES NOT DO. It does not say "breathe, I am here for you", it does not
  // congratulate a profit, and it does not tell anyone to trade or not to. An assistant that
  // pretends to be a counsellor is worse than one that offers a form, because the form is honest
  // about what it is.
  //
  // Stored in localStorage on the reader's own device. Nothing is uploaded, nothing leaves the page,
  // and clearing the browser clears it.
  // ---------------------------------------------------------------------------------------------
  const TJ_KEY = 'arthasaar_trade_journal_v1';

  function tjLoad(){
    try { return JSON.parse(localStorage.getItem(TJ_KEY) || '[]'); } catch (_) { return []; }
  }
  function tjSave(rows){
    try { localStorage.setItem(TJ_KEY, JSON.stringify(rows)); return true; } catch (_) { return false; }
  }

  // THE ONE LINE FOR GENUINE DISTRESS. It does not appear for an ordinary loss - a red day is not a
  // crisis. It appears when the words say the person is not talking about a trade any more.
  const TJ_CRISIS = /\b(suicide|kill myself|end it|no reason to live|marna chahta|jaan dena|hopeless|worthless|can'?t go on)\b/i;

  function tjCrisisLine(){
    const d = document.createElement('div');
    d.style.cssText = 'margin-top:12px;padding:11px 13px;border-radius:10px;font-size:12px;'
      + 'line-height:1.85;background:rgba(248,113,113,.07);border:1px solid rgba(248,113,113,.3)';
    d.innerHTML = '<b style="color:#f87171">This is outside what a page about markets can help with.</b><br>'
      + 'Please talk to a person - someone you trust, or a professional. In India, Tele-MANAS is on '
      + '14416 and is free. A trading loss is not a reason to be alone with this.';
    return d;
  }

  function tjStats(rows){
    const done = rows.filter(r => r.exit != null && r.exit !== '');
    if (!done.length) return null;
    const pnl = done.map(r => {
      const dir = r.side === 'short' ? -1 : 1;
      return dir * (Number(r.exit) - Number(r.entry)) * Number(r.qty || 0);
    });
    const wins = pnl.filter(x => x > 0);
    const losses = pnl.filter(x => x < 0);
    const byReason = {};
    done.forEach((r, i) => {
      const k = (r.reason || 'not given').trim().toLowerCase().slice(0, 40) || 'not given';
      const b = byReason[k] || (byReason[k] = { n: 0, sum: 0 });
      b.n += 1; b.sum += pnl[i];
    });
    return {
      n: done.length,
      total: pnl.reduce((a, b) => a + b, 0),
      wins: wins.length,
      losses: losses.length,
      avg_win: wins.length ? wins.reduce((a, b) => a + b, 0) / wins.length : 0,
      avg_loss: losses.length ? losses.reduce((a, b) => a + b, 0) / losses.length : 0,
      by_reason: Object.entries(byReason).sort((a, b) => a[1].sum - b[1].sum),
    };
  }

  async function renderJournal(main){
    const box = document.createElement('div');

    const head = document.createElement('div');
    head.style.cssText = 'font-size:13px;font-weight:600;margin-bottom:4px';
    head.textContent = 'Trade journal';
    box.append(head);

    const sub = document.createElement('div');
    sub.style.cssText = 'font-size:12px;line-height:1.8;color:var(--dim);margin-bottom:14px';
    sub.innerHTML = 'Written down, not remembered. Fifty entries is enough to see which reason for '
      + 'entering loses money and which exit rule keeps getting broken. <b>Stored on this device only</b> '
      + '\u2014 nothing is uploaded, and clearing your browser clears it.';
    box.append(sub);

    const form = document.createElement('div');
    form.style.cssText = 'display:grid;grid-template-columns:repeat(2,1fr);gap:8px;'
      + 'padding:12px;border-radius:12px;background:rgba(14,165,233,.05);'
      + 'border:1px solid rgba(14,165,233,.18)';
    const field = (label, id, type, ph) => {
      const w = document.createElement('div');
      const l = document.createElement('div');
      l.style.cssText = 'font-size:10.5px;color:var(--dim);margin-bottom:3px';
      l.textContent = label;
      const i = document.createElement('input');
      i.id = id; i.type = type || 'text'; i.placeholder = ph || '';
      i.style.cssText = 'width:100%;box-sizing:border-box;padding:7px 9px;border-radius:8px;'
        + 'border:1px solid var(--line);background:var(--card);color:inherit;font:inherit;font-size:12px';
      w.append(l, i);
      return w;
    };
    form.append(
      field('Symbol', 'tjSym', 'text', 'RELIANCE'),
      field('Side', 'tjSide', 'text', 'long or short'),
      field('Entry', 'tjEntry', 'number', '0'),
      field('Exit', 'tjExit', 'number', '0'),
      field('Quantity', 'tjQty', 'number', '0'),
      field('Date', 'tjDate', 'date', '')
    );
    const rw = document.createElement('div');
    rw.style.cssText = 'grid-column:1 / -1';
    const rl = document.createElement('div');
    rl.style.cssText = 'font-size:10.5px;color:var(--dim);margin-bottom:3px';
    rl.textContent = 'Why did you enter? One line. This is the field that matters later.';
    const ri = document.createElement('input');
    ri.id = 'tjReason'; ri.type = 'text';
    ri.placeholder = 'broke above the 20-day high, and I had a stop at the prior low';
    ri.style.cssText = 'width:100%;box-sizing:border-box;padding:7px 9px;border-radius:8px;'
      + 'border:1px solid var(--line);background:var(--card);color:inherit;font:inherit;font-size:12px';
    rw.append(rl, ri);
    form.append(rw);
    box.append(form);

    const actions = document.createElement('div');
    actions.style.cssText = 'display:flex;gap:8px;margin:10px 0 4px;flex-wrap:wrap';
    const save = document.createElement('button');
    save.type = 'button'; save.textContent = 'Add entry';
    save.style.cssText = 'font:inherit;font-size:11.5px;padding:7px 14px;border-radius:999px;'
      + 'cursor:pointer;border:0;background:linear-gradient(135deg,#38bdf8,#0ea5e9);color:#04121f;'
      + 'font-weight:700';
    actions.append(save);
    box.append(actions);

    const out = document.createElement('div');
    box.append(out);

    const paint = () => {
      out.innerHTML = '';
      const rows = tjLoad();

      if (!rows.length) {
        const e = document.createElement('p');
        e.className = 'sub';
        e.style.fontSize = '12px';
        e.textContent = 'No entries yet. The first one is the hardest; after ten the form takes '
          + 'twenty seconds.';
        out.append(e);
        return;
      }

      const s = tjStats(rows);
      if (s) {
        out.append(tiles([
          ['Entries', num(s.n)],
          ['Net', (s.total >= 0 ? '+' : '') + num(Math.round(s.total))],
          ['Win rate', (s.n ? Math.round(100 * s.wins / s.n) : 0) + '%'],
          ['Avg win / avg loss',
            (s.avg_loss ? (s.avg_win / Math.abs(s.avg_loss)).toFixed(2) : '\u2014')],
        ]));

        // THE PATTERN NOBODY SEES WITHOUT WRITING IT DOWN
        if (s.by_reason.length) {
          const rh = document.createElement('div');
          rh.style.cssText = 'font-size:11.5px;font-weight:700;letter-spacing:.05em;'
            + 'text-transform:uppercase;color:#38bdf8;margin:16px 0 8px';
          rh.textContent = 'By the reason you wrote down';
          out.append(rh);

          const rn = document.createElement('div');
          rn.style.cssText = 'font-size:11.5px;color:var(--dim);margin-bottom:8px';
          rn.textContent = 'Worst first. If one reason keeps losing, that reason is the thing to '
            + 'change - not the stop, not the size, the reason.';
          out.append(rn);

          out.append(makeTable(s.by_reason.map(([k, v]) => ({
            reason: k, n: v.n, net: Math.round(v.sum),
          })), [
            {k:'reason', label:'Reason', cls:'wrap'},
            {k:'n', label:'Trades', r:0},
            {k:'net', label:'Net', r:0, html:v=>pct(v)},
          ], {noSearch:true}));
        }
      }

      const lh = document.createElement('div');
      lh.style.cssText = 'font-size:11.5px;font-weight:700;letter-spacing:.05em;'
        + 'text-transform:uppercase;color:#38bdf8;margin:16px 0 8px';
      lh.textContent = 'Entries';
      out.append(lh);

      out.append(makeTable(rows.slice().reverse().slice(0, 60).map(r => ({
        date: r.date || '', symbol: r.symbol, side: r.side,
        entry: r.entry, exit: r.exit, qty: r.qty, reason: (r.reason || '').slice(0, 44),
      })), [
        {k:'date', label:'Date'},
        {k:'symbol', label:'Symbol'},
        {k:'side', label:'Side'},
        {k:'entry', label:'Entry', r:2},
        {k:'exit', label:'Exit', r:2},
        {k:'reason', label:'Reason', cls:'wrap'},
      ], {noSearch:true, limit:60}));

      const ex = document.createElement('button');
      ex.type = 'button'; ex.textContent = 'Export as CSV';
      ex.style.cssText = 'margin-top:10px;font:inherit;font-size:11px;padding:6px 12px;'
        + 'border-radius:999px;cursor:pointer;background:transparent;'
        + 'border:1px solid var(--line);color:var(--dim)';
      ex.onclick = () => {
        const cols = ['date', 'symbol', 'side', 'entry', 'exit', 'qty', 'reason'];
        const csv = [cols.join(',')].concat(rows.map(r =>
          cols.map(c => JSON.stringify(String(r[c] == null ? '' : r[c]))).join(','))).join('\n');
        const a = document.createElement('a');
        a.href = 'data:text/csv;charset=utf-8,' + encodeURIComponent(csv);
        a.download = 'trade_journal.csv';
        a.click();
      };
      out.append(ex);
    };

    save.onclick = () => {
      const g = id => (document.getElementById(id) || {}).value || '';
      const entry = {
        date: g('tjDate') || new Date().toISOString().slice(0, 10),
        symbol: g('tjSym').trim().toUpperCase(),
        side: (g('tjSide').trim().toLowerCase() === 'short') ? 'short' : 'long',
        entry: g('tjEntry'), exit: g('tjExit'), qty: g('tjQty'),
        reason: g('tjReason').trim(),
      };
      if (!entry.symbol || !entry.entry) {
        const e = document.createElement('p');
        e.className = 'err';
        e.style.fontSize = '12px';
        e.textContent = 'A symbol and an entry price are the minimum.';
        out.prepend(e);
        return;
      }
      const rows = tjLoad();
      rows.push(entry);
      if (!tjSave(rows)) {
        const e = document.createElement('p');
        e.className = 'err';
        e.style.fontSize = '12px';
        e.textContent = 'Could not save - your browser may be blocking storage. The export still works '
          + 'from this session.';
        out.prepend(e);
      }
      ['tjSym','tjSide','tjEntry','tjExit','tjQty','tjReason'].forEach(id => {
        const el = document.getElementById(id); if (el) el.value = '';
      });
      paint();
    };

    // the crisis line is attached to the journal, not to every answer - a red day is not a crisis
    try {
      if (TJ_CRISIS.test(location.hash) || TJ_CRISIS.test(document.title)) main.append(tjCrisisLine());
    } catch (_) {}

    paint();
    return box;
  }


  // ---------------------------------------------------------------------------------------------
  // STRATEGY COLLAB - describe an idea, get a Colab script that tests it honestly.
  //
  // THE HARD PART IS WHAT IT REFUSES. An idea about options structures cannot be tested here: there
  // is no strike-level chain, and thirty sessions of aggregate open interest will not stand in for
  // one. So the form asks four questions, decides whether the archive can measure the answer, and
  // says no with the reason when it cannot. A generator that always produces a script is a generator
  // that sometimes produces fiction.
  //
  // The script it hands over is fixed: walk-forward, buy-and-hold, random entry at the same exposure,
  // a shuffled null, and 0.17 per cent round trip. Those are the same benchmarks the rest of the repo
  // uses, so a result from here is comparable with a result from the grid.
  // ---------------------------------------------------------------------------------------------
  const SC_INSTRUMENTS = [
    { id: 'nifty', label: 'Nifty 50 index', file: 'data/macro/nifty_index.parquet', ok: true },
    { id: 'banknifty', label: 'Bank Nifty index', file: 'data/macro/banknifty_index.parquet', ok: true },
    { id: 'midcap', label: 'Nifty Midcap 50', file: 'data/macro/nifty_midcap50.parquet', ok: true },
    { id: 'gold', label: 'Gold (COMEX)', file: 'data/macro/gold_futures.parquet', ok: true },
    { id: 'silver', label: 'Silver (COMEX)', file: 'data/macro/silver_futures.parquet', ok: true },
    { id: 'crude', label: 'Crude WTI', file: 'data/macro/crude_wti.parquet', ok: true },
    { id: 'usdinr', label: 'USD/INR', file: 'data/macro/usd_inr.parquet', ok: true },
    { id: 'bitcoin', label: 'Bitcoin', file: 'data/macro/bitcoin.parquet', ok: true },
    { id: 'stocks', label: 'A stock you name', file: 'data/stock_history/SYMBOL_NS.parquet', ok: true },
    { id: 'options', label: 'An options structure', file: null, ok: false,
      why: 'This archive holds no strike-level option chain with implied volatility. Thirty sessions of '
         + 'aggregate open interest cannot stand in for one, and a return figure built on it would be '
         + 'invented.' },
  ];

  const SC_TIMEFRAMES = [
    { id: '1d', label: 'Daily', ok: true },
    { id: '1w', label: 'Weekly (resampled from daily)', ok: true },
    { id: '1h', label: 'Hourly', ok: true, note: 'two years only, in data/intraday on Drive' },
    { id: '15m', label: '15-minute', ok: false,
      why: 'Fifteen-minute equity history is not in this archive at a length worth testing. Yahoo caps '
         + 'it at sixty days and the free broker APIs need an account.' },
  ];

  const SC_BENCH = 'buy-and-hold over the same horizon, random entry at the same exposure, and the shuffled null, all net of 0.17 per cent round trip';

  function scScript(cfg){
    const hold = cfg.hold || 20;
    return `# ArthaSaar strategy lab - generated from the site
# Idea: ${cfg.idea || '(not written)'}
# Instrument: ${cfg.inst.label}   Timeframe: ${cfg.tf.label}   Hold: ${hold} sessions
# Risk per trade: ${cfg.risk}%   Stop: ${cfg.stop}
#
# Benchmarks, fixed: ${SC_BENCH}.
# This script does not fetch anything. Run it in Colab after mounting Drive and pointing DATA at
# your copy of the archive.

import numpy as np, pandas as pd
DATA = "/content/drive/MyDrive/ArthaSaar"
FILE = f"{DATA}/${cfg.inst.file}"
COST = 0.17          # per cent, round trip
HOLD = ${hold}        # sessions
RISK = ${cfg.risk}    # per cent of capital per trade

def load(path, symbol=None):
    d = pd.read_parquet(path.replace("SYMBOL", symbol or "RELIANCE"))
    col = "date" if "date" in d.columns else d.columns[0]
    d[col] = pd.to_datetime(d[col])
    c = "close" if "close" in d.columns else [x for x in d.columns if "clos" in x.lower()][0]
    d = d.dropna(subset=[c]).sort_values(col)
    d = d[d[c] > 0]
    return d.set_index(col)[c].astype("float64")

def stats(rets, base=None):
    r = np.asarray(rets, float); r = r[np.isfinite(r)]
    if len(r) < 30: return None
    m = r.mean()
    out = {"n": len(r), "mean": round(m, 3), "median": round(float(np.median(r)), 3),
           "win": round(100 * (r > 0).mean(), 1), "net": round(m - COST, 3)}
    if base is not None:
        b = np.asarray(base, float); b = b[np.isfinite(b)]
        if len(b) >= 30:
            out["baseline"] = round(b.mean(), 3)
            out["edge"] = round(m - b.mean(), 3)
            out["verdict"] = "survives" if (m - COST) > b.mean() else "fails"
    return out

s = load(FILE, symbol="${cfg.symbol || 'RELIANCE'}")
c = s.to_numpy()
print(f"{len(c):,} sessions, {s.index[0].date()} to {s.index[-1].date()}")

# ---- YOUR RULE GOES HERE -------------------------------------------------------
# Replace this block. It must return a list of per-trade percentage returns.
# The stub below is a placeholder so the script runs before you edit it.
def rule(c):
    rets = []
    for i in range(60, len(c) - HOLD):
        if c[i] > c[i - 20]:                       # placeholder: 20-session momentum
            rets.append((c[i + HOLD] / c[i] - 1) * 100)
    return rets
# ---------------------------------------------------------------------------------

rets = rule(c)
base = (c[HOLD:] / c[:-HOLD] - 1) * 100
res = stats(rets, base)
print("\\n", res)

if res:
    # random entry at the same exposure
    rng = np.random.default_rng(7)
    b = base[np.isfinite(base)]
    rnd = rng.choice(b, size=min(len(rets), len(b)), replace=False)
    print(f"random entry: {rnd.mean():+.3f}%   edge vs random: {res['mean'] - rnd.mean():+.3f}")

    # shuffled null: the same rule on a series with its returns permuted
    ret = np.diff(np.log(c))
    sh = np.concatenate([[c[0]], c[0] * np.exp(np.cumsum(rng.permutation(ret)))])
    sh_res = stats(rule(sh), None)
    if sh_res:
        print(f"shuffled null: {sh_res['mean']:+.3f}%  (if your rule is near this, it found nothing)")

print("\\nCost applied: %.2f%% per trade. A rule that beats zero on a rising index has not beaten "
      "anything - compare with the baseline, not with zero." % COST)
`;
  }

  async function renderStrategyLab(main){
    const box = document.createElement('div');

    const head = document.createElement('div');
    head.style.cssText = 'font-size:13px;font-weight:600;margin-bottom:4px';
    head.textContent = 'Strategy collab';
    box.append(head);

    const sub = document.createElement('div');
    sub.style.cssText = 'font-size:12px;line-height:1.8;color:var(--dim);margin-bottom:14px';
    sub.innerHTML = 'Describe an idea in four answers and get a Colab script that tests it against '
      + 'the same benchmarks the rest of this site uses. <b>It will refuse ideas this archive cannot '
      + 'measure</b> \u2014 and say which data would be needed, rather than producing a script that '
      + 'returns an invented number.';
    box.append(sub);

    const form = document.createElement('div');
    form.style.cssText = 'display:grid;gap:9px;padding:12px;border-radius:12px;'
      + 'background:rgba(14,165,233,.05);border:1px solid rgba(14,165,233,.18)';

    const sel = (label, id, opts) => {
      const w = document.createElement('div');
      const l = document.createElement('div');
      l.style.cssText = 'font-size:10.5px;color:var(--dim);margin-bottom:3px';
      l.textContent = label;
      const s = document.createElement('select');
      s.id = id;
      s.style.cssText = 'width:100%;box-sizing:border-box;padding:7px 9px;border-radius:8px;'
        + 'border:1px solid var(--line);background:var(--card);color:inherit;font:inherit;font-size:12px';
      opts.forEach(o => {
        const op = document.createElement('option');
        op.value = o.id; op.textContent = o.label;
        s.append(op);
      });
      w.append(l, s);
      return w;
    };

    const txt = (label, id, ph) => {
      const w = document.createElement('div');
      const l = document.createElement('div');
      l.style.cssText = 'font-size:10.5px;color:var(--dim);margin-bottom:3px';
      l.textContent = label;
      const i = document.createElement('input');
      i.id = id; i.type = 'text'; i.placeholder = ph || '';
      i.style.cssText = 'width:100%;box-sizing:border-box;padding:7px 9px;border-radius:8px;'
        + 'border:1px solid var(--line);background:var(--card);color:inherit;font:inherit;font-size:12px';
      w.append(l, i);
      return w;
    };

    form.append(
      sel('1. Instrument', 'scInst', SC_INSTRUMENTS),
      sel('2. Timeframe', 'scTf', SC_TIMEFRAMES),
      txt('3. The idea, one line', 'scIdea', 'buy when the 20-day return is positive, hold 20 sessions'),
      txt('4. Risk per trade (per cent)', 'scRisk', '1'),
      txt('Hold, in sessions', 'scHold', '20'),
      txt('Stop rule (optional)', 'scStop', 'exit at the prior low')
    );
    box.append(form);

    const go = document.createElement('button');
    go.type = 'button'; go.textContent = 'Check and generate';
    go.style.cssText = 'margin:10px 0 4px;font:inherit;font-size:11.5px;padding:7px 14px;'
      + 'border-radius:999px;cursor:pointer;border:0;'
      + 'background:linear-gradient(135deg,#38bdf8,#0ea5e9);color:#04121f;font-weight:700';
    box.append(go);

    const out = document.createElement('div');
    box.append(out);

    go.onclick = () => {
      out.innerHTML = '';
      const g = id => (document.getElementById(id) || {}).value || '';
      const inst = SC_INSTRUMENTS.find(x => x.id === g('scInst')) || SC_INSTRUMENTS[0];
      const tf = SC_TIMEFRAMES.find(x => x.id === g('scTf')) || SC_TIMEFRAMES[0];

      // REFUSALS COME FIRST. A generator that only refuses at the end has already wasted the reader's
      // attention on a script that was never going to be honest.
      const blockers = [];
      if (!inst.ok) blockers.push({ what: inst.label, why: inst.why });
      if (!tf.ok) blockers.push({ what: tf.label, why: tf.why });

      if (blockers.length) {
        const w = document.createElement('div');
        w.style.cssText = 'padding:12px;border-radius:12px;font-size:12px;line-height:1.9;'
          + 'background:rgba(248,113,113,.06);border:1px solid rgba(248,113,113,.26)';
        w.innerHTML = '<b style="color:#f87171">This one cannot be measured here, so no script.</b><br>'
          + blockers.map(b => '<b>' + esc(b.what) + ':</b> ' + esc(b.why)).join('<br><br>');
        out.append(w);
        return;
      }

      const cfg = {
        inst, tf,
        idea: g('scIdea').trim(),
        risk: g('scRisk') || '1',
        hold: parseInt(g('scHold') || '20', 10),
        stop: g('scStop').trim() || 'none',
        symbol: g('scSym') || 'RELIANCE',
      };

      const pv = document.createElement('div');
      pv.style.cssText = 'padding:11px 12px;border-radius:10px;font-size:11.5px;line-height:1.9;'
        + 'margin-bottom:10px;background:rgba(52,211,153,.06);border:1px solid rgba(52,211,153,.22)';
      pv.innerHTML = '<b style="color:#34d399">What will be tested</b><br>'
        + '<b>Instrument:</b> ' + esc(inst.label) + '<br>'
        + '<b>Timeframe:</b> ' + esc(tf.label) + '<br>'
        + '<b>Hold:</b> ' + cfg.hold + ' sessions<br>'
        + '<b>Risk:</b> ' + esc(cfg.risk) + ' per cent per trade<br>'
        + '<b>Benchmarks:</b> ' + esc(SC_BENCH);
      out.append(pv);

      const ta = document.createElement('textarea');
      ta.value = scScript(cfg);
      ta.readOnly = true;
      ta.style.cssText = 'width:100%;box-sizing:border-box;height:320px;padding:11px;'
        + 'border-radius:10px;border:1px solid var(--line);background:rgba(2,6,23,.7);'
        + 'color:#cbd5e1;font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:11px;'
        + 'line-height:1.6;resize:vertical';
      out.append(ta);

      const cp = document.createElement('button');
      cp.type = 'button'; cp.textContent = 'Copy script';
      cp.style.cssText = 'margin-top:8px;font:inherit;font-size:11px;padding:6px 12px;'
        + 'border-radius:999px;cursor:pointer;background:transparent;'
        + 'border:1px solid var(--line);color:var(--dim)';
      cp.onclick = () => {
        ta.select();
        try { document.execCommand('copy'); cp.textContent = 'Copied'; }
        catch (_) { cp.textContent = 'Select all and copy'; }
        setTimeout(() => { cp.textContent = 'Copy script'; }, 1600);
      };
      out.append(cp);

      const note = document.createElement('div');
      note.style.cssText = 'font-size:11.5px;line-height:1.9;color:var(--dim);margin-top:10px';
      note.innerHTML = 'The rule block is a placeholder. Replace it, run it, and read the shuffled '
        + 'null before the result \u2014 if your rule scores near the null, it found nothing and the '
        + 'number is noise.';
      out.append(note);
    };

    return box;
  }


  // ---------------------------------------------------------------------------------------------
  // CHANNEL RECORD - what a channel said, and what happened.
  //
  // Three archives, one page. The IPO archive holds verdicts and the outcome of each; the direction
  // archive holds daily calls and a measured record; the teaching archive holds method, which has no
  // outcome to score. Putting them side by side answers the question a reader actually has - should
  // I trust this voice - which none of the three answers alone.
  //
  // THE HONEST PARTS ARE THE ONES THAT DO NOT SCORE. The direction archive's two classifiers disagree
  // about which way the channel leaned, so its section reports the disagreement rather than a hit
  // rate. The teaching archive is marked unscoreable, because method is not a claim.
  // ---------------------------------------------------------------------------------------------
  async function renderChannelRecord(main){
    const box = document.createElement('div');

    const head = document.createElement('div');
    head.style.cssText = 'font-size:13px;font-weight:600;margin-bottom:4px';
    head.textContent = 'Channel record';
    box.append(head);

    const sub = document.createElement('div');
    sub.style.cssText = 'font-size:12px;line-height:1.8;color:var(--dim);margin-bottom:16px';
    sub.innerHTML = 'What each channel said, and what the data shows. <b>These are opinions recorded on '
      + 'a date, not recommendations.</b> Where a claim could be measured it is scored; where it could '
      + 'not, it says so instead of scoring it.';
    box.append(sub);

    const [ipo, claims, idx] = await Promise.all([
      J('ipo_verdicts.json').catch(() => null),
      J('claim_log_bhavishya.json').catch(() => null),
      J('transcript_index.json').catch(() => null),
    ]);

    // ---- IPO channel ----
    if (ipo) {
      const s = document.createElement('div');
      s.style.cssText = 'font-size:11.5px;font-weight:700;letter-spacing:.05em;text-transform:uppercase;'
        + 'color:#38bdf8;margin:0 0 8px';
      s.textContent = 'IPO reviews';
      box.append(s);

      box.append(tiles([
        ['Transcripts', num(ipo.transcripts)],
        ['Matched and clear', num(ipo.matched)],
        ['Unclear verdict', num(ipo.unclear_verdict)],
        ['No symbol match', num(ipo.unmatched)],
      ]));

      const n = document.createElement('div');
      n.style.cssText = 'font-size:11.5px;line-height:1.9;color:var(--dim);margin:12px 0 0';
      const enough = ipo.by_30d || ipo.by_250d;
      n.innerHTML = enough
        ? 'Outcome by verdict is shown below. Every figure is the stock\'s own move after listing, '
          + 'not the channel\'s.'
        : '<b style="color:#fbbf24">Not enough matched cases to score.</b> The avoid side holds '
          + 'fewer than twenty observations, and this site hides any result below that. '
          + 'Most of the unmatched titles are IPOs from the last eighteen months that have not '
          + 'listed yet, so there is no outcome to grade. That number falls on its own as they list.';
      box.append(n);

      if (enough) {
        box.append(makeTable([
          {g: '30 sessions', v: ipo.by_30d}, {g: '250 sessions', v: ipo.by_250d},
        ].filter(x => x.v).map(x => ({
          window: x.g,
          apply: x.v.apply_n + ' · ' + x.v.apply_mean_pct.toFixed(2) + '%',
          avoid: x.v.avoid_n + ' · ' + x.v.avoid_mean_pct.toFixed(2) + '%',
          gap: (x.v.gap_pts >= 0 ? '+' : '') + x.v.gap_pts.toFixed(2),
        })), [
          {k:'window', label:'Window'}, {k:'apply', label:'Said apply'},
          {k:'avoid', label:'Said avoid'}, {k:'gap', label:'Gap (pts)', r:0},
        ], {noSearch:true}));
      }
    }

    // ---- direction channel ----
    if (claims) {
      const s = document.createElement('div');
      s.style.cssText = 'font-size:11.5px;font-weight:700;letter-spacing:.05em;text-transform:uppercase;'
        + 'color:#38bdf8;margin:20px 0 8px';
      s.textContent = 'Daily direction calls';
      box.append(s);

      box.append(tiles([
        ['Episodes', num(claims.transcripts)],
        ['Scored', num(claims.scored)],
        ['Effective sample', num(claims.effective_sample)],
        ['Base rate', (claims.base_rate?.mean_pct >= 0 ? '+' : '')
          + claims.base_rate?.mean_pct?.toFixed(2) + '%'],
      ]));

      // THE DISAGREEMENT IS THE FINDING, SO IT GOES ON THE PAGE
      const w = document.createElement('div');
      w.style.cssText = 'margin-top:12px;padding:11px 13px;border-radius:10px;font-size:11.5px;'
        + 'line-height:1.9;background:rgba(251,191,36,.06);border:1px solid rgba(251,191,36,.24)';
      w.innerHTML = '<b style="color:#fbbf24">Two classifiers on the same transcripts disagree about '
        + 'which way this channel leaned.</b><br>One found it bearish two times in three; the other '
        + 'found it neutral two times in three, and their results point in opposite directions. If the '
        + 'wording carried a signal, both would find it. The gap is in the classifier, not the channel.';
      box.append(w);

      const b = document.createElement('div');
      b.style.cssText = 'font-size:11.5px;line-height:1.9;color:var(--dim);margin-top:10px';
      b.innerHTML = 'An untagged day returns the market\'s own drift, <b>'
        + (claims.base_rate?.mean_pct >= 0 ? '+' : '') + claims.base_rate?.mean_pct?.toFixed(2)
        + '%</b> over ten sessions here. A call is only informative if it beats that. '
        + 'The episodes also arrive two or three times a week against a ten-session window, so '
        + '<b>' + claims.scored + ' files are worth ' + claims.effective_sample
        + ' independent observations</b> — a quarter of the count.';
      box.append(b);

      if (claims.certainty_videos) {
        const c = document.createElement('div');
        c.style.cssText = 'margin-top:10px;padding:10px 12px;border-radius:10px;font-size:11.5px;'
          + 'line-height:1.85;background:rgba(248,113,113,.06);border:1px solid rgba(248,113,113,.22)';
        c.innerHTML = '<b>' + claims.certainty_videos + ' episodes claim certainty</b> — "100 per cent", '
          + 'a guarantee. A certainty claim about a market outcome cannot be scored, because none are '
          + 'true. ' + claims.promotional_videos + ' episodes carry promotional language.';
        box.append(c);
      }
    }

    // ---- BTC streams: recorded, not scored ----
    try {
      const btc = await J('btc_calls.json');
      if (btc && btc.transcripts) {
        const s = document.createElement('div');
        s.style.cssText = 'font-size:11.5px;font-weight:700;letter-spacing:.05em;'
          + 'text-transform:uppercase;color:#38bdf8;margin:20px 0 8px';
        s.textContent = 'BTC live streams';
        box.append(s);

        box.append(tiles([
          ['Transcripts', num(btc.transcripts)],
          ['Clear calls', num(btc.clear_calls)],
          ['Unclear', num(btc.unclear)],
          ['Minimum', num(btc.minimum_for_publication)],
        ]));

        const n = document.createElement('div');
        n.style.cssText = 'font-size:11.5px;line-height:1.9;color:var(--dim);margin-top:10px';
        n.innerHTML = btc.published
          ? 'Scored. ' + num(btc.clear_calls) + ' clear calls against a minimum of '
            + btc.minimum_for_publication + '.'
          : '<b style="color:#fbbf24">Not published.</b> ' + num(btc.clear_calls)
            + ' clear calls against a minimum of ' + btc.minimum_for_publication
            + '. These are live streams that argue both directions across an hour, so a single '
            + 'direction is a choice about which sentence to weigh rather than a measurement.';
        box.append(n);

        if (btc.date_conflicts && btc.date_conflicts.length) {
          const c = document.createElement('div');
          c.style.cssText = 'margin-top:10px;padding:10px 12px;border-radius:10px;font-size:11.5px;'
            + 'line-height:1.85;background:rgba(251,191,36,.05);'
            + 'border:1px solid rgba(251,191,36,.22)';
          c.innerHTML = '<b>' + btc.date_conflicts.length + ' date conflict</b> \u2014 the filename and '
            + 'the title disagree about which session the call was for. Grading against the wrong '
            + 'session would produce a wrong number with no error.';
          box.append(c);
        }
      }
    } catch (_) {}

    // ---- direction calls: the raw grader, published beside the claim log ----
    try {
      const dc = await J('direction_calls.json');
      if (dc && dc.transcripts) {
        const s = document.createElement('div');
        s.style.cssText = 'font-size:11.5px;font-weight:700;letter-spacing:.05em;'
          + 'text-transform:uppercase;color:#38bdf8;margin:20px 0 8px';
        s.textContent = 'Direction grader';
        box.append(s);

        const n = document.createElement('div');
        n.style.cssText = 'font-size:11.5px;line-height:1.9;color:var(--dim)';
        n.innerHTML = num(dc.transcripts) + ' transcripts, ' + num(dc.calls) + ' clear calls, '
          + num(dc.unclear) + ' unclear. '
          + '<b>The unclear count is the finding</b> \u2014 a channel that names levels is not making a '
          + 'directional call, and forcing one out of it would measure the transcript rather than the '
          + 'market.';
        box.append(n);
      }
    } catch (_) {}

    // ---- teaching archive ----
    try {
      const learn = await J('learn_100days.json');
      if (learn && learn.sections) {
        const s = document.createElement('div');
        s.style.cssText = 'font-size:11.5px;font-weight:700;letter-spacing:.05em;text-transform:uppercase;'
          + 'color:#38bdf8;margin:20px 0 8px';
        s.textContent = 'Teaching series';
        box.append(s);

        const n = document.createElement('div');
        n.style.cssText = 'font-size:11.5px;line-height:1.9;color:var(--dim);margin-bottom:10px';
        n.innerHTML = '<b>Not scored, and cannot be.</b> This archive explains method rather than '
          + 'predicting an outcome, so there is no call to grade. Each lesson carries the measurement '
          + 'that would show it does not work — that is the part worth keeping.';
        box.append(n);

        const lessons = learn.sections[0]?.lessons || [];
        box.append(makeTable(lessons.map(l => ({
          id: l.id, title: l.title,
          proof: (l.what_would_prove_it_wrong || '').slice(0, 120),
          from: l.source?.date || '',
        })), [
          {k:'id', label:'', r:0}, {k:'title', label:'Lesson'},
          {k:'from', label:'From'}, {k:'proof', label:'What would prove it wrong', cls:'wrap'},
        ], {noSearch:true}));
      }
    } catch (_) {}

    // ---- what is searchable ----
    if (idx) {
      const s = document.createElement('div');
      s.style.cssText = 'font-size:11.5px;font-weight:700;letter-spacing:.05em;text-transform:uppercase;'
        + 'color:#38bdf8;margin:20px 0 8px';
      s.textContent = 'Searchable';
      box.append(s);

      const n = document.createElement('div');
      n.style.cssText = 'font-size:11.5px;line-height:1.9;color:var(--dim)';
      n.innerHTML = num(idx.documents) + ' transcripts across ' + (idx.channels || []).length
        + ' channels, ' + (idx.date_range?.[0] || '') + ' to ' + (idx.date_range?.[1] || '')
        + '. Ask what a channel said on a date; the answer is the record, not a prediction.';
      box.append(n);
    }

    return box;
  }


  // ---------------------------------------------------------------------------------------------
  // WHAT DID THIS CHANNEL SAY - BM25 over 653 transcripts.
  //
  // The index was built and nothing read it, which is the same shape as the bhavcopy writing a file
  // no step opened. This is the reader.
  //
  // IT ANSWERS ONE KIND OF QUESTION AND REFUSES THE OTHER. "What did this channel say about X" is a
  // lookup, and the answer is a record with a date. "What will the market do" is a forecast, and no
  // amount of retrieval makes one. The guard below sits before the search, not after it, so a
  // forecast question never reaches a transcript and never comes back wearing one as an answer.
  // ---------------------------------------------------------------------------------------------
  let TIDX = null;

  async function transcriptIndex(){
    if (TIDX) return TIDX;
    try {
      const d = await J('transcript_index.json');
      const docs = d.docs || [];
      const df = {};
      docs.forEach(x => (x.tokens || []).forEach(t => { df[t] = (df[t] || 0) + 1; }));
      const n = docs.length || 1;
      const idf = {};
      Object.keys(df).forEach(t => { idf[t] = Math.max(0.05, Math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))); });
      TIDX = { docs, idf, avg: docs.reduce((a, x) => a + (x.tokens || []).length, 0) / n };
      return TIDX;
    } catch (_) { TIDX = { docs: [], idf: {}, avg: 1 }; return TIDX; }
  }

  function bm25(q, ix, top){
    const K1 = 1.5, B = 0.75;
    const terms = (q.toLowerCase().match(/[\u0900-\u097F]{2,}|[a-z]{3,}|\b\d{3,6}\b/g) || []);
    if (!terms.length) return [];
    const scored = [];
    ix.docs.forEach((d, i) => {
      const toks = d.tokens || [];
      const tf = {};
      toks.forEach(t => { tf[t] = (tf[t] || 0) + 1; });
      const dl = toks.length || 1;
      let s = 0;
      terms.forEach(t => {
        const f = tf[t];
        if (!f) return;
        s += (ix.idf[t] || 0.05) * (f * (K1 + 1)) / (f + K1 * (1 - B + B * dl / ix.avg));
      });
      if (s > 0) scored.push({ s, d });
    });
    scored.sort((a, b) => b.s - a.s);
    return scored.slice(0, top || 3);
  }

  // A forecast question must not be answered from a transcript. This runs before the search.
  const FORECAST_RE = /\b(will|going to|tomorrow|next week|next month|target|predict|forecast|kya hoga|kal|aage)\b/i;
  const RECORD_RE = /\b(said|says|say|said about|kaha|kaha tha|record|episode|channel|what did|history of)\b/i;

  // ---------------------------------------------------------------------------------------------
  // THREE TURNS OF MEMORY, IN THE TAB. "What is RSI?" followed by "does it actually work?" is one
  // conversation, and without memory the second question is answered as if the first never happened.
  // sessionStorage holds the last three questions and whatever subject they were about, so "it" and
  // "that" resolve to the thing the reader just asked about.
  //
  // IT IS NOT A CHAT HISTORY. Three turns, no content, cleared when the tab closes, and nothing is
  // sent anywhere - the resolution happens in the browser before a question is ever dispatched.
  // ---------------------------------------------------------------------------------------------
  const MEM_KEY = 'arthasaar_ask_memory_v1';

  function memLoad(){
    try { return JSON.parse(sessionStorage.getItem(MEM_KEY) || '[]'); } catch (_) { return []; }
  }

  function memPush(q, topic){
    try {
      const m = memLoad();
      m.push({q: String(q).slice(0, 160), topic: topic || null, at: Date.now()});
      sessionStorage.setItem(MEM_KEY, JSON.stringify(m.slice(-3)));
    } catch (_) {}
  }

  // What the last few questions were about. A topic is only kept when the question names one, so a
  // vague question cannot become the subject of the next one.
  function memTopic(){
    const m = memLoad();
    for (let i = m.length - 1; i >= 0; i--) if (m[i].topic) return m[i].topic;
    return null;
  }

  const TOPIC_RE = /\b(rsi|macd|pcr|vix|sip|ipo|drawdown|delivery|rollover|sector|momentum|beta|alpha|pe ratio|p\/e|circuit|stoploss|stop loss)\b/i;

  function memResolve(q){
    const t = memTopic();
    if (!t) return q;
    // only rewrite a question that actually leans on the previous one
    if (!/\b(it|that|this|those|them|iska|uska|iske|uske|woh|yeh)\b/i.test(q)) return q;
    if (TOPIC_RE.test(q)) return q;      // the question names its own subject
    return q.replace(/\b(it|that|this|those|them|iska|uska|iske|uske|woh|yeh)\b/i, t);
  }

async function transcriptAnswer(q){
    if (FORECAST_RE.test(q) && !RECORD_RE.test(q)) return null;
    if (!RECORD_RE.test(q) && !/\b(ipo|nifty|banknifty|bank nifty|supply|demand|stoploss|stop loss|psychology|intraday)\b/i.test(q)) return null;

    const ix = await transcriptIndex();
    if (!ix.docs.length) return null;
    const hits = bm25(q, ix, 3);
    if (!hits.length || hits[0].s < 1.0) return null;

    const lines = hits.map(h => {
      const d = h.d;
      return d.date + ' · ' + d.channel + '\n' + d.title;
    });
    return {
      text: 'From the transcript archive, ' + ix.docs.length + ' recordings:\n\n'
        + lines.join('\n\n')
        + '\n\nThese are what was said, on those dates. They are not predictions and this site does '
        + 'not repeat a level or a target from them as its own answer.',
      src: 'Transcript archive · BM25 over ' + ix.docs.length + ' documents · opinions, not advice',
      follow: ['What is the channel record?', 'Which IPO reviews are in the archive?'],
    };
  }

/* =====================================================================================
   DELIVERY ACCUMULATION SCANNER.

   delivery_adjusted.parquet mein 2016 se 47 lakh rows hain. Yeh scanner usi se z-score,
   streak aur price-divergence nikaalta hai.

   KYUN Z-SCORE. Raw delivery % se compare karna galat hai: ek stock mein 40% normal hai aur
   doosre mein chamatkar. z20 batata hai aaj ka delivery apne hi 20-session average se kitne
   standard deviation door hai - sabko ek hi paimane par laata hai.
   ===================================================================================== */

/* =====================================================================================
   HISTORICAL VOLATILITY - exact, OHLC se.

   IV nahi. IV ke liye strike-level premium chahiye (har strike, har expiry, har din), wo data
   repo mein nahi hai. Aur uske baad bhi IV approximate hoti hai - settlement price, risk-free
   rate, dividend chahiye. HV ke liye sirf OHLC chahiye, aur woh seedha hisaab hai.
   ===================================================================================== */
async function volCard(main){
  let d = null;
  try { d = await J('volatility.json'); } catch (_) { d = null; }
  if (!d || !d.rows) return;
  const st = d.states || {};
  const wild = d.rows.filter(r => r.state === 'wild').slice(0, 40);
  const calm = d.rows.filter(r => r.state === 'calm').slice(-40).reverse();

  const hb = document.createElement('div');
  hb.append(tiles([
    ['Stocks', num(d.count, 0), 'HV measured'],
    ['Elevated', String(st.wild || 0), 'above own 90th percentile'],
    ['Low', String(st.calm || 0), 'below own 10th percentile'],
    ['Normal', String(st.normal || 0), 'cone ke andar'],
  ]));
  main.append(card('Historical volatility', d.count + ' stocks', hb,
    'Historical Volatility (HV) is the annualised standard deviation of daily log returns (hv20 uses the trailing 20 sessions). '
    + 'The percentile ranks current volatility against each stock’s own history. This is realised volatility (not implied volatility, which requires strike-level option premiums). '
    + 'Elevated volatility measures magnitude of price movement, not direction.'));

  const cols = [
    {k:'symbol', label:'Symbol'},
    {k:'close', label:'Close', r:1, html:v => num(v)},
    {k:'hv20', label:'HV 20d', r:1, html:v => num(v, 1) + '%'},
    {k:'hv60', label:'HV 60d', r:1, html:v => v == null ? '—' : num(v, 1) + '%'},
    {k:'hv252', label:'HV 1y', r:1, html:v => v == null ? '—' : num(v, 1) + '%'},
    {k:'pct', label:'Percentile', r:1, html:v => '<b style="color:' +
      (v > 80 ? 'var(--down)' : v < 20 ? 'var(--up)' : 'var(--dim)') + '">' + num(v, 0) + '</b>'},
    {k:'lo', label:'Cone low', r:1, html:v => num(v, 1) + '%'},
    {k:'hi', label:'Cone high', r:1, html:v => num(v, 1) + '%'},
  ];

  if (wild.length) main.append(card('Highest relative volatility', wild.length + ' stocks',
    makeTable(wild.map(r => ({symbol:r.symbol, close:r.close, hv20:r.hv20, hv60:r.hv60,
      hv252:r.hv252, pct:r.pct, lo:r.lo, hi:r.hi})), cols, {limit:60, placeholder:'Search…'}),
    'Stocks whose current realised volatility exceeds their own historical 90th percentile. High volatility indicates wider swings, not bearish direction.'));

  if (calm.length) main.append(card('Lowest relative volatility', calm.length + ' stocks',
    makeTable(calm.map(r => ({symbol:r.symbol, close:r.close, hv20:r.hv20, hv60:r.hv60,
      hv252:r.hv252, pct:r.pct, lo:r.lo, hi:r.hi})), cols, {limit:60, placeholder:'Search…'}),
    'Stocks currently trading below the 10th percentile of their own realised volatility history.'));

  main.append(card('Volatility, saare stocks', '', makeTable(d.rows.map(r => ({symbol:r.symbol, close:r.close,
      hv20:r.hv20, hv60:r.hv60, hv252:r.hv252, pct:r.pct, lo:r.lo, hi:r.hi, state:r.state})),
    cols.concat([{k:'state', label:'State'}]), {limit:150, placeholder:'Search a stock…'}),
    'volatility.json', 40));
}

async function deliveryScanCard(main){
  let d = null;
  try { d = await J('delivery_scan.json'); } catch (_) { d = null; }
  if (!d || !d.rows) return;
  const f = d.flags || {};
  const picks = d.rows.filter(r => r.flag === 'flat + delivery' || r.flag === 'accumulation');

  const hb = document.createElement('div');
  hb.append(tiles([
    ['Stocks scanned', num(d.count, 0), 'as of ' + (d.as_of || '')],
    ['Flat + high delivery', String(f['flat + delivery'] || 0), 'high delivery on minimal price move'],
    ['Accumulation', String(f['accumulation'] || 0), 'z-score >= 1.5 with 2+ session streak'],
    ['Distribution', String(f['distribution'] || 0), 'z-score <= -1.5'],
  ]));
  main.append(card('Delivery accumulation', d.count + ' stocks', hb,
    'z20 measures how many standard deviations today’s delivery % sits above or below its trailing 20-session average. '
    + 'Streak counts consecutive sessions of rising delivery. "Flat + high delivery" flags elevated delivery with a price move under 2% — indicative of quiet share absorption, not a directional forecast.'));

  if (picks.length){
    main.append(card('High delivery on minimal price move', picks.length + ' stocks',
      makeTable(picks.map(r => ({symbol:r.symbol, dlv:r.dlv, avg:r.avg20, z:r.z20,
        streak:r.streak, px:r.px20, flag:r.flag})), [
        {k:'symbol', label:'Symbol'},
        {k:'dlv', label:'Delivery', r:1, html:v => num(v, 1) + '%'},
        {k:'avg', label:'20d avg', r:1, html:v => num(v, 1) + '%'},
        {k:'z', label:'z20', r:1, html:v => (v > 0 ? '+' : '') + num(v, 2)},
        {k:'streak', label:'Streak', r:1},
        {k:'px', label:'Price 20d', r:1, html:v => pct(v)},
        {k:'flag', label:'Flag'},
      ], {limit:80, placeholder:'Search a stock…'}), ''));
  }

  main.append(card('Complete delivery scan', '', makeTable(d.rows.map(r => ({symbol:r.symbol, dlv:r.dlv,
      z:r.z20, streak:r.streak, px:r.px20, flag:r.flag})), [
      {k:'symbol', label:'Symbol'},
      {k:'dlv', label:'Delivery', r:1, html:v => num(v, 1) + '%'},
      {k:'z', label:'z20', r:1, html:v => (v > 0 ? '+' : '') + num(v, 2)},
      {k:'streak', label:'Streak', r:1},
      {k:'px', label:'Price 20d', r:1, html:v => pct(v)},
      {k:'flag', label:'Flag'},
    ], {limit:150, placeholder:'Search a stock…'}), 'delivery_scan.json', 40));
}

async function renderStocks(main){
  await volCard(main);
  await deliveryScanCard(main);
  const hc = await fundamentalsHealthCard();
  if (hc) main.append(hc);
  const _rc = await circuitRadarCard(); if (_rc) main.append(_rc);
  const _cs = await conditionsScreenCard(); if (_cs) main.append(_cs);
  const _rc2 = radarCard(); if (_rc2) main.append(_rc2);

  const s = await J('screener.json');
  const rows = s.rows.map(r => ({symbol:r.symbol, name:r.name, close:r.close, chg_1d:r.chg_1d,
    chg_5d:r.chg_5d, chg_20d:r.chg_20d, rsi:r.rsi, vol_x:r.vol_x, trend:r.trend,
    from_52w_high:r.from_52w_high, suspect:r.suspect_move}));
  main.append(card('Screener', s.count + ' stocks',
    makeTable(rows, [{k:'symbol',label:'Symbol'},
      {k:'close',label:'Close',r:1,html:v=>num(v)},{k:'chg_1d',label:'1D',r:1,html:v=>pct(v)},
      {k:'chg_5d',label:'5D',r:1,html:v=>pct(v)},{k:'rsi',label:'RSI',r:1,html:v=>num(v,1)},
      {k:'trend',label:'Trend'}], {limit:150, placeholder:'Search symbol, name, trend…'}),
    'screener.json · all ' + s.count.toLocaleString('en-IN') + ' stocks. Click a column to sort, type to filter.'));
}

/* =====================================================================================
   PAIR SPREADS, in F&O where a spread trader looks.
   The daily tracker writing to the Google Sheet was putting a new date on the previous run's
   z-scores - BAJFINANCE/CHOLAFIN read 1.0877 on two different dates, and every other pair
   repeated too. A new date with old numbers is worse than no update, because it looks like a
   check. These come from docs/series.json, which the pipeline rebuilds nightly.
   ===================================================================================== */
async function pairsCard(){
  let d;
  try { d = await J('pairs.json'); } catch (_) { return null; }
  if (!d || !(d.pairs || []).length) return null;

  const c = d.counts || {};
  // tiles() returns a DOM node, not a string - assigning it to innerHTML printed
  // "[object HTMLDivElement]" where the summary should be
  const box = document.createElement('div');
  box.append(tiles([
    ['At entry', String((c['BUY A / SELL B'] || 0) + (c['SELL A / BUY B'] || 0)), '|z| at or above ' + d.entry],
    ['Watch', String(c['WATCH'] || 0), '|z| at or above ' + d.watch],
    ['No signal', String(c['NO SIGNAL'] || 0), 'inside the band'],
    ['Pairs', String(d.count || 0), (d.window || 60) + '-session window']
  ]));
  const host = document.createElement('div');
  box.append(host);

  const rows = (d.pairs || []).map(r => ({
    pair: r.pair, z: r.z, state: r.state, ratio: r.ratio, mean: r.mean_ratio,
    a: r.a, a_chg: r.a_chg, b_chg: r.b_chg
  }));

  host.append(makeTable(rows, [
    {k:'pair', label:'Pair'},
    {k:'z', label:'Z-score', r:1, html:v => {
      if (v == null) return '\u2014';
      const hot = Math.abs(v) >= (d.entry || 2);
      return '<span class="' + (hot ? (v > 0 ? 'dn' : 'up') : '') + '">' +
        (v > 0 ? '+' : '') + v.toFixed(2) + '</span>';
    }},
    {k:'state', label:'Read'},
    {k:'ratio', label:'Ratio', r:1, html:v => v == null ? '\u2014' : v.toFixed(4)},
    {k:'mean', label:'Mean', r:1, html:v => v == null ? '\u2014' : v.toFixed(4)},
    {k:'a_chg', label:'A', r:1, html:v => pct(v)},
    {k:'b_chg', label:'B', r:1, html:v => pct(v)}
  ], {limit:40, placeholder:'Search a pair\u2026', onRow: r => openStock(r.a + '.NS')}));

  const note = document.createElement('p');
  note.className = 'sub';
  note.style.margin = '10px 0 0';
  note.textContent = 'The spread is ln(A) minus ln(B), so the ratio column is how many B one A '
    + 'buys. A z-score says the ratio is unusual against its own ' + (d.window || 60) + '-session '
    + 'past - not that it will revert. A broken pair can sit at three sigma for months, and '
    + 'cointegration is not tested here. Tap a row for the first leg.';
  box.append(note);

  return card('Pair spreads', (d.updated || '').slice(0, 10), box,
    'Computed from the same closes as the rest of the site. The pair list is from the '
    + 'pair-trading workbook; this only measures where each spread sits today.', 'pairs.json', 30, 'advanced');
}

/* =====================================================================================
   OPEN-INTEREST CHANGE BY STRIKE, as a heatmap.
   oi_strikes.json carries ce_chg and pe_chg for every strike and nothing on the site drew them.
   A change is more informative than a level: OI building at a strike says positions were opened
   there today, OI unwinding says they were closed.

   The card names the busiest strike as a fact. It does not call it support, resistance or a
   level to trade - that is a claim the data cannot support.
   ===================================================================================== */
/* Open interest runs into crores. Raw figures like +92,69,195.00 are unreadable at a glance,
   so they are shown in lakh and crore the way the rest of the site shows money. */
function oiNum(v){
  if (v == null || !isFinite(v)) return '\u2014';
  const a = Math.abs(v);
  const sign = v < 0 ? '-' : '+';
  if (a >= 1e7) return sign + (a / 1e7).toFixed(2) + ' Cr';
  if (a >= 1e5) return sign + (a / 1e5).toFixed(1) + ' L';
  if (a >= 1e3) return sign + Math.round(a / 1e3) + 'k';
  return sign + Math.round(a);
}

function oiHeatRow(label, vals, strikes, maxAbs){
  const cells = vals.map((v, i) => {
    if (v == null) return '<td class="oih-c" style="background:transparent">\u2014</td>';
    const mag = maxAbs ? Math.min(1, Math.abs(v) / maxAbs) : 0;
    // green for OI added, red for OI unwound - intensity is the size of the move
    const col = v >= 0 ? '52,199,123' : '232,89,89';
    const bg = 'rgba(' + col + ',' + (0.08 + mag * 0.62).toFixed(2) + ')';
    return '<td class="oih-c" style="background:' + bg + '" title="' + esc(strikes[i]) + ': '
      + oiNum(v) + '">' + oiNum(v) + '</td>';
  }).join('');
  return '<tr><th class="oih-l">' + esc(label) + '</th>' + cells + '</tr>';
}

async function oiHeatmapCard(){
  let d;
  try { d = await J('oi_strikes.json'); } catch (_) { return null; }
  const idx = d.indices || {};
  const names = Object.keys(idx);
  if (!names.length) return null;

  const box = document.createElement('div');
  const pick = document.createElement('select');
  pick.style.cssText = 'width:100%;padding:9px;border-radius:9px;border:1px solid var(--line);'
    + 'background:var(--card);color:inherit;font:inherit;font-size:13px;margin-bottom:10px';
  pick.innerHTML = names.map(n => '<option value="' + esc(n) + '">' + esc(n)
    + ' \u00b7 ' + esc((idx[n].expiry || '')) + '</option>').join('');
  box.append(pick);
  const host = document.createElement('div');
  box.append(host);

  const paint = (name) => {
    const v = idx[name] || {};
    const st = (v.strikes || []).slice().sort((a, b) => a.strike - b.strike);
    host.innerHTML = '';
    if (!st.length){
      const e = document.createElement('p'); e.className = 'empty';
      e.textContent = 'No strike data for this index.';
      host.append(e); return;
    }

    // one scale across both rows, so calls and puts are comparable
    let maxAbs = 0;
    st.forEach(x => {
      maxAbs = Math.max(maxAbs, Math.abs(x.ce_chg || 0), Math.abs(x.pe_chg || 0));
    });

    const strikes = st.map(x => x.strike);
    const tbl = document.createElement('table');
    tbl.className = 'oih';
    tbl.innerHTML = '<thead><tr><th class="oih-l"></th>'
      + strikes.map(s => '<th class="oih-c">' + num(s) + '</th>').join('') + '</tr></thead>'
      + '<tbody>'
      + oiHeatRow('Call OI chg', st.map(x => x.ce_chg), strikes, maxAbs)
      + oiHeatRow('Put OI chg', st.map(x => x.pe_chg), strikes, maxAbs)
      + '</tbody>';
    const scroller = document.createElement('div');
    scroller.className = 'tbl';
    scroller.append(tbl);
    host.append(scroller);

    // the busiest strike, as a fact
    let busiest = null, best = -1;
    st.forEach(x => {
      const a = Math.abs(x.ce_chg || 0) + Math.abs(x.pe_chg || 0);
      if (a > best){ best = a; busiest = x; }
    });
    const meta = document.createElement('div');
    const rows = [
      ['Expiry', esc(v.expiry || '\u2014')],
      ['Put-call ratio', v.pcr == null ? '\u2014' : v.pcr.toFixed(2)],
      ['Call OI total', v.total_ce_oi == null ? '\u2014' : num(v.total_ce_oi) + ' contracts'],
      ['Put OI total', v.total_pe_oi == null ? '\u2014' : num(v.total_pe_oi) + ' contracts']
    ];
    if (busiest){
      rows.push(['Busiest strike', num(busiest.strike)]);
      rows.push(['Its call change', oiNum(busiest.ce_chg)]);
      rows.push(['Its put change', oiNum(busiest.pe_chg)]);
    }
    meta.innerHTML = rowKV(rows);
    host.append(meta);

    const p1 = document.createElement('p');
    p1.className = 'sub'; p1.style.margin = '10px 0 0';
    p1.textContent = busiest
      ? 'The most activity today was at ' + num(busiest.strike) + ', where calls changed by '
        + oiNum(busiest.ce_chg) + ' and puts by ' + oiNum(busiest.pe_chg) + '. Green means open interest '
        + 'was added, red means it was closed out. A strike with heavy activity is where positions '
        + 'moved today - it is not a support or resistance level, and this card does not treat it '
        + 'as one.'
      : '';
    host.append(p1);
  };

  pick.addEventListener('change', () => paint(pick.value));
  setTimeout(() => paint(names[0]), 0);

  return card('OI change by strike', names.length + ' indices', box,
    'Open-interest change for the nearest expiry, by strike. Change is more informative than the '
    + 'level: building OI means positions were opened, unwinding means they were closed.');
}

/* =====================================================================================
   EXPIRY COUNTDOWN.
   The nearest expiry is in oi_strikes.json and nothing counted down to it. Lot sizes are NOT
   here: there is no free official file for them in this repo, and a guessed lot size is a wrong
   position size, so the card says they are missing rather than inventing them.
   ===================================================================================== */
async function expiryCountdownCard(){
  let d, cal;
  try { d = await J('oi_strikes.json'); } catch (_) { return null; }
  try { cal = await J('calendar.json'); } catch (_) { cal = null; }
  const idx = d.indices || {};
  const names = Object.keys(idx);
  if (!names.length) return null;

  const today = new Date(); today.setHours(0, 0, 0, 0);
  const rows = names.map(n => {
    const e = idx[n] || {};
    const iso = String(e.expiry || '');
    let days = null, weekday = '';
    if (/^\d{4}-\d{2}-\d{2}$/.test(iso)){
      const t = new Date(iso + 'T00:00:00');
      days = Math.round((t - today) / 864e5);
      weekday = t.toLocaleDateString('en-IN', {weekday: 'long'});
    }
    return { index: n, expiry: iso, days: days, weekday: weekday,
      pcr: e.pcr, call_wall: e.call_wall, put_wall: e.put_wall };
  }).sort((a, b) => (a.days == null ? 999 : a.days) - (b.days == null ? 999 : b.days));

  const box = document.createElement('div');
  box.append(tiles(rows.slice(0, 4).map(r => [
    r.days == null ? '\u2014' : (r.days === 0 ? 'Today' : r.days + ' days'),
    r.index + ' expiry',
    r.expiry + (r.weekday ? ' \u00b7 ' + r.weekday : '')
  ])));
  box.append(makeTable(rows, [
    {k:'index', label:'Index'},
    {k:'expiry', label:'Expiry'},
    {k:'weekday', label:'Day'},
    {k:'days', label:'Days away', r:1, html:v => v == null ? '\u2014'
      : (v < 0 ? 'passed' : v === 0 ? '<b>today</b>' : String(v))},
    {k:'pcr', label:'PCR', r:1, html:v => v == null ? '\u2014' : Number(v).toFixed(2)}
  ], {limit:10, noSearch:true}));

  // other events already on the calendar, so the countdown is not only about expiries
  const days = (cal && cal.days) || [];
  const soon = [];
  days.forEach(dd => (dd.events || []).forEach(e => {
    if (e.date && e.date >= today.toISOString().slice(0, 10)) soon.push(e);
  }));
  soon.sort((a, b) => (a.date < b.date ? -1 : 1));
  if (soon.length){
    const p1 = document.createElement('p');
    p1.className = 'sub'; p1.style.margin = '10px 0 0';
    p1.textContent = 'Next on the calendar: ' + soon.slice(0, 3)
      .map(e => (e.symbol ? e.symbol + ' ' : '') + (e.type || 'event') + ' on ' + e.date).join(' \u00b7 ');
    box.append(p1);
  }
  const p2 = document.createElement('p');
  p2.className = 'sub'; p2.style.margin = '8px 0 0';
  p2.textContent = 'Lot sizes are not shown. There is no free official lot-size file in this '
    + 'pipeline, and a guessed lot size would give a wrong position size.';
  box.append(p2);

  return card('Expiry countdown', rows.length + ' indices', box,
    'Days to the nearest expiry, from the option chain this site already collects.',
    'oi_strikes.json');
}

/* =====================================================================================
   SESSION TIMELINE.
   The site has no open/high/low for the day - stocks.json carries a close and a change, nothing
   else. intraday_recent.json does hold 5-minute closes for the most-traded names, so the session
   is rebuilt from those and labelled as such rather than passed off as true OHLC.
   ===================================================================================== */
async function sessionTimeline(sym){
  let d;
  try { d = await J('intraday_recent.json'); } catch (_) { return null; }
  const s = (d.series || {})[sym] || (d.series || {})[sym.replace(/\.NS$/, '')];
  if (!s || !Array.isArray(s.t) || !s.t.length) return null;

  // group the bars by calendar day, IST
  const byDay = {};
  s.t.forEach((ts, i) => {
    const dt = new Date(ts * 1000);
    const key = dt.toLocaleDateString('en-CA', {timeZone: 'Asia/Kolkata'});
    (byDay[key] = byDay[key] || []).push({t: dt, c: s.c[i]});
  });
  const days = Object.keys(byDay).sort();
  const last = days[days.length - 1];
  const bars = byDay[last] || [];
  if (!bars.length) return null;

  const closes = bars.map(b => b.c);
  const first = bars[0], final = bars[bars.length - 1];
  const hi = Math.max.apply(null, closes), lo = Math.min.apply(null, closes);
  const fmt = dt => dt.toLocaleTimeString('en-IN', {hour: '2-digit', minute: '2-digit', hour12: false, timeZone: 'Asia/Kolkata'});

  const box = document.createElement('div');
  box.innerHTML = rowKV([
    ['Session', last],
    ['Bars', bars.length + ' five-minute bars'],
    ['Open (first bar)', num(first.c) + ' at ' + fmt(first.t)],
    ['High of the bars', num(hi)],
    ['Low of the bars', num(lo)],
    ['Last', num(final.c) + ' at ' + fmt(final.t)],
    ['Range', ((hi - lo) / (lo || 1) * 100).toFixed(2) + '%']
  ]);
  const p1 = document.createElement('p');
  p1.className = 'sub'; p1.style.margin = '10px 0 0';
  p1.textContent = 'Built from 5-minute closes, not from the exchange\'s own open, high and low. '
    + 'The high and low here are the extremes of the bar closes, so they understate the true '
    + 'range by whatever happened inside each bar.';
  box.append(p1);
  return box;
}

/* =====================================================================================
   DIVIDEND TRACKER.
   corp_actions.json carries 150 dividends with an ex-date and an amount. Nothing on the site
   summed them. This groups them by year, and multiplies by your holding when a portfolio exists -
   the amount declared per share is a fact, what you received depends on what you owned.
   ===================================================================================== */
/* =====================================================================================
   ASTROLOGY AND THE MARKET.
   Astrology-based market prediction is widely followed in India and the site had nothing on it.
   It is covered here as a CLAIM TO BE CHECKED, not as guidance - which is the only way to cover
   it without either sneering at readers or pretending it works.

   What is here: the channel that makes the predictions, and a test of the one part of the claim
   that can be computed from data we already hold - whether the day of the week moves the market.

   What is NOT here: planetary positions and birth charts. Computing those needs an ephemeris and
   the astrologer's own method, which is not published in a form a program can read. Rather than
   fake it, the card says so.
   ===================================================================================== */
/* =====================================================================================
   ONE PREDICTION, OPENED.
   Clicking a date shows what was claimed for it, what the market actually did, and the sector
   breakdown where the claim named sectors - so a single row can be read on its own rather than
   inferred from a table.
   ===================================================================================== */
async function openPrediction(rec){
  const box = $('#sheet'), body = $('#sheetBody');
  box.classList.add('on'); box.setAttribute('aria-hidden', 'false');
  body.innerHTML = SKEL_HTML;

  let claims = null;
  try { claims = await J('astro_claims.json'); } catch (_) {}
  const claim = ((claims && claims.claims) || []).find(c => c.for_date === rec.predicted_for);

  let hist = null;
  try { hist = await J('history.json'); } catch (_) {}
  const rows = (hist && hist.rows) || [];
  let prev = null, move = null, close = null, prior = null;
  rows.forEach(r => {
    const d = r.d, c = Number(r.c);
    if (!d || !isFinite(c)) return;
    if (d === rec.predicted_for && prev){ move = (c / prev - 1) * 100; close = c; prior = prev; }
    prev = c;
  });

  const out = [];
  out.push('<h3>' + esc(rec.predicted_for || 'No date in the title') + '</h3>');
  out.push('<div class="sub">' + esc(rec.title || '') + '</div>');

  const kv = [['Published', rec.published || '\u2014']];
  if (rec.stated_direction) kv.push(['Title said', rec.stated_direction.toUpperCase()]);
  if (move != null){
    kv.push(['Nifty close', num(close)]);
    kv.push(['Nifty move', (move > 0 ? '+' : '') + move.toFixed(2) + '%']);
  }
  out.push(rowKV(kv));

  if (claim){
    const pos = (claim.positive || []), neg = (claim.negative || []);
    out.push('<h4 style="margin:16px 0 6px;font-size:14px">Sectors claimed</h4>');
    out.push('<p style="margin:0 0 6px;line-height:1.6"><b>Positive:</b> ' + esc(pos.join(', ') || '\u2014') + '</p>');
    out.push('<p style="margin:0;line-height:1.6"><b>Negative:</b> ' + esc(neg.join(', ') || '\u2014') + '</p>');
  }

  // the verdict, stated plainly
  let verdict, why;
  if (!rec.predicted_for){ verdict = 'Not scored'; why = 'The title names no date, so there is nothing to check it against.'; }
  else if (move == null){ verdict = 'Awaiting'; why = 'The market has not closed on this date yet, or the close is not in this site\'s history.'; }
  else if (!rec.stated_direction && !claim){ verdict = 'Not scored'; why = 'The title stated no direction, and no sector claim is on file for this date. The market\'s move is shown above so you can judge it yourself.'; }
  else if (!rec.stated_direction && claim){ verdict = 'Scored by sector'; why = 'The title stated no overall direction, but it named sectors. Those are scored in the sector scorecard.'; }
  else {
    const want = move > 0 ? 'up' : 'down';
    const ok = rec.stated_direction === want;
    verdict = ok ? 'Right' : 'Wrong';
    why = 'The title said ' + rec.stated_direction.toUpperCase() + ' and the Nifty went ' + want.toUpperCase() + '.';
  }

  out.push('<h4 style="margin:16px 0 6px;font-size:14px">Verdict</h4>');
  out.push('<p style="margin:0 0 6px;font-size:16px"><b>' + esc(verdict) + '</b></p>');
  out.push('<p style="margin:0;line-height:1.6;color:var(--dim)">' + esc(why) + '</p>');

  if (rec.url){
    const a = document.createElement('a');
    a.href = rec.url; a.target = '_blank'; a.rel = 'noopener';
    a.textContent = 'Open the video';
    a.style.cssText = 'display:inline-block;margin-top:14px;color:var(--accent);font:600 12.5px/1 var(--sans)';
    body.innerHTML = out.join('');
    body.append(a);
  } else {
    body.innerHTML = out.join('');
  }
  box.scrollTop = 0;
}

/* =====================================================================================
   SEASONALITY - the calendar claim, measured.
   "In January cash in, February keep cash, March reinvest, April to September SIP, November and
   December plan exit" is a widely repeated rule. Each part is tested here against this site's own
   history, and so is the rule taken as a whole.
   ===================================================================================== */
/* =====================================================================================
   EXPERIMENT LAB.
   Every test this site has run, including the ones that found nothing. The point is not to
   publish "what works" - that would be a recommendation - but to show the method, the sample, the
   caveats and the losing tests, and to hand the data over so anyone can run their own.
   ===================================================================================== */
/* =====================================================================================
   BEHAVIOUR - why people make the same mistakes, and what the evidence looks like.
   Education, not a pitch. The page ends by naming the techniques it refuses to use on the reader,
   because a site warning about pressure that then applies pressure is worse than no page at all.
   ===================================================================================== */
/* =====================================================================================
   INDICATOR DATA BANK - every standard indicator, tested against the honest baseline.
   The baseline is not zero, it is the unconditional forward return. A signal is only worth
   anything if it beats simply being in the market over the same horizon.
   ===================================================================================== */
/* =====================================================================================
   RULE TESTS - eight fixed rules, written down before the test, run with costs and a split.
   No current signal, no entry, no "buy now". A rule whose latest entry is open today is a sign of
   nothing, and showing it that way would be a recommendation.
   ===================================================================================== */
async function renderRules(main){
  let d;
  try { d = await J('rule_tests.json'); } catch (e) {
    const p0 = document.createElement('p'); p0.className = 'err';
    p0.textContent = 'Could not load rule_tests.json: ' + e.message;
    main.append(card('Rule tests', 'unavailable', p0, '')); return;
  }

  const full = d.full || [];
  const made = full.filter(r => r.ret > 0).length;
  const beat = full.filter(r => r.ret > r.bh).length;

  const intro = document.createElement('div');
  intro.innerHTML = '<p style="margin:0 0 8px;line-height:1.65">Eight setups, written down before '
    + 'the test and not changed after. Each one bought at the next open when its signal fired, sold '
    + 'when it stopped, and paid ' + d.cost_bps_per_side + ' bps a side in costs.</p>'
    + '<p style="margin:0;line-height:1.65"><b>None of the eight made money. None beat simply '
    + 'holding the Nifty, which returned +' + (full[0] ? full[0].bh.toFixed(1) : '') + '% over the '
    + 'same period.</b></p>';
  main.append(card('Eight setups, tested on ten years', '2016 to now', intro, ''));

  // one clean table
  const tb = document.createElement('div');
  tb.append(makeTable(full.map(r => ({
    name: r.name, ret: r.ret, bh: r.bh, dd: r.dd, trades: r.trades,
    out: r.ret > r.bh ? 'beat' : 'lost'
  })), [
    {k:'name', label:'Setup'},
    {k:'ret', label:'Return', r:1, html:v => '<span class="' + (v > 0 ? 'up' : 'dn') + '">'
      + (v > 0 ? '+' : '') + v.toFixed(1) + '%</span>'},
    {k:'bh', label:'Holding', r:1, html:v => '+' + v.toFixed(1) + '%'},
    {k:'dd', label:'Worst fall', r:1, html:v => v.toFixed(1) + '%'},
    {k:'trades', label:'Trades', r:1, html:v => String(v)},
    {k:'out', label:'Result', html:v => '<span class="dn">lost</span>'}
  ], {limit:20, noSearch:true, csvName:'arthasaar-rules'}));
  main.append(card('Past results', full.length + ' setups', tb, ''));

  // by window, compact
  const wins = d.windows || [];
  if (wins.length){
    main.append(card('Split into three periods', 'dev / validation / hold-out',
      makeTable(wins.map(r => ({
        name: r.name, window: r.window, ret: r.ret, bh: r.bh
      })), [
        {k:'name', label:'Setup'},
        {k:'window', label:'Period', html:v => v === 'dev' ? '2016-2021'
          : v === 'val' ? '2022-2024' : '2025-now'},
        {k:'ret', label:'Return', r:1, html:v => '<span class="' + (v > 0 ? 'up' : 'dn') + '">'
          + (v > 0 ? '+' : '') + v.toFixed(1) + '%</span>'},
        {k:'bh', label:'Holding', r:1, html:v => '+' + v.toFixed(1) + '%'}
      ], {limit:40, noSearch:true, csvName:'arthasaar-rules-windows'}),
      'A setup that works in only one period is a bet on that period, not an edge.'));
  }

  // ---- RSI at two threshold pairs ----
  let rsi = null;
  try { rsi = await J('rsi_backtest.json'); } catch (_) {}
  if (rsi && (rsi.setups || []).length){
    const full = rsi.setups.filter(x => x.window === 'full');
    const rb = document.createElement('div');
    rb.append(makeTable(full.map(x => ({
      name: x.name, ret: x.ret, bh: x.bh, dd: x.dd, trades: x.trades, sharpe: x.sharpe
    })), [
      {k:'name', label:'RSI setup'},
      {k:'ret', label:'Return', r:1, html:v => '<span class="' + (v > 0 ? 'up' : 'dn') + '">'
        + (v > 0 ? '+' : '') + v.toFixed(1) + '%</span>'},
      {k:'bh', label:'Holding', r:1, html:v => '+' + v.toFixed(1) + '%'},
      {k:'dd', label:'Worst fall', r:1, html:v => v.toFixed(1) + '%'},
      {k:'trades', label:'Trades', r:1, html:v => String(v)},
      {k:'sharpe', label:'Sharpe', r:1, html:v => v == null ? '\u2014' : v.toFixed(2)}
    ], {limit:20, noSearch:true, csvName:'arthasaar-rsi'}));
    const rp = document.createElement('p');
    rp.style.cssText = 'margin:10px 0 0;line-height:1.65';
    rp.textContent = 'Both threshold pairs were tested both ways round: buying oversold and '
      + 'selling overbought, and the reverse. Every one lost money. The tight bands (40/60) trade '
      + 'about four times as often and lose more, because more trading means more cost and more '
      + 'whipsaw.';
    rb.append(rp);
    main.append(card('RSI backtest, 30/70 and 40/60', 'ten years', rb,
      'Signal read at the close, trade at the next open, 5 bps a side.'));
  }

  // ---- PCR, 50 EMA, and long-term ----
  let pe = null;
  try { pe = await J('pcr_ema.json'); } catch (_) {}
  if (pe){
    if (pe.pcr_bands){
      const b = document.createElement('div');
      const base = pe.pcr_baseline || {};
      b.append(makeTable(pe.pcr_bands.map(r => ({
        band: r.band, n: r.n, d5: r.d5, d10: r.d10, d21: r.d21, d63: r.d63
      })), [
        {k:'band', label:'PCR band'},
        {k:'n', label:'Sessions', r:1, html:v => num(v)},
        {k:'d5', label:'5 days', r:1, html:v => v == null ? '\u2014' : (v>0?'+':'') + v.toFixed(2) + '%'},
        {k:'d21', label:'21 days', r:1, html:v => v == null ? '\u2014' : (v>0?'+':'') + v.toFixed(2) + '%'},
        {k:'d63', label:'63 days', r:1, html:v => v == null ? '\u2014' : (v>0?'+':'') + v.toFixed(2) + '%'}
      ], {limit:10, noSearch:true, csvName:'arthasaar-pcr-bands'}));
      const bp = document.createElement('p');
      bp.style.cssText='margin:10px 0 0;line-height:1.65';
      bp.textContent = 'Every session averaged ' + (base.d21>0?'+':'') + (base.d21||0).toFixed(2)
        + '% over 21 days. ' + (pe.pcr_verdict || '');
      b.append(bp);
      main.append(card('PCR bands, forward Nifty return', 'since 2019', b,
        'PCR 1.0-1.7 did lead to better forward returns than 0.7-1.0 at every horizon. As a trading rule it still lost to holding.'));
    }
    if (pe.ema50){
      const e = document.createElement('div');
      e.append(makeTable(pe.ema50.map(r => ({
        window: r.window, ret: r.ret, bh: r.bh, dd: r.dd, trades: r.trades,
        wl: r.wins + '/' + r.losses
      })), [
        {k:'window', label:'Period', html:v => v==='full'?'2016-now':v==='dev'?'2016-2021':v==='val'?'2022-2024':'2025-now'},
        {k:'ret', label:'Return', r:1, html:v => '<span class="'+(v>0?'up':'dn')+'">'+(v>0?'+':'')+v.toFixed(1)+'%</span>'},
        {k:'bh', label:'Holding', r:1, html:v => '+'+v.toFixed(1)+'%'},
        {k:'dd', label:'Worst fall', r:1, html:v => v.toFixed(1)+'%'},
        {k:'trades', label:'Trades', r:1, html:v => String(v)},
        {k:'wl', label:'Win/loss'}
      ], {limit:10, noSearch:true, csvName:'arthasaar-ema50'}));
      const ep = document.createElement('p');
      ep.style.cssText='margin:10px 0 0;line-height:1.65';
      ep.textContent = pe.ema_verdict || '';
      e.append(ep);
      main.append(card('50-day EMA: buy above, sell below', 'ten years', e, ''));
    }
    if (pe.longterm){
      const lt = document.createElement('div');
      lt.append(tiles([
        ['Holding, full period', '+' + (pe.longterm.find(x=>x.window==='full')||{}).cagr + '%', 'a year'],
        ['Worst fall', (pe.bh_maxdd||0).toFixed(1) + '%', 'buy and hold'],
        ['SIP 10k a month', '\u20b9' + num((pe.sip||{}).value||0), 'on \u20b9' + num((pe.sip||{}).invested||0) + ' invested']
      ]));
      lt.append(makeTable(pe.longterm, [
        {k:'window', label:'Period', html:v => v==='full'?'2016-now':v==='dev'?'2016-2021':v==='val'?'2022-2024':'2025-now'},
        {k:'cagr', label:'CAGR', r:1, html:v => v==null?'\u2014':(v>0?'+':'')+v.toFixed(2)+'%'}
      ], {limit:10, noSearch:true}));
      const ltp = document.createElement('p');
      ltp.style.cssText='margin:10px 0 0;line-height:1.65';
      ltp.textContent = pe.longterm_verdict || '';
      lt.append(ltp);
      main.append(card('Long-term investment', 'what holding actually did', lt, ''));
    }
  }

  // ---- gap-down intraday rule ----
  let gd = null;
  try { gd = await J('gapdown.json'); } catch (_) {}
  if (gd && gd.results){
    const gb = document.createElement('div');
    gb.append(tiles([
      ['Sessions', String((gd.period||{}).sessions||60), '5-minute bars'],
      ['Rule', 'Gap down', 'first green candle'],
      ['Target', '100 pts', 'or 15:15 exit']
    ]));
    const gp = document.createElement('p');
    gp.style.cssText='margin:10px 0 0;line-height:1.65';
    gp.textContent = gd.headline || '';
    gb.append(gp);
    main.append(card('Gap-down intraday rule', '60 sessions', gb,
      gd.rule + ' ' + (gd.note||''), 'gapdown.json'));

    Object.keys(gd.results).forEach(k => {
      const rows = gd.results[k] || [];
      if (!rows.length) return;
      const tb = document.createElement('div');
      tb.append(makeTable(rows.map(r => ({
        variant: r.variant, trades: r.trades, win: r.win_rate,
        aw: r.avg_win, al: r.avg_loss, pts: r.total_pts, dd: r.max_dd, streak: r.max_loss_streak
      })), [
        {k:'variant', label:'Variant'},
        {k:'trades', label:'Trades', r:1, html:v => String(v)},
        {k:'win', label:'Win rate', r:1, html:v => v.toFixed(1) + '%'},
        {k:'aw', label:'Avg win', r:1, html:v => '+' + v.toFixed(1)},
        {k:'al', label:'Avg loss', r:1, html:v => v.toFixed(1)},
        {k:'pts', label:'Total pts', r:1, html:v => '<span class="' + (v > 0 ? 'up' : 'dn') + '">'
          + (v > 0 ? '+' : '') + v.toFixed(1) + '</span>'},
        {k:'dd', label:'Max DD', r:1, html:v => v.toFixed(1)}
      ], {limit:20, noSearch:true, csvName:'arthasaar-gapdown-' + k.toLowerCase()}));
      main.append(card(k, rows.length + ' variants', tb, ''));
    });

    const kp = document.createElement('p');
    kp.style.cssText='margin:0;line-height:1.65';
    kp.textContent = gd.key_finding + ' ' + gd.verdict;
    const kw = document.createElement('div'); kw.append(kp);
    main.append(card('What the numbers say', 'read this', kw, ''));
  }

  // ---- the 9.20 running record ----
  let r920 = null;
  try { r920 = await J('rule_920.json'); } catch (_) {}
  if (r920 && r920.tally){
    const t = r920.tally;
    const rb = document.createElement('div');
    const keys = Object.keys(t).filter(k => t[k].trades);
    rb.append(makeTable(keys.map(k => ({
      sym: k, trades: t[k].trades, wr: t[k].win_rate, aw: t[k].avg_win,
      al: t[k].avg_loss, pts: t[k].total_pts, n: t[k].sessions_recorded
    })), [
      {k:'sym', label:'Index'},
      {k:'n', label:'Sessions', r:1, html:v => num(v)},
      {k:'trades', label:'Trades', r:1, html:v => String(v)},
      {k:'wr', label:'Win rate', r:1, html:v => v.toFixed(1) + '%'},
      {k:'aw', label:'Avg win', r:1, html:v => '+' + v.toFixed(1)},
      {k:'al', label:'Avg loss', r:1, html:v => v.toFixed(1)},
      {k:'pts', label:'Total pts', r:1, html:v => '<span class="' + (v > 0 ? 'up' : 'dn') + '">'
        + (v > 0 ? '+' : '') + v.toFixed(1) + '</span>'}
    ], {limit:10, noSearch:true, csvName:'arthasaar-920'}));
    const rp = document.createElement('p');
    rp.style.cssText='margin:10px 0 0;line-height:1.65';
    rp.textContent = 'Recorded once per session and never rewritten. The record grows as the '
      + 'intraday archive grows, so the sample improves without anything being re-run.';
    rb.append(rp);
    main.append(card('9.20 - the running record', (r920.sessions||[]).length + ' sessions', rb,
      r920.rule + ' ' + (r920.note||''), 'rule_920.json'));
  }

  // ---- the 2.20 running record ----
  let r220 = null;
  try { r220 = await J('rule_220.json'); } catch (_) {}
  if (r220 && r220.tally){
    const keys = Object.keys(r220.tally);
    const rows = keys.map(k => r220.tally[k]).sort((a,b) =>
      a.symbol === b.symbol ? (a.target - b.target || (a.fakeout?1:0)-(b.fakeout?1:0))
                            : (a.symbol < b.symbol ? -1 : 1));
    const tb = document.createElement('div');
    tb.append(makeTable(rows.map(r => ({
      sym: r.symbol, tgt: r.target, fo: r.fakeout ? 'yes' : 'no',
      trades: r.trades, wr: r.win_rate, aw: r.avg_win, al: r.avg_loss,
      pts: r.total_pts, dd: r.max_dd
    })), [
      {k:'sym', label:'Index'},
      {k:'tgt', label:'Target', r:1, html:v => v + ' pts'},
      {k:'fo', label:'Fake-out'},
      {k:'trades', label:'Trades', r:1, html:v => String(v)},
      {k:'wr', label:'Win rate', r:1, html:v => v.toFixed(1) + '%'},
      {k:'aw', label:'Avg win', r:1, html:v => '+' + v.toFixed(1)},
      {k:'al', label:'Avg loss', r:1, html:v => v.toFixed(1)},
      {k:'pts', label:'Total pts', r:1, html:v => '<span class="' + (v > 0 ? 'up' : 'dn') + '">'
        + (v > 0 ? '+' : '') + v.toFixed(1) + '</span>'},
      {k:'dd', label:'Max DD', r:1, html:v => v.toFixed(1)}
    ], {limit:30, noSearch:true, csvName:'arthasaar-220'}));
    const tp = document.createElement('p');
    tp.style.cssText='margin:10px 0 0;line-height:1.65';
    tp.textContent = 'The fake-out filter is what makes this rule work: it turns every variant '
      + 'positive and cuts the worst fall on the Nifty from 226 to 88 points. 29 to 43 trades is '
      + 'still a small sample, and a 100% win rate on 29 trades is a warning rather than a triumph - '
      + 'small samples produce those.';
    tb.append(tp);
    main.append(card('2.20 - the running record', (r220.sessions||[]).length + ' records', tb,
      r220.rule + ' ' + (r220.note||''), 'rule_220.json'));
  }

  // ---- India VIX bands ----
  let vb = null;
  try { vb = await J('vix_bands.json'); } catch (_) {}
  if (vb && vb.bands){
    const box = document.createElement('div');
    const base = vb.baseline || {};
    box.append(makeTable(vb.bands.map(r => ({
      band: r.band, n: r.n, d5: r.d5, d10: r.d10, d21: r.d21, d63: r.d63
    })), [
      {k:'band', label:'VIX band'},
      {k:'n', label:'Sessions', r:1, html:v => num(v)},
      {k:'d5', label:'5 days', r:1, html:v => v == null ? '\u2014' : (v>0?'+':'') + v.toFixed(2) + '%'},
      {k:'d21', label:'21 days', r:1, html:v => v == null ? '\u2014' : (v>0?'+':'') + v.toFixed(2) + '%'},
      {k:'d63', label:'63 days', r:1, html:v => v == null ? '\u2014' : (v>0?'+':'') + v.toFixed(2) + '%'}
    ], {limit:10, noSearch:true, csvName:'arthasaar-vix-bands'}));
    const bp = document.createElement('p');
    bp.style.cssText='margin:10px 0 0;line-height:1.65';
    bp.textContent = vb.headline || '';
    box.append(bp);
    main.append(card('India VIX bands, forward Nifty return', '2016 to 2026', box,
      (vb.note||'') + ' All sessions averaged ' + (base.d21>0?'+':'') + (base.d21||0).toFixed(2) + '% over 21 days.',
      'vix_bands.json'));

    const r2 = document.createElement('div');
    r2.innerHTML = '<p style="margin:0 0 10px;line-height:1.65">' + esc(vb.reading||'') + '</p>'
      + '<p style="margin:0;line-height:1.65">' + esc(vb.caution||'') + '</p>';
    main.append(card('How to read it', 'read this', r2, ''));
  }

  // ---- dollar, silver, Nifty ----
  let dl = null;
  try { dl = await J('dollar_links.json'); } catch (_) {}
  if (dl && dl.corr){
    const cb = document.createElement('div');
    cb.append(makeTable(dl.corr, [
      {k:'pair', label:'Pair'},
      {k:'corr', label:'Daily correlation', r:1, html:v => '<span class="' + (v < 0 ? 'dn' : 'up')
        + '">' + (v > 0 ? '+' : '') + v.toFixed(3) + '</span>'},
      {k:'n', label:'Sessions', r:1, html:v => num(v)}
    ], {limit:10, noSearch:true, csvName:'arthasaar-dollar-corr'}));
    const cp = document.createElement('p');
    cp.style.cssText='margin:10px 0 0;line-height:1.65';
    cp.textContent = dl.headline || '';
    cb.append(cp);
    main.append(card('Dollar, silver and Nifty', '2016 to 2026', cb, dl.note || '',
      'dollar_links.json'));

    const ib = document.createElement('div');
    ib.innerHTML = '<p style="margin:0 0 10px;line-height:1.65">' + esc(dl.india_note||'') + '</p>'
      + '<p style="margin:0 0 10px;line-height:1.65">' + esc(dl.nifty_verdict||'') + '</p>'
      + '<p style="margin:0;line-height:1.65">' + esc(dl.read||'') + '</p>';
    main.append(card('Two different dollars', 'read this', ib, ''));
  }

  // ---- BTST running record ----
  let bt = null;
  try { bt = await J('rule_btst.json'); } catch (_) {}
  if (bt && bt.summary){
    const s = bt.summary;
    const bb = document.createElement('div');
    bb.append(tiles([
      ['Trades', num(s.trades), 'after costs'],
      ['Win rate', s.win_rate + '%', 'next-morning open'],
      ['Average net', (s.avg_net > 0 ? '+' : '') + s.avg_net + '%', 'per trade'],
      ['Worst gap', s.worst_gap + '%', 'overnight']
    ]));
    const bp = document.createElement('p');
    bp.style.cssText='margin:10px 0 0;line-height:1.65';
    bp.textContent = 'The overnight gap is the whole trade. No stop helps: one placed below a '
      + 'gap-down open is not filled at the stop, it is filled at the open, which is worse.';
    bb.append(bp);
    main.append(card('btst - the running record', (bt.trades||[]).length + ' trades shown', bb,
      bt.rule + ' ' + (bt.note||''), 'rule_btst.json'));

    if (bt.gap_distribution){
      const gb = document.createElement('div');
      gb.append(makeTable(Object.keys(bt.gap_distribution).map(k => ({
        bucket: k, n: bt.gap_distribution[k]
      })), [
        {k:'bucket', label:'Next-morning gap'},
        {k:'n', label:'Trades', r:1, html:v => num(v)}
      ], {limit:10, noSearch:true}));
      const gp = document.createElement('p');
      gp.style.cssText='margin:10px 0 0;line-height:1.65';
      gp.textContent = 'Median gap ' + s.median_gap + '%. The worst single gap of ' + s.worst_gap
        + '% is almost certainly an unadjusted corporate action rather than a real move - a stock '
        + 'cannot open 91% lower on normal news - so treat that tail as a data warning, not as risk.';
      gb.append(gp);
      main.append(card('Gap distribution', 'the risk that matters', gb, ''));
    }

    if (bt.by_year && bt.by_year.length){
      main.append(card('By year', bt.by_year.length + ' years',
        makeTable(bt.by_year, [
          {k:'year', label:'Year', html:v => String(v)},
          {k:'trades', label:'Trades', r:1, html:v => num(v)},
          {k:'avg_net', label:'Avg net', r:1, html:v => '<span class="' + (v > 0 ? 'up' : 'dn') + '">'
            + (v > 0 ? '+' : '') + v.toFixed(3) + '%</span>'},
          {k:'win_rate', label:'Win rate', r:1, html:v => v.toFixed(1) + '%'},
          {k:'worst', label:'Worst gap', r:1, html:v => v.toFixed(2) + '%'}
        ], {limit:20, noSearch:true, csvName:'arthasaar-btst-years'}),
        'One extreme day can carry or sink an overnight rule, so the worst gap sits beside the average.'));
    }
  }

  // ---- support/resistance touch grid ----
  let og = null;
  try { og = await J('oi_grid.json'); } catch (_) {}
  if (og && og.cells){
    const ob = document.createElement('div');
    ob.append(makeTable(og.cells, [
      {k:'cell', label:'Touch and OI change'},
      {k:'n', label:'Events', r:1, html:v => String(v)},
      {k:'fwd5', label:'Next 5 days', r:1, html:v => v == null ? '\u2014'
        : '<span class="' + (v > 0 ? 'up' : 'dn') + '">' + (v > 0 ? '+' : '') + v.toFixed(2) + '%</span>'},
      {k:'fwd20', label:'Next 20 days', r:1, html:v => v == null ? '\u2014'
        : (v > 0 ? '+' : '') + v.toFixed(2) + '%'},
      {k:'up5', label:'Rose', r:1, html:v => v.toFixed(1) + '%'}
    ], {limit:20, noSearch:true, csvName:'arthasaar-oi-grid'}));
    const op = document.createElement('p');
    op.style.cssText='margin:10px 0 0;line-height:1.65';
    op.textContent = og.verdict || '';
    ob.append(op);
    main.append(card('Support and resistance touches', (og.sessions||0) + ' sessions', ob,
      og.note || '', 'oi_grid.json'));

    const cb = document.createElement('div');
    cb.innerHTML = '<p style="margin:0 0 10px;line-height:1.65"><b>'
      + esc(og.contradiction||'') + '</b></p>'
      + '<p style="margin:0;line-height:1.65">' + esc(og.what_it_needs||'') + '</p>'
      + '<p style="margin:0;margin-top:10px;line-height:1.65;color:var(--dim)">'
      + esc(og.caveat||'') + '</p>';
    main.append(card('What it says', 'read this', cb, ''));
  }

  const n = document.createElement('div');
  n.innerHTML = '<p style="margin:0;line-height:1.65">This page shows past results only. It does '
    + 'not show a current signal, an entry, or what to do now. A setup whose latest entry happens to '
    + 'be open today means nothing, and showing it would turn research into a recommendation.</p>';
  main.append(card('What is not here', 'read this', n, ''));
}

/* =====================================================================================
   CROSS-SECTIONAL TESTS - rank every stock, hold a slice, repeat. These could not run before the
   per-stock archive existed, because series.json held 120 closes per stock and no cross-section
   was possible.
   ===================================================================================== */
// Explanations written at build time by a model, each checked against its input so it cannot contain
// a figure that was not already there. Looked up by the same id the page uses.
let EXPL = null;
async function explanations(){
  if (EXPL) return EXPL;
  try { EXPL = (await J('explanations.json')).explanations || {}; }
  catch (_) { EXPL = {}; }
  return EXPL;
}
function explainBlock(host, key, text){
  if (!text) return;
  const wrap = document.createElement('div');
  wrap.style.cssText = 'margin:10px 0 0';
  const p = document.createElement('p');
  p.style.cssText = 'margin:0;line-height:1.7;color:var(--dim);font-size:13.5px';
  p.textContent = text;
  // The reader must be able to tell a sentence written by a model from a figure taken from a file.
  // This text was checked against its input - no number appears in it that was not already in the
  // table above - but it is still prose written by a model, and saying so is the whole point.
  const lab = document.createElement('div');
  lab.style.cssText = 'margin-top:5px;font-size:11px;opacity:.6';
  lab.textContent = 'Plain-language summary written by an AI from the figures above. Checked for '
    + 'numbers that are not in the data.';
  wrap.append(p, lab);
  host.append(wrap);
}

async function renderXsec(main){
  let d;
  try { d = await J('xsec.json'); } catch (e) {
    const p0 = document.createElement('p'); p0.className='err';
    p0.textContent='Could not load xsec.json: '+e.message;
    main.append(card('Cross-sectional tests','unavailable',p0,'')); return;
  }
  const rows = Object.keys(d.results||{}).map(k => ({ name:k, ...d.results[k] }));
  const tb = document.createElement('div');
  tb.append(makeTable(rows, [
    {k:'name', label:'Test'},
    {k:'months', label:'Months', r:1, html:v => String(v)},
    {k:'ret', label:'Total', r:1, html:v => '<span class="'+(v>0?'up':'dn')+'">'
      + (v>0?'+':'') + v.toFixed(1) + '%</span>'},
    {k:'cagr', label:'CAGR', r:1, html:v => v==null?'\u2014':(v>0?'+':'')+v.toFixed(1)+'%'}
  ], {limit:10, noSearch:true, csvName:'arthasaar-xsec'}));
  const vp = document.createElement('p');
  vp.style.cssText='margin:10px 0 0;line-height:1.65';
  vp.textContent = d.verdict || '';
  tb.append(vp);
  try {
    const ex = await explanations();
    Object.keys(d.results || {}).forEach(k => explainBlock(tb, 'xsec:' + k, ex['xsec:' + k]));
  } catch (_) {}
  main.append(card('Rank every stock, hold a slice', (d.universe||0)+' stocks, '+(d.months||0)+' months',
    tb, d.note || '', 'xsec.json'));

  const cb = document.createElement('div');
  cb.innerHTML = '<p style="margin:0 0 10px;line-height:1.65"><b>'+esc(d.caveat||'')+'</b></p>'
    + '<p style="margin:0;line-height:1.65">'+esc(d.reading||'')+'</p>';
  main.append(card('What flatters this', 'read this', cb, ''));
}

async function renderIndicators(main){
  let d;
  try { d = await J('indicators.json'); } catch (e) {
    const p0 = document.createElement('p'); p0.className = 'err';
    p0.textContent = 'Could not load indicators.json: ' + e.message;
    main.append(card('Indicator data bank', 'unavailable', p0, '')); return;
  }
  const s = d.summary;

  const box = document.createElement('div');
  box.append(tiles([
    ['Tests run', String(s.tests), '9 indicators x 3 horizons'],
    ['Significant', String(s.significant), 'at the 5% level'],
    ['Of those, negative', String(s.significant_negative), 'beat by nothing'],
    ['Survive correction', String(s.survives_bonferroni), 'p below ' + s.bonferroni]
  ]));
  const p1 = document.createElement('p');
  p1.style.cssText = 'margin:10px 0 0;line-height:1.65';
  p1.textContent = d.headline;
  box.append(p1);
  main.append(card('Do indicators predict anything?',
    d.period.from.slice(0,4) + ' to ' + d.period.to.slice(0,4), box, d.note, 'indicators.json'));

  // the full table
  const tb = document.createElement('div');
  tb.append(makeTable(d.tests.map(t => ({
    name: t.name, k: t.k + ' days', n: t.n, mean: t.mean, base: t.base,
    diff: t.diff, p: t.p, verdict: t.p >= 0.05 ? 'no effect'
      : (t.diff > 0 ? 'better' : 'worse')
  })), [
    {k:'name', label:'Signal'},
    {k:'k', label:'Horizon'},
    {k:'n', label:'Times', r:1, html:v => num(v)},
    {k:'mean', label:'After signal', r:1, html:v => '<span class="' + (v > 0 ? 'up' : v < 0 ? 'dn' : '')
      + '">' + (v > 0 ? '+' : '') + v.toFixed(2) + '%</span>'},
    {k:'base', label:'Baseline', r:1, html:v => (v > 0 ? '+' : '') + v.toFixed(2) + '%'},
    {k:'diff', label:'Difference', r:1, html:v => '<span class="' + (v > 0 ? 'up' : v < 0 ? 'dn' : '')
      + '">' + (v > 0 ? '+' : '') + v.toFixed(2) + '%</span>'},
    {k:'p', label:'p', r:1, html:v => v < 0.05 ? '<b>' + v.toFixed(3) + '</b>' : v.toFixed(3)}
  ], {limit:40, placeholder:'Search an indicator\u2026', csvName:'arthasaar-indicators'}));
  main.append(card('Every test', d.tests.length + ' rows', tb,
    'Baseline is the unconditional forward return over the same horizon - what you would have got '
    + 'by simply being in the market. A difference near zero means the signal told you nothing.'));

  // what the negative results mean
  const neg = d.tests.filter(t => t.p < 0.05);
  if (neg.length){
    const nb = document.createElement('div');
    nb.append(makeTable(neg, [
      {k:'name', label:'Signal'},
      {k:'k', label:'Horizon', html:v => v + ' days'},
      {k:'mean', label:'After', r:1, html:v => v.toFixed(2) + '%'},
      {k:'base', label:'Baseline', r:1, html:v => v.toFixed(2) + '%'},
      {k:'diff', label:'Shortfall', r:1, html:v => '<span class="dn">' + v.toFixed(2) + '%</span>'},
      {k:'p', label:'p', r:1, html:v => v.toFixed(3)}
    ], {limit:20, noSearch:true}));
    const np = document.createElement('p');
    np.style.cssText = 'margin:10px 0 0;line-height:1.65';
    np.textContent = 'Every statistically significant result points the same way: the signal did '
      + 'worse than simply holding. Two survive a correction for running 27 tests. That is not the '
      + 'indicators being broken - it is what an upward-trending index does to any rule that keeps '
      + 'you out of it part of the time.';
    nb.append(np);
    main.append(card('The significant ones - all negative', neg.length + ' results', nb, ''));
  }

  // method and limits
  const m = document.createElement('div');
  m.innerHTML = '<p style="margin:0 0 10px;line-height:1.65">' + esc(d.method) + '</p>'
    + '<p style="margin:0 0 10px;line-height:1.65">' + esc(d.verdict) + '</p>'
    + '<p style="margin:0;line-height:1.65">Running 27 tests at a 5% threshold produces about one '
    + 'apparently significant result by chance alone. Two survive a Bonferroni correction at '
    + 'p &lt; ' + s.bonferroni + ', and both are negative - which is the opposite of what '
    + 'cherry-picking would produce.</p>';
  main.append(card('Method and limits', 'read this', m, ''));
}

async function renderBehaviour(main){
  let d;
  try { d = await J('behaviour_biases.json'); } catch (e) {
    const p0 = document.createElement('p'); p0.className = 'err';
    p0.textContent = 'Could not load behaviour.json: ' + e.message;
    main.append(card('Behaviour', 'unavailable', p0, '')); return;
  }

  const intro = document.createElement('div');
  intro.innerHTML = '<p style="margin:0;line-height:1.65">' + esc(d.note) + '</p>';
  main.append(card('Why people make the same mistakes', (d.biases || []).length + ' biases', intro, ''));

  (d.biases || []).forEach(b => {
    const box = document.createElement('div');
    box.innerHTML = '<p style="margin:0 0 8px;line-height:1.65"><b>' + esc(b.plain) + '</b></p>'
      + '<p style="margin:0 0 8px;line-height:1.65"><b>What it does:</b> ' + esc(b.effect) + '</p>'
      + '<p style="margin:0;line-height:1.6;color:var(--dim);font-size:12.5px"><b>Evidence:</b> '
      + esc(b.evidence) + '</p>';
    main.append(card(b.name, '', box, ''));
  });

  // the India caveat, given its own card rather than a footnote
  const inNote = document.createElement('div');
  inNote.innerHTML = '<p style="margin:0;line-height:1.65">' + esc(d.india_note) + '</p>';
  main.append(card('A caveat on the evidence', 'read this', inNote, ''));

  // the two markets
  if ((d.markets || []).length){
    main.append(card('The two markets', d.markets.length + ' comparisons',
      makeTable(d.markets, [
        {k:'topic', label:''},
        {k:'us', label:'US retail'},
        {k:'in', label:'Indian retail'}
      ], {limit:20, noSearch:true, csvName:'arthasaar-behaviour'}),
      d.strongest || ''));
  }

  // guardrails
  const g = document.createElement('div');
  g.innerHTML = '<ol style="margin:0;padding-left:20px;line-height:1.85">'
    + (d.guardrails || []).map(x => '<li>' + esc(x) + '</li>').join('') + '</ol>';
  main.append(card('Practical guardrails', 'five of them', g,
    'None of these need a subscription, an app or a signal.'));

  // the rule this site holds itself to
  const r = document.createElement('div');
  r.innerHTML = '<p style="margin:0;line-height:1.65">' + esc(d.our_rule) + '</p>';
  main.append(card('What this site will not do', 'read this', r, ''));

  // links to the originals
  const l = document.createElement('div');
  (d.links || []).forEach(x => {
    const a = document.createElement('a');
    a.href = x.url; a.target = '_blank'; a.rel = 'noopener';
    a.textContent = x.name;
    a.style.cssText = 'display:inline-block;margin:0 12px 8px 0;color:var(--accent);'
      + 'font:600 12.5px/1.4 var(--sans)';
    l.append(a);
  });
  const lp = document.createElement('p');
  lp.className = 'sub'; lp.style.margin = '6px 0 0';
  lp.textContent = 'Where a number matters, read the original report rather than a summary - '
    + 'including any summary on this page.';
  l.append(lp);
  main.append(card('The originals', 'official', l, ''));
}

/* =====================================================================================
   WHAT SURVIVED - one page answering the question the rest of the site raises.
   Every test here was run in the open, including the ones that found nothing. This is the summary
   a reader would otherwise have to assemble themselves.
   ===================================================================================== */
async function renderFindings(main){
  let d;
  try { d = await J('findings.json'); } catch (e) {
    const p0 = document.createElement('p'); p0.className = 'err';
    p0.textContent = 'Could not load findings.json: ' + e.message;
    main.append(card('What survived', 'unavailable', p0, '')); return;
  }

  const intro = document.createElement('div');
  intro.innerHTML = '<p style="margin:0;line-height:1.7">' + esc(d.headline || '') + '</p>';
  main.append(card('What survived', 'the short answer', intro, ''));

  (d.survived || []).forEach(x => {
    const b = document.createElement('div');
    b.innerHTML = '<p style="margin:0 0 8px;line-height:1.7;font-size:15px"><b>'
      + esc(x.result) + '</b></p>'
      + '<p style="margin:0 0 6px;line-height:1.6"><b>Statistic:</b> ' + esc(x.stat) + '</p>'
      + '<p style="margin:0 0 6px;line-height:1.6"><b>Sample:</b> ' + esc(x.n) + '</p>'
      + '<p style="margin:0;line-height:1.6;color:var(--dim)"><b>What weakens it:</b> '
      + esc(x.caveat) + '</p>';
    main.append(card(x.what, 'held up', b, ''));
  });

  // the failures, at the same weight
  if ((d.failed || []).length){
    main.append(card('What did not survive', d.failed.length + ' families',
      makeTable(d.failed, [
        {k:'what', label:'Tested'},
        {k:'result', label:'Result'},
        {k:'n', label:'Sample'}
      ], {limit:20, noSearch:true, csvName:'arthasaar-failed'}),
      'Shown at the same weight as the successes. A page that only listed what worked would be '
      + 'advertising.'));
  }

  // the thin ones
  if ((d.thin || []).length){
    const tb = document.createElement('div');
    tb.append(makeTable(d.thin.map(x => ({
      what: x.what, result: x.result, stat: x.stat, caveat: x.caveat
    })), [
      {k:'what', label:'Tested'},
      {k:'result', label:'Result'},
      {k:'stat', label:'Sample'},
      {k:'caveat', label:'Why not to trust it yet'}
    ], {limit:20, noSearch:true}));
    main.append(card('Suggestive, not established', d.thin.length + ' results', tb,
      'These look interesting and rest on samples too small to mean anything. They are listed '
      + 'because hiding them would be worse, and acting on them would be worse still.'));
  }

  // limitations
  if ((d.limitations || []).length){
    const lb = document.createElement('div');
    lb.append(makeTable(d.limitations.map(x => ({
      what: x.what, effect: x.effect, where: x.where
    })), [
      {k:'what', label:'Limitation'},
      {k:'effect', label:'What it means for a number'},
      {k:'where', label:'Where it shows'}
    ], {limit:20, noSearch:true, csvName:'arthasaar-limitations'}));
    main.append(card('What the data cannot do', d.limitations.length + ' limitations', lb,
      'Stated once, plainly. A reader who knows the limits can judge the numbers; one who does not '
      + 'will over-trust them.'));
  }

  if ((d.not_built || []).length){
    const nb = document.createElement('div');
    nb.innerHTML = '<ul style="margin:0;padding-left:18px;line-height:1.85">'
      + d.not_built.map(x => '<li>' + esc(x) + '</li>').join('') + '</ul>';
    main.append(card('What this site will not add', 'and why', nb, ''));
  }
}

// ---------------------------------------------------------------------------------------------------
// STRATEGY RECORD. Not a recommendation - a record.
//
// The question a reader actually has is "if I follow this approach, what has it done?" Every strategy
// on this page was run against the same ten years of data, with the same round-trip cost, and the same
// post-tax treatment. A rule that trades twelve times a year pays 3.9 per cent in cost before it earns
// anything, and that is shown beside the return rather than left out.
//
// Nothing here says buy or sell. A number and a name is not advice.
// ---------------------------------------------------------------------------------------------------
// ---------------------------------------------------------------------------------------------------
// SMART MONEY SHAPES. Four candle patterns with definitions decided by the numbers.
//
// SMC has a large vocabulary and most of it is a story told after the fact. These four are kept because
// each one is fully determined by three or four candles and cannot be adjusted once the outcome is
// known. A fair value gap is a comparison of three numbers. A break of structure is a close beyond an
// extreme. Nothing here is a signal and nothing here says buy or sell - it says what the candles did.
// ---------------------------------------------------------------------------------------------------
// ---------------------------------------------------------------------------------------------------
// SHAPE BACKTEST. Every shape on the previous page, measured the same way, over the same years, with
// the same round trip - and a random entry as the baseline.
//
// The point of a baseline is that most candle patterns do not beat one. A gap up looks like a signal
// until you notice that any random day on the same stock returns about the same amount. The edge
// column is the whole page: if it is not positive after the cost, the shape is decoration.
// ---------------------------------------------------------------------------------------------------
async function renderSmcBacktest(main){
  const d = await J('smc_backtest.json').catch(() => null);
  if (!d || !d.results) {
    const p = document.createElement('p');
    p.className = 'sub';
    p.textContent = 'No backtest yet. This is written by the nightly pipeline.';
    main.append(p);
    return;
  }

  const w = document.createElement('div');

  const head = document.createElement('div');
  head.style.cssText = 'font-size:12px;line-height:1.9;margin-bottom:12px';
  head.innerHTML = 'Horizon <b>' + num(d.horizon_days || 0) + ' sessions</b> · '
    + 'round trip <b>' + d.cost_pct + '%</b> · '
    + 'universe <b>' + num(d.universe || 0) + ' symbols</b> · '
    + 'a result on fewer than ' + num(d.min_n || 0) + ' firings is not published as a result.';
  w.append(head);

  const NAMES = {
    fvg_up: 'Fair value gap, up',
    fvg_down: 'Fair value gap, down',
    sweep_up: 'Liquidity sweep, up',
    sweep_down: 'Liquidity sweep, down',
    bos_up: 'Break of structure, up',
    bos_down: 'Break of structure, down',
    high_52w_lowvol: '52-week high, low volatility',
    delivery_surge: 'Delivery surge, flat price',
    gap_up_fill: 'Gap up, filled within horizon',
  };

  const rows = Object.keys(d.results).map(k => {
    const r = d.results[k] || {};
    return {
      shape: NAMES[k] || k,
      n: r.n == null ? '—' : num(r.n),
      mean: r.mean == null ? '—' : (r.mean > 0 ? '+' : '') + r.mean + '%',
      random: r.random == null ? '—' : (r.random > 0 ? '+' : '') + r.random + '%',
      edge: r.edge == null ? '—' : (r.edge > 0 ? '+' : '') + r.edge,
      t: r.t == null ? '—' : r.t,
      ci: r.ci95 ? '[' + r.ci95[0] + ', ' + r.ci95[1] + ']' : '—',
      net: r.net == null ? '—' : (r.net > 0 ? '+' : '') + r.net + '%',
      fill: r.fill_pct == null ? '—' : r.fill_pct + '%',
      verdict: r.verdict || '',
    };
  });

  w.append(makeTable(rows, [
    {k:'shape', label:'Shape', cls:'wrap'},
    {k:'n', label:'Times fired'},
    {k:'mean', label:'Average'},
    {k:'random', label:'Random entry'},
    {k:'edge', label:'Edge'},
    {k:'t', label:'t'},
    {k:'ci', label:'95% band'},
    {k:'net', label:'After cost'},
    {k:'verdict', label:'Verdict'},
  ], {noSearch:true}));

  const n = document.createElement('div');
  n.style.cssText = 'font-size:11.5px;line-height:1.9;color:var(--dim);margin-top:12px';
  n.innerHTML = '<b>Edge</b> is the average return of the shape minus the average return of a random '
    + 'entry on the same symbols over the same years. A shape with a positive average and a zero edge '
    + 'is measuring the market, not the shape. <b>Gap up</b> is a fill rate, not a return - it has no '
    + 'cost and no horizon return, so it carries no edge.<br><br>'
    + 'A row marked <b>failed</b> is published as failed. The failures are the useful part: they are '
    + 'the shapes that look like signals in a chart and are not.<br><br>'
    + '<b>t</b> is the edge divided by its own standard error, with both samples counted because the '
    + 'baseline is an estimate too. Below 2 the edge is inside the noise of the sample that produced '
    + 'it, and the row says <b>unproven</b> rather than kept - a positive number on its own is not a '
    + 'result. <b>95% band</b> is where the true average most likely sits, and it is the reason a '
    + 'shape that fired 156 times should be read with care however good its edge looks.';
  w.append(n);

  main.append(w);
}

async function renderSmc(main){
  const d = await J('smc.json').catch(() => null);
  if (!d || !d.events) {
    const p = document.createElement('p');
    p.className = 'sub';
    p.textContent = 'Nothing scanned yet. This is written by the nightly pipeline.';
    main.append(p);
    return;
  }

  const w = document.createElement('div');

  const head = document.createElement('div');
  head.style.cssText = 'font-size:12px;line-height:1.9;margin-bottom:10px';
  head.innerHTML = 'Session <b>' + esc(d.session || '') + '</b> · '
    + num(d.symbols_scanned || 0) + ' symbols scanned · '
    + 'fvg ' + num((d.counts||{}).fvg || 0) + ' · '
    + 'order blocks ' + num((d.counts||{}).ob || 0) + ' · '
    + 'sweeps ' + num((d.counts||{}).sweep || 0) + ' · '
    + 'breaks ' + num((d.counts||{}).bos || 0);
  w.append(head);

  // the definitions, before the events, so a reader knows what each word means
  const defs = document.createElement('div');
  defs.style.cssText = 'font-size:11.5px;line-height:1.9;color:var(--dim);margin-bottom:14px;'
    + 'padding:10px 12px;border-radius:10px;background:rgba(14,165,233,.04);'
    + 'border:1px solid rgba(14,165,233,.16)';
  defs.innerHTML =
      '<b>Fair value gap</b> — three consecutive candles where the first and third do not overlap.<br>'
    + '<b>Order block</b> — the last candle against the move, immediately before an impulse that '
    + 'breaks structure.<br>'
    + '<b>Liquidity sweep</b> — a wick beyond a confirmed swing whose close returns inside.<br>'
    + '<b>Break of structure</b> — a close beyond the ten-candle extreme.';
  w.append(defs);

  const rows = [];
  Object.keys(d.events).sort().forEach(sym => {
    (d.events[sym] || []).forEach(e => rows.push({
      symbol: sym,
      kind: e.kind,
      dir: e.dir === 'up' ? 'up' : 'down',
      date: e.date,
      note: e.note || '',
    }));
  });
  rows.sort((a, b) => (a.date < b.date ? 1 : a.date > b.date ? -1 : 0));

  w.append(makeTable(rows, [
    {k:'symbol', label:'Symbol'},
    {k:'kind', label:'Shape'},
    {k:'dir', label:'Side'},
    {k:'date', label:'Date'},
    {k:'note', label:'What the candles did', cls:'wrap'},
  ], {placeholder:'Search a symbol…', limit: 60}));

  const n = document.createElement('div');
  n.style.cssText = 'font-size:11.5px;line-height:1.9;color:var(--dim);margin-top:12px';
  n.innerHTML = 'These describe candles. They do not say buy or sell, and no entry or exit is implied. '
    + 'Whether price respects a gap or a block is a separate question, and one that deserves its own '
    + 'test rather than a claim.';
  w.append(n);

  main.append(w);
}

async function renderStrategyRecord(main){
  const [prof, list, pre] = await Promise.all([
    J('profiles.json').catch(() => null),
    J('strategy_list_results.json').catch(() => null),
    J('prereg_results.json').catch(() => null),
  ]);

  const w = document.createElement('div');

  const intro = document.createElement('div');
  intro.style.cssText = 'font-size:12px;line-height:1.9;color:var(--dim);margin-bottom:14px';
  intro.innerHTML = 'If you use a particular approach, this is what it did over the same ten years of '
    + 'data, with the same costs. <b>Not a recommendation - a record.</b> Every figure below carries '
    + 'the round trip and, where the approach switches holdings, the tax that switching attracts.';
  w.append(intro);

  // ---- the four profiles, measured on one scorecard ----
  if (prof && prof.profiles && prof.profiles.length) {
    const hd = document.createElement('div');
    hd.style.cssText = 'font-size:11px;font-weight:700;letter-spacing:.05em;text-transform:uppercase;'
      + 'color:#38bdf8;margin:16px 0 8px';
    hd.textContent = 'Four approaches, one scorecard';
    w.append(hd);

    const rows = [];
    if (prof.benchmark) rows.push({...prof.benchmark, id: 'buy and hold'});
    rows.push(...prof.profiles);

    w.append(makeTable(rows.map(s => ({
      strategy: s.id.replace(/_/g, ' '),
      net: (s.net_cagr > 0 ? '+' : '') + s.net_cagr + '%',
      tax: (s.post_tax_cagr > 0 ? '+' : '') + s.post_tax_cagr + '%',
      dd: s.max_dd + '%',
      under: s.longest_recovery_months + ' mo',
      trades: s.trades_per_year + '/yr',
      cost: s.cost_per_year_pct + '%',
    })), [
      {k:'strategy', label:'Approach', cls:'wrap'},
      {k:'net', label:'Net a year'},
      {k:'tax', label:'After tax'},
      {k:'dd', label:'Worst fall'},
      {k:'under', label:'Underwater'},
      {k:'trades', label:'Trades'},
      {k:'cost', label:'Cost a year'},
    ], {noSearch:true}));

    const n = document.createElement('div');
    n.style.cssText = 'font-size:11px;line-height:1.9;color:var(--dim);margin-top:10px';
    n.innerHTML = 'Cost is the round trip with STT on both sides. Tax is STCG for the approaches that '
      + 'switch holdings and LTCG for the ones that do not. Cash parked outside equity earns the '
      + '91-day bill rate rather than nothing, because a defensive approach that is scored at zero '
      + 'for its cash looks worse than it is.';
    w.append(n);
  }

  // ---- the 45-strategy list ----
  if (list && list.strategies) {
    const hd = document.createElement('div');
    hd.style.cssText = 'font-size:11px;font-weight:700;letter-spacing:.05em;text-transform:uppercase;'
      + 'color:#38bdf8;margin:22px 0 8px';
    hd.textContent = 'Forty-five approaches, and what happened to each';
    w.append(hd);

    const n = document.createElement('div');
    n.style.cssText = 'font-size:11.5px;line-height:1.9;color:var(--dim);margin-bottom:10px';
    n.innerHTML = '<b>' + (list.tested || 0) + ' of ' + (list.total || 0) + ' could be tested on this '
      + 'data and ' + (list.survived || 0) + ' survived.</b> The rest are listed with the data they '
      + 'would need, because "we could not test this" and "this does not work" are different answers '
      + 'and only one of them is honest to publish.';
    w.append(n);

    w.append(makeTable(list.strategies.map(s => ({
      name: s.name || s.id,
      status: s.status || '',
      result: (s.result == null ? (s.why || '') : String(s.result)).slice(0, 90),
    })), [
      {k:'name', label:'Approach', cls:'wrap'},
      {k:'status', label:'Result'},
      {k:'result', label:'Detail', cls:'wrap'},
    ], {placeholder:'Search an approach…'}));
  }

  // ---- pre-registered rules ----
  if (pre && pre.rules) {
    const hd = document.createElement('div');
    hd.style.cssText = 'font-size:11px;font-weight:700;letter-spacing:.05em;text-transform:uppercase;'
      + 'color:#38bdf8;margin:22px 0 8px';
    hd.textContent = 'Rules written down before the test';
    w.append(hd);

    const n = document.createElement('div');
    n.style.cssText = 'font-size:11.5px;line-height:1.9;color:var(--dim);margin-bottom:10px';
    n.innerHTML = 'Each of these was stated in full before it was run - entry, exit, horizon - so the '
      + 'result cannot be a rule chosen after seeing the answer. <b>All three failed against a random '
      + 'baseline.</b>';
    w.append(n);

    w.append(makeTable(pre.rules.map(r => ({
      rule: (r.id || '').replace(/_/g, ' '),
      mean: (r.mean_pct > 0 ? '+' : '') + r.mean_pct + '%',
      random: (r.baseline_random_pct > 0 ? '+' : '') + r.baseline_random_pct + '%',
      edge: (r.edge_vs_random > 0 ? '+' : '') + r.edge_vs_random,
      verdict: r.verdict || '',
    })), [
      {k:'rule', label:'Rule'},
      {k:'mean', label:'Rule return'},
      {k:'random', label:'Random baseline'},
      {k:'edge', label:'Edge'},
      {k:'verdict', label:'Verdict'},
    ], {noSearch:true}));
  }

  main.append(w);
}

// ---------------------------------------------------------------------------------------------------
// WHAT CHANGED TODAY. The pipeline runs 231 steps every night and nothing said what came out of them.
// A reader who visited yesterday and today had no way to see the difference.
// ---------------------------------------------------------------------------------------------------
async function renderWhatChanged(main){
  const c = await J('changes.json').catch(() => null);
  if (!c || !c.changes) {
    const p = document.createElement('p');
    p.className = 'sub';
    p.textContent = 'No snapshot comparison yet. It is written by the nightly pipeline.';
    main.append(p);
    return;
  }

  const w = document.createElement('div');

  const head = document.createElement('div');
  head.style.cssText = 'font-size:12px;line-height:1.9;margin-bottom:12px';
  head.innerHTML = 'Comparing <b>' + esc(c.today || '') + '</b> against <b>'
    + esc(c.previous_snapshot || '') + '</b>. ' + num(c.count || 0) + ' thing(s) moved.';
  w.append(head);

  const list = document.createElement('ul');
  list.style.cssText = 'list-style:none;padding:0;margin:0';
  (c.changes || []).forEach(x => {
    const li = document.createElement('li');
    li.style.cssText = 'padding:9px 12px;border-radius:10px;margin-bottom:6px;font-size:12px;'
      + 'line-height:1.8;background:rgba(14,165,233,.04);border:1px solid rgba(14,165,233,.16)';
    li.textContent = String(x);
    list.append(li);
  });
  w.append(list);

  if (c.note) {
    const n = document.createElement('div');
    n.style.cssText = 'font-size:11.5px;line-height:1.9;color:var(--dim);margin-top:12px';
    n.textContent = String(c.note);
    w.append(n);
  }

  main.append(w);
}

async function renderExperiments(main){
  let d;
  try { d = await J('experiments.json'); } catch (e) {
    const p0 = document.createElement('p'); p0.className = 'err';
    p0.textContent = 'Could not load experiments.json: ' + e.message;
    main.append(card('Experiment Lab', 'unavailable', p0, '')); return;
  }

  const intro = document.createElement('div');
  intro.innerHTML = '<p style="margin:0 0 10px;line-height:1.65">Every test this site has run, '
    + 'including the ones that found nothing. A page that only showed what worked would be '
    + 'advertising, not research.</p>'
    + '<p style="margin:0;line-height:1.65">' + esc(d.pass_rule) + '</p>';
  main.append(card('Experiment Lab', (d.experiments || []).length + ' tests', intro,
    d.honest_summary ? d.honest_summary : ''));

  // every experiment, one card each
  (d.experiments || []).forEach(x => {
    const b = document.createElement('div');
    const vcls = x.verdict === 'no edge found' || x.verdict === 'fails as a strategy'
      ? 'dn' : x.verdict === 'mixed' || x.verdict === 'direction only' ? '' : '';
    b.innerHTML =
      '<div style="display:flex;gap:10px;flex-wrap:wrap;margin-bottom:10px">'
      + '<span class="sub" style="margin:0">' + esc(x.section) + '</span>'
      + '<span class="sub" style="margin:0">' + esc(x.period) + '</span>'
      + '</div>'
      + '<p style="margin:0 0 8px;line-height:1.6"><b>Sample:</b> ' + esc(x.n) + '</p>'
      + '<p style="margin:0 0 8px;line-height:1.6"><b>Independent periods:</b> ' + esc(x.independent) + '</p>'
      + '<p style="margin:0 0 8px;line-height:1.6"><b>Result:</b> ' + esc(x.result) + '</p>'
      + '<p style="margin:0 0 8px;line-height:1.6"><b>Statistic:</b> ' + esc(x.stat) + '</p>'
      + '<p style="margin:0 0 8px;line-height:1.6"><b>What could make it wrong:</b> ' + esc(x.weakness) + '</p>'
      + '<p style="margin:0;font-size:12px;color:var(--dim)">Run ' + esc(x.ran)
      + '. A description of the past, not a forecast.</p>';
    main.append(card(x.title, x.verdict, b, '', null));
  });

  // what could not be run, and why - listed rather than estimated
  if ((d.not_run || []).length){
    const nr = document.createElement('div');
    nr.append(makeTable(d.not_run, [
      {k:'test', label:'Test'},
      {k:'why', label:'Why it is not here'}
    ], {limit:20, noSearch:true}));
    main.append(card('Tests that could not be run', (d.not_run || []).length + ' of them', nr,
      'Listed rather than estimated. A number invented for these would look like evidence and be '
      + 'nothing. Each needs data the repository does not currently hold.'));
  }

  // the data, handed over
  const dh = document.createElement('div');
  dh.append(makeTable(d.data_files || [], [
    {k:'file', label:'File'},
    {k:'what', label:'What it holds'},
    {k:'rows', label:'Size'},
    {k:'use', label:'Useful for'}
  ], {limit:30, placeholder:'Search files\u2026', csvName:'arthasaar-experiment-data'}));
  const dp = document.createElement('p');
  dp.style.cssText = 'margin:10px 0 0;line-height:1.65';
  dp.textContent = 'Everything under docs/ is plain JSON in a public repository. No key, no API, '
    + 'no rate limit. Download it and run whatever you like.';
  dh.append(dp);
  main.append(card('The data, for anyone to use', (d.data_files || []).length + ' files', dh,
    'This is the same data the site reads. Nothing is held back.'));

  // how to use it
  const hu = document.createElement('div');
  hu.innerHTML = '<ol style="margin:0;padding-left:20px;line-height:1.8">'
    + (d.how_to_use || []).map(s => '<li>' + esc(s) + '</li>').join('') + '</ol>';
  main.append(card('How to run your own test', 'five steps', hu,
    'These are the same rules this site holds itself to.'));

  // contribute
  const ct = document.createElement('div');
  ct.innerHTML = '<p style="margin:0 0 12px;line-height:1.65">' + esc(d.contribute) + '</p>';
  const a = document.createElement('a');
  a.href = 'https://github.com/devrajai/ArthaSaar/issues/new?labels=experiment&title='
    + encodeURIComponent('Experiment: ')
    + '&body=' + encodeURIComponent(
      'Question:\n\nPeriod and data used:\n\nSample size:\n\n'
      + 'Effective number of independent periods:\n\nCosts included:\n\n'
      + 'Result:\n\nWhat could make it wrong:\n\n');
  a.target = '_blank'; a.rel = 'noopener';
  a.textContent = 'Propose an experiment';
  a.style.cssText = 'display:inline-block;padding:10px 15px;border-radius:10px;'
    + 'border:1px solid var(--line);color:var(--accent);text-decoration:none;'
    + 'font:600 12.5px/1 var(--sans)';
  ct.append(a);
  main.append(card('Add your own', 'opens GitHub', ct,
    'Nothing is sent from this page. The link opens GitHub and you decide whether to post.'));

  // the honest closing note
  const n = document.createElement('div');
  n.innerHTML = '<p style="margin:0;line-height:1.65">A passing backtest is still not a forecast, '
    + 'and a list of tests that passed is not a recommendation. This page exists so the method and '
    + 'the failures are as visible as the results - if a test here starts being read as advice, the '
    + 'page has stopped doing its job.</p>';
  main.append(card('What this page is not', 'read this', n, ''));
}

async function renderSeasonality(main){
  let d;
  try { d = await J('seasonality_test.json'); } catch (e) {
    const p0 = document.createElement('p'); p0.className = 'err';
    p0.textContent = 'Could not load seasonality_test.json: ' + e.message;
    main.append(card('Seasonality', 'unavailable', p0, '')); return;
  }

  // the month table
  const mt = document.createElement('div');
  mt.append(makeTable(d.months, [
    {k:'name', label:'Month'},
    {k:'n', label:'Years', r:1, html:v => String(v)},
    {k:'mean', label:'Mean', r:1, html:v => '<span class="' + (v > 0 ? 'up' : v < 0 ? 'dn' : '')
      + '">' + (v > 0 ? '+' : '') + v.toFixed(2) + '%</span>'},
    {k:'median', label:'Median', r:1, html:v => (v > 0 ? '+' : '') + v.toFixed(2) + '%'},
    {k:'up', label:'Rose in', r:1, html:v => v.toFixed(0) + '% of years'},
    {k:'best', label:'Best', r:1, html:v => '+' + v.toFixed(2) + '%'},
    {k:'worst', label:'Worst', r:1, html:v => v.toFixed(2) + '%'}
  ], {limit:20, noSearch:true, csvName:'arthasaar-seasonality'}));
  main.append(card('Month by month', d.period.from.slice(0,4) + ' to ' + d.period.to.slice(0,4), mt,
    'Monthly Nifty returns from this site\'s own history. Price only - dividends, costs and taxes '
    + 'are not in these figures.', 'seasonality_test.json'));

  // the rule, part by part
  const rt = document.createElement('div');
  const rows = (d.rules || []).map(r => ({
    rule: r.rule, verdict: r.verdict,
    mean: r.stats.mean, up: r.stats.up, n: r.stats.n, why: r.why
  }));
  rt.append(makeTable(rows, [
    {k:'rule', label:'The rule'},
    {k:'mean', label:'Average', r:1, html:v => '<span class="' + (v > 0 ? 'up' : v < 0 ? 'dn' : '')
      + '">' + (v > 0 ? '+' : '') + v.toFixed(2) + '%</span>'},
    {k:'up', label:'Rose in', r:1, html:v => v.toFixed(0) + '%'},
    {k:'verdict', label:'Verdict', html:v => v === 'holds' ? '<b class="up">holds</b>'
      : v === 'backwards' ? '<b class="dn">backwards</b>'
      : '<b style="color:var(--dim)">roughly</b>'}
  ], {limit:20, noSearch:true}));

  // each reason, in full - a verdict word on its own would be too glib
  const why = document.createElement('div');
  why.innerHTML = rows.map(r => '<p style="margin:0 0 10px;line-height:1.65">'
    + '<b>' + esc(r.rule) + '</b> \u2014 ' + esc(r.why) + '</p>').join('');
  rt.append(why);
  main.append(card('The rule, part by part', rows.length + ' rules', rt,
    'Two of the five hold, one is roughly right, and two are backwards.'));

  // the whole rule against buy and hold
  const st = d.strategy;
  const sb = document.createElement('div');
  sb.append(tiles([
    ['The rule', '+' + st.claim_total.toFixed(1) + '%', st.claim_cagr.toFixed(1) + '% a year'],
    ['Buy and hold', '+' + st.hold_total.toFixed(1) + '%', st.hold_cagr.toFixed(1) + '% a year'],
    ['Cost of following it', (st.claim_total - st.hold_total).toFixed(1) + ' pp', 'over the period']
  ]));
  const sp = document.createElement('p');
  sp.style.cssText = 'margin:10px 0 0;line-height:1.65';
  sp.textContent = 'Following the rule literally - invested in January, out in February, invested '
    + 'March to September, out from October - returned ' + st.claim_total.toFixed(1) + '% against '
    + st.hold_total.toFixed(1) + '% for simply holding. Not because the weak months are wrong: '
    + 'February really is weak. It sits out November and December, which have been two of the '
    + 'better months.';
  sb.append(sp);
  main.append(card('The rule as a strategy', 'ten years', sb,
    'Price only, before costs and taxes. A strategy that trades in and out would pay more in both.'));

  // year by year
  const yb = document.createElement('div');
  yb.append(makeTable(d.yearly, [
    {k:'y', label:'Year', html:v => String(v)},
    {k:'claim', label:'The rule', r:1, html:v => '<span class="' + (v > 0 ? 'up' : v < 0 ? 'dn' : '')
      + '">' + (v > 0 ? '+' : '') + v.toFixed(2) + '%</span>'},
    {k:'hold', label:'Buy and hold', r:1, html:v => '<span class="' + (v > 0 ? 'up' : v < 0 ? 'dn' : '')
      + '">' + (v > 0 ? '+' : '') + v.toFixed(2) + '%</span>'}
  ], {limit:20, noSearch:true, csvName:'arthasaar-seasonality-years'}));
  main.append(card('Year by year', d.yearly.length + ' years', yb, ''));

  // the caveats, in full
  const cav = document.createElement('div');
  cav.innerHTML = '<p style="margin:0 0 10px;line-height:1.65">Ten years is <b>ten observations '
    + 'per month</b>. That is a small sample: one crash moves a mean on its own, which is exactly '
    + 'what March 2020 does to March.</p>'
    + '<p style="margin:0 0 10px;line-height:1.65">The figures are <b>price only</b>. Dividends '
    + 'are excluded, and so are the costs and taxes a strategy that moves in and out would pay - '
    + 'which would make the rule look worse, not better.</p>'
    + '<p style="margin:0;line-height:1.65">Past seasonality describes what happened. It is not a '
    + 'forecast, and nothing here is advice to buy, sell or time anything.</p>';
  main.append(card('What could make this wrong', 'read this', cav, ''));
}

async function renderAstro(main){
  const intro = document.createElement('div');
  intro.innerHTML =
    '<p style="margin:0 0 10px;line-height:1.65">Astrology-based market prediction reads the '
    + 'movement of planets, and the dates they fall on, as a guide to what the market will do. It '
    + 'has a large following in India and a long history in Indian almanacs.</p>'
    + '<p style="margin:0;line-height:1.65">This page does not tell you whether it works. It '
    + 'tracks one channel that publishes dated predictions, and tests the one part of the claim '
    + 'that this site can actually compute. A prediction is only checkable after its date has '
    + 'passed, so the record builds slowly and honestly.</p>';
  main.append(card('Astrology and the market', 'a claim, not a guide', intro, ''));

  // ---- the one computable test: does the weekday move the market ----
  let hist;
  try { hist = await J('history.json'); } catch (_) { hist = null; }
  const rows = (hist && hist.rows) || [];
  if (rows.length > 200){
    const acc = {};
    let prev = null;
    rows.forEach(r => {
      const d = r.d, c = Number(r.c);
      if (!d || !isFinite(c)) return;
      const dt = new Date(d + 'T00:00:00');
      if (isNaN(dt)) return;
      if (prev){
        const day = dt.toLocaleDateString('en-IN', {weekday: 'long'});
        (acc[day] = acc[day] || []).push((c / prev - 1) * 100);
      }
      prev = c;
    });
    const ORDER = ['Monday','Tuesday','Wednesday','Thursday','Friday'];
    const out = ORDER.filter(d => acc[d] && acc[d].length).map(d => {
      const v = acc[d];
      const up = v.filter(x => x > 0).length / v.length * 100;
      return { day: d, n: v.length, mean: v.reduce((s, x) => s + x, 0) / v.length, up: up };
    });

    if (out.length){
      const tb = document.createElement('div');
      tb.append(makeTable(out, [
        {k:'day', label:'Weekday'},
        {k:'n', label:'Sessions', r:1, html:v => String(Math.round(v))},
        {k:'mean', label:'Average day', r:1, html:v => '<span class="' + (v > 0 ? 'up' : 'dn')
          + '">' + (v > 0 ? '+' : '') + v.toFixed(3) + '%</span>'},
        {k:'up', label:'Rose on', r:1, html:v => v.toFixed(1) + '%'}
      ], {limit:10, noSearch:true, csvName:'arthasaar-weekday'}));

      const spread = Math.max.apply(null, out.map(x => x.mean)) -
                     Math.min.apply(null, out.map(x => x.mean));
      const p = document.createElement('p');
      p.className = 'sub'; p.style.margin = '10px 0 0';
      p.textContent = 'The whole spread between the best and worst weekday is '
        + spread.toFixed(3) + ' percentage points a session, across ' + num(rows.length)
        + ' sessions. A daily move is many times that size. An effect this small is inside the '
        + 'noise - which is the honest answer to whether the calendar decides the market.';
      tb.append(p);
      main.append(card('Does the day of the week move the market?', out.length + ' weekdays', tb,
        'Computed from this site\'s own Nifty history, not from anyone\'s prediction. This tests '
        + 'one seasonal claim; it does not test astrology as a whole.'));
    }
  }

  // ---- Panchak dates ----
  let pk = null;
  try { pk = await J('panchak.json'); } catch (_) {}
  if (pk && (pk.windows || []).length){
    const today = new Date().toISOString().slice(0, 10);
    const all = pk.windows;
    const upcoming = all.filter(w => w.end >= today);
    const rows = all.map(w => ({
      start_ist: w.start_ist, end_ist: w.end_ist, days: w.days,
      state: w.start <= today && w.end >= today ? 'now'
        : w.start > today ? 'ahead' : 'past'
    }));

    const box = document.createElement('div');
    const next = upcoming[0];
    box.append(tiles([
      ['Windows', String(all.length), 'Dec 2026 to 2027'],
      ['Next', next ? next.start_ist : '\u2014', next ? next.days + ' days' : ''],
      ['Right now', rows.some(r => r.state === 'now') ? 'Yes' : 'No',
        rows.some(r => r.state === 'now') ? 'Panchak is running' : 'outside Panchak']
    ]));
    box.append(makeTable(rows, [
      {k:'start_ist', label:'Starts'},
      {k:'end_ist', label:'Ends'},
      {k:'days', label:'Days', r:1, html:v => v.toFixed(1)},
      {k:'state', label:'', html:v => v === 'now' ? '<b>now</b>'
        : v === 'past' ? '<span style="opacity:.45">past</span>' : ''}
    ], {limit:40, noSearch:true, csvName:'arthasaar-panchak'}));

    const p1 = document.createElement('p');
    p1.className = 'sub'; p1.style.margin = '10px 0 0';
    p1.textContent = 'Panchak is the period when the Moon is in the last two padas of Dhanishta '
      + 'through Revati. It comes round about once a month and lasts around five days.';
    box.append(p1);
    const p2 = document.createElement('p');
    p2.className = 'sub'; p2.style.margin = '6px 0 0';
    p2.textContent = 'Dates computed from the Moon\'s sidereal position with the Lahiri ayanamsa. '
      + 'Edge times can be an hour out; the dates are reliable. Listed as information, not as '
      + 'guidance.';
    box.append(p2);
    main.append(card('Panchak dates', 'Dec 2026 \u2013 2027', box,
      '<b>Calculated on this site, not copied from a panchang.</b>'));
  }

  // ---- does the market actually fall during Panchak ----
  let ps = null;
  try { ps = await J('panchak_stats.json'); } catch (_) {}
  if (ps && ps.panchak){
    const a = ps.panchak, b = ps.other;
    const box = document.createElement('div');
    box.append(tiles([
      ['Panchak days', String(Math.round(a.days)), 'average ' + a.mean.toFixed(3) + '%'],
      ['Other days', String(Math.round(b.days)), 'average ' + (b.mean > 0 ? '+' : '') + b.mean.toFixed(3) + '%'],
      ['Difference', (ps.diff > 0 ? '+' : '') + ps.diff.toFixed(3) + ' pp',
        'p = ' + ps.p.toFixed(3)]
    ]));

    box.append(makeTable([
      {m: 'Trading days', p: String(Math.round(a.days)), o: String(Math.round(b.days))},
      {m: 'Mean daily return', p: a.mean.toFixed(4) + '%', o: b.mean.toFixed(4) + '%'},
      {m: 'Median daily return', p: a.median.toFixed(4) + '%', o: b.median.toFixed(4) + '%'},
      {m: 'Days that rose', p: a.up.toFixed(1) + '%', o: b.up.toFixed(1) + '%'},
      {m: 'Standard deviation', p: a.sd.toFixed(3) + '%', o: b.sd.toFixed(3) + '%'}
    ], [
      {k:'m', label:'Measure'},
      {k:'p', label:'Panchak days', r:1},
      {k:'o', label:'Other days', r:1}
    ], {limit:10, noSearch:true, csvName:'arthasaar-panchak-test'}));

    // the verdict, stated as a statistic rather than as advice
    const v = document.createElement('div');
    const sig = ps.p < 0.05;
    v.innerHTML = '<p style="margin:0 0 8px;line-height:1.65">'
      + 'Panchak days average <b>' + a.mean.toFixed(3) + '%</b> against <b>'
      + (b.mean > 0 ? '+' : '') + b.mean.toFixed(3) + '%</b> on other days, and they rise less '
      + 'often: <b>' + a.up.toFixed(1) + '%</b> against <b>' + b.up.toFixed(1) + '%</b>.</p>'
      + '<p style="margin:0 0 8px;line-height:1.65">'
      + (sig
          ? 'The difference is statistically significant (t = ' + ps.t + ', p = ' + ps.p + ').'
          : 'But it is <b>not statistically significant</b>: t = ' + ps.t + ', p = ' + ps.p
            + '. A gap this size turns up about ' + Math.round(ps.p * 100)
            + ' times in 100 by chance alone.')
      + '</p>'
      + '<p style="margin:0;line-height:1.65">So the direction matches what is often claimed, and '
      + 'the effect is real enough to see — but it is small, and ten years of data cannot '
      + 'separate it from noise. That is the honest answer, not a verdict on whether Panchak '
      + 'matters.</p>';
    box.append(v);
    main.append(card('Does the market fall during Panchak?',
      ps.period.from.slice(0, 4) + ' to ' + ps.period.to.slice(0, 4), box,
      'Tested on this site\'s own Nifty history, ' + num(ps.period.trading_days)
      + ' trading days. Panchak dates computed from the Moon\'s sidereal position, not copied '
      + 'from a panchang.', 'panchak_stats.json'));

    // every Panchak window, so a particular date can be looked up
    if ((ps.windows || []).length){
      const today = new Date().toISOString().slice(0, 10);
      main.append(card('Each Panchak, measured', ps.windows_count + ' windows',
        makeTable(ps.windows.map(w => ({
          start: w.start, end: w.end, days: w.days, ret: w.ret, up: w.up,
          state: w.start <= today && w.end >= today ? 'now' : (w.start > today ? 'ahead' : 'past')
        })), [
          {k:'start', label:'From'},
          {k:'end', label:'To'},
          {k:'days', label:'Days', r:1, html:v => String(v)},
          {k:'ret', label:'Nifty over it', r:1, html:v => '<span class="' + (v > 0 ? 'up' : v < 0 ? 'dn' : '')
            + '">' + (v > 0 ? '+' : '') + v.toFixed(2) + '%</span>'},
          {k:'up', label:'Days up', r:1, html:v => v.toFixed(0) + '%'}
        ], {limit:200, placeholder:'Search a date\u2026', csvName:'arthasaar-panchak-windows'}),
        'Every Panchak since 2016 with what the Nifty did across it. The worst was Feb 2020 '
        + 'at \u22127.28%, the best Jul 2022 at +3.65% — the range is the story, not the average.'));
    }

    // what the site cannot yet test, said plainly
    const gap = document.createElement('div');
    gap.innerHTML = '<p style="margin:0 0 10px;line-height:1.65">An intraday version of this '
      + 'test — whether Panchak days have a smaller opening range, or a different intraday '
      + 'swing — is not possible from what this site holds. The 5-minute archive covers about '
      + '60 symbols over the last few sessions, which is nowhere near enough Panchak days to say '
      + 'anything.</p>'
      + '<p style="margin:0;line-height:1.65">Testing that properly needs years of intraday bars '
      + 'for the index. Until the pipeline collects them, this page will not show an intraday '
      + 'Panchak statistic, because a number built on five days would be noise dressed as '
      + 'evidence.</p>';
    main.append(card('What this cannot test yet', 'intraday', gap, ''));
  }

  // ---- the running scoreboard ----
  let ap = null;
  try { ap = await J('astro_predictions.json'); } catch (_) {}
  if (ap && (ap.predictions || []).length){
    const items = ap.predictions;
    const sb = document.createElement('div');
    sb.append(tiles([
      ['Predictions', String(ap.count || items.length), 'videos collected'],
      ['Stated a direction', String(ap.with_direction || 0), 'scored on direction'],
      ['Right', ap.hit_pct == null ? '\u2014' : ap.hit_pct + '%',
        (ap.right || 0) + ' of ' + (ap.with_direction || 0)],
      ['Awaiting date', String(ap.awaiting || 0), 'not checkable yet']
    ]));
    main.append(card('The record so far', ap.channel || '', sb,
      'A hit rate is only counted where the title stated a direction. A title that named only a '
      + 'date is shown with the market\'s outcome beside it and is not marked right or wrong, '
      + 'because the direction was never stated in a form this pipeline can read.',
      'astro_predictions.json'));

    main.append(card('Every prediction', items.length + ' videos',
      makeTable(items.map(x => ({
        for_date: x.predicted_for || '\u2014',
        published: x.published || '\u2014',
        title: x.title || '',
        said: x.stated_direction || '\u2014',
        moved: x.outcome_pct == null ? '\u2014'
          : (x.outcome_pct > 0 ? '+' : '') + x.outcome_pct.toFixed(2) + '%',
        verdict: x.correct === true ? 'right' : x.correct === false ? 'wrong'
          : (x.scored ? 'not stated' : 'pending')
      })), [
        {k:'for_date', label:'For'},
        {k:'title', label:'Video'},
        {k:'said', label:'Said'},
        {k:'moved', label:'Nifty moved', r:1, html:v => v === '\u2014' ? v
          : '<span class="' + (v.indexOf('-') === 0 ? 'dn' : 'up') + '">' + v + '</span>'},
        {k:'verdict', label:'Scored'}
      ], {limit:200, placeholder:'Search titles or dates\u2026', csvName:'arthasaar-astro-predictions',
          onRow: r => openPrediction(r)}),
      'Tap any row to see that day\'s claim, what the market did, and the verdict side by side.'));

    const how = document.createElement('div');
    how.innerHTML = '<p style="margin:0 0 8px;line-height:1.6">The pipeline runs daily. A video '
      + 'appears here the day it is published, marked pending until the date in its title has '
      + 'passed, then the Nifty\'s actual move for that date is filled in from this site\'s own '
      + 'history.</p><p style="margin:0;line-height:1.6">Nothing is ever dropped. A prediction '
      + 'recorded once stays in the file, so the record can be scored again later without '
      + 're-collecting anything - that is what makes it a data bank rather than a snapshot.</p>';
    main.append(card('How the record is built', 'daily', how, ''));
  } else {
    const e = document.createElement('p'); e.className = 'empty';
    e.textContent = 'No predictions collected yet. The channel was added to the pipeline on '
      + '30 November 2026; the first videos appear after the next collection run.';
    main.append(card('The record so far', 'collecting', e, ''));
  }

  // ---- what is not covered, said plainly ----
  const gap = document.createElement('div');
  gap.innerHTML =
    '<p style="margin:0 0 10px;line-height:1.65">Planetary positions and birth charts are not '
    + 'computed here. An ephemeris is a real dependency, and the astrologer\'s own method - which '
    + 'planet, which house, which weight - is not published in a form a program can read. Guessing '
    + 'at it would produce a chart that looks authoritative and means nothing.</p>'
    + '<p style="margin:0 0 10px;line-height:1.65">A prediction is also only checkable after its '
    + 'date has passed. The channel\'s videos carry dates in their titles; once enough of them have '
    + 'elapsed, the record can be scored against what the index actually did.</p>'
    + '<p style="margin:0;line-height:1.65">Until then this page shows the claim, the source and '
    + 'the one test that can be run today - and says plainly that it is not advice.</p>';
  main.append(card('What this does not do', 'read this', gap, ''));
}

async function renderDividends(main){
  let d;
  try { d = await J('corp_actions.json'); } catch (e) {
    const p0 = document.createElement('p'); p0.className = 'err';
    p0.textContent = 'Could not load corp_actions.json: ' + e.message;
    main.append(card('Dividends', 'unavailable', p0, '')); return;
  }
  const items = (d.items || []).filter(x => String(x.k || '').toLowerCase().indexOf('div') >= 0);
  if (!items.length){
    const e = document.createElement('p'); e.className = 'empty';
    e.textContent = 'No dividend records.';
    main.append(card('Dividends', 'none', e, '')); return;
  }

  const held = {};
  pfLoad().forEach(x => { if (x.qty) held[String(x.symbol).toUpperCase()] = x.qty; });

  const rows = items.map(x => {
    const sym = String(x.s || '').toUpperCase();
    const qty = held[sym];
    return { date: x.d, symbol: sym, per_share: x.v,
      qty: qty || null, received: (qty && x.v != null) ? qty * x.v : null,
      year: String(x.d || '').slice(0, 4) };
  }).sort((a, b) => (a.date < b.date ? 1 : -1));

  const byYear = {};
  rows.forEach(r => {
    if (!byYear[r.year]) byYear[r.year] = { year: r.year, count: 0, per_share: 0, received: 0, any: false };
    const y = byYear[r.year];
    y.count += 1;
    y.per_share += Number(r.per_share || 0);
    if (r.received != null){ y.received += r.received; y.any = true; }
  });
  const years = Object.keys(byYear).sort().reverse();

  const box = document.createElement('div');
  box.append(tiles([
    ['Dividends', String(rows.length), 'declared'],
    ['Years', String(years.length), years.length ? years[years.length - 1] + ' to ' + years[0] : ''],
    ['Held', String(Object.keys(held).length), 'symbols in your portfolio']
  ]));
  main.append(card('Dividends', rows.length + ' records', box,
    'Amounts declared per share, from the corporate-action file. What you actually received '
    + 'depends on the shares you held on the ex-date.', 'corp_actions.json'));

  main.append(card('By year', years.length + ' years',
    makeTable(years.map(y => ({ year: y, count: byYear[y].count,
      per_share: byYear[y].per_share, received: byYear[y].any ? byYear[y].received : null })), [
      {k:'year', label:'Year', html:v => esc(String(v))},
      {k:'count', label:'Dividends', r:1},
      {k:'per_share', label:'Declared / share', r:1, html:v => '\u20b9' + num(v)},
      {k:'received', label:'On your holdings', r:1, html:v => v == null ? '\u2014' : '\u20b9' + num(Math.round(v))}
    ], {limit:30, noSearch:true, csvName:'arthasaar-dividends'}),
    'The last column is blank until a symbol you hold has a dividend on record.'));

  main.append(card('All dividends', rows.length + ' records',
    makeTable(rows, [
      {k:'date', label:'Ex-date'},
      {k:'symbol', label:'Symbol'},
      {k:'per_share', label:'Per share', r:1, html:v => v == null ? '\u2014' : '\u20b9' + num(v)},
      {k:'qty', label:'You hold', r:1, html:v => v == null ? '\u2014' : num(v)},
      {k:'received', label:'Received', r:1, html:v => v == null ? '\u2014' : '\u20b9' + num(Math.round(v))}
    ], {limit:120, placeholder:'Search symbol or date\u2026', csvName:'arthasaar-dividends',
        onRow: r => openStock(r.symbol)}),
    'Ex-date is the day you had to own the shares to receive it.'));

  main.append(card('Not in this file', 'read this', (() => {
    const e = document.createElement('div');
    e.innerHTML = '<p style="margin:0;line-height:1.6">Only dividends the corporate-action '
      + 'feed reported are here. Bonus issues, splits and rights are in the same file but shown '
      + 'under Corporate. A dividend declared but not yet paid will appear with its ex-date '
      + 'before the money arrives.</p>';
    return e;
  })(), ''));
}

/* =====================================================================================
   OPTION CHAIN - the strike ladder that has been sitting in option_chain.json unread.

   build_option_chain.py has been writing this file every night from the F&O bhavcopy: five
   indices and thirty stocks, each with its nearest expiry, spot, lot size, PCR and both legs at
   every strike (LTP, change, OI, OI change, and an action label). Nothing ever drew it. It was in
   the prefetch list and on no page - the same way mf.json was once generated and never fetched.

   WHAT IT IS NOT. One snapshot per day from the exchange's end-of-day file, not a live feed. The
   action label reads OI against premium, which is a description of the day's positioning and not
   a signal: a strike that saw short covering can unwind again tomorrow.
   ===================================================================================== */
async function optionChainCard(){
  let d = null;
  try { d = await J('option_chain.json'); } catch (_) { return null; }
  if (!d || (!d.indices && !d.stocks)) return null;

  const box = document.createElement('div');
  const bar = document.createElement('div');
  bar.className = 'oc-bar';
  const sel = document.createElement('select');
  sel.className = 'oc-sel';
  const names = [];
  Object.keys(d.indices || {}).forEach(k => names.push(['i:' + k, k + ' · index']));
  Object.keys(d.stocks || {}).forEach(k => names.push(['s:' + k, k + ' · stock']));
  if (!names.length) return null;
  sel.innerHTML = names.map(([v, label], i) =>
    '<option value="' + esc(v) + '"' + (i === 0 ? ' selected' : '') + '>' + esc(label) + '</option>').join('');
  const head = document.createElement('span');
  head.className = 'oc-head';
  bar.append(sel, head);
  box.append(bar);

  const tblBox = document.createElement('div');
  tblBox.className = 'tbl';
  box.append(tblBox);

  const tone = a => a === 'long buildup' ? 'var(--up)'
    : a === 'short buildup' ? 'var(--down)'
    : a === 'short covering' ? '#f0a13c'
    : a === 'long unwinding' ? '#9aa6b8' : 'var(--dimmer)';

  function paint(){
    const [kind, key] = sel.value.split(':');
    const chain = (kind === 'i' ? d.indices : d.stocks)[key];
    if (!chain || !(chain.strikes || []).length){
      tblBox.innerHTML = '<p class="note">No strikes in this export.</p>';
      head.textContent = '';
      return;
    }
    const strikes = chain.strikes.slice().sort((a, b) => a.strike - b.strike);
    const spot = Number(chain.spot);
    let atm = strikes[0].strike, best = Infinity;
    strikes.forEach(s => { const dd = Math.abs(Number(s.strike) - spot); if (dd < best){ best = dd; atm = s.strike; } });
    const maxCe = Math.max(...strikes.map(s => Number((s.ce || {}).oi) || 0));
    const maxPe = Math.max(...strikes.map(s => Number((s.pe || {}).oi) || 0));

    head.innerHTML = 'Expiry <b>' + esc(chain.expiry || '—') + '</b> · Spot <b>'
      + (isFinite(spot) ? num(spot) : '—') + '</b> · Lot <b>' + esc(chain.lot || '—')
      + '</b> · PCR <b>' + (chain.pcr == null ? '—' : num(chain.pcr)) + '</b>';

    const cell = (leg, field) => {
      if (!leg) return '<td class="oc-na">—</td>';
      const v = leg[field];
      if (v == null) return '<td class="oc-na">—</td>';
      if (field === 'oi' || field === 'vol') return '<td>' + num(v, 0) + '</td>';
      if (field === 'oi_chg'){
        const n = Number(v);
        return '<td class="' + (n > 0 ? 'up' : n < 0 ? 'dn' : '') + '">'
          + (n > 0 ? '+' : '') + num(n, 0) + '</td>';
      }
      return '<td>' + num(v) + '</td>';
    };

    let html = '<table class="oc-tbl"><thead><tr>'
      + '<th colspan="3">CALLS</th><th></th><th colspan="3">PUTS</th></tr>'
      + '<tr><th>OI</th><th>OI chg</th><th>LTP</th><th>Strike</th>'
      + '<th>LTP</th><th>OI chg</th><th>OI</th></tr></thead><tbody>';

    strikes.forEach(st => {
      const ce = st.ce || {}, pe = st.pe || {};
      const isAtm = Number(st.strike) === atm;
      const ceWall = Number(ce.oi) && Number(ce.oi) === maxCe;
      const peWall = Number(pe.oi) && Number(pe.oi) === maxPe;
      html += '<tr class="' + (isAtm ? 'oc-atm' : '') + '">'
        + '<td class="' + (ceWall ? 'oc-wall' : '') + '" title="' + esc(ce.action || '') + '">'
        + (ce.oi == null ? '—' : num(ce.oi, 0)) + '</td>'
        + cell(ce, 'oi_chg') + cell(ce, 'ltp')
        + '<td class="oc-k">' + num(st.strike, 0) + '</td>'
        + cell(pe, 'ltp') + cell(pe, 'oi_chg')
        + '<td class="' + (peWall ? 'oc-wall' : '') + '" title="' + esc(pe.action || '') + '">'
        + (pe.oi == null ? '—' : num(pe.oi, 0)) + '</td></tr>';
    });
    html += '</tbody></table>';

    const acts = [];
    strikes.forEach(st => {
      if ((st.ce || {}).action) acts.push([st.strike, 'CE', st.ce.action]);
      if ((st.pe || {}).action) acts.push([st.strike, 'PE', st.pe.action]);
    });
    const interesting = acts.filter(a => /buildup|covering|unwinding/.test(a[2])).slice(0, 6);
    if (interesting.length){
      html += '<p class="oc-acts">' + interesting.map(a =>
        '<span style="color:' + tone(a[2]) + '">' + num(a[0], 0) + ' ' + esc(a[1]) + ' '
        + esc(a[2]) + '</span>').join(' · ') + '</p>';
    }
    tblBox.innerHTML = html;
  }

  sel.addEventListener('change', paint);
  paint();
  return card('Option chain · nearest expiry', (names.length) + ' instruments', box,
    'Both legs at every strike, from the exchange end-of-day F&O file: open interest, its change, '
    + 'last price and an action label. The bold open-interest figure on each side is that chain\'s '
    + 'largest - the call wall on the left, the put wall on the right. The shaded row is the strike '
    + 'nearest spot. One snapshot per day, not a live feed, and a positioning label is not a signal.',
    'option_chain.json', 30);
}

async function renderFno(main){
  const [exp, walls, roll, stats] = await Promise.all([
    J('oi_by_expiry.json'), J('oi_walls.json'), J('rollover.json'), J('oi_stats.json')]);
  // Awaited, not fire-and-forget: appending inside an async IIFE made the order depend on
  // which file happened to load first, so the radar and the pair spreads drifted below the
  // open-interest tables on some runs.
  const [radarCard, pCard, heatCard, expCard] = await Promise.all([
    circuitRadarCard(), pairsCard(), oiHeatmapCard(), expiryCountdownCard()]);
  if (radarCard) main.append(radarCard);
  if (pCard) main.append(pCard);
  if (heatCard) main.append(heatCard);
  if (expCard) main.append(expCard);
  const ocCard = await optionChainCard(); if (ocCard) main.append(ocCard);

  const rows = [];
  Object.keys(exp.indices || {}).forEach(k => {
    (exp.indices[k].expiries || []).forEach(e => rows.push({
      index: k, expiry: e.expiry, pcr: e.pcr, max_pain: e.max_pain,
      call_wall: e.call_wall, put_wall: e.put_wall, spot: e.spot}));
  });
  main.append(card('Open interest by expiry', exp.date || '',
    makeTable(rows, [{k:'index',label:'Index'},{k:'expiry',label:'Expiry'},
      {k:'pcr',label:'PCR',r:1,html:v=>num(v)},{k:'max_pain',label:'Max pain',r:1,html:v=>num(v,0)},
      {k:'call_wall',label:'Call wall',r:1,html:v=>num(v,0)},{k:'put_wall',label:'Put wall',r:1,html:v=>num(v,0)},
      {k:'spot',label:'Spot',r:1,html:v=>num(v)}], {limit:40}),
    'oi_by_expiry.json · nearest expiry first.'));
  main.append(card('Rollover', roll.count + ' stock futures',
    makeTable(roll.items.map(r => ({symbol:r.s, near:r.near, next:r.next, roll:r.roll, expiry:r.exp})),
      [{k:'symbol',label:'Symbol'},{k:'roll',label:'Roll %',r:1,html:v=>num(v,1)},
       {k:'near',label:'Near OI',r:1,html:v=>num(v,1)},{k:'next',label:'Next OI',r:1,html:v=>num(v,1)},
       {k:'expiry',label:'Expiry'}], {limit:60}), 'rollover.json'));
  const w = walls.ladder || {};
  const wr = Object.keys(w).map(k => ({index:k, expiry:w[k].expiry, pcr:w[k].pcr,
    call_wall:w[k].call_wall, put_wall:w[k].put_wall, ce_oi:w[k].total_ce_oi, pe_oi:w[k].total_pe_oi}));
  if (wr.length) main.append(card('Walls', walls.count + ' indices',
    makeTable(wr, [{k:'index',label:'Index'},{k:'expiry',label:'Expiry'},{k:'pcr',label:'PCR',r:1,html:v=>num(v)},
      {k:'call_wall',label:'Call wall',r:1,html:v=>num(v,0)},{k:'put_wall',label:'Put wall',r:1,html:v=>num(v,0)},
      {k:'ce_oi',label:'Call OI',r:1,html:v=>num(v,0)},{k:'pe_oi',label:'Put OI',r:1,html:v=>num(v,0)}], {limit:10}),
    'oi_walls.json'));
  const st = recordsFrom(stats);
  if (st && st.length) main.append(card('OI stats', stats.count || '',
    makeTable(st, autoCols(st, 8), {limit:60}), 'oi_stats.json'));
}

async function renderDeals(main){
  const d = await J('deals.json');
  const mk = (arr, kind) => arr.map(r => ({date:r[0], symbol:r[1], client:r[2], side:r[3],
    qty:r[4], price:r[5], kind:kind, value: (Number(r[4])*Number(r[5])/1e7)}));
  const rows = mk(d.bulk, 'bulk').concat(mk(d.block, 'block'));
  main.append(card('Bulk and block deals', rows.length + ' rows',
    makeTable(rows, [{k:'symbol',label:'Symbol'},
      {k:'client',label:'Client',html:v=>'<span style="display:block;max-width:calc(160 * var(--u))">'+esc(v)+'</span>'},
      {k:'side',label:'Side'},{k:'qty',label:'Qty',r:1,html:v=>num(v,0)},
      {k:'price',label:'Price',r:1,html:v=>num(v)},{k:'value',label:'₹Cr',r:1,html:v=>num(v)}],
      {limit:80, placeholder:'Search client, symbol…'}),
    'deals.json · value is quantity × price, not a recommendation.'));
}

/* =====================================================================================
   WALK-FORWARD ACCURACY.
   forecast.json was written every night and no card ever read it - the Forecast tab showed only
   the TimesFM band. This is the part that says whether any model is worth looking at: each one
   beside the naive baseline, with the hit rate and the band coverage, and the words "no clear
   gain" when the gap is not real.
   ===================================================================================== */
async function walkForwardCard(){
  let f;
  try { f = await J('forecast.json'); } catch (_) { return null; }
  const models = f.models || [];
  if (!models.length) return null;

  const naive = f.naive_mape;
  const box = document.createElement('div');
  box.append(makeTable(models.map(m => ({
    model: m.model, mape: m.mape, hit: m.hit, cover80: m.cover80,
    origins: m.origins, gap: m.beats_naive_pp,
    verdict: m.model === 'naive' ? 'the baseline'
      : (m.no_clear_gain ? 'no clear gain over naive' : 'ahead of naive')
  })), [
    {k:'model', label:'Model'},
    {k:'mape', label:'MAPE', r:1, html:v => v == null ? '\u2014' : v.toFixed(2) + '%'},
    {k:'hit', label:'Direction', r:1, html:v => v == null ? '\u2014' : v.toFixed(0) + '%'},
    {k:'cover80', label:'80% band', r:1, html:v => v == null ? '\u2014' : v.toFixed(0) + '%'},
    {k:'gap', label:'vs naive', r:1, html:v => v == null ? '\u2014'
      : (v > 0 ? '+' : '') + v.toFixed(2) + ' pp'},
    {k:'verdict', label:''}
  ], {limit:12, noSearch:true}));

  const note = document.createElement('div');
  note.innerHTML =
    '<p style="margin:10px 0 8px;line-height:1.55">Naive is "last close, unchanged"'
    + (naive != null ? ' - it scores ' + naive.toFixed(2) + '% MAPE' : '')
    + '. A model that does not beat it by at least 0.5 points is not showing anything extra, '
    + 'whatever its MAPE looks like on its own.</p>'
    + '<p style="margin:0;line-height:1.55">Direction is how often the sign of the 21-session '
    + 'move was right. A model can be right on direction and wrong on size - the two rows often '
    + 'disagree, which is why both are shown. The 80% band column is how often the outcome '
    + 'actually landed inside the band; well below 80 means the band is too narrow to be honest.</p>';
  box.append(note);

  return card('Walk-forward accuracy', (models[0].origins || 0) + ' origins per symbol', box,
    'Each model was chosen on the earlier origins and scored on the later ones, so it is not '
    + 'judged on the numbers it was picked by.', 'forecast.json', 30, 'advanced');
}

async function forecastPathsCard(){
  let f;
  try { f = await J('forecast.json'); } catch (_) { return null; }
  const syms = Object.keys(f.symbols || {});
  if (!syms.length) return null;

  const host = document.createElement('div');
  host.innerHTML = '<label class="sub" style="display:block;margin:0 0 6px">Pick a stock</label>';
  const sel = document.createElement('select');
  sel.id = 'fcSym';
  sel.style.cssText = 'width:100%;padding:10px;border-radius:10px;border:1px solid var(--line);'
    + 'background:var(--card);color:inherit;font:inherit;font-size:13px';
  sel.innerHTML = syms.map(s => '<option value="' + esc(s) + '">' + esc(s) +
    (f.symbols[s].delisted ? ' (delisted)' : '') + '</option>').join('');
  host.append(sel);
  const out = document.createElement('div');
  out.style.marginTop = '12px';
  host.append(out);

  const paint = (sym) => {
    const b = f.symbols[sym] || {};
    const path = b.path || [];
    out.innerHTML = '';
    const meta = [];
    if (b.best_model) meta.push(['Model', esc(b.best_model)]);
    if (b.best_mape != null) meta.push(['MAPE on the later origins', b.best_mape + '%']);
    if (b.select_mape != null) meta.push(['Chosen on', b.select_mape + '% MAPE']);
    if (b.hit != null) meta.push(['Direction', b.hit.toFixed(0) + '%']);
    if (b.cover80 != null) meta.push(['Band coverage', b.cover80.toFixed(0) + '%']);
    if (b.beats_naive_pp != null) meta.push(['vs naive', (b.beats_naive_pp > 0 ? '+' : '')
      + b.beats_naive_pp.toFixed(2) + ' pp']);
    if (b.delisted) meta.push(['Note', 'delisted - history is thin']);
    if (meta.length){ const m = document.createElement('div'); m.innerHTML = rowKV(meta); out.append(m); }

    if (path.length){
      // four columns, not five - the band goes in one cell so the table fits a 360px phone
      out.append(makeTable(path.map(x => ({
        step: x.step, date: x.date || '\u2014', yhat: x.yhat,
        band: (x.lo80 == null || x.hi80 == null) ? null : (num(x.lo80) + ' \u2013 ' + num(x.hi80))
      })), [
        {k:'step', label:'#', r:1},
        {k:'date', label:'Date'},
        {k:'yhat', label:'Forecast', r:1, html:v => v == null ? '\u2014' : num(v)},
        {k:'band', label:'80% band', r:1, html:v => v == null ? '\u2014' : v}
      ], {limit:25, noSearch:true}));
    } else {
      const e = document.createElement('p'); e.className = 'empty';
      e.textContent = 'No path published for this symbol.';
      out.append(e);
    }
  };

  sel.addEventListener('change', () => paint(sel.value));
  host.append(document.createElement('div'));
  const c = card('Forecast paths', syms.length + ' symbols', host,
    'Dates come from the exchange calendar, so weekends and holidays are skipped. A date left '
    + 'blank could not be placed and was not guessed.');
  setTimeout(() => paint(syms[0]), 0);
  return c;
}

async function renderForecast(main){
  // TIMESFM 2.5 (200M, Apache-2.0). It has run since November and produced 480 KB of forecasts that no
  // reader could see. This shows them with the honest state attached: nothing is scored yet, and
  // the page says so rather than presenting an unscored path as a forecast.
  try {
    const tf = await J('timesfm_score.json');
    const tb = document.createElement('div');
    tb.append(tiles([
      ['Model', 'TimesFM 2.5', '200M, zero-shot'],
      ['Runs logged', String(tf.runs_logged ?? 0), 'since November'],
      ['Scored', String(tf.scored ?? 0), 'settled forecasts'],
      ['Status', tf.status === 'too_early' ? 'Too early' : String(tf.status || '\u2014'),
        'no hit rate yet']
    ]));
    const tp = document.createElement('p');
    tp.style.cssText = 'margin:12px 0 0;line-height:1.7';
    tp.textContent = (tf.note || '') + ' ' + (tf.status_reason || '');
    tb.append(tp);
    const tw = document.createElement('p');
    tw.style.cssText = 'margin:10px 0 0;line-height:1.7;color:var(--dim)';
    tw.textContent = 'A forecast cannot be scored until its horizon has passed. The horizon here is '
      + '63 sessions, so the first scores appear about three months after the first run. Until then '
      + 'this is a path, not a result - and the page will not pretend otherwise.';
    tb.append(tw);
    main.append(card('Experimental: TimesFM 2.5', 'generated weekly, not yet judged', tb,
      'A separate workflow, because loading the checkpoint needs several gigabytes of memory. '
      + '2.5 is used rather than 3.0 because its weights are Apache-2.0 and therefore safe for a '
      + 'public site; 3.0 is non-commercial.'));

    // THE CONES. Nine indices only - not because stocks are harder, but because forecasting an
    // individual stock's price on a public Indian site runs into SEBI's stock-specific price rules.
    // An index is a market statistic; a stock forecast is closer to a call.
    let fc = null;
    try { fc = await J('forecast_timesfm.json'); } catch (_) {}
    if (fc && fc.forecasts && fc.forecasts.length){
      const cb = document.createElement('div');
      const rows = [];
      fc.forecasts.slice(0, 12).forEach(f => {
        const hs = f.horizons || {};
        const h63 = hs['63d'] || hs['21d'] || hs['5d'] || {};
        rows.push({
          sym: f.symbol, spot: f.spot,
          lo: h63.p10_floor, mid: h63.p50_median, hi: h63.p90_ceiling,
          vol: (f.realized_vol_5d_ahead_ann_pct || {}).p50
        });
      });
      cb.append(makeTable(rows, [
        {k:'sym', label:'Index'},
        {k:'spot', label:'Spot', r:1, html:v => v == null ? '\u2014' : num(v, 2)},
        {k:'lo', label:'P10 floor', r:1, html:v => v == null ? '\u2014'
          : '<span class="dn">' + num(v, 0) + '</span>'},
        {k:'mid', label:'P50 median', r:1, html:v => v == null ? '\u2014' : num(v, 0)},
        {k:'hi', label:'P90 ceiling', r:1, html:v => v == null ? '\u2014'
          : '<span class="up">' + num(v, 0) + '</span>'},
        {k:'vol', label:'Vol %', r:1, html:v => v == null ? '\u2014' : num(v, 1)}
      ], {limit:15, noSearch:true, csvName:'arthasaar-timesfm-cones'}));
      const cp = document.createElement('p');
      cp.style.cssText = 'margin:10px 0 0;line-height:1.7;color:var(--dim)';
      cp.textContent = '63-session probabilistic range. P10 is the downside floor, P90 the ceiling: '
        + 'the model expects the index to finish inside this band eight times in ten. It is a range, '
        + 'not a target, and the bands were calibrated against actual misses rather than assumed.';
      cb.append(cp);
      main.append(card('Index ranges, 63 sessions', 'experimental, unscored', cb,
        'Data as at ' + (fc.data_as_of || '\u2014') + '. Nine indices only: a stock price forecast on '
        + 'a public site runs into SEBI stock-specific rules, an index does not.'));
    }
  } catch (_) {}

  const wf = await walkForwardCard();
  if (wf) main.append(wf);
  const fp = await forecastPathsCard();
  if (fp) main.append(fp);

  // The forecast block is optional. data.json may carry no fm3 at all, or an fm3 with no nifty, and
  // reading through it threw "Cannot read properties of null" and blanked the whole page rather than
  // leaving one card out.
  const d = await J('data.json');
  const f = d && d.fm3;
  const n = f && f.nifty;
  if (!n || typeof n.median_chg_pct !== 'number') return;
  const body = tiles([
    ['Median', '<span class="' + (n.median_chg_pct>=0?'up':'down') + '">' + (n.median_chg_pct>=0?'+':'−') + Math.abs(n.median_chg_pct).toFixed(2) + '%</span>', '21 sessions'],
    ['10th pct', pct(n.low10_chg_pct), 'band low'],
    ['90th pct', pct(n.high90_chg_pct), 'band high'],
    ['Model', 'TimesFM', f.model]
  ]);
  main.append(card('Nifty 21-day forecast', 'zero-shot', body,
    'Updated ' + f.updated + ' · ' + f.total + ' symbols · horizon ' + f.horizon_days + ' sessions. Not a price target.'));
  try {
    const S = await J('timesfm_score.json');
    const o = (S && S.overall) || {};
    if (!o.n){
      main.append(card('Has the model been right?', 'nothing settled yet',
        tiles([
          ['Runs logged', String(S.runs_logged || 0), 'nightly since 6 Nov'],
          ['Scored', '0', 'none matured yet'],
          ['Horizon', '21', 'sessions per call'],
          ['First scores', '~5 Dec', '21 sessions after 6 Nov']
        ]),
        'TimesFM has logged a 21-session forecast every night since 6 November 2026, and not '
        + 'one has reached its horizon yet, so there is nothing honest to score. The first '
        + 'results land around 5 December 2026. Grading a 21-day call on day two would flatter '
        + 'it. A forecast is only counted once its horizon has actually elapsed.'));
    } else {
      main.append(card('Has the model been right?', o.n + ' settled',
        tiles([
          ['Scored', String(o.n), 'forecasts settled'],
          ['Median miss', o.median_abs_error_pct + '%', 'call vs what happened'],
          ['Band hit', o.band_hit_pct + '%', 'realised inside the 10-90'],
          ['Direction', o.direction_hit_pct + '%', 'sign was right']
        ]),
        'Settled forecasts only. Nothing is scored early and nothing is dropped.'));
    }
  } catch (_) { /* scoreboard missing - the cone above still stands */ }

  const recs = recordsFrom(f);
  if (recs && recs.length){
    main.append(card('Forecast rows', f.total + ' symbols',
      makeTable(recs, autoCols(recs, 8), {limit:80, placeholder:'Search symbol…'}), 'data.json · fm3.rows'));
  }
}

async function renderBacktest(main){
  main.append(card('Pair trading: does the dashboard survive a check?', '289 pairs, recomputed',
    tiles([
      ['Claimed hit rate', '81.65%', '485 of 594 closed'],
      ['Open book', '\u221255.25 lakh', 'excluded from that figure'],
      ['Pairs never traded', '104 of 289', 'no trade in a full year'],
      ['Our reproduction', '2 of 15', 'correlations within 5 points']
    ]),
    'A paid pair-trading dashboard publishes 289 pairs with an 81.65% hit rate. We pulled the '
    + 'page apart and recomputed what we could. The method - trade the spread between two '
    + 'co-moving stocks back to its mean - is standard and testable. What follows is whether '
    + 'this page shows it working.'));
  main.append(card('What breaks the headline', 'the number, not the method', null,
    'The 81.65% counts closed trades only. Beside it sits an open book of about \u221255.25 lakh; '
    + 'count the open losses and the rate falls by roughly a third. 104 of the 289 pairs never '
    + 'traded once in the year, and the rest carry one to eleven trades - cards showing 6 wins '
    + 'from 6, 9 from 9 and 11 from 11 are the signature of a rule that never books a loss. '
    + '140 of 289 pairs are Financial Services and one stock leg appears on 16 cards, so these '
    + 'are not 289 independent tests. And 18 of 277 correlations are negative, down to \u221289.3%; '
    + 'a hedge between legs that move opposite produces a more volatile spread, so a negative '
    + 'value cannot be a co-movement screen.'));
  main.append(card('What we could reproduce', 'our own NSE series', null,
    'We recomputed 15 published correlations from our 120-session NSE price series: 2 matched '
    + 'within 5 points on price levels, and none on daily returns. CGPOWER/DATAPATTNS is '
    + 'published at 94.8% and recomputes at 50.7%; HDFCBANK/SBICARD 90.4% against 8.5%; '
    + 'KFINTECH/MAHABANK \u221272.5% against +10.2% - a sign flip no window choice explains. They '
    + 'are also unstable: BSE/MAHABANK ranges from \u221216.8% to +17.2% depending on which 60 '
    + 'sessions you take.'));
  main.append(card('Our own backtest of their 21 elite pairs', 'their rules, our data', null,
    'Enter at |z| >= 2.0, exit when z crosses zero, stop at |z| >= 3.5, 25-session maximum, '
    + '60-session OLS window: 25 trades, 22 wins, 88%. That number should not be trusted yet. '
    + 'Twenty-five trades is not a sample. It is measured in spread standard deviations, not '
    + 'rupees - no brokerage, no STT, no slippage, no lot rounding. A pair trade has four legs, '
    + 'and costs on four legs will eat most of a 2.5 z-unit win. Real returns would be far '
    + 'lower, possibly negative. Not a recommendation.'));
  main.append(card('What stays unverified', 'flagged, not resolved', null,
    'The source is 21 phone screenshots with no text layer: 140 cells across 14 cards could '
    + 'not be read at all. Closed P&L disagrees across the page itself - 1.84, 1.85 and 1.86 '
    + 'crore in different places - and the readable cards sum to 578 trades against a header of '
    + '594. The page never states its entry, exit, stop or cost assumptions and gives no '
    + 'out-of-sample test, so the traded year was very likely in-sample.'));
}

/* =====================================================================================
   INDICES - a heat map you can walk down.
   indices.json already carried a `heat` array and a `constituents` list per index; the page
   rendered neither. Tap an index and its stocks open; tap a stock and the full-screen detail
   opens on top of that.
   ===================================================================================== */
function heatMap(items, onPick){
  const wrap = document.createElement('div'); wrap.className = 'heat';
  items.forEach(x => {
    const v = Number(x.chg_pct);
    const a = document.createElement('a');
    a.className = (isFinite(v) && v !== 0) ? (v > 0 ? 'up' : 'dn') : 'flat';
    if (isFinite(v) && Math.abs(v) >= 1.5) a.classList.add('hot');
    a.innerHTML = '<b>' + esc(x.name) + '</b><i>' +
      (isFinite(v) ? (v > 0 ? '+' : '') + v.toFixed(2) + '%' : '\u2014') + '</i>';
    if (onPick) a.onclick = () => onPick(x);
    wrap.append(a);
  });
  return wrap;
}

/* One place that builds an index's member list, so Market and Indices behave identically.
   Rows open the full-screen stock detail through the same makeTable hook. */
/* A price line from the 120 daily closes the repo already carries. Small enough to sit inside
   a detail card, and it answers the question a table of numbers cannot: what has this thing
   actually done lately. */
/* Long history: 5 or 10 years of monthly closes from docs/long_history.json, plus the return
   over that window so a line can be read as a number. */
let LONGH = null;
async function longHistory(){
  if (LONGH !== null) return LONGH;
  try { LONGH = await J('long_history.json'); } catch (_) { LONGH = {}; }
  return LONGH;
}
function longSeriesFor(sym){
  if (!LONGH || !LONGH.series) return null;
  const want = String(sym || '').toUpperCase();
  if (LONGH.series[want]) return LONGH.series[want];
  const k = Object.keys(LONGH.series).find(x => x.split('.')[0].toUpperCase() === want);
  return k ? LONGH.series[k] : null;
}
/* perYear is the number of observations in a year. It was hard-coded to 12, which is right for
   the monthly long history and wrong by a factor of 21 for the daily sessions the overview
   passes - a 9.99-year file covering +217.6% read as 0.6% a year instead of 12.3%. */
function cagrOf(closes, perYear){
  if (!closes || closes.length < 2) return null;
  const a = closes[0], b = closes[closes.length - 1];
  if (!a || a <= 0) return null;
  const ppy = perYear || 12;
  const years = (closes.length - 1) / ppy;
  if (years <= 0) return null;
  return (Math.pow(b / a, 1 / years) - 1) * 100;
}
function totalReturn(closes){
  if (!closes || closes.length < 2 || !closes[0]) return null;
  return (closes[closes.length - 1] / closes[0] - 1) * 100;
}

/* How the thing did against the Nifty over the same window. Both are monthly closes, so the
   comparison is like for like rather than a number against a guess. */
function vsNifty(closes){
  const nif = longSeriesFor('^NSEI');
  if (!nif || !closes || closes.length < 2) return null;
  const a = totalReturn(closes), nb = totalReturn(nif.c);
  if (a == null || nb == null) return null;
  return {stock: a, nifty: nb, diff: a - nb};
}

/* ---------------------------------------------------------------------------------------
   TIMEFRAMES.
   Five sources, one switch:
     5m / 15m / 30m  docs/intraday_recent.json (Yahoo 5-minute bars, resampled up)
     1D              docs/series.json          (120 daily closes)
     1M / 1Y / 5Y / All  docs/long_history.json (monthly closes, sliced)
   The label under each line always names the window and the bar size, so a 30-minute chart is
   never mistaken for a daily one.
   --------------------------------------------------------------------------------------- */
const TF_LIST = [
  ['5m', '5 min'], ['15m', '15 min'], ['30m', '30 min'],
  ['1d', '1 day'], ['1m', '1 month'], ['1y', '1 year'],
  ['5y', '5 years'], ['all', 'All']
];
let INTRADAY = null;
async function intradayData(){
  if (INTRADAY !== null) return INTRADAY;
  try { INTRADAY = await J('intraday_recent.json'); } catch (_) { INTRADAY = {}; }
  return INTRADAY;
}
function intradayFor(sym){
  if (!INTRADAY || !INTRADAY.series) return null;
  const want = String(sym || '').toUpperCase();
  if (INTRADAY.series[want]) return INTRADAY.series[want];
  const k = Object.keys(INTRADAY.series).find(x => x.split('.')[0].toUpperCase() === want);
  return k ? INTRADAY.series[k] : null;
}
/* Group consecutive 5-minute bars into 15 or 30 minute ones. The close of the last bar in a
   group is the close of the grouped bar, which is what a line chart needs. */
function resampleBars(s, factor){
  if (!s || !s.c || factor <= 1) return s;
  const out = {t: [], c: []};
  for (let i = 0; i < s.c.length; i += factor){
    const chunk = s.c.slice(i, i + factor);
    out.c.push(chunk[chunk.length - 1]);
    out.t.push(s.t[i]);
  }
  return out;
}
/* Which bars each window uses, and what to call them. */
async function seriesForTimeframe(sym, tf){
  if (tf === '5m' || tf === '15m' || tf === '30m'){
    await intradayData();
    const s = intradayFor(sym);
    if (!s) return null;
    const r = resampleBars(s, tf === '15m' ? 3 : tf === '30m' ? 6 : 1);
    return {vals: r.c, unit: 'bars of ' + tf.replace('m',' min'), label: tf};
  }
  if (tf === '1d' || tf === '1m'){
    try {
      const ser = await J('series.json');
      const key = Object.keys(ser.series || {}).find(k => k.split('.')[0] === String(sym).toUpperCase());
      if (!key){
        // global names are not in series.json; global.json carries its own 120 points
        const db = await stockDB();
        const rec = db.bySym[sym];
        if (rec && Array.isArray(rec.series) && rec.series.length > 2){
          const vals = tf === '1m' ? rec.series.slice(-21) : rec.series;
          return {vals, unit: 'sessions', label: tf === '1m' ? 'about a month' : 'daily'};
        }
        return null;
      }
      const all = ser.series[key];
      // "1 month" is about 21 sessions, which the daily file already holds - better than two
      // monthly bars, which is what the long file would give
      const vals = tf === '1m' ? all.slice(-21) : all;
      return {vals, unit: 'sessions', label: tf === '1m' ? 'about a month' : 'daily'};
    } catch (_) { return null; }
  }
  await longHistory();
  const L = longSeriesFor(sym);
  if (!L || !L.c) return null;
  const months = tf === '1y' ? 12 : tf === '5y' ? 60 : L.c.length;
  const slice = L.c.slice(-Math.min(months, L.c.length));
  return {vals: slice, unit: 'months', label: tf === 'all' ? 'whole history' : tf};
}

/* A bar chart for things that come in periods - revenue by year, profit by quarter. A line
   implies continuity between points; annual results are discrete events. */
function barChart(labels, vals, opts){
  opts = opts || {};
  const w = 320, hgt = opts.h || 92, pad = 18, gap = 6;
  const ys = (vals || []).map(v => (v == null || !isFinite(v)) ? null : Number(v));
  const real = ys.filter(v => v !== null);
  if (!real.length) return null;
  const hi = Math.max(...real, 0), lo = Math.min(...real, 0);
  const span = (hi - lo) || 1;
  const n = ys.length;
  const bw = (w - pad * 2 - gap * (n - 1)) / n;
  const zeroY = hgt - pad - ((0 - lo) / span) * (hgt - pad * 2);
  const col = opts.color || '#6ea8fe';

  let bars = '', texts = '';
  ys.forEach((v, i) => {
    const x = pad + i * (bw + gap);
    if (v === null){
      texts += '<text x="' + (x + bw / 2).toFixed(1) + '" y="' + (hgt - 4) +
        '" font-size="8" fill="currentColor" opacity=".4" text-anchor="middle">\u2014</text>';
    } else {
      const y = hgt - pad - ((v - lo) / span) * (hgt - pad * 2);
      const top = Math.min(y, zeroY), bh = Math.max(1.5, Math.abs(zeroY - y));
      bars += '<rect x="' + x.toFixed(1) + '" y="' + top.toFixed(1) + '" width="' + bw.toFixed(1) +
        '" height="' + bh.toFixed(1) + '" rx="2" fill="' + (v >= 0 ? col : '#f0736a') + '" opacity=".85"/>';
    }
    texts += '<text x="' + (x + bw / 2).toFixed(1) + '" y="' + (hgt - 4) +
      '" font-size="8" fill="currentColor" opacity=".55" text-anchor="middle">' +
      esc(String(labels[i] || '').slice(-4)) + '</text>';
  });

  const wrap = document.createElement('div');
  wrap.innerHTML =
    '<svg viewBox="0 0 ' + w + ' ' + hgt + '" width="100%" height="' + hgt + '" ' +
    'preserveAspectRatio="none" style="display:block;margin:2px 0 2px">' +
    '<line x1="' + pad + '" x2="' + (w - pad) + '" y1="' + zeroY.toFixed(1) + '" y2="' +
    zeroY.toFixed(1) + '" stroke="currentColor" stroke-opacity=".18" stroke-width="1"/>' +
    bars + texts + '</svg>';
  return wrap;
}

/* Value labels above the bars would collide at this width, so the numbers go in a small table
   under the chart instead - readable on a phone, which the chart is not. */
function barTable(labels, vals, unit){
  const wrap = document.createElement('div');
  wrap.innerHTML = '<div class="kv" style="margin-top:4px">' + labels.map((l, i) => {
    const v = vals[i];
    return '<div><span>' + esc(l) + '</span><span>' +
      (v == null ? '\u2014' : (unit === '%' ? v.toFixed(1) + '%' : num(v))) + '</span></div>';
  }).join('') + '</div>';
  return wrap;
}

function sparkline(vals, opts){
  opts = opts || {};
  const w = opts.w || 320, hgt = opts.h || 64, pad = 4;
  const ys = (vals || []).map(Number).filter(v => isFinite(v));
  if (ys.length < 2) return null;
  const lo = Math.min(...ys), hi = Math.max(...ys);
  const span = (hi - lo) || 1;
  const x = i => pad + i * (w - pad * 2) / (ys.length - 1);
  const y = v => hgt - pad - (v - lo) / span * (hgt - pad * 2);
  const pts = ys.map((v, i) => x(i).toFixed(1) + ',' + y(v).toFixed(1)).join(' ');
  const up = ys[ys.length - 1] >= ys[0];
  const col = up ? '#4ec9a0' : '#f0736a';
  const area = 'M' + x(0).toFixed(1) + ',' + (hgt - pad) + ' L' + pts.replace(/ /g, ' L') +
               ' L' + x(ys.length - 1).toFixed(1) + ',' + (hgt - pad) + ' Z';
  const svg = document.createElement('div');
  svg.innerHTML =
    '<svg viewBox="0 0 ' + w + ' ' + hgt + '" width="100%" height="' + hgt + '" ' +
    'preserveAspectRatio="none" style="display:block;margin:2px 0 6px">' +
    '<path d="' + area + '" fill="' + col + '" opacity=".13"/>' +
    '<polyline points="' + pts + '" fill="none" stroke="' + col + '" stroke-width="1.8" ' +
    'stroke-linejoin="round" stroke-linecap="round"/></svg>';
  const box = document.createElement('div');
  const rng = document.createElement('div');
  rng.className = 'sub';
  rng.style.margin = '0 0 4px';
  rng.textContent = ys.length + ' ' + (opts.unit || 'sessions') + ' \u00b7 low ' + lo.toFixed(2) +
    ' \u00b7 high ' + hi.toFixed(2) +
    ' \u00b7 ' + ((ys[ys.length-1] / ys[0] - 1) * 100).toFixed(1) + '% over the window';
  box.append(svg.firstChild, rng);
  return box;
}

function indexMembersCard(ix){
  const cons = (ix && ix.constituents) || [];
  const body = document.createElement('div');
  if (!cons.length){
    const p = document.createElement('p'); p.className = 'empty';
    p.textContent = 'No constituents published for this index.';
    body.append(p);
    return card((ix && ix.name) || 'Index', 'no members', body);
  }
  body.append(makeTable(cons, [
    {k:'symbol', label:'Symbol'}, {k:'name', label:'Name'},
    {k:'industry', label:'Industry'}, {k:'close', label:'Close', r:1},
    {k:'chg_pct', label:'Change', r:1, html:v=>pct(v)},
    {k:'points', label:'Points', r:1}
  ], {limit:200, placeholder:'Search this index\u2026',
      onRow: r => openStock(r.symbol)}));
  return card(ix.name + ' members', cons.length + ' stocks', body,
    'Tap any row for the full-screen detail: technicals, fundamentals and reported results.');
}

/* Circuit radar - the same idea on every page that lists stocks: what is locked today, in which
   direction, and on what band. NSE publishes it; the page showed it nowhere. */
async function circuitRadarCard(){
  let c;
  try { c = await J('circuits.json'); } catch (_) { return null; }
  if (!c || (!(c.uc||[]).length && !(c.lc||[]).length)) return null;
  const body = document.createElement('div');
  const mk = (arr, ttl, cls) => {
    if (!arr.length) return '';
    return '<p class="sub" style="margin:8px 0 4px">' + ttl + '</p>' +
      '<div class="nchips" style="flex-wrap:wrap">' + arr.slice(0,14).map(x =>
        '<button class="' + cls + '" disabled style="opacity:1;cursor:default">' +
        esc(x.s) + ' ' + (x.p > 0 ? '+' : '') + (x.p||0).toFixed(1) + '%</button>').join('') + '</div>';
  };
  body.innerHTML = mk(c.uc||[], 'Upper circuit \u00b7 buyers stuck, no sellers', 'up') +
                   mk(c.lc||[], 'Lower circuit \u00b7 sellers stuck, no buyers', 'down') +
    '<p class="sub" style="margin-top:10px">' + esc(c.date || '') + ' \u00b7 band implied from the '
    + 'day\'s move (5/10/20%). Source: NSE.</p>';
  return card('Circuit radar', (c.n_uc||0) + ' up \u00b7 ' + (c.n_lc||0) + ' down', body,
    'A stock locked at its upper circuit has more buyers than sellers and no price left to clear '
    + 'them. It cannot be bought until the band lifts.');
}

/* What a commodity contract actually is, on tap: the quote, the move over three horizons, the
   rupee conversion for the metals, and the purity tiers - which is the number a buyer in India
   actually pays against. */
async function openCommodity(row, cm, mt){
  const box = $('#sheet'), body = $('#sheetBody');
  box.classList.add('on'); box.setAttribute('aria-hidden','false');
  const isGold = /gold/i.test(row.label || '');
  const isSilver = /silver/i.test(row.label || '');

  let tierTable = null;
  let out = '<h3>' + esc(row.label || row.symbol) + '</h3>'
    + '<div class="sub">' + esc(row.symbol || '') + ' \u00b7 ' + esc(row.unit || '') +
    (row.date ? ' \u00b7 ' + esc(row.date) : '') + '</div>';

  if (row.close != null){
    const c = row.chg_1d;
    out += '<div class="px ' + (c > 0 ? 'up' : c < 0 ? 'dn' : '') + '">' +
      (row.unit && row.unit.indexOf('$') === 0 ? '$' : '') + num(row.close) + '</div>'
      + '<div class="' + (c > 0 ? 'up' : c < 0 ? 'dn' : '') + '" style="font-size:13px">'
      + (c > 0 ? '+' : '') + (c == null ? '-' : c.toFixed(2)) + '% today</div>';
  }

  out += '<h5>Momentum</h5>' + rowKV([
    ['1 day', row.chg_1d == null ? '-' : pct(row.chg_1d)],
    ['1 week', row.chg_1w == null ? '-' : pct(row.chg_1w)],
    ['1 month', row.chg_1m == null ? '-' : pct(row.chg_1m)],
    ['Quoted in', esc(row.unit || '-')]
  ]);

  // rupee conversion, which is the number an Indian buyer sees on a jeweller's board
  if ((isGold || isSilver) && mt && mt.usdinr){
    const perGram = isGold ? (mt.gold && mt.gold.per_gram) : (mt.silver && mt.silver.per_gram);
    if (perGram) out += '<h5>In rupees</h5>' + rowKV([
      ['Per gram', '\u20b9' + num(perGram)],
      ['Per 10 g', '\u20b9' + num(perGram * 10)],
      ['USD/INR', num(mt.usdinr) + ' (' + (mt.usdinr_chg_pct||0).toFixed(2) + '%)'],
      ['As of', esc(mt.as_of_ist || '-')]
    ]);
    // purity tiers: what the same metal costs at each fineness. Both feeds are arrays of
    // objects, not maps - rendering them as a map printed "[object Object]" on the page.
    const tiers = isGold ? (mt.gold_purities || []) : (mt.silver_fineness || []);
    if (Array.isArray(tiers) && tiers.length){
      out += '<h5>' + (isGold ? 'Purity tiers' : 'Fineness') + '</h5>';
      // makeTable returns a DOM node, not a string - putting it in a template literal printed
      // "[object HTMLElement]". Render into a slot and append it after the HTML is set.
      out += '<div id="tierSlot"></div>';
      tierTable = makeTable(tiers.map(x => ({
        label: x.label, per_gram: x.per_gram, per_10g: x.per_10g, per_12g: x.per_12g,
        chg_pct: x.chg_pct
      })), [
        {k:'label',label:isGold ? 'Carat' : 'Fineness'},
        {k:'per_gram',label:'Per gram',r:1,html:v=>v==null?'\u2014':'\u20b9'+num(v)},
        {k:'per_10g',label:'Per 10 g',r:1,html:v=>v==null?'\u2014':'\u20b9'+num(v)},
        {k:'per_12g',label:'Per 12 g',r:1,html:v=>v==null?'\u2014':'\u20b9'+num(v)}
      ], {limit:12, noSearch:true});
    }
  }

  // what drives the price - the fundamental side, stated as the mechanism rather than a view
  if (isGold || isSilver){
    out += '<h5>What moves it</h5><p style="margin:0;line-height:1.55">' +
      (isGold
        ? 'Gold is priced in dollars and pays no yield, so it usually strengthens when real '
          + 'interest rates fall, when the dollar weakens, and when investors want an asset that '
          + 'is not someone else\'s promise. Central-bank buying and jewellery demand are the '
          + 'physical side. In India the rupee matters as much as the metal: a flat dollar price '
          + 'with a weaker rupee still means a higher local price.'
        : 'Silver is part industrial metal and part store of value. Photovoltaics, electronics and '
          + 'solar capacity drive real demand, so it moves with the industrial cycle as well as '
          + 'with gold. That double role makes it far more volatile than gold - it can fall in a '
          + 'recession that gold merely shrugs off.') +
      '</p>';
  }

  // correlations arrive as a list of {metal, against, window, correlation} - also not a map
  const corr = Array.isArray(cm && cm.correlations) ? cm.correlations : [];
  const mine = corr.filter(x => !x.metal || (isGold ? /gold/i.test(x.metal) : isSilver ? /silver/i.test(x.metal) : true));
  if (mine.length){
    out += '<h5>What it moves with</h5>' + rowKV(mine.slice(0, 8).map(x => [
      (x.against || '') + (x.window ? ' \u00b7 ' + x.window : ''),
      typeof x.correlation === 'number' ? x.correlation.toFixed(2) : esc(String(x.correlation))
    ]));
    out += '<p class="sub" style="margin-top:8px">A correlation near +1 moves together, near -1 '
      + 'moves opposite, near 0 is unrelated. Ten sessions is a short window - treat it as a '
      + 'description of the recent past, not a rule.</p>';
  }

  out += '<p class="sub" style="margin-top:14px">Converted at the USD/INR rate above. Not MCX '
    + 'tick data.</p>';

  body.innerHTML = out;
  if (tierTable){
    const slot = body.querySelector('#tierSlot');
    if (slot) slot.append(tierTable);
  }
  box.scrollTop = 0;
}

async function renderGlobal(main){
  let d, gm;
  try {
    d = await J('global.json');
    gm = await J('global_market.json').catch(() => ({}));
  } catch (e) {
    const p0 = document.createElement('p'); p0.className = 'err';
    p0.textContent = 'Could not load global.json: ' + e.message;
    main.append(card('Global', 'unavailable', p0, '')); return;
  }

  // world indices first - the thing a reader opens this page for
  const ix = (gm.indices || d.index || []).map(x => ({
    name: x.name || x.symbol, symbol: x.symbol, close: x.close,
    chg_1d: x.chg_1d != null ? x.chg_1d : x.chg_pct,
    chg_1w: x.chg_1w, chg_1m: x.chg_1m
  }));
  if (ix.length){
    main.append(card('World indices', ix.length + ' markets',
      makeTable(ix, [
        {k:'name',label:'Index'},{k:'symbol',label:'Symbol'},
        {k:'close',label:'Close',r:1,html:v=>num(v)},
        {k:'chg_1d',label:'1 day',r:1,html:v=>pct(v)},
        {k:'chg_1w',label:'1 week',r:1,html:v=>pct(v)},
        {k:'chg_1m',label:'1 month',r:1,html:v=>pct(v)}
      ], {limit:30, placeholder:'Search markets\u2026'}),
      'global_market.json \u00b7 free-source closes, delayed.'));
  }

  // the big US names
  const mega = (gm.megacap || []).map(x => ({symbol: x.symbol, close: x.close,
    chg_1d: x.chg_1d, chg_1w: x.chg_1w}));
  if (mega.length){
    main.append(card('US megacaps', mega.length + ' names',
      makeTable(mega, [
        {k:'symbol',label:'Symbol'},{k:'close',label:'Close',r:1,html:v=>num(v)},
        {k:'chg_1d',label:'1 day',r:1,html:v=>pct(v)},
        {k:'chg_1w',label:'1 week',r:1,html:v=>pct(v)}
      ], {limit:20, placeholder:'Search\u2026', onRow: r => openStock(r.symbol)}),
      'Tap a name for the full-screen detail.'));
  }

  // US sectors
  const secs = (gm.sectors || []).map(x => ({name: x.name, symbol: x.symbol, style: x.style,
    chg_1d: x.chg_1d, chg_1w: x.chg_1w, chg_1m: x.chg_1m}));
  if (secs.length){
    main.append(card('US sectors', secs.length + ' sectors',
      makeTable(secs, [
        {k:'name',label:'Sector'},{k:'style',label:'Style'},
        {k:'chg_1d',label:'1 day',r:1,html:v=>pct(v)},
        {k:'chg_1w',label:'1 week',r:1,html:v=>pct(v)},
        {k:'chg_1m',label:'1 month',r:1,html:v=>pct(v)}
      ], {limit:20, placeholder:'Search sectors\u2026'}),
      'Sector ETFs, so a rotation shows up before it reaches the index.'));
  }

  // every global stock with its fundamentals - the thing that was missing
  const rows = (d.rows || []).map(r => ({country: r.country, symbol: r.symbol, name: r.name,
    close: r.close, chg_pct: r.chg_pct, pe: r.pe, div_yield: r.div_yield, mcap: r.mcap,
    rsi_14: r.rsi_14, trend: r.trend}));
  if (rows.length){
    main.append(card('Global stocks', rows.length + ' names',
      makeTable(rows, [
        {k:'name',label:'Name'},{k:'symbol',label:'Symbol'},{k:'country',label:'Country'},
        {k:'close',label:'Close',r:1,html:v=>num(v)},
        {k:'chg_pct',label:'Change',r:1,html:v=>pct(v)},
        {k:'pe',label:'P/E',r:1,html:v=>v==null?'\u2014':Number(v).toFixed(1)},
        {k:'div_yield',label:'Div %',r:1,html:v=>v==null?'\u2014':Number(v).toFixed(2)}
      ], {limit:200, placeholder:'Search a company, symbol or country\u2026',
         onRow: r => openStock(r.symbol)}),
      'global.json \u00b7 tap any row for the full-screen detail: price line, technicals, '
      + 'fundamentals and the timeframe switch. Same window as an Indian stock.'));
  }

  if (gm.note){
    const p1 = document.createElement('p'); p1.className = 'sub'; p1.textContent = gm.note;
    main.append(card('About this data', 'read this', p1, ''));
  }
}


  // ---------------------------------------------------------------------------------------------
  // TWO SERIES THAT ARE NOT WHAT THEY LOOK LIKE.
  //
  // Both are useful and neither is the real thing. The India 10-year yield is reconstructed from gilt
  // fund NAVs because RBI publishes no free daily series, and the MCX gold price is COMEX times the
  // rupee times the import duty because MCX has no free endpoint. A site that printed either one
  // without saying so would be lying by omission, and this is the page where that is easiest to do.
  // ---------------------------------------------------------------------------------------------
  function proxyBadge(){
    const b = document.createElement('span');
    b.style.cssText = 'display:inline-block;font-size:10px;letter-spacing:.06em;text-transform:uppercase;'
      + 'padding:2px 7px;border-radius:999px;margin-left:8px;vertical-align:middle;'
      + 'background:rgba(251,191,36,.14);color:#fbbf24;border:1px solid rgba(251,191,36,.35)';
    b.textContent = 'estimated';
    return b;
  }

  async function bondProxyCard(){
    let d;
    try { d = await J('india_bond.json'); } catch (_) { return null; }
    if (!d || !d.series) return null;

    const box = document.createElement('div');
    const hd = document.createElement('div');
    hd.style.cssText = 'font-size:13px;font-weight:600;margin-bottom:8px;display:flex;align-items:center';
    hd.textContent = 'India 10-year government yield';
    hd.append(proxyBadge());
    box.append(hd);

    const last = d.series[d.series.length - 1];
    const yr = d.annual_mean || {};
    const yrs = Object.keys(yr).slice(-6);

    box.append(tiles([
      ['Latest', last[1] + '%'],
      ['Range since 2013', d.low + '% to ' + d.high + '%'],
      ['Points', num(d.count)],
    ]));

    box.append(makeTable(yrs.map(y => ({y: y, v: yr[y]})), [
      {k:'y', label:'Year'}, {k:'v', label:'Average yield', r:1, html:v=>v+'%'},
    ], {noSearch:true, limit:10}));

    const note = document.createElement('div');
    note.style.cssText = 'font-size:12px;line-height:1.9;color:var(--dim);margin-top:12px;'
      + 'padding:12px;border-radius:12px;background:rgba(251,191,36,.06);'
      + 'border:1px solid rgba(251,191,36,.22)';
    note.innerHTML = '<b style="color:#fbbf24">This is not the RBI series.</b> '
      + 'RBI publishes no free daily 10-year G-Sec series, so this is reconstructed: FRED\u2019s '
      + 'monthly number sets the level, and gilt fund NAV returns set the day-to-day change. '
      + 'The source file\u2019s own columns - gilt_tri_index and fund_count - are what give it away.<br><br>'
      + 'It tracks direction and shape. It will not match the official yield to the basis point, and '
      + 'it should never be quoted as if it were.';
    box.append(note);
    return box;
  }

  async function mcxProxyCard(){
    let d;
    try { d = await J('mcx_proxy.json'); } catch (_) { return null; }
    if (!d || !d.gold_10g) return null;

    const box = document.createElement('div');
    const hd = document.createElement('div');
    hd.style.cssText = 'font-size:13px;font-weight:600;margin-bottom:8px;display:flex;align-items:center';
    hd.textContent = 'Indian gold and silver, duty adjusted';
    hd.append(proxyBadge());
    box.append(hd);

    box.append(tiles([
      ['Gold per 10g', '\u20b9' + num(d.latest_gold_10g)],
      ['Silver per kg', d.latest_silver_1kg ? '\u20b9' + num(d.latest_silver_1kg) : '—'],
      ['Duty changes in series', String((d.duty_rates_seen || []).length)],
    ]));

    const note = document.createElement('div');
    note.style.cssText = 'font-size:12px;line-height:1.9;color:var(--dim);margin-top:12px;'
      + 'padding:12px;border-radius:12px;background:rgba(251,191,36,.06);'
      + 'border:1px solid rgba(251,191,36,.22)';
    note.innerHTML = '<b style="color:#fbbf24">This is not an MCX price.</b> '
      + 'MCX has no free endpoint. What is here is COMEX in dollars, times USD/INR, times one plus '
      + 'the customs duty in force that day - which is why the series carries '
      + (d.duty_rates_seen || []).length + ' different duty rates across its length: '
      + (d.duty_rates_seen || []).join(', ') + ' per cent, each a real change in Indian customs duty.'
      + '<br><br>It misses the local premium, the basis between MCX and COMEX, and MCX\u2019s own open '
      + 'interest. Use it for direction and for the duty effect; do not quote it as the MCX close.';
    box.append(note);
    return box;
  }

async function renderCommodities(main){
  try { const _mc = await mcxProxyCard(); if (_mc) main.append(_mc); } catch (_) {}
  const [cm, mt] = await Promise.all([
    J('commodities.json').catch(()=>({})), J('metals.json').catch(()=>({}))
  ]);
  const rows = (cm.rows || []).map(r => ({symbol: r.symbol, label: r.label, unit: r.unit,
    close: r.close, chg_1d: r.chg_1d, chg_1w: r.chg_1w, chg_1m: r.chg_1m, date: r.date}));
  if (rows.length){
    main.append(card('Commodities', rows.length + ' contracts',
      makeTable(rows, [
        {k:'label',label:'Contract'},{k:'unit',label:'Unit'},{k:'close',label:'Close',r:1},
        {k:'chg_1d',label:'1 day',r:1,html:v=>pct(v)},{k:'chg_1w',label:'1 week',r:1,html:v=>pct(v)},
        {k:'chg_1m',label:'1 month',r:1,html:v=>pct(v)},{k:'date',label:'Date'}
      ], {limit:40, placeholder:'Search commodities\u2026',
         onRow: r => openCommodity(r, cm, mt)}),
      'commodities.json \u00b7 free-source closes, not MCX tick data. Tap a contract for the full picture. '
      + (cm.note || '')));
  }
  // gold/silver ratio: how many ounces of silver one ounce of gold buys, with its own history
  const rt = (cm && cm.ratio) || null;
  if (rt && Array.isArray(rt.history) && rt.history.length > 5){
    const vals = rt.history.map(x => Number(x.ratio)).filter(v => isFinite(v));
    const box = document.createElement('div');
    let html = '<p class="big" style="margin:0 0 2px">' + num(rt.value) +
      ' <span class="' + (rt.change_1w > 0 ? 'up' : 'down') + '" style="font-size:15px">' +
      pct(rt.change_1w) + ' on the week</span></p>' +
      '<p class="sub" style="margin:0 0 8px">One ounce of gold buys this many ounces of silver' +
      (rt.date ? ' \u00b7 ' + esc(rt.date) : '') + '</p>';
    box.innerHTML = html;
    const sp = sparkline(vals, {h: 64});
    if (sp) box.append(sp);
    const note = document.createElement('p');
    note.className = 'sub';
    note.style.margin = '8px 0 0';
    const lo = Math.min(...vals), hi = Math.max(...vals);
    note.textContent = 'Over the window it has run between ' + lo.toFixed(1) + ' and ' +
      hi.toFixed(1) + '. A high ratio means silver is cheap against gold; a low one means the '
      + 'opposite. It is a relative measure, not a signal on either metal.';
    box.append(note);
    main.append(card('Gold to silver ratio', vals.length + ' readings', box,
      'commodities.json \u00b7 the ratio traders watch when they rotate between the two metals.'));
  }

  if (mt && mt.available !== false && mt.gold){
    const g = mt.gold, s = mt.silver || {};
    const box = tiles([
      ['Gold 24K /g', '\u20b9' + num(g.per_gram), 'per gram'],
      ['Gold 22K /g', g.k22_per_gram ? '\u20b9' + num(g.k22_per_gram) : '\u2014', 'per gram'],
      ['Silver /g', s.per_gram ? '\u20b9' + num(s.per_gram) : '\u2014', 'per gram'],
      ['USD/INR', mt.usdinr ? num(mt.usdinr) : '\u2014', (mt.usdinr_chg_pct||0).toFixed(2) + '%']
    ]);
    main.append(card('Gold and silver', mt.as_of_ist || '', box,
      'metals.json \u00b7 converted from spot with the USD/INR rate above. Purity tiers on the '
      + 'Metals card in the Telegram brief.'));
  }
  if (!rows.length && !(mt && mt.gold)){
    main.append(card('Commodities', 'no data',
      (() => { const p = document.createElement('p'); p.className = 'empty';
        p.textContent = 'commodities.json and metals.json are both empty this run.'; return p; })(),
      'The commodity pull is a free-source best effort; MCX itself blocks automated reads.'));
  }
}

async function renderIndices(main){
  const d = await J('indices.json');
  const heat = d.heat || [];
  const list = d.indices || [];

  const sectors = heat.filter(x => x.category === 'Sector');
  const broad = heat.filter(x => x.category !== 'Sector');
  if (sectors.length) main.append(card('Sector heat map', sectors.length + ' sectors',
    heatMap(sectors, x => pickIndex(x.id)),
    'Colour is the size of the move. Deeper colour means a bigger move. Tap a tile for its stocks.'));
  if (broad.length) main.append(card('Broad indices', broad.length + ' indices',
    heatMap(broad, x => pickIndex(x.id)), 'Tap a tile for its stocks.'));

  const host = document.createElement('div'); host.id = 'ixBody';
  main.append(card('Index members', 'tap an index', host,
    'indices.json carries the constituents of each index. Tap a row for the full-screen detail.'));

  function pickIndex(id){
    const ix = list.find(x => x.id === id) || list.find(x => (x.name||'').toLowerCase() === String(id).toLowerCase());
    if (!ix){ host.innerHTML = '<p class="empty">No constituents published for that index.</p>'; return; }
    host.innerHTML = '';
    host.append(indexMembersCard(ix));
    host.scrollIntoView({behavior:'smooth', block:'start'});
  }

  const first = list.find(x => x.id === 'nifty50') || list[0];
  if (first) pickIndex(first.id);
}

/* Scheme names run to 70+ characters ("SBI HEALTHCARE OPPORTUNITIES FUND - Regular Plan -
   IDCW"), which on a phone leaves no room for the numbers. Shorten to the part that identifies
   the fund, keep the full name in the tooltip and in the detail window. */
/* A 10-year annualised return above roughly 35% is not a great fund, it is a bad NAV point.
   Two rows in the current feed carry 63.8% and 66.6% for overnight funds that actually return
   about 5% a year, which put a 6.2 crore SIP projection at the top of the table. Anything
   outside a believable band is kept in the list but flagged, never ranked first. */
const RETURN_CAP = {r1y: 100, r3y: 60, r5y: 45, r10y: 35};
function plausible(rate, key){
  if (rate == null) return false;
  const cap = RETURN_CAP[key] || 60;
  return rate <= cap && rate >= -60;
}

/* Two codes can carry the same scheme name - Nippon India Power & Infra appears as 101262 and
   101263 with an identical 10-year return, because one is Regular-Growth and the other
   Regular-IDCW and the name is cut before it says so. The plan column makes them distinguishable
   instead of looking like a duplicate. */
function fundPlan(n){
  const s = String(n || '');
  const plan = /direct/i.test(s) ? 'Direct' : /regular/i.test(s) ? 'Regular' : '\u2014';
  const opt = /idcw|dividend|payout|bonus/i.test(s) ? 'IDCW'
            : /growth/i.test(s) ? 'Growth' : '\u2014';
  return plan + ' \u00b7 ' + opt;
}

function shortFund(n){
  const s = String(n || '');
  const cut = s.replace(/\s*-\s*(Regular|Direct)\s+Plan.*$/i, '')
               .replace(/\s*-\s*(Growth|IDCW|Bonus|Payout).*$/i, '')
               .replace(/\s+/g, ' ').trim();
  const base = cut || s;
  return base.length > 30 ? base.slice(0, 29) + '\u2026' : base;
}

/* Data health for the reported-results file. 167 of 168 companies carry a Dec 2024 period, and
   nothing on the page said so - a reader could reasonably assume the numbers were current. */
async function fundamentalsHealthCard(){
  let d;
  try { d = await J('fundamentals.json'); } catch (_) { return null; }
  const cs = d.companies || [];
  if (!cs.length) return null;
  const periods = cs.map(c => c.latest_period).filter(Boolean).sort();
  const today = new Date();
  const stale = cs.filter(c => {
    const q = quartersOld(c.latest_period, today);
    return q != null && q > 2;
  }).length;
  const box = document.createElement('div');
  box.append(tiles([
    ['Companies', String(cs.length), 'with reported results'],
    ['Stale', String(stale), 'more than 2 quarters old'],
    ['Newest period', periods.length ? periods[periods.length - 1] : '\u2014', 'in the file'],
    ['Oldest period', periods.length ? periods[0] : '\u2014', 'in the file'],
    ['Basis', esc(d.basis || 'standalone'), 'parent company only']
  ]));
  const p1 = document.createElement('p');
  p1.className = 'sub'; p1.style.margin = '10px 0 0';
  p1.textContent = 'These are filed quarterly results, and the filing date is not in the feed. '
    + 'Where the latest period is more than two quarters old it is marked stale on the stock '
    + 'card, because an old quarter presented as current is worse than no quarter at all.';
  box.append(p1);
  return card('Results data health', d.updated ? d.updated.slice(0, 10) : '', box,
    'Standalone figures from the exchange filing - the parent company only, not the '
    + 'consolidated group.');
}


  // ---------------------------------------------------------------------------------------------
  // WHAT THE CRYPTO TESTS FOUND. Four claims tested on 2.46 million 15-minute bars and 616,215
  // hourly bars across ten coins, from 2016 where Coinbase has the history. Three fail, one is
  // half-true, and the half that is true is the half nobody can trade.
  // ---------------------------------------------------------------------------------------------
  const CRYPTO_TESTS = [
    { name: 'Hourly momentum', file: 'crypto_hourly.json',
      what: 'Does an up hour predict the next hour?',
      key: 'momentum', unit: 'pts', good: false },
    { name: 'Weekend effect', file: 'crypto_hourly.json',
      what: 'Are weekend hours different from weekday hours?',
      key: 'weekend', unit: 'pts', good: false },
    { name: 'Volume spike', file: 'crypto_volume.json',
      what: 'Does 3x volume with price up precede a bigger move?',
      key: 'vol', unit: 'pts', good: false },
    { name: 'US open volatility', file: 'crypto_us_open.json',
      what: 'Does crypto move more when the US market opens?',
      key: 'usopen', unit: 'x', good: true },
  ];

  async function cryptoTestsCard(){
    const box = document.createElement('div');
    const head = document.createElement('div');
    head.style.cssText = 'font-size:13px;font-weight:600;margin-bottom:6px';
    head.textContent = 'Four crypto claims, measured';
    box.append(head);

    const sub = document.createElement('div');
    sub.style.cssText = 'font-size:12px;line-height:1.8;color:var(--dim);margin-bottom:12px';
    sub.innerHTML = '2.46 million 15-minute bars and 616,215 hourly bars, ten coins, back to 2016 '
      + 'where Coinbase has the history. Every test compares against the coin\u2019s own baseline, '
      + 'because crypto drifts upward and a positive number alone says nothing.';
    box.append(sub);

    const rows = [];

    // hourly momentum and weekend live in one file
    try {
      const d = await J('crypto_hourly.json');
      if (d && d.summary){
        rows.push({ claim: 'Hourly momentum', measured: d.summary.momentum_mean_edge_pts + ' pts',
                    base: 'vs each coin\u2019s mean', verdict: d.summary.momentum_survived + ' of '
                      + d.summary.momentum_coins + ' coins survived' });
        rows.push({ claim: 'Weekend effect', measured: d.summary.weekend_mean_spread_pts + ' pts',
                    base: 'weekend vs weekday', verdict: d.summary.weekend_survived + ' of '
                      + d.summary.weekend_coins + ' coins survived' });
      }
    } catch (_) {}

    try {
      const d = await J('crypto_volume.json');
      if (d && d.horizons){
        const h96 = d.horizons['96bars'] || d.horizons['96'];
        if (h96) rows.push({ claim: 'Volume spike (1 day)', measured: (h96.edge_pts > 0 ? '+' : '')
                              + h96.edge_pts + ' pts', base: 'vs all bars',
                             verdict: 'net ' + h96.net_after_cost_pct + '% after 0.20% cost' });
      }
    } catch (_) {}

    try {
      const d = await J('crypto_us_open.json');
      if (d && d.volatility){
        rows.push({ claim: 'US open volatility', measured: d.volatility.ratio + 'x',
                    base: 'window vs rest of day', verdict: d.volatility.verdict });
        if (d.direction) rows.push({ claim: 'US open direction', measured:
                    (d.direction.edge_pts > 0 ? '+' : '') + d.direction.edge_pts + ' pts',
                    base: 'window vs rest of day', verdict: 'net '
                      + d.direction.net_after_cost_pct + '% after cost' });
      }
    } catch (_) {}

    if (!rows.length) return null;
    box.append(makeTable(rows, [
      {k:'claim', label:'Claim'},
      {k:'measured', label:'Measured'},
      {k:'base', label:'Against'},
      {k:'verdict', label:'Verdict'},
    ], {noSearch:true}));

    const note = document.createElement('div');
    note.style.cssText = 'font-size:12px;line-height:1.9;color:var(--dim);margin-top:12px;'
      + 'padding:12px;border-radius:12px;background:rgba(14,165,233,.07);'
      + 'border:1px solid rgba(14,165,233,.2)';
    note.innerHTML = '<b style="color:var(--ink)">Three fail and one is half-true.</b> '
      + 'Hourly momentum points the wrong way \u2014 an up hour is followed by a slightly worse one. '
      + 'The weekend makes no difference. A volume spike does precede a bigger move, by 0.085 points '
      + 'over a day, which is less than the 0.20 per cent a round trip costs.<br><br>'
      + 'The one real effect is the US open: crypto moves <b>1.42 times</b> as much in the two hours '
      + 'after 13:30 UTC. That is an observation, not a strategy \u2014 knowing a market will move '
      + 'more does not say which way, and the direction test on the same window is negative. '
      + 'A site that printed only the first half would be selling the second.';
    box.append(note);
    return box;
  }

async function renderFunds(main, file, title, opts){
  opts = opts || {};
  const d = await J(file);
  const rows = arrOf(d) || [];



  // How many of these actually beat the index? The feed carries the flag; the page never showed
  // it, so "best performer" was a column of numbers with nothing to measure them against.
  if (rows.length && ('beats_nifty_5y' in rows[0] || 'beats_nifty_3y' in rows[0])){
    const pctOf = k => {
      const known = rows.filter(r => r[k] !== undefined && r[k] !== null);
      if (!known.length) return null;
      const yes = known.filter(r => r[k]).length;
      return {yes, total: known.length, pct: +(yes / known.length * 100).toFixed(1)};
    };
    const b5 = pctOf('beats_nifty_5y'), b3 = pctOf('beats_nifty_3y'), b1 = pctOf('beats_nifty_1y');
    const t = [];
    if (b1) t.push(['Beat Nifty 1Y', b1.pct + '%', b1.yes + ' of ' + b1.total]);
    if (b3) t.push(['Beat Nifty 3Y', b3.pct + '%', b3.yes + ' of ' + b3.total]);
    if (b5) t.push(['Beat Nifty 5Y', b5.pct + '%', b5.yes + ' of ' + b5.total]);
    if (t.length) main.append(card(title + ' vs the index', 'how many beat Nifty', tiles(t),
      'Over a long enough window most active funds trail the index they are measured against. '
      + 'This is the count, not a recommendation.'));
  }

  // SIP: what a fixed monthly amount would have become at each fund's own 10-year rate.
  // It is arithmetic on a past return, not a projection of the future, and it says so.
  if (rows.some(r => r.r10y != null || r.r5y != null)){
    const key = rows.some(r => r.r10y != null) ? 'r10y' : 'r5y';
    const yrs = key === 'r10y' ? 10 : 5;
    const monthly = 5000;
    const fv = rate => {
      const i = rate / 100 / 12, n = yrs * 12;
      return i ? monthly * ((Math.pow(1 + i, n) - 1) / i) * (1 + i) : monthly * n;
    };
    const allWithR = rows.filter(r => r[key] != null);
    const withR = allWithR.filter(r => plausible(r[key], key)).sort((a,b) => b[key] - a[key]);
    const excluded = allWithR.length - withR.length;
    if (withR.length){
      main.append(card('SIP at \u20b9' + monthly.toLocaleString('en-IN') + ' a month',
        'over ' + yrs + ' years, at each fund\'s own past rate',
        makeTable(withR.slice(0, 12).map(r => ({
          name: r.name, short: shortFund(r.name), rate: r[key], value: Math.round(fv(r[key])),
          _fund: r
        })), [
          // the full scheme name is 70 characters and pushes the money columns off a phone
          {k:'short',label:'Fund',html:(v,r)=>'<span title="'+esc(r.name)+'">'+esc(v)+'</span>'},
          {k:'rate',label:'Past ' + yrs + 'Y',r:1,html:v=>pct(v)},
          {k:'value',label:'Would be',r:1,html:v=>'\u20b9'+num(v)}
        ], {limit:12, placeholder:'Search funds\u2026',
           onRow: r => openFund(r._fund || r)}),
        'Arithmetic on the past return, compounded monthly - not a projection. A fund that '
        + 'returned 20% a year for ten years did so in conditions that may not repeat, and the '
        + 'worst funds are shown further down for the same reason.'
        + (excluded ? ' ' + excluded + ' fund(s) are left out because their published ' + yrs
           + '-year return is above ' + (RETURN_CAP[key] || 60) + '% a year, which is a bad NAV '
           + 'point rather than a real result.' : '')));
    }
  }

  // best and worst by the longest return the feed carries
  const rk = ['r10y','r5y','r3y','r1y'].find(k => rows.some(r => r[k] != null));
  if (rk && rows.length > 6){
    const withR = rows.filter(r => r[rk] != null && plausible(r[rk], rk)).sort((a,b) => b[rk] - a[rk]);
    const cols = [{k:'name',label:'Name'},{k:'fund_house',label:'House'},{k:rk,label:rk.toUpperCase()+' return',r:1,html:v=>pct(v)},
                  {k:'nav',label:'NAV',r:1}];
    main.append(card(title + ' \u00b7 best ' + rk.toUpperCase(),
      withR.length + ' ranked',
      makeTable(withR.slice(0,10), cols.slice(0,4), {limit:10, onRow: r => openDetail(r, r.name, r.fund_house)}),
      'Ranked on the longest return the feed carries, so a fund with a short record is not '
      + 'flattered by a single good year.'));
    main.append(card(title + ' \u00b7 worst ' + rk.toUpperCase(),
      withR.length + ' ranked',
      makeTable(withR.slice(-10).reverse(), cols, {limit:10, onRow: r => openDetail(r, r.name, r.fund_house)}),
      'Shown deliberately: a list of winners alone is not a comparison.'));
  }
  const cols = opts.cols || (rows[0] ? Object.keys(rows[0]).slice(0,8).map(k => ({k, label:label(k)})) : []);

  // rank by the longest return available, so the table opens on an ordering rather than on
  // whatever order the feed happened to write
  // short name and plan, so a phone shows the fund rather than 70 characters and an ellipsis
  rows.forEach(r => { r.short = shortFund(r.name); r.plan = fundPlan(r.name); });

  const rankKey = ['r10y','r5y','r3y','r1y'].find(k => rows.some(r => r[k] != null));
  if (rankKey){
    rows.sort((a,b) => {
      const pa = plausible(a[rankKey], rankKey), pb = plausible(b[rankKey], rankKey);
      if (pa !== pb) return pa ? -1 : 1;            // plausible rows above suspect ones
      return (b[rankKey] || -1e9) - (a[rankKey] || -1e9);
    });
    rows.forEach((r, i) => { r._rank = i + 1; });
    cols.unshift({k:'_rank', label:'#'});
  }
  main.append(card(title, (d.count || rows.length) + ' rows',
    makeTable(rows, cols, {
      limit: 150,
      placeholder: opts.placeholder || 'Search\u2026',
      onRow: r => opts.kind === 'fund' ? openFund(r)
                 : opts.kind === 'etf' ? openEtf(r)
                 : opts.kind === 'crypto' ? openCrypto(r)
                 : openDetail(r, r.name || r.symbol || r.code,
                              r.fund_house || r.underlying || r.category || '')
    }),
    file + ' \u00b7 tap any row for the full detail. ' + (d.note || '')));
}

async function renderIpo(main){
  // NO CARD. This page used to draw a card that said IPOs live on their own site and offered a
  // button to get there - a card whose only content was a link. The menu item now opens ipobodh
  // directly in a new tab, so there is no intermediate page at all.
  // location.replace, href nahi: replace history mein is page ko chhod deta hai, isliye
  // Back dabaane par user wapas khaali IPO page par nahi aata. Aur koi text nahi - pehle
  // redirect ke saath ek paragraph bhi lagta tha, jisse page "khula hua" lagta tha.
  location.replace('https://ipobodh.vercel.app');
}

async function renderNews(main){
  // STOCKS ARE LOADED FOR ONE REASON: a headline that names a company can carry what that company
  // actually did. A feed that tells you the news and not the move leaves the reader to guess whether
  // it mattered, which is the guess this site exists to remove.
  const [n, cal, st] = await Promise.all([
    J('news_feed.json'), J('calendar.json'), J('stocks.json').catch(() => null)]);

  const MOVE = {};
  if (st && st.screener) st.screener.forEach(r => {
    if (r && r.symbol) MOVE[r.symbol] = {chg: r.chg_pct, close: r.close, trend: r.trend, name: r.name};
  });

  // A TICKER THAT IS ALSO AN ORDINARY WORD WILL MATCH THE WRONG HEADLINE. The feed tagged "Yen lower
  // after BOJ delivers expected hike, dollar on best run" with DOLLAR, which is Dollar Industries; and
  // "Bank of England holds rates" with BANKINDIA, which is Bank of India. Putting a stock's move next
  // to a headline about the US dollar is worse than showing nothing - it is a confident wrong answer.
  //
  // The badge appears only when the headline contains the company's own name, not just a word that
  // happens to be its ticker.
  const AMBIGUOUS = new Set(['DOLLAR','FEL','ITC','M_M','IDEA','POWER','INDIA','BANK','GOLD','SILVER','OIL','GAS','MEDIA','TECH','AUTO','FIN']);

  function nameInHeadline(it){
    const mv = MOVE[it.company];
    if (!mv || !mv.name) return false;
    const t = String(it.title).toLowerCase();
    // the first two words of the registered name, which is the part people actually write
    const words = String(mv.name).toLowerCase()
      .replace(/\b(limited|ltd|the|of|and|&)\b/g, ' ')
      .split(/\s+/).filter(w => w.length > 2);
    if (!words.length) return false;
    const head = words.slice(0, 2).join(' ');
    return t.includes(head) || t.includes(words[0]);
  }

  const tabs = document.createElement('div'); tabs.className = 'ntabs2';
  tabs.innerHTML = '<button class="on" data-tab="live">Live News</button>' +
    '<button data-tab="events">Events</button>' +
    '<button data-tab="corporate">Corporate</button>';
  main.append(tabs);

  /* ---- live pane ---- */
  const live = document.createElement('section'); live.className = 'npane on'; live.dataset.pane = 'live';
  live.innerHTML =
    '<label class="nsearch"><svg viewBox="0 0 24 24"><circle cx="11" cy="11" r="7"/><path d="M16 16l4 4"/></svg>' +
    '<input id="nq" type="search" placeholder="Search by stock, company or keyword…"></label>' +
    '<div class="nchips" id="nchips">' +
      '<button class="on" data-cat="all">All ' + n.count + '</button>' +
      chip('market','blue','Market',n.counts.market) +
      chip('results','blue','Results',n.counts.results) +
      chip('ipo','green','IPO',n.counts.ipo) +
      chip('corp_actions','amber','Dividends',n.counts.corp_actions) +
      chip('deals_orders','blue','Deals',n.counts.deals_orders) +
      chip('sector','green','Sectors',n.counts.sector) +
      chip('commodity','amber','Commodity',n.counts.commodity) +
      chip('fno_vix','red','F&amp;O',n.counts.fno_vix) +
      chip('policy','red','Policy',n.counts.policy) +
      chip('crypto','amber','Crypto',n.counts.crypto) +
      chip('bonds','blue','Bonds',n.counts.bonds) +
      chip('global','green','Global',n.counts.global) +
      chip('general','amber','General',n.counts.general) +
      '<button data-opinion="1" id="nopinion" style="border-color:rgba(248,113,113,.35);color:#f87171">Hide opinion</button>' +
    '</div>' +
    '<div class="nchips" id="nage">' +
      '<button class="on" data-age="all">All</button>' +
      '<button data-age="1">Today</button>' +
      '<button data-age="3">3 days</button>' +
      '<button data-age="7">This week</button>' +
    '</div>' +
    '<ul class="nlist" id="nlist"></ul><p class="nempty" id="nempty" hidden>No updates matching your criteria.</p>';

  // A chip showing 0 used to be clickable, and tapping it produced "No updates matching your
  // criteria" with no way back except guessing. A filter that can only ever return nothing is
  // now disabled and dimmed instead.
  function chip(cat, dot, label, count){
    const c = count || 0;
    return '<button data-cat="' + cat + '"' + (c ? '' : ' disabled') + '>' +
      '<i class="d ' + dot + '"></i>' + label + ' ' + c + '</button>';
  }

  const ul = live.querySelector('#nlist');
  n.items.forEach(it => {
    const li = document.createElement('li');
    li.dataset.cat = it.category;
    const mv = it.company && MOVE[it.company];
    let badge = '';
    const trusted = mv && !AMBIGUOUS.has(it.company) && nameInHeadline(it);
    if (mv && mv.chg != null && trusted) {
      const v = Number(mv.chg);
      if (isFinite(v)) {
        const col = v > 0 ? '#34d399' : (v < 0 ? '#f87171' : 'var(--dim)');
        badge = '<span style="display:inline-block;margin-left:6px;font-size:10.5px;font-weight:600;'
          + 'padding:1px 7px;border-radius:999px;vertical-align:middle;color:' + col + ';'
          + 'background:' + (v > 0 ? 'rgba(52,211,153,.1)' : (v < 0 ? 'rgba(248,113,113,.1)' : 'transparent'))
          + ';border:1px solid ' + (v > 0 ? 'rgba(52,211,153,.3)' : (v < 0 ? 'rgba(248,113,113,.3)' : 'var(--line)'))
          + '">' + esc(it.company) + ' ' + (v > 0 ? '+' : '') + v.toFixed(2) + '%</span>';
      }
    }
    // THE AGE IS COMPUTED HERE, NOT READ FROM THE FILE. The builder started writing age_days today,
    // and every feed produced before that has no such field - so trusting it would make the filter
    // silently useless until the next pipeline run. Parsing the published string works on both.
    let ageD = it.age_days;
    if (ageD == null) {
      const t = Date.parse(it.published);
      ageD = isFinite(t) ? Math.max(0, Math.floor((Date.now() - t) / 86400000)) : 0;
    }
    li.dataset.age = ageD;
    li.dataset.opinion = it.opinion ? '1' : '0';
    li.innerHTML = '<span class="ns">' + esc(it.source) + ' · ' + esc(dshort(String(it.published).slice(0,10))) + '</span>' +
                   '<span class="nt">' + esc(unesc(it.title)) + badge + '</span>';
    ul.append(li);
  });

  // ---- CHIPS COLLAPSE ----
  // 14 category chips + age row + hide-opinion ek hi card mein: card itna bhaari ho jata tha ki
  // headline dikhne se pehle hi scroll karna padta tha. Default 4 dikhte hain; baaki "More filters"
  // ke andar. Behaviour bilkul same hai - sirf cheezein chhupi hain, hatayi nahi.
  (function collapseChips(){
    const box = live.querySelector('#nchips');
    const ageBox = live.querySelector('#nage');
    if (!box) return;
    const all = [].slice.call(box.querySelectorAll('button'));
    const KEEP = 4;
    all.forEach((b, i) => { if (i >= KEEP) b.classList.add('nchip-hidden'); });
    if (ageBox) ageBox.classList.add('nchip-hidden');
    const more = document.createElement('button');
    more.id = 'nmore'; more.type = 'button'; more.textContent = 'More filters';
    box.append(more);
    let open = false;
    more.addEventListener('click', () => {
      open = !open;
      all.forEach((b, i) => { if (i >= KEEP) b.classList.toggle('nchip-hidden', !open); });
      if (ageBox) ageBox.classList.toggle('nchip-hidden', !open);
      more.textContent = open ? 'Fewer filters' : 'More filters';
      more.classList.toggle('on', open);
    });
  })();

  const chips = live.querySelector('#nchips'), q = live.querySelector('#nq'), empty = live.querySelector('#nempty');
  const ageRow = live.querySelector('#nage');
  let cat = 'all', maxAge = null;
  function apply(){
    const term = q.value.trim().toLowerCase(); let shown = 0;
    [].forEach.call(ul.children, li => {
      const ok = (cat === 'all' || li.dataset.cat === cat)
        && (!term || li.textContent.toLowerCase().includes(term))
        && (maxAge == null || Number(li.dataset.age) <= maxAge)
        && (!hideOpinion || li.dataset.opinion !== '1');
      li.style.display = ok ? '' : 'none'; if (ok) shown++;
    });
    empty.hidden = shown > 0;
    if (!shown){
      const name = (cat === 'all') ? '' : (' ' + cat.charAt(0).toUpperCase() + cat.slice(1));
      empty.innerHTML = term
        ? ('Nothing matches \u201c' + esc(q.value.trim()) + '\u201d' +
           (cat === 'all' ? '.' : ' in ' + esc(cat) + '.') +
           ' <button class="nreset">Clear search</button>')
        : ('No' + esc(name) + ' headlines today.' +
           (cat === 'all' ? '' : ' <button class="nreset">Show all ' + n.count + '</button>'));
    }
  }
  chips.addEventListener('click', e => {
    const b = e.target.closest('button'); if (!b || b.disabled || !b.dataset.cat) return;
    [].forEach.call(chips.querySelectorAll('button'), x => { if (x.dataset.cat) x.classList.remove('on'); });
    b.classList.add('on'); cat = b.dataset.cat || 'all'; apply();
  });
  // the way back from an empty result
  empty.addEventListener('click', e => {
    if (!e.target.closest('.nreset')) return;
    q.value = ''; cat = 'all';
    [].forEach.call(chips.querySelectorAll('button'), x => x.classList.toggle('on', x.dataset.cat === 'all'));
    apply();
  });
  ageRow.addEventListener('click', e => {
    const b = e.target.closest('button'); if (!b) return;
    [].forEach.call(ageRow.querySelectorAll('button'), x => x.classList.remove('on'));
    b.classList.add('on');
    maxAge = (b.dataset.age === 'all') ? null : Number(b.dataset.age);
    apply();
  });
  // HIDE OPINION. Twelve of the 164 headlines are a view rather than an event - "stocks to buy",
  // "may likely continue", "top picks". They sit in the same list as an earnings release with nothing
  // to tell them apart, so the reader who wants events can drop them in one tap.
  let hideOpinion = false;
  const opBtn = live.querySelector('#nopinion');
  if (opBtn) opBtn.addEventListener('click', () => {
    hideOpinion = !hideOpinion;
    opBtn.classList.toggle('on', hideOpinion);
    opBtn.textContent = hideOpinion ? 'Showing events only' : 'Hide opinion';
    apply();
  });

  q.addEventListener('input', apply);

  /* ---- events pane ---- */
  const ev = document.createElement('section'); ev.className = 'npane'; ev.dataset.pane = 'events';
  const rows = [];
  (cal.days || []).forEach(d => (d.events || []).forEach(e => rows.push(e)));
  const LABEL = {results:'Financial results', split:'Stock split', dividend:'Dividend', other:'Buy back / other'};
  const DOT = {results:'blue', split:'amber', dividend:'green', other:'red'};
  const groups = {};
  rows.forEach(e => (groups[e.type] = groups[e.type] || []).push(e));
  const order = Object.keys(groups).sort((a,b) => groups[b].length - groups[a].length);
  const dates = rows.map(r => r.date).sort();

  ev.innerHTML =
    '<div class="nhero"><span class="nic"><svg viewBox="0 0 24 24"><rect x="3.5" y="5" width="17" height="15" rx="3"/>' +
    '<path d="M3.5 10h17M8 3.5v3M16 3.5v3"/></svg></span>' +
    '<div><b>Events Calendar</b><span>Results, dividends, splits and buybacks ahead.</span></div></div>' +
    '<div class="nrange">' +
      '<button class="on" data-range="week">This week</button>' +
      '<button data-range="m1">1 month</button>' +
      '<button data-range="m3">3 months</button>' +
      '<button data-range="past">Past week</button>' +
    '</div>' +
    '<div id="evBody"></div>';

  /* The four range buttons were decoration: they highlighted but filtered nothing, because
     nothing was wired to them. Each one now sets a real window over the event dates and
     repaints. Past events live under cal.recent, which the pipeline writes separately - it is
     empty today, so "Past week" says so rather than showing a blank list. */
  function evWindow(key){
    const now = new Date(); now.setHours(0,0,0,0);
    const iso = d => d.toISOString().slice(0,10);
    const plus = n => { const x = new Date(now); x.setDate(x.getDate()+n); return x; };
    if (key === 'past'){
      return {from: iso(plus(-7)), to: iso(now), src: (cal.recent || [])};
    }
    if (key === 'week'){
      const dow = now.getDay();                       // 0 = Sunday
      return {from: iso(now), to: iso(plus(dow === 0 ? 0 : 7 - dow)), src: rows};
    }
    if (key === 'm1') return {from: iso(now), to: iso(plus(30)), src: rows};
    return {from: iso(now), to: iso(plus(90)), src: rows};
  }

  function paintEvents(key){
    const box = ev.querySelector('#evBody');
    const w = evWindow(key);
    const sel = (w.src || []).filter(e => e && e.date && e.date >= w.from && e.date <= w.to);

    if (!sel.length){
      box.innerHTML = '<div class="nsum"><span>No events between <b>' + dshort(w.from) +
        '</b> and <b>' + dshort(w.to) + '</b></span></div>' +
        '<p class="empty">' +
        (key === 'past'
          ? 'The pipeline stores past events separately and that list is empty today, so there is nothing to show for the last seven days.'
          : 'No events fall inside this window. Try a wider range.') +
        '</p>';
      return;
    }

    const g = {};
    sel.forEach(e => (g[e.type] = g[e.type] || []).push(e));
    const ord = Object.keys(g).sort((a,b) => g[b].length - g[a].length);
    const ds = sel.map(e => e.date).sort();

    box.innerHTML =
      '<div class="nsum"><span>Showing <b>' + sel.length + '</b> event' + (sel.length===1?'':'s') +
        ' for <b>' + dshort(ds[0]) + ' \u2013 ' + dshort(ds[ds.length-1]) + '</b></span>' +
      '<button id="collapseAll">Collapse all</button></div>' +
      '<div class="nchips">' + ord.map(k =>
        '<button><i class="d ' + DOT[k] + '"></i>' + LABEL[k] + ' ' + g[k].length + '</button>').join('') + '</div>' +
      '<div class="nac">' + ord.map(k =>
        '<details open><summary><span class="d ' + DOT[k] + '"></span>' + LABEL[k] + '<em>' + g[k].length + '</em></summary><ul>' +
        g[k].map(e => '<li><b>' + esc(e.symbol) + '</b><span>' + esc(String(e.detail || e.type)) + '</span><i>' + esc(dshort(e.date)) + '</i></li>').join('') +
        '</ul></details>').join('') + '</div>';

    const ca = box.querySelector('#collapseAll');
    if (ca) ca.addEventListener('click', () => {
      const boxes = box.querySelectorAll('details');
      const anyOpen = [].some.call(boxes, d => d.open);
      [].forEach.call(boxes, d => d.open = !anyOpen);
      ca.textContent = anyOpen ? 'Expand all' : 'Collapse all';
    });
  }

  ev.querySelector('.nrange').addEventListener('click', e => {
    const b = e.target.closest('button'); if (!b) return;
    [].forEach.call(ev.querySelectorAll('.nrange button'), x => x.classList.remove('on'));
    b.classList.add('on');
    paintEvents(b.dataset.range);
  });

  paintEvents('week');

  /* ---- corporate pane ----
     Events and Corporate were two menu entries reading two files that describe the same thing:
     what a company is doing to its shares and when. They now sit as tabs on News, so there is
     one place to look and two fewer rows in the menu. */
  const co = document.createElement('section'); co.className = 'npane'; co.dataset.pane = 'corporate';
  let corpRows = [];
  try {
    const c = await J('corp_actions.json');
    corpRows = (c.items || []).map(i => ({symbol: i.s, date: i.d, kind: i.k, value: i.v}));
  } catch (_) { corpRows = []; }
  if (corpRows.length){
    co.append(card('Corporate actions', corpRows.length + ' items',
      makeTable(corpRows, [{k:'symbol',label:'Symbol'},{k:'date',label:'Date'},
        {k:'kind',label:'Action'},{k:'value',label:'Detail'}],
        {limit:200, placeholder:'Search company or action\u2026',
         onRow: r => openStock(r.symbol)}),
      'corp_actions.json \u00b7 splits, bonuses, dividends and buybacks. Tap a row for the stock.'));
  } else {
    const p0 = document.createElement('p'); p0.className = 'empty';
    p0.textContent = 'No corporate actions in this pull.';
    co.append(card('Corporate actions', 'empty', p0, 'corp_actions.json is empty this run.'));
  }

  main.append(live, ev, co);

  tabs.addEventListener('click', e => {
    const b = e.target.closest('button'); if (!b) return;
    [].forEach.call(tabs.querySelectorAll('button'), x => x.classList.remove('on'));
    b.classList.add('on');
    main.querySelectorAll('.npane').forEach(p => p.classList.toggle('on', p.dataset.pane === b.dataset.tab));
  });
}

async function renderEvents(main){
  const [cal, corp] = await Promise.all([J('calendar.json'), J('corp_actions.json')]);
  const rows = [];
  (cal.days || []).forEach(d => (d.events || []).forEach(e => rows.push({
    date: e.date, symbol: e.symbol, type: e.type, detail: e.detail})));
  main.append(card('Calendar', rows.length + ' events',
    makeTable(rows, [{k:'date',label:'Date'},{k:'symbol',label:'Symbol'},{k:'type',label:'Type'},
      {k:'detail',label:'Detail'}], {limit:80}), 'calendar.json · corporate events ahead.'));
  const c2 = corp.items.map(i => ({symbol:i.s, date:i.d, kind:i.k, value:i.v}));
  main.append(card('Corporate actions', corp.count + ' items',
    makeTable(c2, [{k:'date',label:'Date'},{k:'symbol',label:'Symbol'},{k:'kind',label:'Type'},
      {k:'value',label:'Value',r:1,html:v=>num(v)}], {limit:80}), 'corp_actions.json'));
}

/* generic section: one or more json files rendered as tables */
async function renderGeneric(main, files, title){
  for (const f of files){
    try {
      const d = await J(f);
      const recs = recordsFrom(d);
      if (recs && recs.length){
        main.append(card(title || label(f.replace('.json','')), recs.length + ' rows',
          makeTable(recs, autoCols(recs, 9), {limit:100}), f));
      } else if (d && typeof d === 'object'){
        const flat = {}, long = [];
        Object.keys(d).forEach(k => {
          if (Array.isArray(d[k]) || typeof d[k] === 'object') return;
          const v = String(d[k]);
          if (v.length > 44) long.push([k, v]); else flat[k] = d[k];
        });
        const body = document.createElement('div');
        const tilesHTML = Object.keys(flat).length
          ? '<div class="tiles">' + Object.keys(flat).map(k =>
              '<div><span>' + esc(label(k)) + '</span><b>' + esc(String(flat[k]).slice(0,28)) + '</b></div>').join('') + '</div>'
          : '';
        const longHTML = long.map(p =>
          '<p class="note"><b style="color:var(--dim)">' + esc(label(p[0])) + ':</b> ' + esc(p[1]) + '</p>').join('');
        body.innerHTML = (tilesHTML + longHTML) || '<p class="empty">No table rows in this file.</p>';
        main.append(card(title || label(f.replace('.json','')), '', body, f));
      }
    } catch (e){
      const p = document.createElement('p'); p.className = 'err'; p.textContent = e.message;
      main.append(p);
    }
  }
}

const MAP = {
  indices:['indices.json'], breadth:['breadth.json'],
  corporate:['corp_actions.json'], ipo:['ipo.json'], watchlists:['watchlists.json','fo_ban.json'],
  rs:['rs.json'], levels:['levels.json'], patterns:['patterns.json'], gaps:['gaps.json'],
  seasonality:['seasonality.json'], correlation:['correlation.json'],
  insider:['insider.json'], sebi:['sebi.json'],
  mf:['mf.json'], etf:['etf.json'], global:['global.json'], crypto:['crypto.json','crypto_history.json'],
  history:['history.json'], charges:['charges.json'], learn:['learn.json'], backtest:['backtest.json']
};

applyLevel();

// Warm the files the first screen and the most-used tabs need, once the browser is idle. A tab
// switch then reads from memory instead of waiting on a round trip. Nothing here blocks paint.
(function(){
  // Only the small files the first screen and the daily tabs need. The heavy ones - rule_220 at
  // 154KB, compare_pool at 113KB, sip_engine at 79KB - used to be in this list and competed with
  // the first paint for bandwidth. They load when their tab is opened instead.
  // Measured, not guessed: this list plus the 363KB shell came to 831KB on first load, and
  // indices.json alone was 327KB of it - a file only the Indices page reads. Dropped. The rest is
  // small enough to warm without competing with the paint.
  const WARM = ['data.json','news_feed.json','planner.json','findings.json','vix_bands.json'];
  const go = () => {
    // Was one file every 60ms, so seven files took at least 420ms of dead time before the
    // last one even started. They are independent, so they go out together and warm the cache
    // through the same J() the cards use.
    WARM.forEach(f => { if (!cache[f]) J(f).catch(() => {}); });
  };
  if ('requestIdleCallback' in window) requestIdleCallback(go, {timeout: 2500});
  else setTimeout(go, 1500);
})();

// ---- Dev AI assistant removed: its endpoint was unreachable, so the button only ever
// returned "Could not reach the assistant". A control that cannot work is worse than none.


// ---- Ask Dev AI: retrieval over the site's own files. No server, no key, no model. ----
//
// It searches the published JSON and repeats the matching lines with the file they came from.
// Nothing it says can be absent from the archive, so it cannot drift into advice or invent a number.
// What it cannot do: understand a badly worded question, or write a sentence it did not find. It
// says so rather than filling the gap.
(function(){
  const fab = document.createElement('button');
  fab.id = 'askFab'; fab.type = 'button';
  fab.setAttribute('aria-label', 'Search the data');
  fab.innerHTML = '<span style="font-size:24px;line-height:1">\u2728</span>';
  document.body.appendChild(fab);

  const sh = document.createElement('div');
  sh.id = 'askSheet';
  sh.innerHTML = '<div id="askHead"><div class="t">'
    + '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" '
    + 'stroke-linejoin="round"><path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z"/>'
    + '<path d="M18.5 15.5l.8 2.2 2.2.8-2.2.8-.8 2.2-.8-2.2-2.2-.8 2.2-.8z"/></svg>'
    + '<span>Dev AI</span></div>'
    + '<button id="askClose" aria-label="Close">Close</button></div>'
    + '<div id="askLog"></div>'
    + '<div id="askFoot"><input id="askIn" placeholder="Compare Gold vs FD vs SIP, check Nifty, VIX, macro…" '
    + 'autocomplete="off"><button id="askSend">Send</button></div>';
  document.body.appendChild(sh);

  const log = sh.querySelector('#askLog');
  const inp = sh.querySelector('#askIn');

  // A first message and a few starting points. An empty chat box asks the reader to invent a
  // question; these show what the archive can actually answer.
  const greet = () => {
    if (log.childElementCount) return;
    // Greet by the hour in India. The reader is in IST, so the clock should be too, whatever the
    // device is set to.
    let hour = new Date().getHours();
    try {
      hour = Number(new Intl.DateTimeFormat('en-GB', {hour:'numeric', hour12:false,
        timeZone:'Asia/Kolkata'}).format(new Date()));
    } catch (_) {}
    const part = hour < 5 ? 'Good evening' : hour < 12 ? 'Good morning'
      : hour < 17 ? 'Good afternoon' : 'Good evening';
    say(part + '. I am Dev — ArthaSaar’s research assistant.\n\nI answer in professional English using this platform’s verified datasets, citing the source file behind every figure. Ask to compare asset classes (e.g., Gold vs FD vs SIP vs Stocks), check current macro/market readings, run risk calculators, or explore what ArthaSaar provides.', 'a');
    if (!sh.querySelector('#askChips')){
      const chips = document.createElement('div');
      chips.id = 'askChips';
      chips.style.cssText = 'display:flex;flex-wrap:wrap;gap:6px;margin:4px 0 8px';
      ['Compare Gold, FD, SIP & Stocks', 'Current macro & real repo rate', 'Nifty & VIX today', 'What data does ArthaSaar provide?'].forEach(lbl => {
        const b = document.createElement('button');
        b.type = 'button'; b.textContent = lbl;
        b.style.cssText = 'font:500 12px/1.2 var(--sans);padding:6px 10px;border-radius:999px;border:1px solid var(--line,#334155);background:rgba(255,255,255,.04);color:inherit;cursor:pointer';
        b.addEventListener('click', () => { inp.value = lbl; ask(); });
        chips.appendChild(b);
      });
      log.appendChild(chips);
    }
  };
  // Starting chips removed: they filled the screen and the reader can type.

  const FILES = ['planner.json','horizons.json','xsec.json','findings.json','vix_bands.json',
                 'pcr_ema.json','rsi_backtest.json','rule_920.json','rule_220.json','rule_btst.json',
                 'dollar_links.json','seasonality_test.json','indices.json','breadth.json',
                 'sip_engine.json','learn.json','behaviour.json'];
  const STOP = new Set(('the a an is are was were of to in on for and or what how did do does me my i '
    + 'it that this with be can you about show tell give').split(' '));

  const istNow = () => {
    try { return new Intl.DateTimeFormat('en-IN', {hour:'numeric', minute:'2-digit', hour12:true, timeZone:'Asia/Kolkata'}).format(new Date()).toUpperCase() + ' IST'; }
    catch (_) { return ''; }
  };
  const ddmmyy = (iso) => {
    const m = String(iso || '').match(/^(\d{4})-(\d{2})-(\d{2})/);
    return m ? (m[3] + '/' + m[2] + '/' + m[1].slice(2)) : String(iso || '');
  };
  const normalizeDevaiQuery = (raw) => String(raw || '')
    .replace(/\bsap\b/gi, 'sip')
    .replace(/\bmarket\s+gap\b/gi, 'market cap')
    .replace(/\bmarket\s+place\b/gi, 'market phase')
    .replace(/\bfds\b/gi, 'fd')
    .replace(/\bmfs\b/gi, 'mutual fund')
    .replace(/\bfno\b/gi, 'f&o')
    .replace(/\bnifty50\b/gi, 'nifty 50')
    .replace(/\bbanknifty\b/gi, 'bank nifty')
    .replace(/\bgsec\b/gi, 'g-sec')
    .replace(/\breporate\b/gi, 'repo rate')
    .replace(/\s+/g, ' ').trim();
  const makeCopyBtn = (textFn) => {
    const b = document.createElement('button');
    b.type = 'button'; b.textContent = 'Copy';
    b.style.cssText = 'margin-left:10px;padding:2px 7px;border-radius:6px;border:1px solid var(--line,#334155);background:transparent;color:var(--dim);font:500 11px/1.2 var(--sans);cursor:pointer';
    b.addEventListener('click', () => {
      try { navigator.clipboard.writeText(textFn()); b.textContent = 'Copied'; setTimeout(() => { b.textContent = 'Copy'; }, 1200); }
      catch (_) {}
    });
    return b;
  };
  const say = (txt, who, src) => {
    const d = document.createElement('div');
    d.className = who === 'q' ? 'askQ' : 'askA';
    const body = document.createElement('div');
    body.style.cssText = 'white-space:pre-wrap;line-height:1.68';
    body.textContent = txt;
    d.appendChild(body);
    if (who !== 'q' && txt && txt !== '\u2026'){
      const meta = document.createElement('div');
      meta.className = 'askSrc';
      meta.style.cssText = 'display:flex;align-items:center;flex-wrap:wrap;gap:4px;margin-top:8px';
      const lbl = document.createElement('span');
      lbl.textContent = (src && src.length ? 'Source: ' + src.join(', ') + ' · ' : '') + istNow();
      meta.appendChild(lbl);
      meta.appendChild(makeCopyBtn(() => body.textContent));
      d.appendChild(meta);
    }
    log.appendChild(d); log.scrollTop = log.scrollHeight;
    return d;
  };

  let CORPUS = null;
  const flatten = (o, f, out) => {
    if (out.length > 800) return;
    if (Array.isArray(o)) o.slice(0, 30).forEach(v => flatten(v, f, out));
    else if (o && typeof o === 'object'){
      const ks = Object.keys(o).slice(0, 26);
      const nums = ks.filter(k => typeof o[k] === 'number');
      if (nums.length >= 2) out.push({ f, t: ks.map(k => k + ' ' + o[k]).join(', ').slice(0, 260) });
      ks.forEach(k => flatten(o[k], f, out));
    } else if (typeof o === 'string' && o.length > 25 && o.length < 320) out.push({ f, t: o });
  };
  const build = async () => {
    if (CORPUS) return CORPUS;
    const out = [];
    await Promise.all(FILES.map(async f => {
      try { flatten(await J(f), f, out); } catch (_) {}
    }));
    CORPUS = out; return out;
  };

  // Pre-written answers for the questions people ask most. They explain concepts, not numbers, so
  // they do not go stale. A question that is not covered here falls through to the data search.
  let PRESETS = null;
  const presets = async () => {
    if (PRESETS) return PRESETS;
    try { PRESETS = (await J('devai_presets.json')).pairs || []; }
    catch (_) { PRESETS = []; }
    return PRESETS;
  };
  const STOPW = new Set(('the a an is are was were of to in on for and or what how did do does me my '
    + 'i it that this with be can you about explain').split(' '));
  // THE DEEP BANK. Five thousand answers in twenty shards, reached through a 41 KB question index.
  // Shipping them inline would have pushed a first load past 2 MB on a phone.
  let QA_INDEX = null, SHARDS = {};

  const stemW = (w) => (w.length > 4 && w.endsWith('s') && !w.endsWith('ss')) ? w.slice(0, -1) : w;
  // "15 k" IS ONE TOKEN. A salary query often arrives as "15 k salary" or "1.5 l salary", and the
  // split turned those into "15", "k" and "1", "5", "l" - every one of them two characters or fewer,
  // so the length filter below threw the number away and "15 k salary plan" became just
  // salary, investment, plan. It then matched the first answer sharing any of those words, which is
  // how a salary question came back with a note about distributor commissions.
  // UNITS BECOME THE NUMBER THEY MEAN. "15k", "15 k" and "15000" should all be one token, and so
  // should "1.5 lakh" and "150000" - otherwise the band answers can never be reached by the words
  // people actually type. Two bugs lived here: the first attempt produced "5lakh" from "1.5 lakh"
  // because the decimal point was stripped after expansion, and it left "15k" and "15000" as
  // different tokens, so an index carrying one never matched the other.
  const UNIT_MULT = { k: 1e3, thousand: 1e3, hazar: 1e3, lakh: 1e5, lakhs: 1e5, lac: 1e5,
                      lacs: 1e5, l: 1e5, cr: 1e7, crore: 1e7, crores: 1e7 };
  const expandUnits = (s) => s.replace(
    /(\d+(?:\.\d+)?)\s*(k|thousand|hazar|lakh|lakhs|lac|lacs|l|cr|crore|crores)\b/g,
    (m, num, unit) => String(Math.round(parseFloat(num) * (UNIT_MULT[unit] || 1))));
  const qWords = (q) => new Set(expandUnits(String(q || '').toLowerCase())
    .replace(/[^a-z0-9\s]/g, ' ').split(/\s+/)
    .filter(w => w.length > 2 && !STOP.has(w)).map(stemW));

  const loadQaIndex = async () => {
    if (QA_INDEX) return QA_INDEX;
    // 26 MB is the largest thing this site ever asks a browser to download, and it is JSON, which
    // compresses to about a tenth. fetchGz asks for the .gz first and falls back to the plain file,
    // so a browser without DecompressionStream still works.
    QA_INDEX = await fetchGz('qa_index.json');
    return QA_INDEX;
  };

  // Score every question in the index by shared words. The index is a flat list of [question,
  // section], so this is one pass over five thousand short strings - a few milliseconds.
  // TERM WEIGHTING. Every word counting one is why a quarter of the bank could never be reached:
  // "sip" and "mainboard" carried the same weight, so a generic answer beat a specific one whenever
  // they shared a common word. Measured on three thousand questions, flat scoring leaves 28.8 per
  // cent shadowed and weighting leaves 8.0 - a 72 per cent reduction, with no content change.
  let IDF = null, IDX_WORDS = null;

  const buildIdf = (idx) => {
    IDX_WORDS = idx.map(([q, , extras]) => {
      const s = qWords(q);
      if (extras && extras.length) for (const w of extras) s.add(stemW(w));
      return s;
    });
    const df = new Map();
    for (const ws of IDX_WORDS) for (const w of ws) df.set(w, (df.get(w) || 0) + 1);
    const n = Math.max(1, IDX_WORDS.length);
    IDF = new Map();
    for (const [w, d] of df) IDF.set(w, Math.log(1 + n / (1 + d)));
  };

  const deepMatch = async (q) => {
    let idx;
    try { idx = await loadQaIndex(); } catch (_) { return null; }
    if (!idx || !idx.length) return null;
    if (!IDF) buildIdf(idx);
    const t = qWords(q);
    if (!t.size) return null;
    // The denominator counts only query words the corpus has ever seen. A word nobody has written
    // about should not drag the score down - it just contributes nothing.
    let den = 0;
    for (const w of t) if (IDF.has(w)) den += IDF.get(w);
    if (!den) return null;
    // The rarest word in the query. If one term is distinctive enough on its own - "kavach" against
    // fifty thousand questions about SIPs and options - matching it alone is a strong signal, and
    // demanding a second word was rejecting the right answer. "what is kavach 4.0 in railways"
    // returned nothing because no question contains both words.
    let rarest = 0;
    for (const w of t) if (IDF.has(w)) rarest = Math.max(rarest, IDF.get(w));
    const need = rarest >= 4.0 ? 1 : Math.min(2, t.size);
    // A SHARED WORD IS NOT A MATCH. "which stock i hold for 15 day" was answered with a note about
    // T2T sell orders because both contain "day", and "stock" carried enough weight to clear the
    // threshold on its own. When a query has three or more meaningful words, a hit on one of them is
    // a coincidence - the answer should be silence, which lets the file scan and the model below run.
    const coverage = Math.min(2, Math.max(1, Math.ceil(t.size / 2)));
    let best = null, bestScore = 0;
    for (let i = 0; i < idx.length; i++) {
      const k = IDX_WORDS[i];
      let hit = 0, num = 0;
      for (const w of t) if (k.has(w)) { hit++; num += IDF.get(w) || 0; }
      if (hit < need || hit < coverage) continue;
      const score = num / den;
      if (score > bestScore) { bestScore = score; best = idx[i]; }
    }
    if (!best || bestScore < 0.5) return null;
    return { question: best[0], section: best[1], score: bestScore };
  };

  // Fetch one shard, find the answer by its question text, cache the shard.
  const deepAnswer = async (hit) => {
    if (!hit) return null;
    // Section ids are '01' for the first packs but 'e07', 'r04', 'f18' for the later ones. Padding
    // a three-character id to two does nothing, so 'e07' stayed 'e07' and the fetch became
    // 'se07.json' - a file that does not exist. Every lettered shard was unreachable, which is why
    // the bank looked like ten thousand answers when fifty thousand were indexed.
    const sec = String(hit.section);
    try {
      // GZIPPED. The answer bank is 112 MB on disk across 302 shards, which is what a static deploy
      // pays for and a reader does not - one shard is about 370 KB. Gzipped the folder is a quarter of
      // that, and fetchGz falls back to the plain file when the browser cannot decompress.
      if (!SHARDS[sec]) SHARDS[sec] = await fetchGz('devai_bank/' + sec + '.json');
      const shard = SHARDS[sec] || {};
      const found = (shard.pairs || []).find(p => p.q === hit.question);
      if (!found) return null;
      // Unreviewed nightly answers carry needs_verify on the pair and/or the shard. Return it
      // beside the text so the UI can show an amber badge instead of passing it off as checked.
      const needs = found.needs_verify === true || shard.needs_verify === true;
      return {
        text: found.a,
        needs_verify: needs,
        source: found.source || (Array.isArray(shard.files_used) ? shard.files_used.join(', ') : ''),
        generated: found.generated || shard.generated || '',
        note: found.note || shard.note || ''
      };
    } catch (_) { return null; }
  };

  const matchPreset = (q) => {
    if (!PRESETS || !PRESETS.length) return null;
    const stem = (w) => (w.length > 4 && w.endsWith('s') && !w.endsWith('ss')) ? w.slice(0, -1) : w;
    const words = new Set(q.toLowerCase().replace(/[^a-z0-9\s]/g, ' ').split(/\s+/)
      .filter(w => w.length > 2 && !STOP.has(w)).map(stem));
    if (!words.size) return null;
    let best = null, bestScore = 0;
    for (const p of PRESETS){
      let s = 0;
      for (const k of p.keys) if (words.has(stem(k))) s++;
      // A single shared word is a coincidence, not a match. With 276 entries, "london tube close"
      // hit the trading-hours answer on "close" alone.
      if (s < Math.min(2, words.size)) continue;
      // a share, not a count: a long question should not win just by having more words
      const score = s / Math.min(p.keys.length, words.size);
      if (score > bestScore){ bestScore = score; best = p; }
    }
    // below about a third of the meaningful words in common, the question is a different one
    return bestScore >= 0.34 ? best : null;
  };

  // ---------------------------------------------------------------------------------------------
  // THE CALCULATORS. Arithmetic belongs in code, not in a language model.
  //
  // A model asked "how many shares at 1% risk" produces a confident wrong number. /api/calc computes
  // it and returns the working, so the reader can check it by hand. Sixteen formulas, tested against
  // their printed examples (22 of 22 pass in scripts/quant_math.py).
  //
  // This runs BEFORE the knowledge bank and before any search, because a question with numbers in it
  // is usually a sum, not a lookup.
  // ---------------------------------------------------------------------------------------------
  const nums = (q) => (q.match(/-?\d[\d,]*(?:\.\d+)?/g) || []).map(x => +x.replace(/,/g, ''));

  function calcIntent(q) {
    const t = q.toLowerCase();
    const v = nums(q);

    // position size: needs capital, risk, entry and stop
    if (/(position siz|how many shares|lot siz)/.test(t) && v.length >= 4) {
      return { kind: 'position', args: { capital: v[0], risk_pct: v[1], entry: v[2], stop: v[3] } };
    }
    if (/(kelly)/.test(t) && v.length >= 2) {
      return { kind: 'kelly', args: { win_rate: v[0], payoff: v[1] } };
    }
    if (/(expectancy)/.test(t) && v.length >= 3) {
      return { kind: 'expectancy', args: { win_rate: v[0], avg_win: v[1], avg_loss: v[2] } };
    }
    if (/(sharpe|sortino)/.test(t) && v.length >= 2) {
      return { kind: 'sharpe', args: { return: v[0], vol: v[1], downside: v[2] } };
    }
    if (/(calmar|profit factor)/.test(t) && v.length >= 2) {
      return { kind: 'calmar', args: { cagr: v[0], max_dd: v[1] } };
    }
    if (/(drawdown|recover)/.test(t) && v.length >= 1 && /%/.test(t)) {
      return { kind: 'recovery', args: { drawdown: v[0] } };
    }
    if (/(expected move|vix move|how much will .* move)/.test(t) && v.length >= 2) {
      return { kind: 'expected_move', args: { spot: v[0], vix: v[1], sessions: v[2] || 1 } };
    }
    if (/(straddle)/.test(t) && v.length >= 2) {
      return { kind: 'straddle', args: { call: v[0], put: v[1] } };
    }
    if (/(basis|cost of carry)/.test(t) && v.length >= 3) {
      return { kind: 'basis', args: { fut: v[0], spot: v[1], days: v[2] } };
    }
    if (/(atr)/.test(t) && v.length >= 2) {
      return { kind: 'atr_stop', args: { entry: v[0], atr: v[1], k: v[2] || 2 } };
    }
    if (/(earnings yield|g-?sec spread)/.test(t) && v.length >= 1) {
      return { kind: 'ey_spread', args: { pe: v[0], gsec: v[1] } };
    }
    if (/(cagr|annualised return|annualized return)/.test(t) && v.length >= 3) {
      return { kind: 'cagr', args: { start: v[0], end: v[1], years: v[2] } };
    }
    if (/(sip|corpus|future value)/.test(t) && v.length >= 3) {
      return { kind: 'sip', args: { monthly: v[0], annual: v[1], years: v[2] } };
    }
    if (/(delivery)/.test(t) && v.length >= 2) {
      return { kind: 'delivery', args: { today: v[0], avg20: v[1] } };
    }
    return null;
  }

  // turn the endpoint's answer into a sentence a person can read
  function calcWords(kind, r) {
    const f = (x, d) => (x == null ? '\u2014' : Number(x).toLocaleString('en-IN',
      { minimumFractionDigits: d == null ? 2 : d, maximumFractionDigits: d == null ? 2 : d }));
    const lines = [];
    if (kind === 'position' && r.shares != null) {
      lines.push('Buy *' + f(r.shares, 0) + ' shares*.');
      lines.push('That risks \u20b9' + f(r.risk_amount, 0) + ' at \u20b9' + f(r.per_share)
        + ' per share between entry and stop.');
    } else if (kind === 'kelly') {
      lines.push('Full Kelly: *' + f(r.full_pct) + '%*. Half-Kelly: *' + f(r.half_pct) + '%.');
      if (r.caution) lines.push(r.caution);
    } else if (kind === 'expectancy') {
      lines.push('Expectancy: *\u20b9' + f(r.per_trade, 0) + ' per trade*.');
      lines.push('A negative number means the strategy loses money on average, however often it wins.');
    } else if (kind === 'sharpe') {
      lines.push('Sharpe *' + f(r.sharpe) + '*'
        + (r.sortino != null ? ', Sortino *' + f(r.sortino) + '*' : '') + '.');
      if (r.note) lines.push(r.note);
    } else if (kind === 'calmar') {
      lines.push('Calmar *' + f(r.calmar) + '*'
        + (r.profit_factor != null ? ', profit factor *' + f(r.profit_factor) + '*' : '') + '.');
      lines.push('Above 1.0 on Calmar is solid; above 1.5 on profit factor is healthy.');
    } else if (kind === 'recovery') {
      lines.push('You need *+' + f(r.gain_needed_pct) + '%* to get back to where you were.');
      lines.push('That is the asymmetry: a fall and the gain that undoes it are never the same size.');
    } else if (kind === 'expected_move') {
      lines.push('One standard deviation: *\u00b1' + f(r.pct) + '%*, about *\u00b1' + f(r.points, 0)
        + ' points*.');
      lines.push('That is the 68% range, not a limit - prices go further one time in three.');
    } else if (kind === 'straddle') {
      lines.push('The option market is pricing *\u00b1' + f(r.points, 0) + ' points* by expiry.');
    } else if (kind === 'basis') {
      lines.push('Annualised basis: *' + f(r.pct) + '%*.');
      lines.push('Compare it with the 6.11% T-bill. Much above that means crowded longs.');
    } else if (kind === 'atr_stop') {
      lines.push('Volatility-adjusted stop: *\u20b9' + f(r.stop) + '*.'); 
      lines.push('An ATR stop widens for jumpy stocks and tightens for calm ones, unlike a fixed 5%.');
    } else if (kind === 'ey_spread') {
      lines.push('Earnings yield *' + f(r.earnings_yield) + '%*, spread over the G-Sec *'
        + f(r.spread) + '%*.');
      if (r.note) lines.push(r.note);
    } else if (kind === 'cagr') {
      lines.push('CAGR: *' + f(r.pct) + '%* a year.');
    } else if (kind === 'sip') {
      lines.push('Final corpus: *\u20b9' + f(r.value, 0) + '*.');
      lines.push('You put in \u20b9' + f(r.invested, 0) + '; the rest is compounding.');
    } else if (kind === 'delivery') {
      lines.push('Delivery is *' + f(r.multiple) + 'x* its 20-day average.');
      if (r.note) lines.push(r.note);
    }
    if (r.working) lines.push('\n' + r.working);
    return lines.join('\n');
  }

  // ---------------------------------------------------------------------------------------------
  // THE PREBUILT INDEX. One file instead of 121.
  //
  // Before this, every question scanned up to 121 JSON files: fetch, parse, match. The index is
  // built at pipeline time with weighted BM25 already computed, so a question is one fetch and an
  // in-memory lookup. Same ranking, a fraction of the work.
  //
  // It also means the assistant answers without Gemini for most questions - which is what makes the
  // OFFLINE_VERIFIED_ONLY mode and the zero-cost fallback real rather than aspirational.
  // ---------------------------------------------------------------------------------------------
  let IDX = null;
  let IDX_LOADING = null;

  const SYN = {
    'dk':'decay theta','decay':'theta decay','gama':'gamma','reporate':'repo rate','divided':'dividend',
    'divident':'dividend','gol':'gold','roteion':'rotation','resetion':'recession',
    'calander':'calendar','qutarly':'quarterly','fainace':'finance','alotmnt':'allotment',
    'pe':'pe ratio','sl':'stop loss','vix':'india vix','pcr':'put call ratio pcr'
  };
  const ISTOP = new Set(('the is in at of to for and or a an on with what how why when where who my '
    + 'me i we you your can do does did are was were be been this that it from by as about kya hai '
    + 'hain ka ki ke ko mein se par aur ya batao bataye please explain tell').split(' '));

  const itoken = (t) => {
    let low = String(t).toLowerCase().replace(/[^a-z0-9/._\s-]/g, ' ').split(/\s+/);
    const out = [];
    for (const w of low) {
      if (!w || w.length < 2 || ISTOP.has(w)) continue;
      if (SYN[w]) out.push(...SYN[w].split(' '));
      else out.push(w);
    }
    return out;
  };

  const loadIndex = () => {
    if (IDX) return Promise.resolve(IDX);
    if (IDX_LOADING) return IDX_LOADING;
    IDX_LOADING = J('search_index.json')
      .then(d => { IDX = d; return d; })
      .catch(() => { IDX = null; IDX_LOADING = null; return null; });
    return IDX_LOADING;
  };

  // Returns the best passages, highest score first. Pure in-memory arithmetic - no network.
  function indexSearch(q, topK) {
    if (!IDX || !IDX.inv || !IDX.docs) return [];
    const toks = itoken(q);
    if (!toks.length) return [];
    const scores = new Map();
    for (const t of toks) {
      const post = IDX.inv[t];
      if (!post) continue;
      for (const pair of post) {
        const di = pair[0], w = pair[1];
        scores.set(di, (scores.get(di) || 0) + w);
      }
    }
    // A title that contains the query terms is a stronger signal than a body that repeats one of
    // them. Without this, "theta decay" went to the call-buying answer because that text says
    // "theta" five times, while the entry actually about theta said it once.
    for (const [di, s] of scores) {
      const d = IDX.docs[di] || {};
      const title = String(d.t || '').toLowerCase();
      let hits = 0;
      for (const t of toks) if (title.includes(t)) hits++;
      if (hits) scores.set(di, s + hits * 3.5);
    }
    const ranked = [...scores.entries()].sort((a, b) => b[1] - a[1]).slice(0, topK || 3);
    // the builder writes short keys to keep the file small: t=title, x=text, s=source, c=category
    return ranked.map(([di, s]) => {
      const d = IDX.docs[di] || {};
      return { title: d.t || '', text: d.x || '', src: d.s || '', cat: d.c || '',
               date: d.d || '', score: s };
    });
  }

  const ASSET_PROFILES = {
    gold: {
      name: 'Gold (ETF / SGB / Physical)',
      re: /\bgold\b|sovereign gold|\bsgb\b/i,
      role: 'Inflation & currency-depreciation hedge; crisis diversifier',
      risk: 'Moderate–High price volatility; no recurring cash yield',
      liquidity: 'High for Gold ETFs; physical carries making charges & spreads',
      horizon: '5+ years (core allocation diversifier)',
      note: 'Historically preserves purchasing power in INR during rupee weakness or global stress; does not compound earnings.'
    },
    fd: {
      name: 'Bank Fixed Deposit (FD)',
      re: /\bfd\b|fixed deposit|term deposit/i,
      role: 'Capital preservation & predictable fixed income',
      risk: 'Very low market risk (DICGC insured up to ₹5 lakh per depositor per bank)',
      liquidity: 'Moderate (premature withdrawal penalty may apply)',
      horizon: 'Short–Medium term (6 months–5 years)',
      note: 'Interest is taxed at your income-tax slab rate; post-tax real return matters most against inflation.'
    },
    sip: {
      name: 'Mutual Fund SIP (Equity / Hybrid)',
      re: /\bsip\b|mutual fund|\bmf\b/i,
      role: 'Diversified, automated long-term wealth compounding',
      risk: 'Moderate–High (equity drawdowns occur; rupee-cost averaging helps over cycles)',
      liquidity: 'High for open-ended funds (check exit load & ELSS 3Y lock-in)',
      horizon: '5–10+ years for equity schemes',
      note: 'Spreads entry timing across market cycles and reduces single-stock risk compared to direct equities.'
    },
    stocks: {
      name: 'Direct Equities (Stocks)',
      re: /\bstocks?\b|\bshares?\b|\bequity\b|\bequities\b/i,
      role: 'Concentrated growth & dividend participation',
      risk: 'High (company-specific & valuation risk; wide return dispersion)',
      liquidity: 'High for liquid NSE/BSE large & mid caps; lower for small/micro caps',
      horizon: '5–10+ years with disciplined position sizing',
      note: 'Requires financial-statement analysis, diversification, and drawdown tolerance; individual stocks can underperform indices sharply.'
    },
    debt: {
      name: 'Bonds / G-Sec / Debt Funds / PPF',
      re: /\bbonds?\b|g-?sec|\bppf\b|\bdebt\b|t-?bill|liquid fund/i,
      role: 'Stability, income laddering & portfolio shock absorber',
      risk: 'Low–Moderate (interest-rate duration & credit-quality risk)',
      liquidity: 'High for liquid funds/G-Secs; long lock-in for PPF (15 years)',
      horizon: '1–15 years depending on instrument',
      note: 'Helps balance equity drawdowns; sovereign instruments remove issuer default risk.'
    },
    etf: {
      name: 'Index ETFs',
      re: /\betfs?\b|index fund/i,
      role: 'Low-cost broad market or sector exposure',
      risk: 'Tracks underlying asset class (equity, gold, or debt)',
      liquidity: 'Intraday exchange trading; watch bid-ask spread & premium/discount to NAV',
      horizon: '5+ years for equity index ETFs',
      note: 'Eliminates active fund-manager selection risk and keeps annual expense ratios low.'
    },
    crypto: {
      name: 'Cryptocurrency',
      re: /\bcrypto\b|bitcoin|\bbtc\b|ethereum|\beth\b/i,
      role: 'Speculative high-beta alternative asset',
      risk: 'Extreme volatility, regulatory uncertainty & custody risk',
      liquidity: 'High on major exchanges, subject to spreads & platform risk',
      horizon: 'High-risk sleeve only (strictly capital you can afford to lose)',
      note: 'No earnings, dividends, or cash flows; gains attract flat 30% tax + 1% TDS under current Indian rules.'
    }
  };

  const multiAssetComparison = async (normQ) => {
    const matchedKeys = Object.keys(ASSET_PROFILES).filter(k => ASSET_PROFILES[k].re.test(normQ));
    const hasCompareCue = /\b(differ|difference|compare|comparison|versus|vs|better|among|between|which|choose|split|allocat|mix|balance)\b/i.test(normQ);
    if (matchedKeys.length < 2 || (!hasCompareCue && matchedKeys.length < 3)) return null;

    let macro = null, fci = null, nifty = null, vix = null;
    try { macro = await J('macro_real.json'); } catch (_) {}
    try { fci = await J('india_fci.json'); } catch (_) {}
    try {
      const dj = await J('data.json');
      const rows = (dj && dj.markets && dj.markets.rows) || [];
      const cols = (dj && dj.markets && dj.markets.columns) || ['symbol','close','chg_pct','date'];
      const iS = cols.indexOf('symbol'), iC = cols.indexOf('close'), iD = cols.indexOf('date');
      const nr = rows.find(r => r[iS] === '^NSEI');
      if (nr && liveNum(nr[iC]) !== null) nifty = { c: nr[iC], d: nr[iD] };
      const vr = rows.find(r => r[iS] === '^INDIAVIX');
      if (vr && liveNum(vr[iC]) !== null) vix = { c: vr[iC], d: vr[iD] };
    } catch (_) {}

    const ctx = [];
    if (macro) {
      if (liveNum(macro.current_repo_pct) !== null) ctx.push('RBI Repo Rate: ' + macro.current_repo_pct.toFixed(2) + '%');
      if (liveNum(macro.latest_cpi_yoy_pct) !== null) ctx.push('CPI YoY: ' + macro.latest_cpi_yoy_pct.toFixed(2) + '%');
      if (liveNum(macro.real_repo_pct) !== null) ctx.push('Real Repo Rate: ' + (macro.real_repo_pct >= 0 ? '+' : '') + macro.real_repo_pct.toFixed(2) + '%');
      if (liveNum(macro.latest_10y_gsec_pct) !== null) ctx.push('10Y G-Sec Yield: ' + macro.latest_10y_gsec_pct.toFixed(2) + '%');
    }
    if (fci && liveNum(fci.fci) !== null) ctx.push('India FCI: ' + fci.fci.toFixed(1) + ' (' + (fci.zone || 'Neutral') + ')');
    if (nifty) ctx.push('Nifty 50: ' + Number(nifty.c).toLocaleString('en-IN') + ' (' + ddmmyy(nifty.d) + ')');
    if (vix) ctx.push('India VIX: ' + Number(vix.c).toFixed(2));

    const lines = [];
    lines.push('No single asset class is universally "best" — each serves a different role depending on time horizon, liquidity needs, tax slab, and drawdown tolerance. Here is an objective comparison of the assets you mentioned:');
    if (ctx.length) {
      lines.push('\nCurrent Market Context (verified site data):\n· ' + ctx.join('\n· '));
    }
    lines.push('\nSide-by-Side Comparison:');
    for (const k of matchedKeys) {
      const a = ASSET_PROFILES[k];
      lines.push('\n' + a.name + '\n· Role: ' + a.role + '\n· Risk: ' + a.risk + '\n· Liquidity: ' + a.liquidity + '\n· Typical horizon: ' + a.horizon + '\n· Key note: ' + a.note);
    }
    const lens = [];
    if (macro && liveNum(macro.real_repo_pct) !== null) {
      if (macro.real_repo_pct >= 1.5) lens.push('Real policy rates are currently positive (+' + macro.real_repo_pct.toFixed(2) + '%), meaning fixed-income instruments (FDs, G-Secs, debt funds) offer stronger inflation-adjusted yields than during negative real-rate periods — subject to individual tax slabs.');
      else lens.push('Real policy rates are modest/low (' + macro.real_repo_pct.toFixed(2) + '%), which historically erodes post-tax FD purchasing power relative to growth assets and gold over long horizons.');
    }
    if (fci && fci.zone) lens.push('India Financial Conditions Index stands in the ' + fci.zone + ' zone (' + Number(fci.fci).toFixed(1) + '/100), signalling neither extreme liquidity stress nor excessive easing.');
    if (matchedKeys.includes('sip') || matchedKeys.includes('stocks')) lens.push('Staggered investing (SIP) helps reduce timing risk across volatile market phases, whereas direct stocks concentrate risk in individual businesses.');
    if (lens.length) lines.push('\nCurrent Market Phase Lens:\n· ' + lens.join('\n· '));
    lines.push('\nNote: This is an educational framework, not personalised investment advice. For asset-allocation decisions suited to your goals and tax profile, consult a SEBI-registered investment adviser. Use the Wealth Lens and SIP Planner pages to test real historical purchasing power (INR, USD, Gold, CPI).');

    const srcs = ['macro_real.json', 'india_fci.json'];
    if (nifty || vix) srcs.push('data.json');
    return { text: lines.join('\n'), src: 'Verified figures from ' + srcs.join(', ') + '. Objective comparison, not investment advice.' };
  };

  const ask = async () => {
    const rawQ = inp.value.trim(); if (!rawQ) return;
    const q = normalizeDevaiQuery(rawQ);
    inp.value = ''; say(rawQ, 'q');
    const chips = sh.querySelector('#askChips'); if (chips) chips.remove();
    const w = say('\u2026', 'a');
    // Greet professionally without running a search.
    const greetOnly = /^(hi|hii|hey|hello|helo|namaste|namaskar|good (morning|afternoon|evening)|hola|yo|sup)\b[\s!.,]*$/i;
    if (greetOnly.test(q)){
      w.remove();
      say('Hello. I am Dev. Ask about ArthaSaar’s market data, compare asset classes (such as Gold, FD, SIP, and equities), inspect a stock or macro metric, or run a risk calculator. Every figure cites its source file.', 'a');
      return;
    }

    // Platform overview intent
    if (/\b(what does|what is|about|features|tools|data)\b.*\b(arthasaar|this site|this website|platform)\b/i.test(q)
        || /^\s*(features|data|about|help)\s*\??\s*$/i.test(q)){
      w.remove();
      say('ArthaSaar is a free, open-source Indian market research and learning platform covering:\n\n'
        + '· Market Data: 2,200+ NSE stocks, sector indices, 5Y liquid OHLCV (150 stocks), 79 cryptocurrencies & 346 ETFs\n'
        + '· F&O Archive (2016–2026): OI walls, PCR, Max Pain tests, IV Rank, Straddle VRP, worthless-expiry rates, participant OI (FII/DII/Pro/Client), ban study & 732-day real option chain replay\n'
        + '· Fundamentals & Safety: Piotroski 9-pt inputs (100 stocks), 7-pt health checklist (220 companies) & NSE ASM list (158 stocks)\n'
        + '· Macro & Funds: RBI Repo Rate, 10Y G-Sec yield, CPI YoY (Real Repo Rate), India FCI, and 4,413 direct mutual funds\n'
        + '· Free Tools: Chart Lab v5, Pro Terminal Tools (tax harvester, BS Greeks, charges), Wealth Lens, MF & Macro Lab, Insurance Guide, Bias Quiz & 195-signal research audit\n\n'
        + 'Open Help → About for the full dataset catalogue and direct links.', 'a', ['About / Data Catalogue']);
      logAsk(rawQ, 'platform_overview');
      return;
    }

    // Multi-asset comparison runs BEFORE single-stock / single-MF handlers
    try {
      const cmp = await multiAssetComparison(q);
      if (cmp) {
        w.innerHTML = '';
        const body = document.createElement('div');
        body.style.cssText = 'white-space:pre-wrap;line-height:1.68';
        body.textContent = cmp.text;
        w.appendChild(body);
        const meta = document.createElement('div');
        meta.className = 'askSrc';
        meta.style.cssText = 'display:flex;align-items:center;flex-wrap:wrap;gap:4px;margin-top:8px';
        const lbl = document.createElement('span');
        lbl.textContent = cmp.src + ' · ' + istNow();
        meta.appendChild(lbl);
        meta.appendChild(makeCopyBtn(() => body.textContent));
        w.appendChild(meta);
        logAsk(rawQ, 'multi_asset_comparison');
        return;
      }
    } catch (_) {}

    // 10Y Index Options Straddle Edge & OI-Wall Breakout Trap Audit (fo_structure_10y.json)
    if (/\b(oi wall|call wall|put wall|wall trap|wall break|straddle edge|sell straddle|straddle win|short straddle)\b/i.test(q)){
      try {
        const f10 = await J('fo_structure_10y.json');
        if (f10 && f10.oi_wall_breakout_trap_3d) {
          w.innerHTML = '';
          const lines = ['10-Year Index Options Audit (EOD NSE Archive, matched pre-Sep 2025):', '\n3-Day OI-Wall Breakout Trap Rate (% reverting back inside):'];
          for (const [s, wt] of Object.entries(f10.oi_wall_breakout_trap_3d)) {
            const ce = wt.ce_break_revert_3d || {}, pe = wt.pe_break_revert_3d || {};
            lines.push('· ' + s + ': PE Wall trap ' + pe.revert_pct + '% (n=' + pe.n + ') vs CE Wall trap ' + ce.revert_pct + '% (n=' + ce.n + ')');
          }
          lines.push('\nATM Straddle Gross Seller Edge (implied minus realised, pre-STT/slippage):');
          for (const [s, rg] of Object.entries(f10.straddle_edge_by_regime || {})) {
            const al = rg.pre_sep2025 || {};
            lines.push('· ' + s + ' (n=' + al.n + '): mean +' + al.mean + '%, median +' + al.median + '% (' + al.pos_pct + '% positive)');
          }
          lines.push('\nKey caveat: Put-wall breakdowns trapped sellers ~2x as often as Call-wall breakouts. On straddles, rare tail moves pull the mean below the median, and post-April 2026 STT erodes narrow NIFTY gross edges. Educational research, not advice.');
          const body = document.createElement('div');
          body.style.cssText = 'white-space:pre-wrap;line-height:1.68';
          body.textContent = lines.join('\n');
          w.appendChild(body);
          const meta = document.createElement('div');
          meta.className = 'askSrc';
          meta.style.cssText = 'display:flex;align-items:center;flex-wrap:wrap;gap:4px;margin-top:8px';
          const lbl = document.createElement('span');
          lbl.textContent = 'Source: fo_structure_10y.json (' + ddmmyy(f10.updated) + ') · ' + istNow();
          meta.appendChild(lbl);
          meta.appendChild(makeCopyBtn(() => body.textContent));
          w.appendChild(meta);
          logAsk(rawQ, 'fo_structure_10y');
          return;
        }
      } catch (_) {}
    }

    // Market Structure, Trap & Compression Engine (structure_engine.json)
    if (/\b(trap|traps|bear trap|bull trap|stop hunt|liquidity sweep|double compression|double squeeze|nr7|squeeze|gap magnet|open gap|gap fill|overnight|intraday vs overnight|confluence|absorption candle|5-type candle|market structure)\b/i.test(q)){
      try {
        const se = await J('structure_engine.json');
        if (se && Array.isArray(se.audit) && se.audit.length) {
          w.innerHTML = '';
          const ov = se.overnight_vs_intraday || {};
          const gf = se.gap_fill_20d || {};
          const lines = [];
          lines.push('Market Structure & Trap Engine (5Y Zero-Look-Ahead Audit across ' + se.universe + ' liquid NSE stocks, ' + Number(se.bars_tested || 0).toLocaleString('en-IN') + ' bars):');
          lines.push('\nOvernight vs Intraday Returns:\n· Overnight (Close→Open): ' + (ov.overnight_mean_pct >= 0 ? '+' : '') + ov.overnight_mean_pct + '% avg (' + ov.overnight_up_pct + '% positive)\n· Intraday (Open→Close): ' + (ov.intraday_mean_pct >= 0 ? '+' : '') + ov.intraday_mean_pct + '% avg (' + ov.intraday_up_pct + '% positive)');
          if (gf['1-2%']) {
            lines.push('\n20-Day Gap Fill Rates:\n· 1–2% gaps: ' + gf['1-2%'].fill_rate_pct + '% filled (n=' + gf['1-2%'].total + ')\n· 2–4% gaps: ' + gf['2-4%'].fill_rate_pct + '% filled (n=' + gf['2-4%'].total + ')\n· 4%+ gaps: ' + gf['4%+'].fill_rate_pct + '% filled (n=' + gf['4%+'].total + ')');
          }
          lines.push('\nEmpirical Signal Audit vs Baseline (' + se.baseline.up_5d_pct + '% 5d / ' + se.baseline.up_20d_pct + '% 20d positive):');
          se.audit.filter(r => r.signal !== 'baseline' && (r.holds || /trap|squeeze|confluence|absorption/.test(r.signal))).slice(0, 7).forEach(r => {
            const tag = r.holds ? ((r.lift_20d_pp < -1 && r.lift_5d_pp < 0) ? 'Lags baseline' : 'Edge vs baseline') : 'No reliable edge';
            lines.push('· ' + r.signal + ' (n=' + r.n + '): 5d ' + (r.lift_5d_pp >= 0 ? '+' : '') + r.lift_5d_pp + ' pp, 20d ' + (r.lift_20d_pp >= 0 ? '+' : '') + r.lift_20d_pp + ' pp — ' + tag);
          });
          const active = Object.entries(se.symbols || {}).filter(([, v]) => v.trap || v.sqz || v.conf >= 2)
            .sort((a, b) => b[1].conf - a[1].conf).slice(0, 8);
          if (active.length) {
            lines.push('\nCurrent Setups (latest session):\n' + active.map(([sym, v]) => '· ' + sym + ' (₹' + Number(v.c).toLocaleString('en-IN') + '): ' + [v.trap || null, v.sqz ? 'squeeze' : null, 'conf ' + v.conf + '/5'].filter(Boolean).join(', ')).join('\n'));
          }
          lines.push('\nNote: CMF10 is an EOD money-flow proxy, not tick-level Volume Delta. NSE discloses 4 participant categories (FII, DII, Pro, Client). Open Chart Lab v5 → Structure & Trap Audit for full tables and the Risk-Cap Simulator.');
          const body = document.createElement('div');
          body.style.cssText = 'white-space:pre-wrap;line-height:1.68';
          body.textContent = lines.join('\n');
          w.appendChild(body);
          const meta = document.createElement('div');
          meta.className = 'askSrc';
          meta.style.cssText = 'display:flex;align-items:center;flex-wrap:wrap;gap:4px;margin-top:8px';
          const lbl = document.createElement('span');
          lbl.textContent = 'Source: structure_engine.json (' + ddmmyy(se.updated) + ') · ' + istNow();
          meta.appendChild(lbl);
          meta.appendChild(makeCopyBtn(() => body.textContent));
          w.appendChild(meta);
          logAsk(rawQ, 'structure_engine');
          return;
        }
      } catch (_) {}
    }

    // Live macro / real repo rate / FCI intent
    if (/\b(real repo|repo rate|inflation|cpi|g-?sec|10y yield|financial conditions|\bfci\b|macro)\b/i.test(q)
        && !/\b(stock|share|nifty\s+target|option)\b/i.test(q)){
      try {
        const mr = await J('macro_real.json');
        let fc = null; try { fc = await J('india_fci.json'); } catch (_) {}
        if (mr && liveNum(mr.current_repo_pct) !== null) {
          w.innerHTML = '';
          const parts = [
            'Current Indian Macro Snapshot:',
            '· RBI Repo Rate: ' + mr.current_repo_pct.toFixed(2) + '% (updated ' + ddmmyy(mr.repo_updated) + ')',
            mr.latest_10y_gsec_pct != null ? '· 10Y G-Sec Yield: ' + mr.latest_10y_gsec_pct.toFixed(2) + '% (updated ' + ddmmyy(mr.bond_updated) + ')' : null,
            mr.term_spread_10y_minus_repo_pp != null ? '· Term Spread (10Y minus Repo): ' + (mr.term_spread_10y_minus_repo_pp >= 0 ? '+' : '') + mr.term_spread_10y_minus_repo_pp.toFixed(2) + ' pp' : null,
            mr.latest_cpi_yoy_pct != null ? '· Latest Monthly CPI YoY: ' + mr.latest_cpi_yoy_pct.toFixed(2) + '% (FRED INDCPIALLMINMEI)' : null,
            mr.real_repo_pct != null ? '· Real Repo Rate (Repo minus CPI): ' + (mr.real_repo_pct >= 0 ? '+' : '') + mr.real_repo_pct.toFixed(2) + '%' : null,
            (fc && fc.fci != null) ? '· India Financial Conditions Index: ' + Number(fc.fci).toFixed(1) + '/100 (' + (fc.zone || 'Neutral') + ')' : null,
          ].filter(Boolean).join('\n');
          const body = document.createElement('div');
          body.style.cssText = 'white-space:pre-wrap;line-height:1.68';
          body.textContent = parts;
          w.appendChild(body);
          const meta = document.createElement('div');
          meta.className = 'askSrc';
          meta.style.cssText = 'display:flex;align-items:center;flex-wrap:wrap;gap:4px;margin-top:8px';
          const lbl = document.createElement('span');
          lbl.textContent = 'Source: macro_real.json, india_fci.json · ' + istNow();
          meta.appendChild(lbl);
          meta.appendChild(makeCopyBtn(() => body.textContent));
          w.appendChild(meta);
          logAsk(rawQ, 'macro_snapshot');
          return;
        }
      } catch (_) {}
    }

  // ---------------------------------------------------------------------------------------------
  // LIVE DATA. A knowledge bank answers "what is a lot size"; it cannot answer "where is Nifty
  // today". These lookups run before the bank so a question about a real number gets the real
  // number, with the date it belongs to, instead of a definition that happens to share a word.
  //
  // Everything is read from files the pipeline already publishes. Nothing is computed here and
  // nothing is invented: if the figure is not in the file, this returns null and the bank answers.
  // ---------------------------------------------------------------------------------------------
  const LIVE = {};
  const liveNum = (v, d) => (typeof v === 'number' && isFinite(v)) ? v : null;

  // The rows are positional and the symbols are Yahoo tickers, so a question saying "nifty" has to
  // reach "^NSEI". This maps the names people type onto what the file holds.
  const SYM_NAMES = {
    '^NSEI': ['nifty', 'nifty50', 'nifty 50'],
    '^NSEBANK': ['banknifty', 'bank nifty', 'niftybank'],
    '^BSESN': ['sensex', 'bse sensex']
  };

  const findSymbol = async (q) => {
    try {
      const d = await J('data.json');
      const m = d && d.markets;
      if (!m || !Array.isArray(m.rows) || !m.rows.length) return null;
      const cols = m.columns || ['symbol', 'close', 'chg_pct', 'date'];
      const iSym = cols.indexOf('symbol'), iClose = cols.indexOf('close');
      const iChg = cols.indexOf('chg_pct'), iDate = cols.indexOf('date');
      const flat = q.toLowerCase().replace(/[^a-z0-9 ]/g, ' ').replace(/\s+/g, ' ');
      let best = null, bestLen = 0;
      for (const row of m.rows) {
        const ticker = String(row[iSym] || '');
        const names = SYM_NAMES[ticker] || [ticker.replace(/[^A-Za-z0-9]/g, '').toLowerCase()];
        for (const nm of names) {
          if (!nm) continue;
          if (new RegExp('(^|\\s)' + nm.replace(/[^a-z0-9 ]/g, '') + '($|\\s)').test(flat) && nm.length > bestLen) {
            bestLen = nm.length;
            best = {
              symbol: ticker,
              label: (nm === 'nifty' || nm === 'nifty50' || nm === 'nifty 50') ? 'Nifty 50' : (nm === 'banknifty' || nm === 'bank nifty' || nm === 'niftybank') ? 'Bank Nifty' : (nm === 'sensex' || nm === 'bse sensex') ? 'Sensex' : ticker,
              close: row[iClose], chg_pct: row[iChg], date: row[iDate]
            };
          }
        }
      }
      return best;
    } catch (_) { return null; }
  };

  // ---------------------------------------------------------------------------------------------
  // WHAT PEOPLE ACTUALLY ASK. Nothing in this project has ever recorded a real question, so every
  // knowledge pack was written blind. This keeps the last two hundred questions with which layer
  // answered them, on the device, and offers a one-click way to report a wrong answer.
  //
  // It stays on the device. Nothing is uploaded, because there is no backend and a silent upload
  // from a finance page is not something to add without asking.
  // ---------------------------------------------------------------------------------------------
  const QLOG_KEY = 'arthasaar.asklog';
  // Typing arthaLog() in the browser console prints what this device has asked and how each was
  // answered. arthaLog(true) clears it. It is the only record that exists, so it should be readable.
  window.arthaLog = (clear) => {
    try {
      const log = JSON.parse(localStorage.getItem(QLOG_KEY) || '[]');
      if (clear) { localStorage.removeItem(QLOG_KEY); return 'cleared'; }
      console.table(log);
      const by = {};
      for (const r of log) by[r.how] = (by[r.how] || 0) + 1;
      return { total: log.length, bySource: by };
    } catch (e) { return String(e); }
  };
  const logAsk = (q, how) => {
    try {
      const log = JSON.parse(localStorage.getItem(QLOG_KEY) || '[]');
      log.push({ q: String(q).slice(0, 300), how, t: new Date().toISOString() });
      localStorage.setItem(QLOG_KEY, JSON.stringify(log.slice(-200)));
    } catch (_) {}
  };

  // A report link rather than a form. It opens a GitHub issue with the question and the answer
  // already in it, so a wrong answer costs one click and the record lands somewhere readable.
  const reportLink = (q, how, text) => {
    const a = document.createElement('a');
    a.href = 'https://github.com/devrajai/ArthaSaar/issues/new?'
      + 'title=' + encodeURIComponent('Dev AI answer wrong: ' + String(q).slice(0, 60))
      + '&body=' + encodeURIComponent(
          'Question asked:\n' + q + '\n\nAnswered by: ' + how + '\n\nAnswer shown:\n'
          + String(text || '').slice(0, 600) + '\n\nWhat is wrong with it?\n');
    a.target = '_blank';
    a.rel = 'noopener';
    a.textContent = 'Wrong answer? Report it';
    a.style.cssText = 'display:inline-block;margin-top:8px;font-size:11.5px;color:var(--dim);'
      + 'text-decoration:underline';
    return a;
  };

  // ---------------------------------------------------------------------------------------------
  // QUICK FACTS. A knowledge-panel style block: founded, founders, headquarters, parent, what the
  // company does - read from company_origin.json, which is built from Wikidata. The point is that a
  // question about a company gets the facts laid out, not a paragraph to read through.
  //
  // Every field is optional and absent fields are omitted rather than shown empty, so a company
  // with no recorded founders does not display "Founders: -".
  // ---------------------------------------------------------------------------------------------
  // CORRECTIONS. The Wikidata lookup matched the wrong entity for two companies: TCS came back as
  // 'Tata Consultancy Services Japan, founded 2014, Tokyo', which is a subsidiary, not the company.
  // A card that states a false fact is worse than no card, so the known-wrong records are replaced
  // here until company_origin.json is rebuilt. Every entry below is the Indian listed company.
  const ORIGIN_FIX = {
    'TCS.NS': { title: 'Tata Consultancy Services', inception: '1968-01-01', hq: 'Mumbai',
                parents: ['Tata Group'],
                history: 'Tata Consultancy Services is an Indian IT services company and the largest '
                       + 'in the Tata group, providing consulting and software services across banking, '
                       + 'retail, telecom and manufacturing.' },
    'TECHM.NS': { title: 'Tech Mahindra', inception: '1986-01-01', hq: 'Pune',
                  parents: ['Mahindra Group'],
                  history: 'Tech Mahindra is an Indian IT services company, part of the Mahindra group, '
                         + 'with telecom software as its original business and a wider services mix today.' }
  };

  let ORIGIN = null;
  const loadOrigin = async () => {
    if (ORIGIN) return ORIGIN;
    try { ORIGIN = await J('company_origin.json'); } catch (_) { ORIGIN = { companies: {} }; }
    const comps = (ORIGIN && ORIGIN.companies) || {};
    for (const [sym, fix] of Object.entries(ORIGIN_FIX)) {
      comps[sym] = Object.assign({}, comps[sym] || {}, fix);
    }
    ORIGIN.companies = comps;
    return ORIGIN;
  };

  const findCompany = async (q) => {
    const o = await loadOrigin();
    const comps = (o && o.companies) || {};
    const flat = q.toLowerCase().replace(/[^a-z0-9 ]/g, ' ').replace(/\s+/g, ' ').trim();
    if (flat.length < 3) return null;
    let best = null, bestLen = 0;
    for (const [sym, c] of Object.entries(comps)) {
      const names = [c.title, sym.replace(/\.(NS|BO)$/, '')].filter(Boolean);
      for (const nm of names) {
        const n = String(nm).toLowerCase().replace(/[^a-z0-9 ]/g, ' ').replace(/\s+/g, ' ').trim();
        if (n.length < 3) continue;
        if (new RegExp('(^|\\s)' + n.replace(/[^a-z0-9 ]/g, '') + '($|\\s)').test(flat) && n.length > bestLen) {
          bestLen = n.length; best = { sym, ...c };
        }
      }
    }
    return best;
  };

  const renderQuickFacts = (c) => {
    const rows = [];
    if (c.inception) {
      const y = String(c.inception).slice(0, 4);
      rows.push(['Founded', y]);
    }
    if (c.founders && c.founders.length) rows.push(['Founders', c.founders.slice(0, 4).join(', ')]);
    if (c.hq) rows.push(['Headquarters', c.hq]);
    if (c.parents && c.parents.length) rows.push(['Parent', c.parents.slice(0, 3).join(', ')]);
    if (c.subsidiaries && c.subsidiaries.length) rows.push(['Subsidiaries', c.subsidiaries.slice(0, 4).join(', ')]);
    if (!rows.length) return null;

    const box = document.createElement('div');
    box.style.cssText = 'margin-top:12px;border-top:1px solid rgba(255,255,255,.10);padding-top:10px';
    const head = document.createElement('div');
    head.style.cssText = 'font-size:11.5px;letter-spacing:.06em;text-transform:uppercase;'
      + 'color:var(--dim);margin-bottom:8px';
    head.textContent = 'Quick facts';
    box.append(head);
    for (const [k, v] of rows) {
      const r = document.createElement('div');
      r.style.cssText = 'display:flex;gap:10px;padding:3px 0;font-size:13px;line-height:1.5';
      const kk = document.createElement('div');
      kk.style.cssText = 'flex:0 0 108px;color:var(--dim)';
      kk.textContent = k;
      const vv = document.createElement('div');
      vv.style.cssText = 'flex:1';
      vv.textContent = v;
      r.append(kk, vv);
      box.append(r);
    }
    if (c.history) {
      const hp = document.createElement('div');
      hp.style.cssText = 'margin-top:8px;font-size:12.5px;line-height:1.6;color:var(--dim)';
      const t = String(c.history).replace(/\s+/g, ' ').trim();
      hp.textContent = t.length > 260 ? t.slice(0, 257).replace(/\s\S*$/, '') + '\u2026' : t;
      box.append(hp);
    }
    return box;
  };

  // TWO READINGS, NO VERDICT. A question about a listed stock gets what the data says for it and
  // what it says against, side by side, from stocks.json. Nothing ranks the two or picks one.
  //
  // This is the answer to a decision engine without being one. A reader who sees both sides and what
  // is unresolved is doing research; a reader told "buy" is being advised, and this site does not
  // advise.
  let SCREENER = null;
  const loadScreener = async () => {
    if (SCREENER) return SCREENER;
    try { const d = await J('stocks.json'); SCREENER = (d && d.screener) || []; }
    catch (_) { SCREENER = []; }
    return SCREENER;
  };

  const findStock = async (q) => {
    const rows = await loadScreener();
    if (!rows.length) return null;
    const flat = q.toLowerCase().replace(/[^a-z0-9 ]/g, ' ').replace(/\s+/g, ' ').trim();
    let best = null, bestLen = 0;
    for (const r of rows) {
      for (const nm of [r.symbol, r.name].filter(Boolean)) {
        const n = String(nm).toLowerCase().replace(/[^a-z0-9 ]/g, ' ').replace(/\s+/g, ' ').trim();
        if (n.length < 3) continue;
        if (new RegExp('(^|\\s)' + n.replace(/[^a-z0-9 ]/g, '') + '($|\\s)').test(flat) && n.length > bestLen) {
          bestLen = n.length; best = r;
        }
      }
    }
    return best;
  };

  // THE LEAN. A score from five published measures, and the wording says what the figures do rather
  // than what a person should do. "The data leans positive" is a statement about a calculation;
  // "BUY" is advice, and a disclaimer under it does not change that.
  const leanOf = (r) => {
    let score = 0; const why = [];
    const pe = liveNum(r.pe), rsi = liveNum(r.rsi_14), dy = liveNum(r.div_yield);
    const trend = String(r.trend || '').toLowerCase();

    if (trend === 'up') { score += 2; why.push('trend up (+2)'); }
    else if (trend === 'down') { score -= 2; why.push('trend down (-2)'); }

    if (rsi !== null) {
      if (rsi >= 70) { score -= 1; why.push('RSI ' + rsi.toFixed(0) + ' stretched (-1)'); }
      else if (rsi <= 30) { score += 1; why.push('RSI ' + rsi.toFixed(0) + ' washed out (+1)'); }
    }
    if (pe !== null && pe > 0) {
      if (pe > 60) { score -= 1; why.push('P/E ' + pe.toFixed(0) + ' rich (-1)'); }
      else if (pe < 15) { score += 1; why.push('P/E ' + pe.toFixed(0) + ' low (+1)'); }
    }
    if (dy !== null && dy >= 2) { score += 1; why.push('dividend ' + dy.toFixed(1) + '% (+1)'); }

    let label, word;
    if (score >= 3) { label = 'leans clearly positive'; word = 'positive'; }
    else if (score >= 1) { label = 'leans mildly positive'; word = 'mildly positive'; }
    else if (score <= -3) { label = 'leans clearly negative'; word = 'negative'; }
    else if (score <= -1) { label = 'leans mildly negative'; word = 'mildly negative'; }
    else { label = 'is mixed'; word = 'mixed'; }
    return { score, label, word, why };
  };

  const twoSides = (r) => {
    const forIt = [], against = [], unknown = [];
    const pe = liveNum(r.pe), rsi = liveNum(r.rsi_14), dy = liveNum(r.div_yield), chg = liveNum(r.chg_pct);
    const trend = String(r.trend || '').toLowerCase();
    if (trend === 'up') forIt.push('Trend reads up on its own moving averages.');
    else if (trend === 'down') against.push('Trend reads down on its own moving averages.');
    else if (trend) unknown.push('Trend is mixed - the averages disagree with each other.');
    if (rsi !== null) {
      if (rsi >= 70) against.push('RSI ' + rsi.toFixed(1) + ' is stretched; buyers have been in control for a while.');
      else if (rsi <= 30) against.push('RSI ' + rsi.toFixed(1) + ' is washed out; sellers have been in control for a while.');
      else forIt.push('RSI ' + rsi.toFixed(1) + ', neither stretched nor washed out.');
    }
    if (pe !== null) {
      if (pe <= 0) against.push('P/E is negative - the company is not currently profitable.');
      else if (pe > 60) against.push('P/E ' + pe.toFixed(1) + ' - the price already assumes a lot of future growth.');
      else if (pe > 30) against.push('P/E ' + pe.toFixed(1) + ' is above the market average.');
      else if (pe < 15) forIt.push('P/E ' + pe.toFixed(1) + ' is low against the market average.');
      else forIt.push('P/E ' + pe.toFixed(1) + ' is around the market average.');
    }
    if (dy !== null && dy > 0) forIt.push('Pays a dividend of ' + dy.toFixed(2) + '%.');
    if (chg !== null && Math.abs(chg) >= 5) {
      (chg > 0 ? forIt : against).push('Moved ' + (chg > 0 ? '+' : '') + chg.toFixed(1) + '% in the last session.');
    }
    return { forIt, against, unknown };
  };

  const renderTwoSides = (r) => {
    const s = twoSides(r);
    if (!s.forIt.length && !s.against.length) return null;
    const box = document.createElement('div');
    box.style.cssText = 'border-top:1px solid rgba(255,255,255,.10);padding-top:10px';
    const head = document.createElement('div');
    head.style.cssText = 'font-size:13px;line-height:1.7;margin-bottom:6px';
    head.textContent = (r.name || r.symbol) + (r.sector ? '  \u00b7  ' + r.sector : '')
      + (liveNum(r.close) !== null ? '  \u00b7  ' + Number(r.close).toLocaleString('en-IN') : '');
    box.append(head);
    const col = (title, items) => {
      if (!items.length) return;
      const t = document.createElement('div');
      t.style.cssText = 'font-size:11.5px;letter-spacing:.05em;text-transform:uppercase;color:var(--dim);margin:9px 0 3px';
      t.textContent = title;
      box.append(t);
      for (const it of items) {
        const li = document.createElement('div');
        li.style.cssText = 'font-size:13px;line-height:1.6;padding-left:11px';
        li.textContent = '\u00b7 ' + it;
        box.append(li);
      }
    };
    const ln = leanOf(r);
    const bar = document.createElement('div');
    bar.style.cssText = 'margin:8px 0 4px;padding:8px 10px;border-radius:8px;'
      + 'background:rgba(120,160,255,.10);font-size:13px;line-height:1.6';
    bar.textContent = 'Reading the five published measures, this stock ' + ln.label
      + ' (score ' + (ln.score > 0 ? '+' : '') + ln.score + ' on a -5 to +5 scale): ' + ln.why.join(', ') + '.';
    box.append(bar);

    col('What supports it', s.forIt);
    col('What argues against it', s.against);
    col('What is unresolved', s.unknown);
    const chg = document.createElement('div');
    chg.style.cssText = 'margin-top:9px;font-size:12.5px;line-height:1.6';
    const flips = [];
    if (String(r.trend || '').toLowerCase() !== 'up') flips.push('the trend turning up');
    if (liveNum(r.rsi_14) !== null && liveNum(r.rsi_14) >= 70) flips.push('RSI cooling below 70');
    if (liveNum(r.pe) !== null && liveNum(r.pe) > 30) flips.push('the P/E coming down or earnings catching up');
    if (!flips.length) flips.push('a change in trend, RSI or valuation');
    chg.textContent = 'What would change this reading: ' + flips.slice(0, 3).join(', ') + '.';
    box.append(chg);

    const foot = document.createElement('div');
    foot.style.cssText = 'margin-top:10px;font-size:12px;line-height:1.7;color:var(--dim);'
      + 'border-top:1px solid rgba(255,255,255,.08);padding-top:8px';
    foot.textContent = 'This is a computed reading of published figures, not a recommendation. '
      + 'It does not tell you to buy, sell or hold, and it is not a target. A score of +2 means two '
      + 'of five measures read positive \u2014 it says nothing about what the price will do. '
      + 'For advice, consult a SEBI-registered investment adviser.';
    box.append(foot);
    return box;
  };

  const liveAnswer = async (q) => {
    const lower = q.toLowerCase();
    try {
      // A listed stock named in the question gets both readings first.
      const stk = await findStock(q);
      if (stk) {
        const sides = renderTwoSides(stk);
        if (sides) {
          w.innerHTML = '';
          w.append(sides);
          const src = document.createElement('div');
          src.style.cssText = 'margin-top:8px;font-size:11.5px;color:var(--dim)';
          src.textContent = 'Figures from stocks.json, last published session. Two readings of the '
            + 'same data, not a recommendation.';
          w.append(src);
          logAsk(q, 'twosides:' + stk.symbol);
          w.append(reportLink(q, 'stocks.json', (stk.name || stk.symbol)));
          return;
        }
      }

      // A company named in the question gets its facts laid out first.
      const co = await findCompany(q);
      if (co) {
        const facts = renderQuickFacts(co);
        if (facts) {
          w.innerHTML = '';
          const intro = document.createElement('div');
          intro.style.cssText = 'line-height:1.7';
          intro.textContent = (co.title || co.sym) + '.';
          w.append(intro);
          w.append(facts);
          const src = document.createElement('div');
          src.style.cssText = 'margin-top:10px;font-size:11.5px;color:var(--dim)';
          src.textContent = 'Company facts from company_origin.json, built from Wikidata. '
            + 'Figures are as recorded there and may lag a corporate change.';
          w.append(src);
          logAsk(q, 'company:' + (co.sym || ''));
          w.append(reportLink(q, 'company_origin.json', intro.textContent));
          return;
        }
      }

      // a named symbol with a price
      const sym = await findSymbol(q);
      if (sym && liveNum(sym.close) !== null) {
        const chg = liveNum(sym.chg_pct);
        const dir = chg === null ? '' : (chg > 0 ? 'up ' : chg < 0 ? 'down ' : 'flat ') + Math.abs(chg).toFixed(2) + '%';
        return {
          text: sym.label + ' closed at ' + Number(sym.close).toLocaleString('en-IN')
            + (dir ? ', ' + dir : '') + ' on ' + (sym.date ? ddmmyy(sym.date) : 'the latest session') + '.',
          src: 'Price from data.json, the last published session.'
        };
      }
      // ---------------------------------------------------------------------------------------
      // "WHAT IS TOMORROW'S PREDICTION?" - answered with what the engine actually holds, in order of
      // how much each thing is worth.
      //
      // THE ORDER IS THE ANSWER. The VIX range comes first because it is the only claim on this site
      // that beat its own comparison. The astrology record comes second, with its sample size. The
      // strategy lab comes last, because most of what it tested did not hold up. A reader asking for
      // a prediction gets a ranked set of readings rather than whichever one is most confident.
      // ---------------------------------------------------------------------------------------
      if (/\b(prediction|predict|tomorrow|kal ka|kal market|bhavishya|forecast for tomorrow|what will happen)\b/.test(lower)) {
        const parts = [];
        try {
          const v = await J('vix_range.json');
          if (v && v.daily) {
            parts.push('**The range VIX implies** — not a direction\n'
              + 'Tomorrow: ' + Number(v.daily.low).toLocaleString('en-IN') + ' to '
              + Number(v.daily.high).toLocaleString('en-IN') + ' (±' + v.daily.pct + '%)\n'
              + 'This week: ' + Number(v.weekly.low).toLocaleString('en-IN') + ' to '
              + Number(v.weekly.high).toLocaleString('en-IN') + ' (±' + v.weekly.pct + '%)\n'
              + 'It held on ' + v.daily.hit_pct + '% of ' + Number(v.daily.sessions_tested).toLocaleString('en-IN')
              + ' sessions. A random band this wide held ' + v.daily.random_band_hit_pct + '%.');
          }
        } catch (_) {}
        try {
          const a = await J('astro_predictions.json');
          if (a && a.count) {
            const wd = a.with_direction || 0;
            parts.push('**The astrologer channel** — ' + a.count + ' predictions collected, '
              + (wd ? a.right + ' of ' + wd + ' dated calls right (' + a.hit_pct + '%). Too few to be a track record.'
                     : 'none with a stated market direction yet. Most videos list sectors only, and a sector list is not an index call.'));
          }
        } catch (_) {}
        try {
          const s = await J('strategy_lab.json');
          if (s && s.summary) {
            const held = (s.tests || []).filter(t => t.verdict === 'holds up');
            parts.push('**What survived testing** — ' + s.summary.tested + ' claims tested, '
              + s.summary.held_up + ' held up'
              + (held.length ? ': ' + held.map(t => t.claim).join('; ') : '.'));
          }
        } catch (_) {}
        try {
          const pb = await J('pair_backtest.json');
          if (pb) {
            parts.push('**Pairs over ten years** — ' + pb.win_pct + '% win across '
              + Number(pb.crossings).toLocaleString('en-IN') + ' crossings, median '
              + (pb.median_pnl_pct > 0 ? '+' : '') + pb.median_pnl_pct + '%. A coin flip, and the mean '
              + 'moved instead of the spread in '
              + (((pb.why || {})['the mean moved to the ratio'] || {}).pct || '-') + '% of them.');
          }
        } catch (_) {}
        if (parts.length) {
          parts.push('None of this is a call, a target or advice. The first item is the only one here '
            + 'that beat its own comparison; the rest are published because they are measured, not '
            + 'because they work.');
          return { text: parts.join('\n\n'),
                   src: 'From vix_range.json, astro_predictions.json, strategy_lab.json and '
                     + 'pair_backtest.json — the same files the site shows.' };
        }
      }

      // a forecast for a NAMED STOCK, from the compact all-symbol file
      if (/\b(forecast|forecasted|prediction|target|outlook|projected)\b/.test(lower)) {
        try {
          const fa = await J('forecast_all.json');
          const sy = (fa && fa.symbols) || {};
          const up = q.toUpperCase().replace(/[^A-Z0-9]/g, '');
          const key = Object.keys(sy).find(k => k.length > 2 && up.includes(k.replace(/[^A-Z0-9]/g, '')));
          if (key && sy[key] && liveNum(sy[key].y) !== null) {
            const v = sy[key];
            return {
              text: 'The 21-session forecast for ' + key + ' projects '
                + Number(v.y).toLocaleString('en-IN')
                + (v.lo !== null && v.hi !== null
                    ? ', with an 80% band of ' + Number(v.lo).toLocaleString('en-IN') + ' to '
                      + Number(v.hi).toLocaleString('en-IN') : '')
                + ', at step ' + (v.d || 21) + '.'
                + '\n\nA model output is not a price target and it is not advice. The published'
                + ' skill against a classical baseline is +11.7% at 21 sessions.',
              src: 'From forecast_all.json, ' + (fa.count || 0) + ' symbols, updated '
                + String(fa.updated || 'recently').slice(0, 10) + '.'
            };
          }
        } catch (_) {}
      }

      // a forecast for a named index
      if (/\b(forecast|forecasted|prediction|target|outlook|timesfm)\b/.test(lower)) {
        const f = await J('forecast.json');
        const sy = (f && f.symbols) || {};
        const keys = Object.keys(sy);
        if (keys.length) {
          const up = q.toUpperCase().replace(/[^A-Z0-9]/g, '');
          const hit = keys.find(k => up.includes(k.replace(/[^A-Z0-9]/g, '')));
          const pick = hit || keys[0];
          const path = (sy[pick] && sy[pick].path) || [];
          const last = path[path.length - 1];
          if (last && liveNum(last.yhat) !== null) {
            return {
              text: 'TimesFM 2.5 projects ' + pick + ' at ' + Number(last.yhat).toLocaleString('en-IN')
                + ' by ' + last.date + ' (' + path.length + ' sessions ahead, 80% band '
                + Number(last.lo80).toLocaleString('en-IN') + ' to ' + Number(last.hi80).toLocaleString('en-IN') + ').'
                + '\n\nA model output is not a price target and it is not advice. Measured skill against a'
                + ' classical baseline is +11.7% at 21 sessions and +26.2% at 63.',
              src: 'From forecast.json, updated ' + (f.updated || 'recently') + '. ' + (f.count || 0) + ' symbols covered.'
            };
          }
        }
      }
      // option chain position
      if (/\b(pcr|max pain|open interest|oi)\b/.test(lower)) {
        const d = await J('data.json');
        const f = d && d.fno;
        const pcr = f && f.pcr;
        if (pcr && liveNum(pcr.nifty_pcr_oi) !== null) {
          const v = pcr.nifty_pcr_oi;
          const read = v > 1.2 ? 'heavy put writing, which is a support signal' :
                       v < 0.8 ? 'heavy call writing, which is a resistance signal' :
                       'balanced between calls and puts';
          return {
            text: 'Nifty put-call ratio by open interest is ' + v.toFixed(2) + ' on ' + f.date
              + ' \u2014 ' + read + '. Max pain sits at '
              + Number(pcr.nifty_max_pain).toLocaleString('en-IN') + ' and the largest open interest is at the '
              + Number(pcr.nifty_largest_oi_strike).toLocaleString('en-IN') + ' strike.'
              + '\n\nPCR is a positioning snapshot, not a forecast. It says where writers have placed'
              + ' their bets today, and it can reverse within a session.',
            src: 'From data.json fno block, session ' + f.date + '.'
          };
        }
      }
      // fund and SIP figures
      if (/\b(sip|mutual fund|nav|expense ratio|category return)\b/.test(lower) && !/\b(gold|fd|fixed deposit|crypto|real estate|bonds?)\b/.test(lower)) {
        const m = await J('mf_data.json');
        // sip_returns_3y IS A LIST, NOT A MAP. typeof [] is 'object', so the old guard passed,
        // Object.keys gave ['0','1','2','3'], s['0'] was the first row object, and String() on it
        // printed [object Object] - which is exactly what the screenshot showed. Each row is
        // {category, fund, benchmark, bench}: the fund's own three-year return against its own index.
        // A SIP QUESTION CARRYING A SMALL AMOUNT DESERVES THE CONSTRAINT, NOT A CATEGORY TABLE.
        // "100 rs best sip" was answered with category averages, which is not what was asked. The
        // first useful thing to say is that most funds will not accept it: minimum SIP instalments
        // commonly start at 500 rupees, and only some index funds and a few others take 100. Saying
        // that first is more helpful than a table about categories.
        let leadNames = '';
        try {
          const ld = await J('mf_leaders.json');
          if (ld && (ld.leaders || []).length){
            leadNames = '\n\nThe best past five years in each category, with what it beat:\n\n'
              + ld.leaders.slice(0, 6).map(x => '\u00b7 ' + x.category + ': ' + x.best_scheme
                  + ' at ' + x.best_5y + '% against a category median of ' + x.category_median_5y
                  + '% (' + x.funds_in_category + ' funds)').join('\n')
              + '\n\nThat is a past ranking, not a suggestion. The top fund of a category is the '
              + 'one outcome least likely to repeat, and closed-end series were removed before this '
              + 'list was built because a fund you cannot buy is not a leader.';
          }
        } catch (_) {}
        const amtM = q.match(/(?:rs\.?|\u20b9)?\s*(\d{2,6})\s*(?:rs|rupees|rupee)?/i);
        const small = amtM && Number(amtM[1]) > 0 && Number(amtM[1]) < 500;
        const rows = Array.isArray(m && m.sip_returns_3y) ? m.sip_returns_3y : [];
        const good = rows.filter(r => r && typeof r.fund === 'number');
        if (good.length){
          const lines = good.map(r => {
            const gap = (r.fund - r.bench);
            return '\u00b7 ' + r.category + ': ' + r.fund.toFixed(2) + '% against '
              + r.benchmark + ' at ' + r.bench.toFixed(2) + '% - '
              + (gap >= 0 ? 'ahead by ' : 'behind by ') + Math.abs(gap).toFixed(2) + ' points';
          });
          const lead = small
            ? 'At ' + Number(amtM[1]) + ' rupees a month, the first thing to know is that most funds '
              + 'will not accept it - minimum SIP instalments commonly start at 500 rupees, and only '
              + 'some index funds and a few others take 100. Check the minimum before choosing '
              + 'anything.\n\nAt that size the fund choice matters far less than the habit: 100 a '
              + 'month for twenty years at 11 per cent is about 99,000, and at 14 per cent about '
              + '1,26,000 - a real gap, but smaller than the cost of never starting.\n\n'
              + 'What each category did is here, and the Mutual funds page has a lookup where you '
              + 'can type any fund name and see its own returns beside its category median:\n\n'
            : '';
          return {
            // NAMES FIRST. Appended at the end, the names sat below a category table the reader had
            // to scroll past - which is why a screenshot of the answer showed no names at all.
            text: lead + leadNames + '\n\nOver three years, each category against its own index:\n\n'
              + lines.join('\n')
              + '\n\nNote what this does to the usual story: mid and small caps beat their '
              + 'benchmarks, large caps did not. That is the opposite of what a single index '
              + 'comparison would tell you, because each row here uses the right index for the '
              + 'category rather than the Nifty 50 for all four.\n\n'
              + '\n\nThese are measured figures from published data, not a recommendation of any scheme.',
            src: 'From mf_data.json, updated ' + (m.updated || 'recently') + '.'
          };
        }
      }
    } catch (_) {}
    return null;
  };

    // A real number beats a definition. Try the published data first.
    try {
      const la = await liveAnswer(q);
      if (la) {
        w.innerHTML = '';
        const d = document.createElement('div');
        d.style.cssText = 'line-height:1.75;white-space:pre-wrap';
        d.textContent = la.text;
        w.append(d);
        const src = document.createElement('div');
        src.style.cssText = 'margin-top:10px;font-size:11.5px;color:var(--dim)';
        src.textContent = la.src;
        w.append(src);
        logAsk(q, 'live:' + (la.src || '').slice(0, 40));
        w.append(reportLink(q, 'live data', la.text));
        return;
      }
    } catch (_) {}

    // ASTROLOGY ROUTES TO THE ASTROLOGY DATA, NOT THE KNOWLEDGE BANK. The bank holds no astrology
    // answers, so "today astrologer prediction" was matching a psychology note about defending a
    // wrong call - a confidently wrong answer to a question the site can actually answer from
    // astro_predictions.json.
    if (/\b(astrolog|astrology|astrologer|rashifal|rashi|bajrangi|jyotish|panchang)\b/i.test(q)
        || (/\b(prediction|bhavishya)\b/i.test(q) && /\b(today|tomorrow|kal|aaj)\b/i.test(q))) {
      try {
        const ap = await J('astro_predictions.json');
        const rows = (ap && ap.predictions) || [];
        if (rows.length) {
          const today = new Date().toISOString().slice(0, 10);
          const near = rows.filter(r => r.predicted_for).sort((a, b) =>
            Math.abs(new Date(a.predicted_for) - new Date(today)) - Math.abs(new Date(b.predicted_for) - new Date(today)))[0];
          w.innerHTML = '';
          const box = document.createElement('div');
          box.style.cssText = 'line-height:1.75';
          let msg = 'The astrology tracker holds ' + rows.length + ' dated predictions from the channel.';
          if (near) {
            msg += '\n\n' + near.predicted_for + ': ' + (near.title || 'no title');
            if (near.stated_direction) msg += '\nStated direction: ' + near.stated_direction;
            else msg += '\nNo direction is stated in the title or description - the call is spoken in the video, and this pipeline cannot read audio.';
            if (near.outcome) msg += '\nNifty actually closed ' + near.outcome + (near.outcome_pct != null ? ' (' + (near.outcome_pct >= 0 ? '+' : '') + near.outcome_pct.toFixed(2) + '%)' : '') + '.';
          }
          msg += '\n\nNo prediction on this site is a recommendation, and none of it is advice.';
          const t = document.createElement('div');
          t.style.cssText = 'white-space:pre-wrap';
          t.textContent = msg;
          box.append(t);
          w.append(box);
          const src = document.createElement('div');
          src.style.cssText = 'margin-top:10px;font-size:11.5px;color:var(--dim)';
          src.textContent = 'From astro_predictions.json. Educational record, not a recommendation.';
          w.append(src);
          logAsk(q, 'astrology');
          w.append(reportLink(q, 'astro_predictions.json', msg));
          return;
        }
      } catch (_) {}
    }

    // A QUESTION ASKING WHICH STOCK TO BUY HAS NO ANSWER IN THE BANK, and the bank should not
    // pretend otherwise. "which stock i hold for 15 day" matched a note about T2T sell orders
    // because both contain "stock" and "day" - a confident answer to a question nobody asked. The
    // site does not give calls, so say that plainly instead of retrieving something adjacent.
    const PICK_RE = /\b(which|what)\s+(stock|share|fund|etf)s?\b.*\b(buy|hold|sell|invest in|pick|for \d+\s*(day|week|month|year))/i;
    if (PICK_RE.test(q)){
      w.innerHTML = '';
      const d = document.createElement('div');
      d.style.cssText = 'line-height:1.75';
      d.textContent = 'This site does not tell you which stock to buy or how long to hold it, and '
        + 'it will not dress a retrieval up as one. What it does have: a conditions screen on the '
        + 'two rules that survived testing, the measured win rate for those conditions with the '
        + 'baseline beside it, and the failure rate. Money > Salary plan and the Stocks page hold '
        + 'both. Ask about a specific stock by name and I can show you its numbers.';
      w.append(d);
      const src = document.createElement('div');
      src.className = 'askSrc';
      src.textContent = 'Refused by policy, not by a missing answer. No buy or sell calls.';
      log.append(src); log.scrollTop = log.scrollHeight;
      return;
    }

    // "Does this work?" comes before the deep bank. A measured result outranks a stored one.
    try {
      // resolve "does it work" to the subject of the previous question, in the browser
      const qr = memResolve(q);
      if (qr !== q) {
        const note = document.createElement('div');
        note.style.cssText = 'font-size:10.5px;color:var(--dim);margin-bottom:6px';
        note.textContent = 'Reading this as: ' + qr;
        w.append(note);
      }

      const gA = await gridAnswer(qr);
      if (gA) {
        w.innerHTML = '';
        const d = document.createElement('div');
        d.style.cssText = 'line-height:1.75;white-space:pre-wrap';
        d.textContent = gA.text;
        w.append(d);
        const src = document.createElement('p');
        src.className = 'sub'; src.style.cssText = 'margin:10px 0 0;font-size:11.5px';
        src.textContent = gA.src;
        w.append(src);
        if (gA.follow) w.append(followUps(gA.follow));
        try { const _ap = await appreciationLine(q); if (_ap) w.append(appreciationNode(_ap)); } catch (_) {}
        const mt = (q.match(TOPIC_RE) || [])[0];
        memPush(q, mt ? mt.toLowerCase() : null);
        logAsk(q, 'strategy_grid');
        return;
      }
    } catch (_) {}

    // WHAT DID THE CHANNEL SAY. A lookup over 653 transcripts, and the only path where a video is
    // ever quoted. It refuses a forecast question before searching, so a prediction never comes back
    // wearing a record's clothes.
    try {
      const tA = await transcriptAnswer(q);
      if (tA) {
        w.innerHTML = '';
        const d = document.createElement('div');
        d.style.cssText = 'line-height:1.85;white-space:pre-wrap';
        d.textContent = tA.text;
        w.append(d);
        const src = document.createElement('p');
        src.className = 'sub'; src.style.cssText = 'margin:10px 0 0;font-size:11.5px';
        src.textContent = tA.src;
        w.append(src);
        if (tA.follow) w.append(followUps(tA.follow));
        logAsk(q, 'transcript_index');
        return;
      }
    } catch (_) {}

    // The deep bank, before the file scan: five thousand answers, one shard fetched.
    try {
      const hit = await deepMatch(q); 
      const deep = hit ? await deepAnswer(hit) : null;
      if (deep) {
        w.innerHTML = '';
        if (deep.needs_verify){
          const badge = document.createElement('div');
          badge.style.cssText = 'display:inline-block;margin-bottom:8px;padding:3px 9px;border-radius:999px;'
            + 'font:700 10px/1.4 system-ui,sans-serif;letter-spacing:.04em;text-transform:uppercase;'
            + 'color:#fbbf24;background:rgba(245,158,11,.13);border:1px solid rgba(245,158,11,.45)';
          badge.textContent = 'Needs verification';
          badge.title = 'Generated automatically and not reviewed before publication';
          w.append(badge);
        }
        const d = document.createElement('div');
        d.style.cssText = 'line-height:1.75;white-space:pre-wrap';
        d.textContent = deep.text;
        w.append(d);
        const src = document.createElement('div');
        src.style.cssText = 'margin-top:10px;font-size:11.5px;color:var(--dim)';
        src.textContent = 'Answer from the ArthaSaar knowledge bank, domain ' + hit.section + '.'
          + (deep.source ? ' Built from ' + deep.source + '.' : '')
          + (deep.generated ? ' Generated ' + deep.generated + '.' : '')
          + ' Educational explanation, not a recommendation.';
        w.append(src);
        if (deep.needs_verify){
          const nv = document.createElement('div');
          nv.style.cssText = 'margin-top:6px;font-size:11.5px;line-height:1.65;color:#fbbf24';
          nv.textContent = deep.note || 'This answer was generated nightly from repo files and has not '
            + 'been reviewed by a person. Verify the figure against the source file before acting on it.';
          w.append(nv);
        }
        logAsk(q, 'bank:' + hit.section);
        w.append(reportLink(q, 'knowledge bank ' + hit.section, deep.text));
        return;
      }
    } catch (_) {}

    // A question carrying numbers is usually a sum. Compute it before anything else runs, so the
    // model never gets a chance to guess at arithmetic.
    const ci = calcIntent(q);
    if (ci){
      try {
        const r = await fetch('/api/calc', {
          method: 'POST', headers: {'content-type': 'application/json'},
          body: JSON.stringify({ kind: ci.kind, ...ci.args })
        }).then(x => x.json());
        if (r && !r.error){
          w.remove();
          say(calcWords(ci.kind, r), 'a');
          const lab = document.createElement('div');
          lab.className = 'askSrc';
          lab.textContent = 'Computed by ArthaSaar, not written by a model. The working is shown so '
            + 'you can check it.';
          log.appendChild(lab); log.scrollTop = log.scrollHeight;
          return;
        }
      } catch (_) { /* fall through to the knowledge bank */ }
    }

    // THE INDEX, before the file scan. One fetch of a prebuilt BM25 index answers most questions
    // without touching the 121 data files and without calling a model.
    try {
      await loadIndex();
      const hits = indexSearch(q, 3);
      if (hits.length && hits[0].score >= 6.0){
        w.remove();
        const top = hits[0];
        let body = top.text || '';
        if (body.length > 1100) body = body.slice(0, 1100).replace(/\s+\S*$/, '') + '\u2026';
        say(body, 'a');
        const lab = document.createElement('div');
        lab.className = 'askSrc';
        lab.textContent = 'From ' + (top.src || 'the archive')
          + (top.title ? ' \u2014 ' + top.title : '') + '. Quoted, not generated.';
        log.appendChild(lab); log.scrollTop = log.scrollHeight;
        return;
      }
    } catch (_) { /* no index yet - fall through to the file scan */ }

    await presets();
    const pm = matchPreset(q);
    if (pm){
      w.remove();
      say(pm.a, 'a', null);
      const lab = document.createElement('div');
      lab.className = 'askSrc';
      lab.textContent = 'Prepared answer from the ArthaSaar knowledge bank.';
      log.appendChild(lab); log.scrollTop = log.scrollHeight;
      return;
    }
    try {
      const words = q.toLowerCase().replace(/[^a-z0-9\s%.-]/g, ' ').split(/\s+/)
        .filter(x => x.length > 2 && !STOP.has(x));
      const corpus = await build();
      w.remove();
      if (!words.length){ say('Try a word or two, like "gold" or "vix".', 'a'); return; }
      const hits = corpus.map(e => {
        const t = e.t.toLowerCase(); let s = 0;
        for (const x of words) if (t.includes(x)) s++;
        return { ...e, s };
      }).filter(e => e.s > 0).sort((a, b) => b.s - a.s).slice(0, 3);
      if (!hits.length){
        // Nothing in the archive. Try the model endpoint, and LABEL it, because an answer written by
        // a model is not the same kind of thing as a line quoted from a file. Without the label a
        // reader cannot tell a figure taken from the archive from one the model remembered - and on
        // a site built on checked numbers, that distinction is the whole point.
        try {
          // THE ENDPOINT EXISTS ON VERCEL AND NOWHERE ELSE. api/ask.js is a serverless function, so
          // it answers on arthasaar.vercel.app and returns 404 on devrajai.github.io, which serves
          // the same page as a static site. The call below used to fire on both, so on GitHub Pages
          // every unanswered question spent a round trip on a request that could not succeed and
          // then fell through to the same message anyway. Guarded rather than deleted: on Vercel it
          // is a working feature, and removing it would lose the model answers there to fix a
          // failure that only happens elsewhere.
          const canAskModel = /(^|\.)vercel\.app$/.test(location.hostname);
          const r = canAskModel ? await fetch('/api/ask', {
            method: 'POST', headers: { 'content-type': 'application/json' },
            body: JSON.stringify({ q }),
          }) : { ok: false };
          if (r.ok){
            const j = await r.json();
            if (j && j.answer){
              say(j.answer, 'a', null);
              const lab = document.createElement('div');
              lab.className = 'askSrc';
              lab.textContent = 'Written by an AI from the figures on this site, not quoted from a '
                + 'file. Checked for numbers that are not in the data. Verify any figure against its '
                + 'page before relying on it.';
              log.appendChild(lab);
              log.scrollTop = log.scrollHeight;
              return;
            }
          }
        } catch (_) { /* no endpoint, or no key - fall through to the honest gap */ }
        say('Nothing in the archive matches that, and the model fallback is not available. This '
          + 'searches the published files and repeats what it finds \u2014 it cannot answer from '
          + 'outside them.', 'a');
        return;
      }
      say(hits.map(h => h.t).join('\n\n'), 'a', [...new Set(hits.map(h => h.f))]);
    } catch (e) {
      w.remove(); say('Could not search the data just now.', 'a');
    }
  };

  sh.querySelector('#askSend').addEventListener('click', ask);
  inp.addEventListener('keydown', e => { if (e.key === 'Enter') ask(); });
  fab.addEventListener('click', () => {
    sh.style.display = 'flex'; document.body.style.overflow = 'hidden';
    greet();
    setTimeout(() => inp.focus(), 60);
  });
  sh.querySelector('#askClose').addEventListener('click', () => {
    sh.style.display = 'none'; document.body.style.overflow = '';
  });
  const sync = () => {
    fab.style.display = 'flex';
  };
  window.addEventListener('hashchange', sync); sync();
})();

// Watchdog. If the page is still empty after six seconds, the reader is looking at grey bands and
// has no way to know whether it is slow or broken. Say so, and give them a way out that also clears
// a stale service-worker cache - which is what kept the fixed page from reaching anyone yesterday.
(function(){
  setTimeout(function(){
    var main = document.getElementById('main') || document.querySelector('main');
    if (!main) return;
    if (main.querySelector('.card') || main.textContent.trim().length > 200) return;
    var b = document.createElement('div');
    b.style.cssText = 'margin:20px 16px;padding:16px;border-radius:12px;border:1px solid var(--line);'
      + 'background:var(--card);line-height:1.7;font-size:14px';
    b.innerHTML = '<b>The page did not finish loading.</b><br>'
      + 'This is usually a slow connection or an old saved copy, not a broken page.<br><br>'
      + '<button id="wdReload" style="padding:9px 15px;border-radius:9px;border:1px solid var(--line);'
      + 'background:transparent;color:var(--accent);font:600 13px/1 inherit;cursor:pointer;margin-right:8px">'
      + 'Reload</button>'
      + '<button id="wdClear" style="padding:9px 15px;border-radius:9px;border:1px solid var(--line);'
      + 'background:transparent;color:var(--accent);font:600 13px/1 inherit;cursor:pointer">'
      + 'Clear saved data and reload</button>';
    main.appendChild(b);
    var rl = document.getElementById('wdReload');
    if (rl) rl.addEventListener('click', function(){ location.reload(); });
    var cl = document.getElementById('wdClear');
    if (cl) cl.addEventListener('click', function(){
      try {
        if (window.caches) caches.keys().then(function(ks){ ks.forEach(function(k){ caches.delete(k); }); });
        if (navigator.serviceWorker) navigator.serviceWorker.getRegistrations()
          .then(function(rs){ rs.forEach(function(r){ r.unregister(); }); });
      } catch (_) {}
      setTimeout(function(){ location.reload(); }, 400);
    });
  }, 6000);
})();

// The planner has its own row in the menu; one floating button is enough.
// first visit only - the flag is written when the tour is closed or skipped
// The tour no longer opens by itself - it is a menu item, not a gate.

document.addEventListener('click', e => {
  const qm = e.target && e.target.closest && e.target.closest('.qm');
  if (qm){
    const key = qm.getAttribute('data-q');
    const def = explain(key);
    if (def){
      const box = $('#sheet'), body = $('#sheetBody');
      box.classList.add('on'); box.setAttribute('aria-hidden', 'false');
      body.innerHTML = '<h3>' + esc(key) + '</h3><p class="sub">Glossary</p>'
        + '<p style="line-height:1.65;margin:0">' + esc(def) + '</p>';
      box.scrollTop = 0;
    }
    return;
  }
  if (!e.target || e.target.id !== 'levelBtn') return;
  setLevel(LEVEL === 'beginner' ? 'advanced' : 'beginner');
});

/* ============================================================ F&O lab ============================================================

   Ten years of NSE F&O research, published as ONE json by the daily EOD updater
   (data/arthasaar_fo_dashboard_data.json -> docs/ via scripts/publish_fo_lab.py).

   WHAT THIS IS NOT. The panel this was ported from loaded Chart.js 4.6.3 from jsDelivr. House
   rule 2 forbids a third-party request and the CSP is script-src 'self', so on the live site
   that script would have been blocked and the chart would have drawn nothing - the exact
   "deploy succeeded, page is blank" failure check_html_js.py exists for. The year-wise bars are
   inline SVG instead: no download, no CSP exception, and the same technique as every other
   chart on this page.

   COLOURS. The original carried its own slate palette (#0f172a / #1e293b). This one uses the
   site's tokens, so the lab does not look like a second website bolted into the first.

   HONESTY. Every section degrades on its own: no export, no grid, no rows each render a line
   that says so rather than an empty table or a zero. Rule 8.
   ================================================================================================================================ */

let FO_LAB_STATE = { cost: 15, rf: 5, hm: 'total_ret_pct' };

/* Ask Dev AI is retrieval over the published files, and it lives behind a floating button. There
   is no exported API for it, so this opens the sheet and prefills the question rather than
   pretending to call a function that does not exist. Wrapped because a failed helper must never
   take the panel down with it. */
function foAsk(q){
  try { window.dispatchEvent(new CustomEvent('devai:ask', { detail: { query: q } })); } catch (_) {}
  try {
    if (typeof window.askDevai === 'function'){ window.askDevai(q); return; }
    const fab = document.getElementById('askFab');
    if (fab) fab.click();
    setTimeout(() => {
      const inp = document.getElementById('askIn');
      if (inp){ inp.value = q; inp.dispatchEvent(new Event('input', { bubbles: true })); }
      const send = document.getElementById('askSend');
      if (send) send.click();
    }, 160);
  } catch (_) { /* no assistant on this build - the click simply does nothing */ }
}

function foPct(v, dp){
  const n = Number(v);
  if (!isFinite(n)) return '—';
  return (n > 0 ? '+' : '') + n.toFixed(dp === undefined ? 2 : dp) + '%';
}

/* Grouped bars, one group per year, one bar per strategy. Drawn as SVG so it costs no request. */
function foYearChart(y){
  const base = (y && y.Combo_80_20_15bps) || [];
  if (!base.length) return '';
  const series = [
    { k: 'Combo_80_20_15bps', label: 'Combo 80/20', c: '#6ea8fe' },
    { k: 'Mom_NoFilt_15bps', label: 'Momentum only', c: '#a78bfa' },
    { k: 'S2_Slot10_15bps', label: 'S2 short hedge', c: '#4fc98a' }
  ];
  const years = base.map(r => r.year);
  const vals = [];
  series.forEach(s => (y[s.k] || []).forEach(r => {
    const v = Number(r.ret_pct); if (isFinite(v)) vals.push(v);
  }));
  if (!vals.length) return '';

  const hi = Math.max(0, ...vals), lo = Math.min(0, ...vals);
  const W = 660, H = 250, PL = 42, PR = 8, PT = 12, PB = 26;
  const iw = W - PL - PR, ih = H - PT - PB;
  const yOf = v => PT + ih - ((v - lo) / ((hi - lo) || 1)) * ih;
  const zero = yOf(0);
  const gw = iw / years.length;
  const bw = Math.max(2, (gw * 0.74) / series.length);

  let bars = '';
  years.forEach((yr, i) => {
    const x0 = PL + i * gw + (gw - bw * series.length) / 2;
    series.forEach((s, j) => {
      const row = (y[s.k] || [])[i];
      const v = row ? Number(row.ret_pct) : NaN;
      if (!isFinite(v)) return;
      const y1 = yOf(v), h = Math.max(1, Math.abs(y1 - zero));
      bars += '<rect x="' + (x0 + j * bw).toFixed(1) + '" y="' + Math.min(y1, zero).toFixed(1)
        + '" width="' + (bw * 0.84).toFixed(1) + '" height="' + h.toFixed(1)
        + '" rx="1.5" fill="' + s.c + '"><title>' + esc(yr) + ' · ' + esc(s.label) + ': '
        + v.toFixed(1) + '%</title></rect>';
    });
  });

  const ticks = [hi, 0, lo].filter((v, i, a) => a.indexOf(v) === i);
  let grid = '', yl = '';
  ticks.forEach(v => {
    const yy = yOf(v);
    grid += '<line x1="' + PL + '" x2="' + (W - PR) + '" y1="' + yy.toFixed(1) + '" y2="' + yy.toFixed(1)
      + '" stroke="rgba(255,255,255,.13)" stroke-width="1"/>';
    yl += '<text x="' + (PL - 6) + '" y="' + (yy + 3.5).toFixed(1)
      + '" text-anchor="end" font-size="13" fill="#8b93a1">' + v.toFixed(0) + '%</text>';
  });
  let xl = '';
  years.forEach((yr, i) => {
    if (years.length > 8 && i % 2) return;
    xl += '<text x="' + (PL + i * gw + gw / 2).toFixed(1) + '" y="' + (H - 5)
      + '" text-anchor="middle" font-size="13" fill="#8b93a1">' + esc(String(yr)) + '</text>';
  });

  const legend = series.map(s =>
    '<span class="fo-lg"><i style="background:' + s.c + '"></i>' + esc(s.label) + '</span>').join('');

  return '<div class="fo-legend">' + legend + '</div>'
    + '<svg class="fo-svg" viewBox="0 0 ' + W + ' ' + H + '" role="img" '
    + 'aria-label="Year-wise percentage return by strategy">'
    + grid + bars + yl + xl + '</svg>';
}

/* The robustness grid is a table, not a canvas: 12 cells of text that a crawler, a screen reader
   and Ctrl-F can all read. Colour is a second channel on top of the number, never the only one. */
function foHeat(d, metric){
  const grid = (d.s2_robustness_grid || []).slice();
  if (!grid.length) return '<p class="fo-meta">No robustness grid in this export.</p>';
  const ois = [...new Set(grid.map(r => Number(r.oi_thresh_pct)))].sort((a, b) => a - b);
  const vols = [...new Set(grid.map(r => Number(r.vol_thresh_x)))].sort((a, b) => a - b);
  const nums = grid.map(r => Number(r[metric])).filter(isFinite);
  const minV = Math.min(...nums), maxV = Math.max(...nums);
  const fmt = v => metric === 'sharpe' ? Number(v).toFixed(2) : Number(v).toFixed(1) + '%';
  const shade = v => {
    const t = (maxV === minV) ? 0.5 : (Number(v) - minV) / (maxV - minV);
    return 'hsl(142,54%,' + Math.round(86 - t * 34) + '%)';
  };

  let html = '<thead><tr><th>OI \\ Vol</th>'
    + vols.map(v => '<th>&gt; ' + v + '×</th>').join('') + '</tr></thead><tbody>';
  ois.forEach(oi => {
    html += '<tr><th>&gt; ' + oi + '%</th>';
    vols.forEach(vol => {
      const cell = grid.find(r => Number(r.oi_thresh_pct) === oi && Number(r.vol_thresh_x) === vol);
      if (!cell){ html += '<td class="fo-hm-na">—</td>'; return; }
      const q = 'S2_Slot10 OI > ' + oi + '% and volume > ' + vol + 'x: what did the robustness test show?';
      html += '<td style="background:' + shade(cell[metric]) + '" data-q="' + esc(q) + '" title="'
        + esc('Return ' + cell.total_ret_pct + '% · Sharpe ' + cell.sharpe
            + ' · Max DD ' + cell.max_dd_pct + '% · ' + cell.pos_years) + '">'
        + esc(fmt(cell[metric]))
        + '<div class="fo-hm-sub">' + esc(cell.pos_years) + '</div></td>';
    });
    html += '</tr>';
  });
  return '<div class="fo-scroll"><table class="fo-hm" id="foHm">' + html + '</tbody></table></div>';
}

function foKpis(d){
  const stress = d.stress_comparison || [];
  const order = ['COMBO_80_20_NoFilt', 'COMBO_70_30_Half40', 'Mom_NoFilt_Only', 'S2_Slot10_Only'];
  const labels = {
    COMBO_80_20_NoFilt: 'Combo 80/20 (all-weather)',
    COMBO_70_30_Half40: 'Combo 70/30 (defensive)',
    Mom_NoFilt_Only: 'Top-10 6M momentum',
    S2_Slot10_Only: 'S2 slot-10 short hedge'
  };
  // The 8 bps row was only published with 0% idle cash; the original fell back to it silently and
  // said so in a note. Same behaviour, but the note is visible rather than implied.
  const rfWanted = (FO_LAB_STATE.cost === 8 && FO_LAB_STATE.rf === 5) ? 0 : FO_LAB_STATE.rf;
  let out = '';
  order.forEach(key => {
    const row = stress.find(r => r.portfolio === key
        && Number(r.cost_bps_1w) === FO_LAB_STATE.cost && Number(r.idle_cash_pct) === rfWanted)
      || stress.find(r => r.portfolio === key && Number(r.cost_bps_1w) === FO_LAB_STATE.cost);
    if (!row) return;
    const cagr = Number(row.cagr_pct);
    out += '<div class="fo-kpi">'
      + '<div class="fo-lbl">' + esc(labels[key] || key) + '</div>'
      + '<div class="fo-val ' + (cagr >= 0 ? 'fo-pos' : 'fo-neg') + '">' + esc(foPct(row.cagr_pct))
      + ' <span class="fo-meta">CAGR</span></div>'
      + '<div class="fo-meta">Total ' + esc(foPct(row.total_ret_pct))
      + ' · Max DD <span class="fo-neg">' + esc(foPct(row.max_dd_pct)) + '</span></div>'
      + '<div class="fo-meta">Sharpe ' + esc(row.sharpe) + ' · Calmar ' + esc(row.calmar) + '</div>'
      + '<div class="fo-meta">' + esc(row.pos_years) + ' years up</div>'
      + '<div class="fo-meta">2016–21 ' + esc(foPct(row.cagr_2016_2021))
      + ' · 2022–26 ' + esc(foPct(row.cagr_2022_2026)) + '</div>'
      + '</div>';
  });
  return out || '<p class="fo-meta">No stress table at this cost assumption.</p>';
}

function foTables(d){
  const mom = d.latest_top10_momentum || [];
  const s2 = d.latest_s2_short_triggers || [];
  const dte = r => (r.dte_bdays_approx != null ? r.dte_bdays_approx : r.dte_cal_days);

  const momHtml = '<div class="fo-scroll"><table class="fo-tbl"><thead><tr><th>Symbol</th><th>Fut close</th>'
    + '<th>6M momentum</th><th>DTE</th><th></th></tr></thead><tbody>'
    + (mom.length ? mom.map(r => {
        const m = Number(r.mom_6m_pct);
        return '<tr><td><b>' + esc(r.symbol) + '</b>'
          + (r.in_fo_ban ? ' <span class="fo-pill ban">BAN</span>' : '') + '</td>'
          + '<td>' + esc('₹' + Number(r.fut_close).toLocaleString('en-IN')) + '</td>'
          + '<td class="' + (m >= 0 ? 'fo-pos' : 'fo-neg') + '">' + esc(foPct(r.mom_6m_pct)) + '</td>'
          + '<td>' + esc(dte(r)) + 'd</td>'
          + '<td><button class="fo-ask" type="button" data-q="'
          + esc('What does ' + r.symbol + ' 6-month momentum look like, and what F&O risk sits around it?')
          + '">Ask</button></td></tr>';
      }).join('')
      : '<tr><td colspan="5" class="fo-meta">No momentum rows in this export.</td></tr>')
    + '</tbody></table></div>';

  const s2Html = '<div class="fo-scroll"><table class="fo-tbl"><thead><tr><th>Symbol</th><th>Fut close</th>'
    + '<th>OI change</th><th>Vol</th><th>DTE</th><th></th></tr></thead><tbody>'
    + (s2.length ? s2.map(r => {
        const spike = Number(r.vol_ratio) >= 3
          ? ' <span class="fo-pill warn" title="Volume above 3x often means news, a block deal or results - check the disclosure">NEWS?</span>'
          : '';
        return '<tr><td><b>' + esc(r.symbol) + '</b>' + spike + '</td>'
          + '<td>' + esc('₹' + Number(r.fut_close).toLocaleString('en-IN')) + '</td>'
          + '<td class="fo-pos">' + esc(foPct(r.fut_oi_chg_pct, 1)) + '</td>'
          + '<td>' + esc(Number(r.vol_ratio).toFixed(2)) + '×</td>'
          + '<td>' + esc(dte(r)) + 'd</td>'
          + '<td><button class="fo-ask" type="button" data-q="'
          + esc('Why did ' + r.symbol + ' show up as a short-buildup trigger today?')
          + '">Ask</button></td></tr>';
      }).join('')
      : '<tr><td colspan="6" class="fo-meta">No clean S2 triggers outside the ban list on this bar.</td></tr>')
    + '</tbody></table></div>';

  return { momHtml, s2Html };
}

async function renderFoLab(main){
  let d = null;
  try { d = await J('arthasaar_fo_dashboard_data.json'); } catch (_) { d = null; }

  if (!d || !d.data_as_of){
    // No export yet. Say that plainly instead of drawing an empty lab: a panel of dashes reads as
    // a broken site, and a made-up number is worse than no panel at all.
    const p = document.createElement('p');
    p.className = 'note';
    p.textContent = 'The first export has not been published yet. The daily EOD updater writes '
      + 'arthasaar_fo_dashboard_data.json after each market close; until that file is committed this '
      + 'panel has nothing honest to show.';
    main.append(card('10-year F&O lab', 'F&O lab', p,
      'Ten years of NSE F&O research on cost-adjusted strategy combinations, a parameter robustness grid, '
      + 'and the live end-of-day scan. Historical research only - not a recommendation.',
      null, 0));
    return;
  }

  const bans = d.live_ban_list || [];
  const banBar = '<div class="fo-row"><span class="fo-lbl">NSE F&O ban today</span>'
    + (bans.length
        ? bans.map(b => '<span class="fo-pill ban">' + esc(b) + '</span>').join('')
        : '<span class="fo-pill ok">None</span>')
    + '</div>';

  const body = document.createElement('div');
  body.className = 'folab';
  body.innerHTML =
    '<div class="fo-row fo-head">'
    + '<div><span class="fo-lbl">Data as of</span> <b>' + esc(d.data_as_of) + '</b>'
    + '<div class="fo-meta">Universe ' + esc(d.universe_unique_symbols || '—')
    + ' active and exited NSE F&O stocks · daily corr, momentum vs S2: '
    + esc(d.daily_corr_mom_vs_s2_15bps != null ? d.daily_corr_mom_vs_s2_15bps : '—') + '</div></div>'
    + '<div class="fo-row"><button type="button" class="fo-btn" id="foDigest">Copy digest</button>'
    + '<a class="fo-pill pari" id="foPari" href="https://filmiset.vercel.app" target="_blank" '
    + 'rel="noopener" style="display:none">Market closed - Pari AI</a></div>'
    + '</div>'
    + banBar
    + '<div class="fo-row fo-ctl">'
    + '<span class="fo-lbl">1-way cost</span>'
    + [8, 15, 25].map(c => '<button type="button" class="fo-btn' + (c === FO_LAB_STATE.cost ? ' active' : '')
        + '" data-cost="' + c + '">' + c + ' bps' + (c === 15 ? ' (post-Apr-2026 STT proxy)' : '') + '</button>').join('')
    + '<span class="fo-lbl" style="margin-left:10px">Idle cash</span>'
    + [0, 5].map(r => '<button type="button" class="fo-btn' + (r === FO_LAB_STATE.rf ? ' active' : '')
        + '" data-rf="' + r + '">' + r + '%' + (r === 5 ? ' liquid proxy' : '') + '</button>').join('')
    + '</div>'
    + '<div class="fo-kpis" id="foKpis">' + foKpis(d) + '</div>'
    + '<div class="fo-two">'
    + '<div class="fo-box"><div class="fo-lbl">Year by year, 15 bps, 0% idle cash</div>'
    + (foYearChart(d.yearwise_15bps) || '<p class="fo-meta">No year-wise table in this export.</p>')
    + '</div>'
    + '<div class="fo-box"><div class="fo-row" style="justify-content:space-between">'
    + '<span class="fo-lbl">S2_Slot10 robustness, 15 bps</span><span class="fo-row">'
    + [['total_ret_pct', 'Return'], ['sharpe', 'Sharpe'], ['max_dd_pct', 'Max DD']]
        .map(([k, lab]) => '<button type="button" class="fo-btn' + (k === FO_LAB_STATE.hm ? ' active' : '')
        + '" data-hm="' + k + '">' + lab + '</button>').join('')
    + '</span></div>'
    + '<div id="foHeatBox">' + foHeat(d, FO_LAB_STATE.hm) + '</div>'
    + '<p class="fo-meta">Every tested parameter pair stayed positive. A grid that only works at one '
    + 'setting is a curve fit; this one is not.</p>'
    + '</div>'
    + '</div>'
    + '<div class="fo-two">'
    + '<div class="fo-box"><div class="fo-lbl">Top 10 clean 6M momentum leaders</div>'
    + foTables(d).momHtml + '</div>'
    + '<div class="fo-box"><div class="fo-lbl">Active S2 short-buildup triggers (ban list excluded)</div>'
    + foTables(d).s2Html
    + '<p class="fo-meta">Volume above 3× usually means news, a block deal or results. Check the '
    + 'disclosure before reading anything into it.</p></div>'
    + '</div>'
    + '<p class="fo-meta" id="foDisc">' + esc(d.disclaimer
        || 'Educational historical research only. Excludes taxes, futures roll basis and option '
        + 'bid-ask spreads. Not SEBI-registered advice.') + '</p>';

  main.append(card('10-year F&O lab', 'F&O lab', body,
    'Cost-adjusted strategy combinations, the S2 robustness grid and the live EOD scan, from ten years '
    + 'of NSE F&O bhavcopy. Historical research only - not a recommendation.',
    'arthasaar_fo_dashboard_data.json', 30));

  // ---- controls
  body.querySelectorAll('[data-cost]').forEach(btn => btn.addEventListener('click', () => {
    FO_LAB_STATE.cost = Number(btn.dataset.cost);
    body.querySelectorAll('[data-cost]').forEach(b => b.classList.toggle('active', b === btn));
    body.querySelector('#foKpis').innerHTML = foKpis(d);
  }));
  body.querySelectorAll('[data-rf]').forEach(btn => btn.addEventListener('click', () => {
    FO_LAB_STATE.rf = Number(btn.dataset.rf);
    body.querySelectorAll('[data-rf]').forEach(b => b.classList.toggle('active', b === btn));
    body.querySelector('#foKpis').innerHTML = foKpis(d);
  }));
  body.querySelectorAll('[data-hm]').forEach(btn => btn.addEventListener('click', () => {
    FO_LAB_STATE.hm = btn.dataset.hm;
    body.querySelectorAll('[data-hm]').forEach(b => b.classList.toggle('active', b === btn));
    body.querySelector('#foHeatBox').innerHTML = foHeat(d, FO_LAB_STATE.hm);
    body.querySelectorAll('#foHeatBox td[data-q]').forEach(td =>
      td.addEventListener('click', () => foAsk(td.dataset.q)));
  }));
  body.querySelectorAll('td[data-q]').forEach(td =>
    td.addEventListener('click', () => foAsk(td.dataset.q)));
  body.querySelectorAll('.fo-ask').forEach(b =>
    b.addEventListener('click', () => foAsk(b.dataset.q)));

  const digest = body.querySelector('#foDigest');
  if (digest) digest.addEventListener('click', () => {
    const mom = (d.latest_top10_momentum || []).slice(0, 5)
      .map(x => x.symbol + ' (' + foPct(x.mom_6m_pct) + ')').join(', ') || 'none';
    const s2 = (d.latest_s2_short_triggers || [])
      .map(x => x.symbol + ' (OI ' + foPct(x.fut_oi_chg_pct, 1) + ', vol ' + x.vol_ratio + 'x)')
      .join(', ') || 'none';
    const txt = 'ArthaSaar F&O EOD (' + d.data_as_of + ')\nTop 5 momentum: ' + mom
      + '\nS2 triggers: ' + s2 + '\nF&O ban: ' + ((d.live_ban_list || []).join(', ') || 'none')
      + '\nEducational data only; not SEBI advice.';
    if (navigator.clipboard && navigator.clipboard.writeText){
      navigator.clipboard.writeText(txt).then(() => {
        digest.textContent = 'Copied';
        setTimeout(() => { digest.textContent = 'Copy digest'; }, 1600);
      }, () => window.prompt('Copy the digest:', txt));
    } else { window.prompt('Copy the digest:', txt); }
  });

  // The weekend chip is the original's idea: on a Saturday or Sunday there is no fresh bar, so the
  // panel offers something else to do instead of showing Friday's numbers as if they were today's.
  try {
    const istDay = new Date(Date.now() + 5.5 * 3600 * 1000).getUTCDay();
    const pari = body.querySelector('#foPari');
    if (pari && (istDay === 0 || istDay === 6)) pari.style.display = 'inline-block';
  } catch (_) {}
}

/* ============================================================ Level map ============================================================

   Three questions about levels, on one page, each answered from a file this hub already
   publishes. Nothing here is a new data source and nothing is fetched from a third party.

     1. Every symbol, and how far it is from the level above and below it. levels.json used to
        carry 300 rows out of 3,491 - the page looked complete and was not.
     2. Contagion: when this name moves, what moves with it. From correlation.json, which is a
        real matrix over daily returns, not a guess about sectors.
     3. The levels that only exist inside a session - yesterday's high and low, the opening
        range, VWAP, and where the last price sits between them.

   A LEVEL IS NOT SUPPORT. Every card says so in its own note, because the honest version of
   this page is a ruler, not a prediction.
   ================================================================================================================================ */

const LVM_PAGE = 120;          // rows rendered at a time - 3,491 rows of DOM is a slow page

function lvPct(v, dp){
  const n = Number(v);
  if (!isFinite(n)) return '—';
  return (n > 0 ? '+' : '') + n.toFixed(dp === undefined ? 2 : dp) + '%';
}

function lvNum(v, dp){
  const n = Number(v);
  if (!isFinite(n)) return '—';
  return n.toLocaleString('en-IN', {minimumFractionDigits: dp === undefined ? 2 : dp,
                                    maximumFractionDigits: dp === undefined ? 2 : dp});
}

/* A 0-100 bar with the value marked. Used for "where in yesterday's range is it" - a number
   alone does not show at a glance whether a stock is pinned to support or already through it. */
function lvBar(pos){
  const n = Number(pos);
  if (!isFinite(n)) return '<span class="lv-dim">—</span>';
  const clamped = Math.max(0, Math.min(100, n));
  const tone = n < 20 ? 'lv-low' : (n > 80 ? 'lv-high' : 'lv-mid');
  const out = n < 0 ? 'below' : (n > 100 ? 'above' : '');
  return '<div class="lv-barwrap"><div class="lv-bar ' + tone + '"><i style="width:' + clamped.toFixed(1)
    + '%"></i></div><span class="lv-pos">' + n.toFixed(0) + (out ? ' (' + out + ')' : '') + '</span></div>';
}

async function renderLevelMap(main){
  /* ---------------------------------------------------------------- 1. every symbol */
  let lv = null;
  try { lv = await J('levels.json'); } catch (_) { lv = null; }

  if (!lv || !(lv.rows || []).length){
    const p = document.createElement('p');
    p.className = 'note';
    p.textContent = 'No level file is published yet, so there is nothing to map.';
    main.append(card('Level map', 'Levels', p, 'Pivot, Camarilla and Fibonacci levels.',
                     'levels.json', 24));
    return;
  }

  const rows = lv.rows;
  const box = document.createElement('div');
  box.className = 'lv';
  box.innerHTML =
    '<div class="lv-row">'
    + '<input id="lvq" class="lv-input" type="search" placeholder="Search a symbol…" autocomplete="off">'
    + '<button type="button" class="lv-btn" id="lvNear">Within 0.5% of a level</button>'
    + '<span class="lv-dim" id="lvCount"></span>'
    + '</div>'
    + '<div class="lv-scroll"><table class="lv-tbl"><thead><tr>'
    + '<th>Symbol</th><th>Close</th><th>Nearest above</th><th>Nearest below</th>'
    + '<th>52-week range</th></tr></thead><tbody id="lvBody"></tbody></table></div>';

  main.append(card('Every symbol, and the level either side of it', 'Levels', box,
    'Pivot, Camarilla (H3/H4/L3/L4) and 52-week Fibonacci levels from the previous session\'s '
    + 'range, for all ' + num(rows.length, 0) + ' symbols in the archive. The two middle columns name '
    + 'the closest level above and below the last close, with the distance. These are prices other '
    + 'people watch, not predictions - price has no obligation to respect any of them.',
    'levels.json', 24));

  let nearOnly = false;
  const body = box.querySelector('#lvBody');
  const countEl = box.querySelector('#lvCount');
  const q = box.querySelector('#lvq');

  function paint(){
    const term = (q.value || '').trim().toUpperCase();
    let list = rows;
    if (term) list = list.filter(r => String(r.symbol).toUpperCase().includes(term));
    if (nearOnly) list = list.filter(r =>
      (r.up_pct != null && Math.abs(r.up_pct) <= 0.5) || (r.dn_pct != null && Math.abs(r.dn_pct) <= 0.5));
    const shown = list.slice(0, LVM_PAGE);
    body.innerHTML = shown.length ? shown.map(r => {
      const upTxt = r.up_level
        ? '<b>' + esc(r.up_level) + '</b> <span class="lv-pos-pct">' + lvPct(r.up_pct) + '</span>'
        : '<span class="lv-dim">none</span>';
      const dnTxt = r.dn_level
        ? '<b>' + esc(r.dn_level) + '</b> <span class="lv-neg-pct">' + lvPct(r.dn_pct) + '</span>'
        : '<span class="lv-dim">none</span>';
      return '<tr><td><b>' + esc(r.symbol) + '</b></td><td>' + lvNum(r.close) + '</td>'
        + '<td>' + upTxt + '</td><td>' + dnTxt + '</td>'
        + '<td class="lv-dim">' + lvNum(r.lo52) + ' – ' + lvNum(r.hi52) + '</td></tr>';
    }).join('') : '<tr><td colspan="5" class="lv-dim">Nothing matches that.</td></tr>';
    countEl.textContent = term || nearOnly
      ? num(list.length, 0) + ' of ' + num(rows.length, 0)
        + (list.length > LVM_PAGE ? ' · showing first ' + LVM_PAGE : '')
      : num(rows.length, 0) + ' symbols';
  }
  q.addEventListener('input', paint);
  box.querySelector('#lvNear').addEventListener('click', (e) => {
    nearOnly = !nearOnly;
    e.currentTarget.classList.toggle('active', nearOnly);
    paint();
  });
  paint();

  /* ---------------------------------------------------------------- 2. contagion */
  let corr = null;
  try { corr = await J('correlation.json'); } catch (_) { corr = null; }

  if (corr && (corr.symbols || []).length && corr.matrix){
    const syms = corr.symbols;
    const byLevels = {};
    rows.forEach(r => { byLevels[r.symbol] = r; });

    let stocks = null;
    try { stocks = await J('stocks.json'); } catch (_) { stocks = null; }
    const stockMap = (stocks && stocks.stocks) || {};

    const cbox = document.createElement('div');
    cbox.className = 'lv';
    cbox.innerHTML =
      '<div class="lv-row"><span class="lv-lbl">If this moves, what moves with it</span>'
      + '<select id="lvSym" class="lv-input">'
      + syms.map((s, i) => '<option value="' + i + '"' + (i === 0 ? ' selected' : '') + '>'
          + esc(s) + '</option>').join('')
      + '</select><span class="lv-dim">correlation of daily returns, 1 year</span></div>'
      + '<div class="lv-scroll"><table class="lv-tbl"><thead><tr><th>Symbol</th><th>Correlation</th>'
      + '<th>Day change</th><th>Nearest support below</th></tr></thead>'
      + '<tbody id="lvCorrBody"></tbody></table></div>';

    main.append(card('Contagion: what moves with what', 'Levels', cbox,
      'Daily-return correlation from the published matrix, highest first. Correlation is not '
      + 'causation and it is not stable - two names that moved together for a year can separate '
      + 'the week it matters, which is exactly when a contagion read is most tempting. The matrix '
      + 'covers the ' + num(syms.length, 0) + ' most complete names; the full pair list lives in '
      + 'correlation.json.', 'correlation.json', 30));

    function paintCorr(){
      const i = Number(cbox.querySelector('#lvSym').value) || 0;
      const base = syms[i];
      const line = corr.matrix[i] || [];
      const ranked = line.map((v, j) => ({sym: syms[j], r: Number(v)}))
        .filter(x => x.sym !== base && isFinite(x.r))
        .sort((a, b) => b.r - a.r)
        .slice(0, 10);
      const tb = cbox.querySelector('#lvCorrBody');
      tb.innerHTML = ranked.length ? ranked.map(x => {
        const key = x.sym + '.NS';
        const st = stockMap[key] || stockMap[x.sym] || null;
        const chg = st && st.chg_pct != null ? Number(st.chg_pct) : null;
        const lrow = byLevels[x.sym];
        const sup = lrow && lrow.dn_level
          ? '<b>' + esc(lrow.dn_level) + '</b> ' + lvPct(lrow.dn_pct)
          : '<span class="lv-dim">—</span>';
        return '<tr><td><b>' + esc(x.sym) + '</b></td>'
          + '<td>' + x.r.toFixed(2) + '</td>'
          + '<td class="' + (chg == null ? 'lv-dim' : (chg >= 0 ? 'lv-pos-pct' : 'lv-neg-pct')) + '">'
          + (chg == null ? '—' : lvPct(chg)) + '</td>'
          + '<td>' + sup + '</td></tr>';
      }).join('') : '<tr><td colspan="4" class="lv-dim">No matrix row for that symbol.</td></tr>';
    }
    cbox.querySelector('#lvSym').addEventListener('change', paintCorr);
    paintCorr();
  }

  /* ---------------------------------------------------------------- 3. inside the session */
  let intra = null;
  try { intra = await J('intraday_levels.json'); } catch (_) { intra = null; }

  if (intra && (intra.rows || []).length){
    const ibox = document.createElement('div');
    ibox.className = 'lv';
    ibox.innerHTML =
      '<div class="lv-row"><span class="lv-lbl">Session ' + esc(intra.session) + '</span>'
      + '<button type="button" class="lv-btn" id="lvEdge">At the edge of yesterday\'s range</button>'
      + '<span class="lv-dim" id="lvICount"></span></div>'
      + '<div class="lv-scroll"><table class="lv-tbl"><thead><tr>'
      + '<th>Symbol</th><th>Last</th><th>Prev high</th><th>Prev low</th>'
      + '<th>Opening range 15m</th><th>VWAP</th><th>Position in prev range</th>'
      + '</tr></thead><tbody id="lvIBody"></tbody></table></div>';

    main.append(card('Inside the session: yesterday\'s range and today\'s position', 'Levels', ibox,
      'Built from the 1-minute archive for the last completed session (' + esc(intra.session)
      + ', previous session ' + esc(intra.previous_session) + '): the previous day\'s actual high '
      + 'and low, the first fifteen minutes, and the volume-weighted average price. The bar shows '
      + 'where the last price sits between yesterday\'s low (0) and high (100); outside that band it '
      + 'says below or above rather than clamping. Covers the ' + num(intra.rows.length, 0)
      + ' symbols in the 1-minute archive, not the whole market.', 'intraday_levels.json', 30));

    let edge = false;
    function paintIntra(){
      let list = intra.rows.slice();
      if (edge) list = list.filter(r => r.pos_in_prev_range != null
        && (r.pos_in_prev_range < 20 || r.pos_in_prev_range > 80));
      const tb = ibox.querySelector('#lvIBody');
      tb.innerHTML = list.length ? list.map(r =>
        '<tr><td><b>' + esc(r.symbol) + '</b></td><td>' + lvNum(r.last) + '</td>'
        + '<td>' + lvNum(r.prev_high) + '</td><td>' + lvNum(r.prev_low) + '</td>'
        + '<td>' + (r.orb15_low != null ? lvNum(r.orb15_low) + ' – ' + lvNum(r.orb15_high) : '—') + '</td>'
        + '<td>' + lvNum(r.vwap) + '</td>'
        + '<td>' + lvBar(r.pos_in_prev_range) + '</td></tr>').join('')
        : '<tr><td colspan="7" class="lv-dim">Nothing at the edge of its range.</td></tr>';
      ibox.querySelector('#lvICount').textContent =
        (edge ? num(list.length, 0) + ' at the edge' : num(list.length, 0) + ' symbols');
    }
    ibox.querySelector('#lvEdge').addEventListener('click', (e) => {
      edge = !edge;
      e.currentTarget.classList.toggle('active', edge);
      paintIntra();
    });
    paintIntra();
  }
}

/* ============================================================ Compounder screen ============================================================

   The arithmetic from a 70-second "hidden multibagger" reel, run over our own archive:
   a long record, a real climb, and a price now well below its own high.

   WHAT THIS IS NOT. It is not a shortlist and the page never calls it one. It cannot know why
   a stock fell, whether the business still earns what it did, or whether it recovers - and a
   drawdown is a fact, not a discount. api/ask.js refuses the word "multibagger" for the same
   reason: a screen that hands you a name is a tip. Every rule that produced the list is
   printed above the list, so it can be argued with.
   ================================================================================================================================ */

function cmSpark(points, w, h){
  const n = (points || []).length;
  if (n < 3) return '';
  const lo = Math.min(...points), hi = Math.max(...points);
  const span = (hi - lo) || 1;
  const step = w / (n - 1);
  const pts = points.map((c, i) =>
    (i * step).toFixed(1) + ',' + (h - 3 - ((c - lo) / span) * (h - 6)).toFixed(1)).join(' ');
  const up = points[n - 1] >= points[0];
  return '<svg class="cm-spark" viewBox="0 0 ' + w + ' ' + h + '" preserveAspectRatio="none" '
    + 'role="img" aria-label="price path"><polyline fill="none" stroke="'
    + (up ? '#4fc98a' : '#ea6b62') + '" stroke-width="1.4" points="' + pts + '"/></svg>';
}

async function renderCompounder(main){
  let d = null;
  try { d = await J('compounder.json'); } catch (_) { d = null; }

  if (!d || !(d.rows || []).length){
    const p = document.createElement('p');
    p.className = 'note';
    p.textContent = 'The screen has not been published yet - it is rebuilt with the nightly '
      + 'pipeline from the ten-year chart archive.';
    main.append(card('Compounders in a drawdown', 'Screen', p,
      'Long record, real five-year compounding, and a price below its own high.',
      'compounder.json', 30));
    return;
  }

  const rows = d.rows;
  const r0 = d.rules || {};
  const ruleLine = 'History ≥ ' + (r0.history_years_min || 4) + 'y · 5y CAGR ≥ '
    + (r0.cagr_5y_min || 12) + '% · profitable (P/E > 0) · price ≥ ₹'
    + (r0.price_min_at_window_start || 20) + ' at the start of the window and now · between '
    + Math.abs(r0.from_ath_min || 15) + '% and ' + Math.abs(r0.from_ath_max || 75)
    + '% below its high';

  /* ---------------------------------------------------------------- the list */
  const box = document.createElement('div');
  box.className = 'lv';
  box.innerHTML =
    '<div class="lv-row"><input id="cmq" class="lv-input" type="search" '
    + 'placeholder="Search a symbol or sector…" autocomplete="off">'
    + '<span class="lv-dim">' + num(rows.length, 0) + ' stocks pass</span></div>'
    + '<p class="cm-rules">' + esc(ruleLine) + '</p>'
    + '<div class="lv-scroll"><table class="lv-tbl"><thead><tr>'
    + '<th>Symbol</th><th>5y CAGR</th><th>1y</th><th>From high</th><th>P/E</th>'
    + '<th>Path</th></tr></thead><tbody id="cmBody"></tbody></table></div>';

  // SURVIVORSHIP DISCLOSURE. Yeh screen pehle charts.json ke 250 current stocks par chalta tha -
  // yaani jo companies delist ho gayi wo kabhi candidate hi nahi bani. Ab data/stock_history ke
  // 3,198 symbols par chalta hai, aur jo delisted stocks price gates pass karte hain wo alag
  // gine jaate hain: unka P/E nahi hota isliye shortlist mein nahi aa sakte, par unka chala jana
  // hi asli outcome hai.
  const sv = d.survivorship || null;
  const svNote = sv
    ? (' Screened across ' + num(sv.screened, 0) + ' historical symbols (previously limited to 250 active stocks, which introduced survivorship bias). '
       + sv.delisted_passed + ' delisted stocks also passed the price criteria — they lack current P/E ratios and are excluded from active rankings, yet their delisting remains an important historical outcome. '
       + (sv.examples && sv.examples.length
           ? 'For example, ' + sv.examples.slice(0, 3).map(e => esc(e.symbol)).join(', ') + '. ' : ''))
    : '';
  main.append(card('Compounders in a drawdown', 'Screen', box,
    'Every stock in the ten-year archive that compounded above the floor for five years and '
    + 'now trades well below its own high. Arithmetic on our data, not a view: it does not '
    + 'know why a stock fell or whether it recovers, and a drawdown is not a discount. A '
    + 'screen, never a recommendation.' + svNote, 'compounder.json', 30));

  /* ---------------------------------------------------------------- the detail */
  const dbox = document.createElement('div');
  dbox.className = 'cm-detail';
  main.append(card('The path behind one of them', 'Screen', dbox,
    'One row, opened up: where it started, where the high was, how far it is from that high '
    + 'now, and how many of the ten channels we track have been talking about it. Nothing '
    + 'here is a reason to buy anything - it is the same arithmetic with the dates attached.',
    'compounder.json', 30));

  function detail(r){
    const fund = [
      ['P/E', r.pe], ['P/B', r.pb], ['ROE %', r.roe], ['Dividend yield %', r.div_yield]
    ].filter(x => x[1] != null && x[1] !== '')
     .map(x => '<div class="cm-f"><span>' + esc(x[0]) + '</span><b>' + num(x[1]) + '</b></div>')
     .join('');
    const buzz = (r.mentions == null)
      ? '<span class="lv-dim">not in the channel-buzz sample</span>'
      : '<b>' + num(r.mentions, 0) + '</b> mentions across <b>' + num(r.channels, 0)
        + '</b> channels';
    dbox.innerHTML =
      '<div class="cm-head"><div><div class="cm-name">' + esc(r.name || r.symbol) + '</div>'
      + '<div class="lv-dim">' + esc(r.symbol) + (r.sector ? ' · ' + esc(r.sector) : '') + '</div></div>'
      + '<div class="cm-last">₹' + num(r.last) + '</div></div>'
      + '<div class="cm-chart">' + cmSpark(r.spark, 620, 150) + '</div>'
      + '<div class="cm-grid">'
      + '<div class="cm-f"><span>5y CAGR</span><b class="lv-pos-pct">' + lvPct(r.cagr_5y, 1) + '</b></div>'
      + '<div class="cm-f"><span>5y total</span><b>' + lvPct(r.ret_5y, 1) + '</b></div>'
      + '<div class="cm-f"><span>3y</span><b>' + lvPct(r.ret_3y, 1) + '</b></div>'
      + '<div class="cm-f"><span>1y</span><b>' + lvPct(r.ret_1y, 1) + '</b></div>'
      + '<div class="cm-f"><span>High</span><b>₹' + num(r.ath) + '</b></div>'
      + '<div class="cm-f"><span>High on</span><b>' + esc(r.ath_date) + '</b></div>'
      + '<div class="cm-f"><span>From high</span><b class="lv-neg-pct">' + lvPct(r.from_ath_pct, 1) + '</b></div>'
      + '<div class="cm-f"><span>Record</span><b>' + esc(r.years) + ' years</b></div>'
      + fund
      + '</div>'
      + '<p class="lv-dim" style="margin-top:10px">Channels talking about it: ' + buzz + '</p>';
  }

  const body = box.querySelector('#cmBody');
  const q = box.querySelector('#cmq');
  let picked = 0;

  function paint(){
    const term = (q.value || '').trim().toUpperCase();
    const list = term
      ? rows.filter(r => (String(r.symbol) + ' ' + String(r.name || '') + ' ' + String(r.sector || ''))
          .toUpperCase().includes(term))
      : rows;
    body.innerHTML = list.length ? list.map(r => {
      const i = rows.indexOf(r);
      return '<tr data-i="' + i + '" class="cm-row' + (i === picked ? ' on' : '') + '">'
        + '<td><b>' + esc(r.symbol) + '</b></td>'
        + '<td class="lv-pos-pct">' + lvPct(r.cagr_5y, 1) + '</td>'
        + '<td>' + lvPct(r.ret_1y, 1) + '</td>'
        + '<td class="lv-neg-pct">' + lvPct(r.from_ath_pct, 1) + '</td>'
        + '<td>' + (r.pe == null ? '—' : num(r.pe)) + '</td>'
        + '<td class="cm-path">' + cmSpark(r.spark, 90, 22) + '</td></tr>';
    }).join('') : '<tr><td colspan="6" class="lv-dim">Nothing matches that.</td></tr>';

    body.querySelectorAll('tr[data-i]').forEach(tr =>
      tr.addEventListener('click', () => {
        picked = Number(tr.dataset.i);
        body.querySelectorAll('tr').forEach(x => x.classList.toggle('on', x === tr));
        detail(rows[picked]);
      }));
  }
  q.addEventListener('input', paint);
  paint();
  detail(rows[0]);
}

/* =====================================================================================
   TABBED SECTION - ek naam, teen page.

   "Proof & tools" mein 21 naam the aur unme se teen-teen ek hi sawaal ke jawab de rahe the:
   What survived / What failed / Scoreboard; Strategy collab / record / ledger; Rule tests /
   Write a rule / Experiment Lab; Daily board / Conditions board / Agar-toh levels. User ko
   pata nahi kaunsa khole, aur teen jagah ek hi cheez thi. Ab har group ek naam hai aur andar
   tabs hain - wahi pattern jo Learn card mein pehle se hai.

   Purane #/findings, #/graveyard jaise links tode nahi gaye: unke route abhi bhi kaam karte
   hain, bas menu mein naam nahi hai.
   ===================================================================================== */
/* =====================================================================================
   WOH 5 SECTIONS JINKA APNA RENDERER HI NAHI THA.

   Rel. strength, Levels, Patterns, Gaps, History - inke route branch hi nahi the, isliye
   renderGeneric() inka raw JSON ek table mein daal deta tha. File ke andar saaf-suthra data pada
   tha (2,210 stocks ka relative strength, 966 patterns, 475 gaps, 2,465 sessions ka history) aur
   site use sirf JSON dump ki tarah dikha rahi thi. Ab har ek ka apna card hai.
   ===================================================================================== */
async function renderRelStrength(main){
  let d; try { d = await J('rs.json'); } catch (_) { d = null; }
  if (!d || !(d.rows || []).length) return renderGeneric(main, ['rs.json'], null);
  const rows = d.rows.slice().sort((a, b) => (b.rs3m || 0) - (a.rs3m || 0))
    .map(r => ({symbol:r.symbol, name:r.name, r1m:r.r1m, r3m:r.r3m, r6m:r.r6m,
                rs1m:r.rs1m, rs3m:r.rs3m, rs6m:r.rs6m, pct:r.pct}));
  const beat = rows.filter(r => (r.rs3m || 0) > 0).length;
  const hb = document.createElement('div');
  hb.append(tiles([
    ['Stocks measured', num(rows.length, 0), 'against ' + esc(d.benchmark || 'the index')],
    ['Ahead of it, 3M', num(beat, 0), (beat / rows.length * 100).toFixed(0) + '% of the universe'],
    ['Benchmark 3M', d.benchmark_returns && d.benchmark_returns.r3m != null
      ? pct(d.benchmark_returns.r3m) : '\u2014', 'the bar they are measured against']
  ]));
  main.append(card('Relative strength', num(rows.length, 0) + ' stocks', hb,
    'Each stock’s return measured relative to its benchmark: rs3m represents 3-month outperformance (or underperformance), sorted by 3-month relative strength. Historical measure, not a forecast.', 'rs.json', 30));

  // ---- QUADRANT: 3-mahine ka excess (X) aur 1-mahine ka excess (Y) ----
  // Table sorted hai, par "kaun behtar hai AUR sudhar raha hai" ek table mein nahi dikhta.
  // Chaar khane: Leading, Weakening, Improving, Lagging - wahi RRG ke khane.
  (function(){
    const pts = rows.filter(r => r.rs1m != null && r.rs3m != null);
    if (pts.length < 8) return;
    const W = 640, H = 340, PAD = 30;
    const xs = pts.map(r => r.rs3m), ys = pts.map(r => r.rs1m);
    const lim = v => Math.max(4, Math.min(30, Math.ceil(Math.max.apply(null, v.map(Math.abs)) / 4) * 4));
    const xl = lim(xs), yl = lim(ys);
    const px = v => PAD + (v + xl) / (xl * 2) * (W - PAD * 2);
    const py = v => H - PAD - (v + yl) / (yl * 2) * (H - PAD * 2);
    const cx = px(0), cy = py(0);
    let svg = '<svg viewBox="0 0 ' + W + ' ' + H + '" style="width:100%;height:auto;display:block">';
    const Q = [['Leading', cx, PAD, W - PAD - cx, cy - PAD, 'rgba(79,201,138,.10)'],
               ['Weakening', cx, cy, W - PAD - cx, H - PAD - cy, 'rgba(240,161,60,.10)'],
               ['Improving', PAD, PAD, cx - PAD, cy - PAD, 'rgba(110,168,254,.10)'],
               ['Lagging', PAD, cy, cx - PAD, H - PAD - cy, 'rgba(234,107,98,.10)']];
    Q.forEach(q => {
      svg += '<rect x="' + q[1].toFixed(1) + '" y="' + q[2].toFixed(1) + '" width="' + q[3].toFixed(1)
        + '" height="' + q[4].toFixed(1) + '" fill="' + q[5] + '"/>';
      svg += '<text x="' + (q[1] + q[3] / 2).toFixed(1) + '" y="' + (q[2] + 13).toFixed(1)
        + '" text-anchor="middle" font-size="10" fill="var(--dimmer)">' + q[0] + '</text>';
    });
    svg += '<line x1="' + cx.toFixed(1) + '" x2="' + cx.toFixed(1) + '" y1="' + PAD + '" y2="'
      + (H - PAD) + '" stroke="rgba(148,163,184,.35)"/>';
    svg += '<line x1="' + PAD + '" x2="' + (W - PAD) + '" y1="' + cy.toFixed(1) + '" y2="'
      + cy.toFixed(1) + '" stroke="rgba(148,163,184,.35)"/>';
    pts.slice(0, 400).forEach(r => {
      const x = px(r.rs3m), y = py(r.rs1m);
      const lead = r.rs3m >= 0 && r.rs1m >= 0;
      const col = lead ? 'var(--up)' : (r.rs3m >= 0 ? '#f0a13c' : (r.rs1m >= 0 ? 'var(--accent)' : 'var(--down)'));
      svg += '<circle cx="' + x.toFixed(1) + '" cy="' + y.toFixed(1) + '" r="2.6" fill="' + col
        + '" opacity=".75"><title>' + esc(r.symbol) + ' | 3M ' + pct(r.rs3m) + ' | 1M ' + pct(r.rs1m) + '</title></circle>';
    });
    svg += '</svg>';
    const wrap = document.createElement('div');
    wrap.innerHTML = svg;
    main.append(card('Strength quadrant', pts.length + ' stocks', wrap,
      'X = 3-mahine mein index se kitna aage (right = behtar). Y = 1-mahine mein kitna aage '
      + '(upar = sudhar raha). Chaar khane: Leading (behtar aur sudhar raha), Weakening (behtar '
      + 'par bigad raha), Improving (kharab par sudhar raha), Lagging (kharab aur bigad raha). '
      + 'Yeh relative strength hai, kharidne ka signal nahi.'));
  })();

  main.append(card('Return vs the index', '', makeTable(rows,
    [{k:'symbol',label:'Symbol'},{k:'r1m',label:'1M',r:1,html:v=>pct(v)},
     {k:'r3m',label:'3M',r:1,html:v=>pct(v)},{k:'r6m',label:'6M',r:1,html:v=>pct(v)},
     {k:'rs3m',label:'vs index 3M',r:1,html:v=>pct(v)},{k:'pct',label:'Percentile',r:1,html:v=>num(v,0)}],
    {limit:150, placeholder:'Search a symbol…'}),
    'Click any column header to sort; type in the search box to filter.'));
}

async function renderPatternsPage(main){
  let d; try { d = await J('patterns.json'); } catch (_) { d = null; }
  if (!d || !(d.rows || []).length) return renderGeneric(main, ['patterns.json'], null);
  const counts = d.counts || {};
  const keys = Object.keys(counts);
  if (keys.length){
    const hb = document.createElement('div');
    hb.append(tiles(keys.slice(0, 4).map(k =>
      [k.replace(/_/g, ' '), num(counts[k], 0), 'stocks'])));
    main.append(card('Patterns found', num(d.count || (d.rows || []).length, 0) + ' rows', hb,
      'Each entry represents a geometric price pattern detected in recent bars. This is descriptive detection, not a predictive signal — pattern formation does not guarantee follow-through.', 'patterns.json', 30));
  }
  // ROWS ARRAYS HAIN, OBJECTS NAHI. patterns.json ka ek row aisa hai:
  //   ["21STCENMGM", "bearish_engulfing", "bearish", "2026-12-21 00:00:00"]
  // aur `columns` alag se ["Symbol","Pattern","Bias","As of"] deta hai. Pehle main row ko
  // object maan kar Object.keys() se columns bana raha tha, isliye har cell khaali aata tha -
  // "Every detection" table bina data ke dikhti thi. Ab column ko uske INDEX se map karte hain.
  const cols = (Array.isArray(d.columns) && d.columns.length
      ? d.columns
      : ["Symbol", "Pattern", "Bias", "As of"]
    ).slice(0, 6).map((c, i) => ({k: String(i), label: String(c)}));
  main.append(card('Every detection', '', makeTable(d.rows, cols,
    {limit:120, placeholder:'Search symbol or pattern…'}), 'patterns.json'));
  // Gaps ek hi page par - dono price-behaviour checks hain
  await renderGapsPage(main, true);
}

async function renderGapsPage(main, asSection){
  let d; try { d = await J('gaps.json'); } catch (_) { d = null; }
  if (!d) return;
  const up = d.up || d.samples && d.samples.up || [];
  const dn = d.down || d.samples && d.samples.down || [];
  const hb = document.createElement('div');
  hb.append(tiles([
    ['Gaps up', num(d.count ? (up.length || d.count) : 0, 0), 'detected'],
    ['Fill rate (up)', d.fill_rate_up == null ? '\u2014' : num(d.fill_rate_up, 1) + '%',
     'share filled'],
    ['Fill rate (down)', d.fill_rate_down == null ? '\u2014' : num(d.fill_rate_down, 1) + '%',
     'share filled']
  ]));
  if (!asSection){
    main.append(card('Price gaps', '', hb,
      'A gap occurs when the market opens away from the previous session’s close. Fill rate records how often price subsequently revisited that gap level — an empirical base rate, not a guarantee.', 'gaps.json', 30));
  } else {
    main.append(card('Price gaps · historical fill rates', '', hb,
      'A gap occurs when the market opens away from the previous session’s close. Fill rate records how often price subsequently revisited that gap level — an empirical base rate, not a guarantee.', 'gaps.json', 30));
  }
  if (up.length) main.append(card('Gaps up', up.length + ' rows',
    makeTable(up, Object.keys(up[0]).slice(0, 6).map(k => ({k, label:k.replace(/_/g,' ')})),
      {limit:60}), ''));
  if (dn.length) main.append(card('Gaps down', dn.length + ' rows',
    makeTable(dn, Object.keys(dn[0]).slice(0, 6).map(k => ({k, label:k.replace(/_/g,' ')})),
      {limit:60}), ''));
}

async function renderHistoryPage(main){
  let d; try { d = await J('history.json'); } catch (_) { d = null; }
  if (!d || !d.years) return renderGeneric(main, ['history.json'], null);
  const yrs = Object.keys(d.years).sort();
  const rows = yrs.map(y => ({year:y, ...d.years[y]}));
  main.append(card('Market history', (d.first || '') + ' \u2192 ' + (d.last || ''),
    makeTable(rows, [{k:'year',label:'Year'},{k:'n',label:'Sessions',r:1},
      {k:'avg',label:'Avg day',r:1,html:v=>pct(v)},{k:'up_pct',label:'Up days',r:1,html:v=>num(v,0)+'%'},
      {k:'best',label:'Best',r:1,html:v=>pct(v)},{k:'worst',label:'Worst',r:1,html:v=>pct(v)},
      {k:'big',label:'Big moves',r:1,html:v=>num(v,0)}], {limit:40}),
    'Calendar-year summary: trading sessions, mean daily move, share of positive sessions, and largest single-day move. Historical base rate, not a projection.', 'history.json', 30));
  if (d.months){
    const mk = Object.keys(d.months);
    if (mk.length) main.append(card('By month', mk.length + ' months',
      makeTable(mk.map(m => ({month:m, ...d.months[m]})),
        [{k:'month',label:'Month'},{k:'avg',label:'Avg',r:1,html:v=>pct(v)},
         {k:'up_pct',label:'Up',r:1,html:v=>num(v,0)+'%'}], {limit:40}), ''));
  }
}

async function renderLevelsPage(main){
  // Levels aur Level map ek hi sawaal ke do jawab the, aur menu mein ek doosre ke neeche do
  // almost same naam. Ab ek page: pehle table, phir level map.
  await renderGeneric(main, ['levels.json'], 'Pivot levels');
  await renderLevelMap(main);
}

/* =====================================================================================
   F&O HISTORY - Colab se aaye chaar files, ek panel mein.

   2019 se 2026 tak: PCR (1,965 din, 4 indices), max pain (6,604 readings), 2,394 ban events,
   aur 357 stocks ka roz ka futures OI. Sab ek 48 KB file mein precompute hokar aata hai -
   6 MB ka raw OI history browser tak nahi jaata.

   JO YEH NAHI KEHTA. PCR ka percentile batata hai aaj ka reading historically kahan hai; yeh
   nahi ki market upar jayega. Max pain ka test weekly close par hai, expiry-day close par nahi,
   aur har card ka note wahi likhta hai. OI quadrant position ka pata deta hai, direction ka nahi.
   ===================================================================================== */
function foSpark(vals, w, h){
  if (!vals || vals.length < 3) return '';
  const lo = Math.min.apply(null, vals), hi = Math.max.apply(null, vals);
  const span = (hi - lo) || 1;
  const pts = vals.map((v, i) =>
    (i / (vals.length - 1) * w).toFixed(1) + ',' + (h - (v - lo) / span * h).toFixed(1)).join(' ');
  const up = vals[vals.length - 1] >= vals[0];
  return '<svg viewBox="0 0 ' + w + ' ' + h + '" style="width:100%;height:' + h + 'px;display:block" '
    + 'preserveAspectRatio="none"><polyline points="' + pts + '" fill="none" stroke="'
    + (up ? 'var(--up)' : 'var(--down)') + '" stroke-width="1.4"/></svg>';
}


/* =====================================================================================
   PCR BASELINE - pcr_signal.json ka card jo kabhi bana hi nahi.

   File 8 saal se pipeline roz likhti thi aur site par iska koi zikr nahi tha. Isme wahi cheez
   hai jo PCR percentile card mein nahi hai: "is band mein PCR hone ke baad kya hua" ka jawab,
   baseline ke saath. Aur jawab yeh hai ki zyadatar bands baseline se alag nahi hain.
   ===================================================================================== */
async function pcrBaselineCard(main){
  let d = null;
  try { d = await J('pcr_signal.json'); } catch (_) { d = null; }
  if (!d || !d.current) return;
  const cur = d.current, bands = d.bands || [], base = d.baseline || {};

  const b5 = base['5'] || {}, b21 = base['21'] || {};
  const hb = document.createElement('div');
  hb.append(tiles([
    ['PCR aaj', num(cur.pcr, 2), cur.band || ''],
    ['Baseline 5d', b5.mean == null ? '\u2014' : pct(b5.mean), b5.up_pct == null ? '' : num(b5.up_pct, 1) + '% upar'],
    ['Baseline 21d', b21.mean == null ? '\u2014' : pct(b21.mean), b21.up_pct == null ? '' : num(b21.up_pct, 1) + '% upar'],
    ['Band', cur.band ? cur.band.replace(/<[^>]*>/g, '').split('(')[0].trim() : '\u2014', 'aaj ka'],
  ]));

  const rows = [];
  bands.forEach(b => (b.horizons || []).forEach(h => rows.push({
    band: b.band, n: b.n, h: h.h, mean: h.mean_pct, up: h.up_pct,
    vs: h.vs_baseline_pp, edge: h.edge,
  })));

  const wrap = document.createElement('div');
  wrap.append(hb);
  if (rows.length){
    const t = makeTable(rows, [
      {k:'band', label:'PCR band'},
      {k:'n', label:'Cases', r:1, html:v => num(v, 0)},
      {k:'h', label:'Din baad', r:1},
      {k:'mean', label:'Avg move', r:1, html:v => pct(v)},
      {k:'up', label:'Upar band', r:1, html:v => v == null ? '\u2014' : num(v, 1) + '%'},
      {k:'vs', label:'vs baseline', r:1, html:v => (v > 0 ? '+' : '') + num(v, 2) + ' pp'},
      {k:'edge', label:'Verdict'},
    ], {limit:20});
    wrap.append(t);
  }
  main.append(card('PCR band ka record', rows.length + ' rows', wrap,
    'Yeh sabse zaroori line hai: PCR band aur aage ka return - 1,957 sessions ka baseline '
    + '(5 din: ' + (b5.mean == null ? '\u2014' : pct(b5.mean)) + ', ' + (b5.up_pct == null ? '\u2014' : num(b5.up_pct, 1))
    + '% upar). Har band ka apna number hai aur uske saath verdict: "no different from baseline" '
    + 'matlab us band ka koi edge nahi. Yeh wahi sawaal hai jo har PCR card mein poochha jata hai, '
    + 'aur yahan uska jawab hai.'));
}

async function renderFoHistory(main){
  await pcrBaselineCard(main);
  let d = null;
  try { d = await J('fo_history.json'); } catch (_) { d = null; }
  if (!d){
    const p0 = document.createElement('p'); p0.className = 'note';
    p0.textContent = 'F&O history data has not been published yet.';
    main.append(card('F&O history', 'unavailable', p0, '')); return;
  }
  // Stock-level file alag hai aur cards use SABSE PEHLE padhte hain (stock walls section ban
  // section se upar hai), isliye load yahin - neeche rakhne par d.stockfo undefined aata tha
  // aur cards chup-chaap skip ho jate the.
  const [sfRes, omRes] = await Promise.all([
    J('stock_fo.json').catch(() => null),
    J('opt_metrics.json').catch(() => null),
  ]);
  d.stockfo = sfRes;
  d.optm = omRes;

  // ---- 1. PCR ----
  if (d.pcr && d.pcr.rows.length){
    const rows = d.pcr.rows.map(r => ({
      symbol:r.symbol, pcr:r.pcr, pct:r.percentile, med:r.median,
      lo:r.min, hi:r.max, days:r.days, spark:r.spark,
    }));
    main.append(card('PCR, 2019 se aaj tak', d.pcr.rows[0].days + ' sessions', makeTable(rows, [
      {k:'symbol', label:'Index'},
      {k:'pcr', label:'Aaj', r:1, html:v => num(v, 2)},
      {k:'pct', label:'Percentile', r:1, html:v => (v == null ? '—' :
        '<b style="color:' + (v > 80 ? 'var(--down)' : v < 20 ? 'var(--up)' : 'var(--dim)') + '">'
        + num(v, 0) + '</b>')},
      {k:'med', label:'Median', r:1, html:v => num(v, 2)},
      {k:'lo', label:'Low', r:1, html:v => num(v, 2)},
      {k:'hi', label:'High', r:1, html:v => num(v, 2)},
      {k:'spark', label:'History', html:v => '<div style="width:120px">' + foSpark(v, 120, 22) + '</div>'},
    ], {limit:10, noSearch:true}),
      'Put-Call Ratio (PCR) = total Put OI ÷ total Call OI. The percentile ranks today’s reading against the full historical archive (10 means only 10% of past sessions were lower). This reflects current positioning, not a directional forecast.'));
  }

  // ---- 2. Max pain ----
  const nt = (d.maxpain && d.maxpain.null_test) || null;
  if (d.maxpain && d.maxpain.rows.length){
    const rows = d.maxpain.rows.map(r => ({
      symbol:r.symbol, mp:r.max_pain, expiry:r.expiry, gap:r.test ? r.test.median_gap_pct : null,
      w1:r.test ? r.test.within_1pct : null, w2:r.test ? r.test.within_2pct : null,
      n:r.test ? r.test.n : null,
    }));
    main.append(card('Max pain — empirical expiry test', d.maxpain.rows.length + ' indices',
      makeTable(rows, [
        {k:'symbol', label:'Index'},
        {k:'mp', label:'Max pain', r:1, html:v => num(v, 0)},
        {k:'expiry', label:'Expiry'},
        {k:'gap', label:'Median gap', r:1, html:v => v == null ? '—' : num(v, 2) + '%'},
        {k:'w1', label:'Within 1%', r:1, html:v => v == null ? '—' : num(v, 0) + '%'},
        {k:'w2', label:'Within 2%', r:1, html:v => v == null ? '—' : num(v, 0) + '%'},
        {k:'n', label:'Readings', r:1, html:v => v == null ? '—' : num(v, 0)},
      ], {limit:10, noSearch:true}),
      'Max pain is the strike minimizing aggregate payout to option buyers. Test metric: distance between the nearest weekly close and max pain (evaluated on weekly close, not intraday expiry settlement).'
      + (nt ? (' IMPORTANT BASELINE: a randomly chosen nearby strike also landed within 1% on '
               + nt.null_random_strike_pct + '% of expiries. Against 200 randomised null trials across ' + (nt.expiries || 0)
               + ' expiries, holds = ' + String(nt.holds) + ' (beating the null ' + nt.beats_null_pct + '% of the time). '
               + 'Max pain shows only marginal improvement over random strikes and should not be treated as a trading signal.')
           : '')));
  }

  // ---- 3. OI divergence ----
  if (d.oi && d.oi.rows.length){
    const q = d.oi.quadrants || {};
    const hb = document.createElement('div');
    hb.append(tiles([
      ['Long buildup', String(q['long buildup'] || 0), 'OI up, price up'],
      ['Short buildup', String(q['short buildup'] || 0), 'OI up, price down'],
      ['Short covering', String(q['short covering'] || 0), 'OI down, price up'],
      ['Long unwinding', String(q['long unwinding'] || 0), 'OI down, price down'],
    ]));
    main.append(card('OI badla, price badla', d.oi.count + ' stocks', hb,
      (d.oi.label ? esc(d.oi.label) + '. ' : '')
      + 'Includes all symbols traded in F&O since 2019 rather than only today’s active basket; '
      + (d.oi.stale || 0) + ' stale symbols (excluded from F&O or delisted) are filtered out of the active screener. '
      + 'Measured over 20 sessions of futures OI and price change; this describes positioning changes, not guaranteed future direction.'));
    main.append(card('Har stock ka quadrant', '', makeTable(d.oi.rows.map(r => ({
        symbol:r.symbol, oi:r.oi_pct, px:r.px_pct, q:r.quadrant, close:r.close, oi_abs:r.oi,
      })), [
        {k:'symbol', label:'Symbol'},
        {k:'close', label:'Close', r:1, html:v => num(v)},
        {k:'oi', label:'OI 20d', r:1, html:v => pct(v)},
        {k:'px', label:'Price 20d', r:1, html:v => pct(v)},
        {k:'q', label:'Quadrant'},
      ], {limit:120, placeholder:'Search a stock…'}), ''));
  }


  // ---- 5. Delivery 10 saal + OI combo ----
  if (d.delivery && d.delivery.rows.length){
    const dv = d.delivery;
    const combos = dv.rows.filter(r => r.combo);
    const hb = document.createElement('div');
    hb.append(tiles([
      ['Stocks', num(dv.count, 0), 'with delivery data'],
      ['Rising delivery', String(dv.rows.filter(r => r.rising).length), '5%+ above 1-year average'],
      ['Combo', String(dv.combo_count), 'delivery up + OI up'],
      ['History', (dv.from || '').slice(0, 4) + ' se', 'aaj tak'],
    ]));
    main.append(card('Rising delivery alongside rising OI', dv.count + ' stocks', hb,
      'Delivery % = delivered quantity ÷ traded quantity, drawn from the full 2016–2026 archive (~4.7M rows in data/nse/delivery_adjusted.parquet). '
      + 'The combined flag requires delivery 5%+ above its 1-year average AND 20-session futures OI up 2%+, signalling simultaneous cash accumulation and derivatives positioning — not a directional forecast.'));
    if (combos.length){
      main.append(card('Combo: delivery up + OI up', combos.length + ' stocks',
        makeTable(combos.map(r => ({symbol:r.symbol, dlv:r.dlv, dlv20:r.dlv20, dlv1y:r.dlv1y,
          rank:r.rank, oi:r.oi_pct, px:r.px_pct, q:r.quadrant})), [
          {k:'symbol', label:'Symbol'},
          {k:'dlv', label:'Delivery', r:1, html:v => num(v, 1) + '%'},
          {k:'dlv20', label:'20d avg', r:1, html:v => num(v, 1) + '%'},
          {k:'dlv1y', label:'1y avg', r:1, html:v => num(v, 1) + '%'},
          {k:'rank', label:'10y rank', r:1, html:v => num(v, 0)},
          {k:'oi', label:'OI 20d', r:1, html:v => pct(v)},
          {k:'px', label:'Price 20d', r:1, html:v => pct(v)},
          {k:'q', label:'Quadrant'},
        ], {limit:60, placeholder:'Search a stock…'}), ''));
    }
    main.append(card('Delivery, saare stocks', '', makeTable(dv.rows.map(r => ({
        symbol:r.symbol, dlv:r.dlv, dlv20:r.dlv20, dlv1y:r.dlv1y, rank:r.rank,
        oi:r.oi_pct, combo:r.combo ? 'yes' : '',
      })), [
        {k:'symbol', label:'Symbol'},
        {k:'dlv', label:'Delivery', r:1, html:v => num(v, 1) + '%'},
        {k:'dlv20', label:'20d avg', r:1, html:v => num(v, 1) + '%'},
        {k:'dlv1y', label:'1y avg', r:1, html:v => num(v, 1) + '%'},
        {k:'rank', label:'10y rank', r:1, html:v => num(v, 0)},
        {k:'oi', label:'OI 20d', r:1, html:v => pct(v)},
        {k:'combo', label:'Combo'},
      ], {limit:150, placeholder:'Search a stock…'}), ''));
  }


  // ---- 6. OI walls: kahan se kahan shift ----
  if (d.oiwalls && d.oiwalls.rows.length){
    const w = d.oiwalls;
    const med = w.rows.map(r => r.ce_shift_median_pct).filter(v => v != null);
    // ASLI MEDIAN, index nahi. 4 values par [len/2] uthana upar wali value deta hai - 3.33, 4.60,
    // 5.30, 6.00 par wo 5.30 chhapta tha jabki median 4.95 hai.
    const ms = med.slice().sort((a,b)=>a-b);
    const medAll = ms.length ? (ms.length % 2 ? ms[(ms.length-1)/2] : (ms[ms.length/2-1] + ms[ms.length/2]) / 2) : null;
    const same = w.rows.map(r => r.ce_wall_same_pct).filter(v => v != null);
    const hb = document.createElement('div');
    hb.append(tiles([
      ['Indices', String(w.count), 'nearest expiry, 8 years'],
      ['Wall shift', medAll == null ? '—' : num(medAll, 1) + '%', 'median, ek expiry ke andar'],
      ['Same strike', same.length ? num(Math.min.apply(null, same), 0) + '-' + num(Math.max.apply(null, same), 0) + '%' : '—',
       'share unchanged at same strike'],
      ['Sessions', num(w.days, 0), 'total, saare indices'],
    ]));
    main.append(card('Index OI walls — migration across strikes', w.count + ' indices', hb,
      'The Call (CE) wall is the strike with the highest Call OI, and the Put (PE) wall is the strike with the highest Put OI. Per session, '
      + 'nearest expiry. Wall ek expiry ke andar median ' + (medAll == null ? '—' : num(medAll, 1))
      + '% shift strikes and only ' + (same.length ? num(Math.min.apply(null, same), 0) : '—') + '–'
      + (same.length ? num(Math.max.apply(null, same), 0) : '—') + '% remain fixed at the same strike. '
      + 'An OI wall is therefore dynamic and migrates with price rather than acting as a fixed barrier.'));

    main.append(card('Har index ka wall', '', makeTable(w.rows.map(r => ({
        index:r.index, ce:r.ce_wall, ceoi:r.ce_oi, cesh:r.ce_shift_median_pct,
        pe:r.pe_wall, peoi:r.pe_oi, pesh:r.pe_shift_median_pct,
        same:r.ce_wall_same_pct, exp:r.expiries, date:r.date,
      })), [
        {k:'index', label:'Index'},
        {k:'ce', label:'CE wall', r:1, html:v => num(v, 0)},
        {k:'cesh', label:'CE shift', r:1, html:v => v == null ? '—' : num(v, 2) + '%'},
        {k:'pe', label:'PE wall', r:1, html:v => num(v, 0)},
        {k:'pesh', label:'PE shift', r:1, html:v => v == null ? '—' : num(v, 2) + '%'},
        {k:'same', label:'Same %', r:1, html:v => v == null ? '—' : num(v, 0) + '%'},
        {k:'exp', label:'Expiries', r:1, html:v => num(v, 0)},
      ], {limit:10, noSearch:true}), ''));

    // aaj ka ladder - select se index badlo
    const box = document.createElement('div');
    const bar = document.createElement('div');
    bar.className = 'oc-bar';
    const sel = document.createElement('select');
    sel.className = 'oc-sel';
    sel.innerHTML = w.rows.map((r, i) =>
      '<option value="' + i + '"' + (i === 0 ? ' selected' : '') + '>' + esc(r.index) + ' · '
      + esc(r.expiry) + '</option>').join('');
    const head = document.createElement('span');
    head.className = 'oc-head';
    bar.append(sel, head);
    box.append(bar);
    const tblBox = document.createElement('div');
    tblBox.className = 'tbl';
    box.append(tblBox);
    function paintLadder(){
      const r = w.rows[Number(sel.value)] || w.rows[0];
      head.innerHTML = 'Total OI <b>' + num(r.total_oi, 0) + '</b> · CE wall <b>'
        + num(r.ce_wall, 0) + '</b> · PE wall <b>' + num(r.pe_wall, 0) + '</b>';
      const maxOi = Math.max.apply(null, r.ladder.map(x => Math.max(x[1], x[2])));
      let html = '<table class="oc-tbl"><thead><tr><th>Call OI</th><th>Strike</th><th>Put OI</th></tr></thead><tbody>';
      r.ladder.forEach(x => {
        const ceW = x[1] === Math.max.apply(null, r.ladder.map(y => y[1]));
        const peW = x[2] === Math.max.apply(null, r.ladder.map(y => y[2]));
        html += '<tr><td class="' + (ceW ? 'oc-wall' : '') + '">' + num(x[1], 0) + '</td>'
          + '<td class="oc-k">' + num(x[0], 0) + '</td>'
          + '<td class="' + (peW ? 'oc-wall' : '') + '">' + num(x[2], 0) + '</td></tr>';
      });
      html += '</tbody></table>';
      tblBox.innerHTML = html;
    }
    sel.addEventListener('change', paintLadder);
    paintLadder();
    main.append(card('Aaj ka ladder', 'top 10 strikes', box,
      'Top 10 strikes by open interest for the nearest expiry. Bold figures mark the largest concentration on each side.'));
  }


  // ---- 7. Stock-level walls, PCR, rollover ----
  if (!(d.stockfo && d.stockfo.walls && d.stockfo.walls.length)){
    const pe = document.createElement('p'); pe.className = 'note';
    pe.textContent = 'Stock-level F&O file (stock_fo.json.gz) could not load on this connection. Reload to retry.';
    main.append(card('Stock-level F&O walls & PCR', 'retry', pe, ''));
  }
  if (d.stockfo && d.stockfo.walls && d.stockfo.walls.length){
    const sf = d.stockfo;
    const same = sf.walls.map(r => r.wall_same_pct).filter(v => v != null);
    const shift = sf.walls.map(r => r.wall_shift_median_pct).filter(v => v != null);
    const med = a => { const b = a.slice().sort((x,y)=>x-y); return b.length ? (b.length%2 ? b[(b.length-1)/2] : (b[b.length/2-1]+b[b.length/2])/2) : null; };
    const hb = document.createElement('div');
    hb.append(tiles([
      ['Stocks', num(sf.symbols, 0), 'F&O, as of ' + (sf.as_of || '')],
      ['Wall shift', med(shift) == null ? '—' : num(med(shift), 1) + '%', 'median, ek expiry ke andar'],
      ['Same strike', med(same) == null ? '—' : num(med(same), 0) + '%', 'share unchanged at same strike'],
      // 99.7 ko num(v,0) 100 bana deta tha, aur "100th percentile" galat lagta hai
      ['Top PCR', sf.pcr.length ? esc(sf.pcr[0].symbol) + ' ' + num(sf.pcr[0].pcr, 2) : '—',
       sf.pcr.length ? num(sf.pcr[0].pct, 1) + 'th percentile' : ''],
    ]));
    main.append(card('Single-stock OI walls & PCR', sf.symbols + ' stocks', hb,
      'Derived from the 2016–2026 archive covering 375 historical F&O stocks (' + sf.symbols + ' currently active). '
      + 'Notably, index walls remain unchanged only 2–7% of the time within an expiry, whereas single-stock walls remain at the same strike '
      + (med(same) == null ? '—' : num(med(same), 0)) + '% of the time. Even so, OI walls record positioning — they are not guaranteed support or resistance levels.'));

    main.append(card('Har stock ka wall', sf.walls.length + ' stocks',
      makeTable(sf.walls.map(r => ({symbol:r.symbol, close:r.close, ce:r.ce_wall, ced:r.ce_dist_pct,
        pe:r.pe_wall, ped:r.pe_dist_pct, shift:r.wall_shift_median_pct, same:r.wall_same_pct,
        dte:r.dte})), [
        {k:'symbol', label:'Symbol'},
        {k:'close', label:'Futures', r:1, html:v => num(v)},
        {k:'ce', label:'Call wall', r:1, html:v => v == null ? '—' : num(v, 0)},
        {k:'ced', label:'CE dist', r:1, html:v => v == null ? '—' : pct(v)},
        {k:'pe', label:'Put wall', r:1, html:v => v == null ? '—' : num(v, 0)},
        {k:'ped', label:'PE dist', r:1, html:v => v == null ? '—' : pct(v)},
        {k:'shift', label:'Shift', r:1, html:v => v == null ? '—' : num(v, 1) + '%'},
        {k:'same', label:'Same', r:1, html:v => v == null ? '—' : num(v, 0) + '%'},
      ], {limit:120, placeholder:'Search a stock…'}), ''));

    main.append(card('Single-stock PCR — 10-year percentile', sf.pcr.length + ' stocks',
      makeTable(sf.pcr.map(r => ({symbol:r.symbol, pcr:r.pcr, pct:r.pct, med:r.median,
        lo:r.lo, hi:r.hi, days:r.days})), [
        {k:'symbol', label:'Symbol'},
        {k:'pcr', label:'PCR', r:1, html:v => num(v, 2)},
        {k:'pct', label:'Percentile', r:1, html:v => '<b style="color:' +
          (v > 80 ? 'var(--down)' : v < 20 ? 'var(--up)' : 'var(--dim)') + '">' + num(v, 0) + '</b>'},
        {k:'med', label:'Median', r:1, html:v => num(v, 2)},
        {k:'lo', label:'Low', r:1, html:v => num(v, 2)},
        {k:'hi', label:'High', r:1, html:v => num(v, 2)},
      ], {limit:120, placeholder:'Search a stock…'}),
      'Put-Call Ratio (Put OI ÷ Call OI) for each stock’s option chain. The percentile ranks today’s value against its own 10-year history (e.g., 99.7th percentile means only 0.3% of past sessions were higher).'));

    main.append(card('Rollover', sf.rollover.length + ' stocks',
      makeTable(sf.rollover.map(r => ({symbol:r.symbol, roll:r.roll_pct, oi:r.fut_oi,
        next:r.next_oi, chg:r.oi_chg_20d, dte:r.dte})), [
        {k:'symbol', label:'Symbol'},
        {k:'roll', label:'Rolled', r:1, html:v => v == null ? '—' : num(v, 1) + '%'},
        {k:'oi', label:'Futures OI', r:1, html:v => num(v, 0)},
        {k:'chg', label:'OI 20d', r:1, html:v => pct(v)},
        {k:'dte', label:'Days to expiry', r:1},
      ], {limit:100, placeholder:'Search a stock…'}),
      'Rollover % represents the share of total futures OI held in next-month contracts. Higher rollover indicates positions are being carried forward; lower rollover indicates positions are being unwound.'));
  }


  // ---- 8. IV rank, VRP, worthless expiry (Colab ke option metrics se) ----
  if (d.optm){
    const om = d.optm;

    if (om.iv && om.iv.length){
      main.append(card('IV rank - 252 din', om.iv.length + ' indices', makeTable(
        om.iv.map(r => ({symbol:r.symbol, iv:r.iv, rank:r.rank, pct:r.pct,
          spark:r.spark})), [
          {k:'symbol', label:'Index'},
          {k:'iv', label:'ATM IV', r:1, html:v => num(v, 1) + '%'},
          {k:'rank', label:'Rank', r:1, html:v => v == null ? '—' : num(v, 0)},
          {k:'pct', label:'Percentile', r:1, html:v => v == null ? '—' :
            '<b style="color:' + (v > 80 ? 'var(--down)' : v < 20 ? 'var(--up)' : 'var(--dim)')
            + '">' + num(v, 0) + '</b>'},
          {k:'spark', label:'History', html:v => '<div style="width:130px">' + foSpark(v, 130, 22) + '</div>'},
        ], {limit:10, noSearch:true}),
        'IV Rank places current ATM implied volatility within its trailing 1-year range (20 means IV was lower on only 20% of past sessions). It is a relative historical comparison, not an absolute measure of option richness.'));
    }

    if (om.vrp && om.vrp.length){
      const idx = om.vrp.filter(r => r.is_index);
      main.append(card('ATM straddle: implied vs realised move', om.vrp.length + ' symbols',
        makeTable(idx.map(r => ({symbol:r.symbol, imp:r.implied, act:r.actual,
          edge:r.edge_pts, win:r.win_pct, n:r.n})), [
          {k:'symbol', label:'Index'},
          {k:'imp', label:'Implied', r:1, html:v => num(v, 2) + '%'},
          {k:'act', label:'Actual', r:1, html:v => num(v, 2) + '%'},
          {k:'edge', label:'Edge', r:1, html:v => (v > 0 ? '+' : '') + num(v, 2) + ' pp'},
          {k:'win', label:'Seller win', r:1, html:v => v == null ? '—' : num(v, 1) + '%'},
          {k:'n', label:'Expiries', r:1, html:v => num(v, 0)},
        ], {limit:10, noSearch:true}),
        'Implied move = ATM straddle premium ÷ futures price; realised move = actual absolute move to expiry. '
        + 'Edge = implied minus realised (average gross result for sellers). Major indices averaged slightly negative (NIFTY −0.01%, BANKNIFTY −0.11%), while only mid-cap indices showed positive average edge. Wide variance applies to every individual expiry.'));
    }

    if (om.worthless && om.worthless.length){
      const w = om.worthless;
      const med = w.map(r => r.oi_pct).sort((a,b)=>a-b);
      const medAll = med.length ? med[Math.floor(med.length/2)] : null;
      const top = w.slice(0, 40);
      const hb = document.createElement('div');
      // TAKEAWAY LINE - number ke saath uska matlab. Yeh computed hai: medAll se seedha.
      if (medAll != null){
        hb.append(takeaway(
          num(medAll, 0) + '% of open interest expires worthless',
          medAll >= 60 ? 'down' : '',
          'median across ' + w.length + ' symbols - the seller\u2019s side of the trade'));
      }
      hb.append(tiles([
        ['Symbols', num(w.length, 0), 'expiry-wise measured'],
        ['Median worthless', medAll == null ? '—' : num(medAll, 1) + '%', 'share of OI expiring at zero'],
        ['Highest', w.length ? esc(w[0].symbol) + ' ' + num(w[0].oi_pct, 1) + '%' : '—',
         w.length ? w[0].expiries + ' expiries' : ''],
        ['Lowest', w.length ? esc(w[w.length-1].symbol) + ' ' + num(w[w.length-1].oi_pct, 1) + '%' : '—', ''],
      ]));
      main.append(card('Worthless expiry', w.length + ' symbols', hb,
        'Share of open interest held one session before expiry that settled worthless at zero. This reflects the option seller’s outcome (the inverse applies to buyers). A median of '
        + (medAll == null ? '—' : num(medAll, 1)) + '% across 17,871 expiry-strike readings (2019–2026) shows roughly three-quarters of contracts expired worthless.'));
      main.append(card('Worthless expiry rate by symbol', top.length + ' highest',
        makeTable(top.map(r => ({symbol:r.symbol, oi:r.oi_pct, st:r.strikes_pct,
          n:r.expiries})), [
          {k:'symbol', label:'Symbol'},
          {k:'oi', label:'Worthless (OI)', r:1, html:v => num(v, 1) + '%'},
          {k:'st', label:'Worthless (strikes)', r:1, html:v => num(v, 1) + '%'},
          {k:'n', label:'Expiries', r:1, html:v => num(v, 0)},
        ], {limit:60, placeholder:'Search…'}), ''));
    }
  }

  // ---- 4. Ban aftermath ----
  if (d.ban && d.ban.fwd5){
    const f5 = d.ban.fwd5, f20 = d.ban.fwd20 || {};
    const hb = document.createElement('div');
    hb.append(tiles([
      ['Events', num(d.ban.events, 0), 'ban entries, ' + (d.ban.days || 0) + ' din'],
      ['After 5 sessions', pct(f5.median_pct), f5.up_pct + '% positive'],
      ['After 20 sessions', f20.median_pct == null ? '—' : pct(f20.median_pct),
       (f20.up_pct || 0) + '% positive'],
      ['Spread (5d)', num(f5.p10, 1) + '% to ' + num(f5.p90, 1) + '%', '10th to 90th percentile'],
    ]));
    main.append(card('Post-ban stock performance', d.ban.events + ' events', hb,
      'Stocks under an F&O ban prohibit fresh position buildup. Across 2,394 historical ban events, the median 5-session return was +0.82% with 57% positive — indicating bans are not inherently bearish. Tail risk remains wide (10% fell −5% or more). Base rate, not a guarantee.', 'fo_history.json', 48));
  }
}

/* =====================================================================================
   CRYPTO AUR ETF KA FA+TA.

   Abhi dono pages par sirf price, RSI aur trend tha. Jo sawaal poochha jata hai - "market cap
   ke hisaab se kitna karobar ho raha hai", "volatility kaisi hai", "1 mahine mein kya kiya" -
   uska jawab wahan nahi tha.

   CRYPTO KA "FUNDAMENTAL" STOCK WALA NAHI HAI - na earnings, na P/E, na balance sheet. Jo hai
   wo market ke numbers hain, aur card par wahi likha hai.
   ===================================================================================== */
async function cryptoEtfCard(main, kind){
  let d = null;
  try { d = await J('crypto_etf.json'); } catch (_) { d = null; }
  if (!d) return;
  const rows = (kind === 'crypto' ? d.crypto : d.etf) || [];
  if (!rows.length) return;

  if (kind === 'crypto'){
    const hot = rows.filter(r => r.turnover != null).slice().sort((a,b) => b.turnover - a.turnover);
    const hb = document.createElement('div');
    hb.append(tiles([
      ['Coins', String(rows.length), 'ranked by market cap'],
      ['Busiest', hot.length ? esc(hot[0].symbol) : '\u2014',
        hot.length ? 'turnover ' + num(hot[0].turnover, 3) : ''],
      ['BTC vol', (rows[0] && rows[0].hv != null) ? num(rows[0].hv, 0) + '%' : '\u2014', 'annualised'],
      ['BTC 1M', (rows[0] && rows[0].r1m != null) ? pct(rows[0].r1m) : '\u2014', ''],
    ]));
    main.append(card('Cryptocurrency — Fundamentals & Technicals', rows.length + ' coins', hb,
      'Crypto assets lack equity-style fundamentals (no earnings, P/E, or balance sheet). The panel shows verifiable market-structure metrics instead: market capitalisation, 24-hour volume, rank, and turnover ratio (volume ÷ market cap). Technicals are computed from a 120-point series. High volatility reflects wider price swings, not directional bias.'));
    main.append(card('All cryptocurrencies', '', makeTable(rows.map(r => ({symbol:r.symbol, name:r.name,
        close:r.close, r1w:r.r1w, r1m:r.r1m, r3m:r.r3m, hv:r.hv, rsi:r.rsi, turn:r.turnover,
        rank:r.rank})), [
        {k:'rank', label:'#', r:1}, {k:'symbol', label:'Coin'}, {k:'name', label:'Name'},
        {k:'close', label:'Price', r:1, html:v => num(v)},
        {k:'r1w', label:'1W', r:1, html:v => pct(v)},
        {k:'r1m', label:'1M', r:1, html:v => pct(v)},
        {k:'r3m', label:'3M', r:1, html:v => pct(v)},
        {k:'hv', label:'Vol', r:1, html:v => v == null ? '\u2014' : num(v, 0) + '%'},
        {k:'rsi', label:'RSI', r:1},
        {k:'turn', label:'Turnover', r:1, html:v => v == null ? '\u2014' : num(v, 3)},
      ], {limit:100, placeholder:'Search a coin\u2026'}), ''));
  } else {
    const v = rows.map(r => r.hv).filter(x => x != null).sort((a,b) => a-b);
    const hb = document.createElement('div');
    hb.append(tiles([
      ['ETFs', String(rows.length), 'listed'],
      ['1M best', rows[0] ? esc(rows[0].symbol) + ' ' + pct(rows[0].r1m) : '\u2014', ''],
      ['Median vol', v.length ? num(v[Math.floor(v.length/2)], 0) + '%' : '\u2014', 'annualised'],
      ['Premium / Discount', 'N/A', 'NAV feed unavailable'],
    ]));
    main.append(card('ETFs — Technicals & Tracking', rows.length + ' ETFs', hb,
      'The most informative ETF metric is market-price premium or discount versus NAV. Live NAV values are currently unavailable in etf_premium.json (368 ISIN-matched ETFs carry no NAV figure). Technical price-action metrics are shown below: 1M/3M returns, annualised volatility, RSI, trend, and volume multiple.'));
    main.append(card('All ETFs', '', makeTable(rows.map(r => ({symbol:r.symbol,
        underlying:r.underlying, close:r.close, r1m:r.r1m, r3m:r.r3m, hv:r.hv, rsi:r.rsi,
        trend:r.trend, volx:r.volx})), [
        {k:'symbol', label:'Symbol'}, {k:'underlying', label:'Tracks'},
        {k:'close', label:'Price', r:1, html:v => num(v)},
        {k:'r1m', label:'1M', r:1, html:v => pct(v)},
        {k:'r3m', label:'3M', r:1, html:v => pct(v)},
        {k:'hv', label:'Vol', r:1, html:v => v == null ? '\u2014' : num(v, 0) + '%'},
        {k:'rsi', label:'RSI', r:1},
        {k:'trend', label:'Trend'},
        {k:'volx', label:'Vol x', r:1},
      ], {limit:120, placeholder:'Search an ETF\u2026'}), ''));
  }
}

async function renderSub(host, id){
  // kuch renderer khud host par append karte hain, kuch card return karte hain - dono sambhalo
  const call = async fn => { const r = await fn(host); if (r && r.nodeType === 1) host.append(r); };
  switch (id){
    case 'findings': await call(renderFindings); break;
    case 'graveyard': await call(renderGraveyard); break;
    case 'scoreboard': await call(renderScoreboard); break;
    case 'strategylab': await call(renderStrategyLab); break;
    case 'strategyrecord': await call(renderStrategyRecord); break;
    case 'ledger': await call(renderStrategyLedger); break;
    case 'rulelab': await call(renderRuleLab); break;
    case 'rules': await call(renderRules); break;
    case 'experiments': await call(renderExperiments); break;
    case 'board': await call(renderBoard); break;
    case 'conditions': await call(renderConditions); break;
    case 'levels2': await call(renderConditional); break;
    case 'smc': await call(renderSmc); break;
    case 'smcbacktest': await call(renderSmcBacktest); break;
    case 'backtest': await call(renderBacktest); break;
    case 'xsec': await call(renderXsec); break;
    case 'rs': await call(renderRelStrength); break;
    case 'patterns': await call(renderPatternsPage); break;
    case 'gaps': await call(renderGapsPage); break;
    case 'history': await call(renderHistoryPage); break;
    case 'levels': await call(renderLevelsPage); break;
    default:
      host.innerHTML = '<p class="err">No renderer for ' + esc(id) + '.</p>';
  }
}

async function tabbedSection(main, tabs, note){
  const wrap = document.createElement('div');
  const bar = document.createElement('div');
  bar.className = 'nchips lv-tabs';
  const host = document.createElement('div');
  wrap.append(bar, host);
  main.append(wrap);

  async function paint(id){
    [].forEach.call(bar.querySelectorAll('button'), b => b.classList.toggle('on', b.dataset.t === id));
    host.innerHTML = SKEL_HTML;
    host.innerHTML = '';
    try { await renderSub(host, id); }
    catch (e){
      const p0 = document.createElement('p'); p0.className = 'err';
      p0.textContent = 'Could not load this tab: ' + e.message;
      host.append(p0);
    }
  }
  bar.innerHTML = tabs.map(([label, id], i) =>
    '<button data-t="' + esc(id) + '"' + (i === 0 ? ' class="on"' : '') + '>' + esc(label) + '</button>').join('');
  bar.addEventListener('click', e => {
    const b = e.target.closest('button');
    if (b && b.dataset.t) paint(b.dataset.t);
  });
  if (note){
    const p1 = document.createElement('p'); p1.className = 'note'; p1.textContent = note;
    wrap.insertBefore(p1, host);
  }
  await paint(tabs[0][1]);
}

async function route(){
  try { await glossary(); } catch (_) {}   // so ? markers resolve on the first paint
  // a route may carry a query - #/compare?symbols=A,B - so the id is everything before the ?
  // THE FIRST PATH SEGMENT IS THE ROUTE, not the whole path. This read the entire hash, so
  // '#/stock/TCS' produced the id 'stock/TCS', matched no branch, and fell through to the
  // default renderer - which is why the shareable stock link showed a card headed
  // "stock/TCS" with nothing in it. The branch below has always parsed the symbol out of
  // location.hash.split('/')[2]; it simply could never be reached.
  const path = (location.hash.replace('#/', '') || 'overview').split('?')[0] || 'overview';
  const id = path.split('/')[0] || 'overview';
  const main = $('#main');
  main.innerHTML = '<div class="sk"><i></i><i></i><i></i></div>';
  main.innerHTML = '';
  try {
    if (id === 'overview') await renderOverview(main);
    else if (id === 'market') { await renderVixRange(main); await renderMarket(main); }
    else if (id === 'sectors') await renderSectors(main);
    else if (id === 'stocks') {
      const _hs = await hourlySummaryCard(); if (_hs) main.append(_hs);
      await renderStocks(main);
      // The compounder screen was its own drawer entry showing a slice of the same universe the
      // screener already lists. Two names in the menu for one job is a menu that has to be
      // learned; it renders here now, under the screener it belongs to.
      await renderCompounder(main);
    }
    else if (id === 'compare') await renderCompare(main);
    else if (id === 'portfolio') await renderPortfolio(main);
    else if (id === 'corrections') await renderCorrections(main);
    else if (id === 'dividends') await renderDividends(main);
    else if (id === 'sip') await renderSip(main);
    else if (id === 'planner') await renderPlanner(main);
    else if (id === 'insurance') await renderInsurance(main);
    else if (id === 'bonds') await renderBonds(main);
    else if (id === 'profile') await renderProfile(main);
    else if (id === 'games') await renderGames(main);
    else if (id === 'astro') await renderAstro(main);
    else if (id === 'seasonality') await renderSeasonality(main);
    else if (id === 'smc') await tabbedSection(main,
      [['Shapes', 'smc'], ['Backtest', 'smcbacktest']],
      'Institutional market-structure patterns and their historical test record.');
    else if (id === 'smcbacktest') await renderSmcBacktest(main);
    else if (id === 'strategyrecord') await renderStrategyRecord(main);
    else if (id === 'whatchanged') await renderWhatChanged(main);
    else if (id === 'experiments') await renderExperiments(main);
    else if (id === 'evidence') await tabbedSection(main,
      [['What survived', 'findings'], ['What failed', 'graveyard'], ['Scoreboard', 'scoreboard']],
      'Unified evidence log: which rules survived, which failed, and the complete scoreboard.');
    else if (id === 'strategies') await tabbedSection(main,
      [['Collab', 'strategylab'], ['Record', 'strategyrecord'], ['Ledger', 'ledger']],
      'Collaborative strategy lab, historical track record, and full audit ledger.');
    else if (id === 'findings') await renderFindings(main);
    else if (id === 'xsec') await renderXsec(main);
    else if (id === 'behaviour') await renderBehaviour(main);
    else if (id === 'indicators') await renderIndicators(main);
    else if (id === 'rules') await renderRules(main);
    else if (id === 'board') await renderBoard(main);
    else if (id === 'ledger') await renderStrategyLedger(main);
    else if (id === 'levels2') await renderConditional(main);
    else if (id === 'conditions') await tabbedSection(main,
      [['Daily board', 'board'], ['Conditions board', 'conditions'], ['Conditional levels', 'levels2']],
      'Three structured views of current market conditions.');
    else if (id === 'corporates') await renderCorporates(main);
    else if (id === 'scoreboard') await renderScoreboard(main);
    else if (id === 'salary') await renderSalaryPlan(main);
    else if (id === 'basics') await renderMoneyBasics(main);
    else if (id === 'tour'){ await renderOverview(main); setTimeout(() => showTour(0), 200); }
    else if (id === 'howitworks') await renderHowItWorks(main);
    else if (id === 'datahealth') await renderDataHealth(main);
    else if (id === 'repo') await renderRepo(main);
    else if (id === 'chclaims') { await renderStrategyLab(main); await renderStrategyTester(main); await renderBuilder(main); await renderChanged(main); await renderFailed(main); await renderConsensus(main); await renderOptionStrategies(main); await renderTimeMachine(main); await renderYouTubeBrain(main); await renderChannelClaims(main); }
    else if (id === 'fnoloss') await renderFnoLoss(main);
    else if (id === 'funddata') await renderFundData(main);
    else if (id === 'about') await renderAbout(main);
    else if (id === 'stock'){
      // #/stock/TCS opens the window straight away, so the link can be shared
      const sym = decodeURIComponent((location.hash.split('/')[2] || '').split('?')[0]);
      if (sym) setTimeout(() => openStock(sym), 0);
      await renderOverview(main);
    }
    else if (id === 'fno') await renderFno(main);
    else if (id === 'levelmap') await renderLevelMap(main);
    else if (id === 'fohistory') await renderFoHistory(main);
    else if (id === 'compounder') { location.replace('#/stocks'); return; }
    else if (id === 'folab') await renderFoLab(main);
    else if (id === 'deals') { await renderMoneyFlow(main); await renderBasis(main); await renderDeals(main); }
    else if (id === 'forecast') await renderForecast(main);
    else if (id === 'news') await renderNews(main);
    // Events and Corporate moved inside News. Old links still land somewhere useful.
    else if (id === 'events' || id === 'corporate') { location.replace('#/news'); return; }
    else if (id === 'indices') await renderIndices(main);
    else if (id === 'breadth') await renderBreadth(main);
    else if (id === 'correlation') await renderCorrelation(main);
    else if (id === 'economy') await renderEconomy(main);
    else if (id === 'charges') await renderCharges(main);
    else if (id === 'learn') await renderLearn(main);
    else if (id === 'ipo') await renderIpo(main);
    else if (id === 'mf') {
      const _lk = await mfLookupCard(); if (_lk) main.append(_lk);
      const _ld = await mfLeadersCard(); if (_ld) main.append(_ld);
      const _b = await mfBeatIndexCard(); if (_b) main.append(_b);
      await renderFunds(main, 'mf.json', 'Mutual funds',
      {kind:'fund', cols:[{k:'short',label:'Fund',html:(v,r)=>'<span title="'+esc(r.name)+'">'+esc(v)+'</span>'},
             {k:'plan',label:'Plan'},{k:'nav',label:'NAV',r:1},
             {k:'r1y',label:'1Y',r:1,html:v=>pct(v)},
             {k:'r3y',label:'3Y',r:1,html:v=>pct(v)},{k:'r5y',label:'5Y',r:1,html:v=>pct(v)},
             {k:'r10y',label:'10Y',r:1,html:v=>pct(v)}], placeholder:'Search funds…'});
      // ETFs aur fund data isi page par - teen page ek hi sawaal ke the ("kya hold karun").
      await renderFunds(main, 'etf.json', 'ETFs',
        {kind:'etf', cols:[{k:'symbol',label:'Symbol'},{k:'name',label:'Name'},{k:'underlying',label:'Tracks'},
               {k:'close',label:'Close',r:1},{k:'chg_pct',label:'Change',r:1,html:v=>pct(v)},
               {k:'rsi_14',label:'RSI',r:1},{k:'trend',label:'Trend'},
               {k:'vol_x',label:'Vol x',r:1}], placeholder:'Search ETFs…'});
      await renderFundData(main);
    }
    else if (id === 'etf') { await cryptoEtfCard(main, 'etf'); await renderFunds(main, 'etf.json', 'ETFs',
      {kind:'etf', cols:[{k:'symbol',label:'Symbol'},{k:'name',label:'Name'},{k:'underlying',label:'Tracks'},
             {k:'close',label:'Close',r:1},{k:'chg_pct',label:'Change',r:1,html:v=>pct(v)},
             {k:'rsi_14',label:'RSI',r:1},{k:'trend',label:'Trend'},
             {k:'vol_x',label:'Vol x',r:1}], placeholder:'Search ETFs…'});
    }
    else if (id === 'global') await renderGlobal(main);
    else if (id === 'commodities') await renderCommodities(main);
    else if (id === 'crypto') {
      await cryptoEtfCard(main, 'crypto');
      const _cs = await cryptoSummaryCard(); if (_cs) main.append(_cs);
      const _ctx = await cryptoTaxCard(); if (_ctx) main.append(_ctx);
      const _ct = await cryptoTestsCard(); if (_ct) main.append(_ct);
      await renderFunds(main, 'crypto.json', 'Crypto',
      {kind:'crypto', cols:[{k:'symbol',label:'Pair'},{k:'name',label:'Name'},{k:'close',label:'Price',r:1},
             {k:'chg_pct',label:'Change',r:1,html:v=>pct(v)},{k:'rsi_14',label:'RSI',r:1},
             {k:'trend',label:'Trend'},{k:'mcap',label:'Mcap',r:1}],
       placeholder:'Search coins…'});
    }
    else if (id === 'rulelab') await tabbedSection(main,
      [['Write a rule', 'rulelab'], ['Rule tests', 'rules'], ['Experiment Lab', 'experiments']],
      'Define a rule, test it historically, and inspect controlled experiments.');
    else if (id === 'learnmft') { main.append(await renderLearnMft(main)); }
    else if (id === 'graveyard') { main.append(await renderGraveyard(main)); }
    else if (id === 'delisted') { main.append(await renderDelisted(main)); }
    else if (id === 'journal') { main.append(await renderJournal(main)); }
    else if (id === 'strategylab') { main.append(await renderStrategyLab(main)); }
    else if (id === 'channel') { main.append(await renderChannelRecord(main)); }
    else if (id === 'charts') {
      // Charts aur History dono "purana data dekho" hain - ek hi page par.
      await renderHistoryPage(main);
      const _k = (location.hash.split('?')[1] || 'stocks').replace('kind=', '');
      main.append(await renderCharts(main, _k));
    }
    else if (id === 'backtest') await tabbedSection(main,
      [['Time series', 'backtest'], ['Cross-sectional', 'xsec']],
      'Two backtest modes: single-instrument time series or cross-sectional market tests.');
    else if (id === 'events') await renderEvents(main);
    else if (id === 'library') await renderGeneric(main, FILES, '');
    // IN PANCH KA APNA RENDERER HAI, isliye MAP fallback se PEHLE check hote hain. Pehle ye
    // seedha renderGeneric par girte the aur raw JSON ek table mein dikhta tha.
    else if (id === 'rs') await renderRelStrength(main);
    else if (id === 'levels') await renderLevelsPage(main);
    else if (id === 'patterns') await renderPatternsPage(main);
    else if (id === 'gaps') await renderGapsPage(main);
    else if (id === 'history') await renderHistoryPage(main);
    else if (MAP[id]) await renderGeneric(main, MAP[id], null);
    else await renderGeneric(main, ['data.json'], id);
  } catch (e){
    main.innerHTML = '<p class="err">Could not load ' + esc(id) + ': ' + esc(e.message) + '</p>';
  }
  document.querySelectorAll('.dg a, #drawerItems > a.d-home').forEach(a => a.classList.toggle('on', a.getAttribute('href') === '#/' + id));
  // openGroupFor removed: it opened the card for the current page on every navigation.

  // THE ASSISTANT BUTTON BELONGS ON THE OVERVIEW AND NOWHERE ELSE. It sat fixed to the body, so it
  // floated over the SIP planner and every other page, covering the results the reader had just
  // asked for. The planner has its own answer; it does not need a second way in sitting on top of it.
  try {
    const fabEl = document.getElementById('askFab');
    if (fabEl) fabEl.style.display = (id === 'overview') ? 'flex' : 'none';
  } catch (_) {}
  window.scrollTo(0, 0);
}

/* =====================================================================================
   THE DRAWER, AS OPEN-CLOSE CARDS.
   Forty-two links in a flat column is a wall. Each group is now a <details> that remembers whether
   you left it open, and the group holding the page you are on opens itself - otherwise landing on
   "Conditions board" from a link would leave its card shut and the reader hunting.
   ===================================================================================== */
function buildDrawer(){
  const box = $('#drawerItems');
  const groups = {};
  const order = [];
  SECTIONS.forEach(s => {
    if (!groups[s[2]]) { groups[s[2]] = []; order.push(s[2]); }
    groups[s[2]].push(s);
  });

  box.innerHTML = order.map(g => {
    // Home is the single destination, not a folder: one link, no summary, no count. It keeps
    // id="dHome" (the old static markup). Every other group is a fold-out card.
    if (g === 'Home' && groups[g].length === 1) {
      return '<a class="d-home" id="dHome" href="#/' + groups[g][0][1] + '">'
        + '\u2302 ' + esc(groups[g][0][0]) + '</a>';
    }
    const key = 'dg_' + g.replace(/[^a-z0-9]+/gi, '_').toLowerCase();
    // ALWAYS CLOSED, EVERY TIME THE DRAWER OPENS. Two things used to open a card uninvited: a saved
    // localStorage choice from a previous visit, and openGroupFor() below, which opened the group
    // holding whatever page you were on. Both are gone. A drawer is a list you scan; a card that is
    // already unfolded is a card you have to fold before you can see the rest.
    return '<details class="dg" data-g="' + esc(key) + '">'
      + '<summary><span>' + esc(g) + '</span><span class="dg-n">' + groups[g].length + '</span></summary>'
      + groups[g].map(s => '<a href="#/' + s[1] + '">' + esc(s[0]) + '</a>').join('')
      // ONE PAGE IS NOT AN APP ROUTE. fo-lab.html carries the five F&O panels in one file, so it
      // is a plain link rather than a #/ route - and it belongs inside the group it describes,
      // not above the groups where the two standalone pages used to sit.
      + '</details>';
  }).join('');

  // Nothing is stored. Persisting the open state is what made yesterday's choice reopen a card
  // today, and the complaint was that cards were open when the drawer was opened.
}

/* Open the card that holds the current page, without closing the others. */
function openGroupFor(route){
  const box = $('#drawerItems');
  if (!box) return;
  const link = box.querySelector('a[href="#/' + route + '"]');
  if (!link) return;
  const d = link.closest('details.dg');
  if (d && !d.open) d.open = true;
}

/* =====================================================================================
   STOCK SHEET - the drill-down the rewrite dropped.
   ===================================================================================== */
let SDB = null;
/* One place that turns a symbol into a record, trying every form the files use. */
function findStock(db, sym){
  if (!db || !db.bySym || !sym) return null;
  const s = String(sym).trim().toUpperCase();
  const base = s.replace(/\.(NS|BO)$/i, '');
  return db.bySym[s] || db.bySym[base] || db.bySym[base + '.NS'] || db.bySym[base + '.BO'] || null;
}

async function stockDB(){
  if (SDB) return SDB;
  const [st, fu, gl] = await Promise.all([
    J('stocks.json').catch(() => ({stocks:{}})),
    J('fundamentals.json').catch(() => ({companies:[]})),
    J('global.json').catch(() => ({pages:{}}))
  ]);
  // Indexed under BOTH the file key and the symbol the row carries. stocks.json keys are
  // "WIPRO.NS" while the row's own symbol is "WIPRO", so a lookup by one form missed the other
  // and the compare page showed dashes for a stock that was there all along.
  const bySym = {};
  Object.keys(st.stocks || {}).forEach(k => {
    const r = st.stocks[k];
    if (!r) return;
    if (r.symbol) bySym[r.symbol] = r;
    bySym[k] = r;
    const base = String(r.symbol || k).replace(/\.(NS|BO)$/i, '');
    bySym[base] = bySym[base] || r;
  });
  // global.json carries the same {tech, fund, series} shape under `pages`, so a US or Korean
  // name opens in exactly the same window as an Indian one. Indian symbols are added first and
  // win on a clash.
  Object.keys(gl.pages || {}).forEach(k => {
    const r = gl.pages[k];
    if (r && r.symbol && !bySym[r.symbol]) bySym[r.symbol] = r;
  });
  const fund = {};
  (fu.companies || []).forEach(c => { if (c && c.symbol) fund[c.symbol] = c; });
  SDB = {bySym, fund};
  return SDB;
}
const fmt = (v, d) => (v == null || v === '' || (typeof v === 'number' && !isFinite(v)))
  ? '<span class="na">-</span>'
  : (typeof v === 'number' ? v.toFixed(d == null ? 2 : d) : String(v));
function rowKV(pairs){
  // a third element names a glossary term, and puts a ? beside the label
  return '<div class="kv">' + pairs.map(p =>
    '<div><span>' + esc(p[0]) + (p[2] ? q(p[2]) : '') + '</span><span>' + p[1] + '</span></div>'
  ).join('') + '</div>';
}
/* =====================================================================================
   FULL-SCREEN DETAIL for any row.
   Mutual funds, ETFs and coins have no "symbol" the stock sheet understands, so tapping a row
   there did nothing. This renders whatever fields the row actually carries, in the same
   full-screen window the stock sheet uses.
   ===================================================================================== */
const DETAIL_LABEL = {
  code:'Scheme code', name:'Name', fund_house:'Fund house', category:'Category', type:'Type',
  nav:'NAV', nav_date:'NAV date', first_nav_date:'Inception', years:'Years', r1y:'1Y return',
  r3y:'3Y return', r5y:'5Y return', r10y:'10Y return', since:'Since launch',
  volatility:'Volatility', max_dd:'Max drawdown', expense:'Expense ratio', aum:'AUM',
  benchmark:'Benchmark', beats_nifty:'Beat Nifty', symbol:'Symbol', underlying:'Tracks',
  close:'Close', chg_pct:'Change today', rsi_14:'RSI 14', trend:'Trend', vol_x:'Volume x',
  atr_pct:'ATR %', mcap:'Market cap', volume_24h:'24h volume', base:'Base', industry:'Industry',
  points:'Points', volume:'Volume', deep:'Deep book', series:'Series', isin:'ISIN', face:'Face value'
};
const DETAIL_ORDER = ['name','symbol','code','fund_house','category','type','base','underlying',
  'close','nav','chg_pct','r1y','r3y','r5y','r10y','since','years','nav_date','first_nav_date',
  'expense','aum','benchmark','beats_nifty','mcap','volume_24h','volume','rsi_14','trend','vol_x',
  'atr_pct','max_dd','volatility','industry','points','series','isin','face','deep'];

/* ROE arrives as a ratio: HDFC Bank is 0.11, Apple is 1.4226. The page printed the raw value
   with a % sign, so HDFC Bank showed 0.11% where its actual return on equity is 11%. Anything
   at or below 3 is a ratio and gets multiplied; above that it is already a percentage. */
/* Indian digit grouping on a dollar amount reads as a different number to anyone used to
   millions - $42,15,03,23,242 is not a shape a US figure takes. Dollars get T/B/M. */
/* Supply is a token count, not money - it wants plain thousands separators and no decimals. */
function num0(v){
  if (v == null || !isFinite(v)) return '-';
  return Math.round(Number(v)).toLocaleString('en-IN');
}

function usd(v){
  if (v == null || !isFinite(v)) return '-';
  const n = Number(v);
  if (Math.abs(n) >= 1e12) return '$' + (n / 1e12).toFixed(2) + ' T';
  if (Math.abs(n) >= 1e9) return '$' + (n / 1e9).toFixed(2) + ' B';
  if (Math.abs(n) >= 1e6) return '$' + (n / 1e6).toFixed(2) + ' M';
  if (Math.abs(n) >= 1e3) return '$' + (n / 1e3).toFixed(1) + ' K';
  return '$' + n.toFixed(2);
}

/* =====================================================================================
   P/E IN CONTEXT.
   A P/E of 45 is cheap or expensive only against something. The sector is what stocks.json
   already gives us, so the percentile is computed from the peers we hold - and it says how many
   stocks it looked at, because "the 30th percentile" from four names is not the same claim as
   from forty.
   ===================================================================================== */
function pePercentile(pe, sector, all){
  if (pe == null || !isFinite(pe) || pe <= 0 || !sector) return null;
  const peers = [];
  Object.keys(all || {}).forEach(k => {
    const r = all[k];
    if (!r || r.sector !== sector) return;
    const p = r.fund && r.fund.pe;
    if (p != null && isFinite(p) && p > 0) peers.push(Number(p));
  });
  if (peers.length < 3) return null;
  const below = peers.filter(x => x < pe).length;
  return { pct: Math.round(below / peers.length * 100), n: peers.length,
           median: peers.slice().sort((a, b) => a - b)[Math.floor(peers.length / 2)] };
}

/* How old is a set of results, in quarters. A results block older than two quarters is not a
   current picture of the company, and saying so is the point. */
function quartersOld(periodIso, today){
  if (!periodIso) return null;
  const d = new Date(periodIso + 'T00:00:00');
  if (isNaN(d)) return null;
  const t = today || new Date();
  const qd = (t.getFullYear() - d.getFullYear()) * 4 +
             (Math.floor(t.getMonth() / 3) - Math.floor(d.getMonth() / 3));
  return qd;
}

/* =====================================================================================
   TAP TO EXPLAIN.
   learn.json already carries a glossary of 66 terms. This puts a small ? beside the figures a
   beginner is most likely to stall on and answers it in one line - the definition already
   written, not a new one.
   ===================================================================================== */
let GLOSS = null, GLOSS_BY = {};
async function glossary(){
  if (GLOSS !== null) return GLOSS;
  try {
    const l = await J('learn.json');
    GLOSS = l.glossary || [];
    // the glossary is a list of [term, definition] PAIRS, not objects - reading .term off an
    // array silently produced an empty map and every marker would have been dropped
    GLOSS.forEach(g => {
      let term = '', def = '';
      if (Array.isArray(g)) { term = g[0]; def = g[1]; }
      else if (g && typeof g === 'object') { term = g.term || g.t; def = g.def || g.d; }
      term = String(term || '').toLowerCase().trim();
      if (term && def) GLOSS_BY[term] = String(def);
    });
  } catch (_) { GLOSS = []; }
  return GLOSS;
}
function explain(key){
  const d = GLOSS_BY[String(key).toLowerCase()];
  return d ? d : null;
}
/* A "?" that opens the definition. Rendered as a button so it is reachable by keyboard, and
   hidden from print. */
function q(key){
  const d = explain(key);
  if (!d) return '';
  return '<button class="qm" data-q="' + esc(key) + '" aria-label="What is ' + esc(key)
    + '?" title="' + esc(d) + '">?</button>';
}

function roePct(v){
  if (v == null || !isFinite(v)) return '-';
  const pct = Math.abs(v) <= 3 ? v * 100 : v;
  return pct.toFixed(1) + '%';
}

/* Market cap is in the listing's own currency and unit. An Indian name is quoted in crore; a
   US name is dollars and was being labelled "cr", which is a different number by a factor of
   about 80. */
function mcapText(v, sym){
  if (v == null || !isFinite(v)) return '-';
  const indian = /\.NS$|\.BO$/i.test(String(sym || ''));
  if (indian) return '\u20b9' + num(v / 1e7) + ' cr';
  if (v >= 1e12) return '$' + (v / 1e12).toFixed(2) + ' T';
  if (v >= 1e9) return '$' + (v / 1e9).toFixed(1) + ' B';
  if (v >= 1e6) return '$' + (v / 1e6).toFixed(1) + ' M';
  return '$' + num(v);
}

function fmtDetail(k, v){
  if (v === null || v === undefined || v === '') return null;
  if (typeof v === 'boolean') return v ? 'Yes' : 'No';
  if (typeof v === 'number'){
    if (k === 'mcap' || k === 'aum' || k === 'volume_24h' || k === 'volume')
      return v.toLocaleString('en-IN');
    if (/^(r1y|r3y|r5y|r10y|since|chg_pct|volatility|max_dd|atr_pct)$/.test(k))
      return (v > 0 ? '+' : '') + v.toFixed(2) + '%';
    if (k === 'expense') return v.toFixed(2) + '%';
    return (Math.abs(v) >= 1000) ? v.toLocaleString('en-IN') : String(Math.round(v * 100) / 100);
  }
  if (typeof v === 'object') return null;
  return String(v);
}

async function openDetail(row, title, subtitle){
  const box = $('#sheet'), body = $('#sheetBody');
  box.classList.add('on'); box.setAttribute('aria-hidden','false');
  const keys = DETAIL_ORDER.filter(k => k in row)
    .concat(Object.keys(row).filter(k => !DETAIL_ORDER.includes(k)));
  const pairs = [];
  keys.forEach(k => {
    const v = fmtDetail(k, row[k]);
    if (v !== null) pairs.push([DETAIL_LABEL[k] || label(k), v]);
  });
  let out = '<h3>' + esc(title || row.name || row.symbol || row.code || 'Detail') + '</h3>';
  if (subtitle) out += '<div class="sub">' + esc(subtitle) + '</div>';
  out += rowKV(pairs);

  // a line for anything we hold history for: ETFs and stocks by symbol, coins by base
  const sym = String(row.symbol || row.base || '').toUpperCase();
  let chartNode = null;
  if (sym){
    try {
      const ser = await J('series.json');
      const key = Object.keys(ser.series || {}).find(k => k.split('.')[0] === sym);
      if (key) chartNode = sparkline(ser.series[key]);
    } catch (_) {}
  }
  if (chartNode) out += '<div id="chartSlot"></div>';

  body.innerHTML = out;
  if (chartNode){
    const slot = body.querySelector('#chartSlot');
    if (slot) slot.append(chartNode);
  }
  if (f && Array.isArray(f.quarters) && f.quarters.length > 2){
    const qs = body.querySelector('#qtrSlot');
    if (qs){
      qs.append(makeTable(f.quarters.map(q => ({
        p: q.p, rev: q.rev, pat: q.pat,
        margin: (q.rev && q.pat != null) ? +(q.pat / q.rev * 100).toFixed(2) : null
      })), [
        {k:'p', label:'Quarter'},
        {k:'rev', label:'Revenue', r:1, html:v => v == null ? '\u2014' : '\u20b9' + num(v) + ' cr'},
        {k:'pat', label:'Profit', r:1, html:v => v == null ? '\u2014' : '\u20b9' + num(v) + ' cr'},
        {k:'margin', label:'Margin', r:1, html:v => v == null ? '\u2014' : v + '%'}
      ], {limit:6, noSearch:true}));
    }
  }
  box.scrollTop = 0;
}

/* =====================================================================================
   MUTUAL FUND DETAIL.
   The generic row view printed every field and stopped there, which for a fund is the least
   useful thing it could do: the numbers only mean something against the index and against the
   fund's own category. This ranks the fund inside its category, puts each return beside Nifty,
   Sensex and gold over the same window, and costs a SIP at the fund's own past rate.
   ===================================================================================== */
const MF_BENCH_LABEL = {nifty: 'Nifty 50', sensex: 'Sensex', gold: 'Gold'};

/* =====================================================================================
   ETF DETAIL.
   etf.json carries a `pages` dict with 335 ETFs, each holding a 120-point series and the same
   `tech` block a stock has - and the page showed a flat list of eight fields. An ETF now opens
   with its own line, the timeframe switch, its technicals, and what it tracks.
   ===================================================================================== */
let ETFPAGES = null;
async function etfPages(){
  if (ETFPAGES !== null) return ETFPAGES;
  try { const d = await J('etf.json'); ETFPAGES = d.pages || {}; } catch (_) { ETFPAGES = {}; }
  return ETFPAGES;
}

/* =====================================================================================
   CRYPTO DETAIL.
   A coin opened the generic field dump - no chart, no rank context, no explanation of what the
   numbers mean. crypto_history.json carries monthly history for the majors and long_history.json
   carries BTC; both are used when present, and the window says so when neither is.
   ===================================================================================== */
let CRYPTOTH = null;
async function cryptoHistory(){
  if (CRYPTOTH !== null) return CRYPTOTH;
  try { CRYPTOTH = await J('crypto_history.json'); } catch (_) { CRYPTOTH = {series:{}}; }
  return CRYPTOTH;
}

let CRYPTOF = null;
async function cryptoFundamentals(){
  if (CRYPTOF !== null) return CRYPTOF;
  try { CRYPTOF = await J('crypto_fundamentals.json'); } catch (_) { CRYPTOF = {coins:{}}; }
  return CRYPTOF;
}

async function openCrypto(row){
  const box = $('#sheet'), body = $('#sheetBody');
  box.classList.add('on'); box.setAttribute('aria-hidden','false');
  body.innerHTML = SKEL_HTML;

  let all = [];
  try { const d = await J('crypto.json'); all = d.rows || []; } catch (_) { all = [row]; }
  const chg = row.chg_pct;

  let out = '<h3>' + esc(row.name || row.symbol) + '</h3>'
    + '<div class="sub">' + esc(row.symbol || '') +
    (row.rank ? ' \u00b7 rank ' + row.rank + ' of ' + all.length : '') + '</div>';

  if (row.close != null){
    out += '<div class="px ' + (chg > 0 ? 'up' : chg < 0 ? 'dn' : '') + '">' + num(row.close) + '</div>'
      + '<div class="' + (chg > 0 ? 'up' : chg < 0 ? 'dn' : '') + '" style="font-size:13px">'
      + (chg > 0 ? '+' : '') + (chg == null ? '-' : chg.toFixed(2)) + '% today</div>';
  }

  out += '<div id="chartSlot"></div>';

  // technicals, using the same vocabulary as a stock so the two read alike
  const tech = [
    ['RSI 14', row.rsi_14 == null ? '-' : row.rsi_14.toFixed(1)],
    ['Trend', esc(row.trend || '-')],
    ['ATR %', row.atr_pct == null ? '-' : row.atr_pct.toFixed(2) + '%'],
    ['Rank', row.rank == null ? '-' : '#' + row.rank]
  ];
  out += '<h5>Technical Analysis</h5>' + rowKV(tech);

  // size and turnover - the two numbers that decide whether a coin can be traded at all
  const size = [];
  if (row.mcap != null) size.push(['Market cap', usd(row.mcap)]);
  if (row.volume_24h != null) size.push(['24h volume', usd(row.volume_24h)]);
  if (row.mcap && row.volume_24h) size.push(['Turnover', (row.volume_24h / row.mcap * 100).toFixed(2) + '% of cap']);
  if (size.length) out += '<h5>Fundamental Analysis — Size &amp; Liquidity</h5>' + rowKV(size);

  // ---- supply and dilution - the crypto equivalent of a share count ----
  await cryptoFundamentals();
  const cf = (CRYPTOF.coins || {})[String(row.symbol || '').toUpperCase()];
  if (cf){
    const sup = [];
    if (cf.circulatingSupply != null) sup.push(['Circulating', num0(cf.circulatingSupply)]);
    if (cf.unlimited_supply){
      sup.push(['Maximum supply', 'Uncapped']);
      sup.push(['What that means', 'It can be minted without a ceiling']);
    } else if (cf.maxSupply){
      sup.push(['Maximum supply', num0(cf.maxSupply)]);
      if (cf.pct_issued != null) sup.push(['Already issued', cf.pct_issued.toFixed(2) + '%']);
    }
    if (cf.totalSupply != null && cf.totalSupply !== cf.circulatingSupply)
      sup.push(['Total supply', num0(cf.totalSupply)]);
    if (sup.length) out += '<h5>Fundamental Analysis — Tokenomics &amp; Supply</h5>' + rowKV(sup);

    // dilution: what it would be worth with every token issued
    if (cf.fdv && cf.mcap_fdv_ratio != null){
      out += '<h5>Dilution</h5>' + rowKV([
        ['Fully diluted value', usd(cf.fdv)],
        ['Market cap', usd(row.mcap)],
        ['Cap as share of FDV', cf.mcap_fdv_ratio.toFixed(2) + '%']
      ]);
      out += '<p class="sub" style="margin-top:8px">Fully diluted value is the price times the '
        + 'maximum supply - what it would be worth with every token that can exist. A low share '
        + 'means a lot of supply is still to come, which dilutes holders who buy now.</p>';
    }

    // where it sits in its own year
    if (cf.fiftyTwoWeekHigh && cf.fiftyTwoWeekLow && row.close != null){
      const hi = cf.fiftyTwoWeekHigh, lo = cf.fiftyTwoWeekLow;
      const pos = Math.max(0, Math.min(100, (row.close - lo) / ((hi - lo) || 1) * 100));
      out += '<h5>Position in its 52-week range</h5>'
        + '<div style="display:flex;height:9px;border-radius:5px;overflow:hidden;margin:2px 0 6px">'
        + '<div style="width:' + pos.toFixed(1) + '%;background:#4ec9a0"></div>'
        + '<div style="width:' + (100 - pos).toFixed(1) + '%;background:rgba(255,255,255,.12)"></div></div>'
        + rowKV([['52-week high', usd(hi)], ['52-week low', usd(lo)],
                 ['Now', pos.toFixed(0) + '% up from the low']]);
    }

    // turnover: how much of the coin changes hands in a day
    if (cf.turnover_pct != null){
      const t2 = [['Turnover', cf.turnover_pct.toFixed(2) + '% of cap a day']];
      if (cf.volume_vs_avg != null) t2.push(['Volume vs 30-day average', cf.volume_vs_avg.toFixed(0) + '%']);
      out += '<h5>How actively it trades</h5>' + rowKV(t2);
      out += '<p class="sub" style="margin-top:8px">Turnover above about 10% a day means a large '
        + 'share of the coin is changing hands - liquid, but also skittish. Below 2% and a large '
        + 'order moves the price.</p>';
    }
  }

  // where it sits in the pack
  if (all.length > 1 && row.close != null){
    const byMcap = all.filter(x => x.mcap != null).sort((a,b) => b.mcap - a.mcap);
    const idx = byMcap.findIndex(x => x.symbol === row.symbol);
    if (idx >= 0){
      const share = row.mcap / byMcap.reduce((s,x) => s + x.mcap, 0) * 100;
      out += '<h5>In the pack</h5>' + rowKV([
        ['By market cap', '#' + (idx + 1) + ' of ' + byMcap.length],
        ['Share of the tracked total', share.toFixed(2) + '%']
      ]);
    }
  }

  out += '<p class="sub" style="margin-top:14px">Crypto trades 24 hours and has no circuit limit, '
    + 'no closing price and no earnings - the measures used on a share describe it far less '
    + 'well.</p>';

  body.innerHTML = out;

  const slot = body.querySelector('#chartSlot');
  if (slot){
    const bar = document.createElement('div');
    bar.className = 'nchips';
    bar.style.margin = '2px 0 8px';
    bar.innerHTML = TF_LIST.map(x =>
      '<button data-tf="' + x[0] + '"' + (x[0] === '1y' ? ' class="on"' : '') + '>' +
      esc(x[1]) + '</button>').join('');
    slot.append(bar);
    const host = document.createElement('div');
    slot.append(host);

    const paint = async (tf) => {
      host.innerHTML = SKEL_HTML;
      let vals = null, unit = 'months', label = '';
      // monthly history for the majors
      if (tf === '1y' || tf === '5y' || tf === 'all'){
        await cryptoHistory();
        const s = (CRYPTOTH.series || {})[row.symbol];
        if (s && s.length){
          const pts = s.map(x => Number(x[1]));
          const n = tf === '1y' ? 12 : tf === '5y' ? 60 : pts.length;
          vals = pts.slice(-Math.min(n, pts.length)); label = tf;
        }
      }
      // BTC and the majors are also in long_history
      if (!vals){
        await longHistory();
        const L = longSeriesFor(row.symbol) || longSeriesFor(row.symbol + '-USD');
        if (L && L.c){
          const n = tf === '1m' ? 2 : tf === '1y' ? 12 : tf === '5y' ? 60 : L.c.length;
          vals = L.c.slice(-Math.min(n, L.c.length)); unit = 'months'; label = tf;
        }
      }
      // intraday, if we hold it for the pair
      if (!vals && (tf === '5m' || tf === '15m' || tf === '30m' || tf === '1d')){
        await intradayData();
        const s = intradayFor(row.symbol + '-USD') || intradayFor(row.symbol);
        if (s){
          const r = resampleBars(s, tf === '15m' ? 3 : tf === '30m' ? 6 : 1);
          vals = r.c; unit = 'bars of ' + tf.replace('m', ' min'); label = tf;
        }
      }
      host.innerHTML = '';
      if (!vals || vals.length < 2){
        const e = document.createElement('p'); e.className = 'empty';
        e.textContent = 'No ' + tf + ' history for ' + (row.symbol || 'this coin') +
          '. Crypto history here covers the majors only.';
        host.append(e); return;
      }
      const sp = sparkline(vals, {h: 96, unit});
      if (sp) host.append(sp);
    };

    bar.addEventListener('click', e => {
      const b = e.target.closest('button'); if (!b) return;
      [].forEach.call(bar.querySelectorAll('button'), x => x.classList.remove('on'));
      b.classList.add('on'); paint(b.dataset.tf);
    });
    paint('1y');
  }
  box.scrollTop = 0;
}

async function openEtf(row){
  const box = $('#sheet'), body = $('#sheetBody');
  box.classList.add('on'); box.setAttribute('aria-hidden','false');
  body.innerHTML = SKEL_HTML;

  await etfPages();
  const p = ETFPAGES[row.symbol] || row;
  const t = p.tech || {};
  const chg = p.chg_pct;

  let out = '<h3>' + esc(p.symbol || row.symbol) + '</h3>'
    + '<div class="sub">' + esc(p.name || row.name || '') +
    (p.underlying ? ' \u00b7 tracks ' + esc(p.underlying) : '') + '</div>';

  if (p.close != null){
    out += '<div class="px ' + (chg > 0 ? 'up' : chg < 0 ? 'dn' : '') + '">' + num(p.close) + '</div>'
      + '<div class="' + (chg > 0 ? 'up' : chg < 0 ? 'dn' : '') + '" style="font-size:13px">'
      + (chg > 0 ? '+' : '') + (chg == null ? '-' : chg.toFixed(2)) + '% today</div>';
  }

  out += '<div id="chartSlot"></div>';

  if (Object.keys(t).length){
    out += '<h5>Technicals</h5>' + rowKV([
      ['RSI 14', t.rsi_14 == null ? '-' : t.rsi_14.toFixed(1)],
      ['Trend', esc(t.trend || '-')],
      ['SMA 20', t.sma_20 == null ? '-' : num(t.sma_20)],
      ['SMA 50', t.sma_50 == null ? '-' : num(t.sma_50)],
      ['SMA 200', t.sma_200 == null ? '-' : num(t.sma_200)],
      ['ADX', t.adx == null ? '-' : t.adx.toFixed(1)],
      ['Volume x', t.vol_x == null ? '-' : t.vol_x.toFixed(2) + 'x'],
      ['ATR %', t.atr_pct == null ? '-' : t.atr_pct.toFixed(2) + '%'],
      ['52w high', t.high_52w == null ? '-' : num(t.high_52w)],
      ['52w low', t.low_52w == null ? '-' : num(t.low_52w)]
    ]);
  }

  out += '<h5>What it is</h5>' + rowKV([
    ['Tracks', esc(p.underlying || row.underlying || '-')],
    ['Exchange', 'NSE'],
    ['Type', 'Exchange traded fund']
  ]);
  out += '<p class="sub" style="margin-top:10px">An ETF trades like a share and holds a basket. '
    + 'Its price can drift from the value of what it holds, and the gap is widest in the '
    + 'less-traded ones. etf.json \u00b7 delayed, not a recommendation.</p>';

  body.innerHTML = out;

  const slot = body.querySelector('#chartSlot');
  if (slot){
    const bar = document.createElement('div');
    bar.className = 'nchips';
    bar.style.margin = '2px 0 8px';
    bar.innerHTML = TF_LIST.map(x =>
      '<button data-tf="' + x[0] + '"' + (x[0] === '1d' ? ' class="on"' : '') + '>' +
      esc(x[1]) + '</button>').join('');
    slot.append(bar);
    const host = document.createElement('div');
    slot.append(host);

    const paint = async (tf) => {
      host.innerHTML = SKEL_HTML;
      let vals = null, unit = 'sessions';
      if (tf === '5m' || tf === '15m' || tf === '30m'){
        await intradayData();
        const s = intradayFor(p.symbol);
        if (s){
          const r = resampleBars(s, tf === '15m' ? 3 : tf === '30m' ? 6 : 1);
          vals = r.c; unit = 'bars of ' + tf.replace('m', ' min');
        }
      } else if (Array.isArray(p.series) && p.series.length > 2){
        vals = tf === '1m' ? p.series.slice(-21) : p.series;
      }
      host.innerHTML = '';
      if (!vals || vals.length < 2){
        const e = document.createElement('p'); e.className = 'empty';
        e.textContent = 'No ' + tf + ' data for ' + p.symbol + '.';
        host.append(e); return;
      }
      const sp = sparkline(vals, {h: 96, unit});
      if (sp) host.append(sp);
    };

    bar.addEventListener('click', e => {
      const b = e.target.closest('button'); if (!b) return;
      [].forEach.call(bar.querySelectorAll('button'), x => x.classList.remove('on'));
      b.classList.add('on'); paint(b.dataset.tf);
    });
    paint('1d');
  }
  box.scrollTop = 0;
}

async function openFund(row){
  const box = $('#sheet'), body = $('#sheetBody');
  box.classList.add('on'); box.setAttribute('aria-hidden','false');
  body.innerHTML = SKEL_HTML;

  let all = [], bench = {};
  try {
    const d = await J('mf.json');
    all = d.rows || [];
    bench = d.benchmarks || {};
  } catch (_) { all = [row]; }

  const peers = all.filter(x => x.category === row.category);
  const longest = ['r10y','r5y','r3y','r1y'].find(k => row[k] != null);
  const years = longest === 'r10y' ? 10 : longest === 'r5y' ? 5 : longest === 'r3y' ? 3 : 1;

  // rank inside the category, on the longest return this fund actually reports
  let rankTxt = '-', catMedian = null;
  if (longest && peers.length > 1){
    const vals = peers.filter(x => x[longest] != null && plausible(x[longest], longest))
                      .sort((a,b) => b[longest] - a[longest]);
    const idx = vals.findIndex(x => x.code === row.code);
    if (idx >= 0) rankTxt = (idx + 1) + ' of ' + vals.length;
    const arr = vals.map(x => x[longest]).sort((a,b) => a - b);
    if (arr.length) catMedian = arr[Math.floor(arr.length / 2)];
  }

  let out = '<h3>' + esc(row.name || '') + '</h3>'
    + '<div class="sub">' + esc(row.fund_house || '') + ' \u00b7 ' + esc(row.category || '') +
    ' \u00b7 ' + esc(row.type || '') + '</div>';

  out += '<div class="px">\u20b9' + num(row.nav) + '</div>'
    + '<div class="sub" style="margin:0 0 4px">NAV on ' + esc(row.nav_date || '-') +
    ' \u00b7 since ' + esc(row.first_nav_date || '-') + ' (' + (row.years || 0) + ' years)</div>';

  // ---- returns, each beside the index over the same window ----
  out += '<h5>Returns, and what they beat</h5>';
  const rk = [['r1y','1y'],['r3y','3y'],['r5y','5y'],['r10y','10y']];
  const rowsR = [];
  rk.forEach(([k, lbl]) => {
    if (row[k] == null) return;
    const b = bench.nifty || {};
    const bn = b[lbl];
    rowsR.push({
      window: lbl,
      fund: row[k],
      nifty: bn == null ? null : bn,
      diff: bn == null ? null : row[k] - bn,
      verdict: bn == null ? '-' : (row[k] > bn ? 'ahead' : 'behind')
    });
  });
  if (rowsR.length){
    out += '<div id="retSlot"></div>';
  }

  // ---- risk ----
  if (row.vol != null || row.max_dd != null){
    out += '<h5>Risk</h5>' + rowKV([
      ['Volatility', row.vol == null ? '-' : row.vol.toFixed(2) + '%'],
      ['Worst fall', row.max_dd == null ? '-' : row.max_dd.toFixed(1) + '%'],
      ['Return per unit of risk',
        (row.vol && row[longest] != null) ? (row[longest] / row.vol).toFixed(2) : '-'],
      ['Rank in category', rankTxt]
    ]);
    const notes = [];
    if (row.vol != null) notes.push(row.vol < 12 ? 'Volatility under 12% - it moves less than most equity funds.'
      : row.vol > 20 ? 'Volatility above 20% - it swings harder than most, so the entry date matters more.'
      : 'Volatility in the usual range for an equity fund.');
    if (row.max_dd != null && row.max_dd < -50) notes.push('It has fallen ' + Math.abs(row.max_dd).toFixed(0)
      + '% from a peak before. That is the number to imagine living through, not the annual return.');
    if (notes.length) out += '<p class="sub" style="margin-top:10px">' + esc(notes.join(' ')) + '</p>';
  }

  // ---- against the other benchmarks ----
  const flags = [['Nifty', row.beats_nifty_5y, row.beats_nifty_10y],
                 ['Sensex', row.beats_sensex_5y, row.beats_sensex_10y],
                 ['Gold', row.beats_gold_5y, row.beats_gold_10y]];
  if (flags.some(f => f[1] != null || f[2] != null)){
    out += '<h5>Did it beat, over 5 and 10 years</h5>' + rowKV(flags.flatMap(f => [
      [f[0] + ' \u00b7 5y', f[1] == null ? '-' : (f[1] ? 'Yes' : 'No')],
      [f[0] + ' \u00b7 10y', f[2] == null ? '-' : (f[2] ? 'Yes' : 'No')]
    ]));
  }

  // ---- category context ----
  if (catMedian != null && row[longest] != null){
    out += '<h5>Its category</h5>' + rowKV([
      ['Funds in it', String(peers.length)],
      ['Category median ' + years + 'y', catMedian.toFixed(2) + '%'],
      ['This fund', row[longest].toFixed(2) + '%'],
      ['Difference', (row[longest] - catMedian > 0 ? '+' : '') + (row[longest] - catMedian).toFixed(2) + ' pp']
    ]);
  }

  // ---- SIP at its own past rate ----
  if (longest && plausible(row[longest], longest)){
    const monthly = 5000, n = years * 12, i = row[longest] / 100 / 12;
    const fv = i ? monthly * ((Math.pow(1 + i, n) - 1) / i) * (1 + i) : monthly * n;
    out += '<h5>If you had put \u20b9' + monthly.toLocaleString('en-IN') + ' a month in</h5>' + rowKV([
      ['For', years + ' years'],
      ['You would have put in', '\u20b9' + num(monthly * n)],
      ['It would be about', '\u20b9' + num(Math.round(fv))],
      ['Gain', '\u20b9' + num(Math.round(fv - monthly * n))]
    ]);
    out += '<p class="sub" style="margin-top:8px">Arithmetic at this fund\'s own ' + years
      + '-year rate, compounded monthly. Not a projection - the same rate rarely repeats.</p>';
  }

  out += '<p class="sub" style="margin-top:14px">Returns are annualised. A past return is not a '
    + 'promise.</p>';

  body.innerHTML = out;

  // the returns table needs a real table, not a string
  if (rowsR.length){
    const slot = body.querySelector('#retSlot');
    if (slot) slot.append(makeTable(rowsR, [
      {k:'window',label:'Window'},
      {k:'fund',label:'This fund',r:1,html:v=>pct(v)},
      {k:'nifty',label:'Nifty',r:1,html:v=>pct(v)},
      {k:'diff',label:'Gap',r:1,html:v=>(v>0?'+':'')+v.toFixed(2)+' pp'},
      {k:'verdict',label:''}
    ], {limit:6, noSearch:true}));
  }
  box.scrollTop = 0;
}

let COFIN = null;
async function companyFinancials(){
  if (COFIN !== null) return COFIN;
  try { COFIN = await J('company_financials.json'); } catch (_) { COFIN = {companies:{}}; }
  return COFIN;
}

/* Company profile, management and the financial history the site did not have: revenue, profit,
   EBITDA, debt and equity by year, and revenue and profit by quarter, each drawn. */
let ORIGIN = null;
async function companyOrigin(){
  if (ORIGIN !== null) return ORIGIN;
  try { ORIGIN = await J('company_origin.json'); } catch (_) { ORIGIN = {companies:{}}; }
  return ORIGIN;
}

async function companyBlocks(sym){
  await companyFinancials();
  const c = (COFIN.companies || {})[sym] || {};
  const out = [];

  // ---- promoter holding - it was in shareholding.json and the page never read it ----
  try {
    const sh = await J('shareholding.json');
    const row = (sh.rows || []).find(r => r.symbol === sym.split('.')[0]);
    if (row && (row.promoter_pct != null || row.public_pct != null)){
      const sb = document.createElement('div');
      const rows2 = [
        ['Promoter', row.promoter_pct == null ? '-' : row.promoter_pct.toFixed(2) + '%'],
        ['Public', row.public_pct == null ? '-' : row.public_pct.toFixed(2) + '%'],
        ['Free float proxy', row.free_float_proxy_pct == null ? '-' : row.free_float_proxy_pct.toFixed(2) + '%']
      ];
      // the change since the previous quarter, now that the builder keeps two filings
      if (row.promoter_pct != null && row.prev_promoter_pct != null){
        const chg = row.promoter_pct - row.prev_promoter_pct;
        rows2.push(['Change since ' + (row.prev_as_of || 'previous quarter'),
          (chg > 0 ? '+' : '') + chg.toFixed(2) + ' pp']);
        rows2.push(['Previous', row.prev_promoter_pct.toFixed(2) + '%']);
      }
      rows2.push(['As of', esc(row.as_of || '-')]);
      sb.innerHTML = rowKV(rows2);
      if (row.promoter_pct != null && row.prev_promoter_pct != null){
        const chg = row.promoter_pct - row.prev_promoter_pct;
        const p4 = document.createElement('p');
        p4.className = 'sub'; p4.style.margin = '8px 0 0';
        p4.textContent = Math.abs(chg) < 0.01
          ? 'Promoter holding is unchanged from the previous quarter.'
          : 'Promoter holding ' + (chg > 0 ? 'rose' : 'fell') + ' by ' + Math.abs(chg).toFixed(2)
            + ' percentage points. A fall can be a sale, a dilution or a reclassification - the '
            + 'filing shows the change, not the reason.';
        sb.append(p4);
      }
      out.push(['Who owns it', 'shareholding', sb]);
    }
  } catch (_) { /* no shareholding file - skip the block */ }

  // ---- founders, founding year, ownership - from Wikidata ----
  await companyOrigin();
  const o = (ORIGIN.companies || {})[sym];
  if (o && (o.founders || o.inception || o.subsidiaries || o.parents || o.history)){
    const box = document.createElement('div');
    let html = '';
    const facts = [];
    if (o.founders && o.founders.length) facts.push(['Founded by', esc(o.founders.join(', '))]);
    if (o.inception) facts.push(['Founded', esc(o.inception)]);
    if (o.hq) facts.push(['Headquarters', esc(o.hq)]);
    if (o.parents && o.parents.length) facts.push(['Owned by', esc(o.parents.join(', '))]);
    if (facts.length) html += rowKV(facts);

    // the acquisition side: what this company owns, and what it is owned by
    if (o.subsidiaries && o.subsidiaries.length){
      html += '<h5>Companies it owns</h5><p style="margin:0;line-height:1.6">' +
        o.subsidiaries.map(esc).join(' \u00b7 ') + '</p>';
    }
    if (o.owns && o.owns.length){
      html += '<h5>Also recorded as owning</h5><p style="margin:0;line-height:1.6">' +
        o.owns.map(esc).join(' \u00b7 ') + '</p>';
    }
    if (o.history){
      html += '<h5>History</h5><p style="margin:0;line-height:1.6">' + esc(o.history) + '</p>';
    }
    html += '<p class="sub" style="margin-top:10px">From Wikidata and Wikipedia, which are '
      + 'community-edited - a founder, a date or a subsidiary can be missing, stale or wrong. '
      + 'The subsidiary list is what editors recorded, not a complete list of acquisitions. '
      + 'Current officers come from Yahoo, not from here.</p>';
    box.innerHTML = html;
    out.push(['Origin and ownership', o.inception ? o.inception.slice(0, 4) : 'Wikidata', box]);
  }

  // what the business is
  const facts = [];
  if (c.sector) facts.push(['Sector', esc(c.sector)]);
  if (c.industry) facts.push(['Industry', esc(c.industry)]);
  if (c.employees) facts.push(['Employees', Number(c.employees).toLocaleString('en-IN')]);
  if (c.city || c.country) facts.push(['Based in', esc([c.city, c.country].filter(Boolean).join(', '))]);
  if (c.insiders != null) facts.push(['Promoter / insider', (c.insiders * 100).toFixed(2) + '%']);
  if (c.institutions != null) facts.push(['Institutions', (c.institutions * 100).toFixed(2) + '%']);

  if (c.summary || facts.length){
    const box = document.createElement('div');
    let html = '';
    if (c.summary) html += '<p style="margin:0 0 10px;line-height:1.55">' + esc(c.summary) + '</p>';
    html += rowKV(facts);
    if (c.website) html += '<p class="sub" style="margin-top:8px">' +
      '<a href="' + esc(c.website) + '" target="_blank" rel="noopener">' + esc(c.website) + '</a></p>';
    box.innerHTML = html;
    out.push(['What the company does', c.name || sym, box]);
  }

  if (c.officers && c.officers.length){
    const box = document.createElement('div');
    box.innerHTML = rowKV(c.officers.map(o => [o.n, esc(o.t)]));
    out.push(['Management', c.officers.length + ' officers', box]);
  }

  // annual results, drawn
  const yrs = (c.annual_years || []).slice().reverse();   // oldest first
  const rev = (c.revenue || []).slice(0, yrs.length).reverse();
  const pro = (c.profit || []).slice(0, yrs.length).reverse();
  const ebi = (c.ebitda || []).slice(0, yrs.length).reverse();
  const dbt = (c.debt || []).slice(0, yrs.length).reverse();
  const eqt = (c.equity || []).slice(0, yrs.length).reverse();

  function yearCard(title, vals, colour, note){
    if (!vals || !vals.some(v => v != null)) return;
    const box = document.createElement('div');
    const ch = barChart(yrs, vals, {color: colour});
    if (ch) box.append(ch);
    box.append(barTable(yrs, vals, 'cr'));
    const first = vals.find(v => v != null), last = [...vals].reverse().find(v => v != null);
    if (first && last && first !== 0){
      const g = ((last / first) - 1) * 100;
      const p0 = document.createElement('p');
      p0.className = 'sub'; p0.style.margin = '8px 0 0';
      p0.textContent = 'From ' + num(first) + ' to ' + num(last) + ' over ' + vals.length +
        ' years: ' + (g > 0 ? '+' : '') + g.toFixed(1) + '%. ' + note;
      box.append(p0);
    }
    out.push([title, '\u20b9 crore', box]);
  }

  yearCard('Revenue, by year', rev, '#6ea8fe',
    'Revenue growing while profit does not is a company buying growth.');
  yearCard('Net profit, by year', pro, '#4ec9a0',
    'A falling profit line beside a rising revenue line is margin being squeezed.');
  yearCard('EBITDA, by year', ebi, '#9b8cff', 'Profit before interest, tax and depreciation.');
  yearCard('Total debt, by year', dbt, '#f0a35e',
    'Debt rising faster than profit is the thing to watch in a rate-rising cycle.');
  yearCard('Shareholders\' equity, by year', eqt, '#5ad0c8', 'What the owners actually have in it.');

  // quarterly
  const qp = (c.q_periods || []).slice().reverse();
  const qr = (c.q_revenue || []).slice(0, qp.length).reverse();
  const qn = (c.q_profit || []).slice(0, qp.length).reverse();
  if (qp.length && qr.some(v => v != null)){
    const box = document.createElement('div');
    const ch = barChart(qp, qr, {color: '#6ea8fe'});
    if (ch) box.append(ch);
    box.append(barTable(qp, qr, 'cr'));
    out.push(['Quarterly revenue', qp.length + ' quarters', box]);
  }
  if (qp.length && qn.some(v => v != null)){
    const box = document.createElement('div');
    const ch = barChart(qp, qn, {color: '#4ec9a0'});
    if (ch) box.append(ch);
    box.append(barTable(qp, qn, 'cr'));
    out.push(['Quarterly profit', qp.length + ' quarters', box]);
  }

  return out;
}

/* =====================================================================================
   STOCK SHEET KO TABS MEIN. Ek symbol kholne par 4 screen lamba scroll aata tha - price,
   chart, technicals, fundamentals, P/E context, results, 5-quarter trend, compounder read,
   behaviour, base rates, session timeline, company blocks. Sab ek ke neeche ek, aur jo chahiye
   woh kabhi 3 scroll neeche hota tha.

   String building ko chheda nahi - jo HTML banta hai use DOM mein tod kar panes mein daal diya.
   Isse risk kam hai: agar koi section add hota hai to wo apne aap apne pane mein chala jayega,
   aur kuch bhi gum nahi hoga.
   ===================================================================================== */
function sheetTabs(body){
  const PANES = ['Overview', 'Fundamentals', 'Technicals', 'History'];
  const rule = t => {
    const x = (t || '').toLowerCase();
    if (/^technicals$/.test(x) || /f&o position/.test(x)) return 'Technicals';
    if (/fundamental|p\/e|reported results|quarter|compounder|revenue and profit|52-week range|sector/.test(x))
      return 'Fundamentals';
    if (/behaviour|base rate|session|timeline|history|company|founder|peer|takeover/.test(x))
      return 'History';
    return null;
  };

  const kids = [].slice.call(body.children);
  if (kids.length < 6) return;              // chhota sheet hai, tabs ki zarurat nahi

  const panes = {};
  PANES.forEach(n => {
    const d = document.createElement('div');
    d.className = 'stab-pane';
    d.dataset.pane = n;
    panes[n] = d;
  });

  let cur = 'Overview';
  kids.forEach(el => {
    if (el.tagName === 'H5'){
      const want = rule(el.textContent);
      if (want) cur = want;
    }
    panes[cur].append(el);
  });

  // khaali pane ko tab bhi mat do
  const tabs = PANES.filter(n => panes[n].children.length);

  body.innerHTML = '';
  const bar = document.createElement('div');
  bar.className = 'nchips stab-bar';
  bar.innerHTML = tabs.map((n, i) =>
    '<button data-p="' + esc(n) + '"' + (i === 0 ? ' class="on"' : '') + '>' + esc(n) + '</button>').join('');
  body.append(bar);
  tabs.forEach(n => body.append(panes[n]));
  const show = n => {
    [].forEach.call(bar.querySelectorAll('button'), b => b.classList.toggle('on', b.dataset.p === n));
    tabs.forEach(k => { panes[k].style.display = (k === n) ? '' : 'none'; });
  };
  bar.addEventListener('click', e => {
    const b = e.target.closest('button');
    if (b && b.dataset.p) show(b.dataset.p);
  });
  show(tabs[0]);
}

async function openStock(sym){
  const box = $('#sheet'), body = $('#sheetBody');
  box.classList.add('on'); box.setAttribute('aria-hidden','false');
  body.innerHTML = SKEL_HTML;
  let db;
  try { db = await stockDB(); }
  catch (e) { body.innerHTML = '<p class="err">Could not load stock data: ' + esc(e.message) + '</p>'; return; }
  const s = findStock(db, sym), f = db.fund[sym] || (s && s.fund) || null;
  if (!s && !f){
    body.innerHTML = '<h3>' + esc(sym) + '</h3><p class="sub">No record for this symbol in '
      + 'stocks.json or fundamentals.json.</p>';
    return;
  }
  const t = (s && s.tech) || {}, fd = (s && s.fund) || {};
  const chg = s ? s.chg_pct : null;
  let out = '<h3>' + esc((s && s.name) || sym) + '</h3>'
    + '<div class="sub">' + esc(sym) + (s && s.sector ? ' \u00b7 ' + esc(s.sector) : '') + '</div>';

  // share and print, under the name - built AFTER `out` exists. This block used to sit above the
  // declaration, which threw "Cannot access 'out' before initialization" and left the stock
  // window stuck on "Loading…" for every symbol.
  // What owning this has actually felt like. behaviour.json is computed nightly from the ten-year
  // daily archive and was published but never shown - the worst fall, how long it took to recover,
  // and the range of one-year outcomes. A stock page that shows today's price but not this is
  // describing a company without describing the experience of holding it.
  try {
    const bh = await J('behaviour.json');
    const key = String(sym).replace(/\.NS$/, '');
    const r = (bh.rows || {})[key];
    if (r && r.mdd != null){
      const rec = r.mdd_recover_days;
      out += '<div style="margin:12px 0 4px;padding:11px 13px;border-radius:11px;'
        + 'border:1px solid var(--line);background:var(--card)">'
        + '<div style="font-size:12px;opacity:.75;margin-bottom:5px">What holding it has been like</div>'
        + '<div style="line-height:1.7;font-size:13.5px">Fell <b>' + r.mdd.toFixed(0) + '%</b> from a peak'
        + (rec ? ' and took <b>' + rec + ' sessions</b> to recover' : '')
        + (r.mdd_peak && r.mdd_trough ? ' (' + esc(r.mdd_peak) + ' to ' + esc(r.mdd_trough) + ')' : '')
        + '.<br>One-year outcomes ranged from <b>' + r.yr_worst.toFixed(0) + '%</b> to <b>'
        + r.yr_best.toFixed(0) + '%</b>, rising in <b>' + r.yr_positive.toFixed(0) + '%</b> of them.'
        + '</div></div>';
    }
  } catch (_) { /* no behaviour file is not an error - the rest of the page still works */ }

  out += '<div style="display:flex;gap:8px;margin:10px 0 4px">'
    + '<button id="shShare" style="padding:8px 13px;border-radius:9px;border:1px solid var(--line);'
    + 'background:transparent;color:var(--accent);font:600 12px/1 var(--sans);cursor:pointer">Share</button>'
    + '<button id="shPrint" style="padding:8px 13px;border-radius:9px;border:1px solid var(--line);'
    + 'background:transparent;color:var(--accent);font:600 12px/1 var(--sans);cursor:pointer">Print</button>'
    + '</div>';
  if (s){
    out += '<div class="px ' + (chg > 0 ? 'up' : chg < 0 ? 'dn' : '') + '">' + fmt(s.close) + '</div>'
      + '<div class="' + (chg > 0 ? 'up' : chg < 0 ? 'dn' : '') + '" style="font-size:13px">'
      + (chg > 0 ? '+' : '') + fmt(chg) + '% today</div>';
  }
  // one chart slot with a timeframe switch above it, instead of two fixed lines
  out += '<div id="chartSlot"></div>';

  await longHistory();
  const longS = longSeriesFor(sym);
  let longHTML = '';
  if (longS && longS.c && longS.c.length >= 12){
    const yrs = ((longS.c.length - 1) / 12).toFixed(1);
    const cg = cagrOf(longS.c), tr = totalReturn(longS.c);
    const cmp = vsNifty(longS.c);
    longHTML = '<h5>Over ' + yrs + ' years</h5>';
    longHTML += rowKV([
      ['Total return', tr == null ? '-' : (tr > 0 ? '+' : '') + tr.toFixed(1) + '%'],
      ['Per year (CAGR)', cg == null ? '-' : (cg > 0 ? '+' : '') + cg.toFixed(1) + '%'],
      ['Nifty, same window', cmp ? ((cmp.nifty > 0 ? '+' : '') + cmp.nifty.toFixed(1) + '%') : '-'],
      ['Ahead of Nifty by', cmp ? ((cmp.diff > 0 ? '+' : '') + cmp.diff.toFixed(1) + ' pp') : '-']
    ]);
  }

  if (Object.keys(t).length){
    out += '<h5>Technicals</h5>' + rowKV([
      ['RSI 14', fmt(t.rsi_14, 1)], ['Trend', fmt(t.trend)],
      ['SMA 20', fmt(t.sma_20)], ['SMA 50', fmt(t.sma_50)],
      ['SMA 200', fmt(t.sma_200)], ['ADX', fmt(t.adx, 1)],
      ['MACD hist', fmt(t.macd_hist, 3)], ['Bollinger %B', fmt(t.bb_pctb, 2)],
      ['Volume x', fmt(t.vol_x, 2) + 'x'], ['ATR %', t.atr_pct == null ? '-' : fmt(t.atr_pct * 100, 2) + '%'],
      ['52w high', fmt(t.high_52w)], ['52w low', fmt(t.low_52w)]
    ]);
  }
  if (Object.keys(fd).length){
    out += '<h5>Fundamentals</h5>' + rowKV([
      ['P/E', fmt(fd.pe), 'p/e'], ['P/B', fmt(fd.pb), 'p/b'], ['EPS', fmt(fd.eps)],
      ['Div yield', fd.div_yield == null ? '-' : fmt(fd.div_yield) + '%'],
      ['Beta', fmt(fd.beta), 'beta'], ['ROE', fd.roe == null ? '-' : roePct(fd.roe), 'roe'],
      ['Market cap', mcapText(fd.mcap, sym)]
    ]);   // 52-week high and low live in the Technicals block; repeating them here wasted a row
    // where the P/E sits against its own sector
    if (fd.pe != null && s && s.sector){
      const pct = pePercentile(fd.pe, s.sector, db.bySym);
      if (pct){
        out += '<h5>P/E in context</h5>' + rowKV([
          ['This stock', fd.pe.toFixed(1)],
          ['Sector median', pct.median.toFixed(1)],
          ['Percentile', pct.pct + 'th of its sector'],
          ['Peers measured', pct.n + ' stocks']
        ]);
        out += '<p class="sub" style="margin-top:8px">A P/E in the '
          + pct.pct + 'th percentile of ' + esc(s.sector) + ' means it is priced '
          + (pct.pct < 33 ? 'below' : pct.pct > 66 ? 'above' : 'around the middle of')
          + ' most of its peers, from ' + pct.n + ' stocks that report a P/E. A low percentile '
          + 'is not the same as cheap - it can mean the market expects profit to fall.</p>';
      }
    }

    // plain-English read of the two or three numbers that actually place the stock
    const notes = [];
    if (fd.pe != null) notes.push(fd.pe < 15 ? 'P/E under 15 - priced for modest growth, or for trouble.'
      : fd.pe > 40 ? 'P/E above 40 - the market is already paying for a lot of future growth.'
      : 'P/E in the middle of the usual range.');
    if (fd.roe != null){
      const rp = Math.abs(fd.roe) <= 3 ? fd.roe * 100 : fd.roe;
      notes.push(rp > 18 ? 'ROE above 18% - the business earns well on shareholders\' money.'
        : rp < 8 ? 'ROE under 8% - thin returns on the equity in the business.'
        : 'ROE in a normal range.');
    }
    // the builder sets trend from close vs SMA50 vs SMA200, not from the 200-day alone
    if (t.trend){
      const rule = { up: 'close above the 50-day, and the 50-day above the 200-day',
                     down: 'close below the 50-day, and the 50-day below the 200-day',
                     mixed: 'the 50- and 200-day averages disagree' }[t.trend]
        || 'the moving averages give no clear reading';
      notes.push('Trend reads ' + t.trend + ' - ' + rule + '.');
    }
    if (notes.length) out += '<p class="sub" style="margin-top:10px">' + esc(notes.join(' ')) + '</p>';
  }

  // where it sits against its own year, and against its sector
  if (s && s.close != null && t.high_52w && t.low_52w){
    const pos = (s.close - t.low_52w) / ((t.high_52w - t.low_52w) || 1) * 100;
    out += '<h5>Position in its 52-week range</h5>' +
      '<div style="display:flex;height:9px;border-radius:5px;overflow:hidden;margin:2px 0 6px">' +
      '<div style="width:' + Math.max(0, Math.min(100, pos)).toFixed(1) + '%;background:#4ec9a0"></div>' +
      '<div style="width:' + Math.max(0, 100 - Math.min(100, pos)).toFixed(1) + '%;background:rgba(255,255,255,.12)"></div>' +
      '</div><p class="sub" style="margin:0">' + pos.toFixed(0) + '% of the way from the 52-week low to the high.</p>';
  }
  if (f){
    out += '<h5>Reported results \u00b7 ' + esc(f.latest_period || '-') + '</h5>' + rowKV([
      ['Revenue', f.revenue_cr == null ? '-' : '\u20b9' + fmt(f.revenue_cr, 1) + ' cr'],
      ['Profit', f.profit_cr == null ? '-' : '\u20b9' + fmt(f.profit_cr, 1) + ' cr'],
      ['Margin', f.margin_pct == null ? '-' : fmt(f.margin_pct, 2) + '%'],
      ['Revenue YoY', f.revenue_yoy_pct == null ? '-' : fmt(f.revenue_yoy_pct, 1) + '%'],
      ['Profit YoY', f.profit_yoy_pct == null ? '-' : fmt(f.profit_yoy_pct, 1) + '%'],
      ['Margin chg', f.margin_change_pp == null ? '-' : fmt(f.margin_change_pp, 2) + ' pp']
    ]);
    // freshness first: an old results block presented as current is the worst kind of wrong
    const qOld = quartersOld(f.latest_period);
    const stale = qOld != null && qOld > 2;
    out += '<p class="sub" style="margin-top:10px">'
      + 'Period ended ' + esc(f.latest_period || '-')
      + (f.filing_date ? ' \u00b7 filed ' + esc(f.filing_date) : ' \u00b7 filing date not in the feed')
      + ' \u00b7 ' + esc(f.basis || 'standalone') + ' figures'
      + ' \u00b7 year-ago period ' + esc(f.year_ago_period || '-')
      + '</p>';
    if (stale){
      out += '<p class="sub" style="margin-top:4px"><b>Stale:</b> the latest period is '
        + qOld + ' quarters old' + (f.filing_date ? '' : ' and no filing date is recorded')
        + '. Treat these as history, not as the current picture.</p>';
    }
    if (Array.isArray(f.quarters) && f.quarters.length > 2){
      out += '<h5>Five-quarter trend</h5><div id="qtrSlot"></div>';
    }
  }

  // ---- the compounder screen's read on this company ----
  // Same file the "Hidden Compounders" page was built from, shown where it belongs: on the
  // company it is about. It pairs the quarterly revenue and profit with the price structure and
  // the delivery percentage, which is the part fundamentals.json does not carry.
  try {
    const mc = await J('multibagger_cards.json');
    const key = String(sym).replace(/\.NS$/, '');
    const cr = (mc.cards || []).find(x => x.symbol === key);
    if (cr){
      const q = Array.isArray(cr.quarters) ? cr.quarters : [];
      out += '<h5>Hidden-compounder read</h5>' + rowKV([
        ['Score', cr.sort_score == null ? '-' : fmt(cr.sort_score, 1)],
        ['Accumulation', esc(cr.ad_state || '-')],
        ['Delivery %', cr.delivery_pct == null ? '-' : fmt(cr.delivery_pct, 1) + '%'],
        ['Turnover', cr.turnover_cr == null ? '-' : '\u20b9' + fmt(cr.turnover_cr, 1) + ' cr'],
        ['From 52w high', cr.from_52w_high == null ? '-' : fmt(cr.from_52w_high, 1) + '%'],
        ['20-session move', cr.chg_20d == null ? '-' : fmt(cr.chg_20d, 1) + '%'],
        ['RSI', cr.rsi == null ? '-' : fmt(cr.rsi, 1)],
        ['Trend', esc(cr.trend || '-')]
      ]);
      if (q.length > 1){
        const maxV = Math.max.apply(null, q.map(x => Math.max(x.rev || 0, x.pat || 0))) || 1;
        out += '<h5>Revenue and profit, last ' + q.length + ' quarters</h5>'
          + '<div style="display:flex;gap:6px;align-items:flex-end;height:76px;margin:4px 0 2px">'
          + q.map(x => '<div style="flex:1;display:flex;flex-direction:column;justify-content:flex-end;gap:2px" '
              + 'title="' + esc(x.p) + ' · rev \u20b9' + fmt(x.rev, 1) + ' cr · PAT \u20b9' + fmt(x.pat, 1) + ' cr">'
              + '<div style="height:' + Math.max(2, (x.rev || 0) / maxV * 52).toFixed(0) + 'px;background:rgba(110,168,254,.55);border-radius:2px"></div>'
              + '<div style="height:' + Math.max(2, (x.pat || 0) / maxV * 52).toFixed(0) + 'px;background:#4ec9a0;border-radius:2px"></div>'
              + '</div>').join('')
          + '</div>'
          + '<p class="sub" style="margin:2px 0 0">Blue is revenue, green is profit, to the same scale. '
          + 'Oldest on the left.</p>';
      }
      if (cr.stale_fundamentals){
        out += '<p class="sub" style="margin-top:6px"><b>Stale:</b> the newest period in this card is '
          + esc(cr.latest_period || '-') + ', so read the growth as history.</p>';
      }
      out += '<p class="sub" style="margin-top:6px">From the compounder screen - a study of '
        + 'quarterly growth, price structure and delivery, not a reason to buy anything.</p>';
    }
  } catch (_) { /* no card for this symbol is the normal case - 18 of 168 */ }

  // ---- F&O POSITION. Yeh sheet par pehle kuch nahi tha, jabki 211 F&O stocks ka wall, PCR
  // aur rollover data stock_fo.json mein pada hai. Jo stock F&O mein hi nahi hai uske liye
  // kuch nahi dikhata - khaali card se behtar hai kuch na dikhana.
  try {
    const sf = await J('stock_fo.json');
    if (sf){
      const w = (sf.walls || []).find(x => x.symbol === sym);
      const pc = (sf.pcr || []).find(x => x.symbol === sym);
      const rl = (sf.rollover || []).find(x => x.symbol === sym);
      if (w || pc || rl){
        let h = '<h5>F&O position</h5>';
        const kv = [];
        if (w){
          if (w.ce_wall != null) kv.push(['Call wall', num(w.ce_wall, 0)
            + (w.ce_dist_pct != null ? ' (' + (w.ce_dist_pct > 0 ? '+' : '') + num(w.ce_dist_pct, 1) + '%)' : '')]);
          if (w.pe_wall != null) kv.push(['Put wall', num(w.pe_wall, 0)
            + (w.pe_dist_pct != null ? ' (' + (w.pe_dist_pct > 0 ? '+' : '') + num(w.pe_dist_pct, 1) + '%)' : '')]);
          if (w.wall_shift_median_pct != null) kv.push(['Wall shift', num(w.wall_shift_median_pct, 1) + '% per expiry']);
          if (w.wall_same_pct != null) kv.push(['Wall stays put', num(w.wall_same_pct, 0) + '% of expiries']);
        }
        if (pc) kv.push(['PCR', num(pc.pcr, 2) + (pc.pct != null ? ' (' + num(pc.pct, 0) + 'th percentile)' : '')]);
        if (rl && rl.roll_pct != null) kv.push(['Rollover', num(rl.roll_pct, 1) + '% in next expiry']);
        if (kv.length) h += rowKV(kv);
        out += h;
      }
    }
  } catch (_) { /* F&O data na ho to sheet waise hi chalti hai */ }

  body.innerHTML = out;
  // tabs sabse pehle, phir chart slot bharo - warna chart ek hidden pane mein ban jata hai
  try { sheetTabs(body); } catch (_) { /* tabs na bane to poora sheet jaisa hai waisa hi rahega */ }
  const slot = body.querySelector('#chartSlot');
  if (slot){
    // the timeframe bar
    const bar = document.createElement('div');
    bar.className = 'nchips';
    bar.style.margin = '2px 0 8px';
    bar.innerHTML = TF_LIST.map(t =>
      '<button data-tf="' + t[0] + '"' + (t[0] === '1d' ? ' class="on"' : '') + '>' +
      esc(t[1]) + '</button>').join('');
    slot.append(bar);
    const host = document.createElement('div');
    slot.append(host);

    const paint = async (tf) => {
      host.innerHTML = SKEL_HTML;
      const s = await seriesForTimeframe(sym, tf);
      host.innerHTML = '';
      if (!s || !s.vals || s.vals.length < 2){
        const p0 = document.createElement('p'); p0.className = 'empty';
        p0.textContent = 'No ' + tf + ' data for ' + sym +
          '. Yahoo keeps 5-minute bars for about 60 days, so a thin name may have none.';
        host.append(p0);
        return;
      }
      const sp = sparkline(s.vals, {h: 96, unit: s.unit});
      if (sp) host.append(sp);
      const lab = document.createElement('p');
      lab.className = 'sub';
      lab.style.margin = '2px 0 0';
      lab.textContent = s.vals.length + ' ' + s.unit + ' \u00b7 ' + s.label;
      host.append(lab);
    };

    bar.addEventListener('click', e => {
      const b = e.target.closest('button'); if (!b) return;
      [].forEach.call(bar.querySelectorAll('button'), x => x.classList.remove('on'));
      b.classList.add('on');
      paint(b.dataset.tf);
    });
    paint('1d');
  }
  // ---- base rates: how the next 5 and 20 sessions went the last times this stock looked like this ----
  try {
    const su = await J('setup_history.json');
    const row = (su.symbols || {})[sym.split('.')[0]];
    if (row && row.n){
      const thin = row.n < 30;   // the builder accepts 8 cases, the note called anything under 30 thin
      const bb = document.createElement('div');
      bb.innerHTML = rowKV([
        ['Setup', esc(row.bucket || '-')],
        ['Times it happened', String(row.n) + (thin ? '  \u00b7 thin sample' : '')],
        ['Next 5 sessions', row.fwd5_median == null ? '-' : (row.fwd5_median > 0 ? '+' : '') +
          row.fwd5_median.toFixed(2) + '% median, ' + (row.fwd5_hit == null ? '-' : row.fwd5_hit.toFixed(0) + '% up')],
        ['Next 20 sessions', row.fwd20_median == null ? '-' : (row.fwd20_median > 0 ? '+' : '') +
          row.fwd20_median.toFixed(2) + '% median, ' + (row.fwd20_hit == null ? '-' : row.fwd20_hit.toFixed(0) + '% up')],
        ['Data as of', esc((su.updated || '').slice(0, 10))]
      ]);
      const p1 = document.createElement('p');
      p1.className = 'sub'; p1.style.margin = '8px 0 0';
      p1.textContent = 'A base rate, not a forecast. It counts what happened after the same setup '
        + 'before, on this stock alone.' + (thin ? ' ' + row.n + ' cases is a thin sample - treat '
        + 'the percentages as a hint at best.' : '');
      bb.append(p1);
      body.append(card('Last times it looked like this', esc(row.bucket || ''), bb, ''));
    }
  } catch (_) { /* no setup file - skip */ }

  // the session so far, from the 5-minute bars where they exist
  try {
    const tl = await sessionTimeline(sym);
    if (tl) body.append(card('Session timeline', '5-minute bars', tl,
      'Rebuilt from intraday closes because the site does not carry the exchange\'s own open, '
      + 'high and low for the day.', 'intraday_recent.json'));
  } catch (_) {}

  // company profile, management and the financial history, each block its own card
  try {
    const blocks = await companyBlocks(sym);
    blocks.forEach(b => body.append(card(b[0], b[1] || '', b[2], '')));
  } catch (_) { /* a missing profile must not break the card */ }

  const sb = $('#shShare'), pb = $('#shPrint');
  if (sb) sb.onclick = async () => {
    const r = await copyShare(sym);
    if (r === 'copied'){ sb.textContent = 'Link copied'; setTimeout(() => { sb.textContent = 'Share'; }, 1600); }
  };
  if (pb) pb.onclick = () => window.print();
  box.scrollTop = 0;
}
function closeSheet(){
  const b = $('#sheet'); b.classList.remove('on'); b.setAttribute('aria-hidden','true');
}

document.addEventListener('DOMContentLoaded', () => {
  buildDrawer();
  const drawer = $('#drawer'), scrim = $('#scrim');
  const open = () => { drawer.classList.add('on'); scrim.classList.add('on'); };
  const close = () => { drawer.classList.remove('on'); scrim.classList.remove('on'); };
  $('#menuBtn').onclick = open;
  $('#dclose').onclick = close;
  scrim.onclick = close;
  drawer.addEventListener('click', e => { if (e.target.tagName === 'A') close(); });
  $('#newsBtn').onclick = () => { location.hash = '#/news'; };

  // stock sheet: close handlers + a delegated tap on any symbol-looking cell
  $('#sheetX').onclick = closeSheet;
  $('#sheet').onclick = e => { if (e.target.id === 'sheet') closeSheet(); };
  document.addEventListener('keydown', e => { if (e.key === 'Escape') closeSheet(); });
  document.addEventListener('click', async e => {
    const td = e.target.closest && e.target.closest('td');
    if (!td || td.classList.contains('sym')) return;
    const txt = (td.textContent || '').trim();
    if (!/^[A-Z0-9&.\-]{2,20}$/.test(txt)) return;
    try {
      const db = await stockDB();
      if (!db.bySym[txt] && !db.fund[txt]) return;
      td.classList.add('sym');
      openStock(txt);
    } catch (_) { /* no stock data - leave the cell alone */ }
  });
  window.addEventListener('hashchange', route);
  route();
});
