"""plot_xy(x, y, Fluid, log=, closed=, labels=): points of two vectors,
state diagrams with the saturation curve (15.12.2026)."""
import base64
import math

import matplotlib
import numpy as np
import pytest

matplotlib.use("Agg")

from matplotlib.axes import Axes  # noqa: E402

from core.engine import evaluate_code  # noqa: E402
from mathlib.fluids import _coolprop  # noqa: E402

try:
    _coolprop()
    HAS_COOLPROP = True
except ValueError:
    HAS_COOLPROP = False
needs_coolprop = pytest.mark.skipif(not HAS_COOLPROP, reason="CoolProp not installed")

PLANK = """h_1=401.4'kJ/kg ; h_2=416.3'kJ/kg ; h_3=241.5'kJ/kg ; h_4=h_3 | kJ/kg
p_u = prop(p, T, 5'degC, x, 1, R134a) | bar
p_o = prop(p, T, 30'degC, x, 1, R134a) | bar
"""


class Drawing:
    """What was drawn: lines [(x, y, style, color)], points, labels, axis texts."""

    def __init__(self):
        self.lines, self.points, self.labels, self.axes = [], None, [], None

    @property
    def dashed(self):
        return [(x, y) for x, y, style, _color in self.lines if style == "--"]

    @property
    def curve(self):
        gray = [(x, y) for x, y, _style, color in self.lines if color == "0.6"]
        return gray[0] if gray else None

    @property
    def styles(self):
        """"-" (calculated) or "--" of the joining lines, in order."""
        return [style for _x, _y, style, color in self.lines if color != "0.6"]

    def joining(self, number):
        return [(x, y) for x, y, _style, color in self.lines if color != "0.6"][number - 1]


@pytest.fixture
def draw(monkeypatch):
    def run(code):
        drawing = Drawing()
        plot, annotate = Axes.plot, Axes.annotate

        def record_plot(self, x, y, *args, **kwargs):
            drawing.axes = self
            style = args[0] if args else "-"
            if style == "o":
                drawing.points = (np.asarray(x), np.asarray(y))
            else:
                drawing.lines.append((np.asarray(x), np.asarray(y), style, kwargs.get("color")))
            return plot(self, x, y, *args, **kwargs)

        def record_text(self, text, *args, **kwargs):
            drawing.labels.append(text)
            return annotate(self, text, *args, **kwargs)

        monkeypatch.setattr(Axes, "plot", record_plot)
        monkeypatch.setattr(Axes, "annotate", record_text)
        item = evaluate_code(code)[-1][-1]
        assert item["type"] == "plot", item
        head, data = item["src"].split(",", 1)
        assert head == "data:image/png;base64" and base64.b64decode(data).startswith(b"\x89PNG")
        return drawing

    return run


def error(code):
    item = evaluate_code(code)[-1][-1]
    assert item["type"] == "latex", "a plot, no error"
    return item["parts"][0]["text"].split(" -- ", 1)[1]


