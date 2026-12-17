"""
Regression tests for the core pipeline (EvaluationContext.eval_line() ->
format_computation_result()).

Each test class corresponds to a concrete bug or feature fixed during
development. Goal: if a future change to core/context.py,
core/formatter.py, or mathlib/units.py breaks one of these already-fixed
cases again, it should show up IMMEDIATELY -- not only at the next
manual check by the user.
"""

import pytest
import sympy as sp

from core.context import EvaluationContext
from core.engine import evaluate_code


# ---------------------------------------------------------------------
# Crash fix: "5'kg + 3'kg" (two added unit literals)
# ---------------------------------------------------------------------
class TestAdditionOfTwoUnitLiterals:
    """The legacy text-based unit expansion used to scan past a second
    "'" as well as past "+"/"-" -> a broken reconstructed expression ->
    a SymPy token error ("unterminated string literal"). The whole line
    crashed instead of computing "8 kg"."""

    def test_does_not_raise(self, ctx, run):
        # Should not (or no longer) crash.
        run("5'kg + 3'kg", ctx)

    def test_correct_result(self, ctx, run_content):
        assert run_content("5'kg + 3'kg", ctx) == r"8\,\mathrm{kg}"

    def test_also_works_with_minus(self, ctx, run_content):
        # Same bug class, "-" instead of "+" as the boundary.
        assert run_content("5'kg - 3'kg", ctx) == r"2\,\mathrm{kg}"


# ---------------------------------------------------------------------
# Unary sign directly before a number + degC marker
# ---------------------------------------------------------------------
class TestUnaryMinusWithDegC:
    """"-7'degC" used to be treated as a binary operator and produced
    -280.15 K instead of the correct 266.15 K (-7 degC = 266.15 K)."""

    def test_bare_negative_degc_keeps_its_unit(self, ctx, run_content):
        # A bare literal assignment/line without "|unit": keeps the
        # entered unit, so no Kelvin conversion is shown here.
        assert run_content("-7'degC", ctx) == r"-7\,^\circ\mathrm{C}"

    def test_parenthesized_negative_degc_converts_correctly(self, ctx, run_content):
        # "(-7)'degC" was already computed CORRECTLY before the fix
        # (parenthesis tracking worked), only the formula DISPLAY was
        # broken.
        content = run_content("(-7)'degC", ctx)
        assert content == r"-7\,^\circ\mathrm{C} = 266.15\,\mathrm{K}"

    def test_unary_minus_matches_parenthesized_result(self, ctx):
        # Both spellings must lead to the same numeric value.
        _, _, _, _, val_unary, _ = ctx.eval_line("-7'degC")
        ctx2 = type(ctx)()
        _, _, _, _, val_paren, _ = ctx2.eval_line("(-7)'degC")
        assert sp.simplify(val_unary - val_paren) == 0


# ---------------------------------------------------------------------
# log() bug: the formula display disappeared for log(...)
# ---------------------------------------------------------------------
class TestLogFormulaDisplay:
    """The old eval-based display path injected an evaluate=False
    keyword for "log" that the custom _log_base_10() function didn't
    accept -> TypeError -> silent fallback -> only the result was shown,
    no input formula."""

    def test_formula_is_shown_alongside_result(self, ctx, run_content):
        content = run_content("log(1000)", ctx)
        assert content == r"\log\left(1000\right) = 3"

    def test_ln_still_works(self, ctx, run_content):
        # Regression guard for the related function (not part of the
        # actual bug, but the same code path family).
        content = run_content("ln(exp(2))", ctx)
        assert "=" in content
        assert content.endswith("2")


# ---------------------------------------------------------------------
# solve() bug: the formula display disappeared for solve(Eq(...)) + "|unit"
# ---------------------------------------------------------------------
class TestSolveFormulaDisplay:
    """Same bug class as the log() bug: solve(), a normal Python
    function, was actually EXECUTED while building the display form,
    producing a result with no free symbols -> the formula was wrongly
    suppressed. Fix: the decision is based on _is_bare_literal_input()
    (a plain text check on raw_expr) instead of on expr_sym/SymPy."""

    def test_formula_shown_for_solve_without_unit(self, ctx, run_content):
        content = run_content("x = solve(Eq(x^2 - 5*x + 6, 0), x)", ctx)
        assert content.startswith("x = ")
        assert "solve" in content or r"\operatorname{solve}" in content
        assert content.count("=") >= 2  # "x = <formula> = <result>"

    def test_eq_renders_as_equation_not_generic_call(self, ctx, run_content):
        # A bonus improvement in the same change: Eq(a, b) -> "a = b"
        # instead of \operatorname{Eq}(a, b).
        content = run_content("x = solve(Eq(x^2 - 5*x + 6, 0), x)", ctx)
        assert r"\operatorname{Eq}" not in content


# ---------------------------------------------------------------------
# Bare-literal assignment keeps the entered unit
# ---------------------------------------------------------------------
class TestBareLiteralKeepsEnteredUnit:
    """"110'degC" (or "x = 5'kN") used to automatically show the base-SI
    conversion (e.g. 5'kN -> 5000 N). Now: if no explicit "|unit" is
    given, the ENTERED unit is used as the desired_unit."""

    def test_assignment_with_degc_keeps_degc(self, ctx, run_content):
        assert run_content("T = 110'degC", ctx) == r"T = 110\,^\circ\mathrm{C}"

    def test_assignment_with_kilonewton_keeps_kilonewton(self, ctx, run_content):
        # Bonus side effect of the same change.
        assert run_content("x = 5'kN", ctx) == r"x = 5\,\mathrm{kN}"

    def test_bare_line_without_assignment_also_keeps_unit(self, ctx, run_content):
        assert run_content("110'degC", ctx) == r"110\,^\circ\mathrm{C}"

    def test_explicit_desired_unit_still_wins(self, ctx, run_content):
        # "|unit" still takes priority over automatically keeping the
        # entered unit.
        content = run_content("x = 5'kN | N", ctx)
        assert "N" in content
        assert "kN" not in content


# ---------------------------------------------------------------------
# pi/I collision and the same bug class (placeholders for ∞/i)
# ---------------------------------------------------------------------
class TestConstantVsUserVariableCollision:
    """The constant-override map (pi, I, oo, E -> \\pi, i, \\infty, e)
    used to collide with same-named user variables (e.g. "I" for
    electric current was wrongly rendered as the imaginary unit). Fix:
    overrides only apply to names that AREN'T a user's own variable
    (ctx.user_vars)."""

    def test_user_variable_i_is_not_rendered_as_imaginary_unit(self, ctx, run):
        run("I = 5", ctx)
        content = run("z = 3 + 2*I", ctx)["content"]
        # "I" (uppercase, user variable) must appear as the variable
        # "I", not as the imaginary unit "i".
        assert "2 \\cdot I" in content or "2I" in content
        assert content != r"z = 3 + 2 \cdot i = 3.0 + 2.0 i"

    def test_imaginary_literal_still_works_without_collision(self, ctx, run_content):
        # Without a user variable "I"/"ⅈ", the imaginary unit must still
        # render correctly as "i".
        content = run_content("z = 3 + 2*ⅈ", ctx)
        assert content == r"z = 3 + 2 \cdot i = 3.0 + 2.0 i"

    def test_infinity_placeholder_renders_as_infty_not_raw_text(self, ctx, run_content):
        # The __calcpad_infty__ placeholder (from normalize_identifiers())
        # was initially missing from the override map -> raw placeholder
        # text showed up in the formula instead of "\infty".
        content = run_content("a = 3 + 2*∞", ctx)
        assert "__calcpad" not in content
        assert r"\infty" in content


