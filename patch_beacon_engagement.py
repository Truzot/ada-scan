"""Patch the funnel beacon <script> block in all published report pages.

Adds engagement tracking (10s dwell, 25% scroll, click) so funnel-stats can
separate real humans from email-security link scanners.
"""
import re
import sys
from pathlib import Path

REPORTS = Path(r"C:\Users\welcome\Desktop\truzot\public\ada-report")

OLD_RE = re.compile(
    r"<script>\s*\(function\(\)\{.*?ada_report_cta_click.*?\}\)\(\);\s*</script>",
    re.S)

NEW_BLOCK = """<script>
(function(){
var sid='';try{sid=sessionStorage.getItem('tz-fn');if(!sid){sid=(crypto.randomUUID?crypto.randomUUID():(Date.now()+'-'+Math.random()));sessionStorage.setItem('tz-fn',sid);}}catch(e){sid='x'+Date.now()+Math.random();}
var slug=location.pathname.split('/').pop().replace('.html','');
function post(e,m){try{var p=JSON.stringify({event:e,sessionId:sid,metadata:m||{slug:slug}});if(navigator.sendBeacon){navigator.sendBeacon('/api/track-funnel',new Blob([p],{type:'application/json'}));}else{fetch('/api/track-funnel',{method:'POST',headers:{'Content-Type':'application/json'},body:p,keepalive:true});}}catch(_){}}
post('ada_report_view');
var engaged=false;
function eng(k){if(engaged)return;engaged=true;post('ada_report_engagement',{slug:slug,kind:k});}
setTimeout(function(){eng('time10s');},10000);
window.addEventListener('scroll',function(){if(!engaged&&window.scrollY>300)eng('scroll25');},{passive:true});
document.addEventListener('click',function(e){var a=e.target&&e.target.closest?e.target.closest('a.cta'):null;if(a){eng('cta_click');post('ada_report_cta_click');}},true);
})();
</script>"""


def main():
    changed = skipped = 0
    for f in sorted(REPORTS.glob("*.html")):
        html = f.read_text(encoding="utf-8")
        if "ada_report_engagement" in html:
            skipped += 1
            continue
        new = OLD_RE.sub(NEW_BLOCK, html, count=1)
        if new == html:
            print(f"NO MATCH: {f.name}")
            continue
        f.write_text(new, encoding="utf-8")
        changed += 1
    print(f"patched={changed} already={skipped}")


if __name__ == "__main__":
    sys.exit(main())
