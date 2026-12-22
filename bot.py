"""
Telegram Guruh Moderator va Yordamchi Boti (Fayz bot)
======================================================
Vazifalar:
  1. Shaxsiy chatda (/start):
     - Migratsiya xizmatlari (Zapret, Deport, Reestr, Jarima) haqida ma'lumot,
       xavfsizlik eslatmasi, telefon raqamlar va Admin/Kanal tugmalarini beradi.
  2. Guruhda moderatsiya:
     - Oddiy a'zolar tashlaydigan begona linklar (http/https, t.me/, @username,
       yashirin text_link va inline URL/web_app tugmalar) ni o'chiradi
       (o'z kanalingiz @deport_zapreet_ochish va admin @Bobur_fayzullayev1 bundan mustasno).
     - Boshqa kanal/guruhdan forward qilingan xabarlarni va begona kanal nomidan
       yuborilgan postlarni o'chiradi.
     - Aniq qimor/scam va so'kinish/haqorat so'zlarini o'chiradi (oddiy mijoz
       savollariga tegmaydi).
     - "Falonchi 70 odam qo'shdi" va chiqib ketish xizmat xabarlarini o'chiradi.
     - Bitta odam 1 soat ichida 3 marta qoida buzsa — 24 soatga yozishdan
       cheklaydi (mute).
     - Admin, creator, anonim admin va guruhga bog'langan o'z kanalingiz
       xabarlariga TEGMAYDI (API xatosida ham ehtiyotdan o'chirmaydi).
  3. Kanal uchun post:
     - Admin /draft орқали қўлда қоралама ҳам юбориши мумкин.
     - Тасдиқланган пост белгиланган маҳаллий вақтда каналга чиқади.
     - Навбат доимий дискда сақлангани тасдиқланмагунча жадваллаштириш ўчириқ.
  4. Янги аъзо канали:
     - Доимий сақлагич тайёр бўлса, каналга аъзо бўлмаган янги аъзонинг ёзиш ҳуқуқи вақтинча чекланади.
     - Каналга аъзо бўлиб шахсий текшириш тугмасини босганда, гуруҳнинг стандарт ҳуқуқлари тикланади.
"""

import asyncio
import logging
import os
import re
import time
from collections import OrderedDict, defaultdict
from datetime import datetime, timedelta, timezone

from aiohttp import web
from aiogram import Bot, Dispatcher, F
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    ChatPermissions,
    CallbackQuery,
    ChatMemberUpdated,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)
import crm_db
from content_publisher import (
    BOT_ADMIN_ID as CONTENT_ADMIN_ID,
    CHANNEL_GATE_ENABLED,
    CHANNEL_ID,
    CHANNEL_JOIN_URL,
    approve_draft,
    complete_channel_gate,
    content_store_config_error,
    create_draft,
    get_channel_gate_restore_state,
    is_channel_gate_pending,
    init_content_store,
    publishing_config_error,
    reject_draft,
    scheduled_publisher,
    supersede_channel_gate,
)

# ── Logging ──────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)
log = logging.getLogger(__name__)


def get_port() -> int:
    """PORT muhit o'zgaruvchisini xavfsiz o'qiydi (default: 8080)."""
    raw = os.getenv("PORT", "8080").strip()
    try:
        return int(raw) if raw else 8080
    except ValueError:
        log.warning("PORT noto'g'ri (%r), 8080 ishlatiladi", raw)
        return 8080


# ── Muhit o'zgaruvchilari ─────────────────────────────────────────────────────
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
PORT = get_port()

# ── O'z kanalingiz va admin kontaktlari (oq ro'yxat va aloqa) ────────────────
ALLOWED_HANDLES = {
    "deport_zapreet_ochish",
    "bobur_fayzullayev1",
}


def parse_crm_admin_ids(raw: str) -> set[int]:
    admin_ids: set[int] = set()
    for item in raw.split(","):
        item = item.strip()
        if not item:
            continue
        try:
            admin_id = int(item)
            if admin_id > 0:
                admin_ids.add(admin_id)
        except ValueError:
            log.warning("CRM_ADMIN_IDS ichida noto'g'ri Telegram ID: %r", item)
    return admin_ids


CRM_ADMIN_IDS = parse_crm_admin_ids(os.getenv("CRM_ADMIN_IDS", ""))

START_TEXT = (
    "🇷🇺 <b>РОССИЯГА КИРИШ ВА МИГРАЦИЯ БЎЙИЧА ЙЎЛ-ЙЎРИҚ</b>\n\n"
    "🔹 Запрет / кириш тақиқи\n"
    "🔹 Реестр\n"
    "🔹 Депорт ёки чиқариб юбориш\n"
    "🔹 Жарима ва сабаби номаълум ҳолатлар\n\n"
    "Бу бот мурожаатингизни керакли йўналишга йўналтиради. Шахсий ҳолат бўйича админга ёзинг.\n\n"
    "⚠️ Паспорт расми, карта маълумоти ва шахсий ҳужжатларни гуруҳга ёки ботга юборманг.\n\n"
    "👤 <b>Админ:</b> @Bobur_fayzullayev1\n"
    "📞 <b>Россия рақами</b> (Telegram, WhatsApp, IMO): <code>+79055383900</code>\n"
    "📞 <b>Ўзбекистон рақами:</b> <code>+998902255539</code>\n"
    "📢 <b>Расмий канал:</b> @deport_zapreet_ochish"
)

# Бу меню фақат мурожаатчини керакли йўналишга йўналтиради.
# Бот ҳеч қандай база текшируви ёки ҳуқуқий хулоса бермайди.
ISSUE_TOPICS = {
    "entry": "Запрет / кириш тақиқи",
    "registry": "Реестр",
    "deportation": "Депорт / чиқариб юбориш",
    "fine": "Жарима",
    "unknown": "Сабабини билмайман",
}

START_MENU_KEYBOARD = InlineKeyboardMarkup(
    inline_keyboard=[
        [
            InlineKeyboardButton(text="🚫 Запрет", callback_data="topic:entry"),
            InlineKeyboardButton(text="📋 Реестр", callback_data="topic:registry"),
        ],
        [
            InlineKeyboardButton(text="🛂 Депорт", callback_data="topic:deportation"),
            InlineKeyboardButton(text="⚖️ Жарима", callback_data="topic:fine"),
        ],
        [InlineKeyboardButton(text="❓ Сабабини билмайман", callback_data="topic:unknown")],
        [
            InlineKeyboardButton(
                text="💬 Админга ёзиш",
                url="https://t.me/Bobur_fayzullayev1",
            ),
            InlineKeyboardButton(
                text="📢 Расмий канал",
                url="https://t.me/deport_zapreet_ochish",
            ),
        ],
    ]
)

CONTACT_KEYBOARD = InlineKeyboardMarkup(
    inline_keyboard=[
        [
            InlineKeyboardButton(
                text="💬 Админга ёзиш",
                url="https://t.me/Bobur_fayzullayev1",
            ),
            InlineKeyboardButton(
                text="📢 Расмий канал",
                url="https://t.me/deport_zapreet_ochish",
            ),
        ]
    ]
)

