/**
 * api/ask.js - the model fallback behind Ask Vidhi.
 *
 * Retrieval answers first, in the browser, from the site's own files. This endpoint is only reached
 * when nothing in the archive matches. It is the last resort, not the front door.
 *
 * HARDENED AFTER REVIEW. The first version allowed any origin, had no rate limit and no number
 * check, which meant anyone could spend the free quota and any answer could contain a figure that
 * was not in the data. Both are closed here.
 *
 * SETUP
 *   vercel env add GEMINI_API_KEY     (Vercel, not GitHub Actions - this runs on Vercel)
 * Optional:
 *   ASSISTANT_MODEL   leave unset and the model is discovered
 *   ALLOWED_ORIGINS   comma-separated, defaults to the two site hosts
 */

const FILES = [
  'planner.json', 'horizons.json', 'xsec.json', 'findings.json',
  'vix_bands.json', 'pcr_ema.json', 'rsi_backtest.json', 'rule_920.json',
  'rule_220.json', 'rule_btst.json', 'dollar_links.json', 'seasonality_test.json',
];
// vidhi.json is deliberately absent. It held fund shortlists matched to a horizon and a risk level,
// and a shortlist matched to a person is a product recommendation however it is labelled.

const MAX_CHARS = 14000;
const DAILY_CAP = 200;          // per instance; resets on cold start, which is fine for a cap
const ADVICE = /\b(buy|sell|should i|should you|target price|recommend|best fund|which fund|multibagger)\b/i;

let used = 0, day = '';

function allowed(req) {
  const list = (process.env.ALLOWED_ORIGINS
    || 'https://arthasaar.vercel.app,https://devrajai.github.io').split(',').map(s => s.trim());
  const o = req.headers.origin || '';
  return list.includes(o) || list.some(a => o.startsWith(a));
}

function numbersIn(t) { return new Set(String(t).match(/-?\d+(?:\.\d+)?/g) || []); }

function trim(obj) {
  const drop = new Set(['sessions', 'series', 'rows', 'trades', 'trades_list', 'entries', 'detail']);
  return JSON.parse(JSON.stringify(obj, (k, v) => (drop.has(k) && Array.isArray(v) ? v.slice(0, 3) : v)));
}

async function loadData(origin) {
  const out = {};
  let budget = MAX_CHARS;
  for (const f of FILES) {
    if (budget <= 0) break;
    try {
      const r = await fetch(`${origin}/${f}`);
      if (!r.ok) continue;
      const j = await r.json();
      const s = JSON.stringify(trim(j));
      if (s.length > budget) continue;
      budget -= s.length;
      out[f] = j;
    } catch (_) {}
  }
  return out;
}

async function pickModel(key) {
  if (process.env.ASSISTANT_MODEL) return process.env.ASSISTANT_MODEL;
  try {
    const r = await fetch(`https://generativelanguage.googleapis.com/v1beta/models`, {
      headers: { 'x-goog-api-key': key },
    });
    if (!r.ok) return null;
    const j = await r.json();
    const names = (j.models || [])
      .filter(m => (m.supportedGenerationMethods || []).includes('generateContent'))
      .map(m => String(m.name || '').replace('models/', ''));
    // newest first: Google retires old names, and gemini-2.5-flash already 404s for new users
    names.sort((a, b) => {
      const v = n => { const m = n.match(/(\d+)\.(\d+)/); return m ? +m[1] * 100 + +m[2] : 0; };
      return v(b) - v(a);
    });
    return names[0] || null;
  } catch (_) { return null; }
}

const SYSTEM = `You are Vidhi on ArthaSaar, a free Indian market research site.

RULES, in order:
1. Answer ONLY from the DATA block. It is the site's own published figures.
2. Never state a number that is not in DATA. Never round, estimate or add a supporting statistic.
3. Never give investment advice and never name a product. No buy, sell, should, target or recommend.
4. Never forecast. Say what happened, not what will.
5. If DATA does not answer it, reply exactly: NOT_IN_DATA
6. Three sentences at most. Indian numbering: lakh and crore.

DATA:
`;

