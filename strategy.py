#!/usr/bin/env python3
"""Steady Trend Basket: a low-drawdown US equities bot for predicted.gg.

Strategy
--------
Core/satellite basket with hard caps: SPY 20%, QQQ 20%, NVDA/AAPL/MSFT 10%
each, never more than 70% invested. Every five minutes during the NYSE
session each symbol is graded by where its price sits versus today's VWAP
and yesterday's close (strong 1.0 / medium 0.6 / weak 0.25) and the target
weight is scaled by that grade. A weak SPY halves every target. Rebalance
only when the gap is at least 0.8% of equity, one order at most 20% of
equity, at most five orders per cycle. The first build is split into two
batches (60% then the rest) so the entry clears the ten-fill minimum.

Risk stops: a symbol that falls 2.5% from its intraday high or 3% below
yesterday's close is sold and not rebought that day. Equity under $97,000
liquidates everything and stops buying. On FINAL_DAY everything is sold
after 15:45 ET so the book ends flat.

Every order carries the client_order_id tag mf1.<COMMIT8>.<n> with a
persistent counter. Quotes come from Yahoo's chart API (5-minute bars).
The API key is read from CT_API_KEY only and never printed.
"""

import json
import os
import sys
import time
import urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
API = os.environ.get("CT_API_BASE", "https://predicted.gg").rstrip("/")
KEY = os.environ.get("CT_API_KEY", "")
COMMIT8 = os.environ.get("COMMIT8", "00000000")
FINAL_DAY = os.environ.get("FINAL_DAY", "")
DRY = os.environ.get("DRY_RUN") == "1"
STATE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "state.json")

CAPS = {"SPY": 0.20, "QQQ": 0.20, "NVDA": 0.10, "AAPL": 0.10, "MSFT": 0.10}
MAX_INVESTED = 0.70
MIN_GAP = 0.008          # rebalance threshold, fraction of equity
MAX_ORDER = 0.20         # single order cap, fraction of equity
MAX_ORDERS = 5           # per cycle
FIRST_BATCH = 0.60       # fraction of target on the first build
EQUITY_FLOOR = 97000.0   # below this, liquidate and stop


def log(msg):
    print(datetime.now(ET).strftime("%Y-%m-%d %H:%M:%S ET"), msg, flush=True)


def api(method, path, body=None):
    req = urllib.request.Request(API + path, method=method)
    req.add_header("Authorization", "Bearer " + KEY)
    req.add_header("User-Agent", "Mozilla/5.0")
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        req.add_header("Content-Type", "application/json")
    last = None
    for _ in range(3):
        try:
            with urllib.request.urlopen(req, data=data, timeout=30) as resp:
                return json.loads(resp.read().decode())
        except Exception as exc:
            last = exc
            time.sleep(2)
    raise last


def load_state():
    try:
        with open(STATE_PATH) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"counter": 0, "built": False, "stopped": {}, "halted": False}


def save_state(state):
    with open(STATE_PATH, "w") as f:
        json.dump(state, f)


def quote(symbol):
    """Today's price, VWAP, intraday high and yesterday's close, or None."""
    url = ("https://query1.finance.yahoo.com/v8/finance/chart/" + symbol
           + "?range=5d&interval=5m&includePrePost=false")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        result = json.loads(resp.read().decode())["chart"]["result"][0]
    stamps = result["timestamp"]
    bars = result["indicators"]["quote"][0]
    today = datetime.now(ET).date()
    rows = []
    for i, ts in enumerate(stamps):
        close = bars["close"][i]
        if close is None:
            continue
        when = datetime.fromtimestamp(ts, ET)
        rows.append((when, bars["high"][i] or close, bars["low"][i] or close,
                     close, bars["volume"][i] or 0))
    if not rows:
        return None
    todays = [r for r in rows if r[0].date() == today]
    earlier = [r for r in rows if r[0].date() < today]
    if not todays or not earlier:
        return None
    prev_close = earlier[-1][3]
    volume = sum(r[4] for r in todays)
    if volume > 0:
        vwap = sum(((r[1] + r[2] + r[3]) / 3.0) * r[4] for r in todays) / volume
    else:
        vwap = todays[-1][3]
    return {"price": todays[-1][3], "vwap": vwap,
            "high": max(r[1] for r in todays), "prev_close": prev_close}


def grade(q):
    above_vwap = q["price"] >= q["vwap"]
    above_prev = q["price"] >= q["prev_close"]
    if above_vwap and above_prev:
        return 1.0
    if above_vwap or above_prev:
        return 0.6
    return 0.25


