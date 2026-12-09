import { ErrorNotice } from "../error-state";
import { useEffect, useState } from "react";
import { Link, Navigate, useSearchParams } from "react-router";
import { Menu, MenuButton, MenuItem, MenuItems } from "@headlessui/react";
import { KeyRound, MoreHorizontal, Pencil, Plus, Power, ShieldCheck, Trash2, UsersRound } from "lucide-react";
import { useSaveOrganizationRole, useDeleteOrganizationObject, useWorkspaceAccess, errorMessage } from "../api";
import { Button, PageHeader, SearchBox, Skeleton } from "../components";
import { AccessModal } from "../access/components";
import { useUIStore } from "../store";
import type { OrganizationRole } from "../types";
import { useRolesTable } from "../table-hooks";
import { useDebouncedValue, useTablePaging } from "../table-query";
import { TablePagination } from "../table-pagination";
import { SurfaceForm, SurfaceTable } from "../engine/surface";
import "../../../styles/roles.css";

export function RoleActionItems({
  role,
  can,
  busy,
  onEdit,
  onToggle,
  onDelete,
}: {
  role: OrganizationRole;
  can: (permission: string) => boolean;
  busy: boolean;
  onEdit: () => void;
  onToggle: () => void;
  onDelete: () => void;
}) {
  return (
    <>
      {(can("Role.View") || can("Role.Permission.Assign")) && (
        <MenuItem as={Link} to={`/roles/${role.id}/permissions`} className="issue-action-item">
          <KeyRound size={16} />
          {can("Role.Permission.Assign") ? "مدیریت مجوزها" : "مشاهده مجوزها"}
        </MenuItem>
      )}
      {can("Role.Edit") && (
        <MenuItem as="button" className="issue-action-item" disabled={busy} onClick={onEdit}>
          <Pencil size={16} />
          ویرایش اطلاعات
        </MenuItem>
      )}
      {can("Role.Disable") && (
        <MenuItem as="button" className="issue-action-item" disabled={busy} onClick={onToggle}>
          <Power size={16} />
          {role.isActive ? "غیرفعال کردن" : "فعال کردن"}
        </MenuItem>
      )}
      {!role.systemKey && can("Role.Delete") && (
        <MenuItem as="button" className="issue-action-item is-danger" disabled={busy} onClick={onDelete}>
          <Trash2 size={16} />
          حذف نقش
        </MenuItem>
      )}
    </>
  );
}

