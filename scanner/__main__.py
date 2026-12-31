"""ADA/WCAG scanner for Shopify & WooCommerce stores.

Scans key e-commerce pages with axe-core (WCAG 2.2 AA), detects accessibility
overlay widgets (AccessiBe / UserWay / EqualWeb), and runs a basic
keyboard-trap check on the cart flow.

Usage:
    python -m scanner https://example.com [--pages auto|paths] [--out report]
"""

import argparse
import html as html_mod
import json
import random
import re
import sys
import time
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote, urljoin, urlparse

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).parent.parent))
from rule_labels import rule_label  # noqa: E402

AXE_PATH = Path(__file__).parent / "axe.min.js"

DESKTOP_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def _axe_version() -> str:
    """Deterministic axe version parsed from the bundled file - page.evaluate
    fails if the last-loaded page errored before injection."""
    try:
        m = re.search(r"version\s*[:=]\s*[\"'](\d+\.\d+\.\d+)",
                      AXE_PATH.read_text(errors="ignore")[:400000])
        return m.group(1) if m else "unknown"
    except Exception:
        return "unknown"


AXE_VERSION = _axe_version()

OVERLAY_PATTERNS = {
    "accessibe": ["accessibe", "acsbapp"],
    "userway": ["userway", "userway.org", "cdn.userway"],
    "equalweb": ["equalweb", "eqio"],
    "audioeye": ["audioeye"],
}

SHOPIFY_PATHS = ["/", "/collections/all", "/cart", "/search?q=a", "/pages/accessibility"]
WOOCOMMERCE_PATHS = ["/", "/shop/", "/cart/", "/?s=a", "/my-account/"]


def _json_ok(resp) -> bool:
    """True only if the response is JSON we can parse - WordPress soft-404s
    return 200 + HTML, and Shopify password pages return 200 for everything."""
    try:
        if not resp.ok:
            return False
        ct = (resp.headers or {}).get("content-type", "")
        body = resp.json()
        return isinstance(body, (list, dict))
    except Exception:
        return False


def detect_platform(page, base: str) -> str:
    """Shopify or WooCommerce? Validates response content, not just HTTP 200."""
    try:
        r = page.request.get(base.rstrip("/") + "/products.json?limit=1", timeout=15000)
        if _json_ok(r):
            return "shopify"
    except Exception:
        pass
    try:
        r = page.request.get(base.rstrip("/") + "/wp-json/wc/store/v1/products?per_page=1", timeout=15000)
        if _json_ok(r):
            return "woocommerce"
    except Exception:
        pass
    return "unknown"


def build_url_list(base: str, mode: str, page) -> list:
    base = base.rstrip("/")
    urls = []
    if mode == "auto":
        platform = detect_platform(page, base)
        paths = WOOCOMMERCE_PATHS if platform == "woocommerce" else SHOPIFY_PATHS
        urls = [base + p for p in paths]
        try:
            page.goto(base + ("/shop/" if platform == "woocommerce" else "/collections/all"),
                      wait_until="domcontentloaded", timeout=45000)
            page.wait_for_timeout(2000)
            prod = discover_product_url(page, base)
            if prod and prod not in urls:
                urls.append(prod)
        except Exception:
            pass
    else:
        for u in mode.split(","):
            urls.append(u if u.startswith("http") else base + u)
    return urls


@dataclass
class Violation:
    page: str
    rule_id: str
    impact: str
    description: str
    wcag: list
    nodes: list = field(default_factory=list)
    total_nodes: int = 0  # true count before slicing nodes[:10]


@dataclass
class PageResult:
    url: str
    violations: list = field(default_factory=list)
    passes: int = 0
    incomplete: int = 0
    inapplicable: int = 0
    incomplete_rules: list = field(default_factory=list)
    error: str | None = None
    overlays: list = field(default_factory=list)


def _dom_alive(page) -> bool:
    try:
        return bool(page.evaluate("() => !!document.documentElement"))
    except Exception:
        return False


def detect_overlays(page) -> list:
    """Detect overlay widgets via script/link sources and known DOM globals -
    not raw page text (a blog post mentioning 'accessibe' isn't an install)."""
    found = set()
    sources = page.evaluate(
        """() => {
            const out = [];
            document.querySelectorAll('script[src],link[href]').forEach(el => {
                out.push(el.src || el.href || '');
            });
            // known widget globals/containers
            for (const k of ['acsbapp','__accessibe','userway','UserWay','eqio','equalweb','audioeye']) {
                if (window[k] !== undefined || document.getElementById(k)) out.push(k);
            }
            return out.join('\\n').toLowerCase();
        }"""
    )
    for name, needles in OVERLAY_PATTERNS.items():
        if any(n in sources for n in needles):
            found.add(name)
    return sorted(found)


def run_axe(page) -> dict:
    try:
        page.add_script_tag(path=str(AXE_PATH))
    except Exception:
        # Some pages have no <head> at injection time (early parse states,
        # unusual DOMs) - inject the source directly as a fallback.
        page.evaluate(
            """async (src) => {
                const s = document.createElement('script');
                s.textContent = src;
                (document.head || document.documentElement).appendChild(s);
                await new Promise(r => setTimeout(r, 500));
            }""",
            AXE_PATH.read_text(encoding="utf-8", errors="ignore"),
        )
    return page.evaluate(
        """async () => {
            return await axe.run(document, {
                runOnly: {
                    type: 'tag',
                    values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa']
                }
            });
        }"""
    )


