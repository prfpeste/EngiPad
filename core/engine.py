import re

import sympy as sp

from core.context import EvaluationContext, split_top_level
from core.formatter import (
    format_computation_result,
    merge_latex_items,
    render_error_item,
    render_plain_text_item,
)
from core.images import parse_picture_call
from parsing.ast_nodes import Identifier
from parsing.parser import parse
from mathlib.units import UNIT_VALUES, normalize_identifiers, strip_units_for_plot


def _create_plot(*args, **kwargs):
    """mathlib.plotting.create_plot(), imported on the first plot only:
    it loads matplotlib and NumPy, which most sheets never need (faster
    start of the desktop version; the web version cannot have them in
    its start-up memory snapshot)."""
    from mathlib.plotting import create_plot

    return create_plot(*args, **kwargs)


def _create_state_plot(**options):
    """mathlib.state_plot.create_state_plot(), imported when needed, for
    the same reason."""
    from mathlib.state_plot import AxisData, create_state_plot

    axes = {name: AxisData(**options.pop(name)) for name in ("x", "y")}
    return create_state_plot(**axes, **options)


sp.init_printing()

# The first page starts with an empty sheet (no example; since 18.11.2026).
DEFAULT_INPUT = ""


# A line that looks like the start of a new statement ("name = ...",
# "name := ...", a text line, a comment, plot/picture): an expression
# with an open bracket is NOT continued into such a line, so a forgotten
# ")" stays an error of its own line instead of swallowing the lines
# below it.
# "log=y, closed=yes)" in a line of its own continues a plot_xy(...).
_PLOT_XY_OPTION_RE = re.compile(r"^\s*(?:log|closed|labels)\s*=")

_NEW_STATEMENT_RE = re.compile(
    r"""^\s*(?:
        [^\W\d]\w*(?:_\{[^}]*\})?\s*
            (?:\([^()]*\)\s*)?(?::=|=)           # assignment / f(x) = ...
      | ["'\#]                                    # text line / comment
      | (?:plot|plot_xy|picture)\s*\(
    )""",
    re.VERBOSE,
)


def _open_bracket_depth(text: str) -> int:
    """Number of brackets that are still open at the end of `text`
    (text inside "..." is ignored, like in split_top_level())."""
    depth = 0
    in_quote = False
    for char in text:
        if char == '"':
            in_quote = not in_quote
        elif in_quote:
            continue
        elif char in "([{":
            depth += 1
        elif char in ")]}":
            depth = max(0, depth - 1)
    return depth


def _continues(text: str) -> bool:
    """True if the statement at the end of `text` goes on in the next
    line: a bracket is still open, or the line ends with a backslash.
    Text lines and comments never continue."""
    parts = split_top_level(text, ";")
    if not parts:
        return False
    last = parts[-1].strip()
    if last[:1] in ("#", '"', "'"):
        return False
    return last.endswith("\\") or _open_bracket_depth(last) > 0


def join_continued_lines(user_input: str) -> list[tuple[int, str]]:
    """(number of the first physical line, text) of each LOGICAL line,
    see _logical_lines()."""
    return [(first, text) for first, _last, text in _logical_lines(user_input)]


