#!/usr/bin/env python3
# main.py — BTC Ledger bot for make.fun bounty
# u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4
#
# Reads 15-minute candles for ETH/SOL/RAY quoted in BTC, one JSON object
# per line on stdin, and answers each line with one decision before the
# next line arrives:
#   {"action":"hold"} | {"action":"buy","pct":N} | {"action":"sell","pct":N}
# N is a whole number from 20 to 100 (percent of total holdings).
#
# Strategy (see STRATEGY.md): selective EMA trend-following. Long only,
# one position per asset, 40% of total holdings per entry, 1% stop-loss
# against the entry price, exit when the fast EMA falls back under the
# slow EMA. A small late-window trade guarantees at least one filled
# trade (prize eligibility) even in a flat window. No portfolio stop,
# no leverage, no randomness, no clock, no network: the same input always
# produces byte-identical output.
#
# Accounting mirrors the grader exactly (integer pBTC math, 0.3% fee,
# fills at the next candle's open). Fills are applied lazily: when a
# line for an asset arrives, any pending order for that asset is filled
# at that line's open before the decision is made. (btc - reserved is
# exact at all times, so sizing and acceptance checks stay correct.)
#
# Bad-print guard: graded candles come from DEX pools, where a thin
# book can print a zero, negative or wildly off-market price for one
# bar. Such a print never moves the EMAs, the marks or the history,
# cannot trigger a stop-loss or an entry, and cannot crash the bot
# (division by a zero open/close); a pending order still settles at a
# sane open, as the grader does. A genuine regime change is accepted
# from its second bar. Duplicate/out-of-order lines are ignored. On
# clean data none of this ever triggers.
import sys
import json

P = 10 ** 12
FEE_NUM, FEE_DEN = 9970, 10000
ASSETS = ("ETH", "SOL", "RAY")

# ---- strategy parameters (validated by backtest, see STRATEGY.md) ----
FAST_N = 6          # fast EMA, bars (1.5h)
SLOW_N = 24         # slow EMA, bars (6h)
MARGIN = 0.01       # entry needs close > fast EMA by 1%
SIZE = 40           # buy size, percent of total holdings
STOP = 0.01         # stop-loss vs entry price, 1%
WARMUP = 12         # bars before any entry
FALLBACK_STEP = 200  # if no trade placed yet, take one small trade
FALLBACK_SIZE = 20
EXIT_STEP = 284     # force-exit any open position from here
LAST_BUY_STEP = 280  # no new entries after this step
JUMP = 1.5          # close >50% from last accepted close = bad print


def value(qty, price):
    return qty * price // P


class EMA:
    def __init__(self, n):
        self.alpha = 2.0 / (n + 1)
        self.v = None

    def update(self, x):
        if self.v is None:
            self.v = float(x)
        else:
            self.v = self.alpha * x + (1.0 - self.alpha) * self.v
        return self.v


