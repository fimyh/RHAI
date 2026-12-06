export type Permission =
  | "view"
  | "view_pii"
  | "edit"
  | "upload"
  | "erase"
  | "view_archived"
  | "view_workflow"
  | "ai_search"
  | "manage_users";

export const PERMISSIONS: { id: Permission; label: string; description: string }[] = [
  { id: "view", label: "View", description: "Open the dashboard, documents and candidates" },
  {
    id: "view_pii",
    label: "Personal data",
    description: "See emails, phones and CV text, and download PDFs",
  },
  { id: "edit", label: "Edit", description: "Edit profiles, give feedback and archive" },
  { id: "upload", label: "Upload", description: "Upload CV PDFs" },
  {
    id: "erase",
    label: "Erase",
    description: "Permanently delete candidates and their files",
  },
  {
    id: "view_archived",
    label: "Archived candidates",
    description: "See soft-deleted candidates and their files",
  },
  {
    id: "view_workflow",
    label: "Workflow log",
    description: "See pipeline events, failures and step durations",
  },
  {
    id: "ai_search",
    label: "AI search",
    description: "Turn one sentence into candidate filters",
  },
  {
    id: "manage_users",
    label: "Manage users",
    description: "Create logins and edit roles and their permissions",
  },
];

export type Role = { name: string; permissions: Permission[]; builtin: boolean };

export type User = {
  username: string;
  role: string;
  created_at: string | null;
  updated_at: string | null;
};

async function failure(response: Response): Promise<Error> {
  let detail = "";
  try {
    const body = (await response.json()) as { detail?: unknown };
    if (typeof body.detail === "string") detail = body.detail;
    else if (Array.isArray(body.detail) && body.detail[0]) {
      detail = String((body.detail[0] as { msg?: string }).msg ?? "");
    }
  } catch {
    // Non-JSON error body: the status code is all we can report.
  }
  return new Error(detail || `Request failed (${response.status})`);
}

export async function listUsers(signal?: AbortSignal): Promise<User[]> {
  const response = await fetch("/api/users", { cache: "no-store", signal });
  if (!response.ok) throw await failure(response);
  return (await response.json()) as User[];
}

export async function createUser(input: {
  username: string;
  password: string;
  role: string;
}): Promise<User> {
  const response = await fetch("/api/users", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
  if (!response.ok) throw await failure(response);
  return (await response.json()) as User;
}

export async function updateUser(
  username: string,
  input: { role?: string; password?: string },
): Promise<User> {
  const response = await fetch(`/api/users/${encodeURIComponent(username)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
  if (!response.ok) throw await failure(response);
  return (await response.json()) as User;
}

export async function deleteUser(username: string): Promise<void> {
  const response = await fetch(`/api/users/${encodeURIComponent(username)}`, {
    method: "DELETE",
  });
  if (!response.ok) throw await failure(response);
}

export async function listRoles(signal?: AbortSignal): Promise<Role[]> {
  const response = await fetch("/api/roles", { cache: "no-store", signal });
  if (!response.ok) throw await failure(response);
  return (await response.json()) as Role[];
}

export async function createRole(input: {
  name: string;
  permissions: Permission[];
}): Promise<Role> {
  const response = await fetch("/api/roles", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
  if (!response.ok) throw await failure(response);
  return (await response.json()) as Role;
}

export async function updateRole(name: string, permissions: Permission[]): Promise<Role> {
  const response = await fetch(`/api/roles/${encodeURIComponent(name)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ permissions }),
  });
  if (!response.ok) throw await failure(response);
  return (await response.json()) as Role;
}

export async function deleteRole(name: string): Promise<void> {
  const response = await fetch(`/api/roles/${encodeURIComponent(name)}`, { method: "DELETE" });
  if (!response.ok) throw await failure(response);
}