def keyboard_trap_check(page, max_tabs: int = 250) -> dict:
    """Reachability-based keyboard-trap check (WCAG 2.1.2 No Keyboard Trap).

    Counts visible tabbable elements, Tabs through them with slack, and
    flags if some were never reached - catches cycles, frozen focus, and
    body-dead keyboards in one rule. If the last focused element is inside
    an ARIA dialog, presses Escape first: correct modal containment is
    required by WAI-ARIA, not a violation. Treat a positive as 'needs
    verification' - run --headed before putting it in outbound copy.
    """
    page.evaluate("window.scrollTo(0,0)")
    n = page.evaluate(
        """() => {
            const sel = 'a[href],button:not([disabled]),input:not([disabled]),'
                      + 'select:not([disabled]),textarea:not([disabled]),'
                      + '[tabindex]:not([tabindex="-1"])';
            return [...document.querySelectorAll(sel)].filter(el => {
                const r = el.getClientRects()[0];
                if (!r || r.width === 0 || r.height === 0) return false;
                const cs = getComputedStyle(el);
                if (cs.visibility === 'hidden' || cs.display === 'none')
                    return false;
                if (el.closest('[inert],[hidden],[aria-hidden="true"]'))
                    return false;
                // radio groups: only the checked radio (or first of an
                // unchecked group) is a tab stop - don't count the rest
                if (el.type === 'radio' && el.name) {
                    const group = document.querySelectorAll(
                        `input[type=radio][name="${CSS.escape(el.name)}"]`);
                    const checked = [...group].find(g => g.checked);
                    if (checked && checked !== el) return false;
                    if (!checked && el !== group[0]) return false;
                }
                return true;
            }).length;
        }"""
    )
    if not n:
        return {"trapped": False}

    visited = set()
    last = {"id": None, "modal": False}
    steps = min(n + 12, max_tabs)
    for _ in range(steps):
        page.keyboard.press("Tab")
        # Settle: focus-stealing handlers (the trap itself) fire on a
        # setTimeout - sampling activeElement immediately reads the
        # pre-bounce element and misses the trap entirely.
        page.wait_for_timeout(50)
        last = page.evaluate(
            """() => {
                const el = document.activeElement;
                if (!el || el === document.body || el === document.documentElement)
                    return {id: null, modal: false};
                if (!el.dataset.ktId)
                    el.dataset.ktId = Math.random().toString(36).slice(2);
                return {
                    id: el.dataset.ktId,
                    modal: !!el.closest('[role=dialog],dialog,[aria-modal=true]'),
                };
            }"""
        )
        visited.add(last.get("id") or "BODY")

    reached = len(visited - {"BODY"})
    missing = n - reached
    if missing <= 0:
        return {"trapped": False}

    # If we hit the tab cap while focus kept moving through distinct
    # elements, unreachable count is a cap artifact - not trap evidence.
    if steps < n + 12 and reached >= steps - 2:
        return {"trapped": False, "note": "tab cap reached; focus kept moving"}

    if last.get("modal"):
        page.keyboard.press("Escape")
        page.wait_for_timeout(300)
        escaped = page.evaluate(
            """() => !document.activeElement ||
               !document.activeElement.closest(
                   '[role=dialog],dialog,[aria-modal=true]')"""
        )
        if escaped:
            return {"trapped": False}
    return {"trapped": True, "unreachable_focusables": missing,
            "tabbable_total": n}


def discover_product_url(page, base: str):
    """Find a product page URL. Shopify exposes /products.json — try it first,
    then fall back to DOM scraping."""
    try:
        resp = page.request.get(base.rstrip("/") + "/products.json?limit=1")
        if resp.ok:
            data = resp.json()
            products = data.get("products") or []
            if products:
                handle = products[0].get("handle")
                if handle:
                    return base.rstrip("/") + "/products/" + handle
    except Exception:
        pass
    # WooCommerce Store API fallback
    try:
        resp = page.request.get(base.rstrip("/") + "/wp-json/wc/store/v1/products?per_page=1")
        if resp.ok:
            data = resp.json()
            if data:
                permalink = data[0].get("permalink")
                if permalink:
                    return permalink
    except Exception:
        pass
    href = page.evaluate(
        """() => {
            const a = document.querySelector('a[href*="/products/"]');
            return a ? a.getAttribute('href') : null;
        }"""
    )
    return urljoin(base, href) if href else None


CONSENT_ACCEPT_SELECTORS = [
    "#onetrust-accept-btn-handler", "#onetrust-reject-all-handler",
    "button#CybotCookiebotDialogBodyLevelButtonAccept",
    "button#CybotCookiebotDialogBodyLevelButtonLevelOptinAllowall",
    "button.usercentrics-allow-all-btn", "button#usercentrics-root button",
    "button.didomi-continue-without-agreeing",
    "#usercentrics-root [data-testid='uc-accept-all-button']",
    "#usercentrics-root button.consent-button",
    "button[aria-label*='Accept' i]", "button[aria-label*='Allow all' i]",
    ".cm-btn-accept", "button.cc-accept", "#didomi-notice-agree-button",
]

CONSENT_BANNER_SELECTORS = [
    '#onetrust-consent-sdk', '#CybotCookiebotDialog',
    '#usercentrics-root', '.cc-window', '#didomi-host',
    '[class*="cookie-banner"]', '[id*="cookie-banner"]',
    'shopify-pc-consent', 'privacy-banner',
]

MARKETING_POPUP_SELECTORS = [
    ".klaviyo-modal", ".klaviyo-close-form", ".privy-modal",
    "[class*='popup-modal']", ".attentive_overlay",
    "#attentive_creative", ".yotpo-prompt",
]


def _try_click_selectors(page, selectors, timeout=400) -> bool:
    for sel in selectors:
        try:
            loc = page.locator(sel).first
            if loc.count() and loc.is_visible():
                loc.click(timeout=timeout)
                return True
        except Exception:
            continue
    return False


