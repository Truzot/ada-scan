"""Human-in-the-loop "Loom sales packet" generator.

Replaces auto-blasted cold email with a daily review queue: 10 researched
prospects/day, each with the ONE exact failure worth recording on Loom, a
45-60s recording script, and a <80-word plain-text email draft.

A human (Milan) reviews the queue, records the Looms, verifies the named
contact, and sends <=10-15 personalized messages/day. NOTHING here sends
email - output is CSV + Markdown for review only.

Usage:
    python ops/make_loom_packets.py                 # top 10, overlay-first
    python ops/make_loom_packets.py --n 10 --overlay-only
    python ops/make_loom_packets.py --exclude leads/enterprise-exclude.txt
"""
import argparse
import csv
import glob
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from rule_labels import rule_label  # noqa: E402

# Enterprises / brands with in-house legal teams - never packet them.
DEFAULT_EXCLUDE = {
    "gymshark", "skims", "fentybeauty", "goop", "everlane", "casper",
    "spanx", "vuori", "allbirds", "gymshark-com", "colorpop", "colourpop",
    "fashionnova", "pretty-little-thing", "oh-polly", "boohoo", "missguided",
}

# rule_id -> (plain-English failure, what to do on camera)
FAILURE_PLAIN = {
    "button-name": ("icon-only buttons (cart, quantity, menu) have no "
                    "accessible name - screen readers announce nothing",
                    "Tab to the icon-only buttons in the header/cart and "
                    "show the screen reader announces nothing"),
    "color-contrast": ("text fails WCAG contrast ratios - hard to read for "
                       "low-vision shoppers",
                       "zoom to 200% and point at the faint text"),
    "label": ("form fields (checkout, search, email signup) have no labels - "
              "screen readers can't tell users what to type",
              "click into the email/checkout field and show no label "
              "appears for assistive tech"),
    "link-name": ("links with no discernible text - 'link, link, link' to "
                  "a screen reader",
                  "navigate by links only (screen-reader style) and show "
                  "the meaningless link list"),
    "target-size": ("tap targets under the WCAG minimum - hard to hit on "
                    "mobile",
                    "on mobile viewport, try to tap the tiny quantity/size "
                    "buttons"),
    "select-name": ("dropdowns with no accessible label",
                    "open a size/color dropdown and show it has no label"),
    "image-alt": ("product images missing alt text",
                  "show a product image that conveys info but has no alt"),
    "keyboard-trap": ("keyboard focus gets trapped - keyboard users can't "
                      "escape the cart/drawer",
                      "open the cart drawer, press Tab repeatedly, show "
                      "focus never leaves"),
    "frame-title": ("embedded videos/iframes missing titles",
                    "point at an embedded video with no title"),
    "aria-hidden-focus": ("focusable elements hidden from screen readers",
                          "Tab to an element that screen readers skip"),
}


GENERIC_NAMES = {"", "home", "beauty", "travel", "store", "apparel",
                 "fashion", "shop", "brand", "jewelry", "jewellery",
                 "footwear", "home goods", "kitchen", "wellness", "skincare"}


def display_name(store_name: str, slug: str) -> str:
    """Scraped 'name' fields are often just a category ('Home', 'Beauty').
    Fall back to a title-cased domain-derived name in that case."""
    if store_name and store_name.strip().lower() not in GENERIC_NAMES:
        return store_name.strip()
    base = slug.rsplit("-com", 1)[0].replace("-", " ").strip()
    # handle double tlds like .co.uk poorly is fine - strip common suffixes
    for suf in ("-co-uk", "-com-au", "-co", "-us"):
        if base.endswith(suf):
            base = base[: -len(suf)]
    return base.title() if base else slug


def slug_from_url(url: str) -> str:
    s = re.sub(r"^https?://", "", url.lower())
    s = re.sub(r"^www\.", "", s).split("/")[0]
    return re.sub(r"[^a-z0-9]+", "-", s)[:80].strip("-")


def load_reports():
    """Dedupe report JSONs by slug; keep the highest-violation scan."""
    best = {}
    for f in glob.glob(str(ROOT / "reports*" / "*.json")):
        try:
            d = json.load(open(f, encoding="utf-8"))
        except Exception:
            continue
        store = d.get("store") or {}
        url = store.get("url") or ""
        slug = store.get("slug") or slug_from_url(url)
        if not slug:
            continue
        viol = (d.get("summary") or {}).get("total_violations", 0)
        if slug not in best or viol > best[slug][0]:
            best[slug] = (viol, d)
    return best


