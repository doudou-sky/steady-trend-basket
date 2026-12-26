#!/usr/bin/env python3
"""
backtest.py – simple low‑drawdown US‑equities sanity check.
Only Python 3 standard library is used.
"""

import sys
import json
import urllib.request
import datetime
import time
import math
from collections import defaultdict

# ----------------------------------------------------------------------
# Configuration
# ----------------------------------------------------------------------
SYMBOLS = ["SPY", "QQQ", "NVDA", "AAPL", "MSFT"]
BASE_WEIGHTS = {
    "SPY": 0.20,
    "QQQ": 0.20,
    "NVDA": 0.10,
    "AAPL": 0.10,
    "MSFT": 0.10,
}
TRAN_COST = 0.0002          # 2 bps per turnover
GAMMA = 10.0                # for MPPM
WINDOW_DAYS = 3
LOOKBACK_DAYS = 252         # ~1 year for sliding windows
SMA_PERIOD = 5

# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------
def fetch_symbol(symbol: str):
    """Download daily adjusted close data for a symbol from Yahoo."""
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/"
           f"{symbol}?interval=1d&range=2y")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.load(resp)
    except Exception as e:
        print(f"Error fetching {symbol}: {e}", file=sys.stderr)
        sys.exit(1)

    try:
        result = data["chart"]["result"][0]
        timestamps = result["timestamp"]
        adj = result["indicators"]["adjclose"][0].get("adjclose")
        if adj is None:
            adj = result["indicators"]["quote"][0].get("close")
        prices = [p if p is not None else None for p in adj]
    except Exception:
        print(f"Malformed data for {symbol}", file=sys.stderr)
        sys.exit(1)

    # convert timestamps to ISO dates (UTC)
    dates = [datetime.datetime.utcfromtimestamp(ts).date().isoformat()
             for ts in timestamps]
    return dict(zip(dates, prices))


def align_data(symbol_data: dict):
    """Keep only dates present for all symbols and drop None values."""
    common_dates = set.intersection(
        *(set(d.keys()) for d in symbol_data.values()))
    common_dates = sorted(common_dates)
    aligned = {sym: [] for sym in SYMBOLS}
    for d in common_dates:
        ok = True
        for sym in SYMBOLS:
            price = symbol_data[sym][d]
            if price is None:
                ok = False
                break
        if ok:
            for sym in SYMBOLS:
                aligned[sym].append(symbol_data[sym][d])
    return common_dates, aligned


def daily_returns(prices: list):
    """Simple returns from price list."""
    returns = []
    for i in range(1, len(prices)):
        if prices[i-1] == 0:
            returns.append(0.0)
        else:
            returns.append(prices[i] / prices[i-1] - 1.0)
    return returns


def sma(series: list, period: int, idx: int):
    """Simple moving average ending at idx (inclusive)."""
    if idx - period + 1 < 0:
        return None
    window = series[idx - period + 1: idx + 1]
    if any(v is None for v in window):
        return None
    return sum(window) / period


def compute_scores(prices: dict):
    """
    For each day produce a score per symbol:
    1.0 if price>5‑day SMA AND previous day return>0
    0.6 if exactly one condition true
    0.25 otherwise
    Global scale = 0.5 if SPY score==0.25 else 1.0.
    Returns list of dicts: [{sym:score,..., 'scale':...}, ...]
    """
    n = len(prices[SYMBOLS[0]])  # same length for all
    # pre‑compute returns per symbol
    rets = {sym: daily_returns(prices[sym]) for sym in SYMBOLS}
    scores = []

    for t in range(1, n):  # start from day 1 (need previous day)
        day_score = {}
        spy_score = None
        for sym in SYMBOLS:
            # signal uses only data up to t-1 close; earns day t return
            price = prices[sym][t - 1]
            sma_val = sma(prices[sym], SMA_PERIOD, t - 1)
            cond1 = sma_val is not None and price > sma_val
            cond2 = t >= 2 and rets[sym][t - 2] > 0
            if cond1 and cond2:
                sc = 1.0
            elif cond1 or cond2:
                sc = 0.6
            else:
                sc = 0.25
            day_score[sym] = sc
            if sym == "SPY":
                spy_score = sc
        scale = 0.5 if spy_score == 0.25 else 1.0
        day_score["scale"] = scale
        scores.append(day_score)
    return scores, rets


def simulate(prices: dict, scores: list, rets: dict):
    """
    Simulate daily equity curve.
    Returns list of daily portfolio returns (after costs) aligned with scores.
    """
    equity = 1.0
    eq_curve = [equity]
    prev_target = {sym: 0.0 for sym in SYMBOLS}  # start fully in cash

    for i, day in enumerate(scores):
        scale = day["scale"]
        # target weight for each asset = base * score * scale
        target = {sym: BASE_WEIGHTS[sym] * day[sym] * scale for sym in SYMBOLS}
        # turnover cost
        turnover = sum(abs(target[sym] - prev_target[sym]) for sym in SYMBOLS)
        cost = TRAN_COST * turnover
        # portfolio return = sum(target_i * ret_i) - cost
        ret = sum(target[sym] * rets[sym][i] for sym in SYMBOLS) - cost
        equity *= (1.0 + ret)
        eq_curve.append(equity)
        prev_target = target
    # convert to daily returns (len = len(scores))
    daily_ret = [eq_curve[i+1] / eq_curve[i] - 1.0 for i in range(len(scores))]
    return daily_ret


