from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Iterable


@dataclass(frozen=True)
class LegResult:
    match: str
    market: str
    pick: str
    odds: float | None
    status: str
    minute: int | None
    probability: float | None
    implied_probability: float | None
    edge: float | None
    verdict: str
    reason: str
    data_complete: bool = False
    kickoff: datetime | None = None
    score: str | None = None


def poisson_probability(lambda_: float, goals: int) -> float:
    """P(X = k) for a Poisson distribution."""
    if lambda_ < 0:
        raise ValueError("lambda must be non-negative")
    if goals < 0:
        raise ValueError("goals must be non-negative")
    return math.exp(-lambda_) * lambda_ ** goals / math.factorial(goals)


def under_over_probability(
    home_lambda: float,
    away_lambda: float,
    threshold: float,
    over: bool = True,
) -> float:
    """Independent-bivariate Poisson approximation for a goals threshold."""
    if threshold < 0:
        raise ValueError("threshold must be non-negative")
    cutoff = int(math.floor(threshold))
    under = 0.0
    for home_goals in range(50):
        home_p = poisson_probability(home_lambda, home_goals)
        for away_goals in range(50):
            if home_goals + away_goals <= cutoff:
                under += home_p * poisson_probability(away_lambda, away_goals)
    under = min(1.0, max(0.0, under))
    return 1.0 - under if over else under


def match_result_probabilities(
    home_lambda: float,
    away_lambda: float,
) -> tuple[float, float, float]:
    """Return home-win, draw, and away-win probabilities from independent Poisson goals."""
    if home_lambda < 0 or away_lambda < 0:
        raise ValueError("expected goals cannot be negative")
    home_win = 0.0
    draw = 0.0
    away_win = 0.0
    home_distribution = [
        poisson_probability(home_lambda, goals) for goals in range(50)
    ]
    away_distribution = [
        poisson_probability(away_lambda, goals) for goals in range(50)
    ]
    for home_goals, home_probability in enumerate(home_distribution):
        for away_goals, away_probability in enumerate(away_distribution):
            joint = home_probability * away_probability
            if home_goals > away_goals:
                home_win += joint
            elif home_goals == away_goals:
                draw += joint
            else:
                away_win += joint
    total = home_win + draw + away_win
    if total == 0:
        raise ValueError("expected-goals inputs produced no probability mass")
    return home_win / total, draw / total, away_win / total


def decimal_odds_to_probability(odds: float) -> float:
    if odds <= 1:
        raise ValueError("odds must be greater than 1")
    return 1.0 / odds


def live_remaining_goals_lambda(
    prematch_lambda: float,
    minute: int,
    current_goals: int,
) -> float:
    """Decays prematch expectation over elapsed match time."""
    if minute < 0 or minute > 90:
        raise ValueError("minute must be between 0 and 90")
    remaining = max(0.0, (90 - minute) / 90)
    return max(0.0, prematch_lambda * remaining - 0.08 * current_goals)


def is_leading_live_pick(leg: LegResult) -> bool:
    if not leg.score or not leg.status.lower().startswith("live"):
        return False
    score = re.fullmatch(r"\s*(\d+)\s*[-:]\s*(\d+)\s*", leg.score)
    teams = re.split(r"\s+v(?:s)?\.?\s+", leg.match, maxsplit=1, flags=re.I)
    if not score or len(teams) != 2:
        return False
    home_goals, away_goals = int(score.group(1)), int(score.group(2))
    if home_goals == away_goals:
        return False
    pick = leg.pick.strip().lower()
    home_pick = pick in {"home", "home win", "1", teams[0].strip().lower()}
    away_pick = pick in {"away", "away win", "2", teams[1].strip().lower()}
    return (home_goals > away_goals and home_pick) or (
        away_goals > home_goals and away_pick
    )


def fractional_kelly(
    probability: float,
    decimal_odds: float,
    bankroll: float,
    fraction: float = 0.25,
    cap_fraction: float = 0.02,
) -> float:
    """Conservative fractional Kelly, capped by a bankroll fraction."""
    if not 0 < probability < 1:
        raise ValueError("probability must be between 0 and 1")
    if decimal_odds <= 1:
        raise ValueError("odds must be greater than 1")
    if bankroll < 0:
        raise ValueError("bankroll cannot be negative")
    fraction = min(max(fraction, 0.0), 1.0)
    cap_fraction = min(max(cap_fraction, 0.0), 0.02)
    full_kelly = (probability * decimal_odds - 1) / (decimal_odds - 1)
    stake_fraction = max(0.0, full_kelly * fraction)
    stake_fraction = min(stake_fraction, cap_fraction)
    return round(bankroll * stake_fraction, 2)


def whole_slip_probabilities(
    legs: Iterable[LegResult],
) -> tuple[float | None, float | None]:
    leg_list = list(legs)
    if not leg_list or any(
        leg.probability is None or leg.implied_probability is None
        for leg in leg_list
    ):
        return None, None

    model_product = 1.0
    implied_product = 1.0
    for leg in leg_list:
        model_product *= leg.probability
        implied_product *= leg.implied_probability
    return model_product, implied_product


def score_slip(
    legs: list[LegResult],
    max_legs: int,
    prematch_min_edge: float,
    live_min_edge: float,
) -> tuple[int, str]:
    if not legs:
        return 0, "NO (Score: 0/100)"

    data_complete = all(leg.data_complete for leg in legs)
    active = all(
        leg.verdict != "NOT ENOUGH DATA"
        and leg.status != "Finished"
        and (leg.minute is None or leg.minute <= 80)
        for leg in legs
    )
    within_limit = len(legs) <= max_legs
    positive_edge = all(
        leg.edge is not None
        and (
            leg.edge >= live_min_edge
            if leg.status.lower().startswith("live")
            else leg.edge >= prematch_min_edge
        )
        for leg in legs
    )

    score = (
        25 * int(data_complete)
        + 25 * int(active)
        + 25 * int(within_limit)
        + 25 * int(positive_edge)
    )
    return (score, "100/100 - YES" if score == 100 else f"NO (Score: {score}/100)")
