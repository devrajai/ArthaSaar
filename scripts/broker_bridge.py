#!/usr/bin/env python3
"""
broker_bridge.py - REFERENCE bridge from an ArthaSaar order-intent JSON to a broker API.

WHAT THIS IS
------------
ArthaSaar is a free, static education website. It never stores broker keys, never calls a broker
and never punches an order. The paper order ticket on the Algo Desk can export an
"order intent" file (schema arthasaar.order_intent.v1) that describes a trade, its optional
stop-loss, target, GTT validity and risk-based size. This script is the other end of that
hand-off: you run it yourself, on your own machine, with your own keys.

IT IS A REFERENCE SKETCH, NOT A PRODUCT
---------------------------------------
  * DRY RUN IS THE DEFAULT. Nothing is sent unless you pass BOTH --live and --yes-live.
  * The adapters for Angel One SmartAPI, Zerodha Kite Connect, Upstox, Groww and Dhan were
    written from public API documentation. They have NOT been tested against real accounts.
    Broker APIs change (paths, field names, header names, product names, GTT rules). Read the
    code, read your broker's current docs, and try the broker's own sandbox / tiny size first.
  * A dry run still needs your environment variables to be valid only for a live run; in dry
    run missing values are shown as <PLACEHOLDER>. Secrets are never printed unless you set
    them; headers are redacted in the preview.
  * No secret is written to disk, logged, or sent anywhere except the broker's own API host
    during --live. Keep secrets in environment variables or a local .env you source yourself;
    never commit them and never paste them into a website.
  * Your broker's rules (static-IP whitelist, TOTP, OAuth login, contract-note charges, GTT
    product restrictions, SEBI margin rules) are your responsibility. GTT / stop-loss / target
    orders are NOT simulated by ArthaSaar and are NOT guaranteed to trigger or fill.
  * Not investment advice. No warranty. Use at your own risk; start with one share if you must.

USAGE
-----
  # 1) See what would be sent (default, safe):
  python scripts/broker_bridge.py --intent reliance_intent.json --broker angelone

  # 2) Send for real (requires env vars, --live AND --yes-live):
  set BROKER_API_KEY=...   (Windows)  /  export BROKER_API_KEY=...   (macOS/Linux)
  python scripts/broker_bridge.py --intent reliance_intent.json --broker zerodha --live --yes-live

  # Offline checks of the validator and every adapter (no network, no keys):
  python scripts/broker_bridge.py --selftest
  python scripts/broker_bridge.py --list-brokers

ENVIRONMENT VARIABLES (read only when needed, never stored)
-----------------------------------------------------------
  Angel One   ANGEL_API_KEY, ANGEL_CLIENT_CODE, ANGEL_PIN, ANGEL_TOTP_SECRET
              optional: ANGEL_SYMBOL_TOKEN (or --tokens file {"angelone": {"RELIANCE": "2885"}})
  Zerodha     KITE_API_KEY, KITE_ACCESS_TOKEN
              optional: KITE_INSTRUMENT_TOKEN (or --tokens file {"zerodha": {"RELIANCE": 738561}})
  Upstox      UPSTOX_ACCESS_TOKEN
              required: UPSTOX_INSTRUMENT_TOKEN like NSE_EQ|INE002A01018 (or --tokens file)
  Groww       GROWW_API_TOKEN
  Dhan        DHAN_ACCESS_TOKEN, DHAN_CLIENT_ID
              required: DHAN_SECURITY_ID (or --tokens file {"dhan": {"RELIANCE": "2885"}})

  Per-symbol tokens can be supplied with --tokens tokens.json keyed by broker id and NSE symbol,
  e.g. {"angelone": {"RELIANCE": "2885"}, "upstox": {"RELIANCE": "NSE_EQ|INE002A01018"}}.
  Look instrument tokens up in your broker's own instrument master, not in this file.

SAFETY GUARDS IN --live
-----------------------
  * --live alone refuses; --live --yes-live is required.
  * Refuses if the intent file fails validation or any required env var / token is missing.
  * Refuses an entry value above --max-value (default 100000 rupees) unless --allow-large is given.
  * Sends the entry first. If the entry is rejected, the stop-loss and target are NOT sent. If the
    entry is accepted but a later protective leg fails, it stops immediately and tells you loudly
    to place that protection manually in your broker app. It never retries blindly.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import json
import os
import struct
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

IST = timezone(timedelta(hours=5, minutes=30))
INTENT_SCHEMA = "arthasaar.order_intent.v1"
BROKERS = ("angelone", "zerodha", "upstox", "groww", "dhan")


# --------------------------------------------------------------------------- formatting

def inr(x) -> str:
    """Indian grouping: 1234567.5 -> 12,34,567.50 (no currency symbol, plain ASCII)."""
    try:
        neg = float(x) < 0
        n = abs(float(x))
        whole, frac = divmod(round(n * 100), 100)
        s = str(whole)
        if len(s) > 3:
            head, tail = s[:-3], s[-3:]
            parts = []
            while len(head) > 2:
                parts.insert(0, head[-2:])
                head = head[:-2]
            if head:
                parts.insert(0, head)
            s = ",".join(parts) + "," + tail
        out = "Rs " + s + "." + str(frac).zfill(2)
        return ("-" + out) if neg else out
    except Exception:
        return "Rs -"


def fmt_price(x) -> str:
    try:
        v = float(x)
    except Exception:
        return "-"
    if abs(v - round(v)) < 0.005:
        return str(int(round(v)))
    return ("%.2f" % v).rstrip("0").rstrip(".")


def ist_now() -> str:
    d = datetime.now(IST)
    h = d.hour % 12 or 12
    return "%02d/%02d/%02d, %d:%02d %s IST" % (
        d.day, d.month, d.year % 100, h, d.minute, "AM" if d.hour < 12 else "PM")


def _num(v, default=None):
    if v is None or v == "":
        return default
    try:
        x = float(v)
        return x if x == x and abs(x) != float("inf") else default
    except Exception:
        return default


# --------------------------------------------------------------------------- validation

def load_intent(path: str) -> dict:
    raw = Path(path).read_text(encoding="utf-8")
    obj = json.loads(raw)
    if not isinstance(obj, dict):
        raise ValueError("intent file must contain one JSON object")
    errors = validate_intent(obj)
    if errors:
        raise ValueError("invalid order intent:\n  - " + "\n  - ".join(errors))
    return obj


def validate_intent(it: dict) -> list:
    """Return a list of human-readable problems. Empty list == valid.

    Deliberately strict: an intent is a hand-off to real money, so a missing or contradictory
    field is rejected rather than guessed.
    """
    e = []
    if not isinstance(it, dict):
        return ["intent is not a JSON object"]
    if it.get("schema") != INTENT_SCHEMA:
        e.append("schema must be %r (got %r)" % (INTENT_SCHEMA, it.get("schema")))
    sym = it.get("symbol")
    if not isinstance(sym, str) or not sym.strip():
        e.append("symbol is required")
    side = it.get("side")
    if side not in ("BUY", "SELL"):
        e.append("side must be BUY or SELL")
    qty = it.get("qty")
    if not isinstance(qty, int) or isinstance(qty, bool) or qty <= 0:
        e.append("qty must be a whole number above zero")
        qty = None
    price = _num(it.get("limit_price"))
    if price is None or price <= 0:
        e.append("limit_price must be above zero")
        price = None
    product = it.get("product", "CNC")
    if product not in ("CNC", "MIS"):
        e.append("product must be CNC (delivery) or MIS (intraday)")
    if it.get("order_type", "LIMIT") != "LIMIT":
        e.append("only LIMIT entry orders are supported by this reference bridge")
    exch = it.get("exchange", "NSE")
    if exch != "NSE":
        e.append("only exchange NSE is supported by this reference bridge")
    if it.get("mode", "paper_intent_only") != "paper_intent_only":
        e.append("mode must be paper_intent_only")
    if side == "SELL" and product == "CNC" and it.get("holdings_confirmed") is not True:
        # An intent exported by the paper ticket does not claim you hold the shares. Selling
        # delivery without holdings is rejected by the broker anyway; refuse early for clarity.
        e.append("a CNC SELL needs holdings_confirmed: true in the intent (the paper ticket never "
                 "confirms holdings for you); confirm you hold the shares before selling")
    sl = it.get("stop_loss")
    if sl is not None:
        if not isinstance(sl, dict):
            e.append("stop_loss must be an object or null")
        else:
            trig = _num(sl.get("trigger_price"))
            if trig is None or trig <= 0:
                e.append("stop_loss.trigger_price must be above zero")
            elif side == "BUY" and price is not None and not trig < price:
                e.append("for a BUY, stop_loss.trigger_price must be below limit_price")
            elif side == "SELL" and price is not None and not trig > price:
                e.append("for a SELL, stop_loss.trigger_price must be above limit_price")
    tgt = it.get("target")
    if tgt is not None:
        if not isinstance(tgt, dict):
            e.append("target must be an object or null")
        else:
            lp = _num(tgt.get("limit_price"))
            if lp is None or lp <= 0:
                e.append("target.limit_price must be above zero")
            elif side == "BUY" and price is not None and not lp > price:
                e.append("for a BUY, target.limit_price must be above limit_price")
            elif side == "SELL" and price is not None and not lp < price:
                e.append("for a SELL, target.limit_price must be below limit_price")
    gtt = it.get("gtt")
    if gtt is not None:
        if not isinstance(gtt, dict) or not gtt.get("enabled"):
            e.append("gtt must be null or an object with enabled: true")
        else:
            if gtt.get("validity") not in ("1D", "1W", "1M"):
                e.append("gtt.validity must be 1D, 1W or 1M")
            if sl is None and tgt is None:
                e.append("gtt needs a stop_loss or target to trigger on")
    return e


# --------------------------------------------------------------------------- order plan

def build_plan(it: dict, broker: str) -> list:
    """Turn the validated intent into the legs to place, in order.

    Legs: entry (LIMIT) first; then protective legs. When the intent asked for GTT and the
    broker adapter sketches GTT, protective legs become GTT rules; otherwise they are plain
    SL-M / LIMIT orders and the leg carries an honest note.
    """
    side = it["side"]
    opp = "SELL" if side == "BUY" else "BUY"
    qty = int(it["qty"])
    price = round(float(it["limit_price"]), 2)
    product = it.get("product", "CNC")
    gtt = it.get("gtt") if isinstance(it.get("gtt"), dict) and it["gtt"].get("enabled") else None
    want_gtt = bool(gtt)
    use_gtt = want_gtt and BROKER_META[broker]["gtt"]
    legs = [{
        "leg": "entry", "kind": "order", "order_type": "LIMIT", "side": side, "qty": qty,
        "price": price, "trigger": None, "product": product,
        "note": "Entry limit order. A LIMIT order may not fill; nothing here chases the price."
    }]
    sl = it.get("stop_loss")
    tgt = it.get("target")
    if sl is not None:
        trig = round(float(sl["trigger_price"]), 2)
        if use_gtt:
            legs.append({
                "leg": "stop_loss", "kind": "gtt", "gtt_type": "STOPLOSS_LIMIT", "order_type": "SL",
                "side": opp, "qty": qty, "price": trig, "trigger": trig, "product": product,
                "validity": gtt["validity"],
                "note": "Broker-side GTT stop-loss-limit rule at %s. Limit price equals the trigger in "
                        "this sketch; adjust in your broker app if you want slippage room." % fmt_price(trig)
            })
        else:
            legs.append({
                "leg": "stop_loss", "kind": "order", "order_type": "SL-M", "side": opp, "qty": qty,
                "price": None, "trigger": trig, "product": product,
                "note": "Plain stop-loss market order triggered at %s.%s" % (
                    fmt_price(trig), " GTT was NOT sketched for this broker - this is not a broker-side GTT."
                    if want_gtt else " Sent as a separate order; some brokers reject a sell stop before "
                    "the entry fills or without holdings.")
            })
    if tgt is not None:
        lp = round(float(tgt["limit_price"]), 2)
        if use_gtt:
            legs.append({
                "leg": "target", "kind": "gtt", "gtt_type": "TARGET_LIMIT", "order_type": "LIMIT",
                "side": opp, "qty": qty, "price": lp, "trigger": lp, "product": product,
                "validity": gtt["validity"],
                "note": "Broker-side GTT target-limit rule at %s." % fmt_price(lp)
            })
        else:
            legs.append({
                "leg": "target", "kind": "order", "order_type": "LIMIT", "side": opp, "qty": qty,
                "price": lp, "trigger": None, "product": product,
                "note": "Plain target limit order at %s.%s" % (
                    fmt_price(lp), " GTT was NOT sketched for this broker - this is not a broker-side GTT."
                    if want_gtt else " Resting order; a CNC sell needs the shares in your demat account.")
            })
    return legs


def parse_tokens(path: str) -> dict:
    if not path:
        return {}
    try:
        obj = json.loads(Path(path).read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else {}
    except Exception as exc:  # noqa: BLE001
        raise ValueError("tokens file unreadable: %s" % exc)


def token_for(broker: str, symbol: str, tokens: dict, env_name: str, default_placeholder: str) -> str:
    """Resolve an instrument token: --tokens file > per-symbol env > generic env > placeholder."""
    sym = str(symbol or "").upper()
    bmap = tokens.get(broker) if isinstance(tokens, dict) else None
    if isinstance(bmap, dict) and bmap.get(sym) not in (None, ""):
        return str(bmap[sym])
    if isinstance(bmap, dict) and bmap.get("*") not in (None, ""):
        return str(bmap["*"])
    v = os.environ.get(broker.upper() + "_" + sym + "_TOKEN") or os.environ.get("BROKER_" + sym + "_TOKEN")
    if v:
        return v
    v = os.environ.get(env_name)
    if v:
        return v
    return default_placeholder


# --------------------------------------------------------------------------- TOTP (Angel One)

def totp_now(secret_b32: str, for_time: float | None = None, step: int = 30, digits: int = 6) -> str:
    """RFC 6238 TOTP (SHA1) using only the standard library. Needed only for Angel One login."""
    s = "".join(str(secret_b32).split()).upper()
    pad = (-len(s)) % 8
    key = base64.b32decode(s + "=" * pad)
    counter = int((time.time() if for_time is None else for_time) // step)
    msg = struct.pack(">Q", counter)
    h = hmac.new(key, msg, hashlib.sha1).digest()
    off = h[-1] & 0x0F
    code = (struct.unpack(">I", h[off:off + 4])[0] & 0x7FFFFFFF) % (10 ** digits)
    return str(code).zfill(digits)


# --------------------------------------------------------------------------- adapters
# Each adapter returns (requests, missing). A request is a dict:
#   {"leg", "label", "method", "url", "headers", "body", "form": bool, "auth_step": bool}
# Headers may contain real secrets only when env vars are present. The dry-run printer redacts
# Authorization-like header values, so a preview never leaks a key to the screen or a log.

class Req(dict):
    pass


def _req(leg, label, method, url, headers, body, form=False, auth_step=False):
    return Req(leg=leg, label=label, method=method, url=url, headers=headers, body=body, form=form, auth_step=auth_step)


def _missing_env(names):
    return [n for n in names if not os.environ.get(n)]


def _broker_token(symbol, broker, tokens, env_name, placeholder):
    t = token_for(broker, symbol, tokens, env_name, "")
    return t if t else placeholder


def angel_requests(it, plan, tokens):
    sym = str(it["symbol"]).upper()
    key = os.environ.get("ANGEL_API_KEY", "")
    code = os.environ.get("ANGEL_CLIENT_CODE", "")
    pin = os.environ.get("ANGEL_PIN", "")
    totp_secret = os.environ.get("ANGEL_TOTP_SECRET", "")
    missing = _missing_env(["ANGEL_API_KEY", "ANGEL_CLIENT_CODE", "ANGEL_PIN", "ANGEL_TOTP_SECRET"])
    token = _broker_token(sym, "angelone", tokens, "ANGEL_SYMBOL_TOKEN", "<SYMBOLTOKEN:%s>" % sym)
    if token.startswith("<"):
        missing.append("ANGEL_SYMBOL_TOKEN or --tokens angelone.%s" % sym)
    base = "https://apiconnect.angelone.in"
    totp = totp_now(totp_secret) if totp_secret else "<6-DIGIT TOTP FROM ANGEL_TOTP_SECRET>"
    login_body = {"clientcode": code or "<ANGEL_CLIENT_CODE>", "password": pin or "<ANGEL_PIN>", "totp": totp}
    common = {
        "Content-Type": "application/json", "Accept": "application/json",
        "X-API-KEY": key or "<ANGEL_API_KEY>", "X-Client-Code": code or "<ANGEL_CLIENT_CODE>",
        "X-User-Type": "USER", "X-Source": "web",
    }
    reqs = [_req("login", "Login (JWT for this run only; not stored)", "POST",
                 base + "/rest/auth/angelbroking/user/v1/loginByPassword", dict(common), login_body, auth_step=True)]
    auth_headers = dict(common)
    auth_headers["Authorization"] = "Bearer " + (os.environ.get("ANGEL_JWT_TOKEN") or "<JWT from login response>")
    prod = "DELIVERY" if it.get("product", "CNC") == "CNC" else "INTRADAY"
    for leg in plan:
        if leg["kind"] == "order":
            body = {
                "variety": "NORMAL", "tradingsymbol": sym, "symboltoken": token,
                "transactiontype": leg["side"], "exchange": "NSE", "ordertype": leg["order_type"],
                "producttype": prod, "duration": "DAY",
                "price": 0 if leg["price"] is None else leg["price"],
                "triggerprice": 0 if leg["trigger"] is None else leg["trigger"],
                "squareoff": 0, "stoploss": 0, "quantity": leg["qty"],
            }
            reqs.append(_req(leg["leg"], "Place %s %s order" % (leg["order_type"], leg["side"]), "POST",
                             base + "/rest/secure/angelbroking/order/v1/placeOrder", dict(auth_headers), body))
        else:
            period = {"1D": "DAY", "1W": "WEEK", "1M": "MONTH"}.get(str(leg.get("validity") or "1D"), "DAY")
            body = {
                "tradingsymbol": sym, "symboltoken": token, "exchange": "NSE",
                "transactiontype": leg["side"], "producttype": prod,
                "price": leg["price"], "qty": leg["qty"], "triggerprice": leg["trigger"],
                "disclosedqty": 0, "timeperiod": period, "type": leg["gtt_type"],
            }
            reqs.append(_req(leg["leg"], "Create GTT %s rule" % leg["gtt_type"], "POST",
                             base + "/rest/secure/angelbroking/gtt/v1/createRule", dict(auth_headers), body))
    return reqs, missing, {"jwt_from_login": True}


def zerodha_requests(it, plan, tokens):
    sym = str(it["symbol"]).upper()
    key = os.environ.get("KITE_API_KEY", "")
    access = os.environ.get("KITE_ACCESS_TOKEN", "")
    missing = _missing_env(["KITE_API_KEY", "KITE_ACCESS_TOKEN"])
    hdr = {"X-Kite-Version": "3", "Accept": "application/json",
           "Authorization": "token " + ((key + ":" + access) if (key and access) else "<KITE_API_KEY>:<KITE_ACCESS_TOKEN>")}
    base = "https://api.kite.trade"
    reqs = []
    need_token = any(l["kind"] == "gtt" for l in plan)
    itoken = token_for("zerodha", sym, tokens, "KITE_INSTRUMENT_TOKEN", "")
    if need_token and not itoken:
        missing.append("KITE_INSTRUMENT_TOKEN or --tokens zerodha.%s (numeric instrument_token)" % sym)
        itoken = "<INSTRUMENT_TOKEN:%s>" % sym
    lp = _num(it.get("data_reference", {}).get("last_close"), 0) or 0
    for leg in plan:
        if leg["kind"] == "order":
            form = {
                "tradingsymbol": sym, "exchange": "NSE", "transaction_type": leg["side"],
                "order_type": leg["order_type"], "quantity": leg["qty"],
                "product": leg["product"], "validity": "DAY",
                "price": "" if leg["price"] is None else fmt_price(leg["price"]),
                "trigger_price": "" if leg["trigger"] is None else fmt_price(leg["trigger"]),
                "tag": "arthasaar-intent",
            }
            reqs.append(_req(leg["leg"], "Place %s %s order" % (leg["order_type"], leg["side"]), "POST",
                             base + "/orders/regular", hdr,
                             urllib.parse.urlencode(form), form=True))
        else:
            body = {
                "type": "single",
                "condition": {"exchange": "NSE", "tradingsymbol": sym, "trigger_values": [leg["trigger"]],
                              "last_price": lp, "instrument_token": itoken if not str(itoken).isdigit() else int(itoken)},
                "orders": [{"exchange": "NSE", "tradingsymbol": sym, "transaction_type": leg["side"],
                            "quantity": leg["qty"], "order_type": "LIMIT", "product": leg["product"],
                            "price": leg["price"]}],
            }
            reqs.append(_req(leg["leg"], "Create GTT trigger (%s)" % leg["gtt_type"], "POST",
                             base + "/gtt/triggers", hdr, body))
    return reqs, missing, {}


def upstox_requests(it, plan, tokens):
    sym = str(it["symbol"]).upper()
    access = os.environ.get("UPSTOX_ACCESS_TOKEN", "")
    missing = _missing_env(["UPSTOX_ACCESS_TOKEN"])
    token = _broker_token(sym, "upstox", tokens, "UPSTOX_INSTRUMENT_TOKEN", "")
    if not token:
        missing.append("UPSTOX_INSTRUMENT_TOKEN or --tokens upstox.%s (e.g. NSE_EQ|INE002A01018)" % sym)
        token = "<INSTRUMENT_TOKEN:%s>" % sym
    hdr = {"Content-Type": "application/json", "Accept": "application/json", "Api-Version": "2.0",
           "Authorization": "Bearer " + (access or "<UPSTOX_ACCESS_TOKEN>")}
    base = "https://api-h2.upstox.com"
    prod = "D" if it.get("product", "CNC") == "CNC" else "I"
    reqs = []
    for leg in plan:
        # Upstox GTT/OCO is not sketched here: protective legs are plain orders, matching the plan.
        body = {
            "quantity": leg["qty"], "product": prod, "validity": "DAY",
            "price": 0 if leg["price"] is None else leg["price"],
            "tag": "arthasaar-intent", "instrument_token": token,
            "order_type": "LIMIT" if leg["order_type"] == "LIMIT" else "SL-M",
            "transaction_type": leg["side"], "disclosed_quantity": 0,
            "trigger_price": 0 if leg["trigger"] is None else leg["trigger"],
            "is_amo": False, "slice": False,
        }
        reqs.append(_req(leg["leg"], "Place %s %s order" % (leg["order_type"], leg["side"]), "POST",
                         base + "/v2/order/place", hdr, body))
    return reqs, missing, {}


def groww_requests(it, plan, tokens):
    sym = str(it["symbol"]).upper()
    access = os.environ.get("GROWW_API_TOKEN", "")
    missing = _missing_env(["GROWW_API_TOKEN"])
    hdr = {"Content-Type": "application/json", "Accept": "application/json", "X-API-VERSION": "1.0",
           "Authorization": "Bearer " + (access or "<GROWW_API_TOKEN>")}
    base = "https://api.groww.in"
    prod = "CNC" if it.get("product", "CNC") == "CNC" else "MIS"
    reqs = []
    for i, leg in enumerate(plan):
        body = {
            "trading_symbol": sym, "quantity": leg["qty"],
            "price": 0 if leg["price"] is None else leg["price"],
            "validity": "DAY", "exchange": "NSE", "segment": "CASH", "product": prod,
            "order_type": "LIMIT" if leg["order_type"] == "LIMIT" else "SL_M",
            "transaction_type": leg["side"],
            "order_reference_id": "arthasaar-%s-%d" % (leg["leg"], int(time.time() * 1000) % 100000 + i),
            "remarks": "arthasaar order intent (%s)" % leg["leg"],
        }
        if leg["trigger"] is not None:
            body["trigger_price"] = leg["trigger"]
        reqs.append(_req(leg["leg"], "Place %s %s order" % (leg["order_type"], leg["side"]), "POST",
                         base + "/v1/orders", hdr, body))
    return reqs, missing, {}


def dhan_requests(it, plan, tokens):
    sym = str(it["symbol"]).upper()
    access = os.environ.get("DHAN_ACCESS_TOKEN", "")
    client = os.environ.get("DHAN_CLIENT_ID", "")
    missing = _missing_env(["DHAN_ACCESS_TOKEN", "DHAN_CLIENT_ID"])
    sec_id = _broker_token(sym, "dhan", tokens, "DHAN_SECURITY_ID", "")
    if not sec_id:
        missing.append("DHAN_SECURITY_ID or --tokens dhan.%s (numeric securityId)" % sym)
        sec_id = "<SECURITY_ID:%s>" % sym
    hdr = {"Content-Type": "application/json", "Accept": "application/json",
           "access-token": access or "<DHAN_ACCESS_TOKEN>", "client-id": client or "<DHAN_CLIENT_ID>"}
    base = "https://api.dhan.co"
    prod = "CNC" if it.get("product", "CNC") == "CNC" else "MIS"
    reqs = []
    for leg in plan:
        otype = "LIMIT" if leg["order_type"] == "LIMIT" else "STOP_LOSS_MARKET"
        body = {
            "dhanClientId": client or "<DHAN_CLIENT_ID>", "transactionType": leg["side"],
            "exchangeSegment": "NSE_EQ", "productType": prod, "orderType": otype,
            "validity": "DAY", "securityId": sec_id, "quantity": leg["qty"],
            "price": 0 if leg["price"] is None else leg["price"],
            "triggerPrice": 0 if leg["trigger"] is None else leg["trigger"],
            "disclosedQuantity": 0, "afterOrderId": "", "overrideFlag": "",
        }
        reqs.append(_req(leg["leg"], "Place %s %s order" % (otype, leg["side"]), "POST",
                         base + "/v2/orders", hdr, body))
    return reqs, missing, {}


BROKER_META = {
    "angelone": {
        "label": "Angel One SmartAPI", "gtt": True, "prepare": angel_requests,
        "env": ["ANGEL_API_KEY", "ANGEL_CLIENT_CODE", "ANGEL_PIN", "ANGEL_TOTP_SECRET"],
        "tokens": "symboltoken", "docs": "https://smartapi.angelone.in/docs",
        "login": "Password + TOTP login inside this run; JWT kept in memory only.",
    },
    "zerodha": {
        "label": "Zerodha Kite Connect", "gtt": True, "prepare": zerodha_requests,
        "env": ["KITE_API_KEY", "KITE_ACCESS_TOKEN"],
        "tokens": "instrument_token (numeric, for GTT)", "docs": "https://kite.trade/docs/connect/v3/",
        "login": "No login here: KITE_ACCESS_TOKEN must come from Kite's own login flow.",
    },
    "upstox": {
        "label": "Upstox", "gtt": False, "prepare": upstox_requests,
        "env": ["UPSTOX_ACCESS_TOKEN"], "tokens": "instrument_token (ISIN-keyed, e.g. NSE_EQ|INE...)",
        "docs": "https://upstox.com/developer/api-documentation/",
        "login": "No login here: UPSTOX_ACCESS_TOKEN must come from Upstox's own OAuth flow.",
    },
    "groww": {
        "label": "Groww", "gtt": False, "prepare": groww_requests,
        "env": ["GROWW_API_TOKEN"], "tokens": "trading_symbol only (no token needed)",
        "docs": "https://groww.in/trade-api/docs",
        "login": "No login here: GROWW_API_TOKEN must come from Groww's own API access flow.",
    },
    "dhan": {
        "label": "Dhan", "gtt": False, "prepare": dhan_requests,
        "env": ["DHAN_ACCESS_TOKEN", "DHAN_CLIENT_ID"], "tokens": "securityId (numeric)",
        "docs": "https://dhanhq.co/docs/v2/",
        "login": "No login here: DHAN_ACCESS_TOKEN must come from Dhan's own generate-token flow.",
    },
}

REDACT_HEADERS = ("authorization", "access-token", "x-api-key", "x-client-code", "client-id")


def redact_headers(h):
    out = {}
    for k, v in (h or {}).items():
        if k.lower() in REDACT_HEADERS:
            s = str(v)
            # keep the scheme word, hide the credential itself
            if s.lower().startswith("bearer "):
                out[k] = "Bearer <redacted>"
            elif s.lower().startswith("token "):
                out[k] = "token <redacted>"
            else:
                out[k] = "<redacted>"
        else:
            out[k] = v
    return out


BODY_SECRET_KEYS = ("password", "pin", "totp", "secret", "access_token", "api_secret", "refresh_token",
                   "clientcode", "client-id", "client-code", "dhanclientid")


def _preview_value(k, v):
    s = str(v)
    if any(t in str(k).lower() for t in BODY_SECRET_KEYS) and not (s.startswith("<") and s.endswith(">")):
        return "<redacted>"
    return s


def _redact_body(body):
    """Recursive copy of a JSON body with credential-looking values hidden for the preview."""
    if isinstance(body, dict):
        return {k: ("<redacted>" if (_preview_value(k, v) == "<redacted>") else _redact_body(v)) for k, v in body.items()}
    if isinstance(body, list):
        return [_redact_body(x) for x in body]
    return body


# --------------------------------------------------------------------------- transport (live only)

def http_send(req: dict, timeout: int = 20) -> tuple:
    """Send ONE prepared request. Returns (status_code, parsed_json_or_text). Never retries."""
    url = req["url"]
    if req.get("form") and isinstance(req.get("body"), str):
        data = req["body"].encode("utf-8")
    else:
        data = json.dumps(req.get("body")).encode("utf-8")
    r = urllib.request.Request(url, data=data, method=req.get("method", "POST"), headers=req.get("headers") or {})
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", "replace")
            try:
                return resp.status, json.loads(raw)
            except Exception:
                return resp.status, raw
    except urllib.error.HTTPError as e:
        raw = ""
        try:
            raw = e.read().decode("utf-8", "replace")
        except Exception:
            pass
        try:
            return e.code, json.loads(raw)
        except Exception:
            return e.code, raw
    except Exception as e:  # noqa: BLE001
        return 0, "%s: %s" % (type(e).__name__, e)


# --------------------------------------------------------------------------- preview

def print_preview(it, broker, plan, reqs, missing, extra):
    meta = BROKER_META[broker]
    print("=" * 78)
    print("ArthaSaar broker bridge - DRY RUN (nothing is sent)")
    print("=" * 78)
    print("Prepared : %s" % ist_now())
    print("Intent   : %s  symbol %s  %s %s @ limit %s  product %s  exchange NSE" % (
        it.get("schema"), str(it.get("symbol")).upper(), it.get("side"), it.get("qty"),
        fmt_price(it.get("limit_price")), it.get("product", "CNC")))
    dr = it.get("data_reference") or {}
    if dr:
        print("Data ref : last close %s on %s (%s)" % (
            fmt_price(dr.get("last_close")), dr.get("last_close_date") or "date not stated",
            dr.get("source") or "source not stated"))
    print("Broker   : %s  [%s]  docs: %s" % (meta["label"], broker, meta["docs"]))
    print("Auth     : %s" % meta["login"])
    print("")
    print("ORDER PLAN (in send order)")
    for i, leg in enumerate(plan, 1):
        px = fmt_price(leg["price"]) if leg.get("price") is not None else "market"
        trg = (" trigger %s" % fmt_price(leg["trigger"])) if leg.get("trigger") is not None else ""
        kind = leg["order_type"] if leg["kind"] == "order" else "GTT " + leg["gtt_type"]
        print("  %d. %-9s %-7s %-11s %-6s qty %-6d price %-10s%s" % (
            i, leg["leg"], leg["side"], kind, leg.get("product", ""), leg["qty"], px, trg))
        if leg.get("note"):
            print("     %s" % leg["note"])
    val = float(it["limit_price"]) * int(it["qty"])
    print("")
    print("Entry value (qty x limit): %s  (not including charges, slippage or taxes)" % inr(val))
    print("Charges in intent       : %s" % (
        inr((it.get("charges_estimate") or {}).get("total", 0)) if (it.get("charges_estimate") or {}).get("total") is not None else "not stated"))
    print("")
    print("REQUESTS THIS BRIDGE WOULD MAKE (%d)" % len(reqs))
    for i, rq in enumerate(reqs, 1):
        print("  --- %d. [%s] %s" % (i, rq.get("leg"), rq.get("label")))
        print("  %s %s" % (rq["method"], rq["url"]))
        hdrs = redact_headers(rq.get("headers"))
        for k in sorted(hdrs):
            print("  %s: %s" % (k, hdrs[k]))
        body = rq.get("body")
        if isinstance(body, str):
            pairs = urllib.parse.parse_qsl(body, keep_blank_values=True)
            safe = [(k, _preview_value(k, v)) for k, v in pairs]
            print("  body: %s" % urllib.parse.urlencode(safe))
        else:
            print("  body: %s" % json.dumps(_redact_body(body), ensure_ascii=False))
    if missing:
        print("")
        print("MISSING BEFORE A LIVE RUN (%d):" % len(missing))
        for m in missing:
            print("  - %s" % m)
    else:
        print("")
        print("Environment and tokens for %s are present." % broker)
    print("")
    print("NOTES")
    print("  * Reference sketch only: never tested against real accounts; broker APIs and GTT rules change.")
    print("  * Dry run made no network call. Live needs --live --yes-live and the env vars above.")
    print("  * GTT/stop-loss/target are intentions. ArthaSaar does not watch prices; a trigger is not a fill.")
    print("  * Not investment advice. You alone are accountable for any live order.")
    print("=" * 78)


# --------------------------------------------------------------------------- live

def run_live(it, broker, plan, reqs, missing, args):
    if missing:
        print("REFUSED: live run needs these first:")
        for m in missing:
            print("  - " + m)
        return 2
    val = float(it["limit_price"]) * int(it["qty"])
    if val > args.max_value and not args.allow_large:
        print("REFUSED: entry value %s is above --max-value %s. Re-run with a larger --max-value "
              "(or --allow-large) only if you truly mean it." % (inr(val), inr(args.max_value)))
        return 2
    print("LIVE RUN starting %s: %s %s %s @ %s on %s" % (
        ist_now(), it["side"], it["qty"], it["symbol"], fmt_price(it["limit_price"]), BROKER_META[broker]["label"]))
    extra = {}
    prepared = reqs
    meta = BROKER_META[broker]
    if broker == "angelone":
        # Login first, then rewrite the Authorization header on every order request with the JWT.
        login = prepared[0]
        status, body = http_send(login)
        jwt = ""
        if isinstance(body, dict):
            jwt = str(((body.get("data") or {}).get("jwtToken")) or "")
        if status != 200 or not jwt:
            print("LOGIN FAILED (HTTP %s). No order was sent. Response: %s" % (
                status, _short_body(body)))
            return 1
        print("Login ok. JWT received (kept in memory for this run only).")
        rest = []
        for rq in prepared[1:]:
            r2 = Req(rq)
            r2["headers"] = dict(rq["headers"])
            r2["headers"]["Authorization"] = "Bearer " + jwt
            rest.append(r2)
        prepared = rest
    ordered = [rq for rq in prepared if rq.get("leg") == "entry"] + [rq for rq in prepared if rq.get("leg") != "entry"]
    entry_done = False
    for rq in ordered:
        if rq["leg"] != "entry" and not entry_done:
            print("STOP: entry was not accepted, so protective leg %s was NOT sent." % rq["leg"])
            return 1
        status, body = http_send(rq)
        ok = 200 <= int(status) < 300
        print("%s %s -> HTTP %s %s" % ("OK  " if ok else "FAIL", rq["label"], status, _short_body(body)))
        if not ok:
            if rq["leg"] == "entry":
                print("Entry was rejected. Nothing else was sent.")
            else:
                print("!! WARNING: the entry may be live but %s FAILED. Place stop-loss/target MANUALLY in "
                      "your broker app NOW. This script does not retry." % rq["leg"])
            return 1
        if rq["leg"] == "entry":
            entry_done = True
        time.sleep(0.25)
    print("All legs accepted by the broker (that is not a fill confirmation - check your broker app).")
    return 0


def _short_body(body) -> str:
    try:
        s = body if isinstance(body, str) else json.dumps(body, ensure_ascii=False)
    except Exception:
        s = str(body)
    return s if len(s) <= 300 else s[:300] + "..."


# --------------------------------------------------------------------------- selftest

def sample_intent(**over):
    it = {
        "schema": INTENT_SCHEMA, "created": "2026-12-24T10:00:00.000Z", "mode": "paper_intent_only",
        "broker_connected": False, "sent_to_broker": False, "exchange": "NSE",
        "symbol": "RELIANCE", "yahoo_symbol": "RELIANCE.NS", "side": "BUY", "product": "CNC",
        "order_type": "LIMIT", "qty": 10, "limit_price": 1250.5, "validity": "DAY",
        "data_reference": {"last_close": 1248.0, "last_close_date": "24/12/26", "source": "stocks.json (free EOD, not live)"},
        "stop_loss": {"trigger_price": 1210.0, "order_type": "SL-M", "note": "x"},
        "target": {"limit_price": 1320.0, "note": "x"},
        "gtt": {"enabled": True, "validity": "1W", "trigger_price": 1210.0, "note": "x"},
        "risk": {"per_share": 40.5, "budget": 2000, "budget_qty": 49},
        "charges_estimate": {"total": 21.5, "note": "x"},
    }
    it.update(over)
    return it


def selftest() -> int:
    fails = []

    def check(cond, msg):
        if not cond:
            fails.append(msg)

    good = sample_intent()
    check(validate_intent(good) == [], "sample intent should validate: %r" % validate_intent(good))
    check(any("schema" in x for x in validate_intent(sample_intent(schema="v0"))), "bad schema rejected")
    check(any("side" in x for x in validate_intent(sample_intent(side="HOLD"))), "bad side rejected")
    check(any("qty" in x for x in validate_intent(sample_intent(qty=0))), "zero qty rejected")
    check(any("qty" in x for x in validate_intent(sample_intent(qty=True))), "bool qty rejected")
    check(any("above --max" in x or "limit_price" in x for x in validate_intent(sample_intent(limit_price=-1))), "negative price rejected")
    check(any("below limit_price" in x for x in validate_intent(sample_intent(stop_loss={"trigger_price": 1300.0}))), "BUY SL above entry rejected")
    check(any("above limit_price" in x for x in validate_intent(sample_intent(target={"limit_price": 1200.0}))), "BUY target below entry rejected")
    check(any("holdings_confirmed" in x for x in validate_intent(sample_intent(side="SELL", stop_loss={"trigger_price": 1300.0}, target={"limit_price": 1200.0}))),
          "CNC sell without holdings confirmation rejected")
    check(validate_intent(sample_intent(side="SELL", product="MIS", holdings_confirmed=True,
                                        stop_loss={"trigger_price": 1300.0}, target={"limit_price": 1200.0})) == [],
          "MIS sell with valid levels accepted")
    check(any("gtt" in x for x in validate_intent(sample_intent(stop_loss=None, target=None))), "GTT without levels rejected")
    check(any("gtt" in x for x in validate_intent(sample_intent(gtt={"enabled": True, "validity": "1Y"}))), "bad GTT validity rejected")
    check(any("CNC SELL" in x for x in validate_intent(sample_intent(side="SELL", stop_loss={"trigger_price": 1300.0}, target={"limit_price": 1200.0}, gtt=None))),
          "CNC sell without holdings rejected even without GTT")

    check(totp_now("GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ", for_time=59, digits=8) == "94287082", "RFC 6238 test vector")
    check(inr(1234567.5) == "Rs 12,34,567.50", "inr grouping: %s" % inr(1234567.5))
    check(inr(100) == "Rs 100.00", "inr small")

    # playlist-derived helper checks (symbol mapper, strike resolver, webhook, basket)
    check(normalize_symbol("reliance.ns") == "RELIANCE", "normalize .NS suffix")
    check(normalize_symbol("INFY-EQ") == "INFY", "normalize -EQ suffix")
    check(normalize_symbol("ETHUSDT", market="crypto") == "ETH", "normalize crypto USDT")
    check(normalize_symbol("btc-usd", market="crypto") == "BTC", "normalize crypto -USD")
    check(resolve_option_strike(24312, 50, offset=0, kind="CE")["strike"] == 24300, "ATM strike rounding")
    check(resolve_option_strike(24312, 50, offset=2, kind="CE")["strike"] == 24400, "OTM CE strike offset")
    check(resolve_option_strike(24312, 50, offset=1, kind="PE")["strike"] == 24250, "OTM PE strike offset")
    wh = webhook_to_intent({
        "schema": WEBHOOK_SCHEMA, "symbol": "RELIANCE.NS", "action": "BUY",
        "price": 1250.0, "qty": 10, "slippage_bps": 10,
        "stop_loss": 1220.0, "target": 1310.0, "product": "CNC",
    })
    check(wh["symbol"] == "RELIANCE" and wh["side"] == "BUY" and wh["limit_price"] == 1251.25,
          "webhook converts action to LIMIT with slippage buffer")
    check(validate_intent(wh) == [], "webhook intent passes strict validator")
    wh_exit = webhook_to_intent({
        "schema": WEBHOOK_SCHEMA, "symbol": "INFY", "action": "EXIT_AND_REVERSE",
        "price": 1500.0, "qty": 5, "current_net_qty": 5, "product": "MIS", "holdings_confirmed": True,
    })
    check(wh_exit["side"] == "SELL" and wh_exit["qty"] == 10, "exit-and-reverse doubles qty across flat")
    b_res = validate_basket([good, sample_intent(symbol="TCS", qty=2, limit_price=4000.0,
                                                 stop_loss={"trigger_price": 3900.0},
                                                 target={"limit_price": 4200.0})], max_total_value=50000.0)
    check(b_res["ok"] and b_res["total_value"] == 20505.0, "basket validates within cap: %s" % b_res)
    check(not validate_basket([good], max_total_value=1000.0)["ok"], "basket enforces max total value cap")

    # every adapter: plan + preview requests for GTT and non-GTT intents, without any env vars set
    saved = {k: os.environ.pop(k, None) for k in list(os.environ) if k.startswith(("ANGEL_", "KITE_", "UPSTOX_", "GROWW_", "DHAN_"))}
    try:
        for b in BROKERS:
            plan = build_plan(good, b)
            check(plan[0]["leg"] == "entry" and plan[0]["order_type"] == "LIMIT", b + ": entry first")
            check(len(plan) == 3, b + ": three legs with SL+target")
            if BROKER_META[b]["gtt"]:
                check(all(l["kind"] == "gtt" for l in plan[1:]), b + ": GTT legs when supported")
            else:
                check(all(l["kind"] == "order" for l in plan[1:]), b + ": plain legs when GTT not sketched")
            reqs, missing, _ = BROKER_META[b]["prepare"](good, plan, {})
            check(len(reqs) >= len(plan), b + ": one request per leg (+login)")
            check(len(missing) >= 1, b + ": missing env reported when env is empty")
            # no unresolved placeholder may end up in a live header: redaction keeps secrets hidden
            for rq in reqs:
                for k, v in redact_headers(rq["headers"]).items():
                    check("sk-" not in str(v), b + ": header looks like a raw secret")
            nogtt = sample_intent(gtt=None)
            plan2 = build_plan(nogtt, b)
            check(all(l["kind"] == "order" for l in plan2), b + ": plain SL/target when no GTT requested")
            reqs2, _, _ = BROKER_META[b]["prepare"](nogtt, plan2, {"upstox": {"RELIANCE": "NSE_EQ|INE002A01018"},
                                                                   "dhan": {"RELIANCE": "2885"}, "angelone": {"RELIANCE": "2885"}})
            check(len(reqs2) == (4 if b == "angelone" else 3), b + ": request count without GTT")
            # Kite GTT needs a numeric token: without it the adapter must report it missing
            if b == "zerodha":
                check(any("KITE_INSTRUMENT_TOKEN" in m for m in missing), "zerodha: GTT token missing reported")
            plan3 = build_plan(sample_intent(product="MIS", side="SELL", holdings_confirmed=True,
                                              stop_loss={"trigger_price": 1300.0}, target={"limit_price": 1200.0}), b)
            check(plan3[0]["side"] == "SELL" and plan3[1]["side"] == "BUY" and plan3[2]["side"] == "BUY",
                  b + ": protective legs use the opposite side")
            check(plan3[0]["product"] in ("MIS", "INTRADAY", "I"), b + ": MIS product mapped: %s" % plan3[0]["product"])
    finally:
        for k, v in saved.items():
            if v is not None:
                os.environ[k] = v
    if fails:
        print("SELFTEST FAILED (%d):" % len(fails))
        for f in fails:
            print("  - " + f)
        return 1
    print("broker_bridge selftest: all checks passed (offline; adapters remain untested against live accounts)")
    return 0


# --------------------------------------------------------------------------- playlist-derived helpers

WEBHOOK_SCHEMA = "arthasaar.signal_webhook.v1"


def normalize_symbol(raw: str, market: str = "nse") -> str:
    """Canonical ticker mapper across TradingView/Yahoo/exchange naming quirks.

    Addresses the real-world mismatch (e.g. ETHUSDT vs ETH, RELIANCE.NS vs RELIANCE-EQ).
    """
    s = str(raw or "").strip().upper()
    if ":" in s:
        s = s.split(":")[-1]
    if market.lower() == "crypto":
        for suf in ("-USDT", "USDT", "-USD", "USD", "-INR", "INR", "-PERP", "PERP"):
            if s.endswith(suf) and len(s) > len(suf):
                s = s[:-len(suf)]
                break
        return s.strip()
    for suf in (".NS", ".BO", "-EQ", "-BE"):
        if s.endswith(suf) and len(s) > len(suf):
            s = s[:-len(suf)]
            break
    return s.strip()


def resolve_option_strike(spot: float, step: float, offset: int = 0, kind: str = "CE") -> dict:
    """Resolve dynamic ATM / ITM / OTM option strike from spot without guessing lot sizes."""
    sp = _num(spot)
    st = _num(step)
    if sp is None or sp <= 0 or st is None or st <= 0:
        raise ValueError("spot and step must be positive numbers")
    k = str(kind or "CE").upper()
    if k not in ("CE", "PE"):
        raise ValueError("kind must be CE or PE")
    atm = round(sp / st) * st
    # Positive offset moves OTM: higher for CE, lower for PE.
    strike = atm + (offset * st if k == "CE" else -offset * st)
    if strike <= 0:
        raise ValueError("resolved strike must be positive")
    return {
        "spot": sp,
        "step": st,
        "atm": int(atm) if float(atm).is_integer() else round(atm, 2),
        "strike": int(strike) if float(strike).is_integer() else round(strike, 2),
        "kind": k,
        "offset": int(offset),
    }


def webhook_to_intent(payload: dict) -> dict:
    """Convert an arthasaar.signal_webhook.v1 alert into a strict LIMIT order intent.

    Always applies a configurable slippage buffer (never blind MARKET orders). Supports BUY,
    SELL, and EXIT_AND_REVERSE (using current_net_qty so a reversal crosses cleanly through flat).
    """
    if not isinstance(payload, dict):
        raise ValueError("webhook payload must be a JSON object")
    if payload.get("schema") != WEBHOOK_SCHEMA:
        raise ValueError("webhook schema must be %r" % WEBHOOK_SCHEMA)
    sym = normalize_symbol(payload.get("symbol", ""), market=str(payload.get("market", "nse")))
    if not sym:
        raise ValueError("webhook symbol is required")
    action = str(payload.get("action", "")).upper()
    price = _num(payload.get("price"))
    if price is None or price <= 0:
        raise ValueError("webhook price must be positive")
    qty = payload.get("qty")
    if not isinstance(qty, int) or isinstance(qty, bool) or qty <= 0:
        raise ValueError("webhook qty must be a positive integer")
    slip_bps = _num(payload.get("slippage_bps"), 10.0)
    if slip_bps is None or slip_bps < 0 or slip_bps > 500:
        raise ValueError("slippage_bps must be between 0 and 500")
    cur_net = int(payload.get("current_net_qty", 0) or 0)
    if action == "BUY":
        side, order_qty = "BUY", qty
    elif action == "SELL":
        side, order_qty = "SELL", qty
    elif action == "EXIT_AND_REVERSE":
        if cur_net > 0:
            side, order_qty = "SELL", abs(cur_net) + qty
        elif cur_net < 0:
            side, order_qty = "BUY", abs(cur_net) + qty
        else:
            raise ValueError("EXIT_AND_REVERSE requires non-zero current_net_qty")
    else:
        raise ValueError("action must be BUY, SELL, or EXIT_AND_REVERSE")
    buf = price * (slip_bps / 10000.0)
    limit_px = round(price + buf if side == "BUY" else max(0.05, price - buf), 2)
    sl_val = _num(payload.get("stop_loss"))
    tg_val = _num(payload.get("target"))
    intent = {
        "schema": INTENT_SCHEMA,
        "symbol": sym,
        "exchange": "NSE",
        "side": side,
        "qty": order_qty,
        "product": str(payload.get("product", "CNC")).upper(),
        "order_type": "LIMIT",
        "limit_price": limit_px,
        "mode": "paper_intent_only",
        "holdings_confirmed": bool(payload.get("holdings_confirmed", False)),
        "stop_loss": {"trigger_price": sl_val} if sl_val is not None else None,
        "target": {"limit_price": tg_val} if tg_val is not None else None,
        "gtt": payload.get("gtt"),
        "source": "webhook:" + WEBHOOK_SCHEMA,
    }
    errs = validate_intent(intent)
    if errs:
        raise ValueError("converted intent failed validation: " + "; ".join(errs))
    return intent


def validate_basket(intents: list, max_total_value: float = 100000.0) -> dict:
    """Validate a multi-order watchlist basket and enforce a total notional cap (dry-run safe)."""
    if not isinstance(intents, list) or not intents:
        return {"ok": False, "count": 0, "total_value": 0.0, "errors": ["basket must be a non-empty list"]}
    total = 0.0
    errors = []
    for idx, it in enumerate(intents):
        errs = validate_intent(it)
        if errs:
            errors.append("item[%d]: %s" % (idx, "; ".join(errs)))
        else:
            total += float(it["qty"]) * float(it["limit_price"])
    if total > max_total_value:
        errors.append("total value %s exceeds cap %s" % (inr(total), inr(max_total_value)))
    return {
        "ok": len(errors) == 0,
        "count": len(intents),
        "total_value": round(total, 2),
        "max_total_value": float(max_total_value),
        "errors": errors,
    }


# --------------------------------------------------------------------------- CLI

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="Reference bridge: ArthaSaar order-intent JSON -> broker API sketch. Dry run by default.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Examples:\n"
               "  python scripts/broker_bridge.py --intent intent.json --broker angelone\n"
               "  python scripts/broker_bridge.py --basket basket.json --max-value 50000\n"
               "  python scripts/broker_bridge.py --intent intent.json --broker zerodha --tokens tokens.json --live --yes-live\n"
               "  python scripts/broker_bridge.py --selftest\n")
    ap.add_argument("--intent", help="path to an ArthaSaar order-intent JSON (schema %s)" % INTENT_SCHEMA)
    ap.add_argument("--basket", help="path to a JSON list of order intents for dry-run basket validation")
    ap.add_argument("--broker", choices=BROKERS, default="angelone", help="broker adapter to preview (default angelone)")
    ap.add_argument("--tokens", default="", help="optional JSON mapping broker -> NSE symbol -> instrument token")
    ap.add_argument("--dry-run", action="store_true", help="explicit dry run (already the default; cannot be combined with --live)")
    ap.add_argument("--live", action="store_true", help="actually send requests (also needs --yes-live)")
    ap.add_argument("--yes-live", action="store_true", help="second confirmation for --live")
    ap.add_argument("--max-value", type=float, default=100000.0, help="live entry-value cap in rupees (default 100000)")
    ap.add_argument("--allow-large", action="store_true", help="allow a live entry above --max-value")
    ap.add_argument("--selftest", action="store_true", help="run offline validation checks and exit")
    ap.add_argument("--list-brokers", action="store_true", help="list adapters, env vars and docs links")
    args = ap.parse_args(argv)

    if args.selftest:
        return selftest()
    if args.list_brokers:
        print("Reference adapters (sketches from public docs; NOT tested against live accounts):")
        for b in BROKERS:
            m = BROKER_META[b]
            print("  %-9s %s" % (b, m["label"]))
            print("            env: %s" % ", ".join(m["env"]))
            print("            instrument token: %s" % m["tokens"])
            print("            GTT sketched: %s   docs: %s" % ("yes" if m["gtt"] else "no (plain SL/target orders)", m["docs"]))
            print("            auth: %s" % m["login"])
        return 0
    if args.basket:
        if args.live:
            print("REFUSED: --basket is dry-run validation only; never auto-sends multiple live orders.")
            return 2
        try:
            items = json.loads(Path(args.basket).read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            print("REFUSED: %s" % exc)
            return 2
        rep = validate_basket(items, max_total_value=args.max_value)
        print("basket check: ok=%s | count=%d | total=%s | cap=%s"
              % (rep["ok"], rep["count"], inr(rep["total_value"]), inr(rep["max_total_value"])))
        for err in rep["errors"]:
            print("  - " + err)
        return 0 if rep["ok"] else 2
    if not args.intent:
        ap.error("--intent FILE is required (or use --basket / --selftest / --list-brokers)")
    if args.dry_run and args.live:
        print("REFUSED: --dry-run and --live cannot be combined. Pick one.")
        return 2
    if args.live and not args.yes_live:
        print("REFUSED: --live also needs --yes-live. Run without --live first to read the dry-run preview.")
        return 2
    try:
        it = load_intent(args.intent)
    except Exception as exc:  # noqa: BLE001
        print("REFUSED: %s" % exc)
        return 2
    try:
        tokens = parse_tokens(args.tokens)
    except Exception as exc:  # noqa: BLE001
        print("REFUSED: %s" % exc)
        return 2
    broker = args.broker
    plan = build_plan(it, broker)
    reqs, missing, _ = BROKER_META[broker]["prepare"](it, plan, tokens)
    if not args.live:
        print_preview(it, broker, plan, reqs, missing, {})
        return 0
    return run_live(it, broker, plan, reqs, missing, args)


if __name__ == "__main__":
    try:
        _rc = main()
    except SystemExit as _e:
        if isinstance(_e.code, str):
            print(_e.code, file=sys.stderr)
            _rc = 1
        else:
            _rc = _e.code if isinstance(_e.code, int) else (0 if _e.code is None else 1)
    import os as _os
    _sys = sys
    _sys.stdout.flush()
    _sys.stderr.flush()
    _os._exit(_rc)
