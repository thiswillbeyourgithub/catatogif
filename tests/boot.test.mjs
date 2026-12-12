// Unit tests of site/js/boot.js, run by tests/run.py (node --test on tests/*.test.mjs).
//
// boot.js is a classic script that runs against the page at load, so it is evaluated
// here in a vm context holding just enough of a browser (document, localStorage,
// navigator, location, matchMedia) and its exposed __boot is checked.
//
// Written by Claude Code (Opus 5.5).
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const SOURCE = readFileSync(new URL("../site/js/boot.js", import.meta.url), "utf8");

function boot({ search = "", stored = {}, languages = ["en-US"], dark = false } = {}) {
  const attrs = { "data-title-en": "Title EN", "data-title-fr": "Titre FR" };
  const root = { dataset: {}, lang: "", getAttribute: (k) => attrs[k] ?? null };
  const store = { ...stored };
  const g = {
    document: { documentElement: root, title: "", querySelectorAll: () => [], getElementById: () => null },
    localStorage: { getItem: (k) => store[k] ?? null, setItem: (k, v) => { store[k] = String(v); } },
    navigator: { languages, language: languages[0] },
    location: { search },
    matchMedia: () => ({ matches: dark, addEventListener() {} }),
  };
  g.window = g;
  vm.runInNewContext(SOURCE, g);
  return { g, root, store };
}

test("pickLang: URL, then saved, then the first browser language offered", () => {
  const { pickLang } = boot().g.__boot;
  assert.equal(pickLang("?lang=fr", "en", ["en-US"]), "fr");
  assert.equal(pickLang("?x=1&lang=en", "fr", ["fr"]), "en");
  assert.equal(pickLang("?lang=de", "fr", ["en"]), "fr"); // unknown in the URL: ignored
  assert.equal(pickLang("", "en", ["fr-FR"]), "en");
  assert.equal(pickLang("", null, ["de-DE", "fr-FR", "en"]), "fr");
  assert.equal(pickLang("", null, ["FR-be"]), "fr");
  assert.equal(pickLang("", null, ["de", "it"]), "en");
  assert.equal(pickLang("", null, []), "en");
});

test("a ?lang= in the URL is applied and remembered, a browser guess is not", () => {
  const fromUrl = boot({ search: "?lang=fr" });
  assert.equal(fromUrl.root.dataset.lang, "fr");
  assert.equal(fromUrl.g.document.title, "Titre FR");
  assert.equal(fromUrl.store.lang, "fr");
  const guessed = boot({ languages: ["fr-FR"] });
  assert.equal(guessed.root.dataset.lang, "fr");
  assert.equal(guessed.store.lang, undefined);
});

test("theme: the saved choice wins over the system, toggling saves", () => {
  assert.equal(boot({ dark: true }).root.dataset.theme, "dark");
  const saved = boot({ dark: true, stored: { "catatogif.theme": "light" } });
  assert.equal(saved.root.dataset.theme, "light");
  saved.g.__boot.toggleTheme();
  assert.equal(saved.root.dataset.theme, "dark");
  assert.equal(saved.store["catatogif.theme"], "dark");
});
