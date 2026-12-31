import { ErrorNotice } from "../error-state";
import { useMembersTable } from "../table-hooks";
import { useDebouncedValue, useTablePaging } from "../table-query";
import { TablePagination } from "../table-pagination";
import { useState } from "react";
import { PasswordInput } from "@plane/ui";
import { Menu, MenuButton, MenuItem, MenuItems } from "@headlessui/react";
import { MoreHorizontal, UserPlus } from "lucide-react";
import { Link, Navigate } from "react-router";
import {
  useCreateWorkspaceUser,
  useOrganizationRoles,
  useOrganizationUnits,
  useWorkspaceAccess,
  errorMessage,
} from "../api";
import { useAccessMutation } from "../access/api";
import { AccessModal, MultiSelector, passwordError } from "../access/components";
import { Avatar, Button, EmptyState, PageHeader, SearchBox, Skeleton } from "../components";
import { useUIStore } from "../store";
import type { Member } from "../types";
import { toFa } from "../utils";
import { SurfaceForm, SurfaceTable } from "../engine/surface";

export function UserActionItems({
  member,
  can,
  onChangePassword,
  onRemove,
}: {
  member: Member;
  can: (code: string) => boolean;
  onChangePassword: (member: Member) => void;
  onRemove: (member: Member) => void;
}) {
  return (
    <>
      {["User.Edit", "User.Role.Assign", "OrganizationUnit.Member.Manage"].some(can) && (
        <MenuItem as={Link} to={`/team/${member.id}`}>
          تغییر اطلاعات هویتی
        </MenuItem>
      )}
      {can("User.ChangePassword") && (
        <MenuItem as="button" type="button" onClick={() => onChangePassword(member)}>
          تغییر رمز عبور
        </MenuItem>
      )}
      {can("User.Delete") && (
        <MenuItem as="button" type="button" onClick={() => onRemove(member)}>
          حذف کاربر
        </MenuItem>
      )}
    </>
  );
}

