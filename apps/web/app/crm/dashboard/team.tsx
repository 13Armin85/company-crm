import { ErrorState } from "../error-state";
import "../../../styles/team.css";
import { useEffect, useState } from "react";
import type { CSSProperties } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Dialog, DialogPanel, DialogTitle } from "@headlessui/react";
import {
  Bell,
  Building2,
  CalendarOff,
  Clock3,
  GripVertical,
  LayoutGrid,
  Landmark,
  Network,
  Palette,
  Rows3,
  Search,
  SlidersHorizontal,
  Trash2,
  UsersRound,
  UserRoundMinus,
  X,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { Link } from "react-router";
import { api, errorMessage, useWorkspaceAccess } from "../api";
import { Button, Skeleton } from "../components";
import { useUIStore } from "../store";
import { persianDate, toFa } from "../utils";
import { dashboardUrl, useTeamData } from "./api";
import type { TeamCard } from "./types";

interface TeamRule {
  metric: string;
  op: string;
  value: string | number;
  color: string;
  label: string;
}
interface TeamSettings {
  rules: TeamRule[];
  alert_enabled: boolean;
  alert_minutes: number;
}
const statusNames: Record<string, string> = {
  green: "در حال کار",
  red: "بدون کار",
  gray: "غایب",
  yellow: "زرد",
  orange: "نارنجی",
  blue: "آبی",
};
const dateText = (value: string | null) =>
  value ? persianDate(value, { year: "numeric", hour: "2-digit" }) : "ثبت نشده";
const elapsed = (value: string | null) => {
  if (!value || !Number.isFinite(Date.parse(value))) return "زمان شروع ثبت نشده";
  const minutes = Math.max(0, Math.floor((Date.now() - new Date(value).getTime()) / 60000));
  return minutes < 60 ? `${toFa(minutes)} دقیقه` : `${toFa(Math.floor(minutes / 60))} ساعت`;
};

export function TeamFilterPills({
  label,
  all,
  value,
  options,
  onChange,
  variant = "teams",
  allIcon,
}: {
  label: string;
  all: string;
  value: string;
  options: { id: string; name: string; icon?: LucideIcon }[];
  onChange: (value: string) => void;
  variant?: "availability" | "teams";
  allIcon?: LucideIcon;
}) {
  return (
    <div className="team-filter-pills" role="group" aria-label={label} data-variant={variant}>
      {[{ id: "", name: all, icon: allIcon }, ...options].map((option) => {
        const Icon = option.icon;
        return (
          <button key={option.id} type="button" aria-pressed={value === option.id} onClick={() => onChange(option.id)}>
            {Icon && <Icon size={16} aria-hidden="true" />}
            <span>{option.name}</span>
          </button>
        );
      })}
    </div>
  );
}

export function TeamWidget() {
  const slug = useUIStore((state) => state.workspaceSlug) || "";
  const toast = useUIStore((state) => state.toast);
  const { data: access } = useWorkspaceAccess();
  const client = useQueryClient();
  const [descendants, setDescendants] = useState(false);
  const [search, setSearch] = useState("");
  const [unit, setUnit] = useState("");
  const [project, setProject] = useState("");
  const [role, setRole] = useState("");
  const [group, setGroup] = useState("");
  const [status, setStatus] = useState("");
  const [availability, setAvailability] = useState("");
  const [sort, setSort] = useState("name");
  const [view, setView] = useState<"cards" | "tree">("cards");
  const [compact, setCompact] = useState(false);
  const [selected, setSelected] = useState("");
  const [rulesOpen, setRulesOpen] = useState(false);
  const [rules, setRules] = useState<TeamRule[]>([]);
  const [rulePreview, setRulePreview] = useState<Record<string, { color: string; label: string }>>({});
  const data = useTeamData({ descendants, search, unit, role, group, status, availability, sort, project });
  const settings = useQuery({
    queryKey: ["dashboard-team-settings", slug],
    enabled: Boolean(slug),
    queryFn: async (): Promise<TeamSettings> => (await api.get(`${dashboardUrl(slug)}team/settings/`)).data,
  });
  const details = useQuery({
    queryKey: ["dashboard-team-detail", slug, selected, project],
    enabled: Boolean(slug && selected),
    retry: false,
    queryFn: async ({
      signal,
    }): Promise<{
      card: TeamCard;
      week_activity: Record<string, number>;
      hours_logged: number | null;
    }> =>
      (
        await api.get(`${dashboardUrl(slug)}team/members/${selected}/`, {
          signal,
          params: { project: project || undefined },
        })
      ).data,
  });
  useEffect(() => {
    if (settings.data) setRules(settings.data.rules);
  }, [settings.data]);
  useEffect(() => {
    if (!rulesOpen || !slug) return;
    const timer = window.setTimeout(() => {
      api
        .post(`${dashboardUrl(slug)}team/settings/`, { rules })
        // eslint-disable-next-line promise/always-return -- the preview only updates state.
        .then((response) => {
          setRulePreview(
            Object.fromEntries(
              response.data.cards.map((item: { id: string; color: string; label: string }) => [
                item.id,
                { color: item.color, label: item.label },
              ])
            )
          );
        })
        .catch(() => setRulePreview({}));
    }, 400);
    return () => window.clearTimeout(timer);
  }, [rulesOpen, rules, slug]);
  const cards = data.data?.cards || [];
  const statusSummary = Object.entries(data.data?.summary || {});
  const totalMembers = statusSummary.reduce((total, [, count]) => total + Number(count), 0);
  const trayTasks = [...new Map(cards.flatMap((card) => card.active_tasks).map((task) => [task.id, task])).values()];
  async function assign(card: TeamCard, taskId: string, confirmed = false) {
    if (!access?.can("Dashboard.Team.Assign")) return;
    try {
      await api.post(`${dashboardUrl(slug)}team/members/${card.id}/assign/`, {
        task_id: taskId,
        confirm_absent: confirmed,
      });
      toast("کار ارجاع شد", "success");
      await client.invalidateQueries({ queryKey: ["dashboard-team", slug] });
    } catch (error) {
      const reply = error as {
        response?: { status?: number; data?: { warning?: string; substitute?: { name: string } } };
      };
      if (reply.response?.status === 409 && !confirmed) {
        if (
          confirm(
            `${reply.response.data?.warning || "فرد غایب است"}\nجانشین: ${reply.response.data?.substitute?.name || "تعریف نشده"}\nبا این حال ارجاع شود؟`
          )
        )
          await assign(card, taskId, true);
      } else toast(errorMessage(error, "ارجاع انجام نشد"), "error");
    }
  }
  async function remind(card: TeamCard) {
    try {
      await api.post(`${dashboardUrl(slug)}team/members/${card.id}/remind/`, {});
      toast("یادآور ارسال شد", "success");
    } catch (error) {
      toast(errorMessage(error, "یادآور ارسال نشد"), "error");
    }
  }
  async function saveRules() {
    try {
      await api.put(`${dashboardUrl(slug)}team/settings/`, { rules });
      await client.invalidateQueries({ queryKey: ["dashboard-team", slug] });
      setRulePreview({});
      setRulesOpen(false);
      toast("قواعد ذخیره شد", "success");
    } catch (error) {
      toast(errorMessage(error, "ذخیره قواعد انجام نشد"), "error");
    }
  }
  async function toggleAlerts() {
    try {
      await api.put(`${dashboardUrl(slug)}team/settings/`, { alert_enabled: !settings.data?.alert_enabled });
      await settings.refetch();
      toast("تنظیم هشدار ذخیره شد", "success");
    } catch (error) {
      toast(errorMessage(error, "تغییر هشدار انجام نشد"), "error");
    }
  }
  if (data.isLoading)
    return (
      <div className="dashboard-widget-skeleton">
        <span />
        <span />
        <span />
      </div>
    );
  if (data.isError)
    return (
      <ErrorState message={errorMessage(data.error, "دریافت تیم انجام نشد")} onRetry={() => void data.refetch()} />
    );
  return (
    <div className="dashboard-team team-v2">
      <div className="team-filters">
        <TeamFilterPills
          label="وضعیت کاری افراد"
          all="همه افراد"
          allIcon={UsersRound}
          variant="availability"
          value={availability}
          onChange={setAvailability}
          options={[{ id: "idle", name: "افراد بدون کار", icon: UserRoundMinus }]}
        />
        <TeamFilterPills
          label="گروه تیم"
          all="همه"
          allIcon={UsersRound}
          value={group}
          onChange={setGroup}
          options={(
            data.data?.filters?.tabs ?? [
              { id: "urban", name: "برنامه نویسان شهرسازی" },
              { id: "finance", name: "برنامه نویسان مالی اداری" },
            ]
          )
            .filter((tab) => tab.id)
            .map(({ id, name }) => ({ id, name, icon: id === "urban" ? Building2 : Landmark }))}
        />
      </div>
      <p className="team-summary">
        {toFa(totalMembers)} عضو ·{" "}
        {statusSummary.map(([color, count]) => `${statusNames[color] || color}: ${toFa(Number(count))}`).join(" · ")}
      </p>
      <div className="team-toolbar">
        <div className="team-toolbar-filters">
          <label className="team-search">
            <Search size={15} aria-hidden="true" />
            <span className="sr-only">جستجوی نام</span>
            <input placeholder="جستجوی عضو…" value={search} onChange={(event) => setSearch(event.target.value)} />
          </label>
        </div>
        <div className="team-toolbar-actions">
          <div className="team-segment" role="group" aria-label="نوع نمایش">
            <button type="button" aria-pressed={view === "cards"} onClick={() => setView("cards")} title="نمای کارت">
              <LayoutGrid size={15} aria-hidden="true" />
              <span>کارت</span>
            </button>
            <button type="button" aria-pressed={view === "tree"} onClick={() => setView("tree")} title="نمای درختی">
              <Network size={15} aria-hidden="true" />
              <span>درختی</span>
            </button>
          </div>
          <button
            type="button"
            className="team-icon-toggle"
            aria-pressed={compact}
            onClick={() => setCompact(!compact)}
            title={compact ? "نمایش کارت کامل" : "نمایش کارت فشرده"}
            aria-label={compact ? "نمایش کارت کامل" : "نمایش کارت فشرده"}
          >
            <Rows3 size={16} aria-hidden="true" />
          </button>
          <details className="team-more">
            <summary>
              <SlidersHorizontal size={15} aria-hidden="true" />
              تنظیمات
            </summary>
            <div className="team-more-panel">
              <label>
                پروژه{" "}
                <select value={project} onChange={(event) => setProject(event.target.value)}>
                  <option value="">همه پروژه‌ها</option>
                  {data.data?.filters?.projects.map((row) => (
                    <option key={row.id} value={row.id}>
                      {row.name}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                واحد{" "}
                <select value={unit} onChange={(event) => setUnit(event.target.value)}>
                  <option value="">همه واحدها</option>
                  {data.data?.filters?.units.map((row) => (
                    <option key={row.id} value={row.id}>
                      {row.name}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                نقش{" "}
                <select value={role} onChange={(event) => setRole(event.target.value)}>
                  <option value="">همه نقش‌ها</option>
                  {data.data?.filters?.roles.map((row) => (
                    <option key={row.id} value={row.id}>
                      {row.name}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                وضعیت{" "}
                <select aria-label="فیلتر وضعیت" value={status} onChange={(event) => setStatus(event.target.value)}>
                  <option value="">همه وضعیت‌ها</option>
                  {Object.entries(statusNames).map(([id, name]) => (
                    <option key={id} value={id}>
                      {name}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                مرتب‌سازی{" "}
                <select value={sort} onChange={(event) => setSort(event.target.value)}>
                  <option value="name">نام</option>
                  <option value="workload">بار کاری</option>
                </select>
              </label>

              <label className="team-check">
                <input
                  type="checkbox"
                  checked={descendants}
                  onChange={(event) => setDescendants(event.target.checked)}
                />
                نمایش همه زیرمجموعه‌ها
              </label>
              <label className="team-check">
                <input type="checkbox" checked={Boolean(settings.data?.alert_enabled)} onChange={toggleAlerts} />
                هشدار برای اعضای بدون کار
              </label>
              <label className="team-alert-minutes">
                <span>هشدار پس از</span>
                <input
                  aria-label="دقیقه هشدار"
                  type="number"
                  min={5}
                  max={480}
                  defaultValue={settings.data?.alert_minutes || 30}
                  key={settings.data?.alert_minutes}
                  onBlur={async (event) => {
                    try {
                      await api.put(`${dashboardUrl(slug)}team/settings/`, {
                        alert_minutes: Number(event.target.value),
                      });
                      await settings.refetch();
                      toast("فاصله هشدار ذخیره شد", "success");
                    } catch (error) {
                      toast(errorMessage(error, "تنظیم هشدار انجام نشد"), "error");
                    }
                  }}
                />
                <span>دقیقه</span>
              </label>
              <small>هشدارها فقط در ساعت کاری ۸ تا ۱۶ ارسال می‌شوند.</small>
              {access?.can("Dashboard.Team.Rules") && (
                <Button variant="secondary" icon={Palette} onClick={() => setRulesOpen(true)}>
                  قواعد رنگ وضعیت
                </Button>
              )}
            </div>
          </details>
        </div>
      </div>
      {trayTasks.length > 0 && (
        <div className="team-tray">
          <span className="team-tray-hint">
            <GripVertical size={14} aria-hidden="true" />
            برای ارجاع، کار را روی کارت فرد بکشید
          </span>
          <div className="team-tray-list">
            {trayTasks.map((task) => (
              <span
                key={task.id}
                draggable
                onDragStart={(event) => event.dataTransfer.setData("task-id", task.id)}
                title={task.title}
              >
                <small>{task.number}</small>
                {task.title}
              </span>
            ))}
          </div>
        </div>
      )}
      {cards.length ? (
        <div className={`team-grid ${view === "tree" ? "tree" : ""} ${compact ? "compact" : ""}`}>
          {cards.map((card) => {
            const color = rulePreview[card.id]?.color || card.color;
            const workload = Math.min(100, Math.max(0, card.workload_percent));
            return (
              <article
                key={card.id}
                // eslint-disable-next-line jsx-a11y/prefer-tag-over-role -- the card contains its own links.
                role="button"
                tabIndex={0}
                aria-label={`جزئیات ${card.name}`}
                style={{ "--unit-depth": card.unit_depth } as CSSProperties}
                className={`team-member team-${color}`}
                onClick={() => setSelected(card.id)}
                onKeyDown={(event) => {
                  if (event.target === event.currentTarget && (event.key === "Enter" || event.key === " ")) {
                    event.preventDefault();
                    setSelected(card.id);
                  }
                }}
                onDragOver={(event) => event.preventDefault()}
                onDrop={(event) => {
                  const taskId = event.dataTransfer.getData("task-id");
                  if (taskId) assign(card, taskId);
                }}
              >
                <header className="team-member-head">
                  <span className="team-member-avatar">
                    {card.avatar ? <img src={card.avatar} alt="" /> : card.name.slice(0, 1)}
                    <i
                      className={`team-presence ${card.presence === "absent" ? "is-absent" : ""}`}
                      aria-hidden="true"
                    />
                  </span>
                  <div className="team-member-id">
                    <strong>{card.name}</strong>
                    <small>
                      {[card.position, view === "tree" ? card.unit_path : card.unit].filter(Boolean).join(" · ")}
                    </small>
                  </div>
                  <span className="team-member-status">{rulePreview[card.id]?.label || card.label}</span>
                </header>
                {!compact && (
                  <>
                    <dl className="team-member-stats">
                      <div>
                        <dt>باز</dt>
                        <dd>{toFa(card.open_count)}</dd>
                      </div>
                      <div className={card.in_progress_count ? "is-active" : ""}>
                        <dt>در حال انجام</dt>
                        <dd>{toFa(card.in_progress_count)}</dd>
                      </div>
                      <div className={card.overdue_count ? "is-late" : ""}>
                        <dt>تأخیری</dt>
                        <dd>{toFa(card.overdue_count)}</dd>
                      </div>
                    </dl>
                    <div className="team-member-load">
                      <div>
                        <span>بار کاری</span>
                        <b>{toFa(workload)}٪</b>
                      </div>
                      <div
                        className="team-member-bar"
                        role="progressbar"
                        aria-label="بار کاری"
                        aria-valuenow={workload}
                        aria-valuemin={0}
                        aria-valuemax={100}
                      >
                        <i style={{ width: `${workload}%` }} />
                      </div>
                    </div>
                    <div className="team-member-tasks">
                      <div className="team-member-tasks-heading">
                        <span>کارهای در حال انجام</span>
                        <b>{toFa(card.in_progress_count)}</b>
                      </div>
                      {card.active_tasks.length ? (
                        <>
                          {card.active_tasks.slice(0, 3).map((task) => (
                            <Link
                              key={task.id}
                              to={`/edit/ticket/${task.id}`}
                              onClick={(event) => event.stopPropagation()}
                            >
                              <span>{task.title}</span>
                              <small>{elapsed(task.started_at)}</small>
                            </Link>
                          ))}
                          {card.in_progress_count > Math.min(3, card.active_tasks.length) && (
                            <small className="team-member-more">
                              و {toFa(card.in_progress_count - Math.min(3, card.active_tasks.length))} کار دیگر؛ مشاهده
                              در جزئیات
                            </small>
                          )}
                        </>
                      ) : (
                        <p className="team-member-idle">
                          {card.in_progress_count
                            ? "جزئیات کارهای در حال انجام در دسترس شما نیست."
                            : "کار در حال انجامی ندارد"}
                        </p>
                      )}
                    </div>
                    {card.presence === "absent" && (
                      <p className="team-member-absence">
                        <CalendarOff size={14} aria-hidden="true" />
                        <span>
                          {card.reason || "غیبت ثبت‌شده"} · بازگشت {dateText(card.return_at)}
                          {card.substitute?.name ? ` · جانشین: ${card.substitute.name}` : ""}
                        </span>
                      </p>
                    )}
                    <footer className="team-member-foot">
                      <Clock3 size={13} aria-hidden="true" />
                      آخرین فعالیت: {dateText(card.last_activity)}
                    </footer>
                  </>
                )}
              </article>
            );
          })}
        </div>
      ) : (
        <div className="team-empty">
          <UsersRound size={24} aria-hidden="true" />
          <strong>{data.data?.empty || "عضوی با این فیلترها پیدا نشد"}</strong>
          {(search || unit || role || group || status) && (
            <Button
              variant="secondary"
              onClick={() => {
                setSearch("");
                setUnit("");
                setRole("");
                setGroup("");
                setStatus("");
              }}
            >
              پاک کردن فیلترها
            </Button>
          )}
        </div>
      )}
      {selected && (
        <Dialog open onClose={() => setSelected("")} className="dashboard-overlay" dir="rtl">
          <DialogPanel className="dashboard-drawer team-detail-drawer">
            <header>
              <DialogTitle as="h2">{details.data?.card.name || "جزئیات عضو"}</DialogTitle>
              <button onClick={() => setSelected("")} aria-label="بستن">
                <X />
              </button>
            </header>
            {details.isError ? (
              <div role="alert" className="team-detail-section">
                <p>{errorMessage(details.error, "دریافت جزئیات عضو انجام نشد. فهرست کارت‌ها را تازه‌سازی کنید.")}</p>
                <Button variant="secondary" onClick={() => void details.refetch()}>
                  تلاش دوباره
                </Button>
              </div>
            ) : details.isLoading ? (
              <div role="status" aria-label="در حال دریافت جزئیات عضو">
                <Skeleton rows={4} />
              </div>
            ) : (
              details.data && (
                <>
                  <div className="team-detail-intro">
                    <span className="team-detail-avatar">
                      {details.data.card.avatar ? (
                        <img src={details.data.card.avatar} alt="" />
                      ) : (
                        details.data.card.name.slice(0, 1)
                      )}
                    </span>
                    <div>
                      <strong>{details.data.card.name}</strong>
                      <span>{[details.data.card.position, details.data.card.unit].filter(Boolean).join(" · ")}</span>
                    </div>
                    <span className={`team-detail-status team-${details.data.card.color}`}>
                      {details.data.card.label}
                    </span>
                  </div>
                  <dl className="team-detail-stats">
                    <div>
                      <dt>کار باز</dt>
                      <dd>{toFa(details.data.card.open_count)}</dd>
                    </div>
                    <div>
                      <dt>در حال انجام</dt>
                      <dd>{toFa(details.data.card.in_progress_count)}</dd>
                    </div>
                    <div>
                      <dt>تأخیری</dt>
                      <dd>{toFa(details.data.card.overdue_count)}</dd>
                    </div>
                  </dl>
                  <section className="team-detail-section">
                    <h3>کارهای در حال انجام</h3>
                    {details.data.card.active_tasks.length ? (
                      <div className="team-detail-task-list">
                        {details.data.card.active_tasks.map((task) => (
                          <Link key={task.id} to={`/edit/ticket/${task.id}`}>
                            <small>{task.number}</small>
                            <span>{task.title}</span>
                          </Link>
                        ))}
                      </div>
                    ) : (
                      <p className="team-detail-muted">
                        {details.data.card.in_progress_count
                          ? "جزئیات کارهای در حال انجام در دسترس شما نیست."
                          : "کاری در حال انجام نیست."}
                      </p>
                    )}
                  </section>
                  {access?.can("Dashboard.Team.Rules") && (
                    <label className="team-detail-capacity">
                      ظرفیت کار
                      <input
                        type="number"
                        min={1}
                        max={1000}
                        defaultValue={details.data.card.capacity}
                        key={details.data.card.id}
                        onBlur={async (event) => {
                          try {
                            await api.patch(`${dashboardUrl(slug)}team/members/${details.data!.card.id}/`, {
                              capacity: Number(event.target.value),
                            });
                            await client.invalidateQueries({ queryKey: ["dashboard-team", slug] });
                            toast("ظرفیت ذخیره شد", "success");
                          } catch (error) {
                            toast(errorMessage(error, "ذخیره ظرفیت انجام نشد"), "error");
                          }
                        }}
                      />
                    </label>
                  )}
                  <div className="team-detail-meta">
                    <span>
                      ساعت‌های ثبت‌شده:{" "}
                      {details.data.hours_logged == null ? "داده‌ای موجود نیست" : toFa(details.data.hours_logged)}
                    </span>
                    <span>آخرین فعالیت: {dateText(details.data.card.last_activity)}</span>
                  </div>
                  <section className="team-detail-section">
                    <h3>فعالیت هفته</h3>
                    <div className="dashboard-week team-detail-week">
                      {Object.entries(details.data.week_activity).map(([day, count]) => (
                        <span key={day}>
                          {persianDate(day, { year: "numeric" })}: {toFa(count)}
                        </span>
                      ))}
                    </div>
                  </section>
                  <div className="dashboard-detail-actions team-detail-actions">
                    <Link to="/my-work">ارجاع کار جدید</Link>
                    <Link to="/calendar">تقویم و مرخصی‌ها</Link>
                    <Link to="/organization">جانشین</Link>
                    {access?.can("Dashboard.Team.Remind") && (
                      <Button variant="secondary" icon={Bell} onClick={() => remind(details.data!.card)}>
                        یادآوری
                      </Button>
                    )}
                  </div>
                </>
              )
            )}
          </DialogPanel>
        </Dialog>
      )}
      {rulesOpen && (
        <div className="dashboard-overlay" role="presentation" onMouseDown={() => setRulesOpen(false)}>
          <aside className="dashboard-drawer" onMouseDown={(event) => event.stopPropagation()}>
            <header>
              <h2>قواعد رنگ کارت</h2>
              <button onClick={() => setRulesOpen(false)} aria-label="بستن">
                <X />
              </button>
            </header>
            <p>اولین قاعدهٔ برقرار رنگ کارت را تعیین می‌کند. ترتیب را با کشیدن تغییر دهید.</p>
            {rules.map((rule, index) => (
              <div
                className="dashboard-rule"
                // eslint-disable-next-line react/no-array-index-key -- rule order is the identity while dragging.
                key={index}
                draggable
                onDragStart={(event) => event.dataTransfer.setData("rule-index", String(index))}
                onDragOver={(event) => event.preventDefault()}
                onDrop={(event) => {
                  const from = Number(event.dataTransfer.getData("rule-index"));
                  if (from === index || from < 0) return;
                  const copy = [...rules];
                  const [item] = copy.splice(from, 1);
                  copy.splice(index, 0, item);
                  setRules(copy);
                }}
              >
                <GripVertical size={16} />
                <select
                  aria-label="منبع قاعده"
                  value={rule.metric}
                  onChange={(event) =>
                    setRules((current) =>
                      current.map((item, n) => (n === index ? { ...item, metric: event.target.value } : item))
                    )
                  }
                >
                  <option value="presence">حضور</option>
                  <option value="in_progress">کار در حال انجام</option>
                  <option value="overdue">کار تأخیری</option>
                  <option value="inactive_hours">ساعت بدون فعالیت</option>
                  <option value="workload">بار کاری</option>
                </select>
                <select
                  aria-label="عملگر قاعده"
                  value={rule.op}
                  onChange={(event) =>
                    setRules((current) =>
                      current.map((item, n) => (n === index ? { ...item, op: event.target.value } : item))
                    )
                  }
                >
                  <option value="eq">برابر</option>
                  <option value="gt">بیشتر از</option>
                  <option value="gte">حداقل</option>
                  <option value="lt">کمتر از</option>
                </select>
                <input
                  aria-label="مقدار قاعده"
                  value={String(rule.value)}
                  onChange={(event) =>
                    setRules((current) =>
                      current.map((item, n) =>
                        n === index
                          ? {
                              ...item,
                              value: item.metric === "presence" ? event.target.value : Number(event.target.value),
                            }
                          : item
                      )
                    )
                  }
                />
                <select
                  aria-label="رنگ قاعده"
                  value={rule.color}
                  onChange={(event) =>
                    setRules((current) =>
                      current.map((item, n) => (n === index ? { ...item, color: event.target.value } : item))
                    )
                  }
                >
                  <option value="yellow">زرد</option>
                  <option value="green">سبز</option>
                  <option value="red">قرمز</option>
                  <option value="gray">خاکستری</option>
                  <option value="orange">نارنجی</option>
                  <option value="blue">آبی</option>
                </select>
                <input
                  aria-label="برچسب قاعده"
                  value={rule.label}
                  onChange={(event) =>
                    setRules((current) =>
                      current.map((item, n) => (n === index ? { ...item, label: event.target.value } : item))
                    )
                  }
                />
                <button
                  aria-label="حذف قاعده"
                  onClick={() => setRules((current) => current.filter((_, n) => n !== index))}
                >
                  <Trash2 size={16} />
                </button>
              </div>
            ))}
            <Button
              variant="secondary"
              onClick={() =>
                setRules((current) => [
                  ...current,
                  { metric: "inactive_hours", op: "gt", value: 3, color: "yellow", label: "بدون فعالیت" },
                ])
              }
            >
              قاعده جدید
            </Button>
            <div className="dashboard-rule-actions">
              <Button
                variant="secondary"
                onClick={async () => {
                  try {
                    const response = await api.post(`${dashboardUrl(slug)}team/settings/`, { rules });
                    setRulePreview(
                      Object.fromEntries(
                        response.data.cards.map((item: { id: string; color: string; label: string }) => [
                          item.id,
                          { color: item.color, label: item.label },
                        ])
                      )
                    );
                    toast(`پیش‌نمایش با داده واقعی: ${response.data.cards.length} کارت`, "info");
                  } catch (error) {
                    toast(errorMessage(error, "پیش‌نمایش انجام نشد"), "error");
                  }
                }}
              >
                پیش‌نمایش زنده
              </Button>
              <Button onClick={saveRules}>ذخیره</Button>
            </div>
          </aside>
        </div>
      )}
    </div>
  );
}
