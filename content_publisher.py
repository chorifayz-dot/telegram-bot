"""Persistent, owner-approved Telegram channel publishing queue.

This module never creates content and never publishes pending drafts. A post is
sent only after the configured owner approves it and its selected local-time
slot arrives. Persistent storage must be explicitly confirmed in deployment.
"""

import asyncio
import json
import logging
import os
import sqlite3
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from aiogram import Bot

log = logging.getLogger(__name__)

# This bot's public channel is fixed here so a stale Render environment value
# cannot silently send membership checks or posts to the previous channel.
CHANNEL_ID = "@deport_zapreet_ochish"
CHANNEL_JOIN_URL = "https://t.me/deport_zapreet_ochish"
CHANNEL_GATE_ENABLED = os.getenv("REQUIRE_CHANNEL_SUBSCRIPTION", "true").strip().lower() in {
    "1",
    "true",
    "yes",
}
CONTENT_DB_PATH = os.getenv("CONTENT_DB_PATH", "").strip()
CONTENT_STORAGE_PERSISTENT = os.getenv("CONTENT_STORAGE_PERSISTENT", "").strip().lower() in {
    "1",
    "true",
    "yes",
}
POST_TIMEZONE_NAME = os.getenv("POST_TIMEZONE", "Asia/Tashkent").strip() or "Asia/Tashkent"
POST_TIMES_VALUE = os.getenv("POST_TIMES", "13:00,19:00")
POST_SLOT_LEAD_MINUTES = 5
POST_LATE_GRACE_MINUTES = 15
MAX_POSTS_PER_DAY = 2
PUBLISH_CHECK_SECONDS = 15

_OWNER_ID_ERROR = ""
try:
    _owner_id_raw = os.getenv("BOT_ADMIN_ID", "").strip()
    BOT_ADMIN_ID = int(_owner_id_raw) if _owner_id_raw else None
    if BOT_ADMIN_ID is not None and BOT_ADMIN_ID <= 0:
        raise ValueError
except ValueError:
    BOT_ADMIN_ID = None
    _OWNER_ID_ERROR = "BOT_ADMIN_ID musbat Telegram user ID bo‘lishi kerak"

_TIMEZONE_ERROR = ""
try:
    POST_TIMEZONE = ZoneInfo(POST_TIMEZONE_NAME)
except (ZoneInfoNotFoundError, ValueError):
    POST_TIMEZONE = ZoneInfo("UTC")
    _TIMEZONE_ERROR = f"Noto‘g‘ri POST_TIMEZONE: {POST_TIMEZONE_NAME}"


def _parse_post_times(value: str) -> tuple[time, ...]:
    slots: list[time] = []
    for item in value.split(","):
        item = item.strip()
        if not item:
            continue
        try:
            hour_text, minute_text = item.split(":", maxsplit=1)
            hour, minute = int(hour_text), int(minute_text)
            slots.append(time(hour=hour, minute=minute))
        except (ValueError, TypeError) as exc:
            raise ValueError(f"POST_TIMES формат нотўғри: {item!r}; масалан 13:00,19:00") from exc

    if not slots:
        raise ValueError("POST_TIMES камида битта вақтни ўз ичига олиши керак")
    if len(slots) > MAX_POSTS_PER_DAY:
        raise ValueError(f"POST_TIMES кунига {MAX_POSTS_PER_DAY} тадан кўп вақт белгиламаслиги керак")
    if len(set(slots)) != len(slots):
        raise ValueError("POST_TIMES да такрорланган вақт бор")
    return tuple(sorted(slots))


_POST_TIMES_ERROR = ""
try:
    POST_SLOTS = _parse_post_times(POST_TIMES_VALUE)
except ValueError as exc:
    POST_SLOTS = ()
    _POST_TIMES_ERROR = str(exc)


