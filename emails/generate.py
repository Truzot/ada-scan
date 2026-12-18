"""Generate personalized ADA outreach emails from batch scan results.

Reads reports/batch-summary.csv + per-store JSON reports, writes one .txt
per prospect plus a master CSV (subject, body, to) ready for any sender.

Usage:
    python emails/generate.py --reports reports/ --out emails/

NOTE: report links in emails assume you host the per-store HTML reports at
REPORT_BASE (default https://truzot.com/ada-report/<slug>.html). Upload the
*.html files from the reports dir there, or set REPORT_BASE to wherever they
live. BUSINESS_ADDRESS defaults to Truzot's postal address - CAN-SPAM
requires a real one in every message.
"""

import argparse
import csv
import json
import os
import sys
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).parent.parent))
from rule_labels import RULE_LABELS, rule_label  # noqa: E402

OVERLAY_NAMES = {
    "accessibe": "AccessiBe",
    "userway": "UserWay",
    "equalweb": "EqualWeb",
    "audioeye": "AudioEye",
}

BUSINESS_ADDRESS = os.environ.get(
    "BUSINESS_ADDRESS",
    "Truzot · S Jentilly Ln · Tempe, AZ 85281",
)
REPORT_BASE = os.environ.get("REPORT_BASE", "https://truzot.com/ada-report")
MIN_SUCCESSFUL_PAGES = 3


def humanize_rules(top_rules):
    parts = []
    for rule_id, count in top_rules[:4]:
        label = rule_label(rule_id)
        parts.append(f"{count} {label}" if count > 1 else label)
    return "; ".join(parts)


def store_domain(url):
    d = url.replace("https://", "").replace("http://", "").split("/")[0]
    return d[4:] if d.startswith("www.") else d


def first_name(name):
    return (name or "").strip().split()[0] if name and name.strip() else "there"


def friendly_page_name(url, base):
    """Map a scanned URL path to a plain-English page label."""
    path = urlparse(url).path.rstrip("/") or "/"
    if path == "/":
        return "home"
    if ("/collections/" in path or "/product-category/" in path
            or "/product-tag/" in path or path == "/shop"):
        return "collection"
    if "/products/" in path or "/product/" in path:
        return "product"
    if "cart" in path:
        return "cart"
    if "search" in path or "?s=" in url or "?q=" in url:
        return "search"
    if "accessibility" in path:
        return "accessibility page"
    if "account" in path:
        return "account page"
    return path.strip("/").replace("-", " ") or "page"


def build_email(store_row, report, report_link):
    domain = store_domain(store_row["url"])
    store = store_row.get("store") or domain
    name = first_name(store_row.get("name"))
    summary = (report or {}).get("summary", {})
    violations = int(summary.get("total_violations") or store_row.get("violations") or 0)
    critical = int(summary.get("by_impact", {}).get("critical")
                   or store_row.get("critical") or 0)
    serious = int(summary.get("by_impact", {}).get("serious")
                  or store_row.get("serious") or 0)
    overlays = summary.get("overlays_detected") or [
        o for o in (store_row.get("overlays") or "").split(",") if o
    ]
    top_rules = list(summary.get("top_rules", []))
    # Keyboard-trap findings are "suspected" until a headed re-check sets
    # meta.trap_verified - an unverified trap claim in a cold email is how
    # sender reputations die. Drop it from ALL email copy, not just claims.
    trap_verified = bool((report or {}).get("meta", {}).get("trap_verified"))
    if not trap_verified:
        top_rules = [(r, c) for r, c in top_rules if r != "keyboard-trap"]

    # Actual pages that scanned successfully - never claim pages we didn't test.
    pages = [p for p in (report or {}).get("pages", []) if not p.get("error")]
    page_names = []
    for p in pages:
        label = friendly_page_name(p["url"], store_row["url"])
        if label not in page_names:
            page_names.append(label)
    pages_txt = ", ".join(page_names[:5]) if page_names else "key shopping pages"

    overlay_txt = ""
    if overlays:
        names = ", ".join(OVERLAY_NAMES.get(o, o) for o in overlays)
        overlay_txt = f" I noticed {store} is running {names}."

    issues_txt = humanize_rules(top_rules)
    inst = "instance" if violations == 1 else "instances"
    issues_sentence = (
        f" It flagged {violations} {inst} "
        f"({critical} critical, {serious} serious), mostly {issues_txt}."
        if issues_txt else
        f" It flagged {violations} {inst} ({critical} critical)."
    )

    detected = {r for r, _ in top_rules}
    claim_bits = []
    if "keyboard-trap" in detected:
        claim_bits.append("keyboard traps in the cart flow")
    if "color-contrast" in detected:
        claim_bits.append("color-contrast failures")
    if detected & {"button-name", "link-name", "label", "select-name",
                   "aria-input-field-name"}:
        claim_bits.append("unlabeled buttons, links, and form fields")
    if "image-alt" in detected:
        claim_bits.append("missing image alt text")
    claims_txt = (f" ({', '.join(claim_bits[:3])})" if claim_bits else "")

    n = critical + serious
    subject = f"{n} WCAG issue{'s' if n != 1 else ''} on {domain}"
    alt_subject = f"WCAG check on {domain} cart flow"
    if overlays:
        subject += f" (even with {OVERLAY_NAMES.get(overlays[0], overlays[0])})"

    body = f"""Hi {name},

I ran a free WCAG 2.2 AA scan on {store} - the same automated checks
plaintiffs' lawyers run first.{overlay_txt}{issues_sentence}

Your report (flagged elements, plain English, no signup): {report_link}

If it's useful: I fix the actual theme code - not an overlay - on a
duplicate preview theme, so your live store is never touched. Happy to
quote the top cart-flow fixes{claims_txt} at a flat price.

Milan | Truzot | truzot.com
{BUSINESS_ADDRESS}
Reply "no" and I won't follow up.
"""
    return subject, alt_subject, body.strip()


