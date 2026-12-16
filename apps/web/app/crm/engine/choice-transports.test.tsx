import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { SchemaFormProps, SchemaField } from "@plane/ui";
import { DefaultValueEditor } from "./default-value-editor";
import { useSurfaceTransport } from "./surface";

const state = vi.hoisted(() => ({
  props: null as SchemaFormProps | null,
  load: null as ReturnType<typeof useSurfaceTransport>["loadOptions"] | null,
  get: vi.fn(),
}));
vi.mock("@plane/ui", async () => ({
  ...(await vi.importActual<typeof import("@plane/ui")>("@plane/ui")),
  SchemaDrivenForm: (props: SchemaFormProps) => {
    state.props = props;
    return null;
  },
}));
vi.mock("../api", async () => ({
  ...(await vi.importActual<typeof import("../api")>("../api")),
  api: { get: state.get },
  useMembers: () => ({ data: [] }),
  useOrganizationRoles: () => ({ data: [] }),
  useOrganizationUnits: () => ({ data: [] }),
}));
vi.mock("./api", async () => ({
  ...(await vi.importActual<typeof import("./api")>("./api")),
  useEngineSlug: () => "example",
  useEngineCatalog: () => ({ data: { entities: [{ id: "customer-id", code: "customers" }] } }),
  useEngineDefinitions: () => ({ data: [] }),
}));

beforeEach(() => {
  state.get.mockReset();
  state.props = null;
  state.load = null;
});

describe("choice transports", () => {
  it.each([false, true])(
    "uses the saved municipality reference scope even without its catalog page, resolve=%s",
    async (resolve) => {
      const city = { id: "city-id", title: "شهرداری مرکزی" };
      state.get.mockResolvedValue({ data: { results: [city], count: 1 } });
      renderToStaticMarkup(
        <DefaultValueEditor
          field={{
            id: "relation-id",
            code: "municipality",
            kind: "relation",
            relation_entity: "private-catalog",
            config: {},
          }}
          value={resolve ? city.id : null}
          onChange={() => {}}
        />
      );
      const props = state.props!;
      const result = await props.loadOptions!(
        props.schema.fields[0],
        "",
        1,
        undefined,
        resolve ? [city.id] : undefined,
        resolve
      );
      expect(result.results).toEqual([city]);
      expect(state.get).toHaveBeenCalledTimes(1);
      expect(state.get).toHaveBeenCalledWith(
        "/api/workspaces/example/engine/condition-options/municipality/",
        expect.objectContaining({ params: expect.objectContaining({ resolve, page_size: resolve ? 100 : 30 }) })
      );
    }
  );
  it("loads ticket status defaults from their configured provider without requiring a project", async () => {
    state.get.mockResolvedValue({ data: { results: [{ id: "review", title: "در دست بررسی" }], count: 1 } });
    renderToStaticMarkup(
      <DefaultValueEditor
        field={{
          id: "status-id",
          code: "ticket_state",
          kind: "select",
          config: { provider: "work_states", depends_on: "project", parent_required: true },
        }}
        value="review"
        onChange={() => {}}
      />
    );
    const props = state.props!;
    const field = props.schema.fields[0];
    expect(field.config.parent_required).toBe(false);
    expect(field.config.depends_on).toBeUndefined();
    const options = await props.loadOptions!(field, "بررسی", 1, undefined, ["review"], true);
    expect(options.results[0].title).toBe("در دست بررسی");
    expect(state.get).toHaveBeenCalledWith(
      "/api/workspaces/example/engine/condition-options/ticket_state/",
      expect.objectContaining({
        params: expect.objectContaining({ selected: "review", resolve: true, page_size: 100 }),
      })
    );
  });

  it("resolves relation defaults when the target is stored as a code", async () => {
    state.get.mockResolvedValue({ data: { id: "record-id", title: "شهرداری مرکزی" } });
    renderToStaticMarkup(
      <DefaultValueEditor
        field={{ code: "customer", kind: "relation", config: {}, relation_entity: "customers" }}
        onChange={() => {}}
      />
    );
    const props = state.props!;
    const options = await props.loadOptions!(props.schema.fields[0], "", 1, undefined, ["record-id"], true);
    expect(options.results).toEqual([{ id: "record-id", title: "شهرداری مرکزی" }]);
  });

  it.each([true, false])("routes table option lookups to the correct source, engine=%s", async (engine) => {
    function Probe() {
      state.load = useSurfaceTransport("ticket", "", engine).loadOptions;
      return null;
    }
    renderToStaticMarkup(<Probe />);
    state.get.mockResolvedValue({ data: { results: [{ id: "person-id", title: "نام گیرنده" }], count: 1 } });
    const field = { code: "ticket_assignees", config: {} } as SchemaField;
    const options = await state.load!(field, "", 1, undefined, ["person-id"], true);
    expect(options.results[0].title).toBe("نام گیرنده");
    expect(state.get).toHaveBeenCalledWith(
      `/api/workspaces/example/engine/${engine ? "entities" : "surfaces"}/ticket/options/ticket_assignees/`,
      expect.objectContaining({
        params: expect.objectContaining({ selected: "person-id", resolve: true, page_size: 100 }),
      })
    );
  });
});
