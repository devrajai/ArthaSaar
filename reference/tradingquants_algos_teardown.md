# TradingQuants Algos — public teardown and free-equivalent map

Observed on 25 December 2026. This note records what is visible on the **public** pages of
<https://algos.tradingquants.com/> and what of that workflow ArthaSaar already offers, or
deliberately does not offer, for free. It is an engineering and product comparison, not a
security assessment or legal opinion.

## 1. Scope and method

- Fetched the public landing page `/`, the public `/app` shell and the static files those pages
  load (`/static/theme.js`, `/static/home.js`, `/static/app.js`, `/static/parity.js`,
  `/static/projchart.js`, `/static/projections.js`, `/static/rotation.js`, `/static/waves.js`).
- Read the public markup and client-side JavaScript to identify visible features, plan tiers and
  client-side safety patterns. No account was created, no private endpoint was called, no login,
  payment or broker flow was tested, and no penetration testing was done. `robots.txt` returned
  404 (`{"detail":"Not Found"}`), which is a server detail, not permission to test anything.
- **No code, text, images, brand assets or data from that site were copied into ArthaSaar.** The
  ArthaSaar work that follows is original and uses only ArthaSaar's own free data files.

## 2. What the product is

- **Positioning:** "Research, test and run trading strategies on your own broker account.
  Analyse. Think. Evolve." (Meta description and landing page.)
- **Model:** a hosted, account-based algorithmic trading platform for NSE equities, futures and
  options. Users sign in, build or subscribe to strategies, backtest on a server-side store,
  deploy in **paper** mode, then optionally connect their own broker account for **live**
  execution. The landing page stresses that funds stay with the user's SEBI-registered broker and
  that the platform never holds or moves money.
- **Data and hosting:** the marketing page mentions 1-minute NSE/BSE/MCX data, a cloud server
  next to the market feed for execution, Telegram alerts and a browser UI. Static `home.js`
  refers to `/api/home/market` backed by TrueData and Angel feeds. Some client code paths carry a
  `synthetic_data` warning banner, so demo/synthetic data can appear in some environments.
- **Pricing observed (client constants, 25 Dec 2026):** a platform plan defaults to
  **₹500 + 18% GST = ₹590 per 30 days** after a first free month; 6-month and 12-month options
  exist and the yearly one carries a discount. The Basic tier after the free month keeps
  dashboard, charts, strategies, backtests, paper deployments, alerts and orders;
  **advanced** tools are gated behind the subscription. Separately billed items visible in the
  client include static-IP subscriptions, strategy subscriptions and AI "build credits" packs.
  The landing page says there is no platform cut of brokerage. Prices and tiers can change; this
  is only what the public client showed on the date above.

## 3. Front-end shape observed

- Small server-rendered / static HTML shells for the landing page and the app, with plain
  JavaScript bundles; no framework runtime visible in the files fetched. Charts use Trading
  Lightweight Charts 4.2.3 loaded from `unpkg.com` in the `/app` shell (no SRI attribute was
  visible on that tag).
- Client `api(path, opts)` calls `fetch("/api" + path, ...)` with same-origin credentials and JSON;
  it handles `401` by showing the sign-in screen and `402` with a plan wall. Error bodies look
  FastAPI/Pydantic-shaped (`detail`, validation arrays). This tells us the backend is a REST API
  with server-side sessions, plan checks and per-user subscription state.
- Bundle sizes observed: `app.js` about 294 KB, `waves.js` 17 KB, `rotation.js` 13 KB,
  `projections.js` and `projchart.js` about 11–12 KB each, `parity.js` 2.5 KB. Everything is
  loaded directly by `/app` without a build step in the browser.
- The sign-in area is a card inside `/app` with login / sign-up tabs, name, email, password and a
  forgot-password link. The app is hidden until authenticated.

## 4. Feature inventory observed

Views in the `/app` navigation: dashboard, charts, DOM, strategies, bench, deployments, options
lab, scanner, real returns, alerts, orders & trades, broker & risk, and an admin view.

