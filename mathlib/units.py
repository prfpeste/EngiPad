import functools
import re
from functools import lru_cache, reduce

import sympy as sp
from sympy import latex
from sympy.core.relational import Relational
from sympy.physics.units import (
    A, J, K, L, N, Pa, R, V, W, atm, bar, cd, centi, hour, kg, km,
    liter, milli, minute, mol, m, ohm, s,
    Dimension, Quantity,
    coulomb, day, farad, henry, siemens, tesla, weber,
    convert_to as sympy_convert_to,
)
from sympy.physics.units.systems.si import SI

VAR_SYMBOL_PREFIX = "__varsym_"
BASE_UNITS = (m, kg, s, A, K, mol, cd)

UNIT_NS = {
    "m": m,
    "mm": milli * m,
    "cm": centi * m,
    "km": km,

    "s": s,
    "ms": milli * s,
    "min": minute,
    "h": hour,

    "kg": kg,
    "g": milli * kg,
    "to": 1000 * kg,

    "N": N,
    "kN": 1000 * N,

    "J": J,
    "kJ": 1000 * J,
    "MJ": 1_000_000 * J,
    "GJ": 1_000_000_000 * J,

    "W": W,
    "kW": 1000 * W,
    "MW": 1_000_000 * W,
    "GW": 1_000_000_000 * W,

    "Pa": Pa,
    "kPa": 1000 * Pa,
    "MPa": 1_000_000 * Pa,
    "bar": bar,
    "atm": atm,

    "A": A,
    "V": V,
    "Ohm": ohm,

    "K": K,
    "degC": K,

    "mol": mol,
    "kmol": 1000 * mol,

    "cd": cd,

    "L": L,
    "liter": liter,

    "Hz": 1 / s,
    "rpm": 1 / minute,

    "deg": sp.pi / 180,
    "rad": 1,

    "R": R,

    "Ws": J,
    "Wh": 3600 * J,
    "kWh": 3_600_000 * J,
    "MWh": 3_600_000_000 * J,

    "GPa": 1_000_000_000 * Pa,

    # Moment/Torque (force * length) -- dimensionally identical to
    # energy (J = N*m), but kept as separate names/labels since
    # engineers write "kNm" for a bending moment, never "kJ" -- same
    # pattern as Ws/Wh above, which are also just J with a different
    # display label. Valid as a literal quantity unit too (e.g.
    # "12'kNm"), unlike "m^4" below which is already expressible via
    # the existing power grammar ("5'm^4") and doesn't need its own
    # entry here.
    "Nm": N * m,
    "kNm": 1000 * N * m,
}

# ---------------------------------------------------------------------
# Generated unit families (SI prefixes + additional derived SI units)
# ---------------------------------------------------------------------
# One spec line per family fills ALL THREE places a unit must exist in,
# so they cannot drift apart: UNIT_NS (input/evaluation), PRETTY_UNITS
# (result display) and DESIRED_UNIT_MAP ("| mA"). Names that already
# exist in UNIT_NS (hand-written above) are never overwritten.
#
# Micro is accepted as "u", "µ" (U+00B5) and "μ" (U+03BC) and always
# DISPLAYED as \mu (see UNIT_DISPLAY_OVERRIDES).
_R = sp.Rational

# key: (exponent, LaTeX prefix, accepted input spellings)
_SI_PREFIXES = {
    "p": (-12, "p", ("p",)),
    "n": (-9, "n", ("n",)),
    "u": (-6, None, ("u", "\u00b5", "\u03bc")),
    "m": (-3, "m", ("m",)),
    "d": (-1, "d", ("d",)),
    "h": (2, "h", ("h",)),
    "k": (3, "k", ("k",)),
    "M": (6, "M", ("M",)),
    "G": (9, "G", ("G",)),
    "T": (12, "T", ("T",)),
}

# (typed unit, LaTeX of the unit symbol, SI unit it is a multiple of,
#  scale of the typed unit relative to that SI unit, include the
#  unprefixed unit itself, prefixes to generate).
# Order matters where two names have the SAME value (first one wins in
# PRETTY_UNITS): e.g. mJ before Nmm, hPa before mbar.
_UNIT_FAMILIES = (
    # --- prefixes for units that already exist ---
    ("m", "m", m, 1, False, "nud"),
    ("s", "s", s, 1, False, "un"),
    ("g", "g", kg, _R(1, 1000), False, "mu"),
    ("N", "N", N, 1, False, "mMG"),
    ("J", "J", J, 1, False, "mT"),
    ("Wh", "Wh", J, 3600, False, "GT"),
    ("W", "W", W, 1, False, "umT"),
    ("Pa", "Pa", Pa, 1, False, "mh"),
    ("bar", "bar", Pa, 100_000, False, "m"),
    ("A", "A", A, 1, False, "umk"),
    ("V", "V", V, 1, False, "umkM"),
    ("Ohm", "\\Omega", ohm, 1, False, "mkMG"),
    ("Hz", "Hz", 1 / s, 1, False, "kMG"),
    ("mol", "mol", mol, 1, False, "mu"),
    ("L", "L", m**3, _R(1, 1000), False, "m"),
    ("Nm", "Nm", J, 1, False, "M"),
    # --- additional units ---
    ("Nmm", "Nmm", J, _R(1, 1000), True, ""),
    ("d", "d", s, 86400, True, ""),
    # --- additional derived SI units ---
    ("F", "F", farad, 1, True, "mun" + "p"),
    ("H", "H", henry, 1, True, "mu"),
    ("C", "C", coulomb, 1, True, "mu"),
    ("Ah", "Ah", coulomb, 3600, True, "m"),
    ("S", "S", siemens, 1, True, "m"),
    ("T", "T", tesla, 1, True, "mu"),
    ("Wb", "Wb", weber, 1, True, ""),
)

# LaTeX for names whose typed spelling differs from what should be SHOWN
# (typing "Ohm" is easier than "Ω"; "to" avoids a clash with the variable
# "t"). Single source of truth for the result side (PRETTY_UNITS /
# DESIRED_UNIT_MAP) AND the input echo
# (rendering/latex_input.py::_render_unit), so both always agree.
UNIT_DISPLAY_OVERRIDES = {
    # "40'%" (input only, see parsing/lexer.py). A bare "%" would start
    # a LaTeX comment (MathJax and pdflatex).
    "%": r"\%",
    "Ohm": r"\mathrm{\Omega}",
    "to": r"\mathrm{t}",
    "deg": r"^\circ",
    "degC": r"^\circ\mathrm{C}",
}

# name -> (LaTeX, SI unit, factor), consumed by DESIRED_UNIT_MAP below.
_GENERATED_DESIRED = {}
# (value, LaTeX) per distinct generated unit, consumed by PRETTY_UNITS.
_GENERATED_PRETTY = []


def _generate_unit_families():
    for typed, symbol, base, scale, with_base, prefixes in _UNIT_FAMILIES:
        variants = []
        if with_base:
            variants.append(((typed,), rf"\mathrm{{{symbol}}}", scale))
        for key in prefixes:
            exponent, latex_prefix, spellings = _SI_PREFIXES[key]
            latex = (
                rf"\mu\mathrm{{{symbol}}}" if latex_prefix is None
                else rf"\mathrm{{{latex_prefix}{symbol}}}"
            )
            variants.append((
                tuple(spelling + typed for spelling in spellings),
                latex,
                scale * _R(10) ** exponent,
            ))

        for names, latex, factor in variants:
            value = factor * base
            added_any = False
            for name in names:
                if name in UNIT_NS:
                    continue
                UNIT_NS[name] = value
                _GENERATED_DESIRED[name] = (latex, base, factor)
                if latex != rf"\mathrm{{{name}}}":
                    UNIT_DISPLAY_OVERRIDES[name] = latex
                added_any = True
            if added_any:
                _GENERATED_PRETTY.append((value, latex))


_generate_unit_families()

UNIT_NAME_SET = frozenset(UNIT_NS.keys())

UNIT_VALUES = tuple(
    unit for unit in UNIT_NS.values()
    if unit != 1 and not unit.is_number
)

