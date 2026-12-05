from __future__ import annotations

from datetime import datetime, timedelta, timezone

from src.ncaa_stats import BASE_URL, ESPNNCAABStatsClient


class FakeResponse:
    status_code = 200

    def __init__(self, payload):
        self.payload = payload

    def json(self):
        return self.payload


def _event(event_id, event_date, team_id, opponent_id, completed):
    return {
        "id": event_id,
        "date": event_date.isoformat(),
        "competitions": [
            {
                "status": {"type": {"completed": completed}},
                "competitors": [
                    {"id": str(team_id)},
                    {"id": str(opponent_id)},
                ],
            }
        ],
    }


def _summary(event_id):
    is_xavier = event_id.startswith("x")
    team_id = "1" if is_xavier else "2"
    opponent_id = f"opponent-{event_id}"
    index = int(event_id[1:])
    own_half = (40 if is_xavier else 35) + index
    opponent_half = 30 if is_xavier else 25
    own_final = (80 if is_xavier else 75) + index
    opponent_final = 70 if is_xavier else 65
    return {
        "header": {
            "competitions": [
                {
                    "competitors": [
                        {
                            "id": team_id,
                            "score": str(own_final),
                            "linescores": [{"displayValue": str(own_half)}],
                        },
                        {
                            "id": opponent_id,
                            "score": str(opponent_final),
                            "linescores": [{"displayValue": str(opponent_half)}],
                        },
                    ]
                }
            ]
        }
    }


def test_ncaab_recent_form_matches_teams_and_reports_half_stats():
    now = datetime.now(timezone.utc)
    directory = {
        "sports": [
            {
                "leagues": [
                    {
                        "teams": [
                            {"team": {"id": "1", "displayName": "Xavier Musketeers"}},
                            {"team": {"id": "2", "displayName": "Virginia Cavaliers"}},
                        ]
                    }
                ]
            }
        ]
    }
    home_events = [
        _event("target", now, "1", "2", False),
        *[
            _event(f"x{index}", now - timedelta(days=index + 1), "1", f"ox{index}", True)
            for index in range(5)
        ],
    ]
    away_events = [
        _event("target", now, "2", "1", False),
        *[
            _event(f"v{index}", now - timedelta(days=index + 1), "2", f"ov{index}", True)
            for index in range(5)
        ],
    ]

    def fake_get(url, params=None, timeout=None):
        if url == f"{BASE_URL}/teams":
            return FakeResponse(directory)
        if url == f"{BASE_URL}/teams/1/schedule":
            return FakeResponse({"events": home_events})
        if url == f"{BASE_URL}/teams/2/schedule":
            return FakeResponse({"events": away_events})
        if url == f"{BASE_URL}/summary":
            return FakeResponse(_summary(params["event"]))
        raise AssertionError(f"Unexpected ESPN URL: {url}")

    client = ESPNNCAABStatsClient(http_get=fake_get)
    note = client.recent_form_note(
        "Live Xavier Musketeers v Virginia Cavaliers",
        "1st Half - Over/Under",
    )

    assert note is not None
    assert "home 5, away 5" in note
    assert "Xavier Musketeers averaged 42.0 first-half points scored and 30.0 allowed" in note
    assert "Virginia Cavaliers averaged 37.0 scored and 25.0 allowed" in note
    assert "no calibrated market probability is available" in note
