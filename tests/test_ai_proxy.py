"""AI assistant, step 2, desktop side (ai_proxy.py, app.py routes /ai/...):
the profile file, the address rule, the local-only routes and the relay to
the provider. The provider is simulated (tests/ai_fake_provider.py); no
real AI is reachable from the tests.
"""
import json
import os
import stat
import sys

import pytest

import ai_proxy
import app as app_module
from ai_fake_provider import ANSWER_PREFIX, KEY, FakeProvider


@pytest.fixture
def config_dir(tmp_path, monkeypatch):
    folder = tmp_path / "cfg"
    monkeypatch.setenv("ENGIPAD_CONFIG_DIR", str(folder))
    return folder


@pytest.fixture(scope="module")
def fake():
    provider = FakeProvider()
    yield provider
    provider.close()


@pytest.fixture
def local_client(config_dir):
    app_module.app.config["ENGIPAD_LOCAL"] = True
    try:
        yield app_module.app.test_client()
    finally:
        app_module.app.config["ENGIPAD_LOCAL"] = False


def token_headers():
    return {"X-EngiPad-Token": app_module.app.config["SHUTDOWN_TOKEN"]}


def profile(fake, model="fake-pro"):
    return {"format": "openai", "base_url": fake.base_url, "model": model}


# ------------------------------------------------------------------ file

class TestWhereTheFileLives:
    def test_override_for_tests(self, config_dir):
        assert ai_proxy.config_path() == os.path.join(str(config_dir), "ai.json")

    def test_windows(self, monkeypatch):
        monkeypatch.delenv("ENGIPAD_CONFIG_DIR", raising=False)
        monkeypatch.setattr(sys, "platform", "win32")
        monkeypatch.setenv("APPDATA", r"C:\Users\anna\AppData\Roaming")
        assert ai_proxy.config_dir() == os.path.join(r"C:\Users\anna\AppData\Roaming", "EngiPad")

    def test_linux_follows_xdg(self, monkeypatch, tmp_path):
        monkeypatch.delenv("ENGIPAD_CONFIG_DIR", raising=False)
        monkeypatch.setattr(sys, "platform", "linux")
        monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
        assert ai_proxy.config_dir() == os.path.join(str(tmp_path), "engipad")
        monkeypatch.delenv("XDG_CONFIG_HOME")
        assert ai_proxy.config_dir() == os.path.join(os.path.expanduser("~"), ".config", "engipad")

    def test_macos(self, monkeypatch):
        monkeypatch.delenv("ENGIPAD_CONFIG_DIR", raising=False)
        monkeypatch.setattr(sys, "platform", "darwin")
        assert ai_proxy.config_dir().endswith(os.path.join("Library", "Application Support", "EngiPad"))


class TestProfileFile:
    def test_missing_or_broken_file_gives_an_empty_profile(self, config_dir):
        assert ai_proxy.load_config() == {"profile": ai_proxy.empty_profile(), "key": ""}
        config_dir.mkdir()
        (config_dir / "ai.json").write_text("{ not json", encoding="utf-8")
        assert ai_proxy.load_config()["profile"]["base_url"] == ""
        (config_dir / "ai.json").write_text('["a list"]', encoding="utf-8")
        assert ai_proxy.load_config()["key"] == ""

    def test_saves_profile_and_key(self, config_dir):
        ai_proxy.save_config({"base_url": "https://example.org/v1", "model": "m-1"}, KEY)
        data = json.loads((config_dir / "ai.json").read_text(encoding="utf-8"))
        assert data == {"version": 1, "key": KEY, "profile": {
            "format": "openai", "base_url": "https://example.org/v1/", "model": "m-1"}}
        assert [p.name for p in config_dir.iterdir()] == ["ai.json"]      # no temporary file left

    @pytest.mark.skipif(os.name == "nt", reason="file modes are POSIX")
    def test_only_the_owner_may_read_it(self, config_dir):
        ai_proxy.save_config({"base_url": "https://example.org/v1/"}, KEY)
        assert stat.S_IMODE((config_dir / "ai.json").stat().st_mode) == 0o600

    def test_empty_key_keeps_the_saved_key(self, config_dir):
        ai_proxy.save_config({"base_url": "https://example.org/v1/", "model": "a"}, KEY)
        ai_proxy.save_config({"base_url": "https://example.org/v1/", "model": "b"}, "")
        assert ai_proxy.load_config()["key"] == KEY

    def test_a_new_address_drops_the_key(self, config_dir):
        # a key belongs to its address: never send it somewhere else unasked
        ai_proxy.save_config({"base_url": "https://example.org/v1/"}, KEY)
        ai_proxy.save_config({"base_url": "https://other.example.org/v1/"}, "")
        assert ai_proxy.load_config()["key"] == ""

    def test_remove_key(self, config_dir):
        ai_proxy.save_config({"base_url": "https://example.org/v1/"}, KEY)
        ai_proxy.save_config({"base_url": "https://example.org/v1/"}, "", remove_key=True)
        assert ai_proxy.load_config()["key"] == ""

    def test_view_for_the_browser_never_holds_the_key(self, config_dir):
        config = ai_proxy.save_config({"base_url": "https://example.org/v1/", "model": "m"}, KEY)
        view = ai_proxy.public_view(config)
        assert KEY not in json.dumps(view)
        assert view["has_key"] and view["key_hint"] == "\u2026" + KEY[-4:]
        assert view["path"] == ai_proxy.config_path()

    def test_short_keys_get_no_hint(self):
        assert ai_proxy.key_hint("abc123") == ""


