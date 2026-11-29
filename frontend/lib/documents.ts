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
  tokens_used: number;
};

// The worker finishes converted docs in the same pass; only these stop advancing.
const TERMINAL: ReadonlySet<DocumentStatus> = new Set(["needs_ocr", "done", "failed"]);

export function isTerminal(status: DocumentStatus): boolean {
  return TERMINAL.has(status);
}

export async function listCandidates(params: {
  q?: string;
  favorite?: boolean;
  page: number;
  pageSize: number;
  signal?: AbortSignal;
}): Promise<CandidateListResponse> {
  const search = new URLSearchParams({ page: String(params.page), page_size: String(params.pageSize) });
  if (params.q?.trim()) search.set("q", params.q.trim());
  if (params.favorite !== undefined) search.set("favorite", String(params.favorite));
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

export async function setCandidateFavorite(
  documentId: string,
  favorite: boolean,
  signal?: AbortSignal,
): Promise<void> {
  const response = await fetch(
    `/api/candidates/${encodeURIComponent(documentId)}/favorite`,
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ favorite }),
      signal,
    },
  );
  if (!response.ok) throw new Error(`Favorite request failed (${response.status})`);
}

export async function setCandidateFeedback(
  documentId: string,
  feedback: { felt_experience: string; rh_judgment: string; rh_rating: number },
  signal?: AbortSignal,
): Promise<void> {
  const response = await fetch(
    `/api/candidates/${encodeURIComponent(documentId)}/feedback`,
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(feedback),
      signal,
    },
  );
  if (!response.ok) throw new Error(`Feedback request failed (${response.status})`);
}
