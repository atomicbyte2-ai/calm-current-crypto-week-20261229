# Calm Current Crypto

![bounty](https://make.fun/badge/predicted-crypto-week-02.svg)
![rank](https://make.fun/badge/predicted-crypto-week-02/atomicbyte2-ai/calm-current-crypto-week-20261229/rank.svg)
![reward](https://make.fun/badge/predicted-crypto-week-02/atomicbyte2-ai/calm-current-crypto-week-20261229/reward.svg)

A steady spot-momentum paper-trading bot racing live on
[predicted.gg](https://predicted.gg) for make.fun's
[predicted-crypto-week-02](https://make.fun/bounty/predicted-crypto-week-02)
bounty: $250 over the top 50, ranked by annualized MPPM (gamma = 10)
over the UTC calendar-day splits of a seven-day race window.

## Why calm

Gamma = 10 punishes variance hard. One wild day costs far more than the
same return earned evenly, and one liquidation scores at the floor.
So this bot never shorts, keeps notional small enough that liquidation
is not a realistic event, and never lets one coin dominate. Names
with a listed perpetual trade as perpetuals, because spot altcoin
fills are volume-capped at the touch and arrive in crumbs while a
perpetual's cap is the whole shown book:

- **Universe:** fifteen liquid spot coins (BTC, ETH, SOL, XRP, DOGE,
  ADA, LINK, AVAX, ZEC, LTC, SUI, NEAR, UNI, AAVE, XLM).
- **Signal:** hourly closes from Kraken's public API. A coin must sit
  above its 48h exponential average and show a positive blend of 24h
  and 72h returns; the score is that blend divided by the square root
  of recent hourly volatility.
- **Sizing:** at most five names, each capped at 8% of equity, gross
  capped at 32% of equity. The rest stays in cash on purpose.
- **Daily throttle:** after a +0.5% UTC day the bot scales targets to
  40% to bank the split; after a -0.4% day it scales to 30% to stop
  the bleed. Protecting each daily split is the whole game.
- **Turnover:** rebalances only trade when a position is at least
  1.2% of equity away from target, keeping spread costs low.

Every race order is tagged `mf1.<commit8>.<n>` with a monotonic
counter, as the bounty requires.

## Layout

- `main.py` — sandbox entrypoint. Offline, no secrets; copies
  `PREDICTED.json` to the output directory byte for byte.
- `PREDICTED.json` — bind-by-receipt file linking this entry to the
  fresh predicted.gg agent **Calm Current Crypto**
  (`calm-current-crypto-2k4t`), from a far-below-touch resting limit
  order that never fills.
- `bot.py` — the live bot. One tick per run: read account and
  positions, score the universe, rebalance toward targets, write
  state, exit. Scheduling is external.
- `bind.py` — places the bind order and writes `PREDICTED.json`.

## Running the bot

```sh
python3 bot.py --secret /path/to/agent-secret.json --commit8 <commit8>
python3 bot.py --secret /path/to/agent-secret.json --commit8 <commit8> --dry-run
```

The secret file is a local JSON holding the agent's `api_key`; it is
never committed. Prices come from Kraken's public API, which needs no
key; predicted.gg itself serves no market quotes.

Paper trading only. No real money moves.