# ---------------------------------------------------------------- checks

class TestAddressRule:
    @pytest.mark.parametrize("url, expected", [
        ("https://generativelanguage.googleapis.com/v1beta/openai/",
         "https://generativelanguage.googleapis.com/v1beta/openai/"),
        ("https://api.example.org/v1", "https://api.example.org/v1/"),
        ("  http://localhost:11434/v1 ", "http://localhost:11434/v1/"),
        ("http://127.0.0.1:1234/v1/", "http://127.0.0.1:1234/v1/"),
        ("http://[::1]:8080/v1", "http://[::1]:8080/v1/"),
    ])
    def test_accepted(self, url, expected):
        assert ai_proxy.check_base_url(url) == expected

    @pytest.mark.parametrize("url, words", [
        ("", "Enter the address"),
        ("http://192.168.1.20:11434/v1", "Use https://"),
        ("http://example.org/v1", "Use https://"),
        ("ftp://example.org/", "must start with https://"),
        ("example.org/v1", "must start with https://"),
        ("https://user:pw@example.org/v1", "user name or password"),
        ("https://example.org/v1?key=x", "? or #"),
        ("https://exa mple.org/", "not valid"),
        ("https://example.org:99999/", "not valid"),
    ])
    def test_refused(self, url, words):
        with pytest.raises(ai_proxy.AIConfigError, match=words.replace("?", r"\?")):
            ai_proxy.check_base_url(url)

    def test_model_and_key(self):
        assert ai_proxy.check_model(" gemini-x ") == "gemini-x"
        assert ai_proxy.check_model("", need=False) == ""
        for bad in ("", "two words", "a\nb"):
            with pytest.raises(ai_proxy.AIConfigError):
                ai_proxy.check_model(bad)
        with pytest.raises(ai_proxy.AIConfigError):
            ai_proxy.check_key("sk with space")

    def test_messages(self):
        ok = [{"role": "system", "content": "s"}, {"role": "user", "content": "u", "extra": 1}]
        assert ai_proxy.check_messages(ok) == [{"role": "system", "content": "s"},
                                               {"role": "user", "content": "u"}]
        for bad in ([], "text", [{"role": "tool", "content": "x"}], [{"role": "user", "content": 3}],
                    [{"role": "user", "content": "x"}] * (ai_proxy.MAX_MESSAGES + 1),
                    [{"role": "user", "content": "x" * (ai_proxy.MAX_CHARS + 1)}]):
            with pytest.raises(ai_proxy.AIConfigError):
                ai_proxy.check_messages(bad)

    def test_saved_key_only_goes_to_the_saved_address(self, config_dir):
        ai_proxy.save_config({"base_url": "https://example.org/v1/", "model": "m"}, KEY)
        assert ai_proxy.connection({"base_url": "https://example.org/v1", "model": "m"})["key"] == KEY
        assert ai_proxy.connection({"base_url": "https://evil.example/v1", "model": "m"})["key"] == ""
        assert ai_proxy.connection({"base_url": "https://evil.example/v1", "model": "m"}, "typed-key-123")["key"] \
            == "typed-key-123"


