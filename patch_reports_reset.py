"""One-shot reset patch for all published ADA report pages.

Transforms every public/ada-report/*.html in the truzot repo:
- robots meta -> noindex, nofollow, noarchive (insert if missing)
- Stripe checkout CTAs removed -> conversation-first mailto CTAs
- founding-customer line removed
- sued banner de-hyped
- privacy/removal note added to footer brand block
- og:description stripped of price pitch

Run from repo root:  python patch_reports_reset.py
"""
import re
import sys
from pathlib import Path

TRUZOT_PUBLIC = Path(r"C:\Users\welcome\Desktop\truzot\public\ada-report")


def mailto(slug, subject):
    return (f'mailto:hello@truzot.com?subject='
            f'{subject.replace(" ", "%20")}%20-%20{slug}')


def patch(html: str, slug: str) -> str:
    # 1. robots meta
    if 'name="robots"' in html:
        html = re.sub(
            r'<meta name="robots" content="[^"]*">',
            '<meta name="robots" content="noindex, nofollow, noarchive">',
            html, count=1)
    else:
        html = html.replace(
            '<meta charset=utf-8>',
            '<meta charset=utf-8>\n'
            '<meta name="robots" content="noindex, nofollow, noarchive">',
            1)

    # 2. og/twitter description: strip price pitch
    html = html.replace("Plain-English report + $497 flat fix audit - truzot.com",
                        "Plain-English report + free video walkthrough - truzot.com")
    html = html.replace("Plain-English report + fix audit - truzot.com",
                        "Plain-English report + free video walkthrough - truzot.com")

    # 3. cta-top block -> conversation-first
    cta_top = (
        '<div class=cta-top>\n'
        '<p><b>See the exact breakage first - free.</b> We record a 2-minute '
        'video walkthrough of your top 3 checkout barriers (cart, forms, '
        'keyboard traps) and send the plain-English fix list. No payment, no '
        'obligation.</p>\n'
        f'<p><a class=cta href="{mailto(slug, "Video walkthrough request")}">'
        'Get my free video walkthrough</a>\n'
        f'<a class=cta href="{mailto(slug, "Top-5 fix checklist")}" '
        'style="background:#fff;color:#65a30d;border:1px solid #65a30d">'
        'Free top-5 fix checklist</a></p>\n'
        '<p class=meta>Questions, or want this private scan removed? Reply to '
        '<a href="mailto:hello@truzot.com">hello@truzot.com</a> - we delete '
        'scans on request within 24 hours.</p>\n'
        '</div>')
    html = re.sub(r'<div class=cta-top>.*?</div>', cta_top, html,
                  count=1, flags=re.S)

    # 4. $97 tripwire line -> checklist line (in case cta-top regex missed)
    html = re.sub(
        r'<p class=meta>Not ready for the full audit\?.*?</p>',
        '', html, count=1, flags=re.S)

    # 5. steps strip -> neutral (no prices)
    steps = (
        '<div class=steps>\n'
        '<div class=step><b>1 · Video walkthrough</b>Free 2-minute clip of your '
        'top checkout barriers, recorded on your actual store.</div>\n'
        '<div class=step><b>2 · Scoped fix list</b>Every issue mapped to the '
        'exact theme file, prioritized by legal and revenue risk.</div>\n'
        '<div class=step><b>3 · Documented remediation</b>Dated fix record you '
        'can hand to counsel or your developer.</div>\n'
        '</div>')
    html = re.sub(r'<div class=steps>.*?</div>\s*</div>', steps, html,
                  count=1, flags=re.S)
    # fallback: the steps div ends with </div>\n</div>? Actually structure is
    # <div class=steps><div class=step>..</div>x3</div> - try simpler match
    if 'class=step' in html and 'Video walkthrough' not in html:
        html = re.sub(r'<div class=steps>.*?</div>', steps, html,
                      count=1, flags=re.S)

    # 6. sued banner -> neutral
    def sued_repl(m):
        return (
            '<div class=sued-banner><b>ADA complaint on file:</b> '
            + m.group(1) +
            '. If you are addressing this complaint, documented code fixes '
            'plus a dated remediation record is the path courts recognize. '
            'Reply for a free walkthrough of what is actually broken.</div>')
    html = re.sub(r'<div class=sued-banner><b>ADA complaint on file:</b>\s*(.*?)\.'
                  r'.*?</div>', sued_repl, html, count=1, flags=re.S)

    # 7. bottom CTA paragraph (Stripe links) -> mailto
    bottom = (
        f'<p><a class=cta href="{mailto(slug, "Video walkthrough request")}">'
        'Get my free video walkthrough</a>\n'
        f'<a class=cta href="{mailto(slug, "Questions")}" '
        'style="background:#fff;color:#27272a;border:1px solid #ccc">'
        'Questions? Email us</a></p>')
    html = re.sub(r'<p><a class=cta href="https://book\.stripe\.com.*?</p>',
                  bottom, html, count=1, flags=re.S)

    # 8. "Top issues:" -> shopper framing
    html = html.replace('Top issues:', 'Top issues hitting real shoppers:')

    # 9. sticky bar -> mailto
    sticky = (
        'Free 2-min video walkthrough of your top checkout barriers\n'
        f'<a class=cta href="{mailto(slug, "Video walkthrough request")}">'
        'Request it</a>')
    html = re.sub(r'<div class=stickybar>.*?</div>',
                  f'<div class=stickybar>{sticky}</div>',
                  html, count=1, flags=re.S)

    # 10. brand footer: add removal note before closing </div>
    removal = ('<br><span class=meta>Private scan prepared for this store. '
               'Want it removed? Reply to '
               '<a href="mailto:hello@truzot.com">hello@truzot.com</a> and we '
               'will delete it within 24 hours.</span>')
    if 'Want it removed?' not in html:
        html = re.sub(r'(<div class=brand>.*?)(</div>)',
                      lambda m: m.group(1) + removal + m.group(2),
                      html, count=1, flags=re.S)

    # 11. strip any remaining stripe links (safety net)
    html = re.sub(r'href="https://(?:book|buy)\.stripe\.com/[^"]*"',
                  f'href="{mailto(slug, "Pricing question")}"', html)

    return html


def main():
    files = sorted(TRUZOT_PUBLIC.glob("*.html"))
    changed = 0
    for f in files:
        slug = f.stem
        old = f.read_text(encoding="utf-8")
        new = patch(old, slug)
        if new != old:
            f.write_text(new, encoding="utf-8")
            changed += 1
    print(f"patched {changed}/{len(files)} reports in {TRUZOT_PUBLIC}")
    leftover = [f.name for f in files
                if "stripe.com" in f.read_text(encoding="utf-8")]
    print(f"files still containing stripe.com: {len(leftover)} {leftover[:5]}")


if __name__ == "__main__":
    sys.exit(main())
