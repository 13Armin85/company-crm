# موتور مشترک جداول CRM — گزارش پیاده‌سازی و اندازه‌گیری ۲۴ دسامبر ۲۰۲۶

## نتیجه و دامنه

هستهٔ مشترک `DataGrid<T>` در `@plane/ui` پیاده‌سازی شد و دو مسیر موجود `MainTableGrid` و `SchemaDataGrid` به آن متصل شدند. مسیر پرترافیک کارها اکنون مستقیماً داده و توصیف ستون دریافت می‌کند. مسیر سازگاری برای مصرف‌کنندگان قدیمی حفظ شده است. این تغییر شامل همهٔ کارها، کارهای من، تیکت‌ها و کارهای اداری، کارهای پروژه، پروژه‌ها، اعضا/کاربران، ساختار سازمانی و جدول‌های سفارشیِ استفاده‌کننده از این دو موتور است. جدول‌های کوچک نمایشی، ویرایشگر متن و داشبوردهای نامرتبط بازنویسی نشده‌اند.

در سناریوی ۱۰۰ ردیف و ۱۰۰ ستون، میانهٔ زمان اولین ردیف پس از دریافت داده از **۱۴۶۶٫۲ به ۷۷٫۹ میلی‌ثانیه** رسید؛ سلول‌های اولیه از **۱۰٬۰۰۰ به ۱۴۰** و عناصر DOM از **۳۲٬۰۴۴ به ۶۹۴** کاهش یافتند. این اعداد زمان بارگذاری کل سامانه یا شبکه نیستند. رندر یک جدول کوچک در اولین سناریوی سرد سریع‌تر نشده است؛ جزئیات تمام سناریوها و محدودیت اسکرول در ادامه آمده است.

دادهٔ اصلی، گردش کار، مجوزها، فیلدهای پاسخ، قرارداد خروجی و منطق زمان کاری تغییر نکرده‌اند. دادهٔ مصنوعی فقط در تست و Storybook وجود دارد. هیچ migration یا ایندکس جدیدی به انتشار اضافه نشده است.

## ۱. مشکلات معماری قبلی

- `MainTableGrid` تمام سلول‌های صفحه را می‌ساخت؛ صفحهٔ ۱۰۰×۱۰۰ شامل ده‌هزار سلول بود.
- مسیر کارها ابتدا JSX همهٔ سلول‌ها را تولید و سپس در `SurfaceTable` آن را برای استخراج متن و سلول پیمایش می‌کرد.
- `SchemaDataGrid` مجازی‌سازی مستقل ردیف داشت؛ ستون‌های عریض همچنان کامل ساخته می‌شدند.
- ویرایشگر وضعیت و hookهای مرتبط برای ردیف‌های متعدد آماده می‌شدند؛ انتخاب گزینه‌ها به تعامل واقعی محدود نبود.
- ساخت متن فیلتر، مرتب‌سازی فارسی و ساخت serializer اطلاعات افراد تکرار می‌شد.
- به‌روزرسانی خوش‌بینانهٔ قبلی بعضی cacheهای دارای envelope صفحه را پوشش نمی‌داد؛ rollback کلی می‌توانست تغییر هم‌زمان دیگری را برگرداند.
- شمارنده‌ها در تب پنهان هم tick می‌کردند و بخشی از محاسبات تاریخ تکراری بود.

مسیرهای ذکرشده در دستور کار، صفحات و APIها و گزارش `work-table-performance-20261219.fa.md` بررسی شدند. معادل فعلی سرویس reference labels، فایل `table_reference_labels.py` است.

## ۲. معماری و فناوری

هسته در `packages/ui/src/tables/data-grid/` مستقل از قوانین CRM است:

