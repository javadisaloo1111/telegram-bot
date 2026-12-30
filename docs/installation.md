# نصب و راه‌اندازی

## ۱. پیش‌نیازها

- Python 3.11+ (توصیه‌شده 3.12)
- PostgreSQL 15+ و Redis 7+ (Production)
- در محیط توسعه می‌توان موقتاً از SQLite و حافظه داخلی Redis/FSM استفاده کرد
- توکن ربات از @BotFather و شناسه عددی تلگرام مدیرکل

## ۲. نصب وابستگی‌ها

```bash
python3.12 -m venv .venv
source .venv/bin/activate       # Windows: .venv\Scripts\activate
pip install --upgrade pip
pip install -r requirements.txt
```

پین مهم: در Python 3.11 نسخه `aiogram==3.20.0.post0` الزامی است (نسخه‌های 3.34+ با 3.11 ناسازگارند).

## ۳. پیکربندی `.env`

```bash
cp .env.example .env
```

| متغیر | توضیح |
|---|---|
| `BOT_TOKEN` | توکن BotFather (اجباری) |
| `SUPER_ADMIN_IDS` | شناسه‌های عددی تلگرام مدیران کل، جدا شده با ویرگول (اجباری) |
| `BOT_USERNAME` | نام کاربری ربات بدون `@` (در اجرا از `get_me()` هم بروزرسانی می‌شود) |
| `DATABASE_URL` | `postgresql+asyncpg://...` یا `sqlite+aiosqlite:///...` |
| `REDIS_URL` | `redis://localhost:6379/0` |
| `SECRET_KEY` | کلید امضای HMAC کال‌بک‌ها (حداقل ۳۲ کاراکتر تصادفی) |
| `DELIVERY_MODE` | `polling` برای توسعه، `webhook` برای Production |
| `WEBHOOK_URL` | آدرس HTTPS عمومی (فقط webhook) |
| `WEBHOOK_SECRET` | توکن مخفی مسیر `/webhook` |
| `TIMEZONE` | پیش‌فرض `Asia/Tehran` |
| `ENVIRONMENT` | `development` / `production` |
| `LOG_LEVEL` / `LOG_DIR` | سطح و مسیر لاگ JSON |

## ۴. مایگریشن و داده‌های پایه

```bash
python -m alembic upgrade head
python scripts/init_db.py
```

`init_db.py` مایگریشن را اعمال می‌کند، تنظیمات عمومی را می‌سازد و ۱۲ صنف پیش‌فرض را یک‌بار درج می‌نماید.

## ۵. اجرا

**Long Polling (توسعه / ویندوز):**
```bash
export DELIVERY_MODE=polling
python -m app.main
```

**Docker Compose (لینوکس / Production):**
```bash
docker compose up -d --build
docker compose exec bot python scripts/create_super_admin.py <TELEGRAM_ID>
```

## ۶. مدیرکل اضافی

```bash
python scripts/create_super_admin.py 123456789 --note "مدیر دوم"
```

یا درون ربات از `/admin` → «مدیریت دسترسی مدیران» (فقط توسط مدیرکل فعلی).

## ۷. تست و کیفیت

```bash
pytest -q
ruff check app scripts tests
alembic check
```
