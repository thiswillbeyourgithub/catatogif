// Checks the guided tour's script (site/js/tour-steps.js) against the generated
// site/index.html, run by tests/run.py: a renamed id would otherwise leave a step
// pointing at nothing, which only shows when someone takes the tour. Only the leading
// id of each selector is checked here (no DOM in node); scripts/tour_walk.py walks the
// whole tour in a browser.
//
// Written by Claude Code (Opus 5.5).
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const { STEPS, LABELS } = await import("../site/js/tour-steps.js");
const index = readFileSync(new URL("../site/index.html", import.meta.url), "utf8");

test("every step starts from an id that exists in index.html", () => {
  for (const step of STEPS) {
    const id = /^#([\w-]+)/.exec(step.target)?.[1];
    assert.ok(id, `${step.target} does not start with an id`);
    assert.ok(index.includes(`id="${id}"`), `no id="${id}" in index.html`);
  }
});

test("every caption and label exists in both languages", () => {
  for (const step of STEPS) {
    assert.ok(step.en && step.fr, `${step.target} lacks a caption`);
  }
  assert.deepEqual(Object.keys(LABELS.en), Object.keys(LABELS.fr));
});

test("the footer link that starts the tour is on the page", () => {
  assert.ok(index.includes('id="tour-link" href="index.html?tour=1"'));
});
