import type { CandidateListResponse, CandidateProfile } from "./candidates";

export type DocumentStatus =
  | "queued"
  | "converting"
  | "converted"
  | "needs_ocr"
  | "extracting"
  | "done"
  | "failed";

export type DocumentResponse = {
  id: string;
  status: DocumentStatus;
  original_filename: string | null;
  error: string | null;
};

// The worker finishes converted docs in the same pass; only these stop advancing.
const TERMINAL: ReadonlySet<DocumentStatus> = new Set(["needs_ocr", "done", "failed"]);

export function isTerminal(status: DocumentStatus): boolean {
  return TERMINAL.has(status);
}

export async function listCandidates(params: {
  q?: string;
  page: number;
  pageSize: number;
  signal?: AbortSignal;
}): Promise<CandidateListResponse> {
  const search = new URLSearchParams({ page: String(params.page), page_size: String(params.pageSize) });
  if (params.q?.trim()) search.set("q", params.q.trim());
  const response = await fetch(`/api/candidates?${search}`, { cache: "no-store", signal: params.signal });
  if (!response.ok) throw new Error(`Candidates request failed (${response.status})`);
  return (await response.json()) as CandidateListResponse;
}

export async function getCandidateProfile(
  documentId: string,
  signal?: AbortSignal,
): Promise<CandidateProfile> {
  const response = await fetch(
    `/api/candidates/${encodeURIComponent(documentId)}/profile`,
    { cache: "no-store", signal },
  );
  if (!response.ok) throw new Error(`Profile request failed (${response.status})`);
  return (await response.json()) as CandidateProfile;
}
