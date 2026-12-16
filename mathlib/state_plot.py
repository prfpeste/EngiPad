"""plot_xy(x, y, ...): points of two vectors, joined in their order --
state diagrams (T-s, h-s, p-h, p-v) and measured values.

    plot_xy(vec(h_1, h_2, h_3, h_4) | kJ/kg, vec(p_u, p_o, p_o, p_u) | bar,
            R134a, log=y, closed=yes, labels="1, 2, 3, 4")

With a fluid the saturation curve (CoolProp) is drawn behind the points,
and the two axes fix the state in every point. If p, s, v, h or T is the
same in two neighbouring points, the change of state between them is
known: it is calculated and drawn as a SOLID line, with its bends on the
saturation curve.

Only plain numbers get here (core/context.py evaluates the vectors, an
AxisData per axis); there is no formula and no lambdify(). The drawing
module is imported on the first plot only, see core/engine.py.

All other joining lines are DASHED: they connect the points, they are not
a calculated change of state. Two of them follow the curve an ideal gas
takes between the points:
    T-s   T = T1*exp((s - s1)/c)     isobar, isochore
    p-v   p*v^n = const              every polytrope
Everything else is straight. In the h-s diagram an exponential curve
would depend on the arbitrary zero of h (14 to 50 kJ/kg off for air
between 300 and 900 K), so it is straight, too.
"""
from __future__ import annotations

import base64
import io
import math
from dataclasses import dataclass
from functools import lru_cache

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.ticker import FuncFormatter, LogLocator, NullFormatter

# Quantities that make a state diagram -> key in CoolProp. v is 1/rho.
_COOLPROP_KEY = {"T": "T", "p": "P", "h": "H", "s": "S", "v": "D"}

_FIGURE_SIZE = (5.6, 4.2)
_POINT_COLOR = "#1f5fa8"
_DOME_COLOR = "0.6"
_CURVE_POINTS = 40
_DOME_POINTS = 60
_LABEL_MERGE_PX = 8      # points closer than this share one label
_LABEL_DISTANCE_PX = 7
# More points than this are measured values, not a process.
_MAX_PROCESS_POINTS = 30
_ENTROPY_ROUNDING = 2.0  # J/(kg K)


def _braced(text: str, start: int):
    """(content, position behind it) of the {...} that opens at start."""
    depth = 0
    for i in range(start, len(text)):
        depth += {"{": 1, "}": -1}.get(text[i], 0)
        if depth == 0:
            return text[start + 1:i], i + 1
    raise ValueError("unbalanced braces")


def _unit_on_one_line(latex: str) -> str:
    r"""\frac{kJ}{kg\,K} -> kJ/(kg\,K): a fraction in an axis label is too
    small to read."""
    if latex == r"^\circ\mathrm{C}":
        return "°C"
    if latex.startswith(r"\frac{"):
        above, position = _braced(latex, len(r"\frac"))
        below, end = _braced(latex, position)
        if end == len(latex) and r"\frac" not in above + below:
            latex = f"{above}/({below})" if r"\," in below else f"{above}/{below}"
    return f"${latex}$"


@dataclass(frozen=True)
class AxisData:
    """One axis. values: SI base units; shown = values/scale - offset."""

    values: tuple
    scale: float = 1.0
    offset: float = 0.0
    unit: str = ""          # LaTeX
    quantity: str = ""      # "T", "p", "h", "s", "v" or ""
    name: str = ""          # LaTeX of the variable, if it is one

    def shown(self, values):
        return np.asarray(values, dtype=float) / self.scale - self.offset

    def label(self, with_quantity: bool) -> str:
        name = self.quantity if with_quantity else self.name
        # mathtext knows \mathrm, but not \text
        name = f"${name}$".replace(r"\text{", r"\mathrm{") if name else ""
        unit = _unit_on_one_line(self.unit) if self.unit else ""
        return f"{name} in {unit}" if name and unit else name or (f"in {unit}" if unit else "")


# --- Saturation curve ---------------------------------------------------

