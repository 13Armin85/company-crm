import { useId, useState } from "react";
import { ChevronLeft, ChevronRight, RotateCcw } from "lucide-react";
import { PersianDatePicker } from "@plane/ui";
import { Link } from "react-router";
import { AccessModal } from "../access/components";
import { errorMessage } from "../api";
import type { DayPayload, ItemKind, Person } from "../api/reports";
import { Button, Skeleton } from "../components";
import { AbsenceBanner, LeaveBanner, Pill, WorkTime } from "../daily-report/components";
import { DAY_STATUS_TONES, KINDS, dayBadge, minutesText, shiftDate } from "../daily-report/model";
import { ErrorState } from "../error-state";
import { TablePagination } from "../table-pagination";
import { persianDate, toFa } from "../utils";
import { useUnitReportDay, useUnitReportDetail } from "./api";

const groups: { code: ItemKind; title: string }[] = [
  ...KINDS,
  { code: "blocker", title: "موانع و نیاز به کمک" },
  { code: "next_step", title: "گام بعدی" },
];

export function UnitReportContent({ day }: { day: DayPayload }) {
  const report = day.report;
  const badge = report?.status === "draft" ? { label: report.status_label, tone: "info" as const } : dayBadge(day);
  return (
    <div className="unit-report-detail">
      <div className="unit-report-context">
        <time dateTime={day.date}>
          {day.weekday}، {day.date_text}
        </time>
        <Pill tone={badge.tone}>{badge.label}</Pill>
        {report?.submitted_at && (
          <small>زمان ثبت: {persianDate(report.submitted_at, { hour: "2-digit", minute: "2-digit" })}</small>
        )}
      </div>
      <LeaveBanner leaves={day.leaves} />
      <AbsenceBanner absences={day.absences ?? []} />
      {!!report?.restricted_item_count && (
        <p className="unit-report-empty">{toFa(report.restricted_item_count)} مورد از گزارش محدودیت دسترسی دارد.</p>
      )}
      {report?.items.length ? (
        groups.map(({ code, title }) => {
          const items = report.items.filter((item) => item.kind === code);
          if (!items.length) return null;
          return (
            <section key={code} className="unit-report-section" aria-label={title}>
              <h3>{title}</h3>
              <ul>
                {items.map((item) => (
                  <li key={item.id}>
                    <p>{item.text}</p>
                    <div className="unit-report-item-meta">
                      {item.issue?.id && (
                        <Link to={`/entities/ticket/${item.issue.id}`}>
                          {item.issue.number && <bdi>{item.issue.number}</bdi>} {item.issue.title}
                        </Link>
                      )}
                      {item.project && <span>{item.project.name}</span>}
                      {(item.worked_seconds != null ||
                        item.duration_minutes != null ||
                        (item.time_source === "phone" && item.start_time && item.end_time)) && <WorkTime item={item} />}
                      {item.needs_help && <Pill tone="warning">نیاز به کمک</Pill>}
                      {item.effort_minutes ? <span>برآورد تلاش: {minutesText(item.effort_minutes)}</span> : null}
                    </div>
                  </li>
                ))}
              </ul>
            </section>
          );
        })
      ) : !report?.restricted_item_count ? (
        <p className="unit-report-empty">
          {report ? "این پیش‌نویس هنوز موردی ندارد." : "برای این روز گزارشی ثبت نشده است."}
        </p>
      ) : null}
    </div>
  );
}

function UnitReportDialog({ date, person, onClose }: { date: string; person: Person; onClose: () => void }) {
  const result = useUnitReportDetail(date, person.id);
  return (
    <AccessModal title={`گزارش روزانهٔ ${person.name}`} onClose={onClose}>
      {result.isError ? (
        <ErrorState message={errorMessage(result.error, "گزارش دریافت نشد.")} onRetry={() => void result.refetch()} />
      ) : result.data ? (
        <UnitReportContent day={result.data} />
      ) : (
        <Skeleton rows={3} />
      )}
    </AccessModal>
  );
}

