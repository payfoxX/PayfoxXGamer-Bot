from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Iterable


SCHEMA = """
CREATE TABLE IF NOT EXISTS screenings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    screened_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    kind TEXT NOT NULL,
    reference TEXT,
    verdict TEXT NOT NULL,
    score INTEGER NOT NULL,
    details TEXT
);

CREATE TABLE IF NOT EXISTS results (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    screening_id INTEGER,
    match_name TEXT,
    market TEXT,
    pick TEXT,
    initial_odds REAL,
    closing_odds REAL,
    outcome TEXT,
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(screening_id) REFERENCES screenings(id)
);

CREATE TABLE IF NOT EXISTS live_alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    alerted_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    match_name TEXT NOT NULL,
    minute INTEGER,
    score TEXT,
    market TEXT,
    pick TEXT,
    odds REAL,
    probability REAL,
    edge REAL,
    rule_score INTEGER,
    outcome TEXT
);

"""


class Database:
    def __init__(self, path: Path | str):
        self.path = str(path)

    def connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        connection.executescript(SCHEMA)
        return connection

    def log_screening(
        self,
        kind: str,
        reference: str | None,
        verdict: str,
        score: int,
        details: str = "",
    ) -> int:
        with self.connect() as connection:
            cursor = connection.execute(
                """INSERT INTO screenings
                   (kind, reference, verdict, score, details)
                   VALUES (?, ?, ?, ?, ?)""",
                (kind, reference, verdict, score, details),
            )
            return int(cursor.lastrowid)

    def record_result(
        self,
        screening_id: int | None,
        match_name: str,
        market: str,
        pick: str,
        initial_odds: float,
        closing_odds: float,
        outcome: str,
    ) -> None:
        with self.connect() as connection:
            connection.execute(
                """INSERT INTO results
                   (screening_id, match_name, market, pick, initial_odds,
                    closing_odds, outcome)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    screening_id,
                    match_name,
                    market,
                    pick,
                    initial_odds,
                    closing_odds,
                    outcome,
                ),
            )

    def log_live_alert(
        self,
        match_name: str,
        minute: int,
        score: str,
        market: str,
        pick: str,
        odds: float,
        probability: float,
        edge: float,
        rule_score: int,
    ) -> None:
        with self.connect() as connection:
            connection.execute(
                """INSERT INTO live_alerts
                   (match_name, minute, score, market, pick, odds,
                    probability, edge, rule_score)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    match_name,
                    minute,
                    score,
                    market,
                    pick,
                    odds,
                    probability,
                    edge,
                    rule_score,
                ),
            )

    def performance(self) -> dict:
        with self.connect() as connection:
            overall = connection.execute(
                """SELECT COUNT(*) AS bets,
                          SUM(CASE WHEN outcome IN ('win', 'loss') THEN 1 ELSE 0 END) AS resolved,
                          SUM(CASE WHEN outcome='win' THEN 1 ELSE 0 END) AS wins,
                          SUM(CASE WHEN outcome='loss' THEN 1 ELSE 0 END) AS losses,
                          AVG(CASE WHEN closing_odds > 0 AND initial_odds > 0
                                   THEN closing_odds/initial_odds-1 ELSE NULL END) AS clv
                   FROM results"""
            ).fetchone()
            by_market = connection.execute(
                """SELECT market,
                          COUNT(*) AS bets,
                          SUM(CASE WHEN outcome IN ('win', 'loss') THEN 1 ELSE 0 END) AS resolved,
                          SUM(CASE WHEN outcome='win' THEN 1 ELSE 0 END) AS wins
                   FROM results
                   GROUP BY market
                   ORDER BY bets DESC"""
            ).fetchall()
            return {"overall": dict(overall), "by_market": [dict(row) for row in by_market]}

    def paper_progress(self) -> dict:
        with self.connect() as connection:
            row = connection.execute(
                """SELECT COUNT(*) AS resolved,
                          SUM(CASE WHEN outcome='win' THEN 1 ELSE 0 END) AS wins,
                          SUM(CASE WHEN outcome='loss' THEN 1 ELSE 0 END) AS losses
                   FROM results
                   WHERE outcome IN ('win', 'loss')"""
            ).fetchone()
            resolved = int(row["resolved"] or 0)
            return {
                "resolved": resolved,
                "wins": int(row["wins"] or 0),
                "losses": int(row["losses"] or 0),
                "required": 30,
                "complete": resolved >= 30,
            }
