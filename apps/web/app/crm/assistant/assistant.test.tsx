import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router";
import { expect, it } from "vitest";
import { canAccessPath } from "../access/permission-map";
import { NavigationContext } from "../navigation";
import type { NavigationDocument } from "../navigation-paths";
import { AnswerPanel } from "./page";

const ticket = {
  code: "issues",
  path: "/issues",
  to: "/sections/work/issues",
  label: "کارها",
  icon: "ListTodo",
  end: false,
};
const navigation: NavigationDocument = {
  categories: [{ id: "work", label: "کارها", title: "کارها", icon: "ListTodo", to: "/sections/work", items: [ticket] }],
  routes: [{ ...ticket, category: "work" }],
  entities: [],
  design_pages: [],
  design_tabs: [],
  all_design_title: "",
  preferences: { design_sidebar: null },
};

it("requires both the assistant and report gates on categorized and direct paths", () => {
  const allowed = new Set(["Assistant.View"]);
  const can = (code: string) => allowed.has(code);
  expect(canAccessPath("/assistant", can)).toBe(false);
  allowed.add("Report.ViewAll");
  expect(canAccessPath("/sections/assistant/assistant", can)).toBe(true);
  allowed.delete("Assistant.View");
  expect(canAccessPath("/assistant", can)).toBe(false);
});

it("renders result rows as plain text and shows the permitted record link", () => {
  const markup = renderToStaticMarkup(
    <MemoryRouter>
      <NavigationContext.Provider value={navigation}>
        <AnswerPanel
          ask={() => undefined}
          answer={{
            answer_id: "answer",
            request_id: "request",
            answer_fa: "کارهای قابل مشاهده",
            status: "ok",
            as_of: "2026-12-13T10:00:00+03:30",
            table: {
              columns: [{ key: "title", label: "عنوان" }],
              rows: [{ key: "row", cells: ["<strong>آزمایشی</strong>"], link: "/issues/record" }],
              page: 1,
              pages: 1,
              total: 1,
            },
          }}
        />
      </NavigationContext.Provider>
    </MemoryRouter>
  );
  expect(markup).toContain("&lt;strong&gt;آزمایشی&lt;/strong&gt;");
  expect(markup).toContain('href="/sections/work/issues/record"');
  expect(markup).not.toContain("خروجی CSV");
});