# ---------------------------------------------------------------------
# Comma-index variables (e.g. m_{x,1})
# ---------------------------------------------------------------------
class TestCommaIndexVariables:
    """Variable names with a comma-separated index used to collide with
    the function-argument separator syntax (SymPy interpreted "m_{x,1}"
    as a tuple). Fix: a dedicated mangling step in
    normalize_identifiers() converts it to a safe identifier before
    parsing."""

    def test_simple_comma_index_does_not_raise(self, ctx, run):
        run("m_{x,1} = 7", ctx)

    def test_multiple_comma_index_does_not_raise(self, ctx, run):
        run("T_{i,j,k} = 2", ctx)

    def test_comma_index_value_is_correct(self, ctx):
        var, *_ , val, _ = ctx.eval_line("m_{x,1} = 7")
        assert float(val) == pytest.approx(7)

    def test_comma_survives_in_rendered_subscript(self, ctx, run_content):
        content = run_content("m_{x,1} = 7", ctx)
        assert "x,1" in content


# ---------------------------------------------------------------------
# Bare unit names are NEVER auto-resolved anymore. The evaluation
# environment no longer injects unit names directly (only the "'"
# marker route resolves units). An unassigned identifier like "s" or
# "L" now behaves exactly like any other unknown variable (e.g. "q"):
# it stays symbolic instead of silently being interpreted as a unit.
# This was an explicit user request -- exactly the point of the "'"
# marker.
# ---------------------------------------------------------------------
class TestBareUnitNamesNeverAutoResolve:
    def test_undefined_normal_variable_stays_symbolic(self, ctx, run_content):
        # Reference behavior: this is how EVERY unknown variable should
        # behave -- including one that happens to be named like a unit.
        assert run_content("x = q * 5", ctx) == r"x = q \cdot 5 = 5 \cdot q"

    def test_undefined_unit_named_variable_now_behaves_the_same(self, ctx, run_content):
        # Before: "5 s" (silently interpreted as seconds). Now: stays
        # symbolic, exactly like "q" above -- no more special-casing for
        # names that happen to collide with a unit.
        assert run_content("x = s * 5", ctx) == r"x = s \cdot 5 = 5 \cdot s"

    @pytest.mark.parametrize("unit_name", ["L", "m", "s", "h", "N", "V", "A", "g", "min"])
    def test_assigned_variable_shadows_same_named_unit(self, ctx, unit_name):
        # Once a name has been explicitly assigned, the user variable
        # ALWAYS wins -- regardless of whether the name also happens to
        # be a unit. This was already the case before; what matters here
        # is that it STAYS the case now that units are no longer
        # injected blindly.
        ctx.eval_line(f"{unit_name} = 2")
        _, _, _, _, val, _ = ctx.eval_line(f"result = {unit_name} * 3")
        assert float(val) == pytest.approx(6)

    def test_l_times_b_regression_from_user_test_suite(self, ctx, run_content):
        # The original find: a test case from the user's test suite
        # (L = 2'm; B = 3'm; A_rect = L * B | m^2) already worked
        # correctly BEFORE this fix (L/B were assigned) -- this test
        # locks that in as a regression guard, independent of the fix
        # above.
        run_content("L = 2'm", ctx)
        run_content("B = 3'm", ctx)
        content = run_content("A_rect = L * B | m^2", ctx)
        assert content == r"A_{\text{rect}} = L \cdot B = 6\,\mathrm{m}^2"


# ---------------------------------------------------------------------
# Fix: "|unit" now also works WITHOUT an assignment on the same line
# (before: "|" splitting only happened in eval_line()'s assignment
# branch). This was the actually desired use case ("F | kN" as a pure
# display conversion of an already-assigned variable) -- it didn't work
# AT ALL before, not just the typo case was affected.
# ---------------------------------------------------------------------
class TestPipeUnitConversionWithoutAssignment:
    def test_previously_assigned_variable_can_be_converted_in_its_own_line(self, ctx, run_content):
        run_content("F = 5000'N", ctx)
        assert run_content("F | kN", ctx) == r"F = 5\,\mathrm{kN}"

    def test_undefined_variable_raises_clear_error_instead_of_crashing(self, ctx, run):
        # No previously defined "F": can't sensibly be converted to kN
        # (a symbolic value with no magnitude) -- this should still
        # fail, but with a clear error message instead of a raw
        # SympifyError/TokenError like before the fix.
        with pytest.raises(ValueError, match="not compatible"):
            run("F | kN", ctx)

    def test_still_works_for_a_plain_literal_without_prior_assignment(self, ctx, run_content):
        # Edge case: a plain numeric literal with "|unit", never
        # assigned -- already worked before (the bare_literal_unit_key
        # path was unaffected), included here only as a regression guard
        # for the rebuilt non-assignment branch of eval_line().
        assert run_content("5000'N | kN", ctx) == r"5\,\mathrm{kN}"


# ---------------------------------------------------------------------
# Fix: a value with a unit AND a real free symbol (e.g. "L*B" if "B"
# was never assigned) was rendered incorrectly. A pre-existing bug in
# split_magnitude_unit()/format_scalar_with_unit() that shows up more
# often after the "bare unit names no longer auto-resolve" fix above
# (undefined variables are now the normal case rather than an
# exception).
# ---------------------------------------------------------------------
class TestMixedUnitAndFreeSymbolValue:
    def test_quantity_times_undefined_symbol(self, ctx, run):
        run("L = 2'm", ctx)
        content = run("A = L*B", ctx)["content"]
        assert content == r"A = L \cdot B = 2\,\mathrm{m} \cdot B"

    def test_squared_quantity_times_undefined_symbol(self, ctx, run):
        run("L = 2'm", ctx)
        content = run("A = L^2 * B", ctx)["content"]
        assert content == r"A = L^{2} \cdot B = 4\,\mathrm{m}^{2} \cdot B"

    def test_pure_quantity_without_free_symbols_is_unaffected(self, ctx, run):
        # Regression guard: the most common case (just a number + unit,
        # no additional free symbol) must NOT change.
        run("L = 2'm", ctx)
        run("B = 3'm", ctx)
        content = run("A_rect = L * B | m^2", ctx)["content"]
        assert content == r"A_{\text{rect}} = L \cdot B = 6\,\mathrm{m}^2"


