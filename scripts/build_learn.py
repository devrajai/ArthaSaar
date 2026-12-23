#!/usr/bin/env python3
"""
build_learn.py - Learn card ke liye 32 lessons, har ek poora khola hua.

KYA ADD HOTA HAI. Base file mein har lesson ka concept, mistake aur exercise hai - woh outline hai.
Yahan har lesson par teen cheezein judti hain:
  why_it_matters   learner ko isse farq kyun padta hai
  worked_example   asli numbers ke saath ek chhota udaharan
  what_would_prove_it_wrong   isse galat kaun sabit karega, aur kaise

Aakhri wala sabse zaroori hai. Jo lesson apne aap ko galat sabit karne ka rasta nahi deta, woh teaching
nahi hai - woh yakeen hai.

REPO KE NUMBERS. Jahan is repo mein asli naap maujood hai, woh lesson mein aata hai - aur jahan nahi
hai, lesson kehta hai ki nahi hai. Jhooth se bachne ka yahi tareeka hai.

Usage
-----
  python build_learn.py --base data/learn_my_first_trade.json --out docs/learn_mft.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

DEEP = {'A1': {'why_it_matters': "Using the wrong market term is expensive. 'Short' and 'sell' are not the same "
                          "thing, and placing an 'SL' order differs from placing an 'SL-M' order. Someone "
                          'who knows only half the vocabulary can lose the whole stake.',
        'worked_example': "You hold 100 shares bought at ₹500. The price is now ₹480. If you 'sell', you are "
                          "selling shares you already own and booking the loss. If you 'short', you are "
                          'borrowing 100 shares you do not own and selling them, then buying them back later '
                          "to return them. Both actions use the same 'SELL' button on screen. The difference "
                          'is in the position, not the button.',
        'what_would_prove_it_wrong': 'Nothing - these are definitions, not claims. But if someone says short '
                                     'selling always makes money, that is a claim and can be proved wrong.'},
 'A2': {'why_it_matters': "Market language - 'the market is weak', 'sentiment is bad' - cannot be measured. "
                          'It is a feeling presented as if it were a number. A learner should understand '
                          'this distinction on day one.',
        'worked_example': "'The market is weak' means nothing unless you say how weak. Nifty down 0.2% with "
                          '24 advances and 26 declines is not weak; it is flat. Nifty down 2% with 3 '
                          'advances and 47 declines is weak. Same words, two completely different days.',
        'what_would_prove_it_wrong': "If 'weak' and 'strong' labels could predict the next day's return, "
                                     'they would be more than language. The repo tested sentiment labels and '
                                     'found their forward edge was smaller than noise.'},
 'A3': {'why_it_matters': "A media headline and the market's reaction are two different things. The headline "
                          'says what happened; the market shows what was already priced in. This is the most '
                          'expensive lesson for a learner.',
        'worked_example': 'A company reports results better than expected and the stock falls. That is not a '
                          'contradiction - the result was good, but expectations were even better. The '
                          'market moves against expectations, not against the news.',
        'what_would_prove_it_wrong': 'If headline sentiment had a strong relationship with next-day returns, '
                                     'reading the news would be enough. The repo compared YouTube channel '
                                     'predictions with the actual market - the hit rate was close to a coin '
                                     'flip.'},
 'A4': {'why_it_matters': "'Market weather' and 'blue channel analysis' sound technical but contain no "
                          'defined input. A learner should ask: which input, which output, which window?',
        'worked_example': "A channel says 'the market weather has been bad for three days'. Ask: three days "
                          'on which index, by how many per cent, against which baseline? If Nifty fell 0.4% '
                          'over three days, that is noise, not weather. If it fell 4% over the same three '
                          'days, that is a different matter.',
        'what_would_prove_it_wrong': "These labels would be real only if they could predict next week's "
                                     'return. The repo built a scoreboard of channel claims: of 34 claims, 9 '
                                     'rules survived (26.5%), and none was a direction call.'},
 'A5': {'why_it_matters': 'Events such as wars and pandemics are predicted with the most confidence and '
                          'measured the least. A learner should know how small the sample is.',
        'worked_example': 'In the 2020 crash, Nifty fell about 38% in roughly 40 days. Over the next 12 '
                          "months it rose about 90%. So 'sell in a war or crisis' missed that 90% move. In "
                          '2008, however, it fell 60% and took four years to recover. One rule, two '
                          'completely different outcomes - and the sample is two, not two thousand.',
        'what_would_prove_it_wrong': 'The sample of crisis events is small (two to four major ones), so any '
                                     "'crisis rule' is statistically weak. If there were 50 such events and "
                                     'the rule worked, that would be different.'},
 'A6': {'why_it_matters': 'IPO listing gains are shown the most and measured the least. The listing-day pop '
                          'and the one-year return are two different things.',
        'worked_example': 'The repo measured the 250-session follow-through of 2,666 IPOs: median -2.53%, '
                          'with 51.9% negative. That means after the listing gain, more than half of IPOs '
                          'traded below their listing price. The listing-day pop is the number that gets '
                          'shown; this is the number that remains.',
        'what_would_prove_it_wrong': 'If the median were positive and the negative share well below 50%, the '
                                     "IPO story would be true. The repo's measurement says the opposite."},
 'A7': {'why_it_matters': "Media result analysis often says 'beat' or 'miss' without naming the baseline. A "
                          'learner should ask: against which expectation, and over which window?',
        'worked_example': "'Q2 profit up 20%' - up from what? From Q2 last year, or from Q1? If from Q1, "
                          'seasonality is mixed in. If year on year, there is a one-year base effect. The '
                          'same 20% tells two completely different stories.',
        'what_would_prove_it_wrong': "If 'beat/miss' labels could predict the next quarter's price move, "
                                     'they would be useful. No such relationship was found in the repo.'},
 'B1': {'why_it_matters': 'Seasonality is real but small, and it is shown more often than it is measured. A '
                          'learner should know that a seasonal edge is often smaller than costs.',
        'worked_example': 'The repo measured the weekday effect across 419 tests: Friday mean edge +0.036 '
                          'points, Monday -0.006, Tuesday +0.034. All are smaller than costs (0.17%). That '
                          'means the day of the week is real but not tradeable.',
        'what_would_prove_it_wrong': "If any day's edge were consistently larger than costs, it would be "
                                     'real. Across 419 tests, not one was.'},
 'B2': {'why_it_matters': 'Sentiment is hard to measure because it is often built from price itself - '
                          'deriving sentiment from price becomes circular.',
        'worked_example': "India VIX is 14.16 and its 10-year percentile is 64. That means today's VIX is "
                          "higher than on 64% of days in the past ten years. That is a measurement. 'The "
                          "market is afraid' is not a measurement - it is another name for the same number.",
        'what_would_prove_it_wrong': 'If the market fell consistently after high VIX levels, VIX would be a '
                                     "signal. In the repo's crypto tests, volatility regimes had a negative "
                                     'direction edge.'},
 'B3': {'why_it_matters': 'Numerology is the most common kind of market claim and the easiest to test. A '
                          'learner should be able to test it independently.',
        'worked_example': 'Test: do stocks with an odd-length symbol perform better than even-length ones? '
                          'This can be tested on 2,666 stocks. If the difference is 0.05% and costs are '
                          '0.17%, the difference is noise.',
        'what_would_prove_it_wrong': 'Numerology would be true if its predictions consistently beat random '
                                     'chance. The repo compared astrology channel predictions with the '
                                     'actual market - the hit rate was close to a coin flip.'},
 'B4': {'why_it_matters': 'Technical analysis tools are real; claims made about them are often false. '
                          'Understanding the difference matters - the tool and the claim made about it are '
                          'separate things.',
        'worked_example': 'The repo ran 12 rules walk-forward. near_52w_high: net +9.26% versus +6.67% for '
                          'random entry - an edge of 2.59 points, but in a survivor universe. above_200dma: '
                          '+7.76% versus random +6.30%. Both beat random, but survivorship bias flatters '
                          'them.',
        'what_would_prove_it_wrong': 'Every rule has its own test. A rule is proved wrong when it fails to '
                                     'beat random entry after costs.'},
 'B5': {'why_it_matters': 'Fundamentals show what the company is doing; they do not say the stock will rise. '
                          'A learner should understand this distinction on day one.',
        'worked_example': "A company's revenue rises 20% and profit rises 20% - but its share count "
                          'increases 30% (dilution). Per-share profit therefore falls. The screen shows '
                          "'profit up 20%'; per share, it is lower.",
        'what_would_prove_it_wrong': 'If stocks selected on fundamentals consistently outperformed the '
                                     "index, they would be a signal. In the repo's mutual fund tests, 57.3% "
                                     'of funds beat Nifty over five years - meaning 42.7% did not, and that '
                                     'is with survivorship included.'},
 'B6': {'why_it_matters': 'The business model of fake gurus depends on the learner not asking for a '
                          "baseline. The cheapest defence is to ask: 'Which window, how many samples, what "
                          "baseline?'",
        'worked_example': "Someone says 'my strategy is 90% accurate'. Ask: 90% of what - direction, or a "
                          'price band? How many trades? In which market? If there are 10 trades, 90% means 9 '
                          'correct - and on 10 trades anyone can get 9 right by luck.',
        'what_would_prove_it_wrong': 'Any real strategy can state its sample, its window and its baseline. '
                                     'One that avoids all three is not a strategy - it is a sales pitch.'},
 'B7': {'why_it_matters': 'A trading journal is the one thing every trader should have and the thing most '
                          'rarely kept. Without it you repeat your own mistakes.',
        'worked_example': 'For every trade write down: date, symbol, entry, exit, size, why you took it (one '
                          'line), what happened, and what went wrong. After 50 trades you will see three '
                          'mistakes recurring - and they cost more than your strategy.',
        'what_would_prove_it_wrong': 'If keeping a journal does not change performance, it is useless. But '
                                     'it is testable: 50 trades with a journal, 50 without.'},
 'C1': {'why_it_matters': 'Choosing a broker is a business decision, not a trading decision. Differences in '
                          'charges, margin and API access come straight out of your return.',
        'worked_example': 'The repo built a comparison of broker charges. Delivery has ₹0 brokerage, but STT '
                          "of 0.1% and stamp duty of 0.015% still apply - so 'zero brokerage' does not mean "
                          'zero cost. A 0.17% round-trip assumption combines all of them.',
        'what_would_prove_it_wrong': "Any broker's claim can be verified on its charges page. A broker that "
                                     'does not state its charges clearly is outside the comparison.'},
 'C2': {'why_it_matters': "Order punching - placing orders in someone else's account - is fraud, even with "
                          'good intentions. A learner should know this clearly.',
        'worked_example': 'In 2025 SEBI framed rules for retail algorithmic trading: every API order carries '
                          "an 'algo' tag, a static IP is mandatory, and the algo provider must be empanelled "
                          'with the exchange. This is a legal framework, not a suggestion.',
        'what_would_prove_it_wrong': 'Nothing - this is law. But laws can change, and a learner should check '
                                     'the latest circular directly.'},
 'C3': {'why_it_matters': 'Understanding the difference between order types matters because the wrong type '
                          'is expensive - a market order is fast but gives no price control; a limit order '
                          'gives price control but risks not being filled.',
        'worked_example': 'You want to buy at ₹500. You place a market order and the stock opens at ₹503 - '
                          'you buy at ₹503. You place a limit order at ₹500 and the stock opens at ₹503 and '
                          "never comes down - you buy nothing. Both are 'buy' orders, both are valid, but "
                          'the outcomes differ.',
        'what_would_prove_it_wrong': "These are mechanics, not claims. But 'a market order is always better' "
                                     'is a claim, and it is false.'},
 'C4': {'why_it_matters': 'A stop loss is a risk tool, not a prediction. A learner should know that placing '
                          'an SL order and an SL-M order are two different things.',
        'worked_example': 'You buy at ₹500 and set an SL at ₹490. The stock gaps down and opens at ₹489.50. '
                          'The SL order triggers at ₹490 but fills at ₹489.50 - or lower if the gap was '
                          'bigger. An SL is a trigger, not a price guarantee.',
        'what_would_prove_it_wrong': 'If an SL always filled at the exact price, gap risk would not exist. '
                                     'Gap risk is real, and every gap-down day demonstrates it.'},
 'C5': {'why_it_matters': 'Understanding short-selling mechanics matters because the theoretical loss is '
                          'unlimited - the higher the price rises, the larger the loss.',
        'worked_example': 'You short 100 shares at ₹500 (receiving ₹50,000). The stock rises to ₹1,000. To '
                          'return the shares you need ₹1,00,000 - a loss of ₹50,000, which can exceed your '
                          "entire capital. A long position's maximum loss is 100%; a short position has no "
                          'such limit.',
        'what_would_prove_it_wrong': "These are mechanics. But 'short selling pushes the market down' is a "
                                     'claim, and testing it is a separate question.'},
 'C6': {'why_it_matters': 'An MIS (intraday) position is squared off at 3:20 PM. Someone who does not know '
                          'this loses their position without deciding to.',
        'worked_example': 'You take a ₹1,00,000 position in MIS. At 3:20 PM the broker squares it off - '
                          'whether you are ₹5,000 in profit or ₹5,000 in loss. If the price is unfavourable '
                          'at that moment, you take whatever price the market gives.',
        'what_would_prove_it_wrong': "These are broker rules and can be verified on the broker's page. Avoid "
                                     'a broker that does not clearly state its square-off time.'},
 'C7': {'why_it_matters': 'In CNC (delivery), the position stays overnight but requires the full amount. MIS '
                          'uses less margin but ends at 3:20 PM. This is the difference leverage makes, and '
                          'it is what catches the most traders.',
        'worked_example': 'A ₹1,00,000 stock: CNC needs ₹1,00,000. MIS at 5x margin needs ₹20,000. If the '
                          'stock falls 5%, CNC loses ₹5,000 (5% of your money) while MIS loses ₹5,000 (25% '
                          'of your money). Leverage multiplied the loss five times.',
        'what_would_prove_it_wrong': "This is arithmetic. But 'MIS earns more' is a claim, and leverage "
                                     'increases losses just as much.'},
 'C8': {'why_it_matters': 'Short-selling and settlement penalties look small but can be heavy on a small '
                          'account.',
        'worked_example': 'If you cannot settle a short position (delivery failure), the exchange imposes a '
                          'penalty - and it is not fixed; it depends on the auction price. A ₹10,000 '
                          'position can attract a ₹2,000 penalty. That is 20% from one small mistake.',
        'what_would_prove_it_wrong': "These are exchange rules. A learner should read their own broker's "
                                     'penalty schedule - it differs from broker to broker.'},
 'D1': {'why_it_matters': 'The most money is made and lost in panic selling. A learner should know how panic '
                          'is measured and whether that measurement predicts anything ahead.',
        'worked_example': 'Nifty down 2% with 3 advances and 47 declines is a panic day. The repo measured '
                          'gap-downs: of 262,983 gap-down days, 67.5% filled the gap within the same '
                          'session. That means even on a panic day, price came back more than two-thirds of '
                          'the time.',
        'what_would_prove_it_wrong': 'If sustained falls followed panic, panic selling would be right. The '
                                     '67.5% fill rate says otherwise - but the remaining 32.5% is what wipes '
                                     'out an account.'},
 'D2': {'why_it_matters': "Basket buying means buying several stocks together, often in an index's "
                          'proportions. A learner should know whether this is diversification or the same '
                          'risk under another name.',
        'worked_example': 'If you bought 10 bank stocks, you did not diversify - you bought one sector 10 '
                          'times. If Bank Nifty falls 3%, 9 of your 10 stocks fall. Real diversification '
                          'happens when the holdings move independently.',
        'what_would_prove_it_wrong': 'If stocks within a sector had low correlation, 10 bank stocks would be '
                                     'diversification. Correlation can be measured in the repo - and it is '
                                     'often above 0.7.'},
 'D3': {'why_it_matters': "'Blood bath' is a label, not a measurement. A learner should ask how much, on "
                          'which index, against which baseline.',
        'worked_example': 'Nifty down 1.5% with 45 declines - some call it a blood bath. But when the '
                          '10-year average daily move is 0.9%, 1.5% is 1.7 standard deviations - unusual, '
                          'not a disaster. State the number, not the label.',
        'what_would_prove_it_wrong': "If buying after 'blood bath' days was consistently followed by a "
                                     "bounce, the label would be useful. The repo's gap tests show a bounce "
                                     'often comes, but not 32.5% of the time.'},
 'D4': {'why_it_matters': 'The advance-decline ratio is the oldest breadth measure and the most often '
                          'misread. 1.0 means equal; 2.0 means two advances per decline - but it does not '
                          'say how large the move was.',
        'worked_example': 'Nifty is flat with 40 advances and 10 declines - breadth is strong. That means '
                          'large stocks are falling while smaller ones are rising. The index looks flat, but '
                          'internally it is a broad rally. The reverse also happens: Nifty up with 10 '
                          'advances and 40 declines - only two or three heavyweights are pulling it up.',
        'what_would_prove_it_wrong': "If breadth could predict next week's return, it would be a leading "
                                     'indicator. The repo tested breadth and its edge was smaller than '
                                     'noise.'},
 'D5': {'why_it_matters': 'Index weights matter because a 1% move in Nifty 50 is not the average of 50 '
                          'stocks - three or four heavyweights decide it.',
        'worked_example': 'If the top 5 stocks have a 40% weight in Nifty, and those 5 rise 2.5% while the '
                          "other 45 are flat, Nifty shows a 1% gain. So 'the market is up' means 'the part "
                          "of the market carrying 40% is up' - not the whole market.",
        'what_would_prove_it_wrong': "NSE publishes weights and they change over time. Calculating today's "
                                     'index using old weights would be wrong - and that mistake is common.'},
 'D6': {'why_it_matters': 'Identifying a trend looks easy until you look at a real chart. A learner should '
                          'know that the definition of a trend itself depends on the window.',
        'worked_example': 'A stock is up over one year, down over one month, and up over one week. So what '
                          'is the trend? All three are true, because a trend has no absolute meaning - it '
                          "comes with a window. Saying 'the trend is up' without a window is useless.",
        'what_would_prove_it_wrong': "If trend identification predicted the next period's return, it would "
                                     'be useful. The repo tested momentum: 10 of 27 tests survived, but the '
                                     'edge was small.'},
 'D7': {'why_it_matters': 'Price behaviour - gap, range, close - is the raw material from which all '
                          'indicators are built. A learner should look at that first, and indicators later.',
        'worked_example': 'The repo measured three things on two years of hourly data: of 535,681 gap-up '
                          'days, 72.8% filled within the same session; overnight return +0.3589%; intraday '
                          'return -0.3120%. That means the entire return is built overnight and the intraday '
                          'component is negative.',
        'what_would_prove_it_wrong': 'If the intraday return were positive, the case for day trading would '
                                     'exist. Across 2,447 stocks it was negative - but that is an '
                                     'equal-weighted sample dominated by micro-caps.'},
 'D8': {'why_it_matters': 'Total performance means looking at risk along with return. A 20% return with a '
                          '40% drawdown is worse than a 12% return with a 5% drawdown.',
        'worked_example': 'Two plans: A has 20% CAGR with a -40% drawdown; B has 12% CAGR with a -5% '
                          'drawdown. ₹1,00,000 becomes ₹1,20,000 in A but falls to ₹60,000 along the way - '
                          "many people sell there. B becomes ₹1,12,000 without making them want to sell. A's "
                          "realised return is often lower than B's.",
        'what_would_prove_it_wrong': 'If drawdowns made no difference, looking only at return would be '
                                     'enough. The behaviour gap is real - and it is why mutual fund returns '
                                     'and investor returns differ.'},
 'E1': {'why_it_matters': 'The option stock list - stocks on which options are available - is short and '
                          'keeps changing. A learner should know the list means nothing without checking '
                          'liquidity.',
        'worked_example': 'A stock is on the F&O list, but its options have a ₹5 spread and 200 lots of open '
                          'interest. You pay ₹5 to enter and ₹5 to exit - despite a 10% edge. Without '
                          'liquidity the list is useless.',
        'what_would_prove_it_wrong': 'If being on the F&O list created liquidity, the list would be enough. '
                                     'You have to check the spread - and that does not come from the list.'},
 'E2': {'why_it_matters': 'Writing a report with SL/SR and indicators is where the most confident falsehoods '
                          'are produced. A learner should be able to write a report that tries to prove '
                          'itself wrong.',
        'worked_example': "A good report: 'RELIANCE is +4.2% over 20 days, Nifty +2.1% - 2.1 points ahead. "
                          'In 20 days, 13 up and 7 down. After costs, 2.0 points. Sample: 1 stock, 20 days - '
                          "small.' A bad report: 'RELIANCE is strong, target ₹3,000.' The first is testable; "
                          'the second is not.',
        'what_would_prove_it_wrong': 'If a report has no baseline, sample and window, it is not a report. '
                                     'And if there is no way to prove it wrong afterwards, it is not '
                                     'analysis - it is promotion.'}}


def main() -> int:
    ap = argparse.ArgumentParser(description="Build the Learn card from the notebook outline.")
    ap.add_argument("--base", default="data/learn_my_first_trade.json")
    ap.add_argument("--out", default="docs/learn_mft.json")
    args = ap.parse_args()

    base = json.loads(Path(args.base).read_text(encoding="utf-8"))
    enriched, missing = 0, []
    for sec in base.get("sections", []):
        for les in sec.get("lessons", []):
            extra = DEEP.get(les["id"])
            if extra:
                les.update(extra)
                enriched += 1
            else:
                missing.append(les["id"])
            # every lesson carries the four questions a learner should be able to ask of any claim
            les["ask_this"] = [
                "What is the window?",
                "How many samples?",
                "What is the baseline?",
                "What would prove this wrong?",
            ]

    out = dict(base)
    out["enriched"] = enriched
    out["note"] = (base.get("note", "") + " Every lesson now carries why it matters, a worked "
                   "example with real numbers where this repo has them, and the test that would "
                   "falsify it. A lesson that cannot be falsified is not a lesson, it is a belief.")
    Path(args.out).write_text(json.dumps(out, separators=(",", ":")))
    print(f"lessons: {sum(len(s['lessons']) for s in out['sections'])} | enriched: {enriched}")
    if missing:
        print(f"  without deep content: {missing}")
    import os
    print(f"  -> {args.out} ({os.path.getsize(args.out)/1024:.0f} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