GREEK_VARS = {
    "α": r"\alpha", "β": r"\beta", "γ": r"\gamma", "δ": r"\delta",
    "ε": r"\varepsilon", "ζ": r"\zeta", "η": r"\eta", "θ": r"\vartheta",
    "ι": r"\iota", "κ": r"\kappa", "λ": r"\lambda", "μ": r"\mu",
    "ν": r"\nu", "ξ": r"\xi", "π": r"\pi", "ρ": r"\rho",
    "σ": r"\sigma", "τ": r"\tau", "υ": r"\upsilon", "φ": r"\varphi",
    "χ": r"\chi", "ψ": r"\psi", "ω": r"\omega", "Γ": r"\Gamma",
    "Δ": r"\Delta", "Λ": r"\Lambda", "Θ": r"\Theta", "Ξ": r"\Xi",
    "Π": r"\Pi", "Σ": r"\Sigma", "Φ": r"\Phi", "Ψ": r"\Psi",
    "Ω": r"\Omega",
}

PRETTY_UNITS = (
    (bar, r"\mathrm{bar}"),
    (atm, r"\mathrm{atm}"),
    (1_000_000_000 * Pa, r"\mathrm{GPa}"),
    (1_000_000 * Pa, r"\mathrm{MPa}"),
    (1000 * Pa, r"\mathrm{kPa}"),
    (Pa, r"\mathrm{Pa}"),

    (1000 * N / (centi * m)**2, r"\frac{\mathrm{kN}}{\mathrm{cm}^{2}}"),
    (1000 * N / (m**2), r"\frac{\mathrm{kN}}{\mathrm{m}^{2}}"),
    (N / (milli * m)**2, r"\frac{\mathrm{N}}{\mathrm{mm}^{2}}"),
    (N / (centi * m)**2, r"\frac{\mathrm{N}}{\mathrm{cm}^{2}}"),
    (N / (m**2), r"\frac{\mathrm{N}}{\mathrm{m}^{2}}"),

    (1000 * N, r"\mathrm{kN}"),
    (N, r"\mathrm{N}"),

    (1_000_000_000 * J, r"\mathrm{GJ}"),
    (3_600_000_000 * J, r"\mathrm{MWh}"),
    (1_000_000 * J, r"\mathrm{MJ}"),
    (1000 * J, r"\mathrm{kJ}"),
    (J, r"\mathrm{J}"),

    (1_000_000_000 * W, r"\mathrm{GW}"),
    (1_000_000 * W, r"\mathrm{MW}"),
    (1000 * W, r"\mathrm{kW}"),
    (W, r"\mathrm{W}"),

    (km, r"\mathrm{km}"),
    (m, r"\mathrm{m}"),
    ((centi * m)**2, r"\mathrm{cm}^{2}"),
    ((milli * m)**2, r"\mathrm{mm}^{2}"),
    ((centi * m)**3, r"\mathrm{cm}^{3}"),
    ((milli * m)**3, r"\mathrm{mm}^{3}"),
    (centi * m, r"\mathrm{cm}"),
    (milli * m, r"\mathrm{mm}"),

    (hour, r"\mathrm{h}"),
    (minute, r"\mathrm{min}"),
    (s, r"\mathrm{s}"),
    (milli * s, r"\mathrm{ms}"),

    (1000 * kg, r"\mathrm{t}"),
    (kg, r"\mathrm{kg}"),
    (milli * kg, r"\mathrm{g}"),

    (1000 * mol, r"\mathrm{kmol}"),
    (mol, r"\mathrm{mol}"),

    (L, r"\mathrm{L}"),
    (liter, r"\mathrm{liter}"),

    (K, r"\mathrm{K}"),
    (V, r"\mathrm{V}"),
    (A, r"\mathrm{A}"),
    (ohm, UNIT_DISPLAY_OVERRIDES["Ohm"]),
    (cd, r"\mathrm{cd}"),

    (1 / s, r"\mathrm{Hz}"),
    (1 / minute, r"\mathrm{rpm}"),

    (1000 * W / (m**2 * K), r"\frac{\mathrm{kW}}{\mathrm{m}^{2}\,\mathrm{K}}"),
    (W / (m**2 * K), r"\frac{\mathrm{W}}{\mathrm{m}^{2}\,\mathrm{K}}"),
    (1000 * W / (m * K), r"\frac{\mathrm{kW}}{\mathrm{m}\,\mathrm{K}}"),
    (W / (m * K), r"\frac{\mathrm{W}}{\mathrm{m}\,\mathrm{K}}"),
    (1000 * W / (m**2), r"\frac{\mathrm{kW}}{\mathrm{m}^{2}}"),
    (W / (m**2), r"\frac{\mathrm{W}}{\mathrm{m}^{2}}"),
    (W / m, r"\frac{\mathrm{W}}{\mathrm{m}}"),

    (1000 * J / K, r"\frac{\mathrm{kJ}}{\mathrm{K}}"),
    (J / K, r"\frac{\mathrm{J}}{\mathrm{K}}"),
    (1000 * J / (kg * K), r"\frac{\mathrm{kJ}}{\mathrm{kg}\,\mathrm{K}}"),
    (J / (kg * K), r"\frac{\mathrm{J}}{\mathrm{kg}\,\mathrm{K}}"),
    (1000 * J / mol, r"\frac{\mathrm{kJ}}{\mathrm{mol}}"),
    (J / mol, r"\frac{\mathrm{J}}{\mathrm{mol}}"),
    (1000 * J / kg, r"\frac{\mathrm{kJ}}{\mathrm{kg}}"),
    (J / kg, r"\frac{\mathrm{J}}{\mathrm{kg}}"),
    (3_600_000 * J / kg, r"\frac{\mathrm{kWh}}{\mathrm{kg}}"),
    (3600 * J / kg, r"\frac{\mathrm{Wh}}{\mathrm{kg}}"),
    (3_600_000 * J / (kg * K), r"\frac{\mathrm{kWh}}{\mathrm{kg}\,\mathrm{K}}"),
    (3600 * J / (kg * K), r"\frac{\mathrm{Wh}}{\mathrm{kg}\,\mathrm{K}}"),
    (1000 * J / (m**3), r"\frac{\mathrm{kJ}}{\mathrm{m}^{3}}"),
    (J / (m**3), r"\frac{\mathrm{J}}{\mathrm{m}^{3}}"),
    (3_600_000 * J / (m**3), r"\frac{\mathrm{kWh}}{\mathrm{m}^{3}}"),
    (3600 * J / (m**3), r"\frac{\mathrm{Wh}}{\mathrm{m}^{3}}"),

    (m**2 / s, r"\frac{\mathrm{m}^{2}}{\mathrm{s}}"),
    (m**2, r"\mathrm{m}^{2}"),
    (m**3, r"\mathrm{m}^{3}"),

    *_GENERATED_PRETTY,

    # --- Compound units that results often have (13.11.2026). At the
    # END on purpose: the first matching entry wins, so none of these
    # changes how a unit was displayed before -- they only replace the
    # generic base-unit display ("kg/s^2") by the usual name ("N/m").
    (N / m, r"\frac{\mathrm{N}}{\mathrm{m}}"),                      # line load, spring rate
    (N / m**3, r"\frac{\mathrm{N}}{\mathrm{m}^{3}}"),                # specific weight
    (N * s, r"\mathrm{N}\,\mathrm{s}"),                             # momentum
    (Pa * s, r"\mathrm{Pa}\,\mathrm{s}"),                           # dynamic viscosity
    (kg / m**3, r"\frac{\mathrm{kg}}{\mathrm{m}^{3}}"),              # density
    (kg / m**2, r"\frac{\mathrm{kg}}{\mathrm{m}^{2}}"),
    (kg / m, r"\frac{\mathrm{kg}}{\mathrm{m}}"),
    (kg / s, r"\frac{\mathrm{kg}}{\mathrm{s}}"),                     # mass flow
    (kg / (m**2 * s), r"\frac{\mathrm{kg}}{\mathrm{m}^{2}\,\mathrm{s}}"),
    (kg * m**2, r"\mathrm{kg}\,\mathrm{m}^{2}"),                     # moment of inertia
    (m**3 / s, r"\frac{\mathrm{m}^{3}}{\mathrm{s}}"),                # volume flow
    (m**3 / kg, r"\frac{\mathrm{m}^{3}}{\mathrm{kg}}"),              # specific volume
    (m / s, r"\frac{\mathrm{m}}{\mathrm{s}}"),
    (m / s**2, r"\frac{\mathrm{m}}{\mathrm{s}^{2}}"),
    (m**4, r"\mathrm{m}^{4}"),                                      # second moment of area
    (1 / m, r"\frac{1}{\mathrm{m}}"),
    (1 / K, r"\frac{1}{\mathrm{K}}"),                                # expansion coefficient
    (K / W, r"\frac{\mathrm{K}}{\mathrm{W}}"),                       # thermal resistance
    (m**2 * K / W, r"\frac{\mathrm{m}^{2}\,\mathrm{K}}{\mathrm{W}}"),
    (W / K, r"\frac{\mathrm{W}}{\mathrm{K}}"),
    (W / m**3, r"\frac{\mathrm{W}}{\mathrm{m}^{3}}"),                # heat source density
    (mol / m**3, r"\frac{\mathrm{mol}}{\mathrm{m}^{3}}"),
    (J / (mol * K), r"\frac{\mathrm{J}}{\mathrm{mol}\,\mathrm{K}}"),  # gas constant
    (kg / mol, r"\frac{\mathrm{kg}}{\mathrm{mol}}"),

    (sp.pi / 180, r"^\circ"),
    (1, r""),
)