# ── Filtr shablonlari ─────────────────────────────────────────────────────────
LINK_PATTERN = re.compile(
    r"(https?://\S+|t\.me/\S+|telegram\.me/\S+|@[A-Za-z0-9_]{4,})",
    re.IGNORECASE,
)

# Faqat aniq qimor/firibgarlik so'zlari
SPAM_WORDS = [
    "kazino",
    "stavka",
    "1xbet",
    "melbet",
    "казино",
    "ставки",
    "букмекер",
    "лёгкий заработок",
    "быстрый заработок",
]
SPAM_PATTERN = re.compile(
    r"(?<!\w)(?:" + "|".join(re.escape(w) for w in SPAM_WORDS) + r")(?!\w)",
    re.IGNORECASE,
)

# So'kinish / haqorat so'zlari (so'z chegarasi bilan — oddiy so'zlarga tegmaydi)
PROFANITY_WORDS = [
    # O'zbekcha
    "jalab", "jalap", "qotoq", "qotaq", "sikay", "sikey", "sikish",
    "am", "koting", "kot", "haromi", "xaromi", "onangni", "oxching",
    "blat", "blyat", "suka", "nahuy", "naxuy", "dalbayob", "dolboeb",
    # Ruscha
    "бля", "блять", "блядь", "сука", "нахуй", "похуй", "пиздец",
    "пизда", "хуй", "хуйня", "ебать", "ебал", "долбоеб", "долбоёб",
    "пидор", "пидорас", "гандон", "мудак", "уебок",
]
PROFANITY_PATTERN = re.compile(
    r"(?<!\w)(?:" + "|".join(re.escape(w) for w in PROFANITY_WORDS) + r")(?!\w)",
    re.IGNORECASE,
)

# 3 marta qoida buzsa 24 soatga mute
STRIKE_LIMIT = 3
STRIKE_WINDOW_SECONDS = 3600.0
MUTE_HOURS = 24

# Telegram anonim guruh admini bot ID si
GROUP_ANONYMOUS_BOT_ID = 1087968824

# Kesh va holatlar
_ADMIN_CACHE: dict[tuple[int, int], tuple[bool, float]] = {}
_LINKED_CHAT_CACHE: dict[int, tuple[int | None, float]] = {}
CACHE_TTL_SECONDS = 60.0
_CHANNEL_MEMBER_CACHE: OrderedDict[tuple[int, int], tuple[bool, float]] = OrderedDict()
_CHANNEL_MEMBER_CACHE_MAX = 20_000
_CHANNEL_MEMBER_TASKS: dict[tuple[int, int], asyncio.Task] = {}
_CHANNEL_MEMBER_GENERATIONS: dict[tuple[int, int], int] = defaultdict(int)
_CHANNEL_MEMBER_TASKS_LOCK = asyncio.Lock()
_CHANNEL_MEMBER_LOOKUP_LIMIT = asyncio.Semaphore(10)
_UNSUBSCRIBED_ATTEMPTS: OrderedDict[tuple[int, int], int] = OrderedDict()
_UNSUBSCRIBED_ATTEMPTS_MAX = 20_000
_UNSUBSCRIBED_FLOW_LOCK = asyncio.Lock()
_CHANNEL_GATE_PERMISSIONS = (
    "can_send_messages",
    "can_send_audios",
    "can_send_documents",
    "can_send_photos",
    "can_send_videos",
    "can_send_video_notes",
    "can_send_voice_notes",
    "can_send_polls",
    "can_send_other_messages",
    "can_add_web_page_previews",
)

_STRIKES: dict[tuple[int, int], list[float]] = defaultdict(list)
_STATE = {"polling_active": False, "content_store_ready": False, "crm_store_ready": False}


# ── Yordamchi funksiyalar ─────────────────────────────────────────────────────

def is_allowed_target(raw: str) -> bool:
    """Faqat o'z kanalingiz va adminingiz havolasiga ruxsat beradi."""
    cleaned = raw.strip().rstrip(".,!?;:)").lower()
    if cleaned.startswith("@"):
        return cleaned[1:] in ALLOWED_HANDLES
    for handle in ALLOWED_HANDLES:
        if cleaned in (
            f"https://t.me/{handle}",
            f"http://t.me/{handle}",
            f"t.me/{handle}",
            f"https://telegram.me/{handle}",
            f"telegram.me/{handle}",
        ):
            return True
    return False


async def is_admin(bot: Bot, chat_id: int, user_id: int) -> bool | None:
    """
    Foydalanuvchi admin/creator ekanligini tekshiradi (60s kesh).
    True=admin, False=oddiy a'zo, None=API xato (fail-safe: o'chirmaymiz).
    """
    now = time.monotonic()
    key = (chat_id, user_id)
    cached = _ADMIN_CACHE.get(key)
    if cached and (now - cached[1]) < CACHE_TTL_SECONDS:
        return cached[0]

    try:
        member = await bot.get_chat_member(chat_id, user_id)
        result = member.status in ("administrator", "creator")
        _ADMIN_CACHE[key] = (result, now)
        return result
    except Exception as e:
        log.warning("get_chat_member xatosi (chat=%s, user=%s): %s", chat_id, user_id, e)
        return None


async def get_linked_chat_id(bot: Bot, chat_id: int) -> tuple[int | None, bool]:
    """Guruhga bog'langan o'z kanalingiz ID sini qaytaradi (60s kesh)."""
    now = time.monotonic()
    cached = _LINKED_CHAT_CACHE.get(chat_id)
    if cached and (now - cached[1]) < CACHE_TTL_SECONDS:
        return cached[0], True

    try:
        chat = await bot.get_chat(chat_id)
        linked_id = chat.linked_chat_id
        _LINKED_CHAT_CACHE[chat_id] = (linked_id, now)
        return linked_id, True
    except Exception as e:
        log.warning("get_chat xatosi (chat=%s): %s", chat_id, e)
        return None, False


async def is_privileged_sender(message: Message) -> bool | None:
    """Adminlar, anonim adminlar va bog'langan o'z kanalingizni himoya qiladi."""
    if message.sender_chat:
        if message.sender_chat.id == message.chat.id:
            return True
        linked_id, ok = await get_linked_chat_id(message.bot, message.chat.id)
        if not ok:
            return None
        if linked_id is not None and message.sender_chat.id == linked_id:
            return True
        return False

    if message.is_automatic_forward:
        return True

    if not message.from_user:
        return None

    if message.from_user.id == GROUP_ANONYMOUS_BOT_ID:
        return True

    return await is_admin(message.bot, message.chat.id, message.from_user.id)


