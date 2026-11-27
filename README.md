# Telegram Migratsiya Guruh Boti

Guruh moderatsiyasi va foydalanuvchilarni rasmiy aloqa kanaliga yo'naltirish uchun bot.

## Nima qiladi?
- ✅ Oddiy a'zolar tashlaydigan **linklar** (`http`, `t.me/`, `@username`, yashirin `text_link` va inline URL/web_app tugmalar) ni o'chiradi
- ✅ Boshqa kanal/guruhdan **forward** qilingan xabarlarni o'chiradi
- ✅ Begona kanal nomidan yuborilgan postlarni o'chiradi
- ✅ Faqat aniq qimor/spam so'zlarini (`kazino`, `stavka`, `1xbet`, `melbet`) o'chiradi — oddiy mijoz savollariga tegmaydi
- ✅ **"N odam qo'shildi"** va chiqib ketish xizmat xabarlarini o'chiradi
- ✅ **Admin, creator, anonim admin va bog'langan o'z kanalingiz** xabarlariga **tegmaydi** (API xatolik bersa ham ehtiyotdan o'chirmaydi)
- ✅ Shaxsiy chatdagi `/start` menyusi mavzu tanlash va rasmiy admin/kanalga o'tishga yordam beradi; bot hujjat yig'maydi va huquqiy xulosa bermaydi
- ✅ Admin `/draft` orqali yozgan qoralama faqat **Tasdiqlash** bosilgandan keyin navbatga tushadi; **Rad etish** yoki tasdiqlamaslik postni chiqarmaydi
- ✅ Tasdiqlangan post keyingi bo'sh vaqtga qo'yiladi va `@zapret_reestr_ochish` kanaliga yuboriladi; ulangan guruhda ham ko'rinadi
- ✅ Boshlang'ich post vaqtlari 13:00 va 19:00, `Asia/Tashkent`; vaqtlar hostingda o'zgartiriladi
- ✅ Yangi va avvaldan bor a'zolarning kanalga obunasi xabar yozishga uringanda tekshiriladi; obunasi bo'lmasa, xabari guruhda qoldirilmaydi
- ✅ Kanal obunasi natijasi 60 soniya keshlanadi, parallel tekshiruvlar birlashtiriladi; Telegram API xato bersa, mijoz xabari o'chirilmaydi
- ✅ Doimiy saqlagich sozlangan bo'lsa, obunasi yo'q a'zo vaqtincha cheklanadi va obunani tasdiqlaganda avvalgi huquqlari tiklanadi
- ✅ Uch marta aniqlangan qoidabuzarlikdan keyin foydalanuvchini 24 soatga cheklash funksiyasi mavjud; bu uchun botga **Restrict members** huquqi kerak
- ℹ️ AI kontent yaratish hozircha ulanmagan; Gemini kaliti talab qilinmaydi va bot AI API'ga so'rov yubormaydi

## Fayllar
- `bot.py` — asosiy bot va Telegram handlerlari (`/health` bilan)
- `content_publisher.py` — persistent navbat, tasdiqlash va belgilangan vaqtda yuborish
- `content_generation.py` — keyin ishlatish uchun saqlangan, hozir botga ulanmagan generator kodi
- `TELEGRAM_CONTENT_DRAFT.md` — qo'lda ishlatish uchun kirillcha post qoralamasi
- `requirements.txt` — kutubxonalar (`aiogram==3.13.1`, `aiohttp==3.10.10`)
- `railway.toml` — Railway uchun start sozlamasi

## Telegram guruhda majburiy sozlash
Moderatsiya uchun bot guruhda **Admin** bo'lishi va kamida quyidagi huquqqa ega bo'lishi kerak:
- **Delete messages** (Xabarlarni o'chirish)

Avtomatik 24 soatlik cheklov ishlashi uchun qo'shimcha **Restrict members** huquqini yoqing. Bu huquq bo'lmasa, xabar moderatsiyasi ishlashi mumkin, lekin cheklash bajarilmaydi.

Kanalga a'zolikni tekshirish uchun bot rasmiy kanalda **Admin** bo'lishi shart; cheklov qo'yish uchun guruhda **Restrict members** ham kerak. Bot yangi a'zoning kirishida va har bir oddiy a'zo xabar yozganda tekshiradi. Telegram Bot API guruhdagi barcha a'zolar ro'yxatini bermaydi: avvaldan bor, lekin hali yozmagan odamni u birinchi xabar yuborishga uringanda aniqlaydi. Natija 60 soniya saqlanadi; kanaldan chiqish eng ko'pi bilan shu muddatdan keyingi birinchi xabarda bilinadi. API xato bersa, xabarga tegilmaydi.

Doimiy saqlagich (Railway Volume yoki boshqa doimiy disk) ulangan bo'lsa, obunachi bo'lmagan a'zo vaqtincha cheklanadi va tasdiqdan keyin avvalgi huquqlari tiklanadi. Doimiy disk bo'lmasa, bot Telegram cheklovi qo'ymaydi: obunasiz yuborilgan xabarni o'chirib, kanalga qo'shilish/tasdiqlash tugmasini beradi. Bu qayta ishga tushganda mijozni tasodifan bloklangan holda qoldirmaslik uchun xavfsiz fallback.

Botning shaxsiy menyusi foydalanuvchidan pasport yoki ish hujjatlarini so'ramaydi. Hujjatlarni botga yoki guruhga yubormaslik haqida eslatadi va rasmiy admin bilan bog'laydi.

## Tasdiqlangan kanal postlari

Bu funksiya sukut bo'yicha **o'chiq**. Ishlashi uchun:

1. Botni `@zapret_reestr_ochish` kanaliga admin qilib qo'shing va **Post Messages** huquqini bering.
2. Botning shaxsiy chatida `/myid` yuborib, o'zingizning raqamli Telegram ID'ingizni oling. Hosting muhitiga `BOT_ADMIN_ID` qilib kiriting.
3. Navbat va obuna cheklovi holatini saqlash uchun **doimiy disk** ulang. Railway Volume, masalan `/data` ga mount qilingan bo'lsa, `CONTENT_DB_PATH=/data/content_queue.sqlite3` qilib qo'ying va `CONTENT_STORAGE_PERSISTENT=true` ni faqat volume tayyor bo'lganda belgilang.
4. Hosting muhitiga `POST_TIMEZONE=Asia/Tashkent` va `POST_TIMES=13:00,19:00` kiriting. Bular aralash auditoriya uchun sinov vaqtlari; kanal statistikasi asosida keyin o'zgartiring. `CHANNEL_ID` sukut bo'yicha `@zapret_reestr_ochish`.
5. Botning shaxsiy chatida `/draft` va post matnini yuboring. Rasm qo'shsangiz, rasm caption'i `/draft` bilan boshlansin. Yangilikka sana va rasmiy manba havolasini qo'shing.
6. Bot yuborgan preview'da **Tasdiqlash va jadvalga qo'shish** yoki **Rad etish** tugmasini bosing. Tasdiqlash darhol post qilmaydi; keyingi bo'sh vaqtni band qiladi. Jadval bo'lmasa, post yuborilmaydi.

`CHANNEL_JOIN_URL` sukut bo'yicha `https://t.me/zapret_reestr_ochish`; kanal private bo'lsa, uni haqiqiy taklif havolasi bilan almashtiring. Obuna tekshiruvi `REQUIRE_CHANNEL_SUBSCRIPTION=true` bilan yoqiladi (sukut bo'yicha yoqilgan).

## Hozirgi post tartibi

Post matnini o'zingiz tayyorlang va botning shaxsiy chatida `/draft` bilan yuboring. Generator kodi `bot.py` ga ulanmagan va API so'rovi yubormaydi.

- `POST_TIMES=13:00,19:00` — tasdiqlangan qo'lda tayyorlangan postlar uchun vaqtlar; `POST_TIMEZONE` bo'yicha.

Tasdiqlanmagan qoralama hech qayerga yuborilmaydi. Kanalga to'g'ridan-to'g'ri o'zingiz post qilsangiz, bot navbatidan foydalanish shart emas.


Render Free xizmatining fayl tizimi restart, qayta deploy yoki uyqudan so'ng saqlanmaydi; shu sabab u yerda lokal SQLite navbati doimiy emas. Persistent storage ulanmagan bo'lsa `CONTENT_STORAGE_PERSISTENT=true` qo'ymang — tasdiqlangan postlar jadvali ishga tushmaydi. [Render Free fayl tizimi cheklovlari](https://render.com/docs/free). Railway'da volume ulash mumkin: [Railway Volumes](https://docs.railway.com/volumes).

Bir xil `BOT_TOKEN` bilan faqat bitta polling xizmati ishlasin. Gemini API hozir o'chirilgan va bot Gemini kalitini talab qilmaydi.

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
