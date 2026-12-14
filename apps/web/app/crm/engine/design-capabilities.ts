import type { EntityDefinition } from "./api";
import type { SurfaceSchema } from "./surface";

export type DesignTab = "fields" | "layout" | "preview" | "versions" | "table" | "rules" | "relations" | "workflow";
export type DesignCapabilities = { form: boolean; table: boolean; workflow: boolean };
type Entity = Pick<EntityDefinition, "adapter" | "parent">;

export function designCapabilities(
  entity?: Entity,
  surface?: Partial<SurfaceSchema>,
  parent?: Entity
): DesignCapabilities {
  const adapter = (parent || entity)?.adapter;
  if (entity && adapter === "leave_request") return { form: false, table: false, workflow: true };
  return {
    form: Boolean(entity || surface?.native_fields?.length || surface?.form || surface?.definition?.fields.length),
    // Native subtypes share their parent's page; custom entities have their own record list.
    table: entity
      ? (!entity.parent || !adapter) && (surface ? Boolean(surface.native_columns?.length) : !adapter)
      : Boolean(surface?.native_columns?.length),
    workflow: Boolean(entity && !["user", "unit", "project"].includes(adapter || "")),
  };
}

export function availableDesignTab(requested: string, capabilities: DesignCapabilities): DesignTab | null {
  if (["fields", "layout", "preview", "versions", "rules", "relations"].includes(requested) && capabilities.form)
    return requested as DesignTab;
  if (requested === "table" && capabilities.table) return "table";
  if (requested === "workflow" && capabilities.workflow) return "workflow";
  return capabilities.form ? "layout" : capabilities.table ? "table" : capabilities.workflow ? "workflow" : null;
}
