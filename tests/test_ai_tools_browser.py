"""AI assistant, step 3a, in the browser (Chromium): the AI reads and
changes the workbook through its three tools (static/ai_tools.js), all
changes of one answer are ONE undo step, the sheet shown does not change,
the chat reports what was done. The simulated provider plays a script of
tool calls (tests/ai_fake_provider.py). Skipped without playwright/Chromium.
"""
import json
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


@pytest.fixture
def connected(tmp_path, monkeypatch, fake):
    monkeypatch.setenv("ENGIPAD_CONFIG_DIR", str(tmp_path / "cfg"))
    ai_proxy.save_config({"format": "openai", "base_url": fake.base_url, "model": "fake-pro"}, KEY)
    fake.requests.clear()
    fake.script = []
    fake.require_signatures = False
    yield
    fake.script = []
    fake.require_signatures = False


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
def make_page(browser, local_url, connected):
    opened = []

    def make(workbook=None, editor="open", active=None):
        context = browser.new_context(viewport={"width": 1400, "height": 800})
        context.add_init_script(FIRST_LOAD % editor)
        page = context.new_page()
        page.errors = []
        page.on("pageerror", lambda e: page.errors.append(str(e)))
        page.goto(local_url, wait_until="domcontentloaded")
        page.wait_for_selector('[data-icon="calc"] svg')
        if workbook is not None:
            page.evaluate("([text, active]) => { EngiPadEditor.setWorkbook(text, active); EngiPadEditor.runLiveUpdate(); }",
                          [workbook, active or ""])
            page.wait_for_selector(".output-container .formula-block")
        page.wait_for_selector("#ai-hint:has-text('Connected')")
        opened.append(page)
        return page
    yield make
    for page in opened:
        assert not page.errors, page.errors
        page.context.close()


def ask(page, text="please"):
    page.fill("#ai-input", text)
    page.press("#ai-input", "Enter")
    page.wait_for_function("document.getElementById('ai-send-btn').textContent === 'Send' && "
                           "!document.querySelector('#ai-chat .is-streaming')", timeout=20000)


def sheets(page):
    return page.evaluate("EngiPadEditor.aiSheets()")


def code(page, name):
    return next(s["code"] for s in sheets(page) if s["name"] == name)


def tool_answers(fake):
    """The tool answers EngiPad sent back, in order."""
    last = [r for r in fake.requests if r["body"] and r["body"].get("messages")][-1]
    return [m["content"] for m in last["body"]["messages"] if m["role"] == "tool"]


def report(page):
    return page.evaluate("Array.from(document.querySelectorAll('#ai-chat .ai-report-item')).map(e => e.textContent)")


def call(tool, **arguments):
    return {"name": tool, "arguments": arguments}


WORKBOOK = "##Load\nF = 12'kN\nb = 40'mm\nh = 60'mm\n##Check\n\"Proof\"\nlimit = 235'MPa"