- React 19 و TypeScript strict؛ TanStack Table **8.21.3** برای ستون‌ها و row model؛ TanStack Virtual **3.13.12** برای پنجرهٔ ردیف و ستون؛ React Query موجود برای دادهٔ جدول.
- `DataGridColumn<T>` و `ColumnDef<T>`، state کنترل‌شده، visibility/order/sizing/pinning، sorting/filtering/grouping/expanded و handlerهای selection/pagination قابل اتصال‌اند. حالت پیش‌فرض manual است تا دادهٔ صفحه‌بندی‌شدهٔ سرور دوباره پردازش نشود. client sorting اختیاری تست شده است.
- شناسهٔ واقعی رکورد کلید ردیف است. ردیف‌ها overscan برابر ۴ و ستون‌ها برابر ۲ دارند. virtualizer ردیف برای بیش از ۲۰ رکورد و ستون برای بیش از ۱۲ ستون فعال است.
- ستون‌های pin و سلول دارای focus در پنجره باقی می‌مانند؛ فاصله‌های بین بازه‌ها عرض و ارتفاع واقعی را حفظ می‌کنند. ردیف‌های گروه بسته mount نمی‌شوند. ارتفاع متغیر اندازه‌گیری می‌شود.
- جدول semantic HTML با header، تعداد ردیف/ستون و index دسترس‌پذیر حفظ شده است. RTL، انتخاب با checkbox، بازکردن با کیبورد و resize با کیبورد حفظ شده‌اند.
- `MainTableGrid` و `SchemaDataGrid` فقط adapter ظاهر و امکانات فعلی‌اند؛ موتور مجازی‌سازی تکراری ندارند. ذخیرهٔ layout با همان کلیدها و قرارداد قبلی ادامه دارد.

در مسیر جدید `WorkTable`، ردیف خام، accessor متن و renderer سلول مستقیماً به `SurfaceTable` می‌رود. adapter قدیمی برای سایر مصرف‌کنندگان فقط یک بار Map ردیف/سلول می‌سازد. renderer وضعیت ابتدا یک trigger سبک است؛ editor کامل فقط هنگام کلیک mount و پس از ذخیره/بستن unmount می‌شود. مجوز و قفل فیلد همچنان بررسی می‌شوند.

متن سلول با WeakMap مربوط به همان آبجکت ردیف cache می‌شود؛ `Intl.Collator` و formatter مشترک‌اند. `cellVersion` و `renderVersion` تغییر واقعی داده و زمینهٔ نمایش را از تغییر غیرمرتبط جدا می‌کنند. drag و resize ظاهر فعلی را نگه می‌دارند؛ resize با یک CSS variable در هر فریم انجام و در پایان ذخیره می‌شود. listenerهای pointer هنگام پایان یا unmount پاک می‌شوند.

## ۳. دریافت داده، cache و عملیات

تغییر cache فقط در hookهای جدول است؛ QueryClient عمومی و middleware تغییر نکرده‌اند.

- کلید صفحه شامل منبع، workspace، تمام جست‌وجو/فیلترها، صفحه، اندازهٔ صفحه، شناسهٔ کاربر و اثرانگشت مجوز/نقش است.
- دادهٔ قبلی فقط برای همان scope و فیلتر می‌تواند placeholder باشد. cacheهای جدولِ حساب/workspace/مجوز قبلی لغو و حذف می‌شوند؛ cache فرم‌ها تغییر نکرده است.
- `staleTime=5s` و `gcTime=60s` فقط برای صفحات جدول؛ retry و refetch روی focus غیرفعال؛ polling در تب پنهان متوقف است.
- حداکثر یک صفحهٔ بعد، پس از ۲۵۰ms و آرام‌شدن صفحهٔ فعلی prefetch می‌شود. برای تب پنهان، save-data، شبکهٔ 2g، آخرین صفحه و درخواست counts انجام نمی‌شود. fetch و prefetch منسوخ لغو می‌شوند؛ صفحه‌ای که observer فعال گرفته است لغو نمی‌شود.
- debounce جست‌وجوی صفحات حفظ شده؛ انتخاب‌های فیلتر فقط با بازکردن منو ساخته/دریافت می‌شوند.
- valueهای داینامیک علاوه بر batch ردیف، در batchهای حداکثر ۸۰ ستون دریافت و به‌صورت تجمعی ادغام می‌شوند.
- تغییر وضعیت و مسئول، هم آرایهٔ قدیمی و هم envelope صفحه را به‌روزرسانی می‌کنند. rollback تنها projection همان ردیف را برمی‌گرداند و تغییر تازه‌تر یا سایر ردیف‌ها را خراب نمی‌کند. پاسخ نهایی از refetch معتبر سرور می‌آید.
- وضعیت‌های پروژه اگر در DTO همان صفحه موجود باشند درخواست GET تکراری ندارند؛ اعتبارسنجی PATCH سرور همچنان اجرا می‌شود. invalidationهای وابسته به گردش کار، اعلان و سایر امکانات حفظ شده‌اند.

