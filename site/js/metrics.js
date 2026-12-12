/* Optional umami analytics and the trackEvent helper.

   app-config.js (generated at deploy time by scripts/app_config.py, absent when
   site/ is served locally) sets window.__APP_CONFIG__. When it names a tracker,
   startMetrics() appends the umami tag; otherwise nothing is loaded and trackEvent
   does nothing. Umami counts the page views itself (auto-track): the URL holds no
   personal data here, only ?lang= and an item anchor.

   Written by Claude Code (Opus 5.5). */

const config = window.__APP_CONFIG__ || {};
const set = (value) => typeof value === "string" && value.trim() !== "";

/** Append the umami tag, if a tracker is configured. */
export function startMetrics() {
  if (!set(config.url) || !set(config.websiteId)) return;
  const script = document.createElement("script");
  script.defer = true;
  // An ad blocker often refuses it: error-banner.js must not call that a failure.
  script.dataset.optional = "1";
  script.src = config.url.trim();
  script.setAttribute("data-website-id", config.websiteId.trim());
  // Only "false" turns Do Not Track off: an unset or misspelt value falls on the
  // side that tracks fewer people.
  script.setAttribute("data-do-not-track", String(config.dnt || "").trim().toLowerCase() === "false" ? "false" : "true");
  if (set(config.sri)) {
    script.integrity = config.sri.trim();
    script.crossOrigin = "anonymous";
  }
  document.head.append(script);
}

/**
 * Record a named event ("item-open", "language", "tour-start"...) when umami is loaded.
 *
 * @param {string} name - What happened.
 * @param {object} [data] - Public identifiers only, e.g. { item: 5 }.
 */
export function trackEvent(name, data) {
  try {
    window.umami?.track?.(name, data);
  } catch {
    // Analytics are never worth an exception on a page that works without them.
  }
}

// For classic scripts and the console.
window.trackEvent = trackEvent;