_BARE_LITERAL_UNIT_RE = re.compile(r"[-+]?\d+(\.\d+)?([eE][-+]?\d+)?'(?P<unit>.+)$")


def bare_literal_unit_key(raw_expr) -> str | None:
    """If raw_expr is JUST a numeric literal with a single unit marker
    (e.g. "110'degC", "-7'kg"), returns the unit name ("degC", "kg",
    ...), otherwise None.

    Used so that a bare literal assignment (no computation) keeps the
    ENTERED unit as the display unit automatically, instead of always
    converting to base SI (which normalize_numeric_quantity()/
    format_scalar_with_unit() would otherwise do). Only relevant when no
    explicit "|unit" was given.
    """

    if raw_expr is None:
        return None

    match = _BARE_LITERAL_UNIT_RE.fullmatch(raw_expr.strip())
    if not match:
        return None

    return match.group("unit").strip()


DESIRED_UNIT_MAP = {
    # Percent: only as a display target ("eta = a/b | %"), for a
    # dimensionless result.
    "%": (r"\%", sp.Integer(1), 0.01),
    "m": (r"\mathrm{m}", m, 1),
    "mm": (r"\mathrm{mm}", m, 0.001),
    "cm": (r"\mathrm{cm}", m, 0.01),
    "km": (r"\mathrm{km}", m, 1000),
    "m^2": (r"\mathrm{m}^2", m**2, 1),
    "cm^2": (r"\mathrm{cm}^2", m**2, 0.0001),
    "mm^2": (r"\mathrm{mm}^2", m**2, 0.000001),
    "m^3": (r"\mathrm{m}^3", m**3, 1),
    "cm^3": (r"\mathrm{cm}^3", m**3, 0.000001),
    "mm^3": (r"\mathrm{mm}^3", m**3, 0.000000001),
    "L": (r"\mathrm{L}", m**3, 0.001),
    "liter": (r"\mathrm{liter}", m**3, 0.001),
    "s": (r"\mathrm{s}", s, 1),
    "ms": (r"\mathrm{ms}", s, 0.001),
    "min": (r"\mathrm{min}", s, 60),
    "h": (r"\mathrm{h}", s, 3600),
    "kg": (r"\mathrm{kg}", kg, 1),
    "g": (r"\mathrm{g}", kg, 0.001),
    "to": (r"\mathrm{t}", kg, 1000),
    "mol": (r"\mathrm{mol}", mol, 1),
    "kmol": (r"\mathrm{kmol}", mol, 1000),
    "cd": (r"\mathrm{cd}", cd, 1),
    "A": (r"\mathrm{A}", A, 1),
    "V": (r"\mathrm{V}", V, 1),
    "Ohm": (UNIT_DISPLAY_OVERRIDES["Ohm"], ohm, 1),
    "N": (r"\mathrm{N}", N, 1),
    "kN": (r"\mathrm{kN}", N, 1000),
    "N/m^2": (r"\frac{\mathrm{N}}{\mathrm{m}^{2}}", Pa, 1),
    "N/cm^2": (r"\frac{\mathrm{N}}{\mathrm{cm}^{2}}", Pa, 10_000),
    "N/mm^2": (r"\frac{\mathrm{N}}{\mathrm{mm}^{2}}", Pa, 1_000_000),
    "kN/m^2": (r"\frac{\mathrm{kN}}{\mathrm{m}^{2}}", Pa, 1000),
    "kN/cm^2": (r"\frac{\mathrm{kN}}{\mathrm{cm}^{2}}", Pa, 10_000_000),
    "J": (r"\mathrm{J}", J, 1),
    "kJ": (r"\mathrm{kJ}", J, 1000),
    "MJ": (r"\mathrm{MJ}", J, 1_000_000),
    "GJ": (r"\mathrm{GJ}", J, 1_000_000_000),
    "Ws": (r"\mathrm{Ws}", J, 1),
    "Wh": (r"\mathrm{Wh}", J, 3600),
    "kWh": (r"\mathrm{kWh}", J, 3_600_000),
    "MWh": (r"\mathrm{MWh}", J, 3_600_000_000),
    "W": (r"\mathrm{W}", W, 1),
    "kW": (r"\mathrm{kW}", W, 1000),
    "MW": (r"\mathrm{MW}", W, 1_000_000),
    "GW": (r"\mathrm{GW}", W, 1_000_000_000),
    "Pa": (r"\mathrm{Pa}", Pa, 1),
    "kPa": (r"\mathrm{kPa}", Pa, 1000),
    "MPa": (r"\mathrm{MPa}", Pa, 1_000_000),
    "GPa": (r"\mathrm{GPa}", Pa, 1_000_000_000),
    "bar": (r"\mathrm{bar}", Pa, 100_000),
    "atm": (r"\mathrm{atm}", Pa, 101325),
    "K": (r"\mathrm{K}", K, 1),
    "degC": (UNIT_DISPLAY_OVERRIDES["degC"], K, 1),
    "Hz": (r"\mathrm{Hz}", 1 / s, 1),
    "rpm": (r"\mathrm{rpm}", 1 / s, sp.Rational(1, 60)),
    "deg": (r"^\circ", 1, sp.pi / 180),
    "rad": (r"\mathrm{rad}", 1, 1),
    # Moment/Torque (force * length): same dimension as J, own label
    # (see the UNIT_NS comment above for why).
    "Nm": (r"\mathrm{Nm}", J, 1),
    "kNm": (r"\mathrm{kNm}", J, 1000),
    # Second moment of area (Flaechentraegheitsmoment I), length^4.
    "m^4": (r"\mathrm{m}^4", m**4, 1),
    "cm^4": (r"\mathrm{cm}^4", m**4, 0.01**4),
    "mm^4": (r"\mathrm{mm}^4", m**4, 0.001**4),
    "W/(m^2*K)": (r"\frac{\mathrm{W}}{\mathrm{m}^{2}\,\mathrm{K}}", W / (m**2 * K), 1),
    "kW/(m^2*K)": (r"\frac{\mathrm{kW}}{\mathrm{m}^{2}\,\mathrm{K}}", W / (m**2 * K), 1000),
    "W/(m*K)": (r"\frac{\mathrm{W}}{\mathrm{m}\,\mathrm{K}}", W / (m * K), 1),
    "kW/(m*K)": (r"\frac{\mathrm{kW}}{\mathrm{m}\,\mathrm{K}}", W / (m * K), 1000),
    "W/m": (r"\frac{\mathrm{W}}{\mathrm{m}}", W / m, 1),
    "W/m^2": (r"\frac{\mathrm{W}}{\mathrm{m}^{2}}", W / (m**2), 1),
    "kW/m^2": (r"\frac{\mathrm{kW}}{\mathrm{m}^{2}}", W / (m**2), 1000),
    "J/(kg*K)": (r"\frac{\mathrm{J}}{\mathrm{kg}\,\mathrm{K}}", J / (kg * K), 1),
    "kJ/(kg*K)": (r"\frac{\mathrm{kJ}}{\mathrm{kg}\,\mathrm{K}}", J / (kg * K), 1000),
    "Wh/(kg*K)": (r"\frac{\mathrm{Wh}}{\mathrm{kg}\,\mathrm{K}}", J / (kg * K), 3600),
    "kWh/(kg*K)": (r"\frac{\mathrm{kWh}}{\mathrm{kg}\,\mathrm{K}}", J / (kg * K), 3_600_000),
    "J/kg": (r"\frac{\mathrm{J}}{\mathrm{kg}}", J / kg, 1),
    "kJ/kg": (r"\frac{\mathrm{kJ}}{\mathrm{kg}}", J / kg, 1000),
    "Wh/kg": (r"\frac{\mathrm{Wh}}{\mathrm{kg}}", J / kg, 3600),
    "kWh/kg": (r"\frac{\mathrm{kWh}}{\mathrm{kg}}", J / kg, 3_600_000),
    "J/mol": (r"\frac{\mathrm{J}}{\mathrm{mol}}", J / mol, 1),
    "kJ/mol": (r"\frac{\mathrm{kJ}}{\mathrm{mol}}", J / mol, 1000),
    "J/m^3": (r"\frac{\mathrm{J}}{\mathrm{m}^{3}}", J / (m**3), 1),
    "kJ/m^3": (r"\frac{\mathrm{kJ}}{\mathrm{m}^{3}}", J / (m**3), 1000),
    "Wh/m^3": (r"\frac{\mathrm{Wh}}{\mathrm{m}^{3}}", J / (m**3), 3600),
    "kWh/m^3": (r"\frac{\mathrm{kWh}}{\mathrm{m}^{3}}", J / (m**3), 3_600_000),
}