def place(state, symbol, side, notional):
    state["counter"] += 1
    tag = "mf1.%s.%d" % (COMMIT8, state["counter"])
    body = {"symbol": symbol, "asset_class": "equity", "side": side,
            "type": "market", "notional": "%.2f" % notional,
            "time_in_force": "day", "client_order_id": tag}
    if DRY:
        log("DRY %s %s $%.2f tag=%s" % (side, symbol, notional, tag))
        return True
    try:
        resp = api("POST", "/v1/orders", body)
        log("%s %s $%.2f tag=%s -> %s" % (side, symbol, notional, tag,
                                           resp.get("status", resp)))
        return True
    except Exception as exc:  # keep the loop alive on a rejected order
        log("order failed %s %s: %s" % (side, symbol, exc))
        return False


def cycle(state):
    now = datetime.now(ET)
    account = api("GET", "/v1/account")
    equity = float(account.get("equity") or account.get("cash") or 0)
    positions = {}
    for pos in api("GET", "/v1/positions").get("positions", []):
        positions[pos["symbol"]] = float(pos.get("market_value") or 0)
    quotes = {}
    for symbol in CAPS:
        try:
            q = quote(symbol)
        except Exception as exc:
            log("quote failed %s: %s" % (symbol, exc))
            q = None
        if q:
            quotes[symbol] = q
    if not quotes or equity <= 0:
        log("no quotes or equity; skipping cycle")
        return

    final_flat = FINAL_DAY == now.strftime("%Y-%m-%d") and (
        now.hour > 15 or (now.hour == 15 and now.minute >= 45))
    if equity < EQUITY_FLOOR:
        state["halted"] = True
    if final_flat or state["halted"]:
        for symbol, value in positions.items():
            if value >= 1.0:
                place(state, symbol, "sell", value)
        save_state(state)
        log("flat mode (final=%s halted=%s) equity=%.2f"
            % (final_flat, state["halted"], equity))
        return

    today = now.strftime("%Y-%m-%d")
    spy_weak = "SPY" in quotes and grade(quotes["SPY"]) < 0.6
    targets = {}
    for symbol, cap in CAPS.items():
        if symbol not in quotes:
            continue
        q = quotes[symbol]
        if state["stopped"].get(symbol) == today:
            targets[symbol] = 0.0
            continue
        if (q["price"] <= q["high"] * 0.975
                or q["price"] <= q["prev_close"] * 0.97):
            state["stopped"][symbol] = today
            targets[symbol] = 0.0
            log("stop %s price=%.2f high=%.2f prev=%.2f"
                % (symbol, q["price"], q["high"], q["prev_close"]))
            continue
        weight = cap * grade(q)
        if spy_weak:
            weight *= 0.5
        targets[symbol] = weight
    total = sum(targets.values())
    if total > MAX_INVESTED:
        targets = {s: w * MAX_INVESTED / total for s, w in targets.items()}

    first_build = not state["built"] and not positions
    orders = 0
    for symbol in sorted(targets, key=lambda s: -abs(
            targets[s] * equity - positions.get(s, 0.0))):
        if orders >= MAX_ORDERS:
            break
        goal = targets[symbol] * equity
        if first_build:
            goal *= FIRST_BATCH
        gap = goal - positions.get(symbol, 0.0)
        if abs(gap) < MIN_GAP * equity and positions.get(symbol, 0.0) > 0:
            continue
        if abs(gap) < 1.0:
            continue
        notional = min(abs(gap), MAX_ORDER * equity)
        if place(state, symbol, "buy" if gap > 0 else "sell", notional):
            orders += 1
    if first_build and orders:
        state["built"] = True
    save_state(state)
    log("cycle equity=%.2f spy_weak=%s orders=%d targets=%s"
        % (equity, spy_weak, orders,
           {s: round(w, 3) for s, w in targets.items()}))


def market_open(now):
    if now.weekday() >= 5:
        return False
    minutes = now.hour * 60 + now.minute
    return 9 * 60 + 30 <= minutes < 16 * 60


def main():
    if not KEY and not DRY:
        sys.exit("CT_API_KEY is not set")
    state = load_state()
    log("start commit8=%s final_day=%s dry=%s" % (COMMIT8, FINAL_DAY, DRY))
    while True:
        now = datetime.now(ET)
        if market_open(now):
            try:
                cycle(state)
            except Exception as exc:
                log("cycle error: %s" % exc)
            time.sleep(300)
        else:
            time.sleep(60)


if __name__ == "__main__":
    main()
