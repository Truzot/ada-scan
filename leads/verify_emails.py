"""SMTP-level email verification for the outreach queue.

Connects to each address's MX host and issues MAIL FROM/RCPT TO - the only
reliable way to catch dead scraped addresses before they bounce and hurt
sender reputation. Catch-all servers (accept every RCPT) report UNKNOWN,
not BAD - those stay in the queue.

Usage: python leads/verify_emails.py [queue.csv]
Writes bad addresses to leads/bad-emails.txt (one per line).
"""
import csv
import smtplib
import socket
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import dns.resolver

HERE = Path(__file__).parent
QUEUE = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "outreach-queue.csv"
OUT = HERE / "bad-emails.txt"
PROBE_FROM = "verify@truzot.com"
TIMEOUT = 12


def mx_hosts(domain):
    try:
        answers = dns.resolver.resolve(domain, "MX", lifetime=8)
        hosts = sorted(((r.preference, str(r.exchange).rstrip("."))
                        for r in answers), key=lambda x: x[0])
        return [h for _, h in hosts if h]
    except Exception:
        return []


def verify(addr):
    addr = addr.strip().lower()
    domain = addr.split("@")[-1]
    hosts = mx_hosts(domain)
    if not hosts:
        return addr, "BAD", "no MX record"
    last = ""
    for host in hosts[:2]:
        try:
            with smtplib.SMTP(timeout=TIMEOUT) as s:
                s.connect(host, 25)
                s.ehlo("truzot.com")
                s.mail(PROBE_FROM)
                code, msg = s.rcpt(addr)
                s.quit()
                if code == 250:
                    return addr, "OK", ""
                if code in (550, 551, 553, 554):
                    return addr, "BAD", msg.decode("utf-8", "ignore")[:80]
                last = f"rcpt {code}"
        except Exception as e:
            last = str(e)[:80]
    return addr, "UNKNOWN", last


def main():
    rows = list(csv.DictReader(open(QUEUE, newline="", encoding="utf-8")))
    sent = set()
    for log in ["sent-all.log", "sent.log", "followup-sent.log"]:
        p = HERE.parent / log
        if p.exists():
            for line in open(p, encoding="utf-8", errors="ignore"):
                if "@" in line:
                    sent.add(line.split(",")[0].strip().lower())
    for f in HERE.parent.glob("emails-*/sent.log"):
        for line in open(f, encoding="utf-8", errors="ignore"):
            if "@" in line:
                sent.add(line.split(",")[0].strip().lower())

    todo = sorted({r["to"].strip().lower() for r in rows
                   if r.get("to") and r["to"].strip().lower() not in sent})
    print(f"verifying {len(todo)} unsent addresses...", flush=True)

    results = {"OK": [], "BAD": [], "UNKNOWN": []}
    with ThreadPoolExecutor(max_workers=10) as ex:
        for i, (addr, status, why) in enumerate(ex.map(verify, todo), 1):
            results[status].append(addr)
            if status != "OK" or i % 20 == 0:
                print(f"[{i}/{len(todo)}] {status:7} {addr} {why}", flush=True)

    OUT.write_text("\n".join(results["BAD"]), encoding="utf-8")
    print(f"\nOK={len(results['OK'])} BAD={len(results['BAD'])} "
          f"UNKNOWN={len(results['UNKNOWN'])}")
    print(f"bad list -> {OUT}")


if __name__ == "__main__":
    main()
