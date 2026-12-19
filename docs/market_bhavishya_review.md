# Market Bhavishya — what the transcripts contain, and what they do not predict

A review of 146 transcripts from one Nifty and Bank Nifty channel, September 2024 to October 2026.
The question was whether the channel's direction wording predicts the index. It does not, and the
clearest evidence for that is that two independent classifiers on the same 146 files disagree about
which way the channel was leaning.

## What the archive contains

149 videos listed, 146 with transcripts. The three gaps are one private or deleted video, one with no
captions, and one fetch that failed.

The transcripts are YouTube auto-captions, mostly Hindi and Hinglish. Garbled words are common, so
keyword counts are approximate.

Almost every episode is Nifty or Bank Nifty levels — support and resistance numbers plus stocks to
watch. The word "levels" appears about 3,700 times across the set. Stop-loss and target language
appears in about seventy videos each.

Two episodes are not analysis at all. Episode 147 ends with a promotion for a paid futures group, so it
is a sales pitch. Episode 148 summarises the public SEBI case against Jane Street, so it is news.

There is no astrology and no numerology in any of the 146.

## Two classifiers, two answers

| | Bearish | Bullish | Neutral |
|---|---|---|---|
| Classifier A | 72 | 31 | 43 |
| Classifier B | 28 | 24 | 94 |

They agree on almost nothing. Classifier A found the channel bearish two times out of three;
classifier B found it neutral two times out of three.

Their results point in opposite directions:

| Group | A: 10-session mean | B: 10-session mean |
|---|---|---|
| All days (base rate) | +0.53% | +0.53% |
| Bearish | −0.14% | +0.83% |
| Bullish | −0.83% | +0.22% |
| Neutral | +0.39% | −0.38% |

**If the wording carried a signal, two classifiers built from the same transcripts would not rank the
groups in opposite orders.** This is the finding. A single classifier reporting a gap would have looked
like a result; two disagreeing ones show the gap is in the classifier, not in the channel.

## The base rate is the point

An untagged day returns the market's own drift, which over ten sessions here is +0.53 per cent. A call
is only informative if it beats that. Neither classifier's tagged groups clear it consistently, and the
largest deviation in classifier B is in the neutral group at −0.91 points — the group that made no call
at all.

That pattern suggests the channel does not select a direction, it selects days. Episodes arrive two or
three times a week and cluster around movement, and those sessions are worse than average whatever the
episode says.

## The sample is smaller than the file count

146 episodes against a ten-session window, arriving two or three times a week, means consecutive
observations overlap heavily. Counting non-overlapping windows gives 31 — not 146. Any statement about
146 independent observations is wrong by a factor of four.

## Claims that cannot be graded

26 videos contain certainty wording — "100 per cent", a guarantee, "definitely will happen". 52 contain
promotional language.

A certainty claim about a market outcome is not a prediction that can be scored, because no such claim
is true. These are recorded as untestable rather than tested, and they are a finding in themselves: a
channel that guarantees outcomes is telling you what kind of channel it is.

## What this does not establish

That the channel is wrong. Direction wording is a thin proxy for what a five-minute video actually
says, and auto-captions lose more of it. What the data supports is narrower and firmer: the wording
does not separate outcomes, and the sample is too small and too overlapping to claim otherwise.

A conditional claim — "above 25270 we go long, targets 25370 and 25470, support 24870" — is the shape
this channel actually uses. Testing that needs the levels extracted reliably, and speech recognition
reads 25270 as 2570 often enough that a number from a transcript is not evidence. The levels are in the
audio; they are not in the text with enough fidelity to grade.
