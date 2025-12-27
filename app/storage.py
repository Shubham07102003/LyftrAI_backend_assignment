import os
import sqlite3
from datetime import datetime, timezone
from threading import Lock
from typing import Any, Dict, List, Optional, Sequence, Tuple
from urllib.parse import urlparse

CREATE_MESSAGES_TABLE = (
    """
    CREATE TABLE IF NOT EXISTS messages (
      message_id TEXT PRIMARY KEY,
      from_msisdn TEXT NOT NULL,
      to_msisdn TEXT NOT NULL,
      ts TEXT NOT NULL,
      text TEXT,
      created_at TEXT NOT NULL
    );
    """
)


class Database:
    def __init__(self, database_url: str) -> None:
        self._db_path = self._parse_sqlite_path(database_url)
        os.makedirs(os.path.dirname(self._db_path), exist_ok=True)
        self._conn = sqlite3.connect(self._db_path, check_same_thread=False, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._lock = Lock()

    @staticmethod
    def _parse_sqlite_path(url: str) -> str:
        parsed = urlparse(url)
        if parsed.scheme != "sqlite":
            raise ValueError("Only sqlite database URLs are supported")
        if not parsed.path:
            raise ValueError("Invalid sqlite path")
        path = parsed.path
        if os.name == "nt" and path.startswith("/") and len(path) >= 3 and path[2] == ":":
            path = path.lstrip("/")
        return os.path.abspath(path)

    def init_db(self) -> None:
        with self._lock:
            self._conn.execute(CREATE_MESSAGES_TABLE)

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def is_ready(self) -> bool:
        try:
            with self._lock:
                cursor = self._conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name='messages';"
                )
                exists = cursor.fetchone()
            return exists is not None
        except sqlite3.DatabaseError:
            return False

    def insert_message(
        self,
        message_id: str,
        from_msisdn: str,
        to_msisdn: str,
        ts: str,
        text: Optional[str],
    ) -> bool:
        created_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        query = (
            "INSERT INTO messages (message_id, from_msisdn, to_msisdn, ts, text, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?);"
        )
        try:
            with self._lock:
                self._conn.execute(query, (message_id, from_msisdn, to_msisdn, ts, text, created_at))
            return True
        except sqlite3.IntegrityError:
            return False

    def _build_filters(
        self,
        from_msisdn: Optional[str],
        since: Optional[str],
        query_text: Optional[str],
    ) -> Tuple[str, List[Any]]:
        clauses: List[str] = []
        params: List[Any] = []
        if from_msisdn:
            clauses.append("from_msisdn = ?")
            params.append(from_msisdn)
        if since:
            clauses.append("ts >= ?")
            params.append(since)
        if query_text:
            clauses.append("LOWER(COALESCE(text, '')) LIKE ?")
            params.append(f"%{query_text.lower()}%")
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        return where, params

    def fetch_messages(
        self,
        limit: int,
        offset: int,
        from_msisdn: Optional[str],
        since: Optional[str],
        query_text: Optional[str],
    ) -> Tuple[List[Dict[str, Any]], int]:
        where_clause, params = self._build_filters(from_msisdn, since, query_text)
        select_sql = (
            "SELECT message_id, from_msisdn, to_msisdn, ts, text, created_at FROM messages"
            f"{where_clause} ORDER BY ts ASC, message_id ASC LIMIT ? OFFSET ?"
        )
        count_sql = f"SELECT COUNT(*) FROM messages{where_clause}"
        with self._lock:
            rows = self._conn.execute(select_sql, (*params, limit, offset)).fetchall()
            total = self._conn.execute(count_sql, params).fetchone()[0]
        data = [dict(row) for row in rows]
        return data, int(total)

    def stats(self) -> Dict[str, Any]:
        queries = {
            "total": "SELECT COUNT(*) FROM messages",
            "senders": "SELECT COUNT(DISTINCT from_msisdn) FROM messages",
            "first_ts": "SELECT MIN(ts) FROM messages",
            "last_ts": "SELECT MAX(ts) FROM messages",
            "per_sender": (
                "SELECT from_msisdn, COUNT(*) as count FROM messages GROUP BY from_msisdn"
                " ORDER BY count DESC, from_msisdn ASC LIMIT 10"
            ),
        }
        with self._lock:
            total = self._conn.execute(queries["total"]).fetchone()[0]
            senders = self._conn.execute(queries["senders"]).fetchone()[0]
            first_ts = self._conn.execute(queries["first_ts"]).fetchone()[0]
            last_ts = self._conn.execute(queries["last_ts"]).fetchone()[0]
            per_sender_rows = self._conn.execute(queries["per_sender"]).fetchall()
        per_sender = [
            {"from_msisdn": row["from_msisdn"], "count": row["count"]}
            for row in per_sender_rows
        ]
        return {
            "total_messages": int(total),
            "senders_count": int(senders),
            "messages_per_sender": per_sender,
            "first_message_ts": first_ts,
            "last_message_ts": last_ts,
        }
