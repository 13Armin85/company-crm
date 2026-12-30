# راهنمای توسعه و اجرای محلی با Docker

این پروژه نسخهٔ متن‌باز Plane برای مدیریت پروژه، کارها، چرخه‌های کاری و همکاری تیمی است. این راهنما اجرای کامل محیط توسعه روی لینوکس، macOS و ویندوز را توضیح می‌دهد؛ رابط کاربری، پنل مدیریت، API، سرویس‌های پس‌زمینه و پنل وب دیتابیس همگی داخل Docker اجرا می‌شوند.

اطلاعات اختصاصی سرور، گزارش‌های انتشار، فایل‌های محیطی و نسخه‌های پشتیبان در Git نگهداری نمی‌شوند. فایل‌های عمومی لازم برای ساخت Docker در مسیر `docker/dev` قرار دارند؛ تنظیمات خصوصی هر محیط باید روی همان سیستم نگهداری شوند.

## شروع سریع

از ریشهٔ همین پروژه، روی **لینوکس یا macOS** فقط این فرمان را اجرا کنید:

```bash
bash start.sh
```

روی **ویندوز**، با نصب بودن Docker Desktop در حالت **Linux containers**، در PowerShell این فرمان را بزنید؛ اگر Docker خاموش باشد اسکریپت آن را اجرا می‌کند:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\start.ps1
```

ساخت اولیه ایمیج‌ها و دریافت وابستگی‌ها ممکن است چندین دقیقه طول بکشد. منتظر پیام `Ready` بمانید. سپس [برنامه](http://localhost:3000)، [پنل ادمین](http://localhost:3001/god-mode/) یا [پنل دیتابیس](http://localhost:5050) را باز کنید.

این فرمان‌ها فایل تنظیمات و کلید تصادفی را در اولین اجرا می‌سازند، ایمیج‌های لازم را خودکار دریافت یا build می‌کنند، migration و آماده‌سازی اولیه را اجرا می‌کنند و تا آماده‌شدن سرویس‌ها منتظر می‌مانند. سپس می‌توانید ترمینال را ببندید؛ کانتینرها در پس‌زمینه روشن می‌مانند.

روی **Ubuntu و Debian** اگر Docker یا Compose نصب نباشد، `start.sh` آن‌ها را از [مخزن رسمی Docker](https://docs.docker.com/engine/install/ubuntu/#install-using-the-apt-repository) نصب می‌کند. فقط هنگام نیاز به دسترسی مدیریتی ممکن است رمز `sudo` درخواست شود. Docker محلی خاموش نیز خودکار روشن می‌شود؛ اگر کاربر دسترسی به سوکت نداشته باشد همان اجرا با `sudo docker` ادامه پیدا می‌کند و نیازی به خروج و ورود دوباره نیست. اسکریپت بسته‌های متعارض یا موتور کانتینر موجود را حذف نمی‌کند.

همین فرمان بعد از `git pull` هم قابل استفاده است؛ ساخت ایمیج‌ها با کش Docker انجام می‌شود تا آخرین کد اجرا شود. برای استفاده از ایمیج‌های موجود بدون build، `bash start.sh --no-build` یا `.\start.ps1 -NoBuild` را اجرا کنید. برای جلوگیری از نصب بسته‌های سیستم، گزینهٔ `--no-install` را اضافه کنید. روش قبلی `bash setup.sh --docker` همچنان کار می‌کند.

تمام اسکریپت‌ها، Dockerfileها، `docker-compose-dev.yml`، `docker-compose-workstation.yml`، `pnpm-lock.yaml` و **قالب** `.env.dev.example` را همراه کد در Git قرار دهید. فایل واقعی `.env.dev` و داده‌های Docker محلی هستند؛ در کلون تازه خودکار ساخته می‌شوند. نیازی به کپی فایل env، نصب وابستگی روی میزبان یا تکمیل فرم راه‌اندازی God mode نیست.

اسکریپت‌های راه‌اندازی در صورت وجود `docker-compose-workstation.yml` آن را خودکار اعمال می‌کنند تا پروژهٔ `company-crm-local` با همان ایمیج‌ها و Volumeهای فعلی اجرا شود. نام پروژه به `plane-dev` تحمیل نمی‌شود؛ در نتیجه محیط دیگری از پوشهٔ قدیمی جایگزین این CRM نخواهد شد. دستورات مستقیم Compose در این راهنما نیز از هر دو فایل استفاده می‌کنند؛ در کلونی که فایل workstation ندارد، بخش `-f docker-compose-workstation.yml` را حذف کنید.

برای همگام‌سازی تغییرات فرانت‌اند هنگام توسعه، ترمینال این فرمان را باز نگه دارید:

```bash
bash start.sh --watch
```

```powershell
.\start.ps1 -Watch
```

## پیش‌نیازها

- روی Ubuntu و Debian: Bash، دسترسی root یا sudo در صورت نیاز به نصب Docker؛ روی سایر توزیع‌های لینوکس: Docker Engine و افزونهٔ Compose نصب‌شده؛ روی ویندوز و macOS: Docker Desktop نصب‌شده با موتور Linux.
- Docker Compose نسخهٔ ۲٫۳۲ یا جدیدتر، برای پشتیبانی از `watch` و `initial_sync` در این پیکربندی.
- روی لینوکس و macOS: Bash و ابزارهای استاندارد سیستم (`od`، `tr`، `sed` و `mktemp`).
- دسترسی اینترنت برای دریافت ایمیج‌ها و وابستگی‌ها در ساخت اولیه.
- فضای کافی برای ایمیج‌ها و وابستگی‌های پروژه و حافظهٔ کافی برای اجرای هم‌زمان سرویس‌ها.
- آزاد بودن پورت‌های `3000`، `3001`، `3002`، `3100`، `5050`، `8000`، `9000` و `9090`.

برای این روش نیازی به نصب Node.js، pnpm، Python یا PostgreSQL روی سیستم میزبان نیست. ابزارهای برنامه داخل ایمیج‌ها نصب می‌شوند. فرمان `bash setup.sh` بدون `--docker` همچنان روش قدیمی آماده‌سازی توسعه روی میزبان را اجرا می‌کند.

روی لینوکس، `start.sh` سرویس Docker محلی را در صورت نیاز فعال می‌کند. پس از ساخت کانتینرها، سیاست `restart: unless-stopped` سرویس‌ها را با شروع دوبارهٔ Docker بالا می‌آورد؛ سرویس‌هایی که دستی متوقف کرده‌اید با فرمان راه‌اندازی دوباره اجرا می‌شوند.

پیکربندی پایه MinIO را از سورس نسخهٔ ثابت upstream داخل Docker می‌سازد. پیکربندی workstation از ایمیج ثابت موجود روی این دستگاه و Volume فعلی فایل‌ها استفاده می‌کند.

رجیستری پیش‌فرض npm مانند `.npmrc` پروژه، `https://registry.npmmirror.com/` است. برای انتخاب رجیستری مورد اعتماد خود، `NPM_REGISTRY` را در `.env.dev` تعیین کنید و با گزینهٔ بازسازی اجرا کنید؛ برای نمونه `NPM_REGISTRY=https://registry.npmjs.org/` و سپس `bash setup.sh --docker --build` (ویندوز: `.\setup-dev.ps1 -Build -NoWatch`).