def publishing_config_error() -> str | None:
    """Return why approved publishing is disabled, or None when configured."""
    errors = []
    store_error = content_store_config_error()
    if store_error:
        errors.append(store_error)
    if _OWNER_ID_ERROR:
        errors.append(_OWNER_ID_ERROR)
    elif BOT_ADMIN_ID is None:
        errors.append("BOT_ADMIN_ID белгиланмаган")
    if not CHANNEL_ID:
        errors.append("CHANNEL_ID белгиланмаган")
    if _TIMEZONE_ERROR:
        errors.append(_TIMEZONE_ERROR)
    if _POST_TIMES_ERROR:
        errors.append(_POST_TIMES_ERROR)
    return "; ".join(errors) if errors else None


def content_store_config_error() -> str | None:
    errors = []
    if not CONTENT_DB_PATH:
        errors.append("CONTENT_DB_PATH белгиланмаган")
    if not CONTENT_STORAGE_PERSISTENT:
        errors.append("CONTENT_STORAGE_PERSISTENT=true тасдиқланмаган")
    return "; ".join(errors) if errors else None


def _connect() -> sqlite3.Connection:
    if not CONTENT_DB_PATH:
        raise RuntimeError("CONTENT_DB_PATH белгиланмаган")
    db_path = Path(CONTENT_DB_PATH)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(db_path), timeout=20)
    connection.row_factory = sqlite3.Row
    return connection


def init_content_store() -> int:
    """Create the queue and move interrupted sends to manual review."""
    connection = _connect()
    try:
        connection.execute(
            """CREATE TABLE IF NOT EXISTS content_posts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                body TEXT NOT NULL,
                photo_file_id TEXT,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL,
                scheduled_at TEXT,
                sent_at TEXT,
                last_error TEXT,
                expires_at TEXT
            )"""
        )
        post_columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(content_posts)").fetchall()
        }
        if "expires_at" not in post_columns:
            connection.execute("ALTER TABLE content_posts ADD COLUMN expires_at TEXT")
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_content_posts_due "
            "ON content_posts(status, scheduled_at)"
        )
        connection.execute(
            """CREATE TABLE IF NOT EXISTS ai_generation_runs (
                slot_key TEXT PRIMARY KEY,
                status TEXT NOT NULL,
                started_at TEXT NOT NULL,
                finished_at TEXT,
                title TEXT,
                source_url TEXT,
                last_error TEXT
            )"""
        )
        connection.execute(
            """CREATE TABLE IF NOT EXISTS channel_gate_pending (
                chat_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL,
                previous_permissions TEXT,
                previous_until_date TEXT,
                PRIMARY KEY (chat_id, user_id)
            )"""
        )
        gate_columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(channel_gate_pending)").fetchall()
        }
        if "previous_permissions" not in gate_columns:
            connection.execute("ALTER TABLE channel_gate_pending ADD COLUMN previous_permissions TEXT")
        if "previous_until_date" not in gate_columns:
            connection.execute("ALTER TABLE channel_gate_pending ADD COLUMN previous_until_date TEXT")
        cursor = connection.execute(
            """UPDATE content_posts
               SET status = 'needs_review',
                   last_error = 'Жўнатиш пайтида бот қайта ишга тушган; канални қўлда текширинг.'
               WHERE status = 'sending'"""
        )
        connection.execute(
            """UPDATE ai_generation_runs
               SET status = 'failed',
                   finished_at = ?,
                   last_error = 'Бот генерация пайтида қайта ишга тушган; слот автоматик такрорланмади.'
               WHERE status = 'generating'""",
            (datetime.now(timezone.utc).isoformat(),),
        )
        connection.commit()
        return cursor.rowcount
    finally:
        connection.close()


def create_draft(
    body: str,
    photo_file_id: str | None,
    *,
    expires_after_hours: int | None = None,
) -> int:
    created_at = datetime.now(timezone.utc)
    expires_at = (
        (created_at + timedelta(hours=expires_after_hours)).isoformat()
        if expires_after_hours is not None
        else None
    )
    connection = _connect()
    try:
        cursor = connection.execute(
            """INSERT INTO content_posts (body, photo_file_id, status, created_at, expires_at)
               VALUES (?, ?, 'pending', ?, ?)""",
            (body, photo_file_id, created_at.isoformat(), expires_at),
        )
        connection.commit()
        return int(cursor.lastrowid)
    finally:
        connection.close()


