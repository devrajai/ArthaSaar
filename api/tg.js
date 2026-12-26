/**
 * api/tg.js - the command bot for @ArthaSaarbot.
 *
 * WHAT THIS CHANGES
 * Until now the bot was one-way: it broadcast the astro claim and the data brief and could not
 * answer anything. This makes it two-way - a reader types /gold and gets gold's record back.
 *
 * WHY A WEBHOOK AND NOT TELEGRAM SERVERLESS
 * I could not verify the Serverless API surface - telegram.org is unreachable from where this was
 * written and the search service was down. Writing against an unverified API produces code that
 * looks finished and does not run, which is worse than not writing it. So the logic lives in plain
 * functions (handle()) that take a command and return a string, and the webhook below is a thin
 * adapter. Moving to Serverless later means replacing the adapter, not the logic.
 *
 * SETUP
 *   vercel env add TG_TOKEN        the bot token from BotFather
 *   vercel env add TG_WEBHOOK_SECRET   any random string; Telegram echoes it back as a header
 *   then point Telegram at this endpoint once:
 *     curl "https://api.telegram.org/bot<TOKEN>/setWebhook?url=https://arthasaar.vercel.app/api/tg&secret_token=<SECRET>"
 *
 * PRIVACY
 * Nothing is stored. The handler reads the command, replies, and forgets. No chat ids are kept, no
 * questions are logged - which is the only defensible position without a privacy policy.
 */

import { gunzipSync } from 'node:zlib';

const BASE = 'https://arthasaar.vercel.app/';

// Every answer is a lookup in a file the site already publishes. Nothing is generated.
async function grab(file) {
  const r = await fetch(BASE + file, {
    headers: { 'cache-control': 'no-cache' },
    signal: AbortSignal.timeout(8000),
  });
  if (r.ok) return r.json();
  // Vercel deploys drop plain .json twins when a .json.gz sibling exists (e.g. indices.json).
  if (r.status === 404 && file.endsWith('.json')) {
    const rg = await fetch(BASE + file + '.gz', {
      headers: { 'cache-control': 'no-cache' },
      signal: AbortSignal.timeout(8000),
    });
    if (rg.ok) {
      const buf = Buffer.from(await rg.arrayBuffer());
      return JSON.parse(gunzipSync(buf).toString('utf-8'));
    }
  }
  throw new Error(file + ' ' + r.status);
}

