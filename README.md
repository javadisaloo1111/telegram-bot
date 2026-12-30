# ربات هوشمند رزرو نوبت تلگرام (Multi-Tenant Persian Booking SaaS)

سامانه کامل، چندمستأجره و آماده بهره‌برداری برای ثبت کسب‌وکارها، ارائه خدمات، تقویم جلالی، رزرو همزمان ایمن، اعلان‌های هوشمند، گزارش‌گیری، پشتیبانی و پنل مدیریت کل —همه در داخل تلگرام.

> زبان رابط: فارسی (RTL) | تاریخ نمایش: جلالی | ذخیره‌سازی: UTC | منطقه زمانی پیش‌فرض: `Asia/Tehran`

## فهرست مستندات

| سند | توضیح |
|---|---|
| [راهنمای نصب و راه‌اندازی](docs/installation.md) | پیش‌نیازها، `.env`، Long Polling، Docker Compose، مایگریشن |
| [راهنمای استقرار و Production](docs/deployment.md) | Webhook، HTTPS، Nginx، بکاپ/بازیابی، مانیتورینگ |
| [راهنمای BotFather و شناسه مدیرکل](docs/botfather_and_admin.md) | ساخت ربات، یافتن Telegram ID عددی، نحوه امنیت احراز هویت |
| [راهنمای استفاده: صاحب کسب‌وکار](docs/owner_guide.md) | ثبت ۱۵ مرحله‌ای، خدمات، برنامه کاری، رزروها، لینک/QR، گزارش |
| [راهنمای استفاده: مشتری](docs/customer_guide.md) | رزرو، کد پیگیری، لغو/تغییر زمان، لیست انتظار، نظرات، پشتیبانی |
| [راهنمای استفاده: مدیرکل](docs/superadmin_guide.md) | داشبورد، کسب‌وکارها، کاربران، ارسال همگانی، تنظیمات، لاگ‌ها |
| [معماری و فهرست ویژگی‌ها](docs/architecture.md) | لایه‌ها، ۳۶ جدول، سرویس‌ها، امنیت، فهرست کامل قابلیت‌ها |
| [گزارش رفع خطاها و نتایج تست](docs/testing_and_fixes.md) | نتایج pytest، ruff، مایگریشن و خطاهای برطرف‌شده |
| [محدودیت‌های وابسته به اطلاعات Production](docs/production_notes.md) | مقادیری که پس از دریافت اطلاعات واقعی تنظیم می‌شوند |

## شروع سریع (محلی)

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# .env را ویرایش کنید: BOT_TOKEN و SUPER_ADMIN_IDS (شناسه عددی)
export DATABASE_URL="sqlite+aiosqlite:///./booking.sqlite3"   # برای توسعه محلی
python scripts/init_db.py
python -m app.main
```

## شروع سریع (Production با Docker)

```bash
cp .env.example .env
# BOT_TOKEN، SUPER_ADMIN_IDS، POSTGRES_PASSWORD، SECRET_KEY، WEBHOOK_URL را تنظیم کنید
docker compose up -d --build
docker compose logs -f bot
```

## دستورات ربات

| دستور | دسترسی | کاربرد |
|---|---|---|
| `/start` | همگان | شروع / ورود از لینک اختصاصی کسب‌وکار (`/start b_<token>`) |
| `/menu` | همگان | منوی اصلی |
| `/help` `/support` | همگان | راهنما و تیکت پشتیبانی |
| `/cancel` | همگان | لغو عملیات جاری FSM |
| `/profile` `/appointments` | همگان | پروفایل و رزروهای من |
| `/newbusiness` | همگان | ثبت کسب‌وکار جدید (جلسه ثبت ۱۵ مرحله‌ای) |
| `/business` `/bookings` `/schedule` `/services` | صاحب کسب‌وکار | پنل کسب‌وکار |
| `/admin` `/stats` `/users` `/businesses` `/allbookings` `/settings` `/broadcast` `/logs` | مدیرکل (فقط Telegram ID عددی) | پنل مدیریت کل |
