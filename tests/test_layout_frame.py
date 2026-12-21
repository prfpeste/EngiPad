"""Page frame since 1.5.0 (templates/base.html, static/main.css):

    header   across the whole width: panel button + input tools (left),
             help, print, export, info (right)
    columns  editor | result, without a header of their own
    footer   across the whole width: sheets (left), status line (right)

The panel button folds the text editor away (static/editor.js,
setEditorPanel); the choice is remembered in the browser. Browser tests
run against the Flask app and are skipped without playwright/Chromium,
like tests/test_editor_browser.py.
"""
import re
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
BASE = (ROOT / "templates" / "base.html").read_text(encoding="utf-8")
CSS = (ROOT / "static" / "main.css").read_text(encoding="utf-8")


# ---------------------------------------------------------------- static

class TestTemplate:
    def test_header_columns_footer_in_this_order(self):
        positions = [BASE.index(marker) for marker in (
            '<header class="app-header">', '<div class="app">',
            '<section class="col col-input">', '<section class="col col-result">',
            '<footer class="app-footer">')]
        assert positions == sorted(positions)

    def test_no_column_titles_any_more(self):
        assert "col-title" not in BASE and "col-header" not in BASE
        assert ">Input<" not in BASE and ">Result<" not in BASE

    def test_blocks_of_other_pages_are_all_still_there(self):
        # templates/index.html, web.html and exam/templates/exam_page.html
        # fill these blocks; a missing one would silently drop their content.
        for name in ("title", "head_extra", "panel_tool", "input_file_tools",
                     "insert_image_tool", "export_button", "built_with",
                     "result_tools_start", "result_tools_end", "result_status",
                     "above_result", "form_attributes", "sheet_bar_tools",
                     "footer_status", "shell_scripts", "body_end"):
            assert re.search(r"\{%%\s*block %s\s*%%\}" % name, BASE), name

    def test_tools_on_the_right_are_in_the_header(self):
        header = BASE[BASE.index('<header class="app-header">'):BASE.index("</header>")]
        end = header[header.index('class="toolbar toolbar-end"'):]
        for marker in ('id="help-btn"', 'data-icon="print"', "block export_button",
                       'data-icon="info"', "block result_tools_end"):
            assert marker in end, marker

    def test_sheets_and_status_are_in_the_footer(self):
        footer = BASE[BASE.index('<footer class="app-footer">'):BASE.index("</footer>")]
        for marker in ('id="sheet-bar"', 'id="new-sheet-btn"', 'id="sheet-tabs"',
                       'class="app-status"', "block footer_status"):
            assert marker in footer, marker

    def test_panel_button_is_the_first_button(self):
        main = BASE[BASE.index('class="toolbar toolbar-main"'):]
        first = re.search(r"<button[^>]*>", main).group(0)
        assert 'id="panel-toggle-btn"' in first and 'data-icon="panel_left"' in first
        assert "onclick" not in first                  # the handler is in editor.js

    def test_panel_icon_is_there_without_the_preview_class(self):
        svg = (ROOT / "static" / "icons" / "panel_left.svg").read_text(encoding="utf-8")
        assert svg.startswith("<svg") and "preview-icon" not in svg

    def test_panel_icon_is_70_percent_of_the_others(self):
        normal = re.search(r"\.tool-btn svg \{\s*width: (\d+)px;", CSS).group(1)
        small = re.search(r"\.tool-btn-panel svg \{\s*width: (\d+)px;", CSS).group(1)
        assert round(int(normal) * 0.7) == int(small)

    def test_version(self):
        assert "<dt>Version</dt><dd>2.0.0</dd>" in BASE

    def test_web_status_is_in_the_footer(self):
        from web import engipad_web
        page = engipad_web.render_page(None)
        footer = page[page.index('<footer class="app-footer">'):page.index("</footer>")]
        status = footer[footer.index('class="app-status"'):]
        assert 'id="web-status"' in status

    def test_header_and_footer_are_not_printed(self):
        printing = CSS[CSS.index("@media print"):]
        assert re.search(r"\.app-header,\s*\.app-footer \{\s*display: none !important;", printing)


# --------------------------------------------------------------- browser

playwright_sync = pytest.importorskip("playwright.sync_api")

from werkzeug.serving import make_server  # noqa: E402

from app import create_app  # noqa: E402