برای ساخت MinIO، دانلود Go ابتدا از پراکسی رسمی، سپس در صورت خطا از `goproxy.io` و در آخر مستقیم از سورس انجام می‌شود. متغیر `GO_PROXY` نیز برای انتخاب پراکسی مورد اعتماد خود قابل تنظیم است؛ برای نمونه `GO_PROXY=https://goproxy.io,direct`.

برای بررسی Docker:

```powershell
docker version
docker compose version
docker compose watch --help
```

اگر PowerShell به‌علت سیاست اجرای اسکریپت‌ها مانع اجرا شد، می‌توانید فقط برای همان پردازش اجرا کنید:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\setup-dev.ps1 -Watch
```

## آدرس‌ها و اطلاعات ورود

این اطلاعات پیش‌فرض محیط توسعهٔ محلی است. مقادیر حساب‌های برنامه و pgAdmin در فایل `.env.dev` قرار دارند.

| بخش                            | آدرس                            | ایمیل یا نام کاربری | رمز عبور           |
| ------------------------------ | ------------------------------- | ------------------- | ------------------ |
| کاربر عادی                     | http://localhost:3000           | `user@plane.local`  | `UserDev!2026`     |
| ادمین اصلی Plane، پنل God mode | http://localhost:3001/god-mode/ | `admin@plane.local` | `AdminDev!2026`    |
| پنل وب دیتابیس، pgAdmin        | http://localhost:5050           | `admin@example.com` | `DatabaseDev!2026` |
| کنسول فایل‌ها، MinIO           | http://localhost:9090           | `access-key`        | `secret-key`       |

نشانی اصلی برنامه `http://localhost:3000` است؛ نشانی‌های API، احراز هویت و سرویس‌ها برای همین میزبان تنظیم شده‌اند. سرور توسعه آدرس `http://127.0.0.1:3000` را خودکار به نشانی اصلی هدایت می‌کند تا درخواست‌های نشست و کوکی ورود روی یک میزبان باشند. پورت‌های منتشرشده فقط روی همین کامپیوتر در دسترس هستند. این تنظیمات، رمزها و حالت `DEBUG` مخصوص توسعه‌اند؛ برای انتشار عمومی باید پیکربندی جداگانه داشته باشید.

