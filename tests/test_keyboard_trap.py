"""Regression tests for keyboard_trap_check against local fixture pages.

Run: python -m pytest tests/test_keyboard_trap.py -v
Requires: playwright + chromium (python -m playwright install chromium)
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
sys.path.insert(0, str(Path(__file__).parent.parent / "scanner"))

from playwright.sync_api import sync_playwright  # noqa: E402
from scanner.__main__ import keyboard_trap_check  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        yield b
        b.close()


def check(browser, name):
    page = browser.new_page()
    page.goto((FIXTURES / name).as_uri())
    page.wait_for_timeout(300)
    result = keyboard_trap_check(page)
    page.close()
    return result


def test_cycle_trap_flagged(browser):
    assert check(browser, "cycle-trap.html")["trapped"] is True


def test_frozen_focus_flagged(browser):
    assert check(browser, "frozen.html")["trapped"] is True


def test_body_dead_keyboard_flagged(browser):
    assert check(browser, "body-dead.html")["trapped"] is True


def test_modal_with_escape_not_flagged(browser):
    assert check(browser, "modal-escape.html")["trapped"] is False


def test_identical_buttons_not_flagged(browser):
    assert check(browser, "identical-buttons.html")["trapped"] is False


def test_radio_group_not_flagged(browser):
    assert check(browser, "radio-group.html")["trapped"] is False


def test_many_tabbables_not_flagged(browser):
    # 300+ tab stops exceed the 250-tab cap; focus keeps moving, so the
    # unreachable count is a cap artifact - must not flag.
    assert check(browser, "many-tabbables.html")["trapped"] is False


def test_hidden_elements_not_flagged(browser):
    assert check(browser, "hidden-elements.html")["trapped"] is False
