from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest

from src.football_data import (
    FREE_EUROPEAN_LEAGUES,
    FootballDataClient,
    FootballDataError,
)


def match_record(
    kickoff: datetime,
    status: str = "SCHEDULED",
    competition_code: str = "PL",
) -> dict:
    return {
        "competition": {"name": "Premier League", "code": competition_code},
        "utcDate": kickoff.astimezone(timezone.utc).isoformat(),
        "homeTeam": {"name": "Home FC"},
        "awayTeam": {"name": "Away FC"},
        "status": status,
        "minute": 65 if status == "IN_PLAY" else None,
        "lastUpdated": "2026-11-27T11:00:00Z",
        "score": {"fullTime": {"home": 1, "away": 0}},
    }


def test_fixture_request_uses_documented_token_and_free_competition_filters():
    start = datetime(2026, 11, 27, 10, tzinfo=timezone.utc)
    end = start + timedelta(hours=4)
    response = type("Response", (), {
        "status_code": 200,
        "json": lambda self: {"matches": [match_record(start + timedelta(hours=1))]},
    })()

    with patch("src.football_data.requests.get", return_value=response) as get:
        fixtures = FootballDataClient("test-token").fixtures_between(start, end)

    assert len(fixtures) == 1
    assert fixtures[0].home_team == "Home FC"
    assert fixtures[0].as_dict()["score"] == "1-0"
    kwargs = get.call_args.kwargs
    assert kwargs["headers"] == {"X-Auth-Token": "test-token"}
    assert kwargs["params"] == {
        "dateFrom": "2026-11-27",
        "dateTo": "2026-11-27",
    }


def test_fixtures_are_filtered_to_requested_window_and_cached():
    start = datetime(2026, 11, 27, 10, tzinfo=timezone.utc)
    end = start + timedelta(hours=2)
    response = type("Response", (), {
        "status_code": 200,
        "json": lambda self: {
            "matches": [
                match_record(start - timedelta(minutes=1)),
                match_record(start + timedelta(minutes=1)),
                match_record(end),
            ]
        },
    })()

    with patch("src.football_data.requests.get", return_value=response) as get:
        client = FootballDataClient("test-token")
        first = client.fixtures_between(start, end)
        second = client.fixtures_between(start, end)

    assert len(first) == 1
    assert first == second
    get.assert_called_once()


def test_fixtures_exclude_competitions_outside_the_free_european_list():
    start = datetime(2026, 11, 27, 10, tzinfo=timezone.utc)
    response = type("Response", (), {
        "status_code": 200,
        "json": lambda self: {
            "matches": [
                match_record(start + timedelta(minutes=10), competition_code="PL"),
                match_record(start + timedelta(minutes=20), competition_code="BSA"),
            ]
        },
    })()

    with patch("src.football_data.requests.get", return_value=response):
        fixtures = FootballDataClient("test-token").fixtures_between(
            start, start + timedelta(hours=1)
        )

    assert [fixture.home_team for fixture in fixtures] == ["Home FC"]


def test_fixture_request_covers_both_utc_dates_when_window_crosses_midnight():
    start = datetime(2026, 11, 27, 23, tzinfo=timezone.utc)
    end = start + timedelta(hours=2)
    response = type("Response", (), {
        "status_code": 200,
        "json": lambda self: {
            "matches": [
                match_record(start + timedelta(minutes=30)),
                match_record(end),
            ]
        },
    })()

    with patch("src.football_data.requests.get", return_value=response) as get:
        fixtures = FootballDataClient("test-token").fixtures_between(start, end)

    assert len(fixtures) == 1
    assert get.call_args.kwargs["params"] == {
        "dateFrom": "2026-11-27",
        "dateTo": "2026-11-28",
    }


def test_missing_api_token_fails_with_setup_instructions():
    start = datetime.now(timezone.utc)

    with pytest.raises(FootballDataError, match="FOOTBALL_DATA_API_KEY"):
        FootballDataClient(None).fixtures_between(start, start + timedelta(hours=1))


def test_invalid_token_is_reported_without_hiding_provider_error():
    response = type("Response", (), {"status_code": 401})()
    start = datetime.now(timezone.utc)

    with (
        patch("src.football_data.requests.get", return_value=response),
        pytest.raises(FootballDataError, match="rejected the API token"),
    ):
        FootballDataClient("bad-token").fixtures_between(start, start + timedelta(hours=1))


def test_live_matches_only_returns_in_play_statuses():
    now = datetime(2026, 11, 27, 10, tzinfo=timezone.utc)
    response = type("Response", (), {
        "status_code": 200,
        "json": lambda self: {
            "matches": [
                match_record(now + timedelta(hours=1), "IN_PLAY"),
                match_record(now + timedelta(hours=2), "FINISHED"),
            ]
        },
    })()

    with patch("src.football_data.requests.get", return_value=response):
        fixtures = FootballDataClient("test-token").live_matches(now)

    assert len(fixtures) == 1
    assert fixtures[0].status == "IN_PLAY"
    assert fixtures[0].minute == 65
