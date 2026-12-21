"""AI assistant, desktop side (since 2.0): the connection profile and the
relay to the provider.

Only the local desktop version uses this (app.py, routes /ai/..., active
with ENGIPAD_LOCAL). It is deliberately NOT in core/: tools/build_web.py
packs core/ into the web version, and there is no server there.

One profile, kept in a file of the user (never in the program folder,
never in an EngiPad file, never sent back to the browser):
    Windows  %APPDATA%\\EngiPad\\ai.json
    macOS    ~/Library/Application Support/EngiPad/ai.json
    Linux    $XDG_CONFIG_HOME/engipad/ai.json  (default ~/.config/...)
    ENGIPAD_CONFIG_DIR overrides the folder (tests).
The file is written atomically; on Linux/macOS only its owner may read it.

The browser speaks the provider's format itself (static/ai_client.js
writes the conversation in it and reads the streamed answer); this module
only knows per format where the request goes and how the key travels,
adds address, model and key, checks shape and size, and passes request
and streamed answer through unchanged. Two formats (step 6a):
    openai     OpenAI-compatible chat completions (Google Gemini, OpenAI,
               Ollama, LM Studio, ...): POST <address>chat/completions,
               "Authorization: Bearer <key>"
    anthropic  Anthropic Messages API (Claude): POST <address>messages,
               "x-api-key: <key>", "anthropic-version"; max_tokens is
               required there (ANTHROPIC_MAX_TOKENS)
Standard library only (urllib): no new dependency.

Rules for the address: https://, or http:// on this computer only
(localhost, 127.0.0.1, ::1) -- otherwise the key would travel
unencrypted. The saved key is only ever sent to the SAVED address: trying
another address needs its key typed in again.
"""
import json
import os
import sys
import tempfile
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

FORMATS = ("openai", "anthropic")
ANTHROPIC_VERSION = "2023-06-01"
ANTHROPIC_MAX_TOKENS = 8192
CONFIG_NAME = "ai.json"
CONFIG_VERSION = 1
LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")

MAX_ADDRESS = 500
MAX_MODEL = 200
MAX_KEY = 500
MAX_MESSAGES = 200
MAX_CHARS = 400_000
ROLES = ("system", "user", "assistant", "tool")
ANTHROPIC_BLOCKS = ("text", "tool_use", "tool_result")
MAX_TOOLS = 20
MAX_TOOLS_CHARS = 20_000
MAX_EXTRA_CHARS = 100_000   # provider additions of a tool call (Gemini: thought_signature)

# Seconds without any data from the provider before giving up (models that
# "think" first can take a while before the first word).
TIMEOUT_S = 300
TEST_TIMEOUT_S = 60

# "Overloaded" (503; Anthropic: 529) is often over within seconds: two more
# tries, after 3 and after 10 s -- only before any answer has arrived (the
# request is repeated as a whole). Not for 429 (quota used up: waiting
# does not help).
RETRY_STATUS = (503, 529)
RETRY_DELAYS_S = (3.0, 10.0)


class AIConfigError(ValueError):
    """Wrong input in the profile (shown to the user as it is)."""


class AIUpstreamError(RuntimeError):
    """The provider could not be reached or refused the request."""


# ---------------------------------------------------------------- file

def config_dir() -> str:
    override = os.environ.get("ENGIPAD_CONFIG_DIR", "").strip()
    if override:
        return override
    if sys.platform.startswith("win"):
        base = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Roaming")
        return os.path.join(base, "EngiPad")
    if sys.platform == "darwin":
        return os.path.join(os.path.expanduser("~"), "Library", "Application Support", "EngiPad")
    base = os.environ.get("XDG_CONFIG_HOME", "").strip() or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "engipad")


def config_path() -> str:
    return os.path.join(config_dir(), CONFIG_NAME)


def empty_profile() -> dict:
    return {"format": "openai", "base_url": "", "model": ""}