class TestPointsAndUnits:
    def test_values_in_the_requested_units(self, draw):
        d = draw("plot_xy(vec(100'kJ/kg, 0.2'MJ/kg) | kJ/kg, vec(1'bar, 300'kPa) | bar)\n")
        assert d.points[0] == pytest.approx([100, 200]) and d.points[1] == pytest.approx([1, 3])
        assert d.axes.get_xlabel() == r"$h$ in $\mathrm{kJ}/\mathrm{kg}$"
        assert d.axes.get_ylabel() == r"$p$ in $\mathrm{bar}$"

    def test_degrees_celsius(self, draw):
        d = draw("plot_xy(vec(1, 2)'kJ/(kg*K) | kJ/(kg*K), vec(293.15, 373.15)'K | degC)\n")
        assert d.points[1] == pytest.approx([20, 100])
        assert d.axes.get_ylabel() == "$T$ in °C"

    def test_typed_unit_of_a_vector_stays_without_a_request(self, draw):
        d = draw("plot_xy(vec(1, 2)'min, vec(20, 30)'degC)\n")
        assert d.points[0] == pytest.approx([1, 2]) and d.points[1] == pytest.approx([20, 30])

    def test_names_of_vectors_label_the_axes(self, draw):
        d = draw("t = vec(0, 1, 2)'s\nF_N = vec(0, 2, 5)'kN\nplot_xy(t, F_N | kN)\n")
        assert d.axes.get_xlabel() == r"$t$ in $\mathrm{s}$"
        assert d.axes.get_ylabel() == r"$F_{\mathrm{N}}$ in $\mathrm{kN}$"

    def test_plain_numbers_and_one_point(self, draw):
        d = draw("plot_xy(vec(1, 2, 3), vec(4, 4, 4))\n")
        assert d.axes.get_xlabel() == "" and d.labels == ["1", "2", "3"]
        assert draw("plot_xy(3, 4)\n").labels == ["1"]

    def test_over_several_lines(self, draw):
        d = draw("plot_xy(vec(1, 2),\n  vec(3, 4),\n  log=y,\n  closed=yes)\n")
        assert d.axes.get_yscale() == "log"


class TestOptions:
    def test_closed(self, draw):
        x_y = "vec(1, 2, 2), vec(1, 1, 2)"
        assert len(draw(f"plot_xy({x_y})\n").dashed) == 2
        assert len(draw(f"plot_xy({x_y}, closed=no)\n").dashed) == 2
        closed = draw(f"plot_xy({x_y}, closed=yes)\n").dashed
        assert len(closed) == 3 and list(closed[-1][0]) == [2, 1]

    @pytest.mark.parametrize("log, scales", [("x", ("log", "linear")), ("y", ("linear", "log")), ("xy", ("log", "log"))])
    def test_log(self, draw, log, scales):
        axes = draw(f"plot_xy(vec(1, 200), vec(3, 40), log={log})\n").axes
        assert (axes.get_xscale(), axes.get_yscale()) == scales

    def test_labels(self, draw):
        code = "plot_xy(vec(1, 2, 3, 4), vec(1, 2, 2, 1)%s)\n"
        assert draw(code % "").labels == ["1", "2", "3", "4"]
        assert draw(code % ", labels=\"1, 2', 2'', A$B$\"").labels == ["1", "2'", "2''", "A$B$"]
        assert draw(code % ", labels=no").labels == []
        assert draw(code % ', labels="1, , , 4"').labels == ["1", "4"]

    def test_points_in_the_same_place_share_a_label(self, draw):
        assert draw("plot_xy(vec(1, 1.0001, 5), vec(1, 1.0001, 5))\n").labels == ["1, 2", "3"]

    def test_many_points_have_no_numbers(self, draw):
        values = ", ".join(str(n) for n in range(1, 31))
        assert draw(f"plot_xy(vec({values}), vec({values}))\n").labels == []


class TestJoiningLines:
    def test_isobar_of_an_ideal_gas_in_the_t_s_diagram(self, draw):
        # c_p = 1 kJ/(kg K): s2 - s1 = c_p ln(T2/T1)
        ds = math.log(900 / 300)
        x, y = draw(f"plot_xy(vec(1, {1 + ds})'kJ/(kg*K), vec(300, 900)'K)\n").dashed[0]
        assert y == pytest.approx(300 * np.exp(x - 1), rel=1e-6)

    def test_celsius_axis_gives_the_same_curve(self, draw):
        x, y = draw("plot_xy(vec(1, 2)'kJ/(kg*K), vec(26.85, 626.85)'degC)\n").dashed[0]
        assert y + 273.15 == pytest.approx(300 * 3 ** (x - 1), rel=1e-6)

    def test_polytrope_in_the_p_v_diagram(self, draw):
        x, y = draw(f"plot_xy(vec(0.8, 0.1)'m^3/kg, vec(1, {8 ** 1.4})'bar)\n").dashed[0]
        assert y * x ** 1.4 == pytest.approx(0.8 ** 1.4, rel=1e-6)

    @pytest.mark.parametrize("axes", [
        "vec(1, 2)'kJ/(kg*K), vec(900, 300)'K",          # turbine with losses
        "vec(1, 1)'kJ/(kg*K), vec(300, 900)'K",
        "vec(1, 2)'kJ/(kg*K), vec(300, 900)'kJ/kg",      # h-s: no curve, see state_plot.py
        "vec(100, 200)'kJ/kg, vec(1, 5)'bar",
        "vec(0.1, 0.2)'m^3/kg, vec(3, 3)'bar",
    ])
    def test_everything_else_is_straight(self, draw, axes):
        assert len(draw(f"plot_xy({axes})\n").dashed[0][0]) == 2