const escMd = (v) => String(v == null ? '' : v).replace(/([_*`\[])/g, '\\$1');
const inr = (v, d = 2) => (v == null ? '\u2014' : Number(v).toLocaleString('en-IN',
  { minimumFractionDigits: d, maximumFractionDigits: d }));
const pct = (v, d = 2) => (v == null ? '\u2014' : (v > 0 ? '+' : '') + Number(v).toFixed(d) + '%');

const COMMANDS = {
  gold: async () => {
    const d = await grab('planner.json');
    const a = (d.assets || []).filter(x => /gold|silver/i.test(x.asset || ''));
    if (!a.length) return 'No gold series is published.';
    return '*Gold and silver, ten years*\n\n' + a.map(x =>
      `${escMd(x.asset)}\n  return ${pct(x.cagr)} a year\n  worst fall ${inr(x.mdd, 1)}%\n  volatility ${inr(x.vol, 1)}%`
    ).join('\n\n') + '\n\nFrom planner.json. Past record, not a forecast.';
  },

  vix: async () => {
    const d = await grab('vix_bands.json');
    const bands = d.bands || d.rows || {};
    const lines = Object.keys(bands).slice(0, 6).map(k => {
      const v = bands[k];
      if (typeof v === 'object') {
        return `${escMd(k)}: ${v.mean != null ? pct(v.mean) : ''} over ${v.n || '?'} sessions`;
      }
      return `${escMd(k)}: ${escMd(v)}`;
    });
    return '*VIX bands, and what followed*\n\n' + (lines.join('\n') || 'No bands published.')
      + '\n\nFrom vix_bands.json.';
  },

  repo: async () => {
    const d = await grab('repo.json');
    const s = d.summary || {};
    const c = s.cuts || {}, h = s.hikes || {};
    return '*Repo rate: ' + inr(d.current, 2) + '%*\n\n'
      + `After a cut: ${c.n || 0} times, median Nifty over 3 months ${pct(c.median_3m)}, rose ${c.up || 0} of ${c.n || 0}\n`
      + `After a hike: ${h.n || 0} times, median ${pct(h.median_3m)}, rose ${h.up || 0} of ${h.n || 0}\n\n`
      + `Hikes were followed by better returns than cuts on this sample, because the RBI hikes into strength. ${h.n || 0} hikes is not enough to call a rule.\n\nFrom repo.json.`;
  },

  sebi: async () => {
    const d = await grab('sebi_fno.json');
    const l = d.loss || {}, p = d.profit || {}, t = d.traders || {};
    return '*What SEBI found about F&O traders*\n\n'
      + `Lost money: ${l.share_losing || '\u2014'}%\n`
      + `Average loss: \u20b9${l.average_loss_lakh || '\u2014'} lakh\n`
      + `Made money: ${p.share_winning || '\u2014'}%, average \u20b9${p.average_profit_lakh || '\u2014'} lakh\n`
      + `Traders 2022: ${t.count_2022_lakh || '\u2014'} lakh, up from ${t.count_2019_lakh || '\u2014'} lakh in 2019\n\n`
      + 'From sebi_fno.json. Not advice.';
  },

  nifty: async () => {
    const d = await grab('indices.json');
    const idx = d.indices || d.rows || {};
    const want = ['Nifty 50', 'BSE Sensex', 'Bank Nifty', 'India VIX'];
    const lines = [];
    for (const k of Object.keys(idx)) {
      if (!want.some(w => k.toLowerCase().includes(w.toLowerCase().split(' ')[0]))) continue;
      const v = idx[k];
      const last = v.close ?? v.last ?? (v.c && v.c.length ? v.c[v.c.length - 1] : null);
      const chg = v.chg_pct ?? v.change_pct;
      if (last == null) continue;
      lines.push(`${escMd(v.name || k)}: ${inr(last, 2)}${chg != null ? '  ' + pct(chg) : ''}`);
    }
    return '*The market*\n\n' + (lines.slice(0, 6).join('\n') || 'No index data published.')
      + '\n\nFrom indices.json.';
  },

  help: async () => '*ArthaSaar bot*\n\n'
    + '/gold   gold and silver, ten-year record\n'
    + '/vix    VIX bands and what followed\n'
    + '/repo   repo rate and what markets did after\n'
    + '/nifty  index levels\n'
    + '/sebi   what SEBI found about F&O traders\n'
    + '/help   this list\n\n'
    + 'Everything comes from the data files on arthasaar.vercel.app, and each answer names its '
    + 'file. This is research, not advice, and nothing here is a prediction.',
};

/** Turn a command into an answer. Pure: takes text, returns text. This is the part to reuse. */
export async function handle(text) {
  const cmd = String(text || '').trim().replace(/^\//, '').split(/[\s@]/)[0].toLowerCase();
  if (!cmd) return null;
  if (cmd === 'start') return COMMANDS.help();
  const fn = COMMANDS[cmd];
  if (!fn) return null;
  try {
    return await fn();
  } catch (e) {
    return 'Could not read that file just now (' + escMd(String(e).slice(0, 60)) + '). The site still works.';
  }
}

async function reply(token, chatId, text) {
  await fetch(`https://api.telegram.org/bot${token}/sendMessage`, {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    signal: AbortSignal.timeout(8000),
    body: JSON.stringify({
      chat_id: chatId,
      text,
      parse_mode: 'Markdown',
      disable_web_page_preview: true,
    }),
  });
}

