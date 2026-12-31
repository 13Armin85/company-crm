import { useEffect, useId, useRef, useState } from "react";
import { PwaInstallPanel } from "../../pwa/provider";
import { BaleSettings } from "../bale/settings";
import {
  Bell,
  Building2,
  Check,
  ChevronLeft,
  ImagePlus,
  Camera,
  LoaderCircle,
  LogOut,
  Download,
  Monitor,
  MessageSquareText,
  Moon,
  Palette,
  Save,
  Shield,
  Sun,
  Trash2,
  UserCircle,
  Users,
} from "lucide-react";
import type { FormEvent } from "react";
import { Link, useSearchParams } from "react-router";
import { Avatar, Button, PageHeader } from "../components";
import {
  useAppearance,
  useChangePassword,
  useCurrentUser,
  useNotificationPreferences,
  useSignOut,
  useUpdateAppearance,
  useUpdateNotificationPreferences,
  useUpdateUserProfile,
  useUpdateWorkspace,
  useSelectWorkspace,
  useUploadAvatar,
  useRemoveAvatar,
  useWorkspaceAccess,
  useWorkspaces,
} from "../api";
import { useUIStore } from "../store";
import { AccessModal } from "../access/components";
import { AccessAuditPanel } from "../access/audit";
import type { ThemeMode } from "../store";
import type { FormValues } from "@plane/ui";
import { PasswordInput } from "@plane/ui";
import { SurfaceForm, SurfaceFields } from "../engine/surface";

