"""A simulated AI provider for the tests of the AI assistant (no real AI is
reachable from the test environment). Speaks the OpenAI-compatible format:

    GET  <base>/models             {"data": [{"id": ...}, ...]}
    POST <base>/chat/completions   with "stream": true  -> server-sent events
                                   with "stream": false -> one JSON answer

Only the key KEY is accepted (otherwise 401 with a message, like Gemini).
The streamed answer is ANSWER_PREFIX + the last user message, sent word
by word; a message containing "slow" streams slowly (to press Stop), one
containing "quota" gets a 429. .overloaded = n answers the next n
requests with 503 ("high demand", like Gemini). .script = [step, ...]
plays streamed answers in order instead (one step per streamed request):
{"text": "..."} and/or {"tools": [{"name": ..., "arguments": {...}}]} --
tool calls come in pieces as in the OpenAI format (index, id and name
first, the arguments in two parts); a step with "signature" attaches it
like Gemini 3 (extra_content.google.thought_signature on the first call),
and .require_signatures = True refuses (400, Gemini's words) a request
whose assistant tool calls do not bring the signature back. Every request is recorded in .requests
(path, headers, body) for the tests to look at.

The Anthropic format too (step 6a), on the same address:

    GET  <base>/models?limit=...   the same list
    POST <base>/messages           "x-api-key" and "anthropic-version" required;
                                   stream -> Anthropic's events, else one JSON answer

with the same script steps (tool calls as tool_use blocks, the input in
two input_json_delta parts) and the same triggers; overloaded is 529 here.

Requests straight from a web page (step 6b): with .cors = True (default)
it answers the browser's preflight (OPTIONS, not recorded) and allows any
origin -- like Anthropic only with the header
"anthropic-dangerous-direct-browser-access: true"; .cors = False sends no
CORS headers (a provider that refuses web pages).
"""
import json
import threading
import time

from werkzeug.serving import make_server
from werkzeug.wrappers import Request, Response

KEY = "sk-test-1234567890abcd"
ANSWER_PREFIX = "You said: "
MODELS = ["models/fake-pro", "fake-mini"]


