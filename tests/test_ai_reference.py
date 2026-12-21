"""The language reference of the AI assistant (static/ai/reference.md, step 4).

The AI learns EngiPad from this file only, so it must never teach wrong
syntax: every ```engipad block is calculated and must give no error, every
```wrong block must give at least one (it shows a trap). Every function
named in code must exist. The user may edit the file; these tests then
tell at once what does not work.
"""
import re
import threading
from pathlib import Path

import pytest

from core.workbook import evaluate_workbook
from mathlib.functions import NUMERIC_FUNCTIONS, RESERVED_FUNCTION_NAMES

ROOT = Path(__file__).resolve().parent.parent
REFERENCE = ROOT / "static" / "ai" / "reference.md"
TEXT = REFERENCE.read_text(encoding="utf-8")
BLOCKS = re.findall(r"```(engipad|wrong|text)\n(.*?)```", TEXT, re.S)
RUNNABLE = [body for kind, body in BLOCKS if kind == "engipad"]
WRONG = [body for kind, body in BLOCKS if kind == "wrong"]


def errors_of(body):
    if body.lstrip().startswith("##"):
        outcome = evaluate_workbook(body, 1e-4, None, all_sheets=True)
        blocks = [block for _name, sheet in outcome["all"] for block in sheet]
    else:
        blocks = evaluate_workbook(body, 1e-4)["results"]
    return [item.get("content", "") for block in blocks for item in block
            if "Error" in (item.get("content") or "")]


def needs_coolprop(body):
    return "prop(" in body


def first_line(body):
    return body.strip().splitlines()[0][:50]


@pytest.mark.parametrize("body", RUNNABLE, ids=first_line)
def test_every_example_calculates_without_error(body):
    if needs_coolprop(body):
        pytest.importorskip("CoolProp")
    assert errors_of(body) == []


@pytest.mark.parametrize("body", WRONG, ids=first_line)
def test_every_counterexample_really_fails(body):
    assert errors_of(body)


def test_there_are_enough_examples():
    assert len(RUNNABLE) >= 15 and len(WRONG) >= 1
    assert all(kind in ("engipad", "wrong", "text") for kind, _ in BLOCKS)
    assert TEXT.count("```") == 2 * len(BLOCKS)              # no block with another or no language


def test_every_function_in_code_exists():
    code = "\n".join(body for _kind, body in BLOCKS) + "\n" + "\n".join(re.findall(r"`([^`\n]+)`", TEXT))
    own = set(re.findall(r"^\s*([^\W\d]\w*)\([^)]*\)\s*=(?!=)", code, re.M))   # f(x) = ... in the examples
    called = set(re.findall(r"(?<![\w'.])([^\W\d]\w*)\(", code))
    known = set(NUMERIC_FUNCTIONS) | set(RESERVED_FUNCTION_NAMES) | own
    assert called - known == set(), called - known


def test_the_rules_the_tools_rely_on():
    for words in ("read_workbook", "replace_lines", "create_sheet", "last = first - 1",
                  "language of the user's last message", "| unit", "Sheet::name", "prop(", "haprop("):
        assert words in TEXT, words


def test_angles_in_degree_correlations():
    # the AI wrote 45'deg into the Fritz correlation: result 57 times too small
    assert "β_0/(1'deg)" in TEXT and "π/180" in TEXT
    from core.ai_view import describe_workbook
    body = next(b for b in RUNNABLE if "1'deg" in b)
    shown = describe_workbook([{"name": "S1", "code": body}])
    assert "= 2.3452\\,\\mathrm{mm}" in shown, shown


def test_celsius_is_absolute_and_numbers_come_from_engipad():
    # the AI wrote T + 273.15'K (TD-3.1, TD-4.2, WUE-6.4) and reported its own numbers
    assert "Never add `273.15'K`" in TEXT and "596.3 K" in TEXT
    assert "Report the numbers EngiPad calculated" in TEXT
    assert "Do **not** divide a plain number by `1'deg`" in TEXT
    from core.ai_view import describe_workbook
    body = next(b for b in RUNNABLE if "ΔS = Q/T" in b)
    shown = describe_workbook([{"name": "S1", "code": body}])
    for value in ("= 154.73\\,", "= 199.58\\,", "= 323.15\\,"):
        assert value in shown, (value, shown)


