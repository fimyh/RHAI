export type AuditEntry = {
  at: string;
  username: string;
  role: string | null;
  method: string;
  path: string;
  status: number;
  ip: string | null;
};

export async function listAuditLogs(
  username?: string,
  signal?: AbortSignal,
): Promise<AuditEntry[]> {
  const search = username?.trim() ? `?username=${encodeURIComponent(username.trim())}` : "";
  const response = await fetch(`/api/audit/logs${search}`, { cache: "no-store", signal });
  if (!response.ok) throw new Error(`Audit log request failed (${response.status})`);
  return (await response.json()) as AuditEntry[];
}
