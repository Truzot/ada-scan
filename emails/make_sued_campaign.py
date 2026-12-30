"""Generate outreach emails for freshly-SUED e-commerce defendants.

These are the highest-intent leads in the pipeline: the company was
named in a filed ADA Title III complaint within the last ~30 days and
now needs documented remediation. Copy references the actual case
(docket + filing date) - public record, verifiable, and impossible to
ignore. Never claims legal outcomes; remediation + documentation only.

Reads leads/scan-sued.csv (url,name,email,store,case,docket,filed)
+ reports-sued/*.json for violation data.
Writes: emails-sued/emails.csv

Usage: python emails/make_sued_campaign.py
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
SCAN_CSV = Path(sys.argv[1]) if len(sys.argv)>1 else ROOT / "leads" / "scan-sued.csv"
REPORTS_DIR = Path(sys.argv[2]) if len(sys.argv)>2 else ROOT / "reports-sued"
OUT_DIR = Path(sys.argv[3]) if len(sys.argv)>3 else ROOT / "emails-sued"
MIN_VIOLATIONS = 5


def slug_for(url):
    d = url.replace("https://", "").replace("http://", "").split("/")[0]
    d = d[4:] if d.startswith("www.") else d
    return d.replace(".", "-")


def sued_email(row, report):
    store = row["store"] or row["name"]
    domain = row["url"].replace("https://", "").replace("http://", "").split("/")[0]
    domain = domain[4:] if domain.startswith("www.") else domain
    fname = first_name(row.get("name")) or "there"
    case = row.get("case", "")
    docket = row.get("docket", "")
    filed = row.get("filed", "")

    summary = report.get("summary", {})
    violations = int(summary.get("total_violations") or 0)
    by_impact = summary.get("by_impact", {})
    critical = int(by_impact.get("critical", 0))
    serious = int(by_impact.get("serious", 0))
    top_rules = [tuple(x) for x in summary.get("top_rules", [])]
    if not report.get("meta", {}).get("trap_verified"):
        top_rules = [(r, c) for r, c in top_rules if r != "keyboard-trap"]
    issues_txt = humanize_rules(top_rules)

    pages = [p for p in report.get("pages", []) if not p.get("error")]
    page_names = []
    for p in pages:
        lbl = friendly_page_name(p["url"], row["url"])
        if lbl not in page_names:
            page_names.append(lbl)
    pages_txt = ", ".join(page_names[:5]) if page_names else "key shopping pages"

    slug = slug_for(row["url"])
    report_link = f"{REPORT_BASE}/{slug}.html"

    case_ref = f"{case}".strip()
    if docket:
        case_ref += f" ({docket})"
    if filed:
        case_ref += f", filed {filed}"

    subject = f"{case_ref.split('(')[0].strip()[:60]} - {domain}'s accessibility scan"
    subject_alt = f"{domain}: what the plaintiff's scanner sees"

    body = f"""Hi {fname} team,

I saw the ADA Title III complaint filed against {store} - {case_ref}.
The allegation is that {domain} isn't fully usable by screen-reader
shoppers, and the plaintiff's expert will be running exactly the scan
I just ran: WCAG 2.2 AA across {pages_txt}.

{domain} flags {violations} issues - {critical} critical,
{serious} serious: {issues_txt or 'keyboard and labeling barriers'}.

Report - flagged elements, plain English, no signup: {report_link}

Why I'm writing: in these cases, what defendants point to is documented
remediation - not a promise, a record. Our $497 audit remediates the
actual theme code on a duplicate preview theme (live store never
touched) and produces a dated conformance log - the same kind of
remediation record courts see in these matters. If {store} is already
working this with counsel or an agency, ignore this - the report is
free either way.

Milan | Truzot | truzot.com
{BUSINESS_ADDRESS}
Reply "no" and I won't follow up.
"""
    return subject, subject_alt, body.strip(), violations, report_link


def sued_followup(store, violations, report_link):
    subject = f"Re: {store} - remediation record for your ADA matter"
    body = f"""Hi there,

Following up on {store}: the {violations} WCAG issues flagged on
{store}'s site ({report_link}) are the code-level barriers the
complaint describes. The $497 audit produces the dated conformance
log - documented remediation, not promises.

If counsel is already looped in, happy to share the scan data with them
directly - just reply with their contact.

Milan | Truzot | truzot.com
{BUSINESS_ADDRESS}
Reply "no" and I won't follow up.
"""
    return subject, body.strip()


def main():
    rows = list(csv.DictReader(open(SCAN_CSV, encoding="utf-8")))
    OUT_DIR.mkdir(exist_ok=True)
    out, skipped = [], []
    for row in rows:
        if not row.get("email"):
            skipped.append((row["url"], "no email"))
            continue
        slug = slug_for(row["url"])
        rjson = REPORTS_DIR / f"{slug}.json"
        report = (json.loads(rjson.read_text(encoding="utf-8"))
                  if rjson.exists() else {})
        subject, salt, body, violations, link = sued_email(row, report)
        if violations < MIN_VIOLATIONS:
            skipped.append((row["url"], f"only {violations} violations"))
            continue
        fsubj, fbody = sued_followup(row["store"] or row["name"],
                                     violations, link)
        out.append({
            "to": row["email"].strip(), "store": row["store"] or row["name"],
            "subject": subject, "subject_alt": salt, "report_link": link,
            "followup_subject": fsubj, "followup_body": fbody,
            "body": body,
        })
        print(f"{violations:5} {row['store'][:35]:35} -> {row['email']}")

    fields = ["to", "store", "subject", "subject_alt", "report_link",
              "followup_subject", "followup_body", "body"]
    with open(OUT_DIR / "emails.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(out)
    print(f"\nwrote {len(out)} -> {OUT_DIR / 'emails.csv'}")
    for u, why in skipped:
        print(f"  skipped {u}: {why}")


if __name__ == "__main__":
    main()