# ---------------------------------------------------------------- routes

ROUTES = [("get", "/ai/config"), ("post", "/ai/config"), ("post", "/ai/models"),
          ("post", "/ai/test"), ("post", "/ai/chat"), ("post", "/ai/evaluate")]


class TestOnlyLocal:
    @pytest.mark.parametrize("method, path", ROUTES[:-1])
    def test_not_there_on_a_server(self, config_dir, method, path):
        client = app_module.app.test_client()                   # ENGIPAD_LOCAL False
        assert getattr(client, method)(path, headers=token_headers(), json={}).status_code == 404

    def test_on_a_server_only_calculating_is_there(self, config_dir):
        # step 6b: the browser talks to the provider itself; the server only
        # calculates the workbook for the AI, like Calculate -- no token, no key
        client = app_module.app.test_client()
        response = client.post("/ai/evaluate", json={"sheets": [{"name": "S1", "code": "a = 2'kN"}]})
        assert response.status_code == 200 and "a = 2\\,\\mathrm{kN}" in response.get_json()["text"]
        assert client.post("/ai/evaluate", json={}).status_code == 400
        too_many = [{"name": f"S{i}", "code": ""} for i in range(101)]
        assert client.post("/ai/evaluate", json={"sheets": too_many}).status_code == 400

    @pytest.mark.parametrize("method, path", ROUTES)
    def test_needs_the_token(self, local_client, method, path):
        assert getattr(local_client, method)(path, json={}).status_code == 403
        assert getattr(local_client, method)(path, json={}, headers={"X-EngiPad-Token": "wrong"}).status_code == 403

    @pytest.mark.parametrize("method, path", ROUTES)
    def test_needs_a_local_host_name_and_address(self, local_client, method, path):
        headers = dict(token_headers(), Host="evil.example")
        assert getattr(local_client, method)(path, json={}, headers=headers).status_code == 403
        assert getattr(local_client, method)(path, json={}, headers=token_headers(),
                                             environ_base={"REMOTE_ADDR": "10.1.2.3"}).status_code == 403

    def test_the_quit_token_header_still_works_for_quit_only(self, local_client):
        # /shutdown keeps its own header; the AI routes do not accept it
        headers = {"X-Shutdown-Token": app_module.app.config["SHUTDOWN_TOKEN"]}
        assert local_client.get("/ai/config", headers=headers).status_code == 403


class TestConfigRoute:
    def test_empty_at_first_then_saved_without_the_key(self, local_client, fake):
        view = local_client.get("/ai/config", headers=token_headers()).get_json()
        assert view["profile"] == ai_proxy.empty_profile() and not view["has_key"]
        response = local_client.post("/ai/config", headers=token_headers(),
                                     json={"profile": profile(fake), "key": KEY})
        assert response.status_code == 200 and KEY not in response.get_data(as_text=True)
        assert response.get_json()["has_key"] and response.headers["Cache-Control"] == "no-store"
        again = local_client.get("/ai/config", headers=token_headers())
        assert KEY not in again.get_data(as_text=True)
        assert again.get_json()["profile"]["model"] == "fake-pro"

    def test_wrong_input_is_a_readable_400(self, local_client):
        response = local_client.post("/ai/config", headers=token_headers(),
                                     json={"profile": {"base_url": "http://example.org/v1"}})
        assert response.status_code == 400 and "Use https://" in response.get_json()["error"]
        assert local_client.post("/ai/config", headers=token_headers(), data="x").status_code == 400

    def test_the_page_never_contains_the_key(self, local_client, fake):
        ai_proxy.save_config(profile(fake), KEY)
        page = local_client.get("/").get_data(as_text=True)
        assert KEY not in page
        assert 'data-transport="proxy"' in page
        assert f'data-token="{app_module.app.config["SHUTDOWN_TOKEN"]}"' in page


