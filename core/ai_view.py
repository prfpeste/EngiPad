"""The workbook as the AI assistant reads it (since 2.0, step 3).

describe_workbook() calculates the sheets with core.workbook and writes
them as plain text: every line numbered as in the editor (the line of
"Error in line n"), the result or the error below the last line of its
statement. Results are the LaTeX of the result column, without EngiPad's
own size macros (\\engiunit, \\engisheet); errors and text lines as text.

    Sheet "Lager" (the sheet the user looks at)
       1 | F = 2'kN
         → F = 2\\,\\mathrm{kN}
       2 | M = F*3'm
         → M = F \\cdot 3\\,\\mathrm{m} = 6000\\,\\mathrm{J}
       3 | c = x +
         ERROR: Error in line 3: c = x + -- Something is missing after "x +".

It lives in core/ (no Flask, no server) so that the web version can use it
later in the browser; the desktop runs it through core.safe_runner with
the time limit (app.py, /ai/evaluate). A single unnamed sheet is called
"S1" -- the name it gets as soon as a second sheet is added.
"""
from core.workbook import evaluate_workbook

UNNAMED = "S1"
MAX_CHARS = 60_000
_UNWRAP = ("\\engiunit{", "\\engisheet{")


def strip_size_macros(latex: str) -> str:
    """\\engiunit{X} -> X, \\engisheet{X} -> X (braces matched)."""
    out = latex
    for macro in _UNWRAP:
        while True:
            start = out.find(macro)
            if start < 0:
                break
            depth, i = 1, start + len(macro)
            while i < len(out) and depth:
                depth += {"{": 1, "}": -1}.get(out[i], 0)
                i += 1
            out = out[:start] + out[start + len(macro):i - 1] + out[i:]
    return out


def _item_text(item) -> str | None:
    kind = item.get("type")
    if kind == "plot":
        return "[plot]"
    if kind == "image":
        return f'[picture "{item.get("name", "")}"]'
    if kind != "latex":
        return None
    parts = item.get("parts")
    if parts:
        text, last_math = "", False
        for part in parts:
            if "text" in part and part["text"]:
                text += (" " if text else "") + part["text"]
                last_math = False
            elif "math" in part:
                gap = " ; " if last_math else (" " if text else "")
                text += gap + strip_size_macros(part["math"]) + part.get("tail", "")
                last_math = True
    else:
        text = strip_size_macros(item.get("content", ""))
    if text.startswith("Error in line") or text.startswith("\\text{Error in line"):
        if text.startswith("\\text{") and text.endswith("}"):
            text = text[len("\\text{"):-1]
        return "ERROR: " + text
    return "\u2192 " + text


def _block_texts(block) -> list:
    return [t for t in (_item_text(item) for item in block) if t]


def workbook_text(sheets) -> str:
    """The workbook text of [{"name", "code"}] (always with sheet markers)."""
    return "\n".join(f"##{sheet['name']}\n{sheet['code']}" for sheet in sheets)


def describe_workbook(sheets, rel_tol: float = 1e-4, shown: str | None = None,
                      only: str | None = None) -> str:
    """sheets: [{"name": str, "code": str}] as in the editor. shown: the
    sheet the user looks at. only: describe just this sheet (the others
    are still calculated, for Sheet::name references)."""
    if not sheets:
        return "The workbook is empty."
    outcome = evaluate_workbook(workbook_text(sheets), rel_tol, shown, all_sheets=True)
    results = dict(outcome["all"] or [])
    if not outcome["all"]:                      # the workbook itself could not be read
        texts = [t for block in outcome["results"] for t in _block_texts(block)]
        return "\n".join(texts) or "The workbook could not be calculated."

    out = []
    for sheet in sheets:
        name = sheet["name"]
        if only is not None and name != only:
            continue
        lines = sheet["code"].split("\n")
        below = {}
        for block in results.get(name, []):
            span = getattr(block, "lines", None)
            texts = _block_texts(block)
            if span and texts:
                below.setdefault(span[1], []).extend(texts)
        note = " (the sheet the user looks at)" if name == shown else ""
        count = f"{len(lines)} line" + ("" if len(lines) == 1 else "s")
        out.append(f'Sheet "{name}"{note}, {count}')
        width = len(str(len(lines)))
        for n, line in enumerate(lines, start=1):
            out.append(f"{n:>{width}} | {line}")
            for text in below.get(n, []):
                out.append(" " * width + "   " + text)
        out.append("")
    text = "\n".join(out).rstrip() + "\n"
    if len(text) > MAX_CHARS:
        text = text[:MAX_CHARS] + "\n[... cut: the workbook is too long to show completely]\n"
    return text


MAX_SHEETS = 100
MAX_WORKBOOK_CHARS = 2_000_000


def check_sheets(raw) -> list:
    """[{"name", "code"}] from the browser, checked (valid, unique names;
    at most MAX_SHEETS sheets and MAX_WORKBOOK_CHARS characters). Used by
    app.py (route /ai/evaluate) and the web version (web/engipad_web.py).
    Raises ValueError with a message for the AI."""
    from core.workbook import is_valid_sheet_name

    if not isinstance(raw, list) or not raw or len(raw) > MAX_SHEETS:
        raise ValueError("No sheets.")
    sheets, total, names = [], 0, set()
    for sheet in raw:
        name = sheet.get("name") if isinstance(sheet, dict) else None
        code = sheet.get("code") if isinstance(sheet, dict) else None
        if not isinstance(name, str) or not isinstance(code, str) or not is_valid_sheet_name(name) \
                or name in names:
            raise ValueError("The sheets are not valid.")
        names.add(name)
        total += len(code)
        sheets.append({"name": name, "code": code})
    if total > MAX_WORKBOOK_CHARS:
        raise ValueError("The workbook is too large.")
    return sheets