@lru_cache(maxsize=32)
def _saturation_curve(fluid: str, x: str, y: str):
    """((x, y) of the boiling curve, critical point and dew curve, the
    temperatures), from the triple point up and down again, in SI."""
    from mathlib.fluids import _coolprop

    props = _coolprop().PropsSI

    def value(quantity, *state):
        number = props(_COOLPROP_KEY[quantity], *state, fluid)
        return 1 / number if quantity == "v" else number

    try:
        t_critical = props("Tcrit", fluid)
        t_lowest = max(props("Ttriple", fluid), props("Tmin", fluid))
    except ValueError:
        raise ValueError(f"CoolProp has no saturation curve for {fluid}.")

    # Denser towards the critical point, where the curve bends; the point
    # itself is added, because CoolProp does not always converge next to it.
    temperatures = t_critical - (t_critical - t_lowest) * np.linspace(0.04, 1, _DOME_POINTS) ** 2
    points = []

    def add(t, *state):
        try:
            pair = value(x, *state), value(y, *state)
        except ValueError:
            return
        if all(map(math.isfinite, pair)):
            points.append((*pair, t))

    for t in temperatures[::-1]:
        add(t, "T", t, "Q", 0)
    try:
        add(t_critical, "T", t_critical, "D", props("rhocrit", fluid))
    except ValueError:
        pass
    for t in temperatures:
        add(t, "T", t, "Q", 1)
    if len(points) < 3:
        raise ValueError(f"CoolProp has no saturation curve for {fluid}.")
    return tuple(map(np.array, zip(*points)))


# --- States and changes of state ----------------------------------------

class _Fluid:
    """CoolProp for one fluid. Every method gives None where CoolProp has
    no value: the line then stays a dashed connection."""

    # names in sorted order; inputs in CoolProp's, "v" as density
    _PAIRS = {
        "hp": ("HmassP_INPUTS", "h", "p"), "ps": ("PSmass_INPUTS", "p", "s"),
        "pv": ("DmassP_INPUTS", "v", "p"), "Tp": ("PT_INPUTS", "p", "T"),
        "Ts": ("SmassT_INPUTS", "s", "T"), "Tv": ("DmassT_INPUTS", "v", "T"),
        "Th": ("HmassT_INPUTS", "h", "T"), "hv": ("DmassHmass_INPUTS", "v", "h"),
        "sv": ("DmassSmass_INPUTS", "v", "s"),
    }

    def __init__(self, name: str):
        from mathlib.fluids import _coolprop

        self._module = _coolprop()
        self._state = self._module.AbstractState("HEOS", name)

    def state(self, **known):
        """All five quantities of the state with the two known ones."""
        pair = "".join(sorted(known))
        if pair == "hs":
            return self._state_from_h_s(**known)
        if pair not in self._PAIRS:
            return None
        inputs, first, second = self._PAIRS[pair]
        numbers = [1 / known[q] if q == "v" else known[q] for q in (first, second)]
        state = self._state
        try:
            state.update(getattr(self._module, inputs), *numbers)
            result = {"T": state.T(), "p": state.p(), "h": state.hmass(),
                      "s": state.smass(), "v": 1 / state.rhomass()}
        except (ValueError, ZeroDivisionError):
            return None
        return result if all(map(math.isfinite, result.values())) else None

    def _state_from_h_s(self, h, s):
        """CoolProp itself needs about 1 s for a liquid. At constant h the
        entropy falls steadily with the pressure, and (p, h) is quick, so
        the pressure is found by halving the interval."""
        low = math.log(10.0)
        try:
            high = math.log(self._state.pmax())
            triple_point = math.log(self._state.keyed_output(self._module.iP_triple))
        except ValueError:
            return None
        for _ in range(48):
            middle = (low + high) / 2
            state = self.state(p=math.exp(middle), h=h)
            # No value: below the triple point the pressure is too low for
            # this h (ice), above it too high (too cold)
            if state is None:
                too_high = middle > triple_point
            else:
                too_high = state["s"] < s
            if too_high:
                high = middle
            else:
                low = middle
        found = self.state(p=math.exp(low), h=h)
        return found if found and abs(found["s"] - s) < 0.01 else None

    def saturated(self, quality, **known):
        """The state on the boiling (0) or dew curve (1) at p or T."""
        module, state = self._module, self._state
        try:
            if "p" in known:
                if known["p"] >= state.p_critical():
                    return None
                state.update(module.PQ_INPUTS, known["p"], quality)
            else:
                if known["T"] >= state.T_critical():
                    return None
                state.update(module.QT_INPUTS, quality, known["T"])
            return {"T": state.T(), "p": state.p(), "h": state.hmass(),
                    "s": state.smass(), "v": 1 / state.rhomass()}
        except ValueError:
            return None


