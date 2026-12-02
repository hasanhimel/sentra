"""Run mule detection on a simulated network and print how well it finds the planted rings.

Usage: python scripts/mule_report.py [--seed 42]
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sentra.graph import evaluate, find_rings, flagged_accounts, score_accounts  # noqa: E402
from sentra.simulate import simulate  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    net = simulate(seed=args.seed)
    t0 = time.perf_counter()
    scores = score_accounts(net.transactions)
    rings = find_rings(net.transactions, scores)
    elapsed = time.perf_counter() - t0

    report = {
        "transactions": len(net.transactions),
        "accounts_scored": len(scores),
        "planted_rings": len(net.rings),
        "rings_found": len(rings),
        "rings_fully_recovered": sum(any(set(r["accounts"]) >= ring for r in rings) for ring in net.rings),
        "account_level": evaluate(flagged_accounts(net.transactions, scores), net.mule_accounts),
        "seconds": round(elapsed, 2),
    }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
