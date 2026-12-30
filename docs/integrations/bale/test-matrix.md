# ماتریس پذیرش اتصال بله

| عملیات     | بله ← CRM                                                | بله → CRM                                              | تست                                                                                                                                   |
| ---------- | -------------------------------------------------------- | ------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------- |
| اتصال حساب | وضعیت، آخرین ارتباط و مجوز جاری                          | کد مصرف‌شدنی و تأیید در CRM                            | `test_pairing_csrf_opt_in_and_revocation` و `test_group_forwarded_expired_and_replayed_claims_do_not_link`                            |
| اعلان      | Notification پس از commit، شامل ساخت گروهی و sender جدید | خواندن صریح همان رکوردها و شمارش مشترک                 | `test_outbound_backoff_restart_and_bulk_notification_visibility` و `test_tx_rollback_is_not_delivered_and_revocation_skips_queue`     |
| تقویم      | زمان محلی، تعطیلات، رویدادهای مجاز و agenda              | ثبت و اصلاح با سرویس دامنه، لغو با وضعیت موجود         | `test_calendar_report_and_leave_writes_use_canonical_web_records`                                                                     |
| کارها      | جدول یکپارچهٔ پروژه و کار شخصی با visibility کاربر       | نمایش خواندنی                                          | `test_work_today_matches_visibility_and_protected_event_is_not_readable`                                                              |
| گزارش      | دسته‌ها، پیشنهاد، تاریخچه و نسخهٔ جاری                   | پیش‌نویس یا ثبت نهایی با کنترل نسخه و صیانت آیتم پنهان | `test_calendar_report_and_leave_writes_use_canonical_web_records` و `test_concurrent_web_report_and_stale_confirmation_are_preserved` |
| مرخصی      | مدت قانونی، وضعیت و سابقهٔ درخواست خود کاربر             | پیش‌نویس و اصلاح یا لغو مجاز، امضا در CRM              | `test_calendar_report_and_leave_writes_use_canonical_web_records`                                                                     |
| تاب‌آوری   | وضعیت صف و رسید مستقل از زمان خواندن                     | cursor، replay، پاسخ ۴۲۹ و بازیابی                     | `test_provider_cursor_advances_after_persist_and_replay_is_idempotent` و `test_provider_failures_and_date_validation`                 |

```bash
docker compose -f docker-compose-test.yml run --rm api-tests pytest plane/tests/contract/app/test_bale_integration.py
docker compose -f docker-compose-test.yml run --rm api-tests pytest --migrations --create-db plane/tests/contract/app/test_bale_migration.py
pnpm --dir apps/web exec tsc --noEmit
```

برای smoke واقعی یک حساب آزمایشی با توکن و محیط مجاز لازم است. ابتدا `bale_bot --check` و سپس اتصال آزمایشی، اعلان، رویداد، گزارش و پیش‌نویس را بررسی کنید. برای هر عملیات شناسهٔ همان رکورد را در CRM تأیید کنید. از کارکنان واقعی برای ساخت دادهٔ آزمایش استفاده نکنید.
