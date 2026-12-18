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
import re
import sys
import time
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlparse

from playwright.sync_api import sync_playwright

AXE_PATH = Path(__file__).parent / "axe.min.js"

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
    error: str | None = None
    overlays: list = field(default_factory=list)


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
    page.add_script_tag(path=str(AXE_PATH))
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


def keyboard_trap_check(page, max_tabs: int = 80) -> dict:
    """Tab through the page; flag if focus gets stuck in a loop.

    Stamps a unique data attribute on each focused element so identical
    buttons (same class/text, e.g. repeated 'Add to cart') don't false-
    positive. If focus loops inside an open ARIA dialog, presses Escape -
    correct modal containment is required by WAI-ARIA, not a violation.
    """
    page.evaluate("window.scrollTo(0,0)")
    page.keyboard.press("Tab")
    last_id = None
    repeats = 0
    modal = False
    for _ in range(max_tabs):
        info = page.evaluate(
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
        if info is None or info.get("id") is None:
            last_id, repeats, modal = None, 0, False
            page.keyboard.press("Tab")
            continue
        if info["id"] == last_id:
            repeats += 1
        else:
            repeats = 0
        last_id = info["id"]
        modal = modal or info.get("modal", False)
        if repeats >= 6:
            if modal:
                page.keyboard.press("Escape")
                page.wait_for_timeout(300)
                escaped = page.evaluate(
                    """() => !document.activeElement ||
                       !document.activeElement.closest(
                           '[role=dialog],dialog,[aria-modal=true]')"""
                )
                if escaped:
                    return {"trapped": False}
            return {"trapped": True}
        page.keyboard.press("Tab")
    return {"trapped": False}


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


def dismiss_consent_banners(page):
    """Best-effort removal of cookie/geo banners so they don't add axe noise."""
    try:
        page.evaluate(
            """() => {
                const sels = [
                    '#onetrust-consent-sdk', '#CybotCookiebotDialog',
                    '#usercentrics-root', '.cc-window', '#didomi-host',
                    '[class*="cookie-banner"]', '[id*="cookie-banner"]',
                    'shopify-pc-consent', 'privacy-banner',
                ];
                sels.forEach(s => document.querySelectorAll(s)
                    .forEach(el => el.remove()));
            }"""
        )
    except Exception:
        pass


def add_first_product_to_cart(page, base: str) -> bool:
    """Shopify only: add the first in-stock variant via /cart/add.js so the
    cart page and drawer reflect a real shopper session (empty /cart is not
    what plaintiffs test)."""
    try:
        resp = page.request.get(base.rstrip("/") + "/products.json?limit=1")
        if not _json_ok(resp):
            return False
        products = resp.json().get("products") or []
        if not products:
            return False
        for v in products[0].get("variants", []):
            if not v.get("available"):
                continue
            add = page.request.post(
                base.rstrip("/") + "/cart/add.js",
                data={"id": v["id"], "quantity": 1},
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
            return add.ok
    except Exception:
        pass
    return False


def _looks_like_password_page(page) -> bool:
    try:
        return "/password" in page.url
    except Exception:
        return False


def scan_url(page, url: str) -> PageResult:
    result = PageResult(url=url)
    try:
        response = page.goto(url, wait_until="domcontentloaded", timeout=45000)
        if response is not None and response.status >= 400:
            result.error = f"HTTP {response.status}"
            return result
        if _looks_like_password_page(page):
            result.error = "store behind password page"
            return result
        try:
            page.wait_for_load_state("networkidle", timeout=8000)
        except Exception:
            pass
        page.wait_for_timeout(1500)
        dismiss_consent_banners(page)
        result.overlays = detect_overlays(page)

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

        if any(k in urlparse(url).path for k in ("cart", "checkout")):
            kt = keyboard_trap_check(page)
            if kt["trapped"]:
                result.violations.append(
                    Violation(
                        page=url,
                        rule_id="keyboard-trap",
                        impact="critical",
                        description="Keyboard focus trapped - Tab cycles without reaching page end (WCAG 2.1.2 No Keyboard Trap)",
                        wcag=["wcag2a", "wcag212"],
                        total_nodes=1,
                        nodes=[{"target": [], "html": "", "failureSummary": ""}],
                    )
                )
    except Exception as e:
        result.error = str(e)[:300]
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
    return {
        "pages_scanned": len(results),
        "pages_with_errors": sum(1 for r in results if r.error),
        "total_violations": total_nodes,
        "by_impact": by_impact,
        "top_rules": sorted(by_rule.items(), key=lambda x: -x[1])[:15],
        "overlays_detected": sorted({o for r in results for o in r.overlays}),
    }


def report_meta(page=None) -> dict:
    meta = {
        "scanned_at_utc": datetime.now(timezone.utc).isoformat(),
        "scanner": "truzot-ada-scan 1.0.0",
        "standard": "WCAG 2.2 AA (automated subset)",
        "viewport": "1366x900",
        "locale": "en-US",
        "coverage_note": ("Automated checks cover roughly 30-50% of WCAG criteria; "
                          "manual audit required for full coverage."),
    }
    if page is not None:
        try:
            meta["axe_version"] = page.evaluate("() => axe.version")
        except Exception:
            pass
    return meta


def write_html_report(results: list, summary: dict, out: Path, meta: dict | None = None):
    meta = meta or report_meta()
    esc = html_mod.escape
    rows = []
    for r in results:
        for v in r.violations:
            for n in v.nodes[:5]:
                tgt = n.get("target")
                tgt_str = tgt[0] if isinstance(tgt, list) and tgt else str(tgt)
                desc = esc(v.description[:120])
                rows.append(
                    f"<tr class='{esc(v.impact)}'><td>{esc(v.impact)}</td>"
                    f"<td><code>{esc(v.rule_id)}</code></td>"
                    f"<td>{desc}</td><td><code>{esc(str(tgt_str)[:80])}</code></td>"
                    f"<td>{esc(r.url)}</td></tr>"
                )
    scanned_pages = [r for r in results if not r.error]
    html_doc = f"""<!doctype html><html><head><meta charset=utf-8>
<title>ADA Scan Report</title><style>
body{{font-family:system-ui;max-width:1100px;margin:2rem auto;padding:0 1rem}}
table{{border-collapse:collapse;width:100%;font-size:13px}}
td,th{{border:1px solid #ddd;padding:6px 8px;text-align:left;vertical-align:top}}
.critical td{{background:#fee2e2}}.serious td{{background:#fef3c7}}
.moderate td{{background:#fef9c3}}.minor td{{background:#f0fdf4}}
h1{{font-size:1.6rem}} .meta{{color:#666;font-size:.9rem}}
.notice{{background:#fef9c3;border:1px solid #fde68a;padding:.75rem 1rem;
border-radius:.5rem;font-size:.85rem;margin:1rem 0}}
</style></head><body>
<h1>ADA / WCAG 2.2 AA Scan Report</h1>
<p class=meta>
Scanned: {esc(meta['scanned_at_utc'])} UTC &middot;
Scanner: {esc(meta['scanner'])} &middot;
axe-core: {esc(str(meta.get('axe_version', 'n/a')))} &middot;
Viewport: {esc(meta['viewport'])} &middot; Locale: {esc(meta['locale'])}
</p>
<div class=notice>{esc(meta['coverage_note'])} Counts below are violation
<b>instances across {len(scanned_pages)} pages</b> - the same site-wide issue
(e.g. a header contrast bug) is counted once per page it appears on.</div>
<p class=meta>{summary['pages_scanned']} pages scanned
({summary.get('pages_with_errors', 0)} failed) -
{summary['total_violations']} violation instances -
overlays: {esc(', '.join(summary['overlays_detected']) or 'none detected')}</p>
<table><tr><th>Impact</th><th>Rule</th><th>Description</th><th>Element</th><th>Page</th></tr>
{''.join(rows)}
</table></body></html>"""
    out.write_text(html_doc, encoding="utf-8")


def scan_store(browser, store: dict, out_dir: Path) -> dict:
    """Scan one store from a batch CSV row using a fresh context on a shared
    browser (much faster than relaunching Chromium per store)."""
    context = browser.new_context(
        viewport={"width": 1366, "height": 900},
        locale="en-US", timezone_id="America/New_York",
    )
    page = context.new_page()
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
    write_html_report(results, summary, out_html, meta)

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
    results = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            for i, store in enumerate(rows, 1):
                url = store["url"] if store["url"].startswith("http") else "https://" + store["url"]
                store["url"] = url
                print(f"[{i}/{len(rows)}] {url} ...", flush=True)
                try:
                    results.append(scan_store(browser, store, out_dir))
                except Exception as e:
                    results.append({**store, "scan_error": ("TOTAL FAILURE: " + str(e))[:200]})
                time.sleep(2)
        finally:
            browser.close()

    fields = ["url", "name", "email", "store", "pages", "pages_with_errors",
              "violations", "critical", "serious", "overlays",
              "report_html", "report_json", "scan_error", "partial_errors"]
    with open(out_dir / "batch-summary.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in sorted(results, key=lambda x: -(x.get("violations") or 0)):
            w.writerow(r)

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
    args = ap.parse_args()

    if args.csv:
        batch_main(args)
        return
    if not args.url:
        ap.error("provide a URL or --csv")

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=not args.headed)
        context = browser.new_context(
            viewport={"width": 1366, "height": 900},
            locale="en-US", timezone_id="America/New_York",
        )
        page = context.new_page()
        urls = build_url_list(args.url, args.pages, page)
        add_first_product_to_cart(page, args.url)
        print(f"Scanning {len(urls)} pages on {args.url}...")
        results = [scan_url(page, u) for u in urls]
        meta = report_meta(page)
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
    write_html_report(results, summary, out_html, meta)

    print(f"\n{summary['total_violations']} violations across {summary['pages_scanned']} pages")
    print(f"Overlays detected: {', '.join(summary['overlays_detected']) or 'none'}")
    print(f"Reports: {out_json} , {out_html}")
    if summary["total_violations"]:
        sys.exit(2)


if __name__ == "__main__":
    main()
