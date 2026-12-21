"""The test bench of the AI assistant (tools/ai_benchmark.py, step 5): the
task file, the grading of the AI's result lines, and a whole run in the
browser against the simulated provider (tests/ai_fake_provider.py)."""
import csv
import json
from pathlib import Path

import pytest

from tools import ai_benchmark as bench
from tools.ai_benchmark import Result, grade, parse_tasks, prompt_for

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = ROOT / "tools" / "ai_benchmark" / "tasks_example.md"
OWN = ROOT / "tools" / "ai_benchmark" / "tasks.md"


def sheet(code, name="S1"):
    return {"name": name, "code": code}


# ------------------------------------------------------------------ tasks

class TestTaskFile:
    def test_the_example(self):
        tasks = parse_tasks(EXAMPLE.read_text(encoding="utf-8"))
        assert [t.key for t in tasks] == ["BSP-1", "BSP-2"]
        assert tasks[0].title == "Biegebalken" and tasks[0].text.startswith("Ein Einfeldträger")
        assert tasks[1].results[1] == Result("R_b", "Endtemperatur", "80'degC", 1.0, False)
        assert tasks[1].results[1].is_celsius and not tasks[0].results[0].is_celsius

    def test_magnitude_and_notes(self):
        text = "## A t\nText\n\nErgebnisse:\n- R_a: x = -2'J (1 %, Betrag)\n\nAnmerkung: only for people\n"
        task = parse_tasks(text)[0]
        assert task.results == [Result("R_a", "x", "-2'J", 1.0, True)] and task.text == "Text"

    @pytest.mark.parametrize("text, words", [
        ("## A t\nx\nErgebnisse:\n- R_a: x = 1\n", "not understood"),
        ("## A t\nx\nErgebnisse:\n- R_a: x = 1 (1 %)\n- R_a: y = 2 (1 %)\n", "twice"),
        ("## A t\nx\n", "no results"),
        ("## A t\nx\nErgebnisse:\n- R_a: x = 1 (1 %)\nstray text\n", "unexpected text"),
        ("## A t\nErgebnisse:\n- R_a: x = 1 (1 %)\n## A u\nErgebnisse:\n- R_a: x = 1 (1 %)\n", "used twice"),
    ])
    def test_errors(self, text, words):
        with pytest.raises(ValueError, match=words):
            parse_tasks(text)

    def test_the_prompt_names_the_results_but_never_the_values(self):
        task = parse_tasks(EXAMPLE.read_text(encoding="utf-8"))[0]
        prompt = prompt_for(task)
        assert prompt.startswith(task.text)
        assert "- R_a: größtes Biegemoment\n- R_b: größte Biegespannung" in prompt
        assert "9'kNm" not in prompt and "26.367" not in prompt

    @pytest.mark.skipif(not OWN.exists(), reason="own tasks (tools/ai_benchmark/tasks.md) not here")
    def test_own_tasks_are_valid(self):
        from core.ai_view import describe_workbook
        tasks = parse_tasks(OWN.read_text(encoding="utf-8"))
        code = "\n".join(f"v_{i} = {r.expected}" for i, r in enumerate(r for t in tasks for r in t.results))
        assert "ERROR" not in describe_workbook([sheet(code)])


# ---------------------------------------------------------------- grading

R = [Result("R_a", "work", "11.887'kWh", 1.0)]


class TestGrade:
    @pytest.mark.parametrize("code, status", [
        ("R_a = 11.887'kWh", "right"),
        ("R_a = 42793'kJ", "right"),                             # other unit, same value
        ("R_a = 11.887'kWh*1.009", "right"),
        ("R_a = 11.887'kWh*1.02", "wrong"),
        ("R_a = -11.887'kWh", "wrong"),
        ("R_a = 11.887'kg", "unit"),
        ("R_a = 11.887", "unit"),
        ("W = 11.887'kWh", "missing"),
        ("R_a = x + 1", "unit"),                                 # a symbol, not a value
    ])
    def test_one_result(self, code, status):
        assert grade([sheet(code)], R)["R_a"]["status"] == status

    def test_magnitude_ignores_the_sign(self):
        result = [Result("R_a", "heat", "-119.47'kJ/m^3", 1.0, True)]
        assert grade([sheet("R_a = 119.47'kJ/m^3")], result)["R_a"]["status"] == "right"
        assert grade([sheet("R_a = -119.47'kJ/m^3")], result)["R_a"]["status"] == "right"

    def test_celsius_by_difference(self):
        result = [Result("R_a", "T", "610'degC", 1.0)]               # 1 % of 610 = 6.1 K
        assert grade([sheet("R_a = 615'degC")], result)["R_a"]["status"] == "right"
        assert grade([sheet("R_a = 888.15'K")], result)["R_a"]["status"] == "right"
        assert grade([sheet("R_a = 620'degC")], result)["R_a"]["status"] == "wrong"
        assert grade([sheet("R_a = 610'kg")], result)["R_a"]["status"] == "unit"

    def test_results_in_any_sheet_the_last_one_counts(self):
        sheets = [sheet("R_a = 1'kWh", "A"), sheet("x = 2", "B"), sheet("R_a = 11.887'kWh", "C")]
        assert grade(sheets, R)["R_a"]["status"] == "right"

    def test_a_broken_sheet_does_not_stop_the_grading(self):
        g = grade([sheet("a = (\nR_a = 11.887'kWh\nb = 1/0 +")], R)
        assert g["R_a"]["status"] == "right"

    def test_dimensionless(self):
        result = [Result("R_a", "x", "0.0043592", 3.0)]
        assert grade([sheet("R_a = 0.0044")], result)["R_a"]["status"] == "right"
        assert grade([sheet("R_a = 0.0050")], result)["R_a"]["status"] == "wrong"

    def test_grading_runs_with_a_time_limit(self, monkeypatch):
        import core.safe_runner
        monkeypatch.setattr(core.safe_runner, "run_with_timeout", lambda *a, **k: ("timeout", None))
        assert bench.grade_safely([sheet("R_a = 1")], R) == {"R_a": {"status": "error", "detail": "time limit"}}


