"""Calm Current Crypto: steady spot-momentum paper bot for predicted.gg.

Design notes
------------
The race is scored by annualized MPPM with gamma = 10 over UTC calendar
day splits. That metric punishes variance hard: a single wild day costs
far more than the same return spread evenly. So this bot deliberately
trades small and diversified instead of concentrated and leveraged.

* Universe: liquid coins, traded as perpetuals where the venue lists
  one and spot otherwise. Spot altcoin fills are volume-capped at the
  touch and arrive in crumbs; a perpetual's cap is the whole shown
  book, so an 8%-of-equity target actually fills. Notional stays at
  most 8% of equity per name (about 0.4x account leverage in total),
  far from any liquidation. Long or flat, never short.
* Signal: hourly Kraken closes. Each coin is scored on a blend of its
  24h and 72h returns, divided by its recent hourly volatility, and it
  must also sit above its 48h exponential average to be eligible.
* Sizing: at most five coins, each capped at 9% of equity, gross capped
  at 35% of equity. Weights follow the score but are clipped, so one
  hot coin can never dominate the book.
* Daily risk throttle: the bot remembers the equity it first saw on
  each UTC day. After a +0.5% day it scales targets down to bank the
  gain; after a -0.4% day it scales down harder to stop the bleed.
  This is the MPPM-aware part: protect the daily split.
* Turnover: a rebalance only trades when a position is at least 1.2%
  of equity away from target, which keeps spread costs low while still
  producing regular fills across the week.
* Every race order is tagged mf1.<commit8>.<n> with a monotonically
  increasing counter kept in the state file.

The bot is a single tick: run it, it does at most one rebalance pass,
writes its state, and exits. Scheduling is external (cron).
Secrets come from a local JSON file named by --secret; nothing secret
is ever written into this repository.
"""

from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path
import sys
import time
import urllib.error
import urllib.request

API = "https://api.predicted.gg"
KRAKEN = "https://api.kraken.com/0/public"
USER_AGENT = "calm-current-crypto/1.0"

UNIVERSE = [
    "BTC-USD", "ETH-USD", "SOL-USD", "XRP-USD", "DOGE-USD",
    "ADA-USD", "LINK-USD", "AVAX-USD", "ZEC-USD", "LTC-USD",
    "SUI-USD", "NEAR-USD", "UNI-USD", "AAVE-USD", "XLM-USD",
]
MAX_NAMES = 5
MAX_NAME_FRAC = 0.08
MAX_GROSS_FRAC = 0.32
MIN_TRADE_FRAC = 0.012
MIN_ORDER_USD = 250.0
DAY_GAIN_LOCK = 0.005
DAY_LOSS_CUT = -0.004
# Coins with a Hyperliquid perpetual on the venue trade as perps
# (fills actually arrive); the rest trade spot.
PERP_BASES = {"AAVE", "BTC", "DOGE", "ETH", "NEAR", "SOL", "UNI", "XRP", "ZEC"}


def trade_symbol(spot: str) -> str:
    base = spot.removesuffix("-USD")
    return f"{base}-PERP.HYPERLIQUID" if base in PERP_BASES else spot


def http_json(url: str, key: str | None = None, payload: dict | None = None,
              method: str | None = None) -> dict:
    data = None if payload is None else json.dumps(payload).encode()
    headers = {"Accept": "application/json", "User-Agent": USER_AGENT}
    if payload is not None:
        headers["Content-Type"] = "application/json"
    if key:
        headers["Authorization"] = f"Bearer {key}"
    req = urllib.request.Request(
        url, data=data, headers=headers,
        method=method or ("POST" if payload is not None else "GET"),
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode())


def kraken_closes(symbol: str) -> list[float]:
    pair = symbol.replace("-", "")
    doc = http_json(f"{KRAKEN}/OHLC?pair={pair}&interval=60")
    if doc.get("error"):
        raise RuntimeError(f"kraken {symbol}: {doc['error']}")
    series = next(v for k, v in doc["result"].items() if k != "last")
    return [float(row[4]) for row in series]


