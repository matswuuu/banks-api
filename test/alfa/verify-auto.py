#!/usr/bin/env python3
"""Verify the fully automated (no-browser) cookie workaround against live Alfa passport."""
import json
import os
import sys
import uuid
from http.cookiejar import MozillaCookieJar

import requests

HERE = os.path.dirname(os.path.abspath(__file__))
JAR = sys.argv[1] if len(sys.argv) > 1 else os.environ.get('ALFA_JAR', os.path.join(HERE, 'gib-cookies.txt'))
CA = os.environ.get('ALFA_CA_BUNDLE', '/tmp/opencode/combined-ca.pem')
LOGIN = ('https://mobile.auth.alfabank.ru/passport/cerberus-mini-blue/dashboard-blue/login'
         '?is_webview=true&client_id=mobile-app&scope=openid%20mobile-bank'
         '&response_type=CODE&acr_values=login:sms')
BASE = 'https://mobile.auth.alfabank.ru/passport/cerberus-mini/dashboard'

s = requests.Session()
s.verify = CA
jar = MozillaCookieJar(JAR)
jar.load(JAR, ignore_discard=True, ignore_expires=True)
for c in jar:
    s.cookies.set_cookie(c)
s.headers.update({
    'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64; rv:162.0) Gecko/20100101 Firefox/162.0',
    'Accept': 'application/json, text/plain, */*',
    'Accept-Language': 'en-US,en;q=0.9',
})

browser_id = s.cookies.get('browserId', '')
csrf = s.cookies.get('alfa-csrf', '')
print('Loaded cookies:', sorted({c.name for c in jar}))
assert browser_id and csrf, 'browserId / alfa-csrf missing from jar'

r = s.get(LOGIN, timeout=25)
print(f'GET  login page                  -> HTTP {r.status_code}, x-gib-pass={r.headers.get("x-gib-pass")}, '
      f'html={r.headers.get("content-type", "").startswith("text/html")}')
assert r.headers.get('x-gib-pass') == 'true'

headers = {
    'X-CSRF-Token': csrf,
    'X-Request-ID': str(uuid.uuid4()),
    'trace-id': str(uuid.uuid4()),
    'x-platform': 'null',
    'Content-Type': 'application/json',
    'Origin': 'https://private.auth.alfabank.ru',
    'Referer': LOGIN,
}
body = {
    'queryRedirectParams': {
        'response_type': 'code', 'client_id': 'newclick-web', 'scope': 'openid newclick-web',
        'redirect_uri': 'https://web.alfabank.ru/openid/authorize/newclick-web?redirect_to=https___web.alfabank.ru/',
        'acr_values': 'phone_auth:sms', 'non_authorized_user': 'true',
    },
    'phone': '00000000000',
    'browser_id': browser_id,
}
r = s.post('https://private.auth.alfabank.ru/passport/cerberus-mini/dashboard/api/oid/phoneRegistrationCustomer',
           json=body, headers=headers, timeout=25)
print(f'POST /api/oid/phoneRegistrationCustomer -> HTTP {r.status_code}, x-gib-pass={r.headers.get("x-gib-pass")}')
print('     response:', r.text[:250])
assert r.headers.get('x-gib-pass') == 'true'
assert 'FHP-AK' not in r.text, 'got the anti-bot interstitial instead of JSON'
print('OK: anti-bot gate passed with fully automated browserId/alfa-csrf/GIB cookies')