for _name, _entry in _GENERATED_DESIRED.items():
    DESIRED_UNIT_MAP.setdefault(_name, _entry)

UNIT_NAMES_REGEX = "|".join(
    sorted((re.escape(name) for name in UNIT_NS), key=len, reverse=True)
)

UNIT_PATTERN = re.compile(
    rf"(?P<num>\d+(\.\d+)?|\b\w+\b)\s*'(?P<unit>{UNIT_NAMES_REGEX})"
)


_BRACE_SUBSCRIPT_RE = re.compile(r"(\w+)_\{([^}]*)\}")
_COMMA_MARKER = "__calcpad_comma__"


def _mangle_brace_subscript(match: re.Match) -> str:
    base = match.group(1)
    content = match.group(2).replace(" ", "")
    mangled_content = content.replace(",", _COMMA_MARKER)
    return f"{base}_{mangled_content}"


def normalize_identifiers(text: str) -> str:
    # "m_{x,1}" -> "m_x__calcpad_comma__1": makes the comma safe for
    # sympify and our own parser (a comma otherwise separates function
    # arguments), without needing to support the braces themselves
    # anywhere else. var_to_latex() turns it back into a real comma for
    # display.
    text = _BRACE_SUBSCRIPT_RE.sub(_mangle_brace_subscript, text)

    return (
        text.replace("ϑ", "θ")
            .replace("∞", "__calcpad_infty__")
            .replace("ⅈ", "__calcpad_imag__")
    )


_MANGLED_SUBSCRIPT_RE = re.compile(rf"([^\W_]+)_(\w*?{_COMMA_MARKER}\w*)")


def restore_identifiers(text: str) -> str:
    """The text as the user typed it, for messages: the inverse of
    normalize_identifiers()."""
    text = text.replace("__calcpad_infty__", "∞").replace("__calcpad_imag__", "ⅈ")
    return _MANGLED_SUBSCRIPT_RE.sub(
        lambda m: f"{m.group(1)}_{{{m.group(2).replace(_COMMA_MARKER, ',')}}}", text
    )


@lru_cache(maxsize=4096)
def _convert_to_cached(expr, frozen_target):
    real_target = list(frozen_target) if isinstance(frozen_target, tuple) else frozen_target
    return sympy_convert_to(expr, real_target)


def freeze_target(target):
    return tuple(target) if isinstance(target, list) else target


def convert_to_cached(expr, target):
    return _convert_to_cached(expr, freeze_target(target))


def split_magnitude_unit(expr):
    if not hasattr(expr, "has") or not expr.has(*UNIT_VALUES):
        return expr, 1

    if isinstance(expr, sp.Mul):
        mag_factors = []
        unit_factors = []
        for factor in expr.args:
            if factor.has(*UNIT_VALUES):
                unit_factors.append(factor)
            else:
                mag_factors.append(factor)
        magnitude = sp.Mul(*mag_factors) if mag_factors else 1
        unit = sp.Mul(*unit_factors) if unit_factors else 1
        return magnitude, unit

    return 1, expr


def format_magnitude_decimal(mag, rel_tol=1e-4):
    try:
        mag_num = sp.N(mag)
    except Exception:
        mag_num = mag

    if getattr(mag_num, "is_real", False):
        try:
            value = float(mag_num)

            if value == 0:
                return "0"

            absval = abs(value)
            use_sci = absval < 1e-3 or absval >= 1e4
            sig_digits = max(1, int(sp.ceiling(-sp.log(rel_tol, 10))))

            if use_sci:
                sci = f"{value:.{sig_digits - 1}e}"
                base, exp = sci.split("e")
                base = base.rstrip("0").rstrip(".")
                exp_int = int(exp)
                return rf"{base}\cdot 10^{{{exp_int}}}"

            decimals = max(0, sig_digits - 1 - int(sp.floor(sp.log(absval, 10))))
            fixed = f"{value:.{decimals}f}".rstrip("0").rstrip(".")

            return "0" if fixed in {"-0", "-0.0", ""} else fixed

        except Exception:
            pass

    return latex(mag)


def has_only_units_and_numbers(expr):
    free_symbols = getattr(expr, "free_symbols", set())
    return all(sym in UNIT_VALUES for sym in free_symbols)


def strip_units_for_plot(expr):
    """Reduces an expression that may contain unit-bearing quantities
    (e.g. built from Quantity symbols like m, kg, N, ...) down to a
    plain numeric SymPy expression, so it can be lambdify()'d/plotted.

    Converts to SI base units first (so e.g. a value built from "kN"
    becomes a numeric multiple of the base kg*m/s**2 combination),
    then replaces the SEVEN ATOMIC base-unit symbols (BASE_UNITS: m,
    kg, s, A, K, mol, cd) with 1 -- NOT the full UNIT_VALUES list of
    43+ derived unit objects (kN, km, g, mm, ...). Substituting the
    full derived list in one combined .subs() call is unsafe here:
    SymPy resolves a dict-subs as a simultaneous replacement using its
    own internal ordering, and several derived unit objects are
    themselves compound expressions in terms of the same base symbols
    (e.g. "km" is literally 1000*m) -- mixing those into the same
    substitution as the bare "m -> 1" rule was observed to silently
    multiply results by spurious powers of 1000 (verified with a
    18750 - 7500*x_pos case turning into 18750000 - 7500000*x_pos).
    Since convert_to_cached(expr, BASE_UNITS) already guarantees every
    unit in the result is expressed purely via the 7 base symbols, only
    those need to be (and safely can be) substituted.

    The plotted variable itself (kept as the one remaining free
    symbol) is always treated as a plain, unitless number expressed in
    whatever base unit the rest of the formula implies -- matches how
    "plot(f(x), x, 0, 2.5)" is meant to be read: x runs from 0 to 2.5
    in that implied base unit (e.g. meters for a formula built from
    lengths in meters).

    Deliberately does NOT attempt to also report back which unit that
    was (e.g. for an axis label): for the common case where the plot
    variable is combined with a real quantity via "+"/"-" (e.g.
    "F * (L - x)"), that combination is only dimensionally consistent
    AFTER this substitution, not before -- so there is no well-formed
    single "unit" to read off beforehand without already assuming the
    same base-unit convention. Left as a known, deliberate limit (the
    plot's y-axis is labelled generically instead, see
    mathlib/plotting.py).
    """
    try:
        expr_base = convert_to_cached(expr, BASE_UNITS)
    except Exception:
        expr_base = expr

    if not (hasattr(expr_base, "has") and expr_base.has(*UNIT_VALUES)):
        return expr_base

    return expr_base.subs({unit: 1 for unit in BASE_UNITS})


