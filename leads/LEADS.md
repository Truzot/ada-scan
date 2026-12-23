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
| `candidates.txt` + `candidates2.txt` + `candidates3.txt` + `candidates4.txt` | `domain\|Store Name\|Category` — ~289 US DTC brands (candidates4 = Grips top-100 Shopify domains not already probed) |
| `prospects-master.csv` | Batch-1 results: 133 domains → **68 qualified** (Shopify + verified-domain email) |
| `prospects-batch2.csv` | Batch-2 results: 92 domains → **36 qualified** |
| `prospects-batch3.csv` | Batch-3: 35 domains → **13 qualified** (browser probe rescued most) |
| `prospects-batch4.csv` | Batch-4 (Grips top-100 Shopify): 64 domains → **36 qualified**, 30 after email-domain filter |
| `scan-batch1.csv` | 45 qualified leads → **scanned** → `reports-batch1/` → **39 emails staged** in `emails-batch1/` |
| `scan-batch2.csv` | 32 qualified leads → **scanned** → `reports-batch2a/b/c/` |
| `scan-batch3.csv` | 13 qualified leads → **scanning** → `reports-batch3a/b/` |
| `scan-batch4.csv` | 30 qualified leads → **scanned** → `reports-batch4/` (merged from shards a/b/c) |
| `emails-batch1/emails.csv` | 39 staged emails — AWAITING SEND (respect ≤50/day; recommend ~15–20/day, highest violations first) |
| `emails-batch2/emails.csv` | 29 staged — **15 sent** via `emails-send1/emails.csv` (top viol: Byoma 506, Bulletproof 378, Medicube 369, Frame 355…) |
| `emails-batch3/emails.csv` | 11 staged — remainder included in `emails-send1` top-15 |
| `emails-batch4/emails.csv` | **27 staged — AWAITING SEND** (KBDfans 450, TheProsCloset 416, EcoFlow 408 w/ EqualWeb, Beis 241, ThirdLove 239, Aventon 239…) |
| `sent-all.log` | Global dedup log — pass `--log sent-all.log` to send.py for every future batch |
| `master.csv` | Consolidated qualified-lead master (200 rows, deduped across all batches) |
| `candidates6.txt` | **11,905 domains** — top .com Shopify stores by monthly visits from the 1.9M-store master dataset; urllib probe running → `prospects-batch6.csv` |
| `prospects-batch5.csv` | 230 domains → **51 qualified** (browser rescue: urllib got 7) → `scan-batch5.csv` (46 after email filter) → scanning in `reports-batch5a/b/c` |
| `../ops/daily.py` | **Daily ops command**: `python ops/daily.py --send 15` (triage inbox→suppression, send next queue rows) · `--followup 15` (bounces→suppression, 3d+ follow-ups) · `--triage-only`. Queue = `leads/outreach-queue.csv` (125 rows, violation-sorted) |
| `../OPS.md` | Fulfillment runbook — what to do when a sale alert arrives (audit delivery, protection cadence, conformance log) |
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

## Email verification (added Dec 23)

Scraped emails bounce ~3%+ if unverified - above the 2% sender-reputation
danger line. Before any send batch:

    python leads/verify_emails.py leads/outreach-queue.csv

It SMTP-probes every unsent address (MX + RCPT TO) and writes dead ones to
leads/bad-emails.txt. Remove BAD rows from the queue and add them to
suppression so rebuilds never re-add them. UNKNOWN = catch-all server,
keep them.
