import assert from "node:assert/strict";
import test from "node:test";
import { listCompleteness, profileCompleteness } from "./candidates.ts";
import type { CandidateListItem, CandidateProfile } from "./candidates.ts";

const item = {
  id: "1",
  document_id: "2",
  full_name: "Jane Doe",
  email: "jane@example.com",
  location: "Casablanca, Morocco",
  skills: ["Excel"],
  experiences: [{ company: "Acme", title: "Analyst" }],
  extraction_model: "local-markdown-v4",
} as unknown as CandidateListItem;

test("a candidate with every required field scores full", () => {
  assert.deepEqual(listCompleteness(item), { complete: 5, total: 5, missing: [] });
});

test("blank or absent fields are reported as missing", () => {
  const quality = listCompleteness({
    ...item,
    full_name: "  ",
    email: null,
    skills: [],
    experiences: [{ ...item.experiences[0], company: null, title: "" }],
  });

  assert.equal(quality.complete, 1);
  assert.deepEqual(quality.missing, [
    "full name",
    "email",
    "skills",
    "work experience",
  ]);
});

test("the profile shape scores the same candidate identically", () => {
  const profile = {
    full_name: "Jane Doe",
    contact: {
      email: "jane@example.com",
      location: { city: "Casablanca", country: "Morocco" },
    },
    skills: ["Excel"],
    work_experience: [{ company: "Acme", job_title: "Analyst" }],
  } as unknown as CandidateProfile;

  assert.deepEqual(profileCompleteness(profile), listCompleteness(item));
  assert.deepEqual(profileCompleteness({ contact: {}, skills: [], work_experience: [] } as unknown as CandidateProfile).missing, [
    "full name",
    "email",
    "location",
    "skills",
    "work experience",
  ]);
});