@lru_cache(maxsize=1024)
def _base_dimension(dimension):
    """The dimension in the seven SI base dimensions.

    SymPy keeps the name a unit was defined with: 5'kN/(2'm^2) has the
    dimension mass/(length*time**2), 1'kPa the dimension "pressure".
    Compared as they are, the two look incompatible."""
    if dimension == 1:
        return dimension
    powers = SI.get_dimension_system().get_dimensional_dependencies(Dimension(dimension))
    return sp.Mul(*[base.name ** power for base, power in powers.items()])


def check_addition_dimensions(left, right):
    """Raises ValueError if `left` and `right` are both fully known
    quantities (has_only_units_and_numbers(), i.e. no still-unassigned
    free variable on either side) but have physically incompatible
    dimensions, e.g. 10'kg + 5'm/s^2.

    Deliberately does NOT fire when either side still contains a real
    free symbol (an unassigned variable): a formula like "F := m + a"
    written before m/a are assigned is a supported, purely symbolic use
    case (see mathlib/sympy_bridge.py's symbolic-placeholder handling)
    and must keep working.

    Additions across different but COMPATIBLE units (e.g. 5'kg +
    200'g, both mass) are unaffected: SymPy already merges same-symbol
    unit factors into a single term while building the Add (see
    normalize_numeric_quantity()), so those never reach this check as
    separate terms in the first place -- only genuinely incompatible
    dimensions survive as a multi-term Add.
    """
    if not (has_only_units_and_numbers(left) and has_only_units_and_numbers(right)):
        return

    # An exact zero is dimension-neutral: SymPy collapses "0 * unit" to a
    # plain 0 (the unit falls out), and 0 + 15'm is physically fine.
    if left == 0 or right == 0:
        return

    dim_left = _base_dimension(SI.get_dimensional_expr(left))
    dim_right = _base_dimension(SI.get_dimensional_expr(right))

    if dim_left != dim_right:
        raise ValueError(
            f"Cannot add/subtract incompatible units "
            f"(dimension [{dim_left}] vs [{dim_right}])"
        )


def known_dimension(expr):
    """Returns the dimension of `expr` in SI base dimensions if it is a fully
    known scalar quantity (only numbers and units, no free variable
    left), otherwise None -- meaning "nothing to check here".

    None is also returned for anything SymPy's dimension machinery
    can't interpret (matrices, lists, unevaluated exotic functions,
    ...): the dimension checks below must only ever ADD errors for
    clearly wrong unit usage, never break an expression that worked
    before.
    """
    if not isinstance(expr, sp.Expr):
        return None

    if not has_only_units_and_numbers(expr):
        return None

    try:
        return _base_dimension(SI.get_dimensional_expr(expr))
    except Exception:
        return None


def _to_pure_number(expr):
    """A dimensionless quantity may still carry unit symbols that only
    cancel by a numeric factor (e.g. 5'min / 30'h -> minute/hour, or
    10'kg / 5'g). Converts such an expression to base units so that a
    plain number remains. Returns `expr` unchanged if there are no unit
    symbols in it or the conversion isn't possible.
    """
    if not expr.free_symbols:
        return expr

    try:
        converted = convert_to_cached(expr, BASE_UNITS)
    except Exception:
        return expr

    return converted if not converted.free_symbols else expr


def require_dimensionless(expr, what):
    """Ensures `expr` -- an exponent (`what` = "Exponent") or a function
    argument (`what` = "Argument of log()", ...) -- is dimensionless.

    Physically, x^y, exp(y), log(y), sin(y), ... are only defined for a
    dimensionless y: "5 m ^ 10 kg" or "log(10 kg)" have no meaning, and
    SymPy would happily keep them as an unevaluated Pow()/log() over
    unit symbols, which then falls apart in the result formatting
    (garbled LaTeX like "1 (5.0 m)^(10.0 kg)"). Raises ValueError with
    a clear message instead.

    A dimensionless quantity that still contains unit symbols (e.g.
    "b/d" with b in kg and d in g) is returned converted to a plain
    number, so it can be used as an exponent/argument as usual.

    Like check_addition_dimensions(), this deliberately stays silent as
    long as `expr` still contains a real free symbol (an unassigned
    variable): purely symbolic formulas such as "f := a^b" before a/b
    are assigned must keep working. Returns the (possibly converted)
    expression.
    """
    dim = known_dimension(expr)

    if dim is None or dim == 1:
        return _to_pure_number(expr) if dim == 1 else expr

    raise ValueError(f"{what} must be dimensionless (got dimension [{dim}])")


def require_same_dimension(name, args):
    """For functions like atan2(y, x) whose arguments may carry a unit
    but must share the SAME dimension (a ratio is formed internally).
    Raises ValueError on a mismatch and returns the arguments converted
    to base units otherwise, so that e.g. atan2(3'm, 4'cm) is computed
    on consistent numbers. Silent for arguments that aren't fully known
    quantities (see require_dimensionless()).
    """
    dims = [known_dimension(arg) for arg in args]
    known = [dim for dim in dims if dim is not None]

    if len(set(known)) > 1:
        shown = " vs ".join(f"[{dim}]" for dim in known)
        raise ValueError(
            f"Arguments of {name}() must have the same dimension "
            f"(dimension {shown})"
        )

    if len(known) != len(args):
        return tuple(args)

    converted = []
    for arg in args:
        try:
            converted.append(convert_to_cached(arg, BASE_UNITS))
        except Exception:
            converted.append(arg)
    return tuple(converted)


_RELATIONS = {
    "<": sp.Lt, "<=": sp.Le, ">": sp.Gt, ">=": sp.Ge, "==": sp.Eq, "!=": sp.Ne,
}

# Two computed floats count as equal if they differ by less than this
# fraction of the larger one: 0.1 + 0.2 == 0.3 is true, and "<=" holds
# for a value that reaches its limit up to rounding noise.
COMPARISON_REL_TOL = 1e-12


def base_magnitude(value, what: str):
    """Plain real number of a fully known quantity in SI base units
    (5'kN -> 5000). Raises ValueError for anything that is not a real
    number or quantity."""
    try:
        magnitude, _ = split_magnitude_unit(convert_to_cached(value, BASE_UNITS))
        number = sp.N(magnitude)
    except Exception:
        raise ValueError(f"{what} must be a number or a quantity.")

    if not number.is_number or not number.is_real:
        raise ValueError(f"{what} must be a real number or quantity.")
    return float(number)


def substitute_symbols(expr, mapping: dict, opaque: tuple = ()):
    """Replaces variables (sp.Symbol) in `expr` WITHOUT touching the
    unit objects in it.

    Do not use expr.subs()/xreplace() for this when `expr` may contain
    units: a SymPy Quantity keeps its abbreviation as a Symbol among
    its arguments ("second" has the abbreviation Symbol("s"), "meter"
    Symbol("m"), ...). subs() descends into these arguments, so
    replacing a user variable named s, m, g, A, K, N ... silently
    rewrites the unit itself (seen as a unit "(2.0*meter)" where
    "second" had been).

    opaque: function classes whose arguments are left alone. Used when
    a variable is replaced by "variable * unit": inside prop()/haprop()
    (mathlib/fluids.py) the variable already stands for a plain SI
    number and must not get a unit.
    """
    if isinstance(expr, Quantity) or (opaque and isinstance(expr, opaque)):
        return expr
    if expr in mapping:
        return mapping[expr]
    if not getattr(expr, "args", None):
        return expr
    return expr.func(*[substitute_symbols(arg, mapping, opaque) for arg in expr.args])


