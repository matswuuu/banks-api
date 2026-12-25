#!/usr/bin/env bash
# Start mitmproxy (live HAR capture) + nixpkgs Firefox (or Chromium) in an
# isolated profile with the mitmproxy CA trusted, for an interactive login.
# Usage: bash test/alfa/start-har-browser.sh [firefox|chromium]
set -euo pipefail

DIR="$(cd "$(dirname "$0")" && pwd)"
HAR="${ALFA_HAR:-$DIR/session.har}"
PORT="${ALFA_PROXY_PORT:-8080}"
CA="${ALFA_MITM_CA:-$HOME/.mitmproxy/mitmproxy-ca-cert.pem}"
CERTUTIL="$(command -v certutil || find /nix/store -maxdepth 3 -name certutil -type f 2>/dev/null | head -1)"
BROWSER="${1:-chromium}"
LOGIN_URL='https://mobile.auth.alfabank.ru/passport/openid-blue/registration?client_id=mobile-app&scope=openid%20mobile-bank&response_type=CODE&acr_values=login:sms'

rm -f "$HAR"

setsid nix-shell -p mitmproxy --run \
  "mitmdump --listen-port $PORT --set hardump=$HAR --set ssl_verify_upstream_trusted_ca=/tmp/opencode/combined-ca.pem -s $DIR/har-live.py" \
  </dev/null >"$DIR/mitm.log" 2>&1 &
echo $! >"$DIR/mitm.pid"
for _ in $(seq 1 40); do
  if curl -s --noproxy '*' -x "http://127.0.0.1:$PORT" -I --max-time 2 https://example.com >/dev/null 2>&1; then break; fi
  sleep 0.5
done
echo "mitmproxy on 127.0.0.1:$PORT (pid $(cat "$DIR/mitm.pid"))"

if [ "$BROWSER" = firefox ]; then
  PROF="$DIR/ff-har-profile"; mkdir -p "$PROF"
  if [ -n "$CERTUTIL" ]; then
    [ -f "$PROF/cert9.db" ] || "$CERTUTIL" -N -d "sql:$PROF" --empty-password
    "$CERTUTIL" -L -d "sql:$PROF" | grep -q mitmproxy || \
      "$CERTUTIL" -A -d "sql:$PROF" -n mitmproxy -t "C,," -i "$CA"
  fi
  cat >"$PROF/user.js" <<EOF
user_pref("network.proxy.type", 1);
user_pref("network.proxy.http", "127.0.0.1");
user_pref("network.proxy.http_port", $PORT);
user_pref("network.proxy.ssl", "127.0.0.1");
user_pref("network.proxy.ssl_port", $PORT);
user_pref("network.proxy.no_proxies_on", "localhost,127.0.0.1");
EOF
  setsid env DISPLAY=:0 firefox --no-remote --profile "$PROF" "$LOGIN_URL" "https://web.alfabank.ru/" \
    </dev/null >"$DIR/firefox.log" 2>&1 &
else
  PROF="$DIR/chr-profile"; mkdir -p "$PROF"
  setsid nix-shell -p chromium --run \
    "DISPLAY=:0 chromium --no-sandbox --ignore-certificate-errors --proxy-server=http://127.0.0.1:$PORT --user-data-dir=$PROF --no-first-run '$LOGIN_URL' 'https://web.alfabank.ru/'" \
    </dev/null >"$DIR/chromium.log" 2>&1 &
fi
sleep 6
echo "HAR: $HAR  (check with: bash $DIR/har-status.sh)"
