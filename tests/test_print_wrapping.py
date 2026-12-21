"""Long lines on screen and on paper: a line with text or with several
formulas wraps between its parts (core/formatter.py, _line_parts();
templates/base.html), a single formula that is too wide is scaled down to
the page width when printing (static/editor.js, static/main.css).

The browser tests run in Chromium, and in Firefox where it is installed;
without playwright or the browser they are skipped.
"""
import re
import shutil
import subprocess
import threading

import pytest

from app import create_app
from core.engine import evaluate_code
from rendering.latex_input import to_latex
from parsing.parser import parse

# Since 1.5.0 EngiPad starts with the text editor folded away (document
# view). These tests type into the editor: a browser that remembers nothing
# yet gets "editor open" (a choice made in the test is kept).
EDITOR_OPEN = ("try { if (localStorage.getItem('engipad_editor_panel') === null) "
               "localStorage.setItem('engipad_editor_panel', 'open'); } catch (e) {}")

LONG_TEXT = ("Ein Träger mit rechteckigem Querschnitt liegt auf zwei Stützen und wird in der "
             "Mitte durch eine Einzelkraft belastet, deren Größe für jede Person verschieden ist.")
TEXT_WITH_VALUES = ("'Der Träger hat die Breite' ; b = 90'mm ; 'und die Höhe' ; h = 140'mm ; "
                    "', er wird in der Mitte mit' ; F = 12.5'kN ; 'belastet. Die Stützweite ist' ; "
                    "L = 4.2'm ; '.'")
MANY_VALUES = " ; ".join(f"b_{n} = {n}0'mm" for n in range(1, 16))
WIDE_FORMULA = "y = " + " + ".join(f"x_{n}/(x_{n} + 1)" for n in range(1, 26))
SHEET = "\n".join([f"'{LONG_TEXT}'", TEXT_WITH_VALUES, MANY_VALUES, WIDE_FORMULA, "z = 1/3"])


def item(line):
    blocks = evaluate_code(line)
    assert len(blocks) == 1 and len(blocks[0]) == 1
    return blocks[0][0]


class TestParts:
    def test_single_formula_has_no_parts(self):
        assert "parts" not in item("a = 5'm")

    def test_text_line(self):
        assert item('"Aufgabe 1"')["parts"] == [{"text": "Aufgabe 1", "bold": True, "gap": ""}]

    def test_text_and_formulas(self):
        parts = item("'Breite' ; b = 2 ; 'und' ; h = 3 ; l = 4")["parts"]
        assert [p.get("text", p.get("math")) for p in parts] == ["Breite", "b = 2", "und", "h = 3", "l = 4"]
        assert [p["gap"] for p in parts] == ["", "space", "space", "space", "wide"]

    @pytest.mark.parametrize("text, tail, rest", [
        (", dann", ",", " dann"), (".", ".", None), ("), also", "),", " also"),
    ])
    def test_punctuation_stays_with_the_formula(self, text, tail, rest):
        parts = item(f"a = 1 ; '{text}'")["parts"]
        assert parts[0]["tail"] == tail
        assert [(p["text"], p["gap"]) for p in parts[1:]] == ([(rest, "")] if rest else [])

    def test_typed_spaces_are_not_doubled(self):
        parts = item("'mit ' ; a = 1 ; ' m'")["parts"]
        assert [p["gap"] for p in parts] == ["", "", ""]

    @pytest.mark.parametrize("line, start", [
        ("a = (1 + ", "Error in line 1: a = (1 + -- "),
        ("plot(q_1*x, x)", "Error while plotting: "),
        ('picture("fehlt", width=0)', 'Error in line 1: picture("fehlt", width=0) -- '),
    ])
    def test_error_messages_are_text(self, line, start):
        result = item(line)
        assert result["parts"][0]["text"].startswith(start)
        assert "Error" in result["content"]

    def test_timeout_message_is_text(self):
        from core.request_options import failure_outcome
        outcome = failure_outcome("a = 1", "", "Calculation stopped: too long")
        assert outcome["results"][0][0]["parts"][0]["text"] == "Calculation stopped: too long"

    def test_latex_is_unchanged(self):
        assert item("'Breite' ; b = 2 ; ', h' ; h = 3")["content"] == \
            r"\text{Breite} \quad b = 2 \quad \text{, h} \quad h = 3"