def dismiss_consent_banners(page):
    """Click real accept buttons first (keeps CMP state consistent and avoids
    scroll-locks), then remove leftover banners/popups and restore any
    scroll-lock or aria-hidden/inert the CMP put on page content."""
    try:
        _try_click_selectors(page, CONSENT_ACCEPT_SELECTORS)
        page.wait_for_timeout(400)
    except Exception:
        pass
    try:
        page.evaluate(
            """(sels) => {
                const all = sels.join(',');
                document.querySelectorAll(all).forEach(el => el.remove());
                // restore scroll + a11y state CMPs may have locked
                document.documentElement.style.overflow = '';
                document.body.style.overflow = '';
                // CMPs lock the page by aria-hiding/inert-ing BODY'S
                // children - only strip there. Decorative icons deeper in
                // the tree are correctly aria-hidden and must stay that way.
                const CMP = '#onetrust-consent-sdk,#CybotCookiebotDialog,' +
                            '#usercentrics-root,#didomi-host';
                [...document.body.children].forEach(el => {
                    if (el.matches(CMP)) return;
                    el.removeAttribute('aria-hidden');
                    el.removeAttribute('inert');
                });
            }""",
            CONSENT_BANNER_SELECTORS,
        )
    except Exception:
        pass


def dismiss_marketing_popups(page):
    """Close newsletter/discount modals (Klaviyo, Privy, Attentive) that fire
    seconds after load on DTC Shopify stores and pollute axe results."""
    try:
        page.keyboard.press("Escape")
        page.wait_for_timeout(300)
        page.evaluate(
            """(sels) => {
                document.querySelectorAll(sels.join(',')).forEach(el => {
                    const cs = getComputedStyle(el);
                    const positioned = cs.position === 'fixed' ||
                                       cs.position === 'absolute';
                    const z = parseInt(cs.zIndex || '0', 10);
                    // only touch real overlays - never in-flow content
                    if (!positioned || z < 50) return;
                    const close = el.querySelector(
                        'button[class*="close"], [aria-label*="close" i], .klaviyo-close-form button');
                    if (close) { try { close.click(); } catch(e) {} }
                    else el.remove();
                });
            }""",
            MARKETING_POPUP_SELECTORS,
        )
    except Exception:
        pass


def add_first_product_to_cart(page, base: str) -> bool:
    """Shopify only: add an in-stock variant via /cart/add.js so the cart page
    and drawer reflect a real shopper session. Tries up to 5 products;
    falls back to /products/{handle}.js which always exposes availability."""
    base = base.rstrip("/")
    try:
        resp = page.request.get(base + "/products.json?limit=5")
        if not _json_ok(resp):
            return False
        products = resp.json().get("products") or []
        for product in products[:5]:
            handle = product.get("handle")
            for v in product.get("variants", []):
                if v.get("available"):
                    add = page.request.post(
                        base + "/cart/add.js",
                        data={"id": v["id"], "quantity": 1},
                        headers={"Content-Type": "application/x-www-form-urlencoded"},
                    )
                    if add.ok:
                        return True
            # availability flag may be missing - try the product endpoint
            if handle:
                try:
                    pj = page.request.get(f"{base}/products/{handle}.js")
                    if pj.ok:
                        pdata = pj.json()
                        for var in pdata.get("variants", []):
                            if var.get("available", True):
                                vid = var.get("id")
                                if vid:
                                    add = page.request.post(
                                        base + "/cart/add.js",
                                        data={"id": vid, "quantity": 1},
                                        headers={"Content-Type": "application/x-www-form-urlencoded"},
                                    )
                                    if add.ok:
                                        return True
                                break
                except Exception:
                    continue
    except Exception:
        pass
    return False


def _looks_like_password_page(page) -> bool:
    try:
        if "/password" in page.url:
            return True
        # Shopify serves the password template at the root URL on many themes
        return page.locator("form[action*='/password']").count() > 0
    except Exception:
        return False


def _looks_like_bot_challenge(page) -> bool:
    """Cloudflare/other interstitials served with HTTP 200."""
    try:
        title = (page.title() or "").lower()
        if any(s in title for s in ("just a moment", "attention required",
                                    "access denied", "verify you are human",
                                    "checking your browser")):
            return True
        return page.locator("#challenge-form, .cf-challenge, #cf-please-wait")\
            .count() > 0
    except Exception:
        return False


_TRANSIENT_MARKERS = ("timeout", "timed out", "net::err", "target closed",
                      "execution context", "navigation", "crash", "socket",
                      "econnrefused", "econnreset", "disconnected")


def _is_transient(error: str) -> bool:
    e = error.lower()
    return any(m in e for m in _TRANSIENT_MARKERS)


