#!/usr/bin/env python3
"""Manual API probe for Alfa-Bank sign-in (phone / card) and account listing.

Derived from ../alfa-bank.md (sections 4.1-4.4 and 5.27) and the passport SPA
recovered from the app's WebView:

  Sign-in by phone:
    1. GET  /passport/openid/.well-known/openid-configuration   (OIDC discovery)
    2. GET  /passport/cerberus-mini-blue/dashboard-blue/login   (CSRF + browser cookies)
    3. POST /passport/cerberus-mini/dashboard/api/oid/phoneRegistrationCustomer
           {"queryRedirectParams": {...}, "phone": "<digits>"}
    4. POST .../api/oid/reference                              (request SMS)
    5. POST .../api/oid/finishCustomerRegistration              {"code": "<sms>"}
       -> redirectUrl carrying access_token / refresh_token (or an OIDC code)

  Sign-in by card:
    same as above, but step 3 is
    3a. POST .../api/oid/initialize  {"enroll": "card", "client_id": "mobile-app", "phone": "..."}
    3b. POST .../api/oid/registerCustomer
           {"phone": "...", "card": "<digits>"|"encCard"/"pcKeyId",
            "type": "CARD", "queryRedirectParams": {...}}

  With --password, both methods instead use POST .../api/oid/authorize
  ({"username": <phone or card>, "password": ..., "queryRedirectParams": {...}}).

  Getting accounts:
    POST /mobile/gateway/login?token=<access_token>             (app session, optional)
    GET  /mobile/api/v1/account?type=EE[&currency=RUB]
         -> {"accounts": [{"number", "description", "type", "amount": {"value",
            "currency", "minorUnits"}, ...}]}   (AccountsListResponse / Account / me1)
    HTTP 419 refreshes via POST /mobile/api/gateway/refresh_token
           {"refresh_token": ...} -> {"accessToken", "refreshToken", "expiresIn"}

Anti-bot layer:
  The passport edge is fronted by the Group-IB / FACCT fingerprinting SDK
  (`window.gib`, `FHP-AK.js`, header `x-gib-pass`). For a plain HTTP client it
  answers `/api/oid/*` with an HTML interstitial instead of JSON and never sets
  the `alfa-csrf` / `browserId` cookies, after which `/api/oid/reference` fails
  with HTTP 500 "Произошла ошибка. Пожалуйста, запросите пароль повторно".
  Solve the challenge once in a real browser (Chrome/Edge/Playwright - load
  the login page, then re-request the same endpoint), export the resulting
  cookies (DevTools -> Network -> any request -> "Cookies" -> Export) as a
  Netscape jar and pass it via --cookies to get past it.

TLS:
  Passport/mobile endpoints chain to the Russian government CA (Минцифры
  "Russian Trusted Root CA" / "Russian Trusted Sub CA"), which is not in the
  default certifi bundle. By default this script verifies TLS against the
  combined CA bundle in /tmp/opencode/combined-ca.pem (or builds one from the
  default CA store plus /tmp/opencode/russiantrustedca.pem). Override with
  --ca-bundle or ALFA_CA_BUNDLE.

No credentials are stored in this file; pass them on the command line or via
ALFA_ACCESS_TOKEN / ALFA_REFRESH_TOKEN environment variables.
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import re
import sys
import time
import uuid
from typing import Any
from urllib.parse import parse_qs, urlparse

import requests

PASSPORT_HOST = "https://mobile.auth.alfabank.ru"
PASSPORT_BASE = PASSPORT_HOST + "/passport/cerberus-mini/dashboard"
DISCOVERY_URL = PASSPORT_HOST + "/passport/openid/.well-known/openid-configuration"
LOGIN_URL = (
    PASSPORT_HOST
    + "/passport/cerberus-mini-blue/dashboard-blue/login"
    + "?is_webview=true&client_id=mobile-app&scope=openid%20mobile-bank"
    + "&response_type=CODE&acr_values=login:sms"
)
MOBILE_HOST = "https://alfa-mobile.alfabank.ru"
API_BASE = MOBILE_HOST + "/mobile/api/"
GATEWAY_LOGIN_URL = MOBILE_HOST + "/mobile/gateway/login"

APP_VERSION = "12.64.06"
CLIENT_ID = "mobile-app"
SCOPE = "openid mobile-bank"

# Russian government CA ("Russian Trusted Root CA" / "Russian Trusted Sub CA",
# Ministry of Digital Development and Communications) added to the standard CA set.
COMBINED_CA_BUNDLE = "/tmp/opencode/combined-ca.pem"
RUSSIAN_GOVERNMENT_CA = "/tmp/opencode/russiantrustedca.pem"


def default_ca_bundle() -> str:
    """Return a CA bundle that includes the Russian government root CA."""
    if os.path.isfile(COMBINED_CA_BUNDLE):
        return COMBINED_CA_BUNDLE
    if os.path.isfile(RUSSIAN_GOVERNMENT_CA):
        target = "/tmp/opencode/alfa-combined-ca.pem"
        needs_rebuild = True
        if os.path.isfile(target):
            with open(target, "rb") as existing:
                needs_rebuild = b"Russian Trusted Root CA" not in existing.read()
        if needs_rebuild:
            with open(requests.certs.where(), "rb") as base_file, open(
                RUSSIAN_GOVERNMENT_CA, "rb"
            ) as ca_file, open(target, "wb") as out:
                out.write(base_file.read().rstrip() + b"\n" + ca_file.read())
        return target
    return requests.certs.where()


class AlfaError(Exception):
    """Error returned by the passport or mobile API."""

    def __init__(self, status_code: int, errors: Any, url: str):
        self.status_code = status_code
        self.errors = errors
        self.url = url
        texts = [
            e.get("message") or e.get("id")
            for e in (errors if isinstance(errors, list) else [])
            if isinstance(e, dict)
        ]
        detail = ", ".join(str(t) for t in texts) or str(errors)
        super().__init__(f"HTTP {status_code} at {url}: {detail}")


class AlfaBotChallenge(Exception):
    """Passport returned the Group-IB / FACCT JavaScript anti-bot challenge."""

    def __init__(self, url: str):
        super().__init__(
            f"{url} returned the Group-IB FHP-AK JavaScript challenge (x-gib-pass: false) "
            "instead of JSON. Plain HTTP clients cannot pass it: solve it in a real "
            "browser and pass the resulting cookies with --cookies."
        )


def digits(value: str) -> str:
    return re.sub(r"\D", "", value)


def rsa_pkcs1v15_encrypt(value: str, public_key_base64: str) -> str:
    """Encrypt a card number with a PKCS#1 v1.5 RSA public key (JSEncrypt equivalent).

    `pcKeyBase64` from /api/oid/initialize is the DER SubjectPublicKeyInfo
    without PEM armour; see shared__lib__rsa-publickey-encrypt.ts.
    """
    import base64

    der = base64.b64decode(public_key_base64)
    # Parse DER SubjectPublicKeyInfo: SEQUENCE { ALGORITHM, BIT STRING(RSAPublicKey) }
    pos = 0

    def read_len(data: bytes, i: int) -> tuple[int, int]:
        first = data[i]
        if first < 0x80:
            return first, i + 1
        n = first & 0x7F
        return int.from_bytes(data[i + 1 : i + 1 + n], "big"), i + 1 + n

    assert der[pos] == 0x30
    _, pos = read_len(der, pos + 1)
    assert der[pos] == 0x30  # AlgorithmIdentifier
    alg_len, pos = read_len(der, pos + 1)
    pos += alg_len
    assert der[pos] == 0x03  # BIT STRING
    bit_len, pos = read_len(der, pos + 1)
    assert der[pos] == 0x00  # unused bits
    rsa = der[pos + 1 : pos + bit_len]
    assert rsa[0] == 0x30
    _, pos = read_len(rsa, 1)

    def read_int(data: bytes, i: int) -> tuple[int, int]:
        assert data[i] == 0x02
        length, i = read_len(data, i + 1)
        return int.from_bytes(data[i : i + length], "big"), i + length

    n, pos = read_int(rsa, pos)
    e, _ = read_int(rsa, pos)

    data = value.encode("ascii")
    k = (n.bit_length() + 7) // 8
    if len(data) > k - 11:
        raise ValueError("value too long for RSA key")
    ps = b"\xff" * (k - len(data) - 3)
    block = b"\x00\x02" + ps + b"\x00" + data
    ciphertext = pow(int.from_bytes(block, "big"), e, n)
    return base64.b64encode(ciphertext.to_bytes(k, "big")).decode("ascii")


class AlfaClient:
    def __init__(
        self,
        device_id: str | None = None,
        device_model: str = "Pixel 8",
        device_uuid: str | None = None,
        timeout: int = 30,
        ca_bundle: str | None = None,
        cookies_file: str | None = None,
    ):
        self.device_id = device_id or str(uuid.uuid4())
        self.device_uuid = device_uuid or str(uuid.uuid4())
        self.device_model = device_model
        self.timeout = timeout
        self.ca_bundle = ca_bundle or default_ca_bundle()
        if not os.path.isfile(self.ca_bundle):
            raise ValueError(f"CA bundle not found: {self.ca_bundle}")
        self.session = requests.Session()
        self.session.verify = self.ca_bundle
        if cookies_file:
            self.load_cookies(cookies_file)
        self.session.headers.update(
            {
                "User-Agent": (
                    "Mozilla/5.0 (Linux; Android 16; %s) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Version/4.0 Chrome/131.0.0.0 Mobile Safari/537.36"
                    % device_model
                ),
                "Accept": "application/json, text/plain, */*",
            }
        )
        self.oidc: dict[str, Any] = {}
        self.query_redirect_params: dict[str, Any] = {}
        self.mfa_params: dict[str, Any] = {}
        self.last_redirect_url: str | None = None
        self.access_token: str | None = None
        self.refresh_token: str | None = None
        self.trace_id = str(uuid.uuid4())
        self.request_id = str(uuid.uuid4())

    def load_cookies(self, path: str) -> None:
        """Load a Netscape/Mozilla cookie jar exported from a browser session."""
        from http.cookiejar import MozillaCookieJar

        jar = MozillaCookieJar(path)
        jar.load(path, ignore_discard=True, ignore_expires=True)
        for cookie in jar:
            self.session.cookies.set_cookie(cookie)

    # ------------------------------------------------------------------ discovery

    def discover(self) -> dict[str, Any]:
        resp = self.session.get(DISCOVERY_URL, timeout=self.timeout)
        resp.raise_for_status()
        self.oidc = resp.json()
        return self.oidc

    def build_query_redirect_params(
        self,
        acr_values: str,
        username: str | None = None,
        idpl: str | None = None,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {
            "client_id": CLIENT_ID,
            "scope": SCOPE,
            "response_type": "CODE",
            "acr_values": acr_values,
            "is_webview": "true",
            "device_app_version": APP_VERSION,
            "device_id": self.device_id,
            "device_uuid": self.device_uuid,
            "device_model": self.device_model,
            "device_locale": "ru_RU",
            "device_name": self.device_model,
            "device_os_version": "16",
            "device_boot_time": str(int(time.time())),
            "device_timezone": "+0300",
            "device_app_id": "android",
            "theme": "light",
        }
        if username:
            params["username"] = username
        if idpl:
            params["idpl"] = idpl
        # Keep server-supplied parameters (e.g. non_authorized_user) from the login page.
        params.update(self.query_redirect_params)
        return params

    def init_passport(self) -> None:
        """Seed passport cookies (alfa-csrf, browserId, ...) and read SPA params."""
        resp = self.session.get(LOGIN_URL, timeout=self.timeout)
        resp.raise_for_status()
        match = re.search(r'"queryRedirectParams":(\{[^}]*\})', resp.text)
        if match:
            try:
                self.query_redirect_params, _ = json.JSONDecoder().raw_decode(match.group(1))
            except json.JSONDecodeError:
                pass
        if not self.session.cookies.get("alfa-csrf"):
            print(
                "warning: the login page set no alfa-csrf/browserId cookies; the passport "
                "anti-fraud layer will most likely reject the API calls. Export cookies "
                "from a real browser session and pass them with --cookies.",
                file=sys.stderr,
            )

    def passport_headers(self) -> dict[str, str]:
        csrf = self.session.cookies.get("alfa-csrf", "")
        return {
            "X-CSRF-Token": csrf,
            "X-Request-ID": str(uuid.uuid4()),
            "trace-id": self.trace_id,
            "x-platform": "null",
            "Content-Type": "application/json",
            "Referer": LOGIN_URL,
        }

    @staticmethod
    def _is_bot_challenge(resp: requests.Response) -> bool:
        """Detect the Group-IB anti-fraud interstitial.

        The anti-fraud edge answers with an HTML page that loads FHP-AK.js and
        re-posts the same endpoint from `window.gib` once it collected data.
        """
        return resp.headers.get("x-gib-pass") == "false" or (
            "text/html" in resp.headers.get("Content-Type", "")
            and "window.gib" in resp.text
        )

    def post_passport(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        url = PASSPORT_BASE + path
        resp = self.session.post(
            url, json=body, headers=self.passport_headers(), timeout=self.timeout
        )
        if self._is_bot_challenge(resp):
            raise AlfaBotChallenge(url)
        try:
            data = resp.json()
        except ValueError:
            data = {"raw": resp.text}
        if resp.status_code >= 400 or (isinstance(data, dict) and data.get("errors")):
            raise AlfaError(resp.status_code, data.get("errors", data), url)
        if isinstance(data, dict):
            redirect = data.get("redirectUrl")
            if redirect:
                self.last_redirect_url = redirect
                params = parse_qs(urlparse(redirect).query)
                self.mfa_params.update({k: v[0] for k, v in params.items()})
            for key in ("reference", "code_length", "backoff_to", "phone", "maskedPhone"):
                if key in data:
                    self.mfa_params[key] = data[key]
        return data if isinstance(data, dict) else {}

    # ------------------------------------------------------------------ sign-in

    @staticmethod
    def extract_tokens(url: str | None) -> dict[str, str]:
        if not url:
            return {}
        parsed = urlparse(url)
        params = {k: v[0] for k, v in parse_qs(parsed.query).items()}
        params.update({k: v[0] for k, v in parse_qs(parsed.fragment).items()})
        return {
            k: params[k]
            for k in ("access_token", "refresh_token", "code")
            if k in params
        }

    def _token_from_code(self, code: str) -> dict[str, Any]:
        endpoint = self.oidc.get("token_endpoint")
        if not endpoint:
            raise RuntimeError("OIDC discovery did not provide token_endpoint")
        resp = self.session.post(
            endpoint,
            data={
                "grant_type": "authorization_code",
                "code": code,
                "client_id": CLIENT_ID,
                "redirect_uri": self.oidc.get("redirect_uri", ""),
            },
            timeout=self.timeout,
        )
        if resp.status_code >= 400:
            raise AlfaError(resp.status_code, resp.text, endpoint)
        return resp.json()

    def _sms_factor(self, sms_code: str | None, factor_type: str) -> dict[str, Any]:
        """Request an SMS reference and submit the one-time password."""
        browser_id = self.session.cookies.get("browserId", "")
        self.post_passport(
            "/api/oid/reference",
            {
                "browser_id": browser_id,
                "queryRedirectParams": self.query_redirect_params,
                "previousMultiFactorResponseParams": self.mfa_params,
                "isPush": False,
                "type": factor_type,
                "captchaToken": None,
                "code": "",
            },
        )
        if sms_code is None:
            sms_code = getpass.getpass("SMS code: ").strip()
        return self.post_passport(
            "/api/oid/finishCustomerRegistration",
            {
                "queryRedirectParams": self.query_redirect_params,
                "previousMultiFactorResponseParams": self.mfa_params,
                "isPush": False,
                "type": factor_type,
                "browser_id": browser_id,
                "code": digits(sms_code),
            },
        )

    def _collect_tokens(self, data: dict[str, Any]) -> dict[str, Any]:
        tokens = self.extract_tokens(self.last_redirect_url)
        if "access_token" not in tokens and isinstance(data, dict) and "access_token" in data:
            tokens = {
                "access_token": data["access_token"],
                "refresh_token": data.get("refresh_token", ""),
            }
        if "access_token" not in tokens and "code" in tokens:
            tokens = self._token_from_code(tokens["code"])
        return tokens

    def _finish_login(self, data: dict[str, Any], sms_code: str | None, factor_type: str):
        tokens = self._collect_tokens(data)
        if "access_token" not in tokens:
            data = self._sms_factor(sms_code, factor_type)
            tokens = self._collect_tokens(data)
        if "access_token" not in tokens:
            raise RuntimeError(
                "No access_token in passport response; last redirectUrl: %s"
                % self.last_redirect_url
            )
        self.access_token = tokens["access_token"]
        self.refresh_token = tokens.get("refresh_token")
        return tokens

    def sign_in_by_phone(
        self,
        phone: str,
        password: str | None = None,
        sms_code: str | None = None,
    ) -> dict[str, Any]:
        """Sign in using a phone number (password or phone -> SMS)."""
        self.discover()
        self.init_passport()
        phone_digits = digits(phone)
        self.query_redirect_params = self.build_query_redirect_params(
            "login:sms", username=phone_digits
        )
        if password is not None:
            data = self.post_passport(
                "/api/oid/authorize",
                {
                    "username": phone_digits,
                    "password": password,
                    "queryRedirectParams": self.query_redirect_params,
                },
            )
        else:
            data = self.post_passport(
                "/api/oid/phoneRegistrationCustomer",
                {
                    "queryRedirectParams": self.query_redirect_params,
                    "phone": phone_digits,
                },
            )
        return self._finish_login(data, sms_code, "PHONE")

    def sign_in_by_card(
        self,
        card: str,
        phone: str | None = None,
        password: str | None = None,
        sms_code: str | None = None,
        encrypt_card: bool = False,
    ) -> dict[str, Any]:
        """Sign in using a card number (password or card -> SMS)."""
        self.discover()
        self.init_passport()
        card_digits = digits(card)
        phone_digits = digits(phone) if phone else ""
        self.query_redirect_params = self.build_query_redirect_params(
            "card_account:sms", username=phone_digits or card_digits, idpl=card_digits
        )
        if password is not None:
            data = self.post_passport(
                "/api/oid/authorize",
                {
                    "username": card_digits,
                    "password": password,
                    "queryRedirectParams": self.query_redirect_params,
                },
            )
        else:
            body: dict[str, Any] = {"phone": phone_digits, "type": "CARD"}
            if encrypt_card:
                init = self.post_passport(
                    "/api/oid/initialize",
                    {
                        "enroll": "card",
                        "client_id": CLIENT_ID,
                        "phone": phone_digits,
                    },
                )
                body["encCard"] = rsa_pkcs1v15_encrypt(card_digits, init["pcKeyBase64"])
                body["pcKeyId"] = init["pcKeyId"]
            else:
                body["card"] = card_digits
            body["queryRedirectParams"] = self.query_redirect_params
            data = self.post_passport("/api/oid/registerCustomer", body)
        return self._finish_login(data, sms_code, "CARD")

    # ------------------------------------------------------------------ mobile API

    def mobile_headers(self) -> dict[str, str]:
        headers = {
            "DEVICE-ID": self.device_id,
            "DEVICE-MODEL": self.device_model,
            "APP-VERSION": APP_VERSION,
            "OS-VERSION": "16",
            "OS": "android",
            "Accept": "application/json",
        }
        if self.access_token:
            headers["Authorization"] = "Bearer " + self.access_token
        return headers

    def establish_app_session(self, login: str = "") -> dict[str, Any]:
        """POST /mobile/gateway/login?token=... (ns2.b / lnm in the APK)."""
        resp = self.session.post(
            GATEWAY_LOGIN_URL,
            params={"token": self.access_token or ""},
            headers=self.mobile_headers(),
            timeout=self.timeout,
        )
        if resp.status_code >= 400:
            raise AlfaError(resp.status_code, resp.text, resp.url)
        return resp.json() if resp.content else {}

    def refresh_tokens(self) -> dict[str, Any]:
        """Exchange refresh_token for a new SENSE access token (HTTP 419 handler)."""
        if not self.refresh_token:
            raise RuntimeError("No refresh_token available")
        resp = self.session.post(
            API_BASE + "gateway/refresh_token",
            json={"refresh_token": self.refresh_token},
            headers=self.mobile_headers(),
            timeout=self.timeout,
        )
        if resp.status_code >= 400:
            # Legacy OIDC refresh endpoint fallback.
            if not self.oidc:
                self.discover()
            endpoint = self.oidc.get("token_endpoint")
            if endpoint:
                resp = self.session.post(
                    endpoint,
                    data={
                        "grant_type": "refresh_token",
                        "refresh_token": self.refresh_token,
                        "client_id": CLIENT_ID,
                    },
                    timeout=self.timeout,
                )
        if resp.status_code >= 400:
            raise AlfaError(resp.status_code, resp.text, resp.url)
        data = resp.json()
        self.access_token = data.get("accessToken") or data.get("access_token")
        self.refresh_token = data.get("refreshToken") or data.get("refresh_token")
        return data

    def get_accounts(self, account_type: str = "EE", currency: str | None = None) -> list[dict]:
        """GET v1/account -> AccountsListResponse.accounts (list of Account)."""
        params: dict[str, str] = {"type": account_type}
        if currency:
            params["currency"] = currency
        url = API_BASE + "v1/account"
        resp = self.session.get(
            url, params=params, headers=self.mobile_headers(), timeout=self.timeout
        )
        if resp.status_code == 419:
            self.refresh_tokens()
            resp = self.session.get(
                url, params=params, headers=self.mobile_headers(), timeout=self.timeout
            )
        if resp.status_code >= 400:
            raise AlfaError(resp.status_code, resp.text, resp.url)
        data = resp.json()
        accounts = data.get("accounts", [])
        return accounts if isinstance(accounts, list) else []


def print_accounts(accounts: list[dict]) -> None:
    if not accounts:
        print("No accounts returned.")
        return
    for acc in accounts:
        amount = acc.get("amount") or {}
        value = amount.get("value", "?")
        curr = amount.get("currency", "?")
        minor = amount.get("minorUnits", "?")
        cards = ", ".join(
            str(c.get("title") or c.get("cardId") or c.get("id"))
            for c in (acc.get("cards") or [])
        )
        line = (
            f"{acc.get('number', '?'):20} "
            f"{str(acc.get('type')):4} "
            f"{value} {curr} (minorUnits={minor})  "
            f"{acc.get('description', '')}"
        )
        if cards:
            line += f"  [cards: {cards}]"
        print(line)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "method",
        choices=("phone", "card", "accounts"),
        help="sign-in method, or 'accounts' to fetch accounts with an existing token",
    )
    parser.add_argument("--phone", help="phone number (sign in / card lookup)")
    parser.add_argument("--card", help="card number")
    parser.add_argument("--password", help="passport password (skip SMS step when supplied)")
    parser.add_argument("--sms-code", help="SMS one-time code (prompts interactively if omitted)")
    parser.add_argument(
        "--encrypt-card",
        action="store_true",
        help="RSA-encrypt the card number using pcKey from /api/oid/initialize",
    )
    parser.add_argument("--access-token", default=os.getenv("ALFA_ACCESS_TOKEN"))
    parser.add_argument("--refresh-token", default=os.getenv("ALFA_REFRESH_TOKEN"))
    parser.add_argument("--device-id", help="stable DEVICE-ID header value")
    parser.add_argument(
        "--cookies",
        default=os.getenv("ALFA_COOKIES"),
        help="Netscape cookie jar exported from a browser session that already "
        "passed the Group-IB anti-bot challenge (or ALFA_COOKIES)",
    )
    parser.add_argument(
        "--ca-bundle",
        default=os.getenv("ALFA_CA_BUNDLE") or default_ca_bundle(),
        help="CA bundle PEM including the Russian government root CA "
        "(default: /tmp/opencode/combined-ca.pem or ALFA_CA_BUNDLE)",
    )
    parser.add_argument("--account-type", default="EE", help="v1/account type query (default: EE)")
    parser.add_argument("--currency", help="optional v1/account currency filter")
    parser.add_argument("--login-session", action="store_true", help="call gateway/login first")
    parser.add_argument("--json", action="store_true", help="print raw account JSON")
    args = parser.parse_args(argv)

    if args.method == "phone" and args.card:
        parser.error("--card is only valid with the 'card' method")

    client = AlfaClient(
        device_id=args.device_id, ca_bundle=args.ca_bundle, cookies_file=args.cookies
    )
    if args.access_token:
        client.access_token = args.access_token
    if args.refresh_token:
        client.refresh_token = args.refresh_token

    try:
        if args.method == "phone":
            if not args.phone:
                parser.error("--phone is required for phone sign-in")
            client.sign_in_by_phone(args.phone, args.password, args.sms_code)
        elif args.method == "card":
            if not args.card:
                parser.error("--card is required for card sign-in")
            client.sign_in_by_card(
                args.card, args.phone, args.password, args.sms_code, args.encrypt_card
            )
        if not client.access_token:
            parser.error("no access_token; sign in or pass --access-token")
        if args.login_session:
            client.establish_app_session()
        accounts = client.get_accounts(args.account_type, args.currency)
    except (
        AlfaError,
        AlfaBotChallenge,
        requests.RequestException,
        RuntimeError,
        ValueError,
        OSError,
    ) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(accounts, ensure_ascii=False, indent=2))
    else:
        print_accounts(accounts)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
