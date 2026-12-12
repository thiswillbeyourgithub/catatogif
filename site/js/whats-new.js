/* "What's new": the release notes, shown once after an update.

   The dialog and every release in both languages are in the HTML already (rendered by
   scripts/build_site.py from docs/changelog/, one <article data-version> per release).
   This module only decides which releases to show and opens it.

   The browser remembers the version it last ran. On the next visit after an update,
   every release after that one is shown, so a visitor who skipped two releases reads
   both. A first visit only records the version: release notes of a site never seen
   before are noise. The version button of the footer opens every release.

   Adapted from neurarium's public/js/changelog.js (per-site copy, see the
   diy-webapp-pref harmonization plan). Written by Claude Code (Opus 5.5). */

import { trackEvent } from "./metrics.js";

const SEEN_KEY = "catatogif.changelogSeen";

/** "1.10.0" -> [1, 10, 0], or null when the string is not a version. */
export function parseVersion(version) {
  const m = /^(\d+)\.(\d+)\.(\d+)$/.exec(String(version || "").trim());
  return m ? m.slice(1).map(Number) : null;
}

/** -1, 0 or 1, comparing numerically ("1.10.0" is after "1.9.0"). Unparseable sorts first. */
export function compareVersions(a, b) {
  const pa = parseVersion(a) || [0, 0, 0];
  const pb = parseVersion(b) || [0, 0, 0];
  for (let i = 0; i < 3; i += 1) if (pa[i] !== pb[i]) return pa[i] < pb[i] ? -1 : 1;
  return 0;
}

/**
 * The releases to show automatically: after `seen`, up to `current`. Nothing on a first
 * visit (no `seen`).
 *
 * unseenVersions(["1.2.0", "1.1.0", "1.0.0"], "1.0.0", "1.2.0") is ["1.2.0", "1.1.0"].
 */
export function unseenVersions(versions, seen, current) {
  if (!seen) return [];
  return versions.filter((v) => compareVersions(v, seen) > 0 && compareVersions(v, current) <= 0);
}

/** Wire the dialog, then open it if this visit follows an update. */
export function wireWhatsNew(boot) {
  const dialog = document.getElementById("whats-new");
  if (!dialog) return;
  const releases = [...dialog.querySelectorAll(".release")];
  // `versions` null shows every release, from the footer button.
  const show = (versions, since) => {
    for (const r of releases) r.hidden = Boolean(versions) && !versions.includes(r.dataset.version);
    dialog.classList.toggle("since", since);
    dialog.showModal();
  };
  document.getElementById("whats-new-open")?.addEventListener("click", () => {
    trackEvent("whats-new");
    show(null, false);
  });
  document.getElementById("whats-new-close")?.addEventListener("click", () => dialog.close());
  // A click on the backdrop lands on the <dialog> itself, a click inside on a child.
  dialog.addEventListener("click", (event) => { if (event.target === dialog) dialog.close(); });

  const current = document.documentElement.dataset.version;
  const fresh = unseenVersions(releases.map((r) => r.dataset.version), boot.load(SEEN_KEY), current);
  boot.save(SEEN_KEY, current);
  if (fresh.length) show(fresh, true);
}
