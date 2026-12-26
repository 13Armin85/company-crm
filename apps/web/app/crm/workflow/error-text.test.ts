import { describe, expect, it } from "vitest";
import { workflowErrorText } from "./error-text";
describe("simple Persian workflow errors", () => {
  it("explains a project membership error and its remedy", () => {
    const text = workflowErrorText(
      "شروع ممکن نشد: {'user_id': ErrorDetail(string='گیرنده باید عضو فعال پروژهٔ این تیکت باشد.', code='invalid')}"
    );
    expect(text).toContain("مدیر پروژه");
    expect(text).not.toMatch(/[A-Za-z{}]/);
  });
  it("extracts validation messages without exposing internal field names", () => {
    expect(
      workflowErrorText("{'target_minutes': ErrorDetail(string='مهلت مرحله را تعیین کنید.', code='invalid')}")
    ).toBe("مهلت مرحله را تعیین کنید.");
  });
  it("keeps readable Persian and localizes numbers", () => {
    expect(workflowErrorText("بیش از 20 مرحله اجرا شده است.")).toContain("۲۰");
  });
  it.each([null, "", "ValueError: Unknown assignee", "<script>alert(1)</script>"])(
    "has a safe Persian fallback: %s",
    (value) => {
      expect(workflowErrorText(value)).not.toMatch(/[A-Za-z<>]/);
      expect(workflowErrorText(value)).toContain("مدیر سامانه");
    }
  );
});
