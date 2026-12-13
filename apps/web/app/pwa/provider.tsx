import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";
import { Download, RefreshCw, WifiOff } from "lucide-react";
import { useUIStore } from "../crm/store";
import { canApplyUpdate, isAppleMobile, secureAppUrl, visibleViewport } from "./capabilities";
import type { InstallPromptEvent } from "./capabilities";
import { AccessModal } from "../crm/access/components";
import { api } from "../crm/api/client";

type PwaState = {
  installed: boolean;
  secure: boolean;
  apple: boolean;
  canInstall: boolean;
  install: () => Promise<void>;
};
const PwaContext = createContext<PwaState>({
  installed: false,
  secure: false,
  apple: false,
  canInstall: false,
  install: async () => {},
});
export function PwaProvider({ children }: { children: ReactNode }) {
  const [installed, setInstalled] = useState(false),
    [secure, setSecure] = useState(false),
    [apple, setApple] = useState(false);
  const [prompt, setPrompt] = useState<InstallPromptEvent | null>(null);
  const [offline, setOffline] = useState(false),
    [waiting, setWaiting] = useState<ServiceWorker | null>(null);
  const [updating, setUpdating] = useState(false);
  const dirtyForms = useUIStore((state) => state.dirtyForms),
    updateRequested = useRef(false);
  useEffect(() => {
    const viewport = window.visualViewport;
    if (!viewport) return;
    let frame = 0;
    const update = () => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        const values = visibleViewport(viewport);
        if (values) {
          document.documentElement.style.setProperty("--app-visible-height", values.height);
          document.documentElement.style.setProperty("--app-visible-top", values.top);
        } else {
          document.documentElement.style.removeProperty("--app-visible-height");
          document.documentElement.style.removeProperty("--app-visible-top");
        }
      });
    };
    update();
    viewport.addEventListener("resize", update);
    viewport.addEventListener("scroll", update);
    return () => {
      cancelAnimationFrame(frame);
      viewport.removeEventListener("resize", update);
      viewport.removeEventListener("scroll", update);
    };
  }, []);
  useEffect(() => {
    const display = window.matchMedia("(display-mode: standalone)");
    const checkInstalled = () =>
      setInstalled(display.matches || Boolean((navigator as Navigator & { standalone?: boolean }).standalone));
    const connectivity = () => setOffline(!navigator.onLine);
    const capture = (event: Event) => {
      event.preventDefault();
      setPrompt(event as InstallPromptEvent);
    };
    const completed = () => {
      setInstalled(true);
      setPrompt(null);
    };
    checkInstalled();
    connectivity();
    setSecure(window.isSecureContext);
    setApple(isAppleMobile(navigator.userAgent, navigator.platform, navigator.maxTouchPoints));
    display.addEventListener("change", checkInstalled);
    window.addEventListener("beforeinstallprompt", capture);
    window.addEventListener("appinstalled", completed);
    window.addEventListener("online", connectivity);
    window.addEventListener("offline", connectivity);
    return () => {
      display.removeEventListener("change", checkInstalled);
      window.removeEventListener("beforeinstallprompt", capture);
      window.removeEventListener("appinstalled", completed);
      window.removeEventListener("online", connectivity);
      window.removeEventListener("offline", connectivity);
    };
  }, []);
  useEffect(() => {
    if (!import.meta.env.PROD || !window.isSecureContext || !("serviceWorker" in navigator)) return;
    let active = true,
      registration: ServiceWorkerRegistration | undefined,
      lastCheck = 0;
    const listeners: (() => void)[] = [];
    const watch = (worker: ServiceWorker | null) => {
      if (!worker) return;
      const change = () => {
        if (active && worker.state === "installed" && navigator.serviceWorker.controller) setWaiting(worker);
      };
      worker.addEventListener("statechange", change);
      listeners.push(() => worker.removeEventListener("statechange", change));
    };
    const register = async () => {
      try {
        registration = await navigator.serviceWorker.register("/sw.js", { scope: "/", updateViaCache: "none" });
        if (!active) return;
        setWaiting(registration.waiting);
        watch(registration.installing);
        const found = () => watch(registration?.installing || null);
        registration.addEventListener("updatefound", found);
        listeners.push(() => registration?.removeEventListener("updatefound", found));
      } catch (error) {
        console.warn("PWA registration failed", error);
      }
    };
    const check = () => {
      if (document.visibilityState === "visible" && navigator.onLine && Date.now() - lastCheck > 15 * 60_000) {
        lastCheck = Date.now();
        void registration?.update().catch(() => undefined);
      }
    };
    const changed = () => {
      if (updateRequested.current) window.location.reload();
    };
    const timer = window.setTimeout(() => void register(), 1500);
    navigator.serviceWorker.addEventListener("controllerchange", changed);
    document.addEventListener("visibilitychange", check);
    window.addEventListener("online", check);
    return () => {
      active = false;
      window.clearTimeout(timer);
      listeners.forEach((remove) => remove());
      navigator.serviceWorker.removeEventListener("controllerchange", changed);
      document.removeEventListener("visibilitychange", check);
      window.removeEventListener("online", check);
    };
  }, []);
  const install = useCallback(async () => {
    if (!prompt) return;
    try {
      await prompt.prompt();
      const choice = await prompt.userChoice;
      if (choice.outcome === "accepted") setInstalled(true);
    } catch (error) {
      console.warn("PWA installation was unavailable", error);
    } finally {
      setPrompt(null);
    }
  }, [prompt]);
  const context = useMemo(
    () => ({ installed, secure, apple, canInstall: Boolean(prompt), install }),
    [installed, secure, apple, prompt, install]
  );
  return (
    <PwaContext.Provider value={context}>
      {children}
      {(offline || waiting) && (
        <aside className="pwa-notice" role="status" aria-live="polite">
          {offline ? (
            <>
              <WifiOff size={20} />
              <span>اتصال شبکه قطع است؛ تغییرات جدید تا برقراری اتصال ثبت نمی‌شوند.</span>
            </>
          ) : (
            <>
              <RefreshCw size={20} />
              <span>
                {dirtyForms.length
                  ? "نسخهٔ جدید آماده است؛ ابتدا تغییرات فرم را ذخیره کنید."
                  : "نسخهٔ جدید هم‌کار آماده است."}
              </span>
              <button
                type="button"
                disabled={!canApplyUpdate(dirtyForms, updating)}
                onClick={() => {
                  if (!canApplyUpdate(useUIStore.getState().dirtyForms, updating) || !waiting) return;
                  updateRequested.current = true;
                  setUpdating(true);
                  // ServiceWorker messaging uses the structured-clone/transfer-list API.
                  // eslint-disable-next-line unicorn/require-post-message-target-origin
                  waiting.postMessage({ type: "SKIP_WAITING" });
                }}
              >
                {updating ? "در حال به‌روزرسانی…" : "به‌روزرسانی"}
              </button>
            </>
          )}
        </aside>
      )}
    </PwaContext.Provider>
  );
}
export function PwaInstallPanel() {
  const pwa = useContext(PwaContext);
  return (
    <section className="settings-section pwa-install-panel">
      <div className="pwa-install-heading">
        <Download size={26} />
        <div>
          <h2>هم‌کار روی دستگاه شما</h2>
          <p>دسترسی مستقیم از صفحهٔ اصلی موبایل، تبلت یا دسکتاپ.</p>
        </div>
      </div>
      {pwa.installed ? (
        <p role="status">برنامه روی این دستگاه نصب شده است.</p>
      ) : !pwa.secure ? (
        <>
          <p>برای نصب، نسخهٔ HTTPS سامانه را باز کنید. گواهی داخلی سازمان باید روی دستگاه شما مورد اعتماد باشد.</p>
          <a
            className="button button-primary"
            href={typeof window === "undefined" ? undefined : secureAppUrl(window.location.href)}
          >
            باز کردن نسخهٔ امن
          </a>
        </>
      ) : pwa.canInstall ? (
        <button className="button button-primary" type="button" onClick={() => void pwa.install()}>
          <Download size={18} />
          نصب هم‌کار
        </button>
      ) : pwa.apple ? (
        <p>در Safari، دکمهٔ اشتراک‌گذاری را بزنید و «افزودن به صفحهٔ اصلی» (Add to Home Screen) را انتخاب کنید.</p>
      ) : (
        <p>
          از منوی مرورگر، «نصب برنامه» یا «افزودن به صفحهٔ اصلی» را انتخاب کنید. اگر این گزینه نمایش داده نمی‌شود، صفحه را
          در Chrome یا Edge به‌روز باز کنید.
        </p>
      )}
      <div className="pwa-install-resources" aria-label="راهنمای نصب برنامه">
        <div>
          <h3>راهنمای نصب روی دستگاه‌ها</h3>
          <p>مراحل نصب روی موبایل و کامپیوتر و راهنمای اعتماد به گواهی داخلی را در این فایل ببینید.</p>
        </div>
        <div className="pwa-install-resource-actions">
          <a className="button button-secondary" href="/pwa-setup.html" target="_blank" rel="noopener noreferrer">
            مشاهده راهنمای نصب (HTML)
          </a>
          <a className="button button-secondary" href="/pwa-setup.html" download="hamkar-pwa-guide.html">
            <Download size={16} aria-hidden="true" />
            دانلود فایل راهنما
          </a>
          <a className="button button-secondary" href="/pwa-ca.cer" download="hamkar-pwa-ca.cer">
            دریافت گواهی داخلی
          </a>
        </div>
      </div>
      <small>اطلاعات و تغییرات کاری روی سرور ذخیره می‌شوند. مشاهده و ثبت آن‌ها به اتصال شبکهٔ شرکت نیاز دارد.</small>
    </section>
  );
}