def build_followup(store_row, report, report_link):
    """Day-3 follow-up: the verified legal ammo, framed as 'supports a
    mootness defense' - never 'guarantees dismissal'."""
    domain = store_domain(store_row["url"])
    store = store_row.get("store") or domain
    name = first_name(store_row.get("name"))
    summary = (report or {}).get("summary", {})
    violations = int(summary.get("total_violations") or 0)

    subject = f"Follow-up: {store} WCAG scan"
    body = f"""Hi {name},

Following up on the WCAG scan I ran on {store} ({violations} issues flagged,
report: {report_link}).

Context worth knowing: federal ADA website lawsuits hit 3,117 filings in
2025 (+27% YoY), and over 1,400 companies sued in 2025 already had an
overlay widget installed. The FTC fined AccessiBe $1M in April 2025 over
compliance claims. In March 2026, documented ongoing remediation supported
a mootness dismissal in Jones v. Moscot.com (S.D.N.Y.) - it supports a
defense, not a guarantee, but it's the playbook that works.

If you want the fixes done on a duplicate preview theme (live store never
touched), I can quote the top cart-flow items at a flat price.

Milan Sharma | Truzot Accessibility | truzot.com
{BUSINESS_ADDRESS}
Reply "no" and I won't follow up.
"""
    return subject, body.strip()