class TestRelay:
    def test_models_with_the_key_names_without_prefix(self, local_client, fake):
        fake.requests.clear()
        response = local_client.post("/ai/models", headers=token_headers(),
                                     json={"profile": profile(fake, ""), "key": KEY})
        assert response.get_json() == {"models": ["fake-mini", "fake-pro"]}
        assert fake.requests[-1]["headers"]["Authorization"] == "Bearer " + KEY

    def test_wrong_key_shows_the_providers_message(self, local_client, fake):
        response = local_client.post("/ai/models", headers=token_headers(),
                                     json={"profile": profile(fake), "key": "sk-wrong-000000000"})
        assert response.status_code == 502
        assert "answered 401" in response.get_json()["error"] and "API key not valid" in response.get_json()["error"]

    def test_saved_key_is_not_sent_to_another_address(self, local_client, fake):
        ai_proxy.save_config({"base_url": "https://example.org/v1/", "model": "m"}, KEY)
        fake.requests.clear()
        local_client.post("/ai/models", headers=token_headers(), json={"profile": profile(fake)})
        assert "Authorization" not in fake.requests[-1]["headers"]

    def test_test_connection(self, local_client, fake):
        ai_proxy.save_config(profile(fake), KEY)
        response = local_client.post("/ai/test", headers=token_headers(), json={"profile": profile(fake)})
        assert response.get_json() == {"answer": "OK"}
        assert fake.requests[-1]["body"]["stream"] is False and fake.requests[-1]["body"]["model"] == "fake-pro"

    def test_chat_needs_a_connection_first(self, local_client):
        response = local_client.post("/ai/chat", headers=token_headers(),
                                     json={"messages": [{"role": "user", "content": "hi"}]})
        assert response.status_code == 400 and "Set up the connection" in response.get_json()["error"]

    def test_chat_is_streamed_through_unchanged(self, local_client, fake):
        ai_proxy.save_config(profile(fake), KEY)
        messages = [{"role": "system", "content": "be brief"}, {"role": "user", "content": "hello there"}]
        response = local_client.post("/ai/chat", headers=token_headers(), json={"messages": messages})
        assert response.status_code == 200 and response.mimetype == "text/event-stream"
        body = response.get_data(as_text=True)
        assert body.rstrip().endswith("data: [DONE]")
        text = "".join(json.loads(line[6:])["choices"][0]["delta"]["content"]
                       for line in body.splitlines() if line.startswith("data: {"))
        assert text == ANSWER_PREFIX + "hello there"
        sent = fake.requests[-1]
        assert sent["path"] == "/v1/chat/completions"
        assert sent["body"] == {"model": "fake-pro", "stream": True, "messages": messages}
        assert sent["headers"]["Authorization"] == "Bearer " + KEY

    def test_quota_and_unreachable_provider(self, local_client, fake):
        ai_proxy.save_config(profile(fake), KEY)
        response = local_client.post("/ai/chat", headers=token_headers(),
                                     json={"messages": [{"role": "user", "content": "quota"}]})
        assert response.status_code == 502 and "429" in response.get_json()["error"]
        ai_proxy.save_config({"base_url": "http://127.0.0.1:9/v1/", "model": "m"}, KEY)
        response = local_client.post("/ai/chat", headers=token_headers(),
                                     json={"messages": [{"role": "user", "content": "hi"}]})
        assert response.status_code == 502 and "Cannot reach the provider" in response.get_json()["error"]

    def test_overloaded_once_is_tried_again(self, local_client, fake, monkeypatch):
        monkeypatch.setattr(ai_proxy, "RETRY_DELAYS_S", (0.01, 0.01))
        ai_proxy.save_config(profile(fake), KEY)
        fake.requests.clear()
        fake.overloaded = 1
        response = local_client.post("/ai/chat", headers=token_headers(),
                                     json={"messages": [{"role": "user", "content": "hi"}]})
        assert response.status_code == 200 and ANSWER_PREFIX + "hi" in "".join(
            json.loads(line[6:])["choices"][0]["delta"]["content"]
            for line in response.get_data(as_text=True).splitlines() if line.startswith("data: {"))
        assert len(fake.requests) == 2                         # the 503, then the answer

    def test_overloaded_three_times_is_explained(self, local_client, fake, monkeypatch):
        monkeypatch.setattr(ai_proxy, "RETRY_DELAYS_S", (0.01, 0.01))
        ai_proxy.save_config(profile(fake), KEY)
        fake.requests.clear()
        fake.overloaded = 4
        response = local_client.post("/ai/test", headers=token_headers(), json={"profile": profile(fake)})
        error = response.get_json()["error"]
        assert response.status_code == 502 and "answered 503" in error
        assert "overloaded" in error and "another model" in error and "high demand" in error
        assert len(fake.requests) == 3 and fake.overloaded == 1  # two more tries, not more

    def test_the_pauses_before_the_next_tries(self, config_dir, fake, monkeypatch):
        pauses = []
        monkeypatch.setattr(ai_proxy.time, "sleep", pauses.append)
        fake.overloaded = 2
        assert ai_proxy.list_models(ai_proxy.connection(profile(fake), KEY)) == ["fake-mini", "fake-pro"]
        assert pauses == [3.0, 10.0] == list(ai_proxy.RETRY_DELAYS_S)

    def test_quota_is_not_tried_again(self, local_client, fake, monkeypatch):
        monkeypatch.setattr(ai_proxy.time, "sleep", lambda s: pytest.fail("no pause for 429"))
        ai_proxy.save_config(profile(fake), KEY)
        fake.requests.clear()
        local_client.post("/ai/chat", headers=token_headers(),
                          json={"messages": [{"role": "user", "content": "quota"}]})
        assert len(fake.requests) == 1

    def test_stopping_closes_the_providers_connection(self, config_dir, fake):
        fake.closed_early.clear()
        conn = ai_proxy.connection(profile(fake), KEY)
        stream = ai_proxy.relay(ai_proxy.open_chat_stream(conn, [{"role": "user", "content": "slow please"}]))
        assert b"You" in next(stream)
        stream.close()                                         # what Flask does when the browser stops
        assert fake.closed_early.wait(5)