def _map_expressions(value, change):
    """`change` applied to every expression in nested lists/tuples/dicts."""
    if isinstance(value, dict):
        return {_map_expressions(k, change): _map_expressions(v, change) for k, v in value.items()}
    if type(value) in (list, tuple, set):
        return type(value)(_map_expressions(item, change) for item in value)
    if isinstance(value, sp.MatrixBase):
        return value.applyfunc(change)
    return change(value) if isinstance(value, sp.Basic) else value


def protect_units(function):
    """For SymPy functions with an unknown/variable (solve, integrate, ...).

    They use subs() internally, with the effect described in
    substitute_symbols(): in "m = solve(Eq(p*V, m*R*T), m)" the unknown
    m also was the abbreviation inside the unit meter, and the result
    came with a broken unit ("0^2 kg/m^2" instead of kg). So variables
    named like a unit get a placeholder during the call. Without such a
    name, or without units, nothing changes.
    """
    @functools.wraps(function)
    def protected(*args, **kwargs):
        symbols, units = set(), set()

        def collect(expr):
            symbols.update(expr.atoms(sp.Symbol))
            units.update(expr.atoms(Quantity))
            return expr

        _map_expressions(args, collect)
        if not units:
            return function(*args, **kwargs)

        # the base units too: they can appear during the calculation
        names = {str(unit.abbrev) for unit in units.union(BASE_UNITS)}
        placeholders = {
            symbol: sp.Dummy(symbol.name, **symbol.assumptions0)
            for symbol in symbols if symbol.name in names
        }
        if not placeholders:
            return function(*args, **kwargs)

        originals = {dummy: symbol for symbol, dummy in placeholders.items()}
        protected_args = _map_expressions(args, lambda e: substitute_symbols(e, placeholders))
        try:
            result = function(*protected_args, **kwargs)
        except Exception as exc:
            if len(exc.args) == 1 and isinstance(exc.args[0], str):     # a Dummy m is written "_m"
                text = exc.args[0]
                for symbol in originals.values():
                    text = re.sub(rf"(?<!\w)_{re.escape(symbol.name)}(?!\w)", lambda _: symbol.name, text)
                exc.args = (text,)
            raise
        return _map_expressions(result, lambda e: substitute_symbols(e, originals))

    return protected


def _unit_of_unknown(left, right, unknown):
    """Unit (SI base units) the unknown of "left < right" must have so
    that both sides fit, e.g. second for x*2'm/s > 3'm. None if it
    cannot be told (not a polynomial in the unknown) or if nothing
    depends on it (x*F > 0). Raises ValueError if no unit fits."""
    numerator = sp.fraction(sp.together(convert_to_cached(left - right, BASE_UNITS)))[0]
    try:
        terms = sp.Poly(sp.expand(numerator), unknown).terms()
    except sp.PolynomialError:
        return None

    units = []
    for (power,), factor in terms:
        # other variables without a value count as plain numbers
        parts = {
            split_magnitude_unit(substitute_symbols(part, {s: sp.Integer(1) for s in part.atoms(sp.Symbol)}))[1]
            for part in sp.Add.make_args(sp.expand(factor))
        }
        if len(parts) > 1:
            raise ValueError("The units in the inequality do not fit together.")
        units.append((power, parts.pop()))
    if len(units) < 2:
        return None

    (high, first_unit), (low, second_unit) = units[0], units[1]
    result = sp.powdenest((second_unit / first_unit) ** sp.Rational(1, high - low), force=True)
    for power, unit in units[2:]:
        if sp.simplify(first_unit * result ** (high - power) / unit) != 1:
            raise ValueError("The units in the inequality do not fit together.")
    return result


@protect_units
def add_units_to_bounds(solution, comparisons, unknown):
    """The bounds in the solution of an inequality, with their unit.

    compare_values() removes the units of an open comparison (if() and
    plot() need plain numbers), so solve(x*2'm/s > 3'm, x) comes back
    as 3/2 < x, in SI base units. comparisons: the (left, right) sides
    with units."""
    if not isinstance(unknown, sp.Symbol) or not isinstance(solution, (Relational, sp.And, sp.Or)):
        return solution

    found = {
        unit for left, right in comparisons
        if (left - right).has(Quantity)
        and (unit := _unit_of_unknown(left, right, unknown)) is not None
    }
    if len(found) > 1:
        raise ValueError("The units in the inequalities do not fit together.")
    if not found or found == {sp.Integer(1)}:
        return solution
    unit = found.pop()

    relations = solution.atoms(Relational)
    if any(unknown not in r.args or all(side.has(unknown) for side in r.args) for r in relations):
        return solution     # not solved for the unknown (F*x > 3, sign of F not known)

    def with_unit(part):
        if isinstance(part, (sp.And, sp.Or)):
            # without "x < oo", which says nothing
            finite = [arg for arg in part.args
                      if not (isinstance(arg, Relational) and any(s.is_infinite for s in arg.args))]
            if len(finite) == 1:
                return with_unit(finite[0])
            return part.func(*[with_unit(arg) for arg in finite or part.args], evaluate=False)
        sides = [s if s == unknown or s == 0 or s.is_infinite else s * unit for s in part.args]
        return part.func(*sides, evaluate=False)

    return with_unit(solution)


def require_comparable(what: str, values) -> None:
    """All fully known values must share one dimension (an exact 0 fits
    every dimension, like in an addition)."""
    dims = []
    for value in values:
        dim = known_dimension(value)
        if dim is not None and value != 0:
            dims.append(dim)

    if len(set(dims)) > 1:
        shown = " vs ".join(f"[{dim}]" for dim in dict.fromkeys(dims))
        raise ValueError(f"{what} incompatible units (dimension {shown})")


def compare_values(op: str, left, right):
    """Evaluates "left op right" (op: < <= > >= == !=).

    Two fully known quantities give sp.true / sp.false; they need the
    same dimension (5'm < 3'kg is an error, a plain 0 compares with
    anything), and different units of one dimension are compared by
    their real size (900'mm < 1'm).

    If a variable without a value is involved (a formula inside a
    user-defined function that is plotted or solved), a symbolic
    relation is returned instead, with the units removed like for
    plot() -- it can then only be used as the condition of if().
    """
    for side in (left, right):
        if not isinstance(side, sp.Expr) or isinstance(side, sp.MatrixBase):
            raise ValueError("Only numbers and quantities can be compared.")

    if has_only_units_and_numbers(left) and has_only_units_and_numbers(right):
        require_comparable("Cannot compare", (left, right))
        a = base_magnitude(left, "A compared value")
        b = base_magnitude(right, "A compared value")
        equal = abs(a - b) <= COMPARISON_REL_TOL * max(abs(a), abs(b))

        result = {
            "<": a < b and not equal,
            "<=": a < b or equal,
            ">": a > b and not equal,
            ">=": a > b or equal,
            "==": equal,
            "!=": not equal,
        }[op]
        return sp.true if result else sp.false

    return _RELATIONS[op](strip_units_for_plot(left), strip_units_for_plot(right))


def normalize_numeric_quantity(expr):
    try:
        if has_only_units_and_numbers(expr):
            try:
                expr = convert_to_cached(expr, BASE_UNITS)
            except Exception:
                pass

            # Fast path: evaluate numerically FIRST. For "number * units"
            # (the normal case) that is already the final form and
            # simplify() would only burn time (seconds for a long sum
            # of exp/cos terms, trigsimp/factor on numeric constants).
            # Anything not of that simple shape (sums of different unit
            # terms, complex numbers, functions of units, ...) still
            # takes the original simplify() path below.
            try:
                numeric = sp.N(expr)
                coeff, rest = numeric.as_coeff_Mul()
                if coeff.is_number and not rest.atoms(sp.Add, sp.Function):
                    return numeric
            except Exception:
                pass

            try:
                return sp.N(sp.simplify(expr))
            except Exception:
                return sp.N(expr)
    except Exception:
        pass

    return expr


