from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import re
import threading
import time
from typing import Callable

import requests

from .math_models import LegResult


BASE_URL = (
    "https://site.api.espn.com/apis/site/v2/sports/"
    "basketball/mens-college-basketball"
)


class EspnStatsError(RuntimeError):
    pass


class EspnNcaabStatsClient:
    def __init__(
        self,
        cache_seconds: int = 300,
        http_get: Callable | None = None,
    ):
        self.cache_seconds = cache_seconds
        self.http_get = http_get or requests.get
        self._cache: dict[str, tuple[float, dict]] = {}
        self._cache_lock = threading.Lock()

    def public_stats_for_legs(self, legs: list[LegResult]) -> dict[str, str]:
        teams = self._get_teams()
        match_ids: dict[str, tuple[str, str]] = {}
        team_ids: set[str] = set()

        for leg in legs:
            participants = re.split(r"\s+v(?:s)?\.?\s+", leg.match, maxsplit=1, flags=re.I)
            if len(participants) != 2:
                continue
            home = self._find_team(participants[0], teams)
            away = self._find_team(participants[1], teams)
            if home and away and home["id"] != away["id"]:
                match_ids[leg.match] = (home["id"], away["id"])
                team_ids.update((home["id"], away["id"]))

        if not team_ids:
            return {}

        schedules = self._get_schedules(team_ids)
        evidence: dict[str, str] = {}
        for leg in legs:
            ids = match_ids.get(leg.match)
            if not ids:
                continue
            first_schedule = schedules.get(ids[0], {})
            event = self._find_match(first_schedule.get("events", []), set(ids))
            if event is None:
                second_schedule = schedules.get(ids[1], {})
                event = self._find_match(second_schedule.get("events", []), set(ids))
            if event is None:
                continue

            competition = self._competition(event)
            if competition is None:
                continue
            event_ids = {
                str(item.get("id"))
                for item in competition.get("competitors", [])
                if isinstance(item, dict) and item.get("id") is not None
            }
            if event_ids != set(ids):
                continue

            summary = self._cached_json(
                f"summary:{event.get('id', '')}",
                f"{BASE_URL}/summary",
                params={"event": str(event.get("id", ""))},
            )
            evidence[leg.match] = self._format_evidence(
                leg,
                event,
                competition,
                summary,
                ids,
                schedules,
            )
        return evidence

    def recent_form_note(self, match: str, market: str) -> str | None:
        if "1st half" not in market.lower():
            return None
        match = re.sub(r"^Live\s+", "", match, flags=re.I)
        participants = re.split(r"\s+v(?:s)?\.?\s+", match, maxsplit=1, flags=re.I)
        if len(participants) != 2:
            return None
        teams = self._get_teams()
        home = self._find_team(participants[0], teams)
        away = self._find_team(participants[1], teams)
        if not home or not away:
            return None
        team_ids = (home["id"], away["id"])
        schedules = self._get_schedules(set(team_ids))
        event = self._find_match(schedules[team_ids[0]].get("events", []), set(team_ids))
        if event is None:
            event = self._find_match(schedules[team_ids[1]].get("events", []), set(team_ids))
        if event is None:
            return None
        before_text = str(event.get("date", ""))
        try:
            before = datetime.fromisoformat(before_text.replace("Z", "+00:00"))
        except ValueError:
            return None
        form = self._recent_period_form(
            team_ids,
            (home["displayName"], away["displayName"]),
            schedules,
            before,
        )
        if form is None:
            return None
        return (
            f"{market}: {form}; no calibrated market probability is available"
        )

    def _get_teams(self) -> list[dict]:
        payload = self._cached_json(
            "teams",
            f"{BASE_URL}/teams",
            {"limit": 1000},
        )
        try:
            return [
                item["team"]
                for item in payload["sports"][0]["leagues"][0]["teams"]
                if isinstance(item, dict)
                and isinstance(item.get("team"), dict)
                and isinstance(item["team"].get("id"), str)
                and isinstance(item["team"].get("displayName"), str)
            ]
        except (KeyError, IndexError, TypeError) as error:
            raise EspnStatsError("ESPN returned an unexpected NCAA teams response.") from error

    def _get_schedules(self, team_ids: set[str]) -> dict[str, dict]:
        def load(team_id: str) -> tuple[str, dict]:
            payload = self._cached_json(
                f"schedule:{team_id}",
                f"{BASE_URL}/teams/{team_id}/schedule",
            )
            if not isinstance(payload.get("events"), list):
                raise EspnStatsError(
                    f"ESPN returned no team schedule for NCAA team {team_id}."
                )
            return team_id, payload

        with ThreadPoolExecutor(max_workers=6) as executor:
            return dict(executor.map(load, sorted(team_ids)))

    def _cached_json(self, key: str, url: str, params: dict | None = None) -> dict:
        now = time.monotonic()
        with self._cache_lock:
            cached = self._cache.get(key)
            if cached and now - cached[0] < self.cache_seconds:
                return cached[1]

        payload = self._get_json(url, params)
        with self._cache_lock:
            self._cache[key] = (time.monotonic(), payload)
        return payload

    def _get_json(self, url: str, params: dict | None = None) -> dict:
        try:
            response = self.http_get(url, params=params, timeout=15)
        except requests.RequestException as error:
            raise EspnStatsError(f"ESPN public stats request failed: {error}") from error
        if response.status_code >= 400:
            raise EspnStatsError(
                f"ESPN public stats returned HTTP {response.status_code}."
            )
        try:
            payload = response.json()
        except ValueError as error:
            raise EspnStatsError("ESPN returned invalid JSON for public stats.") from error
        if not isinstance(payload, dict):
            raise EspnStatsError("ESPN returned an invalid public stats response.")
        return payload

    @staticmethod
    def _normalize(value: str) -> str:
        value = re.sub(r"\([^)]*\)", " ", value.lower())
        value = re.sub(r"\buniversity\b", " ", value)
        return re.sub(r"[^a-z0-9]+", "", value)

    @classmethod
    def _find_team(cls, name: str, teams: list[dict]) -> dict | None:
        normalized = cls._normalize(name)
        for team in teams:
            aliases = (
                team.get("displayName", ""),
                f"{team.get('shortDisplayName', '')} {team.get('name', '')}",
                f"{team.get('location', '')} {team.get('name', '')}",
            )
            if any(cls._normalize(alias) == normalized for alias in aliases):
                return team
        return None

    @staticmethod
    def _competition(event: dict) -> dict | None:
        competitions = event.get("competitions")
        if not isinstance(competitions, list) or not competitions:
            return None
        competition = competitions[0]
        return competition if isinstance(competition, dict) else None

    @classmethod
    def _find_match(cls, events: list, team_ids: set[str]) -> dict | None:
        for event in events:
            if not isinstance(event, dict):
                continue
            competition = cls._competition(event)
            if competition is None:
                continue
            competitors = competition.get("competitors", [])
            event_team_ids = {
                str(item.get("id"))
                for item in competitors
                if isinstance(item, dict) and item.get("id") is not None
            }
            if event_team_ids == team_ids:
                return event
        return None

    @staticmethod
    def _score(competitor: dict) -> int | None:
        score = competitor.get("score")
        if isinstance(score, dict):
            score = score.get("displayValue", score.get("value"))
        try:
            return int(score)
        except (TypeError, ValueError):
            return None

    def _recent_form(self, schedule: dict, before: datetime) -> str:
        completed = self._completed_events(schedule, before)
        scores = []
        team_id = str(schedule.get("team", {}).get("id", ""))
        for _, competition in completed:
            for competitor in competition.get("competitors", []):
                if str(competitor.get("id")) != team_id:
                    continue
                own_score = self._score(competitor)
                opponent = next(
                    (
                        item
                        for item in competition.get("competitors", [])
                        if str(item.get("id")) != team_id
                    ),
                    None,
                )
                opponent_score = self._score(opponent) if opponent else None
                if own_score is not None and opponent_score is not None:
                    scores.append((own_score, opponent_score))
                break

        if not scores:
            return "recent full-game form unavailable"
        count = len(scores)
        scored = sum(item[0] for item in scores) / count
        allowed = sum(item[1] for item in scores) / count
        return (
            f"last {count} completed games: {scored:.1f} scored/"
            f"{allowed:.1f} allowed per game"
        )

    def _completed_events(self, schedule: dict, before: datetime) -> list[tuple[datetime, dict]]:
        completed = []
        for event in schedule.get("events", []):
            if not isinstance(event, dict):
                continue
            try:
                kickoff = datetime.fromisoformat(
                    str(event["date"]).replace("Z", "+00:00")
                )
            except (KeyError, TypeError, ValueError):
                continue
            if kickoff.tzinfo is None or kickoff >= before:
                continue
            competition = self._competition(event)
            if competition is None:
                continue
            status_type = (
                competition.get("status", {}).get("type", {})
                if isinstance(competition.get("status"), dict)
                else {}
            )
            if status_type.get("completed") and event.get("id"):
                completed.append((kickoff, competition, str(event["id"])))
        completed.sort(key=lambda item: item[0], reverse=True)
        return [(kickoff, competition) for kickoff, competition, _ in completed[:5]]

    def _recent_period_form(
        self,
        team_ids: tuple[str, str],
        team_names: tuple[str, str],
        schedules: dict[str, dict],
        before: datetime,
    ) -> str | None:
        recent_events: dict[str, list[str]] = {}
        for team_id in team_ids:
            completed = []
            for event in schedules[team_id].get("events", []):
                if not isinstance(event, dict) or not event.get("id"):
                    continue
                try:
                    kickoff = datetime.fromisoformat(
                        str(event["date"]).replace("Z", "+00:00")
                    )
                except (KeyError, TypeError, ValueError):
                    continue
                competition = self._competition(event)
                status_type = (
                    competition.get("status", {}).get("type", {})
                    if competition and isinstance(competition.get("status"), dict)
                    else {}
                )
                if (
                    kickoff.tzinfo is not None
                    and kickoff < before
                    and status_type.get("completed")
                ):
                    completed.append((kickoff, str(event["id"])))
            completed.sort(key=lambda item: item[0], reverse=True)
            recent_events[team_id] = [
                event_id for _, event_id in completed[:5]
            ]

        event_ids = {
            event_id
            for events in recent_events.values()
            for event_id in events
        }
        if not event_ids:
            return None

        def load_summary(event_id: str) -> tuple[str, dict]:
            return event_id, self._cached_json(
                f"summary:{event_id}",
                f"{BASE_URL}/summary",
                {"event": event_id},
            )

        with ThreadPoolExecutor(max_workers=6) as executor:
            summaries = dict(executor.map(load_summary, sorted(event_ids)))

        averages = []
        for team_id in team_ids:
            first_half_scores = []
            for event_id in recent_events[team_id]:
                summary_header = summaries[event_id].get("header", {})
                competitions = (
                    summary_header.get("competitions", [])
                    if isinstance(summary_header, dict)
                    else []
                )
                competition = (
                    competitions[0]
                    if competitions and isinstance(competitions[0], dict)
                    else {}
                )
                competitors = [
                    item
                    for item in competition.get("competitors", [])
                    if isinstance(item, dict)
                ]
                own = next(
                    (item for item in competitors if str(item.get("id")) == team_id),
                    None,
                )
                opponent = next(
                    (item for item in competitors if str(item.get("id")) != team_id),
                    None,
                )
                if own is None or opponent is None:
                    continue
                own_periods = own.get("linescores", [])
                opponent_periods = opponent.get("linescores", [])
                try:
                    own_score = int(own_periods[0]["displayValue"])
                    opponent_score = int(opponent_periods[0]["displayValue"])
                except (IndexError, KeyError, TypeError, ValueError):
                    continue
                first_half_scores.append((own_score, opponent_score))
            averages.append(first_half_scores)

        home, away = averages
        if not home and not away:
            return None
        parts = [f"home {len(home)}, away {len(away)}"]
        if home:
            scored = sum(score[0] for score in home) / len(home)
            allowed = sum(score[1] for score in home) / len(home)
            parts.append(
                f"{team_names[0]} averaged {scored:.1f} first-half points "
                f"scored and {allowed:.1f} allowed"
            )
        if away:
            scored = sum(score[0] for score in away) / len(away)
            allowed = sum(score[1] for score in away) / len(away)
            parts.append(
                f"{team_names[1]} averaged {scored:.1f} scored and "
                f"{allowed:.1f} allowed in first halves"
            )
        return "; ".join(parts)

    def _format_evidence(
        self,
        leg: LegResult,
        event: dict,
        competition: dict,
        summary: dict,
        team_ids: tuple[str, str],
        schedules: dict[str, dict],
    ) -> str:
        date_text = str(event.get("date", ""))
        try:
            kickoff = datetime.fromisoformat(date_text.replace("Z", "+00:00"))
            date_label = kickoff.date().isoformat()
        except ValueError:
            kickoff = datetime.now(timezone.utc)
            date_label = "date unavailable"

        competitors = competition.get("competitors", [])
        ordered = {
            str(item.get("id")): item
            for item in competitors
            if isinstance(item, dict)
        }
        team_names = [
            str(ordered.get(team_id, {}).get("team", {}).get("displayName", team_id))
            for team_id in team_ids
        ]
        scores = [self._score(ordered.get(team_id, {})) for team_id in team_ids]
        status_data = competition.get("status", {})
        status_type = (
            status_data.get("type", {})
            if isinstance(status_data, dict)
            else {}
        )
        status = status_type.get("detail") or status_data.get("displayClock") or "Status unavailable"
        details = [f"ESPN men's NCAA basketball, {date_label}, {status}"]

        summary_header = summary.get("header", {})
        summary_competitions = (
            summary_header.get("competitions", [])
            if isinstance(summary_header, dict)
            else []
        )
        summary_competition = (
            summary_competitions[0]
            if summary_competitions and isinstance(summary_competitions[0], dict)
            else {}
        )
        summary_competitors = {
            str(item.get("id")): item
            for item in summary_competition.get("competitors", [])
            if isinstance(item, dict)
        }
        half_scores = []
        for team_id in team_ids:
            linescores = summary_competitors.get(team_id, {}).get("linescores", [])
            first_half = linescores[0].get("displayValue") if linescores else None
            try:
                half_scores.append(int(first_half))
            except (TypeError, ValueError):
                half_scores = []
                break
        if len(half_scores) == 2:
            details.append(
                f"1st-half score {team_names[0]} {half_scores[0]}–"
                f"{half_scores[1]} {team_names[1]} "
                f"(total {sum(half_scores)})"
            )
        if all(score is not None for score in scores):
            details.append(
                f"final score {team_names[0]} {scores[0]}–"
                f"{scores[1]} {team_names[1]}"
            )
            status_type = (
                competition.get("status", {}).get("type", {})
                if isinstance(competition.get("status"), dict)
                else {}
            )
            if status_type.get("completed"):
                result = self._settled_total_result(
                    leg,
                    team_names,
                    scores,
                    half_scores,
                )
                if result:
                    details.append(result)
        before = kickoff if kickoff.tzinfo else kickoff.replace(tzinfo=timezone.utc)
        details.extend(
            self._recent_form(schedules[team_id], before)
            for team_id in team_ids
        )
        period_form = self._recent_period_form(
            team_ids,
            (team_names[0], team_names[1]),
            schedules,
            before,
        )
        if period_form:
            details.append(f"recent first-half form: {period_form}")
        details.append(
            "public scoring context only; not a calibrated probability or recommendation"
        )
        return "; ".join(details)

    @staticmethod
    def _settled_total_result(
        leg: LegResult,
        team_names: list[str],
        scores: list[int | None],
        half_scores: list[int],
    ) -> str | None:
        pick = re.search(r"\b(over|under)\s+(\d+(?:\.\d+)?)\b", leg.pick, re.I)
        if not pick:
            return None
        threshold = float(pick.group(2))
        direction = pick.group(1).lower()
        if "1st half" in leg.market.lower():
            if len(half_scores) != 2:
                return None
            actual = sum(half_scores)
            market_label = "first-half total"
        elif any(
            EspnNcaabStatsClient._normalize(team_name)
            in EspnNcaabStatsClient._normalize(leg.market)
            for team_name in team_names
        ):
            team_index = next(
                (
                    index
                    for index, team_name in enumerate(team_names)
                    if EspnNcaabStatsClient._normalize(team_name)
                    in EspnNcaabStatsClient._normalize(leg.market)
                ),
                None,
            )
            if team_index is None or scores[team_index] is None:
                return None
            actual = scores[team_index]
            market_label = f"{team_names[team_index]} team total"
        else:
            if any(score is None for score in scores):
                return None
            actual = sum(score for score in scores if score is not None)
            market_label = "full-game total"

        if actual == threshold:
            outcome = "push"
        elif (direction == "over" and actual > threshold) or (
            direction == "under" and actual < threshold
        ):
            outcome = "won"
        else:
            outcome = "lost"
        return (
            f"historical line result: {outcome} "
            f"({market_label} {actual} vs {pick.group(1)} {threshold:g})"
        )