### ورود کاربر عادی

1. وارد http://localhost:3000 شوید.
2. ایمیل `user@plane.local` را وارد کنید و ادامه دهید.
3. رمز `UserDev!2026` را وارد کنید.
4. فضای کاری **Development** با مسیر `dev-workspace` در دسترس است.

این حساب عضو فضای کاری است و اجازهٔ ورود به تنظیمات ادمین اصلی را ندارد.

### ورود ادمین

در http://localhost:3001/god-mode/ با ایمیل `admin@plane.local` و رمز `AdminDev!2026` وارد شوید. این حساب ادمین اصلی Plane است و تنظیمات نمونهٔ نصب‌شده را مدیریت می‌کند. همین حساب در برنامهٔ اصلی نیز قابل ورود است و دسترسی ادمین فضای کاری Development را دارد.

ورود برنامه و God mode نشست‌های جداگانه دارند؛ می‌توانید در یک مرورگر، برنامه را با کاربر عادی و پنل God mode را با ادمین باز کنید. God mode با پنل ادمین پیش‌فرض Django تفاوت دارد.

## اتصال به دیتابیس در مرورگر

1. آدرس http://localhost:5050 را باز کنید.
2. با `admin@example.com` و رمز `DatabaseDev!2026` وارد pgAdmin شوید.
3. در فهرست سمت چپ، **Servers → Plane development** را باز کنید.
4. اگر رمز اتصال به سرور خواسته شد، `plane` را وارد کنید.
5. دیتابیس `plane` و جدول‌های آن زیر **Databases → plane → Schemas → public → Tables** هستند.

| مشخصهٔ اتصال PostgreSQL         | مقدار      |
| ------------------------------- | ---------- |
| Host name/address               | `plane-db` |
| Port                            | `5432`     |
| Maintenance database / Database | `plane`    |
| Username                        | `plane`    |
| Password                        | `plane`    |

رمز ورود به سایت pgAdmin با رمز اتصال به PostgreSQL متفاوت است. میزبان `plane-db` نام سرویس در شبکهٔ Docker است و از داخل pgAdmin کار می‌کند؛ پورت PostgreSQL روی میزبان منتشر نشده است.

برای اجرای SQL از ترمینال:

```powershell
docker compose --env-file .env.dev -f docker-compose-dev.yml -f docker-compose-workstation.yml exec plane-db psql -U plane -d plane
```

## تنظیمات و نگهداری رمزها

اسکریپت در اولین اجرا `.env.dev` را از `.env.dev.example` می‌سازد و برای `DEV_SECRET_KEY` یک مقدار تصادفی تولید می‌کند. اجراهای بعدی فایل را بازنویسی نمی‌کنند. این فایل وارد Git و ایمیج فرانت‌اند نمی‌شود.

| متغیر                                        | کاربرد                                                            |
| -------------------------------------------- | ----------------------------------------------------------------- |
| `DEV_SECRET_KEY`                             | کلید محلی برنامه و ارتباط سرویس Live؛ مقدار تولیدشده را نگه دارید |
| `DEV_ADMIN_EMAIL` / `DEV_ADMIN_PASSWORD`     | حساب ادمین اولیه                                                  |
| `DEV_USER_EMAIL` / `DEV_USER_PASSWORD`       | حساب کاربر عادی اولیه                                             |
| `DEV_PGADMIN_EMAIL` / `DEV_PGADMIN_PASSWORD` | حساب اولیهٔ پنل pgAdmin                                           |

