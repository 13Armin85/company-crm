import { readFileSync } from "node:fs";
import { afterEach, describe, expect, it, vi } from "vitest";
import { matchesCondition } from "@plane/ui";
import type { Condition, EntityFormSchema, FieldConfig, FieldKind, FormValues } from "@plane/ui";

type ContractCase = {
  id: string;
  fields: Record<string, { kind: FieldKind; config?: FieldConfig }>;
  rule: Condition;
  values: FormValues;
  expected: boolean | Record<string, boolean>;
};
// Shared data lives inside the API tree so the isolated API Docker suite also includes it.
const contract = JSON.parse(
  readFileSync(new URL("../../../../../api/plane/tests/fixtures/entity_condition_cases.json", import.meta.url), "utf8")
) as { clock: string; zones: string[]; cases: ContractCase[] };

afterEach(() => vi.useRealTimers());

describe.each(contract.zones)("browser/API condition contract in %s", (zone) => {
  it.each(contract.cases)("$id", (testCase) => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date(contract.clock));
    const schema = {
      time_zone: zone,
      fields: Object.entries(testCase.fields).map(([code, field]) => ({
        code,
        kind: field.kind,
        config: field.config ?? {},
      })),
    } as EntityFormSchema;
    const expected = typeof testCase.expected === "boolean" ? testCase.expected : testCase.expected[zone];
    expect(matchesCondition(testCase.rule, testCase.values, schema)).toBe(expected);
  });
});
