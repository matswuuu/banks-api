#!/usr/bin/env bash
# Show live HAR capture status.
HAR="${ALFA_HAR:-$(cd "$(dirname "$0")" && pwd)/session.har}"
python3 - "$HAR" <<'EOF'
import json, sys
from urllib.parse import urlparse
d = json.load(open(sys.argv[1]))
e = d['log']['entries']
print(f'HAR: {sys.argv[1]}  entries={len(e)}')
interesting = [x for x in e if any(k in x['request']['url'] for k in ('api/oid/', 'group-ib', 'openid/authorize', 'dashboard'))]
print(f'passport/auth entries={len(interesting)}')
csrf = [c['name'] for x in e for c in x['response']['cookies'] if c['name'] in ('alfa-csrf','browserId')]
print('server-set browserId/alfa-csrf:', sorted(set(csrf)) or 'none so far')
for x in interesting[-15:]:
    hs = {h['name'].lower(): h['value'] for h in x['response']['headers']}
    print(f"  {x['request']['method']:4s} {x['response']['status']} gib={hs.get('x-gib-pass')} {x['request']['url'][:110]}")
EOF
