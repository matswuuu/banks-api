#!/usr/bin/env python3
"""Fully automated (no Selenium/browser) Alfa sign-in that reproduces the exact
card+SMS flow captured in session.har, and harvests the server-issued browserId.

Key facts proven by the real-browser HAR (1001 entries):
  * browserId is NOT set by the login page. It is set once, as
    `Set-Cookie: browserId=<24 hex>; Max-Age=31536000; Secure; SameSite=Strict`
    on a SUCCESSFUL POST /api/oid/finishCustomerRegistration.
  * alfa-csrf is NEVER set by the server; all 22 real X-CSRF-Token headers were
    empty. It is a dead cookie read by the old SPA bundle only.
  * The working client_id is `newclick-web` on private.auth.alfabank.ru
    (client_id=mobile-app returns 500 DCA0100 for these endpoints).

Usage:
  node alfa-no-browser.mjs gib-cookies.txt
  python3 alfa-card-login.py --phone '<phone digits>' --card '<card digits>'
"""
import argparse
import getpass
import json
import os
import re
import secrets
import uuid
from http.cookiejar import MozillaCookieJar

import requests

HERE = os.path.dirname(os.path.abspath(__file__))
JAR = os.environ.get('ALFA_JAR', os.path.join(HERE, 'gib-cookies.txt'))
CA = os.environ.get('ALFA_CA_BUNDLE', '/tmp/opencode/combined-ca.pem')
AUTH = 'https://private.auth.alfabank.ru'
SPA = AUTH + '/passport/cerberus-mini/dashboard'
QRP = {
    'response_type': 'code',
    'client_id': 'newclick-web',
    'scope': 'openid newclick-web',
    'redirect_uri': 'https://web.alfabank.ru/openid/authorize/newclick-web?redirect_to=https___web.alfabank.ru/',
    'acr_values': 'card_account:sms',
    'non_authorized_user': 'true',
}
LOGIN_PAGE = (AUTH + '/passport/cerberus-mini-blue/dashboard-blue/phone_auth'
              '?response_type=code&client_id=newclick-web&scope=openid%20newclick-web'
              '&redirect_uri=https://web.alfabank.ru/openid/authorize/newclick-web'
              '?redirect_to=https___web.alfabank.ru/&acr_values=phone_auth:sms')


def digits(v): return re.sub(r'\D', '', v)


def show(tag, r):
    try:
        j = r.json()
        err = [e.get('id') for e in j.get('errors', []) if isinstance(e, dict)]
        info = f'errors={err}' if err else f'keys={list(j.keys())}'
    except ValueError:
        info = f'content-type={r.headers.get("content-type", "")}'
    print(f'{tag:40s} HTTP {r.status_code} x-gib-pass={r.headers.get("x-gib-pass")} {info}')
    return r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--phone', required=True)
    ap.add_argument('--card', required=True)
    args = ap.parse_args()
    phone, card = digits(args.phone), digits(args.card)

    s = requests.Session()
    s.verify = CA
    jar = MozillaCookieJar(JAR)
    jar.load(JAR, ignore_discard=True, ignore_expires=True)
    for c in jar:
        s.cookies.set_cookie(c)
    s.headers.update({
        'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64; rv:162.0) Gecko/20100101 Firefox/162.0',
        'Accept': '*/*', 'Accept-Language': 'en-US,en;q=0.9',
    })

    # Login page (verifies GIB pass and gives the same queryRedirectParams).
    r = show('GET phone_auth', s.get(LOGIN_PAGE, timeout=25))
    assert r.headers.get('x-gib-pass') == 'true', 'GIB challenge failed: regenerate jar'
    m = re.search(r'"browserSecretPublicKey":"([^"]+)"', r.text)
    pub_key = m.group(1) if m else None

    # Headers exactly as the real browser sends them.
    gssc = s.cookies.get('gsscw-alfabank-retail', '')
    fgssc = s.cookies.get('fgsscw-alfabank-retail', '')
    trace = str(uuid.uuid4())
    headers = {
        'X-CSRF-Token': s.cookies.get('alfa-csrf', ''),   # empty in real browser
        'X-Request-ID': str(uuid.uuid4()),
        'trace-id': trace,
        'x-platform': 'null',
        'Content-Type': 'application/json',
        'Origin': AUTH,
        'Referer': LOGIN_PAGE,
        'X-GIB-GSSCw-alfabank-retail': gssc,
        'X-GIB-FGSSCw-alfabank-retail': fgssc,
    }

    # 1. Card registration (no SMS yet)
    r = show('POST /api/oid/registerCustomer', s.post(
        SPA + '/api/oid/registerCustomer',
        json={'phone': phone, 'card': card, 'type': 'CARD', 'queryRedirectParams': QRP},
        headers=headers, timeout=25))
    params = r.json().get('params', {})
    assert params.get('mfa_token'), 'no mfa_token'
    headers['Referer'] = AUTH + '/passport/cerberus-mini/dashboard/sms'

    # 2. Request SMS
    headers['X-Request-ID'] = str(uuid.uuid4())
    r = show('POST /api/oid/reference (send SMS)', s.post(
        SPA + '/api/oid/reference',
        json={'browser_id': '', 'queryRedirectParams': QRP,
              'previousMultiFactorResponseParams': params,
              'isPush': True, 'type': 'CARD', 'captchaToken': '', 'code': ''},
        headers=headers, timeout=25))
    ref_data = r.json()
    # /api/oid/reference responds with {"reference": {"reference": ..., "masked_phone": ...}}
    params.update(ref_data.get('reference', {}))
    params.update(ref_data.get('params', {}))
    assert params.get('reference'), 'no SMS reference'

    code = getpass.getpass('SMS code (4 digits): ').strip()
    if not code:
        print('No SMS code entered; stopping before finishCustomerRegistration.')
        return 0

    # 3. Finish -> server issues the real browserId cookie here.
    headers['X-Request-ID'] = str(uuid.uuid4())
    body = {
        'queryRedirectParams': QRP,
        'previousMultiFactorResponseParams': params,
        'isPush': False,
        'type': 'CARD',
        'fingerprint': {
            'canvas_fingerprint_v1': secrets.token_hex(20),
            'webgl_fingerprint_v1': secrets.token_hex(20),
        },
        'browser_id': '',
        'browser_secret_date': None,
        'code': code,
    }
    if pub_key:
        # The real browser RSA-encrypts a random browser secret with the public
        # key embedded in the login page (PKCS#1 v1.5, base64 DER SPKI).
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            'alfa_bank', '/home/matswuuu/IdeaProjects/banks-api/test/alfa-bank.py')
        ab = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(ab)
        body['new_browser_secret_enc'] = ab.rsa_pkcs1v15_encrypt(secrets.token_hex(16), pub_key)
    r = show('POST /api/oid/finishCustomerRegistration', s.post(
        SPA + '/api/oid/finishCustomerRegistration', json=body, headers=headers, timeout=25))
    bid = r.cookies.get('browserId') or s.cookies.get('browserId')
    print('server-issued browserId:', f'<{len(bid)} hex chars>' if bid else 'NOT ISSUED')
    if not bid:
        return 1

    # 4. Redeem OIDC code -> web cabinet session cookies
    redirect = r.json().get('redirectUrl')
    if redirect:
        r = show('GET openid/authorize callback', s.get(redirect, timeout=25))
        print('session cookies:', sorted({c.name for c in s.cookies}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