def _logical_lines(user_input: str) -> list[tuple[int, int, str]]:
    """Splits the input into LOGICAL lines.

    A statement may run over several lines while a bracket is open --
    made for matrices:

        C = mat([
          [1, 2],
          [3, 4]])

    A backslash at the end of a line continues it as well. The
    continuation stops at an empty line, at the end of the input and at
    a line that starts a new statement (_NEW_STATEMENT_RE); what was
    collected so far is then evaluated as it is (and reports its syntax
    error). Lines without an open bracket are passed through unchanged,
    so every old input behaves exactly as before.

    Returns (first, last, text): the numbers of the first and the last
    physical line (from 1) and the joined text.
    """
    lines = user_input.splitlines()
    logical = []
    i = 0
    while i < len(lines):
        line_no = i + 1
        text = lines[i]
        i += 1
        while _continues(text):
            explicit = text.rstrip().endswith("\\")
            at_end = i >= len(lines) or not lines[i].strip()
            is_option = not at_end and text.lstrip().startswith("plot_xy(") and _PLOT_XY_OPTION_RE.match(lines[i])
            if at_end or (not explicit and not is_option and _NEW_STATEMENT_RE.match(lines[i])):
                if explicit:
                    text = text.rstrip()[:-1]  # dangling "\", nothing follows
                break
            text = text.rstrip()
            if explicit:
                text = text[:-1].rstrip()
            text = f"{text} {lines[i].strip()}"
            i += 1
        logical.append((line_no, i, text))
    return logical


def _split_result_only(stripped: str) -> tuple[bool, str]:
    """"C =: expr" shows only "C = value" (no echo of the formula) --
    the counterpart of ":=" (formula only). Returns (True, "C = expr")
    for such a line, else (False, stripped)."""
    idx = stripped.find("=")
    if idx > 0 and stripped[idx + 1:idx + 2] == ":" and stripped[idx + 2:idx + 3] != ":" \
            and stripped[idx - 1] != ":" and stripped[:idx].strip():
        return True, stripped[:idx + 1] + stripped[idx + 2:]
    return False, stripped


# "name(" at the start of a statement, for line_handlers
_HANDLER_CALL_RE = re.compile(r"^([^\W\d]\w*)\(")


def evaluate_code(user_input: str, rel_tol: float = 1e-4, image_names=None, line_handlers=None):
    return evaluate_lines(user_input, rel_tol, EvaluationContext(), image_names, line_handlers)