def _settle_liquids(fluid: _Fluid, states: list, closed: bool) -> None:
    """In the T-s diagram all isobars of a liquid lie on the boiling
    curve: a value of s rounded like in a table (30 degC, 1.143 instead of
    1.1437 kJ/(kg K)) gives a pressure that is wrong by 100 bar. Such a
    point gets the pressure of its neighbour, if s fits to it."""
    count = len(states)
    for k, state in enumerate(states):
        boiling = state and fluid.saturated(0, T=state["T"])
        if not boiling or state["p"] <= 1.01 * boiling["p"]:
            continue                        # not a liquid
        places = [(k + step) % count if closed else k + step for step in (-1, 1)]
        pressures = [states[i]["p"] for i in places if 0 <= i < count and states[i]]
        if any(abs(p - state["p"]) <= 0.01 * p for p in pressures):
            continue
        for p in pressures:
            if p < 0.99 * boiling["p"]:
                continue
            # (p, T) has no value right on the boiling curve
            there = boiling if p <= 1.01 * boiling["p"] else fluid.state(p=p, T=state["T"])
            if there and abs(there["s"] - state["s"]) <= _ENTROPY_ROUNDING:
                h = there["h"] + state["T"] * (state["s"] - there["s"])      # dh = T ds
                states[k] = {**there, "p": p, "h": h, "s": state["s"]}
                break


def _constant_quantity(a: dict, b: dict):
    """The quantity that stays the same from state a to state b, or None.
    The tolerances accept values rounded like in a table. s first: the
    pump of a steam cycle hardly changes h and T either. p before T: in
    the two-phase region both are constant."""
    def close(quantity, relative=0.0, absolute=0.0):
        difference = abs(a[quantity] - b[quantity])
        return difference <= absolute + relative * max(abs(a[quantity]), abs(b[quantity]))

    if close("s", absolute=1.0):
        return "s"
    if close("p", relative=0.01):
        return "p"
    if close("v", relative=0.001):
        return "v"
    if close("h", absolute=100.0):
        return "h"
    if close("T", absolute=0.05):
        return "T"
    return None


def _change_of_state(fluid: _Fluid, constant: str, a: dict, b: dict):
    """The states from a to b with `constant` unchanged (the small rest of
    a rounded value is spread evenly), or None."""
    running = {"p": "h", "s": "p", "h": "p", "v": "T", "T": "v"}[constant]
    steps = list(np.linspace(0, 1, _CURVE_POINTS))
    start, end = a[running], b[running]
    if start == end:
        return None
    logarithmic = running in ("p", "v")
    if constant == "p":
        # exactly the bends on the saturation curve
        for quality in (0, 1):
            bend = fluid.saturated(quality, p=(a["p"] + b["p"]) / 2)
            if bend and min(start, end) < bend["h"] < max(start, end):
                steps.append((bend["h"] - start) / (end - start))
        steps.sort()
    states = []
    for step in steps[1:-1]:
        moving = start * (end / start) ** step if logarithmic else start + (end - start) * step
        state = fluid.state(**{constant: a[constant] + (b[constant] - a[constant]) * step, running: moving})
        if state is None:
            return None
        states.append(state)
    return [a, *states, b]


def _is_far_above(x: AxisData, y: AxisData, states, curve) -> bool:
    """Only gas far above the saturation curve (air in a Joule process):
    the curve, at -140 degC for air, would only squeeze the diagram."""
    t_critical = curve[2].max()
    for axis, saturation in ((x, curve[0]), (y, curve[1])):
        if axis.quantity == "T":
            return min(axis.values) > t_critical
        if axis.quantity == "h" and min(axis.values) > saturation.max():
            return True
    return bool(states) and all(states) and min(state["T"] for state in states) > t_critical


# --- Joining lines ------------------------------------------------------

