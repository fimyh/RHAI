export type CandidateExperience = {
  company: string | null;
  title: string | null;
  start: string | null;
  end: string | null;
  current: boolean | null;
  description: string | null;
  location: { city: string | null; country: string | null } | null;
  responsibilities: string[];
};

export type CandidateListItem = {
  id: string;
  document_id: string;
  full_name: string | null;
  email: string | null;
  location: string | null;
  skills: string[];
  experiences: CandidateExperience[];
  extraction_model: string | null;
  // documents.converter: "markitdown" for the PDF text layer, "rapidocr" when OCR read the pages.
  converter?: string | null;
  favorite?: boolean;
  // Set when another active candidate shares the same email (or phone) key.
  duplicate_of?: string | null;
  // The AI score only; the verdict, gaps and flags come from the profile endpoint.
  quality_score?: number | null;
};

export type CandidateListResponse = {
  items: CandidateListItem[];
  total: number;
  page: number;
  page_size: number;
};

export type CandidateProfileLocation = {
  city: string | null;
  country: string | null;
};

export type CandidateAssessment = {
  score?: number | null;
  verdict?: string | null;
  gaps?: string[];
  flags?: string[];
};

// Every criterion GET /candidates accepts. Empty strings and empty lists are dropped, never sent.
export type CandidateFilters = {
  name?: string;
  email?: string;
  phone?: string;
  skills?: string[];
  company?: string;
  role?: string;
  school?: string;
  degree?: string;
  language?: string;
  certification?: string;
  city?: string;
  country?: string;
  summary?: string;
  source_language?: string;
  extraction_model?: string;
  judgment?: string;
  notes?: string;
  min_rating?: number;
  max_rating?: number;
  min_quality?: number;
  max_quality?: number;
  imported_from?: string;
  imported_to?: string;
};

const NUMERIC_FILTERS = new Set(["min_rating", "max_rating", "min_quality", "max_quality"]);

// Turns a form's string draft into the typed filters the table sends to GET /candidates.
export function draftToFilters(draft: Record<string, string>): CandidateFilters {
  const filters: Record<string, unknown> = {};
  for (const [key, raw] of Object.entries(draft)) {
    const value = raw.trim();
    if (!value) continue;
    if (key === "skills") {
      const list = value
        .split(",")
        .map((skill) => skill.trim())
        .filter(Boolean);
      if (list.length) filters.skills = list;
    } else if (NUMERIC_FILTERS.has(key)) {
      const number = Number(value);
      if (Number.isFinite(number)) filters[key] = number;
    } else {
      filters[key] = value;
    }
  }
  return filters as CandidateFilters;
}

export type CandidateProfile = {
  document_id: string;
  full_name: string | null;
  first_name: string | null;
  last_name: string | null;
  contact: {
    email: string | null;
    location: CandidateProfileLocation | null;
  };
  work_experience: {
    job_title: string | null;
    company: string | null;
    location: CandidateProfileLocation | null;
    start_date: string | null;
    end_date: string | null;
    is_current: boolean;
    responsibilities: string[];
  }[];
  skills: string[];
  summary: string | null;
  links: string[];
  education: {
    institution: string | null;
    degree: string | null;
    field: string | null;
    start_date: string | null;
    end_date: string | null;
  }[];
  certifications: {
    name: string | null;
    issuer: string | null;
    date: string | null;
    identifier: string | null;
  }[];
  languages: {
    language: string | null;
    level: string | null;
  }[];
  felt_experience?: string | null;
  rh_judgment?: string | null;
  rh_rating?: number | null;
  // AI read of the document from the extraction call; absent for offline extractions.
  quality?: CandidateAssessment | null;
  metadata: {
    source_language: string | null;
    extracted_language: string | null;
    imported_at: string;
    schema_version: string;
    extraction_model: string | null;
    prompt_version: string | null;
  };
};

// Chronological view of one profile: both work and education, newest start first, undated last.
export type TimelineEntry = {
  kind: "experience" | "education";
  title: string;
  subtitle: string | null;
  start: string | null;
  end: string | null;
  current: boolean;
};

export function candidateTimeline(profile: CandidateProfile): TimelineEntry[] {
  const entries: TimelineEntry[] = [
    ...profile.work_experience.map((job) => ({
      kind: "experience" as const,
      title: job.job_title ?? "Role",
      subtitle: job.company,
      start: job.start_date,
      end: job.end_date,
      current: job.is_current,
    })),
    ...profile.education.map((entry) => ({
      kind: "education" as const,
      title: entry.degree ?? "Education",
      subtitle: entry.institution,
      start: entry.start_date,
      end: entry.end_date,
      current: false,
    })),
  ];
  // Dates are ISO strings (YYYY-MM-DD), so a plain string compare sorts them.
  return entries.sort((a, b) => (b.start ?? "").localeCompare(a.start ?? ""));
}

export type Completeness = {
  complete: number;
  total: number;
  missing: string[];
};

// The five fields RH needs to act on a candidate. Education, links and languages are
// deliberately excluded — many valid CVs omit them, so they must not read as a defect.
const REQUIRED_INFO = ["full name", "email", "location", "skills", "work experience"] as const;

const filled = (value: string | null | undefined) => Boolean(value?.trim());

function score(present: boolean[]): Completeness {
  return {
    complete: present.filter(Boolean).length,
    total: REQUIRED_INFO.length,
    missing: REQUIRED_INFO.filter((label, index) => !present[index]),
  };
}

export function listCompleteness(item: CandidateListItem): Completeness {
  return score([
    filled(item.full_name),
    filled(item.email),
    filled(item.location),
    item.skills.length > 0,
    item.experiences.some((e) => filled(e.company) || filled(e.title)),
  ]);
}

export function profileCompleteness(profile: CandidateProfile): Completeness {
  const location = profile.contact?.location;
  return score([
    filled(profile.full_name),
    filled(profile.contact?.email),
    filled(location?.city) || filled(location?.country),
    profile.skills.length > 0,
    profile.work_experience.some((e) => filled(e.company) || filled(e.job_title)),
  ]);
}

export function completenessSummary(completeness: Completeness): string {
  return completeness.missing.length
    ? `Missing: ${completeness.missing.join(", ")}`
    : "All necessary information extracted";
}

export function completenessBadgeClass(completeness: Completeness): string {
  if (completeness.complete === completeness.total) return "bg-green-600 text-white";
  if (completeness.complete >= Math.ceil(completeness.total / 2)) return "bg-amber-400 text-black";
  return "bg-red-500 text-white";
}

// Shared 0-10 scale: RH rating and AI quality score must read the same way everywhere.
export function scoreBadgeClass(score: number): string {
  if (score <= 2) return "bg-red-500 text-white";
  if (score <= 4) return "bg-orange-500 text-white";
  if (score <= 6) return "bg-amber-400 text-black";
  if (score <= 8) return "bg-lime-500 text-black";
  return "bg-green-600 text-white";
}

// Strips markdown table artifacts (pipes, separator rows) and normalizes whitespace so an
// extracted CV summary reads as plain text instead of raw "| --- |" table syntax.
export function cleanSummary(text: string): string {
  return text
    .split("\n")
    .map((line) =>
      line
        .replace(/\|/g, " ")
        .replace(/[-:\s]{3,}/g, " ")
        .replace(/\s+/g, " ")
        .trim()
    )
    .filter(Boolean)
    .join("\n");
}
