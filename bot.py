"""
Telegram Guruh Moderator Boti
==============================
Vazifalar:
  - Oddiy a'zolar tashlaydigan linklar (http/https, t.me/, @username, yashirin
    text_link havolalar va inline URL/web_app tugmalar) ni o'chiradi
  - Faqat aniq qimor/scam so'zlari bo'lgan xabarlarni o'chiradi (mijozlarning
    migratsiya/ish/kredit/jarima haqidagi savollariga tegmaydi)
  - Boshqa kanal/guruhdan forward qilingan xabarlarni va begona kanal nomidan
    yuborilgan postlarni o'chiradi
  - "Falonchi 70 odam qo'shdi" va chiqib ketish xizmat xabarlarini o'chiradi
  - Admin, creator, anonim admin va guruhga bog'langan o'z kanalingiz
    xabarlariga TEGMAYDI (Telegram API xatolik bersa ham ehtiyotdan o'chirmaydi)
  - Hech qanday video, rasm, reklama yoki link YUBORMAYDI

Render (Free Web Service + UptimeRobot) va Railway bilan to'liq mos.
"""

import asyncio
import logging
import os
import re
import time

from aiohttp import web
from aiogram import Bot, Dispatcher, F
from aiogram.types import Message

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

# ── Filtr shablonlari ─────────────────────────────────────────────────────────
# Har qanday http/https link, t.me/ havola, @username (4+ belgi)
LINK_PATTERN = re.compile(
    r"(https?://\S+|t\.me/\S+|telegram\.me/\S+|@[A-Za-z0-9_]{4,})",
    re.IGNORECASE,
)

# Faqat aniq qimor/firibgarlik so'zlari (so'z chegarasi bilan tekshiriladi).
# Mijozlarning "kredit", "foiz", "jarima", "pul ishlash" kabi oddiy migratsiya
# savollarini o'chirib yubormaslik uchun ehtiyotkor ro'yxat.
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

# Telegram anonim guruh admini bot ID si
GROUP_ANONYMOUS_BOT_ID = 1087968824

# Qisqa muddatli kesh (Telegram API'ga ortiqcha so'rov yubormaslik uchun)
_ADMIN_CACHE: dict[tuple[int, int], tuple[bool, float]] = {}
_LINKED_CHAT_CACHE: dict[int, tuple[int | None, float]] = {}
CACHE_TTL_SECONDS = 60.0

# Health tekshiruvi uchun bot holati
_STATE = {"polling_active": False}


# ── Yordamchi funksiyalar ─────────────────────────────────────────────────────

async def is_admin(bot: Bot, chat_id: int, user_id: int) -> bool | None:
    """
    Foydalanuvchi admin/creator ekanligini tekshiradi (60s kesh).
    Qaytaradi:
      True  -> aniq admin/creator
      False -> aniq oddiy a'zo
      None  -> Telegram API xato berdi (noaniq holat, o'chirmaslik kerak)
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
    """
    Guruhga bog'langan o'z kanalingiz ID sini qaytaradi (60s kesh).
    Qaytaradi: (linked_chat_id, ok). ok=False bo'lsa API xato bergan.
    """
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
    """
    Adminlar, anonim adminlar va guruhga bog'langan o'z kanalingiz xabarlarini
    o'chirilishdan himoya qiladi.
    Qaytaradi:
      True  -> himoyalangan (tegmaslik)
      False -> oddiy a'zo yoki begona kanal (tekshiriladi)
      None  -> API xatosi tufayli aniqlanmadi (ehtiyotdan tegmaslik)
    """
    if message.sender_chat:
        # Anonim admin guruh nomidan yozmoqda
        if message.sender_chat.id == message.chat.id:
            return True

        # Guruhga bog'langan o'z kanalingizni tekshiramiz
        linked_id, ok = await get_linked_chat_id(message.bot, message.chat.id)
        if not ok:
            return None  # API xatosida ehtiyotdan o'chirmaymiz
        if linked_id is not None and message.sender_chat.id == linked_id:
            return True

        # Boshqa begona kanal nomidan post (is_automatic_forward bo'lmasa ham, bo'lsa ham)
        return False

    if message.is_automatic_forward:
        return True

    if not message.from_user:
        return None

    if message.from_user.id == GROUP_ANONYMOUS_BOT_ID:
        return True

    return await is_admin(message.bot, message.chat.id, message.from_user.id)


def has_hidden_or_plain_link(message: Message) -> bool:
    """Matndagi oddiy linklarni ham, yashirin (text_link) havolalarni ham aniqlaydi."""
    content = (message.text or message.caption or "").strip()
    if content and LINK_PATTERN.search(content):
        return True

    entities = (message.entities or []) + (message.caption_entities or [])
    for ent in entities:
        if ent.type in ("url", "text_link"):
            return True

    return False


def has_inline_url_button(message: Message) -> bool:
    """Xabar ostidagi inline tugmalarda url, login_url yoki web_app bor-yo'qligini tekshiradi."""
    markup = message.reply_markup
    if not markup or not getattr(markup, "inline_keyboard", None):
        return False

    for row in markup.inline_keyboard:
        for btn in row:
            if btn.url or btn.login_url or btn.web_app:
                return True

    return False


def has_spam_word(message: Message) -> bool:
    """Aniq spam so'zlar bor-yo'qligini so'z chegarasi bilan tekshiradi."""
    content = message.text or message.caption or ""
    if not content:
        return False
    return bool(SPAM_PATTERN.search(content))


async def safe_delete(message: Message, reason: str) -> None:
    """Xabarni o'chiradi; agar huquq bo'lmasa xatolikni logga yozadi."""
    try:
        await message.delete()
        log.info(
            "O'chirildi (%s) | chat=%s | user=%s | text=%.60s",
            reason,
            message.chat.id,
            getattr(message.from_user, "id", "?"),
            (message.text or message.caption or "")[:60],
        )
    except Exception as e:
        log.warning("O'chirishda xato (%s): %s", reason, e)


# ── Handlerlar ────────────────────────────────────────────────────────────────

def setup_handlers(dp: Dispatcher) -> None:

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

    # 3) Barcha oddiy xabarlar (matn, caption, forward, begona kanal, inline tugma)
    @dp.message(F.chat.type.in_({"group", "supergroup"}))
    async def on_group_message(message: Message) -> None:
        # True -> admin/o'z kanali; None -> API xato (fail-safe: o'chirmaymiz)
        if await is_privileged_sender(message) is not False:
            return

        # Begona kanal nomidan yuborilgan har qanday xabar (from_user=None bo'lsa ham)
        if message.sender_chat is not None:
            await safe_delete(message, "foreign_channel_post")
            return

        # Boshqa kanal/chatdan forward qilingan xabar
        if message.forward_origin is not None:
            await safe_delete(message, "forward")
            return

        # Link yoki yashirin text_link havola
        if has_hidden_or_plain_link(message):
            await safe_delete(message, "link")
            return

        # Inline URL / web_app tugma
        if has_inline_url_button(message):
            await safe_delete(message, "inline_url_button")
            return

        # Aniq qimor/spam so'zlar
        if has_spam_word(message):
            await safe_delete(message, "spam_word")
            return


# ── Web-server (Render / UptimeRobot / Railway uchun) ─────────────────────────

async def start_web_server() -> web.AppRunner:
    """
    Cloud platforma bergan PORT bo'yicha tinglaydi.
    Polling ishlab turganda 200 OK, to'xtagan bo'lsa 503 qaytaradi.
    """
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
        await runner.cleanup()
        await bot.session.close()
        log.info("Bot to'xtatildi.")


if __name__ == "__main__":
    asyncio.run(main())