class TestTools:
    def test_offered_tools(self, make_page, fake):
        page = make_page()
        ask(page, "hello")
        names = [t["function"]["name"] for t in fake.requests[-1]["body"]["tools"]]
        assert names == ["read_workbook", "replace_lines", "create_sheet"]
        system = fake.requests[-1]["body"]["messages"][0]["content"]
        assert "read_workbook" in system and "language of the user's last message" in system

    def test_nothing_of_the_workbook_goes_out_unasked(self, make_page, fake):
        page = make_page(WORKBOOK)
        ask(page, "What is a unit?")
        body = json.dumps(fake.requests[-1]["body"]["messages"][1:])    # all but the reference
        assert "12'kN" not in body and "limit" not in body

    def test_read_workbook(self, make_page, fake):
        page = make_page(WORKBOOK, active="Check")
        fake.script = [{"text": "Let me look.", "tools": [call("read_workbook")]}, {"text": "F is 12 kN."}]
        ask(page)
        answer = tool_answers(fake)[0]
        assert answer.startswith('Sheet "Load", 3 lines\n1 | F = 12\'kN\n    \u2192 F = 12\\,\\mathrm{kN}')
        assert 'Sheet "Check" (the sheet the user looks at), 2 lines' in answer
        assert report(page) == ["Read the workbook (2 sheets)."]
        assert page.inner_text("#ai-chat .ai-msg-assistant") == "Let me look.\n\nF is 12 kN."

    def test_gemini_thought_signatures_go_back(self, make_page, fake):
        # Gemini 3 signs its tool calls and answers 400 when the signature
        # does not come back with them (found with the real Gemini)
        page = make_page(WORKBOOK)
        fake.require_signatures = True
        fake.script = [{"tools": [call("read_workbook")], "signature": "SIG-one=="},
                       {"tools": [call("replace_lines", sheet="Load", first=1, last=1, text="F = 13'kN"),
                                  call("read_workbook")], "signature": "SIG-two=="},
                       {"text": "Done."}]
        ask(page)
        assert page.locator("#ai-chat .ai-msg-error").count() == 0
        assert page.inner_text("#ai-chat .ai-msg-assistant") == "Done."
        sent = [m for m in fake.requests[-1]["body"]["messages"] if m.get("tool_calls")]
        assert [m["tool_calls"][0]["extra_content"] for m in sent] == [
            {"google": {"thought_signature": "SIG-one=="}}, {"google": {"thought_signature": "SIG-two=="}}]
        assert "extra_content" not in sent[1]["tool_calls"][1]          # only the first call carries one
        assert code(page, "Load").startswith("F = 13'kN")

    def test_replace_lines_on_another_sheet_keeps_the_view(self, make_page, fake):
        page = make_page(WORKBOOK, active="Load")
        fake.script = [{"tools": [call("replace_lines", sheet="Check", first=3, last=2,
                                       text="sigma = Load::F/(Load::b*Load::h) | MPa\nok = sigma <= limit")]},
                       {"text": "Done."}]
        ask(page)
        assert code(page, "Check") == "\"Proof\"\nlimit = 235'MPa\nsigma = Load::F/(Load::b*Load::h) | MPa\nok = sigma <= limit"
        assert page.evaluate("EngiPadEditor.activeSheetName()") == "Load"     # the view stays
        answer = tool_answers(fake)[0]
        assert 'Sheet "Check", 4 lines' in answer and "= 5\\,\\mathrm{MPa}" in answer and "true" in answer
        assert 'Sheet "Load"' not in answer
        assert report(page) == ["Sheet Check: 2 lines inserted at line 3."]

    def test_errors_go_back_to_the_ai(self, make_page, fake):
        page = make_page(WORKBOOK)
        fake.script = [{"tools": [call("replace_lines", sheet="Load", first=2, last=2, text="b = 40'mm +")]},
                       {"text": "Oops."}]
        ask(page)
        assert "ERROR: Error in line 2: b = 40'mm +" in tool_answers(fake)[0]

    @pytest.mark.parametrize("arguments, words", [
        ({"sheet": "Nope", "first": 1, "last": 1, "text": "x = 1"}, 'there is no sheet "Nope". Sheets: Load, Check'),
        ({"sheet": "Load", "first": 0, "last": 0, "text": "x = 1"}, 'has 3 lines; first must be 1..4'),
        ({"sheet": "Load", "first": 2, "last": 9, "text": "x = 1"}, 'has 3 lines'),
        ({"sheet": "Load", "first": 1, "last": 1, "text": "##Evil\nx = 1"}, 'must not start with "##"'),
        ({"sheet": "Load", "first": 1}, 'has 3 lines'),
    ])
    def test_wrong_calls_change_nothing(self, make_page, fake, arguments, words):
        page = make_page(WORKBOOK)
        fake.script = [{"tools": [{"name": "replace_lines", "arguments": arguments}]}, {"text": "Sorry."}]
        ask(page)
        answer = tool_answers(fake)[0]
        assert answer.startswith("Error: ") and words in answer
        assert code(page, "Load") == "F = 12'kN\nb = 40'mm\nh = 60'mm" and report(page) == []
        assert page.is_disabled("#undo-btn") or page.evaluate("EngiPadEditor.aiSheets().length") == 2

    def test_numbers_as_text_and_delete(self, make_page, fake):
        page = make_page(WORKBOOK)
        fake.script = [{"tools": [call("replace_lines", sheet="Load", first="2", last="3", text="")]}, {"text": "ok"}]
        ask(page)
        assert code(page, "Load") == "F = 12'kN"
        assert report(page) == ["Sheet Load: lines 2\u20133 deleted."]

    def test_unknown_tool_and_bad_json(self, make_page, fake):
        page = make_page(WORKBOOK)
        fake.script = [{"tools": [call("delete_sheet", name="Load")]}, {"text": "no"}]
        ask(page)
        assert tool_answers(fake) == ['Error: there is no tool "delete_sheet".']
        assert [s["name"] for s in sheets(page)] == ["Load", "Check"]

    def test_create_sheet(self, make_page, fake):
        page = make_page(WORKBOOK, active="Load")
        fake.script = [{"tools": [call("create_sheet", name="Beam", text="L = 2'm\nq = Load::F/L")]}, {"text": "ok"}]
        ask(page)
        assert [s["name"] for s in sheets(page)] == ["Load", "Check", "Beam"]
        assert page.evaluate("EngiPadEditor.activeSheetName()") == "Load"
        assert page.locator("#sheet-tabs .sheet-tab", has_text="Beam").count() == 1
        assert 'Sheet "Beam", 2 lines' in tool_answers(fake)[0] and "= 6000\\," in tool_answers(fake)[0]
        assert report(page) == ["New sheet Beam (2 lines)."]

    @pytest.mark.parametrize("name, words", [("Load", 'A sheet "Load" exists already.'),
                                             ("1x", 'is not valid'), ("a::b", 'is not valid')])
    def test_create_sheet_refused(self, make_page, fake, name, words):
        page = make_page(WORKBOOK)
        fake.script = [{"tools": [call("create_sheet", name=name, text="x = 1")]}, {"text": "no"}]
        ask(page)
        assert words in tool_answers(fake)[0] and len(sheets(page)) == 2

    def test_a_single_unnamed_sheet_is_S1(self, make_page, fake):
        page = make_page("a = 2")
        fake.script = [{"tools": [call("read_workbook")]},
                       {"tools": [call("create_sheet", name="More", text="b = S1::a*2")]}, {"text": "ok"}]
        ask(page)
        answers = tool_answers(fake)
        assert answers[0].startswith('Sheet "S1" (the sheet the user looks at), 1 line')
        assert "= 4" in answers[1]
        assert [s["name"] for s in sheets(page)] == ["S1", "More"]
        assert page.evaluate("Array.from(document.querySelectorAll('#sheet-tabs .sheet-tab')).map(t => t.textContent.replace('\u00d7', '').trim())") == ["S1", "More"]


