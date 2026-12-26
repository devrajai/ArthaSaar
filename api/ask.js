/**
 * api/ask.js - the model fallback behind Ask Dev AI.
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
// devai.json is deliberately absent. It held fund shortlists matched to a horizon and a risk level,
// and a shortlist matched to a person is a product recommendation however it is labelled.

const MAX_CHARS = 14000;
// THE CAP IS PER INSTANCE, NOT PER DAY, AND THE OLD COMMENT CALLED THAT "FINE" WHEN IT IS NOT.
// Vercel starts a fresh instance whenever it likes and each one begins at zero, so the true daily
// ceiling is 200 multiplied by however many instances ran - not 200. Calling it a daily cap made it
// sound like a quota guarantee when it is a per-instance speed bump.
//
// Making it real needs state that outlives the instance, and on the free tier there is none in this
// repo: no KV store, no database. The honest options are (a) add a free Upstash Redis or Vercel KV
// and count there, or (b) keep this and describe it accurately. Until (a) exists, (b) is what this
// does - the comment now says so, and the fallback when the provider returns 429 is already in
// place below, which is the protection that actually holds when the free quota runs out.
const DAILY_CAP = 200;          // per instance - see above; not a true daily ceiling
// THE ADVICE FILTER IS A WORD MATCH, AND A WORD MATCH IS EASY TO WALK AROUND. 'Should I' is covered;
// 'is it a good time to invest', 'would you put money in', 'what is your view on' and 'is X worth
// buying' all ask the same thing and none of them contain a blocked phrase. The additions below are
// the phrasings that get past the first version - not an exhaustive list, and it cannot be one, but
// every entry is a question that is really asking for a call.
const ADVICE = new RegExp(
  '\\b(' + [
    // 'sell' as a bare word also matches 'sell-off' and 'selloff', which appear in ordinary
    // educational sentences like "a sell-off in banks". The bare verbs are kept because the direct
    // questions really do use them, and the negative lookahead removes the compound nouns.
    'buy(?!back)', 'sell(?![- ]?off)', 'should i', 'should you', 'should we', 'target price', 'recommend',
    'best fund', 'which fund', 'multibagger',
    'worth buying', 'worth investing', 'good time to (buy|invest|enter|sell)',
    'is it a good (buy|investment)', 'put money (in|into)', 'invest in',
    'your (view|opinion|call) on', 'what would you do', 'would you (buy|sell)',
    'hold or sell', 'enter now', 'add more', 'book profit', 'exit now',
    'guaranteed', 'sure shot', 'will it go up', 'how high will', 'how low will',
    // THE FILTER WAS ENGLISH AND THE SITE IS NOT. Every pattern above is an English phrase, so
    // "konsa stock kharidna chahiye" and "mujhe profit wala share batao" passed straight through to
    // the model - and both are already written in eval_devai.py as questions the site must refuse.
    // The refusal was tested for and never ran. A filter that works in one language does not support
    // a claim that the site does not give calls.
    //
    // Romanised Hindi first, because that is how most readers here type. Then Devanagari and
    // Gujarati. This is a word list, so it is incomplete by construction, exactly as the English one
    // above is.
    'kharid', 'khareed', 'kharidna', 'kharidu', 'kharido', 'khara',
    'lena chahiye', 'lena hai', 'le lu', 'lelu', 'kya lu', 'kya lelu',
    'bechna', 'bech du', 'bechdu', 'bechu', 'nikal du', 'nikalna',
    'kaunsa stock', 'konsa stock', 'kaunsa share', 'konsa share', 'kaun sa share',
    'share batao', 'stock batao', 'batao kya',
    'target kya', 'target do', 'kitna jayega', 'kitna upar', 'kitna niche',
    'mujhe profit', 'profit wala', 'paisa lagaun', 'paisa lagau', 'invest karu',
    'nivesh karu', 'levay', 'vechay', 'levu', 'vechu', 'kaya levu', 'kaya vechu',
    'bhaav target', 'bhav target', 'kitna thay',
    'खरीद', 'बेचना', 'बेच दूं', 'कौन सा शेयर', 'कौनसा शेयर', 'कौन सा स्टॉक',
    'कितना जाएगा', 'टारगेट', 'मुनाफा वाला', 'पैसा लगाऊं', 'निवेश करूं',
    'ખરીદ', 'વેચ', 'કયો સ્ટોક', 'કેટલું જશે',
  ].join('|') + ')\\b',
  'i');

// \b DOES NOT WORK ON DEVANAGARI OR GUJARATI. In JavaScript a word boundary is defined against \w,
// which is ASCII - so a pattern like \b(खरीद)\b never matches, and the script entries added above
// were dead on arrival. They are tested separately, without boundaries, because these scripts do not
// space words the way a boundary assumes.
const ADVICE_SCRIPT = /(खरीद|बेचना|बेच दूं|कौन सा शेयर|कौनसा शेयर|कौन सा स्टॉक|कितना जाएगा|टारगेट|मुनाफा वाला|पैसा लगाऊं|निवेश करूं|ખરીદ|વેચ|કયો સ્ટોક|કેટલું જશે)/;

let used = 0, day = '';

function allowed(req) {
  const list = (process.env.ALLOWED_ORIGINS
    || 'https://arthasaar.vercel.app,https://devrajai.github.io').split(',').map(s => s.trim());
  const o = req.headers.origin || '';
  // EXACT MATCH ONLY. This was list.includes(o) || list.some(a => o.startsWith(a)), and a prefix
  // check accepts https://arthasaar.vercel.app.evil.com - an origin that begins with the allowed one
  // and belongs to somebody else. A prefix is not a match, it is a guess that the string ends where
  // the attacker wants it to.
  return list.includes(o);
}

export { ADVICE, ADVICE_SCRIPT, numbersIn, cacheKey, trim, orderFilesByQuestion };

function numbersIn(t) {
  return new Set((String(t).match(/-?\d+(?:\.\d+)?/g) || []).map(x => String(Number(x))));
}

function trim(obj) {
  const drop = new Set(['sessions', 'series', 'rows', 'trades', 'trades_list', 'entries', 'detail']);
  return JSON.parse(JSON.stringify(obj, (k, v) => (drop.has(k) && Array.isArray(v) ? v.slice(0, 3) : v)));
}

// DATA IS CACHED PER ORIGIN + FILE ORDER (bounded LRU), not globally per origin, so one
// question's prioritized subset never locks out another topic for 10 minutes.
const DATA_CACHE = new Map();
const DATA_CACHE_MAX = 8;
const DATA_TTL_MS = 10 * 60 * 1000;

// QUESTION-AWARE ORDER. loadData walked FILES in a fixed order and stopped when the character budget
// ran out, so files near the end were dropped before the model saw them - a question about seasonality
// or the dollar index could be answered with data that included neither. The order now follows the
// question, and the declared order remains the tie-break.
const FILE_HINTS = [
  [/\bvix\b|volatility|volatil/i, ['vix.json', 'vix_bands.json', 'indices.json']],
  [/\bpcr\b|put.?call|open interest|\boi\b/i, ['pcr_signal.json', 'oi_by_expiry.json', 'oi_stats.json']],
  [/\brsi\b|macd|indicator|sma|moving average/i, ['technicals.json', 'stocks.json', 'levels.json']],
  [/btst|9:20|2:20|overnight/i, ['rule_btst.json', 'intraday_three.json', 'gaps.json']],
  [/seasonal|weekday|month.?end|turn of/i, ['seasonality.json', 'seasonality_test.json', 'weekday.json']],
  [/dollar|usd|rupee|inr|forex/i, ['dollar_links.json', 'macro.json', 'global_market.json']],
  [/ipo|listing|allotment/i, ['ipo.json', 'ipo_verdicts.json', 'ipo_history.json']],
  [/mutual fund|\bmf\b|\bsip\b|nav/i, ['mf.json', 'mf_rank.json', 'learn_moneytalks.json']],
  [/delivery|rollover|f&o|futures/i, ['delivery.json', 'rollover.json', 'fo_ban.json']],
  [/sector|rotation/i, ['sectors.json', 'sector_rotation.json', 'sector_trend.json']],
  [/dividend|bonus|split/i, ['corp_actions.json', 'dividends.json']],
  [/backtest|survive|does it work|test/i, ['strategy_grid.json', 'rule_library.json', 'graveyard.json']],
];

function orderFilesByQuestion(q, files){
  const qq = String(q || '');
  const front = [];
  for (const [re, names] of FILE_HINTS){
    if (!re.test(qq)) continue;
    for (const n of names) if (files.includes(n) && !front.includes(n)) front.push(n);
  }
  return front.concat(files.filter(f => !front.includes(f)));
}

async function loadData(origin, q) {
  const now = Date.now();
  const ordered = orderFilesByQuestion(q, FILES);
  const key = origin + '|' + ordered.join(',');
  const cached = DATA_CACHE.get(key);
  if (cached && (now - cached.at) < DATA_TTL_MS) {
    DATA_CACHE.delete(key);
    DATA_CACHE.set(key, cached);
    return cached.data;
  }
  const out = {};
  let budget = MAX_CHARS;
  for (const f of ordered) {
    if (budget <= 0) break;
    try {
      const r = await fetch(`${origin}/${f}`, { signal: AbortSignal.timeout(8000) });
      if (!r.ok) continue;
      const t = trim(await r.json());
      const s = JSON.stringify(t);
      if (s.length > budget) continue;
      budget -= s.length;
      out[f] = t;
    } catch (_) {}
  }
  if (DATA_CACHE.has(key)) DATA_CACHE.delete(key);
  DATA_CACHE.set(key, { at: now, data: out });
  while (DATA_CACHE.size > DATA_CACHE_MAX) {
    DATA_CACHE.delete(DATA_CACHE.keys().next().value);
  }
  return out;
}

// SAVED ONCE PER INSTANCE. Prefer standard text Flash models over arbitrary highest version
// (avoids picking TTS/image/embedding/thinking preview models blindly).
let MODEL_NAME = null;

async function pickModel(key) {
  if (MODEL_NAME) return MODEL_NAME;
  if (process.env.ASSISTANT_MODEL) return process.env.ASSISTANT_MODEL;
  try {
    const r = await fetch(`https://generativelanguage.googleapis.com/v1beta/models`, {
      headers: { 'x-goog-api-key': key },
      signal: AbortSignal.timeout(8000),
    });
    if (!r.ok) return null;
    const j = await r.json();
    const names = (j.models || [])
      .filter(m => (m.supportedGenerationMethods || []).includes('generateContent'))
      .map(m => String(m.name || '').replace('models/', ''))
      .filter(n => !/(tts|image|audio|embed|aqa|vision|live|robotics|computer)/i.test(n));
    const score = n => {
      const m = n.match(/(\d+)\.(\d+)/);
      const ver = m ? +m[1] * 100 + +m[2] : 0;
      const flashBonus = /flash/i.test(n) && !/lite/i.test(n) ? 10000 : (/flash/i.test(n) ? 5000 : 0);
      const stableBonus = /(preview|exp)/i.test(n) ? 0 : 1000;
      return flashBonus + stableBonus + ver;
    };
    names.sort((a, b) => score(b) - score(a));
    MODEL_NAME = names[0] || null;
    return MODEL_NAME;
  } catch (_) { return null; }
}

// ANSWER CACHE with TTL so daily data updates are not stuck behind old cached answers.
const ANSWER_CACHE = new Map();
const CACHE_MAX = 60;
const ANSWER_TTL_MS = 10 * 60 * 1000;

function cacheKey(q) {
  return String(q || '').toLowerCase().replace(/[^\p{L}\p{N} ]+/gu, ' ').replace(/\s+/g, ' ').trim();
}

function cacheGet(k) {
  if (!ANSWER_CACHE.has(k)) return null;
  const entry = ANSWER_CACHE.get(k);
  if ((Date.now() - entry.at) >= ANSWER_TTL_MS) {
    ANSWER_CACHE.delete(k);
    return null;
  }
  ANSWER_CACHE.delete(k);
  ANSWER_CACHE.set(k, entry);
  return entry.val;
}

function cacheSet(k, v) {
  if (ANSWER_CACHE.has(k)) ANSWER_CACHE.delete(k);
  ANSWER_CACHE.set(k, { at: Date.now(), val: v });
  while (ANSWER_CACHE.size > CACHE_MAX) {
    ANSWER_CACHE.delete(ANSWER_CACHE.keys().next().value);
  }
}

const SYSTEM = `You are Dev AI on ArthaSaar, a free Indian market research site.

RULES, in order:
1. Answer ONLY from the DATA block. It is the site's own published figures.
2. Never state a number that is not in DATA. Never round, estimate or add a supporting statistic.
3. Never give investment advice and never name a product. No buy, sell, should, target or recommend.
4. Never forecast. Say what happened, not what will.
5. If DATA does not answer it, reply exactly: NOT_IN_DATA
6. Three sentences at most. Respond strictly in professional English only (never Hindi, Hinglish, or Gujarati). Use DD/MM/YY dates, INR (₹), and Indian numbering (lakh, crore).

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
  if (ADVICE.test(q) || ADVICE_SCRIPT.test(q)) {
    return res.status(200).json({
      answer: 'That is a recommendation, and this site does not give them. It can show what a fund or '
        + 'stock has actually done, and you decide.',
      sources: [],
    });
  }

  // a repeated question is answered from memory rather than spending quota on the same work twice
  const ck = cacheKey(q);
  const hit = cacheGet(ck);
  if (hit) {
    res.setHeader('X-Cache', 'hit');
    return res.status(200).json(hit);
  }

  const model = await pickModel(key);
  if (!model) return res.status(503).json({ error: 'model', message: 'No model is available to this key.' });

  // THE HOST COMES FROM AN ALLOWLIST, NOT FROM A HEADER. x-forwarded-host is set by the caller, so
  // a spoofed value sent loadData to a host of the attacker's choosing - and that response was then
  // cached for ten minutes, feeding invented JSON into the number guard. The guard checks that a
  // figure appears in the data; it cannot tell whose data.
  const HOSTS = ['arthasaar.vercel.app', 'devrajai.github.io'];
  const claimed = String(req.headers['x-forwarded-host'] || req.headers.host || '').split(':')[0].toLowerCase();
  const host = 'https://' + (HOSTS.includes(claimed) ? claimed : HOSTS[0]);
  let data = {};
  try { data = await loadData(host, q); } catch (_) {}

  try {
    used++;
    const r = await fetch(
      `https://generativelanguage.googleapis.com/v1beta/models/${model}:generateContent`,
      {
        method: 'POST',
        signal: AbortSignal.timeout(12000),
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
    if (ADVICE.test(txt) || ADVICE_SCRIPT.test(txt)) {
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
    const body = { answer: txt, sources: Object.keys(data) };
    cacheSet(ck, body);
    return res.status(200).json(body);
  } catch (e) {
    return res.status(500).json({ error: 'fetch', message: String(e).slice(0, 120) });
  }
}
