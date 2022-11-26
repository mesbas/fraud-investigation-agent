"""Demo: investigate a fraud-ring alert, a normal purchase and a household-shared IP.

Run with:  python -m fia.demo
"""

from __future__ import annotations

from .agent import FraudInvestigator
from .data import generate
from .tools import InvestigationTools


def main() -> None:
    data = generate()
    agent = FraudInvestigator(InvestigationTools(data.accounts, data.transactions))

    ring_case = agent.investigate(data.ring_alert_txn)
    print(ring_case.to_markdown())

    t = data.transactions
    normal_txn = t[t.account_id == "a-0100"].iloc[-1]["txn_id"]
    household_txn = t[t.account_id == data.household_accounts[0][0]].iloc[-1]["txn_id"]
    print("---\nOther alerts in the queue:\n")
    for label, tx in [("ordinary purchase", normal_txn), ("household with shared home IP", household_txn)]:
        c = agent.investigate(tx)
        print(f"- {label}: {c.account_id} score {c.score:.2f} -> {c.recommendation}")


if __name__ == "__main__":
    main()
