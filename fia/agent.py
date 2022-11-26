"""The investigation loop.

Given an alert, the agent:
  1. pulls the transaction and the account's history from before the alert
  2. tests a set of signals, each producing weighted evidence
  3. if it finds a device shared by several accounts, it widens the
     investigation to those accounts and assesses each one
  4. if several linked accounts look risky too, it adds ring evidence
  5. combines evidence (noisy-OR), recommends a next step and drafts the case
     narrative. The final decision stays with a human analyst.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from .tools import HIGH_RISK_CATEGORIES, InvestigationTools

WEIGHTS = {
    "new_account": 0.25,
    "amount_spike": 0.30,
    "velocity": 0.25,
    "high_risk_merchant": 0.15,
    "night_time": 0.10,
    "geo_mismatch": 0.25,
    "shared_device": 0.35,
    "shared_ip_wide": 0.20,
    "shared_ip_small": 0.03,
    "linked_risky_accounts": 0.45,
}


@dataclass
class Evidence:
    signal: str
    detail: str
    weight: float


@dataclass
class Case:
    alert_txn: str
    account_id: str
    score: float
    recommendation: str
    evidence: list[Evidence]
    linked: dict[str, float] = field(default_factory=dict)  # linked account -> its own score
    trace: list[str] = field(default_factory=list)
    status: str = "awaiting analyst decision"

    @property
    def ring_members(self) -> list[str]:
        return sorted(a for a, s in self.linked.items() if s >= 0.5)

    def to_markdown(self) -> str:
        lines = [
            f"# Case: alert {self.alert_txn} on account {self.account_id}",
            "",
            f"**Risk score:** {self.score:.2f}    **Recommendation:** {self.recommendation}    **Status:** {self.status}",
            "",
            "## Evidence",
            "",
            "| Signal | Detail | Weight |",
            "|---|---|---|",
        ]
        lines += [f"| {e.signal} | {e.detail} | {e.weight:.2f} |" for e in self.evidence] or ["| none | no risk signals found | 0 |"]
        if self.linked:
            lines += ["", "## Linked accounts", "", "| Account | Own risk score |", "|---|---|"]
            lines += [f"| {a} | {s:.2f} |" for a, s in sorted(self.linked.items(), key=lambda t: -t[1])]
        lines += ["", "## Narrative", "", self.narrative(), "", "## Investigation trace", ""]
        lines += [f"{i}. {t}" for i, t in enumerate(self.trace, 1)]
        return "\n".join(lines) + "\n"

    def narrative(self) -> str:
        if not self.evidence:
            return f"No risk signals were found for {self.account_id}. The alert looks like a false positive."
        top = sorted(self.evidence, key=lambda e: -e.weight)[:3]
        parts = "; ".join(e.detail for e in top)
        ring = (
            f" The account is connected through shared devices or IPs to {len(self.ring_members)} other accounts "
            f"that also score as high risk ({', '.join(self.ring_members)}), which suggests coordinated activity."
            if len(self.ring_members) >= 2
            else ""
        )
        return f"Alert {self.alert_txn} on {self.account_id} scored {self.score:.2f}. Main factors: {parts}.{ring}"


def _noisy_or(weights: list[float]) -> float:
    p = 1.0
    for w in weights:
        p *= 1 - w
    return 1 - p


class FraudInvestigator:
    def __init__(self, tools: InvestigationTools, max_expand: int = 10, escalate_at: float = 0.8, review_at: float = 0.5):
        self.tools = tools
        self.max_expand = max_expand
        self.escalate_at = escalate_at
        self.review_at = review_at

    # -------------------------------------------------------------- signals
    def _assess(self, account_id: str, as_of: pd.Timestamp, txn: dict | None, trace: list[str]) -> list[Evidence]:
        t = self.tools
        ev: list[Evidence] = []
        prof = t.account_profile(account_id, before=as_of)
        act = t.recent_activity(account_id, as_of)
        trace.append(f"account_profile({account_id}) -> age {prof['age_days']}d, {prof['prior_txn_count']} prior txns")
        trace.append(f"recent_activity({account_id}, 24h) -> {act}")

        if prof["age_days"] < 30:
            ev.append(Evidence("new_account", f"account opened {prof['age_days']} days ago", WEIGHTS["new_account"]))
        if txn is not None:
            med = prof["median_amount"]
            if med is None or txn["amount"] > 5 * med:
                basis = "no prior history" if med is None else f"{txn['amount'] / med:.0f}x the account median of ${med:,.0f}"
                ev.append(Evidence("amount_spike", f"${txn['amount']:,.0f} purchase, {basis}", WEIGHTS["amount_spike"]))
            if txn["category"] in HIGH_RISK_CATEGORIES:
                ev.append(Evidence("high_risk_merchant", f"merchant category '{txn['category']}'", WEIGHTS["high_risk_merchant"]))
        if act["txn_count"] >= 4:
            ev.append(Evidence("velocity", f"{act['txn_count']} transactions (${act['total_amount']:,.0f}) in 24h", WEIGHTS["velocity"]))
        if act["night_count"] >= 2:
            ev.append(Evidence("night_time", f"{act['night_count']} transactions between midnight and 5am", WEIGHTS["night_time"]))
        if act["foreign_ip_count"] > 0:
            ev.append(Evidence("geo_mismatch", f"{act['foreign_ip_count']} transactions from an IP outside {prof['home_country']}", WEIGHTS["geo_mismatch"]))

        fanout = t.entity_fanout(account_id)
        trace.append(f"entity_fanout({account_id}) -> {fanout}")
        devs = {e: n for e, n in fanout.items() if e.startswith("dev:") and n >= 3}
        ips = {e: n for e, n in fanout.items() if e.startswith("ip:") and n >= 2}
        if devs:
            ev.append(Evidence("shared_device", f"device used by {max(devs.values())} accounts", WEIGHTS["shared_device"]))
        if ips and max(ips.values()) >= 4:
            ev.append(Evidence("shared_ip_wide", f"IP address used by {max(ips.values())} accounts", WEIGHTS["shared_ip_wide"]))
        elif ips and not devs:
            ev.append(Evidence("shared_ip_small", f"IP shared with {max(ips.values()) - 1} other account(s), typical of a household", WEIGHTS["shared_ip_small"]))
        return ev

    # ----------------------------------------------------------------- loop
    def investigate(self, txn_id: str) -> Case:
        trace: list[str] = []
        txn = self.tools.get_transaction(txn_id)
        acct, as_of = txn["account_id"], pd.Timestamp(txn["ts"])
        trace.append(f"get_transaction({txn_id}) -> {acct}, ${txn['amount']:,.0f} {txn['category']} at {as_of}")

        evidence = self._assess(acct, as_of, txn, trace)
        linked_scores: dict[str, float] = {}

        signals = {e.signal for e in evidence}
        if signals & {"shared_device", "shared_ip_wide"}:
            links = self.tools.linked_accounts(acct)
            device_links = [
                a for a, info in links.items() if info["devices"] or (info["ips"] and info["max_sharing"] >= 4)
            ][: self.max_expand]
            trace.append(f"widely shared device/IP found -> expanding to {len(device_links)} linked accounts")
            for other in device_links:
                sub_trace: list[str] = []
                other_ev = self._assess(other, as_of, None, sub_trace)
                linked_scores[other] = _noisy_or([e.weight for e in other_ev])
                trace.append(f"  assessed {other}: score {linked_scores[other]:.2f}")
            risky = [a for a, s in linked_scores.items() if s >= 0.5]
            if len(risky) >= 2:
                evidence.append(
                    Evidence("linked_risky_accounts", f"{len(risky)} linked accounts also score high risk", WEIGHTS["linked_risky_accounts"])
                )

        score = _noisy_or([e.weight for e in evidence])
        if score >= self.escalate_at:
            rec = "ESCALATE: hold the card and linked accounts pending analyst review"
        elif score >= self.review_at:
            rec = "REVIEW: contact customer to verify the transaction"
        else:
            rec = "LIKELY LEGITIMATE: suggest clearing the alert"
        trace.append(f"combined {len(evidence)} evidence items -> score {score:.2f} -> {rec.split(':')[0]}")
        return Case(txn_id, acct, score, rec, evidence, linked_scores, trace)
