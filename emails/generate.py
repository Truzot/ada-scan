"""Generate personalized ADA outreach emails from batch scan results.

Reads reports/batch-summary.csv + per-store JSON reports, writes one .txt
per prospect plus a master CSV (subject, body, to) ready for any sender.

Usage:
    python emails/generate.py --reports reports/ --out emails/
"""

import argparse
import csv
import json
from pathlib import Path

RULE_LABELS = {
    "image-alt": "missing image alt text",
    "color-contrast": "color-contrast failures",
    "aria-hidden-focus": "focusable elements hidden from screen readers",
    "button-name": "unlabeled buttons",
    "link-name": "unlabeled links",
    "label": "form fields missing labels",
    "aria-input-field-name": "unnamed ARIA input fields",
    "list": "list structure violations",
    "aria-required-parent": "broken ARIA structure",
    "target-size": "undersized tap targets",
    "keyboard-trap": "keyboard focus traps",
    "frame-title": "iframes missing titles",
    "html-has-lang": "missing page language",
    "document-title": "missing page titles",
    "select-name": "unlabeled dropdowns",
    "video-caption": "videos missing captions",
    "aria-valid-attr-value": "invalid ARIA attributes",
}

OVERLAY_NAMES = {
    "accessibe": "AccessiBe",
    "userway": "UserWay",
    "equalweb": "EqualWeb",
    "audioeye": "AudioEye",
}


def humanize_rules(top_rules):
    parts = []
    for rule_id, count in top_rules[:4]:
        label = RULE_LABELS.get(rule_id, rule_id.replace("-", " ").replace("_", " "))
        parts.append(f"{count} {label}" if count > 1 else label)
    return "; ".join(parts)


def store_domain(url):
    d = url.replace("https://", "").replace("http://", "").split("/")[0]
    return d[4:] if d.startswith("www.") else d


def first_name(name):
    return (name or "").strip().split()[0] if name and name.strip() else "there"


def build_email(store_row, report):
    domain = store_domain(store_row["url"])
    store = store_row.get("store") or domain
    name = first_name(store_row.get("name"))
    summary = (report or {}).get("summary", {})
    violations = summary.get("total_violations", store_row.get("violations", 0))
    critical = summary.get("by_impact", {}).get("critical", store_row.get("critical", 0))
    serious = summary.get("by_impact", {}).get("serious", store_row.get("serious", 0))
    overlays = summary.get("overlays_detected") or (
        store_row.get("overlays", "").split(",") if store_row.get("overlays") else []
    )
    top_rules = summary.get("top_rules", [])

    overlay_txt = ""
    overlay_hook = ""
    if overlays:
        names = ", ".join(OVERLAY_NAMES.get(o, o) for o in overlays)
        overlay_txt = f"I noticed {store} is running {names}."
        overlay_hook = (
            " Quick heads-up: over 1,400 companies sued under ADA Title III in 2025 "
            "already had an overlay widget installed, and the FTC fined AccessiBe $1M "
            "in April 2025 for claiming overlays provide compliance."
        )

    issues_txt = humanize_rules(top_rules)
    issues_sentence = (
        f" The scan found {violations} WCAG 2.2 issues "
        f"({critical} critical, {serious} serious), including {issues_txt}."
        if issues_txt else
        f" The scan found {violations} WCAG 2.2 issues ({critical} critical)."
    )

    subject = f"{critical + serious} WCAG barriers on {domain}"
    if overlays:
        subject += f" (even with {OVERLAY_NAMES.get(overlays[0], overlays[0])})"

    body = f"""Hi {name},

{overlay_txt}{overlay_hook}

I ran a WCAG 2.2 AA scan across {store}'s key shopping pages (home, collection,
product, cart, search).{issues_sentence}

These are code-level barriers - keyboard traps in cart drawers, missing ARIA
labels, unlabeled form fields, absent alt text - the exact things plaintiffs'
experts test for. Unlike overlay widgets, we fix your actual theme code and
maintain a dated conformance log; documented ongoing remediation is what got
the Moscot.com ADA lawsuit dismissed earlier this year.

Want me to send the full violation report, and fix your top 5 checkout
blockers in a duplicate preview theme so you can see the difference?

Best,
Milan
Truzot

P.S. If timing is bad, no worries - the report is yours either way.
"""
    return subject, body.strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reports", required=True, help="Batch output dir from scanner")
    ap.add_argument("--out", required=True, help="Email output dir")
    args = ap.parse_args()

    reports_dir = Path(args.reports)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    summary_csv = reports_dir / "batch-summary.csv"
    rows = list(csv.DictReader(open(summary_csv, newline="", encoding="utf-8")))

    master = []
    for row in rows:
        if row.get("scan_error"):
            continue
        slug = Path(row["report_json"]).stem
        report = {}
        try:
            report = json.loads(Path(row["report_json"]).read_text(encoding="utf-8"))
        except Exception:
            pass
        subject, body = build_email(row, report)
        safe = "".join(c if c.isalnum() or c in "-_." else "_" for c in row["url"])[:60]
        (out_dir / f"{safe}.txt").write_text(
            f"To: {row.get('email', '')}\nSubject: {subject}\n\n{body}\n",
            encoding="utf-8",
        )
        master.append({"to": row.get("email", ""), "store": row.get("store", ""),
                       "subject": subject, "body": body})

    with open(out_dir / "emails.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["to", "store", "subject", "body"])
        w.writeheader()
        w.writerows(master)

    print(f"Generated {len(master)} emails -> {out_dir}")
    print(f"Master CSV: {out_dir / 'emails.csv'}")
    if master:
        print(f"\nSample subject: {master[0]['subject']}")


if __name__ == "__main__":
    main()