def has_hidden_or_plain_link(message: Message) -> bool:
    """Begona linklarni (oddiy va yashirin text_link) aniqlaydi; o'z linkimizga tegmaydi."""
    content = (message.text or message.caption or "").strip()
    if content:
        for match in LINK_PATTERN.finditer(content):
            if not is_allowed_target(match.group(0)):
                return True

    entities = (message.entities or []) + (message.caption_entities or [])
    for ent in entities:
        if ent.type == "text_link":
            if not ent.url or not is_allowed_target(ent.url):
                return True
        elif ent.type == "url" and content:
            url_slice = content[ent.offset : ent.offset + ent.length]
            if not is_allowed_target(url_slice):
                return True

    return False


def has_inline_url_button(message: Message) -> bool:
    """Xabar ostidagi inline tugmalarda begona url/web_app bor-yo'qligini tekshiradi."""
    markup = message.reply_markup
    if not markup or not getattr(markup, "inline_keyboard", None):
        return False

    for row in markup.inline_keyboard:
        for btn in row:
            if btn.url and not is_allowed_target(btn.url):
                return True
            if btn.login_url or btn.web_app:
                return True

    return False


def has_spam_word(message: Message) -> bool:
    """Aniq spam so'zlar bor-yo'qligini tekshiradi."""
    content = message.text or message.caption or ""
    return bool(content and SPAM_PATTERN.search(content))


def has_profanity(message: Message) -> bool:
    """So'kinish / haqorat so'zlar bor-yo'qligini tekshiradi."""
    content = message.text or message.caption or ""
    return bool(content and PROFANITY_PATTERN.search(content))


def _permissions_to_dict(value) -> dict | None:
    """Extract only Telegram permission flags from a permissions/member object."""
    if value is None:
        return None
    if hasattr(value, "model_dump"):
        data = value.model_dump(exclude_none=True)
    elif isinstance(value, dict):
        data = value
    else:
        data = {
            name: getattr(value, name)
            for name in _CHANNEL_GATE_PERMISSIONS
            if getattr(value, name, None) is not None
        }
    result = {name: data[name] for name in _CHANNEL_GATE_PERMISSIONS if name in data}
    return result or None


def _member_permission_snapshot(member) -> dict | None:
    """ChatMemberRestricted stores permission flags directly on the member."""
    nested = getattr(member, "permissions", None)
    if nested is not None:
        return _permissions_to_dict(nested)
    return _permissions_to_dict(member)


def _serialize_until_date(value) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return (value if value.tzinfo else value.replace(tzinfo=timezone.utc)).isoformat()
    try:
        return datetime.fromtimestamp(float(value), timezone.utc).isoformat()
    except (TypeError, ValueError, OverflowError):
        return None


def _is_future_until_date(value) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            return False
    if isinstance(value, datetime):
        return value > datetime.now(value.tzinfo or timezone.utc)
    try:
        return float(value) > time.time()
    except (TypeError, ValueError):
        return False


def _permissions_for_restore(snapshot: dict | None, default_permissions) -> ChatPermissions | None:
    data = _permissions_to_dict(snapshot) if snapshot is not None else _permissions_to_dict(default_permissions)
    if not data:
        return None
    try:
        return ChatPermissions(**data)
    except (TypeError, ValueError):
        return None


def _is_full_channel_gate_restriction(member) -> bool:
    if member.status != "restricted" or not bool(getattr(member, "is_member", False)):
        return False
    permissions = _member_permission_snapshot(member)
    if not permissions or permissions.get("can_send_messages") is not False:
        return False
    return not any(permissions.get(name) is True for name in _CHANNEL_GATE_PERMISSIONS)


def _cache_channel_status(key: tuple[int, int], status: bool) -> None:
    _CHANNEL_MEMBER_CACHE[key] = (status, time.monotonic())
    _CHANNEL_MEMBER_CACHE.move_to_end(key)
    while len(_CHANNEL_MEMBER_CACHE) > _CHANNEL_MEMBER_CACHE_MAX:
        old_key, _ = _CHANNEL_MEMBER_CACHE.popitem(last=False)
        if old_key not in _CHANNEL_MEMBER_TASKS:
            _CHANNEL_MEMBER_GENERATIONS.pop(old_key, None)


def invalidate_channel_status(chat_id: int, user_id: int) -> None:
    key = (chat_id, user_id)
    _CHANNEL_MEMBER_CACHE.pop(key, None)
    if key in _CHANNEL_MEMBER_TASKS:
        _CHANNEL_MEMBER_GENERATIONS[key] += 1
    else:
        _CHANNEL_MEMBER_GENERATIONS.pop(key, None)


async def _fetch_channel_status(bot: Bot, user_id: int) -> bool | None:
    async with _CHANNEL_MEMBER_LOOKUP_LIMIT:
        try:
            member = await bot.get_chat_member(CHANNEL_ID, user_id)
            return is_channel_subscriber(member)
        except Exception as exc:
            log.warning("Канал аъзолиги текширилмади; аъзога чеклов қўйилмади (user=%s): %s", user_id, exc)
            return None


async def get_channel_subscription_status(
    bot: Bot,
    chat_id: int,
    user_id: int,
    *,
    force_refresh: bool = False,
) -> bool | None:
    """Cache member checks for one minute and coalesce concurrent misses."""
    key = (chat_id, user_id)
    now = time.monotonic()
    cached = _CHANNEL_MEMBER_CACHE.get(key)
    if not force_refresh and cached and now - cached[1] < CACHE_TTL_SECONDS:
        _CHANNEL_MEMBER_CACHE.move_to_end(key)
        return cached[0]

    async with _CHANNEL_MEMBER_TASKS_LOCK:
        now = time.monotonic()
        cached = _CHANNEL_MEMBER_CACHE.get(key)
        if not force_refresh and cached and now - cached[1] < CACHE_TTL_SECONDS:
            _CHANNEL_MEMBER_CACHE.move_to_end(key)
            return cached[0]
        if force_refresh:
            _CHANNEL_MEMBER_CACHE.pop(key, None)
            _CHANNEL_MEMBER_GENERATIONS[key] += 1
            generation = _CHANNEL_MEMBER_GENERATIONS[key]
            task = asyncio.create_task(_fetch_channel_status(bot, user_id))
            _CHANNEL_MEMBER_TASKS[key] = task
        else:
            task = _CHANNEL_MEMBER_TASKS.get(key)
            if task is None:
                generation = _CHANNEL_MEMBER_GENERATIONS[key]
                task = asyncio.create_task(_fetch_channel_status(bot, user_id))
                _CHANNEL_MEMBER_TASKS[key] = task
            else:
                generation = _CHANNEL_MEMBER_GENERATIONS[key]

    try:
        status = await task
    finally:
        async with _CHANNEL_MEMBER_TASKS_LOCK:
            if _CHANNEL_MEMBER_TASKS.get(key) is task:
                _CHANNEL_MEMBER_TASKS.pop(key, None)
    newer_task = None
    stale_generation = False
    async with _CHANNEL_MEMBER_TASKS_LOCK:
        if generation != _CHANNEL_MEMBER_GENERATIONS.get(key, 0):
            stale_generation = True
            current = _CHANNEL_MEMBER_CACHE.get(key)
            newer_task = _CHANNEL_MEMBER_TASKS.get(key)
            if current is not None:
                return current[0]
            if key not in _CHANNEL_MEMBER_TASKS:
                _CHANNEL_MEMBER_GENERATIONS.pop(key, None)
        elif status is not None:
            _cache_channel_status(key, status)
        elif key not in _CHANNEL_MEMBER_TASKS:
            _CHANNEL_MEMBER_GENERATIONS.pop(key, None)
    if stale_generation:
        if newer_task is not None and newer_task is not task:
            return await get_channel_subscription_status(bot, chat_id, user_id)
        return None
    return status


