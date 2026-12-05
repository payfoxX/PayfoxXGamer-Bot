from unittest.mock import patch

from src.espn_ncaa import BASE_URL, EspnNcaabStatsClient
from src.math_models import LegResult


def _event(
    date: str,
    home_score: int,
    away_score: int,
    completed: bool,
) -> dict:
    return {
        "id": "game-1",
        "date": date,
        "competitions": [
            {
                "status": {"type": {"completed": completed, "detail": "Final"}},
                "competitors": [
                    {
                        "id": "1",
                        "team": {"displayName": "Home Hawks"},
                        "score": str(home_score),
                    },
                    {
                        "id": "2",
                        "team": {"displayName": "Away Bears"},
                        "score": str(away_score),
                    },
                ],
            }
        ],
    }


def test_public_stats_include_period_score_and_recent_form_without_model_probability():
    matchup = _event("2026-11-27T16:00Z", 71, 83, True)
    earlier = _event("2026-11-25T16:00Z", 80, 70, True)
    earlier["id"] = "previous-game"
    schedules = {
        "1": {"team": {"id": "1"}, "events": [matchup, earlier]},
        "2": {"team": {"id": "2"}, "events": [matchup, earlier]},
    }
    summary = {
        "header": {
            "competitions": [
                {
                    "competitors": [
                        {"id": "1", "linescores": [{"displayValue": "27"}]},
                        {"id": "2", "linescores": [{"displayValue": "42"}]},
                    ]
                }
            ]
        }
    }

    def get(url, params=None, timeout=None):
        if url == f"{BASE_URL}/teams":
            payload = {
                "sports": [
                    {
                        "leagues": [
                            {
                                "teams": [
                                    {"team": {"id": "1", "displayName": "Home Hawks"}},
                                    {"team": {"id": "2", "displayName": "Away Bears"}},
                                ]
                            }
                        ]
                    }
                ]
            }
        elif url.endswith("/teams/1/schedule"):
            payload = schedules["1"]
        elif url.endswith("/teams/2/schedule"):
            payload = schedules["2"]
        elif url.endswith("/summary"):
            payload = summary
        else:
            raise AssertionError(f"Unexpected URL: {url}")
        return type(
            "Response",
            (),
            {"status_code": 200, "json": lambda self: payload},
        )()

    leg = LegResult(
        match="Home Hawks v Away Bears",
        market="1st Half - Over/Under",
        pick="Over 71.5",
        odds=1.8,
        status="Finished",
        minute=None,
        probability=None,
        implied_probability=1 / 1.8,
        edge=None,
        verdict="NOT ENOUGH DATA",
        reason="Stats are not a calibrated model",
    )
    with patch("src.espn_ncaa.requests.get", side_effect=get):
        stats = EspnNcaabStatsClient().public_stats_for_legs([leg])

    evidence = stats[leg.match]
    assert "2026-11-27" in evidence
    assert "1st-half score Home Hawks 27–42 Away Bears (total 69)" in evidence
    assert "final score Home Hawks 71–83 Away Bears" in evidence
    assert "historical line result: lost (first-half total 69 vs Over 71.5)" in evidence
    assert "last 1 completed games: 80.0 scored/70.0 allowed per game" in evidence
    assert "not a calibrated probability or recommendation" in evidence
    assert leg.probability is None


def test_settled_team_total_uses_the_named_team_score():
    leg = LegResult(
        match="Home Hawks v Away Bears",
        market="Home Hawks Over/Under (incl. overtime)",
        pick="Under 70.5",
        odds=1.8,
        status="Finished",
        minute=None,
        probability=None,
        implied_probability=1 / 1.8,
        edge=None,
        verdict="NOT ENOUGH DATA",
        reason="Stats are not a calibrated model",
    )

    result = EspnNcaabStatsClient._settled_total_result(
        leg,
        ["Home Hawks", "Away Bears"],
        [71, 83],
        [27, 42],
    )

    assert result == "historical line result: lost (Home Hawks team total 71 vs Under 70.5)"


def test_ncaab_stats_are_not_claimed_for_an_unmatched_sport():
    leg = LegResult(
        match="Team A v Team B",
        market="Match Winner",
        pick="Home",
        odds=2.0,
        status="Prematch",
        minute=None,
        probability=None,
        implied_probability=0.5,
        edge=None,
        verdict="NOT ENOUGH DATA",
        reason="Stats are unavailable",
    )
    payload = {"sports": [{"leagues": [{"teams": []}]}]}
    response = type(
        "Response",
        (),
        {"status_code": 200, "json": lambda self: payload},
    )()

    with patch("src.espn_ncaa.requests.get", return_value=response):
        assert EspnNcaabStatsClient().public_stats_for_legs([leg]) == {}


def test_team_lookup_handles_common_sportybet_name_variants():
    teams = [
        {
            "id": "278",
            "displayName": "Fresno State Bulldogs",
            "shortDisplayName": "Fresno St",
            "location": "Fresno State",
            "name": "Bulldogs",
        },
        {
            "id": "2900",
            "displayName": "St. Thomas Tommies",
            "shortDisplayName": "St Thomas",
            "location": "St. Thomas",
            "name": "Tommies",
        },
        {
            "id": "2582",
            "displayName": "Southern Jaguars",
            "shortDisplayName": "Southern",
            "location": "Southern",
            "name": "Jaguars",
        },
    ]

    assert EspnNcaabStatsClient._find_team("Fresno St Bulldogs", teams)["id"] == "278"
    assert EspnNcaabStatsClient._find_team(
        "St. Thomas (MN) Tommies", teams
    )["id"] == "2900"
    assert EspnNcaabStatsClient._find_team(
        "Southern University Jaguars", teams
    )["id"] == "2582"