def evaluate_lines(user_input: str, rel_tol: float, ctx: EvaluationContext, image_names=None,
                   line_handlers=None):
    """Evaluates the lines of ONE sheet with the given context (the
    workbook evaluation in core/workbook.py passes a context that can
    resolve references to other sheets).

    image_names: names of the images that are loaded (for picture(...)
    lines). None = unknown, then picture() lines are not checked against
    a list (the image data never travels with the calculation, see
    core/images.py).

    line_handlers: optional {name: handler} for additional kinds of
    statements, like plot(...) and picture(...) here. A statement
    "name(...)" with a registered name is passed to
    handler(statement, line_no, ctx), which returns one result item (a
    dict like {"type": ..., ...}) or a list of them; an exception becomes
    the usual "Error in line n". plot and picture cannot be replaced.
    None (the default): no additional statements -- the names stay what
    they are (unknown functions). Passed explicitly, not registered
    globally: every calculation of the server runs in a process of its
    own (core/safe_runner.py), where a registration would be lost."""
    results = []

    for line_no, last_line, raw_line in _logical_lines(user_input):
        parts = split_top_level(raw_line, ";")

        if not parts:
            results.append(merge_latex_items([{"type": "spacer"}], (line_no, last_line)))
            continue

        block_items = []

        for part in parts:
            stripped = part.strip()

            if not stripped or stripped.startswith("#"):
                continue

            if stripped.startswith('"') and stripped.endswith('"') and len(stripped) >= 2:
                block_items.append(render_plain_text_item(stripped[1:-1], bold=True))
                continue

            if stripped.startswith("'") and stripped.endswith("'") and len(stripped) >= 2:
                block_items.append(render_plain_text_item(stripped[1:-1], bold=False))
                continue

            if stripped.startswith("picture(") and stripped.endswith(")"):
                try:
                    spec = parse_picture_call(stripped)
                    if image_names is not None and spec["name"] not in image_names:
                        raise ValueError(
                            f"Image '{spec['name']}' is not loaded. "
                            "Use the 'Insert image' button to add it."
                        )
                    block_items.append({"type": "image", **spec})
                except Exception as exc:
                    block_items.append(render_error_item(f"Error in line {line_no}: {stripped}", exc))
                continue

            if stripped.startswith("plot_xy("):
                try:
                    block_items.append({
                        "type": "plot",
                        "src": _create_state_plot(**ctx.parse_plot_xy_call(stripped)),
                    })
                except Exception as exc:
                    block_items.append(render_error_item(f"Error in line {line_no}: {stripped}", exc))
                continue

            if stripped.startswith("plot(") and stripped.endswith(")"):
                try:
                    args = ctx.parse_plot_call(stripped)
                    var_name = normalize_identifiers(args[1].strip())
                    if not isinstance(parse(var_name), Identifier):
                        raise ValueError(
                            "plot(f, x, ...): the second argument must be a variable name."
                        )
                    func_expr = ctx.resolve_plot_expression(args[0], var_name)
                    var_symbol = ctx.variable_symbol(var_name)
                    x_min = ctx.eval_plot_bound(args[2]) if len(args) >= 3 else -10
                    x_max = ctx.eval_plot_bound(args[3]) if len(args) >= 4 else 10

                    # Entdimensionieren: a formula built from unit-
                    # bearing quantities (e.g. "F * (L - x_pos)" with F
                    # in N and L in m) can't be lambdify()'d/plotted as
                    # is -- matplotlib/numpy need plain floats. See
                    # mathlib.units.strip_units_for_plot() for the
                    # reasoning; bounds are stripped the same way in
                    # case they were given with a unit too (e.g.
                    # "plot(f, x, 0'm, 2.5'm)").
                    had_units = hasattr(func_expr, "has") and func_expr.has(*UNIT_VALUES)
                    func_expr = strip_units_for_plot(func_expr)
                    x_min = strip_units_for_plot(x_min)
                    x_max = strip_units_for_plot(x_max)

                    block_items.append({
                        "type": "plot",
                        "src": _create_plot(
                            func_expr, var_symbol, x_min, x_max,
                            note="values in SI base units" if had_units else None,
                        ),
                    })
                except Exception as exc:
                    block_items.append(render_plain_text_item(f'Error while plotting: {exc}'))
                continue

            if line_handlers and stripped.endswith(")"):
                call = _HANDLER_CALL_RE.match(stripped)
                handler = line_handlers.get(call.group(1)) if call else None
                if handler is not None:
                    try:
                        produced = handler(stripped, line_no, ctx)
                        block_items.extend(produced if isinstance(produced, list) else [produced])
                    except Exception as exc:
                        block_items.append(render_error_item(f"Error in line {line_no}: {stripped}", exc))
                    continue

            try:
                symbolic_only = False
                line_for_eval = stripped

                result_only = False

                if ":=" in stripped:
                    symbolic_only = True
                    line_for_eval = stripped.replace(":=", "=", 1)
                else:
                    result_only, line_for_eval = _split_result_only(stripped)

                var, raw_expr, expr_sym, expr_num, val, desired_unit = ctx.eval_line(line_for_eval)

                if ctx.last_assumption:
                    # "assume(T > 0)": shown as "assume: T > 0".
                    block_items.append({"type": "latex", "content": ctx.last_assumption})
                    continue

                if ctx.last_definition:
                    # "f(x) = ...": a definition shows its formula only.
                    symbolic_only, result_only = True, False

                if expr_sym is None or val is None:
                    continue

                block_items.append(
                    format_computation_result(
                        var=var,
                        raw_expr=raw_expr,
                        expr_sym=expr_sym,
                        val=val,
                        desired_unit=desired_unit,
                        symbolic_only=symbolic_only,
                        result_only=result_only,
                        ctx=ctx,
                        rel_tol=rel_tol,
                    )
                )
            except Exception as exc:
                block_items.append(render_error_item(f"Error in line {line_no}: {stripped}", exc))

        if block_items:
            results.append(merge_latex_items(block_items, (line_no, last_line)))

    return results