def load_config() -> dict:
    """{"profile": {...}, "key": str}; a missing or unreadable file gives
    an empty profile (never an exception)."""
    try:
        with open(config_path(), encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return {"profile": empty_profile(), "key": ""}
    profile = empty_profile()
    raw = data.get("profile") if isinstance(data, dict) else None
    if isinstance(raw, dict):
        for name in profile:
            if isinstance(raw.get(name), str):
                profile[name] = raw[name]
    if profile["format"] not in FORMATS:
        profile["format"] = "openai"
    key = data.get("key") if isinstance(data, dict) else ""
    return {"profile": profile, "key": key if isinstance(key, str) else ""}


def _write_private(path: str, text: str) -> None:
    folder = os.path.dirname(path)
    os.makedirs(folder, exist_ok=True)
    handle, tmp = tempfile.mkstemp(prefix=".ai-", suffix=".tmp", dir=folder)
    try:
        if os.name != "nt":
            os.fchmod(handle, 0o600)
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            out.write(text)
            out.flush()
            os.fsync(out.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def save_config(profile, key=None, remove_key=False) -> dict:
    """Checks and stores the profile. key None/"" keeps the saved key
    (unless the address changes: a key belongs to its address);
    remove_key deletes it. Returns the new config."""
    clean = check_profile(profile, need_model=False)
    old = load_config()
    new_key = (key or "").strip()
    if new_key:
        check_key(new_key)
    elif remove_key or clean["base_url"] != old["profile"]["base_url"]:
        new_key = ""
    else:
        new_key = old["key"]
    config = {"profile": clean, "key": new_key}
    _write_private(config_path(), json.dumps(
        {"version": CONFIG_VERSION, "profile": clean, "key": new_key}, indent=2) + "\n")
    return config


def key_hint(key: str) -> str:
    """The last four characters (only for keys long enough to stay secret)."""
    return "\u2026" + key[-4:] if len(key) >= 12 else ""


def public_view(config: dict) -> dict:
    """What the browser may see: everything but the key."""
    return {
        "profile": dict(config["profile"]),
        "has_key": bool(config["key"]),
        "key_hint": key_hint(config["key"]),
        "path": config_path(),
        "formats": list(FORMATS),
    }


# ---------------------------------------------------------------- checks

def check_base_url(url) -> str:
    """Normalised address (ending with "/") or AIConfigError."""
    url = (url or "").strip() if isinstance(url, str) else ""
    if not url:
        raise AIConfigError("Enter the address of the provider.")
    if len(url) > MAX_ADDRESS or any(c.isspace() for c in url):
        raise AIConfigError("The address is not valid.")
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
        parts.port  # noqa: B018 -- raises ValueError for a bad port
    except ValueError:
        raise AIConfigError("The address is not valid.") from None
    if parts.scheme not in ("http", "https") or not host:
        raise AIConfigError("The address must start with https://.")
    if parts.username or parts.password:
        raise AIConfigError("The address must not contain a user name or password.")
    if parts.query or parts.fragment:
        raise AIConfigError("The address must not contain ? or #.")
    if parts.scheme == "http" and host not in LOCAL_HOSTS:
        raise AIConfigError("Use https:// (http:// only for a model on this computer, "
                            "e.g. http://localhost:11434/v1/).")
    return url if url.endswith("/") else url + "/"


def check_model(model, need=True) -> str:
    model = model.strip() if isinstance(model, str) else ""
    if not model:
        if need:
            raise AIConfigError("Choose a model.")
        return ""
    if len(model) > MAX_MODEL or any(c.isspace() or ord(c) < 32 for c in model):
        raise AIConfigError("The model name is not valid.")
    return model


def check_key(key) -> str:
    if not isinstance(key, str) or len(key) > MAX_KEY or any(c.isspace() or ord(c) < 32 for c in key):
        raise AIConfigError("The key is not valid (no spaces or line breaks).")
    return key


def check_profile(profile, need_model=True) -> dict:
    if not isinstance(profile, dict):
        raise AIConfigError("No connection settings.")
    fmt = profile.get("format", "openai")
    if fmt not in FORMATS:
        raise AIConfigError("Unknown format.")
    return {"format": fmt, "base_url": check_base_url(profile.get("base_url")),
            "model": check_model(profile.get("model"), need=need_model)}


def _clean_tool_calls(calls) -> list:
    """An assistant's tool calls (OpenAI format), only the known fields."""
    if not isinstance(calls, list) or not calls or len(calls) > MAX_TOOLS:
        raise AIConfigError("The conversation is not valid.")
    clean = []
    for call in calls:
        function = call.get("function") if isinstance(call, dict) else None
        if not isinstance(function, dict) or not isinstance(call.get("id"), str) \
                or not isinstance(function.get("name"), str) or not isinstance(function.get("arguments"), str):
            raise AIConfigError("The conversation is not valid.")
        entry = {"id": call["id"], "type": "function",
                 "function": {"name": function["name"], "arguments": function["arguments"]}}
        # what the provider attached to its call must go back unchanged
        # (Gemini 3: extra_content.google.thought_signature, else 400)
        extra = call.get("extra_content")
        if extra is not None:
            if not isinstance(extra, dict) or len(json.dumps(extra)) > MAX_EXTRA_CHARS:
                raise AIConfigError("The conversation is not valid.")
            entry["extra_content"] = extra
        clean.append(entry)
    return clean


def check_messages(messages) -> list:
    """The conversation, only the known fields: role and content; an
    assistant may carry tool_calls (then content may be empty), a "tool"
    message answers one of them (tool_call_id)."""
    if not isinstance(messages, list) or not messages:
        raise AIConfigError("No message.")
    if len(messages) > MAX_MESSAGES:
        raise AIConfigError("The conversation is too long. Clear it and start again.")
    clean, total = [], 0
    for message in messages:
        if not isinstance(message, dict) or message.get("role") not in ROLES:
            raise AIConfigError("The conversation is not valid.")
        role, content = message["role"], message.get("content")
        entry = {"role": role, "content": content}
        if role == "assistant" and message.get("tool_calls") is not None:
            entry["tool_calls"] = _clean_tool_calls(message["tool_calls"])
            if content is None:
                content = ""
        if role == "tool":
            if not isinstance(message.get("tool_call_id"), str):
                raise AIConfigError("The conversation is not valid.")
            entry["tool_call_id"] = message["tool_call_id"]
        if not isinstance(content, str):
            raise AIConfigError("The conversation is not valid.")
        total += len(content) + sum(len(c["function"]["arguments"]) for c in entry.get("tool_calls", []))
        clean.append(entry)
    if total > MAX_CHARS:
        raise AIConfigError("The conversation is too long. Clear it and start again.")
    return clean


def check_tools(tools) -> list | None:
    """The tool definitions the browser offers (OpenAI format), passed on
    as they are after a check of their shape and size. None: no tools."""
    if tools is None:
        return None
    if not isinstance(tools, list) or len(tools) > MAX_TOOLS:
        raise AIConfigError("The tools are not valid.")
    for tool in tools:
        function = tool.get("function") if isinstance(tool, dict) else None
        if tool.get("type") != "function" or not isinstance(function, dict) \
                or not isinstance(function.get("name"), str):
            raise AIConfigError("The tools are not valid.")
    if len(json.dumps(tools)) > MAX_TOOLS_CHARS:
        raise AIConfigError("The tools are not valid.")
    return tools


def check_anthropic_messages(messages) -> list:
    """The conversation in the Anthropic format: user/assistant turns,
    content a text or a list of text / tool_use / tool_result blocks."""
    if not isinstance(messages, list) or not messages:
        raise AIConfigError("No message.")
    if len(messages) > MAX_MESSAGES:
        raise AIConfigError("The conversation is too long. Clear it and start again.")
    clean = []
    for message in messages:
        if not isinstance(message, dict) or message.get("role") not in ("user", "assistant"):
            raise AIConfigError("The conversation is not valid.")
        content = message.get("content")
        if isinstance(content, list):
            if not content or len(content) > 2 * MAX_TOOLS or not all(
                    isinstance(b, dict) and b.get("type") in ANTHROPIC_BLOCKS for b in content):
                raise AIConfigError("The conversation is not valid.")
        elif not isinstance(content, str):
            raise AIConfigError("The conversation is not valid.")
        clean.append({"role": message["role"], "content": content})
    if len(json.dumps(clean)) > MAX_CHARS + MAX_EXTRA_CHARS:
        raise AIConfigError("The conversation is too long. Clear it and start again.")
    return clean


def check_anthropic_tools(tools) -> list | None:
    """Tool definitions in the Anthropic format: name, description,
    input_schema."""
    if tools is None:
        return None
    if not isinstance(tools, list) or len(tools) > MAX_TOOLS:
        raise AIConfigError("The tools are not valid.")
    for tool in tools:
        if not isinstance(tool, dict) or not isinstance(tool.get("name"), str) \
                or not isinstance(tool.get("input_schema"), dict):
            raise AIConfigError("The tools are not valid.")
    if len(json.dumps(tools)) > MAX_TOOLS_CHARS:
        raise AIConfigError("The tools are not valid.")
    return tools


def check_system(system) -> str:
    if system is None:
        return ""
    if not isinstance(system, str) or len(system) > MAX_CHARS:
        raise AIConfigError("The conversation is not valid.")
    return system


def connection(profile, key=None, need_model=True) -> dict:
    """Profile + key for a request, checked. A typed key wins; otherwise
    the saved key, but only for the saved address."""
    clean = check_profile(profile, need_model=need_model)
    typed = (key or "").strip()
    if typed:
        return {**clean, "key": check_key(typed)}
    saved = load_config()
    same_address = saved["profile"]["base_url"] == clean["base_url"]
    return {**clean, "key": saved["key"] if same_address else ""}


def saved_connection() -> dict:
    config = load_config()
    if not config["profile"]["base_url"] or not config["profile"]["model"]:
        raise AIConfigError("Set up the connection first (Connection).")
    return connection(config["profile"], need_model=True)


# ---------------------------------------------------------------- provider

def _error_text(body: bytes) -> str:
    """The provider's own message, if it sent one (OpenAI format, also
    Gemini's list form)."""
    try:
        data = json.loads(body.decode("utf-8", "replace"))
    except ValueError:
        text = body.decode("utf-8", "replace").strip()
        return text[:300]
    if isinstance(data, list) and data:
        data = data[0]
    if isinstance(data, dict):
        error = data.get("error", data)
        if isinstance(error, dict) and isinstance(error.get("message"), str):
            return error["message"][:300]
        if isinstance(error, str):
            return error[:300]
    return ""


def _open(conn: dict, path: str, body=None, timeout=TIMEOUT_S):
    for pause in RETRY_DELAYS_S:
        try:
            return _open_once(conn, path, body, timeout)
        except _Retryable:
            time.sleep(pause)
    try:
        return _open_once(conn, path, body, timeout)
    except _Retryable as last:
        raise AIUpstreamError(str(last)) from None


OVERLOADED_HINT = (" The provider is overloaded right now. Try again in a moment or choose "
                   "another model (Connection).")


class _Retryable(AIUpstreamError):
    """An answer worth another try (RETRY_STATUS)."""


def _auth_headers(conn: dict) -> dict:
    """How the key travels, per format."""
    if conn.get("format") == "anthropic":
        headers = {"anthropic-version": ANTHROPIC_VERSION}
        if conn.get("key"):
            headers["x-api-key"] = conn["key"]
        return headers
    return {"Authorization": "Bearer " + conn["key"]} if conn.get("key") else {}


def _open_once(conn: dict, path: str, body, timeout):
    headers = {"Accept": "application/json, text/event-stream", "User-Agent": "EngiPad",
               **_auth_headers(conn)}
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(conn["base_url"] + path, data=data, headers=headers,
                                     method="POST" if data is not None else "GET")
    try:
        return urllib.request.urlopen(request, timeout=timeout)  # noqa: S310 -- checked address
    except urllib.error.HTTPError as exc:
        detail = _error_text(exc.read() or b"")
        exc.close()
        hint = {401: " Check the key.", 403: " Check the key.", 404: " Check the address and the model.",
                429: " Too many requests or the quota is used up.",
                503: OVERLOADED_HINT, 529: OVERLOADED_HINT}.get(exc.code, "")
        error = _Retryable if exc.code in RETRY_STATUS else AIUpstreamError
        raise error(f"The provider answered {exc.code}.{hint}"
                    + (f" ({detail})" if detail else "")) from None
    except (urllib.error.URLError, OSError, ValueError) as exc:
        reason = getattr(exc, "reason", exc)
        raise AIUpstreamError(f"Cannot reach the provider: {reason}") from None


def list_models(conn: dict) -> list:
    """Model names from GET <address>/models, sorted (the same answer in
    both formats: {"data": [{"id": ...}]}; Anthropic pages, so ask for all)."""
    path = "models?limit=1000" if conn.get("format") == "anthropic" else "models"
    with _open(conn, path, timeout=TEST_TIMEOUT_S) as response:
        try:
            data = json.loads(response.read().decode("utf-8"))
        except ValueError:
            raise AIUpstreamError("The provider sent no model list.") from None
    items = data.get("data") if isinstance(data, dict) else None
    if not isinstance(items, list):
        raise AIUpstreamError("The provider sent no model list.")
    names = set()
    for item in items:
        name = item.get("id") if isinstance(item, dict) else None
        if isinstance(name, str) and name:
            # Gemini lists "models/gemini-..."; the chat takes the bare name
            names.add(name[len("models/"):] if name.startswith("models/") else name)
    return sorted(names)


def test_connection(conn: dict) -> str:
    """One tiny request without streaming; returns the answer text."""
    question = [{"role": "user", "content": "Reply with the single word OK."}]
    anthropic = conn.get("format") == "anthropic"
    if anthropic:
        body, path = {"model": conn["model"], "max_tokens": 16, "messages": question}, "messages"
    else:
        body, path = {"model": conn["model"], "stream": False, "messages": question}, "chat/completions"
    with _open(conn, path, body, timeout=TEST_TIMEOUT_S) as response:
        try:
            data = json.loads(response.read().decode("utf-8"))
            if anthropic:
                text = "".join(b.get("text", "") for b in data["content"] if b.get("type") == "text")
            else:
                text = data["choices"][0]["message"].get("content") or ""
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            raise AIUpstreamError("The provider's answer was not understood.") from None
    return text.strip()


def open_chat_stream(conn: dict, messages: list, tools=None, system=None):
    """Starts a streamed chat in the profile's format and returns the open
    response; errors before the first byte raise AIUpstreamError.
    openai: messages (with the system message) and tools as the browser
    wrote them; anthropic: system apart, max_tokens added."""
    if conn.get("format") == "anthropic":
        body = {"model": conn["model"], "stream": True, "max_tokens": ANTHROPIC_MAX_TOKENS,
                "messages": check_anthropic_messages(messages)}
        system = check_system(system)
        if system:
            body["system"] = system
        tools = check_anthropic_tools(tools)
        if tools:
            body["tools"] = tools
        return _open(conn, "messages", body)
    body = {"model": conn["model"], "stream": True, "messages": check_messages(messages)}
    tools = check_tools(tools)
    if tools:
        body["tools"] = tools
    return _open(conn, "chat/completions", body)


def relay(response, chunk=4096):
    """Passes the provider's stream on unchanged. Closing the generator
    (the browser stopped) closes the provider's connection too."""
    try:
        while True:
            data = response.read1(chunk) if hasattr(response, "read1") else response.read(chunk)
            if not data:
                break
            yield data
    finally:
        response.close()
