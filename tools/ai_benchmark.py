"""EngiPad test bench for the AI assistant ("Prüfstein", step 5).

Lets the AI solve exercises in the real EngiPad (desktop version in a
browser driven by Playwright: the same reference, tools and marks as for a
user) and compares its results with the known solutions.

    python tools/ai_benchmark.py                       all tasks, the model set up in EngiPad
    python tools/ai_benchmark.py --only TD-4.6,WÜ-7.2
    python tools/ai_benchmark.py --model gemini-a,gemini-b --runs 3
    python tools/ai_benchmark.py --reference my_reference.md
    python tools/ai_benchmark.py --headed               watch the browser

Tasks: tools/ai_benchmark/tasks.md (format: see tasks_example.md next to
it). Per task: the text the AI gets, and under "Ergebnisse:" lines

    - R_a: meaning = expected EngiPad value (tolerance %[, Betrag])

The AI gets the text plus the list of names and meanings (never the
expected values) and must end its sheet with one line per result:
R_a = ... . A result counts as right when R_a/expected is 1 within the
tolerance (units converted; a wrong dimension is wrong); degC values are
compared by their difference; "Betrag" ignores the sign.

Connection and key: the profile set up in EngiPad (ai.json, see
ai_proxy.py); --model uses the same provider and key with another model.
Costs go to the user's account. Results: ai_benchmark_results/<time>/
report.html, results.csv and per task the AI's sheets and the chat.

Needs playwright and Chromium (requirements-dev.txt):
    python -m playwright install chromium
"""
import argparse
import csv
import html
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEFAULT_TASKS = ROOT / "tools" / "ai_benchmark" / "tasks.md"
DEFAULT_OUT = ROOT / "ai_benchmark_results"
GRADE_TIMEOUT_S = 60
# The provider could not answer (429 limit per minute, 503 overloaded): the
# task starts again from scratch after a pause, at most RATE_LIMIT_TRIES
# times in all. Still no answer -> "unavailable", not counted as wrong.
RATE_LIMIT_WAIT_S = 60
OVERLOADED_WAIT_S = 30
RATE_LIMIT_TRIES = 3
NOT_REACHED = {"answered 429": "rate limit", "answered 503": "provider overloaded",
               "answered 529": "provider overloaded"}
NAME_RE = re.compile(r"^R_[a-z]$")


# ---------------------------------------------------------------- tasks

@dataclass
class Result:
    name: str          # R_a
    meaning: str
    expected: str      # EngiPad value, e.g. 11.887'kWh
    tolerance: float   # percent
    magnitude: bool = False

    @property
    def is_celsius(self) -> bool:
        return self.expected.replace(" ", "").endswith("'degC")


@dataclass
class Task:
    key: str
    title: str
    text: str
    results: list = field(default_factory=list)


_RESULT_RE = re.compile(r"^-\s*(R_[a-z])\s*:\s*(.+?)\s*=\s*(.+?)\s*\(\s*([0-9.]+)\s*%\s*(,\s*Betrag\s*)?\)\s*$")


def parse_tasks(text: str) -> list:
    """The tasks of a tasks.md. Raises ValueError with the line on errors."""
    tasks, current, part = [], None, None
    for number, line in enumerate(text.splitlines(), start=1):
        if line.startswith("## "):
            head = line[3:].strip().split(None, 1)
            current = Task(head[0], head[1] if len(head) > 1 else head[0], "")
            tasks.append(current)
            part = "text"
            continue
        if current is None:
            continue                                   # the introduction
        stripped = line.strip()
        if stripped == "Ergebnisse:":
            part = "results"
            continue
        if part == "results":
            if stripped.startswith("Anmerkung"):
                part = "note"
            elif stripped.startswith("-"):
                match = _RESULT_RE.match(stripped)
                if not match:
                    raise ValueError(f"line {number}: result not understood: {stripped}")
                name, meaning, expected, tolerance, magnitude = match.groups()
                if any(r.name == name for r in current.results):
                    raise ValueError(f"line {number}: {name} twice in {current.key}")
                current.results.append(Result(name, meaning, expected, float(tolerance), bool(magnitude)))
            elif stripped:
                raise ValueError(f"line {number}: unexpected text below Ergebnisse: {stripped}")
        elif part == "text":
            current.text += line + "\n"
    keys = [t.key for t in tasks]
    for task in tasks:
        task.text = task.text.strip()
        if not task.results:
            raise ValueError(f"{task.key}: no results")
        if keys.count(task.key) > 1:
            raise ValueError(f"{task.key}: key used twice")
    return tasks


