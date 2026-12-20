# Sberbank Android app (`sberbank.apk`) - reverse-engineering notes

Static analysis of the Sberbank (СберБанк Онлайн) Android APK: HTTP API hosts, global headers, authentication, and a catalog of every statically resolvable HTTP endpoint with its parameters, request body, headers and response type, plus the JSON schemas of the DTOs they use.

| | |
|---|---|
| App package | `ru.sberbankmobile` |
| Version | `17.16.0` (versionCode `2026120411`) |
| SDK | min 26, target/compile 36 (Android 16) |
| APK | 169 MB, 15 `classes*.dex`, 136,130 `.java` files decompiled |
| Endpoints catalogued | **364** (91 GET, 255 POST, 9 PUT, 9 DELETE) |
| Interfaces | 167 request-owning classes |
| Feature modules | 69 API services (grouped by path prefix; see section 5) |
| DTO schemas | 1062 request/response models (892 with fields) |
| Tooling | `jadx` 1.5.1 per-dex decompilation, Python scope/regex analysis |

> Paths are listed exactly as written in the request-builder calls (see section 7 for the builder notation) and are relative to the EFS base URL `https://online.sberbank.ru:4477/CSAMAPI`, unless the call sets a full URL with `.h(...)` or belongs to the messenger/assistant hosts - see [Hosts and base URLs](#3-hosts-and-base-urls). A leading `/` is kept as written and does not change the host. `{placeholder}` marks a path segment that is assembled at runtime; a plain `{` expression is the decompiled source expression that produced it.

## Contents

1. [App overview and obfuscation](#1-app-overview-and-obfuscation)
2. [Transport stack](#2-transport-stack)
3. [Hosts and base URLs](#3-hosts-and-base-urls)
4. [Common headers, auth and interceptors](#4-common-headers-auth-and-interceptors)
5. [Endpoint catalog](#5-endpoint-catalog) - 69 modules, 364 endpoints
6. [DTO schemas](#6-dto-schemas) - 1062 models
7. [Retrofit annotation legend](#7-retrofit-annotation-legend)
8. [Caveats](#8-caveats)

## 1. App overview and obfuscation

The APK is the Russian retail-banking app СберБанк Онлайн (`ru.sberbankmobile`). It is a very large multi-module Kotlin application (Jetpack Compose + classic Android views, Hilt/Dagger, Ktor + OkHttp, RxJava and coroutines, Jackson and kotlinx.serialization), shipped as 15 `classes*.dex` files.

Obfuscation is R8/ProGuard with name mangling:

- Most classes are repackaged into the single package `defpackage` (the name is arbitrary); a `ru.sberbank.mobile.*` tree keeps readable feature names, and `ru.sber.*`, `ru.sberbank.mobile.*`, `com.sdkit`, `kavsdk`, `mtt` packages hold SDK/domain code.
- Kotlin `@Metadata` survives in many classes, so module names such as `EsaCoreLibApi`, `UapiCoreLib` or `ContactsStorageCoreLibImpl` can still be read from `d2`. The request-owning classes in this document are mostly plain obfuscated Java/Kotlin classes without metadata, so the catalog is grouped by API path prefix instead of Kotlin module name.
- There is **no Retrofit** in this APK. The networking is Sberbank's own EFS layer over Ktor/OkHttp (section 2). Section 7 therefore documents the request-builder notation instead of an annotation legend.
- Jackson annotations are obfuscated too: `@bcp0`/`@w8p0` are `@JsonProperty` copies carrying the JSON field names used in section 6.
- Native code is present for `arm64-v8a` and `armeabi-v7a` (CryptoPro, biometrics, BMS fingerprinting, Crashlytics and other SDKs); this document covers the Java/Kotlin layer only.

## 2. Transport stack

- **Ktor** HTTP client with the **OkHttp** engine (`io.ktor.*`, `okhttp3.*`; the engine factory `createOkHttpClient` is in `defpackage/bu71.java`). Requests and responses are modeled by `neq1`/`ts92` (request) and `rc90<T>` (EFS response envelope with body, error, messages and a success flag).
- **EFS request builder** - `ix70.a(o211)` returns a body-less builder (`o790`), `ix70.b(o211)` a builder with body (`k790`); implementations are `n790`, `q790`, `ivn1`, `o5r1` and `zjr0`. The HTTP verb is the `o211` enum (`a`=POST, `b`=GET, `c`=PUT, `d`=DELETE; the enum array also holds PATCH and HEAD). Path and query are assembled by `defpackage/qlq1.java`; headers by `jhi0`.
- **ESA/MApi layer** - a second, lower-level request builder `wma0.a(o211) -> yma0` used by the authorization/registration code: the path is stored in a public field (`a.n = "registerApp.do"`), headers via `a.i(name, value)`, execution via `a.c/d/b(ResponseClass.class, ...)`.
- **Messenger client** - `gp01` wraps chat/messenger calls: `c(verb, path, token, body)`, `d(path, map, token, body)` and `e(path, map, token, header, body)` (both POST) with responses wrapped in `ip01(ResponseClass.class, converter)`.
- **UAPI auth models** - `ru.sberbank.mobile.core.uapi.*` holds the OAuth2/JWS authentication payloads (`grant_type`, `client_id`, `assertion_type`, JWS `assertion`, `refresh_token`).
- **JSON** - Jackson (`ObjectMapper`, `com.fasterxml.jackson.*`) is the main serializer; kotlinx.serialization is also bundled. DTO field names are readable, JSON names come from the obfuscated Jackson annotations.
- **WebSocket** - the messenger has a WebSocket transport (`ru.sberbank.mobile.common.messenger.network.v1`, `WebSocketException`), used for chat updates.
- **TLS** - `ru.sberbank.mobile.core.tls` implements certificate pinning (`CertificatePin`, `sha256/...` pins) with a remotely updatable `TlsConfig`/`RemoteTlsConfig` and CRL checks; app integrity is checked by `ru.sberbank.mobile.common.verifyapplib`.

## 3. Hosts and base URLs

The primary API base is built by `defpackage/zp21.java` from the host `online.sberbank.ru`: `https://` + host + `:4477` + `/CSAMAPI` (default), with a `:4434` variant and a host-only variant. `defpackage/dda0.java` selects the stand (`PROD`) from a map of `cda0` providers.

| Base URL | Purpose | Evidence in code |
|---|---|---|
| `https://online.sberbank.ru:4477/CSAMAPI` | Primary EFS/Banking API base (port 4477) | `defpackage/zp21.java` (`b("online.sberbank.ru")`) |
| `https://online.sberbank.ru:4434/CSAMAPI` | EFS API base, alternate port 4434 | `defpackage/zp21.java` (`g(...)`) |
| `https://online.sberbank.ru` | Host-only base (no path/port) | `defpackage/zp21.java` (`a(...)`, `c()`) |
| `https://router1.online.sberbank.ru`, `router2`, `router3` | Router hosts for API traffic | `defpackage/m000.java` |
| `https://cfg1.online.sberbank.ru`, `cfg2`, `cfg3`, `https://stat.online.sberbank.ru` | Remote configuration and statistics | `defpackage/b372.java`, `g1r.java`, `xkb.java` |
| `https://stat.online.sberbank.ru/PhizIC-res/mapicfg/androidconfiguration_new.xml` | Remote app configuration XML | `defpackage/g1r.java` |
| `https://id.sber.ru`, `https://profile.sber.ru` | Sber ID authentication / profile (also trusted: `online.sberbank.ru`, `sberbank.ru`, `sberbank.com`, `sber.me`) | `defpackage/ad61.java`, `dmu1.java` |
| `https://online.sberbank.ru/...` | Web flows opened in WebView (auth, documents) | `defpackage/ets1.java`, `nj6.java`, `yll1.java` |
| `https://www.sberbank.ru`, `https://www.sberbank.com` | Public site, legal documents, web flows | many (`cfn1.java`, `hko.java`, `j05.java`, `ViewAccountActivityV2.java`) |
| `https://www.gosuslugi.ru` | Gosuslugi state-services web flow | `EbsPersonalDataFragment.java` |
| `https://cms-res.online.sberbank.ru` | CMS content for UI resources | `defpackage/ao10.java`, `bo10.java`, `co10.java` |
| `https://cms-res.iftonline.sberbank.ru` | CMS content (invest/finplan) | `defpackage/k8l1.java`, `s6p1.java` |
| `https://cdn.sberbank.ru` | Static CDN assets (images/lottie) | `defpackage/bc4.java`, `fyx1.java` |
| `https://avatar.online.sberbank.ru/AVATAR` | Avatar service | `defpackage/inv.java`, `llv.java`, `r0n.java` |
| `https://va-res.online.sberbank.ru` | Voice-assistant resources | `defpackage/om4.java`, `xtl0.java` |
| `https://geo1.online.sberbank.ru` | Geo service host | `defpackage/pjf0.java` |
| `https://pushserver.mfms.ru`, `https://pushserver.sberbank-tele.com` | Push transports | `defpackage/n5n1.java`, `vsu0.java` |
| `https://pushhistory.sberbank-tele.com`, `https://pushmarketing.sberbank-tele.com`, `https://pushserver.edna.id` | Push history/marketing and Edna Push | `defpackage/n5n1.java`, `vsu0.java` |
| `https://crash.ant.sberbank.ru/android/crash/sbol` | Crash reporting | `defpackage/h6v1.java` |
| `https://mpsbol.ant.sberbank.ru/android/metrics/sbol` | Metrics | `defpackage/h6v1.java` |
| `https://selfupdate.sberbank.ru/api/v1/self-update` | In-app self-update | `defpackage/zhy1.java` |
| `https://ihub.devices.sberbank.ru:2443/ihapi/` | Assistant (Salute) auth connector | `defpackage/szs1.java` |
| `https://asdkb2c-android.assistant.ru` | Assistant B2C SDK host | `defpackage/n4l2.java` |
| `https://balancer.voximplant.com/getNearestHost` | VOIP host discovery | `defpackage/at7.java` |
| `https://api.spasibosb.ru` | Bonus/loyalty service | `defpackage/kb00.java` |
| `https://cui.sbermock.sigma.sbrf.ru` | CUI mock/debug host | `defpackage/cze0.java`, `el0.java` |
| `https://res.testonline.sberbank.ru` | Test resources | `defpackage/fod1.java` |
| `https://clients3.google.com/generate_204` | Connectivity check | `defpackage/qdl1.java` |
| `https://sberpay.ru`, `https://multiqr.ru`, `https://platiqr.ru`, `https://pay.multiqr.ru`, `https://platimultiqr.ru`, `https://multiqrpay.ru` | SBP/QR payment links | QR scanner checkers in `defpackage` |
| `https://qr.nspk.ru`, `https://sub.nspk.ru`, `https://qr.ncs.ru`, `https://payments.sberbank.ru/qr` | NSPK/QR payment links | `defpackage/nj6.java`, QR scanner checkers |
| `https://api2.amplitude.com`, `https://regionconfig.amplitude.com` | Amplitude analytics | `defpackage/mp3.java`, `qp3.java` |
| `https://app-measurement.com`, `https://firebaseinstallations.googleapis.com` | Firebase measurement/installations | `defpackage/cwn2.java`, `yfd0.java` |
| `https://pagead2.googlesyndication.com` | Ads SDK | `defpackage/co62.java` |
| `https://apps.samsung.com`, `https://appgallery.cloud.huawei.com`, `https://stats-dg.rustore.ru` | App-store links/telemetry | `defpackage/r4s1.java`, `leh2.java`, `afn2.java` |
| `https://activation-v2.kaspersky.com`, `https://mobile.kaspersky.local` | Kaspersky SDK | `defpackage/co.java`, `tp.java` |
| `https://megamarket.ru`, `https://samokat.ru`, `https://otello.ru`, `https://zvuk.com`, `https://sberhealth.ru`, `https://sport-marafon.ru`, `https://smartbox.okko.tv`, `https://thumbs.dfs.ivi.ru`, `https://urbi.ae`, `https://www.afisha.ru`, `https://multsforkids.ru`, `https://festagent.com`, `https://domclickapp.page.link`, `https://ja6w.adj.st` | Partner/deeplink hosts (App Links, not API) | `defpackage/hko.java`, `jss0.java`, `lsu0.java`, `DGisCopyrightView.java`, `sv0.java` |

The app also contains a trusted-host allow-list used for authentication WebViews - requests are only treated as Sber-owned for `id.sber.ru`, `profile.sber.ru`, `online.sberbank.ru`, `sberbank.ru`, `sberbank.com` and `sber.me` (`defpackage/ad61.java`, `defpackage/dmu1.java`) - and a UFS routing layer that rewrites the target service with the `X-UfsHost`, `X-UFS-SubsystemCode` and `X-GW-Redirect` headers (`defpackage/b7r.java`, `gca.java`, `ecp0.java`).

## 4. Common headers, auth and interceptors

### 4.1 Headers added globally

The EFS request builders set these defaults on every request (`q790`/`n790` constructors):

| Header | Value |
|---|---|
| `Accept-Charset` | `UTF-8` |
| `User-Agent` | `Mobile Device` |

The messenger client (`gp01.f`) sets `Content-Type: application/json`, `User-Agent` from its SDK config, `Accept-Charset: UTF-8` and `X-Messenger-Device-UID`; the token header (`X-Messenger-Token`/`X-MessengerToken`/`token`) is passed per call.

Other headers seen on requests:

| Header | Value / when |
|---|---|
| `X-UfsHost` | Target UFS service host (routing) |
| `X-UFS-SubsystemCode` | Target subsystem code (routing) |
| `X-GW-Redirect` | Gateway redirect flag |
| `Authorization` | `Bearer <token>` / `Bearer ERIB:<token>` for token-authenticated calls (`defpackage/m460.java`, `szs1.java`) |
| `ufs-documents-token` | Documents service token (per endpoint) |
| `ufs-rest-id` | Per-request UUID for the UFS REST layer |
| `Rq-Uid` | Per-request UUID for UAPI auth/registration calls |
| `Process-ID` | Process identifier for auth flows |
| `Content-Type` | `application/json`, `application/x-www-form-urlencoded` (ESA/MApi), `application/x-www-form-urlencoded; charset=windows-1251` (`yma0`) |
| `Priority` | Push priority (`high`/`basic`) |
| `SdkData`, `timezone` | SDK metadata and device timezone on specific calls |

### 4.2 Authentication model

- **EFS session** - the banking session against `https://online.sberbank.ru:4477/CSAMAPI`; responses are `rc90<T>` envelopes carrying `success`, `body`, `error` and `messages`.
- **UAPI OAuth2/JWS auth** (`ru.sberbank.mobile.core.uapi.*`) - the authenticate request is a JWS assertion body with `grant_type`, `client_id`, `assertion_type` (JWT) and `assertion`; a `refresh_token` grant refreshes it. `AuthResponse` returns `ouid`, `authcode`, an `authenticator` list and `response_data`; `RegisterTokenResponse` registers the device token.
- **Sber ID** - web-based login against `id.sber.ru` / `profile.sber.ru` (section 3), opened from the auth WebView; the same host allow-list gates what may be loaded there.
- **Bearer tokens** - `m460` formats the `Authorization` header as `Bearer <raw token>` or `Bearer ERIB:<raw token>` depending on the token kind; the assistant client uses its own Bearer token for `ihub.devices.sberbank.ru:2443/ihapi/`.
- **Device-bound crypto** - `ru.sberbank.mobile.common.verifyapplib` and the EFS signing code use the Android `KeyStore`, RSA/EC keys and `Cipher` to sign/encrypt requests; key material is never embedded in the APK. The TLS layer additionally pins certificates and checks CRLs.

## 5. Endpoint catalog

The app has no Retrofit annotations, so the catalog is derived from the EFS request-builder chains instead (section 7): every row is one request declaration, grouped by API service (the first path segment) and by the class that builds it (the "interface").

**Column legend**

- **Verb** - HTTP method from the `o211` enum at the builder start.
- **Path** - the path passed to `.b(...)`/`.h(...)`/`.t(...)` (or the path argument of `gp01.c(...)`), exactly as written; `{expr}` is a segment assembled at runtime, a leading `/` is kept as written.
- **Params / body / headers** - `query:` parameters (`.c/.n/.o/.p`), `hdr:` static headers (`.addHeader`), `body:` request type (`.a(...)`/`.s(...)`); `-` when none.
- **Response** - type passed to `.i(Class)`, `.j(Class)`, `.e(Class, ...)` or `.m(bnp1.a.b(Class), ...)`; `-` when the call site does not name one.

Quick stats:

| Module | Endpoints | Interfaces |
|---|---|---|
| [`accessibility`](#51-accessibility) | 1 | 1 |
| [`account`](#52-account) | 1 | 1 |
| [`address-book`](#53-address-book) | 2 | 2 |
| [`aiv`](#54-aiv) | 4 | 2 |
| [`auth`](#55-auth) | 12 | 10 |
| [`autopay`](#56-autopay) | 5 | 4 |
| [`autotransfers-app`](#57-autotransfers-app) | 4 | 2 |
| [`bh-client-objects`](#58-bh-client-objects) | 3 | 1 |
| [`bh-documents`](#59-bh-documents) | 10 | 5 |
| [`business-products`](#510-business-products) | 1 | 1 |
| [`calendar`](#511-calendar) | 1 | 1 |
| [`card`](#512-card) | 4 | 2 |
| [`cardservices`](#513-cardservices) | 1 | 1 |
| [`ch-event-app`](#514-ch-event-app) | 2 | 2 |
| [`contact-screen`](#515-contact-screen) | 1 | 1 |
| [`credit-cards`](#516-credit-cards) | 2 | 1 |
| [`credit-cards-promo`](#517-credit-cards-promo) | 4 | 1 |
| [`credit_cards_transfer_mp`](#518-credit_cards_transfer_mp) | 3 | 2 |
| [`credithistory-app`](#519-credithistory-app) | 2 | 2 |
| [`cs-edu-mb`](#520-cs-edu-mb) | 1 | 1 |
| [`cs-settings-mb`](#521-cs-settings-mb) | 1 | 1 |
| [`difi`](#522-difi) | 4 | 2 |
| [`digital-ruble`](#523-digital-ruble) | 56 | 5 |
| [`disable`](#524-disable) | 1 | 1 |
| [`efs_ukofl_crm_premierservice`](#525-efs_ukofl_crm_premierservice) | 2 | 2 |
| [`ima`](#526-ima) | 2 | 2 |
| [`invest`](#527-invest) | 4 | 3 |
| [`lifecycle-web`](#528-lifecycle-web) | 1 | 1 |
| [`list`](#529-list) | 1 | 1 |
| [`main-screen`](#530-main-screen) | 3 | 2 |
| [`managertpu-ufs`](#531-managertpu-ufs) | 3 | 3 |
| [`mbperson`](#532-mbperson) | 5 | 2 |
| [`messenger`](#533-messenger) | 14 | 12 |
| [`myoperations-app`](#534-myoperations-app) | 6 | 6 |
| [`openbanking`](#535-openbanking) | 1 | 1 |
| [`payment`](#536-payment) | 9 | 6 |
| [`payments`](#537-payments) | 2 | 2 |
| [`paymentscreen`](#538-paymentscreen) | 6 | 3 |
| [`pcn`](#539-pcn) | 15 | 13 |
| [`person-credit-mb`](#540-person-credit-mb) | 1 | 1 |
| [`person-profile-ib`](#541-person-profile-ib) | 5 | 4 |
| [`person-profile-tm`](#542-person-profile-tm) | 4 | 3 |
| [`personal-finance`](#543-personal-finance) | 4 | 3 |
| [`pfm`](#544-pfm) | 2 | 1 |
| [`pfm-pfp-mb`](#545-pfm-pfp-mb) | 2 | 1 |
| [`pfmscore`](#546-pfmscore) | 15 | 12 |
| [`pfpv_alf_mb`](#547-pfpv_alf_mb) | 17 | 8 |
| [`pfpv_manual_assets`](#548-pfpv_manual_assets) | 1 | 1 |
| [`pletterofcredit`](#549-pletterofcredit) | 2 | 1 |
| [`ppension`](#550-ppension) | 3 | 1 |
| [`profile-page`](#551-profile-page) | 1 | 1 |
| [`profiles-app`](#552-profiles-app) | 20 | 12 |
| [`safeboxmb`](#553-safeboxmb) | 1 | 1 |
| [`salary`](#554-salary) | 2 | 1 |
| [`savings`](#555-savings) | 1 | 1 |
| [`sberkids-prnt`](#556-sberkids-prnt) | 3 | 2 |
| [`selfcollection`](#557-selfcollection) | 2 | 2 |
| [`sm-uko`](#558-sm-uko) | 3 | 3 |
| [`transfer-settings`](#559-transfer-settings) | 1 | 1 |
| [`ufs-bro-agreement-service`](#560-ufs-bro-agreement-service) | 18 | 2 |
| [`ufs-bro-copytrade-service`](#561-ufs-bro-copytrade-service) | 6 | 1 |
| [`ufs-bro-localbond-service`](#562-ufs-bro-localbond-service) | 5 | 3 |
| [`ufs-bro-share-service`](#563-ufs-bro-share-service) | 3 | 2 |
| [`ufs-bro-sharesclub-service`](#564-ufs-bro-sharesclub-service) | 12 | 1 |
| [`ufs-carddetail`](#565-ufs-carddetail) | 1 | 1 |
| [`ufs-robo-advising-service`](#566-ufs-robo-advising-service) | 2 | 1 |
| [`uoh-bh`](#567-uoh-bh) | 2 | 1 |
| [`welfare`](#568-welfare) | 12 | 4 |
| [`dynamic`](#569-dynamic) | 13 | 8 |

### 5.1 `accessibility` (1 endpoint)

#### `ew10`

*Source:* `defpackage/ew10.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/accessibility` | - | `pv70` |

### 5.2 `account` (1 endpoint)

#### `c631`

*Source:* `defpackage/c631.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `account/info/mobile/main` | body: `vg41` | `wg41` |

### 5.3 `address-book` (2 endpoints)

#### `jjh1`

*Source:* `defpackage/jjh1.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `address-book/v1/contacts/get` | body: `o580` | `s580` |

#### `yyp1`

*Source:* `defpackage/yyp1.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `address-book/v1/incognito/get` | body: `Object` | `q580` |

### 5.4 `aiv` (4 endpoints)

#### `p76`

*Source:* `defpackage/p76.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `aiv/v5/mobile/banking/products/gs/aivinfo/arrests` | - | - |
| GET | `aiv/claimant/mobile/v2/banking/products/aiv/claimant/penalties/{str}` | - | `s9n` |
| GET | `aiv/v5/mobile/banking/products/gs/aivinfo/arrests/{str}` | - | `h26` |

#### `ih`

*Source:* `defpackage/ih.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `aiv/claimant/mobile/v2/banking/products/aiv/claimant/penalties` | - | `uan` |

### 5.5 `auth` (12 endpoints)

#### `kyi2`

*Source:* `defpackage/kyi2.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `safeConfirm.do` | hdr: `Content-Type: uyi2.d` | `nls1` |
| POST | `safeConfirm.do` | hdr: `Content-Type: uyi2.d` | `mls1` |

#### `wec`

*Source:* `defpackage/wec.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `registerApp.do` | - | `lrp1` |
| POST | `registerApp.do` | - | `lrp1` |

#### `nma0`

*Source:* `defpackage/nma0.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `ivr/auth/authorize` | hdr: `Rq-Uid: lowerCase` | `zzo0` |

#### `nu7`

*Source:* `defpackage/nu7.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `registerApp.do` | - | `f4r` |

#### `oq0`

*Source:* `defpackage/oq0.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `registerApp.do` | - | `lrp1` |

#### `qts1`

*Source:* `defpackage/qts1.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `logintoexternalsystem.do` | hdr: `Process-ID: str4` | - |

#### `qu7`

*Source:* `defpackage/qu7.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `registerApp.do` | - | `f4r` |

#### `sz1`

*Source:* `defpackage/sz1.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `registerApp.do` | hdr: `Process-ID: ((ms7) s6n1Var.e).a()` | `mrp1` |

#### `ypr`

*Source:* `defpackage/ypr.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `registerApp.do` | - | `lrp1` |

#### `zec`

*Source:* `defpackage/zec.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `sbsOperation.do` | hdr: `Content-Type: g` | - |

### 5.6 `autopay` (5 endpoints)

#### `lwk`

*Source:* `defpackage/lwk.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/autopay/ap/v1/cancelPayment` | body: `c180` | `k290` |
| POST | `/autopay/ap/v1/confirmPayment` | body: `eh80` | `k290` |

#### `nx51`

*Source:* `defpackage/nx51.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/autopay/ap/v1/getPaymentCards` | - | `z4d1` |

#### `qz80`

*Source:* `defpackage/qz80.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/autopay/ap/updateSubscriptionStatus` | body: `dy70` | `ey70` |

#### `vb8`

*Source:* `defpackage/vb8.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `autopay/ap/getSubscriptionDetails` | - | `ad8` |

### 5.7 `autotransfers-app` (4 endpoints)

#### `ai8`

*Source:* `defpackage/ai8.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| PUT | `/autotransfers-app/api/v1/autotransfers/{str}/status` | body: `dj8` | `uh8` |
| PUT | `/autotransfers-app/api/v2/autotransfers/{str}/status` | body: `dj8` | `uh8` |

#### `fa90`

*Source:* `defpackage/fa90.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `autotransfers-app/api/v1/autotransfers/executions` | - | `hj8` |
| POST | `autotransfers-app/api/v2/autotransfers/executions` | - | `hj8` |

### 5.8 `bh-client-objects` (3 endpoints)

#### `crn2`

*Source:* `defpackage/crn2.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/bh-client-objects/rest/v2/mobile/objects` | body: `xeo` | `yeo` |
| POST | `/bh-client-objects/rest/v1/mobile/objects` | body: `xeo` | `yeo` |
| POST | `/bh-client-objects/rest/v1/mobile/static` | body: `rho` | `sho` |

### 5.9 `bh-documents` (10 endpoints)

#### `ew10`

*Source:* `defpackage/ew10.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `bh-documents/v3/api/orders/all` | body: `im91` | - |
| POST | `bh-documents/v2/api/orders/all` | body: `im91` | - |
| POST | `bh-documents/v1/api/documents` | - | - |
| POST | `bh-documents/v2/api/documents/all` | - | - |
| POST | `bh-documents/v3/api/documents/all` | - | - |

#### `d4s`

*Source:* `defpackage/d4s.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `bh-documents/v3/api/kind_search/documents_by_contract` | hdr: `ufs-documents-token: r600.P(uf60Var.m) ? uf60Var.m : ""`<br>body: `Object` | - |
| POST | `bh-documents/v3/api/kind_search/all` | body: `Object` | - |

#### `dmv`

*Source:* `defpackage/dmv.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `bh-documents/v2/api/tasks/download` | hdr: `ufs-documents-token: uf60Var.c()`<br>body: `Object` | `ywp` |

#### `ee40`

*Source:* `defpackage/ee40.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `bh-documents/v2/api/async/mail` | hdr: `ufs-documents-token: uf60Var.c()` | `ma60` |

#### `hg60`

*Source:* `defpackage/hg60.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `bh-documents/v2/api/tasks/display` | hdr: `ufs-documents-token: uf60Var2.c()`<br>body: `pj40` | `ywp` |

### 5.10 `business-products` (1 endpoint)

#### `m1i0`

*Source:* `defpackage/m1i0.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `business-products/mobile/v1.0/workflow` | query: `cmd` (`String`)<br>query: `name` (`String`)<br>body: `nye` | `h6s1` |

### 5.11 `calendar` (1 endpoint)

#### `pdi1`

*Source:* `defpackage/pdi1.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `calendar/meetings/rest/v1/getActivities` | - | `vjy0` |

### 5.12 `card` (4 endpoints)

#### `a8c`

*Source:* `defpackage/a8c.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `card/ufsszzkk_mb/rest/v2/mobile/insurance/cardholder/check` | - | `eqn0` |
| POST | `card/ufsszzkk_mb/rest/v3/mobile/insurance/cardholder/check` | - | `eqn0` |
| POST | `card/ufsszzkk_mb/rest/v3/mobile/insurance/cardholder/check?execution=migration` | - | `eqn0` |

#### `gov`

*Source:* `defpackage/gov.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `card/v1/mobile/rest/digitalcard/getpan/send` | - | - |

### 5.13 `cardservices` (1 endpoint)

#### `dmv`

*Source:* `defpackage/dmv.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `cardservices/v1/securitycode/show` | body: `Object` | - |

### 5.14 `ch-event-app` (2 endpoints)

#### `gc80`

*Source:* `defpackage/gc80.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `ch-event-app/v1/creditFraud` | query: `source` (`String`)<br>query: `destination` (`String`) | `lc80` |

#### `zx70`

*Source:* `defpackage/zx70.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `ch-event-app/v4/rest/getEvents` | query: `source` (`String`)<br>hdr: `timezone: (String) pro0Var.f` | `lc80` |

### 5.15 `contact-screen` (1 endpoint)

#### `t6k1`

*Source:* `defpackage/t6k1.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/contact-screen/api/v1/mobile/configuration` | body: `tjk1` | `fjk1` |

### 5.16 `credit-cards` (2 endpoints)

#### `mtu`

*Source:* `defpackage/mtu.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/credit-cards/product-showcase/v1/mobile/banking/product/ccard/select-ccard-product/v2/getAvailableProducts` | - | - |
| POST | `/credit-cards/product-showcase/v1/mobile/banking/product/ccard/select-ccard-product/checkCreditCardAvailability` | - | - |

### 5.17 `credit-cards-promo` (4 endpoints)

#### `rev`

*Source:* `defpackage/rev.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/credit-cards-promo/v1/promo/efs/getPromosList` | - | - |
| POST | `/credit-cards-promo/v1/promo/efs/getPromosList` | - | `v7d` |
| POST | `/credit-cards-promo/v1/promo/efs/getPromosList` | - | `v7d` |
| POST | `/credit-cards-promo/v1/promo/efs/getPromosList` | - | `wv10` |

### 5.18 `credit_cards_transfer_mp` (3 endpoints)

#### `u6t0`

*Source:* `defpackage/u6t0.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/credit_cards_transfer_mp/rest/v1/getPurchaseList` | body: `w180` | `x180` |
| POST | `/credit_cards_transfer_mp/rest/v1/getPurchaseList` | - | - |

#### `bj`

*Source:* `defpackage/bj.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/credit_cards_transfer_mp/rest/v1/showEntryPoint/history` | - | - |

### 5.19 `credithistory-app` (2 endpoints)

#### `gc80`

*Source:* `defpackage/gc80.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `credithistory-app/v3/rest/getHistory` | query: `screen` (`String`) | `lc80` |

#### `s8q`

*Source:* `defpackage/s8q.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `credithistory-app/v1/rest/getRating` | - | `g7v` |

### 5.20 `cs-edu-mb` (1 endpoint)

#### `oca0`

*Source:* `defpackage/oca0.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/cs-edu-mb/v1/fp-is-data` | hdr: `Priority: z ? "high" : "basic"` | `uca0` |

### 5.21 `cs-settings-mb` (1 endpoint)

#### `vg22`

*Source:* `defpackage/vg22.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/cs-settings-mb/thirdPartyPowerOfAttorney/restriction/view` | - | `xg22` |

### 5.22 `difi` (4 endpoints)

#### `gc40`

*Source:* `defpackage/gc40.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/difi/v1/banking/products/assets/details` | - | `xc6` |
| POST | `/difi/v2/banking/products/assets/details` | - | `oc6` |
| GET | `/difi/v2/banking/products/wallets/list` | - | `m7k2` |

#### `bj30`

*Source:* `defpackage/bj30.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/difi/v1/showcase/product/asset` | query: `identifier` (`String`) | `mj30` |

### 5.23 `digital-ruble` (56 endpoints)

#### `u140`

*Source:* `defpackage/u140.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/digital-ruble/acc-operation-history/v1/api/mobile/operation-history/request/get/detail-history-operation` | - | - |
| POST | `/digital-ruble/acc-operation-history/v1/api/mobile/operation-history/request/get/detail-screen-balance` | - | - |
| POST | `/digital-ruble/acc-operation-history/v1/api/mobile/operation-history/request/get/encrypted-envelope` | - | - |
| POST | `/digital-ruble/acc-operation-history/v1/api/mobile/operation-history/request/get/history/items` | - | - |
| POST | `/digital-ruble/acc-operation-history/v1/api/mobile/operation-history/request/get/main/header` | - | - |
| POST | `/digital-ruble/acc-operation-history/v1/api/mobile/operation-history/request/get/operation` | - | - |
| POST | `/digital-ruble/acc-operation-history/v1/api/mobile/operation-history/request/get/sync-operation-history` | - | - |
| POST | `/digital-ruble/acc-operation-history/v1/api/mobile/operation-history/request/get/detail-history-operation` | - | - |
| POST | `/digital-ruble/acc-operation-history/v1/api/mobile/operation-history/request/get/detail-screen-balance` | - | - |
| POST | `/digital-ruble/acc-operation-history/v1/api/mobile/operation-history/request/get/encrypted-envelope` | - | - |
| POST | `/digital-ruble/acc-operation-history/v1/api/mobile/operation-history/request/get/history/items` | - | - |
| POST | `/digital-ruble/acc-operation-history/v1/api/mobile/operation-history/request/get/main/header` | - | - |
| POST | `/digital-ruble/acc-operation-history/v1/api/mobile/operation-history/request/get/operation` | - | - |
| POST | `/digital-ruble/acc-operation-history/v1/api/mobile/operation-history/request/get/sync-operation-history` | - | - |
| POST | `/digital-ruble/acc-operation-history/v1/api/mobile/operation-history/request/get/detail-history-operation` | - | - |
| POST | `/digital-ruble/acc-operation-history/v1/api/mobile/operation-history/request/get/detail-screen-balance` | - | - |
| POST | `/digital-ruble/acc-operation-history/v1/api/mobile/operation-history/request/get/encrypted-envelope` | - | - |
| POST | `/digital-ruble/acc-operation-history/v1/api/mobile/operation-history/request/get/history/items` | - | - |
| POST | `/digital-ruble/acc-operation-history/v1/api/mobile/operation-history/request/get/main/header` | - | - |
| POST | `/digital-ruble/acc-operation-history/v1/api/mobile/operation-history/request/get/operation` | - | - |
| POST | `/digital-ruble/acc-operation-history/v1/api/mobile/operation-history/request/get/sync-operation-history` | - | - |
| POST | `/digital-ruble/acc-operation-history/v1/api/mobile/operation-history/request/get/detail-history-operation` | - | - |
| POST | `/digital-ruble/acc-operation-history/v1/api/mobile/operation-history/request/get/detail-screen-balance` | - | - |
| POST | `/digital-ruble/acc-operation-history/v1/api/mobile/operation-history/request/get/encrypted-envelope` | - | - |
| POST | `/digital-ruble/acc-operation-history/v1/api/mobile/operation-history/request/get/history/items` | - | - |
| POST | `/digital-ruble/acc-operation-history/v1/api/mobile/operation-history/request/get/main/header` | - | - |
| POST | `/digital-ruble/acc-operation-history/v1/api/mobile/operation-history/request/get/operation` | - | - |
| POST | `/digital-ruble/acc-operation-history/v1/api/mobile/operation-history/request/get/sync-operation-history` | - | - |
| POST | `/digital-ruble/acc-operation-history/v1/api/mobile/operation-history/request/get/detail-history-operation` | - | - |
| POST | `/digital-ruble/acc-operation-history/v1/api/mobile/operation-history/request/get/detail-screen-balance` | - | - |
| POST | `/digital-ruble/acc-operation-history/v1/api/mobile/operation-history/request/get/encrypted-envelope` | - | - |
| POST | `/digital-ruble/acc-operation-history/v1/api/mobile/operation-history/request/get/history/items` | - | - |
| POST | `/digital-ruble/acc-operation-history/v1/api/mobile/operation-history/request/get/main/header` | - | - |
| POST | `/digital-ruble/acc-operation-history/v1/api/mobile/operation-history/request/get/operation` | - | - |
| POST | `/digital-ruble/acc-operation-history/v1/api/mobile/operation-history/request/get/sync-operation-history` | - | - |
| GET | `/digital-ruble/acc-operation-history/v1/api/mobile/operation-history/request/get/detail-history-operation` | - | - |
| GET | `/digital-ruble/acc-operation-history/v1/api/mobile/operation-history/request/get/detail-screen-balance` | - | - |
| GET | `/digital-ruble/acc-operation-history/v1/api/mobile/operation-history/request/get/encrypted-envelope` | - | - |
| GET | `/digital-ruble/acc-operation-history/v1/api/mobile/operation-history/request/get/history/items` | - | - |
| GET | `/digital-ruble/acc-operation-history/v1/api/mobile/operation-history/request/get/main/header` | - | - |
| GET | `/digital-ruble/acc-operation-history/v1/api/mobile/operation-history/request/get/operation` | - | - |
| GET | `/digital-ruble/acc-operation-history/v1/api/mobile/operation-history/request/get/sync-operation-history` | - | - |
| POST | `/digital-ruble/acc-operation-history/v1/api/mobile/operation-history/request/get/detail-history-operation` | - | - |
| POST | `/digital-ruble/acc-operation-history/v1/api/mobile/operation-history/request/get/detail-screen-balance` | - | - |
| POST | `/digital-ruble/acc-operation-history/v1/api/mobile/operation-history/request/get/encrypted-envelope` | - | - |
| POST | `/digital-ruble/acc-operation-history/v1/api/mobile/operation-history/request/get/history/items` | - | - |
| POST | `/digital-ruble/acc-operation-history/v1/api/mobile/operation-history/request/get/main/header` | - | - |
| POST | `/digital-ruble/acc-operation-history/v1/api/mobile/operation-history/request/get/operation` | - | - |
| POST | `/digital-ruble/acc-operation-history/v1/api/mobile/operation-history/request/get/sync-operation-history` | - | - |

#### `mw30`

*Source:* `defpackage/mw30.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/digital-ruble/acc-details-management/v1/api/mobile/account/details/change/request/get/change-data` | - | - |
| POST | `/digital-ruble/acc-details-management/v1/api/mobile/account/details/change/request/get/encrypted-envelope` | - | - |
| POST | `/digital-ruble/acc-details-management/v1/api/mobile/account/details/change/request/get/change-data` | - | - |
| POST | `/digital-ruble/acc-details-management/v1/api/mobile/account/details/change/request/get/encrypted-envelope` | - | - |

#### `lu30`

*Source:* `defpackage/lu30.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `digital-ruble/v1/api/mobile/account/certificate/request/get/active/certs` | body: `Object` | - |

#### `nr30`

*Source:* `defpackage/nr30.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/digital-ruble/acc-balance-management/v1/api/balance/arrestList` | - | - |

#### `pce`

*Source:* `defpackage/pce.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `digital-ruble/v1/api/mobile/account/certificate/request/get/list` | - | `ev30` |

### 5.24 `disable` (1 endpoint)

#### `dmv`

*Source:* `defpackage/dmv.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/disable` | hdr: `ufs-rest-id: uuid`<br>body: `Object` | `m130` |

### 5.25 `efs_ukofl_crm_premierservice` (2 endpoints)

#### `k7i1`

*Source:* `defpackage/k7i1.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `efs_ukofl_crm_premierservice/rest/v1/client/changeTeam` | - | - |

#### `tr91`

*Source:* `defpackage/tr91.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `efs_ukofl_crm_premierservice/rest/v1/manager/getManagerInfo` | hdr: `SdkData: ((opk0) this.d).getUid()` | `i9i1` |

### 5.26 `ima` (2 endpoints)

#### `le2`

*Source:* `defpackage/le2.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `ima/v1/mb/cards/rename` | body: `mnl0` | `nnl0` |

#### `me2`

*Source:* `defpackage/me2.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `ima/v1/mb/cards` | body: `pnl0` | `qnl0` |

### 5.27 `invest` (4 endpoints)

#### `dqj1`

*Source:* `defpackage/dqj1.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/invest/pifinfo/v2.0/mobile/banking/products/investments/contract/details` | hdr: `Accept: p511.APPLICATION_JSON.toString()` | `gqj1` |
| POST | `/invest/pifinfo/v2.0/mobile/banking/products/investments/product/charts` | hdr: `Accept: p511.APPLICATION_JSON.toString()` | `acu` |

#### `hq70`

*Source:* `defpackage/hq70.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `invest/etfinfo/v1/mobile/product/details` | hdr: `Accept: p511.APPLICATION_JSON.toString()` | `gra0` |

#### `k6c`

*Source:* `defpackage/k6c.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/invest/registrationnszh-mass-mobile/v3/banking/products/massnszh/calculator/estimate` | hdr: `Content-Type: p511.APPLICATION_JSON.getName()`<br>body: `Object` | `yw31` |

### 5.28 `lifecycle-web` (1 endpoint)

#### `t6k1`

*Source:* `defpackage/t6k1.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `lifecycle-web/mob/v1/getLifeCycle` | body: `y590` | `z590` |

### 5.29 `list` (1 endpoint)

#### `ew10`

*Source:* `defpackage/ew10.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/list` | hdr: `ufs-rest-id: uuid` | `m130` |

### 5.30 `main-screen` (3 endpoints)

#### `obk1`

*Source:* `defpackage/obk1.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `main-screen/rest/v2/mobile/personalizationSettings/update` | body: `Object` | `qbk1` |
| POST | `main-screen/rest/v1/mobile/personalizationSettings/update` | hdr: `Content-Type: p511.APPLICATION_JSON.getName()`<br>body: `Object` | `qbk1` |

#### `he12`

*Source:* `defpackage/he12.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `main-screen/rest/v1/mobile/personalizationClientAppSettings/update` | - | `je12` |

### 5.31 `managertpu-ufs` (3 endpoints)

#### `ad61`

*Source:* `defpackage/ad61.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/managertpu-ufs/v1/changeTPSState` | body: `ixe2` | `jxe2` |

#### `ni61`

*Source:* `defpackage/ni61.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/managertpu-ufs/v1/sendSecurityToken` | body: `ymh2` | `zmh2` |

#### `xxe2`

*Source:* `defpackage/xxe2.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/managertpu-ufs/v1/getTPSState` | body: `yxe2` | `zxe2` |

### 5.32 `mbperson` (5 endpoints)

#### `t711`

*Source:* `defpackage/t711.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `mbperson/ufsapi/mobile/v1/card/phone/update` | body: `vti` | `wti` |
| POST | `mbperson/ufsapi/mobile/v1/product/list` | body: `y8k1` | `z8k1` |
| POST | `mbperson/ufsapi/mobile/v1/deposit/phone/update` | body: `ga20` | `ha20` |
| POST | `mbperson/ufsapi/mobile/v1/deposit/phone/update` | body: `ga20` | `ha20` |

#### `g7c`

*Source:* `defpackage/g7c.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `mbperson/ufsapi/mobile/v1/profile/update` | body: `apk1` | `cpk1` |

### 5.33 `messenger` (14 endpoints)

#### `kyt0`

*Source:* `defpackage/kyt0.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/channel/v1/like_messages` | - | `wvs0` |
| POST | `/api/channel/v1/show_liked_messages` | - | `ys52` |

#### `vdv`

*Source:* `defpackage/vdv.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/payment/v3/crowdfunding/agreement/accept` | - | `hp01` |
| POST | `/api/payment/v3/crowdfunding/agreement/check` | - | `agv` |

#### `alb0`

*Source:* `defpackage/alb0.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/device/ll/getUrlImage` | - | - |

#### `bt01`

*Source:* `defpackage/bt01.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/payments/history/v1/get_payments_in_conversation` | - | `kmc1` |

#### `d4s`

*Source:* `defpackage/d4s.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/profile/create_conversation` | - | - |

#### `gfs`

*Source:* `defpackage/gfs.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/profile/get_conversation_info` | - | `hfs` |

#### `hsf0`

*Source:* `defpackage/hsf0.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/main/page/get_event_data` | - | `wwa0` |

#### `le2`

*Source:* `defpackage/le2.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/profile/unmute_conversation` | - | `bqg2` |

#### `ljt0`

*Source:* `defpackage/ljt0.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/main/page/get_conversation_by_id` | - | - |

#### `m2r`

*Source:* `defpackage/m2r.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/profile/remove_conversation` | - | - |

#### `n980`

*Source:* `defpackage/n980.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/preauth/login` | hdr: `Rq-Uid: str` | - |

#### `ws4`

*Source:* `defpackage/ws4.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/profile/mute_conversation` | - | `zu21` |

### 5.34 `myoperations-app` (6 endpoints)

#### `d2q1`

*Source:* `defpackage/d2q1.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| DELETE | `myoperations-app/v1.0/api/v1/items/{b2q1Var.getType()}/{b2q1Var.getId()}` | - | `c2q1` |

#### `dmu1`

*Source:* `defpackage/dmu1.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/myoperations-app/v1.0/api/v1/phones/my` | - | `k3f2` |

#### `fif2`

*Source:* `defpackage/fif2.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/myoperations-app/v1.0/api/v1/phones/my` | - | `l3f2` |

#### `iw`

*Source:* `defpackage/iw.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `myoperations-app/v1.0/api/v1/basket/bills` | query: `billsBasketType` (`String`) | `dzb` |

#### `jwf0`

*Source:* `defpackage/jwf0.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `myoperations-app/v1.0/api/v1/operations` | query: `filters` (`String`) | `f791` |

#### `wv8`

*Source:* `defpackage/wv8.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| DELETE | `/myoperations-app/v1.0/api/v1/bills/removing` | query: `billUid` (`String`)<br>query: `from` (`String`)<br>query: `itemType` (`String`)<br>query: `itemId` (`String`)<br>query: `isHidePermanently` (`boolean`) | `av10` |

### 5.35 `openbanking` (1 endpoint)

#### `fa90`

*Source:* `defpackage/fa90.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/openbanking/v3/mobile/add-ob-promo` | - | `k1l1` |

### 5.36 `payment` (9 endpoints)

#### `zui2`

*Source:* `defpackage/zui2.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `payment/government/v1/trafficfines/car/getPaymentsProfile` | - | `nui2` |
| POST | `payment/government/v1/trafficfines/car/getPaymentsProfileSectionContent` | - | - |
| POST | `payment/government/v1/trafficfines/car/paymentsProfileSubscriptionChange` | - | `sui2` |

#### `g7c`

*Source:* `defpackage/g7c.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `payment/government/v1/trafficfines/car/getPaymentsSectionWithBills` | body: `kbd0` | `lbd0` |
| POST | `payment/government/v1/trafficfines/car/getPaymentsSectionWithBills` | - | `lxf0` |

#### `duc1`

*Source:* `defpackage/duc1.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/payment/government/v1/education/changeSubscriptionPaymentCard` | - | `udd1` |

#### `euc1`

*Source:* `defpackage/euc1.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/payment/government/v1/education/deletingPaymentCard` | - | `kzc1` |

#### `fuc1`

*Source:* `defpackage/fuc1.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/payment/government/v1/education/getPaymentsSection` | - | `i0d1` |

#### `p6`

*Source:* `defpackage/p6.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/payment/government/v1/education/getRecommendedPaymentCard` | - | `y8p1` |

### 5.37 `payments` (2 endpoints)

#### `p6`

*Source:* `defpackage/p6.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/payments/ufs/payments-debt-web/getRetributionsItems` | body: `nzf0` | `ozf0` |

#### `y620`

*Source:* `defpackage/y620.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `payments/banking/products/psp/mobile-counters-v2/subscription/rest/getStatusAndUrl` | body: `dn30` | `en30` |

### 5.38 `paymentscreen` (6 endpoints)

#### `lfd1`

*Source:* `defpackage/lfd1.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `paymentscreen/v1/mobile/section/meta` | - | `lsx1` |
| POST | `paymentscreen/v2/mobile/section/meta` | - | `psx1` |
| POST | `paymentscreen/v1/mobile/section/meta/filtered` | - | `lsx1` |
| POST | `paymentscreen/v2/mobile/section/meta/filtered` | - | `psx1` |

#### `hte1`

*Source:* `defpackage/hte1.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `paymentscreen/v1/personalSettings/reset` | - | `mpq1` |

#### `yte1`

*Source:* `defpackage/yte1.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `paymentscreen/v1/personalSettings/set` | body: `vz02` | `a012` |

### 5.39 `pcn` (15 endpoints)

#### `cyk`

*Source:* `defpackage/cyk.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/pcn/v1.0.1-SNAPSHOT/ufs/payments-cat-navi/findRegionListNavMobile` | - | `tyf0` |
| POST | `/pcn/v1.0.1-SNAPSHOT/ufs/payments-cat-navi/regionListSearchMobile` | - | `hyw1` |
| POST | `/pcn/v1.0.1-SNAPSHOT/ufs/payments-cat-navi/updateClientRegionMobile` | - | `sjh2` |

#### `ea90`

*Source:* `defpackage/ea90.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `pcn/v1.0.1-SNAPSHOT/ufs/payments-cat-navi/catalogOrgSearchMobile` | - | `na90` |

#### `emj`

*Source:* `defpackage/emj.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/pcn/v1.0.1-SNAPSHOT/ufs/payments-cat-navi/findOrganizationServicesMobile` | - | `yq91` |

#### `ez82`

*Source:* `defpackage/ez82.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/pcn/v1.0.1-SNAPSHOT/ufs/payments-cat-navi/findCatalogGroupsMobile` | - | `tmb1` |

#### `fa90`

*Source:* `defpackage/fa90.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `pcn/v1.0.1-SNAPSHOT/ufs/payments-cat-navi-smart/catalogOrgSearchSmart` | - | `na90` |

#### `fz82`

*Source:* `defpackage/fz82.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/pcn/v1.0.1-SNAPSHOT/ufs/payments-cat-navi/findOrganizationsCatalogGroupMobile` | - | `hom` |

#### `gz82`

*Source:* `defpackage/gz82.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/pcn/v1.0.1-SNAPSHOT/ufs/payments-cat-navi/findOrganizationsCatalogGroupMobile` | - | `hom` |

#### `iz82`

*Source:* `defpackage/iz82.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/pcn/v1.0.1-SNAPSHOT/ufs/payments-cat-navi/catalogFilterGroupList` | - | `v2d0` |

#### `jz82`

*Source:* `defpackage/jz82.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/pcn/v1.0.1-SNAPSHOT/ufs/payments-cat-navi/getMetaCatalogFilters` | - | `k4d0` |

#### `nz82`

*Source:* `defpackage/nz82.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/pcn/v1.0.1-SNAPSHOT/ufs/payments-cat-navi/findCatalogGroupsMobile` | - | `tmb1` |

#### `o380`

*Source:* `defpackage/o380.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `pcn/v1.0.1-SNAPSHOT/ufs/payments-cat-navi/findCatalogContentMobile` | - | `b480` |

#### `oz82`

*Source:* `defpackage/oz82.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/pcn/v1.0.1-SNAPSHOT/ufs/payments-cat-navi/catalogOrgSearchMobile` | - | `ryw1` |

#### `pz82`

*Source:* `defpackage/pz82.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/pcn/v1.0.1-SNAPSHOT/ufs/payments-cat-navi/catalogOrgSearchMobile` | - | `ryw1` |

### 5.40 `person-credit-mb` (1 endpoint)

#### `lth`

*Source:* `defpackage/lth.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `person-credit-mb/v1/mobile/Banking/Products/Loans/CarLoans/Application/SberSearch` | body: `xsh` | `gth` |

### 5.41 `person-profile-ib` (5 endpoints)

#### `s12`

*Source:* `defpackage/s12.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `person-profile-ib/v3.0/mobile/profileAddresses/update` | body: `heh2` | `u22` |
| GET | `person-profile-ib/v3.0/mobile/{str19}` | query: `year` (`String`)<br>query: `category` (`String`)<br>query: `brand` (`String`)<br>query: `model` (`String`) | `eh11` |

#### `rg32`

*Source:* `defpackage/rg32.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `person-profile-ib/v3.0/mobile/{str2}` | query: `year` (`String`)<br>query: `category` (`String`)<br>query: `brand` (`String`) | `sg11` |

#### `tif0`

*Source:* `defpackage/tif0.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `person-profile-ib/v3.0/mobile/gosuslugi/rest/ready` | - | `h6s1` |

#### `ug32`

*Source:* `defpackage/ug32.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `person-profile-ib/v3.0/mobile/{str}` | query: `year` (`String`)<br>query: `category` (`String`) | `x9e` |

### 5.42 `person-profile-tm` (4 endpoints)

#### `wv8`

*Source:* `defpackage/wv8.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `person-profile-tm/rest/v1.0/data/video-report` | query: `videoId` (`String`) | - |
| GET | `person-profile-tm/rest/v1.0/data/video-report` | query: `videoId` (`String`) | `ox8` |

#### `g7c`

*Source:* `defpackage/g7c.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `person-profile-tm/rest/v1.0/generate/video-report` | query: `periodId` (`String`) | - |

#### `pdi1`

*Source:* `defpackage/pdi1.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `person-profile-tm/rest/v1.0/getManagerInfo` | - | `ykt1` |

### 5.43 `personal-finance` (4 endpoints)

#### `qsl1`

*Source:* `defpackage/qsl1.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/personal-finance/pfmassets/v2/mobile/product/history/aggregate` | - | `fsl1` |
| POST | `/personal-finance/pfmassets/v2/mobile/product/history/details` | - | `zrl1` |

#### `g311`

*Source:* `defpackage/g311.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `personal-finance/calendar/v2/event/list` | body: `ab41` | `bb41` |

#### `ulj1`

*Source:* `defpackage/ulj1.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/personal-finance/pfmassets/v1/mobile/totalfundsinfo` | - | `xlm1` |

### 5.44 `pfm` (2 endpoints)

#### `yiq1`

*Source:* `defpackage/yiq1.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `pfm/score/section?section=EXPENSES&source=external` | - | `glc0` |
| POST | `pfm/score/section?section=SAVINGS&source=external` | - | `glc0` |

### 5.45 `pfm-pfp-mb` (2 endpoints)

#### `apy0`

*Source:* `defpackage/apy0.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/pfm-pfp-mb/v1/person/manager-recommendation` | - | - |
| POST | `/pfm-pfp-mb/v2/person/manager-recommendation` | - | - |

### 5.46 `pfmscore` (15 endpoints)

#### `j1y0`

*Source:* `defpackage/j1y0.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `pfmscore/savings/v1/settings/save` | - | `i7w1` |
| GET | `pfmscore/score/v9/main` | query: `refresh` (`boolean`) | `f1y0` |
| GET | `pfmscore/savings/v2/settings` | - | `x6w1` |

#### `p480`

*Source:* `defpackage/p480.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `pfmscore/savings/v1/settings/save` | - | `i7w1` |
| GET | `pfmscore/savings/v3/settings` | - | `x6w1` |

#### `b1y0`

*Source:* `defpackage/b1y0.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `pfmscore/score/v5/entries` | query: `section` (`String`)<br>query: `refresh` (`boolean`) | `e2w1` |

#### `c1y0`

*Source:* `defpackage/c1y0.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `pfmscore/score/v11/main` | query: `refresh` (`boolean`) | `a1y0` |

#### `fit1`

*Source:* `defpackage/fit1.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `pfmscore/score/v3/entries` | query: `section` (`String`)<br>query: `refresh` (`boolean`) | `t2w1` |

#### `h8w1`

*Source:* `defpackage/h8w1.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `pfmscore/score/v5/score-section` | query: `section` (`String`)<br>query: `source` (`String`)<br>query: `refresh` (`boolean`) | `x7w1` |

#### `hux1`

*Source:* `defpackage/hux1.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `pfmscore/sections/v1/settings` | - | `otx1` |

#### `hwf0`

*Source:* `defpackage/hwf0.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `pfmscore/score/v8/main` | query: `refresh` (`boolean`) | `f1y0` |

#### `i8w1`

*Source:* `defpackage/i8w1.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `pfmscore/score/v6/score-section` | query: `section` (`String`)<br>query: `source` (`String`)<br>query: `refresh` (`boolean`) | `x7w1` |

#### `jux1`

*Source:* `defpackage/jux1.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `pfmscore/sections/v1/settings/save` | - | `oux1` |

#### `w0y0`

*Source:* `defpackage/w0y0.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `pfmscore/score/v4/entries` | query: `section` (`String`)<br>query: `refresh` (`boolean`) | `e2w1` |

#### `x0y0`

*Source:* `defpackage/x0y0.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `pfmscore/score/v10/main` | query: `refresh` (`boolean`) | `v0y0` |

### 5.47 `pfpv_alf_mb` (17 endpoints)

#### `pvs`

*Source:* `defpackage/pvs.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `pfpv_alf_mb/v2.10/categories` | - | `s480` |
| PUT | `pfpv_alf_mb/v2.10/categories` | - | `s480` |
| DELETE | `pfpv_alf_mb/v2.10/alf/filters/delete` | query: `filterId` (`String`)<br>query: `openBankingFilter` (`String`) | `md90` |
| GET | `pfpv_alf_mb/v2.10/alf/filters` | query: `filterType` (`String`)<br>query: `openBankingFilter` (`String`) | `md90` |

#### `zg70`

*Source:* `defpackage/zg70.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| DELETE | `pfpv_alf_mb/v2.00/operations` | query: `id` (`String`) | `j6a` |
| GET | `pfpv_alf_mb/v2.10/categories` | query: `incomeType` (`String`)<br>query: `onlyRequired` (`boolean`) | `o480` |
| DELETE | `pfpv_alf_mb/v2.00/categories` | query: `id` (`String`) | `j6a` |
| PUT | `pfpv_alf_mb/v2.10/alf/filters/update` | body: `gd90` | `md90` |

#### `sz1`

*Source:* `defpackage/sz1.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `pfpv_alf_mb/v2.00/operations` | - | `tz81` |
| PUT | `pfpv_alf_mb/v2.00/operations/category` | - | `tz81` |
| GET | `pfpv_alf_mb/v2.20/operations/details` | query: `from` (`String`)<br>query: `to` (`String`)<br>query: `uohId` (`String`)<br>query: `income` (`boolean`)<br>query: `showCardOperations` (`boolean`)<br>query: `showManualOperations` (`boolean`)<br>query: `showAccountOperations` (`boolean`)<br>query: `showBonusOperations` (`boolean`)<br>query: `openBankingFilter` (`String`) | `g291` |

#### `yqg1`

*Source:* `defpackage/yqg1.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `pfpv_alf_mb/v2.00/budgets/categories` | body: `pp62` | `b590` |
| POST | `pfpv_alf_mb/v2.10/budgets` | body: `a3t1` | `arg1` |

#### `e580`

*Source:* `defpackage/e580.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `pfpv_alf_mb/v1.00/alf/config` | query: `includeFeatureOptions` (`boolean`)<br>query: `includeAssistantWidget` (`boolean`)<br>query: `includeMyDayWidget` (`boolean`) | `f580` |

#### `u6t0`

*Source:* `defpackage/u6t0.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `pfpv_alf_mb/v1.00/alf/amounts` | - | `ho3` |

#### `wqg1`

*Source:* `defpackage/wqg1.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| DELETE | `pfpv_alf_mb/v2.00/budgets/categories` | query: `categoryId` (`String`) | `j6a` |

#### `xqg1`

*Source:* `defpackage/xqg1.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| DELETE | `pfpv_alf_mb/v2.10/budgets` | query: `timeZone` (`String`) | `j6a` |

### 5.48 `pfpv_manual_assets` (1 endpoint)

#### `z2h1`

*Source:* `defpackage/z2h1.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/pfpv_manual_assets/v1/banking/products/pfm/privateAsset/objectsListCard` | - | `k3h1` |

### 5.49 `pletterofcredit` (2 endpoints)

#### `l5v`

*Source:* `defpackage/l5v.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `pletterofcredit/v1/get-lc-details` | query: `documentId` (`String`) | `f5v` |
| POST | `pletterofcredit/v1/products/individuallc/list` | body: `Object` | `z5v` |

### 5.50 `ppension` (3 endpoints)

#### `lso0`

*Source:* `defpackage/lso0.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/ppension/pension-card-mobile/v1/banking/products/ipp/ipp-contract-list` | - | `pso0` |
| GET | `/ppension/pension-card-mobile/v1/banking/products/pds/pds-contract-list` | - | `pso0` |
| GET | `/ppension/pension-card-mobile/v1/relative/relative-contract-list` | - | `pso0` |

### 5.51 `profile-page` (1 endpoint)

#### `nnu1`

*Source:* `defpackage/nnu1.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/profile-page/rest/v1/mobile/profile/settings` | body: `Object` | `qb12` |

### 5.52 `profiles-app` (20 endpoints)

#### `dbk1`

*Source:* `defpackage/dbk1.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `profiles-app/v1.0/api/v1/providers/{m9constructorimpl}` | - | `pxf0` |
| GET | `profiles-app/v1.0/api/v1/organizations/{((String) obj)}/items` | - | `vad0` |
| GET | `profiles-app/v1.0/api/v1/providers/{((rxf0.b) obj).getId()}/items` | - | `sxf0` |
| GET | `profiles-app/v1.0/api/v1/profiles/{aVar.getId()}/items` | query: `billsType` (`String`) | `sxf0` |

#### `cp1`

*Source:* `defpackage/cp1.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `profiles-app/v1.0/api/v2/profiles/{((ap1.a) ap1Var).getProfileId()}/items/recommend` | - | `bp1` |
| POST | `profiles-app/v1.0/api/v1/providers/items/requisites` | - | `bp1` |
| POST | `profiles-app/v1.0/api/v1/profiles/{((ap1.b) ap1Var).getProfileId()}/items/requisites` | - | `bp1` |

#### `p6`

*Source:* `defpackage/p6.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| PUT | `/profiles-app/v1.0/api/v1/subscriptions/payment-items` | - | `dpb2` |
| PUT | `/profiles-app/v1.0/api/v1/subscriptions/paymentItem` | - | `dpb2` |
| PUT | `/profiles-app/v1.0/api/v1/subscriptions/profile` | - | `dpb2` |

#### `g7c`

*Source:* `defpackage/g7c.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/profiles-app/v1.0/api/v1/profiles/{str}/items?billsType=all` | - | `wtb` |
| GET | `/profiles-app/v1.0/api/v1/objects/{str}/mapped-home-profile` | - | `f571` |

#### `dkc0`

*Source:* `defpackage/dkc0.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/profiles-app/v1.0/api/v1/objects/{e571Var.getObjectID()}/mapped-home-profile` | - | `g571` |

#### `g311`

*Source:* `defpackage/g311.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| PUT | `profiles-app/v1.0/api/v1/items/{j6q1Var.getId()}/renaming` | - | `k6q1` |

#### `gw72`

*Source:* `defpackage/gw72.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/profiles-app/v1.0/api/v1/subscriptions` | - | `nla2` |

#### `j3q1`

*Source:* `defpackage/j3q1.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| DELETE | `profiles-app/v1.0/api/v1/profiles/items/{f3q1Var.getId()}` | query: `profileId` (`String`)<br>query: `providerId` (`String`) | `g3q1` |

#### `o0g0`

*Source:* `defpackage/o0g0.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `profiles-app/v1.0/api/v2/services/{str}/requisites` | - | `q0g0` |

#### `r52`

*Source:* `defpackage/r52.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `profiles-app/v1.0/api/v1/subscriptions/info` | query: `subscriptionId` (`String`)<br>query: `providerId` (`String`) | `o52` |

#### `vvb0`

*Source:* `defpackage/vvb0.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/profiles-app/v1.0/api/v1/organizations/{str2}` | - | `ixf0` |

#### `wv8`

*Source:* `defpackage/wv8.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/profiles-app/v1.0/api/v1/items/{bzf0Var.getId()}/requisites` | - | `czf0` |

### 5.53 `safeboxmb` (1 endpoint)

#### `nks1`

*Source:* `defpackage/nks1.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `safeboxmb/rest/v1/safes` | - | `pks1` |

### 5.54 `salary` (2 endpoints)

#### `gtr0`

*Source:* `defpackage/gtr0.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `salary/lk/v1/mobile/mainPage/likeSalary` | - | `gxs0` |
| GET | `salary/lk/v1/mobile/mainPage/likeSalaryWidget/cta` | - | `sys0` |

### 5.55 `savings` (1 endpoint)

#### `o100`

*Source:* `defpackage/o100.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `savings/rest/v5/mobile/sections` | - | - |

### 5.56 `sberkids-prnt` (3 endpoints)

#### `teg1`

*Source:* `defpackage/teg1.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `sberkids-prnt/v1/api/parent/kids/piggybank/detail/get` | body: `ieg1` | `jeg1` |
| POST | `sberkids-prnt/v1/api/parent/kids/piggybank/list/get` | body: `veg1` | `weg1` |

#### `pke1`

*Source:* `defpackage/pke1.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `sberkids-prnt/v1/api/parent/kids/piggybank/renewal` | - | `cfg1` |

### 5.57 `selfcollection` (2 endpoints)

#### `a0a1`

*Source:* `defpackage/a0a1.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `selfcollection/api/v1/products/info` | - | - |

#### `bbp`

*Source:* `defpackage/bbp.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `selfcollection/api/v1/products/info/stage` | - | - |

### 5.58 `sm-uko` (3 endpoints)

#### `a`

*Source:* `ru/sberbank/mobile/core/efs/net/session/renew/a.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `sm-uko/v1/session/check` | body: `Object` | `u480` |

#### `dd90`

*Source:* `defpackage/dd90.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/sm-uko/v3/mobile/session/notification` | body: `Object` | `cd90` |

#### `v2d1`

*Source:* `defpackage/v2d1.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `sm-uko/v3/session/logout` | - | `pun1` |

### 5.59 `transfer-settings` (1 endpoint)

#### `zg70`

*Source:* `defpackage/zg70.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| DELETE | `/transfer-settings/v1/templates/delete` | query: `id` (`String`) | `ye90` |

### 5.60 `ufs-bro-agreement-service` (18 endpoints)

#### `ddh1`

*Source:* `defpackage/ddh1.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `ufs-bro-agreement-service/v1/mobile/rest/v1.0/agreement/info` | - | `hcj` |
| POST | `ufs-bro-agreement-service/v1/mobile/rest/v1.0/refresh` | - | `hcj` |
| POST | `ufs-bro-agreement-service/v1/mobile/rest/v2.0/agreement/info` | - | `hcj` |
| POST | `ufs-bro-agreement-service/v1/mobile/rest/v3.0/agreement/info` | - | `hcj` |
| POST | `ufs-bro-agreement-service/v1/mobile/rest/v1.0/agreement/info` | - | `weh1` |
| POST | `ufs-bro-agreement-service/v1/mobile/rest/v1.0/refresh` | - | `weh1` |
| POST | `ufs-bro-agreement-service/v1/mobile/rest/v2.0/agreement/info` | - | `weh1` |
| POST | `ufs-bro-agreement-service/v1/mobile/rest/v3.0/agreement/info` | - | `weh1` |
| POST | `ufs-bro-agreement-service/v1/mobile/rest/v1.0/agreement/info` | body: `Object` | `ny90` |
| POST | `ufs-bro-agreement-service/v1/mobile/rest/v1.0/refresh` | body: `Object` | `ny90` |
| POST | `ufs-bro-agreement-service/v1/mobile/rest/v2.0/agreement/info` | body: `Object` | `ny90` |
| POST | `ufs-bro-agreement-service/v1/mobile/rest/v3.0/agreement/info` | body: `Object` | `ny90` |

#### `xd6`

*Source:* `defpackage/xd6.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `ufs-bro-agreement-service/v1/mobile/rest/v1.0/asset/info` | - | `jf6` |
| POST | `ufs-bro-agreement-service/v1/mobile/rest/v1.0/refresh` | - | `jf6` |
| POST | `ufs-bro-agreement-service/v1/mobile/rest/v2.0/asset/info` | - | `jf6` |
| POST | `ufs-bro-agreement-service/v1/mobile/rest/v1.0/asset/info` | body: `Object` | `my90` |
| POST | `ufs-bro-agreement-service/v1/mobile/rest/v1.0/refresh` | body: `Object` | `my90` |
| POST | `ufs-bro-agreement-service/v1/mobile/rest/v2.0/asset/info` | body: `Object` | `my90` |

### 5.61 `ufs-bro-copytrade-service` (6 endpoints)

#### `ddh1`

*Source:* `defpackage/ddh1.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `ufs-bro-copytrade-service/v1/mobile/rest/v1.0/strategy/asset/list` | - | `hcj` |
| POST | `ufs-bro-copytrade-service/v1/mobile/rest/v1.0/strategy/info` | - | `hcj` |
| POST | `ufs-bro-copytrade-service/v1/mobile/rest/v1.0/strategy/asset/list` | - | `weh1` |
| POST | `ufs-bro-copytrade-service/v1/mobile/rest/v1.0/strategy/info` | - | `weh1` |
| POST | `ufs-bro-copytrade-service/v1/mobile/rest/v1.0/strategy/asset/list` | body: `Object` | `ny90` |
| POST | `ufs-bro-copytrade-service/v1/mobile/rest/v1.0/strategy/info` | body: `Object` | `ny90` |

### 5.62 `ufs-bro-localbond-service` (5 endpoints)

#### `nf51`

*Source:* `defpackage/nf51.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/ufs-bro-localbond-service/v1/mobile/rest/bondCard/coupons` | body: `OneClickCouponCalendarRequest` | `ya81` |
| POST | `/ufs-bro-localbond-service/v1/mobile/rest/bondCard` | body: `vc81` | `wc81` |

#### `vl71`

*Source:* `defpackage/vl71.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/ufs-bro-localbond-service/v1/mobile/rest/bondCard` | - | - |
| POST | `/ufs-bro-localbond-service/v1/mobile/rest/bondCardV3` | - | - |

#### `zf6`

*Source:* `defpackage/zf6.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/ufs-bro-localbond-service/v1/mobile/rest/bondGraph` | - | - |

### 5.63 `ufs-bro-share-service` (3 endpoints)

#### `pl12`

*Source:* `defpackage/pl12.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/ufs-bro-share-service/v1/mobile/rest/shareCard` | - | `tm12` |
| POST | `/ufs-bro-share-service/v1/mobile/rest/shareCardV2` | - | `tm12` |

#### `hr12`

*Source:* `defpackage/hr12.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/ufs-bro-share-service/v1/mobile/rest/shareGraph` | - | `h6j1` |

### 5.64 `ufs-bro-sharesclub-service` (12 endpoints)

#### `orp1`

*Source:* `defpackage/orp1.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/ufs-bro-sharesclub-service/v1/mobile/rest/v1.0/club/info` | body: `Object` | - |
| POST | `/ufs-bro-sharesclub-service/v1/mobile/rest/v1.0/entrypoint` | body: `Object` | - |
| POST | `/ufs-bro-sharesclub-service/v1/mobile/rest/v1.0/faq` | body: `Object` | - |
| POST | `/ufs-bro-sharesclub-service/v1/mobile/rest/v2.0/entrypoint` | body: `Object` | - |
| POST | `/ufs-bro-sharesclub-service/v1/mobile/rest/v1.0/club/info` | - | - |
| POST | `/ufs-bro-sharesclub-service/v1/mobile/rest/v1.0/entrypoint` | - | - |
| POST | `/ufs-bro-sharesclub-service/v1/mobile/rest/v1.0/faq` | - | - |
| POST | `/ufs-bro-sharesclub-service/v1/mobile/rest/v2.0/entrypoint` | - | - |
| POST | `/ufs-bro-sharesclub-service/v1/mobile/rest/v1.0/club/info` | body: `Object` | - |
| POST | `/ufs-bro-sharesclub-service/v1/mobile/rest/v1.0/entrypoint` | body: `Object` | - |
| POST | `/ufs-bro-sharesclub-service/v1/mobile/rest/v1.0/faq` | body: `Object` | - |
| POST | `/ufs-bro-sharesclub-service/v1/mobile/rest/v2.0/entrypoint` | body: `Object` | - |

### 5.65 `ufs-carddetail` (1 endpoint)

#### `d680`

*Source:* `defpackage/d680.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/ufs-carddetail/rest/cta/v1/corporateinfo` | body: `f680` | `g680` |

### 5.66 `ufs-robo-advising-service` (2 endpoints)

#### `vl71`

*Source:* `defpackage/vl71.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/ufs-robo-advising-service/mobile/v1/rest/v1.0/pro/iir/info` | - | - |
| POST | `/ufs-robo-advising-service/mobile/v1/rest/v1.0/pro/iir/list` | - | - |

### 5.67 `uoh-bh` (2 endpoints)

#### `eu90`

*Source:* `defpackage/eu90.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/uoh-bh/v1/marketing/detail` | - | `q851` |
| POST | `/uoh-bh/v1/notification/detail` | - | `q851` |

### 5.68 `welfare` (12 endpoints)

#### `d4s`

*Source:* `defpackage/d4s.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/welfare/mobile/corp-pension/crg/v3/calc` | body: `Object` | `g4u` |
| POST | `welfare/mobile/corp-pension/v1/calc-savings` | body: `Object` | `g4u` |
| POST | `/welfare/mobile/corp-pension/v1/more-about-program` | body: `Object` | `g4u` |
| GET | `/welfare/mobile/corp-pension/crg/v3/start` | - | `g4u` |
| GET | `welfare/mobile/corp-pension/entry/other` | - | `g4u` |

#### `e4u`

*Source:* `defpackage/e4u.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `welfare/mobile/corp-pension/v6/cpp-entry_point` | - | `g4u` |
| GET | `welfare/mobile/corp-pension/v5/cpp-entry_point` | - | `g4u` |
| GET | `welfare/mobile/corp-pension/v7/cpp-showcase` | - | `g4u` |
| GET | `welfare/mobile/corp-pension/v6/cpp-showcase` | - | `g4u` |

#### `pvs`

*Source:* `defpackage/pvs.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/welfare/mobile/corp-pension/v2/get-more-oh-data` | body: `btm2` | `g4u` |
| POST | `/welfare/mobile/corp-pension/v1/get-more-oh-data` | body: `btm2` | `g4u` |

#### `f6n`

*Source:* `defpackage/f6n.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/Welfare/v1/mobile/Product/Details` | hdr: `Accept: p511.APPLICATION_JSON.toString()` | `i6n` |

### 5.69 `dynamic` (13 endpoints)

#### `rn5`

*Source:* `defpackage/rn5.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `{ln5.a(5, "appeals")}/details/{str}` | - | `fl5` |
| GET | `{ln5.a(3, "appeals")}/and/{str}` | - | `fl5` |
| GET | `{ln5.a(2, "appeals")}/{str}` | - | `fl5` |
| POST | `{ln5.a(1, "appeals")}/{str}/cancel` | - | `k6a` |

#### `pn5`

*Source:* `defpackage/pn5.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `{ln5.a(2, "contacts")}/phones` | - | `dyf1` |
| GET | `{ln5.a(2, "contacts")}/emails` | - | `wo90` |

#### `uo70`

*Source:* `defpackage/uo70.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `{((String) this.b.getValue())}/courses` | hdr: `ufs-rest-id: UUID.randomUUID().toString()` | `nut` |
| GET | `{((String) this.b.getValue())}/user-summary` | hdr: `ufs-rest-id: UUID.randomUUID().toString()` | `c3i2` |

#### `ai8`

*Source:* `defpackage/ai8.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `{ott.n("autotransfers-app/api/", str2, "/autotransfers/", ui8}` | - | - |

#### `hg60`

*Source:* `defpackage/hg60.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `{dd9.p("bh-documents/v2/api/tasks/", str)}` | hdr: `ufs-documents-token: uf60Var.c()` | `fec2` |

#### `kg80`

*Source:* `defpackage/kg80.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `{((String) uo70Var.b.getValue())}/article` | hdr: `ufs-rest-id: UUID.randomUUID().toString()` | `n96` |

#### `ok5`

*Source:* `defpackage/ok5.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `{yga2.n(ln5.a(2, "appeals"), "/", this.b, "/attachments/trans}` | - | `dj1` |

#### `to`

*Source:* `defpackage/to.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `{ln5.a(2, "appeals")}/{((String) obj3)}/deleteForm` | body: `mnb0` | `k6a` |

## 6. DTO schemas

Request and response models reachable from the catalog, resolved transitively through field types. JSON names come from the obfuscated Jackson annotations (`@bcp0`/`@w8p0`); when a class has no annotation the field name is used. Enums list their constants.

### `a`

*Source:* `defpackage/a.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `Type` |

### `a012`

*Source:* `defpackage/a012.java` - class - body of `rc90<Unit>`

*(no fields - marker/interface type)*

### `a112`

*Source:* `defpackage/a112.java` - class

| Field | JSON | Type |
|---|---|---|
| `deeplink` | `deeplink` | `String` |
| `icon` | `icon` | `String` |
| `iconTint` | `iconTint` | `String` |
| `id` | `id` | `String` |
| `subtitle` | `subtitle` | `String` |
| `title` | `title` | `String` |

### `a1l1`

*Source:* `defpackage/a1l1.java` - class

| Field | JSON | Type |
|---|---|---|
| `benefits` | `benefits` | `List<v2b>` |
| `button` | `button` | `k5f` |
| `header` | `header` | `e8i0` |
| `infoSection` | `info` | `fqm0` |
| `partners` | `partners` | `ysb1` |

### `a1y0`

*Source:* `defpackage/a1y0.java` - class - body of `rc90<a>`

| Field | JSON | Type |
|---|---|---|
| `analytics` | `analytics` | `List<dy3>` |
| `hasGear` | `gear` | `boolean` |
| `modules` | `modules` | `List<tzv1>` |
| `title` | `title` | `String` |

### `a26`

*Source:* `defpackage/a26.java` - class

| Field | JSON | Type |
|---|---|---|
| `enforcementProceedingDetail` | `enforcementProceedingDetail` | `t4a0` |
| `textsList` | `textsList` | `List<cdd2>` |

### `a3d0`

*Source:* `defpackage/a3d0.java` - class

| Field | JSON | Type |
|---|---|---|
| `categoryExternalId` | `categoryId` | `String` |
| `hidden` | `hiddenCategoryFilter` | `boolean` |

### `a3h1`

*Source:* `defpackage/a3h1.java` - class

| Field | JSON | Type |
|---|---|---|
| `general` | `general` | `a` |
| `objectItems` | `objects` | `List<b>` |
| `actions` | `actions` | `List<C0000a>` |
| `defaultProcessFlowName` | `defaultProcessFlowName` | `String` |
| `defaultTextInfo` | `defaultTextInfo` | `String` |
| `emptyList` | `emptyList` | `b` |
| `header` | `header` | `c` |
| `info` | `info` | `d` |
| `flowName` | `flowName` | `String` |
| `order` | `order` | `int` |
| `style` | `style` | `String` |
| `title` | `title` | `String` |
| `imageUrl` | `imageUrl` | `String` |
| `subtitle` | `subtitle` | `String` |
| `title` | `title` | `String` |
| `title` | `title` | `String` |
| `text` | `text` | `String` |
| `title` | `title` | `String` |
| `flowName` | `flowName` | `String` |
| `icon` | `icon` | `String` |
| `imageUrl` | `imageUrl` | `String` |
| `licensePlateNumber` | `licensePlateNumber` | `String` |
| `objectId` | `objectId` | `String` |
| `text` | `text` | `String` |
| `title` | `title` | `String` |

### `a3h2`

*Source:* `defpackage/a3h2.java` - class

| Field | JSON | Type |
|---|---|---|
| `currency` | `currency` | `String` |
| `sum` | `sum` | `BigDecimal` |

### `a3l0`

*Source:* `defpackage/a3l0.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `title` | `title` | `String` |

### `a3r1`

*Source:* `defpackage/a3r1.java` - class

| Field | JSON | Type |
|---|---|---|
| `gracePeriod` | `gracePeriod` | `Integer` |

### `a3t1`

*Source:* `defpackage/a3t1.java` - class

| Field | JSON | Type |
|---|---|---|
| `planAmount` | `planAmount` | `String` |
| `timeZone` | `timeZone` | `String` |

### `a51`

*Source:* `defpackage/a51.java` - class

| Field | JSON | Type |
|---|---|---|
| `isAddPaymentItemEnabled` | `addPaymentItem` | `Boolean` |
| `isMultiPaymentEnabled` | `multiPayment` | `Boolean` |
| `isMultiSendMetersDataEnabled` | `multiSendMetersData` | `Boolean` |

### `a5z0`

*Source:* `defpackage/a5z0.java` - class

| Field | JSON | Type |
|---|---|---|
| `hint` | `hint` | `String` |
| `title` | `title` | `String` |

### `a690`

*Source:* `defpackage/a690.java` - class

| Field | JSON | Type |
|---|---|---|
| `banners` | `banners` | `List<w590>` |

### `a6o`

*Source:* `defpackage/a6o.java` - enum

| Field | JSON | Type |
|---|---|---|
| `SUCCESS` | `SUCCESS` | `enum` |
| `FAIL` | `FAIL` | `enum` |
| `NO_DATA` | `NO_DATA` | `enum` |
| `NOT_REQUESTED` | `NOT_REQUESTED` | `enum` |
| `NOT_CONSENT` | `NOT_CONSENT` | `enum` |

### `a7e0`

*Source:* `defpackage/a7e0.java` - class

| Field | JSON | Type |
|---|---|---|
| `subtitle` | `subtitle` | `String` |
| `title` | `title` | `String` |

### `a892`

*Source:* `defpackage/a892.java` - class

| Field | JSON | Type |
|---|---|---|
| `actionButtons` | `actionButtons` | `List<bx0>` |
| `banners` | `banners` | `List<hs9>` |
| `text` | `text` | `String` |
| `title` | `title` | `String` |

### `a8b0`

*Source:* `defpackage/a8b0.java` - class

| Field | JSON | Type |
|---|---|---|
| `autoTransferInfo` | `autoTransferInfo` | `m7b0` |
| `transfers` | `transfers` | `List<q7b0>` |

### `a9k1`

*Source:* `defpackage/a9k1.java` - class

| Field | JSON | Type |
|---|---|---|
| `cards` | `cards` | `List<gyq1>` |
| `client` | `client` | `jyq1` |
| `clientPreferences` | `clientPreferences` | `lyq1` |
| `deposits` | `deposits` | `List<ryq1>` |
| `profile` | `profile` | `q3r1` |
| `transactionWallets` | `tcAccounts` | `List<gyq1>` |

### `ab41`

*Source:* `defpackage/ab41.java` - class

| Field | JSON | Type |
|---|---|---|
| `eventMask` | `eventMask` | `Set<a>` |
| `period` | `period` | `qdf1` |

### `acj`

*Source:* `defpackage/acj.java` - class

| Field | JSON | Type |
|---|---|---|
| `action` | `action` | `raj` |
| `description` | `description` | `String` |
| `style` | `style` | `String` |
| `title` | `title` | `String` |

### `acu`

*Source:* `defpackage/acu.java` - class - body of `rc90<zbu>`

*(no fields - marker/interface type)*

### `ad6`

*Source:* `defpackage/ad6.java` - class

| Field | JSON | Type |
|---|---|---|
| `currency` | `currency` | `String` |
| `value` | `value` | `BigDecimal` |

### `ad8`

*Source:* `defpackage/ad8.java` - class - body of `rc90<dc8>`

*(no fields - marker/interface type)*

### `agv`

*Source:* `defpackage/agv.java` - class

| Field | JSON | Type |
|---|---|---|
| `accepted` | `accepted` | `Boolean` |
| `description` | `description` | `String` |
| `statusCode` | `status_code` | `Long` |

### `ah11`

*Source:* `defpackage/ah11.java` - class

| Field | JSON | Type |
|---|---|---|
| `bodyType` | `bodyType` | `String` |
| `driveType` | `driveType` | `String` |
| `enginePower` | `enginePower` | `String` |
| `engineType` | `engineType` | `String` |
| `engineVolume` | `engineVolume` | `String` |
| `name` | `name` | `String` |
| `transdekraModCode` | `transdekraModCode` | `String` |
| `transmissionType` | `transmissionType` | `String` |

### `ajm1`

*Source:* `defpackage/ajm1.java` - class

| Field | JSON | Type |
|---|---|---|
| `historyTabName` | `historyTabName` | `String` |
| `includeAIWidget` | `includeAIWidget` | `Boolean` |
| `includeProductsT0` | `includeProductsT0` | `Boolean` |
| `navbarHeader` | `navbarHeader` | `String` |
| `todayTabName` | `todayTabName` | `String` |

### `alt1`

*Source:* `defpackage/alt1.java` - class

| Field | JSON | Type |
|---|---|---|
| `postAddress` | `post_address` | `String` |

### `an4`

*Source:* `defpackage/an4.java` - enum

*(no fields - marker/interface type)*

### `anb1`

*Source:* `defpackage/anb1.java` - class

| Field | JSON | Type |
|---|---|---|
| `serviceId` | `serviceId` | `String` |

### `anc1`

*Source:* `defpackage/anc1.java` - class

| Field | JSON | Type |
|---|---|---|
| `amount` | `amount` | `ek3` |
| `autoOffer` | `autoOffer` | `m68` |
| `commission` | `commission` | `ek3` |
| `executionDate` | `executionDate` | `String` |
| `isAccelerationAvailable` | `isAccelerationAvailable` | `Boolean` |
| `manageRequest` | `manageRequest` | `String` |
| `nonExecReasonDesc` | `nonExecReasonDesc` | `String` |
| `nonExecReasonRecommendation` | `nonExecReasonRecommendation` | `String` |
| `paymentId` | `paymentId` | `String` |
| `paymentStatus` | `paymentStatus` | `String` |

### `anh2`

*Source:* `defpackage/anh2.java` - class

| Field | JSON | Type |
|---|---|---|
| `jweToken` | `jweToken` | `String` |
| `status` | `status` | `int` |

### `anq1`

*Source:* `defpackage/anq1.java` - class

| Field | JSON | Type |
|---|---|---|
| `name` | `name` | `String` |
| `value` | `value` | `String` |

### `ao01`

*Source:* `defpackage/ao01.java` - interface

*(no fields - marker/interface type)*

### `aoj1`

*Source:* `defpackage/aoj1.java` - class

| Field | JSON | Type |
|---|---|---|
| `balance` | `balance` | `String` |
| `balanceMainCard` | `balanceMainCard` | `String` |
| `compositeWallet` | `compositeWallet` | `Boolean` |
| `currency` | `currency` | `String` |
| `hidden` | `hidden` | `Boolean` |
| `highSumTokenList` | `highSumTokenList` | `List<w1d1>` |
| `id` | `id` | `String` |
| `instantToken` | `instantToken` | `String` |
| `lowBalance` | `lowBalance` | `Boolean` |
| `lowSumTokenList` | `lowSumTokenList` | `List<w1d1>` |
| `maskedAccountNumber` | `maskedAccountNumber` | `String` |
| `maskedCardNumber` | `maskedCardNumber` | `String` |
| `name` | `name` | `String` |
| `operationType` | `operationType` | `String` |
| `paySystemIcon` | `paySystemIcon` | `String` |
| `productId` | `productId` | `String` |
| `tokenList` | `tokenList` | `List<w1d1>` |
| `type` | `type` | `String` |
| `walletWithExternalDonors` | `walletWithExternalDonors` | `Boolean` |
| `str13` | `str13` | `String` |
| `list4` | `list4` | `List` |

### `apk1`

*Source:* `defpackage/apk1.java` - class

| Field | JSON | Type |
|---|---|---|
| `list` | `updateRequests` | `List<bpk1>` |

### `aqa0`

*Source:* `defpackage/aqa0.java` - class

| Field | JSON | Type |
|---|---|---|
| `allTimeUpnl` | `allTimeUpnl` | `oth2` |
| `currencyCode` | `ccy` | `String` |
| `forTodayUpnl` | `forTodayUpnl` | `oth2` |
| `sum` | `sum` | `BigDecimal` |
| `uPnL` | `uPnL` | `oth2` |
| `value` | `value` | `cr11` |

### `aqb0`

*Source:* `defpackage/aqb0.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `Map` |
| `aqb0Var` | `aqb0Var` | `aqb0` |

### `arg1`

*Source:* `defpackage/arg1.java` - class

*(no fields - marker/interface type)*

### `asb`

*Source:* `defpackage/asb.java` - class

| Field | JSON | Type |
|---|---|---|
| `url` | `url` | `String` |

### `au1`

*Source:* `defpackage/au1.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `value` | `value` | `String` |

### `aub`

*Source:* `defpackage/aub.java` - class

| Field | JSON | Type |
|---|---|---|
| `amount` | `amount` | `String` |

### `av10`

*Source:* `defpackage/av10.java` - class - body of `rc90<Object>`

*(no fields - marker/interface type)*

### `aw8`

*Source:* `defpackage/aw8.java` - class

| Field | JSON | Type |
|---|---|---|
| `anotherButton` | `anotherButton` | `x2f` |
| `button` | `button` | `x2f` |
| `disclaimer` | `disclaimer` | `bg40` |
| `widgets` | `widgets` | `List<msl2>` |

### `axc`

*Source:* `defpackage/axc.java` - class

| Field | JSON | Type |
|---|---|---|
| `body` | `body` | `rv10` |

### `ayk`

*Source:* `defpackage/ayk.java` - class

| Field | JSON | Type |
|---|---|---|
| `initialState` | `initialState` | `boolean` |
| `stateSettings` | `stateSettings` | `z792` |

### `b`

*Source:* `defpackage/b.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `Type` |
| `b` | `b` | `Type` |
| `c` | `c` | `Type[]` |

### `b0d1`

*Source:* `defpackage/b0d1.java` - class

| Field | JSON | Type |
|---|---|---|
| `actionType` | `actionType` | `String` |
| `contentDescription` | `contentDescription` | `String` |
| `deeplink` | `deeplink` | `String` |
| `iconName` | `iconName` | `String` |
| `iconUrl` | `iconUrl` | `String` |
| `metricsList` | `metricsList` | `List<m0d1>` |
| `name` | `name` | `String` |
| `parameterList` | `parameterList` | `List<e0d1>` |
| `position` | `position` | `String` |
| `text` | `text` | `String` |

### `b100`

*Source:* `defpackage/b100.java` - class

| Field | JSON | Type |
|---|---|---|
| `error` | `error` | `pfa0` |
| `value` | `value` | `String` |

### `b1w1`

*Source:* `defpackage/b1w1.java` - interface

| Field | JSON | Type |
|---|---|---|
| `button` | `button` | `String` |
| `deeplink` | `deeplink` | `String` |
| `text` | `text` | `String` |
| `cells` | `cells` | `List<c.a>` |
| `cells` | `cells` | `List<a>` |
| `title` | `title` | `String` |
| `amount` | `amount` | `String` |
| `text` | `text` | `String` |
| `deeplink` | `deeplink` | `String` |
| `style` | `style` | `String` |
| `text` | `text` | `String` |
| `surveyWidget` | `surveyWidget` | `a` |
| `description` | `description` | `String` |
| `properties` | `properties` | `C0001a` |
| `title` | `title` | `String` |
| `type` | `type` | `String` |
| `buttonName` | `buttonName` | `String` |
| `deeplink` | `deeplink` | `String` |
| `deeplinkBeta` | `deeplinkBeta` | `String` |
| `launcherFeatureName` | `launcherFeatureName` | `String` |
| `launcherFeatureNameBeta` | `launcherFeatureNameBeta` | `String` |
| `months` | `months` | `List<a>` |
| `title` | `title` | `String` |
| `amount` | `amount` | `String` |
| `amountStyle` | `style` | `String` |
| `amounts` | `amounts` | `List<C0006a>` |
| `deeplink` | `deeplink` | `String` |
| `name` | `name` | `String` |
| `amount` | `amount` | `String` |
| `text` | `text` | `String` |
| `contentType` | `contentType` | `String` |
| `showPlace` | `showPlace` | `String` |
| `button` | `button` | `a` |
| `text` | `text` | `String` |
| `localScreen` | `localScreen` | `String` |
| `text` | `text` | `String` |
| `deeplink` | `deeplink` | `String` |
| `icon` | `icon` | `String` |
| `text` | `text` | `String` |
| `title` | `title` | `String` |
| `icon` | `icon` | `String` |
| `style` | `style` | `String` |
| `text` | `text` | `String` |
| `amount` | `amount` | `String` |
| `amountStyle` | `style` | `String` |
| `title` | `title` | `String` |
| `bottomSheet` | `bottomSheet` | `p` |
| `description` | `description` | `String` |
| `parts` | `parts` | `int` |
| `score` | `score` | `int` |
| `style` | `style` | `String` |
| `title` | `title` | `String` |
| `leftDescription` | `leftDescription` | `String` |
| `maxPercent` | `maxPercent` | `int` |
| `percent` | `percent` | `Integer` |
| `rightDescription` | `rightDescription` | `String` |
| `style` | `style` | `String` |
| `title` | `title` | `String` |
| `value` | `value` | `String` |
| `buttonText` | `buttonText` | `String` |
| `deeplink` | `deeplink` | `String` |
| `description` | `description` | `String` |
| `title` | `title` | `String` |
| `cards` | `cards` | `List<o>` |
| `description` | `description` | `String` |
| `howTo` | `howTo` | `List<l>` |
| `subtitle` | `subtitle` | `String` |
| `title` | `title` | `String` |
| `showPlace` | `showPlace` | `String` |
| `showPlace` | `showPlace` | `String` |
| `action` | `action` | `a` |
| `paragraphs` | `paragraphs` | `List<b>` |
| `title` | `title` | `String` |
| `icon` | `icon` | `String` |
| `localScreen` | `localScreen` | `String` |
| `text` | `text` | `String` |
| `subtitle` | `subtitle` | `String` |
| `text` | `text` | `String` |
| `faqScreen` | `faqScreen` | `b` |
| `items` | `items` | `List<a>` |
| `score` | `score` | `int` |
| `text` | `text` | `List<String>` |
| `title` | `title` | `String` |
| `widget` | `widget` | `a` |
| `subtitle` | `subtitle` | `String` |
| `text` | `text` | `String` |
| `subtitle` | `subtitle` | `String` |
| `title` | `title` | `String` |
| `imageUrl` | `imageUrl` | `String` |
| `subtitle` | `subtitle` | `String` |
| `title` | `title` | `String` |
| `faq` | `faq` | `C0005a` |
| `sections` | `sections` | `List<b>` |
| `subtitle` | `subtitle` | `String` |
| `title` | `title` | `String` |
| `text` | `text` | `String` |
| `title` | `title` | `String` |
| `deeplink` | `deeplink` | `String` |
| `id` | `id` | `String` |
| `plm` | `plm` | `Integer` |
| `score` | `score` | `Integer` |
| `showAlert` | `showAlert` | `Boolean` |
| `title` | `title` | `String` |
| `button` | `button` | `a` |
| `description` | `description` | `String` |
| `title` | `title` | `String` |
| `action` | `action` | `C0007a` |
| `text` | `text` | `String` |
| `bottomSheet` | `bottomSheet` | `C0008a` |
| `deeplink` | `deeplink` | `String` |
| `description` | `description` | `String` |
| `howTo` | `howTo` | `List<C0009a>` |
| `title` | `title` | `String` |
| `deeplink` | `deeplink` | `String` |
| `description` | `description` | `String` |
| `icon` | `icon` | `String` |
| `title` | `title` | `String` |
| `collapseText` | `collapseText` | `String` |
| `description` | `description` | `String` |
| `displayProducts` | `displayProducts` | `Integer` |
| `plusButtonDeeplink` | `plusButtonDeeplink` | `String` |
| `products` | `products` | `List<a>` |
| `title` | `title` | `String` |
| `bottomLeft` | `bottomLeft` | `String` |
| `centerRight` | `centerRight` | `String` |
| `deeplink` | `deeplink` | `String` |
| `icon` | `icon` | `String` |
| `topLeft` | `topLeft` | `String` |
| `sections` | `sections` | `List<a>` |
| `deeplink` | `deeplink` | `String` |
| `description` | `description` | `String` |
| `iconId` | `iconId` | `String` |
| `id` | `id` | `String` |
| `isDisabled` | `isDisabled` | `Boolean` |
| `progress` | `progress` | `InterfaceC0002a` |
| `score` | `score` | `Integer` |
| `showAlert` | `showAlert` | `Boolean` |
| `subtitle` | `subtitle` | `String` |
| `title` | `title` | `String` |
| `current` | `current` | `int` |
| `iconId` | `iconId` | `String` |
| `style` | `style` | `String` |
| `total` | `total` | `int` |
| `description` | `description` | `String` |
| `style` | `style` | `String` |
| `description` | `description` | `String` |
| `segments` | `parts` | `int` |
| `style` | `style` | `String` |
| `description` | `description` | `String` |
| `iconId` | `iconId` | `String` |
| `style` | `style` | `String` |

### `b372`

*Source:* `defpackage/b372.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `/* synthetic */ int` |
| `b` | `b` | `boolean` |
| `c` | `c` | `Object` |
| `d` | `d` | `Object` |
| `i` | `i` | `int` |
| `q` | `q` | `boolean` |
| `locationManager` | `locationManager` | `LocationManager` |
| `list` | `list` | `List<String>` |
| `location` | `location` | `Location` |
| `y` | `y` | `mi20` |
| `str2` | `str2` | `String` |
| `sa70Var` | `sa70Var` | `sa70` |
| `sa70Var2` | `sa70Var2` | `sa70` |
| `it` | `it` | `Iterator` |
| `q` | `q` | `boolean` |
| `j` | `j` | `sa70` |
| `imageFormat` | `imageFormat` | `int` |
| `maxImages` | `maxImages` | `int` |
| `handler` | `handler` | `Handler` |
| `image` | `image` | `Image` |
| `height` | `height` | `int` |
| `surface` | `surface` | `Surface` |
| `width` | `width` | `int` |
| `image` | `image` | `Image` |
| `obj` | `obj` | `Object` |
| `substring` | `substring` | `String` |
| `xtVar` | `xtVar` | `xt` |
| `mediaCodec` | `mediaCodec` | `MediaCodec` |
| `i` | `i` | `int` |
| `uc7Var` | `uc7Var` | `trb2` |
| `rc7Var` | `rc7Var` | `rc7` |

### `b3d0`

*Source:* `defpackage/b3d0.java` - class

| Field | JSON | Type |
|---|---|---|
| `hidden` | `hiddenTransactionAccountFilter` | `boolean` |
| `transactionAccountId` | `transactionAccountId` | `String` |

### `b3i2`

*Source:* `defpackage/b3i2.java` - class

| Field | JSON | Type |
|---|---|---|
| `readArticlesCount` | `readArticlesCount` | `int` |
| `readArticlesIds` | `readArticlesIds` | `List<Integer>` |
| `totalArticlesCount` | `totalArticlesCount` | `int` |
| `totalArticlesIds` | `totalArticlesIds` | `List<Integer>` |

### `b3r`

*Source:* `defpackage/b3r.java` - class

| Field | JSON | Type |
|---|---|---|
| `mSmsLifeTime` | `mSmsLifeTime` | `int` |

### `b480`

*Source:* `defpackage/b480.java` - class

| Field | JSON | Type |
|---|---|---|
| `body` | `body` | `q380` |
| `error` | `error` | `tg80` |
| `success` | `success` | `boolean` |

### `b571`

*Source:* `defpackage/b571.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |

### `b590`

*Source:* `defpackage/b590.java` - class

*(no fields - marker/interface type)*

### `b5d0`

*Source:* `defpackage/b5d0.java` - class

| Field | JSON | Type |
|---|---|---|
| `hiddenPersonFilter` | `hiddenPersonFilter` | `boolean` |
| `personId` | `personId` | `String` |

### `b7x1`

*Source:* `defpackage/b7x1.java` - class

| Field | JSON | Type |
|---|---|---|
| `sections` | `sections` | `List<xkx1>` |

### `b8e1`

*Source:* `defpackage/b8e1.java` - class

| Field | JSON | Type |
|---|---|---|
| `month` | `month` | `Integer` |
| `monthsCount` | `monthsCount` | `Integer` |

### `b96`

*Source:* `defpackage/b96.java` - class

| Field | JSON | Type |
|---|---|---|
| `courses` | `courses` | `List<d96>` |
| `estimatedTime` | `estimatedTime` | `String` |
| `id` | `id` | `int` |
| `image` | `image` | `String` |
| `name` | `name` | `String` |
| `panels` | `panels` | `List<sgb1>` |
| `previewImage` | `previewImage` | `String` |
| `recommendTitle` | `recommendTitle` | `String` |
| `recommendations` | `recommendations` | `List<e8p1>` |
| `shortDescription` | `shortDescription` | `String` |
| `shortText` | `shortText` | `String` |

### `b9q1`

*Source:* `defpackage/b9q1.java` - class

| Field | JSON | Type |
|---|---|---|
| `subtitle` | `subtitle` | `String` |
| `title` | `title` | `String` |
| `value` | `value` | `ili2` |

### `bb41`

*Source:* `defpackage/bb41.java` - class - body of `rc90<n5f1>`

*(no fields - marker/interface type)*

### `bd80`

*Source:* `defpackage/bd80.java` - class

| Field | JSON | Type |
|---|---|---|
| `bank` | `bank` | `String` |
| `caption` | `caption` | `String` |
| `click` | `click` | `nb80` |
| `date` | `date` | `String` |
| `dividerNeeded` | `dividerNeeded` | `Boolean` |
| `height` | `height` | `Integer` |
| `icon` | `iconId` | `String` |
| `metric` | `metric` | `String` |
| `oldScore` | `oldScore` | `Integer` |
| `properties` | `properties` | `Map<String, String>` |
| `score` | `score` | `Integer` |
| `style` | `style` | `String` |
| `sum` | `sum` | `String` |
| `title` | `title` | `String` |
| `type` | `type` | `String` |
| `value` | `value` | `String` |
| `viewList` | `viewList` | `List<bd80>` |
| `warning` | `warning` | `String` |
| `width` | `width` | `Integer` |
| `map2` | `map2` | `Map` |
| `num5` | `num5` | `Integer` |

### `be6`

*Source:* `defpackage/be6.java` - class

| Field | JSON | Type |
|---|---|---|
| `actions` | `actions` | `List<rd6>` |
| `agreements` | `agreements` | `tf6` |
| `coupon` | `coupon` | `mf6` |
| `details` | `details` | `mf6` |
| `issuer` | `issuer` | `qf6` |
| `qualifyBanner` | `qualifyBanner` | `wq9` |
| `summary` | `summary` | `cg6` |

### `Bearing`

*Source:* `ru/dgis/sdk/coordinates/Bearing.java` - class

| Field | JSON | Type |
|---|---|---|
| `value` | `value` | `double` |

### `beh1`

*Source:* `defpackage/beh1.java` - class

| Field | JSON | Type |
|---|---|---|
| `action` | `action` | `zdh1` |
| `productId` | `productId` | `long` |

### `bf20`

*Source:* `defpackage/bf20.java` - class

| Field | JSON | Type |
|---|---|---|
| `e` | `e` | `int` |
| `f` | `f` | `int` |
| `g` | `g` | `int` |
| `h` | `h` | `int` |
| `i` | `i` | `int` |
| `j` | `j` | `int` |
| `k` | `k` | `int` |
| `l` | `l` | `int` |
| `m` | `m` | `byte` |

### `bfm`

*Source:* `defpackage/bfm.java` - class

| Field | JSON | Type |
|---|---|---|
| `error` | `error` | `dfm` |
| `url` | `url` | `String` |

### `bg`

*Source:* `defpackage/bg.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `title` | `title` | `String` |

### `bg40`

*Source:* `defpackage/bg40.java` - class

| Field | JSON | Type |
|---|---|---|
| `text` | `text` | `String` |

### `bg92`

*Source:* `defpackage/bg92.java` - class

| Field | JSON | Type |
|---|---|---|
| `buttons` | `buttons` | `List<dg92>` |

### `bkm0`

*Source:* `defpackage/bkm0.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `values` | `values` | `List<com0>` |

### `bkz0`

*Source:* `defpackage/bkz0.java` - class

| Field | JSON | Type |
|---|---|---|
| `amount` | `amount` | `String` |
| `title` | `title` | `String` |

### `bmb1`

*Source:* `defpackage/bmb1.java` - class

| Field | JSON | Type |
|---|---|---|
| `key` | `key` | `String` |
| `value` | `value` | `String` |

### `bmc0`

*Source:* `defpackage/bmc0.java` - enum

| Field | JSON | Type |
|---|---|---|
| `JSON` | `JSON` | `enum` |
| `ZIP` | `ZIP` | `enum` |

### `bn9`

*Source:* `defpackage/bn9.java` - class

| Field | JSON | Type |
|---|---|---|
| `currency` | `currency` | `k9w` |
| `description` | `description` | `String` |
| `id` | `id` | `String` |
| `name` | `name` | `String` |
| `number` | `number` | `String` |
| `paySystem` | `paySystem` | `String` |
| `type` | `type` | `String` |

### `bnb1`

*Source:* `defpackage/bnb1.java` - class

| Field | JSON | Type |
|---|---|---|
| `education` | `education` | `bp70` |
| `type` | `type` | `String` |

### `bnf`

*Source:* `defpackage/bnf.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `/* synthetic */ int` |
| `b` | `b` | `int` |
| `c` | `c` | `int` |

### `bom`

*Source:* `defpackage/bom.java` - class

| Field | JSON | Type |
|---|---|---|
| `education` | `education` | `bp70` |
| `type` | `type` | `String` |

### `bp1`

*Source:* `defpackage/bp1.java` - class - body of `rc90<xad>`

*(no fields - marker/interface type)*

### `bp70`

*Source:* `defpackage/bp70.java` - class

| Field | JSON | Type |
|---|---|---|
| `buttonText` | `buttonText` | `String` |
| `darkImageUrl` | `darkImageUrl` | `String` |
| `imageUrl` | `imageUrl` | `String` |

### `bpk1`

*Source:* `defpackage/bpk1.java` - class

| Field | JSON | Type |
|---|---|---|
| `operationType` | `operationType` | `String` |
| `option` | `options` | `yok1` |

### `bqg2`

*Source:* `defpackage/bqg2.java` - class

| Field | JSON | Type |
|---|---|---|
| `success` | `success` | `boolean` |

### `bqp1`

*Source:* `defpackage/bqp1.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `name` | `name` | `String` |
| `uiName` | `uiName` | `String` |
| `voiceName` | `voiceName` | `String` |

### `bt8`

*Source:* `defpackage/bt8.java` - class

| Field | JSON | Type |
|---|---|---|
| `autopayments` | `autopayments` | `List<rs8>` |
| `availableTypes` | `availableTypes` | `List<String>` |

### `btm2`

*Source:* `defpackage/btm2.java` - class

| Field | JSON | Type |
|---|---|---|
| `mDocumentProperties` | `document` | `yd60` |
| `mFields` | `fields` | `Map<String, Object>` |

### `bx0`

*Source:* `defpackage/bx0.java` - class

| Field | JSON | Type |
|---|---|---|
| `actionType` | `actionType` | `String` |
| `buttonStyle` | `buttonStyle` | `String` |
| `deeplink` | `deeplink` | `String` |
| `descriptionForVoiceOver` | `descriptionForVoiceOver` | `String` |
| `iconName` | `iconName` | `String` |
| `iconUrl` | `iconUrl` | `String` |
| `metrics` | `metrics` | `List<y211>` |
| `name` | `name` | `String` |
| `parameters` | `parameters` | `List<uty0>` |
| `position` | `position` | `String` |
| `text` | `text` | `String` |
| `toggleState` | `toggleState` | `Boolean` |

### `byk0`

*Source:* `defpackage/byk0.java` - class

| Field | JSON | Type |
|---|---|---|
| `accessibility` | `accessibility` | `String` |
| `color` | `color` | `String` |
| `name` | `name` | `String` |
| `uri` | `uri` | `String` |

### `c`

*Source:* `defpackage/c.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `Type` |
| `b` | `b` | `Type` |

### `c080`

*Source:* `defpackage/c080.java` - class

| Field | JSON | Type |
|---|---|---|
| `properties` | `properties` | `sd80` |
| `text` | `text` | `String` |

### `c0b2`

*Source:* `defpackage/c0b2.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `value` | `value` | `String` |

### `c0f1`

*Source:* `defpackage/c0f1.java` - class

| Field | JSON | Type |
|---|---|---|
| `currency` | `currency` | `String` |
| `value` | `value` | `BigDecimal` |

### `c180`

*Source:* `defpackage/c180.java` - class

| Field | JSON | Type |
|---|---|---|
| `autoSubscriptionId` | `autoSubscriptionId` | `String` |
| `paymentId` | `paymentId` | `String` |

### `c2q1`

*Source:* `defpackage/c2q1.java` - class - body of `rc90<Object>`

*(no fields - marker/interface type)*

### `c311`

*Source:* `defpackage/c311.java` - class

| Field | JSON | Type |
|---|---|---|
| `cohort` | `cohort` | `String` |
| `recommendedBillDayDelta` | `recommendedBillDayDelta` | `String` |

### `c3i2`

*Source:* `defpackage/c3i2.java` - class - body of `rc90<b3i2>`

*(no fields - marker/interface type)*

### `c480`

*Source:* `defpackage/c480.java` - class

| Field | JSON | Type |
|---|---|---|
| `byUFS` | `byUFS` | `boolean` |
| `serviceId` | `serviceId` | `String` |
| `type` | `type` | `String` |

### `c571`

*Source:* `defpackage/c571.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |

### `c8x1`

*Source:* `defpackage/c8x1.java` - class

| Field | JSON | Type |
|---|---|---|
| `content` | `content` | `p5x1` |
| `name` | `name` | `String` |
| `title` | `title` | `String` |
| `type` | `type` | `String` |

### `cai`

*Source:* `defpackage/cai.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `boolean` |
| `b` | `b` | `Integer` |
| `c` | `c` | `byte[]` |
| `d` | `d` | `Pair` |
| `e` | `e` | `Pair` |

### `CarLoanNewCalcDocument`

*Source:* `ru/sberbank/mobile/feature/efs/carloan/impl/models/data/CarLoanNewCalcDocument.java` - class

| Field | JSON | Type |
|---|---|---|
| `actionId` | `actionId` | `String` |
| `brand` | `brand` | `String` |
| `carId` | `carId` | `String` |
| `carPrice` | `carPrice` | `String` |
| `code` | `code` | `String` |
| `documentId` | `documentId` | `String` |
| `downPayment` | `downPayment` | `String` |
| `downPaymentType` | `downPaymentType` | `String` |
| `durationMonth` | `durationMonth` | `String` |
| `egap` | `egap` | `String` |
| `filterId` | `filterId` | `String` |
| `filters` | `filters` | `String` |
| `incomeStatement` | `incomeStatement` | `String` |
| `insurance` | `insurance` | `String` |
| `isNewCar` | `isNewCar` | `String` |
| `landing` | `landing` | `String` |
| `model` | `model` | `String` |
| `platform` | `platform` | `String` |
| `programsChildren` | `programsChildren` | `String` |
| `programsFirstCar` | `programsFirstCar` | `String` |
| `source` | `source` | `String` |
| `tradeIn` | `tradeIn` | `String` |
| `version` | `version` | `String` |
| `str24` | `str24` | `String` |
| `str25` | `str25` | `String` |

### `cb80`

*Source:* `defpackage/cb80.java` - class

*(no fields - marker/interface type)*

### `cbd0`

*Source:* `defpackage/cbd0.java` - class

| Field | JSON | Type |
|---|---|---|
| `listOfObjects` | `listOfObjects` | `List<fbd0>` |

### `cd0`

*Source:* `defpackage/cd0.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `String` |

### `cd90`

*Source:* `defpackage/cd90.java` - class - body of `rc90<Object>`

*(no fields - marker/interface type)*

### `cdd2`

*Source:* `defpackage/cdd2.java` - class

| Field | JSON | Type |
|---|---|---|
| `bullet` | `bullet` | `Boolean` |
| `colorSubTitle` | `colorSubTitle` | `String` |
| `key` | `key` | `String` |
| `subTitle` | `subTitle` | `String` |
| `text` | `text` | `String` |
| `title` | `title` | `String` |

### `cdw1`

*Source:* `defpackage/cdw1.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `sections` | `sections` | `List<g8x1>` |

### `cfg1`

*Source:* `defpackage/cfg1.java` - class - body of `rc90<Unit>`

*(no fields - marker/interface type)*

### `cfh1`

*Source:* `defpackage/cfh1.java` - class

| Field | JSON | Type |
|---|---|---|
| `estimation` | `estimation` | `yfh1` |
| `info` | `info` | `tdh1` |
| `uPnL` | `uPnL` | `heh1` |

### `cg6`

*Source:* `defpackage/cg6.java` - class

| Field | JSON | Type |
|---|---|---|
| `altCurrentPrice` | `altCurrentPrice` | `a3h2` |
| `code` | `code` | `String` |
| `currentPrice` | `currentPrice` | `a3h2` |
| `description` | `description` | `String` |
| `title` | `title` | `String` |

### `ch11`

*Source:* `defpackage/ch11.java` - interface

*(no fields - marker/interface type)*

### `cjo`

*Source:* `defpackage/cjo.java` - class

| Field | JSON | Type |
|---|---|---|
| `isShowDepositPreferences` | `showDepositPreferences` | `Boolean` |
| `isShowMarketingPushPreferences` | `showMarketingPushPreferences` | `Boolean` |

### `clq1`

*Source:* `defpackage/clq1.java` - enum

*(no fields - marker/interface type)*

### `cm1`

*Source:* `defpackage/cm1.java` - class

| Field | JSON | Type |
|---|---|---|
| `buttonText` | `buttonText` | `String` |
| `iconName` | `iconName` | `String` |

### `ColorToken`

*Source:* `ru/sber/nova/composecore/theming/ColorToken.java` - interface

*(no fields - marker/interface type)*

### `com0`

*Source:* `defpackage/com0.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `title` | `title` | `String` |

### `Context`

*Source:* `ru/dgis/sdk/Context.java` - class

*(no fields - marker/interface type)*

### `cpb`

*Source:* `defpackage/cpb.java` - class

| Field | JSON | Type |
|---|---|---|
| `billUid` | `billUid` | `String` |
| `isOverdue` | `isOverdue` | `Boolean` |
| `order` | `order` | `Integer` |
| `periodInfo` | `periodInfo` | `d8e1` |
| `sum` | `sum` | `npe2` |

### `cpk1`

*Source:* `defpackage/cpk1.java` - class - body of `rc90<iok1>`

*(no fields - marker/interface type)*

### `cr11`

*Source:* `defpackage/cr11.java` - class

| Field | JSON | Type |
|---|---|---|
| `currencyCode` | `currencyCode` | `String` |
| `sum` | `sum` | `BigDecimal` |

### `crc1`

*Source:* `defpackage/crc1.java` - class

| Field | JSON | Type |
|---|---|---|
| `subtitle` | `subtitle` | `String` |
| `title` | `title` | `String` |

### `CreditLetterDocument`

*Source:* `ru/sberbank/mobile/feature/efs/creditletter/impl/models/data/bean/CreditLetterDocument.java` - class

| Field | JSON | Type |
|---|---|---|
| `mAmount` | `mAmount` | `lsk0` |
| `mAmountStyle` | `mAmountStyle` | `String` |
| `mBeneficiaryName` | `mBeneficiaryName` | `String` |
| `mCustomerType` | `mCustomerType` | `String` |
| `mHeaderText` | `mHeaderText` | `String` |
| `mId` | `mId` | `String` |
| `mNumber` | `mNumber` | `String` |
| `mProductType` | `mProductType` | `String` |
| `mStatus` | `mStatus` | `String` |
| `mStatusStyle` | `mStatusStyle` | `String` |
| `mStatusText` | `mStatusText` | `String` |
| `mType` | `mType` | `String` |

### `CreditLetterDocumentMessage`

*Source:* `ru/sberbank/mobile/feature/efs/creditletter/impl/models/data/bean/CreditLetterDocumentMessage.java` - class

| Field | JSON | Type |
|---|---|---|
| `mButtonText` | `mButtonText` | `String` |
| `mCallButtonText` | `mCallButtonText` | `String` |
| `mImageType` | `mImageType` | `String` |
| `mText` | `mText` | `String` |
| `mTitle` | `mTitle` | `String` |
| `mType` | `mType` | `String` |

### `CreditLetterFaq`

*Source:* `ru/sberbank/mobile/feature/efs/creditletter/impl/models/data/bean/response/faq/CreditLetterFaq.java` - class

| Field | JSON | Type |
|---|---|---|
| `mElementInfo` | `mElementInfo` | `String` |
| `mElementTexts` | `mElementTexts` | `List<CreditLetterFaqTexts>` |
| `mElementTitle` | `mElementTitle` | `String` |
| `mElementType` | `mElementType` | `String` |

### `CreditLetterFaqTexts`

*Source:* `ru/sberbank/mobile/feature/efs/creditletter/impl/models/data/bean/response/faq/CreditLetterFaqTexts.java` - class

| Field | JSON | Type |
|---|---|---|
| `mText` | `mText` | `String` |
| `mTitle` | `mTitle` | `String` |

### `csb`

*Source:* `defpackage/csb.java` - class

| Field | JSON | Type |
|---|---|---|
| `status` | `status` | `ztb` |
| `totalSum` | `totalSum` | `aub` |

### `cum1`

*Source:* `defpackage/cum1.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `emptyGroupMessageHistory` | `emptyGroupMessageHistory` | `b` |
| `emptyGroupMessageT0` | `emptyGroupMessageT0` | `b` |
| `icon` | `icon` | `String` |
| `iconDs` | `iconDs` | `String` |
| `isFixed` | `isFixed` | `boolean` |
| `marketplaceCodes` | `marketplaceCodes` | `List<a>` |
| `name` | `name` | `String` |
| `notCountedInDynamic` | `notCountedInDynamic` | `Boolean` |
| `order` | `order` | `int` |
| `palette` | `palette` | `String` |
| `text` | `text` | `String` |
| `aiWidgetTemplateId` | `aiWidgetTemplateId` | `String` |
| `bottomMarketplaceCode` | `bottomMarketplaceCode` | `String` |
| `chart` | `chart` | `String` |
| `topMarketplaceCode` | `topMarketplaceCode` | `String` |

### `CursorWindowAllocationException`

*Source:* `com/amplitude/api/CursorWindowAllocationException.java` - class

*(no fields - marker/interface type)*

### `cva0`

*Source:* `defpackage/cva0.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `String` |

### `cwn`

*Source:* `defpackage/cwn.java` - class

| Field | JSON | Type |
|---|---|---|
| `header` | `header` | `w3o` |
| `sectionData` | `sectionData` | `List<u5o>` |
| `sections` | `sectionSettings` | `List<s5o>` |

### `cyc2`

*Source:* `defpackage/cyc2.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `int` |

### `czf0`

*Source:* `defpackage/czf0.java` - class - body of `rc90<dzf0>`

*(no fields - marker/interface type)*

### `czk`

*Source:* `defpackage/czk.java` - class

| Field | JSON | Type |
|---|---|---|
| `subscribe` | `subscribe` | `m4f` |
| `unsubscribe` | `unsubscribe` | `m4f` |

### `d`

*Source:* `defpackage/d.java` - class

| Field | JSON | Type |
|---|---|---|
| `i` | `i` | `int` |
| `charAt` | `charAt` | `char` |
| `bArr2` | `bArr2` | `byte[]` |

### `d291`

*Source:* `defpackage/d291.java` - class

| Field | JSON | Type |
|---|---|---|
| `items` | `items` | `List<es81>` |

### `d3r`

*Source:* `defpackage/d3r.java` - class

| Field | JSON | Type |
|---|---|---|
| `attemptsRemain` | `attemptsRemain` | `int` |
| `lifeTime` | `lifeTime` | `int` |

### `d3r1`

*Source:* `defpackage/d3r1.java` - class

| Field | JSON | Type |
|---|---|---|
| `estimatedEconomCost` | `estimatedEconomCost` | `String` |
| `estimatedFullCost` | `estimatedFullCost` | `String` |
| `gracePeriodDetails` | `linkDetails` | `a3r1` |
| `permissionItems` | `permissionItems` | `List<i3r1>` |

### `d480`

*Source:* `defpackage/d480.java` - class

| Field | JSON | Type |
|---|---|---|
| `actionType` | `actionType` | `String` |
| `custom` | `custom` | `e480` |
| `paymentInfo` | `paymentInfo` | `f480` |
| `service` | `service` | `h480` |

### `d6n`

*Source:* `defpackage/d6n.java` - class

| Field | JSON | Type |
|---|---|---|
| `account` | `account` | `a` |
| `currency` | `currency` | `String` |
| `hint` | `hint` | `String` |
| `title` | `title` | `String` |
| `value` | `value` | `String` |
| `amount` | `amount` | `b` |
| `name` | `name` | `String` |
| `quantity` | `quantity` | `String` |
| `accountNumber` | `accountNumber` | `String` |
| `amount` | `amount` | `b` |
| `instruments` | `instruments` | `d` |
| `profit` | `profit` | `b` |
| `profitPercent` | `profitPercent` | `String` |
| `title` | `title` | `String` |
| `alternative` | `alternative` | `List<c>` |
| `bonds` | `bonds` | `List<c>` |
| `derivatives` | `derivatives` | `List<c>` |
| `equity` | `equity` | `List<c>` |
| `funds` | `funds` | `List<c>` |
| `liquidity` | `liquidity` | `List<c>` |
| `securities` | `securities` | `List<c>` |
| `structureNotes` | `structureNotes` | `List<c>` |
| `warrants` | `warrants` | `List<c>` |

### `d8d`

*Source:* `defpackage/d8d.java` - class

| Field | JSON | Type |
|---|---|---|
| `contentUri` | `contentUri` | `String` |
| `error` | `error` | `xkc1` |
| `productList` | `productList` | `List<aoj1>` |
| `screenData` | `screenData` | `String` |
| `terminalData` | `terminalData` | `String` |
| `terminalInfo` | `terminalInfo` | `String` |
| `tokenData` | `tokenData` | `String` |

### `d8e1`

*Source:* `defpackage/d8e1.java` - class

| Field | JSON | Type |
|---|---|---|
| `debtPeriod` | `debtPeriod` | `Integer` |
| `month` | `month` | `Integer` |

### `d96`

*Source:* `defpackage/d96.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `int` |
| `name` | `name` | `String` |

### `d971`

*Source:* `defpackage/d971.java` - interface

*(no fields - marker/interface type)*

### `d9b0`

*Source:* `defpackage/d9b0.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `int` |
| `b` | `b` | `boolean` |

### `dad2`

*Source:* `defpackage/dad2.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `long` |

### `dap`

*Source:* `defpackage/dap.java` - class

| Field | JSON | Type |
|---|---|---|
| `amount` | `amount` | `String` |
| `paintOver` | `paintOver` | `int` |
| `subtitle` | `subtitle` | `String` |
| `value` | `value` | `ili2` |

### `dbd0`

*Source:* `defpackage/dbd0.java` - class

| Field | JSON | Type |
|---|---|---|
| `notification` | `notification` | `gbd0` |
| `sum` | `sum` | `String` |

### `dc8`

*Source:* `defpackage/dc8.java` - class

| Field | JSON | Type |
|---|---|---|
| `info` | `info` | `fe8` |
| `payments` | `payments` | `List<anc1>` |
| `paymentsCount` | `paymentsCount` | `Integer` |
| `status` | `status` | `s3r1` |

### `dcj`

*Source:* `defpackage/dcj.java` - class

| Field | JSON | Type |
|---|---|---|
| `all` | `all` | `nej` |

### `del1`

*Source:* `defpackage/del1.java` - interface

*(no fields - marker/interface type)*

### `dfg1`

*Source:* `defpackage/dfg1.java` - class

*(no fields - marker/interface type)*

### `dfm`

*Source:* `defpackage/dfm.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `text` | `text` | `String` |
| `title` | `title` | `String` |

### `dg92`

*Source:* `defpackage/dg92.java` - class

| Field | JSON | Type |
|---|---|---|
| `buttonText` | `buttonText` | `String` |
| `id` | `id` | `String` |
| `style` | `style` | `String` |

### `dgm0`

*Source:* `defpackage/dgm0.java` - class

| Field | JSON | Type |
|---|---|---|
| `name` | `name` | `String` |
| `title` | `title` | `String` |

### `dh11`

*Source:* `defpackage/dh11.java` - class

| Field | JSON | Type |
|---|---|---|
| `modificationsList` | `modifications` | `List<ah11>` |

### `dj1`

*Source:* `defpackage/dj1.java` - class - body of `rc90<ej1>`

*(no fields - marker/interface type)*

### `dj8`

*Source:* `defpackage/dj8.java` - class

| Field | JSON | Type |
|---|---|---|
| `status` | `status` | `String` |
| `transDirection` | `transDirection` | `String` |

### `djw1`

*Source:* `defpackage/djw1.java` - class

| Field | JSON | Type |
|---|---|---|
| `screens` | `screens` | `List<cdw1>` |
| `sectionsSettings` | `sectionsSettings` | `List<kkx1>` |

### `dm1`

*Source:* `defpackage/dm1.java` - class

| Field | JSON | Type |
|---|---|---|
| `bodyButton` | `bodyButton` | `cm1` |
| `bottomButton` | `bottomButton` | `wvc2` |
| `headerButton` | `headerButton` | `em1` |

### `dn30`

*Source:* `defpackage/dn30.java` - class

| Field | JSON | Type |
|---|---|---|
| `nameBsSubscriberIdPayment` | `nameBsSubscriberIdPayment` | `String` |
| `serviceIdInfo` | `serviceIdInfo` | `String` |
| `serviceIdPayment` | `serviceIdPayment` | `String` |
| `subscriberId` | `subscriberId` | `String` |

### `do9`

*Source:* `defpackage/do9.java` - class

| Field | JSON | Type |
|---|---|---|
| `buttonText` | `buttonText` | `String` |
| `deeplink` | `deeplink` | `String` |

### `dom`

*Source:* `defpackage/dom.java` - class

| Field | JSON | Type |
|---|---|---|
| `first` | `first` | `String` |

### `dpb2`

*Source:* `defpackage/dpb2.java` - class - body of `rc90<Object>`

*(no fields - marker/interface type)*

### `dt8`

*Source:* `defpackage/dt8.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |

### `Duration`

*Source:* `ru/dgis/sdk/Duration.java` - class

| Field | JSON | Type |
|---|---|---|
| `value` | `value` | `long` |

### `dy3`

*Source:* `defpackage/dy3.java` - class

| Field | JSON | Type |
|---|---|---|
| `actions` | `action` | `List<String>` |
| `name` | `name` | `String` |
| `value` | `value` | `String` |

### `dy70`

*Source:* `defpackage/dy70.java` - class

| Field | JSON | Type |
|---|---|---|
| `actionType` | `actionType` | `String` |
| `autoPayId` | `autopayId` | `String` |

### `dyf1`

*Source:* `defpackage/dyf1.java` - class - body of `rc90<a>`

| Field | JSON | Type |
|---|---|---|
| `confirmedPhones` | `confirmedPhones` | `List<String>` |

### `dyw1`

*Source:* `defpackage/dyw1.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `name` | `name` | `String` |
| `parentRegionName` | `parentRegionName` | `String` |
| `voiceName` | `voiceName` | `String` |

### `dzb`

*Source:* `defpackage/dzb.java` - class - body of `rc90<wub>`

*(no fields - marker/interface type)*

### `dzf0`

*Source:* `defpackage/dzf0.java` - class

| Field | JSON | Type |
|---|---|---|
| `itemRequisites` | `itemRequisites` | `List<qmq1>` |
| `service` | `service` | `yd02` |

### `dzf2`

*Source:* `defpackage/dzf2.java` - class

| Field | JSON | Type |
|---|---|---|
| `subtitle` | `subtitle` | `String` |
| `title` | `title` | `String` |

### `dzl2`

*Source:* `defpackage/dzl2.java` - class

| Field | JSON | Type |
|---|---|---|
| `data` | `data` | `Map<String, Object>` |
| `description` | `description` | `String` |
| `events` | `events` | `List<cva0>` |
| `fields` | `fields` | `List<nec0>` |
| `normalizedProperties` | `normalizedProperties` | `Map<String, Object>` |
| `properties` | `properties` | `Map<String, Object>` |
| `title` | `title` | `String` |
| `type` | `type` | `String` |
| `widgets` | `widgets` | `List<dzl2>` |
| `linkedHashMap` | `linkedHashMap` | `LinkedHashMap` |
| `obj` | `obj` | `Object` |
| `obj` | `obj` | `Object` |

### `e`

*Source:* `defpackage/e.java` - class

*(no fields - marker/interface type)*

### `e0b2`

*Source:* `defpackage/e0b2.java` - class

| Field | JSON | Type |
|---|---|---|
| `left` | `left` | `c0b2` |
| `right` | `right` | `c0b2` |

### `e0d1`

*Source:* `defpackage/e0d1.java` - class

| Field | JSON | Type |
|---|---|---|
| `key` | `key` | `String` |
| `value` | `value` | `String` |

### `e1i0`

*Source:* `defpackage/e1i0.java` - class

| Field | JSON | Type |
|---|---|---|
| `filterId` | `filterId` | `String` |
| `payments` | `payments` | `List<w2d1>` |
| `subtitle` | `subtitle` | `String` |
| `title` | `title` | `String` |

### `e281`

*Source:* `defpackage/e281.java` - interface

*(no fields - marker/interface type)*

### `e2w1`

*Source:* `defpackage/e2w1.java` - class - body of `rc90<a>`

| Field | JSON | Type |
|---|---|---|
| `analytics` | `analytics` | `List<dy3>` |
| `expenses` | `expenses` | `C0015a` |
| `invest` | `invest` | `b` |
| `isVisible` | `isVisible` | `boolean` |
| `profile` | `profile` | `c` |
| `total` | `total` | `d` |
| `averagePercent` | `averagePercent` | `int` |
| `deeplink` | `deeplink` | `String` |
| `description` | `description` | `String` |
| `progressText` | `progressText` | `String` |
| `scoreType` | `scoreType` | `String` |
| `style` | `style` | `String` |
| `targetPercent` | `targetPercent` | `int` |
| `title` | `title` | `String` |
| `buttonText` | `buttonText` | `String` |
| `deeplink` | `deeplink` | `String` |
| `description` | `description` | `String` |
| `icon` | `icon` | `String` |
| `style` | `style` | `String` |
| `title` | `title` | `String` |
| `deeplink` | `deeplink` | `String` |
| `description` | `description` | `String` |
| `score` | `score` | `int` |
| `style` | `style` | `String` |
| `title` | `title` | `String` |
| `actualScore` | `actualScore` | `int` |
| `dateDescription` | `dateDescription` | `String` |
| `deeplink` | `deeplink` | `String` |
| `scoreType` | `scoreType` | `String` |
| `title` | `title` | `String` |

### `e3d0`

*Source:* `defpackage/e3d0.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `name` | `name` | `String` |
| `voiceName` | `voiceName` | `String` |

### `e480`

*Source:* `defpackage/e480.java` - class

| Field | JSON | Type |
|---|---|---|
| `customType` | `customType` | `String` |

### `e51`

*Source:* `defpackage/e51.java` - class

| Field | JSON | Type |
|---|---|---|
| `buy` | `buy` | `hi12` |
| `sell` | `sell` | `hi12` |

### `e680`

*Source:* `defpackage/e680.java` - class

| Field | JSON | Type |
|---|---|---|
| `corporateDetails` | `corporateDetails` | `List<c>` |
| `icon` | `icon` | `String` |
| `subtitle` | `subtitle` | `String` |
| `title` | `title` | `String` |
| `uri` | `uri` | `String` |
| `description` | `description` | `String` |
| `id` | `id` | `long` |
| `name` | `name` | `String` |
| `number` | `number` | `String` |
| `state` | `state` | `String` |
| `actions` | `actions` | `List<a>` |
| `background` | `background` | `j190` |
| `balance` | `balance` | `kz70` |
| `cards` | `cards` | `List<b>` |
| `description` | `description` | `String` |
| `id` | `id` | `long` |
| `name` | `name` | `String` |
| `number` | `number` | `String` |
| `shortOrgName` | `shortOrgName` | `String` |
| `widgets` | `widgets` | `List<d>` |
| `button` | `button` | `String` |
| `desc` | `desc` | `String` |
| `icon` | `icon` | `String` |
| `title` | `title` | `String` |
| `alert` | `alert` | `e` |
| `bodyIcon` | `bodyIcon` | `String` |
| `bodySubtitle` | `bodySubtitle` | `String` |
| `bodyTitle` | `bodyTitle` | `String` |
| `icon` | `icon` | `String` |
| `subtitle` | `subtitle` | `String` |
| `title` | `title` | `String` |
| `type` | `type` | `String` |
| `uri` | `uri` | `String` |

### `e8i0`

*Source:* `defpackage/e8i0.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `iconUrl` | `icon` | `String` |
| `title` | `title` | `String` |

### `e8p1`

*Source:* `defpackage/e8p1.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `int` |
| `recommendPicture` | `recommendPicture` | `String` |
| `recommendText` | `recommendText` | `String` |

### `eam0`

*Source:* `defpackage/eam0.java` - class

| Field | JSON | Type |
|---|---|---|
| `n` | `n` | `Object` |

### `ebd0`

*Source:* `defpackage/ebd0.java` - class

| Field | JSON | Type |
|---|---|---|
| `finesInfo` | `billInfo` | `dbd0` |
| `itemType` | `itemType` | `xyo0` |

### `ed80`

*Source:* `defpackage/ed80.java` - class

| Field | JSON | Type |
|---|---|---|
| `name` | `name` | `String` |
| `path` | `path` | `String` |

### `edh1`

*Source:* `defpackage/edh1.java` - class

| Field | JSON | Type |
|---|---|---|
| `style` | `style` | `String` |
| `title` | `title` | `String` |

### `eec2`

*Source:* `defpackage/eec2.java` - class

| Field | JSON | Type |
|---|---|---|
| `status` | `status` | `String` |

### `eeh1`

*Source:* `defpackage/eeh1.java` - class

| Field | JSON | Type |
|---|---|---|
| `action` | `action` | `tch1` |
| `description` | `description` | `String` |
| `style` | `style` | `String` |
| `title` | `title` | `String` |

### `eel1`

*Source:* `defpackage/eel1.java` - interface

*(no fields - marker/interface type)*

### `egw1`

*Source:* `defpackage/egw1.java` - class

| Field | JSON | Type |
|---|---|---|
| `addPaymentButton` | `addPaymentButton` | `dm1` |
| `contextMenu` | `contextMenu` | `n4s` |
| `payByQRButton` | `payByQRButton` | `wvc2` |
| `reloadButton` | `reloadButton` | `wvc2` |

### `eh11`

*Source:* `defpackage/eh11.java` - class - body of `rc90<dh11>`

*(no fields - marker/interface type)*

### `eh3`

*Source:* `defpackage/eh3.java` - class

| Field | JSON | Type |
|---|---|---|
| `itemName` | `itemName` | `String` |
| `location` | `location` | `String` |
| `logoUrl` | `logoUrl` | `String` |

### `eh80`

*Source:* `defpackage/eh80.java` - class

| Field | JSON | Type |
|---|---|---|
| `autoSubscriptionId` | `autoSubscriptionId` | `String` |
| `offerId` | `offerId` | `String` |

### `ei92`

*Source:* `defpackage/ei92.java` - class

| Field | JSON | Type |
|---|---|---|
| `errorImage` | `errorImage` | `String` |
| `errorMessage` | `errorMessage` | `String` |
| `errorTitle` | `errorTitle` | `String` |
| `statusCode` | `statusCode` | `String` |
| `statusDesc` | `statusDesc` | `String` |

### `ej1`

*Source:* `defpackage/ej1.java` - class

| Field | JSON | Type |
|---|---|---|
| `operations` | `operations` | `List<fj1>` |

### `ek3`

*Source:* `defpackage/ek3.java` - class

| Field | JSON | Type |
|---|---|---|
| `currency` | `currency` | `String` |
| `formattedValue` | `formattedValue` | `String` |
| `value` | `value` | `String` |

### `em1`

*Source:* `defpackage/em1.java` - class

| Field | JSON | Type |
|---|---|---|
| `iconName` | `iconName` | `String` |
| `voiceOverText` | `voiceOverText` | `String` |

### `en30`

*Source:* `defpackage/en30.java` - class - body of `rc90<a>`

| Field | JSON | Type |
|---|---|---|
| `subscriptionStatus` | `subscriptionStatus` | `boolean` |
| `subscriptionUrl` | `subscriptionUrl` | `String` |

### `enx1`

*Source:* `defpackage/enx1.java` - class

| Field | JSON | Type |
|---|---|---|
| `billInfo` | `billInfo` | `nsb` |
| `billsCount` | `billsCount` | `int` |
| `id` | `id` | `String` |
| `image` | `image` | `qpl0` |
| `isGroup` | `isGroup` | `boolean` |
| `items` | `items` | `List<mvo0>` |
| `name` | `name` | `String` |
| `objectId` | `objectId` | `String` |
| `type` | `type` | `String` |

### `eqn0`

*Source:* `defpackage/eqn0.java` - class - body of `rc90<opo1>`

*(no fields - marker/interface type)*

### `es81`

*Source:* `defpackage/es81.java` - class

| Field | JSON | Type |
|---|---|---|
| `image` | `image` | `mv81` |
| `name` | `name` | `String` |
| `options` | `options` | `ez81` |
| `phone` | `phone` | `String` |
| `bankCode` | `bankCode` | `String` |
| `id` | `id` | `String` |
| `image` | `image` | `mv81` |
| `name` | `name` | `String` |
| `options` | `options` | `ez81` |
| `phone` | `phone` | `String` |
| `bankCode` | `bankCode` | `String` |
| `id` | `id` | `String` |
| `image` | `image` | `mv81` |
| `name` | `name` | `String` |
| `options` | `options` | `ez81` |
| `phone` | `phone` | `String` |
| `image` | `image` | `mv81` |
| `name` | `name` | `String` |
| `options` | `options` | `ez81` |
| `image` | `image` | `mv81` |
| `name` | `name` | `String` |
| `options` | `options` | `ez81` |
| `image` | `image` | `mv81` |
| `name` | `name` | `String` |
| `options` | `options` | `ez81` |
| `image` | `image` | `mv81` |
| `name` | `name` | `String` |
| `options` | `options` | `ez81` |
| `image` | `image` | `mv81` |
| `name` | `name` | `String` |
| `options` | `options` | `ez81` |
| `giftsInfo` | `giftsInfo` | `mt81` |
| `id` | `id` | `String` |
| `image` | `image` | `mv81` |
| `name` | `name` | `String` |
| `options` | `options` | `ez81` |
| `counterpartyId` | `counterpartyId` | `String` |
| `id` | `id` | `String` |
| `image` | `image` | `mv81` |
| `name` | `name` | `String` |
| `options` | `options` | `ez81` |
| `phone` | `phone` | `String` |
| `image` | `image` | `mv81` |
| `name` | `name` | `String` |
| `options` | `options` | `ez81` |
| `id` | `id` | `String` |
| `image` | `image` | `mv81` |
| `name` | `name` | `String` |
| `options` | `options` | `ez81` |
| `cardInfo` | `cardInfo` | `jr81` |
| `counterpartyId` | `counterpartyId` | `String` |
| `id` | `id` | `String` |
| `image` | `image` | `mv81` |
| `name` | `name` | `String` |
| `options` | `options` | `ez81` |
| `phone` | `phone` | `String` |
| `id` | `id` | `String` |
| `image` | `image` | `mv81` |
| `name` | `name` | `String` |
| `options` | `options` | `ez81` |
| `phone` | `phone` | `String` |
| `billInfo` | `billInfo` | `fr81` |
| `image` | `image` | `mv81` |
| `name` | `name` | `String` |
| `options` | `options` | `ez81` |
| `providerId` | `groupCode` | `String` |

### `esb`

*Source:* `defpackage/esb.java` - class

| Field | JSON | Type |
|---|---|---|
| `debtPeriod` | `debtPeriod` | `Integer` |
| `status` | `status` | `osb` |
| `totalSum` | `totalSum` | `npe2` |

### `eth`

*Source:* `defpackage/eth.java` - class

| Field | JSON | Type |
|---|---|---|
| `amount` | `amount` | `long` |
| `id` | `id` | `String` |
| `rate` | `rate` | `String` |
| `status` | `status` | `String` |
| `statusText` | `statusText` | `String` |

### `ev30`

*Source:* `defpackage/ev30.java` - class - body of `rc90<vu30>`

*(no fields - marker/interface type)*

### `ew0`

*Source:* `defpackage/ew0.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `/* synthetic */ int` |
| `b` | `b` | `/* synthetic */ Object` |
| `c` | `c` | `/* synthetic */ Object` |
| `d` | `d` | `/* synthetic */ Object` |
| `caiVar` | `caiVar` | `cai` |
| `h8s1Var` | `h8s1Var` | `h8s1` |
| `xtq1Var` | `xtq1Var` | `xtq1` |
| `xtq1Var2` | `xtq1Var2` | `xtq1` |
| `str` | `str` | `String` |
| `c` | `c` | `char` |
| `str` | `str` | `String` |
| `y751Var` | `y751Var` | `y751` |

### `ewc1`

*Source:* `defpackage/ewc1.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `data` | `data` | `gwc1` |
| `format` | `format` | `u7e0` |
| `isVisible` | `isVisible` | `boolean` |
| `name` | `name` | `String` |
| `type` | `type` | `hwc1` |

### `ey70`

*Source:* `defpackage/ey70.java` - class - body of `rc90<wad>`

*(no fields - marker/interface type)*

### `ez81`

*Source:* `defpackage/ez81.java` - class

| Field | JSON | Type |
|---|---|---|
| `actions` | `actions` | `zq81` |

### `f`

*Source:* `defpackage/f.java` - class

*(no fields - marker/interface type)*

### `f0d1`

*Source:* `defpackage/f0d1.java` - class

| Field | JSON | Type |
|---|---|---|
| `actionButtonList` | `actionButtonList` | `List<b0d1>` |
| `iconName` | `iconName` | `String` |
| `text` | `text` | `String` |
| `title` | `title` | `String` |
| `type` | `type` | `String` |

### `f190`

*Source:* `defpackage/f190.java` - class

| Field | JSON | Type |
|---|---|---|
| `first` | `first` | `String` |
| `partition` | `partition` | `int` |

### `f1y0`

*Source:* `defpackage/f1y0.java` - class - body of `rc90<a>`

| Field | JSON | Type |
|---|---|---|
| `agreementBanner` | `agreementBanner` | `d` |
| `faqScreen` | `faqScreen` | `b` |
| `gear` | `gear` | `boolean` |
| `header` | `header` | `c` |
| `recommendPlace` | `recommendPlace` | `String` |
| `scoreDetails` | `scoreDetails` | `e` |
| `surveyWidget` | `surveyWidget` | `f` |
| `title` | `title` | `String` |
| `text` | `text` | `List<String>` |
| `title` | `title` | `String` |
| `widget` | `widget` | `a` |
| `subtitle` | `subtitle` | `String` |
| `text` | `text` | `String` |
| `score` | `score` | `a` |
| `tree` | `tree` | `b` |
| `webChart` | `webChart` | `C0016c` |
| `score` | `score` | `int` |
| `subtitle` | `subtitle` | `String` |
| `title` | `title` | `String` |
| `imageUrl` | `imageUrl` | `String` |
| `subtitle` | `subtitle` | `String` |
| `title` | `title` | `String` |
| `faq` | `faq` | `a` |
| `subtitle` | `subtitle` | `String` |
| `title` | `title` | `String` |
| `text` | `text` | `String` |
| `title` | `title` | `String` |
| `button` | `button` | `String` |
| `deeplink` | `deeplink` | `String` |
| `text` | `text` | `String` |
| `sections` | `sections` | `List<a>` |
| `title` | `title` | `String` |
| `deeplink` | `deeplink` | `String` |
| `description` | `description` | `String` |
| `iconId` | `iconId` | `String` |
| `id` | `id` | `String` |
| `name` | `name` | `String` |
| `plmScore` | `plmScore` | `Integer` |
| `score` | `score` | `Integer` |
| `showAlert` | `showAlert` | `Boolean` |
| `description` | `description` | `String` |
| `properties` | `properties` | `a` |
| `title` | `title` | `String` |
| `type` | `type` | `String` |
| `buttonName` | `buttonName` | `String` |
| `deeplink` | `deeplink` | `String` |
| `deeplinkBeta` | `deeplinkBeta` | `String` |
| `launcherFeatureName` | `launcherFeatureName` | `String` |
| `launcherFeatureNameBeta` | `launcherFeatureNameBeta` | `String` |

### `f480`

*Source:* `defpackage/f480.java` - class

| Field | JSON | Type |
|---|---|---|
| `codeRecipientSBOL` | `codeRecipientSBOL` | `String` |
| `codeService` | `codeService` | `String` |

### `f4r`

*Source:* `defpackage/f4r.java` - class

| Field | JSON | Type |
|---|---|---|
| `confirmInfo` | `confirmInfo` | `d3r` |
| `isIvrAvailable` | `isIvrAvailable` | `boolean` |

### `f571`

*Source:* `defpackage/f571.java` - class - body of `rc90<p471>`

*(no fields - marker/interface type)*

### `f580`

*Source:* `defpackage/f580.java` - class

*(no fields - marker/interface type)*

### `f5v`

*Source:* `defpackage/f5v.java` - class - body of `rc90<b>`

| Field | JSON | Type |
|---|---|---|
| `actions` | `actions` | `List<c>` |
| `description` | `description` | `String` |
| `title` | `title` | `String` |
| `balance` | `balance` | `String` |
| `banners` | `banners` | `List<a>` |
| `buttonRows` | `buttons` | `List<d>` |
| `description` | `description` | `String` |
| `history` | `historyOperations` | `List<e>` |
| `id` | `id` | `String` |
| `message` | `message` | `f` |
| `subtitle` | `subtitle` | `String` |
| `title` | `title` | `String` |
| `actions` | `actions` | `List<c>` |
| `description` | `description` | `String` |
| `documentToken` | `token` | `String` |
| `icon` | `icon` | `String` |
| `iconStyle` | `style` | `String` |
| `id` | `id` | `String` |
| `title` | `title` | `String` |
| `type` | `type` | `a` |
| `workflowParams` | `workflow` | `g` |
| `typeName` | `typeName` | `String` |
| `row` | `row` | `List<c>` |
| `date` | `date` | `String` |
| `description` | `description` | `String` |
| `form` | `form` | `String` |
| `state` | `state` | `String` |
| `stateCategory` | `stateCategory` | `String` |
| `stateDescription` | `stateDescription` | `String` |
| `to` | `to` | `String` |
| `workflow` | `workflow` | `g` |
| `icon` | `icon` | `String` |
| `text` | `text` | `String` |
| `title` | `title` | `String` |
| `type` | `type` | `String` |
| `flowName` | `name` | `String` |
| `flowPath` | `path` | `String` |
| `params` | `params` | `List<a>` |
| `name` | `name` | `String` |
| `value` | `value` | `String` |

### `f680`

*Source:* `defpackage/f680.java` - class

| Field | JSON | Type |
|---|---|---|
| `ids` | `ids` | `List<Long>` |

### `f791`

*Source:* `defpackage/f791.java` - class - body of `rc90<d291>`

*(no fields - marker/interface type)*

### `f7v`

*Source:* `defpackage/f7v.java` - class

| Field | JSON | Type |
|---|---|---|
| `caption` | `caption` | `String` |
| `rating` | `rating` | `Integer` |
| `ratingScales` | `ratingScales` | `List<pc80>` |
| `title` | `title` | `String` |

### `f930`

*Source:* `defpackage/f930.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `subtitle` | `subtitle` | `String` |
| `title` | `title` | `String` |

### `fbd0`

*Source:* `defpackage/fbd0.java` - class

| Field | JSON | Type |
|---|---|---|
| `items` | `items` | `List<ebd0>` |
| `objectId` | `objectId` | `String` |
| `profileId` | `profileId` | `String` |

### `fcb2`

*Source:* `defpackage/fcb2.java` - class

| Field | JSON | Type |
|---|---|---|
| `deeplink` | `deeplink` | `String` |
| `launcherFeatureName` | `launcherFeatureName` | `String` |
| `title` | `title` | `String` |

### `fcj`

*Source:* `defpackage/fcj.java` - class

| Field | JSON | Type |
|---|---|---|
| `areAssetsCollapsed` | `areAssetsCollapsed` | `Boolean` |

### `fdh1`

*Source:* `defpackage/fdh1.java` - class

| Field | JSON | Type |
|---|---|---|
| `dataLoad` | `dataLoad` | `edh1` |
| `forts` | `forts` | `qdh1` |
| `groups` | `groups` | `List<gdh1>` |
| `title` | `title` | `String` |

### `fe8`

*Source:* `defpackage/fe8.java` - class

| Field | JSON | Type |
|---|---|---|
| `accountFrom` | `accountFrom` | `s40` |
| `amount` | `amount` | `ek3` |
| `autopayStatus` | `autopayStatus` | `mk92` |
| `autopayType` | `autopayType` | `gzf2` |
| `cardFrom` | `cardFrom` | `hai` |
| `id` | `id` | `String` |
| `irreducibleAmount` | `irreducibleAmount` | `ek3` |
| `isAccelerationAvailable` | `isAccelerationAvailable` | `Boolean` |
| `limitAmount` | `limitAmount` | `ek3` |
| `maxSumOfThePayment` | `maxSumOfThePayment` | `ek3` |
| `maxSumWrite` | `maxSumWrite` | `ek3` |
| `name` | `name` | `String` |
| `nextPayDate` | `nextPayDate` | `String` |
| `payDay` | `payDay` | `hyb1` |
| `period` | `period` | `String` |
| `recipient` | `recipient` | `z0p1` |
| `startDate` | `startDate` | `String` |
| `updateDate` | `updateDate` | `String` |
| `z0p1Var2` | `z0p1Var2` | `z0p1` |
| `ek3Var6` | `ek3Var6` | `ek3` |

### `fec2`

*Source:* `defpackage/fec2.java` - class - body of `rc90<eec2>`

*(no fields - marker/interface type)*

### `feg1`

*Source:* `defpackage/feg1.java` - class

| Field | JSON | Type |
|---|---|---|
| `balance` | `balance` | `BigDecimal` |
| `number` | `number` | `String` |
| `owner` | `owner` | `String` |

### `ffh1`

*Source:* `defpackage/ffh1.java` - class

| Field | JSON | Type |
|---|---|---|
| `launcherFeatureName` | `launcherFeatureName` | `String` |
| `link` | `link` | `vch1` |
| `title` | `title` | `String` |
| `type` | `type` | `String` |

### `File`

*Source:* `ru/dgis/sdk/File.java` - class

*(no fields - marker/interface type)*

### `fj1`

*Source:* `defpackage/fj1.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `status` | `status` | `String` |
| `step` | `step` | `String` |
| `type` | `type` | `String` |

### `fjk1`

*Source:* `defpackage/fjk1.java` - class

| Field | JSON | Type |
|---|---|---|
| `body` | `body` | `jbd` |
| `error` | `error` | `gga0` |
| `success` | `success` | `boolean` |

### `fkn0`

*Source:* `defpackage/fkn0.java` - class

| Field | JSON | Type |
|---|---|---|
| `currentDate` | `currentDate` | `boolean` |
| `date` | `date` | `Date` |
| `faceValuePrice` | `faceValuePrice` | `p5j1` |
| `price` | `price` | `BigDecimal` |

### `fl5`

*Source:* `defpackage/fl5.java` - class - body of `rc90<gl5>`

*(no fields - marker/interface type)*

### `fqm0`

*Source:* `defpackage/fqm0.java` - class

| Field | JSON | Type |
|---|---|---|
| `buttonTitle` | `buttonTitle` | `String` |
| `description` | `description` | `String` |
| `title` | `title` | `String` |
| `values` | `values` | `List<bkm0>` |

### `fr11`

*Source:* `defpackage/fr11.java` - class

| Field | JSON | Type |
|---|---|---|
| `currency` | `currency` | `String` |
| `value` | `value` | `BigDecimal` |

### `fr81`

*Source:* `defpackage/fr81.java` - class

| Field | JSON | Type |
|---|---|---|
| `status` | `status` | `gr81` |
| `totalSum` | `totalSum` | `hr81` |

### `fsl1`

*Source:* `defpackage/fsl1.java` - class - body of `rc90<e>`

| Field | JSON | Type |
|---|---|---|
| `amount` | `amount` | `String` |
| `currency` | `currency` | `String` |
| `aiWidgetData` | `AIWidgetData` | `a` |
| `capitalOnDate` | `capitalOnDate` | `List<f>` |
| `isProfitAvailable` | `isProfitAvailable` | `boolean` |
| `keyMetrics` | `keyMetrics` | `j` |
| `maxDate` | `maxDate` | `String` |
| `minDate` | `minDate` | `String` |
| `productsT0` | `productsT0` | `n` |
| `widgetsData` | `widgetsData` | `q` |
| `assetClassGroups` | `assetClassGroups` | `List<m>` |
| `currencyGroups` | `currencyGroups` | `List<m>` |
| `productTypeGroups` | `productTypeGroups` | `List<m>` |
| `groupKeyMetrics` | `groupKeyMetrics` | `b` |
| `totalKeyMetrics` | `totalKeyMetrics` | `d` |
| `allTimeMetric` | `allTimeMetric` | `String` |
| `code` | `code` | `String` |
| `widgets` | `metricWidgets` | `List<c>` |
| `yearMetric` | `yearMetric` | `String` |
| `assetClassMetrics` | `assetClassMetrics` | `List<a>` |
| `currencyMetrics` | `currencyMetrics` | `List<a>` |
| `productTypeMetrics` | `productTypeMetrics` | `List<a>` |
| `header` | `header` | `String` |
| `metricValue` | `metricValue` | `String` |
| `subheader` | `subheader` | `String` |
| `allTimeMetric` | `allTimeMetric` | `String` |
| `widgets` | `metricWidgets` | `List<c>` |
| `yearMetric` | `yearMetric` | `String` |
| `amountT0` | `amountT0` | `b` |
| `capitalOnDateWidget` | `capitalOnDateWidget` | `List<a>` |
| `delta` | `delta` | `b` |
| `deltaWidgetHeader` | `deltaWidgetHeader` | `String` |
| `profitWidgetHeader` | `profitWidgetHeader` | `String` |
| `profits` | `profits` | `wtm1` |
| `todayWidgetHeader` | `todayWidgetHeader` | `String` |
| `amounts` | `amounts` | `b` |
| `historyDate` | `historyDate` | `String` |
| `code` | `code` | `String` |
| `name` | `name` | `String` |
| `summValue` | `summValue` | `b` |
| `code` | `code` | `String` |
| `color` | `color` | `String` |
| `name` | `name` | `String` |
| `profits` | `profits` | `List<wtm1>` |
| `amounts` | `amounts` | `b` |
| `consistOf` | `consistOf` | `g` |
| `infoMessageId` | `infoMessageId` | `String` |
| `payoutsContent` | `payoutsContent` | `k` |
| `productTypeGroups` | `productTypeGroups` | `List<a>` |
| `todayHeader` | `todayHeader` | `String` |
| `amounts` | `amounts` | `b` |
| `code` | `code` | `String` |
| `infoMessageId` | `infoMessageId` | `String` |
| `payoutsContent` | `payoutsContent` | `k` |
| `weight` | `weight` | `String` |
| `code` | `code` | `String` |
| `color` | `color` | `String` |
| `name` | `name` | `String` |
| `showPlus` | `showPlus` | `boolean` |
| `value` | `value` | `b` |
| `benchmarksContentOnDate` | `benchmarksContentOnDate` | `xtm1` |
| `benchmarksOnDate` | `benchmarksOnDate` | `List<d>` |
| `dateHeader` | `dateHeader` | `String` |
| `groupsOnDate` | `groupsOnDate` | `i` |
| `historyDate` | `historyDate` | `String` |
| `infoMessageId` | `infoMessageId` | `String` |
| `totalAmounts` | `totalAmounts` | `p` |
| `header` | `header` | `String` |
| `paragraphs` | `paragraphs` | `List<String>` |
| `subHeader` | `subHeader` | `String` |
| `toggles` | `toggles` | `List<o>` |
| `actualDateDescription` | `actualDateDescription` | `String` |
| `color` | `color` | `String` |
| `payoutsDetails` | `payoutsDetails` | `l` |
| `showPlus` | `showPlus` | `boolean` |
| `totalPayout` | `totalPayout` | `b` |
| `widgetHeader` | `widgetHeader` | `String` |
| `analyticsParam` | `analyticsParam` | `String` |
| `buttons` | `buttons` | `List<C0017a>` |
| `deeplink` | `deeplink` | `String` |
| `icon` | `icon` | `String` |
| `text` | `text` | `String` |
| `title` | `title` | `String` |
| `voiceText` | `voiceText` | `String` |
| `voiceTitle` | `voiceTitle` | `String` |
| `analyticsParam` | `analyticsParam` | `String` |
| `deeplink` | `deeplink` | `String` |
| `text` | `text` | `String` |
| `actualDateDescription` | `actualDateDescription` | `String` |
| `events` | `events` | `List<h>` |
| `header` | `header` | `String` |
| `messageId` | `messageId` | `String` |
| `subHeader` | `subHeader` | `String` |
| `events` | `events` | `List<h>` |
| `header` | `header` | `String` |
| `messageId` | `messageId` | `String` |
| `subHeader` | `subHeader` | `String` |
| `amounts` | `amounts` | `List<vtm1>` |
| `balanceChanges` | `balanceChanges` | `List<sxl1>` |
| `balanceChangesContent` | `balanceChangesContent` | `c` |
| `consistOf` | `consistOf` | `g` |
| `delta` | `delta` | `b` |
| `deltaHistoryColor` | `deltaHistoryColor` | `String` |
| `deltaHistoryHeader` | `deltaHistoryHeader` | `String` |
| `deltaHistoryShowPlus` | `deltaHistoryShowPlus` | `Boolean` |
| `payoutsContent` | `payoutsContent` | `k` |
| `profits` | `profits` | `List<wtm1>` |
| `amounts` | `amounts` | `List<vtm1>` |
| `balanceChanges` | `balanceChanges` | `List<sxl1>` |
| `balanceChangesContent` | `balanceChangesContent` | `c` |
| `code` | `code` | `String` |
| `count` | `count` | `int` |
| `countWithoutCredits` | `countWithoutCredit` | `int` |
| `delta` | `delta` | `b` |
| `deltaHistoryColor` | `deltaHistoryColor` | `String` |
| `deltaHistoryHeader` | `deltaHistoryHeader` | `String` |
| `deltaHistoryShowPlus` | `deltaHistoryShowPlus` | `Boolean` |
| `infoMessageId` | `infoMessageId` | `String` |
| `name` | `name` | `String` |
| `payoutsContent` | `payoutsContent` | `k` |
| `profits` | `profits` | `List<wtm1>` |
| `showInHalfYear` | `showInHalfyear` | `Boolean` |
| `showInMonth` | `showInMonth` | `Boolean` |
| `showInQuarter` | `showInQuarter` | `Boolean` |
| `showInYear` | `showInYear` | `Boolean` |
| `bool6` | `bool6` | `Boolean` |
| `bool7` | `bool7` | `Boolean` |

### `fth`

*Source:* `defpackage/fth.java` - class

| Field | JSON | Type |
|---|---|---|
| `documents` | `documents` | `List<eth>` |

### `fuc2`

*Source:* `defpackage/fuc2.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `Text.SimpleText` |
| `b` | `b` | `SegmentTextColorToken` |
| `c` | `c` | `cyc2` |
| `d` | `d` | `Text.SimpleText` |
| `z` | `z` | `String` |
| `z` | `z` | `String` |

### `fui2`

*Source:* `defpackage/fui2.java` - class

| Field | JSON | Type |
|---|---|---|
| `color` | `color` | `String` |
| `makeName` | `makeName` | `String` |
| `modelName` | `modelName` | `String` |
| `yearOfProduction` | `yearOfProduction` | `String` |

### `fum1`

*Source:* `defpackage/fum1.java` - class

| Field | JSON | Type |
|---|---|---|
| `marketplaceCode` | `marketplaceCode` | `String` |
| `marketplaceContent` | `marketplaceContent` | `List<a>` |
| `deeplink` | `deeplink` | `String` |
| `launcherFeatureName` | `launcherFeatureName` | `String` |
| `title` | `title` | `String` |
| `type` | `type` | `String` |
| `bottomSheetLinks` | `bottomsheetLinks` | `List<a>` |
| `code` | `code` | `String` |
| `csi` | `csi` | `b` |
| `deeplink` | `deeplink` | `String` |
| `fullScreenShow` | `fullScreenShow` | `Boolean` |
| `header` | `header` | `String` |
| `iconCode` | `iconCode` | `String` |
| `iconDS` | `iconDS` | `String` |
| `messageId` | `messageId` | `String` |
| `subheader` | `subheader` | `String` |
| `text` | `text` | `String` |
| `title` | `title` | `String` |

### `fwc1`

*Source:* `defpackage/fwc1.java` - class

| Field | JSON | Type |
|---|---|---|
| `value` | `value` | `String` |

### `fz0`

*Source:* `defpackage/fz0.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `location` | `location` | `String` |
| `style` | `style` | `String` |
| `title` | `title` | `String` |
| `type` | `type` | `String` |
| `url` | `url` | `String` |

### `fzf2`

*Source:* `defpackage/fzf2.java` - class

| Field | JSON | Type |
|---|---|---|
| `name` | `name` | `String` |
| `subtitle` | `subtitle` | `String` |
| `title` | `title` | `String` |

### `g`

*Source:* `defpackage/g.java` - class

| Field | JSON | Type |
|---|---|---|
| `d` | `d` | `j` |
| `e` | `e` | `j` |
| `f` | `f` | `j` |
| `g` | `g` | `j` |
| `h` | `h` | `boolean` |
| `sb` | `sb` | `String` |

### `g080`

*Source:* `defpackage/g080.java` - class

| Field | JSON | Type |
|---|---|---|
| `cardId` | `cardId` | `String` |
| `description` | `description` | `String` |

### `g0b2`

*Source:* `defpackage/g0b2.java` - class

| Field | JSON | Type |
|---|---|---|
| `details` | `details` | `List<e0b2>` |
| `title` | `title` | `String` |

### `g0d1`

*Source:* `defpackage/g0d1.java` - class

| Field | JSON | Type |
|---|---|---|
| `infoModel` | `infoModel` | `vom0` |
| `screenSettings` | `screenSettings` | `egw1` |

### `g1b2`

*Source:* `defpackage/g1b2.java` - class

| Field | JSON | Type |
|---|---|---|
| `portfolioItems` | `portfolioItems` | `List<h1b2>` |
| `title` | `title` | `String` |

### `g1d1`

*Source:* `defpackage/g1d1.java` - class

| Field | JSON | Type |
|---|---|---|
| `style` | `style` | `String` |
| `text` | `text` | `String` |

### `g291`

*Source:* `defpackage/g291.java` - class

*(no fields - marker/interface type)*

### `g3q1`

*Source:* `defpackage/g3q1.java` - class - body of `rc90<Object>`

*(no fields - marker/interface type)*

### `g3r1`

*Source:* `defpackage/g3r1.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `description` | `description` | `String` |

### `g480`

*Source:* `defpackage/g480.java` - class

| Field | JSON | Type |
|---|---|---|
| `logoUrl` | `logoUrl` | `String` |
| `name` | `name` | `String` |
| `shortcutAction` | `shortcutAction` | `d480` |

### `g4u`

*Source:* `defpackage/g4u.java` - class - body of `rc90<a>`

| Field | JSON | Type |
|---|---|---|
| `output` | `output` | `b` |
| `result` | `result` | `String` |
| `fields` | `fields` | `Map<String, String>` |
| `screens` | `screens` | `List<c>` |
| `footer` | `footer` | `List<dzl2>` |
| `header` | `header` | `List<dzl2>` |
| `properties` | `properties` | `Map<String, Object>` |
| `title` | `title` | `String` |
| `type` | `type` | `String` |
| `widgets` | `widgets` | `List<dzl2>` |

### `g571`

*Source:* `defpackage/g571.java` - class - body of `rc90<q471>`

*(no fields - marker/interface type)*

### `g680`

*Source:* `defpackage/g680.java` - class - body of `rc90<e680>`

*(no fields - marker/interface type)*

### `g7v`

*Source:* `defpackage/g7v.java` - class - body of `rc90<f7v>`

*(no fields - marker/interface type)*

### `g8x1`

*Source:* `defpackage/g8x1.java` - class

| Field | JSON | Type |
|---|---|---|
| `blocks` | `blocks` | `List<trc>` |
| `data` | `data` | `b100` |
| `id` | `sectionId` | `String` |
| `isShowBackground` | `showBackground` | `Boolean` |
| `isUseDefaultFactory` | `useDefaultFactory` | `Boolean` |
| `order` | `order` | `Integer` |

### `ga20`

*Source:* `defpackage/ga20.java` - class

| Field | JSON | Type |
|---|---|---|
| `updateRequest` | `updateRequests` | `List<xjh2>` |

### `ga90`

*Source:* `defpackage/ga90.java` - class

| Field | JSON | Type |
|---|---|---|
| `blockTitle` | `blockTitle` | `String` |
| `subCatalog` | `subCatalog` | `List<qa90>` |

### `gan`

*Source:* `defpackage/gan.java` - class

| Field | JSON | Type |
|---|---|---|
| `address` | `address` | `String` |
| `issuedBy` | `issuedBy` | `String` |

### `gb80`

*Source:* `defpackage/gb80.java` - class

| Field | JSON | Type |
|---|---|---|
| `mainScreenType` | `mainScreenType` | `String` |
| `productState` | `productState` | `String` |
| `ratingState` | `rating` | `String` |

### `gbd0`

*Source:* `defpackage/gbd0.java` - class

*(no fields - marker/interface type)*

### `gbj`

*Source:* `defpackage/gbj.java` - class

| Field | JSON | Type |
|---|---|---|
| `actions` | `actions` | `List<List<raj>>` |
| `assets` | `assets` | `List<xaj>` |
| `empty` | `empty` | `paj` |
| `iir` | `iir` | `ubj` |
| `investGoal` | `investGoal` | `ybj` |
| `margin` | `margin` | `acj` |
| `parameters` | `parameters` | `fcj` |
| `robo` | `robo` | `paj` |
| `survey` | `survey` | `icj` |

### `gd90`

*Source:* `defpackage/gd90.java` - class

| Field | JSON | Type |
|---|---|---|
| `filterCards` | `filterCardsList` | `List<z2d0>` |
| `filterCategoriesList` | `filterCategoriesList` | `List<a3d0>` |
| `filterOthers` | `filterOthersList` | `List<v4d0>` |
| `filterPersons` | `filterPersonsList` | `List<b5d0>` |
| `filterTransactionAccounts` | `filterTransactionAccountsList` | `List<b3d0>` |
| `filterType` | `filterType` | `String` |
| `openBankingFilter` | `openBankingFilter` | `String` |

### `gdh1`

*Source:* `defpackage/gdh1.java` - class

| Field | JSON | Type |
|---|---|---|
| `items` | `items` | `List<hdh1>` |
| `title` | `title` | `String` |

### `gdw1`

*Source:* `defpackage/gdw1.java` - class

| Field | JSON | Type |
|---|---|---|
| `hasPromo` | `hasPromo` | `Boolean` |
| `id` | `id` | `String` |
| `sections` | `sections` | `List<k8x1>` |

### `geg1`

*Source:* `defpackage/geg1.java` - class

| Field | JSON | Type |
|---|---|---|
| `account` | `account` | `feg1` |
| `description` | `description` | `String` |
| `isSecret` | `isSecret` | `boolean` |
| `pictureUrl` | `pictureUrl` | `String` |
| `price` | `price` | `BigDecimal` |
| `progressBarPercent` | `progressBarPercent` | `Integer` |
| `sourceUrl` | `sourceUrl` | `String` |
| `title` | `title` | `String` |

### `GeoPoint`

*Source:* `ru/dgis/sdk/coordinates/GeoPoint.java` - class

| Field | JSON | Type |
|---|---|---|
| `latitude` | `latitude` | `Latitude` |
| `longitude` | `longitude` | `Longitude` |

### `gg92`

*Source:* `defpackage/gg92.java` - class

| Field | JSON | Type |
|---|---|---|
| `avatar` | `avatar` | `String` |
| `button` | `button` | `ig92` |
| `feature` | `feature` | `String` |
| `subtitle` | `subtitle` | `String` |
| `title` | `title` | `String` |

### `gga0`

*Source:* `defpackage/gga0.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `system` | `system` | `String` |
| `text` | `text` | `String` |
| `title` | `title` | `String` |
| `uuid` | `uuid` | `String` |

### `gh92`

*Source:* `defpackage/gh92.java` - class

| Field | JSON | Type |
|---|---|---|
| `content` | `content` | `List<wf92>` |
| `description` | `description` | `String` |
| `footer` | `footer` | `bg92` |
| `header` | `header` | `gg92` |
| `screenId` | `screenId` | `String` |

### `ghe0`

*Source:* `defpackage/ghe0.java` - class

| Field | JSON | Type |
|---|---|---|
| `documentId` | `documentId` | `String` |
| `documentType` | `documentType` | `String` |

### `gko`

*Source:* `defpackage/gko.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `Object` |
| `b` | `b` | `Object` |
| `c` | `c` | `Object` |
| `arrayList` | `arrayList` | `ArrayList` |
| `pair` | `pair` | `Pair` |
| `t` | `t` | `int` |
| `j` | `j` | `long` |
| `qpdVar` | `qpdVar` | `Object` |
| `loudnessCodecController` | `loudnessCodecController` | `LoudnessCodecController` |
| `i` | `i` | `int` |
| `i2` | `i2` | `int` |
| `i3` | `i3` | `int` |
| `i4` | `i4` | `int` |
| `i5` | `i5` | `int` |

### `gl5`

*Source:* `defpackage/gl5.java` - class

| Field | JSON | Type |
|---|---|---|
| `acceptableFormsList` | `acceptableForms` | `List<p7e0>` |
| `cancelable` | `cancelable` | `Boolean` |
| `changeForm` | `changeForm` | `Boolean` |
| `clientDate` | `clientDate` | `String` |
| `clientMessageText` | `msgText` | `String` |
| `complianceInfo` | `complianceInfo` | `x3q` |
| `createDate` | `createDate` | `String` |
| `csi` | `csiWidget` | `r2x` |
| `extendedResponseForms` | `responseFormsExt` | `List<mnb0>` |
| `finishDate` | `finishDate` | `String` |
| `id` | `id` | `String` |
| `num` | `num` | `String` |
| `requestsList` | `requests` | `List<pjq1>` |
| `responseFormsList` | `responseForms` | `List<p7e0>` |
| `solutionsList` | `solution` | `List<xz72>` |
| `status` | `status` | `String` |
| `subjectsList` | `subjects` | `List<String>` |
| `x3qVar2` | `x3qVar2` | `x3q` |
| `r2xVar2` | `r2xVar2` | `r2x` |
| `str8` | `str8` | `String` |
| `gl5Var2` | `gl5Var2` | `gl5` |
| `bool3` | `bool3` | `Boolean` |
| `str9` | `str9` | `String` |
| `str10` | `str10` | `String` |
| `str11` | `str11` | `String` |
| `str12` | `str12` | `String` |
| `str13` | `str13` | `String` |
| `list7` | `list7` | `List` |
| `str14` | `str14` | `String` |
| `bool4` | `bool4` | `Boolean` |
| `list8` | `list8` | `List` |
| `list9` | `list9` | `List` |
| `list10` | `list10` | `List` |
| `list11` | `list11` | `List` |
| `list12` | `list12` | `List` |

### `glc0`

*Source:* `defpackage/glc0.java` - class - body of `rc90<Object>`

*(no fields - marker/interface type)*

### `gob1`

*Source:* `defpackage/gob1.java` - interface

*(no fields - marker/interface type)*

### `gom`

*Source:* `defpackage/gom.java` - class

| Field | JSON | Type |
|---|---|---|
| `additionalParams` | `additionalParams` | `List<bom>` |
| `category` | `category` | `s2d0` |
| `clientRegion` | `clientRegion` | `e3d0` |
| `elements` | `elements` | `List<iom>` |
| `pagination` | `pagination` | `dom` |
| `title` | `title` | `String` |

### `goo1`

*Source:* `defpackage/goo1.java` - class

| Field | JSON | Type |
|---|---|---|
| `deeplinkPath` | `deeplinkPath` | `String` |

### `gp3`

*Source:* `defpackage/gp3.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `/* synthetic */ eel1` |

### `gqc`

*Source:* `defpackage/gqc.java` - class

| Field | JSON | Type |
|---|---|---|
| `icon` | `icon` | `String` |
| `iconTint` | `iconTint` | `String` |
| `id` | `id` | `String` |
| `title` | `title` | `String` |

### `gqj1`

*Source:* `defpackage/gqj1.java` - class - body of `rc90<poj1>`

*(no fields - marker/interface type)*

### `gr81`

*Source:* `defpackage/gr81.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `message` | `message` | `String` |

### `gra0`

*Source:* `defpackage/gra0.java` - class - body of `rc90<zqa0>`

*(no fields - marker/interface type)*

### `gth`

*Source:* `defpackage/gth.java` - class - body of `rc90<fth>`

*(no fields - marker/interface type)*

### `gti0`

*Source:* `defpackage/gti0.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `title` | `title` | `String` |

### `gwc1`

*Source:* `defpackage/gwc1.java` - class

| Field | JSON | Type |
|---|---|---|
| `value` | `value` | `String` |

### `gwp1`

*Source:* `defpackage/gwp1.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `oc20` |
| `issuer` | `issuer` | `nuo0` |
| `nameButton` | `nameButton` | `String` |
| `releaseSolution` | `releaseSolution` | `rwp1` |
| `survey` | `survey` | `fcb2` |
| `type` | `type` | `f930` |

### `gws0`

*Source:* `defpackage/gws0.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `eventForAnalytic` | `eventForAnalytic` | `String` |
| `icon` | `icon` | `String` |
| `style` | `style` | `String` |
| `title` | `title` | `String` |
| `uri` | `url` | `String` |

### `gxs0`

*Source:* `defpackage/gxs0.java` - class - body of `rc90<hxs0>`

*(no fields - marker/interface type)*

### `gyq1`

*Source:* `defpackage/gyq1.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `long` |
| `isTargetProduct` | `targetProduct` | `boolean` |
| `links` | `links` | `List<hyq1>` |
| `newLink` | `newLink` | `d3r1` |

### `gzf2`

*Source:* `defpackage/gzf2.java` - class

| Field | JSON | Type |
|---|---|---|
| `subType` | `subtype` | `String` |
| `type` | `type` | `String` |

### `h`

*Source:* `defpackage/h.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `rt` |
| `b` | `b` | `int` |

### `h0d1`

*Source:* `defpackage/h0d1.java` - class

| Field | JSON | Type |
|---|---|---|
| `metricsList` | `metricsList` | `List<m0d1>` |
| `sectionList` | `sectionList` | `List<o0d1>` |

### `h1b2`

*Source:* `defpackage/h1b2.java` - class

| Field | JSON | Type |
|---|---|---|
| `UPnL` | `UPnL` | `ad6` |
| `UPnLPct` | `UPnLPct` | `ad6` |
| `agreementNumber` | `agreementNumber` | `String` |
| `agreementType` | `agreementType` | `String` |
| `cost` | `cost` | `ad6` |
| `count` | `count` | `String` |
| `currentPrice` | `currentPrice` | `ad6` |
| `purchasePrice` | `purchasePrice` | `ad6` |
| `title` | `title` | `String` |

### `h26`

*Source:* `defpackage/h26.java` - class - body of `rc90<a26>`

*(no fields - marker/interface type)*

### `h3f2`

*Source:* `defpackage/h3f2.java` - class

| Field | JSON | Type |
|---|---|---|
| `number` | `number` | `String` |

### `h3r1`

*Source:* `defpackage/h3r1.java` - class

| Field | JSON | Type |
|---|---|---|
| `endDate` | `endDate` | `String` |
| `freeNotifications` | `freeNotifications` | `Boolean` |
| `name` | `name` | `String` |
| `price` | `price` | `String` |

### `h480`

*Source:* `defpackage/h480.java` - class

| Field | JSON | Type |
|---|---|---|
| `byUFS` | `byUFS` | `boolean` |
| `serviceId` | `serviceId` | `String` |

### `h580`

*Source:* `defpackage/h580.java` - class

*(no fields - marker/interface type)*

### `h611`

*Source:* `defpackage/h611.java` - class

| Field | JSON | Type |
|---|---|---|
| `subtitle` | `subtitle` | `String` |
| `title` | `title` | `String` |
| `value` | `value` | `ili2` |

### `h6j1`

*Source:* `defpackage/h6j1.java` - class - body of `rc90<y5j1>`

*(no fields - marker/interface type)*

### `h6s1`

*Source:* `defpackage/h6s1.java` - class - body of `rc90<iim2>`

*(no fields - marker/interface type)*

### `h700`

*Source:* `defpackage/h700.java` - class

| Field | JSON | Type |
|---|---|---|
| `period` | `period` | `String` |
| `title` | `title` | `String` |

### `h7k2`

*Source:* `defpackage/h7k2.java` - class

| Field | JSON | Type |
|---|---|---|
| `walletInfo` | `walletInfo` | `List<i7k2>` |

### `h7o`

*Source:* `defpackage/h7o.java` - class

*(no fields - marker/interface type)*

### `h8s1`

*Source:* `defpackage/h8s1.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `uqv1` |
| `b` | `b` | `luc2` |
| `c` | `c` | `luc2` |
| `d` | `d` | `vp8` |
| `e` | `e` | `del1` |

### `h9i1`

*Source:* `defpackage/h9i1.java` - class

| Field | JSON | Type |
|---|---|---|
| `absence` | `absence` | `a` |
| `divisionAddress` | `divisionAddress` | `String` |
| `divisionName` | `divisionName` | `String` |
| `divisionNumber` | `divisionNumber` | `String` |
| `divisionPhone` | `divisionPhone` | `String` |
| `email` | `email` | `String` |
| `firstName` | `firstName` | `String` |
| `lastName` | `lastName` | `String` |
| `managerId` | `managerId` | `String` |
| `midName` | `midName` | `String` |
| `status` | `status` | `String` |
| `timeZone` | `timeZone` | `String` |
| `endDate` | `endDate` | `String` |
| `startDate` | `startDate` | `String` |

### `h9o`

*Source:* `defpackage/h9o.java` - class

| Field | JSON | Type |
|---|---|---|
| `objects` | `objects` | `List<cwn>` |

### `ha20`

*Source:* `defpackage/ha20.java` - class - body of `rc90<ia20>`

*(no fields - marker/interface type)*

### `ha90`

*Source:* `defpackage/ha90.java` - class

| Field | JSON | Type |
|---|---|---|
| `blocks` | `blocks` | `List<ga90>` |
| `pagination` | `pagination` | `f190` |

### `hai`

*Source:* `defpackage/hai.java` - class

| Field | JSON | Type |
|---|---|---|
| `accountNumber` | `accountNumber` | `String` |
| `balance` | `balance` | `String` |
| `cardNumber` | `cardNum` | `String` |
| `cardType` | `cardType` | `String` |
| `currency` | `currency` | `String` |
| `formattedValue` | `formattedValue` | `String` |
| `paySystemType` | `paySystemType` | `String` |
| `productName` | `productName` | `String` |

### `hb80`

*Source:* `defpackage/hb80.java` - class

| Field | JSON | Type |
|---|---|---|
| `action` | `action` | `cb80` |
| `salarySale` | `salarySale` | `oc80` |
| `text` | `text` | `String` |

### `hbd0`

*Source:* `defpackage/hbd0.java` - class

| Field | JSON | Type |
|---|---|---|
| `isUpdateRequired` | `isUpdateRequired` | `boolean` |
| `objectId` | `objectId` | `String` |

### `hcj`

*Source:* `defpackage/hcj.java` - class - body of `rc90<gbj>`

*(no fields - marker/interface type)*

### `hdh1`

*Source:* `defpackage/hdh1.java` - class

| Field | JSON | Type |
|---|---|---|
| `additionalInfo` | `additionalInfo` | `String` |
| `additionalInfoAccessibility` | `additionalInfoAccessibility` | `String` |
| `altCost` | `altCost` | `fr11` |
| `cost` | `cost` | `fr11` |
| `count` | `count` | `Integer` |
| `countDecimal` | `countDecimal` | `BigDecimal` |
| `icon` | `icon` | `String` |
| `instrType` | `instrType` | `String` |
| `isin` | `isin` | `String` |
| `link` | `link` | `vch1` |
| `market` | `market` | `String` |
| `name` | `name` | `String` |
| `rate` | `rate` | `fr11` |
| `secCode` | `code` | `String` |
| `style` | `style` | `String` |
| `uPnL` | `uPnL` | `heh1` |
| `unit` | `unit` | `String` |
| `vch1Var2` | `vch1Var2` | `vch1` |
| `heh1Var2` | `heh1Var2` | `heh1` |
| `str11` | `str11` | `String` |
| `hdh1Var2` | `hdh1Var2` | `hdh1` |
| `str12` | `str12` | `String` |
| `str13` | `str13` | `String` |
| `str14` | `str14` | `String` |
| `str15` | `str15` | `String` |
| `str16` | `str16` | `String` |
| `str17` | `str17` | `String` |
| `fr11Var4` | `fr11Var4` | `fr11` |
| `fr11Var5` | `fr11Var5` | `fr11` |
| `fr11Var6` | `fr11Var6` | `fr11` |
| `str18` | `str18` | `String` |
| `num2` | `num2` | `Integer` |
| `bigDecimal2` | `bigDecimal2` | `BigDecimal` |
| `str19` | `str19` | `String` |
| `str20` | `str20` | `String` |

### `heh1`

*Source:* `defpackage/heh1.java` - class

| Field | JSON | Type |
|---|---|---|
| `all` | `all` | `yfh1` |

### `heh2`

*Source:* `defpackage/heh2.java` - class

| Field | JSON | Type |
|---|---|---|
| `address` | `address` | `String` |
| `addressType` | `addressType` | `String` |
| `apartment` | `apartment` | `String` |
| `city` | `city` | `String` |
| `country` | `country` | `String` |
| `district` | `district` | `String` |
| `districtArea` | `districtArea` | `String` |
| `division` | `division` | `String` |
| `fiasCode` | `fiasCode` | `String` |
| `floorType` | `floorType` | `String` |
| `floors` | `floors` | `String` |
| `house` | `house` | `String` |
| `id` | `id` | `String` |
| `latitude` | `latitude` | `String` |
| `livingArea` | `livingArea` | `String` |
| `livingAreaDetailedSubtype` | `livingAreaDetailedSubtype` | `String` |
| `longitude` | `longitude` | `String` |
| `material` | `material` | `String` |
| `postcode` | `postcode` | `String` |
| `region` | `region` | `String` |
| `settlement` | `settlement` | `String` |
| `street` | `street` | `String` |
| `yearOfConstruction` | `yearOfConstruction` | `String` |
| `str24` | `str24` | `String` |
| `str25` | `str25` | `String` |

### `het0`

*Source:* `defpackage/het0.java` - class

| Field | JSON | Type |
|---|---|---|
| `defaultCountOfItems` | `defaultCountOfItems` | `Integer` |
| `isCompleteSectionData` | `isCompleteSectionData` | `boolean` |
| `rollDownButtonText` | `rollDownButtonText` | `String` |
| `rollUpButtonText` | `rollUpButtonText` | `String` |

### `hfs`

*Source:* `defpackage/hfs.java` - class

| Field | JSON | Type |
|---|---|---|
| `advicesAllowed` | `advices_allowed` | `boolean` |
| `blocked` | `blocked` | `boolean` |
| `empty` | `empty` | `boolean` |
| `hiddenCollaboratorsData` | `hidden_collaborators_data` | `boolean` |
| `hiddenPersonalData` | `hidden_personal_data` | `boolean` |
| `id` | `id` | `long` |
| `lastMessageId` | `last_message_id` | `long` |
| `muted` | `muted` | `boolean` |
| `phone` | `phone` | `String` |
| `pinDate` | `pin_date` | `long` |
| `removed` | `removed` | `boolean` |
| `title` | `title` | `String` |
| `trusted` | `trusted` | `boolean` |
| `typeConversation` | `type_conversation` | `int` |
| `j4` | `j4` | `long` |
| `z9` | `z9` | `boolean` |

### `hha0`

*Source:* `defpackage/hha0.java` - class

| Field | JSON | Type |
|---|---|---|
| `errCode` | `errCode` | `String` |
| `errorButtonType` | `errorButtonType` | `String` |
| `iconName` | `iconName` | `String` |
| `text` | `text` | `String` |
| `title` | `title` | `String` |

### `hhe0`

*Source:* `defpackage/hhe0.java` - class

| Field | JSON | Type |
|---|---|---|
| `documentId` | `documentId` | `String` |
| `documentType` | `documentType` | `String` |

### `hi12`

*Source:* `defpackage/hi12.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `hint` | `hint` | `String` |
| `link` | `link` | `jup` |
| `title` | `title` | `String` |

### `hi92`

*Source:* `defpackage/hi92.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `message` | `message` | `String` |

### `hj8`

*Source:* `defpackage/hj8.java` - class - body of `rc90<a8b0>`

*(no fields - marker/interface type)*

### `hjw1`

*Source:* `defpackage/hjw1.java` - class

| Field | JSON | Type |
|---|---|---|
| `screens` | `screens` | `List<gdw1>` |
| `sectionsSettings` | `sectionsSettings` | `List<kkx1>` |

### `hla2`

*Source:* `defpackage/hla2.java` - class

| Field | JSON | Type |
|---|---|---|
| `actionButtons` | `actionButtons` | `List<bx0>` |
| `errCode` | `errCode` | `String` |
| `iconName` | `iconName` | `String` |
| `screenType` | `screenType` | `String` |
| `subtitle` | `subtitle` | `String` |
| `title` | `title` | `String` |

### `hm41`

*Source:* `defpackage/hm41.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `Object` |
| `b` | `b` | `Object` |
| `obj` | `obj` | `Object` |
| `str` | `str` | `String` |
| `str` | `str` | `String` |
| `list2` | `list2` | `List` |
| `i` | `i` | `int` |
| `i2` | `i2` | `int` |
| `c0` | `c0` | `List` |
| `dad2Var` | `dad2Var` | `dad2` |
| `bmc0Var` | `bmc0Var` | `bmc0` |
| `g` | `g` | `zcv0` |
| `booleanValue` | `booleanValue` | `boolean` |

### `hna2`

*Source:* `defpackage/hna2.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `profiles` | `profiles` | `List<String>` |
| `type` | `type` | `String` |
| `withoutContent` | `withoutContent` | `boolean` |

### `ho3`

*Source:* `defpackage/ho3.java` - class

*(no fields - marker/interface type)*

### `hom`

*Source:* `defpackage/hom.java` - class

| Field | JSON | Type |
|---|---|---|
| `body` | `body` | `gom` |
| `error` | `error` | `qia0` |
| `success` | `success` | `boolean` |

### `hoo1`

*Source:* `defpackage/hoo1.java` - class

| Field | JSON | Type |
|---|---|---|
| `text` | `text` | `String` |
| `title` | `title` | `String` |

### `hp01`

*Source:* `defpackage/hp01.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `int` |
| `deeplinkDataDTO` | `deeplink` | `a` |
| `errorText` | `text` | `String` |
| `errorTitle` | `title` | `String` |
| `reason` | `reason` | `String` |

### `hpk1`

*Source:* `defpackage/hpk1.java` - class

| Field | JSON | Type |
|---|---|---|
| `request` | `request` | `bpk1` |

### `hr81`

*Source:* `defpackage/hr81.java` - class

| Field | JSON | Type |
|---|---|---|
| `amount` | `amount` | `String` |
| `currency` | `currency` | `String` |

### `hs9`

*Source:* `defpackage/hs9.java` - class

| Field | JSON | Type |
|---|---|---|
| `actionButtons` | `actionButtons` | `List<bx0>` |
| `bannerType` | `bannerType` | `String` |
| `iconName` | `iconName` | `String` |
| `isClosable` | `isClosable` | `Boolean` |
| `text` | `text` | `String` |
| `title` | `title` | `String` |

### `hty0`

*Source:* `defpackage/hty0.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `Object` |
| `e` | `e` | `TextWrapper` |
| `jab2Var` | `jab2Var` | `jab2` |
| `obj` | `obj` | `Object` |
| `str` | `str` | `String` |
| `str` | `str` | `String` |
| `x` | `x` | `String` |

### `hwc1`

*Source:* `defpackage/hwc1.java` - class

| Field | JSON | Type |
|---|---|---|
| `obj` | `obj` | `Object` |

### `hwp1`

*Source:* `defpackage/hwp1.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `issuer` | `issuer` | `ouo0` |
| `linesMax` | `linesMax` | `Integer` |
| `nameButton` | `nameButton` | `String` |
| `releaseSolution` | `releaseSolution` | `swp1` |

### `hxs0`

*Source:* `defpackage/hxs0.java` - class

| Field | JSON | Type |
|---|---|---|
| `alert` | `alert` | `zz2` |
| `likeSalaryPromoScreen` | `likeSalaryPromoScreen` | `b` |
| `likeSalaryScreen` | `likeSalaryScreen` | `c` |
| `benefitCalculator` | `benefitCalculator` | `List<C0012a>` |
| `bottomButtonText` | `bottomButtonText` | `String` |
| `description` | `description` | `String` |
| `eventForAnalytic` | `eventForAnalytic` | `String` |
| `subtitle` | `subtitle` | `String` |
| `title` | `title` | `String` |
| `icon` | `icon` | `String` |
| `prefixSign` | `prefixSign` | `String` |
| `prefixSignContentDescription` | `prefixSignContentDescription` | `String` |
| `sum` | `sum` | `String` |
| `title` | `title` | `String` |
| `actionTermsButton` | `actionTermsButton` | `gws0` |
| `appBar` | `appBar` | `a` |
| `benefitData` | `benefitData` | `a` |
| `bottomButton` | `bottomButton` | `gws0` |
| `description` | `description` | `String` |
| `eventForAnalytic` | `eventForAnalytic` | `String` |
| `imageUrl` | `imageUrl` | `String` |
| `infoCells` | `infoCells` | `C0014b` |
| `privilegesBlock` | `privilegesBlock` | `qws0` |
| `stepper` | `stepper` | `d` |
| `title` | `title` | `String` |
| `underlinedHeader` | `underlinedHeader` | `c` |
| `rightIcon` | `rightIcon` | `C0013a` |
| `title` | `title` | `String` |
| `contentDescription` | `contentDescription` | `String` |
| `eventForAnalytic` | `eventForAnalytic` | `String` |
| `icon` | `icon` | `String` |
| `cells` | `cells` | `List<a>` |
| `description` | `description` | `String` |
| `icon` | `icon` | `String` |
| `title` | `title` | `String` |
| `highlightedTitle` | `highlightedTitle` | `String` |
| `title` | `title` | `String` |
| `banner` | `banner` | `a` |
| `bottomButton` | `bottomButton` | `gws0` |
| `description` | `description` | `String` |
| `eventForAnalytic` | `eventForAnalytic` | `String` |
| `faqData` | `faqData` | `b` |
| `functionButtons` | `functionButtons` | `iws0` |
| `incomeBlock` | `incomeBlock` | `C0016c` |
| `privilegesBanner` | `privilegesBanner` | `d` |
| `privilegesBlock` | `privilegesBlock` | `qws0` |
| `serviceButtons` | `serviceButtons` | `iws0` |
| `stepper` | `stepper` | `d` |
| `title` | `title` | `String` |
| `buttonTitle` | `buttonTitle` | `String` |
| `description` | `description` | `String` |
| `eventForAnalytic` | `eventForAnalytic` | `String` |
| `style` | `style` | `String` |
| `title` | `title` | `String` |
| `uri` | `buttonUrl` | `String` |
| `actionTermsButton` | `actionTermsButton` | `gws0` |
| `actionTermsScreenTitle` | `actionTermsScreenTitle` | `String` |
| `chapters` | `chapters` | `List<a>` |
| `eventForAnalytic` | `eventForAnalytic` | `String` |
| `cells` | `cells` | `List<C0015a>` |
| `description` | `description` | `String` |
| `title` | `title` | `String` |
| `description` | `description` | `String` |
| `title` | `title` | `String` |
| `completedAmount` | `completedAmount` | `String` |
| `targetAmount` | `targetAmount` | `String` |
| `title` | `title` | `String` |
| `buttonTitle` | `buttonTitle` | `String` |
| `buttonUri` | `buttonUrl` | `String` |
| `description` | `description` | `String` |
| `eventForAnalytic` | `eventForAnalytic` | `String` |
| `imageUrl` | `imageUrl` | `String` |
| `title` | `title` | `String` |
| `steps` | `steps` | `List<a>` |
| `title` | `title` | `String` |
| `description` | `description` | `String` |
| `state` | `state` | `String` |
| `title` | `title` | `String` |

### `hyb1`

*Source:* `defpackage/hyb1.java` - class

| Field | JSON | Type |
|---|---|---|
| `day` | `day` | `Integer` |
| `monthInQuarter` | `monthInQuarter` | `Integer` |
| `monthInYear` | `monthInYear` | `Integer` |
| `weekDay` | `weekDay` | `Integer` |

### `hyq1`

*Source:* `defpackage/hyq1.java` - class

| Field | JSON | Type |
|---|---|---|
| `currentTariff` | `currentTariff` | `String` |
| `estimatedEconomCost` | `estimatedEconomCost` | `String` |
| `estimatedFullCost` | `estimatedFullCost` | `String` |
| `linkDetails` | `linkDetails` | `iyq1` |
| `operationHistoryRequestState` | `operationHistoryRequestState` | `g3r1` |
| `permissionItems` | `permissionItems` | `List<i3r1>` |
| `phoneNumber` | `phoneNumber` | `String` |
| `phoneNumberFlagType` | `phoneNumberFlagType` | `List<String>` |

### `hyw1`

*Source:* `defpackage/hyw1.java` - class

| Field | JSON | Type |
|---|---|---|
| `body` | `body` | `iyw1` |
| `error` | `error` | `n2r1` |
| `success` | `success` | `boolean` |

### `hzs0`

*Source:* `defpackage/hzs0.java` - class

| Field | JSON | Type |
|---|---|---|
| `hzs0Var` | `hzs0Var` | `hzs0` |

### `i`

*Source:* `defpackage/i.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `Object` |

### `i0b2`

*Source:* `defpackage/i0b2.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `icon` | `icon` | `String` |
| `title` | `title` | `String` |

### `i0d1`

*Source:* `defpackage/i0d1.java` - class - body of `rc90<g0d1>`

*(no fields - marker/interface type)*

### `i141`

*Source:* `defpackage/i141.java` - class

| Field | JSON | Type |
|---|---|---|
| `actionButtons` | `actionButtons` | `List<bx0>` |
| `subtitle` | `subtitle` | `String` |
| `title` | `title` | `String` |

### `i3f2`

*Source:* `defpackage/i3f2.java` - class

| Field | JSON | Type |
|---|---|---|
| `number` | `number` | `String` |

### `i3r1`

*Source:* `defpackage/i3r1.java` - class

| Field | JSON | Type |
|---|---|---|
| `denyReason` | `denyReason` | `String` |
| `isAllowed` | `isAllowed` | `boolean` |
| `operationType` | `operationType` | `String` |

### `i480`

*Source:* `defpackage/i480.java` - class

| Field | JSON | Type |
|---|---|---|
| `element` | `element` | `r380` |
| `elementType` | `elementType` | `String` |
| `group` | `group` | `u380` |
| `organization` | `organization` | `x380` |
| `service` | `service` | `c480` |

### `i4f0`

*Source:* `defpackage/i4f0.java` - class

| Field | JSON | Type |
|---|---|---|
| `actualityDate` | `actualityDate` | `Date` |
| `amount` | `amount` | `BigDecimal` |
| `category` | `category` | `String` |
| `claimant` | `claimant` | `String` |
| `currency` | `currency` | `k9w` |
| `date` | `date` | `Date` |
| `debt` | `debt` | `BigDecimal` |
| `epCurrency` | `epCurrency` | `String` |
| `epDebtRestTotal` | `epDebtRestTotal` | `BigDecimal` |
| `epDebtSum` | `epDebtSum` | `BigDecimal` |
| `epRepaid` | `epRepaid` | `BigDecimal` |
| `number` | `number` | `String` |
| `official` | `official` | `sr71` |
| `proceedingType` | `proceedingType` | `String` |
| `repaid` | `repaid` | `BigDecimal` |
| `status` | `status` | `p5p` |
| `subjExec` | `subjExec` | `p5p` |
| `tax` | `tax` | `BigDecimal` |
| `date3` | `date3` | `Date` |
| `bigDecimal8` | `bigDecimal8` | `BigDecimal` |

### `i6n`

*Source:* `defpackage/i6n.java` - class - body of `rc90<d6n>`

*(no fields - marker/interface type)*

### `i7k2`

*Source:* `defpackage/i7k2.java` - class

| Field | JSON | Type |
|---|---|---|
| `actions` | `actions` | `List<fz0>` |
| `assets` | `assets` | `lg6` |
| `bannerShutdownNft` | `bannerShutdownNft` | `String` |
| `description` | `description` | `String` |
| `estimation` | `estimation` | `aqa0` |
| `hint` | `hint` | `gti0` |
| `walletId` | `walletId` | `String` |

### `i7w1`

*Source:* `defpackage/i7w1.java` - class - body of `rc90<Object>`

*(no fields - marker/interface type)*

### `i8g`

*Source:* `defpackage/i8g.java` - class

| Field | JSON | Type |
|---|---|---|
| `period` | `period` | `String` |
| `upnl` | `upnl` | `String` |

### `i9i1`

*Source:* `defpackage/i9i1.java` - class - body of `rc90<h9i1>`

*(no fields - marker/interface type)*

### `ia20`

*Source:* `defpackage/ia20.java` - class

| Field | JSON | Type |
|---|---|---|
| `status` | `status` | `mn92` |

### `ia90`

*Source:* `defpackage/ia90.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `logoUrl` | `logoUrl` | `String` |
| `name` | `name` | `String` |

### `iab2`

*Source:* `defpackage/iab2.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `Size` |
| `b` | `b` | `q9b2` |
| `c` | `c` | `q9b2` |
| `d` | `d` | `ew0` |
| `e` | `e` | `Size` |
| `h` | `h` | `/* synthetic */ jab2` |
| `q9b2Var` | `q9b2Var` | `q9b2` |
| `ew0Var` | `ew0Var` | `ew0` |

### `ibi0`

*Source:* `defpackage/ibi0.java` - class

| Field | JSON | Type |
|---|---|---|
| `actionButtons` | `actionButtons` | `List<bx0>` |
| `banners` | `banners` | `List<hs9>` |
| `iconName` | `iconName` | `String` |
| `text` | `text` | `String` |
| `title` | `title` | `String` |

### `icj`

*Source:* `defpackage/icj.java` - class

| Field | JSON | Type |
|---|---|---|
| `launcherFeatureName` | `launcherFeatureName` | `String` |
| `link` | `link` | `saj` |
| `title` | `title` | `String` |
| `type` | `type` | `String` |

### `icw1`

*Source:* `defpackage/icw1.java` - class

| Field | JSON | Type |
|---|---|---|
| `cells` | `cells` | `List<a112>` |
| `id` | `id` | `String` |
| `title` | `title` | `String` |

### `id80`

*Source:* `defpackage/id80.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `name` | `name` | `String` |

### `ieg1`

*Source:* `defpackage/ieg1.java` - class

| Field | JSON | Type |
|---|---|---|
| `piggyBankId` | `piggyBankId` | `long` |

### `ig92`

*Source:* `defpackage/ig92.java` - class

| Field | JSON | Type |
|---|---|---|
| `accessibility` | `accessibility` | `String` |
| `icon` | `icon` | `String` |

### `ih92`

*Source:* `defpackage/ih92.java` - class

| Field | JSON | Type |
|---|---|---|
| `flows` | `flows` | `List<zf92>` |

### `iim2`

*Source:* `defpackage/iim2.java` - interface

*(no fields - marker/interface type)*

### `ijo`

*Source:* `defpackage/ijo.java` - class

| Field | JSON | Type |
|---|---|---|
| `name` | `name` | `String` |
| `text` | `text` | `String` |
| `voiceName` | `voiceName` | `String` |

### `ili2`

*Source:* `defpackage/ili2.java` - class

| Field | JSON | Type |
|---|---|---|
| `amount` | `amount` | `BigDecimal` |
| `currency` | `currency` | `k9w` |

### `im91`

*Source:* `defpackage/im91.java` - class

| Field | JSON | Type |
|---|---|---|
| `token` | `token` | `String` |

### `Image`

*Source:* `ru/dgis/sdk/map/Image.java` - class

*(no fields - marker/interface type)*

### `iok1`

*Source:* `defpackage/iok1.java` - class

| Field | JSON | Type |
|---|---|---|
| `status` | `status` | `ipk1` |

### `iom`

*Source:* `defpackage/iom.java` - class

| Field | JSON | Type |
|---|---|---|
| `logoUrl` | `logoUrl` | `String` |
| `name` | `name` | `String` |
| `organization` | `organization` | `jom` |
| `service` | `service` | `kom` |
| `type` | `type` | `String` |

### `ip3`

*Source:* `defpackage/ip3.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `/* synthetic */ String` |
| `b` | `b` | `/* synthetic */ long` |
| `c` | `c` | `/* synthetic */ long` |
| `d` | `d` | `/* synthetic */ mp3` |

### `ipk1`

*Source:* `defpackage/ipk1.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `int` |
| `errors` | `errors` | `List<jok1>` |
| `results` | `results` | `List<hpk1>` |

### `iqp1`

*Source:* `defpackage/iqp1.java` - class

| Field | JSON | Type |
|---|---|---|
| `regionItem` | `regionItem` | `bqp1` |
| `regionList` | `regionList` | `jqp1` |
| `type` | `type` | `String` |

### `it8`

*Source:* `defpackage/it8.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `String` |
| `obj` | `obj` | `Object` |

### `iu20`

*Source:* `defpackage/iu20.java` - class

| Field | JSON | Type |
|---|---|---|
| `money` | `money` | `a3h2` |
| `text` | `text` | `String` |

### `iw0`

*Source:* `defpackage/iw0.java` - class

| Field | JSON | Type |
|---|---|---|
| `action` | `action` | `yy0` |
| `icon` | `icon` | `byk0` |
| `text` | `text` | `String` |

### `iwc1`

*Source:* `defpackage/iwc1.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `String` |
| `iwc1Var` | `iwc1Var` | `iwc1` |

### `iws0`

*Source:* `defpackage/iws0.java` - class

| Field | JSON | Type |
|---|---|---|
| `buttons` | `buttons` | `List<gws0>` |
| `title` | `title` | `String` |

### `ixe2`

*Source:* `defpackage/ixe2.java` - class

| Field | JSON | Type |
|---|---|---|
| `deviceId` | `deviceId` | `String` |
| `guidHash` | `hmguid` | `String` |
| `state` | `tpsState` | `int` |

### `ixf0`

*Source:* `defpackage/ixf0.java` - class - body of `rc90<b>`

| Field | JSON | Type |
|---|---|---|
| `isRemove` | `isRemove` | `boolean` |
| `organization` | `organization` | `e` |
| `actions` | `actions` | `a` |
| `iconUrl` | `url` | `String` |
| `id` | `id` | `String` |
| `image` | `image` | `c` |
| `name` | `name` | `String` |
| `options` | `options` | `d` |

### `ixi2`

*Source:* `defpackage/ixi2.java` - class

| Field | JSON | Type |
|---|---|---|
| `actionButtons` | `actionButtons` | `List<bx0>` |
| `isActive` | `isActive` | `boolean` |
| `name` | `name` | `String` |
| `sections` | `sections` | `List<c8x1>` |
| `title` | `title` | `String` |

### `iyq1`

*Source:* `defpackage/iyq1.java` - class

| Field | JSON | Type |
|---|---|---|
| `channel` | `channel` | `Integer` |
| `currentCost` | `currentCost` | `String` |
| `dateLastChange` | `dateLastChange` | `String` |
| `firstRegistrationDate` | `firstRegistrationDate` | `String` |
| `gracePeriod` | `gracePeriod` | `Integer` |
| `linkProdType` | `linkProdType` | `Integer` |
| `nextPaymentDate` | `nextPaymentDate` | `String` |
| `paymentBlock` | `paymentBlock` | `Integer` |
| `paymentCardBlock` | `paymentCardBlock` | `Integer` |
| `paymentCardId` | `paymentCardId` | `Long` |
| `phoneBlock` | `phoneBlock` | `Integer` |
| `phoneOperName` | `phoneOperName` | `String` |
| `pushInform` | `pushInform` | `Integer` |
| `quickServices` | `quickServices` | `Integer` |
| `tariffType` | `isStaticTariff` | `Integer` |

### `iyw1`

*Source:* `defpackage/iyw1.java` - class

| Field | JSON | Type |
|---|---|---|
| `regionList` | `regionList` | `List<dyw1>` |

### `j`

*Source:* `defpackage/j.java` - interface

*(no fields - marker/interface type)*

### `j0d1`

*Source:* `defpackage/j0d1.java` - class

| Field | JSON | Type |
|---|---|---|
| `defaultCountOfItems` | `defaultCountOfItems` | `int` |
| `rollDownButtonText` | `rollDownButtonText` | `String` |
| `rollUpButtonText` | `rollUpButtonText` | `String` |

### `j190`

*Source:* `defpackage/j190.java` - class

| Field | JSON | Type |
|---|---|---|
| `imageDark` | `imageDark` | `String` |
| `imageLight` | `imageLight` | `String` |

### `j4d0`

*Source:* `defpackage/j4d0.java` - class

| Field | JSON | Type |
|---|---|---|
| `fields` | `fields` | `List<l4d0>` |

### `j5t0`

*Source:* `defpackage/j5t0.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `String` |
| `uri` | `uri` | `String` |

### `j6a`

*Source:* `defpackage/j6a.java` - class

*(no fields - marker/interface type)*

### `j6d2`

*Source:* `defpackage/j6d2.java` - class

| Field | JSON | Type |
|---|---|---|
| `c` | `c` | `Boolean` |
| `d` | `d` | `TextWatcher` |
| `e` | `e` | `Integer` |
| `f` | `f` | `e281` |
| `g` | `g` | `to` |
| `h` | `h` | `boolean` |
| `i` | `i` | `boolean` |
| `j` | `j` | `Integer` |
| `k` | `k` | `qq21` |
| `l` | `l` | `qq21` |
| `m` | `m` | `qq21` |
| `n` | `n` | `qq21` |
| `o` | `o` | `qq21` |
| `p` | `p` | `qq21` |

### `ja90`

*Source:* `defpackage/ja90.java` - class

| Field | JSON | Type |
|---|---|---|
| `groupCode` | `groupCode` | `String` |
| `orgId` | `orgId` | `String` |

### `jab2`

*Source:* `defpackage/jab2.java` - class

| Field | JSON | Type |
|---|---|---|
| `e` | `e` | `SurfaceView` |
| `f` | `f` | `iab2` |

### `jbd`

*Source:* `defpackage/jbd.java` - class

| Field | JSON | Type |
|---|---|---|
| `data` | `data` | `jcw1` |
| `sectionDisplaySettings` | `sectionDisplaySettings` | `b7x1` |

### `jcw1`

*Source:* `defpackage/jcw1.java` - class

| Field | JSON | Type |
|---|---|---|
| `sections` | `sections` | `Map<String, m6x1>` |

### `je12`

*Source:* `defpackage/je12.java` - class - body of `rc90<a>`

| Field | JSON | Type |
|---|---|---|
| `lastModified` | `lastModified` | `long` |

### `jeg1`

*Source:* `defpackage/jeg1.java` - class - body of `rc90<geg1>`

*(no fields - marker/interface type)*

### `jf6`

*Source:* `defpackage/jf6.java` - class - body of `rc90<be6>`

*(no fields - marker/interface type)*

### `jfm2`

*Source:* `defpackage/jfm2.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `Handler` |

### `jjo`

*Source:* `defpackage/jjo.java` - class

| Field | JSON | Type |
|---|---|---|
| `required` | `required` | `boolean` |

### `jkk1`

*Source:* `defpackage/jkk1.java` - class

| Field | JSON | Type |
|---|---|---|
| `items` | `items` | `List<tmk1>` |
| `options` | `options` | `lk91` |

### `jok1`

*Source:* `defpackage/jok1.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `description` | `description` | `String` |
| `request` | `request` | `bpk1` |
| `title` | `title` | `String` |

### `jom`

*Source:* `defpackage/jom.java` - class

| Field | JSON | Type |
|---|---|---|
| `groupCode` | `groupCode` | `String` |
| `orgId` | `orgId` | `String` |

### `jqp1`

*Source:* `defpackage/jqp1.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `name` | `name` | `String` |
| `voiceName` | `voiceName` | `String` |

### `jr81`

*Source:* `defpackage/jr81.java` - class

| Field | JSON | Type |
|---|---|---|
| `maskedValue` | `maskedValue` | `String` |

### `jup`

*Source:* `defpackage/jup.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `String` |
| `uri` | `uri` | `String` |

### `jut`

*Source:* `defpackage/jut.java` - class

| Field | JSON | Type |
|---|---|---|
| `calendar` | `calendar` | `l8g` |
| `index` | `index` | `vfm0` |
| `nameButton` | `nameButton` | `String` |
| `paymentCount` | `paymentCount` | `rec1` |
| `paymentsPeriod` | `paymentsPeriod` | `lcd1` |
| `percent` | `percent` | `m5e1` |
| `templateId` | `templateId` | `String` |
| `type` | `type` | `fzf2` |

### `jwc1`

*Source:* `defpackage/jwc1.java` - class

| Field | JSON | Type |
|---|---|---|
| `accountNumber` | `accountNumber` | `String` |
| `bic` | `bic` | `String` |
| `corrAccountNumber` | `corrAccountNumber` | `String` |
| `inn` | `inn` | `String` |
| `kpp` | `kpp` | `String` |

### `jwl0`

*Source:* `defpackage/jwl0.java` - class

| Field | JSON | Type |
|---|---|---|
| `needFade` | `needFade` | `boolean` |
| `priority` | `priority` | `int` |
| `url` | `url` | `String` |

### `jxe2`

*Source:* `defpackage/jxe2.java` - class - body of `rc90<a>`

| Field | JSON | Type |
|---|---|---|
| `resultCode` | `resultCode` | `Integer` |

### `jyq1`

*Source:* `defpackage/jyq1.java` - class

| Field | JSON | Type |
|---|---|---|
| `knowledge` | `knowledge` | `List<String>` |
| `packages` | `package` | `List<h3r1>` |
| `segment` | `segment` | `String` |
| `segmentB2c` | `segmentB2c` | `String` |

### `jzc1`

*Source:* `defpackage/jzc1.java` - class

| Field | JSON | Type |
|---|---|---|
| `messageTitle` | `messageTitle` | `String` |

### `k`

*Source:* `defpackage/k.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `Context` |
| `c` | `c` | `j` |
| `d` | `d` | `j` |
| `e` | `e` | `j` |
| `f` | `f` | `j` |
| `g` | `g` | `j` |
| `h` | `h` | `boolean` |

### `k0b2`

*Source:* `defpackage/k0b2.java` - class

| Field | JSON | Type |
|---|---|---|
| `altText` | `altText` | `String` |
| `content` | `content` | `List<i0b2>` |
| `title` | `title` | `String` |

### `k0d1`

*Source:* `defpackage/k0d1.java` - class

| Field | JSON | Type |
|---|---|---|
| `errCode` | `errCode` | `String` |
| `iconName` | `iconName` | `String` |
| `text` | `text` | `String` |
| `title` | `title` | `String` |

### `k1l1`

*Source:* `defpackage/k1l1.java` - class - body of `rc90<a1l1>`

*(no fields - marker/interface type)*

### `k290`

*Source:* `defpackage/k290.java` - class

| Field | JSON | Type |
|---|---|---|
| `error` | `error` | `uda0` |
| `success` | `success` | `boolean` |

### `k3f2`

*Source:* `defpackage/k3f2.java` - class - body of `rc90<m3f2>`

*(no fields - marker/interface type)*

### `k3h1`

*Source:* `defpackage/k3h1.java` - class - body of `rc90<a3h1>`

*(no fields - marker/interface type)*

### `k4d0`

*Source:* `defpackage/k4d0.java` - class

| Field | JSON | Type |
|---|---|---|
| `body` | `body` | `j4d0` |
| `error` | `error` | `qia0` |
| `success` | `success` | `boolean` |

### `k5f`

*Source:* `defpackage/k5f.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |

### `k612`

*Source:* `defpackage/k612.java` - class

| Field | JSON | Type |
|---|---|---|
| `screen` | `screen` | `uaw1` |
| `screenData` | `screenData` | `List<icw1>` |

### `k6a`

*Source:* `defpackage/k6a.java` - class - body of `rc90<Object>`

*(no fields - marker/interface type)*

### `k6e2`

*Source:* `defpackage/k6e2.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `title` | `title` | `String` |

### `k6q1`

*Source:* `defpackage/k6q1.java` - class - body of `rc90<Object>`

*(no fields - marker/interface type)*

### `k7b0`

*Source:* `defpackage/k7b0.java` - class

| Field | JSON | Type |
|---|---|---|
| `currency` | `currency` | `String` |
| `value` | `value` | `BigDecimal` |

### `k8g`

*Source:* `defpackage/k8g.java` - class

| Field | JSON | Type |
|---|---|---|
| `calendarCoupons` | `calendarCoupons` | `List<i8g>` |
| `date` | `date` | `String` |
| `hint` | `hint` | `String` |
| `issueId` | `issueId` | `String` |
| `organizationName` | `organizationName` | `String` |
| `subtitle` | `subtitle` | `String` |
| `title` | `title` | `String` |
| `upnl` | `upnl` | `String` |

### `k8x1`

*Source:* `defpackage/k8x1.java` - class

| Field | JSON | Type |
|---|---|---|
| `actionButton` | `actionButton` | `iw0` |
| `blocks` | `blocks` | `List<xrc>` |
| `data` | `data` | `b100` |
| `id` | `id` | `String` |
| `isModule` | `isModule` | `Boolean` |
| `order` | `order` | `Integer` |
| `subtitle` | `subtitle` | `String` |
| `title` | `title` | `String` |
| `type` | `type` | `String` |

### `k9w`

*Source:* `defpackage/k9w.java` - class

| Field | JSON | Type |
|---|---|---|
| `efsIsoCode` | `efsIsoCode` | `String` |
| `isIdentifiableByNumericIsoCode` | `isIdentifiableByNumericIsoCode` | `boolean` |
| `isoCode` | `isoCode` | `String` |
| `isoCodes` | `isoCodes` | `List<String>` |
| `numericIsoCode` | `numericIsoCode` | `String` |
| `numericIsoCodes` | `numericIsoCodes` | `List<String>` |
| `symbol` | `symbol` | `String` |
| `symbolOrFallback` | `symbolOrFallback` | `String` |
| `symbolOrIsoCode` | `symbolOrIsoCode` | `String` |
| `type` | `type` | `mlw` |

### `kbd0`

*Source:* `defpackage/kbd0.java` - class

| Field | JSON | Type |
|---|---|---|
| `objectList` | `listOfObjects` | `List<hbd0>` |

### `keh1`

*Source:* `defpackage/keh1.java` - class

| Field | JSON | Type |
|---|---|---|
| `areAssetsCollapsed` | `areAssetsCollapsed` | `Boolean` |

### `kkw1`

*Source:* `defpackage/kkw1.java` - class

| Field | JSON | Type |
|---|---|---|
| `amount` | `amount` | `String` |
| `color` | `color` | `String` |
| `subtitle` | `subtitle` | `String` |

### `kkx1`

*Source:* `defpackage/kkx1.java` - class

| Field | JSON | Type |
|---|---|---|
| `isHidden` | `isHidden` | `Boolean` |
| `isHideable` | `isHideable` | `Boolean` |
| `order` | `order` | `Integer` |
| `sectionId` | `sectionId` | `String` |
| `title` | `titleInSettings` | `String` |

### `kl92`

*Source:* `defpackage/kl92.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `int` |
| `codeDesc` | `codeDesc` | `String` |
| `icon` | `icon` | `String` |
| `text` | `text` | `String` |
| `title` | `title` | `String` |

### `kla2`

*Source:* `defpackage/kla2.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `payment` | `payment` | `v3c1` |
| `type` | `type` | `wyo0` |

### `kmc1`

*Source:* `defpackage/kmc1.java` - class

| Field | JSON | Type |
|---|---|---|
| `hasMore` | `has_more` | `Boolean` |
| `history` | `history` | `List<mmc1>` |

### `knk1`

*Source:* `defpackage/knk1.java` - class

| Field | JSON | Type |
|---|---|---|
| `newProfile` | `newProfile` | `Boolean` |

### `kom`

*Source:* `defpackage/kom.java` - class

| Field | JSON | Type |
|---|---|---|
| `serviceId` | `serviceId` | `String` |
| `type` | `type` | `String` |

### `kum1`

*Source:* `defpackage/kum1.java` - class

| Field | JSON | Type |
|---|---|---|
| `method` | `method` | `String` |
| `timeoutValue` | `timeoutValue` | `Integer` |
| `warningText` | `warningText` | `String` |

### `kyq1`

*Source:* `defpackage/kyq1.java` - class

| Field | JSON | Type |
|---|---|---|
| `isEnabled` | `isEnabled` | `boolean` |
| `requestState` | `operationHistoryRequestState` | `g3r1` |

### `kz70`

*Source:* `defpackage/kz70.java` - class

| Field | JSON | Type |
|---|---|---|
| `amount` | `amount` | `BigDecimal` |
| `currency` | `currency` | `id80` |

### `kzc1`

*Source:* `defpackage/kzc1.java` - class - body of `rc90<jzc1>`

*(no fields - marker/interface type)*

### `l`

*Source:* `defpackage/l.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `/* synthetic */ int` |
| `b` | `b` | `/* synthetic */ Object` |
| `c` | `c` | `/* synthetic */ Object` |

### `l0d1`

*Source:* `defpackage/l0d1.java` - class

| Field | JSON | Type |
|---|---|---|
| `actionButtonList` | `actionButtonList` | `List<b0d1>` |
| `currency` | `currency` | `String` |
| `description` | `description` | `String` |
| `id` | `id` | `String` |
| `notification` | `notification` | `String` |
| `notificationStyle` | `notificationStyle` | `String` |
| `prefixSecondarySum` | `prefixSecondarySum` | `String` |
| `prefixSum` | `prefixSum` | `String` |
| `secondarySum` | `secondarySum` | `String` |
| `secondarySumStyle` | `secondarySumStyle` | `String` |
| `sum` | `sum` | `String` |
| `title` | `title` | `String` |
| `voiceDescription` | `voiceDescription` | `String` |
| `voiceNotification` | `voiceNotification` | `String` |

### `l0f`

*Source:* `defpackage/l0f.java` - class

| Field | JSON | Type |
|---|---|---|
| `link` | `link` | `String` |
| `type` | `type` | `String` |

### `l130`

*Source:* `defpackage/l130.java` - class

| Field | JSON | Type |
|---|---|---|
| `mobileApps` | `mobileApps` | `List<n711>` |

### `l2d1`

*Source:* `defpackage/l2d1.java` - class

| Field | JSON | Type |
|---|---|---|
| `value` | `value` | `String` |
| `obj` | `obj` | `Object` |

### `l3f2`

*Source:* `defpackage/l3f2.java` - class - body of `rc90<n3f2>`

*(no fields - marker/interface type)*

### `l4d0`

*Source:* `defpackage/l4d0.java` - class

| Field | JSON | Type |
|---|---|---|
| `fieldType` | `fieldType` | `String` |
| `itemName` | `itemName` | `String` |
| `mask` | `mask` | `String` |
| `shortTitle` | `shortTitle` | `String` |
| `title` | `title` | `String` |
| `type` | `type` | `String` |
| `validators` | `validators` | `n4d0` |

### `l5e1`

*Source:* `defpackage/l5e1.java` - class

| Field | JSON | Type |
|---|---|---|
| `count` | `count` | `String` |
| `title` | `title` | `String` |

### `l5k1`

*Source:* `defpackage/l5k1.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `Long` |

### `l660`

*Source:* `defpackage/l660.java` - class

| Field | JSON | Type |
|---|---|---|
| `date` | `date` | `String` |
| `dividendValue` | `dividendValue` | `ad6` |

### `l8g`

*Source:* `defpackage/l8g.java` - class

| Field | JSON | Type |
|---|---|---|
| `calendarCoupons` | `calendarCoupons` | `List<ytt>` |
| `date` | `date` | `String` |
| `hint` | `hint` | `String` |
| `issueId` | `issueId` | `String` |
| `organizationName` | `organizationName` | `String` |
| `subtitle` | `subtitle` | `String` |
| `title` | `title` | `String` |
| `upnl` | `upnl` | `String` |

### `Latitude`

*Source:* `ru/dgis/sdk/coordinates/Latitude.java` - class

| Field | JSON | Type |
|---|---|---|
| `value` | `value` | `double` |

### `lbd0`

*Source:* `defpackage/lbd0.java` - class - body of `rc90<cbd0>`

*(no fields - marker/interface type)*

### `lc80`

*Source:* `defpackage/lc80.java` - class - body of `rc90<mc80>`

*(no fields - marker/interface type)*

### `lcd1`

*Source:* `defpackage/lcd1.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `title` | `title` | `String` |

### `lf92`

*Source:* `defpackage/lf92.java` - class

| Field | JSON | Type |
|---|---|---|
| `accessibility` | `accessibility` | `String` |
| `buttonText` | `buttonText` | `String` |
| `icon` | `icon` | `String` |
| `id` | `id` | `String` |
| `isButtonActive` | `buttonIsActive` | `Boolean` |

### `lg6`

*Source:* `defpackage/lg6.java` - class

| Field | JSON | Type |
|---|---|---|
| `dfa` | `dfa` | `ph30` |
| `money` | `money` | `sn11` |
| `nft` | `nft` | `tw41` |

### `LikesCounters`

*Source:* `ru/sberbank/mobile/core/messenger/v1/models/data/likes/LikesCounters.java` - class

| Field | JSON | Type |
|---|---|---|
| `dislikesCount` | `dislikes_count` | `long` |
| `likesCount` | `likes_count` | `long` |

### `lk91`

*Source:* `defpackage/lk91.java` - class

| Field | JSON | Type |
|---|---|---|
| `actions` | `actions` | `a51` |

### `lka2`

*Source:* `defpackage/lka2.java` - class

| Field | JSON | Type |
|---|---|---|
| `isActive` | `isActive` | `boolean` |

### `ll`

*Source:* `defpackage/ll.java` - class

*(no fields - marker/interface type)*

### `Location`

*Source:* `ru/dgis/sdk/positioning/Location.java` - class

| Field | JSON | Type |
|---|---|---|
| `altitude` | `altitude` | `LocationFuzzyDouble` |
| `coordinates` | `coordinates` | `LocationCoordinates` |
| `course` | `course` | `LocationCourse` |
| `groundSpeed` | `groundSpeed` | `LocationFuzzyDouble` |
| `source` | `source` | `String` |
| `timestamp` | `timestamp` | `Duration` |

### `LocationCoordinates`

*Source:* `ru/dgis/sdk/positioning/LocationCoordinates.java` - class

| Field | JSON | Type |
|---|---|---|
| `accuracy` | `accuracy` | `double` |
| `value` | `value` | `GeoPoint` |

### `LocationCourse`

*Source:* `ru/dgis/sdk/positioning/LocationCourse.java` - class

| Field | JSON | Type |
|---|---|---|
| `accuracy` | `accuracy` | `Bearing` |
| `value` | `value` | `Bearing` |

### `LocationFuzzyDouble`

*Source:* `ru/dgis/sdk/positioning/LocationFuzzyDouble.java` - class

| Field | JSON | Type |
|---|---|---|
| `accuracy` | `accuracy` | `Double` |
| `value` | `value` | `double` |

### `Longitude`

*Source:* `ru/dgis/sdk/coordinates/Longitude.java` - class

| Field | JSON | Type |
|---|---|---|
| `value` | `value` | `double` |

### `lpe2`

*Source:* `defpackage/lpe2.java` - class

| Field | JSON | Type |
|---|---|---|
| `amount` | `amount` | `double` |
| `currency` | `currency` | `String` |

### `lr1`

*Source:* `defpackage/lr1.java` - class

| Field | JSON | Type |
|---|---|---|
| `bannerButton` | `bannerButton` | `do9` |
| `title` | `title` | `String` |
| `type` | `type` | `String` |

### `lrp1`

*Source:* `defpackage/lrp1.java` - class

| Field | JSON | Type |
|---|---|---|
| `mCaptcha` | `mCaptcha` | `String` |
| `mConfirmInfo` | `mConfirmInfo` | `b3r` |
| `mGuid` | `mGuid` | `String` |

### `lsb`

*Source:* `defpackage/lsb.java` - class

| Field | JSON | Type |
|---|---|---|
| `isOverdue` | `isOverdue` | `Boolean` |
| `isRecommended` | `isRecommended` | `Boolean` |
| `lastUpdateDate` | `lastUpdateDate` | `String` |
| `periodInfo` | `periodInfo` | `b8e1` |
| `totalSum` | `totalSum` | `lpe2` |

### `lsk0`

*Source:* `defpackage/lsk0.java` - interface

*(no fields - marker/interface type)*

### `lsx1`

*Source:* `defpackage/lsx1.java` - class - body of `rc90<djw1>`

*(no fields - marker/interface type)*

### `luc2`

*Source:* `defpackage/luc2.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `/* synthetic */ int` |
| `g` | `g` | `int` |

### `lw70`

*Source:* `defpackage/lw70.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `mw70` |
| `value` | `value` | `String` |

### `lxf0`

*Source:* `defpackage/lxf0.java` - class - body of `rc90<h0d1>`

*(no fields - marker/interface type)*

### `lyq1`

*Source:* `defpackage/lyq1.java` - class

| Field | JSON | Type |
|---|---|---|
| `hideMarketingPush` | `hideMarketingPush` | `kyq1` |
| `permissionItems` | `permissionItems` | `List<i3r1>` |
| `showDepositsBalance` | `showDepositsBalance` | `kyq1` |

### `m`

*Source:* `defpackage/m.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `/* synthetic */ int` |
| `b` | `b` | `/* synthetic */ Object` |
| `mp3Var` | `mp3Var` | `mp3` |
| `mp3Var` | `mp3Var` | `mp3` |

### `m0d1`

*Source:* `defpackage/m0d1.java` - class

| Field | JSON | Type |
|---|---|---|
| `additionalParamsList` | `additionalParamsList` | `List<e0d1>` |
| `eventName` | `eventName` | `String` |
| `eventType` | `eventType` | `String` |

### `m130`

*Source:* `defpackage/m130.java` - class - body of `rc90<l130>`

*(no fields - marker/interface type)*

### `m3f2`

*Source:* `defpackage/m3f2.java` - class

| Field | JSON | Type |
|---|---|---|
| `phones` | `phones` | `List<h3f2>` |

### `m4d0`

*Source:* `defpackage/m4d0.java` - class

| Field | JSON | Type |
|---|---|---|
| `errorMessage` | `errorMessage` | `String` |
| `value` | `value` | `String` |

### `m4f`

*Source:* `defpackage/m4f.java` - class

| Field | JSON | Type |
|---|---|---|
| `buttonText` | `buttonText` | `String` |
| `iconName` | `iconName` | `String` |

### `m580`

*Source:* `defpackage/m580.java` - class

| Field | JSON | Type |
|---|---|---|
| `avatar` | `avatar` | `String` |
| `category` | `category` | `h580` |
| `id` | `id` | `long` |
| `isBankClient` | `sberbankClient` | `boolean` |
| `name` | `name` | `String` |
| `phone` | `phone` | `String` |

### `m5e1`

*Source:* `defpackage/m5e1.java` - class

| Field | JSON | Type |
|---|---|---|
| `count` | `count` | `String` |
| `title` | `title` | `String` |

### `m68`

*Source:* `defpackage/m68.java` - class

| Field | JSON | Type |
|---|---|---|
| `acceptReason` | `acceptReason` | `String` |
| `acceptType` | `acceptType` | `String` |
| `offerId` | `offerId` | `String` |
| `offerText` | `offerText` | `String` |

### `m6x1`

*Source:* `defpackage/m6x1.java` - class

| Field | JSON | Type |
|---|---|---|
| `analytics` | `analytics` | `ov3` |
| `data` | `data` | `String` |

### `m7b0`

*Source:* `defpackage/m7b0.java` - class

| Field | JSON | Type |
|---|---|---|
| `name` | `name` | `String` |

### `m7k2`

*Source:* `defpackage/m7k2.java` - class - body of `rc90<h7k2>`

*(no fields - marker/interface type)*

### `m851`

*Source:* `defpackage/m851.java` - class

| Field | JSON | Type |
|---|---|---|
| `creationDate` | `creationDate` | `String` |
| `notificationBody` | `notificationBody` | `String` |
| `uohId` | `uohId` | `String` |

### `m9t0`

*Source:* `defpackage/m9t0.java` - class

| Field | JSON | Type |
|---|---|---|
| `serviceId` | `serviceId` | `String` |

### `ma60`

*Source:* `defpackage/ma60.java` - class - body of `rc90<String>`

*(no fields - marker/interface type)*

### `man`

*Source:* `defpackage/man.java` - class

| Field | JSON | Type |
|---|---|---|
| `amount` | `amount` | `BigDecimal` |
| `category` | `category` | `String` |
| `currency` | `currency` | `k9w` |
| `debtor` | `debtor` | `String` |
| `id` | `id` | `String` |
| `number` | `number` | `String` |
| `penaltyType` | `penaltyType` | `p5p` |
| `status` | `status` | `nn92` |
| `subjExec` | `subjExec` | `p5p` |

### `Map`

*Source:* `ru/dgis/sdk/map/Map.java` - class

*(no fields - marker/interface type)*

### `mc6`

*Source:* `defpackage/mc6.java` - class

| Field | JSON | Type |
|---|---|---|
| `assetInfo` | `assetInfo` | `vc6` |

### `mc80`

*Source:* `defpackage/mc80.java` - class

| Field | JSON | Type |
|---|---|---|
| `businessState` | `businessState` | `gb80` |
| `ratingScales` | `ratingScales` | `List<pc80>` |
| `screens` | `screens` | `List<rc80>` |
| `status` | `status` | `ei92` |

### `md9`

*Source:* `defpackage/md9.java` - class

| Field | JSON | Type |
|---|---|---|
| `bailiffActions` | `bailiffActions` | `List<od9>` |
| `date` | `date` | `Date` |

### `md90`

*Source:* `defpackage/md90.java` - class

*(no fields - marker/interface type)*

### `mf6`

*Source:* `defpackage/mf6.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `items` | `items` | `List<nf6>` |
| `title` | `title` | `String` |

### `mfq0`

*Source:* `defpackage/mfq0.java` - class

| Field | JSON | Type |
|---|---|---|
| `format` | `format` | `w7e0` |
| `value` | `value` | `String` |

### `mhm0`

*Source:* `defpackage/mhm0.java` - class

| Field | JSON | Type |
|---|---|---|
| `indicators` | `indicators` | `List<sgm0>` |
| `title` | `title` | `String` |

### `mho`

*Source:* `defpackage/mho.java` - class

| Field | JSON | Type |
|---|---|---|
| `screenId` | `screenId` | `String` |

### `mi20`

*Source:* `defpackage/mi20.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `mi20` |
| `b` | `b` | `bf20` |

### `mj30`

*Source:* `defpackage/mj30.java` - class - body of `rc90<nj30>`

*(no fields - marker/interface type)*

### `mk92`

*Source:* `defpackage/mk92.java` - class

| Field | JSON | Type |
|---|---|---|
| `status` | `status` | `String` |
| `statusDescription` | `statusDescription` | `String` |

### `mka2`

*Source:* `defpackage/mka2.java` - class

| Field | JSON | Type |
|---|---|---|
| `isActive` | `isActive` | `boolean` |

### `mls1`

*Source:* `defpackage/mls1.java` - class

| Field | JSON | Type |
|---|---|---|
| `isVerified` | `isVerified` | `boolean` |

### `mlw`

*Source:* `defpackage/mlw.java` - class

*(no fields - marker/interface type)*

### `mmc1`

*Source:* `defpackage/mmc1.java` - class

| Field | JSON | Type |
|---|---|---|
| `amount` | `amount` | `BigDecimal` |
| `comment` | `comment` | `String` |
| `currency` | `currency` | `String` |
| `fromUserId` | `from_user_id` | `long` |
| `lastTimestamp` | `last_timestamp` | `Date` |
| `messageId` | `message_id` | `long` |
| `paymentId` | `payment_id` | `long` |
| `receiverName` | `receiver_name` | `String` |
| `senderName` | `sender_name` | `String` |
| `status` | `status` | `String` |
| `toUserId` | `to_user_id` | `long` |
| `ufsDocId` | `ufs_doc_id` | `String` |

### `mn92`

*Source:* `defpackage/mn92.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `Integer` |
| `errors` | `errors` | `List<pk92>` |

### `mnb0`

*Source:* `defpackage/mnb0.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `contact` | `contact` | `String` |
| `form` | `form` | `String` |
| `formIds` | `formIds` | `List<String>` |

### `mnl0`

*Source:* `defpackage/mnl0.java` - class

| Field | JSON | Type |
|---|---|---|
| `imAccountName` | `imAccountName` | `String` |
| `productId` | `productId` | `long` |

### `mok`

*Source:* `defpackage/mok.java` - class

| Field | JSON | Type |
|---|---|---|
| `data` | `data` | `String` |
| `keyId` | `keyId` | `String` |
| `label` | `label` | `String` |

### `mp3`

*Source:* `defpackage/mp3.java` - class

| Field | JSON | Type |
|---|---|---|
| `A` | `A` | `int` |
| `B` | `B` | `String` |
| `C` | `C` | `String` |
| `D` | `D` | `AtomicBoolean` |
| `E` | `E` | `AtomicBoolean` |
| `F` | `F` | `String` |
| `G` | `G` | `jfm2` |
| `H` | `H` | `jfm2` |
| `I` | `I` | `hty0` |
| `a` | `a` | `Context` |
| `b` | `b` | `gp3` |
| `c` | `c` | `o600` |
| `d` | `d` | `String` |
| `e` | `e` | `String` |
| `f` | `f` | `String` |
| `g` | `g` | `String` |
| `j` | `j` | `rre2` |
| `k` | `k` | `JSONObject` |
| `l` | `l` | `boolean` |
| `m` | `m` | `String` |
| `n` | `n` | `long` |
| `o` | `o` | `long` |
| `p` | `p` | `long` |
| `q` | `q` | `long` |
| `r` | `r` | `long` |
| `s` | `s` | `long` |
| `t` | `t` | `b372` |
| `u` | `u` | `int` |
| `v` | `v` | `int` |
| `w` | `w` | `int` |
| `x` | `x` | `long` |
| `y` | `y` | `long` |
| `z` | `z` | `boolean` |
| `hashSet` | `hashSet` | `HashSet` |
| `j2` | `j2` | `long` |
| `j3` | `j3` | `long` |
| `obj` | `obj` | `Object` |
| `l` | `l` | `Long` |
| `str` | `str` | `String` |
| `a` | `a` | `long` |
| `g` | `g` | `long` |
| `g2` | `g2` | `long` |
| `k` | `k` | `long` |
| `k2` | `k2` | `long` |
| `a2` | `a2` | `long` |
| `mp3Var` | `mp3Var` | `mp3` |
| `jSONException` | `jSONException` | `JSONException` |
| `cursorWindowAllocationException` | `cursorWindowAllocationException` | `CursorWindowAllocationException` |
| `h` | `h` | `LinkedList` |
| `h2` | `h2` | `LinkedList` |
| `ip3Var` | `ip3Var` | `ip3` |

### `mpl0`

*Source:* `defpackage/mpl0.java` - class

| Field | JSON | Type |
|---|---|---|
| `url` | `url` | `String` |

### `mpq1`

*Source:* `defpackage/mpq1.java` - class - body of `rc90<ptx1>`

*(no fields - marker/interface type)*

### `mr8`

*Source:* `defpackage/mr8.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `Rect` |
| `b` | `b` | `int` |
| `c` | `c` | `int` |
| `d` | `d` | `boolean` |
| `e` | `e` | `Matrix` |
| `f` | `f` | `boolean` |

### `mrp1`

*Source:* `defpackage/mrp1.java` - class

| Field | JSON | Type |
|---|---|---|
| `captcha` | `captcha` | `String` |
| `confirmInfo` | `confirmInfo` | `d3r` |
| `guid` | `guid` | `String` |

### `msl2`

*Source:* `defpackage/msl2.java` - interface

*(no fields - marker/interface type)*

### `mt81`

*Source:* `defpackage/mt81.java` - class

| Field | JSON | Type |
|---|---|---|
| `count` | `count` | `int` |

### `mtb`

*Source:* `defpackage/mtb.java` - class

| Field | JSON | Type |
|---|---|---|
| `bills` | `bills` | `List<cpb>` |
| `status` | `status` | `osb` |
| `sum` | `sum` | `npe2` |

### `mv81`

*Source:* `defpackage/mv81.java` - class

| Field | JSON | Type |
|---|---|---|
| `url` | `url` | `String` |

### `mvo0`

*Source:* `defpackage/mvo0.java` - class

| Field | JSON | Type |
|---|---|---|
| `actions` | `actions` | `x41` |
| `autopaymentInfo` | `autopaymentInfo` | `bt8` |
| `billId` | `billId` | `String` |
| `billInfo` | `billInfo` | `lsb` |
| `billUid` | `billUid` | `String` |
| `description` | `description` | `String` |
| `image` | `image` | `qpl0` |
| `keyRequisite` | `keyRequisite` | `mfq0` |
| `metricsInfo` | `metricsInfo` | `c311` |
| `name` | `name` | `String` |
| `paymentItemId` | `paymentItemId` | `String` |
| `serviceId` | `serviceId` | `String` |
| `subscription` | `subscription` | `qka2` |
| `type` | `type` | `String` |
| `uin` | `uin` | `String` |

### `mvt`

*Source:* `defpackage/mvt.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `subtitle` | `subtitle` | `String` |
| `title` | `title` | `String` |

### `mw70`

*Source:* `defpackage/mw70.java` - class

*(no fields - marker/interface type)*

### `my90`

*Source:* `defpackage/my90.java` - class - body of `rc90<Unit>`

*(no fields - marker/interface type)*

### `myo0`

*Source:* `defpackage/myo0.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `zj92` |
| `message` | `message` | `String` |

### `n`

*Source:* `defpackage/n.java` - interface

*(no fields - marker/interface type)*

### `n2r1`

*Source:* `defpackage/n2r1.java` - class

| Field | JSON | Type |
|---|---|---|
| `text` | `text` | `String` |
| `title` | `title` | `String` |
| `type` | `type` | `String` |

### `n3f`

*Source:* `defpackage/n3f.java` - class

| Field | JSON | Type |
|---|---|---|
| `buttonText` | `buttonText` | `String` |
| `deeplinkURL` | `deeplinkURL` | `String` |
| `description` | `description` | `String` |
| `flowURL` | `flowURL` | `String` |
| `status` | `status` | `String` |
| `title` | `title` | `String` |

### `n3f2`

*Source:* `defpackage/n3f2.java` - class

| Field | JSON | Type |
|---|---|---|
| `phones` | `phones` | `List<i3f2>` |

### `n3s`

*Source:* `defpackage/n3s.java` - class

| Field | JSON | Type |
|---|---|---|
| `changeSubscriptionAvailable` | `changeSubscriptionAvailable` | `boolean` |
| `deletePaymentIsAvailable` | `deletePaymentIsAvailable` | `boolean` |
| `openPaymentIsAvailable` | `openPaymentIsAvailable` | `boolean` |

### `n4d0`

*Source:* `defpackage/n4d0.java` - class

| Field | JSON | Type |
|---|---|---|
| `maxLength` | `maxLength` | `m4d0` |
| `minLength` | `minLength` | `m4d0` |
| `regExp` | `regExp` | `m4d0` |

### `n4s`

*Source:* `defpackage/n4s.java` - class

| Field | JSON | Type |
|---|---|---|
| `changeSubscription` | `changeSubscription` | `czk` |
| `deleteItem` | `deleteItem` | `qt10` |
| `openPayment` | `openPayment` | `zn81` |

### `n5f1`

*Source:* `defpackage/n5f1.java` - class

| Field | JSON | Type |
|---|---|---|
| `events` | `events` | `List<a>` |
| `amount` | `amount` | `c0f1` |
| `date` | `date` | `String` |
| `nationalAmount` | `nationalAmount` | `String` |

### `n711`

*Source:* `defpackage/n711.java` - class

| Field | JSON | Type |
|---|---|---|
| `creationDate` | `creationDate` | `Date` |
| `devId` | `devId` | `String` |
| `deviceName` | `deviceName` | `String` |
| `id` | `id` | `String` |
| `lastSessionDate` | `lastSessionDate` | `Date` |
| `platformName` | `platformName` | `String` |
| `pushSupported` | `pushSupported` | `boolean` |
| `version` | `version` | `String` |

### `n96`

*Source:* `defpackage/n96.java` - class - body of `rc90<b96>`

*(no fields - marker/interface type)*

### `na90`

*Source:* `defpackage/na90.java` - class

| Field | JSON | Type |
|---|---|---|
| `body` | `body` | `ha90` |
| `error` | `error` | `tg80` |
| `success` | `success` | `boolean` |

### `nb80`

*Source:* `defpackage/nb80.java` - class

| Field | JSON | Type |
|---|---|---|
| `action` | `action` | `cb80` |
| `clickedScreen` | `clickedScreen` | `rc80` |
| `link` | `link` | `String` |
| `metric` | `metric` | `String` |
| `properties` | `properties` | `Map<String, String>` |
| `screenName` | `screenName` | `String` |
| `text` | `text` | `String` |
| `workflow` | `workflow` | `ed80` |

### `nc6`

*Source:* `defpackage/nc6.java` - class

| Field | JSON | Type |
|---|---|---|
| `button` | `button` | `t2f` |
| `count` | `count` | `zqt` |
| `hint` | `hint` | `String` |
| `informationPlatform` | `informationPlatform` | `qc20` |
| `issueId` | `issueId` | `String` |
| `organizationName` | `organizationName` | `String` |
| `placementPrice` | `placementPrice` | `s5j1` |
| `releaseDescription` | `releaseDescription` | `qc20` |
| `repaymentConditions` | `repaymentConditions` | `List<u8q1>` |
| `subtitle` | `subtitle` | `String` |
| `title` | `title` | `String` |
| `total` | `total` | `cr11` |
| `typeDfa` | `typeDfa` | `nzf2` |

### `ndc1`

*Source:* `defpackage/ndc1.java` - class

| Field | JSON | Type |
|---|---|---|
| `isCreateAutoPayment` | `createAutoPayment` | `Boolean` |
| `isDigitalReceiptEnabled` | `accessDigitalReceipt` | `Boolean` |
| `isGetBalanceEnabled` | `isGetBalanceEnabled` | `Boolean` |
| `isGetBillsEnabled` | `getBills` | `Boolean` |
| `isPayEnabled` | `pay` | `Boolean` |
| `isRemoveEnabled` | `remove` | `Boolean` |
| `isRenameEnabled` | `rename` | `Boolean` |
| `isSendMetersDataEnabled` | `sendMetersData` | `Boolean` |
| `isSubscribeEnabled` | `subscribe` | `Boolean` |

### `ndm`

*Source:* `defpackage/ndm.java` - class

| Field | JSON | Type |
|---|---|---|
| `nextPayDate` | `nextPayDate` | `String` |

### `nec0`

*Source:* `defpackage/nec0.java` - class

| Field | JSON | Type |
|---|---|---|
| `anyStorage` | `anyStorage` | `Map<String, Object>` |
| `id` | `id` | `String` |
| `properties` | `properties` | `Map<String, Object>` |
| `title` | `title` | `String` |
| `type` | `type` | `String` |
| `values` | `values` | `List<String>` |

### `nej`

*Source:* `defpackage/nej.java` - class

| Field | JSON | Type |
|---|---|---|
| `currency` | `currency` | `String` |
| `description` | `description` | `String` |
| `style` | `style` | `String` |
| `title` | `title` | `String` |
| `value` | `value` | `BigDecimal` |

### `nf6`

*Source:* `defpackage/nf6.java` - class

| Field | JSON | Type |
|---|---|---|
| `hint` | `hint` | `String` |
| `title` | `title` | `String` |
| `value` | `value` | `iu20` |

### `nh92`

*Source:* `defpackage/nh92.java` - class

| Field | JSON | Type |
|---|---|---|
| `key` | `key` | `String` |
| `objectType` | `objectType` | `String` |
| `value` | `value` | `List<rh92>` |

### `nj30`

*Source:* `defpackage/nj30.java` - class

| Field | JSON | Type |
|---|---|---|
| `dfaInfo` | `dfaInfo` | `u530` |
| `error` | `error` | `wfa0` |

### `nk91`

*Source:* `defpackage/nk91.java` - class

| Field | JSON | Type |
|---|---|---|
| `depositId` | `depositId` | `Long` |
| `isShowBalance` | `showBalance` | `Boolean` |
| `phoneNumber` | `phoneNumber` | `String` |

### `nkc1`

*Source:* `defpackage/nkc1.java` - class

| Field | JSON | Type |
|---|---|---|
| `billId` | `billId` | `String` |
| `contextMenu` | `contextMenu` | `n3s` |
| `iconName` | `iconName` | `String` |
| `iconUrl` | `iconUrl` | `String` |
| `id` | `id` | `String` |
| `isSubscribed` | `isSubscribed` | `boolean` |
| `paramsForAnalytics` | `paramsForAnalytics` | `List<zib1>` |
| `paymentType` | `paymentType` | `String` |
| `price` | `price` | `nrc1` |
| `secondSubtitle` | `secondSubtitle` | `String` |
| `status` | `status` | `g1d1` |
| `subtitle` | `subtitle` | `String` |
| `title` | `title` | `String` |
| `voiceOverText` | `voiceOverText` | `String` |

### `nl`

*Source:* `defpackage/nl.java` - class

| Field | JSON | Type |
|---|---|---|
| `i2` | `i2` | `int` |
| `a` | `a` | `int` |
| `pbfVar` | `pbfVar` | `pbf` |
| `obj2` | `obj2` | `Object` |
| `equals` | `equals` | `boolean` |
| `pbfVar2` | `pbfVar2` | `pbf` |
| `obj3` | `obj3` | `Object` |
| `equals2` | `equals2` | `boolean` |
| `v5d2Var` | `v5d2Var` | `v5d2` |

### `nla2`

*Source:* `defpackage/nla2.java` - class - body of `rc90<ola2>`

*(no fields - marker/interface type)*

### `nls1`

*Source:* `defpackage/nls1.java` - class

| Field | JSON | Type |
|---|---|---|
| `isVerified` | `isVerified` | `boolean` |
| `vuid` | `vuid` | `String` |

### `nn92`

*Source:* `defpackage/nn92.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `description` | `description` | `String` |
| `name` | `name` | `String` |

### `nnl0`

*Source:* `defpackage/nnl0.java` - class - body of `rc90<onl0>`

*(no fields - marker/interface type)*

### `npb2`

*Source:* `defpackage/npb2.java` - interface

*(no fields - marker/interface type)*

### `npe2`

*Source:* `defpackage/npe2.java` - class

| Field | JSON | Type |
|---|---|---|
| `amount` | `amount` | `BigDecimal` |
| `currency` | `currency` | `String` |

### `npo1`

*Source:* `defpackage/npo1.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `Integer` |

### `nrc1`

*Source:* `defpackage/nrc1.java` - class

| Field | JSON | Type |
|---|---|---|
| `currency` | `currency` | `String` |
| `prefix` | `prefix` | `String` |
| `price` | `price` | `String` |

### `nsb`

*Source:* `defpackage/nsb.java` - class

| Field | JSON | Type |
|---|---|---|
| `lastUpdateDate` | `lastUpdateDate` | `String` |
| `totalSum` | `totalSum` | `lpe2` |

### `nto1`

*Source:* `defpackage/nto1.java` - class

| Field | JSON | Type |
|---|---|---|
| `subTypeDescription` | `subTypeDescription` | `String` |
| `type` | `type` | `String` |

### `nui2`

*Source:* `defpackage/nui2.java` - class - body of `rc90<xui2>`

*(no fields - marker/interface type)*

### `nuo0`

*Source:* `defpackage/nuo0.java` - class

| Field | JSON | Type |
|---|---|---|
| `organizationName` | `organizationName` | `String` |
| `title` | `title` | `String` |

### `nut`

*Source:* `defpackage/nut.java` - class

*(no fields - marker/interface type)*

### `ny90`

*Source:* `defpackage/ny90.java` - class - body of `rc90<Unit>`

*(no fields - marker/interface type)*

### `nye`

*Source:* `defpackage/nye.java` - class

| Field | JSON | Type |
|---|---|---|
| `document` | `document` | `a` |
| `flow` | `flow` | `String` |
| `page` | `page` | `String` |

### `nza2`

*Source:* `defpackage/nza2.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `title` | `title` | `String` |

### `nzf0`

*Source:* `defpackage/nzf0.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |

### `nzf2`

*Source:* `defpackage/nzf2.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `title` | `title` | `String` |
| `type` | `type` | `String` |

### `o`

*Source:* `defpackage/o.java` - interface

*(no fields - marker/interface type)*

### `o0d1`

*Source:* `defpackage/o0d1.java` - class

| Field | JSON | Type |
|---|---|---|
| `actionButtonList` | `actionButtonList` | `List<b0d1>` |
| `itemList` | `itemList` | `List<p0d1>` |
| `metricsList` | `metricsList` | `List<m0d1>` |
| `options` | `options` | `r0d1` |
| `profileId` | `profileId` | `String` |
| `sectionId` | `sectionId` | `String` |

### `o2r1`

*Source:* `defpackage/o2r1.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `message` | `message` | `String` |
| `title` | `title` | `String` |
| `type` | `type` | `String` |

### `o3x1`

*Source:* `defpackage/o3x1.java` - class

| Field | JSON | Type |
|---|---|---|
| `blocks` | `blocks` | `List<gqc>` |
| `deeplink` | `deeplink` | `String` |
| `id` | `id` | `String` |
| `launcherFeatureName` | `launcherFeatureName` | `String` |
| `title` | `title` | `String` |

### `o480`

*Source:* `defpackage/o480.java` - class

*(no fields - marker/interface type)*

### `o52`

*Source:* `defpackage/o52.java` - class - body of `rc90<a>`

| Field | JSON | Type |
|---|---|---|
| `home` | `home` | `b` |
| `provider` | `provider` | `c` |
| `billUid` | `billUid` | `String` |
| `itemId` | `itemId` | `String` |
| `profileId` | `profileId` | `String` |
| `billUid` | `billUid` | `String` |
| `itemId` | `itemId` | `String` |
| `providerId` | `providerId` | `String` |

### `o580`

*Source:* `defpackage/o580.java` - class

| Field | JSON | Type |
|---|---|---|
| `phones` | `phones` | `List<String>` |
| `showBookmark` | `showBookmark` | `boolean` |

### `o600`

*Source:* `defpackage/o600.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `File` |
| `b` | `b` | `boolean` |
| `c` | `c` | `hm41` |
| `o600Var` | `o600Var` | `o600` |
| `str2` | `str2` | `String` |
| `str3` | `str3` | `String` |
| `j` | `j` | `long` |
| `j` | `j` | `long` |
| `g` | `g` | `long` |
| `insertWithOnConflict` | `insertWithOnConflict` | `long` |

### `o9e1`

*Source:* `defpackage/o9e1.java` - class

| Field | JSON | Type |
|---|---|---|
| `nextPayDate` | `nextPayDate` | `String` |
| `sum` | `sum` | `lpe2` |

### `oc20`

*Source:* `defpackage/oc20.java` - class

| Field | JSON | Type |
|---|---|---|
| `linesMax` | `linesMax` | `int` |
| `name` | `name` | `String` |
| `title` | `title` | `String` |

### `oc6`

*Source:* `defpackage/oc6.java` - class - body of `rc90<mc6>`

*(no fields - marker/interface type)*

### `oc80`

*Source:* `defpackage/oc80.java` - class

| Field | JSON | Type |
|---|---|---|
| `newCost` | `newCost` | `String` |
| `oldCost` | `oldCost` | `String` |
| `title` | `title` | `String` |

### `od9`

*Source:* `defpackage/od9.java` - class

| Field | JSON | Type |
|---|---|---|
| `fields` | `fields` | `List<au1>` |
| `name` | `name` | `String` |
| `number` | `number` | `String` |

### `oeg1`

*Source:* `defpackage/oeg1.java` - class

| Field | JSON | Type |
|---|---|---|
| `balanceInfo` | `balanceInfo` | `String` |
| `balanceInfoMessage` | `balanceInfoMessage` | `String` |
| `isSecret` | `isSecret` | `boolean` |
| `pictureUrl` | `pictureUrl` | `String` |
| `piggyBankId` | `piggyBankId` | `long` |
| `title` | `title` | `String` |

### `og11`

*Source:* `defpackage/og11.java` - class

| Field | JSON | Type |
|---|---|---|
| `listModels` | `info` | `List<String>` |

### `ola2`

*Source:* `defpackage/ola2.java` - class

| Field | JSON | Type |
|---|---|---|
| `items` | `items` | `List<kla2>` |

### `OneClickCouponCalendarRequest`

*Source:* `ru/sberbank/mobile/feature/brokerage/assetcard/impl/models/data/oneclick/OneClickCouponCalendarRequest.java` - class

| Field | JSON | Type |
|---|---|---|
| `classCode` | `classCode` | `String` |
| `isin` | `isin` | `String` |

### `onl0`

*Source:* `defpackage/onl0.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `title` | `title` | `String` |
| `type` | `type` | `String` |

### `opo1`

*Source:* `defpackage/opo1.java` - class

| Field | JSON | Type |
|---|---|---|
| `infoForm` | `infoForm` | `goo1` |
| `processingForm` | `processingForm` | `hoo1` |
| `status` | `status` | `npo1` |

### `oqm1`

*Source:* `defpackage/oqm1.java` - class

| Field | JSON | Type |
|---|---|---|
| `serviceName` | `serviceName` | `String` |
| `settings` | `settings` | `List<a>` |
| `columnCount` | `columnCount` | `Integer` |
| `period` | `period` | `String` |

### `osb`

*Source:* `defpackage/osb.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `psb` |
| `message` | `message` | `String` |

### `oth2`

*Source:* `defpackage/oth2.java` - class

| Field | JSON | Type |
|---|---|---|
| `profit` | `profit` | `String` |
| `relativeValue` | `relativeValue` | `String` |
| `title` | `title` | `String` |
| `value` | `value` | `cr11` |

### `otx1`

*Source:* `defpackage/otx1.java` - class - body of `rc90<a>`

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `sections` | `sections` | `List<b>` |
| `title` | `title` | `String` |
| `iconId` | `iconId` | `String` |
| `id` | `id` | `String` |
| `name` | `name` | `String` |
| `toggle` | `toggle` | `c` |
| `enabled` | `enabled` | `boolean` |

### `ouo0`

*Source:* `defpackage/ouo0.java` - class

| Field | JSON | Type |
|---|---|---|
| `organizationName` | `organizationName` | `String` |
| `title` | `title` | `String` |

### `oux1`

*Source:* `defpackage/oux1.java` - class - body of `rc90<Object>`

*(no fields - marker/interface type)*

### `ov3`

*Source:* `defpackage/ov3.java` - class

| Field | JSON | Type |
|---|---|---|
| `alias` | `alias` | `String` |
| `sendOnDisplay` | `sendOnDisplay` | `boolean` |

### `ov70`

*Source:* `defpackage/ov70.java` - class

| Field | JSON | Type |
|---|---|---|
| `accessibilities` | `accessibilities` | `List<uv70>` |
| `status` | `status` | `qv70` |
| `url` | `url` | `String` |

### `ox8`

*Source:* `defpackage/ox8.java` - class - body of `rc90<aw8>`

*(no fields - marker/interface type)*

### `oyw1`

*Source:* `defpackage/oyw1.java` - class

| Field | JSON | Type |
|---|---|---|
| `blockTitle` | `blockTitle` | `String` |
| `subCatalogList` | `subCatalogList` | `List<vyw1>` |

### `ozf0`

*Source:* `defpackage/ozf0.java` - class

| Field | JSON | Type |
|---|---|---|
| `body` | `body` | `pzf0` |
| `error` | `error` | `o2r1` |
| `success` | `success` | `boolean` |

### `p`

*Source:* `defpackage/p.java` - interface

*(no fields - marker/interface type)*

### `p0d1`

*Source:* `defpackage/p0d1.java` - class

| Field | JSON | Type |
|---|---|---|
| `banner` | `banner` | `f0d1` |
| `billInfo` | `billInfo` | `l0d1` |
| `errorInfo` | `errorInfo` | `k0d1` |
| `itemType` | `itemType` | `String` |

### `p380`

*Source:* `defpackage/p380.java` - class

| Field | JSON | Type |
|---|---|---|
| `blockTitle` | `blockTitle` | `String` |
| `subCatalog` | `subCatalog` | `List<i480>` |

### `p3f`

*Source:* `defpackage/p3f.java` - class

| Field | JSON | Type |
|---|---|---|
| `isShow` | `isShow` | `boolean` |

### `p471`

*Source:* `defpackage/p471.java` - class

| Field | JSON | Type |
|---|---|---|
| `profile` | `profile` | `b571` |

### `p4d1`

*Source:* `defpackage/p4d1.java` - class

| Field | JSON | Type |
|---|---|---|
| `eventForAnalytic` | `eventForAnalytic` | `q4d1` |
| `filters` | `filters` | `List<x7d0>` |
| `groups` | `groups` | `List<e1i0>` |

### `p530`

*Source:* `defpackage/p530.java` - class

| Field | JSON | Type |
|---|---|---|
| `button` | `button` | `t2f` |
| `coupons` | `coupons` | `jut` |
| `details` | `details` | `sv20` |
| `estimation` | `estimation` | `aqa0` |
| `informationPlatform` | `informationPlatform` | `qc20` |
| `issueId` | `issueId` | `String` |
| `organizationName` | `organizationName` | `String` |
| `releaseDescription` | `releaseDescription` | `hwp1` |

### `p580`

*Source:* `defpackage/p580.java` - class

| Field | JSON | Type |
|---|---|---|
| `contacts` | `addressbook` | `List<m580>` |

### `p5j1`

*Source:* `defpackage/p5j1.java` - class

| Field | JSON | Type |
|---|---|---|
| `currency` | `currency` | `String` |
| `currencySymbol` | `currencySymbol` | `String` |
| `price` | `price` | `BigDecimal` |

### `p5p`

*Source:* `defpackage/p5p.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `description` | `description` | `String` |
| `name` | `name` | `String` |

### `p5x1`

*Source:* `defpackage/p5x1.java` - class

| Field | JSON | Type |
|---|---|---|
| `banners` | `banners` | `List<hs9>` |
| `errCode` | `errCode` | `String` |
| `iconIll` | `iconName` | `String` |
| `infoSubtitle` | `infoSubtitle` | `String` |
| `infoTitle` | `infoTitle` | `String` |
| `items` | `items` | `List<stb>` |
| `options` | `options` | `het0` |
| `screenType` | `screenType` | `String` |
| `subtitle` | `subtitle` | `String` |
| `title` | `title` | `String` |

### `p7e0`

*Source:* `defpackage/p7e0.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `contactsList` | `contacts` | `List<String>` |
| `form` | `form` | `String` |

### `p9b2`

*Source:* `defpackage/p9b2.java` - interface

*(no fields - marker/interface type)*

### `pa90`

*Source:* `defpackage/pa90.java` - class

| Field | JSON | Type |
|---|---|---|
| `serviceId` | `serviceId` | `String` |
| `type` | `type` | `String` |

### `Pair`

*Source:* `kotlin/Pair.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `Object` |
| `b` | `b` | `Object` |

### `paj`

*Source:* `defpackage/paj.java` - class

| Field | JSON | Type |
|---|---|---|
| `action` | `action` | `raj` |
| `description` | `description` | `String` |
| `title` | `title` | `String` |

### `pbf`

*Source:* `defpackage/pbf.java` - class

*(no fields - marker/interface type)*

### `pc80`

*Source:* `defpackage/pc80.java` - class

| Field | JSON | Type |
|---|---|---|
| `date` | `date` | `String` |
| `id` | `id` | `String` |
| `levels` | `levels` | `List<Integer>` |

### `pdh1`

*Source:* `defpackage/pdh1.java` - class

| Field | JSON | Type |
|---|---|---|
| `actions` | `actions` | `List<List<tch1>>` |
| `agreements` | `agreements` | `List<String>` |
| `assets` | `assets` | `List<fdh1>` |
| `empty` | `empty` | `qch1` |
| `iir` | `iir` | `rdh1` |
| `investGoal` | `investGoal` | `beh1` |
| `margin` | `margin` | `eeh1` |
| `parameters` | `parameters` | `keh1` |
| `robo` | `robo` | `qch1` |
| `summary` | `summary` | `cfh1` |
| `survey` | `survey` | `ffh1` |

### `pfa0`

*Source:* `defpackage/pfa0.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `Integer` |
| `reason` | `reason` | `String` |

### `ph30`

*Source:* `defpackage/ph30.java` - class

| Field | JSON | Type |
|---|---|---|
| `dfaAssets` | `assets` | `List<rh30>` |
| `estimation` | `estimation` | `aqa0` |
| `sequentialNumber` | `sequentialNumber` | `int` |
| `signOpen` | `signOpen` | `Boolean` |
| `subtitle` | `subtitle` | `String` |
| `title` | `title` | `String` |

### `ph92`

*Source:* `defpackage/ph92.java` - class

| Field | JSON | Type |
|---|---|---|
| `paramKey` | `paramKey` | `String` |
| `paramValue` | `paramValue` | `String` |

### `pj40`

*Source:* `defpackage/pj40.java` - class

| Field | JSON | Type |
|---|---|---|
| `documentId` | `documentId` | `String` |

### `pjq1`

*Source:* `defpackage/pjq1.java` - class

| Field | JSON | Type |
|---|---|---|
| `additionalInfoList` | `addInfoList` | `List<vt1>` |
| `id` | `id` | `String` |
| `solutionItem` | `solution` | `xz72` |
| `status` | `status` | `clq1` |
| `subject` | `subject` | `String` |

### `pk92`

*Source:* `defpackage/pk92.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `description` | `description` | `String` |
| `title` | `title` | `String` |

### `pks1`

*Source:* `defpackage/pks1.java` - class

| Field | JSON | Type |
|---|---|---|
| `mScreens` | `mScreens` | `xks1` |

### `pkt1`

*Source:* `defpackage/pkt1.java` - class

| Field | JSON | Type |
|---|---|---|
| `absence` | `absence` | `qh` |
| `email` | `email` | `String` |
| `isBlocked` | `isContactActionsBlocked` | `Boolean` |
| `name` | `firstname` | `String` |
| `office` | `office` | `alt1` |
| `patronymic` | `patronymic` | `String` |
| `phone` | `phone` | `String` |
| `photo` | `photo` | `String` |
| `primary` | `primary` | `boolean` |
| `profile` | `profile` | `String` |
| `surname` | `surname` | `String` |
| `type` | `code` | `String` |

### `pkx1`

*Source:* `defpackage/pkx1.java` - class

| Field | JSON | Type |
|---|---|---|
| `showAddButton` | `showAddButton` | `boolean` |
| `subtitle` | `subtitle` | `String` |
| `title` | `title` | `String` |

### `pnl0`

*Source:* `defpackage/pnl0.java` - class

| Field | JSON | Type |
|---|---|---|
| `productId` | `productId` | `long` |

### `pnm0`

*Source:* `defpackage/pnm0.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `icon` | `icon` | `String` |
| `title` | `title` | `String` |

### `po00`

*Source:* `defpackage/po00.java` - class

| Field | JSON | Type |
|---|---|---|
| `amount` | `amount` | `BigDecimal` |
| `beginDate` | `beginDate` | `String` |
| `currencyCode` | `currencyCode` | `String` |
| `debtProductBeginDate` | `debtProductBeginDate` | `String` |
| `productName` | `productName` | `String` |
| `reasonDebtName` | `reasonDebtName` | `String` |
| `uin` | `uin` | `String` |

### `poj1`

*Source:* `defpackage/poj1.java` - class

| Field | JSON | Type |
|---|---|---|
| `contract` | `contract` | `d` |
| `product` | `product` | `g` |
| `accountType` | `accountType` | `String` |
| `balanceAmount` | `balanceAmount` | `String` |
| `description` | `description` | `String` |
| `deviation` | `deviation` | `String` |
| `profitabilityOverAll` | `profitabilityOverAll` | `C0038a` |
| `title` | `title` | `String` |
| `items` | `items` | `List<a>` |
| `title` | `title` | `String` |
| `title` | `title` | `String` |
| `value` | `value` | `String` |
| `actionId` | `actionId` | `String` |
| `actionName` | `actionName` | `String` |
| `description` | `description` | `String` |
| `document` | `document` | `Map<String, String>` |
| `dropCache` | `invalidateCard` | `Boolean` |
| `title` | `title` | `String` |
| `accountInfo` | `accountInfo` | `a` |
| `accountProperties` | `accountProperties` | `b` |
| `actionAdditional` | `actionAdditional` | `String` |
| `actionError` | `actionError` | `String` |
| `actionNotification` | `actionNotification` | `String` |
| `actions` | `actions` | `List<c>` |
| `nextPayoutInfo` | `nextPayoutInfo` | `e` |
| `payoutInfo` | `payoutInfo` | `f` |
| `icon` | `icon` | `String` |
| `text` | `text` | `String` |
| `description` | `description` | `String` |
| `payoutDetails` | `payoutDetails` | `List<a>` |
| `text` | `text` | `String` |
| `value` | `value` | `String` |
| `description` | `description` | `String` |
| `value` | `value` | `String` |
| `chartQuery` | `graphQuery` | `Map<String, String>` |
| `chartTitle` | `graphTitle` | `String` |
| `chartTooltipDesc` | `chartTooltipDesc` | `String` |
| `chartTooltipTitle` | `chartTooltipTitle` | `String` |
| `freshChartInfo` | `freshGraphInfo` | `String` |
| `productCode` | `productCode` | `String` |
| `title` | `title` | `String` |

### `pp62`

*Source:* `defpackage/pp62.java` - class

| Field | JSON | Type |
|---|---|---|
| `planCategories` | `budgetCategoryList` | `List<rp62>` |

### `psb`

*Source:* `defpackage/psb.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `obj` | `obj` | `Object` |

### `pso0`

*Source:* `defpackage/pso0.java` - class - body of `rc90<a>`

| Field | JSON | Type |
|---|---|---|
| `widgets` | `widgets` | `List<dzl2>` |

### `psx1`

*Source:* `defpackage/psx1.java` - class - body of `rc90<hjw1>`

*(no fields - marker/interface type)*

### `pt10`

*Source:* `defpackage/pt10.java` - class

| Field | JSON | Type |
|---|---|---|
| `cancelButtonText` | `cancelButtonText` | `String` |
| `deleteButtonText` | `deleteButtonText` | `String` |
| `iconName` | `iconName` | `String` |
| `subtitle` | `subtitle` | `String` |
| `title` | `title` | `String` |

### `ptx1`

*Source:* `defpackage/ptx1.java` - class

| Field | JSON | Type |
|---|---|---|
| `sectionsSettings` | `sectionsSettings` | `List<kkx1>` |

### `pun1`

*Source:* `defpackage/pun1.java` - class - body of `rc90<Object>`

*(no fields - marker/interface type)*

### `pv70`

*Source:* `defpackage/pv70.java` - class - body of `rc90<ov70>`

*(no fields - marker/interface type)*

### `pxf0`

*Source:* `defpackage/pxf0.java` - class - body of `rc90<b>`

| Field | JSON | Type |
|---|---|---|
| `provider` | `provider` | `f` |
| `screenType` | `screenType` | `String` |
| `featureName` | `featureName` | `String` |
| `isRemoveEnabled` | `remove` | `Boolean` |
| `url` | `url` | `String` |
| `actions` | `actions` | `a` |
| `deeplink` | `deeplink` | `String` |
| `launcher` | `launcher` | `h` |
| `title` | `title` | `String` |
| `id` | `id` | `String` |
| `image` | `image` | `c` |
| `lifeStyleInfo` | `lifeStyleInfo` | `d` |
| `name` | `name` | `String` |
| `options` | `options` | `e` |
| `surveyInfo` | `surveyInfo` | `g` |

### `pye2`

*Source:* `defpackage/pye2.java` - class

| Field | JSON | Type |
|---|---|---|
| `transactionWallets` | `tcAccounts` | `List<l5k1>` |

### `pzf0`

*Source:* `defpackage/pzf0.java` - class

| Field | JSON | Type |
|---|---|---|
| `debtItems` | `debtItems` | `List<wo00>` |

### `pzg`

*Source:* `defpackage/pzg.java` - interface

*(no fields - marker/interface type)*

### `q`

*Source:* `defpackage/q.java` - interface

*(no fields - marker/interface type)*

### `q0g0`

*Source:* `defpackage/q0g0.java` - class - body of `rc90<a>`

| Field | JSON | Type |
|---|---|---|
| `requisites` | `requisites` | `List<b>` |
| `lengthRange` | `length` | `C0031a` |
| `message` | `message` | `String` |
| `maxLength` | `maxLength` | `int` |
| `minLength` | `minLength` | `int` |
| `message` | `message` | `String` |
| `regex` | `regexp` | `a` |
| `value` | `value` | `String` |
| `message` | `message` | `String` |
| `code` | `code` | `String` |
| `singleSelect` | `singleSelect` | `a` |
| `value` | `value` | `String` |
| `selectedIndex` | `selectedIndex` | `Integer` |
| `values` | `values` | `List<String>` |
| `data` | `data` | `c` |
| `description` | `description` | `String` |
| `id` | `code` | `String` |
| `name` | `name` | `String` |
| `type` | `type` | `d` |
| `validators` | `validators` | `List<e>` |

### `q380`

*Source:* `defpackage/q380.java` - class

| Field | JSON | Type |
|---|---|---|
| `blocks` | `blocks` | `List<p380>` |
| `pagination` | `pagination` | `f190` |
| `shortcuts` | `shortcuts` | `List<g480>` |
| `title` | `title` | `String` |

### `q3r1`

*Source:* `defpackage/q3r1.java` - class

| Field | JSON | Type |
|---|---|---|
| `autoConnect` | `autoConnect` | `Boolean` |
| `currentCost` | `currentCost` | `String` |
| `currentTariff` | `currentTariff` | `String` |
| `depositHideBalance` | `depositHideBalance` | `Boolean` |
| `depositMaxBalanceNotification` | `depositMaxBalanceNotification` | `Long` |
| `depositMaxSumNotification` | `depositMaxSumNotification` | `Long` |
| `depositMinMaxBalanceNotification` | `depositMinMaxBalanceNotification` | `Long` |
| `depositMinMaxSumNotification` | `depositMinMaxSumNotification` | `Long` |
| `estimatedEconomCost` | `estimatedEconomCost` | `String` |
| `estimatedFullCost` | `estimatedFullCost` | `String` |
| `exceptionsTypeOfNotifications` | `exceptionsTypeOfNotifications` | `List<Integer>` |
| `friendlyTextType` | `friendlyTextType` | `Integer` |
| `hideBalanceWallet` | `hideBalanceWallet` | `Boolean` |
| `maxMinSumIncomeNotification` | `maxMinSumIncomeNotification` | `String` |
| `maxMinSumNotification` | `maxMinSumNotification` | `String` |
| `minSumIncomeNotification` | `minSumIncomeNotification` | `String` |
| `minSumNotification` | `minSumNotification` | `String` |
| `new2BankPhoneNumber` | `new2BankPhoneNumber` | `String` |
| `newProfile` | `newProfile` | `boolean` |
| `nextPaymentDate` | `nextPaymentDate` | `String` |
| `notificationChannel` | `notificationChannel` | `String` |
| `notificationsPlus` | `notificationsPlus` | `Boolean` |
| `payBySberSpasibo` | `payBySberSpasibo` | `Boolean` |
| `paymentBlock` | `paymentBlock` | `String` |
| `permissionItems` | `permissionItems` | `List<i3r1>` |
| `phoneBlockCode` | `phoneBlockCode` | `Integer` |
| `phoneNumber` | `phoneNumber` | `String` |
| `profileStatus` | `profileStatus` | `List<String>` |
| `pushInform` | `pushInform` | `Integer` |
| `quickServices` | `quickServices` | `Integer` |
| `requestState` | `operationHistoryRequestState` | `g3r1` |
| `str14` | `str14` | `String` |
| `bool6` | `bool6` | `Boolean` |

### `q471`

*Source:* `defpackage/q471.java` - class

| Field | JSON | Type |
|---|---|---|
| `profile` | `profile` | `c571` |

### `q4d1`

*Source:* `defpackage/q4d1.java` - class

| Field | JSON | Type |
|---|---|---|
| `name` | `name` | `String` |
| `parameters` | `parameters` | `Map<String, String>` |

### `q580`

*Source:* `defpackage/q580.java` - class - body of `rc90<r580>`

*(no fields - marker/interface type)*

### `q7b0`

*Source:* `defpackage/q7b0.java` - class

| Field | JSON | Type |
|---|---|---|
| `amount` | `amount` | `k7b0` |
| `check` | `check` | `bfm` |
| `date` | `date` | `String` |
| `id` | `transferId` | `String` |
| `status` | `status` | `y7b0` |

### `q851`

*Source:* `defpackage/q851.java` - class - body of `rc90<m851>`

*(no fields - marker/interface type)*

### `q9b2`

*Source:* `defpackage/q9b2.java` - class

| Field | JSON | Type |
|---|---|---|
| `b` | `b` | `Size` |
| `c` | `c` | `sa70` |
| `d` | `d` | `pzg` |
| `e` | `e` | `boolean` |
| `f` | `f` | `zig` |
| `g` | `g` | `b` |
| `h` | `h` | `zig` |
| `i` | `i` | `b` |
| `j` | `j` | `b` |
| `k` | `k` | `eam0` |
| `l` | `l` | `mr8` |
| `m` | `m` | `p9b2` |
| `n` | `n` | `Executor` |
| `mr8Var` | `mr8Var` | `mr8` |

### `q9h`

*Source:* `defpackage/q9h.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `value` | `value` | `ili2` |

### `qa90`

*Source:* `defpackage/qa90.java` - class

| Field | JSON | Type |
|---|---|---|
| `element` | `element` | `ia90` |
| `elementType` | `elementType` | `String` |
| `organization` | `organization` | `ja90` |
| `service` | `service` | `pa90` |

### `qb12`

*Source:* `defpackage/qb12.java` - class - body of `rc90<k612>`

*(no fields - marker/interface type)*

### `qbj`

*Source:* `defpackage/qbj.java` - class

| Field | JSON | Type |
|---|---|---|
| `curNetPos` | `curNetPos` | `nej` |
| `planNetPos` | `planNetPos` | `nej` |

### `qbk1`

*Source:* `defpackage/qbk1.java` - class - body of `rc90<Object>`

*(no fields - marker/interface type)*

### `qc20`

*Source:* `defpackage/qc20.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `linesMax` | `linesMax` | `Integer` |
| `title` | `title` | `String` |

### `qch1`

*Source:* `defpackage/qch1.java` - class

| Field | JSON | Type |
|---|---|---|
| `action` | `action` | `tch1` |
| `description` | `description` | `String` |
| `title` | `title` | `String` |

### `qdf1`

*Source:* `defpackage/qdf1.java` - class

| Field | JSON | Type |
|---|---|---|
| `fromDate` | `fromDate` | `String` |
| `toDate` | `toDate` | `String` |

### `qdh1`

*Source:* `defpackage/qdh1.java` - class

| Field | JSON | Type |
|---|---|---|
| `curNetPos` | `curNetPos` | `yfh1` |
| `planNetPos` | `planNetPos` | `yfh1` |

### `qec1`

*Source:* `defpackage/qec1.java` - class

| Field | JSON | Type |
|---|---|---|
| `amount` | `amount` | `String` |
| `title` | `title` | `String` |

### `qf6`

*Source:* `defpackage/qf6.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `title` | `title` | `String` |

### `qfc0`

*Source:* `defpackage/qfc0.java` - class

| Field | JSON | Type |
|---|---|---|
| `accessibility` | `accessibility` | `String` |
| `action` | `action` | `yy0` |
| `actionButton` | `actionButton` | `iw0` |
| `data` | `data` | `b100` |
| `hint` | `hint` | `String` |
| `icon` | `icon` | `byk0` |
| `id` | `fieldId` | `String` |
| `isShowBackground` | `showBackground` | `Boolean` |
| `smallIcon` | `smallIcon` | `byk0` |
| `subtitle` | `subtitle` | `String` |
| `title` | `title` | `String` |
| `titleType` | `titleType` | `String` |
| `type` | `fieldType` | `String` |

### `qh`

*Source:* `defpackage/qh.java` - class

| Field | JSON | Type |
|---|---|---|
| `comment` | `comment` | `String` |
| `status` | `status` | `String` |
| `substituteEmployee` | `substituteEmployee` | `pkt1` |

### `qhm0`

*Source:* `defpackage/qhm0.java` - class

| Field | JSON | Type |
|---|---|---|
| `indicatorsGroup` | `indicatorsGroup` | `List<mhm0>` |
| `title` | `title` | `String` |

### `qia0`

*Source:* `defpackage/qia0.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `text` | `text` | `String` |
| `title` | `title` | `String` |
| `type` | `type` | `String` |

### `qka2`

*Source:* `defpackage/qka2.java` - class

| Field | JSON | Type |
|---|---|---|
| `isActive` | `isActive` | `boolean` |

### `qkt1`

*Source:* `defpackage/qkt1.java` - class

| Field | JSON | Type |
|---|---|---|
| `employeesList` | `employees` | `List<pkt1>` |

### `qmq1`

*Source:* `defpackage/qmq1.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `data` | `data` | `zmq1` |
| `name` | `name` | `String` |

### `qnl0`

*Source:* `defpackage/qnl0.java` - class

*(no fields - marker/interface type)*

### `qpl0`

*Source:* `defpackage/qpl0.java` - class

| Field | JSON | Type |
|---|---|---|
| `semanticName` | `semanticName` | `String` |
| `url` | `url` | `String` |

### `qq21`

*Source:* `defpackage/qq21.java` - class

*(no fields - marker/interface type)*

### `qqy0`

*Source:* `defpackage/qqy0.java` - class

| Field | JSON | Type |
|---|---|---|
| `metricsList` | `metricsList` | `List<y211>` |
| `title` | `title` | `String` |

### `qrp`

*Source:* `defpackage/qrp.java` - class

| Field | JSON | Type |
|---|---|---|
| `link` | `link` | `jup` |
| `title` | `title` | `String` |

### `qsm1`

*Source:* `defpackage/qsm1.java` - class

| Field | JSON | Type |
|---|---|---|
| `groupingTypeResetMessage` | `groupingTypeResetMessage` | `String` |
| `profitabilityMethods` | `profitabilityMethods` | `List<a>` |
| `profitabilityTypeHeader` | `profitabilityTypeHeader` | `String` |
| `profitabilityTypeSubheader` | `profitabilityTypeSubheader` | `String` |
| `description` | `methodDescription` | `String` |
| `groupingTypes` | `groupingTypes` | `List<String>` |
| `label` | `methodLabel` | `String` |
| `method` | `method` | `String` |
| `title` | `methodTitle` | `String` |
| `yourPortfolioSubtitle` | `yourPortfolioSubtitle` | `String` |

### `qt`

*Source:* `defpackage/qt.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `rt` |

### `qt10`

*Source:* `defpackage/qt10.java` - class

| Field | JSON | Type |
|---|---|---|
| `alert` | `alert` | `pt10` |
| `buttonText` | `buttonText` | `String` |
| `iconName` | `iconName` | `String` |

### `qtb`

*Source:* `defpackage/qtb.java` - class

| Field | JSON | Type |
|---|---|---|
| `payment` | `payment` | `xtb` |

### `qtb0`

*Source:* `defpackage/qtb0.java` - class

| Field | JSON | Type |
|---|---|---|
| `image` | `image` | `qpl0` |
| `name` | `name` | `String` |
| `paymentItemId` | `paymentItemId` | `String` |

### `qv70`

*Source:* `defpackage/qv70.java` - class

*(no fields - marker/interface type)*

### `qws0`

*Source:* `defpackage/qws0.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `privilegesCards` | `privilegesCards` | `List<uhj1>` |
| `title` | `title` | `String` |

### `qyw1`

*Source:* `defpackage/qyw1.java` - class

| Field | JSON | Type |
|---|---|---|
| `blockList` | `blockList` | `List<oyw1>` |
| `category` | `category` | `s2d0` |
| `clientRegion` | `clientRegion` | `e3d0` |
| `pagination` | `pagination` | `sp91` |

### `qz70`

*Source:* `defpackage/qz70.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `properties` | `properties` | `z080` |
| `title` | `title` | `String` |

### `qzd1`

*Source:* `defpackage/qzd1.java` - class

| Field | JSON | Type |
|---|---|---|
| `additionalInfo` | `additionalInfo` | `List<au1>` |
| `amount` | `amount` | `BigDecimal` |
| `bankingProducts` | `bankingProducts` | `List<bn9>` |
| `category` | `category` | `String` |
| `currency` | `currency` | `k9w` |
| `date` | `date` | `Date` |
| `debt` | `debt` | `BigDecimal` |
| `debtors` | `debtors` | `List<String>` |
| `name` | `name` | `String` |
| `number` | `number` | `String` |
| `official` | `official` | `gan` |
| `penaltyType` | `penaltyType` | `p5p` |
| `productId` | `productId` | `String` |
| `repaid` | `repaid` | `BigDecimal` |
| `status` | `status` | `p5p` |
| `subjExec` | `subjExec` | `p5p` |

### `r`

*Source:* `defpackage/r.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `/* synthetic */ int` |
| `b` | `b` | `Object` |
| `j6d2Var` | `j6d2Var` | `j6d2` |
| `qq21Var` | `qq21Var` | `qq21` |
| `qq21Var2` | `qq21Var2` | `qq21` |

### `r0d1`

*Source:* `defpackage/r0d1.java` - class

| Field | JSON | Type |
|---|---|---|
| `elementsForCollapse` | `elementsForCollapse` | `j0d1` |
| `isCompleteData` | `isCompleteData` | `boolean` |

### `r2x`

*Source:* `defpackage/r2x.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `properties` | `properties` | `Map<String, Object>` |
| `title` | `title` | `String` |
| `type` | `type` | `String` |

### `r380`

*Source:* `defpackage/r380.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `logoUrl` | `logoUrl` | `String` |
| `name` | `name` | `String` |

### `r3f`

*Source:* `defpackage/r3f.java` - class

| Field | JSON | Type |
|---|---|---|
| `isShow` | `isShow` | `boolean` |

### `r51`

*Source:* `defpackage/r51.java` - class

| Field | JSON | Type |
|---|---|---|
| `showFull` | `showFull` | `Boolean` |

### `r580`

*Source:* `defpackage/r580.java` - class

| Field | JSON | Type |
|---|---|---|
| `incognito` | `incognito` | `boolean` |

### `r792`

*Source:* `defpackage/r792.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `Executor` |
| `b` | `b` | `d971` |
| `d` | `d` | `AtomicReference` |

### `r9h1`

*Source:* `defpackage/r9h1.java` - class

| Field | JSON | Type |
|---|---|---|
| `carSign` | `carSign` | `String` |
| `dateIncident` | `dateIncident` | `Date` |
| `koap` | `koap` | `String` |
| `latitude` | `latitude` | `String` |
| `longitude` | `longitude` | `String` |
| `nameGIBDD` | `nameGIBDD` | `String` |
| `place` | `place` | `String` |
| `ref` | `ref` | `String` |

### `raj`

*Source:* `defpackage/raj.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `isActive` | `isActive` | `Boolean` |
| `items` | `items` | `List<raj>` |
| `link` | `link` | `saj` |
| `style` | `style` | `String` |
| `title` | `title` | `String` |

### `rc7`

*Source:* `defpackage/rc7.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `/* synthetic */ int` |
| `b` | `b` | `boolean` |
| `c` | `c` | `int` |
| `d` | `d` | `Object` |
| `e` | `e` | `Object` |
| `f` | `f` | `Object` |
| `g` | `g` | `Object` |
| `concat` | `concat` | `String` |
| `npb2Var` | `npb2Var` | `npb2` |
| `mediaFormat` | `mediaFormat` | `MediaFormat` |
| `r792Var` | `r792Var` | `r792` |
| `gkoVar` | `gkoVar` | `gko` |
| `gkoVar2` | `gkoVar2` | `gko` |

### `rc80`

*Source:* `defpackage/rc80.java` - class

| Field | JSON | Type |
|---|---|---|
| `bottomWidgetList` | `bottomWidgetList` | `List<bd80>` |
| `button` | `button` | `hb80` |
| `name` | `name` | `String` |
| `properties` | `properties` | `Map<String, String>` |
| `startClick` | `startClick` | `nb80` |
| `subtitle` | `subtitle` | `String` |
| `tabsList` | `listTabs` | `List<vc80>` |
| `title` | `title` | `String` |
| `widgetList` | `widgetList` | `List<bd80>` |

### `rd6`

*Source:* `defpackage/rd6.java` - class

| Field | JSON | Type |
|---|---|---|
| `isActive` | `isActive` | `Boolean` |
| `link` | `link` | `j5t0` |
| `title` | `title` | `String` |

### `rdh1`

*Source:* `defpackage/rdh1.java` - class

| Field | JSON | Type |
|---|---|---|
| `action` | `action` | `tch1` |

### `re90`

*Source:* `defpackage/re90.java` - class

| Field | JSON | Type |
|---|---|---|
| `status` | `status` | `kl92` |
| `templates` | `templates` | `List<src2>` |

### `rec1`

*Source:* `defpackage/rec1.java` - class

| Field | JSON | Type |
|---|---|---|
| `amountPaid` | `amountPaid` | `int` |
| `count` | `count` | `int` |
| `subtitle` | `subtitle` | `String` |
| `title` | `title` | `String` |

### `reg1`

*Source:* `defpackage/reg1.java` - class

| Field | JSON | Type |
|---|---|---|
| `additionalText` | `additionalText` | `String` |
| `childName` | `childName` | `String` |
| `piggyBankList` | `piggyBankList` | `List<oeg1>` |
| `text` | `text` | `String` |
| `title` | `title` | `String` |

### `rh30`

*Source:* `defpackage/rh30.java` - class

| Field | JSON | Type |
|---|---|---|
| `digitalFinancialAssets` | `assets` | `List<yg30>` |
| `hintBanner` | `hintBanner` | `String` |
| `subtitle` | `subtitle` | `String` |

### `rh92`

*Source:* `defpackage/rh92.java` - class

| Field | JSON | Type |
|---|---|---|
| `data` | `data` | `List<ph92>` |
| `elementId` | `elementId` | `String` |

### `rho`

*Source:* `defpackage/rho.java` - class

| Field | JSON | Type |
|---|---|---|
| `flowIds` | `flowIds` | `List<String>` |

### `rle2`

*Source:* `defpackage/rle2.java` - class

| Field | JSON | Type |
|---|---|---|
| `actions` | `actions` | `r51` |
| `sections` | `sections` | `List<enx1>` |

### `rmb1`

*Source:* `defpackage/rmb1.java` - class

| Field | JSON | Type |
|---|---|---|
| `additionalParams` | `additionalParams` | `List<bnb1>` |
| `category` | `category` | `s2d0` |
| `clientRegion` | `clientRegion` | `e3d0` |
| `groups` | `groups` | `List<smb1>` |
| `shortcuts` | `shortcuts` | `List<ymb1>` |
| `title` | `title` | `String` |

### `rmq1`

*Source:* `defpackage/rmq1.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `data` | `data` | `fwc1` |
| `format` | `format` | `v7e0` |
| `isVisible` | `isVisible` | `boolean` |
| `name` | `name` | `String` |
| `type` | `type` | `iwc1` |

### `rp62`

*Source:* `defpackage/rp62.java` - class

| Field | JSON | Type |
|---|---|---|
| `amount` | `amount` | `String` |
| `externalId` | `externalId` | `String` |
| `id` | `id` | `String` |

### `rre2`

*Source:* `defpackage/rre2.java` - class

*(no fields - marker/interface type)*

### `rs8`

*Source:* `defpackage/rs8.java` - class

| Field | JSON | Type |
|---|---|---|
| `check` | `check` | `ndm` |
| `gibdd` | `gibdd` | `v3g0` |
| `id` | `id` | `String` |
| `name` | `name` | `String` |
| `periodic` | `periodic` | `o9e1` |
| `status` | `status` | `dt8` |
| `type` | `type` | `String` |

### `rt`

*Source:* `defpackage/rt.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `View.AccessibilityDelegate` |
| `b` | `b` | `qt` |
| `z` | `z` | `boolean` |
| `weakReference` | `weakReference` | `WeakReference` |
| `clickableSpan` | `clickableSpan` | `ClickableSpan` |

### `rv10`

*Source:* `defpackage/rv10.java` - class

| Field | JSON | Type |
|---|---|---|
| `error` | `error` | `sv10` |

### `rv20`

*Source:* `defpackage/rv20.java` - class

| Field | JSON | Type |
|---|---|---|
| `coupon` | `coupon` | `xtt` |
| `coverage` | `coverage` | `mvt` |
| `icon` | `icon` | `String` |
| `minTransactionSum` | `minTransactionSum` | `h611` |
| `nameButton` | `nameButton` | `String` |
| `qualification` | `qualification` | `String` |
| `repaymentConditions` | `repaymentConditions` | `List<t8q1>` |
| `riskRating` | `riskRating` | `vqr1` |
| `scriptUpnl` | `scriptUpnl` | `skw1` |
| `subtitle` | `subtitle` | `String` |
| `termObligations` | `termObligations` | `k6e2` |
| `titlePeriod` | `titlePeriod` | `String` |
| `upnl` | `upnl` | `String` |
| `value` | `value` | `ili2` |

### `rv30`

*Source:* `defpackage/rv30.java` - class

| Field | JSON | Type |
|---|---|---|
| `certData` | `certData` | `String` |
| `certRqId` | `certRqId` | `String` |
| `keyId` | `keyId` | `String` |
| `serial` | `serial` | `String` |

### `rvs0`

*Source:* `defpackage/rvs0.java` - class

| Field | JSON | Type |
|---|---|---|
| `counters` | `counters` | `LikesCounters` |
| `messageId` | `message_id` | `long` |
| `relevanceTimestamp` | `relevance_timestamp` | `long` |
| `state` | `state` | `hzs0` |

### `rw41`

*Source:* `defpackage/rw41.java` - class

| Field | JSON | Type |
|---|---|---|
| `collection` | `collection` | `String` |
| `dateTransaction` | `transactionDate` | `String` |
| `id` | `id` | `String` |
| `price` | `price` | `aqa0` |
| `style` | `style` | `String` |
| `templateId` | `templateId` | `String` |
| `title` | `title` | `String` |
| `url` | `url` | `String` |

### `rwp1`

*Source:* `defpackage/rwp1.java` - class

| Field | JSON | Type |
|---|---|---|
| `organizationName` | `organizationName` | `String` |
| `title` | `title` | `String` |
| `url` | `url` | `String` |

### `ryq1`

*Source:* `defpackage/ryq1.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `long` |
| `links` | `links` | `List<syq1>` |

### `ryw1`

*Source:* `defpackage/ryw1.java` - class

| Field | JSON | Type |
|---|---|---|
| `body` | `body` | `qyw1` |
| `error` | `error` | `qia0` |
| `success` | `success` | `boolean` |

### `s`

*Source:* `defpackage/s.java` - interface

*(no fields - marker/interface type)*

### `s2d0`

*Source:* `defpackage/s2d0.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `name` | `name` | `String` |

### `s2f`

*Source:* `defpackage/s2f.java` - class

| Field | JSON | Type |
|---|---|---|
| `buttonFix` | `buttonFix` | `boolean` |
| `linkRisk` | `linkRisk` | `String` |
| `text` | `text` | `String` |
| `title` | `title` | `String` |
| `url` | `url` | `String` |

### `s2o`

*Source:* `defpackage/s2o.java` - class

| Field | JSON | Type |
|---|---|---|
| `link` | `link` | `String` |
| `type` | `type` | `String` |
| `value` | `value` | `String` |

### `s3r1`

*Source:* `defpackage/s3r1.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `message` | `message` | `String` |

### `s40`

*Source:* `defpackage/s40.java` - class

| Field | JSON | Type |
|---|---|---|
| `additionalInfo` | `additionalInfo` | `String` |
| `additionalStyle` | `additionalStyle` | `zv1` |
| `amount` | `amount` | `ek3` |
| `maskedNumber` | `maskedNumber` | `String` |
| `name` | `name` | `String` |
| `style` | `style` | `String` |

### `s480`

*Source:* `defpackage/s480.java` - class

*(no fields - marker/interface type)*

### `s580`

*Source:* `defpackage/s580.java` - class - body of `rc90<p580>`

*(no fields - marker/interface type)*

### `s5j1`

*Source:* `defpackage/s5j1.java` - class

| Field | JSON | Type |
|---|---|---|
| `subtitle` | `subtitle` | `String` |
| `title` | `title` | `String` |
| `value` | `value` | `cr11` |

### `s5o`

*Source:* `defpackage/s5o.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `fields` | `fields` | `List<t2o>` |
| `order` | `order` | `int` |
| `title` | `title` | `String` |

### `s5r1`

*Source:* `defpackage/s5r1.java` - class

| Field | JSON | Type |
|---|---|---|
| `content` | `content` | `String` |
| `currency` | `currency` | `k9w` |
| `date` | `date` | `Date` |
| `description` | `description` | `String` |
| `number` | `number` | `String` |
| `repaid` | `repaid` | `BigDecimal` |
| `title` | `title` | `String` |
| `type` | `type` | `String` |

### `s660`

*Source:* `defpackage/s660.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `dividends` | `dividends` | `List<l660>` |
| `title` | `title` | `String` |

### `s78`

*Source:* `defpackage/s78.java` - class

| Field | JSON | Type |
|---|---|---|
| `autoPayments` | `autoPayments` | `List<x68>` |
| `availableTypes` | `availableTypes` | `List<wu8>` |

### `s9n`

*Source:* `defpackage/s9n.java` - class - body of `rc90<san>`

*(no fields - marker/interface type)*

### `sa70`

*Source:* `defpackage/sa70.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `int` |
| `b` | `b` | `int` |
| `str` | `str` | `String` |

### `saj`

*Source:* `defpackage/saj.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `String` |
| `uri` | `uri` | `String` |

### `san`

*Source:* `defpackage/san.java` - class

| Field | JSON | Type |
|---|---|---|
| `penaltyInfo` | `penaltyInfo` | `qzd1` |
| `textsList` | `texts` | `List<cdd2>` |

### `sd80`

*Source:* `defpackage/sd80.java` - class

| Field | JSON | Type |
|---|---|---|
| `icon` | `icon` | `String` |
| `style` | `style` | `String` |

### `SegmentTextColorToken`

*Source:* `ru/sber/nova/composecore/utils/segment/SegmentTextColorToken.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `ColorToken` |

### `sf`

*Source:* `defpackage/sf.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `title` | `title` | `String` |
| `url` | `url` | `String` |

### `sg11`

*Source:* `defpackage/sg11.java` - class - body of `rc90<og11>`

*(no fields - marker/interface type)*

### `sgb1`

*Source:* `defpackage/sgb1.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `int` |
| `picture` | `picture` | `String` |
| `text` | `text` | `String` |

### `sgm0`

*Source:* `defpackage/sgm0.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `hint` | `hint` | `String` |
| `title` | `title` | `String` |
| `value` | `value` | `String` |

### `sho`

*Source:* `defpackage/sho.java` - class - body of `rc90<ih92>`

*(no fields - marker/interface type)*

### `Size`

*Source:* `org/webrtc/Size.java` - class

| Field | JSON | Type |
|---|---|---|
| `height` | `height` | `int` |
| `width` | `width` | `int` |

### `sjh2`

*Source:* `defpackage/sjh2.java` - class

| Field | JSON | Type |
|---|---|---|
| `error` | `error` | `n2r1` |
| `message` | `message` | `tjh2` |
| `success` | `success` | `boolean` |

### `sks1`

*Source:* `defpackage/sks1.java` - class

| Field | JSON | Type |
|---|---|---|
| `additionalScreens` | `additionalScreens` | `a` |
| `advantages` | `advantages` | `b` |
| `footer` | `footer` | `c` |
| `header` | `header` | `d` |
| `docs` | `docs` | `C0047a` |
| `faq` | `faq` | `b` |
| `tariff` | `tariff` | `c` |
| `icon` | `icon` | `String` |
| `screenTitle` | `screenTitle` | `String` |
| `sections` | `sections` | `List<C0048a>` |
| `title` | `title` | `String` |
| `items` | `items` | `List<C0049a>` |
| `title` | `title` | `String` |
| `icon` | `icon` | `String` |
| `screenTitle` | `screenTitle` | `String` |
| `title` | `title` | `String` |
| `url` | `url` | `String` |
| `icon` | `icon` | `String` |
| `items` | `items` | `List<C0050a>` |
| `screenTitle` | `screenTitle` | `String` |
| `title` | `title` | `String` |
| `subtitle` | `subtitle` | `String` |
| `title` | `title` | `String` |
| `icon` | `icon` | `String` |
| `screenTitle` | `screenTitle` | `String` |
| `title` | `title` | `String` |
| `url` | `url` | `String` |
| `items` | `items` | `List<a>` |
| `title` | `title` | `String` |
| `icon` | `icon` | `String` |
| `subtitle` | `subtitle` | `String` |
| `title` | `title` | `String` |
| `findSafeButton` | `findSafeButton` | `a` |
| `title` | `title` | `String` |
| `image` | `icon` | `String` |
| `items` | `items` | `List<a>` |
| `subtitle` | `subtitle` | `String` |
| `title` | `title` | `String` |
| `icon` | `icon` | `String` |
| `text` | `text` | `String` |

### `skw1`

*Source:* `defpackage/skw1.java` - class

| Field | JSON | Type |
|---|---|---|
| `forecast` | `forecast` | `a7e0` |
| `script` | `script` | `List<kkw1>` |
| `subtitle` | `subtitle` | `String` |
| `title` | `title` | `String` |

### `sl80`

*Source:* `defpackage/sl80.java` - class

| Field | JSON | Type |
|---|---|---|
| `icon` | `icon` | `String` |
| `style` | `style` | `String` |

### `sm12`

*Source:* `defpackage/sm12.java` - class

| Field | JSON | Type |
|---|---|---|
| `actions` | `actions` | `e51` |
| `currentPrice` | `currentPrice` | `ad6` |
| `dividendsTab` | `dividendsTab` | `s660` |
| `hasAgreements` | `hasAgreements` | `Boolean` |
| `indicatorsTab` | `indicatorsTab` | `qhm0` |
| `isClientExperienced` | `isClientExperienced` | `Boolean` |
| `isSharesclubWidgetEnabled` | `isSharesclubWidgetEnabled` | `Boolean` |
| `navDescription` | `navDescription` | `String` |
| `navTitle` | `navTitle` | `String` |
| `secCode` | `secCode` | `String` |
| `summaryTab` | `summaryTab` | `z1b2` |

### `smb1`

*Source:* `defpackage/smb1.java` - class

| Field | JSON | Type |
|---|---|---|
| `actionType` | `actionType` | `String` |
| `customGroupInfo` | `customGroupInfo` | `umb1` |
| `groupCode` | `groupCode` | `String` |
| `groupInfo` | `groupInfo` | `vmb1` |
| `logoUrl` | `logoUrl` | `String` |
| `logoUrlDarkTheme` | `logoUrlDarkTheme` | `String` |
| `logoUrlLightTheme` | `logoUrlLightTheme` | `String` |
| `name` | `name` | `String` |

### `sn11`

*Source:* `defpackage/sn11.java` - class

| Field | JSON | Type |
|---|---|---|
| `moneyStatus` | `moneyStatus` | `List<zp11>` |
| `sequentialNumber` | `sequentialNumber` | `int` |
| `title` | `title` | `String` |
| `value` | `value` | `cr11` |

### `SourceContext`

*Source:* `com/google/protobuf/SourceContext.java` - class

| Field | JSON | Type |
|---|---|---|
| `gob1Var` | `gob1Var` | `gob1` |

### `sp91`

*Source:* `defpackage/sp91.java` - class

| Field | JSON | Type |
|---|---|---|
| `first` | `first` | `String` |
| `partition` | `partition` | `int` |

### `sqc1`

*Source:* `defpackage/sqc1.java` - class

| Field | JSON | Type |
|---|---|---|
| `actions` | `actions` | `ndc1` |
| `properties` | `properties` | `zsc1` |

### `sr71`

*Source:* `defpackage/sr71.java` - class

| Field | JSON | Type |
|---|---|---|
| `address` | `address` | `String` |
| `fullName` | `fullName` | `String` |
| `issuedBy` | `issuedBy` | `String` |

### `src2`

*Source:* `defpackage/src2.java` - class

| Field | JSON | Type |
|---|---|---|
| `amount` | `amount` | `String` |
| `currency` | `currency` | `String` |
| `description` | `description` | `String` |
| `id` | `id` | `String` |
| `name` | `name` | `String` |
| `type` | `type` | `String` |

### `srp`

*Source:* `defpackage/srp.java` - class

| Field | JSON | Type |
|---|---|---|
| `action` | `action` | `qrp` |
| `description` | `description` | `String` |
| `icon` | `icon` | `String` |
| `style` | `style` | `String` |
| `title` | `title` | `String` |

### `stb`

*Source:* `defpackage/stb.java` - class

| Field | JSON | Type |
|---|---|---|
| `actionButtons` | `actionButtons` | `List<bx0>` |
| `currency` | `currency` | `String` |
| `description` | `description` | `String` |
| `descriptionForVoiceOver` | `descriptionForVoiceOver` | `String` |
| `id` | `id` | `String` |
| `notification` | `notification` | `String` |
| `notificationForVoiceOver` | `notificationForVoiceOver` | `String` |
| `notificationStyle` | `notificationStyle` | `String` |
| `prefixSecondarySum` | `prefixSecondarySum` | `String` |
| `prefixSum` | `prefixSum` | `String` |
| `secondarySum` | `secondarySum` | `Double` |
| `secondarySumStyle` | `secondarySumStyle` | `String` |
| `sum` | `sum` | `Double` |
| `title` | `title` | `String` |

### `sui2`

*Source:* `defpackage/sui2.java` - class - body of `rc90<tui2>`

*(no fields - marker/interface type)*

### `sv10`

*Source:* `defpackage/sv10.java` - class

| Field | JSON | Type |
|---|---|---|
| `errorName` | `errorName` | `String` |

### `sv20`

*Source:* `defpackage/sv20.java` - class

| Field | JSON | Type |
|---|---|---|
| `averagePrice` | `averagePrice` | `s5j1` |
| `count` | `count` | `zqt` |
| `hint` | `hint` | `String` |
| `nameButton` | `nameButton` | `String` |
| `placementPrice` | `placementPrice` | `s5j1` |
| `repaymentConditions` | `repaymentConditions` | `List<u8q1>` |

### `svp`

*Source:* `defpackage/svp.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `hint` | `hint` | `String` |
| `rate` | `rate` | `Integer` |

### `swp1`

*Source:* `defpackage/swp1.java` - class

| Field | JSON | Type |
|---|---|---|
| `organizationName` | `organizationName` | `String` |
| `title` | `title` | `String` |
| `url` | `url` | `String` |

### `sxf0`

*Source:* `defpackage/sxf0.java` - class - body of `rc90<txf0>`

*(no fields - marker/interface type)*

### `sxl1`

*Source:* `defpackage/sxl1.java` - class

| Field | JSON | Type |
|---|---|---|
| `currency` | `currency` | `String` |
| `dividend` | `dividend` | `String` |
| `inflow` | `inflow` | `String` |
| `main` | `main` | `Boolean` |
| `outflow` | `outflow` | `String` |
| `period` | `period` | `String` |
| `revaluation` | `revaluation` | `String` |
| `taxAndFee` | `taxandfee` | `String` |

### `sxm1`

*Source:* `defpackage/sxm1.java` - class

| Field | JSON | Type |
|---|---|---|
| `lastModification` | `lastModification` | `String` |
| `linkHeader` | `linkHeader` | `String` |
| `messageId` | `messageId` | `String` |
| `paragraphs` | `paragraphs` | `List<a>` |
| `paragraphs` | `paragraphs` | `List<a>` |
| `text` | `text` | `String` |
| `place` | `place` | `String` |
| `subtitle` | `subTitle` | `String` |
| `text` | `text` | `String` |
| `type` | `type` | `String` |
| `deeplinkURL` | `deeplinkURL` | `String` |
| `id` | `id` | `String` |
| `subtitle` | `subTitle` | `String` |
| `text` | `text` | `String` |

### `syq1`

*Source:* `defpackage/syq1.java` - class

| Field | JSON | Type |
|---|---|---|
| `currentNotificationState` | `currentNotificationState` | `String` |
| `operationHistoryRequestState` | `operationHistoryRequestState` | `g3r1` |
| `permissionItems` | `permissionItems` | `List<i3r1>` |
| `phoneNumber` | `phoneNumber` | `String` |

### `sys0`

*Source:* `defpackage/sys0.java` - class - body of `rc90<tys0>`

*(no fields - marker/interface type)*

### `syw1`

*Source:* `defpackage/syw1.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `logoUrl` | `logoUrl` | `String` |
| `name` | `name` | `String` |

### `t`

*Source:* `defpackage/t.java` - enum

| Field | JSON | Type |
|---|---|---|
| `Auto` | `Auto` | `enum` |
| `Yes` | `Yes` | `enum` |
| `No` | `No` | `enum` |
| `NoHideDescendants` | `NoHideDescendants` | `enum` |

### `t0d1`

*Source:* `defpackage/t0d1.java` - class

| Field | JSON | Type |
|---|---|---|
| `image` | `image` | `v0d1` |
| `linkedDigitalReceipt` | `linkedDigitalReceipt` | `m9t0` |
| `providerId` | `providerId` | `String` |
| `providerName` | `providerName` | `String` |
| `serviceGroupName` | `serviceGroupName` | `String` |
| `serviceId` | `serviceId` | `String` |
| `serviceName` | `serviceName` | `String` |

### `t22`

*Source:* `defpackage/t22.java` - class

| Field | JSON | Type |
|---|---|---|
| `message` | `message` | `String` |
| `result` | `result` | `String` |

### `t2d0`

*Source:* `defpackage/t2d0.java` - class

| Field | JSON | Type |
|---|---|---|
| `groups` | `groups` | `List<w2d0>` |
| `selectAll` | `selectAll` | `eh3` |
| `title` | `title` | `String` |

### `t2f`

*Source:* `defpackage/t2f.java` - class

| Field | JSON | Type |
|---|---|---|
| `buttonFix` | `buttonFix` | `boolean` |
| `title` | `title` | `String` |
| `url` | `url` | `String` |

### `t2o`

*Source:* `defpackage/t2o.java` - class

| Field | JSON | Type |
|---|---|---|
| `accessibility` | `accessibility` | `String` |
| `action` | `action` | `s2o` |
| `code` | `code` | `String` |
| `description` | `description` | `String` |
| `fieldType` | `fieldType` | `String` |
| `icon` | `icon` | `u2o` |
| `order` | `order` | `int` |
| `title` | `title` | `String` |
| `value` | `value` | `String` |

### `t2w1`

*Source:* `defpackage/t2w1.java` - class - body of `rc90<a>`

| Field | JSON | Type |
|---|---|---|
| `isVisible` | `isVisible` | `boolean` |
| `widget` | `widget` | `C0039a` |
| `actualScore` | `actualScore` | `int` |
| `dateDescription` | `dateDescription` | `String` |
| `deeplink` | `deeplink` | `String` |
| `maxScore` | `maxScore` | `Integer` |
| `progressDescription` | `progressDescription` | `String` |
| `scoreType` | `scoreType` | `String` |
| `title` | `title` | `String` |

### `t4a0`

*Source:* `defpackage/t4a0.java` - class

| Field | JSON | Type |
|---|---|---|
| `additionalInfo` | `additionalInfo` | `List<au1>` |
| `bailiffActionsByDate` | `bailiffActionsByDate` | `List<md9>` |
| `bankingProductsList` | `bankingProducts` | `List<bn9>` |
| `buttonForExtendedInfo` | `buttonForExtendedInfo` | `n3f` |
| `buttonForIdocFssp` | `buttonForIdocFssp` | `p3f` |
| `buttonForScanED` | `buttonForScanED` | `r3f` |
| `general` | `general` | `i4f0` |
| `police` | `police` | `r9h1` |
| `restrictionsInfo` | `restrictionsInfo` | `List<v5r1>` |
| `rulingList` | `rulingList` | `List<z3s1>` |

### `t8q1`

*Source:* `defpackage/t8q1.java` - class

| Field | JSON | Type |
|---|---|---|
| `namePeriod` | `namePeriod` | `String` |
| `repaymentDate` | `repaymentDate` | `y8q1` |
| `repaymentPrice` | `repaymentPrice` | `b9q1` |

### `t9p1`

*Source:* `defpackage/t9p1.java` - class

| Field | JSON | Type |
|---|---|---|
| `iconName` | `iconName` | `String` |
| `iconUrl` | `iconUrl` | `String` |
| `id` | `id` | `String` |
| `paramsForAnalytics` | `paramsForAnalytics` | `List<zib1>` |
| `title` | `title` | `String` |

### `tan`

*Source:* `defpackage/tan.java` - class

| Field | JSON | Type |
|---|---|---|
| `archiveList` | `archiveList` | `List<man>` |
| `claimantSummaryList` | `summaryList` | `List<man>` |
| `textsList` | `texts` | `List<cdd2>` |

### `tch1`

*Source:* `defpackage/tch1.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `isActive` | `isActive` | `Boolean` |
| `link` | `link` | `vch1` |
| `style` | `style` | `String` |
| `title` | `title` | `String` |

### `tdd1`

*Source:* `defpackage/tdd1.java` - class

| Field | JSON | Type |
|---|---|---|
| `messageTitle` | `messageTitle` | `String` |

### `tde2`

*Source:* `defpackage/tde2.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `type` | `type` | `String` |

### `tdh1`

*Source:* `defpackage/tdh1.java` - class

| Field | JSON | Type |
|---|---|---|
| `agreementNumber` | `agreementNumber` | `String` |
| `title` | `title` | `String` |

### `te01`

*Source:* `defpackage/te01.java` - class

| Field | JSON | Type |
|---|---|---|
| `messageId` | `message_id` | `long` |
| `relevanceTimestamp` | `relevance_timestamp` | `long` |
| `state` | `state` | `hzs0` |

### `Text`

*Source:* `org/simpleframework/xml/Text.java` - interface

*(no fields - marker/interface type)*

### `TextWrapper`

*Source:* `ru/sberbank/mobile/core/bean/text/TextWrapper.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `int` |
| `b` | `b` | `List` |
| `c` | `c` | `CharSequence` |

### `tey1`

*Source:* `defpackage/tey1.java` - class

| Field | JSON | Type |
|---|---|---|
| `hasChildGroups` | `hasChildGroups` | `boolean` |
| `name` | `name` | `String` |

### `tf6`

*Source:* `defpackage/tf6.java` - class

| Field | JSON | Type |
|---|---|---|
| `items` | `items` | `List<uf6>` |
| `limit` | `limit` | `Integer` |
| `showAll` | `showAll` | `String` |
| `title` | `title` | `String` |

### `tg80`

*Source:* `defpackage/tg80.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `text` | `text` | `String` |
| `title` | `title` | `String` |
| `type` | `type` | `String` |

### `th92`

*Source:* `defpackage/th92.java` - class

| Field | JSON | Type |
|---|---|---|
| `firstText` | `firstText` | `String` |
| `icon` | `icon` | `String` |
| `id` | `id` | `String` |
| `secondText` | `secondText` | `String` |

### `tjh2`

*Source:* `defpackage/tjh2.java` - class

| Field | JSON | Type |
|---|---|---|
| `text` | `text` | `String` |
| `title` | `title` | `String` |

### `tjk1`

*Source:* `defpackage/tjk1.java` - class

| Field | JSON | Type |
|---|---|---|
| `forceUpdate` | `forceUpdate` | `boolean` |
| `roleCode` | `roleCode` | `int` |

### `tjy0`

*Source:* `defpackage/tjy0.java` - class

| Field | JSON | Type |
|---|---|---|
| `doneActivityList` | `doneActivityList` | `List<xjy0>` |
| `scheduledActivityList` | `scheduledActivityList` | `List<xjy0>` |

### `tm12`

*Source:* `defpackage/tm12.java` - class - body of `rc90<sm12>`

*(no fields - marker/interface type)*

### `tmb1`

*Source:* `defpackage/tmb1.java` - class

| Field | JSON | Type |
|---|---|---|
| `body` | `body` | `rmb1` |
| `error` | `error` | `qia0` |
| `success` | `success` | `boolean` |

### `tmk1`

*Source:* `defpackage/tmk1.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `order` | `order` | `Integer` |
| `payment` | `payment` | `u3c1` |
| `type` | `type` | `umk1` |

### `to`

*Source:* `defpackage/to.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `/* synthetic */ int` |
| `b` | `b` | `/* synthetic */ Object` |
| `c` | `c` | `/* synthetic */ Object` |
| `obj2` | `obj2` | `Object` |
| `th` | `th` | `Throwable` |
| `fileOutputStream` | `fileOutputStream` | `FileOutputStream` |
| `view` | `view` | `View` |

### `trb2`

*Source:* `defpackage/trb2.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `/* synthetic */ int` |
| `b` | `b` | `Object` |

### `trc`

*Source:* `defpackage/trc.java` - class

| Field | JSON | Type |
|---|---|---|
| `data` | `data` | `b100` |
| `fields` | `fields` | `List<qfc0>` |
| `id` | `blockId` | `String` |
| `type` | `blockType` | `String` |

### `tui2`

*Source:* `defpackage/tui2.java` - class

| Field | JSON | Type |
|---|---|---|
| `errorSettings` | `errorSettings` | `hla2` |
| `result` | `result` | `String` |
| `successSettings` | `successSettings` | `vui2` |

### `tw41`

*Source:* `defpackage/tw41.java` - class

| Field | JSON | Type |
|---|---|---|
| `estimation` | `estimation` | `aqa0` |
| `nftAssets` | `assets` | `List<rw41>` |
| `sequentialNumber` | `sequentialNumber` | `int` |
| `signOpen` | `signOpen` | `Boolean` |
| `subtitle` | `subtitle` | `String` |
| `title` | `title` | `String` |

### `twe`

*Source:* `defpackage/twe.java` - class

| Field | JSON | Type |
|---|---|---|
| `amountTransfer` | `amountTransfer` | `BigDecimal` |
| `productId` | `productId` | `String` |

### `txf0`

*Source:* `defpackage/txf0.java` - class

| Field | JSON | Type |
|---|---|---|
| `profileDetails` | `profileDetails` | `jkk1` |

### `tyf0`

*Source:* `defpackage/tyf0.java` - class

| Field | JSON | Type |
|---|---|---|
| `body` | `body` | `uyf0` |
| `error` | `error` | `n2r1` |
| `success` | `success` | `boolean` |

### `Type`

*Source:* `com/google/protobuf/Type.java` - class

| Field | JSON | Type |
|---|---|---|
| `sourceContext_` | `sourceContext_` | `SourceContext` |
| `syntax_` | `syntax_` | `int` |
| `gob1Var` | `gob1Var` | `gob1` |

### `tys0`

*Source:* `defpackage/tys0.java` - class

| Field | JSON | Type |
|---|---|---|
| `likeSalaryWidget` | `likeSalaryWidget` | `a` |
| `completedAmount` | `completedAmount` | `String` |
| `eventForAnalyticClick` | `eventForAnalyticClick` | `String` |
| `eventForAnalyticShow` | `eventForAnalyticShow` | `String` |
| `privilegesButton` | `privilegesButton` | `b` |
| `stepper` | `stepper` | `c` |
| `targetAmount` | `targetAmount` | `String` |
| `title` | `title` | `String` |
| `url` | `url` | `String` |
| `eventForAnalytic` | `eventForAnalytic` | `String` |
| `icon` | `icon` | `String` |
| `title` | `title` | `String` |
| `url` | `url` | `String` |
| `icon` | `icon` | `String` |
| `iconStyle` | `iconStyle` | `String` |
| `steps` | `steps` | `List<a>` |
| `state` | `state` | `String` |

### `tyw1`

*Source:* `defpackage/tyw1.java` - class

| Field | JSON | Type |
|---|---|---|
| `groupCode` | `groupCode` | `String` |
| `orgId` | `orgId` | `String` |

### `tz81`

*Source:* `defpackage/tz81.java` - class

*(no fields - marker/interface type)*

### `tzv1`

*Source:* `defpackage/tzv1.java` - class

| Field | JSON | Type |
|---|---|---|
| `widgets` | `widgets` | `List<b1w1>` |

### `u`

*Source:* `defpackage/u.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `Context` |

### `u0b2`

*Source:* `defpackage/u0b2.java` - class

| Field | JSON | Type |
|---|---|---|
| `text` | `text` | `String` |

### `u22`

*Source:* `defpackage/u22.java` - class - body of `rc90<t22>`

*(no fields - marker/interface type)*

### `u2d0`

*Source:* `defpackage/u2d0.java` - class

| Field | JSON | Type |
|---|---|---|
| `groupCode` | `groupCode` | `String` |
| `name` | `name` | `String` |
| `plCodeList` | `plCodeList` | `List<String>` |

### `u2o`

*Source:* `defpackage/u2o.java` - class

| Field | JSON | Type |
|---|---|---|
| `color` | `color` | `String` |
| `name` | `name` | `String` |

### `u380`

*Source:* `defpackage/u380.java` - class

| Field | JSON | Type |
|---|---|---|
| `groupCode` | `groupCode` | `String` |

### `u3c1`

*Source:* `defpackage/u3c1.java` - class

| Field | JSON | Type |
|---|---|---|
| `autoPaymentInfo` | `autoPaymentInfo` | `s78` |
| `billInfo` | `billInfo` | `esb` |
| `billInfoV2` | `billInfoV2` | `mtb` |
| `name` | `name` | `String` |
| `options` | `options` | `sqc1` |
| `paymentType` | `paymentType` | `l2d1` |
| `requisites` | `requisites` | `List<ewc1>` |
| `service` | `service` | `t0d1` |
| `status` | `status` | `myo0` |
| `subscription` | `subscription` | `lka2` |

### `u480`

*Source:* `defpackage/u480.java` - class - body of `rc90<Object>`

*(no fields - marker/interface type)*

### `u530`

*Source:* `defpackage/u530.java` - class

| Field | JSON | Type |
|---|---|---|
| `button` | `button` | `s2f` |
| `details` | `details` | `rv20` |
| `issueId` | `issueId` | `String` |
| `organizationName` | `organizationName` | `String` |
| `placement` | `placement` | `vog1` |
| `releaseDescription` | `releaseDescription` | `gwp1` |
| `templateId` | `templateId` | `String` |

### `u5o`

*Source:* `defpackage/u5o.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `data` | `data` | `List<String>` |
| `state` | `state` | `a6o` |
| `url` | `url` | `String` |

### `u6p`

*Source:* `defpackage/u6p.java` - class

| Field | JSON | Type |
|---|---|---|
| `buttonText` | `buttonText` | `String` |
| `collapseButton` | `collapseButton` | `v0l0` |
| `expandButton` | `expandButton` | `v0l0` |

### `u7e0`

*Source:* `defpackage/u7e0.java` - class

| Field | JSON | Type |
|---|---|---|
| `mask` | `mask` | `String` |
| `value` | `value` | `String` |

### `u8l0`

*Source:* `defpackage/u8l0.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `title` | `title` | `String` |

### `u8q1`

*Source:* `defpackage/u8q1.java` - class

| Field | JSON | Type |
|---|---|---|
| `namePeriod` | `namePeriod` | `String` |
| `repaymentCost` | `repaymentCost` | `s5j1` |
| `repaymentDate` | `repaymentDate` | `z8q1` |
| `repaymentPrice` | `repaymentPrice` | `s5j1` |
| `signOpen` | `signOpen` | `Boolean` |
| `subtitle` | `subtitle` | `String` |

### `u9p1`

*Source:* `defpackage/u9p1.java` - class

| Field | JSON | Type |
|---|---|---|
| `iconName` | `iconName` | `String` |
| `iconUrl` | `iconUrl` | `String` |
| `id` | `id` | `String` |
| `paramsForAnalytics` | `paramsForAnalytics` | `List<bmb1>` |
| `title` | `title` | `String` |

### `uan`

*Source:* `defpackage/uan.java` - class - body of `rc90<tan>`

*(no fields - marker/interface type)*

### `uaw1`

*Source:* `defpackage/uaw1.java` - class

| Field | JSON | Type |
|---|---|---|
| `sections` | `sections` | `List<o3x1>` |

### `ubj`

*Source:* `defpackage/ubj.java` - class

| Field | JSON | Type |
|---|---|---|
| `action` | `action` | `raj` |

### `uc6`

*Source:* `defpackage/uc6.java` - class

| Field | JSON | Type |
|---|---|---|
| `assetInfo` | `assetInfo` | `wc6` |

### `uca0`

*Source:* `defpackage/uca0.java` - class - body of `rc90<a>`

| Field | JSON | Type |
|---|---|---|
| `fpIsId` | `fpIsId` | `String` |
| `hardExpDate` | `hardExpDate` | `String` |
| `kid` | `kid` | `String` |
| `softExpDate` | `softExpDate` | `String` |

### `uda0`

*Source:* `defpackage/uda0.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `system` | `system` | `String` |
| `text` | `text` | `String` |
| `title` | `title` | `String` |
| `uuid` | `uuid` | `String` |

### `udd1`

*Source:* `defpackage/udd1.java` - class - body of `rc90<tdd1>`

*(no fields - marker/interface type)*

### `uf6`

*Source:* `defpackage/uf6.java` - class

| Field | JSON | Type |
|---|---|---|
| `UPnL` | `uPnL` | `a3h2` |
| `UPnLPct` | `uPnLPct` | `a3h2` |
| `agreementId` | `agreementId` | `String` |
| `balancePrice` | `balancePrice` | `a3h2` |
| `cost` | `cost` | `a3h2` |
| `count` | `count` | `Integer` |
| `countDecimal` | `countDecimal` | `BigDecimal` |
| `currentPrice` | `currentPrice` | `a3h2` |
| `market` | `market` | `a5z0` |
| `title` | `title` | `String` |
| `unit` | `unit` | `String` |
| `varMargin` | `varMargin` | `String` |

### `ufc0`

*Source:* `defpackage/ufc0.java` - class

| Field | JSON | Type |
|---|---|---|
| `accessibility` | `accessibility` | `String` |
| `action` | `action` | `yy0` |
| `actionButton` | `actionButton` | `iw0` |
| `data` | `data` | `b100` |
| `hint` | `hint` | `String` |
| `icon` | `icon` | `byk0` |
| `id` | `id` | `String` |
| `isInModule` | `isInModule` | `Boolean` |
| `smallIcon` | `smallIcon` | `byk0` |
| `subtitle` | `subtitle` | `String` |
| `title` | `title` | `String` |
| `type` | `type` | `String` |

### `ufm0`

*Source:* `defpackage/ufm0.java` - class

| Field | JSON | Type |
|---|---|---|
| `basisPoint` | `basisPoint` | `String` |
| `count` | `count` | `String` |
| `title` | `title` | `String` |
| `updateDate` | `updateDate` | `String` |

### `uh8`

*Source:* `defpackage/uh8.java` - class - body of `rc90<vh8>`

*(no fields - marker/interface type)*

### `uh92`

*Source:* `defpackage/uh92.java` - class

| Field | JSON | Type |
|---|---|---|
| `buttons` | `buttons` | `List<lf92>` |
| `textItems` | `textItems` | `List<th92>` |

### `uhj1`

*Source:* `defpackage/uhj1.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `eventForAnalytic` | `eventForAnalytic` | `String` |
| `icon` | `icon` | `String` |
| `imageUrl` | `imageUrl` | `String` |
| `title` | `title` | `String` |
| `uri` | `url` | `String` |

### `umb1`

*Source:* `defpackage/umb1.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `String` |

### `umk1`

*Source:* `defpackage/umk1.java` - class

| Field | JSON | Type |
|---|---|---|
| `obj` | `obj` | `Object` |

### `Unit`

*Source:* `kotlin/Unit.java` - class

*(no fields - marker/interface type)*

### `uqv1`

*Source:* `defpackage/uqv1.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `int` |
| `b` | `b` | `boolean` |

### `usb1`

*Source:* `defpackage/usb1.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `imageHeaderUrl` | `imageHeader` | `String` |
| `imageLogoUrl` | `imageLogo` | `String` |
| `title` | `title` | `String` |

### `utb`

*Source:* `defpackage/utb.java` - class

| Field | JSON | Type |
|---|---|---|
| `items` | `items` | `List<qtb>` |

### `uty0`

*Source:* `defpackage/uty0.java` - class

| Field | JSON | Type |
|---|---|---|
| `key` | `key` | `String` |
| `value` | `value` | `String` |

### `uv70`

*Source:* `defpackage/uv70.java` - class

| Field | JSON | Type |
|---|---|---|
| `action` | `action` | `vv70` |
| `description` | `description` | `String` |
| `iconCode` | `iconCode` | `String` |
| `properties` | `properties` | `List<lw70>` |
| `title` | `title` | `String` |

### `uvs0`

*Source:* `defpackage/uvs0.java` - class

| Field | JSON | Type |
|---|---|---|
| `errorCode` | `error_code` | `int` |
| `messageId` | `message_id` | `long` |
| `relevanceTimestamp` | `relevance_timestamp` | `long` |

### `uy2`

*Source:* `defpackage/uy2.java` - class

| Field | JSON | Type |
|---|---|---|
| `analyticsParam` | `analyticsParam` | `String` |
| `buttons` | `buttons` | `List<a>` |
| `deeplink` | `deeplink` | `String` |
| `icon` | `icon` | `String` |
| `id` | `id` | `String` |
| `text` | `text` | `String` |
| `title` | `title` | `String` |
| `voiceText` | `voiceText` | `String` |
| `voiceTitle` | `voiceTitle` | `String` |
| `analyticsParam` | `analyticsParam` | `String` |
| `deeplink` | `deeplink` | `String` |
| `text` | `text` | `String` |

### `uyf0`

*Source:* `defpackage/uyf0.java` - class

| Field | JSON | Type |
|---|---|---|
| `blocks` | `blocks` | `List<wpp1>` |
| `clientRegion` | `clientRegion` | `ijo` |
| `hasParentRegions` | `hasParentRegions` | `boolean` |
| `subtitle` | `subtitle` | `String` |
| `title` | `title` | `String` |

### `uyw1`

*Source:* `defpackage/uyw1.java` - class

| Field | JSON | Type |
|---|---|---|
| `serviceId` | `serviceId` | `String` |
| `type` | `type` | `String` |

### `uz70`

*Source:* `defpackage/uz70.java` - class

| Field | JSON | Type |
|---|---|---|
| `items` | `items` | `List<qz70>` |

### `v0d1`

*Source:* `defpackage/v0d1.java` - class

| Field | JSON | Type |
|---|---|---|
| `url` | `url` | `String` |

### `v0l0`

*Source:* `defpackage/v0l0.java` - class

| Field | JSON | Type |
|---|---|---|
| `actionText` | `actionText` | `String` |
| `iconName` | `iconName` | `String` |
| `voiceOverText` | `voiceOverText` | `String` |

### `v0y0`

*Source:* `defpackage/v0y0.java` - class - body of `rc90<a>`

| Field | JSON | Type |
|---|---|---|
| `agreementBanner` | `agreementBanner` | `d` |
| `faqScreen` | `faqScreen` | `b` |
| `gear` | `gear` | `boolean` |
| `header` | `header` | `c` |
| `recommendPlace` | `recommendPlace` | `String` |
| `sections` | `sections` | `List<e>` |
| `surveyWidget` | `surveyWidget` | `f` |
| `title` | `title` | `String` |
| `text` | `text` | `List<String>` |
| `title` | `title` | `String` |
| `widget` | `widget` | `a` |
| `subtitle` | `subtitle` | `String` |
| `text` | `text` | `String` |
| `score` | `score` | `a` |
| `tree` | `tree` | `b` |
| `webChart` | `webChart` | `C0041c` |
| `score` | `score` | `int` |
| `subtitle` | `subtitle` | `String` |
| `title` | `title` | `String` |
| `imageUrl` | `imageUrl` | `String` |
| `subtitle` | `subtitle` | `String` |
| `title` | `title` | `String` |
| `faq` | `faq` | `a` |
| `sections` | `sections` | `List<String>` |
| `subtitle` | `subtitle` | `String` |
| `title` | `title` | `String` |
| `text` | `text` | `String` |
| `title` | `title` | `String` |
| `button` | `button` | `String` |
| `deeplink` | `deeplink` | `String` |
| `text` | `text` | `String` |
| `deeplink` | `deeplink` | `String` |
| `description` | `description` | `String` |
| `iconId` | `iconId` | `String` |
| `id` | `id` | `String` |
| `isDisabled` | `isDisabled` | `Boolean` |
| `plmScore` | `plm` | `Integer` |
| `progress` | `progress` | `a` |
| `score` | `score` | `Integer` |
| `showAlert` | `showAlert` | `Boolean` |
| `subtitle` | `subtitle` | `String` |
| `title` | `title` | `String` |
| `current` | `current` | `int` |
| `iconId` | `iconId` | `String` |
| `style` | `style` | `String` |
| `total` | `total` | `int` |
| `description` | `description` | `String` |
| `style` | `style` | `String` |
| `description` | `description` | `String` |
| `segments` | `segments` | `int` |
| `style` | `style` | `String` |
| `description` | `description` | `String` |
| `iconId` | `iconId` | `String` |
| `style` | `style` | `String` |
| `description` | `description` | `String` |
| `properties` | `properties` | `a` |
| `title` | `title` | `String` |
| `type` | `type` | `String` |
| `buttonName` | `buttonName` | `String` |
| `deeplink` | `deeplink` | `String` |
| `deeplinkBeta` | `deeplinkBeta` | `String` |
| `launcherFeatureName` | `launcherFeatureName` | `String` |
| `launcherFeatureNameBeta` | `launcherFeatureNameBeta` | `String` |

### `v180`

*Source:* `defpackage/v180.java` - class

| Field | JSON | Type |
|---|---|---|
| `cardDetails` | `cardDetails` | `b` |
| `balance` | `balance` | `String` |
| `description` | `description` | `String` |
| `key` | `key` | `String` |
| `value` | `value` | `String` |
| `efsBaseCards` | `cards` | `List<j>` |
| `references` | `references` | `List<q>` |
| `code` | `code` | `String` |
| `name` | `name` | `String` |
| `amount` | `amount` | `BigDecimal` |
| `currency` | `currency` | `i` |
| `account` | `account` | `String` |
| `availableLimit` | `availableLimit` | `k` |
| `availableCashLimit` | `availableCashLimit` | `k` |
| `availableLimit` | `availableLimit` | `k` |
| `availableTotalLimit` | `availableTotalLimit` | `k` |
| `purchaseLimit` | `purchaseLimit` | `k` |
| `externalId` | `externalId` | `String` |
| `mobilePhone` | `mobilePhone` | `String` |
| `name` | `name` | `String` |
| `sberKidsCardType` | `sberKidsCardType` | `r` |
| `thirdPatyRelation` | `thirdPatyRelation` | `String` |
| `creditDebt` | `creditDebt` | `k` |
| `creditDiscount` | `creditDiscount` | `String` |
| `creditLimit` | `creditLimit` | `k` |
| `creditMinPayment` | `creditMinPayment` | `k` |
| `creditMinPaymentDate` | `creditMinPaymentDate` | `String` |
| `creditOwnSum` | `creditOwnSum` | `k` |
| `ctaAvailableTotalLimit` | `ctaAvailableTotalLimit` | `k` |
| `ctaBalance` | `ctaBalance` | `k` |
| `ctaDescription` | `ctaDescription` | `String` |
| `ctaId` | `ctaId` | `Long` |
| `ctaName` | `ctaName` | `String` |
| `ctaNumber` | `ctaNumber` | `String` |
| `ctaState` | `ctaState` | `String` |
| `hasDebt` | `hasDebt` | `Boolean` |
| `isArrested` | `isArrested` | `Boolean` |
| `proxySign` | `proxySign` | `String` |
| `teenSign` | `teenSign` | `String` |
| `additionalCardType` | `additionalCardType` | `a` |
| `arrested` | `arrested` | `Boolean` |
| `blockInfoReceived` | `blockInfoReceived` | `String` |
| `cardAccount` | `cardAccount` | `String` |
| `cardBonusSign` | `cardBonusSign` | `String` |
| `cardCode` | `cardCode` | `String` |
| `cardHolder` | `cardHolder` | `String` |
| `cardHolderIsOwner` | `cardHolderIsOwner` | `Boolean` |
| `cardLevel` | `cardLevel` | `String` |
| `cardToSharedAccount` | `cardToSharedAccount` | `Boolean` |
| `compoundWallet` | `compoundWallet` | `f` |
| `contractArrest` | `contractArrest` | `Boolean` |
| `contractClientStatus` | `contractClientStatus` | `Boolean` |
| `contractNumber` | `contractNumber` | `String` |
| `creditType` | `creditType` | `g` |
| `cta` | `cta` | `h` |
| `deliveryStatus` | `deliveryStatus` | `String` |
| `description` | `description` | `String` |
| `expireDate` | `expireDate` | `String` |
| `hasDebt` | `hasDebt` | `Boolean` |
| `hasVoluntaryLifeInsurance` | `hasVoluntaryLifeInsurance` | `Boolean` |
| `iconCode` | `iconCode` | `String` |
| `iconCodeAddSign` | `iconCodeAddSign` | `String` |
| `id` | `id` | `Long` |
| `isCTA` | `isCTA` | `Boolean` |
| `isMain` | `isMain` | `Boolean` |
| `isPriorityP2P` | `isPriorityP2P` | `Boolean` |
| `isc` | `isc` | `Boolean` |
| `issueDate` | `issueDate` | `String` |
| `issueType` | `issueType` | `l` |
| `kidsSbercardDetails` | `kidsSbercardDetails` | `m` |
| `limits` | `limits` | `n` |
| `mainCardId` | `mainCardId` | `Long` |
| `multiCurrencyAccounts` | `multiCurrencyAccounts` | `List<o>` |
| `multiCurrencyCardAvailableCurrencies` | `multiCurrencyCardAvailableCurrencies` | `String` |
| `name` | `name` | `String` |
| `newCardId` | `newCardId` | `Long` |
| `number` | `number` | `String` |
| `officeName` | `officeName` | `String` |
| `optionPermissions` | `optionPermissions` | `Map<String, Boolean>` |
| `paySystemType` | `paySystemType` | `String` |
| `personalDesignRefNum` | `personalDesignRefNum` | `String` |
| `prevCardId` | `prevCardId` | `Long` |
| `productCode` | `productCode` | `String` |
| `productionStatus` | `productionStatus` | `p` |
| `sbercardLevel` | `sbercardLevel` | `Integer` |
| `selfEmployed` | `selfEmployed` | `Boolean` |
| `startDate` | `startDate` | `String` |
| `state` | `state` | `c` |
| `statusWay4` | `statusWay4` | `String` |
| `subType` | `subType` | `d` |
| `tariffCode` | `tariffCode` | `String` |
| `tokenExists` | `tokenExists` | `Boolean` |
| `type` | `type` | `e` |
| `virtual` | `virtual` | `Boolean` |

### `v2b`

*Source:* `defpackage/v2b.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `imageDarkUrl` | `imageDark` | `String` |
| `imageLightUrl` | `imageLight` | `String` |
| `title` | `title` | `String` |

### `v2d0`

*Source:* `defpackage/v2d0.java` - class

| Field | JSON | Type |
|---|---|---|
| `body` | `body` | `t2d0` |
| `error` | `error` | `qia0` |
| `success` | `success` | `boolean` |

### `v3c1`

*Source:* `defpackage/v3c1.java` - class

| Field | JSON | Type |
|---|---|---|
| `name` | `name` | `String` |
| `requisites` | `requisites` | `List<rmq1>` |
| `service` | `service` | `zd02` |
| `subscription` | `subscription` | `mka2` |

### `v3g0`

*Source:* `defpackage/v3g0.java` - class

| Field | JSON | Type |
|---|---|---|
| `nextPayDate` | `nextPayDate` | `String` |

### `v4d0`

*Source:* `defpackage/v4d0.java` - class

| Field | JSON | Type |
|---|---|---|
| `hiddenOtherFilter` | `hiddenOtherFilter` | `boolean` |
| `otherId` | `otherId` | `String` |

### `v5d2`

*Source:* `defpackage/v5d2.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `x0g2` |
| `b` | `b` | `aqb0` |
| `c` | `c` | `boolean` |
| `l` | `l` | `String` |

### `v5r1`

*Source:* `defpackage/v5r1.java` - class

| Field | JSON | Type |
|---|---|---|
| `category` | `category` | `p5p` |
| `restrictions` | `restrictions` | `List<s5r1>` |

### `v7d`

*Source:* `defpackage/v7d.java` - class - body of `rc90<d8d>`

*(no fields - marker/interface type)*

### `v7e0`

*Source:* `defpackage/v7e0.java` - class

| Field | JSON | Type |
|---|---|---|
| `mask` | `mask` | `String` |
| `value` | `value` | `String` |

### `v8v`

*Source:* `defpackage/v8v.java` - class

| Field | JSON | Type |
|---|---|---|
| `data` | `data` | `String` |
| `expiryDate` | `expiryDate` | `String` |
| `issuerKeyId` | `issuerKeyId` | `String` |
| `label` | `label` | `String` |

### `va20`

*Source:* `defpackage/va20.java` - class

| Field | JSON | Type |
|---|---|---|
| `deposits` | `deposits` | `List<l5k1>` |

### `vad0`

*Source:* `defpackage/vad0.java` - class - body of `rc90<a>`

| Field | JSON | Type |
|---|---|---|
| `profileItems` | `profileItems` | `h` |
| `value` | `value` | `String` |
| `actions` | `actions` | `e` |
| `type` | `type` | `String` |
| `items` | `items` | `List<b>` |
| `options` | `options` | `j` |
| `actions` | `actions` | `i` |
| `code` | `code` | `String` |
| `data` | `data` | `c` |
| `isVisible` | `isVisible` | `boolean` |
| `name` | `name` | `String` |
| `type` | `type` | `l` |
| `type` | `type` | `String` |
| `isAddPaymentItemEnabled` | `addPaymentItem` | `Boolean` |
| `id` | `id` | `String` |
| `paymentByRequisites` | `paymentByRequisites` | `d` |
| `type` | `type` | `g` |
| `name` | `name` | `String` |
| `options` | `options` | `f` |
| `requisites` | `requisites` | `List<k>` |
| `isCreateAutoPayment` | `createAutoPayment` | `Boolean` |
| `isPay` | `pay` | `Boolean` |
| `isRemove` | `remove` | `Boolean` |
| `isRename` | `rename` | `Boolean` |

### `vaj`

*Source:* `defpackage/vaj.java` - class

| Field | JSON | Type |
|---|---|---|
| `style` | `style` | `String` |
| `title` | `title` | `String` |

### `vb60`

*Source:* `defpackage/vb60.java` - class

| Field | JSON | Type |
|---|---|---|
| `catalogId` | `catalogId` | `String` |
| `extension` | `extension` | `String` |
| `id` | `id` | `String` |
| `large` | `large` | `boolean` |
| `name` | `name` | `String` |
| `size` | `size` | `long` |

### `vc6`

*Source:* `defpackage/vc6.java` - class

| Field | JSON | Type |
|---|---|---|
| `dfa` | `dfa` | `p530` |
| `nft` | `nft` | `vw41` |

### `vc80`

*Source:* `defpackage/vc80.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `widgetList` | `widgetList` | `List<bd80>` |

### `vc81`

*Source:* `defpackage/vc81.java` - class

| Field | JSON | Type |
|---|---|---|
| `agreementId` | `agreementId` | `String` |
| `classCode` | `classCode` | `String` |
| `isin` | `isin` | `String` |
| `marketType` | `marketType` | `String` |

### `vch1`

*Source:* `defpackage/vch1.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `String` |
| `uri` | `uri` | `String` |

### `veg1`

*Source:* `defpackage/veg1.java` - class

| Field | JSON | Type |
|---|---|---|
| `frontCardId` | `frontCardId` | `long` |
| `requestType` | `requestType` | `dfg1` |

### `vfm0`

*Source:* `defpackage/vfm0.java` - class

| Field | JSON | Type |
|---|---|---|
| `count` | `count` | `String` |
| `hint` | `hint` | `String` |
| `name` | `name` | `String` |
| `title` | `title` | `String` |
| `updateDate` | `updateDate` | `String` |

### `vg41`

*Source:* `defpackage/vg41.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |

### `vh8`

*Source:* `defpackage/vh8.java` - class

| Field | JSON | Type |
|---|---|---|
| `fraudInfo` | `fraudInfo` | `ghe0` |

### `View`

*Source:* `com/google/android/filament/View.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `long` |
| `b` | `b` | `bnf` |
| `c` | `c` | `d9b0` |
| `d` | `d` | `xa6` |
| `e` | `e` | `vof` |
| `f` | `f` | `yuq` |
| `g` | `g` | `yuq` |

### `vjy0`

*Source:* `defpackage/vjy0.java` - class - body of `rc90<tjy0>`

*(no fields - marker/interface type)*

### `vmb1`

*Source:* `defpackage/vmb1.java` - class

| Field | JSON | Type |
|---|---|---|
| `hasChildGroups` | `hasChildGroups` | `boolean` |

### `vof`

*Source:* `defpackage/vof.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `/* synthetic */ int` |
| `b` | `b` | `boolean` |
| `c` | `c` | `Object` |
| `I` | `I` | `ll` |
| `i` | `i` | `fuc2` |
| `segmentTextColorToken` | `segmentTextColorToken` | `SegmentTextColorToken` |
| `bVar` | `bVar` | `b` |
| `I` | `I` | `ll` |
| `nlVar2` | `nlVar2` | `nl` |

### `vog1`

*Source:* `defpackage/vog1.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `dfaAllocationDate` | `dfaAllocationDate` | `h700` |
| `hardcapSum` | `hardcapSum` | `q9h` |
| `maxVolume` | `maxVolume` | `bkz0` |
| `moneyCollected` | `moneyCollected` | `dap` |
| `nameButton` | `nameButton` | `String` |
| `piecesCollected` | `piecesCollected` | `dap` |
| `softcapSum` | `softcapSum` | `q9h` |
| `subscriptionDate` | `subscriptionDate` | `h700` |

### `vom0`

*Source:* `defpackage/vom0.java` - class

| Field | JSON | Type |
|---|---|---|
| `banner` | `banner` | `lr1` |
| `collapseButton` | `collapseButton` | `u6p` |
| `errorInfo` | `errorInfo` | `hha0` |
| `objectType` | `objectType` | `String` |
| `paramsForAnalytics` | `paramsForAnalytics` | `List<zib1>` |
| `paymentList` | `paymentList` | `List<nkc1>` |
| `profileId` | `profileId` | `String` |
| `recommendedPaymentsList` | `recommendedPaymentsList` | `List<t9p1>` |
| `sectionSettings` | `sectionSettings` | `pkx1` |
| `type` | `type` | `String` |

### `vp8`

*Source:* `defpackage/vp8.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `long` |
| `b` | `b` | `int` |
| `c` | `c` | `int` |
| `d` | `d` | `long` |
| `e` | `e` | `int` |

### `vqr1`

*Source:* `defpackage/vqr1.java` - class

| Field | JSON | Type |
|---|---|---|
| `color` | `color` | `String` |
| `description` | `description` | `String` |
| `icon` | `icon` | `String` |
| `rating` | `rating` | `String` |
| `title` | `title` | `String` |

### `vt1`

*Source:* `defpackage/vt1.java` - class

| Field | JSON | Type |
|---|---|---|
| `clientDate` | `clientDate` | `String` |
| `receiveStatus` | `receiveStatus` | `String` |
| `requestText` | `requestText` | `String` |
| `sendDate` | `sendDate` | `String` |
| `taskNumber` | `taskNumber` | `String` |

### `vtb`

*Source:* `defpackage/vtb.java` - class

| Field | JSON | Type |
|---|---|---|
| `profileItems` | `profileItems` | `utb` |

### `vti`

*Source:* `defpackage/vti.java` - class

| Field | JSON | Type |
|---|---|---|
| `paymentCards` | `paymentCards` | `b` |
| `paymentCardId` | `paymentCardId` | `long` |
| `phonesInfo` | `phonesInfo` | `List<c>` |
| `paymentCardsInfo` | `paymentCardsInfo` | `List<a>` |
| `phoneNumber` | `phoneNumber` | `String` |
| `tariff` | `tarif` | `String` |

### `vtm1`

*Source:* `defpackage/vtm1.java` - class

| Field | JSON | Type |
|---|---|---|
| `amount` | `amount` | `String` |
| `currency` | `currency` | `String` |
| `main` | `main` | `boolean` |
| `withCredit` | `withCredit` | `Boolean` |

### `vu30`

*Source:* `defpackage/vu30.java` - class

| Field | JSON | Type |
|---|---|---|
| `adminCa` | `adminCa` | `List<mok>` |
| `ca` | `ca` | `List<mok>` |
| `clientCert` | `clientCert` | `rv30` |
| `crl` | `crl` | `List<v8v>` |
| `encryptionCert` | `encryptionCert` | `String` |
| `gostTLS` | `gostTLS` | `rv30` |
| `trustStore` | `trustStore` | `List<mok>` |

### `vui2`

*Source:* `defpackage/vui2.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |

### `vv70`

*Source:* `defpackage/vv70.java` - class

| Field | JSON | Type |
|---|---|---|
| `label` | `label` | `String` |
| `type` | `type` | `wv70` |
| `value` | `value` | `xv70` |

### `vw41`

*Source:* `defpackage/vw41.java` - class

| Field | JSON | Type |
|---|---|---|
| `collection` | `collection` | `yrm0` |
| `details` | `details` | `qc20` |
| `icon` | `icon` | `String` |
| `idNumber` | `idNumber` | `a3l0` |
| `illustration` | `illustration` | `String` |
| `price` | `price` | `s5j1` |
| `profile` | `profile` | `yrm0` |
| `text` | `text` | `u8l0` |
| `title` | `title` | `String` |
| `tokenType` | `tokenType` | `tde2` |
| `urlOriginal` | `urlOriginal` | `String` |
| `urlPreview` | `urlPreview` | `String` |

### `vx90`

*Source:* `defpackage/vx90.java` - class

*(no fields - marker/interface type)*

### `vyw1`

*Source:* `defpackage/vyw1.java` - class

| Field | JSON | Type |
|---|---|---|
| `element` | `element` | `syw1` |
| `elementType` | `elementType` | `String` |
| `organization` | `organization` | `tyw1` |
| `service` | `service` | `uyw1` |

### `vz02`

*Source:* `defpackage/vz02.java` - class

| Field | JSON | Type |
|---|---|---|
| `sectionsSettings` | `sectionsSettings` | `List<a>` |
| `version` | `version` | `String` |
| `isHidden` | `isHidden` | `Boolean` |
| `order` | `order` | `Integer` |
| `sectionId` | `sectionId` | `String` |

### `w180`

*Source:* `defpackage/w180.java` - class

| Field | JSON | Type |
|---|---|---|
| `ids` | `cardIds` | `List<Long>` |

### `w1d1`

*Source:* `defpackage/w1d1.java` - class

| Field | JSON | Type |
|---|---|---|
| `paymentToken` | `paymentToken` | `String` |

### `w2d0`

*Source:* `defpackage/w2d0.java` - class

| Field | JSON | Type |
|---|---|---|
| `groupCode` | `groupCode` | `String` |
| `logoUrl` | `logoUrl` | `String` |
| `name` | `name` | `String` |
| `plCodeList` | `plCodeList` | `List<String>` |
| `selfItemDto` | `selfItemDto` | `tey1` |
| `subgroups` | `subgroups` | `List<u2d0>` |

### `w2d1`

*Source:* `defpackage/w2d1.java` - class

| Field | JSON | Type |
|---|---|---|
| `eventForAnalytic` | `eventForAnalytic` | `q4d1` |
| `imageUrl` | `imageUrl` | `String` |
| `isMobile` | `isMobile` | `boolean` |
| `paymentId` | `paymentId` | `String` |
| `subtitle` | `subtitle` | `String` |
| `title` | `title` | `String` |

### `w3o`

*Source:* `defpackage/w3o.java` - class

| Field | JSON | Type |
|---|---|---|
| `avatar` | `avatar` | `String` |
| `feature` | `feature` | `String` |
| `icon` | `icon` | `String` |
| `images` | `images` | `List<jwl0>` |
| `objectId` | `id` | `String` |
| `objectSubType` | `objSubType` | `String` |
| `objectSubTypeDescription` | `objectSubTypeDescription` | `String` |
| `objectType` | `objectType` | `h7o` |
| `order` | `order` | `Integer` |
| `previewImages` | `previewImages` | `List<jwl0>` |
| `realEstateParams` | `addParamsRealEstate` | `nto1` |
| `subtitle` | `subtitle` | `String` |
| `subtitleContentDescription` | `subtitleTalkBackDescription` | `String` |
| `title` | `title` | `String` |
| `uniqueAvatar` | `uniqueAvatar` | `String` |
| `vehicleParams` | `addParamsVehicle` | `fui2` |

### `w4f`

*Source:* `defpackage/w4f.java` - class

| Field | JSON | Type |
|---|---|---|
| `buttonDeeplink` | `buttonDeeplink` | `String` |
| `buttonName` | `buttonName` | `String` |

### `w590`

*Source:* `defpackage/w590.java` - class

| Field | JSON | Type |
|---|---|---|
| `buttons` | `buttons` | `uz70` |
| `description` | `description` | `yz70` |
| `id` | `id` | `String` |
| `informStatus` | `informStatus` | `x590` |
| `properties` | `properties` | `g080` |
| `title` | `title` | `String` |

### `w7e0`

*Source:* `defpackage/w7e0.java` - class

| Field | JSON | Type |
|---|---|---|
| `value` | `value` | `String` |

### `w9e`

*Source:* `defpackage/w9e.java` - class

| Field | JSON | Type |
|---|---|---|
| `listBrands` | `info` | `List<String>` |

### `wad`

*Source:* `defpackage/wad.java` - class

| Field | JSON | Type |
|---|---|---|
| `fraudInfo` | `fraudInfo` | `hhe0` |
| `status` | `status` | `hi92` |

### `wbj`

*Source:* `defpackage/wbj.java` - class

| Field | JSON | Type |
|---|---|---|
| `buttonLink` | `link` | `saj` |
| `buttonText` | `title` | `String` |

### `wc6`

*Source:* `defpackage/wc6.java` - class

| Field | JSON | Type |
|---|---|---|
| `dfa` | `dfa` | `nc6` |
| `nft` | `nft` | `vw41` |

### `wc81`

*Source:* `defpackage/wc81.java` - class - body of `rc90<xc81>`

*(no fields - marker/interface type)*

### `weg1`

*Source:* `defpackage/weg1.java` - class - body of `rc90<reg1>`

*(no fields - marker/interface type)*

### `weh1`

*Source:* `defpackage/weh1.java` - class - body of `rc90<pdh1>`

*(no fields - marker/interface type)*

### `wf92`

*Source:* `defpackage/wf92.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `key` | `key` | `String` |
| `value` | `value` | `uh92` |

### `wfa0`

*Source:* `defpackage/wfa0.java` - class

| Field | JSON | Type |
|---|---|---|
| `button` | `button` | `String` |
| `code` | `code` | `String` |
| `description` | `description` | `String` |
| `title` | `title` | `String` |
| `url` | `url` | `String` |
| `uuid` | `uuid` | `String` |

### `wg41`

*Source:* `defpackage/wg41.java` - class - body of `rc90<xg41>`

*(no fields - marker/interface type)*

### `wje0`

*Source:* `defpackage/wje0.java` - class

| Field | JSON | Type |
|---|---|---|
| `sections` | `sections` | `List<y8x1>` |

### `wmb1`

*Source:* `defpackage/wmb1.java` - class

| Field | JSON | Type |
|---|---|---|
| `actionType` | `actionType` | `String` |
| `custom` | `custom` | `xmb1` |
| `paymentInfo` | `paymentInfo` | `zmb1` |
| `service` | `service` | `anb1` |

### `wo00`

*Source:* `defpackage/wo00.java` - class

| Field | JSON | Type |
|---|---|---|
| `billUid` | `billUid` | `String` |
| `debtInfoRaw` | `debtInfoRaw` | `po00` |

### `wo90`

*Source:* `defpackage/wo90.java` - class - body of `rc90<a>`

| Field | JSON | Type |
|---|---|---|
| `confirmedEmails` | `confirmedEmails` | `List<String>` |

### `wpp1`

*Source:* `defpackage/wpp1.java` - class

| Field | JSON | Type |
|---|---|---|
| `blockTitle` | `blockTitle` | `String` |
| `regionList` | `regionList` | `List<iqp1>` |

### `wq9`

*Source:* `defpackage/wq9.java` - class

| Field | JSON | Type |
|---|---|---|
| `button` | `button` | `rd6` |
| `description` | `description` | `String` |
| `title` | `title` | `String` |

### `wt`

*Source:* `defpackage/wt.java` - class

*(no fields - marker/interface type)*

### `wtb`

*Source:* `defpackage/wtb.java` - class - body of `rc90<vtb>`

*(no fields - marker/interface type)*

### `wti`

*Source:* `defpackage/wti.java` - class - body of `rc90<a>`

| Field | JSON | Type |
|---|---|---|
| `status` | `status` | `b` |
| `code` | `code` | `int` |
| `errors` | `errors` | `List<c>` |
| `description` | `description` | `String` |

### `wtm1`

*Source:* `defpackage/wtm1.java` - class

| Field | JSON | Type |
|---|---|---|
| `currency` | `currency` | `String` |
| `main` | `main` | `Boolean` |
| `method` | `method` | `String` |
| `period` | `period` | `String` |
| `profit` | `profit` | `String` |
| `profitability` | `profitability` | `String` |

### `wu8`

*Source:* `defpackage/wu8.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `type` | `type` | `it8` |

### `wub`

*Source:* `defpackage/wub.java` - class

| Field | JSON | Type |
|---|---|---|
| `full` | `full` | `wje0` |
| `top` | `top` | `rle2` |

### `wv10`

*Source:* `defpackage/wv10.java` - class - body of `rc90<axc>`

*(no fields - marker/interface type)*

### `wv70`

*Source:* `defpackage/wv70.java` - class

*(no fields - marker/interface type)*

### `wvc2`

*Source:* `defpackage/wvc2.java` - class

| Field | JSON | Type |
|---|---|---|
| `buttonText` | `buttonText` | `String` |

### `wvs0`

*Source:* `defpackage/wvs0.java` - class

| Field | JSON | Type |
|---|---|---|
| `messages` | `messages` | `List<rvs0>` |
| `messagesWithoutReaction` | `messages_without_reaction` | `List<uvs0>` |

### `wwa0`

*Source:* `defpackage/wwa0.java` - class

| Field | JSON | Type |
|---|---|---|
| `events` | `events` | `List<xua0>` |

### `wyo0`

*Source:* `defpackage/wyo0.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `String` |
| `wyo0Var` | `wyo0Var` | `wyo0` |

### `x0g2`

*Source:* `defpackage/x0g2.java` - class

*(no fields - marker/interface type)*

### `x180`

*Source:* `defpackage/x180.java` - class - body of `rc90<v180>`

*(no fields - marker/interface type)*

### `x2f`

*Source:* `defpackage/x2f.java` - class

| Field | JSON | Type |
|---|---|---|
| `action` | `action` | `l0f` |
| `text` | `text` | `String` |

### `x380`

*Source:* `defpackage/x380.java` - class

| Field | JSON | Type |
|---|---|---|
| `groupCode` | `groupCode` | `String` |
| `orgId` | `orgId` | `String` |

### `x3q`

*Source:* `defpackage/x3q.java` - class

| Field | JSON | Type |
|---|---|---|
| `approvalLink` | `approvalLink` | `String` |
| `approvalSigned` | `approvalSigned` | `boolean` |
| `blockType` | `blockType` | `a` |

### `x41`

*Source:* `defpackage/x41.java` - class

| Field | JSON | Type |
|---|---|---|
| `createAutoPayment` | `createAutoPayment` | `Boolean` |
| `pay` | `pay` | `Boolean` |
| `removeBill` | `removeBill` | `Boolean` |
| `removeBillPermanent` | `removeBillPermanent` | `Boolean` |
| `removeItem` | `removeItem` | `Boolean` |
| `subscribe` | `subscribe` | `Boolean` |

### `x590`

*Source:* `defpackage/x590.java` - class

| Field | JSON | Type |
|---|---|---|
| `properties` | `properties` | `sl80` |
| `title` | `title` | `String` |
| `value` | `value` | `String` |

### `x68`

*Source:* `defpackage/x68.java` - class

| Field | JSON | Type |
|---|---|---|
| `amount` | `amount` | `BigDecimal` |
| `currency` | `currency` | `String` |
| `code` | `code` | `String` |
| `obj` | `obj` | `Object` |
| `code` | `code` | `String` |
| `obj` | `obj` | `Object` |
| `check` | `check` | `a` |
| `id` | `id` | `String` |
| `name` | `name` | `String` |
| `status` | `status` | `h` |
| `payments` | `payments` | `List<a>` |
| `status` | `status` | `h` |
| `sum` | `sum` | `i` |
| `executionPeriod` | `executionPeriod` | `c` |
| `nextPayDate` | `nextPayDate` | `String` |
| `paymentInfo` | `paymentInfo` | `C0013b` |
| `code` | `code` | `d` |
| `description` | `description` | `String` |
| `id` | `id` | `String` |
| `name` | `name` | `String` |
| `periodic` | `periodic` | `a` |
| `status` | `status` | `h` |
| `executionPeriod` | `executionPeriod` | `c` |
| `nextPayDate` | `nextPayDate` | `String` |
| `sum` | `sum` | `i` |
| `code` | `code` | `a` |
| `description` | `description` | `String` |
| `id` | `id` | `String` |
| `invoice` | `invoice` | `a` |
| `name` | `name` | `String` |
| `status` | `status` | `h` |
| `maxPaySum` | `maxPaySum` | `i` |
| `id` | `id` | `String` |
| `limit` | `limit` | `a` |
| `name` | `name` | `String` |
| `status` | `status` | `h` |
| `sum` | `sum` | `i` |
| `thresholdSum` | `thresholdSum` | `i` |

### `x6w1`

*Source:* `defpackage/x6w1.java` - class - body of `rc90<b>`

| Field | JSON | Type |
|---|---|---|
| `buttonText` | `buttonText` | `String` |
| `deeplink` | `deeplink` | `String` |
| `text` | `text` | `String` |
| `agreementBanner` | `agreementBanner` | `a` |
| `products` | `products` | `e` |
| `resetAlert` | `resetAlert` | `f` |
| `widget` | `widget` | `g` |
| `defaultEnabled` | `defaultEnabled` | `boolean` |
| `id` | `id` | `String` |
| `items` | `items` | `List<d>` |
| `title` | `title` | `String` |
| `amount` | `amount` | `String` |
| `currency` | `currency` | `String` |
| `enabled` | `enabled` | `boolean` |
| `iconId` | `iconId` | `String` |
| `id` | `id` | `String` |
| `name` | `name` | `String` |
| `bannerText` | `bannerText` | `String` |
| `groups` | `groups` | `List<c>` |
| `title` | `title` | `String` |
| `description` | `description` | `String` |
| `title` | `title` | `String` |
| `defaultMonth` | `defaultMonth` | `int` |
| `description` | `description` | `String` |
| `max` | `max` | `int` |
| `min` | `min` | `int` |
| `monthlySpending` | `monthlySpending` | `BigDecimal` |
| `reserveSumTitle` | `reserveSumTitle` | `String` |
| `selectedMonths` | `selectedMonths` | `int` |
| `title` | `title` | `String` |

### `x7d0`

*Source:* `defpackage/x7d0.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `title` | `title` | `String` |

### `x7w1`

*Source:* `defpackage/x7w1.java` - class - body of `rc90<a>`

| Field | JSON | Type |
|---|---|---|
| `expenses` | `expenses` | `d` |
| `savings` | `savings` | `e` |
| `deeplink` | `deeplink` | `String` |
| `text` | `text` | `String` |
| `cards` | `cards` | `List<b1w1.o>` |
| `description` | `description` | `String` |
| `howTo` | `howTo` | `List<b1w1.l>` |
| `subtitle` | `subtitle` | `String` |
| `title` | `title` | `String` |
| `bottomButton` | `bottomButton` | `b` |
| `bottomSheet` | `bottomSheet` | `c` |
| `modules` | `modules` | `List<tzv1>` |
| `title` | `title` | `String` |
| `topBar` | `topBar` | `f` |
| `footer` | `footer` | `a` |
| `header` | `header` | `b` |
| `modules` | `modules` | `List<tzv1>` |
| `widgets` | `widgets` | `List<b1w1>` |
| `gear` | `gear` | `a` |
| `title` | `title` | `String` |
| `widgets` | `widgets` | `List<b1w1>` |
| `localScreen` | `localScreen` | `String` |
| `leftDescription` | `leftDescription` | `String` |
| `maxPercent` | `maxPercent` | `int` |
| `percent` | `percent` | `Integer` |
| `rightDescription` | `rightDescription` | `String` |
| `style` | `style` | `String` |
| `title` | `title` | `String` |
| `value` | `value` | `String` |

### `x8p1`

*Source:* `defpackage/x8p1.java` - class

| Field | JSON | Type |
|---|---|---|
| `paramsForAnalytics` | `paramsForAnalytics` | `List<bmb1>` |
| `recommendedPaymentList` | `recommendedPaymentList` | `List<u9p1>` |
| `title` | `title` | `String` |

### `x9e`

*Source:* `defpackage/x9e.java` - class - body of `rc90<w9e>`

*(no fields - marker/interface type)*

### `xa6`

*Source:* `defpackage/xa6.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `/* synthetic */ int` |
| `b` | `b` | `int` |
| `L166` | `L166` | `case 48: goto` |
| `L166` | `L166` | `case 49: goto` |
| `L166` | `L166` | `case 50: goto` |
| `L166` | `L166` | `case 51: goto` |
| `L166` | `L166` | `case 52: goto` |
| `L166` | `L166` | `case 53: goto` |
| `L166` | `L166` | `case 54: goto` |
| `L166` | `L166` | `case 55: goto` |
| `L166` | `L166` | `case 56: goto` |
| `L166` | `L166` | `case 57: goto` |
| `L165` | `L165` | `default: goto` |
| `L64` | `L64` | `case 48: goto` |
| `L64` | `L64` | `case 49: goto` |
| `L64` | `L64` | `case 50: goto` |
| `L64` | `L64` | `case 51: goto` |
| `L64` | `L64` | `case 52: goto` |
| `L64` | `L64` | `case 53: goto` |
| `L64` | `L64` | `case 54: goto` |
| `L64` | `L64` | `case 55: goto` |
| `L64` | `L64` | `case 56: goto` |
| `L64` | `L64` | `case 57: goto` |
| `L63` | `L63` | `default: goto` |
| `i2` | `i2` | `int` |
| `dArr` | `dArr` | `double[]` |
| `d2` | `d2` | `double` |

### `xad`

*Source:* `defpackage/xad.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |

### `xaj`

*Source:* `defpackage/xaj.java` - class

| Field | JSON | Type |
|---|---|---|
| `dataLoad` | `dataLoad` | `vaj` |
| `forts` | `forts` | `qbj` |
| `groups` | `groups` | `List<yaj>` |
| `title` | `title` | `String` |

### `xc6`

*Source:* `defpackage/xc6.java` - class - body of `rc90<uc6>`

*(no fields - marker/interface type)*

### `xc81`

*Source:* `defpackage/xc81.java` - class

| Field | JSON | Type |
|---|---|---|
| `actions` | `action` | `a` |
| `coupons` | `coupons` | `b` |
| `details` | `details` | `c` |
| `navTitle` | `navTitle` | `String` |
| `summary` | `summary` | `d` |
| `buy` | `buy` | `C0009a` |
| `available` | `available` | `boolean` |
| `deeplink` | `deeplink` | `String` |
| `title` | `title` | `String` |
| `accruedInt` | `accruedInt` | `a` |
| `couponDescription` | `couponDescription` | `C0010b` |
| `couponNext` | `couponNext` | `c` |
| `couponPaymentProgress` | `couponPaymentProgress` | `d` |
| `couponPerYear` | `couponPerYear` | `e` |
| `couponRate` | `couponRate` | `f` |
| `couponType` | `couponType` | `g` |
| `couponValue` | `couponValue` | `h` |
| `accruedIntValueCur` | `accruedIntValueCur` | `String` |
| `hint` | `hint` | `String` |
| `title` | `title` | `String` |
| `value` | `value` | `double` |
| `hint` | `hint` | `String` |
| `linkText` | `linkText` | `String` |
| `title` | `title` | `String` |
| `title` | `title` | `String` |
| `value` | `value` | `String` |
| `alreadyPaid` | `alreadyPaid` | `int` |
| `toBePaid` | `toBePaid` | `int` |
| `title` | `title` | `String` |
| `value` | `value` | `int` |
| `format` | `format` | `String` |
| `hint` | `hint` | `String` |
| `title` | `title` | `String` |
| `value` | `value` | `double` |
| `hint` | `hint` | `String` |
| `title` | `title` | `String` |
| `value` | `value` | `String` |
| `currency` | `currency` | `String` |
| `title` | `title` | `String` |
| `value` | `value` | `double` |
| `counterparty` | `counterparty` | `a` |
| `expirationDate` | `expirationDate` | `b` |
| `faceValue` | `faceValue` | `C0011c` |
| `isin` | `isin` | `d` |
| `issuer` | `issuer` | `e` |
| `market` | `market` | `f` |
| `marketWorkingTime` | `marketWorkingTime` | `g` |
| `placementDate` | `placementDate` | `h` |
| `title` | `title` | `String` |
| `value` | `value` | `String` |
| `title` | `title` | `String` |
| `value` | `value` | `String` |
| `currency` | `currency` | `String` |
| `hint` | `hint` | `String` |
| `title` | `title` | `String` |
| `value` | `value` | `double` |
| `title` | `title` | `String` |
| `value` | `value` | `String` |
| `description` | `description` | `String` |
| `title` | `title` | `String` |
| `title` | `title` | `String` |
| `value` | `value` | `String` |
| `title` | `title` | `String` |
| `value` | `value` | `String` |
| `title` | `title` | `String` |
| `value` | `value` | `String` |
| `bannerInfo` | `bannerInfo` | `a` |
| `buyPrice` | `buyPrice` | `b` |
| `couponPerYear` | `couponPerYear` | `c` |
| `couponValue` | `couponValue` | `C0012d` |
| `coupons` | `coupons` | `e` |
| `expirationDate` | `expirationDate` | `f` |
| `faceValue` | `faceValue` | `g` |
| `fxRate` | `fxRate` | `h` |
| `instrument` | `instrument` | `i` |
| `needHelp` | `needHelp` | `j` |
| `paymentCurrency` | `paymentCurrency` | `k` |
| `riskLevel` | `riskLevel` | `l` |
| `currency` | `currency` | `String` |
| `hint` | `hint` | `String` |
| `title` | `title` | `String` |
| `value` | `value` | `double` |
| `title` | `title` | `String` |
| `value` | `value` | `int` |
| `currency` | `currency` | `String` |
| `title` | `title` | `String` |
| `value` | `value` | `double` |
| `title` | `title` | `String` |
| `value` | `value` | `String` |
| `title` | `title` | `String` |
| `value` | `value` | `String` |
| `currency` | `currency` | `String` |
| `hint` | `hint` | `String` |
| `title` | `title` | `String` |
| `value` | `value` | `double` |
| `currencyA` | `currencyA` | `String` |
| `currencyB` | `currencyB` | `String` |
| `rateA` | `rateA` | `double` |
| `rateB` | `rateB` | `double` |
| `title` | `title` | `String` |
| `faq` | `faq` | `a` |
| `title` | `title` | `String` |
| `icon` | `icon` | `String` |
| `linkText` | `linkText` | `String` |
| `title` | `title` | `String` |
| `value` | `value` | `String` |
| `hint` | `hint` | `String` |
| `style` | `style` | `String` |
| `title` | `title` | `String` |
| `value` | `value` | `String` |

### `xeo`

*Source:* `defpackage/xeo.java` - class

| Field | JSON | Type |
|---|---|---|
| `entryPoint` | `entryPoint` | `String` |
| `objectId` | `id` | `String` |
| `objectType` | `objectType` | `String` |

### `xg22`

*Source:* `defpackage/xg22.java` - class - body of `rc90<a>`

| Field | JSON | Type |
|---|---|---|
| `isEnabled` | `enabled` | `boolean` |

### `xg41`

*Source:* `defpackage/xg41.java` - class

| Field | JSON | Type |
|---|---|---|
| `endDate` | `endDate` | `String` |
| `percentsNextDate` | `percentsNextDate` | `String` |
| `visualObjects` | `visualObjects` | `List<cd0>` |

### `xjh2`

*Source:* `defpackage/xjh2.java` - class

| Field | JSON | Type |
|---|---|---|
| `operationType` | `operationType` | `String` |
| `options` | `options` | `nk91` |

### `xjy0`

*Source:* `defpackage/xjy0.java` - class

| Field | JSON | Type |
|---|---|---|
| `activityDescription` | `activityDescription` | `String` |
| `activityTime` | `activityTime` | `String` |
| `activityType` | `activityType` | `String` |
| `id` | `id` | `String` |

### `xkc1`

*Source:* `defpackage/xkc1.java` - class

| Field | JSON | Type |
|---|---|---|
| `buttons` | `buttons` | `List<w4f>` |
| `errorName` | `errorName` | `String` |
| `image` | `image` | `String` |
| `text` | `text` | `String` |
| `title` | `title` | `String` |

### `xks1`

*Source:* `defpackage/xks1.java` - class

| Field | JSON | Type |
|---|---|---|
| `onboarding` | `onboarding` | `sks1` |

### `xkx1`

*Source:* `defpackage/xkx1.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `modifications` | `modifications` | `List<ch11>` |
| `profiles` | `profiles` | `List<String>` |
| `sections` | `sections` | `List<hna2>` |
| `type` | `type` | `String` |

### `xlm1`

*Source:* `defpackage/xlm1.java` - class - body of `rc90<a>`

| Field | JSON | Type |
|---|---|---|
| `aiWidgetData` | `aiWidgetData` | `List<uy2>` |
| `assetClasses` | `assetClasses` | `List<cum1>` |
| `defaultMarketplaceCodes` | `defaultMarketplaceCodes` | `List<cum1.a>` |
| `frontOptions` | `frontOptions` | `ajm1` |
| `infoMessages` | `infoMessages` | `List<sxm1>` |
| `marketplaces` | `marketplaces` | `List<fum1>` |
| `paginationSettingsPerService` | `paginationSettingsPerService` | `List<oqm1>` |
| `productTypes` | `productTypes` | `List<cum1>` |
| `profitabilityTypeSetting` | `profitabilityTypeSetting` | `qsm1` |
| `showMoreListLimiterByBalanceInPercent` | `showMoreListLimiterByBalanceInPercent` | `Float` |
| `showMoreListLimiterByBalanceInRub` | `showMoreListLimiterByBalanceInRub` | `Double` |
| `timeoutInformation` | `timeoutInformation` | `List<kum1>` |

### `xmb1`

*Source:* `defpackage/xmb1.java` - class

| Field | JSON | Type |
|---|---|---|
| `customType` | `customType` | `String` |

### `xq91`

*Source:* `defpackage/xq91.java` - class

| Field | JSON | Type |
|---|---|---|
| `category` | `category` | `s2d0` |
| `clientRegion` | `clientRegion` | `e3d0` |
| `pagination` | `pagination` | `sp91` |
| `services` | `services` | `List<zq91>` |
| `title` | `title` | `String` |

### `xrc`

*Source:* `defpackage/xrc.java` - class

| Field | JSON | Type |
|---|---|---|
| `data` | `data` | `b100` |
| `fields` | `fields` | `List<ufc0>` |
| `id` | `id` | `String` |
| `type` | `type` | `String` |

### `xsh`

*Source:* `defpackage/xsh.java` - class

| Field | JSON | Type |
|---|---|---|
| `mDocument` | `mDocument` | `CarLoanNewCalcDocument` |
| `mNewStatusScreenEnabled` | `mNewStatusScreenEnabled` | `Boolean` |
| `mShortDetailsEnabled` | `mShortDetailsEnabled` | `Boolean` |

### `xt`

*Source:* `defpackage/xt.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `String` |
| `b` | `b` | `int` |
| `c` | `c` | `wt` |

### `xtb`

*Source:* `defpackage/xtb.java` - class

| Field | JSON | Type |
|---|---|---|
| `billInfo` | `billInfo` | `csb` |
| `service` | `service` | `ytb` |

### `xtm1`

*Source:* `defpackage/xtm1.java` - class

| Field | JSON | Type |
|---|---|---|
| `aiWidgetTemplateId` | `aiWidgetTemplateId` | `String` |
| `headers` | `headers` | `a` |
| `noBenchmarkBanner` | `noBenchmarkBanner` | `b` |
| `sections` | `sections` | `List<c>` |
| `benchmarkContent` | `benchmarkContent` | `List<a>` |
| `sectionHeader` | `sectionHeader` | `String` |
| `banner` | `banner` | `C0044a` |
| `cellContent` | `cellContent` | `ytm1` |
| `code` | `code` | `String` |
| `color` | `color` | `String` |
| `iconDS` | `iconDS` | `String` |
| `tapAction` | `tapAction` | `String` |
| `deeplink` | `deeplink` | `String` |
| `linkText` | `linkText` | `String` |
| `title` | `title` | `String` |
| `header` | `header` | `String` |
| `text` | `text` | `String` |
| `moduleHeader` | `moduleHeader` | `String` |
| `screenHeader` | `screenHeader` | `String` |
| `screenSubheader` | `screenSubheader` | `String` |
| `screenTopHeader` | `screenTopHeader` | `String` |
| `screenTopSubheader` | `screenTopSubheader` | `String` |

### `xtq1`

*Source:* `defpackage/xtq1.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `String` |
| `b` | `b` | `String` |
| `c` | `c` | `String` |
| `d` | `d` | `BigDecimal` |

### `xtt`

*Source:* `defpackage/xtt.java` - class

| Field | JSON | Type |
|---|---|---|
| `calendar` | `calendar` | `k8g` |
| `icon` | `icon` | `String` |
| `index` | `index` | `ufm0` |
| `indexName` | `indexName` | `dgm0` |
| `paymentCount` | `paymentCount` | `qec1` |
| `paymentPeriod` | `paymentPeriod` | `crc1` |
| `percent` | `percent` | `l5e1` |
| `templateId` | `templateId` | `String` |
| `type` | `type` | `dzf2` |

### `xua0`

*Source:* `defpackage/xua0.java` - class

| Field | JSON | Type |
|---|---|---|
| `data` | `data` | `ao01` |
| `sequenceId` | `sequence_id` | `long` |
| `type` | `type` | `String` |
| `uuid` | `uuid` | `String` |

### `xui2`

*Source:* `defpackage/xui2.java` - class

| Field | JSON | Type |
|---|---|---|
| `header` | `header` | `ibi0` |
| `metrics` | `metrics` | `List<y211>` |
| `navBar` | `navBar` | `i141` |
| `objectId` | `objectId` | `String` |
| `profileId` | `profileId` | `String` |
| `settings` | `settings` | `z712` |
| `tabs` | `tabs` | `List<ixi2>` |

### `xv70`

*Source:* `defpackage/xv70.java` - class

*(no fields - marker/interface type)*

### `xwp`

*Source:* `defpackage/xwp.java` - class

| Field | JSON | Type |
|---|---|---|
| `taskId` | `taskId` | `String` |

### `xyo0`

*Source:* `defpackage/xyo0.java` - class

*(no fields - marker/interface type)*

### `xz72`

*Source:* `defpackage/xz72.java` - class

| Field | JSON | Type |
|---|---|---|
| `answerType` | `answerType` | `an4` |
| `brief` | `brief` | `String` |
| `documents` | `documents` | `List<vb60>` |
| `largeResponse` | `largeResponse` | `Boolean` |
| `sendDate` | `sendDate` | `String` |

### `y211`

*Source:* `defpackage/y211.java` - class

| Field | JSON | Type |
|---|---|---|
| `additionalParameters` | `additionalParameters` | `List<uty0>` |
| `eventName` | `eventName` | `String` |
| `eventType` | `eventType` | `String` |

### `y590`

*Source:* `defpackage/y590.java` - class

| Field | JSON | Type |
|---|---|---|
| `cardId` | `card` | `String` |
| `ctAccountId` | `CTA` | `String` |
| `sberKidsCardId` | `sberkids` | `String` |

### `y5j1`

*Source:* `defpackage/y5j1.java` - class

| Field | JSON | Type |
|---|---|---|
| `currency` | `currency` | `String` |
| `currencySymbol` | `currencySymbol` | `String` |
| `dataSourceHint` | `dataSourceHint` | `String` |
| `instrumentType` | `instrType` | `String` |
| `prices` | `prices` | `List<fkn0>` |

### `y751`

*Source:* `defpackage/y751.java` - class

| Field | JSON | Type |
|---|---|---|
| `b` | `b` | `Object` |
| `c` | `c` | `Object` |
| `d` | `d` | `Object` |

### `y7b0`

*Source:* `defpackage/y7b0.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `description` | `description` | `String` |

### `y8k1`

*Source:* `defpackage/y8k1.java` - class

| Field | JSON | Type |
|---|---|---|
| `cardRequest` | `cardRequest` | `ywi` |
| `clientPreferencesRequest` | `clientPreferencesRequest` | `cjo` |
| `clientRequest` | `clientRequest` | `jjo` |
| `depositRequest` | `depositRequest` | `va20` |
| `profileRequest` | `profileRequest` | `knk1` |
| `transactionWalletRequest` | `tcAccountRequest` | `pye2` |

### `y8p1`

*Source:* `defpackage/y8p1.java` - class

| Field | JSON | Type |
|---|---|---|
| `body` | `body` | `x8p1` |
| `error` | `error` | `qia0` |
| `success` | `success` | `boolean` |

### `y8q1`

*Source:* `defpackage/y8q1.java` - class

| Field | JSON | Type |
|---|---|---|
| `aboutPeriod` | `aboutPeriod` | `bg` |
| `periodExecution` | `periodExecution` | `String` |
| `title` | `title` | `String` |

### `y8x1`

*Source:* `defpackage/y8x1.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `extraItems` | `extraItems` | `List<qtb0>` |
| `id` | `id` | `String` |
| `items` | `items` | `List<mvo0>` |
| `name` | `name` | `String` |
| `objectId` | `objectId` | `String` |
| `type` | `type` | `String` |

### `ya81`

*Source:* `defpackage/ya81.java` - class - body of `rc90<za81>`

*(no fields - marker/interface type)*

### `yaj`

*Source:* `defpackage/yaj.java` - class

| Field | JSON | Type |
|---|---|---|
| `items` | `items` | `List<zaj>` |
| `title` | `title` | `String` |

### `ybj`

*Source:* `defpackage/ybj.java` - class

| Field | JSON | Type |
|---|---|---|
| `action` | `action` | `wbj` |
| `productId` | `productId` | `long` |

### `yd02`

*Source:* `defpackage/yd02.java` - class

| Field | JSON | Type |
|---|---|---|
| `paymentRequisites` | `paymentRequisites` | `jwc1` |
| `providerName` | `providerName` | `String` |
| `serviceId` | `serviceId` | `String` |
| `serviceName` | `serviceName` | `String` |

### `yd60`

*Source:* `defpackage/yd60.java` - class

| Field | JSON | Type |
|---|---|---|
| `additionalAttrs` | `additionalAttrs` | `Map<String, String>` |
| `documentId` | `documentId` | `String` |
| `flow` | `flow` | `String` |
| `srcDocumentId` | `srcDocumentId` | `String` |
| `srcTemplateId` | `srcTemplateId` | `String` |
| `state` | `state` | `String` |
| `templateId` | `templateId` | `String` |
| `_additionalAttrs` | `_additionalAttrs` | `Map<String, String>` |
| `_documentId` | `_documentId` | `String` |
| `_flow` | `_flow` | `String` |
| `_srcDocumentId` | `_srcDocumentId` | `String` |
| `_srcTemplateId` | `_srcTemplateId` | `String` |
| `_state` | `_state` | `String` |
| `_templateId` | `_templateId` | `String` |

### `ye90`

*Source:* `defpackage/ye90.java` - class - body of `rc90<re90>`

*(no fields - marker/interface type)*

### `yeo`

*Source:* `defpackage/yeo.java` - class - body of `rc90<h9o>`

*(no fields - marker/interface type)*

### `yfh1`

*Source:* `defpackage/yfh1.java` - class

| Field | JSON | Type |
|---|---|---|
| `currency` | `currency` | `String` |
| `description` | `description` | `String` |
| `style` | `style` | `String` |
| `title` | `title` | `String` |
| `value` | `value` | `BigDecimal` |

### `yg30`

*Source:* `defpackage/yg30.java` - class

| Field | JSON | Type |
|---|---|---|
| `aboutAsset` | `aboutAsset` | `sf` |
| `colorHint` | `colorHint` | `String` |
| `dateTransaction` | `transactionDate` | `String` |
| `estimation` | `estimation` | `aqa0` |
| `hint` | `hint` | `String` |
| `id` | `id` | `String` |
| `intoAsset` | `intoAsset` | `Boolean` |
| `issueQuantity` | `issueQuantity` | `String` |
| `organizationName` | `organizationName` | `String` |
| `repaymentPeriod` | `repaymentPeriod` | `String` |
| `templateId` | `templateId` | `String` |

### `ykt1`

*Source:* `defpackage/ykt1.java` - class - body of `rc90<qkt1>`

*(no fields - marker/interface type)*

### `ymb1`

*Source:* `defpackage/ymb1.java` - class

| Field | JSON | Type |
|---|---|---|
| `logoUrl` | `logoUrl` | `String` |
| `name` | `name` | `String` |
| `shortcutAction` | `shortcutAction` | `wmb1` |

### `ymh2`

*Source:* `defpackage/ymh2.java` - class

| Field | JSON | Type |
|---|---|---|
| `deviceId` | `deviceId` | `String` |
| `guid` | `hmguid` | `String` |
| `isActive` | `active` | `boolean` |
| `needNewJWE` | `needNewJWE` | `Integer` |
| `securityToken` | `securityToken` | `String` |

### `yok1`

*Source:* `defpackage/yok1.java` - class

| Field | JSON | Type |
|---|---|---|
| `autoConnect` | `autoConnect` | `Boolean` |
| `depositHideBalance` | `depositHideBalance` | `Boolean` |
| `depositMaxBalanceNotification` | `depositMaxBalanceNotification` | `Long` |
| `depositMaxSumNotification` | `depositMaxSumNotification` | `Long` |
| `exceptionsTypeOfNotifications` | `exceptionsTypeOfNotifications` | `List<Integer>` |
| `friendlyTextType` | `friendlyTextType` | `Integer` |
| `hideBalanceWallet` | `hideBalanceWallet` | `Boolean` |
| `minSumIncomeNotification` | `minSumIncomeNotification` | `Integer` |
| `minSumNotification` | `minSumNotification` | `Integer` |
| `notificationChannel` | `notificationChannel` | `String` |
| `payBySberSpasibo` | `payBySberSpasibo` | `Boolean` |

### `yq91`

*Source:* `defpackage/yq91.java` - class

| Field | JSON | Type |
|---|---|---|
| `body` | `body` | `xq91` |
| `error` | `error` | `qia0` |
| `success` | `success` | `boolean` |

### `yrm0`

*Source:* `defpackage/yrm0.java` - class

| Field | JSON | Type |
|---|---|---|
| `name` | `name` | `String` |
| `title` | `title` | `String` |

### `ys52`

*Source:* `defpackage/ys52.java` - class

| Field | JSON | Type |
|---|---|---|
| `messageReactions` | `message_reactions` | `List<te01>` |
| `messagesWithoutReactions` | `messages_without_reactions` | `List<zg01>` |

### `ysb1`

*Source:* `defpackage/ysb1.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `values` | `values` | `List<usb1>` |

### `ytb`

*Source:* `defpackage/ytb.java` - class

| Field | JSON | Type |
|---|---|---|
| `image` | `image` | `asb` |

### `ytm1`

*Source:* `defpackage/ytm1.java` - class

| Field | JSON | Type |
|---|---|---|
| `bottom` | `bottom` | `String` |
| `bottomColor` | `bottomColor` | `String` |
| `contentDescription` | `contentDescription` | `String` |
| `id` | `id` | `String` |
| `leftBottom` | `leftBottom` | `String` |
| `leftBottomCur` | `leftBottomCur` | `String` |
| `leftTop` | `leftTop` | `String` |
| `leftTopCur` | `leftTopCur` | `String` |
| `progressbarPercent` | `progressbarPercent` | `Float` |
| `rightBottom` | `rightBottom` | `String` |
| `rightBottomColor` | `rightBottomColor` | `String` |
| `rightBottomCur` | `rightBottomCur` | `String` |
| `rightBottomPattern` | `rightBottomPattern` | `String` |
| `rightTop` | `rightTop` | `String` |
| `rightTopColor` | `rightTopColor` | `String` |
| `rightTopCur` | `rightTopCur` | `String` |
| `rightTopPattern` | `rightTopPattern` | `String` |
| `str17` | `str17` | `String` |
| `str18` | `str18` | `String` |
| `str19` | `str19` | `String` |
| `ytm1Var2` | `ytm1Var2` | `ytm1` |
| `f2` | `f2` | `Float` |
| `str20` | `str20` | `String` |
| `str21` | `str21` | `String` |
| `str22` | `str22` | `String` |
| `str23` | `str23` | `String` |
| `str24` | `str24` | `String` |
| `str25` | `str25` | `String` |
| `str26` | `str26` | `String` |
| `str27` | `str27` | `String` |
| `str28` | `str28` | `String` |
| `str29` | `str29` | `String` |
| `str30` | `str30` | `String` |
| `str31` | `str31` | `String` |
| `str32` | `str32` | `String` |

### `ytt`

*Source:* `defpackage/ytt.java` - class

| Field | JSON | Type |
|---|---|---|
| `colorStatus` | `colorStatus` | `String` |
| `period` | `period` | `String` |
| `status` | `status` | `String` |
| `upnl` | `upnl` | `String` |

### `yuq`

*Source:* `defpackage/yuq.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `/* synthetic */ int` |
| `b` | `b` | `boolean` |
| `valueOf` | `valueOf` | `BigDecimal` |
| `valueOf2` | `valueOf2` | `BigDecimal` |
| `vx90Var` | `vx90Var` | `vx90` |
| `vx90Var2` | `vx90Var2` | `vx90` |

### `yw31`

*Source:* `defpackage/yw31.java` - class - body of `rc90<b>`

| Field | JSON | Type |
|---|---|---|
| `detail` | `detail` | `String` |
| `icon` | `icon` | `String` |
| `source` | `source` | `String` |
| `subTitle` | `subTitle` | `String` |
| `title` | `title` | `String` |
| `result` | `result` | `String` |
| `screen` | `screen` | `e` |
| `description` | `description` | `String` |
| `id` | `id` | `String` |
| `value` | `value` | `String` |
| `aboutProgram` | `aboutProgram` | `String` |
| `agreementSum` | `agreementSum` | `Double` |
| `agreementSumText` | `agreementSumText` | `String` |
| `childAge` | `childAge` | `Integer` |
| `childAgeDescription` | `childAgeDescription` | `String` |
| `childAgeText` | `childAgeText` | `String` |
| `childAgeTitle` | `childAgeTitle` | `String` |
| `code` | `code` | `String` |
| `conditionList` | `conditionList` | `List<f>` |
| `description` | `description` | `String` |
| `descriptionFirstPayment` | `descriptionFirstPayment` | `String` |
| `descriptionRegularity` | `descriptionRegularity` | `String` |
| `descriptionTermYear` | `descriptionTermYear` | `String` |
| `detail` | `detail` | `String` |
| `detailTitle` | `detailTitle` | `String` |
| `firstPayment` | `firstPayment` | `double` |
| `firstPaymentList` | `firstPaymentList` | `List<g>` |
| `firstPaymentStatus` | `firstPaymentStatus` | `Integer` |
| `firstPaymentText` | `firstPaymentText` | `String` |
| `footer` | `footer` | `List<c>` |
| `headerTerm` | `headerTerm` | `String` |
| `headerTitle` | `headerTitle` | `String` |
| `incomeSum` | `incomeSum` | `Double` |
| `incomeSumText` | `incomeSumText` | `String` |
| `infoBanner` | `infoBanner` | `String` |
| `infoBannerButton` | `infoBannerButton` | `String` |
| `infoBannerList` | `infoBannerList` | `List<h>` |
| `infoBannerListTitle` | `infoBannerListTitle` | `String` |
| `insuranceSum` | `insuranceSum` | `Integer` |
| `insuranceSumMax` | `insuranceSumMax` | `Double` |
| `insuranceSumText` | `insuranceSumText` | `String` |
| `maxChildAge` | `maxChildAge` | `Integer` |
| `minChildAge` | `minChildAge` | `Integer` |
| `picture` | `picture` | `String` |
| `productCode` | `productCode` | `String` |
| `productName` | `productName` | `String` |
| `profit` | `profit` | `Double` |
| `profitText` | `profitText` | `String` |
| `profitTitle` | `profitTitle` | `String` |
| `programCode` | `programCode` | `String` |
| `programInfoList` | `programInfoList` | `List<a>` |
| `programList` | `programList` | `List<i>` |
| `programTitle` | `programTitle` | `String` |
| `regularityId` | `regularityId` | `String` |
| `regularityList` | `regularityList` | `List<d>` |
| `regularityValue` | `regularityValue` | `String` |
| `rulesButton` | `rulesButton` | `String` |
| `rulesUrl` | `rulesUrl` | `String` |
| `taxDeductions` | `taxDeductions` | `Integer` |
| `taxDeductionsText` | `taxDeductionsText` | `String` |
| `taxDeductionsTitle` | `taxDeductionsTitle` | `String` |
| `taxInfoBanner` | `taxInfoBanner` | `String` |
| `termYear` | `termYear` | `int` |
| `termYearList` | `termYearList` | `List<j>` |
| `termYearValue` | `termYearValue` | `String` |
| `title` | `title` | `String` |
| `titleAgreementSum` | `titleAgreementSum` | `String` |
| `titleIncomeSum` | `titleIncomeSum` | `String` |
| `titleInsuranceSum` | `titleInsuranceSum` | `String` |
| `titleRegularity` | `titleRegularity` | `String` |
| `titleRegularityValue` | `titleRegularityValue` | `String` |
| `subTitle` | `subTitle` | `String` |
| `title` | `title` | `String` |
| `description` | `description` | `String` |
| `id` | `id` | `int` |
| `value` | `value` | `String` |
| `id` | `id` | `String` |
| `value` | `value` | `String` |
| `id` | `id` | `String` |
| `value` | `value` | `String` |
| `id` | `id` | `int` |
| `value` | `value` | `String` |

### `ywi`

*Source:* `defpackage/ywi.java` - class

| Field | JSON | Type |
|---|---|---|
| `cardIds` | `cards` | `List<l5k1>` |

### `ywp`

*Source:* `defpackage/ywp.java` - class - body of `rc90<xwp>`

*(no fields - marker/interface type)*

### `yxe2`

*Source:* `defpackage/yxe2.java` - class

| Field | JSON | Type |
|---|---|---|
| `guidHash` | `hmguid` | `String` |

### `yy0`

*Source:* `defpackage/yy0.java` - class

| Field | JSON | Type |
|---|---|---|
| `link` | `link` | `String` |
| `type` | `type` | `String` |

### `yz70`

*Source:* `defpackage/yz70.java` - class

| Field | JSON | Type |
|---|---|---|
| `items` | `items` | `List<c080>` |

### `z080`

*Source:* `defpackage/z080.java` - class

| Field | JSON | Type |
|---|---|---|
| `icon` | `icon` | `String` |
| `style` | `style` | `String` |
| `uri` | `uri` | `String` |

### `z0p1`

*Source:* `defpackage/z0p1.java` - class

| Field | JSON | Type |
|---|---|---|
| `accountId` | `accountId` | `String` |
| `bankName` | `bankName` | `String` |
| `bic` | `bic` | `String` |
| `corrAccount` | `corrAccount` | `String` |
| `kpp` | `kpp` | `String` |
| `nameService` | `nameService` | `String` |
| `providerName` | `providerName` | `String` |
| `requisites` | `requisites` | `List<anq1>` |
| `taxId` | `taxId` | `String` |

### `z1b2`

*Source:* `defpackage/z1b2.java` - class

| Field | JSON | Type |
|---|---|---|
| `aboutCompany` | `aboutCompany` | `nza2` |
| `bannerInfo` | `bannerInfo` | `srp` |
| `details` | `details` | `g0b2` |
| `dividends` | `dividends` | `k0b2` |
| `footnote` | `footnote` | `u0b2` |
| `portfolio` | `portfolio` | `g1b2` |
| `riskRating` | `riskRating` | `svp` |
| `title` | `title` | `String` |

### `z2d0`

*Source:* `defpackage/z2d0.java` - class

| Field | JSON | Type |
|---|---|---|
| `cardId` | `cardId` | `String` |
| `hiddenCardFilter` | `hiddenCardFilter` | `boolean` |

### `z3s1`

*Source:* `defpackage/z3s1.java` - class

| Field | JSON | Type |
|---|---|---|
| `amount` | `amount` | `BigDecimal` |
| `burdenList` | `burdenList` | `List<twe>` |
| `currency` | `currency` | `k9w` |
| `date` | `date` | `Date` |
| `debt` | `debt` | `BigDecimal` |
| `docType` | `docType` | `p5p` |
| `name` | `name` | `String` |
| `number` | `number` | `String` |
| `official` | `official` | `sr71` |
| `repaid` | `repaid` | `BigDecimal` |
| `status` | `status` | `String` |
| `subjExec` | `subjExec` | `p5p` |

### `z4d1`

*Source:* `defpackage/z4d1.java` - class - body of `rc90<p4d1>`

*(no fields - marker/interface type)*

### `z590`

*Source:* `defpackage/z590.java` - class - body of `rc90<a690>`

*(no fields - marker/interface type)*

### `z5v`

*Source:* `defpackage/z5v.java` - class - body of `rc90<a>`

| Field | JSON | Type |
|---|---|---|
| `mDocuments` | `registry` | `List<CreditLetterDocument>` |
| `mFaqList` | `faq` | `List<CreditLetterFaq>` |
| `mMessage` | `message` | `CreditLetterDocumentMessage` |

### `z712`

*Source:* `defpackage/z712.java` - class

| Field | JSON | Type |
|---|---|---|
| `changeProfileSubscriptionSettings` | `changeProfileSubscriptionSettings` | `ayk` |
| `managingSettings` | `managingSettings` | `qqy0` |

### `z792`

*Source:* `defpackage/z792.java` - class

| Field | JSON | Type |
|---|---|---|
| `stateFalse` | `stateFalse` | `a892` |
| `stateTrue` | `stateTrue` | `a892` |

### `z8k1`

*Source:* `defpackage/z8k1.java` - class - body of `rc90<a9k1>`

*(no fields - marker/interface type)*

### `z8q1`

*Source:* `defpackage/z8q1.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `periodExecution` | `periodExecution` | `String` |
| `title` | `title` | `String` |

### `za81`

*Source:* `defpackage/za81.java` - class

| Field | JSON | Type |
|---|---|---|
| `content` | `content` | `List<a>` |
| `contentTitle` | `contentTitle` | `String` |
| `header` | `header` | `b` |
| `navTitle` | `navTitle` | `String` |
| `couponCurrency` | `couponCurrency` | `String` |
| `couponValue` | `couponValue` | `double` |
| `date` | `date` | `String` |
| `incomeSuffix` | `incomeSuffix` | `String` |
| `incomeValue` | `incomeValue` | `double` |
| `subtitle` | `subtitle` | `String` |
| `coupon` | `coupon` | `String` |
| `date` | `date` | `String` |
| `income` | `income` | `String` |

### `zaj`

*Source:* `defpackage/zaj.java` - class

| Field | JSON | Type |
|---|---|---|
| `additionalInfo` | `additionalInfo` | `String` |
| `additionalInfoAccessibility` | `additionalInfoAccessibility` | `String` |
| `altCost` | `altCost` | `fr11` |
| `cost` | `cost` | `fr11` |
| `count` | `count` | `Integer` |
| `countDecimal` | `countDecimal` | `BigDecimal` |
| `icon` | `icon` | `String` |
| `instrType` | `instrType` | `String` |
| `isin` | `isin` | `String` |
| `link` | `link` | `saj` |
| `market` | `market` | `String` |
| `name` | `name` | `String` |
| `rate` | `rate` | `fr11` |
| `secCode` | `code` | `String` |
| `style` | `style` | `String` |
| `uPnL` | `uPnL` | `dcj` |
| `unit` | `unit` | `String` |
| `sajVar2` | `sajVar2` | `saj` |
| `dcjVar2` | `dcjVar2` | `dcj` |
| `str11` | `str11` | `String` |
| `zajVar2` | `zajVar2` | `zaj` |
| `str12` | `str12` | `String` |
| `str13` | `str13` | `String` |
| `str14` | `str14` | `String` |
| `str15` | `str15` | `String` |
| `str16` | `str16` | `String` |
| `str17` | `str17` | `String` |
| `fr11Var4` | `fr11Var4` | `fr11` |
| `fr11Var5` | `fr11Var5` | `fr11` |
| `fr11Var6` | `fr11Var6` | `fr11` |
| `str18` | `str18` | `String` |
| `num2` | `num2` | `Integer` |
| `bigDecimal2` | `bigDecimal2` | `BigDecimal` |
| `str19` | `str19` | `String` |
| `str20` | `str20` | `String` |

### `zbu`

*Source:* `defpackage/zbu.java` - class

| Field | JSON | Type |
|---|---|---|
| `graphData` | `graphData` | `c` |
| `id` | `id` | `String` |
| `title` | `title` | `String` |
| `type` | `type` | `String` |
| `value` | `value` | `String` |
| `displayValue` | `displayValue` | `String` |
| `id` | `id` | `String` |
| `value` | `value` | `String` |
| `defaultPeriod` | `defaultPeriod` | `String` |
| `fundCostCurrency` | `fundCostCurrency` | `String` |
| `fundCostData` | `fundCostData` | `List<a>` |
| `fundCostPeriods` | `fundCostPeriods` | `List<b>` |
| `graphDataId` | `graphDataId` | `String` |
| `paymentPointsData` | `pointsData` | `List<d>` |
| `productCode` | `productCode` | `String` |

### `zcv0`

*Source:* `defpackage/zcv0.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `Object` |
| `b` | `b` | `Throwable` |

### `zd02`

*Source:* `defpackage/zd02.java` - class

| Field | JSON | Type |
|---|---|---|
| `image` | `image` | `mpl0` |
| `providerId` | `providerId` | `String` |
| `providerName` | `providerName` | `String` |
| `serviceId` | `serviceId` | `String` |
| `serviceName` | `serviceName` | `String` |

### `zdh1`

*Source:* `defpackage/zdh1.java` - class

| Field | JSON | Type |
|---|---|---|
| `buttonLink` | `link` | `vch1` |
| `buttonText` | `title` | `String` |

### `zf92`

*Source:* `defpackage/zf92.java` - class

| Field | JSON | Type |
|---|---|---|
| `flowId` | `flowId` | `mho` |
| `screens` | `screens` | `List<gh92>` |
| `specificFlowContent` | `specificFlowContent` | `List<nh92>` |

### `zg01`

*Source:* `defpackage/zg01.java` - class

| Field | JSON | Type |
|---|---|---|
| `messageId` | `message_id` | `long` |
| `relevanceTimestamp` | `relevance_timestamp` | `long` |

### `zib1`

*Source:* `defpackage/zib1.java` - class

| Field | JSON | Type |
|---|---|---|
| `key` | `key` | `String` |
| `value` | `value` | `String` |

### `zig`

*Source:* `defpackage/zig.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `WeakReference` |

### `zj92`

*Source:* `defpackage/zj92.java` - class

| Field | JSON | Type |
|---|---|---|
| `value` | `value` | `String` |
| `obj` | `obj` | `Object` |

### `zmb1`

*Source:* `defpackage/zmb1.java` - class

| Field | JSON | Type |
|---|---|---|
| `codeRecipientSBOL` | `codeRecipientSBOL` | `String` |
| `codeService` | `codeService` | `String` |

### `zmh2`

*Source:* `defpackage/zmh2.java` - class - body of `rc90<anh2>`

*(no fields - marker/interface type)*

### `zmq1`

*Source:* `defpackage/zmq1.java` - class

| Field | JSON | Type |
|---|---|---|
| `value` | `value` | `String` |

### `zn81`

*Source:* `defpackage/zn81.java` - class

| Field | JSON | Type |
|---|---|---|
| `payButton` | `payButton` | `m4f` |
| `topUpButton` | `topUpButton` | `m4f` |

### `zp11`

*Source:* `defpackage/zp11.java` - class

| Field | JSON | Type |
|---|---|---|
| `info` | `info` | `pnm0` |
| `title` | `title` | `String` |
| `value` | `value` | `cr11` |

### `zq81`

*Source:* `defpackage/zq81.java` - class

| Field | JSON | Type |
|---|---|---|
| `isRemoveEnabled` | `remove` | `Boolean` |

### `zq91`

*Source:* `defpackage/zq91.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `logoUrl` | `logoUrl` | `String` |
| `name` | `name` | `String` |
| `serviceId` | `serviceId` | `String` |
| `type` | `type` | `String` |

### `zqa0`

*Source:* `defpackage/zqa0.java` - class

| Field | JSON | Type |
|---|---|---|
| `actionTitle` | `actionTitle` | `a` |
| `chartInfo` | `chartInfo` | `b` |
| `product` | `product` | `c` |
| `risk` | `risk` | `d.q` |
| `sharedLink` | `sharedLink` | `String` |
| `tabs` | `tabs` | `List<e>` |
| `title` | `title` | `String` |
| `url` | `url` | `String` |
| `chartBanner` | `chartBanner` | `a` |
| `isQueryAvailable` | `isQueryAvailable` | `boolean` |
| `style` | `style` | `String` |
| `title` | `title` | `String` |
| `sortOrder` | `sortOrder` | `Integer` |
| `items` | `items` | `List<C0001a>` |
| `sortOrder` | `sortOrder` | `Integer` |
| `title` | `title` | `String` |
| `value` | `value` | `String` |
| `sortOrder` | `sortOrder` | `Integer` |
| `title` | `title` | `String` |
| `value` | `value` | `String` |
| `sortOrder` | `sortOrder` | `Integer` |
| `title` | `title` | `String` |
| `value` | `value` | `String` |
| `sortOrder` | `sortOrder` | `Integer` |
| `title` | `title` | `String` |
| `items` | `items` | `List<a>` |
| `sortOrder` | `sortOrder` | `Integer` |
| `title` | `title` | `String` |
| `value` | `value` | `String` |
| `commissionSpending` | `commissionSpending` | `a` |
| `items` | `items` | `List<b>` |
| `sortOrder` | `sortOrder` | `Integer` |
| `title` | `title` | `String` |
| `value` | `value` | `String` |
| `title` | `title` | `String` |
| `url` | `url` | `String` |
| `title` | `title` | `String` |
| `value` | `value` | `String` |
| `items` | `items` | `List<a>` |
| `sortOrder` | `sortOrder` | `Integer` |
| `title` | `title` | `String` |
| `title` | `title` | `String` |
| `type` | `type` | `String` |
| `url` | `url` | `String` |
| `categories` | `categories` | `List<a>` |
| `factDateInfo` | `factDateInfo` | `String` |
| `sortOrder` | `sortOrder` | `Integer` |
| `title` | `title` | `String` |
| `items` | `items` | `List<C0003a>` |
| `title` | `title` | `String` |
| `title` | `title` | `String` |
| `value` | `value` | `float` |
| `expandText` | `expandText` | `String` |
| `sortOrder` | `sortOrder` | `Integer` |
| `title` | `title` | `String` |
| `value` | `value` | `String` |
| `sortOrder` | `sortOrder` | `Integer` |
| `title` | `title` | `String` |
| `sortOrder` | `sortOrder` | `Integer` |
| `title` | `title` | `String` |
| `value` | `value` | `String` |
| `description` | `description` | `String` |
| `sortOrder` | `sortOrder` | `Integer` |
| `value` | `value` | `String` |
| `linkText` | `linkText` | `String` |
| `linkTextSubtitle` | `linkTextSubtitle` | `String` |
| `profitabilityCalculator` | `profitabilityCalculator` | `a` |
| `scenario` | `scenario` | `b` |
| `sortOrder` | `sortOrder` | `Integer` |
| `title` | `title` | `String` |
| `value` | `value` | `String` |
| `calculationData` | `calculationData` | `C0005a` |
| `description` | `description` | `String` |
| `title` | `title` | `String` |
| `calculateProfit` | `calculateProfit` | `C0006a` |
| `currencyCode` | `currencyCode` | `String` |
| `description` | `description` | `String` |
| `investmentAmountList` | `investmentAmountList` | `List<Double>` |
| `yearsOfInvestment` | `yearsOfInvestment` | `Double` |
| `negative` | `negative` | `C0007a` |
| `neutral` | `neutral` | `C0007a` |
| `positive` | `positive` | `C0007a` |
| `description` | `description` | `String` |
| `title` | `title` | `String` |
| `negative` | `negative` | `a` |
| `neutral` | `neutral` | `a` |
| `positive` | `positive` | `a` |
| `title` | `title` | `String` |
| `value` | `value` | `double` |
| `items` | `items` | `List<a>` |
| `sortOrder` | `sortOrder` | `Integer` |
| `title` | `title` | `String` |
| `title` | `title` | `String` |
| `value` | `value` | `double` |
| `sortOrder` | `sortOrder` | `int` |
| `tags` | `tags` | `List<a>` |
| `riskRating` | `riskRating` | `String` |
| `riskRatingDescription` | `riskRatingDescription` | `String` |
| `riskRatingName` | `riskRatingName` | `String` |
| `sortOrder` | `sortOrder` | `Integer` |
| `title` | `title` | `String` |
| `value` | `value` | `String` |
| `sortOrder` | `sortOrder` | `Integer` |
| `title` | `title` | `String` |
| `value` | `value` | `String` |
| `sortOrder` | `sortOrder` | `Integer` |
| `title` | `title` | `String` |
| `value` | `value` | `String` |
| `sortOrder` | `sortOrder` | `Integer` |
| `title` | `title` | `String` |
| `value` | `value` | `String` |
| `items` | `items` | `List<a>` |
| `sortOrder` | `sortOrder` | `Integer` |
| `title` | `title` | `String` |
| `color` | `color` | `String` |
| `detail` | `detail` | `C0004a` |
| `title` | `title` | `String` |
| `value` | `value` | `String` |
| `allRiskLevelDescription` | `allRiskLevelsDescription` | `a` |
| `allRiskLevelInfo` | `allRiskLevelsInfo` | `b` |
| `brokerageCommissionInfo` | `brokerageCommissionInfo` | `c` |
| `conditions` | `conditions` | `e` |
| `costInfo` | `costInfo` | `f` |
| `priceBanner` | `priceBanner` | `j` |
| `priceInfo` | `priceInfo` | `k` |
| `riskAssessmentInfo` | `riskAssessmentInfo` | `r` |
| `riskLevelInfo` | `riskLevelInfo` | `s` |
| `taxInfo` | `taxInfo` | `t` |
| `trackingErrorInfo` | `trackingErrorInfo` | `u` |
| `faq` | `faq` | `a` |
| `infoText` | `infoText` | `String` |
| `items` | `items` | `List<b>` |
| `sortOrder` | `sortOrder` | `Integer` |
| `title` | `title` | `String` |
| `items` | `items` | `List<C0008a>` |
| `title` | `title` | `String` |
| `metricsKey` | `metricsKey` | `String` |
| `title` | `title` | `String` |
| `value` | `value` | `String` |
| `icon` | `icon` | `String` |
| `title` | `title` | `String` |
| `type` | `type` | `String` |
| `url` | `url` | `String` |
| `commissionInfo` | `commissionInfo` | `d.C0002d` |
| `documents` | `documents` | `d.g` |
| `fundStructure` | `fundStructure` | `d.h` |
| `legalNotes` | `legalNotes` | `d.i` |
| `productDescription` | `productDescription` | `d.l` |
| `productInfo` | `productConditionsInfo` | `d.m` |
| `profitabilityForecast` | `profitabilityForecast` | `d.n` |
| `profitabilityInfo` | `profitabilityInfo` | `d.o` |
| `questions` | `questions` | `d.p` |
| `stockInfo` | `commission` | `d.m` |
| `title` | `title` | `String` |

### `zqt`

*Source:* `defpackage/zqt.java` - class

| Field | JSON | Type |
|---|---|---|
| `countTitle` | `countTitle` | `String` |
| `countValue` | `countValue` | `String` |

### `zrl1`

*Source:* `defpackage/zrl1.java` - class - body of `rc90<a>`

| Field | JSON | Type |
|---|---|---|
| `capitalOnDate` | `capitalOnDate` | `List<b>` |
| `isProfitAvailable` | `isProfitAvailable` | `boolean` |
| `maxDate` | `maxDate` | `String` |
| `minDate` | `minDate` | `String` |
| `historyDate` | `historyDate` | `String` |
| `productsOnDate` | `productsOnDate` | `List<d>` |
| `text` | `text` | `String` |
| `title` | `title` | `String` |
| `aiWidgetTemplateId` | `aiWidgetTemplateId` | `String` |
| `amountRub` | `amountRub` | `double` |
| `assetClassCode` | `assetClassCode` | `String` |
| `assetsOnDate` | `assetsOnDate` | `List<d>` |
| `balanceChanges` | `balanceChanges` | `List<sxl1>` |
| `cardType` | `cardType` | `String` |
| `cellContent` | `cellContent` | `List<ytm1>` |
| `currency` | `currency` | `String` |
| `detailScreenButtonName` | `detailScreenButtonName` | `String` |
| `detailScreenDeeplink` | `detailScreenDeeplink` | `String` |
| `emptyAssetMessage` | `emptyAssetMessage` | `c` |
| `groupingType` | `groupingType` | `String` |
| `iconDS` | `iconDS` | `String` |
| `iconType` | `iconType` | `String` |
| `iconUrl` | `iconUrl` | `String` |
| `id` | `id` | `String` |
| `marketplaceCode` | `marketplaceCode` | `String` |
| `parentAccount` | `parentAccount` | `String` |
| `parentAccountName` | `parentAccountName` | `String` |
| `productGroup` | `productGroup` | `String` |
| `productScreenHeader` | `productScreenHeader` | `String` |
| `productScreenHeaderVoice` | `productScreenHeaderVoice` | `String` |
| `productTypeCode` | `productTypeCode` | `String` |
| `profits` | `profits` | `List<wtm1>` |
| `showInHalfYear` | `showInHalfyear` | `Boolean` |
| `showInMonth` | `showInMonth` | `Boolean` |
| `showInQuarter` | `showInQuarter` | `Boolean` |
| `showInYear` | `showInYear` | `Boolean` |
| `snackBarText` | `snackBarText` | `String` |
| `status` | `status` | `String` |
| `uniqueId` | `uniqueId` | `String` |
| `weight` | `weight` | `Double` |
| `str21` | `str21` | `String` |
| `cVar2` | `cVar2` | `c` |

### `zsc1`

*Source:* `defpackage/zsc1.java` - class

| Field | JSON | Type |
|---|---|---|
| `eribDocumentId` | `eribDocumentId` | `String` |
| `ufsDocumentId` | `ufsDocumentId` | `String` |

### `ztb`

*Source:* `defpackage/ztb.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |

### `zu21`

*Source:* `defpackage/zu21.java` - class

| Field | JSON | Type |
|---|---|---|
| `success` | `success` | `boolean` |
| `timeout` | `timeout` | `long` |

### `zv1`

*Source:* `defpackage/zv1.java` - class

| Field | JSON | Type |
|---|---|---|
| `value` | `value` | `String` |
| `zv1Var` | `zv1Var` | `zv1` |

### `zxe2`

*Source:* `defpackage/zxe2.java` - class - body of `rc90<a>`

| Field | JSON | Type |
|---|---|---|
| `editable` | `editable` | `Integer` |
| `state` | `state` | `Integer` |

### `zz2`

*Source:* `defpackage/zz2.java` - class

| Field | JSON | Type |
|---|---|---|
| `button` | `button` | `gws0` |
| `description` | `description` | `String` |
| `eventForAnalytic` | `eventForAnalytic` | `String` |
| `icon` | `icon` | `String` |
| `title` | `title` | `String` |

### `zzo0`

*Source:* `defpackage/zzo0.java` - class

| Field | JSON | Type |
|---|---|---|
| `authCode` | `auth_code` | `String` |
| `redirectUri` | `redirect_uri` | `String` |

## 7. Retrofit annotation legend

**Not applicable.** This APK contains no Retrofit (`retrofit2` is absent from the dex files and sources); the HTTP layer is Sberbank's EFS request builder. The table documents that notation instead - it is what section 5 was parsed from.

| Obfuscated | Meaning | Evidence |
|---|---|---|
| `o211` | HTTP method enum: fields `a`=POST, `b`=GET, `c`=PUT, `d`=DELETE (array also PATCH, HEAD) | `defpackage/o211.java` static initializer |
| `ix70.a(o211)` | Create body-less request builder (`o790`) | `defpackage/ix70.java`, `jx70.java` |
| `ix70.b(o211)` | Create request builder with body (`k790`) | `defpackage/ix70.java`, `jx70.java` |
| `.b(String)` | Set relative path | `q790.b` -> `qlq1.e` |
| `.h(String)` | Set full path/URL override | `n790.h` -> `qlq1.c` |
| `.c(String, String)` | Add query parameter (name, value) | `q790.c` -> `qlq1.a(value, name)` |
| `.n(String, boolean)`, `.o(int, String)`, `.p(long, String)` | Typed query parameters | `n790.n/o/p` |
| `.a(Object)`, `.s(Object)` | Set request body | `n790.r`, `ivn1.s` |
| `.addHeader(String, String)`, `.i(String, String)` | Add header | `n790.addHeader`, `yma0.i` |
| `.i(Class)`, `.j(Class)` | Execute synchronously and parse the response | `n790.i`, `n790.j` |
| `.e(Class, ypk0)` | Execute synchronously with an explicit converter | `n790.e` |
| `.m(...)`, `.l(...)` | Suspend execution (coroutine continuation) | `n790.m`, `n790.l` |
| `@bcp0`, `@w8p0` | Jackson `@JsonProperty` (JSON name of a field) | DTO fields/getters, e.g. `o580.getPhones` |
| `@l9p0` | Jackson inclusion annotation (not a name) | `rc90.getBody` |
| `rc90<T>` | EFS response envelope (`mBody`, `mError`, `mMessages`, success flag) | `defpackage/rc90.java` |

## 8. Caveats

- One build only: `17.16.0` (versionCode `2026120411`). Obfuscated class names such as `yyp1` or `d4s` are build-specific and will change between releases.
- The base URL is not resolved per endpoint. All relative paths are assumed to go to the CSAMAPI base; in reality the `X-UfsHost`/`X-UFS-SubsystemCode` routing headers can direct a request to a different UFS subsystem, and some calls (messenger, assistant) use their own hosts.
- Paths marked `{expr}` are assembled at runtime (string concatenation, config values or method results); they are listed as templates, not as exact URLs.
- 104 endpoints have no response type named at the call site (the converter is passed in a variable or the call is fire-and-forget).
- Deeplink routes are excluded from the catalog. The `iuh2`/`nx00` deeplink factories carry ~700 path strings that look like API paths but are `android.net.Uri` routes, not HTTP calls.
- `yma0`/ESA-MApi requests whose path is stored in a builder field are captured only when the field assignment is visible in the same method (`registerApp.do`, `ivr/auth/authorize`, ...).
- jadx could not decompile everything: 448 classes failed across the 15 dex files and 13,294 methods are emitted as bytecode dumps ("Method not decompiled"). Endpoints declared only in those methods may be missing; their string constants are still part of the raw inventory.
- The `https://online.sberbank.ru` host is not reachable from this analysis environment, so all paths are static-analysis results only - nothing was confirmed against a live server.
- No credentials, tokens, keys or device secrets are reproduced in this document - only their role.