def _joining_line(x: AxisData, y: AxisData, i: int, j: int, fluid=None, states=None):
    """(x values, y values, calculated?) in SI between the points i and j."""
    start, end = (x.values[i], y.values[i]), (x.values[j], y.values[j])
    ends = [start[0], end[0]], [start[1], end[1]]
    if states and states[i] and states[j]:
        constant = _constant_quantity(states[i], states[j])
        if constant in (x.quantity, y.quantity):
            return (*ends, True)            # parallel to an axis
        path = _change_of_state(fluid, constant, states[i], states[j]) if constant else None
        if path:
            # from point to point, whatever was rounded
            between = path[1:-1]
            return ([start[0], *(state[x.quantity] for state in between), end[0]],
                    [start[1], *(state[y.quantity] for state in between), end[1]], True)

    straight = (*ends, False)
    steps = np.linspace(0, 1, _CURVE_POINTS)
    by_name = {x.quantity: (start[0], end[0]), y.quantity: (start[1], end[1])}

    if set(by_name) == {"T", "s"}:
        (t1, t2), (s1, s2) = by_name["T"], by_name["s"]
        if min(t1, t2) <= 0 or t1 == t2 or (t2 - t1) * (s2 - s1) <= 0:
            return straight
        curve = {"T": t1 * (t2 / t1) ** steps, "s": s1 + (s2 - s1) * steps}
    elif set(by_name) == {"p", "v"}:
        (p1, p2), (v1, v2) = by_name["p"], by_name["v"]
        if min(p1, p2, v1, v2) <= 0 or p1 == p2 or v1 == v2:
            return straight
        curve = {"p": p1 * (p2 / p1) ** steps, "v": v1 * (v2 / v1) ** steps}
    else:
        return straight
    return curve[x.quantity], curve[y.quantity], False


# --- Drawing ------------------------------------------------------------

def _limits(numbers, log: bool, margin: float = 0.09):
    low, high = float(np.min(numbers)), float(np.max(numbers))
    if log:
        if low == high:
            return low / 2, high * 2
        factor = (high / low) ** margin
        return low / factor, high * factor
    if low == high:
        width = abs(low) * 0.1 or 1.0
        return low - width, high + width
    return low - margin * (high - low), high + margin * (high - low)


def _log_ticks(axis, limits) -> None:
    """Plain numbers (2, 5, 10, 20) instead of 2 x 10^0 as long as the
    axis spans only a few decades."""
    if limits[1] / limits[0] > 1e4 or not 1e-3 <= limits[0] <= limits[1] <= 1e5:
        return
    few = limits[1] / limits[0] < 200
    axis.set_major_locator(LogLocator(base=10, subs=(1, 2, 5) if few else (1,)))
    axis.set_major_formatter(FuncFormatter(lambda value, _position: f"{value:g}"))
    axis.set_minor_formatter(NullFormatter())


def _window(points, curve, log, quantities):
    """Axis limits (shown units) around the points and the part of the
    saturation curve that helps to read them -- not the whole curve,
    which reaches down to the triple point (Pa instead of bar) and, for
    v, up to 200 m^3/kg."""
    (px, py), (cx, cy) = points, curve
    # up to the top of the curve, down to a little below the lowest point
    top = max(py.max(), cy.max()) if quantities[1] != "v" else py.max()
    if log[1]:
        bottom = max(py.min() / 2, min(cy.min(), py.min()))
    else:
        bottom = max(py.min() - 0.15 * (top - py.min()), min(cy.min(), py.min()))
    y_limits = _limits([bottom, top], log[1])

    visible = cx[(cy >= y_limits[0]) & (cy <= y_limits[1])]
    if quantities[0] == "v" or not len(visible):
        visible = cx[[np.argmax(cy)]]
    return _limits(np.concatenate([px, visible]), log[0]), y_limits


