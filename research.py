#!/usr/bin/env python3
"""Rolling 3-day backtest of the Steady Trend Basket weights.

Daily approximation of the live rule: the grade for day t uses only data
up to day t-1 (close versus its 5-day mean and versus the close before
it), and that grade earns day t's return, so there is no lookahead.
Reports the distribution of 3-trading-day windows over the past year and
the share with positive MPPM(gamma=10), the contest score.
"""

import json
import math
import statistics
import urllib.request

CAPS = {"SPY": 0.20, "QQQ": 0.20, "NVDA": 0.10, "AAPL": 0.10, "MSFT": 0.10}


def daily_closes(symbol):
    url = ("https://query1.finance.yahoo.com/v8/finance/chart/" + symbol
           + "?range=2y&interval=1d")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        result = json.loads(resp.read().decode())["chart"]["result"][0]
    closes = result["indicators"]["quote"][0]["close"]
    return [c for c in closes if c is not None]


def grade_at(closes, t):
    """Grade from information available at the end of day t-1."""
    prev = closes[t - 1]
    mean5 = sum(closes[t - 5:t]) / 5.0
    above_mean = prev >= mean5
    above_before = prev >= closes[t - 2]
    if above_mean and above_before:
        return 1.0
    if above_mean or above_before:
        return 0.6
    return 0.25


def daily_returns(series):
    length = min(len(v) for v in series.values())
    series = {s: v[-length:] for s, v in series.items()}
    out = []
    for t in range(6, length):
        spy_grade = grade_at(series["SPY"], t)
        weights = {}
        for symbol, cap in CAPS.items():
            w = cap * grade_at(series[symbol], t)
            if spy_grade < 0.6:
                w *= 0.5
            weights[symbol] = w
        total = sum(weights.values())
        if total > 0.70:
            weights = {s: w * 0.70 / total for s, w in weights.items()}
        day = 0.0
        for symbol, w in weights.items():
            closes = series[symbol]
            day += w * (closes[t] / closes[t - 1] - 1.0)
        out.append(day)
    return out


def mppm(returns, gamma=10.0, periods=252):
    if not returns:
        return 0.0
    mean_log = sum(math.log1p(r) for r in returns) / len(returns)
    var = statistics.pvariance([math.log1p(r) for r in returns])
    return periods * (mean_log - 0.5 * (gamma - 1.0) * var)


def main():
    series = {s: daily_closes(s) for s in CAPS}
    rets = daily_returns(series)
    windows = []
    for i in range(len(rets) - 2):
        chunk = rets[i:i + 3]
        total = math.prod(1.0 + r for r in chunk) - 1.0
        peak, worst_dd = 1.0, 0.0
        equity = 1.0
        for r in chunk:
            equity *= 1.0 + r
            peak = max(peak, equity)
            worst_dd = min(worst_dd, equity / peak - 1.0)
        windows.append((total, mppm(chunk), worst_dd))
    totals = [w[0] for w in windows]
    scores = [w[1] for w in windows]
    print("windows:", len(windows))
    print("mean 3d return: %.4f%%" % (100 * statistics.mean(totals)))
    print("median 3d return: %.4f%%" % (100 * statistics.median(totals)))
    print("positive windows: %.1f%%"
          % (100 * sum(1 for t in totals if t > 0) / len(totals)))
    print("MPPM>0 windows: %.1f%%"
          % (100 * sum(1 for s in scores if s > 0) / len(scores)))
    print("mean annualised MPPM: %.4f%%" % (100 * statistics.mean(scores)))
    print("worst 3d return: %.4f%%" % (100 * min(totals)))
    print("mean max drawdown: %.4f%%"
          % (100 * statistics.mean([w[2] for w in windows])))


if __name__ == "__main__":
    main()