def max_drawdown(equity_curve):
    """Maximum drawdown given a list of equity values (starting at 1)."""
    peak = equity_curve[0]
    max_dd = 0.0
    for v in equity_curve:
        if v > peak:
            peak = v
        dd = (peak - v) / peak
        if dd > max_dd:
            max_dd = dd
    return max_dd


def mppm_daily(returns):
    """Daily MPPM using gamma."""
    if not returns:
        return 0.0
    exp_term = sum(math.exp(-GAMMA * r) for r in returns) / len(returns)
    return - (1.0 / GAMMA) * math.log(exp_term)


def evaluate_windows(daily_ret, dates):
    """
    Slide a 3‑day window over the last LOOKBACK_DAYS of data.
    For each window compute total return, max drawdown, MPPM (3‑day and 5‑day).
    Returns list of dicts with those metrics.
    """
    results = []
    n = len(daily_ret)
    start_idx = max(0, n - LOOKBACK_DAYS - WINDOW_DAYS + 1)
    for i in range(start_idx, n - WINDOW_DAYS + 1):
        window_ret = daily_ret[i:i + WINDOW_DAYS]
        # equity curve for window (starting at 1)
        equity = [1.0]
        for r in window_ret:
            equity.append(equity[-1] * (1.0 + r))
        total_ret = equity[-1] - 1.0
        mdd = max_drawdown(equity)
        mppm3 = mppm_daily(window_ret) * 252  # annualized
        # 5‑day version: prepend two zero‑return days
        mppm5 = mppm_daily([0.0, 0.0] + window_ret) * 252
        results.append({
            "start_date": dates[i + 1],   # align with first return day
            "total_ret": total_ret,
            "max_dd": mdd,
            "mppm3": mppm3,
            "mppm5": mppm5,
        })
    return results


def aggregate_stats(res):
    """Compute aggregate metrics over a list of window results."""
    if not res:
        return {}
    total_rets = [r["total_ret"] for r in res]
    mppms = [r["mppm3"] for r in res]
    mdds = [r["max_dd"] for r in res]

    def mean(v): return sum(v) / len(v) if v else 0.0
    def median(v):
        s = sorted(v)
        n = len(s)
        return (s[n // 2] + s[(n - 1) // 2]) / 2.0 if n else 0.0

    agg = {
        "mean_ret": mean(total_rets),
        "median_ret": median(total_rets),
        "pct_pos": 100.0 * sum(1 for x in total_rets if x > 0) / len(total_rets),
        "pct_mppm_pos": 100.0 * sum(1 for x in mppms if x > 0) / len(mppms),
        "mean_mppm_ann": mean(mppms),
        "worst_ret": min(total_rets),
        "mean_max_dd": mean(mdds),
    }
    return agg


def print_table(agg):
    """Compact table of aggregate stats."""
    hdr = ["Metric", "Value"]
    rows = [
        ("Mean 3‑day ret", f"{agg['mean_ret']*100:.2f}%"),
        ("Median 3‑day ret", f"{agg['median_ret']*100:.2f}%"),
        ("% windows >0 ret", f"{agg['pct_pos']:.1f}%"),
        ("% windows MPPM>0", f"{agg['pct_mppm_pos']:.1f}%"),
        ("Mean MPPM (ann.)", f"{agg['mean_mppm_ann']*100:.2f}%"),
        ("Worst 3‑day ret", f"{agg['worst_ret']*100:.2f}%"),
        ("Mean max drawdown", f"{agg['mean_max_dd']*100:.2f}%"),
    ]
    col1 = max(len(hdr[0]), max(len(r[0]) for r in rows))
    col2 = max(len(hdr[1]), max(len(r[1]) for r in rows))
    line = f"{hdr[0]:<{col1}}  {hdr[1]:>{col2}}"
    print(line)
    print("-" * (col1 + col2 + 2))
    for k, v in rows:
        print(f"{k:<{col1}}  {v:>{col2}}")


def main():
    # ------------------------------------------------------------------
    # Data download & alignment
    # ------------------------------------------------------------------
    raw = {sym: fetch_symbol(sym) for sym in SYMBOLS}
    dates, aligned = align_data(raw)
    if len(dates) < SMA_PERIOD + WINDOW_DAYS + 1:
        print("Not enough data after alignment.", file=sys.stderr)
        sys.exit(1)

    # ------------------------------------------------------------------
    # Score & return generation
    # ------------------------------------------------------------------
    scores, rets = compute_scores(aligned)
    daily_ret = simulate(aligned, scores, rets)

    # ------------------------------------------------------------------
    # Window evaluation
    # ------------------------------------------------------------------
    windows = evaluate_windows(daily_ret, dates)

    agg = aggregate_stats(windows)
    print("\n=== Aggregate statistics over 3‑day windows ===")
    print_table(agg)

    # ------------------------------------------------------------------
    # Most recent window details
    # ------------------------------------------------------------------
    if windows:
        recent = windows[-1]
        print("\n=== Most recent 3‑day window ===")
        print(f"Start date   : {recent['start_date']}")
        print(f"Total return : {recent['total_ret']*100:.2f}%")
        print(f"Max drawdown : {recent['max_dd']*100:.2f}%")
        print(f"MPPM (3‑day) : {recent['mppm3']*100:.2f}% annualized")
        print(f"MPPM (5‑day) : {recent['mppm5']*100:.2f}% annualized")

if __name__ == "__main__":
    main()