async def record_violation_and_maybe_mute(message: Message) -> None:
    """1 soat ichida 3 marta qoida buzgan foydalanuvchini 24 soatga mute qiladi."""
    if not message.from_user:
        return

    now = time.monotonic()
    key = (message.chat.id, message.from_user.id)
    recent = [t for t in _STRIKES[key] if (now - t) < STRIKE_WINDOW_SECONDS]
    recent.append(now)
    _STRIKES[key] = recent

    if len(recent) >= STRIKE_LIMIT:
        _STRIKES[key] = []
        try:
            await message.bot.restrict_chat_member(
                chat_id=message.chat.id,
                user_id=message.from_user.id,
                permissions=ChatPermissions(can_send_messages=False),
                until_date=timedelta(hours=MUTE_HOURS),
            )
            try:
                supersede_channel_gate(message.chat.id, message.from_user.id)
            except Exception:
                log.exception("Канал текшируви ҳолатини бекорлаб бўлмади (user=%s)", message.from_user.id)
            log.info(
                "24 soatga cheklandi (mute) | chat=%s | user=%s",
                message.chat.id,
                message.from_user.id,
            )
        except Exception as e:
            log.warning(
                "Mute qilishda xato (guruhda 'Foydalanuvchilarni bloklash' huquqini yoqing): %s",
                e,
            )


async def safe_delete(message: Message, reason: str, count_strike: bool = False) -> None:
    """Xabarni o'chiradi va kerak bo'lsa qoidabuzarlikni hisoblaydi."""
    try:
        await message.delete()
        log.info(
            "O'chirildi (%s) | chat=%s | user=%s | text=%.60s",
            reason,
            message.chat.id,
            getattr(message.from_user, "id", "?"),
            (message.text or message.caption or "")[:60],
        )
        if count_strike:
            await record_violation_and_maybe_mute(message)
    except Exception as e:
        log.warning("O'chirishda xato (%s): %s", reason, e)


def is_channel_subscriber(member) -> bool:
    if member.status in ("member", "administrator", "creator"):
        return True
    return member.status == "restricted" and bool(getattr(member, "is_member", False))


async def _restore_channel_gate(bot: Bot, chat_id: int, user_id: int) -> bool:
    """Restore the pre-gate permissions without undoing a later moderator change."""
    state = get_channel_gate_restore_state(chat_id, user_id)
    if state is None:
        return False
    member = await bot.get_chat_member(chat_id, user_id)
    if not _is_full_channel_gate_restriction(member):
        return False
    previous_until = state.get("previous_until_date")
    current_until = _serialize_until_date(getattr(member, "until_date", None))
    if _is_future_until_date(current_until):
        if not previous_until or not _is_future_until_date(previous_until):
            return False
        current_dt = datetime.fromisoformat(current_until)
        previous_dt = datetime.fromisoformat(previous_until)
        if abs((current_dt - previous_dt).total_seconds()) > 2:
            return False
    group = await bot.get_chat(chat_id)

    if previous_until and not _is_future_until_date(previous_until):
        # A timed restriction that expired while the user was gated should not
        # become an indefinite restriction when we restore the old snapshot.
        permissions = _permissions_for_restore(None, group.permissions)
        restore_until = None
    else:
        permissions = _permissions_for_restore(state.get("previous_permissions"), group.permissions)
        restore_until = datetime.fromisoformat(previous_until) if previous_until else None
    if permissions is None:
        return False

    await bot.restrict_chat_member(
        chat_id=chat_id,
        user_id=user_id,
        permissions=permissions,
        until_date=restore_until,
    )
    complete_channel_gate(chat_id, user_id)
    return True


def _record_unsubscribed_attempt(chat_id: int, user_id: int) -> int:
    key = (chat_id, user_id)
    attempt = min(_UNSUBSCRIBED_ATTEMPTS.get(key, 0) + 1, 3)
    _UNSUBSCRIBED_ATTEMPTS[key] = attempt
    _UNSUBSCRIBED_ATTEMPTS.move_to_end(key)
    while len(_UNSUBSCRIBED_ATTEMPTS) > _UNSUBSCRIBED_ATTEMPTS_MAX:
        _UNSUBSCRIBED_ATTEMPTS.popitem(last=False)
    return attempt


async def _reply_channel_subscription_warning(message: Message, attempt: int) -> bool:
    user = message.from_user
    if user is None:
        return False
    if attempt == 1:
        warning = (
            "⚠️ Гуруҳда ёзиш учун расмий каналга аъзо бўлиб, «Обунани текшириш»ни босинг. "
            "Бу биринчи огоҳлантириш: ҳозирги хабарингиз қолади. Кейинги битта обунасиз хабарингиз ҳам қолади; "
            "ундан кейинги хабарлар ўчирилади."
        )
    else:
        warning = (
            "⚠️ Иккинчи ва охирги огоҳлантириш: расмий каналга аъзо бўлиб, обунани текширинг. "
            "Кейинги обунасиз хабарингиз ўчирилади."
        )
    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="📢 Расмий каналга қўшилиш", url=CHANNEL_JOIN_URL)],
            [InlineKeyboardButton(text="✅ Обунани текшириш", callback_data=f"gate:verify:{user.id}")],
        ]
    )
    try:
        await message.reply(
            warning,
            reply_markup=keyboard,
            disable_web_page_preview=True,
        )
        return True
    except Exception as exc:
        # Keep the first two member messages even when the warning cannot be sent.
        log.warning("Каналга аъзолик огоҳлантириши жавоб қилиб юборилмади (user=%s): %s", user.id, exc)
        return False


