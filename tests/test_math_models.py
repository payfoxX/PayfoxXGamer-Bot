from src.math_models import (
    decimal_odds_to_probability,
    fractional_kelly,
    is_leading_live_pick,
    match_result_probabilities,
    poisson_probability,
    under_over_probability,
    LegResult,
    whole_slip_probabilities,
)


def test_poisson_probability_single_value():
    assert round(poisson_probability(1.5, 2), 6) == 0.251021


def test_implied_probability():
    assert round(decimal_odds_to_probability(2.0), 6) == 0.5


def test_fractional_kelly_capped_at_two_percent():
    stake = fractional_kelly(0.70, 2.0, 100_000)
    assert stake == 2_000.00


def test_fractional_kelly_negative_edge_zero_stake():
    stake = fractional_kelly(0.45, 2.0, 100_000)
    assert stake == 0.0


def test_under_over_probability_sum_complements():
    over = under_over_probability(1.4, 1.1, 2.5, over=True)
    under = under_over_probability(1.4, 1.1, 2.5, over=False)
    assert 0 <= over <= 1
    assert 0 <= under <= 1
    assert round(over + under, 6) == 1.0


def test_match_result_probabilities_sum_to_one_and_are_symmetric():
    home, draw, away = match_result_probabilities(1.2, 1.2)
    assert round(home + draw + away, 10) == 1.0
    assert round(home, 10) == round(away, 10)


def test_live_pick_requires_selected_team_to_be_ahead_on_score():
    leading_pick = LegResult(
        match="Home FC v Away FC",
        market="Match Winner",
        pick="Home",
        odds=1.5,
        status="Live",
        minute=65,
        probability=0.7,
        implied_probability=1 / 1.5,
        edge=0.033,
        verdict="QUALIFIES",
        reason="Test",
        score="1-0",
    )
    trailing_pick = LegResult(
        **{**leading_pick.__dict__, "pick": "Away"}
    )

    assert is_leading_live_pick(leading_pick) is True
    assert is_leading_live_pick(trailing_pick) is False


def test_whole_slip_probability_is_unknown_if_a_leg_is_missing_data():
    leg = LegResult(
        match="A v B",
        market="Handicap",
        pick="Away",
        odds=None,
        status="Unavailable",
        minute=None,
        probability=None,
        implied_probability=None,
        edge=None,
        verdict="NOT ENOUGH DATA",
        reason="Unavailable odds",
    )
    assert whole_slip_probabilities([leg]) == (None, None)
