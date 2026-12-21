"""The workbook as the AI assistant reads it (core/ai_view.py, step 3a):
numbered lines as in the editor, result or error below the last line of a
statement, EngiPad's size macros removed."""
import pytest

from core import ai_view
from core.ai_view import describe_workbook, strip_size_macros

ARROW = "\u2192"


def sheet(name, code):
    return {"name": name, "code": code}


class TestDescribe:
    def test_lines_numbered_and_results_below(self):
        text = describe_workbook([sheet("Lager", "F = 2'kN\nM = F*3'm")], shown="Lager")
        assert text.splitlines() == [
            'Sheet "Lager" (the sheet the user looks at), 2 lines',
            "1 | F = 2'kN",
            f"    {ARROW} F = 2\\,\\mathrm{{kN}}",
            "2 | M = F*3'm",
            f"    {ARROW} M = F \\cdot 3\\,\\mathrm{{m}} = 6000\\,\\mathrm{{J}}",
        ]

    def test_errors_comments_empty_lines_and_text(self):
        text = describe_workbook([sheet("A", "# note\n\nc = x +\n\"Title\" ; a = 2")])
        lines = text.splitlines()
        assert lines[1:3] == ["1 | # note", "2 | "]
        assert lines[3] == "3 | c = x +"
        assert lines[4] == '    ERROR: Error in line 3: c = x + -- Something is missing after "x +".'
        assert lines[6] == f"    {ARROW} Title a = 2"

    def test_statement_over_several_lines_has_its_result_below_the_last(self):
        text = describe_workbook([sheet("A", "M = mat([[1, 2],\n[3, 4]])\nb = 1")])
        lines = text.splitlines()
        assert lines[1] == "1 | M = mat([[1, 2],"
        assert lines[2] == "2 | [3, 4]])" and lines[3].lstrip().startswith(ARROW)
        assert lines[4] == "3 | b = 1"

    def test_references_plots_and_pictures(self):
        text = describe_workbook([sheet("A", "a = 2'm"),
                                  sheet("B", 'q = A::a*2\nplot(sin(x), x, 0, 1)\npicture("beam", width=200)')])
        assert "\\engi" not in text
        assert f"{ARROW} q = \\mathrm{{A}}{{::}}a \\cdot 2 = 4\\,\\mathrm{{m}}" in text
        assert "    [plot]" in text and '    [picture "beam"]' in text

    def test_only_one_sheet_but_references_still_work(self):
        text = describe_workbook([sheet("A", "a = 2"), sheet("B", "b = A::a + 1")], only="B")
        assert 'Sheet "A"' not in text and 'Sheet "B", 1 line' in text and "= 3" in text

    def test_line_numbers_line_up(self):
        text = describe_workbook([sheet("A", "\n".join(f"x_{i} = {i}" for i in range(1, 12)))])
        assert " 9 | x_9 = 9" in text and "11 | x_11 = 11" in text
        assert "     " + ARROW + " x_{11}" not in text          # results indented to the code

    def test_empty(self):
        assert describe_workbook([]) == "The workbook is empty."
        assert describe_workbook([sheet("S1", "")]).splitlines() == ['Sheet "S1", 1 line', "1 |"]

    def test_long_workbooks_are_cut(self, monkeypatch):
        monkeypatch.setattr(ai_view, "MAX_CHARS", 200)
        text = describe_workbook([sheet("A", "\n".join(f"# line {i}" for i in range(100)))])
        assert len(text) < 300 and text.rstrip().endswith("too long to show completely]")

    @pytest.mark.parametrize("latex, plain", [
        ("2\\,\\engiunit{\\mathrm{m}}", "2\\,\\mathrm{m}"),
        ("\\engisheet{\\mathrm{A}{::}}a", "\\mathrm{A}{::}a"),
        ("\\engiunit{\\frac{\\mathrm{kg}}{\\mathrm{m}^{3}}}", "\\frac{\\mathrm{kg}}{\\mathrm{m}^{3}}"),
    ])
    def test_size_macros_are_removed(self, latex, plain):
        assert strip_size_macros(latex) == plain


# ------------------------------------------- step 6b: the web version calculates

class TestWebVersion:
    def test_ai_evaluate_in_the_worker_module(self):
        import json

        from web import engipad_web
        form = {"sheets": json.dumps([{"name": "S1", "code": "a = 2'kN\nb = a*2 | kN"}]), "precision": "", "timeout": ""}
        out = engipad_web.ai_evaluate(form)
        assert set(out) == {"text"} and "b = a \\cdot 2 = 4\\,\\mathrm{kN}" in out["text"]
        only = engipad_web.ai_evaluate(dict(form, only="S1", shown="S1"))["text"]
        assert only.startswith('Sheet "S1"')

    def test_bad_sheets_are_told_to_the_ai(self):
        from web import engipad_web
        assert engipad_web.ai_evaluate({"sheets": "[]"}) == {"text": "No sheets."}
        assert engipad_web.ai_evaluate({"sheets": '[{"name": "", "code": ""}]'}) == {"text": "The sheets are not valid."}

    def test_the_same_check_as_the_server(self):
        from core import ai_view
        with pytest.raises(ValueError, match="too large"):
            ai_view.check_sheets([{"name": "S1", "code": "x" * (ai_view.MAX_WORKBOOK_CHARS + 1)}])
        with pytest.raises(ValueError, match="not valid"):
            ai_view.check_sheets([{"name": "S1", "code": ""}, {"name": "S1", "code": ""}])
