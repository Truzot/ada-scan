# Cold Email Infrastructure Spec — execute in ~1 hour

Goal: 100–150 cold sends/day without touching truzot.partners@gmail.com reputation.
Sources: Skief Labs, Instantly, SalesHive, Gmail bulk-sender rules (Feb 2024 / Nov 2025 enforcement).

## Architecture

| Piece | Spec |
|---|---|
| Primary domain | truzot.partners@gmail.com — **never send cold email from it again** except replies. It's our "brand" address. |
| Cold domain 1 | `truzot.co` or `gettruzot.com` (~$12/yr) |
| Cold domain 2 | `truzothq.com` or `trytruzot.com` (~$12/yr) |
| Mailboxes | 2 per cold domain → 4 total cold inboxes |
| Capacity | 30–40 sends/inbox/day = **120–160/day ceiling** |
| Sending tool | Instantly.ai or Smartlead (~$30–37/mo) — rotation, warmup, unsubscribe headers built in. Manual Gmail SMTP cannot rotate safely. |

## Setup checklist (per domain)

1. Register domain (Cloudflare or Namecheap — cheap, fast)
2. Create Google Workspace OR use the sending tool's hosted mailboxes
   - Workspace: ~$7/user/mo × 4 = $28/mo — most legit-looking option
   - Alternative: mailbox providers bundled with Instantly/Smartlead
3. DNS records:
   - SPF: `v=spf1 include:_spf.google.com ~all` (or provider's)
   - DKIM: 2048-bit, provider-generated
   - DMARC: `v=DMARC1; p=none; rua=mailto:postmaster@<domain>` → tighten to
     `p=quarantine` after 2 weeks clean
   - MX records per provider
4. Forward `hello@<colddomain>` → truzot.partners@gmail.com so replies land
   in the inbox we already monitor
5. Google Postmaster Tools: verify each domain, watch spam rate weekly

## Warmup schedule (non-negotiable — 21 days minimum)

| Days | Action |
|---|---|
| 1–7 | Warmup only: 5→15 emails/day to real contacts (tool handles it). No campaigns. |
| 8–14 | 15→30/day warmup + first campaign at 10/day per inbox |
| 15–21 | Ramp campaigns to 20–25/day per inbox |
| 22+ | Full 30–40/day per inbox, monitor bounce <2%, complaints <0.1% |

If spam complaints exceed 0.1% or bounces exceed 3%: cut volume 50% for a week.

## Copy rules that protect reputation

- Every email already has: real reason for contact (their own violation
  report), CAN-SPAM footer with unsubscribe line, plain-text formatting
- One-click unsubscribe header via sending tool (Gmail/Yahoo requirement)
- NEVER attach files, never use link shorteners, report links are
  truzot.com/ada-report/*.html (our domain — already warmed by site traffic)
- Personal `from` name: "Milan | Truzot" — already in send.py

## What changes in the pipeline

- `emails/send.py` stays as-is for Gmail; for volume use the sending tool's
  CSV import (same columns work: to, subject, body)
- `sent-all.log` remains the global dedupe — export tool's sent log weekly
  and merge, or keep using --log per domain
- `ops/daily.py` triage still works — replies come to partners inbox via
  forwarding

## Cost

| Item | Cost |
|---|---|
| 2 domains | ~$24/yr |
| Google Workspace ×4 | ~$28/mo |
| Instantly/Smartlead | ~$30–37/mo |
| **Total** | **~$60/mo for 120–160 sends/day** |

At 0.3–0.5% close rate that's ~1 customer per 200–330 sends →
**1–2 customers/week** at full volume. First expected sale within days of
reaching 100+/day.
