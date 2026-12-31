# Truzot Revenue Pathway — Evidence-Based

Researched Dec 2026. Every claim cites its source. This is the prioritized
channel plan for the ADA/WCAG remediation business.

> **RESET Dec 31, 2026:** High-volume automated cold email from
> `truzot.partners@gmail.com` is permanently banned (deliverability +
> credibility damage; see OPS.md). GTM is now human-in-the-loop:
> 10–15 deeply researched, personally approved touches/day max, named
> decision-makers only, conversation-first CTAs (no cold Stripe links).
> The machine now produces *Loom sales packets*, not blasts.

## 1. Demand evidence (why anyone buys)

| Fact | Source |
|---|---|
| 3,117 ADA web lawsuits filed in federal court 2025, **+27% YoY**; 3,948 counting state courts per EcomBack | Seyfarth Shaw, EcomBack 2025 reports |
| Website suits = **36% of all ADA Title III filings** — fastest-growing category | Seyfarth |
| Hotspots: NY 1,021+, FL +51%, CA +62%, **IL +526%** | EcomBack state table |
| Demand-letter settlement: **$5k–$25k typical; small biz often <$10k**; defense through trial $15k–$25k+ | Accessible.org, Labrador Accessibility, Kat ADA |
| Settling does NOT fix the site — same plaintiff bar re-sues; remediation is the real purchase | Multiple sources |
| **EAA live since June 28, 2025**: every e-commerce site selling to EU consumers must be accessible; applies to non-EU sellers too | EUR-Lex, ACM, Bird & Bird |
| **Dec 17, 2026: FTC opened accessiBe refund claims** — 8,960 businesses emailed; $1M fund; licenses bought Mar 2019–Feb 2023; claims deadline Mar 17, 2027 (ftc.gov/accessiBe, refund admin Rust Consulting) | FTC announcement Dec 17, 2026 |

**Implication:** the FTC refund notices are a *timely, factual, non-spammy*
 opener for overlay-replacement outreach — "you may qualify for an accessiBe
 refund AND your site still has N violations" is news, not a pitch.

## 2. Competition evidence (where the gap is)

- Shopify app market: **59 accessibility apps**. Median entry price **$19/mo**.
  Overlays (accessiBe $59, UserWay $49, EqualWeb ~$39) sell widgets $5–60/mo.
- Code-level fixers exist but at agency prices: **Patrol $200/mo, TestParty
  $599/mo** — nobody owns "Shopify code remediation" at SMB pricing.
- accessiBe ~$30M revenue / 100k+ sites; UserWay $12M ARR — the market pays,
  but overlays **don't prevent lawsuits** (FTC $1M fine Apr 2025 + refund
  program Dec 2026).
- Our position: audit + fixed-price remediation sprint + protection plan.
  Cold Stripe checkout is dead — sales happen on a call after a free
  video walkthrough.

## 3. GTM playbook (current — supersedes everything below)

### Channel #1 — Shopify Dev / CRO Agencies (white-label partner) — HIGHEST LEVERAGE
One agency "yes" = their entire client roster + they already have client
trust. Target: 50 small/mid Shopify dev & CRO agencies (2–30 employees),
**named founders/technical directors only**.
- Build list: `leads/candidates-agencies.txt` + Apollo/LinkedIn research.
- Pitch: white-label ADA diagnostic + fix list when their clients get ADA
  demand letters or ask about accessiBe/UserWay replacement. Rev-share
  25–30% on referred audits.
- Output: Loom packet per agency (`ops/make_loom_packets.py` pattern) —
  record a 60s "here's what we found on a shared prospect" clip.

### Channel #2 — Mid-market overlay stores ($1M–$15M rev est.)
We have 92+ overlay-detected stores in scan data. Filter OUT enterprises
(Gymshark etc. — in-house legal). Opener: the Dec 17, 2026 FTC accessiBe
refund notice (verified above) + "your site still has N violations our
scanner found". Loom packet shows the exact broken element.

### Channel #3 — Recently sued small/mid brands — HUMAN REVIEW ONLY
Mizrahi Kroub pipeline (587 cases, ~20–50/week, NY State Supreme Court)
+ SDNY serial filers keeps producing fresh defendants. **No auto-send.**
Generate research briefs only; Milan decides case-by-case. Filter out
enterprises.

