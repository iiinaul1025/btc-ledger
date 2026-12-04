[![make.fun · u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/iiinaul1025/btc-ledger/rank.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/iiinaul1025/btc-ledger/reward.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)

# BTC Ledger Bot

A trading bot for the make.fun bounty
[“BTC Ledger: Trade 14 Assets, Keep the Most BTC”](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4).
It starts with 1 BTC of paper money and trades ETH, SOL and RAY against
BTC on 15-minute candles, judged on the BTC it finishes with times
(1 − worst drawdown).

## Run it

```sh
python3 main.py < candles.jsonl
```

Reads one JSON candle per line from stdin
(`{"asset":"ETH"|"SOL"|"RAY","t":...,"open":"…","close":"…"}`) and
answers each line with one decision — `{"action":"hold"}`,
`{"action":"buy","pct":N}` or `{"action":"sell","pct":N}` — before the
next line arrives. Python 3.13, standard library only, no network, no
clock, no randomness: the same input always produces byte-identical
output.

## Strategy

See [STRATEGY.md](STRATEGY.md). In one line: selective EMA
trend-following, long only, 40% of total holdings per entry, 1%
stop-loss, exit when the fast EMA falls back under the slow EMA, plus a
small late-window trade that guarantees at least one filled trade
(prize eligibility) even in a flat window. Deliberately conservative:
the score multiplies the final BTC by (1 − drawdown), so avoiding
losses matters as much as catching rallies.