# ---------------------------------------------------------------------
# Regression from switching to the eval-free SymPy bridge (see
# mathlib/sympy_bridge.py): matrix methods (dot/cross/norm/det/trace/
# rank/inv/T/solve_linear/eigenvals/eigenvects) initially failed in
# DISPLAY mode, because user variables resolve to fresh symbols there
# instead of their real matrix value (see mathlib.sympy_bridge --
# display mode deliberately shows the raw formula, not the final
# result). Fix: the same try/except fallback as before the rewrite --
# if building the display form fails, the already-computed numeric
# value is reused for display too.
# ---------------------------------------------------------------------
class TestMatrixMethodsWorkDespiteDisplayModeFallback:
    def test_dot_product(self, ctx, run):
        run("v1 = vec(1, 2, 3)", ctx)
        run("v2 = vec(4, 5, 6)", ctx)
        content = run("dot(v1, v2)", ctx)["content"]
        assert "32" in content

    def test_determinant(self, ctx, run):
        run("M = mat([[1,2],[3,4]])", ctx)
        content = run("det(M)", ctx)["content"]
        assert "-2" in content

    def test_matrix_inverse_does_not_raise(self, ctx, run):
        run("N = Matrix([[1,2],[3,5]])", ctx)
        run("inv(N)", ctx)

    def test_eigenvals_does_not_raise(self, ctx, run):
        run("A_eig = Matrix([[2,0],[0,3]])", ctx)
        run("eigenvals(A_eig)", ctx)


# ---------------------------------------------------------------------
# Regression: parenthesized comma lists like "(i,1,5)" in
# sum(i,(i,1,5))/integrate(f,(x,0,π)) needed a grammar extension
# (parsing/parser.py -- "(" with a comma becomes a ListLiteral).
# ---------------------------------------------------------------------
class TestTupleArgumentsForSumIntegrate:
    def test_sum_with_tuple_bounds(self, ctx, run):
        content = run("sum(i,(i,1,5))", ctx)["content"]
        assert "15" in content

    def test_integrate_with_tuple_bounds(self, ctx, run):
        content = run("integrate(sin(x), (x, 0, π))", ctx)["content"]
        assert "2" in content


# ---------------------------------------------------------------------
# Regression: a number "0" with a unit ("0'J/kg") wrongly raised
# "Result is not compatible with the requested unit." SymPy simplifies
# "0 * unit" immediately to plain "0" (the unit "falls out"), so the
# compatibility check ALWAYS failed, even though "0" means the same
# trivial thing in any unit. Relevant e.g. for thermodynamic cycles
# where a step has exactly 0 work/heat.
# ---------------------------------------------------------------------
class TestZeroValueWithUnit:
    def test_zero_with_compound_unit(self, ctx, run_content):
        assert run_content("w_23=0'J/kg", ctx) == r"w_{\text{23}} = 0\,\frac{\mathrm{J}}{\mathrm{kg}}"

    def test_zero_with_simple_unit(self, ctx, run_content):
        assert run_content("F = 0'N", ctx) == r"F = 0\,\mathrm{N}"

    def test_zero_with_explicit_desired_unit(self, ctx, run_content):
        assert run_content("x = 0'kg | g", ctx) == r"x = 0\,\mathrm{g}"

    def test_nonzero_value_still_works_normally(self, ctx, run_content):
        # Regression guard: the normal case (a real value != 0) must not
        # change.
        assert run_content("w = 5'J/kg", ctx) == r"w = 5\,\frac{\mathrm{J}}{\mathrm{kg}}"

    def test_zero_as_degc_raises_clear_error(self, ctx, run):
        # degC has an AFFINE zero point (0 K != 0 degC) -- a unitless
        # "0" would be ambiguous here, deliberately stays an error
        # instead of making a (wrong) assumption.
        with pytest.raises(ValueError):
            run("x = 0 | degC", ctx)


# ---------------------------------------------------------------------
# Regression: "sol[0]" (indexing into a solve() result to pick one of
# several solutions) used to raise "Unexpected token 'LBRACKET'" --
# the grammar only supported "[...]" as a fresh list literal, not as
# postfix indexing into an existing expression. Fix: parsing/parser.py
# gained a postfix level between primary and power (see
# parse_postfix()), mathlib/sympy_bridge.py applies plain "[]" item
# access on the already-built value.
# Since 13.11.2026 counting starts at 1 (sol[1] is the first solution),
# see mathlib.functions.element_at().
# ---------------------------------------------------------------------
class TestSubscriptIndexing:
    def test_picking_one_of_two_solve_results(self):
        from core.engine import evaluate_code

        code = (
            "eq := Eq(b + 6, 5.*b^2)\n"
            "sol_q = solve(eq, b)\n"
            "b_1 = sol_q[1] ; b_2 = sol_q[2]\n"
        )
        results = evaluate_code(code)
        rendered = str(results)
        assert "Error" not in rendered
        assert "-1" in rendered
        assert "1.2" in rendered

    def test_indexed_value_can_be_used_in_further_computation(self, ctx, run):
        run("sol_q = solve(Eq(b + 6, 5.*b^2), b)", ctx)
        run("b_1 = sol_q[1]", ctx)
        content = run("c = b_1 * 2", ctx)["content"]
        assert "-2" in content


# ---------------------------------------------------------------------
# Regression: "abs" was missing from mathlib.functions.COMMON_EVAL_FUNCTIONS
# (the function whitelist the security bridge -- mathlib/sympy_bridge.py --
# resolves calls against). Any name not in that whitelist becomes an
# inert, never-evaluated sp.Function(name)(...) placeholder (by design,
# see module docstring there) -- correct for genuinely unknown names,
# but "abs" is meant to actually run. Symptom: the raw value of a
# negative dimensional quantity stayed wrapped in an unevaluated
# "abs(...)" node instead of being reduced to its magnitude, and
# converting that node to a desired unit ("|MW") made SymPy's own
# dimension checker raise "input arguments for the function must be
# dimensionless" (it doesn't know how an arbitrary unrecognized
# Function propagates dimensions). Fix: map "abs" to sp.Abs in
# COMMON_EVAL_FUNCTIONS (shared by NUMERIC_FUNCTIONS/DISPLAY_FUNCTIONS/
# PLOT_FUNCTIONS), which SymPy's unit system already knows how to
# evaluate/convert.
# ---------------------------------------------------------------------
class TestAbsFunction:
    def test_abs_of_negative_dimensional_value_converts_to_desired_unit(self, ctx, run_content):
        run_content("w = -3411894.41004282'W", ctx)
        content = run_content("P = abs(w) |MW", ctx)
        assert "Error" not in content
        assert "3.4119" in content

    def test_abs_of_negative_dimensionless_value(self, ctx, run_content):
        run_content("x = -5", ctx)
        content = run_content("y = abs(x)", ctx)
        assert content.endswith("= 5")

    def test_abs_raw_formula_still_renders_as_abs(self, ctx, run_content):
        run_content("w = -3411894.41004282'W", ctx)
        content = run_content("P = abs(w) |MW", ctx)
        assert r"\operatorname{abs}" in content or r"\left|" in content


# ---------------------------------------------------------------------
# Regression: "tan" was missing from mathlib.functions.COMMON_EVAL_FUNCTIONS
# too, discovered during the audit that followed the "abs" fix above --
# same root cause, same fix pattern: the UI offers a "tan(x)" button
# (templates/index.html, Functions panel) but the name wasn't in the
# whitelist, so it silently stayed an unevaluated placeholder instead
# of actually computing the tangent.
# ---------------------------------------------------------------------
class TestTanFunction:
    def test_tan_is_actually_evaluated(self, ctx, run_content):
        content = run_content("y = tan(0)", ctx)
        assert content.endswith("= 0")

    def test_tan_matches_sin_over_cos(self, ctx, run_content):
        import math
        content = run_content("y = tan(1)", ctx)
        assert f"{math.tan(1):.4f}" in content


