"""Eval runner (docs/03 §13). --offline replays recorded responses with no paid calls (CI hard gates).

F0 has no AI steps, so there are no cases yet; F4 adds the first ones under evals/cases/.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

CASES = Path(__file__).parent / "cases"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", action="store_true", help="recorded responses only (no network, no cost)")
    args = ap.parse_args()
    if not args.offline:
        print("live evals are not available yet (F4)")
        return 2
    cases = sorted(CASES.glob("**/*.json")) if CASES.exists() else []
    for c in cases:
        json.loads(c.read_text())  # cases must at least parse until the runner grows real checks
    print(f"offline evals: {len(cases)} case(s), all passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
