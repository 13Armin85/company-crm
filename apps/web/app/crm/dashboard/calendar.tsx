import {
  displayPersianDate,
  jalaliToDateOnly,
  parseDateOnly,
  persianDigits,
  persianMonths,
  zonedDateTime,
} from "@plane/ui";
import { ChevronLeft, ChevronRight, RotateCcw } from "lucide-react";
import { jalaaliMonthLength } from "jalaali-js";
import { useState } from "react";
import { useWorkCalendar } from "../api/work-calendar";
import { WorkCalendarDayDialog } from "../work-calendar/day-dialog";
import { dayChips } from "../work-calendar/model";
import type { LayerId } from "../work-calendar/model";
import { persianDate } from "../utils";
import type { DashboardWidget } from "./types";

const weekdays = ["شنبه", "یکشنبه", "دوشنبه", "سه‌شنبه", "چهارشنبه", "پنجشنبه", "جمعه"];
const oneDay = 86_400_000;
const calendarLayers = new Set<LayerId>(["meeting", "mission", "event", "absence", "presence", "busy", "off"]);

function shiftDate(value: string, days: number) {
  const date = new Date(`${value}T12:00:00Z`);
  date.setUTCDate(date.getUTCDate() + days);
  return date.toISOString().slice(0, 10);
}

export function dashboardCalendarRange(value: string, view: "month" | "week") {
  const selected = parseDateOnly(value);
  if (!selected) return undefined;
  if (view === "week") {
    const weekday = (new Date(`${value}T12:00:00Z`).getUTCDay() + 1) % 7;
    const start = shiftDate(value, -weekday);
    return { start, end: shiftDate(start, 7) };
  }
  const start = jalaliToDateOnly(selected.jy, selected.jm, 1);
  return { start, end: shiftDate(start, jalaaliMonthLength(selected.jy, selected.jm)) };
}

export function stepDashboardCalendar(value: string, view: "month" | "week", direction: number) {
  if (view === "week") return shiftDate(value, direction * 7);
  const selected = parseDateOnly(value);
  if (!selected) return value;
  const absolute = selected.jy * 12 + selected.jm - 1 + direction;
  const year = Math.floor(absolute / 12);
  const month = (((absolute % 12) + 12) % 12) + 1;
  return jalaliToDateOnly(year, month, Math.min(selected.jd, jalaaliMonthLength(year, month)));
}

