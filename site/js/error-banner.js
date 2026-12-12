/* Red, dismissible error banners stacked at the top of the page.

   A failure is shown to the reader as an explicit red banner (the real message and the
   file it came from), never only in the console nobody opens. Several errors stack as
   separate banners; an identical one bumps a "(×N)" counter instead of piling up, and
   a cap keeps a storm of distinct errors from burying the page. Each banner has a × to
   dismiss it.

   A CLASSIC script loaded right after boot.js in the <head> of both pages, before the
   modules, so it also catches a module that fails to load. Covers uncaught errors,
   unhandled promise rejections, failed <script>/<link> loads, and GIFs that fail to load
   (with a hint to reload, the usual cause being a flaky connection). An element marked
   data-optional (the analytics config and tracker, often blocked) is left alone.
   Sentences in the page language (data-lang, set by boot.js just before).

   Exposes window.showErrorBanner(message) so app code can surface a caught error the
   same way.

   Copied from justelesdocs' src/error-banner.js (per-site copy, see the
   diy-webapp-pref harmonization plan): the sentences are here instead of in compat.js,
   which this site does not have, and images are watched. Written by Claude Code
   (Opus 5.5). */
(function (g) {
  "use strict";
  var MAX_BANNERS = 6;
  // message -> { count, countEl }: a repeat bumps the counter, a dismiss frees it.
  var active = new Map();
  var container = null;

  var SENTENCES = {
    en: {
      error_close: "Close",
      error_load: "Could not load {0}. Reload the page.",
      error_gif: "A GIF could not be loaded. Check your connection and reload the page.",
      error_uncaught: "Error: {0}",
      error_unhandled: "Error: {0}"
    },
    fr: {
      error_close: "Fermer",
      error_load: "Impossible de charger {0}. Rechargez la page.",
      error_gif: "Un GIF n'a pas pu être chargé. Vérifiez votre connexion et rechargez la page.",
      error_uncaught: "Erreur : {0}",
      error_unhandled: "Erreur : {0}"
    }
  };

  function say(key, value) {
    var table = SENTENCES[g.document.documentElement.dataset.lang] || SENTENCES.en;
    // A function, so a "$&" in an error message is not read as a replacement pattern.
    return table[key].replace("{0}", function () { return value; });
  }

  function stack() {
    var doc = g.document;
    if (container) return container;
    if (!doc.body) return null;
    container = doc.createElement("div");
    container.id = "banners";
    doc.body.insertBefore(container, doc.body.firstChild);
    return container;
  }

  function showErrorBanner(message) {
    if (!message) return;
    message = String(message);
    var doc = g.document;
    var root = stack();
    if (!root) {
      // An error before <body> was parsed: show it as soon as the body exists.
      doc.addEventListener("DOMContentLoaded", function () { showErrorBanner(message); });
      return;
    }
    var existing = active.get(message);
    if (existing) {
      existing.count += 1;
      existing.countEl.textContent = " (×" + existing.count + ")";
      return;
    }
    if (active.size >= MAX_BANNERS) return;

    var banner = doc.createElement("div");
    banner.className = "error-banner";
    banner.setAttribute("role", "alert");
    var text = doc.createElement("span");
    text.textContent = message;
    var countEl = doc.createElement("span");
    var close = doc.createElement("button");
    close.type = "button";
    close.className = "banner-close";
    close.setAttribute("aria-label", say("error_close", ""));
    close.textContent = "×";
    close.addEventListener("click", function () {
      root.removeChild(banner);
      active.delete(message);
    });
    banner.appendChild(text);
    banner.appendChild(countEl);
    banner.appendChild(close);
    root.appendChild(banner);
    active.set(message, { count: 1, countEl: countEl });
  }

  // Uncaught script errors, plus failed <script>/<link>/<img> loads (capture phase,
  // since resource errors do not bubble). An element marked data-optional (the
  // analytics config and tracker, often blocked by an ad blocker) handles its own
  // absence.
  g.addEventListener("error", function (event) {
    var el = event.target;
    if (el && el !== g && el.tagName) {
      if (el.dataset && el.dataset.optional) return;
      // One sentence for every GIF, so failures merge into one banner with a (×N)
      // counter instead of covering the page (the file is in the console).
      if (el.tagName === "IMG") showErrorBanner(say("error_gif", ""));
      else if (el.tagName === "SCRIPT" || el.tagName === "LINK") showErrorBanner(say("error_load", el.src || el.href));
      return;
    }
    // "Script error." without a file is an opaque cross-origin error: nothing to show.
    if (!event.filename && event.message === "Script error.") return;
    var where = event.filename
      ? " (" + event.filename.split("/").pop() + ":" + (event.lineno || 0) + ")"
      : "";
    showErrorBanner(say("error_uncaught", (event.message || event.error) + where));
  }, true);

  // Promise rejections nothing caught (a failed fetch that was not awaited, say).
  g.addEventListener("unhandledrejection", function (event) {
    var reason = event.reason;
    showErrorBanner(say("error_unhandled", (reason && (reason.message || String(reason))) || reason));
  });

  g.showErrorBanner = showErrorBanner;
})(globalThis);