def scan_url(page, url: str, _retried: bool = False) -> PageResult:
    result = PageResult(url=url)
    try:
        response = page.goto(url, wait_until="domcontentloaded", timeout=45000)
        if response is not None and response.status >= 400:
            result.error = f"HTTP {response.status}"
            return result
        if _looks_like_password_page(page):
            result.error = "store behind password page"
            return result
        if _looks_like_bot_challenge(page):
            result.error = "bot challenge - not scanned"
            return result
        try:
            page.wait_for_load_state("networkidle", timeout=8000)
        except Exception:
            pass
        # Marketing popups (Klaviyo/Privy '10% off') fire ~5-8s after load on
        # DTC Shopify stores - give home/PDP time, then dismiss everything.
        path = urlparse(url).path
        page.wait_for_timeout(6000 if path in ("", "/") or "/products/" in path
                              or "/product/" in path else 1500)
        dismiss_consent_banners(page)
        dismiss_marketing_popups(page)
        page.wait_for_timeout(500)

        # Anti-tamper scripts (seen on Stussy) nuke the document when they
        # detect DOM removal - documentElement goes null and every later
        # evaluate dies. If that happened, reload and scan without further
        # dismissal: banner noise beats a total page failure.
        dom_nuked = not _dom_alive(page)
        if dom_nuked:
            page.reload(wait_until="domcontentloaded", timeout=45000)
            try:
                page.wait_for_load_state("networkidle", timeout=8000)
            except Exception:
                pass
            page.wait_for_timeout(4000)
        result.overlays = detect_overlays(page)

        # Re-check right before axe: managed challenges and late-firing
        # popups can appear after the initial checks. Skip dismissal if the
        # DOM was nuked and reloaded - removing nodes again would just
        # re-trigger the anti-tamper wipe.
        if _looks_like_bot_challenge(page):
            result.error = "bot challenge - not scanned"
            return result
        if not dom_nuked:
            dismiss_marketing_popups(page)

        axe = run_axe(page)
        for v in axe.get("violations", []):
            all_nodes = v.get("nodes", [])
            result.violations.append(
                Violation(
                    page=url,
                    rule_id=v["id"],
                    impact=v.get("impact") or "unknown",
                    description=v.get("description", ""),
                    wcag=v.get("tags", []),
                    total_nodes=len(all_nodes),
                    nodes=[
                        {
                            "target": n.get("target"),
                            "html": (n.get("html") or "")[:200],
                            "failureSummary": (n.get("failureSummary") or "")[:300],
                        }
                        for n in all_nodes[:10]
                    ],
                )
            )
        result.passes = len(axe.get("passes", []))
        result.incomplete = len(axe.get("incomplete", []))
        result.inapplicable = len(axe.get("inapplicable", []))
        # axe "incomplete" = could not decide pass/fail (needs human review).
        # Keep the rule ids so the report can flag them instead of hiding
        # the blind spot - color-contrast over images is the classic case.
        result.incomplete_rules = [
            {"rule_id": v.get("id", ""), "impact": v.get("impact") or "unknown",
             "description": (v.get("description") or "")[:160],
             "nodes": len(v.get("nodes", []))}
            for v in axe.get("incomplete", [])
        ][:20]

        if any(k in urlparse(url).path for k in ("cart", "checkout")):
            kt = keyboard_trap_check(page)
            if kt["trapped"]:
                unreachable = kt.get("unreachable_focusables", "?")
                result.violations.append(
                    Violation(
                        page=url,
                        rule_id="keyboard-trap",
                        impact="critical",
                        description=(f"Keyboard trap suspected - {unreachable} of "
                                     f"{kt.get('tabbable_total', '?')} tabbable elements "
                                     f"unreachable via Tab (WCAG 2.1.2 No Keyboard Trap). "
                                     f"Verify with --headed before outreach."),
                        wcag=["wcag2a", "wcag212"],
                        total_nodes=1,
                        nodes=[{"target": [], "html": "", "failureSummary": ""}],
                    )
                )
    except Exception as e:
        result.error = str(e)[:300]
    # One retry on transient failures (timeouts, dropped connections,
    # renderer crashes). HTTP errors and bot/password pages return early
    # above and are never retried - retrying those just wastes time.
    if result.error and not _retried and _is_transient(result.error):
        page.wait_for_timeout(2000)
        return scan_url(page, url, _retried=True)
    return result


def summarize(results: list) -> dict:
    by_impact = {"critical": 0, "serious": 0, "moderate": 0, "minor": 0}
    by_rule = {}
    total_nodes = 0
    for r in results:
        for v in r.violations:
            count = v.total_nodes or len(v.nodes) or 1
            by_impact[v.impact if v.impact in by_impact else "minor"] += count
            by_rule[v.rule_id] = by_rule.get(v.rule_id, 0) + count
            total_nodes += count
    # Aggregate axe "needs review" rules across pages - these are the
    # automated blind spots a paid audit must cover manually.
    review = {}
    for r in results:
        for ir in r.incomplete_rules:
            rid = ir["rule_id"]
            if rid not in review:
                review[rid] = {"rule_id": rid, "impact": ir["impact"],
                               "description": ir["description"],
                               "nodes": 0, "pages": set()}
            review[rid]["nodes"] += ir["nodes"]
            review[rid]["pages"].add(r.url)
    needs_review = sorted(
        ({**v, "pages": len(v["pages"])} for v in review.values()),
        key=lambda x: -x["nodes"])[:15]

    return {
        "pages_scanned": len(results),
        "pages_with_errors": sum(1 for r in results if r.error),
        "total_violations": total_nodes,
        "by_impact": by_impact,
        "top_rules": sorted(by_rule.items(), key=lambda x: -x[1])[:15],
        "overlays_detected": sorted({o for r in results for o in r.overlays}),
        "needs_review": needs_review,
    }


def report_meta(page=None) -> dict:
    return {
        "scanned_at_utc": datetime.now(timezone.utc).isoformat(),
        "scanner": "truzot-ada-scan 1.0.0",
        "axe_version": AXE_VERSION,
        "standard": "WCAG 2.2 AA (automated subset)",
        "viewport": "1366x900",
        "locale": "en-US",
        "coverage_note": ("How this scan works: automated axe-core WCAG 2.2 "
                          "checks plus keyboard-trap detection on the pages "
                          "listed below. What automation misses: roughly "
                          "50-70% of WCAG criteria need manual keyboard and "
                          "screen-reader testing - we flag that honestly "
                          "instead of overclaiming coverage like overlay "
                          "widgets do."),
    }


