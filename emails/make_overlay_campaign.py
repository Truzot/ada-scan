"""Generate the overlay-replacement campaign emails.

Target: stores already paying for an accessibility overlay widget
(UserWay, accessiBe, EqualWeb, AudioEye) that STILL have violations.
The pitch: overlays don't remediate code and don't prevent lawsuits -
we fix the actual theme. Sourced from reports*/*.json 'overlays' field
via overlay-stores.json (regenerate with the glob snippet in git log
if missing).

Prefers verified addresses from leads/outreach-queue.csv when the store
email matches a queue row; otherwise uses the scan-metadata email and
flags the row for leads/verify_emails.py.

Usage: python emails/make_overlay_campaign.py
Writes: emails-overlay/emails.csv  (send via send.py --csv ...)
"""

import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from generate import (  # noqa: E402
    BUSINESS_ADDRESS, OVERLAY_NAMES, REPORT_BASE, first_name,
    friendly_page_name, humanize_rules, store_domain,
)

ROOT = Path(__file__).parent.parent
STORES_JSON = ROOT / "overlay-stores.json"
QUEUE = ROOT / "leads" / "outreach-queue.csv"
OUT_DIR = ROOT / "emails-overlay"
MIN_VIOLATIONS = 10

SENT_LOGS = [ROOT / "sent-all.log", ROOT / "sent.log",
             ROOT / "followup-sent.log"]


def sent_addresses():
    out = set()
    for lp in SENT_LOGS:
        if not lp.exists():
            continue
        for l in lp.read_text(encoding="utf-8", errors="ignore").splitlines():
            if "@" in l:
                out.add(l.split(",")[0].strip().lower())
    for d in ROOT.glob("emails*/sent*.log"):
        for l in d.read_text(encoding="utf-8", errors="ignore").splitlines():
            if "@" in l:
                out.add(l.split(",")[0].strip().lower())
    return out


def suppressed_addresses():
    out = set()
    for f in ROOT.rglob("suppression*.csv"):
        for r in csv.DictReader(open(f, encoding="utf-8", errors="ignore")):
            for k in ("email", "address", "addr"):
                if r.get(k):
                    out.add(r[k].strip().lower())
    for f in ROOT.rglob("bad-emails.txt"):
        for l in f.read_text(encoding="utf-8", errors="ignore").splitlines():
            addr = l.split(",")[0].strip().lower()
            if "@" in addr:
                out.add(addr)
    return out


def find_report_json(slug):
    """Locate the newest scan JSON for a report slug."""
    best = None
    for f in ROOT.glob("reports*/*.json"):
        if f.stem == slug:
            return f
    for f in ROOT.glob("reports*/*/*.json"):
        if f.stem == slug:
            return f
    return best


def overlay_copy(store, domain, name, violations, critical, serious,
                 overlay_names, issues_txt, pages_txt, report_link):
    onames = ", ".join(overlay_names)
    issues = issues_txt or "keyboard and labeling barriers"
    subject = (f"{store} pays for {overlay_names[0]} - "
               f"{domain} still has {violations} violations")
    subject_alt = f"Overlays don't prevent ADA lawsuits - {domain}'s scan"
    body = f"""Hi {name},

I scanned {store} the way plaintiffs' lawyers do before they send a
demand letter ({pages_txt}). {violations} WCAG 2.2 issues flagged -
{critical} critical, {serious} serious: {issues}.

I also noticed {store} already runs {onames}. Honest question: do you
know what it actually fixes? Overlay widgets patch the page for screen
readers but don't remediate the code underneath - and they don't prevent
suits. The FTC fined AccessiBe $1M in April 2025 over exactly that
claim, and 1,416 companies sued in 2025 already had an overlay
installed. Your violations are still there; the widget doesn't touch
them.

The actual report - flagged elements, plain English, no signup:
{report_link}

What we do differently: the audit is $497 flat (credited 100% if you
continue to the $299/mo protection plan), we remediate the real theme
code on a duplicate preview theme - live store never touched - and you
get a dated conformance log, the documented remediation record that
supported a mootness dismissal in Jones v. Moscot.com this year.

For scale: one ADA demand letter costs $15-25k to defend. The audit is
~3% of that, and if it finds nothing actionable the refund is in
writing.

Milan | Truzot | truzot.com
{BUSINESS_ADDRESS}
Reply "no" and I won't follow up.
"""
    return subject, subject_alt, body.strip()


