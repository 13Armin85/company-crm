import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router";
import { describe, expect, it, vi } from "vitest";
import type { TeamCard, TeamData } from "./types";

const card: TeamCard = {
  id: "member-1",
  name: "سارا رضایی",
  position: "کارشناس پشتیبانی",
  unit_id: "unit-1",
  unit: "پشتیبانی",
  unit_depth: 0,
  unit_path: "پشتیبانی",
  team: "پشتیبانی",
  roles: [{ id: "role-1", name: "کارشناس" }],
  presence: "present",
  presence_label: "حاضر",
  reason: "",
  return_at: null,
  substitute: null,
  active_tasks: [{ id: "task-1", number: "CRM-۱۲", title: "پیگیری مشتری", started_at: "2026-11-22T08:00:00Z" }],
  in_progress_count: 1,
  open_count: 3,
  overdue_count: 1,
  capacity: 8,
  workload_percent: 38,
  last_activity: "2026-11-22T08:00:00Z",
  inactive_hours: 0,
  color: "green",
  label: "در حال کار",
};
const team: TeamData = {
  cards: [card],
  summary: { green: 1, gray: 1 },
  settings: { refresh_seconds: 45 },
  empty: null,
};

vi.mock("@tanstack/react-query", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@tanstack/react-query")>()),
  useQuery: () => ({ data: { rules: [], alert_enabled: false, alert_minutes: 30 }, refetch: vi.fn() }),
  useQueryClient: () => ({ invalidateQueries: vi.fn() }),
}));
vi.mock("../api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../api")>()),
  useWorkspaceAccess: () => ({ data: { can: () => false } }),
}));
vi.mock("../store", () => ({
  useUIStore: (selector: (state: { workspaceSlug: string; toast: () => void }) => unknown) =>
    selector({ workspaceSlug: "test", toast: vi.fn() }),
}));
vi.mock("./api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("./api")>()),
  useTeamData: () => ({ data: team, isLoading: false, isError: false, isFetching: false, refetch: vi.fn() }),
}));

import { TeamFilterPills, TeamWidget } from "./team";

describe("dashboard team overview", () => {
  it("keeps full organization titles and one selected option in each filter", () => {
    const html = renderToStaticMarkup(
      <TeamFilterPills
        label="گروه تیم"
        all="همه"
        value="finance"
        onChange={vi.fn()}
        options={[
          { id: "urban", name: "عنوان کامل گروه شهرسازی از ساختار سازمانی" },
          { id: "finance", name: "عنوان کامل گروه مالی از ساختار سازمانی" },
        ]}
      />
    );
    expect(html.match(/aria-pressed="true"/g)).toHaveLength(1);
    expect(html).toMatch(/aria-pressed="true"[^>]*><span>عنوان کامل گروه مالی از ساختار سازمانی<\/span>/);
    expect(html).toContain("عنوان کامل گروه شهرسازی از ساختار سازمانی");
    expect(html.match(/type="button"/g)).toHaveLength(3);
  });
  it("uses organization choices even when they have no visible card", () => {
    team.filters = {
      projects: [],
      units: [{ id: "empty-unit", name: "Organization / Empty team" }],
      roles: [{ id: "busy-role", name: "Role outside idle results" }],
    };
    try {
      const html = renderToStaticMarkup(
        <MemoryRouter>
          <TeamWidget />
        </MemoryRouter>
      );
      expect(html).toContain("Organization / Empty team");
      expect(html).toContain("Role outside idle results");
    } finally {
      delete team.filters;
    }
  });
  it("shows team totals, status filters, workload, and current tasks", () => {
    const html = renderToStaticMarkup(
      <MemoryRouter>
        <TeamWidget />
      </MemoryRouter>
    );
    expect(html).not.toContain('class="team-overview"');
    const groups = html.match(/<div class="team-filter-pills"[^>]*>[\s\S]*?<\/div>/g) || [];
    expect(groups).toHaveLength(2);
    expect(groups[0]?.match(/<button/g)).toHaveLength(2);
    expect(groups[0]).toContain("همه افراد");
    expect(groups[0]).toContain("افراد بدون کار");
    const tabs = groups[1] || "";
    expect(tabs.match(/<button/g)).toHaveLength(3);
    expect(tabs).toContain("همه");
    expect(tabs).toContain("برنامه نویسان شهرسازی");
    expect(tabs).toContain("برنامه نویسان مالی اداری");
    expect(html).toContain("در حال کار");
    expect(html).toContain("غایب");
    expect(html).toContain('aria-label="فیلتر وضعیت"');
    expect(html).toContain("۳۸٪");
    expect(html).toContain('href="/edit/ticket/task-1"');
    expect(html).not.toContain('class="team-tray"');
    expect(html).not.toContain("برای ارجاع، کار را روی کارت فرد بکشید");
    expect(html).toContain('title="پیگیری مشتری"');
  });
  it("does not claim a busy person has no work when task details are unavailable", () => {
    const previous = card.active_tasks;
    card.active_tasks = [];
    try {
      const html = renderToStaticMarkup(
        <MemoryRouter>
          <TeamWidget />
        </MemoryRouter>
      );
      expect(html).toContain("جزئیات کارهای در حال انجام در دسترس شما نیست");
      expect(html).not.toContain("کار در حال انجامی ندارد");
    } finally {
      card.active_tasks = previous;
    }
  });
  it("shows unknown start time instead of a fabricated elapsed duration", () => {
    const previous = card.active_tasks;
    card.active_tasks = [{ ...previous[0], started_at: null }];
    try {
      const html = renderToStaticMarkup(
        <MemoryRouter>
          <TeamWidget />
        </MemoryRouter>
      );
      expect(html).toContain("پیگیری مشتری");
      expect(html).toContain("زمان شروع ثبت نشده");
      expect(html).not.toContain("NaN");
    } finally {
      card.active_tasks = previous;
    }
  });
});
