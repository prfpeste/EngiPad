"""Document view (static/docview.js, since 1.5.0): with the text editor folded
away one writes in the result. Click or arrow keys open a statement as a
text field; leaving a changed one calculates (also with "Live update" off,
which is the server's default used here); until the result is there the old
formula stays, faded. The field writes through into the editor's text.

Browser tests against the Flask app (server shell), skipped without
playwright/Chromium.
"""
import threading
import time

import pytest

playwright_sync = pytest.importorskip("playwright.sync_api")

from werkzeug.serving import make_server  # noqa: E402

from app import create_app  # noqa: E402

# Since 1.5.0 EngiPad starts with the text editor folded away (document
# view). These tests type into the editor: a browser that remembers nothing
# yet gets "editor open" (a choice made in the test is kept).
EDITOR_OPEN = ("try { if (localStorage.getItem('engipad_editor_panel') === null) "
               "localStorage.setItem('engipad_editor_panel', 'open'); } catch (e) {}")

SHEET = "\n".join([
    "'Given:'",                       # 1
    "a = 2'm ; b = 3'm",              # 2
    "",                               # 3
    "# a comment",                    # 4
    "c = a*b",                        # 5
    "Z = mat([[1, 2],",               # 6
    "         [3, 4]])",              # 7
    "d = det(Z)",                     # 8
])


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

    def make(code=SHEET, width=1400, height=900, delay=0.0):
        context = browser.new_context(viewport={"width": width, "height": height})
        context.add_init_script(EDITOR_OPEN)
        page = context.new_page()
        page.errors = []
        page.on("pageerror", lambda e: page.errors.append(str(e)))
        page.goto(base_url, wait_until="domcontentloaded")
        page.wait_for_selector('[data-icon="calc"] svg')
        if code:
            page.fill("#code-textarea", code)
            page.click('[data-icon="calc"]')               # the server's way: a new page
            page.wait_for_selector(".output-container mjx-container")
        if delay:                                          # live calculations take longer
            def slow(route):
                if route.request.method == "POST":
                    time.sleep(delay)
                route.continue_()
            page.route(base_url, slow)
        page.click("#panel-toggle-btn")                    # fold the editor away
        page.keyboard.press("Escape")
        opened.append((context, page))
        return page
    yield make
    for context, page in opened:
        assert not page.errors, page.errors
        context.close()


def field(page):
    return page.evaluate("""() => { const f = document.querySelector('.dv-field');
        return f && f.isConnected ? f.value : null; }""")


def text(page):
    return page.input_value("#code-textarea")


def block(page, first):
    return f'.output-container .formula-block[data-lines^="{first}-"]'


def shown_tex(page):
    return page.evaluate("""() => MathJax.startup.document.getMathItemsWithin(
        document.querySelector('.output-container')).map(m => m.math).join(' | ')""")


def wait_calculated(page, needle):
    page.wait_for_function("n => MathJax.startup.document.getMathItemsWithin("
                           "document.querySelector('.output-container')).some(m => m.math.includes(n))",
                           arg=needle, timeout=15000)


class TestOpenAndMove:
    def test_folding_the_editor_opens_its_line(self, make_page):
        page = make_page()
        page.click("#panel-toggle-btn")                    # editor back
        page.evaluate("() => document.getElementById('code-textarea').setSelectionRange(60, 60)")  # line 6
        page.click("#panel-toggle-btn")
        assert field(page) == "Z = mat([[1, 2],\n         [3, 4]])"

    def test_click_opens_the_statement_and_hides_its_formula(self, make_page):
        page = make_page()
        assert field(page) is None
        page.click(block(page, 5))
        assert field(page) == "c = a*b"
        assert not page.is_visible(block(page, 5))
        assert page.is_visible(block(page, 2))
        assert page.evaluate("document.activeElement.className") == "dv-field"

    def test_arrows_go_through_empty_lines_comments_and_a_matrix(self, make_page):
        page = make_page()
        page.click(block(page, 2))
        seen = []
        for _ in range(5):
            page.keyboard.press("ArrowDown")
            seen.append(field(page))
        assert seen == ["", "# a comment", "c = a*b", "Z = mat([[1, 2],\n         [3, 4]])",
                        "Z = mat([[1, 2],\n         [3, 4]])"]          # second: inside the matrix
        page.keyboard.press("ArrowDown")
        assert field(page) == "d = det(Z)"
        page.keyboard.press("ArrowUp")                     # from below: the matrix' last line
        assert page.evaluate("""() => { const f = document.querySelector('.dv-field');
            return f.value.slice(0, f.selectionStart).split('\\n').length; }""") == 2

    def test_escape_and_a_click_outside_close(self, make_page):
        page = make_page()
        page.click(block(page, 5))
        page.keyboard.press("Escape")
        assert field(page) is None
        page.click(block(page, 5))
        page.click(".app-footer")
        assert field(page) is None

    def test_comments_and_empty_lines_are_one_mark(self, make_page):
        page = make_page()
        # line 3 (empty, a spacer) and line 4 (comment) share the spacer's mark
        assert page.evaluate("document.querySelectorAll('.output-container .dv-mark').length") == 0
        assert page.evaluate("document.querySelectorAll('.output-container .dv-quiet').length") == 1
        page2 = make_page("x = 1\n# one\n# two\ny = 2")
        assert page2.evaluate("document.querySelectorAll('.output-container .dv-mark').length") == 1
        page2.click(".output-container .dv-mark")
        assert field(page2) == "# one"


