#!/usr/bin/env python3
"""Probe the Alfa web-cabinet password sign-in (client_id=newclick-web) using the
fully automated no-browser GIB jar. Prints HTTP status / x-gib-pass / error ids
only; never prints passwords, tokens or full cookie values.

Usage:
  python3 alfa-web-probe.py --username '<phone digits>' [--password '...']
"""
import argparse
import getpass
import json
import os
import sys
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
    'acr_values': 'username',
    'non_authorized_user': 'true',
}


def report(tag, r):
    err = ''
    try:
        j = r.json()
        err = ', '.join(str(e.get('id', '')) for e in j.get('errors', []) if isinstance(e, dict))
        err = err or str(j.get('message', ''))
    except Exception:
        err = r.text[:100].replace('\n', ' ')
    print(f'{tag:34s} HTTP {r.status_code} x-gib-pass={r.headers.get("x-gib-pass")} {err}')
    return r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--username', required=True)
    ap.add_argument('--password')
    args = ap.parse_args()
    password = args.password or getpass.getpass('Alfa password: ')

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

    # Collect web-cabinet entry cookies (XSRF-TOKEN etc.), like the real browser.
    report('GET web.alfabank.ru', s.get('https://web.alfabank.ru/', timeout=25, allow_redirects=False))

    headers = {
        'X-CSRF-Token': s.cookies.get('alfa-csrf', ''),
        'X-Request-ID': str(uuid.uuid4()),
        'trace-id': str(uuid.uuid4()),
        'x-platform': 'null',
        'Content-Type': 'application/json',
        'Origin': AUTH,
        'Referer': AUTH + '/passport/cerberus-mini-blue/dashboard-blue/phone_auth?response_type=code&client_id=newclick-web',
    }
    body = {'username': args.username, 'password': password,
            'queryRedirectParams': QRP, 'currentRoute': '/username'}
    r = report('POST /api/oid/authorize', s.post(SPA + '/api/oid/authorize', json=body, headers=headers, timeout=25))
    if r.headers.get('x-gib-pass') == 'false' or 'FHP-AK' in r.text:
        print('Anti-bot challenge: regenerate jar with node alfa-no-browser.mjs')
        return 1
    try:
        data = r.json()
    except ValueError:
        return 1
    if data.get('errors'):
        return 0  # e.g. BAD_CREDENTIALS -> server reached normally

    params = data.get('params', {})
    print('Authorize OK; next step fields:', sorted(params.keys()))
    # If SMS is required, run the second-factor step.
    sms_url = data.get('redirectUrl', '')
    if sms_url:
        print('redirectUrl host/path:', sms_url.split('?')[0])
    code = getpass.getpass('SMS code (Enter to skip): ').strip()
    if code:
        headers['X-Request-ID'] = str(uuid.uuid4())
        r = report('POST /api/oid/reference', s.post(SPA + '/api/oid/reference', json={
            'queryRedirectParams': QRP,
            'previousMultiFactorResponseParams': params,
            'is_push': True, 'type': 'CARD', 'code': '',
        }, headers=headers, timeout=25))
        params.update(r.json().get('params', {}))
        headers['X-Request-ID'] = str(uuid.uuid4())
        r = report('POST /api/oid/finishCustomerRegistration', s.post(
            SPA + '/api/oid/finishCustomerRegistration', json={
                'queryRedirectParams': QRP,
                'previousMultiFactorResponseParams': params,
                'is_push': False, 'type': 'CARD', 'code': code,
            }, headers=headers, timeout=25))
        print('Final cookies:', sorted({c.name for c in s.cookies}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
