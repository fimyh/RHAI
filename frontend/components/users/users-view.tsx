"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { KeyRoundIcon, PlusIcon, RefreshCwIcon, Trash2Icon } from "lucide-react";
import { useSession } from "@/components/app-shell";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardAction,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { toast } from "@/components/ui/toast";
import { useLanguage } from "@/lib/i18n";
import {
  type Permission,
  type Role,
  type User,
  PERMISSIONS,
  createRole,
  createUser,
  deleteRole,
  deleteUser,
  listRoles,
  listUsers,
  updateRole,
  updateUser,
} from "@/lib/users";

function RoleSelect({
  value,
  roles,
  onChange,
  disabled,
}: {
  value: string;
  roles: string[];
  onChange: (role: string) => void;
  disabled?: boolean;
}) {
  return (
    <Select value={value} onValueChange={(next) => onChange(next as string)} disabled={disabled}>
      <SelectTrigger size="sm">
        <SelectValue />
      </SelectTrigger>
      <SelectContent>
        {roles.map((role) => (
          <SelectItem key={role} value={role}>
            {role}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}

function PermissionChecks({
  value,
  onChange,
  disabled,
  locked,
}: {
  value: Permission[];
  onChange: (permission: Permission, checked: boolean) => void;
  disabled?: boolean;
  locked?: Permission;
}) {
  return (
    <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-3">
      {PERMISSIONS.map((permission) => {
        const isLocked = permission.id === locked;
        return (
          <label
            key={permission.id}
            className="flex items-center gap-2 text-sm"
            title={isLocked ? "An admin must keep this permission" : permission.description}
          >
            <Checkbox
              checked={value.includes(permission.id)}
              onCheckedChange={(checked) => onChange(permission.id, checked)}
              disabled={disabled || isLocked}
            />
            <span>{permission.label}</span>
          </label>
        );
      })}
    </div>
  );
}

export function UsersView() {
  const router = useRouter();
  const session = useSession();
  const { t } = useLanguage();
  const canManage = (session?.permissions ?? []).includes("manage_users");

  const [tab, setTab] = React.useState("users");
  const [users, setUsers] = React.useState<User[]>([]);
  const [roles, setRoles] = React.useState<Role[]>([]);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);
  const [pending, setPending] = React.useState<string | null>(null);

  const [createUserOpen, setCreateUserOpen] = React.useState(false);
  const [createForm, setCreateForm] = React.useState({
    username: "",
    password: "",
    role: "recruiter",
  });
  const [createError, setCreateError] = React.useState<string | null>(null);
  const [resetTarget, setResetTarget] = React.useState<User | null>(null);
  const [newPassword, setNewPassword] = React.useState("");
  const [deleteUserTarget, setDeleteUserTarget] = React.useState<User | null>(null);

  const [createRoleOpen, setCreateRoleOpen] = React.useState(false);
  const [roleForm, setRoleForm] = React.useState<{ name: string; permissions: Permission[] }>({
    name: "",
    permissions: ["view"],
  });
  const [roleError, setRoleError] = React.useState<string | null>(null);
  const [deleteRoleTarget, setDeleteRoleTarget] = React.useState<Role | null>(null);

  const roleNames = roles.map((role) => role.name);

  const load = React.useCallback(async (signal?: AbortSignal) => {
    setLoading(true);
    setError(null);
    try {
      const [nextUsers, nextRoles] = await Promise.all([listUsers(signal), listRoles(signal)]);
      setUsers(nextUsers);
      setRoles(nextRoles);
    } catch (cause) {
      if (signal?.aborted) return;
      setError(cause instanceof Error ? cause.message : "Failed to load users");
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    if (!canManage) {
      router.replace("/dashboard");
      return;
    }
    const controller = new AbortController();
    void load(controller.signal);
    return () => controller.abort();
  }, [canManage, load, router]);

  async function changeRole(user: User, role: string) {
    setPending(user.username);
    setError(null);
    try {
      const updated = await updateUser(user.username, { role });
      setUsers((rows) => rows.map((row) => (row.username === updated.username ? updated : row)));
      toast.add({
        title: "Role updated",
        description: `${user.username} is now ${role}. It applies at their next sign-in.`,
        type: "success",
      });
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Failed to update the role");
    } finally {
      setPending(null);
    }
  }

  async function submitCreateUser(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setPending("create");
    setCreateError(null);
    try {
      const created = await createUser(createForm);
      setUsers((rows) => [...rows, created].sort((a, b) => a.username.localeCompare(b.username)));
      setCreateUserOpen(false);
      setCreateForm({ username: "", password: "", role: "recruiter" });
      toast.add({ title: "User created", description: created.username, type: "success" });
    } catch (cause) {
      setCreateError(cause instanceof Error ? cause.message : "Failed to create the user");
    } finally {
      setPending(null);
    }
  }

  async function submitReset(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!resetTarget) return;
    setPending(resetTarget.username);
    setError(null);
    try {
      await updateUser(resetTarget.username, { password: newPassword });
      toast.add({
        title: "Password reset",
        description: `${resetTarget.username} can sign in with the new password.`,
        type: "success",
      });
      setResetTarget(null);
      setNewPassword("");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Failed to reset the password");
    } finally {
      setPending(null);
    }
  }

  async function confirmDeleteUser() {
    if (!deleteUserTarget) return;
    setPending(deleteUserTarget.username);
    setError(null);
    try {
      await deleteUser(deleteUserTarget.username);
      setUsers((rows) => rows.filter((row) => row.username !== deleteUserTarget.username));
      toast.add({ title: "User deleted", description: deleteUserTarget.username, type: "success" });
      setDeleteUserTarget(null);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Failed to delete the user");
    } finally {
      setPending(null);
    }
  }

  async function savePermissions(role: Role, permissions: Permission[]) {
    setPending(`role:${role.name}`);
    setError(null);
    try {
      const updated = await updateRole(role.name, permissions);
      setRoles((rows) => rows.map((row) => (row.name === updated.name ? updated : row)));
      toast.add({
        title: "Permissions saved",
        description: `They apply to ${role.name} users at their next sign-in.`,
        type: "success",
      });
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Failed to update the role");
    } finally {
      setPending(null);
    }
  }

  function togglePermission(role: Role, permission: Permission, checked: boolean) {
    const next = checked
      ? PERMISSIONS.map((entry) => entry.id).filter(
          (id) => id === permission || role.permissions.includes(id),
        )
      : role.permissions.filter((id) => id !== permission);
    void savePermissions(role, next);
  }

  async function submitCreateRole(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setPending("create-role");
    setRoleError(null);
    try {
      const created = await createRole(roleForm);
      setRoles((rows) => [...rows, created]);
      setCreateRoleOpen(false);
      setRoleForm({ name: "", permissions: ["view"] });
      toast.add({ title: "Role created", description: created.name, type: "success" });
    } catch (cause) {
      setRoleError(cause instanceof Error ? cause.message : "Failed to create the role");
    } finally {
      setPending(null);
    }
  }

  async function confirmDeleteRole() {
    if (!deleteRoleTarget) return;
    setPending(`role:${deleteRoleTarget.name}`);
    setError(null);
    try {
      await deleteRole(deleteRoleTarget.name);
      setRoles((rows) => rows.filter((row) => row.name !== deleteRoleTarget.name));
      toast.add({ title: "Role deleted", description: deleteRoleTarget.name, type: "success" });
      setDeleteRoleTarget(null);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Failed to delete the role");
    } finally {
      setPending(null);
    }
  }

  if (!session || !canManage) {
    return (
      <div className="px-6 pt-4 text-sm text-muted-foreground">{t("usersAdminsOnly")}</div>
    );
  }

  return (
    <Card className="w-full border-transparent bg-transparent shadow-none ring-0">
      <CardHeader>
        <CardTitle>{t("usersTitle")}</CardTitle>
        <CardDescription>
          {t("usersDesc")}
        </CardDescription>
        <CardAction className="flex gap-1">
          <Button variant="ghost" size="icon" onClick={() => void load()} disabled={loading} aria-label={t("usersRefreshBtn")}>
            <RefreshCwIcon />
          </Button>
          {tab === "roles" ? (
            <Button size="sm" onClick={() => setCreateRoleOpen(true)} disabled={pending !== null}>
              <PlusIcon data-icon="inline-start" />
              {t("usersAddRoleBtn")}
            </Button>
          ) : (
            <Button size="sm" onClick={() => setCreateUserOpen(true)} disabled={pending !== null}>
              <PlusIcon data-icon="inline-start" />
              {t("usersAddUserBtn")}
            </Button>
          )}
        </CardAction>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        {error ? (
          <Alert variant="destructive">
            <AlertTitle>{t("usersErrorUserFailed")}</AlertTitle>
            <AlertDescription>{error}</AlertDescription>
          </Alert>
        ) : null}

        <Tabs value={tab} onValueChange={(value) => setTab(String(value))}>
          <TabsList>
            <TabsTrigger value="users">{t("usersTabUsers")}</TabsTrigger>
            <TabsTrigger value="roles">{t("usersTabRoles")}</TabsTrigger>
          </TabsList>

          <TabsContent value="users" className="pt-3">
            <div className="overflow-hidden rounded-md border">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead className="w-[34%]">{t("usersTableUsername")}</TableHead>
                    <TableHead className="w-[20%]">{t("usersTableRole")}</TableHead>
                    <TableHead className="w-[22%]">{t("usersTableCreated")}</TableHead>
                    <TableHead className="w-[24%]">{t("usersTableActions")}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {loading ? (
                    Array.from({ length: 3 }).map((_, i) => (
                      <TableRow key={`skeleton-${i}`}>
                        {Array.from({ length: 4 }).map((__, j) => (
                          <TableCell key={j}>
                            <Skeleton className="h-5 w-full max-w-[140px]" />
                          </TableCell>
                        ))}
                      </TableRow>
                    ))
                  ) : users.length === 0 ? (
                    <TableRow>
                      <TableCell colSpan={4} className="h-24 text-center text-muted-foreground">
                        {t("usersNoUsers")}
                      </TableCell>
                    </TableRow>
                  ) : (
                    users.map((user) => (
                      <TableRow key={user.username}>
                        <TableCell className="font-medium">
                          <span className="flex items-center gap-2">
                            {user.username}
                            {user.username === session.username ? (
                              <Badge variant="outline">{t("usersYouBadge")}</Badge>
                            ) : null}
                          </span>
                        </TableCell>
                        <TableCell>
                          <RoleSelect
                            value={user.role}
                            roles={roleNames}
                            onChange={(role) => void changeRole(user, role)}
                            disabled={pending !== null}
                          />
                        </TableCell>
                        <TableCell className="text-muted-foreground">
                          {user.created_at ? new Date(user.created_at).toLocaleDateString() : "—"}
                        </TableCell>
                        <TableCell>
                          <div className="flex items-center gap-1">
                            <Button
                              variant="ghost"
                              size="icon-sm"
                              aria-label={t("usersResetPasswordTitle", { username: user.username })}
                              title={t("usersResetPasswordTitle", { username: user.username })}
                              disabled={pending !== null}
                              onClick={() => {
                                setResetTarget(user);
                                setNewPassword("");
                              }}
                            >
                              <KeyRoundIcon />
                            </Button>
                            <Button
                              variant="ghost"
                              size="icon-sm"
                              aria-label={t("usersDeleteUserTitle", { username: user.username })}
                              title={
                                user.username === session.username
                                  ? t("usersCannotDeleteSelf")
                                  : t("usersDeleteUserTitle", { username: user.username })
                              }
                              disabled={pending !== null || user.username === session.username}
                              onClick={() => setDeleteUserTarget(user)}
                            >
                              <Trash2Icon />
                            </Button>
                          </div>
                        </TableCell>
                      </TableRow>
                    ))
                  )}
                </TableBody>
              </Table>
            </div>
          </TabsContent>

          <TabsContent value="roles" className="pt-3">
            <div className="overflow-hidden rounded-md border">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead className="w-[16%]">{t("usersRolesTableRole")}</TableHead>
                    <TableHead>{t("usersRolesTablePermissions")}</TableHead>
                    <TableHead className="w-[8%]">{t("usersRolesTableActions")}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {loading ? (
                    Array.from({ length: 3 }).map((_, i) => (
                      <TableRow key={`role-skeleton-${i}`}>
                        {Array.from({ length: 3 }).map((__, j) => (
                          <TableCell key={j}>
                            <Skeleton className="h-5 w-full max-w-[180px]" />
                          </TableCell>
                        ))}
                      </TableRow>
                    ))
                  ) : (
                    roles.map((role) => (
                      <TableRow key={role.name}>
                        <TableCell className="align-top font-medium">
                          <span className="flex items-center gap-2">
                            {role.name}
                            {role.builtin ? <Badge variant="outline">{t("usersBuiltinBadge")}</Badge> : null}
                          </span>
                        </TableCell>
                        <TableCell>
                          <PermissionChecks
                            value={role.permissions}
                            locked={role.name === "admin" ? "manage_users" : undefined}
                            disabled={pending !== null}
                            onChange={(permission, checked) =>
                              togglePermission(role, permission, checked)
                            }
                          />
                        </TableCell>
                        <TableCell className="align-top">
                          <Button
                            variant="ghost"
                            size="icon-sm"
                            aria-label={t("usersDeleteRoleTitle", { name: role.name })}
                            title={
                              role.builtin
                                ? t("usersBuiltinCannotDelete")
                                : t("usersDeleteRoleTitle", { name: role.name })
                            }
                            disabled={pending !== null || role.builtin}
                            onClick={() => setDeleteRoleTarget(role)}
                          >
                            <Trash2Icon />
                          </Button>
                        </TableCell>
                      </TableRow>
                    ))
                  )}
                </TableBody>
              </Table>
            </div>
          </TabsContent>
        </Tabs>
      </CardContent>

      <Dialog
        open={createUserOpen}
        onOpenChange={(open) => {
          setCreateUserOpen(open);
          setCreateError(null);
        }}
      >
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{t("usersCreateTitle")}</DialogTitle>
            <DialogDescription>{t("usersCreateDesc")}</DialogDescription>
          </DialogHeader>
          <form onSubmit={submitCreateUser} className="flex flex-col gap-4">
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="new-username">{t("usersUsernameLabel")}</Label>
              <Input
                id="new-username"
                autoComplete="off"
                value={createForm.username}
                onChange={(event) =>
                  setCreateForm((form) => ({ ...form, username: event.target.value }))
                }
                required
              />
            </div>
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="new-password">{t("usersPasswordLabel")}</Label>
              <Input
                id="new-password"
                type="password"
                autoComplete="new-password"
                minLength={8}
                value={createForm.password}
                onChange={(event) =>
                  setCreateForm((form) => ({ ...form, password: event.target.value }))
                }
                required
              />
            </div>
            <div className="flex flex-col gap-1.5">
              <Label>{t("usersRoleLabel")}</Label>
              <RoleSelect
                value={createForm.role}
                roles={roleNames}
                onChange={(role) => setCreateForm((form) => ({ ...form, role }))}
              />
            </div>
            {createError ? <p className="text-sm text-destructive">{createError}</p> : null}
            <DialogFooter>
              <Button type="submit" disabled={pending === "create"}>
                {pending === "create" ? t("usersCreating") : t("usersCreateBtn")}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      <Dialog
        open={resetTarget !== null}
        onOpenChange={(open) => {
          if (!open) {
            setResetTarget(null);
            setNewPassword("");
          }
        }}
      >
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{t("usersResetPasswordTitle")}</DialogTitle>
            <DialogDescription>
              {t("usersResetPasswordDesc", { username: resetTarget?.username ?? "" })}
            </DialogDescription>
          </DialogHeader>
          <form onSubmit={submitReset} className="flex flex-col gap-4">
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="reset-password">{t("usersNewPasswordLabel")}</Label>
              <Input
                id="reset-password"
                type="password"
                autoComplete="new-password"
                minLength={8}
                value={newPassword}
                onChange={(event) => setNewPassword(event.target.value)}
                required
                autoFocus
              />
            </div>
            <DialogFooter>
              <Button type="submit" disabled={pending === resetTarget?.username}>
                {pending === resetTarget?.username ? t("usersSaving") : t("usersResetBtn")}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      <Dialog
        open={deleteUserTarget !== null}
        onOpenChange={(open) => {
          if (!open) setDeleteUserTarget(null);
        }}
      >
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{t("usersDeleteTitle", { username: deleteUserTarget?.username ?? "" })}</DialogTitle>
            <DialogDescription>
              {t("usersDeleteDesc")}
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button
              variant="outline"
              onClick={() => setDeleteUserTarget(null)}
              disabled={pending !== null}
            >
              {t("usersCancelBtn")}
            </Button>
            <Button
              variant="destructive"
              onClick={() => void confirmDeleteUser()}
              disabled={pending !== null}
            >
              {pending === deleteUserTarget?.username ? t("usersDeleting") : t("usersDeleteBtn")}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog
        open={createRoleOpen}
        onOpenChange={(open) => {
          setCreateRoleOpen(open);
          setRoleError(null);
        }}
      >
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{t("usersCreateRoleTitle")}</DialogTitle>
            <DialogDescription>
              {t("usersCreateRoleDesc")}
            </DialogDescription>
          </DialogHeader>
          <form onSubmit={submitCreateRole} className="flex flex-col gap-4">
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="role-name">{t("usersRoleNameLabel")}</Label>
              <Input
                id="role-name"
                autoComplete="off"
                value={roleForm.name}
                onChange={(event) =>
                  setRoleForm((form) => ({ ...form, name: event.target.value }))
                }
                required
              />
            </div>
            <div className="flex flex-col gap-2">
              <Label>{t("usersRolePermissionsLabel")}</Label>
              <PermissionChecks
                value={roleForm.permissions}
                onChange={(permission, checked) =>
                  setRoleForm((form) => ({
                    ...form,
                    permissions: checked
                      ? PERMISSIONS.map((entry) => entry.id).filter(
                          (id) => id === permission || form.permissions.includes(id),
                        )
                      : form.permissions.filter((id) => id !== permission),
                  }))
                }
              />
            </div>
            {roleError ? <p className="text-sm text-destructive">{roleError}</p> : null}
            <DialogFooter>
              <Button type="submit" disabled={pending === "create-role"}>
                {pending === "create-role" ? t("usersCreating") : t("usersCreateRoleBtn")}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      <Dialog
        open={deleteRoleTarget !== null}
        onOpenChange={(open) => {
          if (!open) setDeleteRoleTarget(null);
        }}
      >
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{t("usersDeleteRoleTitle", { name: deleteRoleTarget?.name ?? "" })}</DialogTitle>
            <DialogDescription>
              {t("usersDeleteRoleDesc")}
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button
              variant="outline"
              onClick={() => setDeleteRoleTarget(null)}
              disabled={pending !== null}
            >
              {t("usersCancelBtn")}
            </Button>
            <Button
              variant="destructive"
              onClick={() => void confirmDeleteRole()}
              disabled={pending !== null}
            >
              {pending === `role:${deleteRoleTarget?.name}` ? t("usersDeleting") : t("usersDeleteRoleBtn")}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </Card>
  );
}
