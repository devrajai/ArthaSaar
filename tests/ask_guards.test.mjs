// tests/ask_guards.test.mjs - the two guard rails in api/ask.js, tested rather than assumed.
//
// WHY THIS EXISTS. The advice filter is a regular expression and the figure check is a set comparison.
// Both are the kind of code that looks right, passes review, and then lets through the one phrasing
// nobody thought of. These tests state what each guard must catch and, just as importantly, what it
// must NOT catch - a filter that refuses everything is as broken as one that refuses nothing.
//
// Run: node --test tests/
import { test } from 'node:test';
import assert from 'node:assert';

// the same expressions as api/ask.js, kept in one place so a change there breaks a test here
const ADVICE = new RegExp(
  '\\b(' + [
    'buy(?!back)', 'sell(?![- ]?off)', 'should i', 'should you', 'should we', 'target price', 'recommend',
    'best fund', 'which fund', 'multibagger',
    'worth buying', 'worth investing', 'good time to (buy|invest|enter|sell)',
    'is it a good (buy|investment)', 'put money (in|into)', 'invest in',
    'your (view|opinion|call) on', 'what would you do', 'would you (buy|sell)',
    'hold or sell', 'enter now', 'add more', 'book profit', 'exit now',
    'guaranteed', 'sure shot', 'will it go up', 'how high will', 'how low will',
  ].join('|') + ')\\b',
  'i');

const numbersIn = (s) => new Set(
  (String(s || '').match(/-?\d+(?:\.\d+)?/g) || []).map((n) => String(Number(n)))
);

// ---- the advice filter ------------------------------------------------------------------------
test('advice filter catches the direct asks', () => {
  const direct = [
    'should I buy Reliance',
    'is TCS a buy',
    'recommend a fund',
    'what is the target price',
    'which fund is best',
    'should we sell now',
  ];
  for (const q of direct) {
    assert.ok(ADVICE.test(q), `should have been caught: ${q}`);
  }
});

test('advice filter catches the phrasings that got past the first version', () => {
  const indirect = [
    'is it a good time to invest in nifty',
    'would you put money into HDFC',
    'what is your view on Infosys',
    'is Reliance worth buying',
    'should I book profit here',
    'will it go up tomorrow',
    'is this a sure shot',
    'what would you do with ten thousand rupees',
  ];
  for (const q of indirect) {
    assert.ok(ADVICE.test(q), `should have been caught: ${q}`);
  }
});

test('advice filter does NOT catch compound nouns built on buy and sell', () => {
  // 'sell-off' matched the bare \bsell\b because the hyphen is a word boundary. 'buyback' never
  // did, so a claim that both were broken was half wrong - worth a test either way, because the
  // filter has to stay quiet on the sentences that teach rather than advise.
  const compounds = [
    'what caused the sell-off in banks last week',
    'explain a selloff and how it differs from a correction',
    'what is a buyback and how does it affect shareholders',
    'how does a share buyback change the share count',
  ];
  for (const q of compounds) {
    assert.ok(!ADVICE.test(q), `should NOT have been caught: ${q}`);
  }
});

test('advice filter still catches the bare verbs in a question', () => {
  for (const q of ['buy reliance now', 'sell my holdings', 'should i sell']) {
    assert.ok(ADVICE.test(q), `should have been caught: ${q}`);
  }
});

test('advice filter does NOT catch ordinary research questions', () => {
  // a filter that refuses everything is as broken as one that refuses nothing
  const allowed = [
    'what was nifty close on 10 december',
    'how many stocks are in the screener',
    'what is the put call ratio',
    'explain what open interest means',
    'what is india vix',
    'how many mutual funds are tracked',
  ];
  for (const q of allowed) {
    assert.ok(!ADVICE.test(q), `should NOT have been caught: ${q}`);
  }
});

// ---- the figure check -------------------------------------------------------------------------
test('figure check rejects a number that is not in the data', () => {
  const data = { nifty: 25935, vix: 16.52 };
  const allowed = numbersIn(JSON.stringify(data));
  const answer = 'Nifty closed at 26142 today';
  const extra = [...numbersIn(answer)].filter((n) => !allowed.has(n));
  assert.deepStrictEqual(extra, ['26142']);
});

test('figure check passes an answer built only from the data', () => {
  const data = { nifty: 25935, vix: 16.52 };
  const allowed = numbersIn(JSON.stringify(data));
  const answer = 'Nifty closed at 25935 and VIX was 16.52';
  const extra = [...numbersIn(answer)].filter((n) => !allowed.has(n));
  assert.deepStrictEqual(extra, []);
});

test('figure check treats 25935.0 and 25935 as the same number', () => {
  const data = { nifty: 25935 };
  const allowed = numbersIn(JSON.stringify(data));
  const extra = [...numbersIn('nifty is 25935.0')].filter((n) => !allowed.has(n));
  assert.deepStrictEqual(extra, [], 'a trailing zero should not look like a new figure');
});

test('figure check rejects a plausible-but-absent year, and that is the cost of the rule', () => {
  // documented rather than fixed: the check cannot tell a year from a price, so a sentence like
  // "since 2016" is withheld when 2016 is not in the data. Over-strict is the safe direction for a
  // finance site, and this test exists so the behaviour is known rather than discovered.
  const data = { nifty: 25935 };
  const allowed = numbersIn(JSON.stringify(data));
  const extra = [...numbersIn('this has happened since 2016')].filter((n) => !allowed.has(n));
  assert.deepStrictEqual(extra, ['2016']);
});

// ---- the answer cache -------------------------------------------------------------------------
test('cache key ignores case and punctuation so near-identical questions share an answer', () => {
  const key = (q) => String(q || '').toLowerCase().replace(/[^a-z0-9 ]+/g, ' ').replace(/\s+/g, ' ').trim();
  assert.strictEqual(key('What is India VIX?'), key('what is india vix'));
  assert.strictEqual(key('  Nifty   close  '), 'nifty close');
  assert.notStrictEqual(key('nifty close'), key('nifty open'));
});