const settingsNav = [
  { id: "application", label: "نصب برنامه", icon: Download },
  { id: "profile", label: "پروفایل من", icon: UserCircle },
  { id: "general", label: "عمومی", icon: Building2 },
  { id: "members", label: "اعضا و دسترسی", icon: Users },
  { id: "access-log", label: "لاگ دسترسی‌ها", icon: Shield },
  { id: "notifications", label: "اعلان‌ها", icon: Bell },
  { id: "sms", label: "پنل پیامکی", icon: MessageSquareText },
  { id: "bale", label: "اتصال بله", icon: MessageSquareText },
  { id: "security", label: "امنیت", icon: Shield },
];
const themes: { id: ThemeMode; label: string; description: string; icon: typeof Sun }[] = [
  { id: "light", label: "روشن", description: "فضای روشن و شفاف", icon: Sun },
  { id: "dark", label: "تیره", description: "مناسب محیط کم‌نور", icon: Moon },
  { id: "system", label: "سیستم", description: "هماهنگ با دستگاه", icon: Monitor },
];
const accents = ["#2A4BD0", "#0E7490", "#0F766E", "#6D4BD6", "#BE185D"];
export default function SettingsPage() {
  const [params, setParams] = useSearchParams();
  const [section, setSection] = useState(params.get("section") || "general");
  const theme = useUIStore((state) => state.theme);
  const setTheme = useUIStore((state) => state.setTheme);
  const density = useUIStore((state) => state.density);
  const setDensity = useUIStore((state) => state.setDensity);
  const workspaceSlug = useUIStore((state) => state.workspaceSlug) ?? "";
  const { data: workspaces = [] } = useWorkspaces();
  const workspace = workspaces.find((item) => item.slug === workspaceSlug);
  const [workspaceName, setWorkspaceName] = useState("");
  const [workspaceExtra, setWorkspaceExtra] = useState<FormValues>();
  const [notificationExtra, setNotificationExtra] = useState<FormValues>();
  const [appearanceExtra, setAppearanceExtra] = useState<FormValues>();
  const { data: currentUser } = useCurrentUser();
  const updateWorkspace = useUpdateWorkspace(workspaceSlug);
  const selectWorkspace = useSelectWorkspace();
  const { data: access } = useWorkspaceAccess();
  const canManage = access?.can("User.View") === true;
  const { data: savedAppearance } = useAppearance();
  const updateAppearance = useUpdateAppearance();
  const { data: notificationPreferences } = useNotificationPreferences();
  const updateNotifications = useUpdateNotificationPreferences();
  const [accent, setAccent] = useState("#2A4BD0");
  useEffect(() => {
    const requestedSection = params.get("section");
    if (requestedSection && settingsNav.some((item) => item.id === requestedSection)) setSection(requestedSection);
  }, [params]);
  useEffect(() => {
    document.documentElement.style.setProperty("--accent", accent);
  }, [accent]);
  useEffect(() => {
    if (savedAppearance) setAccent(savedAppearance.accent);
  }, [savedAppearance]);
  useEffect(() => setWorkspaceName(workspace?.name ?? ""), [workspace?.name]);
  useEffect(() => {
    if (access && !canManage && section === "members") setSection("profile");
  }, [access, canManage, section]);
  return (
    <div>
      <PageHeader
        eyebrow="فضای کاری"
        title="تنظیمات"
        description="فضای کاری و تجربه شخصی خود را مدیریت کنید"
        actions={
          access?.can("Workspace.Edit") && section === "general" ? (
            <Button
              icon={Save}
              onClick={() =>
                workspaceName.trim() && updateWorkspace.mutate({ name: workspaceName, custom_values: workspaceExtra })
              }
              disabled={!workspaceSlug || updateWorkspace.isPending}
            >
              ذخیره تغییرات
            </Button>
          ) : undefined
        }
      />
      <div className="settings-layout">
        <aside className="settings-nav">
          {(access?.is_admin || access?.can("FormDesigner.Access")) &&
            [
              "EntityType.View",
              "Lookup.View",
              "Field.View",
              "FormDesigner.View",
              "UniqueRule.Manage",
              "NumberingRule.Manage",
              "Relation.View",
              "View.Official.Manage",
              "Config.Import",
              "Config.Export",
            ].some((code) => access?.can(code)) && (
              <Link className="button button-secondary" to="/settings/engine">
                طراحی فرم‌ها و جدول‌ها
              </Link>
            )}
          {settingsNav
            .filter(
              (item) =>
                (item.id !== "members" || canManage) &&
                (item.id !== "access-log" || access?.is_admin) &&
                (item.id !== "sms" || access?.can("Workspace.Edit"))
            )
            .map(({ id, label, icon: Icon }) => (
              <button
                key={id}
                className={section === id ? "active" : ""}
                onClick={() => {
                  setSection(id);
                  setParams(
                    (current) => {
                      const next = new URLSearchParams(current);
                      next.set("section", id);
                      return next;
                    },
                    { replace: true }
                  );
                }}
              >
                <Icon size={18} />
                <span>{label}</span>
                <ChevronLeft size={15} />
              </button>
            ))}
        </aside>
        <main className="settings-main">
          {section === "application" ? (
            <PwaInstallPanel />
          ) : section === "access-log" ? (
            <AccessAuditPanel />
          ) : section === "profile" ? (
            <ProfileSettings />
          ) : section === "members" && canManage ? (
            <section className="settings-section settings-connected">
              <Users size={28} />
              <div>
                <h2>اعضا و دسترسی‌ها</h2>
                <p>دعوت اعضا، تغییر نقش و حذف دسترسی در صفحه مدیریت تیم انجام می‌شود.</p>
                <Link className="button button-primary" to="/team">
                  مدیریت اعضا
                </Link>
              </div>
            </section>
          ) : section === "bale" ? (
            <BaleSettings key={workspaceSlug} slug={workspaceSlug} />
          ) : section === "sms" && access?.can("Workspace.Edit") ? (
            <section className="settings-section" dir="rtl">
              <header>
                <div>
                  <h2>پنل پیامکی</h2>
                  <p>
                    ارائه‌دهندهٔ پیامک هنوز انتخاب نشده است. ارسال واقعی، آزمون اتصال و ورود مشخصات پنل فعلاً غیرفعال‌اند.
                  </p>
                </div>
              </header>
              <p role="status">وضعیت: تنظیم‌نشده</p>
            </section>
          ) : section === "notifications" ? (
            <section className="settings-section">
              <header>
                <div>
                  <h2>اعلان‌ها</h2>
                  <p>انتخاب‌های شما برای اعلان‌های بعدی در همهٔ دستگاه‌ها اعمال می‌شوند. اعلان‌های قبلی در صندوق حفظ می‌شوند.</p>
                  <p>کانال درون‌برنامه‌ای فعال است. پیامک تا انتخاب و اتصال پنل پیامکی در دسترس نیست.</p>
                </div>
              </header>
              <SurfaceFields
                code="notifications"
                recordId={currentUser?.id || ""}
                onChange={setNotificationExtra}
                disabled={updateNotifications.isPending}
              >
                <div className="notification-preferences">
                  {notificationPreferences &&
                    (
                      [
                        ["property_change", "تغییر مشخصات کار", "وقتی مشخصات کاری که دنبال می‌کنید تغییر کند."],
                        ["state_change", "تغییر وضعیت", "تغییر وضعیت کار مرتبط با شما، شامل پایان یافتن کار."],
                        ["comment", "دیدگاه‌ها", "وقتی برای کار مرتبط با شما دیدگاهی ثبت شود."],
                        ["mention", "اشاره به شما", "وقتی در دیدگاهی به شما اشاره شود."],
                        ["issue_completed", "تکمیل کار", "برای دریافت اعلان پایان کار، تغییر وضعیت هم باید روشن باشد."],
                        ["crm_routing", "ارجاع تیکت و کار", "وقتی تیکت یا کاری به شما یا صف نقش شما ارجاع شود."],
                        [
                          "crm_ticket_status",
                          "تغییر وضعیت تیکت",
                          "اعلان وضعیت تیکت؛ گزینهٔ تغییر وضعیت هم باید روشن باشد.",
                        ],
                        [
                          "crm_workflow_action",
                          "درخواست اقدام در گردش کار",
                          "وقتی مرحله‌ای از گردش کار به اقدام شما نیاز داشته باشد.",
                        ],
                        [
                          "crm_correspondence_action",
                          "مکاتبهٔ نیازمند اقدام",
                          "وقتی درخواست مکاتبه برای بررسی یا امضای شما به مرحلهٔ بعد برسد.",
                        ],
                        [
                          "crm_correspondence_result",
                          "نتیجهٔ مکاتبهٔ من",
                          "وقتی درخواست مکاتبهٔ شما تأیید، رد یا برای اصلاح بازگردانده شود.",
                        ],
                        [
                          "crm_leave_result",
                          "درخواست مرخصی",
                          "وقتی درخواست مرخصی برای بررسی به شما برسد یا نتیجهٔ درخواست شما ثبت شود.",
                        ],
                        [
                          "crm_deadline",
                          "موعد و تمدید تیکت",
                          "وقتی موعد تیکت بگذرد یا درخواست تمدید نیاز به تصمیم شما داشته باشد.",
                        ],
                        ["crm_daily_report", "یادآوری گزارش روزانه", "وقتی زمان ثبت گزارش روزانهٔ شما برسد."],
                        ["crm_portal", "درخواست پورتال مشتری", "وقتی درخواست مشتری برای بررسی به تیم شما برسد."],
                        ["crm_security", "ورود به حساب", "وقتی ورود جدیدی به حساب شما ثبت شود."],
                        ["crm_team", "اعلان‌های تیم", "گزارش افراد بدون کار و یادآوری‌های تیم."],
                      ] as const
                    ).map(([key, label, detail]) => (
                      <label key={key}>
                        <span>
                          {label}
                          <small>{detail}</small>
                        </span>
                        <input
                          type="checkbox"
                          checked={notificationPreferences[key]}
                          disabled={updateNotifications.isPending}
                          onChange={(event) => updateNotifications.mutate({ [key]: event.target.checked })}
                        />
                      </label>
                    ))}
                </div>
              </SurfaceFields>
              {notificationExtra && (
                <Button
                  disabled={updateNotifications.isPending}
                  onClick={() =>
                    updateNotifications.mutate(
                      { custom_values: notificationExtra },
                      { onSuccess: () => setNotificationExtra(undefined) }
                    )
                  }
                >
                  ذخیره اطلاعات تکمیلی
                </Button>
              )}
            </section>
          ) : section === "security" ? (
            <SecuritySettings />
          ) : (
            <>
              {access?.can("Workspace.Edit") && (
                <section className="settings-section">
                  <header>
                    <div>
                      <h2>مشخصات شرکت</h2>
                      <p>نام شرکت در بالای همه صفحه‌ها نمایش داده می‌شود و فقط از همین‌جا تغییر می‌کند.</p>
                    </div>
                  </header>
                  <div className="workspace-profile">
                    <span className="workspace-logo">{workspace?.name.slice(0, 1) ?? "هـ"}</span>
                  </div>
                  <SurfaceFields
                    code="workspace"
                    recordId={workspace?.id || ""}
                    onChange={setWorkspaceExtra}
                    disabled={!access?.can("Workspace.Edit") || updateWorkspace.isPending}
                  >
                    <div className="form-grid">
                      <label>
                        <span>نام شرکت</span>
                        <input
                          value={workspaceName}
                          readOnly={!access?.can("Workspace.Edit")}
                          onChange={(event) => setWorkspaceName(event.target.value)}
                        />
                      </label>
                    </div>
                  </SurfaceFields>
                  {workspaces.length > 1 && (
                    <label className="workspace-switch-field">
                      <span>شرکت فعال</span>
                      <select
                        value={workspace?.slug ?? ""}
                        onChange={(event) => {
                          const next = workspaces.find((item) => item.slug === event.target.value);
                          if (!next) return;
                          if (useUIStore.getState().dirtyForms.length) {
                            useUIStore.getState().toast("ابتدا تغییرات فرم باز را ذخیره یا لغو کنید", "info");
                            return;
                          }
                          useUIStore.getState().setWorkspaceSlug(next.slug);
                          selectWorkspace.mutate(next.id);
                        }}
                      >
                        {workspaces.map((item) => (
                          <option key={item.id} value={item.slug}>
                            {item.name}
                          </option>
                        ))}
                      </select>
                    </label>
                  )}
                </section>
              )}
              <section className="settings-section appearance-section">
                <header>
                  <div>
                    <h2>
                      <Palette size={20} /> ظاهر و ترجیحات
                    </h2>
                    <p>تم و چیدمان را متناسب با سبک کاری خودتان تنظیم کنید.</p>
                  </div>
                </header>
                <h3>تم رابط کاربری</h3>
                <div className="theme-options">
                  {themes.map(({ id, label, description, icon: Icon }) => (
                    <button
                      key={id}
                      className={theme === id ? "active" : ""}
                      onClick={() => {
                        setTheme(id);
                        updateAppearance.mutate({ theme: id });
                      }}
                    >
                      <span className={`theme-preview preview-${id}`}>
                        <Icon size={20} />
                      </span>
                      <div>
                        <b>{label}</b>
                        <small>{description}</small>
                      </div>
                      {theme === id && (
                        <i>
                          <Check size={14} />
                        </i>
                      )}
                    </button>
                  ))}
                </div>
                <h3>رنگ اصلی</h3>
                <div className="accent-options">
                  {accents.map((color) => (
                    <button
                      key={color}
                      style={{ background: color }}
                      className={accent === color ? "active" : ""}
                      onClick={() => {
                        setAccent(color);
                        updateAppearance.mutate({ accent: color });
                      }}
                    >
                      {accent === color && <Check size={15} />}
                    </button>
                  ))}
                </div>
                <h3>چیدمان محتوا</h3>
                <div className="layout-options">
                  <button
                    className={density === "comfortable" ? "active" : ""}
                    onClick={() => {
                      setDensity("comfortable");
                      updateAppearance.mutate({ density: "comfortable" });
                    }}
                  >
                    <span className="layout-preview comfortable">
                      <i />
                      <i />
                      <i />
                    </span>
                    <div>
                      <b>راحت و باز</b>
                      <small>فاصله بیشتر برای تمرکز بهتر</small>
                    </div>
                    {density === "comfortable" && <Check size={17} />}
                  </button>
                  <button
                    className={density === "compact" ? "active" : ""}
                    onClick={() => {
                      setDensity("compact");
                      updateAppearance.mutate({ density: "compact" });
                    }}
                  >
                    <span className="layout-preview compact">
                      <i />
                      <i />
                      <i />
                      <i />
                    </span>
                    <div>
                      <b>فشرده و کاربردی</b>
                      <small>نمایش داده بیشتر در هر صفحه</small>
                    </div>
                    {density === "compact" && <Check size={17} />}
                  </button>
                </div>
                <SurfaceFields
                  code="appearance"
                  recordId={currentUser?.id || ""}
                  onChange={setAppearanceExtra}
                  disabled={updateAppearance.isPending}
                />
                {appearanceExtra && (
                  <Button
                    disabled={updateAppearance.isPending}
                    onClick={() =>
                      updateAppearance.mutate(
                        { custom_values: appearanceExtra },
                        { onSuccess: () => setAppearanceExtra(undefined) }
                      )
                    }
                  >
                    ذخیره اطلاعات تکمیلی
                  </Button>
                )}
              </section>
            </>
          )}
        </main>
      </div>
    </div>
  );
}

