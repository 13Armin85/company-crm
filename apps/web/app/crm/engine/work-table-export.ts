import { api } from "../api";
import { saveDownload } from "../csv";
import { downloadFilename } from "../components/download-file";
import { tableQueryParams } from "../table-query";
import type { TableParams } from "../table-query";
import type { GridExportOptions } from "./main-table-grid";

export function workExportParams(params: TableParams, options: GridExportOptions, localFilters = false) {
  const columns = options.columns.filter((column) => column.field !== "native:عملیات");
  const fields = new Set(columns.map((column) => column.field));
  const sort: { field: string; direction: "asc" | "desc" }[] = [];
  if (options.group && fields.has(options.group)) sort.push({ field: options.group, direction: "asc" });
  if (options.sort && options.sort !== options.group && fields.has(options.sort))
    sort.push({ field: options.sort, direction: options.direction });
  return tableQueryParams({
    ...params,
    export: "csv",
    include_counts: false,
    counts_only: false,
    page: undefined,
    page_size: undefined,
    export_columns: JSON.stringify(columns),
    export_sort: JSON.stringify(sort),
    export_row_ids:
      localFilters && Object.values(options.filters).some((values) => values.length)
        ? JSON.stringify(options.rowIds)
        : undefined,
  });
}

export async function downloadWorkTable(
  slug: string,
  params: TableParams,
  options: GridExportOptions,
  localFilters = false
) {
  const response = await api.post<Blob>(
    `/api/workspaces/${slug}/tasks/table/`,
    workExportParams(params, options, localFilters),
    { responseType: "blob", timeout: 120_000 }
  );
  if (!String(response.headers["content-type"] || "").includes("text/csv"))
    throw new Error("پاسخ خروجی CSV معتبر نیست.");
  saveDownload(response.data, downloadFilename(String(response.headers["content-disposition"] || ""), "کارها.csv"));
}
