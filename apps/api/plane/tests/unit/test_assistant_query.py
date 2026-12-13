from datetime import date
from unittest import TestCase

from plane.app.services.assistant_query import INTENTS, QueryError, date_range, parse
from plane.app.services.entity_view_export import jalali


class TestAssistantQuery(TestCase):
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