def load_contacts():
    """domain -> {founders: [...], emails: [non-role candidates]}"""
    contacts = {}
    # verified founder rows
    fcsv = ROOT / "leads" / "founders.csv"
    if fcsv.exists():
        for r in csv.DictReader(open(fcsv, encoding="utf-8")):
            dom = slug_from_url(r.get("report_link", ""))
            contacts.setdefault(dom, {"founders": [], "emails": []})
            contacts[dom]["founders"].append({
                "name": r.get("full_name"), "title": r.get("title"),
                "linkedin": r.get("linkedin"), "email": r.get("email_guess"),
            })
    # scraped email pools - keep only non-role addresses as candidates
    role = re.compile(r"^(info|support|sales|help|contact|orders?|hello|"
                      r"legal|privacy|press|service|customerservice|"
                      r"customersupport|team|admin|mail|office|inquiries|"
                      r"care|billing|returns?|wholesale|media|pr|marketing|"
                      r"enquiries|feedback|webmaster|postmaster|noreply|"
                      r"no-?reply|donotreply)@", re.I)
    for f in glob.glob(str(ROOT / "prospects*.csv")) + \
             glob.glob(str(ROOT / "leads" / "prospects*.csv")):
        try:
            for r in csv.DictReader(open(f, encoding="utf-8")):
                dom = slug_from_url(r.get("url", ""))
                if not dom:
                    continue
                c = contacts.setdefault(dom, {"founders": [], "emails": []})
                for col in ("all_emails", "email"):
                    for e in (r.get(col) or "").split(";"):
                        e = e.strip().lower()
                        if "@" in e and not role.match(e) and e not in c["emails"]:
                            c["emails"].append(e)
        except Exception:
            continue
    return contacts


def pick_failure(d):
    """Return (rule_id, page_url, element_html) for the top critical issue."""
    pages = d.get("pages") or []
    critical = []
    for p in pages:
        for v in p.get("violations") or []:
            if v.get("impact") == "critical":
                critical.append((p.get("url") or "", v))
    pool = critical or [
        (p.get("url") or "", v)
        for p in pages for v in (p.get("violations") or [])]
    if not pool:
        return None
    # prefer the most frequent critical rule; rules with a camera-ready
    # plain-English description win ties
    counts = {}
    for _, v in pool:
        counts[v["rule_id"]] = counts.get(v["rule_id"], 0) + 1
    known = {r for r in counts if r in FAILURE_PLAIN}
    candidates = known or set(counts)
    top_rule = max(candidates,
                   key=lambda r: (r in FAILURE_PLAIN, counts[r]))
    for page_url, v in pool:
        if v["rule_id"] == top_rule:
            node = (v.get("nodes") or [{}])[0]
            return top_rule, page_url or v.get("page", ""), \
                node.get("html", "")[:160]
    return top_rule, pool[0][0], ""


def loom_script(store_name, domain, fail):
    rule_id, page_url, elem = fail
    plain, action = FAILURE_PLAIN.get(
        rule_id, (rule_label(rule_id), "show the broken element on screen"))
    return (
        f"LOOM SCRIPT (~50s):\n"
        f"1. (0:00) Open {page_url} - say '{store_name}'s storefront, "
        f"recorded live.\n"
        f"2. (0:08) {action}.\n"
        f"3. (0:20) Point at the element: \"{plain}\".\n"
        f"4. (0:35) Say: \"This is what a screen-reader or keyboard user hits "
        f"in the first 30 seconds. We fix it in your theme code - not with "
        f"an overlay widget.\"\n"
        f"5. (0:48) Close: \"Want me to send the full 60-second walkthrough?\""
    )


