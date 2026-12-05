from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


load_dotenv()


@dataclass(frozen=True)
class Config:
    sportybet_url: str = os.getenv(
        "SPORTYBET_BASE_URL", "https://www.sportybet.com/ng/"
    )
    max_legs: int = int(os.getenv("MAX_LEGS", "6"))
    prematch_min_edge: float = float(os.getenv("PREMATCH_MIN_EDGE", "0.03"))
    live_min_edge: float = float(os.getenv("LIVE_MIN_EDGE", "0.05"))
    live_min_odds: float = float(os.getenv("LIVE_MIN_ODDS", "1.15"))
    live_max_odds: float = float(os.getenv("LIVE_MAX_ODDS", "2.00"))
    live_scan_interval_seconds: int = int(
        os.getenv("LIVE_SCAN_INTERVAL_SECONDS", "60")
    )
    twitter_scan_interval_seconds: int = int(
        os.getenv("TWITTER_SCAN_INTERVAL_SECONDS", "3600")
    )
    openai_api_key: str | None = os.getenv("OPENAI_API_KEY") or None
    anthropic_api_key: str | None = os.getenv("ANTHROPIC_API_KEY") or None
    football_data_api_key: str | None = os.getenv("FOOTBALL_DATA_API_KEY") or None
    db_path: Path = Path(os.getenv("SLIP_SCREENER_DB", "slip_screener.db"))
    screenshots_dir: Path = Path("screenshots")

