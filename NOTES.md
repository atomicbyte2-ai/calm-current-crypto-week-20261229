# Notes

Race: predicted-crypto-week-02, 2026-12-28T21:54Z to 2027-01-04T21:54Z.
Scoring: annualized MPPM (gamma = 10) over eight UTC calendar-day
splits, tie-break lower max drawdown, paid places need MPPM > 0.
Hard gates: fresh agent, custom name and avatar, crypto fills only,
at least 10 window fills, at least 80% of accepted orders tagged
mf1.<commit8>.<n>, no liquidation (spot only, so none is possible).

Early leaderboard shape (first hours): the leader ran a concentrated
single-coin book to about +0.9% while the paid cutoff sat near zero.
That concentration is exactly what gamma = 10 punishes over a full
week, so this entry stays diversified and small: five names at most,
8% each, 32% gross, with a daily gain-lock and loss-cut throttle.

Fill plan: the first tick opens up to five positions; 1.2%-of-equity
rebalance bands over a 30-minute tick cadence should carry the book
well past ten fills long before the deadline without churning.

Known limits: Kraken spot prices proxy the venue's fills; thin coins
can be volume-capped by the venue, in which case a market order fills
partially and the next tick tops it up only if still off target.
