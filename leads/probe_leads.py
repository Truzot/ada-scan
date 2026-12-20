"""Probe candidate DTC domains: detect Shopify + find published contact emails.
Reads leads/candidates.txt (domain|Name|Category), writes leads/prospects-master.csv
"""
import urllib.request, re, ssl, csv, concurrent.futures, sys
from pathlib import Path

ctx = ssl.create_default_context()
UA = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36'}
HERE = Path(__file__).parent

PATHS = ['/pages/contact', '/pages/contact-us', '/pages/help', '/contact', '/contact-us',
         '/pages/customer-service', '/pages/support', '/help', '/support',
         '/pages/faqs', '/pages/faq', '/policies/contact-information',
         '/pages/about-us', '/a/contact', '/contact/', '/help/center']
EM_RE = re.compile(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}')
BAD = re.compile(r'(sentry|wixpress|shopify|example|\.png|\.jpe?g|\.webp|\.svg|\.gif|\.css|\.js|u003e|%40|@2x|@3x|domain\.com|email\.com)', re.I)
BAD_LOCAL = re.compile(r'^(no-?reply|donotreply|webmaster|postmaster|privacy|legal|abuse|dmca)@', re.I)

def fetch(u, timeout=12):
    try:
        r = urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=timeout, context=ctx)
        return r.read().decode('utf-8', 'ignore')
    except Exception:
        return ''

def probe(line):
    parts = line.strip().split('|')
    if len(parts) < 2:
        return None
    dom, name = parts[0].strip(), parts[1].strip()
    cat = parts[2].strip() if len(parts) > 2 else ''
    base = f'https://{dom}'
    homepage = fetch(base)
    shopify = False
    if homepage:
        shopify = ('cdn.shopify.com' in homepage or 'Shopify.theme' in homepage
                   or 'shopify-section' in homepage or 'myshopify' in homepage)
    if not shopify:
        pj = fetch(base + '/products.json?limit=1')
        if pj.strip().startswith('{'):
            shopify = True
    emails = set()
    for p in PATHS:
        h = fetch(base + p)
        if h:
            for m in EM_RE.findall(h):
                m = m.lower()
                if not BAD.search(m) and not BAD_LOCAL.search(m):
                    emails.add(m)
        if len(emails) >= 4:
            break
    pref = sorted(emails, key=lambda e: (0 if re.match(r'(hello|contact|support|team|info|press|collabs|partnerships|customerservice|customercare)@', e) else 1, len(e)))
    best = pref[0] if pref else ''
    platform = 'shopify' if shopify else ('other' if homepage else 'dead')
    return {'url': f'https://{dom}', 'name': name, 'email': best, 'store': name,
            'category': cat, 'platform': platform, 'all_emails': ';'.join(sorted(emails)[:4])}

def main():
    infile = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / 'candidates.txt'
    outfile = Path(sys.argv[2]) if len(sys.argv) > 2 else HERE / 'prospects-master.csv'
    lines = [l for l in infile.read_text(encoding='utf-8', errors='ignore').splitlines() if l.strip() and '|' in l]
    # dedupe by domain
    seen, uniq = set(), []
    for l in lines:
        d = l.split('|')[0].strip()
        if d not in seen:
            seen.add(d); uniq.append(l)
    out = []
    with concurrent.futures.ThreadPoolExecutor(12) as ex:
        futs = [ex.submit(probe, l) for l in uniq]
        for i, f in enumerate(concurrent.futures.as_completed(futs), 1):
            try:
                r = f.result()
                if r:
                    out.append(r)
                    print(f"[{i}/{len(uniq)}] {r['url']}: {r['platform']} email={r['email'] or '-'}", flush=True)
            except Exception as e:
                print('ERR', e, flush=True)
    out.sort(key=lambda r: (not r['email'], r['url']))
    with open(outfile, 'w', newline='', encoding='utf-8') as fp:
        w = csv.DictWriter(fp, fieldnames=['url', 'name', 'email', 'store', 'category', 'platform', 'all_emails'])
        w.writeheader(); w.writerows(out)
    n_email = sum(1 for r in out if r['email'])
    n_shop = sum(1 for r in out if r['platform'] == 'shopify')
    n_qual = sum(1 for r in out if r['platform'] == 'shopify' and r['email'])
    print(f"\nDONE: {len(out)} probed | {n_shop} shopify | {n_email} with email | {n_qual} qualified (shopify+email)")

if __name__ == '__main__':
    main()
