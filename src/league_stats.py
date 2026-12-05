from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import re
import threading
import time

import requests

from .math_models import LegResult


MLB_BASE_URL = "https://statsapi.mlb.com/api/v1"
NHL_BASE_URL = "https://api-web.nhle.com/v1"


class LeagueStatsError(RuntimeError):
    pass


class PublicLeagueStatsClient:
    def __init__(self, cache_seconds: int = 300):
        self.cache_seconds = cache_seconds
        self._cache: dict[str, tuple[float, dict]] = {}
        self._cache_lock = threading.Lock()

    def mlb_public_stats_for_legs(self, legs: list[LegResult]) -> dict[str, str]:
        team_payload = self._cached_json(
            "mlb-teams",
            f"{MLB_BASE_URL}/teams",
            {"sportId": 1, "season": datetime.now().year},
        )
        teams = team_payload.get("teams")
        if not isinstance(teams, list):
            raise LeagueStatsError("MLB Stats API returned no team directory.")
        matches, team_ids = self._resolve_mlb_matches(legs, teams)
        schedules = self._load_mlb_schedules(team_ids) if team_ids else {}
        evidence = {}
        for leg in legs:
            ids = matches.get(leg.match)
            if ids:
                event = self._find_mlb_match(
                    schedules.get(ids[0], []),
                    set(ids),
                )
                if event:
                    evidence[leg.match] = self._format_mlb_evidence(
                        leg,
                        event,
                        ids,
                        schedules,
                    )
        return evidence

    def nhl_public_stats_for_legs(self, legs: list[LegResult]) -> dict[str, str]:
        standings_payload = self._cached_json(
            "nhl-standings",
            f"{NHL_BASE_URL}/standings/now",
        )
        standings = standings_payload.get("standings")
        if not isinstance(standings, list):
            raise LeagueStatsError("NHL public feed returned no team standings.")
        matches, team_ids = self._resolve_nhl_matches(legs, standings)
        season = self._nhl_season()
        schedules = self._load_nhl_schedules(team_ids, season) if team_ids else {}
        evidence = {}
        for leg in legs:
            ids = matches.get(leg.match)
            if ids:
                event = self._find_nhl_match(
                    schedules.get(ids[0], []),
                    set(ids),
                )
                if event:
                    evidence[leg.match] = self._format_nhl_evidence(
                        leg,
                        event,
                        ids,
                        schedules,
                    )
        return evidence

    @staticmethod
    def _normalize(value: str) -> str:
        value = re.sub(r"\([^)]*\)", " ", value.lower())
        value = re.sub(r"^live\s+", "", value)
        return re.sub(r"[^a-z0-9]+", "", value)

    @classmethod
    def _find_name(cls, name: str, teams: list[dict], aliases: tuple[str, ...]) -> dict | None:
        normalized = cls._normalize(name)
        for team in teams:
            if any(
                cls._normalize(str(team.get(alias, ""))) == normalized
                for alias in aliases
            ):
                return team
        return None

    @classmethod
    def _resolve_mlb_matches(
        cls,
        legs: list[LegResult],
        teams: list,
    ) -> tuple[dict[str, tuple[str, str]], set[str]]:
        matches = {}
        team_ids = set()
        if not isinstance(teams, list):
            return matches, team_ids
        for leg in legs:
            participants = re.split(r"\s+v(?:s)?\.?\s+", leg.match, maxsplit=1, flags=re.I)
            if len(participants) != 2:
                continue
            home = cls._find_name(participants[0], teams, ("name", "teamName"))
            away = cls._find_name(participants[1], teams, ("name", "teamName"))
            if home and away and home.get("id") != away.get("id"):
                ids = (str(home["id"]), str(away["id"]))
                matches[leg.match] = ids
                team_ids.update(ids)
        return matches, team_ids

    @classmethod
    def _resolve_nhl_matches(
        cls,
        legs: list[LegResult],
        standings: list,
    ) -> tuple[dict[str, tuple[str, str]], set[str]]:
        matches = {}
        team_ids = set()
        if not isinstance(standings, list):
            return matches, team_ids
        teams = []
        for row in standings:
            if not isinstance(row, dict):
                continue
            abbreviation = row.get("teamAbbrev", {})
            team_name = row.get("teamName", {})
            if not isinstance(abbreviation, dict) or not isinstance(team_name, dict):
                continue
            team_abbrev = abbreviation.get("default")
            full_name = team_name.get("default")
            if isinstance(team_abbrev, str) and isinstance(full_name, str):
                teams.append(
                    {
                        "abbrev": team_abbrev,
                        "name": full_name,
                    }
                )
        for leg in legs:
            participants = re.split(r"\s+v(?:s)?\.?\s+", leg.match, maxsplit=1, flags=re.I)
            if len(participants) != 2:
                continue
            home = cls._find_name(participants[0], teams, ("name",))
            away = cls._find_name(participants[1], teams, ("name",))
            if home and away and home["abbrev"] != away["abbrev"]:
                ids = (home["abbrev"], away["abbrev"])
                matches[leg.match] = ids
                team_ids.update(ids)
        return matches, team_ids

    def _load_mlb_schedules(self, team_ids: set[str]) -> dict[str, list]:
        season = str(datetime.now().year)

        def load(team_id: str) -> tuple[str, list]:
            payload = self._cached_json(
                f"mlb-schedule:{season}:{team_id}",
                f"{MLB_BASE_URL}/schedule",
                {"sportId": 1, "teamId": team_id, "season": season},
            )
            events = []
            for date in payload.get("dates", []):
                events.extend(date.get("games", []))
            return team_id, events

        with ThreadPoolExecutor(max_workers=6) as executor:
            return dict(executor.map(load, sorted(team_ids)))

    def _load_nhl_schedules(
        self,
        team_ids: set[str],
        season: int,
    ) -> dict[str, list]:
        def load(team_id: str) -> tuple[str, list]:
            payload = self._cached_json(
                f"nhl-schedule:{season}:{team_id}",
                f"{NHL_BASE_URL}/club-schedule-season/{team_id}/{season}",
            )
            games = payload.get("games")
            if not isinstance(games, list):
                raise LeagueStatsError(
                    f"NHL returned no club schedule for team {team_id}."
                )
            return team_id, games

        with ThreadPoolExecutor(max_workers=6) as executor:
            return dict(executor.map(load, sorted(team_ids)))

    @staticmethod
    def _nhl_season(now: datetime | None = None) -> int:
        current = now or datetime.now()
        start_year = current.year if current.month >= 9 else current.year - 1
        return start_year * 10000 + start_year + 1

    @staticmethod
    def _find_mlb_match(events: list, team_ids: set[str]) -> dict | None:
        for event in events:
            teams = event.get("teams", {})
            event_ids = {
                str(teams.get(side, {}).get("team", {}).get("id"))
                for side in ("home", "away")
            }
            if event_ids == team_ids:
                return event
        return None

    @staticmethod
    def _find_nhl_match(events: list, team_ids: set[str]) -> dict | None:
        for event in events:
            event_ids = {
                str(event.get(side + "Team", {}).get("abbrev"))
                for side in ("home", "away")
            }
            if event_ids == team_ids:
                return event
        return None

    def _format_mlb_evidence(
        self,
        leg: LegResult,
        event: dict,
        team_ids: tuple[str, str],
        schedules: dict[str, list],
    ) -> str:
        teams = event.get("teams", {})
        home = teams.get("home", {})
        away = teams.get("away", {})
        home_name = home.get("team", {}).get("name", "Home")
        away_name = away.get("team", {}).get("name", "Away")
        home_score = home.get("score")
        away_score = away.get("score")
        status_data = event.get("status", {})
        status = (
            "Final"
            if status_data.get("abstractGameState") == "Final"
            else status_data.get("detailedState", "Status unavailable")
        )
        date = str(event.get("gameDate", ""))[:10] or "date unavailable"
        details = [f"MLB Stats API, {date}, {status}"]
        if isinstance(home_score, int) and isinstance(away_score, int):
            score_label = "final score" if status == "Final" else "score"
            details.append(
                f"{score_label} {home_name} {home_score}–{away_score} {away_name}"
            )
            home_id = str(home.get("team", {}).get("id"))
            away_id = str(away.get("team", {}).get("id"))
            details.append(
                self._recent_mlb_form(
                    schedules[home_id], home_id, event, home_name
                )
            )
            details.append(
                self._recent_mlb_form(
                    schedules[away_id], away_id, event, away_name
                )
            )
            if status.lower() == "final":
                result = self._settled_result(
                    leg,
                    (home_name, away_name),
                    (home_score, away_score),
                    "full-game total",
                )
                if result:
                    details.append(result)
        else:
            details.append("final score not posted")
        details.append(
            "MLB scores and recent run form only; no calibrated market probability"
        )
        return "; ".join(details)

    @staticmethod
    def _recent_mlb_form(
        events: list,
        team_id: str,
        target: dict,
        team_name: str,
    ) -> str:
        target_date = str(target.get("gameDate", ""))[:10]
        results = []
        previous = sorted(
            (
                item
                for item in events
                if str(item.get("gameDate", ""))[:10] < target_date
                and item.get("status", {}).get("abstractGameState") == "Final"
            ),
            key=lambda item: item.get("gameDate", ""),
            reverse=True,
        )[:5]
        for event in previous:
            teams = event.get("teams", {})
            own = next(
                (
                    teams.get(side, {})
                    for side in ("home", "away")
                    if str(teams.get(side, {}).get("team", {}).get("id")) == team_id
                ),
                None,
            )
            opponent = teams.get("away" if own is teams.get("home") else "home", {}) if own else {}
            own_score = own.get("score") if own else None
            opponent_score = opponent.get("score")
            if isinstance(own_score, int) and isinstance(opponent_score, int):
                results.append((own_score, opponent_score))
        if not results:
            return f"{team_name}: recent completed-game form unavailable"
        scored = sum(item[0] for item in results) / len(results)
        allowed = sum(item[1] for item in results) / len(results)
        return (
            f"{team_name}: last {len(results)} games averaged "
            f"{scored:.1f} runs scored/{allowed:.1f} allowed"
        )

    def _format_nhl_evidence(
        self,
        leg: LegResult,
        event: dict,
        team_ids: tuple[str, str],
        schedules: dict[str, list],
    ) -> str:
        home = event.get("homeTeam", {})
        away = event.get("awayTeam", {})
        home_name = self._nhl_name(home)
        away_name = self._nhl_name(away)
        home_score = home.get("score")
        away_score = away.get("score")
        state = str(event.get("gameState", ""))
        status = "Final" if state in {"OFF", "FINAL"} else state or "Status unavailable"
        date = str(event.get("gameDate", "")) or "date unavailable"
        details = [f"NHL public schedule, {date}, {status}"]
        if isinstance(home_score, int) and isinstance(away_score, int):
            score_label = "final score" if state in {"OFF", "FINAL"} else "score"
            details.append(
                f"{score_label} {home_name} {home_score}–{away_score} {away_name}"
            )
            home_id = str(home.get("abbrev"))
            away_id = str(away.get("abbrev"))
            details.append(
                self._recent_nhl_form(
                    schedules[home_id], home_id, event, home_name
                )
            )
            details.append(
                self._recent_nhl_form(
                    schedules[away_id], away_id, event, away_name
                )
            )
            if state in {"OFF", "FINAL"}:
                result = self._settled_result(
                    leg,
                    (home_name, away_name),
                    (home_score, away_score),
                    "full-game total",
                )
                if result:
                    details.append(result)
        elif isinstance(home.get("sog"), int) and isinstance(away.get("sog"), int):
            details.append(
                f"shots on goal {home_name} {home['sog']}–{away['sog']} {away_name}"
            )
        details.append(
            "NHL score and recent goal form only; period/player markets and calibrated probabilities unavailable"
        )
        return "; ".join(details)

    @staticmethod
    def _nhl_name(team: dict) -> str:
        place = team.get("placeName", {})
        common = team.get("commonName", {})
        city = place.get("default", "") if isinstance(place, dict) else ""
        name = common.get("default", "") if isinstance(common, dict) else ""
        return f"{city} {name}".strip() or str(team.get("abbrev", "Team"))

    @staticmethod
    def _recent_nhl_form(
        events: list,
        team_id: str,
        target: dict,
        team_name: str,
    ) -> str:
        target_date = str(target.get("gameDate", ""))
        previous = sorted(
            (
                item
                for item in events
                if str(item.get("gameDate", "")) < target_date
                and item.get("gameState") in {"OFF", "FINAL"}
            ),
            key=lambda item: item.get("gameDate", ""),
            reverse=True,
        )[:5]
        results = []
        for event in previous:
            own = next(
                (
                    event.get(side + "Team", {})
                    for side in ("home", "away")
                    if str(event.get(side + "Team", {}).get("abbrev")) == team_id
                ),
                None,
            )
            opponent = (
                event.get("awayTeam" if own is event.get("homeTeam") else "homeTeam", {})
                if own
                else {}
            )
            own_score = own.get("score") if own else None
            opponent_score = opponent.get("score")
            if isinstance(own_score, int) and isinstance(opponent_score, int):
                results.append((own_score, opponent_score))
        if not results:
            return f"{team_name}: recent completed-game form unavailable"
        scored = sum(item[0] for item in results) / len(results)
        allowed = sum(item[1] for item in results) / len(results)
        return (
            f"{team_name}: last {len(results)} games averaged "
            f"{scored:.1f} goals scored/{allowed:.1f} allowed"
        )

    @staticmethod
    def _settled_result(
        leg: LegResult,
        team_names: tuple[str, str],
        scores: tuple[int, int],
        total_label: str,
    ) -> str | None:
        pick = re.search(r"\b(over|under)\s+(\d+(?:\.\d+)?)\b", leg.pick, re.I)
        if not pick:
            return None
        if "period" in leg.market.lower() or "1st " in leg.market.lower():
            return None
        threshold = float(pick.group(2))
        direction = pick.group(1).lower()
        team_total_index = next(
            (
                index
                for index, name in enumerate(team_names)
                if PublicLeagueStatsClient._normalize(name)
                in PublicLeagueStatsClient._normalize(leg.market)
            ),
            None,
        )
        if team_total_index is None:
            actual = sum(scores)
            market_label = total_label
        else:
            actual = scores[team_total_index]
            market_label = f"{team_names[team_total_index]} team total"
        outcome = (
            "push"
            if actual == threshold
            else (
                "won"
                if (direction == "over" and actual > threshold)
                or (direction == "under" and actual < threshold)
                else "lost"
            )
        )
        return (
            f"historical line result: {outcome} "
            f"({market_label} {actual} vs {pick.group(1)} {threshold:g})"
        )

    def _cached_json(
        self,
        key: str,
        url: str,
        params: dict | None = None,
    ) -> dict:
        now = time.monotonic()
        with self._cache_lock:
            cached = self._cache.get(key)
            if cached and now - cached[0] < self.cache_seconds:
                return cached[1]
        try:
            response = requests.get(url, params=params, timeout=15)
        except requests.RequestException as error:
            raise LeagueStatsError(f"Public league stats request failed: {error}") from error
        if response.status_code >= 400:
            raise LeagueStatsError(
                f"Public league stats returned HTTP {response.status_code}."
            )
        try:
            payload = response.json()
        except ValueError as error:
            raise LeagueStatsError("Public league stats returned invalid JSON.") from error
        if not isinstance(payload, dict):
            raise LeagueStatsError("Public league stats response was not an object.")
        with self._cache_lock:
            self._cache[key] = (time.monotonic(), payload)
        return payload