export function ProfileSettings() {
  const { data: user } = useCurrentUser();
  const [displayName, setDisplayName] = useState("");
  const updateProfile = useUpdateUserProfile();
  const uploadAvatar = useUploadAvatar();
  const removeAvatar = useRemoveAvatar();
  const avatarInput = useRef<HTMLInputElement>(null);
  const avatarInputId = useId();
  const avatarHelpId = useId();
  const avatarBusy = uploadAvatar.isPending || removeAvatar.isPending;
  const signOut = useSignOut();
  const dirtyForms = useUIStore((state) => state.dirtyForms);
  const setFormDirty = useUIStore((state) => state.setFormDirty);
  const [logoutOpen, setLogoutOpen] = useState(false);
  useEffect(() => setDisplayName(user?.displayName ?? ""), [user?.displayName]);
  useEffect(() => {
    setFormDirty("profile", Boolean(user && displayName !== user.displayName));
    return () => setFormDirty("profile", false);
  }, [displayName, setFormDirty, user]);
  const submit = (event: FormEvent, custom_values: FormValues) => {
    event.preventDefault();
    if (updateProfile.isPending) return;
    if (displayName.trim()) updateProfile.mutate({ display_name: displayName.trim(), custom_values });
  };
  return (
    <SurfaceForm code="profile" recordId={user?.id} className="settings-section profile-settings" onSubmit={submit}>
      <header>
        <div>
          <h2>پروفایل من</h2>
          <p>نام و تصویر شما برای اعضای فضای کاری نمایش داده می‌شود.</p>
        </div>
      </header>
      <div className={`profile-avatar-editor${avatarBusy ? " is-busy" : ""}`} aria-busy={avatarBusy}>
        <button
          type="button"
          className="profile-avatar-preview"
          aria-label="تغییر تصویر پروفایل"
          aria-describedby={avatarHelpId}
          disabled={avatarBusy}
          onClick={() => avatarInput.current?.click()}
        >
          <Avatar member={user} size="lg" />
          <span className="profile-avatar-camera" aria-hidden="true">
            {avatarBusy ? <LoaderCircle size={18} /> : <Camera size={18} />}
          </span>
        </button>
        <div className="profile-avatar-content">
          <strong>تصویر پروفایل</strong>
          <p>با یک تصویر، همکارانتان راحت‌تر شما را می‌شناسند.</p>
          <div className="profile-avatar-actions">
            <Button
              icon={uploadAvatar.isPending ? LoaderCircle : ImagePlus}
              disabled={avatarBusy}
              aria-controls={avatarInputId}
              aria-describedby={avatarHelpId}
              onClick={() => avatarInput.current?.click()}
            >
              {uploadAvatar.isPending
                ? "در حال بارگذاری…"
                : user?.avatarUrl
                  ? "تغییر تصویر پروفایل"
                  : "انتخاب تصویر پروفایل"}
            </Button>
            {user?.avatarUrl && (
              <Button
                variant="ghost"
                className="profile-avatar-remove"
                icon={Trash2}
                disabled={avatarBusy}
                onClick={() => removeAvatar.mutate()}
              >
                {removeAvatar.isPending ? "در حال حذف…" : "حذف تصویر پروفایل"}
              </Button>
            )}
          </div>
          <small id={avatarHelpId}>JPG، PNG، WebP یا GIF تا حجم ۵ مگابایت</small>
          {avatarBusy && (
            <span className="profile-avatar-status" role="status">
              {uploadAvatar.isPending ? "تصویر شما در حال بارگذاری است…" : "در حال حذف تصویر…"}
            </span>
          )}
        </div>
        <input
          ref={avatarInput}
          id={avatarInputId}
          type="file"
          hidden
          aria-label="بارگذاری تصویر پروفایل"
          accept="image/jpeg,image/png,image/webp,image/gif"
          disabled={avatarBusy}
          onChange={(event) => {
            const file = event.target.files?.[0];
            if (file) uploadAvatar.mutate(file);
            event.target.value = "";
          }}
        />
      </div>
      <div className="form-grid">
        <label>
          <span>نام نمایشی</span>
          <input
            disabled={updateProfile.isPending}
            value={displayName}
            onChange={(event) => setDisplayName(event.target.value)}
            required
          />
        </label>
        <label>
          <span>ایمیل حساب</span>
          <input value={user?.email ?? ""} dir="ltr" readOnly />
        </label>
      </div>
      <Button type="submit" icon={Save} disabled={updateProfile.isPending || !displayName.trim()}>
        ذخیره پروفایل
      </Button>
      <Button variant="danger" icon={LogOut} onClick={() => setLogoutOpen(true)} disabled={signOut.isPending}>
        خروج از حساب
      </Button>
      {logoutOpen && (
        <AccessModal
          title="آیا مطمئن هستید می‌خواهید خارج شوید؟"
          busy={signOut.isPending}
          onClose={() => setLogoutOpen(false)}
        >
          <p>
            {dirtyForms.length
              ? "فرم ذخیره‌نشده دارید. با خروج، تغییرات ذخیره‌نشده از بین می‌رود."
              : "برای پایان‌دادن به نشست فعلی، خروج را تأیید کنید."}
          </p>
          <footer>
            <Button variant="secondary" disabled={signOut.isPending} onClick={() => setLogoutOpen(false)}>
              لغو
            </Button>
            <Button
              variant="danger"
              icon={LogOut}
              onClick={() => {
                signOut.mutate();
              }}
              disabled={signOut.isPending}
            >
              خروج
            </Button>
          </footer>
        </AccessModal>
      )}
    </SurfaceForm>
  );
}

