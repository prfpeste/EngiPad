"""Unknowns and variables named like a unit (m, s, kg, A, K, mol, cd).

"m = solve(Eq(p_1*V_1, m*R_i*T_1), m)" gave "2.89*10^-5 0^2 kg/m^2" and
"s = solve(Eq(v*s, L), s)" gave "2.5 0" (read as 2.50) instead of 2.5 s:
SymPy's subs() also replaced the abbreviation inside the unit.
See mathlib.units.protect_units().
"""
import pytest
import sympy as sp
from sympy.physics.units import Quantity, kilogram, meter

from core.workbook import evaluate_workbook
from mathlib.functions import NUMERIC_FUNCTIONS
from mathlib.units import protect_units

VALUES = ("a_1=3'J ; L_1=5'm ; v_1=2'm/s ; F_1=4'N ; w_1=2'kg/s ; U_1=2'V ; "
          "R_1=3'J/(kg*K) ; n_1=2'kg/mol ; I_1=3'cd\n")
NAMES = ["m", "s", "kg", "A", "K", "mol", "cd", "N", "J", "g"]


def last_line(code):
    return [str(item["content"]) for item in evaluate_workbook(VALUES + code, 1e-4)["results"][-1]]


def value(code):
    return last_line(code)[0].rsplit(" = ", 1)[-1]


def test_reported_case():
    code = ("R_i=2077'J/(kg*K) ; c_p=5238'J/(kg*K); V_1=105'cm^3 ; V_2=210'cm^3\n"
            "p_1=170'kPa ; T_1=24'degC ; p_2=425'kPa\n"
            "m=solve(Eq(p_1*V_1 ,m*R_i*T_1 ),m)")
    assert value(code) == r"2.8922\cdot 10^{-5}\,\engiunit{\mathrm{kg}}"
    assert value(code + " | g") == r"0.028922\,\engiunit{\mathrm{g}}"
    assert value(code + "\nQ = m*c_p*10'K | J") == r"1.5149\,\engiunit{\mathrm{J}}"


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("equation, expected", [
    ("Eq(v_1*@, L_1)", r"2.5\,\engiunit{\mathrm{s}}"),
    ("Eq(F_1*@, a_1)", r"0.75\,\engiunit{\mathrm{m}}"),
    ("Eq(a_1*@, 2*a_1*1'kg)", r"2\,\engiunit{\mathrm{kg}}"),
    ("Eq(U_1*@, 6'W)", r"3\,\engiunit{\mathrm{A}}"),
    ("Eq(R_1*@, 6'J/kg)", r"2\,\engiunit{\mathrm{K}}"),
    ("Eq(n_1*@, 6'kg)", r"3\,\engiunit{\mathrm{mol}}"),
    ("Eq(2*@, I_1)", r"1.5\,\engiunit{\mathrm{cd}}"),
])
def test_solve(name, equation, expected):
    for function in ("solve", "csolve"):
        assert value(f"@ = {function}({equation}, @)".replace("@", name)) == expected


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("code", [
    "solve(Eq(@^2, L_1^2), @)",
    "solve([Eq(F_1*@, a_1), Eq(q*v_1, L_1)], [@, q])",
    "solve(Eq(@*q, F_1), q)",
    "integrate(a_1*@, @)",
    "integrate(a_1*@, (@, 0, 2))",
    "integrate(F_1*@, (@, 0'm, 2'm))",
    "diff(a_1*@^2, @)",
    "sum(F_1*@, (@, 1, 3))",
    "prod(F_1*@, (@, 1, 3))",
    "lim(F_1*@/(@+1), @, 2)",
    "simplify(F_1*@/@)",
])
def test_same_result_as_with_another_name(name, code):
    def shape(text, used):
        # solution dicts are sorted by name: compare the characters
        text = text.rsplit(" = ", 1)[-1]
        return sorted(text.replace(r"\text{", "{").replace(r"\mathrm{", "{")), used

    other = "z"
    result, _ = shape(last_line(code.replace("@", name))[0], name)
    expected, _ = shape(last_line(code.replace("@", other))[0], other)
    in_result = expected.count(other)
    assert result == sorted("".join(expected).replace(other, "") + name * in_result)


def test_units_in_the_result_are_the_real_ones():
    m = sp.Symbol("m", positive=True)
    result = NUMERIC_FUNCTIONS["solve"](sp.Eq(m * meter, 3 * kilogram * meter), m)
    assert result == 3 * kilogram
    assert NUMERIC_FUNCTIONS["integrate"](meter * m, m) == meter * m**2 / 2     # the same m again


def test_without_units_the_function_is_called_as_before():
    seen = []
    m = sp.Symbol("m")
    protect_units(lambda *args: seen.append(args))(m**2, m)
    assert seen == [(m**2, m)]


def test_error_message_shows_the_name():
    def fails(expr, symbol):
        raise ValueError(f"cannot solve {expr} for {symbol}")

    with pytest.raises(ValueError, match=r"^cannot solve m\*meter for m$"):
        protect_units(fails)(meter * sp.Symbol("m"), sp.Symbol("m"))
    assert isinstance(meter, Quantity)