def _sampled(ax, line_x, line_y):
    """Pixels along a line, at most 3 px apart."""
    pixels = ax.transData.transform(np.column_stack([line_x, line_y]))
    pixels = pixels[np.isfinite(pixels).all(axis=1)]
    parts = [pixels[-1:]]
    for a, b in zip(pixels, pixels[1:]):
        count = min(int(np.hypot(*(b - a)) // 3) + 1, 400)
        parts.append(a + (b - a) * np.linspace(0, 1, count, endpoint=False)[:, None])
    return np.concatenate(parts)


def _add_labels(fig, ax, px, py, labels, lines):
    """Labels next to their points, where they cover no line, point or
    other label; if there is a choice, away from the middle of the
    diagram. Points in the same place (pump inlet and outlet) share one."""
    fig.canvas.draw()
    pixels = ax.transData.transform(np.column_stack([px, py]))
    groups: list = []
    for pixel, label in zip(pixels, labels):
        if not label:
            continue
        for group in groups:
            if np.hypot(*(group[0] - pixel)) < _LABEL_MERGE_PX:
                group[1].append(label)
                break
        else:
            groups.append((pixel, [label]))

    obstacles = np.concatenate([_sampled(ax, *line) for line in lines] + [pixels])
    frame = ax.get_window_extent()
    middle = pixels.mean(axis=0)
    renderer = fig.canvas.get_renderer()
    placed: list = []
    for pixel, names in groups:
        text = ax.annotate(
            ", ".join(names), ax.transData.inverted().transform(pixel),
            xytext=(0, 0), textcoords="offset pixels", ha="center", va="center",
        )
        text.set_parse_math(False)      # a "$" typed by the user stays a "$"
        box = text.get_window_extent(renderer)
        half = np.array([box.width, box.height]) / 2
        outwards = pixel - middle
        outwards = outwards / (np.hypot(*outwards) or 1)

        best = None
        for dx, dy in ((1, 1), (-1, 1), (1, -1), (-1, -1), (0, 1), (0, -1), (1, 0), (-1, 0)):
            distance = _LABEL_DISTANCE_PX * (1.4 if 0 in (dx, dy) else 1)
            offset = np.array([dx, dy]) * (half + distance)
            center = pixel + offset
            low, high = center - half - 1, center + half + 1
            covered = ((obstacles > low) & (obstacles < high)).all(axis=1).sum()
            covered += 50 * sum((low < h).all() and (high > l).all() for l, h in placed)
            if (low < (frame.x0, frame.y0)).any() or (high > (frame.x1, frame.y1)).any():
                covered += 100
            rating = covered - np.dot((dx, dy), outwards) / math.hypot(dx, dy)
            if best is None or rating < best[0]:
                best = rating, offset, (low, high)
        text.set_position(tuple(best[1]))
        placed.append(best[2])


def create_state_plot(x: AxisData, y: AxisData, fluid=None, labels=None, closed=False,
                      log_x=False, log_y=False) -> str:
    """The diagram as a data: URI (PNG). labels: one text per point."""
    count = len(x.values)
    px, py = x.shown(x.values), y.shown(y.values)
    for log, shown, name in ((log_x, px, "x"), (log_y, py, "y")):
        if log and shown.min() <= 0:
            raise ValueError(f"log={name} needs values greater than 0 on this axis.")

    curve = source = states = None
    if fluid is not None:
        curve = _saturation_curve(fluid, x.quantity, y.quantity)
        if count <= _MAX_PROCESS_POINTS:
            source = _Fluid(fluid)
            states = [source.state(**{x.quantity: a, y.quantity: b}) for a, b in zip(x.values, y.values)]
            if {x.quantity, y.quantity} == {"T", "s"}:
                _settle_liquids(source, states, closed)

        if _is_far_above(x, y, states, curve):
            curve = None

    fig, ax = plt.subplots(figsize=_FIGURE_SIZE, dpi=100)
    try:
        if log_x:
            ax.set_xscale("log")
        if log_y:
            ax.set_yscale("log")

        lines = []
        if curve is not None:
            cx, cy = x.shown(curve[0]), y.shown(curve[1])
            ax.plot(cx, cy, color=_DOME_COLOR, linewidth=1.2, zorder=1)
            lines.append((cx, cy))
            x_limits, y_limits = _window((px, py), (cx, cy), (log_x, log_y), (x.quantity, y.quantity))
        else:
            x_limits, y_limits = _limits(px, log_x), _limits(py, log_y)

        pairs = [(i, i + 1) for i in range(count - 1)]
        if closed and count > 2:
            pairs.append((count - 1, 0))
        for i, j in pairs:
            line_x, line_y, calculated = _joining_line(x, y, i, j, source, states)
            line = x.shown(line_x), y.shown(line_y)
            lines.append(line)
            ax.plot(*line, "-" if calculated else "--", color=_POINT_COLOR,
                    linewidth=1.4 if calculated else 1.1, zorder=2)
        ax.plot(px, py, "o", color=_POINT_COLOR, markersize=4.5, zorder=3)

        ax.set_xlim(x_limits)
        ax.set_ylim(y_limits)
        if log_x:
            _log_ticks(ax.xaxis, x_limits)
        if log_y:
            _log_ticks(ax.yaxis, y_limits)
        ax.grid(True, which="major", alpha=0.4)
        if log_x or log_y:
            ax.grid(True, which="minor", alpha=0.15)
        is_state_diagram = bool(x.quantity and y.quantity)
        ax.set_xlabel(x.label(is_state_diagram))
        ax.set_ylabel(y.label(is_state_diagram))
        fig.tight_layout()
        if labels:
            _add_labels(fig, ax, px, py, labels, lines)

        buffer = io.BytesIO()
        fig.savefig(buffer, format="png")
    finally:
        plt.close(fig)
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")
