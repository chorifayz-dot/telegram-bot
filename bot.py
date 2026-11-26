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
       (o'z kanalingiz @zapret_reestr_ochish va admin @fayzullayev_ch bundan mustasno).
     - Boshqa kanal/guruhdan forward qilingan xabarlarni va begona kanal nomidan
       yuborilgan postlarni o'chiradi.
     - Aniq qimor/scam va so'kinish/haqorat so'zlarini o'chiradi (oddiy mijoz
       savollariga tegmaydi).
     - "Falonchi 70 odam qo'shdi" va chiqib ketish xizmat xabarlarini o'chiradi.
     - Bitta odam 1 soat ichida 3 marta qoida buzsa — 24 soatga yozishdan
       cheklaydi (mute).
     - Admin, creator, anonim admin va guruhga bog'langan o'z kanalingiz
       xabarlariga TEGMAYDI (API xatosida ham ehtiyotdan o'chirmaydi).
  3. Guruhda kuniga 1-2 marta (har 12 soatda, faqat guruhda faollik bo'lsa):
     - Xavfsizlik eslatmasi, admin kontaktlari va @zapret_reestr_ochish kanal
       linkini yuboradi (guruh to'lib ketmasligi uchun eski e'lonni o'chiradi).
"""

import asyncio
import logging
import os
import re
import time
from collections import defaultdict
from datetime import timedelta

from aiohttp import web
from aiogram import Bot, Dispatcher, F
from aiogram.enums import ParseMode
from aiogram.filters import CommandStart
from aiogram.types import (
    ChatPermissions,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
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

# ── O'z kanalingiz va admin kontaktlari (oq ro'yxat + e'lonlar) ───────────────
ALLOWED_HANDLES = {
    "zapret_reestr_ochish",
    "fayzullayev_ch",
}

PROMO_INTERVAL_SECONDS = 12 * 3600  # Kuniga 2 marta (har 12 soatda)
PROMO_CHECK_SECONDS = 600           # Har 10 daqiqada tekshiradi

PROMO_TEXT = (
    "⚠️ <b>Хавфсизлик:</b> Паспорт расми, карта рақами ёки шахсий "
    "маълумотларингизни умумий гуруҳга ташламанг!\n\n"
    "👤 <b>Админ:</b> @fayzullayev_ch\n"
    "🇷🇺 <b>Россия рақам</b> (Telegram, WhatsApp, IMO): <code>+79055383900</code>\n"
    "🇺🇿 <b>Ўзбекистон рақам:</b> <code>+998902255539</code>\n"
    "📢 <b>Расмий канал:</b> @zapret_reestr_ochish"
)

START_TEXT = (
    "👋 <b>Ассалому алайкум!</b>\n\n"
    "Миграция масалалари бўйича пуллик хизмат кўрсатамиз:\n"
    "• <b>Запрет</b> текшириш ва ечиш\n"
    "• <b>Депорт</b> ва чегара масалалари\n"
    "• <b>Реестр</b> (қора рўйхат)дан чиқариш\n"
    "• <b>Жарималар</b> ва ҳужжат муаммолари\n\n"
    "⚠️ <b>Хавфсизлик:</b> Паспорт расми, карта рақами ёки шахсий "
    "маълумотларингизни умумий гуруҳга ташламанг — тўғридан-тўғри админга ёзинг!\n\n"
    "👤 <b>Админ:</b> @fayzullayev_ch\n"
    "🇷🇺 <b>Россия рақам</b> (Telegram, WhatsApp, IMO): <code>+79055383900</code>\n"
    "🇺🇿 <b>Ўзбекистон рақам:</b> <code>+998902255539</code>\n"
    "📢 <b>Расмий канал:</b> @zapret_reestr_ochish"
)

CONTACT_KEYBOARD = InlineKeyboardMarkup(
    inline_keyboard=[
        [
            InlineKeyboardButton(
                text="💬 Админга ёзиш",
                url="https://t.me/fayzullayev_ch",
            ),
            InlineKeyboardButton(
                text="📢 Расмий канал",
                url="https://t.me/zapret_reestr_ochish",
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

_STRIKES: dict[tuple[int, int], list[float]] = defaultdict(list)
_GROUP_ACTIVITY: dict[int, dict[str, float | int | None]] = {}
_STATE = {"polling_active": False}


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


def mark_group_activity(chat_id: int) -> None:
    """Guruhdagi faollik vaqtini belgilaydi (e'lon faqat faol guruhga ketishi uchun)."""
    info = _GROUP_ACTIVITY.setdefault(
        chat_id,
        {"last_activity": 0.0, "last_promo": 0.0, "last_promo_msg_id": None},
    )
    info["last_activity"] = time.monotonic()


# ── Handlerlar ────────────────────────────────────────────────────────────────

def setup_handlers(dp: Dispatcher) -> None:

    # 0) Shaxsiy chatda /start bosilganda
    @dp.message(CommandStart(), F.chat.type == "private")
    async def on_private_start(message: Message) -> None:
        await message.answer(
            START_TEXT,
            parse_mode=ParseMode.HTML,
            reply_markup=CONTACT_KEYBOARD,
            disable_web_page_preview=True,
        )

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
        mark_group_activity(message.chat.id)

        # True -> admin/o'z kanali; None -> API xato (fail-safe: o'chirmaymiz)
        if await is_privileged_sender(message) is not False:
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


# ── Kuniga 1-2 marta avtomatik e'lon ──────────────────────────────────────────

async def promo_loop(bot: Bot) -> None:
    """Har 12 soatda faol guruhga bitta toza e'lon yuboradi (eskisini o'chirib)."""
    while True:
        await asyncio.sleep(PROMO_CHECK_SECONDS)
        now = time.monotonic()
        for chat_id, info in list(_GROUP_ACTIVITY.items()):
            last_act = float(info.get("last_activity") or 0.0)
            last_promo = float(info.get("last_promo") or 0.0)
            if last_act > last_promo and (now - last_promo) >= PROMO_INTERVAL_SECONDS:
                old_msg_id = info.get("last_promo_msg_id")
                if old_msg_id:
                    try:
                        await bot.delete_message(chat_id, int(old_msg_id))
                    except Exception:
                        pass
                try:
                    sent = await bot.send_message(
                        chat_id=chat_id,
                        text=PROMO_TEXT,
                        parse_mode=ParseMode.HTML,
                        reply_markup=CONTACT_KEYBOARD,
                        disable_web_page_preview=True,
                    )
                    info["last_promo"] = now
                    info["last_promo_msg_id"] = sent.message_id
                    log.info("E'lon yuborildi | chat=%s | msg=%s", chat_id, sent.message_id)
                except Exception as e:
                    log.warning("E'lon yuborishda xato (chat=%s): %s", chat_id, e)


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
    promo_task = asyncio.create_task(promo_loop(bot))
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
        promo_task.cancel()
        await runner.cleanup()
        await bot.session.close()
        log.info("Bot to'xtatildi.")


if __name__ == "__main__":
    asyncio.run(main())
