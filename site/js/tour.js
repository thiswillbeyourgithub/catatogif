/* A short guided tour of the index page, steps in js/tour-steps.js.

   Started by app.js on a first visit (no item asked for in the URL), by ?tour=1 (the
   footer's "Guided tour" link, on both pages), and never over the "What's new" dialog.

   Every step runs in two beats. First it SHOWS the element: scrolled into view, pulsing,
   with an arrow pointing at it, and nothing else moving, so the reader finds it before
   anything changes. Only then does it DO what the element does (unfold an item). A
   scroll-and-pulse on the real elements rather than an overlay with cut-outs: pulsing
   the element itself cannot desynchronise from it on a phone. The arrow is the one piece
   that needs geometry, placed once the scroll has settled and again on resize.

   Under prefers-reduced-motion the stylesheet stops the pulse and the arrow's bounce,
   and this file skips the pauses and scrolls without animation, so the tour still reads
   as a sequence of captions.

   <body class="touring"> while it runs: js/update-check.js never reloads the page then.

   A lighter copy of justelesdocs' src/tour.js (per-site copy, see the diy-webapp-pref
   harmonization plan): no typing nor search, captions from tour-steps.js in the page
   language instead of i18n keys. Written by Claude Code (Opus 5.5). */

import { STEPS, LABELS } from "./tour-steps.js";

/* How long an element is shown before the step acts on it: long enough for the eye to
   land on the arrow, short enough that "Next" never waits on an animation. */
const SHOW_MS = 1200;
const SETTLE_MS = 400;

let bubble = null;
let arrow = null;
let step = 0;
/* Bumped on every step and on teardown: a step's sequence is async (pauses), and a
   reader who presses "Next" mid-sequence must not have the previous step act on. */
let generation = 0;

const lang = () => (document.documentElement.dataset.lang === "fr" ? "fr" : "en");
const calm = () => window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
const wait = (ms) => new Promise((resolve) => setTimeout(resolve, calm() ? 0 : ms));

/** The first visible match of `selector`: the About link exists once per language,
    and the hidden one has no box to point at. */
function find(selector) {
  const all = [...document.querySelectorAll(selector)];
  return all.find((el) => el.getClientRects().length) || all[0] || null;
}

/** The <details> a step unfolds: the target itself, or the one whose <summary> it is. */
const unfolds = (target) => (target.tagName === "SUMMARY" ? target.parentElement : target);

/** Fold every <details> the tour did not ask for, keeping the ones that hold `target`
    (but not the one it is about to unfold), so each step is narrated over the page a
    first-time reader sees. */
function resetUi(target) {
  const own = target && unfolds(target);
  for (const details of document.querySelectorAll("details[open]")) {
    if (!target || !details.contains(target) || details === own) details.open = false;
  }
  if (target && own.tagName !== "DETAILS") target.closest("details")?.setAttribute("open", "");
}

function unmark() {
  document.querySelectorAll(".pulse").forEach((el) => el.classList.remove("pulse"));
  arrow?.remove();
  arrow = null;
}

/** Point the arrow at `target` and make it pulse. */
function mark(target) {
  unmark();
  target.classList.add("pulse");
  arrow = document.createElement("div");
  arrow.className = "tour-arrow";
  arrow.setAttribute("aria-hidden", "true");
  document.body.append(arrow);
  placeArrow(target);
  // Placed first and only then allowed to glide: created with the transition on, it
  // would slide in from the page's top left corner.
  void arrow.offsetWidth;
  arrow.classList.add("tour-arrow-placed");
}

/**
 * To the LEFT of a wide element, pointing right, and ABOVE a small control, pointing
 * down. Below rather than above a control of the top bar, whose top is the screen's
 * edge. In page coordinates, so scrolling carries the arrow with the element.
 */
function placeArrow(target) {
  if (!arrow) return;
  const box = target.getBoundingClientRect();
  const size = 28;
  const left = box.width >= 200 && box.left >= size + 8;
  const below = !left && box.top < size + 8;
  arrow.classList.toggle("tour-arrow-down", !left && !below);
  arrow.classList.toggle("tour-arrow-up", below);
  arrow.textContent = left ? "➜" : below ? "⬆" : "⬇";
  const x = left ? box.left - size - 6 : box.left + Math.min(box.width / 2, 40) - size / 2;
  const y = left ? box.top + Math.min(box.height, 60) / 2 - size / 2 : below ? box.bottom + 4 : box.top - size - 4;
  // The top bar is sticky, so an arrow on it must stay with it: fixed, not absolute.
  const fixed = Boolean(target.closest("#topbar"));
  arrow.classList.toggle("tour-arrow-fixed", fixed);
  arrow.style.left = `${(fixed ? 0 : window.scrollX) + x}px`;
  arrow.style.top = `${(fixed ? 0 : window.scrollY) + y}px`;
}

