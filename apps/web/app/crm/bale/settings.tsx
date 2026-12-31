import { useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Bell, Check, Copy, Link2, MessagesSquare, ShieldCheck } from "lucide-react";
import { api } from "../api/client";
import { Button } from "../components";
import { persianDate, toFa } from "../utils";
import { balePath } from "./updates";
import "./settings.css";

type Account = {
  installed: boolean;
  bot_link: string;
  available: boolean;
  can_manage: boolean;
  connected: boolean;
  active: boolean;
  notifications: boolean;
  linked_at: string | null;
  last_seen_at: string | null;
  pending: { label: string; expires_at: string; account_hint: string } | null;
};

type Admin = {
  enabled: boolean;
  share_details: boolean;
  last_poll_at: string | null;
  counts: Record<string, number>;
  connections: Array<{ id: number; user__display_name: string; active: boolean; linked_at: string }>;
  recent: Array<{ id: number; action: string; outcome: string; created_at: string }>;
};
type Challenge = { code: string; expires_at: string };
type Update = { action: "issue" | "confirm" | "pause" | "resume" | "disconnect" | "notifications"; value?: boolean };
type AdminUpdate =
  | { action: "configure"; enabled: boolean; share_details: boolean }
  | { action: "revoke"; id: number }
  | { action: "retry" };