### Channels on ice (not dead, not now)
- High-volume cold email blasts — BANNED (see OPS.md)
- Google Ads — needs GA ID + budget approval from Milan
- Shopify app — month 2–3, after channels prove conversion
- LinkedIn manual outreach — Milan's 20 min/day, templates in
  OUTREACH-KIT.md / LINKEDIN-OUTREACH.md
- SEO/content — 3 posts live, keep 2/mo cadence

## 4. Sales motion (replaces cold checkout)

```
Loom packet (free 60s clip of THEIR broken element)
  → "want the full walkthrough?" reply
  → 10-min call / async video
  → warm Stripe checkout (/pay link sent post-call only)
```

Report pages and homepage now push: **free video walkthrough** (primary)
and **free top-5 fix checklist** (secondary). Stripe links exist only for
post-conversation checkout.

### Email hygiene (enforced in code — sendguard.py)
- Sender MUST be custom domain (Google Workspace/M365 + SPF/DKIM/DMARC).
  Free webmail (Gmail/Outlook/Yahoo/etc.) = hard refuse.
- Role inboxes (info@/support@/hello@/sales@/legal@/press@ …) blocked by
  default — named decision-makers only (Founder, CEO, Head of E-commerce,
  VP Digital, Technical Director).
- `--confirm-human-approved` flag required on every send — a human must
  have reviewed the exact list + copy.
- Volume cap: 10–15/day. Deliberate, researched, personal.

### Follow-up cadence (max 2 touches after first)
- Day 4: polite bump referencing the Loom clip.
- Day 10: break-up ("closing the file unless I hear otherwise").
- No day-14+ sequences. Respect inboxes.

## 5. Jan 2027 success metrics (what we track now)

| Metric | Target |
|---|---|
| Personalized packets sent | 30–50 in January |
| Positive human replies | >10% of sends |
| Loom clips requested / watched | track per prospect |
| Calls booked | 3–5+ |
| First paid pilot / agency partnership | 1+ |

NOT tracked anymore: emails blasted, reports generated, raw page views
(bot-inflated). Funnel stats now separate engaged humans from security
scanners (see `/api/admin/funnel-stats`).

## 6. Unit economics sanity check

- blended revenue per customer ≈ audit + remediation sprint ($500–$5,000
  scoped) + ~30% take protection ≈ **$1,000–$3,000+ Y1**
- conversation-first sales support higher ACV than cold checkout did
- 3–5 calls/mo at even 20% close = 1 customer/mo ≈ **$1–3k/mo** early,
  compounding via agency channel

## Channel history (kept for reference)

### Channel 6 (Dec 24): Overlay-replacement campaign
92 profiled stores already pay for an accessibility overlay
(UserWay/accessiBe/EqualWeb/AudioEye) yet still carry violations.
`overlay-stores.json` = the list. Now folded into Channel #2 above
with the ICP filter + FTC-news opener.

### Channel 7 (Dec 24/30): Freshly-sued defendants
ADA Title III web complaints are public record, filed ~daily in SDNY
(Joseph & Norinsberg, Gottlieb & Associates) and ~20–50/week in NY State
Supreme Court by Mizrahi Kroub LLP (587 cases tracked by
thesamuellawfirm.com/ada-lawsuit-tracker/mizrahi-kroub/).
Pipeline: sued-companies.csv → probe_leads.py → prospects-sued*.csv →
scanner → reports-sued*/ → make_sued_campaign.py (case-citing copy).
v1: 27 pitches sent (Gymshark 503 viol, Erik's Bike Shop 100, Cardo 172,
Cavern Club 200, PVOLVE 177, Paleovalley 143+overlay, Tracksmith 85,
Marine Layer 120, Nanamica 121). ~85% of auto-guessed domains were dead —
verify before pitching. Now Channel #3: human-reviewed briefs only.

CAVEAT: never promise legal outcomes. Copy says 'documented remediation
record' — the artifact counsel wants — not 'we'll win your case.'

### Retired motions
- Batch cold-email blasts to role inboxes (Dec 18–31: ~500 sends,
  63 raw report views, $0). Post-mortem: wrong inbox, invisible-risk
  product, holiday timing, single-Gmail deliverability ceiling.
  Lesson retained: the scanner + report engine + funnel instrumentation
  are the durable assets; the outreach wrapper was the failure.