def write_html_report(results: list, summary: dict, out: Path,
                      meta: dict | None = None, store: dict | None = None,
                      ref: str = ""):
    meta = meta or report_meta()
    esc = html_mod.escape
    store_name = esc((store or {}).get("store") or "")
    store_url = esc((store or {}).get("url") or "")

    # Per-rule totals so '312 instances' reconciles with the table.
    rule_totals = {}
    rows = []
    for r in results:
        for v in r.violations:
            rule_totals[v.rule_id] = rule_totals.get(v.rule_id, 0) + (
                v.total_nodes or len(v.nodes) or 1)
            for n in v.nodes[:5]:
                tgt = n.get("target")
                tgt_str = tgt[0] if isinstance(tgt, list) and tgt else str(tgt)
                desc = esc(v.description[:120])
                rows.append(
                    f"<tr class='{esc(v.impact)}'><td>{esc(v.impact)}</td>"
                    f"<td><code>{esc(v.rule_id)}</code></td>"
                    f"<td>{desc}</td>"
                    f"<td><code>{esc(str(tgt_str)[:80])}</code></td>"
                    f"<td>{esc(r.url)}</td></tr>"
                )

    # Plain-English top issues for a merchant reader, with the shopper
    # impact spelled out for the rules that block real purchases.
    IMPACT = {
        "button-name": "screen readers announce these buttons as nothing",
        "label": "checkout/signup forms are unusable for screen-reader shoppers",
        "keyboard-trap": "keyboard users can get trapped and can't check out",
        "color-contrast": "low-vision shoppers can't read this text",
        "link-name": "screen-reader users hear 'link' with no destination",
        "target-size": "mobile shoppers can't tap these accurately",
        "select-name": "dropdowns have no label for assistive tech",
        "image-alt": "product images convey no information to screen readers",
    }
    top3 = summary.get("top_rules", [])[:3]
    top_txt = "; ".join(
        f"{rule_label(rid)} ({cnt})"
        + (f" - {IMPACT[rid]}" if rid in IMPACT else "")
        for rid, cnt in top3) or "none"
    scanned_pages = [r for r in results if not r.error]
    scanned_date = meta["scanned_at_utc"][:10]

    # Rule | total instances reconciliation table (counts appear once here,
    # not repeated on every example row).
    totals_rows = "".join(
        f"<tr><td><code>{esc(rid)}</code></td><td>{cnt}</td></tr>"
        for rid, cnt in sorted(rule_totals.items(), key=lambda x: -x[1])
    )

    # axe "incomplete" items: the engine could not decide pass/fail. These
    # are real blind spots (color-contrast over images/gradients is the
    # classic case) - surface them so the report doesn't overclaim coverage.
    review_rows = "".join(
        f"<tr><td><code>{esc(ir['rule_id'])}</code></td>"
        f"<td>{esc(ir['impact'])}</td>"
        f"<td>{esc(ir['description'])}</td>"
        f"<td class=num>{ir['nodes']}</td>"
        f"<td class=num>{ir['pages']}</td></tr>"
        for ir in summary.get("needs_review", [])
    )
    review_section = (
        f"<h2>Needs manual review</h2>"
        f"<p class=meta>axe-core could not automatically determine pass/fail "
        f"for these rules - they are <b>not counted</b> in the violation "
        f"totals above but may contain real issues. A paid audit covers them "
        f"with manual keyboard and screen-reader testing.</p>"
        f"<table><tr><th>Rule</th><th>Impact</th><th>Description</th>"
        f"<th>Instances</th><th>Pages</th></tr>{review_rows}</table>"
        if review_rows else ""
    )

    title_store = f" - {store_name}" if store_name else ""
    og_name = (store or {}).get("store") or "your store"
    og_count = f"{summary['total_violations']:,}" if summary.get("total_violations") else None
    og_desc = (
        f"{og_count} WCAG 2.2 violations found on {og_name}. Plain-English "
        f"report + free video walkthrough - truzot.com"
        if og_count else
        f"WCAG 2.2 accessibility scan of {og_name}. Plain-English report + "
        f"free video walkthrough - truzot.com"
    )
    og_meta = (
        f'<meta property="og:title" content="{esc(og_name)} accessibility scan">\n'
        f'<meta property="og:description" content="{esc(og_desc)}">\n'
        f'<meta property="og:url" content="https://www.truzot.com/ada-report/{out.stem}.html">\n'
        f'<meta property="og:image" content="https://www.truzot.com/og-ada.png">\n'
        f'<meta name="twitter:card" content="summary_large_image">\n'
        f'<meta name="twitter:title" content="{esc(og_name)} accessibility scan">\n'
        f'<meta name="twitter:description" content="{esc(og_desc)}">\n'
    )
    slug_q = ref or ""
    vid_mail = (f"mailto:hello@truzot.com?subject=Video%20walkthrough%20request"
                f"%20-%20{slug_q}" if slug_q else
                "mailto:hello@truzot.com?subject=Video%20walkthrough%20request")
    chk_mail = (f"mailto:hello@truzot.com?subject=Top-5%20fix%20checklist"
                f"%20-%20{slug_q}" if slug_q else
                "mailto:hello@truzot.com?subject=Top-5%20fix%20checklist")
    sued = (store or {}).get("case") or ""
    sued_case = sued.split(".")[0] if sued else ""
    sued_html = (
        f'<div class=sued-banner><b>ADA complaint on file:</b> {esc(sued_case)}.'
        f' If you are addressing this complaint, documented code fixes plus a'
        f' dated remediation record is the path courts recognize. Reply for a'
        f' free walkthrough of what is actually broken.</div>'
        if sued else ""
    )
    html_doc = f"""<!doctype html><html><head><meta charset=utf-8>
<meta name="viewport" content="width=device-width, initial-scale=1">
{og_meta}<meta name="robots" content="noindex, nofollow, noarchive">
<title>Accessibility scan{esc(title_store)}</title><style>
body{{font-family:system-ui;max-width:1100px;margin:2rem auto;padding:0 1rem;color:#1a1a1a}}
table{{border-collapse:collapse;width:100%;font-size:13px}}
td,th{{border:1px solid #ddd;padding:6px 8px;text-align:left;vertical-align:top}}
td.num{{text-align:right;font-variant-numeric:tabular-nums}}
.critical td{{background:#fee2e2}}.serious td{{background:#fef3c7}}
.moderate td{{background:#fef9c3}}.minor td{{background:#f0fdf4}}
h1{{font-size:1.6rem}} .meta{{color:#666;font-size:.9rem}}
.notice{{background:#fef9c3;border:1px solid #fde68a;padding:.75rem 1rem;
border-radius:.5rem;font-size:.85rem;margin:1rem 0}}
.summary{{background:#f0fdf4;border:1px solid #bbf7d0;padding:1rem 1.25rem;
border-radius:.5rem;margin:1rem 0}}
.cta{{display:inline-block;background:#65a30d;color:#fff;padding:.7rem 1.4rem;
border-radius:.5rem;text-decoration:none;font-weight:600;margin:.5rem 0}}
.cta-top{{background:#f0fdf4;border:1px solid #bbf7d0;border-radius:.6rem;
padding:.9rem 1.1rem;margin:1rem 0}}
.cta-top p{{margin:.15rem 0}}
.steps{{display:flex;gap:.75rem;flex-wrap:wrap;margin:.75rem 0}}
.step{{flex:1;min-width:140px;background:#fafafa;border:1px solid #e5e5e5;
border-radius:.5rem;padding:.6rem .8rem;font-size:.82rem}}
.step b{{display:block;font-size:.85rem;margin-bottom:.15rem}}
.sued-banner{{background:#fef2f2;border:1px solid #fecaca;color:#7f1d1d;
border-radius:.6rem;padding:.8rem 1rem;font-size:.88rem;margin:1rem 0}}
.stickybar{{position:fixed;left:0;right:0;bottom:0;background:#fff;
border-top:1px solid #ddd;padding:.6rem 1rem;text-align:center;
font-size:.85rem;z-index:99;box-shadow:0 -2px 8px rgba(0,0,0,.08)}}
.stickybar a{{display:inline-block;background:#65a30d;color:#fff;padding:.5rem 1.1rem;
border-radius:.4rem;text-decoration:none;font-weight:600;margin-left:.5rem}}
.brand{{margin-top:2.5rem;padding-top:1rem;border-top:1px solid #ddd;
font-size:.8rem;color:#888}}
</style></head><body>
<h1>Accessibility scan{title_store}</h1>
{sued_html}
<p class=meta>
{store_name}{' - ' if store_name and store_url else ''}{store_url} &middot;
Prepared by <b>Truzot Accessibility</b> &middot; {esc(scanned_date)} &middot;
<a href="mailto:hello@truzot.com?subject=ADA%20scan%20follow-up">hello@truzot.com</a>
</p>
<div class=summary>
<b>What we found:</b> {summary['total_violations']} WCAG 2.2 violation
instances across {len(scanned_pages)} pages
({summary.get('pages_with_errors', 0)} failed to load).
<b>Top issues hitting real shoppers:</b> {esc(top_txt)}.
For a screen-reader shopper, issues like missing alt text and unlabeled
buttons mean product names and prices may be announced as "image" or skipped
entirely.
</div>
<div class=cta-top>
<p><b>See the exact breakage first - free.</b> We record a 2-minute video
walkthrough of your top 3 checkout barriers (cart, forms, keyboard traps)
and send the plain-English fix list. No payment, no obligation.</p>
<p><a class=cta href="{vid_mail}">Get my free video walkthrough</a>
<a class=cta href="{chk_mail}" style="background:#fff;color:#65a30d;border:1px solid #65a30d">Free top-5 fix checklist</a></p>
<p class=meta>Questions, or want this private scan removed? Reply to
<a href="mailto:hello@truzot.com">hello@truzot.com</a> - we delete scans on
request within 24 hours.</p>
</div>
<div class=steps>
<div class=step><b>1 · Video walkthrough</b>Free 2-minute clip of your top checkout barriers, recorded on your actual store.</div>
<div class=step><b>2 · Scoped fix list</b>Every issue mapped to the exact theme file, prioritized by legal and revenue risk.</div>
<div class=step><b>3 · Documented remediation</b>Dated fix record you can hand to counsel or your developer.</div>
</div>
<div class=notice>{esc(meta['coverage_note'])} Counts are violation
<b>instances across {len(scanned_pages)} pages</b> - the same site-wide issue
(e.g. a header contrast bug) is counted once per page it appears on. The
table shows up to 5 example elements per rule; the Violations by rule table
above shows the true total per rule.</div>
<p class=meta>
Scanned: {esc(meta['scanned_at_utc'])} UTC &middot;
Scanner: {esc(meta['scanner'])} &middot;
axe-core: {esc(str(meta.get('axe_version', 'n/a')))} &middot;
Viewport: {esc(meta['viewport'])} &middot; Locale: {esc(meta['locale'])}
</p>
<p class=meta>{summary['pages_scanned']} pages attempted -
overlays detected: {esc(', '.join(summary['overlays_detected']) or 'none')}</p>
<h2>Violations by rule</h2>
<table><tr><th>Rule</th><th>Total instances</th></tr>
{totals_rows}
</table>
{review_section}
<h2>Example elements (first 5 per rule)</h2>
<table><tr><th>Impact</th><th>Rule</th><th>Description</th><th>Example element</th><th>Page</th></tr>
{''.join(rows)}
</table>
<p><a class=cta href="{vid_mail}">Get my free video walkthrough</a>
<a class=cta href="{chk_mail}" style="background:#fff;color:#27272a;border:1px solid #ccc">Free top-5 fix checklist</a>
<a class=cta href="mailto:hello@truzot.com?subject=ADA%20questions" style="background:#fff;color:#27272a;border:1px solid #ccc">Questions? Email us</a></p>
<p class=meta>Was this report forwarded to you? Run the same free scan on
your own store - <a href="https://truzot.com/#get-scan">truzot.com</a> -
plain-English WCAG report in 24h, no signup.</p>
<div class=brand>
Truzot Accessibility - WCAG 2.2 AA code remediation for Shopify &amp;
WooCommerce. This automated report covers ~30-50% of WCAG criteria; a full
audit includes manual keyboard and screen-reader testing. We are engineers,
not lawyers - this is not legal advice.
<br><span class=meta>Private scan prepared for this store. Want it removed?
Reply to <a href="mailto:hello@truzot.com">hello@truzot.com</a> and we will
delete it within 24 hours.</span>
</div>
<div class=stickybar>Free 2-min video walkthrough of your top checkout barriers
<a class=cta href="{vid_mail}">Request it</a></div>
<script>
(function(){{
var sid='';try{{sid=sessionStorage.getItem('tz-fn');if(!sid){{sid=(crypto.randomUUID?crypto.randomUUID():(Date.now()+'-'+Math.random()));sessionStorage.setItem('tz-fn',sid);}}}}catch(e){{sid='x'+Date.now()+Math.random();}}
var slug=location.pathname.split('/').pop().replace('.html','');
function post(e,m){{try{{var p=JSON.stringify({{event:e,sessionId:sid,metadata:m||{{slug:slug}}}});if(navigator.sendBeacon){{navigator.sendBeacon('/api/track-funnel',new Blob([p],{{type:'application/json'}}));}}else{{fetch('/api/track-funnel',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:p,keepalive:true}});}}}}catch(_){{}}}}
post('ada_report_view');
var engaged=false;
function eng(k){{if(engaged)return;engaged=true;post('ada_report_engagement',{{slug:slug,kind:k}});}}
setTimeout(function(){{eng('time10s');}},10000);
window.addEventListener('scroll',function(){{if(!engaged&&window.scrollY>300)eng('scroll25');}},{{passive:true}});
document.addEventListener('click',function(e){{var a=e.target&&e.target.closest?e.target.closest('a.cta'):null;if(a){{eng('cta_click');post('ada_report_cta_click');}}}},true);
}})();
</script>
</body></html>"""
    out.write_text(html_doc, encoding="utf-8")


