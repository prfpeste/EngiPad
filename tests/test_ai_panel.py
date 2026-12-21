"""AI assistant, step 1 (since 2.0, FEATURE_ki_assistent.txt): the switch in
the settings, the button at the far right of the header and the (still
empty) panel to the right of the result.

    templates/ai_assistant.html   macros: settings(), tool(), panel()
    templates/base.html           blocks ai_settings, ai_panel_tool,
                                  side_panel_right -- EMPTY there
    templates/index.html, web.html fill them (server, desktop, web)
    static/ai_panel.js            switch, button, panel; no network
    static/main.css               shown by data-ai / data-ai-panel on <html>

Default: off (no button, no panel). Switching on shows only the button,
the panel stays closed until it is opened. ?ai=0 hides even the setting.
The exam never has any of it (exam/tests/test_exam_app.py).
Browser tests run against the Flask app in Chromium and are skipped
without playwright/Chromium, like tests/test_layout_frame.py.
"""
import re
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
BASE = (ROOT / "templates" / "base.html").read_text(encoding="utf-8")
MACROS = (ROOT / "templates" / "ai_assistant.html").read_text(encoding="utf-8")
SCRIPT = (ROOT / "static" / "ai_panel.js").read_text(encoding="utf-8")
CSS = (ROOT / "static" / "main.css").read_text(encoding="utf-8")
AI_BLOCKS = ("ai_settings", "ai_panel_tool", "side_panel_right")


def server_page(local=False, form=None):
    import app as app_module

    app_module.app.config["ENGIPAD_LOCAL"] = local
    try:
        client = app_module.app.test_client()
        response = client.post("/", data=form) if form is not None else client.get("/")
        return response.get_data(as_text=True)
    finally:
        app_module.app.config["ENGIPAD_LOCAL"] = False


def web_page():
    from web import engipad_web
    return engipad_web.render_page(None)


# ---------------------------------------------------------------- static

class TestTemplates:
    def test_base_has_the_blocks_and_they_are_empty(self):
        # a page that does not fill them (the exam) gets no AI at all
        for name in AI_BLOCKS:
            assert re.search(r"\{%%\s*block %s\s*%%\}\{%%\s*endblock\s*%%\}" % name, BASE), name
        for marker in ("ai_panel.js", "ai-toggle-btn", "ai-enable-toggle", "ai_assistant.html"):
            assert marker not in BASE.split("-#}", 1)[1], marker       # not outside the comment

    def test_the_blocks_sit_where_they_belong(self):
        header = BASE[BASE.index('<header class="app-header">'):BASE.index("</header>")]
        end = header[header.index('class="toolbar toolbar-end"'):]
        # the button is the last thing in the header, behind Quit/Abgeben
        assert end.index("block result_tools_end") < end.index("block ai_panel_tool")
        assert end.rstrip().endswith("</div>")
        assert end.rindex("{% block") == end.index("{% block ai_panel_tool")
        settings = BASE[BASE.index('title="Settings"'):BASE.index("data-toolbar-more")]
        assert settings.index('id="live-update-toggle"') < settings.index("block ai_settings")
        app = BASE[BASE.index('<div class="app">'):BASE.index('<footer class="app-footer">')]
        assert app.index('<section class="col col-result">') < app.index("block side_panel_right")

    @pytest.mark.parametrize("name", ["index.html", "web.html"])
    def test_server_and_web_fill_all_three(self, name):
        text = (ROOT / "templates" / name).read_text(encoding="utf-8")
        assert '{% import "ai_assistant.html" as ai with context %}' in text
        assert "{% block ai_settings %}{{ ai.settings() }}{% endblock %}" in text
        assert "{% block ai_panel_tool %}{{ ai.tool() }}{% endblock %}" in text
        assert "{% block side_panel_right %}{{ ai.panel() }}{% endblock %}" in text

    def test_every_template_of_the_web_page_goes_into_the_web_package(self):
        # tools/build_web.py packs only TEMPLATES into pylib.zip: a template
        # missing there breaks the web version only (project_state 20.2)
        from tools.build_web import TEMPLATES

        todo, seen = ["web.html"], set()
        while todo:
            name = todo.pop()
            if name in seen:
                continue
            seen.add(name)
            text = (ROOT / "templates" / name).read_text(encoding="utf-8")
            todo += re.findall(r'\{%-?\s*(?:extends|import|include|from)\s+"([^"]+)"', text)
        assert seen <= set(TEMPLATES), seen - set(TEMPLATES)

    def test_icon_is_there_without_the_preview_class(self):
        svg = (ROOT / "static" / "icons" / "panel_right.svg").read_text(encoding="utf-8")
        assert svg.startswith("<svg") and "preview-icon" not in svg
        assert '<path d="M15 3v18"/>' in svg                             # the bar on the right

    def test_button_has_the_small_icon_like_the_editor_button(self):
        assert re.search(r'id="ai-toggle-btn"[^>]*', MACROS)
        button = re.search(r'<button[^>]*id="ai-toggle-btn"[^>]*>', MACROS).group(0)
        assert "tool-btn-panel" in button and 'data-icon="panel_right"' in button


