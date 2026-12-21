import hmac
import multiprocessing
import os
import secrets
import sys
import threading
from urllib.parse import urlsplit

from flask import Flask, Response, abort, jsonify, render_template, request, stream_with_context

import ai_proxy
from core import ai_view
from core import request_options as options
from core.engine import evaluate_code
from core.workbook import evaluate_workbook
from core.safe_runner import run_with_timeout
from mathlib.units import text_to_latex

# The form reading, the page values and the LaTeX export are shared with
# the web version (core/request_options.py). The names below stay
# available here under their old names (tests and other modules use
# them); the time limit, the routes and the local Quit button are the
# server's own.
DEFAULT_PRECISION = options.DEFAULT_PRECISION
DEFAULT_FONT_SIZE = options.DEFAULT_FONT_SIZE
DEFAULT_UNIT_FONT_SIZE = options.DEFAULT_UNIT_FONT_SIZE
DEFAULT_SHEET_FONT_SIZE = options.DEFAULT_SHEET_FONT_SIZE
DEFAULT_TIMEOUT_SECONDS = options.DEFAULT_TIMEOUT_SECONDS
_TIMEOUT_MAX_SECONDS = options.TIMEOUT_MAX_SECONDS

_parse_precision_to_rel_tol = options.parse_precision_to_rel_tol
_parse_font_size_px = options.parse_font_size_px
_parse_unit_font_size_pct = options.parse_unit_font_size_pct
_parse_sheet_font_size_pct = options.parse_sheet_font_size_pct
_read_calc_form = options.read_calc_form
_read_sheet_options = options.read_sheet_options
_read_image_options = options.read_image_options
_read_export_images = options.read_export_images


def _resource_base_path() -> str:
    """Directory templates/ and static/ live under.

    When running from source, that's simply this file's directory. When
    frozen into a single executable (PyInstaller --onefile), everything
    bundled via --add-data is extracted at startup into a temporary
    directory exposed as sys._MEIPASS -- resources must be looked up
    there instead, or Flask silently fails to find templates/static and
    the packaged app shows a blank/unstyled page.
    """
    if getattr(sys, "frozen", False):
        return getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(sys.executable)))
    return os.path.dirname(os.path.abspath(__file__))


def _parse_timeout_seconds(raw_timeout) -> int | None:
    """See core.request_options.parse_timeout_seconds(); the upper limit
    is read here at call time (_TIMEOUT_MAX_SECONDS)."""
    return options.parse_timeout_seconds(raw_timeout, _TIMEOUT_MAX_SECONDS)


# --- Pictures (picture("name") lines, see core/images.py) ------------------
# Request body limit: the LaTeX export carries the used images as Base64
# (at most HARD_TOTAL_BYTES of PNG data, +33 %) next to the code. Flask 3.1
# (Werkzeug 3.1) would otherwise refuse form fields above 500 KB. On a
# server, Nginx needs a matching "client_max_body_size" (see
# project_state.txt) -- otherwise it answers 413 before Flask sees anything.
MAX_REQUEST_BYTES = 6 * 1024 * 1024


# --- Local "Quit" button (POST /shutdown) --------------------------------
# Only active when the server was started locally by run.py, which sets
# app.config["ENGIPAD_LOCAL"] = True. On a real server (Gunicorn imports
# app:app and never runs run.py) the flag stays False: the route answers
# 404 and the button is not rendered -- otherwise any user could stop the
# service for everybody.
_LOCAL_ADDRESSES = ("127.0.0.1", "::1", "::ffff:127.0.0.1")
_LOCAL_HOSTNAMES = ("127.0.0.1", "localhost", "::1")


def _local_request_ok(app, token_header: str) -> bool:
    """The three checks of every local-only route (Quit, AI assistant):
    the request comes from this machine, the Host header is a local name
    (DNS rebinding protection) and the per-start token from the page is
    present (protects against a foreign web page posting to
    http://127.0.0.1:5000/...). Aborts with 404 when not running locally."""
    if not app.config["ENGIPAD_LOCAL"]:
        abort(404)
    if request.remote_addr not in _LOCAL_ADDRESSES:
        abort(403)
    if (urlsplit("//" + request.host).hostname or "").lower() not in _LOCAL_HOSTNAMES:
        abort(403)
    token = request.headers.get(token_header, "")
    if not hmac.compare_digest(token.encode(), app.config["SHUTDOWN_TOKEN"].encode()):
        abort(403)
    return True


def _terminate_children() -> None:
    """Kills running computation processes (core/safe_runner.py) --
    otherwise a computation that is still running would be orphaned when
    the server process exits (its timeout watchdog dies with the parent)."""
    for process in multiprocessing.active_children():
        try:
            process.terminate()
        except Exception:  # noqa: BLE001 -- best effort, we are exiting anyway
            pass


