import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router";
import { expect, it } from "vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { canAccessPath } from "../access/permission-map";
import { NavigationContext } from "../navigation";
import type { NavigationDocument } from "../navigation-paths";
import { AnswerPanel } from "./page";
import { QuestionLibrary, filterQuestions } from "./questions";
import { AssistantChatView } from "./widget";
import { AssistantSuggestions } from "./suggestions";
import { AssistantResources } from "./resources";
import type { ResourceTab } from "./resources";
import { AssistantComposer } from "./composer";
import { AssistantEmptyState, isEmptyAnswer } from "./empty-state";

it.each<ResourceTab>(["questions", "suggestions", "saved"])(
  "keeps one resource pane active with keyboard-linked tabs when %s is selected",
  (active) => {
    const markup = renderToStaticMarkup(
      <AssistantResources
        active={active}
        onChange={() => {}}
        questions={<p>فهرست پرسش‌ها</p>}
        suggestions={<p>پیشنهادها</p>}
        saved={<p>تحلیل‌ها</p>}
      />
    );
    expect(markup.match(/role="tab"/g)).toHaveLength(3);
    expect(markup.match(/role="tabpanel"/g)).toHaveLength(3);
    expect(markup.match(/aria-selected="true"/g)).toHaveLength(1);
    expect(markup.match(/hidden=""/g)).toHaveLength(2);
    expect(markup).toMatch(
      new RegExp(`class="assistant-resource-panel is-${active}" role="tabpanel"[^>]*tabindex="0"`)
    );
    expect(markup).toContain("aria-controls=");
    expect(markup).toContain("aria-labelledby=");
  }
);

it("shows actionable live suggestions with urgent items first", () => {
  const client = new QueryClient();
  client.setQueryData(["crm-assistant-summary", ""], {
    metrics: [
      {
        key: "decline",
        label: "کاهش فعالیت",
        status: "ok",
        value: 2,
        severity: "medium",
        action: "بررسی دو بازه",
        question: "کمکاری",
      },
      {
        key: "urgent",
        label: "فوری",
        status: "ok",
        value: 1,
        severity: "high",
        action: "بررسی موعد",
        question: "تاخیر",
      },
    ],
  });
  const html = renderToStaticMarkup(
    <QueryClientProvider client={client}>
      <AssistantSuggestions onAsk={() => {}} />
    </QueryClientProvider>
  );
  expect(html).toContain("پیشنهاد برای بهبود");
  expect(html).toContain("بررسی دو بازه");
  expect(html.indexOf("فوری")).toBeLessThan(html.indexOf("کاهش فعالیت"));
});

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

it("allows typed chat and renders answers safely inside the widget", () => {
  const markup = renderToStaticMarkup(
    <MemoryRouter>
      <NavigationContext.Provider value={navigation}>
        <AssistantChatView
          turns={[
            {
              id: "one",
              question: "کارهای من؟",
              answer: {
                answer_fa: "<script>unsafe</script>",
                metrics: [{ key: "count", label: "تعداد", value: 0 }],
              } as never,
            },
          ]}
          question="پرسش جدید"
          pending={false}
          onChange={() => {}}
          onAsk={() => {}}
          fullPath="/assistant"
        />
      </NavigationContext.Provider>
    </MemoryRouter>
  );
  expect(markup).toContain('aria-label="پرسش از جست و جوی هوشمند در ویجت"');
  expect(markup).toContain("پرسش جدید");
  expect(markup).toContain("کارهای من؟");
  expect(markup).toContain("&lt;script&gt;unsafe&lt;/script&gt;");
  expect(markup).toContain("ارسال");
});

