from datetime import datetime
from unittest.mock import patch

from src.chat_assistant import ChatAssistant, NIGERIA_TIMEZONE
from src.config import Config
from src.football_data import Fixture


def create_assistant(tmp_path, api_key="test-token"):
    return ChatAssistant(
        Config(
            football_data_api_key=api_key,
            db_path=tmp_path / "assistant-test.db",
        )
    )


def fixture(status="SCHEDULED"):
    return Fixture(
        competition="Premier League",
        home_team="Home FC",
        away_team="Away FC",
        kickoff=datetime.now(NIGERIA_TIMEZONE),
        status=status,
        score="1-0" if status == "IN_PLAY" else None,
        minute=65 if status == "IN_PLAY" else None,
        source_updated_at=None,
    )


def test_custom_finder_lists_provider_fixtures_without_claiming_picks(
    tmp_path, capsys
):
    assistant = create_assistant(tmp_path)
    with patch.object(
        assistant.football_data, "fixtures_between", return_value=[fixture()]
    ) as fetch:
        assistant.custom_finder()

    output = capsys.readouterr().out
    assert "Home FC v Away FC" in output
    assert "no betting recommendations" in output
    assert fetch.call_args.args[0].tzinfo is not None
    assert fetch.call_args.args[1] > fetch.call_args.args[0]


def test_live_scanner_lists_scores_without_creating_betting_picks(
    tmp_path, capsys
):
    assistant = create_assistant(tmp_path)
    with patch.object(
        assistant.football_data, "live_matches", return_value=[fixture("IN_PLAY")]
    ):
        assistant.live_scanner()

    output = capsys.readouterr().out
    assert "Home FC 1-0 Away FC" in output
    assert "no betting recommendations" in output


def test_cli_feed_reports_missing_key_without_inventing_fixtures(
    tmp_path, capsys
):
    assistant = create_assistant(tmp_path, api_key=None)
    assistant.custom_finder()

    output = capsys.readouterr().out
    assert "FOOTBALL_DATA_API_KEY" in output
    assert "no picks were invented" in output
