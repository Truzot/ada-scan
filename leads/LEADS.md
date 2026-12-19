# Truzot ADA — Prospect Leads

Master lead file for batched cold outreach. Pipeline:

```
leads/candidates.txt  →  leads/probe_leads.py  →  leads/probe_browser.py
        (domain|Name|Category)        (urllib pass)         (Playwright pass for bot-walled sites)
                                    ↓
                    leads/prospects-master.csv   ← feed THIS to the scanner
                                    ↓
python -m scanner --csv leads/prospects-master.csv --out reports-batchN --proxy <residential>
python publish_reports.py reports-batchN
python emails/generate.py --reports reports-batchN --out emails-batchN
python emails/send.py --csv emails-batchN/emails.csv --limit 50
```

## Files

| File | What it is |
|---|---|
| `candidates.txt` + `candidates2.txt` | `domain\|Store Name\|Category` — ~225 US DTC brands (Beauty, Apparel, Supplements, Food & Bev, Home, Jewelry, Fitness, Pet, Baby) |
| `prospects-master.csv` | Batch-1 results: 133 domains → **68 qualified** (Shopify + verified-domain email) |
| `prospects-batch2.csv` | Batch-2 results: 92 domains → **36 qualified** |
| `scan-batch1.csv` | 45 qualified leads → **scanned** → `reports-batch1/` → **39 emails staged** in `emails-batch1/` |
| `scan-batch2.csv` | **32 qualified leads ready to scan** (batch-2 minus dupes/already-scanned) |
| `probe_leads.py` | Fast pass: Shopify detection (`/products.json`, Shopify markers) + email scrape of contact paths. Usage: `python leads/probe_leads.py <in.txt> <out.csv>` |
| `probe_browser.py` | Slow pass: retries bot-blocked domains in real Chromium, 3-way shardable. `python leads/probe_browser.py <shard> <nshards> [csv]` then `python leads/probe_browser.py merge [csv]` |

## Batch rules (do not skip)

- **Scan before emailing.** `generate.py` requires a report JSON per row — never email a store you haven't scanned.
- **Suppression first.** Add every "no" reply / bounce to `reports-batchN/suppression.txt` before the next batch.
- **Volume.** ≤50 sends/day from `truzot.partners@gmail.com`. For real scale use a cold-email tool.
- **Priority order:** stores with `platform=shopify` + `email` + known overlay (AccessiBe/UserWay in scan) convert best — lead with "even with AccessiBe" subject variant (already in `generate.py` subject_alt).
- `all_emails` column has alternates if the primary bounces.

## Already-contacted stores (do NOT re-email)

Death Wish Coffee, Hill House Home, Cuts, HiSmile, Brightland, Glow Recipe, Wildbird, Immortals, True Classic, Spanx, Tentree, Vuori, Negative Underwear, Avocado, Buffy, Burrow, Casper, DreamCloud, Parachute, SKIMS, SNOWE, Stussy (no email found), Medley (no email), Tuft & Needle (no email), Fashion Nova (clean store).

Sent via `reports-sourced`, `reports-round2`, `reports-round3` batches — see `emails*/sent.log`.
