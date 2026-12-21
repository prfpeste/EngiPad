"""AI assistant, step 3b, in the browser (Chromium): the marks of a
proposal (static/ai_marks.js). The base of each sheet is kept before the
AI's first change; the marks always come from a line diff base <-> text
now: yellow formulas and line numbers, deleted lines struck through, a dot
on the tab, the bar with "Accept". Simulated provider with a script
(tests/ai_fake_provider.py). Skipped without playwright/Chromium.
"""
import threading

import pytest

playwright_sync = pytest.importorskip("playwright.sync_api")

from werkzeug.serving import make_server  # noqa: E402

import ai_proxy  # noqa: E402
import app as app_module  # noqa: E402
from ai_fake_provider import KEY, FakeProvider  # noqa: E402

FIRST_LOAD = ("try { if (!sessionStorage.getItem('t')) { sessionStorage.setItem('t', '1'); "
              "localStorage.setItem('engipad_ai_enabled', '1'); localStorage.setItem('engipad_ai_panel', 'open'); "
              "localStorage.setItem('engipad_editor_panel', '%s'); } } catch (e) {}")
WORKBOOK = "##Beam\n\"Beam\"\nF = 12'kN ; L = 3'm\nb = 80'mm ; h = 160'mm\nW = b*h^2/6 | cm^3\nold = 1\n##Other\nx = 1"


@pytest.fixture(scope="module")
def fake():
    provider = FakeProvider()
    yield provider
    provider.close()


