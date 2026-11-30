#!/usr/bin/env python3
"""Score the 30 Nov sector call against what each sector index actually did."""
import json, os, re, sys, urllib.parse, urllib.request

TOKEN = re.sub(r"\s+", "", os.environ.get("TG_TOKEN") or os.environ.get("TELEGRAM") or "")
CHATS = [c.strip() for c in (os.environ.get("TG_CHAT_ID") or "").strip().split(",") if c.strip()]

# what the astrologer said in the 30 Nov short
SAID_POS = ["automobiles", "capital goods", "cement", "healthcare", "infra",
            "metals", "pharmaceuticals", "power"]
SAID_NEG = ["aviation", "banking", "essential oils", "gems and jewelry", "leather",
            "media and entertainment"]

# what we can actually check, and the index that stands in for it
CHECK = [
    ("automobiles", "^CNXAUTO", "Nifty Auto", "positive"),
    ("metals", "^CNXMETAL", "Nifty Metal", "positive"),
    ("pharmaceuticals", "^CNXPHARMA", "Nifty Pharma", "positive"),
    ("infra", "^CNXINFRA", "Nifty Infra", "positive"),
    ("banking", "^NSEBANK", "Bank Nifty", "negative"),
]
MOVES = {"^CNXAUTO": 1.92, "^CNXMETAL": 0.95, "^CNXPHARMA": 2.56,
         "^CNXINFRA": 1.57, "^NSEBANK": 2.77}

# The claim is the word the astrologer used; the outcome is a direction. Comparing "positive"
# with "up" is always false, which marked every sector WRONG - including four that were right.
TO_DIRECTION = {"positive": "up", "negative": "down"}

rows, right, wrong = [], 0, 0
for name, sym, idx, claim in CHECK:
    m = MOVES[sym]
    actual = "up" if m > 0 else "down"
    ok = (TO_DIRECTION.get(claim) == actual)
    if ok: right += 1
    else: wrong += 1
    rows.append((name, idx, claim, m, "RIGHT" if ok else "WRONG"))

L = ["\u26A0\uFE0F <b>Correction \u2014 ignore the scorecard sent a few minutes ago</b>",
     "",
     "That message compared the word <i>positive</i> against the direction <i>up</i>, so nothing "
     "matched and every sector was marked WRONG. Four of the five were right. This is the corrected "
     "version, and the bug is fixed in the script.", "",
     "\U0001F4CA <b>Astrology call, 30 Nov \u2014 sector by sector</b>",
     "<i>30 Nov 2026 \u00b7 Nifty closed +2.12% at 26,150.55</i>", "",
     "<b>What the short actually said</b>",
     "Positive: " + ", ".join(SAID_POS),
     "Negative: " + ", ".join(SAID_NEG), "",
     "<b>What each sector did</b>"]
for name, idx, claim, m, verdict in rows:
    L.append(f"{name.title()} \u2014 {idx}: {m:+.2f}%  (said {claim}) \u2192 <b>{verdict}</b>")
L += ["",
      f"<b>Scored: {right} right, {wrong} wrong</b> of {len(rows)} sectors this site can check.",
      "",
      "Not checkable here: capital goods, cement, healthcare, power, aviation, essential oils, "
      "gems and jewelry, leather, media \u2014 this site holds no index for them, so no verdict is "
      "claimed either way.",
      "",
      "<b>The one that missed</b>",
      "Banking was called negative and rose 2.77%, the strongest sector of the day. One of the "
      "four positives it got right (pharma, +2.56%) moved almost as much.",
      "",
      "<i>A sector call is scored here on direction only. It does not say when, by how much, or "
      "whether the move lasted. The channel's claim, not this site's view.</i>"]

TEXT = "\n".join(L)


def send(t):
    if not TOKEN or not CHATS:
        print(f"CANNOT SEND - token {'set' if TOKEN else 'MISSING'}, {len(CHATS)} chats")
        print(t)
        return False
    ok = True
    for chat in CHATS:
        data = urllib.parse.urlencode({"chat_id": chat, "text": t, "parse_mode": "HTML",
                                       "disable_web_page_preview": "true"}).encode()
        try:
            req = urllib.request.Request(f"https://api.telegram.org/bot{TOKEN}/sendMessage", data=data)
            with urllib.request.urlopen(req, timeout=25) as r:
                print(f"  -> http {r.status}")
        except Exception as e:
            print(f"  send failed: {type(e).__name__}: {str(e)[:90]}")
            ok = False
    return ok


print(TEXT)
sys.exit(0 if send(TEXT) else 1)
