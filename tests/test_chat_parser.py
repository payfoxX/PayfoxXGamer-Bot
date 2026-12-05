from src.chat_assistant import parse_chat_command


def test_parse_booking_code():
    parsed = parse_chat_command("Please scan code G5Z38T")
    assert parsed["type"] == "code"
    assert parsed["code"] == "G5Z38T"


def test_parse_raw_letters_only_booking_code():
    parsed = parse_chat_command("YKHZWC")
    assert parsed == {"type": "code", "code": "YKHZWC"}


def test_parse_scan_letters_only_booking_code():
    parsed = parse_chat_command("Please scan YKHZWC")
    assert parsed["type"] == "code"
    assert parsed["code"] == "YKHZWC"


def test_parse_multiple_raw_booking_codes():
    parsed = parse_chat_command("YKHZWC NCKKYX 4J7H60 J4S2KF")
    assert parsed == {
        "type": "code_batch",
        "codes": ["YKHZWC", "NCKKYX", "4J7H60", "J4S2KF"],
    }


def test_parse_live_count():
    parsed = parse_chat_command("Scan live games right now and give me 5 top picks")
    assert parsed["type"] == "live"
    assert parsed["count"] == 5


def test_parse_today_finder():
    parsed = parse_chat_command("Find games happening today only")
    assert parsed["type"] == "finder"
    assert parsed["window"] == "today"


def test_parse_fix_with_code():
    parsed = parse_chat_command("Fix my slip G5Z38T and re-scan")
    assert parsed["type"] == "fix"
    assert parsed["code"] == "G5Z38T"


def test_parse_hours():
    parsed = parse_chat_command("Find the best games in the next 6 hours")
    assert parsed["type"] == "finder"
    assert parsed["window"] == "hours"
    assert parsed["hours"] == 6
