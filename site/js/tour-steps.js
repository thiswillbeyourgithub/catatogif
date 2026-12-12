/* The script of the guided tour (js/tour.js): which element each step points at, what
   it does, and its caption in both languages.

   Apart from the engine so that rewording a caption or adding a step does not mean
   reading the engine, and so that tests/tour.test.mjs can check the script against the
   generated index.html without a DOM.

   `target` is a CSS selector that STARTS with an element id ("#item1 figure"): the test
   checks that this id exists in site/index.html, the Playwright walk
   (scripts/tour_walk.py) checks the whole selector. When it matches several elements
   (the About link exists once per language), the tour takes the first visible one.
   `act: "open"` unfolds the target's <details> once it has been shown. Such a step points
   at the <summary> rather than the whole <details>: an open item is taller than the
   screen, and the arrow must land on the name the reader taps.

   Written by Claude Code (Opus 5.5). */

export const STEPS = [
  {
    target: "#toggle-all",
    en: "Welcome to CatatoGIF: each item of the Bush-Francis Catatonia Rating Scale, illustrated by short GIFs.\nThis button opens (or closes) every item at once.",
    fr: "Bienvenue sur CatatoGIF : chaque item de l'échelle de catatonie de Bush-Francis, illustré par de courts GIF.\nCe bouton ouvre (ou ferme) tous les items d'un coup.",
  },
  {
    target: "#toc",
    en: "The table of contents: a click jumps to an item and opens it.",
    fr: "La table des matières : un clic mène à un item et l'ouvre.",
  },
  {
    target: "#item1 details.item > summary",
    act: "open",
    en: "Or tap an item's name to unfold it.",
    fr: "Ou touchez le nom d'un item pour le déplier.",
  },
  {
    target: "#item1 figure",
    en: "Each GIF shows one clinical sign. Its caption gives the score it illustrates and why.\nThe \"source\" link opens the original video at that moment.",
    fr: "Chaque GIF montre un signe clinique. Sa légende donne la cotation illustrée et pourquoi.\nLe lien « source » ouvre la vidéo d'origine à ce moment.",
  },
  {
    target: "#item1 details.text > summary",
    act: "open",
    en: "The item as written in the scale, with what each score from 0 to 3 means.",
    fr: "L'item tel qu'écrit dans l'échelle, avec le sens de chaque cotation de 0 à 3 (traduction non officielle).",
  },
  {
    target: "#lang-select",
    en: "English or French.",
    fr: "Français ou anglais.",
  },
  {
    target: "#theme-btn",
    en: "Light or dark theme.",
    fr: "Thème clair ou sombre.",
  },
  {
    target: "#topbar nav a[href=\"about.html\"]",
    en: "How the site is made, its sources and its limits. The guided tour can be replayed from the footer.",
    fr: "Comment le site est fait, ses sources et ses limites. La visite guidée se relance depuis le bas de page.",
  },
];

/** The labels of the caption's buttons. */
export const LABELS = {
  en: { next: "Next", prev: "Back", skip: "Skip", done: "Done" },
  fr: { next: "Suivant", prev: "Retour", skip: "Passer", done: "Terminer" },
};
