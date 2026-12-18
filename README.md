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

Auto mode scans `/`, `/collections/all`, a discovered product page, `/cart`,
`/search`, and `/pages/accessibility`. Or pass explicit paths:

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
```

Produces `reports/<store>.json` + `.html` per store and
`reports/batch-summary.csv` sorted by violation count - the merge file for
personalized outreach emails.

## What it detects

- All axe-core WCAG 2.2 AA violations, grouped by impact (critical/serious/...)
- Overlay widgets: AccessiBe, UserWay, EqualWeb, AudioEye (script signatures)
- Keyboard focus traps on cart/checkout (the #1 ADA lawsuit trigger)

## Roadmap

- [ ] Shopify theme remediation via Theme API / GitHub PR
- [ ] Conformance evidence ledger (dated scan history)
- [ ] Batch mode over a CSV of stores (Store Leads / BuiltWith export)
- [ ] Email report generation for outbound sequences
