"""The Help button and the offline help pages (27.11.2026, version 1.1.7).

static/help/user_guide.html and coolprop_guide.html are built by
tools/build_help.py from USER_GUIDE.md and COOLPROP_GUIDE.md. They must
work without internet (exam VM, Moodle behind a VPN): nothing is loaded
from another host. Links to web pages (CoolProp) are allowed, they only
open when clicked.

The check "pages are up to date" needs the Markdown guides: they are
looked for like tools/build_help.py does (ENGIPAD_DOCS, project folder,
folder above it); without them that test is skipped.
"""
import re
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
HELP = ROOT / "static" / "help"
PAGES = ["user_guide.html", "coolprop_guide.html"]

sys.path.insert(0, str(ROOT / "tools"))
import build_help  # noqa: E402

# Since 1.5.0 EngiPad starts with the text editor folded away (document
# view). These tests type into the editor: a browser that remembers nothing
# yet gets "editor open" (a choice made in the test is kept).
EDITOR_OPEN = ("try { if (localStorage.getItem('engipad_editor_panel') === null) "
               "localStorage.setItem('engipad_editor_panel', 'open'); } catch (e) {}")

# Everything the browser LOADS by itself: <link href>, src=, url(...).
_LOAD_RE = re.compile(r"""<link[^>]+href\s*=\s*["']([^"']+)|src\s*=\s*["']([^"']+)|url\(\s*["']?([^"')]+)""", re.I)


def read(name):
    return (HELP / name).read_text(encoding="utf-8")


@pytest.mark.parametrize("name", PAGES)
def test_page_loads_only_local_files(name):
    html = read(name)
    loads = [next(g for g in match.groups() if g) for match in _LOAD_RE.finditer(html)]
    assert loads, "no stylesheet/icon found"
    for target in loads:
        assert not re.match(r"(https?:)?//", target), target
        assert (HELP / target).resolve().is_file(), target
    assert "<script" not in html.lower()


@pytest.mark.parametrize("name", PAGES)
def test_every_link_inside_the_help_resolves(name):
    html = read(name)
    for target in re.findall(r'href="([^"]+)"', html):
        if target.startswith(("http://", "https://")) or target.endswith(".css") or target.endswith(".png"):
            continue
        page, _, anchor = target.partition("#")
        page_html = read(page) if page else html
        assert page in ("",) + tuple(PAGES), target
        if anchor:
            assert f'id="{anchor}"' in page_html, target
    assert not re.search(r'href="[^"]*\.md[#"]', html), "a link to a Markdown file is left"


def test_web_links_open_in_a_new_tab():
    html = read("coolprop_guide.html")
    links = re.findall(r'<a href="https?://[^"]+"[^>]*>', html)
    assert links
    assert all('target="_blank"' in link and 'rel="noopener"' in link for link in links)


def test_user_guide_content():
    html = read("user_guide.html")
    assert "<title>EngiPad – User Guide</title>" in html
    for text in ("root(x, y)", "Line spacing", "haprop(quantity, name, value",
                 'href="coolprop_guide.html"', "Help"):
        assert text in html, text
    # "\|" in a table (needed in Markdown) is shown as "|"
    assert "\\|" not in html
    assert "<code>E = 5'kW*3'h | kWh</code>" in html


def test_pages_are_up_to_date_with_the_markdown_guides():
    pytest.importorskip("markdown")
    folder = build_help.find_docs_folder()
    if folder is None:
        pytest.skip("USER_GUIDE.md / COOLPROP_GUIDE.md not found (set ENGIPAD_DOCS)")
    for name, content in build_help.build(folder).items():
        assert read(name) == content, f"{name} is out of date: run python tools/build_help.py"


def test_help_button_left_of_the_print_button():
    template = (ROOT / "templates" / "base.html").read_text(encoding="utf-8")
    help_at = template.index('id="help-btn"')
    print_at = template.index('data-icon="print"')
    assert help_at < print_at
    button = template[template.rindex("<a", 0, help_at):template.index("</a>", help_at)]
    assert "filename='help/user_guide.html'" in button
    assert 'target="_blank"' in button and 'rel="noopener"' in button
    icon = (ROOT / "static" / "icons" / "help.svg").read_text(encoding="utf-8")
    assert 'stroke="currentColor"' in icon and "preview-icon" not in icon


def test_help_page_is_served(tmp_path):
    from app import app

    client = app.test_client()
    page = client.get("/")
    assert 'href="/static/help/user_guide.html"' in page.get_data(as_text=True)
    for name in PAGES:
        assert client.get(f"/static/help/{name}").status_code == 200


def test_web_version_links_relatively():
    from web.engipad_web import url_for

    assert url_for("static", "help/user_guide.html") == "static/help/user_guide.html"


# --- in a real browser: the button opens the guide in a new tab -------------
playwright_sync = pytest.importorskip("playwright.sync_api")


def test_button_opens_the_guide_in_a_new_tab():
    from werkzeug.serving import make_server

    from app import create_app

    server = make_server("127.0.0.1", 0, create_app(), threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}/"
    external = []
    try:
        with playwright_sync.sync_playwright() as p:
            try:
                browser = p.chromium.launch()
            except Exception as exc:
                pytest.skip(f"Chromium not available: {exc}")
            context = browser.new_context()
            context.add_init_script(EDITOR_OPEN)
            context.route("**/*", lambda route: route.continue_() if route.request.url.startswith(base)
                          else (external.append(route.request.url), route.abort()))
            page = context.new_page()
            page.goto(base)
            page.wait_for_selector("#help-btn svg")
            with context.expect_page() as info:
                page.click("#help-btn")
            guide = info.value
            guide.wait_for_load_state()
            assert guide.url == base + "static/help/user_guide.html"
            assert guide.title() == "EngiPad – User Guide"
            assert guide.evaluate("document.fonts.check('15px Inter')")
            guide.click("text=Fluid properties (CoolProp)")
            guide.wait_for_load_state()
            assert guide.url.endswith("static/help/coolprop_guide.html")
            assert page.url == base               # the calculation stays open
            browser.close()
    finally:
        server.shutdown()
    assert not external, external
