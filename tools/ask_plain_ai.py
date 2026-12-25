"""Ask an AI model, with one plain prompt, what each plan costs for the year, and save every raw reply.

The rules and the prompt are in data/plain_ai/ (PLAN.md, prompt.txt) and were fixed before the first label was sent. Scoring is
offline, in model/baseline.py (python3 run.py). Needs `pip install anthropic` and ANTHROPIC_API_KEY in the environment.

    python3 tools/ask_plain_ai.py --ping    one tiny call that is not a label, to check the key works
    python3 tools/ask_plain_ai.py --run     every plan not saved yet; stops before $2; run it again to carry on
"""
from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import anthropic  # noqa: E402

from model import baseline  # noqa: E402

MODEL = "claude-haiku-5-5"
MAX_TOKENS = 16_000
DOLLARS_IN, DOLLARS_OUT = 0.10 / 1e6, 0.50 / 1e6  # list price per token, prompts up to 100,000 tokens
CAP = 2.00
WORST_CASE = 5_000 * DOLLARS_IN + MAX_TOKENS * DOLLARS_OUT  # one call that uses every token it may


def asker():
    # The library itself retries network trouble (lost connection, busy, server error). Nothing here retries an answer.
    client = anthropic.Anthropic(max_retries=5, timeout=300.0)

    def ask(prompt: str) -> dict:
        started, clock = datetime.now(timezone.utc).isoformat(timespec="seconds"), time.monotonic()
        m = client.messages.create(model=MODEL, max_tokens=MAX_TOKENS, messages=[{"role": "user", "content": prompt}])
        u = m.usage
        tokens_in = u.input_tokens + (u.cache_creation_input_tokens or 0) + (u.cache_read_input_tokens or 0)
        return {"asked_at": started, "model": m.model, "stop_reason": m.stop_reason,
                "input_tokens": tokens_in, "output_tokens": u.output_tokens,
                "dollars": tokens_in * DOLLARS_IN + u.output_tokens * DOLLARS_OUT,
                "ms": round((time.monotonic() - clock) * 1000),
                "text": "".join(b.text for b in m.content if b.type == "text")}
    return ask


def main() -> None:
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--ping", action="store_true")
    mode.add_argument("--run", action="store_true")
    args = ap.parse_args()
    if args.ping:
        print(asker()("What is 2 + 2? End with ANSWER: $<number>"))
        return
    todo = baseline.questions()
    print(f"{len(todo)} plans, {len(baseline.read_replies())} already saved")
    print(baseline.collect(todo, asker(), baseline.REPLIES, CAP, WORST_CASE))
    print(f"{len(baseline.read_replies())} of {len(todo)} saved")


if __name__ == "__main__":
    main()
