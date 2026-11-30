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

const CACHE = 'arthasaar-v1';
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
  // only our own files; never intercept the font CDN or anything else
  if (url.origin !== self.location.origin) return;

  e.respondWith((async () => {
    try {
      const res = await fetch(req);
      if (res && res.ok) {
        const copy = res.clone();
        // store data and the shell, but never a partial or an error page
        caches.open(CACHE).then(c => c.put(req, copy)).catch(() => {});
      }
      return res;
    } catch (err) {
      const hit = await caches.match(req);
      if (hit) return hit;
      // a navigation with no cache and no network still deserves a page, not a browser error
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
