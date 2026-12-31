import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { BaleSettings } from "./settings";

const account = {
  installed: true,
  available: true,
  can_manage: false,
  connected: false,
  active: false,
  notifications: false,
  linked_at: null,
  last_seen_at: null,
  pending: null,
  bot_link: "",
};

function renderSettings(seed: Record<string, unknown>) {
  const client = new QueryClient();
  client.setQueryData(["bale-account", "test-company"], { ...account, ...seed });
  return renderToStaticMarkup(
    <QueryClientProvider client={client}>
      <BaleSettings slug="test-company" />
    </QueryClientProvider>
  );
}

describe("Bale connection settings", () => {
  it("offers pairing to an ordinary member without management controls", () => {
    const html = renderSettings({ available: true, can_manage: false });
    expect(html).toContain("دریافت کد");
    expect(html).not.toContain("اتصال برای این حساب یا فضای کاری در دسترس نیست.");
    expect(html).not.toContain("فعال‌سازی بله برای فضای کاری");
  });
  it("shows a separate browser confirmation for a claimed challenge", () => {
    const html = renderSettings({
      pending: { label: "حساب آزمایشی", expires_at: "2026-12-30T20:00:00Z", account_hint: "4321" },
    });
    expect(html).toContain("حساب آزمایشی");
    expect(html).toContain("۴۳۲۱");
    expect(html).toContain("تأیید انجام اتصال");
  });

  it("does not present the pairing action when the installation is disabled", () => {
    const html = renderSettings({ installed: false, available: false });
    expect(html).toContain("در این نصب فعال نشده است");
    expect(html).not.toContain("دریافت کد اتصال");
  });

  it("keeps delivery opt-in and revocation available for an active binding", () => {
    const html = renderSettings({ connected: true, active: true });
    expect(html).toContain("دریافت اعلان در گفت‌وگوی خصوصی بله");
    expect(html).toContain("قطع اتصال");
    expect(html).toContain('role="switch"');
    expect(html).toContain('aria-labelledby="bale-heading"');
    expect(html).not.toContain('checked=""');
  });

  it("shows the three pairing steps and a direct link to the organization bot", () => {
    const html = renderSettings({ bot_link: "https://ble.ir/crm_fixture_bot" });
    expect(html).toContain("دریافت کد");
    expect(html).toContain("ارسال در بله");
    expect(html).toContain("تأیید در سامانه");
    expect(html).toContain('href="https://ble.ir/crm_fixture_bot"');
  });
});
