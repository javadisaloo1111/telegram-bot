# ساخت ربات و تعیین مدیرکل

## ۱. ساخت ربات در BotFather

1. در تلگرام `@BotFather` را باز کنید و `/newbot` بفرستید.
2. نام نمایشی و سپس نام کاربری (پایان یافته به `bot`) را وارد کنید.
3. توکن دریافتی را در `.env` در برابر `BOT_TOKEN` قرار دهید و نام کاربری را در `BOT_USERNAME` وارد کنید (بدون `@`).
4. برای فعال شدن دستورات `/start` و دکمه‌های Deep Link، `/setcommands` و `/setprivacy` را از BotFather بررسی کنید (پیشنهاد: privacy = Enable، مگر آنکه ربات در گروه‌ها نیاز به خواندن پیام‌ها داشته باشد).

## ۲. یافتن شناسه عددی تلگرام (SUPER_ADMIN_IDS)

احراز هویت مدیرکل **فقط بر اساس شناسه عددی Telegram User ID** است؛ نام کاربری، نام نمایشی یا شماره تلفن پذیرفته نمی‌شود و به‌هیچ‌وجه از سوی کاربر قابل جعل نیست.

روش‌ها:
- `@userinfobot` را استارت کنید؛ عدد کنار `Id` همان شناسه شماست.
- یا پس از اجرای ربات، `/start` بفرستید و سپس:

```bash
python -c "
import asyncio
from app.database import Database
from app.repositories import UserRepository
async def m():
    db = Database()
    async with db.session() as s:
        for u in (await UserRepository(s).all(limit=20)):
            print(u.telegram_id, u.first_name, u.username)
    await db.dispose()
asyncio.run(m())
"
```

شناسه را در `.env` وارد کنید:

```env
SUPER_ADMIN_IDS=123456789,987654321
```

پس از راه‌اندازی مجدد، دکمه «مدیریت کل» فقط برای این شناسه‌ها نمایش داده می‌شود و دستورات مدیریتی برای سایر کاربران در لایه middleware مسدود می‌گردند.

## ۳. اعطای دسترسی به مدیران بیشتر

```bash
python scripts/create_super_admin.py <NUMERIC_TELEGRAM_ID> --note "توضیح"
```

یا از پنل `/admin` → «مدیریت دسترسی‌ها» → «اعطای دسترسی». لغو دسترسی با `/admin` یا `UserService.revoke_admin` ممکن است؛ شناسه‌های `.env` همیشه مدیرکل باقی می‌مانند.