it.each([false, true])(
  "keeps personal starter questions and one full-view link accessible while pending=%s",
  (pending) => {
    const markup = renderToStaticMarkup(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter>
          <AssistantChatView
            turns={[]}
            question=""
            pending={pending}
            onChange={() => {}}
            onAsk={() => {}}
            onReset={() => {}}
            fullPath="/assistant"
          />
        </MemoryRouter>
      </QueryClientProvider>
    );
    expect(markup).toContain('aria-label="پرسش‌های پیشنهادی شخصی"');
    expect(markup).toContain("کارهای عقب‌افتاده من");
    expect(markup).toContain("برنامه امروز من");
    expect(markup).toContain("منتظر اقدام من");
    expect(markup.match(/href="\/assistant"/g)).toHaveLength(1);
    expect(markup).not.toContain('aria-label="گفت‌وگوی جدید"');
    const starters = markup.split('class="assistant-widget-starters"')[1].split("</div>")[0];
    expect(starters.match(/disabled=""/g)?.length ?? 0).toBe(pending ? 3 : 0);
    expect(markup.includes('class="assistant-widget-pending" role="status"')).toBe(pending);
  }
);

it("opens personal assistant without granting the reports module", () => {
  const allowed = new Set(["Assistant.View"]);
  const can = (code: string) => allowed.has(code);
  expect(canAccessPath("/assistant", can)).toBe(true);
  expect(canAccessPath("/reports", can)).toBe(false);
  allowed.add("Report.ViewAll");
  expect(canAccessPath("/sections/assistant/assistant", can)).toBe(true);
  allowed.delete("Assistant.View");
  expect(canAccessPath("/assistant", can)).toBe(false);
});

it("keeps personal actions reachable without giving access to workflow data", () => {
  expect(canAccessPath("/workflow-inbox", (code) => code === "Dashboard.Personal.Manage")).toBe(true);
  expect(canAccessPath("/workflow-inbox", () => false)).toBe(false);
});

it("lists available questions with search and category filters", () => {
  const items = [
    { intent: "tickets.overdue", title: "کارهای دیرکرده", examples: ["تیکت‌های عقب افتاده"] },
    { intent: "daily.summary", title: "گزارش روزانه", examples: ["گزارش امروز تیم"] },
  ];
  expect(filterQuestions(items, "tickets", "تیکت های")).toEqual([items[0]]);
  expect(filterQuestions(items, "all", "گزارش امروز")).toEqual([items[1]]);
  const markup = renderToStaticMarkup(<QuestionLibrary items={items} disabled={false} onChoose={() => undefined} />);
  expect(markup).toContain('<ol class="assistant-question-list">');
  expect(markup).toContain('aria-label="جست‌وجو در پرسش‌ها"');
  expect(markup).toContain("کارهای دیرکرده");
  expect(markup).not.toContain("<details");
});

it("labels ordinary members' questions as personal work and actions", () => {
  const markup = renderToStaticMarkup(
    <QuestionLibrary
      personal
      disabled={false}
      onChoose={() => {}}
      items={[
        { intent: "tickets.overdue", title: "کدام کارهایم عقب افتاده‌اند؟", examples: ["تیکت های عقب افتاده من"] },
        { intent: "calendar.today", title: "برنامه امروز من", examples: ["تقویم کاری من"] },
        { intent: "workflow.inbox", title: "منتظر اقدام من", examples: ["کارتابل گردش کار من"] },
      ]}
    />
  );
  expect(markup).toContain("از کارهای خودتان شروع کنید");
  expect(markup).toContain("کارهای من");
  expect(markup).toContain("برنامه و مرخصی من");
  expect(markup).toContain("اقدام‌های من");
  expect(markup).not.toContain("تیم و سازمان");
});

