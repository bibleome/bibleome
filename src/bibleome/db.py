"""Unified database abstraction layer supporting SQLite (default) and MySQL."""

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from typing import Any, Iterator
from urllib.parse import urlparse


def default_db_url() -> str:
    env = os.environ.get("BIBLEOME_DB_URL")
    if env:
        return env
    data_dir = os.environ.get(
        "BIBLEOME_DATA_DIR",
        os.path.join(os.path.expanduser("~"), ".bibleome"),
    )
    return f"sqlite:///{os.path.join(data_dir, 'bibleome.db')}"


class BibleomeDB:
    """Thin dual-backend (SQLite + MySQL) database wrapper with uniform dict rows."""

    def __init__(self, db_url: str | None = None) -> None:
        self.db_url = db_url or default_db_url()
        if self.db_url.startswith("sqlite:///"):
            self.backend = "sqlite"
            self.sqlite_path = self.db_url[len("sqlite:///") :]
            if self.sqlite_path != ":memory:":
                parent = os.path.dirname(os.path.abspath(self.sqlite_path))
                if parent:
                    os.makedirs(parent, exist_ok=True)
        elif self.db_url.startswith("mysql://") or self.db_url.startswith("mysql+pymysql://"):
            self.backend = "mysql"
            self.sqlite_path = ""
        else:
            # Allow raw file path shorthand
            self.backend = "sqlite"
            self.sqlite_path = self.db_url
            parent = os.path.dirname(os.path.abspath(self.sqlite_path))
            if parent:
                os.makedirs(parent, exist_ok=True)

    def _adapt_sql(self, sql: str) -> str:
        if self.backend == "mysql":
            return sql.replace("?", "%s")
        return sql.replace("%s", "?")

    def connect(self) -> Any:
        if self.backend == "sqlite":
            conn = sqlite3.connect(self.sqlite_path, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA foreign_keys=ON")
            return conn
        try:
            import pymysql  # type: ignore
        except ImportError as exc:
            raise RuntimeError(
                "MySQL backend requires PyMySQL. Install with: pip install 'bibleome[mysql]'"
            ) from exc
        parsed = urlparse(self.db_url.replace("mysql+pymysql://", "mysql://", 1))
        return pymysql.connect(
            host=parsed.hostname or "127.0.0.1",
            port=parsed.port or 3306,
            user=parsed.username or "root",
            password=parsed.password or "",
            database=(parsed.path or "/bibleome").lstrip("/"),
            charset="utf8mb4",
            cursorclass=pymysql.cursors.DictCursor,
            autocommit=False,
        )

    @contextmanager
    def session(self) -> Iterator[Any]:
        conn = self.connect()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def query_all(self, sql: str, params: tuple[Any, ...] | list[Any] = ()) -> list[dict[str, Any]]:
        q = self._adapt_sql(sql)
        with self.session() as conn:
            cur = conn.cursor()
            cur.execute(q, tuple(params))
            rows = cur.fetchall()
            if self.backend == "sqlite":
                return [dict(r) for r in rows]
            return list(rows)

    def query_one(self, sql: str, params: tuple[Any, ...] | list[Any] = ()) -> dict[str, Any] | None:
        rows = self.query_all(sql, params)
        return rows[0] if rows else None

    def execute(self, sql: str, params: tuple[Any, ...] | list[Any] = ()) -> int:
        q = self._adapt_sql(sql)
        with self.session() as conn:
            cur = conn.cursor()
            cur.execute(q, tuple(params))
            return int(getattr(cur, "lastrowid", 0) or 0)

    def executemany(self, sql: str, seq: list[tuple[Any, ...]]) -> None:
        if not seq:
            return
        q = self._adapt_sql(sql)
        with self.session() as conn:
            cur = conn.cursor()
            cur.executemany(q, seq)

    def upsert_sql(self, table: str, cols: list[str], pk_cols: list[str]) -> str:
        col_list = ", ".join(cols)
        placeholders = ", ".join(["?"] * len(cols))
        non_pk = [c for c in cols if c not in pk_cols]
        if self.backend == "sqlite":
            if not non_pk:
                return f"INSERT OR IGNORE INTO {table} ({col_list}) VALUES ({placeholders})"
            updates = ", ".join(f"{c}=excluded.{c}" for c in non_pk)
            conflict = ", ".join(pk_cols)
            return f"INSERT INTO {table} ({col_list}) VALUES ({placeholders}) ON CONFLICT({conflict}) DO UPDATE SET {updates}"
        # MySQL
        if not non_pk:
            return f"INSERT IGNORE INTO {table} ({col_list}) VALUES ({placeholders})"
        updates = ", ".join(f"{c}=VALUES({c})" for c in non_pk)
        return f"INSERT INTO {table} ({col_list}) VALUES ({placeholders}) ON DUPLICATE KEY UPDATE {updates}"
