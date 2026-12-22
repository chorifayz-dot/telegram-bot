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
- ✅ Tasdiqlangan post keyingi bo'sh vaqtga qo'yiladi va `@deport_zapreet_ochish` kanaliga yuboriladi; ulangan guruhda ham ko'rinadi
- ✅ Boshlang'ich post vaqtlari 13:00 va 19:00, `Asia/Tashkent`; vaqtlar hostingda o'zgartiriladi
- ✅ Obunasi yo'q a'zoning birinchi ikki xabari qoldirilib, har ikkalasiga kanalga qo'shilish haqida javob-ogohlantirish beriladi; uchinchi va keyingi obunasiz xabarlari o'chiriladi
- ✅ Kanal obunasi natijasi 60 soniya keshlanadi, parallel tekshiruvlar birlashtiriladi; Telegram API xato bersa, mijoz xabari o'chirilmaydi
- ✅ Obunani tekshirish tugmasi bosilganda kanal holati yangidan tekshiriladi va ogohlantirishlar hisoblagichi nolga tushadi
- ✅ Uch marta aniqlangan qoidabuzarlikdan keyin foydalanuvchini 24 soatga cheklash funksiyasi mavjud; bu uchun botga **Restrict members** huquqi kerak
- ✅ Oddiy guruh a'zosi har 24 soatda bitta xabar yuborishi mumkin; birinchi muvaffaqiyatli guruh xabaridan keyin bot foydalanuvchini sukutda 24 soatga cheklaydi va birinchi javobda faqat adminga private yozishga yo'naltiradi
- ✅ CRM SQLite bazasi har bir birinchi kontaktni yagona Telegram ID bo'yicha saqlaydi, takroriy xabarlarni alohida mijoqqa nusxalamaydi va kontakt faoliyatini qo'shib boradi
- ✅ CRM buyruqlariga faqat `CRM_ADMIN_IDS` ichidagi Telegram ID'lar kira oladi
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

Kanal a'zoligini tekshirish uchun bot rasmiy kanalda **Admin** bo'lishi shart. Bot yangi a'zoni qo'shilishi bilanoq cheklamaydi: birinchi va ikkinchi obunasiz xabari qoladi va har biriga kanal hamda tekshirish tugmasi bilan javob beradi. Uchinchi va keyingi obunasiz xabarlar o'chiriladi. Telegram Bot API guruhdagi barcha a'zolar ro'yxatini bermaydi: avvaldan bor, lekin hali yozmagan odamni u birinchi xabar yuborishga uringanda aniqlaydi. Obuna natijasi 60 soniya keshlanadi, lekin tugma bosilganda yangidan tekshiriladi. API xato bersa, xabarga tegilmaydi.

Ogohlantirishlar hisoblagichi bot qayta ishga tushganda boshidan boshlanadi. Bot kanal a'zoligini tekshira olmasa, xabarni o'chirmaydi.

Botning shaxsiy menyusi foydalanuvchidan pasport yoki ish hujjatlarini so'ramaydi. Hujjatlarni botga yoki guruhga yubormaslik haqida eslatadi va rasmiy admin bilan bog'laydi.

## Tasdiqlangan kanal postlari

Bu funksiya sukut bo'yicha **o'chiq**. Ishlashi uchun:

1. Botni `@deport_zapreet_ochish` kanaliga admin qilib qo'shing va **Post Messages** huquqini bering.
2. Botning shaxsiy chatida `/myid` yuborib, o'zingizning raqamli Telegram ID'ingizni oling. Hosting muhitiga `BOT_ADMIN_ID` qilib kiriting.
3. Tasdiqlangan postlar navbatini saqlash uchun **doimiy disk** ulang. Railway Volume, masalan `/data` ga mount qilingan bo'lsa, `CONTENT_DB_PATH=/data/content_queue.sqlite3` qilib qo'ying va `CONTENT_STORAGE_PERSISTENT=true` ni faqat volume tayyor bo'lganda belgilang.
4. Hosting muhitiga `POST_TIMEZONE=Asia/Tashkent` va `POST_TIMES=13:00,19:00` kiriting. Bular aralash auditoriya uchun sinov vaqtlari; kanal statistikasi asosida keyin o'zgartiring. Kanal kodi ichida `@deport_zapreet_ochish` qilib belgilangan; Render'dagi eski `CHANNEL_ID` qiymati ishlatilmaydi.
5. Botning shaxsiy chatida `/draft` va post matnini yuboring. Rasm qo'shsangiz, rasm caption'i `/draft` bilan boshlansin. Yangilikka sana va rasmiy manba havolasini qo'shing.
6. Bot yuborgan preview'da **Tasdiqlash va jadvalga qo'shish** yoki **Rad etish** tugmasini bosing. Tasdiqlash darhol post qilmaydi; keyingi bo'sh vaqtni band qiladi. Jadval bo'lmasa, post yuborilmaydi.