def approve_draft(post_id: int) -> datetime | None:
    """Queue a pending draft in the next free future slot; never send now."""
    if publishing_config_error():
        return None

    connection = _connect()
    try:
        connection.execute("BEGIN IMMEDIATE")
        draft = connection.execute(
            "SELECT id, expires_at FROM content_posts WHERE id = ? AND status = 'pending'",
            (post_id,),
        ).fetchone()
        if draft is None:
            connection.rollback()
            return None

        now_utc = datetime.now(timezone.utc)
        if draft["expires_at"] and draft["expires_at"] <= now_utc.isoformat():
            connection.execute(
                "UPDATE content_posts SET status = 'expired' WHERE id = ? AND status = 'pending'",
                (post_id,),
            )
            connection.commit()
            return None

        now_local = datetime.now(POST_TIMEZONE)
        earliest_allowed = now_local + timedelta(minutes=POST_SLOT_LEAD_MINUTES)
        for day_offset in range(15):
            day = now_local.date() + timedelta(days=day_offset)
            day_start = datetime.combine(day, time.min, tzinfo=POST_TIMEZONE).astimezone(timezone.utc)
            day_end = datetime.combine(day + timedelta(days=1), time.min, tzinfo=POST_TIMEZONE).astimezone(timezone.utc)
            day_start_text = day_start.isoformat()
            day_end_text = day_end.isoformat()

            reserved_count = connection.execute(
                """SELECT COUNT(*) FROM content_posts
                   WHERE status IN ('approved', 'sending', 'sent', 'needs_review')
                     AND scheduled_at >= ? AND scheduled_at < ?""",
                (day_start_text, day_end_text),
            ).fetchone()[0]
            if reserved_count >= MAX_POSTS_PER_DAY:
                continue

            for slot in POST_SLOTS:
                scheduled_local = datetime.combine(day, slot, tzinfo=POST_TIMEZONE)
                if scheduled_local <= earliest_allowed:
                    continue
                scheduled_utc = scheduled_local.astimezone(timezone.utc)
                scheduled_text = scheduled_utc.isoformat()
                occupied = connection.execute(
                    """SELECT 1 FROM content_posts
                       WHERE scheduled_at = ?
                         AND status IN ('approved', 'sending', 'sent', 'needs_review')
                       LIMIT 1""",
                    (scheduled_text,),
                ).fetchone()
                if occupied:
                    continue

                connection.execute(
                    """UPDATE content_posts
                       SET status = 'approved', scheduled_at = ?, last_error = NULL
                       WHERE id = ? AND status = 'pending'""",
                    (scheduled_text, post_id),
                )
                connection.commit()
                return scheduled_local

        connection.rollback()
        return None
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def reject_draft(post_id: int) -> bool:
    connection = _connect()
    try:
        cursor = connection.execute(
            "UPDATE content_posts SET status = 'rejected' WHERE id = ? AND status = 'pending'",
            (post_id,),
        )
        connection.commit()
        return cursor.rowcount == 1
    finally:
        connection.close()


def claim_ai_generation(slot_key: str) -> bool:
    """Claim one AI generation slot exactly once, including across restarts."""
    connection = _connect()
    try:
        connection.execute("BEGIN IMMEDIATE")
        cursor = connection.execute(
            """INSERT OR IGNORE INTO ai_generation_runs (slot_key, status, started_at)
               VALUES (?, 'generating', ?)""",
            (slot_key, datetime.now(timezone.utc).isoformat()),
        )
        connection.commit()
        return cursor.rowcount == 1
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def finish_ai_generation(
    slot_key: str,
    status: str,
    *,
    title: str | None = None,
    source_url: str | None = None,
    error: str | None = None,
) -> None:
    if status not in {"previewed", "skipped", "failed"}:
        raise ValueError("Нотўғри AI generation статуси")
    connection = _connect()
    try:
        connection.execute(
            """UPDATE ai_generation_runs
               SET status = ?, finished_at = ?, title = ?, source_url = ?, last_error = ?
               WHERE slot_key = ? AND status = 'generating'""",
            (
                status,
                datetime.now(timezone.utc).isoformat(),
                title,
                source_url,
                error[:500] if error else None,
                slot_key,
            ),
        )
        connection.commit()
    finally:
        connection.close()


