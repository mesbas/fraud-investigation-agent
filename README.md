# Fraud Investigation Agent

Fraud analysts spend most of their day on alerts that turn out to be fine. This agent does the first pass. It pulls the transaction and account history, tests risk signals, follows shared devices and IPs out to linked accounts, and writes up a case file with a recommendation. **The final decision stays with the analyst.**

Part of an applied line of work that builds on the [governed agentic platform (2023)](https://github.com/mesbas/governed-agentic-platform): the agent investigates and recommends, and a person decides.

## Investigation loop

```mermaid
flowchart TD
    A[Alert: transaction ID] --> T[get_transaction]
    T --> P[account_profile: history before the alert]
    P --> R[recent_activity: 24h velocity, night, foreign IP]
    R --> F[entity_fanout: who else uses this device / IP?]
    F -->|device shared by 3+ or IP by 4+| X[Expand: assess each linked account]
    X -->|2+ linked accounts risky| RING[Add ring evidence]
    F -->|nothing widely shared| S
    RING --> S[Combine evidence: noisy-OR score]
    S --> D{Score}
    D -->|≥ 0.8| E[ESCALATE: hold card and linked accounts]
    D -->|0.5 to 0.8| V[REVIEW: verify with the customer]
    D -->|< 0.5| C[LIKELY LEGITIMATE: suggest clearing]
    E & V & C --> H[Case file → analyst decides]
```

### Signals

| Signal | Fires when | Weight |
|---|---|---|
| `new_account` | account under 30 days old | 0.25 |
| `amount_spike` | purchase over 5x the account's prior median | 0.30 |
| `velocity` | 4+ transactions in 24h | 0.25 |
| `high_risk_merchant` | gift cards, electronics, crypto, money transfer | 0.15 |
| `night_time` | 2+ transactions between midnight and 5am | 0.10 |
| `geo_mismatch` | transactions from an IP outside the home country | 0.25 |
| `shared_device` | a device used by 3+ accounts | 0.35 |
| `shared_ip_wide` | an IP used by 4+ accounts | 0.20 |
| `shared_ip_small` | an IP shared with 1–2 others (households) | 0.03 |
| `linked_risky_accounts` | 2+ linked accounts score ≥ 0.5 on their own | 0.45 |

Weights are illustrative. In production they would be calibrated against labeled case outcomes.

## Quick start

```bash
pip install -e ".[dev]"
python -m fia.demo
pytest
```

Starting from an alert on one account, the agent uncovers the whole planted six-account ring:

```
Risk score: 0.91    Recommendation: ESCALATE    Status: awaiting analyst decision

Alert t-008790 on r-0 scored 0.91. Main factors: 5 linked accounts also score high risk;
device used by 3 accounts; account opened 11 days ago. The account is connected through
shared devices or IPs to 5 other accounts that also score as high risk (r-1 … r-5),
which suggests coordinated activity.

Other alerts in the queue:
- ordinary purchase: a-0100 score 0.00 -> LIKELY LEGITIMATE
- household with shared home IP: a-0000 score 0.03 -> LIKELY LEGITIMATE
```

The tests also check the false-positive side: two genuine accounts sharing a home IP don't trigger a ring investigation.

## Design choices

- **Only data from before the alert.** The account profile excludes anything after the alert, so there's no look-ahead.
- **Adaptive scope.** The agent widens the investigation only when the evidence justifies it, which keeps cost and privacy exposure down.
- **Explainable by construction.** Every point of the score traces back to a named signal and a tool call in the trace.
- **Human in the loop.** The agent never blocks a card itself. It recommends and documents.

## License

MIT
