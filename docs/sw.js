/* ---------------------------------------------------------------------------
   ArthaSaar service worker - offline reading without the stale-shell trap.

   WHY THIS IS NETWORK-FIRST, NOT CACHE-FIRST

   The worker before this one was cache-first and precached the app shell. The browser then served
   that shell from cache and never asked for the new file, so rebuilding the site changed nothing
   on screen. The worker after it self-destructed to clear the damage, and the site has been a
   plain static page since - always current, never available offline.

   Both of those are the same mistake seen from opposite ends: treating the HTML and the data the
   same way. They are not the same.
     - The HTML must always be the current file. It is small, and a stale shell is what broke the
       site before. It is fetched from the network every time.
     - The data files are large, change once a night, and each card already shows its age. Those
       are worth keeping, but only as a FALLBACK for when the network is gone.

   So: network first for everything. The cache is written on every successful fetch and read only
   when the fetch fails. With a connection the site behaves exactly as it did before this file
   existed. Without one, it opens and shows the last data it saw, with the age badges telling the
   reader how old that is.

   Bump CACHE when the shell changes shape; old caches are deleted on activate.
--------------------------------------------------------------------------- */

// BUMPED WITH THE LEARN AND NEWS REBUILD. The shell changed shape - the learn tab became four
// sub-tabs, the news card gained twelve category chips and an age row - and a returning visitor with
// the old service worker would keep the old shell until the cache was cleared by hand. Bumping the
// name is what makes activate delete the previous one.
// v5. v4 was committed but never deployed - Vercel has been serving a build from 19 December, and a
// dashboard redeploy re-runs that same old deployment rather than the newest commit. The name is
// bumped so the deploy check can tell the difference between "the file changed" and "the site is
// actually serving it".
// v6. v5 went out with the Node 22.x pin and produced no failure email, which is the only signal
// Vercel gives for a build that worked - every email today was a failure. The name is bumped so the
// deploy check can say whether the site is actually serving the newest build rather than inferring it
// from the absence of a complaint.
// v7. The shell changed shape: the 712 KB inline app script moved out to app.js so the
// browser can cache it, the CDN font stylesheet is gone, and the page gained a manifest
// link. A returning visitor with the v6 worker would pair the old HTML with the new
// app.js, so the name is bumped and activate deletes v6.
// v18. The drawer moved Help below Research and dropped the standalone Data health row, while
// the Learn tab gained a Field guide and the site added Games, Volume profile & GTI, Insurance
// and Bond planners. Bump so a returning visitor drops the old shell cache on activate.
// v31. The shell gained two routes (Fraud & safety and the Algo desk paper order ticket) and
// the CSP/HSTS header parity landed. Bump so a returning visitor drops the v30 shell on activate.
// v34. The old SVG chart explorer was replaced by the canvas chart window (its own styles and
// per-symbol shards under chart/). v33 shipped the IPO case study a few minutes earlier, so this
// bump is what makes a returning visitor drop that shell and pick up the chart window.
// v35. The chart window gained the rolling 5-minute archive (resampled 15m/30m/1h/4h/6h), EMA 9/21,
// VWAP, Supertrend, GTI levels and on-chart strategy tests; the site gained a light/dark/auto
// theme (default light), a grouped searchable drawer, a calmer Learn reader with Colour & calm,
// and the Algo desk gained pattern flags, daily behaviour, SL/target/GTT paper intents and a
// bring-your-own-broker bridge. Bump so a returning visitor drops the v34 shell and chart JS.
// v36. Two-mode light/dark theme only (legacy auto migrated), detail-level toggle removed, home
// search themed by CSS variables, Workbench / Learn+help / Channel claims+record merged into tabbed
// windows that keep state on re-select, and the chart gains candlesticks at every zoom, draggable
// price/time axes, grouped toolbar and an inline fullscreen mode.
// v37. Fixes index.html onerror quote, compact mobile TradingView-style chart toolbar with
// persisted state, oi_walls schema fallback, and SWR caching for .json.gz data shards.
// v43. Ctrl/Cmd+K command palette (pages + symbols), browser-only watchlist with a Watch button in
// the Chart toolbar, shortcut help (?), drawer focus trap/Escape handling, learn-hub ?tab= links,
// a build marker read from the script version, refreshed astrology calendar and matching gates.
// v44. Surfaces Crypto Funding & Crowding (Kraken Futures), MCX Spot Snapshot, Astro vs Random,
// Chart V2 compare-vs-index overlay + volume-spike markers + one-tap paper ticket handoff,
// and Stock Dossier quick jumps. Also syncs precached app.min.js?v=20261229a.
// v59. Chart window redesign (phone-first top bar, snapshot meta row, collapsible search,
// scrollable timeframes, in-chart options desk) and the menu entry renamed to Chart.
// v60. Compounder Lab: monthly rule-based study list from reported annual lines, with a
// five-pillar score, deep dive and honest data-limit notes, built in the browser.
// v61. Nifty 50 P/E (2000-2026) & AMFI SIP (2016-2026) Home tile, gzipped shareholding.json.
// v62. F&O inclusions/exits watch card and automatic daily fo_membership updater.
// v63. Gold/silver ratio (from origin/main).
// v64. Budget 2027 explorer, unified claims scoreboard, lab theme sync, SIP corpus calc, 12 gzipped JSONs.
const CACHE = 'arthasaar-v75';
const MAX_AGE_MS = 1000 * 60 * 60 * 24 * 14;   // drop cached data older than a fortnight

