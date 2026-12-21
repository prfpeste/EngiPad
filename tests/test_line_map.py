"""Which lines a result block belongs to (since 1.5.0, for the document view):
core/engine.py gives every block the first and last line of its statement
(core.formatter.ResultBlock.lines), templates/base.html shows them as
data-lines="first-last". Everything else still sees plain lists.
"""
import pickle
import re

import pytest

from core.engine import evaluate_code, join_continued_lines
from core.formatter import ResultBlock
from core.workbook import evaluate_workbook


def lines_of(code):
    return [block.lines for block in evaluate_code(code)]


class TestLinesOfTheBlocks:
    def test_one_line_one_block(self):
        assert lines_of("a = 1\nb = 2\nc = a + b") == [(1, 1), (2, 2), (3, 3)]

    def test_empty_line_is_a_spacer_with_its_line(self):
        blocks = evaluate_code("a = 1\n\nb = 2")
        assert [b.lines for b in blocks] == [(1, 1), (2, 2), (3, 3)]
        assert blocks[1] == [{"type": "spacer"}]

    def test_comment_has_no_block(self):
        assert lines_of("a = 1\n# note\n# more\nb = 2") == [(1, 1), (4, 4)]

    def test_matrix_over_several_lines(self):
        code = "x = 1\nZ = mat([[1, 2],\n         [3, 4]])\ny = 2"
        assert lines_of(code) == [(1, 1), (2, 3), (4, 4)]

    def test_matrix_with_one_line_per_row(self):
        code = "C = mat([\n  [1, 2],\n  [3, 4]])\nd = det(C)"
        assert lines_of(code) == [(1, 3), (4, 4)]

    def test_backslash_continues(self):
        assert lines_of("a = 1 + \\\n    2\nb = a") == [(1, 2), (3, 3)]

    def test_several_statements_on_one_line(self):
        assert lines_of("a = 1 ; b = 2 ; 'text'\nc = 3") == [(1, 1), (2, 2)]

    def test_text_lines(self):
        assert lines_of("'Given:'\n\"Title\"\na = 1") == [(1, 1), (2, 2), (3, 3)]

    def test_errors_keep_their_line(self):
        blocks = evaluate_code("a = 1\nb = a*\nc = 2")
        assert [b.lines for b in blocks] == [(1, 1), (2, 2), (3, 3)]
        assert "Error in line 2" in str(blocks[1])

    def test_forgotten_bracket_stops_at_the_next_statement(self):
        # core/engine.py: an open bracket does not swallow "name = ..."
        assert lines_of("a = sqrt(2\nb = 3") == [(1, 1), (2, 2)]

    def test_plot(self):
        assert lines_of("a = 1\nplot(x^2, x, 0, 1)") == [(1, 1), (2, 2)]

    def test_plot_xy_with_options_on_own_lines(self):
        code = "plot_xy(vec(1, 2, 3), vec(4, 5, 6),\nclosed=yes)\na = 1"
        assert lines_of(code) == [(1, 2), (3, 3)]

    def test_lines_of_a_sheet_count_from_its_own_first_line(self):
        results = evaluate_workbook("##A\nx = 1\n\ny = 2\n##B\nz = A::x\n", 1e-4, "B", all_sheets=True)
        blocks = dict(results["all"])
        assert [b.lines for b in blocks["A"]] == [(1, 1), (2, 2), (3, 3)]
        assert [b.lines for b in blocks["B"]] == [(1, 1)]


class TestStillAPlainList:
    def test_equal_to_a_list(self):
        block = evaluate_code("a = 1")[0]
        assert isinstance(block, list) and isinstance(block, ResultBlock)
        assert block == list(block)

    def test_survives_the_way_through_another_process(self):
        # core/safe_runner.py sends the results through a pipe (pickle)
        blocks = pickle.loads(pickle.dumps(evaluate_code("a = 1\n\nb = mat([[1],\n[2]])")))
        assert [b.lines for b in blocks] == [(1, 1), (2, 2), (3, 4)]

    def test_join_continued_lines_unchanged(self):
        assert join_continued_lines("a = 1\nZ = mat([[1],\n[2]])") == [(1, "a = 1"), (2, "Z = mat([[1], [2]])")]


class TestOnThePage:
    @pytest.fixture
    def page(self):
        import app as app_module
        client = app_module.app.test_client()
        code = "a = 1\n# note\n\nZ = mat([[1, 2],\n  [3, 4]])\nb = a*\n'end'"
        return client.post("/", data={"code": code}).get_data(as_text=True)

    def test_blocks_carry_their_lines(self, page):
        result = page[page.index('<div class="output-container"'):page.index('<div class="print-sheets')]
        assert re.findall(r'<div class="formula-block" data-lines="([0-9-]+)">', result) == \
            ["1-1", "3-3", "4-5", "6-6", "7-7"]

    def test_web_version_shows_the_same(self, page):
        from web import engipad_web
        code = "a = 1\n# note\n\nZ = mat([[1, 2],\n  [3, 4]])\nb = a*\n'end'"
        web = engipad_web.render_page({"code": code})
        assert re.findall(r'data-lines="([0-9-]+)"', web) == re.findall(r'data-lines="([0-9-]+)"', page)

    def test_a_block_without_lines_has_no_attribute(self):
        # e.g. a plain list from elsewhere: the macro alone, rendered with jinja2
        from pathlib import Path
        from jinja2 import Environment
        base = (Path(__file__).resolve().parent.parent / "templates" / "base.html").read_text(encoding="utf-8")
        macro = base[base.index("{% macro render_blocks"):base.index("{% endmacro %}") + len("{% endmacro %}")]
        env = Environment(autoescape=True)
        html = env.from_string(macro + "{{ render_blocks(b) }}").render(b=[[{"type": "spacer"}]])
        assert 'class="formula-block">' in html and "data-lines" not in html
        with_lines = ResultBlock([{"type": "spacer"}])
        with_lines.lines = (3, 4)
        assert 'data-lines="3-4"' in env.from_string(macro + "{{ render_blocks(b) }}").render(b=[with_lines])