export function UnitReportsWidget() {
  const id = useId();
  const [date, setDate] = useState("today");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);
  const [selected, setSelected] = useState<{ date: string; person: Person }>();
  const result = useUnitReportDay(date, page, pageSize);
  const day = result.data;
  const selectedDate = date === "today" ? day?.date : date;
  const changeDate = (value: string) => {
    if (!value) return;
    setDate(value);
    setPage(1);
    setSelected(undefined);
  };
  return (
    <div className="dashboard-unit-reports">
      <div className="unit-reports-header" role="group" aria-label="انتخاب روز گزارش" dir="rtl">
        <div className="unit-reports-date">
          <button
            type="button"
            aria-label="روز قبل"
            title="روز قبل"
            disabled={!selectedDate}
            onClick={() => selectedDate && changeDate(shiftDate(selectedDate, -1))}
          >
            <ChevronRight size={22} aria-hidden="true" />
            <span>روز قبل</span>
          </button>
          <PersianDatePicker
            id={`${id}-date`}
            label="تاریخ گزارش"
            variant="day-navigation"
            value={selectedDate}
            onChange={changeDate}
            allowClear={false}
          />
          <button
            type="button"
            aria-label="روز بعد"
            title="روز بعد"
            disabled={!selectedDate}
            onClick={() => selectedDate && changeDate(shiftDate(selectedDate, 1))}
          >
            <span>روز بعد</span>
            <ChevronLeft size={22} aria-hidden="true" />
          </button>
        </div>
        <button type="button" className="unit-reports-today" onClick={() => changeDate("today")}>
          <RotateCcw size={15} aria-hidden="true" />
          امروز
        </button>
      </div>
      <div className="unit-reports-body" aria-busy={result.isFetching}>
        {result.isError ? (
          <ErrorState
            message={errorMessage(result.error, "گزارش‌های این روز دریافت نشد.")}
            onRetry={() => void result.refetch()}
          />
        ) : !day ? (
          <Skeleton rows={3} />
        ) : !day.count ? (
          <p className="unit-report-empty">زیرمجموعه‌ای برای نمایش وجود ندارد.</p>
        ) : (
          <>
            <dl className="unit-reports-summary">
              <div>
                <dt>ثبت‌شده</dt>
                <dd>{toFa((day.summary.submitted ?? 0) + (day.summary.late ?? 0))}</dd>
              </div>
              <div>
                <dt>پیش‌نویس</dt>
                <dd>{toFa(day.summary.draft ?? 0)}</dd>
              </div>
              <div>
                <dt>ثبت‌نشده</dt>
                <dd>{toFa(day.summary.missing ?? 0)}</dd>
              </div>
            </dl>
            <ul className="unit-reports-people" aria-label="افراد زیرمجموعه">
              {day.results.map((row) => (
                <li key={row.person.id}>
                  <strong>{row.person.name}</strong>
                  <Pill tone={DAY_STATUS_TONES[row.status]}>{row.status_label}</Pill>
                  {row.has_report && (
                    <Button
                      variant="secondary"
                      aria-label={`مشاهدهٔ گزارش ${row.person.name}`}
                      onClick={() => setSelected({ date: day.date, person: row.person })}
                    >
                      مشاهدهٔ گزارش
                    </Button>
                  )}
                </li>
              ))}
            </ul>
            {(day.pages > 1 || pageSize !== 10) && (
              <TablePagination
                page={day.page}
                pages={day.pages}
                count={day.count}
                pageSize={day.page_size}
                onPage={setPage}
                onPageSize={(size) => {
                  setPageSize(size);
                  setPage(1);
                }}
                label="نفر"
              />
            )}
          </>
        )}
      </div>
      {selected && <UnitReportDialog {...selected} onClose={() => setSelected(undefined)} />}
    </div>
  );
}
