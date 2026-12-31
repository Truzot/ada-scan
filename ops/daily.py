"""Daily sales ops for the Truzot ADA outbound machine.

One command runs the whole daily motion:

    python ops/daily.py                # triage inbox, then send --send N first-touch
    python ops/daily.py --send 15      # triage + send 15 first-touch emails
    python ops/daily.py --followup 15  # triage + send 15 follow-ups (>=3d old only)
    python ops/daily.py --triage-only  # just inbox triage, no sends

What it does:
1. TRMAGE: scans the partners inbox for (a) bounce messages -> extracts the
   failed recipient and appends it to every reports*/suppression.txt, and
   (b) human replies -> prints them for review (auto-acks are filtered).
2. SEND: pulls the next unsent rows from the consolidated queue
   (leads/outreach-queue.csv) or a --csv, paced at --delay seconds, deduped
   against sent-all.log + followup-sent.log.
3. FOLLOW-UP: same but uses followup_subject/followup_body and only emails
   addresses whose first touch is >= --min-age days old (from sent-all.log).

Credentials: GMAIL_USER / GMAIL_APP_PASSWORD env vars (same as send.py).
"""
import argparse
import csv
import sys
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
import email
import imaplib
import os
import re
import smtplib
import sys
import time
from datetime import datetime, timezone, timedelta
from email.message import EmailMessage
from email.utils import format_datetime, formataddr, make_msgid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from sendguard import (check_recipient, check_sender,  # noqa: E402
                       require_human_approved)
SENT_LOG = ROOT / "sent-all.log"
AUTO_ACK = re.compile(
    r"(auto|automated|do not reply|noreply|donotreply|mailer-daemon|postmaster|"
    r"thank you for (reaching out|contacting)|we('ve| have) received your|"
    r"ticket #|request.*received|we will (get back|respond)|business days|"
    r"unsubscribe|view in browser|notification)", re.I)
# Phrases that are ~always automated even when the subject is a plain "Re: ..."
AUTO_ACK_STRONG = re.compile(
    r"(we('ve| have) received your|thank you for (reaching out|contacting)|"
    r"your request.{0,30}(has been|been updated)|how satisfied are you|"
    r"rate your conversation|satisfaction-survey|we suspend email replies|"
    r"wandered into areas|out of office|automatic reply|this is an auto|"
    r"auto-?reply|happy holidays.{0,80}received|received your (message|email|inquiry|request)|"
    r"logged it under ticket|get back to you (within|as soon|shortly)|"
    r"happy to help you|customer (care|service|experience) team|"
    r"automated (response|reply|message)|this is an auto)", re.I)
# Scraped/junk recipient patterns - never send to placeholders or
# platform/vendor addresses that aren't the store's own contact.
BAD_RECIPIENT = re.compile(
    r"(@test\.|@example\.|email@address\.com|contact@exemple\.com|"
    r"notifyboost\.net|afterpay\.com|storefront\.com|simprosys\.com|xyz\.com|"
    r"noreply@|no-?reply@|donotreply@|mailer-daemon|postmaster@|"
    r"@sentry\.|@wixpress\.|@shopify\.com$|u003e)", re.I)
# If any of these appear in the fresh (unquoted) reply, a human is engaging -
# never auto-filter it, even if ack phrases are present.
BUY_SIGNAL = re.compile(
    r"\b(interested|pricing|price|quote[ds]?|send (me|us|the|over|pricing)|"
    r"yes[,.! ]|let's (talk|chat|connect|schedule)|schedule a|book a|"
    r"call me|jump on|demo|meeting|how much|cost|budget|purchase|sign up|"
    r"move forward|next steps|proposal)\b", re.I)
QUOTE_CUT = re.compile(r"(\nOn .{0,120}wrote:|\nFrom: |\n>+ |original message)", re.I)
BOUNCE_FROM = re.compile(r"(mailer-daemon|postmaster@|delivery.*status|undeliverable)", re.I)


def imap_connect():
    m = imaplib.IMAP4_SSL("imap.gmail.com")
    m.login(os.environ["GMAIL_USER"], os.environ["GMAIL_APP_PASSWORD"])
    m.select("INBOX")
    return m


def body_text(msg):
    parts = msg.walk() if msg.is_multipart() else [msg]
    out, html = [], []
    for p in parts:
        ct = p.get_content_type()
        if ct == "text/plain":
            pl = p.get_payload(decode=True)
            if pl:
                out.append(pl.decode("utf-8", "ignore"))
        elif ct == "text/html":
            pl = p.get_payload(decode=True)
            if pl:
                html.append(pl.decode("utf-8", "ignore"))
    if out:
        return "\n".join(out)
    # HTML-only replies (common for support desk auto-acks): strip tags so
    # ack patterns can still match instead of surfacing as "human".
    if html:
        t = re.sub(r"<style.*?</style>|<script.*?</script>", " ",
                   html[0], flags=re.S | re.I)
        t = re.sub(r"<[^>]+>", " ", t)
        return re.sub(r"\s+", " ", t)
    return ""