def proxy_config(proxy_url: str) -> dict:
    """Split user:pass@ out of the proxy URL - Chromium rejects credentials
    embedded in the server string (407 / invalid argument)."""
    p = urlparse(proxy_url if "://" in proxy_url else f"http://{proxy_url}")
    cfg = {"server": f"{p.scheme}://{p.hostname}:{p.port or 80}"}
    if p.username:
        cfg["username"] = unquote(p.username)
    if p.password:
        cfg["password"] = unquote(p.password)
    return cfg


def scan_store(browser, store: dict, out_dir: Path) -> dict:
    """Scan one store from a batch CSV row using a fresh context on a shared
    browser (much faster than relaunching Chromium per store)."""
    context = browser.new_context(
        viewport={"width": 1366, "height": 900},
        locale="en-US", timezone_id="America/New_York",
        user_agent=DESKTOP_UA,
    )
    page = context.new_page()
    # Bound every protocol call (evaluate, click, wait) so one pathological
    # page cannot hang a whole batch run indefinitely.
    page.set_default_timeout(30000)
    try:
        urls = build_url_list(store["url"], "auto", page)
        # Add a product so /cart reflects a real shopper session, not an
        # empty cart (no-op on non-Shopify stores).
        add_first_product_to_cart(page, store["url"])
        results = [scan_url(page, u) for u in urls]
        meta = report_meta(page)
    finally:
        context.close()

    summary = summarize(results)
    slug_src = re.sub(r"^https?://", "", store["url"].lower())
    slug_src = re.sub(r"^www\.", "", slug_src).split("/")[0]
    slug = store.get("slug") or re.sub(r"[^a-z0-9]+", "-", slug_src)[:80].strip("-")
    out_json = out_dir / f"{slug}.json"
    out_html = out_dir / f"{slug}.html"
    out_json.write_text(json.dumps(
        {"store": store, "summary": summary, "meta": meta,
         "pages": [{**asdict(r), "violations": [asdict(v) for v in r.violations]}
                   for r in results]}, indent=2), encoding="utf-8")
    write_html_report(results, summary, out_html, meta, store, ref=slug)

    pages_with_errors = sum(1 for r in results if r.error)
    total_pages = len(results)
    partial_errors = "; ".join(r.error for r in results if r.error)[:200]
    # Only mark scan_error when EVERY page failed - a store with 4 good pages
    # and 1 timeout still produced a usable report.
    total_failure = total_pages > 0 and pages_with_errors == total_pages

    crit = summary["by_impact"]["critical"]
    serious = summary["by_impact"]["serious"]
    return {
        **store,
        "pages": summary["pages_scanned"],
        "pages_with_errors": pages_with_errors,
        "violations": summary["total_violations"],
        "critical": crit,
        "serious": serious,
        "overlays": ",".join(summary["overlays_detected"]),
        "report_html": str(out_html),
        "report_json": str(out_json),
        "scan_error": ("TOTAL FAILURE: " + partial_errors) if total_failure else "",
        "partial_errors": "" if total_failure else partial_errors,
    }


