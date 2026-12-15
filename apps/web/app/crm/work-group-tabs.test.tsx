import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { WorkGroupTabs, selectedWorkGroup } from "./work-group-tabs";
import { taskTableParams } from "./table-hooks";

describe("work list category tabs", () => {
  it.each(["tickets", "administrative"] as const)(
    "shows exactly two accessible categories with %s selected",
    (value) => {
      const markup = renderToStaticMarkup(<WorkGroupTabs value={value} panelId="work-results" onChange={() => {}} />);
      expect(markup.match(/role="tab"/g)).toHaveLength(2);
      expect(markup.match(/aria-selected="true"/g)).toHaveLength(1);
      expect(markup).toContain("تیکت‌ها");
      expect(markup).toContain("کارهای اداری");
      expect(markup).toContain(`id="work-results-${value}" type="button" role="tab" aria-selected="true"`);
    }
  );
  it("restores the selected category from a shareable URL and defaults safely", () => {
    expect(selectedWorkGroup(new URLSearchParams())).toBe("tickets");
    expect(selectedWorkGroup(new URLSearchParams("work_group=administrative"))).toBe("administrative");
    expect(selectedWorkGroup(new URLSearchParams("work_group=unknown"))).toBe("tickets");
  });
  it.each(["all", "mine"] as const)("passes the category to rows, counts and exports in %s scope", (view) => {
    expect(
      taskTableParams({ workGroup: "administrative", view, tab: "all", q: "", today: "2026-12-15" })
    ).toMatchObject({ work_group: "administrative", view });
    expect(
      taskTableParams({ workGroup: "tickets", view, tab: "in_progress", q: "", today: "2026-12-15", countsOnly: true })
    ).toMatchObject({ work_group: "tickets", counts_only: true });
  });
});