# ---------------------------------------------------------------------
# Bug found by a colleague during the debugging session: adding two
# quantities with physically INCOMPATIBLE units (e.g. a mass and an
# acceleration) produced garbled, meaningless LaTeX output instead of
# an error -- e.g. "F = m + a" with m=10'kg, a=5'm/s^2 rendered as
# "F = m + a = 1\,10.0 kg + 5.0 m/s^2".
#
# Root cause: there was no dimensional-consistency check anywhere.
# SymPy itself doesn't raise on "10*kg + 5*m/s**2" -- it just keeps it
# as an unevaluated Add of two unlike terms. split_magnitude_unit()/
# format_scalar_with_unit() (mathlib/units.py) only know how to handle
# a SINGLE quantity term (number * unit, an sp.Mul), so an Add with
# two incompatible unit terms fell through to the "1, expr" fallback
# in split_magnitude_unit(), i.e. the WHOLE sum got misinterpreted as
# "the unit" -- hence the "1\," prefix and the raw SymPy-printed sum
# afterwards.
#
# Fix: mathlib.units.check_addition_dimensions() compares the SI
# dimensional expression of both sides of every "+"/"-" (called from
# mathlib/sympy_bridge.py, "numeric" mode only) and raises a clear
# ValueError on mismatch, BEFORE the broken formatting path is ever
# reached. Deliberately does not fire when either side is still an
# unassigned free variable (has_only_units_and_numbers() is False for
# those) -- a purely symbolic formula like "F := m + a" written before
# m/a are assigned is a supported use case and must keep working.
# ---------------------------------------------------------------------
class TestIncompatibleUnitAddition:
    def test_incompatible_units_raise_instead_of_garbled_output(self, ctx, run):
        run("a = 5'm/s^2", ctx)
        run("m = 10'kg", ctx)
        with pytest.raises(ValueError, match="incompatible units"):
            run("F = m + a", ctx)

    def test_incompatible_units_also_caught_for_subtraction(self, ctx, run):
        run("a = 5'm/s^2", ctx)
        run("m = 10'kg", ctx)
        with pytest.raises(ValueError, match="incompatible units"):
            run("D = m - a", ctx)

    def test_dimensionless_number_plus_unit_is_also_incompatible(self, ctx, run):
        # A bare number has dimension "1", not the same as e.g. mass --
        # adding it to a unit-bearing quantity is a unit error too.
        with pytest.raises(ValueError, match="incompatible units"):
            run("X = 5 + 3'kg", ctx)

    def test_same_dimension_different_unit_still_works(self, ctx, run_content):
        # Regression guard: this must NOT be affected by the fix above.
        # kg and g are the same dimension (mass) -- SymPy already
        # merges these into a single term while building the Add
        # (same underlying unit symbol, different numeric coefficient),
        # so they never reach check_addition_dimensions() as two
        # separate terms in the first place.
        run_content("m1 = 5'kg", ctx)
        run_content("m2 = 200'g", ctx)
        assert run_content("S = m1 + m2", ctx) == r"S = m1 + m2 = 5.2\,\mathrm{kg}"

    def test_symbolic_only_formula_with_unassigned_vars_still_works(self, ctx, run_content):
        # ":=" before m/a are ever assigned: purely symbolic display,
        # both sides are free variables (no unit info at all yet) --
        # must NOT be flagged as a unit error. core/engine.py rewrites
        # ":=" to "=" before calling eval_line() (see evaluate_code()),
        # so the fixture is given the already-rewritten line here too.
        content = run_content("F = m + a", ctx, symbolic_only=True)
        assert content == "F = m + a"


