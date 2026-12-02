"""Mule-account detection on the transaction network.

A mule account behaves differently from a normal one:

* fan-in: it receives money from many people who have no other link to it;
* pass-through: almost everything it receives leaves again;
* speed: the money leaves within minutes, to another account or an agent.

Each account gets a score from these three behaviours. Flagged accounts that
send money to each other are grouped into rings, so a fraud team can block the
whole ring at once instead of one number at a time.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import timedelta

import networkx as nx

from sentra.simulate import Txn


@dataclass
class AccountRisk:
    account: str
    score: float
    unique_senders: int
    pass_through: float
    median_hold_minutes: float | None

    def as_dict(self) -> dict:
        return {
            "account": self.account,
            "score": round(self.score, 3),
            "unique_senders": self.unique_senders,
            "pass_through": round(self.pass_through, 3),
            "median_hold_minutes": None if self.median_hold_minutes is None else round(self.median_hold_minutes, 1),
        }


def _median(xs: list[float]) -> float | None:
    if not xs:
        return None
    s = sorted(xs)
    mid = len(s) // 2
    return s[mid] if len(s) % 2 else (s[mid - 1] + s[mid]) / 2


def score_accounts(
    txns: list[Txn], fan_in_ref: int = 12, fast_minutes: float = 60.0, min_senders: int = 6
) -> dict[str, AccountRisk]:
    """Score every account that received person-to-person money."""
    inbound: dict[str, list[Txn]] = defaultdict(list)
    outbound: dict[str, list[Txn]] = defaultdict(list)
    for t in txns:
        outbound[t.sender].append(t)
        if t.kind == "send":
            inbound[t.receiver].append(t)

    results: dict[str, AccountRisk] = {}
    for acct, ins in inbound.items():
        senders = {t.sender for t in ins}
        total_in = sum(t.amount for t in ins)
        outs = sorted(outbound.get(acct, []), key=lambda t: t.ts)
        total_out = sum(t.amount for t in outs)
        pass_through = min(total_out / total_in, 1.0) if total_in else 0.0

        # Hold time: minutes from each receipt to the next money leaving the account.
        holds: list[float] = []
        for t in ins:
            nxt = next((o for o in outs if o.ts >= t.ts), None)
            if nxt is not None and nxt.ts - t.ts <= timedelta(days=1):
                holds.append((nxt.ts - t.ts).total_seconds() / 60)
        hold = _median(holds)

        fan_in = min(len(senders) / fan_in_ref, 1.0)
        speed = 0.0 if hold is None else max(0.0, 1.0 - hold / (fast_minutes * 4))
        # All three behaviours must be present; a popular shop has fan-in but holds money.
        score = fan_in * 0.45 + pass_through * 0.3 + speed * 0.25
        if pass_through < 0.5:
            score *= 0.5
        # A handful of senders is normal family life; mules collect from many strangers.
        if len(senders) < min_senders:
            score *= 0.5
        results[acct] = AccountRisk(acct, score, len(senders), pass_through, hold)
    return results


def find_rings(txns: list[Txn], scores: dict[str, AccountRisk], threshold: float = 0.6) -> list[dict]:
    """Group flagged accounts, plus the collectors they feed, into rings."""
    flagged = {a for a, r in scores.items() if r.score >= threshold}
    members = flagged | _collectors(txns, flagged)
    g = nx.DiGraph()
    for t in txns:
        if t.kind == "send" and t.sender in members and t.receiver in members:
            w = g.get_edge_data(t.sender, t.receiver, {}).get("amount", 0.0)
            g.add_edge(t.sender, t.receiver, amount=w + t.amount)
    rings = []
    for comp in nx.weakly_connected_components(g):
        if len(comp) < 2:
            continue
        sub = g.subgraph(comp)
        # The account that receives the most inside the ring is the likely collector.
        collector = max(comp, key=lambda n: sub.in_degree(n, weight="amount"))
        rings.append(
            {
                "accounts": sorted(comp),
                "collector": collector,
                "amount_moved": round(sum(d["amount"] for _, _, d in sub.edges(data=True)), 2),
            }
        )
    return sorted(rings, key=lambda r: r["amount_moved"], reverse=True)


def _collectors(txns: list[Txn], flagged: set[str]) -> set[str]:
    """Accounts that get at least 80% of their incoming money from flagged accounts."""
    from_flagged: dict[str, float] = defaultdict(float)
    total: dict[str, float] = defaultdict(float)
    for t in txns:
        if t.kind != "send":
            continue
        total[t.receiver] += t.amount
        if t.sender in flagged:
            from_flagged[t.receiver] += t.amount
    return {a for a, amt in from_flagged.items() if total[a] and amt / total[a] >= 0.8}


def flagged_accounts(txns: list[Txn], scores: dict[str, AccountRisk], threshold: float = 0.6) -> set[str]:
    """Accounts flagged directly plus collectors found through the rings they feed."""
    direct = {a for a, r in scores.items() if r.score >= threshold}
    return direct | {a for ring in find_rings(txns, scores, threshold) for a in ring["accounts"]}


def evaluate(flagged: set[str], truth: set[str]) -> dict:
    tp = len(flagged & truth)
    precision = tp / len(flagged) if flagged else 0.0
    recall = tp / len(truth) if truth else 0.0
    return {"flagged": len(flagged), "true_mules": len(truth), "precision": round(precision, 3), "recall": round(recall, 3)}
