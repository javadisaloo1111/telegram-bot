# معماری و فهرست کامل ویژگی‌ها

## لایه‌بندی

```
app/
├── config.py                 Pydantic Settings و متغیرهای محیطی
├── logging_config.py         لاگ JSON، پاک‌سازی داده‌های حساس، request_id
├── main.py                   نقطه ورود Polling / Webhook، bootstrap، scheduler
├── database/
│   ├── base.py               UTCDateTime، mixinها، utcnow
│   ├── session.py            AsyncEngine / AsyncSession
│   └── models/               ۳۶ جدول (enums + ۷ ماژول مدل)
├── migrations/               Alembic async env + 0001_initial
├── repositories/             الگوی Repository (base, users, businesses, appointments, engagement, system)
├── services/                 منطق کسب‌وکار (۱۵ سرویس) + DomainErrorها
├── states/                   FSM Groups (ثبت، ویزارد خدمت، رزرو، تنظیمات، مدیریت، پشتیبانی)
├── filters/                  فیلترهای نقش/دسترسی
├── keyboards/                ساخت کال‌بک امضاشده، تقویم جلالی، منوهای Inline/Reply
├── middlewares/              DB، User/Admin Auth، RateLimit، CallbackSignature، Error
├── handlers/
│   ├── common/               /start، Deep Link، منو، راهنما
│   ├── customer/             رزرو، تقویم، لغو/تغییر زمان، لیست انتظار، نظر، پروفایل
│   ├── business/             ثبت کسب‌وکار، پنل، خدمات، برنامه کاری، رزروها و CRM
│   ├── superadmin/           داشبورد، کسب‌وکارها، کاربران، تنظیمات، لاگ، emission همگانی
│   └── support/              تیکت‌ها
├── background/               APScheduler + ۶ کار پس‌زمینه
├── localization/             fa.json، en.json، t() با قابلیت گسترش
├── cache.py / storage.py     Redis Cache/RateLimit و FSM Storage (Redis/Memory)
└── utils/                    persian، phone، security، qr، export، text، pagination
scripts/                      init_db، create_super_admin، migrate، backup، restore، run_bot
tests/                        ۲۹ تست pytest (واحد، یکپارچه، هندلر، پس‌زمینه)
```

## جداول اصلی (۳۶ جدول)

`users`, `admin_users`, `admin_permissions`, `user_roles`, `business_categories`, `businesses`, `business_owners`, `business_public_links`, `business_link_visits`, `business_images`, `business_settings`, `business_working_hours`, `business_working_intervals`, `business_holidays`, `business_schedule_overrides`, `business_services`, `business_service_categories`, `appointments`, `appointment_status_history`, `appointment_notes`, `appointment_holds`, `appointment_reminders`, `waitlist_entries`, `customer_profiles`, `customer_favorite_businesses`, `reviews`, `review_reports`, `support_tickets`, `support_messages`, `notifications`, `broadcast_campaigns`, `broadcast_recipients`, `audit_logs`, `system_logs`, `bot_settings`, `alembic_version`.

## امنیت

- **Multitenancy**: تمام خواندن/نوشتن با محدوده `business_id` و بررسی مالکیت در `AccessService` و `active_business`.
- **IDOR**: تلاش برای دسترسی به شناسه کسب‌وکار یا رزرو متعلق به دیگری، `AccessDeniedError` می‌دهد و پیامی از دادهٔ آن کسب‌وکار افشا نمی‌شود.
- **امضای کال‌بک**: `pack_callback` تمام کال‌بک‌ها را با HMAC-SHA256 امضا می‌کند و طول آن ≤۶۴ کاراکتر است؛ `CallbackSignatureMiddleware` پیش از هندلر، دستکاری‌شده را رد می‌کند.
- **لینک عمومی**: توکن تصادفی ۱۶+ کاراکتر (`secure_token`)؛ حفظ لینک‌های قدیمی به‌طور پیش‌فرض هنگام تولید مجدد.
- **همزمانی**: `pg_advisory_xact_lock` در PostgreSQL، قفل reentrant درون‌پردازه‌ای بر اساس `(business_id, day)` در همه محیط‌ها، و `AppointmentHold` برای نگهداری موقت نوبت هنگام تکمیل رزرو و پیشنهاد لیست انتظار.
- **اعتبارسنجی ورودی**: شماره موبایل Iranian، متن HTML-safe، تصاویر با بررسی magic-byte و حجم مجاز، محدودیت نرخ درخواست، لاگ ممیزی.
- **حذف نرم**: کسب‌وکار، خدمت، کاربر، نظر و دسته‌بندی به‌صورت نرم حذف می‌شوند تا سوابق مالی/آماری باقی بمانند.

## فهرست ویژگی‌های پیاده‌سازی‌شده

| حوزه | قابلیت |
|---|---|
| Multi-tenant | کسب‌وکار نامحدود، مالک چندکسب‌وکاره، صنف‌ها، پیش‌نمایش/ویرایش ثبت |
| تقویم و زمان | تقویم جلالی RTL، ذخیره UTC، منطقه زمانی سراسری و هر کسب‌وکار، بازه/استراحت/تعطیلی/استثنا |
| رزرو | ظرفیت، بافر، پیش‌خبر، محدودیت پیش‌رزرو، نگهداری اتمیک، کد پیگیری یکتا، شماره نوبت روزانه |
| مدیریت رزرو | فیلتر/جستجو/تاریخچه/یادداشت، لغو و تغییر زمان مطابق قوانین، رزرو دستی توسط صاحب کسب‌وکار |
| مشتری | پروفایل، علاقه‌مندی‌ها، گالری، نظرات، لیست انتظار + پیشنهاد خودکار، تیکت |
| صاحب کسب‌وکار | داشبورد، خدمات، CRM، لینک/QR + آمار بازدید، تنظیمات، اطلاع‌رسانی، گزارش CSV/Excel، پیشنهاد همگانی |
| Super Admin | احراز عددی، پنل کامل، تأیید کسب‌وکار، صنف‌های سفارشی، broadcast، دسترسی‌ها، تنظیمات، لاگ، پشتیبانی |
| کارهای پس‌زمینه | یادآوری بدون تکرار، انقضای نگهداری/پیشنهاد، فلاش اعلان، کمپین، گزارش روزانه، انقضای رزرو |
| عملیات | Polling/Webhook، health، بکاپ/بازیابی، Docker/Compose، Alembic، pytest، ruff |
