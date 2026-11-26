# Telegram Guruh Moderator Boti

Spam, begona linklar, begona kanal postlari va xizmat xabarlarini avtomatik o'chiruvchi guruh boti.

## Nima qiladi?
- ✅ Oddiy a'zolar tashlaydigan **linklar** (`http`, `t.me/`, `@username`, yashirin `text_link` va inline URL/web_app tugmalar) ni o'chiradi
- ✅ Boshqa kanal/guruhdan **forward** qilingan xabarlarni o'chiradi
- ✅ Begona kanal nomidan yuborilgan postlarni o'chiradi
- ✅ Faqat aniq qimor/spam so'zlarini (`kazino`, `stavka`, `1xbet`, `melbet`) o'chiradi — oddiy mijoz savollariga tegmaydi
- ✅ **"N odam qo'shildi"** va chiqib ketish xizmat xabarlarini o'chiradi
- ✅ **Admin, creator, anonim admin va bog'langan o'z kanalingiz** xabarlariga **tegmaydi** (API xatolik bersa ham ehtiyotdan o'chirmaydi)
- ❌ Hech qanday video, rasm, link yoki reklama **yubormaydi**

## Fayllar
- `bot.py` — asosiy bot kodi (ichida `/health` web-server bilan)
- `requirements.txt` — kutubxonalar (`aiogram==3.13.1`, `aiohttp==3.10.10`)
- `railway.toml` — Railway uchun start sozlamasi

## Telegram guruhda majburiy sozlash
Bot ishlashi uchun guruhingizda **Admin** bo'lishi va kamida quyidagi huquq yoqilgan bo'lishi shart:
- **Delete messages** (Xabarlarni o'chirish)

## Lokal sinab ko'rish (VS Code terminal)

```powershell
cd "c:\Users\user\Desktop\telegram bot"
pip install -r requirements.txt
$env:BOT_TOKEN = "BU_YERGA_TOKENINGIZNI_YOZING"
python bot.py
```

## Render'da deploy qilish (Free Web Service + UptimeRobot)
1. Kodni GitHub'ga yuklang.
2. [render.com](https://render.com) → **New +** → **Web Service** → GitHub reponi tanlang.
3. Sozlamalar:
   - **Runtime:** Python 3
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `python bot.py`
   - **Instance Type:** Free
4. **Environment Variables** bo'limiga qo'shing:
   - `BOT_TOKEN` = `@BotFather`dan olingan token
5. Deploy bo'lgach, Render bergan URL'ni oling (masalan, `https://sizning-bot.onrender.com/health`).
6. [uptimerobot.com](https://uptimerobot.com) da bepul monitor ochib, shu `/health` manzilini har **5 daqiqada** ping qildirib qo'ying — shunda Render bepul servisi 15 daqiqadan keyin uxlab qolmaydi.

## Railway'da deploy qilish (alternativ)
1. [railway.app](https://railway.app) → **Login with GitHub**
2. **New Project → Deploy from GitHub Repo** → reponi tanlang
3. **Variables** bo'limiga `BOT_TOKEN` qo'shing va deploy qiling.
