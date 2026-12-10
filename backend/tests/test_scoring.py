import pytest

from app.models import SignalCategory, Verdict, VerificationStatus
from app.pipeline.scoring import decide, noisy_or, parse_rules, top_reasons

RAW = {
    "version": "teste",
    "suspicious_threshold": 0.5,
    "top_reasons": 2,
    "hard_rules": ["DURA"],
    "weights": {"DURA": 90, "FORTE": 80, "MEDIO": 40, "FRACO": 10, "INFO": 0},
}


@pytest.fixture
def test_rules():
    return parse_rules(RAW)


def signals(rules, *codes, confidence=1.0):
    return [rules.signal(code, SignalCategory.STRUCTURE, code, confidence) for code in codes]


def test_rules_file_is_versioned_and_complete(rules):
    assert rules.version == "0.1"
    assert rules.raw["calibrated"] is False
    assert rules.hard_rules <= set(rules.weights)
    assert all(0 <= weight <= 100 for weight in rules.weights.values())


def test_signal_weight_comes_from_rules(test_rules):
    signal = test_rules.signal("FORTE", SignalCategory.FORENSIC, "m", confidence=1.7)
    assert signal.weight == 80
    assert signal.confidence == 1.0


def test_noisy_or(test_rules):
    assert noisy_or([]) == 0
    assert noisy_or(signals(test_rules, "MEDIO")) == 0.4
    # 1 - (0.6 * 0.6) = 0.64: dois sinais médios somam, mas nunca passam de 1.
    assert noisy_or(signals(test_rules, "MEDIO", "MEDIO")) == 0.64
    assert noisy_or(signals(test_rules, "MEDIO", confidence=0.5)) == 0.2


def test_reasons_are_ordered_and_limited(test_rules):
    found = signals(test_rules, "FRACO", "FORTE", "INFO", "MEDIO")
    assert top_reasons(found, 2) == ["FORTE", "MEDIO"]


def decision(rules, found, reused=False, readable=True, proof=False):
    return decide(rules, found, reused=reused, readable=readable, cryptographic_proof=proof)


def test_consistent_below_threshold(test_rules):
    result = decision(test_rules, signals(test_rules, "FRACO"))
    assert (result.status, result.verdict) == (VerificationStatus.DONE, Verdict.CONSISTENT)


def test_suspicious_by_score(test_rules):
    result = decision(test_rules, signals(test_rules, "MEDIO", "MEDIO"))
    assert result.verdict == Verdict.SUSPICIOUS


def test_suspicious_by_hard_rule_even_with_low_confidence(test_rules):
    result = decision(test_rules, signals(test_rules, "DURA", confidence=0.1))
    assert result.score < 0.5
    assert result.verdict == Verdict.SUSPICIOUS


def test_issued_by_bank_needs_proof(test_rules):
    assert decision(test_rules, [], proof=True).verdict == Verdict.ISSUED_BY_BANK


def test_proof_does_not_beat_hard_rule_or_high_score(test_rules):
    assert decision(test_rules, signals(test_rules, "DURA"), proof=True).verdict == (
        Verdict.SUSPICIOUS
    )
    high = signals(test_rules, "FORTE")
    assert decision(test_rules, high, proof=True).verdict == Verdict.SUSPICIOUS


def test_unreadable_is_a_status_not_a_verdict(test_rules):
    result = decision(test_rules, [], readable=False)
    assert result.status == VerificationStatus.UNREADABLE
    assert result.verdict is None


def test_unreadable_beats_hard_rule_and_proof(test_rules):
    result = decision(test_rules, signals(test_rules, "DURA"), readable=False, proof=True)
    assert result.status == VerificationStatus.UNREADABLE


def test_reused_has_priority_over_everything(test_rules):
    result = decision(
        test_rules, signals(test_rules, "DURA"), reused=True, readable=False, proof=True
    )
    assert (result.status, result.verdict) == (VerificationStatus.DONE, Verdict.REUSED)


def test_confirmed_is_never_produced(test_rules):
    cases = [
        decision(test_rules, [], proof=True),
        decision(test_rules, []),
        decision(test_rules, [], reused=True),
    ]
    assert all(result.verdict != Verdict.CONFIRMED for result in cases)
