import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

const state = vi.hoisted(() => ({ error: false, canStart: false }));
vi.mock("../api/workflow", () => ({
  useRecordWorkflow: () => ({
    isLoading: false,
    error: state.error,
    data: { instance: null, can_start: state.canStart },
    refetch: vi.fn(),
  }),
  useWorkflowMeta: () => ({ data: { members: [], roles: [] } }),
  useWorkflowAction: () => ({ isPending: false }),
  useDecideExtension: () => ({ isPending: false }),
  useStartWorkflow: () => ({ isPending: false, mutate: vi.fn() }),
  useMigrationPreview: () => ({}),
}));

import { WorkflowPanel } from "./panel";

describe("record workflow feedback", () => {
  beforeEach(() => {
    state.error = false;
    state.canStart = false;
  });
  it("explains why the ticket has no active route", () => {
    const html = renderToStaticMarkup(<WorkflowPanel code="ticket" id="ticket-1" />);
    expect(html).toContain("مسیر مرحله‌ای فعالی در دسترس شما نیست");
    expect(html).toContain("مسئول مراحل");
  });
  it("shows a retry when the current stage cannot be loaded", () => {
    state.error = true;
    const html = renderToStaticMarkup(<WorkflowPanel code="ticket" id="ticket-1" />);
    expect(html).toContain('role="alert"');
    expect(html).toContain("تلاش دوباره");
  });
  it("offers start only for an available published workflow", () => {
    state.canStart = true;
    expect(renderToStaticMarkup(<WorkflowPanel code="ticket" id="ticket-1" />)).toContain("شروع گردش‌کار");
  });
});
