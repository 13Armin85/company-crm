import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router";
import { api, errorMessage } from "../api";
import { useEngineSlug } from "../engine/api";
import { ErrorNotice } from "../error-state";
import { Skeleton } from "../components";

interface Template {
  id: string;
  number: number;
  title: string;
  status: string;
  status_label: string;
  missing: string[];
  warnings: string[];
  can_activate: boolean;
}

interface LetterType {
  code: string;
  title: string;
  group: string;
  description: string;
  state: string;
  version: number;
  leave: boolean;
  ready: boolean;
  create: boolean;
  requester_signature: boolean;
  attachment_required: boolean;
  extensions: string[];
  max_mb: number;
  max_count: number;
  labels: Record<string, string>;
  templates: Template[];
  draft: boolean;
  workflow_number: number | null;
  form_number: number | null;
}

function useTypes(admin: boolean) {
  const slug = useEngineSlug();
  const base = `/api/workspaces/${slug}/correspondence/types/`;
  const query = useQuery({
    queryKey: ["correspondence-types", slug, admin],
    enabled: Boolean(slug),
    queryFn: async ({ signal }): Promise<LetterType[]> =>
      (await api.get(base, { signal, params: { admin: admin ? 1 : 0 } })).data,
  });
  return { ...query, base };
}

export function CreateRequest() {
  const types = useTypes(false);
  if (types.isLoading) return <Skeleton rows={3} />;
  if (types.error) return <ErrorNotice message={errorMessage(types.error, "دریافت نوع درخواست انجام نشد.")} />;
  const groups = new Map<string, LetterType[]>();
  for (const item of types.data || []) {
    if (!item.create) continue;
    const group = item.group || "";
    groups.set(group, [...(groups.get(group) || []), item]);
  }
  return (
    <section className="leave-card correspondence-list">
      <h2>نوع درخواست را انتخاب کنید</h2>
      {Array.from(groups, ([group, items]) => (
        <div key={group}>
          {group && <h3>{group}</h3>}
          <ul>
            {items.map((item) => (
              <li key={item.code}>
                {item.ready ? (
                  <Link to={item.leave ? "/leave-requests" : `/entities/${item.code}/new`}>
                    <strong>{item.title}</strong>
                    <span>{item.description || (item.leave ? "درخواست روزانه یا ساعتی" : "")}</span>
                  </Link>
                ) : (
                  <p>{item.title} · این نوع هنوز آماده نیست</p>
                )}
              </li>
            ))}
          </ul>
        </div>
      ))}
    </section>
  );
}

