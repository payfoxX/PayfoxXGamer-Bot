from __future__ import annotations

import re
import sys
from dataclasses import replace
from datetime import datetime, timedelta, timezone

from .config import Config
from .db import Database
from .football_data import FootballDataClient, FootballDataError
from .llm import match_feedback
from .math_models import (
    LegResult,
    fractional_kelly,
    is_leading_live_pick,
    whole_slip_probabilities,
    score_slip,
)
from .scraper import BrowserBlockedError, SportyBetScraper
from .slip_fixer import weak_leg_names
from .twitter_monitor import extract_booking_codes


NIGERIA_TIMEZONE = timezone(timedelta(hours=1))


def parse_chat_command(text: str) -> dict:
    lowered = text.strip().lower()
    raw_tokens = [
        token for token in re.split(r"[\s,;]+", text.strip().upper()) if token
    ]
    if raw_tokens and all(re.fullmatch(r"[A-Z0-9]{6}", token) for token in raw_tokens):
        if len(raw_tokens) > 1:
            return {"type": "code_batch", "codes": list(dict.fromkeys(raw_tokens))}
        return {"type": "code", "code": raw_tokens[0]}
    explicit_code_match = re.search(
        r"\b(?:code|booking|slip|scan)\b\s*(?:is|:)?\s*([A-Z0-9]{6})\b",
        text,
        re.I,
    )
    code_value = explicit_code_match.group(1).upper() if explicit_code_match else None
    if not code_value:
        candidates = re.findall(r"\b([A-Z0-9]{6})\b", text.upper())
        code_value = next(
            (
                candidate
                for candidate in candidates
                if any(character.isdigit() for character in candidate)
            ),
            None,
        )
    result: dict = {"type": "unknown", "text": text.strip()}

    if re.search(r"\b(chat|menu|help)\b", lowered):
        result["type"] = "menu"
    elif re.search(r"\b(fix|re-?scan|weak|remove)\b", lowered) and code_value:
        result.update(type="fix", code=code_value)
    elif re.search(r"\b(code|booking|slip|scan)\b", lowered) and code_value:
        result.update(type="code", code=code_value)
    elif re.search(r"\b(live)\b", lowered) and re.search(r"\b(pick|scan|game)\b", lowered):
        count_match = re.search(r"\b(\d+)\b", lowered)
        result.update(type="live", count=int(count_match.group(1)) if count_match else 5)
    elif re.search(r"\b(twitter|x\.com|post|code)\b", lowered):
        codes = extract_booking_codes(text)
        result.update(type="twitter", codes=codes)
    elif re.search(r"\bstake\b", lowered):
        result["type"] = "stake"
        result["bankroll"] = _find_bankroll(lowered)
    elif re.search(r"\b(today|tomorrow|hours|today and tomorrow)\b", lowered):
        result["type"] = "finder"
        count_match = re.search(r"\b(\d+)\b", lowered)
        result["count"] = int(count_match.group(1)) if count_match else 5
        if "tomorrow" in lowered:
            result["window"] = "tomorrow"
        elif "hours" in lowered:
            hours_match = re.search(r"\b(\d+)\s*(?:hour|hr)\b", lowered)
            result["window"] = "hours"
            result["hours"] = int(hours_match.group(1)) if hours_match else 6
        else:
            result["window"] = "today"
    elif re.search(r"\b(performance|win rate|clv)\b", lowered):
        result["type"] = "performance"
    elif re.search(r"\b(record|outcome|result)\b", lowered):
        result["type"] = "record"
    elif re.search(r"\b(match|form|injury|h2h|odd)\b", lowered):
        result["type"] = "feedback"
    return result


def _find_bankroll(text: str) -> float | None:
    match = re.search(r"(?:ngn|₦|naira)?\s*([0-9][0-9,]*(?:\.[0-9]+)?)", text)
    if not match:
        return None
    try:
        return float(match.group(1).replace(",", ""))
    except ValueError:
        return None


