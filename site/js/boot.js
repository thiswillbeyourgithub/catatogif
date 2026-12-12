/* Language and theme, set before the first paint.

   A CLASSIC script loaded without defer in <head> of every page, so it runs before the
   body is parsed: data-lang and data-theme are already on <html> when the page is first
   painted, with no flash of the other language or of the light theme at night. The CSS
   does the actual work (style.css: the .l-en / .l-fr rule and the theme tokens).

   Language: every text of the page is emitted once per language by build_site.py
   (bi()), and one CSS rule hides the language that does not match <html data-lang>.
   Without JavaScript data-lang is unset and the page stays in English.

   Theme: same logic as theme.js in the author's psymap site. A saved choice wins,
   otherwise the system preference, followed live (automatic night mode) until the
   visitor clicks the button.

   Exposes window.__boot = { setLang, toggleTheme } for app.js, which wires the top
   bar controls (no on* attribute in the HTML, so the CSP can forbid inline code).
   Written by Claude Code (Opus 5.5). */
(function (g) {
  "use strict";
  var doc = g.document;
  var root = doc.documentElement;
  var LANGS = ["en", "fr"];
  var LANG_KEY = "lang";
  var THEME_KEY = "catatogif.theme";

  // localStorage throws in some private browsing modes: the choice is then simply
  // not remembered.
  function load(key) {
    try { return g.localStorage.getItem(key); } catch (e) { return null; }
  }
  function save(key, value) {
    try { g.localStorage.setItem(key, value); } catch (e) { /* not remembered */ }
  }

  /** Language to show: the saved choice, else the browser language, else English. */
  function pickLang(saved, browser) {
    if (LANGS.indexOf(saved) >= 0) return saved;
    return String(browser || "").toLowerCase().indexOf("fr") === 0 ? "fr" : "en";
  }

  /** Show `lang`: data-lang for the CSS, the <title>, the alt texts, the selector. */
  function setLang(lang, remember) {
    root.dataset.lang = lang;
    root.lang = lang;
    // Each page carries its title in both languages (data-title-en / data-title-fr).
    var title = root.getAttribute("data-title-" + lang);
    if (title) doc.title = title;
    // alt attributes cannot be hidden by CSS, so they are swapped here (images whose
    // one GIF serves every language carry data-alt-en / data-alt-fr).
    var imgs = doc.querySelectorAll("img[data-alt-" + lang + "]");
    for (var i = 0; i < imgs.length; i++) imgs[i].alt = imgs[i].getAttribute("data-alt-" + lang);
    // The top bar selector does not exist yet on the first call from <head>; app.js
    // calls setLang again once the page is parsed.
    var select = doc.getElementById("lang-select");
    if (select) select.value = lang;
    if (remember) save(LANG_KEY, lang);
  }

  function storedTheme() {
    var v = load(THEME_KEY);
    return v === "light" || v === "dark" ? v : null;
  }
  function applyTheme(theme) { root.dataset.theme = theme; }
  function toggleTheme() {
    var next = root.dataset.theme === "dark" ? "light" : "dark";
    save(THEME_KEY, next);
    applyTheme(next);
  }

  setLang(pickLang(load(LANG_KEY), g.navigator && g.navigator.language), false);

  var darkQuery = g.matchMedia("(prefers-color-scheme: dark)");
  applyTheme(storedTheme() || (darkQuery.matches ? "dark" : "light"));
  darkQuery.addEventListener("change", function () {
    if (!storedTheme()) applyTheme(darkQuery.matches ? "dark" : "light");
  });

  g.__boot = { setLang: setLang, toggleTheme: toggleTheme, pickLang: pickLang };
})(globalThis);