export function TypesManager() {
  const query = useTypes(true);
  const client = useQueryClient();
  const [chosen, setChosen] = useState<LetterType>();
  const [from, setFrom] = useState("");
  const [drag, setDrag] = useState("");
  const [message, setMessage] = useState("");
  const items = query.data || [];
  const mutation = useMutation({
    mutationFn: async (data: Record<string, unknown> | FormData): Promise<LetterType> => {
      try {
        return (await api.post(query.base, data)).data;
      } catch (error) {
        const messages = (error as { response?: { data?: { confirm_missing?: string[] } } }).response?.data
          ?.confirm_missing;
        if (messages && window.confirm(messages.join("\n") + "\nانتشار با همین جایگاه‌ها را تأیید می‌کنید؟")) {
          return (await api.post(query.base, { ...data, confirm_missing: true })).data;
        }
        throw error;
      }
    },
    onSuccess: async (row) => {
      if (row.code) setChosen(row);
      if (!row.code) setChosen(undefined);
      setMessage("تغییرات ثبت شد.");
      await Promise.all(
        ["correspondence-types", "entity-engine", "workflow"].map((key) =>
          client.invalidateQueries({ queryKey: [key] })
        )
      );
    },
    onError: () => setMessage(""),
  });
  const send = (action: string, data: Record<string, unknown> = {}) =>
    mutation.mutate({ code: chosen?.code, action, ...data });
  const move = (source: string, target: string) => {
    const codes = items.map((item) => item.code);
    if (!codes.includes(source) || source === target) return;
    const index = codes.indexOf(target);
    codes.splice(codes.indexOf(source), 1);
    codes.splice(index, 0, source);
    send("sort", { codes });
  };
  if (query.isLoading) return <Skeleton rows={3} />;
  if (query.error) return <ErrorNotice message={errorMessage(query.error, "دسترسی مدیریت نوع‌ها را بررسی کنید.")} />;
  const sample = query.base + chosen?.code + "/template/";
  return (
    <section className="leave-card crm-letter-admin">
      <h2>تنظیمات مکاتبات داخلی</h2>
      <div className="workflow-actions">
        <button
          type="button"
          className="button"
          onClick={() => {
            setChosen(undefined);
            setFrom("");
            setMessage("");
          }}
        >
          نوع جدید
        </button>
        <button
          type="button"
          className="button"
          onClick={() => {
            setChosen(undefined);
            setFrom("petty-cash");
            setMessage("");
          }}
        >
          کپی نمونهٔ تنخواه
        </button>
      </div>
      <p>برای تغییر ترتیب، نام نوع را بکشید یا از پیکان‌ها استفاده کنید.</p>
      <ol>
        {items.map((item, i) => (
          <li
            key={item.code}
            draggable
            onDragStart={() => setDrag(item.code)}
            onDragOver={(event) => event.preventDefault()}
            onDrop={(event) => {
              event.preventDefault();
              move(drag, item.code);
            }}
          >
            <button
              type="button"
              aria-pressed={chosen?.code === item.code}
              onClick={() => {
                setChosen(item);
                setMessage("");
                mutation.reset();
              }}
            >
              {item.title}
            </button>
            <span>
              {item.group} · {item.state === "active" ? "فعال" : item.state === "draft" ? "پیش‌نویس" : "غیرفعال"} · نسخهٔ{" "}
              {item.version.toLocaleString("fa-IR")}
            </span>
            <button
              type="button"
              disabled={!i}
              aria-label="انتقال به بالا"
              onClick={() => move(item.code, items[i - 1].code)}
            >
              ↑
            </button>
            <button
              type="button"
              disabled={i === items.length - 1}
              aria-label="انتقال به پایین"
              onClick={() => move(item.code, items[i + 1].code)}
            >
              ↓
            </button>
            {!item.leave && (
              <button
                type="button"
                onClick={() => {
                  setFrom(item.code);
                  setChosen(undefined);
                  setMessage("");
                }}
              >
                کپی
              </button>
            )}
          </li>
        ))}
      </ol>
      {!chosen ? (
        <form
          key={from}
          onSubmit={(event) => {
            event.preventDefault();
            const form = new FormData(event.currentTarget);
            send("create", { title: form.get("title"), code: form.get("code"), source: from });
          }}
        >
          <h3>
            {from
              ? "ساخت از روی " +
                (from === "petty-cash" ? "نمونهٔ تنخواه" : items.find((item) => item.code === from)?.title)
              : "تعریف نوع مکاتبه"}
          </h3>
          {from === "petty-cash" && (
            <p>
              فاکتور الزامی است. مبلغ بالای ۱۰۰٬۰۰۰٬۰۰۰ ریال تأیید مالی می‌خواهد. نقش مدیر مالی و سقف مبلغ را پیش از
              انتشار در طراح گردش‌کار بررسی کنید.
            </p>
          )}
          <label>
            عنوان
            <input name="title" defaultValue={from === "petty-cash" ? "تنخواه" : ""} required />
          </label>
          <label>
            کد یکتای انگلیسی
            <input
              dir="ltr"
              name="code"
              placeholder="mission"
              pattern="[a-z][a-z0-9_\-]*"
              defaultValue={from === "petty-cash" ? from : ""}
              required
            />
          </label>
          <button className="button" disabled={mutation.isPending}>
            ساخت پیش‌نویس
          </button>
        </form>
      ) : (
        <>
          <form
            key={chosen.code + chosen.version}
            onSubmit={(event) => {
              event.preventDefault();
              send("configure", { ...chosen });
            }}
          >
            <h3>
              {chosen.title} · {chosen.code}
            </h3>
            <div className="workflow-actions">
              {!chosen.leave && (
                <Link to={`/settings/engine?page=${chosen.code}&tab=layout`}>فرم‌ساز · نسخهٔ {chosen.form_number}</Link>
              )}
              <Link to={`/settings/engine?page=${chosen.code}&tab=workflow`}>
                طراح گردش‌کار · نسخهٔ {chosen.workflow_number}
              </Link>
              {chosen.leave && <Link to="/settings/leave-templates">قالب‌های مرخصی</Link>}
              {!chosen.leave && chosen.draft && chosen.workflow_number && (
                <button type="button" className="button" onClick={() => send("publish")}>
                  انتشار گردش‌کار
                </button>
              )}
            </div>
            {!chosen.leave && (
              <label>
                عنوان
                <input
                  required
                  value={chosen.title}
                  onChange={(event) => setChosen({ ...chosen, title: event.target.value })}
                />
              </label>
            )}
            <label>
              گروه
              <input
                value={chosen.group || ""}
                onChange={(event) => setChosen({ ...chosen, group: event.target.value })}
              />
            </label>
            <label>
              راهنمای بالای فرم
              <textarea
                value={chosen.description || ""}
                onChange={(event) => setChosen({ ...chosen, description: event.target.value })}
              />
            </label>
            {!chosen.leave && (
              <>
                <label>
                  وضعیت
                  <select
                    value={chosen.state}
                    onChange={(event) => setChosen({ ...chosen, state: event.target.value })}
                  >
                    <option value="draft">پیش‌نویس</option>
                    <option value="active">فعال</option>
                    <option value="inactive">غیرفعال</option>
                  </select>
                </label>
                <label>
                  <input
                    type="checkbox"
                    checked={chosen.requester_signature}
                    onChange={(event) => setChosen({ ...chosen, requester_signature: event.target.checked })}
                  />{" "}
                  امضای درخواست‌کننده
                </label>
                <label>
                  <input
                    type="checkbox"
                    checked={chosen.attachment_required}
                    onChange={(event) => setChosen({ ...chosen, attachment_required: event.target.checked })}
                  />{" "}
                  پیوست الزامی
                </label>
                <fieldset>
                  <legend>نوع فایل مجاز</legend>
                  {["pdf", "png", "jpg", "jpeg"].map((ext) => (
                    <label key={ext}>
                      <input
                        type="checkbox"
                        checked={chosen.extensions.includes(ext)}
                        onChange={(event) =>
                          setChosen({
                            ...chosen,
                            extensions: event.target.checked
                              ? [...chosen.extensions, ext]
                              : chosen.extensions.filter((id) => id !== ext),
                          })
                        }
                      />
                      {ext.toUpperCase()}
                    </label>
                  ))}
                </fieldset>
                <label>
                  حداکثر تعداد فایل
                  <input
                    type="number"
                    min={1}
                    max={20}
                    value={chosen.max_count}
                    onChange={(event) => setChosen({ ...chosen, max_count: Number(event.target.value) })}
                  />
                </label>
                <label>
                  حداکثر حجم هر فایل (مگابایت)
                  <input
                    type="number"
                    min={1}
                    max={25}
                    value={chosen.max_mb}
                    onChange={(event) => setChosen({ ...chosen, max_mb: Number(event.target.value) })}
                  />
                </label>
              </>
            )}
            <button className="button" disabled={mutation.isPending}>
              ذخیرهٔ تنظیمات
            </button>
          </form>
          {!chosen.leave && (
            <>
              <h3>قالب چاپ و امضا</h3>
              <details>
                <summary>متغیرهای فرم و امضا</summary>
                <dl>
                  {Object.entries(chosen.labels).map(([key, title]) => (
                    <div key={key}>
                      <dt>{title}</dt>
                      <dd>
                        <code dir="ltr">{"{{" + key + "}}"}</code>
                      </dd>
                    </div>
                  ))}
                </dl>
              </details>
              <a href={sample}>دریافت نمونهٔ Word همین نوع</a>
              <form
                onSubmit={(event) => {
                  event.preventDefault();
                  const body = new FormData(event.currentTarget);
                  body.set("action", "upload");
                  body.set("code", chosen.code);
                  mutation.mutate(body);
                }}
              >
                <label>
                  قالب Word
                  <input type="file" name="file" accept=".docx" required />
                </label>
                <label>
                  انقضای اختیاری (میلادی)
                  <input type="date" name="expires_at" />
                </label>
                <button className="button" disabled={mutation.isPending}>
                  بارگذاری نسخهٔ جدید
                </button>
              </form>
              {chosen.templates.map((template) => (
                <div key={template.id}>
                  <a href={sample + "?template=" + template.id}>
                    نسخهٔ {template.number} · {template.title} · {template.status_label}
                  </a>
                  {[...template.missing, ...template.warnings].map((warning) => (
                    <p role="alert" key={warning}>
                      {warning}
                    </p>
                  ))}
                  {template.can_activate && (
                    <button
                      type="button"
                      className="button"
                      onClick={() => send("activate", { template: template.id })}
                    >
                      فعال کردن
                    </button>
                  )}
                  {template.status === "active" && (
                    <button
                      type="button"
                      className="button"
                      onClick={() => {
                        if (window.confirm("قالب از دسترس امضاهای تازه خارج شود؟"))
                          send("deprecate", { template: template.id });
                      }}
                    >
                      غیرفعال کردن
                    </button>
                  )}
                </div>
              ))}
            </>
          )}
        </>
      )}
      {mutation.error && (
        <ErrorNotice message={errorMessage(mutation.error, "ذخیره انجام نشد. تنظیمات را بررسی کنید.")} />
      )}
      {message && <p role="status">{message}</p>}
    </section>
  );
}
