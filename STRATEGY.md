# STRATEGY.md — BTC Ledger bot

## The game

The bot starts with 1 BTC, trades ETH, SOL and RAY against BTC on
15-minute candles (288 steps, one line per asset per step), pays a 0.3%
fee per trade, and every trade must be at least 20% of total holdings.
Orders fill at the next candle's open. Score = final BTC × (1 − worst
drawdown), measured on the equity curve at each step's closes. An entry
with no filled trade of its own takes no prize, however good its
paper score.

Two facts drive everything:

1. **The drawdown factor is multiplicative.** A 5% drawdown costs 5%
   of the score no matter how the trade ends. Avoiding losses matters
   as much as catching rallies.
2. **Most of the time, altcoins drift down against BTC.** In our
   backtests (Binance public 15-minute ETHBTC/SOLBTC/RAYBTC, November
   2026), buy-and-hold lost money in 4 of 6 three-day windows. A bot
   that trades all the time bleeds fees and whipsaw losses. The edge
   is being selective: stay in BTC most of the time, strike only when
   a real trend shows up.

## Rules the bot follows

Per asset, independently (decisions for one asset never depend on
another asset's current line, only on its own history):

- **Entry — trend confirmation.** Buy when the fast EMA (6 bars =
  1.5h) is above the slow EMA (24 bars = 6h) **and** the close is more
  than 1% above the fast EMA. Size: 40% of total holdings. One
  position per asset at a time; no pyramiding (adding to a winner
  tested worse — it buys the top of the move).
- **Stop-loss — 1% against the entry price.** If the position's value
  falls 1% below its value at entry, sell everything. This is the
  main drawdown control: a bad trade can cost at most ~0.4% of total
  holdings (40% × 1%) plus fees.
- **Trend exit.** If the fast EMA falls back under the slow EMA, sell
  everything. Lets a winning position ride while the trend lasts.
- **Warm-up.** No entries in the first 12 bars (EMAs need data).
- **Eligibility fallback.** If no trade has been placed by step 200,
  buy 20% of the asset with the strongest 24-bar return. This
  guarantees at least one filled trade — and therefore prize
  eligibility — even in a flat window where no trend signal ever
  fires. Cost in backtests: 0–0.8% of score in flat windows.
- **Late-window exit.** Any open position is sold from step 284, and
  no new entries are taken after step 280, so the bot never holds a
  fresh position into the final liquidation.
- **Bad-print guard.** Graded candles come from DEX pools, where a
  thin book can print a zero, negative or wildly off-market price for
  one bar. A close that is non-positive, or more than 50% away from
  the last accepted close, is treated as a bad print: it does not
  move the EMAs, the marks or the history, and cannot trigger a
  stop-loss or an entry (a pending order still settles at a sane
  open, as the grader does). If the next bar confirms the new level,
  it is accepted from there, so a genuine regime change costs at most
  one bar of delay. Duplicate or out-of-order lines are ignored. On
  clean data none of this ever triggers, so the backtests above are
  unaffected.
- **No portfolio stop.** An earlier version liquidated everything on
  a 1.5% portfolio dip; backtests showed it usually sold at the worst
  moment. Per-position stops are enough.
- **No shorting, no leverage.** Long only, fully in BTC when flat.

## Accounting

The bot tracks its own BTC balance, positions and pending orders with
the grader's exact integer math (pBTC, 0.3% fee, fills at the next
candle's open, `floor` at every step), so its sizing and acceptance
checks match the grader. Fills are applied lazily — when a line for an
asset arrives, that asset's pending order is filled at that line's
open — because the bot only learns each asset's open when its line
arrives. `BTC balance − reserved spend` is exact at all times, so
this changes nothing about sizing.

## Backtest results

Simulator replicating the grader's rules exactly, fed with Binance
public 15-minute klines (RAYBTC proxied as RAYUSDT/BTCUSDT), eight
non-overlapping 3-day windows, 1 Nov – 4 Dec 2026 (the last window is
the practice window, 1–4 Dec):

| window | final BTC | worst drawdown | score |
|---|---|---|---|
| 1–4 Nov | 0.998 | 0.16% | 0.997 |
| 6–9 Nov | 0.998 | 0.26% | 0.995 |
| 9–12 Nov | 0.991 | 0.86% | 0.983 |
| 12–15 Nov | 0.993 | 1.27% | 0.980 |
| 18–21 Nov | 0.988 | 1.90% | 0.970 |
| 24–27 Nov | 1.006 | 0.98% | 0.996 |
| 30 Nov–3 Dec | 1.003 | 0.45% | 0.998 |
| 1–4 Dec (practice) | 1.067 | 1.61% | 1.050 |

Mean score 0.996, worst window 0.970, best (practice) 1.050. Every
window has at least one filled trade. For comparison, buy-and-hold
(33% in each asset) scored 0.923–1.059 across the same windows, and a
plain EMA-crossover bot scored 0.908–1.014 — both worse on average and
far worse in their worst window.

## Honest limits

- Only 3 places pay ($30/$14/$6) and ~715 entries compete. This bot
  is built to be robust, not to gamble: it will not win a window where
  altcoins spike 10% and a buy-and-hold bot rides the whole move, and
  it can still lose ~3% in a bad window. Its chance is a choppy or
  mildly down final window, where most bots lose 2–5% and this one
  loses under ~1–2%.
- The backtest proxy is Binance spot prices; the graded candles come
  from Solana DEX pools, so fills and closes will differ slightly.
  The strategy was chosen for stability across eight windows, not for
  the best score on any single one, to avoid overfitting to one
  realization.
- The bot is deterministic: same input, byte-identical output, every
  run. No network, no clock, no randomness.
