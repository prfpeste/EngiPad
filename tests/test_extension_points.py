"""Extension points for other pages built on EngiPad (27.11.2026, first
used by the exam version in exam/). Without them being used, nothing
changes -- the pages of the server and web version stay identical (see
test_web_render.py and the checks below).

1. templates/base.html: blocks with today's content as default
   (title, input_file_tools, insert_image_tool, sheet_bar_tools,
   result_tools_start) and empty ones (head_extra, above_result,
   body_end); a block may call the macro render_blocks().
2. static/editor.js: window.ENGIPAD_EDITOR_OPTIONS (fixedSheets,
   localBackup), EngiPadEditor.getSheets/setWorkbook/activeSheetName,
   event "engipad:sheet-shown".
3. core/engine.py / core/workbook.py: optional line_handlers for
   additional kinds of statements.
"""
import threading
from pathlib import Path

import pytest

from core import request_options as options
from core.engine import evaluate_code
from core.workbook import Sheet, Workbook, evaluate_workbook

# Since 1.5.0 EngiPad starts with the text editor folded away (document
# view). These tests type into the editor: a browser that remembers nothing
# yet gets "editor open" (a choice made in the test is kept).
EDITOR_OPEN = ("try { if (localStorage.getItem('engipad_editor_panel') === null) "
               "localStorage.setItem('engipad_editor_panel', 'open'); } catch (e) {}")

ROOT = Path(__file__).resolve().parent.parent
BASE = (ROOT / "templates" / "base.html").read_text(encoding="utf-8")


# --- 1. template blocks ---------------------------------------------------------

DEFAULT_BLOCKS = {
    "title": ["<title>EngiPad</title>"],
    "input_file_tools": ['id="file-input"', 'id="new-calc-btn"', 'data-icon="open"', 'data-icon="save"'],
    "insert_image_tool": ['id="image-input"', 'id="image-btn"'],
    "sheet_bar_tools": ['id="new-sheet-btn"'],
    "result_tools_start": ['id="help-btn"', 'data-icon="print"'],
}
EMPTY_BLOCKS = ["head_extra", "above_result", "body_end"]


@pytest.fixture(scope="module")
def app():
    from app import create_app

    return create_app()


def context():
    return options.page_context(None, None, default_timeout=10, local_mode=False, live_default=True)


def render(app, child):
    with app.test_request_context("/"):
        return app.jinja_env.from_string('{% extends "base.html" %}' + child).render(**context())


def test_every_block_exists_once():
    for name in list(DEFAULT_BLOCKS) + EMPTY_BLOCKS:
        assert BASE.count("{% block " + name + " %}") == 1, name


def test_defaults_are_todays_content(app):
    page = render(app, "")
    for marks in DEFAULT_BLOCKS.values():
        for mark in marks:
            assert mark in page, mark


@pytest.mark.parametrize("name", list(DEFAULT_BLOCKS))
def test_a_default_block_can_be_replaced(app, name):
    page = render(app, "{% block " + name + " %}<b id='replaced-" + name + "'></b>{% endblock %}")
    assert f"id='replaced-{name}'" in page
    for mark in DEFAULT_BLOCKS[name]:
        assert mark not in page, mark
    # everything else stays
    for other, marks in DEFAULT_BLOCKS.items():
        if other != name:
            assert all(mark in page for mark in marks), other


def test_empty_blocks_are_placed_where_they_belong(app):
    page = render(app, "{% block head_extra %}<meta name='x-head'>{% endblock %}"
                       "{% block above_result %}<div id='x-above'></div>{% endblock %}"
                       "{% block body_end %}<div id='x-end'></div>{% endblock %}")
    assert page.index("<meta name='x-head'>") < page.index("</head>")
    assert page.index('class="col col-result"') < page.index("id='x-above'") < page.index('class="output-wrap"')
    assert page.index("editor.js") < page.index("id='x-end'") < page.index("</body>")


def test_a_block_can_use_render_blocks(app):
    child = ("{% block above_result %}<div id='x-panel'>"
             "{{ render_blocks([[{'type': 'latex', 'content': 'a = 1'}], [{'type': 'spacer'}]]) }}"
             "</div>{% endblock %}")
    page = render(app, child)
    panel = page[page.index("id='x-panel'"):page.index("</div>", page.index("$$ a = 1 $$")) + 6]
    assert "formula-block" in panel and "$$ a = 1 $$" in panel


def test_render_blocks_escapes_in_a_block_too(app):
    child = "{% block above_result %}{{ render_blocks([[{'type': 'latex', 'content': '<img src=x>'}]]) }}{% endblock %}"
    page = render(app, child)
    assert "<img src=x>" not in page and "&lt;img src=x&gt;" in page


# --- 3. line_handlers ---------------------------------------------------------------

def box(line, line_no, ctx):
    return {"type": "latex", "content": f"BOX[{line}|{line_no}]"}


def contents(results):
    return [item.get("content", item["type"]) for block in results for item in block]