def _total_scale_factor(expr):
    """Product of the SI scale factors of all quantities in a unit
    expression (same logic as sympy's convert_to(), without its
    expensive matrix solve)."""
    if isinstance(expr, sp.Mul):
        return reduce(lambda x, y: x * y, [_total_scale_factor(a) for a in expr.args])
    if isinstance(expr, sp.Pow):
        return _total_scale_factor(expr.base) ** expr.exp
    if isinstance(expr, Quantity):
        return SI.get_quantity_scale_factor(expr)
    return expr


def _unit_signature(unit):
    """(dimension, scale) of a unit expression, cheap to compute.

    Two units have the same signature exactly when convert_to(a / b,
    BASE_UNITS) == 1, i.e. when they are the same physical unit up to
    naming (e.g. N and kg*m/s^2, or Hz and 1/s).
    """
    unit = sp.sympify(unit)
    dimension = Dimension(SI.get_dimensional_expr(unit))
    dependencies = SI.get_dimension_system().get_dimensional_dependencies(
        dimension, mark_dimensionless=True
    )
    # Float exponents (e.g. m**2.0 after a float computation) must equal
    # the integer ones: since SymPy 1.13 Float(2.0) != Integer(2).
    exponents = frozenset(
        (base_dimension, sp.Rational(exponent) if isinstance(exponent, sp.Float) else exponent)
        for base_dimension, exponent in dependencies.items()
    )
    return exponents, _total_scale_factor(unit)


_PRETTY_INDEX = None


def _pretty_index():
    """PRETTY_UNITS grouped by dimension, in the original order (the
    first matching entry wins, as before). Built once, on first use;
    takes a few milliseconds, so it is also fine in a fresh process."""
    global _PRETTY_INDEX
    if _PRETTY_INDEX is None:
        index = {}
        for candidate, latex_str in PRETTY_UNITS:
            dimension, scale = _unit_signature(candidate)
            index.setdefault(dimension, []).append((scale, latex_str))
        _PRETTY_INDEX = index
    return _PRETTY_INDEX


def _find_pretty_latex_fast(unit):
    """Looks the unit up by (dimension, scale): ONE cheap signature
    instead of one sympy conversion per PRETTY_UNITS entry (was ~130
    matrix solves per result). Returns None if there is no entry."""
    dimension, scale = _unit_signature(unit)
    for candidate_scale, latex_str in _pretty_index().get(dimension, ()):
        if abs(sp.N(scale / candidate_scale) - 1) < 1e-12:
            return latex_str
    return None


def _find_pretty_latex_slow(unit):
    """The original search (one convert_to per entry). Kept as the
    fallback if the fast lookup ever raises, and as the reference the
    tests compare the fast lookup against."""
    for candidate, latex_str in PRETTY_UNITS:
        try:
            ratio = convert_to_cached(unit / candidate, BASE_UNITS)
            if not ratio.has(*UNIT_VALUES) and ratio == 1:
                return latex_str
        except Exception:
            continue
    return None


def unit_to_pretty_latex(unit):
    try:
        found = _find_pretty_latex_fast(unit)
    except Exception:
        found = _find_pretty_latex_slow(unit)

    if found is not None:
        return found

    try:
        unit_base = convert_to_cached(unit, BASE_UNITS)
    except Exception:
        unit_base = unit

    return _base_units_to_latex(unit_base) or latex(unit_base)


_BASE_UNIT_NAMES = (
    (kg, "kg"), (m, "m"), (s, "s"), (A, "A"), (K, "K"), (mol, "mol"), (cd, "cd"),
)


def _base_units_to_latex(unit_base):
    """A product of powers of the SI base units in the same style as
    the unit tables, e.g. \\frac{\\mathrm{kg}}{\\mathrm{m}^{4}\\,\\mathrm{s}^{2}}
    (SymPy's own printer writes \\text{...} and no thin spaces).
    Returns None for anything that is not such a product."""
    try:
        powers = dict(sp.sympify(unit_base).as_powers_dict())
    except Exception:
        return None

    numerator, denominator = [], []
    for symbol, name in _BASE_UNIT_NAMES:
        exponent = powers.pop(symbol, 0)
        if exponent == 0:
            continue
        if not exponent.is_number or not exponent.is_real:
            return None
        size = abs(exponent)
        shown = str(int(size)) if size == int(size) else f"{float(size):g}"
        text = rf"\mathrm{{{name}}}" if shown == "1" else rf"\mathrm{{{name}}}^{{{shown}}}"
        (numerator if exponent > 0 else denominator).append(text)

    if any(factor != 1 for factor in powers) or not (numerator or denominator):
        return None

    top = r"\,".join(numerator) or "1"
    if not denominator:
        return top
    bottom = r"\,".join(denominator)
    return rf"\frac{{{top}}}{{{bottom}}}"


_UNWRAPPED_UNIT_LATEX = frozenset({r"^\circ"})


def wrap_unit_latex(unit_latex: str) -> str:
    """Wraps the LaTeX of a COMPLETE unit (e.g. "\\mathrm{kg}",
    "\\frac{\\mathrm{kN}}{\\mathrm{m}^{2}}", "^\\circ") in the
    \\engiunit{...} marker macro, so units can be displayed smaller
    than the numbers/variables next to them.

    Deliberately a macro around the WHOLE unit rather than a size
    command per \\mathrm{...}: exponents and fraction bars belong to
    the unit as a whole and must scale with it.

    The macro is defined where the LaTeX is finally rendered, NOT here
    (so the size lives in exactly one place per target):
      - web view:  templates/index.html (MathJax macro -> CSS class
                   "engi-unit") + static/main.css (font-size from the
                   "Unit font size" setting, default 100%)
      - .tex file: core/latex_export.py (\\newcommand in the preamble,
                   same setting)
    Returned unchanged (NOT wrapped): an empty unit (dimensionless),
    and the bare degree sign of an angle ("^\\circ", unit "deg"): that is
    a symbol attached to the number rather than a unit abbreviation,
    and shrunk (e.g. to 75%, as a superscript without a base) it becomes an
    almost invisible dot. "^\\circ\\mathrm{C}" (degrees Celsius) IS wrapped.
    """
    if not unit_latex or unit_latex in _UNWRAPPED_UNIT_LATEX:
        return unit_latex
    return rf"\engiunit{{{unit_latex}}}"


def scalar_parts(expr, rel_tol=1e-4):
    """(LaTeX of the rounded number, LaTeX of the unit or "") of a
    computed scalar -- the two halves of format_scalar_with_unit(), for
    callers that place the unit themselves (matrices)."""
    try:
        value_for_output = convert_to_cached(expr, BASE_UNITS)
        value_for_output = normalize_numeric_quantity(value_for_output)
    except Exception:
        value_for_output = expr

    mag, unit = split_magnitude_unit(value_for_output)
    mag_str = format_magnitude_decimal(mag, rel_tol=rel_tol)

    try:
        unit_simpl = convert_to_cached(unit, BASE_UNITS)
    except Exception:
        unit_simpl = unit

    if unit == 1 or not getattr(unit_simpl, "has", lambda *args: False)(*UNIT_VALUES):
        return mag_str, ""

    return mag_str, unit_to_pretty_latex(unit)


def format_scalar_with_unit(expr, rel_tol=1e-4):
    mag_str, unit_latex = scalar_parts(expr, rel_tol=rel_tol)
    if not unit_latex:
        return mag_str
    return rf"{mag_str}\,{wrap_unit_latex(unit_latex)}"


def _base_symbol_to_latex(base: str) -> str:
    """Renders a single base symbol (no subscript) to LaTeX: a leading
    "Δ" combined with a Greek letter (e.g. "Δω" -> "\\Delta\\omega"),
    a plain Greek letter (GREEK_VARS), or an untouched passthrough for
    anything else (e.g. "Q" stays "Q"). Factored out of var_to_latex()
    so the accent handling below (see _ACCENT_RE) can render an
    accent's base symbol with exactly the same rules as a normal,
    subscript-only variable's base.
    """
    if base.startswith("Δ") and base[1:] in GREEK_VARS:
        return r"\Delta" + GREEK_VARS[base[1:]]
    return GREEK_VARS.get(base, base)