class TestNotOutsideTheDesktop:
    def test_server_and_web_pages_have_no_token(self):
        from web import engipad_web
        server = app_module.app.test_client().get("/").get_data(as_text=True)
        for page in (server, engipad_web.render_page(None)):
            assert 'data-transport="direct" data-token=""' in page

    def test_the_web_package_does_not_contain_the_relay(self):
        from tools.build_web import ENGINE_DIRS
        assert "." not in ENGINE_DIRS and "" not in ENGINE_DIRS
        assert not os.path.exists(os.path.join(os.path.dirname(ai_proxy.__file__), "core", "ai_proxy.py"))


# ------------------------------------------------------- step 3a: tools

TOOL_CALL = {"id": "call_1", "type": "function", "function": {"name": "read_workbook", "arguments": "{}"}}


class TestToolMessages:
    def test_assistant_with_tool_calls_and_tool_answers(self):
        messages = [{"role": "user", "content": "go"},
                    {"role": "assistant", "content": None, "tool_calls": [dict(TOOL_CALL, extra=1)]},
                    {"role": "tool", "tool_call_id": "call_1", "content": "Sheet ...", "name": "x"}]
        assert ai_proxy.check_messages(messages) == [
            {"role": "user", "content": "go"},
            {"role": "assistant", "content": None, "tool_calls": [TOOL_CALL]},
            {"role": "tool", "content": "Sheet ...", "tool_call_id": "call_1"}]

    def test_provider_additions_of_a_call_go_back_unchanged(self):
        # Gemini 3 refuses the next request without its thought_signature
        signed = dict(TOOL_CALL, extra_content={"google": {"thought_signature": "CvcQAdH=="}})
        cleaned = ai_proxy.check_messages([{"role": "assistant", "content": None, "tool_calls": [signed]}])
        assert cleaned[0]["tool_calls"] == [signed]
        for bad in ("text", {"google": {"thought_signature": "x" * 100_001}}):
            with pytest.raises(ai_proxy.AIConfigError):
                ai_proxy.check_messages([{"role": "assistant", "content": None,
                                          "tool_calls": [dict(TOOL_CALL, extra_content=bad)]}])

    @pytest.mark.parametrize("bad", [
        {"role": "tool", "content": "x"},                                            # no tool_call_id
        {"role": "assistant", "content": None},                                       # neither text nor calls
        {"role": "assistant", "content": "", "tool_calls": []},
        {"role": "assistant", "content": "", "tool_calls": [{"id": 1, "function": {"name": "a", "arguments": ""}}]},
        {"role": "assistant", "content": "", "tool_calls": [{"id": "a", "function": {"name": "a", "arguments": {}}}]},
    ])
    def test_refused(self, bad):
        with pytest.raises(ai_proxy.AIConfigError):
            ai_proxy.check_messages([bad])

    def test_tool_definitions(self):
        tools = [{"type": "function", "function": {"name": "read_workbook", "parameters": {}}}]
        assert ai_proxy.check_tools(tools) == tools and ai_proxy.check_tools(None) is None
        for bad in ("x", [{"type": "other"}], [{"type": "function", "function": {}}],
                    [{"type": "function", "function": {"name": "a", "description": "x" * 30000}}]):
            with pytest.raises(ai_proxy.AIConfigError):
                ai_proxy.check_tools(bad)

    def test_chat_passes_the_tools_on(self, local_client, fake):
        ai_proxy.save_config(profile(fake), KEY)
        tools = [{"type": "function", "function": {"name": "read_workbook", "parameters": {"type": "object"}}}]
        messages = [{"role": "user", "content": "hi"}, {"role": "assistant", "content": None, "tool_calls": [TOOL_CALL]},
                    {"role": "tool", "tool_call_id": "call_1", "content": "result"}]
        response = local_client.post("/ai/chat", headers=token_headers(), json={"messages": messages, "tools": tools})
        assert response.status_code == 200
        assert fake.requests[-1]["body"]["tools"] == tools
        assert fake.requests[-1]["body"]["messages"] == ai_proxy.check_messages(messages)
        response = local_client.post("/ai/chat", headers=token_headers(),
                                     json={"messages": messages[:1], "tools": "nonsense"})
        assert response.status_code == 400


