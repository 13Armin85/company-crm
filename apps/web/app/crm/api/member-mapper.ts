import type { Member } from "../types";

const initials = (name: string) =>
  name
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((word) => word[0])
    .join(" ");
export const mapMember = (row: Record<string, unknown>, index = 0): Member => {
  const person = (row.member ?? row) as Record<string, unknown>;
  const name =
    String(person.display_name ?? "").trim() ||
    `${person.first_name ?? ""} ${person.last_name ?? ""}`.trim() ||
    String(person.username ?? "").trim() ||
    "کاربر";
  return {
    id: String(person.id),
    membershipId: row.id ? String(row.id) : undefined,
    displayName: name,
    email: String(person.email ?? ""),
    timeZone: typeof person.user_timezone === "string" ? person.user_timezone : undefined,
    initials: initials(name),
    avatarUrl: person.avatar_url ? String(person.avatar_url) : person.avatar ? String(person.avatar) : undefined,
    role: Array.isArray(row.organization_roles)
      ? row.organization_roles.map((role) => String((role as { name: string }).name)).join("، ")
      : "",
    roles: Array.isArray(row.organization_roles) ? (row.organization_roles as Member["roles"]) : [],
    isActive: row.is_active !== false && person.is_active !== false,
    avatarColor: ["#2a4bd0", "#be185d", "#0e7490", "#b45309"][index % 4],
  };
};