شمارندهٔ مهلت یک interval مشترک دارد؛ در تب پنهان متوقف و پس از بازگشت همگام می‌شود. برای زمان‌سنج متوقف subscription ایجاد نمی‌شود. parse تاریخ‌ها و آماده‌سازی بازه‌های کاری memo شده‌اند؛ محاسبهٔ ساعت کاری و مرخصی تغییر نکرده است.

## ۴. بهینه‌سازی API بر پایهٔ profiling

پروفایل serializer صفحهٔ ۱۰۰ردیفی نشان داد `get_assignee_details` و ساخت تکراری `UserLiteSerializer.get_fields` بخش عمدهٔ CPU را مصرف می‌کردند. `TablePeople` اکنون فقط در همان درخواست، خروجی دقیق serializer فرد را reuse می‌کند. serializerهای اختصاصی جدول زیرکلاس serializer فعلی‌اند؛ serializerهای CRUD تغییر نکرده‌اند. ترتیب، تعداد، تمام کلیدها و تمام مقادیر خروجی با نسخهٔ قبلی مقایسه شده‌اند.

| سنجهٔ پروفایل ۱۰۰ ردیف                  |       قبل |      بعد |
| --------------------------------------- | --------: | -------: |
| کل فراخوانی serialization، شامل queryها |  983.25ms | 371.04ms |
| query همان قطعه                         |         6 |        6 |
| زمان تجمعی اطلاعات مسئولان              | 581.239ms |  4.924ms |
| دفعات ساخت fields serializer            |       103 |        2 |
| زمان تجمعی ساخت fields                  | 529.425ms |   8.95ms |

این عدد تک‌پروفایل است، percentile سرویس نیست. API کامل به SQL، ACL، deadline و سایر سرویس‌ها نیز وابسته است.

طرح اجرای صفحه با `EXPLAIN ANALYZE BUFFERS` در دیتابیس موقت بررسی شد. ایندکس partial ترتیب workspace/created_at/id روی ۱۰۰هزار رکورد آزمایش شد اما optimizer آن را در مسیر واقعی صفحه استفاده نکرد؛ بنابراین **به محصول اضافه نشد**. قیدها یا کنترل دسترسی برای سرعت غیرفعال نشدند. شمار queryها با بزرگ‌شدن صفحه ثابت می‌ماند؛ عدد کامل درخواست با نقش/مسیر متفاوت است و در JSON ثبت شده است.

## ۵. بنچمارک مرورگر قبل و بعد

Baseline پیش از تغییر از `9420a4b` گرفته شد. هر دو bundle تولیدی با داده، CSS، viewport برابر ۱۲۸۰×۹۵۰ و Edge headless یکسان اجرا شدند؛ سه نمونهٔ navigation برای هر اندازه و ۶۰ فریم scroll. اجرای نهایی به‌صورت متوالی پس از پایان buildها و تست‌های دیتابیس بود. زمان از آماده‌شدن دادهٔ fixture تا اولین ردیف است. داده‌ها فقط آزمایشی‌اند.

| ردیف×ستون | اولین ردیف قبل، ms | بعد، ms | سلول اولیه قبل → بعد | P95 فریم پرشی قبل → بعد، ms |
| --------- | -----------------: | ------: | -------------------: | --------------------------: |
| 25×10     |               60.1 |   123.6 |            250 → 140 |                     32 → 32 |
| 25×20     |              103.2 |    67.9 |            500 → 140 |                     32 → 48 |
| 25×50     |              310.1 |    75.5 |           1250 → 140 |                   32 → 32.1 |
| 25×100    |              523.2 |    79.5 |           2500 → 140 |                   32.1 → 62 |
| 50×10     |                131 |    72.7 |            500 → 140 |                   32.1 → 32 |
| 50×20     |              229.5 |    79.6 |           1000 → 140 |                 32.1 → 32.1 |
| 50×50     |              567.8 |    75.6 |           2500 → 140 |                   32 → 32.2 |
| 50×100    |             1206.2 |    79.4 |           5000 → 140 |                     32 → 63 |
| 100×10    |              142.5 |   108.4 |           1000 → 140 |                   31.8 → 32 |
| 100×20    |              247.9 |      77 |           2000 → 140 |                 32.2 → 32.2 |
| 100×50    |              621.9 |    81.7 |           5000 → 140 |                   32 → 61.9 |
| 100×100   |             1466.2 |    77.9 |          10000 → 140 |                 32.1 → 78.2 |

