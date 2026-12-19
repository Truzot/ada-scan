"""Second pass: retry dead/blocked domains with a real Chromium browser.
Reads leads/prospects-master.csv, updates rows where platform/email were missed.
"""
import csv, re, sys
from pathlib import Path
from playwright.sync_api import sync_playwright

HERE = Path(__file__).parent
EM_RE = re.compile(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}')
BAD = re.compile(r'(sentry|wixpress|shopify|example|\.png|\.jpe?g|\.webp|\.svg|\.gif|\.css|\.js|u003e|%40|@2x|@3x|domain\.com|email\.com|afterpay|paypal|stripe|klarna|shop pay|shopifyemail|privy\.|attn:)', re.I)
BAD_LOCAL = re.compile(r'^(no-?reply|donotreply|webmaster|postmaster|privacy|legal|abuse|dmca|careers|jobs|press@wix)@', re.I)
PATHS = ['/pages/contact', '/pages/contact-us', '/contact', '/contact-us', '/pages/help', '/help']
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"

def probe_domain(browser, dom):
    ctx = browser.new_context(viewport={"width": 1366, "height": 900},
                              locale="en-US", user_agent=UA)
    page = ctx.new_page()
    emails = set()
    shopify = False
    alive = False
    try:
        page.goto(f'https://{dom}/', wait_until="domcontentloaded", timeout=25000)
        page.wait_for_timeout(2000)
        html = page.content()
        alive = True
        shopify = ('cdn.shopify.com' in html or 'shopify-section' in html or
                   'Shopify.theme' in html or 'myshopify' in html)
        for m in EM_RE.findall(html):
            m = m.lower()
            if not BAD.search(m) and not BAD_LOCAL.search(m):
                emails.add(m)
        # contact pages
        for p in PATHS:
            if len(emails) >= 4:
                break
            try:
                page.goto(f'https://{dom}{p}', wait_until="domcontentloaded", timeout=12000)
                page.wait_for_timeout(1000)
                h2 = page.content()
                for m in EM_RE.findall(h2):
                    m = m.lower()
                    if not BAD.search(m) and not BAD_LOCAL.search(m):
                        emails.add(m)
            except Exception:
                continue
    except Exception:
        pass
    ctx.close()
    return alive, shopify, emails

def main():
    shard = int(sys.argv[1]) if len(sys.argv) > 1 else 0
    nshards = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    csv_path = Path(sys.argv[3]) if len(sys.argv) > 3 else HERE / 'prospects-master.csv'
    tag = csv_path.stem
    rows = list(csv.DictReader(open(csv_path, encoding='utf-8')))
    targets = [r for i, r in enumerate(r for r in rows if not r['email'] or r['platform'] != 'shopify') if i % nshards == shard]
    print(f"shard {shard}/{nshards}: {len(targets)} domains")
    results = {}
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        for i, r in enumerate(targets, 1):
            dom = r['url'].replace('https://', '').replace('http://', '').rstrip('/')
            try:
                alive, shopify, emails = probe_domain(browser, dom)
            except Exception as e:
                alive, shopify, emails = False, False, set()
                print('ERR', dom, str(e)[:60], flush=True)
            results[dom] = (alive, shopify, emails)
            print(f"[{i}/{len(targets)}] {dom}: alive={alive} shopify={shopify} emails={len(emails)}", flush=True)
        browser.close()
    # write shard results to a partial file; merge step combines them
    with open(HERE / f'probe-results-{tag}-{shard}.csv', 'w', newline='', encoding='utf-8') as fp:
        w = csv.writer(fp)
        w.writerow(['domain', 'alive', 'shopify', 'emails'])
        for dom, (alive, shopify, emails) in results.items():
            w.writerow([dom, int(alive), int(shopify), ';'.join(sorted(emails))])
    print(f"shard {shard} done -> probe-results-{tag}-{shard}.csv")

def merge(csv_name='prospects-master.csv'):
    rows = list(csv.DictReader(open(HERE / csv_name, encoding='utf-8')))
    tag = Path(csv_name).stem
    results = {}
    for pf in HERE.glob(f'probe-results-{tag}-*.csv'):
        for r in csv.DictReader(open(pf, encoding='utf-8')):
            results[r['domain']] = (r['alive'] == '1', r['shopify'] == '1',
                                    set(filter(None, r['emails'].split(';'))))
    for r in rows:
        dom = r['url'].replace('https://', '').replace('http://', '').rstrip('/')
        if dom in results:
            alive, shopify, emails = results[dom]
            if alive and r['platform'] == 'dead':
                r['platform'] = 'shopify' if shopify else 'other'
            pref = sorted(emails, key=lambda e: (0 if re.match(r'(hello|contact|support|team|info|press|collabs|partnerships|customerservice|customercare)@', e) else 1, len(e)))
            if pref and not r['email']:
                r['email'] = pref[0]
            if emails:
                r['all_emails'] = ';'.join(sorted(emails)[:4])
    for r in rows:
        if r['email'] and BAD.search(r['email']):
            r['email'] = ''
    with open(HERE / csv_name, 'w', newline='', encoding='utf-8') as fp:
        w = csv.DictWriter(fp, fieldnames=['url', 'name', 'email', 'store', 'category', 'platform', 'all_emails'])
        w.writeheader(); w.writerows(rows)
    n_email = sum(1 for r in rows if r['email'])
    n_shop = sum(1 for r in rows if r['platform'] == 'shopify')
    n_qual = sum(1 for r in rows if r['platform'] == 'shopify' and r['email'])
    print(f"MERGED {csv_name}: {len(rows)} total | {n_shop} shopify | {n_email} with email | {n_qual} qualified")

if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] == 'merge':
        merge(sys.argv[2] if len(sys.argv) > 2 else 'prospects-master.csv')
    else:
        main()