# Since 1.5.0 EngiPad starts with the text editor folded away (document
# view). These tests type into the editor: a browser that remembers nothing
# yet gets "editor open" (a choice made in the test is kept).
EDITOR_OPEN = ("try { if (localStorage.getItem('engipad_editor_panel') === null) "
               "localStorage.setItem('engipad_editor_panel', 'open'); } catch (e) {}")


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

    def make(width=1400, height=800, init_script=None, route=None, fresh=False):
        context = browser.new_context(viewport={"width": width, "height": height})
        if not fresh:                                  # fresh: a browser that remembers nothing
            context.add_init_script(EDITOR_OPEN)
        if init_script:
            context.add_init_script(init_script)
        page = context.new_page()
        if route:
            page.route(base_url, route)
        page.errors = []
        page.on("pageerror", lambda e: page.errors.append(str(e)))
        page.goto(base_url, wait_until="domcontentloaded")
        page.wait_for_selector('[data-icon="calc"] svg')
        opened.append((context, page))
        return page
    yield make
    for context, page in opened:
        assert not page.errors, page.errors
        context.close()


def box(page, selector):
    return page.evaluate("""s => { const r = document.querySelector(s).getBoundingClientRect();
        return {left: r.left, right: r.right, top: r.top, bottom: r.bottom, width: r.width}; }""", selector)


class TestFrameInTheBrowser:
    def test_header_and_footer_span_the_page_columns_between(self, make_page):
        page = make_page(width=1400)
        header, footer = box(page, ".app-header"), box(page, ".app-footer")
        editor, result = box(page, ".col-input"), box(page, ".col-result")
        assert header["left"] == 0 and header["width"] == 1400
        assert footer["left"] == 0 and footer["width"] == 1400
        assert footer["bottom"] == 800                       # at the bottom of the window
        for col in (editor, result):
            assert header["bottom"] <= col["top"] and col["bottom"] <= footer["top"]
        assert editor["right"] <= result["left"]             # side by side

    def test_right_tools_sit_at_the_right_end(self, make_page):
        page = make_page(width=1400)
        info = box(page, '.toolbar-end [data-icon="info"]')
        assert info["right"] > 1400 - 30
        assert box(page, "#help-btn")["left"] > box(page, '.toolbar-main [data-icon="settings"]')["right"]

    def test_everything_fits_at_900_px(self, make_page):
        page = make_page(width=900)
        assert page.evaluate("document.querySelector('[data-toolbar-more]').hidden")

    def test_panel_icon_is_smaller_but_the_button_is_not(self, make_page):
        page = make_page()
        panel, calc = box(page, "#panel-toggle-btn svg"), box(page, '[data-icon="calc"] svg')
        assert abs(panel["width"] - 0.7 * calc["width"]) < 1
        assert box(page, "#panel-toggle-btn")["width"] == box(page, '[data-icon="calc"]')["width"]

    def test_new_sheet_in_the_footer_works(self, make_page):
        page = make_page()
        page.click("#new-sheet-btn")
        page.wait_for_function("document.querySelectorAll('#sheet-tabs .sheet-tab').length >= 2")
        tab = box(page, "#sheet-tabs .sheet-tab")
        assert tab["top"] >= box(page, ".app-footer")["top"]

    def test_narrow_window_stacks_the_columns(self, make_page):
        page = make_page(width=500, height=800)
        editor, result = box(page, ".col-input"), box(page, ".col-result")
        assert editor["bottom"] <= result["top"]
        assert box(page, ".app-footer")["bottom"] == 800
        assert page.evaluate("document.documentElement.scrollWidth") <= 500

    def test_phone_puts_the_right_tools_in_a_second_row(self, make_page):
        # in one row, help/print/export/info covered the Calculate button
        page = make_page(width=420, height=800)
        calc, end = box(page, '[data-icon="calc"]'), box(page, ".toolbar-end")
        assert end["top"] >= calc["bottom"] - 1
        assert end["right"] <= 420
        page.fill("#code-textarea", "a = 2")
        page.click('[data-icon="calc"]')                     # not covered any more
        page.wait_for_selector(".output-container .formula-block")
        assert box(page, ".toolbar-main")["right"] <= 420

    @pytest.mark.parametrize("width, height", [(500, 700), (1000, 420)])
    def test_long_results_scroll_and_never_go_under_the_footer(self, make_page, width, height):
        # without min-height/overflow on .col the columns grew with their
        # content and showed through the footer (narrow, stacked columns)
        page = make_page(width=width, height=height)
        page.fill("#code-textarea", "\n".join(f"a_{i} = {i}'m" for i in range(40)))
        page.click('[data-icon="calc"]')
        page.wait_for_function("document.querySelectorAll('.output-container .formula-block').length >= 40")
        footer = box(page, ".app-footer")
        for col in (".col-input", ".col-result"):
            assert box(page, col)["bottom"] <= footer["top"] + 0.5, col
        assert page.evaluate("""() => { const o = document.querySelector('.output-container');
            return o.scrollHeight > o.clientHeight; }""")              # scrolls itself
        assert footer["bottom"] == height

    def test_print_shows_neither_header_nor_footer(self, make_page):
        page = make_page()
        page.emulate_media(media="print")
        assert not page.is_visible(".app-header")
        assert not page.is_visible(".app-footer")
        assert page.is_visible(".output-container")