def _link_alive(url: str) -> bool:
    try:
        req = urllib.request.Request(url, method="HEAD")
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status == 200
    except Exception:
        try:
            with urllib.request.urlopen(url, timeout=10) as r:
                return r.status == 200
        except Exception:
            return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reports", required=True, help="Batch output dir from scanner")
    ap.add_argument("--out", required=True, help="Email output dir")
    ap.add_argument("--suppression", default=None,
                    help="Opt-out list file (default: <reports>/suppression.txt)")
    args = ap.parse_args()

    if "YOUR BUSINESS ADDRESS HERE" in BUSINESS_ADDRESS:
        print("WARNING: BUSINESS_ADDRESS is still the placeholder - CAN-SPAM "
              "requires a real postal address. Set the env var before sending.")

    reports_dir = Path(args.reports)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    # Suppression resolves against the reports dir, not CWD - running from
    # another directory must never silently produce an empty opt-out list.
    suppression_file = (Path(args.suppression) if args.suppression
                        else reports_dir / "suppression.txt")
    suppressed = set()
    if suppression_file.exists():
        suppressed = {l.strip().lower() for l in
                      suppression_file.read_text().splitlines() if l.strip()}
        print(f"Suppression list: {len(suppressed)} addresses "
              f"({suppression_file})")
    else:
        print(f"WARNING: no suppression file at {suppression_file} - "
              "opt-outs will NOT be honored. Create it (one email per line).")

    # Link verification is ON by default - dead report links are the default
    # failure mode. Set VERIFY_LINKS=0 to skip (e.g. before hosting exists).
    verify_links = os.environ.get("VERIFY_LINKS", "1") != "0"

    summary_csv = reports_dir / "batch-summary.csv"
    rows = list(csv.DictReader(open(summary_csv, newline="", encoding="utf-8")))

    master = []
    clean = []
    skipped = []
    for row in rows:
        # scan_error is only set on total failure (all pages errored).
        if row.get("scan_error"):
            skipped.append((row["url"], "scan failed"))
            continue

        if not (row.get("email") or "").strip():
            skipped.append((row["url"], "no email address"))
            continue

        if (row.get("email") or "").lower() in suppressed:
            skipped.append((row["url"], "suppressed"))
            continue

        # Resolve report path relative to the reports dir - batch-summary.csv
        # stores CWD-relative paths that break if run from elsewhere.
        report_json = row.get("report_json") or ""
        report_path = reports_dir / Path(report_json).name if report_json else None
        report = {}
        if report_path and report_path.exists():
            try:
                report = json.loads(report_path.read_text(encoding="utf-8"))
            except Exception as e:
                skipped.append((row["url"], f"bad report JSON: {e}"))
                continue
        else:
            skipped.append((row["url"], "report JSON missing"))
            continue

        ok_pages = [p for p in report.get("pages", []) if not p.get("error")]
        if len(ok_pages) < MIN_SUCCESSFUL_PAGES:
            skipped.append((row["url"],
                            f"only {len(ok_pages)} pages scanned successfully"))
            continue

        violations = int((report.get("summary") or {}).get("total_violations") or 0)
        bi = (report.get("summary") or {}).get("by_impact", {})
        crit_n = int(bi.get("critical") or 0)
        sev_n = int(bi.get("serious") or 0)

        slug = Path(report_json).stem if report_json else store_domain(row["url"])
        report_link = f"{REPORT_BASE.rstrip('/')}/{slug}.html"

        if violations == 0:
            # Clean stores aren't cold-email leads, but they're perfect
            # Protection-plan prospects - keep them for a manual pitch.
            clean.append({"url": row["url"], "store": row.get("store", ""),
                          "email": row.get("email", ""),
                          "report_link": report_link})
            continue
        if crit_n + sev_n == 0:
            skipped.append((row["url"],
                            "only moderate/minor issues - not a lead"))
            continue

        if verify_links and not _link_alive(report_link):
            skipped.append((row["url"], f"report link dead: {report_link}"))
            continue

        subject, alt_subject, body = build_email(row, report, report_link)
        fu_subject, fu_body = build_followup(row, report, report_link)
        safe = "".join(c if c.isalnum() or c in "-_." else "_" for c in row["url"])[:60]
        (out_dir / f"{safe}.txt").write_text(
            f"To: {row.get('email', '')}\nSubject: {subject}\n\n{body}\n",
            encoding="utf-8",
        )
        master.append({"to": row.get("email", ""), "store": row.get("store", ""),
                       "subject": subject, "subject_alt": alt_subject,
                       "report_link": report_link, "body": body,
                       "followup_subject": fu_subject, "followup_body": fu_body})

    if clean:
        with open(out_dir / "clean-stores.csv", "w", newline="",
                  encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=["url", "store", "email",
                                              "report_link"])
            w.writeheader()
            w.writerows(clean)

    with open(out_dir / "emails.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["to", "store", "subject",
                                          "subject_alt", "report_link",
                                          "followup_subject", "followup_body",
                                          "body"])
        w.writeheader()
        w.writerows(master)

    print(f"Generated {len(master)} emails -> {out_dir}")
    print(f"Master CSV: {out_dir / 'emails.csv'}")
    for url, why in skipped:
        print(f"  skipped {url}: {why}")
    if master:
        print(f"\nSample subject: {master[0]['subject']}")
        print(f"Sample link:   {master[0]['report_link']}")


if __name__ == "__main__":
    main()