# ---------------------------------------------------------------------
# Follow-up to the incompatible-addition fix above, also found by
# colleagues: an EXPONENT and the ARGUMENT of exp/log/sin/... must be
# dimensionless. "c = a^b" with b in kg or "f = log(b)" used to produce
# garbled LaTeX like "1 (5.0 m)^(10.0 kg)" instead of an error (SymPy
# just keeps an unevaluated Pow()/log() over the unit symbols).
#
# Just as important: everything that IS valid must keep working --
# "a^(b/d)" with b and d both masses has a dimensionless exponent and
# must still evaluate (explicit requirement of the person reporting it).
# ---------------------------------------------------------------------
class TestDimensionlessExponentAndArguments:
    def test_exponent_with_unit_raises(self, ctx, run):
        run("a = 5'm", ctx)
        run("b = 10'kg", ctx)
        with pytest.raises(ValueError, match=r"Exponent must be dimensionless \(got dimension \[mass\]\)"):
            run("c = a^b", ctx)

    def test_number_base_with_unit_exponent_raises(self, ctx, run):
        run("a = 5'm", ctx)
        with pytest.raises(ValueError, match="Exponent must be dimensionless"):
            run("c = 2^a", ctx)

    def test_unassigned_base_with_unit_exponent_raises(self, ctx, run):
        # The exponent alone is enough to be wrong, whatever the base.
        run("w = 2'kg", ctx)
        with pytest.raises(ValueError, match="Exponent must be dimensionless"):
            run("c = x^w", ctx)

    def test_log_of_quantity_with_unit_raises(self, ctx, run):
        run("b = 10'kg", ctx)
        with pytest.raises(ValueError, match=r"Argument of log\(\) must be dimensionless"):
            run("f = log(b)", ctx)

    @pytest.mark.parametrize("func, setup, dim", [
        ("ln", "b = 10'kg", "mass"),
        ("exp", "b = 10'kg", "mass"),
        ("sin", "b = 2'm", "length"),
        ("cos", "b = 2'Hz", "1/time"),
        ("tan", "b = 2'm", "length"),
        ("asin", "b = 0.5'm", "length"),
        ("acos", "b = 0.5'm", "length"),
        ("atan", "b = 0.5'm", "length"),
        ("sinh", "b = 2'kg", "mass"),
        ("cosh", "b = 2'kg", "mass"),
        ("tanh", "b = 2'kg", "mass"),
        ("asinh", "b = 2'kg", "mass"),
        ("acosh", "b = 2'kg", "mass"),
        ("atanh", "b = 0.5'kg", "mass"),
    ])
    def test_all_dimensionless_argument_functions_are_guarded(self, ctx, run, func, setup, dim):
        run(setup, ctx)
        with pytest.raises(ValueError, match=rf"Argument of {func}\(\) must be dimensionless.*\[{dim}\]"):
            run(f"f = {func}(b)", ctx)

    def test_temperature_in_celsius_is_not_dimensionless(self, ctx, run):
        run("T = 20'degC", ctx)
        with pytest.raises(ValueError, match="must be dimensionless"):
            run("f = exp(T)", ctx)

    # --- explicitly required to keep working -------------------------

    def test_ratio_of_same_dimension_as_exponent_still_works(self, ctx, run_content):
        # The example the reporter asked to keep valid: b/d is a pure
        # number (kg/kg), only the BASE carries a unit.
        run_content("a = 5'm", ctx)
        run_content("b = 10'kg", ctx)
        run_content("d = 5'kg", ctx)
        content = run_content("e = a^(b/d)", ctx)
        assert content == r"e = a^{\frac{b}{d}} = 25\,\mathrm{m}^{2}"

    def test_ratio_of_same_dimension_different_units_as_exponent(self, ctx, run_content):
        # kg/g is dimensionless too, and must be converted to the real
        # factor 2000 (not silently treated as 2).
        run_content("a = 5'm", ctx)
        run_content("b = 10'kg", ctx)
        run_content("d = 5'g", ctx)
        content = run_content("e = a^(b/d)", ctx)
        assert "Error" not in content
        assert "2000" in content

    def test_log_of_ratio_of_same_dimension_still_works(self, ctx, run_content):
        run_content("b = 10'kg", ctx)
        run_content("d = 5'kg", ctx)
        content = run_content("f = log(b/d)", ctx)
        assert content == r"f = \log\left(\frac{b}{d}\right) = 0.30103"

    def test_time_ratio_with_different_units_in_exp(self, ctx, run_content):
        # min/h: dimensionless, but the unit symbols only cancel by a
        # numeric factor (5 min / 30 h = 1/360).
        run_content("t1 = 5'min", ctx)
        run_content("t2 = 30'h", ctx)
        content = run_content("f = exp(t1/t2)", ctx)
        assert content.endswith("= 1.0028")

    def test_angle_units_are_dimensionless(self, ctx, run_content):
        run_content("phi = 30'deg", ctx)
        assert run_content("f = sin(phi)", ctx) == r"f = \sin\left(phi\right) = 0.5"

    def test_plain_numbers_unaffected(self, ctx, run_content):
        assert run_content("f = 2^3", ctx) == r"f = 2^{3} = 8"

    def test_unit_base_with_numeric_exponent_still_works(self, ctx, run_content):
        run_content("a = 5'm", ctx)
        assert run_content("f = a^2", ctx) == r"f = a^{2} = 25\,\mathrm{m}^{2}"

    def test_sqrt_and_abs_of_quantities_still_allowed(self, ctx, run_content):
        # Deliberately NOT in DIMENSIONLESS_ARGUMENT_FUNCTIONS.
        assert run_content("f = sqrt(9'm^2)", ctx) == r"f = \sqrt{9\,\mathrm{m}^{2}} = 3\,\mathrm{m}"
        assert run_content("g = abs(-3'kg)", ctx).endswith(r"3\,\mathrm{kg}")

    def test_matrix_power_unaffected(self, ctx, run_content):
        run_content("M = mat([[1,2],[3,4]])", ctx)
        # (matrix elements are rounded like scalars since 13.11.2026:
        # "22", no longer "22.0")
        assert r"15 & 22\end{matrix}" in run_content("f = M^2", ctx)

    def test_symbolic_formulas_with_unassigned_variables_still_work(self, ctx, run_content):
        # Same contract as for the addition check: nothing is known
        # about unassigned variables, so nothing may be flagged.
        assert run_content("f = a^b", ctx, symbolic_only=True) == "f = a^{b}"
        assert run_content("g = sin(y)", ctx) == r"g = \sin\left(y\right) = \sin\left(y\right)"

    def test_calculus_with_unassigned_variable_unaffected(self, ctx, run_content):
        content = run_content("f = integrate(sin(x),(x,0,pi))", ctx)
        assert content.endswith("= 2")

    def test_error_is_shown_as_error_line_via_engine(self):
        # End to end through evaluate_code(): the user sees a readable
        # error line, not garbled LaTeX (the original symptom).
        results = evaluate_code("a=5'm\nb=10'kg\nc=a^b\nf=log(b)")
        flat = [item["content"] for block in results for item in block]
        assert any("Error in line 3" in c and "Exponent must be dimensionless" in c for c in flat)
        assert any("Error in line 4" in c and "Argument of log() must be dimensionless" in c for c in flat)
        assert not any(r"\text{kg}" in c for c in flat)  # no more raw SymPy unit LaTeX


class TestAtan2DimensionMatching:
    def test_same_dimension_works(self, ctx, run_content):
        assert run_content("f = atan2(3'm, 4'm)", ctx).endswith("= 0.6435")

    def test_same_dimension_different_units_is_converted(self, ctx, run_content):
        # 3 m vs 400 cm is the same ratio 3:4 -- must not be computed
        # on the raw (unconverted) numbers.
        assert run_content("f = atan2(3'm, 400'cm)", ctx).endswith("= 0.6435")

    def test_different_dimension_raises(self, ctx, run):
        with pytest.raises(ValueError, match=r"Arguments of atan2\(\) must have the same dimension"):
            run("f = atan2(3'm, 4'kg)", ctx)


# ---------------------------------------------------------------------
# Units are shown smaller than numbers/variables (75%): every place that
# emits a unit wraps the COMPLETE unit in \engiunit{...} (see
# mathlib/units.py::wrap_unit_latex()). The macro itself is defined in
# templates/index.html (MathJax) and core/latex_export.py (.tex).
#
# The shared fixtures unwrap the marker (tests/conftest.py), so these
# tests use the raw variant to look at the marker itself.
# ---------------------------------------------------------------------
class TestUnitSizeMarker:
    @pytest.fixture
    def raw(self):
        from tests.conftest import eval_and_format_raw

        def _raw(line, ctx, symbolic_only=False):
            return eval_and_format_raw(line, ctx, symbolic_only)["content"]

        return _raw

    def test_bare_literal_result(self, ctx, raw):
        assert raw("m = 10'kg", ctx) == r"m = 10\,\engiunit{\mathrm{kg}}"

    def test_computed_result_and_input_side_are_both_wrapped(self, ctx, raw):
        raw("F = 7.5'kN | N", ctx)
        raw("L = 2.5'm", ctx)
        content = raw("M = F * L | kNm", ctx)
        assert content == r"M = F \cdot L = 18.75\,\engiunit{\mathrm{kNm}}"

    def test_input_side_quantity_is_wrapped(self, ctx, raw):
        # (A pure literal sum like "3'm + 2'm" shows only the value, see
        # _is_bare_literal_input() -- so a variable is used here to get
        # the raw formula shown on the input side.)
        raw("L = 2'm", ctx)
        content = raw("x = L + 3'm", ctx)
        assert content == (
            r"x = L + 3\,\engiunit{\mathrm{m}}"
            r" = 5\,\engiunit{\mathrm{m}}"
        )

    def test_whole_compound_unit_is_one_group(self, ctx, raw):
        # Fraction bar and exponent belong to the unit as a whole and
        # must scale with it -- one wrapper around all of it, not one
        # per \mathrm{...} atom.
        content = raw("k = 5'W/(m^2*K)", ctx)
        assert content.startswith(r"k = 5\,\engiunit{\frac{\mathrm{W}}{")
        assert content.count(r"\engiunit") == 1

    def test_zero_with_unit(self, ctx, raw):
        assert raw("w = 0'J/kg", ctx).endswith(r"0\,\engiunit{\frac{\mathrm{J}}{\mathrm{kg}}}")

    def test_degc_input_and_output(self, ctx, raw):
        content = raw("T = 110'degC", ctx)
        assert content == r"T = 110\,\engiunit{^\circ\mathrm{C}}"

    def test_angle_degree_sign_stays_full_size(self, ctx, raw):
        # A bare "^\\circ" is a symbol, not a unit abbreviation -- at 75%
        # it would shrink to an almost invisible dot.
        assert raw("phi = 30'deg", ctx) == r"phi = 30\,^\circ"

    def test_mixed_quantity_and_free_symbol(self, ctx, raw):
        raw("L = 2'm", ctx)
        content = raw("A = L * B", ctx)
        assert content.endswith(r"2\,\engiunit{\mathrm{m}} \cdot B")

    def test_sympy_fallback_unit_without_pretty_entry_is_wrapped(self, ctx, raw):
        # No PRETTY_UNITS entry -> generic base-unit display (since
        # 13.11.2026 in the \mathrm style of the tables, before that
        # SymPy's latex() with \text).
        raw("a = 5'm", ctx)
        content = raw("f = a^0.5", ctx)
        assert content.endswith(r"\engiunit{\mathrm{m}^{0.5}}")

    def test_numbers_variables_and_functions_are_never_wrapped(self, ctx, raw):
        raw("a = 5'm", ctx)
        raw("m = 3", ctx)
        assert r"\engiunit" not in raw("f = sin(2) + m^2", ctx)
        # A variable NAMED like a unit is still just a variable:
        content = raw("n = m * 2", ctx)
        assert r"\engiunit" not in content

    def test_dimensionless_result_has_no_empty_marker(self, ctx, raw):
        raw("b = 10'kg", ctx)
        raw("d = 5'kg", ctx)
        content = raw("q = b / d", ctx)
        assert content.endswith("= 2")
        assert r"\engiunit{}" not in content

    def test_all_markers_are_balanced_in_a_bigger_example(self):
        from tests.conftest import unwrap_unit_markup

        results = evaluate_code(
            "F = 7.5'kN | N\nL = 2.5'm\nM = F * L | kNm\nE = 210'GPa\n"
            "I = 1.8e-5'm^4\nsig = M / I * 0.1'm | MPa\nT = 20'degC\n"
        )
        for block in results:
            for item in block:
                content = item["content"]
                assert content.count("{") == content.count("}")
                assert r"\engiunit" not in unwrap_unit_markup(content)