export function DashboardCalendar({ widget }: { widget: DashboardWidget }) {
  const today = zonedDateTime(new Date())!.date;
  const [selectedDate, setSelectedDate] = useState(today);
  const [openDate, setOpenDate] = useState<string | null>(null);
  const [personId, setPersonId] = useState("");
  const [layers, setLayers] = useState<Set<LayerId>>(calendarLayers);
  const view = widget.config.calendar_view === "week" ? "week" : "month";
  const range = dashboardCalendarRange(selectedDate, view)!;
  const workCalendar = useWorkCalendar(undefined, range.start, shiftDate(range.end, -1), "company");
  const selected = parseDateOnly(selectedDate)!;
  const monthName = persianMonths[selected.jm - 1];
  const title =
    view === "week"
      ? `${persianDate(range.start, { year: "numeric" })} تا ${persianDate(shiftDate(range.end, -1), { year: "numeric" })}`
      : `${monthName} ${persianDigits(selected.jy)}`;
  const days = Math.round((Date.parse(`${range.end}T00:00:00Z`) - Date.parse(`${range.start}T00:00:00Z`)) / oneDay);
  const offset = view === "month" ? (new Date(`${range.start}T12:00:00Z`).getUTCDay() + 1) % 7 : 0;
  const cells = Array.from(
    { length: view === "month" ? Math.ceil((offset + days) / 7) * 7 : 7 },
    (_, index) => index - offset
  );

  return (
    <section className="dashboard-persian-calendar" dir="rtl" aria-label="تقویم شمسی داشبورد">
      <div className="dashboard-calendar-toolbar">
        <div className="dashboard-calendar-title">
          <strong>{title}</strong>
          <span>{view === "week" ? "نمای هفتگی شمسی" : "نمای ماهانه شمسی"}</span>
        </div>
        <div className="dashboard-calendar-actions">
          <button
            type="button"
            aria-label={view === "week" ? "هفته قبل" : "ماه قبل"}
            onClick={() => setSelectedDate(stepDashboardCalendar(selectedDate, view, -1))}
          >
            <ChevronRight size={17} />
          </button>
          <button type="button" onClick={() => setSelectedDate(today)}>
            <RotateCcw size={14} /> امروز
          </button>
          <button
            type="button"
            aria-label={view === "week" ? "هفته بعد" : "ماه بعد"}
            onClick={() => setSelectedDate(stepDashboardCalendar(selectedDate, view, 1))}
          >
            <ChevronLeft size={17} />
          </button>
        </div>
      </div>
      <>
        <div className="dashboard-calendar-weekdays" aria-hidden="true">
          {weekdays.map((day) => (
            <span key={day}>{day}</span>
          ))}
        </div>
        <div className="dashboard-calendar-grid" aria-label={title}>
          {cells.map((offsetDay) => {
            const iso = offsetDay >= 0 && offsetDay < days ? shiftDate(range.start, offsetDay) : "";
            const jalali = iso ? displayPersianDate(iso) : undefined;
            const workChips = iso ? dayChips(workCalendar.data, iso, layers) : [];
            return (
              <div
                key={offsetDay}
                className={`dashboard-calendar-day${iso ? "" : " outside"}${iso === today ? " today" : ""}${iso === selectedDate ? " selected" : ""}`}
                role="gridcell"
                tabIndex={iso ? 0 : undefined}
                aria-selected={iso ? iso === selectedDate : undefined}
                onClick={iso ? () => setSelectedDate(iso) : undefined}
                onDoubleClick={
                  iso
                    ? () => {
                        setSelectedDate(iso);
                        setOpenDate(iso);
                      }
                    : undefined
                }
                onKeyDown={
                  iso
                    ? (event) => {
                        if (event.key === "Enter") {
                          event.preventDefault();
                          setSelectedDate(iso);
                          setOpenDate(iso);
                        } else if (event.key === " ") {
                          event.preventDefault();
                          setSelectedDate(iso);
                        }
                      }
                    : undefined
                }
                aria-label={
                  jalali
                    ? `${persianDigits(jalali.jd)} ${persianMonths[jalali.jm - 1]} ${persianDigits(jalali.jy)}`
                    : undefined
                }
              >
                {jalali && (
                  <>
                    <div className="dashboard-calendar-day-heading">
                      <span>{persianDigits(jalali.jd)}</span>
                      {workChips.length > 0 && <small>{persianDigits(workChips.length)} رویداد</small>}
                    </div>
                    {workChips.map((chip) => (
                      <button
                        type="button"
                        className="dashboard-calendar-chip"
                        key={chip.key}
                        title={chip.detail || chip.label}
                        onClick={(event) => {
                          event.stopPropagation();
                          setSelectedDate(iso);
                          setOpenDate(iso);
                        }}
                      >
                        {chip.label}
                      </button>
                    ))}
                  </>
                )}
              </div>
            );
          })}
        </div>
        {workCalendar.isLoading && <p className="dashboard-calendar-status">در حال دریافت رویدادها…</p>}
        {!workCalendar.isLoading && !workCalendar.data?.events.length && (
          <p className="dashboard-calendar-status">رویدادی در این {view === "week" ? "هفته" : "ماه"} ثبت نشده است.</p>
        )}
      </>
      {openDate && (
        <WorkCalendarDayDialog
          company
          date={openDate}
          personId={personId}
          onPersonChange={setPersonId}
          layers={layers}
          onLayersChange={setLayers}
          onClose={() => setOpenDate(null)}
        />
      )}
    </section>
  );
}
