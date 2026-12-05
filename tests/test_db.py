from src.db import Database


def test_database_records_and_reports(tmp_path):
    database = Database(tmp_path / "test.db")
    database.record_result(
        None,
        "Team A vs Team B",
        "1X2",
        "Home",
        2.0,
        1.9,
        "win",
    )
    performance = database.performance()
    assert performance["overall"]["bets"] == 1
    assert performance["overall"]["wins"] == 1
    assert performance["by_market"][0]["market"] == "1X2"
    assert database.paper_progress() == {
        "resolved": 1,
        "wins": 1,
        "losses": 0,
        "required": 30,
        "complete": False,
    }


def test_paper_progress_excludes_voids_and_pushes(tmp_path):
    database = Database(tmp_path / "test.db")
    for outcome in ("push", "void", "loss"):
        database.record_result(None, "Team", "1X2", "Home", 2.0, 2.0, outcome)

    progress = database.paper_progress()

    assert progress["resolved"] == 1
    assert progress["losses"] == 1
    assert progress["complete"] is False