class TestEditing:
    def test_leaving_a_changed_line_calculates_with_live_update_off(self, make_page):
        page = make_page()
        assert not page.is_checked("#live-update-toggle") if page.is_visible("#live-update-toggle") else True
        page.click(block(page, 5))
        page.keyboard.press("End")
        page.keyboard.type("*2")
        page.keyboard.press("ArrowDown")
        wait_calculated(page, "c = a \\cdot b \\cdot 2")
        assert text(page).split("\n")[4] == "c = a*b*2"

    def test_old_formula_stays_faded_until_the_result(self, make_page):
        page = make_page(delay=1.0)
        page.click(block(page, 5))
        page.keyboard.press("End")
        page.keyboard.type("*2")
        page.keyboard.press("Escape")
        assert page.evaluate(f"document.querySelector('{block(page, 5)}').classList.contains('dv-stale')")
        assert page.is_visible(block(page, 5))
        wait_calculated(page, "a \\cdot b \\cdot 2")
        assert not page.evaluate(f"document.querySelector('{block(page, 5)}').classList.contains('dv-stale')")

    def test_typing_on_in_the_next_line_while_it_calculates(self, make_page):
        page = make_page(delay=1.0)
        page.click(block(page, 5))
        page.keyboard.press("End")
        page.keyboard.type("*2")
        page.keyboard.press("ArrowDown")                   # into the matrix, calculation runs
        page.keyboard.press("Control+End")
        page.keyboard.type(" ")
        wait_calculated(page, "a \\cdot b \\cdot 2")
        assert field(page) == "Z = mat([[1, 2],\n         [3, 4]]) "      # still open, nothing lost
        assert page.evaluate("document.activeElement.className") == "dv-field"

    def test_enter_makes_a_new_line_below(self, make_page):
        page = make_page()
        page.click(block(page, 5))
        page.keyboard.press("End")
        page.keyboard.press("Enter")
        assert field(page) == ""
        page.keyboard.type("e = c + 1'm^2")
        page.keyboard.press("Escape")
        wait_calculated(page, "e = c + 1")
        assert text(page).split("\n")[4:6] == ["c = a*b", "e = c + 1'm^2"]
        assert page.evaluate(f"document.querySelector('{block(page, 9)}').textContent").strip()  # d moved down

    def test_enter_in_an_open_bracket_continues_the_statement(self, make_page):
        page = make_page()
        page.click(block(page, 8))
        page.evaluate("() => { const f = document.querySelector('.dv-field'); f.setSelectionRange(8, 8); }")
        page.keyboard.press("Enter")                       # after "d = det("
        assert field(page) == "d = det(\nZ)"

    def test_backspace_deletes_an_empty_line(self, make_page):
        page = make_page()
        page.click(block(page, 3))                         # the empty line
        assert field(page) == ""
        page.keyboard.press("Backspace")
        assert field(page) == "a = 2'm ; b = 3'm"
        assert text(page).split("\n")[1:3] == ["a = 2'm ; b = 3'm", "# a comment"]
        page.keyboard.press("Escape")
        page.wait_for_function("document.querySelectorAll('.output-container .formula-block[data-lines=\"3-3\"]').length === 0"
                               " || !document.querySelector('.output-container .formula-block[data-lines=\"3-3\"] > div[style]')")

    def test_insert_button_writes_into_the_field(self, make_page):
        page = make_page()
        page.click(block(page, 5))
        page.keyboard.press("End")
        page.click('.toolbar-main [data-icon="greek"]')
        page.click(".chip-grid >> text=β")
        assert field(page) == "c = a*bβ"
        assert "c = a*bβ" in text(page)

    def test_insert_with_nothing_open_adds_a_line_at_the_end(self, make_page):
        page = make_page()
        page.click('.toolbar-main [data-icon="greek"]')
        page.click(".chip-grid >> text=β")
        assert field(page) == "β"
        assert text(page).endswith("d = det(Z)\nβ")

    def test_undo_in_the_field(self, make_page):
        page = make_page()
        page.click(block(page, 5))
        page.keyboard.press("End")
        page.keyboard.type("*7")
        page.wait_for_timeout(900)                         # a typing pause: own undo step
        assert "c = a*b*7" in text(page)
        page.keyboard.press("Control+z")
        page.wait_for_function("document.querySelector('.dv-field') && document.querySelector('.dv-field').isConnected",
                               timeout=10000)
        assert field(page) == "c = a*b"
        assert "c = a*b*7" not in text(page)

    def test_empty_sheet_invites_to_write(self, make_page):
        page = make_page(code="")
        page.click(".output-container .dv-start")
        page.keyboard.type("x = 6*7")
        page.keyboard.press("Escape")
        wait_calculated(page, "42")
        assert text(page) == "x = 6*7"


