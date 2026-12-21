"""AI assistant, step 6, in the browser (Chromium):

6a  the Anthropic format on the desktop (app.py relays): conversation,
    tool calls and their answers in Anthropic's shape, streamed answer read;
6b  web and server version: the user's own key in this browser (this tab
    only unless "Remember the key"), requests straight to the provider,
    the workbook calculated by the server (ai/evaluate) -- never with the key;
6c  the profile as a file: saved without the key, opened into the form
    without saving it.

The provider is simulated (tests/ai_fake_provider.py) on another port, so
the browser's CORS rules apply as with a real provider.
"""
import json

import pytest

from test_ai_chat_browser import (  # noqa: F401 -- fixtures
    AI_ON, EDITOR_OPEN, ask, browser, config_dir, fake, local_url, make_page, server_url,
    wait_answer_done, wait_status)

import ai_proxy  # noqa: E402
from ai_fake_provider import ANSWER_PREFIX, KEY  # noqa: E402

READ = {"tools": [{"name": "read_workbook", "arguments": {}}]}
WRITE = {"tools": [{"name": "replace_lines", "arguments": {
    "sheet": "S1", "first": 1, "last": 0, "text": "a_ai = 2'kN"}}]}


def sheet_code(page):
    return "\n".join(s["code"] for s in page.evaluate("EngiPadEditor.aiSheets()"))


@pytest.fixture(autouse=True)
def clean_fake(fake):
    fake.requests.clear()
    fake.script = []
    fake.cors = True
    fake.overloaded = 0
    yield
    fake.script = []
    fake.cors = True


# ------------------------------------------------------------ 6a: desktop

class TestAnthropicOnTheDesktop:
    def test_chat_with_tools(self, make_page, fake):
        ai_proxy.save_config({"format": "anthropic", "base_url": fake.base_url, "model": "fake-pro"}, KEY)
        fake.script = [READ, WRITE, {"text": "Fertig."}]
        page = make_page(EDITOR_OPEN)
        page.wait_for_selector("#ai-hint:has-text('Connected')")
        ask(page, "Schreib a_ai")
        wait_answer_done(page)
        assert page.inner_text("#ai-chat .ai-msg-assistant") == "Fertig."
        assert "a_ai = 2'kN" in sheet_code(page)
        assert "Sheet S1" in page.inner_text("#ai-chat .ai-msg-report")
        bodies = [r["body"] for r in fake.requests if r["path"] == "/v1/messages"]
        assert len(bodies) == 3
        last = bodies[-1]
        assert last["max_tokens"] == ai_proxy.ANTHROPIC_MAX_TOKENS and last["stream"] is True
        assert last["system"].startswith("# EngiPad") and all(m["role"] in ("user", "assistant") for m in last["messages"])
        kinds = [[b["type"] for b in m["content"]] for m in last["messages"]]
        assert kinds == [["text"], ["tool_use"], ["tool_result"], ["tool_use"], ["tool_result"]]
        use, result = last["messages"][3]["content"][0], last["messages"][4]["content"][0]
        assert use["name"] == "replace_lines" and use["input"]["text"] == "a_ai = 2'kN"
        assert result["tool_use_id"] == use["id"] and "a_{\\text{ai}} = 2" in result["content"]
        assert {t["name"] for t in last["tools"]} == {"read_workbook", "replace_lines", "create_sheet"}
        assert all("input_schema" in t for t in last["tools"])

    def test_format_in_the_form(self, make_page, fake):
        ai_proxy.save_config({"format": "anthropic", "base_url": fake.base_url, "model": "fake-pro"}, KEY)
        page = make_page()
        page.click("#ai-connection-btn")
        assert page.input_value("#ai-format") == "anthropic"
        assert page.get_attribute("#ai-base-url", "placeholder") == "https://api.anthropic.com/v1/"
        assert not page.is_visible("#ai-remember-row")           # the desktop keeps the key itself
        page.click("#ai-test-btn")
        wait_status(page, "The connection works. Answer: OK")


# ------------------------------------------------------- 6b: web and server

def set_up(page, fake, fmt="openai", key=KEY, remember=False):
    if not page.is_visible("#ai-connection"):
        page.click("#ai-connection-btn")
    page.select_option("#ai-format", fmt)
    page.fill("#ai-base-url", fake.base_url)
    page.fill("#ai-key", key)
    page.fill("#ai-model", "fake-pro")
    if remember:
        page.check("#ai-remember")
    page.click("#ai-save-btn")
    wait_status(page, "Saved.")


def open_form(page):
    if not page.is_visible("#ai-connection"):
        page.click("#ai-connection-btn")