@needs_coolprop
class TestSaturationCurve:
    def test_plank_process(self, draw):
        d = draw(PLANK + "plot_xy(vec(h_1, h_2, h_3, h_4) | kJ/kg, vec(p_u, p_o, p_o, p_u) | bar,"
                         " R134a, log=y, closed=yes)\n")
        assert d.points[1] == pytest.approx([3.4966, 7.702, 7.702, 3.4966], rel=1e-4)
        assert d.styles == ["--", "-", "-", "-"]                        # h_2 is not isentropic
        h, p = d.curve
        assert p.max() == pytest.approx(40.59, rel=1e-3)               # critical pressure
        k = int(np.argmax(p))
        # boiling and dew curve at 7.702 bar = h' and h'' at 30 degC
        assert np.interp(7.702, p[:k], h[:k]) == pytest.approx(241.72, abs=0.5)
        assert np.interp(7.702, p[:k:-1], h[:k:-1]) == pytest.approx(414.8, abs=0.5)
        low, high = d.axes.get_ylim()
        assert 1 < low < 3.4 and 41 < high < 80                        # not down to the triple point

    def test_water_t_s(self, draw):
        d = draw("plot_xy(vec(0.5, 6.6)'kJ/(kg*K), vec(33, 500)'degC, Water)\n")
        s, t = d.curve
        assert t.max() == pytest.approx(373.946, abs=1e-2) and t.min() == pytest.approx(0.01, abs=0.01)
        assert s[-1] == pytest.approx(9.155, abs=0.01)

    def test_specific_volume(self, draw):
        v, _p = draw("plot_xy(vec(0.01, 2)'m^3/kg, vec(10, 1)'bar, Water, log=xy)\n").curve
        assert v[0] == pytest.approx(0.0010002, rel=1e-3) and v[-1] == pytest.approx(205.99, rel=1e-3)

    @pytest.mark.parametrize("axes", [
        "vec(6.9, 7.8)'kJ/(kg*K), vec(20, 1000)'degC", "vec(6.9, 7.8)'kJ/(kg*K), vec(420, 1300)'kJ/kg",
        "vec(420, 1300)'kJ/kg, vec(1, 10)'bar", "vec(0.8, 0.3)'m^3/kg, vec(1, 10)'bar",
    ])
    def test_no_curve_for_air_far_above_it(self, draw, axes):
        assert draw(f"plot_xy({axes}, Air)\n").curve is None

    @pytest.mark.parametrize("fluid", ["Air", "Ammonia", "CO2", "Propane", "R1234yf", "R410A", "Nitrogen", "nButane"])
    def test_other_fluids(self, draw, fluid):
        d = draw(f"plot_xy(vec(0.1, 0.2)'kJ/(kg*K), vec(-200, -190)'degC, {fluid})\n")
        assert len(d.curve[0]) > 60 and np.isfinite(d.curve).all()

    def test_is_quick(self):
        import time

        code = PLANK + "plot_xy(vec(h_1, h_2) | kJ/kg, vec(p_u, p_o) | bar, R134a)\n"
        evaluate_code(code)                     # imports
        from mathlib.state_plot import _saturation_curve
        _saturation_curve.cache_clear()
        start = time.perf_counter()
        evaluate_code(code)
        assert time.perf_counter() - start < 2


