import type { CandidateFilters, CandidateListResponse, CandidateProfile } from "./candidates";

export type DocumentStatus =
  | "queued"
  | "converting"
  | "converted"
  | "needs_ocr"
  | "extracting"
  | "done"
  | "failed";

export type DocumentStep = {
  status: string;
  at?: string | null;
  error?: string | null;
  reason?: string | null;
  path?: string | null;
  chars?: number | null;
};

export type DocumentResponse = {
  id: string;
  status: DocumentStatus;
  original_filename: string | null;
  error: string | null;
  tokens_used: number;
  retention_until: string | null;
  converter?: string | null;
  steps?: Record<string, DocumentStep>;
};

// The worker finishes converted docs in the same pass; only these stop advancing.
const TERMINAL: ReadonlySet<DocumentStatus> = new Set(["needs_ocr", "done", "failed"]);

export function isTerminal(status: DocumentStatus): boolean {
  return TERMINAL.has(status);
}

export function candidateSearchParams(params: {
  q?: string;
  favorite?: boolean;
  archived?: boolean;
  page: number;
  pageSize: number;
  filters?: CandidateFilters;
}): URLSearchParams {
  const search = new URLSearchParams({
    page: String(params.page),
    page_size: String(params.pageSize),
  });
  if (params.q?.trim()) search.set("q", params.q.trim());
  if (params.favorite !== undefined) search.set("favorite", String(params.favorite));
  if (params.archived !== undefined) search.set("archived", String(params.archived));
  for (const [key, value] of Object.entries(params.filters ?? {})) {
    if (Array.isArray(value)) {
      // Repeated skills mean "must have all of them" on the backend.
      for (const item of value) if (item?.trim()) search.append(key, item.trim());
    } else if (typeof value === "number") {
      search.set(key, String(value));
    } else if (typeof value === "string" && value.trim()) {
      search.set(key, value.trim());
    }
  }
  return search;
}

export async function listCandidates(params: {
  q?: string;
  favorite?: boolean;
  archived?: boolean;
  page: number;
  pageSize: number;
  filters?: CandidateFilters;
  signal?: AbortSignal;
}): Promise<CandidateListResponse> {
  const search = candidateSearchParams(params);
  const response = await fetch(`/api/candidates?${search}`, { cache: "no-store", signal: params.signal });
  if (!response.ok) throw new Error(`Candidates request failed (${response.status})`);
  return (await response.json()) as CandidateListResponse;
}

export async function listDocuments(signal?: AbortSignal): Promise<DocumentResponse[]> {
  const response = await fetch("/api/documents", { cache: "no-store", signal });
  if (!response.ok) throw new Error(`Documents request failed (${response.status})`);
  return (await response.json()) as DocumentResponse[];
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

// The GET shape is also the PUT shape; the backend ignores feedback/metadata extras.
export async function updateCandidateProfile(
  documentId: string,
  profile: CandidateProfile,
): Promise<CandidateProfile> {
  const response = await fetch(
    `/api/candidates/${encodeURIComponent(documentId)}/profile`,
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(profile),
    },
  );
  if (!response.ok) throw new Error(`Profile update failed (${response.status})`);
  return (await response.json()) as CandidateProfile;
}

export async function deleteCandidate(documentId: string): Promise<void> {
  const response = await fetch(`/api/candidates/${encodeURIComponent(documentId)}`, {
    method: "DELETE",
  });
  if (!response.ok) throw new Error(`Delete request failed (${response.status})`);
}