def editor_open(page):
    return page.evaluate("document.documentElement.getAttribute('data-editor') !== 'closed'")


class TestEditorPanel:
    def test_first_start_shows_the_document(self, make_page):
        # since 1.5.0: without a remembered choice the editor is folded away
        page = make_page(fresh=True)
        assert not editor_open(page) and not page.is_visible("#code-textarea")
        assert page.get_attribute("#panel-toggle-btn", "aria-expanded") == "false"
        assert page.is_visible(".output-container .dv-start")            # "Click here to start writing."

    def test_the_editor_does_not_flash_up_while_loading(self, make_page):
        # the state is set right behind the button, before the columns exist
        watch = '''new MutationObserver((m, o) => { if (document.querySelector('.col-input')) {
            window.__editorStateAtColumns = document.documentElement.getAttribute('data-editor'); o.disconnect(); } })
            .observe(document, {childList: true, subtree: true});'''
        page = make_page(fresh=True, init_script=watch)
        assert page.evaluate("window.__editorStateAtColumns") == "closed"

    def test_starts_open_when_the_browser_remembers_open(self, make_page):
        page = make_page()                                 # EDITOR_OPEN: remembered "open"
        assert editor_open(page) and page.is_visible("#code-textarea")
        assert page.get_attribute("#panel-toggle-btn", "aria-expanded") == "true"

    def test_folds_the_editor_away_and_the_result_takes_the_width(self, make_page):
        page = make_page(width=1400)
        page.click("#panel-toggle-btn")
        assert not editor_open(page)
        assert not page.is_visible(".col-input")
        result = box(page, ".col-result")
        assert result["left"] < 20 and result["right"] > 1400 - 20
        assert page.get_attribute("#panel-toggle-btn", "aria-expanded") == "false"
        assert "Show" in page.get_attribute("#panel-toggle-btn", "title")

    def test_opens_again_with_the_text_and_the_cursor_in_the_editor(self, make_page):
        page = make_page()
        page.fill("#code-textarea", "a = 1")
        page.click("#panel-toggle-btn")
        page.click("#panel-toggle-btn")
        assert editor_open(page) and page.is_visible("#code-textarea")
        assert page.input_value("#code-textarea") == "a = 1"
        assert page.evaluate("document.activeElement.id") == "code-textarea"

    def test_choice_is_remembered(self, make_page):
        page = make_page()
        page.click("#panel-toggle-btn")
        page.reload(wait_until="domcontentloaded")
        page.wait_for_selector('[data-icon="calc"] svg')
        assert not editor_open(page)
        page.click("#panel-toggle-btn")
        page.reload(wait_until="domcontentloaded")
        page.wait_for_selector('[data-icon="calc"] svg')
        assert editor_open(page)

    def test_calculate_works_with_the_editor_folded_away(self, make_page):
        page = make_page()
        page.fill("#code-textarea", "a = 6*7")
        page.click("#panel-toggle-btn")
        page.click('[data-icon="calc"]')
        page.wait_for_function("document.querySelector('.output-container').textContent.includes('42')")
        assert not editor_open(page)                     # still folded after the reload

    def test_inserting_with_the_editor_folded_away_goes_into_the_document(self, make_page):
        # since the document view (static/docview.js): the editor stays folded
        # away; folding opened the editor's line in the document, the snippet
        # goes there, at the cursor
        page = make_page()
        page.fill("#code-textarea", "a = b")
        page.click("#panel-toggle-btn")
        page.wait_for_function("document.querySelector('.dv-field') && document.querySelector('.dv-field').isConnected")
        page.click('.toolbar-main [data-icon="greek"]')
        page.click(".chip-grid >> text=β")
        assert not editor_open(page)
        assert page.input_value("#code-textarea") == "a = bβ"
        assert page.evaluate("document.querySelector('.dv-field').value") == "a = bβ"

    def test_narrow_window_shows_the_result_in_the_whole_height(self, make_page):
        page = make_page(width=500, height=800)
        page.click("#panel-toggle-btn")
        result, header, footer = box(page, ".col-result"), box(page, ".app-header"), box(page, ".app-footer")
        assert result["top"] - header["bottom"] < 20
        assert footer["top"] - result["bottom"] < 20

    def test_page_without_the_button_always_shows_the_editor(self, make_page):
        # the exam leaves the button out; a "closed" remembered by the
        # normal EngiPad on the same address must not hide its editor
        def without_button(route):
            html = route.fetch().text()
            html = re.sub(r'<button[^>]*id="panel-toggle-btn"[^>]*></button>', "", html)
            route.fulfill(body=html, content_type="text/html")
        page = make_page(init_script="localStorage.setItem('engipad_editor_panel', 'closed')",
                         route=without_button)
        assert page.query_selector("#panel-toggle-btn") is None
        assert editor_open(page) and page.is_visible("#code-textarea")