async def enforce_channel_subscription_on_message(message: Message) -> bool:
    """Warn twice without removing messages, then delete further unsubscribed posts."""
    user = message.from_user
    if (
        not CHANNEL_GATE_ENABLED
        or message.chat.type != "supergroup"
        or user is None
        or user.is_bot
    ):
        return False

    subscribed = await get_channel_subscription_status(message.bot, message.chat.id, user.id)
    if subscribed is True:
        _UNSUBSCRIBED_ATTEMPTS.pop((message.chat.id, user.id), None)
        return False
    if subscribed is None:
        return False

    async with _UNSUBSCRIBED_FLOW_LOCK:
        # A verification button may have refreshed membership while this update
        # waited for the warning flow.
        subscribed = await get_channel_subscription_status(message.bot, message.chat.id, user.id)
        if subscribed is True:
            _UNSUBSCRIBED_ATTEMPTS.pop((message.chat.id, user.id), None)
            return False
        if subscribed is None:
            return False

        # Rescue any user restricted by an older bot version. Do not replace the
        # saved permission snapshot until they verify their subscription.
        if _STATE["content_store_ready"]:
            try:
                if is_channel_gate_pending(message.chat.id, user.id):
                    await safe_delete(message, "legacy_channel_gate_pending")
                    return True
            except Exception as exc:
                log.warning("Эски канал чеклови ҳолати ўқилмади (user=%s): %s", user.id, exc)

        attempt = _record_unsubscribed_attempt(message.chat.id, user.id)
        if attempt <= 2:
            sent = await _reply_channel_subscription_warning(message, attempt)
            if not sent:
                key = (message.chat.id, user.id)
                if attempt <= 1:
                    _UNSUBSCRIBED_ATTEMPTS.pop(key, None)
                else:
                    _UNSUBSCRIBED_ATTEMPTS[key] = attempt - 1
            # Let the ordinary spam/link moderation continue for these two posts.
            return False

        await safe_delete(message, "channel_subscription_required")
        return True


async def enforce_one_message_per_day(message: Message) -> bool:
    """Allow one ordinary group message per 24 hours and silently restrict rest."""
    user = message.from_user
    if (
        message.chat.type not in ("group", "supergroup")
        or user is None
        or user.is_bot
    ):
        return False

    try:
        claim = crm_db.claim_group_message(message.chat.id, user.id)
    except Exception:
        log.exception(
            "24 соатлик гуруҳ чегараси сақланмади (chat=%s, user=%s)",
            message.chat.id,
            user.id,
        )
        return False

    if claim["blocked"]:
        try:
            await message.delete()
        except Exception as exc:
            log.warning(
                "24 соатлик чегарадаги хабар ўчирилмади (chat=%s, user=%s): %s",
                message.chat.id,
                user.id,
                exc,
            )
        return True

    try:
        await message.bot.restrict_chat_member(
            chat_id=message.chat.id,
            user_id=user.id,
            permissions=ChatPermissions(can_send_messages=False),
            until_date=timedelta(hours=24),
        )
    except Exception as exc:
        log.warning(
            "24 соатлик чегарани қўйиб бўлмади (chat=%s, user=%s): %s",
            message.chat.id,
            user.id,
            exc,
        )

    if claim["first"]:
        try:
            await message.reply(
                "Ҳурматли фойдаланувчи, мурожаатингиз қабул қилинди. "
                "Шахсий ёрдам учун админ билан Telegramда боғланинг: @Bobur_fayzullayev1\n"
                "Расмий канал: @deport_zapreet_ochish",
                disable_web_page_preview=True,
            )
        except Exception as exc:
            log.warning(
                "Биринчи мурожаат жавоби юборилмади (chat=%s, user=%s): %s",
                message.chat.id,
                user.id,
                exc,
            )
    return False


# ── Handlerlar ────────────────────────────────────────────────────────────────


def record_crm_contact(message: Message, source: str) -> bool:
    user = message.from_user
    if user is None or user.is_bot:
        return False
    try:
        return crm_db.upsert_client(
            telegram_user_id=user.id,
            first_name=user.first_name,
            last_name=user.last_name,
            username=user.username,
            first_message=crm_db.safe_message_text(message),
            source=source,
        )
    except Exception:
        log.exception("CRM клиенти сақланмади (user=%s, source=%s)", user.id, source)
        return False


def format_crm_client(row) -> str:
    name_parts = [row["first_name"] or "", row["last_name"] or ""]
    name = " ".join(part for part in name_parts if part).strip() or "Номаълум"
    username = f"@{row['username']}" if row["username"] else "—"
    assigned = row["assigned_admin"] or "—"
    return (
        f"#{row['telegram_user_id']} · {name}\n"
        f"Username: {username}\n"
        f"Ҳолат: {row['status']} | Манба: {row['last_source'] or row['source']}\n"
        f"Тайинланган админ: {assigned}\n"
        f"Биринчи хабар: {row['first_message'] or '—'}"
    )

