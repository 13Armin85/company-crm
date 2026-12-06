import { describe, expect, it } from "vitest";
import { csvCell, csvDocument } from "./csv";
import { downloadFilename } from "./components/download-file";

describe("CSV files", () => {
  it("quotes Persian, commas, multiline text and double quotes without losing data", () => {
    expect(csvCell('متن, "سلام"\nخط دوم')).toBe('"متن, ""سلام""\nخط دوم"');
    expect(csvCell(null)).toBe('""');
    expect(csvDocument([["عنوان"], ["متن فارسی"]])).toBe('\ufeff"عنوان"\r\n"متن فارسی"\r\n');
  });
  it.each(["=1+2", "  =1+2", "\n@SUM(A1)", "\t+1", "@x", "-12"])("keeps formula-like text literal: %s", (value) => {
    expect(csvCell(value)).toBe(`"'${value}"`);
  });
  it("preserves headers even when there are no rows", () => {
    expect(csvDocument([["عنوان", "پروژه"]])).toBe('\ufeff"عنوان","پروژه"\r\n');
  });
  it("uses encoded and ordinary download names with a fallback", () => {
    expect(downloadFilename("attachment; filename*=UTF-8''%D9%81%D8%A7%DB%8C%D9%84.csv", "table.csv")).toBe("فایل.csv");
    expect(downloadFilename('attachment; filename="data.csv"', "table.csv")).toBe("data.csv");
    expect(downloadFilename("", "table.csv")).toBe("table.csv");
  });
});