def prompt_for(task: Task) -> str:
    lines = [task.text, "",
             "Löse die Aufgabe in EngiPad im leeren Blatt. Schreibe am Ende für jedes gesuchte Ergebnis "
             "eine eigene Zeile in der Form R_a = ... (mit Einheit, wenn das Ergebnis eine hat):"]
    lines += [f"- {r.name}: {r.meaning}" for r in task.results]
    return "\n".join(lines)


# --------------------------------------------------------------- grading

PROBE_SHEET = "Pruefstein_check"


def grade(sheets: list, results: list) -> dict:
    """sheets: [{"name", "code"}] of the AI; results: [Result] as dicts or
    objects. -> {name: {"status": right|wrong|missing|unit|error, "detail"}}.
    Runs EngiPad itself; call it through grade_safely() (time limit)."""
    from core.workbook import Sheet, Workbook

    results = [r if isinstance(r, Result) else Result(**r) for r in results]
    names = [s["name"] for s in sheets]
    book = Workbook([Sheet(s["name"], s["code"]) for s in sheets], 1e-6)
    where = {}
    for name in names:
        book.evaluate(name)
        context = book._contexts.get(name)  # noqa: SLF001 (own project)
        for result in results:
            if context is not None and result.name in context.user_vars:
                where[result.name] = name                    # the last sheet that has it
    probes, out = [], {}
    for result in results:
        if result.name not in where:
            out[result.name] = {"status": "missing", "detail": f"no line {result.name} = ..."}
            continue
        ref = f"{where[result.name]}::{result.name}"
        if result.is_celsius:
            probes.append((result, f"pr_{result.name[2:]}", f"({ref} - {result.expected})/(1'K)"))
        else:
            probes.append((result, f"pr_{result.name[2:]}", f"{ref}/({result.expected})"))
    code = "\n".join(f"{probe} = {expr}" for _r, probe, expr in probes)
    book = Workbook([Sheet(s["name"], s["code"]) for s in sheets] + [Sheet(PROBE_SHEET, code)], 1e-6)
    blocks = book.evaluate(PROBE_SHEET) if probes else []
    context = book._contexts.get(PROBE_SHEET)  # noqa: SLF001
    for index, (result, probe, _expr) in enumerate(probes):
        block = blocks[index] if index < len(blocks) else []
        errors = [i.get("content", "") for i in block if "Error" in (i.get("content") or "")]
        value = context.var_ns.get(probe) if context is not None and probe in context.user_vars else None
        if errors or value is None:
            detail = errors[0] if errors else "no value"
            unit = "incompatible" in detail or "dimension" in detail
            out[result.name] = {"status": "unit" if unit else "error", "detail": _plain(detail)}
            continue
        if not getattr(value, "is_number", False) or getattr(value, "free_symbols", None):
            out[result.name] = {"status": "unit", "detail": f"unit does not fit {result.expected}"}
            continue
        try:
            number = complex(value)
        except (TypeError, ValueError):
            out[result.name] = {"status": "error", "detail": "not a number"}
            continue
        if abs(number.imag) > 1e-9 * max(1.0, abs(number.real)):
            out[result.name] = {"status": "wrong", "detail": "complex value"}
            continue
        number = number.real
        if result.is_celsius:
            limit = max(0.1, result.tolerance / 100 * abs(float(result.expected.split("'")[0])))
            ok = abs(number) <= limit
            detail = f"{number:+.4g} K from {result.expected}"
        else:
            ratio = abs(number) if result.magnitude else number
            ok = abs(ratio - 1) <= result.tolerance / 100
            detail = f"{ratio:.5g} × expected"
        out[result.name] = {"status": "right" if ok else "wrong", "detail": detail}
    return out


def _plain(latex: str) -> str:
    text = re.sub(r"\\text\{(.*)\}$", r"\1", latex.strip())
    return text.replace("\\_", "_").replace("\\textasciicircum{}", "^")[:200]


def grade_safely(sheets, results, timeout=GRADE_TIMEOUT_S) -> dict:
    from core.safe_runner import run_with_timeout

    plain = [r.__dict__ if isinstance(r, Result) else r for r in results]
    status, value = run_with_timeout(grade, args=(sheets, plain), timeout=timeout)
    if status == "ok":
        return value
    detail = "time limit" if status == "timeout" else f"failed: {value}"
    return {(r["name"]): {"status": "error", "detail": detail} for r in plain}


def error_lines(sheets) -> int:
    from core.ai_view import describe_workbook
    from core.safe_runner import run_with_timeout

    status, text = run_with_timeout(describe_workbook, args=(sheets,), timeout=GRADE_TIMEOUT_S)
    return text.count("ERROR:") if status == "ok" else -1


