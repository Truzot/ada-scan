"""Send generated outreach emails via Gmail SMTP (STARTTLS).

Reads the master emails.csv produced by generate.py and sends each row as a
plain-text email. Credentials come from env vars - never hardcode them:

    GMAIL_USER=truzot.partners@gmail.com
    GMAIL_APP_PASSWORD=<16-char app password>

    python emails/send.py --csv emails/emails.csv --limit 10

Safety features:
- --limit N caps how many go out per run
- sent.log records every successful send; already-sent addresses are skipped
  on re-run (delete lines to resend deliberately)
- --delay seconds between messages (default 45 - Gmail tolerates small
  batches but bursts look like spam)
- Adds List-Unsubscribe header (CAN-SPAM) and proper Message-ID/Date
"""
import argparse
import csv
import os
import smtplib
import sys
import time
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import format_datetime, formataddr, make_msgid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sendguard import (check_recipient, check_sender,  # noqa: E402
                       require_human_approved)

SENT_LOG = "sent.log"


def already_sent(to: str, log_path) -> bool:
    if not os.path.exists(log_path):
        return False
    with open(log_path, encoding="utf-8") as f:
        return any(l.split(",", 1)[0].strip().lower() == to.lower()
                   for l in f if l.strip())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", required=True, help="emails.csv from generate.py")
    ap.add_argument("--limit", type=int, default=10)
    ap.add_argument("--delay", type=float, default=45.0,
                    help="Seconds between sends")
    ap.add_argument("--from-name", default="Milan | Truzot")
    ap.add_argument("--log", default=SENT_LOG)
    ap.add_argument("--followup", action="store_true",
                    help="Send the followup_subject/followup_body columns "
                         "instead of the first-touch email")
    ap.add_argument("--alt-subject", action="store_true",
                    help="A/B test: send subject_alt instead of subject "
                         "for every other recipient")
    ap.add_argument("--fu-log", default=None,
                    help="Separate dedup log for follow-ups "
                         "(default: <csv dir>/followup-sent.log)")
    ap.add_argument("--confirm-human-approved", action="store_true",
                    help="REQUIRED. A human has reviewed and approved "
                         "this exact recipient list and copy.")
    ap.add_argument("--allow-role-inboxes", action="store_true",
                    help="Override the role-inbox block (info@/support@/"
                         "hello@ ...). Only for deliberate exceptions.")
    args = ap.parse_args()

    require_human_approved(args.confirm_human_approved, "email send")

    user = os.environ.get("GMAIL_USER")
    password = os.environ.get("GMAIL_APP_PASSWORD")
    if not user or not password:
        sys.exit("Set GMAIL_USER and GMAIL_APP_PASSWORD env vars first.")
    check_sender(user)

    rows = [r for r in csv.DictReader(open(args.csv, newline="",
                                          encoding="utf-8"))
            if r.get("to")]
    if not args.allow_role_inboxes:
        kept, blocked = [], 0
        for r in rows:
            why = check_recipient(r["to"])
            if why:
                blocked += 1
                continue
            kept.append(r)
        rows = kept
        if blocked:
            print(f"role-inbox block: skipped {blocked} recipients "
                  f"(use --allow-role-inboxes to override)")
    if args.followup:
        args.log = args.fu_log or os.path.join(
            os.path.dirname(os.path.abspath(args.csv)),
            "followup-sent.log")
    todo = [r for r in rows if not already_sent(r["to"].strip().lower(),
                                                args.log)][: args.limit]
    print(f"{len(todo)} to send ({len(rows)} in CSV)")
    if not todo:
        return

    sent = 0
    smtp_host = os.environ.get("SMTP_HOST", "smtp.gmail.com")
    with smtplib.SMTP(smtp_host, 587, timeout=30) as smtp:
        smtp.ehlo()
        smtp.starttls()
        smtp.ehlo()
        smtp.login(user, password)

        for i, row in enumerate(todo, 1):
            to = row["to"].strip()
            msg = EmailMessage()
            msg["From"] = formataddr((args.from_name, user))
            msg["To"] = to
            use_alt = args.alt_subject and (i % 2 == 0) and row.get("subject_alt")
            msg["Subject"] = (row["followup_subject"] if args.followup
                              else (row["subject_alt"] if use_alt
                                    else row["subject"]))
            msg["Date"] = format_datetime(datetime.now(timezone.utc))
            msg["Message-ID"] = make_msgid(domain="truzot.com")
            msg["List-Unsubscribe"] = (
                f"<mailto:{user}?subject=unsubscribe>"
            )
            msg["List-Unsubscribe-Post"] = "List-Unsubscribe=One-Click"
            body = row["followup_body"] if args.followup else row["body"]
            msg.set_content(body)

            try:
                smtp.send_message(msg)
                sent += 1
                variant = 'alt' if use_alt else 'ctrl'
                with open(args.log, "a", encoding="utf-8") as f:
                    f.write(f"{to.lower()},{datetime.now(timezone.utc).isoformat()},{variant}\n")
                print(f"[{i}/{len(todo)}] sent -> {to}")
            except Exception as e:
                print(f"[{i}/{len(todo)}] FAILED -> {to}: {e}")
            if i < len(todo):
                time.sleep(args.delay)

    print(f"\nDone: {sent}/{len(todo)} sent. Log: {args.log}")


if __name__ == "__main__":
    main()