self.addEventListener('install', (e) => {
  // Precache the shell only. One visit online is then enough for the page to open offline; the
  // data files still cache on first use and are still fetched from the network whenever there is
  // one. Caching the shell here is safe because the fetch handler is network-first - this copy is
  // only ever read when the network is gone.
  e.waitUntil((async () => {
    try {
      const c = await caches.open(CACHE);
      await c.add(new Request('./index.html', {cache: 'reload'}));
      await c.add(new Request('./app.min.js?v=20270102b', {cache: 'reload'}));
    } catch (_) { /* a failed precache must not stop the worker installing */ }
    await self.skipWaiting();
  })());
});

self.addEventListener('activate', (e) => {
  e.waitUntil((async () => {
    const keys = await caches.keys();
    await Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k)));
    await self.clients.claim();
  })());
});

self.addEventListener('fetch', (e) => {
  const req = e.request;
  if (req.method !== 'GET') return;

  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;

  const isData = url.pathname.endsWith('.json') || url.pathname.endsWith('.json.gz');

  // DATA: serve from cache at once, refresh in the background.
  //
  // These files change once a day at most, so waiting on the network to read them is what made tab
  // switching feel slow - every switch paid a round trip for a file that had not changed. The cached
  // copy is returned immediately and the fresh one replaces it for next time, so the page is instant
  // and never more than one visit behind.
  if (isData){
    e.respondWith((async () => {
      const cache = await caches.open(CACHE);
      const hit = await cache.match(req);
      const net = fetch(req).then(res => {
        if (res && res.ok) cache.put(req, res.clone()).catch(() => {});
        return res;
      }).catch(() => null);
      if (hit){
        e.waitUntil(net);          // refresh happens after the response is delivered
        return hit;
      }
      const fresh = await net;
      if (fresh) return fresh;
      throw new Error('offline and uncached');
    })());
    return;
  }

  // THE SHELL AND EVERYTHING ELSE: network first, so a rebuild is never masked by a stale copy.
  // That was the bug the old worker existed to fix, and it stays fixed.
  e.respondWith((async () => {
    try {
      const res = await fetch(req);
      if (res && res.ok) {
        const copy = res.clone();
        caches.open(CACHE).then(c => c.put(req, copy)).catch(() => {});
      }
      return res;
    } catch (err) {
      const hit = await caches.match(req);
      if (hit) return hit;
      if (req.mode === 'navigate') {
        const shell = await caches.match('./index.html') || await caches.match('./');
        if (shell) return shell;
      }
      throw err;
    }
  })());
});

// Housekeeping: a cache that only ever grows will eventually hit the browser's quota and then
// silently stop storing anything.
self.addEventListener('message', (e) => {
  if (!e.data || e.data.type !== 'prune') return;
  e.waitUntil((async () => {
    const c = await caches.open(CACHE);
    const keys = await c.keys();
    const now = Date.now();
    for (const k of keys){
      const r = await c.match(k);
      if (!r) continue;
      const when = new Date(r.headers.get('last-modified') || r.headers.get('date') || 0).getTime();
      if (when && now - when > MAX_AGE_MS) await c.delete(k);
    }
  })());
});
