"""Synthetic card-transaction data with a planted fraud ring and benign look-alikes.

- 400 ordinary accounts with their own device, normal spending and daytime hours
- a few households: two genuine accounts sharing one home IP (benign link)
- a 6-account fraud ring: new accounts, two shared devices, a foreign IP,
  bursts of late-night gift-card and electronics purchases
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

AS_OF = pd.Timestamp("2026-11-20 06:00")
NORMAL_CATEGORIES = ["grocery", "dining", "fuel", "retail", "travel", "utilities"]


@dataclass
class Dataset:
    accounts: pd.DataFrame
    transactions: pd.DataFrame
    ring_accounts: list[str]
    household_accounts: list[tuple[str, str]]

    @property
    def ring_alert_txn(self) -> str:
        ring_txns = self.transactions[self.transactions.account_id == self.ring_accounts[0]]
        return ring_txns.sort_values("ts").iloc[-1]["txn_id"]


def generate(seed: int = 0, n_accounts: int = 400) -> Dataset:
    rng = np.random.default_rng(seed)
    accounts, txns = [], []
    tid = 0

    def add_txn(acct, ts, amount, category, device, ip, ip_country):
        nonlocal tid
        txns.append((f"t-{tid:06d}", acct, ts.floor("s"), round(float(amount), 2), category, device, ip, ip_country))
        tid += 1

    households = [(f"a-{i:04d}", f"a-{i + 1:04d}") for i in range(0, 20, 2)]
    shared_ip = {a: f"ip-home-{i}" for i, pair in enumerate(households) for a in pair}

    for i in range(n_accounts):
        acct = f"a-{i:04d}"
        accounts.append((acct, int(rng.gamma(3, 250)) + 60, "US"))
        ip = shared_ip.get(acct, f"ip-{i:04d}")
        for _ in range(rng.integers(15, 30)):
            ts = AS_OF - pd.Timedelta(days=float(rng.uniform(0, 60)))
            ts = ts.normalize() + pd.Timedelta(hours=float(rng.uniform(8, 22)))
            add_txn(acct, ts, rng.lognormal(3.6, 0.7), rng.choice(NORMAL_CATEGORIES), f"dev-{i:04d}", ip, "US")

    ring = [f"r-{i}" for i in range(6)]
    ring_devices = ["dev-x1", "dev-x2"]
    for j, acct in enumerate(ring):
        accounts.append((acct, int(rng.integers(3, 20)), "US"))
        start = AS_OF - pd.Timedelta(hours=30)
        for k in range(int(rng.integers(4, 7))):
            ts = start.normalize() + pd.Timedelta(days=int(k % 2), hours=float(rng.uniform(1, 4.5)))
            ts = min(ts, AS_OF - pd.Timedelta(minutes=5))
            add_txn(
                acct, ts, rng.uniform(400, 1500), rng.choice(["gift_cards", "electronics"]),
                ring_devices[j % 2], "ip-vpn-77", "RO",
            )

    accounts_df = pd.DataFrame(accounts, columns=["account_id", "age_days", "home_country"])
    txns_df = pd.DataFrame(
        txns, columns=["txn_id", "account_id", "ts", "amount", "category", "device_id", "ip", "ip_country"]
    ).sort_values("ts", ignore_index=True)
    return Dataset(accounts_df, txns_df, ring, households)