class TestFirstStart:
    def test_a_new_user_writes_in_the_document_right_away(self, browser, base_url):
        context = browser.new_context(viewport={"width": 1400, "height": 900})   # remembers nothing
        try:
            page = context.new_page()
            page.goto(base_url, wait_until="domcontentloaded")
            page.wait_for_selector('[data-icon="calc"] svg')
            assert not page.is_visible("#code-textarea")
            page.click(".output-container .dv-start")
            page.keyboard.type("F = 2'kN")
            page.keyboard.press("Enter")
            page.keyboard.type("M = F*3'm")
            page.keyboard.press("Escape")
            wait_calculated(page, "M = F")
            assert text(page) == "F = 2'kN\nM = F*3'm"
        finally:
            context.close()


class TestWithTheEditor:
    def test_opening_the_editor_keeps_the_line(self, make_page):
        page = make_page()
        page.click(block(page, 8))
        page.click("#panel-toggle-btn")
        assert field(page) is None
        assert page.evaluate("""() => { const t = document.getElementById('code-textarea');
            return t.value.slice(0, t.selectionStart).split('\\n').length; }""") == 8

    def test_click_on_a_formula_puts_the_editor_cursor_there(self, make_page):
        page = make_page()
        page.click("#panel-toggle-btn")                    # editor open: result is output only
        page.click(block(page, 5))
        assert field(page) is None
        assert page.evaluate("""() => { const t = document.getElementById('code-textarea');
            return [document.activeElement.id, t.value.slice(t.selectionStart, t.selectionEnd)]; }""") == \
            ["code-textarea", "c = a*b"]

    def test_calculate_button_takes_what_was_typed(self, make_page):
        page = make_page()
        page.click(block(page, 5))
        page.keyboard.press("End")
        page.keyboard.type("*10")
        page.click('[data-icon="calc"]')                   # server: whole page anew
        page.wait_for_selector(".output-container mjx-container")
        assert "c = a*b*10" in text(page)
        wait_calculated(page, "a \\cdot b \\cdot 10")

    def test_switching_sheets(self, make_page):
        page = make_page(code="##S1\nx = 1\n##S2\ny = 2\nz = 3")
        page.click("#sheet-tabs >> text=S2")
        page.wait_for_function("document.querySelector('.output-container').textContent.includes('z')"
                               " || MathJax.startup.document.getMathItemsWithin(document.querySelector('.output-container')).some(m => m.math.includes('z'))")
        page.click(block(page, 2))
        assert field(page) == "z = 3"

    def test_print_shows_the_formula_not_the_field(self, make_page):
        page = make_page()
        page.click(block(page, 5))
        page.emulate_media(media="print")
        assert not page.is_visible(".dv-field")
        assert page.is_visible(block(page, 5))


# Found by the user on 22.12.2026 (exam, last solution sheet): a line typed
# there stood twice, formula and grey source, and the formula did not open.
class TestLinesAreNeverLost:
    @pytest.mark.parametrize("book", ["##S1\nx = 1\n##S2\ny = 2", "y = 2"])
    def test_typing_at_the_end_of_the_last_sheet(self, make_page, book):
        page = make_page(code=book)
        if "##" in book:
            page.click("#sheet-tabs >> text=S2")
            wait_calculated(page, "y")
        page.click(block(page, 1))
        page.keyboard.press("End")
        page.keyboard.press("Enter")                       # the sheet ends with an empty line
        page.keyboard.type("z = 3")
        page.keyboard.press("Enter")
        wait_calculated(page, "z")
        page.wait_for_timeout(300)
        assert page.locator(".dv-pending").count() == 0    # nothing twice
        assert page.locator(".output-container > .formula-block[data-lines]").count() >= 2
        page.click(block(page, 1))
        assert field(page) == "y = 2"
        page.click(block(page, 2))
        assert field(page) == "z = 3"

    def test_an_empty_first_line(self, make_page):
        page = make_page(code="\nx = 1\ny = 2")            # Calculate: the server's page
        assert text(page) == "\nx = 1\ny = 2"
        page.click(block(page, 3))
        assert field(page) == "y = 2"
        page.keyboard.press("End")
        page.keyboard.type("5")
        page.keyboard.press("Escape")
        wait_calculated(page, "25")
        assert page.locator(".dv-pending").count() == 0
        page.click(block(page, 2))
        assert field(page) == "x = 1"

    def test_redo_with_nothing_to_redo_keeps_the_field(self, make_page):
        page = make_page()
        page.click(block(page, 5))
        page.keyboard.press("Control+y")
        assert field(page) == "c = a*b"
        assert page.evaluate("document.activeElement.className") == "dv-field"
        page.keyboard.press("Escape")
        assert page.is_visible(block(page, 5))             # not hidden for good
