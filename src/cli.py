from __future__ import annotations

import argparse
from typing import Sequence

from .chat_assistant import ChatAssistant
from .config import Config
from .scraper import BrowserBlockedError, SportyBetScraper


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="PayfoxXGamer Bot",
        description="Public-page mathematical screening for SportyBet Nigeria.",
    )
    parser.add_argument("--chat", action="store_true")
    parser.add_argument("--code", metavar="CODE")
    parser.add_argument("--pick-today", action="store_true")
    parser.add_argument("--pick-tomorrow", action="store_true")
    parser.add_argument("--pick-hours", type=int, metavar="N")
    parser.add_argument("--live-watch", action="store_true")
    parser.add_argument("--record-result", action="store_true")
    parser.add_argument("--performance", action="store_true")
    parser.add_argument("--live-count", type=int, default=5)
    parser.add_argument("--fallback-csv", metavar="PATH")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    config = Config()
    assistant = ChatAssistant(config)

    if args.chat:
        assistant.run()
    elif args.code:
        if args.fallback_csv:
            try:
                legs = assistant.scraper.read_csv(args.fallback_csv)
                assistant.print_verdict(args.code, legs)
            except Exception as error:
                print(f"Fallback failed: {error}")
                return 1
        else:
            assistant.screen_code(args.code)
    elif args.pick_today:
        assistant.custom_finder(5, "today")
    elif args.pick_tomorrow:
        assistant.custom_finder(5, "tomorrow")
    elif args.pick_hours is not None:
        if args.pick_hours < 1:
            parser.error("--pick-hours must be at least 1")
        assistant.custom_finder(5, "hours", args.pick_hours)
    elif args.live_watch:
        assistant.live_scanner(args.live_count)
    elif args.record_result:
        assistant.record_result()
    elif args.performance:
        assistant.show_performance()
    else:
        parser.print_help()
    return 0
