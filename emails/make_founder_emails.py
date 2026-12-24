"""Founder-level outreach: real decision-makers, not role inboxes.

Pairs hand-researched founders (name/title/LinkedIn) with pattern-guessed
emails at their store's domain. Guessed addresses MUST be run through
leads/verify_emails.py before sending - catch-all domains return UNKNOWN
and should be sent anyway only if the pattern is confident (first@).

Usage: python emails/make_founder_emails.py
Writes: emails-founders/emails.csv + founders.csv (LinkedIn sheet data)
"""

import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from generate import (  # noqa: E402
    BUSINESS_ADDRESS, REPORT_BASE, first_name, friendly_page_name,
    humanize_rules,
)

ROOT = Path(__file__).parent.parent
OUT_DIR = ROOT / "emails-founders"
MIN_VIOLATIONS = 40

# slug -> (first_name, full_name, title, linkedin_url, guessed_email)
FOUNDERS = {
    "displaygeek-com": ("Sean", "Sean Fogel", "Founder & President",
                        "linkedin.com/in/sean-fogel-504a6715",
                        "sean@displaygeek.com"),
    "aceblend-com": ("Shivam", "Shivam Hingorani", "CEO & Founder",
                     "linkedin.com/in/shivam-hingorani-96648a196",
                     "shivam@aceblend.com"),
    "havenshop-com": ("Arthur", "Arthur Chmielewski", "Co-Founder & Creative Director",
                      "linkedin.com/in/arthur-chmielewski-994b76226",
                      "arthur@havenshop.com"),
    "headsupfortails-com": ("Rashi", "Rashi Narang", "Founder",
                            "", "rashi@headsupfortails.com"),
    "thefeed-com": ("Matt", "Matt Johnson", "Founder & CEO",
                    "linkedin.com/in/matt-j-221262", "matt@thefeed.com"),
    "ipitaka-com": ("James", "James Cheng", "CEO & Founder",
                    "linkedin.com/in/陽輝-鄭-a38610142", "james@ipitaka.com"),
    "moxielash-com": ("Val", "Val Yakovchik", "Founder & CEO",
                      "linkedin.com/in/valyakovchik", "val@moxielash.com"),
    "birddogs-com": ("Peter", "Peter Baldwin", "Founder & CEO",
                     "linkedin.com/in/peter-baldwin-86844816",
                     "peter@birddogs.com"),
    "sheetsociety-com": ("Hayley", "Hayley Worley", "Founder & CEO",
                         "linkedin.com/in/hayley-worley-9415a376",
                         "hayley@sheetsociety.com"),
    "opositiv-com": ("Bobby", "Bobby Bitton", "Co-Founder & CEO",
                     "linkedin.com/in/bobby-bitton", "bobby@opositiv.com"),
    "skims-com": ("Jens", "Jens Grede", "Co-Founder & CEO",
                  "linkedin.com/in/jens-grede-833431b7", "jens@skims.com"),
}


def find_report_json(slug):
    for pat in (f"reports*/{slug}.json", f"reports*/*/{slug}.json"):
        for f in ROOT.glob(pat):
            return f
    return None


def load_report(slug):
    f = find_report_json(slug)
    return json.loads(f.read_text(encoding="utf-8")) if f else {}


def founder_email(fname, store, violations, critical, serious,
                  issues_txt, pages_txt, report_link):
    subject = f"{fname}, {violations} WCAG issues on {store}'s site"
    subject_alt = f"{store}'s accessibility scan - plain English, no pitch"
    body = f"""Hi {fname},

I'll keep this short - I'm Milan, founder of Truzot. I ran the WCAG 2.2
AA scan that plaintiffs' experts run first on {store} ({pages_txt}).
It flagged {violations} issues - {critical} critical, {serious} serious:
{issues_txt or 'keyboard and labeling barriers'}.

Plain-English report, no signup: {report_link}

Two things worth knowing as a founder:

1. If {store} runs an overlay widget (AccessiBe/UserWay/etc.), it isn't
   fixing these - overlays patch the page for bots, not the code. The
   violations are still live; I checked.

2. The fix is code-level and bounded: alt text, labels, contrast,
   keyboard traps in the theme. Not a rebuild.

Founding-customer offer: I'm taking 3 brands for a published
before/after case study. The $497 audit is free in exchange for your
logo, a quote, and 30 minutes on a call - you get the full remediation
plan plus the dated conformance log that supported a mootness
dismissal in Jones v. Moscot.com this year.

If it's not for you, no hard feelings - the report is yours either way.

Milan | Truzot | truzot.com
{BUSINESS_ADDRESS}
Reply "no" and I won't follow up.
"""
    return subject, subject_alt, body.strip()