برای شخصی‌سازی حساب‌های اولیه، پیش از نخستین اجرا مقادیر موردنظر را در `.env.dev.example` تنظیم کنید تا اسکریپت فایل محلی را با همان مقادیر بسازد. نمونهٔ فایل را بدون رمزهای شخصی در مخزن نگه دارید.

**تغییر رمز در `.env.dev`، رمز حساب موجود در دیتابیس را عوض نمی‌کند.** ساخت حساب‌ها تکرارپذیر است و رمز حساب‌های موجود حفظ می‌شود. همین موضوع برای حساب اولیهٔ pgAdmin و volume موجود آن صدق می‌کند. رمز حساب موجود را از تنظیمات خود برنامه یا ابزار مدیریتی مربوط تغییر دهید. برای حل مشکل ورود، داده‌ها یا volumeها را حذف نکنید.

## محیط توسعه چگونه اجرا می‌شود؟

فایل `docker-compose-dev.yml` سرویس‌های زیر را تعریف می‌کند. نام پروژه با پیکربندی workstation برابر `company-crm-local` و بدون آن برابر `plane-dev` است:

| سرویس         | وظیفه                                                                               |
| ------------- | ----------------------------------------------------------------------------------- |
| `frontend`    | سرورهای توسعهٔ Web، Admin، Space و Live و بسته‌های مشترک                            |
| `api`         | Django با بارگذاری مجدد تغییرات Python                                              |
| `migrator`    | اجرای migration، ایجاد حساب‌ها و فضای کاری اولیه، تنظیم نمونه و ساخت bucket فایل‌ها |
| `worker`      | پردازش کارهای پس‌زمینه با Celery                                                    |
| `beat-worker` | زمان‌بندی کارهای دوره‌ای Celery                                                     |
| `plane-db`    | PostgreSQL                                                                          |
| `plane-redis` | Valkey، سازگار با Redis                                                             |
| `plane-mq`    | RabbitMQ                                                                            |
| `plane-minio` | ذخیره‌سازی فایل‌ها                                                                  |
| `pgadmin`     | مدیریت PostgreSQL از طریق مرورگر                                                    |

API پس از پایان موفق migration اجرا می‌شود و فرانت‌اند منتظر سلامت API می‌ماند. سلامت فرانت‌اند علاوه بر صفحات و مسیر سلامت Live، پاسخ JSON مسیر `/api/instances/` را هم بررسی می‌کند. هر دو اسکریپت پیش از اعلام `Ready` منتظر سلامت سرویس‌ها می‌مانند؛ نسخهٔ PowerShell همین مسیر را از میزبان نیز کنترل می‌کند.

وضعیت `Exited (0)` برای `migrator` طبیعی است؛ کار آماده‌سازی آن تمام شده است. Workerها healthcheck مجزا ندارند و وضعیت `Up` به‌تنهایی تضمین اجرای یک کار پس‌زمینه نیست؛ برای بررسی آن‌ها لاگ را ببینید.

آدرس‌های تکمیلی:

| سرویس                              | آدرس                                 |
| ---------------------------------- | ------------------------------------ |
| API                                | http://localhost:8000                |
| اطلاعات وضعیت نمونه از مسیر مرورگر | http://localhost:3000/api/instances/ |
| صفحات عمومی Space                  | http://localhost:3002/spaces/        |
| سرویس Live برای ارتباط بلادرنگ     | http://localhost:3100/live           |
| API ذخیره‌سازی MinIO               | http://localhost:9000                |

آدرس Live یک صفحهٔ ورود عمومی نیست. فایل‌های `docker-compose-local.yml` و `docker-compose-test.yml` کاربرد جداگانه دارند؛ برای محیط کامل توضیح‌داده‌شده در این راهنما از `docker-compose-dev.yml` استفاده کنید.

## تغییر کد و ساخت مجدد

روی لینوکس یا macOS:

```bash
# همگام‌سازی سورس در زمان توسعه
bash setup.sh --docker --watch

# بازسازی ایمیج‌ها پس از تغییر وابستگی‌ها یا Dockerfile
bash setup.sh --docker --build
```

روی ویندوز:

