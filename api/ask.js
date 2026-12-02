/**
 * api/ask.js - the grounded assistant behind Vidhi.
 *
 * WHY A SERVER FUNCTION AND NOT A KEY IN THE PAGE
 * A key in the browser is scraped from the bundle within hours. This runs on Vercel, holds the key
 * in an environment variable, and never sends it to the client.
 *
 * WHY IT IS GROUNDED AND NOT A CHATBOT
 * A general model asked "what did Reliance return in 2023" invents a plausible number. On a site
 * whose whole value is that its figures are checked, one confident wrong answer destroys the point.
 * So this fetches the site's own JSON, hands it to the model as the only permitted source, and
 * requires every answer to name the file it came from. If the data does not cover the question, the
 * model is told to say so rather than guess.
 *
 * WHY IT REFUSES ADVICE
 * "Should I buy X" is investment advice and needs a SEBI research-analyst registration. The system
 * prompt refuses that shape of question and redirects to what the data shows. This is a legal
 * boundary, not a stylistic one.
 *
 * SETUP
 *   vercel env add GEMINI_API_KEY      (free tier at aistudio.google.com)
 * Optional:
 *   ASSISTANT_MODEL   default gemini-2.0-flash
 */

const FILES = [
  // vidhi.json is deliberately absent: it holds fund shortlists matched to a horizon and a risk
  // level, and a shortlist matched to a person is a product recommendation however it is labelled.
  'planner.json', 'horizons.json', 'xsec.json', 'findings.json',
  'vix_bands.json', 'pcr_ema.json', 'rsi_backtest.json', 'rule_920.json',
  'rule_220.json', 'rule_btst.json', 'dollar_links.json', 'seasonality_test.json',
];

const MAX_CHARS = 14000;

function trim(obj) {
  // Send shape, not bulk: numbers and short labels only, so the prompt stays inside the free tier.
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
    } catch (_) { /* a missing file is not an error - the answer just has less to stand on */ }
  }
  return out;
}

const SYSTEM = `You are Vidhi, an assistant on ArthaSaar, an Indian market research site.

RULES, in order:
1. Answer ONLY from the DATA block below. It is the site's own published figures.
2. Every factual sentence must name the file it came from, like (planner.json).
3. If the data does not answer the question, say plainly: "This site does not hold that." Do not estimate, infer or use outside knowledge for any number.
4. Never give investment advice. No "you should buy", no target prices, no "good time to invest". If asked, say that is advice this site does not give, and offer what the data shows instead.
5. Never forecast. If asked what will happen, say the site does not forecast and show what happened historically.
6. Be brief - three or four sentences unless the question needs a table.
7. Indian numbering: lakh and crore. Rupees as the symbol.

DATA:
`;

export default async function handler(req, res) {
  res.setHeader('Access-Control-Allow-Origin', '*');
  res.setHeader('Access-Control-Allow-Headers', 'content-type');
  if (req.method === 'OPTIONS') return res.status(200).end();
  if (req.method !== 'POST') return res.status(405).json({ error: 'POST only' });

  const key = process.env.GEMINI_API_KEY;
  if (!key) {
    return res.status(503).json({
      error: 'no_key',
      message: 'The assistant is not switched on yet. GEMINI_API_KEY is not set on this deployment.',
    });
  }

  let q = '';
  try {
    const body = typeof req.body === 'string' ? JSON.parse(req.body) : (req.body || {});
    q = String(body.q || '').slice(0, 500).trim();
  } catch (_) { /* fall through to the empty check */ }
  if (!q) return res.status(400).json({ error: 'empty', message: 'Ask something.' });

  const origin = `https://${req.headers['x-forwarded-host'] || req.headers.host}`;
  let data = {};
  try { data = await loadData(origin); } catch (_) {}

  const model = process.env.ASSISTANT_MODEL || 'gemini-2.0-flash';
  const url = `https://generativelanguage.googleapis.com/v1beta/models/${model}:generateContent?key=${key}`;

  try {
    const r = await fetch(url, {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({
        systemInstruction: { parts: [{ text: SYSTEM + JSON.stringify(data) }] },
        contents: [{ role: 'user', parts: [{ text: q }] }],
        generationConfig: { temperature: 0.2, maxOutputTokens: 500 },
      }),
    });
    if (!r.ok) {
      const t = await r.text();
      return res.status(502).json({ error: 'model', message: 'The model refused the request.', detail: t.slice(0, 200) });
    }
    const j = await r.json();
    const text = (j.candidates && j.candidates[0] && j.candidates[0].content
      && j.candidates[0].content.parts || []).map(p => p.text || '').join('').trim();
    return res.status(200).json({ answer: text || 'No answer came back.', sources: Object.keys(data) });
  } catch (e) {
    return res.status(500).json({ error: 'fetch', message: String(e).slice(0, 160) });
  }
}