export function BaleSettings({ slug }: { slug: string }) {
  const client = useQueryClient();
  const [challenge, setChallenge] = useState<Challenge>();
  const [confirmDisconnect, setConfirmDisconnect] = useState(false);
  const [copyMessage, setCopyMessage] = useState("");
  const codeInput = useRef<HTMLInputElement>(null);
  const accountKey = ["bale-account", slug];
  const account = useQuery({
    queryKey: accountKey,
    queryFn: async ({ signal }) => (await api.get<Account>(balePath(slug, "account"), { signal })).data,
    enabled: Boolean(slug),
    refetchInterval: (query) => (challenge && !query.state.data?.pending ? 4000 : false),
  });
  const update = useMutation({
    mutationFn: async (payload: Update) =>
      (await api.post<Account | Challenge>(balePath(slug, "account"), payload)).data,
    onSuccess: (data) => {
      if ("code" in data) {
        setCopyMessage("");
        setChallenge(data);
      } else {
        setChallenge(undefined);
        setConfirmDisconnect(false);
        client.setQueryData(accountKey, data);
        void client.invalidateQueries({ queryKey: ["bale-changes", slug] });
      }
    },
  });

  const data = account.data;
  const status = data?.connected ? (data.active ? "متصل" : "متوقف") : "متصل نشده";
  const pairingCommand = challenge ? `/link ${challenge.code}` : "";
  async function copyPairingCommand() {
    try {
      await navigator.clipboard.writeText(pairingCommand);
      setCopyMessage("دستور اتصال کپی شد.");
    } catch {
      codeInput.current?.focus();
      codeInput.current?.select();
      setCopyMessage("دستور انتخاب شد. آن را کپی کنید.");
    }
  }
  return (
    <section className="bale-settings" dir="rtl" aria-labelledby="bale-heading">
      <div className="bale-settings-header">
        <div className="bale-brand-icon">
          <MessagesSquare aria-hidden="true" size={25} />
        </div>
        <div>
          <h2 id="bale-heading">اتصال حساب بله</h2>
          <p>اعلان‌ها، تقویم و مرخصی‌ها در گفت‌وگوی خصوصی بازوی سازمان</p>
        </div>
        {data?.installed && (
          <span className="bale-status" data-active={data.active}>
            {status}
          </span>
        )}
      </div>
      {account.isPending ? <p role="status">در حال خواندن وضعیت اتصال…</p> : null}
      {account.isError ? <p role="alert">وضعیت اتصال خوانده نشد.</p> : null}
      {data && !data.installed ? <p>اتصال بله در این نصب فعال نشده است.</p> : null}
      {data?.installed && !data.available ? <p>اتصال برای این حساب یا فضای کاری در دسترس نیست.</p> : null}
      {data?.connected && (
        <div className="bale-panel">
          <div className="bale-panel-title">
            <Bell aria-hidden="true" size={19} />
            <h3>اعلان‌های سامانه</h3>
          </div>
          <Toggle
            title="دریافت اعلان در گفت‌وگوی خصوصی بله"
            description="بعد از فعال‌سازی، عنوان و متن اعلان‌های مجاز را در خود بله می‌خوانید؛ متن‌های بلند دکمهٔ ادامه دارند."
            checked={data.notifications}
            disabled={!data.available || !data.active || update.isPending}
            onChange={(value) => update.mutate({ action: "notifications", value })}
          />
          {data.last_seen_at && (
            <p className="bale-muted">
              آخرین ارتباط {persianDate(data.last_seen_at, { dateStyle: "short", timeStyle: "short" })}
            </p>
          )}
          <div className="bale-actions">
            {data.bot_link && <BotLink url={data.bot_link} />}
            <Button
              variant="secondary"
              disabled={update.isPending || (!data.available && !data.active)}
              onClick={() => update.mutate({ action: data.active ? "pause" : "resume" })}
            >
              {data.active ? "توقف موقت" : "فعال‌سازی دوباره"}
            </Button>
            {!confirmDisconnect && (
              <Button variant="secondary" disabled={update.isPending} onClick={() => setConfirmDisconnect(true)}>
                قطع اتصال
              </Button>
            )}
            {confirmDisconnect && (
              <>
                <Button variant="secondary" onClick={() => setConfirmDisconnect(false)}>
                  انصراف
                </Button>
                <Button disabled={update.isPending} onClick={() => update.mutate({ action: "disconnect" })}>
                  تأیید قطع اتصال
                </Button>
              </>
            )}
          </div>
        </div>
      )}
      {data?.available && !data.connected && (
        <div className="bale-panel">
          <div className="bale-panel-title">
            <Link2 aria-hidden="true" size={19} />
            <h3>راه‌اندازی اتصال</h3>
          </div>
          <ol className="bale-steps" aria-label="مراحل اتصال">
            <li data-current={!challenge && !data.pending ? "true" : undefined}>
              <span>۱</span> دریافت کد
            </li>
            <li data-current={challenge && !data.pending ? "true" : undefined}>
              <span>۲</span> ارسال در بله
            </li>
            <li data-current={data.pending ? "true" : undefined}>
              <span>۳</span> تأیید در سامانه
            </li>
          </ol>
          {!data.pending && (
            <div className="bale-actions">
              <Button disabled={update.isPending} onClick={() => update.mutate({ action: "issue" })}>
                {challenge ? "دریافت کد تازه" : "دریافت کد اتصال"}
              </Button>
              {data.bot_link && <BotLink url={data.bot_link} />}
            </div>
          )}
          {challenge && !data.pending && (
            <div className="bale-pair-code">
              <label htmlFor="bale-pair-command">این دستور را در گفت‌وگوی خصوصی بازو بفرستید.</label>
              <div className="bale-actions">
                <input ref={codeInput} id="bale-pair-command" readOnly dir="ltr" value={pairingCommand} />
                <Button variant="secondary" onClick={() => void copyPairingCommand()}>
                  <Copy aria-hidden="true" size={16} /> کپی دستور
                </Button>
              </div>
              <p className="bale-muted">
                اعتبار کد تا {persianDate(challenge.expires_at, { hour: "2-digit", minute: "2-digit" })}
              </p>
              {copyMessage && (
                <p className="bale-muted" role="status">
                  {copyMessage}
                </p>
              )}
            </div>
          )}
          {data.pending && (
            <div className="bale-pair-code">
              <p>
                {data.pending.label || "حساب بله"} · پایان شناسه {toFa(data.pending.account_hint)}
              </p>
              <div className="bale-actions">
                <Button disabled={update.isPending} onClick={() => update.mutate({ action: "confirm" })}>
                  <Check aria-hidden="true" size={16} /> تأیید انجام اتصال
                </Button>
                {data.bot_link && <BotLink url={data.bot_link} />}
              </div>
            </div>
          )}
        </div>
      )}
      {update.isError && <p role="alert">تغییر اتصال انجام نشد. دسترسی و اعتبار کد را بررسی کنید.</p>}
      {data?.installed && data.can_manage && <BaleAdmin slug={slug} />}
    </section>
  );
}

function BotLink({ url }: { url: string }) {
  return (
    <a className="bale-link" href={url} target="_blank" rel="noreferrer">
      باز کردن گفت‌وگوی بله <ArrowLeft aria-hidden="true" size={16} />
    </a>
  );
}

function Toggle({
  title,
  description,
  checked,
  disabled,
  onChange,
}: {
  title: string;
  description?: string;
  checked: boolean;
  disabled: boolean;
  onChange: (checked: boolean) => void;
}) {
  return (
    <label className="bale-toggle">
      <span>
        <strong>{title}</strong>
        {description && <small>{description}</small>}
      </span>
      <input
        type="checkbox"
        role="switch"
        aria-label={title}
        checked={checked}
        disabled={disabled}
        onChange={(event) => onChange(event.target.checked)}
      />
    </label>
  );
}