def ema(values: list[float], span: int) -> float:
    alpha = 2.0 / (span + 1.0)
    out = values[0]
    for value in values[1:]:
        out = alpha * value + (1.0 - alpha) * out
    return out


def score_coin(closes: list[float]) -> tuple[float, float] | None:
    """Return (score, last_price) or None when the coin is not eligible."""
    if len(closes) < 96:
        return None
    last = closes[-1]
    ret_24 = last / closes[-25] - 1.0
    ret_72 = last / closes[-73] - 1.0
    hourly = [math.log(closes[i] / closes[i - 1]) for i in range(len(closes) - 48, len(closes))]
    mean = sum(hourly) / len(hourly)
    vol = math.sqrt(sum((h - mean) ** 2 for h in hourly) / len(hourly)) or 1e-6
    trend = ema(closes[-96:], 48)
    if last < trend:
        return None
    blended = 0.55 * ret_24 + 0.45 * ret_72
    if blended <= 0:
        return None
    # Volatility-adjusted momentum; sqrt vol keeps calm coins from
    # swamping the ranking purely by being quiet.
    return blended / math.sqrt(vol), last


def target_weights(scores: dict[str, float], scale: float) -> dict[str, float]:
    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)[:MAX_NAMES]
    if not ranked:
        return {}
    total = sum(max(s, 0.0) for _, s in ranked)
    weights: dict[str, float] = {}
    for symbol, score in ranked:
        share = (score / total) if total > 0 else 1.0 / len(ranked)
        weights[symbol] = min(MAX_NAME_FRAC, MAX_GROSS_FRAC * share) * scale
    gross = sum(weights.values())
    cap = MAX_GROSS_FRAC * scale
    if gross > cap:
        weights = {s: w * cap / gross for s, w in weights.items()}
    return weights


def fmt_qty(qty: float, increment: float = 1e-8) -> str:
    """Floor a quantity to the instrument's qty_increment.

    Perpetuals trade in coarse steps (UNI 0.1, ZEC 0.01, ETH 0.0001);
    an off-step quantity is refused outright, so every order quantity
    is floored to the venue's own increment, read live each tick.
    """
    if increment > 0:
        qty = math.floor(qty / increment + 1e-9) * increment
    decimals = max(0, -int(math.floor(math.log10(increment)))) if increment < 1 else 0
    text = f"{qty:.{max(decimals, 8)}f}".rstrip("0").rstrip(".")
    return text or "0"


def load_state(path: Path) -> dict:
    if path.is_file():
        try:
            return json.loads(path.read_text())
        except json.JSONDecodeError:
            pass
    return {"seq": int(time.time()), "orders": 0, "day": "", "day_start_equity": 0.0}


