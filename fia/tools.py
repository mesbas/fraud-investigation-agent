"""Investigation tools: lookups an analyst would run, exposed to the agent."""

from __future__ import annotations

import networkx as nx
import pandas as pd

HIGH_RISK_CATEGORIES = {"gift_cards", "electronics", "crypto", "money_transfer"}


class InvestigationTools:
    def __init__(self, accounts: pd.DataFrame, transactions: pd.DataFrame):
        self.accounts = accounts.set_index("account_id")
        self.txns = transactions.copy()
        self.txns["ts"] = pd.to_datetime(self.txns["ts"])
        self.graph = self._build_graph()

    def _build_graph(self) -> nx.Graph:
        g = nx.Graph()
        for acct, dev, ip in self.txns[["account_id", "device_id", "ip"]].drop_duplicates().itertuples(index=False):
            g.add_edge(f"acct:{acct}", f"dev:{dev}")
            g.add_edge(f"acct:{acct}", f"ip:{ip}")
        return g

    def get_transaction(self, txn_id: str) -> dict:
        row = self.txns.loc[self.txns.txn_id == txn_id]
        if row.empty:
            raise KeyError(f"unknown transaction {txn_id}")
        return row.iloc[0].to_dict()

    def account_profile(self, account_id: str, before: pd.Timestamp | None = None) -> dict:
        acct = self.accounts.loc[account_id]
        t = self.txns[self.txns.account_id == account_id]
        if before is not None:
            t = t[t.ts < before]
        return {
            "account_id": account_id,
            "age_days": int(acct["age_days"]),
            "home_country": acct["home_country"],
            "prior_txn_count": int(len(t)),
            "median_amount": float(t["amount"].median()) if len(t) else None,
            "usual_categories": t["category"].value_counts().head(3).index.tolist(),
        }

    def recent_activity(self, account_id: str, as_of: pd.Timestamp, hours: int = 24) -> dict:
        t = self.txns[(self.txns.account_id == account_id) & (self.txns.ts <= as_of) & (self.txns.ts > as_of - pd.Timedelta(hours=hours))]
        return {
            "txn_count": int(len(t)),
            "total_amount": float(t["amount"].sum()),
            "high_risk_category_count": int(t["category"].isin(HIGH_RISK_CATEGORIES).sum()),
            "night_count": int(t["ts"].dt.hour.between(0, 5).sum()),
            "foreign_ip_count": int((t["ip_country"] != self.accounts.loc[account_id, "home_country"]).sum()),
        }

    def linked_accounts(self, account_id: str) -> dict[str, dict]:
        """Accounts sharing a device or IP, with what they share and how widely it is shared."""
        node = f"acct:{account_id}"
        links: dict[str, dict] = {}
        for ent in self.graph.neighbors(node):
            sharers = [n for n in self.graph.neighbors(ent) if n != node]
            for other in sharers:
                rec = links.setdefault(other.split(":", 1)[1], {"devices": [], "ips": [], "max_sharing": 0})
                kind = "devices" if ent.startswith("dev:") else "ips"
                rec[kind].append(ent.split(":", 1)[1])
                rec["max_sharing"] = max(rec["max_sharing"], len(sharers) + 1)
        return links

    def entity_fanout(self, account_id: str) -> dict[str, int]:
        """For each device/IP this account uses, how many accounts use it."""
        node = f"acct:{account_id}"
        return {ent: self.graph.degree(ent) for ent in self.graph.neighbors(node)}
