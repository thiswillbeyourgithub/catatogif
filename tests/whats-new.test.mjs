// Unit tests of the version logic of site/js/whats-new.js, run by tests/run.py.
//
// The module imports metrics.js, which reads window at load: a bare `window` is
// enough, the DOM part (wireWhatsNew) is checked in a browser, not here.
//
// Written by Claude Code (Opus 5.5).
import { test } from "node:test";
import assert from "node:assert/strict";

globalThis.window = globalThis;
const { compareVersions, unseenVersions } = await import("../site/js/whats-new.js");

test("versions compare numerically, not as text", () => {
  assert.equal(compareVersions("1.10.0", "1.9.0"), 1);
  assert.equal(compareVersions("1.0.0", "1.0.0"), 0);
  assert.equal(compareVersions("garbage", "0.0.1"), -1);
});

test("a first visit shows nothing", () => {
  assert.deepEqual(unseenVersions(["1.0.0"], null, "1.0.0"), []);
});

test("every release since the last visit is shown, none from a newer cached page", () => {
  const all = ["1.3.0", "1.2.0", "1.1.0", "1.0.0"];
  assert.deepEqual(unseenVersions(all, "1.0.0", "1.2.0"), ["1.2.0", "1.1.0"]);
  assert.deepEqual(unseenVersions(all, "1.2.0", "1.2.0"), []);
});