def batch_main(args):
    """Scan every store in a CSV: url,name,email,store (header required)."""
    import csv

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    with open(args.csv, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            row = {k.strip().lower(): (v or "").strip() for k, v in row.items()}
            if row.get("url"):
                rows.append(row)

    print(f"Batch scanning {len(rows)} stores -> {out_dir}")
    if getattr(args, "limit", None):
        rows = rows[: args.limit]
        print(f"--limit: scanning first {len(rows)}")

    # Resume: skip stores whose report JSON already exists in out_dir, but
    # carry their summary forward so batch-summary.csv stays complete.
    results = []
    skipped_resume = 0
    todo = []
    for store in rows:
        url = store["url"] if store["url"].startswith("http") else "https://" + store["url"]
        slug_src = re.sub(r"^https?://", "", url.lower())
        slug_src = re.sub(r"^www\.", "", slug_src).split("/")[0]
        slug = (store.get("slug") or
                re.sub(r"[^a-z0-9]+", "-", slug_src)[:80].strip("-"))
        existing = out_dir / f"{slug}.json"
        if existing.exists():
            try:
                prev = json.loads(existing.read_text(encoding="utf-8"))
                s = prev.get("summary", {})
                # Only carry forward usable scans - a JSON written during a
                # total failure must be retried, not skipped forever.
                usable = (s.get("pages_scanned", 0)
                          - s.get("pages_with_errors", 0))
                if usable < 3:
                    todo.append(store)
                    continue
                bi = s.get("by_impact", {})
                store["url"] = url
                results.append({
                    **store, "url": url,
                    "pages": s.get("pages_scanned", 0),
                    "pages_with_errors": s.get("pages_with_errors", 0),
                    "violations": s.get("total_violations", 0),
                    "critical": bi.get("critical", 0),
                    "serious": bi.get("serious", 0),
                    "overlays": ",".join(s.get("overlays_detected", [])),
                    "report_html": str(out_dir / f"{slug}.html"),
                    "report_json": str(existing),
                    "scan_error": "",
                    "partial_errors": "",
                })
                skipped_resume += 1
            except Exception:
                todo.append(store)
            continue
        todo.append(store)
    if skipped_resume:
        print(f"Resuming: {skipped_resume} already scanned, {len(todo)} to go")

    fields = ["url", "name", "email", "store", "pages", "pages_with_errors",
              "violations", "critical", "serious", "overlays",
              "report_html", "report_json", "scan_error", "partial_errors"]

    def write_summary():
        # Always write whatever completed - a crashed/killed run must not
        # lose hours of finished scans. Safe to call more than once.
        try:
            with open(out_dir / "batch-summary.csv", "w", newline="",
                      encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
                w.writeheader()
                for r in sorted(results, key=lambda x: -(x.get("violations") or 0)):
                    w.writerow(r)
        except Exception as e:
            print(f"WARNING: could not write batch-summary.csv: {e}")

    try:
        with sync_playwright() as p:
            launch_kwargs = {"headless": True}
            if getattr(args, "proxy", None):
                launch_kwargs["proxy"] = proxy_config(args.proxy)
            browser = p.chromium.launch(**launch_kwargs)
            try:
                for i, store in enumerate(todo, 1):
                    url = store["url"] if store["url"].startswith("http") else "https://" + store["url"]
                    store["url"] = url
                    print(f"[{i}/{len(todo)}] {url} ...", flush=True)
                    try:
                        results.append(scan_store(browser, store, out_dir))
                    except Exception as e:
                        results.append({**store, "scan_error": ("TOTAL FAILURE: " + str(e))[:200]})
                    # Jittered pacing - a metronomic 2s interval is itself a
                    # bot signature for Shopify's edge protection.
                    time.sleep(random.uniform(1.5, 3.5))
            finally:
                browser.close()
    finally:
        write_summary()

    ok = [r for r in results if not r.get("scan_error")]
    print(f"\nDone: {len(ok)}/{len(results)} scanned, "
          f"{sum(r.get('violations', 0) for r in ok)} total violations")
    print(f"Summary: {out_dir / 'batch-summary.csv'}")


def main():
    ap = argparse.ArgumentParser(description="ADA/WCAG scanner for e-commerce stores")
    ap.add_argument("url", nargs="?", help="Store base URL (single-scan mode)")
    ap.add_argument("--csv", help="CSV of stores for batch mode (url,name,email,store)")
    ap.add_argument("--pages", default="auto",
                    help="'auto' or comma-separated paths (single-scan mode)")
    ap.add_argument("--out", default="ada-report", help="Output basename or dir")
    ap.add_argument("--headed", action="store_true")
    ap.add_argument("--limit", type=int, default=None,
                    help="Batch mode: scan at most N stores")
    ap.add_argument("--confirm-trap", action="store_true",
                    help="Mark keyboard-trap findings as manually verified "
                         "(run with --headed and check the cart flow first)")
    ap.add_argument("--proxy", default=None,
                    help="HTTP/SOCKS proxy, e.g. http://user:pass@host:port "
                         "(use a US residential proxy - datacenter IPs get "
                         "bot-challenged by Shopify stores)")
    args = ap.parse_args()

    if args.csv:
        batch_main(args)
        return
    if not args.url:
        ap.error("provide a URL or --csv")

    # Normalize bare domains - add_first_product_to_cart and platform
    # detection both need a scheme.
    args.url = args.url if args.url.startswith("http") else "https://" + args.url

    with sync_playwright() as p:
        launch_kwargs = {"headless": not args.headed}
        if args.proxy:
            launch_kwargs["proxy"] = proxy_config(args.proxy)
        browser = p.chromium.launch(**launch_kwargs)
        context = browser.new_context(
            viewport={"width": 1366, "height": 900},
            locale="en-US", timezone_id="America/New_York",
            user_agent=DESKTOP_UA,
        )
        page = context.new_page()
        urls = build_url_list(args.url, args.pages, page)
        add_first_product_to_cart(page, args.url)
        print(f"Scanning {len(urls)} pages on {args.url}...")
        results = [scan_url(page, u) for u in urls]
        meta = report_meta(page)
        if args.confirm_trap:
            if not args.headed:
                print("NOTE: --confirm-trap without --headed - only set this "
                      "after manually verifying the cart flow in a headed run.")
            meta["trap_verified"] = True
        browser.close()

    for r in results:
        status = f"{len(r.violations)} violation groups" if not r.error else f"ERROR: {r.error}"
        ov = f" [overlays: {', '.join(r.overlays)}]" if r.overlays else ""
        print(f"  {r.url}: {status}{ov}")

    summary = summarize(results)
    out_json = Path(f"{args.out}.json")
    out_html = Path(f"{args.out}.html")
    out_json.write_text(json.dumps(
        {"summary": summary, "meta": meta,
         "pages": [{**asdict(r), "violations": [asdict(v) for v in r.violations]}
                   for r in results]}, indent=2), encoding="utf-8")
    store_meta = {"url": args.url, "store": urlparse(args.url).netloc}
    _dom = re.sub(r"^www\.", "", urlparse(args.url).netloc.lower())
    _ref = re.sub(r"[^a-z0-9]+", "-", _dom)[:80].strip("-")
    write_html_report(results, summary, out_html, meta, store_meta, ref=_ref)

    print(f"\n{summary['total_violations']} violations across {summary['pages_scanned']} pages")
    print(f"Overlays detected: {', '.join(summary['overlays_detected']) or 'none'}")
    print(f"Reports: {out_json} , {out_html}")
    if summary["total_violations"]:
        sys.exit(2)


if __name__ == "__main__":
    main()