class TestFractionAsBaseOfAPower:
    @pytest.mark.parametrize("source, expected", [
        ("(a/b)^0.16", r"\left(\frac{a}{b}\right)^{0.16}"),
        ("(a/b)^(c/d)", r"\left(\frac{a}{b}\right)^{\frac{c}{d}}"),
        ("5'(m/s)^2", r"5\,\engiunit{\left(\frac{\mathrm{m}}{\mathrm{s}}\right)^{2}}"),
        # no needless ones
        ("a/b*c", r"\frac{a}{b} \cdot c"),
        ("a/b/c", r"\frac{\frac{a}{b}}{c}"),
        ("a^2/b^2", r"\frac{a^{2}}{b^{2}}"),
        ("a/b + c", r"\frac{a}{b} + c"),
        ("-a/b", r"\frac{-a}{b}"),
        ("5'm/s", r"5\,\engiunit{\frac{\mathrm{m}}{\mathrm{s}}}"),
    ])
    def test_parentheses(self, source, expected):
        assert to_latex(parse(source)) == expected


def post(code, **extra):
    return create_app().test_client().post("/", data={"code": code, **extra}).get_data(as_text=True)


class TestPage:
    def test_text_is_html_not_a_formula(self):
        page = post("'Ein Text'")
        assert re.search(r'<span class="engi-text tex2jax_ignore">Ein Text</span>', page)
        assert r"\text{Ein Text}" not in page

    def test_user_text_is_escaped(self):
        page = post("'<img src=x onerror=alert(1)>' ; a = 1 ; ', <b>x</b>'")
        result = page[page.index('class="output-container"'):]
        assert "<img src=x" not in result and "<b>x</b>" not in result
        assert "&lt;img src=x onerror=alert(1)&gt;" in result


# --- Browser -------------------------------------------------------------