def stored(page):
    return page.evaluate("""() => ({
        profile: localStorage.getItem('engipad_ai_profile'),
        tab: sessionStorage.getItem('engipad_ai_key'),
        kept: localStorage.getItem('engipad_ai_key')})""")


class TestDirect:
    def test_the_key_stays_in_this_tab(self, make_page, fake, server_url):
        page = make_page(url=server_url)
        page.wait_for_selector("#ai-connection", state="visible")      # nothing set up yet
        assert page.is_visible("#ai-remember-row") and not page.is_checked("#ai-remember")
        set_up(page, fake)
        s = stored(page)
        assert KEY not in s["profile"] and json.loads(s["tab"]) == {"base_url": fake.base_url, "key": KEY}
        assert s["kept"] is None
        assert "kept in this tab only" in page.inner_text("#ai-path")
        page.reload()
        page.wait_for_selector("#ai-hint:has-text('Connected')")
        assert stored(page)["tab"]                                     # a reload keeps it
        other = page.context.new_page()                                # another tab
        other.goto(server_url)
        other.wait_for_selector("#ai-hint:has-text('Connected')")       # same profile ...
        other.click("#ai-connection-btn")
        assert not other.is_visible("#ai-key-state")                  # ... but no key there
        other.close()

    def test_remembered_key_is_in_every_tab(self, make_page, fake, server_url):
        page = make_page(url=server_url)
        set_up(page, fake, remember=True)
        assert json.loads(stored(page)["kept"])["key"] == KEY
        assert "kept in this browser" in page.inner_text("#ai-path")
        other = page.context.new_page()
        other.goto(server_url)
        other.wait_for_selector("#ai-hint:has-text('Connected')")
        other.click("#ai-connection-btn")
        assert other.is_visible("#ai-key-state")
        other.uncheck("#ai-remember")
        other.click("#ai-save-btn")
        wait_status(other, "Saved.")
        assert stored(other)["kept"] is None                           # forgotten again
        other.close()

    def test_a_new_address_drops_the_key(self, make_page, fake, server_url):
        page = make_page(url=server_url)
        set_up(page, fake, remember=True)
        open_form(page)
        page.fill("#ai-base-url", fake.base_url.replace("/v1/", "/other/"))
        page.click("#ai-save-btn")
        wait_status(page, "Saved.")
        assert stored(page)["tab"] is None and stored(page)["kept"] is None
        assert not page.is_visible("#ai-key-state")

    def test_address_rule_and_remove_key(self, make_page, fake, server_url):
        page = make_page(url=server_url)
        page.wait_for_selector("#ai-connection", state="visible")
        page.fill("#ai-base-url", "http://example.org/v1/")
        page.fill("#ai-model", "m")
        page.click("#ai-save-btn")
        wait_status(page, "Use https://")
        set_up(page, fake)
        open_form(page)
        page.click("#ai-remove-key-btn")
        wait_status(page, "The key was removed.")
        assert stored(page)["tab"] is None

    def test_models_test_and_chat_go_straight_to_the_provider(self, make_page, fake, server_url):
        page = make_page(EDITOR_OPEN, url=server_url)
        urls, server_bodies = [], []
        page.on("request", lambda r: urls.append(r.url))
        page.on("request", lambda r: server_bodies.append((r.post_data or "") + json.dumps(r.headers))
                if r.url.startswith(server_url) else None)
        set_up(page, fake)
        open_form(page)
        page.click("#ai-models-btn")
        wait_status(page, "2 models found.")
        page.click("#ai-test-btn")
        wait_status(page, "The connection works. Answer: OK")
        fake.script = [WRITE, {"text": "Erledigt."}]
        ask(page, "Schreib a_ai")
        wait_answer_done(page)
        assert page.inner_text("#ai-chat .ai-msg-assistant") == "Erledigt."
        assert "a_ai = 2'kN" in sheet_code(page)
        # the provider got the key, with the page as origin; the server only calculated
        chats = [r for r in fake.requests if r["path"] == "/v1/chat/completions"]
        assert chats[-1]["headers"]["Authorization"] == "Bearer " + KEY
        assert chats[-1]["headers"]["Origin"] == server_url.rstrip("/")
        assert "Referer" not in chats[-1]["headers"] and "Cookie" not in chats[-1]["headers"]
        assert chats[-1]["body"]["model"] == "fake-pro" and chats[-1]["body"]["stream"] is True
        assert any(u == server_url + "ai/evaluate" for u in urls)
        assert all(u.startswith(server_url) or u.startswith(fake.base_url) for u in urls), urls
        assert not any(KEY in body for body in server_bodies)            # never to EngiPad's server

    def test_anthropic_straight_from_the_browser(self, make_page, fake, server_url):
        page = make_page(url=server_url)
        set_up(page, fake, fmt="anthropic")
        ask(page, "hallo")
        wait_answer_done(page)
        assert page.inner_text("#ai-chat .ai-msg-assistant") == ANSWER_PREFIX + "hallo"
        sent = [r for r in fake.requests if r["path"] == "/v1/messages"][-1]
        assert sent["headers"]["X-Api-Key"] == KEY and "Authorization" not in sent["headers"]
        assert sent["headers"]["Anthropic-Dangerous-Direct-Browser-Access"] == "true"
        assert sent["body"]["max_tokens"] == 8192 and sent["body"]["system"].startswith("# EngiPad")

    def test_overloaded_is_tried_again(self, make_page, fake, server_url):
        page = make_page(url=server_url)
        set_up(page, fake, fmt="anthropic")
        fake.overloaded = 1                       # one 529, then the answer (after 3 s)
        ask(page, "nochmal")
        page.wait_for_function("document.querySelectorAll('#ai-chat .ai-msg-assistant').length >= 1"
                               " && !document.querySelector('#ai-chat .is-streaming')", timeout=15000)
        assert page.inner_text("#ai-chat .ai-msg-assistant") == ANSWER_PREFIX + "nochmal"

    def test_a_provider_that_refuses_web_pages(self, make_page, fake, server_url):
        page = make_page(url=server_url)
        set_up(page, fake)
        open_form(page)
        fake.cors = False
        page.click("#ai-test-btn")
        wait_status(page, "does not allow requests straight from a web page (CORS)")
        assert page.get_attribute("#ai-connection-status", "class").endswith("is-error")

    def test_wrong_key_shows_the_providers_message(self, make_page, fake, server_url):
        page = make_page(url=server_url)
        set_up(page, fake, key="sk-wrong-1234567890")
        open_form(page)
        page.click("#ai-test-btn")
        wait_status(page, "The provider answered 401. Check the key.")


