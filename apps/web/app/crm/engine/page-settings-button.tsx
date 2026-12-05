import { useState } from "react";
import { Button } from "../components";
import { AccessModal } from "../access/components";
import { DefinitionEditor } from "./definition-editor";
import type { EntityDefinition } from "./api";

export function PageSettingsButton({ entity }: { entity?: EntityDefinition }) {
  const [open, setOpen] = useState(false);
  if (!entity || entity.adapter || !entity.page_management?.can_manage) return null;
  return (
    <>
      <Button variant="secondary" onClick={() => setOpen(true)}>
        تنظیمات صفحه
      </Button>
      {open && (
        <AccessModal title="تنظیمات صفحه" onClose={() => setOpen(false)}>
          <DefinitionEditor kind="entities" row={entity} onClose={() => setOpen(false)} />
        </AccessModal>
      )}
    </>
  );
}