def email_draft(store_name, viol, fail, first_name="there"):
    rule_id, page_url, _ = fail
    plain, _ = FAILURE_PLAIN.get(rule_id, (rule_label(rule_id), ""))
    page_desc = re.sub(r"^https?://(www\.)?", "", page_url).split("/")[0] \
        if page_url else "storefront"
    body = (
        f"Hi {first_name},\n\n"
        f"I ran an automated WCAG scan on {store_name} and found "
        f"{viol} issues - the most serious: {plain} "
        f"({page_desc}).\n\n"
        f"I recorded a 60-second clip showing exactly where it breaks for "
        f"keyboard and screen-reader users.\n\n"
        f"Want me to send it over?\n\n"
        f"Milan\nTruzot\n"
        f"\n"
        f"P.S. Not relevant? Reply \"no thanks\" and I won't follow up."
    )
    return body


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=10)
    ap.add_argument("--overlay-only", action="store_true")
    ap.add_argument("--min-violations", type=int, default=20)
    ap.add_argument("--exclude", default="",
                    help="File with one domain/slug per line to exclude")
    ap.add_argument("--out", default=str(ROOT / "loom-queue"))
    args = ap.parse_args()

    exclude = set(DEFAULT_EXCLUDE)
    if args.exclude and Path(args.exclude).exists():
        exclude |= {l.strip().lower() for l in
                    open(args.exclude, encoding="utf-8") if l.strip()}

    contacts = load_contacts()
    reports = load_reports()

    cands = []
    for slug, (viol, d) in reports.items():
        if slug in exclude or viol < args.min_violations:
            continue
        store = d.get("store") or {}
        overlays = (d.get("summary") or {}).get("overlays_detected") or []
        if args.overlay_only and not overlays:
            continue
        c = contacts.get(slug, {"founders": [], "emails": []})
        fail = pick_failure(d)
        if not fail:
            continue
        cands.append({
            "slug": slug,
            "store": display_name(store.get("store") or store.get("name")
                                  or "", slug),
            "url": store.get("url") or "",
            "violations": viol,
            "overlays": ",".join(overlays),
            "founders": c["founders"],
            "email_candidates": ";".join(c["emails"][:3]),
            "fail": fail,
            "report": f"https://truzot.com/ada-report/{slug}.html",
        })

    # Rank: overlay-detected first (warmest), then violation count
    cands.sort(key=lambda c: (bool(c["overlays"]), c["violations"]),
               reverse=True)
    queue = cands[: args.n]

    outdir = Path(args.out)
    outdir.mkdir(exist_ok=True)
    csv_path = outdir / "queue.csv"
    md_path = outdir / "QUEUE.md"

    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["slug", "store", "url", "violations", "overlays",
                    "founder_name", "founder_title", "linkedin",
                    "email_candidates", "top_failure_rule", "failure_page",
                    "report_url"])
        for c in queue:
            fo = c["founders"][0] if c["founders"] else {}
            w.writerow([c["slug"], c["store"], c["url"], c["violations"],
                        c["overlays"], fo.get("name", ""), fo.get("title", ""),
                        fo.get("linkedin", ""), c["email_candidates"],
                        c["fail"][0], c["fail"][1], c["report"]])

    with open(md_path, "w", encoding="utf-8") as f:
        f.write(f"# Loom packet queue - {len(queue)} prospects\n\n")
        f.write("Review each packet, verify the named contact, record the "
                "Loom, then send the email draft. Max 10-15/day.\n\n")
        for i, c in enumerate(queue, 1):
            fo = c["founders"][0] if c["founders"] else {}
            contact = (f"**{fo['name']}** ({fo.get('title','')}) - "
                       f"{fo.get('linkedin','NEEDS LINKEDIN')}"
                       if fo else "**CONTACT NEEDED** - find founder/"
                       "e-com lead on LinkedIn")
            f.write(f"## {i}. {c['store']} ({c['slug']})\n\n")
            f.write(f"- URL: {c['url']}\n- Violations: {c['violations']}"
                    + (f" - overlays: {c['overlays']}" if c['overlays'] else "")
                    + "\n")
            f.write(f"- Contact: {contact}\n")
            if c["email_candidates"]:
                f.write(f"- Email candidates (verify!): "
                        f"{c['email_candidates']}\n")
            f.write(f"- Report: {c['report']}\n\n")
            f.write(f"**The one failure to record:** {loom_script(c['store'], c['slug'], c['fail'])}\n\n")
            f.write("**Email draft:**\n\n```\n"
                    + email_draft(c["store"], c["violations"], c["fail"])
                    + "\n```\n\n---\n\n")

    print(f"queue: {len(queue)} prospects -> {csv_path} + {md_path}")
    for c in queue:
        print(f"  {c['store']:<28} viol={c['violations']:<5} "
              f"overlay={bool(c['overlays'])} "
              f"contact={'yes' if c['founders'] or c['email_candidates'] else 'NEEDED'}")


if __name__ == "__main__":
    main()