def recent_ai_titles(limit: int = 10) -> list[str]:
    connection = _connect()
    try:
        rows = connection.execute(
            """SELECT title FROM ai_generation_runs
               WHERE title IS NOT NULL AND status = 'previewed'
               ORDER BY started_at DESC LIMIT ?""",
            (max(1, min(limit, 20)),),
        ).fetchall()
        return [str(row["title"]) for row in rows]
    finally:
        connection.close()


def register_channel_gate(
    chat_id: int,
    user_id: int,
    previous_permissions: dict,
    previous_until_date: str | None,
) -> None:
    connection = _connect()
    try:
        connection.execute(
            """INSERT OR REPLACE INTO channel_gate_pending
               (chat_id, user_id, status, created_at, previous_permissions, previous_until_date)
               VALUES (?, ?, 'pending', ?, ?, ?)""",
            (
                chat_id,
                user_id,
                datetime.now(timezone.utc).isoformat(),
                json.dumps(previous_permissions, ensure_ascii=False),
                previous_until_date,
            ),
        )
        connection.commit()
    finally:
        connection.close()


def is_channel_gate_pending(chat_id: int, user_id: int) -> bool:
    connection = _connect()
    try:
        row = connection.execute(
            "SELECT 1 FROM channel_gate_pending WHERE chat_id = ? AND user_id = ? AND status = 'pending'",
            (chat_id, user_id),
        ).fetchone()
        return row is not None
    finally:
        connection.close()


def get_channel_gate_restore_state(chat_id: int, user_id: int) -> dict | None:
    connection = _connect()
    try:
        row = connection.execute(
            """SELECT previous_permissions, previous_until_date
               FROM channel_gate_pending WHERE chat_id = ? AND user_id = ? AND status = 'pending'""",
            (chat_id, user_id),
        ).fetchone()
        if row is None:
            return None
        previous_permissions = json.loads(row["previous_permissions"]) if row["previous_permissions"] else None
        return {
            "previous_permissions": previous_permissions,
            "previous_until_date": row["previous_until_date"],
        }
    finally:
        connection.close()


def complete_channel_gate(chat_id: int, user_id: int) -> None:
    connection = _connect()
    try:
        connection.execute(
            "DELETE FROM channel_gate_pending WHERE chat_id = ? AND user_id = ? AND status = 'pending'",
            (chat_id, user_id),
        )
        connection.commit()
    finally:
        connection.close()


def supersede_channel_gate(chat_id: int, user_id: int) -> None:
    """Do not let the channel button undo an independent moderator restriction."""
    if content_store_config_error():
        return
    connection = _connect()
    try:
        connection.execute(
            """UPDATE channel_gate_pending SET status = 'superseded'
               WHERE chat_id = ? AND user_id = ? AND status = 'pending'""",
            (chat_id, user_id),
        )
        connection.commit()
    finally:
        connection.close()