export default function TeamPage() {
  const [query, setQuery] = useState("");
  const [createOpen, setCreateOpen] = useState(false);
  const [form, setForm] = useState({
    email: "",
    first_name: "",
    last_name: "",
    display_name: "",
    username: "",
    password: "",
    role_ids: [] as string[],
    unit_ids: [] as string[],
  });
  const [passwordUser, setPasswordUser] = useState<Member>();
  const [removeUser, setRemoveUser] = useState<Member>();
  const [password, setPassword] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const slug = useUIStore((state) => state.workspaceSlug) ?? "";
  const { data: access, isLoading: accessLoading } = useWorkspaceAccess();
  const search = useDebouncedValue(query);
  const paging = useTablePaging("users", search);
  const canView = access?.can("User.View") || access?.can("Access.EffectivePermission.View");
  const table = useMembersTable({
    q: search,
    ...paging,
    enabled: Boolean(canView),
    accessScope: !access?.can("User.View"),
  });
  const filtered = table.data?.rows ?? [];
  const { isLoading, error } = table;
  const { data: roles = [] } = useOrganizationRoles(undefined, access?.can("User.Role.Assign") ?? false);
  const { data: units = [] } = useOrganizationUnits(undefined, access?.can("OrganizationUnit.Member.Manage") ?? false);
  const createUser = useCreateWorkspaceUser(slug);
  const mutation = useAccessMutation();
  const closePassword = () => {
    mutation.reset();
    setPasswordUser(undefined);
    setPassword("");
    setConfirmation("");
  };
  if (accessLoading) return <Skeleton rows={6} />;
  if (!access || !canView) return <Navigate to="/my-work" replace />;
  return (
    <div>
      <PageHeader
        eyebrow="فضای کاری"
        title="اعضای تیم"
        description={
          table.data ? `${toFa(table.data.count)} عضو${search ? " با این جستجو" : " در شرکت"}` : "اعضای شرکت"
        }
        actions={
          access.can("User.Create") && (
            <Button icon={UserPlus} onClick={() => setCreateOpen(true)}>
              ساخت کاربر جدید
            </Button>
          )
        }
      />
      <ErrorNotice message={error && errorMessage(error, "دریافت فهرست اعضای تیم انجام نشد")} />
      <div className="table-card team-table">
        <div className="table-toolbar">
          <h2>فهرست اعضا</h2>
          <SearchBox value={query} onChange={setQuery} placeholder="جستجوی نام یا ایمیل…" />
        </div>
        {isLoading ? (
          <Skeleton rows={5} />
        ) : !filtered.length ? (
          <EmptyState title="عضوی پیدا نشد" description="نام یا ایمیل دیگری را جستجو کنید." />
        ) : (
          <SurfaceTable code="users">
            <thead>
              <tr>
                <th>عضو</th>
                <th>نقش‌های سازمانی</th>
                <th>وضعیت</th>
                <th>عملیات</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((member) => (
                <tr key={member.id}>
                  <td>
                    <div className="member-cell">
                      <Avatar member={member} />
                      <div>
                        <Link to={`/team/${member.id}`}>{member.displayName}</Link>
                        <small dir="ltr">{member.email}</small>
                      </div>
                    </div>
                  </td>
                  <td>
                    <div className="role-chips">
                      {member.roles?.map((role) => (
                        <span key={role.id}>{role.name}</span>
                      ))}
                    </div>
                  </td>
                  <td>{member.isActive === false ? "غیرفعال" : "فعال"}</td>
                  <td>
                    {[
                      "User.Edit",
                      "User.Role.Assign",
                      "OrganizationUnit.Member.Manage",
                      "User.ChangePassword",
                      "User.Delete",
                    ].some(access.can) && (
                      <Menu as="div" className="team-menu">
                        <MenuButton className="plain-icon" aria-label={`عملیات ${member.displayName}`}>
                          <MoreHorizontal size={18} />
                        </MenuButton>
                        <MenuItems
                          className="action-menu team-action-menu"
                          anchor={{ to: "bottom end", gap: 6, padding: 12 }}
                          portal
                          modal={false}
                          dir="rtl"
                        >
                          <UserActionItems
                            member={member}
                            can={access.can}
                            onChangePassword={(selectedMember) => {
                              mutation.reset();
                              setPasswordUser(selectedMember);
                            }}
                            onRemove={setRemoveUser}
                          />
                        </MenuItems>
                      </Menu>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </SurfaceTable>
        )}
        <TablePagination
          page={table.data?.page ?? 1}
          pages={table.data?.pages ?? 1}
          count={table.data?.count ?? 0}
          pageSize={paging.pageSize}
          onPage={paging.setPage}
          onPageSize={paging.setPageSize}
          loading={table.isFetching}
          label="عضو"
        />
      </div>
      {createOpen && (
        <AccessModal
          title="ساخت کاربر جدید"
          busy={createUser.isPending}
          onClose={() => {
            setCreateOpen(false);
            setForm({
              email: "",
              username: "",
              first_name: "",
              last_name: "",
              display_name: "",
              password: "",
              role_ids: [],
              unit_ids: [],
            });
          }}
        >
          <SurfaceForm
            code="users"
            onSubmit={(event, custom_values) => {
              event.preventDefault();
              if (createUser.isPending) return;
              createUser.mutate(
                {
                  ...form,
                  custom_values,
                  unit_ids: access.can("OrganizationUnit.Member.Manage") ? form.unit_ids : undefined,
                  role_ids: access.can("User.Role.Assign") && form.role_ids.length ? form.role_ids : undefined,
                },
                {
                  onSuccess: () => {
                    setCreateOpen(false);
                    setForm({
                      email: "",
                      username: "",
                      first_name: "",
                      last_name: "",
                      display_name: "",
                      password: "",
                      role_ids: [],
                      unit_ids: [],
                    });
                  },
                }
              );
            }}
          >
            <label>
              <span>نام</span>
              <input
                required
                disabled={createUser.isPending}
                value={form.first_name}
                onChange={(event) => setForm({ ...form, first_name: event.target.value })}
              />
            </label>
            <label>
              <span>نام خانوادگی</span>
              <input
                required
                disabled={createUser.isPending}
                value={form.last_name}
                onChange={(event) => setForm({ ...form, last_name: event.target.value })}
              />
            </label>
            <label>
              <span>نام نمایشی</span>
              <input
                required
                disabled={createUser.isPending}
                value={form.display_name}
                onChange={(event) => setForm({ ...form, display_name: event.target.value })}
              />
            </label>
            <label>
              <span>ایمیل</span>
              <input
                required
                disabled={createUser.isPending}
                type="email"
                dir="ltr"
                value={form.email}
                onChange={(event) => setForm({ ...form, email: event.target.value })}
              />
            </label>
            <label>
              <span>نام کاربری</span>
              <input
                required
                disabled={createUser.isPending}
                dir="ltr"
                minLength={3}
                maxLength={32}
                pattern="[A-Za-z0-9_.-]{3,32}"
                type="text"
                autoComplete="off"
                value={form.username}
                onChange={(event) => setForm({ ...form, username: event.target.value })}
              />
            </label>
            <label htmlFor="crm-initial-password">
              <span>رمز عبور اولیه</span>
              <PasswordInput
                id="crm-initial-password"
                required
                disabled={createUser.isPending}
                minLength={8}
                noAutofill
                placeholder=""
                className="crm-password-input"
                toggleLabels={{ show: "نمایش رمز عبور اولیه", hide: "مخفی کردن رمز عبور اولیه" }}
                value={form.password}
                onChange={(initialPassword) => setForm({ ...form, password: initialPassword })}
              />
            </label>
            <MultiSelector
              label="نقش‌ها"
              disabled={createUser.isPending || !access.can("User.Role.Assign")}
              selected={form.role_ids}
              onChange={(role_ids) => setForm({ ...form, role_ids })}
              options={roles
                .filter((role) => role.isActive)
                .map((role) => ({ id: role.id, title: role.name, description: role.description }))}
            />
            {access.can("OrganizationUnit.Member.Manage") && (
              <MultiSelector
                label="واحدهای سازمانی"
                disabled={createUser.isPending}
                selected={form.unit_ids}
                onChange={(unit_ids) => setForm({ ...form, unit_ids })}
                options={units
                  .filter((unit) => unit.isActive)
                  .map((unit) => ({ id: unit.id, title: unit.title, description: unit.managerName }))}
              />
            )}
            <ErrorNotice message={createUser.error && errorMessage(createUser.error, "ساخت حساب انجام نشد.")} />
            <footer>
              <Button type="submit" disabled={createUser.isPending}>
                ساخت حساب
              </Button>
            </footer>
          </SurfaceForm>
        </AccessModal>
      )}
      {passwordUser && (
        <AccessModal
          title={`تغییر رمز عبور ${passwordUser.displayName}`}
          busy={mutation.isPending}
          onClose={closePassword}
        >
          <SurfaceForm
            code="password"
            recordId={passwordUser.id}
            onSubmit={(event, custom_values) => {
              event.preventDefault();
              if (passwordError(password, confirmation)) return;
              mutation.mutate(
                {
                  path: `users/${passwordUser.id}/password/`,
                  body: { new_password: password, confirm_password: confirmation, custom_values },
                },
                { onSuccess: closePassword }
              );
            }}
          >
            <label htmlFor="crm-new-password">
              <span>رمز عبور جدید</span>
              <PasswordInput
                id="crm-new-password"
                required
                disabled={mutation.isPending}
                className="crm-password-input"
                placeholder=""
                toggleLabels={{ show: "نمایش رمز عبور", hide: "مخفی کردن رمز عبور" }}
                minLength={8}
                autoComplete="new-password"
                noAutofill
                value={password}
                onChange={setPassword}
              />
            </label>
            <label htmlFor="crm-confirm-password">
              <span>تأیید رمز عبور جدید</span>
              <PasswordInput
                id="crm-confirm-password"
                required
                disabled={mutation.isPending}
                className="crm-password-input"
                placeholder=""
                toggleLabels={{ show: "نمایش تأیید رمز عبور", hide: "مخفی کردن تأیید رمز عبور" }}
                autoComplete="new-password"
                noAutofill
                value={confirmation}
                onChange={setConfirmation}
              />
            </label>
            {confirmation && passwordError(password, confirmation) && (
              <ErrorNotice message={passwordError(password, confirmation)} />
            )}
            <ErrorNotice message={mutation.error && errorMessage(mutation.error, "تغییر رمز انجام نشد.")} />
            <footer>
              <Button variant="secondary" disabled={mutation.isPending} onClick={closePassword}>
                انصراف
              </Button>
              <Button type="submit" disabled={mutation.isPending || Boolean(passwordError(password, confirmation))}>
                تغییر رمز عبور
              </Button>
            </footer>
          </SurfaceForm>
        </AccessModal>
      )}
      {removeUser && (
        <AccessModal title="حذف کاربر از شرکت" busy={mutation.isPending} onClose={() => setRemoveUser(undefined)}>
          <p>
            عضویت {removeUser.displayName} از این شرکت حذف می‌شود و دسترسی‌هایش در همین شرکت لغو می‌شوند؛ حساب جهانی و
            عضویت شرکت‌های دیگر باقی می‌مانند. سوابق کارها حفظ خواهند شد.
          </p>
          <footer>
            <Button variant="secondary" disabled={mutation.isPending} onClick={() => setRemoveUser(undefined)}>
              انصراف
            </Button>
            <Button
              variant="danger"
              disabled={mutation.isPending}
              onClick={() =>
                mutation.mutate(
                  { path: `users/${removeUser.id}/membership/`, method: "delete" },
                  { onSuccess: () => setRemoveUser(undefined) }
                )
              }
            >
              حذف کاربر
            </Button>
          </footer>
        </AccessModal>
      )}
    </div>
  );
}