export default async function handler(req, res) {
  const origin = req.headers.origin || '';
  res.setHeader('Access-Control-Allow-Origin', allowed(req) ? origin : 'null');
  res.setHeader('Vary', 'Origin');
  res.setHeader('Access-Control-Allow-Headers', 'content-type');
  if (req.method === 'OPTIONS') return res.status(204).end();
  if (req.method !== 'POST') return res.status(405).json({ error: 'POST only' });
  if (!allowed(req)) return res.status(403).json({ error: 'origin', message: 'Not available from this site.' });

  // THE KILL SWITCH. One environment variable, three modes, no redeploy needed.
  //
  //   HYBRID_LIVE            the default - retrieval, then the model as a last resort
  //   OFFLINE_VERIFIED_ONLY  no model call at all; the archive search still answers. This is also
  //                          the zero-cost mode if the API is ever paid or withdrawn.
  //   MAINTENANCE            the assistant says it is paused. For a bad data run or an incident.
  //
  // SEBI's late-2026 AI governance guidance asks for human-in-the-loop control and a switch that can
  // stop generative output. This is that switch: it changes behaviour on the next request, and it
  // cannot be bypassed by anything a visitor sends.
  const mode = (process.env.AI_ENGINE_MODE || 'HYBRID_LIVE').toUpperCase().trim();
  if (mode === 'MAINTENANCE'){
    return res.status(200).json({
      answer: 'The assistant is paused while the data is being checked. The rest of the site still '
        + 'works, and the archive search on the page is unaffected.',
      sources: [], mode,
    });
  }
  if (mode === 'OFFLINE_VERIFIED_ONLY'){
    return res.status(200).json({
      answer: 'Only verified answers are available right now. This question is not one of them - '
        + 'search the site\u2019s own pages instead, where every figure names its file.',
      sources: [], mode,
    });
  }

  const key = process.env.GEMINI_API_KEY;
  if (!key) return res.status(503).json({ error: 'no_key', message: 'The assistant is not switched on.' });

  // a daily cap, so one visitor cannot spend the whole free quota
  const today = new Date().toISOString().slice(0, 10);
  if (today !== day) { day = today; used = 0; }
  if (used >= DAILY_CAP) {
    return res.status(429).json({ error: 'cap', message: 'The assistant has reached its daily limit. The archive search still works.' });
  }

  let q = '';
  try {
    const b = typeof req.body === 'string' ? JSON.parse(req.body) : (req.body || {});
    q = String(b.q || '').slice(0, 400).trim();
  } catch (_) {}
  if (!q) return res.status(400).json({ error: 'empty', message: 'Ask something.' });

  // refuse product questions before spending quota - cheap, and the answer is the same either way
  if (ADVICE.test(q)) {
    return res.status(200).json({
      answer: 'That is a recommendation, and this site does not give them. It can show what a fund or '
        + 'stock has actually done, and you decide.',
      sources: [],
    });
  }

  const model = await pickModel(key);
  if (!model) return res.status(503).json({ error: 'model', message: 'No model is available to this key.' });

  const host = `https://${req.headers['x-forwarded-host'] || req.headers.host}`;
  let data = {};
  try { data = await loadData(host); } catch (_) {}

  try {
    used++;
    const r = await fetch(
      `https://generativelanguage.googleapis.com/v1beta/models/${model}:generateContent`,
      {
        method: 'POST',
        // the key goes in a header, not the URL, so it never lands in a request log
        headers: { 'content-type': 'application/json', 'x-goog-api-key': key },
        body: JSON.stringify({
          systemInstruction: { parts: [{ text: SYSTEM + JSON.stringify(data) }] },
          contents: [{ role: 'user', parts: [{ text: q }] }],
          generationConfig: { temperature: 0.2, maxOutputTokens: 400 },
        }),
      });

    if (r.status === 429) {
      return res.status(429).json({ error: 'quota', message: 'The assistant is busy. The archive search still works.' });
    }
    if (!r.ok) return res.status(502).json({ error: 'model', message: 'The model did not answer.' });

    const j = await r.json();
    const cand = (j.candidates || [{}])[0];
    const txt = (cand.content?.parts || []).map(p => p.text || '').join('').trim();

    if (!txt || txt === 'NOT_IN_DATA') {
      return res.status(200).json({ answer: 'This site does not hold that.', sources: [] });
    }
    if (ADVICE.test(txt)) {
      return res.status(200).json({ answer: 'That would be a recommendation, and this site does not give them.', sources: [] });
    }
    // the same number check the build pipeline uses: nothing may appear that was not in the data
    const allowedNums = numbersIn(JSON.stringify(data));
    const extra = [...numbersIn(txt)].filter(n => !allowedNums.has(n));
    if (extra.length) {
      return res.status(200).json({
        answer: 'The model produced a figure that is not in the archive, so the answer was withheld.',
        sources: [], rejected: extra.slice(0, 4),
      });
    }
    return res.status(200).json({ answer: txt, sources: Object.keys(data) });
  } catch (e) {
    return res.status(500).json({ error: 'fetch', message: String(e).slice(0, 120) });
  }
}