def _claim_due_post() -> dict | None:
    now_text = datetime.now(timezone.utc).isoformat()
    connection = _connect()
    try:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            """SELECT id, body, photo_file_id FROM content_posts
               WHERE status = 'approved' AND scheduled_at <= ?
               ORDER BY scheduled_at, id LIMIT 1""",
            (now_text,),
        ).fetchone()
        if row is None:
            connection.commit()
            return None
        connection.execute(
            "UPDATE content_posts SET status = 'sending' WHERE id = ? AND status = 'approved'",
            (row["id"],),
        )
        connection.commit()
        return dict(row)
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def _move_late_posts_to_review() -> list[int]:
    """Never publish a post long after its approved time slot was missed."""
    cutoff = (datetime.now(timezone.utc) - timedelta(minutes=POST_LATE_GRACE_MINUTES)).isoformat()
    connection = _connect()
    try:
        connection.execute("BEGIN IMMEDIATE")
        rows = connection.execute(
            "SELECT id FROM content_posts WHERE status = 'approved' AND scheduled_at < ?",
            (cutoff,),
        ).fetchall()
        post_ids = [int(row["id"]) for row in rows]
        if post_ids:
            connection.executemany(
                """UPDATE content_posts
                   SET status = 'needs_review',
                       last_error = 'Тасдиқланган вақт ўтиб кетган; кечиккан пост автоматик чиқарилмади.'
                   WHERE id = ? AND status = 'approved'""",
                [(post_id,) for post_id in post_ids],
            )
        connection.commit()
        return post_ids
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def _mark_post(post_id: int, status: str, error: str | None = None) -> None:
    sent_at = datetime.now(timezone.utc).isoformat() if status == "sent" else None
    connection = _connect()
    try:
        connection.execute(
            """UPDATE content_posts
               SET status = ?, sent_at = COALESCE(?, sent_at), last_error = ?
               WHERE id = ?""",
            (status, sent_at, error[:500] if error else None, post_id),
        )
        connection.commit()
    finally:
        connection.close()


async def scheduled_publisher(bot: Bot) -> None:
    """Send only previously approved posts when their configured slot arrives."""
    while True:
        try:
            late_post_ids = _move_late_posts_to_review()
            for post_id in late_post_ids:
                log.warning("Тасдиқланган пост вақти ўтиб кетди; автоматик чиқарилмади (id=%s)", post_id)
                try:
                    await bot.send_message(
                        BOT_ADMIN_ID,
                        f"⚠️ Қоралама #{post_id} белгиланган вақтдан кеч қолди. Нотўғри пайтда чиқмаслиги учун автоматик жўнатмадим; керак бўлса янгидан /draft қилинг.",
                    )
                except Exception:
                    log.warning("Админга кечиккан пост ҳақида хабар етказилмади (id=%s)", post_id)

            post = _claim_due_post()
            while post is not None:
                try:
                    if post["photo_file_id"]:
                        await bot.send_photo(
                            chat_id=CHANNEL_ID,
                            photo=post["photo_file_id"],
                            caption=post["body"],
                        )
                    else:
                        await bot.send_message(
                            chat_id=CHANNEL_ID,
                            text=post["body"],
                            disable_web_page_preview=True,
                        )
                except Exception as exc:
                    # Do not retry automatically: the response may have been lost
                    # after Telegram accepted the post. An owner must check the channel.
                    _mark_post(post["id"], "needs_review", str(exc))
                    log.exception("Post жўнатиш натижаси ноаниқ; қўлда текшириш керак (id=%s)", post["id"])
                    try:
                        await bot.send_message(
                            BOT_ADMIN_ID,
                            f"⚠️ Қоралама #{post['id']} жўнатишида хато бўлди. Дубликат чиқармаслик учун қайта юбормадим; канални текширинг.",
                        )
                    except Exception:
                        log.warning("Админга пост хатоси ҳақида хабар етказилмади")
                else:
                    _mark_post(post["id"], "sent")
                    log.info("Тасдиқланган канал пости юборилди (id=%s)", post["id"])
                    try:
                        await bot.send_message(
                            BOT_ADMIN_ID,
                            f"✅ Қоралама #{post['id']} каналга жойланди.",
                        )
                    except Exception:
                        log.warning("Админга пост жойлангани ҳақида хабар етказилмади")
                post = _claim_due_post()
        except Exception:
            log.exception("Контент жадвалини текширишда хато; навбат қайта уринилади")
        await asyncio.sleep(PUBLISH_CHECK_SECONDS)
