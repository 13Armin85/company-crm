import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { UnreadNoteDot } from "./note-read-state";
import { presentNotification } from "../notification-presentation";
import { recordHref } from "../leave/model";

describe("unread ticket note presentation", () => {
  it("only renders an accessible blue-dot marker for unread notes", () => {
    expect(renderToStaticMarkup(<UnreadNoteDot unread={false} />)).toBe("");
    expect(renderToStaticMarkup(<UnreadNoteDot unread />)).toContain('aria-label="یادداشت خوانده‌نشده"');
  });
  it("opens the authorized ticket notes tab from its notification, never an arbitrary path", () => {
    const id = "f273bd75-df95-4f4f-878d-f90382b16000";
    const result = presentNotification({
      sender: "crm:ticket:comment",
      entity_identifier: id,
      data: { crm_event: { path: "https://bad.example" } },
    });
    expect(result.actionHref).toBe(`/edit/ticket/${id}?tab=notes`);
    expect(
      presentNotification({ sender: "crm:ticket:comment", entity_identifier: "invalid" }).actionHref
    ).toBeUndefined();
  });
  it("uses the actual record routes for inbox actions", () => {
    expect(recordHref("ticket", "id")).toBe("/edit/ticket/id");
    expect(recordHref("task", "id")).toBe("/edit/task/id");
    expect(recordHref("leave_request", "id")).toBe("/leave-requests/id");
    expect(recordHref("custom", "id")).toBe("/entities/custom/id");
  });
});