def test_without_handlers_the_name_is_an_unknown_function():
    out = contents(evaluate_code("a = 2\nbox(a)\n"))
    assert "BOX" not in out[-1]


def test_a_handler_gets_the_statement_and_its_line():
    out = contents(evaluate_code("a = 2\n\nbox(a, \"text; with, signs\")\nb = 3\n", line_handlers={"box": box}))
    assert 'BOX[box(a, "text; with, signs")|3]' in out
    assert out[-1] == "b = 3"


def test_a_handler_may_return_several_items_and_sees_the_variables():
    def show(line, line_no, ctx):
        return [{"type": "latex", "content": "first"}, {"type": "x-custom", "value": str(ctx.var_ns["a"])}]

    results = evaluate_code("a = 5\nshow()\n", line_handlers={"show": show})
    assert results[-1][0]["content"] == "first"
    assert results[-1][1] == {"type": "x-custom", "value": "5.00000000000000"}


def test_errors_of_a_handler_are_normal_error_lines():
    def broken(line, line_no, ctx):
        raise ValueError("no good")

    out = contents(evaluate_code("x = 1\nbroken(1)\ny = 2\n", line_handlers={"broken": broken}))
    assert "Error in line 2: broken(1) -- no good" in out[1] and out[2] == "y = 2"


def test_plot_and_picture_cannot_be_replaced():
    out = evaluate_code('plot(x, x, 0, 1)\npicture("bild")\n',
                        line_handlers={"plot": box, "picture": box})
    assert [block[0]["type"] for block in out] == ["plot", "image"]


def test_only_whole_statements_are_handled():
    out = contents(evaluate_code("a = box(1)\nbox(1) + 2\n", line_handlers={"box": box}))
    assert not any("BOX" in c for c in out)


def test_handlers_in_a_workbook_and_references_still_work():
    text = "##A1\nF = 10'kN\nbox(F)\n##L1\nG = A1::F * 2 | kN\n"
    outcome = evaluate_workbook(text, active="L1", all_sheets=True, line_handlers={"box": box})
    sheets = dict(outcome["all"])
    assert "BOX[box(F)|2]" in contents(sheets["A1"])
    assert contents(sheets["L1"])[-1].endswith(r"= 20\,\engiunit{\mathrm{kN}}")
    book = Workbook([Sheet("A1", "box(1)")], 1e-4, line_handlers={"box": box})
    assert contents(book.evaluate("A1")) == ["BOX[box(1)|1]"]


EXAMPLES = [
    "a = 3\nb = 4\nc = sqrt(a^2 + b^2)",
    "F = 10'kN ; L = 2'm\nM = F*L | kNm\nσ = 180'MPa ; σ_zul = 235'MPa\nσ <= σ_zul | MPa",
    "'Text < > & # % _ ^'\n\"Fett\"\n# comment\nx = 5'm + 3'kg",
    "f(x) = x^2 + 1\ny = f(2)\nplot(f(x), x, 0, 2)",
    "C =: mat([\n  [1, 2],\n  [3, 4]])\nsol = solve(Eq(x^2 - 4, 0), x)\nsol[1]",
    "u(r) = u_max*(1 - r^2/R^2)\nR = 10'mm ; u_max = 0.2'm/s ; η = 1.0e-3'Pa*s\nτ(r) = -η*diff(u(r), r)\nτ_w = τ(R) | Pa",
    "T = vec(20, 40, 60)'degC\nρ = vec(998, 992, 983)'kg/m^3\nρ_30 = interp(T, ρ, 30'degC)",
    "assume(T > 0)\nh_1(t) = K*(1 - exp(-t/T))\nintegrate(K - h_1(t), (t, 0, ∞))",
    'picture("x", width=50)\nroot(8, 3)\na = 40\'%',
]


@pytest.mark.parametrize("code", EXAMPLES)
def test_results_are_identical_with_and_without_handlers(code):
    plain = evaluate_code(code)
    assert evaluate_code(code, line_handlers=None) == plain
    assert evaluate_code(code, line_handlers={}) == plain
    assert evaluate_code(code, line_handlers={"box": box}) == plain


def test_example_file_identical_with_and_without_handlers():
    text = (ROOT / "static" / "examples" / "example_hex.txt").read_text(encoding="utf-8")
    plain = evaluate_workbook(text, all_sheets=True)
    assert evaluate_workbook(text, all_sheets=True, line_handlers={"box": box}) == plain


# --- 2. editor options, in a real browser ----------------------------------------

playwright_sync = pytest.importorskip("playwright.sync_api")

VARIANT = """{% extends "base.html" %}
{% block input_file_tools %}{% endblock %}
{% block insert_image_tool %}{% endblock %}
{% block sheet_bar_tools %}{% endblock %}
{% block shell_scripts %}<script>window.ENGIPAD_EDITOR_OPTIONS = {fixedSheets: true, localBackup: false};
window.EngiPadShell = {calculate: function () { return Promise.reject(new Error('none')); }};
window.shownSheets = [];
document.addEventListener('engipad:sheet-shown', function (e) { window.shownSheets.push(e.detail.name); });
</script>{% endblock %}"""