it("shows personal follow-ups and evidence actions instead of organization suggestions", () => {
  const client = new QueryClient();
  client.setQueryData(["crm-assistant-summary", ""], {
    mode: "personal",
    metrics: [
      {
        key: "tickets.overdue",
        label: "کار عقب‌افتاده من",
        status: "ok",
        value: 1,
        severity: "high",
        action: "درخواست تمدید را از تیکت ثبت کنید.",
        question: "تیکت های عقب افتاده من",
      },
    ],
  });
  const markup = renderToStaticMarkup(
    <QueryClientProvider client={client}>
      <AssistantSuggestions onAsk={() => {}} />
    </QueryClientProvider>
  );
  expect(markup).toContain("نیازمند پیگیری من");
  expect(markup).toContain("درخواست تمدید را از تیکت ثبت کنید.");
  expect(markup).not.toContain("پیشنهاد برای بهبود");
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

it("keeps one accessible search surface with a clear action and pending cancellation", () => {
  const markup = renderToStaticMarkup(
    <AssistantComposer value="کارهای من" onChange={() => {}} onSubmit={() => {}} pending={false} personal />
  );
  expect(markup.match(/<textarea/g)).toHaveLength(1);
  expect(markup).toContain('for="assistant-question-input"');
  expect(markup).toContain('aria-describedby="assistant-question-input-hint"');
  expect(markup).toContain('aria-label="پاک کردن پرسش"');
  expect(markup).toContain("کارها، مهلت‌ها و اقدام‌های مربوط به خودتان");
  const pending = renderToStaticMarkup(
    <AssistantComposer value="" onChange={() => {}} onSubmit={() => {}} pending onCancel={() => {}} />
  );
  expect(pending).toContain('aria-busy="true"');
  expect(pending).toContain("توقف");
  expect(pending).not.toContain('aria-label="پاک کردن پرسش"');
});

it.each(["no_data", "unsupported", "clarification_required"])(
  "offers a safe recovery state for %s without an empty table or export controls",
  (status) => {
    const markup = renderToStaticMarkup(
      <MemoryRouter>
        <AnswerPanel
          ask={() => {}}
          onEdit={() => {}}
          answer={{
            answer_id: "empty",
            request_id: "request",
            answer_fa: "اطلاعاتی پیدا نشد",
            as_of: "2026-12-13T10:00:00+03:30",
            status,
            metrics: [{ key: "count", label: "تعداد", value: 0, status: "ok" }],
            table: { columns: [], rows: [], total: 0, pages: 0, page: 1 },
            capabilities: [{ intent: "tickets.list", title: "کارهای من", examples: ["فهرست تیکت های من"] }],
          }}
        />
      </MemoryRouter>
    );
    expect(markup).toContain("assistant-empty-state");
    expect(markup).toContain("ویرایش پرسش");
    expect(markup).toContain("کارهای من");
    expect(markup).not.toContain("<table");
    expect(markup).not.toContain("خروجی CSV");
    expect(markup).not.toContain("assistant-metrics");
  }
);

it("keeps denied access separate from no-result guidance and bounds suggested questions", () => {
  expect(isEmptyAnswer("forbidden")).toBe(false);
  expect(isEmptyAnswer("unavailable")).toBe(false);
  const suggestions = Array.from({ length: 5 }, (_, i) => ({
    intent: String(i),
    title: `گزینه ${i}`,
    examples: ["کارهای من"],
  }));
  const markup = renderToStaticMarkup(
    <AssistantEmptyState
      status="no_data"
      message="<script>unsafe</script>"
      suggestions={suggestions}
      onChoose={() => {}}
    />
  );
  expect(markup).toContain("&lt;script&gt;unsafe&lt;/script&gt;");
  expect(markup.match(/<button/g)).toHaveLength(3);
});

it("uses compact recovery guidance in the widget instead of showing an empty table", () => {
  const markup = renderToStaticMarkup(
    <MemoryRouter>
      <NavigationContext.Provider value={navigation}>
        <AssistantChatView
          turns={[
            {
              id: "empty",
              question: "جستجو",
              answer: { status: "no_data", answer_fa: "چیزی پیدا نشد", table: { columns: [], rows: [] } } as never,
            },
          ]}
          question=""
          pending={false}
          onChange={() => {}}
          onAsk={() => {}}
          fullPath="/assistant"
        />
      </NavigationContext.Provider>
    </MemoryRouter>
  );
  expect(markup).toContain("assistant-empty-state is-compact");
  expect(markup).toContain("ویرایش پرسش");
  expect(markup).not.toContain("<table");
});