# ---------------------------------------------------------------------
# Feature gap found by a colleague testing a real structural-mechanics
# example (cantilever beam): several units common in "technische
# Mechanik" were missing -- literal "'GPa" (E-modulus) wasn't a known
# unit at all, and "|m^4" (second moment of area) / "|kNm" (bending
# moment) weren't valid targets for the "|unit" display-conversion
# syntax, even though the underlying dimensions (Pa, m^4, N*m) were
# already supported individually.
# ---------------------------------------------------------------------
class TestMechanicalEngineeringUnits:
    def test_gpa_literal_and_pa_conversion(self, ctx, run_content):
        content = run_content("E = 210'GPa | Pa", ctx)
        assert content == r"E = 2.1\cdot 10^{11}\,\mathrm{Pa}"

    def test_m4_desired_unit_for_second_moment_of_area(self, ctx, run_content):
        run_content("b = 80'mm | m", ctx)
        run_content("h = 140'mm | m", ctx)
        content = run_content("I = (b * h^3) / 12 | m^4", ctx)
        assert content.endswith(r"\mathrm{m}^4")
        assert "1.8293" in content

    def test_nm_and_knm_moment_units(self, ctx, run_content):
        run_content("F = 7.5'kN | N", ctx)
        run_content("L = 2.5'm", ctx)
        content = run_content("M = F * L | kNm", ctx)
        assert content == r"M = F \cdot L = 18.75\,\mathrm{kNm}"

        content_nm = run_content("M2 = F * L | Nm", ctx)
        assert content_nm == r"M2 = F \cdot L = 1.875\cdot 10^{4}\,\mathrm{Nm}"

    def test_gpa_still_works_as_a_bare_quantity_without_conversion(self, ctx, run_content):
        # No explicit "|unit": bare_literal_unit_key() (mathlib/units.py)
        # makes a bare literal assignment keep its ENTERED unit as the
        # display unit automatically (same existing behavior as e.g.
        # "110'degC" staying degC) -- confirms adding "GPa" to
        # DESIRED_UNIT_MAP correctly plugged it into that existing
        # mechanism too, not just explicit "|GPa" conversions.
        content = run_content("E = 210'GPa", ctx)
        assert content == r"E = 210\,\mathrm{GPa}"


# ---------------------------------------------------------------------
# Bug found by a colleague in the same cantilever-beam example:
# plot(M(x_pos), x_pos, 0, 2.5) crashed with "Cannot convert expression
# to float" as soon as the plotted formula (M(x_pos) = F * (L - x_pos),
# F in N, L in m) contained unit-bearing quantities -- sp.lambdify()/
# numpy can't evaluate an expression that still has SymPy Quantity
# objects (N, m, ...) mixed in.
#
# Fix: mathlib.units.strip_units_for_plot() (called from
# core/engine.py's plot branch, on both the function and the bounds)
# converts to SI base units and substitutes the 7 atomic BASE_UNITS
# symbols with 1, leaving a plain-numeric expression in the plot
# variable. See that function's docstring for why it substitutes only
# BASE_UNITS and not the full UNIT_VALUES list (a real, verified 1000x
# scaling bug when it was tried the naive way).
#
# These tests go through core.engine.evaluate_code() (not just
# eval_line()) since that's where the plot branch -- and the fix --
# actually lives.
# ---------------------------------------------------------------------
class TestPlotWithUnits:
    def test_plot_with_unit_bearing_formula_no_longer_crashes(self):
        code = (
            "L = 2.5'm\n"
            "F = 7.5'kN | N\n"
            "M(x_pos) := F * (L - x_pos)\n"
            "plot(M(x_pos), x_pos, 0, 2.5)\n"
        )
        results = evaluate_code(code)
        plot_items = [
            item
            for block in results
            for item in block
            if item.get("type") == "plot"
        ]
        error_items = [
            item
            for block in results
            for item in block
            if item.get("type") == "latex" and "Error" in item.get("content", "")
        ]
        assert not error_items
        assert len(plot_items) == 1
        assert plot_items[0]["src"].startswith("data:image/png;base64,")

    def test_stripped_plot_values_match_expected_physical_magnitude(self):
        # Regression guard for the 1000x scaling bug mentioned above:
        # M(x_pos) = F * (L - x_pos) with F=7500 N, L=2.5 m must be
        # 18750 (N*m, in SI base units) at x_pos=0, not 18750000.
        import sympy as sp

        from mathlib.units import strip_units_for_plot

        ctx = EvaluationContext()
        ctx.eval_line("L = 2.5'm")
        ctx.eval_line("F = 7.5'kN | N")
        # "M(x_pos) = ..." is a function definition since 13.11.2026
        # (before: a variable literally named "M(x_pos)"); the plot
        # path expands the call with the current values of F and L.
        ctx.eval_line("M(x_pos) = F * (L - x_pos)")
        expr_num = ctx.resolve_plot_expression("M(x_pos)", "x_pos")

        stripped = strip_units_for_plot(expr_num)
        at_zero = sp.N(stripped.subs(sp.Symbol("x_pos"), 0))
        at_end = sp.N(stripped.subs(sp.Symbol("x_pos"), 2.5))

        assert abs(float(at_zero) - 18750.0) < 1e-6
        assert abs(float(at_end) - 0.0) < 1e-6

    def test_plot_without_units_is_unaffected(self):
        # Plain numeric formulas (no units at all) must keep working
        # exactly as before -- strip_units_for_plot() is a no-op for
        # them.
        code = "plot(x^2, x, -2, 2)\n"
        results = evaluate_code(code)
        plot_items = [
            item
            for block in results
            for item in block
            if item.get("type") == "plot"
        ]
        assert len(plot_items) == 1