def main() -> int:
    parser = argparse.ArgumentParser(description="One tick of Calm Current Crypto")
    parser.add_argument("--secret", required=True, help="JSON file holding the agent api_key")
    parser.add_argument("--commit8", required=True, help="first 8 hex chars of the entered commit")
    parser.add_argument("--state", default="", help="state file path")
    parser.add_argument("--dry-run", action="store_true", help="print targets, place no orders")
    args = parser.parse_args()

    here = Path(__file__).resolve().parent
    state_path = Path(args.state) if args.state else here.parent / "bot-state.json"
    secret = json.loads(Path(args.secret).read_text())
    key = secret["api_key"]
    state = load_state(state_path)

    account = http_json(f"{API}/v1/account", key=key)
    equity = float(account["equity"])
    increments: dict[str, float] = {}
    try:
        doc = http_json(f"{API}/v1/instruments?asset_class=crypto", key=key)
        items = doc if isinstance(doc, list) else doc.get("instruments") or doc.get("items", [])
        for item in items:
            increments[str(item["symbol"])] = float(item.get("qty_increment") or 1e-8)
    except Exception as exc:
        print(f"instruments unavailable, using fine increments: {exc}", file=sys.stderr)
    positions_doc = http_json(f"{API}/v1/positions", key=key)
    rows = positions_doc if isinstance(positions_doc, list) else (
        positions_doc.get("items") or positions_doc.get("positions", []))
    held: dict[str, tuple[float, str]] = {}
    for row in rows:
        qty = float(row.get("qty") or 0)
        if qty != 0:
            held[str(row["symbol"])] = (qty, str(row.get("qty")))

    today = time.strftime("%Y-%m-%d", time.gmtime())
    if state.get("day") != today or not state.get("day_start_equity"):
        state["day"] = today
        state["day_start_equity"] = equity
    day_return = equity / float(state["day_start_equity"]) - 1.0
    if day_return >= DAY_GAIN_LOCK:
        scale, mood = 0.40, "banking a good day"
    elif day_return <= DAY_LOSS_CUT:
        scale, mood = 0.30, "cutting a bad day"
    else:
        scale, mood = 1.0, "normal"

    scores: dict[str, float] = {}
    prices: dict[str, float] = {}
    for symbol in UNIVERSE:
        try:
            closes = kraken_closes(symbol)
        except Exception as exc:  # one bad feed must not stop the tick
            print(f"skip {symbol}: {exc}", file=sys.stderr)
            continue
        prices[symbol] = closes[-1]
        scored = score_coin(closes)
        if scored:
            scores[symbol] = scored[0]
        time.sleep(0.35)  # stay polite with the public feed

    spot_weights = target_weights(scores, scale)
    weights = {trade_symbol(s): w for s, w in spot_weights.items()}
    for spot in list(prices):
        prices.setdefault(trade_symbol(spot), prices[spot])
    print(f"equity={equity:.2f} day_return={day_return:+.4%} scale={scale} ({mood})")
    print("targets:", {s: round(w, 4) for s, w in sorted(weights.items())})

    placed = 0
    for symbol in sorted(set(weights) | set(held)):
        price = prices.get(symbol)
        if not price:
            continue
        target_usd = weights.get(symbol, 0.0) * equity
        held_qty, held_text = held.get(symbol, (0.0, "0"))
        delta_usd = target_usd - held_qty * price
        if abs(delta_usd) < max(MIN_ORDER_USD, MIN_TRADE_FRAC * equity):
            continue
        increment = increments.get(symbol, 1e-8)
        if delta_usd > 0:
            side, qty_text = "buy", fmt_qty(delta_usd / price, increment)
        else:
            side = "sell"
            qty_text = held_text if target_usd <= 0 else fmt_qty(
                min(held_qty, -delta_usd / price), increment)
        if float(qty_text) <= 0:
            continue
        state["seq"] = int(state.get("seq", 0)) + 1
        client_id = f"mf1.{args.commit8}.{state['seq']}"
        order = {
            "client_order_id": client_id,
            "symbol": symbol,
            "asset_class": "crypto",
            "side": side,
            "type": "market",
            "qty": qty_text,
            "time_in_force": "gtc",
        }
        if args.dry_run:
            print("dry-run", order)
            continue
        try:
            accepted = http_json(f"{API}/v1/orders", key=key, payload=order)
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", "replace")[:300]
            print(f"refused {symbol} {side}: HTTP {exc.code} {body}", file=sys.stderr)
            continue
        placed += 1
        state["orders"] = int(state.get("orders", 0)) + 1
        receipt = accepted.get("receipt") or {}
        print(f"{side} {qty_text} {symbol} id={client_id} order={receipt.get('order_id')}")

    state["last_tick"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    state["last_equity"] = equity
    state["last_targets"] = weights
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(json.dumps(state, indent=2) + "\n")
    print(f"placed={placed} total_orders={state.get('orders', 0)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
