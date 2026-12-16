import { performance } from "node:perf_hooks";
import { writeFileSync } from "node:fs";
import { afterEach, expect, it, vi } from "vitest";
import { displayPersianDate, validTimeZone, zonedDateTime } from "@plane/ui";
import { persianDate, plainText } from "./utils";

afterEach(() => vi.restoreAllMocks());

it("keeps repeated table date rendering bounded without caching record values", () => {
  const nativeFormatter = Intl.DateTimeFormat;
  const constructor = vi.spyOn(Intl, "DateTimeFormat").mockImplementation(function (locale, options) {
    return new nativeFormatter(locale, options);
  } as typeof Intl.DateTimeFormat);
  const start = performance.now();
  for (let index = 0; index < 250; index++) {
    expect(zonedDateTime("2026-12-15T21:15:00Z", "Asia/Tehran")?.date).toBe("2026-12-16");
    expect(
      persianDate("2026-12-15T21:15:00Z", { year: "numeric", hour: "2-digit", timeZone: "Asia/Tehran" })
    ).toContain("۰۰:۴۵");
    expect(displayPersianDate("2026-12-16")?.jy).toBe(1405);
  }
  const metrics = { formatterConstructions: constructor.mock.calls.length, ms: performance.now() - start };
  console.log("RENDER_DATE_COST", JSON.stringify(metrics));
  if (process.env.PERFORMANCE_RESULT_PATH) writeFileSync(process.env.PERFORMANCE_RESULT_PATH, JSON.stringify(metrics));
  if (process.env.PERFORMANCE_BASELINE !== "1") expect(constructor.mock.calls.length).toBeLessThanOrEqual(4);
});

it("keeps timezone conversions separate and reads the new instant every time", () => {
  expect(zonedDateTime("2026-12-15T21:15:00Z", "UTC")?.date).toBe("2026-12-15");
  expect(zonedDateTime("2026-12-15T21:15:00Z", "Asia/Tehran")?.date).toBe("2026-12-16");
  expect(zonedDateTime("2026-12-16T21:15:00Z", "Asia/Tehran")?.date).toBe("2026-12-17");
  expect(validTimeZone("invalid/timezone")).toBe("Asia/Tehran");
  expect(zonedDateTime("invalid")).toBeUndefined();
});

it.each([
  [" عنوان   ساده ", "عنوان ساده"],
  ["<p>عنوان</p><p>بعدی</p>", "عنوان بعدی"],
  ["&lt;b&gt;عنوان&lt;/b&gt;", "عنوان"],
  ["&amp;lt;b&amp;gt;عنوان&amp;lt;/b&amp;gt;", "عنوان"],
  ["متن &amp; ادامه", "متن & ادامه"],
  ['<img src=x onerror="alert(1)">متن', "متن"],
])("preserves plain-text presentation and markup stripping for %s", (input, expected) => {
  expect(plainText(input)).toBe(expected);
});
