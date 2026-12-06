import type { DocumentStatus } from "./documents";

export type WorkflowLog = {
  document_id: string;
  pipeline: string | null;
  step: string;
  status: string;
  at: string;
  duration_ms: number | null;
  attempt: number | null;
  error: string | null;
  reason: string | null;
};

export type WorkflowStats = {
  documents: { total: number; by_status: Record<DocumentStatus, number> };
  candidates: number;
  events: number;
  failures: number;
  avg_duration_ms: Record<string, number>;
};

export async function getWorkflowStats(signal?: AbortSignal): Promise<WorkflowStats> {
  const response = await fetch("/api/workflow/stats", { cache: "no-store", signal });
  if (!response.ok) throw new Error(`Workflow stats request failed (${response.status})`);
  return (await response.json()) as WorkflowStats;
}

export type UploadCount = {
  date: string;
  count: number;
};

export async function getUploadsOverTime(days?: number, signal?: AbortSignal): Promise<UploadCount[]> {
  const response = await fetch(`/api/workflow/uploads?days=${days ?? 30}`, { cache: "no-store", signal });
  if (!response.ok) throw new Error(`Uploads request failed (${response.status})`);
  return (await response.json()) as UploadCount[];
}

export async function listWorkflowLogs(
  documentId?: string,
  signal?: AbortSignal,
): Promise<WorkflowLog[]> {
  const search = documentId?.trim() ? `?document_id=${encodeURIComponent(documentId.trim())}` : "";
  const response = await fetch(`/api/workflow/logs${search}`, { cache: "no-store", signal });
  if (!response.ok) throw new Error(`Workflow logs request failed (${response.status})`);
  return (await response.json()) as WorkflowLog[];
}