function SecuritySettings() {
  const { data: currentUser } = useCurrentUser();
  const [oldPassword, setOldPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const changePassword = useChangePassword();
  const setFormDirty = useUIStore((state) => state.setFormDirty);
  useEffect(() => {
    setFormDirty("security", Boolean(oldPassword || newPassword));
    return () => setFormDirty("security", false);
  }, [newPassword, oldPassword, setFormDirty]);
  const submit = (event: FormEvent, custom_values: FormValues) => {
    event.preventDefault();
    if (changePassword.isPending) return;
    changePassword.mutate(
      { old_password: oldPassword, new_password: newPassword, custom_values },
      {
        onSuccess: () => {
          setOldPassword("");
          setNewPassword("");
        },
      }
    );
  };
  return (
    <SurfaceForm
      code="security"
      recordId={currentUser?.id}
      className="settings-section security-form"
      onSubmit={submit}
    >
      <header>
        <div>
          <h2>امنیت حساب</h2>
          <p>رمز جدید مستقیماً در بک‌اند اعتبارسنجی و به‌صورت هش‌شده در پایگاه داده ذخیره می‌شود.</p>
        </div>
      </header>
      <label htmlFor="crm-current-password">
        <span>رمز عبور فعلی</span>
        <PasswordInput
          id="crm-current-password"
          disabled={changePassword.isPending}
          noAutofill
          placeholder=""
          className="crm-password-input"
          toggleLabels={{ show: "نمایش رمز عبور فعلی", hide: "مخفی کردن رمز عبور فعلی" }}
          value={oldPassword}
          onChange={setOldPassword}
          required
        />
      </label>
      <label htmlFor="crm-updated-password">
        <span>رمز عبور جدید</span>
        <PasswordInput
          id="crm-updated-password"
          disabled={changePassword.isPending}
          minLength={8}
          noAutofill
          placeholder=""
          className="crm-password-input"
          toggleLabels={{ show: "نمایش رمز عبور جدید", hide: "مخفی کردن رمز عبور جدید" }}
          value={newPassword}
          onChange={setNewPassword}
          required
        />
      </label>
      <Button type="submit" icon={Shield} disabled={changePassword.isPending}>
        تغییر رمز عبور
      </Button>
    </SurfaceForm>
  );
}