class FakeProvider:
    def __init__(self):
        self.requests = []
        self.closed_early = threading.Event()
        self.overloaded = 0
        self.script = []
        self.require_signatures = False
        self.cors = True
        self._signatures = set()
        self._server = make_server("127.0.0.1", 0, self._app, threaded=True)
        self.base_url = f"http://127.0.0.1:{self._server.server_port}/v1/"
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    def close(self):
        self._server.shutdown()

    def _app(self, environ, start_response):
        request = Request(environ)
        if request.method == "OPTIONS":
            return self._with_cors(request, Response("", status=204))(environ, start_response)
        body = request.get_data(as_text=True)
        self.requests.append({"path": request.path, "headers": dict(request.headers),
                              "body": json.loads(body) if body else None})
        return self._with_cors(request, self._answer(request))(environ, start_response)

    def _with_cors(self, request, response):
        origin = request.headers.get("Origin")
        if not self.cors or not origin:
            return response
        if request.path.endswith("/messages") or request.headers.get("x-api-key") is not None \
                or "x-api-key" in request.headers.get("Access-Control-Request-Headers", ""):
            asked = request.headers.get("Access-Control-Request-Headers", "")
            direct = request.headers.get("anthropic-dangerous-direct-browser-access") == "true" \
                or "anthropic-dangerous-direct-browser-access" in asked
            if not direct:
                return response
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Access-Control-Allow-Headers"] = "*" if not request.headers.get(
            "Access-Control-Request-Headers") else request.headers["Access-Control-Request-Headers"]
        response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
        return response

    def _answer(self, request):
        if request.path in ("/v1/messages",) or (request.path == "/v1/models" and "x-api-key" in request.headers):
            return self._anthropic(request)
        if self.overloaded > 0:
            self.overloaded -= 1
            return Response('{"error": {"code": 503, "message": "This model is currently experiencing '
                            'high demand.", "status": "UNAVAILABLE"}}', status=503, mimetype="application/json")
        if request.headers.get("Authorization") != "Bearer " + KEY:
            return Response(json.dumps([{"error": {"code": 400, "message": "API key not valid.",
                                                   "status": "INVALID_ARGUMENT"}}]),
                            status=401, mimetype="application/json")
        if request.path == "/v1/models" and request.method == "GET":
            return Response(json.dumps({"object": "list", "data": [{"id": m} for m in MODELS]}),
                            mimetype="application/json")
        if request.path != "/v1/chat/completions" or request.method != "POST":
            return Response('{"error": {"message": "not found"}}', status=404, mimetype="application/json")
        data = json.loads(request.get_data(as_text=True))
        last = [m["content"] for m in data["messages"] if m["role"] == "user"][-1]
        if "quota" in last:
            return Response('{"error": {"message": "Resource has been exhausted."}}', status=429,
                            mimetype="application/json")
        if not data.get("stream"):
            return Response(json.dumps({"choices": [{"message": {"role": "assistant", "content": "OK"}}]}),
                            mimetype="application/json")
        if self.require_signatures:
            for message in data["messages"]:
                for k, tool_call in enumerate(message.get("tool_calls") or []):
                    sent = ((tool_call.get("extra_content") or {}).get("google") or {}).get("thought_signature")
                    if k == 0 and sent not in self._signatures:
                        return Response(json.dumps([{"error": {
                            "code": 400, "status": "INVALID_ARGUMENT",
                            "message": "Function call is missing a thought_signature in functionCall parts."}}]),
                            status=400, mimetype="application/json")
        if self.script:
            step = self.script.pop(0)
            if step.get("signature"):
                self._signatures.add(step["signature"])
            return Response(self._scripted(step), mimetype="text/event-stream")
        words = (ANSWER_PREFIX + last).split(" ")
        if "slow" in last:
            words += ["and"] * 200
        delay = 0.1 if "slow" in last else 0.0

        def events():
            try:
                for i, word in enumerate(words):
                    piece = word if i == 0 else " " + word
                    chunk = {"choices": [{"index": 0, "delta": {"content": piece}}]}
                    yield ("data: " + json.dumps(chunk) + "\n\n").encode()
                    if delay:
                        time.sleep(delay)
                yield b"data: [DONE]\n\n"
            except GeneratorExit:
                self.closed_early.set()
                raise

        return Response(events(), mimetype="text/event-stream")

    @staticmethod
    def _scripted(step):
        def event(delta, finish=None):
            choice = {"index": 0, "delta": delta}
            if finish:
                choice["finish_reason"] = finish
            return ("data: " + json.dumps({"choices": [choice]}) + "\n\n").encode()

        def events():
            if step.get("text"):
                for i, word in enumerate(step["text"].split(" ")):
                    yield event({"content": word if i == 0 else " " + word})
            for i, call in enumerate(step.get("tools", [])):
                arguments = json.dumps(call.get("arguments", {}))
                half = len(arguments) // 2
                first = {"index": i, "id": f"call_{i}_{call['name']}", "type": "function",
                         "function": {"name": call["name"], "arguments": arguments[:half]}}
                if i == 0 and step.get("signature"):
                    first["extra_content"] = {"google": {"thought_signature": step["signature"]}}
                yield event({"tool_calls": [first]})
                yield event({"tool_calls": [{"index": i, "function": {"arguments": arguments[half:]}}]})
            yield event({}, "tool_calls" if step.get("tools") else "stop")
            yield b"data: [DONE]\n\n"
        return events()

    # ------------------------------------------------------------ anthropic

    @staticmethod
    def _anthropic_error(status, kind, message):
        return Response(json.dumps({"type": "error", "error": {"type": kind, "message": message}}),
                        status=status, mimetype="application/json")

    def _anthropic(self, request):
        if self.overloaded > 0:
            self.overloaded -= 1
            return self._anthropic_error(529, "overloaded_error", "Overloaded")
        if request.headers.get("x-api-key") != KEY:
            return self._anthropic_error(401, "authentication_error", "invalid x-api-key")
        if not request.headers.get("anthropic-version"):
            return self._anthropic_error(400, "invalid_request_error", "anthropic-version header is required")
        if request.path == "/v1/models" and request.method == "GET":
            return Response(json.dumps({"data": [{"type": "model", "id": m.split("/")[-1]} for m in MODELS],
                                        "has_more": False}), mimetype="application/json")
        if request.method != "POST":
            return self._anthropic_error(404, "not_found_error", "not found")
        data = json.loads(request.get_data(as_text=True))
        if not isinstance(data.get("max_tokens"), int):
            return self._anthropic_error(400, "invalid_request_error", "max_tokens: Field required")
        if any(m.get("role") not in ("user", "assistant") for m in data["messages"]):
            return self._anthropic_error(400, "invalid_request_error", "messages: unexpected role")
        texts = []
        for m in data["messages"]:
            if m["role"] != "user":
                continue
            content = m["content"]
            if isinstance(content, str):
                texts.append(content)
            else:
                texts += [b["text"] for b in content if b.get("type") == "text"]
        last = texts[-1] if texts else ""
        if "quota" in last:
            return self._anthropic_error(429, "rate_limit_error", "Number of request tokens has exceeded your rate limit.")
        if not data.get("stream"):
            return Response(json.dumps({"type": "message", "role": "assistant",
                                        "content": [{"type": "text", "text": "OK"}]}), mimetype="application/json")
        step = self.script.pop(0) if self.script else {"text": ANSWER_PREFIX + last}
        slow = "slow" in last and not step.get("tools")

        def event(kind, payload):
            payload = {"type": kind, **payload}
            return f"event: {kind}\ndata: {json.dumps(payload)}\n\n".encode()

        def events():
            try:
                yield event("message_start", {"message": {"id": "msg_1", "role": "assistant", "content": []}})
                index = 0
                if step.get("text"):
                    yield event("content_block_start", {"index": 0, "content_block": {"type": "text", "text": ""}})
                    words = step["text"].split(" ") + (["and"] * 200 if slow else [])
                    for i, word in enumerate(words):
                        yield event("content_block_delta", {"index": 0, "delta": {
                            "type": "text_delta", "text": word if i == 0 else " " + word}})
                        if slow:
                            time.sleep(0.1)
                    yield event("content_block_stop", {"index": 0})
                    index = 1
                for i, call in enumerate(step.get("tools", [])):
                    arguments = json.dumps(call.get("arguments", {}))
                    half = len(arguments) // 2
                    yield event("content_block_start", {"index": index, "content_block": {
                        "type": "tool_use", "id": f"toolu_{i}_{call['name']}", "name": call["name"], "input": {}}})
                    for part in (arguments[:half], arguments[half:]):
                        yield event("content_block_delta", {"index": index, "delta": {
                            "type": "input_json_delta", "partial_json": part}})
                    yield event("content_block_stop", {"index": index})
                    index += 1
                if step.get("error"):
                    yield event("error", {"error": {"type": "overloaded_error", "message": step["error"]}})
                    return
                yield event("message_delta", {"delta": {"stop_reason": "tool_use" if step.get("tools") else "end_turn"}})
                yield event("message_stop", {})
            except GeneratorExit:
                self.closed_early.set()
                raise

        return Response(events(), mimetype="text/event-stream")