const statusTitles = { pending: "در صف", delivered: "تحویل به بله", skipped: "رد شده توسط سیاست", dead: "شکست ارسال" };
const auditTitles: Record<string, string> = {
  "challenge.issued": "صدور کد اتصال",
  "challenge.claimed": "دریافت کد در بله",
  "binding.confirmed": "تأیید اتصال",
  "binding.revoked": "قطع اتصال",
  "binding.notifications": "تغییر دریافت اعلان",
  "binding.pause": "توقف اتصال",
  "binding.resume": "فعال‌سازی اتصال",
  "admin.revoked": "قطع دسترسی توسط مدیر",
  "admin.configured": "تغییر تنظیمات فضای کاری",
  "admin.deployment_enabled": "فعال‌سازی بازوی سازمان",
  "admin.retry": "ارسال دوبارهٔ اعلان‌ها",
};

function BaleAdmin({ slug }: { slug: string }) {
  const client = useQueryClient();
  const [confirmId, setConfirmId] = useState<number>();
  const queryKey = ["bale-admin", slug];
  const admin = useQuery({
    queryKey,
    queryFn: async ({ signal }) => (await api.get<Admin>(balePath(slug, "admin"), { signal })).data,
  });
  const update = useMutation({
    mutationFn: async (payload: AdminUpdate) => (await api.post<Admin>(balePath(slug, "admin"), payload)).data,
    onSuccess: (result) => {
      setConfirmId(undefined);
      client.setQueryData(queryKey, result);
      void client.invalidateQueries({ queryKey: ["bale-account", slug] });
      void client.invalidateQueries({ queryKey: ["bale-changes", slug] });
    },
  });
  const data = admin.data;
  if (!data) return <p role="status">{admin.isError ? "تنظیمات مدیریتی خوانده نشد." : "در حال خواندن تنظیمات بله…"}</p>;
  return (
    <div className="bale-panel bale-admin">
      <div className="bale-panel-title">
        <ShieldCheck aria-hidden="true" size={19} />
        <h3>مدیریت اتصال در فضای کاری</h3>
      </div>
      <Toggle
        title="فعال‌سازی بله برای فضای کاری"
        checked={data.enabled}
        disabled={update.isPending}
        onChange={(enabled) => update.mutate({ action: "configure", enabled, share_details: data.share_details })}
      />
      <Toggle
        title="نمایش جزئیات در بله"
        description="جزئیات کارها، رویدادهای مجاز و گزارش‌ها در گفت‌وگو نمایش داده می‌شوند. متن اعلان‌های مجاز همیشه در بخش اعلان‌ها قابل خواندن است."
        checked={data.share_details}
        disabled={update.isPending}
        onChange={(share_details) => update.mutate({ action: "configure", enabled: data.enabled, share_details })}
      />
      <p className="bale-muted">
        آخرین دریافت{" "}
        {data.last_poll_at ? persianDate(data.last_poll_at, { timeStyle: "short", dateStyle: "short" }) : "ثبت نشده"}
      </p>
      <dl className="bale-delivery-stats">
        {Object.entries(statusTitles).map(([key, title]) => (
          <div key={key}>
            <dt>{title}</dt>
            <dd>{toFa(data.counts[key] ?? 0)}</dd>
          </div>
        ))}
      </dl>
      {!!data.counts.dead && (
        <Button variant="secondary" disabled={update.isPending} onClick={() => update.mutate({ action: "retry" })}>
          تلاش دوباره برای اعلان‌های ناموفق اخیر
        </Button>
      )}
      {data.connections.map((link) => (
        <div className="bale-connected-row" key={link.id}>
          <span>
            {link.user__display_name || "حساب کاربر"} · {link.active ? "فعال" : "متوقف"}
          </span>
          <Button
            variant="secondary"
            disabled={update.isPending}
            onClick={() =>
              confirmId === link.id ? update.mutate({ action: "revoke", id: link.id }) : setConfirmId(link.id)
            }
          >
            {confirmId === link.id ? "تأیید قطع دسترسی" : "قطع دسترسی"}
          </Button>
        </div>
      ))}
      {data.recent.length > 0 && (
        <details>
          <summary>سابقهٔ اتصال</summary>
          <ul>
            {data.recent.map((event) => (
              <li key={event.id}>
                {auditTitles[event.action] ?? "فعالیت ثبت‌شده"} · {persianDate(event.created_at)}
              </li>
            ))}
          </ul>
        </details>
      )}
      {update.isError && <p role="alert">ذخیرهٔ تنظیمات مدیریتی انجام نشد.</p>}
    </div>
  );
}