def setup_handlers(dp: Dispatcher) -> None:

    # 0) Shaxsiy chatda /start bosilganda
    @dp.message(CommandStart(), F.chat.type == "private")
    async def on_private_start(message: Message) -> None:
        record_crm_contact(message, "private")
        await message.answer(
            START_TEXT,
            parse_mode=ParseMode.HTML,
            reply_markup=START_MENU_KEYBOARD,
            disable_web_page_preview=True,
        )

    @dp.message(Command("myid"), F.chat.type == "private")
    async def on_private_my_id(message: Message) -> None:
        if message.from_user:
            record_crm_contact(message, "private")
            await message.answer(
                f"Telegram ID рақамингиз: {message.from_user.id}\n"
                "Бу рақамни hosting’да BOT_ADMIN_ID сифатида қўйиш учун ишлатинг."
            )

    @dp.message(Command("draft"), F.chat.type == "private")
    async def on_private_content_draft(message: Message) -> None:
        if not message.from_user:
            return
        record_crm_contact(message, "private")
        if CONTENT_ADMIN_ID is None:
            await message.answer(
                "Контент навбати ҳали созланмаган. Аввал /myid орқали Telegram ID’ни олиб, "
                "hosting’да BOT_ADMIN_ID қилиб белгиланг."
            )
            return
        if message.from_user.id != CONTENT_ADMIN_ID:
            return

        config_error = publishing_config_error()
        if config_error:
            await message.answer(
                "Контент навбати ҳозирча ўчириқ; ҳеч нарса жўнатилмайди. "
                f"Созлаш керак: {config_error}"
            )
            return

        raw_content = message.caption or message.text or ""
        body = re.sub(r"^/draft(?:@\w+)?(?:\s+|\n)?", "", raw_content, count=1, flags=re.IGNORECASE).strip()
        photo_file_id = message.photo[-1].file_id if message.photo else None
        max_length = 800 if photo_file_id else 3800
        if not body:
            await message.answer(
                "Пост матнини /draft дан кейин ёзинг. Расм қўшсангиз, расм caption’и ҳам /draft билан бошлансин."
            )
            return
        if len(body) > max_length:
            await message.answer(
                f"Матн жуда узун: {'расмли пост' if photo_file_id else 'матнли пост'} учун "
                f"{max_length} белгидан оширманг."
            )
            return

        try:
            post_id = create_draft(body, photo_file_id)
        except Exception:
            log.exception("Қоралама сақланмади")
            await message.answer("Қоралама сақланмади. Ҳеч қаерга жўнатилмади; админ логини текшириши керак.")
            return

        keyboard = InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="✅ Тасдиқлаш ва жадвалга қўшиш", callback_data=f"content:approve:{post_id}")],
                [InlineKeyboardButton(text="❌ Рад этиш", callback_data=f"content:reject:{post_id}")],
            ]
        )
        preview = (
            f"📝 ҚОРАЛАМА #{post_id}\n\n{body}\n\n"
            "Тасдиқласангиз, кейинги бўш вақтга қўшилади.\n"
            "⚠️ Манба ва санани текширинг; мижознинг шахсий маълумоти ёки ҳужжатини қўшманг. "
            "Бот мазмуннинг ҳуқуқий аниқлигини текширмайди."
        )
        if photo_file_id:
            await message.answer_photo(photo=photo_file_id, caption=preview, reply_markup=keyboard)
        else:
            await message.answer(preview, reply_markup=keyboard, disable_web_page_preview=True)

    @dp.message(Command("crm"), F.chat.type == "private")
    async def on_crm_command(message: Message) -> None:
        if message.from_user is None:
            return
        if message.from_user.id not in CRM_ADMIN_IDS:
            await message.answer(
                "🚫 Бу CRM интерфейсига кириш ҳуқуқингиз йўқ."
            )
            return

        raw = (message.text or "").strip()
        parts = raw.split(maxsplit=2)
        subcommand = parts[1].lower() if len(parts) > 1 else ""

        if subcommand in ("", "help"):
            if subcommand == "help":
                await message.answer(
                    "📋 <b>CRM буйруқлари</b>\n\n"
                    "/crm — умумий кўрик\n"
                    "/crm today — бугунги клиентлар\n"
                    "/crm new — янги клиентлар\n"
                    "/crm stats — статистика\n"
                    "/crm search сўз — клиент қидириш\n"
                    "/crm status TelegramID status — ҳолатни ўзгартириш\n"
                    "Statusлар: new, reviewed, assigned, resolved",
                    parse_mode=ParseMode.HTML,
                )
            else:
                stats = crm_db.crm_stats()
                await message.answer(
                    "📊 <b>CRM умумий кўрик</b>\n"
                    f"Жами: {stats['total']}\n"
                    f"Бугунги: {stats['today']}\n"
                    f"Янги: {stats['new']} | Кўриб чиқилган: {stats['reviewed']}\n"
                    f"Тайинланган: {stats['assigned']} | Ечилган: {stats['resolved']}",
                    parse_mode=ParseMode.HTML,
                )
            return

        try:
            if subcommand == "today":
                rows = crm_db.list_clients(today_only=True)
                title = "📅 Бугунги клиентлар"
            elif subcommand == "new":
                rows = crm_db.list_clients(status="new")
                title = "🆕 Янги клиентлар"
            elif subcommand == "stats":
                stats = crm_db.crm_stats()
                await message.answer(
                    "📈 <b>CRM статистикаси</b>\n"
                    f"Жами клиентлар: {stats['total']}\n"
                    f"Бугунги: {stats['today']}\n"
                    f"new: {stats['new']} · reviewed: {stats['reviewed']} · "
                    f"assigned: {stats['assigned']} · resolved: {stats['resolved']}",
                    parse_mode=ParseMode.HTML,
                )
                return
            elif subcommand == "search":
                query = parts[2].strip() if len(parts) > 2 else ""
                if not query:
                    await message.answer("Қидириш учун сўз ёки Telegram ID киритинг.")
                    return
                rows = crm_db.list_clients(search=query)
                title = f"🔎 Қидирув: {query}"
            elif subcommand == "status":
                status_parts = parts[2].split() if len(parts) > 2 else []
                if len(status_parts) < 2:
                    await message.answer(
                        "Формат: /crm status TelegramID status\n"
                        "Status: new, reviewed, assigned, resolved"
                    )
                    return
                try:
                    user_id = int(status_parts[0])
                except ValueError:
                    await message.answer("Telegram ID фақат рақамдан иборат бўлиши керак.")
                    return
                status_value = status_parts[1].lower()
                assigned_admin = str(message.from_user.id) if status_value == "assigned" else None
                updated = crm_db.set_client_status(
                    user_id,
                    status_value,
                    assigned_admin,
                )
                await message.answer(
                    f"✅ Клиент #{user_id} ҳолати {status_value} қилиб ўзгартирилди."
                    if updated
                    else f"⚠️ Клиент #{user_id} топилмади."
                )
                return
            else:
                await message.answer(
                    "Номаълум CRM буйруғи. Йўриқнома учун /crm help."
                )
                return

            if not rows:
                await message.answer(f"{title}\nКлиентлар топилмади.")
                return
            await message.answer(
                f"<b>{title}</b>\n\n"
                + "\n\n".join(format_crm_client(row) for row in rows),
                parse_mode=ParseMode.HTML,
                disable_web_page_preview=True,
            )
        except Exception:
            log.exception("CRM буйруғини бажариб бўлмади")
            await message.answer("CRM маълумотини ҳозирча олиб бўлмади.")

    @dp.message(F.chat.type == "private")
    async def on_private_contact(message: Message) -> None:
        if (message.text or "").strip().startswith("/"):
            return
        record_crm_contact(message, "private")

    # Йўналиш тугмалари шахсий ҳужжат ёки иш тафсилотларини сўрамайди.
    @dp.callback_query(F.data.startswith("topic:"))
    async def on_topic_selected(callback: CallbackQuery) -> None:
        topic_key = (callback.data or "").partition(":")[2]
        topic = ISSUE_TOPICS.get(topic_key)
        await callback.answer()

        if (
            topic is None
            or not isinstance(callback.message, Message)
            or callback.message.chat.type != "private"
        ):
            return
        if callback.message:
            record_crm_contact(callback.message, "private")

        await callback.message.answer(
            f"🔹 Танланган мавзу: <b>{topic}</b>.\n\n"
            "Бот базаларни текширмайди ва ҳуқуқий хулоса бермайди. Паспорт ёки бошқа "
            "ҳужжатларни ботга юборманг. Шахсий мурожаат учун расмий админга ёзинг:",
            parse_mode=ParseMode.HTML,
            reply_markup=CONTACT_KEYBOARD,
            disable_web_page_preview=True,
        )

    @dp.callback_query(F.data.startswith("content:"))
    async def on_content_approval(callback: CallbackQuery) -> None:
        if CONTENT_ADMIN_ID is None or callback.from_user.id != CONTENT_ADMIN_ID:
            await callback.answer("Бу тасдиқ тугмаси фақат белгиланган админ учун.", show_alert=True)
            return

        parts = (callback.data or "").split(":")
        if len(parts) != 3 or not parts[2].isdigit():
            await callback.answer("Тугма маълумоти нотўғри.", show_alert=True)
            return
        action, post_id = parts[1], int(parts[2])

        if action == "approve":
            config_error = publishing_config_error()
            if config_error:
                await callback.answer("Жадваллаштириш созланмаган.", show_alert=True)
                return
            try:
                scheduled_at = approve_draft(post_id)
            except Exception:
                log.exception("Қоралама навбатга қўшилмади (id=%s)", post_id)
                await callback.answer("Қоралама сақланмади; жўнатилмайди.", show_alert=True)
                return
            if scheduled_at is None:
                await callback.answer("Қоралама рад этилган/муддати ўтган ёки бўш вақт топилмади.", show_alert=True)
                return
            await callback.answer("Тасдиқланди ва навбатга қўшилди.")
            if isinstance(callback.message, Message):
                await callback.message.edit_reply_markup(reply_markup=None)
                await callback.message.answer(
                    f"✅ Қабул қилинди. Режа вақти: {scheduled_at:%Y-%m-%d %H:%M} ({scheduled_at.tzname()}).\n"
                    "Пост шу вақт келмагунча каналга чиқмайди."
                )
        elif action == "reject":
            if reject_draft(post_id):
                await callback.answer("Қоралама рад этилди; жўнатилмайди.")
                if isinstance(callback.message, Message):
                    await callback.message.edit_reply_markup(reply_markup=None)
            else:
                await callback.answer("Қоралама аллақачон кўриб чиқилган.", show_alert=True)
        else:
            await callback.answer("Номаълум амал.", show_alert=True)

    @dp.callback_query(F.data.startswith("gate:verify:"))
    async def on_channel_gate_verify(callback: CallbackQuery) -> None:
        parts = (callback.data or "").split(":")
        if len(parts) != 3 or not parts[2].isdigit():
            await callback.answer("Текширув тугмаси нотўғри.", show_alert=True)
            return
        target_user_id = int(parts[2])
        if callback.from_user.id != target_user_id:
            await callback.answer("Бу тугма бошқа янги аъзо учун.", show_alert=True)
            return
        if not isinstance(callback.message, Message) or callback.message.chat.type != "supergroup":
            await callback.answer("Текширув гуруҳда ишлайди.", show_alert=True)
            return
        chat_id = callback.message.chat.id
        if not _STATE["content_store_ready"]:
            try:
                current_member = await callback.bot.get_chat_member(chat_id, target_user_id)
            except Exception:
                await callback.answer("Гуруҳ ҳолатини текшириб бўлмади. Кейинроқ яна босинг.", show_alert=True)
                return
            if _is_full_channel_gate_restriction(current_member):
                await callback.answer("Аввалги ҳуқуқлар ҳолати сақланмаган; чекловни админ орқали тиклаш керак.", show_alert=True)
                return
            subscribed = await get_channel_subscription_status(
                callback.bot,
                chat_id,
                target_user_id,
                force_refresh=True,
            )
            if subscribed is None:
                await callback.answer("Канал аъзолигини ҳозир текшириб бўлмади. Кейинроқ яна босинг.", show_alert=True)
                return
            if not subscribed:
                await callback.answer("Аввал расмий каналга аъзо бўлинг, кейин текширишни босинг.", show_alert=True)
                return
            # No restriction is active for new join checks; successful
            # verification clears the two-warning counter.
            _cache_channel_status((chat_id, target_user_id), True)
            _UNSUBSCRIBED_ATTEMPTS.pop((chat_id, target_user_id), None)
            await callback.answer("Обуна тасдиқланди. Кейинги хабарингиз гуруҳда кўринади.")
            rows = []
            if callback.message.reply_markup:
                for row in callback.message.reply_markup.inline_keyboard:
                    remaining = [button for button in row if button.callback_data != callback.data]
                    if remaining:
                        rows.append(remaining)
            try:
                await callback.message.edit_reply_markup(
                    reply_markup=InlineKeyboardMarkup(inline_keyboard=rows) if rows else None
                )
            except Exception:
                log.debug("Тасдиқланган обуна тугмаси хабардан олиб ташланмади")
            return
        try:
            restore_state = get_channel_gate_restore_state(chat_id, target_user_id)
        except Exception as exc:
            log.warning("Канал текшируви ҳолати ўқилмади (user=%s): %s", target_user_id, exc)
            await callback.answer("Текширувни ҳозирча якунлаб бўлмади. Бироздан кейин уриниб кўринг.", show_alert=True)
            return
        if restore_state is None:
            # This can be a delete-only prompt if Telegram could not apply a
            # restriction. Never restore permissions without a saved snapshot.
            try:
                current_member = await callback.bot.get_chat_member(chat_id, target_user_id)
            except Exception:
                await callback.answer("Гуруҳ ҳолатини текшириб бўлмади. Админга мурожаат қилинг.", show_alert=True)
                return
            if _is_full_channel_gate_restriction(current_member):
                await callback.answer("Аввалги ҳуқуқлар ҳолати топилмади; чекловни админ билан тикланг.", show_alert=True)
                return
            subscribed = await get_channel_subscription_status(
                callback.bot,
                chat_id,
                target_user_id,
                force_refresh=True,
            )
            if subscribed is None:
                await callback.answer("Канал аъзолигини ҳозир текшириб бўлмади. Кейинроқ яна босинг.", show_alert=True)
                return
            if not subscribed:
                await callback.answer("Аввал расмий каналга аъзо бўлинг, кейин текширишни босинг.", show_alert=True)
                return
            _cache_channel_status((chat_id, target_user_id), True)
            _UNSUBSCRIBED_ATTEMPTS.pop((chat_id, target_user_id), None)
            await callback.answer("Обуна тасдиқланди. Кейинги хабарингиз гуруҳда кўринади.")
            try:
                await callback.message.edit_reply_markup(reply_markup=None)
            except Exception:
                log.debug("Тасдиқланган обуна тугмаси хабардан олиб ташланмади")
            return

        try:
            group_member = await callback.bot.get_chat_member(chat_id, target_user_id)
        except Exception as exc:
            log.warning("Гуруҳдаги аъзо ҳолати текширилмади (user=%s): %s", target_user_id, exc)
            await callback.answer("Гуруҳ ҳолатини текшириб бўлмади. Кейинроқ уриниб кўринг.", show_alert=True)
            return
        if not _is_full_channel_gate_restriction(group_member):
            try:
                supersede_channel_gate(chat_id, target_user_id)
            except Exception:
                log.exception("Аъзо ҳуқуқлари ўзгарган канал текширувини бекорлаб бўлмади (user=%s)", target_user_id)
            await callback.answer("Гуруҳдаги чеклов админ томонидан ўзгарган; ҳуқуқни админ билан аниқланг.", show_alert=True)
            return

        subscribed = await get_channel_subscription_status(
            callback.bot,
            chat_id,
            target_user_id,
            force_refresh=True,
        )
        if subscribed is None:
            await callback.answer("Канал аъзолигини ҳозир текшириб бўлмади. Бироздан кейин яна босинг.", show_alert=True)
            return
        if not subscribed:
            await callback.answer("Аввал расмий каналга аъзо бўлинг, кейин текширишни босинг.", show_alert=True)
            return

        try:
            restored = await _restore_channel_gate(callback.bot, chat_id, target_user_id)
        except Exception as exc:
            log.warning("Обуначи аъзонинг аввалги ҳуқуқлари тикланмади (user=%s): %s", target_user_id, exc)
            await callback.answer("Обуна тасдиқланди, аммо аввалги ҳуқуқлар тикланмади; админга мурожаат қилинг.", show_alert=True)
            return
        if not restored:
            try:
                supersede_channel_gate(chat_id, target_user_id)
            except Exception:
                log.exception("Тиклаш хавфсиз бўлмаган текширув ҳолатини бекорлаб бўлмади (user=%s)", target_user_id)
            await callback.answer("Ҳуқуқлар автоматик тикланмади. Админ билан боғланинг.", show_alert=True)
            return

        invalidate_channel_status(chat_id, target_user_id)
        _cache_channel_status((chat_id, target_user_id), True)
        _UNSUBSCRIBED_ATTEMPTS.pop((chat_id, target_user_id), None)

        await callback.answer("Обуна тасдиқланди. Гуруҳда ёзиш ҳуқуқи тикланди.")
        rows = []
        if callback.message.reply_markup:
            for row in callback.message.reply_markup.inline_keyboard:
                remaining = [button for button in row if button.callback_data != callback.data]
                if remaining:
                    rows.append(remaining)
        await callback.message.edit_reply_markup(
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows) if rows else None
        )

    @dp.chat_member(F.chat.type.in_({"group", "supergroup"}))
    async def on_group_member_change(event: ChatMemberUpdated, bot: Bot) -> None:
        user_id = event.new_chat_member.user.id
        _ADMIN_CACHE.pop((event.chat.id, user_id), None)
        invalidate_channel_status(event.chat.id, user_id)
        if not _STATE["content_store_ready"] or event.from_user.id == bot.id:
            return
        old_status = event.old_chat_member.status
        new_status = event.new_chat_member.status
        if new_status not in ("restricted", "kicked") and old_status != "restricted":
            return
        # A human moderator changed this member's state; the channel-gate button
        # must not later override that independent moderation decision.
        try:
            supersede_channel_gate(event.chat.id, event.new_chat_member.user.id)
        except Exception:
            log.exception("Модератор ўзгартирган аъзо ҳолатини сақлаб бўлмади (user=%s)", event.new_chat_member.user.id)

    # 1) "Falonchi N odam qo'shdi" — xizmat xabarini o'chiradi
    @dp.message(F.new_chat_members)
    async def on_new_members(message: Message) -> None:
        if message.chat.type in ("group", "supergroup"):
            await safe_delete(message, "new_chat_members")

    # 2) "Falonchi guruhdan chiqdi" — xizmat xabarini o'chiradi
    @dp.message(F.left_chat_member)
    async def on_left_member(message: Message) -> None:
        if message.chat.type in ("group", "supergroup"):
            await safe_delete(message, "left_chat_member")

    # 3) Guruhdagi barcha xabarlar
    @dp.message(F.chat.type.in_({"group", "supergroup"}))
    async def on_group_message(message: Message) -> None:
        record_crm_contact(message, "group")

        # True -> admin/o'z kanali; None -> API xato (fail-safe: o'chirmaymiz)
        if await is_privileged_sender(message) is not False:
            return

        # Membership is checked for older users too; cached for 60 seconds.
        if await enforce_channel_subscription_on_message(message):
            return

        # Oddiy a'zoga bir marta 24 soatgacha bitta guruh xabari ruxsat etiladi.
        if await enforce_one_message_per_day(message):
            return

        # Begona kanal nomidan post
        if message.sender_chat is not None:
            await safe_delete(message, "foreign_channel_post", count_strike=True)
            return

        # Forward qilingan xabar
        if message.forward_origin is not None:
            await safe_delete(message, "forward", count_strike=True)
            return

        # Begona link yoki yashirin text_link
        if has_hidden_or_plain_link(message):
            await safe_delete(message, "link", count_strike=True)
            return

        # Inline URL / web_app tugma
        if has_inline_url_button(message):
            await safe_delete(message, "inline_url_button", count_strike=True)
            return

        # Aniq qimor/spam so'zlar
        if has_spam_word(message):
            await safe_delete(message, "spam_word", count_strike=True)
            return

        # So'kinish / haqorat
        if has_profanity(message):
            await safe_delete(message, "profanity", count_strike=True)
            return