در ۱۰۰×۱۰۰، DOM حدود **۹۷٫۸٪** و سلول اولیه **۹۸٫۶٪** کمتر است. در انتهای اسکرول نیز فقط حدود ۲۲۱ سلول mount بود و ردیف ۹۹ واقعاً قابل دسترسی بود. شمارندهٔ text accessor در نمایش اولیهٔ این سناریو از ۱۰هزار به صفر رسید؛ متن فقط هنگام نیاز فیلتر/مرتب‌سازی خوانده می‌شود.

با React production profiling build، میانهٔ مجموع commitهای mount از **423.6 به 47.5ms** و ویرایش یک ردیف از **106.6 به 7.8ms** رسید؛ شمار سلول‌های دوباره‌رندرشده از **۱۰هزار به ۱۰** کاهش یافت. در این پروفایل مقایسهٔ مستقل، نسخهٔ قدیمی MainTableGrid با UI مشترک فعلی استفاده شد؛ baseline معمولی بالا bundle واقعی پیش از تغییر است. این دو نوع زمان با هم جمع نمی‌شوند.

در سناریوی ۱۰۰×۱۰۰، میانهٔ blocking task اولیه از **2655 به 27ms** کاهش یافت. نمونه‌های heap و long task در JSON موجودند؛ GC و زمان عمر tab روی آن‌ها اثر دارند و اثبات نبود memory leak نیستند.

## ۶. بار و اندازهٔ دیتابیس

آزمون opt-in روی PostgreSQL موقت، چهار نقش، دو نمای all/mine، صفحه‌های ۲۵/۵۰/۱۰۰، دیتابیس‌های ۱k/۱۰k/۵۰k/۱۰۰k و هم‌زمانی‌های ۱۰/۲۵/۵۰/۱۰۰ اجرا شد. digest تمام پاسخ، ترتیب و count قبل/بعد یکسان بود و error rate بار صفر بود. روش درون‌پردازشی Django با ThreadPoolExecutor است؛ HTTP production یا ظرفیت واقعی چند worker را شبیه‌سازی نمی‌کند.

| تعداد رکورد |          صفحه |     میانهٔ نمونه‌های warm قبل |                         بعد |
| ----------- | ------------: | ----------------------------: | --------------------------: |
| 1,000       | 25 / 50 / 100 |   621.92 / 811.32 / 1066.74ms |  580.34 / 615.83 / 690.24ms |
| 10,000      | 25 / 50 / 100 |   817.07 / 994.95 / 1323.42ms |  628.66 / 660.17 / 777.21ms |
| 50,000      | 25 / 50 / 100 | 1050.13 / 1331.38 / 1745.48ms | 956.87 / 964.30 / 1023.70ms |
| 100,000     | 25 / 50 / 100 | 1537.24 / 1650.68 / 1905.79ms | 1057.59 / 863.32 / 828.73ms |

| رکورد، هم‌زمانی ۱۰ |   P95 قبل |   P95 بعد | throughput قبل → بعد |
| ------------------ | --------: | --------: | -------------------: |
| 1,000              | 3272.80ms | 2148.67ms |    2.97 → 3.70 req/s |
| 10,000             | 3465.08ms | 3207.28ms |    2.78 → 2.66 req/s |
| 50,000             | 4823.69ms | 3310.71ms |    1.96 → 2.85 req/s |
| 100,000            | 5173.83ms | 3682.77ms |    1.78 → 2.60 req/s |