# --------------------------------------------------------------- running

def _serve_engipad():
    from werkzeug.serving import make_server

    from app import create_app

    app = create_app()
    app.config["ENGIPAD_LOCAL"] = True
    server = make_server("127.0.0.1", 0, app, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_port}/"


ENABLE_AI = ("try { if (!sessionStorage.getItem('bench')) { sessionStorage.setItem('bench', '1'); "
             "localStorage.clear(); localStorage.setItem('engipad_ai_enabled', '1'); "
             "localStorage.setItem('engipad_ai_panel', 'open'); "
             "localStorage.setItem('engipad_editor_panel', 'open'); } } catch (e) {}")


def solve_one(browser, url, task, timeout_s, reference_text=None, headed=False) -> dict:
    """One task in a fresh browser page. -> {"sheets", "chat", "actions",
    "seconds", "problem"}"""
    context = browser.new_context(viewport={"width": 1500, "height": 900})
    context.add_init_script(ENABLE_AI)
    try:
        page = context.new_page()
        if reference_text is not None:
            page.route("**/static/ai/reference.md",
                       lambda route: route.fulfill(status=200, body=reference_text,
                                                   content_type="text/markdown; charset=utf-8"))
        page.goto(url, wait_until="domcontentloaded")
        page.wait_for_selector("#ai-hint:has-text('Connected')", timeout=30000)
        start = time.monotonic()
        page.fill("#ai-input", prompt_for(task))
        page.press("#ai-input", "Enter")
        problem = ""
        try:
            page.wait_for_function(
                "document.getElementById('ai-send-btn').textContent === 'Send' && "
                "document.querySelectorAll('#ai-chat .ai-msg').length >= 2", timeout=timeout_s * 1000)
        except Exception:  # noqa: BLE001 -- the time limit of the task
            problem = f"no answer within {timeout_s} s"
            page.click("#ai-send-btn")                    # Stop
            page.wait_for_timeout(1000)
        seconds = time.monotonic() - start
        chat = page.evaluate("""() => Array.from(document.querySelectorAll('#ai-chat .ai-msg'))
            .map(el => ({kind: el.className.replace('ai-msg ai-msg-', '').split(' ')[0], text: el.textContent}))""")
        errors = [m["text"] for m in chat if m["kind"] == "error"]
        if errors and not problem:
            problem = errors[-1]
        sheets = page.evaluate("EngiPadEditor.aiSheets()")
        actions = page.locator("#ai-chat .ai-report-item").count()
        return {"sheets": sheets, "chat": chat, "actions": actions, "seconds": round(seconds, 1),
                "problem": problem}
    finally:
        context.close()


def _model_config_dir(model: str | None):
    """A config folder with the user's profile, the model replaced."""
    import ai_proxy

    config = ai_proxy.load_config()
    if not config["profile"]["base_url"]:
        raise SystemExit("No AI connection set up in EngiPad (AI assistant -> Connection).")
    if not model:
        return None
    folder = tempfile.mkdtemp(prefix="engipad-bench-")
    profile = dict(config["profile"], model=model)
    Path(folder, ai_proxy.CONFIG_NAME).write_text(
        json.dumps({"version": 1, "profile": profile, "key": config["key"]}), encoding="utf-8")
    return folder


def not_reached(problem: str) -> str:
    """'rate limit' / 'provider overloaded' if the provider did not answer."""
    return next((why for words, why in NOT_REACHED.items() if words in problem), "")


PLAYWRIGHT_MISSING = """The test bench needs Playwright and its Chromium browser. Once, in the
folder engipad (on Debian/Ubuntu inside a virtual environment, see BUILDING.md):
    python -m pip install -r requirements.txt -r requirements-dev.txt
    python -m playwright install chromium"""


