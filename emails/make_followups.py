"""Generate day-7 and day-14 follow-up email batches from the outreach queue.

Reads leads/outreach-queue.csv + sent-all.log timestamps, and emits:
  emails-fu2/emails.csv  - day-7 bump (new angle: what remediation involves)
  emails-fu3/emails.csv  - day-14 break-up ("should I close the file?")

Only includes addresses whose FIRST touch was sent >= N days ago, so the
script is safe to run daily - it self-limits to eligible recipients.
Send with:
  python emails/send.py --csv emails-fu2/emails.csv --followup \
      --fu-log emails-fu2/sent.log --limit 15
"""
import csv
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).parent
ROOT = HERE.parent
QUEUE = ROOT / "leads" / "outreach-queue.csv"
BUSINESS_ADDRESS = "Truzot Accessibility - 1209 Orange St, Wilmington, DE 19801"


def first_sent_map():
    """email -> earliest first-touch timestamp across all send logs."""
    out = {}
    logs = [ROOT / "sent-all.log", ROOT / "sent.log",
            ROOT / "emails-round3" / "sent.log"]
    logs += sorted(ROOT.glob("emails-*/sent.log"))
    for p in logs:
        if not p.exists():
            continue
        for line in open(p, encoding="utf-8", errors="ignore"):
            parts = line.strip().split(",")
            if len(parts) >= 2 and "@" in parts[0]:
                addr = parts[0].strip().lower()
                try:
                    ts = datetime.fromisoformat(parts[1])
                except Exception:
                    continue
                if addr not in out or ts < out[addr]:
                    out[addr] = ts
    return out


def parse_violations(row):
    m = re.search(r"(\d+)\s+WCAG", row.get("subject", ""))
    return int(m.group(1)) if m else 0


def domain_of(url):
    m = re.search(r"https?://(?:www\.)?([^/\s]+)", url or "")
    return m.group(1) if m else (url or "").strip()


def fu2_body(row):
    store = row.get("store") or domain_of(row.get("report_link", ""))
    n = parse_violations(row)
    link = row.get("report_link", "")
    return f"""Hi,

One more note on the {store} scan - since my last email I wanted to share
what remediation actually looks like, because "fix accessibility" sounds
big until you see the shape of it.

Your report flagged {n} issues, but they collapse into a handful of root
causes: missing alt text on product images, contrast ratios in the theme
CSS, unlabeled form fields, and keyboard focus order. A Shopify developer
(or we) fixes those at the template level in days, not months - and once
fixed, they stay fixed unless a theme update reintroduces them.

That's what the $497 flat audit covers: the specific
fix list mapped to your theme, verified on a duplicate preview theme
before anything touches your live store. The report ends with a one-click
button if you want it handled: {link}

Worth a reply either way - even a "not now" helps me know if the timing
is wrong.

Milan | Truzot | truzot.com
{BUSINESS_ADDRESS}
Reply "no" and I won't follow up."""


def fu3_body(row):
    store = row.get("store") or domain_of(row.get("report_link", ""))
    n = parse_violations(row)
    link = row.get("report_link", "")
    return f"""Hi,

Last note from me on {store} - I don't want to be noise in your inbox.

Your site still has {n} flagged WCAG issues (report: {link}),
and ADA filings are still climbing (+27% in 2025). If now isn't the time,
no problem - I'll close the file.

If it ever is: the audit is $497 flat with a written refund if nothing
actionable is found, and the report's fix button takes you straight to
checkout: {link}

Either way, thanks for reading.

Milan | Truzot
{BUSINESS_ADDRESS}"""


def eligible(rows, sent_map, days):
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    out = []
    for r in rows:
        to = r.get("to", "").strip().lower()
        ts = sent_map.get(to)
        if ts and ts <= cutoff:
            out.append(r)
    return out


def emit(rows, path, body_fn, subj_fn):
    path.mkdir(parents=True, exist_ok=True)
    fields = ["to", "store", "subject", "subject_alt", "report_link",
              "followup_subject", "followup_body", "body"]
    with open(path / "emails.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in rows:
            w.writerow({
                "to": r["to"], "store": r.get("store", ""),
                "subject": "", "subject_alt": "",
                "report_link": r.get("report_link", ""),
                "followup_subject": subj_fn(r),
                "followup_body": body_fn(r),
                "body": "",
            })
    print(f"wrote {len(rows)} -> {path}")


def main():
    rows = list(csv.DictReader(open(QUEUE, newline="", encoding="utf-8")))
    sent_map = first_sent_map()
    now = datetime.now(timezone.utc)

    # fu2: first touch >= 7 days ago
    fu2 = eligible(rows, sent_map, 7)
    # fu3: first touch >= 14 days ago
    fu3 = eligible(rows, sent_map, 14)

    emit(fu2, ROOT / "emails-fu2",
         fu2_body,
         lambda r: f"What remediation on {r.get('store','your store')} actually looks like")
    emit(fu3, ROOT / "emails-fu3",
         fu3_body,
         lambda r: f"Closing the file on {r.get('store','your store')}")

    print(f"\neligible: fu2(>=7d)={len(fu2)}  fu3(>=14d)={len(fu3)}")
    print("oldest send:", min(sent_map.values()).date() if sent_map else "n/a")


if __name__ == "__main__":
    main()
