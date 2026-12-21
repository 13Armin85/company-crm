import { Dialog, DialogPanel, DialogTitle } from "@headlessui/react";
import { X } from "lucide-react";
import { useWorkEventDetails } from "../api/work-calendar";
import type { WorkEventView } from "../api/work-calendar";
import { persianDate } from "../utils";
import "../../../styles/event-details.css";

const moment = (value?: string | null) =>
  value ? persianDate(value, { year: "numeric", hour: "2-digit", minute: "2-digit" }) : "ثبت نشده";
const kinds = { meeting: "جلسه", mission: "مأموریت", event: "رویداد" };

export function EventDetailsContent({ event }: { event: WorkEventView }) {
  return (
    <div className="event-details-content">
      <dl>
        <div>
          <dt>عنوان</dt>
          <dd>{event.title}</dd>
        </div>
        <div>
          <dt>نوع</dt>
          <dd>{event.kind ? kinds[event.kind] : "رویداد"}</dd>
        </div>
        <div>
          <dt>وضعیت</dt>
          <dd>{event.status === "cancelled" ? "لغوشده" : "برنامه‌ریزی‌شده"}</dd>
        </div>
        <div>
          <dt>ایجادکننده</dt>
          <dd>{event.creator?.name || "ثبت نشده"}</dd>
        </div>
        <div>
          <dt>تاریخ ایجاد</dt>
          <dd>{moment(event.created_at)}</dd>
        </div>
        <div>
          <dt>شروع رویداد</dt>
          <dd>{moment(event.starts_at)}</dd>
        </div>
        <div>
          <dt>پایان رویداد</dt>
          <dd>{moment(event.ends_at)}</dd>
        </div>
        <div>
          <dt>مدت</dt>
          <dd>
            {event.all_day
              ? "تمام روز"
              : `${Math.round((Date.parse(event.ends_at) - Date.parse(event.starts_at)) / 60000).toLocaleString("fa-IR")} دقیقه`}
          </dd>
        </div>
        <div>
          <dt>شما توسط چه کسی اضافه شدید؟</dt>
          <dd>{event.is_creator ? "شما سازندهٔ این رویداد هستید" : event.added_by?.name || "ثبت نشده"}</dd>
        </div>
        {!event.is_creator && (
          <div>
            <dt>تاریخ اضافه‌شدن شما</dt>
            <dd>{moment(event.added_at)}</dd>
          </div>
        )}
        <div>
          <dt>آخرین ویرایش</dt>
          <dd>
            {moment(event.updated_at)}
            {event.updated_by?.name ? ` — ${event.updated_by.name}` : ""}
          </dd>
        </div>
      </dl>
      <section>
        <h3>توضیحات</h3>
        <p>{event.description || "توضیحی ثبت نشده است."}</p>
      </section>
      {event.private_note && (
        <section>
          <h3>یادداشت</h3>
          <p>{event.private_note}</p>
        </section>
      )}
      {event.cancel_reason && (
        <section>
          <h3>دلیل لغو</h3>
          <p>{event.cancel_reason}</p>
        </section>
      )}
      <section>
        <h3>اعضای رویداد</h3>
        {event.participants?.length ? (
          <ul>
            {event.participants.map((person) => (
              <li key={person.id}>
                <strong>{person.name}</strong>
                <span>
                  اضافه‌شده توسط {person.added_by?.name || "نامشخص"} · {moment(person.added_at)}
                </span>
              </li>
            ))}
          </ul>
        ) : (
          <p>این رویداد فقط برای سازنده است.</p>
        )}
      </section>
      <p className="event-details-privacy">این رویداد فقط برای سازنده و اعضای انتخاب‌شده قابل مشاهده است.</p>
    </div>
  );
}

export function EventDetailsDialog({ eventId, onClose }: { eventId: string; onClose: () => void }) {
  const result = useWorkEventDetails(eventId);
  return (
    <Dialog open onClose={onClose} className="event-details-dialog">
      <div className="event-details-backdrop" aria-hidden="true" />
      <DialogPanel className="event-details-panel" dir="rtl">
        <header>
          <DialogTitle>اطلاعات بیشتر رویداد</DialogTitle>
          <button type="button" onClick={onClose} aria-label="بستن جزئیات رویداد">
            <X size={20} />
          </button>
        </header>
        {result.isFetching ? (
          <p role="status">در حال دریافت جزئیات…</p>
        ) : result.isError || !result.data || result.data.restricted ? (
          <p role="alert">رویداد در دسترس نیست یا اجازهٔ مشاهدهٔ آن را ندارید.</p>
        ) : (
          <EventDetailsContent event={result.data} />
        )}
      </DialogPanel>
    </Dialog>
  );
}