@pytest.fixture(scope="module")
def local_url():
    app_module.app.config["ENGIPAD_LOCAL"] = True
    server = make_server("127.0.0.1", 0, app_module.app, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/"
    server.shutdown()
    app_module.app.config["ENGIPAD_LOCAL"] = False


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
def make_page(browser, local_url, fake, tmp_path, monkeypatch):
    monkeypatch.setenv("ENGIPAD_CONFIG_DIR", str(tmp_path / "cfg"))
    ai_proxy.save_config({"format": "openai", "base_url": fake.base_url, "model": "fake-pro"}, KEY)
    fake.script = []
    opened = []

    def make(editor="closed", workbook=WORKBOOK, wait=True):
        context = browser.new_context(viewport={"width": 1400, "height": 800})
        context.add_init_script(FIRST_LOAD % editor)
        page = context.new_page()
        page.errors = []
        page.on("pageerror", lambda e: page.errors.append(str(e)))
        page.goto(local_url, wait_until="domcontentloaded")
        page.wait_for_selector("#ai-hint:has-text('Connected')")
        page.evaluate("t => { EngiPadEditor.setWorkbook(t, 'Beam'); EngiPadEditor.runLiveUpdate(); }", workbook)
        if wait:
            page.wait_for_selector(".output-container .formula-block")
        opened.append(page)
        return page
    yield make
    fake.script = []
    for page in opened:
        assert not page.errors, page.errors
        page.context.close()


def call(tool, **arguments):
    return {"name": tool, "arguments": arguments}


PROPOSAL = [
    {"tools": [call("replace_lines", sheet="Beam", first=3, last=3, text="b = 100'mm ; h = 200'mm")]},
    {"tools": [call("replace_lines", sheet="Beam", first=5, last=5, text="M_b = F*L/4 | kNm\nσ_b = M_b/W | MPa")]},
    {"tools": [call("create_sheet", name="Check", text="ok = Beam::σ_b <= 160'MPa")]},
    {"text": "Stronger beam."},
]


def ask(page, fake, script=PROPOSAL):
    fake.script = list(script)
    page.fill("#ai-input", "please")
    page.press("#ai-input", "Enter")
    page.wait_for_function("document.getElementById('ai-send-btn').textContent === 'Send' && "
                           "!document.querySelector('#ai-chat .is-streaming')", timeout=20000)


def settle(page, done):
    page.wait_for_function(done, timeout=15000)


def yellow(page):
    """data-lines of the yellow formula blocks."""
    return page.evaluate("Array.from(document.querySelectorAll('.output-container .formula-block.ai-changed'))"
                         ".map(b => b.dataset.lines)")


def struck(page):
    return page.evaluate("Array.from(document.querySelectorAll('.output-container .ai-deleted')).map(e => e.textContent)")


def dots(page):
    return page.evaluate("Array.from(document.querySelectorAll('#sheet-tabs .sheet-tab.has-ai-proposal'))"
                         ".map(t => t.firstChild.textContent)")


MARKED = "document.querySelectorAll('.output-container .ai-deleted').length === 2"


class TestDiff:
    @pytest.mark.parametrize("base, now, changed, deleted", [
        ("a\nb\nc", "a\nb\nc", [], []),
        ("a\nb\nc", "a\nx\nb\nc", [1], []),
        ("a\nb\nc", "a\nc", [], [{"at": 1, "lines": ["b"]}]),
        ("a\nb\nc", "a\nB\nc", [1], [{"at": 1, "lines": ["b"]}]),
        ("a\nb", "a\nb\nc\nd", [2, 3], []),
        ("a\nb\nc", "a", [], [{"at": 1, "lines": ["b", "c"]}]),
        ("x", "y\nx\nz", [0, 2], []),
        ("a\nb\nc\nd", "d\na\nb", [0], [{"at": 3, "lines": ["c", "d"]}]),
    ])
    def test_line_diff(self, make_page, base, now, changed, deleted):
        page = make_page()
        assert page.evaluate("([a, b]) => EngiPadAIMarks.diff(a, b)", [base, now]) == \
            {"changed": changed, "deleted": deleted}


class TestMarks:
    def test_document_editor_tabs_and_bar(self, make_page, fake):
        page = make_page()
        ask(page, fake)
        settle(page, MARKED)
        assert yellow(page) == ["3-3", "5-5", "6-6"]
        assert struck(page) == ["b = 80'mm ; h = 160'mm", "old = 1"]
        assert dots(page) == ["Beam", "Check"]
        assert page.inner_text("#ai-proposal-bar") .startswith("Changes by the AI in 2 sheets are marked.")
        # the struck lines are only marks, never part of the text
        assert "old = 1" not in page.evaluate("EngiPadEditor.aiSheets()[0].code")
        page.click("#panel-toggle-btn")                                       # the text editor
        settle(page, "document.querySelectorAll('#line-numbers span.ai-changed').length === 3")
        gutter = page.evaluate("""Array.from(document.querySelectorAll('#line-numbers span'))
            .map(s => s.className)""")
        assert gutter == ["", "", "ai-changed ai-deleted-before", "", "ai-changed ai-deleted-before", "ai-changed"]
        assert page.evaluate("document.getElementById('line-numbers').textContent") == "1\n2\n3\n4\n5\n6"

    def test_accept_removes_every_mark(self, make_page, fake):
        page = make_page()
        ask(page, fake)
        settle(page, MARKED)
        page.click("#ai-accept-btn")
        settle(page, "!document.querySelector('.ai-changed, .ai-extra')")
        assert dots(page) == [] and not page.is_visible("#ai-proposal-bar")
        assert page.evaluate("sessionStorage.getItem('engipad_ai_proposal')") is None
        assert page.evaluate("EngiPadEditor.aiSheets().map(s => s.name)") == ["Beam", "Other", "Check"]

    def test_undo_takes_the_proposal_back_redo_brings_the_marks(self, make_page, fake):
        page = make_page()
        ask(page, fake)
        settle(page, MARKED)
        page.click("#undo-btn")
        settle(page, "!document.querySelector('.ai-changed, .ai-extra') && "
                     "document.getElementById('ai-proposal-bar').hidden")
        assert dots(page) == []
        page.click("#redo-btn")
        settle(page, MARKED)
        assert dots(page) == ["Beam", "Check"]

    def test_marks_follow_the_users_own_changes(self, make_page, fake):
        page = make_page(editor="open")
        ask(page, fake)
        settle(page, "document.querySelectorAll('#line-numbers span.ai-changed').length === 3")
        text = page.input_value("#code-textarea").replace("b = 100'mm ; h = 200'mm", "b = 80'mm ; h = 160'mm")
        page.fill("#code-textarea", text)                                    # the user takes one change back
        settle(page, "document.querySelectorAll('#line-numbers span.ai-changed').length === 2")
        assert page.evaluate("EngiPadAIMarks.marksOf('Beam').deleted") == [{"at": 4, "lines": ["old = 1"]}]

    def test_a_second_answer_keeps_the_first_base(self, make_page, fake):
        page = make_page()
        ask(page, fake, PROPOSAL[:1] + [{"text": "one"}])
        ask(page, fake, [{"tools": [call("replace_lines", sheet="Beam", first=2, last=2, text="F = 15'kN ; L = 3'm")]},
                         {"text": "two"}])
        settle(page, "document.querySelectorAll('.output-container .formula-block.ai-changed').length === 2")
        assert struck(page) == ["F = 12'kN ; L = 3'm\nb = 80'mm ; h = 160'mm"]

    def test_empty_or_new_sheets_get_only_the_dot(self, make_page, fake):
        page = make_page(workbook="##Beam\n\n##Other\nx = 1", wait=False)
        ask(page, fake, [{"tools": [call("replace_lines", sheet="Beam", first=1, last=1, text="a = 1\nb = 2")]},
                         {"tools": [call("create_sheet", name="New", text="c = 3")]}, {"text": "ok"}])
        settle(page, "document.querySelectorAll('#sheet-tabs .has-ai-proposal').length === 2")
        assert dots(page) == ["Beam", "New"]
        assert yellow(page) == [] and struck(page) == []

    def test_the_proposal_survives_calculate(self, make_page, fake):
        page = make_page(editor="open")
        ask(page, fake)
        settle(page, MARKED)
        page.click('[data-icon="calc"]')                                     # the server reloads the page
        page.wait_for_selector("#ai-proposal-bar:not([hidden])")
        settle(page, MARKED)
        assert dots(page) == ["Beam", "Check"]

    def test_opening_another_workbook_ends_the_proposal(self, make_page, fake):
        page = make_page()
        ask(page, fake)
        settle(page, MARKED)
        page.evaluate("EngiPadEditor.setWorkbook(\"##Beam\\nq = 1\", 'Beam'); EngiPadEditor.runLiveUpdate();")
        settle(page, "!document.querySelector('.ai-changed, .ai-extra')")
        assert page.evaluate("EngiPadAIMarks.pending()") == []
        assert page.evaluate("sessionStorage.getItem('engipad_ai_proposal')") is None

    def test_never_printed(self, make_page, fake):
        page = make_page()
        ask(page, fake)
        settle(page, MARKED)
        page.emulate_media(media="print")
        assert not page.is_visible(".output-container .ai-deleted")
        assert not page.is_visible("#ai-proposal-bar")
        assert page.evaluate("getComputedStyle(document.querySelector('.formula-block.ai-changed'))"
                             ".backgroundColor") == "rgba(0, 0, 0, 0)"

    def test_marks_do_not_force_a_full_new_typeset(self, make_page, fake):
        # the block comparison of editor.js skips the struck lines
        page = make_page()
        ask(page, fake)
        settle(page, MARKED)
        page.evaluate("document.querySelector('.output-container .formula-block[data-lines=\"2-2\"]').__keep = 1")
        page.evaluate("EngiPadEditor.runLiveUpdate()")
        page.wait_for_timeout(1500)
        assert page.evaluate("!!document.querySelector('.output-container .formula-block[data-lines=\"2-2\"]').__keep")
