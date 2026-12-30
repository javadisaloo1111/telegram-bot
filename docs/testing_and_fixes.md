# نتایج تست و گزارش رفع خطاها

## نتایج نهایی

| بررسی | نتیجه |
|---|---|
| `pytest -q` | **29 passed** (تست واحد، یکپارچه سرویس‌ها، دسپچر هندلرها، کارهای پس‌زمینه) |
| `ruff check app scripts tests` | **All checks passed!** (۰ خطا) |
| `alembic upgrade head` + `alembic check` | اعمال پاک و **No new upgrade operations detected** |
| `scripts/init_db.py` | ۱۲ صنف پیش‌فرض و تنظیمات سراسری درج شد |
| `scripts/create_super_admin.py` | اعطای مدیرکل با شناسه عددی موفق |
| `scripts/backup.py` / `scripts/restore.py` | بکاپ و بازیابی SQLite با موفقیت آزمون شد |
| ایمپورت تمام لایه‌ها | `main`, `handlers`, `background` بدون خطا |

## پوشش تست‌ها

- `tests/test_utils_and_security.py` (۱۴ تست): تبدیل اعداد و تاریخ جلالی، منطقه زمانی تهران، نرمال‌سازی موبایل، امضای HMAC کال‌بک و تشخیص دستکاری، اعتبارسنجی تصویر، QR و خروجی CSV/Excel فارسی.
- `tests/test_services.py` (۶ تست): ثبت کسب‌وکار/صنف/لینک/حفظ لینک قدیمی/حذف نرم، تداخل رزرو و ایزولاسیون مستأجران، نگهداری موقت و انقضاء، **`claim_waitlist_offer`** و ارتقای لیست انتظار، گزارش/خروجی/اعلان/نظر/تیکت/ممیزی، کمپین پیشنهاد همگانی، استثنای برنامه کاری و استراحت.
- `tests/test_handlers.py` (۵ تست): رد دستورات مدیریتی برای غیرمدیر، ورود مدیرکل، رد کال‌بک جعلی توسط middleware، ردیابی بازدید Deep Link، جلوگیری از دسترسی مالک به کسب‌وکار دیگری (IDOR).
- `tests/test_background.py` (۴ تست): claim اتمیک یادآوری و جلوگیری از تکرار، انقضای نگهداری و رزرو pending، پردازش کمپین و گزارش روزانه، ثبت ۶ کار در APScheduler.

## خطاهای شناسایی و برطرف‌شده (گزارش رفع خطا)

| # | خطا | علت | رفع |
|---|---|---|---|
| ۱ | `TypeError: unhashable type: 'FailFast'` در aiogram 3.34 با Python 3.11 | ناسازگاری نسخه | پین `aiogram==3.20.0.post0` و `greenlet` |
| ۲ | `AttributeError: Func` / `KeyError: 'formatters'` در Alembic | ایمپورت نادرست و پیکربندی لاگ | اصلاح `env.py` و `alembic.ini` |
| ۳ | `AmbiguousForeignKeysError` | چند FOREIGN KEY به `users` |join صریح با `primaryjoin`/`foreign_keys` |
| ۴ | `MissingGreenlet` هنگام حذف بازه‌ها | lazy load در مسیر async | حذف bulk با `delete(BusinessWorkingInterval)` |
| ۵ | مقایسه naive/aware datetime و `impl = UTCDateTime()` | ذخیره نادرست UTC | `UTCDateTime` با `DateTime(timezone=True, impl=...)` و `render_item` در Alembic |
| ۶ | `ScalarResult.limit` در PostgreSQL/SQLite | اعمال limit بعد از execute | انتقال `limit()/offset()` پیش از execute |
| ۷ | `TypeError: 'async_generator' object is not iterable` | await نادرست در ReportService | حلقه صریح async |
| ۸ | `callback_op`/`args_of` عملیات را از دست می‌داد | `unpack_callback` بخشی از آرایه را حذف می‌کرد | بازگشت کامل `tuple(parts)` |
| ۹ | **غیرفعال بودن خاموش Middlewareها در اجرای واقعی** | `dp.update.outer_middleware` شیء `Update` می‌دهد نه `Message`؛middlewareها `getattr(event, 'from_user')` را می‌خواندند | unwrapping `event.event` در User/RateLimit/CallbackGuard/Error؛ اکنون احراز عددیadmin، امضای کال‌بک و محدودیت نرخ واقعاً اجرا می‌شوند (توسط تست دسپچر اثبات شد) |
| ۱۰ | `BookingConflictError` هنگام `claim_waitlist_offer` | هلد پیشنهاد، همان اسلات را در `generate_slots` مسدود می‌کرد | پارامتر `exclude_hold_token` در `generate_slots` و ارسال آن از `create_booking` |
| ۱۱ | خروجی نامعتبر `fmt="exe"` به‌جای خطا، CSV برمی‌گرداند | فقدان اعتبارسنجی فرمت | `ValidationError` صریح در `_export` |
| ۱۲ | پنجره گزارش `year` رزروهای آینده را شامل نمی‌شد | پنجره پیش‌فرض گذشته‌محور | گسترش پنجره به آینده و تعریف صریح `year` |
| ۱۳ | گزارش روزانه بر اساس ساعت UTC به‌جای منطقه زمانی کسب‌وکار | مقایسه با `now` UTC | تبدیل به `to_local(now, settings.timezone)` |
| ۱۴ | هندلر تکراری `wizard_input` و پیام دوگانه در چند ویزارد | کپی‌برداری در طول توسعه | حذف کپی، یکدست‌سازی پیام‌ها |
| ۱۵ | رشته‌های ناخالص فارسی/چینی و کلید ترجمه گم‌شده `business_menu` | ویرایش‌های میانی | پاک‌سازی کامل، افزودن ترجمه واقعی و بررسی تمام کلیدهای `t()` |
| ۱۶ | `scripts/init_db.py` با `asyncio.run` درون حلقه رویداد Alembic | اجرای `command.upgrade` در coroutine | اجرای مایگریشن پیش از `asyncio.run(seed())` |
| ۱۷ | `scripts/create_super_admin.py` به دلیل نیاز بهadmin موجود شکست می‌خورد | فراخوانی `grant_admin` محافظت‌شده | bootstrap مستقیم CLI با ثبت ممیزی |

تمام موارد بالا با تست‌های مستقل (`pytest`) و اجرای واقعی اسکریپت‌ها تأیید شده‌اند.
