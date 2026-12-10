import { logicalPath } from "./navigation-paths";
import type { DeskShortcut } from "./api/desk-shortcuts";

export function selectedDeskTab(params: URLSearchParams, fallback: string) {
  return params.get("desk_tab") || params.get("tab") || fallback;
}

/** A second navigation location for the same page; its original route stays intact. */
export function deskShortcutHref(target: string) {
  const url = new URL(target, "http://crm.local");
  const path = logicalPath(url.pathname);
  return `/sections/home${path === "/" ? "" : path}${url.search}${url.hash}`;
}

export function isDeskShortcutPath(items: DeskShortcut[], pathname: string) {
  if (!/^\/sections\/home(?:\/|$)/.test(pathname)) return false;
  return items.some((item) => new URL(deskShortcutHref(item.to), "http://crm.local").pathname === pathname);
}

export function isDeskShortcutActive(item: DeskShortcut, current: string) {
  const target = new URL(deskShortcutHref(item.to), "http://crm.local");
  const location = new URL(current, "http://crm.local");
  target.searchParams.sort();
  location.searchParams.sort();
  return target.pathname === location.pathname && target.search === location.search;
}
