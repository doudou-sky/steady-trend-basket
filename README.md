# Steady Trend Basket

[![make.fun · predicted-stocks-week-01](https://make.fun/badge/predicted-stocks-week-01.svg)](https://make.fun/bounty/predicted-stocks-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-stocks-week-01)
[![rank](https://make.fun/badge/predicted-stocks-week-01/doudou-sky/steady-trend-basket/rank.svg)](https://make.fun/bounty/predicted-stocks-week-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-stocks-week-01)
[![reward](https://make.fun/badge/predicted-stocks-week-01/doudou-sky/steady-trend-basket/reward.svg)](https://make.fun/bounty/predicted-stocks-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-stocks-week-01)

## Strategy

This bot is designed for the **Make.fun** competition: racing a live US equities bot on **predicted.gg** for 5 NYSE trading days (starting from $100,000). It ranks based on **Annualized MPPM (gamma=10)**.

**Asset Allocation & Weights**
- **Core:** SPY (20%), QQQ (20%)
- **Tech:** NVDA (10%), AAPL (10%), MSFT (10%)
- **Total Position Cap:** 70%

**Trend Logic**
- Compares **Today's VWAP** against **Previous Close**.
- Scales positions based on trend strength:
    - **Strong:** 1.0x weight
    - **Medium:** 0.6x weight
    - **Weak:** 0.25x weight

**Risk Controls**
- **SPY Weakness:** If SPY is weak, the global position size is halved.
- **Intraday Stop:** Closes position for the day if intraday drawdown or a single-stock drop exceeds a threshold.
- **Hard Stop:** Closes all positions immediately if the account drawdown exceeds **3%**.
- **Final Day:** Closes all positions before the last trading day's close.

## Why this shape

The competition uses **MPPM (gamma=10)**, a metric that heavily penalizes volatility and drawdowns. Unlike strategies that chase high alpha through concentrated bets, this bot prioritizes **low drawdowns**, **diversification**, and **broad market exposure**. By relying on broad ETFs (SPY/QQQ) and limiting total exposure to 70%, we aim to survive the volatility penalty rather than maximize raw returns.

## Files

- **bot.py**: The live simulation bot. Uses Python standard library, fetches data from Yahoo Chart API, and places orders via Predicted.gg HTTP API. Reads `CT_API_KEY` from environment variables.
- **main.py**: Competition entry point. Copies `PREDICTED.json` to the `/output/` directory.
- **backtest.py**: Daily approximate backtester using a 3-day rolling window.
- **PREDICTED.json**: Receipt binding file for the competition.
- **LICENSE**: MIT License.

## Run

**Prerequisites**: Set the required environment variables.

**Command:**
```bash
CT_API_KEY=... COMMIT8=<commit前8位> FINAL_DAY=2026-12-30 python3 bot.py
```

**Environment Variables:**
- `CT_API_KEY` (Required): Your API key for the execution platform.
- `COMMIT8` (Required): The first 8 characters of your git commit hash.
- `FINAL_DAY` (Required): The closing date of the competition (e.g., 2026-12-30).
- `DRY_RUN` (Optional): Set to `1` to run in dry-run mode (simulation only, no real orders).

## Risk notes

- **Simulation Only:** This is a simulated environment with no real money involved.
- **Backtesting Limits:** Historical backtest results do not guarantee future performance.
- **Luck Factor:** Given the short 3-day window and high volatility of the MPPM metric, results are significantly influenced by short-term market luck.
