import os
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path


VALID_STATUSES = {"new", "reviewed", "assigned", "resolved"}


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso_now() -> str:
    return utc_now().isoformat()


def crm_db_path() -> str:
    configured = os.getenv("CRM_DB_PATH", "").strip()
    if configured:
        return configured
    return str(Path(__file__).resolve().parent / "crm.sqlite3")


def _connect() -> sqlite3.Connection:
    path = Path(crm_db_path())
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(path), timeout=20)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 20000")
    return connection


def init_crm_store() -> None:
    connection = _connect()
    try:
        connection.execute(
            """CREATE TABLE IF NOT EXISTS crm_clients (
                telegram_user_id INTEGER PRIMARY KEY,
                first_name TEXT,
                last_name TEXT,
                username TEXT,
                first_message TEXT,
                first_seen_at TEXT NOT NULL,
                last_seen_at TEXT NOT NULL,
                source TEXT NOT NULL,
                last_source TEXT,
                status TEXT NOT NULL DEFAULT 'new',
                assigned_admin TEXT
            )"""
        )
        columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(crm_clients)").fetchall()
        }
        if "last_source" not in columns:
            connection.execute("ALTER TABLE crm_clients ADD COLUMN last_source TEXT")
        if "assigned_admin" not in columns:
            connection.execute("ALTER TABLE crm_clients ADD COLUMN assigned_admin TEXT")

        connection.execute(
            """CREATE TABLE IF NOT EXISTS crm_activity (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                telegram_user_id INTEGER NOT NULL,
                source TEXT NOT NULL,
                message_text TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY (telegram_user_id) REFERENCES crm_clients(telegram_user_id)
            )"""
        )
        connection.execute(
            """CREATE TABLE IF NOT EXISTS crm_group_restrictions (
                chat_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                restricted_at TEXT NOT NULL,
                restricted_until TEXT NOT NULL,
                PRIMARY KEY (chat_id, user_id)
            )"""
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_crm_clients_status "
            "ON crm_clients(status)"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_crm_clients_last_seen "
            "ON crm_clients(last_seen_at)"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_crm_activity_user "
            "ON crm_activity(telegram_user_id, created_at)"
        )
        connection.commit()
    finally:
        connection.close()


def safe_message_text(message) -> str:
    text = getattr(message, "text", None) or getattr(message, "caption", None)
    if text:
        return str(text).strip()[:1000] or "Матнли хабар"
    if getattr(message, "document", None):
        return "Хужжат юборилди"
    if getattr(message, "photo", None):
        return "Расм юборилди"
    if getattr(message, "video", None):
        return "Видео юборилди"
    if getattr(message, "voice", None):
        return "Овозли хабар юборилди"
    if getattr(message, "audio", None):
        return "Аудио юборилди"
    return "Медиали хабар юборилди"