@pytest.fixture(scope="module")
def url():
    from werkzeug.serving import make_server
    server = make_server("127.0.0.1", 0, create_app(), threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/"
    server.shutdown()


@pytest.fixture(scope="module")
def playwright():
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as p:
        yield p


@pytest.fixture(scope="module", params=["chromium", "firefox"])
def browser(request, playwright):
    try:
        instance = getattr(playwright, request.param).launch()
    except Exception as exc:
        pytest.skip(f"{request.param} not available: {str(exc).splitlines()[0]}")
    yield instance
    instance.close()


@pytest.fixture
def page(browser, url):
    context = browser.new_context(viewport={"width": 1300, "height": 900})
    context.add_init_script(EDITOR_OPEN)
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(url)
    yield page
    context.close()
    assert not errors


def calculate(page, text):
    page.evaluate("text => EngiPadEditor.setWorkbook(text)", text)
    with page.expect_navigation():
        page.click('button[data-icon="calc"]')
    page.wait_for_function("window.MathJax && MathJax.startup && MathJax.startup.promise")
    page.evaluate("async () => { await MathJax.startup.promise; await document.fonts.ready; }")


# Right edge of everything visible in the result, and the edge of its box.
EDGES = """selector => {
  const box = document.querySelector(selector).getBoundingClientRect();
  const all = [...document.querySelectorAll(selector + ' mjx-math, ' + selector + ' .engi-text, '
                                            + selector + ' .engi-math')];
  return {count: all.length, limit: box.right, left: box.left,
          right: Math.max(...all.map(e => e.getBoundingClientRect().right))};
}"""


def as_paper(page, width=680):
    """The page as it is laid out on a sheet of paper of this width."""
    page.evaluate("window.dispatchEvent(new Event('beforeprint'))")
    page.emulate_media(media="print")
    page.set_viewport_size({"width": width, "height": 900})


class TestBrowser:
    def test_text_wraps_on_screen(self, page):
        calculate(page, f"'{LONG_TEXT}'\n{TEXT_WITH_VALUES}\n{MANY_VALUES}")
        edges = page.evaluate(EDGES, ".output-container")
        assert edges["count"] > 20
        assert edges["right"] <= edges["limit"]

    @pytest.mark.parametrize("width", [680, 400])
    def test_everything_fits_on_the_paper(self, page, width):
        calculate(page, SHEET)
        as_paper(page, width)
        edges = page.evaluate(EDGES, ".output-container")
        assert edges["count"] > 20
        assert edges["right"] <= edges["limit"] + 0.5

    def test_only_the_wide_formula_gets_smaller(self, page):
        calculate(page, SHEET)
        size = "i => parseFloat(getComputedStyle([...document.querySelectorAll('mjx-container')].at(i)).fontSize)"
        wide, last = page.evaluate(size, -2), page.evaluate(size, -1)
        as_paper(page)
        assert page.evaluate(size, -1) == pytest.approx(last, abs=0.01)
        assert page.evaluate(size, -2) < 0.9 * wide
        page.emulate_media(media="screen")
        assert page.evaluate(size, -2) == pytest.approx(wide, abs=0.01)

    def test_all_sheets(self, page):
        calculate(page, f"##S1\na = 1\n##S2\n{SHEET}")
        page.evaluate("document.getElementById('all-sheets-toggle').checked = true")
        with page.expect_navigation():
            page.evaluate("document.getElementById('calc-form').requestSubmit()")
        page.evaluate("async () => { await MathJax.startup.promise; }")
        assert page.locator("#print-sheets mjx-container").count() == 0   # only when printing
        size = "s => parseFloat(getComputedStyle([...document.querySelectorAll(s + ' mjx-container')].at(-1)).fontSize)"
        on_screen = page.evaluate(size, ".print-frame")                   # "a = 1" of the shown sheet
        as_paper(page)
        assert page.evaluate(size, "#print-sheets") == pytest.approx(on_screen, abs=0.01)
        edges = page.evaluate(EDGES, "#print-sheets")
        assert edges["count"] > 20 and edges["limit"] > 600
        assert edges["right"] <= edges["limit"] + 0.5
        page.emulate_media(media="screen")
        page.evaluate("window.dispatchEvent(new Event('afterprint'))")
        assert not page.is_visible("#print-sheets")

    def test_dollar_and_latex_in_a_text_stay_text(self, page):
        calculate(page, r"'von $5 bis $6, \(x\) und $\href{javascript:alert(1)}{x}$' ; a = 1 ; ', $b$'")
        assert page.locator(".output-container mjx-container").count() == 1
        assert r"von $5 bis $6, \(x\) und $\href" in page.inner_text(".output-container")
        assert page.locator(".output-container a").count() == 0

    def test_punctuation_is_not_separated_from_its_formula(self, page):
        calculate(page, "'Text' ; a = 1 ; ', weiter' ; b = 2 ; '.'")
        assert [t.strip()[-1] for t in page.locator(".engi-math").all_inner_texts()] == [",", "."]

    def test_wrapped_formulas_start_at_the_left_edge(self, page):
        calculate(page, MANY_VALUES)
        left = page.evaluate("""() => { const rows = {};
            document.querySelectorAll('.engi-math').forEach(e => { const r = e.getBoundingClientRect();
              const y = Math.round(r.top); rows[y] = Math.min(rows[y] ?? 1e9, r.left); });
            return Object.values(rows); }""")
        assert len(left) >= 2 and max(left) - min(left) < 1

    @pytest.mark.skipif(not shutil.which("pdftotext"), reason="pdftotext not installed")
    def test_real_pdf(self, page, browser, tmp_path):
        if browser.browser_type.name != "chromium":
            pytest.skip("page.pdf() exists in Chromium only")
        calculate(page, SHEET)
        target = tmp_path / "out.pdf"
        page.pdf(path=str(target), format="A4",
                 margin={side: "15mm" for side in ("top", "bottom", "left", "right")})
        out = subprocess.run(["pdftotext", "-bbox", str(target), "-"], capture_output=True, text=True).stdout
        edge = float(re.search(r'<page width="([\d.]+)"', out).group(1)) - 15 / 25.4 * 72
        words = [(float(x), w) for x, w in re.findall(r'xMax="([\d.]+)"[^>]*>([^<]*)</word>', out)]
        assert "verschieden" in [w for _x, w in words]
        assert max(x for x, _w in words) <= edge + 1
