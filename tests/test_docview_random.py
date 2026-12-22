"""Random writing in the document view (static/docview.js).

The other tests check sequences somebody thought of. This one types,
deletes, moves, clicks and undoes at random, on a single sheet and on the
first and the LAST sheet of a workbook. It would have found the errors of
22.12.2026 (lines shown twice, formulas that did not open, a line that
stayed invisible after Ctrl+Y). Two parts per run:

  writing   after every step the text must be exactly the expected one and
            the open field must show the expected line
  anything  also undo, redo, clicks, leaving; at the end no line may be
            hidden, faded or shown twice, and every formula must open the
            text it belongs to

A short run is part of the normal suite. A long one before a release:

    ENGIPAD_RANDOM_RUNS=200 pytest tests/test_docview_random.py

A failure names its number and the steps; the same number always gives the
same steps (only the pauses of the computer differ):

    ENGIPAD_RANDOM_FIRST=57 ENGIPAD_RANDOM_RUNS=1 pytest tests/test_docview_random.py
"""
import os
import random
import threading

import pytest

playwright_sync = pytest.importorskip("playwright.sync_api")

from werkzeug.serving import make_server  # noqa: E402

from app import create_app  # noqa: E402

RUNS = int(os.environ.get("ENGIPAD_RANDOM_RUNS", "9"))
FIRST = int(os.environ.get("ENGIPAD_RANDOM_FIRST", "0"))

# (workbook, sheet to write on)
BOOKS = [("", None), ("##S1\n\n##S2\n", "S1"), ("##S1\n\n##S2\n", "S2")]

# what can be clicked in the document
TARGETS = ".output-container > :is(.formula-block[data-lines], .dv-mark, .dv-pending, .dv-start)"

STATE = """() => [document.getElementById('code-textarea').value,
    document.activeElement.className, document.activeElement.value]"""

# the last calculation is done, and it was for the text shown
SETTLED = """() => {
    const text = document.getElementById('code-textarea').value;
    return EngiPadEditor.resultCode() === text && !document.querySelector('.dv-stale'); }"""

WRONG = """() => {
    const out = document.querySelector('.output-container'), wrong = [];
    out.querySelectorAll('.dv-hidden').forEach(b => wrong.push('invisible: line ' + b.dataset.lines));
    out.querySelectorAll('.dv-pending').forEach(b => wrong.push('grey text: ' + b.textContent));
    if (out.querySelector('.dv-active')) wrong.push('field still open');
    return wrong; }"""

PRESS = """([selector, i]) => {
    document.querySelectorAll(selector)[i].dispatchEvent(
        new MouseEvent('mousedown', {bubbles: true, cancelable: true}));
    const f = document.querySelector('.dv-field');
    return f && f.isConnected ? f.value : null; }"""


