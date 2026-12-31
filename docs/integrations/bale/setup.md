# راه‌اندازی بازوی بله

بازوی مقصد این پروژه [Amard_crm_bot](https://ble.ir/Amard_crm_bot) است. مالک، توکن همان بازو را در فایل محرمانهٔ میزبان قرار می‌دهد. مقدار توکن نباید در چت، Git، فایل نمونه، خروجی Compose یا تاریخچهٔ فرمان قرار گیرد.

## توسعه با بلهٔ آزمایشی

پیش‌نیازهای Compose توسعه را طبق README پروژه آماده کنید. این تنظیمات فقط به نمونهٔ ساختگی وصل می‌شوند.

```powershell
$env:BALE_ENABLED = 'true'
docker compose --env-file .env.dev -f docker-compose-dev.yml --profile bale up -d api bale-fake
docker compose --env-file .env.dev -f docker-compose-dev.yml exec api python manage.py migrate
docker compose --env-file .env.dev -f docker-compose-dev.yml --profile bale up -d bale-bot
docker compose --env-file .env.dev -f docker-compose-dev.yml --profile bale exec bale-bot python manage.py bale_bot --check
```

در آزمون‌های قراردادی سرور ساختگی روی loopback محیط pytest اجرا می‌شود. سرویس `bale-fake` برای تست دستی به شبکهٔ خصوصی Compose محدود است و پورت میزبان ندارد.

## متغیرها

| متغیر                                    | کاربرد                                                                                     |
| ---------------------------------------- | ------------------------------------------------------------------------------------------ |
| `BALE_ENABLED`                           | پیش‌فرض `false`. برای API و poller در همان محیط باید `true` باشد                           |
| `BALE_TOKEN_SOURCE`                      | مسیر خصوصی روی میزبان برای Docker secret. پیش‌فرض مسیر `.secrets/bale_bot_token`           |
| `BALE_BOT_TOKEN_FILE` / `BALE_BOT_TOKEN` | فقط در کانتینر poller. یکی برای فایل secret یا مقدار تزریق‌شده توسط secret store           |
| `BALE_BOT_USERNAME`                      | نام کاربری مورد انتظار برای مقایسه با `getMe`. در این نصب `Amard_crm_bot`                  |
| `BALE_POLL_TIMEOUT_SECONDS`              | زمان انتظار دریافت، پیش‌فرض ۱۵ ثانیه                                                       |
| `BALE_DELIVERY_BATCH_SIZE`               | سقف کار هر دور، پیش‌فرض ۲۰                                                                 |
| `BALE_RETRY_LIMIT`                       | سقف تلاش، پیش‌فرض ۸                                                                        |
| `BALE_RETENTION_DAYS`                    | نگهداری رسیدها و ممیزی اتصال، پیش‌فرض ۱۴ روز                                               |
| `BALE_API_BASE_URL`                      | بلهٔ واقعی `https://tapi.bale.ai`. آدرس دیگر فقط در محیط ساختگی با توکن تست پذیرفته می‌شود |

برای فایل secret در Linux، مالکیت و مجوز خواندن را به‌شکلی تنظیم کنید که UID `10001` کانتینر آن را بخواند. بهتر است فایل خارج از پوشهٔ پروژه، در secret store یا مسیر خصوصی میزبان قرار گیرد. در محیطی که پیاده‌سازی Compose مالکیت secret را از میزبان حفظ می‌کند، فایل باید روی میزبان برای همین UID قابل خواندن باشد. secret را فقط به سرویس `bale-bot` بدهید. فقط یک پایگاه دادهٔ فعال باید برای همین توکن polling کند.

## آماده‌سازی انتشار

در محیط تست ابتدا از دیتابیس نسخهٔ پشتیبان بگیرید، ساخت و مهاجرت را تمرین کنید و آزمون‌های پذیرش را انجام دهید. پیکربندی Compose تولید زیر برای اجرای کنترل‌شده پس از تأیید انتشار است. سامانه‌ای که با override نصب شده باید تغییرات سرویس `bale-bot` و متغیر `BALE_ENABLED` را به همان override فعال منتقل کند.

```bash
docker compose --env-file .env.production -f docker-compose-production.yml build api
docker compose --env-file .env.production -f docker-compose-production.yml --profile maintenance run --rm migrator
docker compose --env-file .env.production -f docker-compose-production.yml --profile bale run --rm --no-deps bale-bot python manage.py bale_bot --check
docker compose --env-file .env.production -f docker-compose-production.yml --profile bale up -d api worker beat-worker bale-bot
docker compose --env-file .env.production -f docker-compose-production.yml --profile bale exec bale-bot python manage.py bale_bot --health
```

فرمان `--check` فقط `getMe` و `getWebhookInfo` را فراخوانی می‌کند. اگر webhook فعال است، poller شروع نمی‌شود. حذف webhook فقط پس از بررسی تنظیم فعلی و تأیید مالک انجام شود. API رسمی امکان تنظیم منوی دستورات دارد و منوی داخل ربات بدون تغییر تنظیمات مالک فعال است.

از تنظیمات CRM، مدیر فضای کاری اتصال را فعال می‌کند. اتصال حساب برای همهٔ اعضای فعال انسانی آن فضای کاری، با هر نقش یا بدون نقش سفارشی، در دسترس است؛ حساب‌های جدید هم از همین قاعده پیروی می‌کنند. مجوز تاریخی `Bale.Connect` شرط اتصال نیست و نیازی به تخصیص دستی آن ندارید. `Bale.Manage` همچنان فقط مدیریت تنظیمات و اتصال‌ها را کنترل می‌کند. کاربر کد ۵ دقیقه‌ای دریافت می‌کند، آن را با `/link کد` در گفت‌وگوی خصوصی می‌فرستد و شناسهٔ نمایشی درخواست اتصال را در CRM تأیید می‌کند. اعلان در ابتدا خاموش است و کاربر آن را جداگانه روشن می‌کند. همهٔ عملیات ربات به مجوزهای عادی CRM همان کاربر محدود می‌مانند.

صفحهٔ اتصال زمان آخرین ارتباط، توقف، ادامه، اعلان و قطع ارتباط را نشان می‌دهد. نشانی [بازوی سازمان](https://ble.ir/Amard_crm_bot) از بیرون شبکه قابل باز شدن است. لینک‌های داخلی خود CRM به دسترسی LAN یا VPN سازمانی نیاز دارند.

## مرور کار با ربات

پس از اتصال، با `/start` یا `/menu` منوی دکمه‌ای فارسی را باز کنید.

- **اعلان‌ها** فهرست خوانده‌شده و خوانده‌نشده، مشاهدهٔ یک اعلان و خواندن همه را دارد. کاربر می‌تواند ارسال خودکار را در بله یا صفحهٔ تنظیمات CRM فعال کند.
- **تقویم و رویدادها** تقویم شمسی قابل لمس و برنامهٔ روز و هفته را نشان می‌دهند. ثبت رویداد از تقویم شروع می‌شود و تاریخ، زمان و تأیید نهایی را در خود بله دارد.
- **کارها و گزارش کار** فیلترهای کار، فعالیت‌های گزارش و ذخیرهٔ پیش‌نویس یا ثبت نهایی را با دکمه ارائه می‌کنند.
- **مرخصی‌ها** درخواست‌های شخصی و فرم روزانه یا ساعتی با محاسبهٔ مدت را نشان می‌دهد. کاربران دارای مجوز مشاهدهٔ همه، فهرست کارکنان را هم می‌بینند. دلیل، پیوست، پیش‌نمایش سند و امضای نهایی در صفحهٔ همان درخواست در CRM تکمیل می‌شوند.

تاریخ شمسی با اسلش و تاریخ میلادی با قالب ISO پذیرفته می‌شود. ارقام فارسی، عربی و لاتین در ورودی تاریخ، ساعت، شمارهٔ صفحه و کد اتصال قابل استفاده‌اند. گزینه‌های ارجاع به رکورد و دکمه‌های تأیید زمان محدود دارند.
