# Truzot ADA — Fulfillment Runbook

> **⚠️ GTM RESET (Dec 31, 2026):** Automated cold email blasts are
> PERMANENTLY BANNED. No email may be sent without
> `--confirm-human-approved`, a custom-domain sender (never `@gmail.com` —
> hard-refused by `sendguard.py`), named decision-maker recipients only
> (role inboxes blocked by default), and human review of the exact list.
> Volume cap: 10–15/day. Current motion = Loom sales packets
> (`ops/make_loom_packets.py`) → human-recorded clip → reply → call →
> warm checkout. See REVENUE.md §3–5 for the full playbook.

What to do when money lands. Two products: **$497 Audit** (one-time) and
**$299/mo Protection** (subscription) / **$599/mo Managed**.

## 1. Sale alert arrives (hello@truzot.com)

The Stripe webhook emails `ADA sale: $XXX — <client_reference_id>`.

- `client_reference_id` = report slug (e.g. `knix-com`) → the lead's report is
  at `https://truzot.com/ada-report/<slug>.html`
- `direct/site` or a `plink_...` id → buyer came from truzot.com pricing; ask
  for their store URL in the kickoff reply

## 2. Kickoff (same day)

Reply to the buyer:

> Thanks — you're in. To start the audit I need: (1) your Shopify store URL,
> (2) a staff/Collaborator account on the store OR a duplicate-theme invite
> (we never touch live without approval), (3) the top 3 pages that matter
> (usually home, best-seller PDP, cart). Audit takes ~3–5 business days;
> you'll get a prioritized fix list + fixed-price remediation quote.

For **Protection**: same intake, then add them to the watchlist (below).

## 3. Audit delivery (~3–5 days)

1. Run the scanner deeper than the sales report: more pages (collection,
   search, cart drawer, checkout-adjacent), keyboard-trap pass.
2. Write the audit doc: violations grouped by plaintiff-target likelihood
   (checkout/cart first), each with the actual theme file + fix.
3. Deliver PDF/report link + fixed-price remediation quote.
4. **Ask for the testimonial + logo permission** in the delivery email —
   first case study is the highest-leverage asset we have.

## 4. Protection plan ($299/mo) — the recurring product

Weekly cadence per store:

- Rescan top pages with `python -m scanner --url <store> --out reports/protection/<slug>-<date>`
- Diff vs last scan → new violations = theme/app updates broke something
- Monthly: dated **Conformance Log** (PDF) — scan date, pages covered,
  violation counts, fixes shipped. This is the legal-defense artifact.
- Quarterly: suggest a fresh full audit.

Track active stores in `leads/protection-clients.csv` (create on first sale):
`store_url,buyer_email,stripe_sub_id,start_date,next_scan_due,last_scan_violations`

## 5. Managed ($599/mo)

Everything in Protection + monthly remediation sprint (we ship the fixes,
not just the report). Requires Shopify Collaborator access.

## 6. Billing ops

- Stripe customer portal link can be sent for plan changes/cancel
- Refund policy: 7-day audit guarantee (see /legal/refund) — honor it fast,
  it's cheap insurance for reputation
- Invoices: Stripe sends automatically; forward to buyer on request

## 7. What NOT to do

- Don't promise lawsuit outcomes — "engineers, not lawyers" is on every page
- Don't touch a live theme without written approval
- Don't skip the Conformance Log — it's the thing they actually pay monthly for

## Outreach sequence — RETIRED (Dec 31)

The 3/4-touch automated sequence below is suspended. It exists for
historical reference only — do NOT run `--send`/`--followup` without
`--confirm-human-approved`, and even then only for human-approved lists.

<details><summary>Legacy sequence docs (archived)</summary>

Touch 1 = first-touch cold email (`ops/daily.py --send N`, logs to `sent-all.log`).
Touch 2 = day-3 bump (`--followup N`, dedup `followup-sent.log`).
Touch 3 = day-7 new-angle bump and Touch 4 = day-14 break-up:

```
python emails/make_followups.py     # regenerates emails-fu2/, emails-fu3/ CSVs
python ops/daily.py --followup 15 --min-age 7  --fu-log emails-fu2/sent.log
python ops/daily.py --followup 15 --min-age 14 --fu-log emails-fu3/sent.log
```

