import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MainTableGrid } from "../../../apps/web/app/crm/engine/main-table-grid";
import { useState } from "react";
import { SchemaDataGrid } from "@plane/ui";
import type { SchemaGridColumn } from "@plane/ui";
import "../../../apps/web/styles/index.css";
import "../../../apps/web/styles/workspace.css";
const params = new URLSearchParams(location.search),
  count = Number(params.get("rows") || 100),
  columnCount = Number(params.get("cols") || 100);
const rows = Array.from({ length: count }, (_, i) => ({ id: `row-${i}`, value: `ردیف ${i}` }));
const columns: SchemaGridColumn[] = Array.from({ length: columnCount }, (_, i) => ({
  field: `column-${i}`,
  title: `ستون ${i}`,
  width: 180,
  pin: i === columnCount - 1 ? ("left" as const) : ("" as const),
}));
Object.assign(window, { cellRenders: 0, textReads: 0, benchmarkStarted: performance.now() });
const probe = window as unknown as Window & { cellRenders: number; textReads: number; updateRow: () => void };
function Fixture() {
  const [selected, onChange] = useState<string[]>([]),
    [data, setData] = useState(rows),
    [tracks, onColumnsChange] = useState(columns);
  probe.updateRow = () =>
    setData((values) => values.map((row, i) => (i === 0 ? { ...row, value: "edited-value" } : row)));
  const renderCell = (row: (typeof rows)[number], column: (typeof columns)[number]) => {
    probe.cellRenders++;
    return (
      <span>
        {row.value} / {column.title}
      </span>
    );
  };
  return (
    <QueryClientProvider client={new QueryClient()}>
      <main style={{ padding: 16 }} dir="rtl">
        {params.get("schema") === "1" ? (
          <SchemaDataGrid
            columns={tracks}
            onColumnsChange={onColumnsChange}
            rows={data}
            renderCell={renderCell}
            selected={selected}
            onSelect={onChange}
          />
        ) : (
          <MainTableGrid
            storageKey="grid-benchmark"
            columns={tracks}
            rows={data}
            allowExport
            cellVersion={(row) => row}
            renderVersion="fixture-v1"
            selection={{ ids: selected, onChange, limit: 50, label: (id) => id }}
            renderCell={renderCell}
            cellText={(row, column) => {
              probe.textReads++;
              return `${row.value}/${column}`;
            }}
          />
        )}
      </main>
    </QueryClientProvider>
  );
}
createRoot(document.getElementById("root")!).render(<Fixture />);
