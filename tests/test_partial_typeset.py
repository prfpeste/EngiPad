"""Only changed result blocks are replaced and typeset again (static/editor.js,
applyResultPage / replaceChangedBlocks), since 1.5.0.

The way of the live update and of the web version: the shell computes the
whole page, applyResultPage puts its result into the current page. Equal
blocks at the start and at the end stay the same elements with their
typeset formulas; the result must always equal a freshly loaded page.
Browser tests against the Flask app, skipped without playwright/Chromium.
"""
import threading

import pytest

playwright_sync = pytest.importorskip("playwright.sync_api")

from werkzeug.serving import make_server  # noqa: E402

from app import create_app  # noqa: E402
from tests.test_editor_browser import tiny_png  # noqa: E402

# Since 1.5.0 EngiPad starts with the text editor folded away (document
# view). These tests type into the editor: a browser that remembers nothing
# yet gets "editor open" (a choice made in the test is kept).
EDITOR_OPEN = ("try { if (localStorage.getItem('engipad_editor_panel') === null) "
               "localStorage.setItem('engipad_editor_panel', 'open'); } catch (e) {}")

LINES = ["a = 2'm", "b = 3'm", "c = a*b", "'Text line'", "d = c + 1'm^2", "e = sqrt(d)"]


@pytest.fixture(scope="module")
def base_url():
    server = make_server("127.0.0.1", 0, create_app(), threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/"
    server.shutdown()


@pytest.fixture(scope="module")
def browser():
    with playwright_sync.sync_playwright() as p:
        try:
            instance = p.chromium.launch()
        except Exception as exc:  # no browser installed
            pytest.skip(f"Chromium not available: {exc}")
        yield instance
        instance.close()


@pytest.fixture
def make_page(browser, base_url):
    opened = []

    def make(width=1400, height=800):
        context = browser.new_context(viewport={"width": width, "height": height})
        context.add_init_script(EDITOR_OPEN)
        page = context.new_page()
        page.errors = []
        page.on("pageerror", lambda e: page.errors.append(str(e)))
        page.goto(base_url, wait_until="domcontentloaded")
        page.wait_for_selector('[data-icon="calc"] svg')
        page.wait_for_function("window.MathJax && MathJax.startup && MathJax.startup.document")
        opened.append((context, page))
        return page
    yield make
    for context, page in opened:
        assert not page.errors, page.errors
        context.close()


def recalc(page, lines):
    """Like the live update: compute the page, put its result in."""
    page.fill("#code-textarea", "\n".join(lines))
    page.evaluate("""async () => {
        const form = document.getElementById('calc-form');
        window.EngiPadEditor.updateHiddenFields();
        const html = await window.EngiPadShell.calculate(form, new AbortController().signal);
        await window.EngiPadEditor.applyResultPage(html);
    }""")


def mark_blocks(page):
    page.evaluate("""() => document.querySelectorAll('.output-container .formula-block')
        .forEach((b, i) => { b.dataset.mark = String(i); })""")


def marks(page):
    """data-mark of each block now shown (None = a new element)."""
    return page.evaluate("""() => [...document.querySelectorAll('.output-container .formula-block')]
        .map(b => b.dataset.mark === undefined ? null : Number(b.dataset.mark))""")


def shown(page):
    """What the result shows: per block the TeX of each typeset formula,
    the text lines and the number of pictures."""
    return page.evaluate("""() => [...document.querySelectorAll('.output-container .formula-block')].map(b => ({
        tex: MathJax.startup.document.getMathItemsWithin(b).map(m => m.math),
        raw: b.querySelectorAll('mjx-container').length,
        text: [...b.querySelectorAll('.engi-text, .error-text, p')].map(e => e.textContent.trim()),
        img: b.querySelectorAll('img').length}))""")


def fresh(make_page, lines):
    """The same calculation on a freshly loaded page (full typesetting)."""
    page = make_page()
    recalc(page, ["x = 1"])                  # a first result: the full way
    page.fill("#code-textarea", "\n".join(lines))
    page.evaluate("document.querySelector('.output-container').innerHTML = ''")
    recalc(page, lines)
    return shown(page)


class TestOnlyChangedBlocks:
    def test_change_in_the_last_line_keeps_all_others(self, make_page):
        page = make_page()
        recalc(page, LINES)
        mark_blocks(page)
        recalc(page, LINES[:-1] + ["e = sqrt(d)*2"])
        assert marks(page) == [0, 1, 2, 3, 4, None]
        assert all(block["raw"] == len(block["tex"]) for block in shown(page))   # all typeset

    def test_a_changed_value_changes_the_lines_that_use_it(self, make_page):
        page = make_page()
        recalc(page, LINES)
        mark_blocks(page)
        recalc(page, ["a = 2'm", "b = 4'm"] + LINES[2:])
        assert marks(page) == [0, None, None, 3, None, None]  # c, d, e use b; the text stays

    def test_text_between_changed_lines_stays(self, make_page):
        page = make_page()
        recalc(page, LINES)
        mark_blocks(page)
        recalc(page, LINES[:2] + ["c = a*b*2"] + LINES[3:])
        assert marks(page) == [0, 1, None, 3, None, None]

    def test_line_inserted_in_the_middle(self, make_page):
        page = make_page()
        recalc(page, LINES)
        mark_blocks(page)
        recalc(page, LINES[:3] + ["z = 5"] + LINES[3:])
        assert marks(page) == [0, 1, 2, None, 3, 4, 5]

    def test_blocks_below_an_inserted_line_keep_their_formula_and_get_new_numbers(self, make_page):
        # data-lines (the document view's map) moves, the comparison ignores it
        page = make_page()
        recalc(page, LINES)
        mark_blocks(page)
        recalc(page, ["z = 5"] + LINES)
        assert marks(page) == [None, 0, 1, 2, 3, 4, 5]
        assert page.evaluate("""() => [...document.querySelectorAll('.output-container .formula-block')]
            .map(b => b.dataset.lines)""") == [f"{i}-{i}" for i in range(1, 8)]

    def test_line_deleted_in_the_middle(self, make_page):
        page = make_page()
        recalc(page, LINES)
        mark_blocks(page)
        recalc(page, LINES[:3] + LINES[4:])
        assert marks(page) == [0, 1, 2, 4, 5]

    def test_nothing_changed_nothing_replaced(self, make_page):
        page = make_page()
        recalc(page, LINES)
        mark_blocks(page)
        recalc(page, LINES)
        assert marks(page) == [0, 1, 2, 3, 4, 5]

    def test_result_equals_a_fresh_page_after_many_edits(self, make_page):
        page = make_page()
        steps = [
            LINES,
            LINES[:2] + ["c = a/b"] + LINES[3:],
            ["x = 1"] + LINES,
            LINES[1:],
            LINES[1:] + ["f = e | mm", "g = unknown_function(2)*"],
            ["a = 2'm", "b = 3'm"],
            LINES + ["M = mat([[1, 2], [3, 4]])", "v = vec(1, 2)'kN"],
        ]
        for lines in steps:
            recalc(page, lines)
            assert shown(page) == fresh(make_page, lines), lines

    def test_errors_come_and_go(self, make_page):
        page = make_page()
        recalc(page, LINES)
        recalc(page, LINES[:2] + ["c = a*"] + LINES[3:])
        assert "Error in line 3" in page.inner_text(".output-container")
        recalc(page, LINES)
        assert "Error" not in page.inner_text(".output-container")
        assert shown(page) == fresh(make_page, LINES)

    def test_changed_plot_is_replaced(self, make_page):
        page = make_page()
        recalc(page, ["plot(x^2, x, 0, 1)", "a = 1"])
        mark_blocks(page)
        src = page.get_attribute(".output-container img", "src")
        recalc(page, ["plot(x^3, x, 0, 1)", "a = 1"])
        assert marks(page) == [None, 1]
        assert page.get_attribute(".output-container img", "src") != src

    def test_pictures_are_filled_in(self, make_page, tmp_path):
        page = make_page()
        page.set_input_files("#image-input", tiny_png(tmp_path))
        page.wait_for_function("document.getElementById('code-textarea').value.includes('picture(')")
        line = page.input_value("#code-textarea").strip()
        recalc(page, ["a = 1", line])
        mark_blocks(page)
        recalc(page, ["a = 2", line])
        assert marks(page) == [None, 1]
        assert page.get_attribute(".output-container img.engipad-picture", "src").startswith("data:image/png")

    def test_a_note_instead_of_results_falls_back_to_the_full_way(self, make_page):
        page = make_page()
        recalc(page, LINES)
        page.evaluate("showOutputNote('Example \\'x\\' not found.')")
        recalc(page, LINES)
        assert page.query_selector(".output-note") is None
        assert shown(page) == fresh(make_page, LINES)

    def test_scroll_position_stays(self, make_page):
        page = make_page(height=500)
        lines = [f"a_{i} = {i}'m" for i in range(60)]
        recalc(page, lines)
        # the MathJax fonts may still be loading: blocks get lower once they are there
        page.evaluate("document.fonts.ready.then(() => new Promise(r => requestAnimationFrame(r)))")
        page.evaluate("() => { const o = document.querySelector('.output-container'); o.scrollTop = o.scrollHeight; }")
        before = page.evaluate("document.querySelector('.output-container').scrollTop")
        assert before > 500
        recalc(page, lines[:-1] + ["a_59 = 60'm"])
        assert page.evaluate("document.querySelector('.output-container').scrollTop") == before

    def test_first_page_from_the_server_is_known_too(self, make_page, base_url):
        # a result that came with the page (Calculate = form post) is
        # compared like any other: the next live update keeps its blocks
        page = make_page()
        page.fill("#code-textarea", "\n".join(LINES))
        page.click('[data-icon="calc"]')
        page.wait_for_selector(".output-container mjx-container")
        page.wait_for_function("MathJax.startup.document.getMathItemsWithin(document.querySelector('.output-container')).length >= 5")
        mark_blocks(page)
        recalc(page, LINES[:-1] + ["e = d^2"])
        assert marks(page) == [0, 1, 2, 3, 4, None]


# ------------------------------------------------- live update without Enter

@pytest.fixture
def live_page(browser, base_url):
    """A page with the live update on; page.posts counts the calculations."""
    opened = []

    def make(live=True):
        context = browser.new_context(viewport={"width": 1400, "height": 800})
        context.add_init_script(EDITOR_OPEN)
        context.add_init_script(f"localStorage.setItem('engipad_live_update', '{1 if live else 0}')")
        page = context.new_page()
        page.errors = []
        page.posts = []
        page.on("pageerror", lambda e: page.errors.append(str(e)))
        page.on("request", lambda r: page.posts.append(r.url) if r.method == "POST" else None)
        page.goto(base_url, wait_until="domcontentloaded")
        page.wait_for_selector('[data-icon="calc"] svg')
        opened.append(context)
        return page
    yield make
    for context in opened:
        context.close()


def blocks(page):
    return page.evaluate("document.querySelectorAll('.output-container .formula-block').length")


def start(page, text):
    """Text in the editor, calculated once, no calculation pending."""
    page.fill("#code-textarea", text)
    page.evaluate("runLiveUpdate()")
    formulas = len([line for line in text.split("\n") if line.strip()])
    page.wait_for_function("n => MathJax.startup.document.getMathItemsWithin("
                           "document.querySelector('.output-container')).length === n", arg=formulas)
    page.wait_for_timeout(100)
    page.posts.clear()


def select(page, start_pos, end_pos):
    page.focus("#code-textarea")
    page.evaluate(f"() => {{ const t = document.getElementById('code-textarea'); t.setSelectionRange({start_pos}, {end_pos}); }}")


def wait_blocks(page, n):
    page.wait_for_function(f"document.querySelectorAll('.output-container .formula-block').length === {n}",
                           timeout=5000)


class TestLiveUpdateWithoutEnter:
    TEXT = "a = 1\nb = 2\nc = 3"

    def test_backspace_deletes_a_line(self, live_page):
        page = live_page()
        start(page, self.TEXT)
        select(page, 6, 12)                     # "b = 2\n"
        page.keyboard.press("Backspace")
        wait_blocks(page, 2)
        assert "b" not in page.evaluate("MathJax.startup.document.getMathItemsWithin(document.querySelector('.output-container')).map(m => m.math).join(' ')")

    def test_delete_key_deletes_a_line(self, live_page):
        page = live_page()
        start(page, self.TEXT)
        select(page, 5, 11)                     # "\nb = 2"
        page.keyboard.press("Delete")
        wait_blocks(page, 2)

    def test_joining_an_empty_line_away(self, live_page):
        page = live_page()
        start(page, "a = 1\n\nb = 2")
        select(page, 7, 7)                      # start of "b = 2"
        page.keyboard.press("Backspace")
        page.wait_for_timeout(800)
        assert len(page.posts) == 1             # calculated, although the result looks the same

    def test_cut_several_lines(self, live_page):
        page = live_page()
        start(page, self.TEXT)
        select(page, 0, 12)                     # "a = 1\nb = 2\n"
        page.keyboard.press("Control+X")
        wait_blocks(page, 1)

    def test_pasting_several_lines(self, live_page):
        page = live_page()
        start(page, self.TEXT)
        select(page, 17, 17)                    # the end
        page.keyboard.insert_text("\nd = 4\ne = 5")
        wait_blocks(page, 5)

    def test_held_backspace_over_several_lines_is_one_calculation(self, live_page):
        page = live_page()
        start(page, "a = 1\n\n\n\nb = 2")
        select(page, 9, 9)                      # start of "b = 2"
        for _ in range(3):
            page.keyboard.press("Backspace")
        page.wait_for_timeout(1000)
        assert len(page.posts) == 1
        assert page.input_value("#code-textarea") == "a = 1\nb = 2"

    def test_typing_inside_a_line_does_not_calculate(self, live_page):
        page = live_page()
        start(page, self.TEXT)
        select(page, 5, 5)                      # end of "a = 1"
        page.keyboard.type("0")
        page.keyboard.press("Backspace")
        page.keyboard.press("Backspace")
        page.wait_for_timeout(800)
        assert page.posts == []

    def test_enter_still_calculates_at_once(self, live_page):
        page = live_page()
        start(page, self.TEXT)
        select(page, 17, 17)
        page.keyboard.press("Enter")
        page.wait_for_timeout(300)               # less than the pause for deleting
        assert len(page.posts) == 1

    def test_nothing_with_the_live_update_off(self, live_page):
        page = live_page(live=False)
        page.fill("#code-textarea", self.TEXT)
        select(page, 6, 12)
        page.keyboard.press("Backspace")
        page.keyboard.insert_text("\nx = 1\ny = 2")
        page.wait_for_timeout(800)
        assert page.posts == []