def overlay_followup(store, violations, report_link):
    subject = f"Re: {store} - the overlay isn't the fix"
    body = f"""Hi there,

One follow-up on {store}: the {violations} WCAG issues in the scan
({report_link}) are code-level - alt text structure, labels, contrast,
keyboard traps. {"Your overlay" if violations else "An overlay"} doesn't
remediate any of them, which is why flagged issues remain after
install.

If budget for accessibility is already allocated to the widget, the
$497 audit tells you exactly what the widget can't fix - and what a
plaintiff's expert will find first. Credited 100% toward the $299/mo
plan if you proceed.

Milan | Truzot | truzot.com
{BUSINESS_ADDRESS}
Reply "no" and I won't follow up.
"""
    return subject, body.strip()


def main():
    stores = json.loads(STORES_JSON.read_text())
    sent = sent_addresses()
    supp = suppressed_addresses()

    queue = {}
    if QUEUE.exists():
        for r in csv.DictReader(open(QUEUE, encoding="utf-8")):
            queue[r["to"].strip().lower()] = r

    rows, skipped = [], []
    for slug, v in sorted(stores.items(), key=lambda x: -x[1]["violations"]):
        email = (v.get("email") or "").strip().lower()
        if not email or email in sent or email in supp:
            continue
        if v["violations"] < MIN_VIOLATIONS:
            continue

        qrow = queue.get(email)
        to = qrow["to"] if qrow else v["email"]
        domain = store_domain(v["domain"]) if v.get("domain") else slug.replace("-com", ".com")
        raw_name = (v.get("name") or "").strip()
        # Scan-metadata names are often SEO junk ("Boveda® Official Site",
        # "Women's Clothing, Free") - prefer the domain when it looks bad.
        junk = (not raw_name or "." in raw_name or "," in raw_name
                or any(w in raw_name.lower() for w in
                       ("official", "site", "store", "inc", "llc", "corp",
                        "clothing", "free shipping"))
                or len(raw_name) > 40 or not raw_name.isascii())
        store = domain if junk else raw_name
        name = "there" if junk else (first_name(raw_name) or "there")

        # enrich from scan JSON when available
        rjson = find_report_json(slug)
        report = json.loads(rjson.read_text(encoding="utf-8")) if rjson else {}
        summary = report.get("summary", {})
        violations = int(summary.get("total_violations") or v["violations"])
        by_impact = summary.get("by_impact", {})
        critical = int(by_impact.get("critical", 0))
        serious = int(by_impact.get("serious", 0))
        top_rules = [tuple(x) for x in summary.get("top_rules", [])]
        if not report.get("meta", {}).get("trap_verified"):
            top_rules = [(r, c) for r, c in top_rules if r != "keyboard-trap"]
        pages = [p for p in report.get("pages", []) if not p.get("error")]
        page_names = []
        for p in pages:
            lbl = friendly_page_name(p["url"], v.get("domain", ""))
            if lbl not in page_names:
                page_names.append(lbl)
        pages_txt = (", ".join(page_names[:5]) if page_names
                     else "key shopping pages")
        issues_txt = humanize_rules(top_rules)

        overlay_keys = v["overlays"]
        overlay_names = [OVERLAY_NAMES.get(o, o) for o in overlay_keys]
        report_link = f"{REPORT_BASE}/{slug}.html"

        subject, subject_alt, body = overlay_copy(
            store, domain, name, violations, critical, serious,
            overlay_names, issues_txt, pages_txt, report_link)
        fu_subject, fu_body = overlay_followup(store, violations, report_link)

        rows.append({
            "to": to.strip(), "store": store, "subject": subject,
            "subject_alt": subject_alt, "report_link": report_link,
            "followup_subject": fu_subject, "followup_body": fu_body,
            "body": body,
            "_verified": "yes" if qrow else "no",
        })

    OUT_DIR.mkdir(exist_ok=True)
    fields = ["to", "store", "subject", "subject_alt", "report_link",
              "followup_subject", "followup_body", "body"]
    with open(OUT_DIR / "emails.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)

    unverified = [r for r in rows if r["_verified"] == "no"]
    print(f"wrote {len(rows)} -> {OUT_DIR / 'emails.csv'}")
    print(f"verified-address rows: {len(rows) - len(unverified)}, "
          f"needs verify_emails.py: {len(unverified)}")
    for r in rows[:15]:
        print(f"  {r['to']:45} {r['subject'][:70]}")


if __name__ == "__main__":
    main()
