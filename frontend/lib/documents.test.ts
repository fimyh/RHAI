import assert from "node:assert/strict";
import test from "node:test";
import { isTerminal } from "./documents.ts";

test("polling stops only at statuses the backend no longer advances", () => {
  for (const status of ["needs_ocr", "done", "failed"] as const) {
    assert.equal(isTerminal(status), true, status);
  }
  for (const status of ["queued", "converting", "converted", "extracting"] as const) {
    assert.equal(isTerminal(status), false, status);
  }
});
