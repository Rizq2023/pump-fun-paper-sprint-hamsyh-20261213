# Strategy — confirmed-flow momentum with capped pyramid

## Thesis

In a 6-hour pump.fun replay, the scarce resource is not entries, it is
coins that keep attracting buyers after the first burst. Selection is the
bottleneck: exit and sizing tweaks cannot rescue a book full of dead
coins, and earlier variants that loosened selection (breadth buying,
graduation chasing, dip-buying, wallet-feature filters) all failed stress
tests. So this bot spends its complexity on the entry gate and keeps
sizing boring.

## Entry gate (strong tier)

All four must hold at decision time:

| Signal | Threshold | Why |
|---|---|---|
| Trades seen | >= 60 | a crowd, not one wallet painting |
| Real quote reserve | >= 2 SOL | flow already arrived in size |
| Buy share of SOL volume | >= 0.60 cumulative and last-60-trades | buyers dominate sellers, and still do |
| Price vs first sight | 1.15x – 4x | risen enough to prove demand, not yet exhausted |
| Pullback | price <= 0.82x peak | enter the dip inside confirmed flow, never the top tick |

Local grading drove two revisions: the original stricter gate
(150 trades, 5 SOL, 0.72 buy share, no pullback) bought local tops and
lost 2.17 SOL on the dev window, and a weaker filler tier also lost
money. The shipped gate is the pullback version above; it traded 29
distinct coins on dev, clearing the 20-coin guardrail on its own.

## Sizing

- Probe 0.10 SOL, pyramid adds 0.10 SOL only at >= 1.25x average entry.
- Hard cap 0.30 SOL per mint, max 3 buys per mint, max 5 open positions
  (the harness cap, also enforced by the bot), 0.5 SOL cash floor.
- Every order is also capped by the harness size cap
  (`max_order_bps_of_real_reserve`), so early probes on thinner curves
  are automatically smaller. Minimum order 0.01 SOL.
- One entry sequence per coin: an exited coin is never re-entered. This
  was the single most expensive habit in earlier versions (dozens of
  fee-sized losses re-buying the same dying mint).

## Exits (checked before entries, every batch)

1. **Stop:** price <= 0.88x average entry -> sell all.
2. **Trail:** after a peak >= 1.25x entry, price <= 0.82x peak -> sell all.
3. **Stale:** no trades for 6000 slots while underwater -> sell all.
4. **Bank:** price >= 1.5x entry -> sell half once; the remainder rides
   the trailing exit. Banking converts paper spikes into cash that the
   final flatten cannot take back.

## Determinism

No clock, environment, network, or randomness. Candidate coins are sorted
by buy share, then real reserve, then mint string. Positions are iterated
in sorted mint order. Two executions on the same data produce identical
action logs.

## Failure modes, honestly

- **Chop after confirmation:** a coin can pass every gate and still dump;
  the 0.88x stop bounds each such loss to roughly 12% of at most 0.3 SOL.
- **Missed rockets:** coins that go vertical before 150 trades, or past
  3.5x before a position slot frees, are skipped on purpose.
- **Fee bleed:** each round trip pays protocol/creator/base/priority
  fees; the gate exists so most round trips are not fee-sized losses.
- **Stress record:** dev finished +0.007 SOL (29 coins, win rate 24%,
  max drawdown 2.2%), but that is one window and the 90% interval spans
  zero; resampled copies are mostly negative. Dev-positive is not
  evidence of final-positive; the final window is unseen future data and
  the paid places need a right-tail outcome.