نتایج کامل P50/P95/P99، query count، زمان SQL، بایت پاسخ، CPUseconds و RSS پردازش آزمون، و طرح اجرا در [JSON بنچمارک](benchmarks/crm-grid-20261224.json) آمده است. CPU/RSS مربوط به پردازش Python آزمون است و مصرف PostgreSQL یا کل سرور نیست. نمونهٔ warm هر ترکیب یک مشاهده است و برای ادعای SLA کافی نیست.

## ۷. تست‌ها و build

- مجموعهٔ گستردهٔ مرتبط frontend: **۷۳ فایل، ۳۴۴۳ تست موفق**. پس از تغییرات پایانی، **۶ فایل، ۶۹ تست هدفمند موفق**؛ این ۶۹ عدد به ۳۴۴۳ اضافه نمی‌شود چون هم‌پوشانی دارد.
- قراردادهای table/filter/export/reference/project membership/paging: **۹۲ تست موفق در اجرای بخش‌بندی‌شده**. دو انتظار قدیمیِ عبور مدیر از عضویت پروژه با قانون فعلی اصلاح شدند؛ ابتدا بدون عضویت خروجی خالی/جزئیات 404 و سپس با عضویت دسترسی مجاز تست می‌شود. کد مجوزها عوض نشده است.
- DTO، ثابت‌ماندن query budget و قرارداد optimization: **۲۰ تست موفق**؛ آزمون فشار نهایی و بررسی ایندکس هرکدام **۱ تست موفق**.
- مرورگر واقعی برای هر دو adapter: مجازی‌سازی واقعی دو محور، رسیدن به آخرین ردیف، انتخاب پس از اسکرول، pin و alignment، focus، resize با pointer/کیبورد، reload عرض ذخیره‌شده، drag ستون، visibility، density، collapse، خروجی کامل CSV، RTL، theme روشن/تیره و عرض‌های ۱۲۸۰/۷۶۰/۳۹۰/۳۲۰ موفق بود.
- مرورگر cache: warm next page، نبود درخواست تکراری، abort درخواست و prefetch منسوخ، عدم نمایش فیلتر قبلی، optimistic envelope/rollback، تغییر حساب، لغو مجوز و logout موفق بود. نمونهٔ warm page برابر ۱۹ms بود؛ تکرار بعدی ۶ms ثبت شد.
- مرورگر وضعیت: تمام وضعیت‌های پیکربندی‌شدهٔ تیکت پروژه‌ای و مستقل، جست‌وجوی منو، keyboard focus، ذخیره، نبود editor پیش از تعامل و نبود GET اضافهٔ states و حذف editor با لغو مجوز موفق بود.
- build بستهٔ UI، strict types وب، Lint فایل‌های تغییرکرده با **صفر warning/error** و production build وب موفق بود. warningهای قبلی tooling مانند نوع module فایل postcss، توصیهٔ vite-tsconfig-paths و اندازهٔ chunkهای موجودِ بیش از500kB مربوط به این تغییر نیستند و build را متوقف نمی‌کنند.

سناریوهای مرورگر و fixtureهای آزمایشی در [scripts/benchmarks/crm-grid](../scripts/benchmarks/crm-grid/README.md) نگهداری شده‌اند؛ راه اجرای مجدد آن‌ها و تست بار در همان فایل آمده است. Storybook هسته نیز سناریوی عریض/کوچک RTL دارد.

## ۸. محدودیت‌های باقی‌مانده

