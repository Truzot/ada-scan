# ADA Scan

WCAG 2.2 AA scanner for Shopify & WooCommerce stores. Crawls the pages
plaintiffs' lawyers check (home, collection, product, cart, search), runs
axe-core, detects accessibility-overlay widgets, and flags keyboard traps.

Built for scan-first outbound: run it on a prospect's store, attach the
report, and the email writes itself.

## Setup

```bash
pip install -r requirements.txt
python -m playwright install chromium
```

## Usage

```bash
python -m scanner https://brand.com --out brand-report
```

Auto mode detects the platform (Shopify via `/products.json`, WooCommerce via
the Store API) and scans the relevant paths — `/`, collections/shop, a
discovered product page, cart, search, and an accessibility page if present.
404s are skipped, stores behind a password page are reported as such, and a
product is added to cart first on Shopify so the cart page reflects a real
shopper session. Or pass explicit paths:

```bash
python -m scanner https://brand.com --pages /,/products/foo,/cart
```

Outputs `ada-report.json` (full data) and `ada-report.html` (shareable).
Exit code is 2 when violations are found - usable in scripts/CI.

## Batch mode (outbound pipeline)

Scan a whole prospect list at once. CSV needs a header row with these columns
(extra columns ignored):

```csv
url,name,email,store
colourpop.com,Founder Name,founder@brand.com,ColourPop
```

```bash
python -m scanner --csv prospects.csv --out reports/
python -m scanner --csv prospects.csv --out reports/ --limit 50   # first N only
python -m scanner --csv prospects.csv --out reports/ --proxy http://user:pass@host:port
```

Use `--proxy` with a **US residential proxy** for real batches - datacenter
IPs get 403/429 bot challenges from Shopify stores (Cloudflare, etc.) and the
scanner will report challenge pages instead of stores.

Batch mode resumes automatically: stores whose `<slug>.json` already exists
in `--out` are skipped (their summaries are carried into
`batch-summary.csv`), so re-running a partially-failed list is safe.

Produces `reports/<store>.json` + `.html` per store and
`reports/batch-summary.csv` sorted by violation count - the merge file for
personalized outreach emails.

## What it detects

- All axe-core WCAG 2.2 AA violations, grouped by impact (critical/serious/...)
- Overlay widgets: AccessiBe, UserWay, EqualWeb, AudioEye (script/global
  signatures — page text mentions don't count)
- Keyboard focus traps (WCAG 2.1.2) on the cart flow, with correct ARIA
  modal-containment handling (Escape-tested before flagging)

Reports are timestamped and include scanner/axe versions, viewport, locale,
and an automated-coverage disclaimer. Counts are violation *instances* across
pages — a site-wide header bug counts once per page.

## Email generation

```bash
python emails/generate.py --reports reports/ --out emails/
```

Writes `emails.csv` (to, subjects, A/B subject, report link, day-3 follow-up,
body) plus one `.txt` per prospect, and `clean-stores.csv` for zero-violation
stores (Protection-plan prospects, not cold-email leads). Skips stores with
scan failures, fewer than 3 successfully scanned pages, moderate/minor-only
issues, zero critical+serious issues, or entries in `suppression.txt`.
`BUSINESS_ADDRESS` defaults to Truzot's postal address (override via env var
if it ever changes); `REPORT_BASE` defaults to truzot.com/ada-report.
`suppression.txt` (one opted-out email per line, lowercase) lives in the
reports dir - `reports/suppression.txt` exists but is empty; append any
address that replies "no" or unsubscribes. Missing file prints a warning.
Report links are HEAD-verified by default (`VERIFY_LINKS=0` to skip) and the
HTML reports are `noindex` for privacy. Keyboard-trap findings are only
claimed in emails after a headed re-check sets `meta.trap_verified`
(`--confirm-trap`).

## Publishing reports

Email links point at `https://truzot.com/ada-report/<slug>.html`. Publish
after every batch, **before** generating/sending emails:

```bash
python publish_reports.py reports/
```

Copies `reports/*.html` into the truzot repo's `public/ada-report/` and
pushes (auto-detects `../truzot`, or `--truzot-repo PATH`, or `$TRUZOT_REPO`;
`--dry-run` to preview). Reports are `noindex,nofollow` so they stay out of
search while the link works for the recipient. Verify one link returns 200
after Vercel deploys (~1 min) before launching a send.

## Roadmap

- [ ] Shopify theme remediation via Theme API / GitHub PR
- [ ] Conformance evidence ledger (dated scan history)
- [x] Batch mode over a CSV of stores (Store Leads / BuiltWith export)
- [x] Email report generation for outbound sequences
- [x] Hosted report links (publish_reports.py -> truzot.com/ada-report/)
- [x] Suppression list honored at email-generation time
- [ ] Sender-side suppression check + List-Unsubscribe header (Zoho/script)
- [ ] Parallel workers for large prospect lists
