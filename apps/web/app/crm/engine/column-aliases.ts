export function canonicalSurfaceColumn(code: string, column: string): string {
  return ["ticket", "task"].includes(code) &&
    ["native:موعد", "native:تاریخ اتمام", "native:سررسید", "field:due_date", "engine:due_date"].includes(column)
    ? "native:مهلت انجام"
    : column;
}

export function canonicalSurfaceColumns(code: string, columns: string[]): string[] {
  return [...new Set(columns.map((column) => canonicalSurfaceColumn(code, column)))];
}
