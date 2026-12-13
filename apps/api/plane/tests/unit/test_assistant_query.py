from datetime import date
from unittest import TestCase

from plane.app.services.assistant_query import INTENTS, QueryError, date_range, parse
from plane.app.services.entity_view_export import jalali


class TestAssistantQuery(TestCase):
    def test_composes_natural_rankings_without_matching_catalog_sentences(self):
        completed = parse("افرادی که بیشترین کار ها رو انجام دادن رتبه بندی کن")
        self.assertEqual((completed.dimension, completed.measure, completed.order), ("person", "completed", "desc"))
        bottom = parse("سه نفر با کمترین تعداد کار فوری انجام شده پروژه «مالی» در هفته قبل")
        self.assertEqual(
            (bottom.dimension, bottom.measure, bottom.order, bottom.limit, bottom.period, bottom.project, bottom.priority),
            ("person", "completed", "asc", 3, "هفته قبل", "مالی", "urgent"),
        )
        projects = parse("پروژه ها رو از بیشترین به کمترین بر اساس کارهای باز مرتب کن")
        self.assertEqual((projects.dimension, projects.measure, projects.order), ("project", "open", "desc"))
        self.assertEqual(parse("فقط هفته قبل", projects).period, "هفته قبل")
        created = parse("چه کسانی بیشترین تیکت رو این هفته ثبت کردن")
        self.assertEqual((created.measure, created.period), ("created", "هفته جاری"))
        own = parse("اولویت های کارهای من را از زیاد به کم رتبه بندی کن")
        self.assertEqual((own.dimension, own.scope), ("priority", "self"))
        for invalid in (
            "رتبه بندی افراد بر اساس تعداد تیکت های انجام شده با سختی زیاد",
            "۰ نفر با کمترین کارهای انجام شده",
            "رتبه بندی افراد بر اساس کارهای نگه داشته شده در وضعیت ناشناخته",
        ):
            with self.subTest(question=invalid), self.assertRaises(QueryError):
                parse(invalid)

    def test_composes_ticket_count_from_topic_date_and_action(self):
        result = parse("این هفته چند کار ثبت شده")
        self.assertEqual((result.intent, result.period), ("tickets.created", "هفته جاری"))

    def test_short_topic_and_status_words_are_meaningful_queries(self):
        for text,intent,category in [('پروژه','projects.list',''),('تیم','workload.by_person',''),('گزارش','reports.catalog',''),('در حال انجام','tickets.list','in_progress'),('انجام شده','tickets.completed','')]:
            with self.subTest(question=text):
                result=parse(text)
                self.assertEqual((result.intent,result.category),(intent,category))
    def test_every_catalog_example_resolves_to_its_intent(self):
        for intent in INTENTS.values():
            for example in intent.examples:
                with self.subTest(example=example):
                    self.assertEqual(parse(example).intent, intent.key)

    def test_normalization_composed_filters_and_followups(self):
        spec = parse("تيكت‌هاي فوری ديركرده پروژه «PRJ-۲» به تفکیک اولویت")
        self.assertEqual(
            (spec.intent, spec.priority, spec.project, spec.group), ("tickets.overdue", "urgent", "prj-2", "priority")
        )
        self.assertEqual(parse("فقط غیر فوری", spec).priority, "!urgent")
        self.assertEqual(parse("به تفکیک وضعیت", spec).group, "category")
        self.assertEqual(parse("کارهای بسته رو نشون نده").category, "!done")
        self.assertEqual(parse("تعداد کارهای من").scope, "self")
        self.assertEqual(parse("گزارش امروز تیم").scope, "team")

    def test_relative_and_absolute_calendar_ranges(self):
        today = date(2026, 12, 13)
        current = parse("تیکت‌های جدید هفته جاری")
        self.assertEqual(date_range(current, today, jalali), (date(2026, 12, 12), date(2026, 12, 18)))
        old = parse("حالا هفته قبل", current)
        self.assertEqual(date_range(old, today, jalali), (date(2026, 12, 5), date(2026, 12, 11)))
        absolute = parse("تیکت‌های جدید از ۱۴۰۳/۱۲/۳۰ تا 1404/1/1")
        self.assertEqual(date_range(absolute, today, jalali), (date(2025, 3, 20), date(2025, 3, 21)))
        with self.assertRaises(QueryError):
            date_range(parse("تیکت‌های جدید ۱۴۰۲/۱۲/۳۰"), today, jalali)
        with self.assertRaises(QueryError):
            date_range(parse("تیکت‌های جدید از 2026-03-02 تا 2026-03-01"), today, jalali)

    def test_explicit_ticket_entity_and_keyword_filters(self):
        delay = parse("علت تأخیر تیکت «PRJ-۱۲»")
        self.assertEqual((delay.intent, delay.ticket), ("tickets.delay_reason", "prj-12"))
        match = parse("جستجوی موجودیت «customer» عبارت «شرکت الف»")
        self.assertEqual((match.intent, match.entity, match.keyword), ("entities.query", "customer", "شرکت الف"))
        keyword = parse("جستجوی گزارش روزانه عبارت «بازبینی»")
        self.assertEqual((keyword.intent, keyword.keyword), ("daily.keyword", "بازبینی"))

    def test_incompatible_time_unknown_modifiers_and_writes_are_rejected(self):
        for question in (
            "تیکت‌های عقب‌افتاده هفته قبل",
            "تیکت‌ها بدون این قید ناشناخته",
            "تیکت‌ها را حذف کن",
            "SQL",
            "تیکت‌های جدید به تفکیک تاریخ و پروژه",
        ):
            with self.subTest(question=question), self.assertRaises(QueryError):
                parse(question)
        with self.assertRaises(QueryError):
            parse("حالا تیم", parse("تعداد کارهای من"))

    def test_free_wording_synonyms_typos_and_changed_word_order(self):
        cases = [
            ('کدوم تیکت‌هام عقب افتادن؟', 'tickets.overdue', 'self', ''),
            ('لطفا همه تسک هایی که مهلتشون گذشته رو نشون بده', 'tickets.overdue', 'auto', ''),
            ('میخوام تیکتای فوری معوق رو ببینم', 'tickets.overdue', 'auto', 'urgent'),
            ('کارای خودم چند تا هستن', 'tickets.count', 'self', ''),
            ('لطفا دیرکرده تیکت ها را نمایش بده', 'tickets.overdue', 'auto', ''),
            ('my overdue tasks', 'tickets.overdue', 'self', ''),
        ]
        for text, intent, scope, priority in cases:
            with self.subTest(question=text):
                result = parse(text)
                self.assertEqual((result.intent, result.scope, result.priority), (intent, scope, priority))
        self.assertEqual(parse('تیکت های دیرکرده پرروژه «سپهر»').project, 'سپهر')

    def test_literal_names_are_not_fuzzily_rewritten_and_unknown_filters_are_not_dropped(self):
        spec = parse('میخوام جستجوی گزارش روزانه عبارت «عقب افتاده پرروژه» رو ببینم')
        self.assertEqual(spec.keyword, 'عقب افتاده پرروژه')
        for question in ('تسک ها رو حذف کن', 'تیکت ها sql update کن', 'تیکت ها با فیلتر محرمانه ناشناخته'):
            with self.subTest(question=question), self.assertRaises(QueryError):
                parse(question)