# ---------------------------------------------------------------------
# Feature request from a colleague debugging session: a way to put an
# accent (dot, bar, hat, tilde) over a letter for variable names, e.g.
# Q-dot for a time derivative (rate of heat flow) -- distinct from the
# plain "Q".
#
# What was tried first: typing raw LaTeX directly as the variable name
# ("\dot{Q} = 5'W"). That LOOKED like it worked the first time (MathJax
# happily renders "\dot{Q}" since it's valid LaTeX on its own), but
# this was never a real, usable variable: core/context.py::eval_line()
# takes the left-hand side of "=" as a raw, unparsed string -- it never
# goes through the lexer at all, so "\dot{Q}" was accepted as a literal
# dict key and just echoed back through var_to_latex() unchanged
# (coincidentally valid-looking LaTeX). The FIRST time it was
# referenced on the right-hand side of another line, that side DOES go
# through the real lexer/parser, which has no notion of "\" or "{"/"}"
# -- hence the "Unexpected character" crash reported by the colleague.
#
# Fix: a dedicated, fully lexer-legal notation instead -- "Q__dot"
# (double underscore, to stay clearly distinct from the EXISTING
# single-underscore subscript syntax "Q_dot" -- literal text subscript
# "dot", completely unaffected/unchanged). Purely a rendering-layer
# addition in mathlib/units.py::var_to_latex() (the one central place
# every identifier -- variable definition or a reference inside a
# formula -- is rendered through, see rendering/latex_input.py) --
# "Q__dot" is already a perfectly ordinary, valid identifier as far as
# the lexer/parser/SymPy are concerned, so no grammar changes were
# needed, and the variable is fully usable (storable, referenceable in
# later formulas) from the start, unlike the raw-LaTeX attempt above.
# ---------------------------------------------------------------------
class TestAccentNotation:
    def test_dot_accent_can_be_defined_and_reused(self, ctx, run_content):
        # The exact scenario that was broken before: define once,
        # reference again on a later line.
        content1 = run_content("Q__dot = 5'W", ctx)
        assert content1 == r"\dot{Q} = 5\,\mathrm{W}"

        content2 = run_content("P = Q__dot * 2", ctx)
        assert content2 == r"P = \dot{Q} \cdot 2 = 10\,\mathrm{W}"

    def test_bar_hat_tilde_accents(self, ctx, run_content):
        assert run_content("Q__bar = 3", ctx) == r"\bar{Q} = 3"
        assert run_content("a__hat = 4", ctx) == r"\hat{a} = 4"
        assert run_content("v__tilde = 5", ctx) == r"\tilde{v} = 5"

    def test_accent_combined_with_plain_subscript(self, ctx, run_content):
        content = run_content("F__dot_max = 12'N", ctx)
        assert content == r"\dot{F}_{\text{max}} = 12\,\mathrm{N}"

    def test_accent_combined_with_brace_comma_subscript(self, ctx, run_content):
        # "Q__dot_{1,x}" -- the exact notation the user asked to
        # confirm works, combining the new accent syntax with the
        # EXISTING "name_{a,b}" comma-subscript feature
        # (_BRACE_SUBSCRIPT_RE/_COMMA_MARKER in mathlib/units.py).
        content = run_content("Q__dot_{1,x} = 7", ctx)
        assert content == r"\dot{Q}_{\text{1,x}} = 7"

    def test_accent_on_a_greek_letter_base(self, ctx, run_content):
        # Real (unicode) Greek letters are valid identifier characters
        # already -- omega-dot (angular acceleration) is a common
        # example in mechanics.
        content = run_content("ω__dot = 2", ctx)
        assert content == r"\dot{\omega} = 2"

    def test_plain_single_underscore_subscript_is_unaffected(self, ctx, run_content):
        # Regression guard: "Q_dot" (ONE underscore) must keep meaning
        # exactly what it always has -- a literal text subscript "dot"
        # -- and must NOT be mistaken for the new accent syntax.
        content = run_content("Q_dot = 9", ctx)
        assert content == r"Q_{\text{dot}} = 9"

    def test_unsupported_accent_word_falls_back_to_plain_subscript(self, ctx, run_content):
        # Only dot/bar/hat/tilde are recognized accents (by design, see
        # mathlib.units.ACCENT_MACROS) -- anything else after a double
        # underscore is just an ordinary (if unusual-looking) text
        # subscript, not an error.
        content = run_content("x__ddot = 1", ctx)
        assert content == r"x_{\text{ddot}} = 1"


# ---------------------------------------------------------------------
# Same root cause/fix pattern as TestAbsFunction/TestTanFunction above
# (see mathlib.functions.COMMON_EVAL_FUNCTIONS): "re"/"im" (real/
# imaginary part of a complex number) were missing from the function
# whitelist, discovered by a colleague working with the imaginary unit
# "ⅈ". Symptom was subtly different from the abs/tan case though: it
# wasn't just an unevaluated-looking placeholder ("re(3.0 + 2.0*i)") --
# SymPy's OWN latex() printer (the fallback path in
# core/formatter.py::_sympy_value_to_latex_via_own_parser(), used
# because an sp.Function('re')(...) placeholder can't round-trip
# through str()+our own parser) special-cases short, lowercase,
# undefined function names and prints them as "\re{...}"/"\im{...}" --
# NOT valid LaTeX/MathJax macros, so the result looked broken/garbled
# in the browser rather than just "obviously still symbolic". Adding
# "re"/"im" (and, for the same class of gap, "conjugate"/"arg") to the
# whitelist fixes both: they now actually compute a real value, so
# this broken fallback path is never even reached.
# ---------------------------------------------------------------------
class TestComplexNumberFunctions:
    def test_re_of_a_complex_number_is_evaluated(self, ctx, run_content):
        run_content("z = 3 + 2*ⅈ", ctx)
        content = run_content("re(z)", ctx)
        assert content == r"\operatorname{Re}\left(z\right) = 3"

    def test_im_of_a_complex_number_is_evaluated(self, ctx, run_content):
        run_content("z = 3 + 2*ⅈ", ctx)
        content = run_content("im(z)", ctx)
        assert content == r"\operatorname{Im}\left(z\right) = 2"

    def test_conjugate_is_evaluated(self, ctx, run_content):
        run_content("z = 3 + 2*ⅈ", ctx)
        content = run_content("conjugate(z)", ctx)
        assert "3.0 - 2.0" in content and r"\operatorname{conjugate}" in content

    def test_arg_is_evaluated(self, ctx, run_content):
        run_content("z = 3 + 2*ⅈ", ctx)
        content = run_content("arg(z)", ctx)
        assert r"\operatorname{arg}\left(z\right) = 0.588" in content

    def test_re_of_a_real_number_is_just_itself(self, ctx, run_content):
        content = run_content("re(5)", ctx)
        assert content.endswith("= 5")


