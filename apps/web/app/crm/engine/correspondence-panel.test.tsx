import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { CorrespondencePanel } from "./correspondence-panel";

vi.mock("../api", () => ({
  api: { get: vi.fn(), post: vi.fn() },
  errorMessage: (_error: unknown, fallback: string) => fallback,
}));
vi.mock("./api", () => ({ useEngineSlug: () => "example" }));

function render(state: Record<string, unknown>) {
  const client = new QueryClient();
  client.setQueryData(["correspondence", "example", "mission", "request-1"], state);
  const html = renderToStaticMarkup(
    <QueryClientProvider client={client}>
      <CorrespondencePanel code="mission" recordId="request-1" title="مأموریت" />
    </QueryClientProvider>
  );
  client.clear();
  return html;
}

describe("correspondence signing", () => {
  it("offers each published start route before the requester signs", () => {
    const html = render({
      record_id: "request-1",
      revision: 1,
      is_requester: true,
      form_version: "form-1",
      workflow: null,
      signatures: [],
      start_transitions: [
        { code: "ordinary", label: "مسیر عادی", kind: "advance", blocked: false },
        { code: "urgent", label: "مسیر فوری", kind: "advance", blocked: false },
      ],
    });
    expect(html).toContain("امضا و ارسال: مسیر عادی");
    expect(html).toContain("امضا و ارسال: مسیر فوری");
    expect(html).toContain("بررسی نهایی و امضا");
  });

  it("uses approval for a requester who is also the current approver", () => {
    const html = render({
      record_id: "request-1",
      revision: 1,
      is_requester: true,
      can_resubmit: false,
      form_version: "form-1",
      start_transitions: [],
      signatures: [
        { id: "signature-1", action: "send", actor: "درخواست‌دهنده", at: "2026-11-28T10:00:00Z", revision: 1 },
      ],
      workflow: {
        id: "workflow-1",
        revision: 2,
        step: "review",
        transitions: [{ code: "approve", label: "تأیید", kind: "approve", blocked: false }],
      },
    });
    expect(html).toContain("امضا و تأیید");
    expect(html).not.toContain("امضا و ارسال مجدد");
  });
});