class TestEvaluateRoute:
    def post(self, client, **data):
        return client.post("/ai/evaluate", headers=token_headers(), json=data)

    def test_the_workbook_as_the_ai_reads_it(self, local_client):
        response = self.post(local_client, sheets=[{"name": "A", "code": "a = 2'm"},
                                                   {"name": "B", "code": "b = A::a*2"}], shown="A")
        text = response.get_json()["text"]
        assert text.startswith('Sheet "A" (the sheet the user looks at), 1 line\n1 | a = 2\'m')
        assert "b = \\mathrm{A}{::}a \\cdot 2 = 4" in text
        only = self.post(local_client, sheets=[{"name": "A", "code": "a = 2"}, {"name": "B", "code": "b = 1"}],
                         only="B").get_json()["text"]
        assert 'Sheet "A"' not in only and 'Sheet "B"' in only

    def test_the_rounding_of_the_settings(self, local_client):
        sheets = [{"name": "A", "code": "a = 2/3"}]
        coarse = self.post(local_client, sheets=sheets, precision="10").get_json()["text"]
        fine = self.post(local_client, sheets=sheets, precision="0.0001").get_json()["text"]
        assert len(fine) > len(coarse)

    def test_time_limit(self, local_client, monkeypatch):
        monkeypatch.setattr(app_module, "run_with_timeout", lambda *a, **k: ("timeout", None))
        text = self.post(local_client, sheets=[{"name": "A", "code": "a = 1"}], timeout="3").get_json()["text"]
        assert text.startswith("The calculation took longer than 3 s")

    @pytest.mark.parametrize("sheets", [None, [], "x", [{"name": "1bad", "code": ""}],
                                        [{"name": "A", "code": 3}],
                                        [{"name": "A", "code": ""}, {"name": "A", "code": ""}],
                                        [{"name": "A", "code": "x" * 2_000_001}]])
    def test_bad_sheets(self, local_client, sheets):
        assert self.post(local_client, sheets=sheets).status_code == 400



# ------------------------------------------------- step 6a: Anthropic format

def anthropic(fake, model="fake-pro"):
    return {"format": "anthropic", "base_url": fake.base_url, "model": model}


ANTHROPIC_TURN = {
    "system": "You are the assistant.",
    "messages": [
        {"role": "user", "content": [{"type": "text", "text": "hi"}]},
        {"role": "assistant", "content": [{"type": "tool_use", "id": "toolu_1", "name": "read_workbook", "input": {}}]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "toolu_1", "content": "S1"}]},
    ],
    "tools": [{"name": "read_workbook", "description": "Read.", "input_schema": {"type": "object", "properties": {}}}],
}