def suppression_files():
    return sorted(ROOT.glob("reports*/suppression.txt")) + [ROOT / "reports" / "suppression.txt"]


def add_suppression(addr):
    addr = addr.strip().lower()
    if "@" not in addr:
        return
    for f in suppression_files():
        if f.exists():
            existing = f.read_text(encoding="utf-8", errors="ignore")
            if addr in existing.lower().split():
                continue
            with open(f, "a", encoding="utf-8") as fh:
                fh.write(addr + "\n")


FIRST_TOUCH_LOGS = [ROOT / "sent.log", ROOT / "sent-all.log",
                    ROOT / "emails-round3" / "sent.log"]


def sent_addresses(log_path=SENT_LOG):
    """Merge every first-touch send log - early rounds used per-batch logs."""
    out = {}
    paths = FIRST_TOUCH_LOGS if log_path == SENT_LOG else [log_path]
    for lp in paths:
        if not lp.exists():
            continue
        for l in lp.read_text(encoding="utf-8", errors="ignore").splitlines():
            p = l.split(",")
            if p and "@" in p[0]:
                try:
                    ts = datetime.fromisoformat(p[1]) if len(p) > 1 else None
                except Exception:
                    ts = None
                # Keep the EARLIEST timestamp: follow-up sends also land in
                # sent-all.log and must not reset the first-touch clock used
                # for min_age_days eligibility.
                if p[0].strip().lower() not in out or (
                        ts and (out.get(p[0].strip().lower()) is None
                                or ts < out[p[0].strip().lower()])):
                    out[p[0].strip().lower()] = ts
    return out


def triage(days=3):
    """Returns (bounced_addrs, human_replies)."""
    m = imap_connect()
    _, data = m.search(None, f'(SINCE "{(datetime.now() - timedelta(days=days)).strftime("%d-%b-%Y")}")')
    ids = data[0].split()
    bounced, replies = [], []
    known = set(sent_addresses())
    for i in ids:
        _, raw = m.fetch(i, "(RFC822)")
        msg = email.message_from_bytes(raw[0][1])
        frm = (msg.get("From") or "").lower()
        subj = (msg.get("Subject") or "")
        if BOUNCE_FROM.search(frm) or "undeliverable" in subj.lower():
            body = body_text(msg)
            # find which of OUR sent addresses the bounce references
            for addr in known:
                if addr in body.lower() or addr in frm:
                    bounced.append(addr)
                    break
            else:
                # fall back: original-recipient header
                mo = re.search(r"(?:Final|Original)-Recipient:.*?<?([\w.+-]+@[\w-]+\.[\w.]+)",
                               str(msg), re.I)
                if mo:
                    bounced.append(mo.group(1).lower())
            continue
        # human reply = from a domain we emailed, not an auto-ack
        sender_addr = re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", frm)
        if not sender_addr:
            continue
        saddr = sender_addr.group(0).lower()
        dom = saddr.split("@")[-1]
        # did we email anyone at this domain?
        if not any(a.split("@")[-1] == dom or a == saddr for a in known):
            continue
        text = body_text(msg)[:3000]
        # Fresh reply = text before any quoted history, so BUY_SIGNAL and
        # AUTO_ACK_STRONG judge what the sender actually wrote.
        fresh = QUOTE_CUT.split(text, maxsplit=1)[0]
        auto = (AUTO_ACK.search(subj) and AUTO_ACK.search(text[:400])) \
            or bool(AUTO_ACK_STRONG.search(fresh[:500]))
        if auto and not BUY_SIGNAL.search(fresh[:1200]):
            continue
        replies.append((saddr, subj, fresh[:600].replace("\n", " ")
                        if fresh else text[:600].replace("\n", " ")))
    m.logout()
    for b in set(bounced):
        add_suppression(b)
    return sorted(set(bounced)), replies


def load_queue(csv_path, followup=False):
    rows = list(csv.DictReader(open(csv_path, newline="", encoding="utf-8")))
    if followup:
        rows = [r for r in rows if r.get("followup_subject")]
    return [r for r in rows if r.get("to")]


