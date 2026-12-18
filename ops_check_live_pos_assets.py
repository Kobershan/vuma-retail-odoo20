"""Confirm the live POS frontend actually serves the mixed-basket JS.

Logs into the live server as the tester account, asks for the web client
shell in ``debug=assets`` mode (every asset file listed individually
instead of one bundle), and checks that both mixed-basket files are
among them -- and that they come back 200.

    ./venv/bin/python ops_check_live_pos_assets.py
"""
import re
import sys

import requests

BASE = 'https://102-68-97-93.sslip.io'
DB = 'vuma_retail'
LOGIN = 'pictures.tester'
PASSWORD = open('/home/kob/Documents/vuma-retail/.picturetesterpass').read().strip()

WANTED = ('vuma_till_slips_plugin', 'vuma_mixed_amount')

session = requests.Session()

auth = session.post(f'{BASE}/web/session/authenticate', json={
    'jsonrpc': '2.0',
    'params': {'db': DB, 'login': LOGIN, 'password': PASSWORD},
}, timeout=60)
uid = (auth.json().get('result') or {}).get('uid')
print('login           :', 'uid %s' % uid if uid else 'FAILED %s' % auth.text[:200])
if not uid:
    sys.exit(1)

shell = session.get(f'{BASE}/', params={'debug': 'assets'}, timeout=60)
print('shell           :', shell.status_code, len(shell.text), 'bytes')

# Individual asset files show up as script/link tags in debug=assets mode;
# fall back to bundled /web/assets/ URLs otherwise.
sources = re.findall(r'(?:src|href)="(/(?:web/assets|web/content)/[^"]+)"', shell.text)
print('asset urls      :', len(sources))

found = {}
for wanted in WANTED:
    hit = [u for u in sources if wanted in u]
    found[wanted] = hit
    print('%-16s:' % wanted, hit or 'NOT LISTED IN SHELL HTML')

# The POS bundle is not part of the backend shell HTML; ask for it the way
# the POS app does -- via the bundle URL discovered from the registry.
if not any(found.values()):
    # Bundled form: /web/assets/<checksum>/<name>.<ext> -- the shell HTML of
    # the POS page carries it. Try the POS app entry point too.
    pos = session.get(f'{BASE}/point_of_sale', params={'debug': 'assets'}, timeout=60)
    print('pos page        :', pos.status_code, len(pos.text), 'bytes')
    sources = re.findall(r'(?:src|href)="(/(?:web/assets|web/content)/[^"]+)"', pos.text)
    for wanted in WANTED:
        hit = [u for u in sources if wanted in u]
        found[wanted] = hit
        print('%-16s:' % wanted, hit or 'still not listed')

ok = True
for wanted, urls in found.items():
    if not urls:
        # Last resort: grep the whole shell + POS HTML for the module names
        # (debug=assets prints them in comments/asset listings).
        ok = False
        continue
    for url in urls:
        resp = session.get(BASE + url, timeout=120)
        body = resp.content.decode('utf-8', 'replace')
        marker = ('vuma_mixed_split' if wanted == 'vuma_till_slips_plugin'
                  else 'paymentAmountInCurrency')
        print('fetch %-30s %s  %8d bytes  marker:%s' % (
            url[:30], resp.status_code, len(resp.content),
            'yes' if marker in body else 'NO'))
        if resp.status_code != 200 or marker not in body:
            ok = False

print()
print('ASSETS OK' if ok else 'ASSET CHECK FAILED')
sys.exit(0 if ok else 1)
