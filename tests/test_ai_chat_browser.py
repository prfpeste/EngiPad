"""AI assistant, step 2, in the browser (Chromium): connection form, chat,
Stop, conversation in the tab, keys. The local desktop (ENGIPAD_LOCAL)
relays to a simulated provider (tests/ai_fake_provider.py). Skipped
without playwright/Chromium, like tests/test_layout_frame.py.
"""
import threading

import pytest

playwright_sync = pytest.importorskip("playwright.sync_api")

from werkzeug.serving import make_server  # noqa: E402

import ai_proxy  # noqa: E402
import app as app_module  # noqa: E402
from ai_fake_provider import ANSWER_PREFIX, KEY, FakeProvider  # noqa: E402

AI_ON = ("try { if (!sessionStorage.getItem('t')) { sessionStorage.setItem('t', '1'); "
         "localStorage.setItem('engipad_ai_enabled', '1'); localStorage.setItem('engipad_ai_panel', 'open'); "
         "%s } } catch (e) {}")
EDITOR_OPEN = "localStorage.setItem('engipad_editor_panel', 'open');"


@pytest.fixture(scope="module")
def fake():
    provider = FakeProvider()
    yield provider
    provider.close()


@pytest.fixture(scope="module")
def local_url():
    """The desktop: the module's app with ENGIPAD_LOCAL (like run.py)."""
    app_module.app.config["ENGIPAD_LOCAL"] = True
    server = make_server("127.0.0.1", 0, app_module.app, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/"
    server.shutdown()
    app_module.app.config["ENGIPAD_LOCAL"] = False


@pytest.fixture(scope="module")
def server_url():
    """A server (not local): a separate app without ENGIPAD_LOCAL."""
    server = make_server("127.0.0.1", 0, app_module.create_app(), threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/"
    server.shutdown()


@pytest.fixture
def config_dir(tmp_path, monkeypatch):
    # read by ai_proxy on every request (the server thread sees it too)
    monkeypatch.setenv("ENGIPAD_CONFIG_DIR", str(tmp_path / "cfg"))
    return tmp_path / "cfg"


@pytest.fixture(scope="module")
def browser():
    with playwright_sync.sync_playwright() as p:
        try:
            instance = p.chromium.launch()
        except Exception as exc:  # no browser installed
            pytest.skip(f"Chromium not available: {exc}")
        yield instance
        instance.close()


@pytest.fixture
def make_page(browser, local_url, config_dir):
    opened = []

    def make(extra="", url=None, width=1400, height=800):
        context = browser.new_context(viewport={"width": width, "height": height})
        context.add_init_script(AI_ON % extra)
        page = context.new_page()
        page.errors = []
        page.on("pageerror", lambda e: page.errors.append(str(e)))
        page.goto(url or local_url, wait_until="domcontentloaded")
        page.wait_for_selector('[data-icon="calc"] svg')
        opened.append(page)
        return page
    yield make
    for page in opened:
        assert not page.errors, page.errors
        page.context.close()


def connected(fake):
    ai_proxy.save_config({"format": "openai", "base_url": fake.base_url, "model": "fake-pro"}, KEY)


def status(page):
    return page.inner_text("#ai-connection-status")


def wait_status(page, words):
    page.wait_for_function("w => document.getElementById('ai-connection-status').textContent.includes(w)",
                           arg=words, timeout=10000)


def wait_answer_done(page, count=1):
    page.wait_for_function("n => document.querySelectorAll('#ai-chat .ai-msg-assistant').length >= n"
                           " && !document.querySelector('#ai-chat .is-streaming')", arg=count, timeout=10000)


def ask(page, text):
    page.fill("#ai-input", text)
    page.press("#ai-input", "Enter")


def messages(page):
    return page.evaluate("""() => Array.from(document.querySelectorAll('#ai-chat .ai-msg'))
        .map(el => [el.className.replace('ai-msg ai-msg-', '').split(' ')[0], el.textContent])""")


class TestConnection:
    def test_opens_by_itself_when_nothing_is_set_up(self, make_page):
        page = make_page()
        page.wait_for_selector("#ai-connection", state="visible")
        assert page.get_attribute("#ai-connection-btn", "aria-expanded") == "true"
        assert page.is_disabled("#ai-input") and page.is_disabled("#ai-send-btn")
        assert "Not connected yet" in page.inner_text("#ai-hint")
        assert page.inner_text("#ai-path") == "Stored in " + ai_proxy.config_path()

    def test_load_models_test_and_save(self, make_page, fake, config_dir):
        page = make_page()
        page.wait_for_selector("#ai-connection", state="visible")
        page.fill("#ai-base-url", fake.base_url)
        page.fill("#ai-key", KEY)
        page.click("#ai-models-btn")
        wait_status(page, "2 models found.")
        assert page.evaluate("Array.from(document.querySelectorAll('#ai-model-list option')).map(o => o.value)") \
            == ["fake-mini", "fake-pro"]
        page.fill("#ai-model", "fake-pro")
        page.click("#ai-test-btn")
        wait_status(page, "The connection works. Answer: OK")
        page.click("#ai-save-btn")
        page.wait_for_selector("#ai-connection", state="hidden")
        assert ai_proxy.load_config() == {"key": KEY, "profile": {
            "format": "openai", "base_url": fake.base_url, "model": "fake-pro"}}
        assert page.is_enabled("#ai-input") and page.evaluate("document.activeElement.id") == "ai-input"
        assert page.inner_text("#ai-hint") == "Connected to fake-pro. Ask a question."
        page.click("#ai-connection-btn")
        assert page.input_value("#ai-key") == ""                          # never shown again
        assert page.inner_text("#ai-key-text") == f"Key saved, ends in \u2026{KEY[-4:]}."
        assert KEY not in page.content()

    def test_wrong_key_and_wrong_address_are_explained(self, make_page, fake):
        page = make_page()
        page.wait_for_selector("#ai-connection", state="visible")
        page.fill("#ai-base-url", fake.base_url)
        page.fill("#ai-key", "sk-wrong-00000000")
        page.fill("#ai-model", "fake-pro")
        page.click("#ai-test-btn")
        wait_status(page, "API key not valid")
        assert page.evaluate("document.getElementById('ai-connection-status').classList.contains('is-error')")
        page.fill("#ai-base-url", "http://example.org/v1")
        page.click("#ai-save-btn")
        wait_status(page, "Use https://")
        assert page.is_visible("#ai-connection")

    def test_remove_key(self, make_page, fake):
        connected(fake)
        page = make_page()
        page.wait_for_selector("#ai-hint:has-text('Connected to fake-pro')")
        page.click("#ai-connection-btn")
        page.click("#ai-remove-key-btn")
        wait_status(page, "The key was removed.")
        assert not page.is_visible("#ai-key-state")
        assert ai_proxy.load_config()["key"] == ""


class TestChat:
    def test_question_and_streamed_answer_as_plain_text(self, make_page, fake):
        connected(fake)
        page = make_page()
        page.wait_for_selector("#ai-hint:has-text('Connected to fake-pro')")
        ask(page, "Hello <b>bold</b> & more")
        wait_answer_done(page)
        assert messages(page) == [["user", "Hello <b>bold</b> & more"],
                                  ["assistant", ANSWER_PREFIX + "Hello <b>bold</b> & more"]]
        assert page.locator("#ai-chat b").count() == 0                    # never HTML
        assert not page.is_visible("#ai-hint")
        sent = fake.requests[-1]["body"]["messages"]
        assert sent[0]["role"] == "system" and "EngiPad" in sent[0]["content"]
        assert sent[1:] == [{"role": "user", "content": "Hello <b>bold</b> & more"}]
        assert page.input_value("#ai-input") == ""

    def test_shift_enter_is_a_new_line_and_the_conversation_goes_along(self, make_page, fake):
        connected(fake)
        page = make_page()
        page.wait_for_selector("#ai-hint:has-text('Connected')")
        ask(page, "first")
        wait_answer_done(page)
        page.fill("#ai-input", "line one")
        page.press("#ai-input", "Shift+Enter")
        page.keyboard.type("line two")
        assert page.input_value("#ai-input") == "line one\nline two"
        page.click("#ai-send-btn")
        wait_answer_done(page, 2)
        sent = [m["content"] for m in fake.requests[-1]["body"]["messages"][1:]]
        assert sent == ["first", ANSWER_PREFIX + "first", "line one\nline two"]

    def test_stop(self, make_page, fake):
        connected(fake)
        fake.closed_early.clear()
        page = make_page()
        page.wait_for_selector("#ai-hint:has-text('Connected')")
        ask(page, "slow please")
        page.wait_for_function("document.querySelector('#ai-chat .ai-msg-assistant').textContent.includes('and')")
        assert page.inner_text("#ai-send-btn") == "Stop"
        page.click("#ai-send-btn")
        page.wait_for_selector("#ai-chat .ai-msg-note")
        assert page.inner_text("#ai-send-btn") == "Send"
        assert messages(page)[-1] == ["note", "Stopped."]
        assert fake.closed_early.wait(5)                                 # the provider is let go too
        partial = messages(page)[1][1]
        assert partial.startswith(ANSWER_PREFIX + "slow please") and len(partial) < 1000

    def test_provider_error_is_shown_and_nothing_is_kept_of_it(self, make_page, fake):
        connected(fake)
        page = make_page()
        page.wait_for_selector("#ai-hint:has-text('Connected')")
        ask(page, "quota")
        page.wait_for_selector("#ai-chat .ai-msg-error")
        assert "429" in page.inner_text("#ai-chat .ai-msg-error")
        assert [kind for kind, _ in messages(page)] == ["user", "error"]
        assert page.is_enabled("#ai-send-btn") and page.inner_text("#ai-send-btn") == "Send"

    def test_conversation_survives_calculate_and_clear_empties_it(self, make_page, fake):
        connected(fake)
        page = make_page(EDITOR_OPEN)
        page.wait_for_selector("#ai-hint:has-text('Connected')")
        ask(page, "keep me")
        wait_answer_done(page)
        page.fill("#code-textarea", "a = 2")
        page.click('[data-icon="calc"]')                                 # the server reloads the page
        page.wait_for_selector(".output-container .formula-block")
        page.wait_for_selector("#ai-chat .ai-msg-assistant")
        assert messages(page) == [["user", "keep me"], ["assistant", ANSWER_PREFIX + "keep me"]]
        page.click("#ai-clear-btn")
        assert messages(page) == [] and page.is_visible("#ai-hint")
        assert page.evaluate("sessionStorage.getItem('engipad_ai_chat')") is None
        page.reload(wait_until="domcontentloaded")
        page.wait_for_selector("#ai-hint:has-text('Connected')")
        assert messages(page) == []

    def test_a_new_tab_starts_without_the_conversation(self, make_page, fake):
        connected(fake)
        page = make_page()
        page.wait_for_selector("#ai-hint:has-text('Connected')")
        ask(page, "only here")
        wait_answer_done(page)
        other = page.context.new_page()
        other.goto(page.url, wait_until="domcontentloaded")
        other.wait_for_selector("#ai-hint:has-text('Connected')")
        assert other.locator("#ai-chat .ai-msg").count() == 0
        other.close()


class TestKeysStayInTheChat:
    def test_editor_keys_do_not_act_on_the_calculation(self, make_page, fake):
        connected(fake)
        page = make_page(EDITOR_OPEN)
        page.wait_for_selector("#ai-hint:has-text('Connected')")
        page.fill("#code-textarea", "a = 2")
        page.click("#ai-input")
        page.keyboard.type("x")
        page.keyboard.press("Control+z")
        page.keyboard.press("Control+Enter")
        page.wait_for_timeout(300)
        assert page.input_value("#code-textarea") == "a = 2"
        assert page.locator(".output-container .formula-block").count() == 0   # nothing calculated

    def test_document_view_stays_closed_while_typing_in_the_chat(self, make_page, fake):
        connected(fake)
        page = make_page()                                               # editor folded away
        page.wait_for_selector("#ai-hint:has-text('Connected')")
        page.click("#ai-input")
        page.keyboard.type("hello")
        page.keyboard.press("ArrowUp")
        assert page.locator(".dv-field").count() == 0
        assert page.input_value("#ai-input") == "hello"


class TestOutsideTheDesktop:
    def test_server_asks_for_the_own_key(self, make_page, server_url):
        # step 6b: web and server talk to the provider with the user's own key
        page = make_page(url=server_url)
        page.wait_for_selector("#ai-connection", state="visible")
        assert not page.is_visible("#ai-unavailable")
        assert page.is_visible("#ai-remember-row")
        assert page.is_disabled("#ai-input") and "Not connected yet" in page.inner_text("#ai-hint")


def test_no_foreign_hosts(make_page, fake, local_url):
    # the browser only talks to EngiPad; the provider is reached by app.py
    connected(fake)
    page = make_page()
    hosts = []
    page.on("request", lambda r: hosts.append(r.url))
    page.wait_for_selector("#ai-hint:has-text('Connected')")
    ask(page, "hi")
    wait_answer_done(page)
    assert hosts and all(url.startswith(local_url) for url in hosts), hosts
