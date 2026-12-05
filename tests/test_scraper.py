from src.config import Config
from src.scraper import (
    SportyBetScraper,
    _tesseract_command,
    extract_screenshot_bet_builders,
    extract_screenshot_selections,
)


class FakeLocator:
    def __init__(self, value):
        self.value = value
        self.first = self

    def count(self):
        return int(bool(self.value))

    def inner_text(self, timeout=None):
        return self.value


class FakeItem:
    def __init__(self, match, pick, market, odds):
        self.fields = {
            ".m-item-team": match,
            ".m-item-play": pick,
            ".m-item-market": market,
            ".m-item-odds": odds,
        }

    def locator(self, selector):
        return FakeLocator(self.fields[selector])

    def inner_text(self, timeout=None):
        return "\n".join(self.fields.values())


class FakeCandidates:
    def __init__(self, items):
        self.items = items

    def count(self):
        return len(self.items)

    def nth(self, index):
        return self.items[index]


class FakePage:
    def __init__(self, items):
        self.items = items

    def wait_for_timeout(self, _):
        pass

    def locator(self, selector):
        if selector == "body":
            return FakeLocator("Betslip")
        if selector == ".m-list > .m-item":
            return FakeCandidates(self.items)
        raise AssertionError(f"Unexpected selector: {selector}")


def test_extracts_sportybet_betslip_rows_and_unavailable_odds():
    page = FakePage(
        [
            FakeItem(
                "Nottingham Forest v Chelsea",
                "Away (0:2)",
                "Handicap 0:2",
                "1.20",
            ),
            FakeItem(
                "FK Ural Yekaterinburg v PFK Arsenal Tula",
                "Away (0:3)",
                "Handicap 0:3",
                "Unavailable",
            ),
        ]
    )

    legs = SportyBetScraper(Config())._extract_selection_rows(page)

    assert len(legs) == 2
    assert legs[0].match == "Nottingham Forest v Chelsea"
    assert legs[0].pick == "Away (0:2)"
    assert legs[0].market == "Handicap 0:2"
    assert legs[0].odds == 1.2
    assert legs[0].implied_probability == 1 / 1.2
    assert legs[1].status == "Unavailable"
    assert legs[1].odds is None
    assert legs[1].implied_probability is None
    assert all(leg.verdict == "NOT ENOUGH DATA" for leg in legs)


def test_no_betslip_rows_fails_explicitly():
    import pytest

    from src.scraper import BrowserBlockedError

    with pytest.raises(BrowserBlockedError, match="No selections were extracted"):
        SportyBetScraper(Config())._extract_selection_rows(FakePage([]))


def test_candidate_csv_derives_edge_and_parses_nigeria_kickoff():
    csv_text = (
        "match,market,pick,odds,status,probability,data_complete,kickoff\n"
        "Team A v Team B,1X2,Home,2.0,Prematch,0.6,true,2026-11-27T18:00:00\n"
    )

    leg = SportyBetScraper(Config()).read_csv_text(csv_text)[0]

    assert round(leg.edge, 8) == 0.1
    assert leg.implied_probability == 0.5
    assert leg.data_complete is True
    assert leg.kickoff.isoformat() == "2026-11-27T18:00:00+01:00"


def test_candidate_csv_rejects_probability_outside_decimal_range():
    import pytest

    csv_text = (
        "match,market,pick,odds,status,probability,data_complete,kickoff\n"
        "Team A v Team B,1X2,Home,2.0,Prematch,60,true,2026-11-27T18:00:00\n"
    )

    with pytest.raises(ValueError, match="probability must be a decimal"):
        SportyBetScraper(Config()).read_csv_text(csv_text)


def test_screenshot_text_extracts_visible_market_pick_odds_and_match():
    text = (
        "10+ @ 1.44 Match Shots Outside Box\n"
        "Toulouse vs Rennes\n"
        "29/11 17:15\n"
        "9+ @ 1.61 Match Shots Outside Box\n"
        "Arsenal vs Man City\n"
        "10+ @ 1.57 Match Shots Outside Box\n"
        "Roma vs Monza\n"
    )

    selections = extract_screenshot_selections(text)

    assert selections == [
        {
            "match": "Toulouse v Rennes",
            "pick": "10+",
            "market": "Match Shots Outside Box",
            "odds": 1.44,
        },
        {
            "match": "Arsenal v Man City",
            "pick": "9+",
            "market": "Match Shots Outside Box",
            "odds": 1.61,
        },
        {
            "match": "Roma v Monza",
            "pick": "10+",
            "market": "Match Shots Outside Box",
            "odds": 1.57,
        },
    ]


def test_screenshot_extractor_does_not_assign_adjacent_leg_match():
    text = (
        "10+ @ 1.44 Match Shots Outside Box\n"
        "9+ @ 1.61 Match Shots Outside Box\n"
        "Arsenal vs Man City\n"
    )

    selections = extract_screenshot_selections(text)

    assert selections == [
        {
            "match": None,
            "pick": "10+",
            "market": "Match Shots Outside Box",
            "odds": 1.44,
        },
        {
            "match": "Arsenal v Man City",
            "pick": "9+",
            "market": "Match Shots Outside Box",
            "odds": 1.61,
        }
    ]


def test_screenshot_extractor_groups_bet_builder_picks_under_their_game():
    text = (
        "Bet Builder @ 3.38 Bet Builder\n"
        "Over 1.5 Total Goals\n"
        "Home or Draw Double chance\n"
        "Under 12.5 Total corners\n"
        "Betis vs Rayo Vallecano\n"
        "28/11 15:00\n"
        "Bet Builder @ 2.73 Bet Builder\n"
        "Over 3.5 Total bookings\n"
        "Brighton & Hove Albion vs Newcastle\n"
        "United\n"
        "29/11 16:05\n"
    )

    builders = extract_screenshot_bet_builders(text)
    selections = extract_screenshot_selections(text)

    assert builders == [
        {
            "match": "Betis v Rayo Vallecano",
            "combined_odds": 3.38,
            "selections": [
                "Over 1.5 Total Goals",
                "Home or Draw Double chance",
                "Under 12.5 Total corners",
            ],
        },
        {
            "match": "Brighton & Hove Albion v Newcastle United",
            "combined_odds": 2.73,
            "selections": ["Over 3.5 Total bookings"],
        },
    ]
    assert selections == []


def test_screenshot_ocr_detects_two_columns_without_splitting_single_column_images():
    from PIL import Image, ImageDraw

    two_columns = Image.new("L", (600, 800), 0)
    draw = ImageDraw.Draw(two_columns)
    for y in range(50, 760, 30):
        draw.rectangle((40, y, 250, y + 4), fill=220)
        draw.rectangle((350, y, 560, y + 4), fill=220)

    single_column = Image.new("L", (600, 800), 0)
    draw = ImageDraw.Draw(single_column)
    for y in range(50, 760, 30):
        draw.rectangle((40, y, 560, y + 4), fill=220)

    split = SportyBetScraper._find_screenshot_column_split
    assert split(two_columns) == 300
    assert split(single_column) is None


def test_tesseract_command_finds_standard_windows_install(monkeypatch):
    import os
    from pathlib import Path

    import src.scraper as scraper

    expected = (
        Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
        / "Tesseract-OCR"
        / "tesseract.exe"
    )
    monkeypatch.setattr(scraper.shutil, "which", lambda _: None)
    monkeypatch.setattr(Path, "is_file", lambda path: path == expected)

    assert _tesseract_command() == str(expected)
