/**
 * api/calc.js - deterministic calculators. No model, no guessing, no token cost.
 *
 * WHY
 * A language model asked "what is my position size at 1% risk" produces a confident wrong number.
 * Arithmetic belongs in code. Every function here is the same formula as scripts/quant_math.py, which
 * is tested against the worked examples printed with it - 22 of 22 pass.
 *
 * The endpoint is stateless, has no key, and cannot give advice: it computes what it is asked and
 * returns the working, so a reader can check it by hand.
 *
 * POST /api/calc  { "kind": "position", "capital": 500000, "risk_pct": 1, "entry": 1000, "stop": 960 }
 */

const TRADING_DAYS = 252;
const RISK_FREE = 6.11;   // India 91-day T-bill, December 2026
const GSEC_10Y = 7.30;    // 10-year Government of India bond

const n = (v, d = 2) => Number(Number(v).toFixed(d));

const CALC = {
  // 1. expected move from India VIX
  expected_move: (p) => {
    const spot = +p.spot, vix = +p.vix, sessions = +(p.sessions || 1);
    const pct = (vix / Math.sqrt(TRADING_DAYS)) * Math.sqrt(sessions);
    return { pct: n(pct), points: n(spot * pct / 100),
      working: `VIX ${vix} / sqrt(252) x sqrt(${sessions}) = ${n(pct)}%` };
  },

  // 2. ATM straddle implied move
  straddle: (p) => {
    const v = (+p.call + +p.put) * 0.85;
    return { points: n(v), working: `(${p.call} + ${p.put}) x 0.85 = ${n(v)}` };
  },

  // 3. futures annualised basis
  basis: (p) => {
    const v = (+p.fut - +p.spot) / +p.spot * (365 / +p.days) * 100;
    return { pct: n(v), working: `(${p.fut} - ${p.spot}) / ${p.spot} x 365 / ${p.days} = ${n(v)}%` };
  },

  // 4. put-call parity
  parity: (p) => {
    const t = +p.days / 365;
    const v = +p.spot - +p.strike * Math.exp(-(+p.rate / 100) * t);
    return { call_minus_put: n(v), working: `S - K x e^(-rT) = ${n(v)}` };
  },

  // 5. fixed-fractional position size
  position: (p) => {
    const per = Math.abs(+p.entry - +p.stop);
    if (per <= 0) return { error: 'Entry and stop are the same.' };
    const risk = +p.capital * +p.risk_pct / 100;
    const shares = Math.floor(risk / per);
    return { shares, risk_amount: n(risk), per_share: n(per),
      working: `Risk ${n(risk)} / ${n(per)} per share = ${shares} shares` };
  },

  // 6. expectancy
  expectancy: (p) => {
    const w = +p.win_rate / 100;
    const v = w * +p.avg_win - (1 - w) * +p.avg_loss;
    return { per_trade: n(v), working: `${w} x ${p.avg_win} - ${n(1 - w)} x ${p.avg_loss} = ${n(v)}` };
  },

  // 7. Kelly and half-Kelly
  kelly: (p) => {
    const w = +p.win_rate / 100;
    const f = (w - (1 - w) / +p.payoff) * 100;
    return { full_pct: n(f), half_pct: n(f / 2),
      working: `W - (1-W)/R = ${n(f)}%, half = ${n(f / 2)}%`,
      caution: 'Half-Kelly is what most institutions use, because markets have fatter tails than the formula assumes.' };
  },

  // 8. drawdown recovery
  recovery: (p) => {
    const d = Math.abs(+p.drawdown) / 100;
    const v = d < 1 ? (1 / (1 - d) - 1) * 100 : Infinity;
    return { gain_needed_pct: n(v), working: `1/(1-${n(d, 4)}) - 1 = ${n(v)}%` };
  },

  // 9. Sharpe and Sortino
  sharpe: (p) => {
    const rf = p.rf != null ? +p.rf : RISK_FREE;
    const s = (+p.return - rf) / +p.vol;
    const so = p.downside ? (+p.return - rf) / +p.downside : null;
    return { sharpe: n(s), sortino: so == null ? null : n(so),
      working: `(${p.return} - ${rf}) / ${p.vol} = ${n(s)}`,
      note: `Risk-free used: ${rf}%, the India 91-day T-bill.` };
  },

  // 10. Calmar and profit factor
  calmar: (p) => {
    const c = +p.cagr / Math.abs(+p.max_dd);
    const pf = p.gross_losses ? +p.gross_wins / +p.gross_losses : null;
    return { calmar: n(c), profit_factor: pf == null ? null : n(pf),
      working: `CAGR ${p.cagr} / drawdown ${p.max_dd} = ${n(c)}` };
  },

  // 11. one-sample t-test
  tstat: (p) => {
    const t = +p.mean / (+p.stdev / Math.sqrt(+p.n));
    const sig = Math.abs(t) >= 1.96;
    return { t: n(t), significant: sig,
      working: `${p.mean} / (${p.stdev} / sqrt(${p.n})) = ${n(t)}`,
      verdict: sig
        ? 'Above 1.96 in absolute value, so this is unlikely to be noise at 95% confidence.'
        : 'Below 1.96 in absolute value, so this is consistent with noise. It should be published as a null result, not an edge.' };
  },

  // 12. delivery spike
  delivery: (p) => {
    const v = +p.today / +p.avg20;
    return { multiple: n(v), working: `${p.today} / ${p.avg20} = ${n(v)}x`,
      note: v >= 2.5 ? 'At or above 2.5x is the usual threshold for a genuine delivery spike.'
        : 'Below the 2.5x threshold commonly used to flag institutional delivery.' };
  },

  // 13. ATR stop
  atr_stop: (p) => {
    const v = +p.entry - (+p.k || 2) * +p.atr;
    return { stop: n(v), working: `${p.entry} - ${p.k || 2} x ${p.atr} = ${n(v)}` };
  },

  // 14. earnings yield spread
  ey_spread: (p) => {
    const ey = 100 / +p.pe;
    const g = p.gsec != null ? +p.gsec : GSEC_10Y;
    const sp = ey - g;
    return { earnings_yield: n(ey), spread: n(sp),
      working: `100 / ${p.pe} = ${n(ey)}%, minus G-Sec ${g}% = ${n(sp)}%`,
      note: sp < 0 ? 'Negative: equities yield less than a government bond, so they need earnings growth to justify the price.'
        : 'Positive: equities yield more than the government bond.' };
  },

  // 15. CAGR
  cagr: (p) => {
    const v = (Math.pow(+p.end / +p.start, 1 / +p.years) - 1) * 100;
    return { pct: n(v), working: `(${p.end} / ${p.start})^(1/${p.years}) - 1 = ${n(v)}%` };
  },

  // 16. SIP future value, annuity due
  sip: (p) => {
    const i = +p.annual / 100 / 12, nn = +p.years * 12;
    const fv = i === 0 ? +p.monthly * nn
      : +p.monthly * ((Math.pow(1 + i, nn) - 1) / i) * (1 + i);
    return { value: Math.round(fv), invested: +p.monthly * nn,
      gain: Math.round(fv - +p.monthly * nn),
      working: `${p.monthly} x ((1+${n(i, 4)})^${nn} - 1) / ${n(i, 4)} x (1+${n(i, 4)}) = ${Math.round(fv)}` };
  },
};

