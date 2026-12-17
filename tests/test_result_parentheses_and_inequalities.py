"""Found after 1.2.0: a sum in the result had no parentheses behind a
quantity (F*(x+1) -> "4 N x + 1"), and the solution of an inequality
had lost its unit (solve(x*2'm/s > 3'm, x) -> "3/2 < x")."""
import pytest

from core.workbook import evaluate_workbook


def last_line(code):
    return str(evaluate_workbook(code, 1e-4)["results"][-1][0]["content"])


def value(code):
    return last_line(code).rsplit(" = ", 1)[-1]


N4 = r"4\,\engiunit{\mathrm{N}} \cdot "


@pytest.mark.parametrize("formula, expected", [
    ("F*(x+1)", N4 + r"\left(x + 1\right)"),
    ("F*(1-x)", N4 + r"\left(1 - x\right)"),
    ("-F*(x+1)", "-" + N4 + r"\left(x + 1\right)"),
    ("F*(a+b)*(a-b)", N4 + r"\left(a - b\right) \cdot \left(a + b\right)"),
    ("F*(a+b)/(a-b)", N4 + r"\frac{a + b}{a - b}"),
    ("F*x^2*(1-x/3)", N4 + r"x^{2} \cdot \left(1 - \frac{x}{3}\right)"),
    ("F*(x+1)^2", N4 + r"\left(x + 1\right)^{2}"),
    ("factor(F*x+F*x^2)", N4 + r"x \cdot \left(x + 1\right)"),
    ("F*x", N4 + "x"),
    ("F/x", N4 + r"\frac{1}{x}"),
])
def test_parentheses(formula, expected):
    assert value(f"F=4'N\n{formula}") == expected


def unit(number, name):
    return rf"{number}\,\engiunit{{{name}}}"


S = r"\mathrm{s}"
M = r"\mathrm{m}"


@pytest.mark.parametrize("code, expected", [
    ("solve(x*2'm/s > 3'm, x)", unit("1.5", S) + " < x"),
    ("solve(x*(-2'm/s) > 3'm, x)", "x < " + unit("-1.5", S)),
    ("solve(x*2'm/s > 3'm, x) | ms", unit("1500", r"\mathrm{ms}") + " < x"),
    ("solve(m*2'm/s > 3'm, m)", unit("1.5", S) + " < m"),
    ("solve(s*2'm/s >= 3'm, s)", unit("1.5", S) + r" \le s"),
    ("solve(x*2'm/s != 3'm, x)", r"x \neq " + unit("1.5", S)),
    ("solve(x^2 > 9'm^2, x)", "x < " + unit("-3", M) + r" \vee " + unit("3", M) + " < x"),
    ("solve(x^2 < 9'm^2, x)", unit("-3", M) + r" < x \wedge x < " + unit("3", M)),
    ("solve([x > 1'm, x < 300'cm], x)", unit("1", M) + r" < x \wedge x < " + unit("3", M)),
    ("F=4'N\nsolve(F/x < 2'kPa, x)", "x < 0 " + r"\vee " + unit("0.002", r"\mathrm{m}^{2}") + " < x"),
    ("csolve(x > 1'm, x)", unit("1", M) + " < x"),
    ("solve(x*2'm/s > a*3'm, x)", "x > " + unit("1.5", S) + r" \cdot a"),
])
def test_bounds_have_their_unit(code, expected):
    assert value(code) == expected


@pytest.mark.parametrize("code, expected", [
    ("solve(2*x > 3, x)", r"\frac{3}{2} < x \wedge x < \infty"),        # no units: as before
    ("solve(x*2'm > 3'm, x)", r"\frac{3}{2} < x \wedge x < \infty"),    # x is a plain number
    ("solve(exp(x)*2'N > 3'N, x)", r"\log\left(\frac{3}{2}\right) < x"),
    ("solve(x*q > 3'N, x)", r"q \cdot x > 3"),                          # sign of q not known
    ("f(x)=if(x>2'm,1,0)\nf(3'm)", "1"),
])
def test_unchanged(code, expected):
    assert value(code) == expected


@pytest.mark.parametrize("code", [
    "solve([x > 1'm, x < 3's], x)",
    "solve(x*4'kg > 3'J + x*1'm, x)",
    "solve(x^2*1'm + x*1's > 3'kg, x)",
])
def test_units_that_do_not_fit(code):
    assert "do not fit together" in last_line(code) or "Cannot" in last_line(code)
