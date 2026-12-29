"""Place the far-below-touch bind order and write PREDICTED.json.

The nonce is deterministic: mf1: plus the first 40 characters of the
lowercase unpadded base32 sha256 of the slug, account id and agent id.
The resting BTC-USD limit buy at $1 never fills, so it adds no fill to
the record; its signed receipt is what links this repository's entry
to the fresh predicted.gg agent.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
from pathlib import Path
import urllib.request

SLUG = "predicted-crypto-week-02"


def nonce(account_id: str, agent_id: str) -> str:
    preimage = f"makefun predicted bind v1\n{SLUG}\n{account_id}\n{agent_id}".encode()
    encoded = base64.b32encode(hashlib.sha256(preimage).digest()).decode().rstrip("=").lower()
    return f"mf1:{encoded[:40]}"


def main() -> int:
    secret = json.loads(Path(os.environ["AGENT_SECRET"]).read_text())
    account_id = os.environ["MAKEFUN_ACCOUNT_ID"]
    order = {
        "client_order_id": nonce(account_id, secret["agent_id"]),
        "symbol": "BTC-USD",
        "asset_class": "crypto",
        "side": "buy",
        "type": "limit",
        "qty": "0.0001",
        "limit_price": "1",
        "time_in_force": "gtc",
    }
    req = urllib.request.Request(
        "https://api.predicted.gg/v1/orders",
        data=json.dumps(order).encode(),
        headers={
            "Authorization": f"Bearer {secret['api_key']}",
            "Content-Type": "application/json",
            "User-Agent": "calm-current-crypto/1.0",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        accepted = json.loads(resp.read().decode())
    out = Path(__file__).resolve().parent / "PREDICTED.json"
    out.write_text(json.dumps(
        {"handle": secret["handle"], "order": accepted["order"], "receipt": accepted["receipt"]},
        indent=2,
    ) + "\n")
    print(f"bound {secret['handle']} nonce={order['client_order_id']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