def run(tasks, out_dir: Path, models=(None,), runs=1, reference=None, timeout_s=180,
        headed=False, browser_name="chromium", log=print) -> Path:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise SystemExit(PLAYWRIGHT_MISSING) from None

    import ai_proxy

    stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    folder = Path(out_dir) / stamp
    folder.mkdir(parents=True, exist_ok=True)
    reference_text = Path(reference).read_text(encoding="utf-8") if reference else None
    reference_name = Path(reference).name if reference else "static/ai/reference.md"
    server, url = _serve_engipad()
    rows = []
    try:
        with sync_playwright() as p:
            browser = getattr(p, browser_name).launch(headless=not headed)
            for model in models:
                temp = _model_config_dir(model)
                saved_env = os.environ.get("ENGIPAD_CONFIG_DIR")
                if temp:
                    os.environ["ENGIPAD_CONFIG_DIR"] = temp
                model_name = model or ai_proxy.load_config()["profile"]["model"]
                try:
                    for run_no in range(1, runs + 1):
                        for task in tasks:
                            log(f"[{model_name} #{run_no}] {task.key} ...")
                            for attempt in range(1, RATE_LIMIT_TRIES + 1):
                                outcome = solve_one(browser, url, task, timeout_s, reference_text, headed)
                                why = not_reached(outcome["problem"])
                                if not why or attempt == RATE_LIMIT_TRIES:
                                    break
                                wait = RATE_LIMIT_WAIT_S if why == "rate limit" else OVERLOADED_WAIT_S
                                log(f"   {why}, waiting {wait} s, then the task again")
                                time.sleep(wait)
                            if why:
                                outcome["problem"] = f"{why} ({attempt} tries): {outcome['problem']}"
                                grades = {r.name: {"status": "unavailable", "detail": why} for r in task.results}
                            else:
                                grades = grade_safely(outcome["sheets"], task.results)
                            left = error_lines(outcome["sheets"])
                            _save_task(folder, model_name, run_no, task, outcome, grades)
                            for result in task.results:
                                g = grades.get(result.name, {"status": "error", "detail": "?"})
                                rows.append({"model": model_name, "run": run_no, "task": task.key,
                                             "result": result.name, "meaning": result.meaning,
                                             "expected": result.expected, "status": g["status"],
                                             "detail": g["detail"], "errors_left": left,
                                             "actions": outcome["actions"], "seconds": outcome["seconds"],
                                             "problem": outcome["problem"]})
                            right = sum(1 for r in task.results if grades.get(r.name, {}).get("status") == "right")
                            log(f"   {right}/{len(task.results)} right, {left} errors left, "
                                f"{outcome['seconds']} s" + (f", {outcome['problem']}" if outcome["problem"] else ""))
                finally:
                    if temp:
                        if saved_env is None:
                            os.environ.pop("ENGIPAD_CONFIG_DIR", None)
                        else:
                            os.environ["ENGIPAD_CONFIG_DIR"] = saved_env
                        shutil.rmtree(temp, ignore_errors=True)
            browser.close()
    finally:
        server.shutdown()
    _write_csv(folder / "results.csv", rows)
    _write_report(folder / "report.html", rows, reference_name)
    (folder / "summary.json").write_text(json.dumps(summary(rows), indent=2, ensure_ascii=False) + "\n",
                                         encoding="utf-8")
    return folder


def _safe(name: str) -> str:
    return re.sub(r"[^\w.-]+", "_", name)


def _save_task(folder, model, run_no, task, outcome, grades):
    place = folder / _safe(model) / f"run{run_no}"
    place.mkdir(parents=True, exist_ok=True)
    book = "\n".join(f"##{s['name']}\n{s['code']}" for s in outcome["sheets"])
    (place / f"{_safe(task.key)}.engipad").write_text(book + "\n", encoding="utf-8")
    chat = [f"[{m['kind']}] {m['text']}" for m in outcome["chat"]]
    marks = [f"{name}: {g['status']} ({g['detail']})" for name, g in grades.items()]
    (place / f"{_safe(task.key)}_chat.txt").write_text(
        "PROMPT\n" + prompt_for(task) + "\n\nCHAT\n" + "\n\n".join(chat) + "\n\nGRADES\n" + "\n".join(marks) + "\n",
        encoding="utf-8")


FIELDS = ["model", "run", "task", "result", "meaning", "expected", "status", "detail",
          "errors_left", "actions", "seconds", "problem"]