```powershell
# اجرای توسعه همراه با همگام‌سازی تغییرات فرانت‌اند
.\setup-dev.ps1 -Watch

# بازسازی ایمیج‌ها پس از تغییر وابستگی‌ها یا Dockerfile
# ابتدا watch قبلی را با Ctrl+C متوقف کنید
.\setup-dev.ps1 -Build -Watch
```

اسکریپت در حالت عادی ایمیج‌های موجود را دوباره build نمی‌کند؛ اگر ایمیج لازم موجود نباشد Compose آن را می‌سازد. گزینهٔ `-Build` در ویندوز یا `--build` در لینوکس و macOS بازسازی را صریحاً درخواست می‌کند.

سورس `apps/api` مستقیماً به کانتینر متصل است و Django تغییرات را دریافت می‌کند. تغییرات فرانت‌اند در `apps/web`، `apps/admin`، `apps/space`، `apps/live` و `packages` هنگام فعال بودن watch همگام می‌شوند. وابستگی‌های `node_modules` ویندوز وارد کانتینر نمی‌شوند. تغییر فایل‌های وابستگی داخل زیرپروژه‌ها نیازمند اجرای `-Build` است.

اگر با `-NoWatch` اجرا کنید یا ترمینال watch را ببندید، تغییرات جدید سورس فرانت‌اند خودکار وارد کانتینر نمی‌شوند؛ برای دریافت آن‌ها دوباره `.\setup-dev.ps1` را اجرا کنید. ساخت با `pnpm` روی ویندوز، فایل‌های داخل کانتینر را به‌روز نمی‌کند. برای اعمال تغییر کد taskهای Celery، workerها را restart کنید:

```powershell
docker compose --env-file .env.dev -f docker-compose-dev.yml -f docker-compose-workstation.yml restart worker beat-worker
```

برای اعمال migration جدید در زمان توسعه:

```powershell
docker compose --env-file .env.dev -f docker-compose-dev.yml -f docker-compose-workstation.yml exec api python manage.py migrate
```

## اجرای دوباره و خطای قفل watch

برای هر پروژه تنها **یک** watch لازم است. اسکریپت PowerShell و نسخهٔ Bash روی لینوکس (با ابزار استاندارد `flock`) از شروع هم‌زمان چند اجرا جلوگیری می‌کنند. اگر watch قبلی فعال باشد، اجرای دوباره پیام می‌دهد و بدون راه‌اندازی مجدد سرویس‌ها برمی‌گردد. روی macOS پیش از اجرای دوباره، watch قبلی را متوقف کنید.

اگر watch را قبلاً مستقیماً با Docker Compose یا نسخهٔ قدیمی اسکریپت اجرا کرده باشید، ممکن است این پیام را ببینید:

```text
cannot take exclusive lock for project "company-crm-local": process with PID ... is still running
```

در ترمینال watch قبلی `Ctrl+C` بزنید و سپس اسکریپت جدید را اجرا کنید. اگر ترمینال قبلی در دسترس نیست، در Task Manager شمارهٔ PID و خط فرمان پردازش را بررسی کنید و فقط همان پردازش watch مربوط به این پروژه را متوقف کنید. متوقف کردن Docker Desktop، حذف دیتابیس یا پاک کردن volume راه‌حل این قفل نیست.

اسکریپت watch را با `--no-up --prune=false` اجرا می‌کند تا سرویس‌هایی که همین حالا آماده شده‌اند دوباره ساخته و راه‌اندازی نشوند. توقف watch با `Ctrl+C` همگام‌سازی سورس را قطع می‌کند؛ کانتینرها همچنان روشن می‌مانند.

## عیب‌یابی پیام «Plane didn't start up correctly»

این پیام نشان می‌دهد رابط کاربری نتوانسته اطلاعات نمونه را از API بگیرد؛ لزوماً به‌معنای خراب بودن دیتابیس نیست. هنگام build یا restart ممکن است API یا سرور توسعه هنوز آماده نباشد.

ابتدا منتظر پیام `Ready` بمانید. اگر تب از زمان راه‌اندازی قبلی باز مانده، صفحه را با `Ctrl+Shift+R` تازه کنید. صفحهٔ خطا دکمهٔ **Retry connection** هم دارد تا پس از بازگشت API دوباره اتصال را امتحان کنید.