1. هدف نزدیک 60FPS در آزمون پرش سریع هم‌زمان دو محور محقق نشد. در ۱۰۰×۱۰۰، P95 فریم قبل 32.1ms و بعد 78.2ms بود؛ ساخت/اندازه‌گیری پنجره‌های تازه و layout جدول native زیر headless هزینه دارد. نسخهٔ قبلی پس از mount همهٔ سلول‌ها، هنگام scroll هزینهٔ ساخت پنجره نداشت. کاهش چشمگیر mount اولیه به معنی بهبود تمام سنجه‌ها نیست.
2. هدف اولیهٔ زیر 100ms در ۱۰ مورد از ۱۲ اندازه محقق شد، اما ۲۵×۱۰ حدود123.6ms و ۱۰۰×۱۰ حدود108.4ms بودند. هزینهٔ راه‌اندازی هسته برای جدول کوچک می‌تواند از صرفه‌جویی آن بیشتر باشد؛ آستانه‌های فعال‌سازی ساده برای محدودکردن این هزینه وجود دارند.
3. P95 API کمتر از500ms در آزمون بار محقق نشد. SQL visibility/count/sort و صف‌بندی تک‌پردازشی/GIL در driver محلی باقی است؛ در ۱۰۰هزار رکورد و هم‌زمانی۱۰۰، P95 بعد حدود32.17s بود. این نتیجه مجوز ادعای ظرفیت production یا کوتاه‌کردن کنترل دسترسی نیست. optimization بعدی نیازمند پروفایل نمایندهٔ production و بررسی query plan مؤثر است.
4. کش کوتاه‌عمر جدول و WeakMap مانع نگهداری عمدی بی‌حد صفحه‌ها هستند، ولی memory soak طولانی یا اثبات نبود leak انجام نشده است. اعداد heap تخمینی‌اند.
5. خروجی سروری کارها و جدول‌های سفارشی همان دامنهٔ مجاز کامل را می‌گیرد. مسیر **CSV محلی قدیمیِ یک صفحه** برای حفظ labelهای نمایشی و قابلیت‌های قبلی، موقتاً همان صفحهٔ کامل مجاز را materialize می‌کند و سپس در `finally` به virtual برمی‌گردد؛ export این مسیر استثنای عمدی مجازی‌سازی است و به viewport محدود نیست. صفحات بسیار عریض در این عمل موقتاً هزینهٔ بیشتری دارند. قابلیت Excel جدیدی اختراع نشده است.
6. همهٔ تعاملات CRUD واقعی روی رکوردهای شرکت در تست مرورگر اجرا نشده‌اند؛ تست‌های تغییر وضعیت و rollback دادهٔ آزمایشی دارند. بررسی زندهٔ انتشار فقط خواندنی است. هیچ تست فشار روی اصلی اجرا نشده است.

## ۹. فایل‌های اضافه‌شده و تغییریافته

### افزوده‌شده

- `apps/api/plane/app/services/work_table_dto.py`
- `apps/api/plane/tests/contract/app/test_grid_index_candidate.py`
- `apps/api/plane/tests/contract/app/test_table_dto_profile.py`
- `apps/web/app/crm/table-cache.test.tsx`
- `apps/web/app/crm/table-cache.ts`
- `docs/benchmarks/crm-grid-20261224.json`
- `docs/unified-crm-grid-performance-20261224.fa.md`
- `packages/ui/src/tables/data-grid/data-grid.stories.tsx`
- `packages/ui/src/tables/data-grid/data-grid.tsx`
- `packages/ui/src/tables/data-grid/grid-model.ts`
- `packages/ui/src/tables/data-grid/use-grid-window.ts`
- `scripts/benchmarks/crm-grid/README.md`
- `scripts/benchmarks/crm-grid/build.mjs`
- `scripts/benchmarks/crm-grid/grid-correctness-browser.cjs`
- `scripts/benchmarks/crm-grid/grid-performance-browser.cjs`
- `scripts/benchmarks/crm-grid/grid-performance-fixture.tsx`
- `scripts/benchmarks/crm-grid/table-cache-browser-fixture.tsx`
- `scripts/benchmarks/crm-grid/table-cache-browser.cjs`
- `scripts/benchmarks/crm-grid/tsconfig.json`
- `scripts/benchmarks/crm-grid/work-status-browser-fixture.tsx`
- `scripts/benchmarks/crm-grid/work-status-browser.cjs`

### تغییریافته

