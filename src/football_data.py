from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import threading
import time

import requests


BASE_URL = "https://api.football-data.org/v4"
FREE_EUROPEAN_LEAGUES = (
    "PL", "PD", "SA", "BL1", "FL1", "DED", "CL", "ELC", "PPL", "EC"
)
LIVE_STATUSES = {"IN_PLAY", "PAUSED", "LIVE"}


class FootballDataError(RuntimeError):
    pass


@dataclass(frozen=True)
class Fixture:
    competition: str
    home_team: str
    away_team: str
    kickoff: datetime
    status: str
    score: str | None
    minute: int | None
    source_updated_at: str | None

    def as_dict(self) -> dict:
        return {
            "competition": self.competition,
            "home": self.home_team,
            "away": self.away_team,
            "kickoff": self.kickoff.isoformat(),
            "status": self.status,
            "score": self.score,
            "minute": self.minute,
            "source_updated_at": self.source_updated_at,
        }


class FootballDataClient:
    def __init__(self, api_key: str | None, cache_seconds: int = 60):
        self.api_key = api_key
        self.cache_seconds = cache_seconds
        self._cache: dict[tuple[str, str], tuple[float, list[Fixture]]] = {}
        self._cache_lock = threading.Lock()

    def fixtures_between(self, start: datetime, end: datetime) -> list[Fixture]:
        if start.tzinfo is None or end.tzinfo is None or start >= end:
            raise ValueError("Fixture range must use timezone-aware start and end times.")
        start_utc = start.astimezone(timezone.utc)
        end_utc = end.astimezone(timezone.utc)
        date_from = start_utc.date()
        date_to = end_utc.date()
        cache_key = (date_from.isoformat(), date_to.isoformat())
        now = time.monotonic()
        with self._cache_lock:
            cached = self._cache.get(cache_key)
            if cached and now - cached[0] < self.cache_seconds:
                fixtures = cached[1]
                return [
                    item for item in fixtures
                    if start_utc <= item.kickoff.astimezone(timezone.utc) < end_utc
                ]

        payload = self._request_matches(date_from.isoformat(), date_to.isoformat())
        matches = [
            match
            for match in payload
            if isinstance(match, dict)
            and isinstance(match.get("competition"), dict)
            and match["competition"].get("code") in FREE_EUROPEAN_LEAGUES
        ]
        fixtures = sorted(
            (self._parse_match(match) for match in matches),
            key=lambda item: item.kickoff,
        )
        with self._cache_lock:
            self._cache[cache_key] = (time.monotonic(), fixtures)
        return [
            item for item in fixtures
            if start_utc <= item.kickoff.astimezone(timezone.utc) < end_utc
        ]

    def live_matches(self, now: datetime | None = None) -> list[Fixture]:
        current = now or datetime.now(timezone.utc)
        if current.tzinfo is None:
            raise ValueError("Current time must be timezone-aware.")
        start = current.astimezone(timezone.utc).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        end = start + timedelta(days=1)
        fixtures = self.fixtures_between(start, end)
        return [fixture for fixture in fixtures if fixture.status in LIVE_STATUSES]

    def _request_matches(self, start_date: str, end_date: str) -> list[dict]:
        if not self.api_key:
            raise FootballDataError(
                "Football-data feed is not configured. Create an API token at "
                "football-data.org and set FOOTBALL_DATA_API_KEY in your local .env."
            )
        try:
            response = requests.get(
                f"{BASE_URL}/matches",
                headers={"X-Auth-Token": self.api_key},
                params={
                    "dateFrom": start_date,
                    "dateTo": end_date,
                },
                timeout=12,
            )
        except requests.RequestException as error:
            raise FootballDataError(f"Football-data request failed: {error}") from error

        if response.status_code == 401:
            raise FootballDataError("Football-data rejected the API token; check your .env value.")
        if response.status_code == 403:
            raise FootballDataError(
                "Football-data denied this feed. Check your account and plan coverage."
            )
        if response.status_code == 429:
            raise FootballDataError(
                "Football-data rate limit reached. Wait before requesting matches again."
            )
        if response.status_code >= 500:
            raise FootballDataError(
                f"Football-data is temporarily unavailable (HTTP {response.status_code})."
            )
        if response.status_code >= 400:
            raise FootballDataError(
                f"Football-data returned HTTP {response.status_code}."
            )
        try:
            data = response.json()
        except ValueError as error:
            raise FootballDataError("Football-data returned invalid JSON.") from error
        matches = data.get("matches") if isinstance(data, dict) else None
        if not isinstance(matches, list):
            raise FootballDataError("Football-data response did not contain a matches list.")
        return matches

    @staticmethod
    def _parse_match(data: dict) -> Fixture:
        try:
            competition = data["competition"]["name"]
            kickoff_text = data["utcDate"]
            home_team = data["homeTeam"]["name"]
            away_team = data["awayTeam"]["name"]
            status = data["status"]
        except (KeyError, TypeError) as error:
            raise FootballDataError("A match record was missing required fixture fields.") from error
        if not all(isinstance(value, str) and value for value in (
            competition, kickoff_text, home_team, away_team, status
        )):
            raise FootballDataError("A match record contained invalid fixture fields.")
        try:
            kickoff = datetime.fromisoformat(kickoff_text.replace("Z", "+00:00"))
            if kickoff.tzinfo is None:
                raise ValueError("kickoff timestamp has no timezone")
        except ValueError as error:
            raise FootballDataError("A match record had an invalid UTC kickoff timestamp.") from error

        score_data = data.get("score")
        if not isinstance(score_data, dict):
            score_data = {}
        full_time = score_data.get("fullTime")
        if not isinstance(full_time, dict):
            full_time = {}
        home_score = full_time.get("home")
        away_score = full_time.get("away")
        score = (
            f"{home_score}-{away_score}"
            if isinstance(home_score, int) and isinstance(away_score, int)
            else None
        )
        minute = data.get("minute")
        if not isinstance(minute, int):
            minute = None
        source_updated_at = data.get("lastUpdated")
        if not isinstance(source_updated_at, str):
            source_updated_at = None
        return Fixture(
            competition=competition,
            home_team=home_team,
            away_team=away_team,
            kickoff=kickoff,
            status=status,
            score=score,
            minute=minute,
            source_updated_at=source_updated_at,
        )