export function PwaInstallAction() {
  const pwa = useContext(PwaContext);
  const [opened, setOpened] = useState(false);
  if (pwa.installed) return null;
  return (
    <>
      <button
        className="icon-button"
        type="button"
        title="نصب برنامه"
        aria-label="نصب برنامه"
        onClick={() => (pwa.canInstall ? void pwa.install() : setOpened(true))}
      >
        <Download size={18} />
      </button>
      {opened && (
        <AccessModal title="نصب برنامه روی دستگاه" onClose={() => setOpened(false)}>
          <PwaInstallPanel />
        </AccessModal>
      )}
    </>
  );
}

export function PwaInstallPrompt({ userId }: { userId: string }) {
  const pwa = useContext(PwaContext);
  const [visible, setVisible] = useState(false);
  const [guide, setGuide] = useState(false);
  const claim = useRef<{ userId: string; promise: Promise<boolean> } | undefined>(undefined);
  useEffect(() => {
    if (!userId || pwa.installed) return;
    if (!claim.current || claim.current.userId !== userId) {
      claim.current = {
        userId,
        promise: api
          .post<{ show: boolean }>("/api/users/me/pwa-install-prompt/")
          .then((result) => result.data.show)
          .catch(() => false),
      };
    }
    let active = true;
    void claim.current.promise.then((show) => {
      if (active) setVisible(show);
      return show;
    });
    return () => {
      active = false;
    };
  }, [userId, pwa.installed]);
  return (
    <>
      {visible && !pwa.installed && (
        <aside className="pwa-notice" aria-label="پیشنهاد نصب برنامه">
          <Download size={20} />
          <span>می‌خواهید برنامه را روی دستگاهتان نصب کنید؟</span>
          <div className="pwa-notice-actions">
            <button
              type="button"
              onClick={() => {
                setVisible(false);
                if (pwa.canInstall) void pwa.install();
                else setGuide(true);
              }}
            >
              بله، نصب برنامه
            </button>
            <button type="button" onClick={() => setVisible(false)}>
              فعلاً نه
            </button>
          </div>
        </aside>
      )}
      {guide && (
        <AccessModal title="نصب برنامه" onClose={() => setGuide(false)}>
          <PwaInstallPanel />
        </AccessModal>
      )}
    </>
  );
}