def founder_followup(fname, store, violations, report_link):
    subject = f"Re: {store}'s accessibility scan"
    body = f"""Hi {fname},

One follow-up - the {violations} issues in {store}'s scan
({report_link}) are the kind plaintiffs' experts screenshot first:
keyboard traps, unlabeled forms, contrast failures.

The founding-customer offer stands: free $497 audit for a published
case study (logo + quote + 30 min). First 3 brands only.

Milan | Truzot | truzot.com
{BUSINESS_ADDRESS}
Reply "no" and I won't follow up.
"""
    return subject, body.strip()


def main():
    OUT_DIR.mkdir(exist_ok=True)
    rows, founders_rows = [], []
    for slug, (fname, full, title, li, email) in FOUNDERS.items():
        report = load_report(slug)
        summary = report.get("summary", {})
        violations = int(summary.get("total_violations") or 0)
        if violations < MIN_VIOLATIONS:
            print(f"skip {slug}: only {violations} violations")
            continue
        by_impact = summary.get("by_impact", {})
        critical = int(by_impact.get("critical", 0))
        serious = int(by_impact.get("serious", 0))
        top_rules = [tuple(x) for x in summary.get("top_rules", [])]
        if not report.get("meta", {}).get("trap_verified"):
            top_rules = [(r, c) for r, c in top_rules if r != "keyboard-trap"]
        from generate import humanize_rules as _h
        issues_txt = humanize_rules(top_rules)
        pages = [p for p in report.get("pages", []) if not p.get("error")]
        page_names = []
        base = ""
        for p in pages:
            lbl = friendly_page_name(p["url"], base or p["url"])
            if lbl not in page_names:
                page_names.append(lbl)
        pages_txt = ", ".join(page_names[:5]) if page_names else "key shopping pages"
        report_link = f"{REPORT_BASE}/{slug}.html"
        domain = slug.rsplit("-", 1)[0] + "." + slug.rsplit("-", 1)[1]
        # nicer domain guess for hyphenated tlds is unreliable; use store url if present
        store = (report.get("store", {}) or {}).get("store") or domain

        subject, salt, body = founder_email(
            fname, store, violations, critical, serious,
            issues_txt, pages_txt, report_link)
        fsubj, fbody = founder_followup(fname, store, violations, report_link)
        rows.append({
            "to": email, "store": store, "subject": subject,
            "subject_alt": salt, "report_link": report_link,
            "followup_subject": fsubj, "followup_body": fbody,
            "body": body,
        })
        founders_rows.append({
            "first_name": fname, "full_name": full, "title": title,
            "company": store, "linkedin": li, "email_guess": email,
            "violations": violations, "report_link": report_link,
        })
        print(f"{violations:5} {full:25} {title:35} {email}")

    fields = ["to", "store", "subject", "subject_alt", "report_link",
              "followup_subject", "followup_body", "body"]
    with open(OUT_DIR / "emails.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    with open(ROOT / "leads" / "founders.csv", "w", newline="",
              encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(founders_rows[0].keys()))
        w.writeheader()
        w.writerows(founders_rows)
    print(f"\nwrote {len(rows)} emails -> {OUT_DIR / 'emails.csv'}")
    print(f"wrote {len(founders_rows)} -> leads/founders.csv")


if __name__ == "__main__":
    main()
