/* Page behaviour once the HTML is parsed: the top bar controls and the item list.

   An ES module (deferred by nature), loaded by every page. Language and theme are
   already applied by boot.js in <head>; this wires the controls that change them, and
   on the index page the "show all" button and the links to items. The HTML carries no
   on* attribute, so the CSP can forbid inline code.

   Written by Claude Code (Opus 5.5). */

const boot = window.__boot;

/** Open or close every item at once. The state lives in a class on <html> so that the
    CSS picks the matching button label. */
function toggleAll(button) {
  const open = document.documentElement.classList.toggle("all-open");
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
    // In the URL too, so a link copied now opens in this language (the hash, an open
    // item, is kept). replaceState: switching language is not a step to go back to.
    const url = new URL(location.href);
    url.searchParams.set("lang", select.value);
    history.replaceState(history.state, "", url);
  });
  document.getElementById("theme-btn")?.addEventListener("click", () => boot.toggleTheme());
  document.getElementById("totop")?.addEventListener("click", () => window.scrollTo({ top: 0, behavior: "smooth" }));
}

function wireItems() {
  const toggle = document.getElementById("toggle-all");
  toggle?.addEventListener("click", () => toggleAll(toggle));
  // The click handler runs before the browser scrolls, so it scrolls to the opened
  // item; hashchange covers back/forward.
  document.addEventListener("click", (event) => {
    const link = event.target.closest?.('a[href^="#"]');
    if (link) openItem(link.getAttribute("href"));
  });
  window.addEventListener("hashchange", () => openItem(location.hash));
  if (location.hash) {
    openItem(location.hash);
    document.getElementById(location.hash.slice(1))?.scrollIntoView();
  }
}

// The images and the selector did not exist when boot.js first ran in <head>.
boot.setLang(document.documentElement.dataset.lang, false);
wireTopBar();
wireItems();
