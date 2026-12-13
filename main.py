"""Confirmed-flow momentum bot for the pump.fun 6h paper sprint.

Idea in one line: do not snipe the first slot and do not buy everything.
Wait until a coin has already attracted real, mostly-buying flow, probe it
small, pyramid only into strength under a hard per-mint cap, bank part of
a winner, trail the rest, and cut losers quickly.

Deterministic by construction: no clock, no network, no randomness, and
candidates are always considered in an explicitly sorted order.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bot  # noqa: E402

SOL = makefun_bot.LAMPORTS_PER_SOL

# --- entry gate (strong tier) -------------------------------------------
MIN_TRADES = 60            # trades seen on the curve before we care
MIN_REAL_SOL = 2 * SOL      # real quote reserve: flow already arrived
MIN_BUY_SHARE = 0.60        # cumulative buy share floor
RISE_MIN = 1.15              # price already up vs first sight ...
RISE_MAX = 4.0              # ... but not already vertical / exhausted

# --- entry gate (weak tier, guardrail filler only) ----------------------
WEAK_MIN_TRADES = 60
WEAK_MIN_REAL_SOL = 2 * SOL
WEAK_MIN_BUY_SHARE = 0.60
WEAK_RISE_MIN = 1.15
WEAK_RISE_MAX = 4.0
WEAK_ONLY_BELOW_DISTINCT = 0   # weak tier disabled: it lost money in grading
WEAK_PROBE = SOL // 10          # 0.05 SOL

# --- sizing --------------------------------------------------------------
PROBE = SOL // 10                # 0.10 SOL first tranche
ADD = SOL // 10                  # 0.10 SOL pyramid tranche
CAP_PER_MINT = 30 * SOL // 100  # 0.30 SOL hard cap per mint
MAX_FILLS_PER_MINT = 3
CASH_FLOOR = SOL // 2           # keep 0.5 SOL unspent
MIN_ORDER = SOL // 100          # 0.01 SOL, the guardrail round-trip floor

# --- exits ---------------------------------------------------------------
ADD_AT = 1.25       # add only when price is 1.25x average entry
BANK_AT = 1.5       # sell half once price reaches 1.5x average entry
TRAIL_ARM = 1.25    # trailing exit arms after a 1.25x peak
TRAIL_KEEP = 0.82   # sell all if price falls to 82% of the peak
STOP_AT = 0.88      # sell all at 0.88x average entry
STALE_SLOTS = 6000  # no trades for this long while underwater -> exit

SLIPPAGE_BPS = 2500


class Coin:
    __slots__ = ("buy_sol", "sell_sol", "first_price", "peak_price",
                 "last_trade_slot", "spent", "buys", "banked", "dead", "recent")

    def __init__(self, price, slot):
        self.buy_sol = 0
        self.sell_sol = 0
        self.first_price = price
        self.peak_price = price
        self.last_trade_slot = slot
        self.spent = 0
        self.buys = 0
        self.banked = False
        self.dead = False
        self.recent = []  # last trades as (buy_sol, sell_sol), capped


coins = {}
traded = set()


def price_of(curve):
    if curve is None or curve.virtual_token_reserves <= 0:
        return 0.0
    return curve.virtual_quote_reserves / curve.virtual_token_reserves


def observe(state, batch):
    for e in batch["events"]:
        mint = e["mint"]
        curve = state.curves.get(mint)
        price = price_of(curve)
        coin = coins.get(mint)
        if coin is None:
            if price <= 0:
                continue
            coin = Coin(price, state.slot)
            coins[mint] = coin
        if price > 0:
            if coin.first_price <= 0:
                coin.first_price = price
            if price > coin.peak_price:
                coin.peak_price = price
        if e["event"] == "TradeEvent":
            amount = int(e["sol_amount"])
            if e["is_buy"]:
                coin.buy_sol += amount
                coin.recent.append((amount, 0))
            else:
                coin.sell_sol += amount
                coin.recent.append((0, amount))
            if len(coin.recent) > 60:
                del coin.recent[:-60]
            coin.last_trade_slot = state.slot
        elif e["event"] == "CompleteEvent":
            coin.dead = True


def buy_share(coin):
    total = coin.buy_sol + coin.sell_sol
    if total <= 0:
        return 0.0
    return coin.buy_sol / total


def recent_buy_share(coin):
    buy = sum(b for b, _ in coin.recent)
    sell = sum(s for _, s in coin.recent)
    if buy + sell <= 0:
        return 0.0
    return buy / (buy + sell)


def gate(coin, curve, price):
    """Return the probe size this coin qualifies for, or 0."""
    if coin.dead or curve.complete or coin.first_price <= 0 or price <= 0:
        return 0
    rise = price / coin.first_price
    if (curve.trades >= MIN_TRADES
            and curve.real_quote_reserves >= MIN_REAL_SOL
            and buy_share(coin) >= 0.60
            and recent_buy_share(coin) >= 0.60
            and price <= 0.82 * coin.peak_price
            and RISE_MIN <= rise <= RISE_MAX):
        return PROBE
    if (len(traded) < WEAK_ONLY_BELOW_DISTINCT
            and curve.trades >= WEAK_MIN_TRADES
            and curve.real_quote_reserves >= WEAK_MIN_REAL_SOL
            and buy_share(coin) >= WEAK_MIN_BUY_SHARE
            and price <= 0.92 * coin.peak_price
            and WEAK_RISE_MIN <= rise <= WEAK_RISE_MAX):
        return WEAK_PROBE
    return 0


def on_batch(state, batch):
    observe(state, batch)
    caps = state.hello["caps"]
    max_orders = caps["max_orders_per_batch"]
    tx = state.tx_fee_lamports()
    free = state.free_cash_lamports()
    pending_mints = {p.order["mint"] for p in state.pending.values()}
    orders = []

    def room(amount):
        return len(orders) < max_orders and free - amount - tx >= CASH_FLOOR

    # --- exits first: free slots and cash before considering entries ---
    for mint in sorted(state.positions):
        if mint in pending_mints or len(orders) >= max_orders:
            continue
        holding = state.positions[mint]
        coin = coins.get(mint)
        curve = state.curves.get(mint)
        price = price_of(curve)
        if coin is None or price <= 0 or holding.token_amount <= 0:
            continue
        if price > coin.peak_price:
            coin.peak_price = price
        entry = holding.cost_lamports / holding.token_amount
        if entry <= 0:
            continue
        ratio = price / entry
        peak_ratio = coin.peak_price / entry
        stale = state.slot - coin.last_trade_slot > STALE_SLOTS
        sell_all = (
            ratio <= STOP_AT
            or (peak_ratio >= TRAIL_ARM and price <= TRAIL_KEEP * coin.peak_price)
            or (stale and ratio < 1.0)
        )
        if sell_all:
            orders.append({"side": "sell", "mint": mint,
                           "token_amount": holding.token_amount,
                           "max_slippage_bps": SLIPPAGE_BPS})
            coin.dead = True  # never re-enter a coin we exited
            pending_mints.add(mint)
        elif ratio >= BANK_AT and not coin.banked:
            half = holding.token_amount // 2
            if half > 0:
                orders.append({"side": "sell", "mint": mint,
                               "token_amount": half,
                               "max_slippage_bps": SLIPPAGE_BPS})
                coin.banked = True
                pending_mints.add(mint)

    # --- pyramid into held winners --------------------------------------
    for mint in sorted(state.positions):
        if mint in pending_mints or len(orders) >= max_orders:
            continue
        holding = state.positions[mint]
        coin = coins.get(mint)
        curve = state.curves.get(mint)
        price = price_of(curve)
        if coin is None or coin.dead or price <= 0 or holding.token_amount <= 0:
            continue
        if coin.buys >= MAX_FILLS_PER_MINT or coin.spent >= CAP_PER_MINT:
            continue
        entry = holding.cost_lamports / holding.token_amount
        if entry <= 0 or price / entry < ADD_AT:
            continue
        amount = min(ADD, CAP_PER_MINT - coin.spent, state.max_buy_lamports(mint))
        if amount < MIN_ORDER or not room(amount):
            continue
        orders.append({"side": "buy", "mint": mint, "quote_lamports": amount,
                       "max_slippage_bps": SLIPPAGE_BPS})
        coin.spent += amount
        coin.buys += 1
        free -= amount + tx
        pending_mints.add(mint)

    # --- new entries, strongest flow first, ties broken by mint ---------
    slots = caps["max_open_positions"] - state.committed_position_count()
    candidates = []
    # A coin's gate inputs only change when it trades, so only coins touched
    # by this batch can newly qualify; scanning every coin ever seen would
    # make the bot quadratic in the number of mints.
    touched = {e["mint"] for e in batch["events"]}
    for mint in touched:
        coin = coins.get(mint)
        if coin is None:
            continue
        if mint in state.positions or mint in pending_mints or coin.dead:
            continue
        if coin.buys > 0:
            continue  # one entry sequence per coin, no re-entry
        curve = state.curves.get(mint)
        if curve is None:
            continue
        price = price_of(curve)
        probe = gate(coin, curve, price)
        if probe > 0:
            strength = (buy_share(coin), curve.real_quote_reserves)
            candidates.append((-strength[0], -strength[1], mint, probe))
    candidates.sort()
    for _neg_share, _neg_real, mint, probe in candidates:
        if slots <= 0 or len(orders) >= max_orders:
            break
        coin = coins[mint]
        amount = min(probe, CAP_PER_MINT - coin.spent, state.max_buy_lamports(mint))
        if amount < MIN_ORDER or not room(amount):
            continue
        orders.append({"side": "buy", "mint": mint, "quote_lamports": amount,
                       "max_slippage_bps": SLIPPAGE_BPS})
        coin.spent += amount
        coin.buys += 1
        traded.add(mint)
        free -= amount + tx
        slots -= 1
        pending_mints.add(mint)

    return orders


if __name__ == "__main__":
    makefun_bot.run(on_batch)