# ------------------------------------------------------- 6c: profile file

class TestProfileFile:
    @pytest.mark.parametrize("where", ["desktop", "server"])
    def test_saved_without_the_key_and_opened_without_saving(self, make_page, fake, local_url, server_url,
                                                             tmp_path, where):
        if where == "desktop":
            ai_proxy.save_config({"format": "anthropic", "base_url": fake.base_url, "model": "fake-pro"}, KEY)
            page = make_page()
            page.click("#ai-connection-btn")
        else:
            page = make_page(url=server_url)
            set_up(page, fake, fmt="anthropic", remember=True)
            open_form(page)
        with page.expect_download() as info:
            page.click("#ai-profile-save-btn")
        assert info.value.suggested_filename == "engipad-ai-profile.json"
        text = open(info.value.path(), encoding="utf-8").read()
        assert json.loads(text) == {"engipad_ai_profile": 1, "format": "anthropic",
                                    "base_url": fake.base_url, "model": "fake-pro"}
        assert KEY not in text
        other = tmp_path / "other.json"
        other.write_text(json.dumps({"engipad_ai_profile": 1, "format": "openai",
                                     "base_url": "https://provider.example/v1/", "model": "m-2"}), encoding="utf-8")
        page.set_input_files("#ai-profile-file", str(other))
        wait_status(page, "Profile opened, not saved yet. Address: https://provider.example/v1/")
        assert "enter the key for it" in page.inner_text("#ai-connection-status")
        assert page.input_value("#ai-format") == "openai" and page.input_value("#ai-model") == "m-2"
        # nothing changed until Save
        if where == "desktop":
            assert ai_proxy.load_config()["profile"]["base_url"] == fake.base_url
            assert ai_proxy.load_config()["key"] == KEY
        else:
            assert json.loads(stored(page)["profile"])["base_url"] == fake.base_url
            assert json.loads(stored(page)["kept"])["key"] == KEY

    @pytest.mark.parametrize("content, words", [
        ("not json", "This is not an EngiPad AI profile."),
        ('{"format": "openai"}', "This is not an EngiPad AI profile."),
        ('{"engipad_ai_profile": 1, "format": "x", "base_url": "https://a.example/"}', "Unknown format"),
        ('{"engipad_ai_profile": 1, "base_url": "http://evil.example/v1/"}', "Use https://"),
    ])
    def test_bad_files(self, make_page, server_url, tmp_path, content, words):
        page = make_page(url=server_url)
        page.wait_for_selector("#ai-connection", state="visible")
        path = tmp_path / "p.json"
        path.write_text(content, encoding="utf-8")
        page.set_input_files("#ai-profile-file", str(path))
        wait_status(page, words)
        assert page.input_value("#ai-base-url") == ""
