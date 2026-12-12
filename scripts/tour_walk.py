# /// script
# requires-python = ">=3.10"
# dependencies = ["click", "loguru", "playwright==1.61.0"]
# ///
"""Walk the guided tour in a real browser and fail on the first thing that is off.

What tests/tour.test.mjs cannot see without a DOM: that each step's whole selector
matches a visible element, which pulses and gets an arrow, that "open" steps unfold
their item, and that the tour leaves the page as it found it. Also checked: the tour
starts on its own only on a first visit without an item in the URL, ?tour=1 replays
it and leaves the URL, Escape quits, French captions, reduced motion, and no red
banner nor console error (a CSP violation is one) along the way.

The site is served by scripts/dev_server.py's server, so with the production headers.
Run after build_site.py::

    uv run scripts/tour_walk.py                      # headless
    uv run scripts/tour_walk.py --shots /tmp/tour    # plus a screenshot per step

Needs a Chromium for Playwright (``uv run --with playwright==1.61.0 playwright
install chromium`` once).

Written by Claude Code (Opus 5.5).
"""
import sys
import threading
from pathlib import Path

import click
from loguru import logger
from playwright.sync_api import Page, sync_playwright

# The server's one line per request (DEBUG) would bury the result.
logger.remove()
logger.add(sys.stderr, level="INFO")

sys.path.insert(0, str(Path(__file__).resolve().parent))
from dev_server import make_server  # noqa: E402

# The step's element, found the way js/tour.js finds it (first visible match).
FIND = """(selector) => {
  const all = [...document.querySelectorAll(selector)];
  return all.find((el) => el.getClientRects().length) || all[0] || null;
}"""


def check(ok: bool, what: str) -> None:
    if not ok:
        raise click.ClickException(what)


def watch(page: Page) -> list[str]:
    """Collect page errors and console errors of ``page`` into the returned list."""
    problems: list[str] = []
    page.on("pageerror", lambda err: problems.append(f"page error: {err}"))
    page.on("console", lambda msg: problems.append(f"console {msg.type}: {msg.text}") if msg.type == "error" else None)
    return problems


def walk(page: Page, lang: str, shots: Path | None) -> None:
    """Press "Next" through the whole tour, already started on ``page``."""
    steps = page.evaluate("async () => (await import('./js/tour-steps.js')).STEPS")
    for i, step in enumerate(steps):
        bubble = page.locator(".tour-bubble p")
        bubble.wait_for()
        check(bubble.inner_text() == step[lang], f"step {i + 1}: caption {bubble.inner_text()!r}, expected {step[lang]!r}")
        check(page.locator(".tour-count").inner_text() == f"{i + 1} / {len(steps)}", f"step {i + 1}: wrong counter")
        page.wait_for_function(f"(s) => ({FIND})(s)?.classList.contains('pulse')", arg=step["target"], timeout=3000)
        check(page.evaluate(f"(s) => ({FIND})(s).getClientRects().length > 0", step["target"]), f"step {i + 1}: {step['target']} is not visible")
        check(page.locator(".tour-arrow").count() == 1, f"step {i + 1}: no arrow")
        if step.get("act") == "open":
            page.wait_for_function(f"(s) => ({FIND})(s).closest('details').open", arg=step["target"], timeout=4000)
        page.wait_for_timeout(500)  # the arrow's glide and the scroll, for the screenshot
        if shots:
            page.screenshot(path=str(shots / f"{lang}_{i + 1:02d}.png"))
        page.locator(".tour-next").click()
    check(page.locator(".tour-bubble").count() == 0, "the bubble stayed after Done")
    check(page.locator(".pulse, .tour-arrow").count() == 0, "a pulse or an arrow stayed after Done")
    check(page.locator("details[open]").count() == 0, "the tour left an item open")
    check(not page.evaluate("document.body.classList.contains('touring')"), "body.touring stayed")


@click.command()
@click.option("--shots", type=click.Path(file_okay=False, path_type=Path), default=None, help="Directory for one screenshot per step.")
def main(shots: Path | None) -> None:
    """Walk the tour in English then French, with and without reduced motion."""
    if shots:
        shots.mkdir(parents=True, exist_ok=True)
    server = make_server(port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}/"
    with sync_playwright() as pw:
        browser = pw.chromium.launch()

        # A first visit: the tour starts on its own, then never again.
        context = browser.new_context(viewport={"width": 1100, "height": 800}, locale="en-US")
        page = context.new_page()
        problems = watch(page)
        page.goto(base + "index.html")
        walk(page, "en", shots)
        page.reload()
        page.wait_for_timeout(800)
        check(page.locator(".tour-bubble").count() == 0, "the tour started again on a second visit")
        # Replayed from the footer link, which leaves the URL; Escape quits.
        page.locator("#tour-link").click()
        page.locator(".tour-bubble").wait_for()
        check("tour" not in page.url, f"?tour=1 stayed in the URL: {page.url}")
        page.keyboard.press("Escape")
        check(page.locator(".tour-bubble").count() == 0, "Escape did not quit the tour")
        check(page.locator("#banners .error-banner").count() == 0, "a red banner showed")
        check(not problems, "\n".join(problems))
        context.close()
        logger.info("English: first visit, second visit, ?tour=1 and Escape fine")

        # A link to an item: no tour over what the visitor came for.
        context = browser.new_context()
        page = context.new_page()
        page.goto(base + "index.html#item5")
        page.wait_for_timeout(800)
        check(page.locator(".tour-bubble").count() == 0, "the tour started over a link to an item")
        context.close()

        # French, on a phone, with reduced motion.
        context = browser.new_context(viewport={"width": 390, "height": 760}, locale="fr-FR", reduced_motion="reduce", is_mobile=True, has_touch=True)
        page = context.new_page()
        problems = watch(page)
        page.goto(base + "about.html")
        page.locator("#tour-link").click()
        walk(page, "fr", shots)
        check(page.locator("#banners .error-banner").count() == 0, "a red banner showed")
        check(not problems, "\n".join(problems))
        context.close()
        logger.info("French, phone, reduced motion: fine")
        browser.close()
    server.shutdown()
    logger.info("Tour walk passed")


if __name__ == "__main__":
    main()
