# Cold Email Infrastructure Spec — UPDATED for human-in-the-loop GTM

> **Dec 31, 2026 reset:** volume target is now **10–15 deeply researched,
> human-approved emails/day** — not 100–150 blasts. Infrastructure below
> still applies but is needed for *trusted-domain* sending (deliverability
> + credibility), not volume. `sendguard.py` hard-refuses any `@gmail.com`
> or other free-webmail sender; Workspace/M365 on a custom domain is
> REQUIRED before any send.py/daily.py send is possible.

Goal: trustworthy sending from a real business domain for personalized
outreach (Loom packets, warm replies, follow-ups).
Sources: Skief Labs, Instantly, SalesHive, Gmail bulk-sender rules (Feb 2024 / Nov 2025 enforcement).

## Architecture

| Piece | Spec |
|---|---|
| Primary domain | truzot.partners@gmail.com — **read/reply only, never cold-send** (sendguard.py refuses it) |
| Sending domain | NEW dedicated domain decision pending (Milan) — candidates: truzot.co / gettruzot.com / dedicated ADA brand domain if the business moves off truzot.com |
| Mailboxes | 1–2 on the sending domain (Google Workspace or M365) |
| Capacity | 10–15 sends/day is the GTM cap — warmup to ~20/day is plenty |
| Sending | `emails/send.py` / `ops/daily.py` with `SMTP_HOST` env (smtp.gmail.com for Workspace) — or manual for <=15/day |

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

## Warmup schedule (still applies — 14 days minimum at low volume)

| Days | Action |
|---|---|
| 1–7 | Warmup: 3→10 real emails/day to contacts, no campaigns |
| 8–14 | Up to ~15/day; begin human-approved sends |
| 15+ | Hold at 10–15/day — the GTM cap is deliberate, not technical |

If spam complaints exceed 0.1% or bounces exceed 3%: pause sends, fix list.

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
| 1 sending domain | ~$12/yr |
| Google Workspace ×1–2 | ~$7–14/mo |
| **Total** | **~$15–25/mo** |

At human-in-the-loop volumes the economics are calls booked, not sends:
30–50 packets/mo → 3–5 calls → 1+ pilot/agency partner.
