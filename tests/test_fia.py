import pytest

from fia import FraudInvestigator, InvestigationTools
from fia.agent import _noisy_or
from fia.data import generate


@pytest.fixture(scope="module")
def setup():
    data = generate(seed=0)
    return data, FraudInvestigator(InvestigationTools(data.accounts, data.transactions))


def last_txn(data, acct):
    t = data.transactions
    return t[t.account_id == acct].sort_values("ts").iloc[-1]["txn_id"]


def test_ring_alert_is_escalated_and_ring_is_uncovered(setup):
    data, agent = setup
    case = agent.investigate(data.ring_alert_txn)
    assert case.recommendation.startswith("ESCALATE")
    assert set(case.ring_members) <= set(data.ring_accounts)
    assert len(case.ring_members) >= 2
    assert {"shared_device", "linked_risky_accounts", "new_account"} <= {e.signal for e in case.evidence}


def test_every_ring_member_scores_high(setup):
    data, agent = setup
    for acct in data.ring_accounts:
        assert agent.investigate(last_txn(data, acct)).score >= 0.8


def test_ordinary_purchases_are_cleared(setup):
    data, agent = setup
    for acct in ["a-0100", "a-0200", "a-0350"]:
        case = agent.investigate(last_txn(data, acct))
        assert case.recommendation.startswith("LIKELY LEGITIMATE"), case.to_markdown()


def test_household_shared_ip_is_not_treated_as_a_ring(setup):
    data, agent = setup
    a, _ = data.household_accounts[0]
    case = agent.investigate(last_txn(data, a))
    assert case.score < 0.5
    assert not case.linked  # no expansion: a home IP shared by two accounts is not a ring signal


def test_decision_left_to_human(setup):
    data, agent = setup
    assert agent.investigate(data.ring_alert_txn).status == "awaiting analyst decision"


def test_case_file_is_complete(setup):
    data, agent = setup
    md = agent.investigate(data.ring_alert_txn).to_markdown()
    for section in ["## Evidence", "## Linked accounts", "## Narrative", "## Investigation trace"]:
        assert section in md


def test_noisy_or():
    assert _noisy_or([]) == 0
    assert _noisy_or([0.5, 0.5]) == pytest.approx(0.75)


def test_unknown_transaction_raises(setup):
    _, agent = setup
    with pytest.raises(KeyError):
        agent.investigate("t-does-not-exist")
