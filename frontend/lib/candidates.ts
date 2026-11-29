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
  favorite?: boolean;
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
  metadata: {
    source_language: string | null;
    extracted_language: string | null;
    imported_at: string;
    schema_version: string;
    extraction_model: string | null;
    prompt_version: string | null;
  };
};
