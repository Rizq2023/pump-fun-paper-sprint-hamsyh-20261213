# Confirmed-Flow Momentum — pump.fun 6h paper sprint

![make.fun](https://make.fun/badge/u-hamsyh-pump-fun-paper-sprint-sharpest-6h-67e30dbe.svg)
![rank](https://make.fun/badge/u-hamsyh-pump-fun-paper-sprint-sharpest-6h-67e30dbe/RizQ2023/pump-fun-paper-sprint-hamsyh-20261213/rank.svg)
![reward](https://make.fun/badge/u-hamsyh-pump-fun-paper-sprint-sharpest-6h-67e30dbe/RizQ2023/pump-fun-paper-sprint-hamsyh-20261213/reward.svg)

Entry for the [make.fun](https://make.fun) competition
"Pump.fun Paper Sprint: Sharpest 6h Trader Wins"
(`u-hamsyh-pump-fun-paper-sprint-sharpest-6h-67e30dbe`): a deterministic
Python bot that trades 10 paper SOL on a replay of pump.fun bonding-curve
data recorded after entries close. Nothing here trades real money.

## What it does

Most fresh pump.fun coins die. Sniping every create in its first slot pays
fees to learn that, and buying everything equal-weight holds the corpses.
This bot waits for proof of flow instead:

- **Gate:** a coin must show at least 60 trades, at least 2 SOL of real
  quote reserve, at least 60% of traded SOL volume on the buy side both
  cumulatively and over its last 60 trades, a price 1.15x–4x its first
  sight, and — crucially — a pullback to at most 82% of its peak. Buying
  confirmed flow at its top tick lost money in local grading; buying the
  dip inside confirmed flow did not.
- **Probe, then pyramid:** first tranche 0.10 SOL (capped by the harness
  order-size cap), 0.10 SOL adds only after price reaches 1.25x average
  entry, hard cap 0.30 SOL and 3 buys per mint, at most 5 open positions,
  0.5 SOL cash floor.
- **Layered exits:** bank half at 1.5x average entry, trail the rest
  (armed at a 1.25x peak, exit at 82% of peak), hard stop at 0.88x entry,
  stale exit when a losing coin stops trading. Exited coins are never
  re-entered.
- **Guardrails:** the gate itself trades enough distinct coins (29 round
  trips on the dev window) to clear the 20-coin / 0.01 SOL bar without a
  weaker filler tier, which lost money when tested.

Deterministic: no clock, no network, no randomness; candidates are sorted
explicitly, so two executions produce byte-identical action logs.

## Layout

- `main.py` — the strategy (standard library only).
- `vendor/makefun_bot.py` — the house replay/v2 Python shim, vendored.
- `STRATEGY.md` — parameters, rationale, and honest failure modes.
- `LICENSE` — MIT.

## Honest expectations

On the frozen dev window this parameter set finished barely positive
(+0.007 SOL, 29 coins, 2.2% max drawdown) after the pullback revision;
the original buy-the-top version lost 2.17 SOL on the same window.
Resampled stress copies are mostly negative. The final window is future
data; variance dominates and a paid place is a tail outcome, not a
promise.