class TestOneUndoStep:
    def test_all_changes_of_one_answer_go_back_with_one_undo(self, make_page, fake):
        page = make_page(WORKBOOK, active="Load")
        page.fill("#code-textarea", "F = 15'kN\nb = 40'mm\nh = 60'mm")       # the user's own step before
        page.wait_for_timeout(900)
        fake.script = [{"tools": [call("replace_lines", sheet="Load", first=1, last=1, text="F = 20'kN"),
                                  call("replace_lines", sheet="Check", first=2, last=2, text="limit = 355'MPa")]},
                       {"tools": [call("create_sheet", name="Extra", text="z = 1")]},
                       {"text": "Three changes."}]
        ask(page)
        assert code(page, "Load").startswith("F = 20'kN") and len(sheets(page)) == 3
        page.click("#undo-btn")
        page.wait_for_function("EngiPadEditor.aiSheets().length === 2")
        assert code(page, "Load") == "F = 15'kN\nb = 40'mm\nh = 60'mm"       # the user's step is still there
        assert code(page, "Check") == "\"Proof\"\nlimit = 235'MPa"
        page.click("#redo-btn")
        page.wait_for_function("EngiPadEditor.aiSheets().length === 3")
        assert code(page, "Check").endswith("limit = 355'MPa")

    def test_two_answers_are_two_steps(self, make_page, fake):
        page = make_page(WORKBOOK)
        fake.script = [{"tools": [call("replace_lines", sheet="Load", first=1, last=1, text="F = 1'kN")]},
                       {"text": "one"},
                       {"tools": [call("replace_lines", sheet="Load", first=1, last=1, text="F = 2'kN")]},
                       {"text": "two"}]
        ask(page, "first")
        ask(page, "second")
        page.click("#undo-btn")
        page.wait_for_function("EngiPadEditor.aiSheets()[0].code.startsWith(\"F = 1'kN\")")
        page.click("#undo-btn")
        page.wait_for_function("EngiPadEditor.aiSheets()[0].code.startsWith(\"F = 12'kN\")")


class TestShownToTheUser:
    def test_the_document_shows_the_change_of_the_sheet_shown(self, make_page, fake):
        page = make_page(WORKBOOK, editor="closed", active="Load")
        fake.script = [{"tools": [call("replace_lines", sheet="Load", first=4, last=3, text="A = b*h")]},
                       {"text": "ok"}]
        ask(page)
        page.wait_for_function("MathJax.startup.document.getMathItemsWithin(document.querySelector('.output-container'))"
                               ".some(m => m.math.includes('A = b'))", timeout=15000)

    def test_report_click_shows_the_line(self, make_page, fake):
        page = make_page(WORKBOOK, active="Load")
        fake.script = [{"tools": [call("replace_lines", sheet="Check", first=2, last=2, text="limit = 355'MPa")]},
                       {"text": "ok"}]
        ask(page)
        page.click("#ai-chat button.ai-report-item")
        page.wait_for_function("EngiPadEditor.activeSheetName() === 'Check'")
        assert page.evaluate("(() => { const t = document.getElementById('code-textarea');"
                             " return t.value.slice(0, t.selectionStart).split('\\n').length; })()") == 2

    def test_report_survives_the_reload_and_goes_along_in_words(self, make_page, fake):
        page = make_page(WORKBOOK)
        fake.script = [{"tools": [call("replace_lines", sheet="Load", first=1, last=1, text="F = 5'kN")]}, {}]
        ask(page)
        assert page.locator("#ai-chat .ai-msg-assistant").count() == 0       # no text, only the report
        page.reload(wait_until="domcontentloaded")
        page.wait_for_selector("#ai-chat .ai-report-item")
        assert report(page) == ["Sheet Load: line 1 replaced."]
        ask(page, "and now?")
        sent = fake.requests[-1]["body"]["messages"]
        assert sent[-2] == {"role": "assistant", "content": "[Done in the workbook: Sheet Load: line 1 replaced.]"}
        assert not any(m["role"] == "tool" for m in sent)                     # tool rounds are not kept

    def test_at_most_ten_tool_calls_per_message(self, make_page, fake):
        page = make_page(WORKBOOK)
        fake.script = [{"tools": [call("read_workbook")] * 4}] * 3
        ask(page)
        assert page.inner_text("#ai-chat .ai-msg-note") == "Stopped: more than 10 tool calls for one message."
        assert len([r for r in fake.requests if r["path"] == "/v1/chat/completions"]) == 3