```powershell
# وضعیت همهٔ سرویس‌ها، از جمله migrator
docker compose --env-file .env.dev -f docker-compose-dev.yml -f docker-compose-workstation.yml ps -a

# پاسخ مورد انتظار: JSON شامل instance و config
Invoke-RestMethod http://localhost:3000/api/instances/

# خطاهای راه‌اندازی و اتصال
docker compose --env-file .env.dev -f docker-compose-dev.yml -f docker-compose-workstation.yml logs --tail 100 migrator api frontend

# دنبال کردن لاگ زنده
docker compose --env-file .env.dev -f docker-compose-dev.yml -f docker-compose-workstation.yml logs -f api frontend

# بررسی کارهای پس‌زمینه
docker compose --env-file .env.dev -f docker-compose-dev.yml -f docker-compose-workstation.yml logs --tail 100 worker beat-worker
```

اگر API مستقیم روی پورت `8000` پاسخ دارد ولی مسیر API روی پورت `3000` خطا می‌دهد، لاگ `frontend` و تنظیمات proxy را بررسی کنید. اگر پس از جابه‌جایی پوشهٔ پروژه یا تغییر Dockerfile و وابستگی‌ها مشکل دارید، watch را متوقف کرده و `.\setup-dev.ps1 -Build -Watch` را از مسیر جدید اجرا کنید.

خطای دانلود ایمیج یا بسته‌ها را از لاگ build بررسی کنید و پس از برقراری اتصال، همان دستور را دوباره اجرا کنید؛ مراحل موفق build از cache استفاده می‌کنند. برای پورت اشغال‌شده، برنامه یا کانتینر صاحب همان پورت را شناسایی کنید.

## توقف، اجرای مجدد و حفظ داده‌ها

ابتدا در ترمینال watch کلیدهای `Ctrl+C` را بزنید. سپس:

```powershell
# توقف سرویس‌ها و نگه‌داشتن کانتینرها و داده‌ها
docker compose --env-file .env.dev -f docker-compose-dev.yml -f docker-compose-workstation.yml stop

# حذف کانتینرها و شبکهٔ همین پروژه، با حفظ داده‌های volume
docker compose --env-file .env.dev -f docker-compose-dev.yml -f docker-compose-workstation.yml down

# اجرای مجدد
.\setup-dev.ps1 -Watch
```

فرمان‌های `docker compose` بالا روی لینوکس و macOS نیز یکسان‌اند؛ برای اجرای مجدد در پس‌زمینه از `bash setup.sh --docker` استفاده کنید. برای انتقال به سیستم جدید، سورس پروژه را کپی یا clone کنید و همین فرمان را اجرا کنید. این کار یک نصب تازه می‌سازد؛ انتقال اطلاعات قبلی نیازمند انتقال دیتابیس و فایل‌های volumeها و حفظ `.env.dev` است.

دیتابیس، فایل‌های بارگذاری‌شده، تنظیمات pgAdmin و داده‌های سرویس‌های زیرساخت در Volumeهای نام‌دار پروژهٔ انتخاب‌شده باقی می‌مانند. گزینهٔ `down -v` این داده‌ها را حذف می‌کند؛ برای توقف عادی از آن استفاده نکنید. فایل `.env.dev` را نیز نگه دارید.

## فایل‌های مرتبط و مجوز

- [پیکربندی کامل Docker توسعه](./docker-compose-dev.yml)
- [اسکریپت اجرای ویندوز](./setup-dev.ps1)
- [اسکریپت اجرای لینوکس و macOS](./setup-dev.sh)
- [نمونهٔ متغیرهای محیطی](./.env.dev.example)
- [Dockerfile فرانت‌اند توسعه](./docker/dev/Dockerfile.frontend)
- [ساخت حساب‌های توسعه](./apps/api/plane/db/management/commands/bootstrap_dev.py)
- [راهنمای مشارکت](./CONTRIBUTING.md)

Plane متعلق به Plane Software, Inc. و مشارکت‌کنندگان آن است. کد پروژه تحت مجوز [AGPL-3.0](./LICENSE) ارائه شده است؛ جزئیات حقوقی در فایل مجوز قرار دارد.

## بازوی بله

[راهنمای نصب و اتصال بازوی بله](docs/integrations/bale/setup.md) روش توسعه با API ساختگی، اتصال به بازوی سازمان و راه‌اندازی در شبکهٔ خصوصی را توضیح می‌دهد.
