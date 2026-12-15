// Static test of the theme tokens in site/style.css, run by tests/run.py.
//
// House rule since 2026-12-14: one #8a5cf0 violet in both themes, the old
// paler #b48bff read as pink at night. So :root is the single source of
// --accent and the night tokens must not redefine it.
//
// Written by Claude Code (Opus 5.5).
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const css = readFileSync(new URL("../site/style.css", import.meta.url), "utf8");
const rule = (selector) => {
  const at = css.indexOf(selector + " {");
  assert.ok(at >= 0, `rule ${selector} not found`);
  return css.slice(at, css.indexOf("}", at));
};

test("the day tokens carry the house violet", () => {
  assert.match(rule(":root"), /--accent:\s*#8a5cf0;/);
});

test("the night tokens keep the day violet", () => {
  assert.doesNotMatch(rule(':root[data-theme="dark"]'), /--accent\s*:/);
  assert.ok(!/b48bff/i.test(css), "the pale night accent is back");
});
