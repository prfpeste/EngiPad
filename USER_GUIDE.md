# EngiPad – User Guide

EngiPad is a calculation notebook for engineers. You write directly in the typeset document (LaTeX via MathJax): click a line, edit its input, and the result appears as soon as you leave the line. If you prefer, open the plain text editor on the left with the first button of the toolbar and type the whole sheet there. EngiPad needs no internet connection: MathJax and the fonts are part of the program. The only exception is the optional AI assistant, which is off unless you switch it on (see [AI assistant](#17-ai-assistant)). This guide covers everything you can do with it.

**Contents**

1. [The interface](#1-the-interface)
2. [Basics: assignments and calculations](#2-basics-assignments-and-calculations)
3. [Units](#3-units)
4. [Symbolic math](#4-symbolic-math)
5. [Equations and solving](#5-equations-and-solving)
6. [Sums, products, limits](#6-sums-products-limits)
7. [Vectors and matrices](#7-vectors-and-matrices)
8. [Plots](#8-plots)
9. [Pictures](#9-pictures)
10. [Comments and text](#10-comments-and-text)
11. [Variable names: Greek letters, subscripts, accents](#11-variable-names-greek-letters-subscripts-accents)
12. [Worksheets (several sheets in one file)](#12-worksheets-several-sheets-in-one-file)
13. [Calculating: button, Ctrl+Enter, live update](#13-calculating-button-ctrlenter-live-update)
14. [Settings](#14-settings)
15. [Saving, loading, printing, exporting](#15-saving-loading-printing-exporting)
16. [Errors and limits](#16-errors-and-limits)
17. [AI assistant](#17-ai-assistant)
18. [Quick reference](#18-quick-reference)

---

## 1. The interface

- **Top:** the toolbar across the whole window: the buttons for your input on the left, *Help*, *Print*, *LaTeX export* and *Info* on the right; when the AI assistant is switched on, its button is at the far right.
- **Middle:** the document: the formulas and plots, where you write (see [Writing in the document](#writing-in-the-document)).
- **Left, if opened:** the text editor with the whole input as plain text. EngiPad starts with it folded away; the first button of the toolbar brings it in. The line numbers on its left count the lines of the sheet shown; error messages use the same numbers (*Error in line 3*). The spacing of the lines can be set in [Settings](#14-settings).
- **Bottom:** the sheet tabs (see [Worksheets](#12-worksheets-several-sheets-in-one-file)) and, in the web version, the status line while Python loads.

**Buttons on the left of the toolbar**

| Button | Function |
|---|---|
| Text editor (first button, a framed rectangle) | Fold the text editor away or bring it back; see [Writing in the document](#writing-in-the-document) |
| New calculation | Start again with one empty sheet; see below |
| Open | Load a text file into the editor |
| Save | Download the editor content as a text file |
| Undo / Redo | Take back or restore your last changes (also `Ctrl+Z` / `Ctrl+Y`); see below |
| Calculate | Evaluate the input (also `Ctrl+Enter`) |
| Greek | Insert Greek letters and symbols |
| Functions | Insert snippets for the power `x^y` (button xʸ), `sqrt`, the y-th root `root` (button ʸ√x), `sin`, `cos`, `log`, `erf`, `erfc`, `prop`, `haprop`, `min`, `max`, `round`, `if`, … |
| Equations & calculus | Insert `diff`, `integrate`, `nintegrate`, `Eq`, `solve`, `sum`, `prod`, `lim`, `simplify`, `expand`, `factor`, `assume`, … |
| Matrices & vectors | Insert matrix and vector snippets, `interp`, `interp2` |
| Plot | *2D plot f(x)* inserts `plot(...)` for a function, *2D plot x,y* inserts `plot_xy(...)` for points and state diagrams (see [Plots](#8-plots)) |
| Insert image | Add a PNG picture and insert its `picture(...)` line (see [Pictures](#9-pictures)) |
| Settings | Rounding, font sizes, timeout, image limit, live update, … (see [Settings](#14-settings)) |

**When the toolbar is too narrow** (a small window, or EngiPad embedded in a narrow page such as a Moodle question), the buttons that no longer fit move, starting from the right, into a menu: the button with three lines (☰) at the end of the input buttons. Click it to see them one below the other; a button that opens a menu (Greek, Functions, Settings, …) opens it next to the list. *New calculation*, *Open*, *Save*, *Undo*, *Redo* and *Calculate* always stay in the toolbar. When there is room again, the buttons move back. On a phone, *Help*, *Print*, *LaTeX export* and *Info* get a second row of their own.

**New calculation.** This button replaces the whole file (all sheets) by one empty sheet and clears the output. If the editor is not empty, EngiPad asks first. *Undo* brings the previous calculation back. Not to be confused with *New sheet* at the bottom of the window, which adds a sheet to the file (see [Worksheets](#12-worksheets-several-sheets-in-one-file)).

**Automatic backup.** EngiPad starts with an empty sheet. Your input (including pictures, as far as the browser storage allows) is kept in the browser while you type: if the page is reloaded, it is brought back. Embedded in a **Moodle question**, every question keeps its own backup: the first view of a question starts empty, *Check* (which reloads the page) brings your own calculation back and calculates it again, another question or a new attempt starts empty. The backups of the last 20 questions are kept. To keep your work for later, save it as a file (*Save*).

**Undo and redo.** The two arrow buttons (between *Save* and *Calculate*) work on the whole file: typing, inserted snippets and pictures, and also adding, deleting and renaming sheets (including the rewritten `Sheet::var` references). They are greyed out when there is nothing to undo or redo. Typing is grouped into sensible steps: a short pause, Enter, pasting, cutting or switching between typing and deleting starts a new step. Switching sheets is not a step; undo shows the sheet in which the change happened. On the keyboard use `Ctrl+Z` for undo and `Ctrl+Y` or `Ctrl+Shift+Z` for redo (`Cmd` on a Mac). Up to 200 steps are kept. The history is not saved in the file; it starts empty after *Open*. It survives *Calculate* and a page reload within the same browser tab, but not closing the tab. A picture stays loaded when its line is undone, so redo brings it back.

**Buttons on the right of the toolbar**

| Button | Function |
|---|---|
| Help | Open this user guide in a new browser tab (it is part of EngiPad and works without internet) |
| Print | Open the browser's print dialog (also used for "save as PDF") |
| LaTeX export | Download a `pdflatex`-ready `.tex` file (a `.zip` if the sheet contains plots or pictures) |
| Info | Version, author, technology |
| Quit | Stops the program (only in the local version) |

### Writing in the document

EngiPad starts with the text editor folded away: the document uses the whole width (on a phone the whole height), and you write directly in it:

- **Click** a formula: its line opens as a text field with the input you typed, and you edit it there. All other lines stay typeset.
- **Arrow up / down** at the first or last line of the field move to the line above or below. A matrix that runs over several lines opens as a whole; the arrows first move inside it.
- **Leaving a changed line** (arrow keys, a click elsewhere, `Esc`) calculates in the background, even when *Live update* is off. You can type on at once; until the new result is there, the old formula stays, faded. Only the formulas that change are typeset again.
- **Enter** makes a new line below. Inside an open bracket, Enter continues the statement on the next line instead (as in a matrix).
- **Backspace** or **Delete** in an empty line deletes the line.
- **Esc** closes the field. `Ctrl+Enter` calculates at once.
- **Comments and empty lines** are not shown in the document; two short strokes at the left margin mark where they are. Click the strokes or reach them with the arrow keys to edit them.
- The buttons for **Greek letters, functions, matrices, plots and pictures** insert at the cursor of the open line; with no line open, they add a new line at the end.
- **Undo / Redo** (buttons, `Ctrl+Z`, `Ctrl+Y`) work as always, on the whole file; the line you were in opens again afterwards.
- An empty sheet shows *Click here to start writing.*

The first button of the toolbar opens the text editor on the left and folds it away again. Folding and unfolding keeps your place: the field opens in the line where the cursor of the text editor was, and the text editor's cursor goes to the line you were editing. While the text editor is shown, you type in it and the document is output only, but a click on a formula puts the cursor of the editor in its line. EngiPad remembers in the browser whether the text editor is open; at the first start it is folded away.

Everything you write in the document goes into the same text as the editor: saving, sheets, the automatic backup, printing and the export are the same in both ways of working.

---

## 2. Basics: assignments and calculations

Every line is evaluated from top to bottom. Variables keep their value for all following lines.

```text
a = 3
b = 4
c = sqrt(a^2 + b^2)
```

Operators: `+  -  *  /  ^` (power), parentheses `( )`. `**` is not needed; use `^`.

**Typing `^`.** On many keyboards (German layout, Mac) `^` is a *dead key*: it waits for the next key. Press it, then a space or the digit; or use the button **xʸ** at the start of the *Functions* menu: type the base, press the button and type the exponent (`r` becomes `r^(2)`). Look-alike characters such as `ˆ` that some keyboards produce are read as `^`. Watch out for a dead key followed by a vowel: `x^a` can turn into `xâ`, which is a new variable name, not a power.

Several commands on one line are separated by `;`:

```text
a = 5'm/s^2 ; m = 10'kg ; F = m * a
```

**Long statements over several lines.** While a bracket is open, the statement simply continues on the next line. This is made for matrices and long function calls:

```text
C = mat([
  [1, 2, 3],
  [4, 5, 6],
  [7, 8, 9]])
```

The statement ends when all brackets are closed. An empty line, or a line that starts a new statement (`name = …`, a text line, a comment, `plot(…)`), also ends it, so a forgotten bracket gives an error in its own line and does not swallow the lines below. A backslash `\` at the end of a line continues the line as well, also without a bracket. Error messages name the first line of the statement.

**Result only: `=:`.** `name =: expression` shows only `name = result`, without repeating the formula. Useful for long input such as a matrix:

```text
ν = 0.3
C =: mat([
  [1-ν, ν],
  [ν, 1-ν]])
```

The value is stored like with `=`, and `| unit` works as usual. (The opposite is `:=`, which shows only the formula, see [Symbolic math](#4-symbolic-math).)

A line that contains only an expression (no `=`) is calculated and shown:

```text
a^2 + b^2
```

**Your own functions.** Write the name with its parameters on the left:

```text
f(x) = x^2 + 1
I_y(b, h) = b*h^3/12
y = f(2)
I = I_y(30'cm, 50'cm) | cm^4
```

- The definition line shows only the formula. A call shows `f(2) = 5`.
- Units are checked when the function is called, with the real arguments.
- Other variables used inside a function have the value they have **when the function is called**: after `a = 2 ; h(x) = a*x ; a = 3`, `h(1)` is 3.
- A parameter hides a variable of the same name inside the function and does not change it.
- Functions can call other functions, but not themselves. The names of built-in functions (`sin`, `max`, `if`, …) cannot be redefined.
- Functions work in `plot`, `nsolve`, `diff`, `integrate` and `solve`: `plot(f(x), x, 0, 5)`.
- A function may differentiate or integrate with respect to its own parameter and then be called with a value. The derivative is formed first, then the value is put in:

```text
u(r) = u_max*(1 - r^2/R^2)
R = 10'mm ; u_max = 0.2'm/s ; η = 1.0e-3'Pa*s
τ(r) = -η*diff(u(r), r)
τ_w = τ(R) | Pa
```

  Result: τ_w = 0.04 Pa, the wall shear stress of the laminar pipe flow.
- Functions belong to their sheet (see [Worksheets](#12-worksheets-several-sheets-in-one-file)).

**Comparisons and checks.** The operators `<  >  <=  >=  ==  !=` (or `≤ ≥ ≠` from the Greek menu) compare two numbers or quantities and give `true` or `false`:

```text
σ = 180'MPa ; σ_zul = 235'MPa
η = σ / σ_zul | %
σ <= σ_zul | MPa
```

The last line is shown as a check: the formula, the two values, and the result (*σ ≤ σ_zul: 180 MPa ≤ 235 MPa ⇒ true*). With `| unit` both values are shown in that unit, without it in the unit a result would normally get (here Pa).

- Both sides need the same dimension; `5'm < 3'kg` is an error. Different units are compared by their real size (`900'mm < 1'm` is true). A plain `0` can be compared with any quantity.
- Equality is written `==` (a single `=` assigns). Values that differ only by rounding noise count as equal, so `0.1 + 0.2 == 0.3` is true.
- A result can be stored: `ok = σ <= σ_zul`.
- Chains like `a < b < c` are not possible; write two comparisons.
- `| %` shows a plain number as a percentage. A percentage can also be typed as a value: `40'%` is 0.4, so `M_p <= 40'%` checks against 0.4 (see [Units](#3-units)).

**Choosing a value: `if`.** `if(condition, a, b)` gives `a` if the condition is true, otherwise `b`:

```text
t = if(σ <= σ_zul, 10'mm, 12'mm)
ramp(x) = if(x < 0, 0, x)
```

**Smallest, largest, rounding.**

| Function | Meaning |
|---|---|
| `min(a, b, …)`, `max(a, b, …)` | smallest / largest value; also of a vector. Quantities need the same dimension. |
| `round(x)`, `round(x, n)` | round to a whole number / to `n` decimals; halves are rounded away from zero (`round(2.5)` is 3) |
| `floor(x)`, `ceil(x)` | round down / up to a whole number |
| `sign(x)` | −1, 0 or 1 |

`round`, `floor` and `ceil` need a plain number. To round a quantity, divide by the unit first: `round(L / 1'mm) * 1'mm`.

Constants: `pi` (or `π`), `∞` (infinity) and the imaginary unit `ⅈ`; `∞` and `ⅈ` are in the Greek menu. For Euler's number write `exp(1)`, and `exp(x)` for eˣ. The letters `e` and `I` are ordinary variable names (for example an elementary charge or a current), not constants.

Numbers use a decimal **point**: `0.25`. Scientific notation: `1.5e-3` or `2E6` (the same as `1.5*10^-3` and `2*10^6`); in a formula it is displayed as a power of ten.

---

## 3. Units

### 3.1 Entering a unit

Put an apostrophe `'` between the number and the unit:

```text
v = 10'm/s
t = 3's
m_a = 10'kg
k = 5'W/(m*K)
p = 2'bar
```

Use `*`, `/`, `^` and parentheses inside the unit. A parenthesis after a unit belongs to the unit only if it starts with a unit name (`5'W/(m*K)`); `2'kg*(0.1'm)^2` multiplies by the value in the parentheses. Units are checked: adding `5'm + 3'kg` is an error (*incompatible units*), and exponents and arguments of `sin`, `log`, … must be dimensionless.

Available units include (among many others):

- Length / area / volume: `m mm cm km um nm L mL`
- Mass / force / pressure: `kg g mg to N kN MN Pa kPa MPa GPa bar mbar hPa atm`
- Time / frequency: `s ms us min h d Hz kHz MHz rpm`
- Energy / power: `J kJ MJ Wh kWh W kW MW`
- Electrical: `V mV kV A mA Ohm kOhm F uF H C Ah S T Wb`
- Temperature and angle: `K degC deg rad`
- Amount of substance: `mol mmol`

Micro can be typed as `u`, `µ` or `μ` (`5'uF`, `5'µF`). Ohm is typed `Ohm` and displayed as Ω. A tonne is `to` (displayed as t).

**Percent** is a plain number: `a = 40'%` is shown as 40 % and calculates as 0.4 (`a*2` is 0.8). `%` stands alone; `%/K` or `40'%*a` give an error, write `a*40'%` instead.

### 3.2 How results are displayed

- A plain number with a unit that you assign keeps the unit you entered, whatever it is: `T = 110'degC`, `q = 5'kN/m`, `c = 2'N/mm`, `ρ = 998'kg/m^3`.
- Results of calculations are shown in a fitting SI unit automatically: `N`, `J`, `W`, `Pa`, `C` for `A*s`, and the usual compound units such as `N/m`, `kg/m³`, `m/s`, `kg/s`, `m³/s`, `Pa s`, `W/(m² K)`, `W/(m K)`, `K/W`, `J/(kg K)`. The numbers are in base size (a stress in Pa, a line load in N/m); append `| MPa` or `| kN/m` to choose another unit.
- A unit without a usual name is written with the SI base units, e.g. kg/(m⁴ s²). If such a unit appears where you expected a stress or a force, a quantity was probably entered with the wrong unit.
- 1/s is shown as Hz. For an angular frequency or a decay constant append `| 1/s` (see below).

### 3.3 Converting with `|`

Append `| unit` to say in which unit the result should be shown:

```text
E = 5'kW * 3'h | kWh
p = 2'bar | Pa
l = 2500'mm | m
```

The target after `|` can be any product, quotient or power of known units. It does not have to be in the unit table:

```text
c = 4.18'kJ/(kg*K) | J/(kg*K)
α = 1200'W/(m^2*K) | kW/(m^2*K)
```

A reciprocal unit is written with a 1 in the numerator: `| 1/s`, `| 1/min`, `| 1/K`, `| 1/(m*K)`:

```text
t = 5'min
k = 1/t | 1/s
β = 1.2e-5/(1'K) | 1/K
```

The conversion is checked: converting a length to seconds is an error. The message names both sides, e.g. *the result has dimension [length], the unit [time]*.

You can also convert an existing variable without assigning:

```text
F | kN
```

### 3.4 Special cases

- **Zero with a unit** works: `z_1 = 0'm ; z_2 = 15'm ; dz = z_1 + z_2`.
- **Temperatures:** `degC` is handled as a temperature scale (`0'degC` is 273.15 K). Differences of temperatures are best written in `K`.
- A name that was never assigned stays a symbol. `s` or `L` are only units after an apostrophe.

---

## 4. Symbolic math

Variables without a value stay symbolic:

```text
f = x^2 + 3*x
diff(f, x)
integrate(f, (x, 0, 1))
```

**Display mode `:=`** shows the formula but does not evaluate numbers into it:

```text
f := x^2 + 2*x + 1
df := diff(f, x)
```

Available calculus functions include `diff`, `integrate` (indefinite and definite), `lim`, and `Eq`, `solve` (see below).

**Rewriting a result: `simplify`, `expand`, `factor`.** They act only where you write them; every other line, and the formula on the left of every line, stays exactly as typed:

```text
h(t) = K*(1 - exp(-δ*t)*(cos(ω_d*t) + δ/ω_d*sin(ω_d*t)))
g = diff(h(t), t)
g_s = simplify(g)
a = expand((x + y)^2)
b = factor(x^2 - 1)
```

`g` is a long expression; `g_s` is K·(δ² + ω_d²)/ω_d · e^(−δt) · sin(ω_d t). `simplify` keeps units and can take a while for large expressions (the timeout applies).

**Assumptions: `assume(T > 0)`.** Without further information a variable could be any number, even a complex one. Then an integral gives a case distinction and `sqrt(T^2)` stays as it is. `assume` on a line of its own says that variables are positive:

```text
assume(T > 0)
h_1(t) = K*(1 - exp(-t/T))
integrate(K - h_1(t), (t, 0, ∞))
```

Result: K·T (without `assume`: "K·T for |arg(T)| < π/2, otherwise …").

- Only `name > 0` is possible, several at once: `assume(T > 0, ω_d > 0)`.
- It applies from its line on, in its own sheet. Formulas stored in earlier lines are adjusted too, so `f = T^2`, then `assume(T > 0)`, then `f - T^2` is 0.
- With it `sqrt(T^2)` is `T`, `solve(Eq(T^2, 4), T)` gives only 2, and `simplify` can do more.
- A variable that already has a value cannot get an assumption. A value given later counts as usual.
- Values taken from another sheet (`Sheet::x`) keep the assumptions of that sheet.

**Roots.** `sqrt(x)` is the square root, `root(x, y)` the y-th root x^(1/y), shown as ʸ√x (button ʸ√x next to √x in the *Functions* menu):

```text
a = root(27, 3)
V = 2'L
s = root(V, 3) | cm
```

Results: a = 3, s = 12.599 cm (the edge of a cube of 2 litres). x may carry a unit, y must be a plain number. The result is the principal root, as in mathematics: `root(-8, 3)` is 1 + 1.732ⅈ, not −2.

Other functions: `sqrt`, `root`, `exp`, `ln`, `log`, `sin`, `cos`, `tan`, `asin`, `acos`, `atan`, `atan2`, `sinh`, `cosh`, `tanh`, `abs`, and for complex numbers `re`, `im`, `conjugate`, `arg`. `abs(x)` is displayed as |x|.

**Logarithms.** `ln(x)` is the natural logarithm, `log(x)` the common logarithm to the base 10 (as in Excel, Mathcad and Calcpad; in Python or MATLAB `log` would be the natural one), and `log(x, b)` the logarithm to the base b:

```text
a = ln(exp(2))
b = log(1000)
c = log(8, 2)
```

Results: a = 2, b = 3, c = 3.

Special functions: the error function `erf(x)` and `erfc(x)` (for example transient heat conduction, `Θ = erfc(x/(2*sqrt(a*t)))`), and the Bessel functions `besselj(n, x)`, `bessely(n, x)`, `besseli(n, x)`, `besselk(n, x)`, displayed as Jₙ(x), Yₙ(x), Iₙ(x), Kₙ(x). Their arguments must be plain numbers; they can be plotted and used in `nsolve` and `nintegrate`.

**Fluid properties (CoolProp).** `prop` gives properties of pure fluids (water, air, refrigerants, …) and `haprop` those of humid air, with units:

- `prop(quantity, name, value, name, value, fluid)`: the quantity you want, then **two** known quantities as name and value, the fluid last.
- `haprop(quantity, name, value, name, value, name, value)`: the quantity you want, then **three** known quantities, normally `T`, `p` and the relative humidity `φ`.
- Names and fluids are written without quotation marks. The order is that of CoolProp's Excel functions `PropsSI` and `HAPropsSI`.

```text
ρ = prop(ρ, T, 20'degC, p, 1'bar, Water)
c_p = prop(c_p, T, 20'degC, p, 1'bar, Water) | kJ/(kg*K)
T_s = prop(T, p, 1'bar, x, 0, Water) | degC
h = haprop(h, T, 25'degC, p, 1.01325'bar, φ, 0.6) | kJ/kg
```

Results: 998.21 kg/m³, 4.1841 kJ/(kg K), 99.606 °C (the boiling temperature at 1 bar) and 55.574 kJ/kg.

The names used most often:

| Name | Quantity | Unit of the result |
|---|---|---|
| `T` | temperature | K (append `\| degC`) |
| `p` | pressure | Pa (append `\| bar`) |
| `ρ` | density | kg/m³ |
| `h`, `s` | specific enthalpy, entropy | J/kg, J/(kg K) |
| `c_p` | specific heat capacity | J/(kg K) |
| `λ`, `η`, `ν` | thermal conductivity, dynamic and kinematic viscosity | W/(m K), Pa s, m²/s |
| `Pr` | Prandtl number | – |
| `x` | `prop`: vapour quality (0 boiling liquid, 1 saturated vapour); `haprop`: water content | – |
| `φ` | relative humidity (only `haprop`), 0.6 for 60 % | – |

- Usual pairs of known quantities: `T` and `p`, `p` and `h`, `p` and `s`, `T` and `x`, `p` and `x`.
- Fluids have their English CoolProp names: `Water`, `Air`, `Nitrogen`, `CO2`, `Ammonia`, `Propane`, `R134a`, `R32`, `R410A`, `R1234yf`, `R290`, `R744`, …
- Every value needs a fitting unit (`20'degC`, not `20`); `x` and `φ` are plain numbers.

All quantities and fluids, saturation, properties in your own functions and plots, and the error messages are in **[COOLPROP_GUIDE.md](COOLPROP_GUIDE.md)**.

---

## 5. Equations and solving

```text
"Quadratic equation"
sol = solve(Eq(x^2 - 5, 0), x)
x_1 = sol[1] ; x_2 = sol[2]
```

- `Eq(left, right)` builds an equation.
- `solve(eq, x)` solves symbolically, `csolve` allows complex solutions, `nsolve(expr, (x), (start))` solves numerically from a start value.
- `solve` drops solutions that are certainly complex (`x^2 = -4`). Solutions with variables without a value are kept: `solve(Eq(F, m*a), a)` gives F/m, `solve(Eq(x^2, a), x)` gives ±√a. With `assume(a > 0)` (see [Symbolic math](#4-symbolic-math)) SymPy can decide more.
- `sol[1]`, `sol[2]`, … picks one solution out of a list. **Counting starts at 1**, as in mathematics. If there is only one solution, `sol[1]` is that solution. For vectors and matrices see [Vectors and matrices](#7-vectors-and-matrices).

```text
nsolve((x^2 - 2), (x), (1))
```

**`nsolve` with units.** Give the start value the unit of the unknown; the result then has that unit:

```text
T = 300.15'K ; e = 1.602*10^-19'C ; k = 1.38*10^-23'J/K
i_k = 200 ; i_s = 9*10^-9
U_max = nsolve(Eq(exp(e*U_max/(k*T)), (1+i_k/i_s)/(1+e*U_max/(k*T))), U_max, 0.5'V)
U_max | mV
```

Internally everything is converted to SI base units and solved as plain numbers, so the result appears in the base unit of the start value (`1'cm` as start gives metres); use `| unit` to convert. A start value without a unit gives a plain number. Notes:

- The unknown must not have a value yet. All other variables in the equation need a value.
- The equation itself is **not** checked for consistent units. Check the result for plausibility.
- `nsolve` shows a result only if it really solves the equation; otherwise it says what is wrong: *no solution found from this start value*, *the equation has no value at the start value* (for example a division by zero), *the equations are not independent of each other*, *the unknown … does not occur in the equation*. A start value closer to the solution usually helps.
- Systems: `nsolve([eq1, eq2], [x, y], [1'm, 2's])`; pick the values with `r[1]`, `r[2]`.
- Built-in functions and your own functions can be used inside `nsolve`; an unknown function name is an error.

**Numerical integration: `nintegrate`.** `nintegrate(f, (x, a, b))` computes a definite integral numerically. Use it when `integrate` finds no closed form or takes too long:

```text
G = nintegrate(exp(-t^2), (t, 0, 2))
q = 5'kN/m ; L = 4'm
W = nintegrate(q*s, (s, 0'm, L)) | kNm
```

- The limits may carry units; the result gets the unit "integrand times variable". As with `nsolve`, the integrand itself is not checked for consistent units.
- The integration variable must not have a value yet; all other variables need one.
- Kinks and jumps from `if(...)` or a table (`interp`) are handled: the interval is split there.
- Infinite limits are not supported.

---

## 6. Sums, products, limits

```text
sum(i, (i, 0, n))
prod(i, (i, 1, n))
lim(sin(x)/x, x, 0)
```

With numbers as limits the sum is evaluated:

```text
sum(1/i^2, (i, 1, 100))
```

---

## 7. Vectors and matrices

```text
v = vec(1, 2, 3)
w = vec(4, 5, 6)
dot(v, w)
cross(v, w)
norm(v)
```

```text
A = mat([[1, 2], [3, 4]])
det(A)
inv(A)
rank(A)
trace(A)
T(A)
```

| Function | Meaning |
|---|---|
| `vec`, `mat`, `Matrix` | create vector / matrix |
| `det`, `inv`, `T`, `trace`, `rank` | determinant, inverse, transpose, trace, rank |
| `dot`, `cross`, `norm` | dot product, cross product, length |
| `eye`, `zeros`, `ones` | identity / zero / one matrices |
| `solve_linear` | solve a linear system |
| `eigenvals`, `eigenvects` | eigenvalues and eigenvectors |

Operators `+ - *` and `^` work on matrices (`A^2`, `A*v`).

**Picking elements.** Counting starts at 1:

```text
v = vec(5, 6, 7)
v[1]
A = mat([[1, 2], [3, 4]])
A[2][1]
A[2]
```

`v[1]` is 5, the first element. `A[2][1]` is 3: row 2, column 1 (also written `A[2, 1]`). `A[2]` is the second row.

An index outside the vector or matrix, the index 0 or a fraction is an error.

**Units.** Give every element its unit, or write one unit behind the whole vector or matrix:

```text
F = vec(1'kN, 2'kN, 0'kN)
T = vec(20, 40, 60)'degC
K = mat([[2, -1], [-1, 2]])'kN/mm
K | N/m
```

Results are rounded like single values. If all elements have the same unit it is written once behind the matrix, otherwise at each element. `| unit` converts every element.

**Tables: `interp` and `interp2`.** A table of values is written as two vectors; `interp(x, y, value)` reads it with linear interpolation:

```text
T = vec(20, 40, 60)'degC
ρ = vec(998, 992, 983)'kg/m^3
ρ_30 = interp(T, ρ, 30'degC)
```

Result: ρ_30 = 995 kg/m³.

- The x values must rise or fall steadily. The value must have the same kind of unit as the x values.
- A value **outside the table is an error**; nothing is extrapolated.
- A table can be wrapped in a function and then plotted or integrated: `ρ_f(t) = interp(vec(20, 40, 60), vec(998, 992, 983), t)`. Inside such a function the variable is a plain number in SI base units.

For a map with two inputs use `interp2(x, y, Z, value_x, value_y)`. `Z` is a matrix whose **rows belong to the x values** and whose **columns belong to the y values**:

```text
d = vec(10, 20)'mm ; n = vec(1000, 2000)'rpm
P = mat([[1, 2], [3, 5]])'kW
interp2(d, n, P, 15'mm, 1500'rpm) | kW
```

Result: 2.75 kW.

A larger matrix is easier to type with one row per line, and `=:` shows only the result (see [Basics](#2-basics-assignments-and-calculations)):

```text
C =: mat([
  [1-ν, ν, 0],
  [ν, 1-ν, 0],
  [0, 0, (1-2*ν)/2]])
```

---

## 8. Plots

There are two kinds of plots: `plot` draws a function, `plot_xy` draws points, for example the states of a cycle in a T-s diagram. Both appear as an image in the output, in the printout and in the LaTeX export (as a `.zip`).

### 8.1 Functions: `plot`

```text
f = sin(x)
plot(f, x, 0, 2*pi)
```

`plot(function, variable, min, max)`. Functions with units are plotted in SI base units; the axis label says so. A function that does not depend on the variable (`plot(1, x, 0, 1)`, a constant force) is drawn as a horizontal line.

Your own variables and functions can be used directly; the plot variable itself stays a variable even if a variable of that name has a value:

```text
F = 3'kN ; L = 2'm
plot(F*(L - x), x, 0, 2)
M(s) = F*(L - s)
plot(M(s), s, 0, L)
```

A variable without a value or an unknown function name gives an error message.

### 8.2 Points: `plot_xy`

`plot_xy(x, y)` takes two vectors of the same length, marks the points and joins them in their order:

```text
t = vec(0, 1, 2, 3, 4)'min
F_N = vec(0, 2.1, 3.9, 6.2, 7.8)'kN
plot_xy(t | min, F_N | kN)
```

**Units.** Write the unit of each axis behind its vector with `|`, as for a result. Without it, a vector typed with one unit (`vec(1, 5)'bar`) keeps that unit, everything else is shown in SI units.

**Options** come last, in any order:

| Option | Meaning |
|---|---|
| `log=y`, `log=x`, `log=xy` | logarithmic axis |
| `closed=yes` | also join the last point with the first one (a cycle) |
| `labels="1, 2, 2', 3"` | your own labels, one per point; leave one empty to omit it (`"1, , 3"`) |
| `labels=no` | no labels |

Without `labels` the points are numbered 1, 2, 3, …, unless there are more than 20. Points in the same place share one label (*1, 2*).

### 8.3 State diagrams

With the name of a fluid as third argument (see [COOLPROP_GUIDE.md](COOLPROP_GUIDE.md#4-fluids)), `plot_xy` also draws the saturation curve. A refrigeration cycle (Plank process) in the log p-h diagram:

```text
T_u = 5'degC ; T_o = 30'degC
h_1 = 401.4'kJ/kg ; h_2 = 416.3'kJ/kg ; h_3 = 241.5'kJ/kg ; h_4 = h_3 | kJ/kg
p_u = prop(p, T, T_u, x, 1, R134a) | bar
p_o = prop(p, T, T_o, x, 1, R134a) | bar
plot_xy(vec(h_1, h_2, h_3, h_4) | kJ/kg, vec(p_u, p_o, p_o, p_u) | bar, R134a, log=y, closed=yes)
```

A steam cycle (Clausius-Rankine process) in the T-s diagram; the statement may run over several lines:

```text
p_1 = 0.05'bar ; p_2 = 80'bar ; T_3 = 500'degC ; η_T = 0.87
T_1 = prop(T, p, p_1, x, 0, Water)
s_1 = prop(s, p, p_1, x, 0, Water)
T_2 = prop(T, p, p_2, s, s_1, Water)
h_3 = prop(h, p, p_2, T, T_3, Water)
s_3 = prop(s, p, p_2, T, T_3, Water)
h_4 = h_3 - η_T*(h_3 - prop(h, p, p_1, s, s_3, Water))
s_4 = prop(s, p, p_1, h, h_4, Water)
plot_xy(vec(s_1, s_1, s_3, s_4) | kJ/(kg*K),
        vec(T_1, T_2, T_3, T_1) | degC,
        Water, closed=yes)
```

**The axes** can be any two of these quantities, in either order: temperature, pressure, specific enthalpy h (J/kg), specific entropy s (J/(kg K)) and specific volume v (m³/kg). EngiPad recognizes them by their units; J/kg is always read as h.

**The lines** tell you what they are:

- **Solid: a calculated change of state.** The two axes and the fluid fix the state in every point. If p, s, v, h or T is the same in two neighbouring points, EngiPad calculates the real path between them. The isobar of the steam cycle above bends at the boiling and the dew curve by itself; no points in between are needed.
- **Dashed: only a connection.** What happens between the points is not known, for example in a turbine or a compressor with losses.

Without a fluid all lines are dashed. In the T-s and p-v diagram they then follow the curve of an ideal gas between the two points (T-s: isobar or isochore, p-v: polytrope); in all other diagrams they are straight.

**Good to know**

- **Zero point of h and s.** The saturation curve and the calculated lines belong to values from `prop`. Values copied from a table can have a different zero point; they then lie in the wrong place. If the points do not fit to the saturation curve, calculate them with `prop`.
- Values rounded like in a table are normally recognized. If a line that should be solid is dashed, the rounded values do not describe the same pressure, entropy, … closely enough; use the values from `prop` directly.
- If all states are gas far above the critical temperature (air in a Joule or Otto process), the saturation curve is left out.
- Only pure fluids; for humid air there is no diagram.

---

## 9. Pictures

You can show a picture in the output, for example a system sketch.

1. Click **Insert image** (right of *Plot*) and choose a PNG file.
2. EngiPad inserts a line at the cursor:

```text
picture("beam", width=500, align=center)
```

3. Calculate. The picture appears in the output at the place of the line.

The line shows all options, so you can change the picture by editing it:

| Part | Meaning |
|---|---|
| `"beam"` | Name of the picture. EngiPad derives it from the file name (letters, digits and underscore only; a second picture with the same name becomes `beam_2`). |
| `width=500` | Width in **pixels**, 1–1200. Without `width` the picture is shown in its own width, but at most 500 px. |
| `align=center` | `left`, `center` (default) or `right` |

```text
picture("beam", width=300, align=left)
picture("beam")
```

The second line shows the picture in its own size (at most 500 px), centred.

The same picture can be used several times, for example with different widths. A picture is never wider than the page; in the LaTeX export 96 px correspond to 1 inch, as in the print layout.

**Where the pictures are stored.** Inside the saved text file: the pictures are appended at its end as Base64 blocks that start with `##!image name`. One file therefore contains everything, but it is no longer pleasant to read in a text editor or to compare with a diff tool. Do not edit that part by hand. The pictures belong to the whole file, so every sheet can use any picture by its name.

**What is not saved.** Pictures that no `picture("…")` line refers to are dropped when you save. A commented line (`# picture("beam")`) still counts as a reference, so you can switch a picture off temporarily. If you delete the line, the picture disappears from the file with the next save; until then Ctrl+Z brings the line (and the picture) back.

**Limits.**

- PNG only. Other formats (JPEG, SVG, …) are refused.
- Large pictures are reduced automatically (at most 1200 px wide) until they fit. If a picture is still too big, you get a message; use a smaller picture or raise the limit.
- At most **10 pictures** per file.
- The total size of all pictures is limited by **Settings → Image limit** (1, 2 or 3 MB, default 1 MB); a single picture may use a fifth of it. Sketches and diagrams are small; photos usually are not.

**Good to know.**

- Files with pictures need this version or a newer one. An older version shows the Base64 lines as faulty input.
- If you copy a `picture(...)` line into another file without its picture, the output shows *Image 'beam' is not loaded*.
- The browser keeps pictures in its automatic backup as long as the browser storage has room; if it is full you are told once, and you should save the file.

---

## 10. Comments and text

| Input | Result |
|---|---|
| `# note` | Comment, ignored completely (not shown); only at the start of a line |
| `"Heading"` | Shown as **bold** text |
| `'Remark'` | Shown as plain text |

A long text wraps at the edge of the output, also when printing.

**Text and values in one sentence.** Text and calculations on one line, separated by `;`, become one paragraph that wraps as a whole:

```text
'The beam has the width' ; b = 90'mm ; 'and the height' ; h = 140'mm ; ', it carries' ; F = 12.5'kN ; '.'
```

Punctuation at the start of a text (`', it carries'`, `'.'`) stays with the value in front of it. Several calculations on one line wrap between the formulas, never inside one.

Spaces inside a text line are preserved, so you can align text:

```text
L = b*l/b ; '                          [1]'
```

A text line can sit behind a calculation on the same line (after `;`) – useful for equation numbers or notes.

Special characters such as `^ _ ~ \ % # & $ < >` inside text are displayed correctly.

---

## 11. Variable names: Greek letters, subscripts, accents

**Greek letters** can be typed directly or inserted via the Greek menu:

```text
α = 30'deg
ΔT = 20'K
μ = 0.12
ε = 0.003
```

**Subscripts:** `m_a`, `F_max`, or with several characters/commas in braces: `m_{x,1}`.

**Accents:** append `__dot`, `__bar`, `__hat`, `__tilde` (double underscore) to put an accent over the symbol:

```text
Q__dot = 5'W
P = Q__dot * 2
Q__bar = 3 ; a__hat = 4 ; v__tilde = 5'm/s
```

`Q__dot` is displayed as Q̇ and is a normal variable.

Accents combine with subscripts (`F__dot_max`) and Greek letters (`ω__dot`). A single underscore is always a subscript.

---

## 12. Worksheets (several sheets in one file)

A file can contain several sheets, like the tabs of a spreadsheet. Sheets share nothing automatically, but they can read values from each other.

### 12.1 Working with tabs

At the bottom of the window you find the tabs of the sheets.

- **New sheet:** the *New sheet* button at the bottom left. New sheets are called `S1`, `S2`, … . (The *New calculation* button in the toolbar instead starts a new file with one empty sheet.)
- **Switch:** click a tab. The editor shows only that sheet.
- **Rename:** double-click a tab. Names consist of letters, digits and underscore and must start with a letter or underscore (`Loads`, `Beam_1`).
- **Delete:** click the × on the selected tab (you are asked to confirm).

The output on the right always shows the sheet that is selected. Switching a tab, adding, renaming or deleting a sheet updates the output immediately.

### 12.2 Using values of another sheet

Write `SheetName::variable`:

```text
##Loads
F = 12'kN
L = 3'm

##Beam
M = Loads::F * Loads::L / 4
```

- The value is the **final value** of the variable in the other sheet.
- References are **read-only**: `Loads::F = 5` is an error.
- Circular references (A uses B, B uses A) are detected and reported.
- Sheets are evaluated only when needed, in the order that follows from the references.
- Variables and **user-defined functions** are not shared; only variable values via `::`.

In the output, the sheet name is shown small in front of the variable (default 50 % of the size, adjustable with *Sheet prefix size*).

### 12.3 The file format

A workbook is saved as one plain text file. Each sheet starts with a marker line `##Name`:

```text
##Loads
F = 12'kN
L = 3'm
##Beam
M = Loads::F * Loads::L / 4
```

A file is treated as a workbook only if its **first non-blank line** is a marker. Any other text is a single sheet, exactly as in earlier versions. Such old files open without change.

You can edit this text file in any editor; `Save` stores all sheets, `Open` restores them. If the file contains pictures, they follow after the last sheet as `##!image` blocks (see [Pictures](#9-pictures)); they are not part of any sheet.

---

## 13. Calculating: button, Ctrl+Enter, live update

- **Calculate button:** evaluates the whole input.
- **Ctrl+Enter** (Strg+Enter): same as the button, from the keyboard.
- **Live update:** if enabled in *Settings* ("Live update (on Enter)"), the output updates in the background every time you press Enter in the editor, and also when lines disappear or appear without Enter (deleting a line with Backspace or Delete, cutting or pasting several lines; after a short pause, so that holding Backspace calculates once). Typing inside a line does not calculate. This feels fluid on a local installation. On a shared server the default is off to save computation time; you can switch it on yourself.
- **Writing in the document** (text editor folded away): leaving a changed line always calculates, whatever the live update setting (see [Writing in the document](#writing-in-the-document)).

After an update only the formulas that changed are typeset again; the others stay as they are, and the output does not jump.

Which setting is the default is configurable by the administrator (environment variable `ENGIPAD_LIVE_DEFAULT=1` or `0`). In the local version, live update is on by default.

Your input (including pictures, as far as the browser storage allows) is also kept in the browser (automatic backup): if the page is reloaded, the editor content is restored. In a Moodle question each question has its own backup (see [The interface](#1-the-interface)).

---

## 14. Settings

Open the Settings menu (gear icon). The values are applied when the output is updated.

| Setting | Meaning | Default |
|---|---|---|
| Rounding precision (%) | Results are rounded so that the relative error stays below this value. `0.01` means 0.01 %. Smaller value = more digits. | 0.01 |
| Font size (px) | Font size of editor and output | 14 |
| Line spacing (%) | Spacing of the lines in the editor, in percent of the original spacing (80–250); the output is not changed | 100 |
| Unit font size (%) | Size of units relative to numbers (also in print and LaTeX export) | 80 |
| Sheet prefix size (%) | Size of the sheet name in `Sheet::var` | 50 |
| Print/export all sheets | Off: print and export only the shown sheet. On: all sheets, each on a new page | off |
| Timeout (s) | Maximum computation time per update, 1–30 s | 10 |
| Image limit (MB) | Total size of all pictures in the file: 1, 2 or 3 MB. One picture may use a fifth of it. Applies when you add pictures. | 1 |
| Live update (on Enter) | For the text editor, see [Section 13](#13-calculating-button-ctrlenter-live-update). Writing in the document always calculates. | depends |
| Enable AI assistant | Shows the button of the AI assistant; see [Section 17](#17-ai-assistant). Off: nothing is sent anywhere. Applies at once. | off |

Invalid values fall back to the default (the field keeps your input). Values are limited to a sensible range.

---

## 15. Saving, loading, printing, exporting

- **New calculation:** the first button of the toolbar; one empty sheet instead of the whole file (asks first, *Undo* brings it back).
- **Save / Open:** a plain text file with your input. With several sheets it contains the `##Name` markers. Pictures are stored in the same file (see [Pictures](#9-pictures)).
- **Print:** prints only the formatted output (the editor is hidden). To get a PDF, choose "Save as PDF" in the print dialog. With more than one sheet, every page carries a **header with the sheet name**. With *Print/export all sheets* enabled, all sheets are printed, each starting on a new page.
- **Long lines in print:** text and lines with several formulas wrap. A single formula that is wider than the page is made smaller until it fits (on screen it keeps its size, scroll to see the rest). If it becomes too small to read, split it into intermediate results.
- **LaTeX export:** downloads a standalone `.tex` file that compiles with `pdflatex`. Lines wrap and wide formulas are reduced as in print. Each formula is written as `\engiformula{…}`; to use one in a document of your own, copy what is between the braces. The units in it need the line that defines `\engiunit` at the top of the file. Characters that LaTeX does not know (emoji, for example) appear as `?`. If the sheet contains plots or pictures, you get a `.zip` with the `.tex` and the image files (`plot_1.png`, `img_beam.png`, …); unpack it before running `pdflatex`. With several sheets the sheet name is in the page header; with *Print/export all sheets* every sheet starts on a new page.
- Unit and sheet-prefix sizes from Settings are used in the export, too.

---

## 16. Errors and limits

- An error is shown in the output at the line where it occurred, e.g. *Error in line 2: Cannot add/subtract incompatible units*; the number is the line number in the editor of that sheet. The other lines are still evaluated.
- Each calculation has a time limit (*Timeout*, max. 30 s). Very expensive symbolic operations (large integrals, solving big systems) can hit it; simplify the problem or raise the timeout.
- Picture errors are shown in the line of the `picture(...)`: a wrong option (*width must be a whole number of pixels (1-1200)*), an invalid name, or a picture that is not loaded (*Image 'x' is not loaded*).
- For safety, only a fixed set of functions is available. An unknown function name is not executed; it stays a symbolic placeholder. `plot()`, `plot_xy()` and `nsolve()` refuse it with *Unknown function '…'*.
- A line like `M(x) = F*(L - x)` is a function definition. Older versions stored it as a variable literally named `M(x)` and showed a value next to the formula; such files still calculate and plot, but the line now shows the formula only.
- **Changed in this version: counting starts at 1.** Older versions counted from 0 (`sol[0]` was the first solution). A file written for an older version that uses `sol[0]` now reports *Indices start at 1*; a file that uses `sol[1]` now gets the **first** solution instead of the second. Check such files once.
- Known cosmetic limits: 1/s and `deg/s` are displayed as Hz (append `| 1/s`); a moment is displayed in J unless you append `| Nm`.
- `solve` used to drop every solution that contained a variable without a value (`solve(Eq(F, m*a), a)` gave an empty list). Files that relied on that now show the symbolic solutions.
- **`nsolve` in older files.** Up to version 1.1.7 `nsolve` could return a wrong value without a warning when the numbers were very small in SI units (lengths in mm, areas in mm², moments of inertia in mm⁴). Such files can now show a different, correct value, or a message instead of a value. Check them once.

**Typing errors** are described in words:

| Message | Usual reason |
|---|---|
| *Closing bracket ")" is missing.* | a bracket was not closed |
| *Unexpected "x" after "2". Is an operator such as \* missing?* | `2x` instead of `2*x` |
| *Unexpected "," after "3". Decimal numbers are written with a point: 3.5* | decimal comma |
| *Unknown unit "eta".* | a variable directly behind a unit (`5'kW*eta`); write it in front: `eta*5'kW` |
| *A text needs a ' at both ends …* | a text line without its closing apostrophe |

---

## 17. AI assistant

EngiPad has an optional AI assistant. It answers questions about EngiPad, writes calculations into your workbook and corrects them; it calculates with EngiPad itself, so it sees the same results and error messages as you. It is **off by default**; as long as it is off, nothing is sent anywhere. It is the only function of EngiPad that uses the internet.

You need your own access to an AI provider: an *API key* from the provider, or a model running on your own computer. Any costs are charged by the provider to your account. The exam version of EngiPad has no AI assistant at all.

### 17.1 Switching it on

- *Settings* → *Enable AI assistant*. A button appears at the far right of the toolbar; it opens and closes the assistant's panel on the right. Switching the assistant off hides button and panel again.
- An address with `?ai=0` (for example `index.html?ai=0`) shows neither the setting nor the button, e.g. for the pages of a course. This hides the assistant, it does not lock it: whoever opens the address without `?ai=0` can switch it on.
- **In Moodle**, a link to the resource (`…/mod/resource/view.php?id=…&ai=0`) does not work: Moodle does not pass the parameter on to EngiPad. Link the file itself instead: set the display of the resource to *Open* once, click it, copy the address that ends in `…/index.html` from the address bar and add `?ai=0`.

### 17.2 Connecting to a provider

Click *Connection* in the panel and fill in:

| Field | Meaning |
|---|---|
| Format | *OpenAI-compatible* (Google Gemini, OpenAI, Ollama, LM Studio and many others) or *Anthropic* (Claude) |
| Address | the provider's address for programs (API), see the table below |
| Key | your API key; empty for a model on your own computer |
| Model | the model's name; *Load models* asks the provider for its list |

*Test connection* sends one short question; *Save* keeps the connection. Examples of addresses:

| Provider | Format | Address |
|---|---|---|
| Google Gemini (key from Google AI Studio) | OpenAI-compatible | `https://generativelanguage.googleapis.com/v1beta/openai/` |
| OpenAI | OpenAI-compatible | `https://api.openai.com/v1/` |
| Anthropic (Claude) | Anthropic | `https://api.anthropic.com/v1/` |
| Ollama on this computer | OpenAI-compatible | `http://localhost:11434/v1/` |
| LM Studio on this computer | OpenAI-compatible | `http://localhost:1234/v1/` |

- The address must start with `https://`; `http://` is accepted only for a model on this computer.
- Model names change often; use *Load models* rather than typing one from memory. Small, fast models are often good enough and cheaper.
- *Save profile …* writes format, address and model to a file (never the key); *Open profile …* fills the form from such a file, e.g. one that a colleague gives you. Nothing is saved until you press *Save*: check the address first, and enter your key for it.
- In the **web version and on a server** the requests go straight from your browser to the provider. That works only with providers that allow requests from web pages; Google Gemini and Anthropic do. Otherwise you get a message saying so; the desktop version sends the requests itself and has no such limit.

### 17.3 Where your key is kept

- **Desktop version:** in a file in your user folder (Windows `%APPDATA%\EngiPad\ai.json`, Linux `~/.config/engipad/ai.json`, macOS `~/Library/Application Support/EngiPad/ai.json`), readable only by you on Linux and macOS. The key never goes back to the browser, never into an EngiPad file, an export or a printout. *Remove key* deletes it.
- **Web version and server:** in your browser, for this tab only: closing the tab forgets it. With *Remember the key in this browser* it is kept after that, too. Other pages from the same address could read a remembered key (on GitHub Pages: every project of the same user; in Moodle: every file on the Moodle server), so do not remember it on a shared computer. EngiPad's own server never gets the key.
- A key belongs to its address: saving another address drops the key.

### 17.4 Working with the assistant

- Ask in any language; the assistant answers in the language of your last message. *Send* (or Enter) sends, Shift+Enter starts a new line, *Stop* breaks off an answer, *Clear* starts a new conversation.
- The assistant reads your workbook only when your question needs it. It can replace, insert and delete lines and add a sheet; it cannot delete or rename sheets. You stay on your sheet while it works.
- Below its answer a box says what it did (*Sheet S1: line 1 replaced by 8 lines.*); a click shows the line.
- Its changes are **marked**: changed lines in yellow, deleted lines struck through (in the document), a mark at the line numbers of the text editor and a dot on the sheet tab. A bar above the document says where; *Accept* removes the marks.
- **Undo** takes back all changes of one answer in one step.
- The conversation stays in this tab (also when you calculate or reload) and is gone when you close the tab; it is never saved in a file.
- **Check what the assistant writes.** It can misread a task, choose a wrong formula or assumption, or make up a value; EngiPad checks units and syntax, not the engineering.

### 17.5 What is sent to the provider

- With every request: the conversation of this tab and EngiPad's language reference (`static/ai/reference.md`: the rules of the input language, sent each time because the providers keep nothing between requests).
- Your workbook only when the assistant reads it: the text of the sheets and their results. Pictures are not sent.
- Read the terms of your provider before you use it. Free access often allows the provider to use what you send to improve its products, possibly read by people; paid access usually excludes this. Some providers require you to be 18 or older. Do not send confidential or personal data unless your provider's terms allow it.

### 17.6 Improving the assistant

- The language reference is a plain text file (Markdown, English): `static/ai/reference.md`. If you run EngiPad from source or host the web version yourself, you can extend it, e.g. with the conventions of your course. The test `tests/test_ai_reference.py` checks that every example in it still calculates.
- `tools/ai_benchmark.py` lets the assistant solve exercises with known solutions and grades the results, to compare models or versions of the reference; how to run it is described in `BUILDING.md` in the source code.

---

## 18. Quick reference

| I want to … | Input |
|---|---|
| Assign with unit | `F = 10'kN` |
| Convert the result | `E = 5'kW*3'h \| kWh` |
| Show a formula without evaluating | `f := x^2 + 1` |
| Define and use a function | `f(x) = x^2 + 1` then `f(2)` |
| Check a condition | `σ <= σ_zul \| MPa` |
| Utilisation in percent | `η = σ / σ_zul \| %` |
| Choose a value | `if(a < b, 1, 2)` |
| Smallest / largest / rounded | `min(a, b)`, `max(a, b)`, `round(x, 2)` |
| Show only the result | `C =: mat([[1,2],[3,4]])` |
| Continue a statement on the next line | leave a bracket open (or end the line with `\`) |
| Derivative / integral | `diff(f, x)`, `integrate(f, (x, 0, 1))` |
| Simplify / expand / factor | `simplify(g)`, `expand((a+b)^2)`, `factor(x^2-1)` |
| Variable is positive | `assume(T > 0)` |
| Power without the `^` key | button *xʸ* (first in *Functions*) |
| Square root / y-th root | `sqrt(x)`, `root(x, 3)` |
| Logarithm: natural / base 10 / base b | `ln(x)`, `log(x)`, `log(x, b)` |
| Percent as a value | `M_p <= 40'%` |
| Reciprocal unit | `k = 1/t \| 1/s` |
| Solve and pick a solution | `s = solve(Eq(x^2-4, 0), x)` then `s[1]` |
| Solve numerically with a unit | `U = nsolve(Eq(...), U, 0.5'V)` |
| Sum | `sum(i, (i, 1, n))` |
| Vector / matrix | `vec(1,2,3)`, `mat([[1,2],[3,4]])` |
| Element of a vector / matrix | `v[1]`, `A[2][1]` or `A[2, 1]` (counting from 1) |
| Vector with one unit | `vec(20, 40, 60)'degC` |
| Read a table | `interp(T, ρ, 30'degC)` |
| Integrate numerically | `nintegrate(q*s, (s, 0'm, L))` |
| Fluid property | `prop(ρ, T, 20'degC, p, 1'bar, Water)` (see [Symbolic math](#4-symbolic-math) and COOLPROP_GUIDE.md) |
| Humid air | `haprop(h, T, 25'degC, p, 1.01325'bar, φ, 0.6)` |
| Plot a function | `plot(sin(x), x, 0, 2*pi)` |
| Plot points / measured values | `plot_xy(t \| min, F \| kN)` |
| State diagram with saturation curve | `plot_xy(vec(s_1, s_2) \| kJ/(kg*K), vec(T_1, T_2) \| degC, Water)` |
| Logarithmic axis / closed cycle | `plot_xy(x, y, log=y, closed=yes)` |
| Show a picture | button *Insert image*, then `picture("beam", width=300, align=left)` |
| Comment (not shown) | `# text` |
| Bold / plain text line | `"text"` / `'text'` |
| Text with a value in the sentence | `'The length is' ; L = 2'm ; '.'` |
| Greek / accent | `α`, `Q__dot` |
| Value from another sheet | `Sheet::var` |
| New sheet in a text file | `##Name` |
| Start again with an empty sheet | button *New calculation* (first in the toolbar) |
| Find a button that is not visible | menu ☰ at the end of the input buttons |
| Write directly in the typeset document | click a formula (the text editor is folded away at the start) |
| Type the whole sheet as plain text | first button of the toolbar (opens the text editor) |
| Move between lines in the document | arrow up / down; `Esc` closes the line |
| Calculate from keyboard | Ctrl+Enter |
| Open this guide | button *Help* (question mark, right side of the toolbar) |