export const KINDS = Object.keys(CALC);

export default async function handler(req, res) {
  res.setHeader('Access-Control-Allow-Origin', '*');
  if (req.method === 'OPTIONS') return res.status(204).end();

  let p = {};
  if (req.method === 'POST') {
    // AN UNGUARDED JSON.parse ANSWERS MALFORMED INPUT WITH A 500. A client sending a truncated body
    // got a server error, which reads as this endpoint being broken rather than the request being
    // wrong. It is a 400 with the reason now.
    if (typeof req.body === 'string') {
      try {
        p = JSON.parse(req.body || '{}');
      } catch (e) {
        return res.status(400).json({ error: 'bad_json', message: 'The body is not valid JSON.' });
      }
    } else {
      p = req.body || {};
    }
  } else {
    p = req.query || {};
  }

  if (!p.kind || !Object.hasOwn(CALC, p.kind)) {
    return res.status(200).json({ kinds: KINDS,
      note: 'Send { kind, ...inputs }. Every result includes its working, so it can be checked by hand.' });
  }

  try {
    const out = CALC[p.kind](p);
    if (!out || out.error) {
      return res.status(out && out.error ? 400 : 400).json({ kind: p.kind, error: (out && out.error) || 'bad_input' });
    }
    const badNum = Object.keys(out).find(k => typeof out[k] === 'number' && !Number.isFinite(out[k]));
    if (badNum) {
      return res.status(400).json({ kind: p.kind, error: 'bad_input', detail: `Non-finite result for ${badNum}. Check input values.` });
    }
    return res.status(200).json({ kind: p.kind, ...out,
      source: 'ArthaSaar quant_math - computed, not generated.' });
  } catch (e) {
    return res.status(400).json({ error: 'bad_input', detail: String(e).slice(0, 120) });
  }
}
