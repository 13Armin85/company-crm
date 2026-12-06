/** Excel-compatible CSV, with quoted cells and spreadsheet formula protection. */
export function csvCell(value: unknown): string {
  const text = value == null ? "" : String(value);
  const safe = /^[\t\r\n]|^\s*[=+@-]/.test(text) ? "'" + text : text;
  return `"${safe.replaceAll('"', '""')}"`;
}

export function csvDocument(rows: unknown[][]): string {
  return "\ufeff" + rows.map((row) => row.map(csvCell).join(",")).join("\r\n") + "\r\n";
}

function nodeText(node: Node): string {
  if (node.nodeType === Node.TEXT_NODE) return node.textContent || "";
  if (!(node instanceof Element)) return "";
  if (node.matches('svg,script,style,[hidden],[aria-hidden="true"],.avatar,.sr-only,.studio-sr-only')) return "";
  const style = getComputedStyle(node);
  if (style.display === "none" || style.visibility === "hidden") return "";
  if (node instanceof HTMLInputElement) {
    if (["button", "submit", "reset", "hidden", "file"].includes(node.type)) return "";
    if (["checkbox", "radio"].includes(node.type)) return node.checked ? "بله" : "خیر";
    return node.value;
  }
  if (node instanceof HTMLSelectElement) return Array.from(node.selectedOptions, (option) => option.text).join("، ");
  if (node instanceof HTMLTextAreaElement) return node.value;
  return Array.from(node.childNodes, nodeText).join(" ");
}

/** Use the labels users see, including the selected value of inline inputs. */
export function displayedCellText(element: Element): string {
  return nodeText(element)
    .replace(/[^\S\r\n]+/g, " ")
    .trim();
}

export function saveDownload(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename.replace(/[\\/\r\n]/g, "_");
  document.body.append(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}