STEAM = """p_1 = 0.05'bar ; p_2 = 80'bar ; T_3 = 500'degC
T_1 = prop(T, p, p_1, x, 0, Water) ; h_1 = prop(h, p, p_1, x, 0, Water) ; s_1 = prop(s, p, p_1, x, 0, Water)
T_2 = prop(T, p, p_2, s, s_1, Water) ; h_2 = prop(h, p, p_2, s, s_1, Water)
h_3 = prop(h, p, p_2, T, T_3, Water) ; s_3 = prop(s, p, p_2, T, T_3, Water)
h_4 = h_3 - 0.87*(h_3 - prop(h, p, p_1, s, s_3, Water)) ; s_4 = prop(s, p, p_1, h, h_4, Water)
"""


@needs_coolprop
class TestChangesOfState:
    """Solid lines: what stays constant between two points is recognized
    from the two axes and the fluid, and calculated with CoolProp."""

    def test_steam_cycle_t_s(self, draw):
        d = draw(STEAM + "plot_xy(vec(s_1, s_1, s_3, s_4) | kJ/(kg*K), vec(T_1, T_2, T_3, T_1) | degC,"
                         " Water, closed=yes)\n")
        assert d.styles == ["-", "-", "--", "-"]        # the turbine has losses
        s, t = d.joining(2)
        boiling = [k for k in range(len(t)) if t[k] == pytest.approx(295.01, abs=0.01)]
        # exactly from the boiling to the dew curve, no bend cut off
        assert s[boiling[0]] == pytest.approx(3.2081, abs=1e-3)
        assert s[boiling[-1]] == pytest.approx(5.745, abs=1e-3)
        assert (s[0], t[0], s[-1], t[-1]) == pytest.approx((0.4762, 33.07, 6.7266, 500), rel=1e-4)

    def test_steam_cycle_h_s_is_quick_and_right(self, draw):
        import time

        from mathlib.state_plot import _Fluid

        # CoolProp itself takes about 1 s for this liquid
        start = time.perf_counter()
        water = _Fluid("Water")
        state = water.state(h=145770.0, s=476.2)
        assert time.perf_counter() - start < 0.5
        assert state["T"] == pytest.approx(273.15 + 33.07, abs=0.05) and state["p"] == pytest.approx(80e5, rel=0.02)
        d = draw(STEAM + "plot_xy(vec(s_1, s_1, s_3, s_4) | kJ/(kg*K), vec(h_1, h_2, h_3, h_4) | kJ/kg,"
                         " Water, closed=yes)\n")
        assert d.styles == ["-", "-", "--", "-"]

    @pytest.mark.parametrize("fluid, h, s", [("Water", 2.2e6, 7e3), ("Water", 3.4e6, 6.7e3), ("R134a", 2.6e5, 1200), ("Air", 9e5, 5e3),
                                             ("CO2", 3e5, 1400), ("Ammonia", 9e5, 4e3), ("Nitrogen", 5e4, 3500)])
    def test_state_from_h_and_s(self, fluid, h, s):
        from mathlib.state_plot import _Fluid

        state = _Fluid(fluid).state(h=h, s=s)
        assert state["p"] == pytest.approx(_coolprop().PropsSI("P", "H", h, "S", s, fluid), rel=1e-5)

    def test_rounded_values_on_the_boiling_curve(self, draw):
        # h_3 = 241.5 (exact: 241.72) puts point 3 a little beside the curve
        d = draw(PLANK + "s_1 = prop(s, p, p_u, h, h_1, R134a) ; s_2 = prop(s, p, p_o, h, h_2, R134a)\n"
                         "s_3 = prop(s, p, p_o, h, h_3, R134a) ; s_4 = prop(s, p, p_u, h, h_4, R134a)\n"
                         "T_2 = prop(T, p, p_o, h, h_2, R134a)\n"
                         "plot_xy(vec(s_1, s_2, s_3, s_4) | kJ/(kg*K), vec(278.15'K, T_2, 303.15'K, 278.15'K) | degC,"
                         " R134a, closed=yes)\n")
        assert d.styles == ["--", "-", "-", "-"]
        assert d.joining(2)[1].min() == pytest.approx(30, abs=0.1)

    def test_joule_and_otto_with_air(self, draw):
        d = draw("p_1 = 1'bar ; p_2 = 10'bar ; s_1 = prop(s, p, p_1, T, 293'K, Air) ; s_3 = prop(s, p, p_2, T, 1273'K, Air)\n"
                 "T_2 = prop(T, p, p_2, s, s_1, Air) ; T_4 = prop(T, p, p_1, s, s_3, Air)\n"
                 "plot_xy(vec(s_1, s_1, s_3, s_3), vec(293'K, T_2, 1273'K, T_4), Air, closed=yes)\n")
        assert d.styles == ["-"] * 4 and d.curve is None
        s, t = d.joining(2)
        props = _coolprop().PropsSI
        assert [props("P", "T", a, "S", b, "Air") for a, b in zip(t, s)] == pytest.approx([10e5] * len(t), rel=1e-5)

        d = draw("v_1 = 0.85'm^3/kg ; v_2 = v_1/9 ; s_1 = prop(s, p, 1'bar, rho, 1/v_1, Air)\n"
                 "p_2 = prop(p, rho, 1/v_2, s, s_1, Air) ; s_3 = prop(s, p, 45'bar, rho, 1/v_2, Air)\n"
                 "p_4 = prop(p, rho, 1/v_1, s, s_3, Air)\n"
                 "plot_xy(vec(v_1, v_2, v_2, v_1), vec(1'bar, p_2, 45'bar, p_4) | bar, Air, closed=yes)\n")
        assert d.styles == ["-"] * 4 and len(d.joining(1)[0]) > 20 and len(d.joining(2)[0]) == 2

    def test_throttle_is_an_isenthalpic_curve_in_t_s(self, draw):
        d = draw("s_a = prop(s, p, 40'bar, T, 300'degC, Water) ; h_a = prop(h, p, 40'bar, T, 300'degC, Water)\n"
                 "s_b = prop(s, p, 5'bar, h, h_a, Water) ; T_b = prop(T, p, 5'bar, h, h_a, Water)\n"
                 "plot_xy(vec(s_a, s_b), vec(573.15'K, T_b), Water)\n")
        s, t = d.joining(1)
        h = [_coolprop().PropsSI("H", "T", a, "S", b, "Water") for a, b in zip(t, s)]
        assert d.styles == ["-"] and h == pytest.approx([h[0]] * len(h), rel=1e-5)

    def test_without_a_fluid_or_outside_its_range_dashed(self, draw):
        assert draw("plot_xy(vec(1, 2)'kJ/(kg*K), vec(300, 300)'K)\n").styles == ["--"]
        assert draw("plot_xy(vec(1, 2)'kJ/(kg*K), vec(9000, 9500)'K, Water)\n").styles == ["--"]

    def test_long_series_are_not_taken_for_a_process(self, draw):
        values = ", ".join(str(300 + n) for n in range(31))
        assert set(draw(f"plot_xy(vec({values})'kJ/kg, vec({values})'kPa, R134a)\n").styles) == {"--"}


