"""Recompute a signed query for a bounded, spreadsheet-safe export."""

import csv
from tempfile import SpooledTemporaryFile

from django.http import FileResponse
from django.utils import timezone
from openpyxl import Workbook
from rest_framework.exceptions import PermissionDenied, ValidationError

from . import assistant, report_sources as reports
from .access_control import has_permission
from .assistant_query import INTENTS, QueryError
from .entity_view_export import safe_text


def export(workspace, request, token, fmt):
    assistant.require_enabled(request, workspace)
    viewer = request.user
    if not has_permission(viewer, workspace, "Report.Export", request=request):
        raise PermissionDenied("مجوز خروجی گزارش را ندارید.")
    if not isinstance(token, str) or not 1 <= len(token) <= 2000 or fmt not in ("csv", "xlsx"):
        raise ValidationError("زمینه یا قالب خروجی معتبر نیست.")
    try:
        spec = assistant.read_context(token, workspace, viewer)
        if INTENTS[spec.intent].source in assistant.NON_TABLE_SOURCES:
            raise QueryError("این پاسخ جدول قابل دریافت ندارد.")
        source, definition = assistant.report_plan(workspace, request, spec, timezone.now())
    except QueryError as error:
        raise ValidationError(str(error)) from error
    definition = reports.validate(source, definition)
    ctx, rows = reports.compute(
        workspace, viewer, source, definition, request=request, scope_mode=assistant.report_scope_mode(spec)
    )
    columns = [source.field(key) for key in definition["columns"]]

    def values():
        yield [safe_text(column.label) for column in columns]
        for row in rows:
            cells = (reports.cell(column, row.get(column.key), ctx.zone) for column in columns)
            yield [safe_text(value) if isinstance(value, str) else value for value in cells]

    file = SpooledTemporaryFile(max_size=1_000_000)
    if fmt == "csv":
        from io import TextIOWrapper

        writer_file = TextIOWrapper(file, encoding="utf-8-sig", newline="")
        csv.writer(writer_file).writerows(values())
        writer_file.flush()
        writer_file.detach()
        content_type = "text/csv; charset=utf-8"
    else:
        book = Workbook(write_only=True)
        sheet = book.create_sheet("گزارش")
        sheet.sheet_view.rightToLeft = True
        for row in values():
            sheet.append(row)
        book.save(file)
        content_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    file.seek(0)
    return FileResponse(file, as_attachment=True, filename=f"assistant-report.{fmt}", content_type=content_type)