def test_without_playwright_it_says_what_to_install(monkeypatch):
    import builtins
    real = builtins.__import__

    def no_playwright(name, *args, **kwargs):
        if name.startswith("playwright"):
            raise ImportError(name)
        return real(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", no_playwright)
    with pytest.raises(SystemExit) as stop:
        bench.run([], Path("unused"))
    assert "python -m playwright install chromium" in str(stop.value)
    assert "requirements-dev.txt" in str(stop.value) and "BUILDING.md" in str(stop.value)


def test_unknown_task_is_refused():
    with pytest.raises(SystemExit, match="unknown task"):
        bench.main(["--tasks", str(EXAMPLE), "--only", "NOPE"])


# ------------------------------------------------------------- a real run

pytest.importorskip("playwright.sync_api")

import ai_proxy  # noqa: E402
from ai_fake_provider import KEY, FakeProvider  # noqa: E402

RIGHT = {"tools": [{"name": "replace_lines", "arguments": {
    "sheet": "S1", "first": 1, "last": 1,
    "text": "F = 12'kN ; L = 3'm ; b = 80'mm ; h = 160'mm\nR_a = F*L/4 | kNm\nR_b = R_a/(b*h^2/6) | MPa"}}]}
WRONG = {"tools": [{"name": "replace_lines", "arguments": {
    "sheet": "S1", "first": 1, "last": 1, "text": "R_a = 400'kJ\nR_b = 79'degC\nbad = (1 +"}}]}


@pytest.fixture(scope="module")
def fake():
    provider = FakeProvider()
    yield provider
    provider.close()


@pytest.fixture
def setup(fake, tmp_path, monkeypatch):
    monkeypatch.setenv("ENGIPAD_CONFIG_DIR", str(tmp_path / "cfg"))
    ai_proxy.save_config({"format": "openai", "base_url": fake.base_url, "model": "fake-pro"}, KEY)
    fake.requests.clear()
    fake.script = []
    tasks = parse_tasks(EXAMPLE.read_text(encoding="utf-8"))
    yield tasks, tmp_path / "out"
    fake.script = []


def chat_requests(fake):
    return [r for r in fake.requests if r["path"] == "/v1/chat/completions"]


def test_a_whole_run(setup, fake):
    tasks, out = setup
    fake.script = [RIGHT, {"text": "Fertig."}, WRONG, {"text": "Fertig."}]
    folder = bench.run(tasks, out, timeout_s=60, log=lambda *a: None)
    rows = list(csv.DictReader(open(folder / "results.csv", encoding="utf-8-sig"), delimiter=";"))
    assert [(r["task"], r["result"], r["status"]) for r in rows] == [
        ("BSP-1", "R_a", "right"), ("BSP-1", "R_b", "right"),
        ("BSP-2", "R_a", "wrong"), ("BSP-2", "R_b", "wrong")]
    assert rows[2]["errors_left"] == "1" and rows[0]["errors_left"] == "0"
    assert rows[0]["actions"] == "1" and rows[0]["model"] == "fake-pro"
    assert json.loads((folder / "summary.json").read_text(encoding="utf-8")) == [{
        "model": "fake-pro", "results_right": 2, "results": 4, "tasks_right": 1, "tasks": 2,
        "tasks_unavailable": 0, "errors_left": 1, "seconds": pytest.approx(sum(float(r["seconds"]) for r in rows[::2]), abs=0.2)}]
    report = (folder / "report.html").read_text(encoding="utf-8")
    assert "2 / 4" in report and "1 / 2" in report and "BSP-2" in report
    book = (folder / "fake-pro" / "run1" / "BSP-1.engipad").read_text(encoding="utf-8")
    assert book.startswith("##S1\nF = 12'kN")
    chat = (folder / "fake-pro" / "run1" / "BSP-2_chat.txt").read_text(encoding="utf-8")
    assert "R_a: wrong" in chat and "PROMPT" in chat and "[report] Sheet S1" in chat
    # every task in a fresh page: the second prompt does not see the first conversation
    second = chat_requests(fake)[2]["body"]["messages"]
    assert [m["role"] for m in second] == ["system", "user"]
    assert "Wasser" in second[1]["content"] and "502.1" not in second[1]["content"]


def test_another_model_and_reference(setup, fake, tmp_path):
    tasks, out = setup
    own = tmp_path / "ref.md"
    own.write_text("A short reference for the test.", encoding="utf-8")
    fake.script = [RIGHT, {"text": "ok"}]
    folder = bench.run(tasks[:1], out, models=["fake-mini"], reference=str(own), timeout_s=60, log=lambda *a: None)
    sent = chat_requests(fake)[0]["body"]
    assert sent["model"] == "fake-mini"
    assert sent["messages"][0] == {"role": "system", "content": "A short reference for the test."}
    assert ai_proxy.load_config()["profile"]["model"] == "fake-pro"      # the user's profile unchanged
    assert (folder / "fake-mini" / "run1" / "BSP-1.engipad").exists()


def test_rate_limit_is_waited_out(setup, fake, monkeypatch):
    tasks, out = setup
    monkeypatch.setattr(bench, "RATE_LIMIT_WAIT_S", 0)
    fake.overloaded = 0
    fake.script = []
    task = bench.Task("Q", "quota", "quota please", [Result("R_a", "x", "1", 1.0)])
    folder = bench.run([task], out, timeout_s=30, log=lambda *a: None)
    rows = list(csv.DictReader(open(folder / "results.csv", encoding="utf-8-sig"), delimiter=";"))
    assert len(chat_requests(fake)) == bench.RATE_LIMIT_TRIES                # tried again
    assert rows[0]["status"] == "unavailable" and rows[0]["problem"].startswith("rate limit (3 tries)")
    assert "429" in rows[0]["problem"]


def test_overloaded_task_starts_again(setup, fake, monkeypatch):
    tasks, out = setup
    waits = []
    monkeypatch.setattr(bench.time, "sleep", waits.append)
    monkeypatch.setattr(ai_proxy, "RETRY_DELAYS_S", (0, 0))
    fake.overloaded = 3                         # the proxy's three tries all get 503
    fake.script = [RIGHT, {"text": "Fertig."}]
    folder = bench.run(tasks[:1], out, timeout_s=60, log=lambda *a: None)
    rows = list(csv.DictReader(open(folder / "results.csv", encoding="utf-8-sig"), delimiter=";"))
    assert [r["status"] for r in rows] == ["right", "right"] and rows[0]["problem"] == ""
    assert [w for w in waits if w] == [bench.OVERLOADED_WAIT_S]   # one pause, then the task anew
    assert len(chat_requests(fake)) == 3 + 2


def test_overloaded_for_good_is_not_counted_as_wrong(setup, fake, monkeypatch):
    tasks, out = setup
    monkeypatch.setattr(bench.time, "sleep", lambda s: None)
    monkeypatch.setattr(ai_proxy, "RETRY_DELAYS_S", (0, 0))
    fake.overloaded = 3 * bench.RATE_LIMIT_TRIES
    fake.script = [WRONG, {"text": "Fertig."}]          # only the second task gets an answer
    folder = bench.run(tasks, out, timeout_s=60, log=lambda *a: None)
    rows = list(csv.DictReader(open(folder / "results.csv", encoding="utf-8-sig"), delimiter=";"))
    assert [r["status"] for r in rows] == ["unavailable", "unavailable", "wrong", "wrong"]
    assert rows[0]["problem"].startswith("provider overloaded (3 tries)") and "503" in rows[0]["problem"]
    s = json.loads((folder / "summary.json").read_text(encoding="utf-8"))[0]
    assert (s["results_right"], s["results"], s["tasks_right"], s["tasks"], s["tasks_unavailable"]) == (0, 2, 0, 1, 1)
    assert "Anbieter nicht erreichbar" in (folder / "report.html").read_text(encoding="utf-8")


def test_time_limit_per_task(setup, fake):
    tasks, out = setup
    task = bench.Task("S", "slow", "slow please", [Result("R_a", "x", "1", 1.0)])
    folder = bench.run([task], out, timeout_s=2, log=lambda *a: None)
    rows = list(csv.DictReader(open(folder / "results.csv", encoding="utf-8-sig"), delimiter=";"))
    assert rows[0]["problem"] == "no answer within 2 s" and rows[0]["status"] == "missing"


def test_without_a_connection_it_says_so(tmp_path, monkeypatch):
    monkeypatch.setenv("ENGIPAD_CONFIG_DIR", str(tmp_path / "empty"))
    with pytest.raises(SystemExit, match="No AI connection"):
        bench._model_config_dir(None)