@pytest.fixture(scope="module")
def page():
    server = make_server("127.0.0.1", 0, create_app(), threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    with playwright_sync.sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as exc:  # no browser installed
            pytest.skip(f"Chromium not available: {exc}")
        page = browser.new_page(viewport={"width": 1300, "height": 800})
        page.errors = []
        page.on("pageerror", lambda e: page.errors.append(str(e)))
        page.address = f"http://127.0.0.1:{server.server_port}/"
        yield page
        browser.close()
    server.shutdown()


def start(page, book, sheet):
    page.goto("about:blank")
    page.goto(page.address)
    page.evaluate("([book, sheet]) => EngiPadEditor.setWorkbook(book, sheet)", [book, sheet])
    page.wait_for_selector(".dv-start")
    page.click(".dv-start")


def pause(page, rnd):
    """Sometimes the result comes in between, sometimes not."""
    if rnd.random() < 0.4:
        page.wait_for_timeout(rnd.choice([5, 30, 120, 300]))


def write(page, rnd, steps):
    """Steps with a known outcome; `lines` and `at` say what must be there."""
    keys, lines, at = page.keyboard, [""], 0
    for n in range(1, 4):
        keys.type(f"a{n} = {n}")
        keys.press("Enter")
        lines.insert(at, f"a{n} = {n}")
        at += 1
    for number in range(4, 4 + rnd.randint(10, 25)):
        step = rnd.choice(["add", "add", "enter", "enter", "enter above", "up", "down", "backspace",
                           "backspace", "delete", "new text", "comment", "clear", "redo without effect"])
        steps.append(step)
        if step == "add":
            keys.press("End")
            keys.type(f"+{number}")
            lines[at] += f"+{number}"
        elif step in ("new text", "comment"):
            lines[at] = f"b{number} = {number}" if step == "new text" else "# c"
            keys.press("Control+a")
            keys.type(lines[at])
        elif step == "clear":
            if lines[at]:
                keys.press("Control+a")
                keys.press("Delete")
            lines[at] = ""
        elif step == "enter":
            keys.press("End")
            keys.press("Enter")
            at += 1
            lines.insert(at, "")
        elif step == "enter above":
            keys.press("Home")
            keys.press("Enter")
            lines.insert(at, "")
            at += 1
        elif step == "up":
            keys.press("ArrowUp")
            at = max(0, at - 1)
        elif step == "down":
            keys.press("ArrowDown")
            at = min(len(lines) - 1, at + 1)
        elif step == "redo without effect":
            keys.press("Control+y")
        else:
            keys.press("End")
            if lines[at] == "" and len(lines) > 1:         # an empty line goes
                del lines[at]
                at = max(0, at - 1) if step == "backspace" else min(at, len(lines) - 1)
            elif step == "backspace":
                lines[at] = lines[at][:-1]
            keys.press(step.capitalize())
        pause(page, rnd)
        assert page.evaluate(STATE) == ["\n".join(lines), "dv-field", lines[at]], steps


def anything(page, rnd, steps):
    keys = page.keyboard
    for number in range(40, 40 + rnd.randint(8, 18)):
        step = rnd.choice(["add", "enter", "backspace", "clear", "up", "down", "undo", "undo", "redo",
                           "escape", "click", "click", "click beside"])
        steps.append(step)
        if step == "click":
            count = page.locator(TARGETS).count()
            if count:
                page.evaluate(PRESS, [TARGETS, rnd.randrange(count)])
        elif step == "click beside":
            page.mouse.click(5, 790)
        elif not page.evaluate("document.activeElement.classList.contains('dv-field')"):
            steps[-1] += " (nothing open)"
        elif step == "add":
            keys.press("End")
            keys.type(f"+{number}")
        elif step == "clear":
            keys.press("Control+a")
            keys.press("Delete")
        else:
            keys.press({"enter": "Enter", "backspace": "Backspace", "up": "ArrowUp", "down": "ArrowDown",
                        "undo": "Control+z", "redo": "Control+y", "escape": "Escape"}[step])
        pause(page, rnd)


def check(page, steps):
    page.wait_for_timeout(400)
    page.keyboard.press("Escape")
    page.mouse.click(5, 790)
    try:
        page.wait_for_function(SETTLED, timeout=10000)
    except playwright_sync.TimeoutError:
        pytest.fail(f"the result never belonged to the text: {steps}")
    assert page.evaluate(WRONG) == [], steps
    text = page.input_value("#code-textarea").split("\n")
    formulas = ".output-container > .formula-block[data-lines]"
    ranges = page.evaluate("s => [...document.querySelectorAll(s)].map(b => b.dataset.lines)", formulas)
    for i, lines in enumerate(ranges):
        first, last = map(int, lines.split("-"))
        assert page.evaluate(PRESS, [formulas, i]) == "\n".join(text[first - 1:last]), (lines, steps)
    page.keyboard.press("Escape")


@pytest.mark.parametrize("number", range(FIRST, FIRST + RUNS))
def test_random_writing(page, number):
    book, sheet = BOOKS[number % len(BOOKS)]
    rnd = random.Random(number)
    steps = []
    start(page, book, sheet)
    write(page, rnd, steps)
    steps.append("|")
    anything(page, rnd, steps)
    check(page, steps)
    assert not page.errors, (page.errors, steps)