def _schedule_exit(delay_seconds: float = 0.4) -> None:
    """Ends the whole process shortly AFTER the HTTP response was sent.
    os._exit() also works when the server runs in a daemon thread (frozen
    build, see run.py), where a normal sys.exit() would not."""
    timer = threading.Timer(delay_seconds, os._exit, args=(0,))
    timer.daemon = True
    timer.start()


def _evaluate_workbook_safely(
    user_input: str,
    rel_tol: float,
    raw_timeout: str = "",
    active_sheet: str | None = None,
    all_sheets: bool = False,
    image_names: frozenset | None = None,
) -> dict:
    """Like core.workbook.evaluate_workbook(), but with the same hard
    time limit as _evaluate_code_safely() (the limit applies to the
    whole workbook). Always returns the dict shape of
    evaluate_workbook(); on a timeout/failure only "results" holds the
    error message."""
    timeout = _parse_timeout_seconds(raw_timeout)
    if timeout is None:
        timeout = DEFAULT_TIMEOUT_SECONDS

    status, value = run_with_timeout(
        evaluate_workbook,
        args=(user_input,),
        kwargs={
            "rel_tol": rel_tol,
            "active": active_sheet,
            "all_sheets": all_sheets,
            "image_names": image_names,
        },
        timeout=timeout,
    )

    if status == "ok":
        return value

    if status == "timeout":
        message = options.timeout_message(timeout, _TIMEOUT_MAX_SECONDS)
    else:
        message = f"Computation failed: {value}"
    return options.failure_outcome(user_input, active_sheet, message)


def _evaluate_code_safely(user_input: str, rel_tol: float, raw_timeout: str = ""):
    """Like core.engine.evaluate_code(), but with a hard time limit
    (see core/safe_runner.py) -- protects the server from an
    intentionally or accidentally very expensive input (a huge symbolic
    integral, a tall power tower, a large matrix, ...) blocking a
    request indefinitely.
    """
    timeout = _parse_timeout_seconds(raw_timeout)
    if timeout is None:
        timeout = DEFAULT_TIMEOUT_SECONDS

    status, value = run_with_timeout(
        evaluate_code, args=(user_input,), kwargs={"rel_tol": rel_tol},
        timeout=timeout,
    )

    if status == "ok":
        return value

    if status == "timeout":
        message = options.timeout_message(timeout, _TIMEOUT_MAX_SECONDS)
    else:
        message = f"Computation failed: {value}"

    return [[{"type": "latex", "content": text_to_latex(message)}]]


def _live_update_default(local_mode: bool) -> bool:
    """Default of the "Live update (on Enter)" checkbox when the user has
    not chosen yet: ON when running locally (no server load to worry
    about), OFF on a server. ENGIPAD_LIVE_DEFAULT=1/0 (or true/false,
    on/off) overrides this in either mode.
    """
    raw = os.environ.get("ENGIPAD_LIVE_DEFAULT", "").strip().lower()
    if raw in ("1", "true", "yes", "on"):
        return True
    if raw in ("0", "false", "no", "off"):
        return False
    return local_mode


def create_app():
    base_path = _resource_base_path()
    app = Flask(
        __name__,
        template_folder=os.path.join(base_path, "templates"),
        static_folder=os.path.join(base_path, "static"),
    )

    app.config.setdefault("ENGIPAD_LOCAL", False)
    app.config["MAX_CONTENT_LENGTH"] = MAX_REQUEST_BYTES
    app.config["MAX_FORM_MEMORY_SIZE"] = MAX_REQUEST_BYTES
    # Random per start; only pages served by THIS process contain it.
    app.config["SHUTDOWN_TOKEN"] = secrets.token_urlsafe(16)

    @app.route("/", methods=["GET", "POST"])
    def index():
        local = bool(app.config["ENGIPAD_LOCAL"])
        context = options.page_context(
            request.form if request.method == "POST" else None,
            _evaluate_workbook_safely,
            default_timeout=DEFAULT_TIMEOUT_SECONDS,
            local_mode=local,
            live_default=_live_update_default(local),
            shutdown_token=app.config["SHUTDOWN_TOKEN"],
        )
        return render_template("index.html", **context)

    @app.route("/shutdown", methods=["POST"])
    def shutdown():
        _local_request_ok(app, "X-Shutdown-Token")
        _terminate_children()
        _schedule_exit()
        return Response("EngiPad stopped.", mimetype="text/plain")

    @app.route("/export/latex", methods=["POST"])
    def export_latex():
        try:
            filename, data, mimetype = options.latex_export(
                request.form, _evaluate_workbook_safely
            )
        except options.ExportError as exc:
            return Response(f"Export failed: {exc}.", status=400, mimetype="text/plain")
        return Response(
            data,
            mimetype=mimetype,
            headers={"Content-Disposition": f"attachment; filename={filename}"},
        )

    _add_ai_routes(app)
    return app


