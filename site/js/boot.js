/* Language and theme, set before the first paint.

   A CLASSIC script loaded without defer in <head> of every page, so it runs before the
   body is parsed: data-lang and data-theme are already on <html> when the page is first
   painted, with no flash of the other language or of the light theme at night. The CSS
   does the actual work (style.css: the .l-en / .l-fr rule and the theme tokens).

   Language: every text of the page is emitted once per language by build_site.py
   (bi()), and one CSS rule hides the language that does not match <html data-lang>.
   Without JavaScript data-lang is unset and the page stays in English. The language is
   also in the URL (?lang=fr, written by app.js when the visitor switches), so a shared
   link opens in the language it was copied in.

   Theme: same logic as theme.js in the author's psymap site. A saved choice wins,
   otherwise the system preference, followed live (automatic night mode) until the
   visitor clicks the button.

   Exposes window.__boot = { setLang, toggleTheme, pickLang, load, save } for the
   modules: app.js wires the top bar controls (no on* attribute in the HTML, so the CSP
   can forbid inline code), the others reuse the storage helpers.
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

  /**
   * Language to show, first match wins: the ?lang= of the URL (a shared link), the
   * saved choice, the first of the browser's preferred languages the page has, English.
   *
   * pickLang("?lang=fr", "en", ["en-US"]) is "fr"; pickLang("", null, ["de-DE",
   * "fr-FR", "en"]) is "fr" (German is not offered, French comes before English).
   */
  function pickLang(search, saved, languages) {
    var m = /[?&]lang=([a-z]{2})(?:&|$)/.exec(search || "");
    if (m && LANGS.indexOf(m[1]) >= 0) return m[1];
    if (LANGS.indexOf(saved) >= 0) return saved;
    for (var i = 0; i < (languages || []).length; i++) {
      var primary = String(languages[i]).toLowerCase().split("-")[0];
      if (LANGS.indexOf(primary) >= 0) return primary;
    }
    return LANGS[0];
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

  // A language asked for in the URL is remembered like a click on the selector, so it
  // stays when the visitor follows a link to the other page.
  var nav = g.navigator || {};
  var fromUrl = /[?&]lang=/.test(g.location.search);
  setLang(pickLang(g.location.search, load(LANG_KEY), nav.languages || [nav.language]), fromUrl);

  var darkQuery = g.matchMedia("(prefers-color-scheme: dark)");
  applyTheme(storedTheme() || (darkQuery.matches ? "dark" : "light"));
  darkQuery.addEventListener("change", function () {
    if (!storedTheme()) applyTheme(darkQuery.matches ? "dark" : "light");
  });

  g.__boot = { setLang: setLang, toggleTheme: toggleTheme, pickLang: pickLang, load: load, save: save };
})(globalThis);
