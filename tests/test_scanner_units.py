"""Unit tests for scanner pure functions - no browser required.

Run: python -m pytest tests/test_scanner_units.py -v
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
sys.path.insert(0, str(Path(__file__).parent.parent / "scanner"))

from scanner.__main__ import (  # noqa: E402
    PageResult, Violation, _is_transient, _json_ok, proxy_config,
    summarize, write_html_report,
)


def _result(url, violations=None, error=None, overlays=None,
            incomplete_rules=None):
    return PageResult(
        url=url, violations=violations or [], error=error,
        overlays=overlays or [], incomplete_rules=incomplete_rules or [])


def _viol(rule="image-alt", impact="critical", nodes=3):
    return Violation(page="u", rule_id=rule, impact=impact,
                     description="d", wcag=["wcag2a"], total_nodes=nodes,
                     nodes=[{"target": [], "html": "", "failureSummary": ""}])


class _Resp:
    def __init__(self, ok=True, json_data=None, headers=None, raise_exc=None):
        self.ok = ok
        self._json = json_data
        self.headers = headers or {}
        self._raise = raise_exc

    def json(self):
        if self._raise:
            raise self._raise
        return self._json


def test_json_ok_accepts_real_json():
    assert _json_ok(_Resp(json_data={"products": []})) is True
    assert _json_ok(_Resp(json_data=[{"a": 1}])) is True


def test_json_ok_rejects_html_soft_404():
    # WordPress soft-404s return HTTP 200 with text/html - the whole reason
    # this helper exists.
    assert _json_ok(_Resp(json_data="<html>not found</html>",
                          headers={"content-type": "text/html"})) is False


def test_json_ok_rejects_http_error_and_bad_json():
    assert _json_ok(_Resp(ok=False, json_data={})) is False
    assert _json_ok(_Resp(raise_exc=ValueError("no json"))) is False


def test_proxy_config_splits_credentials():
    cfg = proxy_config("http://user:p%40ss@proxy.example.com:8080")
    assert cfg["server"] == "http://proxy.example.com:8080"
    assert cfg["username"] == "user"
    assert cfg["password"] == "p@ss"  # percent-decoded


def test_proxy_config_no_auth_no_scheme():
    cfg = proxy_config("proxy.example.com:3128")
    assert cfg["server"] == "http://proxy.example.com:3128"
    assert "username" not in cfg


def test_is_transient_classification():
    assert _is_transient("Timeout 45000ms exceeded") is True
    assert _is_transient("net::ERR_CONNECTION_RESET") is True
    assert _is_transient("Target closed") is True
    assert _is_transient("store behind password page") is False
    assert _is_transient("HTTP 404") is False
    assert _is_transient("bot challenge - not scanned") is False


def test_summarize_counts_nodes_not_groups():
    # One rule with 3 nodes on each of 2 pages = 6 instances, not 2.
    results = [
        _result("a", [_viol("image-alt", "critical", nodes=3)]),
        _result("b", [_viol("image-alt", "critical", nodes=3)]),
    ]
    s = summarize(results)
    assert s["total_violations"] == 6
    assert s["by_impact"]["critical"] == 6
    assert dict(s["top_rules"]).get("image-alt") == 6


def test_summarize_needs_review_aggregates_pages():
    inc = [{"rule_id": "color-contrast", "impact": "serious",
            "description": "d", "nodes": 4}]
    results = [
        _result("a", incomplete_rules=inc),
        _result("b", incomplete_rules=inc),
        _result("c", error="HTTP 500"),
    ]
    s = summarize(results)
    assert s["pages_with_errors"] == 1
    nr = s["needs_review"]
    assert len(nr) == 1
    assert nr[0]["rule_id"] == "color-contrast"
    assert nr[0]["nodes"] == 8
    assert nr[0]["pages"] == 2
    # pages count must be int, not the leaked set object
    assert isinstance(nr[0]["pages"], int)


def test_summarize_overlays_deduped():
    s = summarize([
        _result("a", overlays=["accessibe"]),
        _result("b", overlays=["accessibe", "userway"]),
    ])
    assert s["overlays_detected"] == ["accessibe", "userway"]


def test_report_escapes_store_name_and_has_ctas(tmp_path):
    # Store names come from scraped CSVs - must never inject HTML/JS.
    store = {"store": '<img src=x onerror="alert(1)">',
             "url": "https://evil.example.com", "email": "a@b.co"}
    out = tmp_path / "r.html"
    write_html_report(
        [_result("https://evil.example.com", [_viol()])],
        summarize([_result("https://evil.example.com", [_viol()])]),
        out, store=store, ref="evil-example-com")
    doc = out.read_text(encoding="utf-8")
    assert "<img src=x" not in doc
    assert "&lt;img" in doc
    assert "evil-example-com" in doc
    assert "mailto:hello@truzot.com" in doc
    assert "stripe.com" not in doc
    assert 'name="viewport"' in doc
    assert "noindex, nofollow, noarchive" in doc
