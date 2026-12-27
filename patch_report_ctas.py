"""Retrofit conversion upgrades into already-published ada-report HTML files.

The scanner template (scanner/__main__.py) now emits a top CTA block, a
3-step strip, a sticky bottom bar, and a sued-defendant banner. Reports
published before that change still carry the old bottom-only CTA. This
script applies the same upgrades in-place to every *.html in the truzot
repo's public/ada-report/ dir, then the site is committed+pushed once.

Sued banners are injected only for slugs present in leads/scan-sued*.csv.

Usage: python patch_report_ctas.py [reports_dir] [--truzot-repo PATH]
"""
import argparse
import csv
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TRUZOT_REPO = ROOT.parent / "truzot"

CSS_NEW = """.cta-top{background:#f0fdf4;border:1px solid #bbf7d0;border-radius:.6rem;
padding:.9rem 1.1rem;margin:1rem 0}
.cta-top p{margin:.15rem 0}
.steps{display:flex;gap:.75rem;flex-wrap:wrap;margin:.75rem 0}
.step{flex:1;min-width:140px;background:#fafafa;border:1px solid #e5e5e5;
border-radius:.5rem;padding:.6rem .8rem;font-size:.82rem}
.step b{display:block;font-size:.85rem;margin-bottom:.15rem}
.sued-banner{background:#fef2f2;border:1px solid #fecaca;color:#7f1d1d;
border-radius:.6rem;padding:.8rem 1rem;font-size:.88rem;margin:1rem 0}
.stickybar{position:fixed;left:0;right:0;bottom:0;background:#fff;
border-top:1px solid #ddd;padding:.6rem 1rem;text-align:center;
font-size:.85rem;z-index:99;box-shadow:0 -2px 8px rgba(0,0,0,.08)}
.stickybar a{display:inline-block;background:#65a30d;color:#fff;padding:.5rem 1.1rem;
border-radius:.4rem;text-decoration:none;font-weight:600;margin-left:.5rem}
"""

OLD_CTA_RE = re.compile(
    r'<p><a class=cta href="https://book\.stripe\.com/5kQ6oIbY823ZdHS89VcQU02'
    r'([^"]*)">Fix my site . \$497 flat</a>\s*'
    r'<a class=cta href="https://buy\.stripe\.com/7sYaEYgeoaAvavGdufcQU03'
    r'([^"]*)"[^>]*>Protect my site . \$299/mo</a>\s*'
    r'<a class=cta href="mailto:hello@truzot\.com\?subject=ADA%20remediation%20quote"'
    r'[^>]*>Questions\? Email us</a></p>')


def slug_for(url: str) -> str:
    d = url.replace("https://", "").replace("http://", "").split("/")[0]
    d = d[4:] if d.startswith("www.") else d
    return d.replace(".", "-")


def sued_cases():
    """slug -> case string, from every scan-sued*.csv."""
    out = {}
    for f in ROOT.glob("leads/scan-sued*.csv"):
        for r in csv.DictReader(open(f, encoding="utf-8", errors="replace")):
            if r.get("url") and r.get("case"):
                out[slug_for(r["url"])] = r["case"]
    return out


def patch(path: Path, cases: dict):
    h = path.read_text(encoding="utf-8")
    orig = h
    ref = ""
    m = re.search(r'client_reference_id=([\w-]+)', h)
    if m:
        ref = m.group(1)
    ref_qs = f"?client_reference_id={ref}" if ref else ""

    # 1. CSS
    if ".brand{" in h and ".stickybar{" not in h:
        h = h.replace(".brand{", CSS_NEW + ".brand{", 1)

    # 2. sued banner after <h1>...</h1>
    slug = path.stem
    if slug in cases and "class=sued-banner" not in h:
        banner = (f'<div class=sued-banner><b>ADA complaint on file:</b> '
                  f'{cases[slug]}. The remediation path courts recognize is '
                  f'documented code fixes plus a dated conformance log - the '
                  f'$497 audit produces exactly that record, on a duplicate '
                  f'preview theme (your live store is never touched).</div>')
        h = re.sub(r'(</h1>)', r'\1\n' + banner, h, count=1)

    # 3. top CTA + steps after summary box close
    top_block = f"""<div class=cta-top>
<p><b>Want the fix list?</b> The $497 flat audit maps every issue to your
theme code and delivers a dated conformance log - the remediation record
that matters if a complaint lands. Fixed price, no hourly billing.</p>
<p><a class=cta href="https://book.stripe.com/5kQ6oIbY823ZdHS89VcQU02{ref_qs}">Get my fix list — $497</a>
<a class=cta href="https://buy.stripe.com/7sYaEYgeoaAvavGdufcQU03{ref_qs}" style="background:#27272a;color:#a3e635">Protect ongoing — $299/mo</a></p>
<p class=meta>$497 credited 100% toward Protection month 1 · full refund if the
audit finds nothing to fix · founding customers: first 3 brands get the audit
free for a logo + quote.</p>
</div>
<div class=steps>
<div class=step><b>1 · Audit</b>$497 flat - we remediate on a duplicate preview theme, your live store is never touched.</div>
<div class=step><b>2 · Fix list</b>Every violation mapped to the exact theme file and line, verified before publish.</div>
<div class=step><b>3 · Conformance log</b>Dated remediation record + $299/mo Protection keeps new violations from creeping back.</div>
</div>"""
    if "class=cta-top" not in h and "entirely.\n</div>" in h:
        h = h.replace("entirely.\n</div>", "entirely.\n</div>\n" + top_block, 1)

    # 4. bottom CTA copy
    new_cta = (f'<p><a class=cta href="https://book.stripe.com/'
               f'5kQ6oIbY823ZdHS89VcQU02{ref_qs}">Get my fix list — $497</a>\n'
               f'<a class=cta href="https://buy.stripe.com/'
               f'7sYaEYgeoaAvavGdufcQU03{ref_qs}" style="background:#27272a;'
               f'color:#a3e635">Protect ongoing — $299/mo</a>\n'
               f'<a class=cta href="mailto:hello@truzot.com?subject=ADA%20'
               f'remediation%20quote" style="background:#fff;color:#27272a;'
               f'border:1px solid #ccc">Questions? Email us</a></p>')
    h, n = OLD_CTA_RE.subn(new_cta, h)
    if n == 0:
        # already-new copy or different variant; still ensure sticky bar
        pass

    # 5. sticky bar before </body>
    if "stickybar" not in h.split("</style>")[0] and "class=stickybar" not in h:
        sticky = (f'<div class=stickybar>$497 flat audit - fix list + dated '
                  f'conformance log\n<a href="https://book.stripe.com/'
                  f'5kQ6oIbY823ZdHS89VcQU02{ref_qs}">Get my fix list</a></div>\n')
        h = h.replace("</body></html>", sticky + "</body></html>")

    if h != orig:
        path.write_text(h, encoding="utf-8")
        return "patched"
    return "nochange"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("reports_dir", nargs="?", default="reports")
    ap.add_argument("--truzot-repo", default=str(TRUZOT_REPO))
    args = ap.parse_args()
    target = Path(args.truzot_repo) / "public" / "ada-report"
    if not target.is_dir():
        sys.exit(f"no report dir at {target}")
    cases = sued_cases()
    stats = {"patched": 0, "already-patched": 0, "nochange": 0}
    sued_n = 0
    for f in sorted(target.glob("*.html")):
        r = patch(f, cases)
        stats[r] += 1
        if f.stem in cases:
            sued_n += 1
    print(stats, "| sued banners available:", sued_n)


if __name__ == "__main__":
    main()
