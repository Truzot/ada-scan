"""Hard safety gate for ALL outbound email.

Permanent rules (see OPS.md):
- No email may ever be sent without --confirm-human-approved on the command line.
- The sender address MUST be on a custom business domain. Free webmail
  providers (Gmail, Outlook, Yahoo, iCloud, Proton, etc.) are permanently
  banned for cold outreach - they destroy deliverability and credibility.
- Role inboxes (info@, support@, hello@, ...) are blocked by default. The
  current GTM is named-decision-maker outreach only; pass
  --allow-role-inboxes only for a deliberate, human-approved exception.
"""
import sys

FREE_PROVIDERS = {
    "gmail.com", "googlemail.com", "outlook.com", "hotmail.com", "live.com",
    "msn.com", "yahoo.com", "ymail.com", "rocketmail.com", "icloud.com",
    "me.com", "mac.com", "aol.com", "proton.me", "protonmail.com",
    "pm.me", "gmx.com", "gmx.net", "mail.com", "yandex.com", "yandex.ru",
    "zoho.com", "fastmail.com", "hey.com", "tutanota.com", "tuta.io",
    "inbox.com", "mail.ru", "qq.com", "163.com", "126.com",
}

ROLE_PREFIXES = {
    "info", "support", "sales", "help", "contact", "orders", "order",
    "hello", "legal", "privacy", "press", "service", "services",
    "customerservice", "customersupport", "customer", "team", "admin",
    "mail", "office", "inquiries", "inquiry", "care", "billing",
    "returns", "return", "wholesale", "media", "pr", "marketing",
    "enquiries", "feedback", "webmaster", "postmaster", "noreply",
    "no-reply", "donotreply", "notify", "notifications", "alerts",
    "newsletter", "news", "updates", "promo", "promotions", "deals",
}


def sender_domain(user: str) -> str:
    return user.strip().lower().rsplit("@", 1)[-1]


def check_sender(user: str):
    """Refuse to send from a free webmail address. Returns domain or exits."""
    dom = sender_domain(user)
    if dom in FREE_PROVIDERS or "." not in dom:
        sys.exit(
            f"REFUSED: sender '{user}' is a free/personal email provider.\n"
            "Cold outreach must run from a custom domain mailbox "
            "(Google Workspace / M365 with SPF+DKIM+DMARC). See "
            "EMAIL-INFRA.md. Gmail cold outreach is permanently banned."
        )
    return dom


def check_recipient(to: str) -> str | None:
    """Return a reason string if this recipient is blocked, else None."""
    local = to.strip().lower().split("@", 1)[0]
    # strip plus-addressing: jane+news@ -> jane
    local = local.split("+", 1)[0]
    if local in ROLE_PREFIXES:
        return f"role inbox '{local}@'"
    return None


def require_human_approved(flag_value: bool, what: str = "send"):
    if not flag_value:
        sys.exit(
            f"REFUSED: no {what} performed.\n"
            "Every outbound send requires the explicit flag "
            "--confirm-human-approved (a human must approve the exact "
            "message list first). See OPS.md."
        )
