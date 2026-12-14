import { describe, expect, it } from "vitest";
import { automaticDefaultMode, fixedDefaultValue } from "./default-value-editor";

describe("automatic defaults in form bindings", () => {
  it("displays inherited constants and preserves explicit empty, false and zero overrides", () => {
    expect(fixedDefaultValue({ field: "status" }, { default: "review" })).toBe("review");
    expect(fixedDefaultValue({ field: "status", default: null }, { default: "review" })).toBeNull();
    expect(fixedDefaultValue({ field: "number", default: 0 }, { default: 5 })).toBe(0);
    expect(fixedDefaultValue({ field: "flag", default: false }, { default: true })).toBe(false);
    expect(fixedDefaultValue({ field: "date" }, { default_dynamic: "today" })).toBeNull();
  });
  it("shows the inherited dynamic default until this form overrides it", () => {
    const config = { default_dynamic: "today" as const };
    expect(automaticDefaultMode({ field: "due" }, config)).toBe("today");
    expect(automaticDefaultMode({ field: "due", default: null }, config)).toBe("");
    expect(automaticDefaultMode({ field: "due", default: { dynamic: "now" } }, config)).toBe("now");
  });

  it("uses the field's dynamic object when no form override exists", () => {
    expect(automaticDefaultMode({ field: "owner" }, { default: { dynamic: "current_user" } })).toBe("current_user");
  });
});
