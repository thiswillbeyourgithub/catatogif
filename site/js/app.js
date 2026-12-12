/* Page behaviour once the HTML is parsed: the top bar controls and the item list.

   An ES module (deferred by nature), loaded by every page. Language and theme are
   already applied by boot.js in <head>; this wires the controls that change them, and
   on the index page the "show all" button and the links to items. The HTML carries no
   on* attribute, so the CSP can forbid inline code.

   Written by Claude Code (Opus 5.5). */

import { startMetrics, trackEvent } from "./metrics.js";
import { wireWhatsNew } from "./whats-new.js";
import { startTour } from "./tour.js";

const boot = window.__boot;
/** Set once the tour has started on its own, so it does so only on a first visit. */
const TOUR_KEY = "catatogif.tourSeen";
const root = document.documentElement;

/** Smooth scrolling, unless the visitor's system asks for less motion. */
const scrollBehavior = () => (matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth");

/** Browser chrome (mobile address bar) in the page background colour, read from the
    CSS so style.css stays the only place holding the palette. */
function syncThemeColor() {
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.content = getComputedStyle(root).getPropertyValue("--bg").trim();
}

/** Open or close every item at once. The state lives in a class on <html> so that the
    CSS picks the matching button label. */
function toggleAll(button) {
  const open = root.classList.toggle("all-open");
  if (open) trackEvent("show-all");
  button.setAttribute("aria-expanded", String(open));
  for (const details of document.querySelectorAll("details.item")) details.open = open;
}

/** Open the item a "#item5" hash points at. A link to a closed item (table of contents,
    or a shared URL) would otherwise land on a lone item name. */
function openItem(hash) {
  const section = hash && hash.length > 1 && document.getElementById(hash.slice(1));
  const details = section && section.querySelector("details.item");
  if (details) details.open = true;
}

function wireTopBar() {
  const select = document.getElementById("lang-select");
  select?.addEventListener("change", () => {
    boot.setLang(select.value, true);
    trackEvent("language", { lang: select.value });
    // In the URL too, so a link copied now opens in this language (the hash, an open
    // item, is kept). replaceState: switching language is not a step to go back to.
    const url = new URL(location.href);
    url.searchParams.set("lang", select.value);
    history.replaceState(history.state, "", url);
  });
  document.getElementById("theme-btn")?.addEventListener("click", () => boot.toggleTheme());
  document.getElementById("totop")?.addEventListener("click", () => window.scrollTo({ top: 0, behavior: scrollBehavior() }));
}

function wireItems() {
  const toggle = document.getElementById("toggle-all");
  toggle?.addEventListener("click", () => toggleAll(toggle));
  // The click handler runs before the browser scrolls, so it scrolls to the opened
  // item; hashchange covers back/forward.
  document.addEventListener("click", (event) => {
    const link = event.target.closest?.('a[href^="#"]');
    if (link) openItem(link.getAttribute("href"));
    // Items opened by the visitor (its name, or a table of contents link), not by
    // "show all" or a page load: what people come to look up.
    const summary = event.target.closest?.("details.item > summary");
    if (summary && !summary.parentElement.open) trackEvent("item-open", { item: summary.closest("section").id });
    if (link) trackEvent("item-open", { item: link.getAttribute("href").slice(1) });
  });
  window.addEventListener("hashchange", () => openItem(location.hash));
  if (location.hash) {
    openItem(location.hash);
    document.getElementById(location.hash.slice(1))?.scrollIntoView();
  }
}

/** The guided tour: asked for with ?tour=1 (the footer link), or on its own on a
    first visit to the index page. Not over a link to an item (the visitor came for
    that item) nor over the "What's new" dialog, which is modal. */
function wireTour() {
  if (!document.getElementById("toggle-all")) return;  // index.html only
  const url = new URL(location.href);
  const asked = url.searchParams.has("tour");
  if (asked) {
    // Out of the URL, so a reload or a shared link does not replay it.
    url.searchParams.delete("tour");
    history.replaceState(history.state, "", url);
  }
  const first = !boot.load(TOUR_KEY) && !location.hash && !document.querySelector("dialog[open]");
  if (!asked && !first) return;
  boot.save(TOUR_KEY, "1");
  trackEvent("tour-start", { first: String(!asked) });
  startTour();
}

// The images and the selector did not exist when boot.js first ran in <head>.
boot.setLang(root.dataset.lang, false);
startMetrics();
wireTopBar();
wireItems();
wireWhatsNew(boot);
wireTour();
// The theme changes on a click and, until one, with the system setting (boot.js):
// watching the attribute covers both.
syncThemeColor();
new MutationObserver(syncThemeColor).observe(root, { attributes: true, attributeFilter: ["data-theme"] });