export default function RolesPage() {
  const slug = useUIStore((state) => state.workspaceSlug) ?? "";
  const { data: access, isLoading: accessLoading } = useWorkspaceAccess();
  const save = useSaveOrganizationRole(slug);
  const remove = useDeleteOrganizationObject(slug, "roles");
  const [editing, setEditing] = useState<OrganizationRole>();
  const [deleting, setDeleting] = useState<OrganizationRole>();
  const [query, setQuery] = useState("");
  const [params] = useSearchParams();
  const searchParam = params.get("search") ?? "";
  useEffect(() => setQuery(searchParam), [searchParam]);
  const search = useDebouncedValue(query);
  const paging = useTablePaging("roles", search);
  const table = useRolesTable({ q: search, ...paging, enabled: access?.can("Role.View") ?? false });
  const roles = table.data?.rows ?? [];
  const { isLoading, error } = table;
  if (accessLoading) return <Skeleton rows={5} />;
  if (!access?.can("Role.View")) return <Navigate to="/my-work" replace />;
  return (
    <div className="roles-page">
      <PageHeader
        eyebrow="مدیریت سازمان"
        title="نقش‌های سازمانی"
        description="اطلاعات نقش و مجوزهای آن در فرم‌های مستقل مدیریت می‌شوند."
        actions={
          access.can("Role.Create") && (
            <Button
              icon={Plus}
              onClick={() => {
                save.reset();
                setEditing({ id: "", name: "", description: "", permissionIds: [], isActive: true });
              }}
            >
              نقش جدید
            </Button>
          )
        }
      />
      <ErrorNotice message={error && errorMessage(error, "دریافت فهرست نقش‌های سازمانی انجام نشد")} />
      <ErrorNotice message={save.error && !editing && errorMessage(save.error, "تغییر وضعیت انجام نشد.")} />
      <section className="table-card roles-table-card" aria-label="فهرست نقش‌های سازمانی" aria-busy={table.isFetching}>
        <div className="roles-toolbar">
          <div className="roles-toolbar-title">
            <span className="roles-heading-icon">
              <ShieldCheck size={21} />
            </span>
            <div>
              <h2>نقش‌ها و دسترسی‌ها</h2>
              <small>
                {(table.data?.count ?? 0).toLocaleString("fa-IR")} نقش{search ? " در نتیجهٔ جستجو" : " سازمانی"}
              </small>
            </div>
          </div>
          <SearchBox value={query} onChange={setQuery} placeholder="جستجوی نام یا توضیح نقش…" />
        </div>
        {isLoading ? (
          <Skeleton rows={5} />
        ) : (
          <>
            <SurfaceTable code="roles" className="roles-table">
              <thead>
                <tr>
                  <th>نام نقش</th>
                  <th>توضیح</th>
                  <th>وضعیت</th>
                  <th>مجوزها</th>
                  <th>کاربران دارای نقش</th>
                  <th>عملیات</th>
                </tr>
              </thead>
              <tbody>
                {roles.map((role) => (
                  <tr key={role.id}>
                    <td data-label="نام نقش">
                      <div className="role-name-cell">
                        <span className="role-symbol">
                          <ShieldCheck size={17} />
                        </span>
                        <div>
                          <Link to={`/roles/${role.id}/permissions`}>{role.name}</Link>
                          {role.systemKey && <small className="role-system-badge">نقش سیستمی</small>}
                        </div>
                      </div>
                    </td>
                    <td data-label="توضیح" className="roles-description">
                      <span className="crm-truncate">{role.description || "—"}</span>
                    </td>
                    <td data-label="وضعیت">
                      <span className={`roles-status ${role.isActive ? "is-active" : "is-inactive"}`}>
                        {role.isActive ? "فعال" : "غیرفعال"}
                      </span>
                    </td>
                    <td data-label="مجوزها">
                      <span className="role-metric">
                        <KeyRound size={14} />
                        {role.permissionIds.length.toLocaleString("fa-IR")}
                      </span>
                    </td>
                    <td data-label="کاربران دارای نقش">
                      <span className="role-metric">
                        <UsersRound size={15} />
                        {(role.userCount ?? 0).toLocaleString("fa-IR")}
                      </span>
                    </td>
                    <td data-label="عملیات" className="row-actions roles-actions">
                      <Menu>
                        <MenuButton className="plain-icon role-menu-button" aria-label={`عملیات نقش ${role.name}`}>
                          <MoreHorizontal size={19} />
                        </MenuButton>
                        <MenuItems
                          className="action-menu issue-action-menu"
                          anchor="bottom end"
                          portal
                          modal={false}
                          dir="rtl"
                        >
                          <RoleActionItems
                            role={role}
                            can={access.can}
                            busy={save.isPending || remove.isPending}
                            onEdit={() => {
                              save.reset();
                              setEditing(role);
                            }}
                            onToggle={() => save.mutate({ id: role.id, isActive: !role.isActive })}
                            onDelete={() => {
                              remove.reset();
                              setDeleting(role);
                            }}
                          />
                        </MenuItems>
                      </Menu>
                    </td>
                  </tr>
                ))}
                {!roles.length && (
                  <tr>
                    <td colSpan={6}>
                      <div className="roles-empty">
                        <ShieldCheck size={25} />
                        <strong>نقشی پیدا نشد</strong>
                        <span>عبارت جستجو را تغییر دهید یا یک نقش جدید بسازید.</span>
                      </div>
                    </td>
                  </tr>
                )}
              </tbody>
            </SurfaceTable>
            <TablePagination
              page={table.data?.page ?? 1}
              pages={table.data?.pages ?? 1}
              count={table.data?.count ?? 0}
              pageSize={paging.pageSize}
              onPage={paging.setPage}
              onPageSize={paging.setPageSize}
              loading={table.isFetching}
              label="نقش"
            />
          </>
        )}
      </section>
      {editing && (
        <AccessModal
          title={editing.id ? "ویرایش اطلاعات نقش" : "نقش جدید"}
          busy={save.isPending}
          onClose={() => setEditing(undefined)}
        >
          <SurfaceForm
            code="roles"
            recordId={editing.id}
            onSubmit={(event, custom_values) => {
              event.preventDefault();
              if (save.isPending) return;
              save.mutate(
                { id: editing.id || undefined, name: editing.name, description: editing.description, custom_values },
                { onSuccess: () => setEditing(undefined) }
              );
            }}
          >
            <label>
              <span>نام نقش</span>
              <input
                required
                disabled={save.isPending}
                value={editing.name}
                onChange={(event) => setEditing({ ...editing, name: event.target.value })}
              />
            </label>
            <label>
              <span>توضیح</span>
              <textarea
                disabled={save.isPending}
                value={editing.description}
                onChange={(event) => setEditing({ ...editing, description: event.target.value })}
              />
            </label>
            <ErrorNotice message={save.error && errorMessage(save.error, "ذخیره نقش انجام نشد.")} />
            <footer>
              <Button variant="secondary" disabled={save.isPending} onClick={() => setEditing(undefined)}>
                انصراف
              </Button>
              <Button type="submit" disabled={save.isPending || !editing.name.trim()}>
                ذخیره نقش
              </Button>
            </footer>
          </SurfaceForm>
        </AccessModal>
      )}
      {deleting && (
        <AccessModal title="حذف نقش" busy={remove.isPending} onClose={() => setDeleting(undefined)}>
          <p>
            نقش «{deleting.name}» حذف می‌شود و مجوزهای آن از {(deleting.userCount ?? 0).toLocaleString("fa-IR")} کاربر
            گرفته می‌شود. مجوزهای نقش‌های دیگر و دسترسی‌های مستقیم حفظ می‌شوند.
          </p>
          <ErrorNotice message={remove.error && errorMessage(remove.error, "حذف نقش انجام نشد.")} />
          <footer>
            <Button variant="secondary" disabled={remove.isPending} onClick={() => setDeleting(undefined)}>
              انصراف
            </Button>
            <Button
              variant="danger"
              disabled={remove.isPending}
              onClick={() => remove.mutate(deleting.id, { onSuccess: () => setDeleting(undefined) })}
            >
              حذف نقش
            </Button>
          </footer>
        </AccessModal>
      )}
    </div>
  );
}