class TestRenderedPages:
    @pytest.mark.parametrize("variant", ["local", "server", "server after Calculate", "web"])
    def test_every_variant_has_setting_button_and_panel(self, variant):
        html = {"local": lambda: server_page(local=True),
                "server": lambda: server_page(local=False),
                "server after Calculate": lambda: server_page(form={"code": "a = 2"}),
                "web": web_page}[variant]()
        for marker in ('id="ai-settings"', 'id="ai-enable-toggle"', 'id="ai-toggle-btn"',
                       'id="ai-panel"', "ai_panel.js?v=", "engipad_ai_enabled"):
            assert html.count(marker) == 1, (variant, marker)

    def test_the_switch_never_goes_to_the_server(self):
        # a choice of this browser only: no name, not part of the form
        toggle = re.search(r'<input[^>]*id="ai-enable-toggle"[^>]*>', server_page()).group(0)
        assert "name=" not in toggle and "form=" not in toggle

    def test_button_is_the_last_thing_in_the_header(self):
        html = server_page(local=True)
        header = html[html.index('<header class="app-header">'):html.index("</header>")]
        buttons = re.findall(r"<button[^>]*>", header)
        assert 'id="ai-toggle-btn"' in buttons[-1]
        assert header.index('id="exit-btn"') < header.index('id="ai-toggle-btn"')

    def test_panel_is_right_of_the_result(self):
        html = web_page()
        assert html.index('<section class="col col-result">') < html.index('<aside class="col col-ai"')
        assert html.index('<aside class="col col-ai"') < html.index('<footer class="app-footer">')

    def test_nothing_can_be_sent_before_the_connection_is_known(self):
        # static/ai_panel.js enables the input once a connection is set up
        html = server_page()
        panel = html[html.index('<aside class="col col-ai"'):html.index("</aside>")]
        assert "Not connected yet." in panel
        assert re.search(r'<textarea id="ai-input"[^>]*disabled', panel)
        assert re.search(r'<button[^>]*id="ai-send-btn"[^>]*disabled', panel)


