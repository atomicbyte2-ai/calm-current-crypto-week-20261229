"""Sandbox entrypoint for Calm Current Crypto.

The grading sandbox is offline and holds no secrets. Its only job is to
copy the bind-by-receipt file, byte for byte, into the output directory.
The live paper-trading bot is bot.py and runs outside the sandbox.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import sys


def main() -> int:
    here = Path(__file__).resolve().parent
    bot_dir = Path(os.environ.get("MAKEFUN_BOT_DIR", str(here)))
    output_dir = Path(os.environ.get("MAKEFUN_OUTPUT_DIR", "/output"))
    source = bot_dir / "PREDICTED.json"
    if not source.is_file():
        source = here / "PREDICTED.json"
    # Fail loudly on a malformed bind file rather than copying junk:
    # the scorer needs handle, order and a signed receipt.
    try:
        doc = json.loads(source.read_text(encoding="utf-8"))
        assert doc["handle"] and doc["order"]["client_order_id"]
        assert doc["receipt"]["signature"]
    except Exception as exc:
        print(f"PREDICTED.json is not a valid bind file: {exc}", file=sys.stderr)
        return 1
    output_dir.mkdir(parents=True, exist_ok=True)
    try:
        shutil.copyfile(source, output_dir / "PREDICTED.json")
    except OSError as exc:
        print(f"PREDICTED.json copy failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