export default async function handler(req, res) {
  if (req.method === 'GET' && req.query && req.query.setup != null) {
    const token = process.env.TG_TOKEN || process.env.TELEGRAM;
    if (!token) {
      return res.status(200).json({
        ok: false,
        step: 'token missing',
        fix: 'Add TG_TOKEN in Vercel (Settings, Environment Variables, Production only), then '
           + 'redeploy. Environment variables only apply to a new deployment.',
      });
    }
    const secret = process.env.TG_WEBHOOK_SECRET;
    if (!secret) {
      return res.status(503).json({
        ok: false,
        step: 'secret missing',
        fix: 'Add TG_WEBHOOK_SECRET in Vercel first so webhook registration matches POST verification.',
      });
    }

    // Only arthasaar.vercel.app serves /api/tg (GitHub Pages is static-only).
    const url = 'https://arthasaar.vercel.app/api/tg';

    let me;
    try {
      me = await fetch('https://api.telegram.org/bot' + token + '/getMe', {
        signal: AbortSignal.timeout(8000),
      }).then(r => r.json());
    } catch (e) {
      return res.status(200).json({ ok: false, step: 'getMe', error: String(e).slice(0, 120) });
    }
    if (!me.ok) {
      return res.status(200).json({
        ok: false,
        step: 'token rejected by Telegram',
        fix: 'The TG_TOKEN in Vercel is not a valid bot token. Update it in Vercel and redeploy.',
      });
    }

    const qs = '?url=' + encodeURIComponent(url) + '&secret_token=' + encodeURIComponent(secret);
    let set;
    try {
      set = await fetch('https://api.telegram.org/bot' + token + '/setWebhook' + qs, {
        signal: AbortSignal.timeout(8000),
      }).then(r => r.json());
    } catch (e) {
      return res.status(200).json({ ok: false, step: 'setWebhook', error: String(e).slice(0, 120) });
    }

    return res.status(200).json({
      ok: !!set.ok,
      bot: me.result ? me.result.username : null,
      webhook_url: url,
      secret_used: true,
      description: set.description || null,
      next: set.ok
        ? 'Open Telegram, go to @' + (me.result ? me.result.username : 'your bot')
          + ', and send /help'
        : 'Telegram refused the webhook. The description above says why.',
    });
  }

  if (req.method !== 'POST') return res.status(200).json({ ok: true, note: 'POST only' });

  const token = process.env.TG_TOKEN || process.env.TELEGRAM;
  if (!token) return res.status(503).json({ error: 'no_token' });

  // Telegram echoes the secret set at registration. Without this check anyone can POST here and make
  // the bot speak, which is a free way to get a channel banned.
  const want = process.env.TG_WEBHOOK_SECRET;
  // FAIL CLOSED. This was `if (want && ...)`, so an unset secret skipped the check entirely and anyone
  // could POST here and make the bot speak - which is how a channel gets banned. A missing environment
  // variable must stop the endpoint, not unlock it. Same bug as the Cloudflare worker, fixed there
  // first and missed here.
  if (!want) {
    return res.status(503).json({ error: 'not_configured' });
  }
  const gotSecret = String(req.headers['x-telegram-bot-api-secret-token'] || '');
  const eq = (() => {
    if (gotSecret.length !== want.length) return false;
    let d = 0;
    for (let i = 0; i < want.length; i++) d |= gotSecret.charCodeAt(i) ^ want.charCodeAt(i);
    return d === 0;
  })();
  if (!eq) {
    return res.status(403).json({ error: 'bad_secret' });
  }

  let body = req.body;
  if (typeof body === 'string') { try { body = JSON.parse(body); } catch (_) { body = {}; } }
  const msg = body && (body.message || body.channel_post);
  if (!msg || !msg.text || !msg.chat) return res.status(200).json({ ok: true });

  const answer = await handle(msg.text);
  if (answer) {
    try { await reply(token, msg.chat.id, answer); } catch (_) {}
  }
  // always 200: a non-200 makes Telegram retry the same update repeatedly
  return res.status(200).json({ ok: true });
}