class TestScriptAndStyle:
    def test_only_the_client_talks_and_only_where_it_should(self):
        # the panel itself sends nothing; static/ai_client.js calls the
        # relative routes ai/... of EngiPad (desktop relay, calculating) and,
        # in the web/server version (step 6b), the provider's checked address
        client = (ROOT / "static" / "ai_client.js").read_text(encoding="utf-8")
        # the panel only loads the language reference of its own page (step 4)
        assert re.findall(r"fetch\(([^,)]*)", SCRIPT) == ["REFERENCE_URL"]
        assert "const REFERENCE_URL = 'static/ai/reference.md';" in SCRIPT
        for word in ("XMLHttpRequest", "WebSocket", "sendBeacon", "EventSource", "import("):
            assert word not in SCRIPT, word
            assert word not in client, word
        assert re.findall(r"fetch\(([^,)]*)", client) == ["'ai/evaluate'", "'ai/' + path", "conn.base_url + path"]
        # straight to the provider: no cookies, no referrer, never cached
        assert "credentials: 'omit', referrerPolicy: 'no-referrer'" in client
        assert "conn.base_url" in client and "checkBaseUrl(p.base_url)" in client

    def test_hidden_unless_switched_on_and_never_printed(self):
        assert re.search(r"\.ai-only,\s*\.col-ai \{\s*display: none;", CSS)
        assert 'html[data-ai="on"][data-ai-panel="open"] .col-ai' in CSS
        assert 'html[data-ai="none"] .ai-settings' in CSS
        printing = "".join(part for part in CSS.split("@media print")[1:])     # every print section
        assert re.search(r"\.col-ai \{\s*display: none !important;", printing)

    def test_the_main_css_version_was_raised(self):
        assert "main.css') }}?v=21" in BASE


# --------------------------------------------------------------- browser

playwright_sync = pytest.importorskip("playwright.sync_api")

from werkzeug.serving import make_server  # noqa: E402

from app import create_app  # noqa: E402

ON = "localStorage.setItem('engipad_ai_enabled', '1');"
OPEN = ON + "localStorage.setItem('engipad_ai_panel', 'open');"
EDITOR_OPEN = "localStorage.setItem('engipad_editor_panel', 'open');"