def _render_subscript(base_latex: str, index: str) -> str:
    """Given an already-rendered base symbol's LaTeX and the raw
    (already normalize_identifiers()'d) subscript text after the
    first "_", renders the full "base_{subscript}" LaTeX.

    Handles: a Greek-letter subscript (F_ω), a comma-subscript coming
    from "name_{a,b}" input (see normalize_identifiers()/
    _COMMA_MARKER), a nested "base_sub_more" subscript, and the plain
    text fallback. Factored out of var_to_latex() so the accent
    handling below (Q__dot_max -> "\\dot{Q}_{\\text{max}}") can reuse
    the exact same subscript rules on an already-accented base instead
    of duplicating this logic.
    """
    if index in GREEK_VARS:
        return rf"{base_latex}{GREEK_VARS[index]}"

    if _COMMA_MARKER in index:
        # Originally came from "name_{a,b}" syntax (see
        # normalize_identifiers()). The whole remainder is treated as
        # ONE flat text index -- the generic nesting logic below would
        # get confused by the underscores inside the marker itself.
        restored = index.replace(_COMMA_MARKER, ",")
        safe_index = restored.replace("\\", r"\\").replace("_", r"\_")
        return rf"{base_latex}_{{\text{{{safe_index}}}}}"

    if "_" in index:
        index_base, index_suffix = index.split("_", 1)
        index_base = normalize_identifiers(index_base)
        index_base_latex = GREEK_VARS.get(index_base, index_base)
        safe_suffix = index_suffix.replace("\\", r"\\").replace("_", r"\_")
        return rf"{base_latex}{index_base_latex}_{{\text{{{safe_suffix}}}}}"

    safe_index = index.replace("\\", r"\\").replace("_", r"\_")
    return rf"{base_latex}_{{\text{{{safe_index}}}}}"


# Accent notation: "Q__dot" -> \dot{Q}, "Q__bar" -> \bar{Q}, etc. --
# double underscore (never a single one, which is already the existing
# subscript separator: "Q_dot" keeps meaning a literal text subscript
# "dot", completely unchanged) directly after the base symbol, BEFORE
# any subscript. Combines with everything a plain variable already
# supports: Greek base symbols ("ω__dot" -> \dot{\omega}), and any
# subscript form including the "name_{a,b}" comma syntax
# ("Q__dot_{1,x}" -> \dot{Q}_{\text{1,x}}", since
# normalize_identifiers() mangles the "_{...}" part into the
# _COMMA_MARKER form -- see _BRACE_SUBSCRIPT_RE -- long before this
# regex ever runs, so "__dot_{1,x}" and "__dot_1_x" both arrive here
# already in the same plain-underscore shape).
#
# Purely a rendering-layer feature (var_to_latex() is the single,
# central place every identifier -- LHS variable name or a reference
# inside a formula -- goes through, see rendering/latex_input.py). No
# lexer/parser changes needed: "Q__dot" is already a perfectly valid
# identifier (double underscore is just two underscore characters),
# so it works as a real, reusable SymPy variable name from the start
# -- unlike typing raw LaTeX like "\dot{Q}" directly (see the git
# history around this feature for why that never actually worked).
ACCENT_MACROS = {
    "dot": r"\dot",
    "bar": r"\bar",
    "hat": r"\hat",
    "tilde": r"\tilde",
}

_ACCENT_RE = re.compile(
    r"^(?P<base>[^_]+)__(?P<accent>" + "|".join(ACCENT_MACROS) + r")(?P<rest>_.*)?$"
)


def wrap_sheet_prefix_latex(sheet_name: str) -> str:
    r"""LaTeX of the sheet prefix of a sheet reference ("S1::" in
    "S1::L"), wrapped in the \engisheet{...} marker macro so it can be
    shown smaller than the variable behind it (the "Sheet prefix size"
    setting). Like \engiunit, the macro is defined where the LaTeX is
    finally rendered: templates/index.html (MathJax) and
    core/latex_export.py (.tex).
    """
    safe = sheet_name.replace("_", r"\_")
    return rf"\engisheet{{\mathrm{{{safe}}}{{::}}}}"


def var_to_latex(var_name: str) -> str:
    if var_name.startswith(VAR_SYMBOL_PREFIX):
        var_name = var_name[len(VAR_SYMBOL_PREFIX):]

    if "\\" in var_name:
        # The left side of "=" is raw user text. A backslash would start
        # a LaTeX command there (MathJax's \href{javascript:...} among
        # them), so such a name is shown as plain text instead.
        return text_to_latex(var_name)

    if "::" in var_name:
        sheet_name, _, rest = var_name.partition("::")
        return wrap_sheet_prefix_latex(sheet_name) + var_to_latex(rest)

    var_name = normalize_identifiers(var_name)

    accent_match = _ACCENT_RE.match(var_name)
    if accent_match:
        base = normalize_identifiers(accent_match.group("base"))
        accent_latex = ACCENT_MACROS[accent_match.group("accent")]
        accented_base = rf"{accent_latex}{{{_base_symbol_to_latex(base)}}}"

        rest = accent_match.group("rest")
        if not rest:
            return accented_base

        index = normalize_identifiers(rest[1:])
        return _render_subscript(accented_base, index)

    if var_name.startswith("Δ") and "_" not in var_name:
        base = var_name[1:]
        if base in GREEK_VARS:
            return r"\Delta" + GREEK_VARS[base]

    if "_" not in var_name:
        return GREEK_VARS.get(var_name, var_name)

    base, index = var_name.split("_", 1)
    base = normalize_identifiers(base)
    index = normalize_identifiers(index)
    base_latex = _base_symbol_to_latex(base)

    return _render_subscript(base_latex, index)


def is_dimensionless_number(val):
    try:
        val_simpl = convert_to_cached(val, BASE_UNITS)
    except Exception:
        val_simpl = val

    if isinstance(val_simpl, (list, tuple, dict)):
        return None

    mag, unit = split_magnitude_unit(val_simpl)
    if unit != 1:
        return None
    if bool(getattr(mag, "is_number", False)):
        return sp.N(mag)
    return None


_LATEX_TEXT_ESCAPES = {
    # Order/completeness matters: a per-character mapping (instead of
    # several .replace() calls in sequence) avoids a "\" newly inserted
    # by an earlier substitution getting escaped again itself. Without
    # this complete escaping, a comment like "50% off" would break the
    # whole LaTeX export (real pdflatex treats "%" as a comment
    # character -- MathJax in the browser is more lenient and displayed
    # the text correctly anyway, which is why the bug wasn't visible
    # just by looking at it in the browser).
    #
    # The SAME string is also typeset by MathJax in the browser; the
    # \textbackslash / \textasciicircum / \textasciitilde macros are
    # defined for it in templates/index.html.
    "\\": r"\textbackslash{}",
    "%": r"\%",
    "#": r"\#",
    "$": r"\$",
    "{": r"\{",
    "}": r"\}",
    "&": r"\&",
    "_": r"\_",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
}


def make_safe_text_latex(text: str) -> str:
    return "".join(_LATEX_TEXT_ESCAPES.get(ch, ch) for ch in text)


_SPACE_RUN_RE = re.compile(r" {2,}|^ | $")


def text_to_latex(text: str, command: str = "text") -> str:
    """Wraps plain text in \\text{...} (or \\textbf{...}) AND keeps
    runs of spaces: inside \\text MathJax (and LaTeX) collapse several
    spaces to one, and leading/trailing spaces vanish. Each space of
    such a run is therefore emitted as a math-mode "\\ " between two
    \\text pieces, which both MathJax and pdflatex render at full width.
    """
    pieces = []
    pos = 0
    for match in _SPACE_RUN_RE.finditer(text):
        if match.start() > pos:
            pieces.append(rf"\{command}{{{make_safe_text_latex(text[pos:match.start()])}}}")
        pieces.append(r"\ " * len(match.group()))
        pos = match.end()
    if pos < len(text) or not pieces:
        pieces.append(rf"\{command}{{{make_safe_text_latex(text[pos:])}}}")
    return "".join(pieces)


def error_to_latex(prefix: str, exc: Exception) -> str:
    return text_to_latex(f"{prefix} -- {exc}")