- `.gitignore`
- `apps/api/plane/app/services/work_table_serialization.py`
- `apps/api/plane/tests/contract/app/test_crm_table_paging.py`
- `apps/api/plane/tests/contract/app/test_unified_work_tables.py`
- `apps/api/plane/tests/contract/app/test_work_table_load.py`
- `apps/web/app/crm/api/issues.ts`
- `apps/web/app/crm/engine/main-table-grid.tsx`
- `apps/web/app/crm/engine/surface-data.ts`
- `apps/web/app/crm/engine/surface.test.tsx`
- `apps/web/app/crm/engine/surface.tsx`
- `apps/web/app/crm/engine/table-column-filter.tsx`
- `apps/web/app/crm/engine/table-values.test.tsx`
- `apps/web/app/crm/engine/table-values.ts`
- `apps/web/app/crm/engine/views.test.tsx`
- `apps/web/app/crm/engine/work-table-status.test.tsx`
- `apps/web/app/crm/engine/work-table.tsx`
- `apps/web/app/crm/pages/issues.tsx`
- `apps/web/app/crm/table-query.ts`
- `apps/web/app/crm/task-pages.test.tsx`
- `apps/web/app/crm/ticket/countdown.tsx`
- `apps/web/styles/work-list.css`
- `packages/ui/package.json`
- `packages/ui/src/index.ts`
- `packages/ui/src/tables/schema-data-grid.tsx`
- `packages/ui/src/tables/table-scroll.tsx`
- `pnpm-lock.yaml`

## ۱۰. انتشار و بازگشت

هدف این انتشار، پورت اصلی `http://192.168.10.20` و تست `http://192.168.10.20:2026` است. این بسته شامل تغییرات همین نسخه و تغییرات قبلیِ commit‌شدهٔ پروژه است؛ دو محیط از همان سورس ساخته می‌شوند. تنظیمات مستقل هر محیط، دیتابیس و proxy حفظ می‌شوند. همگام‌سازی داده یا سرویس زمان‌بندی‌شدهٔ جدیدی ایجاد نمی‌شود.

قبل از فعال‌سازی، dump هر دو دیتابیس، image IDهای قبلی و فایل تنظیم سرویس‌ها در `/home/plane/crm-unified-grid-20261224` با دسترسی محدود نگهداری شده‌اند. candidateها جداگانه ساخته و با تراکنش READ ONLY بررسی می‌شوند: تطبیق manifest سورس، نبود migration معوق، DTO افراد بدون تغییر، مرز عضویت پروژه، پاسخ all/mine تمام اعضای فعال، فیلتر نوع/شمارش/گزینه‌ها و `private, no-store`.

فعال‌سازی ابتدا تست و سپس اصلی فقط سرویس‌های api/web/worker/beat را جایگزین می‌کند. پس از فعال‌سازی، revision و image، Django check، همان قراردادهای خواندنی، hash صفحه و سرویس عمومی بررسی می‌شوند. marker موفقیت محیط و marker نهایی در پوشهٔ انتشار ذخیره می‌شود. snapshot سرویس‌های دیگر و hash تنظیم staging برای جلوگیری از تغییر نامرتبط مقایسه می‌شود. نتیجهٔ واقعی انتشار در پیام تحویل ثبت خواهد شد.

**Rollback:** در صورت شکستِ فعال‌سازی، script همان محیط را خودکار با فایل تنظیم و image قبلی بالا می‌آورد. برای بازگشت دستی، قفل `/home/plane/.crm-release.lock` را بگیرید؛ ابتدا api/worker/beat محیط را متوقف کنید، فایل `test.before.json` را به `/home/plane/company-crm-test-20261208/compose.yml` یا `production.before.yml` را به override موجود در `/home/plane/company-crm-releases/release-20261130/` برگردانید، سپس با همان compose و `--no-build --no-deps --wait` سرویس‌های api/worker/beat/web را بالا بیاورید و health/HTTP را کنترل کنید. imageهای پایه با برچسب `unified-grid-baseline-{environment}-20261224` هم حفظ شده‌اند. بازگشت سورس باید با git revert معمولی روی main و build دوباره باشد؛ force-push لازم نیست. **دیتابیس را restore نکنید:** این نسخه schema یا دادهٔ تجاری را تغییر نمی‌دهد و restore، تغییرات تازهٔ کاربران را از بین می‌برد.

## منابع فنی

قراردادهای API کتابخانه‌ها هنگام پیاده‌سازی با مستندات رسمی [TanStack Virtual](https://tanstack.com/virtual/latest/docs/api/virtualizer) و [React Query prefetching](https://tanstack.com/query/latest/docs/framework/react/guides/prefetching) تطبیق داده شدند. اعداد این گزارش حاصل آزمون‌های همین مخزن‌اند و از مستندات کتابخانه استخراج نشده‌اند.
