# استقرار Production

## استراتژی پیشنهادی

1. `docker compose up -d --build` — Postgres + Redis + ربات.
2. `DELIVERY_MODE=webhook`، `WEBHOOK_URL=https://bot.example.com`، `WEBHOOK_SECRET=<random>`.
3. Nginx یا Traefik با TLS (Let's Encrypt) پورت ۸۰۸۰ را به سرویس `bot` پروکسی کند؛ مسیر `/webhook` نیاز به احراز `X-Telegram-Bot-Api-Secret-Token` دارد که توسط aiogram بررسی می‌شود.
4. `SUPER_ADMIN_IDS` را به شناسه عددی واقعی محدود کنید و `SECRET_KEY` را با مقدار تصادفی ۳۲+ کاراکتر جایگزین نمایید.
5. `ENVIRONMENT=production`، `LOG_LEVEL=INFO`.

## نمونه Nginx

```nginx
server {
    listen 443 ssl http2;
    server_name bot.example.com;
    ssl_certificate     /etc/letsencrypt/live/bot.example.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/bot.example.com/privkey.pem;
    location /webhook {
        proxy_pass http://127.0.0.1:8080/webhook;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    }
}
```

## بکاپ و بازیابی

```bash
# بکاپ (pg_dump -Fc برای PostgreSQL، sqlite3 backup برای SQLite)
BACKUP_DIR=/var/backups/booking python scripts/backup.py

# بازیابی
python scripts/restore.py /var/backups/booking/booking_YYYYMMDD_HHMMSS.sql
```

پیشنهاد می‌شود بکاپ روزانه با cron و نگهداری ۱۴–۳۰ نسخه پیکربندی شود. بازیابی PostgreSQL با `--clean --if-exists` انجام می‌شود؛ پیش از بازیابی از دسترس خارج کردن ربات توصیه می‌گردد.

## زمان‌بندی پس‌زمینه (APScheduler)

| کار | فاصله |
|---|---|
| یادآوری رزروها (با claim اتمیک) | ۶۰ ثانیه |
| انقضای نگهداری‌ها / پیشنهادهای لیست انتظار / فلاش اعلان‌ها | ۶۰ ثانیه |
| ارسال اعلان‌های صف‌شده | ۳۰ ثانیه |
| پردازش کمپین‌های پیشنهاد همگانی | ۲۰ ثانیه |
| گزارش روزانه صاحبان کسب‌وکار | ۱ دقیقه |
| انقضای رزروهای pending قدیمی | ۱۰ دقیقه |

## امنیت عملیاتی

- تمام کال‌بک‌ها با HMAC امضا می‌شوند (≤۶۴ کاراکتر) و پیش از هر هندلر بررسی می‌شوند.
- لینک‌های عمومی از توکن تصادفی غیرقابل حدس (`secure_token`) استفاده می‌کنند و شناسه ترتیبی DB در آن‌ها نیست.
- حل همزمانی رزرو: `pg_advisory_xact_lock` در PostgreSQL + قفل process-local در تمام دیالکت‌ها + بررسی ظرفیت در تراکنش.
- محدودسازی نرخ درخواست (Redis / memory)، اعتبارسنجی تصاویر با magic-byte، لاگ مميزی (audit) و لاگ خطا با پاک‌سازی داده‌های حساس.
