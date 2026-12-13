# ماتریس پوشش دستیار هوشمند

۸۴ مورد از ۱۳۷ شناسهٔ پیشنهادی بخش ۵ ثبت شده‌اند. رجیستری جاری ۸۶ نوع پرسش و ۱۸۱ عبارت نمونه دارد. بعضی خروجی‌های پیش‌بینی‌شده برای هر intent همچنان در دامنهٔ تکمیل قرار دارند.

| شناسه | پوشش | نمونه، منبع و آزمون |
| --- | --- | --- |
| `tickets.count` | پیاده‌سازی محدود | چند تیکت دارم. منبع `tickets`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L326) |
| `tickets.list` | پیاده‌سازی محدود | فهرست تیکت ها. منبع `tickets`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L333) |
| `tickets.created` | پیاده‌سازی محدود | تیکت های جدید. منبع `created`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L340) |
| `tickets.completed` | پیاده‌سازی محدود | تیکت های بسته شده. منبع `completed`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L347) |
| `tickets.overdue` | پیاده‌سازی محدود | تیکت های عقب افتاده. منبع `deadlines`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L355) |
| `tickets.near_due` | پیاده‌سازی محدود | تیکت های نزدیک موعد. منبع `deadlines`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L363) |
| `tickets.deadline_detail` | پیاده‌سازی محدود | جزئیات موعد تیکت. منبع `deadlines`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L72) |
| `tickets.delay_reason` | پیاده‌سازی محدود | علت تاخیر تیکت. منبع `ticket_delay`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L42) |
| `tickets.no_target` | پیاده‌سازی محدود | تیکت های بدون موعد. منبع `deadlines`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L371) |
| `tickets.not_started` | پیاده‌سازی محدود | موعدهای شروع نشده. منبع `deadlines`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L379) |
| `tickets.stale` | پیاده‌سازی محدود | کارهای بدون تغییر. منبع `tickets`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L79) |
| `tickets.reopened` | پیاده‌سازی محدود | تیکت های بازگشایی شده. منبع `ticket_events`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L35) |
| `tickets.blockers` | باز | موانع صریح، وابستگی‌های مسدودکننده و نیاز به کمک ثبت‌شده کدام‌اند؟ |
| `tickets.history` | باز | تاریخچه وضعیت، ارجاع، شروع، پایان، تمدید و تغییر موعد یک تیکت چیست؟ |
| `tickets.by_type` | پیاده‌سازی محدود | انواع تیکت. منبع `tickets`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L82) |
| `tickets.aging` | پیاده‌سازی محدود | سن کارهای باز. منبع `tickets`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L83) |
| `tickets.wait_time` | پیاده‌سازی محدود | زمان انتظار تیکت. منبع `tickets`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L91) |
| `tickets.resolution_time` | پیاده‌سازی محدود | مدت رسیدگی تیکت. منبع `completed`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L98) |
| `tickets.compare_periods` | باز | تعداد ایجاد، بسته‌شده و دیرکرد دو بازه قابل مقایسه چه تغییری کرده؟ |
| `tickets.subsystems` | باز | کارهای زیرسیستم‌های پروژه انتخابی را نشان بده؛ فقط پس از اثبات مدل/رابطه و scope واقعی. |
| `projects.list` | پیاده‌سازی محدود | فهرست پروژه ها. منبع `projects`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L395) |
| `projects.summary` | پیاده‌سازی محدود | خلاصه پروژه. منبع `projects`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L402) |
| `projects.completion_ratio` | پیاده‌سازی محدود | نسبت کارهای انجام شده. منبع `projects`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L409) |
| `projects.attention` | پیاده‌سازی محدود | پروژه های نیازمند توجه. منبع `deadlines`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L106) |
| `projects.empty` | پیاده‌سازی محدود | پروژه های بدون کار. منبع `projects`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L416) |
| `projects.trend` | باز | روند ایجاد و تکمیل تیکت‌های پروژه در بازه چیست؟ |
| `projects.dependencies` | باز | چه وابستگی‌های واقعی و قابل مشاهده‌ای بین کارها ثبت شده؟ |
| `projects.deadlines` | پیاده‌سازی محدود | موعدهای پروژه. منبع `deadlines`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L114) |
| `projects.compare` | باز | وضعیت دو پروژه را با شاخص‌ها و مخرج یکسان مقایسه کن. |
| `projects.plan_review` | باز | با توجه به تعداد کار باز و ظرفیت برنامه‌ریزی‌شده، کدام موارد نیازمند بررسی مدیرند؟ بدون وعده تاریخ اتمام. |
| `org.units` | پیاده‌سازی محدود | واحدهای سازمانی. منبع `org_units`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L49) |
| `org.members` | باز | اعضای مجاز یک واحد، مدیر مستقیم و جانشین‌های ثبت‌شده چه کسانی هستند؟ |
| `org.scope_summary` | پیاده‌سازی محدود | دامنه دسترسی گزارش. منبع `scope`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L130) |
| `org.roles` | پیاده‌سازی محدود | نقش های سازمانی. منبع `org_roles`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L52) |
| `org.delegation` | باز | جانشین فعال در بازه و دلیل مسیریابی ثبت‌شده چیست؟ |
| `workload.by_person` | پیاده‌سازی محدود | بار کاری افراد. منبع `tickets`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L122) |
| `workload.by_unit` | باز | حجم کار واحدها به تفکیک دسته وضعیت؛ distinct در سطح کل و عضویت چندواحدی شفاف. |
| `workload.capacity` | باز | برنامه کاری آینده، مرخصی‌های تأییدشده و تعارض‌های مجاز برای برنامه‌ریزی کار. |
| `workload.rebalance_options` | باز | کدام گزینه‌های مجاز برای بررسی مجدد ارجاع وجود دارند؟ قواعد واقعی، نقش و دسترس‌پذیری را رعایت کن؛ بدون امتیاز شایستگی فردی یا اجرای ارجاع. |
| `workload.ownership_gaps` | پیاده‌سازی محدود | کارهای بدون مسئول. منبع `tickets`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L387) |
| `routing.queue` | پیاده‌سازی محدود | صف ارجاع. منبع `routing_queue`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L133) |
| `routing.sent_by_me` | پیاده‌سازی محدود | کارهای ارجاع شده توسط من. منبع `routing_sent`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L134) |
| `routing.received` | پیاده‌سازی محدود | ارجاع های دریافتی. منبع `routing_responses`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L141) |
| `routing.responses` | پیاده‌سازی محدود | پاسخ ارجاع ها. منبع `routing_responses`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L149) |
| `routing.chain` | باز | زنجیره ارجاع تیکت X، تصمیم‌ها، زمان و گیرنده واقعی. |
| `routing.explain` | باز | چرا تیکت به شخص/صف خاص ارجاع شده؟ از reason/details ثبت‌شده و rule مجاز. |
| `routing.rules` | باز | قوانین فعال و روش‌ها (مدیر، فرد ثابت، گروه، نوبتی، کمترین حجم کار) فقط با مجوز مدیریتی. |
| `routing.bottlenecks` | باز | صف‌های پرتراکم، ارجاع‌های معطل و برگشت‌های پرتکرار. |
| `routing.preview` | باز | پیشنهاد بررسی گیرنده با استفاده از eligibility واقعی بدون تغییر cursor نوبتی، صف یا تیکت. اگر preview خالص وجود ندارد، ابتدا تابع read-only بساز و تست کن. |
| `workflow.inbox` | پیاده‌سازی محدود | کارتابل گردش کار. منبع `workflow`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L156) |
| `workflow.current_step` | باز | درخواست X در کدام مرحله و نسخه فرایند است؟ مسئول/کاندیداهای مجاز؟ |
| `workflow.pending` | پیاده‌سازی محدود | مرحله های جاری. منبع `workflow`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L159) |
| `workflow.overdue` | پیاده‌سازی محدود | گردش کارهای دیرکرده. منبع `workflow`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L167) |
| `workflow.paused` | پیاده‌سازی محدود | فرایندهای متوقف. منبع `workflow`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L175) |
| `workflow.errors` | پیاده‌سازی محدود | خطاهای گردش کار. منبع `workflow`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L183) |
| `workflow.timeline` | باز | ترتیب تصمیم‌ها، تغییر مسئول، بازگشت و پایان یک فرایند. |
| `workflow.bottlenecks` | باز | مدت انتظار مراحل، تعداد نمونه و درصد برگشت در فرایندهای قابل مقایسه. |
| `workflow.versions` | پیاده‌سازی محدود | نسخه های گردش کار. منبع `workflow`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L191) |
| `extensions.pending` | پیاده‌سازی محدود | تمدیدهای منتظر تصمیم. منبع `extensions`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L494) |
| `extensions.history` | پیاده‌سازی محدود | تاریخچه تمدیدها. منبع `extensions`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L501) |
| `extensions.by_scope` | باز | تمدیدهای موعد تیکت، مرحله و کل فرایند را جدا نشان بده. |
| `extensions.delay_reports` | باز | چه گزارش‌های تأخیری ثبت شده و کدام موارد مطابق سیاست به گزارش نیاز دارند؟ |
| `daily.summary` | پیاده‌سازی محدود | گزارش روزانه. منبع `daily_reports`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L424) |
| `daily.submission_status` | پیاده‌سازی محدود | وضعیت ثبت گزارش روزانه. منبع `daily_reports`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L199) |
| `daily.missing` | پیاده‌سازی محدود | گزارش های روزانه ثبت نشده. منبع `daily_reports`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L431) |
| `daily.blockers` | پیاده‌سازی محدود | مانع های گزارش روزانه. منبع `daily_reports`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L439) |
| `daily.next_steps` | پیاده‌سازی محدود | گام بعدی گزارش روزانه. منبع `daily_reports`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L455) |
| `daily.items` | پیاده‌سازی محدود | جزئیات موارد گزارش روزانه. منبع `daily_items`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L206) |
| `daily.keyword` | پیاده‌سازی محدود | جستجوی گزارش روزانه. منبع `daily_items`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L213) |
| `daily.compare` | باز | نسبت ثبت گزارش در دو بازه با تعداد روزهای مورد انتظار چقدر تغییر کرده؟ |
| `daily.estimated_effort` | پیاده‌سازی محدود | تخمین زمان تلاش. منبع `daily_items`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L220) |
| `activity.timeline` | باز | امروز چه تغییر وضعیت، ارجاع، تصمیم، مکاتبه یا فعالیت تقویمی ثبت شده؟ |
| `activity.last_recorded` | باز | آخرین فعالیت ثبت‌شده مربوط به موضوع/فرد مجاز چیست؟ این معیار حضور یا بهره‌وری نیست. |
| `activity.types` | باز | چند فعالیت از هر نوع در بازه وجود دارد؟ رویدادهای خودکار و انسانی تفکیک شوند. |
| `calendar.today` | پیاده‌سازی محدود | تقویم کاری. منبع `team_schedule`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L463) |
| `calendar.upcoming` | پیاده‌سازی محدود | برنامه پیش رو. منبع `team_schedule`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L227) |
| `calendar.conflicts` | باز | هم‌پوشانی جلسه، مأموریت، برنامه کاری و مرخصی تأییدشده چیست؟ |
| `calendar.confirmations` | باز | برای رویدادهای گذشته چه تأیید انجام/عدم انجام ثبت شده؟ نامشخص جدا. |
| `schedule.resolved` | پیاده‌سازی محدود | منبع برنامه کاری. منبع `team_schedule`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L228) |
| `schedule.work_mode` | پیاده‌سازی محدود | شیوه برنامه کاری. منبع `team_schedule`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L235) |
| `schedule.self_declared` | پیاده‌سازی محدود | اعلام حضور ثبت شده. منبع `team_schedule`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L242) |
| `leave.pending` | پیاده‌سازی محدود | مرخصی های منتظر تصمیم. منبع `leave`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L470) |
| `leave.approved` | پیاده‌سازی محدود | مرخصی های تایید شده. منبع `leave`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L478) |
| `leave.history` | پیاده‌سازی محدود | تاریخچه مرخصی. منبع `leave`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L249) |
| `leave.substitute` | باز | جانشین ثبت‌شده و تعارض احتمالی برنامه وی با بازه چیست؟ |
| `leave.absences` | پیاده‌سازی محدود | عدم حضور ثبت شده. منبع `leave`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L486) |
| `leave.template_health` | باز | وضعیت قالب فعال و نزدیک انقضا فقط با مجوز مدیریت قالب؛ بدون افشای فایل خصوصی. |
| `customers.list` | پیاده‌سازی محدود | فهرست مشتریان. منبع `directory`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L53) |
| `customers.summary` | باز | سابقه تیکت‌ها، درخواست‌های درگاه و پشتیبانی یک مشتری قابل مشاهده. |
| `customers.open_tickets` | پیاده‌سازی محدود | تیکت های باز مشتریان. منبع `customer_tickets`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L56) |
| `customers.overdue` | پیاده‌سازی محدود | تیکت های دیرکرده مشتریان. منبع `customer_tickets`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L64) |
| `customers.repeat_requests` | باز | مشتریانی با تعداد درخواست تکرارشونده بر اساس نوع واقعی یا تطبیق لفظی شفاف. |
| `customers.no_recent_activity` | باز | مشتریان قابل مشاهده بدون فعالیت مرتبط ثبت‌شده در N روز؛ نه مشتری ازدست‌رفته. |
| `contacts.list` | پیاده‌سازی محدود | فهرست مخاطبان. منبع `directory`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L54) |
| `products.summary` | باز | تعداد و وضعیت تیکت‌های دارای ارتباط واقعی با محصول X. |
| `entities.list` | پیاده‌سازی محدود | رکوردهای سفارشی. منبع `records`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L545) |
| `entities.query` | پیاده‌سازی محدود | جستجوی موجودیت. منبع `directory`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L55) |
| `entities.aggregates` | باز | تعداد/جمع/میانگین فیلدهای عددی مجاز با واحد سازگار؛ schema نسخه‌دار. |
| `entities.relations` | باز | ارتباط واقعی بین رکوردها؛ بدون افشای عنوان/تعداد طرف رابطه غیرمجاز. |
| `entities.data_quality` | باز | فیلد ضروری خالی، رابطه ناقص، رکورد مشابه احتمالی در دامنه مجاز؛ حذف خودکار ممنوع. |
| `portal.requests` | پیاده‌سازی محدود | درخواست های درگاه مشتری. منبع `portal`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L508) |
| `portal.triage_pending` | پیاده‌سازی محدود | درخواست های منتظر تریاژ. منبع `portal`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L509) |
| `portal.waiting_customer` | پیاده‌سازی محدود | منتظر اطلاعات مشتری. منبع `portal`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L516) |
| `portal.waiting_reply` | باز | چه درخواست‌هایی طبق پیام‌های مجاز و سیاست موجود نیازمند پاسخ‌اند؟ اگر مفهوم «منتظر پاسخ» تعریف نشده، با قاعده صریح به‌عنوان پیشنهاد نشان بده. |
| `portal.reply_time` | باز | فاصله ثبت تا نخستین پاسخ انسانی قابل مشاهده مشتری، با تعداد نمونه و واحد تقویمی؛ فقط در صورت وجود timestamp و تشخیص قطعی فرستنده. |
| `portal.feedback` | پیاده‌سازی محدود | امتیازهای بازخورد مشتری. منبع `feedback`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L21) |
| `portal.feedback_missing` | پیاده‌سازی محدود | بازخوردهای ثبت نشده. منبع `feedback`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L28) |
| `portal.accounts` | باز | حساب‌های فعال/غیرفعال، فقط metadata اداری مجاز؛ بدون password، token یا session. |
| `quotes.list` | پیاده‌سازی محدود | برآوردهای هزینه. منبع `quotes`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L250) |
| `quotes.pending` | پیاده‌سازی محدود | برآوردهای منتظر تصمیم. منبع `quotes`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L251) |
| `quotes.expiring` | پیاده‌سازی محدود | برآوردهای نزدیک انقضا. منبع `quotes`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L259) |
| `quotes.amounts` | پیاده‌سازی محدود | مجموع مبلغ برآورد. منبع `quotes`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L267) |
| `quotes.decision_history` | باز | نسخه‌های برآورد X و رویداد تصمیم مشتری با تاریخ و توضیح مجاز. |
| `quotes.conversion` | باز | نسبت برآوردهای ارسال‌شده که تصمیم تأیید گرفته‌اند، با cohort و مخرج روشن؛ نه نرخ فروش یا درآمد. |
| `support.activities` | پیاده‌سازی محدود | فعالیت های پشتیبانی. منبع `support`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L523) |
| `support.calls` | پیاده‌سازی محدود | تماس های تلفنی. منبع `support`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L530) |
| `support.duration` | پیاده‌سازی محدود | مدت پشتیبانی. منبع `support`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L538) |
| `support.by_customer` | باز | حجم تماس و رسیدگی ثبت‌شده مشتری X به تفکیک نوع. |
| `support.by_issue` | پیاده‌سازی محدود | پشتیبانی تیکت. منبع `support`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L274) |
| `support.trend` | پیاده‌سازی محدود | روند پشتیبانی. منبع `support`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L275) |
| `support.overlaps` | باز | بازه‌های هم‌پوشان یا نامعتبر جهت بررسی کیفیت داده، نه اتهام ثبت نادرست. |
| `correspondence.inbox` | باز | چه مکاتباتی در کارتابل من نیازمند اقدام هستند؟ |
| `correspondence.sent` | پیاده‌سازی محدود | مکاتبات ارسالی. منبع `correspondence`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L276) |
| `correspondence.pending` | پیاده‌سازی محدود | مکاتبات در انتظار. منبع `correspondence`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L283) |
| `correspondence.timeline` | باز | مسیر تصمیم‌ها و رسیدهای امضای یک درخواست مجاز. |
| `correspondence.stale` | باز | مکاتبات بدون اقدام ثبت‌شده پس از آستانه قابل تنظیم. |
| `correspondence.signature_status` | باز | آیا برای نسخه موردنظر رسید امضا ثبت شده؟ آیا تصویر/رضایت خودم معتبر است؟ بدون دسترسی به تصویر امضا یا snapshot حساس. |
| `reports.catalog` | پیاده‌سازی محدود | چه گزارش هایی دارم. منبع `catalog`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L552) |
| `reports.run` | باز | گزارش مجاز X را با این بازه، فیلتر و گروه‌بندی اجرا کن. |
| `reports.saved` | پیاده‌سازی محدود | گزارش های ذخیره شده. منبع `saved`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L291) |
| `reports.export` | باز | خروجی CSV یا Excel همین گزارش، فقط با permission موجود و revalidation. |
| `dashboard.summary` | پیاده‌سازی محدود | خلاصه داشبورد. منبع `briefing`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L298) |
| `notifications.pending` | پیاده‌سازی محدود | اعلان های خوانده نشده. منبع `notifications`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L299) |
| `help.capabilities` | پیاده‌سازی محدود | چه چیزهایی را جواب می دهی. منبع `catalog`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L306) |
| `help.navigation` | پیاده‌سازی محدود | راهنمای دسترسی به بخش ها. منبع `navigation`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L313) |
| `help.metric` | باز | این شاخص چطور محاسبه شده، بازه و محدودیتش چیست؟ |
| `help.policy` | باز | قوانین محصول که در مستندات نسخه فعلی تأیید شده‌اند؛ نه پاسخ حقوقی یا سیاست شرکت حدسی. |
| `daily.help` | پیاده‌سازی محدود | نیاز به کمک در گزارش روزانه. منبع `daily_reports`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L447) |
| `briefing.daily` | پیاده‌سازی محدود | امروز چه خبر. منبع `briefing`. [رجیستری](../../apps/api/plane/app/services/assistant_query.py#L559) |

همهٔ مسیرها به عضویت، مجوز دستیار و مجوز گزارش نیاز دارند. دسترسی منبع در assistant_adapters.py و دامنهٔ اشخاص در report_scope.py اعمال می‌شود. در ردیف‌های دارای پیوند، URL به مسیرهای داخلی مجاز محدود می‌شود.

آزمون هستهٔ زبان همهٔ نمونه‌های رجیستری را فراخوانی می‌کند. آزمون قرارداد مجوز، زمینه، ویجت، تیکت یکتا، صف ارجاع، گردش‌کار، ذخیرهٔ تحلیل و تکرار اعلان را بررسی می‌کند. برای همهٔ ردیف‌ها آزمون دادهٔ مستقل وجود ندارد.