/** Replay the entrance animation on `el` (style.css, .tour-enter). */
function enter(el) {
  el.classList.remove("tour-enter");
  void el.offsetWidth;  // a reflow, so removing and re-adding the class restarts it
  el.classList.add("tour-enter");
}

/** The caption sits at the bottom of the screen, or at the top when the bottom would
    cover what it describes. Back at the bottom when the top covers it too (the table of
    contents on a phone is taller than the screen): its head, near the top of the
    screen, is what the arrow points at. */
function placeBubble(target) {
  if (!bubble || !target) return;
  const wasTop = bubble.classList.contains("tour-bubble-top");
  bubble.classList.remove("tour-bubble-top");
  const r = target.getBoundingClientRect();
  const overlaps = () => {
    const b = bubble.getBoundingClientRect();
    return r.top < b.bottom && r.bottom > b.top;
  };
  if (overlaps()) {
    bubble.classList.add("tour-bubble-top");
    if (overlaps()) bubble.classList.remove("tour-bubble-top");
  }
  if (bubble.classList.contains("tour-bubble-top") !== wasTop) enter(bubble);
}

function teardown() {
  generation += 1;
  bubble?.remove();
  bubble = null;
  unmark();
  document.body.classList.remove("touring");
  window.removeEventListener("resize", onResize);
  document.removeEventListener("keydown", onKey);
  // The page handed back is the one the tour started from, not one with item 1 open.
  resetUi(null);
}

function onKey(event) {
  if (event.key === "Escape" && bubble) teardown();
}

function onResize() {
  const target = document.querySelector(".pulse");
  if (target) { placeArrow(target); placeBubble(target); }
}

async function show() {
  if (step >= STEPS.length) return teardown();
  generation += 1;
  const gen = generation;
  const spec = STEPS[step];

  unmark();
  renderBubble(spec[lang()]);
  const target = find(spec.target);
  resetUi(target);
  // A step whose element is gone degrades to a caption rather than to an exception.
  if (!target) return;

  // Beat one: show the element and nothing else. Centred, also for an item about to
  // unfold: scrolled to the top, its sticky name ends up under the top bar, and the
  // arrow above it on the bar.
  target.scrollIntoView({ behavior: calm() ? "auto" : "smooth", block: "center" });
  mark(target);
  placeBubble(target);
  await wait(SETTLE_MS);  // the smooth scroll moved the element after the arrow was placed
  if (gen !== generation) return;
  placeArrow(target);
  if (spec.act !== "open") return placeBubble(target);
  await wait(SHOW_MS - SETTLE_MS);
  if (gen !== generation) return;
  // Beat two: what it does.
  unfolds(target).open = true;
  placeArrow(target);
  placeBubble(target);
}

function button(cls, text, onClick) {
  const el = document.createElement("button");
  el.type = "button";
  el.className = `tour-btn ${cls}`;
  el.textContent = text;
  // Stopped here: app.js treats clicks on the page (item names, links) as reading.
  el.addEventListener("click", (event) => { event.stopPropagation(); onClick(); });
  return el;
}

function renderBubble(text) {
  const words = LABELS[lang()];
  const total = STEPS.length;
  if (!bubble) {
    bubble = document.createElement("div");
    bubble.className = "tour-bubble";
    bubble.setAttribute("role", "dialog");
    bubble.setAttribute("aria-live", "polite");
    document.body.append(bubble);
  }
  // Named like the footer link that starts it, which build_site.py writes per language.
  bubble.setAttribute("aria-label", document.querySelector(`#tour-link .l-${lang()}`)?.textContent || "Tour");
  bubble.textContent = "";
  enter(bubble);
  const p = document.createElement("p");
  p.textContent = text;
  const actions = document.createElement("div");
  actions.className = "tour-actions";
  // Where the reader is: without it, "Next" might go on forever.
  const count = document.createElement("span");
  count.className = "tour-count";
  count.textContent = `${step + 1} / ${total}`;
  const last = step === total - 1;
  const next = button("tour-next", last ? words.done : words.next, () => { step++; void show(); });
  actions.append(count);
  if (!last) actions.append(button("tour-skip", words.skip, teardown));
  if (step > 0) actions.append(button("tour-prev", words.prev, () => { step--; void show(); }));
  actions.append(next);
  bubble.append(p, actions);
  next.focus({ preventScroll: true });
}

/** Start (or restart) the tour from the top of the page. */
export function startTour() {
  if (bubble) teardown();
  step = 0;
  window.scrollTo({ top: 0 });
  window.addEventListener("resize", onResize);
  document.addEventListener("keydown", onKey);
  document.body.classList.add("touring");
  void show();
}
