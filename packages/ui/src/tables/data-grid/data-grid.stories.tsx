import type { Meta, StoryObj } from "@storybook/react";
import { useMemo, useRef } from "react";
import { DataGrid, GridGap } from "./data-grid";

function Example({ count = 100, columnCount = 50 }: { count?: number; columnCount?: number }) {
  const scroll = useRef<HTMLDivElement>(null);
  const rows = useMemo(
    () => Array.from({ length: count }, (_, i) => ({ id: `record-${i}`, title: `رکورد ${i + 1}` })),
    [count]
  );
  const columns = useMemo(
    () =>
      Array.from({ length: columnCount }, (_, i) => ({
        id: `field-${i}`,
        width: 180,
        pin: i === 0 ? ("right" as const) : ("" as const),
      })),
    [columnCount]
  );
  return (
    <div dir="rtl" ref={scroll} style={{ height: 480, overflow: "auto" }}>
      <DataGrid
        scrollRef={scroll}
        rows={rows}
        columns={columns}
        getRowId={(row) => row.id}
        rowHeight={64}
        style={{ tableLayout: "fixed", borderCollapse: "separate", width: columns.length * 180 }}
        renderHeader={(slots) => (
          <tr>
            {slots.map((slot) =>
              slot.gap ? (
                <GridGap key={`gap:${slot.index}`} width={slot.width} header />
              ) : (
                <th key={slot.index} style={{ width: slot.width }}>
                  ستون {slot.index + 1}
                </th>
              )
            )}
          </tr>
        )}
        renderRow={(row, slots) => (
          <tr data-entry-key={row.id} style={{ height: 64 }}>
            {slots.map((slot) =>
              slot.gap ? (
                <GridGap key={`gap:${slot.index}`} width={slot.width} />
              ) : (
                <td key={slot.index} data-grid-column-index={slot.index} style={{ width: slot.width }}>
                  {row.title} · {slot.index + 1}
                </td>
              )
            )}
          </tr>
        )}
      />
    </div>
  );
}
const meta = {
  title: "Tables/Unified data grid",
  component: Example,
  args: { count: 100, columnCount: 50 },
} satisfies Meta<typeof Example>;
export default meta;
type Story = StoryObj<typeof meta>;
export const Wide: Story = {};
export const Small: Story = { args: { count: 25, columnCount: 10 } };