Kanalga qo'shilish tugmasi `https://t.me/deport_zapreet_ochish` manziliga olib boradi. Obuna tekshiruvi `REQUIRE_CHANNEL_SUBSCRIPTION=true` bilan yoqiladi (sukut bo'yicha yoqilgan).

## Hozirgi post tartibi

Post matnini o'zingiz tayyorlang va botning shaxsiy chatida `/draft` bilan yuboring. Generator kodi `bot.py` ga ulanmagan va API so'rovi yubormaydi.

- `POST_TIMES=13:00,19:00` — tasdiqlangan qo'lda tayyorlangan postlar uchun vaqtlar; `POST_TIMEZONE` bo'yicha.

Tasdiqlanmagan qoralama hech qayerga yuborilmaydi. Kanalga to'g'ridan-to'g'ri o'zingiz post qilsangiz, bot navbatidan foydalanish shart emas.


Render Free xizmatining fayl tizimi restart, qayta deploy yoki uyqudan so'ng saqlanmaydi; shu sabab u yerda lokal SQLite navbati doimiy emas. Persistent storage ulanmagan bo'lsa `CONTENT_STORAGE_PERSISTENT=true` qo'ymang — tasdiqlangan postlar jadvali ishga tushmaydi. [Render Free fayl tizimi cheklovlari](https://render.com/docs/free). Railway'da volume ulash mumkin: [Railway Volumes](https://docs.railway.com/volumes).

Bir xil `BOT_TOKEN` bilan faqat bitta polling xizmati ishlasin. Gemini API hozir o'chirilgan va bot Gemini kalitini talab qilmaydi.

## Muhit o'zgaruvchilari

- `BOT_TOKEN` — majburiy, `@BotFather`dan olingan bot tokeni
- `BOT_ADMIN_ID` — kontent nashriyoti uchun mavjud admin Telegram ID; faqat eski `/draft` va post tasdiqlash funksiyasi uchun ishlatiladi
- `CRM_ADMIN_IDS=123456789,987654321` — CRM buyrug'iga ruxsati bor Telegram ID'lar; vergul bilan ajratiladi
- `CRM_DB_PATH=/data/crm.sqlite3` — ixtiyoriy, CRM bazasi uchun alohida SQLite fayli; ko'rsatilmasa bot katalogida `crm.sqlite3` ishlatiladi
- `CONTENT_DB_PATH=/data/content_queue.sqlite3` — mavjud kontent navbati uchun persistent SQLite fayli
- `CONTENT_STORAGE_PERSISTENT=true` — kontent bazasi persistent storagega ulagan bo'lsa
- `REQUIRE_CHANNEL_SUBSCRIPTION=true` — kanalga obuna tekshiruvini yoqadi
- `POST_TIMEZONE=Asia/Tashkent` — post jadvali uchun vaqt mintaqasi
- `POST_TIMES=13:00,19:00` — post jadvalining mahalliy vaqtlari

CRM adminlari bot bilan shaxsiy chatda quyidagi buyruqlarni ishlatadi:

- `/crm` — umumiy ko'rik
- `/crm today` — bugungi birinchi kontaktlar
- `/crm new` — yangi mijozlar
- `/crm stats` — CRM statistikasi
- `/crm search kalit_soz` — ism, username yoki Telegram ID bo'yicha qidiruv
- `/crm status TelegramID status` — `new`, `reviewed`, `assigned`, `resolved` holatiga o'zgartirish
- `/crm help` — buyruqlar bo'yicha yo'riqnoma

CRM bazasi yuklangan hujjat fayllari yoki hujjat mazmunini saqlamaydi; faqat "Xujjat yuborildi" kabi xavfsiz kontakt tavsifi yoziladi.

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