@pytest.fixture(scope="module")
def base_url():
    server = make_server("127.0.0.1", 0, create_app(), threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/"
    server.shutdown()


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
def make_page(browser, base_url):
    opened = []

    def make(width=1400, height=800, remember="", query=""):
        context = browser.new_context(viewport={"width": width, "height": height})
        if remember:
            # only on the first load: a reload keeps what the page stored
            context.add_init_script("try { if (!sessionStorage.getItem('t')) { sessionStorage.setItem('t', '1'); "
                                    + remember + " } } catch (e) {}")
        page = context.new_page()
        page.errors, page.foreign = [], []
        page.on("pageerror", lambda e: page.errors.append(str(e)))
        page.on("request", lambda r: None if r.url.startswith(base_url) or r.url.startswith("data:")
                else page.foreign.append(r.url))
        page.goto(base_url + query, wait_until="domcontentloaded")
        page.wait_for_selector('[data-icon="calc"] svg')
        opened.append(page)
        return page
    yield make
    for page in opened:
        assert not page.errors, page.errors
        assert not page.foreign, page.foreign                  # nothing goes anywhere else
        page.context.close()


def box(page, selector):
    return page.evaluate("""s => { const r = document.querySelector(s).getBoundingClientRect();
        return {left: r.left, right: r.right, top: r.top, bottom: r.bottom, width: r.width}; }""", selector)


def state(page):
    return page.evaluate("""() => ({ai: document.documentElement.getAttribute('data-ai'),
        panel: document.documentElement.getAttribute('data-ai-panel'),
        enabled: localStorage.getItem('engipad_ai_enabled'),
        stored: localStorage.getItem('engipad_ai_panel')})""")


def open_settings(page):
    page.click('[data-icon="settings"]')
    page.wait_for_selector("#ai-enable-toggle", state="visible")


def reload(page):
    page.reload(wait_until="domcontentloaded")
    page.wait_for_selector('[data-icon="calc"] svg')


class TestSwitch:
    def test_off_by_default(self, make_page):
        page = make_page()
        assert state(page)["ai"] == "off"
        assert not page.is_visible("#ai-toggle-btn") and not page.is_visible("#ai-panel")
        open_settings(page)
        assert not page.is_checked("#ai-enable-toggle")
        assert page.is_visible("#ai-settings")

    def test_switching_on_shows_only_the_button(self, make_page):
        page = make_page()
        open_settings(page)
        page.check("#ai-enable-toggle")
        assert page.is_visible("#ai-toggle-btn")
        assert not page.is_visible("#ai-panel")                         # stays closed
        assert state(page) == {"ai": "on", "panel": None, "enabled": "1", "stored": "closed"}

    def test_switched_on_is_remembered(self, make_page):
        page = make_page()
        open_settings(page)
        page.check("#ai-enable-toggle")
        reload(page)
        assert page.is_visible("#ai-toggle-btn") and not page.is_visible("#ai-panel")
        open_settings(page)
        assert page.is_checked("#ai-enable-toggle")

    def test_switching_off_removes_button_and_panel(self, make_page):
        page = make_page(remember=OPEN)
        assert page.is_visible("#ai-panel")
        open_settings(page)
        page.uncheck("#ai-enable-toggle")
        assert not page.is_visible("#ai-toggle-btn") and not page.is_visible("#ai-panel")
        page.check("#ai-enable-toggle")                                 # on again: closed
        assert page.is_visible("#ai-toggle-btn") and not page.is_visible("#ai-panel")
        reload(page)
        assert not page.is_visible("#ai-panel")

    def test_ai_0_hides_even_the_setting(self, make_page):
        page = make_page(remember=OPEN, query="?ai=0")
        assert state(page)["ai"] == "none"
        assert not page.is_visible("#ai-toggle-btn") and not page.is_visible("#ai-panel")
        page.click('[data-icon="settings"]')
        page.wait_for_selector("#live-update-toggle", state="visible")
        assert not page.is_visible("#ai-settings")
        assert state(page)["enabled"] == "1" and state(page)["stored"] == "open"   # unchanged

    def test_ai_0_works_next_to_other_parameters(self, make_page):
        page = make_page(remember=ON, query="?example=none&ai=0")
        assert state(page)["ai"] == "none"


class TestPanel:
    def test_button_opens_and_closes_the_panel(self, make_page):
        page = make_page(remember=ON)
        assert page.get_attribute("#ai-toggle-btn", "aria-expanded") == "false"
        page.click("#ai-toggle-btn")
        assert page.is_visible("#ai-panel") and page.is_visible("#ai-chat")
        assert page.get_attribute("#ai-toggle-btn", "aria-expanded") == "true"
        assert page.get_attribute("#ai-toggle-btn", "title") == "Hide the AI assistant"
        page.click("#ai-toggle-btn")
        assert not page.is_visible("#ai-panel")
        assert page.get_attribute("#ai-toggle-btn", "title") == "Show the AI assistant"

    def test_open_panel_is_remembered_and_closes_with_the_cross(self, make_page):
        page = make_page(remember=ON)
        page.click("#ai-toggle-btn")
        reload(page)
        assert page.is_visible("#ai-panel")
        page.click("#ai-close-btn")
        assert not page.is_visible("#ai-panel") and state(page)["stored"] == "closed"
        reload(page)
        assert not page.is_visible("#ai-panel")

    def test_nothing_flashes_up_while_loading(self, make_page):
        # the state is set right behind the button, before the columns exist
        watch = '''new MutationObserver((m, o) => { if (document.querySelector('.col-input')) {
            window.__ai = [document.documentElement.getAttribute('data-ai'),
                           document.documentElement.getAttribute('data-ai-panel')]; o.disconnect(); } })
            .observe(document, {childList: true, subtree: true});'''
        page = make_page(remember=watch)
        assert page.evaluate("window.__ai") == ["off", None]
        page = make_page(remember=OPEN + watch)
        assert page.evaluate("window.__ai") == ["on", "open"]

    def test_three_columns_side_by_side(self, make_page):
        page = make_page(remember=OPEN + EDITOR_OPEN)
        editor, result, ai = box(page, ".col-input"), box(page, ".col-result"), box(page, "#ai-panel")
        assert editor["right"] <= result["left"] and result["right"] <= ai["left"]
        assert 280 <= ai["width"] <= 420 and ai["right"] <= 1400
        footer = box(page, ".app-footer")
        assert ai["bottom"] <= footer["top"] + 0.5 and footer["bottom"] == 800

    def test_document_and_panel(self, make_page):
        page = make_page(remember=OPEN)                       # editor folded away (default)
        result, ai = box(page, ".col-result"), box(page, "#ai-panel")
        assert result["right"] <= ai["left"] and result["width"] > ai["width"]
        page.click(".output-container .dv-start")             # writing in the document still works
        page.keyboard.type("a = 2")
        page.keyboard.press("Escape")
        page.wait_for_function("MathJax.startup.document.getMathItemsWithin("
                               "document.querySelector('.output-container')).some(m => m.math.includes('a = 2'))",
                               timeout=15000)
        assert page.input_value("#code-textarea") == "a = 2"
        assert page.is_visible("#ai-panel")

    def test_narrow_window_lays_the_panel_over_the_document(self, make_page):
        page = make_page(width=500, height=800, remember=ON)
        before = box(page, ".col-result")
        page.click("#ai-toggle-btn")
        after, ai = box(page, ".col-result"), box(page, "#ai-panel")
        assert after == before                                # the document is not squeezed
        assert ai["left"] >= 8 and ai["right"] <= 500 - 8 + 0.5
        assert ai["left"] < after["right"]                    # it lies over it
        assert page.evaluate("document.documentElement.scrollWidth") <= 500
        page.click("#ai-close-btn")
        assert not page.is_visible("#ai-panel")

    def test_never_printed(self, make_page):
        page = make_page(remember=OPEN)
        page.emulate_media(media="print")
        assert not page.is_visible("#ai-panel")
        assert page.is_visible(".output-container")


class TestHeader:
    def test_button_at_the_far_right_with_the_small_icon(self, make_page):
        page = make_page(remember=ON)
        button, info = box(page, "#ai-toggle-btn"), box(page, '.toolbar-end [data-icon="info"]')
        assert button["left"] > info["right"] and button["right"] > 1400 - 30
        page.wait_for_selector("#ai-toggle-btn svg")
        icon, calc = box(page, "#ai-toggle-btn svg"), box(page, '[data-icon="calc"] svg')
        assert abs(icon["width"] - 0.7 * calc["width"]) < 1
        assert button["width"] == box(page, '[data-icon="calc"]')["width"]

    def test_everything_still_fits_at_960_px(self, make_page):
        # without the AI button from 870 px (tests/test_layout_frame.py: 900),
        # with it from 920 px
        page = make_page(width=960, remember=ON)
        assert page.evaluate("document.querySelector('[data-toolbar-more]').hidden")

    def test_the_overflow_menu_follows_the_switch(self, make_page):
        # the header keeps its size when the button appears: the input tools
        # must be measured again (ai_panel.js -> resize -> initToolbarOverflow)
        page = make_page(width=900)
        width = page.evaluate("""() => { const h = document.querySelector('.app-header');
            const end = document.querySelector('.toolbar-end'), main = document.querySelector('.toolbar-main');
            return Math.ceil(main.scrollWidth + end.getBoundingClientRect().width
                             + parseFloat(getComputedStyle(h).columnGap || 0)
                             + parseFloat(getComputedStyle(h).paddingLeft) + parseFloat(getComputedStyle(h).paddingRight)) + 20; }""")
        page.set_viewport_size({"width": width, "height": 800})
        page.wait_for_timeout(100)
        assert page.evaluate("document.querySelector('[data-toolbar-more]').hidden")
        open_settings(page)
        page.check("#ai-enable-toggle")
        page.wait_for_function("!document.querySelector('[data-toolbar-more]').hidden")
        page.evaluate("document.getElementById('ai-enable-toggle').click()")   # off again
        page.wait_for_function("document.querySelector('[data-toolbar-more]').hidden")
