import assert from "node:assert/strict";
import test from "node:test";
import { isTerminal, candidateSearchParams } from "./documents.ts";

test("polling stops only at statuses the backend no longer advances", () => {
  for (const status of ["needs_ocr", "done", "failed"] as const) {
    assert.equal(isTerminal(status), true, status);
  }
  for (const status of ["queued", "converting", "converted", "extracting"] as const) {
    assert.equal(isTerminal(status), false, status);
  }
});

test("candidate search params drop blank filters and repeat skills", () => {
  const params = candidateSearchParams({
    q: "  ada  ",
    page: 2,
    pageSize: 5,
    filters: {
      name: " Ada ",
      skills: ["Python", " ", "JIRA"],
      city: "   ",
      min_rating: 0,
      imported_from: "2026-01-01",
    },
  });

  assert.equal(params.get("q"), "ada");
  assert.equal(params.get("name"), "Ada");
  assert.deepEqual(params.getAll("skills"), ["Python", "JIRA"]);
  assert.equal(params.get("city"), null);
  assert.equal(params.get("min_rating"), "0", "0 is a real threshold, not an empty box");
  assert.equal(params.get("imported_from"), "2026-01-01");
  assert.equal(params.get("page"), "2");
  assert.ok(params.toString().includes("page_size=5"));
});
