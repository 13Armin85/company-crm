# راه‌اندازی و عملیات

1. در محیط تست migrationهای Django را اجرا کنید. `0188_assistant_permissions` دو مجوز `Assistant.View` و `Assistant.Insight.View` را به کاتالوگ شرکت‌های موجود اضافه می‌کند.
2. برای نمایش صفحه و ویجت، `CRM_ASSISTANT_ENABLED=1` را برای API تنظیم کنید. کاربر به `Assistant.View` و یکی از `Report.View` یا `Report.ViewAll` نیاز دارد. مجوزهای منبع همچنان اعمال می‌شوند.
3. برای پیشنهادهای دوره‌ای، `CRM_ASSISTANT_INSIGHTS_ENABLED=1` را برای API، worker و beat تنظیم کنید و مجوز `Assistant.Insight.View` را تخصیص دهید. برنامه هر ۱۵ دقیقه اجرا می‌شود. گزینهٔ اعلان تیم در حساب کاربر بر اعلان داخلی اثر دارد.
4. برای خاموش کردن فوری، پرچم‌ها را صفر و فرایندهای مرتبط را با تنظیمات جدید اجرا کنید. migration سابقهٔ داده‌های CRM را بازنویسی نمی‌کند. وضعیت پیشنهادها در `crm_surface_values` با کلید `assistant-insights-v1` در پشتیبان معمول PostgreSQL قرار می‌گیرد.

برای اجرای آزمون‌ها از محیط ایزولهٔ مخزن استفاده کنید.

```sh
docker compose -f docker-compose-test.yml run --rm --build api-tests pytest plane/tests/unit/test_assistant_query.py plane/tests/contract/app/test_assistant.py
pnpm exec turbo run build --filter=web
pnpm --filter web test
pnpm --filter web check:types
```

## اجرای محلی در Docker

پیکربندی اصلی در `docker-compose-dev.yml` است و مقادیر دو پرچم را از `.env.dev` می‌گیرد. راه‌اندازی معمول با `start.ps1` است. برای سرو نسخهٔ ساخته‌شدهٔ CRM وب با Caddy می‌توان از override زیر استفاده کرد. ابتدا خروجی SPA را با `VITE_API_BASE_URL=http://localhost:3000` بسازید.

```powershell
docker compose --env-file .env.dev -f docker-compose-dev.yml -f docker-compose-workstation.yml -f docker-compose-assistant.yml up -d --wait --wait-timeout 900 migrator api worker beat-worker frontend
docker compose --env-file .env.dev -f docker-compose-dev.yml -f docker-compose-workstation.yml -f docker-compose-assistant.yml logs --tail 100 migrator api frontend
```

رابط محلی از `http://localhost:3000` و پس از ورود از `/sections/assistant/assistant` قابل دسترسی است. این override رابط وب CRM را سرو می‌کند. برای اجرای رابط‌های توسعهٔ ادمین، فضا و Live از Compose معمول استفاده کنید. اگر رجیستری تصویر MinIO در دسترس نبود، `CRM_ASSISTANT_MINIO_IMAGE` می‌تواند تصویر محلی سازگار را مشخص کند.

آزمون مرورگر در `apps/web/tests/browser/crm-assistant.mjs` ورود، ارسال پرسش، ثبت تحلیل و افزودن ویجت را بررسی می‌کند. در صورت استفاده از نصب موقت Playwright، مسیر فایل ورودی آن را با `CRM_BROWSER_PLAYWRIGHT` مشخص کنید.

رجیستری Docker درخواست دریافت تصویر RabbitMQ را با `403 Forbidden` رد کرد. آزمون‌های هدفمند Django با PostgreSQL 16 و Redis 7 در کانتینرهای موقت و محیط محلی Python 3.14 اجرا شدند. برای سازگاری محیط موقت، نسخهٔ محلی httpx با نسخهٔ قفل‌شدهٔ مخزن متفاوت بود. آزمون رکورد سفارشی بدون تیکت در بک‌اند و آزمون نمایش روش محاسبه در رابط گزارش روی نسخهٔ پایهٔ مخزن نیز شکست خوردند.

در اجرای پیشین بک‌اند، ۱۲ آزمون اختصاصی دستیار با PostgreSQL و Redis موقت موفق بود. در اجرای پیشین مجموعهٔ کامل فرانت‌اند، ۸۰۵ آزمون موفق و یک آزمون گزارش ناموفق بود. اندازه‌گیری بار و SLA انجام نشده است.

در اجرای محلی اخیر، تصویرهای API و فرانت‌اند ساخته شدند و چهار سرویس زیرساختی سالم شدند. Compose پس از راه‌اندازی migrator، هنگام انتظار برای تکمیل وابستگی‌ها به مهلت اجرا رسید. سلامت مسیر مرورگر و API در این تلاش تأیید نشد.
