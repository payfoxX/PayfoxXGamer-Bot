from src.league_stats import PublicLeagueStatsClient
from src.math_models import LegResult


def _leg(match: str, market: str, pick: str) -> LegResult:
    return LegResult(
        match=match,
        market=market,
        pick=pick,
        odds=1.9,
        status="Finished",
        minute=None,
        probability=None,
        implied_probability=None,
        edge=None,
        verdict="NOT ENOUGH DATA",
        reason="Test selection",
    )


def test_mlb_provider_matches_teams_and_reports_factual_settlement():
    leg = _leg("New York Yankees v Boston Red Sox", "Total Runs", "Over 8.5")
    client = PublicLeagueStatsClient()
    event = {
        "gameDate": "2026-06-01T22:00:00Z",
        "status": {"detailedState": "Final", "abstractGameState": "Final"},
        "teams": {
            "home": {"team": {"id": 147, "name": "New York Yankees"}, "score": 6},
            "away": {"team": {"id": 111, "name": "Boston Red Sox"}, "score": 4},
        },
    }

    def cached_json(key, url, params=None):
        if key == "mlb-teams":
            return {
                "teams": [
                    {"id": 147, "name": "New York Yankees", "teamName": "Yankees"},
                    {"id": 111, "name": "Boston Red Sox", "teamName": "Red Sox"},
                ]
            }
        return {
            "dates": [
                {
                    "games": [
                        event,
                    ]
                }
            ]
        }

    client._cached_json = cached_json
    result = client.mlb_public_stats_for_legs([leg])[leg.match]

    assert "MLB Stats API, 2026-06-01, Final" in result
    assert "New York Yankees 6–4 Boston Red Sox" in result
    assert "historical line result: won" in result
    assert "no calibrated market probability" in result


def test_nhl_provider_uses_verified_team_abbreviations_and_final_status():
    leg = _leg("Minnesota Wild v Chicago Blackhawks", "Total Goals", "Under 6.5")
    client = PublicLeagueStatsClient()
    event = {
        "gameDate": "2026-03-01",
        "gameState": "OFF",
        "homeTeam": {
            "abbrev": "MIN",
            "placeName": {"default": "Minnesota"},
            "commonName": {"default": "Wild"},
            "score": 2,
        },
        "awayTeam": {
            "abbrev": "CHI",
            "placeName": {"default": "Chicago"},
            "commonName": {"default": "Blackhawks"},
            "score": 3,
        },
    }

    def cached_json(key, url, params=None):
        if key == "nhl-standings":
            return {
                "standings": [
                    {
                        "teamAbbrev": {"default": "MIN"},
                        "teamName": {"default": "Minnesota Wild"},
                    },
                    {
                        "teamAbbrev": {"default": "CHI"},
                        "teamName": {"default": "Chicago Blackhawks"},
                    },
                ]
            }
        return {"games": [event]}

    client._cached_json = cached_json
    result = client.nhl_public_stats_for_legs([leg])[leg.match]

    assert "NHL public schedule, 2026-03-01, Final" in result
    assert "Minnesota Wild 2–3 Chicago Blackhawks" in result
    assert "historical line result: won" in result
    assert "calibrated probabilities unavailable" in result