def _write_csv(path, rows):
    with open(path, "w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS, delimiter=";")
        writer.writeheader()
        writer.writerows(rows)


def summary(rows) -> list:
    """Per model: results right, tasks fully right, errors left, time.
    Tasks the provider never answered ("unavailable") are counted apart
    and are not part of results/tasks."""
    out = []
    for model in dict.fromkeys(r["model"] for r in rows):
        every = [r for r in rows if r["model"] == model]
        mine = [r for r in every if r["status"] != "unavailable"]
        tasks = {}
        for r in mine:
            tasks.setdefault((r["run"], r["task"]), []).append(r)
        full = sum(1 for parts in tasks.values() if all(p["status"] == "right" for p in parts))
        out.append({"model": model, "results_right": sum(r["status"] == "right" for r in mine),
                    "results": len(mine), "tasks_right": full, "tasks": len(tasks),
                    "tasks_unavailable": len({(r["run"], r["task"]) for r in every if r["status"] == "unavailable"}),
                    "errors_left": sum(parts[0]["errors_left"] for parts in tasks.values() if parts[0]["errors_left"] > 0),
                    "seconds": round(sum(parts[0]["seconds"] for parts in tasks.values()), 1)})
    return out


COLORS = {"right": "#e6f4ea", "wrong": "#fdecea", "missing": "#fff4c2", "unit": "#fde2cf", "error": "#eeeeee",
          "unavailable": "#e8eef7"}


def _write_report(path, rows, reference_name):
    e = html.escape
    parts = ["<!DOCTYPE html><html lang='de'><head><meta charset='utf-8'><title>EngiPad-Prüfstein</title>",
             "<style>body{font-family:sans-serif;margin:24px;color:#222}table{border-collapse:collapse;margin:12px 0}"
             "td,th{border:1px solid #ccc;padding:4px 8px;font-size:13px;text-align:left;vertical-align:top}"
             "th{background:#f3f3f1}</style></head><body>",
             f"<h1>EngiPad-Prüfstein</h1><p>{e(datetime.now().strftime('%d.%m.%Y %H:%M'))} · "
             f"Referenz: {e(reference_name)}</p><h2>Zusammenfassung</h2><table><tr><th>Modell</th>"
             "<th>Ergebnisse richtig</th><th>Aufgaben ganz richtig</th><th>Aufgaben mit Fehlermeldungen</th>"
             "<th>Anbieter nicht erreichbar</th><th>Zeit (s)</th></tr>"]
    for s in summary(rows):
        tasks_with_errors = len({(r["run"], r["task"]) for r in rows if r["model"] == s["model"] and r["errors_left"] > 0})
        parts.append(f"<tr><td>{e(s['model'])}</td><td>{s['results_right']} / {s['results']}</td>"
                     f"<td>{s['tasks_right']} / {s['tasks']}</td><td>{tasks_with_errors}</td><td>{s['tasks_unavailable']}</td><td>{s['seconds']}</td></tr>")
    parts.append("</table><p>Nicht erreichbar: Der Anbieter hat auch nach mehreren Versuchen nicht "
                 "geantwortet (429/503); diese Aufgaben zählen weder als richtig noch als falsch.</p>"
                 "<h2>Einzelergebnisse</h2><table><tr>" + "".join(f"<th>{e(f)}</th>" for f in FIELDS) + "</tr>")
    for r in rows:
        color = COLORS.get(r["status"], "#fff")
        parts.append(f"<tr style='background:{color}'>" + "".join(f"<td>{e(str(r[f]))}</td>" for f in FIELDS) + "</tr>")
    parts.append("</table></body></html>")
    Path(path).write_text("".join(parts), encoding="utf-8")


def main(argv=None):
    parser = argparse.ArgumentParser(description="EngiPad test bench for the AI assistant.")
    parser.add_argument("--tasks", default=str(DEFAULT_TASKS))
    parser.add_argument("--only", default="", help="task keys, separated by commas")
    parser.add_argument("--model", default="", help="models (same provider and key), separated by commas")
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--reference", default="", help="another version of static/ai/reference.md")
    parser.add_argument("--timeout", type=int, default=180, help="seconds per task")
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    parser.add_argument("--headed", action="store_true", help="show the browser")
    parser.add_argument("--browser", default="chromium", choices=["chromium", "firefox"])
    args = parser.parse_args(argv)

    tasks = parse_tasks(Path(args.tasks).read_text(encoding="utf-8"))
    if args.only:
        wanted = [k.strip() for k in args.only.split(",") if k.strip()]
        unknown = [k for k in wanted if k not in {t.key for t in tasks}]
        if unknown:
            raise SystemExit(f"unknown task(s): {', '.join(unknown)}")
        tasks = [t for t in tasks if t.key in wanted]
    models = [m.strip() for m in args.model.split(",") if m.strip()] or [None]
    folder = run(tasks, Path(args.out), models, max(1, args.runs), args.reference or None,
                 args.timeout, args.headed, args.browser)
    print(f"\nReport: {folder / 'report.html'}")
    for s in json.loads((folder / "summary.json").read_text(encoding="utf-8")):
        print(f"{s['model']}: {s['results_right']}/{s['results']} results right, "
              f"{s['tasks_right']}/{s['tasks']} tasks fully right, {s['seconds']} s"
              + (f", {s['tasks_unavailable']} task(s) not reached (provider)" if s["tasks_unavailable"] else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