NOTE: send fu2/fu3 CSVs via `emails/send.py --csv <dir>/emails.csv --followup`
directly, or via daily.py pointing --fu-log at each stage's sent.log — do NOT
mix stages in followup-sent.log or day-3 bumps will crowd out later touches.

Eligibility: fu2 = first touch >=7d old, fu3 = >=14d. Oldest send 2026-12-18,
so fu2 starts ~Dec 25, fu3 ~Jan 1. make_followups.py skips suppressed/bounced
addresses and anyone already sent that stage.

</details>

## Daily loop (new GTM)

1. `python ops/daily.py --triage-only` — inbox triage only (read-only).
2. `python ops/make_loom_packets.py --n 10 --overlay-only` — today's
   review queue lands in `loom-queue/QUEUE.md` + `queue.csv`.
3. Milan reviews queue, verifies named contacts (LinkedIn), records
   Looms, sends <=10 personalized emails/day via send.py with
   `--confirm-human-approved` from the custom-domain mailbox.
4. Track replies → calls → warm Stripe checkout links (send post-call
   only; links live in Stripe dashboard / OPS fulfillment notes).

## Send-ops rule (learned Dec 24): never run two senders concurrently

send.py logs to ./sent.log by default while daily.py logs to
sent-all.log. Two parallel send jobs read the logs BEFORE either
writes, so overlapping lists double-send (5 overlay stores got generic
+ overlay pitch minutes apart on Dec 24). daily.py dedupes across both
logs, but ad-hoc send.py runs do not - always check sent-all.log AND
sent.log before launching, and run one sender at a time.

Update (Dec 26): a leftover background send.py from a previous session
kept running across a context break and double-sent 8 fu2 follow-ups
minutes apart. Before launching ANY sender, check for live senders:
`Get-CimInstance Win32_Process -Filter "Name='python.exe'" | ?
CommandLine -like '*send.py*'` and kill strays first.

## Campaign-CSV send rule (learned Dec 27, costly)

send.py --log sent-all.log does NOT dedup against sent.log or
per-campaign sent.log files. The Dec-24 sued batch logged to
./sent.log, so a send.py --log sent-all.log run on emails-sued/
re-sent 3 already-contacted defendants before being killed.

RULE: for ANY csv that might contain previously-contacted rows,
use `ops/daily.py --csv <file> --send N` - its dedup merges
sent.log + sent-all.log + emails-round3/sent.log. Only use
send.py --log for CSVs you know are 100% fresh, and always with
the union in mind. After every send, verify no address appears in
two logs within the same hour.

## send.py dedup hazard (learned Dec 25)

send.py dedupes ONLY against its --log file (default ./sent.log).
NEVER run it on leads/outreach-queue.csv - that file contains hundreds
of already-emailed addresses and send.py would resend them all. Use it
only on per-campaign CSVs (emails-*/emails.csv), or always pass
--log sent-all.log when the CSV may contain previously-contacted rows.
For queue sends use ops/daily.py which merges all logs.

## Funnel measurement (added Dec 29)

All ada-report pages fire ada_report_view / ada_report_cta_click ->
/api/track-funnel -> Supabase funnel_events. Read aggregates via:

  curl -H "Authorization: Bearer $FUNNEL_STATS_TOKEN" \
    "https://www.truzot.com/api/admin/funnel-stats?days=7"

(token in Vercel env FUNNEL_STATS_TOKEN; falls back to CRON_SECRET.
Use www.truzot.com - apex 307-redirects and drops the auth header.)

HAZARD: reports generated by scanner runs BEFORE the beacon patch lack
the snippet - patch_report_ctas.py retrofit covers CTA but batch8 needed
a manual beacon inject (done Dec 29). After any publish_reports.py run,
verify a fresh report contains 'track-funnel'.

## Retarget sends (added Dec 31)

Prospects who OPEN report pages (funnel_events ada_report_view) but
don't click get a manual second touch via emails-retarget/. These are
NOT first-touch - daily.py --send skips them (already in sent-all.log).
Use emails/send.py --log emails-retarget/sent.log instead.

$97 tripwire: Stripe payment link plink_1UsbjVJHANZxEC2ZfjqCsdhN
(https://buy.stripe.com/8x26oI4vG6kfdHS61NcQU05) = "ADA Priority Fix
List" - top-10 fixes in plain English within 48h, credited to audit.
Fulfillment is manual/semi-auto from report JSON - watch for orders.