def send_rows(rows, limit, delay, followup, log_path, min_age_days=None,
              fu_log_path=None, allow_role_inboxes=False):
    require_human_approved(True, "email send")  # main() gates on the flag
    user = os.environ.get("GMAIL_USER")
    password = os.environ.get("GMAIL_APP_PASSWORD")
    if not user or not password:
        sys.exit("Set GMAIL_USER and GMAIL_APP_PASSWORD env vars first.")
    check_sender(user)

    first_touch = sent_addresses(SENT_LOG)
    fu_log = Path(fu_log_path) if fu_log_path else ROOT / "followup-sent.log"
    fu_sent = sent_addresses(fu_log)

    todo = []
    seen = set()
    skipped_role = 0
    for r in rows:
        to = r["to"].strip().lower()
        if to in seen or BAD_RECIPIENT.search(to):
            continue
        if not allow_role_inboxes and check_recipient(to):
            skipped_role += 1
            continue
        seen.add(to)
        if followup:
            if to in fu_sent:
                continue
            ts = first_touch.get(to)
            if min_age_days and (not ts or
                                 datetime.now(timezone.utc) - ts < timedelta(days=min_age_days)):
                continue
        else:
            if to in first_touch:
                continue
        todo.append(r)
        if len(todo) >= limit:
            break
    if skipped_role:
        print(f"role-inbox block: skipped {skipped_role} recipients")
    print(f"{len(todo)} to send")
    if not todo:
        return 0

    sent = 0
    with smtplib.SMTP("smtp.gmail.com", 587, timeout=30) as smtp:
        smtp.ehlo(); smtp.starttls(); smtp.ehlo()
        smtp.login(user, password)
        for i, row in enumerate(todo, 1):
            to = row["to"].strip()
            msg = EmailMessage()
            msg["From"] = formataddr(("Milan | Truzot", user))
            msg["To"] = to
            msg["Subject"] = (row["followup_subject"] if followup
                              else row["subject"])
            msg["Date"] = format_datetime(datetime.now(timezone.utc))
            msg["Message-ID"] = make_msgid(domain="truzot.com")
            msg["List-Unsubscribe"] = f"<mailto:{user}?subject=unsubscribe>"
            msg["List-Unsubscribe-Post"] = "List-Unsubscribe=One-Click"
            msg.set_content(row["followup_body"] if followup else row["body"])
            try:
                smtp.send_message(msg)
                sent += 1
                with open(log_path, "a", encoding="utf-8") as f:
                    f.write(f"{to.lower()},{datetime.now(timezone.utc).isoformat()}\n")
                if followup:
                    with open(fu_log, "a", encoding="utf-8") as f:
                        f.write(f"{to.lower()},{datetime.now(timezone.utc).isoformat()}\n")
                print(f"[{i}/{len(todo)}] sent -> {to}")
            except Exception as e:
                print(f"[{i}/{len(todo)}] FAILED -> {to}: {e}")
            if i < len(todo):
                time.sleep(delay)
    return sent


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default=str(ROOT / "leads" / "outreach-queue.csv"),
                    help="Queue CSV (default: leads/outreach-queue.csv)")
    ap.add_argument("--send", type=int, default=0, help="First-touch emails to send")
    ap.add_argument("--followup", type=int, default=0, help="Follow-up emails to send")
    ap.add_argument("--delay", type=float, default=45.0)
    ap.add_argument("--min-age", type=int, default=3,
                    help="Follow-ups only to first touches >= N days old")
    ap.add_argument("--fu-log", default=None,
                    help="Dedup log for follow-ups (default: "
                         "followup-sent.log in repo root)")
    ap.add_argument("--triage-only", action="store_true")
    ap.add_argument("--days", type=int, default=3, help="Inbox lookback days")
    ap.add_argument("--confirm-human-approved", action="store_true",
                    help="REQUIRED to send anything. A human reviewed and "
                         "approved this exact send.")
    ap.add_argument("--allow-role-inboxes", action="store_true",
                    help="Override the role-inbox block for sends.")
    args = ap.parse_args()

    sending = bool(args.send or args.followup)
    if sending:
        require_human_approved(args.confirm_human_approved, "email send")

    bounced, replies = triage(args.days)
    print(f"triage: {len(bounced)} bounces suppressed, {len(replies)} human replies")
    for b in bounced:
        print(f"  BOUNCE -> suppressed: {b}")
    for frm, subj, txt in replies:
        print(f"  REPLY {frm} | {subj}\n    {txt[:200]}")
    if args.triage_only or (not args.send and not args.followup):
        return

    rows = load_queue(args.csv, followup=bool(args.followup))
    if not rows:
        sys.exit(f"No rows in {args.csv} - build the queue first")
    if args.send:
        send_rows(rows, args.send, args.delay, followup=False,
                  log_path=SENT_LOG,
                  allow_role_inboxes=args.allow_role_inboxes)
    if args.followup:
        send_rows(rows, args.followup, args.delay, followup=True,
                  log_path=SENT_LOG, min_age_days=args.min_age,
                  fu_log_path=args.fu_log,
                  allow_role_inboxes=args.allow_role_inboxes)


if __name__ == "__main__":
    main()