# --- AI assistant (ai_proxy.py, static/ai_client.js) --------------------------
# Desktop: local routes with the same three checks as Quit (header
# X-EngiPad-Token, the same per-start token). The key stays in the user's
# config file and never goes back to the browser; the chat is relayed
# unchanged. Server: only /ai/evaluate (calculating); the browser talks to
# the provider itself with the user's own key.
AI_TOKEN_HEADER = "X-EngiPad-Token"


def _ai_error(message: str, status: int):
    response = jsonify({"error": message})
    response.status_code = status
    response.headers["Cache-Control"] = "no-store"
    return response


def _ai_json():
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def _add_ai_routes(app):
    @app.route("/ai/config", methods=["GET", "POST"])
    def ai_config():
        _local_request_ok(app, AI_TOKEN_HEADER)
        try:
            if request.method == "POST":
                data = _ai_json()
                config = ai_proxy.save_config(data.get("profile"), data.get("key"),
                                              bool(data.get("remove_key")))
            else:
                config = ai_proxy.load_config()
        except ai_proxy.AIConfigError as exc:
            return _ai_error(str(exc), 400)
        except OSError as exc:
            return _ai_error(f"Cannot write {ai_proxy.config_path()}: {exc.strerror or exc}", 500)
        response = jsonify(ai_proxy.public_view(config))
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.route("/ai/models", methods=["POST"])
    def ai_models():
        _local_request_ok(app, AI_TOKEN_HEADER)
        data = _ai_json()
        try:
            conn = ai_proxy.connection(data.get("profile"), data.get("key"), need_model=False)
            return jsonify({"models": ai_proxy.list_models(conn)})
        except ai_proxy.AIConfigError as exc:
            return _ai_error(str(exc), 400)
        except ai_proxy.AIUpstreamError as exc:
            return _ai_error(str(exc), 502)

    @app.route("/ai/test", methods=["POST"])
    def ai_test():
        _local_request_ok(app, AI_TOKEN_HEADER)
        data = _ai_json()
        try:
            conn = ai_proxy.connection(data.get("profile"), data.get("key"))
            return jsonify({"answer": ai_proxy.test_connection(conn)})
        except ai_proxy.AIConfigError as exc:
            return _ai_error(str(exc), 400)
        except ai_proxy.AIUpstreamError as exc:
            return _ai_error(str(exc), 502)

    @app.route("/ai/chat", methods=["POST"])
    def ai_chat():
        _local_request_ok(app, AI_TOKEN_HEADER)
        try:
            data = _ai_json()
            upstream = ai_proxy.open_chat_stream(ai_proxy.saved_connection(), data.get("messages"),
                                                 data.get("tools"), data.get("system"))
        except ai_proxy.AIConfigError as exc:
            return _ai_error(str(exc), 400)
        except ai_proxy.AIUpstreamError as exc:
            return _ai_error(str(exc), 502)
        return Response(stream_with_context(ai_proxy.relay(upstream)),
                        mimetype="text/event-stream",
                        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})

    @app.route("/ai/evaluate", methods=["POST"])
    def ai_evaluate():
        """The workbook as the AI reads it (core/ai_view.py), calculated with
        the time limit of the settings; nothing leaves the computer here.
        On the desktop with the token like the other AI routes; on a server
        open to every page view (step 6b: the browser talks to the provider
        itself and lets the server calculate, like Calculate does)."""
        if app.config["ENGIPAD_LOCAL"]:
            _local_request_ok(app, AI_TOKEN_HEADER)
        data = _ai_json()
        try:
            sheets = ai_view.check_sheets(data.get("sheets"))
        except ValueError as exc:
            return _ai_error(str(exc), 400)
        shown = data.get("shown") if isinstance(data.get("shown"), str) else None
        only = data.get("only") if isinstance(data.get("only"), str) else None
        timeout = _parse_timeout_seconds(str(data.get("timeout", ""))) or DEFAULT_TIMEOUT_SECONDS
        rel_tol = options.parse_precision_to_rel_tol(str(data.get("precision", "")))
        status, value = run_with_timeout(ai_view.describe_workbook, args=(sheets,),
                                         kwargs={"rel_tol": rel_tol, "shown": shown, "only": only},
                                         timeout=timeout)
        if status == "ok":
            return jsonify({"text": value})
        if status == "timeout":
            return jsonify({"text": f"The calculation took longer than {timeout} s and was stopped "
                                    "(time limit of the settings)."})
        return jsonify({"text": f"The calculation failed: {value}"})


app = create_app()