class TestLabelPlaces:
    def test_labels_cover_no_line_and_no_other_label(self, monkeypatch):
        from mathlib import state_plot

        seen = []
        original = state_plot._add_labels

        def record(fig, ax, px, py, labels, lines):
            original(fig, ax, px, py, labels, lines)
            pixels = np.concatenate([state_plot._sampled(ax, *line) for line in lines])
            boxes = [text.get_window_extent(fig.canvas.get_renderer()) for text in ax.texts]
            frame = ax.get_window_extent()
            for k, box in enumerate(boxes):
                inside = (pixels > (box.x0, box.y0)) & (pixels < (box.x1, box.y1))
                assert not inside.all(axis=1).any()
                assert frame.x0 < box.x0 and box.x1 < frame.x1 and frame.y0 < box.y0 and box.y1 < frame.y1
                assert not any(box.overlaps(other) for other in boxes[k + 1:])
            seen.append(len(boxes))

        monkeypatch.setattr(state_plot, "_add_labels", record)
        assert evaluate_code("plot_xy(vec(1, 2, 3, 2.9, 1.5), vec(1, 2, 3, 1.5, 0.5), closed=yes)\n")[0][0]["type"] == "plot"
        if HAS_COOLPROP:
            assert evaluate_code(STEAM + "plot_xy(vec(s_1, s_1, s_3, s_4), vec(h_1, h_2, h_3, h_4), Water, closed=yes)\n")[-1][0]["type"] == "plot"
        assert seen[0] == 5


