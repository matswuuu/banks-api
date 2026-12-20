# Ozon Bank Android app (`ozon-bank.apk`) - reverse-engineering notes

Static analysis of the Ozon Bank Android APK: HTTP API hosts, global headers, authentication, and a catalog of every Retrofit endpoint with its parameters, request body, headers and response type, plus the JSON schemas of the DTOs they use.

| | |
|---|---|
| App package | `ru.ozon.fintech.finance` |
| Version | `19.31.0` (versionCode `16030335`) |
| SDK | min 26, target 35, compile 35 (Android 15) |
| APK | 96 MB, 5 `classes*.dex`, ~17.9k classes decompiled |
| Endpoints catalogued | **88** (15 GET, 73 POST) |
| Interfaces | 40 Retrofit/Kotlin service interfaces |
| Feature modules | 16 (from Kotlin `@Metadata` module names) |
| DTO schemas | 222 request/response models (fields and enum constants) |
| Tooling | `jadx` 1.5.1 decompilation, regex/JSON parsing scripts, `androguard` (manifest) |

> Paths are listed exactly as written in the `@GET`/`@POST`/... annotations. They are relative to the base URL of the Retrofit instance that serves the interface - see [Hosts and base URLs](#3-hosts-and-base-urls). Placeholders such as `{action}` are path parameters.

## Contents

1. [App overview and obfuscation](#1-app-overview-and-obfuscation)
2. [Transport stack](#2-transport-stack)
3. [Hosts and base URLs](#3-hosts-and-base-urls)
4. [Common headers, auth and interceptors](#4-common-headers-auth-and-interceptors)
5. [Endpoint catalog](#5-endpoint-catalog) - 16 modules, 88 endpoints
6. [DTO schemas](#6-dto-schemas) - 222 models
7. [Retrofit annotation legend](#7-retrofit-annotation-legend)
8. [Caveats](#8-caveats)

## 1. App overview and obfuscation

Ozon Bank (Озон Банк) is the banking app of the Ozon ecosystem. It is a multi-module Kotlin Android application (Jetpack Compose and classic views, Hilt/Dagger, OkHttp/Retrofit, Kotlin coroutines, Moshi and Gson) that embeds Ozon's own SDKs: the Ozon ID SDK (`ozon-id-sdk_release` - SSO, native auth, biometry, cross-app login, Mobile ID), the Ozon push SDK, the tracker SDK, the in-app update SDK, the Ozon host-config SDK and an A/B-test client (`abzone`).

Obfuscation is R8/ProGuard with name mangling and partial repackaging:

- Large parts of the app keep readable `ru.ozon.*` package names, but framework and infrastructure classes are renamed into short packages (`Av`, `Hn`, `Kq`, `Bo`, `En`, `Lq`, `Tj`, `qt`, `qu`, `Np`, `Op`, `js`, ...) and short class names (`Q`, `P`, `T`, `a0`, `e0`, ...).
- **Retrofit's HTTP annotations are not obfuscated** - `retrofit2.http.*` is used directly (section 7). OkHttp, however, is renamed: `Ce.Q` = `OkHttpClient`, `Ce.P` = `OkHttpClient.Builder`, `Ce.K` = `Interceptor`, `Ce.T` = `Request.Builder`, `Ce.e0` = `ResponseBody`. Moshi and Gson are partly renamed too (`Ja.r` = Moshi `@JsonClass`, `Ja.InterfaceC1238o` = Moshi `@Json`, `E9.b` = Gson `@SerializedName`, `E9.a` = Gson `@JsonAdapter`).
- Kotlin `@Metadata` is retained, so the owning feature module (`d2` array, e.g. `ozon-id-sdk_release`) is recovered and used to group the catalog in section 5.
- Native code (`.so`) covers the Ozon ID SDK (`libozon-id-sdk.so`), SaluteVision, Sentry, Cronet (WebView networking), ONNX runtime, ML Kit OCR/barcode and Glide WebP. This document covers the Java/Kotlin layer only.
- Scope: all 88 Retrofit-declared HTTP endpoints in the 40 service interfaces found in the APK, including the bundled SDKs. WebView traffic and direct OkHttp calls (log shipping, WebView assets) are not Retrofit endpoints and are not rows in section 5 (see section 8).

## 2. Transport stack

- **OkHttp** (renamed, `Ce.*`) clients shared per API group, with a CookieJar for session cookies (`Ce.InterfaceC0643v`) and interceptor chains for Ozon ID session refresh, testing headers and analytics.
- **Retrofit 2** service interfaces (`retrofit2` package retained), mostly Kotlin `suspend` functions (the Continuation is `zc.InterfaceC5754a`), plus `Call<T>` and `retrofit2.Response<T>` returns. Converters: Moshi (`MoshiConverterFactory`) for JSON and Scalars for the analytics bodies.
- **Multipart uploads** (camera video, audio recording, document photos) and one `@Streaming` download (`OfflineNetwork.downloadImage` -> `ResponseBody`).
- **CookieJar-based session** - the browser/WebView and the native clients share Ozon ID session cookies; `qu/C4501m` refreshes the session on HTTP 401 + `x-o3-gdecision` and replays the request.
- **WebView** flows for the bank UI (`finance.ozon.ru`, `checkout.ozon.ru`, ...), with a native bridge that provides the WebView with the same `x-o3-*`/`x-ob-*` header set (`js/b.java`, `GetHeadersRequest`). Cronet (`libcronet`) provides WebView networking.
- **No certificate pinning, no WebSocket and no SSE** were found in this build; the only pin-related surface is the remote pin-set endpoint `https://pins.finance.ozon.ru` (`SettingsNetworkPins`), which is fetched over HTTPS.
- Telemetry: Sentry (crash reporting), AppTracer (APM), MobileHealth and Graylog (analytics), plus the push SDK status/token APIs.

## 3. Hosts and base URLs

These base URLs appear as constants in the code. The production fintech host is `api.finance.ozon.ru`; `ozonru.me` names are the staging twins (selected by the `EnumC3921b` domain enum or by a QA SharedPreferences override).

| Base URL | Purpose | Evidence in code |
|---|---|---|
| `https://api.finance.ozon.ru` | Primary fintech/bank REST API base (auth, settings, operations, offline, notifications, camera, audio, OTP, metrics) | `Tj/g.java` (`f18393h`), `Lq/r.java` (`getBankApiUrl`), Retrofit builders `Kq/b.java`, `Bo/c.java`, `Hn/g.java`, `Hn/h.java`, `En/j.java`; Ozon ID base `"https://api.finance." + domain` in `qt/C4478p.java` |
| `https://api.finance.ozonru.me` | Staging twin of the fintech API host | `qt/C4478p.java` (`EnumC3921b` stage domain `ozonru.me`), `Dp/a.java` allow-list |
| `https://sso.ozon.ru/api/` | SSO2 endpoints of Ozon ID (`Sso2Api`) | `qt/C4478p.java` (`EnumC3921b.f36930g` = `https://sso.ozon.ru/api/`) |
| `https://api.ozon.ru` | Ozon platform API base for the bundled SDKs (push, in-app update, host-config) | `lt/EnumC3921b.java` (`f36929f`), `Jh/a.java`, `lw/b.java`, `Ss/c.java` (`AppId.BX`) |
| `https://api.stg.ozonru.me` | Staging twin of the Ozon platform API | `lt/EnumC3921b.java` (`f36929f` for the staging domain) |
| `https://xapi.ozon.ru` | Analytics/tracking API and log shipping | `lt/EnumC3921b.java` (`f36927d`), `ru/ozon/tracker/di/RetrofitModule.java`, `ru/ozon/fintech/analytic/network/GraylogNetwork.java` (`GRAY_LOG_BASE_URL = https://xapi.ozon.ru/api/logs-shredder/`), `Sw/b.java` |
| `https://finance.ozon.ru` | Web bank / deep-link host | `Tj/g.java` (`f18391f`), `Dp/a.java` allow-list |
| `https://pins.finance.ozon.ru` | Remote certificate/public-key pin-set endpoint | `Tj/g.java` (`f18396k`), `Hn/g.java` (`SettingsNetworkPins` builder) |
| `https://ft-common-ozon-sdk.ozon.ru` | Ozon host-config SDK domain for Ozon Bank app ids (B2C/B2B/PVZ) | `Ss/c.java` (`c()`), Retrofit builder `Av/p.java` (consumes the host-config SDK host) |
| `https://meet.finance.ozon.ru` | Support-call / meeting host | `Dp/a.java` allow-list, `Bq/a.java` |
| `https://n.finance.ozon.ru` | Alternate finance host | `Dp/a.java` allow-list |
| `https://checkout.ozon.ru` | Checkout web flow | `Dp/a.java` allow-list, `Dp/f.java` URL patterns |
| `https://securepay.ozon.ru` | Secure payment web flow | `Dp/a.java` allow-list |
| `https://invest.ozon.ru` | Investment web flow | `Dp/a.java` allow-list |
| `https://leasing.ozon.ru` | Leasing web flow | `Dp/a.java` allow-list |
| `https://pci.finance.ozon.ru`, `https://e2e.finance.ozon.ru` | PCI / end-to-end test web hosts | `Dp/a.java` allow-list |
| `https://ozon-stg.ozonru.me` and the other `*.ozonru.me` hosts (`bank`, `finance`, `new.finance`, `meet.finance`, `checkout`, `securepay`, `securepay-ru`, `e2e.finance`, `pci.finance`, `albuss-stg`, `borrower-account-frontend-stg`, `borrower-account-frontend-stable-stg`, `leasing`) | Staging web/allow-list twins | `Dp/a.java` allow-list (set `f6599a`) |
| `https://io-bank-mobile.ozone.ru` | MobileHealth analytics backend | `Tj/j.java` (`MobileHealthConfig`) |
| `https://sentry.ozon.ru` | Sentry crash-reporting DSN host (the DSN key is not reproduced) | `ru/ozon/fintech/finance/AppFinance.java` |
| `https://id.vk.ru`, `https://api.vk.ru` | VK ID login SDK | `com/vk/id/network/InternalVKIDRealApi.java`, dex strings |
| `https://esia.gosuslugi.ru` | ESIA state-services login | dex strings |
| `http://mobileid` | Dummy Retrofit base URL for the MTS Mobile ID API - every method passes its real URL as `@Url` | `ju/m.java` (`MtsApi`) |

The app also keeps explicit host allow-lists for WebView URLs: the staging set (`localhost`, `10.0.2.2`, `bank.ozonru.me`, `finance.ozonru.me`, `albuss-stg.ozonru.me`, `meet.finance.ozonru.me`, `new.finance.ozonru.me`, `e2e.finance.ozonru.me`, `pci.finance.ozonru.me`, `checkout.ozonru.me`, `securepay-ru.ozonru.me`, `securepay.ozonru.me`, `borrower-account-frontend-stg.ozonru.me`, `borrower-account-frontend-stable-stg.ozonru.me`, `leasing.ozonru.me`) and the production set (`bank.ozon.ru`, `finance.ozon.ru`, `n.finance.ozon.ru`, `meet.finance.ozon.ru`, `e2e.finance.ozon.ru`, `pci.finance.ozon.ru`, `checkout.ozon.ru`, `securepay.ozon.ru`, `invest.ozon.ru`, `leasing.ozon.ru`) in `Dp/a.java`.

## 4. Common headers, auth and interceptors

### 4.1 Headers added globally

Ozon's platform header set appears on Ozon Bank/Ozon ID HTTP traffic, both on native clients and in the header map handed to WebView pages through the `GetHeadersRequest` native bridge (`js/b.java` builds the WebView header map; `Av/f.java` is the testing-header OkHttp interceptor; `Tj/h.java` adds the same headers in the in-app update SDK).

| Header | Value |
|---|---|
| `x-o3-app-name` | Application name |
| `x-o3-app-version` | Combined app version |
| `x-app-version` | `app/android/<version>/<package>/<versionName>` (`Tj/g.java` `getAppVersionCombined`) |
| `x-o3-device-type` | `mobile` |
| `x-o3-device-language` | Device language |
| `x-o3-language` | Selected language |
| `x-o3-sys-languages` | System language list |
| `x-o3-os-version` | Android release |
| `x-o3-sdk-versions` | Bundled SDK versions |
| `x-o3-meshversion` | Service-mesh version (from testing settings) |
| `x-o3-ab-variants` | A/B experiment variants |
| `x-o3-internal-headers-token` | Internal testing header token (secret - role only) |
| `x-o3-trace-id` | Distributed trace id; echoed by the API and consumed by the 401 refresh interceptor (`qu/C4501m.java`) |
| `x-o3-sample-trace` | Trace sampling / QA header |
| `x-o3-gdecision` | Auth-challenge decision returned by the API with HTTP 401 |
| `x-o3-test-name` | QA test name |
| `x-o3-ob-testing-auth-ttl` | Session TTL override for testing |
| `x-o3-fp` | Device fingerprint |
| `x-ob-sessionid` | Ozon Bank session id (also an explicit `@Header` on `AuthPinpadNetwork`) |
| `x-ob-theme` | UI theme (`light`/`dark`) |
| `x-ob-model-device` | Device model |
| `x-ob-osver` | OS version |
| `x-ob-interface-scale` | Font scale |
| `x-ob-insets` | Window insets |
| `x-ob-cold-start` | Cold-start flag (explicit `@Header` parameter) |
| `x-ob-fast-entry` | Fast-entry mode |
| `x-ob-biometry-token` | Biometric fast-entry token |
| `x-ob-user-appsflyer-id` | AppsFlyer device id |
| `x-ob-tab-id` | Bottom-tab id |
| `x-ob-new-arch`, `x-ob-fullscreen-enabled`, `x-ob-ozon-payment-fullscreen` | `true` |
| `x-app-uuid` | Installation UUID |
| `x-device-status` | Device integrity / root status |
| `x-requested-with` | `ru.ozon.app` |
| `user-agent` / `User-Agent` | WebView / OkHttp user agent |
| `Cookie` | Ozon ID / web session cookies (managed by the OkHttp CookieJar) |
| `Authorization` | `Bearer` token where used - the analytics client sends a static bearer token (not reproduced); the Ozon ID session itself is cookie-based |
| `x-ad-params` | Advertising parameters |
| `ob-testing-features`, `ob-testing-features-v2` | Testing feature overrides |
| `x-ob-test-login`, `x-ob-test-password` | QA login/password headers |
| `x-fe-ob-features-mock` | Feature-toggle mock |
| `is-mobile-autotests` | `true` in autotest builds |
| `Sec-CH-Prefers-Color-Scheme` | Preferred colour scheme |

### 4.2 Authentication model

- Identity is provided by **Ozon ID** (Ozon SSO). The bank app itself does not keep an access/refresh token pair in its own preferences - the Ozon ID SDK owns the session and the OkHttp `CookieJar` (`Ce.InterfaceC0643v`) carries the session cookies.
- On **HTTP 401** with an `x-o3-gdecision` challenge header, the interceptor `qu/C4501m` refreshes the Ozon ID session and replays the original request; the trace id from `x-o3-trace-id` is used for the refresh call.
- Native auth endpoints (module `ozon-id-sdk_release`): login/throttle/biometric token/fast-login/logout (`AuthNetworkApiV2`), device public key and biometry settings (`AuthBiometryApi`), cross-app autologin and challenge flows (`CrossAppApi`, `CrossAppChallengeApi`), fingerprint (`FingerprintApi`), instant login (`InstantLoginApi`), SSO2 domain config (`Sso2Api`), user switch and profile (`SwitchUserApi`, `GetUserApi`), MTS Mobile ID (`MtsApi`).
- Ozon ID composer pages are served from `composer-api.bx` paths and from `@Url` parameters (the SSO base is `https://sso.ozon.ru/api/`); the auth flow is page-oriented (`PageResponse<...>` DTOs).
- MTS Mobile ID operator hosts are allow-listed in `Zp/c.java`: `idgw.mobileid.mts.ru`, `mobileid.megafon.ru`, `m-c.t2.ru`, `he-mc.t2.ru`, `balance.beeline.ru`, `ozonid-mobile-id-latest.stg.a.o3.ru`.
- Push registration binds the FCM/HMS/RuStore token to the user with `actionV2TokenUpdate` (`push-sdk_release`).
- No device-secret or passcode-encryption headers (like `AUTH-DEVICE-SECRET` in some other banks) were found in the sources; device binding is done through the Ozon ID public-key endpoints (`setDevicePublicKey`, `publicKeyBindMobile`).
- The analytics OkHttp client adds a hard-coded `Authorization: Bearer ...` token in `AuthInterceptor` (a static credential - described by role only, never reproduced).

## 5. Endpoint catalog

Grouped by feature module (Kotlin `@Metadata` module name), then by interface. Every row is one annotated method.

**Column legend**

- **Verb** - HTTP method (`GET`, `POST`).
- **Path** - annotation value; `{name}` are `@Path` placeholders; *(dynamic URL)* means the URL is passed as an `@Url` parameter.
- **Params / body / headers** - `path:`, `query:`, `query-map:`, `header:`, `body:`, `part:`, `url: dynamic`; `Type?` is nullable; `[multipart]`, `[streaming]`, `[form-urlencoded]` are method-level flags; `hdr:` lines are static `@Headers`.
- **Response** - element type of `Call`/`Response`, or the `Continuation<? super T>` type for `suspend` functions.

Quick stats:

| Module | Endpoints | Interfaces |
|---|---|---|
| [`abzone_release`](#51-abzone_release-2-endpoints) | 2 | 2 |
| [`camera`](#52-camera-2-endpoints) | 2 | 1 |
| [`fintech-analytic`](#53-fintech-analytic-2-endpoints) | 2 | 2 |
| [`fintech-auth`](#54-fintech-auth-5-endpoints) | 5 | 1 |
| [`fintech-notifications`](#55-fintech-notifications-2-endpoints) | 2 | 1 |
| [`fintech-settings`](#56-fintech-settings-5-endpoints) | 5 | 3 |
| [`in-app-update-sdk_googlePlayStore`](#57-in-app-update-sdk_googleplaystore-2-endpoints) | 2 | 2 |
| [`metrix`](#58-metrix-1-endpoint) | 1 | 1 |
| [`offline`](#59-offline-5-endpoints) | 5 | 1 |
| [`operations`](#510-operations-3-endpoints) | 3 | 1 |
| [`otp-sms`](#511-otp-sms-1-endpoint) | 1 | 1 |
| [`ozon-id-sdk_release`](#512-ozon-id-sdk_release-43-endpoints) | 43 | 16 |
| [`ozon-network_release`](#513-ozon-network_release-1-endpoint) | 1 | 1 |
| [`push-sdk_release`](#514-push-sdk_release-6-endpoints) | 6 | 4 |
| [`record-audio`](#515-record-audio-2-endpoints) | 2 | 1 |
| [`tracker-sdk_release`](#516-tracker-sdk_release-6-endpoints) | 6 | 2 |

### 5.1 `abzone_release` (2 endpoints)

#### `NewAbTestApi`

*Source:* `ru/ozon/app/android/abtool/data/network/NewAbTestApi.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `api/composer-api.bx/_action/getMobileConfigsV2` | body: `ConfigsRequest` | `ConfigsResponse` |

#### `OldAbTestApi`

*Source:* `ru/ozon/app/android/abtool/data/network/OldAbTestApi.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `composer-api.bx/_action/getMobileConfigsV2` | body: `ConfigsRequest` | `ConfigsResponse` |

### 5.2 `camera` (2 endpoints)

#### `CameraNetwork`

*Source:* `ru/ozon/fintech/features/camera/network/CameraNetwork.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `{path}` | path: `path` (`String`)<br>body: `Y`<br>hdr: `Cache-Control: no-cache`<br>hdr: `Accept: application/json`<br>hdr: `Content-Type: application/json` | `List<Object>` |
| POST | `/public/files/upload` | query: `source` (`String`)<br>part: `N`<br>[multipart] | `CameraVideoUploadResponse` |

### 5.3 `fintech-analytic` (2 endpoints)

#### `GraylogNetwork`

*Source:* `ru/ozon/fintech/analytic/network/GraylogNetwork.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `log` | body: `String`<br>hdr: `Cache-Control: no-cache`<br>hdr: `Accept: application/json`<br>hdr: `Content-Type: application/json` | `Unit` |

#### `MobileHealthNetwork`

*Source:* `ru/ozon/fintech/analytic/network/MobileHealthNetwork.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/load-events` | body: `Y`<br>hdr: `Cache-Control: no-cache`<br>hdr: `Accept: application/json`<br>hdr: `Content-Type: application/json` | `Unit` |

### 5.4 `fintech-auth` (5 endpoints)

#### `AuthNetworkApiV2`

*Source:* `ru/ozon/fintech/auth/network/AuthNetworkApiV2.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `mobile/auth/createBiometricToken` | body: `AuthCreateBiometricTokenRequestDto`<br>hdr: `Cache-Control: no-cache`<br>hdr: `accept: application/json`<br>hdr: `Content-Type: application/json` | `AuthCreateBiometricTokenResponseDto` |
| POST | `mobile/auth/login` | body: `AuthLoginRequestDto`<br>hdr: `Cache-Control: no-cache`<br>hdr: `accept: application/json`<br>hdr: `Content-Type: application/json` | `AuthLoginResponseDto` |
| POST | `mobile/auth/throttleStatus` | hdr: `Cache-Control: no-cache`<br>hdr: `accept: application/json`<br>hdr: `Content-Type: application/json` | `AuthThrottleStatusResponseDto` |
| POST | `/mobile/auth/enableFastLogin` | body: `EnableFastEntryRequestDto`<br>hdr: `Cache-Control: no-cache`<br>hdr: `accept: application/json`<br>hdr: `Content-Type: application/json` | `EnableFastEntryResponseDto` |
| POST | `mobile/obank/postLogout` | hdr: `Cache-Control: no-cache`<br>hdr: `accept: application/json` | `Unit` |

### 5.5 `fintech-notifications` (2 endpoints)

#### `FintechNotificationApi`

*Source:* `ru/ozon/fintech/notifications/network/FintechNotificationApi.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `mobile/obank/encryptedPush` | body: `NotificationGwt3dsBody`<br>hdr: `Cache-Control: no-cache`<br>hdr: `accept: application/json`<br>hdr: `Content-Type: application/json` | `NotificationGwt3dsResponse` |
| POST | `mobile/rudy/get-push` | query: `id` (`String`) | `GetPushBodyResponse` |

### 5.6 `fintech-settings` (5 endpoints)

#### `FeaturesNetwork`

*Source:* `ru/ozon/fintech/settings/network/FeaturesNetwork.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `{path}` | path: `path` (`String`)<br>body: `FeatureFlagsRequest`<br>hdr: `Cache-Control: no-cache`<br>hdr: `Accept: application/json`<br>hdr: `Content-Type: application/json` | `List<FeatureFlag>` |
| POST | `{path}` | path: `path` (`String`)<br>body: `FeatureFlagsRequest`<br>hdr: `Cache-Control: no-cache`<br>hdr: `Accept: application/json`<br>hdr: `Content-Type: application/json` | `List<FeatureFlag>` |

#### `SettingsNetworkPins`

*Source:* `ru/ozon/fintech/settings/network/SettingsNetworkPins.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/sign` | hdr: `Cache-Control: no-cache`<br>hdr: `accept: application/json` | `Sign` |
| GET | `/` | hdr: `Cache-Control: no-cache`<br>hdr: `accept: application/json` | `e0` |

#### `AuthPinpadNetwork`

*Source:* `ru/ozon/fintech/settings/network/AuthPinpadNetwork.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `mobile/auth/pinpad` | header: `x-ob-cold-start` (`boolean`)<br>header: `x-ob-sessionid` (`String`)<br>body: `AuthPinpadRequestDto`<br>hdr: `Cache-Control: no-cache`<br>hdr: `accept: application/json`<br>hdr: `Content-Type: application/json` | `AuthPinpad` |

### 5.7 `in-app-update-sdk_googlePlayStore` (2 endpoints)

#### `CheckUpdateApiV1`

*Source:* `ru/ozon/android/inAppUpdate/internal/network/CheckUpdateApiV1.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `mobileDeployer/GetDownloadLink` | header: `x-o3-app-name` (`String`)<br>header: `x-o3-app-version` (`String`)<br>header: `User-Agent` (`String`) | `CheckUpdateResponseDTO` |

#### `CheckUpdateApiV2`

*Source:* `ru/ozon/android/inAppUpdate/internal/network/CheckUpdateApiV2.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `mobileDeployer/GetDownloadLink` | - | `CheckUpdateResponseDTO` |

### 5.8 `metrix` (1 endpoint)

#### `FintechMetrixNetwork`

*Source:* `ru/ozon/fintech/features/metrix/network/FintechMetrixNetwork.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `load-metrics` | body: `MetrixDto`<br>hdr: `Cache-Control: no-cache`<br>hdr: `Accept: application/json`<br>hdr: `Content-Type: application/json` | `Unit` |

### 5.9 `offline` (5 endpoints)

#### `OfflineNetwork`

*Source:* `ru/ozon/fintech/features/offline/network/OfflineNetwork.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | *(dynamic URL)* | url: dynamic (`@Url`)<br>[streaming] | `e0` |
| GET | `mobile/offline/curtains` | hdr: `Cache-Control: no-cache`<br>hdr: `accept: application/json`<br>hdr: `Content-Type: application/json` | `CbottomData` |
| GET | `mobile/offline/main` | hdr: `Cache-Control: no-cache`<br>hdr: `accept: application/json`<br>hdr: `Content-Type: application/json` | `MainData` |
| GET | `mobile/offline/transfer` | hdr: `Cache-Control: no-cache`<br>hdr: `accept: application/json`<br>hdr: `Content-Type: application/json` | `TransferData` |
| POST | `/mobile/obank/features` | body: `Y`<br>hdr: `Cache-Control: no-cache`<br>hdr: `accept: application/json`<br>hdr: `Content-Type: application/json` | `List<Object>` |

### 5.10 `operations` (3 endpoints)

#### `OperationsApi`

*Source:* `ru/ozon/fintech/features/operations/network/OperationsApi.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `c2bReceipt.json` | query: `id` (`String`)<br>hdr: `Cache-Control: no-cache`<br>hdr: `accept: application/json` | `C2bReceiptContainer` |
| GET | `operation.json` | query: `id` (`String`)<br>hdr: `Cache-Control: no-cache`<br>hdr: `accept: application/json` | `OperationInfoDto` |
| GET | `receipt.json` | query: `id` (`String`)<br>hdr: `Cache-Control: no-cache`<br>hdr: `accept: application/json` | `ReceiptContainer` |

### 5.11 `otp-sms` (1 endpoint)

#### `OtpSmsNetworkApi`

*Source:* `ru/ozon/fintech/features/otp/sms/network/OtpSmsNetworkApi.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `mobile/offline/totpGetOcraPrivateKey` | - | `OtpKeyData` |

### 5.12 `ozon-id-sdk_release` (43 endpoints)

#### `ComposerAuthApi`

*Source:* `ru/ozon/id/nativeauth/data/api/ComposerAuthApi.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | *(dynamic URL)* | url: dynamic (`@Url`) | `PageResponse<AccountMergeDTO>` |
| POST | *(dynamic URL)* | url: dynamic (`@Url`) | `PageResponse<ConfirmTrustedDeviceDTO>` |
| POST | *(dynamic URL)* | query: `iso` (`String`)<br>body: `GetEntryRequestBody`<br>url: dynamic (`@Url`) | `PageResponse<EntryDTO>` |
| POST | *(dynamic URL)* | url: dynamic (`@Url`) | `PageResponse<OtpDTO>` |
| POST | *(dynamic URL)* | url: dynamic (`@Url`) | `PageResponse<PageAgreementWithConditionsDTO>` |
| POST | *(dynamic URL)* | url: dynamic (`@Url`) | `PageResponse<PageNotificationDTO>` |
| POST | *(dynamic URL)* | url: dynamic (`@Url`) | `PageResponse<PageSocialAdditionalOptionDTO>` |
| POST | *(dynamic URL)* | url: dynamic (`@Url`) | `PageResponse<PhoneCodeCountrySelectDTO>` |
| POST | *(dynamic URL)* | url: dynamic (`@Url`) | `PageResponse<RequestPhoneAccessDTO>` |
| POST | *(dynamic URL)* | url: dynamic (`@Url`) | `PageResponse<RestoreAccesDTO>` |

#### `ActionApi`

*Source:* `ru/ozon/id/nativeauth/data/api/ActionApi.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | *(dynamic URL)* | body: `Map<String, Object>`<br>url: dynamic (`@Url`) | `BiometryEntryActionDTO` |
| POST | *(dynamic URL)* | body: `Map<String, Object>`<br>url: dynamic (`@Url`) | `FastEntryActionDTO` |
| POST | *(dynamic URL)* | body: `Map<String, Object>`<br>url: dynamic (`@Url`) | `FastEntryActionDTO` |
| POST | *(dynamic URL)* | url: dynamic (`@Url`) | `PkceAuthParamEntryActionDTO` |
| POST | *(dynamic URL)* | url: dynamic (`@Url`) | `LoginErrorActionDTO` |
| POST | *(dynamic URL)* | body: `Map<String, Object>`<br>url: dynamic (`@Url`) | `FastEntryActionDTO` |
| POST | *(dynamic URL)* | url: dynamic (`@Url`) | `DeeplinkOtpFlowDTO` |

#### `FintechRecoveryCameraApi`

*Source:* `ru/ozon/id/nativeauth/fintech/api/FintechRecoveryCameraApi.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/mobile/obank/features` | body: `Y`<br>hdr: `Cache-Control: no-cache`<br>hdr: `accept: application/json`<br>hdr: `Content-Type: application/json` | `List<Object>` |
| POST | `/files/access-recovery/upload-doc-photo` | header: `IssueToken` (`String`)<br>part: `N`<br>[multipart] | `Unit` |
| POST | `/files/access-recovery/upload-self-photo` | header: `IssueToken` (`String`)<br>part: `N`<br>[multipart] | `Unit` |
| POST | `/files/access-recovery/upload-video` | header: `IssueToken` (`String`)<br>part: `N`<br>[multipart] | `CameraVideoUploadResponse` |

#### `AuthBiometryApi`

*Source:* `ru/ozon/id/nativeauth/biometry/data/api/AuthBiometryApi.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `composer-api.bx/_action/clearBiometryByDevice` | body: `ClearBiometryDeviceRequestDTO` | `Unit` |
| POST | `composer-api.bx/_action/saveAuthBiometrySettings` | body: `SaveAuthBiometrySettingsRequestDTO` | `Unit` |
| POST | `composer-api.bx/_action/setDevicePublicKey` | body: `PublicKeyRequestDTO` | `Unit` |

#### `CrossAppApi`

*Source:* `ru/ozon/id/nativeauth/crossApp/data/api/CrossAppApi.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `composer-api.bx/_action/initAutologinMobile` | query: `type` (`String`)<br>body: `InitAutologinRequestDto` | `InitAutologinResponseDto` |
| POST | *(dynamic URL)* | body: `ModalCrossAppRequestBodyDTO`<br>url: dynamic (`@Url`) | `ModalCrossAppResponseDTO` |
| POST | `composer-api.bx/_action/ozonIdModalCrossApp?type=sendChallenge` | body: `ModalCrossAppRequestBodyDTO` | `ModalCrossAppResponseDTO` |

#### `InstantLoginApi`

*Source:* `ru/ozon/id/nativeauth/instantAuth/data/api/InstantLoginApi.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `composer-api.bx/_action/instantLoginMobile` | body: `InstantLoginRequestBody` | `InstantLoginResponse` |
| POST | `composer-api.bx/_action/instantLoginDisable` | query-map: `Map<String, String>`<br>body: `InstantLoginDisableRequestBody` | `InstantLoginDisableResponse` |
| POST | `composer-api.bx/_action/{action}` | path: `action` (`String`)<br>query-map: `Map<String, String>`<br>body: `InstantLoginEnableRequestBody` | `CredentialDTO` |

#### `Sso2Api`

*Source:* `ru/ozon/id/nativeauth/sso2/Sso2Api.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | *(dynamic URL)* | url: dynamic (`@Url`) | `Unit` |
| POST | `composer-api.bx/_action/domainsAuthMobile` | body: `Sso2DomainsAuthMobileRequest` | `Sso2DomainsAuthMobileResponse` |
| POST | `composer-api.bx/_action/ssoMobileConfig` | - | `Sso2MobileConfigResponseDTO` |

#### `LogoutComposerApi`

*Source:* `ru/ozon/id/logout/data/api/LogoutComposerApi.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | *(dynamic URL)* | body: `Map<String, String>`<br>url: dynamic (`@Url`) | `ConfirmTrustedDeviceActionResponse` |
| POST | *(dynamic URL)* | query: `canConfirmTrusted` (`boolean`)<br>query: `skipTrusted` (`Boolean`)<br>body: `Map<String, String>`<br>url: dynamic (`@Url`)<br>hdr: `Cache-Control: no-cache` | `LogoutResponse` |

#### `CrossAppChallengeApi`

*Source:* `ru/ozon/id/nativeauth/crossApp/data/api/CrossAppChallengeApi.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | *(dynamic URL)* | body: `CrossAppChallengeRequestDto`<br>url: dynamic (`@Url`) | `CrossAppChallengeResponseDto` |

#### `FingerprintApi`

*Source:* `ru/ozon/id/antibot/challenge/mf/FingerprintApi.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | *(dynamic URL)* | body: `FingerprintRequestDTO`<br>url: dynamic (`@Url`) | `FingerprintResponseDTO` |

#### `GetUserApi`

*Source:* `ru/ozon/id/user/data/GetUserApi.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `composer-api.bx/_action/getUserV2` | body: `Map<String, Boolean>` | `OzonIdUser` |

#### `InitAuthApi`

*Source:* `ru/ozon/id/nativeauth/initAuth/InitAuthApi.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | *(dynamic URL)* | body: `InitAuthRequestBody`<br>url: dynamic (`@Url`) | `InitAuthResponse` |

#### `MtsApi`

*Source:* `ru/ozon/id/nativeauth/data/api/MtsApi.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | *(dynamic URL)* | url: dynamic (`@Url`) | `Unit` |

#### `PublicKeyBindMobileApi`

*Source:* `ru/ozon/id/nativeauth/crossApp/migration/data/api/PublicKeyBindMobileApi.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `composer-api.bx/_action/publicKeyBindMobile` | query: `type` (`String`)<br>body: `PublicKeyBindMobileRequestDto` | `PublicKeyBindMobileResponseDto` |

#### `SwitchUserApi`

*Source:* `ru/ozon/id/switchUser/data/SwitchUserApi.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `composer-api.bx/_action/switchUserMobile` | body: `SwitchUserBodyDTO` | `Object` |

#### `TrackingApi`

*Source:* `ru/ozon/id/nativeauth/tracking/TrackingApi.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | *(dynamic URL)* | url: dynamic (`@Url`) | `Unit` |

### 5.13 `ozon-network_release` (1 endpoint)

#### `RetrofitTestApi`

*Source:* `ru/ozon/network/internal/debugMenu/data/RetrofitTestApi.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | *(dynamic URL)* | url: dynamic (`@Url`) | `b` |

### 5.14 `push-sdk_release` (6 endpoints)

#### `PushStatusApiV2`

*Source:* `ru/ozon/push/sdk/internal/status/data/network/api/PushStatusApiV2.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `mobile-api.comms/v2/pushstatus` | body: `PushstatusRequestBodyV2` | `e0` |
| POST | `mobile-api.comms/v2/pushstatus` | body: `PushstatusRequestBodyV2` | `e0` |

#### `PushStatusApiV3`

*Source:* `ru/ozon/push/sdk/internal/status/data/network/api/PushStatusApiV3.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `mobile-api.comms/v3/pushstatus` | body: `PushstatusRequestBodyV3` | `e0` |
| POST | `mobile-api.comms/v3/pushstatus` | body: `PushstatusRequestBodyV3` | `e0` |

#### `NewTokenApi`

*Source:* `ru/ozon/push/sdk/internal/token/api/NewTokenApi.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `api/composer-api.bx/_action/actionV2TokenUpdate` | body: `TokenUpdateRequest` | `Unit` |

#### `OldTokenApi`

*Source:* `ru/ozon/push/sdk/internal/token/api/OldTokenApi.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `composer-api.bx/_action/actionV2TokenUpdate` | body: `TokenUpdateRequest` | `Unit` |

### 5.15 `record-audio` (2 endpoints)

#### `AudioRecordNetwork`

*Source:* `ru/ozon/fintech/features/recordaudio/network/AudioRecordNetwork.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `.` | - | `List<Object>` |
| POST | `file/audio/upload` | part: `N`<br>part: `Y`<br>[multipart] | `Unit` |

### 5.16 `tracker-sdk_release` (6 endpoints)

#### `NewTrackerApi`

*Source:* `ru/ozon/tracker/network/NewTrackerApi.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `p-api/tracker/dlte/multi` | body: `SendEventsRequest`<br>hdr: `accept: application/json`<br>hdr: `Content-Type: application/json` | `e0` |
| POST | `p-api/perf-metrics-collector/v2/events` | body: `SendPerfEventsTraceEntity` | `e0` |
| POST | `p-api/perf-metrics-collector/v3/bx/apps/send` | body: `SendPerfEventsTraceEntity` | `e0` |

#### `OldTrackerApi`

*Source:* `ru/ozon/tracker/network/OldTrackerApi.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `tracker.bx/multi` | body: `SendEventsRequest`<br>hdr: `accept: application/json`<br>hdr: `Content-Type: application/json` | `e0` |
| POST | `api/frontend-perf.bx/v2/events` | body: `SendPerfEventsTraceEntity` | `e0` |
| POST | `api/perf-metrics-collector.bx/v3/bx/apps/send` | body: `SendPerfEventsTraceEntity` | `e0` |

## 6. DTO schemas

Every request/response model reachable from the endpoints above (transitive closure over field types), resolved from the decompiled sources. `JSON` shows the Moshi `@Json(name = ...)` / Gson `@SerializedName` value when present, otherwise the field name. Enum constants are listed with their wire values. Nested types keep their `Outer$Inner` name.

### `a`

`ru/ozon/id/user/data/a.java` - enum (decompiled as a class)

| Field | JSON | Type |
|---|---|---|
| `Female` | `female` | `enum` |
| `Male` | `male` | `enum` |

### `A11yInfo`

`ru/ozon/uni/atoms/data/common/A11yInfo.java` - class

| Field | JSON | Type |
|---|---|---|
| `combinedLabel` | `combinedLabel` | `String` |
| `label` | `label` | `String` |
| `value` | `value` | `String` |

### `AccountData`

`ru/ozon/fintech/features/offline/data/model/main/AccountData.java` - class

| Field | JSON | Type |
|---|---|---|
| `balanceCents` | `balanceCents` | `int` |
| `updatedAtMs` | `updatedAtMs` | `long` |

### `AccountMergeDTO`

`ru/ozon/id/nativeauth/accountMerge/data/AccountMergeDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43413a` | `f43413a` | `String` |
| `b` | `b` | `String` |
| `f43414c` | `f43414c` | `UserInfoDTO` |
| `f43415d` | `f43415d` | `EntryDTO.SubmitButtonDTO` |
| `f43416e` | `f43416e` | `List` |
| `f43417f` | `f43417f` | `String` |
| `f43418g` | `f43418g` | `OtpDTO.AccountRecoveryButton` |

### `AtomActionDTO`

`ru/ozon/uni/atoms/data/AtomActionDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `behavior` | `behavior` | `Behavior` |
| `id` | `id` | `String` |
| `link` | `link` | `String` |
| `params` | `params` | `Map<String, String>` |
| `rawBehavior` | `rawBehavior` | `String` |

### `AtomActionDTO$Behavior`

`ru/ozon/uni/atoms/data/AtomActionDTO.java` - enum (decompiled as a class)

| Field | JSON | Type |
|---|---|---|
| `INVALID_ACTION` | `INVALID_ACTION` | `enum` |
| `CUSTOM` | `CUSTOM` | `enum` |
| `REDIRECT` | `REDIRECT` | `enum` |
| `NESTED_PAGE` | `NESTED_PAGE` | `enum` |
| `COMPOSER_NESTED_PAGE` | `COMPOSER_NESTED_PAGE` | `enum` |
| `DISMISS` | `DISMISS` | `enum` |
| `DISMISS_AND_SCROLL` | `DISMISS_AND_SCROLL` | `enum` |
| `DISMISS_REDIRECT` | `DISMISS_REDIRECT` | `enum` |
| `DISMISS_REFRESH` | `DISMISS_REFRESH` | `enum` |
| `SCROLL_TO_WIDGET` | `SCROLL_TO_WIDGET` | `enum` |
| `COMPOSER_ACTION` | `COMPOSER_ACTION` | `enum` |
| `BEHAVIOR_TYPE_ACTION_SHEET` | `BEHAVIOR_TYPE_ACTION_SHEET` | `enum` |
| `BEHAVIOR_TYPE_REFRESH` | `BEHAVIOR_TYPE_REFRESH` | `enum` |

### `AuthActionDTO$StatusDTO`

`ru/ozon/id/nativeauth/data/models/AuthActionDTO$StatusDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43571a` | `f43571a` | `String` |
| `b` | `b` | `Boolean` |
| `f43572c` | `f43572c` | `String` |
| `f43573d` | `f43573d` | `String` |
| `f43574e` | `f43574e` | `String` |

### `AuthCreateBiometricTokenRequestDto`

`ru/ozon/fintech/auth/network/dto/AuthCreateBiometricTokenRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `deviceId` | `deviceId` | `String` |
| `fingerprint` | `fingerprint` | `String` |
| `password` | `password` | `String` |
| `pincode` | `pincode` | `String` |

### `AuthCreateBiometricTokenResponseDto`

`ru/ozon/fintech/auth/network/dto/AuthCreateBiometricTokenResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `biometricToken` | `biometricToken` | `String` |

### `AuthLoginRequestDto`

`ru/ozon/fintech/auth/network/dto/AuthLoginRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `biometricToken` | `biometricToken` | `String` |
| `password` | `password` | `String` |
| `pincode` | `pincode` | `String` |

### `AuthLoginResponseDto`

`ru/ozon/fintech/auth/network/dto/AuthLoginResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `challengeID` | `challengeID` | `String` |
| `signToken` | `signToken` | `String` |

### `AuthPinpad`

`ru/ozon/fintech/settings/models/AuthPinpad.java` - class (with enum constants)

| Field | JSON | Type |
|---|---|---|
| `data` | `data` | `Data` |
| `logoHidden` | `logoHidden` | `boolean` |
| `redirectTo` | `redirectTo` | `String` |
| `redirectToDeep` | `redirectToDeep` | `String` |
| `showPinpad` | `showPinpad` | `boolean` |
| `timestamp` | `timestamp` | `Long` |
| `NO` | `NO` | `enum` |

### `AuthPinpad$Data`

`ru/ozon/fintech/settings/models/AuthPinpad.java` - class

| Field | JSON | Type |
|---|---|---|
| `isAuthorized` | `isAuthorized` | `boolean` |
| `links` | `links` | `Links` |
| `title` | `title` | `String` |
| `type` | `type` | `String` |

### `AuthPinpad$Links`

`ru/ozon/fintech/settings/models/AuthPinpad.java` - class

| Field | JSON | Type |
|---|---|---|
| `challenge` | `challenge` | `String` |
| `dontRememberPass` | `dontRememberPass` | `String` |
| `recovery` | `recovery` | `String` |
| `root` | `root` | `String` |

### `AuthPinpadRequestDto`

`ru/ozon/fintech/settings/models/AuthPinpadRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `redirectTo` | `redirectTo` | `String` |

### `AuthThrottleStatusResponseDto`

`ru/ozon/fintech/auth/network/dto/AuthThrottleStatusResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `lockedUntil` | `lockedUntil` | `String` |
| `loginMistakeLimit` | `loginMistakeLimit` | `Integer` |

### `AuthTokenDTO`

`ru/ozon/id/nativeauth/data/models/AuthTokenDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43578a` | `f43578a` | `String` |
| `b` | `b` | `String` |
| `f43579c` | `f43579c` | `int` |
| `f43580d` | `f43580d` | `String` |
| `f43581e` | `f43581e` | `String` |

### `b`

`gw/b.java` - class

| Field | JSON | Type |
|---|---|---|
| `f32422a` | `f32422a` | `Object` |

### `BankInfo`

`ru/ozon/fintech/features/offline/data/model/transfer/BankInfo.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `isRanked` | `isRanked` | `Boolean` |
| `logoUrl` | `logoUrl` | `String` |
| `name` | `name` | `String` |
| `rusName` | `rusName` | `String` |

### `BiometryEntryActionDTO`

`ru/ozon/id/nativeauth/biometry/data/dto/BiometryEntryActionDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43429a` | `f43429a` | `AuthActionDTO$StatusDTO` |
| `b` | `b` | `DataDTO` |
| `f43430c` | `f43430c` | `ErrorDTO` |

### `BiometryEntryActionDTO$DataDTO`

`ru/ozon/id/nativeauth/biometry/data/dto/BiometryEntryActionDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43431a` | `f43431a` | `AuthTokenDTO` |
| `b` | `b` | `Biometry` |
| `f43432c` | `f43432c` | `Boolean` |

### `BiometryEntryActionDTO$DataDTO$Biometry`

`ru/ozon/id/nativeauth/biometry/data/dto/BiometryEntryActionDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43433a` | `f43433a` | `boolean` |

### `BiometryEntryActionDTO$ErrorDTO`

`ru/ozon/id/nativeauth/biometry/data/dto/BiometryEntryActionDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43434a` | `f43434a` | `b` |
| `b` | `b` | `String` |

### `BonusDto`

`ru/ozon/fintech/features/operations/network/BonusDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `f42884a` | `f42884a` | `String` |
| `b` | `b` | `EnumC3994a` |

### `ButtonV3DTO`

`ru/ozon/uni/atoms/data/controls/button/ButtonV3DTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `a11yInfo` | `a11yInfo` | `A11yInfo` |
| `backgroundColor` | `backgroundColor` | `String` |
| `common` | `common` | `CommonControlSettings` |
| `dataBackgroundColor` | `dataBackgroundColor` | `String` |
| `dataText` | `dataText` | `String` |
| `dataTextColor` | `dataTextColor` | `String` |
| `hoverColor` | `hoverColor` | `String` |
| `icon` | `icon` | `String` |
| `iconColor` | `iconColor` | `String` |
| `isDisabled` | `isDisabled` | `Boolean` |
| `isHoverDisabled` | `isHoverDisabled` | `Boolean` |
| `round` | `round` | `Rounds` |
| `size` | `size` | `Sizes` |
| `styleType` | `styleType` | `StyleTypes` |
| `subtitle` | `subtitle` | `String` |
| `subtitleColor` | `subtitleColor` | `String` |
| `title` | `title` | `String` |
| `titleColor` | `titleColor` | `String` |

### `ButtonV3DTO$Sizes`

`ru/ozon/uni/atoms/data/controls/button/ButtonV3DTO.java` - class (with enum constants)

| Field | JSON | Type |
|---|---|---|
| `cornerRadius` | `cornerRadius` | `int` |
| `dataCornerRadius` | `dataCornerRadius` | `int` |
| `dataHorizontalPadding` | `dataHorizontalPadding` | `int` |
| `dataMargin` | `dataMargin` | `int` |
| `dataVerticalPadding` | `dataVerticalPadding` | `int` |
| `height` | `height` | `int` |
| `horizontalMargin` | `horizontalMargin` | `int` |
| `SIZE_400` | `SIZE_400` | `enum` |
| `SIZE_500` | `SIZE_500` | `enum` |
| `SIZE_600` | `SIZE_600` | `enum` |
| `SIZE_700` | `SIZE_700` | `enum` |

### `ButtonV3DTO$StyleTypes`

`ru/ozon/uni/atoms/data/controls/button/ButtonV3DTO.java` - enum (decompiled as a class)

| Field | JSON | Type |
|---|---|---|
| `ACTION_PRIMARY` | `ACTION_PRIMARY` | `enum` |
| `ACTION_SECONDARY` | `ACTION_SECONDARY` | `enum` |
| `ACCENT_PRIMARY` | `ACCENT_PRIMARY` | `enum` |
| `ACCENT_SECONDARY` | `ACCENT_SECONDARY` | `enum` |
| `NEGATIVE` | `NEGATIVE` | `enum` |
| `NEUTRAL_SECONDARY` | `NEUTRAL_SECONDARY` | `enum` |
| `CUSTOM` | `CUSTOM` | `enum` |

### `C2bReceiptContainer`

`ru/ozon/fintech/features/operations/network/C2bReceiptContainer.java` - class

| Field | JSON | Type |
|---|---|---|
| `f42888a` | `f42888a` | `C2bReceiptInfoDto` |

### `C2bReceiptInfoDto`

`ru/ozon/fintech/features/operations/network/C2bReceiptInfoDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `f42890a` | `f42890a` | `String` |
| `b` | `b` | `String` |
| `f42891c` | `f42891c` | `String` |
| `f42892d` | `f42892d` | `String` |
| `f42893e` | `f42893e` | `String` |
| `f42894f` | `f42894f` | `String` |
| `f42895g` | `f42895g` | `String` |
| `f42896h` | `f42896h` | `EnumC3995b` |
| `f42897i` | `f42897i` | `String` |

### `CameraVideoUploadResponse`

`ru/ozon/fintech/features/camera/network/models/CameraVideoUploadResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `fileKey` | `FileKey` | `String` |

### `CbottomData`

`ru/ozon/fintech/features/offline/data/model/cbottom/CbottomData.java` - class

| Field | JSON | Type |
|---|---|---|
| `cBottomSheets` | `cBottomSheets` | `List<CbottomSheet>` |

### `CbottomSheet`

`ru/ozon/fintech/features/offline/data/model/cbottom/CbottomSheet.java` - class

| Field | JSON | Type |
|---|---|---|
| `layout` | `layout` | `String` |
| `type` | `type` | `String` |

### `CheckUpdateResponseDTO`

`ru/ozon/android/inAppUpdate/internal/network/CheckUpdateResponseDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f41687a` | `f41687a` | `String` |
| `b` | `b` | `String` |
| `f41688c` | `f41688c` | `boolean` |

### `ClearBiometryDeviceRequestDTO`

`ru/ozon/id/nativeauth/biometry/data/dto/ClearBiometryDeviceRequestDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43444a` | `f43444a` | `String` |

### `ClientData`

`ru/ozon/fintech/features/offline/data/model/main/ClientData.java` - class

| Field | JSON | Type |
|---|---|---|
| `avatarUrl` | `avatarUrl` | `String` |
| `isPriviliged` | `isPriviliged` | `boolean` |
| `name` | `name` | `String` |

### `ClientPhone`

`ru/ozon/fintech/features/offline/data/model/transfer/ClientPhone.java` - class

| Field | JSON | Type |
|---|---|---|
| `formatted` | `formatted` | `String` |
| `plain` | `plain` | `String` |

### `Commissions`

`ru/ozon/fintech/features/offline/data/model/transfer/Commissions.java` - class

| Field | JSON | Type |
|---|---|---|
| `receiverCommonAmountCents` | `receiverCommonAmountCents` | `int` |
| `receiverPriviligedAmountCents` | `receiverPriviligedAmountCents` | `int` |
| `senderCommonAmountCents` | `senderCommonAmountCents` | `int` |
| `senderPriviligedAmountCents` | `senderPriviligedAmountCents` | `int` |

### `CommonAtomIconDTO`

`ru/ozon/uni/atoms/data/common/CommonAtomIconDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `icon` | `icon` | `String` |
| `tintColor` | `tintColor` | `String` |

### `CommonControlSettings`

`ru/ozon/uni/atoms/data/controls/CommonControlSettings.java` - class

| Field | JSON | Type |
|---|---|---|
| `action` | `action` | `AtomActionDTO` |
| `testInfo` | `testInfo` | `TestInfo` |
| `trackingInfo` | `trackingInfo` | `Map<String, TokenizedTrackingInfo>` |

### `ConfigsRequest`

`ru/ozon/app/android/abtool/data/network/ConfigsRequest.java` - class

| Field | JSON | Type |
|---|---|---|
| `f41767a` | `f41767a` | `String` |
| `b` | `b` | `List` |
| `f41768c` | `f41768c` | `boolean` |
| `f41769d` | `f41769d` | `Map` |

### `ConfigsResponse`

`ru/ozon/app/android/abtool/data/network/ConfigsResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `f41773a` | `f41773a` | `List` |
| `b` | `b` | `List` |

### `ConfirmTrustedDeviceActionResponse`

`ru/ozon/id/logout/data/api/ConfirmTrustedDeviceActionResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43388a` | `f43388a` | `AuthTokenDTO` |

### `ConfirmTrustedDeviceDTO`

`ru/ozon/id/logout/data/ConfirmTrustedDeviceDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43376a` | `f43376a` | `String` |
| `b` | `b` | `String` |
| `f43377c` | `f43377c` | `Button` |
| `f43378d` | `f43378d` | `Button` |

### `ConfirmTrustedDeviceDTO$Button`

`ru/ozon/id/logout/data/ConfirmTrustedDeviceDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43379a` | `f43379a` | `String` |
| `b` | `b` | `Action` |

### `ConfirmTrustedDeviceDTO$Button$Action`

`ru/ozon/id/logout/data/ConfirmTrustedDeviceDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43380a` | `f43380a` | `String` |

### `ConnectionType`

`ru/ozon/android/networkinfo/models/ConnectionType.java` - enum (decompiled as a class)

| Field | JSON | Type |
|---|---|---|
| `CONNECTION_TYPE_UNKNOWN` | `CONNECTION_TYPE_UNKNOWN` | `enum` |
| `CELLULAR_SLOW_2G` | `CELLULAR_SLOW_2G` | `enum` |
| `CELLULAR_2G` | `CELLULAR_2G` | `enum` |
| `CELLULAR_3G` | `CELLULAR_3G` | `enum` |
| `CELLULAR_4G` | `CELLULAR_4G` | `enum` |
| `WIFI` | `WIFI` | `enum` |
| `NO_INTERNET` | `NO_INTERNET` | `enum` |

### `CredentialDTO`

`ru/ozon/id/nativeauth/instantAuth/data/CredentialDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43926a` | `f43926a` | `String` |
| `b` | `b` | `String` |

### `CrossAppChallengeInfoDto`

`ru/ozon/id/nativeauth/crossApp/dto/CrossAppChallengeInfoDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43478a` | `f43478a` | `String` |
| `b` | `b` | `String` |
| `f43479c` | `f43479c` | `String` |

### `CrossAppChallengeNotificationDto`

`ru/ozon/id/nativeauth/crossApp/dto/CrossAppChallengeNotificationDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43481a` | `f43481a` | `String` |
| `b` | `b` | `String` |
| `f43482c` | `f43482c` | `Integer` |
| `f43483d` | `f43483d` | `Integer` |
| `f43484e` | `f43484e` | `LeftContentDto` |
| `f43485f` | `f43485f` | `RightContentDto` |
| `f43486g` | `f43486g` | `Integer` |
| `f43487h` | `f43487h` | `String` |
| `f43488i` | `f43488i` | `CommonControlSettings` |
| `f43489j` | `f43489j` | `NotificationDTO.Preset` |

### `CrossAppChallengeNotificationDto$LeftContentAtomDto`

`ru/ozon/id/nativeauth/crossApp/dto/CrossAppChallengeNotificationDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43490a` | `f43490a` | `String` |
| `b` | `b` | `IconDTO` |

### `CrossAppChallengeNotificationDto$LeftContentDto`

`ru/ozon/id/nativeauth/crossApp/dto/CrossAppChallengeNotificationDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43491a` | `f43491a` | `LeftContentAtomDto` |
| `b` | `b` | `NotificationDTO.Alignment` |

### `CrossAppChallengeNotificationDto$RightContentDto`

`ru/ozon/id/nativeauth/crossApp/dto/CrossAppChallengeNotificationDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43492a` | `f43492a` | `NotificationDTO.RightContent.ButtonType` |
| `b` | `b` | `ButtonV3DTO` |
| `f43493c` | `f43493c` | `IconButtonV3DTO` |
| `f43494d` | `f43494d` | `NotificationDTO.Alignment` |

### `CrossAppChallengeRequestDto`

`ru/ozon/id/nativeauth/crossApp/dto/CrossAppChallengeRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43513a` | `f43513a` | `CrossAppChallengeInfoDto` |
| `b` | `b` | `String` |

### `CrossAppChallengeResponseDto`

`ru/ozon/id/nativeauth/crossApp/dto/CrossAppChallengeResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43516a` | `f43516a` | `CrossAppChallengeStatusDto` |
| `b` | `b` | `CrossAppChallengeNotificationDto` |

### `CrossAppChallengeStatusDto`

`ru/ozon/id/nativeauth/crossApp/dto/CrossAppChallengeStatusDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43519a` | `f43519a` | `boolean` |
| `b` | `b` | `String` |

### `CrossAppSelectedKeyDto`

`ru/ozon/id/nativeauth/crossApp/dto/CrossAppSelectedKeyDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43522a` | `f43522a` | `String` |
| `b` | `b` | `String` |
| `f43523c` | `f43523c` | `String` |

### `DeeplinkOtpFlowDTO`

`ru/ozon/id/nativeauth/data/models/DeeplinkOtpFlowDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43586a` | `f43586a` | `String` |

### `DeviceInfo`

`ru/ozon/fintech/features/metrix/data/DeviceInfo.java` - class

| Field | JSON | Type |
|---|---|---|
| `battery` | `battery` | `int` |
| `cpu` | `cpu` | `int` |
| `deviceModel` | `deviceModel` | `String` |
| `prefetched` | `prefetched` | `boolean` |
| `ram` | `ram` | `int` |

### `DisclaimerDTO`

`ru/ozon/id/common/disclaimer/DisclaimerDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43357a` | `f43357a` | `DisclaimerBodyDTO` |
| `b` | `b` | `Icon` |
| `f43358c` | `f43358c` | `String` |
| `f43359d` | `f43359d` | `List` |

### `DisclaimerDTO$DisclaimerBodyDTO`

`ru/ozon/id/common/disclaimer/DisclaimerDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43360a` | `f43360a` | `OzonSpannableString` |

### `EnableFastEntryRequestDto`

`ru/ozon/fintech/auth/network/dto/EnableFastEntryRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `biometricToken` | `biometricToken` | `String` |

### `EnableFastEntryResponseDto`

`ru/ozon/fintech/auth/network/dto/EnableFastEntryResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `success` | `success` | `boolean` |

### `EntryDTO`

`ru/ozon/id/nativeauth/data/models/EntryDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43588a` | `f43588a` | `String` |
| `b` | `b` | `OzonSpannableString` |
| `f43589c` | `f43589c` | `List` |
| `f43590d` | `f43590d` | `SubmitButtonDTO` |
| `f43591e` | `f43591e` | `List` |
| `f43592f` | `f43592f` | `SocialLoginDTO` |
| `f43593g` | `f43593g` | `AlertEntry` |
| `f43594h` | `f43594h` | `DisclaimerDTO` |
| `f43595i` | `f43595i` | `TermsOfUse` |
| `f43596j` | `f43596j` | `TranslationLexemes` |
| `f43597k` | `f43597k` | `FeatureFlags` |

### `EntryDTO$AlertEntry`

`ru/ozon/id/nativeauth/data/models/EntryDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43598a` | `f43598a` | `Biometry` |

### `EntryDTO$Biometry`

`ru/ozon/id/nativeauth/data/models/EntryDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43599a` | `f43599a` | `String` |
| `b` | `b` | `String` |
| `f43600c` | `f43600c` | `String` |

### `EntryDTO$EntryButtonDTO`

`ru/ozon/id/nativeauth/data/models/EntryDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43601f` | `f43601f` | `String` |
| `f43602g` | `f43602g` | `String` |
| `f43603h` | `f43603h` | `EnumC3574d` |
| `f43604i` | `f43604i` | `String` |
| `f43605j` | `f43605j` | `String` |
| `f43606k` | `f43606k` | `Map` |

### `EntryDTO$FeatureFlags`

`ru/ozon/id/nativeauth/data/models/EntryDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43607a` | `f43607a` | `Boolean` |
| `b` | `b` | `String` |
| `f43608c` | `f43608c` | `Boolean` |
| `f43609d` | `f43609d` | `Boolean` |
| `f43610e` | `f43610e` | `Boolean` |

### `EntryDTO$SocialButtonDTO`

`ru/ozon/id/nativeauth/data/models/EntryDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43621a` | `f43621a` | `EnumC3575e` |
| `b` | `b` | `String` |
| `f43622c` | `f43622c` | `String` |
| `f43623d` | `f43623d` | `String` |

### `EntryDTO$SocialLoginDTO`

`ru/ozon/id/nativeauth/data/models/EntryDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43624a` | `f43624a` | `String` |
| `b` | `b` | `List` |

### `EntryDTO$SubmitButtonDTO`

`ru/ozon/id/nativeauth/data/models/EntryDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43625a` | `f43625a` | `String` |
| `b` | `b` | `String` |
| `f43626c` | `f43626c` | `Map` |

### `EntryDTO$TermsOfUse`

`ru/ozon/id/nativeauth/data/models/EntryDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43627a` | `f43627a` | `OzonSpannableString` |

### `EntryDTO$TranslationLexemes`

`ru/ozon/id/nativeauth/data/models/EntryDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43628a` | `f43628a` | `ValidationLexemes` |

### `EntryDTO$TranslationLexemes$ValidationLexemes`

`ru/ozon/id/nativeauth/data/models/EntryDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43629a` | `f43629a` | `IsInvalid` |

### `EntryDTO$TranslationLexemes$ValidationLexemes$IsInvalid`

`ru/ozon/id/nativeauth/data/models/EntryDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43630a` | `f43630a` | `String` |
| `b` | `b` | `String` |

### `EnumC3574d`

`iu/EnumC3574d.java` - enum (decompiled as a class)

| Field | JSON | Type |
|---|---|---|
| `ACTION` | `action` | `enum` |
| `DEEPLINK` | `DEEPLINK` | `enum` |
| `RELOAD` | `reload` | `enum` |

### `EnumC3575e`

`iu/EnumC3575e.java` - enum (decompiled as a class)

| Field | JSON | Type |
|---|---|---|
| `VKID` | `vkId` | `enum` |
| `VKID_ONE_TAP` | `vkIdOneTap` | `enum` |

### `EnumC3994a`

`mo/EnumC3994a.java` - enum (decompiled as a class)

| Field | JSON | Type |
|---|---|---|
| `PREMIUM` | `PREMIUM` | `enum` |
| `CASHBACK` | `CASHBACK` | `enum` |
| `FAVORITE_CATEGORY_CASHBACK` | `FAVORITE_CATEGORY_CASHBACK` | `enum` |
| `HOLD_CASHBACK` | `HOLD_CASHBACK` | `enum` |
| `OZON_DISCOUNT` | `OZON_DISCOUNT` | `enum` |

### `EnumC3995b`

`mo/EnumC3995b.java` - enum (decompiled as a class)

| Field | JSON | Type |
|---|---|---|
| `FAIL` | `FAIL` | `enum` |
| `SUCCESS` | `SUCCESS` | `enum` |

### `EnumC3996c`

`mo/EnumC3996c.java` - enum (decompiled as a class)

| Field | JSON | Type |
|---|---|---|
| `AUTHORIZATION` | `AUTHORIZATION` | `enum` |
| `BALZAC_INCOMING` | `BALZAC_INCOMING` | `enum` |
| `BALZAC_INTERNAL` | `BALZAC_INTERNAL` | `enum` |
| `BALZAC_OUTGOING` | `BALZAC_OUTGOING` | `enum` |
| `C2A_INCOMING` | `C2A_INCOMING` | `enum` |
| `C2B_PARTNER_INCOMING` | `C2B_PARTNER_INCOMING` | `enum` |
| `CANCEL_AUTHORIZATION` | `CANCEL_AUTHORIZATION` | `enum` |
| `HUGO_INCOMING` | `HUGO_INCOMING` | `enum` |
| `HUGO_INTERNAL` | `HUGO_INTERNAL` | `enum` |
| `HUGO_OUTGOING` | `HUGO_OUTGOING` | `enum` |
| `INCOMING_PAYMENT` | `INCOMING_PAYMENT` | `enum` |
| `LOYALTY_CASHBACK` | `LOYALTY_CASHBACK` | `enum` |
| `MIGRATE_CLIENT_BALANCE` | `MIGRATE_CLIENT_BALANCE` | `enum` |
| `OVERVALUATION_ADJUSTMENT` | `OVERVALUATION_ADJUSTMENT` | `enum` |
| `OZON_CLEARING` | `OZON_CLEARING` | `enum` |
| `OZON_HOLD` | `OZON_HOLD` | `enum` |
| `OZON_HOLD_DROP` | `OZON_HOLD_DROP` | `enum` |
| `OZON_REFUND` | `OZON_REFUND` | `enum` |
| `REVALUATION_ADJUSTMENT` | `REVALUATION_ADJUSTMENT` | `enum` |
| `SBP_INCOMING` | `SBP_INCOMING` | `enum` |
| `SBP_OUTGOING` | `SBP_OUTGOING` | `enum` |
| `SBP_OUTGOING_CONFIRM` | `SBP_OUTGOING_CONFIRM` | `enum` |
| `SBP_OUTGOING_REFUND` | `SBP_OUTGOING_REFUND` | `enum` |
| `TRANSFER` | `TRANSFER` | `enum` |
| `TRANSFER_INCOMING` | `TRANSFER_INCOMING` | `enum` |
| `TRANSFER_OUTGOING` | `TRANSFER_OUTGOING` | `enum` |
| `UNKNOWN` | `UNKNOWN` | `enum` |

### `EnumC3997d`

`mo/EnumC3997d.java` - enum (decompiled as a class)

| Field | JSON | Type |
|---|---|---|
| `OPERATION_AUTHORIZATION` | `OPERATION_AUTHORIZATION` | `enum` |
| `OPERATION_BALZAC` | `OPERATION_BALZAC` | `enum` |
| `OPERATION_C2A` | `OPERATION_C2A` | `enum` |
| `OPERATION_C2B_PARTNER` | `OPERATION_C2B_PARTNER` | `enum` |
| `OPERATION_CANCEL_AUTHORIZATION` | `OPERATION_CANCEL_AUTHORIZATION` | `enum` |
| `OPERATION_LOYALTY_CASHBACK` | `OPERATION_LOYALTY_CASHBACK` | `enum` |
| `OPERATION_MIGRATE_CLIENT_BALANCE` | `OPERATION_MIGRATE_CLIENT_BALANCE` | `enum` |
| `OPERATION_OVERLIMIT_REPAYMENT` | `OPERATION_OVERLIMIT_REPAYMENT` | `enum` |
| `OPERATION_OZON` | `OPERATION_OZON` | `enum` |
| `OPERATION_OZON_MKK_LOAN` | `OPERATION_OZON_MKK_LOAN` | `enum` |
| `OPERATION_OZON_MKK_PURCHASE` | `OPERATION_OZON_MKK_PURCHASE` | `enum` |
| `OPERATION_OZON_MKK_REFUND` | `OPERATION_OZON_MKK_REFUND` | `enum` |
| `OPERATION_OZON_MKK_REPLENISHMENT` | `OPERATION_OZON_MKK_REPLENISHMENT` | `enum` |
| `OPERATION_SBP` | `OPERATION_SBP` | `enum` |
| `OPERATION_SBP_INCOMING` | `OPERATION_SBP_INCOMING` | `enum` |
| `OPERATION_SBP_OUTGOING` | `OPERATION_SBP_OUTGOING` | `enum` |
| `OPERATION_SMS_COMMISSION` | `OPERATION_SMS_COMMISSION` | `enum` |
| `OPERATION_TRANSFER` | `OPERATION_TRANSFER` | `enum` |
| `OPERATION_UNKNOWN` | `OPERATION_UNKNOWN` | `enum` |

### `EnumC3998e`

`mo/EnumC3998e.java` - enum (decompiled as a class)

| Field | JSON | Type |
|---|---|---|
| `INCOMING` | `incoming` | `enum` |
| `OUTGOING` | `outgoing` | `enum` |

### `EnumC3999f`

`mo/EnumC3999f.java` - enum (decompiled as a class)

| Field | JSON | Type |
|---|---|---|
| `ERROR` | `error` | `enum` |
| `PENDING` | `pending` | `enum` |
| `SUCCESS` | `SUCCESS` | `enum` |

### `EnumC4000g`

`mo/EnumC4000g.java` - enum (decompiled as a class)

| Field | JSON | Type |
|---|---|---|
| `ACWP` | `ACWP` | `enum` |
| `RCVD` | `RCVD` | `enum` |
| `RJCT` | `RJCT` | `enum` |
| `UNKNOWN_STATUS` | `UNKNOWN_STATUS` | `enum` |

### `EnumC4660w`

`ru/ozon/id/nativeauth/data/models/EnumC4660w.java` - enum (decompiled as a class)

| Field | JSON | Type |
|---|---|---|
| `RESTRICTION` | `restriction` | `enum` |
| `VALIDATION` | `validation` | `enum` |

### `EtalonData`

`ru/ozon/fintech/features/metrix/data/EtalonData.java` - class

| Field | JSON | Type |
|---|---|---|
| `etalonCdn` | `etalon_128k_cdn` | `int` |
| `etalonFront` | `etalon_128k_front` | `int` |

### `Event`

`ru/ozon/fintech/features/metrix/data/Event.java` - class

| Field | JSON | Type |
|---|---|---|
| `deliveryType` | `delivery_type` | `String` |
| `deviceTime` | `device_time` | `String` |
| `duration` | `duration` | `long` |
| `entryType` | `entryType` | `String` |
| `eventName` | `event_name` | `String` |
| `fetchStart` | `fetch_start` | `long` |
| `geopoint` | `geopoint` | `Geopoint` |
| `network` | `network` | `String` |
| `responseStatus` | `response_status` | `int` |
| `timingType` | `timing_type` | `String` |
| `url` | `url` | `String` |

### `FastEntryActionDTO`

`ru/ozon/id/nativeauth/data/models/FastEntryActionDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43668a` | `f43668a` | `AuthActionDTO$StatusDTO` |
| `b` | `b` | `FastEntryDataDTO` |
| `f43669c` | `f43669c` | `ErrorDTO` |
| `f43670d` | `f43670d` | `EntryNotification` |
| `f43671e` | `f43671e` | `SharedStoreKeysInfo` |

### `FastEntryActionDTO$EntryNotification`

`ru/ozon/id/nativeauth/data/models/FastEntryActionDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43672a` | `f43672a` | `String` |

### `FastEntryActionDTO$ErrorDTO`

`ru/ozon/id/nativeauth/data/models/FastEntryActionDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43673a` | `f43673a` | `EnumC4660w` |
| `b` | `b` | `List` |
| `f43674c` | `f43674c` | `String` |
| `f43675d` | `f43675d` | `String` |

### `FastEntryActionDTO$FastEntryDataDTO`

`ru/ozon/id/nativeauth/data/models/FastEntryActionDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43677a` | `f43677a` | `AuthTokenDTO` |
| `b` | `b` | `FastEntryAuthMethodDTO` |
| `f43678c` | `f43678c` | `MobileId` |
| `f43679d` | `f43679d` | `AuthCurtain` |
| `f43680e` | `f43680e` | `AuthCurtain` |
| `f43681f` | `f43681f` | `FastEntryBiometryDTO` |
| `f43682g` | `f43682g` | `OtpDTO.AgreementSheet` |

### `FastEntryActionDTO$FastEntryDataDTO$AuthCurtain`

`ru/ozon/id/nativeauth/data/models/FastEntryActionDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43683a` | `f43683a` | `String` |
| `b` | `b` | `OzonSpannableString` |
| `f43684c` | `f43684c` | `OzonSpannableString` |
| `f43685d` | `f43685d` | `Button` |

### `FastEntryActionDTO$FastEntryDataDTO$AuthCurtain$Button`

`ru/ozon/id/nativeauth/data/models/FastEntryActionDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43686a` | `f43686a` | `String` |

### `FastEntryActionDTO$FastEntryDataDTO$FastEntryAuthMethodDTO`

`ru/ozon/id/nativeauth/data/models/FastEntryActionDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43687a` | `f43687a` | `C` |
| `b` | `b` | `FastEntryBiometryDTO` |
| `f43688c` | `f43688c` | `String` |

### `FastEntryActionDTO$FastEntryDataDTO$FastEntryBiometryDTO`

`ru/ozon/id/nativeauth/data/models/FastEntryActionDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43689a` | `f43689a` | `PermissionDTO` |
| `b` | `b` | `String` |

### `FastEntryActionDTO$FastEntryDataDTO$FastEntryBiometryDTO$PermissionDTO`

`ru/ozon/id/nativeauth/data/models/FastEntryActionDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43690a` | `f43690a` | `String` |
| `b` | `b` | `String` |

### `FastEntryActionDTO$FastEntryDataDTO$MobileId`

`ru/ozon/id/nativeauth/data/models/FastEntryActionDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43691a` | `f43691a` | `String` |
| `b` | `b` | `String` |
| `f43692c` | `f43692c` | `long` |
| `f43693d` | `f43693d` | `String` |

### `FastEntryActionDTO$SharedStoreKeysInfo`

`ru/ozon/id/nativeauth/data/models/FastEntryActionDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43694a` | `f43694a` | `CrossAppSelectedKeyDto` |
| `b` | `b` | `List` |

### `FeatureFlag`

`ru/ozon/fintech/settings/models/FeatureFlag.java` - class

| Field | JSON | Type |
|---|---|---|
| `featureFlagValue` | `value` | `String` |
| `featureName` | `name` | `String` |

### `FeatureFlagsRequest`

`ru/ozon/fintech/settings/models/FeatureFlagsRequest.java` - class

| Field | JSON | Type |
|---|---|---|
| `filterRequest` | `filter` | `FilterRequest` |
| `page` | `page` | `int` |
| `perPage` | `perPage` | `int` |

### `FilterRequest`

`ru/ozon/fintech/settings/models/FilterRequest.java` - class

| Field | JSON | Type |
|---|---|---|
| `applicationName` | `applicationName` | `String` |
| `applicationVersion` | `applicationVersion` | `long` |
| `featureNameLike` | `featureNameLike` | `String` |
| `featureServiceEq` | `featureServiceEq` | `String` |
| `platformName` | `platform` | `String` |
| `platformVersion` | `platformVersion` | `int` |

### `FingerprintRequestDTO`

`ru/ozon/id/antibot/FingerprintRequestDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43347a` | `f43347a` | `String` |
| `b` | `b` | `String` |
| `f43348c` | `f43348c` | `Integer` |

### `FingerprintResponseDTO`

`ru/ozon/id/antibot/FingerprintResponseDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43352a` | `f43352a` | `Boolean` |

### `Geopoint`

`ru/ozon/fintech/features/metrix/data/Geopoint.java` - class

| Field | JSON | Type |
|---|---|---|
| `lat` | `lat` | `Double` |
| `lon` | `lon` | `Double` |

### `GetEntryRequestBody`

`ru/ozon/id/nativeauth/data/api/GetEntryRequestBody.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43565a` | `f43565a` | `String` |
| `b` | `b` | `boolean` |

### `GetPushBodyResponse`

`ru/ozon/fintech/notifications/models/GetPushBodyResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `text` | `text` | `String` |

### `Icon`

`ru/ozon/uni/atoms/data/button/Icon.java` - class

| Field | JSON | Type |
|---|---|---|
| `image` | `image` | `String` |
| `tintColor` | `tintColor` | `String` |

### `IconButtonV3DTO`

`ru/ozon/uni/atoms/data/controls/button/IconButtonV3DTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `backgroundColor` | `backgroundColor` | `String` |
| `buttonShape` | `buttonShape` | `IconButtonShape` |
| `buttonStyle` | `buttonStyle` | `ButtonStyle` |
| `common` | `common` | `CommonControlSettings` |
| `hasStroke` | `hasStroke` | `Boolean` |
| `hoverColor` | `hoverColor` | `String` |
| `icon` | `icon` | `String` |
| `iconColor` | `iconColor` | `String` |
| `isDisabled` | `isDisabled` | `Boolean` |
| `isHoverDisabled` | `isHoverDisabled` | `Boolean` |
| `size` | `size` | `Sizes` |
| `strokeColor` | `strokeColor` | `String` |
| `strokeWidth` | `strokeWidth` | `Integer` |
| `styleType` | `styleType` | `ButtonV3DTO.StyleTypes` |

### `IconButtonV3DTO$ButtonStyle`

`ru/ozon/uni/atoms/data/controls/button/IconButtonV3DTO.java` - enum (decompiled as a class)

| Field | JSON | Type |
|---|---|---|
| `ACTION_PRIMARY` | `ACTION_PRIMARY` | `enum` |
| `ACTION_SECONDARY` | `ACTION_SECONDARY` | `enum` |
| `ACCENT_PRIMARY` | `ACCENT_PRIMARY` | `enum` |
| `ACCENT_SECONDARY` | `ACCENT_SECONDARY` | `enum` |
| `NEUTRAL_SECONDARY` | `NEUTRAL_SECONDARY` | `enum` |
| `NEUTRAL_TRANSPARENT` | `NEUTRAL_TRANSPARENT` | `enum` |
| `NEGATIVE` | `NEGATIVE` | `enum` |
| `CUSTOM` | `CUSTOM` | `enum` |

### `IconButtonV3DTO$IconButtonShape`

`ru/ozon/uni/atoms/data/controls/button/IconButtonV3DTO.java` - enum (decompiled as a class)

| Field | JSON | Type |
|---|---|---|
| `SHAPE_CIRCLE` | `SHAPE_CIRCLE` | `enum` |
| `SHAPE_SQUARE` | `SHAPE_SQUARE` | `enum` |
| `SHAPE_SQUARE_FORCE` | `SHAPE_SQUARE_FORCE` | `enum` |

### `IconButtonV3DTO$Sizes`

`ru/ozon/uni/atoms/data/controls/button/IconButtonV3DTO.java` - class (with enum constants)

| Field | JSON | Type |
|---|---|---|
| `cornerRadius` | `cornerRadius` | `int` |
| `size` | `size` | `int` |
| `SIZE_300` | `SIZE_300` | `enum` |
| `SIZE_400` | `SIZE_400` | `enum` |
| `SIZE_450` | `SIZE_450` | `enum` |
| `SIZE_500` | `SIZE_500` | `enum` |
| `SIZE_600` | `SIZE_600` | `enum` |
| `SIZE_700` | `SIZE_700` | `enum` |

### `IconDTO`

`ru/ozon/uni/atoms/data/icon/IconDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `backgroundColor` | `backgroundColor` | `String` |
| `backgroundImage` | `backgroundImage` | `String` |
| `backgroundImageFitType` | `backgroundImageFitType` | `FitType` |
| `borderColor` | `borderColor` | `String` |
| `borderWidth` | `borderWidth` | `Integer` |
| `compatShape` | `compatShape` | `IconShape` |
| `context` | `context` | `String` |
| `hasParanja` | `hasParanja` | `Boolean` |
| `hasShape` | `hasShape` | `Boolean` |
| `icon` | `icon` | `CommonAtomIconDTO` |
| `isBorderInside` | `isBorderInside` | `Boolean` |
| `shape` | `shape` | `IconShape` |
| `size` | `size` | `IconSize` |
| `testInfo` | `testInfo` | `TestInfo` |
| `text` | `text` | `String` |
| `textColor` | `textColor` | `String` |
| `textStyle` | `textStyle` | `String` |
| `trackingInfo` | `trackingInfo` | `Map<String, TokenizedTrackingInfo>` |

### `IconDTO$FitType`

`ru/ozon/uni/atoms/data/icon/IconDTO.java` - enum (decompiled as a class)

| Field | JSON | Type |
|---|---|---|
| `FILL_CENTER` | `FILL_CENTER` | `enum` |
| `FIT_CENTER` | `FIT_CENTER` | `enum` |

### `IconDTO$IconShape`

`ru/ozon/uni/atoms/data/icon/IconDTO.java` - enum (decompiled as a class)

| Field | JSON | Type |
|---|---|---|
| `CIRCLE` | `CIRCLE` | `enum` |
| `SQUIRCLE` | `SQUIRCLE` | `enum` |
| `SHAPE_NONE` | `SHAPE_NONE` | `enum` |
| `SHAPE_SQUIRCLE_FORCE` | `SHAPE_SQUIRCLE_FORCE` | `enum` |

### `IconDTO$IconSize`

`ru/ozon/uni/atoms/data/icon/IconDTO.java` - class (with enum constants)

| Field | JSON | Type |
|---|---|---|
| `borderWidth` | `borderWidth` | `int` |
| `cornerRadius` | `cornerRadius` | `int` |
| `padding` | `padding` | `int` |
| `size` | `size` | `int` |
| `sizeShape` | `sizeShape` | `int` |
| `SIZE_200` | `SIZE_200` | `enum` |
| `SIZE_300` | `SIZE_300` | `enum` |
| `SIZE_400` | `SIZE_400` | `enum` |
| `SIZE_500` | `SIZE_500` | `enum` |
| `SIZE_600` | `SIZE_600` | `enum` |
| `SIZE_700` | `SIZE_700` | `enum` |
| `SIZE_800` | `SIZE_800` | `enum` |
| `SIZE_900` | `SIZE_900` | `enum` |

### `InitAuthRequestBody`

`ru/ozon/id/nativeauth/initAuth/InitAuthRequestBody.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43921a` | `f43921a` | `String` |
| `b` | `b` | `String` |

### `InitAuthResponse`

`ru/ozon/id/nativeauth/initAuth/InitAuthResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43924a` | `f43924a` | `AuthTokenDTO` |

### `InitAutologinRequestDto`

`ru/ozon/id/nativeauth/crossApp/autologin/data/dto/InitAutologinRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43467a` | `f43467a` | `List` |

### `InitAutologinResponseDto`

`ru/ozon/id/nativeauth/crossApp/autologin/data/dto/InitAutologinResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43469a` | `f43469a` | `CrossAppSelectedKeyDto` |
| `b` | `b` | `List` |

### `InstantLoginDisableRequestBody`

`ru/ozon/id/nativeauth/instantAuth/data/api/dto/InstantLoginDisableRequestBody.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43928a` | `f43928a` | `String` |

### `InstantLoginDisableResponse`

`ru/ozon/id/nativeauth/instantAuth/data/api/dto/InstantLoginDisableResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43930a` | `f43930a` | `String` |

### `InstantLoginEnableRequestBody`

`ru/ozon/id/nativeauth/instantAuth/data/api/dto/InstantLoginEnableRequestBody.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43932a` | `f43932a` | `String` |
| `b` | `b` | `String` |

### `InstantLoginRequestBody`

`ru/ozon/id/nativeauth/instantAuth/data/api/dto/InstantLoginRequestBody.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43935a` | `f43935a` | `String` |
| `b` | `b` | `String` |
| `f43936c` | `f43936c` | `String` |
| `f43937d` | `f43937d` | `String` |

### `InstantLoginResponse`

`ru/ozon/id/nativeauth/instantAuth/data/api/dto/InstantLoginResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43941a` | `f43941a` | `boolean` |
| `b` | `b` | `DataDTO` |

### `InstantLoginResponse$DataDTO`

`ru/ozon/id/nativeauth/instantAuth/data/api/dto/InstantLoginResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43942a` | `f43942a` | `AuthTokenDTO` |
| `b` | `b` | `String` |

### `LimitCents`

`ru/ozon/fintech/features/offline/data/model/transfer/LimitCents.java` - class

| Field | JSON | Type |
|---|---|---|
| `max` | `max` | `int` |
| `min` | `min` | `int` |

### `LoginErrorActionDTO`

`ru/ozon/id/nativeauth/data/models/LoginErrorActionDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43726a` | `f43726a` | `String` |

### `LogoutResponse`

`ru/ozon/id/logout/data/api/LogoutResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43390a` | `f43390a` | `String` |
| `b` | `b` | `AuthTokenDTO` |

### `m`

`iu/m.java` - enum (decompiled as a class)

| Field | JSON | Type |
|---|---|---|
| `Default` | `otpDefault` | `enum` |
| `ErrorDefault` | `otpErrorDefault` | `enum` |
| `ErrorTimeout` | `otpErrorTimeout` | `enum` |

### `MainData`

`ru/ozon/fintech/features/offline/data/model/main/MainData.java` - class

| Field | JSON | Type |
|---|---|---|
| `accountData` | `mainAccount` | `AccountData` |
| `client` | `client` | `ClientData` |
| `isOfflineEnabled` | `isOfflineEnabled` | `boolean` |
| `pageLoadedTimeoutMs` | `pageLoadedTimeoutMs` | `long` |
| `sbpEnabled` | `sbpEnabled` | `boolean` |
| `supportPhone` | `supportPhone` | `String` |

### `MapLoadingSteps`

`ru/ozon/tracker/performance/MapLoadingSteps.java` - enum (decompiled as a class)

| Field | JSON | Type |
|---|---|---|
| `INITIAL` | `INITIAL` | `enum` |
| `UPDATE` | `UPDATE` | `enum` |

### `MerchantDto`

`ru/ozon/fintech/features/operations/network/MerchantDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `f42900a` | `f42900a` | `String` |
| `b` | `b` | `String` |

### `MetrixDto`

`ru/ozon/fintech/features/metrix/data/MetrixDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `app` | `app` | `String` |
| `appVer` | `app_ver` | `String` |
| `deviceInfo` | `device_info` | `DeviceInfo` |
| `etalonData` | `etalon_data` | `EtalonData` |
| `events` | `events` | `List<Event>` |
| `newArch` | `new_arch` | `boolean` |
| `os` | `os` | `String` |
| `osVer` | `os_ver` | `String` |
| `serviceName` | `service_name` | `String` |
| `sessionId` | `session_id` | `String` |

### `ModalCrossAppRequestBodyDTO`

`ru/ozon/id/nativeauth/crossApp/dto/ModalCrossAppRequestBodyDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43527a` | `f43527a` | `List` |
| `b` | `b` | `CrossAppChallengeInfoDto` |

### `ModalCrossAppResponseDTO`

`ru/ozon/id/nativeauth/crossApp/dto/ModalCrossAppResponseDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43531a` | `f43531a` | `ModalDTO` |
| `b` | `b` | `SharedStoreKeysInfoDto` |

### `ModalCrossAppResponseDTO$ModalDTO`

`ru/ozon/id/nativeauth/crossApp/dto/ModalCrossAppResponseDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43532a` | `f43532a` | `String` |
| `b` | `b` | `AvatarDTO` |
| `f43533c` | `f43533c` | `OzonSpannableString` |
| `f43534d` | `f43534d` | `OzonSpannableString` |
| `f43535e` | `f43535e` | `CrossAppButtonDTO` |
| `f43536f` | `f43536f` | `CrossAppButtonDTO` |

### `ModalCrossAppResponseDTO$ModalDTO$AvatarDTO`

`ru/ozon/id/nativeauth/crossApp/dto/ModalCrossAppResponseDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43537a` | `f43537a` | `String` |
| `b` | `b` | `String` |
| `f43538c` | `f43538c` | `String` |

### `ModalCrossAppResponseDTO$ModalDTO$CrossAppButtonDTO`

`ru/ozon/id/nativeauth/crossApp/dto/ModalCrossAppResponseDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43539a` | `f43539a` | `String` |
| `b` | `b` | `CrossAppActionDTO` |

### `ModalCrossAppResponseDTO$ModalDTO$CrossAppButtonDTO$CrossAppActionDTO`

`ru/ozon/id/nativeauth/crossApp/dto/ModalCrossAppResponseDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43540a` | `f43540a` | `String` |

### `Namespace`

`ru/ozon/tracker/sendEvent/Namespace.java` - enum (decompiled as a class)

| Field | JSON | Type |
|---|---|---|
| `BX` | `BX` | `enum` |
| `TRAVEL` | `TRAVEL` | `enum` |
| `TRAVEL_APP` | `TRAVEL_APP` | `enum` |
| `FRESH` | `FRESH` | `enum` |
| `SELECT` | `SELECT` | `enum` |
| `SC` | `SC` | `enum` |
| `CA` | `CA` | `enum` |
| `FINANCE_BANK` | `FINANCE_BANK` | `enum` |
| `FINANCE_PVZ` | `FINANCE_PVZ` | `enum` |
| `FINANCE_RKO` | `FINANCE_RKO` | `enum` |
| `FX` | `FX` | `enum` |
| `PVZ_MOBILE` | `PVZ_MOBILE` | `enum` |
| `SHIPPING_SUPERAPP` | `SHIPPING_SUPERAPP` | `enum` |
| `HIRE` | `HIRE` | `enum` |
| `MPX` | `MPX` | `enum` |
| `INSTALLER` | `INSTALLER` | `enum` |
| `TRAVEL_EXTRANET_APP` | `TRAVEL_EXTRANET_APP` | `enum` |

### `NotificationDTO$Alignment`

`ru/ozon/uni/atoms/data/notification/NotificationDTO.java` - enum (decompiled as a class)

| Field | JSON | Type |
|---|---|---|
| `TOP` | `TOP` | `enum` |
| `CENTER` | `CENTER` | `enum` |

### `NotificationDTO$Preset`

`ru/ozon/uni/atoms/data/notification/NotificationDTO.java` - enum (decompiled as a class)

| Field | JSON | Type |
|---|---|---|
| `CUSTOM` | `CUSTOM` | `enum` |
| `INFO` | `INFO` | `enum` |
| `SUCCESS` | `SUCCESS` | `enum` |
| `WARNING` | `WARNING` | `enum` |
| `NEGATIVE` | `NEGATIVE` | `enum` |

### `NotificationDTO$RightContent$ButtonType`

`ru/ozon/uni/atoms/data/notification/NotificationDTO.java` - enum (decompiled as a class)

| Field | JSON | Type |
|---|---|---|
| `CLOSE` | `CLOSE` | `enum` |
| `DISCLOSURE` | `DISCLOSURE` | `enum` |
| `BUTTON` | `BUTTON` | `enum` |
| `NONE` | `NONE` | `enum` |

### `NotificationGwt3dsBody`

`ru/ozon/fintech/notifications/models/NotificationGwt3dsBody.java` - class

| Field | JSON | Type |
|---|---|---|
| `deviceId` | `deviceId` | `String` |
| `jwt` | `jwt` | `String` |

### `NotificationGwt3dsResponse`

`ru/ozon/fintech/notifications/models/NotificationGwt3dsResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `bankPublicKey` | `bankPublicKey` | `String` |
| `jwt` | `jwt` | `String` |

### `OperationInfoDto`

`ru/ozon/fintech/features/operations/network/OperationInfoDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `f42902a` | `f42902a` | `String` |
| `b` | `b` | `String` |
| `f42903c` | `f42903c` | `String` |
| `f42904d` | `f42904d` | `String` |
| `f42905e` | `f42905e` | `String` |
| `f42906f` | `f42906f` | `EnumC3997d` |
| `f42907g` | `f42907g` | `EnumC3998e` |
| `f42908h` | `f42908h` | `EnumC3999f` |
| `f42909i` | `f42909i` | `String` |
| `f42910j` | `f42910j` | `MerchantDto` |
| `f42911k` | `f42911k` | `String` |
| `f42912l` | `f42912l` | `String` |
| `m` | `m` | `String` |
| `f42913n` | `f42913n` | `BonusDto` |

### `OtpDTO`

`ru/ozon/id/nativeauth/data/models/OtpDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43728a` | `f43728a` | `iu.m` |
| `b` | `b` | `String` |
| `f43729c` | `f43729c` | `OzonSpannableString` |
| `f43730d` | `f43730d` | `MessengerOtpCell` |
| `f43731e` | `f43731e` | `Input` |
| `f43732f` | `f43732f` | `String` |
| `f43733g` | `f43733g` | `Map` |
| `f43734h` | `f43734h` | `List` |
| `f43735i` | `f43735i` | `Integer` |
| `f43736j` | `f43736j` | `PhoneExample` |
| `f43737k` | `f43737k` | `ContinueButton` |
| `f43738l` | `f43738l` | `AgreementSheet` |
| `m` | `m` | `DisclaimerDTO` |
| `f43739n` | `f43739n` | `RetryButton` |
| `f43740o` | `f43740o` | `String` |
| `f43741p` | `f43741p` | `CallInCell` |

### `OtpDTO$AccountRecoveryButton`

`ru/ozon/id/nativeauth/data/models/OtpDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43742a` | `f43742a` | `String` |
| `b` | `b` | `String` |
| `f43743c` | `f43743c` | `String` |

### `OtpDTO$Agreement`

`ru/ozon/id/nativeauth/data/models/OtpDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43744a` | `f43744a` | `OzonSpannableString` |
| `b` | `b` | `boolean` |
| `f43745c` | `f43745c` | `boolean` |

### `OtpDTO$AgreementSheet`

`ru/ozon/id/nativeauth/data/models/OtpDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43746a` | `f43746a` | `String` |
| `b` | `b` | `OzonSpannableString` |
| `f43747c` | `f43747c` | `Agreement` |
| `f43748d` | `f43748d` | `Agreement` |
| `f43749e` | `f43749e` | `CompleteButton` |

### `OtpDTO$AgreementSheet$CompleteButton`

`ru/ozon/id/nativeauth/data/models/OtpDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43750a` | `f43750a` | `String` |
| `b` | `b` | `String` |

### `OtpDTO$CallInCell`

`ru/ozon/id/nativeauth/data/models/OtpDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43751a` | `f43751a` | `String` |
| `b` | `b` | `String` |
| `f43752c` | `f43752c` | `String` |
| `f43753d` | `f43753d` | `String` |
| `f43754e` | `f43754e` | `String` |
| `f43755f` | `f43755f` | `String` |
| `f43756g` | `f43756g` | `CallInCellButton` |
| `f43757h` | `f43757h` | `CallInCellTimer` |

### `OtpDTO$CallInCell$CallInCellButton`

`ru/ozon/id/nativeauth/data/models/OtpDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43758a` | `f43758a` | `String` |
| `b` | `b` | `String` |
| `f43759c` | `f43759c` | `L` |
| `f43760d` | `f43760d` | `String` |
| `f43761e` | `f43761e` | `String` |

### `OtpDTO$CallInCell$CallInCellTimer`

`ru/ozon/id/nativeauth/data/models/OtpDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43762a` | `f43762a` | `int` |
| `b` | `b` | `String` |

### `OtpDTO$ContinueButton`

`ru/ozon/id/nativeauth/data/models/OtpDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43763a` | `f43763a` | `String` |

### `OtpDTO$Input`

`ru/ozon/id/nativeauth/data/models/OtpDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43766a` | `f43766a` | `U` |
| `b` | `b` | `String` |
| `f43767c` | `f43767c` | `String` |
| `f43768d` | `f43768d` | `String` |

### `OtpDTO$MessengerOtpCell`

`ru/ozon/id/nativeauth/data/models/OtpDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43769a` | `f43769a` | `OzonSpannableString` |
| `b` | `b` | `String` |
| `f43770c` | `f43770c` | `String` |

### `OtpDTO$PhoneExample`

`ru/ozon/id/nativeauth/data/models/OtpDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43771a` | `f43771a` | `String` |
| `b` | `b` | `String` |

### `OtpDTO$RetryButton`

`ru/ozon/id/nativeauth/data/models/OtpDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43772a` | `f43772a` | `String` |
| `b` | `b` | `String` |
| `f43773c` | `f43773c` | `Integer` |
| `f43774d` | `f43774d` | `String` |
| `f43775e` | `f43775e` | `String` |
| `f43776f` | `f43776f` | `Map` |

### `OtpKeyData`

`ru/ozon/fintech/features/otp/sms/network/OtpKeyData.java` - class

| Field | JSON | Type |
|---|---|---|
| `expiredAt` | `expiredAt` | `String` |
| `privateKey` | `privateKey` | `String` |

### `OzonIdUser`

`ru/ozon/id/user/data/OzonIdUser.java` - class

| Field | JSON | Type |
|---|---|---|
| `f44039a` | `f44039a` | `long` |
| `b` | `b` | `Credentials` |
| `f44040c` | `f44040c` | `Profile` |

### `OzonIdUser$Credentials`

`ru/ozon/id/user/data/OzonIdUser.java` - class

| Field | JSON | Type |
|---|---|---|
| `f44041a` | `f44041a` | `String` |
| `b` | `b` | `String` |

### `OzonIdUser$Profile`

`ru/ozon/id/user/data/OzonIdUser.java` - class

| Field | JSON | Type |
|---|---|---|
| `f44042a` | `f44042a` | `String` |
| `b` | `b` | `String` |
| `f44043c` | `f44043c` | `String` |
| `f44044d` | `f44044d` | `a` |
| `f44045e` | `f44045e` | `String` |

### `OzonSpannableString`

`ru/ozon/uni/atoms/utils/OzonSpannableString.java` - class

| Field | JSON | Type |
|---|---|---|

### `PageAgreementWithConditionsDTO`

`ru/ozon/id/nativeauth/pageAgreementWithConditions/data/PageAgreementWithConditionsDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43963a` | `f43963a` | `String` |
| `b` | `b` | `OtpDTO.AgreementSheet` |
| `f43964c` | `f43964c` | `HintButton` |
| `f43965d` | `f43965d` | `Notification` |

### `PageAgreementWithConditionsDTO$HintButton`

`ru/ozon/id/nativeauth/pageAgreementWithConditions/data/PageAgreementWithConditionsDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43966a` | `f43966a` | `String` |
| `b` | `b` | `String` |

### `PageAgreementWithConditionsDTO$Notification`

`ru/ozon/id/nativeauth/pageAgreementWithConditions/data/PageAgreementWithConditionsDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43967a` | `f43967a` | `String` |

### `PageNotificationDTO`

`ru/ozon/id/nativeauth/pageNotification/data/PageNotificationDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43974a` | `f43974a` | `String` |
| `b` | `b` | `OzonSpannableString` |
| `f43975c` | `f43975c` | `String` |
| `f43976d` | `f43976d` | `EntryDTO.EntryButtonDTO` |

### `PageResponse`

`ru/ozon/id/nativeauth/data/api/PageResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43569a` | `f43569a` | `Object` |

### `PageSocialAdditionalOptionDTO`

`ru/ozon/id/nativeauth/pageSocialAdditional/data/PageSocialAdditionalOptionDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43981a` | `f43981a` | `OzonSpannableString` |
| `b` | `b` | `OzonSpannableString` |
| `f43982c` | `f43982c` | `EntryDTO.SocialButtonDTO` |
| `f43983d` | `f43983d` | `EntryDTO.EntryButtonDTO` |
| `f43984e` | `f43984e` | `EntryDTO.EntryButtonDTO` |

### `PhoneCodeCountrySelectDTO`

`ru/ozon/id/nativeauth/credentials/countryCode/PhoneCodeCountrySelectDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43453a` | `f43453a` | `NavBar` |
| `b` | `b` | `List` |

### `PhoneCodeCountrySelectDTO$NavBar`

`ru/ozon/id/nativeauth/credentials/countryCode/PhoneCodeCountrySelectDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43456a` | `f43456a` | `String` |

### `PkceAuthParamEntryActionDTO`

`ru/ozon/id/nativeauth/data/models/PkceAuthParamEntryActionDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43854a` | `f43854a` | `String` |
| `b` | `b` | `String` |
| `f43855c` | `f43855c` | `String` |
| `f43856d` | `f43856d` | `String` |
| `f43857e` | `f43857e` | `String` |
| `f43858f` | `f43858f` | `String` |

### `PowerSaveState`

`ru/ozon/android/hardwareinfo/powermanager/PowerSaveState.java` - enum (decompiled as a class)

| Field | JSON | Type |
|---|---|---|
| `DEFAULT` | `DEFAULT` | `enum` |
| `PERFORMANCE` | `PERFORMANCE` | `enum` |
| `POWER_SAVE` | `POWER_SAVE` | `enum` |
| `UNKNOWN` | `UNKNOWN` | `enum` |

### `PublicKeyBindMobileRequestDto`

`ru/ozon/id/nativeauth/crossApp/migration/data/model/PublicKeyBindMobileRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43561a` | `f43561a` | `List` |

### `PublicKeyBindMobileResponseDto`

`ru/ozon/id/nativeauth/crossApp/migration/data/model/PublicKeyBindMobileResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43563a` | `f43563a` | `List` |

### `PublicKeyRequestDTO`

`ru/ozon/id/nativeauth/biometry/data/dto/PublicKeyRequestDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43446a` | `f43446a` | `String` |
| `b` | `b` | `String` |
| `f43447c` | `f43447c` | `String` |

### `PushstatusRequestBodyV2`

`ru/ozon/push/sdk/internal/status/data/network/models/PushstatusRequestBodyV2.java` - class

| Field | JSON | Type |
|---|---|---|
| `f44111a` | `f44111a` | `List` |

### `PushstatusRequestBodyV3`

`ru/ozon/push/sdk/internal/status/data/network/models/PushstatusRequestBodyV3.java` - class

| Field | JSON | Type |
|---|---|---|
| `f44113a` | `f44113a` | `List` |
| `b` | `b` | `DeviceStats` |

### `PushstatusRequestBodyV3$DeviceStats`

`ru/ozon/push/sdk/internal/status/data/network/models/PushstatusRequestBodyV3.java` - class

| Field | JSON | Type |
|---|---|---|
| `f44114a` | `f44114a` | `String` |
| `b` | `b` | `ConnectionType` |
| `f44115c` | `f44115c` | `String` |
| `f44116d` | `f44116d` | `String` |
| `f44117e` | `f44117e` | `int` |
| `f44118f` | `f44118f` | `boolean` |
| `f44119g` | `f44119g` | `PowerSaveState` |
| `f44120h` | `f44120h` | `Boolean` |

### `ReceiptContainer`

`ru/ozon/fintech/features/operations/network/ReceiptContainer.java` - class

| Field | JSON | Type |
|---|---|---|
| `f42921a` | `f42921a` | `ReceiptInfoDto` |

### `ReceiptInfoDto`

`ru/ozon/fintech/features/operations/network/ReceiptInfoDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `f42923a` | `f42923a` | `String` |
| `b` | `b` | `String` |
| `f42924c` | `f42924c` | `String` |
| `f42925d` | `f42925d` | `String` |
| `f42926e` | `f42926e` | `String` |
| `f42927f` | `f42927f` | `String` |
| `f42928g` | `f42928g` | `String` |
| `f42929h` | `f42929h` | `String` |
| `f42930i` | `f42930i` | `EnumC4000g` |
| `f42931j` | `f42931j` | `String` |
| `f42932k` | `f42932k` | `EnumC3996c` |

### `RequestPhoneAccessDTO`

`ru/ozon/id/nativeauth/requestPhoneAccess/data/RequestPhoneAccessDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43989a` | `f43989a` | `TitleDTO` |
| `b` | `b` | `List` |
| `f43990c` | `f43990c` | `OzonIdButtonDTO` |
| `f43991d` | `f43991d` | `OzonIdButtonDTO` |
| `f43992e` | `f43992e` | `OzonIdTextAtomDTO` |

### `RequestPhoneAccessDTO$OzonIdButtonDTO`

`ru/ozon/id/nativeauth/requestPhoneAccess/data/RequestPhoneAccessDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43993a` | `f43993a` | `OzonSpannableString` |
| `b` | `b` | `AtomActionDTO` |
| `f43994c` | `f43994c` | `String` |

### `RequestPhoneAccessDTO$OzonIdTextAtomDTO`

`ru/ozon/id/nativeauth/requestPhoneAccess/data/RequestPhoneAccessDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43995a` | `f43995a` | `OzonSpannableString` |

### `RequestPhoneAccessDTO$TitleDTO`

`ru/ozon/id/nativeauth/requestPhoneAccess/data/RequestPhoneAccessDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43997a` | `f43997a` | `OzonIdTextAtomDTO` |
| `b` | `b` | `Mu.a` |

### `RestoreAccesDTO`

`ru/ozon/id/nativeauth/data/models/RestoreAccesDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43860a` | `f43860a` | `String` |
| `b` | `b` | `OzonSpannableString` |
| `f43861c` | `f43861c` | `List` |
| `f43862d` | `f43862d` | `FeatureFlags` |

### `RestoreAccesDTO$FeatureFlags`

`ru/ozon/id/nativeauth/data/models/RestoreAccesDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43869a` | `f43869a` | `Boolean` |

### `Rounds`

`ru/ozon/uni/atoms/data/common/Rounds.java` - enum (decompiled as a class)

| Field | JSON | Type |
|---|---|---|
| `ROUND_DEFAULT` | `ROUND_DEFAULT` | `enum` |
| `ROUND_ROUNDED` | `ROUND_ROUNDED` | `enum` |

### `SaveAuthBiometrySettingsRequestDTO`

`ru/ozon/id/nativeauth/biometry/data/dto/SaveAuthBiometrySettingsRequestDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43449a` | `f43449a` | `String` |
| `b` | `b` | `boolean` |
| `f43450c` | `f43450c` | `String` |

### `SendEventsRequest`

`ru/ozon/tracker/model/SendEventsRequest.java` - class

| Field | JSON | Type |
|---|---|---|
| `events` | `events` | `List<JSONObject>` |

### `SendPerfEventsTraceEntity`

`ru/ozon/tracker/model/SendPerfEventsTraceEntity.java` - class

| Field | JSON | Type |
|---|---|---|
| `events` | `events` | `List<TraceEntity>` |

### `SharedStoreKeysInfoDto`

`ru/ozon/id/nativeauth/crossApp/dto/SharedStoreKeysInfoDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43551a` | `f43551a` | `CrossAppSelectedKeyDto` |
| `b` | `b` | `List` |

### `Sign`

`ru/ozon/fintech/settings/models/Sign.java` - class

| Field | JSON | Type |
|---|---|---|
| `pinsConfigSign` | `pins_config_sign` | `String` |

### `Sso2DomainsAuthMobileRequest`

`ru/ozon/id/nativeauth/sso2/Sso2DomainsAuthMobileRequest.java` - class

| Field | JSON | Type |
|---|---|---|
| `f44011a` | `f44011a` | `List` |

### `Sso2DomainsAuthMobileResponse`

`ru/ozon/id/nativeauth/sso2/Sso2DomainsAuthMobileResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `f44013a` | `f44013a` | `List` |
| `b` | `b` | `List` |

### `Sso2MobileConfigResponseDTO`

`ru/ozon/id/nativeauth/sso2/Sso2MobileConfigResponseDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f44019a` | `f44019a` | `int` |
| `b` | `b` | `List` |
| `f44020c` | `f44020c` | `List` |
| `f44021d` | `f44021d` | `long` |
| `f44022e` | `f44022e` | `boolean` |
| `f44023f` | `f44023f` | `Set` |
| `f44024g` | `f44024g` | `boolean` |

### `SwitchUserBodyDTO`

`ru/ozon/id/switchUser/data/SwitchUserBodyDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f44037a` | `f44037a` | `long` |

### `TestInfo`

`ru/ozon/uni/atoms/data/TestInfo.java` - class

| Field | JSON | Type |
|---|---|---|
| `automatizationId` | `automatizationId` | `String` |

### `TokenizedTrackingInfo`

`ru/ozon/android/tokenized/model/TokenizedTrackingInfo.java` - class

| Field | JSON | Type |
|---|---|---|
| `f41710a` | `f41710a` | `String` |
| `b` | `b` | `String` |
| `f41711c` | `f41711c` | `boolean` |
| `f41712d` | `f41712d` | `String` |
| `f41713e` | `f41713e` | `List` |
| `f41714f` | `f41714f` | `Map` |

### `TokenUpdateRequest`

`ru/ozon/push/sdk/internal/token/api/TokenUpdateRequest.java` - class

| Field | JSON | Type |
|---|---|---|
| `f44131a` | `f44131a` | `String` |
| `b` | `b` | `String` |
| `f44132c` | `f44132c` | `ApplicationInfo` |
| `f44133d` | `f44133d` | `Set` |
| `f44134e` | `f44134e` | `int` |
| `f44135f` | `f44135f` | `Xw.b` |
| `f44136g` | `f44136g` | `List` |
| `f44137h` | `f44137h` | `String` |
| `f44138i` | `f44138i` | `int` |
| `f44139j` | `f44139j` | `Boolean` |

### `TokenUpdateRequest$ApplicationInfo`

`ru/ozon/push/sdk/internal/token/api/TokenUpdateRequest.java` - class

| Field | JSON | Type |
|---|---|---|
| `f44140a` | `f44140a` | `String` |
| `b` | `b` | `String` |
| `f44141c` | `f44141c` | `String` |

### `TraceEntity`

`ru/ozon/tracker/performance/model/TraceEntity.java` - class

| Field | JSON | Type |
|---|---|---|
| `attributes` | `attributes` | `Attributes` |
| `customMetrics` | `customMetrics` | `List<CustomMetric>` |
| `map` | `map` | `MapSdk` |
| `metrics` | `metrics` | `List<Metric>` |
| `object` | `object` | `Obj` |
| `page` | `page` | `Page` |
| `pclpage` | `pclpage` | `PclPage` |
| `properties` | `properties` | `Properties` |
| `requestId` | `requestId` | `String` |
| `serverTimings` | `serverTimings` | `List<ServerTimingData>` |
| `testingToolName` | `testingToolName` | `String` |
| `timestamp` | `timestamp` | `DateTime` |
| `user` | `user` | `User` |
| `uuid` | `uuid` | `String` |
| `video` | `video` | `VideoMetric` |
| `widget` | `widget` | `Widget` |

### `TraceEntity$Attributes`

`ru/ozon/tracker/performance/model/TraceEntity.java` - class

| Field | JSON | Type |
|---|---|---|
| `appVersion` | `appVersion` | `String` |
| `buildNumber` | `buildNumber` | `int` |
| `commitHash` | `commitHash` | `String` |
| `deviceCores` | `deviceCores` | `int` |
| `deviceCpu` | `deviceCpu` | `Double` |
| `deviceModel` | `deviceModel` | `String` |
| `deviceRam` | `deviceRam` | `Long` |
| `deviceType` | `deviceType` | `String` |
| `domainName` | `domainName` | `String` |
| `launchSteps` | `launchSteps` | `List<Step>` |
| `miniApp` | `miniApp` | `String` |
| `namespace` | `namespace` | `Namespace` |
| `osVersion` | `osVersion` | `String` |
| `platform` | `platform` | `String` |
| `profileCompilationStatus` | `profileCompilationStatus` | `String` |
| `screenDensity` | `screenDensity` | `float` |
| `screenResolutionX` | `screenResolutionX` | `int` |
| `screenResolutionY` | `screenResolutionY` | `int` |
| `userToken` | `userToken` | `String` |

### `TraceEntity$Attributes$Step`

`ru/ozon/tracker/performance/model/TraceEntity.java` - class

| Field | JSON | Type |
|---|---|---|
| `name` | `name` | `String` |
| `time` | `time` | `float` |

### `TraceEntity$CustomMetric`

`ru/ozon/tracker/performance/model/TraceEntity.java` - class

| Field | JSON | Type |
|---|---|---|
| `metric` | `metric` | `String` |
| `name` | `name` | `String` |
| `value` | `value` | `double` |

### `TraceEntity$ErrorDetails`

`ru/ozon/tracker/performance/model/TraceEntity.java` - class

| Field | JSON | Type |
|---|---|---|
| `count` | `count` | `Integer` |
| `fatalErrorType` | `fatalErrorType` | `String` |
| `isTimeoutError` | `isTimeoutError` | `Boolean` |

### `TraceEntity$MapSdk`

`ru/ozon/tracker/performance/model/TraceEntity.java` - class

| Field | JSON | Type |
|---|---|---|
| `appName` | `appName` | `String` |
| `errorCode` | `errorCode` | `String` |
| `errorStatusCode` | `errorStatusCode` | `Integer` |
| `firstTilesDownloadDuration` | `firstTilesDownloadDuration` | `Integer` |
| `geocodeProvider` | `geocodeProvider` | `String` |
| `language` | `language` | `String` |
| `libVersion` | `libVersion` | `String` |
| `loadProviderDuration` | `loadProviderDuration` | `Integer` |
| `loadProvidersDuration` | `loadProvidersDuration` | `Integer` |
| `locationUUID` | `locationUUID` | `String` |
| `mapInitDuration` | `mapInitDuration` | `Integer` |
| `provider` | `provider` | `String` |
| `revgeocodeProvider` | `revgeocodeProvider` | `String` |
| `server` | `server` | `String` |
| `styleDownloadDuration` | `styleDownloadDuration` | `Integer` |
| `suggestionProvider` | `suggestionProvider` | `String` |
| `vectorAvgTileParseDuration` | `vectorAvgTileParseDuration` | `Integer` |
| `vectorFirstTileRenderDuration` | `vectorFirstTileRenderDuration` | `Integer` |
| `vectorTotalTilesRenderDuration` | `vectorTotalTilesRenderDuration` | `Integer` |

### `TraceEntity$Metric`

`ru/ozon/tracker/performance/model/TraceEntity.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `String` |
| `value` | `value` | `Double` |

### `TraceEntity$Obj`

`ru/ozon/tracker/performance/model/TraceEntity.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `type` | `type` | `String` |

### `TraceEntity$Page`

`ru/ozon/tracker/performance/model/TraceEntity.java` - class

| Field | JSON | Type |
|---|---|---|
| `composerPageType` | `composerPageType` | `String` |
| `current` | `current` | `String` |
| `currentUrl` | `currentUrl` | `String` |
| `layoutId` | `layoutId` | `String` |
| `layoutVersion` | `layoutVersion` | `String` |
| `nextUrl` | `nextUrl` | `String` |
| `pageViewId` | `pageViewId` | `String` |
| `previous` | `previous` | `String` |
| `previousPageViewId` | `previousPageViewId` | `String` |
| `referralUrl` | `referralUrl` | `String` |
| `ruleId` | `ruleId` | `String` |

### `TraceEntity$PclPage`

`ru/ozon/tracker/performance/model/TraceEntity.java` - class

| Field | JSON | Type |
|---|---|---|
| `cacheLifeTime` | `cacheLifeTime` | `Double` |
| `cacheMaxAge` | `cacheMaxAge` | `Long` |
| `eventType` | `eventType` | `String` |
| `reason` | `reason` | `String` |

### `TraceEntity$Properties`

`ru/ozon/tracker/performance/model/TraceEntity.java` - class

| Field | JSON | Type |
|---|---|---|
| `cacheType` | `cacheType` | `String` |
| `connectionType` | `connectionType` | `ConnectionType` |
| `contentType` | `contentType` | `String` |
| `edgeIp` | `edgeIp` | `String` |
| `imageHeight` | `imageHeight` | `Integer` |
| `imageWidth` | `imageWidth` | `Integer` |
| `isLowPowerMode` | `isLowPowerMode` | `Boolean` |
| `isVideoPlaceholder` | `isVideoPlaceholder` | `Boolean` |
| `mapLoadingStep` | `mapLoadingStep` | `MapLoadingSteps` |
| `navigationType` | `navigationType` | `String` |
| `priority` | `priority` | `Integer` |
| `stateId` | `stateId` | `String` |
| `statusCode` | `statusCode` | `Integer` |
| `statusCodeType` | `statusCodeType` | `String` |
| `url` | `url` | `String` |
| `videoIndex` | `videoIndex` | `Integer` |

### `TraceEntity$ServerTimingData`

`ru/ozon/tracker/performance/model/TraceEntity.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `duration` | `duration` | `Number` |
| `name` | `name` | `String` |

### `TraceEntity$User`

`ru/ozon/tracker/performance/model/TraceEntity.java` - class

| Field | JSON | Type |
|---|---|---|
| `abGroup` | `abGroup` | `Integer` |
| `clientId` | `clientId` | `String` |
| `companyId` | `companyId` | `Integer` |
| `regionId` | `regionId` | `Long` |

### `TraceEntity$VideoMetric`

`ru/ozon/tracker/performance/model/TraceEntity.java` - class

| Field | JSON | Type |
|---|---|---|
| `duration` | `duration` | `Double` |
| `effectiveStartupTime` | `effectiveStartupTime` | `Integer` |
| `errorCount` | `errorCount` | `Map<String, Integer>` |
| `errorDetails` | `errorDetails` | `ErrorDetails` |
| `files` | `files` | `List<VideoFile>` |
| `index` | `index` | `Integer` |
| `manifests` | `manifests` | `List<VideoFile>` |
| `playerLoadTime` | `playerLoadTime` | `Double` |
| `productType` | `productType` | `String` |
| `seekCount` | `seekCount` | `Integer` |
| `stallCount` | `stallCount` | `Integer` |
| `stallDuration` | `stallDuration` | `Double` |
| `startupTime` | `startupTime` | `Double` |
| `videoRequestId` | `videoRequestId` | `String` |
| `viewTime` | `viewTime` | `Double` |

### `TraceEntity$VideoMetric$VideoFile`

`ru/ozon/tracker/performance/model/TraceEntity.java` - class

| Field | JSON | Type |
|---|---|---|
| `appMetrics` | `appMetrics` | `AppMetrics` |
| `playerMetrics` | `playerMetrics` | `PlayerMetrics` |
| `url` | `url` | `String` |

### `TraceEntity$VideoMetric$VideoFile$AppMetrics`

`ru/ozon/tracker/performance/model/TraceEntity.java` - class

| Field | JSON | Type |
|---|---|---|
| `decodedSize` | `decodedSize` | `Double` |
| `dnsTime` | `dnsTime` | `Double` |
| `encodedSize` | `encodedSize` | `Double` |
| `protocolVersion` | `protocolVersion` | `Double` |
| `requestTime` | `requestTime` | `Double` |
| `responseTime` | `responseTime` | `Double` |
| `serverTime` | `serverTime` | `Double` |
| `tcpTime` | `tcpTime` | `Double` |
| `timeToFirstByte` | `timeToFirstByte` | `Double` |
| `timeToLastByte` | `timeToLastByte` | `Double` |
| `tlsTime` | `tlsTime` | `Double` |
| `transferSize` | `transferSize` | `Double` |

### `TraceEntity$VideoMetric$VideoFile$PlayerMetrics`

`ru/ozon/tracker/performance/model/TraceEntity.java` - class

| Field | JSON | Type |
|---|---|---|
| `serverTimings` | `serverTimings` | `List<ServerTimingData>` |
| `videoResolution` | `videoResolution` | `VideoResolution` |

### `TraceEntity$VideoMetric$VideoFile$PlayerMetrics$VideoResolution`

`ru/ozon/tracker/performance/model/TraceEntity.java` - class

| Field | JSON | Type |
|---|---|---|
| `height` | `height` | `Integer` |
| `width` | `width` | `Integer` |

### `TraceEntity$Widget`

`ru/ozon/tracker/performance/model/TraceEntity.java` - class

| Field | JSON | Type |
|---|---|---|
| `component` | `component` | `String` |
| `configDtId` | `configDtId` | `Long` |
| `configId` | `configId` | `Long` |
| `dtName` | `dtName` | `String` |
| `id` | `id` | `Long` |
| `index` | `index` | `Integer` |
| `name` | `name` | `String` |
| `originComponent` | `originComponent` | `String` |
| `originName` | `originName` | `String` |
| `originVersion` | `originVersion` | `Integer` |
| `originVertical` | `originVertical` | `String` |
| `revisionId` | `revisionId` | `Long` |
| `sliceId` | `sliceId` | `Long` |
| `sliceIndex` | `sliceIndex` | `Integer` |
| `sliceType` | `sliceType` | `String` |
| `timeSpent` | `timeSpent` | `Integer` |
| `type` | `type` | `String` |
| `version` | `version` | `Long` |
| `vertical` | `vertical` | `String` |

### `TransferData`

`ru/ozon/fintech/features/offline/data/model/transfer/TransferData.java` - class

| Field | JSON | Type |
|---|---|---|
| `activeBlocks` | `activeBlocks` | `List<String>` |
| `banks` | `banks` | `List<BankInfo>` |
| `clientPhone` | `clientPhone` | `ClientPhone` |
| `commissions` | `commissions` | `Commissions` |
| `identificationLevel` | `identificationLevel` | `String` |
| `limitCents` | `limitsCents` | `LimitCents` |
| `smsPaymentsFlagValue` | `smsPaymentsFlagValue` | `boolean` |
| `smsTemplate` | `smsTemplate` | `String` |
| `transferPhone` | `transferPhone` | `String` |

### `UserInfoDTO`

`ru/ozon/id/nativeauth/accountMerge/data/UserInfoDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `f43425a` | `f43425a` | `String` |
| `b` | `b` | `String` |
| `f43426c` | `f43426c` | `String` |
| `f43427d` | `f43427d` | `String` |

## 7. Retrofit annotation legend

**Retrofit annotations are not obfuscated in this APK.** `retrofit2.http.*` is retained with its original names, so no inference was needed; the table documents the annotations that occur in the catalog and how they were recognised.

| Obfuscated | Retrofit annotation | Evidence |
|---|---|---|
| `@GET` (not obfuscated) | `@GET` | 15 method uses; optional path value |
| `@POST` (not obfuscated) | `@POST` | 73 method uses; optional path value |
| `@Path` (not obfuscated) | `@Path` | annotation value equals a `{placeholder}` in the path (e.g. `@Path(encoded = true, value = "path")`) |
| `@Query` (not obfuscated) | `@Query` | appended to the query string (e.g. `id`, `source`, `type`, `iso`) |
| `@QueryMap` (not obfuscated) | `@QueryMap` | applied to `Map<String, String>` (`InstantLoginApi`) |
| `@Header` (not obfuscated) | `@Header` | header name value on `String`/`boolean` parameters (`x-ob-sessionid`, `x-ob-cold-start`, `IssueToken`, `User-Agent`, ...) |
| `@Headers` (not obfuscated) | `@Headers` | static header array - `Cache-Control: no-cache`, `accept: application/json`, `Content-Type: application/json` |
| `@Body` (not obfuscated) | `@Body` | request payload object |
| `@Part` (not obfuscated) | `@Part` | multipart parts (upload methods) |
| `@Multipart` (not obfuscated) | `@Multipart` | 5 upload methods |
| `@Streaming` (not obfuscated) | `@Streaming` | `OfflineNetwork.downloadImage` returning `Response<e0>` (`e0` = `ResponseBody`) |
| `@Url` (not obfuscated) | `@Url` | `String`/`I` parameter on methods without a path (28 endpoints) |
| `@Tag` (not obfuscated) | `@Tag` | non-wire parameter (7 endpoints) - not printed in section 5 |

`@PUT`, `@DELETE`, `@PATCH`, `@HEAD`, `@OPTIONS`, `@HTTP`, `@PartMap`, `@HeaderMap`, `@Field` and `@FormUrlEncoded` are declared in `retrofit2.http` but unused in this build.

Not Retrofit: `@Metadata` (Kotlin metadata), `Ja.r` (Moshi `@JsonClass`), `Ja.InterfaceC1238o` (Moshi `@Json`), `E9.b` (Gson `@SerializedName`), `E9.a` (Gson `@JsonAdapter`), `@a` (`Ow/a` - a marker annotation for a shorter call timeout on `PushStatusApiV2`), and `zc.InterfaceC5754a` (kotlin.coroutines.Continuation).

## 8. Caveats

- This is static analysis of one APK build (`19.31.0`, versionCode `16030335`); paths, types and header names are exact string constants from this build.
- Which Retrofit base URL serves a given interface was resolved only where the builder is visible: most fintech interfaces use `https://api.finance.ozon.ru/`, Ozon platform SDKs use `https://api.ozon.ru/`, tracker/analytics use `https://xapi.ozon.ru/`, and 28 endpoints are fully dynamic (`@Url`). Treat other interfaces as served by `https://api.finance.ozon.ru/` unless the path says otherwise.
- Kotlin nullability is **not** shown for endpoint parameters: this build retains no `@Nullable` annotations on the Retrofit interfaces (0 occurrences in the sources), so types are printed without a `?` suffix. DTO-level nullability is only visible where the Java type differs (boxed vs primitive).
- Obfuscated names are build-specific: `Ce.e0` is `ResponseBody`, `Ce.Y` is `RequestBody`, `Ce.N` is `MultipartBody.Part`, `Ce.I` is `HttpUrl`, `zc.InterfaceC5754a` is `Continuation`, `Ce.Q`/`Ce.P`/`Ce.K`/`Ce.T` are the OkHttp client/builder/interceptor/request-builder. These library types appear in the catalog but have no DTO schema section.
- The catalog covers Retrofit-declared endpoints. WebView requests and direct OkHttp calls (e.g. Graylog log shipping to `https://xapi.ozon.ru/api/logs-shredder/log`) are not Retrofit endpoints and are not listed as rows.
- jadx finished with 170 errors (classes it could not fully decompile, counted in `jadx.log`). None of them is a Retrofit interface: every file containing a verb annotation parsed cleanly, and the 88 parsed endpoints equal the 88 verb-annotation occurrences in the sources.
- All information here targets interoperability and analysis; authentication tokens, signing keys and device secrets are described by their role only, never reproduced.
