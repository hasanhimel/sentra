"""Synthetic wallet transactions with planted scam rings.

Real transaction data is private, so this simulator creates a believable
network to develop and test against:

* ordinary users who pay friends, family and merchants;
* scam rings: victims pay "first-layer" mule accounts, which forward the money
  to a collector within minutes, and the collector cashes out at an agent.

Every planted mule is recorded, so detection can be scored honestly.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta


@dataclass(frozen=True)
class Txn:
    sender: str
    receiver: str
    amount: float
    ts: datetime
    kind: str  # "send", "payment", "cash_out"


@dataclass
class SimulatedNetwork:
    transactions: list[Txn]
    mule_accounts: set[str] = field(default_factory=set)
    rings: list[set[str]] = field(default_factory=list)


def simulate(
    n_users: int = 2000,
    n_merchants: int = 80,
    n_agents: int = 40,
    n_rings: int = 6,
    mules_per_ring: int = 4,
    days: int = 14,
    seed: int = 42,
) -> SimulatedNetwork:
    rng = random.Random(seed)
    start = datetime(2026, 11, 1)
    users = [f"U{i:05d}" for i in range(n_users)]
    merchants = [f"M{i:03d}" for i in range(n_merchants)]
    agents = [f"A{i:03d}" for i in range(n_agents)]
    txns: list[Txn] = []

    def at(day: int) -> datetime:
        return start + timedelta(days=day, minutes=rng.randint(8 * 60, 22 * 60))

    # Ordinary behaviour: each user has a small circle of contacts.
    contacts = {u: rng.sample(users, k=rng.randint(2, 6)) for u in users}
    for day in range(days):
        for u in rng.sample(users, k=n_users // 3):
            r = rng.random()
            if r < 0.45:
                txns.append(Txn(u, rng.choice(contacts[u]), float(rng.choice([200, 500, 1000, 2000, 3000])), at(day), "send"))
            elif r < 0.85:
                txns.append(Txn(u, rng.choice(merchants), float(rng.randint(50, 4000)), at(day), "payment"))
            else:
                txns.append(Txn(u, rng.choice(agents), float(rng.choice([1000, 2000, 5000])), at(day), "cash_out"))

    # Scam rings.
    mule_accounts: set[str] = set()
    rings: list[set[str]] = []
    for r_i in range(n_rings):
        layer1 = [f"X{r_i:02d}{j}" for j in range(mules_per_ring)]
        collector = f"C{r_i:02d}"
        ring = set(layer1) | {collector}
        rings.append(ring)
        mule_accounts |= ring
        for day in rng.sample(range(days), k=max(3, days // 3)):
            for mule in layer1:
                victims = rng.sample(users, k=rng.randint(3, 8))
                received = 0.0
                t = at(day)
                for v in victims:
                    amt = float(rng.choice([1000, 2000, 3000, 5000, 10000]))
                    t += timedelta(minutes=rng.randint(2, 30))
                    txns.append(Txn(v, mule, amt, t, "send"))
                    received += amt
                # Forward almost everything to the collector within minutes.
                fwd_t = t + timedelta(minutes=rng.randint(3, 20))
                txns.append(Txn(mule, collector, round(received * 0.97, 2), fwd_t, "send"))
            # Collector cashes out quickly, often split across agents.
            day_in = sum(t.amount for t in txns if t.receiver == collector and t.ts.date() == (start + timedelta(days=day)).date())
            co_t = start + timedelta(days=day, hours=23)
            for agent in rng.sample(agents, k=2):
                txns.append(Txn(collector, agent, round(day_in / 2, 2), co_t, "cash_out"))

    txns.sort(key=lambda t: t.ts)
    return SimulatedNetwork(transactions=txns, mule_accounts=mule_accounts, rings=rings)