class TestErrors:
    @pytest.mark.parametrize("call, message", [
        ("plot_xy(vec(1, 2))", "two vectors are needed"),
        ("plot_xy(vec(1, 2), vec(1, 2, 3))", "x has 2 values, y has 3"),
        ("plot_xy(vec(1, 2), vec(1, a_x))", "without a value: a_x"),
        ("plot_xy(vec(1'm, 2's), vec(1, 2))", "incompatible units"),
        ("plot_xy(vec(1'm, 2'm) | kg, vec(1, 2))", "incompatible units"),
        ("plot_xy(vec(1'm, 2'm) | foo, vec(1, 2))", "Unknown desired unit 'foo'"),
        ("plot_xy(mat([[1, 2], [3, 4]]), vec(1, 2))", "is a matrix"),
        ("plot_xy(vec(0, 2), vec(1, 2), log=x)", "greater than 0"),
        ("plot_xy(vec(1, 2), vec(1, 2), log=z)", "log must be x, y or xy"),
        ("plot_xy(vec(1, 2), vec(1, 2), closed=1)", "closed must be yes or no"),
        ("plot_xy(vec(1, 2), vec(1, 2), color=red)", "Unknown option 'color'"),
        ("plot_xy(vec(1, 2), vec(1, 2), log=x, log=y)", "given twice"),
        ("plot_xy(vec(1, 2), log=x, vec(1, 2))", "come last"),
        ('plot_xy(vec(1, 2), vec(1, 2), labels="1")', "1 labels for 2 points"),
        ("plot_xy(vec(1, 2), vec(1, 2), labels=1)", "in quotation marks"),
        ("plot_xy(vec(1, 2), vec(1, 2), Water)", "the axes must be two of"),
        ("plot_xy(vec(1, 2), vec(1, 2), __import__)", "name of a fluid"),
        ("plot_xy(vec(1, 2), vec(1, 2)", 'Closing bracket ")" is missing.'),
    ])
    def test_message(self, call, message):
        assert message in error(call + "\n")

    @needs_coolprop
    def test_unknown_fluid(self):
        assert "'Wasser' is not a fluid" in error("plot_xy(vec(1, 2)'kJ/kg, vec(1, 2)'bar, Wasser)\n")

    def test_not_a_name_for_own_functions_and_variables_unaffected(self):
        assert "Error" in evaluate_code("plot_xy(x) = x\n")[-1][-1]["content"]

    def test_unknown_function_is_never_run(self, monkeypatch):
        import builtins
        called = []
        monkeypatch.setattr(builtins, "canary", lambda *a: called.append(a) or 1, raising=False)
        assert "canary" in error("plot_xy(vec(1, canary(2)), vec(1, 2))\n")
        assert not called


def test_export_contains_the_picture():
    from core.latex_export import build_latex_document

    tex, images = build_latex_document(evaluate_code("plot_xy(vec(1, 2), vec(3, 4))\n"))
    assert images[0][0] == "plot_1.png" and r"\includegraphics" in tex
