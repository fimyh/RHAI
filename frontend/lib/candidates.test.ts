import assert from "node:assert/strict";
import test from "node:test";
import { candidateTimeline, draftToFilters, listCompleteness, profileCompleteness } from "./candidates.ts";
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

test("draftToFilters splits skills and types the numbers", () => {
  assert.deepEqual(
    draftToFilters({ skills: "Python, JIRA", min_quality: "7", country: " Morocco ", name: "  " }),
    { skills: ["Python", "JIRA"], min_quality: 7, country: "Morocco" },
  );
});

test("draftToFilters drops a number it cannot read instead of sending NaN", () => {
  assert.deepEqual(draftToFilters({ min_rating: "high" }), {});
});

test("candidateTimeline merges work and education, newest start first", () => {
  const profile = {
    work_experience: [
      { job_title: "QA Engineer", company: "Acme", start_date: "2020-01-01", end_date: null, is_current: true },
      { job_title: "Intern", company: "Beta", start_date: "2017-06-01", end_date: "2017-12-31", is_current: false },
    ],
    education: [
      { degree: "Master", institution: "ENSA", start_date: "2018-09-01", end_date: "2020-06-30" },
    ],
  } as unknown as CandidateProfile;

  assert.deepEqual(
    candidateTimeline(profile).map((entry) => `${entry.kind}:${entry.title}`),
    ["experience:QA Engineer", "education:Master", "experience:Intern"],
  );
});

test("candidateTimeline keeps undated entries last", () => {
  const profile = {
    work_experience: [{ job_title: "Analyst", company: null, start_date: null, end_date: null, is_current: false }],
    education: [{ degree: "Licence", institution: null, start_date: "2015-01-01", end_date: null }],
  } as unknown as CandidateProfile;

  assert.deepEqual(
    candidateTimeline(profile).map((entry) => entry.title),
    ["Licence", "Analyst"],
  );
});