@pytest.fixture(scope="module")
def base_url():
    from flask import render_template_string
    from werkzeug.serving import make_server

    from app import create_app

    app = create_app()

    @app.route("/variant")
    def variant():
        return render_template_string(VARIANT, **context())

    server = make_server("127.0.0.1", 0, app, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/"
    server.shutdown()


@pytest.fixture(scope="module")
def browser():
    with playwright_sync.sync_playwright() as p:
        try:
            instance = p.chromium.launch()
        except Exception as exc:
            pytest.skip(f"Chromium not available: {exc}")
        yield instance
        instance.close()


@pytest.fixture
def page(browser, base_url):
    context_ = browser.new_context(viewport={"width": 1300, "height": 800})
    context_.add_init_script(EDITOR_OPEN)
    page = context_.new_page()
    errors, requests = [], []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("request", lambda r: requests.append(r.url))
    page.on("dialog", lambda d: d.accept())
    # a backup of an earlier session, there before any script of the page runs
    context_.add_init_script("localStorage.setItem('engipad_autosave_code', 'old = 1')")
    page.goto(base_url + "variant?example=example_hex", wait_until="domcontentloaded")
    page.wait_for_selector("#undo-btn svg")
    page.errors, page.requests = errors, requests
    yield page
    assert not errors, errors
    context_.close()


WORKBOOK = "##L1\na = 1\n##L2\nb = 2"


def test_page_without_the_removed_buttons_works(page):
    for selector in ("#file-input", "#new-calc-btn", "#image-btn", "#image-input", "#new-sheet-btn"):
        assert page.query_selector(selector) is None, selector
    page.click("#code-textarea")
    page.keyboard.type("x = 1")
    assert page.input_value("#code-textarea") == "x = 1"


def test_local_backup_off_nothing_restored_written_or_loaded(page):
    assert page.input_value("#code-textarea") == ""           # 'old = 1' not restored
    assert not any("examples/" in url for url in page.requests)  # ?example= ignored
    page.click("#code-textarea")
    page.keyboard.type("y = 2")
    page.wait_for_timeout(1300)                                # longer than the backup delay
    assert page.evaluate("localStorage.getItem('engipad_autosave_code')") == "old = 1"
    assert page.evaluate("localStorage.getItem('engipad_autosave_code::example:example_hex')") is None


def test_set_and_get_the_workbook(page):
    page.evaluate(f"window.EngiPadEditor.setWorkbook({WORKBOOK!r}, 'L2')")
    assert page.evaluate("window.EngiPadEditor.activeSheetName()") == "L2"
    assert page.input_value("#code-textarea") == "b = 2"
    assert page.is_disabled("#undo-btn")                       # history starts afresh
    page.click("#code-textarea")
    page.keyboard.press("Control+End")
    page.keyboard.type("\nc = 3")
    assert page.evaluate("window.EngiPadEditor.getSheets()") == [
        {"name": "L1", "code": "a = 1"}, {"name": "L2", "code": "b = 2\nc = 3"}]


def test_fixed_sheets(page):
    page.evaluate(f"window.EngiPadEditor.setWorkbook({WORKBOOK!r}, 'L1')")
    assert page.locator(".sheet-tab").count() == 2
    assert page.locator(".sheet-tab-close").count() == 0
    page.dblclick(".sheet-tab >> nth=0")
    assert page.locator(".sheet-tab input").count() == 0
    page.evaluate("addSheet(); deleteSheet(0); renameSheet(0, 'X')")
    assert page.evaluate("sheets.map(s => s.name)") == ["L1", "L2"]
    assert page.evaluate("document.querySelector('.sheet-tab').title") == ""


def test_sheet_shown_event(page):
    page.evaluate(f"window.EngiPadEditor.setWorkbook({WORKBOOK!r}, 'L1')")
    page.click(".sheet-tab >> nth=1")
    page.click(".sheet-tab >> nth=0")
    assert page.evaluate("window.shownSheets").count("L1") >= 2
    assert page.evaluate("window.shownSheets")[-2:] == ["L2", "L1"]


def test_default_page_keeps_backup_and_sheet_management(browser, base_url):
    """The normal page sets no options: everything as before."""
    context_ = browser.new_context()
    context_.add_init_script(EDITOR_OPEN)
    context_.add_init_script("localStorage.setItem('engipad_autosave_code', 'old = 1')")
    page = context_.new_page()
    page.goto(base_url)
    page.wait_for_selector("#undo-btn svg")
    assert page.input_value("#code-textarea") == "old = 1"
    page.evaluate("addSheet()")
    assert page.evaluate("sheets.length") == 2 and page.locator(".sheet-tab-close").count() == 1
    context_.close()