class TestOhmInputEcho:
    r""""R = (100'Ohm) + ..." used to echo "\mathrm{Ohm}" on the input
    side but show Omega in the result."""

    def test_input_and_result_both_use_omega(self, ctx):
        from tests.conftest import eval_and_format

        ctx.eval_line("th = 20'degC")
        content = eval_and_format("R = (100'Ohm) + (0.04'Ohm/K) * th", ctx)["content"]
        assert r"\mathrm{Ohm}" not in content
        assert content.count(r"\mathrm{\Omega}") >= 2

    def test_desired_unit_ohm_shows_omega(self, ctx):
        from tests.conftest import eval_and_format

        content = eval_and_format("y = 5'Ohm | Ohm", ctx)["content"]
        assert r"\mathrm{Ohm}" not in content


class TestEpsilonRendering:
    def test_epsilon_uses_varepsilon(self, ctx, run_content):
        # \epsilon renders as the lunate "ϵ" (Euro-like) in TeX/MathJax;
        # the usual curly ε is \varepsilon.
        content = run_content("ε = 0.5", ctx)
        assert r"\varepsilon" in content
        assert r"\epsilon" not in content.replace(r"\varepsilon", "")


class TestZeroWithUnitInAddition:
    """0'm collapses to a plain 0 in SymPy; it must not trigger the
    incompatible-units error when added to / subtracted from a real
    quantity."""

    def test_zero_length_plus_length(self, ctx, run_content):
        run_content("z_1 = 0'm", ctx)
        run_content("z_2 = 15'm", ctx)
        content = run_content("dz = z_1 + z_2", ctx)
        assert "Error" not in content
        assert content.endswith(r"= 15\,\mathrm{m}")

    def test_length_minus_zero_length(self, ctx, run_content):
        run_content("a = 0'm", ctx)
        content = run_content("b = a - 3'm", ctx)
        assert "Error" not in content
        assert content.endswith(r"= -3\,\mathrm{m}")

    def test_zero_degC_is_not_a_plain_zero(self, ctx, run_content):
        # 0 degC = 273.15 K keeps its dimension, so mismatches still fail.
        run_content("t = 0'degC", ctx)
        with pytest.raises(ValueError, match="incompatible units"):
            run_content("u = t + 5'm", ctx)

    def test_nonzero_number_plus_unit_still_errors(self, ctx, run_content):
        with pytest.raises(ValueError, match="incompatible units"):
            run_content("x = 5 + 3'kg", ctx)


class TestGenericDesiredUnits:
    """'| unit' accepts any compound of known units, not only the fixed
    DESIRED_UNIT_MAP entries."""

    def test_mass_flow_g_per_h(self, ctx, run_content):
        content = run_content("m = 5'kg/s | g/h", ctx)
        assert content == r"m = 1.8\cdot 10^{7}\,\frac{\mathrm{g}}{\mathrm{h}}"

    def test_tonnes_per_day(self, ctx, run_content):
        content = run_content("x = 3'kg/s | to/d", ctx)
        assert content == r"x = 259.2\,\frac{\mathrm{t}}{\mathrm{d}}"

    def test_speed_conversion(self, ctx, run_content):
        content = run_content("v = 36'km/h | m/s", ctx)
        assert content == r"v = 10\,\frac{\mathrm{m}}{\mathrm{s}}"

    def test_entropy_unit(self, ctx, run_content):
        content = run_content("c = 5'J/K | kJ/K", ctx)
        assert content == r"c = 0.005\,\frac{\mathrm{kJ}}{\mathrm{K}}"

    def test_product_unit(self, ctx, run_content):
        content = run_content("x = 2'kg*m^2 | g*cm^2", ctx)
        assert content.endswith(r"\mathrm{g}\,\mathrm{cm}^{2}")

    def test_incompatible_dimension_errors(self, ctx, run_content):
        with pytest.raises(ValueError, match="not compatible"):
            run_content("x = 3'm | km/h", ctx)

    def test_unknown_unit_errors(self, ctx, run_content):
        with pytest.raises(ValueError, match="Unknown desired unit"):
            run_content("x = 3'kg | foo", ctx)

    def test_degC_inside_compound_is_rejected(self, ctx, run_content):
        with pytest.raises(ValueError):
            run_content("x = 3'm | degC/s", ctx)

    def test_fixed_table_entries_unchanged(self, ctx, run_content):
        assert run_content("x = 3'h | min", ctx) == r"x = 180\,\mathrm{min}"


class TestJoulePerKelvinDisplay:
    def test_joule_per_kelvin_shown_as_unit(self, ctx, run_content):
        content = run_content("c = 5'J/K", ctx)
        assert content == r"c = 5\,\frac{\mathrm{J}}{\mathrm{K}}"

    def test_entropy_times_temperature_gives_joule(self, ctx, run_content):
        run_content("S = 3'J/K", ctx)
        run_content("T = 2'K", ctx)
        assert run_content("Q = S*T", ctx).endswith(r"= 6\,\mathrm{J}")


class TestTextKeepsSpaceRuns:
    """Several spaces / leading spaces in comments and text lines must
    survive (plain \\text{} collapses them in MathJax and LaTeX)."""

    def test_helper_keeps_runs_and_edges(self):
        from mathlib.units import text_to_latex
        assert text_to_latex("a  b") == r"\text{a}\ \ \text{b}"
        assert text_to_latex("   [1]") == r"\ \ \ \text{[1]}"
        assert text_to_latex("a b") == r"\text{a b}"
        assert text_to_latex("x ", "textbf") == r"\textbf{x}\ "
        assert text_to_latex("") == r"\text{}"

    def test_comment_with_leading_spaces_in_engine(self):
        from core.engine import evaluate_code
        results = evaluate_code("L = 3 ;'      [1]'")
        content = results[0][0]["content"]
        assert content.endswith(r"\ \ \ \ \ \ \text{[1]}")

    def test_special_characters_still_escaped(self):
        from mathlib.units import text_to_latex
        assert text_to_latex("50%  off") == r"\text{50\%}\ \ \text{off}"


class TestNamesInListsOfSolutions:
    """Variables in several solutions look like everywhere else."""

    @pytest.mark.parametrize("name, latex", [
        ("F_max", r"F_{\text{max}}"),
        ("F_{a,b}", r"F_{\text{a,b}}"),       # was F^{calcpad b}_{a comma}
        ("ω_d", r"\omega_{\text{d}}"),
        ("Q__dot_max", r"\dot{Q}_{\text{max}}"),
    ])
    def test_list(self, name, latex):
        from core.engine import evaluate_code

        content = evaluate_code(f"L =: solve(Eq(x^2, {name}), x)\n")[-1][0]["content"]
        assert content == rf"L = \left[ - \sqrt{{{latex}}}, \  \sqrt{{{latex}}}\right]"

    def test_system(self):
        from core.engine import evaluate_code

        content = evaluate_code("L =: solve([Eq(x + y, F_max), Eq(x - y, ω_d)], [x, y])\n")[-1][0]["content"]
        assert content.count(r"F_{\text{max}}") == 2 and content.count(r"\omega_{\text{d}}") == 2
