#!/usr/bin/env python3
"""
tg_gate.py - one place that decides whether anything may be sent to Telegram.

Every send workflow calls this before it posts. It reads a single repository variable,
TELEGRAM_ENABLED, and refuses when it is anything other than "true".

WHY A GATE RATHER THAN EDITING EACH WORKFLOW
A kill switch that lives in six files is six switches, and five of them will be missed. This is one
check in one place, called from every sender.

WHY IT DEFAULTS TO OFF
A missing or misspelt variable must stop the send, not allow it. The failure that matters is a
message going out that nobody meant to send; a message that fails to go out is an inconvenience, a
message sent by accident to subscribers cannot be taken back.

Usage
-----
  python scripts/tg_gate.py            # exits 0 if sending is allowed, 1 if it is not
  python scripts/tg_gate.py --status   # prints the decision and why, always exits 0
"""

from __future__ import annotations

import os
import sys

VAR = "TELEGRAM_ENABLED"


def decision() -> tuple[bool, str]:
    raw = os.environ.get(VAR)
    if raw is None:
        return False, (
            f"{VAR} is not set. Sending is off. Set it to the word true in the repository "
            f"variables to allow any scheduled message."
        )
    if raw.strip().lower() != "true":
        return False, (
            f"{VAR} is '{raw}', not 'true'. Sending is off. That is the switch working, not a "
            f"fault - change the variable when you want messages to go out."
        )
    return True, f"{VAR} is true. Sending is allowed."


def main() -> int:
    status_only = "--status" in sys.argv
    allowed, why = decision()
    print(why)
    if status_only:
        return 0
    return 0 if allowed else 1


if __name__ == "__main__":
    sys.exit(main())
