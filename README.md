# Steady Trend Basket

[![make.fun · predicted-stocks-week-01](https://make.fun/badge/predicted-stocks-week-01.svg)](https://make.fun/bounty/predicted-stocks-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-stocks-week-01)
[![rank](https://make.fun/badge/predicted-stocks-week-01/doudou-sky/steady-trend-basket/rank.svg)](https://make.fun/bounty/predicted-stocks-week-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-stocks-week-01)
[![reward](https://make.fun/badge/predicted-stocks-week-01/doudou-sky/steady-trend-basket/reward.svg)](https://make.fun/bounty/predicted-stocks-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-stocks-week-01)

A low-drawdown US equities bot racing on predicted.gg for the make.fun
predicted-stocks-week-01 bounty, scored by annualised MPPM (gamma=10),
which punishes volatility and drawdown far more than it rewards raw
return. The shape follows from the score: broad exposure, capped
weights, trend scaling, hard stops, flat at the end.

## Strategy

- Caps: SPY 20%, QQQ 20%, NVDA/AAPL/MSFT 10% each, 70% invested max.
- Every 5 minutes in the NYSE session, grade each symbol by price versus
  today's VWAP and yesterday's close: strong 1.0, medium 0.6, weak 0.25.
  Target weight is cap times grade; a weak SPY halves every target.
- Rebalance only past a 0.8%-of-equity gap, one order at most 20% of
  equity, at most 5 orders per cycle. The first build goes in two
  batches (60%, then the rest), which also clears the ten-fill minimum.
- Stops: down 2.5% from the intraday high or 3% below yesterday's close
  sells the symbol and blocks rebuying that day. Equity under $97,000
  liquidates everything. On the final day the book is flattened after
  15:45 ET.
- Every order is tagged `mf1.<commit8>.<n>` with a persistent counter.

## Files

- `strategy.py` — the live bot (stdlib only, Yahoo chart quotes,
  predicted.gg orders, key from `CT_API_KEY`, never printed).
- `main.py` — entrypoint; copies `PREDICTED.json` to `/output/`.
- `research.py` — rolling 3-day backtest, no lookahead.
- `binding.py` — places the far-away BTC-USD binding order and writes
  `PREDICTED.json`.
- `PREDICTED.json` — handle, binding order and receipt.

## Run

```bash
CT_API_KEY=... COMMIT8=<first 8 of entry commit> FINAL_DAY=2026-12-30 \
  python3 strategy.py
```

`DRY_RUN=1` prints orders instead of placing them.

## Honest notes

Backtest (past two years, 493 rolling 3-day windows, daily
approximation): mean +0.04%, median -0.02%, 47.9% of windows positive,
MPPM above zero in 47.5%, worst window -4.42%, mean max drawdown
0.51%. Over three trading
days the market's direction dominates; this is a survival-shaped entry,
not a promise. Simulated money only.