def test_si_inside_and_one_subscript():
    # the AI wrote "T_s_K = T_s | K" (not needed, and shown as "Ts" with index K)
    assert "never convert by hand" in TEXT and "only changes how a result is shown" in TEXT
    assert "One subscript per name" in TEXT and "`T_{s,K}`" in TEXT
    from core.ai_view import describe_workbook
    body = next(b for b in RUNNABLE if "s = v*t | km" in b)
    shown = describe_workbook([{"name": "S1", "code": body}])
    for value in ("= 15\\,\\mathrm{km}", "= 12.5\\,\\mathrm{kWh}", "= 279.74\\,"):
        assert value in shown, (value, shown)
    two = describe_workbook([{"name": "S1", "code": "T_s_K = 1\nT_{s,K} = 1"}])
    assert "Ts_{\\text{K}}" in two and "T_{\\text{s,K}}" in two


def test_size_stays_reasonable():
    # every request carries it: long enough to be useful, not without limit
    words = len(TEXT.split())
    assert 1500 <= words <= 5000, words


def test_it_goes_into_every_build():
    from tools.build_web import STATIC_EXCLUDE
    assert "reference.md" not in STATIC_EXCLUDE and "ai" not in STATIC_EXCLUDE
    assert REFERENCE.is_file()


# --------------------------------------------------------------- browser

playwright_sync = pytest.importorskip("playwright.sync_api")

from werkzeug.serving import make_server  # noqa: E402

import ai_proxy  # noqa: E402
import app as app_module  # noqa: E402
from ai_fake_provider import KEY, FakeProvider  # noqa: E402


@pytest.fixture(scope="module")
def fake():
    provider = FakeProvider()
    yield provider
    provider.close()


@pytest.fixture(scope="module")
def page_url():
    app_module.app.config["ENGIPAD_LOCAL"] = True
    server = make_server("127.0.0.1", 0, app_module.app, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/"
    server.shutdown()
    app_module.app.config["ENGIPAD_LOCAL"] = False


@pytest.fixture(scope="module")
def browser():
    with playwright_sync.sync_playwright() as p:
        try:
            instance = p.chromium.launch()
        except Exception as exc:  # no browser installed
            pytest.skip(f"Chromium not available: {exc}")
        yield instance
        instance.close()


def system_message_sent(browser, page_url, fake, tmp_path, monkeypatch, route=None):
    monkeypatch.setenv("ENGIPAD_CONFIG_DIR", str(tmp_path / "cfg"))
    ai_proxy.save_config({"format": "openai", "base_url": fake.base_url, "model": "fake-pro"}, KEY)
    context = browser.new_context()
    context.add_init_script("localStorage.setItem('engipad_ai_enabled', '1'); "
                            "localStorage.setItem('engipad_ai_panel', 'open');")
    try:
        page = context.new_page()
        if route:
            page.route("**/static/ai/reference.md", route)
        page.goto(page_url, wait_until="domcontentloaded")
        page.wait_for_selector("#ai-hint:has-text('Connected')")
        page.fill("#ai-input", "hi")
        page.press("#ai-input", "Enter")
        page.wait_for_selector("#ai-chat .ai-msg-assistant:not(.is-streaming)")
        return fake.requests[-1]["body"]["messages"][0]
    finally:
        context.close()


def test_the_reference_is_the_system_message(browser, page_url, fake, tmp_path, monkeypatch):
    message = system_message_sent(browser, page_url, fake, tmp_path, monkeypatch)
    assert message == {"role": "system", "content": TEXT}


def test_without_the_file_the_short_form_is_used(browser, page_url, fake, tmp_path, monkeypatch):
    message = system_message_sent(browser, page_url, fake, tmp_path, monkeypatch,
                                  route=lambda r: r.fulfill(status=404, body="missing"))
    assert message["role"] == "system" and "EngiPad" in message["content"]
    assert "read_workbook" in message["content"] and len(message["content"]) < 3000