def upsert_client(
    telegram_user_id: int,
    first_name: str | None,
    last_name: str | None,
    username: str | None,
    first_message: str,
    source: str,
) -> bool:
    """Create once and append activity. Return True only for a new client."""
    if source not in {"group", "private"}:
        raise ValueError("Нотўғри CRM манба")
    now = iso_now()
    connection = _connect()
    try:
        connection.execute("BEGIN IMMEDIATE")
        existing = connection.execute(
            "SELECT 1 FROM crm_clients WHERE telegram_user_id = ?",
            (telegram_user_id,),
        ).fetchone()
        is_new = existing is None
        if is_new:
            connection.execute(
                """INSERT INTO crm_clients (
                    telegram_user_id, first_name, last_name, username, first_message,
                    first_seen_at, last_seen_at, source, last_source, status, assigned_admin
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'new', NULL)""",
                (
                    telegram_user_id,
                    first_name,
                    last_name,
                    username,
                    first_message,
                    now,
                    now,
                    source,
                    source,
                ),
            )
        else:
            connection.execute(
                """UPDATE crm_clients
                   SET first_name = COALESCE(?, first_name),
                       last_name = COALESCE(?, last_name),
                       username = COALESCE(?, username),
                       last_seen_at = ?,
                       last_source = ?
                   WHERE telegram_user_id = ?""",
                (
                    first_name,
                    last_name,
                    username,
                    now,
                    source,
                    telegram_user_id,
                ),
            )
        connection.execute(
            """INSERT INTO crm_activity (
                telegram_user_id, source, message_text, created_at
            ) VALUES (?, ?, ?, ?)""",
            (telegram_user_id, source, first_message, now),
        )
        connection.commit()
        return is_new
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def claim_group_message(chat_id: int, user_id: int) -> dict[str, bool | str]:
    """Atomically allow one group message, then block until 24 hours pass."""
    now = utc_now()
    now_text = now.isoformat()
    until_text = (now + timedelta(hours=24)).isoformat()
    connection = _connect()
    try:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            """SELECT restricted_until FROM crm_group_restrictions
               WHERE chat_id = ? AND user_id = ?""",
            (chat_id, user_id),
        ).fetchone()
        if row is None:
            connection.execute(
                """INSERT INTO crm_group_restrictions
                   (chat_id, user_id, restricted_at, restricted_until)
                   VALUES (?, ?, ?, ?)""",
                (chat_id, user_id, now_text, until_text),
            )
            connection.commit()
            return {"allowed": True, "blocked": False, "first": True}

        try:
            restricted_until = datetime.fromisoformat(str(row["restricted_until"]))
            if restricted_until.tzinfo is None:
                restricted_until = restricted_until.replace(tzinfo=timezone.utc)
        except (TypeError, ValueError):
            restricted_until = now

        if restricted_until > now:
            connection.commit()
            return {"allowed": False, "blocked": True, "first": False}

        connection.execute(
            """UPDATE crm_group_restrictions
               SET restricted_at = ?, restricted_until = ?
               WHERE chat_id = ? AND user_id = ?""",
            (now_text, until_text, chat_id, user_id),
        )
        connection.commit()
        return {"allowed": True, "blocked": False, "first": False}
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def list_clients(
    *,
    today_only: bool = False,
    status: str | None = None,
    search: str | None = None,
    limit: int = 20,
) -> list[sqlite3.Row]:
    connection = _connect()
    try:
        clauses = []
        params: list[object] = []
        if today_only:
            today = utc_now().date().isoformat()
            clauses.append("first_seen_at >= ?")
            params.append(today)
        if status:
            clauses.append("status = ?")
            params.append(status)
        if search:
            clauses.append(
                "(CAST(telegram_user_id AS TEXT) LIKE ? OR "
                "COALESCE(first_name, '') LIKE ? OR "
                "COALESCE(last_name, '') LIKE ? OR "
                "COALESCE(username, '') LIKE ?)"
            )
            needle = f"%{search}%"
            params.extend([needle, needle, needle, needle])
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        params.append(max(1, min(limit, 100)))
        rows = connection.execute(
            "SELECT * FROM crm_clients" + where
            + " ORDER BY last_seen_at DESC LIMIT ?",
            params,
        ).fetchall()
        return rows
    finally:
        connection.close()


def crm_stats() -> dict[str, int]:
    connection = _connect()
    try:
        total = int(connection.execute("SELECT COUNT(*) FROM crm_clients").fetchone()[0])
        today = utc_now().date().isoformat()
        today_count = int(
            connection.execute(
                "SELECT COUNT(*) FROM crm_clients WHERE first_seen_at >= ?",
                (today,),
            ).fetchone()[0]
        )
        status_counts = {
            row["status"]: int(row["count"])
            for row in connection.execute(
                "SELECT status, COUNT(*) AS count FROM crm_clients GROUP BY status"
            ).fetchall()
        }
        return {
            "total": total,
            "today": today_count,
            "new": status_counts.get("new", 0),
            "reviewed": status_counts.get("reviewed", 0),
            "assigned": status_counts.get("assigned", 0),
            "resolved": status_counts.get("resolved", 0),
        }
    finally:
        connection.close()


def set_client_status(
    telegram_user_id: int,
    status: str,
    assigned_admin: str | None = None,
) -> bool:
    if status not in VALID_STATUSES:
        raise ValueError("Нотўғри статус")
    connection = _connect()
    try:
        values = [status]
        sql = "UPDATE crm_clients SET status = ?"
        if assigned_admin is not None:
            sql += ", assigned_admin = ?"
            values.append(assigned_admin)
        sql += " WHERE telegram_user_id = ?"
        values.append(telegram_user_id)
        cursor = connection.execute(sql, values)
        connection.commit()
        return cursor.rowcount == 1
    finally:
        connection.close()
