from src.math_models import LegResult, score_slip
from src.slip_fixer import weak_leg_names


def leg(name: str, edge: float, complete: bool = True) -> LegResult:
    return LegResult(
        match=name,
        market="1X2",
        pick="Home",
        odds=2.0,
        status="Prematch",
        minute=None,
        probability=0.55,
        implied_probability=0.5,
        edge=edge,
        verdict="WEAK" if edge < 0.03 else "OK",
        reason="test",
        data_complete=complete,
    )


def test_weak_legs_identified():
    legs = [leg("Good", 0.05), leg("Weak", 0.01)]
    weak = weak_leg_names(legs, 6, 0.03, 0.05)
    assert weak == ["Weak"]


def test_low_data_leg_identified():
    legs = [leg("No Stats", 0.05, complete=False)]
    weak = weak_leg_names(legs, 6, 0.03, 0.05)
    assert weak == ["No Stats"]


def test_perfect_slip_scores_one_hundred():
    legs = [leg("Good", 0.05)]
    score, verdict = score_slip(legs, 6, 0.03, 0.05)
    assert score == 100
    assert verdict == "100/100 - YES"
