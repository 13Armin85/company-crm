# معماری اتصال بله به Company CRM

ممیزی بر مبنای شاخهٔ `main` در کامیت `851e54e` انجام شد. سند مبنا قابلیت‌های بازو را تعیین می‌کند. قرارداد موجود CRM مرجع قواعد دامنه است.

## مسیر داده

کد اجرایی بازو در ماژول اختصاصی `apps/api/plane/app/integrations/bale/` قرار دارد. هر بخش مسئولیت مشخصی دارد.

| مسیر داخل ماژول                                       | مسئولیت                                          |
| ----------------------------------------------------- | ------------------------------------------------ |
| `provider.py` و `config.py`                           | ارتباط با API بله و خواندن تنظیمات               |
| `delivery.py`                                         | دریافت پایدار، صف ارسال، تلاش مجدد و رسید        |
| `binding.py`                                          | اتصال حساب، رضایت دریافت اعلان و کنترل دسترسی    |
| `handlers.py`                                         | مسیریابی فرمان‌ها و تأیید نهایی عملیات           |
| `commands/account.py`                                 | منوی اصلی، حساب و فضای کاری                      |
| `commands/calendar.py` و `commands/tasks.py`          | تقویم و فهرست کارها                              |
| `commands/events.py` و `commands/leave.py`            | نمایش و ثبت رویداد و مرخصی از طریق سرویس‌های CRM |
| `commands/notices.py` و `notifications.py`            | نمایش اعلان‌ها و همگام‌سازی دریافت و خواندن      |
| `forms.py` و `report_flow.py`                         | فرم‌های مرحله‌ای و ویرایش گزارش کار              |
| `conversation.py`، `interface.py` و `presentation.py` | وضعیت گفت‌وگو، دکمه‌ها، تقویم شمسی و نمایش فارسی |
| `operations.py`                                       | دسترسی کنترل‌شده به قراردادهای فعلی CRM          |

مسیرهای واردکردن توابع در `handlers.py` حفظ شده‌اند. فرم‌ها مستقیماً به ماژول تقویم و رویداد وابسته‌اند. کد رابط وب در `apps/web/app/crm/bale/` و مستندات در همین پوشه قرار دارند.

مدل‌ها و migrationها در بستهٔ `plane.db` و فرمان اجرای سرویس در `plane.db.management.commands.bale_bot` باقی می‌مانند. این مسیرها بخشی از ثبت مدل‌ها، سابقهٔ migration و کشف فرمان‌های Django هستند. ورودی HTTP اتصال حساب هم از مسیرهای ثبت‌شدهٔ وب CRM استفاده می‌کند.

    بله ← HTTPS خروجی ← کانتینر اختیاری bale-bot
                              ↓
                  فرمان مدیریت Django و سیاست‌های CRM
                              ↓
                    سرویس‌های دامنه و PostgreSQL

فرمان مدیریت از image فعلی بک‌اند در یک کانتینر مستقل اجرا می‌شود. اتصال از چت خصوصی و پیوندی که مالک در CRM تأیید کرده احراز می‌شود و هر عملیات با کاربر واقعی و محدودهٔ همان فضای کاری اجرا می‌شود. این انتخاب نیازی به انتشار API داخلی، عبور از احراز هویت وب یا افزودن سرویس شبکه‌ای دوم ندارد. مسیر وب اتصال حساب از نشست عادی و CSRF استفاده می‌کند. قابلیت در سطح نصب، فضای کاری و کاربر کنترل می‌شود.

## قراردادهای موجود

| قابلیت             | قرارداد وب                                                      | مسیر مشترک در بک‌اند                                                                       | کنترل و شواهد                                                                 |
| ------------------ | --------------------------------------------------------------- | ------------------------------------------------------------------------------------------ | ----------------------------------------------------------------------------- |
| تقویم شخصی         | GET `work-calendar/` و `events/{id}/`                           | `WorkCalendarEndpoint`، `work_calendar_actions.visible_events` و `serialize_event`         | `test_private_event_access.py` و `test_work_calendar.py`                      |
| ثبت و اصلاح رویداد | POST/PATCH رویداد و POST لغو                                    | `work_calendar_actions.create_event`، `update_event` و `cancel_event`                      | سیاست زمان‌بندی، اعضا، بازه، قفل و ثبت ممیزی در سرویس                         |
| کارها              | GET `tasks/table/`                                              | فیلترهای `TaskTableEndpoint`، `task_visibility.visible_issues` و نمایش سطر کار             | `Issue.View` و `test_work_surface_permissions.py`                             |
| گزارش              | GET/PUT `daily-reports/day/{day}/`، گزینه‌ها، تاریخچه و پیشنهاد | `daily_reports.day_payload`، `save_day`، `work_options` و `daily_report_draft.suggestions` | مالک، revision، قفل و حفظ ردیف‌های پنهان. `test_daily_report_work_sources.py` |
| مرخصی              | GET/POST `leave/requests/`، POST `leave/duration/`، PATCH و لغو | `leave_requests.visible_queryset`، `preview_duration`، `create`، `update` و `cancel`       | `LeaveRequest.Create`، نسخه و هم‌پوشانی. `test_leave_requests.py`             |
| امضا               | POST `leave/requests/{id}/sign/`                                | در وب با `leave_requests.sign_and_submit`                                                  | تأیید صاحب درخواست، پیش‌نمایش، رضایت امضا و سند نسخه‌دار                      |
| اعلان              | `notifications/`، `unread-notifications/` و اکشن‌های خواندن     | `Notification`، `filter_notification_batch`، سیاست منبع و کنترل نمایش دستیار               | `test_notification_switches.py` و `test_crm_notification_events.py`           |

اعلان‌های اختصاصی CRM در `crm_notifications.notify_members` و رخدادهای Plane در `bgtasks/notification_task.py` به صورت دسته‌ای ساخته می‌شوند. بازو اعلان‌های ثبت‌شده را با رسید یکتا و بدون signal بررسی می‌کند. محتوای پیش‌فرض اعلان یک پیام عمومی و لینک سامانه است. حالت تحویل مستقل از زمان خواندن باقی می‌ماند.

دریافت به روش Long Polling است. [مستندات API بله](https://docs.bale.ai/#getupdates) تأیید پیام را با offset و محدودیت نگهداری ۲۴ ساعته تا ۲۰۰۰ پیام توضیح می‌دهد. ثبت پیام ورودی و cursor پیش از ACK، و انجام عملیات دامنه و رسید در یک تراکنش، اثر تکراری ثبت را محدود می‌کنند. ارسال HTTPS در خارج تراکنش است. اگر پاسخ ارسال پس از تحویل از دست برود ممکن است پیام تکرار شود. نسخهٔ کاری هر گزارش و درخواست همچنان در مدل دامنه ذخیره می‌شود.

جداول جدید فقط پیکربندی، پیوند، چالش، محدودسازی، گفت‌وگوی موقت، cursor، رسید، صف ارسال و ممیزی اتصال را نگهداری می‌کنند. مهاجرت افزایشی است و خاموش‌کردن قابلیت مسیر اصلی CRM را متوقف نمی‌کند.