class TestAnthropic:
    def test_profile_with_the_format_is_kept(self, config_dir, fake):
        ai_proxy.save_config(anthropic(fake), KEY)
        assert ai_proxy.load_config()["profile"]["format"] == "anthropic"
        assert ai_proxy.public_view(ai_proxy.load_config())["formats"] == ["openai", "anthropic"]

    def test_models_and_test_with_its_own_key_header(self, local_client, fake):
        fake.requests.clear()
        models = local_client.post("/ai/models", headers=token_headers(),
                                   json={"profile": anthropic(fake), "key": KEY}).get_json()
        assert models == {"models": ["fake-mini", "fake-pro"]}
        answer = local_client.post("/ai/test", headers=token_headers(),
                                   json={"profile": anthropic(fake), "key": KEY}).get_json()
        assert answer == {"answer": "OK"}
        for sent in fake.requests:
            assert sent["headers"]["X-Api-Key"] == KEY and sent["headers"]["Anthropic-Version"] == "2023-06-01"
            assert "Authorization" not in sent["headers"]          # the key never as Bearer here
        assert fake.requests[0]["path"] == "/v1/models"
        assert fake.requests[1]["path"] == "/v1/messages" and fake.requests[1]["body"]["max_tokens"] == 16

    def test_wrong_key_shows_anthropics_message(self, local_client, fake):
        response = local_client.post("/ai/test", headers=token_headers(),
                                     json={"profile": anthropic(fake), "key": "sk-wrong-1234567890"})
        error = response.get_json()["error"]
        assert response.status_code == 502 and "answered 401" in error and "invalid x-api-key" in error

    def test_chat_goes_to_messages_with_system_apart_and_max_tokens(self, local_client, fake):
        ai_proxy.save_config(anthropic(fake), KEY)
        fake.requests.clear()
        fake.script = [{"text": "Done."}]
        response = local_client.post("/ai/chat", headers=token_headers(), json=ANTHROPIC_TURN)
        text = response.get_data(as_text=True)
        assert response.status_code == 200 and "event: message_stop" in text and '"text_delta"' in text
        sent = fake.requests[-1]
        assert sent["path"] == "/v1/messages"
        assert sent["body"] == {"model": "fake-pro", "stream": True, "max_tokens": ai_proxy.ANTHROPIC_MAX_TOKENS,
                                **ANTHROPIC_TURN}

    @pytest.mark.parametrize("bad", [
        {"messages": [{"role": "system", "content": "x"}]},
        {"messages": [{"role": "user", "content": [{"type": "image"}]}]},
        {"messages": [{"role": "user", "content": 5}]},
        {"messages": []},
        {"messages": [{"role": "user", "content": "x"}], "tools": [{"name": "t"}]},
        {"messages": [{"role": "user", "content": "x"}], "system": ["not text"]},
    ])
    def test_refused_shapes(self, local_client, fake, bad):
        ai_proxy.save_config(anthropic(fake), KEY)
        response = local_client.post("/ai/chat", headers=token_headers(), json=bad)
        assert response.status_code == 400

    def test_overloaded_529_is_tried_again(self, local_client, fake, monkeypatch):
        monkeypatch.setattr(ai_proxy, "RETRY_DELAYS_S", (0.01, 0.01))
        fake.requests.clear()
        fake.overloaded = 1
        answer = local_client.post("/ai/test", headers=token_headers(),
                                   json={"profile": anthropic(fake), "key": KEY}).get_json()
        assert answer == {"answer": "OK"} and len(fake.requests) == 2
        fake.overloaded = 3
        error = local_client.post("/ai/test", headers=token_headers(),
                                  json={"profile": anthropic(fake), "key": KEY}).get_json()["error"]
        assert "answered 529" in error and "overloaded" in error and fake.overloaded == 0

    def test_openai_requests_are_unchanged(self, local_client, fake):
        # the OpenAI path (Gemini) sends exactly what it sent before step 6a
        ai_proxy.save_config(profile(fake), KEY)
        fake.requests.clear()
        turn = {"messages": [{"role": "system", "content": "S"}, {"role": "user", "content": "hi"}]}
        local_client.post("/ai/chat", headers=token_headers(), json=turn).get_data()
        sent = fake.requests[-1]
        assert sent["path"] == "/v1/chat/completions" and sent["headers"]["Authorization"] == "Bearer " + KEY
        assert sent["body"] == {"model": "fake-pro", "stream": True, "messages": turn["messages"]}
        assert "X-Api-Key" not in sent["headers"] and "Anthropic-Version" not in sent["headers"]
