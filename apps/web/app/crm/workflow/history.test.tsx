import { renderToStaticMarkup } from "react-dom/server";
import { describe, it, expect } from "vitest";
import { WorkflowTimeline } from "./panel";
import type { TimelineEntry } from "../api/workflow";

const entry: TimelineEntry = {
  id: "decision",
  kind: "approve",
  transition: "approve",
  from_step: "old_code",
  to_step: "next_code",
  from_title: "تأیید اولیه",
  to_title: "تأیید نهایی",
  actor: { id: "manager", name: "مدیر" },
  version: 1,
  reason: "بررسی شد",
  changed_values: { internal_code: { before: "todo", after: "in_progress" } },
  changes: [{ title: "وضعیت", before: "باز", after: "در حال انجام" }],
  data: {},
  at: "2026-12-26T08:00:00Z",
  at_text: "۱۴۰۵/۱۰/۰۵ ساعت ۱۱:۳۰",
  assignment: {
    people: [{ id: "receiver", name: "مسئول نهایی" }],
    at_text: "۱۴۰۵/۱۰/۰۵ ساعت ۱۱:۳۰",
    terminal: false,
    ended: false,
    completed_text: "",
  },
};
describe("workflow history", () => {
  it("shows one copy of an event with Persian titles, time, recipient and actual changes", () => {
    const html = renderToStaticMarkup(<WorkflowTimeline entries={[entry, entry]} steps={[]} />);
    expect(html.match(/class="workflow-timeline-approve"/g)).toHaveLength(1);
    for (const text of ["تأیید اولیه", "تأیید نهایی", "مسئول نهایی", "۱۱:۳۰", "وضعیت", "در حال انجام"])
      expect(html).toContain(text);
    for (const text of ["internal_code", "old_code", "next_code"]) expect(html).not.toContain(text);
  });
  it("preserves separate decisions even when their labels and reasons match", () => {
    const html = renderToStaticMarkup(<WorkflowTimeline entries={[entry, { ...entry, id: "another" }]} steps={[]} />);
    expect(html.match(/class="workflow-timeline-approve"/g)).toHaveLength(2);
  });
});
