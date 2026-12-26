import sqlite3
from datetime import date, datetime
from pathlib import Path

from waterh import protocol

DEFAULT_GOAL_ML = 2000

SCHEMA = """
CREATE TABLE IF NOT EXISTS daily_goal (
    account INTEGER PRIMARY KEY,
    ml INTEGER NOT NULL CHECK (ml > 0)
);
CREATE TABLE IF NOT EXISTS water_log (
    account INTEGER NOT NULL,
    address TEXT NOT NULL,
    at TEXT NOT NULL,
    amount_ml INTEGER NOT NULL,
    tds INTEGER NOT NULL,
    temperature_raw INTEGER NOT NULL,
    is_drink INTEGER NOT NULL,
    raw TEXT NOT NULL,
    posted INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (account, address, at, amount_ml, is_drink)
);
CREATE TABLE IF NOT EXISTS bad_record (
    account INTEGER NOT NULL,
    address TEXT NOT NULL,
    raw TEXT NOT NULL,
    PRIMARY KEY (account, address, raw)
);
CREATE TABLE IF NOT EXISTS token (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    access_token TEXT NOT NULL,
    refresh_token TEXT NOT NULL,
    user_id INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS sparky (
    account INTEGER PRIMARY KEY,
    url TEXT NOT NULL,
    token TEXT NOT NULL,
    since TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS bottle (
    account INTEGER PRIMARY KEY,
    address TEXT NOT NULL,
    name TEXT NOT NULL,
    mac TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sparky_sent (
    account INTEGER NOT NULL,
    client_id TEXT NOT NULL,
    PRIMARY KEY (account, client_id)
);
"""


class Store:
    def __init__(self, path: str | Path):
        self.connection = sqlite3.connect(path, check_same_thread=False)
        self.connection.executescript(SCHEMA)

    def account(self) -> int:
        tokens = self.load_tokens()
        return tokens["user_id"] if tokens else 0

    def save_logs(self, address: str, logs: list[protocol.WaterLog]) -> int:
        account = self.account()
        before = self.connection.total_changes
        with self.connection:
            self.connection.executemany(
                "INSERT OR IGNORE INTO water_log (account, address, at, amount_ml, tds, temperature_raw, is_drink, raw)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (account, address, log.at.isoformat(), log.amount_ml, log.tds, log.temperature_raw, log.is_drink,
                     log.raw)
                    for log in logs
                ],
            )
        return self.connection.total_changes - before

    def list_logs(self, address: str) -> list[protocol.WaterLog]:
        return self._select("address = ?", address)

    def unposted_logs(self, address: str) -> list[protocol.WaterLog]:
        return self._select("address = ? AND posted = 0", address)

    def mark_posted(self, address: str, logs: list[protocol.WaterLog]):
        account = self.account()
        with self.connection:
            self.connection.executemany(
                "UPDATE water_log SET posted = 1"
                " WHERE account = ? AND address = ? AND at = ? AND amount_ml = ? AND is_drink = ?",
                [(account, address, log.at.isoformat(), log.amount_ml, log.is_drink) for log in logs],
            )

    def _select(self, where: str, address: str) -> list[protocol.WaterLog]:
        rows = self.connection.execute(
            "SELECT at, amount_ml, tds, temperature_raw, is_drink, raw FROM water_log"
            f" WHERE account = ? AND {where} ORDER BY at",
            (self.account(), address),
        )
        return [
            protocol.WaterLog(datetime.fromisoformat(at), amount, tds, temp, bool(is_drink), raw)
            for at, amount, tds, temp, is_drink, raw in rows
        ]

    def save_tokens(self, access_token: str, refresh_token: str, user_id: int):
        with self.connection:
            self.connection.execute(
                "INSERT OR REPLACE INTO token VALUES (1, ?, ?, ?)", (access_token, refresh_token, user_id)
            )

    def load_tokens(self) -> dict | None:
        row = self.connection.execute("SELECT access_token, refresh_token, user_id FROM token").fetchone()
        return dict(zip(("access_token", "refresh_token", "user_id"), row)) if row else None

    def daily_goal(self) -> int:
        row = self.connection.execute("SELECT ml FROM daily_goal WHERE account = ?", (self.account(),)).fetchone()
        return row[0] if row else DEFAULT_GOAL_ML

    def save_daily_goal(self, ml: int):
        with self.connection:
            self.connection.execute("INSERT OR REPLACE INTO daily_goal VALUES (?, ?)", (self.account(), ml))

    def clear_tokens(self):
        with self.connection:
            self.connection.execute("DELETE FROM token")

    def save_sparky(self, url: str, token: str, since: date):
        with self.connection:
            self.connection.execute(
                "INSERT OR REPLACE INTO sparky VALUES (?, ?, ?, ?)", (self.account(), url, token, since.isoformat())
            )

    def load_sparky(self) -> dict | None:
        row = self.connection.execute(
            "SELECT url, token, since FROM sparky WHERE account = ?", (self.account(),)
        ).fetchone()
        return {"url": row[0], "token": row[1], "since": date.fromisoformat(row[2])} if row else None

    def clear_sparky(self):
        with self.connection:
            self.connection.execute("DELETE FROM sparky WHERE account = ?", (self.account(),))

    def was_sent(self, client_id: str) -> bool:
        return self.connection.execute(
            "SELECT 1 FROM sparky_sent WHERE account = ? AND client_id = ?", (self.account(), client_id)
        ).fetchone() is not None

    def mark_sent(self, client_id: str):
        with self.connection:
            self.connection.execute("INSERT OR IGNORE INTO sparky_sent VALUES (?, ?)", (self.account(), client_id))

    def save_bottle(self, address: str, name: str, mac: str):
        with self.connection:
            self.connection.execute(
                "INSERT OR REPLACE INTO bottle VALUES (?, ?, ?, ?)", (self.account(), address, name, mac)
            )

    def load_bottle(self) -> dict | None:
        row = self.connection.execute(
            "SELECT address, name, mac FROM bottle WHERE account = ?", (self.account(),)
        ).fetchone()
        return dict(zip(("address", "name", "mac"), row)) if row else None

    def clear_bottle(self):
        with self.connection:
            self.connection.execute("DELETE FROM bottle WHERE account = ?", (self.account(),))

    def save_bad_records(self, address: str, records: list[protocol.BadRecord]):
        account = self.account()
        with self.connection:
            self.connection.executemany(
                "INSERT OR IGNORE INTO bad_record VALUES (?, ?, ?)",
                [(account, address, record.raw) for record in records],
            )

    def list_bad_records(self, address: str) -> list[str]:
        rows = self.connection.execute(
            "SELECT raw FROM bad_record WHERE account = ? AND address = ?", (self.account(), address)
        )
        return [raw for (raw,) in rows]