class Bot:
    def __init__(self):
        self.btc = P
        self.pos = {a: 0 for a in ASSETS}
        self.latest_close = {a: None for a in ASSETS}
        self.pending = {}       # asset -> ("buy", spend, step) | ("sell", qty, step)
        self.reserved = 0
        self.ema_f = {a: EMA(FAST_N) for a in ASSETS}
        self.ema_s = {a: EMA(SLOW_N) for a in ASSETS}
        self.hist = {a: [] for a in ASSETS}
        self.bars_seen = {a: 0 for a in ASSETS}
        self.entry_price = {}
        self.exited = {a: False for a in ASSETS}
        self.step = -1
        self.max_t = -1
        self.orders_placed = 0
        self.fb_done = False
        self.last_t = {}        # asset -> t of last accepted bar
        self.suspect = {}       # asset -> last rejected jump print

    def holdings(self):
        e = self.btc
        for a in ASSETS:
            if self.pos[a] and self.latest_close[a]:
                e += value(self.pos[a], self.latest_close[a])
        return e

    def apply_fill(self, asset, bar):
        """Apply this asset's pending order at this line's open (next
        candle after the decision). Drop it if the asset skipped a step."""
        pend = self.pending.get(asset)
        if pend is None:
            return
        kind, amt, decided_step = pend
        if self.step > decided_step + 1:
            # asset had no candle at the next step: order never fills
            if kind == "buy":
                self.reserved -= amt
            del self.pending[asset]
            return
        op = bar["open"]
        if op <= 0:
            return  # bogus open: never fill (or divide) at it
        if kind == "buy":
            spend = amt
            q = (spend * FEE_NUM // FEE_DEN) * P // op
            self.reserved -= spend
            del self.pending[asset]
            if q <= 0:
                return  # rejected at fill, takes no BTC
            self.btc -= spend
            self.pos[asset] += q
        else:
            qty = min(amt, self.pos[asset])
            del self.pending[asset]
            if qty <= 0:
                return
            proceeds = value(qty, op) * FEE_NUM // FEE_DEN
            self.btc += proceeds
            self.pos[asset] -= qty

    def decide(self, asset, bar):
        close = bar["close"]
        f = self.ema_f[asset].update(close)
        s = self.ema_s[asset].update(close)
        self.hist[asset].append(bar)
        self.bars_seen[asset] += 1
        step = self.step

        # late-window forced exit of any open position
        if step >= EXIT_STEP and self.pos[asset] > 0:
            self.orders_placed += 1
            return ("sell", 100)

        pos = self.pos[asset]
        if pos > 0:
            entry = self.entry_price.get(asset)
            if entry and value(pos, close) < value(pos, entry) * (1 - STOP):
                self.exited[asset] = True
                self.orders_placed += 1
                return ("sell", 100)
            if f < s:
                self.exited[asset] = True
                self.orders_placed += 1
                return ("sell", 100)
            return None

        if self.bars_seen[asset] < WARMUP:
            return None
        if step > LAST_BUY_STEP:
            return None
        if f > s and close > f * (1 + MARGIN):
            E = self.holdings()
            avail_frac = (self.btc - self.reserved) * 100 // max(E, 1)
            pct = min(SIZE, int(avail_frac))
            if pct < 20:
                return None
            self.entry_price[asset] = close
            self.orders_placed += 1
            return ("buy", pct)

        # eligibility fallback: one small trade in the strongest asset
        if (not self.fb_done and step >= FALLBACK_STEP
                and self.orders_placed == 0):
            h = self.hist[asset]
            if len(h) >= 24:
                rets = {}
                for a2 in ASSETS:
                    h2 = self.hist[a2]
                    if len(h2) >= 24:
                        rets[a2] = h2[-1]["close"] / h2[-24]["close"] - 1
                if rets and max(rets, key=rets.get) == asset:
                    E = self.holdings()
                    avail_frac = (self.btc - self.reserved) * 100 // max(E, 1)
                    pct = min(FALLBACK_SIZE, int(avail_frac))
                    if pct >= 20:
                        self.fb_done = True
                        self.entry_price[asset] = close
                        self.orders_placed += 1
                        return ("buy", pct)
        return None

    def _advance_time(self, t):
        if t > self.max_t:
            self.max_t = t
            self.step += 1

    def _sane_close(self, asset, prev, cl):
        """True if cl can be trusted as this asset's close. Rejects
        non-positive prints and one-bar jumps beyond JUMP versus the
        last accepted close, unless the jump confirms the previous
        suspect print: a real regime change is then accepted from its
        second bar, so it costs at most one bar of delay."""
        if cl <= 0:
            return False
        if not prev:
            return True
        ratio = cl / prev
        if 1.0 / JUMP <= ratio <= JUMP:
            self.suspect[asset] = None
            return True
        sus = self.suspect.get(asset)
        if sus and 0.85 <= cl / sus <= 1.0 / 0.85:
            self.suspect[asset] = None
            return True
        self.suspect[asset] = cl
        return False

    def on_line(self, line):
        """Process one input line, return the decision dict."""
        try:
            obj = json.loads(line)
            asset = obj["asset"]
            if asset not in ASSETS:
                return {"action": "hold"}
            t = int(obj["t"])
            op = int(obj["open"])
            cl = int(obj["close"])
        except Exception:
            return {"action": "hold"}
        bar = {"t": t, "open": op, "close": cl}
        if t <= self.last_t.get(asset, -1):
            # duplicate or out-of-order line: this bar is already in
            # the indicators; counting it again would double-weight it
            # and could fill a pending order at its own candle's open
            return {"action": "hold"}
        self._advance_time(t)
        prev = self.latest_close[asset]
        if not self._sane_close(asset, prev, cl):
            # Bad print: indicators, marks and history stay untouched
            # and no decision is taken on it, but a pending order still
            # settles at a sane open, exactly as the grader fills it.
            if op > 0 and (not prev or 1.0 / JUMP <= op / prev <= JUMP):
                self.apply_fill(asset, bar)
            return {"action": "hold"}
        self.last_t[asset] = t
        self.latest_close[asset] = cl
        if op > 0:
            self.apply_fill(asset, bar)
        try:
            act = self.decide(asset, bar)
        except Exception:
            return {"action": "hold"}
        if act is None:
            return {"action": "hold"}
        kind, pct = act
        E = self.holdings()
        if kind == "buy":
            spend = E * pct // 100
            if spend <= 0 or spend > self.btc - self.reserved:
                return {"action": "hold"}
            self.pending[asset] = ("buy", spend, self.step)
            self.reserved += spend
            return {"action": "buy", "pct": pct}
        # sell
        if self.pos[asset] <= 0:
            return {"action": "hold"}
        amt = (E * pct // 100) * P // cl
        if amt <= 0:
            return {"action": "hold"}
        amt = min(amt, self.pos[asset])
        self.pending[asset] = ("sell", amt, self.step)
        return {"action": "sell", "pct": pct}


def main():
    bot = Bot()
    out = sys.stdout
    for line in sys.stdin:
        if not line.strip():
            continue
        ans = bot.on_line(line)
        out.write(json.dumps(ans, separators=(",", ":")) + "\n")
        out.flush()


if __name__ == "__main__":
    main()