class ChatAssistant:
    def __init__(self, config: Config):
        self.config = config
        self.database = Database(config.db_path)
        self.scraper = SportyBetScraper(config)
        self.football_data = FootballDataClient(config.football_data_api_key)

    def run(self) -> None:
        print("PayfoxXGamer Bot - Mathematical Advice Only")
        print("Paper Mode is on. Never place bets, log in, or enter payment details.")
        print("0. Print menu")
        print("1. Fix My Slip & Re-Scan")
        print("2. Custom Game Finder")
        print("3. Stake & Bankroll Advisor")
        print("4. AI Match Feedback & Scouting")
        print("5. Live Match Scanner (score-only free feed)")
        print("6. Record result")
        print("7. Performance")
        print("8. Quit")

        while True:
            text = input("\nChoose a number or type a request: ").strip()
            if text in {"8", "quit", "exit"}:
                print("Goodbye.")
                break
            if text in {"0", "menu", "help"}:
                self.run()
                return
            if text == "1":
                self.fix_slip()
                continue
            if text == "2":
                self.custom_finder()
                continue
            if text == "3":
                self.stake_advisor()
                continue
            if text == "4":
                question = input("What match or odd do you want checked? ").strip()
                print(
                    match_feedback(
                        question,
                        self.config.openai_api_key,
                        self.config.anthropic_api_key,
                    )
                )
                continue
            if text == "5":
                self.live_scanner()
                continue
            if text == "6":
                self.record_result()
                continue
            if text == "7":
                self.show_performance()
                continue

            parsed = parse_chat_command(text)
            if parsed["type"] in {"code", "fix"}:
                self.screen_code(parsed["code"])
            elif parsed["type"] == "live":
                self.live_scanner(parsed["count"])
            elif parsed["type"] == "finder":
                self.custom_finder(
                    parsed["count"], parsed["window"], parsed.get("hours")
                )
            elif parsed["type"] == "stake":
                self.stake_advisor(parsed.get("bankroll"))
            elif parsed["type"] == "feedback":
                print(match_feedback(text, self.config.openai_api_key, self.config.anthropic_api_key))
            elif parsed["type"] == "twitter":
                self.scan_twitter_codes(parsed["codes"])
            elif parsed["type"] == "performance":
                self.show_performance()
            elif parsed["type"] == "record":
                self.record_result()
            else:
                print(
                    "I didn't understand that. Type a menu number or use "
                    "'scan code G5Z38T', 'live games 5', or 'games today'."
                )

    def screen_code(self, code: str) -> list[LegResult]:
        print(f"Scanning public SportyBet page for booking code {code}...")
        try:
            legs = self.scraper.load_booking_code(code)
        except (BrowserBlockedError, ValueError) as error:
            print(f"BLOCKED/UNAVAILABLE: {error}")
            if not sys.stdin.isatty():
                print(
                    "No fallback CSV prompt is available in non-interactive mode. "
                    "Use --chat or rerun with --fallback-csv PATH."
                )
                return []
            try:
                csv_path = input(
                    "Enter a CSV fallback path (or press Enter to paste none): "
                ).strip()
            except EOFError:
                print(
                    "No interactive fallback was available. "
                    "Use --chat or rerun with --fallback-csv PATH."
                )
                return []
            if csv_path:
                try:
                    legs = self.scraper.read_csv(csv_path)
                except Exception as csv_error:
                    print(f"Fallback failed: {csv_error}")
                    return []
            else:
                print(
                    "CSV example: match,market,pick,odds,status,minute,score,"
                    "probability,edge,data_complete,verdict,reason"
                )
                return []
        return self.print_verdict(code, legs)

    def print_verdict(
        self,
        reference: str,
        legs: list[LegResult],
    ) -> list[LegResult]:
        print(
            "\nMatch | Bet | Status/Minute | My P | Implied P | "
            "Edge | Verdict | Reason"
        )
        print("-" * 110)
        for leg in legs:
            my_probability = f"{leg.probability:.1%}" if leg.probability is not None else "N/A"
            edge = f"{leg.edge:+.1%}" if leg.edge is not None else "N/A"
            implied = (
                f"{leg.implied_probability:.1%}"
                if leg.implied_probability is not None
                else "N/A"
            )
            odds = f"{leg.odds:.2f}" if leg.odds is not None else "Unavailable"
            minute = f"{leg.minute}'" if leg.minute is not None else "-"
            status = f"{leg.status} {minute}".strip()
            print(
                f"{leg.match} | {leg.market} {leg.pick} | {status} | "
                f"{my_probability} | {implied} | "
                f"{edge} | {leg.verdict} | {leg.reason}"
            )

        model_product, implied_product = whole_slip_probabilities(legs)
        model_text = f"{model_product:.2%}" if model_product is not None else "N/A"
        implied_text = f"{implied_product:.2%}" if implied_product is not None else "N/A"
        print(
            f"\nWhole-slip probability: {model_text} "
            f"(leg product) | Slip implied probability: {implied_text}"
        )
        score, verdict = score_slip(
            legs,
            self.config.max_legs,
            self.config.prematch_min_edge,
            self.config.live_min_edge,
        )
        weak = weak_leg_names(
            legs,
            self.config.max_legs,
            self.config.prematch_min_edge,
            self.config.live_min_edge,
        )
        print(f"\n{verdict}")
        if weak:
            print("Exact weak/negative-edge/low-data legs to remove:")
            for match in weak:
                print(f"- {match}")
        print(
            "\nBooking code / matches to enter yourself:",
            reference,
            "|",
            "; ".join(f"{leg.match} - {leg.market} {leg.pick}" for leg in legs),
        )
        print(
            "100/100 means all configured rules passed, not a guaranteed win. "
            "Stay in Paper Mode first and stake only what you can afford to lose."
        )
        self.database.log_screening(
            "slip",
            reference,
            verdict,
            score,
            "; ".join(f"{leg.match}|{leg.market}|{leg.pick}" for leg in legs),
        )
        return legs

    def fix_slip(self) -> None:
        code = input("Enter the first 6-character booking code: ").strip()
        legs = self.screen_code(code)
        if not legs:
            return
        weak = weak_leg_names(
            legs,
            self.config.max_legs,
            self.config.prematch_min_edge,
            self.config.live_min_edge,
        )
        print("\nRemove the legs listed above on SportyBet, then create a new slip.")
        updated = input("Enter the new 6-character booking code: ").strip()
        self.screen_code(updated)

    def custom_finder(
        self,
        count: int = 5,
        window: str = "today",
        hours: int | None = None,
    ) -> None:
        print(
            f"Custom finder: {window}"
            + (f" for the next {hours} hours" if hours is not None else "")
            + f", requesting at most {count} fixtures."
        )
        now = datetime.now(NIGERIA_TIMEZONE)
        if window == "today":
            start = now.replace(hour=0, minute=0, second=0, microsecond=0)
            end = start + timedelta(days=1)
        elif window == "tomorrow":
            start = now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
            end = start + timedelta(days=1)
        else:
            start = now
            end = now + timedelta(hours=hours or 6)
        try:
            fixtures = self.football_data.fixtures_between(start, end)
        except FootballDataError as error:
            print(f"Fixture feed unavailable: {error}")
            csv_path = (
                input("CSV fallback path (leave blank to stop): ").strip()
                if sys.stdin.isatty()
                else ""
            )
            if not csv_path:
                print("No fixtures loaded; no picks were invented.")
                return
            legs = self.scraper.read_csv(csv_path)
        else:
            if not fixtures:
                print("No supported fixtures found in that time window.")
                return
            print("Football-data.org free-tier fixtures; scores may be delayed.")
            for fixture in fixtures[:count]:
                kickoff = fixture.kickoff.astimezone(NIGERIA_TIMEZONE).strftime(
                    "%Y-%m-%d %H:%M"
                )
                print(
                    f"{fixture.competition} | {fixture.home_team} v "
                    f"{fixture.away_team} | {kickoff} Nigeria time | {fixture.status}"
                )
            print(
                "Fixtures only: the free feed has no SportyBet odds or advanced "
                "statistics, so it makes no betting recommendations."
            )
            return
        qualifying = [
            leg for leg in legs
            if leg.data_complete
            and leg.edge is not None
            and leg.probability is not None
            and leg.odds is not None
            and leg.edge >= self.config.prematch_min_edge
        ][:count]
        if not qualifying:
            print("NONE QUALIFY.")
            return
        for leg in qualifying:
            stake = fractional_kelly(
                leg.probability or leg.edge + leg.implied_probability,
                leg.odds,
                bankroll=0,
            )
            print(
                f"{leg.match} | {leg.status} | {leg.market} {leg.pick} | "
                f"Odds {leg.odds:.2f} | Score 25/25 rules or 100/100 slip | "
                f"Stake: enter bankroll"
            )
        print(
            "No pick is guaranteed. Leading teams can still draw or lose. "
            "Stake only what you can afford to lose."
        )

    def stake_advisor(self, bankroll: float | None = None) -> None:
        if bankroll is None:
            bankroll_text = input("Enter total bankroll in Naira: ").strip()
            try:
                bankroll = float(bankroll_text.replace(",", "").replace("₦", ""))
            except ValueError:
                print("Please enter a valid Naira amount.")
                return
        probability_text = input("Enter your model probability (example 55%): ").strip()
        odds_text = input("Enter decimal odds (example 1.80): ").strip()
        try:
            probability = float(probability_text.replace("%", "")) / 100
            odds = float(odds_text)
            stake = fractional_kelly(probability, odds, bankroll)
        except ValueError as error:
            print(f"Invalid input: {error}")
            return
        print(f"Conservative Naira stake (25% Kelly, 2% cap): ₦{stake:,.2f}")

    def live_scanner(self, count: int = 5) -> None:
        count = max(1, min(count, 20))
        print(
            f"Live Match Scanner: requesting at most {count} results. "
            "The free football-data feed may be delayed and has no betting odds."
        )
        try:
            fixtures = self.football_data.live_matches(datetime.now(NIGERIA_TIMEZONE))
        except FootballDataError as error:
            print(f"Live score feed unavailable: {error}")
            csv_path = (
                input("Live CSV fallback path (leave blank to stop): ").strip()
                if sys.stdin.isatty()
                else ""
            )
            if not csv_path:
                print("No live data loaded; no picks were invented.")
                return
            legs = self.scraper.read_csv(csv_path)
        else:
            if not fixtures:
                print("No in-play matches found in supported competitions.")
                return
            print("Football-data.org free-tier scores may be delayed:")
            for fixture in fixtures[:count]:
                score = fixture.score or "Score unavailable"
                minute = f" | {fixture.minute}'" if fixture.minute is not None else ""
                print(
                    f"{fixture.competition} | {fixture.home_team} "
                    f"{score} {fixture.away_team} | {fixture.status}{minute}"
                )
            print(
                "Scores only: no SportyBet odds or advanced statistics are available, "
                "so no betting recommendations are produced."
            )
            return
        qualifying = [
            leg for leg in legs
            if leg.status.lower().startswith("live")
            and is_leading_live_pick(leg)
            and leg.minute is not None
            and 55 <= leg.minute <= 80
            and leg.data_complete
            and leg.probability is not None
            and leg.odds is not None
            and leg.implied_probability is not None
            and leg.edge is not None
            and leg.edge >= self.config.live_min_edge
            and self.config.live_min_odds <= leg.odds <= self.config.live_max_odds
        ][:count]
        if not qualifying:
            print("NONE QUALIFY.")
        for leg in qualifying:
            fair_odds = 1 / leg.probability if leg.probability else leg.odds
            print(
                f"{leg.match} | {leg.minute}' {leg.status} | "
                f"{leg.market} {leg.pick} | Odds {leg.odds:.2f} | "
                f"My P {leg.probability:.1%} | "
                f"Implied P {leg.implied_probability:.1%} | "
                f"Edge {leg.edge:+.1%}"
            )
            print("Rule Score /10: 10")
            print(
                f"WHEN TO PICK: Pick now only while odds stay at or above "
                f"{leg.odds:.2f} (my fair odds are {fair_odds:.2f}). "
                f"If odds drop below {leg.odds:.2f}, skip."
            )
            self.database.log_live_alert(
                leg.match,
                leg.minute or 0,
                leg.score or "Unavailable",
                leg.market,
                leg.pick,
                leg.odds,
                leg.probability or 0,
                leg.edge or 0,
                10,
            )
        print("A leading team can still draw or lose. Stake only what you can afford to lose.")

    def record_result(self) -> None:
        screening_id_text = input("Screening ID (optional): ").strip()
        match_name = input("Match name: ").strip()
        market = input("Market: ").strip()
        pick = input("Pick: ").strip()
        initial = float(input("Initial odds: ").strip())
        closing = float(input("Closing odds: ").strip())
        outcome = input("Outcome (win/loss/push/void): ").strip().lower()
        self.database.record_result(
            int(screening_id_text) if screening_id_text else None,
            match_name,
            market,
            pick,
            initial,
            closing,
            outcome,
        )
        print("Result recorded.")

    def show_performance(self) -> None:
        performance = self.database.performance()
        overall = performance["overall"]
        bets = overall["bets"] or 0
        resolved = overall["resolved"] or 0
        wins = overall["wins"] or 0
        losses = overall["losses"] or 0
        clv = overall["clv"]
        win_rate = wins / resolved if resolved else 0
        print(f"Recorded bets: {bets}")
        print(f"Resolved results: {resolved}")
        print(f"Win rate (wins / resolved): {win_rate:.1%}")
        print(f"Wins: {wins} | Losses: {losses}")
        print(f"Average relative CLV: {clv:+.2%}" if clv is not None else "CLV: N/A")
        for row in performance["by_market"]:
            market_wins = row["wins"] or 0
            market_bets = row["bets"]
            market_resolved = row["resolved"] or 0
            market_win_rate = market_wins / market_resolved if market_resolved else 0
            print(
                f"{row['market']}: {market_wins}/{market_resolved} resolved "
                f"({market_win_rate:.1%}), {market_bets} recorded"
            )

    def scan_twitter_codes(self, codes: list[str]) -> None:
        if not codes:
            print("No today-only booking codes were found.")
            return
        print("Today's public-code scan:")
        for code in codes:
            print(f"- Screening {code}")
            self.screen_code(code)