| Area | What the public client shows | Notes |
|---|---|---|
| Dashboard | KPI row, NIFTY futures market card with 5-minute price and cumulative delta, subscriptions / renewal cards, deployments and events feed, quick links to charts, DOM, Elliott Wave, harmonics | Renewal reminders appear within 7 days of expiry |
| Charts | Intraday to daily bars, price indicators, log scale, live refresh during market hours, OHLC + marker legend, VWAP bands, volume profile / TPO, big prints, cumulative delta, tape speed, Hawkes "HK" pane, ARM signals, order-flow overlays, RSI/MACD sub-panes | Chart also carries an on-chart SELL / lots / BUY ticket; paper and live modes share one ticket component |
| DOM | Level-1 order book from recorded data, session stats, tape, large resting orders ("walls") at strikes far from the money, DOM quote card, trade from DOM | Data source described in comments as the platform's own TrueData recording |
| Rule strategies | Visual condition builder (indicators, prices, operators, all/any groups, nested JSON view), saved strategies, backtest from the rule, deploy paper or live, private or link-sharing of rule strategies | 13 Dec 2026 client adds shared-by-link rule strategies |
| AI mode | Plain-English idea → generated strategy → backtest with costs → paper deploy; paid credit packs; list of "My AI strategies" | Landing page calls this "AI mode" and notes a free trial |
| Bench | MotiveWave-style report tabs: Strategy Report, Trades, Equity, Optimize, Walk Forward; classic layout retained; vectorbt described in comments as the compute engine on a "DATAHUB" store; trades and equity charts; out-of-sample net profit and profit factor | Bench result can become a platform strategy traded as option legs |
| ML lab | scikit-learn models, purged walk-forward folds, shuffled-label control, saved models | Advanced tool |
| Auto-tune | Progress / stop / resume, full tuning report, walk-forward folds | Tunes on earlier years and tests on later ones |
| Hosted bots / Freqtrade | Hosted bot administration, Freqtrade runner described as "PC only", run history and progress | Admin / operator area |
| Options lab | Multi-leg option strategy builder: legs, payoff at expiry and today, breakevens, Greeks | Advanced tool |
| Scanner | Condition scan across instruments, rows open the chart with today's bars and big trades marked | Advanced tool |
| Real returns & rotation | Weekly / monthly real-return views, log scale, rotation, projections tab | Client comments explicitly say "context, not signals" |
| Elliott Wave & harmonics | Wave counts and harmonic pattern scanners (Gartley, Bat, Butterfly, Crab, Cypher on the landing page) across multiple timeframes | Client comments say "pattern detection only, never trade signals" |
| Alerts | DIV / WRT pop-up alerts with browser notifications, beep and flash; Telegram alerts mentioned on the landing page | Polling in market hours |
| Orders & trades | Orders, trades, positions, paper and live modes, live confirmation phrase needed once per browser session and a confirmation dialog for every order | Client blocks live trading unless backend checks pass |
| Broker & risk | Broker keys, static-IP registration description, daily loss limit, max open positions, kill switch, live opt-in and audit trail described on the landing page and in the risk area | Landing page claims keys are encrypted and never shown or logged |

Strategy / research extras visible in the client: strategy catalogue (own strategies plus
subscription strategies), auto-tune and walk-forward, "luck check" and robustness map, "where
this strategy might be a fit" from trading behaviour, PPO challenger / regime playbook, and
duplicated candles and options data caches.

## 5. Safety and security model as presented

The landing page and client consistently present a **paper-first** model:

- Paper is the default; live is opt-in, needs the user's own switch and a typed confirmation.
- Broker keys are claimed to be stored encrypted and never shown, logged or shared.
- Orders are claimed to be accepted only from the user's registered static IP, matching SEBI's
  broker-API norms.
- Risk controls listed: daily loss limit, maximum open positions, kill switch that squares
  everything off, full audit trail of signals, orders and fills.
- Funds stay with the user's broker; the platform does not hold or move money.

Those are sensible design claims. Because this was a read-only look at public pages, none of the
server-side claims (encryption at rest, key custody, kill-switch behaviour, IP enforcement,
slippage handling, data licensing, uptime) could be verified. A user evaluating such a platform
should ask for the specifics in writing: where keys are stored and who can decrypt them, what
happens to open positions if the operator's server or feed goes down, which entity holds the
broker/API relationship, what the data-redistribution licence allows, and what the audit log
contains. The `unpkg.com` script tag without an SRI hash is also worth noting as a supply-chain
detail; ArthaSaar avoids it by having no third-party scripts at all.

## 6. What ArthaSaar already offers free, and what was added

