"""Integration tests for scan_url against locally-served fixture pages.

Covers the paths that decide whether a lead gets a report at all:
violation detection, clean pages, HTTP errors, password pages, and
bot-challenge interstitials. No network access required.

Run: python -m pytest tests/test_scan_url.py -v
Requires: playwright + chromium (python -m playwright install chromium)
"""
import sys
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
sys.path.insert(0, str(Path(__file__).parent.parent / "scanner"))

from playwright.sync_api import sync_playwright  # noqa: E402
from scanner.__main__ import scan_url  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="module")
def server():
    handler = partial(SimpleHTTPRequestHandler, directory=str(FIXTURES))
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    httpd.RequestHandlerClass.log_message = lambda *a: None  # quiet
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()


@pytest.fixture(scope="module")
def page():
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        pg = b.new_page()
        pg.set_default_timeout(15000)
        yield pg
        pg.close()
        b.close()


def test_violations_detected(page, server):
    r = scan_url(page, f"{server}/violations.html")
    assert r.error is None
    rule_ids = {v.rule_id for v in r.violations}
    assert "image-alt" in rule_ids
    assert len(r.violations) >= 2
    # every violation must carry impact + wcag tags for the report
    for v in r.violations:
        assert v.impact in ("critical", "serious", "moderate", "minor")
        assert v.wcag


def test_clean_page_zero_violations(page, server):
    r = scan_url(page, f"{server}/clean.html")
    assert r.error is None
    assert r.violations == []
    assert r.passes > 0


def test_http_404_recorded(page, server):
    r = scan_url(page, f"{server}/does-not-exist.html")
    assert r.error == "HTTP 404"
    assert r.violations == []


def test_password_page_detected(page, server):
    r = scan_url(page, f"{server}/password.html")
    assert r.error == "store behind password page"


def test_bot_challenge_detected(page, server):
    r = scan_url(page, f"{server}/challenge.html")
    assert r.error == "bot challenge - not scanned"


def test_overlays_empty_on_plain_page(page, server):
    r = scan_url(page, f"{server}/clean.html")
    assert r.overlays == []