# ── Web-server (Render / UptimeRobot / Railway uchun) ─────────────────────────

async def start_web_server() -> web.AppRunner:
    """Polling ishlab turganda 200 OK, to'xtagan bo'lsa 503 qaytaradi."""
    app = web.Application()

    async def health(_: web.Request) -> web.Response:
        if _STATE["polling_active"]:
            return web.Response(text="Bot ishlayapti ✅", status=200)
        return web.Response(text="Polling faol emas", status=503)

    app.router.add_get("/", health)
    app.router.add_get("/health", health)

    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", PORT)
    await site.start()
    log.info("Web server port=%d da ishga tushdi", PORT)
    return runner


# ── Asosiy funksiya ───────────────────────────────────────────────────────────

async def main() -> None:
    if not BOT_TOKEN:
        raise RuntimeError(
            "BOT_TOKEN topilmadi! Cloud platformada Environment Variable qo'shing."
        )

    bot = Bot(token=BOT_TOKEN)
    dp = Dispatcher()
    setup_handlers(dp)

    runner = await start_web_server()
    try:
        crm_db.init_crm_store()
        _STATE["crm_store_ready"] = True
        log.info("CRM SQLite сақлагичи ишга тушди")
    except Exception:
        _STATE["crm_store_ready"] = False
        log.exception("CRM SQLite сақлагичини очиб бўлмади")

    publisher_task = None
    store_error = content_store_config_error()
    if store_error is None:
        try:
            interrupted = init_content_store()
            _STATE["content_store_ready"] = True
            if interrupted:
                log.warning("Қайта ишга тушишда %d та пост қўлда текширишга ўтказилди", interrupted)
        except Exception:
            _STATE["content_store_ready"] = False
            log.exception("Контент сақлагични очиб бўлмади; жадвал ва обуна текшируви ўчириқ қолди")
    else:
        log.info(
            "Доимий сақлагич йўқ: пост жадвали ва автоматик чеклов ўчириқ. "
            "Обунаси йўқ аъзоларнинг хабарлари текширилганда ўчирилади, аммо Telegram чеклови қўйилмайди: %s",
            store_error,
        )

    if _STATE["content_store_ready"]:
        config_error = publishing_config_error()
        if config_error is None:
            publisher_task = asyncio.create_task(scheduled_publisher(bot))
            log.info("Тасдиқланган постлар scheduler’и ишга тушди")
        else:
            log.info("Жадвалли постлар ўчириқ: %s", config_error)
    elif CHANNEL_GATE_ENABLED:
        log.info("Канал обунаси текшируви фаол: доимий сақлагичсиз хавфсиз ўчириш режими")
    log.info("Bot polling rejimida ishga tushmoqda...")

    try:
        await bot.delete_webhook(drop_pending_updates=False)
        _STATE["polling_active"] = True
        await dp.start_polling(
            bot,
            allowed_updates=dp.resolve_used_update_types(),
        )
    finally:
        _STATE["polling_active"] = False
        if publisher_task is not None:
            publisher_task.cancel()
            try:
                await publisher_task
            except asyncio.CancelledError:
                pass
        await runner.cleanup()
        await bot.session.close()
        log.info("Bot to'xtatildi.")


if __name__ == "__main__":
    asyncio.run(main())