| Paid-platform capability | Free ArthaSaar equivalent (this repo, no login, no broker) |
|---|---|
| Real-time charts and indicators | `chart-lab.html` — delayed EOD and 5-minute replays, 10-year OHLC archives, EMA/SMA/Bollinger/RSI/MACD, inline SVG; `#/charts` for the latest session charts |
| Rule builder and backtests | `#/rulelab` — rule writer, rule tests, Experiment Lab; `#/backtest`; `#/evidence` findings, graveyard and scoreboard |
| Robustness / walk-forward honesty | Rule tests, experiments and the published evidence log; the Rule lab and Learn pages explain overfitting and base rates instead of selling an optimiser |
| Options payoff and Greeks | `pro-tools.html` — Black-Scholes Greeks, IV solver, multi-leg payoff and probability-of-profit, 2026 charges calculator |
| F&O strategy evidence and costs | `fo-lab.html` — ten-year NSE F&O study, post-April-2026 STT reality check, option chain / rollover views, paper journal, psychology guardrails |
| Real returns, macro and rotation | `wealth-lens.html`, `#/economy`, `#/global`, `#/repo`, `#/forecast` |
| Paper trading | **New paper order ticket on `#/desk`** (delivery and intraday, NSE equity charge estimates, open/closed paper book in `localStorage`), plus Chart Lab's bar-replay paper journal and the F&O lab's paper journal |
| Elliott Wave / harmonic-style pattern study | `#/patterns`, `#/learn` Field guide (45 chart groups, 31 candlestick setups with measured study), `#/smc`, `#/profile`; deliberately framed as study, not signals |
| Screening | `#/stocks` screener over 2,255 stocks, sector pages, breadth, relative strength, correlation |
| Alerts / Telegram | Not offered. A static site has no push service or phone number; nothing to phish and no uptime promise to break |
| Live broker order punching and hosted bots | **Deliberately not offered.** No broker keys, no order APIs, no static-IP infrastructure, no custody of funds and no advisory relationship |
| Account / subscriptions | Not needed. The whole site is public and free; personal tools stay in the user's browser |

New in this pass, tied to the request:

1. **`#/desk` — Algo desk.** Maps each stage of the paid workflow (analyse, test, price, paper,
   live) to the free tool that does it, states plainly why live broker automation is not here,
   and adds a **paper order ticket** with delivery/intraday, long-only delivery guard, en-IN
   formatting, NSE statutory charge estimates and a browser-local paper book. It cannot send an
   order anywhere.
2. **`#/safety` — Fraud & safety.** First-aid steps after money leaves an account (1930,
   cybercrime.gov.in, bank dispute, recovery-scam warning), four habits, twelve folded scam
   patterns, a six-question "Scam or safe?" quiz and a verified directory of official portals
   (SEBI, SCORES, SEBI Investor, RBI Sachet, RBI CMS, Sanchar Saathi, cybercrime.gov.in).
   Plus "What ArthaSaar will never do" so impersonators can be checked against it.
3. Repo notes and guardrails: this teardown, `SECURITY.md`, `scripts/check_site_security.py`,
   `docs/.well-known/security.txt`, CodeQL, Dependabot, SHA-pinned actions, explicit workflow
   permissions and the CSP HTTP header in `vercel.json`.

## 7. Why live execution is a non-goal here

A live auto-trading product is a different risk class from an education site. It needs:
licensed real-time market data, secure storage and use of broker API credentials (typically
KMS-backed secrets, IP allow-listing, per-user audit logs), a server-side risk engine and kill
switch, reconciliation of orders/fills, exception handling when the feed or worker fails, and
regulatory/contractual review of the broker and data relationships. Putting any part of that in
a public static repository would create a phishing target, an operational liability and a
security surface far larger than anything the site needs. Paper-only tools deliver the learning
value without pretending to carry that responsibility.

## 8. Takeaways worth copying, legitimately

- **Paper first** is good product design: make the rehearsal the default and the real-money step
  an explicit, hard-to-mistake choice. ArthaSaar adopts the paper-first idea and removes live
  execution entirely; the ticket page says so on the page, in the fill message and in the stored
  footer.
- **Honest labels on data age and mode** matter more than a logo wall. ArthaSaar shows the date
  of the EOD file next to the paper ticket and marks it "not live".
- **A safety page belongs on every finance site.** The reachable official links (1930 and the
  regulator portals) are worth more than another indicator.
- **No third-party scripts** is a feature. The paid site loads its charting library from a
  public CDN; ArthaSaar ships its own small chart code and keeps CSP locked to `'self'`.
