# Gazprombank Android app (`gazprombank.apk`) - reverse-engineering notes

Static analysis of the Gazprombank Android APK: HTTP API hosts, global headers, authentication, and a catalog of every Retrofit endpoint with its parameters, request body, headers and response type, plus the JSON schemas of the DTOs they use.

| | |
|---|---|
| App package | `ru.gazprombank.android.mobilebank.app` |
| Version | `6.6.2` (versionCode `606021`) |
| SDK | min 28, target/compile 36 (Android 16) |
| APK | 247 MB, 16 `classes*.dex` (186,957 class definitions, 92,522 source files decompiled) |
| Endpoints catalogued | **543** (124 GET, 418 POST, 1 PUT) |
| Interfaces | 254 Retrofit/Kotlin service interfaces |
| Feature modules | 168 (from Kotlin `@Metadata` module names) |
| DTO schemas | 2258 request/response models |
| Tooling | `jadx` 1.5.1 decompilation, regex/JSON parsing scripts |

> Paths are listed exactly as written in the `@GET`/`@POST`/... annotations. They are relative to the base URL of the Retrofit instance that serves the interface - see [Hosts and base URLs](#3-hosts-and-base-urls). Placeholders such as `{accountId}` are path parameters.

## Contents

1. [App overview and obfuscation](#1-app-overview-and-obfuscation)
2. [Transport stack](#2-transport-stack)
3. [Hosts and base URLs](#3-hosts-and-base-urls)
4. [Common headers, auth and interceptors](#4-common-headers-auth-and-interceptors)
5. [Endpoint catalog](#5-endpoint-catalog) - 168 modules, 543 endpoints
6. [DTO schemas](#6-dto-schemas) - 2258 models
7. [Retrofit annotation legend](#7-retrofit-annotation-legend)
8. [Caveats](#8-caveats)

## 1. App overview and obfuscation

The APK is the Gazprombank retail mobile-banking app for Android. It is a large, multi-module Kotlin/Java application built on Gazprombank's own generator-driven (server-driven UI) platform, with Jetpack Compose and classic Android views, Dagger/Hilt, OkHttp/Retrofit and Ktor HTTP clients, Gson and kotlinx.serialization converters, RxJava and Kotlin coroutines.

Obfuscation is R8/ProGuard with name mangling:

- Most app classes are repackaged into `ru.gazprombank.android.mobilebank` with short generated names (e.g. `QAyHOMBDFqVPPB`, `tdf0`), while many library packages keep readable names (`retrofit2`, `okhttp3`, `com.google.*`).
- Retrofit's HTTP annotations are **not** obfuscated: `retrofit2.http.*` classes keep their original names and are imported directly by the service interfaces (section 7).
- Kotlin `@Metadata` is kept, so the owning feature module (e.g. `base-payment-transfer_release`) can be recovered from `d2`; it is used to group the catalog in section 5.
- Native code (`.so`) is present for security SDKs (crypto providers, pinning, anti-fraud); this document covers the Java/Kotlin layer only.

## 2. Transport stack

- **OkHttp** clients shared per API group, with an interceptor chain for common headers, authorization, device id, signing and logging (`okhttp3` is bundled unobfuscated).
- **Retrofit** service interfaces returning `suspend` function types (`Continuation<? super T>`), RxJava types (`Single`/`Observable`, `io.reactivex` present) and `retrofit2.Response`; Gson and kotlinx.serialization converter factories are both used.
- **Ktor client** (`io.ktor`) is used by some newer services (e.g. `ru/gazprombank/data/api/auth/AuthApi.java`); those are not Retrofit interfaces and are not in the endpoint catalog.
- **WebSocket** chat client (`okhttp3.WebSocket`, `NetworkModule_Companion_WebSocketClientFactory`, chat config with `webSocketUrl`/`baseUrl`).
- **Server-Sent Events** via `okhttp3.sse` for streaming data (e.g. `SseRealRatesDelegate` in the currency feature).
- **Certificate pinning** with TrustKit (`com.datatheorem.android.trustkit`), `SslPinningMode.ENABLED` in release builds and `ALL_TRUSTED` in debug, with the `assets/ca-public-keys.txt` CA key list and a TrustKit report endpoint.

## 3. Hosts and base URLs

These base URLs appear as constants in the code. The production API hosts are grouped in a `BaseServiceUrls` value object (`dZcwL5QFAX2op0cAE`) whose fields name each purpose; the main mobile-banking host family is `*.online.gpb.ru`. Test/preprod twins use `*.psi.dmz.gazprombank.ru`.

| Base URL | Purpose | Evidence in code |
|---|---|---|
| `https://auth.online.gpb.ru` | Registration and OAuth/authorization API | `i5c0.java` (`registrationUrl`, `oauthUrl`); `SecureBankDelegate` |
| `https://omni.online.gpb.ru` | Omni API - main mobile-banking backend (info, credit-card info, secure bank, agreements) | `i5c0.java` (`infoUrl`, `creditCardInfoUrl`, `secureBankUrl`, `secureBankAgreementUrl`) |
| `https://mb.online.gpb.ru` | Mobile-bank API - payment transfer / main session API | `i5c0.java` (`paymentTransferUrl`) |
| `https://mb.online.gpb.ru/oks` | OKS (customer-service) API on the mobile-bank host | `i5c0.java` (`volitionUrl`); `zxh0.java` |
| `https://rates.online.gpb.ru` | Rates API (currency/metal rates, SSE stream) | `i5c0.java` (`ratesUrl`) |
| `https://asgdu.online.gpb.ru:5443` | Push delivery service (non-standard port) | `i5c0.java` (`pushesUrl`) |
| `https://static.online.gpb.ru` | Static media (images, PDFs, storefront assets) | `i5c0.java` (`mediaUrl`, `storeFrontMediaUrl`); `pn7.java` |
| `https://adapter-partner.online.gpb.ru` | Partner adapter API | `i5c0.java` |
| `https://gazprombank.ru` | Bank documents host | `i5c0.java` (`bankDocumentsUrl`) |
| `https://mob.cdn.gpb.ru` | CDN host | `i5c0.java` (`cdnUrl`) |
| `https://omni-online-g.gazprombank.ru` | NGATE API host | `i5c0.java` (`ngateUrl`) |
| `https://chat.online.gpb.ru` | Chat API and WebSocket base | `i5c0.java` (`chatUrl`); `QAxINMCNCgIYm5yNePKxZ8yIjP8L.java` |
| `https://omp.online.gpb.ru` | OMP API host | `i5c0.java` (`ompUrl`) |
| `https://p2p.online.gpb.ru` | P2P transfer API | Retrofit base URL in `ZmY8GsXaL96NtR8PdJYo1Z2Ns.java`; `ZthLKKUKjvzcmTx5LLXDZWRpQI.java` |
| `https://s.gpb.ru` | Short-link service | Retrofit base URL in `b6a0.java`; `ShortLinkRepository` |
| `https://ib.online.gpb.ru` | Web-banking hybrid (WebView) host | `HybridViewModel.java`; `hh7.java` |
| `https://dbo.online.gpb.ru` | Documents / OKS / PIP services (`/oks`, `/pdf/v1`, `/aa/mobile/start`) | `zxh0.java`; `CrUrKONv14urtbMVhC.java`; `MockInvestProductsRepository` |
| `http://cs.gazprombank.ru` | Legacy cleartext API host | Retrofit base URL in `q6ZEmQgjHCWPG2.java` |
| `https://gpay.online.gpb.ru` | Gazprom Pay deeplink host (`/oks-gaz-pay/...`) | `pf6.java` |
| `https://openapigpb.ru` | OpenAPI callback deeplink host | `avq.java` and sibling deeplink classes |
| `sbpgpb.ru` | C2C payments deeplink authority | `CtDvwpOJCrW5o72H6e1T9mb8rsmZw.java` |
| `https://omni.psi.dmz.gazprombank.ru` | Test/preprod twin of Omni | `zxh0.java` |
| `https://dbo.psi.dmz.gazprombank.ru/oks/v2` | Test/preprod twin of DBO OKS | `zxh0.java` |
| `https://static.psi.dmz.gazprombank.ru` | Test/preprod twin of static media | premium feature classes |
| `https://widget.gazprombonus.ru`, `https://st-widget.gazprombonus.ru` | Gazprom Bonus web widgets | dex strings |
| `https://whocalls-sdk-gpbm.quantum-a.io/api/v1` | WhoCalls caller-ID SDK | dex strings; `featurewhocalls` classes |
| `https://sdk-api.apptracer.ru` | AppTracer crash/analytics SDK | dex strings |
| `https://stats-dg.rustore.ru` | RuStore push/analytics SDK | dex strings; `ru/rustore/sdk` |
| `https://overmind.datatheorem.com/trustkit/report` | TrustKit certificate-pinning reports | TrustKit config; dex strings |
| `https://newton.investments`, `https://gazprombank.investments` | Investment product links/deeplinks | dex strings |
| `https://cs.gazprombank.ru` | Legacy support/consultant host (cleartext, redirects to `https`) | dex strings; `q6ZEmQgjHCWPG2.java` |

Hosts are often assembled at runtime: for example the storefront code checks host suffixes against a `.gpb.ru` allow-list (`feature_pb_storefront/domain/CrUrKONv14urtbMVhC.java`), and deeplink handlers compare only the authority (`openapigpb.ru`, `gpay.online.gpb.ru`, `sbpgpb.ru`). Many other URLs in the dex strings are documentation, Play/Google/Firebase, W3C or marketing links and are not APIs; they are omitted here.

## 4. Common headers, auth and interceptors

### 4.1 Headers added globally

Common headers are produced by header providers subclassing a shared base (`IweJ6H2223MpduJRDl7ofZ55`) whose subclasses return `Pair<String, String>` lists; an OkHttp interceptor applies them to every request of the shared clients.

| Header | Value |
|---|---|
| `Accept` | `*/*` (`QAyHOMBDFqVPPB`) |
| `Content-Type` | `application/json;charset=utf-8` (`QAyHOMBDFqVPPB`) |
| `User-Agent` | `Unix-like, modified Linux kernel; Android <release>; <manufacturer> <model>; Gazprombank <versionName>` (`QAyHOMBDFqVPPB`) |
| `GPB-requestId` | per-request id from `GpbRequestIdProvider` (`QAyHOMBDFqVPPB`, `qfj`) |
| `GPB-deviceId` | installation/device id from `DeviceIdStorage` (`gW0MZKzqQ56lEyuzpxZ7Q`, `yq90`, `qcp`) |
| `CLIENT_VERSION` | app version name (`yhi0`) |
| `Authorization` | `Bearer <access token>` (`ZtZLlF4Hsqsxgfleb0ytJR8xP`, `BEj6OFBnZ7DocfMNr`, `w7zBd7gOSVHMo33oT5JRBsd1pCtVP`) |
| `GPB-mobileSdkData` | RSA-signed SDK/device data from `MobileRsaDataProvider` (`f1m`) |
| `is-identity, lvl` | identity-level markers on authentication requests (`yAp4JUZzIVsGcyvsO0QvWmR97S9F`) |

Other headers seen on specific clients or endpoints:

| Header | Value / when |
|---|---|
| `GPB-sign` | Request signature on payment/signing endpoints, passed as a per-endpoint `@Header` parameter (e.g. `PaymentTransferApi.execute`, `IDwTransferApi.execute`) |
| `In-App-Request-Cooldown` | Per-endpoint boolean header on some payment endpoints (`PaymentTransferApi.check`) |
| `X-RequestContext` | Request context tag (`h7k0`) |
| `Cookie` | Hybrid WebView session cookie (`sid=...; Domain=.online.gpb.ru`) (`HybridViewModel`) |
| `X-CSRF-Token / X-XSRF-TOKEN` | CSRF tokens for web/hybrid requests |
| `GPB-deviceName / GPB-deviceModel` | Device name/model during PIN binding (`CreatePinRepository$bindPinCode$2`) |

### 4.2 Authentication model

- Access token is kept in memory (`tdf0.accessToken`, volatile); the refresh token is persisted **encrypted** in SharedPreferences under the key `refresh_token` and decrypted with the user PIN (`tdf0`, `yrd` cipher). No token values are reproduced here.
- `Authorization: Bearer <access token>` is attached by header providers on the common OkHttp chain; a few endpoints declare it explicitly as `@Header("Authorization")`.
- Unauthorized/session-expired handling is a request chain (`request_api/chain/UnauthorizedChain`, `request_api/unauthorized/Unauthorized`) that drives OTP/confirmation flows and clears or refreshes the session.
- Registration/login is served by `https://auth.online.gpb.ru`; the hybrid WebView part uses a `sid` cookie scoped to `.online.gpb.ru` (`HybridViewModel`).
- Requests are bound to the installation through `GPB-deviceId` plus device secrets and passcode-derived material (described by role only).
- HTTPS is pinned with TrustKit in release builds (`SslPinningMode.ENABLED`; debug builds use `ALL_TRUSTED`) using the CA keys in `assets/ca-public-keys.txt`.
- Payment and signing operations additionally carry a `GPB-sign` request signature produced by app-side signing code.

## 5. Endpoint catalog

Grouped by feature module (Kotlin `@Metadata` module name), then by interface. Every row is one annotated method.

**Column legend**

- **Verb** - HTTP method (`GET`, `POST`, `PUT`, `PATCH`, `DELETE`).
- **Path** - annotation value; `{name}` are `@Path` placeholders; *(dynamic URL)* means the URL is passed as an `@Url` parameter.
- **Params / body / headers** - `path:`, `query:`, `query-map:`, `header:`, `body:`, `part:`; `Type?` is nullable; `[multipart]`, `[streaming]`, `[form-urlencoded]` are method-level flags; `hdr:` lines are static `@Headers`.
- **Response** - element type of `Single`/`Observable`/`Call`/`Response`, or the `Continuation<? super T>` type for `suspend` functions.

Quick stats:

| Module | Endpoints | Interfaces |
|---|---|---|
| [`base-accruals`](#51-base-accruals-4-endpoints) | 4 | 2 |
| [`base-auth`](#52-base-auth-1-endpoint) | 1 | 1 |
| [`base-payment-transfer`](#53-base-payment-transfer-4-endpoints) | 4 | 1 |
| [`base-transfer-payment-ui-features`](#54-base-transfer-payment-ui-features-1-endpoint) | 1 | 1 |
| [`base-transport-cards`](#55-base-transport-cards-1-endpoint) | 1 | 1 |
| [`base-user`](#56-base-user-1-endpoint) | 1 | 1 |
| [`core`](#57-core-2-endpoints) | 2 | 2 |
| [`core-chat`](#58-core-chat-2-endpoints) | 2 | 1 |
| [`feature-accept-docs`](#59-feature-accept-docs-6-endpoints) | 6 | 2 |
| [`feature-account-deposit-requisites`](#510-feature-account-deposit-requisites-1-endpoint) | 1 | 1 |
| [`feature-amc-products`](#511-feature-amc-products-16-endpoints) | 16 | 8 |
| [`feature-app-search-data`](#512-feature-app-search-data-10-endpoints) | 10 | 6 |
| [`feature-arrests-and-penalties`](#513-feature-arrests-and-penalties-1-endpoint) | 1 | 1 |
| [`feature-auth-qr`](#514-feature-auth-qr-2-endpoints) | 2 | 1 |
| [`feature-auth-status`](#515-feature-auth-status-1-endpoint) | 1 | 1 |
| [`feature-autotransaction`](#516-feature-autotransaction-3-endpoints) | 3 | 1 |
| [`feature-bank-services-widget`](#517-feature-bank-services-widget-1-endpoint) | 1 | 1 |
| [`feature-banking-documents`](#518-feature-banking-documents-2-endpoints) | 2 | 2 |
| [`feature-bar-issue`](#519-feature-bar-issue-4-endpoints) | 4 | 2 |
| [`feature-bind-devices`](#520-feature-bind-devices-3-endpoints) | 3 | 1 |
| [`feature-bio-acquiring-face-pay`](#521-feature-bio-acquiring-face-pay-7-endpoints) | 7 | 2 |
| [`feature-bot-download`](#522-feature-bot-download-6-endpoints) | 6 | 1 |
| [`feature-by-phone-transfer`](#523-feature-by-phone-transfer-1-endpoint) | 1 | 1 |
| [`feature-callback`](#524-feature-callback-1-endpoint) | 1 | 1 |
| [`feature-callback-order`](#525-feature-callback-order-1-endpoint) | 1 | 1 |
| [`feature-card-details-debit-card-tariff`](#526-feature-card-details-debit-card-tariff-2-endpoints) | 2 | 2 |
| [`feature-card-insurence`](#527-feature-card-insurence-5-endpoints) | 5 | 2 |
| [`feature-card-mir-pay`](#528-feature-card-mir-pay-1-endpoint) | 1 | 1 |
| [`feature-card-offers`](#529-feature-card-offers-4-endpoints) | 4 | 2 |
| [`feature-card-order`](#530-feature-card-order-3-endpoints) | 3 | 2 |
| [`feature-card-tokenization`](#531-feature-card-tokenization-6-endpoints) | 6 | 1 |
| [`feature-cards-change-loyalty-program`](#532-feature-cards-change-loyalty-program-1-endpoint) | 1 | 1 |
| [`feature-cash-order`](#533-feature-cash-order-2-endpoints) | 2 | 1 |
| [`feature-chatV2`](#534-feature-chatv2-3-endpoints) | 3 | 2 |
| [`feature-client-appeals`](#535-feature-client-appeals-5-endpoints) | 5 | 1 |
| [`feature-commissions`](#536-feature-commissions-1-endpoint) | 1 | 1 |
| [`feature-create-pin`](#537-feature-create-pin-1-endpoint) | 1 | 1 |
| [`feature-credit-approved-offers`](#538-feature-credit-approved-offers-3-endpoints) | 3 | 1 |
| [`feature-credit-card-detail-info`](#539-feature-credit-card-detail-info-1-endpoint) | 1 | 1 |
| [`feature-credit-card-insurance`](#540-feature-credit-card-insurance-1-endpoint) | 1 | 1 |
| [`feature-credit-change-conditions`](#541-feature-credit-change-conditions-2-endpoints) | 2 | 1 |
| [`feature-credit-options-agreement`](#542-feature-credit-options-agreement-1-endpoint) | 1 | 1 |
| [`feature-credit-prepare-scenario`](#543-feature-credit-prepare-scenario-1-endpoint) | 1 | 1 |
| [`feature-credit-rating`](#544-feature-credit-rating-6-endpoints) | 6 | 2 |
| [`feature-credit-restructure`](#545-feature-credit-restructure-1-endpoint) | 1 | 1 |
| [`feature-credit-service-info`](#546-feature-credit-service-info-3-endpoints) | 3 | 1 |
| [`feature-credit-showcase`](#547-feature-credit-showcase-1-endpoint) | 1 | 1 |
| [`feature-currency`](#548-feature-currency-7-endpoints) | 7 | 3 |
| [`feature-currency-banner`](#549-feature-currency-banner-1-endpoint) | 1 | 1 |
| [`feature-currency-issue`](#550-feature-currency-issue-5-endpoints) | 5 | 3 |
| [`feature-deposit-account-profit`](#551-feature-deposit-account-profit-1-endpoint) | 1 | 1 |
| [`feature-deposit-account-showcase`](#552-feature-deposit-account-showcase-2-endpoints) | 2 | 1 |
| [`feature-dfa-base`](#553-feature-dfa-base-3-endpoints) | 3 | 3 |
| [`feature-dfa-details`](#554-feature-dfa-details-7-endpoints) | 7 | 1 |
| [`feature-dfa-portfolio`](#555-feature-dfa-portfolio-1-endpoint) | 1 | 1 |
| [`feature-dfa-showcase`](#556-feature-dfa-showcase-1-endpoint) | 1 | 1 |
| [`feature-digital-profile`](#557-feature-digital-profile-1-endpoint) | 1 | 1 |
| [`feature-dw-operation-history`](#558-feature-dw-operation-history-5-endpoints) | 5 | 1 |
| [`feature-ebs`](#559-feature-ebs-4-endpoints) | 4 | 2 |
| [`feature-electrictrains-data`](#560-feature-electrictrains-data-2-endpoints) | 2 | 1 |
| [`feature-epaa-session-controller`](#561-feature-epaa-session-controller-1-endpoint) | 1 | 1 |
| [`feature-featuretoggles-update`](#562-feature-featuretoggles-update-2-endpoints) | 2 | 2 |
| [`feature-force-update`](#563-feature-force-update-1-endpoint) | 1 | 1 |
| [`feature-garage`](#564-feature-garage-2-endpoints) | 2 | 1 |
| [`feature-gazprom-bonus`](#565-feature-gazprom-bonus-17-endpoints) | 17 | 3 |
| [`feature-gazprom-bonus-base`](#566-feature-gazprom-bonus-base-1-endpoint) | 1 | 1 |
| [`feature-generator-authorization`](#567-feature-generator-authorization-1-endpoint) | 1 | 1 |
| [`feature-gid-consents`](#568-feature-gid-consents-1-endpoint) | 1 | 1 |
| [`feature-gid-consents-change`](#569-feature-gid-consents-change-1-endpoint) | 1 | 1 |
| [`feature-gid-to-partner`](#570-feature-gid-to-partner-1-endpoint) | 1 | 1 |
| [`feature-gpb-mobile`](#571-feature-gpb-mobile-16-endpoints) | 16 | 4 |
| [`feature-gpb-pay`](#572-feature-gpb-pay-3-endpoints) | 3 | 2 |
| [`feature-gpb-pay-payment`](#573-feature-gpb-pay-payment-3-endpoints) | 3 | 2 |
| [`feature-gpbi-details`](#574-feature-gpbi-details-1-endpoint) | 1 | 1 |
| [`feature-health-services-medical`](#575-feature-health-services-medical-4-endpoints) | 4 | 2 |
| [`feature-help`](#576-feature-help-1-endpoint) | 1 | 1 |
| [`feature-insurance-service-my-products`](#577-feature-insurance-service-my-products-2-endpoints) | 2 | 1 |
| [`feature-insurance-service-products`](#578-feature-insurance-service-products-4-endpoints) | 4 | 2 |
| [`feature-investments`](#579-feature-investments-6-endpoints) | 6 | 1 |
| [`feature-login`](#580-feature-login-1-endpoint) | 1 | 1 |
| [`feature-logout`](#581-feature-logout-1-endpoint) | 1 | 1 |
| [`feature-mortgage-application`](#582-feature-mortgage-application-11-endpoints) | 11 | 2 |
| [`feature-mortgage-escrow`](#583-feature-mortgage-escrow-1-endpoint) | 1 | 1 |
| [`feature-mortgage-insurance`](#584-feature-mortgage-insurance-11-endpoints) | 11 | 1 |
| [`feature-mortgage-services`](#585-feature-mortgage-services-2-endpoints) | 2 | 1 |
| [`feature-my-finance`](#586-feature-my-finance-4-endpoints) | 4 | 1 |
| [`feature-my-finance-detail`](#587-feature-my-finance-detail-2-endpoints) | 2 | 2 |
| [`feature-nbo`](#588-feature-nbo-2-endpoints) | 2 | 1 |
| [`feature-notification-center`](#589-feature-notification-center-5-endpoints) | 5 | 1 |
| [`feature-notifications`](#590-feature-notifications-2-endpoints) | 2 | 1 |
| [`feature-notifications-tariff`](#591-feature-notifications-tariff-1-endpoint) | 1 | 1 |
| [`feature-offices`](#592-feature-offices-12-endpoints) | 12 | 7 |
| [`feature-omni-son`](#593-feature-omni-son-2-endpoints) | 2 | 1 |
| [`feature-onboarding`](#594-feature-onboarding-3-endpoints) | 3 | 2 |
| [`feature-openapi-cards`](#595-feature-openapi-cards-1-endpoint) | 1 | 1 |
| [`feature-openapi-consent-management`](#596-feature-openapi-consent-management-4-endpoints) | 4 | 2 |
| [`feature-openapi-consumer`](#597-feature-openapi-consumer-4-endpoints) | 4 | 1 |
| [`feature-openapi-info`](#598-feature-openapi-info-1-endpoint) | 1 | 1 |
| [`feature-openapi-operation-history-api`](#599-feature-openapi-operation-history-api-1-endpoint) | 1 | 1 |
| [`feature-openapi-operation-info-api`](#5100-feature-openapi-operation-info-api-1-endpoint) | 1 | 1 |
| [`feature-openapi-provider`](#5101-feature-openapi-provider-4-endpoints) | 4 | 1 |
| [`feature-openapi-sign-documents`](#5102-feature-openapi-sign-documents-3-endpoints) | 3 | 1 |
| [`feature-operation-history-api`](#5103-feature-operation-history-api-14-endpoints) | 14 | 2 |
| [`feature-operation-suspension`](#5104-feature-operation-suspension-1-endpoint) | 1 | 1 |
| [`feature-order-credit`](#5105-feature-order-credit-8-endpoints) | 8 | 1 |
| [`feature-order-report`](#5106-feature-order-report-4-endpoints) | 4 | 3 |
| [`feature-osago`](#5107-feature-osago-6-endpoints) | 6 | 1 |
| [`feature-payment-mobile-api`](#5108-feature-payment-mobile-api-1-endpoint) | 1 | 1 |
| [`feature-payment-uin-api`](#5109-feature-payment-uin-api-1-endpoint) | 1 | 1 |
| [`feature-payments`](#5110-feature-payments-6-endpoints) | 6 | 2 |
| [`feature-pension-transfer`](#5111-feature-pension-transfer-1-endpoint) | 1 | 1 |
| [`feature-personal-financial-manager-api`](#5112-feature-personal-financial-manager-api-20-endpoints) | 20 | 2 |
| [`feature-point-loyalty-history`](#5113-feature-point-loyalty-history-3-endpoints) | 3 | 2 |
| [`feature-point-loyalty-v2-base`](#5114-feature-point-loyalty-v2-base-6-endpoints) | 6 | 5 |
| [`feature-point-loyalty-v2-cashback-category`](#5115-feature-point-loyalty-v2-cashback-category-2-endpoints) | 2 | 1 |
| [`feature-point-loyalty-v2-levels`](#5116-feature-point-loyalty-v2-levels-3-endpoints) | 3 | 2 |
| [`feature-point-loyalty-v2-levels-info`](#5117-feature-point-loyalty-v2-levels-info-1-endpoint) | 1 | 1 |
| [`feature-point-loyalty-v2-main`](#5118-feature-point-loyalty-v2-main-2-endpoints) | 2 | 2 |
| [`feature-premium`](#5119-feature-premium-6-endpoints) | 6 | 4 |
| [`feature-premium-fin-plan`](#5120-feature-premium-fin-plan-3-endpoints) | 3 | 1 |
| [`feature-premium-manager`](#5121-feature-premium-manager-2-endpoints) | 2 | 1 |
| [`feature-premium-offers`](#5122-feature-premium-offers-4-endpoints) | 4 | 1 |
| [`feature-private-investments`](#5123-feature-private-investments-4-endpoints) | 4 | 1 |
| [`feature-private-service-package`](#5124-feature-private-service-package-3-endpoints) | 3 | 2 |
| [`feature-product-card`](#5125-feature-product-card-16-endpoints) | 16 | 1 |
| [`feature-product-card-reissue-api`](#5126-feature-product-card-reissue-api-2-endpoints) | 2 | 1 |
| [`feature-product-cards`](#5127-feature-product-cards-2-endpoints) | 2 | 2 |
| [`feature-product-credit-early-repayments`](#5128-feature-product-credit-early-repayments-1-endpoint) | 1 | 1 |
| [`feature-product-credit-overdue-debt`](#5129-feature-product-credit-overdue-debt-2-endpoints) | 2 | 1 |
| [`feature-product-credit-schedule-payment`](#5130-feature-product-credit-schedule-payment-1-endpoint) | 1 | 1 |
| [`feature-product-deposit-account`](#5131-feature-product-deposit-account-1-endpoint) | 1 | 1 |
| [`feature-products`](#5132-feature-products-1-endpoint) | 1 | 1 |
| [`feature-products-api`](#5133-feature-products-api-18-endpoints) | 18 | 7 |
| [`feature-profile`](#5134-feature-profile-1-endpoint) | 1 | 1 |
| [`feature-promotion`](#5135-feature-promotion-2-endpoints) | 2 | 1 |
| [`feature-qr`](#5136-feature-qr-2-endpoints) | 2 | 1 |
| [`feature-qr-scanner`](#5137-feature-qr-scanner-2-endpoints) | 2 | 1 |
| [`feature-realty-loan-credit`](#5138-feature-realty-loan-credit-4-endpoints) | 4 | 1 |
| [`feature-recovery-notification`](#5139-feature-recovery-notification-1-endpoint) | 1 | 1 |
| [`feature-referral-program`](#5140-feature-referral-program-4-endpoints) | 4 | 1 |
| [`feature-safe-deal`](#5141-feature-safe-deal-2-endpoints) | 2 | 2 |
| [`feature-salary-card`](#5142-feature-salary-card-1-endpoint) | 1 | 1 |
| [`feature-salary-now`](#5143-feature-salary-now-5-endpoints) | 5 | 4 |
| [`feature-search-address`](#5144-feature-search-address-1-endpoint) | 1 | 1 |
| [`feature-self-employed`](#5145-feature-self-employed-1-endpoint) | 1 | 1 |
| [`feature-settings`](#5146-feature-settings-2-endpoints) | 2 | 1 |
| [`feature-settings-api`](#5147-feature-settings-api-1-endpoint) | 1 | 1 |
| [`feature-shortlinks`](#5148-feature-shortlinks-1-endpoint) | 1 | 1 |
| [`feature-signing-documents`](#5149-feature-signing-documents-4-endpoints) | 4 | 1 |
| [`feature-simple-electronic-signature`](#5150-feature-simple-electronic-signature-3-endpoints) | 3 | 2 |
| [`feature-slides`](#5151-feature-slides-4-endpoints) | 4 | 1 |
| [`feature-smft`](#5152-feature-smft-1-endpoint) | 1 | 1 |
| [`feature-storefront`](#5153-feature-storefront-4-endpoints) | 4 | 3 |
| [`feature-survey-remote-source`](#5154-feature-survey-remote-source-2-endpoints) | 2 | 1 |
| [`feature-surveys-section`](#5155-feature-surveys-section-3-endpoints) | 3 | 1 |
| [`feature-sweet-card`](#5156-feature-sweet-card-1-endpoint) | 1 | 1 |
| [`feature-sync-settings`](#5157-feature-sync-settings-2-endpoints) | 2 | 1 |
| [`feature-transfer-c2b-subscribes`](#5158-feature-transfer-c2b-subscribes-1-endpoint) | 1 | 1 |
| [`feature-transfer-individual-details`](#5159-feature-transfer-individual-details-1-endpoint) | 1 | 1 |
| [`feature-transfer-me2me`](#5160-feature-transfer-me2me-1-endpoint) | 1 | 1 |
| [`feature-transfers-setting`](#5161-feature-transfers-setting-2-endpoints) | 2 | 2 |
| [`feature-update`](#5162-feature-update-1-endpoint) | 1 | 1 |
| [`feature-user-biometrics`](#5163-feature-user-biometrics-1-endpoint) | 1 | 1 |
| [`feature-voluntary-insurance`](#5164-feature-voluntary-insurance-1-endpoint) | 1 | 1 |
| [`feature-webview`](#5165-feature-webview-1-endpoint) | 1 | 1 |
| [`storefront-blocks`](#5166-storefront-blocks-1-endpoint) | 1 | 1 |
| [`transfer-core-api`](#5167-transfer-core-api-5-endpoints) | 5 | 1 |
| [`other`](#5168-other-6-endpoints) | 6 | 5 |

### 5.1 `base-accruals` (4 endpoints)

#### `LG2wc420LJxm4Gq`

*Source:* `ru/gazprombank/android/mobilebank/LG2wc420LJxm4Gq.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-oks-information/api/v1/client/subscription/list` | header: `x-widget-id` (`String`)<br>body: `baseRequest` (`BaseRequest<eLOObESCsup1mgxlSVNUlC6>`) | `BaseResponse<yIuGP7sVlzsYDvcqEKeX3K9iV>` |
| POST | `omni-oks-information/api/v1/client/subscription/list` | header: `x-widget-id` (`String`)<br>body: `baseRequest` (`BaseRequest<IJDKRUK7ucl3>`) | `BaseResponse<QYQ0i7FgUDlVvzAAfrlmqMyipBR>` |

#### `uM0FnORi7RI7XJWYseM`

*Source:* `ru/gazprombank/android/mobilebank/uM0FnORi7RI7XJWYseM.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/media/mobile/file/default/paymentsGarageContent/paymentsGarageContent.json` | - | `BaseResponse<KgEkttPpYRWONCUQJ7mu>` |
| GET | `/media/mobile/file/default/homeContent/homeContent.json` | - | `BaseResponse<KgEkttPpYRWONCUQJ7mu>` |

### 5.2 `base-auth` (1 endpoint)

#### `nsEkc10GGbdi`

*Source:* `ru/gazprombank/android/mobilebank/nsEkc10GGbdi.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `passport/gpb/authenticate` | query: `realm` (`String`)<br>query: `authIndexType` (`String`)<br>query: `authIndexValue` (`String`)<br>header-map: `Map<String, String>`<br>body: `twnq5dgxecg` (`tWnq5dGXeCg`) | `BaseResponse<wcKOuAthOHD>` |

### 5.3 `base-payment-transfer` (4 endpoints)

#### `PaymentTransferApi`

*Source:* `com/gazprombank/mobile/bank/base_payment_transfer/data/api/PaymentTransferApi.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-operation/api/v1/scenario/check/payments` | header: `In-App-Request-Cooldown` (`boolean`)<br>body: `baseRequest` (`BaseRequest<CheckRequestData>`) | `BaseResponse<CheckResponseData>` |
| POST | `omni-operation/api/v1/scenario/execute/{type}` | path: `type` (`String`)<br>header: `GPB-sign` (`String`)<br>body: `baseRequest` (`BaseRequest<ExecuteRequestData>`) | `BaseResponse<ExecuteResponseData>` |
| POST | `omni-operation/api/v1/scenario/print` | body: `baseRequest` (`BaseRequest<PrintRequestData>`) | `ResponseBody` |
| POST | `omni-operation/api/v1/scenario/selected` | header: `In-App-Request-Cooldown` (`boolean`)<br>body: `baseRequest` (`BaseRequest<SelectedRequestData>`) | `BaseResponse<SelectedResponseData>` |

### 5.4 `base-transfer-payment-ui-features` (1 endpoint)

#### `yt4`

*Source:* `ru/gazprombank/android/mobilebank/yt4.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | *(dynamic URL)* | url: dynamic (`@Url`) | `ResponseBody` |

### 5.5 `base-transport-cards` (1 endpoint)

#### `ERdqJQ0GsvvfqTpmf8RZ`

*Source:* `ru/gazprombank/android/mobilebank/ERdqJQ0GsvvfqTpmf8RZ.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-oks-info-transfer/api/v1/client/settings/list` | body: `baseRequest` (`BaseRequest<zug0>`) | `BaseResponse<avg0>` |

### 5.6 `base-user` (1 endpoint)

#### `d3i0`

*Source:* `ru/gazprombank/android/mobilebank/d3i0.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-oks-information/api/v1/client/personal/info` | body: `r3i0Var` (`r3i0`) | `BaseResponse<s3i0>` |

### 5.7 `core` (2 endpoints)

#### `DwPersonalDataApi`

*Source:* `ru/gazprombank/mobile/digital_ruble/core/network/DwPersonalDataApi.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-cifrub-information/api/v2/client/cifrub/info` | body: `baseRequest` (`BaseRequest<DwPersonalDataRequest>`) | `BaseResponse<DwPersonalDataResponse>` |

#### `dkoAh89rZn6Gb1d1ZthMNBUJ4N`

*Source:* `ru/gazprombank/android/mobilebank/dkoAh89rZn6Gb1d1ZthMNBUJ4N.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-cifrub-information/api/v2/client/cifrub/info/base` | body: `baseRequest` (`BaseRequest<DigitalRubleInfoRequest>`) | `BaseResponse<DigitalRubleInfoResponse>` |

### 5.8 `core-chat` (2 endpoints)

#### `vxc0`

*Source:* `ru/gazprombank/android/mobilebank/vxc0.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `media/mb/json/default/chatQuickMessages_v2/chatQuickMessages_v2.json` | - | `ayc0` |
| GET | `media/mb/json/default/preloginChatQuickMessages_v2/preloginChatQuickMessages_v2.json` | - | `ayc0` |

### 5.9 `feature-accept-docs` (6 endpoints)

#### `SignatureAcceptApi`

*Source:* `ru/gazprombank/mobile/bank/digital_ruble/feature_accept_docs/network/SignatureAcceptApi.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-operation/api/v1/scenario/execute/digital-ruble` | header: `GPB-sign` (`String`)<br>body: `baseRequest` (`BaseRequest<AcceptSignatureRequest>`) | `BaseResponse<AcceptSignatureResponse>` |
| POST | `omni-digital-sign/api/v1/sign/apply` | header: `GPB-sign` (`String`)<br>body: `baseRequest` (`BaseRequest<AcceptSignatureRequest>`) | `BaseResponse<String>` |
| POST | `omni-operation/api/v1/scenario/comeback` | body: `baseRequest` (`BaseRequest<ComebackRequestData>`) | `BaseResponse<ComebackResponseData>` |
| POST | `omni-operation/api/v1/scenario/execute/digital-ruble` | header: `GPB-sign` (`String`)<br>body: `baseRequest` (`BaseRequest<AcceptSignatureRequest>`) | `BaseResponse<ComebackResponseData>` |

#### `SignatureAcceptUrlApi`

*Source:* `ru/gazprombank/mobile/bank/digital_ruble/feature_accept_docs/network/SignatureAcceptUrlApi.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | *(dynamic URL)* | body: `baseRequest` (`BaseRequest<InitSignRequest>`)<br>url: dynamic (`@Url`) | `BaseResponse<String>` |
| POST | *(dynamic URL)* | body: `baseRequest` (`BaseRequest<ViewContractRequest>`)<br>url: dynamic (`@Url`) | `ResponseBody` |

### 5.10 `feature-account-deposit-requisites` (1 endpoint)

#### `v3CMhhBqAJgYG7Vj`

*Source:* `ru/gazprombank/android/mobilebank/v3CMhhBqAJgYG7Vj.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `media/default/json/default/bonusBanners/bonusBanners.json` | - | `N4iEtEL7opMTfirZgxgUBtAmZ8` |

### 5.11 `feature-amc-products` (16 endpoints)

#### `y8g`

*Source:* `ru/gazprombank/android/mobilebank/y8g.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-investments-products/api/v1/invests/products-mc/details` | body: `baseRequest` (`BaseRequest<py6>`) | `BaseResponse<qy6>` |
| POST | `omni-investments-products/api/v1/invests/products-mc` | body: `baseRequest` (`BaseRequest<ty6>`) | `BaseResponse<uy6>` |
| POST | `omni-investments-products/api/v1/invests/products` | body: `baseRequest` (`BaseRequest<hy6>`) | `BaseResponse<iy6>` |
| POST | `omni-investments-products/api/v1/invests/products/promo-info` | body: `baseRequest` (`BaseRequest<zz6>`) | `BaseResponse<a07>` |

#### `oxv`

*Source:* `ru/gazprombank/android/mobilebank/oxv.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/media/default/json/default/PDSShowcase/PDSShowcase.json` | - | `yxv` |
| GET | *(dynamic URL)* | url: dynamic (`@Url`) | `BaseResponse<xz6>` |
| GET | `media/default/json/default/PDSShowcase_v2/PDSShowcase_v2.json` | - | `BaseResponse<cyv>` |

#### `HJIExF2hodJwDDpbsCBp6VZ9RSsB8`

*Source:* `ru/gazprombank/android/mobilebank/HJIExF2hodJwDDpbsCBp6VZ9RSsB8.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/media/default/json/default/DFAShowcase/DFAShowcase.json` | - | `BaseResponse<hs6taGQ6z3z4IBqA9ekAczbLcazl>` |
| GET | `/media/default/json/default/DFAShowcase_v2/DFAShowcase_v2.json` | - | `BaseResponse<hs6taGQ6z3z4IBqA9ekAczbLcazl>` |

#### `i810`

*Source:* `ru/gazprombank/android/mobilebank/i810.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/media/mobile/json/default/{productId}/{productId}.json` | path: `productId` (`String`) | `BaseResponse<xz6>` |
| GET | *(dynamic URL)* | url: dynamic (`@Url`) | `BaseResponse<xz6>` |

#### `rtv`

*Source:* `ru/gazprombank/android/mobilebank/rtv.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/media/mobile/json/default/pds_calculator/pds_calculator.json` | - | `BaseResponse<xz6>` |
| GET | `/media/mobile/json/default/pds_calculator_info/pds_calculator_info.json` | - | `BaseResponse<xz6>` |

#### `Y8afG1CMLBeTGFIcXXCi`

*Source:* `ru/gazprombank/android/mobilebank/Y8afG1CMLBeTGFIcXXCi.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-oks-information/api/v2/client/personal/info` | body: `baseRequest` (`BaseRequest<bd3>`) | `BaseResponse<z8w>` |

#### `dkp`

*Source:* `ru/gazprombank/android/mobilebank/dkp.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/media/mobile/json/default/nszh_calculator/nszh_calculator.json` | - | `BaseResponse<xz6>` |

#### `wx40`

*Source:* `ru/gazprombank/android/mobilebank/wx40.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-investments-information/api/v1/esfl/client` | body: `baseRequest` (`BaseRequest<zx40>`) | `BaseResponse<ay40>` |

### 5.12 `feature-app-search-data` (10 endpoints)

#### `eWRTwXT2qDKlJILB`

*Source:* `ru/gazprombank/android/mobilebank/eWRTwXT2qDKlJILB.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-client-search/api/v1/search` | body: `baseRequest` (`BaseRequest<qz70>`) | `BaseResponse<b080>` |
| POST | `omni-client-search/api/v2/search` | body: `baseRequest` (`BaseRequest<qz70>`) | `BaseResponse<vz70>` |
| POST | `omni-client-search/api/v2/init` | body: `ex70Var` (`ex70`) | `BaseResponse<SearchInitialResponse>` |

#### `qSKAa4PqM9mbK0l`

*Source:* `ru/gazprombank/android/mobilebank/qSKAa4PqM9mbK0l.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/omni-assistant/api/v1/end` | body: `baseRequest` (`BaseRequest<tr70>`) | `BaseResponse<U4Bz6SU43U8YKVfR47xsANSAs>` |
| POST | `/omni-assistant/api/v1/next` | body: `baseRequest` (`BaseRequest<tr70>`) | `BaseResponse<ur70>` |
| POST | `/omni-assistant/api/v1/send` | body: `baseRequest` (`BaseRequest<tr70>`) | `BaseResponse<ur70>` |

#### `TV0FEfBBLzdEo98QnOa`

*Source:* `ru/gazprombank/android/mobilebank/TV0FEfBBLzdEo98QnOa.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/omni-client-search/api/v1/user-click` | body: `baseRequest` (`BaseRequest<a1i0>`) | `BaseResponse<U4Bz6SU43U8YKVfR47xsANSAs>` |

#### `tGAqf0qZPhpV5AIh`

*Source:* `ru/gazprombank/android/mobilebank/tGAqf0qZPhpV5AIh.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/media/mb/json/default/search_quick_tips/search_quick_tips.json` | - | `pg5` |

#### `uAzOl9ii1m8q6`

*Source:* `ru/gazprombank/android/mobilebank/uAzOl9ii1m8q6.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-operation/api/v1/scenario/selected` | body: `baseRequest` (`BaseRequest<teNa2rgpDO>`) | `BaseResponse<IDUSinvdOCiQN3HAwMw7KCGWXk>` |

#### `uh3lVvpT5K1I6vvH`

*Source:* `ru/gazprombank/android/mobilebank/uh3lVvpT5K1I6vvH.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `media/ib/json/default/ib-search-suggests/ib-search-suggests.json` | - | `s280` |

### 5.13 `feature-arrests-and-penalties` (1 endpoint)

#### `osFO3dEHLR4GXEFflaCm7A`

*Source:* `ru/gazprombank/android/mobilebank/osFO3dEHLR4GXEFflaCm7A.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-information-arrest/api/v1/client/arrest/info` | body: `baseRequest` (`BaseRequest<nipmNmlHMMHrURXDX>`) | `BaseResponse<EaV3fA9Mr6>` |

### 5.14 `feature-auth-qr` (2 endpoints)

#### `ErRyN3dpo0wM15r5vb619D`

*Source:* `ru/gazprombank/android/mobilebank/ErRyN3dpo0wM15r5vb619D.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `passport/gpb/authenticate?realm=/b2c/person&authindextype=service&authIndexValue=mb_qr` | body: `metaRequest` (`MetaRequest`) | `BaseResponse<zSFv45y92IaCvb9rFLVGt6Xk1y8>` |
| POST | `passport/gpb/authenticate?realm=/b2c/person&authindextype=service&authIndexValue=mb_qr` | header: `authId` (`String`)<br>body: `baseRequest` (`BaseRequest<LzjLTVRtid>`) | `BaseResponse<Object>` |

### 5.15 `feature-auth-status` (1 endpoint)

#### `C23MnjIjfLrZtk3xk8y00TLOej7k`

*Source:* `ru/gazprombank/android/mobilebank/C23MnjIjfLrZtk3xk8y00TLOej7k.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `tools/ip` | - | `d4i0` |

### 5.16 `feature-autotransaction` (3 endpoints)

#### `IDwAutoTranListApi`

*Source:* `ru/gazprombank/mobile/bank/digital_ruble/feature_autotransaction/data/network/IDwAutoTranListApi.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-cifrub-information/api/v1/client/cifrub/set/details` | body: `baseRequest` (`BaseRequest<AutoTranDetailsRequest>`) | `BaseResponse<AutoTranDetailsData>` |
| POST | `omni-cifrub-information/api/v1/client/cifrub/order/info` | body: `baseRequest` (`BaseRequest<AutoTranListRequestData>`) | `BaseResponse<DwCbdcResponse>` |
| POST | `omni-cifrub-information/api/v1/client/cifrub/set/list` | body: `baseRequest` (`BaseRequest<FinishedAutoTranListRequestData>`) | `BaseResponse<FinishedAutoTranResponse>` |

### 5.17 `feature-bank-services-widget` (1 endpoint)

#### `ynnqLyrkZGJG7A70Od1AHDh6`

*Source:* `ru/gazprombank/android/mobilebank/ynnqLyrkZGJG7A70Od1AHDh6.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | *(dynamic URL)* | url: dynamic (`@Url`) | `BaseResponse<List<SPyRhu6r9lu3mmh1oT>>` |

### 5.18 `feature-banking-documents` (2 endpoints)

#### `ixdvZ5hswyGn`

*Source:* `ru/gazprombank/android/mobilebank/ixdvZ5hswyGn.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | *(dynamic URL)* | url: dynamic (`@Url`) | `ResponseBody` |

#### `mj`

*Source:* `ru/gazprombank/android/mobilebank/mj.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `rest/document/list` | query-map: `Map<String, String>` | `ql` |

### 5.19 `feature-bar-issue` (4 endpoints)

#### `U5UToPmgogd9drzQEPmQmeGsu`

*Source:* `ru/gazprombank/android/mobilebank/U5UToPmgogd9drzQEPmQmeGsu.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-operation/api/v1/scenario/selected` | body: `baseRequest` (`BaseRequest<SelectedRequestData>`) | `BaseResponse<Lbn6V0wJEG7U5>` |
| POST | `omni-operation/api/v1/scenario/execute/invests` | body: `baseRequest` (`BaseRequest<ExecuteRequestData>`) | `BaseResponse<jW8IBUSuqJuDlwSTBHrU>` |
| POST | `omni-operation/api/v1/scenario/check/invests` | body: `baseRequest` (`BaseRequest<CheckRequestData>`) | `BaseResponse<z04JZwTnKaS4VWySbiQaerUs0n>` |

#### `vwp`

*Source:* `ru/gazprombank/android/mobilebank/vwp.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/media/ds/file/default/officeListMetalIngot/officeListMetalIngot.json` | - | `BaseResponse<List<g1j>>` |

### 5.20 `feature-bind-devices` (3 endpoints)

#### `IFLHUHXSBvK`

*Source:* `ru/gazprombank/android/mobilebank/IFLHUHXSBvK.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-oauth/passport/adapter/oauth2/revoke` | query: `realm` (`String`)<br>body: `baseRequest` (`BaseRequest<bd3>`) | `BaseResponse<Object>` |
| POST | `omni-oauth/passport/adapter/oauth2/tokens` | query: `realm` (`String`)<br>body: `baseRequest` (`BaseRequest<bd3>`) | `BaseResponse<List<mxDcsAk7RhgMrwo1QghrY>>` |
| POST | `omni-oauth/passport/adapter/oauth2/revoke` | query: `realm` (`String`)<br>body: `baseRequest` (`BaseRequest<udh0>`) | `BaseResponse<Object>` |

### 5.21 `feature-bio-acquiring-face-pay` (7 endpoints)

#### `LTzN4i9whcij43PD`

*Source:* `ru/gazprombank/android/mobilebank/LTzN4i9whcij43PD.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | *(dynamic URL)* | url: dynamic (`@Url`) | `hnlNxbElpm9` |
| GET | *(dynamic URL)* | url: dynamic (`@Url`) | `gxOktoDEIa` |
| GET | *(dynamic URL)* | url: dynamic (`@Url`) | `AcG7ciomG8CNMLCt6AmPjjZZk` |
| GET | *(dynamic URL)* | url: dynamic (`@Url`) | `scbpTdjv5c8pwzlDsiK` |
| GET | *(dynamic URL)* | url: dynamic (`@Url`) | `Ug1OCSvUpgWNb02KfP` |

#### `CoOiclKlgaD6u`

*Source:* `ru/gazprombank/android/mobilebank/CoOiclKlgaD6u.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-operation/api/v1/scenario/selected` | body: `baseRequest` (`BaseRequest<DL77oXpcd5fo9Xpzq>`) | `BaseResponse<ZE6Ien2sDT2rZCYM7k7jYszm>` |
| POST | `omni-information-bioacquiring/api/v1/client/bioacquiring/status` | body: `baseRequest` (`BaseRequest<bd3>`) | `BaseResponse<GOF1vJd13p16x16XQKoB>` |

### 5.22 `feature-bot-download` (6 endpoints)

#### `uLVb17wracV4c99G`

*Source:* `ru/gazprombank/android/mobilebank/uLVb17wracV4c99G.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-operation/api/v1/scenario/{type}/{location}` | path: `type` (`String`)<br>path: `location` (`String`)<br>body: `baseRequest` (`BaseRequest<n04>`) | `BaseResponse<Object>` |
| POST | `/omni-oks-loan-adapter/api/v1/order/check-documents` | body: `baseRequest` (`BaseRequest<ol>`) | `BaseResponse<ll>` |
| POST | `omni-operation/api/v1/scenario/load` | body: `baseRequest` (`BaseRequest<pr>`) | `BaseResponse<mr>` |
| POST | `/omni-oks-loan-adapter/api/v1/application/check-draft` | body: `baseRequest` (`BaseRequest<ScenarioId>`) | `BaseResponse<CqaF3xQANoHwfNMkIOUOmsDmF0b>` |
| POST | `adapter-oks-will/api/v1/file/delete?meta_channel=mobile` | part: `part` (`MultipartBody.Part`)<br>part: `part2` (`MultipartBody.Part`)<br>part: `part3` (`MultipartBody.Part`)<br>[multipart] | `BaseResponse<Object>` |
| POST | `adapter-oks-will/api/v1/file/upload?meta_channel=mobile` | part: `part` (`MultipartBody.Part`)<br>part: `part2` (`MultipartBody.Part`)<br>part: `part3` (`MultipartBody.Part`)<br>part: `part4` (`MultipartBody.Part`)<br>part: `part5` (`MultipartBody.Part`)<br>part: `part6` (`MultipartBody.Part`)<br>part: `part7` (`MultipartBody.Part`)<br>[multipart] | `BaseResponse<Object>` |

### 5.23 `feature-by-phone-transfer` (1 endpoint)

#### `hie`

*Source:* `ru/gazprombank/android/mobilebank/hie.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-scenario/api/v1/scenario/identify` | body: `baseRequest` (`BaseRequest<bd3>`) | `BaseResponse<BanksBinResponseScenarios>` |

### 5.24 `feature-callback` (1 endpoint)

#### `f1b`

*Source:* `ru/gazprombank/android/mobilebank/f1b.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-one-step-will/api/v1/will/preclaim/create` | body: `baseRequest` (`BaseRequest<t4z>`) | `BaseResponse<z4z>` |

### 5.25 `feature-callback-order` (1 endpoint)

#### `RqkOhEq1bJADOuxzIwo`

*Source:* `ru/gazprombank/android/mobilebank/RqkOhEq1bJADOuxzIwo.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-telemarketing-callback/api/v1/client/createTask` | body: `baseRequest` (`BaseRequest<ANEZAFBwiCwoo>`) | `BaseResponse<Unit>` |

### 5.26 `feature-card-details-debit-card-tariff` (2 endpoints)

#### `FTufWFGJuyK`

*Source:* `ru/gazprombank/android/mobilebank/FTufWFGJuyK.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/media/mobile/json/card/cardDefaultSettings/cardDefaultSettings.json` | - | `BaseResponse<bx6Q4AdWOCiRAz7w>` |

#### `tj90`

*Source:* `ru/gazprombank/android/mobilebank/tj90.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-information-product-catalog/api/v1/products/service_rate` | body: `baseRequest` (`BaseRequest<nk90>`) | `BaseResponse<pk90>` |

### 5.27 `feature-card-insurence` (5 endpoints)

#### `ajf`

*Source:* `ru/gazprombank/android/mobilebank/ajf.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-information-insurance/api/v1/client/insurance/list` | body: `baseRequest` (`BaseRequest<bd3>`) | `BaseResponse<smf>` |
| POST | `omni-information-insurance/api/v1/client/insurance/detail` | body: `baseRequest` (`BaseRequest<hkf>`) | `BaseResponse<ikf>` |
| POST | `omni-information-insurance/api/v1/insurance/tariff/list` | body: `baseRequest` (`BaseRequest<kbe0>`) | `BaseResponse<lbe0>` |

#### `knf`

*Source:* `ru/gazprombank/android/mobilebank/knf.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/media/mobile/json/product_insurance/insuranceOrder/insuranceOrder.json` | - | `BaseResponse<jof>` |
| GET | `/media/mobile/json/product_insurance/insuranceDetailFAQ/insuranceDetailFAQ.json` | - | `BaseResponse<ekf>` |

### 5.28 `feature-card-mir-pay` (1 endpoint)

#### `hj3`

*Source:* `ru/gazprombank/android/mobilebank/hj3.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-oks-inapp/api/v1/tokenization/data` | body: `baseRequest` (`BaseRequest<ij3>`) | `BaseResponse<jj3>` |

### 5.29 `feature-card-offers` (4 endpoints)

#### `pj10`

*Source:* `ru/gazprombank/android/mobilebank/pj10.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-information-product-catalog/api/v1/products` | body: `baseRequest` (`BaseRequest<tj10>`) | `BaseResponse<uj10>` |
| POST | `omni-information-product-catalog/api/v1/products` | body: `baseRequest` (`BaseRequest<tj10>`) | `BaseResponse<uj10>` |
| POST | `omni-information-product-catalog/api/v1/products` | body: `baseRequest` (`BaseRequest<tj10>`) | `BaseResponse<uj10>` |

#### `trp`

*Source:* `ru/gazprombank/android/mobilebank/trp.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-information-product-catalog/api/v1/cart/offer/add` | body: `baseRequest` (`BaseRequest<mjGFCJ6Izhpel>`) | `BaseResponse<dNaRZGfGRmjo1>` |

### 5.30 `feature-card-order` (3 endpoints)

#### `b4b`

*Source:* `ru/gazprombank/android/mobilebank/b4b.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-information-order/api/v1/client/order/debit-card/info/dbo` | body: `baseRequest` (`BaseRequest<his>`) | `BaseResponse<kis>` |
| POST | `omni-information-order/api/v1/client/order/debit-card/list/dbo` | body: `baseRequest` (`BaseRequest<lis>`) | `BaseResponse<mis>` |

#### `d4b`

*Source:* `ru/gazprombank/android/mobilebank/d4b.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/media/ds/json/card/applicationDebitCard/applicationDebitCard.json` | - | `BaseResponse<Xn2K9io56TT9tdtE8PPjEJGLRZ8v>` |

### 5.31 `feature-card-tokenization` (6 endpoints)

#### `qo8`

*Source:* `ru/gazprombank/android/mobilebank/qo8.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-oks-mbgpb-wallet/api/v1/card/encrypt` | body: `baseRequest` (`BaseRequest<ZvDpXucy7EXnwrbF31P1qyjED98M>`) | `BaseResponse<AEGf2ktxZjOEs1xSAiVowBLHMTT0k>` |
| POST | `omni-oks-mbgpb-wallet/api/v1/app/registration` | body: `baseRequest` (`BaseRequest<o650>`) | `BaseResponse<p650>` |
| POST | `omni-oks-mbgpb-wallet/api/v1/card/token/info` | body: `baseRequest` (`BaseRequest<uLuXVRK8S9avfWiDGiqQh1hCEF>`) | `BaseResponse<Object>` |
| POST | `omni-oks-mbgpb-wallet/api/v1/messages/receiving` | body: `baseRequest` (`BaseRequest<qnl>`) | `BaseResponse<List<rnl>>` |
| POST | `omni-oks-mbgpb-wallet/api/v1/messages/accepted` | body: `baseRequest` (`BaseRequest<gjl>`) | `BaseResponse<Object>` |
| POST | `omni-oks-mbgpb-wallet/api/v1/token/status/change` | body: `baseRequest` (`BaseRequest<TokenStatusChanging$Request>`) | `BaseResponse<Object>` |

### 5.32 `feature-cards-change-loyalty-program` (1 endpoint)

#### `voj`

*Source:* `ru/gazprombank/android/mobilebank/voj.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-oks-loyalty/api/v1/client/order/loyalty/info` | body: `baseRequest` (`BaseRequest<loj>`) | `BaseResponse<npj>` |

### 5.33 `feature-cash-order` (2 endpoints)

#### `VWNmoQ31RLfMyu6yjmfjSDGd11`

*Source:* `ru/gazprombank/android/mobilebank/VWNmoQ31RLfMyu6yjmfjSDGd11.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-oks-ordering-cash-list/api/v1/list` | body: `baseRequest` (`BaseRequest<pw6>`) | `BaseResponse<rw6>` |
| POST | `omni-one-step-will/api/v1/will/ordering-cash/cancel` | body: `baseRequest` (`BaseRequest<T3Jrd6bAEYPYAu66Wjcg9EDofvDL>`) | `BaseResponse<sRccWHqspXdjruSLCfpQvuL>` |

### 5.34 `feature-chatV2` (3 endpoints)

#### `rs4`

*Source:* `ru/gazprombank/android/mobilebank/rs4.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| PUT | `/files` | query: `meta_channel` (`String`)<br>header-map: `Map<String, String>`<br>part: `part` (`MultipartBody.Part`)<br>[multipart] | `AttachmentDto` |
| GET | *(dynamic URL)* | query: `meta_channel` (`String`)<br>header-map: `Map<String, String>`<br>url: dynamic (`@Url`) | `ResponseBody` |

#### `LAWlYDHsQX7p0OqoyJS20r4L`

*Source:* `ru/gazprombank/android/mobilebank/LAWlYDHsQX7p0OqoyJS20r4L.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/client/history` | query: `before` (`String`)<br>query: `count` (`int`)<br>query: `chatApiVersion` (`String`)<br>query: `meta_channel` (`String`)<br>header-map: `Map<String, String>` | `MessageHistoryResponse` |

### 5.35 `feature-client-appeals` (5 endpoints)

#### `fCAzKbOy8XCw7zd9bnYKFEryhkDlB`

*Source:* `ru/gazprombank/android/mobilebank/fCAzKbOy8XCw7zd9bnYKFEryhkDlB.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-oks-information-claims/api/v1/client/appeal/info` | body: `baseRequest` (`BaseRequest<yv6>`) | `BaseResponse<zv6>` |
| POST | `omni-oks-information/api/v1/client/appeal/list` | body: `baseRequest` (`BaseRequest<aw6>`) | `BaseResponse<cw6>` |
| POST | `omni-oks-information-claims/api/v1/client/appeal/list` | body: `metaRequest` (`MetaRequest`) | `BaseResponse<cw6>` |
| POST | `omni-oks-information-claims/api/v1/client/extfile/load` | body: `baseRequest` (`BaseRequest<qx6>`) | `BaseResponse<xv6>` |
| POST | `omni-oks-information-claims/api/v1/client/extfile/sendtocheck` | body: `baseRequest` (`BaseRequest<z190>`) | `BaseResponse<U4Bz6SU43U8YKVfR47xsANSAs>` |

### 5.36 `feature-commissions` (1 endpoint)

#### `vktogFnG4kE`

*Source:* `ru/gazprombank/android/mobilebank/vktogFnG4kE.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `media/default/json/profile/profileCommissions/profileCommissions.json` | - | `BaseResponse<ExmvfXORybG4LqstI>` |

### 5.37 `feature-create-pin` (1 endpoint)

#### `mbw3p5E4DBoohaP0`

*Source:* `ru/gazprombank/android/mobilebank/mbw3p5E4DBoohaP0.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-oauth/passport/adapter/oauth2/token` | query: `realm` (`String`)<br>header-map: `Map<String, String>`<br>body: `baseRequest` (`BaseRequest<faQf2wnzp7Tp07hTCkaGYuLY8D>`) | `BaseResponse<EIeQakno9pWvSiz0t1agbMf0Bm6g>` |

### 5.38 `feature-credit-approved-offers` (3 endpoints)

#### `Ls2QXluPaGv42NgGLYxVSk`

*Source:* `ru/gazprombank/android/mobilebank/Ls2QXluPaGv42NgGLYxVSk.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-one-step-will/api/v1/will/{type}/{action}` | path: `type` (`String`)<br>path: `action` (`String`)<br>body: `zcqVar` (`zcq`) | `BaseResponse<Object>` |
| POST | `/omni-oks-loan-adapter/api/v2/order/{type}/info` | path: `type` (`String`)<br>body: `baseRequest` (`BaseRequest<iis>`) | `BaseResponse<tzrwPq6kvfRJe>` |
| POST | `omni-information-loan/api/v1/order/mp/info` | body: `baseRequest` (`BaseRequest<wgm>`) | `BaseResponse<tzrwPq6kvfRJe>` |

### 5.39 `feature-credit-card-detail-info` (1 endpoint)

#### `os7wwiIxPu`

*Source:* `ru/gazprombank/android/mobilebank/os7wwiIxPu.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-oks-information-credit-card/api/v1/client/card/detail` | body: `baseRequest` (`BaseRequest<tfdeHjbobzsEgZEg1eIFi3XXTOzv>`) | `BaseResponse<yw00<CardDetails>>` |

### 5.40 `feature-credit-card-insurance` (1 endpoint)

#### `z64Ma4LGCbNve3KcPaj7hR7`

*Source:* `ru/gazprombank/android/mobilebank/z64Ma4LGCbNve3KcPaj7hR7.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-oks-information-credit-card/api/v1/client/card/insurance/list` | body: `baseRequest` (`BaseRequest<ExtIdRequestData>`) | `BaseResponse<DM2uizMih1knQrF>` |

### 5.41 `feature-credit-change-conditions` (2 endpoints)

#### `s7k91EfNLSX7PChittMn5te`

*Source:* `ru/gazprombank/android/mobilebank/s7k91EfNLSX7PChittMn5te.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/mp-approved-offer/api/v1/offer/calculate` | body: `baseRequest` (`BaseRequest<getWFUcINEgBRRiKA28>`) | `BaseResponse<aqjL25TgYDIMgOy9wr>` |
| POST | `/mp-approved-offer/api/v1/offer/confirm` | body: `baseRequest` (`BaseRequest<v0sMm0OQRcKBpIawpqr>`) | `BaseResponse<Object>` |

### 5.42 `feature-credit-options-agreement` (1 endpoint)

#### `iKr7oNCZipua`

*Source:* `ru/gazprombank/android/mobilebank/iKr7oNCZipua.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | *(dynamic URL)* | body: `baseRequest` (`BaseRequest<sfs>`)<br>url: dynamic (`@Url`) | `ResponseBody` |

### 5.43 `feature-credit-prepare-scenario` (1 endpoint)

#### `stz`

*Source:* `ru/gazprombank/android/mobilebank/stz.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | *(dynamic URL)* | body: `baseRequest` (`BaseRequest<ztz>`)<br>url: dynamic (`@Url`) | `BaseResponse<cuz>` |

### 5.44 `feature-credit-rating` (6 endpoints)

#### `g7mZHen0PBa`

*Source:* `ru/gazprombank/android/mobilebank/g7mZHen0PBa.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-oks-risk-info/api/v1/client/credit/profile/info` | body: `baseRequest` (`BaseRequest<yfLZynup0fepaiiac6zRA>`) | `BaseResponse<D7SXkoSKETu3IzOPopku4JYRaB>` |
| POST | `omni-oks-risk-info/api/v1/client/credit/profile/list` | header: `In-App-Request-Cooldown` (`boolean`)<br>body: `baseRequest` (`BaseRequest<CaN27nHmnXTeNh3lX>`) | `BaseResponse<X3wEjthzXdUQfsR2msIH0x>` |
| POST | `omni-oks-risk-info/api/v1/client/credit/profile/last` | body: `baseRequest` (`BaseRequest<mwCLKy1G0jgGL8g0jvPDrT3skhc>`) | `BaseResponse<e6pwDILkXXxMAQzQ06FQGAVJ>` |
| POST | `omni-oks-risk-info/api/v1/client/credit/profile/last` | body: `baseRequest` (`BaseRequest<GEyerVHliLdC5mhwZYlglu5laur57>`) | `BaseResponse<ON85SMlFlOS>` |

#### `kKThCGZeu0EizwZmuy6T1VIPz`

*Source:* `ru/gazprombank/android/mobilebank/kKThCGZeu0EizwZmuy6T1VIPz.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `media/default/json/profile/profileCreditReportPageInfo/profileCreditReportPageInfo.json` | - | `BaseResponse<gZwt7Ks36P>` |
| GET | `media/default/json/profile/profileCreditRatingPageInfo/profileCreditRatingPageInfo.json` | - | `BaseResponse<gZwt7Ks36P>` |

### 5.45 `feature-credit-restructure` (1 endpoint)

#### `o360`

*Source:* `ru/gazprombank/android/mobilebank/o360.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/omni-information-refinance/api/v1/client/order/refin/info` | body: `baseRequest` (`BaseRequest<f360>`) | `BaseResponse<g360>` |

### 5.46 `feature-credit-service-info` (3 endpoints)

#### `HRX396NxMVefstb1m1EPxhgQbO6b2`

*Source:* `ru/gazprombank/android/mobilebank/HRX396NxMVefstb1m1EPxhgQbO6b2.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/mp-base-offer/api/v1/option-info` | body: `baseRequest` (`BaseRequest<ya90>`) | `BaseResponse<QyEJLXdksDQI>` |
| GET | `/omni-oks-loan-adapter/api/v2/info-pages/{code}?meta_channel=mobile` | path: `code` (`String`) | `BaseResponse<QyEJLXdksDQI>` |
| POST | `/mp-approved-offer/api/v1/offer/service/info` | body: `baseRequest` (`BaseRequest<ya90>`) | `BaseResponse<QyEJLXdksDQI>` |

### 5.47 `feature-credit-showcase` (1 endpoint)

#### `k0pL1lqy7Zii55CvuWtYgZHW5nx`

*Source:* `ru/gazprombank/android/mobilebank/k0pL1lqy7Zii55CvuWtYgZHW5nx.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/omni-oks-loan-showcase/api/v2/product/offers/preview` | body: `baseRequest` (`BaseRequest<ctp>`) | `BaseResponse<asp>` |

### 5.48 `feature-currency` (7 endpoints)

#### `qXggSzdOozEo52aAPVq4FPnN1`

*Source:* `ru/gazprombank/android/mobilebank/qXggSzdOozEo52aAPVq4FPnN1.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-info-conversion-rates/api/v1/metal/ingots` | header: `x-widget-id` (`String`)<br>body: `baseRequest` (`BaseRequest<zpl>`) | `BaseResponse<aql>` |
| POST | `oms-rate-chart/api/metals/chart` | body: `baseRequest` (`BaseRequest<pql>`) | `BaseResponse<qql>` |
| POST | `omni-info-conversion-rates/api/v2/exchange/rate` | header: `In-App-Request-Cooldown` (`boolean`)<br>header: `x-widget-id` (`String`)<br>body: `baseRequest` (`BaseRequest<C6cYsY83li2SZoSL9LnVX4C6D>`) | `BaseResponse<rapxSaz6cGIbF0KBGgrQzeFfYpVro>` |
| POST | `omni-conversion-rate-marker/api/v1/rates/marker` | body: `baseRequest` (`BaseRequest<dellTaF2dIg9yy>`) | `BaseResponse<Vs4NkZ5pFR2Sgkd4oQ4qo26A4wu>` |
| POST | `omni-rate-matcher/api/v2/exchange/rate` | header: `In-App-Request-Cooldown` (`boolean`)<br>header: `x-widget-id` (`String`)<br>body: `baseRequest` (`BaseRequest<C6cYsY83li2SZoSL9LnVX4C6D>`) | `BaseResponse<rapxSaz6cGIbF0KBGgrQzeFfYpVro>` |

#### `fGXyl2Jr6V6RwpmIlbV`

*Source:* `ru/gazprombank/android/mobilebank/fGXyl2Jr6V6RwpmIlbV.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-glossary/api/v1/exchange/rate/cbr` | body: `baseRequest` (`BaseRequest<xkvqK75O13>`) | `BaseResponse<DCiU810W4HrdtEMVbTRkah8>` |

#### `iYQL7q30vFiC`

*Source:* `ru/gazprombank/android/mobilebank/iYQL7q30vFiC.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-oks-information/api/v1/client/category` | body: `baseRequest` (`BaseRequest<SLXkhPxAU4zb>`) | `BaseResponse<JTjk60c6XpCdlgulzUMxxRUlfp>` |

### 5.49 `feature-currency-banner` (1 endpoint)

#### `TeInNxfaKU8wpDPFD08rYura`

*Source:* `ru/gazprombank/android/mobilebank/TeInNxfaKU8wpDPFD08rYura.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | *(dynamic URL)* | url: dynamic (`@Url`) | `BaseResponse<hw6>` |

### 5.50 `feature-currency-issue` (5 endpoints)

#### `CX9MzJWyi57d3ip2j0`

*Source:* `ru/gazprombank/android/mobilebank/CX9MzJWyi57d3ip2j0.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-operation/api/v1/scenario/selected` | body: `baseRequest` (`BaseRequest<SelectedRequestData>`) | `BaseResponse<VBsiac4hy3oN2LZPgxY9sBf7C>` |
| POST | `omni-operation/api/v1/scenario/execute/invests` | body: `baseRequest` (`BaseRequest<ExecuteRequestData>`) | `BaseResponse<esN0YY3AaIrzMJIpgM09rvem>` |

#### `pYgndkTFdcq2c3VL1H`

*Source:* `ru/gazprombank/android/mobilebank/pYgndkTFdcq2c3VL1H.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-rate-matcher/api/v1/departments/rates` | body: `baseRequest` (`BaseRequest<wtk>`) | `BaseResponse<atk>` |
| POST | `omni-rate-matcher/api/v1/atms` | body: `baseRequest` (`BaseRequest<wtk>`) | `BaseResponse<zqk>` |

#### `x7VTIPfHSvyD`

*Source:* `ru/gazprombank/android/mobilebank/x7VTIPfHSvyD.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/media/mobile/json/default/orderCurrencyExchange/orderCurrencyExchange.json` | - | `BaseResponse<LocationInfoResponse>` |

### 5.51 `feature-deposit-account-profit` (1 endpoint)

#### `UQqoI3Ne3cAirq`

*Source:* `ru/gazprombank/android/mobilebank/UQqoI3Ne3cAirq.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-oks-deposits-income/api/v2/client/deposit/income/progress` | body: `baseRequest` (`BaseRequest<yv10>`) | `BaseResponse<adn>` |

### 5.52 `feature-deposit-account-showcase` (2 endpoints)

#### `EWuM0N94xKFVND0TZl5`

*Source:* `ru/gazprombank/android/mobilebank/EWuM0N94xKFVND0TZl5.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-oks-auswahl-der-einlagen/api/v1/showcase/product` | body: `ia10Var` (`ia10`) | `BaseResponse<ftp>` |
| POST | `omni-oks-auswahl-der-einlagen/api/v1/metadata/init` | body: `etpVar` (`etp`) | `BaseResponse<ftp>` |

### 5.53 `feature-dfa-base` (3 endpoints)

#### `b3gIcJlHr9YLP`

*Source:* `ru/gazprombank/android/mobilebank/b3gIcJlHr9YLP.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `media/default/json/dfa/onboarding/onboarding.json` | - | `KTjiVqyGir` |

#### `lmsTKaJm2h8fVNkhWbd5ungHHl`

*Source:* `ru/gazprombank/android/mobilebank/lmsTKaJm2h8fVNkhWbd5ungHHl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `scp-dfa-order-information/api/v1/dfa/dbo/portfolio/balance` | body: `baseRequest` (`BaseRequest<String>`) | `BaseResponse<rA7ANmxKKxcEkAeLPpiOwn>` |

#### `yvyiezHMRMXbVaLcyKnr`

*Source:* `ru/gazprombank/android/mobilebank/yvyiezHMRMXbVaLcyKnr.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | *(dynamic URL)* | url: dynamic (`@Url`) | `ResponseBody` |

### 5.54 `feature-dfa-details` (7 endpoints)

#### `cFwFZwfuszG6g5zlO`

*Source:* `ru/gazprombank/android/mobilebank/cFwFZwfuszG6g5zlO.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `scp-dfa-order-information/api/v1/dfa/dbo/portfolio/detail` | body: `baseRequest` (`BaseRequest<fjwcIDSAhfxAiKoMxKlYFpgW>`) | `BaseResponse<YqkjfTkFImMGYy>` |
| POST | `scp-dfa-order-execution/api/v1/dfaPurchase/order` | body: `baseRequest` (`BaseRequest<ASqRHwy1N00Z2BoySEwewn>`) | `BaseResponse<mUy225xGeqb9>` |
| POST | `scp-dfa-order-information/api/v1/dfa/dbo/order/detail` | body: `baseRequest` (`BaseRequest<Z1zVarEA8A0yaOfQAQJHwZDXq>`) | `BaseResponse<tNcS98L0a1tfkfS9lSpdrrMBc>` |
| POST | `scp-dfa-order-execution/api/v1/dfaPurchase/earlyRedemptionOrder` | body: `baseRequest` (`BaseRequest<vYmDEILo9K>`) | `BaseResponse<cAWpC4OiHnpPPkUhUSU3C0a2WVO>` |
| POST | `scp-dfa-order-execution/api/v1/dfaPurchase/card` | body: `baseRequest` (`BaseRequest<I9CXYi5nvOHeUll>`) | `BaseResponse<dbK86jBDbzcUwFSMC>` |
| GET | `scp-dfa-information/api/v1/digital-financial-assets/{id}` | path: `id` (`String`)<br>query: `meta_channel` (`String`) | `BaseResponse<JyKFfMIYOSyrzpAH>` |
| POST | `scp-dfa-order-execution/api/v1/dfaCancel/order` | body: `baseRequest` (`BaseRequest<WyA78rtdCj>`) | `BaseResponse<mUy225xGeqb9>` |

### 5.55 `feature-dfa-portfolio` (1 endpoint)

#### `nVtntMxsESEuGM`

*Source:* `ru/gazprombank/android/mobilebank/nVtntMxsESEuGM.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `scp-dfa-order-information/api/v1/dfa/dbo/portfolio/showcase` | body: `baseRequest` (`BaseRequest<String>`) | `BaseResponse<fgHFswffkfQQCXKgA>` |

### 5.56 `feature-dfa-showcase` (1 endpoint)

#### `hxrjwxZTnZpzFjK`

*Source:* `ru/gazprombank/android/mobilebank/hxrjwxZTnZpzFjK.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `scp-dfa-information/api/v1/digital-financial-assets` | query: `meta_channel` (`String`) | `BaseResponse<List<DfaShowcaseDto>>` |

### 5.57 `feature-digital-profile` (1 endpoint)

#### `A8hedKShN9nH232s`

*Source:* `ru/gazprombank/android/mobilebank/A8hedKShN9nH232s.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `media/default/json/profile/digitalProfilePageInfo/digitalProfilePageInfo.json` | - | `BaseResponse<xylIGF0hJv>` |

### 5.58 `feature-dw-operation-history` (5 endpoints)

#### `IDwOperationHistoryApi`

*Source:* `ru/gazprombank/mobile/bank/digital_ruble/feature_dw_operation_history/network/IDwOperationHistoryApi.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-cifrub-information/api/v1/client/cifrub/history/info/archived/list` | body: `baseRequest` (`BaseRequest<DwArchiveListRequestData>`) | `BaseResponse<DwArchiveListResponse>` |
| POST | `omni-cifrub-information/api/v1/client/cifrub/history/info` | body: `baseRequest` (`BaseRequest<HistoryRequestData>`) | `BaseResponse<DwCbdcResponse>` |
| POST | `omni-cifrub-information/api/v1/client/cifrub/history/info/archived/detail` | body: `baseRequest` (`BaseRequest<DwHistoryFromArchiveRequestData>`) | `BaseResponse<DwCbdcResponse>` |
| POST | `omni-cifrub-information/api/v1/client/cifrub/operation/list` | body: `baseRequest` (`BaseRequest<DwUnfulfilledOperationsHistoryRequestData>`) | `BaseResponse<DwUnfulfilledOperationsHistoryResponse>` |
| POST | `omni-cifrub-information/api/v1/client/cifrub/history/info/archived` | body: `baseRequest` (`BaseRequest<DwArchiveCreationRequestData>`) | `BaseResponse<DwStatusResponse>` |

### 5.59 `feature-ebs` (4 endpoints)

#### `ycl`

*Source:* `ru/gazprombank/android/mobilebank/ycl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `media/mobile/json/settings/EBS_bioSettings/EBS_bioSettings.json` | - | `BioSettingsResponse` |
| GET | `media/mobile/json/settings/EBS_bioSettingsM/EBS_bioSettingsM.json` | - | `BioSettingsResponse` |

#### `ynp`

*Source:* `ru/gazprombank/android/mobilebank/ynp.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `passport/gpb/authenticate/reset` | header: `Cookie` (`String`) | `Void` |
| POST | `passport/gpb/authenticate?realm=/b2c/person&authIndexType=service&authIndexValue=authEBS` | header: `Cookie` (`String`)<br>body: `p2fVar` (`p2f`) | `Object` |

### 5.60 `feature-electrictrains-data` (2 endpoints)

#### `n23`

*Source:* `ru/gazprombank/android/mobilebank/n23.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-oks-info-transfer/api/v1/client/settings/list` | body: `baseRequest` (`BaseRequest<fv90>`) | `BaseResponse<gv90>` |
| POST | `omni-oks-info-transfer/api/v1/client/transport/tickets/info` | body: `baseRequest` (`BaseRequest<cvg0>`) | `BaseResponse<dvg0>` |

### 5.61 `feature-epaa-session-controller` (1 endpoint)

#### `tq90`

*Source:* `ru/gazprombank/android/mobilebank/tq90.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `passport/gpb/prolongate` | query: `realm` (`String`)<br>body: `metaRequest` (`MetaRequest`) | `BaseResponse<Data>` |

### 5.62 `feature-featuretoggles-update` (2 endpoints)

#### `hfq`

*Source:* `ru/gazprombank/android/mobilebank/hfq.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `omni-feature-adapter/api/v3/feature/featureList` | query: `platform` (`String`)<br>query: `version` (`String`) | `BaseResponse<jfq>` |

#### `ofq`

*Source:* `ru/gazprombank/android/mobilebank/ofq.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `omni-pre-login-feature-adapter/api/v1/feature/featureList` | query: `platform` (`String`)<br>query: `version` (`String`) | `BaseResponse<jfq>` |

### 5.63 `feature-force-update` (1 endpoint)

#### `ncq`

*Source:* `ru/gazprombank/android/mobilebank/ncq.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `omni-force-update-adapter/api/v2/update/configs` | query: `platform` (`String`)<br>query: `appVersion` (`String`)<br>header: `If-None-Match` (`String`) | `BaseResponse<OkpForceUpdateResponse>` |

### 5.64 `feature-garage` (2 endpoints)

#### `p96`

*Source:* `ru/gazprombank/android/mobilebank/p96.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/media/default/json/Garage/garagePromo/garagePromo.json` | - | `PromoDataResponse` |
| GET | `/media/mobile/file/default/garageContent/garageContent.json` | - | `BaseResponse<ha6>` |

### 5.65 `feature-gazprom-bonus` (17 endpoints)

#### `un7`

*Source:* `ru/gazprombank/android/mobilebank/un7.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-operation/api/v1/scenario/selected` | body: `baseRequest` (`BaseRequest<SelectedRequestData>`) | `BaseResponse<Object>` |
| POST | `omni-oks-bonus/api/v2/client/profit` | body: `baseRequest` (`BaseRequest<a8bhQ9xMza8QkPNU8>`) | `BaseResponse<ClientProfitResponse>` |
| POST | `omni-oks-service-package/api/v1/will/check/state` | body: `baseRequest` (`BaseRequest<qlj0>`) | `BaseResponse<rlj0>` |
| POST | `omni-oks-bonus/api/v2/client/tariff/conditions` | body: `baseRequest` (`BaseRequest<x7dayuwlPyw6BVC1t6Fi1mtqlWW>`) | `BaseResponse<kkkzvgoe8YcTTRnbQd8n>` |
| POST | `omni-oks-bonus/api/v2/client/tariff/conditions` | body: `baseRequest` (`BaseRequest<bd3>`) | `BaseResponse<kkkzvgoe8YcTTRnbQd8n>` |
| POST | `omni-operation/api/v1/scenario/execute/gazprom-bonus` | header: `GPB-sign` (`String`)<br>body: `baseRequest` (`BaseRequest<ExecuteRequestData>`) | `BaseResponse<ExecuteResponseData>` |
| POST | `omni-oks-bonus/api/v1/client/profit` | body: `baseRequest` (`BaseRequest<a8bhQ9xMza8QkPNU8>`) | `BaseResponse<ClientProfitResponse>` |
| GET | `omni-oks-bonus/api/v1/client/funding/info` | query: `meta_channel` (`String`) | `BaseResponse<l46>` |
| GET | `omni-oks-bonus/api/v1/client/funding/details` | query: `meta_channel` (`String`)<br>query: `sub_code` (`String`)<br>query: `end_date` (`String`) | `BaseResponse<s36>` |
| POST | `omni-cms-gpbb/api/v2/public/subscription/find` | body: `baseRequest` (`BaseRequest<bd3>`) | `BaseResponse<etc0>` |

#### `dt7`

*Source:* `ru/gazprombank/android/mobilebank/dt7.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `media/default/json/default/bonus_onboarding_json/bonus_onboarding_json.json` | - | `OnboardingResponse` |
| GET | `media/default/json/default/privileges_product_json_v2/privileges_product_json_v2.json` | - | `PrivilegesBannersResponse` |
| GET | *(dynamic URL)* | url: dynamic (`@Url`) | `DynamicContentResponse` |
| GET | `media/default/json/default/BonusHoldScreen/BonusHoldScreen.json` | - | `HoldScreenResponse` |
| GET | `media/default/json/default/privileges_landing_pages/privileges_landing_pages.json` | - | `CrmLandingPagesResponse` |
| GET | `media/default/json/default/privileges_prefcodes/privileges_prefcodes.json` | - | `CashbackPrefCodesResponse` |

#### `jp7`

*Source:* `ru/gazprombank/android/mobilebank/jp7.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-partner/api/v1/session/get` | body: `metaRequest` (`MetaRequest`) | `BaseResponse<kp7>` |

### 5.66 `feature-gazprom-bonus-base` (1 endpoint)

#### `ao7`

*Source:* `ru/gazprombank/android/mobilebank/ao7.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-oks-bonus/api/v2/client/tariff/info` | body: `baseRequest` (`BaseRequest<bd3>`) | `BaseResponse<TariffInfoResponse>` |

### 5.67 `feature-generator-authorization` (1 endpoint)

#### `UWWJ3oB8MEx`

*Source:* `ru/gazprombank/android/mobilebank/UWWJ3oB8MEx.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | *(dynamic URL)* | header-map: `Map<String, String>`<br>body: `twnq5dgxecg` (`tWnq5dGXeCg`)<br>url: dynamic (`@Url`) | `BaseResponse<wcKOuAthOHD>` |

### 5.68 `feature-gid-consents` (1 endpoint)

#### `sc7`

*Source:* `ru/gazprombank/android/mobilebank/sc7.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `sck-gid-consent-information/api/v1/client/consents/status` | query: `meta_channel` (`String`) | `BaseResponse<yf7>` |

### 5.69 `feature-gid-consents-change` (1 endpoint)

#### `tc7`

*Source:* `ru/gazprombank/android/mobilebank/tc7.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-operation/api/v1/state` | body: `baseRequest` (`BaseRequest<td7>`) | `BaseResponse<Object>` |

### 5.70 `feature-gid-to-partner` (1 endpoint)

#### `gi7`

*Source:* `ru/gazprombank/android/mobilebank/gi7.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `epaa-oauth/api/v1/authCode` | body: `baseRequest` (`BaseRequest<ig7>`) | `BaseResponse<jg7>` |

### 5.71 `feature-gpb-mobile` (16 endpoints)

#### `q78`

*Source:* `ru/gazprombank/android/mobilebank/q78.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-one-step-will/api/v1/will/mvno/phone-delete` | body: `baseRequest` (`BaseRequest<SelectedRequestData>`) | `BaseResponse<klj0>` |
| GET | `omni-oks-mvno-references/api/v1/tariff-plan/{code}` | path: `code` (`String`)<br>query: `meta_channel` (`String`)<br>header: `x-widget-id` (`String`) | `BaseResponse<cce0>` |
| POST | `omni-one-step-will/api/v1/will/sign` | header: `GPB-sign` (`String`)<br>body: `baseRequest` (`BaseRequest<jlj0>`) | `BaseResponse<klj0>` |
| POST | `omni-oks-mvno-balance/api/v1/subsFee/info` | body: `baseRequest` (`BaseRequest<eq966PsbbtP9xp>`) | `BaseResponse<yrc0>` |
| GET | `omni-oks-mvno-data/api/v1/loyalties/by/subscriber/{subscriberId}` | path: `subscriberId` (`String`)<br>query: `meta_channel` (`String`) | `BaseResponse<List<wnj>>` |
| POST | `omni-oks-information/api/v1/client/template/list` | body: `baseRequest` (`BaseRequest<Unit>`) | `BaseResponse<ije0>` |
| POST | `omni-oks-mvno-balance/api/v1/balance/info` | body: `baseRequest` (`BaseRequest<eq966PsbbtP9xp>`) | `BaseResponse<kTQhOMkE1gRGtZZqOZjwoIfPJ>` |

#### `ejs`

*Source:* `ru/gazprombank/android/mobilebank/ejs.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `adapter-oks-will/api/v1/dadata/search/address` | query: `query` (`String`)<br>query: `filter_location_fias_id` (`String`)<br>query: `count` (`int`) | `BaseResponse<e9Q317zOhm74yFStiunl>` |
| POST | `omni-logistics/api/v1/delivery/slots/dates` | body: `baseRequest` (`BaseRequest<SQsOfJxizDPC>`) | `BaseResponse<TknHSAi5NWsrAP>` |
| POST | `omni-glossary/api/v2/location/list` | body: `baseRequest` (`BaseRequest<j650>`) | `BaseResponse<k650>` |
| POST | `mvno-order-sim/api/v1/client/mobile/info` | header: `In-App-Request-Cooldown` (`boolean`)<br>body: `baseRequest` (`BaseRequest<mYHjrbbtyXof9c3z7qqJlionIo>`) | `BaseResponse<ao8JZ0QAyWbudMdoP3EzoaCwY3>` |
| POST | `omni-logistics/api/v1/delivery/slots/dates/intervals` | body: `baseRequest` (`BaseRequest<AQ3Fx6JKOflRMKgMjwwu3g9ZV>`) | `BaseResponse<QwHdKwKUbGFcAnumG07AAyl8m1p0>` |
| POST | `mvno-order-sim/api/v1/client/tariff/info` | header: `In-App-Request-Cooldown` (`boolean`)<br>body: `baseRequest` (`BaseRequest<jbe0>`) | `BaseResponse<mbe0>` |

#### `w68`

*Source:* `ru/gazprombank/android/mobilebank/w68.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `mvno-order-sim/api/v1/client/sim/status` | header: `In-App-Request-Cooldown` (`boolean`)<br>body: `metaRequest` (`MetaRequest`) | `BaseResponse<List<npa0>>` |
| POST | `omni-oks-mvno-data/api/v2/subscribers/accepted/list` | header: `x-widget-id` (`String`)<br>header: `In-App-Request-Cooldown` (`boolean`)<br>body: `metaRequest` (`MetaRequest`) | `BaseResponse<vna0>` |

#### `mqj`

*Source:* `ru/gazprombank/android/mobilebank/mqj.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-oks-mvno-references/api/v1/promo/info` | header: `In-App-Request-Cooldown` (`boolean`)<br>body: `baseRequest` (`BaseRequest<vqj>`) | `BaseResponse<th20>` |

### 5.72 `feature-gpb-pay` (3 endpoints)

#### `yd8`

*Source:* `ru/gazprombank/android/mobilebank/yd8.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-oks-gaz-pay/api/v1/user/search` | body: `p5i0Var` (`p5i0`) | `BaseResponse<ye6>` |
| POST | `omni-gpay-dbo-card/api/v1/card/search` | body: `baseRequest` (`BaseRequest<ig6>`) | `BaseResponse<jg6>` |

#### `hf8`

*Source:* `ru/gazprombank/android/mobilebank/hf8.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `media/mobile/json/default/gpPayInfo/gpPayInfo.json` | - | `BaseResponse<yf6>` |

### 5.73 `feature-gpb-pay-payment` (3 endpoints)

#### `be8`

*Source:* `ru/gazprombank/android/mobilebank/be8.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-oks-gaz-pay/api/v1/dbo/operation/payment` | body: `baseRequest` (`BaseRequest<q8v>`) | `BaseResponse<r8v>` |
| POST | `omni-oks-gpay-online-payments/api/v1/dbo/operation/payment/result` | body: `baseRequest` (`BaseRequest<fdv>`) | `BaseResponse<gdv>` |

#### `ce8`

*Source:* `ru/gazprombank/android/mobilebank/ce8.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-oks-gaz-pay/api/v1/dbo/operation/payment/card` | body: `baseRequest` (`BaseRequest<nik>`) | `BaseResponse<oik>` |

### 5.74 `feature-gpbi-details` (1 endpoint)

#### `qq8`

*Source:* `ru/gazprombank/android/mobilebank/qq8.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-investments-products/api/v1/client/account/info` | body: `baseRequest` (`BaseRequest<c07>`) | `BaseResponse<d07>` |

### 5.75 `feature-health-services-medical` (4 endpoints)

#### `og9`

*Source:* `ru/gazprombank/android/mobilebank/og9.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omn-box-processor/api/v1/user/auth` | body: `baseRequest` (`BaseRequest<rg9>`) | `BaseResponse<sg9>` |
| GET | `omn-box-processor/api/v1/agreement` | query: `featureCode` (`String`)<br>query: `signed` (`String`)<br>query: `meta_channel` (`String`) | `BaseResponse<kd9>` |
| POST | `omn-box-processor/api/v1/agreement` | body: `baseRequest` (`BaseRequest<kd9>`) | `BaseResponse<kd9>` |

#### `ue9`

*Source:* `ru/gazprombank/android/mobilebank/ue9.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/media/default/json/default/health_services_medical_info/health_services_medical_info.json` | - | `BaseResponse<ag9>` |

### 5.76 `feature-help` (1 endpoint)

#### `kn30`

*Source:* `ru/gazprombank/android/mobilebank/kn30.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/media/mobile/json/settings/help_page_chips_androidV2/help_page_chips_androidV2.json` | - | `ir30` |

### 5.77 `feature-insurance-service-my-products` (2 endpoints)

#### `asf`

*Source:* `ru/gazprombank/android/mobilebank/asf.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `omn-box-service/api/v1/products` | query: `meta_channel` (`String`) | `BaseResponse<yon>` |
| POST | `omni-information-digital-sign/api/v1/document/download` | body: `baseRequest` (`BaseRequest<lp>`) | `ResponseBody` |

### 5.78 `feature-insurance-service-products` (4 endpoints)

#### `btf`

*Source:* `ru/gazprombank/android/mobilebank/btf.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | *(dynamic URL)* | body: `baseRequest` (`BaseRequest<KMFJw5Yrq9RrBDmkgI>`)<br>url: dynamic (`@Url`) | `BaseResponse<Object>` |
| GET | *(dynamic URL)* | query: `meta_channel` (`String`)<br>url: dynamic (`@Url`) | `BaseResponse<InsuranceProductsConsentResponse>` |

#### `zsf`

*Source:* `ru/gazprombank/android/mobilebank/zsf.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/media/mobile/json/insuranceServiceProducts/insuranceServiceProductsV2/insuranceServiceProductsV2.json` | - | `InsuranceServiceDataResponse` |
| GET | `/media/mobile/json/insuranceServiceProducts/{serviceName}/{serviceName}.json` | path: `serviceName` (`String`) | `PromoDataResponse` |

### 5.79 `feature-investments` (6 endpoints)

#### `ubg`

*Source:* `ru/gazprombank/android/mobilebank/ubg.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-investments-information/api/v1/client/account/list` | body: `baseRequest` (`BaseRequest<bd3>`) | `BaseResponse<XdjFastq2Gr5EwFLbPelB>` |
| POST | `omni-invests-brk-account-information/api/v1/portfolio-instruments` | body: `vz6Var` (`vz6`) | `BaseResponse<wz6>` |
| POST | `omni-investments-products/api/v1/client/account/available-currencies` | body: `baseRequest` (`BaseRequest<bd3>`) | `BaseResponse<gw6>` |
| POST | `omni-oks-information/api/v1/client/partner/invest/list` | header: `In-App-Request-Cooldown` (`boolean`)<br>body: `baseRequest` (`BaseRequest<bd3>`) | `BaseResponse<cz6>` |
| POST | `omni-invests-brk-account-information/api/v1/accounts` | header: `In-App-Request-Cooldown` (`boolean`)<br>body: `jy6Var` (`jy6`) | `BaseResponse<ky6>` |
| POST | `omni-invests-brk-account-information/api/v1/portfolio-general` | header: `In-App-Request-Cooldown` (`boolean`)<br>body: `jy6Var` (`jy6`) | `BaseResponse<uz6>` |

### 5.80 `feature-login` (1 endpoint)

#### `s350`

*Source:* `ru/gazprombank/android/mobilebank/s350.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-oauth/passport/adapter/oauth2/token` | query: `realm` (`String`)<br>body: `baseRequest` (`BaseRequest<u350>`) | `BaseResponse<v350>` |

### 5.81 `feature-logout` (1 endpoint)

#### `gfj`

*Source:* `ru/gazprombank/android/mobilebank/gfj.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `passport/gpb/logout` | query: `realm` (`String`)<br>body: `metaRequest` (`MetaRequest`) | `BaseResponse<Object>` |

### 5.82 `feature-mortgage-application` (11 endpoints)

#### `tkm`

*Source:* `ru/gazprombank/android/mobilebank/tkm.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `omni-oks-mortgage/api/v1/mortgage/application/status` | query: `meta_channel` (`String`) | `BaseResponse<aqm>` |
| GET | `omni-information-mortgage/api/v1/mortgage/application/showcase` | query: `meta_channel` (`String`) | `BaseResponse<x5n>` |
| POST | `omni-operation/api/v1/state` | body: `baseRequest` (`BaseRequest<ae70>`) | `BaseResponse<okm>` |
| POST | `omni-operation/api/v1/scenario/check/mortgage` | body: `baseRequest` (`BaseRequest<ae70>`) | `BaseResponse<ee70>` |
| POST | `omni-operation/api/v1/scenario/execute/mortgage` | body: `baseRequest` (`BaseRequest<ae70>`) | `BaseResponse<jd70>` |
| GET | `adapter-oks-will/api/v1/dadata/search/party` | query: `query` (`String`) | `BaseResponse<flm>` |
| POST | `omni-operation/api/v1/scenario/load` | body: `baseRequest` (`BaseRequest<ae70>`) | `BaseResponse<ee70>` |
| POST | `omni-operation/api/v1/scenario/selected` | body: `baseRequest` (`BaseRequest<ae70>`) | `BaseResponse<ee70>` |
| POST | `omni-operation/api/v1/scenario/route` | body: `baseRequest` (`BaseRequest<ae70>`) | `BaseResponse<ee70>` |
| GET | `omni-oks-mortgage/api/v1/mortgage/application/status` | query: `version` (`String`)<br>query: `meta_channel` (`String`) | `BaseResponse<hqm>` |

#### `pmm`

*Source:* `ru/gazprombank/android/mobilebank/pmm.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/media/default/json/default/multi_mortgage_info/multi_mortgage_info.json` | - | `BaseResponse<unm>` |

### 5.83 `feature-mortgage-escrow` (1 endpoint)

#### `ssm`

*Source:* `ru/gazprombank/android/mobilebank/ssm.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-information-mortgage/api/v1/escrow/info` | body: `baseRequest` (`BaseRequest<dum>`) | `BaseResponse<eum>` |

### 5.84 `feature-mortgage-insurance` (11 endpoints)

#### `tvm`

*Source:* `ru/gazprombank/android/mobilebank/tvm.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `omni-information-mortgage/api/v1/mortgage/insurance/prolongation/list?meta_channel=mobile` | - | `BaseResponse<s2n>` |
| POST | `omni-information-mortgage/api/v1/mortgage/insurance/prolongation/checking` | body: `baseRequest` (`BaseRequest<z1n>`) | `BaseResponse<a2n>` |
| POST | `omni-information-mortgage/api/v1/mortgage/insurance/prolongation/create` | body: `baseRequest` (`BaseRequest<h2n>`) | `BaseResponse<i2n>` |
| POST | `omni-mortgage-insurance/api/v1/mortgage/insurance/contract` | body: `baseRequest` (`BaseRequest<pxm>`) | `BaseResponse<sxm>` |
| POST | `omni-operation/api/v1/scenario/selected` | body: `baseRequest` (`BaseRequest<ae70>`) | `BaseResponse<ee70>` |
| POST | `adapter-oks-will/api/v1/file/delete?meta_channel=mobile` | part: `part` (`MultipartBody.Part`)<br>part: `part2` (`MultipartBody.Part`)<br>part: `part3` (`MultipartBody.Part`)<br>[multipart] | `BaseResponse<Object>` |
| POST | `omni-information-mortgage/api/v1/mortgage/insurance/contract/checking` | body: `baseRequest` (`BaseRequest<hxm>`) | `BaseResponse<ixm>` |
| POST | `omni-operation/api/v1/scenario/execute/mortgage` | body: `baseRequest` (`BaseRequest<ae70>`) | `BaseResponse<jd70>` |
| POST | `omni-information-mortgage/api/v2/mortgage/insurance/info` | body: `baseRequest` (`BaseRequest<b0n>`) | `BaseResponse<c0n>` |
| POST | `adapter-oks-will/api/v1/file/upload?meta_channel=mobile` | part: `part` (`MultipartBody.Part`)<br>part: `part2` (`MultipartBody.Part`)<br>part: `part3` (`MultipartBody.Part`)<br>part: `part4` (`MultipartBody.Part`)<br>part: `part5` (`MultipartBody.Part`)<br>part: `part6` (`MultipartBody.Part`)<br>part: `part7` (`MultipartBody.Part`)<br>[multipart] | `BaseResponse<Object>` |
| POST | `omni-information-mortgage/api/v1/mortgage/insurance/declaration/info` | body: `baseRequest` (`BaseRequest<nym>`) | `BaseResponse<oym>` |

### 5.85 `feature-mortgage-services` (2 endpoints)

#### `z6n`

*Source:* `ru/gazprombank/android/mobilebank/z6n.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `omni-information-mortgage/api/v1/mortgage/services/info` | query: `serviceId` (`String`)<br>query: `meta_channel` (`String`) | `BaseResponse<ab90>` |
| GET | `omni-information-mortgage/api/v1/mortgage/services/info` | query: `meta_channel` (`String`) | `BaseResponse<ha90>` |

### 5.86 `feature-my-finance` (4 endpoints)

#### `mkn`

*Source:* `ru/gazprombank/android/mobilebank/mkn.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `sck-myfinance/api/v1/personal/setMyFinancesSettings` | body: `baseRequest` (`BaseRequest<xjn>`) | `BaseResponse<qin>` |
| POST | `omni-personalization/api/v2/personal/getMyFinancesSettings` | header: `In-App-Request-Cooldown` (`boolean`)<br>body: `baseRequest` (`BaseRequest<sin>`) | `BaseResponse<qin>` |
| POST | `omni-personalization/api/v2/personal/setMyFinancesSettings` | body: `baseRequest` (`BaseRequest<xjn>`) | `BaseResponse<qin>` |
| POST | `sck-myfinance/api/v1/personal/getMyFinancesSettings` | header: `In-App-Request-Cooldown` (`boolean`)<br>body: `baseRequest` (`BaseRequest<sin>`) | `BaseResponse<qin>` |

### 5.87 `feature-my-finance-detail` (2 endpoints)

#### `jd5`

*Source:* `ru/gazprombank/android/mobilebank/jd5.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/media/default/json/myMoneyShowcase/showcaseElements/showcaseElements.json ` | - | `BaseResponse<dca0>` |

#### `z65`

*Source:* `ru/gazprombank/android/mobilebank/z65.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-oks-info-transfer/api/v1/client/funds` | body: `baseRequest` (`BaseRequest<bd3>`) | `BaseResponse<o75>` |

### 5.88 `feature-nbo` (2 endpoints)

#### `DOWfy7vZ7YEwDnTFuFhUYQ2HmhSZf`

*Source:* `ru/gazprombank/android/mobilebank/DOWfy7vZ7YEwDnTFuFhUYQ2HmhSZf.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-bannersnbo/api/v1/client/nbo/offers` | header: `In-App-Request-Cooldown` (`boolean`)<br>body: `baseRequest` (`BaseRequest<ZVD1zXt5ExoYmByVCEW07>`) | `BaseResponse<mJ4F0ISX19>` |
| POST | `omni-one-step-will/api/v1/will/nbo/reaction` | body: `zcqVar` (`zcq`) | `BaseResponse<Object>` |

### 5.89 `feature-notification-center` (5 endpoints)

#### `cbp`

*Source:* `ru/gazprombank/android/mobilebank/cbp.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `omni-notification/api/v1/notification/unread` | query: `meta_channel` (`String`) | `BaseResponse<wap>` |
| POST | `omni-notification/api/v1/notification/list` | body: `baseRequest` (`BaseRequest<e7p>`) | `BaseResponse<List<w5p>>` |
| POST | `omni-notification/api/v1/notification` | body: `baseRequest` (`BaseRequest<Sl1KEdlFNW>`) | `BaseResponse<Object>` |
| POST | `omni-notification/api/v1/push-delivery` | body: `baseRequest` (`BaseRequest<DuYb1sNLSoRFXPfohV>`) | `BaseResponse<uwQsoX8n3uKlvyiXTe198mGvB1>` |
| GET | `omni-notification/api/v1/push-delivery/device/list` | - | `BaseResponse<ll9huK31DxKe5sHyQs8BFniJOTBSY>` |

### 5.90 `feature-notifications` (2 endpoints)

#### `bbp`

*Source:* `ru/gazprombank/android/mobilebank/bbp.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `omni-notification/api/v1/push-delivery/device/list` | - | `BaseResponse<ll9huK31DxKe5sHyQs8BFniJOTBSY>` |
| POST | `omni-notification/api/v1/push-delivery` | body: `baseRequest` (`BaseRequest<d430>`) | `BaseResponse<e430>` |

### 5.91 `feature-notifications-tariff` (1 endpoint)

#### `tip`

*Source:* `ru/gazprombank/android/mobilebank/tip.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-oks-information-cards/api/v1/client/communication-profile/list` | body: `metaRequest` (`MetaRequest`) | `BaseResponse<zsyFCBW4ubv2KRyGFuD9BM4v7>` |

### 5.92 `feature-offices` (12 endpoints)

#### `g4z`

*Source:* `ru/gazprombank/android/mobilebank/g4z.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `dashfo-preregistration/api/v1/pre-registration/list` | body: `baseRequest` (`BaseRequest<mvz>`) | `BaseResponse<i4z>` |
| POST | `dashfo-preregistration/api/v1/pre-registration/office/slots` | body: `baseRequest` (`BaseRequest<svz>`) | `BaseResponse<m4z>` |
| POST | `dashfo-preregistration/api/v1/pre-registration/reference` | body: `baseRequest` (`BaseRequest<kvz>`) | `BaseResponse<l4z>` |
| POST | `dashfo-preregistration/api/v1/pre-registration/createUpdate` | body: `baseRequest` (`BaseRequest<dTHuHlQzb4Z3mdbfTVGQYxpzf9>`) | `BaseResponse<h4z>` |

#### `w5q`

*Source:* `ru/gazprombank/android/mobilebank/w5q.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-glossary/api/v2/office/list` | body: `treeMap` (`TreeMap<String, Object>`) | `BaseResponse<daq>` |
| POST | `omni-glossary/api/v3/atm/list` | body: `treeMap` (`TreeMap<String, Object>`) | `BaseResponse<EkxoceHrUS>` |
| POST | `omni-glossary/api/v2/device/list` | body: `treeMap` (`TreeMap<String, Object>`) | `BaseResponse<lAYI7joGjYlHIMaGy740vJIgbDca>` |

#### `EfVasIZANv4uQnSgWTeKWJTALp`

*Source:* `ru/gazprombank/android/mobilebank/EfVasIZANv4uQnSgWTeKWJTALp.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `media/mobile/json/settings/extatmcomissions/extatmcomissions.json` | - | `BaseResponse<uYKhvTHOpfpPUsfcwur30dWzYh>` |

#### `b04`

*Source:* `ru/gazprombank/android/mobilebank/b04.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-info-conversion-rates/api/v2/exchange/rate` | body: `baseRequest` (`BaseRequest<mx6>`) | `BaseResponse<ox6>` |

#### `dFdmQNfRtyx`

*Source:* `ru/gazprombank/android/mobilebank/dFdmQNfRtyx.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `adapter-oks-will/api/v1/dadata/search/address` | query: `query` (`String`) | `BaseResponse<OvcGCDH2hrRCd>` |

#### `nvz`

*Source:* `ru/gazprombank/android/mobilebank/nvz.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | *(dynamic URL)* | url: dynamic (`@Url`) | `BaseResponse<rvz>` |

#### `x9q`

*Source:* `ru/gazprombank/android/mobilebank/x9q.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `media/mobile/json/settings/atmpartners/atmpartners.json` | - | `BaseResponse<nuMxwKGFW7Xs6pVXgU>` |

### 5.93 `feature-omni-son` (2 endpoints)

#### `qfq`

*Source:* `ru/gazprombank/android/mobilebank/qfq.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-adapter-son/api/v1/son/list` | body: `yhqVar` (`yhq`) | `BaseResponse<nhq>` |
| POST | `omni-son-adapter-auth/api/v1/son/branchMessageList` | body: `yhqVar` (`yhq`) | `BaseResponse<nhq>` |

### 5.94 `feature-onboarding` (3 endpoints)

#### `ulq`

*Source:* `ru/gazprombank/android/mobilebank/ulq.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-personalization/api/v2/getscenario` | body: `baseRequest` (`BaseRequest<g07>`) | `BaseResponse<he70>` |
| POST | `omni-personalization/api/v2/setscenario` | body: `baseRequest` (`BaseRequest<ns90>`) | `BaseResponse<List<ge70>>` |

#### `rqq`

*Source:* `ru/gazprombank/android/mobilebank/rqq.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | *(dynamic URL)* | url: dynamic (`@Url`)<br>[streaming] | `ResponseBody` |

### 5.95 `feature-openapi-cards` (1 endpoint)

#### `gwq`

*Source:* `ru/gazprombank/android/mobilebank/gwq.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-open-api-information/api/v1/info` | body: `wHRSU1VXbiZLo` (`WHRSU1VXbiZLo`) | `BaseResponse<NLW7qMgAhtjsmTYOPv>` |

### 5.96 `feature-openapi-consent-management` (4 endpoints)

#### `hzq`

*Source:* `ru/gazprombank/android/mobilebank/hzq.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-operation/api/v1/scenario/selected` | body: `baseRequest` (`BaseRequest<SelectedRequestData>`) | `BaseResponse<SelectedResponseData>` |
| POST | `omni-open-api-information/api/v1/account-consents/get-all` | body: `zvYMtoBP21JCsRj9S6IKH` (`ZvYMtoBP21JCsRj9S6IKH`) | `BaseResponse<DHfLzNsHwiK3y4eSa>` |
| POST | `omni-operation/api/v1/scenario/execute/open-api` | body: `baseRequest` (`BaseRequest<ExecuteRequestData>`) | `BaseResponse<ExecuteResponseData>` |

#### `h3r`

*Source:* `ru/gazprombank/android/mobilebank/h3r.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-information-digital-sign/api/v1/document/download` | body: `baseRequest` (`BaseRequest<ik>`) | `ResponseBody` |

### 5.97 `feature-openapi-consumer` (4 endpoints)

#### `u0r`

*Source:* `ru/gazprombank/android/mobilebank/u0r.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-operation/api/v1/scenario/selected` | body: `baseRequest` (`BaseRequest<SelectedRequestData>`) | `BaseResponse<SelectedResponseData>` |
| POST | `omni-operation/api/v1/scenario/execute/open-api` | header: `GPB-sign` (`String`)<br>body: `baseRequest` (`BaseRequest<ExecuteRequestData>`) | `BaseResponse<o3r>` |
| POST | `omni-operation/api/v1/scenario/check/open-api` | body: `baseRequest` (`BaseRequest<CheckRequestData>`) | `BaseResponse<dzq>` |
| POST | `omni-operation/api/v1/state` | body: `baseRequest` (`BaseRequest<ptb0>`) | `BaseResponse<qtb0>` |

### 5.98 `feature-openapi-info` (1 endpoint)

#### `f4r`

*Source:* `ru/gazprombank/android/mobilebank/f4r.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-open-api-information/api/v2/info` | body: `p4rVar` (`p4r`) | `BaseResponse<q4r>` |

### 5.99 `feature-openapi-operation-history-api` (1 endpoint)

#### `g5r`

*Source:* `ru/gazprombank/android/mobilebank/g5r.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-operation-history-openapi/api/v1/client/operation/list` | body: `baseRequest` (`BaseRequest<w6r>`) | `BaseResponse<x6r>` |

### 5.100 `feature-openapi-operation-info-api` (1 endpoint)

#### `j8r`

*Source:* `ru/gazprombank/android/mobilebank/j8r.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-operation-history-openapi/api/v1/client/operation/info` | body: `baseRequest` (`BaseRequest<w9r>`) | `BaseResponse<x9r>` |

### 5.101 `feature-openapi-provider` (4 endpoints)

#### `ztq`

*Source:* `ru/gazprombank/android/mobilebank/ztq.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-operation/api/v1/scenario/selected` | header: `Authorization` (`String`)<br>body: `baseRequest` (`BaseRequest<SelectedRequestData>`)<br>hdr: `Content-Type: application/json`<br>hdr: `Accept: application/json` | `BaseResponse<SelectedResponseData>` |
| POST | `omni-operation/api/v1/state` | header: `Authorization` (`String`)<br>body: `baseRequest` (`BaseRequest<otb0>`) | `BaseResponse<rtb0>` |
| POST | `omni-operation/api/v1/scenario/execute/open-api` | header: `Authorization` (`String`)<br>header: `GPB-sign` (`String`)<br>body: `baseRequest` (`BaseRequest<ExecuteRequestData>`) | `BaseResponse<ExecuteResponseData>` |
| POST | `omni-operation/api/v1/scenario/check/open-api` | header: `Authorization` (`String`)<br>body: `baseRequest` (`BaseRequest<CheckRequestData>`)<br>hdr: `Content-Type: application/json`<br>hdr: `Accept: application/json` | `BaseResponse<czq>` |

### 5.102 `feature-openapi-sign-documents` (3 endpoints)

#### `jia0`

*Source:* `ru/gazprombank/android/mobilebank/jia0.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | *(dynamic URL)* | body: `baseRequest` (`BaseRequest<nni0>`)<br>url: dynamic (`@Url`) | `ResponseBody` |
| POST | *(dynamic URL)* | body: `baseRequest` (`BaseRequest<q2f>`)<br>url: dynamic (`@Url`) | `BaseResponse<String>` |
| POST | `omni-digital-sign/api/v1/sign/apply` | body: `baseRequest` (`BaseRequest<vc5ZanPTca1kSmNJ9pBj>`) | `BaseResponse<String>` |

### 5.103 `feature-operation-history-api` (14 endpoints)

#### `bgh0`

*Source:* `ru/gazprombank/android/mobilebank/bgh0.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-oks-information/api/v1/client/product/selector` | body: `baseRequest` (`BaseRequest<ohh0>`) | `BaseResponse<phh0>` |
| POST | `omni-operation-history/api/v3/client/operation/info` | body: `baseRequest` (`BaseRequest<zgh0>`) | `BaseResponse<syr>` |
| POST | `omni-pfm/api/v1/client/category/update` | body: `baseRequest` (`BaseRequest<dir>`) | `BaseResponse<Object>` |
| POST | `omni-pfm/api/v1/client/category/delete` | body: `baseRequest` (`BaseRequest<fir>`) | `BaseResponse<Object>` |
| POST | `omni-pfm/api/v1/client/category/list` | body: `baseRequest` (`BaseRequest<bd3>`) | `BaseResponse<wgr>` |
| POST | `omni-pfm/api/v1/client/category/automation/delete` | body: `baseRequest` (`BaseRequest<bhr>`) | `BaseResponse<Object>` |
| POST | `omni-pfm/api/v1/client/category/icon/list` | body: `baseRequest` (`BaseRequest<bd3>`) | `BaseResponse<eir>` |
| POST | `omni-pfm/api/v1/client/category/operation/link` | body: `baseRequest` (`BaseRequest<ygr>`) | `BaseResponse<Object>` |
| POST | `omni-operation-history/api/v3/client/operation/list/main` | body: `baseRequest` (`BaseRequest<dhh0>`) | `BaseResponse<ehh0>` |
| POST | `omni-pfm/api/v1/client/category/automation` | body: `baseRequest` (`BaseRequest<zgr>`) | `BaseResponse<Object>` |
| POST | `omni-pfm/api/v1/client/category/create` | body: `baseRequest` (`BaseRequest<dir>`) | `BaseResponse<Object>` |
| POST | `omni-oks-report/api/v1/{method}` | path: `method` (`String`)<br>body: `baseRequest` (`BaseRequest<fhh0>`) | `ResponseBody` |
| POST | `omni-pfm/api/v1/client/category/operation/unlink` | body: `baseRequest` (`BaseRequest<chr>`) | `BaseResponse<Object>` |

#### `OOFJGi1P6tb3lTSXl30QlwTfwa`

*Source:* `ru/gazprombank/android/mobilebank/OOFJGi1P6tb3lTSXl30QlwTfwa.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | *(dynamic URL)* | url: dynamic (`@Url`) | `BaseResponse<WQCKnz1AYXmLrostxkVuTJDQ50>` |

### 5.104 `feature-operation-suspension` (1 endpoint)

#### `DwSuspendedOperationTemplateApi`

*Source:* `ru/gazprombank/mobile/bank/digital_ruble/feature_operation_suspension/data/curl/DwSuspendedOperationTemplateApi.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-cifrub-information/api/v1/client/cifrub/template/info` | body: `baseRequest` (`BaseRequest<SOTemplateInfoRequest>`) | `BaseResponse<SOTemplateInfoResponse>` |

### 5.105 `feature-order-credit` (8 endpoints)

#### `lgs`

*Source:* `ru/gazprombank/android/mobilebank/lgs.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/omni-oks-loan-adapter/api/v2/{type}/{scenario}/calc/info` | path: `type` (`String`)<br>path: `scenario` (`String`)<br>body: `mgsVar` (`mgs`) | `BaseResponse<y8Gn1QWo8Ua2Oxrd>` |
| POST | `/omni-oks-loan-adapter/api/v1/application/{scenario}/check-possibility` | path: `scenario` (`String`)<br>body: `mgsVar` (`mgs`) | `BaseResponse<Object>` |
| POST | `/mp-base-offer/api/v1/offer-approve` | body: `baseRequest` (`BaseRequest<qpp>`) | `BaseResponse<UNsdyvQgRvPS0>` |
| POST | `/omni-oks-loan-adapter/api/v1/application/check-draft` | body: `baseRequest` (`BaseRequest<ScenarioId>`) | `BaseResponse<fr>` |
| POST | `/omni-oks-loan-adapter/api/v1/application/draft/calc/info` | body: `baseRequest` (`BaseRequest<cr>`) | `BaseResponse<dr>` |
| POST | `/mp-base-offer/api/v1/orders-check` | body: `mgsVar` (`mgs`) | `BaseResponse<Object>` |
| POST | `/mp-base-offer/api/v1/offer-calculator` | body: `mgsVar` (`mgs`) | `BaseResponse<ZkN6RdSwTrkW>` |
| POST | `/omni-oks-loan-adapter/api/v1/application/draft/update` | body: `baseRequest` (`BaseRequest<gth0>`) | `BaseResponse<Object>` |

### 5.106 `feature-order-report` (4 endpoints)

#### `qq1`

*Source:* `ru/gazprombank/android/mobilebank/qq1.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-cifrub-information/api/v1/client/cifrub/info/document` | body: `baseRequest` (`BaseRequest<wis>`) | `BaseResponse<Unit>` |
| POST | `omni-cifrub-information/api/v1/client/cifrub/info/document/list` | body: `metaRequest` (`MetaRequest`) | `BaseResponse<zn50>` |

#### `CrUrKONv14urtbMVhC`

*Source:* `ru/gazprombank/android/mobilebank/qq1.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-cifrub-information/api/v1/client/cifrub/info/document/detail` | body: `baseRequest` (`BaseRequest<b07>`)<br>[streaming] | `ResponseBody` |

#### `zq0`

*Source:* `ru/gazprombank/android/mobilebank/zq0.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-cifrub-information/api/v1/client/cifrub/info/wallet` | body: `baseRequest` (`BaseRequest<xw6>`) | `BaseResponse<DwCbdcResponse>` |

### 5.107 `feature-osago` (6 endpoints)

#### `qos`

*Source:* `ru/gazprombank/android/mobilebank/qos.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-oks-info-transfer/api/v1/client/transport/insurance/dictionary/models` | body: `baseRequest` (`BaseRequest<x9m>`) | `BaseResponse<y9m>` |
| POST | `omni-oks-info-transfer/api/v1/client/transport/insurance/drafts` | body: `metaRequest` (`MetaRequest`) | `BaseResponse<fs>` |
| POST | `omni-oks-info-transfer/api/v1/client/transport/insurance/info` | body: `baseRequest` (`BaseRequest<p1t>`) | `BaseResponse<q1t>` |
| POST | `omni-oks-info-transfer/api/v1/client/transport/insurance/calculation` | body: `baseRequest` (`BaseRequest<J2M952WY5pwtUAtSGoJXilBHuvEt>`) | `BaseResponse<Qr6eTnLdYyQhoNtacOKG2oin>` |
| POST | `omni-oks-info-transfer/api/v1/client/transport/insurance/dictionary/brands` | body: `baseRequest` (`BaseRequest<bN4OtRKYdY0y4bfRGRs595RJN2ErX>`) | `BaseResponse<pXRxEixfKhqu08XBtcSjG7uWW>` |
| POST | `omni-oks-info-transfer/api/v1/client/transport/insurance/documents` | body: `baseRequest` (`BaseRequest<gk>`) | `BaseResponse<gwy>` |

### 5.108 `feature-payment-mobile-api` (1 endpoint)

#### `y0m`

*Source:* `ru/gazprombank/android/mobilebank/y0m.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-oks-information/api/v1/scenario/search/phone` | body: `baseRequest` (`BaseRequest<e07>`) | `BaseResponse<f07>` |

### 5.109 `feature-payment-uin-api` (1 endpoint)

#### `nov`

*Source:* `ru/gazprombank/android/mobilebank/nov.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-oks-information/api/v1/client/charges/search` | body: `baseRequest` (`BaseRequest<TQuJEo7tKeIv14M>`) | `BaseResponse<fJJ8dfLuJjnxpQrzm5kuDCE7Umb>` |

### 5.110 `feature-payments` (6 endpoints)

#### `p5y`

*Source:* `ru/gazprombank/android/mobilebank/p5y.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-scenario/api/v1/catalog/scenario/search` | body: `rz70Var` (`rz70`) | `BaseResponse<wz70>` |
| POST | `omni-scenario/api/v2/catalog/list` | body: `o07Var` (`o07`) | `BaseResponse<qb80>` |
| POST | `omni-scenario/api/v1/catalog/list` | body: `h07Var` (`h07`) | `BaseResponse<lz6>` |
| POST | `omni-scenario/api/v2/catalog/list` | body: `o07Var` (`o07`) | `BaseResponse<qb80>` |
| POST | `omni-scenario/api/v1/catalog/list` | body: `hz6Var` (`hz6`) | `BaseResponse<lz6>` |

#### `gie0`

*Source:* `ru/gazprombank/android/mobilebank/gie0.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-oks-information/api/v1/client/template/list` | body: `w07Var` (`w07`) | `BaseResponse<x07>` |

### 5.111 `feature-pension-transfer` (1 endpoint)

#### `bzv`

*Source:* `ru/gazprombank/android/mobilebank/bzv.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `media/ds/json/card/pensionMb/pensionMb.json` | - | `BaseResponse<dzv>` |

### 5.112 `feature-personal-financial-manager-api` (20 endpoints)

#### `rbw`

*Source:* `ru/gazprombank/android/mobilebank/rbw.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-pfm/api/v1/client/category/exclusion/create` | body: `baseRequest` (`BaseRequest<qfw>`) | `BaseResponse<Object>` |
| POST | `omni-pfm/api/v2/client/merchant/report` | body: `baseRequest` (`BaseRequest<ojx>`) | `BaseResponse<pjx>` |
| POST | `omni-pfm/api/v1/client/merchant/dynamic` | body: `baseRequest` (`BaseRequest<pbx>`) | `BaseResponse<qbx>` |
| POST | `omni-pfm/api/v1/client/category/plan/delete` | body: `baseRequest` (`BaseRequest<wgw>`) | `BaseResponse<U4Bz6SU43U8YKVfR47xsANSAs>` |
| POST | `omni-pfm/api/v1/client/debit/plan/create` | body: `baseRequest` (`BaseRequest<kxw>`) | `BaseResponse<U4Bz6SU43U8YKVfR47xsANSAs>` |
| POST | `omni-pfm/api/v4/client/category/report` | header: `x-widget-id` (`String`)<br>body: `baseRequest` (`BaseRequest<jix>`) | `BaseResponse<kix>` |
| POST | `omni-operation-history/api/v3/client/operation/list/category` | body: `baseRequest` (`BaseRequest<tjx>`) | `BaseResponse<ehh0>` |
| POST | `omni-pfm/api/v5/client/category/report` | header: `x-widget-id` (`String`)<br>body: `baseRequest` (`BaseRequest<jix>`) | `BaseResponse<clw>` |
| POST | `omni-pfm/api/v1/client/transaction/report` | body: `baseRequest` (`BaseRequest<xhx>`) | `BaseResponse<yhx>` |
| POST | `omni-pfm/api/v1/client/category/dynamic` | body: `baseRequest` (`BaseRequest<ehw>`) | `BaseResponse<fhw>` |
| POST | `omni-pfm/api/v1/client/category/exclusion/delete` | body: `baseRequest` (`BaseRequest<ofw>`) | `BaseResponse<Object>` |
| POST | `omni-operation-history/api/v3/client/operation/list/header` | body: `baseRequest` (`BaseRequest<rjx>`) | `BaseResponse<sjx>` |
| POST | `omni-operation-history/api/v3/client/operation/list/merchant` | body: `baseRequest` (`BaseRequest<tjx>`) | `BaseResponse<ehh0>` |
| POST | `omni-pfm/api/v1/client/merchant/report` | body: `baseRequest` (`BaseRequest<ojx>`) | `BaseResponse<pjx>` |
| POST | `omni-pfm/api/v1/client/merchant/overall/report` | body: `baseRequest` (`BaseRequest<fjx>`) | `BaseResponse<gjx>` |
| POST | `omni-pfm/api/v1/client/debit/plan/delete` | body: `baseRequest` (`BaseRequest<Unit>`) | `BaseResponse<U4Bz6SU43U8YKVfR47xsANSAs>` |
| POST | `omni-pfm/api/v1/client/category/plan/create` | body: `baseRequest` (`BaseRequest<xfw>`) | `BaseResponse<U4Bz6SU43U8YKVfR47xsANSAs>` |
| POST | `omni-pfm/api/v2/client/merchant/overall/report` | body: `baseRequest` (`BaseRequest<fjx>`) | `BaseResponse<gjx>` |

#### `aix`

*Source:* `ru/gazprombank/android/mobilebank/aix.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | *(dynamic URL)* | url: dynamic (`@Url`) | `BaseResponse<mgw>` |
| GET | *(dynamic URL)* | url: dynamic (`@Url`) | `BaseResponse<ixw>` |

### 5.113 `feature-point-loyalty-history` (3 endpoints)

#### `qpe`

*Source:* `ru/gazprombank/android/mobilebank/qpe.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-operation-history/api/v1/client/operation/list/cashback` | body: `baseRequest` (`BaseRequest<a0a>`) | `BaseResponse<h0a>` |
| POST | `omni-operation-history/api/v2/client/operation/list/cashback` | body: `baseRequest` (`BaseRequest<g0a>`) | `BaseResponse<i0a>` |

#### `pw9`

*Source:* `ru/gazprombank/android/mobilebank/pw9.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-oks-loyalty/api/v1/client/expense/bonuses` | body: `baseRequest` (`BaseRequest<sw9>`) | `BaseResponse<tw9>` |

### 5.114 `feature-point-loyalty-v2-base` (6 endpoints)

#### `wcl`

*Source:* `ru/gazprombank/android/mobilebank/wcl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `media/ds/json/infoBPL/infoForBPLForAndroid/infoForBPLForAndroid.json` | - | `BaseResponse<nel>` |
| GET | `media/ds/json/infoBPL/informerForGPBLite/informerForGPBLite.json` | - | `BaseResponse<nel>` |

#### `ox61hDTSiW4m7`

*Source:* `ru/gazprombank/android/mobilebank/ox61hDTSiW4m7.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-oks-loyalty/api/v2/client/card/loyalty/list` | body: `baseRequest` (`BaseRequest<bd3>`) | `BaseResponse<tf6ZxGFPB7XYBJ>` |

#### `t64`

*Source:* `ru/gazprombank/android/mobilebank/t64.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-oks-loyalty/api/v1/client/expense/rates` | body: `baseRequest` (`BaseRequest<bd3>`) | `BaseResponse<v64>` |

#### `tg4`

*Source:* `ru/gazprombank/android/mobilebank/tg4.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `media/ds/json/default/QuestionsAndAnswersGPBLite/QuestionsAndAnswersGPBLite.json` | - | `BaseResponse<eji>` |

#### `ynj`

*Source:* `ru/gazprombank/android/mobilebank/ynj.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-oks-loyalty/api/v2/client/bonus/balance/list` | header: `x-widget-id` (`String`)<br>body: `baseRequest` (`BaseRequest<g5HfkoK8wjs5Mb1U>`) | `BaseResponse<b9HGBsUOyJ>` |

### 5.115 `feature-point-loyalty-v2-cashback-category` (2 endpoints)

#### `lV0ZWaJiBrc4Axg7gxlLbf7wGt`

*Source:* `ru/gazprombank/android/mobilebank/lV0ZWaJiBrc4Axg7gxlLbf7wGt.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-one-step-will/api/v1/will/loyalty/select-category` | body: `baseRequest` (`BaseRequest<hs90>`) | `BaseResponse<is90>` |
| POST | `omni-oks-loyalty-categories/api/v1/client/loyal/category/list` | body: `baseRequest` (`BaseRequest<bd3>`) | `BaseResponse<rEEj6YFOpKV01Z8P>` |

### 5.116 `feature-point-loyalty-v2-levels` (3 endpoints)

#### `f7sl3BGyqWsIrDeqLJ3ubXP8VQ67i`

*Source:* `ru/gazprombank/android/mobilebank/f7sl3BGyqWsIrDeqLJ3ubXP8VQ67i.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `media/mobile/json/infoBPL/ConditionsForBPL/ConditionsForBPL.json` | - | `BaseResponse<nLd1GIYg3lkK3Db16rZWSycc>` |
| GET | `media/mobile/json/infoBPL/liteConditionsForBPL/liteConditionsForBPL.json` | - | `BaseResponse<nLd1GIYg3lkK3Db16rZWSycc>` |

#### `q2i`

*Source:* `ru/gazprombank/android/mobilebank/q2i.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-oks-loyalty/api/v1/client/bonus/level` | body: `baseRequest` (`BaseRequest<bd3>`) | `BaseResponse<p2i>` |

### 5.117 `feature-point-loyalty-v2-levels-info` (1 endpoint)

#### `a3i`

*Source:* `ru/gazprombank/android/mobilebank/a3i.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-oks-loyalty/api/v1/client/program/loyalty` | body: `baseRequest` (`BaseRequest<l4i>`) | `BaseResponse<m4i>` |

### 5.118 `feature-point-loyalty-v2-main` (2 endpoints)

#### `Ht1ffqABKvaSe`

*Source:* `ru/gazprombank/android/mobilebank/Ht1ffqABKvaSe.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-operation-history/api/v1/client/operation/list/cashback/overall` | body: `baseRequest` (`BaseRequest<RIqnSGTFIr39iGxBEa>`) | `BaseResponse<AY1JYZYxaZGMVGDd>` |

#### `d9w`

*Source:* `ru/gazprombank/android/mobilebank/d9w.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-information-action/api/v1/action/personal-offers` | body: `baseRequest` (`BaseRequest<bd3>`) | `BaseResponse<l9w>` |

### 5.119 `feature-premium` (6 endpoints)

#### `v8z`

*Source:* `ru/gazprombank/android/mobilebank/v8z.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-operation/api/v1/scenario/selected` | body: `baseRequest` (`BaseRequest<SelectedRequestData>`) | `BaseResponse<Object>` |
| POST | `omni-operation/api/v1/scenario/execute/gazprom-bonus` | header: `GPB-sign` (`String`)<br>body: `baseRequest` (`BaseRequest<ExecuteRequestData>`) | `BaseResponse<ExecuteResponseData>` |

#### `xcl`

*Source:* `ru/gazprombank/android/mobilebank/xcl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `media/mobile/json/premium/conciergeApp/conciergeApp.json` | - | `sIDjhQ3LGVrk7LvrTVJAUYOfNx` |
| GET | `media/default/json/premium/PremiumDetails/PremiumDetails.json` | - | `paz` |

#### `w05`

*Source:* `ru/gazprombank/android/mobilebank/w05.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | *(dynamic URL)* | url: dynamic (`@Url`) | `ResponseBody` |

#### `wez`

*Source:* `ru/gazprombank/android/mobilebank/wez.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `omni-premium-insurance/api/v1/client/premium-insurance/info` | query: `meta_channel` (`String`) | `BaseResponse<ylz>` |

### 5.120 `feature-premium-fin-plan` (3 endpoints)

#### `te5`

*Source:* `ru/gazprombank/android/mobilebank/te5.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-premium-financial-plan/api/v1/client/getpfp` | query: `meta_channel` (`String`)<br>body: `df5Var` (`df5`) | `BaseResponse<ef5>` |
| GET | `omni-premium-financial-plan/api/v1/client/report/get` | query: `meta_channel` (`String`) | `BaseResponse<zf5>` |
| POST | `omni-premium-financial-plan/api/v1/client/report/generate` | query: `meta_channel` (`String`)<br>body: `vi6Var` (`vi6`) | `BaseResponse<wi6>` |

### 5.121 `feature-premium-manager` (2 endpoints)

#### `xnk`

*Source:* `ru/gazprombank/android/mobilebank/xnk.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `omni-client-manager/api/v1/client/manager/info` | query: `meta_channel` (`String`) | `BaseResponse<mpk>` |
| POST | `omni-client-manager/api/v1/client/event/send` | body: `baseRequest` (`BaseRequest<DZ1HGITCLF2S87sqMh8dFEDXKxHFX>`) | `BaseResponse<uq3REmXpfTJExNfvoI>` |

### 5.122 `feature-premium-offers` (4 endpoints)

#### `srp`

*Source:* `ru/gazprombank/android/mobilebank/srp.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-partner-offer/api/v1/client/partner-offer/sendClientInfo` | body: `baseRequest` (`BaseRequest<EFwL4uAWFUZKd0oG1KVg91yzXpx>`) | `BaseResponse<Object>` |
| POST | `omni-partner-offer/api/v1/client/partner-offer/getBankPromoActions` | body: `baseRequest` (`BaseRequest<Object>`) | `BaseResponse<BqaUICEklWxUNVmn>` |
| POST | `omni-partner-offer/api/v1/client/partner-offer/info` | query: `meta_channel` (`String`)<br>body: `obj` (`Object`) | `BaseResponse<hiu>` |
| POST | `omni-one-step-will/api/v1/will/opl/accept-action` | body: `baseRequest` (`BaseRequest<ppp>`) | `BaseResponse<Object>` |

### 5.123 `feature-private-investments` (4 endpoints)

#### `n200`

*Source:* `ru/gazprombank/android/mobilebank/n200.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-oks-information/api/v1/client/asset/info` | body: `baseRequest` (`BaseRequest<dw6>`) | `BaseResponse<G9Hn3DjNqDbCcEyyIqAdNymlf8j5H>` |
| POST | `omni-oks-information/api/v1/client/asset/list` | header: `In-App-Request-Cooldown` (`boolean`)<br>body: `ly6Var` (`ly6`) | `BaseResponse<oy6>` |
| POST | `omni-investments-private/api/v1/client/asset/list` | header: `In-App-Request-Cooldown` (`boolean`)<br>body: `ly6Var` (`ly6`) | `BaseResponse<oy6>` |
| POST | `omni-investments-private/api/v1/client/asset/info` | body: `baseRequest` (`BaseRequest<dw6>`) | `BaseResponse<G9Hn3DjNqDbCcEyyIqAdNymlf8j5H>` |

### 5.124 `feature-private-service-package` (3 endpoints)

#### `rf90`

*Source:* `ru/gazprombank/android/mobilebank/rf90.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-privileges-private/api/v1/client/privileges/list` | body: `baseRequest` (`BaseRequest<JucgWfzH0LeRsjjO7Ni8hM1s9uR>`) | `BaseResponse<List<ClientPrivilegesScreenResponse>>` |
| POST | `omni-privileges-private/api/v1/client/privileges/info` | body: `baseRequest` (`BaseRequest<bd3>`) | `BaseResponse<PrivilegesInfoResponse>` |

#### `z8MDpbxMN9U07uX3JjC`

*Source:* `ru/gazprombank/android/mobilebank/z8MDpbxMN9U07uX3JjC.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-privileges-private/api/v1/client/privilege/accruals` | body: `baseRequest` (`BaseRequest<q600>`) | `BaseResponse<PrivilegeAccrualsResponse>` |

### 5.125 `feature-product-card` (16 endpoints)

#### `do6NiX18ocdun938qBsRG5`

*Source:* `ru/gazprombank/android/mobilebank/do6NiX18ocdun938qBsRG5.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-oks-information/api/v1/client/card/limit/list` | body: `baseRequest` (`BaseRequest<L9y9g87MpJlt>`) | `BaseResponse<AnrVqWpsPspLpeEfgaxyi41EPU>` |
| POST | `omni-personalization/api/v1/personal/setProductName` | body: `baseRequest` (`BaseRequest<fa10>`) | `BaseResponse<Object>` |
| POST | `omni-oks-requisites/api/v1/partner/card/partNum` | body: `baseRequest` (`BaseRequest<ExtIdRequestData>`) | `BaseResponse<CardPartNumberData>` |
| POST | `omni-one-step-will/api/v1/will/cards/limit` | body: `zcqVar` (`zcq`) | `BaseResponse<Object>` |
| POST | `omni-oks-dc-operation/api/v1/client/card/service/operation/list` | body: `baseRequest` (`BaseRequest<ndSVPHYv5kcidAEOCh8XjFUy7g>`) | `BaseResponse<I3NA2egduPi7ImPCusaTJ2>` |
| POST | `/inet-services/NewDbo/action/transfer` | query: `action` (`String`)<br>body: `baseRequest` (`BaseRequest<ExtIdRequestData>`) | `CardTransferResponse` |
| POST | `omni-oks-information/api/v2/client/order/{type}/list` | path: `type` (`String`)<br>body: `baseRequest` (`BaseRequest<d810>`) | `BaseResponse<e810>` |
| POST | `omni-one-step-will/api/v1/will/cards/geo` | body: `zcqVar` (`zcq`) | `BaseResponse<Object>` |
| POST | `omni-oks-requisites/api/v1/partner/card/cvv` | body: `baseRequest` (`BaseRequest<ExtIdRequestData>`) | `BaseResponse<CardCvvData>` |
| POST | `omni-oks-information/api/v2/client/{type}/list` | path: `type` (`String`)<br>header: `In-App-Request-Cooldown` (`boolean`)<br>body: `baseRequest` (`BaseRequest<bd3>`) | `BaseResponse<a610<CardInfo>>` |
| POST | `omni-one-step-will/api/v1/will/cards/secure` | body: `zcqVar` (`zcq`) | `BaseResponse<Object>` |
| POST | `omni-one-step-will/api/v1/will/cards/block` | body: `zcqVar` (`zcq`) | `BaseResponse<Object>` |
| POST | `omni-personalization/api/v1/personal/setFavouriteProduct` | body: `baseRequest` (`BaseRequest<ly00>`) | `BaseResponse<Object>` |
| POST | `omni-oks-information/api/v2/client/{type}/info` | path: `type` (`String`)<br>header: `In-App-Request-Cooldown` (`boolean`)<br>body: `baseRequest` (`BaseRequest<ExtIdRequestData>`) | `BaseResponse<n310<CardInfo>>` |
| POST | `omni-oks-information/api/v1/client/card/restriction/list` | body: `baseRequest` (`BaseRequest<ExtIdRequestData>`) | `BaseResponse<ePT1m86jLS2BWXXkmrS>` |
| POST | `omni-personalization/api/v1/personal/setProductVisibility` | body: `baseRequest` (`BaseRequest<l210>`) | `BaseResponse<Object>` |

### 5.126 `feature-product-card-reissue-api` (2 endpoints)

#### `t850`

*Source:* `ru/gazprombank/android/mobilebank/t850.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-information-product-catalog/api/v1/products/reissue` | body: `r4YMQi8MlHQw3Ewmp` (`R4YMQi8MlHQw3Ewmp`) | `BaseResponse<POBVb1ZYCiDQgqhaEAPwYg6HK>` |
| POST | `omni-oks-information/api/v1/client/cards/reissue/info` | body: `baseRequest` (`BaseRequest<ExtIdRequestData>`) | `BaseResponse<FQ2JFU3fvTSWvFM1BKp3AAGh>` |

### 5.127 `feature-product-cards` (2 endpoints)

#### `LiEOxZDUgO39k0BMlTQ`

*Source:* `ru/gazprombank/android/mobilebank/LiEOxZDUgO39k0BMlTQ.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/media/mobile/json/card/cardDefaultSettings/cardDefaultSettings.json` | - | `BaseResponse<EZlJhiRgBBF6lZk9sJhWKU6>` |

#### `sj90`

*Source:* `ru/gazprombank/android/mobilebank/sj90.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-information-product-catalog/api/v1/products/service_rate` | body: `baseRequest` (`BaseRequest<mk90>`) | `BaseResponse<ok90>` |

### 5.128 `feature-product-credit-early-repayments` (1 endpoint)

#### `gm2`

*Source:* `ru/gazprombank/android/mobilebank/gm2.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-oks-information/api/v2/client/credit/prepayment/list` | body: `baseRequest` (`BaseRequest<no2>`) | `BaseResponse<oo2>` |

### 5.129 `feature-product-credit-overdue-debt` (2 endpoints)

#### `MT3rGhtatZM0tBnYPdAJes4qifq`

*Source:* `ru/gazprombank/android/mobilebank/MT3rGhtatZM0tBnYPdAJes4qifq.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/omni-information-refinance/api/v1/client/credit/promised-payment/available-days` | body: `baseRequest` (`BaseRequest<l320>`) | `BaseResponse<m320>` |
| POST | `/omni-information-refinance/api/v1/client/credit/promised-payment/send` | body: `baseRequest` (`BaseRequest<p320>`) | `BaseResponse<Object>` |

### 5.130 `feature-product-credit-schedule-payment` (1 endpoint)

#### `FxAkKXW7KUlmxdLp3Ua34`

*Source:* `ru/gazprombank/android/mobilebank/FxAkKXW7KUlmxdLp3Ua34.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-oks-information/api/v2/client/credit/schedule` | body: `baseRequest` (`BaseRequest<ExtIdRequestData>`) | `BaseResponse<DOTGi36NirWDUCltfYTWrj>` |

### 5.131 `feature-product-deposit-account` (1 endpoint)

#### `r1f`

*Source:* `ru/gazprombank/android/mobilebank/r1f.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `{path}` | path: `path` (`String`) | `veh0` |

### 5.132 `feature-products` (1 endpoint)

#### `svl`

*Source:* `ru/gazprombank/android/mobilebank/svl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `mbt-migrator/api/v1/status` | body: `wy6Var` (`wy6`) | `BaseResponse<xy6>` |

### 5.133 `feature-products-api` (18 endpoints)

#### `gSN85DUgj4Dk7GE9q`

*Source:* `ru/gazprombank/android/mobilebank/gSN85DUgj4Dk7GE9q.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/omni-information-refinance/api/v1/client/order/refin/list` | body: `baseRequest` (`BaseRequest<BSE5tUNTMLW7vV>`) | `BaseResponse<QNN40JsXcz7OphDADZn3>` |
| POST | `omni-oks-information/api/v2/client/{type}/info` | path: `type` (`String`)<br>body: `baseRequest` (`BaseRequest<ExtIdRequestData>`) | `BaseResponse<n310<u2AoFmHRMS>>` |
| POST | `omni-oks-information/api/v2/client/{type}/list` | path: `type` (`String`)<br>header: `In-App-Request-Cooldown` (`boolean`)<br>body: `baseRequest` (`BaseRequest<bd3>`) | `BaseResponse<a610<u2AoFmHRMS>>` |
| POST | `omni-information-loan/api/v1/client/order/list` | header: `In-App-Request-Cooldown` (`boolean`)<br>body: `metaRequest` (`MetaRequest`) | `BaseResponse<e810>` |
| POST | `omni-oks-information/api/v2/client/order/{type}/list` | path: `type` (`String`)<br>header: `In-App-Request-Cooldown` (`boolean`)<br>body: `baseRequest` (`BaseRequest<vbA6l43OgKunGMhF8kQFnps3W1DE>`) | `BaseResponse<e810>` |
| POST | `omni-credit-detail/api/v1/client/credit/info` | body: `baseRequest` (`BaseRequest<ExtIdRequestData>`) | `BaseResponse<n310<u2AoFmHRMS>>` |

#### `pcVOmAM6NQ8bcUnlLA7vmIR`

*Source:* `ru/gazprombank/android/mobilebank/pcVOmAM6NQ8bcUnlLA7vmIR.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-personalization/api/v1/personal/setProductName` | body: `baseRequest` (`BaseRequest<fa10>`) | `BaseResponse<Object>` |
| POST | `omni-personalization/api/v1/personal/setFavouriteProduct` | body: `baseRequest` (`BaseRequest<ly00>`) | `BaseResponse<Object>` |
| POST | `omni-personalization/api/v1/personal/setProductVisibility` | body: `baseRequest` (`BaseRequest<xa10>`) | `BaseResponse<Object>` |
| POST | `omni-personalization/api/v1/personal/setProductVisibility` | body: `baseRequest` (`BaseRequest<l210>`) | `BaseResponse<Object>` |

#### `MHHCWNh98E43qWa8XeBG7k`

*Source:* `ru/gazprombank/android/mobilebank/MHHCWNh98E43qWa8XeBG7k.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-oks-information/api/v2/client/{type}/list` | path: `type` (`String`)<br>header: `In-App-Request-Cooldown` (`boolean`)<br>body: `baseRequest` (`BaseRequest<bd3>`) | `BaseResponse<a610<CgWzQMY5Gxit0hb5V8wpxB>>` |
| POST | `omni-oks-information/api/v2/client/{type}/info` | path: `type` (`String`)<br>body: `baseRequest` (`BaseRequest<ExtIdRequestData>`) | `BaseResponse<n310<CgWzQMY5Gxit0hb5V8wpxB>>` |

#### `gixJ7fMd6BR3JkWoiw036hK4O`

*Source:* `ru/gazprombank/android/mobilebank/gixJ7fMd6BR3JkWoiw036hK4O.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-oks-information/api/v2/client/{type}/info` | path: `type` (`String`)<br>body: `baseRequest` (`BaseRequest<ExtIdRequestData>`) | `BaseResponse<n310<CgWzQMY5Gxit0hb5V8wpxB>>` |
| POST | `omni-oks-information/api/v2/client/{type}/list` | path: `type` (`String`)<br>header: `In-App-Request-Cooldown` (`boolean`)<br>body: `baseRequest` (`BaseRequest<bd3>`) | `BaseResponse<a610<CgWzQMY5Gxit0hb5V8wpxB>>` |

#### `m8`

*Source:* `ru/gazprombank/android/mobilebank/m8.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-oks-information/api/v2/client/{type}/info` | path: `type` (`String`)<br>body: `baseRequest` (`BaseRequest<ExtIdRequestData>`) | `BaseResponse<n310<mc>>` |
| POST | `omni-oks-information/api/v2/client/{type}/list` | path: `type` (`String`)<br>header: `In-App-Request-Cooldown` (`boolean`)<br>body: `baseRequest` (`BaseRequest<bd3>`) | `BaseResponse<a610<mc>>` |

#### `TKFqoggpRM9u9p580470`

*Source:* `ru/gazprombank/android/mobilebank/TKFqoggpRM9u9p580470.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-information-account/api/v1/client/account/list` | header: `In-App-Request-Cooldown` (`boolean`)<br>body: `baseRequest` (`BaseRequest<bd3>`) | `BaseResponse<a610<CgWzQMY5Gxit0hb5V8wpxB>>` |

#### `ba10`

*Source:* `ru/gazprombank/android/mobilebank/ba10.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-personalization/api/v1/personal/setProductsSettings` | body: `baseRequest` (`BaseRequest<f370>`) | `BaseResponse<Object>` |

### 5.134 `feature-profile` (1 endpoint)

#### `FWd7GOCnWdG6pSe2hopWSoj`

*Source:* `ru/gazprombank/android/mobilebank/FWd7GOCnWdG6pSe2hopWSoj.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `omni-limit/api/v1/limit/list` | query: `meta_channel` (`String`) | `BaseResponse<JiFJqskKdbQJjKu7rhDXH>` |

### 5.135 `feature-promotion` (2 endpoints)

#### `dw20`

*Source:* `ru/gazprombank/android/mobilebank/dw20.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/media/mobile/json/card/debitCardFrk4EachDayLite/debitCardFrk4EachDayLite.json` | - | `BaseResponse<ey20>` |
| GET | `/media/mobile/json/card/debitCardFrk4EachDay/debitCardFrk4EachDay.json` | - | `BaseResponse<ey20>` |

### 5.136 `feature-qr` (2 endpoints)

#### `v630`

*Source:* `ru/gazprombank/android/mobilebank/v630.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `passport/gpb/authenticate` | query: `realm` (`String`)<br>query: `authIndexType` (`String`)<br>query: `authIndexValue` (`String`)<br>body: `wjpVar` (`wjp`) | `BaseResponse<Object>` |
| POST | `passport/gpb/authenticate` | query: `realm` (`String`)<br>query: `authIndexType` (`String`)<br>query: `authIndexValue` (`String`)<br>body: `ttYaSLXwW2DsVegK92i` (`TtYaSLXwW2DsVegK92i`) | `BaseResponse<U4Bz6SU43U8YKVfR47xsANSAs>` |

### 5.137 `feature-qr-scanner` (2 endpoints)

#### `f830`

*Source:* `ru/gazprombank/android/mobilebank/f830.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-oks-info-transfer/api/v1/client/settings/list` | body: `kg30Var` (`kg30`) | `BaseResponse<og30>` |
| POST | `omni-oks-information/api/v1/scenario/search/qr-code` | body: `s930Var` (`s930`) | `BaseResponse<t930>` |

### 5.138 `feature-realty-loan-credit` (4 endpoints)

#### `zq40`

*Source:* `ru/gazprombank/android/mobilebank/zq40.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/omni-oks-adapter-auto-credit/api/v1/application/offer/calc/info` | body: `baseRequest` (`BaseRequest<FEHIffyO2TiYmXNMKv6l2kF>`) | `BaseResponse<hxrdAGtZz7iAut5eWjgCat>` |
| POST | `/omni-oks-adapter-auto-credit/api/v1/application/offer/check-possibility` | body: `baseRequest` (`BaseRequest<ScenarioId>`) | `BaseResponse<Object>` |
| POST | `/omni-oks-secured-loan/api/v1/application/kz/check-possibility` | body: `baseRequest` (`BaseRequest<ScenarioId>`) | `BaseResponse<Object>` |
| POST | `/omni-oks-secured-loan/api/v1/application/kz/calc/info` | body: `baseRequest` (`BaseRequest<dq40>`) | `BaseResponse<eq40>` |

### 5.139 `feature-recovery-notification` (1 endpoint)

#### `yw40`

*Source:* `ru/gazprombank/android/mobilebank/yw40.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-notification-adapter/api/v1/request/create` | body: `baseRequest` (`BaseRequest<zw40>`) | `BaseResponse<U4Bz6SU43U8YKVfR47xsANSAs>` |

### 5.140 `feature-referral-program` (4 endpoints)

#### `e050`

*Source:* `ru/gazprombank/android/mobilebank/e050.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-oks-referral-program/api/v1/client/referral-recommendation/list` | body: `baseRequest` (`BaseRequest<zt40>`) | `BaseResponse<au40>` |
| POST | `omni-oks-referral-program/api/v1/client/referral-product/list` | body: `iCNxrIMWdobh4HQrwHHTVBC9pfhic` (`ICNxrIMWdobh4HQrwHHTVBC9pfhic`) | `BaseResponse<bl10>` |
| POST | `omni-oks-referral-program/api/v1/client/referral-product/conditions` | body: `baseRequest` (`BaseRequest<pt00>`) | `BaseResponse<xw00>` |
| POST | `omni-oks-referral-program/api/v1/client/referral-product/link` | body: `baseRequest` (`BaseRequest<s0a0>`) | `BaseResponse<z0a0>` |

### 5.141 `feature-safe-deal` (2 endpoints)

#### `xx60`

*Source:* `ru/gazprombank/android/mobilebank/xx60.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `omni-information-mortgage/api/v1/office/city/list` | query: `meta_channel` (`String`) | `BaseResponse<nsm>` |

#### `yw60`

*Source:* `ru/gazprombank/android/mobilebank/yw60.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/media/default/json/default/safe_deal_info/safe_deal_info.json` | - | `BaseResponse<rw60>` |

### 5.142 `feature-salary-card` (1 endpoint)

#### `e270`

*Source:* `ru/gazprombank/android/mobilebank/e270.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/media/mobile/json/card/makeSalaryCard/makeSalaryCard.json` | - | `BaseResponse<o270>` |

### 5.143 `feature-salary-now` (5 endpoints)

#### `kju`

*Source:* `ru/gazprombank/android/mobilebank/kju.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `zp-instant-pay/api/v1/webview/url` | body: `baseRequest` (`BaseRequest<vju>`) | `BaseResponse<wju>` |
| POST | `zp-instant-pay/api/v1/webview/url/repayment` | body: `baseRequest` (`BaseRequest<bd3>`) | `BaseResponse<hju>` |

#### `RWGKl2wSuz9VKRyfPlFQS0wzG2`

*Source:* `ru/gazprombank/android/mobilebank/RWGKl2wSuz9VKRyfPlFQS0wzG2.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `zp-instant-pay/api/v1/calculator/commission` | body: `baseRequest` (`BaseRequest<bd3>`) | `BaseResponse<KSNOWFzdS0wA>` |

#### `jui`

*Source:* `ru/gazprombank/android/mobilebank/jui.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `zp-instant-pay/api/v1/client/status` | body: `baseRequest` (`BaseRequest<bd3>`) | `BaseResponse<qui>` |

#### `m420`

*Source:* `ru/gazprombank/android/mobilebank/m420.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `media/mobile/json/zp_instant/moneyInAdvance/moneyInAdvance.json` | - | `BaseResponse<sh20>` |

### 5.144 `feature-search-address` (1 endpoint)

#### `nq70`

*Source:* `ru/gazprombank/android/mobilebank/nq70.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `adapter-oks-will/api/v1/dadata/search/address` | query: `query` (`String`) | `BaseResponse<gocuxrqRCU1>` |

### 5.145 `feature-self-employed` (1 endpoint)

#### `rw80`

*Source:* `ru/gazprombank/android/mobilebank/rw80.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | *(dynamic URL)* | url: dynamic (`@Url`) | `BaseResponse<zb4>` |

### 5.146 `feature-settings` (2 endpoints)

#### `nfk`

*Source:* `ru/gazprombank/android/mobilebank/nfk.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `omni-personalization/api/v2/personal/getBlocksSettings` | query: `default` (`boolean`)<br>query: `meta_channel` (`String`) | `BaseResponse<g3PLHw4tqERyLxwWjO26Mw>` |
| POST | `omni-personalization/api/v2/personal/setBlocksSettings` | body: `baseRequest` (`BaseRequest<g3PLHw4tqERyLxwWjO26Mw>`) | `BaseResponse<Object>` |

### 5.147 `feature-settings-api` (1 endpoint)

#### `ocq`

*Source:* `ru/gazprombank/android/mobilebank/ocq.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-feedback/api/v1/survey` | body: `baseRequest` (`BaseRequest<p0f0>`) | `BaseResponse<Object>` |

### 5.148 `feature-shortlinks` (1 endpoint)

#### `t5a0`

*Source:* `ru/gazprombank/android/mobilebank/t5a0.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | *(dynamic URL)* | url: dynamic (`@Url`) | `Unit` |

### 5.149 `feature-signing-documents` (4 endpoints)

#### `mla0`

*Source:* `ru/gazprombank/android/mobilebank/mla0.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-information-digital-sign/api/v1/document/download` | body: `baseRequest` (`BaseRequest<tla0>`) | `ResponseBody` |
| POST | `omni-information-digital-sign/api/v1/document/send` | body: `baseRequest` (`BaseRequest<lna0>`) | `BaseResponse<mna0>` |
| POST | `omni-pep-orders/api/v1/requires/pep` | body: `baseRequest` (`BaseRequest<Unit>`) | `BaseResponse<p07>` |
| POST | `omni-information-digital-sign/api/v1/document/list` | body: `baseRequest` (`BaseRequest<q07>`) | `BaseResponse<ama0>` |

### 5.150 `feature-simple-electronic-signature` (3 endpoints)

#### `pp60`

*Source:* `ru/gazprombank/android/mobilebank/pp60.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | *(dynamic URL)* | body: `xp60Var` (`xp60<m2f>`)<br>url: dynamic (`@Url`) | `BaseResponse<tp60>` |
| POST | *(dynamic URL)* | body: `xp60Var` (`xp60<xia0>`)<br>url: dynamic (`@Url`) | `BaseResponse<yia0>` |

#### `kr6`

*Source:* `ru/gazprombank/android/mobilebank/kr6.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | *(dynamic URL)* | header-map: `Map<String, String>`<br>body: `registrationRequest` (`RegistrationRequest`)<br>url: dynamic (`@Url`) | `BaseResponse<Data>` |

### 5.151 `feature-slides` (4 endpoints)

#### `g2b0`

*Source:* `ru/gazprombank/android/mobilebank/g2b0.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-education/api/v2/introslide/filter` | body: `baseRequest` (`BaseRequest<e4g>`) | `BaseResponse<f4g>` |
| POST | `omni-education/api/v1/introslide/filter` | body: `baseRequest` (`BaseRequest<m4g>`) | `BaseResponse<g4g>` |
| POST | `omni-education/api/v1/introslide/filter` | body: `baseRequest` (`BaseRequest<m4g>`) | `BaseResponse<n4g>` |
| POST | `omni-education/api/v1/introslide/filter` | body: `baseRequest` (`BaseRequest<l4g>`) | `BaseResponse<g4g>` |

### 5.152 `feature-smft` (1 endpoint)

#### `pfq`

*Source:* `ru/gazprombank/android/mobilebank/pfq.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-smft/api/v1/event/send` | body: `v190Var` (`v190`) | `BaseResponse<Object>` |

### 5.153 `feature-storefront` (4 endpoints)

#### `ih5`

*Source:* `ru/gazprombank/android/mobilebank/ih5.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-oks-loyalty/api/v1/client/subscriptions/status` | body: `baseRequest` (`BaseRequest<bd3>`) | `BaseResponse<cuc0>` |
| POST | `omni-storefront/api/v1/storefront/filter` | body: `baseRequest` (`BaseRequest<ph5>`) | `BaseResponse<qh5>` |

#### `h6c0`

*Source:* `ru/gazprombank/android/mobilebank/h6c0.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-storefront/api/v1/storefront/filter` | body: `baseRequest` (`BaseRequest<e7c0>`) | `BaseResponse<f7c0>` |

#### `pi5`

*Source:* `ru/gazprombank/android/mobilebank/pi5.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-partner/api/v1/session/get` | body: `ri5Var` (`ri5`) | `BaseResponse<rh5>` |

### 5.154 `feature-survey-remote-source` (2 endpoints)

#### `a6d0`

*Source:* `ru/gazprombank/android/mobilebank/a6d0.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-feedback/api/v1/survey/info` | body: `baseRequest` (`BaseRequest<t07>`) | `BaseResponse<u07>` |
| POST | `omni-feedback/api/v1/survey` | body: `baseRequest` (`BaseRequest<h370>`) | `BaseResponse<Object>` |

### 5.155 `feature-surveys-section` (3 endpoints)

#### `hfd0`

*Source:* `ru/gazprombank/android/mobilebank/hfd0.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-feedback/api/v2/survey/list` | header: `In-App-Request-Cooldown` (`boolean`)<br>body: `baseRequest` (`BaseRequest<bd3>`) | `BaseResponse<ggd0>` |
| POST | `omni-feedback/api/v2/survey/saveScreen` | header: `In-App-Request-Cooldown` (`boolean`)<br>body: `baseRequest` (`BaseRequest<i370>`) | `BaseResponse<icd0>` |
| POST | `omni-feedback/api/v2/survey/codeInit` | header: `In-App-Request-Cooldown` (`boolean`)<br>body: `baseRequest` (`BaseRequest<v07>`) | `BaseResponse<icd0>` |

### 5.156 `feature-sweet-card` (1 endpoint)

#### `sjd0`

*Source:* `ru/gazprombank/android/mobilebank/sjd0.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `passport/oauth2/auth?auth-org=/b2c/person&auth-service=sweetcard&client_id=sweetcard%40app.b2b.gazprombank.ru&ForceAuth=true&redirect_uri=https%3A//gpbloyalty.ru/&response_type=code&scope=openid` | query: `state` (`String`) | `String` |

### 5.157 `feature-sync-settings` (2 endpoints)

#### `pqd0`

*Source:* `ru/gazprombank/android/mobilebank/pqd0.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `omni-personalization/api/v1/personal/getUserSettings` | - | `BaseResponse<t5i0>` |
| POST | `omni-personalization/api/v1/personal/setUserSettings` | body: `baseRequest` (`BaseRequest<t5i0>`) | `BaseResponse<Object>` |

### 5.158 `feature-transfer-c2b-subscribes` (1 endpoint)

#### `DFgtywlERca5V`

*Source:* `ru/gazprombank/android/mobilebank/DFgtywlERca5V.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-oks-info-transfer/api/v1/client/subscription/list` | body: `baseRequest` (`BaseRequest<bd3>`) | `BaseResponse<gtc0>` |

### 5.159 `feature-transfer-individual-details` (1 endpoint)

#### `wr70`

*Source:* `ru/gazprombank/android/mobilebank/wr70.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `adapter-oks-will/api/v1/dadata/search/bank/bic?status=ACTIVE` | query: `query` (`String`) | `BaseResponse<xr70>` |

### 5.160 `feature-transfer-me2me` (1 endpoint)

#### `wjVsnVD2n4euJWG5zD`

*Source:* `ru/gazprombank/android/mobilebank/wjVsnVD2n4euJWG5zD.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-oks-info-transfer/api/v1/client/transfer/list` | header: `In-App-Request-Cooldown` (`boolean`)<br>body: `baseRequest` (`BaseRequest<bd3>`) | `BaseResponse<dfg0>` |

### 5.161 `feature-transfers-setting` (2 endpoints)

#### `ikg0`

*Source:* `ru/gazprombank/android/mobilebank/ikg0.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-oks-information/api/v1/client/agreement/check` | body: `baseRequest` (`BaseRequest<GetTransfersSettingsRequestData>`) | `BaseResponse<m17>` |

#### `ja70`

*Source:* `ru/gazprombank/android/mobilebank/ja70.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-oks-info-transfer/api/v1/client/card/bindings` | body: `baseRequest` (`BaseRequest<bd3>`) | `BaseResponse<y970>` |

### 5.162 `feature-update` (1 endpoint)

#### `wsh0`

*Source:* `ru/gazprombank/android/mobilebank/wsh0.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-storefront/api/v1/introslide/filter` | body: `baseRequest` (`BaseRequest<pth0>`) | `BaseResponse<qth0>` |

### 5.163 `feature-user-biometrics` (1 endpoint)

#### `k2tDifOwfI`

*Source:* `ru/gazprombank/android/mobilebank/k2tDifOwfI.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-ebs-information-bio/api/v1/client/status` | body: `l1krVoc4WCoe` (`L1krVoc4WCoe`) | `BaseResponse<Upu12r48xx>` |

### 5.164 `feature-voluntary-insurance` (1 endpoint)

#### `kyi0`

*Source:* `ru/gazprombank/android/mobilebank/kyi0.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-information-mortgage/api/v1/mortgage/insurance/boxes/rates/info` | body: `baseRequest` (`BaseRequest<tyi0>`) | `BaseResponse<uyi0>` |

### 5.165 `feature-webview` (1 endpoint)

#### `e6j0`

*Source:* `ru/gazprombank/android/mobilebank/e6j0.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `adapter-oks-will/api/v1/prepare` | body: `h8j0Var` (`h8j0`) | `BaseResponse<l8j0>` |

### 5.166 `storefront-blocks` (1 endpoint)

#### `bkh0`

*Source:* `ru/gazprombank/android/mobilebank/bkh0.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | *(dynamic URL)* | header-map: `Map<String, String>`<br>body: `fkh0Var` (`fkh0`)<br>url: dynamic (`@Url`) | `BaseResponse<okh0>` |

### 5.167 `transfer-core-api` (5 endpoints)

#### `IDwTransferApi`

*Source:* `ru/gazprombank/mobile/bank/transfer_core_api/IDwTransferApi.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-operation/api/v1/scenario/check/{type}` | path: `type` (`String`)<br>header: `In-App-Request-Cooldown` (`boolean`)<br>body: `baseRequest` (`BaseRequest<CheckRequestData>`) | `BaseResponse<CheckResponseData>` |
| POST | `omni-operation/api/v1/scenario/execute/{type}` | path: `type` (`String`)<br>header: `GPB-sign` (`String`)<br>body: `baseRequest` (`BaseRequest<ExecuteRequestData>`) | `BaseResponse<ExecuteResponseData>` |
| POST | `omni-one-step-will/api/v1/will/{type}/{action}` | path: `type` (`String`)<br>path: `action` (`String`)<br>body: `baseRequest` (`BaseRequest<SelectedRequestData>`) | `BaseResponse<ExecuteOneStepResponseData>` |
| POST | `omni-operation/api/v1/scenario/selected` | header: `In-App-Request-Cooldown` (`boolean`)<br>body: `baseRequest` (`BaseRequest<SelectedRequestData>`) | `BaseResponse<SelectedResponseData>` |
| POST | `omni-one-step-will/api/v1/will/sign` | header: `GPB-sign` (`String`)<br>body: `baseRequest` (`BaseRequest<ExecuteRequestData>`) | `BaseResponse<ExecuteResponseData>` |

### 5.168 `other` (6 endpoints)

#### `ysk0`

*Source:* `ru/gazprombank/android/mobilebank/ysk0.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | *(dynamic URL)* | header-map: `Map<String, String>`<br>body: `str2` (`String`)<br>url: dynamic (`@Url`) | `String` |
| GET | *(dynamic URL)* | header-map: `Map<String, String>`<br>url: dynamic (`@Url`) | `String` |

#### `LDlQYYCQfVja7fQJJbDV`

*Source:* `ru/gazprombank/android/mobilebank/LDlQYYCQfVja7fQJJbDV.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/crl/{key}.crl` | path: `key` (`String`)<br>[streaming] | `ResponseBody` |

#### `NIAE2AI2PAGfGg`

*Source:* `ru/gazprombank/android/mobilebank/NIAE2AI2PAGfGg.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-cifrub-information/api/v2/client/cifrub/info/certificate` | body: `fo0Var` (`fo0`) | `BaseResponse<do0>` |

#### `h9j0`

*Source:* `ru/gazprombank/android/mobilebank/h9j0.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | *(dynamic URL)* | url: dynamic (`@Url`) | `w8j0` |

#### `rn0`

*Source:* `ru/gazprombank/android/mobilebank/rn0.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `omni-cifrub-information/api/v1/client/cifrub/license` | body: `baseRequest` (`BaseRequest<sn0>`) | `BaseResponse<tn0>` |

## 6. DTO schemas

Every request/response model reachable from the endpoints above (transitive closure over field types), resolved from the decompiled sources. `JSON` shows the `@SerialName` / `@SerializedName` value when present, otherwise the field name. Enum types list their constants with their wire values.

### `a`

`ru/bgs/pcm/C2703v.java` - class

| Field | JSON | Type |
|---|---|---|

### `a04`

`ru/gazprombank/android/mobilebank/a04.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `markers` | `markers` | `List<gvk>` |
| `type` | `type` | `CurrencyRateMarkTypeData` |
| `baseCurrency` | `baseCurrency` | `String` |
| `quoteCurrency` | `quoteCurrency` | `String` |

### `a07`

`ru/gazprombank/android/mobilebank/a07.java` - class

| Field | JSON | Type |
|---|---|---|
| `accountType` | `accountType` | `String` |
| `advantages` | `advantages` | `List<ye20>` |
| `description` | `description` | `String` |
| `image` | `image` | `String` |
| `icon` | `icon` | `String` |
| `broker` | `broker` | `String` |
| `productMandatoryInfo` | `productMandatoryInfo` | `i610` |
| `additionalInfo` | `additionalInfo` | `List<xe20>` |
| `tariffs` | `tariffs` | `ff20` |
| `tradingAccess` | `tradingAccess` | `hf20` |
| `scenarioId` | `scenarioId` | `String` |
| `displayName` | `displayName` | `String` |

### `a080`

`ru/gazprombank/android/mobilebank/a080.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `templateAllowed` | `templateAllowed` | `Boolean` |
| `subscriptionAllowed` | `subscriptionAllowed` | `Boolean` |

### `a0a`

`ru/gazprombank/android/mobilebank/a0a.java` - class

| Field | JSON | Type |
|---|---|---|
| `filter` | `filter` | `CrUrKONv14urtbMVhC` |
| `pagination` | `pagination` | `Hxp7cgpylxLOkTXDOpqpVUo71` |

### `a120`

`ru/gazprombank/android/mobilebank/a120.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `ProlongationApplicationStatusCode` |
| `message` | `message` | `String` |

### `a17`

`ru/gazprombank/android/mobilebank/a17.java` - class

| Field | JSON | Type |
|---|---|---|
| `productDetails` | `productDetails` | `String` |
| `media` | `media` | `b17` |
| `id` | `id` | `String` |
| `colorScheme` | `colorScheme` | `z07` |
| `designCode` | `designCode` | `String` |
| `isSystemGeneratedTemplate` | `isSystemGenerated` | `Boolean` |
| `actions` | `actions` | `List<ActionsModel>` |
| `currency` | `currency` | `String` |
| `scenarioIdOneStep` | `scenarioIdOneStep` | `String` |
| `scenarioId` | `scenarioId` | `String` |
| `auto` | `auto` | `y07` |
| `orderNumber` | `orderNumber` | `int` |
| `isAutoTransfer` | `isAutotransfer` | `Boolean` |
| `category` | `categoryName` | `String` |
| `amount` | `amount` | `BigDecimal` |
| `isPeriodic` | `isPeriodic` | `Boolean` |
| `icon` | `icon` | `String` |
| `categoryCode` | `categoryCode` | `String` |
| `name` | `name` | `String` |
| `recipientName` | `recipientName` | `String` |
| `description` | `description` | `String` |

### `a1i0`

`ru/gazprombank/android/mobilebank/a1i0.java` - class

| Field | JSON | Type |
|---|---|---|
| `pageUuid` | `pageUuid` | `String` |
| `version` | `version` | `String` |
| `platform` | `platform` | `String` |
| `searchString` | `searchString` | `String` |
| `rankingRuleUuid` | `rankingRuleUuid` | `String` |
| `isInPositiveGroup` | `isInPositiveGroup` | `Boolean` |

### `a2`

`ru/gazprombank/android/mobilebank/a2.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `content` | `content` | `x1` |
| `discount` | `discount` | `Double` |
| `backgroundColor` | `backgroundColor` | `String` |
| `icon` | `icon` | `String` |

### `a2FJDwgV2lMsX9hz0lLcbkSoY`

`ru/gazprombank/android/mobilebank/a2FJDwgV2lMsX9hz0lLcbkSoY.java` - class

| Field | JSON | Type |
|---|---|---|
| `createAccount` | `createAccount` | `ilNtBPGX2A61gJg` |
| `buyAssets` | `buyAssets` | `ilNtBPGX2A61gJg` |

### `a2n`

`ru/gazprombank/android/mobilebank/a2n.java` - class

| Field | JSON | Type |
|---|---|---|
| `status` | `status` | `MortgageInsuranceProlongationStatus` |
| `insurancePremium` | `insurancePremium` | `String` |
| `number` | `number` | `String` |
| `renewalStartDate` | `renewalStartDate` | `String` |
| `renewalEndDate` | `renewalEndDate` | `String` |

### `a360`

`ru/gazprombank/android/mobilebank/a360.java` - class

| Field | JSON | Type |
|---|---|---|
| `operation` | `operation` | `ua10` |
| `value` | `value` | `boolean` |

### `A3nYXrWBUv4t9C7BG9L9VGYie0`

`ru/gazprombank/android/mobilebank/A3nYXrWBUv4t9C7BG9L9VGYie0.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `metadata` | `metadata` | `List<mol>` |
| `description` | `description` | `String` |
| `name` | `name` | `String` |
| `iconUrl` | `iconUrl` | `String` |
| `mccCodes` | `mccCodes` | `List<String>` |

### `A4wPUS9A8Zu4argYAAIwC`

`ru/gazprombank/android/mobilebank/A4wPUS9A8Zu4argYAAIwC.java` - class

| Field | JSON | Type |
|---|---|---|
| `requiredApi` | `requiredApi` | `String` |

### `a610`

`ru/gazprombank/android/mobilebank/a610.java` - class

| Field | JSON | Type |
|---|---|---|
| `list` | `list` | `List<T>` |

### `a6e0`

`ru/gazprombank/android/mobilebank/a6e0.java` - class

| Field | JSON | Type |
|---|---|---|
| `header` | `header` | `ic9` |
| `tape` | `items` | `List<etg>` |

### `a6r`

`ru/gazprombank/android/mobilebank/a6r.java` - class

| Field | JSON | Type |
|---|---|---|
| `categoryCode` | `categoryCode` | `String` |
| `iconBackgroundColorToken` | `iconBackgroundColorToken` | `String` |
| `fileCode` | `fileCode` | `String` |
| `typeCode` | `typeCode` | `String` |
| `iconColor` | `iconColor` | `String` |

### `a810`

`ru/gazprombank/android/mobilebank/a810.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `notification` | `notification` | `String` |
| `params` | `params` | `List<x710>` |
| `rawId` | `rawId` | `String` |
| `name` | `name` | `String` |
| `isFinal` | `isFinal` | `Boolean` |

### `a8bhQ9xMza8QkPNU8`

`ru/gazprombank/android/mobilebank/a8bhQ9xMza8QkPNU8.java` - class

| Field | JSON | Type |
|---|---|---|
| `typeProfit` | `typeProfit` | `String` |
| `period` | `period` | `String` |
| `periodInfo` | `periodInfo` | `CrUrKONv14urtbMVhC` |
| `tariffCode` | `tariffCode` | `String` |

### `a8LS303YobUgEXFLtX`

`ru/gazprombank/android/mobilebank/a8LS303YobUgEXFLtX.java` - class

| Field | JSON | Type |
|---|---|---|
| `bannerId` | `bannerId` | `String` |
| `ghost` | `ghost` | `Boolean` |
| `locationMark` | `locationMark` | `String` |
| `preapprovedId` | `preapprovedId` | `String` |
| `scenarioId` | `scenarioId` | `String` |
| `link` | `link` | `String` |
| `bannerIdLk` | `bannerIdLk` | `String` |
| `draftId` | `draftId` | `String` |
| `popUp` | `popUp` | `Boolean` |
| `smartScript` | `smartScript` | `String` |
| `presentationScript` | `presentationScript` | `String` |
| `bannerUrl` | `bannerUrl` | `String` |
| `backgroundStyle` | `backgroundStyle` | `String` |

### `a93`

`ru/gazprombank/android/mobilebank/a93.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `String` |
| `innerElements` | `elements` | `List<w4f>` |
| `url` | `url` | `String` |
| `content` | `content` | `String` |
| `title` | `title` | `String` |
| `header` | `header` | `String` |
| `link` | `link` | `String` |

### `a9a0`

`ru/gazprombank/android/mobilebank/a9a0.java` - class

| Field | JSON | Type |
|---|---|---|
| `position` | `position` | `Integer` |
| `button` | `button` | `x8a0` |
| `background` | `background` | `w8a0` |
| `bottomPartType` | `bottomPartType` | `String` |
| `url` | `url` | `String` |
| `title` | `title` | `String` |
| `subtitle` | `subtitle` | `x8a0` |
| `bottomSheetInternal` | `bottomSheetInternal` | `j9a0` |
| `image` | `image` | `String` |
| `titleColor` | `titleColor` | `String` |
| `type` | `type` | `String` |

### `aa00`

`ru/gazprombank/android/mobilebank/aa00.java` - class

| Field | JSON | Type |
|---|---|---|
| `frameTitle` | `frameTitle` | `String` |
| `privilege` | `privilege` | `List<nr4>` |
| `tabName` | `tabName` | `String` |

### `aa30A6SkPAF68P`

`ru/gazprombank/android/mobilebank/aa30A6SkPAF68P.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `f50OKqORplkhmE` |
| `url` | `url` | `String` |
| `key` | `key` | `String` |

### `aaa0`

`ru/gazprombank/android/mobilebank/aaa0.java` - class

| Field | JSON | Type |
|---|---|---|
| `position` | `position` | `Integer` |
| `title` | `title` | `String` |
| `subtitle` | `subtitle` | `String` |
| `size` | `size` | `String` |

### `aai`

`ru/gazprombank/android/mobilebank/aai.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `name` | `name` | `String` |

### `aar`

`ru/gazprombank/android/mobilebank/aar.java` - class

| Field | JSON | Type |
|---|---|---|
| `label` | `label` | `String` |
| `value` | `value` | `String` |

### `ab90`

`ru/gazprombank/android/mobilebank/ab90.java` - class

| Field | JSON | Type |
|---|---|---|
| `service` | `service` | `va90` |

### `aba0`

`ru/gazprombank/android/mobilebank/aba0.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `value` | `value` | `Double` |
| `minAmount` | `minAmount` | `Double` |
| `maxAmount` | `maxAmount` | `Double` |

### `AcceptSignatureRequest`

`ru/gazprombank/mobile/bank/digital_ruble/feature_accept_docs/domain/data/AcceptSignatureRequest.java` - class

| Field | JSON | Type |
|---|---|---|
| `clientContext` | `clientContext` | `ClientContext` |
| `command` | `command` | `Command` |
| `orderId` | `orderId` | `String` |
| `screenId` | `screenId` | `String` |
| `screenStage` | `screenStage` | `String` |
| `values` | `values` | `ArrayList<Values>` |

### `AcceptSignatureResponse`

`ru/gazprombank/mobile/bank/digital_ruble/feature_accept_docs/domain/data/response/AcceptSignatureResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `screen` | `screen` | `Screen` |
| `status` | `status` | `String` |

### `AcG7ciomG8CNMLCt6AmPjjZZk`

`ru/gazprombank/android/mobilebank/AcG7ciomG8CNMLCt6AmPjjZZk.java` - class

| Field | JSON | Type |
|---|---|---|
| `navigationBar` | `navigationBar` | `mdMNnDxRvid7SG` |
| `actionButtonWithoutBankConsent` | `actionButtonWithoutBankConsent` | `vHN68zFH8UhfPO6EheG4V4DYHM9` |
| `stepsWithBankConsent` | `stepsWithBankConsent` | `AHuqUy6x7ovifjHAbrKenTvNWF1m` |
| `stepsWithoutBankConsent` | `stepsWithoutBankConsent` | `AHuqUy6x7ovifjHAbrKenTvNWF1m` |
| `banner` | `banner` | `wokmmpLLzHmYxZqLoXxPVlr` |
| `header` | `header` | `JeupjddxyL` |
| `actionButtonWithBankConsent` | `actionButtonWithBankConsent` | `vHN68zFH8UhfPO6EheG4V4DYHM9` |
| `productBanners` | `productBanners` | `KjQohbx6gUONXrbLRoT1muni8IL3T` |
| `services` | `services` | `eWv4vgjfrxTyY3ibnx80hyfbR2` |

### `AcquiredConnectionStatus`

`net/zetetic/database/sqlcipher/SQLiteConnectionPool.java` - enum

| Field | JSON | Type |
|---|---|---|
| `NORMAL` | `NORMAL` | `enum` |
| `RECONFIGURE` | `RECONFIGURE` | `enum` |

### `Action`

`ru/gazprombank/mobile/bank/feature_storefront/product/data/model/dto/Action.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `targetParameters` | `targetParameters` | `List<i6e0>` |
| `target` | `target` | `String` |
| `callType` | `callType` | `CallType` |
| `backgroundStyle` | `backgroundStyle` | `String` |
| `type` | `type` | `ActionType` |
| `iconExtra` | `iconExtra` | `String` |
| `counter` | `counter` | `String` |
| `icon` | `icon` | `String` |
| `badge` | `badge` | `String` |
| `title` | `title` | `String` |
| `titleStyle` | `titleStyle` | `String` |

### `ActionButton`

`ru/gazprombank/mobile/bank/feature_nbo/data/model/ActionButton.java` - class

| Field | JSON | Type |
|---|---|---|
| `callType` | `callType` | `CallType` |
| `target` | `target` | `String` |
| `text` | `text` | `String` |
| `targetParameters` | `targetParameters` | `List<h6e0>` |

### `ActionColorScheme`

`ru/gazprombank/mobile/bank/core_network/model/ActionColorScheme.java` - class

| Field | JSON | Type |
|---|---|---|
| `primary` | `primary_color` | `String` |

### `ActionModel`

`ru/gazprombank/mobile/bank/core_network/model/ActionModel.java` - class

| Field | JSON | Type |
|---|---|---|
| `colorScheme` | `colorScheme` | `ActionColorScheme` |
| `icon` | `icon` | `String` |
| `id` | `id` | `String` |
| `isVisible` | `visible` | `Boolean` |
| `label` | `label` | `String` |
| `operation` | `operation` | `ActionOperationModel` |
| `order` | `order` | `String` |

### `ActionOperationModel`

`ru/gazprombank/mobile/bank/core_network/model/ActionOperationModel.java` - class

| Field | JSON | Type |
|---|---|---|
| `scenarioId` | `scenarioId` | `String` |
| `values` | `values` | `List<ActionOperationValueModel>` |

### `ActionOperationValueModel`

`ru/gazprombank/mobile/bank/core_network/model/ActionOperationValueModel.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `value` | `value` | `String` |

### `ActionsModel`

`ru/gazprombank/mobile/bank/core_network/model/ActionsModel.java` - class

| Field | JSON | Type |
|---|---|---|
| `elements` | `elements` | `List<ActionModel>` |
| `type` | `type` | `String` |

### `ActionType`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus/data/model/landing_page/CrmActionResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `DEEPLINK` | `deeplink` | `enum` |
| `GLOBAL_DEEPLINK` | `globalDeeplink` | `enum` |
| `PDF` | `pdf` | `enum` |
| `COPY` | `copy` | `enum` |

### `AdditionalProductsAction`

`ru/gazprombank/mobile/bank/feature_storefront/product/data/model/dto/AdditionalProductsAction.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `ActionType` |
| `title` | `title` | `String` |
| `callType` | `callType` | `AdditionalProductsCallType` |
| `target` | `target` | `String` |

### `AdditionalProductsBanner`

`ru/gazprombank/mobile/bank/feature_storefront/product/data/model/dto/AdditionalProductsBanner.java` - class

| Field | JSON | Type |
|---|---|---|
| `uuid` | `uuid` | `String` |
| `descriptionStyle` | `descriptionStyle` | `String` |
| `tabs` | `tabs` | `List<w7c0>` |
| `description` | `description` | `String` |
| `titleStyle` | `titleStyle` | `String` |
| `title` | `title` | `String` |
| `productCode` | `productCode` | `String` |
| `label` | `label` | `AdditionalProductsBannerLabel` |
| `bannerImage` | `bannerImage` | `String` |
| `action` | `action` | `AdditionalProductsBannerAction` |
| `backgroundStyle` | `backgroundStyle` | `String` |
| `bannerType` | `bannerType` | `BannerType` |
| `imagePosition` | `imagePosition` | `ImagePosition` |

### `AdditionalProductsBannerAction`

`ru/gazprombank/mobile/bank/feature_storefront/product/data/model/dto/AdditionalProductsBannerAction.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `ActionType` |
| `callType` | `callType` | `AdditionalProductsCallType` |
| `target` | `target` | `String` |
| `targetParameters` | `targetParameters` | `List<i6e0>` |

### `AdditionalProductsBannerLabel`

`ru/gazprombank/mobile/bank/feature_storefront/product/data/model/dto/AdditionalProductsBannerLabel.java` - class

| Field | JSON | Type |
|---|---|---|
| `icon` | `icon` | `String` |
| `backgroundColor` | `backgroundColor` | `String` |
| `color` | `color` | `String` |
| `shape` | `shape` | `ShapeType` |
| `title` | `title` | `String` |

### `AdditionalProductsCallType`

`ru/gazprombank/mobile/bank/feature_storefront/product/data/model/dto/AdditionalProductsCallType.java` - class

| Field | JSON | Type |
|---|---|---|
| `NATIVE` | `native` | `enum` |
| `WEB_EXT` | `webExt` | `enum` |
| `WEB` | `web` | `enum` |
| `SCENARIO` | `scenario` | `enum` |

### `Address`

`ru/gazprombank/mobile/digital_ruble/core/data/model/Address.java` - class

| Field | JSON | Type |
|---|---|---|
| `addressLine` | `addressLine` | `String` |
| `addressType` | `addressType` | `String` |
| `building` | `building` | `String` |
| `countryCode` | `countryCode` | `String` |
| `countrySubDivisionCode` | `countrySubDivisionCode` | `String` |
| `district` | `district` | `String` |
| `housing` | `housing` | `String` |
| `postCode` | `postCode` | `String` |
| `room` | `room` | `String` |
| `streetName` | `streetName` | `String` |
| `townName` | `townName` | `String` |

### `adn`

`ru/gazprombank/android/mobilebank/adn.java` - class

| Field | JSON | Type |
|---|---|---|
| `deposit` | `deposit` | `o020` |
| `progressBarItem` | `progressBarItems` | `List<CrUrKONv14urtbMVhC>` |

### `adq`

`ru/gazprombank/android/mobilebank/adq.java` - class

| Field | JSON | Type |
|---|---|---|
| `operation` | `operation` | `hgr` |

### `AdvBadge`

`ru/gazprombank/mobile/bank/feature_nbo/data/model/AdvBadge.java` - class

| Field | JSON | Type |
|---|---|---|
| `theme` | `theme` | `Theme` |
| `erid` | `erid` | `String` |
| `title` | `title` | `String` |
| `name` | `name` | `String` |
| `inn` | `inn` | `String` |

### `ae70`

`ru/gazprombank/android/mobilebank/ae70.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `operation` | `operation` | `ld70` |
| `clientContext` | `clientContext` | `ovElCjlOLn21UHNeN` |
| `accessKey` | `accessKey` | `String` |
| `screenStage` | `screenStage` | `String` |
| `orderId` | `orderId` | `String` |
| `command` | `command` | `fd70` |
| `values` | `values` | `List<nd70>` |
| `screenId` | `screenId` | `String` |
| `screenLoadId` | `screenLoadId` | `String` |

### `AEGf2ktxZjOEs1xSAiVowBLHMTT0k`

`ru/gazprombank/android/mobilebank/AEGf2ktxZjOEs1xSAiVowBLHMTT0k.java` - class

| Field | JSON | Type |
|---|---|---|
| `extId` | `extId` | `String` |
| `cardDetail` | `cardDetail` | `String` |

### `ag9`

`ru/gazprombank/android/mobilebank/ag9.java` - class

| Field | JSON | Type |
|---|---|---|
| `logo` | `logo` | `String` |
| `introSlide` | `introslide` | `yf9` |
| `actionButton` | `actionButton` | `hf9` |
| `authServiceUrl` | `authServiceUrl` | `String` |
| `passExtId` | `passExtId` | `Boolean` |
| `publicServiceUrl` | `publicServiceUrl` | `String` |
| `title` | `title` | `String` |
| `agreements` | `agreements` | `pf9` |
| `advantages` | `advantages` | `jf9` |
| `cashbackInfo` | `cashbackInfo` | `tf9` |
| `opportunities` | `opportunities` | `jf9` |
| `subtitle` | `subtitle` | `String` |
| `cashbackSubtitle` | `cashbackSubtitle` | `String` |

### `AgentDto`

`ru/gazprombank/mobile/bank/chat/internal/data/model/AgentDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `int` |
| `role` | `role` | `String` |
| `organizationUnit` | `organizationUnit` | `String` |
| `gender` | `gender` | `String` |
| `photoUrl` | `photoUrl` | `String` |
| `name` | `name` | `String` |
| `alias` | `alias` | `String` |
| `status` | `status` | `String` |

### `AgentInfoDto`

`ru/gazprombank/mobile/bank/chat/internal/data/model/AgentInfoDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `action` | `action` | `String` |
| `agent` | `agent` | `AgentDto` |
| `actionDate` | `actionDate` | `String` |
| `displayMessage` | `displayMessage` | `Boolean` |
| `thread` | `thread` | `ThreadDto` |

### `Agreement`

`ru/gazprombank/mobile/digital_ruble/core/data/model/DigitalRubleInfoResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `agreement` | `agreement` | `Boolean` |
| `agreementDate` | `agreementDate` | `String` |

### `AgreementSbp`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/AgreementSbp.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `label` | `label` | `String` |
| `required` | `required` | `Boolean` |
| `value` | `value` | `Boolean` |
| `visible` | `visible` | `Boolean` |

### `aH5O0f5I5uO46j5UM`

`ru/gazprombank/android/mobilebank/vz70.java` - class

| Field | JSON | Type |
|---|---|---|
| `productCode` | `productCode` | `String` |
| `rank` | `rank` | `Float` |
| `priority` | `priority` | `Integer` |

### `ahe`

`ru/gazprombank/android/mobilebank/ahe.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `url` | `url` | `String` |
| `colorScheme` | `colorScheme` | `cao0kpwrawwljc` |

### `ahf0`

`ru/gazprombank/android/mobilebank/ahf0.java` - class

| Field | JSON | Type |
|---|---|---|
| `preApprovedId` | `preapprovedId` | `String` |
| `segmentSubtypeCode` | `segmentSubtypeCode` | `String` |
| `content` | `content` | `ugf0` |

### `AHuqUy6x7ovifjHAbrKenTvNWF1m`

`ru/gazprombank/android/mobilebank/AHuqUy6x7ovifjHAbrKenTvNWF1m.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `items` | `items` | `List<NTcyMbdTQrBKhgjoeV7zIZ>` |

### `ai`

`ru/gazprombank/android/mobilebank/ai.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |

### `ai32b9B0rt7yt`

`ru/gazprombank/android/mobilebank/ai32b9B0rt7yt.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `displayName` | `displayName` | `String` |

### `akh0`

`ru/gazprombank/android/mobilebank/akh0.java` - class

| Field | JSON | Type |
|---|---|---|
| `url` | `url` | `String` |
| `parameters` | `parameters` | `dkh0` |

### `akuL9YwS0WHahr`

`ru/gazprombank/android/mobilebank/akuL9YwS0WHahr.java` - class

| Field | JSON | Type |
|---|---|---|
| `label` | `label` | `String` |
| `link` | `link` | `BWVefcVMp7zC6eWjYfktDVayLlax` |

### `aLYh5Ffdfyntb`

`ru/gazprombank/android/mobilebank/aLYh5Ffdfyntb.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `value` | `value` | `String` |
| `detailRates` | `detailRates` | `List<n9dGnI1qUziixM8zA3Wc>` |

### `ama0`

`ru/gazprombank/android/mobilebank/ama0.java` - class

| Field | JSON | Type |
|---|---|---|
| `signingDocumentsToSign` | `toSign` | `ona0` |
| `signingDocumentsSigned` | `signed` | `nna0` |

### `Amount`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/Amount.java` - class

| Field | JSON | Type |
|---|---|---|
| `loadErrors` | `loadErrors` | `List<MessageError>` |
| `max` | `maxNumber` | `String` |
| `min` | `minNumber` | `String` |
| `value` | `value` | `String` |

### `AmountChangeDirection`

`ru/gazprombank/mobile/bank/featurecurrency/data/model/AmountChangeDirection.java` - class

| Field | JSON | Type |
|---|---|---|
| `UP` | `Up` | `enum` |
| `DOWN` | `Down` | `enum` |
| `FLAT` | `Flat` | `enum` |

### `ANEZAFBwiCwoo`

`ru/gazprombank/android/mobilebank/ANEZAFBwiCwoo.java` - class

| Field | JSON | Type |
|---|---|---|
| `clientInfo` | `clientInfo` | `Hxp7cgpylxLOkTXDOpqpVUo71` |
| `callData` | `callData` | `CrUrKONv14urtbMVhC` |

### `AnrVqWpsPspLpeEfgaxyi41EPU`

`ru/gazprombank/android/mobilebank/AnrVqWpsPspLpeEfgaxyi41EPU.java` - class

| Field | JSON | Type |
|---|---|---|
| `limitInfoList` | `limitInfo` | `List<b8i>` |

### `ao8JZ0QAyWbudMdoP3EzoaCwY3`

`ru/gazprombank/android/mobilebank/ao8JZ0QAyWbudMdoP3EzoaCwY3.java` - class

| Field | JSON | Type |
|---|---|---|
| `isDkbo` | `isDkbo` | `boolean` |
| `region` | `region` | `CSnYWHZGhYEzPg7VcuLHtuIyR` |
| `canOrderSim` | `canOrderSim` | `boolean` |
| `canOrderDigitalEsim` | `canOrderDigitalEsim` | `boolean` |
| `canOrderEsim` | `canOrderEsim` | `boolean` |

### `AQ3Fx6JKOflRMKgMjwwu3g9ZV`

`ru/gazprombank/android/mobilebank/AQ3Fx6JKOflRMKgMjwwu3g9ZV.java` - class

| Field | JSON | Type |
|---|---|---|
| `date` | `date` | `String` |
| `address` | `address` | `String` |
| `fiasCode` | `fiasCode` | `String` |
| `scenarioId` | `scenarioId` | `String` |

### `aqd3ezH3OINunPLflxEj8`

`ru/gazprombank/android/mobilebank/aqd3ezH3OINunPLflxEj8.java` - class

| Field | JSON | Type |
|---|---|---|
| `name` | `name` | `String` |
| `value` | `value` | `String` |

### `aqjL25TgYDIMgOy9wr`

`ru/gazprombank/android/mobilebank/aqjL25TgYDIMgOy9wr.java` - class

| Field | JSON | Type |
|---|---|---|
| `screenElements` | `screenElements` | `qh70` |
| `approvedOfferId` | `approvedOfferId` | `String` |

### `aql`

`ru/gazprombank/android/mobilebank/aql.java` - class

| Field | JSON | Type |
|---|---|---|
| `metals` | `metals` | `ksl` |
| `rates` | `rates` | `List<v1f>` |

### `aqm`

`ru/gazprombank/android/mobilebank/aqm.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `name` | `MortgageApplicationStatusTypeDto` |
| `status` | `status` | `MortgageApplicationStatusDto` |
| `accessKey` | `accessKey` | `String` |

### `aqy`

`ru/gazprombank/android/mobilebank/aqy.java` - class

| Field | JSON | Type |
|---|---|---|
| `startDateTime` | `startDateTime` | `String` |
| `sellRate` | `sellRate` | `String` |

### `AqYl5yfCOJq5Lnak6VT`

`ru/gazprombank/android/mobilebank/AqYl5yfCOJq5Lnak6VT.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `leftBenefit` | `leftBenefit` | `CZzhUHruwwkT` |
| `valueSubtitle` | `valueSubtitle` | `String` |
| `value` | `value` | `String` |
| `icon` | `icon` | `String` |
| `tag` | `tag` | `y3e0` |
| `rightButton` | `rightButton` | `String` |
| `rightBenefit` | `rightBenefit` | `CZzhUHruwwkT` |
| `leftButton` | `leftButton` | `String` |
| `additionalInfo` | `additionalInfo` | `cfemLySxYLld4pb` |
| `title` | `title` | `String` |
| `subtitle` | `subtitle` | `String` |

### `ar00`

`ru/gazprombank/android/mobilebank/ar00.java` - class

| Field | JSON | Type |
|---|---|---|
| `uuid` | `uuid` | `String` |
| `productCategories` | `productCategories` | `List<as00>` |
| `action` | `action` | `Action` |
| `title` | `title` | `String` |
| `titleStyle` | `titleStyle` | `String` |
| `backgroundStyle` | `backgroundStyle` | `String` |

### `Arrest`

`ru/gazprombank/mobile/digital_ruble/core/data/model/Arrest.java` - class

| Field | JSON | Type |
|---|---|---|
| `arrestAmount` | `arrestAmount` | `String` |
| `documentBasis` | `documentBasis` | `Document` |

### `as00`

`ru/gazprombank/android/mobilebank/as00.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `targetParameters` | `targetParameters` | `List<i6e0>` |
| `label` | `label` | `V1yHOHQUci9ampFyWXJPxiFWhvQ` |
| `productCode` | `productCode` | `String` |
| `title` | `title` | `String` |
| `callType` | `callType` | `CallType` |
| `tabs` | `tabs` | `List<w7c0>` |
| `icon` | `icon` | `String` |
| `target` | `target` | `String` |

### `asg`

`ru/gazprombank/android/mobilebank/asg.java` - class

| Field | JSON | Type |
|---|---|---|
| `requestId` | `requestId` | `String` |
| `deliveryMethod` | `deliveryMethod` | `String` |
| `generalInfo` | `generalInfo` | `eh6` |
| `productOffer` | `productOffer` | `ktg` |

### `asp`

`ru/gazprombank/android/mobilebank/asp.java` - class

| Field | JSON | Type |
|---|---|---|
| `segmentSubtypeCode` | `segmentSubtypeCode` | `String` |
| `productOffers` | `productOffers` | `List<ta10>` |

### `ASqRHwy1N00Z2BoySEwewn`

`ru/gazprombank/android/mobilebank/ASqRHwy1N00Z2BoySEwewn.java` - class

| Field | JSON | Type |
|---|---|---|
| `dfaId` | `dfaId` | `String` |
| `total` | `total` | `double` |
| `amount` | `amount` | `double` |
| `currency` | `currency` | `String` |
| `price` | `price` | `double` |
| `offeringFeesRub` | `offeringFeesRub` | `double` |
| `tx` | `tx` | `r3h0` |
| `offeringFeesPercent` | `offeringFeesPercent` | `double` |
| `quantity` | `quantity` | `int` |

### `AsyncCall`

`okhttp3/internal/connection/RealCall.java` - class

| Field | JSON | Type |
|---|---|---|
| `callsPerHost` | `callsPerHost` | `AtomicInteger` |
| `responseCallback` | `responseCallback` | `Callback` |

### `AtFoSR7yA4wVKGII`

`ru/gazprombank/android/mobilebank/AtFoSR7yA4wVKGII.java` - class

| Field | JSON | Type |
|---|---|---|
| `name` | `name` | `String` |
| `url` | `url` | `String` |

### `atfu2svPwCyf366My44yCeKLfE5z`

`ru/gazprombank/android/mobilebank/atfu2svPwCyf366My44yCeKLfE5z.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `isDeleted` | `isDeleted` | `Boolean` |
| `isRead` | `isRead` | `Boolean` |

### `atk`

`ru/gazprombank/android/mobilebank/atk.java` - class

| Field | JSON | Type |
|---|---|---|
| `tilesWithDepartments` | `tiles` | `List<u6f0>` |

### `AtomicBoolean`

`androidx/compose/runtime/internal/AtomicBoolean.java` - class

| Field | JSON | Type |
|---|---|---|
| `wrapped` | `wrapped` | `AtomicInt` |

### `AtomicInt`

`androidx/compose/runtime/internal/AtomicInt.java` - class

| Field | JSON | Type |
|---|---|---|

### `ATPNYUESof0XIuw05QJ`

`ru/gazprombank/android/mobilebank/ATPNYUESof0XIuw05QJ.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `name` | `name` | `String` |
| `status` | `status` | `PromotionStatusResponse` |

### `AttachmentDto`

`ru/gazprombank/mobile/bank/chat/internal/data/model/AttachmentDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `result` | `result` | `String` |
| `originalUrl` | `originalUrl` | `String` |
| `url` | `url` | `String` |
| `optional` | `optional` | `OptionalDto` |
| `state` | `state` | `String` |
| `fileId` | `fileId` | `String` |

### `au40`

`ru/gazprombank/android/mobilebank/au40.java` - class

| Field | JSON | Type |
|---|---|---|
| `recommendations` | `recommendations` | `List<Hxp7cgpylxLOkTXDOpqpVUo71>` |
| `pagination` | `pagination` | `CrUrKONv14urtbMVhC` |

### `aue`

`ru/gazprombank/android/mobilebank/aue.java` - class

| Field | JSON | Type |
|---|---|---|
| `text` | `text` | `String` |
| `subscriptionCondition` | `subscriptionCondition` | `qsc0` |
| `colorTextLink` | `colorTextLink` | `String` |
| `colorText` | `colorText` | `String` |
| `icon` | `icon` | `String` |
| `textLink` | `textLink` | `String` |

### `aUgSbDzbqyy9F84Z9G7vC`

`ru/gazprombank/android/mobilebank/aUgSbDzbqyy9F84Z9G7vC.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `rate` | `rate` | `String` |
| `baseCurrency` | `baseCurrency` | `String` |
| `quoteCurrency` | `quoteCurrency` | `String` |
| `unit` | `unit` | `String` |

### `aup`

`ru/gazprombank/android/mobilebank/aup.java` - class

| Field | JSON | Type |
|---|---|---|
| `physicalBase` | `physicalBase` | `String` |
| `physicalCurr` | `physicalCurr` | `String` |
| `physicalDays` | `physicalDays` | `String` |
| `shortAddress` | `shortAddress` | `String` |

### `auq`

`ru/gazprombank/android/mobilebank/auq.java` - class

| Field | JSON | Type |
|---|---|---|
| `partnerId` | `partnerId` | `String` |
| `status` | `status` | `String` |
| `iconUrl` | `iconUrl` | `String` |
| `partnerName` | `partnerName` | `String` |
| `accountConsents` | `accountConsents` | `List<ty6uzNRGbw6jWWFk2BJBg08EcUN0>` |

### `Authenticator`

`okhttp3/Authenticator.java` - interface

| Field | JSON | Type |
|---|---|---|

### `AuthorizationModel`

`ru/gazprombank/mobile/bank/core_network/model/AuthorizationModel.java` - class

| Field | JSON | Type |
|---|---|---|
| `check` | `check` | `AuthorizationType` |
| `execute` | `execute` | `AuthorizationType` |

### `AuthorizationType`

`ru/gazprombank/mobile/bank/core_network/model/AuthorizationType.java` - class

| Field | JSON | Type |
|---|---|---|
| `headers` | `headers` | `List<HeaderItem>` |
| `location` | `location` | `String` |

### `AutoTranDetailsData`

`ru/gazprombank/mobile/bank/digital_ruble/feature_autotransaction/data/model/AutoTranDetailsData.java` - class

| Field | JSON | Type |
|---|---|---|
| `amount` | `amount` | `String` |
| `cifrubClientId` | `cifrubClientId` | `String` |
| `id` | `id` | `String` |
| `intermediaryFi` | `intermediaryFi` | `String` |
| `operationId` | `operationId` | `String` |
| `participantId` | `participantId` | `String` |
| `purpose` | `purpose` | `String` |
| `recipientInfo` | `recipientInfo` | `RecipientInfo` |
| `setCancelDateTime` | `setCancelDateTime` | `String` |
| `setDateTime` | `setDateTime` | `String` |
| `setId` | `setId` | `String` |
| `setName` | `setName` | `String` |
| `setPeriodicDate` | `setPeriodicDate` | `String` |
| `setPeriodicExecutions` | `setPeriodicExecutions` | `List<Item>` |
| `setType` | `setType` | `String` |
| `status` | `status` | `String` |

### `AutoTranDetailsRequest`

`ru/gazprombank/mobile/bank/digital_ruble/feature_autotransaction/data/model/AutoTranDetailsRequest.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |

### `AutoTranListRequestData`

`ru/gazprombank/mobile/bank/digital_ruble/feature_autotransaction/data/model/AutoTranListRequestData.java` - class

| Field | JSON | Type |
|---|---|---|
| `cbdcMessage` | `cbdcMsg` | `String` |
| `cbdcPrsnId` | `cbdcPrsnId` | `String` |
| `cbdcWallId` | `cbdcWallId` | `String` |
| `deviceId` | `deviceId` | `String` |
| `fingerprint` | `fingerprint` | `String` |

### `AutoTransferBanner`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/AutoTransferBanner.java` - class

| Field | JSON | Type |
|---|---|---|
| `background` | `backgroundColourMobile` | `String` |
| `icon` | `icon` | `String` |
| `scenarioId` | `scenarioId` | `String` |
| `subtitle` | `subtitle` | `String` |
| `title` | `title` | `String` |

### `avg0`

`ru/gazprombank/android/mobilebank/avg0.java` - class

| Field | JSON | Type |
|---|---|---|
| `settingParameters` | `settingParameters` | `String` |

### `avl`

`ru/gazprombank/android/mobilebank/avl.java` - class

| Field | JSON | Type |
|---|---|---|
| `name` | `name` | `String` |
| `distance` | `distance` | `Integer` |
| `colorScheme` | `colorScheme` | `DvS4uXw1scSbqtX4g9x` |

### `aVVOez80Lj0weonrn`

`ru/gazprombank/android/mobilebank/aVVOez80Lj0weonrn.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `elements` | `elements` | `List<ZoTBqzkTuvgXbuoubPHar2q>` |

### `aw6`

`ru/gazprombank/android/mobilebank/aw6.java` - class

| Field | JSON | Type |
|---|---|---|
| `jsonOutputFormat` | `jsonOutputFormat` | `String` |

### `awl`

`ru/gazprombank/android/mobilebank/awl.java` - class

| Field | JSON | Type |
|---|---|---|
| `migrateName` | `migrateName` | `String` |
| `migrateCancelScheduler` | `migrateCancelScheduler` | `String` |
| `migrateSafe` | `migrateSafe` | `String` |
| `migrateTemplate` | `migrateTemplate` | `String` |
| `migrateScheduler` | `migrateScheduler` | `String` |

### `awq`

`ru/gazprombank/android/mobilebank/awq.java` - class

| Field | JSON | Type |
|---|---|---|
| `accountName` | `accountName` | `String` |
| `balance` | `balance` | `vxOfZvJhfbHIa9` |
| `paymentCardName` | `paymentCardName` | `String` |
| `paymentCardType` | `paymentCardType` | `String` |
| `cardScheme` | `cardScheme` | `String` |
| `accountId` | `accountId` | `String` |
| `icon` | `iconUrl` | `String` |
| `paymentCardId` | `paymentCardId` | `String` |
| `PAN` | `PAN` | `String` |

### `axt`

`ru/gazprombank/android/mobilebank/axt.java` - class

| Field | JSON | Type |
|---|---|---|
| `pageNumber` | `pageNumber` | `int` |
| `pageSize` | `pageSize` | `int` |

### `ay00`

`ru/gazprombank/android/mobilebank/ay00.java` - class

| Field | JSON | Type |
|---|---|---|
| `value` | `value` | `String` |
| `originalName` | `originalName` | `String` |
| `briefCode` | `briefCode` | `String` |
| `name` | `name` | `String` |
| `branchCode` | `branchCode` | `String` |
| `productInfo` | `productInfo` | `ProductInfo` |
| `icon` | `icon` | `String` |
| `isMain` | `isMain` | `Boolean` |
| `maskNum` | `maskNum` | `String` |
| `isOverdraft` | `isOverdraft` | `Boolean` |
| `typeCode` | `typeCode` | `String` |
| `bankIcon` | `dsBankaIcon` | `String` |
| `label` | `label` | `String` |

### `AY1JYZYxaZGMVGDd`

`ru/gazprombank/android/mobilebank/AY1JYZYxaZGMVGDd.java` - class

| Field | JSON | Type |
|---|---|---|
| `totalInfo` | `totalInfo` | `nif0` |
| `detailInfo` | `detailedInfo` | `List<DtWyDI6JLyhcEcMs0YSOZvZRz>` |

### `ay40`

`ru/gazprombank/android/mobilebank/ay40.java` - class

| Field | JSON | Type |
|---|---|---|
| `image` | `image` | `String` |
| `title` | `title` | `String` |
| `description` | `description` | `String` |
| `button` | `button` | `vm00` |

### `ayc0`

`ru/gazprombank/android/mobilebank/ayc0.java` - class

| Field | JSON | Type |
|---|---|---|
| `status` | `status` | `String` |
| `suggests` | `suggests` | `List<yxc0>` |

### `aYRQ63ewVeeZ244GqkuQFfF`

`ru/gazprombank/android/mobilebank/aYRQ63ewVeeZ244GqkuQFfF.java` - class

| Field | JSON | Type |
|---|---|---|
| `value` | `value` | `String` |
| `currency` | `currency` | `bfCjTHOc3dAiAQU` |

### `az90`

`ru/gazprombank/android/mobilebank/az90.java` - class

| Field | JSON | Type |
|---|---|---|
| `label` | `label` | `String` |
| `fiasCode` | `fiasCode` | `String` |
| `courier` | `courier` | `Boolean` |

### `azi0`

`ru/gazprombank/android/mobilebank/azi0.java` - class

| Field | JSON | Type |
|---|---|---|
| `specification` | `specification` | `czi0` |
| `conditions` | `conditions` | `List<myi0>` |

### `azr`

`ru/gazprombank/android/mobilebank/azr.java` - class

| Field | JSON | Type |
|---|---|---|
| `text` | `text` | `String` |
| `additionalText` | `additionalText` | `String` |
| `link` | `link` | `bzr` |
| `location` | `location` | `String` |
| `type` | `type` | `String` |

### `b07`

`ru/gazprombank/android/mobilebank/b07.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `docId` | `String` |
| `withSign` | `isZip` | `boolean` |

### `b080`

`ru/gazprombank/android/mobilebank/b080.java` - class

| Field | JSON | Type |
|---|---|---|
| `sections` | `section` | `List<giokf9pMDoMP61F5iAFcyUoihjCf>` |
| `externalSections` | `externalSection` | `List<CrUrKONv14urtbMVhC>` |
| `rankingRuleUuid` | `rankingRuleUuid` | `String` |
| `isInPositiveGroup` | `isInPositiveGroup` | `Boolean` |

### `B0BtZZAeLdROr9rK6mjr8WfAFv2p0`

`ru/gazprombank/android/mobilebank/B0BtZZAeLdROr9rK6mjr8WfAFv2p0.java` - class

| Field | JSON | Type |
|---|---|---|
| `baseCurrency` | `baseCurrency` | `String` |
| `rates` | `rates` | `List<RATE>` |
| `segmentType` | `segmentType` | `String` |
| `isCrossRate` | `isCrossRate` | `boolean` |
| `quoteCurrency` | `quoteCurrency` | `String` |
| `dateTime` | `dateTime` | `String` |
| `isFast` | `isFast` | `boolean` |

### `b0mnxRGRfVk`

`ru/gazprombank/android/mobilebank/b0mnxRGRfVk.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `status` | `status` | `gwb0` |
| `isUpdateAvailable` | `isUpdateAvailable` | `Boolean` |
| `date` | `date` | `String` |
| `address` | `address` | `String` |
| `interval` | `interval` | `z2g` |

### `b0n`

`ru/gazprombank/android/mobilebank/b0n.java` - class

| Field | JSON | Type |
|---|---|---|
| `extId` | `extId` | `String` |

### `b17`

`ru/gazprombank/android/mobilebank/b17.java` - class

| Field | JSON | Type |
|---|---|---|
| `typeCode` | `typeCode` | `String` |
| `categoryCode` | `categoryCode` | `String` |
| `fileCode` | `fileCode` | `String` |

### `b2a0`

`ru/gazprombank/android/mobilebank/b2a0.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `list` | `list` | `String` |
| `subtitle` | `subtitle` | `String` |
| `text` | `text` | `String` |
| `header` | `header` | `String` |

### `b3i0`

`ru/gazprombank/android/mobilebank/b3i0.java` - class

| Field | JSON | Type |
|---|---|---|
| `userInfoArrest` | `arrest` | `e3i0` |
| `userId` | `extId` | `String` |
| `clientType` | `typeCategory` | `String` |
| `phoneCountryCode` | `phoneCountryCode` | `String` |
| `pcKeysExpirationDate` | `pcKeysExpirationDate` | `String` |
| `gender` | `gender` | `String` |
| `addresses` | `addresses` | `List<c3i0>` |
| `patronymic` | `patronymic` | `String` |
| `firstname` | `firstname` | `String` |
| `isPatronymicVisibility` | `isPatronymicVisibility` | `Boolean` |
| `birthdate` | `birthdate` | `String` |
| `idPc` | `idPc` | `String` |
| `phoneCityCode` | `phoneCityCode` | `String` |
| `isBalanceVisibility` | `isBalanceVisibility` | `Boolean` |
| `mail` | `mail` | `String` |
| `documents` | `documents` | `List<i3i0>` |
| `phoneNumber` | `phoneNumber` | `String` |
| `birthPlace` | `birthPlace` | `String` |
| `detail` | `detail` | `h3i0` |
| `surname` | `surname` | `String` |

### `b4c0`

`ru/gazprombank/android/mobilebank/b4c0.java` - class

| Field | JSON | Type |
|---|---|---|
| `step` | `step` | `List<l3c0>` |
| `title` | `title` | `String` |

### `b4hZYOEEkcwOb1`

`ru/gazprombank/android/mobilebank/b4hZYOEEkcwOb1.java` - class

| Field | JSON | Type |
|---|---|---|
| `planAmount` | `planAmount` | `Long` |
| `diff` | `diff` | `Long` |
| `indicator` | `indicator` | `YPj1u0w4lxutpDhE0Yw` |

### `B6a8t1poJ7sYSUpTZE33cP`

`ru/gazprombank/android/mobilebank/B6a8t1poJ7sYSUpTZE33cP.java` - class

| Field | JSON | Type |
|---|---|---|
| `amount` | `amount` | `aYRQ63ewVeeZ244GqkuQFfF` |
| `rate` | `rate` | `ih40` |
| `anketaType` | `anketaType` | `String` |
| `contract` | `contract` | `CPTr0dcatubUK5M4mfxJlw0jvbiz` |

### `b6e0`

`ru/gazprombank/android/mobilebank/b6e0.java` - class

| Field | JSON | Type |
|---|---|---|
| `header` | `header` | `gc9` |
| `tape` | `items` | `List<ftg>` |

### `b6n`

`ru/gazprombank/android/mobilebank/b6n.java` - class

| Field | JSON | Type |
|---|---|---|
| `extId` | `extId` | `String` |
| `insurances` | `insuranceList` | `List<eof>` |
| `amount` | `amount` | `String` |
| `creationDate` | `creationDate` | `String` |
| `remainder` | `remainder` | `String` |
| `rate` | `rate` | `String` |

### `b6x`

`ru/gazprombank/android/mobilebank/b6x.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `description` | `description` | `String` |

### `b6ZD7ALEfB6gaBKB6VoajXpOW`

`ru/gazprombank/android/mobilebank/b6ZD7ALEfB6gaBKB6VoajXpOW.java` - class

| Field | JSON | Type |
|---|---|---|
| `name` | `name` | `String` |

### `b810`

`ru/gazprombank/android/mobilebank/b810.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `value` | `value` | `String` |

### `b8i`

`ru/gazprombank/android/mobilebank/b8i.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `v3h0` |
| `source` | `source` | `String` |
| `reason` | `reason` | `String` |
| `isChange` | `isChange` | `boolean` |
| `amount` | `amount` | `zmkTOpLAyUM` |
| `usedValue` | `usedAmount` | `kyh0` |
| `period` | `period` | `vzv` |

### `b980`

`ru/gazprombank/android/mobilebank/b980.java` - class

| Field | JSON | Type |
|---|---|---|
| `data` | `data` | `byte[]` |
| `prev` | `prev` | `b980` |
| `next` | `next` | `b980` |
| `owner` | `owner` | `boolean` |
| `pos` | `pos` | `int` |
| `limit` | `limit` | `int` |
| `shared` | `shared` | `boolean` |

### `b9a0`

`ru/gazprombank/android/mobilebank/b9a0.java` - class

| Field | JSON | Type |
|---|---|---|
| `alias` | `alias` | `String` |
| `bannerInfo` | `bannerInfo` | `z8a0` |
| `position` | `position` | `Integer` |
| `title` | `title` | `String` |
| `subtitle` | `subtitle` | `String` |

### `b9HGBsUOyJ`

`ru/gazprombank/android/mobilebank/b9HGBsUOyJ.java` - class

| Field | JSON | Type |
|---|---|---|
| `account` | `bonusAccount` | `List<CrUrKONv14urtbMVhC>` |

### `ba50`

`ru/gazprombank/android/mobilebank/ba50.java` - class

| Field | JSON | Type |
|---|---|---|
| `reissueReason` | `reissueReason` | `String` |
| `reissueMode` | `reissueMode` | `String` |
| `clientCategory` | `clientCategory` | `String` |
| `serviceCost` | `serviceCost` | `int` |

### `baa0`

`ru/gazprombank/android/mobilebank/baa0.java` - class

| Field | JSON | Type |
|---|---|---|
| `widget` | `widget` | `fba0` |
| `promoPage` | `promoPage` | `yaa0` |
| `buttonOpen` | `buttonOpen` | `daa0` |

### `BabyButton`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/BabyButton.java` - class

| Field | JSON | Type |
|---|---|---|
| `analyticsType` | `analyticsType` | `String` |
| `icon` | `icon` | `String` |
| `label` | `label` | `String` |
| `operationValues` | `operationValues` | `List<RequestDataOperationValue>` |
| `scenarioId` | `scenarioId` | `String` |

### `Backend`

`okhttp3/internal/concurrent/TaskRunner.java` - interface

| Field | JSON | Type |
|---|---|---|

### `BalanceChange`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/BalanceChange.java` - class

| Field | JSON | Type |
|---|---|---|
| `afterTransaction` | `afterTransaction` | `String` |
| `beforeTransaction` | `beforeTransaction` | `String` |
| `commission` | `commission` | `String` |

### `Bank`

`ru/gazprombank/mobile/bank/feature_payment_uin_api/domain/model/Bank.java` - class

| Field | JSON | Type |
|---|---|---|
| `bic` | `bic` | `String` |
| `fullName` | `fullName` | `String` |

### `BankAccount`

`ru/gazprombank/mobile/digital_ruble/core/data/model/BankAccount.java` - class

| Field | JSON | Type |
|---|---|---|
| `accountNumber` | `accountNumber` | `String` |
| `bic` | `bic` | `String` |

### `BankBin`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/BankBin.java` - class

| Field | JSON | Type |
|---|---|---|
| `bankBins` | `bins` | `List<BankBins>` |
| `code` | `code` | `String` |
| `icon` | `icon` | `String` |
| `name` | `name` | `String` |

### `BankBins`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/BankBins.java` - class

| Field | JSON | Type |
|---|---|---|
| `paymentSystem` | `paymentSystem` | `String` |
| `ranges` | `ranges` | `List<BinRange>` |

### `BankModel`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/BankModel.java` - class

| Field | JSON | Type |
|---|---|---|
| `icon` | `icon` | `String` |
| `isRelevantBank` | `isRelevantBank` | `Boolean` |
| `label` | `label` | `String` |
| `sbpId` | `sbpId` | `String` |
| `showRedirectNotice` | `showRedirectNotice` | `Boolean` |

### `BanksBinResponseData`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/BanksBinResponseData.java` - class

| Field | JSON | Type |
|---|---|---|
| `banks` | `banks` | `List<BankBin>` |
| `code` | `code` | `String` |
| `name` | `name` | `String` |
| `operation` | `operation` | `OperationsValues` |
| `paymentSystems` | `paymentSystems` | `List<PaymentSystem>` |
| `scenarioId` | `id` | `String` |

### `BanksBinResponseScenarios`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/BanksBinResponseScenarios.java` - class

| Field | JSON | Type |
|---|---|---|
| `scenarios` | `scenarios` | `List<BanksBinResponseData>` |

### `BannerAction`

`ru/gazprombank/mobile/bank/feature_storefront/product/data/model/BannerAction.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `ActionType` |
| `callType` | `callType` | `CallType` |
| `target` | `target` | `String` |
| `targetParameters` | `targetParameters` | `List<i6e0>` |

### `BannerImagePositionType`

`ru/gazprombank/mobile/bank/feature_storefront/product/data/model/BannerImagePositionType.java` - class

| Field | JSON | Type |
|---|---|---|
| `CENTER` | `CENTER` | `enum` |
| `RIGHT` | `RIGHT` | `enum` |

### `BannerLabel`

`ru/gazprombank/mobile/bank/feature_storefront/product/data/model/BannerLabel.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `icon` | `icon` | `String` |
| `color` | `color` | `String` |
| `backgroundColor` | `backgroundColor` | `String` |
| `shape` | `shape` | `ShapeType` |

### `BannerResponse`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus/data/model/banners/BannerResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `activeBannerBackground` | `activeBannerBackground` | `String` |
| `bottomSheet` | `bottomSheet` | `BottomSheetBannerResponse` |
| `bannerBackground` | `bannerBackground` | `String` |
| `bannerImage` | `bannerImage` | `String` |
| `location` | `location` | `String` |
| `alias` | `alias` | `String` |
| `tapButtonBackgroundColor` | `tapButtonBackgroundColor` | `String` |
| `bannerTitle` | `bannerTitle` | `Text` |
| `buttonBackgroundColor` | `buttonBackgroundColor` | `String` |
| `bannerSubtitle` | `bannerSubtitle` | `Text` |
| `belong` | `belong` | `Belong` |
| `productCode` | `productCode` | `String` |

### `BannerSourceData`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/request/BannerSourceData.java` - class

| Field | JSON | Type |
|---|---|---|
| `callPoint` | `callPoint` | `String` |
| `visitPurpose` | `visitPurpose` | `String` |

### `BannerType`

`ru/gazprombank/mobile/bank/featureslides/data/model/CategoryModel.java` - class

| Field | JSON | Type |
|---|---|---|
| `FULL_WIDTH` | `fullwidth` | `enum` |
| `NORMAL` | `normal` | `enum` |
| `OUTLINE` | `outline` | `enum` |
| `CURRENCY_FULL_WIDTH` | `fullwidthCurrency` | `enum` |

### `bar`

`ru/gazprombank/android/mobilebank/bar.java` - class

| Field | JSON | Type |
|---|---|---|
| `details` | `details` | `List<aar>` |

### `BaseRequest`

`ru/gazprombank/mobile/bank/core_network/model/baserequest/BaseRequest.java` - class

| Field | JSON | Type |
|---|---|---|
| `data` | `data` | `DATA` |
| `meta` | `meta` | `MetaChannelInfo` |

### `BaseResponse`

`ru/gazprombank/mobile/bank/core_network/model/baseresponse/BaseResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `action` | `action` | `String` |
| `actualTimestamp` | `actualTimestamp` | `String` |
| `advicesList` | `policyAdvices` | `List<PolicyAdvice>` |
| `authorization` | `authorization` | `AuthorizationModel` |
| `data` | `data` | `DATA` |
| `error` | `error` | `Error` |
| `headers` | `headers` | `Headers` |
| `message` | `message` | `Message` |
| `screen` | `screen` | `ScreenModel` |
| `signAdvices` | `signAdvices` | `List<SignAdvice>` |
| `status` | `status` | `String` |
| `statusCode` | `statusCode` | `Integer` |
| `url` | `url` | `String` |
| `warning` | `warning` | `Warning` |

### `bba0`

`ru/gazprombank/android/mobilebank/bba0.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `value` | `value` | `List<cba0>` |

### `bd3`

`ru/gazprombank/android/mobilebank/bd3.java` - class

| Field | JSON | Type |
|---|---|---|

### `be70`

`ru/gazprombank/android/mobilebank/be70.java` - class

| Field | JSON | Type |
|---|---|---|
| `name` | `name` | `String` |

### `Belong`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus/data/model/banners/BannerResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `bannerCode` | `bannerCode` | `String` |
| `bannerType` | `bannerType` | `BannerType` |

### `Benefit`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus/data/model/hold_screen/HoldScreenResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `icon` | `icon` | `String` |
| `title` | `title` | `String` |
| `description` | `description` | `String` |

### `BenefitAction`

`ru/gazprombank/mobile/bank/feature_storefront/product/data/model/BenefitAction.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `BenefitActionType` |
| `callType` | `callType` | `CallType` |
| `target` | `target` | `String` |

### `BenefitActionType`

`ru/gazprombank/mobile/bank/feature_storefront/product/data/model/BenefitAction.java` - class

| Field | JSON | Type |
|---|---|---|
| `BANNER` | `banner` | `enum` |
| `NONE` | `NONE` | `enum` |

### `BenefitBanner`

`ru/gazprombank/mobile/bank/feature_storefront/product/data/model/BenefitBanner.java` - class

| Field | JSON | Type |
|---|---|---|
| `uuid` | `uuid` | `String` |
| `action` | `action` | `BenefitAction` |
| `imagePosition` | `imagePosition` | `BenefitImagePositionType` |
| `bannerImage` | `bannerImage` | `String` |
| `backgroundStyle` | `backgroundStyle` | `String` |
| `bannerType` | `bannerType` | `BenefitBannerType` |
| `title` | `title` | `String` |
| `titleStyle` | `titleStyle` | `String` |

### `BenefitBannerType`

`ru/gazprombank/mobile/bank/feature_storefront/product/data/model/BenefitBanner.java` - class

| Field | JSON | Type |
|---|---|---|
| `FULL_WIDTH` | `fullwidth` | `enum` |
| `NORMAL` | `normal` | `enum` |

### `BenefitImagePositionType`

`ru/gazprombank/mobile/bank/feature_storefront/product/data/model/BenefitBanner.java` - class

| Field | JSON | Type |
|---|---|---|
| `LEFT` | `LEFT` | `enum` |
| `RIGHT` | `RIGHT` | `enum` |

### `BenefitResponse`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus/data/model/onboarding/BenefitResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `description` | `description` | `String` |
| `image` | `image` | `String` |

### `BenefitsWithCardResponse`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus/data/model/landing_page/BenefitsWithCardResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `titleColor` | `titleColor` | `String` |
| `benefits` | `benefits` | `List<Benefit>` |

### `BenefitWidget`

`ru/gazprombank/mobile/bank/feature_storefront/product/data/model/BenefitWidget.java` - class

| Field | JSON | Type |
|---|---|---|
| `uuid` | `uuid` | `String` |
| `description` | `description` | `String` |
| `valueStyle` | `valueStyle` | `String` |
| `value` | `value` | `String` |
| `titleStyle` | `titleStyle` | `String` |
| `widgetType` | `widgetType` | `WidgetType` |
| `descriptionStyle` | `descriptionStyle` | `String` |
| `label` | `label` | `CrUrKONv14urtbMVhC` |
| `action` | `action` | `BenefitAction` |
| `backgroundStyle` | `backgroundStyle` | `String` |
| `title` | `title` | `String` |

### `bf4`

`ru/gazprombank/android/mobilebank/bf4.java` - class

| Field | JSON | Type |
|---|---|---|
| `uuid` | `uuid` | `String` |
| `faq` | `faq` | `List<ug4>` |
| `action` | `action` | `Action` |
| `location` | `location` | `String` |
| `title` | `title` | `String` |
| `titleStyle` | `titleStyle` | `String` |
| `backgroundStyle` | `backgroundStyle` | `String` |

### `bfCjTHOc3dAiAQU`

`ru/gazprombank/android/mobilebank/bfCjTHOc3dAiAQU.java` - class

| Field | JSON | Type |
|---|---|---|
| `numCode` | `numCode` | `String` |
| `charCode` | `charCode` | `String` |

### `bhr`

`ru/gazprombank/android/mobilebank/bhr.java` - class

| Field | JSON | Type |
|---|---|---|
| `automationRuleId` | `automationRuleId` | `String` |

### `BinRange`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/BinRange.java` - class

| Field | JSON | Type |
|---|---|---|
| `high` | `high` | `String` |
| `low` | `low` | `String` |

### `BioSettingsResponse`

`ru/gazprombank/mobile/bank/feature_ebs/data/model/BioSettingsResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `appBio` | `appBio` | `j6maU2Xo1MCkC8UEBfAcJ72GG` |
| `init` | `init` | `w1f` |
| `onBoarding` | `onboarding` | `piq` |

### `BIXoybQsSpU7lPLkjohwVnF1G`

`ru/gazprombank/android/mobilebank/BIXoybQsSpU7lPLkjohwVnF1G.java` - class

| Field | JSON | Type |
|---|---|---|
| `number` | `number` | `String` |
| `text` | `text` | `String` |
| `color` | `color` | `String` |

### `bKLLP7Lw6f4chudy`

`ru/gazprombank/android/mobilebank/bKLLP7Lw6f4chudy.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `content` | `content` | `List<b2a0>` |

### `bl10`

`ru/gazprombank/android/mobilebank/bl10.java` - class

| Field | JSON | Type |
|---|---|---|
| `referralProgramProducts` | `referralProgramProducts` | `Hxp7cgpylxLOkTXDOpqpVUo71` |
| `referralProgramInformation` | `referralProgramInformation` | `CrUrKONv14urtbMVhC` |

### `blh0`

`ru/gazprombank/android/mobilebank/blh0.java` - class

| Field | JSON | Type |
|---|---|---|
| `locationMark` | `locationMark` | `String` |
| `action` | `action` | `Action` |
| `advBadge` | `advBadge` | `ZvXI0ywkZpvFpADXUppjzwKZu` |
| `backgroundStyle` | `backgroundStyle` | `String` |
| `offerName` | `offerName` | `String` |
| `offerNameStyle` | `offerNameStyle` | `String` |
| `bannerUrl` | `bannerUrl` | `String` |

### `BlockType`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus/data/model/dynamic_content/DynamicContentResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `PARTNERS_BLOCK` | `PARTNERS_BLOCK` | `enum` |

### `blw`

`ru/gazprombank/android/mobilebank/blw.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `percent` | `percent` | `double` |
| `countCategories` | `countCategories` | `int` |
| `totalAmount` | `totalAmount` | `zmkTOpLAyUM` |
| `icon` | `icon` | `vkw` |
| `color` | `color` | `String` |
| `roundedPercent` | `roundedPercent` | `double` |
| `categories` | `categories` | `List<dlw>` |
| `colorToken` | `colorToken` | `String` |
| `iconColor` | `iconColor` | `String` |

### `bN4OtRKYdY0y4bfRGRs595RJN2ErX`

`ru/gazprombank/android/mobilebank/bN4OtRKYdY0y4bfRGRs595RJN2ErX.java` - class

| Field | JSON | Type |
|---|---|---|
| `categories` | `categories` | `List<String>` |

### `bo0`

`ru/gazprombank/android/mobilebank/bo0.java` - class

| Field | JSON | Type |
|---|---|---|
| `serialId` | `serialId` | `String` |
| `status` | `status` | `String` |
| `cert` | `cert` | `String` |
| `type` | `type` | `DwCertType` |
| `startDate` | `startDate` | `Long` |
| `endDate` | `endDate` | `Long` |
| `actualTimeStamp` | `actualTimeStamp` | `Long` |

### `BottomSheet`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus/data/model/dynamic_content/DynamicContentResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `tariffCodes` | `tariffCodes` | `List<String>` |
| `underMessage` | `underMessage` | `String` |
| `messages` | `messages` | `List<String>` |
| `headerMessage` | `headerMessage` | `String` |
| `description` | `description` | `String` |
| `type` | `type` | `Type` |
| `action` | `action` | `BottomSheetAction` |
| `headerImage` | `headerImage` | `String` |
| `title` | `title` | `String` |

### `BottomSheetAction`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus/data/model/dynamic_content/DynamicContentResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `link` | `link` | `Action` |
| `button` | `button` | `Action` |

### `BottomSheetBannerResponse`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus/data/model/banners/BottomSheetBannerResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `button` | `button` | `Button` |
| `linkAbout` | `linkAbout` | `Button` |
| `textList` | `textList` | `List<TextItem>` |
| `titleColor` | `titleColor` | `String` |
| `subtitle` | `subtitle` | `String` |
| `subtitleColor` | `subtitleColor` | `String` |

### `bpt`

`ru/gazprombank/android/mobilebank/bpt.java` - class

| Field | JSON | Type |
|---|---|---|
| `debtAmount` | `debtAmount` | `emp` |
| `startDate` | `startDate` | `String` |
| `totalAmount` | `totalAmount` | `emp` |
| `feePercentAmount` | `feePercentAmount` | `emp` |
| `percentAmount` | `percentAmount` | `emp` |
| `percentDebtAmount` | `percentDebtAmount` | `emp` |
| `feeDebtAmount` | `feeDebtAmount` | `emp` |

### `BqaUICEklWxUNVmn`

`ru/gazprombank/android/mobilebank/BqaUICEklWxUNVmn.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `participated` | `participated` | `String` |
| `errorParticipatedPopUp` | `errorParticipatedPopUp` | `String` |
| `successParticipatedPopUp` | `successParticipatedPopUp` | `String` |
| `scenarioId` | `scenarioId` | `String` |
| `description` | `description` | `String` |
| `bankOffers` | `bankOffers` | `List<crp>` |
| `notParticipated` | `notParticipated` | `String` |
| `partnerTabName` | `tabPartner` | `String` |
| `bankTabName` | `tabBank` | `String` |
| `cashbackTermTitle` | `cashbackTermTitle` | `String` |
| `promotionPeriodText` | `promotionPeriodText` | `String` |

### `bqk`

`ru/gazprombank/android/mobilebank/bqk.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `bulletPoints` | `bulletpoints` | `List<String>` |

### `BSE5tUNTMLW7vV`

`ru/gazprombank/android/mobilebank/BSE5tUNTMLW7vV.java` - class

| Field | JSON | Type |
|---|---|---|
| `strategy` | `strategy` | `String` |
| `lag` | `lag` | `String` |

### `bsg`

`ru/gazprombank/android/mobilebank/bsg.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `isBullet` | `isBullet` | `Boolean` |

### `Buffer`

`okio/Buffer.java` - class

| Field | JSON | Type |
|---|---|---|
| `head` | `head` | `b980` |
| `size` | `size` | `long` |

### `BufferedSink`

`okio/BufferedSink.java` - interface

| Field | JSON | Type |
|---|---|---|

### `BufferedSource`

`okio/BufferedSource.java` - interface

| Field | JSON | Type |
|---|---|---|

### `bum`

`ru/gazprombank/android/mobilebank/bum.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `email` | `email` | `String` |
| `emailSubject` | `emailSubject` | `String` |
| `button` | `button` | `String` |

### `bup`

`ru/gazprombank/android/mobilebank/bup.java` - class

| Field | JSON | Type |
|---|---|---|
| `region` | `region` | `String` |
| `metro` | `metro` | `List<bvl>` |
| `cb` | `cb` | `String` |
| `cityFiasId` | `cityFiasId` | `String` |
| `fullAddress` | `fullAddress` | `String` |
| `shortAddress` | `shortAddress` | `String` |
| `settlement` | `settlement` | `String` |
| `nearestSubway` | `nearestSubway` | `String` |
| `regionType` | `regionType` | `String` |
| `cityFiasCode` | `cityFiasCode` | `String` |
| `location` | `location` | `String` |
| `kladrCode` | `kladrCode` | `String` |
| `fiasId` | `fiasId` | `String` |
| `fiasCode` | `fiasCode` | `String` |
| `nearestCity` | `nearestCity` | `String` |
| `settlementType` | `settlementType` | `String` |

### `buq`

`ru/gazprombank/android/mobilebank/buq.java` - class

| Field | JSON | Type |
|---|---|---|
| `partnerId` | `partnerId` | `String` |
| `accountConsents` | `accountConsents` | `List<hQymIQlvYfU5O>` |
| `partnerName` | `partnerName` | `String` |
| `iconUrl` | `iconUrl` | `String` |
| `status` | `status` | `String` |

### `Button`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus/data/model/hold_screen/HoldScreenResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `text` | `text` | `String` |

### `ButtonColor`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus/data/model/landing_page/CrmActionResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `PRIMARY` | `Primary` | `enum` |
| `PRIMARY_BLACK` | `PrimaryBlack` | `enum` |
| `PRIMARY_PREMIUM` | `PrimaryPremium` | `enum` |
| `PRIMARY_PRIVATE` | `PrimaryPrivate` | `enum` |
| `SECONDARY` | `Secondary` | `enum` |
| `STATIC_BLACK` | `StaticBlack` | `enum` |
| `STATIC_WHITE` | `StaticWhite` | `enum` |
| `GHOST` | `Ghost` | `enum` |

### `ButtonType`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus/data/model/landing_page/CrmActionResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `BUTTON` | `button` | `enum` |
| `LINK` | `LINK` | `enum` |
| `INFO` | `info` | `enum` |

### `bvl`

`ru/gazprombank/android/mobilebank/bvl.java` - class

| Field | JSON | Type |
|---|---|---|
| `line` | `line` | `aai` |
| `name` | `name` | `String` |
| `icon` | `icon` | `ahe` |
| `distance` | `distance` | `String` |

### `bwtMeM0XrNdl`

`ru/gazprombank/android/mobilebank/bwtMeM0XrNdl.java` - class

| Field | JSON | Type |
|---|---|---|
| `exchangeCurrencies` | `exchangeCurrencies` | `List<String>` |
| `swallowedCard` | `swallowedCard` | `rjd0` |
| `currencies` | `currencies` | `List<String>` |
| `isAccessibility` | `isAccessibility` | `Boolean` |
| `model` | `model` | `String` |
| `tid` | `tid` | `String` |
| `notice` | `notice` | `String` |
| `services` | `services` | `List<TRbz5gKg55g8>` |
| `paymentSystems` | `paymentSystems` | `List<String>` |
| `geolocation` | `geolocation` | `lv6` |
| `atmType` | `atmType` | `String` |
| `bank` | `bank` | `mIIcdnruvlFZmNfxcco7V` |
| `schedule` | `schedule` | `String` |
| `moscowTimeDifference` | `moscowTimeDifference` | `String` |
| `inventoryNumber` | `inventoryNumber` | `String` |
| `calculatedDistance` | `calculatedDistance` | `String` |
| `schedules` | `schedules` | `List<Object>` |
| `serialNumber` | `serialNumber` | `String` |
| `isPersonalAtm` | `isPersonalAtm` | `Boolean` |
| `address` | `address` | `MdfuHkTyMKk7ll0gPtylorvMGumU` |

### `BWVefcVMp7zC6eWjYfktDVayLlax`

`ru/gazprombank/android/mobilebank/BWVefcVMp7zC6eWjYfktDVayLlax.java` - class

| Field | JSON | Type |
|---|---|---|
| `mobile` | `mobile` | `String` |
| `web` | `web` | `String` |

### `bx6Q4AdWOCiRAz7w`

`ru/gazprombank/android/mobilebank/bx6Q4AdWOCiRAz7w.java` - class

| Field | JSON | Type |
|---|---|---|
| `cardSettings` | `cardSettings` | `qsxhf5Bch3lP9LloPOAdZXza4u` |

### `bxm`

`ru/gazprombank/android/mobilebank/bxm.java` - class

| Field | JSON | Type |
|---|---|---|
| `fullAddress` | `fullAddress` | `String` |

### `bxp`

`ru/gazprombank/android/mobilebank/bxp.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `fullAddress` | `fullAddress` | `String` |
| `officeNumber` | `officeNumber` | `String` |
| `scheduleInfo` | `schedule` | `String` |

### `bxxET2HCTp`

`ru/gazprombank/android/mobilebank/nel.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `description` | `description` | `String` |
| `icon` | `icon` | `CrUrKONv14urtbMVhC` |

### `by6`

`ru/gazprombank/android/mobilebank/by6.java` - class

| Field | JSON | Type |
|---|---|---|
| `displayName` | `displayName` | `String` |
| `scenarioId` | `scenarioId` | `String` |
| `items` | `items` | `List<cy6>` |

### `ByteString`

`okio/ByteString.java` - class

| Field | JSON | Type |
|---|---|---|
| `data` | `data` | `byte[]` |
| `hashCode` | `hashCode` | `int` |
| `utf8` | `utf8` | `String` |

### `bz6`

`ru/gazprombank/android/mobilebank/bz6.java` - class

| Field | JSON | Type |
|---|---|---|
| `steps` | `steps` | `List<String>` |

### `bzr`

`ru/gazprombank/android/mobilebank/bzr.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `value` | `value` | `String` |

### `c07`

`ru/gazprombank/android/mobilebank/c07.java` - class

| Field | JSON | Type |
|---|---|---|
| `currency` | `currency` | `String` |
| `extId` | `extId` | `String` |

### `c0n`

`ru/gazprombank/android/mobilebank/c0n.java` - class

| Field | JSON | Type |
|---|---|---|
| `insurances` | `insurances` | `List<yzm>` |
| `url` | `url` | `String` |
| `questions` | `questions` | `List<o3n>` |
| `informer` | `informer` | `j0n` |
| `email` | `email` | `fzm` |

### `c2`

`ru/gazprombank/android/mobilebank/c2.java` - class

| Field | JSON | Type |
|---|---|---|
| `text` | `text` | `String` |
| `color` | `color` | `String` |

### `C2673a`

`ru/bgs/pcm/C2673a.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `Context` |
| `b` | `b` | `SharedPreferences` |
| `c` | `c` | `KeyStore` |

### `C2674a0`

`ru/bgs/pcm/C2674a0.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `String` |
| `b` | `b` | `String` |

### `C2675b`

`ru/bgs/pcm/C2675b.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `Context` |

### `C2677c`

`ru/bgs/pcm/C2677c.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `OkHttpClient` |
| `b` | `b` | `Config` |
| `c` | `c` | `Lazy` |

### `C2682e0`

`ru/bgs/pcm/C2682e0.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `efn<HandleEvent>` |
| `b` | `b` | `i1a0<HandleEvent>` |

### `C2699r`

`ru/bgs/pcm/C2699r.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `C2700s` |
| `b` | `b` | `C2682e0` |
| `c` | `c` | `ILogger` |

### `C2700s`

`ru/bgs/pcm/C2700s.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `C2705x` |
| `b` | `b` | `K` |
| `c` | `c` | `C2677c` |
| `d` | `d` | `C2703v` |
| `e` | `e` | `ILogger` |
| `f` | `f` | `Gson` |

### `C2703v`

`ru/bgs/pcm/C2703v.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `a` |
| `b` | `b` | `SQLiteDatabase` |
| `c` | `c` | `int` |

### `C2704w`

`ru/bgs/pcm/C2704w.java` - class

| Field | JSON | Type |
|---|---|---|
| `b` | `b` | `C2673a` |

### `C2705x`

`ru/bgs/pcm/C2705x.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `Context` |

### `c310`

`ru/gazprombank/android/mobilebank/c310.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `value` | `value` | `String` |

### `c3g`

`ru/gazprombank/android/mobilebank/c3g.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `action` | `action` | `Action` |
| `bannerImage` | `bannerImage` | `String` |
| `backgroundStyle` | `backgroundStyle` | `String` |
| `titleStyle` | `titleStyle` | `String` |
| `description` | `description` | `String` |
| `descriptionStyle` | `descriptionStyle` | `String` |

### `c3i0`

`ru/gazprombank/android/mobilebank/c3i0.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `String` |
| `fullAddress` | `fullAddress` | `String` |

### `C3pQZLY7fnK6BnO9ys`

`ru/gazprombank/android/mobilebank/C3pQZLY7fnK6BnO9ys.java` - class

| Field | JSON | Type |
|---|---|---|
| `event` | `event` | `vx3` |
| `ext` | `ext` | `List<vx3.CrUrKONv14urtbMVhC>` |

### `c450`

`ru/gazprombank/android/mobilebank/c450.java` - class

| Field | JSON | Type |
|---|---|---|
| `icon` | `image` | `String` |
| `title` | `title` | `String` |
| `subtitle` | `subtitle` | `String` |
| `type` | `type` | `String` |

### `C6cYsY83li2SZoSL9LnVX4C6D`

`ru/gazprombank/android/mobilebank/C6cYsY83li2SZoSL9LnVX4C6D.java` - class

| Field | JSON | Type |
|---|---|---|
| `filter` | `filter` | `z15` |

### `c6udZmqUMvGfSmnp`

`ru/gazprombank/android/mobilebank/c6udZmqUMvGfSmnp.java` - class

| Field | JSON | Type |
|---|---|---|
| `pledgeType` | `pledgeType` | `String` |
| `discount` | `discount` | `f2` |
| `calcStrategy` | `calcStrategy` | `String` |
| `bundles` | `bundles` | `List<z890>` |
| `commissionProducts` | `commissionProducts` | `List<tm00>` |
| `tariff` | `tariff` | `ece0` |
| `discountRateInfo` | `discountRateInfo` | `a2` |
| `totalCreditCost` | `totalCreditCost` | `String` |
| `effectiveRate` | `effectiveRate` | `String` |
| `services` | `services` | `List<UqrJPrxYglE8O2jEOys9yRayHf>` |

### `c980`

`ru/gazprombank/android/mobilebank/c980.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `name` | `name` | `String` |
| `isEnabled` | `isEnabled` | `boolean` |

### `c9a0`

`ru/gazprombank/android/mobilebank/c9a0.java` - class

| Field | JSON | Type |
|---|---|---|
| `position` | `position` | `Integer` |
| `label` | `label` | `String` |

### `ca3tUHZ3YPwYeZ`

`ru/gazprombank/android/mobilebank/ca3tUHZ3YPwYeZ.java` - class

| Field | JSON | Type |
|---|---|---|
| `value` | `value` | `String` |
| `label` | `label` | `String` |

### `caa0`

`ru/gazprombank/android/mobilebank/caa0.java` - class

| Field | JSON | Type |
|---|---|---|
| `text` | `text` | `String` |
| `bottomSheet` | `bottomSheetInternal` | `j9a0` |
| `link` | `link` | `jaa0` |
| `image` | `image` | `zke` |
| `backgroundColor` | `backgroundColor` | `String` |
| `title` | `title` | `String` |
| `startSum` | `startSum` | `Double` |
| `endSum` | `endSum` | `Double` |

### `CABwO2puMvcQ`

`ru/gazprombank/android/mobilebank/CABwO2puMvcQ.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `description` | `description` | `String` |
| `buttonText` | `ok` | `String` |

### `Cache`

`okhttp3/Cache.java` - class

| Field | JSON | Type |
|---|---|---|
| `cache` | `cache` | `DiskLruCache` |
| `hitCount` | `hitCount` | `int` |
| `networkCount` | `networkCount` | `int` |
| `requestCount` | `requestCount` | `int` |
| `writeAbortCount` | `writeAbortCount` | `int` |
| `writeSuccessCount` | `writeSuccessCount` | `int` |

### `CacheControl`

`okhttp3/CacheControl.java` - class

| Field | JSON | Type |
|---|---|---|
| `headerValue` | `headerValue` | `String` |
| `immutable` | `immutable` | `boolean` |
| `isPrivate` | `isPrivate` | `boolean` |
| `isPublic` | `isPublic` | `boolean` |
| `maxAgeSeconds` | `maxAgeSeconds` | `int` |
| `maxStaleSeconds` | `maxStaleSeconds` | `int` |
| `minFreshSeconds` | `minFreshSeconds` | `int` |
| `mustRevalidate` | `mustRevalidate` | `boolean` |
| `noCache` | `noCache` | `boolean` |
| `noStore` | `noStore` | `boolean` |
| `noTransform` | `noTransform` | `boolean` |
| `onlyIfCached` | `onlyIfCached` | `boolean` |
| `sMaxAgeSeconds` | `sMaxAgeSeconds` | `int` |

### `CalculationStatus`

`ru/gazprombank/mobile/bank/feature_osago/api/model/CalculationStatus.java` - class

| Field | JSON | Type |
|---|---|---|
| `PENDING` | `PENDING` | `enum` |
| `COMPLETE` | `COMPLETE` | `enum` |

### `Call`

`okhttp3/Call.java` - interface

| Field | JSON | Type |
|---|---|---|

### `Callback`

`okhttp3/Callback.java` - interface

| Field | JSON | Type |
|---|---|---|

### `CallType`

`ru/gazprombank/mobile/bank/feature_storefront/product/data/model/dto/CallType.java` - class

| Field | JSON | Type |
|---|---|---|
| `NATIVE` | `native` | `enum` |
| `WEB` | `web` | `enum` |
| `WEB_EXT` | `webExt` | `enum` |
| `SCENARIO` | `scenario` | `enum` |
| `LITE` | `lite` | `enum` |

### `CallTypeData`

`ru/gazprombank/mobile/bank/feature_amc_products/data/model/common/CallTypeData.java` - class

| Field | JSON | Type |
|---|---|---|
| `PDF` | `PDF` | `enum` |
| `WEB` | `WEB` | `enum` |
| `SCENARIO` | `SCENARIO` | `enum` |
| `NATIVE` | `NATIVE` | `enum` |
| `BOTTOM_SHEET` | `BOTTOMSHEET` | `enum` |
| `APPLINK` | `APPLINK` | `enum` |
| `CALLBACK` | `CALLBACK` | `enum` |

### `CaN27nHmnXTeNh3lX`

`ru/gazprombank/android/mobilebank/CaN27nHmnXTeNh3lX.java` - class

| Field | JSON | Type |
|---|---|---|
| `serviceId` | `serviceId` | `String` |
| `orderByList` | `orderByList` | `List<EJHN7csB6zgMmL5Cql8wFgCWIhr>` |
| `pageSize` | `pageSize` | `int` |
| `pageOffset` | `pageOffset` | `int` |
| `applicationStatusId` | `applicationStatusId` | `List<String>` |
| `dynamicsCalcTimeFrom` | `dynamicsCalcTimeFrom` | `String` |
| `dynamicsCalcTimeTo` | `dynamicsCalcTimeTo` | `String` |

### `cao0kpwrawwljc`

`ru/gazprombank/android/mobilebank/cao0kpwrawwljc.java` - class

| Field | JSON | Type |
|---|---|---|
| `secondary` | `secondary` | `String` |
| `primary` | `primary` | `String` |

### `Card`

`ru/gazprombank/mobile/bank/feature_private_service_package/data/model/PrivilegeAccrualsResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `extId` | `extId` | `String` |
| `currency` | `currency` | `String` |
| `icon` | `icon` | `String` |
| `maskNum` | `maskNum` | `String` |
| `balance` | `balance` | `String` |
| `status` | `state` | `Status` |
| `name` | `name` | `String` |

### `CardCvvData`

`ru/gazprombank/mobile/bank/feature_products_api/card/data/model/CardCvvData.java` - class

| Field | JSON | Type |
|---|---|---|
| `cvv` | `cvv2` | `String` |

### `CardDetails`

`ru/gazprombank/mobile/bank/feature_credit_card_detail_info/data/models/CardDetails.java` - class

| Field | JSON | Type |
|---|---|---|
| `details` | `detail` | `Zrfra1t6iUDdZ6tWkaNI` |
| `cashbackCategory` | `cashbackCategory` | `sJZAY15P3ZpovH6yaM` |
| `contractStartDate` | `contractStartDate` | `String` |
| `loyalty` | `loyalty` | `XuDpQxsi03` |
| `balance` | `balance` | `CrUrKONv14urtbMVhC` |
| `productName` | `productName` | `String` |
| `productCode` | `productCode` | `String` |
| `number` | `number` | `String` |

### `CardInfo`

`ru/gazprombank/mobile/bank/feature_products_api/card/data/model/CardInfo.java` - class

| Field | JSON | Type |
|---|---|---|
| `actions` | `actions` | `List<of00>` |
| `additional` | `additional` | `int` |
| `balance` | `balance` | `emp` |
| `colorScheme` | `colorScheme` | `ms00` |
| `components` | `components` | `List<String>` |
| `contractCloseDatePlan` | `contractCloseDatePlan` | `String` |
| `contractCreationDate` | `contractStartDate` | `String` |
| `design` | `design` | `String` |
| `designCategory` | `designCategory` | `String` |
| `detail` | `loan` | `CardLoan` |
| `details` | `detail` | `Detail` |
| `detailsWarnings` | `detailsWarnings` | `List<ii10>` |
| `displayNumber` | `maskNum` | `String` |
| `extId` | `extId` | `String` |
| `grace` | `gracePeriodInfo` | `Grace` |
| `graceExtensionsChecks` | `graceExtensionsChecks` | `Boolean` |
| `isBounded` | `isBounded` | `boolean` |
| `isFavorite` | `isFavourite` | `Boolean` |
| `isHidden` | `isHidden` | `Boolean` |
| `isMaster` | `isMaster` | `Boolean` |
| `isOverdraft` | `isOverdraft` | `Boolean` |
| `isPayPass` | `isPayPass` | `Boolean` |
| `isSafe` | `isSafe` | `Boolean` |
| `issueType` | `issueType` | `String` |
| `jsonMemberPrivate` | `private` | `JsonMemberPrivate` |
| `limits` | `limits` | `Limits` |
| `name` | `name` | `w610` |
| `panReferenceId` | `panReferenceId` | `List<String>` |
| `parentId` | `parentId` | `String` |
| `paySystem` | `paySystem` | `NameAndCodeModel` |
| `possibility` | `possibility` | `CardPossibility` |
| `productIconUrl` | `productIconUrl` | `String` |
| `productImageUrl` | `productImageUrl` | `String` |
| `requisites` | `requisites` | `ScreenModel` |
| `state` | `state` | `dh10` |
| `type` | `type` | `CardType` |
| `warnings` | `warnings` | `List<ii10>` |

### `CardLoan`

`ru/gazprombank/mobile/bank/feature_products_api/card/data/model/CardLoan.java` - class

| Field | JSON | Type |
|---|---|---|
| `minPayment` | `minPayment` | `emp` |
| `overdue` | `overdue` | `Overdue` |
| `totalAmount` | `overdueTotalAmount` | `emp` |
| `totalMinPayment` | `totalMinPayment` | `emp` |

### `CardOverdue`

`ru/gazprombank/mobile/bank/feature_products_api/card/data/model/CardOverdue.java` - class

| Field | JSON | Type |
|---|---|---|
| `debtAmount` | `debtAmount` | `emp` |
| `feeDebtAmount` | `feeDebtAmount` | `emp` |
| `feeTotalAmount` | `feeTotalAmount` | `emp` |
| `overdueCommission` | `overdueCommission` | `emp` |
| `percentAmount` | `percentAmount` | `emp` |
| `percentDebtAmount` | `percentDebtAmount` | `emp` |
| `percentPaymentAmount` | `percentPaymentAmount` | `emp` |
| `totalAmount` | `totalAmount` | `emp` |

### `CardPartNumberData`

`ru/gazprombank/mobile/bank/feature_products_api/card/data/model/CardPartNumberData.java` - class

| Field | JSON | Type |
|---|---|---|
| `partNumber` | `partNum` | `String` |

### `CardPossibility`

`ru/gazprombank/mobile/bank/feature_products_api/card/data/model/CardPossibility.java` - class

| Field | JSON | Type |
|---|---|---|
| `operations` | `operations` | `List<String>` |

### `CardsResponse`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus/data/model/conditions/CardsResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `extId` | `extId` | `String` |
| `tariffs` | `tariff` | `List<dce0>` |
| `balance` | `balance` | `CrUrKONv14urtbMVhC` |
| `segment` | `segment` | `String` |
| `design` | `design` | `String` |
| `maskNum` | `maskNum` | `String` |
| `packageName` | `packageName` | `String` |
| `type` | `type` | `CardType` |
| `isPremium` | `isPremium` | `Boolean` |
| `clientName` | `clientName` | `String` |
| `issueState` | `issueState` | `String` |

### `CardTransferResponse`

`ru/gazprombank/mobile/bank/feature_products_api/card/data/model/CardTransferResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `hashNo` | `hashNo` | `String` |

### `CardType`

`ru/gazprombank/mobile/bank/feature_products_api/card/data/model/CardType.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `name` | `name` | `String` |

### `CashbackPrefCodesResponse`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus/data/model/cashback_pref_codes/CashbackPrefCodesResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `tariffs` | `tariffs` | `List<Tariff>` |

### `CategoryModel`

`ru/gazprombank/mobile/bank/featureslides/data/model/CategoryModel.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `imagePosition` | `imagePosition` | `ImagePositionType` |
| `bannerImageRes` | `bannerImageRes` | `Integer` |
| `bannerImage` | `bannerImage` | `String` |
| `colorDescription` | `colorDescription` | `String` |
| `title` | `title` | `String` |
| `bannerType` | `bannerType` | `BannerType` |
| `color` | `color` | `String` |
| `colorTitle` | `colorTitle` | `String` |
| `description` | `description` | `String` |

### `CategoryResponseShapeType`

`ru/gazprombank/mobile/bank/feature_storefront/product/data/model/CategoryResponseShapeType.java` - class

| Field | JSON | Type |
|---|---|---|
| `FILLED` | `FILLED` | `enum` |
| `BORDER` | `BORDER` | `enum` |

### `cAWpC4OiHnpPPkUhUSU3C0a2WVO`

`ru/gazprombank/android/mobilebank/cAWpC4OiHnpPPkUhUSU3C0a2WVO.java` - class

| Field | JSON | Type |
|---|---|---|
| `dfaId` | `dfaId` | `String` |
| `issuer` | `issuer` | `String` |
| `subtitle` | `subtitle` | `String` |
| `title` | `title` | `String` |
| `icon` | `icon` | `String` |
| `totalCost` | `totalCost` | `double` |
| `currency` | `currency` | `String` |

### `cba0`

`ru/gazprombank/android/mobilebank/cba0.java` - class

| Field | JSON | Type |
|---|---|---|
| `displayValue` | `displayValue` | `String` |
| `rateTotal` | `rateTotal` | `Double` |
| `minRest` | `minRest` | `Double` |
| `amountRange` | `amountRange` | `Double` |
| `rateBase` | `rateBase` | `Double` |
| `termSelectorKey` | `termSelectorKey` | `String` |
| `promoSubtitleAmount` | `promoSubtitleAmount` | `String` |
| `termDay` | `termDay` | `Integer` |
| `termMonth` | `termMonth` | `Integer` |

### `CbdcOper`

`ru/gazprombank/mobile/digital_ruble/core/data/model/DigitalRubleInfoResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `amount` | `amount` | `String` |
| `cdtDbtInd` | `cdtDbtInd` | `String` |
| `creDt` | `creDt` | `String` |
| `dateTime` | `dateTime` | `String` |
| `fiBIC` | `fiBIC` | `String` |
| `fiNm` | `fiNm` | `String` |
| `mrchntNm` | `mrchntNm` | `String` |
| `msgId` | `msgId` | `String` |
| `operId` | `operId` | `String` |
| `pcrError` | `pcrError` | `String` |
| `purp` | `purp` | `String` |
| `recievedAccount` | `recievedAccount` | `String` |
| `recievedId` | `recievedId` | `String` |
| `recievedPAM` | `recievedPAM` | `String` |
| `recievedWlltId` | `recievedWlltId` | `String` |
| `senderAccount` | `senderAccount` | `String` |
| `senderId` | `senderId` | `String` |
| `senderPAM` | `senderPAM` | `String` |
| `senderWlltId` | `senderWlltId` | `String` |
| `setId` | `setId` | `String` |
| `setNm` | `setNm` | `String` |
| `status` | `status` | `String` |
| `sttlmDtTm` | `sttlmDtTm` | `String` |
| `type` | `type` | `String` |
| `walletId` | `walletId` | `String` |

### `cc5`

`ru/gazprombank/android/mobilebank/cc5.java` - class

| Field | JSON | Type |
|---|---|---|
| `extId` | `extId` | `String` |
| `changeValue` | `changeValue` | `String` |
| `enabled` | `enabled` | `Boolean` |
| `percentRate` | `percentRate` | `String` |
| `icon` | `icon` | `String` |
| `number` | `maskNum` | `String` |
| `name` | `name` | `String` |
| `tariff` | `specialTariff` | `gc5` |
| `isHidden` | `isHidden` | `Boolean` |
| `type` | `type` | `String` |
| `stateCode` | `stateCode` | `String` |
| `isOverdraft` | `isOverdraft` | `Boolean` |
| `description` | `description` | `String` |
| `balance` | `balance` | `hg00` |

### `ccCp9HU6MJGmottJpWqO93L`

`ru/gazprombank/android/mobilebank/ccCp9HU6MJGmottJpWqO93L.java` - class

| Field | JSON | Type |
|---|---|---|
| `numCode` | `numCode` | `String` |
| `charCode` | `charCode` | `String` |

### `cce0`

`ru/gazprombank/android/mobilebank/cce0.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `logModuleProductCode` | `logModuleProductCode` | `String` |
| `mobileRegion` | `mobileRegion` | `String` |
| `price` | `price` | `gei0` |
| `sms` | `sms` | `gei0` |
| `name` | `name` | `String` |
| `unlimited` | `unlimited` | `List<String>` |
| `minutes` | `minutes` | `gei0` |
| `internet` | `internet` | `gei0` |

### `CCWNguLDgZQW`

`ru/gazprombank/android/mobilebank/CCWNguLDgZQW.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `displayName` | `displayName` | `String` |

### `cd70`

`ru/gazprombank/android/mobilebank/cd70.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `kindCode` | `kindCode` | `String` |
| `kindName` | `kindName` | `String` |
| `typeCode` | `typeCode` | `String` |
| `icon` | `icon` | `String` |
| `name` | `name` | `String` |
| `categoryName` | `categoryName` | `String` |
| `categoryCode` | `categoryCode` | `String` |
| `providerName` | `providerName` | `String` |
| `providerInn` | `providerInn` | `String` |

### `CdbcFiInfo`

`ru/gazprombank/mobile/digital_ruble/core/data/model/DigitalRubleInfoResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `actualTimestamp` | `actualTimestamp` | `String` |
| `cbdcFiId` | `cbdcFiId` | `String` |
| `cbdcFiWalletId` | `cbdcFiWalletId` | `String` |

### `Certificate`

`ru/bgs/pcm/http/Trusted.java` - class

| Field | JSON | Type |
|---|---|---|
| `certificate` | `certificate` | `X509Certificate` |

### `CertificateChainCleaner`

`okhttp3/internal/tls/CertificateChainCleaner.java` - class

| Field | JSON | Type |
|---|---|---|

### `CertificateDates`

`ru/gazprombank/mobile/digital_ruble/core/data/model/DigitalRubleInfoResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `actualTimestamp` | `actualTimestamp` | `String` |
| `endDate` | `endDate` | `String` |
| `serialId` | `serialId` | `String` |
| `startDate` | `startDate` | `String` |
| `type` | `type` | `String` |

### `CertificatePinner`

`okhttp3/CertificatePinner.java` - class

| Field | JSON | Type |
|---|---|---|
| `certificateChainCleaner` | `certificateChainCleaner` | `CertificateChainCleaner` |
| `pins` | `pins` | `Set<Pin>` |

### `cfemLySxYLld4pb`

`ru/gazprombank/android/mobilebank/cfemLySxYLld4pb.java` - class

| Field | JSON | Type |
|---|---|---|
| `text` | `text` | `String` |
| `icon` | `icon` | `String` |

### `cfq`

`ru/gazprombank/android/mobilebank/cfq.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `featureCode` | `String` |
| `isEnabled` | `isEnabled` | `boolean` |
| `description` | `description` | `String` |
| `options` | `options` | `List<dfq>` |

### `CgWzQMY5Gxit0hb5V8wpxB`

`ru/gazprombank/android/mobilebank/CgWzQMY5Gxit0hb5V8wpxB.java` - class

| Field | JSON | Type |
|---|---|---|
| `systemInfo` | `systemInfo` | `ntd0` |
| `requisites` | `requisites` | `ScreenModel` |
| `components` | `components` | `List<String>` |
| `contractCloseDatePlan` | `contractCloseDatePlan` | `String` |
| `isSafe` | `isSafe` | `Boolean` |
| `detailsWarnings` | `detailsWarnings` | `List<ii10>` |
| `type` | `type` | `String` |
| `isReservedEscrow` | `isReservedEscrow` | `Boolean` |
| `isFavorite` | `isFavourite` | `Boolean` |
| `balance` | `balance` | `emp` |
| `contractStartDate` | `contractStartDate` | `String` |
| `accountNumber` | `accountNumber` | `String` |
| `urlFileNotification` | `urlFileNotification` | `String` |
| `percentRate` | `percentRate` | `Float` |
| `extId` | `extId` | `String` |
| `actions` | `actions` | `List<of00>` |
| `name` | `name` | `w610` |
| `warnings` | `warnings` | `List<ii10>` |
| `externalBanners` | `externalBanners` | `List<v94>` |
| `percentPayInfo` | `percentPayInfo` | `String` |
| `productFileUrl` | `productFileUrl` | `String` |
| `detail` | `detail` | `KhHIHEwpfxL` |
| `contractNumber` | `contractNumber` | `String` |
| `productCode` | `productCode` | `String` |
| `contractStartDateMs` | `contractStartDateMs` | `Long` |
| `isHidden` | `isHidden` | `Boolean` |

### `Charge`

`ru/gazprombank/mobile/bank/feature_payment_uin_api/domain/model/Charge.java` - class

| Field | JSON | Type |
|---|---|---|
| `accrualDate` | `accrualDate` | `String` |
| `accrualRelevanceDate` | `accrualRelevanceDate` | `String` |
| `altPayerIdentifier` | `altPayerIdentifier` | `String` |
| `amountDiscount` | `amountDiscount` | `Amount` |
| `amountPartialPay` | `amountPartialPay` | `Amount` |
| `amountToPay` | `amountToPay` | `Amount` |
| `applicationId` | `applicationId` | `String` |
| `chargeCategory` | `chargeCategory` | `String` |
| `discount` | `discount` | `Discount` |
| `fssp` | `fssp` | `FsspInfo` |
| `kbk` | `kbk` | `String` |
| `name` | `name` | `String` |
| `offense` | `offense` | `Offense` |
| `okato` | `okato` | `String` |
| `partialPayIsPossible` | `partialPayIsPossible` | `Boolean` |
| `passNumber` | `passNumber` | `String` |
| `payerName` | `payerName` | `String` |
| `provider` | `provider` | `Provider` |
| `sbpPayIsPossible` | `sbpPayIsPossible` | `Boolean` |
| `totalAmount` | `totalAmount` | `Amount` |
| `treasureBranch` | `treasureBranch` | `String` |
| `uin` | `uin` | `String` |
| `vehicleNo` | `vehicleNo` | `String` |

### `CheckNative`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/CheckNative.java` - class

| Field | JSON | Type |
|---|---|---|
| `agreementSbp` | `agreement.sbp` | `AgreementSbp` |
| `agreementUrl` | `agreement.url` | `Value` |
| `amount` | `payment.amount` | `ValueString` |
| `autoTransferBanner` | `autotransfer.account2card` | `AutoTransferBanner` |
| `bannerNbo` | `payment.client.nbo.request` | `NboRequest` |
| `cbdcMessage` | `cbdcMessage` | `Value` |
| `commission` | `payment.commission` | `ValueString` |
| `commissionInfo` | `commissionInfo` | `CommissionInfoData` |
| `conversionRate` | `conversionRate` | `ValueString` |
| `dwUserFinId` | `fiId` | `Value` |
| `dwUserId` | `participantId` | `Value` |
| `dwUserWalletId` | `participantWalletId` | `Value` |
| `errorCode` | `errorCode` | `Value` |
| `errorMessage` | `errorMessage` | `ValueString` |
| `errorValue` | `errorValue` | `ValueString` |
| `headerPayment` | `headerPayment` | `Value` |
| `kboRules` | `kboRules` | `ValueAndLabel` |
| `merchantName` | `payment.recipient.tcp.name` | `Value` |
| `nboRequestData` | `payment.sbp.conf.banner` | `NboRequestData` |
| `notePayment` | `notePayment` | `Value` |
| `orgName` | `orgName` | `Value` |
| `payerAmount` | `payer.amount` | `ValueString` |
| `payerBankName` | `payerBankName` | `ValueString` |
| `payerName` | `payerName` | `ValueString` |
| `payerProductList` | `payment.payerProduct.extId` | `ExtId` |
| `paymentExecutionPeriod` | `paymentExecutionPeriod` | `Value` |
| `paymentMinMaxAmount` | `paymentMinMaxAmount` | `Value` |
| `pdfViewer` | `##pdfViewer.1` | `PdfViewer` |
| `pdfViewer1` | `pdfViewer.1` | `PdfViewer` |
| `processId` | `processId` | `ValueString` |
| `readyToPay` | `readyToPay` | `Boolean` |
| `recipientAmount` | `recipient.amount` | `ValueString` |
| `recipientBankAmount` | `payment.recipient.bank.amount` | `Value` |
| `recipientBankList` | `payment.recipient.bank.name` | `DictionaryEntries` |
| `recipientFullName` | `recipientFullName` | `ValueString` |
| `recipientName` | `payment.recipient.maskName` | `ValueString` |
| `recipientPhone` | `payment.recipient.phone` | `ValueString` |
| `recipientProduct` | `payment.recipientProduct.extId` | `ProductData` |
| `sbpDepositBannerNbo` | `payment.sbp.deposit.nbo.request` | `NboRequest` |
| `sbpFreeAvailable` | `sbpFreeAvailable` | `SbpFreeAvailable` |
| `sbpRestrictionInfo` | `payment.sbp.restriction.info` | `Value` |
| `sbpSavingBannerNbo` | `payment.sbp.saving.account.nbo.request` | `NboRequest` |
| `staticAmount` | `static.amount` | `Value` |
| `staticText` | `static.text` | `Value` |
| `total` | `payment.total` | `ValueString` |
| `transferBanner` | `transferBanner` | `TransferBanner` |
| `transferRules` | `transferRules` | `TransferRulesData` |

### `CheckRequestData`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/request/CheckRequestData.java` - class

| Field | JSON | Type |
|---|---|---|
| `clientContext` | `clientContext` | `ClientContext` |
| `command` | `command` | `Command` |
| `orderId` | `orderId` | `String` |
| `screenId` | `screenId` | `String` |
| `screenStage` | `screenStage` | `String` |
| `values` | `values` | `List<Value>` |

### `CheckResponseData`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/CheckResponseData.java` - class

| Field | JSON | Type |
|---|---|---|
| `native` | `native` | `CheckNative` |
| `scenarioId` | `scenarioId` | `String` |
| `screen` | `screen` | `ScreenModel` |

### `chr`

`ru/gazprombank/android/mobilebank/chr.java` - class

| Field | JSON | Type |
|---|---|---|
| `operationId` | `operationId` | `String` |

### `CipherSuite`

`okhttp3/CipherSuite.java` - class

| Field | JSON | Type |
|---|---|---|
| `javaName` | `javaName` | `String` |

### `ckf0`

`ru/gazprombank/android/mobilebank/ckf0.java` - class

| Field | JSON | Type |
|---|---|---|
| `tradingPlatformName` | `tradingPlatformName` | `String` |
| `paperBalances` | `paperBalances` | `List<f0u>` |
| `tradingPlatformCode` | `tradingPlatformCode` | `String` |
| `tradingPlatformDescription` | `tradingPlatformDescription` | `String` |
| `cashBalances` | `cashBalances` | `List<hcKAeKicnQb9DJrhzEKTwX6E>` |

### `Class`

`com/google/android/gms/common/internal/safeparcel/SafeParcelable.java` - interface

| Field | JSON | Type |
|---|---|---|

### `Client`

`ru/gazprombank/mobile/digital_ruble/core/data/model/Client.java` - class

| Field | JSON | Type |
|---|---|---|
| `birthDate` | `birthDate` | `String` |
| `firstName` | `firstName` | `String` |
| `inn` | `inn` | `String` |
| `lastName` | `lastName` | `String` |
| `middleName` | `middleName` | `String` |
| `snils` | `snils` | `String` |

### `ClientContext`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/request/ClientContext.java` - class

| Field | JSON | Type |
|---|---|---|
| `clientDateTime` | `clientDateTime` | `String` |
| `params` | `params` | `List<ClientContextParams>` |
| `version` | `version` | `String` |
| `way` | `way` | `String` |

### `ClientContextParams`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/request/ClientContextParams.java` - class

| Field | JSON | Type |
|---|---|---|
| `key` | `key` | `String` |
| `value` | `value` | `String` |

### `ClientPrivilegesScreenResponse`

`ru/gazprombank/mobile/bank/feature_private_service_package/data/model/ClientPrivilegesScreenResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `screenType` | `screenType` | `ScreenTypeResponse` |
| `informerLower` | `informerLower` | `InformerResponse` |
| `groups` | `groups` | `List<GroupResponse>` |
| `informerUpper` | `informerUpper` | `InformerResponse` |
| `cover` | `cover` | `Ld6KYF0k5jqnGYPJjPCwOvg4` |
| `screenId` | `screenId` | `String` |
| `metrics` | `metrics` | `Metrics` |
| `bottomSheetTitle` | `bottomSheetTitle` | `String` |
| `bottomSheetSubtitle` | `bottomSheetSubtitle` | `String` |

### `ClientProfitResponse`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus/data/model/client_profit/ClientProfitResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `tag` | `tag` | `Tag` |
| `sections` | `sections` | `List<Section>` |
| `widgetIcons` | `widgetIcons` | `List<Zrfra1t6iUDdZ6tWkaNI>` |
| `tariff` | `tariff` | `sJZAY15P3ZpovH6yaM` |
| `topSection` | `topSection` | `TopSection` |
| `charts` | `charts` | `List<Hxp7cgpylxLOkTXDOpqpVUo71>` |
| `consents` | `consents` | `List<Consent>` |

### `CloseGuard`

`net/zetetic/database/sqlcipher/CloseGuard.java` - class

| Field | JSON | Type |
|---|---|---|
| `KIELmLjdw4IC9` | `KIELmLjdw4IC9` | `Throwable` |

### `clw`

`ru/gazprombank/android/mobilebank/clw.java` - class

| Field | JSON | Type |
|---|---|---|
| `actualTimestamp` | `actualTimestamp` | `String` |
| `reports` | `reports` | `List<elw>` |

### `cNVtlj1Gmp5ejcZZmAYoH9BXW`

`ru/gazprombank/android/mobilebank/cNVtlj1Gmp5ejcZZmAYoH9BXW.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `name` | `name` | `String` |
| `fullAddress` | `fullAddress` | `String` |
| `shortAddress` | `shortAddress` | `String` |

### `ComebackRequestData`

`ru/gazprombank/mobile/bank/digital_ruble/feature_accept_docs/data/ComebackRequestData.java` - class

| Field | JSON | Type |
|---|---|---|
| `command` | `command` | `Command` |
| `orderId` | `orderId` | `String` |
| `screenId` | `screenId` | `String` |
| `screenStage` | `screenStage` | `String` |

### `ComebackResponseData`

`ru/gazprombank/mobile/bank/digital_ruble/feature_accept_docs/data/ComebackResponseData.java` - class

| Field | JSON | Type |
|---|---|---|
| `native` | `native` | `Native` |
| `scenarioId` | `scenarioId` | `String` |

### `Command`

`ru/gazprombank/mobile/bank/core_network/model/Command.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `logInfo` | `logInfo` | `String` |
| `specific` | `specific` | `Specific` |
| `type` | `type` | `String` |

### `CommissionInfoData`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/CommissionInfoData.java` - class

| Field | JSON | Type |
|---|---|---|
| `commissionInfoHeader` | `commissionInfoHeader` | `CommissionInfoItem` |
| `commissionInfoItems` | `commissionInfoItems` | `List<CommissionInfoHeaderEntry>` |

### `CommissionInfoFooterEntry`

`ru/gazprombank/mobile/bank/core_network/model/CommissionInfoFooterEntry.java` - class

| Field | JSON | Type |
|---|---|---|
| `descriptionLink` | `descriptionLink` | `CommissionInfoFooterItem` |

### `CommissionInfoFooterItem`

`ru/gazprombank/mobile/bank/core_network/model/CommissionInfoFooterItem.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `descriptionLink` | `descriptionLink` | `String` |
| `link` | `link` | `String` |

### `CommissionInfoHeaderEntry`

`ru/gazprombank/mobile/bank/core_network/model/CommissionInfoHeaderEntry.java` - class

| Field | JSON | Type |
|---|---|---|
| `footer` | `footer` | `List<CommissionInfoFooterEntry>` |
| `header` | `header` | `List<CommissionInfoItem>` |
| `items` | `items` | `List<CommissionInfoItem>` |

### `CommissionInfoItem`

`ru/gazprombank/mobile/bank/core_network/model/CommissionInfoItem.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `markdowns` | `markdowns` | `List<Markdown>` |
| `subtitles` | `subtitles` | `List<CommissionInfoItem>` |
| `title` | `title` | `String` |

### `CommonPromoBlockResponse`

`ru/gazprombank/mobile/bank/insuranceserviceproductsapi/data/CommonPromoBlockResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `items` | `items` | `List<PromoBlockResponse>` |

### `Condition`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus/data/model/landing_page/LandingConditionsResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `name` | `name` | `String` |
| `valueCrossOutColor` | `valueCrossOutColor` | `String` |
| `valueCrossOut` | `valueCrossOut` | `String` |
| `valueColor` | `valueColor` | `String` |
| `value` | `value` | `String` |
| `nameColor` | `nameColor` | `String` |
| `position` | `position` | `int` |
| `icon` | `icon` | `String` |
| `description` | `description` | `String` |
| `descriptionColor` | `descriptionColor` | `String` |

### `Config`

`ru/bgs/pcm/model/Config.java` - class

| Field | JSON | Type |
|---|---|---|
| `baseUrl` | `baseUrl` | `String` |
| `networkTimeouts` | `networkTimeouts` | `NetworkTimeouts` |
| `pushProviders` | `pushProviders` | `List<PushProvider>` |
| `serverChannelId` | `serverChannelId` | `String` |
| `sslConfig` | `sslConfig` | `SslConfig` |

### `ConfirmationSetupBanner`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/ConfirmationSetupBanner.java` - class

| Field | JSON | Type |
|---|---|---|
| `icon` | `icon` | `String` |
| `subtitle` | `subtitle` | `String` |
| `title` | `title` | `String` |

### `ConnectionPool`

`okhttp3/ConnectionPool.java` - class

| Field | JSON | Type |
|---|---|---|
| `delegate` | `delegate` | `RealConnectionPool` |

### `ConnectionSpec`

`okhttp3/ConnectionSpec.java` - class

| Field | JSON | Type |
|---|---|---|
| `cipherSuitesAsString` | `cipherSuitesAsString` | `String[]` |
| `isTls` | `isTls` | `boolean` |
| `supportsTlsExtensions` | `supportsTlsExtensions` | `boolean` |
| `tlsVersionsAsString` | `tlsVersionsAsString` | `String[]` |

### `ConnectionType`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus_base/data/model/TariffInfoResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `AUTO` | `AUTO` | `enum` |
| `MANUAL` | `manual` | `enum` |

### `ConnectionWaiter`

`net/zetetic/database/sqlcipher/SQLiteConnectionPool.java` - class

| Field | JSON | Type |
|---|---|---|
| `KIELmLjdw4IC9` | `KIELmLjdw4IC9` | `ConnectionWaiter` |
| `MBpqWUR4XW219NL` | `MBpqWUR4XW219NL` | `SQLiteConnection` |
| `P28Ui5MTHrXDunsxSNDaQxLK24` | `P28Ui5MTHrXDunsxSNDaQxLK24` | `int` |
| `Q7v3h2ThOB67pGmE` | `Q7v3h2ThOB67pGmE` | `String` |
| `SrMsnOxHca8p4` | `SrMsnOxHca8p4` | `boolean` |
| `WEertYapMPULr22HJleUSwV2hI` | `WEertYapMPULr22HJleUSwV2hI` | `Thread` |
| `maEDHX7enCAth8SVpY7H8uG2` | `maEDHX7enCAth8SVpY7H8uG2` | `RuntimeException` |
| `vZYZGGm4AI` | `vZYZGGm4AI` | `int` |
| `vtAOKw6oZCCLCnpCXjK` | `vtAOKw6oZCCLCnpCXjK` | `long` |
| `y1MILgyczU8Mgnj8Qa62hCIyx` | `y1MILgyczU8Mgnj8Qa62hCIyx` | `int` |

### `Consent`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus/data/model/client_profit/ClientProfitResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `link` | `link` | `String` |
| `status` | `status` | `Status` |
| `isRequired` | `isRequired` | `boolean` |

### `ConsentResponse`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus/data/model/conditions/ConsentResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `belong` | `belong` | `List<CrUrKONv14urtbMVhC>` |
| `selectionType` | `selectionType` | `SelectionType` |
| `isRequired` | `isRequired` | `boolean` |
| `status` | `status` | `String` |
| `text` | `text` | `String` |
| `linkText` | `linkText` | `String` |
| `link` | `link` | `String` |

### `ConstructorConstructor`

`com/google/gson/internal/ConstructorConstructor.java` - class

| Field | JSON | Type |
|---|---|---|
| `instanceCreators` | `instanceCreators` | `Map<Type, InstanceCreator<?>>` |
| `reflectionFilters` | `reflectionFilters` | `List<ReflectionAccessFilter>` |
| `useJdkUnsafe` | `useJdkUnsafe` | `boolean` |

### `ContentDto`

`ru/gazprombank/mobile/bank/chat/internal/data/model/ContentDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `quotes` | `quotes` | `List<QuoteDto>` |
| `type` | `type` | `String` |
| `content` | `content` | `InnerContentDto` |
| `receivedDate` | `receivedDate` | `String` |
| `isPersonalOffer` | `isPersonalOffer` | `Boolean` |
| `formattedText` | `formattedText` | `String` |
| `readInMessageIds` | `readInMessageIds` | `String` |
| `text` | `text` | `String` |
| `operator` | `operator` | `OperatorDto` |
| `massPushMessage` | `massPushMessage` | `Boolean` |
| `threadId` | `threadId` | `Integer` |
| `read` | `read` | `Boolean` |
| `display` | `display` | `Boolean` |
| `authorized` | `authorized` | `Boolean` |
| `quickReplies` | `quickReplies` | `List<QuickReplyDto>` |
| `attachments` | `attachments` | `List<AttachmentDto>` |
| `isPreRegister` | `isPreRegister` | `Boolean` |
| `uuid` | `uuid` | `String` |

### `Context`

`coil/content/Context.java` - class

| Field | JSON | Type |
|---|---|---|

### `ContinuationSource`

`okhttp3/internal/http2/Http2Reader.java` - class

| Field | JSON | Type |
|---|---|---|
| `flags` | `flags` | `int` |
| `left` | `left` | `int` |
| `length` | `length` | `int` |
| `padding` | `padding` | `int` |
| `source` | `source` | `BufferedSource` |
| `streamId` | `streamId` | `int` |

### `CookieJar`

`okhttp3/CookieJar.java` - interface

| Field | JSON | Type |
|---|---|---|

### `Coordinates`

`ru/gazprombank/mobile/bank/feature_payment_uin_api/domain/model/Coordinates.java` - class

| Field | JSON | Type |
|---|---|---|
| `latitude` | `latitude` | `String` |
| `longitude` | `longitude` | `String` |

### `CPTr0dcatubUK5M4mfxJlw0jvbiz`

`ru/gazprombank/android/mobilebank/CPTr0dcatubUK5M4mfxJlw0jvbiz.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `number` | `number` | `String` |
| `creationDate` | `creationDate` | `String` |

### `CqaF3xQANoHwfNMkIOUOmsDmF0b`

`ru/gazprombank/android/mobilebank/CqaF3xQANoHwfNMkIOUOmsDmF0b.java` - class

| Field | JSON | Type |
|---|---|---|
| `draft` | `draft` | `zr` |

### `cr`

`ru/gazprombank/android/mobilebank/cr.java` - class

| Field | JSON | Type |
|---|---|---|
| `accessKey` | `accessKey` | `String` |

### `CreditCardInsuranceContactTypeDto`

`ru/gazprombank/mobile/bank/feature_credit_card_insurance/data/model/CreditCardInsuranceContactTypeDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `BANK_PHONE` | `BANK_PHONE` | `enum` |
| `INSURANCE_PHONE` | `INSURANCE_PHONE` | `enum` |

### `CreditCardInsuranceStatusDto`

`ru/gazprombank/mobile/bank/feature_credit_card_insurance/data/model/CreditCardInsuranceStatusDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `ACTIVE` | `ACTIVE` | `enum` |
| `PENDING_PAYMENT` | `PENDING_PAYMENT` | `enum` |
| `DISABLED` | `DISABLED` | `enum` |

### `CreditRatingPromoLinkActionType`

`ru/gazprombank/mobile/bank/featurecreditrating/data/api/model/response/CreditRatingPromoLinkActionType.java` - class

| Field | JSON | Type |
|---|---|---|
| `PHONE` | `PHONE` | `enum` |
| `URL` | `URL` | `enum` |

### `CrmActionResponse`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus/data/model/landing_page/CrmActionResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `buttonType` | `buttonType` | `ButtonType` |
| `iconPosition` | `iconPosition` | `IconPosition` |
| `icon` | `icon` | `String` |
| `backgroundColor` | `backgroundColor` | `String` |
| `titleColor` | `titleColor` | `String` |
| `color` | `color` | `ButtonColor` |
| `action` | `action` | `String` |
| `isVisible` | `isVisible` | `Boolean` |
| `position` | `position` | `Integer` |
| `actionType` | `actionType` | `ActionType` |
| `title` | `title` | `String` |

### `CrmLandingPagesResponse`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus/data/model/landing_page/CrmLandingPagesResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `customPage` | `customPage` | `List<LandingCustomPageResponse>` |

### `CrmStepResponse`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus/data/model/landing_page/CrmStepResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `titleColor` | `titleColor` | `String` |
| `steps` | `steps` | `List<Step>` |

### `crp`

`ru/gazprombank/android/mobilebank/crp.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `bannerUrl` | `bannerUrl` | `String` |
| `clientAcception` | `clientAcception` | `String` |
| `iconUrl` | `icon` | `String` |
| `cardLandingUrl` | `urlNativeCard` | `String` |
| `landingUrl` | `url` | `String` |
| `title` | `title` | `String` |
| `promotionTerms` | `promotionTerms` | `String` |
| `subTitle` | `subTitle` | `String` |
| `promotionPeriod` | `promotionPeriod` | `String` |
| `cashbackTerm` | `cashbackTerm` | `String` |
| `description` | `description` | `String` |
| `richDescription` | `richDescription` | `String` |

### `CrUrKONv14urtbMVhC`

`ru/gazprombank/android/mobilebank/uYKhvTHOpfpPUsfcwur30dWzYh.java` - class

| Field | JSON | Type |
|---|---|---|
| `name` | `name` | `String` |
| `text` | `text` | `String` |

### `CSnYWHZGhYEzPg7VcuLHtuIyR`

`ru/gazprombank/android/mobilebank/CSnYWHZGhYEzPg7VcuLHtuIyR.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `name` | `name` | `String` |

### `ctp`

`ru/gazprombank/android/mobilebank/ctp.java` - class

| Field | JSON | Type |
|---|---|---|
| `deviceModel` | `device` | `yoVvK0y7kBzJySd7QgMQML2hqbP` |

### `cuc0`

`ru/gazprombank/android/mobilebank/cuc0.java` - class

| Field | JSON | Type |
|---|---|---|
| `items` | `items` | `List<ltg>` |
| `countProductPartner` | `countProductPartner` | `Integer` |

### `cum`

`ru/gazprombank/android/mobilebank/cum.java` - class

| Field | JSON | Type |
|---|---|---|
| `address` | `fullAddress` | `String` |

### `CurrencyInfoResponse`

`ru/gazprombank/mobile/bank/feature_currency_issue/data/model/CurrencyInfoResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `charCode` | `charCode` | `String` |
| `currencyLimit` | `currencyLimit` | `String` |
| `denominations` | `denominations` | `List<DenominationResponse>` |
| `currencyOptions` | `currencyOptions` | `CurrencyOptionsResponse` |

### `CurrencyOptionsResponse`

`ru/gazprombank/mobile/bank/feature_currency_issue/data/model/CurrencyOptionsResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `String` |
| `text` | `text` | `String` |
| `displayValue` | `displayValue` | `String` |

### `CurrencyRateMarkTypeData`

`ru/gazprombank/mobile/bank/featurecurrency/data/model/marker/CurrencyRateMarkTypeData.java` - class

| Field | JSON | Type |
|---|---|---|
| `CASH` | `CASH` | `enum` |
| `CASHLESS` | `CASHLESS` | `enum` |

### `CursorFactory`

`net/zetetic/database/sqlcipher/SQLiteDatabase.java` - interface

| Field | JSON | Type |
|---|---|---|

### `CustomFunction`

`net/zetetic/database/sqlcipher/SQLiteDatabase.java` - interface

| Field | JSON | Type |
|---|---|---|

### `cuz`

`ru/gazprombank/android/mobilebank/cuz.java` - class

| Field | JSON | Type |
|---|---|---|
| `contextId` | `contextId` | `String` |

### `cvg0`

`ru/gazprombank/android/mobilebank/cvg0.java` - class

| Field | JSON | Type |
|---|---|---|
| `method` | `method` | `String` |
| `payload` | `payload` | `String` |

### `cvKbP33zKVY2IivY8t9Pg`

`ru/gazprombank/android/mobilebank/cvKbP33zKVY2IivY8t9Pg.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `duration` | `duration` | `Integer` |
| `rate` | `rate` | `Float` |
| `programCode` | `programCode` | `String` |
| `branchCode` | `branchCode` | `String` |
| `name` | `name` | `String` |
| `state` | `state` | `MhRitvTIbc7MwURtcOKOkzL9MifDM` |
| `creditAmount` | `creditAmount` | `zmkTOpLAyUM` |

### `cw6`

`ru/gazprombank/android/mobilebank/cw6.java` - class

| Field | JSON | Type |
|---|---|---|
| `wills` | `wills` | `List<CrUrKONv14urtbMVhC>` |

### `cwf`

`ru/gazprombank/android/mobilebank/cwf.java` - class

| Field | JSON | Type |
|---|---|---|
| `screenName` | `screenName` | `String` |
| `steps` | `steps` | `List<i3c0>` |

### `cxt`

`ru/gazprombank/android/mobilebank/cxt.java` - class

| Field | JSON | Type |
|---|---|---|
| `isLastPage` | `isLastPage` | `boolean` |

### `cy00`

`ru/gazprombank/android/mobilebank/cy00.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `necessityType` | `necessityType` | `String` |
| `code` | `code` | `String` |
| `name` | `name` | `String` |

### `cy6`

`ru/gazprombank/android/mobilebank/cy6.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `String` |
| `imageUrl` | `image` | `String` |
| `displayName` | `displayName` | `String` |
| `description` | `description` | `String` |
| `icon` | `icon` | `String` |

### `cyc0`

`ru/gazprombank/android/mobilebank/cyc0.java` - class

| Field | JSON | Type |
|---|---|---|
| `value` | `value` | `String` |
| `unrestrictedValue` | `unrestricted_value` | `String` |
| `data` | `data` | `gyc0` |

### `cyv`

`ru/gazprombank/android/mobilebank/cyv.java` - class

| Field | JSON | Type |
|---|---|---|
| `sectionName` | `sectionName` | `String` |
| `code` | `code` | `String` |
| `accessibilityText` | `accessibilityText` | `String` |
| `title` | `title` | `String` |
| `subtitle` | `subtitle` | `String` |
| `image` | `image` | `String` |

### `cz6`

`ru/gazprombank/android/mobilebank/cz6.java` - class

| Field | JSON | Type |
|---|---|---|
| `investmentAccounts` | `investmentAccounts` | `List<j9g>` |

### `czi0`

`ru/gazprombank/android/mobilebank/czi0.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `isBestOffer` | `isBestOffer` | `Boolean` |
| `realEstate` | `realEstate` | `String` |
| `name` | `name` | `String` |
| `amount` | `amount` | `String` |
| `prompt` | `prompt` | `String` |

### `czq`

`ru/gazprombank/android/mobilebank/czq.java` - class

| Field | JSON | Type |
|---|---|---|
| `scenarioId` | `scenarioId` | `String` |
| `scenarioName` | `scenarioName` | `String` |
| `native` | `native` | `wqn` |
| `screen` | `screen` | `ScreenModel` |

### `CZzhUHruwwkT`

`ru/gazprombank/android/mobilebank/CZzhUHruwwkT.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `subtitle` | `subtitle` | `String` |

### `d07`

`ru/gazprombank/android/mobilebank/d07.java` - class

| Field | JSON | Type |
|---|---|---|
| `account` | `account` | `List<rbg>` |

### `d0ZZZO71asyaGeGHQJ4MNkHoUhe`

`ru/gazprombank/android/mobilebank/d0ZZZO71asyaGeGHQJ4MNkHoUhe.java` - class

| Field | JSON | Type |
|---|---|---|
| `platform` | `platform` | `List<yTfxVbp09RaGVqx4OKmg3K>` |

### `d1`

`ru/gazprombank/android/mobilebank/d1.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `subtitle` | `subtitle` | `String` |
| `items` | `items` | `List<u0>` |

### `d17`

`ru/gazprombank/android/mobilebank/d17.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `subtitle` | `subtitle` | `String` |

### `D1p4goqgX81iPqELdyv0`

`ru/gazprombank/android/mobilebank/D1p4goqgX81iPqELdyv0.java` - class

| Field | JSON | Type |
|---|---|---|
| `messages` | `messages` | `List<String>` |
| `url` | `url` | `String` |

### `d23`

`ru/gazprombank/android/mobilebank/d23.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `value` | `value` | `String` |
| `info` | `info` | `List<String>` |

### `d310`

`ru/gazprombank/android/mobilebank/d310.java` - class

| Field | JSON | Type |
|---|---|---|
| `scenarioId` | `scenarioId` | `String` |
| `params` | `params` | `List<c310>` |
| `actionText` | `actionText` | `String` |

### `d3g`

`ru/gazprombank/android/mobilebank/d3g.java` - class

| Field | JSON | Type |
|---|---|---|
| `uuid` | `uuid` | `String` |
| `introBanner` | `introBanner` | `c3g` |
| `action` | `action` | `Action` |
| `location` | `location` | `String` |
| `title` | `title` | `String` |
| `titleStyle` | `titleStyle` | `String` |
| `backgroundStyle` | `backgroundStyle` | `String` |

### `d430`

`ru/gazprombank/android/mobilebank/d430.java` - class

| Field | JSON | Type |
|---|---|---|
| `devices` | `devices` | `List<Dokc679fIYWwRFQUkSjx4OEw8>` |

### `d4i0`

`ru/gazprombank/android/mobilebank/d4i0.java` - class

| Field | JSON | Type |
|---|---|---|
| `ip` | `ip` | `String` |

### `d55`

`ru/gazprombank/android/mobilebank/d55.java` - class

| Field | JSON | Type |
|---|---|---|
| `payments` | `payments` | `List<String>` |
| `transfers` | `transfers` | `List<String>` |

### `D6hsLA6V8T8sAKCS07u2e`

`ru/gazprombank/android/mobilebank/D6hsLA6V8T8sAKCS07u2e.java` - class

| Field | JSON | Type |
|---|---|---|
| `subtitle` | `subtitle` | `tTzQSLHAywZ0JA6qBblVB` |
| `describe` | `describe` | `List<BIXoybQsSpU7lPLkjohwVnF1G>` |

### `d7g`

`ru/gazprombank/android/mobilebank/d7g.java` - class

| Field | JSON | Type |
|---|---|---|
| `sizes` | `sizes` | `List<CrUrKONv14urtbMVhC>` |

### `D7SXkoSKETu3IzOPopku4JYRaB`

`ru/gazprombank/android/mobilebank/D7SXkoSKETu3IzOPopku4JYRaB.java` - class

| Field | JSON | Type |
|---|---|---|
| `creditProfileParameters` | `creditProfileParameters` | `GgiW9wPDVGWA0D` |
| `participant` | `participant` | `gknqOyG8c27GGRee` |

### `d810`

`ru/gazprombank/android/mobilebank/d810.java` - class

| Field | JSON | Type |
|---|---|---|
| `jsonOutputFormat` | `jsonOutputFormat` | `String` |

### `d94`

`ru/gazprombank/android/mobilebank/d94.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `String` |
| `parameters` | `parameters` | `List<gbu>` |

### `d9a0`

`ru/gazprombank/android/mobilebank/d9a0.java` - class

| Field | JSON | Type |
|---|---|---|
| `position` | `position` | `Integer` |
| `title` | `title` | `String` |
| `subtitle` | `subtitle` | `String` |
| `dependencies` | `dependencies` | `List<e9a0>` |

### `da90`

`ru/gazprombank/android/mobilebank/da90.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `icon` | `icon` | `String` |
| `title` | `title` | `String` |
| `services` | `services` | `List<va90>` |

### `daa0`

`ru/gazprombank/android/mobilebank/daa0.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `command` | `command` | `eaa0` |
| `isPageBottom` | `isPageBottom` | `Boolean` |

### `daq`

`ru/gazprombank/android/mobilebank/daq.java` - class

| Field | JSON | Type |
|---|---|---|
| `offices` | `offices` | `List<y7q>` |

### `Data`

`ru/gazprombank/mobile/bank/core_network/model/Data.java` - class

| Field | JSON | Type |
|---|---|---|
| `outputs` | `outputs` | `List<Output>` |
| `properties` | `properties` | `Properties` |
| `stage` | `stage` | `String` |
| `tokenId` | `tokenId` | `String` |

### `DatabaseErrorHandler`

`net/zetetic/database/DatabaseErrorHandler.java` - interface

| Field | JSON | Type |
|---|---|---|

### `dba0`

`ru/gazprombank/android/mobilebank/dba0.java` - class

| Field | JSON | Type |
|---|---|---|
| `position` | `position` | `Integer` |
| `bullet` | `bullet` | `Boolean` |
| `text` | `text` | `String` |
| `mode` | `mode` | `String` |
| `textAlign` | `textAlign` | `String` |

### `dbe0`

`ru/gazprombank/android/mobilebank/dbe0.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `iconUrl` | `iconUrl` | `String` |
| `subtitle` | `subtitle` | `String` |
| `description` | `description` | `String` |
| `icon` | `icon` | `String` |

### `dbK86jBDbzcUwFSMC`

`ru/gazprombank/android/mobilebank/dbK86jBDbzcUwFSMC.java` - class

| Field | JSON | Type |
|---|---|---|
| `cardAccountNumber` | `cardAccountNumber` | `String` |
| `maskNum` | `maskNum` | `String` |
| `contractVersion` | `contractVersion` | `int` |
| `name` | `name` | `f50OKqORplkhmE` |
| `icon` | `icon` | `String` |
| `accountId` | `accountId` | `String` |
| `cardAccountAmount` | `cardAccountAmount` | `double` |
| `currency` | `currency` | `String` |
| `offeringFeesRub` | `offeringFeesRub` | `double` |
| `price` | `price` | `double` |
| `offeringFeesPercent` | `offeringFeesPercent` | `double` |
| `dfaId` | `dfaId` | `String` |
| `contractId` | `contractId` | `String` |

### `dca0`

`ru/gazprombank/android/mobilebank/dca0.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `showcases` | `myMoneyShowcase` | `List<r7a0>` |
| `bottomSheet` | `helperBottomSheet` | `aVVOez80Lj0weonrn` |

### `dce0`

`ru/gazprombank/android/mobilebank/dce0.java` - class

| Field | JSON | Type |
|---|---|---|
| `prefs` | `pref` | `List<TariffPreferencesResponse>` |
| `cost` | `cost` | `String` |
| `isNextPeriod` | `isNextPeriod` | `boolean` |
| `isTrialPeriodAvailable` | `isTrialPeriodAvailable` | `boolean` |
| `subCode` | `subCode` | `String` |
| `endDate` | `endDate` | `String` |
| `code` | `code` | `String` |
| `currentCost` | `currentCost` | `String` |
| `id` | `id` | `String` |
| `isUpgradeUnavailable` | `isUpgradeUnavailable` | `boolean` |
| `startDate` | `startDate` | `String` |
| `nextPeriodStartDate` | `nextPeriodStartDate` | `String` |
| `isAutoPayment` | `autoPayment` | `boolean` |
| `name` | `name` | `String` |
| `endDateWithCategory` | `endDateWithCategory` | `String` |
| `isActive` | `isActive` | `boolean` |
| `currency` | `currency` | `String` |
| `subName` | `subName` | `String` |
| `isChangeCardBlocked` | `isChangeCardBlocked` | `boolean` |
| `prefsLink` | `prefsLink` | `String` |
| `isUpgradeBlocked` | `isUpgradeBlocked` | `boolean` |

### `DCiU810W4HrdtEMVbTRkah8`

`ru/gazprombank/android/mobilebank/DCiU810W4HrdtEMVbTRkah8.java` - class

| Field | JSON | Type |
|---|---|---|
| `dates` | `dates` | `List<qOAn5hPS30T1Ce>` |

### `ddLv9jyWFMScVPtIY5gbwH`

`ru/gazprombank/android/mobilebank/ddLv9jyWFMScVPtIY5gbwH.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `type` | `type` | `uuaqjrLoKRWoBrufH5AkqBJdb4p2` |
| `marketingName` | `marketingName` | `String` |
| `fullName` | `fullName` | `String` |
| `shortName` | `shortName` | `String` |
| `userName` | `userName` | `String` |

### `dDRiPuslAoePKwezIMeT2Wo`

`ru/gazprombank/android/mobilebank/dDRiPuslAoePKwezIMeT2Wo.java` - class

| Field | JSON | Type |
|---|---|---|
| `regionWithType` | `region_with_type` | `String` |
| `regionCode` | `region_kladr_id` | `String` |
| `level` | `fias_level` | `String` |
| `fiasId` | `fias_id` | `String` |

### `DealTypeResponse`

`ru/gazprombank/mobile/bank/featurecurrency/data/model/metal/ingot/DealTypeResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `SELL` | `Sell` | `enum` |
| `BUY` | `Buy` | `enum` |

### `Deeplink`

`ru/gazprombank/mobile/bank/core_network/model/Deeplink.java` - class

| Field | JSON | Type |
|---|---|---|
| `urlCode` | `urlCode` | `String` |

### `DefaultBank`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/request/DefaultBank.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `imageUrl` | `icon` | `String` |
| `label` | `label` | `String` |
| `visible` | `visible` | `boolean` |

### `dellTaF2dIg9yy`

`ru/gazprombank/android/mobilebank/dellTaF2dIg9yy.java` - class

| Field | JSON | Type |
|---|---|---|
| `filter` | `filter` | `NDRc9MRlm2E` |

### `DenominationResponse`

`ru/gazprombank/mobile/bank/feature_currency_issue/data/model/DenominationResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `value` | `value` | `int` |
| `text` | `text` | `String` |
| `displayValue` | `displayValue` | `String` |

### `des`

`ru/gazprombank/android/mobilebank/des.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `String` |
| `full` | `full` | `String` |
| `short` | `short` | `String` |

### `Detail`

`ru/gazprombank/mobile/bank/feature_products_api/card/data/model/Detail.java` - class

| Field | JSON | Type |
|---|---|---|
| `loan` | `loan` | `Loan` |

### `df5`

`ru/gazprombank/android/mobilebank/df5.java` - class

| Field | JSON | Type |
|---|---|---|
| `reportId` | `reportId` | `int` |

### `DfaCodeNameDto`

`ru/gazprombank/mobile/bank/feature_dfa_showcase/data/model/DfaCodeNameDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `displayName` | `displayName` | `String` |

### `DfaShowcaseDto`

`ru/gazprombank/mobile/bank/feature_dfa_showcase/data/model/DfaShowcaseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `offeringSaleEndDate` | `offeringSaleEndDate` | `String` |
| `offeringEndDate` | `offeringEndDate` | `String` |
| `id` | `id` | `String` |
| `accessMode` | `accessMode` | `DfaCodeNameDto` |
| `type` | `type` | `DfaCodeNameDto` |
| `status` | `status` | `String` |
| `paymentFrequency` | `paymentFrequency` | `DfaCodeNameDto` |
| `name` | `name` | `String` |
| `updatedAt` | `updatedAt` | `String` |
| `ticker` | `ticker` | `String` |
| `logoUrl` | `logoUrl` | `String` |
| `issuerName` | `issuerName` | `String` |
| `offerType` | `offerType` | `DfaCodeNameDto` |
| `redemptionDate` | `redemptionDate` | `String` |
| `price` | `price` | `Double` |
| `interestRate` | `interestRate` | `Double` |
| `isSoftcapReached` | `isSoftcapReached` | `boolean` |
| `statusUpdatedAt` | `statusUpdatedAt` | `String` |
| `currency` | `currency` | `String` |
| `viewPriority` | `viewPriority` | `int` |
| `offeringSaleStartDate` | `offeringSaleStartDate` | `String` |
| `isHighlighted` | `isHighlighted` | `boolean` |

### `dfg0`

`ru/gazprombank/android/mobilebank/dfg0.java` - class

| Field | JSON | Type |
|---|---|---|
| `scenarioId` | `scenarioId` | `String` |
| `operations` | `operation` | `List<igr>` |

### `dfq`

`ru/gazprombank/android/mobilebank/dfq.java` - class

| Field | JSON | Type |
|---|---|---|
| `key` | `key` | `String` |
| `value` | `value` | `String` |

### `DgM8SAnfH83h9vB5EzSMVbxmzx`

`ru/gazprombank/android/mobilebank/DgM8SAnfH83h9vB5EzSMVbxmzx.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `deviceId` | `String` |
| `name` | `deviceName` | `String` |
| `model` | `deviceModel` | `String` |

### `dh10`

`ru/gazprombank/android/mobilebank/dh10.java` - class

| Field | JSON | Type |
|---|---|---|
| `component` | `component` | `List<String>` |
| `code` | `code` | `String` |
| `name` | `name` | `String` |

### `Dh8DVpnmoVFmoN`

`ru/gazprombank/android/mobilebank/Dh8DVpnmoVFmoN.java` - class

| Field | JSON | Type |
|---|---|---|
| `label` | `label` | `String` |
| `callType` | `callType` | `String` |
| `target` | `target` | `String` |

### `DHfLzNsHwiK3y4eSa`

`ru/gazprombank/android/mobilebank/DHfLzNsHwiK3y4eSa.java` - class

| Field | JSON | Type |
|---|---|---|
| `internalConsents` | `internalConsents` | `List<auq>` |
| `externalConsents` | `externalConsents` | `List<auq>` |

### `dhh0`

`ru/gazprombank/android/mobilebank/dhh0.java` - class

| Field | JSON | Type |
|---|---|---|
| `filter` | `filter` | `w15` |
| `pagination` | `pagination` | `rz9` |
| `timeType` | `timeType` | `String` |
| `subCategoryId` | `subCategoryId` | `String` |

### `di00`

`ru/gazprombank/android/mobilebank/di00.java` - class

| Field | JSON | Type |
|---|---|---|
| `uuid` | `uuid` | `String` |
| `titleCrossed` | `titleCrossed` | `String` |
| `productBannersBenefit` | `productBannersBenefit` | `ih00` |
| `colorDescription` | `colorDescription` | `String` |
| `description` | `description` | `String` |
| `colorTitle` | `colorTitle` | `String` |
| `productCode` | `productCode` | `String` |
| `productBannersDetail` | `productBannersDetail` | `yh00` |
| `colorCrossed` | `colorCrossed` | `String` |
| `action` | `action` | `YrLeJuo25FZdtQqZGSm0oXWA` |
| `bannerImage` | `bannerImage` | `String` |
| `transitionType` | `transitionType` | `String` |
| `title` | `title` | `String` |

### `Dialog`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus/data/model/dynamic_content/DynamicContentResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `tariffCodes` | `tariffCodes` | `List<String>` |
| `cancelButtonText` | `cancelButtonText` | `String` |
| `description` | `description` | `String` |
| `title` | `title` | `String` |
| `size` | `size` | `Size` |
| `optionCodes` | `optionCodes` | `List<String>` |
| `confirmButtonText` | `confirmButtonText` | `String` |
| `type` | `type` | `Type` |
| `imageMb` | `imageMb` | `String` |

### `DictionaryEntries`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/DictionaryEntries.java` - class

| Field | JSON | Type |
|---|---|---|
| `informers` | `specialInformers` | `Map<String, SpecialInformerEntry>` |
| `value` | `value` | `String` |
| `values` | `dictionaryEntries` | `List<ru.gazprombank.mobile.bank.core_network.model.DictionaryEntry>` |

### `DictionaryEntry`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/DictionaryEntry.java` - class

| Field | JSON | Type |
|---|---|---|
| `caption` | `caption` | `String` |
| `help` | `help` | `String` |
| `icon` | `icon` | `String` |
| `label` | `label` | `String` |
| `value` | `value` | `String` |

### `DictionaryEntryWithType`

`ru/gazprombank/mobile/bank/core_network/model/DictionaryEntryWithType.java` - class

| Field | JSON | Type |
|---|---|---|
| `caption` | `caption` | `String` |
| `commandId` | `commandId` | `String` |
| `label` | `label` | `String` |
| `type` | `type` | `String` |
| `value` | `value` | `String` |

### `DictionaryProductEntry`

`ru/gazprombank/mobile/bank/core_network/model/DictionaryProductEntry.java` - class

| Field | JSON | Type |
|---|---|---|
| `branchCode` | `branchCode` | `String` |
| `icon` | `icon` | `String` |
| `label` | `label` | `String` |
| `productInfo` | `productInfo` | `ProductInfo` |
| `value` | `value` | `String` |

### `DigitalRubleInfoRequest`

`ru/gazprombank/mobile/digital_ruble/core/data/model/DigitalRubleInfoRequest.java` - class

| Field | JSON | Type |
|---|---|---|
| `deviceId` | `deviceId` | `String` |
| `fingerprint` | `fingerprint` | `String` |

### `DigitalRubleInfoResponse`

`ru/gazprombank/mobile/digital_ruble/core/data/model/DigitalRubleInfoResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `agreement` | `agreement` | `Agreement` |
| `cbdcFiInfo` | `cbdcFiInfo` | `CdbcFiInfo` |
| `certificateDates` | `certificateDates` | `List<CertificateDates>` |
| `serviceMessage` | `serviceMessage` | `ServiceMessage` |
| `tlsCertSts` | `tlsCertSts` | `String` |
| `wallet` | `wallet` | `Wallet` |

### `dir`

`ru/gazprombank/android/mobilebank/dir.java` - class

| Field | JSON | Type |
|---|---|---|
| `categoryName` | `categoryName` | `String` |
| `categoryId` | `categoryId` | `String` |
| `backgroundColorId` | `backgroundColorId` | `int` |
| `iconId` | `iconId` | `int` |

### `Discount`

`ru/gazprombank/mobile/bank/feature_payment_uin_api/domain/model/Discount.java` - class

| Field | JSON | Type |
|---|---|---|
| `expiryDate` | `expiryDate` | `String` |
| `value` | `value` | `Integer` |

### `DiscountType`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus/data/model/conditions/TariffDiscountResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `PERCENT` | `PERCENT` | `enum` |

### `DiskLruCache`

`okhttp3/internal/cache/DiskLruCache.java` - class

| Field | JSON | Type |
|---|---|---|
| `appVersion` | `appVersion` | `int` |
| `civilizedFileSystem` | `civilizedFileSystem` | `boolean` |
| `cleanupQueue` | `cleanupQueue` | `TaskQueue` |
| `cleanupTask` | `cleanupTask` | `DiskLruCache$cleanupTask$1` |
| `closed` | `closed` | `boolean` |
| `directory` | `directory` | `File` |
| `fileSystem` | `fileSystem` | `FileSystem` |
| `hasJournalErrors` | `hasJournalErrors` | `boolean` |
| `initialized` | `initialized` | `boolean` |
| `journalFile` | `journalFile` | `File` |
| `journalFileBackup` | `journalFileBackup` | `File` |
| `journalFileTmp` | `journalFileTmp` | `File` |
| `journalWriter` | `journalWriter` | `BufferedSink` |
| `lruEntries` | `lruEntries` | `LinkedHashMap<String, Entry>` |
| `maxSize` | `maxSize` | `long` |
| `mostRecentRebuildFailed` | `mostRecentRebuildFailed` | `boolean` |
| `mostRecentTrimFailed` | `mostRecentTrimFailed` | `boolean` |
| `nextSequenceNumber` | `nextSequenceNumber` | `long` |
| `redundantOpCount` | `redundantOpCount` | `int` |
| `size` | `size` | `long` |
| `valueCount` | `valueCount` | `int` |

### `Dispatcher`

`okhttp3/Dispatcher.java` - class

| Field | JSON | Type |
|---|---|---|
| `executorServiceOrNull` | `executorServiceOrNull` | `ExecutorService` |
| `idleCallback` | `idleCallback` | `Runnable` |
| `maxRequests` | `maxRequests` | `int` |
| `maxRequestsPerHost` | `maxRequestsPerHost` | `int` |
| `readyAsyncCalls` | `readyAsyncCalls` | `ArrayDeque<RealCall.AsyncCall>` |
| `runningAsyncCalls` | `runningAsyncCalls` | `ArrayDeque<RealCall.AsyncCall>` |
| `runningSyncCalls` | `runningSyncCalls` | `ArrayDeque<RealCall>` |

### `dk80`

`ru/gazprombank/android/mobilebank/dk80.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `metadata` | `metadata` | `List<mol>` |
| `additionalConditions` | `additionalConditions` | `goTIeaWH5HzYKhmib8` |
| `selectionDate` | `selectionDate` | `String` |
| `description` | `description` | `String` |
| `name` | `name` | `String` |
| `iconUrl` | `iconUrl` | `String` |
| `mccCodes` | `mccCodes` | `List<String>` |

### `dkh0`

`ru/gazprombank/android/mobilebank/dkh0.java` - class

| Field | JSON | Type |
|---|---|---|
| `headers` | `headers` | `List<ekh0>` |
| `body` | `body` | `JsonObject` |

### `DL77oXpcd5fo9Xpzq`

`ru/gazprombank/android/mobilebank/DL77oXpcd5fo9Xpzq.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `clientContext` | `clientContext` | `ClientContext` |
| `operation` | `operation` | `yf6oPmSUgJAPfd4K` |

### `dlw`

`ru/gazprombank/android/mobilebank/dlw.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `color` | `color` | `String` |
| `amount` | `amount` | `zmkTOpLAyUM` |
| `roundedPercent` | `roundedPercent` | `Float` |
| `percent` | `percent` | `Float` |
| `countOperations` | `countOperations` | `String` |
| `colorToken` | `colorToken` | `String` |
| `icon` | `icon` | `vkw` |
| `iconColor` | `iconColor` | `String` |
| `isCustom` | `isCustom` | `boolean` |
| `name` | `name` | `String` |

### `DM2uizMih1knQrF`

`ru/gazprombank/android/mobilebank/DM2uizMih1knQrF.java` - class

| Field | JSON | Type |
|---|---|---|
| `insurances` | `insurances` | `List<Xd7klbzppQODhKfUbi2zymK>` |

### `dn3Mz87n8Q1m9TgIWgDZ`

`ru/gazprombank/android/mobilebank/dzv.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `steps` | `steps` | `List<CrUrKONv14urtbMVhC>` |

### `dNaRZGfGRmjo1`

`ru/gazprombank/android/mobilebank/dNaRZGfGRmjo1.java` - class

| Field | JSON | Type |
|---|---|---|
| `contextId` | `contextId` | `String` |

### `DNPFRnqOPzkee9jrXtFao6`

`ru/gazprombank/android/mobilebank/DNPFRnqOPzkee9jrXtFao6.java` - class

| Field | JSON | Type |
|---|---|---|
| `currency` | `currency` | `String` |
| `withdrawDenominations` | `withdrawDenominations` | `List<Integer>` |

### `Dns`

`okhttp3/Dns.java` - interface

| Field | JSON | Type |
|---|---|---|

### `do0`

`ru/gazprombank/android/mobilebank/do0.java` - class

| Field | JSON | Type |
|---|---|---|
| `cbdcPrsnId` | `cbdcPrsnId` | `String` |
| `cbdcWalletId` | `cbdcWalletId` | `String` |
| `certificates` | `certificates` | `List<bo0>` |

### `Document`

`ru/gazprombank/mobile/bank/feature_payment_uin_api/domain/model/Document.java` - class

| Field | JSON | Type |
|---|---|---|
| `number` | `number` | `String` |
| `type` | `type` | `String` |
| `warnings` | `warnings` | `List<Warning>` |

### `Dokc679fIYWwRFQUkSjx4OEw8`

`ru/gazprombank/android/mobilebank/Dokc679fIYWwRFQUkSjx4OEw8.java` - class

| Field | JSON | Type |
|---|---|---|
| `deviceId` | `deviceId` | `String` |
| `appVersion` | `appVersion` | `String` |
| `status` | `status` | `String` |
| `timezone` | `timezone` | `int` |
| `deviceModel` | `deviceModel` | `String` |
| `osType` | `osType` | `String` |
| `osVersion` | `osVersion` | `String` |

### `dOrcdPA0GpWZu`

`ru/gazprombank/android/mobilebank/dOrcdPA0GpWZu.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `nameForClients` | `nameForClients` | `String` |
| `charCode` | `charCode` | `String` |
| `type` | `type` | `List<zY2NQ4et5wl>` |

### `DOTGi36NirWDUCltfYTWrj`

`ru/gazprombank/android/mobilebank/DOTGi36NirWDUCltfYTWrj.java` - class

| Field | JSON | Type |
|---|---|---|
| `credit` | `credit` | `nueAAkVCoKC` |

### `DPaNRNhBqvopkSI7oPwaZ4N`

`ru/gazprombank/android/mobilebank/DPaNRNhBqvopkSI7oPwaZ4N.java` - class

| Field | JSON | Type |
|---|---|---|
| `value` | `value` | `String` |
| `unrestrictedValue` | `unrestricted_value` | `String` |

### `DpjKl66ez4HnJt2KFEodoeKrBLH`

`ru/gazprombank/android/mobilebank/DpjKl66ez4HnJt2KFEodoeKrBLH.java` - class

| Field | JSON | Type |
|---|---|---|
| `beforeAcceptSubTitle` | `beforeAcceptSubTitle` | `String` |
| `title` | `title` | `String` |
| `subTitle` | `subTitle` | `String` |
| `beforeAcceptTitle` | `beforeAcceptTitle` | `String` |
| `image` | `image` | `String` |
| `promotionPeriod` | `promotionPeriod` | `String` |

### `dq40`

`ru/gazprombank/android/mobilebank/dq40.java` - class

| Field | JSON | Type |
|---|---|---|
| `preapprovedId` | `preapprovedId` | `String` |
| `segmentSubtypeCode` | `segmentSubtypeCode` | `String` |
| `scenarioId` | `scenarioId` | `String` |
| `buyRateAvailable` | `buyRateAvailable` | `Boolean` |

### `dr`

`ru/gazprombank/android/mobilebank/dr.java` - class

| Field | JSON | Type |
|---|---|---|
| `defaultSumWithInsurance` | `defaultSumWithInsurance` | `int` |
| `preapprovedFlag` | `preapprovedFlag` | `boolean` |
| `ratePoints` | `ratePoints` | `List<zi40>` |
| `insuranceDeclineFlag` | `insuranceDeclineFlag` | `boolean` |
| `defaultInsuranceState` | `defaultInsuranceState` | `boolean` |
| `defaultTerm` | `defaultTerm` | `int` |
| `defaultSumWithoutInsurance` | `defaultSumWithoutInsurance` | `Integer` |
| `insurance` | `insurance` | `hpf` |
| `tariffUrl` | `tariffUrl` | `String` |
| `isConditionsChanged` | `isConditionsChanged` | `boolean` |
| `accessKey` | `accessKey` | `String` |
| `agreements` | `agreements` | `List<tucINqq7Kl1Jd5GfVLQlsDfZzj>` |
| `sliderSumStep` | `sliderSumStep` | `int` |
| `sliderTermStep` | `sliderTermStep` | `int` |

### `dTHuHlQzb4Z3mdbfTVGQYxpzf9`

`ru/gazprombank/android/mobilebank/dTHuHlQzb4Z3mdbfTVGQYxpzf9.java` - class

| Field | JSON | Type |
|---|---|---|
| `preRegistration` | `preRegistration` | `CrUrKONv14urtbMVhC` |

### `dtp`

`ru/gazprombank/android/mobilebank/dtp.java` - class

| Field | JSON | Type |
|---|---|---|
| `objectVersions` | `objectVersions` | `CrUrKONv14urtbMVhC` |

### `DtWyDI6JLyhcEcMs0YSOZvZRz`

`ru/gazprombank/android/mobilebank/DtWyDI6JLyhcEcMs0YSOZvZRz.java` - class

| Field | JSON | Type |
|---|---|---|
| `calculationMonth` | `calculationMonth` | `String` |
| `amount` | `amount` | `String` |

### `dum`

`ru/gazprombank/android/mobilebank/dum.java` - class

| Field | JSON | Type |
|---|---|---|
| `extId` | `extId` | `String` |
| `requestFields` | `requestFields` | `List<String>` |

### `DuV72bEfi7083QH2Yml8h`

`ru/gazprombank/android/mobilebank/DuV72bEfi7083QH2Yml8h.java` - class

| Field | JSON | Type |
|---|---|---|
| `name` | `name` | `String` |
| `infoBlocks` | `infoBlocks` | `List<use>` |
| `currency` | `currency` | `List<JGXU4YRgqDZsyY9PHgkKr>` |
| `description` | `description` | `String` |
| `code` | `code` | `String` |
| `nameForClients` | `nameForClients` | `String` |
| `relevanceDate` | `relevanceDate` | `String` |

### `DuYb1sNLSoRFXPfohV`

`ru/gazprombank/android/mobilebank/DuYb1sNLSoRFXPfohV.java` - class

| Field | JSON | Type |
|---|---|---|
| `devices` | `devices` | `List<Dokc679fIYWwRFQUkSjx4OEw8>` |

### `dvg0`

`ru/gazprombank/android/mobilebank/dvg0.java` - class

| Field | JSON | Type |
|---|---|---|
| `payload` | `payload` | `String` |

### `DvS4uXw1scSbqtX4g9x`

`ru/gazprombank/android/mobilebank/DvS4uXw1scSbqtX4g9x.java` - class

| Field | JSON | Type |
|---|---|---|
| `primary` | `primary` | `String` |
| `secondary` | `secondary` | `String` |

### `dw6`

`ru/gazprombank/android/mobilebank/dw6.java` - class

| Field | JSON | Type |
|---|---|---|
| `platformCode` | `platformCode` | `String` |
| `clientContext` | `clientContext` | `suTLKXb8Hr6iFCbrcabG39h` |
| `productTypeCode` | `productTypeCode` | `String` |
| `currencyCharCode` | `currencyCharCode` | `String` |
| `loadsId` | `loadsId` | `String` |

### `DwArchiveCreationRequestData`

`ru/gazprombank/mobile/bank/digital_ruble/feature_dw_operation_history/data/model/DwArchiveCreationRequestData.java` - class

| Field | JSON | Type |
|---|---|---|
| `cbdcMessage` | `cbdcMsg` | `String` |
| `cbdcPrsnId` | `cbdcPrsnId` | `String` |
| `cbdcWallId` | `cbdcWalletId` | `String` |
| `deviceId` | `deviceId` | `String` |
| `fingerprint` | `fingerprint` | `String` |

### `DwArchiveListRequestData`

`ru/gazprombank/mobile/bank/digital_ruble/feature_dw_operation_history/data/model/DwArchiveListRequestData.java` - class

| Field | JSON | Type |
|---|---|---|
| `cbdcPrsnId` | `cbdcPrsnId` | `String` |
| `cbdcWallId` | `cbdcWalletId` | `String` |
| `deviceId` | `deviceId` | `String` |
| `fingerprint` | `fingerprint` | `String` |

### `DwArchiveListResponse`

`ru/gazprombank/mobile/bank/digital_ruble/feature_dw_operation_history/data/model/DwArchiveListResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `list` | `list` | `List<Item>` |

### `DwCbdcResponse`

`ru/gazprombank/mobile/bank/transfer_core/model/DwCbdcResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `cbdcMessage` | `cbdcMsg` | `String` |

### `DwCertType`

`ru/gazprombank/mobile/bank/digital_ruble/feature_cryptopro_cert/data/model/DwCertType.java` - class

| Field | JSON | Type |
|---|---|---|
| `CBDC_CONTROL` | `CBDC_CONTROL` | `enum` |
| `CBDC_RORD` | `CBDC_RORD` | `enum` |
| `CBDC_KO` | `CBDC_KO` | `enum` |
| `CBDC_KK` | `CBDC_KK` | `enum` |
| `CBDC_GPB_KO` | `CBDC_GPB_KO` | `enum` |
| `CBDC_CLIENT` | `CBDC_CLIENT` | `enum` |
| `CBDC_CLIENT_TLS` | `CBDC_CLIENT_TLS` | `enum` |

### `DwHistoryFromArchiveRequestData`

`ru/gazprombank/mobile/bank/digital_ruble/feature_dw_operation_history/data/model/DwHistoryFromArchiveRequestData.java` - class

| Field | JSON | Type |
|---|---|---|
| `cbdcPrsnId` | `cbdcPrsnId` | `String` |
| `cbdcWallId` | `cbdcWalletId` | `String` |
| `deviceId` | `deviceId` | `String` |
| `fingerprint` | `fingerprint` | `String` |
| `messageId` | `messageId` | `String` |

### `DwPersonalDataRequest`

`ru/gazprombank/mobile/digital_ruble/core/data/model/DwPersonalDataRequest.java` - class

| Field | JSON | Type |
|---|---|---|
| `deviceId` | `deviceId` | `String` |
| `fingerprint` | `fingerprint` | `String` |
| `requestFields` | `requestFields` | `List<String>` |

### `DwPersonalDataResponse`

`ru/gazprombank/mobile/digital_ruble/core/data/model/DwPersonalDataResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `addresses` | `addresses` | `List<Address>` |
| `bankAccount` | `bankAccount` | `BankAccount` |
| `client` | `client` | `Client` |
| `documents` | `documents` | `List<Document>` |
| `emails` | `emails` | `List<Email>` |
| `phones` | `phones` | `List<Phone>` |
| `wallet` | `wallet` | `PcrAccount` |
| `walletArrests` | `walletArrests` | `List<Arrest>` |
| `walletRestrictions` | `walletRestrictions` | `List<Restriction>` |

### `DwStatusResponse`

`ru/gazprombank/mobile/bank/transfer_core/model/DwStatusResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `screen` | `screen` | `ScreenModel` |

### `DwUnfulfilledOperationsHistoryRequestData`

`ru/gazprombank/mobile/bank/digital_ruble/feature_dw_operation_history/data/model/DwUnfulfilledOperationsHistoryRequestData.java` - class

| Field | JSON | Type |
|---|---|---|
| `deviceId` | `deviceId` | `String` |
| `endDate` | `endDate` | `String` |
| `fingerprint` | `fingerprint` | `String` |
| `period` | `period` | `Period` |
| `startDate` | `startDate` | `String` |

### `DwUnfulfilledOperationsHistoryResponse`

`ru/gazprombank/mobile/bank/transfer_core/model/DwUnfulfilledOperationsHistoryResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `operations` | `operations` | `List<Operation>` |

### `DXU9dU4eREqrQSfcTKtCuY4`

`ru/gazprombank/android/mobilebank/DXU9dU4eREqrQSfcTKtCuY4.java` - class

| Field | JSON | Type |
|---|---|---|
| `text` | `text` | `String` |
| `background` | `background` | `String` |
| `textColor` | `textColor` | `String` |

### `dy6`

`ru/gazprombank/android/mobilebank/dy6.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `erid` | `erid` | `String` |
| `minSum` | `minSum` | `Integer` |
| `recPeriod` | `recPeriod` | `zr40` |
| `relativeYield` | `relativeYield` | `ey6` |
| `type` | `type` | `String` |
| `teaser` | `teaser` | `String` |
| `minCurrency` | `minCurrency` | `Integer` |
| `icon` | `icon` | `String` |
| `name` | `name` | `String` |

### `dyc0`

`ru/gazprombank/android/mobilebank/dyc0.java` - class

| Field | JSON | Type |
|---|---|---|
| `value` | `value` | `String` |
| `unrestrictedValue` | `unrestricted_value` | `String` |
| `data` | `data` | `USNbJOBzNjHsisNAXP` |

### `dYCxtan7ZWiRjt0FrYyn3LfHIjmxX`

`ru/gazprombank/android/mobilebank/dYCxtan7ZWiRjt0FrYyn3LfHIjmxX.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `description` | `description` | `String` |
| `icon` | `icon` | `ehe` |

### `dym`

`ru/gazprombank/android/mobilebank/dym.java` - class

| Field | JSON | Type |
|---|---|---|
| `buttonName` | `buttonName` | `String` |
| `title` | `title` | `String` |
| `text` | `text` | `List<String>` |

### `DynamicContentResponse`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus/data/model/dynamic_content/DynamicContentResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `location` | `location` | `Location` |
| `statusScreens` | `statusScreens` | `List<StatusScreen>` |
| `dialogs` | `dialogs` | `List<Dialog>` |
| `partnersBlock` | `partnersBlock` | `PartnersBlock` |
| `productBlock` | `productBlock` | `ProductsBlock` |
| `bottomSheets` | `bottomSheets` | `List<BottomSheet>` |

### `DZ1HGITCLF2S87sqMh8dFEDXKxHFX`

`ru/gazprombank/android/mobilebank/DZ1HGITCLF2S87sqMh8dFEDXKxHFX.java` - class

| Field | JSON | Type |
|---|---|---|
| `requestType` | `requestType` | `String` |
| `comment` | `comment` | `String` |

### `dze`

`ru/gazprombank/android/mobilebank/dze.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `value` | `value` | `List<String>` |

### `dzq`

`ru/gazprombank/android/mobilebank/dzq.java` - class

| Field | JSON | Type |
|---|---|---|
| `scenarioId` | `scenarioId` | `String` |
| `scenarioName` | `scenarioName` | `String` |
| `native` | `native` | `xqn` |
| `screen` | `screen` | `ScreenModel` |

### `dzv`

`ru/gazprombank/android/mobilebank/dzv.java` - class

| Field | JSON | Type |
|---|---|---|
| `heroSection` | `heroSection` | `Zrfra1t6iUDdZ6tWkaNI` |
| `orderCard` | `orderCard` | `giokf9pMDoMP61F5iAFcyUoihjCf` |
| `actionButton` | `actionButton` | `CrUrKONv14urtbMVhC` |
| `benefits` | `benefits` | `List<Hxp7cgpylxLOkTXDOpqpVUo71>` |
| `howItWorks` | `howItWorks` | `dn3Mz87n8Q1m9TgIWgDZ` |
| `faq` | `faq` | `sJZAY15P3ZpovH6yaM` |

### `e07`

`ru/gazprombank/android/mobilebank/e07.java` - class

| Field | JSON | Type |
|---|---|---|
| `phone` | `phone` | `String` |

### `e17`

`ru/gazprombank/android/mobilebank/e17.java` - class

| Field | JSON | Type |
|---|---|---|
| `elements` | `elements` | `List<f17>` |

### `e280`

`ru/gazprombank/android/mobilebank/e280.java` - class

| Field | JSON | Type |
|---|---|---|
| `suggest` | `suggest` | `String` |

### `e3i0`

`ru/gazprombank/android/mobilebank/e3i0.java` - class

| Field | JSON | Type |
|---|---|---|
| `isAccHasArrest` | `isAccHasArrest` | `boolean` |
| `countActive` | `countActive` | `Integer` |

### `e430`

`ru/gazprombank/android/mobilebank/e430.java` - class

| Field | JSON | Type |
|---|---|---|
| `devices` | `devices` | `List<euaS3DVA4sji5Stg>` |

### `e4g`

`ru/gazprombank/android/mobilebank/e4g.java` - class

| Field | JSON | Type |
|---|---|---|
| `filter` | `filter` | `h7g` |

### `E5ovLvCQJYCsC2p`

`ru/gazprombank/android/mobilebank/E5ovLvCQJYCsC2p.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `description` | `description` | `String` |

### `e65`

`ru/gazprombank/android/mobilebank/e65.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `description` | `description` | `String` |
| `actionCondition` | `actionCondition` | `String` |
| `conditionUrl` | `conditionUrl` | `String` |

### `e6pwDILkXXxMAQzQ06FQGAVJ`

`ru/gazprombank/android/mobilebank/e6pwDILkXXxMAQzQ06FQGAVJ.java` - class

| Field | JSON | Type |
|---|---|---|
| `appStageCode` | `appStageCode` | `String` |
| `rating` | `rating` | `Integer` |
| `clientRkkId` | `clientRkkId` | `String` |
| `appStageShortTitle` | `appStageShortTitle` | `String` |
| `appStageShortStatus` | `appStageShortStatus` | `String` |
| `lastRatingId` | `lastRatingId` | `String` |

### `e7c0`

`ru/gazprombank/android/mobilebank/e7c0.java` - class

| Field | JSON | Type |
|---|---|---|
| `filter` | `filter` | `u7c0` |

### `e7p`

`ru/gazprombank/android/mobilebank/e7p.java` - class

| Field | JSON | Type |
|---|---|---|
| `domainCode` | `domainCode` | `String` |
| `page` | `page` | `pvt` |
| `search` | `search` | `pv70` |

### `e810`

`ru/gazprombank/android/mobilebank/e810.java` - class

| Field | JSON | Type |
|---|---|---|
| `wills` | `wills` | `List<r710>` |

### `e980`

`ru/gazprombank/android/mobilebank/e980.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `name` | `name` | `String` |

### `e9a0`

`ru/gazprombank/android/mobilebank/e9a0.java` - class

| Field | JSON | Type |
|---|---|---|
| `position` | `position` | `Integer` |
| `title` | `title` | `String` |
| `subtitle` | `subtitle` | `String` |
| `icon` | `icon` | `String` |

### `e9Q317zOhm74yFStiunl`

`ru/gazprombank/android/mobilebank/e9Q317zOhm74yFStiunl.java` - class

| Field | JSON | Type |
|---|---|---|
| `suggestions` | `suggestions` | `List<GsCYdO3lbT>` |

### `eaa0`

`ru/gazprombank/android/mobilebank/eaa0.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `parameters` | `parameters` | `List<faa0>` |

### `EaV3fA9Mr6`

`ru/gazprombank/android/mobilebank/EaV3fA9Mr6.java` - class

| Field | JSON | Type |
|---|---|---|
| `dateFirstArrestClient` | `dateFirstArrestClient` | `String` |
| `remainAmountAccount` | `remainAmountAccount` | `CrUrKONv14urtbMVhC` |
| `remainAmountClient` | `remainAmountClient` | `CrUrKONv14urtbMVhC` |
| `arrestOrders` | `arrests` | `List<Hxp7cgpylxLOkTXDOpqpVUo71>` |

### `eb70`

`ru/gazprombank/android/mobilebank/eb70.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `name` | `name` | `String` |

### `eba0`

`ru/gazprombank/android/mobilebank/eba0.java` - class

| Field | JSON | Type |
|---|---|---|
| `position` | `position` | `Integer` |
| `informers` | `informers` | `List<iaa0>` |
| `links` | `links` | `List<maa0>` |
| `textBlocks` | `textBlocks` | `List<dba0>` |
| `headers` | `headers` | `List<aaa0>` |
| `minVersion` | `minVersion` | `String` |
| `bottomSheet` | `bottomSheet` | `j9a0` |
| `cards` | `cards` | `List<m9a0>` |
| `banners` | `banners` | `List<a9a0>` |
| `cells` | `cells` | `List<p9a0>` |
| `maxVersion` | `maxVersion` | `String` |
| `availableFor` | `availableFor` | `List<String>` |

### `ebe0`

`ru/gazprombank/android/mobilebank/ebe0.java` - class

| Field | JSON | Type |
|---|---|---|
| `modalId` | `modalId` | `String` |
| `privilege` | `privilege` | `List<dbe0>` |
| `privilegeName` | `privilegeName` | `String` |
| `title` | `title` | `String` |
| `subtitle` | `subtitle` | `String` |
| `description` | `description` | `String` |

### `ec5`

`ru/gazprombank/android/mobilebank/ec5.java` - class

| Field | JSON | Type |
|---|---|---|
| `deepLink` | `deepLink` | `String` |
| `title` | `title` | `String` |

### `ece0`

`ru/gazprombank/android/mobilebank/ece0.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `url` | `url` | `String` |

### `ed70`

`ru/gazprombank/android/mobilebank/ed70.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |

### `edf0`

`ru/gazprombank/android/mobilebank/edf0.java` - class

| Field | JSON | Type |
|---|---|---|
| `scenarioName` | `scenarioName` | `String` |
| `spaceIdCurrent` | `spaceIdCurrent` | `String` |
| `orderId` | `orderId` | `String` |
| `expireClientDate` | `expireClientDate` | `Long` |
| `accessKey` | `accessKey` | `String` |

### `Editor`

`okhttp3/internal/cache/DiskLruCache.java` - class

| Field | JSON | Type |
|---|---|---|
| `done` | `done` | `boolean` |
| `entry` | `entry` | `Entry` |
| `written` | `written` | `boolean[]` |

### `edr`

`ru/gazprombank/android/mobilebank/edr.java` - class

| Field | JSON | Type |
|---|---|---|
| `specific` | `specific` | `mcr` |

### `ee70`

`ru/gazprombank/android/mobilebank/ee70.java` - class

| Field | JSON | Type |
|---|---|---|
| `screen` | `screen` | `ScreenModel` |
| `arbitrary` | `arbitrary` | `Map<String, wd70>` |
| `native` | `native` | `Map<String, vd70>` |

### `ef00`

`ru/gazprombank/android/mobilebank/ef00.java` - class

| Field | JSON | Type |
|---|---|---|
| `actionType` | `actionType` | `String` |
| `orderId` | `orderId` | `String` |
| `link` | `link` | `String` |
| `content` | `content` | `jpdkpjRje2ra1nBILtkJj` |

### `ef5`

`ru/gazprombank/android/mobilebank/ef5.java` - class

| Field | JSON | Type |
|---|---|---|
| `reportId` | `reportId` | `int` |
| `goals` | `goals` | `List<ue5>` |

### `EFiLW8va0ZH`

`ru/gazprombank/android/mobilebank/EFiLW8va0ZH.java` - class

| Field | JSON | Type |
|---|---|---|
| `text` | `text` | `String` |
| `spaceAfter` | `spaceAfter` | `Integer` |
| `spaceBefore` | `spaceBefore` | `Integer` |
| `typeText` | `typeText` | `String` |
| `chipId` | `chipId` | `String` |
| `isBullet` | `isBullet` | `Boolean` |

### `efn`

`ru/gazprombank/android/mobilebank/efn.java` - interface

| Field | JSON | Type |
|---|---|---|

### `EFwL4uAWFUZKd0oG1KVg91yzXpx`

`ru/gazprombank/android/mobilebank/EFwL4uAWFUZKd0oG1KVg91yzXpx.java` - class

| Field | JSON | Type |
|---|---|---|
| `userId` | `extId` | `String` |
| `offerId` | `promoactionId` | `String` |

### `eh6`

`ru/gazprombank/android/mobilebank/eh6.java` - class

| Field | JSON | Type |
|---|---|---|
| `channelRequestId` | `channelRequestId` | `String` |
| `status` | `status` | `ptg` |
| `createdAt` | `createdAt` | `String` |

### `ehe`

`ru/gazprombank/android/mobilebank/ehe.java` - class

| Field | JSON | Type |
|---|---|---|
| `color` | `color` | `String` |
| `value` | `value` | `String` |

### `ehh0`

`ru/gazprombank/android/mobilebank/ehh0.java` - class

| Field | JSON | Type |
|---|---|---|
| `operations` | `operations` | `List<ggr>` |
| `pagination` | `pagination` | `rz9` |
| `pfmSubcategory` | `pfmSubcategory` | `rhx` |

### `ehw`

`ru/gazprombank/android/mobilebank/ehw.java` - class

| Field | JSON | Type |
|---|---|---|
| `dateFrom` | `dateFrom` | `String` |
| `isCustom` | `isCustom` | `boolean` |
| `direction` | `direction` | `String` |
| `dateTo` | `dateTo` | `String` |
| `extIds` | `extIds` | `List<String>` |
| `categoryId` | `categoryId` | `String` |

### `EIeQakno9pWvSiz0t1agbMf0Bm6g`

`ru/gazprombank/android/mobilebank/EIeQakno9pWvSiz0t1agbMf0Bm6g.java` - class

| Field | JSON | Type |
|---|---|---|
| `accessToken` | `accessToken` | `String` |
| `refreshToken` | `refreshToken` | `String` |

### `eir`

`ru/gazprombank/android/mobilebank/eir.java` - class

| Field | JSON | Type |
|---|---|---|
| `icons` | `icons` | `List<LvBjZHDsfbZxCh>` |
| `iconBackgrounds` | `iconBackgrounds` | `List<m00HC1pKc4ogc7zA4eG>` |

### `ejh0`

`ru/gazprombank/android/mobilebank/ejh0.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `offer` | `offer` | `blh0` |
| `partnerBanners` | `partnerBanners` | `List<udu>` |
| `additionalButtons` | `additionalButtons` | `List<Action>` |
| `entities` | `entities` | `List<pkh0>` |
| `title` | `title` | `String` |
| `action` | `action` | `Action` |
| `dataSource` | `dataSource` | `akh0` |

### `EJHN7csB6zgMmL5Cql8wFgCWIhr`

`ru/gazprombank/android/mobilebank/EJHN7csB6zgMmL5Cql8wFgCWIhr.java` - class

| Field | JSON | Type |
|---|---|---|
| `orderField` | `orderField` | `String` |
| `orderType` | `orderType` | `String` |

### `eji`

`ru/gazprombank/android/mobilebank/eji.java` - class

| Field | JSON | Type |
|---|---|---|
| `questions` | `questions` | `List<CrUrKONv14urtbMVhC>` |
| `premQuestions` | `bonusLoyaltyPremPromo` | `List<CrUrKONv14urtbMVhC>` |

### `EK3724qrFiffvQMsjWTTPJDua`

`ru/gazprombank/android/mobilebank/EK3724qrFiffvQMsjWTTPJDua.java` - class

| Field | JSON | Type |
|---|---|---|
| `uuid` | `uuid` | `String` |
| `colorDescription` | `colorDescription` | `String` |
| `description` | `description` | `String` |
| `title` | `title` | `String` |
| `colorTitle` | `colorTitle` | `String` |
| `bannerImage` | `bannerImage` | `String` |

### `eK7RimoIECUD2OVWxGsYl0n`

`ru/gazprombank/android/mobilebank/eK7RimoIECUD2OVWxGsYl0n.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `codes` | `codes` | `List<String>` |

### `ek90`

`ru/gazprombank/android/mobilebank/ek90.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `name` | `name` | `String` |

### `ekf`

`ru/gazprombank/android/mobilebank/ekf.java` - class

| Field | JSON | Type |
|---|---|---|
| `blockName` | `blockName` | `String` |
| `refuseConfirm` | `refuseConfirm` | `List<c450>` |
| `documents` | `documents` | `List<se>` |
| `faq` | `faq` | `ze4` |
| `insuredEvent` | `insuredEvent` | `cwf` |
| `isInsured` | `isInsured` | `String` |
| `statusDescription` | `statusDescription` | `List<twb0>` |
| `possibleEvents` | `possibleEvents` | `u1z` |

### `ekf0`

`ru/gazprombank/android/mobilebank/ekf0.java` - class

| Field | JSON | Type |
|---|---|---|
| `tradingPlatformName` | `tradingPlatformName` | `String` |
| `tradingPlatformCode` | `tradingPlatformCode` | `String` |
| `tradingPlatformDescription` | `tradingPlatformDescription` | `String` |

### `ekh0`

`ru/gazprombank/android/mobilebank/ekh0.java` - class

| Field | JSON | Type |
|---|---|---|
| `key` | `key` | `String` |
| `value` | `value` | `String` |

### `EkxoceHrUS`

`ru/gazprombank/android/mobilebank/EkxoceHrUS.java` - class

| Field | JSON | Type |
|---|---|---|
| `devices` | `devices` | `List<bwtMeM0XrNdl>` |

### `ElementInformer`

`ru/gazprombank/mobile/bank/core_network/model/ElementInformer.java` - class

| Field | JSON | Type |
|---|---|---|
| `text` | `text` | `String` |
| `title` | `title` | `String` |

### `ElementSpecific`

`ru/gazprombank/mobile/bank/core_network/model/ElementSpecific.java` - class

| Field | JSON | Type |
|---|---|---|
| `dictionaryEntries` | `dictionaryEntries` | `List<DictionaryEntry>` |
| `dictionaryProductEntries` | `dictionaryProductEntries` | `List<DictionaryProductEntry>` |
| `location` | `location` | `String` |
| `round` | `branchCode` | `Integer` |

### `elm`

`ru/gazprombank/android/mobilebank/elm.java` - class

| Field | JSON | Type |
|---|---|---|
| `value` | `value` | `String` |

### `eLOObESCsup1mgxlSVNUlC6`

`ru/gazprombank/android/mobilebank/eLOObESCsup1mgxlSVNUlC6.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `subscriptionId` | `String` |

### `elw`

`ru/gazprombank/android/mobilebank/elw.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `String` |
| `excludedCategories` | `excludedCategories` | `List<dlw>` |
| `totalAmount` | `totalAmount` | `zmkTOpLAyUM` |
| `categories` | `categories` | `List<dlw>` |
| `otherGroupInfo` | `otherGroupInfo` | `blw` |

### `Email`

`ru/gazprombank/mobile/digital_ruble/core/data/model/Email.java` - class

| Field | JSON | Type |
|---|---|---|
| `email` | `email` | `String` |

### `EmiBnVf83sNPCpyUFLAo8SPJ6HYat`

`ru/gazprombank/android/mobilebank/EmiBnVf83sNPCpyUFLAo8SPJ6HYat.java` - class

| Field | JSON | Type |
|---|---|---|
| `groupFactorsCode` | `groupFactorsCode` | `String` |
| `solution` | `solution` | `String` |
| `shortName` | `shortName` | `String` |
| `groupFactorsName` | `groupFactorsName` | `String` |
| `priority` | `priority` | `Integer` |
| `shortProblem` | `shortProblem` | `String` |
| `code` | `code` | `Integer` |
| `description` | `description` | `String` |
| `negative` | `negative` | `Boolean` |
| `priorityInGroup` | `priorityInGroup` | `Integer` |

### `emp`

`ru/gazprombank/android/mobilebank/emp.java` - class

| Field | JSON | Type |
|---|---|---|
| `value` | `value` | `String` |
| `currency` | `currency` | `String` |
| `date` | `date` | `String` |

### `EntityType`

`ru/gazprombank/mobile/bank/feature_app_search_data/data/model/serversearch/EntityType.java` - class

| Field | JSON | Type |
|---|---|---|
| `SECTION` | `SECTION` | `enum` |
| `PAYMENT` | `PAYMENT` | `enum` |
| `TRANSFER` | `TRANSFER` | `enum` |
| `HISTORY` | `HISTORY` | `enum` |
| `ALLPRODUCTS` | `ALLPRODUCTS` | `enum` |
| `CARDS` | `CARDS` | `enum` |
| `DEPOSITS` | `DEPOSITS` | `enum` |
| `ACCOUNTS` | `ACCOUNTS` | `enum` |
| `CREDITS` | `CREDITS` | `enum` |
| `DFA` | `DFA` | `enum` |

### `Entry`

`okhttp3/internal/cache/DiskLruCache.java` - class

| Field | JSON | Type |
|---|---|---|
| `cleanFiles` | `cleanFiles` | `List<File>` |
| `currentEditor` | `currentEditor` | `Editor` |
| `dirtyFiles` | `dirtyFiles` | `List<File>` |
| `key` | `key` | `String` |
| `lengths` | `lengths` | `long[]` |
| `lockingSourceCount` | `lockingSourceCount` | `int` |
| `readable` | `readable` | `boolean` |
| `sequenceNumber` | `sequenceNumber` | `long` |
| `zombie` | `zombie` | `boolean` |

### `EntrySet`

`com/google/gson/internal/LinkedTreeMap.java` - class

| Field | JSON | Type |
|---|---|---|

### `eof`

`ru/gazprombank/android/mobilebank/eof.java` - class

| Field | JSON | Type |
|---|---|---|
| `insuranceName` | `insuranceName` | `String` |
| `status` | `status` | `String` |
| `prompt` | `prompt` | `String` |
| `endDate` | `endDate` | `String` |
| `kinds` | `kinds` | `List<String>` |
| `companyName` | `companyName` | `String` |
| `number` | `number` | `String` |

### `ePT1m86jLS2BWXXkmrS`

`ru/gazprombank/android/mobilebank/ePT1m86jLS2BWXXkmrS.java` - class

| Field | JSON | Type |
|---|---|---|
| `geoRestrictions` | `geoRestrictions` | `List<kv6>` |
| `threeDsRestriction` | `3dsRestrictions` | `h2f0` |

### `EPXvIYGroK6`

`ru/gazprombank/android/mobilebank/EPXvIYGroK6.java` - class

| Field | JSON | Type |
|---|---|---|
| `counter` | `counter` | `String` |
| `subtitle` | `subtitle` | `String` |

### `eq40`

`ru/gazprombank/android/mobilebank/eq40.java` - class

| Field | JSON | Type |
|---|---|---|
| `defaultSumWithInsurance` | `defaultSumWithInsurance` | `int` |
| `additionalServices` | `additionalServices` | `List<nkoii8PHh6wJoBjLF8>` |
| `defaultInsuranceState` | `defaultInsuranceState` | `boolean` |
| `insuranceRealEstateRate` | `insuranceRealEstateRate` | `double` |
| `defaultTerm` | `defaultTerm` | `int` |
| `sliderRealEstateStep` | `sliderRealEstateStep` | `int` |
| `sliderTermStep` | `sliderTermStep` | `int` |
| `ratePoints` | `ratePoints` | `List<yi40>` |
| `defaultSumWithoutInsurance` | `defaultSumWithoutInsurance` | `int` |
| `maxLTV` | `maxLTV` | `int` |
| `insuranceRightBorder` | `insuranceRightBorder` | `int` |
| `insurance` | `insurance` | `gpf` |
| `minLTV` | `minLTV` | `int` |
| `tariffUrl` | `tariffUrl` | `String` |
| `defaultRealEstate` | `defaultRealEstate` | `int` |
| `sliderSumStep` | `sliderSumStep` | `int` |

### `eq966PsbbtP9xp`

`ru/gazprombank/android/mobilebank/eq966PsbbtP9xp.java` - class

| Field | JSON | Type |
|---|---|---|
| `subscriberId` | `subscriberId` | `String` |

### `Error`

`ru/gazprombank/mobile/bank/core_network/model/baseresponse/Error.java` - class

| Field | JSON | Type |
|---|---|---|
| `bottomButton` | `bottomButton` | `ErrorButtonResponse` |
| `code` | `code` | `String` |
| `displayMessage` | `displayMessage` | `String` |
| `displayMessageHeader` | `displayMessageHeader` | `String` |
| `iconType` | `iconType` | `String` |
| `id` | `id` | `String` |
| `linkButton` | `linkButton` | `ErrorButtonResponse` |
| `mainButton` | `mainButton` | `ErrorButtonResponse` |
| `message` | `message` | `String` |
| `systemId` | `systemId` | `String` |

### `ErrorButtonResponse`

`ru/gazprombank/mobile/bank/core_network/model/baseresponse/ErrorButtonResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `route` | `route` | `String` |
| `text` | `buttonText` | `String` |

### `ErrorCode`

`okhttp3/internal/http2/ErrorCode.java` - enum

| Field | JSON | Type |
|---|---|---|

### `esd0`

`ru/gazprombank/android/mobilebank/esd0.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `value` | `value` | `String` |

### `esN0YY3AaIrzMJIpgM09rvem`

`ru/gazprombank/android/mobilebank/esN0YY3AaIrzMJIpgM09rvem.java` - class

| Field | JSON | Type |
|---|---|---|
| `screen` | `screen` | `ScreenModel` |

### `etc0`

`ru/gazprombank/android/mobilebank/etc0.java` - class

| Field | JSON | Type |
|---|---|---|
| `settings` | `settings` | `mw90` |
| `subscriptionPartners` | `subscriptionPartners` | `List<jtc0>` |
| `cardBenefits` | `cardBenefits` | `List<GVIWBggpEuqo>` |
| `subscriptionTabBanners` | `subscriptionTabBanners` | `List<ttc0>` |
| `subscriptionPrograms` | `subscriptionPrograms` | `List<ntc0>` |
| `productCategories` | `productCategories` | `List<pr00>` |

### `etg`

`ru/gazprombank/android/mobilebank/etg.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `color` | `color` | `String` |
| `nboReaction` | `nboReaction` | `z8o` |
| `videoUrl` | `videoURL` | `String` |
| `bannerImage` | `bannerImage` | `String` |
| `colorDescription` | `colorDescription` | `String` |
| `title` | `title` | `String` |
| `disclaimer` | `disclaimer` | `l0` |
| `isSeparated` | `isSeparated` | `Boolean` |
| `advBadge` | `advBadge` | `AdvBadge` |
| `action` | `action` | `TapeItemActionModel` |
| `date` | `date` | `String` |
| `colorTitle` | `colorTitle` | `String` |
| `description` | `description` | `String` |

### `EtHFAPiMzqTXP4jgBvAnTjfEAQb`

`ru/gazprombank/android/mobilebank/EtHFAPiMzqTXP4jgBvAnTjfEAQb.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `value` | `value` | `String` |

### `etp`

`ru/gazprombank/android/mobilebank/etp.java` - class

| Field | JSON | Type |
|---|---|---|
| `meta` | `meta` | `MetaChannelInfo` |
| `data` | `data` | `dtp` |

### `euaS3DVA4sji5Stg`

`ru/gazprombank/android/mobilebank/euaS3DVA4sji5Stg.java` - class

| Field | JSON | Type |
|---|---|---|
| `deviceId` | `deviceId` | `String` |
| `status` | `status` | `String` |
| `changeDeliveryStatus` | `changeDeliveryStatus` | `String` |

### `eum`

`ru/gazprombank/android/mobilebank/eum.java` - class

| Field | JSON | Type |
|---|---|---|
| `screenInfo` | `screenInfo` | `fum` |
| `contract` | `contract` | `wtm` |
| `beneficiary` | `beneficiary` | `rtm` |

### `EventListener`

`okhttp3/EventListener.java` - class

| Field | JSON | Type |
|---|---|---|

### `evf`

`ru/gazprombank/android/mobilebank/evf.java` - class

| Field | JSON | Type |
|---|---|---|
| `startDay` | `startDay` | `Integer` |
| `tariff` | `tariff` | `BigDecimal` |
| `endDay` | `endDay` | `Integer` |
| `startSum` | `startSum` | `BigDecimal` |
| `endSum` | `endSum` | `BigDecimal` |

### `evg0`

`ru/gazprombank/android/mobilebank/evg0.java` - class

| Field | JSON | Type |
|---|---|---|
| `uuid` | `uuid` | `String` |
| `descriptionStyle` | `descriptionStyle` | `String` |
| `description` | `description` | `String` |
| `titleStyle` | `titleStyle` | `String` |
| `title` | `title` | `String` |
| `productCode` | `productCode` | `String` |
| `label` | `label` | `BannerLabel` |
| `bannerImage` | `bannerImage` | `String` |
| `action` | `action` | `BannerAction` |
| `backgroundStyle` | `backgroundStyle` | `String` |
| `bannerType` | `bannerType` | `BannerType` |
| `imagePosition` | `imagePosition` | `BannerImagePositionType` |

### `evo`

`ru/gazprombank/android/mobilebank/evo.java` - class

| Field | JSON | Type |
|---|---|---|
| `scenarioId` | `scenarioId` | `String` |
| `accessKey` | `accessKey` | `String` |

### `evUXziu2XyMKNhLDzB9tXSkWu`

`ru/gazprombank/android/mobilebank/evUXziu2XyMKNhLDzB9tXSkWu.java` - class

| Field | JSON | Type |
|---|---|---|
| `selected` | `selected` | `List<nk80>` |
| `selectable` | `selectable` | `List<dk80>` |
| `unselectable` | `unselectable` | `List<rrh0>` |

### `ew6`

`ru/gazprombank/android/mobilebank/ew6.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `String` |
| `defaultCurrency` | `defaultCurrency` | `String` |
| `currencies` | `currencies` | `List<fw6>` |

### `ew60`

`ru/gazprombank/android/mobilebank/ew60.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `description` | `description` | `String` |

### `eWv4vgjfrxTyY3ibnx80hyfbR2`

`ru/gazprombank/android/mobilebank/eWv4vgjfrxTyY3ibnx80hyfbR2.java` - class

| Field | JSON | Type |
|---|---|---|
| `promoItems` | `promoItems` | `List<Z0iUUmN4dZ94N>` |
| `fullListButtonLabel` | `fullListButtonLabel` | `String` |
| `fullList` | `fullList` | `List<plnZa9PxF9uR7sn>` |

### `ex70`

`ru/gazprombank/android/mobilebank/ex70.java` - class

| Field | JSON | Type |
|---|---|---|
| `data` | `data` | `n2f` |
| `meta` | `meta` | `MetaChannelInfo` |

### `Exchange`

`okhttp3/internal/connection/Exchange.java` - class

| Field | JSON | Type |
|---|---|---|
| `call` | `call` | `RealCall` |
| `codec` | `codec` | `ExchangeCodec` |
| `connection` | `connection` | `RealConnection` |
| `eventListener` | `eventListener` | `EventListener` |
| `finder` | `finder` | `ExchangeFinder` |
| `hasFailure` | `hasFailure` | `boolean` |
| `isDuplex` | `isDuplex` | `boolean` |

### `ExchangeCodec`

`okhttp3/internal/http/ExchangeCodec.java` - interface

| Field | JSON | Type |
|---|---|---|

### `ExchangeFinder`

`okhttp3/internal/connection/ExchangeFinder.java` - class

| Field | JSON | Type |
|---|---|---|
| `address` | `address` | `Address` |
| `call` | `call` | `RealCall` |
| `connectionPool` | `connectionPool` | `RealConnectionPool` |
| `connectionShutdownCount` | `connectionShutdownCount` | `int` |
| `eventListener` | `eventListener` | `EventListener` |
| `nextRouteToTry` | `nextRouteToTry` | `Route` |
| `otherFailureCount` | `otherFailureCount` | `int` |
| `refusedStreamCount` | `refusedStreamCount` | `int` |
| `routeSelection` | `routeSelection` | `RouteSelector.Selection` |
| `routeSelector` | `routeSelector` | `RouteSelector` |

### `Excluder`

`com/google/gson/internal/Excluder.java` - class

| Field | JSON | Type |
|---|---|---|
| `deserializationStrategies` | `deserializationStrategies` | `List<ExclusionStrategy>` |
| `requireExpose` | `requireExpose` | `boolean` |
| `serializationStrategies` | `serializationStrategies` | `List<ExclusionStrategy>` |
| `version` | `version` | `double` |
| `modifiers` | `modifiers` | `int` |
| `serializeInnerClasses` | `serializeInnerClasses` | `boolean` |

### `ExclusionStrategy`

`com/google/gson/ExclusionStrategy.java` - interface

| Field | JSON | Type |
|---|---|---|

### `ExecuteNative`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/ExecuteNative.java` - class

| Field | JSON | Type |
|---|---|---|
| `babyButtons` | `babyButtons` | `List<BabyButton>` |
| `balanceChange` | `payment.balance` | `BalanceChange` |
| `bannerNbo` | `payment.self.transfer.nbo.request` | `NboRequestData` |
| `bannerSourceData` | `sourceBanner` | `BannerSourceData` |
| `confirm` | `confirm` | `Value` |
| `defaultBank` | `setDefaultBank` | `DefaultBank` |
| `description` | `static.description` | `Value` |
| `errorCode` | `errorCode` | `Value` |
| `headerAgreement` | `headerAgreement` | `Value` |
| `headerPayment` | `headerPayment` | `Value` |
| `noteAgreement` | `noteAgreement` | `Value` |
| `popupConfirmation` | `popUpConfirmation` | `PopupData` |
| `popupDeny` | `popUpDeny` | `PopupData` |
| `printAccountReceipt` | `printAccountReceipt` | `PrintReceipt` |
| `printCardReceipt` | `printCardReceipt` | `PrintReceipt` |
| `regularTopUpBanner` | `topupregularly` | `TopUpBanner` |
| `staticAmount` | `static.amount` | `Value` |
| `staticText` | `static.text` | `Value` |
| `statusText` | `status.text` | `StatusText` |

### `ExecuteOneStepResponseData`

`ru/gazprombank/mobile/bank/transfer_core_api/model/ExecuteOneStepResponseData.java` - class

| Field | JSON | Type |
|---|---|---|
| `screen` | `screen` | `ScreenModel` |
| `native` | `native` | `ExecuteNative` |
| `orderId` | `orderId` | `String` |

### `ExecuteRequestData`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/request/ExecuteRequestData.java` - class

| Field | JSON | Type |
|---|---|---|
| `clientContext` | `clientContext` | `ClientContext` |
| `command` | `command` | `Command` |
| `orderId` | `orderId` | `String` |
| `screenId` | `screenId` | `String` |
| `screenStage` | `screenStage` | `String` |
| `values` | `values` | `List<IValue>` |

### `ExecuteResponseData`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/ExecuteResponseData.java` - class

| Field | JSON | Type |
|---|---|---|
| `native` | `native` | `ExecuteNative` |
| `screen` | `screen` | `ScreenModel` |

### `ExGratia`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus_base/data/model/TariffInfoResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `startDate` | `startDate` | `String` |
| `connectionType` | `connectionType` | `ConnectionType` |
| `obpoCode` | `obpoCode` | `String` |
| `endDate` | `endDate` | `String` |
| `exGratiaType` | `type` | `ExGratiaType` |
| `level` | `level` | `String` |

### `ExGratiaType`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus_base/data/model/TariffInfoResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `LPR` | `LPR` | `enum` |
| `OBPO` | `OBPO` | `enum` |
| `DLS` | `DLS` | `enum` |
| `UNKNOWN` | `UNKNOWN` | `enum` |

### `ExmvfXORybG4LqstI`

`ru/gazprombank/android/mobilebank/ExmvfXORybG4LqstI.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `chips` | `chips` | `List<oRg86CCfeUwdbF851DbW8yEul5vYu>` |
| `commissions` | `commissions` | `List<EFiLW8va0ZH>` |

### `ExtId`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/ExtId.java` - class

| Field | JSON | Type |
|---|---|---|
| `loadErrors` | `loadErrors` | `List<MessageError>` |
| `productEntries` | `productEntries` | `List<ProductData>` |
| `value` | `value` | `String` |

### `ExtIdRequestData`

`ru/gazprombank/mobile/bank/core_network/model/baserequest/ExtIdRequestData.java` - class

| Field | JSON | Type |
|---|---|---|
| `extId` | `extId` | `String` |

### `ey20`

`ru/gazprombank/android/mobilebank/ey20.java` - class

| Field | JSON | Type |
|---|---|---|
| `image` | `image` | `String` |
| `actionSubmit` | `actionSubmit` | `String` |
| `finalScreen` | `finalScreen` | `e65` |
| `promotionPeriod` | `promotionPeriod` | `String` |
| `consentCell` | `consentCell` | `VrlIofeirdeimCv` |
| `banner` | `banner` | `DpjKl66ez4HnJt2KFEodoeKrBLH` |
| `analyticsPrefix` | `analyticsPrefix` | `String` |
| `promotionEndDate` | `promotionEndDate` | `String` |
| `actionCondition` | `actionCondition` | `String` |
| `additionalConsent` | `additionalConsent` | `String` |
| `category` | `category` | `TJGWrQZPrXjcxGodoTYTbT3B3iG` |
| `steps` | `steps` | `b4c0` |
| `conditionUrl` | `conditionUrl` | `String` |
| `mainTitle` | `mainTitle` | `String` |
| `mainSubTitle` | `mainSubTitle` | `String` |

### `ey6`

`ru/gazprombank/android/mobilebank/ey6.java` - class

| Field | JSON | Type |
|---|---|---|
| `value` | `value` | `String` |
| `period` | `period` | `Integer` |
| `periodType` | `periodType` | `String` |
| `date` | `date` | `String` |

### `ey90`

`ru/gazprombank/android/mobilebank/ey90.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `description` | `description` | `String` |

### `Eyg9l6mzoQNEkQk5y4JsD`

`ru/gazprombank/android/mobilebank/Eyg9l6mzoQNEkQk5y4JsD.java` - class

| Field | JSON | Type |
|---|---|---|
| `anchor` | `anchor` | `String` |
| `content` | `content` | `String` |
| `type` | `type` | `CreditRatingPromoLinkActionType` |

### `eym`

`ru/gazprombank/android/mobilebank/eym.java` - class

| Field | JSON | Type |
|---|---|---|
| `kind` | `kind` | `String` |
| `type` | `type` | `String` |
| `declarationPoints` | `declarationPoints` | `List<rym>` |

### `eZ7Hp9wSLVJGesPhyOXcXMqOaB`

`ru/gazprombank/android/mobilebank/eZ7Hp9wSLVJGesPhyOXcXMqOaB.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `description` | `description` | `String` |

### `EZlJhiRgBBF6lZk9sJhWKU6`

`ru/gazprombank/android/mobilebank/EZlJhiRgBBF6lZk9sJhWKU6.java` - class

| Field | JSON | Type |
|---|---|---|
| `cardSettings` | `cardSettings` | `gPSX3oJC8wTeOQRgIS` |

### `f07`

`ru/gazprombank/android/mobilebank/f07.java` - class

| Field | JSON | Type |
|---|---|---|
| `scenario` | `scenario` | `ids` |
| `icon` | `icon` | `String` |

### `f0u`

`ru/gazprombank/android/mobilebank/f0u.java` - class

| Field | JSON | Type |
|---|---|---|
| `typePaper` | `typePaper` | `String` |
| `currencyRestName` | `currencyRestName` | `String` |
| `currencyRest` | `currencyRest` | `String` |
| `priceOfOne` | `priceOfOne` | `String` |
| `amount` | `amount` | `double` |
| `typeBalance` | `typeBalance` | `String` |
| `currency` | `currency` | `String` |
| `rubRest` | `rubRest` | `String` |
| `name` | `name` | `String` |
| `icon` | `icon` | `yhe` |

### `f17`

`ru/gazprombank/android/mobilebank/f17.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `GetTransfersSettingsResponseAgreementActionElementType` |
| `label` | `label` | `String` |
| `params` | `params` | `g17` |
| `order` | `order` | `Integer` |
| `disabled` | `disabled` | `Boolean` |
| `visible` | `visible` | `Boolean` |

### `f2`

`ru/gazprombank/android/mobilebank/f2.java` - class

| Field | JSON | Type |
|---|---|---|
| `titleRate` | `titleRate` | `String` |
| `titleSum` | `titleSum` | `String` |
| `titleEmpty` | `titleEmpty` | `String` |
| `ratePoints` | `ratePoints` | `List<ygf>` |

### `f2MISPOw3PqUHnhJcCMjT5qfb`

`ru/gazprombank/android/mobilebank/f2MISPOw3PqUHnhJcCMjT5qfb.java` - class

| Field | JSON | Type |
|---|---|---|
| `text` | `text` | `String` |

### `f360`

`ru/gazprombank/android/mobilebank/f360.java` - class

| Field | JSON | Type |
|---|---|---|
| `orderId` | `orderId` | `String` |
| `strategy` | `strategy` | `String` |
| `lag` | `lag` | `String` |

### `f370`

`ru/gazprombank/android/mobilebank/f370.java` - class

| Field | JSON | Type |
|---|---|---|
| `screenBlocks` | `screenBlocks` | `List<sg70>` |

### `f39HgWIKsE891bxcxGjsh97`

`ru/gazprombank/android/mobilebank/f39HgWIKsE891bxcxGjsh97.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `displayName` | `displayName` | `String` |

### `f3LQb0FZrbl0Rlb1oX1zpKf2RS`

`ru/gazprombank/android/mobilebank/f3LQb0FZrbl0Rlb1oX1zpKf2RS.java` - class

| Field | JSON | Type |
|---|---|---|
| `number` | `number` | `String` |
| `debtPercentAmount` | `debtPercentAmount` | `zmkTOpLAyUM` |
| `debtAmount` | `debtAmount` | `zmkTOpLAyUM` |
| `amount` | `amount` | `zmkTOpLAyUM` |
| `outcomingDebtAmount` | `outcomingDebtAmount` | `zmkTOpLAyUM` |
| `monthsRemain` | `monthsRemain` | `Integer` |
| `insuranceAmount` | `insuranceAmount` | `zmkTOpLAyUM` |
| `date` | `date` | `String` |
| `incomingDebtAmount` | `incomingDebtAmount` | `zmkTOpLAyUM` |

### `f4g`

`ru/gazprombank/android/mobilebank/f4g.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `Integer` |
| `tape` | `tapes` | `List<a6e0>` |
| `banners` | `categories` | `List<CategoryModel>` |
| `settings` | `settings` | `qv90` |
| `location` | `location` | `List<String>` |
| `version` | `version` | `Integer` |
| `zone` | `zone` | `String` |
| `channel` | `channel` | `String` |

### `f50OKqORplkhmE`

`ru/gazprombank/android/mobilebank/f50OKqORplkhmE.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `displayName` | `displayName` | `String` |

### `f59hkZDX1aP6`

`ru/gazprombank/android/mobilebank/f59hkZDX1aP6.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `infoTitle` | `informationTitle` | `String` |
| `infoIconUrl` | `informationIcon` | `String` |
| `changeTime` | `changeTime` | `SNz6QSl5U1NiHtpWQoiKYG66kEFT` |
| `description` | `description` | `String` |
| `buttonChangeTime` | `buttonChangeTime` | `Nz44dO3MC4Xv` |
| `buttonChangeDate` | `buttonChangeDate` | `uvd80cFgUee2p7o` |

### `f7c0`

`ru/gazprombank/android/mobilebank/f7c0.java` - class

| Field | JSON | Type |
|---|---|---|
| `introslidesBlock` | `introslidesBlock` | `t4g` |
| `servicesBlock` | `servicesBlock` | `rl90` |
| `channel` | `channel` | `String` |
| `benefitBlock` | `benefitBlock` | `qI7uXl3okp6` |
| `settings` | `settings` | `ov90` |
| `partnerPromotionsBlock` | `partnerPromotionsBlock` | `yiu` |
| `introBannerBlock` | `introBannerBlock` | `d3g` |
| `productCategories` | `productCategories` | `List<as00>` |
| `travelsBlock` | `travelsBlock` | `zvg0` |
| `productBanners` | `productBanners` | `List<ProductBannerModel>` |
| `location` | `location` | `String` |
| `bankOffersBlock` | `bankOffersBlock` | `VDnHf84uBege2` |
| `faq` | `faq` | `List<ug4>` |
| `faqBlock` | `faqBlock` | `bf4` |
| `productCategoriesBlock` | `productCategoriesBlock` | `ar00` |
| `titleBlock` | `titleBlock` | `ubf0` |
| `version` | `version` | `Integer` |
| `productBannersBlock` | `productBannersBlock` | `jh00` |
| `storiesBlock` | `storiesBlock` | `ffc0` |
| `introBanner` | `introBanner` | `c3g` |
| `universalCardBlock` | `universalCardBlock` | `ljh0` |
| `zone` | `zone` | `String` |
| `fireBenefits` | `fireBenefits` | `List<Object>` |
| `additionalProductsBlock` | `additionalProductsBlock` | `nG5USXyIE1oErWbpNt3AX` |
| `id` | `id` | `Integer` |
| `cellBlock` | `cellBlock` | `NIrqdZk5OJIWsRsKp9eo` |

### `f7g`

`ru/gazprombank/android/mobilebank/f7g.java` - class

| Field | JSON | Type |
|---|---|---|
| `zone` | `zone` | `String` |
| `categories` | `categories` | `List<IntroSlidesCategory>` |
| `settings` | `settings` | `d7g` |
| `channel` | `channel` | `String` |
| `location` | `location` | `String` |
| `customerSegment` | `customerSegment` | `String` |

### `f9a0`

`ru/gazprombank/android/mobilebank/f9a0.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `bestAmount` | `bestAmount` | `Double` |
| `comboBestConditions` | `comboDepositsItems` | `Tuy3hbkQOaauAqJgfabow4` |
| `bestTermMonth` | `bestTermMonth` | `Integer` |
| `bestCapitalization` | `bestCapitalization` | `Boolean` |
| `bestTermSelectorKey` | `bestTermSelectorKey` | `String` |

### `f9NJEHkN0aN`

`ru/gazprombank/android/mobilebank/f9NJEHkN0aN.java` - class

| Field | JSON | Type |
|---|---|---|
| `offerNameStyle` | `offerNameStyle` | `String` |
| `info` | `channelAdditionalInfo` | `sJZAY15P3ZpovH6yaM` |
| `description` | `description` | `String` |
| `priority` | `priority` | `String` |
| `offerName` | `offerName` | `String` |
| `descriptionStyle` | `descriptionStyle` | `String` |
| `product` | `product` | `Zrfra1t6iUDdZ6tWkaNI` |
| `advBadge` | `advBadge` | `Hxp7cgpylxLOkTXDOpqpVUo71` |
| `action` | `actionButton` | `CrUrKONv14urtbMVhC` |
| `contactId` | `contactId` | `String` |
| `offerId` | `offerId` | `String` |

### `fa10`

`ru/gazprombank/android/mobilebank/fa10.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `productId` | `String` |
| `name` | `productName` | `String` |

### `faa0`

`ru/gazprombank/android/mobilebank/faa0.java` - class

| Field | JSON | Type |
|---|---|---|
| `key` | `key` | `String` |
| `value` | `value` | `String` |

### `Factory`

`okhttp3/WebSocket.java` - interface

| Field | JSON | Type |
|---|---|---|

### `faQf2wnzp7Tp07hTCkaGYuLY8D`

`ru/gazprombank/android/mobilebank/faQf2wnzp7Tp07hTCkaGYuLY8D.java` - class

| Field | JSON | Type |
|---|---|---|
| `authToken` | `code` | `String` |
| `accessType` | `accessType` | `String` |
| `grantType` | `grantType` | `String` |
| `deviceName` | `deviceName` | `String` |
| `deviceModel` | `deviceModel` | `String` |

### `fba0`

`ru/gazprombank/android/mobilebank/fba0.java` - class

| Field | JSON | Type |
|---|---|---|
| `commonInfo` | `commonInfo` | `r9a0` |
| `header` | `header` | `gaa0` |
| `body` | `body` | `haa0` |

### `fce0`

`ru/gazprombank/android/mobilebank/fce0.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `url` | `url` | `String` |

### `fd70`

`ru/gazprombank/android/mobilebank/fd70.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `String` |
| `id` | `id` | `String` |

### `fdv`

`ru/gazprombank/android/mobilebank/fdv.java` - class

| Field | JSON | Type |
|---|---|---|
| `paymentId` | `gppTrxId` | `String` |

### `FEHIffyO2TiYmXNMKv6l2kF`

`ru/gazprombank/android/mobilebank/FEHIffyO2TiYmXNMKv6l2kF.java` - class

| Field | JSON | Type |
|---|---|---|
| `preapprovedId` | `preapprovedId` | `String` |
| `segmentSubtypeCode` | `segmentSubtypeCode` | `String` |
| `scenarioId` | `scenarioId` | `String` |
| `addService` | `addService` | `Boolean` |

### `ff20`

`ru/gazprombank/android/mobilebank/ff20.java` - class

| Field | JSON | Type |
|---|---|---|
| `displayName` | `displayName` | `String` |
| `items` | `items` | `List<gf20>` |

### `ffc0`

`ru/gazprombank/android/mobilebank/ffc0.java` - class

| Field | JSON | Type |
|---|---|---|
| `uuid` | `uuid` | `String` |
| `location` | `location` | `String` |
| `title` | `title` | `String` |
| `titleStyle` | `titleStyle` | `String` |
| `backgroundStyle` | `backgroundStyle` | `String` |

### `fg00`

`ru/gazprombank/android/mobilebank/fg00.java` - class

| Field | JSON | Type |
|---|---|---|
| `charCode` | `charCode` | `String` |
| `numCode` | `numCode` | `String` |
| `value` | `value` | `double` |

### `fgHFswffkfQQCXKgA`

`ru/gazprombank/android/mobilebank/fgHFswffkfQQCXKgA.java` - class

| Field | JSON | Type |
|---|---|---|
| `total` | `total` | `double` |
| `action` | `action` | `List<Object>` |
| `assets` | `assets` | `List<r09tTUFG8usuVv7wofE4yAgAwgi7D>` |
| `orders` | `orders` | `List<iKbfELeGadaIRJBQ841UXGAL>` |
| `ordersTotal` | `ordersTotal` | `Double` |
| `name` | `name` | `String` |
| `currency` | `currency` | `String` |
| `statusClient` | `statusClient` | `f39HgWIKsE891bxcxGjsh97` |

### `fgr`

`ru/gazprombank/android/mobilebank/fgr.java` - class

| Field | JSON | Type |
|---|---|---|
| `operationExtId` | `operationExtId` | `String` |
| `amount` | `amount` | `zmkTOpLAyUM` |
| `isSbp` | `isSbp` | `Boolean` |
| `operationDate` | `operationDate` | `String` |
| `direction` | `direction` | `String` |
| `code` | `code` | `String` |
| `authTimestamp` | `authTimestamp` | `long` |
| `icon` | `icon` | `z5r` |
| `title` | `title` | `String` |
| `purpose` | `purpose` | `String` |
| `status` | `status` | `z9r` |
| `subtitle` | `subTitle` | `String` |
| `accountId` | `accountId` | `String` |
| `bankCode` | `bankCode` | `String` |

### `FhgKSCIwnd5aS`

`ru/gazprombank/android/mobilebank/FhgKSCIwnd5aS.java` - class

| Field | JSON | Type |
|---|---|---|
| `virtualNum` | `virtualNum` | `String` |
| `cardDetail` | `cardDetail` | `kdSPvyxtDjey2NQGkh0z8azfEoTC` |
| `paidAmount` | `paidAmount` | `oxt` |
| `payDateInfo` | `payDateInfo` | `String` |
| `extId` | `extId` | `String` |
| `communicationPacket` | `communicationPacket` | `rHnQjGrGsLRANIJz7T4` |
| `payDate` | `payDate` | `String` |

### `fhh0`

`ru/gazprombank/android/mobilebank/fhh0.java` - class

| Field | JSON | Type |
|---|---|---|
| `content` | `content` | `CrUrKONv14urtbMVhC` |
| `templateId` | `templateId` | `String` |

### `FhQB3gHl4m6ddJCev0p`

`ru/gazprombank/android/mobilebank/FhQB3gHl4m6ddJCev0p.java` - class

| Field | JSON | Type |
|---|---|---|
| `isSpecial` | `isSpecial` | `Boolean` |

### `fhw`

`ru/gazprombank/android/mobilebank/fhw.java` - class

| Field | JSON | Type |
|---|---|---|
| `headerName` | `headerName` | `String` |
| `totalAmount` | `totalAmount` | `zmkTOpLAyUM` |
| `categoryInfo` | `categoryInfo` | `ghw` |
| `dashboard` | `dashboard` | `hhw` |

### `FieldNamingStrategy`

`com/google/gson/FieldNamingStrategy.java` - interface

| Field | JSON | Type |
|---|---|---|

### `FiId`

`ru/gazprombank/mobile/bank/digital_ruble/feature_accept_docs/data/FiId.java` - class

| Field | JSON | Type |
|---|---|---|
| `value` | `value` | `String` |

### `File`

`ru/gazprombank/mobile/bank/generator/compose/view/file_uploader_entry/FileUploaderEntryViewState.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `fileSize` | `fileSize` | `String` |
| `type` | `type` | `ItemType` |
| `state` | `state` | `ItemState` |
| `defaultImage` | `defaultImage` | `Drawable` |
| `title` | `title` | `CharSequence` |
| `errorMessage` | `errorMessage` | `CharSequence` |
| `preview` | `preview` | `ru.gazprombank.mobile.compose.component.base.utils.CrUrKONv14urtbMVhC` |

### `FileExtension`

`ru/gazprombank/mobile/bank/feature_private_service_package/data/model/ItemLeftPartResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `PDF` | `pdf` | `enum` |

### `FileSystem`

`okhttp3/internal/io/FileSystem.java` - interface

| Field | JSON | Type |
|---|---|---|

### `fim`

`ru/gazprombank/android/mobilebank/fim.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `subtitle` | `subtitle` | `String` |
| `info` | `info` | `String` |

### `Finish`

`ru/gazprombank/mobile/bank/core_network/model/Finish.java` - class

| Field | JSON | Type |
|---|---|---|
| `relatedInfo` | `relatedInfo` | `RelatedInfo` |

### `FinishedAutoTranListRequestData`

`ru/gazprombank/mobile/bank/digital_ruble/feature_autotransaction/data/model/FinishedAutoTranListRequestData.java` - class

| Field | JSON | Type |
|---|---|---|
| `period` | `period` | `Period` |

### `FinishedAutoTranResponse`

`ru/gazprombank/mobile/bank/digital_ruble/feature_autotransaction/data/model/FinishedAutoTranResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `setList` | `setList` | `List<Item>` |

### `fir`

`ru/gazprombank/android/mobilebank/fir.java` - class

| Field | JSON | Type |
|---|---|---|
| `categoryId` | `categoryId` | `String` |

### `fJJ8dfLuJjnxpQrzm5kuDCE7Umb`

`ru/gazprombank/android/mobilebank/fJJ8dfLuJjnxpQrzm5kuDCE7Umb.java` - class

| Field | JSON | Type |
|---|---|---|
| `charges` | `charges` | `List<Charge>` |
| `documents` | `documents` | `List<Document>` |

### `fjwcIDSAhfxAiKoMxKlYFpgW`

`ru/gazprombank/android/mobilebank/fjwcIDSAhfxAiKoMxKlYFpgW.java` - class

| Field | JSON | Type |
|---|---|---|
| `dfaId` | `dfaId` | `String` |

### `fjx`

`ru/gazprombank/android/mobilebank/fjx.java` - class

| Field | JSON | Type |
|---|---|---|
| `filter` | `filter` | `nix` |

### `fk90`

`ru/gazprombank/android/mobilebank/fk90.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `name` | `name` | `String` |

### `fkh0`

`ru/gazprombank/android/mobilebank/fkh0.java` - class

| Field | JSON | Type |
|---|---|---|
| `data` | `data` | `JsonObject` |
| `meta` | `meta` | `MetaChannelInfo` |

### `flm`

`ru/gazprombank/android/mobilebank/flm.java` - class

| Field | JSON | Type |
|---|---|---|
| `suggestions` | `suggestions` | `List<glm>` |

### `fm4`

`ru/gazprombank/android/mobilebank/fm4.java` - class

| Field | JSON | Type |
|---|---|---|
| `popUpFreezeControlOnNbo` | `popUpFreezeControlOnNBO` | `boolean` |

### `fo0`

`ru/gazprombank/android/mobilebank/fo0.java` - class

| Field | JSON | Type |
|---|---|---|
| `meta` | `meta` | `lol` |
| `data` | `data` | `SL8c6F1dGT9PZ34tkmcjWZx2uCF2` |

### `FormattingStyle`

`com/google/gson/FormattingStyle.java` - class

| Field | JSON | Type |
|---|---|---|
| `indent` | `indent` | `String` |
| `newline` | `newline` | `String` |
| `spaceAfterSeparators` | `spaceAfterSeparators` | `boolean` |

### `FormValid`

`ru/gazprombank/mobile/bank/core_network/model/baseresponse/FormValid.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `field` | `field` | `String` |
| `message` | `message` | `String` |
| `params` | `params` | `List<ResponseParams>` |
| `severity` | `severity` | `String` |

### `FQ2JFU3fvTSWvFM1BKp3AAGh`

`ru/gazprombank/android/mobilebank/FQ2JFU3fvTSWvFM1BKp3AAGh.java` - class

| Field | JSON | Type |
|---|---|---|
| `extId` | `extId` | `String` |
| `reissue` | `reissue` | `q850` |

### `fr`

`ru/gazprombank/android/mobilebank/fr.java` - class

| Field | JSON | Type |
|---|---|---|
| `draft` | `draft` | `xq` |

### `FramingSink`

`okhttp3/internal/http2/Http2Stream.java` - class

| Field | JSON | Type |
|---|---|---|
| `closed` | `closed` | `boolean` |
| `finished` | `finished` | `boolean` |
| `sendBuffer` | `sendBuffer` | `Buffer` |
| `trailers` | `trailers` | `Headers` |

### `FramingSource`

`okhttp3/internal/http2/Http2Stream.java` - class

| Field | JSON | Type |
|---|---|---|
| `closed` | `closed` | `boolean` |
| `finished` | `finished` | `boolean` |
| `maxByteCount` | `maxByteCount` | `long` |
| `trailers` | `trailers` | `Headers` |
| `receiveBuffer` | `receiveBuffer` | `Buffer` |
| `readBuffer` | `readBuffer` | `Buffer` |

### `fs`

`ru/gazprombank/android/mobilebank/fs.java` - class

| Field | JSON | Type |
|---|---|---|
| `drafts` | `drafts` | `List<vq>` |

### `FsMBPTPxwwurO85dhQU0`

`ru/gazprombank/android/mobilebank/FsMBPTPxwwurO85dhQU0.java` - class

| Field | JSON | Type |
|---|---|---|
| `value` | `value` | `String` |

### `FsspInfo`

`ru/gazprombank/mobile/bank/feature_payment_uin_api/domain/model/FsspInfo.java` - class

| Field | JSON | Type |
|---|---|---|
| `contactSPI` | `contactSPI` | `String` |
| `initialDocument` | `initialDocument` | `String` |
| `numberIP` | `numberIP` | `String` |

### `ftdKUQVr1xEZHJt1xZ0`

`ru/gazprombank/android/mobilebank/ftdKUQVr1xEZHJt1xZ0.java` - class

| Field | JSON | Type |
|---|---|---|
| `defaultUrlShortTariff` | `defaultUrlShortTariff` | `String` |
| `gpbPlusConditionURL` | `gpbPlusConditionURL` | `String` |
| `gpbPlusTariffURL` | `gpbPlusTariffURL` | `String` |

### `ftg`

`ru/gazprombank/android/mobilebank/ftg.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `bannerImage` | `bannerImage` | `String` |

### `ftp`

`ru/gazprombank/android/mobilebank/ftp.java` - class

| Field | JSON | Type |
|---|---|---|
| `screenTitle` | `screenTitle` | `String` |
| `bottomSheets` | `bottomSheets` | `Map<String, j9a0>` |
| `bannerOffers` | `offers` | `List<f9NJEHkN0aN>` |
| `insuranceCoefficients` | `insuranceCoefficients` | `List<sjf>` |
| `insuranceTariffs` | `insuranceTariffs` | `Map<String, List<evf>>` |
| `filter` | `filter` | `y9a0` |
| `products` | `products` | `List<baa0>` |
| `product` | `product` | `baa0` |

### `fU7UGnB8OWgIGAqitOZQ`

`ru/gazprombank/android/mobilebank/nel.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `description` | `description` | `String` |
| `image` | `image` | `String` |

### `fum`

`ru/gazprombank/android/mobilebank/fum.java` - class

| Field | JSON | Type |
|---|---|---|
| `aboutEscrow` | `aboutEscrow` | `ptm` |
| `confirmation` | `confirmation` | `vtm` |
| `error` | `error` | `bum` |

### `fv90`

`ru/gazprombank/android/mobilebank/fv90.java` - class

| Field | JSON | Type |
|---|---|---|
| `settingNames` | `settingNames` | `List<String>` |

### `fw6`

`ru/gazprombank/android/mobilebank/fw6.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `displayName` | `displayName` | `String` |

### `fWhXmRNqXqb`

`ru/gazprombank/android/mobilebank/fWhXmRNqXqb.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `cardId` | `cardId` | `String` |
| `shortName` | `shortName` | `String` |
| `paySystem` | `paySystem` | `String` |
| `cardCategory` | `cardCategory` | `String` |
| `name` | `name` | `String` |
| `personificationType` | `personificationType` | `String` |
| `detailName` | `detailName` | `String` |
| `isPublished` | `isPublished` | `boolean` |

### `FXejboQiUF598`

`ru/gazprombank/android/mobilebank/FXejboQiUF598.java` - class

| Field | JSON | Type |
|---|---|---|
| `text` | `text` | `String` |
| `actionLink` | `actionLink` | `String` |
| `actionType` | `actionType` | `String` |

### `fy6`

`ru/gazprombank/android/mobilebank/fy6.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `String` |
| `displayName` | `displayName` | `String` |
| `promoTitle` | `promoTitle` | `String` |
| `eridDescription` | `eridDescription` | `String` |

### `fym`

`ru/gazprombank/android/mobilebank/fym.java` - class

| Field | JSON | Type |
|---|---|---|
| `lightUrl` | `light` | `String` |
| `darkUrl` | `dark` | `String` |

### `fzJXSPeuOQGJ5anc`

`ru/gazprombank/android/mobilebank/fzJXSPeuOQGJ5anc.java` - class

| Field | JSON | Type |
|---|---|---|
| `stage` | `stage` | `String` |
| `inputs` | `inputs` | `List<ugIyT3SnOr6n>` |

### `fzm`

`ru/gazprombank/android/mobilebank/fzm.java` - class

| Field | JSON | Type |
|---|---|---|
| `address` | `address` | `String` |
| `subject` | `subject` | `String` |
| `body` | `body` | `String` |

### `g07`

`ru/gazprombank/android/mobilebank/g07.java` - class

| Field | JSON | Type |
|---|---|---|
| `list` | `list` | `List<be70>` |

### `g0a`

`ru/gazprombank/android/mobilebank/g0a.java` - class

| Field | JSON | Type |
|---|---|---|
| `filter` | `filter` | `CrUrKONv14urtbMVhC` |
| `pagination` | `pagination` | `Hxp7cgpylxLOkTXDOpqpVUo71` |

### `g17`

`ru/gazprombank/android/mobilebank/g17.java` - class

| Field | JSON | Type |
|---|---|---|
| `scenarioId` | `scenario/id` | `String` |

### `g18UCyTETIoDJa65J95V5ugB`

`ru/gazprombank/android/mobilebank/g18UCyTETIoDJa65J95V5ugB.java` - class

| Field | JSON | Type |
|---|---|---|
| `category` | `deviceCategory` | `String` |
| `name` | `display` | `String` |
| `operatingSystemFamilyName` | `operatingSystemFamilyName` | `String` |

### `g1j`

`ru/gazprombank/android/mobilebank/g1j.java` - class

| Field | JSON | Type |
|---|---|---|
| `city` | `city` | `String` |
| `offices` | `offices` | `List<bxp>` |

### `g2`

`ru/gazprombank/android/mobilebank/g2.java` - class

| Field | JSON | Type |
|---|---|---|
| `rateDescription` | `rateDescription` | `String` |
| `amountDescription` | `amountDescription` | `String` |

### `g360`

`ru/gazprombank/android/mobilebank/g360.java` - class

| Field | JSON | Type |
|---|---|---|
| `order` | `order` | `cvKbP33zKVY2IivY8t9Pg` |

### `g3PLHw4tqERyLxwWjO26Mw`

`ru/gazprombank/android/mobilebank/g3PLHw4tqERyLxwWjO26Mw.java` - class

| Field | JSON | Type |
|---|---|---|
| `timestamp` | `timeStamp` | `Long` |
| `screenBlock` | `screenBlocks` | `List<Hxp7cgpylxLOkTXDOpqpVUo71>` |

### `g4g`

`ru/gazprombank/android/mobilebank/g4g.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `Integer` |
| `tape` | `tapes` | `List<a6e0>` |
| `banners` | `categories` | `List<CategoryModel>` |
| `settings` | `settings` | `qv90` |
| `location` | `location` | `String` |
| `version` | `version` | `Integer` |
| `zone` | `zone` | `String` |
| `channel` | `channel` | `String` |

### `g5HfkoK8wjs5Mb1U`

`ru/gazprombank/android/mobilebank/g5HfkoK8wjs5Mb1U.java` - class

| Field | JSON | Type |
|---|---|---|
| `filter` | `filter` | `CrUrKONv14urtbMVhC` |

### `g830`

`ru/gazprombank/android/mobilebank/g830.java` - class

| Field | JSON | Type |
|---|---|---|
| `qrString` | `qr` | `String` |
| `isDigitalRubleSupported` | `digitalrub` | `boolean` |

### `g9a0`

`ru/gazprombank/android/mobilebank/g9a0.java` - class

| Field | JSON | Type |
|---|---|---|
| `position` | `position` | `Integer` |
| `label` | `label` | `String` |
| `listItem` | `listItem` | `List<c9a0>` |

### `G9Hn3DjNqDbCcEyyIqAdNymlf8j5H`

`ru/gazprombank/android/mobilebank/G9Hn3DjNqDbCcEyyIqAdNymlf8j5H.java` - class

| Field | JSON | Type |
|---|---|---|
| `platforms` | `platform` | `List<kKawyjCfkp49ACnXe>` |
| `labels` | `labels` | `List<List<vdCX558ydeNdlIqg>>` |

### `gaa0`

`ru/gazprombank/android/mobilebank/gaa0.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `offerExpirationText` | `offerExpirationText` | `String` |
| `tagTextColor` | `tagTextColor` | `String` |
| `promoText` | `promoText` | `String` |
| `additionalPromoText` | `subtitle` | `String` |
| `tagText` | `tagText` | `String` |

### `gbe0`

`ru/gazprombank/android/mobilebank/gbe0.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `monthPeriod` | `monthPeriod` | `Integer` |
| `priceMeasure` | `priceMeasure` | `String` |
| `priceDiscount` | `priceDiscount` | `String` |
| `priceFullPeriod` | `priceFullPeriod` | `String` |
| `name` | `name` | `String` |
| `badge` | `badge` | `List<pae0>` |
| `description` | `description` | `String` |
| `priceFull` | `priceFull` | `String` |

### `gbu`

`ru/gazprombank/android/mobilebank/gbu.java` - class

| Field | JSON | Type |
|---|---|---|
| `key` | `key` | `String` |
| `value` | `value` | `String` |

### `gc5`

`ru/gazprombank/android/mobilebank/gc5.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `name` | `name` | `String` |

### `gc9`

`ru/gazprombank/android/mobilebank/gc9.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |

### `gdv`

`ru/gazprombank/android/mobilebank/gdv.java` - class

| Field | JSON | Type |
|---|---|---|
| `resultCode` | `resultCode` | `String` |
| `additionalReturnURL` | `additionalReturnURL` | `String` |
| `returnURL` | `returnURL` | `String` |
| `currencyCode` | `currencyCode` | `String` |
| `description` | `description` | `String` |
| `extResultCode` | `extResultCode` | `String` |
| `amountCoins` | `amountCoins` | `String` |
| `merchantName` | `merchantName` | `String` |

### `ge6zGjeLcYpFXnWEc4AYBZ`

`ru/gazprombank/android/mobilebank/ge6zGjeLcYpFXnWEc4AYBZ.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `String` |
| `includeSubscriptions` | `includeSubscriptions` | `String` |
| `ids` | `ids` | `List<String>` |

### `ge70`

`ru/gazprombank/android/mobilebank/ge70.java` - class

| Field | JSON | Type |
|---|---|---|
| `name` | `name` | `String` |
| `status` | `status` | `String` |

### `gei0`

`ru/gazprombank/android/mobilebank/gei0.java` - class

| Field | JSON | Type |
|---|---|---|
| `value` | `value` | `int` |
| `measure` | `measure` | `String` |

### `gepCRnLY8A3`

`ru/gazprombank/android/mobilebank/gepCRnLY8A3.java` - class

| Field | JSON | Type |
|---|---|---|
| `header` | `header` | `String` |
| `informer` | `informer` | `jf20` |

### `GetTransfersSettingsRequestData`

`ru/gazprombank/mobile/bank/feature_transfers_setting/data/model/GetTransfersSettingsRequestData.java` - class

| Field | JSON | Type |
|---|---|---|
| `requestFields` | `requestFields` | `List<String>` |

### `GetTransfersSettingsResponseAgreementActionElementType`

`ru/gazprombank/mobile/bank/feature_transfers_setting/data/model/GetTransfersSettingsResponseAgreementActionElementType.java` - class

| Field | JSON | Type |
|---|---|---|
| `TRANSFER_INTERNAL_OFF` | `default-agreement-gpb-transferOff` | `enum` |
| `TRANSFER_INTERNAL_ON` | `default-agreement-gpb-transferOn` | `enum` |
| `SBP_SETTINGS` | `default-agreement-sbp-settings` | `enum` |
| `TRANSFER_SBP_OFF` | `default-agreement-sbp-transferOff` | `enum` |
| `TRANSFER_SBP_ON` | `default-agreement-sbp-transferOn` | `enum` |

### `GetTransfersSettingsResponseAgreementType`

`ru/gazprombank/mobile/bank/feature_transfers_setting/data/model/GetTransfersSettingsResponseAgreementType.java` - class

| Field | JSON | Type |
|---|---|---|
| `TRANSFER_INTERNAL` | `transferInternal` | `enum` |
| `TRANSFER_SBP` | `transferSbp` | `enum` |

### `getWFUcINEgBRRiKA28`

`ru/gazprombank/android/mobilebank/getWFUcINEgBRRiKA28.java` - class

| Field | JSON | Type |
|---|---|---|
| `businessKey` | `businessKey` | `long` |
| `requestType` | `requestType` | `String` |
| `bundleCode` | `bundleCode` | `String` |
| `directionCode` | `directionCode` | `String` |
| `term` | `term` | `int` |
| `approvedOfferId` | `approvedOfferId` | `String` |
| `additionalParameter` | `additionalParameters` | `List<hdTZjQJKsdMLK6OgpvQmI7bW>` |
| `offerId` | `offerOptionId` | `String` |
| `amount` | `amount` | `int` |

### `GEyerVHliLdC5mhwZYlglu5laur57`

`ru/gazprombank/android/mobilebank/GEyerVHliLdC5mhwZYlglu5laur57.java` - class

| Field | JSON | Type |
|---|---|---|
| `creditProfileTypeCodes` | `creditProfileTypeCodes` | `List<String>` |
| `periodCreateApp` | `periodCreateApp` | `String` |
| `channelCodes` | `channelCodes` | `List<String>` |

### `gf20`

`ru/gazprombank/android/mobilebank/gf20.java` - class

| Field | JSON | Type |
|---|---|---|
| `name` | `name` | `String` |
| `description` | `description` | `String` |

### `gfs`

`ru/gazprombank/android/mobilebank/gfs.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `cost` | `cost` | `int` |

### `gg00`

`ru/gazprombank/android/mobilebank/gg00.java` - class

| Field | JSON | Type |
|---|---|---|
| `amountTotals` | `totals` | `hg00` |

### `ggd0`

`ru/gazprombank/android/mobilebank/ggd0.java` - class

| Field | JSON | Type |
|---|---|---|
| `results` | `results` | `List<Hxp7cgpylxLOkTXDOpqpVUo71>` |
| `count` | `count` | `int` |

### `GgiW9wPDVGWA0D`

`ru/gazprombank/android/mobilebank/GgiW9wPDVGWA0D.java` - class

| Field | JSON | Type |
|---|---|---|
| `information` | `information` | `K6joEgN1xZ` |

### `ggr`

`ru/gazprombank/android/mobilebank/ggr.java` - class

| Field | JSON | Type |
|---|---|---|
| `defaultCategoryName` | `defaultCategoryName` | `String` |
| `transTypeCode` | `transTypeCode` | `String` |
| `authDate` | `authDate` | `String` |
| `kindTransCode` | `kindTransCode` | `String` |
| `terminalId` | `terminalId` | `String` |
| `boutrnno` | `boutrnno` | `String` |
| `category` | `category` | `xgr` |
| `cashbackRate` | `cashbackRate` | `String` |
| `state` | `state` | `hsb0` |
| `direction` | `direction` | `String` |
| `operationName` | `operationName` | `String` |
| `operationMcc` | `operationMcc` | `String` |
| `authAmount` | `authAmount` | `zmkTOpLAyUM` |
| `isSbp` | `isSBP` | `Boolean` |
| `operationType` | `operationType` | `String` |
| `claim` | `claim` | `ojr` |
| `cashbackAmount` | `cashbackAmount` | `rgh0` |
| `extId` | `extId` | `String` |
| `isCompensation` | `isCompensation` | `Boolean` |
| `icon` | `icon` | `sgh0` |
| `purpose` | `purpose` | `String` |
| `cashbackType` | `cashbackType` | `String` |
| `extOperationId` | `extOperationId` | `String` |
| `authTimestamp` | `authTimestamp` | `long` |
| `description` | `description` | `String` |

### `ghh0`

`ru/gazprombank/android/mobilebank/ghh0.java` - class

| Field | JSON | Type |
|---|---|---|
| `isWorking` | `isWorking` | `Boolean` |
| `extId` | `extId` | `String` |
| `warnings` | `warnings` | `List<Object>` |
| `clientName` | `clientName` | `String` |
| `dsBankaIcon` | `dsBankaIcon` | `String` |
| `name` | `name` | `String` |
| `code` | `code` | `String` |
| `accountNum` | `accountNum` | `String` |
| `productImageUrl` | `productImageUrl` | `String` |
| `type` | `type` | `mhh0` |
| `icon` | `icon` | `String` |
| `currency` | `currency` | `String` |
| `design` | `design` | `String` |
| `balance` | `balance` | `List<hhh0>` |
| `state` | `state` | `lhh0` |
| `maskNum` | `maskNum` | `String` |
| `fullMaskNum` | `fullMaskNum` | `String` |

### `ghw`

`ru/gazprombank/android/mobilebank/ghw.java` - class

| Field | JSON | Type |
|---|---|---|
| `isExcluded` | `isExcluded` | `boolean` |
| `colorToken` | `colorToken` | `String` |
| `iconBackgroundId` | `iconBackgroundId` | `Long` |
| `iconId` | `iconId` | `Long` |
| `color` | `color` | `String` |

### `gim`

`ru/gazprombank/android/mobilebank/gim.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `subtitle` | `subtitle` | `String` |
| `info` | `info` | `String` |

### `giokf9pMDoMP61F5iAFcyUoihjCf`

`ru/gazprombank/android/mobilebank/u07.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `appAssessment` | `appAssessment` | `Hxp7cgpylxLOkTXDOpqpVUo71` |
| `hasSameSession` | `hasSameSession` | `Boolean` |
| `isDeclined` | `isDeclined` | `Boolean` |
| `endDate` | `endDate` | `Long` |
| `name` | `name` | `String` |
| `blocks` | `blocks` | `List<sJZAY15P3ZpovH6yaM>` |
| `startDate` | `startDate` | `Long` |

### `gis`

`ru/gazprombank/android/mobilebank/gis.java` - class

| Field | JSON | Type |
|---|---|---|
| `key` | `key` | `String` |
| `value` | `value` | `String` |

### `gjl`

`ru/gazprombank/android/mobilebank/gjl.java` - class

| Field | JSON | Type |
|---|---|---|
| `instanceId` | `instanceId` | `String` |
| `messages` | `acceptedMsgs` | `List<CrUrKONv14urtbMVhC>` |

### `gjx`

`ru/gazprombank/android/mobilebank/gjx.java` - class

| Field | JSON | Type |
|---|---|---|
| `months` | `months` | `List<hjx>` |

### `gk`

`ru/gazprombank/android/mobilebank/gk.java` - class

| Field | JSON | Type |
|---|---|---|
| `draftId` | `draftId` | `String` |
| `companyCode` | `companyCode` | `String` |
| `policeOnlineCode` | `policeOnlineCode` | `String` |

### `gk00`

`ru/gazprombank/android/mobilebank/gk00.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `String` |
| `isExpanded` | `isExpanded` | `Boolean` |
| `items` | `items` | `List<XP5DuJimpGKeeLgPhfEpYG>` |
| `collapsible` | `collapsible` | `Boolean` |
| `code` | `code` | `String` |
| `header` | `header` | `String` |
| `collapsed` | `collapsed` | `Boolean` |

### `gk90`

`ru/gazprombank/android/mobilebank/gk90.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `name` | `name` | `String` |

### `gknqOyG8c27GGRee`

`ru/gazprombank/android/mobilebank/gknqOyG8c27GGRee.java` - class

| Field | JSON | Type |
|---|---|---|
| `segmentServiceName` | `segmentServiceName` | `String` |

### `gl90`

`ru/gazprombank/android/mobilebank/gl90.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `link` | `link` | `xb90` |
| `type` | `type` | `ServiceDescriptionItemTypeDto` |
| `title` | `title` | `String` |
| `description` | `description` | `String` |

### `glm`

`ru/gazprombank/android/mobilebank/glm.java` - class

| Field | JSON | Type |
|---|---|---|
| `value` | `value` | `String` |
| `data` | `data` | `hlm` |

### `gocuxrqRCU1`

`ru/gazprombank/android/mobilebank/gocuxrqRCU1.java` - class

| Field | JSON | Type |
|---|---|---|
| `suggestions` | `suggestions` | `List<FsMBPTPxwwurO85dhQU0>` |

### `GOF1vJd13p16x16XQKoB`

`ru/gazprombank/android/mobilebank/GOF1vJd13p16x16XQKoB.java` - class

| Field | JSON | Type |
|---|---|---|
| `result` | `result` | `String` |
| `biometry` | `biometry` | `JGUrlMihHz` |
| `cardId` | `cardId` | `String` |
| `bankConsentStatus` | `bankConsentStatus` | `String` |
| `nspkConsentStatus` | `nspkConsentStatus` | `String` |
| `bioacquiringStatus` | `bioacquiringStatus` | `String` |

### `goTIeaWH5HzYKhmib8`

`ru/gazprombank/android/mobilebank/goTIeaWH5HzYKhmib8.java` - class

| Field | JSON | Type |
|---|---|---|
| `conditionColor` | `conditionColor` | `String` |
| `conditionName` | `conditionName` | `String` |
| `conditionTag` | `conditionTag` | `String` |

### `gov`

`ru/gazprombank/android/mobilebank/gov.java` - class

| Field | JSON | Type |
|---|---|---|
| `base` | `base` | `double` |
| `discount` | `discount` | `Double` |

### `gpf`

`ru/gazprombank/android/mobilebank/gpf.java` - class

| Field | JSON | Type |
|---|---|---|
| `insRatePoints` | `insRatePoints` | `List<zof>` |
| `ratePoints` | `ratePoints` | `List<yi40>` |

### `gPSX3oJC8wTeOQRgIS`

`ru/gazprombank/android/mobilebank/gPSX3oJC8wTeOQRgIS.java` - class

| Field | JSON | Type |
|---|---|---|
| `debitCard` | `debitCard` | `ftdKUQVr1xEZHJt1xZ0` |

### `GqFebpuIQcpP54VsAnNaqMA`

`ru/gazprombank/android/mobilebank/GqFebpuIQcpP54VsAnNaqMA.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `scenarioId` | `scenarioId` | `String` |
| `deepLink` | `deeplink` | `String` |

### `GqIg2GvFCEfIVlnQQzKU3x21dYtJ`

`ru/gazprombank/android/mobilebank/GqIg2GvFCEfIVlnQQzKU3x21dYtJ.java` - class

| Field | JSON | Type |
|---|---|---|
| `header` | `header` | `String` |
| `text` | `text` | `String` |

### `Grace`

`ru/gazprombank/mobile/bank/feature_products_api/card/data/model/Grace.java` - class

| Field | JSON | Type |
|---|---|---|
| `gracePeriodDuration` | `gracePeriodDuration` | `String` |
| `paidGracePeriodNotification` | `paidGracePeriodNotification` | `String` |
| `purchaseDeadlinePhrase` | `purchaseDeadlinePhrase` | `String` |

### `Group`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus/data/model/client_profit/ClientProfitResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `String` |
| `totalAmountText` | `totalAmountText` | `String` |
| `totalAmount` | `totalAmount` | `Integer` |
| `groupAmountResult` | `groupAmountResult` | `String` |
| `description` | `description` | `String` |
| `rank` | `rank` | `int` |
| `totalCurrency` | `totalCurrency` | `String` |
| `action` | `action` | `CrUrKONv14urtbMVhC` |
| `profits` | `profits` | `List<Profit>` |
| `image` | `image` | `String` |
| `title` | `title` | `String` |

### `GroupResponse`

`ru/gazprombank/mobile/bank/feature_private_service_package/data/model/GroupResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `ItemTypeResponse` |
| `items` | `items` | `List<ItemResponse>` |
| `info` | `info` | `InfoResponse` |
| `subtitle` | `subtitle` | `String` |
| `title` | `title` | `String` |
| `viewType` | `view` | `ViewTypeResponse` |
| `metrics` | `metrics` | `Metrics` |
| `titleType` | `titleType` | `TitleType` |
| `isInlined` | `isInlined` | `Boolean` |

### `GRrOBQg9r0`

`ru/gazprombank/android/mobilebank/GRrOBQg9r0.java` - class

| Field | JSON | Type |
|---|---|---|
| `label` | `label` | `String` |
| `url` | `url` | `String` |

### `GsCYdO3lbT`

`ru/gazprombank/android/mobilebank/GsCYdO3lbT.java` - class

| Field | JSON | Type |
|---|---|---|
| `value` | `value` | `String` |
| `data` | `data` | `dDRiPuslAoePKwezIMeT2Wo` |

### `Gson`

`com/google/gson/Gson.java` - class

| Field | JSON | Type |
|---|---|---|
| `builderFactories` | `builderFactories` | `List<TypeAdapterFactory>` |
| `builderHierarchyFactories` | `builderHierarchyFactories` | `List<TypeAdapterFactory>` |
| `complexMapKeySerialization` | `complexMapKeySerialization` | `boolean` |
| `constructorConstructor` | `constructorConstructor` | `ConstructorConstructor` |
| `datePattern` | `datePattern` | `String` |
| `dateStyle` | `dateStyle` | `int` |
| `excluder` | `excluder` | `Excluder` |
| `factories` | `factories` | `List<TypeAdapterFactory>` |
| `fieldNamingStrategy` | `fieldNamingStrategy` | `FieldNamingStrategy` |
| `formattingStyle` | `formattingStyle` | `FormattingStyle` |
| `generateNonExecutableJson` | `generateNonExecutableJson` | `boolean` |
| `htmlSafe` | `htmlSafe` | `boolean` |
| `instanceCreators` | `instanceCreators` | `Map<Type, InstanceCreator<?>>` |
| `jsonAdapterFactory` | `jsonAdapterFactory` | `JsonAdapterAnnotationTypeAdapterFactory` |
| `longSerializationPolicy` | `longSerializationPolicy` | `LongSerializationPolicy` |
| `numberToNumberStrategy` | `numberToNumberStrategy` | `ToNumberStrategy` |
| `objectToNumberStrategy` | `objectToNumberStrategy` | `ToNumberStrategy` |
| `reflectionFilters` | `reflectionFilters` | `List<ReflectionAccessFilter>` |
| `serializeNulls` | `serializeNulls` | `boolean` |
| `serializeSpecialFloatingPointValues` | `serializeSpecialFloatingPointValues` | `boolean` |
| `strictness` | `strictness` | `Strictness` |
| `threadLocalAdapterResults` | `threadLocalAdapterResults` | `ThreadLocal<Map<TypeToken<?>, TypeAdapter<?>>>` |
| `timeStyle` | `timeStyle` | `int` |
| `typeTokenCache` | `typeTokenCache` | `ConcurrentMap<TypeToken<?>, TypeAdapter<?>>` |
| `useJdkUnsafe` | `useJdkUnsafe` | `boolean` |

### `gtc0`

`ru/gazprombank/android/mobilebank/gtc0.java` - class

| Field | JSON | Type |
|---|---|---|
| `subscriptions` | `subscriptions` | `List<tsc0>` |

### `gth0`

`ru/gazprombank/android/mobilebank/gth0.java` - class

| Field | JSON | Type |
|---|---|---|
| `accessKey` | `accessKey` | `String` |
| `productParamInsuranceTariff` | `productParamInsuranceTariff` | `Double` |
| `productParamInsurance` | `productParamInsurance` | `boolean` |
| `productParamMonthlyAmount` | `productParamMonthlyAmount` | `int` |
| `productParamRate` | `productParamRate` | `double` |
| `productParamReqAmount` | `productParamReqAmount` | `double` |
| `agreements` | `agreements` | `List<X8Dt8OKv9pC2xN7hZvaOKN5>` |
| `productParamCleanAmount` | `productParamCleanAmount` | `double` |
| `productParamReqCreditTerm` | `productParamReqCreditTerm` | `int` |

### `gv90`

`ru/gazprombank/android/mobilebank/gv90.java` - class

| Field | JSON | Type |
|---|---|---|
| `settingParameters` | `settingParameters` | `String` |

### `GVIWBggpEuqo`

`ru/gazprombank/android/mobilebank/GVIWBggpEuqo.java` - class

| Field | JSON | Type |
|---|---|---|
| `uuid` | `uuid` | `String` |
| `action` | `action` | `YrLeJuo25FZdtQqZGSm0oXWA` |
| `colorTitle` | `colorTitle` | `String` |
| `title` | `title` | `String` |
| `visible` | `visible` | `boolean` |
| `tab` | `tab` | `String` |
| `tabStatus` | `tabStatus` | `String` |
| `position` | `position` | `int` |

### `gvj0`

`ru/gazprombank/android/mobilebank/gvj0.java` - class

| Field | JSON | Type |
|---|---|---|
| `current` | `current` | `hvj0` |
| `prognostic` | `prognostic` | `Map<String, Map<String, hvj0>>` |

### `gvk`

`ru/gazprombank/android/mobilebank/gvk.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `MarkerTypeResponse` |
| `code` | `code` | `String` |
| `color` | `color` | `String` |
| `displayValue` | `displayValue` | `String` |

### `gw6`

`ru/gazprombank/android/mobilebank/gw6.java` - class

| Field | JSON | Type |
|---|---|---|
| `accounts` | `accounts` | `List<ew6>` |

### `gwb0`

`ru/gazprombank/android/mobilebank/gwb0.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `id` | `id` | `String` |
| `name` | `name` | `String` |

### `gwy`

`ru/gazprombank/android/mobilebank/gwy.java` - class

| Field | JSON | Type |
|---|---|---|
| `draftId` | `draftId` | `String` |
| `documentLink` | `documentLink` | `String` |

### `gxOktoDEIa`

`ru/gazprombank/android/mobilebank/gxOktoDEIa.java` - class

| Field | JSON | Type |
|---|---|---|
| `header` | `header` | `eZ7Hp9wSLVJGesPhyOXcXMqOaB` |
| `tabs` | `tabs` | `List<xSL35q0UtsaeyL>` |

### `gy6`

`ru/gazprombank/android/mobilebank/gy6.java` - class

| Field | JSON | Type |
|---|---|---|
| `displayName` | `displayName` | `String` |
| `mcRequisites` | `mcRequisites` | `String` |
| `productTypes` | `productTypes` | `List<fy6>` |
| `scenarioId` | `scenarioId` | `String` |
| `items` | `items` | `List<dy6>` |

### `gyc0`

`ru/gazprombank/android/mobilebank/gyc0.java` - class

| Field | JSON | Type |
|---|---|---|
| `bic` | `bic` | `String` |
| `paymentCity` | `payment_city` | `String` |
| `phone` | `phone` | `String` |
| `name` | `name` | `zpn` |
| `correspondentAccount` | `correspondent_account` | `String` |
| `registrationNumber` | `registration_number` | `String` |
| `swift` | `swift` | `String` |
| `okpo` | `okpo` | `String` |
| `opf` | `opf` | `des` |
| `rkc` | `rkc` | `String` |
| `state` | `state` | `jsb0` |
| `address` | `address` | `DPaNRNhBqvopkSI7oPwaZ4N` |
| `inn` | `inn` | `String` |
| `kpp` | `kpp` | `String` |

### `gYPnWh1SkNOTg1ZDYkRW`

`ru/gazprombank/android/mobilebank/gYPnWh1SkNOTg1ZDYkRW.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `tariffsConnection` | `availableConnectionTariffs` | `List<Hxp7cgpylxLOkTXDOpqpVUo71>` |
| `shortName` | `shortName` | `String` |
| `name` | `name` | `String` |
| `currency` | `currency` | `String` |
| `description` | `description` | `String` |
| `prefs` | `pref` | `List<CrUrKONv14urtbMVhC>` |
| `endDate` | `endDate` | `String` |
| `cost` | `cost` | `BigDecimal` |
| `currentCost` | `currentCost` | `BigDecimal` |

### `gZwt7Ks36P`

`ru/gazprombank/android/mobilebank/gZwt7Ks36P.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `questions` | `questions` | `List<nMjkOsjp7R5OcX6MlkdYQtCGylh>` |
| `text` | `text` | `String` |
| `infoHeader` | `infoHeader` | `String` |
| `infoItems` | `info` | `List<GqIg2GvFCEfIVlnQQzKU3x21dYtJ>` |

### `h07`

`ru/gazprombank/android/mobilebank/h07.java` - class

| Field | JSON | Type |
|---|---|---|
| `data` | `data` | `i07` |
| `meta` | `meta` | `MetaChannelInfo` |

### `h0a`

`ru/gazprombank/android/mobilebank/h0a.java` - class

| Field | JSON | Type |
|---|---|---|
| `operations` | `operations` | `List<CrUrKONv14urtbMVhC>` |
| `pagination` | `pagination` | `a0a.Hxp7cgpylxLOkTXDOpqpVUo71` |
| `pfmSubcategory` | `pfmSubcategory` | `Hxp7cgpylxLOkTXDOpqpVUo71` |

### `h17`

`ru/gazprombank/android/mobilebank/h17.java` - class

| Field | JSON | Type |
|---|---|---|
| `spbId` | `spbId` | `String` |
| `nameRus` | `nameRus` | `String` |
| `bic` | `bic` | `String` |

### `h2f0`

`ru/gazprombank/android/mobilebank/h2f0.java` - class

| Field | JSON | Type |
|---|---|---|
| `isInternet3DSecure` | `isInternet3DSecure` | `boolean` |

### `h2n`

`ru/gazprombank/android/mobilebank/h2n.java` - class

| Field | JSON | Type |
|---|---|---|
| `extId` | `extId` | `String` |
| `insurance` | `insurance` | `t1n` |

### `h310`

`ru/gazprombank/android/mobilebank/h310.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `informer` | `informer` | `l310` |
| `elements` | `elements` | `List<j310>` |

### `h35`

`ru/gazprombank/android/mobilebank/h35.java` - class

| Field | JSON | Type |
|---|---|---|
| `isBuyRate` | `isBuyRate` | `boolean` |

### `h370`

`ru/gazprombank/android/mobilebank/h370.java` - class

| Field | JSON | Type |
|---|---|---|
| `clientVersion` | `clientVersion` | `String` |
| `survey` | `survey` | `Hxp7cgpylxLOkTXDOpqpVUo71` |

### `h3i0`

`ru/gazprombank/android/mobilebank/h3i0.java` - class

| Field | JSON | Type |
|---|---|---|
| `segments` | `segments` | `List<c980>` |

### `h4z`

`ru/gazprombank/android/mobilebank/h4z.java` - class

| Field | JSON | Type |
|---|---|---|
| `preRegistrationId` | `preRegistrationId` | `String` |

### `h6e0`

`ru/gazprombank/android/mobilebank/h6e0.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `value` | `value` | `String` |

### `h7g`

`ru/gazprombank/android/mobilebank/h7g.java` - class

| Field | JSON | Type |
|---|---|---|
| `location` | `location` | `List<String>` |
| `zone` | `zone` | `String` |

### `h8`

`ru/gazprombank/android/mobilebank/h8.java` - class

| Field | JSON | Type |
|---|---|---|
| `maskNum` | `maskNum` | `String` |
| `accNum` | `number` | `String` |

### `h8j0`

`ru/gazprombank/android/mobilebank/h8j0.java` - class

| Field | JSON | Type |
|---|---|---|
| `data` | `data` | `i8j0` |
| `meta` | `meta` | `MetaChannelInfo` |

### `h930`

`ru/gazprombank/android/mobilebank/h930.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `displayValue` | `displayValue` | `String` |
| `value` | `value` | `String` |

### `h9a0`

`ru/gazprombank/android/mobilebank/h9a0.java` - class

| Field | JSON | Type |
|---|---|---|
| `hyperlinkText` | `hyperlinkText` | `String` |
| `url` | `url` | `String` |
| `description` | `description` | `String` |

### `ha10`

`ru/gazprombank/android/mobilebank/ha10.java` - class

| Field | JSON | Type |
|---|---|---|
| `objectVersions` | `objectVersions` | `CrUrKONv14urtbMVhC` |
| `productCodeNg` | `productCodeNg` | `String` |

### `ha6`

`ru/gazprombank/android/mobilebank/ha6.java` - class

| Field | JSON | Type |
|---|---|---|
| `caruselTitle` | `caruselTitle` | `String` |
| `title` | `title` | `String` |
| `services` | `services` | `ql90` |
| `costs` | `costs` | `MSaynduMwUSG` |
| `ghostTitle` | `ghostTitle` | `String` |
| `partners` | `partners` | `mku` |

### `ha90`

`ru/gazprombank/android/mobilebank/ha90.java` - class

| Field | JSON | Type |
|---|---|---|
| `serviceGroups` | `serviceGroups` | `List<da90>` |

### `haa0`

`ru/gazprombank/android/mobilebank/haa0.java` - class

| Field | JSON | Type |
|---|---|---|
| `rateFromTo` | `rateFromTo` | `qea0` |
| `amountFromTo` | `amountFromTo` | `qea0` |
| `termFromTo` | `termFromTo` | `qea0` |

### `HandleEvent`

`ru/bgs/pcm/push/domain/event/HandleEvent.java` - interface

| Field | JSON | Type |
|---|---|---|

### `Handshake`

`okhttp3/Handshake.java` - class

| Field | JSON | Type |
|---|---|---|
| `cipherSuite` | `cipherSuite` | `CipherSuite` |
| `localCertificates` | `localCertificates` | `List<Certificate>` |
| `peerCertificates` | `peerCertificates` | `Lazy` |
| `tlsVersion` | `tlsVersion` | `TlsVersion` |

### `hbe0`

`ru/gazprombank/android/mobilebank/hbe0.java` - class

| Field | JSON | Type |
|---|---|---|
| `icon` | `icon` | `String` |
| `iconUrl` | `iconUrl` | `String` |
| `description` | `description` | `String` |

### `HC8pa4P7j1lOLcVIQANN`

`ru/gazprombank/android/mobilebank/HC8pa4P7j1lOLcVIQANN.java` - class

| Field | JSON | Type |
|---|---|---|
| `esiaUrl` | `esiaUrl` | `wiAU9cPTF595U` |
| `publicKey` | `publicKey` | `wiAU9cPTF595U` |

### `hcKAeKicnQb9DJrhzEKTwX6E`

`ru/gazprombank/android/mobilebank/hcKAeKicnQb9DJrhzEKTwX6E.java` - class

| Field | JSON | Type |
|---|---|---|
| `typeBalance` | `typeBalance` | `String` |
| `rubRest` | `rubRest` | `String` |
| `currency` | `currency` | `String` |
| `currencyRest` | `currencyRest` | `String` |
| `currencyName` | `currencyName` | `String` |
| `icon` | `icon` | `yhe` |

### `hdTZjQJKsdMLK6OgpvQmI7bW`

`ru/gazprombank/android/mobilebank/hdTZjQJKsdMLK6OgpvQmI7bW.java` - class

| Field | JSON | Type |
|---|---|---|
| `key` | `key` | `String` |
| `value` | `value` | `String` |

### `he70`

`ru/gazprombank/android/mobilebank/he70.java` - class

| Field | JSON | Type |
|---|---|---|
| `list` | `list` | `List<ge70>` |

### `Header`

`okhttp3/internal/http2/Header.java` - class

| Field | JSON | Type |
|---|---|---|
| `hpackSize` | `hpackSize` | `int` |
| `name` | `name` | `ByteString` |
| `value` | `value` | `ByteString` |

### `HeaderItem`

`ru/gazprombank/mobile/bank/core_network/model/HeaderItem.java` - class

| Field | JSON | Type |
|---|---|---|
| `elementId` | `elementId` | `String` |
| `header` | `header` | `String` |
| `value` | `value` | `String` |
| `valueRef` | `valueRef` | `String` |

### `Headers`

`okhttp3/Headers.java` - class

| Field | JSON | Type |
|---|---|---|
| `namesAndValues` | `namesAndValues` | `String[]` |

### `hei0`

`ru/gazprombank/android/mobilebank/hei0.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `value` | `value` | `String` |

### `HelpScreen`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus/data/model/client_profit/ClientProfitResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `iconLink` | `iconLink` | `String` |
| `title` | `title` | `String` |
| `items` | `descriptionArea` | `List<Item>` |

### `hf20`

`ru/gazprombank/android/mobilebank/hf20.java` - class

| Field | JSON | Type |
|---|---|---|
| `displayName` | `displayName` | `String` |
| `steps` | `steps` | `List<if20>` |

### `hf9`

`ru/gazprombank/android/mobilebank/hf9.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `description` | `description` | `String` |

### `hfh0`

`ru/gazprombank/android/mobilebank/hfh0.java` - class

| Field | JSON | Type |
|---|---|---|
| `position` | `position` | `Integer` |
| `minVersion` | `minVersion` | `String` |
| `maxVersion` | `maxVersion` | `String` |
| `informers` | `informers` | `List<i0f>` |

### `hfs`

`ru/gazprombank/android/mobilebank/hfs.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `cost` | `cost` | `Double` |
| `title` | `title` | `String` |
| `subtitle` | `subtitle` | `String` |
| `isActive` | `isActive` | `boolean` |

### `hg00`

`ru/gazprombank/android/mobilebank/hg00.java` - class

| Field | JSON | Type |
|---|---|---|
| `amount` | `amount` | `String` |
| `currency` | `currency` | `String` |
| `totalChange` | `totalChangeValue` | `String` |

### `hge0`

`ru/gazprombank/android/mobilebank/hge0.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |

### `hgr`

`ru/gazprombank/android/mobilebank/hgr.java` - class

| Field | JSON | Type |
|---|---|---|
| `values` | `values` | `List<udi0>` |

### `hhg0`

`ru/gazprombank/android/mobilebank/hhg0.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `description` | `description` | `String` |
| `reasonCode` | `reasonCode` | `String` |
| `reasonDescription` | `reasonDescription` | `String` |

### `hhh0`

`ru/gazprombank/android/mobilebank/hhh0.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `String` |
| `value` | `value` | `String` |
| `currency` | `currency` | `String` |

### `hhw`

`ru/gazprombank/android/mobilebank/hhw.java` - class

| Field | JSON | Type |
|---|---|---|
| `periodNumber` | `periodNumber` | `int` |
| `sumAverage` | `sumAverage` | `Long` |
| `months` | `months` | `List<ihw>` |

### `hi00`

`ru/gazprombank/android/mobilebank/hi00.java` - class

| Field | JSON | Type |
|---|---|---|
| `uuid` | `uuid` | `String` |
| `title` | `title` | `String` |
| `colorTitle` | `colorTitle` | `String` |
| `bannerImage` | `bannerImage` | `String` |

### `his`

`ru/gazprombank/android/mobilebank/his.java` - class

| Field | JSON | Type |
|---|---|---|
| `requestId` | `requestId` | `String` |

### `HistoryRequestData`

`ru/gazprombank/mobile/bank/digital_ruble/feature_dw_operation_history/data/model/HistoryRequestData.java` - class

| Field | JSON | Type |
|---|---|---|
| `cbdcMessage` | `cbdcMsg` | `String` |
| `cbdcPrsnId` | `cbdcPrsnId` | `String` |
| `cbdcWallId` | `cbdcWallId` | `String` |
| `deviceId` | `deviceId` | `String` |
| `fingerprint` | `fingerprint` | `String` |

### `hiu`

`ru/gazprombank/android/mobilebank/hiu.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `partnerOffers` | `premiumOffers` | `List<crp>` |
| `description` | `description` | `String` |
| `cashbackTermTitle` | `cashbackTermTitle` | `String` |
| `promotionPeriodText` | `promotionPeriodText` | `String` |

### `hju`

`ru/gazprombank/android/mobilebank/hju.java` - class

| Field | JSON | Type |
|---|---|---|
| `webViewLink` | `webViewLink` | `String` |
| `webViewLinkExpirationTime` | `webViewLinkExpirationTime` | `String` |

### `hjx`

`ru/gazprombank/android/mobilebank/hjx.java` - class

| Field | JSON | Type |
|---|---|---|
| `number` | `number` | `int` |
| `merchants` | `merchants` | `List<ijx>` |

### `hk`

`ru/gazprombank/android/mobilebank/hk.java` - class

| Field | JSON | Type |
|---|---|---|
| `choice` | `choice` | `List<rf>` |
| `required` | `required` | `List<rf>` |

### `hk90`

`ru/gazprombank/android/mobilebank/hk90.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `name` | `name` | `String` |

### `hkeg0LhRzWurVK0wCRg`

`ru/gazprombank/android/mobilebank/hkeg0LhRzWurVK0wCRg.java` - class

| Field | JSON | Type |
|---|---|---|
| `program` | `program` | `NameAndCodeModel` |
| `overdue` | `overdue` | `bpt` |
| `paymentState` | `paymentState` | `ihv` |

### `hkf`

`ru/gazprombank/android/mobilebank/hkf.java` - class

| Field | JSON | Type |
|---|---|---|
| `contractId` | `contractId` | `String` |

### `hlm`

`ru/gazprombank/android/mobilebank/hlm.java` - class

| Field | JSON | Type |
|---|---|---|
| `inn` | `inn` | `String` |
| `address` | `address` | `elm` |

### `hlRm8KFEu4wRXVKSV`

`ru/gazprombank/android/mobilebank/hlRm8KFEu4wRXVKSV.java` - class

| Field | JSON | Type |
|---|---|---|
| `deviceId` | `deviceId` | `String` |
| `status` | `status` | `String` |
| `changeDeliveryStatus` | `changeDeliveryStatus` | `String` |

### `hmkiPrB4gLQwMTokh2`

`ru/gazprombank/android/mobilebank/hmkiPrB4gLQwMTokh2.java` - class

| Field | JSON | Type |
|---|---|---|
| `version` | `version` | `String` |
| `clientDateTime` | `clientDateTime` | `String` |
| `params` | `params` | `List<m0u>` |

### `hnlNxbElpm9`

`ru/gazprombank/android/mobilebank/hnlNxbElpm9.java` - class

| Field | JSON | Type |
|---|---|---|
| `header` | `header` | `JeupjddxyL` |
| `actionButton` | `actionButton` | `vHN68zFH8UhfPO6EheG4V4DYHM9` |
| `services` | `services` | `eWv4vgjfrxTyY3ibnx80hyfbR2` |
| `steps` | `steps` | `AHuqUy6x7ovifjHAbrKenTvNWF1m` |

### `HoldScreenResponse`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus/data/model/hold_screen/HoldScreenResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `image` | `image` | `String` |
| `cancelButton` | `cancelButton` | `Button` |
| `saveButton` | `saveButton` | `Button` |
| `title` | `title` | `String` |
| `subtitle` | `subtitle` | `String` |
| `benefits` | `benefits` | `List<Benefit>` |

### `Hpack`

`okhttp3/internal/http2/Hpack.java` - class

| Field | JSON | Type |
|---|---|---|

### `hpf`

`ru/gazprombank/android/mobilebank/hpf.java` - class

| Field | JSON | Type |
|---|---|---|
| `insRatePoints` | `insRatePoints` | `List<ygf>` |
| `ratePoints` | `ratePoints` | `List<zi40>` |

### `hpn0ju6PrPbgKNfvdCL2bTb6s`

`ru/gazprombank/android/mobilebank/hpn0ju6PrPbgKNfvdCL2bTb6s.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `limitType` | `String` |
| `limits` | `limitItems` | `List<rrkjoz1LDlCvo9vPJ>` |

### `hqc0`

`ru/gazprombank/android/mobilebank/hqc0.java` - class

| Field | JSON | Type |
|---|---|---|
| `titleColor` | `titleColor` | `String` |
| `monthTextColor` | `monthTextColor` | `String` |

### `hqm`

`ru/gazprombank/android/mobilebank/hqm.java` - class

| Field | JSON | Type |
|---|---|---|
| `applications` | `applications` | `List<rpm>` |

### `hQymIQlvYfU5O`

`ru/gazprombank/android/mobilebank/hQymIQlvYfU5O.java` - class

| Field | JSON | Type |
|---|---|---|
| `consentId` | `consentId` | `String` |
| `expirationDateTime` | `expirationDateTime` | `String` |
| `cards` | `cards` | `List<awq>` |
| `metalAccounts` | `metalAccounts` | `List<w4r>` |

### `hs6taGQ6z3z4IBqA9ekAczbLcazl`

`ru/gazprombank/android/mobilebank/hs6taGQ6z3z4IBqA9ekAczbLcazl.java` - class

| Field | JSON | Type |
|---|---|---|
| `sectionName` | `sectionName` | `String` |
| `code` | `code` | `String` |
| `accessibilityText` | `accessibilityText` | `String` |
| `title` | `title` | `String` |
| `subtitle` | `subtitle` | `String` |
| `image` | `image` | `String` |

### `hs90`

`ru/gazprombank/android/mobilebank/hs90.java` - class

| Field | JSON | Type |
|---|---|---|
| `operation` | `operation` | `CrUrKONv14urtbMVhC` |

### `hsb0`

`ru/gazprombank/android/mobilebank/hsb0.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `name` | `name` | `String` |

### `Http2Connection`

`okhttp3/internal/http2/Http2Connection.java` - class

| Field | JSON | Type |
|---|---|---|
| `awaitPingsSent` | `awaitPingsSent` | `long` |
| `awaitPongsReceived` | `awaitPongsReceived` | `long` |
| `client` | `client` | `boolean` |
| `connectionName` | `connectionName` | `String` |
| `currentPushRequests` | `currentPushRequests` | `Set<Integer>` |
| `degradedPingsSent` | `degradedPingsSent` | `long` |
| `degradedPongDeadlineNs` | `degradedPongDeadlineNs` | `long` |
| `degradedPongsReceived` | `degradedPongsReceived` | `long` |
| `intervalPingsSent` | `intervalPingsSent` | `long` |
| `intervalPongsReceived` | `intervalPongsReceived` | `long` |
| `isShutdown` | `isShutdown` | `boolean` |
| `lastGoodStreamId` | `lastGoodStreamId` | `int` |
| `listener` | `listener` | `Listener` |
| `nextStreamId` | `nextStreamId` | `int` |
| `okHttpSettings` | `okHttpSettings` | `Settings` |
| `peerSettings` | `peerSettings` | `Settings` |
| `pushObserver` | `pushObserver` | `PushObserver` |
| `pushQueue` | `pushQueue` | `TaskQueue` |
| `readBytesAcknowledged` | `readBytesAcknowledged` | `long` |
| `readBytesTotal` | `readBytesTotal` | `long` |
| `readerRunnable` | `readerRunnable` | `ReaderRunnable` |
| `settingsListenerQueue` | `settingsListenerQueue` | `TaskQueue` |
| `socket` | `socket` | `Socket` |
| `streams` | `streams` | `Map<Integer, Http2Stream>` |
| `taskRunner` | `taskRunner` | `TaskRunner` |
| `writeBytesMaximum` | `writeBytesMaximum` | `long` |
| `writeBytesTotal` | `writeBytesTotal` | `long` |
| `writer` | `writer` | `Http2Writer` |
| `writerQueue` | `writerQueue` | `TaskQueue` |

### `Http2Reader`

`okhttp3/internal/http2/Http2Reader.java` - class

| Field | JSON | Type |
|---|---|---|
| `client` | `client` | `boolean` |
| `continuation` | `continuation` | `ContinuationSource` |
| `hpackReader` | `hpackReader` | `Hpack.Reader` |
| `source` | `source` | `BufferedSource` |

### `Http2Stream`

`okhttp3/internal/http2/Http2Stream.java` - class

| Field | JSON | Type |
|---|---|---|
| `connection` | `connection` | `Http2Connection` |
| `errorCode` | `errorCode` | `ErrorCode` |
| `errorException` | `errorException` | `IOException` |
| `hasResponseHeaders` | `hasResponseHeaders` | `boolean` |
| `headersQueue` | `headersQueue` | `ArrayDeque<Headers>` |
| `id` | `id` | `int` |
| `readBytesAcknowledged` | `readBytesAcknowledged` | `long` |
| `readBytesTotal` | `readBytesTotal` | `long` |
| `readTimeout` | `readTimeout` | `StreamTimeout` |
| `sink` | `sink` | `FramingSink` |
| `source` | `source` | `FramingSource` |
| `writeBytesMaximum` | `writeBytesMaximum` | `long` |
| `writeBytesTotal` | `writeBytesTotal` | `long` |
| `writeTimeout` | `writeTimeout` | `StreamTimeout` |

### `Http2Writer`

`okhttp3/internal/http2/Http2Writer.java` - class

| Field | JSON | Type |
|---|---|---|
| `client` | `client` | `boolean` |
| `closed` | `closed` | `boolean` |
| `hpackBuffer` | `hpackBuffer` | `Buffer` |
| `hpackWriter` | `hpackWriter` | `Hpack.Writer` |
| `maxFrameSize` | `maxFrameSize` | `int` |
| `sink` | `sink` | `BufferedSink` |

### `HttpUrl`

`okhttp3/HttpUrl.java` - class

| Field | JSON | Type |
|---|---|---|
| `fragment` | `fragment` | `String` |
| `host` | `host` | `String` |
| `isHttps` | `isHttps` | `boolean` |
| `password` | `password` | `String` |
| `pathSegments` | `pathSegments` | `List<String>` |
| `port` | `port` | `int` |
| `queryNamesAndValues` | `queryNamesAndValues` | `List<String>` |
| `scheme` | `scheme` | `String` |
| `url` | `url` | `String` |
| `username` | `username` | `String` |

### `hvj0`

`ru/gazprombank/android/mobilebank/hvj0.java` - class

| Field | JSON | Type |
|---|---|---|
| `workload` | `workload` | `String` |
| `code` | `code` | `String` |

### `hw10`

`ru/gazprombank/android/mobilebank/hw10.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `colorDescription` | `colorDescription` | `String` |
| `colorTitle` | `colorTitle` | `String` |
| `bannerImage` | `bannerImage` | `String` |
| `description` | `description` | `String` |

### `hw6`

`ru/gazprombank/android/mobilebank/hw6.java` - class

| Field | JSON | Type |
|---|---|---|
| `visible` | `visible` | `boolean` |
| `tapesPosition` | `tapesPosition` | `String` |
| `image` | `image` | `String` |
| `backgroundColor` | `backgroundColor` | `String` |
| `descriptionColor` | `descriptionColor` | `String` |
| `title` | `title` | `String` |
| `locationId` | `locationId` | `String` |
| `currencyPosition` | `currencyPosition` | `Integer` |
| `titleColor` | `titleColor` | `String` |
| `description` | `description` | `String` |

### `hwb0`

`ru/gazprombank/android/mobilebank/hwb0.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `name` | `name` | `String` |

### `hxm`

`ru/gazprombank/android/mobilebank/hxm.java` - class

| Field | JSON | Type |
|---|---|---|
| `requestId` | `requestId` | `String` |

### `Hxp7cgpylxLOkTXDOpqpVUo71`

`ru/gazprombank/android/mobilebank/ANEZAFBwiCwoo.java` - class

| Field | JSON | Type |
|---|---|---|
| `fio` | `FIO` | `String` |
| `phone` | `phone` | `String` |

### `hxrdAGtZz7iAut5eWjgCat`

`ru/gazprombank/android/mobilebank/hxrdAGtZz7iAut5eWjgCat.java` - class

| Field | JSON | Type |
|---|---|---|
| `defaultSumWithInsurance` | `defaultSumWithInsurance` | `int` |
| `preapprovedFlag` | `preapprovedFlag` | `boolean` |
| `bundlesGroup` | `bundlesGroups` | `List<RFHwSJCGHSGVM9lYmOiNI0WKHfmU>` |
| `insuranceDeclineFlag` | `insuranceDeclineFlag` | `boolean` |
| `defaultInsuranceState` | `defaultInsuranceState` | `boolean` |
| `defaultTerm` | `defaultTerm` | `int` |
| `defaultSumWithoutInsurance` | `defaultSumWithoutInsurance` | `Integer` |
| `ratePoints` | `ratePoints` | `List<umGbkMzZfg002OkkM6yy>` |
| `tariffUrl` | `tariffUrl` | `String` |
| `buyRate` | `buyRate` | `ji1OR2X9lAHgs` |
| `insurance` | `insurance` | `ji1OR2X9lAHgs` |
| `sliderSumStep` | `sliderSumStep` | `int` |
| `sliderTermStep` | `sliderTermStep` | `int` |

### `hy6`

`ru/gazprombank/android/mobilebank/hy6.java` - class

| Field | JSON | Type |
|---|---|---|
| `brkScenarioActive` | `brkScenarioActive` | `boolean` |
| `gpbiScenarioActive` | `gpbiScenarioActive` | `boolean` |

### `hz6`

`ru/gazprombank/android/mobilebank/hz6.java` - class

| Field | JSON | Type |
|---|---|---|
| `data` | `data` | `iz6` |
| `meta` | `meta` | `MetaChannelInfo` |

### `i07`

`ru/gazprombank/android/mobilebank/i07.java` - class

| Field | JSON | Type |
|---|---|---|
| `filters` | `filters` | `List<Object>` |
| `group` | `group` | `l07` |
| `paginate` | `paginate` | `m07` |

### `i0a`

`ru/gazprombank/android/mobilebank/i0a.java` - class

| Field | JSON | Type |
|---|---|---|
| `operations` | `operations` | `List<CrUrKONv14urtbMVhC>` |
| `pagination` | `pagination` | `Hxp7cgpylxLOkTXDOpqpVUo71` |

### `i0f`

`ru/gazprombank/android/mobilebank/i0f.java` - class

| Field | JSON | Type |
|---|---|---|
| `position` | `position` | `Integer` |
| `image` | `image` | `kze` |
| `backgroundColor` | `backgroundColor` | `String` |
| `productsCodes` | `productsCodes` | `List<String>` |
| `title` | `title` | `String` |
| `description` | `text` | `String` |

### `i16`

`ru/gazprombank/android/mobilebank/i16.java` - class

| Field | JSON | Type |
|---|---|---|
| `summ` | `summ` | `String` |
| `currencyCode` | `currencyCode` | `String` |
| `currencyName` | `currencyName` | `String` |

### `i17`

`ru/gazprombank/android/mobilebank/i17.java` - class

| Field | JSON | Type |
|---|---|---|
| `maskNum` | `maskNum` | `String` |
| `transferType` | `transferKind` | `String` |
| `cardType` | `cardType` | `String` |
| `info` | `info` | `String` |
| `state` | `state` | `j17` |

### `i1a0`

`ru/gazprombank/android/mobilebank/i1a0.java` - interface

| Field | JSON | Type |
|---|---|---|

### `I1rKVP8QEHve7kSwYcxMr`

`ru/gazprombank/android/mobilebank/I1rKVP8QEHve7kSwYcxMr.java` - class

| Field | JSON | Type |
|---|---|---|
| `consents` | `consents` | `List<ConsentResponse>` |

### `i2`

`ru/gazprombank/android/mobilebank/i2.java` - class

| Field | JSON | Type |
|---|---|---|
| `text` | `text` | `String` |
| `color` | `color` | `String` |

### `i2n`

`ru/gazprombank/android/mobilebank/i2n.java` - class

| Field | JSON | Type |
|---|---|---|
| `requestId` | `requestId` | `String` |
| `status` | `status` | `MortgageInsuranceProlongationStatus` |

### `i370`

`ru/gazprombank/android/mobilebank/i370.java` - class

| Field | JSON | Type |
|---|---|---|
| `surveyId` | `surveyId` | `String` |
| `screenCode` | `screenCode` | `String` |
| `answer` | `answer` | `o5d0` |
| `navigation` | `navigation` | `String` |

### `i3c0`

`ru/gazprombank/android/mobilebank/i3c0.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `actionUrl` | `actionUrl` | `String` |
| `description` | `description` | `String` |
| `actionTitle` | `actionTitle` | `String` |
| `actionType` | `actionType` | `String` |

### `i3i0`

`ru/gazprombank/android/mobilebank/i3i0.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `String` |
| `state` | `state` | `ai` |
| `issueAuthority` | `issueAuthority` | `String` |
| `fullValue` | `fullValue` | `String` |
| `issueDate` | `issueDate` | `String` |
| `departmentCode` | `departmentCode` | `String` |

### `I3NA2egduPi7ImPCusaTJ2`

`ru/gazprombank/android/mobilebank/I3NA2egduPi7ImPCusaTJ2.java` - class

| Field | JSON | Type |
|---|---|---|
| `events` | `events` | `List<CrUrKONv14urtbMVhC>` |

### `i3wg5wKaKvwdQ4PxY9WZDo5k2gDv`

`ru/gazprombank/android/mobilebank/jof.java` - class

| Field | JSON | Type |
|---|---|---|
| `blockName` | `blockName` | `String` |
| `insuranceSum` | `insuranceSum` | `String` |
| `fraudLimit` | `fraudLimit` | `String` |

### `i4z`

`ru/gazprombank/android/mobilebank/i4z.java` - class

| Field | JSON | Type |
|---|---|---|
| `list` | `preRegistration` | `List<j4z>` |

### `I5i5ygmVtvCNBv4ikKD`

`ru/gazprombank/android/mobilebank/I5i5ygmVtvCNBv4ikKD.java` - class

| Field | JSON | Type |
|---|---|---|
| `name` | `name` | `String` |
| `code` | `code` | `String` |

### `i610`

`ru/gazprombank/android/mobilebank/i610.java` - class

| Field | JSON | Type |
|---|---|---|
| `displayName` | `displayName` | `String` |
| `body` | `body` | `List<bqk>` |
| `linkInfo` | `linkInfo` | `kqk` |

### `i6e0`

`ru/gazprombank/android/mobilebank/i6e0.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `value` | `value` | `String` |

### `i8j0`

`ru/gazprombank/android/mobilebank/i8j0.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `operation` | `operation` | `j8j0` |

### `i8rRwkc5qj`

`ru/gazprombank/android/mobilebank/i8rRwkc5qj.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `description` | `description` | `String` |

### `i930`

`ru/gazprombank/android/mobilebank/i930.java` - class

| Field | JSON | Type |
|---|---|---|
| `values` | `values` | `List<h930>` |

### `i9a0`

`ru/gazprombank/android/mobilebank/i9a0.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `subtitle` | `subtitle` | `String` |
| `close` | `close` | `Boolean` |

### `I9CXYi5nvOHeUll`

`ru/gazprombank/android/mobilebank/I9CXYi5nvOHeUll.java` - class

| Field | JSON | Type |
|---|---|---|
| `publicKey` | `publicKey` | `String` |
| `dfaId` | `dfaId` | `String` |
| `orderId` | `orderId` | `String` |

### `ia10`

`ru/gazprombank/android/mobilebank/ia10.java` - class

| Field | JSON | Type |
|---|---|---|
| `meta` | `meta` | `MetaChannelInfo` |
| `data` | `data` | `ha10` |

### `iaa0`

`ru/gazprombank/android/mobilebank/iaa0.java` - class

| Field | JSON | Type |
|---|---|---|
| `position` | `position` | `Integer` |
| `link` | `link` | `jaa0` |
| `backgroundColor` | `backgroundColor` | `String` |
| `title` | `title` | `String` |
| `text` | `text` | `String` |
| `image` | `image` | `zke` |

### `ib00`

`ru/gazprombank/android/mobilebank/ib00.java` - class

| Field | JSON | Type |
|---|---|---|
| `extId` | `extId` | `String` |

### `Ic7OAfWc26HAcIcwT9lSgezl2Rj`

`ru/gazprombank/android/mobilebank/Ic7OAfWc26HAcIcwT9lSgezl2Rj.java` - class

| Field | JSON | Type |
|---|---|---|
| `info` | `info` | `String` |
| `site` | `site` | `String` |
| `email` | `email` | `String` |
| `inn` | `inn` | `String` |
| `name` | `name` | `String` |
| `address` | `address` | `String` |

### `ic9`

`ru/gazprombank/android/mobilebank/ic9.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `color` | `color` | `String` |
| `bannerImage` | `bannerImage` | `String` |
| `colorDescription` | `colorDescription` | `String` |
| `description` | `description` | `String` |
| `idCategory` | `idCategory` | `String` |
| `isShow` | `isShow` | `Boolean` |
| `tags` | `tags` | `List<String>` |
| `title` | `title` | `String` |
| `colorTitle` | `colorTitle` | `String` |

### `icd0`

`ru/gazprombank/android/mobilebank/icd0.java` - class

| Field | JSON | Type |
|---|---|---|
| `surveyId` | `surveyId` | `String` |
| `screen` | `screen` | `dn3Mz87n8Q1m9TgIWgDZ` |
| `surveyCode` | `surveyCode` | `String` |
| `screensAnswered` | `screensAnswered` | `Integer` |
| `screensLeft` | `screensLeft` | `Integer` |

### `ICNxrIMWdobh4HQrwHHTVBC9pfhic`

`ru/gazprombank/android/mobilebank/ICNxrIMWdobh4HQrwHHTVBC9pfhic.java` - class

| Field | JSON | Type |
|---|---|---|
| `meta` | `meta` | `MetaChannelInfo` |

### `IconPosition`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus/data/model/landing_page/CrmActionResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `RIGHT` | `RIGHT` | `enum` |
| `LEFT` | `LEFT` | `enum` |

### `IdAndValue`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/IdAndValue.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `value` | `value` | `String` |

### `ids`

`ru/gazprombank/android/mobilebank/ids.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |

### `IDUSinvdOCiQN3HAwMw7KCGWXk`

`ru/gazprombank/android/mobilebank/IDUSinvdOCiQN3HAwMw7KCGWXk.java` - class

| Field | JSON | Type |
|---|---|---|
| `native` | `native` | `zqn` |

### `if20`

`ru/gazprombank/android/mobilebank/if20.java` - class

| Field | JSON | Type |
|---|---|---|
| `icon` | `icon` | `String` |
| `step` | `step` | `String` |
| `teaser` | `teaser` | `String` |

### `if70`

`ru/gazprombank/android/mobilebank/if70.java` - class

| Field | JSON | Type |
|---|---|---|
| `date` | `date` | `String` |
| `cashDeskSchedule` | `cashDeskSchedule` | `jvj0` |
| `weekDay` | `weekDay` | `Integer` |
| `dayTypeId` | `dayTypeId` | `String` |
| `officeSchedule` | `officeSchedule` | `jvj0` |

### `if8`

`ru/gazprombank/android/mobilebank/if8.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `description` | `description` | `String` |

### `iFTuvFS8v3eKDEbJagFac`

`ru/gazprombank/android/mobilebank/iFTuvFS8v3eKDEbJagFac.java` - class

| Field | JSON | Type |
|---|---|---|
| `minVersion` | `minVersion` | `String` |
| `link` | `link` | `Hxp7cgpylxLOkTXDOpqpVUo71` |
| `items` | `items` | `List<CrUrKONv14urtbMVhC>` |
| `errorText` | `errorText` | `String` |
| `withdrawalFromSource` | `withdrawalFromSource` | `Boolean` |
| `maxVersion` | `maxVersion` | `String` |
| `bottomSheet` | `bottomSheet` | `j9a0` |
| `lowTitle` | `lowTitle` | `String` |
| `lowSubtitle` | `lowSubtitle` | `String` |
| `lowValue` | `lowValue` | `String` |
| `title` | `title` | `String` |
| `comboCoefficient` | `comboCoef` | `BigDecimal` |

### `ig6`

`ru/gazprombank/android/mobilebank/ig6.java` - class

| Field | JSON | Type |
|---|---|---|
| `extId` | `extId` | `String` |

### `ig7`

`ru/gazprombank/android/mobilebank/ig7.java` - class

| Field | JSON | Type |
|---|---|---|
| `clientId` | `clientId` | `String` |
| `scope` | `scope` | `String` |

### `igr`

`ru/gazprombank/android/mobilebank/igr.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `bank` | `bank` | `m6sQJKIhVKfau0veGTFg` |
| `requestStatus` | `requestStatus` | `String` |
| `nspkRequestTime` | `nspkRequestTime` | `String` |
| `clientName` | `clientName` | `String` |
| `amount` | `amount` | `String` |
| `currency` | `currency` | `String` |

### `ih00`

`ru/gazprombank/android/mobilebank/ih00.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `productBenefitConditions` | `productBenefitConditions` | `List<hi00>` |
| `action` | `action` | `YrLeJuo25FZdtQqZGSm0oXWA` |
| `colorTitle` | `colorTitle` | `String` |
| `description` | `description` | `String` |
| `colorDescription` | `colorDescription` | `String` |

### `ih40`

`ru/gazprombank/android/mobilebank/ih40.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `String` |
| `value` | `value` | `String` |

### `ihv`

`ru/gazprombank/android/mobilebank/ihv.java` - class

| Field | JSON | Type |
|---|---|---|
| `isPaid` | `isPaid` | `boolean` |
| `message` | `message` | `String` |
| `repaymentSource` | `repaymentSource` | `wi50` |

### `ihw`

`ru/gazprombank/android/mobilebank/ihw.java` - class

| Field | JSON | Type |
|---|---|---|
| `number` | `number` | `int` |
| `categoryPlan` | `categoryPlan` | `jhw` |
| `monthNumber` | `monthNumber` | `int` |
| `year` | `year` | `int` |
| `amount` | `amount` | `zmkTOpLAyUM` |

### `ii10`

`ru/gazprombank/android/mobilebank/ii10.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `code` | `String` |
| `severity` | `severity` | `String` |
| `displayMessage` | `displayMessage` | `String` |

### `IImageLoader`

`ru/bgs/pcm/core/media/IImageLoader.java` - interface

| Field | JSON | Type |
|---|---|---|

### `iis`

`ru/gazprombank/android/mobilebank/iis.java` - class

| Field | JSON | Type |
|---|---|---|
| `appNumber` | `appNumber` | `String` |

### `ij3`

`ru/gazprombank/android/mobilebank/ij3.java` - class

| Field | JSON | Type |
|---|---|---|
| `operation` | `operation` | `CrUrKONv14urtbMVhC` |

### `IjCucFVZfe`

`ru/gazprombank/android/mobilebank/IjCucFVZfe.java` - class

| Field | JSON | Type |
|---|---|---|
| `uuid` | `uuid` | `String` |
| `text` | `text` | `String` |
| `colorText` | `colorText` | `String` |
| `detailInfoBannersPoints` | `detailInfoBannersPoints` | `List<EK3724qrFiffvQMsjWTTPJDua>` |

### `IJDKRUK7ucl3`

`ru/gazprombank/android/mobilebank/IJDKRUK7ucl3.java` - class

| Field | JSON | Type |
|---|---|---|
| `filters` | `filters` | `List<ge6zGjeLcYpFXnWEc4AYBZ>` |

### `ije0`

`ru/gazprombank/android/mobilebank/ije0.java` - class

| Field | JSON | Type |
|---|---|---|
| `templates` | `templates` | `List<nge0>` |

### `IJVuSK1U5G2K7CEW2uzDsN`

`ru/gazprombank/android/mobilebank/IJVuSK1U5G2K7CEW2uzDsN.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |

### `ijx`

`ru/gazprombank/android/mobilebank/ijx.java` - class

| Field | JSON | Type |
|---|---|---|
| `merchantPointName` | `merchantPointName` | `String` |
| `numberTransactions` | `numberTransactions` | `int` |
| `totalAmount` | `totalAmount` | `zmkTOpLAyUM` |
| `icon` | `icon` | `vkw` |

### `ik`

`ru/gazprombank/android/mobilebank/ik.java` - class

| Field | JSON | Type |
|---|---|---|
| `orderId` | `orderId` | `String` |

### `iKbfELeGadaIRJBQ841UXGAL`

`ru/gazprombank/android/mobilebank/iKbfELeGadaIRJBQ841UXGAL.java` - class

| Field | JSON | Type |
|---|---|---|
| `orderId` | `orderId` | `String` |
| `ticker` | `ticker` | `String` |
| `status` | `status` | `f39HgWIKsE891bxcxGjsh97` |
| `currency` | `currency` | `String` |
| `amount` | `amount` | `double` |
| `icon` | `icon` | `String` |
| `name` | `name` | `String` |
| `offeringEndDate` | `offeringEndDate` | `String` |

### `IKD84Z5rybhb74Da5Nz0Cc`

`ru/gazprombank/android/mobilebank/IKD84Z5rybhb74Da5Nz0Cc.java` - class

| Field | JSON | Type |
|---|---|---|
| `segmentSubtypeCode` | `segmentSubtypeCode` | `String` |

### `ikf`

`ru/gazprombank/android/mobilebank/ikf.java` - class

| Field | JSON | Type |
|---|---|---|
| `contract` | `contract` | `Hxp7cgpylxLOkTXDOpqpVUo71` |

### `ikh0`

`ru/gazprombank/android/mobilebank/ikh0.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `parameters` | `parameters` | `List<nkh0>` |
| `orderNumber` | `orderNumber` | `String` |
| `name` | `name` | `String` |
| `details` | `details` | `String` |
| `image` | `image` | `String` |

### `ilNtBPGX2A61gJg`

`ru/gazprombank/android/mobilebank/ilNtBPGX2A61gJg.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |

### `ILogger`

`ru/bgs/pcm/utils/logger/ILogger.java` - interface

| Field | JSON | Type |
|---|---|---|

### `ImagePosition`

`ru/gazprombank/mobile/bank/feature_storefront/product/data/model/dto/AdditionalProductsBanner.java` - class

| Field | JSON | Type |
|---|---|---|
| `RIGHT` | `RIGHT` | `enum` |
| `CENTER` | `CENTER` | `enum` |

### `ImagePositionType`

`ru/gazprombank/mobile/bank/featureslides/data/model/CategoryModel.java` - class

| Field | JSON | Type |
|---|---|---|
| `TOP` | `top` | `enum` |
| `BOTTOM` | `bottom` | `enum` |

### `imh`

`ru/gazprombank/android/mobilebank/imh.java` - class

| Field | JSON | Type |
|---|---|---|
| `lat` | `lat` | `double` |
| `lng` | `lng` | `double` |

### `Info`

`ru/gazprombank/mobile/bank/core_network/model/baseresponse/Info.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `message` | `message` | `String` |
| `params` | `params` | `List<ResponseParams>` |
| `severity` | `severity` | `String` |

### `InfoResponse`

`ru/gazprombank/mobile/bank/feature_private_service_package/data/model/InfoResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `Type` |
| `content` | `content` | `String` |
| `name` | `name` | `String` |
| `metrics` | `metrics` | `Metrics` |

### `InformerButtonType`

`ru/gazprombank/mobile/bank/feature_mortgage_insurance/data/model/InformerButtonType.java` - class

| Field | JSON | Type |
|---|---|---|
| `EMAIL` | `email` | `enum` |
| `INFO` | `info` | `enum` |

### `InformerResponse`

`ru/gazprombank/mobile/bank/feature_private_service_package/data/model/InformerResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `text` | `text` | `String` |
| `type` | `type` | `InformerType` |
| `metrics` | `metrics` | `Metrics` |

### `InformerType`

`ru/gazprombank/mobile/bank/feature_private_service_package/data/model/InformerResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `INFO` | `info` | `enum` |
| `ATTENTION` | `attention` | `enum` |
| `ERROR` | `error` | `enum` |

### `iNI5UYU5QyDDahiS545I4qY`

`ru/gazprombank/android/mobilebank/iNI5UYU5QyDDahiS545I4qY.java` - class

| Field | JSON | Type |
|---|---|---|
| `url` | `url` | `String` |
| `displayName` | `displayName` | `String` |

### `InitSignRequest`

`ru/gazprombank/mobile/bank/digital_ruble/feature_accept_docs/data/InitSignRequest.java` - class

| Field | JSON | Type |
|---|---|---|
| `signCodeRequest` | `signCodeRequest` | `String` |

### `InnerContentDto`

`ru/gazprombank/mobile/bank/chat/internal/data/model/InnerContentDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `questions` | `questions` | `List<QuestionDto>` |
| `hideAfter` | `hideAfter` | `Integer` |
| `maxSize` | `maxSize` | `Double` |
| `fileExtensions` | `fileExtensions` | `List<String>` |

### `Input`

`ru/gazprombank/mobile/bank/core_network/model/Input.java` - class

| Field | JSON | Type |
|---|---|---|
| `name` | `name` | `String` |
| `value` | `value` | `Object` |

### `InstanceCreator`

`com/google/gson/InstanceCreator.java` - interface

| Field | JSON | Type |
|---|---|---|

### `InsuranceProductsConsentResponse`

`ru/gazprombank/mobile/bank/insuranceserviceproducts/data/api/response/InsuranceProductsConsentResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `consent` | `consent` | `Boolean` |

### `InsuranceServiceBlockResponse`

`ru/gazprombank/mobile/bank/insuranceserviceproducts/data/api/response/InsuranceServiceBlockResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `items` | `items` | `List<InsuranceServiceItemResponse>` |
| `title` | `title` | `String` |

### `InsuranceServiceDataResponse`

`ru/gazprombank/mobile/bank/insuranceserviceproducts/data/api/response/InsuranceServiceDataResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `data` | `data` | `InsuranceServiceResponse` |
| `status` | `status` | `String` |

### `InsuranceServiceItemResponse`

`ru/gazprombank/mobile/bank/insuranceserviceproducts/data/api/response/InsuranceServiceItemResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `title` | `title` | `String` |
| `tagName` | `tagName` | `String` |
| `icon` | `icon` | `String` |
| `androidLink` | `androidLink` | `Link` |
| `linkIb` | `linkIb` | `String` |

### `InsuranceServiceResponse`

`ru/gazprombank/mobile/bank/insuranceserviceproducts/data/api/response/InsuranceServiceResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `insuranceBlocks` | `insuranceBlocks` | `List<InsuranceServiceBlockResponse>` |
| `myProducts` | `myProducts` | `MyProductsResponse` |
| `title` | `title` | `String` |

### `Interceptor`

`okhttp3/Interceptor.java` - interface

| Field | JSON | Type |
|---|---|---|

### `IntroSlidesAction`

`ru/gazprombank/mobile/bank/feature_storefront/product/data/model/dto/IntroSlidesAction.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `ActionType` |
| `title` | `title` | `String` |
| `callType` | `callType` | `CallType` |
| `target` | `target` | `String` |

### `IntroSlidesCategory`

`ru/gazprombank/mobile/bank/feature_storefront/product/data/model/dto/IntroSlidesCategory.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `imagePosition` | `imagePosition` | `ImagePosition` |
| `bannerType` | `bannerType` | `BannerType` |
| `bannerImage` | `bannerImage` | `String` |
| `colorDescription` | `colorDescription` | `String` |
| `title` | `title` | `String` |
| `tabs` | `tabs` | `List<w7c0>` |
| `color` | `color` | `String` |
| `action` | `action` | `IntroSlidesCategoryAction` |
| `location` | `location` | `String` |
| `colorTitle` | `colorTitle` | `String` |
| `description` | `description` | `String` |

### `IntroSlidesCategoryAction`

`ru/gazprombank/mobile/bank/feature_storefront/product/data/model/dto/IntroSlidesCategoryAction.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `ActionType` |
| `callType` | `callType` | `CallType` |
| `target` | `target` | `String` |

### `ir30`

`ru/gazprombank/android/mobilebank/ir30.java` - class

| Field | JSON | Type |
|---|---|---|
| `maxDisplayedValue` | `maxDisplayedValue` | `Integer` |
| `chips` | `chips` | `List<yn30>` |

### `irp`

`ru/gazprombank/android/mobilebank/irp.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `value` | `value` | `String` |

### `is90`

`ru/gazprombank/android/mobilebank/is90.java` - class

| Field | JSON | Type |
|---|---|---|
| `orderId` | `orderId` | `String` |
| `order4Client` | `order4Client` | `String` |

### `Item`

`ru/gazprombank/mobile/bank/digital_ruble/feature_autotransaction/data/model/AutoTranDetailsData.java` - class

| Field | JSON | Type |
|---|---|---|
| `amount` | `amount` | `String` |
| `executeDateTime` | `executeDatetime` | `String` |
| `executeErrorReasonCode` | `executeErrorReasonCode` | `String` |
| `executionStatus` | `executeStatus` | `String` |

### `ItemLeftPartResponse`

`ru/gazprombank/mobile/bank/feature_private_service_package/data/model/ItemLeftPartResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `icon` | `icon` | `String` |
| `image` | `image` | `String` |
| `counter` | `counter` | `Integer` |
| `fileExtension` | `fileExtension` | `FileExtension` |

### `ItemResponse`

`ru/gazprombank/mobile/bank/feature_private_service_package/data/model/ItemResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `metrics` | `metrics` | `Metrics` |
| `cell` | `cell` | `EPXvIYGroK6` |
| `type` | `type` | `ItemTypeResponse` |
| `bottomText` | `bottomText` | `KTWP9ioabUz6DEb8fUR1` |
| `additionalText` | `additionalText` | `String` |
| `valueTag` | `valueTag` | `String` |
| `privilegeCode` | `privilegeCode` | `String` |
| `progress` | `progress` | `Integer` |
| `advantages` | `advantages` | `List<EPXvIYGroK6>` |
| `extraText` | `extraText` | `String` |
| `value` | `value` | `String` |
| `extId` | `extId` | `String` |
| `subtitle` | `subtitle` | `String` |
| `privilegeName` | `privilegeName` | `String` |
| `action` | `action` | `ki1ylXQ2rBLIMM2BOXut8pZ` |
| `status` | `status` | `String` |
| `image` | `image` | `String` |
| `right` | `right` | `ntg` |
| `label` | `label` | `String` |
| `statusState` | `statusState` | `String` |
| `title` | `title` | `String` |
| `subitems` | `subitems` | `List<ItemResponse>` |
| `left` | `left` | `ItemLeftPartResponse` |

### `ItemState`

`ru/gazprombank/mobile/bank/generator/compose/view/file_uploader_entry/FileUploaderEntryViewState.java` - class

| Field | JSON | Type |
|---|---|---|
| `UPLOADING` | `UPLOADING` | `enum` |
| `DELETING` | `DELETING` | `enum` |
| `UPLOADED_SUCCESS` | `UPLOADED_SUCCESS` | `enum` |
| `UPLOADED_SUCCESS_DATA` | `UPLOADED_SUCCESS_DATA` | `enum` |
| `UPLOADED_ERROR` | `UPLOADED_ERROR` | `enum` |

### `ItemType`

`ru/gazprombank/mobile/bank/generator/compose/view/file_uploader_entry/FileUploaderEntryViewState.java` - class

| Field | JSON | Type |
|---|---|---|
| `PDF` | `PDF` | `enum` |
| `IMAGE` | `IMAGE` | `enum` |

### `ItemTypeResponse`

`ru/gazprombank/mobile/bank/feature_private_service_package/data/model/ItemTypeResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `CELL` | `cell` | `enum` |
| `CARD_CELL` | `cardCell` | `enum` |
| `ACCRUALS_CELL` | `accrualsCell` | `enum` |
| `CARD_INFO_BLOCK` | `cardInfoBlock` | `enum` |
| `CARD_CONDITIONS` | `cardConditions` | `enum` |
| `TOP_BENEFITS` | `topBenefits` | `enum` |
| `SEGMENT` | `segment` | `enum` |

### `itg`

`ru/gazprombank/android/mobilebank/itg.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `title` | `title` | `String` |

### `IValue`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/request/IValue.java` - interface

| Field | JSON | Type |
|---|---|---|

### `ivyiyJSRR6B`

`ru/gazprombank/android/mobilebank/ivyiyJSRR6B.java` - class

| Field | JSON | Type |
|---|---|---|
| `callType` | `callType` | `String` |
| `target` | `target` | `String` |

### `IvzMHraN3yyumo6Crqc`

`ru/gazprombank/android/mobilebank/IvzMHraN3yyumo6Crqc.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `belongs` | `belong` | `List<CrUrKONv14urtbMVhC>` |
| `link` | `link` | `String` |
| `status` | `status` | `String` |
| `isRequired` | `isRequired` | `boolean` |

### `iw3`

`ru/gazprombank/android/mobilebank/iw3.java` - class

| Field | JSON | Type |
|---|---|---|
| `status` | `status` | `String` |
| `dateIssuedEnd` | `dateIssuedEnd` | `String` |
| `addressId` | `address` | `String` |
| `activationCode` | `activationCode` | `String` |
| `tariffPlanId` | `tariffPlanId` | `String` |

### `Iw88JIrhsMIq9wzPhRNfDtDVl`

`ru/gazprombank/android/mobilebank/Iw88JIrhsMIq9wzPhRNfDtDVl.java` - class

| Field | JSON | Type |
|---|---|---|
| `displayName` | `displayName` | `String` |
| `tariffs` | `tariff` | `List<TCUsRtDr6xsWp8>` |

### `iwy`

`ru/gazprombank/android/mobilebank/iwy.java` - class

| Field | JSON | Type |
|---|---|---|
| `value` | `value` | `String` |
| `type` | `type` | `String` |

### `ixm`

`ru/gazprombank/android/mobilebank/ixm.java` - class

| Field | JSON | Type |
|---|---|---|
| `requestId` | `requestId` | `String` |
| `status` | `status` | `String` |

### `ixw`

`ru/gazprombank/android/mobilebank/ixw.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `text` | `text` | `String` |
| `input` | `input` | `b6x` |

### `iy6`

`ru/gazprombank/android/mobilebank/iy6.java` - class

| Field | JSON | Type |
|---|---|---|
| `broker` | `broker` | `String` |
| `accounts` | `accounts` | `by6` |
| `products` | `products` | `gy6` |

### `IYo5Tf9Af7gSpDP7`

`ru/gazprombank/android/mobilebank/IYo5Tf9Af7gSpDP7.java` - class

| Field | JSON | Type |
|---|---|---|
| `defaultUrlShortTariff` | `defaultUrlShortTariff` | `String` |
| `gpbPlusConditionURL` | `gpbPlusConditionURL` | `String` |
| `gpbPlusTariffURL` | `gpbPlusTariffURL` | `String` |

### `iz6`

`ru/gazprombank/android/mobilebank/iz6.java` - class

| Field | JSON | Type |
|---|---|---|
| `filters` | `filters` | `List<jz6>` |
| `group` | `group` | `kz6` |

### `j0`

`ru/bgs/pcm/j0.java` - class

| Field | JSON | Type |
|---|---|---|

### `j0n`

`ru/gazprombank/android/mobilebank/j0n.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `buttonType` | `buttonType` | `InformerButtonType` |
| `buttonName` | `buttonName` | `String` |
| `isButtonVisible` | `isButtonShowed` | `Boolean` |
| `isExpiration` | `isExpiration` | `Boolean` |
| `subTitle` | `subtitle` | `String` |
| `description` | `description` | `dze` |
| `hasIcon` | `isIcon` | `Boolean` |

### `j130`

`ru/gazprombank/android/mobilebank/j130.java` - class

| Field | JSON | Type |
|---|---|---|
| `name` | `name` | `String` |
| `id` | `id` | `String` |

### `j17`

`ru/gazprombank/android/mobilebank/j17.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `name` | `name` | `String` |

### `J2M952WY5pwtUAtSGoJXilBHuvEt`

`ru/gazprombank/android/mobilebank/J2M952WY5pwtUAtSGoJXilBHuvEt.java` - class

| Field | JSON | Type |
|---|---|---|
| `draftId` | `draftId` | `String` |
| `method` | `method` | `String` |

### `j310`

`ru/gazprombank/android/mobilebank/j310.java` - class

| Field | JSON | Type |
|---|---|---|
| `label` | `label` | `String` |
| `action` | `action` | `ef00` |
| `value` | `value` | `String` |
| `leftIconType` | `leftIconType` | `String` |
| `leftIconPath` | `leftIconPath` | `String` |

### `j4z`

`ru/gazprombank/android/mobilebank/j4z.java` - class

| Field | JSON | Type |
|---|---|---|
| `guid` | `guid` | `String` |
| `office` | `office` | `ztp` |
| `length` | `length` | `Integer` |
| `userName` | `userName` | `String` |
| `visitStartDate` | `visitStartDate` | `Date` |
| `preRegistrationId` | `preRegistrationId` | `String` |
| `patronymic` | `patronymic` | `String` |
| `preRegChannel` | `preRegChannel` | `String` |
| `clientName` | `clientName` | `String` |
| `fullNumber` | `fullNumber` | `String` |
| `officeBranchName` | `officeBranchName` | `String` |
| `createdDate` | `createdDate` | `String` |
| `status` | `status` | `hwb0` |
| `visitService` | `visitService` | `lwi0` |
| `surname` | `surname` | `String` |
| `name` | `name` | `String` |

### `j650`

`ru/gazprombank/android/mobilebank/j650.java` - class

| Field | JSON | Type |
|---|---|---|
| `scenarioId` | `scenarioId` | `String` |

### `j6maU2Xo1MCkC8UEBfAcJ72GG`

`ru/gazprombank/android/mobilebank/j6maU2Xo1MCkC8UEBfAcJ72GG.java` - class

| Field | JSON | Type |
|---|---|---|
| `scheme` | `scheme` | `String` |
| `dbkKoPublicUri` | `dbkKoPublicUri` | `String` |
| `dboKoUri` | `dboKoUri` | `String` |
| `adapterUri` | `adapterUri` | `String` |
| `title` | `title` | `String` |
| `infoSystem` | `infoSystem` | `String` |
| `presenting` | `presenting` | `String` |

### `j8j0`

`ru/gazprombank/android/mobilebank/j8j0.java` - class

| Field | JSON | Type |
|---|---|---|
| `values` | `values` | `List<k8j0>` |

### `j990`

`ru/gazprombank/android/mobilebank/j990.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `shortDescription` | `shortDescription` | `String` |
| `fullDescription` | `fullDescription` | `q990` |

### `j9a0`

`ru/gazprombank/android/mobilebank/j9a0.java` - class

| Field | JSON | Type |
|---|---|---|
| `bottomSheetHeader` | `bottomSheetHeader` | `i9a0` |
| `banners` | `banners` | `List<a9a0>` |
| `informers` | `informers` | `List<iaa0>` |
| `cells` | `cells` | `List<p9a0>` |
| `cards` | `cards` | `List<m9a0>` |
| `headers` | `headers` | `List<aaa0>` |
| `textBlocks` | `textBlocks` | `List<dba0>` |
| `links` | `links` | `List<maa0>` |

### `j9g`

`ru/gazprombank/android/mobilebank/j9g.java` - class

| Field | JSON | Type |
|---|---|---|
| `contractNumber` | `contractNumber` | `String` |
| `companyName` | `companyName` | `String` |
| `clientPositionCash` | `clientPositionCash` | `List<zmkTOpLAyUM>` |
| `applicationLink` | `applicationLink` | `String` |
| `applicationName` | `applicationName` | `String` |
| `clientName` | `clientName` | `String` |
| `statusCode` | `statusCode` | `String` |
| `contractCreationDate` | `contractCreationDate` | `String` |
| `changePerc` | `changePerc` | `String` |
| `extId` | `extId` | `String` |
| `statusName` | `statusName` | `String` |
| `change` | `change` | `List<zmkTOpLAyUM>` |
| `amount` | `amount` | `List<zmkTOpLAyUM>` |
| `typeCode` | `typeCode` | `String` |
| `typeName` | `typeName` | `String` |

### `jaa0`

`ru/gazprombank/android/mobilebank/jaa0.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `String` |
| `urlText` | `urlText` | `String` |
| `url` | `url` | `String` |

### `java`

`ru/bgs/pcm/k0.java` - class

| Field | JSON | Type |
|---|---|---|

### `jbe0`

`ru/gazprombank/android/mobilebank/jbe0.java` - class

| Field | JSON | Type |
|---|---|---|
| `regionCode` | `regionCode` | `String` |

### `jCc3uo2nZmWFz92D1ftLPgludQL`

`ru/gazprombank/android/mobilebank/jCc3uo2nZmWFz92D1ftLPgludQL.java` - class

| Field | JSON | Type |
|---|---|---|
| `dateFrom` | `dateFrom` | `String` |
| `dateTo` | `dateTo` | `String` |
| `extIds` | `extIds` | `List<String>` |

### `jd70`

`ru/gazprombank/android/mobilebank/jd70.java` - class

| Field | JSON | Type |
|---|---|---|
| `scenarioId` | `scenarioId` | `String` |

### `jd9`

`ru/gazprombank/android/mobilebank/jd9.java` - class

| Field | JSON | Type |
|---|---|---|
| `featureCode` | `featureCode` | `String` |
| `code` | `code` | `String` |
| `signedDate` | `signedDate` | `String` |
| `signed` | `signed` | `Boolean` |

### `jdb0`

`ru/gazprombank/android/mobilebank/jdb0.java` - class

| Field | JSON | Type |
|---|---|---|
| `minVersion` | `minVersion` | `String` |
| `errorNoMoneyMinRest` | `errorNoMoneyMinRest` | `String` |
| `errorNoMoney` | `errorNoMoney` | `String` |
| `errorEmpty` | `errorEmpty` | `String` |
| `icon` | `icon` | `String` |
| `maxVersion` | `maxVersion` | `String` |
| `states` | `states` | `List<dn3Mz87n8Q1m9TgIWgDZ>` |
| `products` | `products` | `Zrfra1t6iUDdZ6tWkaNI` |
| `label` | `label` | `String` |
| `title` | `title` | `String` |

### `JeupjddxyL`

`ru/gazprombank/android/mobilebank/JeupjddxyL.java` - class

| Field | JSON | Type |
|---|---|---|
| `image` | `image` | `Sj2Y6B6ihFF28F0` |
| `title` | `title` | `String` |
| `description` | `description` | `String` |

### `jf20`

`ru/gazprombank/android/mobilebank/jf20.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `backgroundColor` | `backgroundColor` | `String` |
| `icon` | `icon` | `String` |

### `jf9`

`ru/gazprombank/android/mobilebank/jf9.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `items` | `items` | `List<lf9>` |

### `jfq`

`ru/gazprombank/android/mobilebank/jfq.java` - class

| Field | JSON | Type |
|---|---|---|
| `features` | `features` | `List<cfq>` |

### `jg6`

`ru/gazprombank/android/mobilebank/jg6.java` - class

| Field | JSON | Type |
|---|---|---|
| `active` | `active` | `Boolean` |

### `jg7`

`ru/gazprombank/android/mobilebank/jg7.java` - class

| Field | JSON | Type |
|---|---|---|
| `authCode` | `code` | `String` |

### `jgr`

`ru/gazprombank/android/mobilebank/jgr.java` - class

| Field | JSON | Type |
|---|---|---|
| `values` | `values` | `List<sdi0>` |

### `JGRvBXkpqUq`

`ru/gazprombank/android/mobilebank/JGRvBXkpqUq.java` - class

| Field | JSON | Type |
|---|---|---|
| `trustedSender` | `trustedSender` | `String` |

### `JGUrlMihHz`

`ru/gazprombank/android/mobilebank/JGUrlMihHz.java` - class

| Field | JSON | Type |
|---|---|---|
| `typeName` | `typeName` | `String` |
| `isBiometryConnected` | `isBiometryConnected` | `Boolean` |

### `jgw`

`ru/gazprombank/android/mobilebank/jgw.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `description` | `description` | `String` |

### `JGXU4YRgqDZsyY9PHgkKr`

`ru/gazprombank/android/mobilebank/JGXU4YRgqDZsyY9PHgkKr.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `assets` | `assets` | `List<Mj0pQJKMOtbmxI8a0ytZUjgJIGR>` |
| `totalAmount` | `totalAmount` | `zmkTOpLAyUM` |
| `showDetails` | `showDetails` | `Boolean` |
| `nameForClients` | `nameForClients` | `String` |
| `charCode` | `charCode` | `String` |

### `jh00`

`ru/gazprombank/android/mobilebank/jh00.java` - class

| Field | JSON | Type |
|---|---|---|
| `uuid` | `uuid` | `String` |
| `productBanners` | `productBanners` | `List<ProductBannerModel>` |
| `action` | `action` | `Action` |
| `title` | `title` | `String` |
| `titleStyle` | `titleStyle` | `String` |
| `backgroundStyle` | `backgroundStyle` | `String` |

### `jhw`

`ru/gazprombank/android/mobilebank/jhw.java` - class

| Field | JSON | Type |
|---|---|---|
| `planAmount` | `planAmount` | `Long` |
| `diff` | `diff` | `Long` |
| `indicator` | `indicator` | `khw` |

### `ji1OR2X9lAHgs`

`ru/gazprombank/android/mobilebank/ji1OR2X9lAHgs.java` - class

| Field | JSON | Type |
|---|---|---|
| `serviceRatePoints` | `serviceRatePoints` | `List<lJCrFiCYIewH2L>` |
| `ratePoints` | `ratePoints` | `List<umGbkMzZfg002OkkM6yy>` |

### `jIDjlG4atP1p`

`ru/gazprombank/android/mobilebank/jIDjlG4atP1p.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `bonusBanners` | `bonusBanners` | `List<String>` |

### `JiFJqskKdbQJjKu7rhDXH`

`ru/gazprombank/android/mobilebank/JiFJqskKdbQJjKu7rhDXH.java` - class

| Field | JSON | Type |
|---|---|---|
| `limitGroups` | `limits` | `List<hpn0ju6PrPbgKNfvdCL2bTb6s>` |

### `jis`

`ru/gazprombank/android/mobilebank/jis.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `params` | `params` | `List<gis>` |
| `subtitle` | `subtitle` | `String` |
| `informer` | `informer` | `String` |
| `paramsTitle` | `paramsTitle` | `String` |

### `jix`

`ru/gazprombank/android/mobilebank/jix.java` - class

| Field | JSON | Type |
|---|---|---|
| `filter` | `filter` | `nix` |

### `jj3`

`ru/gazprombank/android/mobilebank/jj3.java` - class

| Field | JSON | Type |
|---|---|---|
| `cardDetail` | `cardDetail` | `String` |

### `jJwidD6ZqQJNzGHEMoYmQMCm`

`ru/gazprombank/android/mobilebank/jJwidD6ZqQJNzGHEMoYmQMCm.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `int` |
| `text` | `text` | `String` |
| `isBullet` | `isBullet` | `Boolean` |

### `jlj0`

`ru/gazprombank/android/mobilebank/jlj0.java` - class

| Field | JSON | Type |
|---|---|---|
| `orderId` | `orderId` | `String` |

### `jN1Qc0hFD2i4Jfyt`

`ru/gazprombank/android/mobilebank/jN1Qc0hFD2i4Jfyt.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `icon` | `icon` | `String` |
| `action` | `action` | `Action` |

### `jof`

`ru/gazprombank/android/mobilebank/jof.java` - class

| Field | JSON | Type |
|---|---|---|
| `image` | `image` | `String` |
| `aboutCompany` | `aboutCompany` | `CrUrKONv14urtbMVhC` |
| `widgets` | `widgets` | `List<ukqZLikhWGdz43CyNUuxmpS0kn573>` |
| `tariffCalculator` | `tariffCalculator` | `i3wg5wKaKvwdQ4PxY9WZDo5k2gDv` |
| `serviceAdvantages` | `serviceAdvantages` | `jp9lr5L1lFdEoiUIV4VyVd2VC76` |
| `title` | `title` | `String` |
| `faq` | `faq` | `dn3Mz87n8Q1m9TgIWgDZ` |
| `additionalBottomSheets` | `additionalBottomSheets` | `Hxp7cgpylxLOkTXDOpqpVUo71` |
| `subtitle` | `subtitle` | `String` |
| `actionName` | `actionName` | `String` |

### `jp9lr5L1lFdEoiUIV4VyVd2VC76`

`ru/gazprombank/android/mobilebank/jof.java` - class

| Field | JSON | Type |
|---|---|---|
| `blockName` | `blockName` | `String` |
| `advantages` | `advantage` | `List<sJZAY15P3ZpovH6yaM>` |

### `jpdkpjRje2ra1nBILtkJj`

`ru/gazprombank/android/mobilebank/jpdkpjRje2ra1nBILtkJj.java` - class

| Field | JSON | Type |
|---|---|---|
| `screenType` | `screenType` | `String` |
| `title` | `title` | `String` |
| `screenElements` | `screenElements` | `List<nh70>` |

### `jsb0`

`ru/gazprombank/android/mobilebank/jsb0.java` - class

| Field | JSON | Type |
|---|---|---|
| `status` | `status` | `String` |
| `actualityDate` | `actuality_date` | `Long` |
| `registrationDate` | `registration_date` | `Long` |
| `liquidationDate` | `liquidation_date` | `Long` |

### `JsonAdapterAnnotationTypeAdapterFactory`

`com/google/gson/internal/bind/JsonAdapterAnnotationTypeAdapterFactory.java` - class

| Field | JSON | Type |
|---|---|---|
| `adapterFactoryMap` | `adapterFactoryMap` | `ConcurrentMap<Class<?>, TypeAdapterFactory>` |
| `constructorConstructor` | `constructorConstructor` | `ConstructorConstructor` |

### `JsonElement`

`com/google/gson/JsonElement.java` - class

| Field | JSON | Type |
|---|---|---|

### `JsonMemberPrivate`

`ru/gazprombank/mobile/bank/feature_products_api/card/data/model/JsonMemberPrivate.java` - class

| Field | JSON | Type |
|---|---|---|
| `expDate` | `expDate` | `String` |

### `JsonObject`

`com/google/gson/JsonObject.java` - class

| Field | JSON | Type |
|---|---|---|
| `members` | `members` | `LinkedTreeMap<String, JsonElement>` |

### `jtc0`

`ru/gazprombank/android/mobilebank/jtc0.java` - class

| Field | JSON | Type |
|---|---|---|
| `action` | `action` | `YrLeJuo25FZdtQqZGSm0oXWA` |
| `uuid` | `uuid` | `String` |
| `partnerBanners` | `partnerBanners` | `List<oku>` |
| `logoImage` | `logoImage` | `String` |
| `colorSubscriptionDescription` | `colorSubscriptionDescription` | `String` |
| `colorSubscriptionTitle` | `colorSubscriptionTitle` | `String` |
| `defaultSegment` | `defaultSegment` | `String` |
| `subscriptionTitle` | `subscriptionTitle` | `String` |
| `visible` | `visible` | `Boolean` |
| `colorTitle` | `colorTitle` | `String` |
| `tab` | `tab` | `String` |
| `subscriptionDescription` | `subscriptionDescription` | `String` |
| `bannerImage` | `bannerImage` | `String` |
| `title` | `title` | `String` |
| `gradientColorBackground` | `gradientColorBackground` | `String` |
| `colorBackground` | `colorBackground` | `String` |
| `tabStatus` | `tabStatus` | `String` |
| `position` | `position` | `Integer` |

### `JTjk60c6XpCdlgulzUMxxRUlfp`

`ru/gazprombank/android/mobilebank/JTjk60c6XpCdlgulzUMxxRUlfp.java` - class

| Field | JSON | Type |
|---|---|---|
| `typeClientCategory` | `typeClientCategory` | `String` |
| `promotions` | `promotions` | `List<ATPNYUESof0XIuw05QJ>` |

### `JtXFugSog2YKFK6DhFwvdT9Ksbe`

`ru/gazprombank/android/mobilebank/JtXFugSog2YKFK6DhFwvdT9Ksbe.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `items` | `items` | `List<E5ovLvCQJYCsC2p>` |

### `JucgWfzH0LeRsjjO7Ni8hM1s9uR`

`ru/gazprombank/android/mobilebank/JucgWfzH0LeRsjjO7Ni8hM1s9uR.java` - class

| Field | JSON | Type |
|---|---|---|
| `clientContext` | `clientContext` | `A4wPUS9A8Zu4argYAAIwC` |

### `juSazoFf3hy4`

`ru/gazprombank/android/mobilebank/juSazoFf3hy4.java` - class

| Field | JSON | Type |
|---|---|---|
| `tipId` | `tipId` | `String` |
| `deeplink` | `deeplink` | `String` |
| `header` | `header` | `String` |
| `text` | `text` | `String` |
| `icon` | `icon` | `String` |

### `jvj0`

`ru/gazprombank/android/mobilebank/jvj0.java` - class

| Field | JSON | Type |
|---|---|---|
| `timeFrom` | `timeFrom` | `String` |
| `timeTo` | `timeTo` | `String` |
| `lunchBreakFrom` | `lunchBreakFrom` | `String` |
| `lunchBreakTo` | `lunchBreakTo` | `String` |

### `jw10`

`ru/gazprombank/android/mobilebank/jw10.java` - class

| Field | JSON | Type |
|---|---|---|
| `uuid` | `uuid` | `String` |
| `colorDescription` | `colorDescription` | `String` |
| `description` | `description` | `String` |
| `title` | `title` | `String` |
| `colorTitle` | `colorTitle` | `String` |
| `bannerImage` | `bannerImage` | `String` |

### `jW8IBUSuqJuDlwSTBHrU`

`ru/gazprombank/android/mobilebank/jW8IBUSuqJuDlwSTBHrU.java` - class

| Field | JSON | Type |
|---|---|---|
| `screen` | `screen` | `ScreenModel` |

### `jwi0`

`ru/gazprombank/android/mobilebank/jwi0.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |

### `jy6`

`ru/gazprombank/android/mobilebank/jy6.java` - class

| Field | JSON | Type |
|---|---|---|
| `meta` | `meta` | `MetaChannelInfo` |
| `data` | `data` | `CrUrKONv14urtbMVhC` |

### `JyKFfMIYOSyrzpAH`

`ru/gazprombank/android/mobilebank/JyKFfMIYOSyrzpAH.java` - class

| Field | JSON | Type |
|---|---|---|
| `estimatedIncome` | `estimatedIncome` | `Double` |
| `ticker` | `ticker` | `String` |
| `status` | `status` | `String` |
| `redemptionDate` | `redemptionDate` | `String` |
| `insurance` | `insurance` | `f50OKqORplkhmE` |
| `earlyRedemption` | `earlyRedemption` | `CCWNguLDgZQW` |
| `offeringSaleEndDate` | `offeringSaleEndDate` | `String` |
| `price` | `price` | `Double` |
| `documents` | `documents` | `List<aa30A6SkPAF68P>` |
| `name` | `name` | `String` |
| `paymentFrequency` | `paymentFrequency` | `f50OKqORplkhmE` |
| `offeringEndDate` | `offeringEndDate` | `String` |
| `currency` | `currency` | `String` |
| `interestRate` | `interestRate` | `double` |
| `interestRateType` | `interestRateType` | `f50OKqORplkhmE` |
| `issuer` | `issuer` | `Ic7OAfWc26HAcIcwT9lSgezl2Rj` |
| `hardCapAmount` | `hardcapAmount` | `double` |

### `jz6`

`ru/gazprombank/android/mobilebank/jz6.java` - class

| Field | JSON | Type |
|---|---|---|
| `categoryCode` | `categoryCode` | `String` |
| `kindCode` | `kindCode` | `String` |

### `K`

`ru/bgs/pcm/K.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `s0` |
| `b` | `b` | `String` |
| `c` | `c` | `String` |
| `d` | `d` | `String` |

### `k0u`

`ru/gazprombank/android/mobilebank/k0u.java` - class

| Field | JSON | Type |
|---|---|---|
| `urlCode` | `urlCode` | `String` |
| `extId` | `extId` | `String` |
| `scenario` | `scenario` | `ed70` |

### `k17`

`ru/gazprombank/android/mobilebank/k17.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `l17` |
| `description` | `description` | `d17` |
| `banks` | `banks` | `List<h17>` |
| `transferKind` | `kind` | `String` |
| `actions` | `actions` | `List<e17>` |
| `isConsent` | `isConsent` | `Boolean` |
| `card` | `card` | `i17` |
| `cards` | `cards` | `List<i17>` |

### `k2n`

`ru/gazprombank/android/mobilebank/k2n.java` - class

| Field | JSON | Type |
|---|---|---|
| `isProlongation` | `isProlongationButton` | `Boolean` |
| `appStatus` | `appStatus` | `a120` |
| `insurancePremium` | `insurancePremium` | `String` |
| `attemptCount` | `numberAttempts` | `Integer` |
| `requestId` | `requestId` | `String` |
| `title` | `messageHeader` | `String` |
| `carousel` | `carousel` | `List<String>` |
| `description` | `messageBody` | `String` |
| `buttonName` | `prolongationButtonName` | `String` |

### `k4z`

`ru/gazprombank/android/mobilebank/k4z.java` - class

| Field | JSON | Type |
|---|---|---|
| `key` | `key` | `String` |
| `link` | `link` | `String` |
| `value` | `value` | `String` |
| `office` | `office` | `String` |
| `parent` | `parent` | `String` |

### `k5n`

`ru/gazprombank/android/mobilebank/k5n.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `String` |
| `prompt` | `prompt` | `String` |
| `value` | `value` | `String` |

### `k650`

`ru/gazprombank/android/mobilebank/k650.java` - class

| Field | JSON | Type |
|---|---|---|
| `settlements` | `settlements` | `List<az90>` |

### `k6e0`

`ru/gazprombank/android/mobilebank/k6e0.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `value` | `value` | `String` |

### `K6joEgN1xZ`

`ru/gazprombank/android/mobilebank/K6joEgN1xZ.java` - class

| Field | JSON | Type |
|---|---|---|
| `actualDate` | `actualDate` | `String` |
| `creditLoans` | `creditLoans` | `List<po7jFFlkvdW8O4>` |
| `recommendations` | `recommendations` | `List<EmiBnVf83sNPCpyUFLAo8SPJ6HYat>` |
| `ratingLevel` | `ratingLevel` | `String` |
| `ratingLevelName` | `ratingLevelName` | `String` |
| `ratingDescription` | `ratingDescription` | `String` |

### `k8j0`

`ru/gazprombank/android/mobilebank/k8j0.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `value` | `value` | `String` |

### `k8v`

`ru/gazprombank/android/mobilebank/k8v.java` - class

| Field | JSON | Type |
|---|---|---|
| `listNumber` | `listNumber` | `Integer` |
| `dsBankIcon` | `dsBankaIcon` | `String` |
| `icon` | `icon` | `String` |
| `balance` | `balance` | `String` |
| `extCardId` | `extId` | `String` |
| `name` | `name` | `String` |
| `design` | `design` | `String` |
| `clientName` | `clientName` | `String` |
| `maskNum` | `maskNum` | `String` |

### `k9a0`

`ru/gazprombank/android/mobilebank/k9a0.java` - class

| Field | JSON | Type |
|---|---|---|
| `position` | `position` | `Integer` |
| `sourceSelector` | `sourceSelector` | `List<jdb0>` |
| `comboDeposits` | `comboDeposits` | `List<iFTuvFS8v3eKDEbJagFac>` |
| `insurances` | `insurances` | `List<kaa0>` |
| `bestConditions` | `bestConditions` | `f9a0` |
| `calcProfitTitle` | `calcProfitTitle` | `String` |
| `capitalizationSelector` | `capitalizationSelector` | `l9a0` |
| `showSingleTerm` | `showSingleTerm` | `Boolean` |
| `defaultConditionsData` | `defaultConditions` | `wiCqVGwtGEgBONGnVOpBC7E` |
| `visible` | `visible` | `Boolean` |
| `minRestSelector` | `minRestSelector` | `List<paa0>` |
| `infoBalanceRanges` | `infoBalanceRanges` | `List<caa0>` |
| `privilegeToggleContainer` | `privilegeToggleContainer` | `List<taa0>` |
| `payPercentSelector` | `payPercentSelector` | `saa0` |
| `sumSelector` | `sumSelector` | `aba0` |
| `termSelector` | `termSelector` | `bba0` |

### `kaa0`

`ru/gazprombank/android/mobilebank/kaa0.java` - class

| Field | JSON | Type |
|---|---|---|
| `minVersion` | `minVersion` | `String` |
| `bottomSheet` | `bottomSheet` | `j9a0` |
| `items` | `items` | `List<laa0>` |
| `errorText` | `errorText` | `String` |
| `maxVersion` | `maxVersion` | `String` |
| `title` | `title` | `String` |
| `link` | `link` | `maa0` |

### `kas`

`ru/gazprombank/android/mobilebank/kas.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `value` | `value` | `String` |

### `kB74TL8RbY4OZnZC3ySMdV`

`ru/gazprombank/android/mobilebank/kB74TL8RbY4OZnZC3ySMdV.java` - class

| Field | JSON | Type |
|---|---|---|
| `quantityIngot` | `quantityIngot` | `Value` |
| `quantityIngotLimit` | `quantityIngotLimit` | `Value` |

### `kbe0`

`ru/gazprombank/android/mobilebank/kbe0.java` - class

| Field | JSON | Type |
|---|---|---|
| `statuses` | `statuses` | `List<String>` |
| `tags` | `tags` | `List<String>` |

### `kd70`

`ru/gazprombank/android/mobilebank/kd70.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `name` | `name` | `String` |

### `kd9`

`ru/gazprombank/android/mobilebank/kd9.java` - class

| Field | JSON | Type |
|---|---|---|
| `agreements` | `agreements` | `List<jd9>` |

### `kdSPvyxtDjey2NQGkh0z8azfEoTC`

`ru/gazprombank/android/mobilebank/kdSPvyxtDjey2NQGkh0z8azfEoTC.java` - class

| Field | JSON | Type |
|---|---|---|
| `design` | `design` | `String` |
| `maskNum` | `maskNum` | `String` |
| `clientName` | `clientName` | `String` |

### `KeySet`

`com/google/gson/internal/LinkedTreeMap.java` - class

| Field | JSON | Type |
|---|---|---|

### `kg30`

`ru/gazprombank/android/mobilebank/kg30.java` - class

| Field | JSON | Type |
|---|---|---|
| `data` | `data` | `lg30` |
| `meta` | `meta` | `MetaChannelInfo` |

### `kg5`

`ru/gazprombank/android/mobilebank/kg5.java` - class

| Field | JSON | Type |
|---|---|---|
| `randomTips` | `random_tips` | `List<pg40>` |
| `academyTips` | `academy_tips` | `List<juSazoFf3hy4>` |
| `contentMatrix` | `content_matrix` | `List<yNMwVCyvMA4JnE2hNGbZCOg7>` |

### `KgEkttPpYRWONCUQJ7mu`

`ru/gazprombank/android/mobilebank/KgEkttPpYRWONCUQJ7mu.java` - class

| Field | JSON | Type |
|---|---|---|
| `costs` | `costs` | `WjdfBziD8hdy` |
| `services` | `services` | `List<qk90>` |

### `kh5`

`ru/gazprombank/android/mobilebank/kh5.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `icon` | `icon` | `String` |
| `title` | `title` | `String` |

### `khB8BnKIFrJhWh`

`ru/gazprombank/android/mobilebank/khB8BnKIFrJhWh.java` - class

| Field | JSON | Type |
|---|---|---|
| `order` | `order` | `Integer` |
| `bottomSheet` | `bottomSheet` | `vcszZXCvACYkK5ofznmM4x9HmgOG` |
| `info` | `info` | `String` |
| `header` | `header` | `String` |
| `description` | `description` | `String` |
| `additionalDescription` | `additionalDescription` | `String` |

### `KhHIHEwpfxL`

`ru/gazprombank/android/mobilebank/KhHIHEwpfxL.java` - class

| Field | JSON | Type |
|---|---|---|
| `rates` | `rates` | `aLYh5Ffdfyntb` |
| `bonusBannerContainer` | `bonusBannerContainer` | `jIDjlG4atP1p` |
| `percentsValue` | `percentsValue` | `qzv` |
| `accNum` | `accNum` | `String` |
| `initialFee` | `initialFee` | `s2f` |

### `kHilDT8ZXPv0nsZFsUjjX9Bn8F`

`ru/gazprombank/android/mobilebank/kHilDT8ZXPv0nsZFsUjjX9Bn8F.java` - class

| Field | JSON | Type |
|---|---|---|
| `tooltipMin` | `tooltipMin` | `String` |
| `maxCurrency` | `maxCurrency` | `Integer` |
| `max` | `max` | `Double` |
| `tooltipMax` | `tooltipMax` | `String` |
| `min` | `min` | `double` |
| `minCurrency` | `minCurrency` | `int` |

### `khw`

`ru/gazprombank/android/mobilebank/khw.java` - class

| Field | JSON | Type |
|---|---|---|
| `percent` | `percent` | `Float` |
| `state` | `state` | `String` |
| `text` | `text` | `String` |
| `additionalText` | `additionalText` | `String` |

### `ki1ylXQ2rBLIMM2BOXut8pZ`

`ru/gazprombank/android/mobilebank/ki1ylXQ2rBLIMM2BOXut8pZ.java` - class

| Field | JSON | Type |
|---|---|---|
| `copy` | `copy` | `String` |
| `email` | `email` | `String` |
| `phone` | `phone` | `String` |
| `web` | `web` | `String` |
| `file` | `file` | `String` |
| `expand` | `expand` | `String` |
| `text` | `text` | `String` |
| `name` | `name` | `String` |
| `icon` | `icon` | `String` |
| `screenId` | `screenId` | `String` |
| `screenType` | `screenType` | `ScreenTypeResponse` |

### `kif`

`ru/gazprombank/android/mobilebank/kif.java` - class

| Field | JSON | Type |
|---|---|---|
| `actualDate` | `actualDate` | `String` |
| `tradingPlatforms` | `tradingPlatforms` | `List<ckf0>` |

### `kis`

`ru/gazprombank/android/mobilebank/kis.java` - class

| Field | JSON | Type |
|---|---|---|
| `productOffer` | `productOffer` | `p710` |
| `documentsToReceive` | `documentsToReceive` | `List<te>` |
| `office` | `office` | `aup` |
| `delivery` | `delivery` | `b0mnxRGRfVk` |
| `deliveryMethod` | `deliveryMethod` | `S9pBxKxj8cTGi` |
| `requestId` | `requestId` | `String` |
| `possibility` | `possibility` | `s1z` |
| `channelRequestId` | `channelRequestId` | `String` |
| `orderStatus` | `orderStatus` | `pls` |

### `kix`

`ru/gazprombank/android/mobilebank/kix.java` - class

| Field | JSON | Type |
|---|---|---|
| `actualTimestamp` | `actualTimestamp` | `String` |
| `reports` | `reports` | `List<mix>` |

### `KjQohbx6gUONXrbLRoT1muni8IL3T`

`ru/gazprombank/android/mobilebank/KjQohbx6gUONXrbLRoT1muni8IL3T.java` - class

| Field | JSON | Type |
|---|---|---|
| `left` | `left` | `V86mga9CoQV5Z5PqUg6YH0n` |
| `right` | `right` | `V86mga9CoQV5Z5PqUg6YH0n` |

### `kKawyjCfkp49ACnXe`

`ru/gazprombank/android/mobilebank/kKawyjCfkp49ACnXe.java` - class

| Field | JSON | Type |
|---|---|---|
| `name` | `name` | `String` |
| `currency` | `currency` | `dOrcdPA0GpWZu` |
| `code` | `code` | `String` |
| `contracts` | `contracts` | `List<theouvZcuSyO4W6PlT4KzNpd>` |
| `type` | `type` | `DuV72bEfi7083QH2Yml8h` |

### `kkkzvgoe8YcTTRnbQd8n`

`ru/gazprombank/android/mobilebank/kkkzvgoe8YcTTRnbQd8n.java` - class

| Field | JSON | Type |
|---|---|---|
| `cards` | `cards` | `List<CardsResponse>` |
| `tariffDiscounts` | `discounts` | `List<TariffDiscountResponse>` |
| `client` | `client` | `I1rKVP8QEHve7kSwYcxMr` |
| `defaultTariff` | `defaultTariff` | `List<dce0>` |
| `options` | `options` | `List<gYPnWh1SkNOTg1ZDYkRW>` |

### `klj0`

`ru/gazprombank/android/mobilebank/klj0.java` - class

| Field | JSON | Type |
|---|---|---|
| `orderId` | `orderId` | `String` |
| `orderClient` | `order4client` | `String` |

### `KMFJw5Yrq9RrBDmkgI`

`ru/gazprombank/android/mobilebank/KMFJw5Yrq9RrBDmkgI.java` - class

| Field | JSON | Type |
|---|---|---|
| `consents` | `consents` | `List<yEimETtEsKCcaDN6cb4mkekjk77>` |

### `kNCCMzo2XeBDCs3BU2SDq`

`ru/gazprombank/android/mobilebank/kNCCMzo2XeBDCs3BU2SDq.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `String` |
| `name` | `name` | `String` |
| `orderId` | `orderId` | `String` |
| `expirationDateTime` | `expirationDateTime` | `String` |

### `kol`

`ru/gazprombank/android/mobilebank/kol.java` - class

| Field | JSON | Type |
|---|---|---|
| `channel` | `channel` | `String` |

### `kp7`

`ru/gazprombank/android/mobilebank/kp7.java` - class

| Field | JSON | Type |
|---|---|---|
| `tokenId` | `tokenId` | `String` |

### `kqk`

`ru/gazprombank/android/mobilebank/kqk.java` - class

| Field | JSON | Type |
|---|---|---|
| `displayName` | `displayName` | `String` |
| `link` | `link` | `String` |

### `ksh0`

`ru/gazprombank/android/mobilebank/ksh0.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `policeOnlineCode` | `policeOnlineCode` | `String` |
| `name` | `name` | `String` |
| `price` | `price` | `String` |
| `text` | `text` | `String` |

### `ksl`

`ru/gazprombank/android/mobilebank/ksl.java` - class

| Field | JSON | Type |
|---|---|---|
| `defaultMetalCode` | `defaultMetalCode` | `String` |
| `values` | `values` | `List<tei0>` |

### `KSNOWFzdS0wA`

`ru/gazprombank/android/mobilebank/KSNOWFzdS0wA.java` - class

| Field | JSON | Type |
|---|---|---|
| `commissions` | `commissions` | `List<CrUrKONv14urtbMVhC>` |

### `ktg`

`ru/gazprombank/android/mobilebank/ktg.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `clientName` | `clientName` | `String` |
| `paySystem` | `paySystem` | `CrUrKONv14urtbMVhC` |
| `name` | `name` | `String` |
| `icon` | `icon` | `String` |

### `KTjiVqyGir`

`ru/gazprombank/android/mobilebank/KTjiVqyGir.java` - class

| Field | JSON | Type |
|---|---|---|
| `image` | `image` | `String` |
| `documents` | `documents` | `zbUKPjWc1DnUgCZt` |
| `faq` | `faq` | `r5cRtUzLasU1KS8` |
| `benefits` | `benefits` | `JtXFugSog2YKFK6DhFwvdT9Ksbe` |
| `steps` | `steps` | `wvhYaG23xcGF3pl9JgoblccO78tr` |
| `title` | `title` | `String` |
| `actions` | `actions` | `a2FJDwgV2lMsX9hz0lLcbkSoY` |
| `description` | `description` | `String` |
| `academia` | `academia` | `tPn4vMiEMqYtMIRWlqutDhgmZ` |

### `kTQhOMkE1gRGtZZqOZjwoIfPJ`

`ru/gazprombank/android/mobilebank/kTQhOMkE1gRGtZZqOZjwoIfPJ.java` - class

| Field | JSON | Type |
|---|---|---|
| `balance` | `balance` | `List<p2x9GoicflA851tmCHl0bi33y2OSH>` |

### `KTWP9ioabUz6DEb8fUR1`

`ru/gazprombank/android/mobilebank/KTWP9ioabUz6DEb8fUR1.java` - class

| Field | JSON | Type |
|---|---|---|
| `text` | `text` | `String` |
| `action` | `action` | `CrUrKONv14urtbMVhC` |

### `kuh0`

`ru/gazprombank/android/mobilebank/kuh0.java` - class

| Field | JSON | Type |
|---|---|---|
| `step` | `step` | `String` |
| `payload` | `payload` | `String` |

### `kuHVV9svaBFk`

`ru/gazprombank/android/mobilebank/kuHVV9svaBFk.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `name` | `String` |
| `name` | `name` | `String` |
| `biometricsType` | `typeName` | `String` |
| `biometricsTypeName` | `typeDisplayName` | `String` |

### `kv6`

`ru/gazprombank/android/mobilebank/kv6.java` - class

| Field | JSON | Type |
|---|---|---|
| `region` | `region` | `ua10` |
| `regionImage` | `icon` | `o450` |
| `restrictions` | `restrictions` | `List<a360>` |

### `kvz`

`ru/gazprombank/android/mobilebank/kvz.java` - class

| Field | JSON | Type |
|---|---|---|
| `referenceCode` | `referenceCode` | `String` |
| `services` | `services` | `List<CrUrKONv14urtbMVhC>` |

### `kxt`

`ru/gazprombank/android/mobilebank/kxt.java` - class

| Field | JSON | Type |
|---|---|---|
| `offset` | `offset` | `int` |
| `limit` | `limit` | `int` |

### `kxw`

`ru/gazprombank/android/mobilebank/kxw.java` - class

| Field | JSON | Type |
|---|---|---|
| `planAmount` | `planAmount` | `Long` |

### `ky6`

`ru/gazprombank/android/mobilebank/ky6.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `individualInvestAccount` | `iIA` | `List<o9g>` |
| `message` | `message` | `String` |
| `displayMessage` | `displayMessage` | `String` |
| `brokerAccount` | `bA` | `List<o9g>` |

### `kyh0`

`ru/gazprombank/android/mobilebank/kyh0.java` - class

| Field | JSON | Type |
|---|---|---|
| `amount` | `amount` | `String` |

### `kz6`

`ru/gazprombank/android/mobilebank/kz6.java` - class

| Field | JSON | Type |
|---|---|---|
| `category` | `category` | `boolean` |
| `kind` | `kind` | `boolean` |
| `type` | `type` | `boolean` |
| `scenario` | `scenario` | `boolean` |

### `kze`

`ru/gazprombank/android/mobilebank/kze.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `String` |
| `color` | `color` | `String` |
| `value` | `value` | `String` |

### `l0`

`ru/gazprombank/android/mobilebank/l0.java` - class

| Field | JSON | Type |
|---|---|---|
| `text` | `text` | `String` |
| `colorText` | `colorText` | `String` |
| `linkText` | `linkText` | `String` |
| `linkTarget` | `linkTarget` | `String` |

### `l07`

`ru/gazprombank/android/mobilebank/l07.java` - class

| Field | JSON | Type |
|---|---|---|
| `category` | `category` | `boolean` |
| `kind` | `kind` | `boolean` |
| `type` | `type` | `boolean` |
| `scenario` | `scenario` | `boolean` |

### `l0n`

`ru/gazprombank/android/mobilebank/l0n.java` - class

| Field | JSON | Type |
|---|---|---|
| `registrationAddress` | `registrationAddress` | `String` |

### `l11rZ3qPLIwDDYq2U1jeeWN8`

`ru/gazprombank/android/mobilebank/l11rZ3qPLIwDDYq2U1jeeWN8.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `displayName` | `displayName` | `String` |
| `earlyRedemptionDate` | `earlyRedemptionDate` | `String` |

### `l17`

`ru/gazprombank/android/mobilebank/l17.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `GetTransfersSettingsResponseAgreementType` |
| `name` | `name` | `String` |

### `L1krVoc4WCoe`

`ru/gazprombank/android/mobilebank/L1krVoc4WCoe.java` - class

| Field | JSON | Type |
|---|---|---|
| `meta` | `meta` | `MetaChannelInfo` |
| `mockScenarioId` | `mockScenarioId` | `Integer` |

### `l210`

`ru/gazprombank/android/mobilebank/l210.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `productId` | `String` |
| `isHidden` | `isHidden` | `boolean` |

### `l310`

`ru/gazprombank/android/mobilebank/l310.java` - class

| Field | JSON | Type |
|---|---|---|
| `text` | `text` | `String` |
| `action` | `action` | `d310` |

### `l320`

`ru/gazprombank/android/mobilebank/l320.java` - class

| Field | JSON | Type |
|---|---|---|
| `extId` | `extId` | `String` |

### `l3c0`

`ru/gazprombank/android/mobilebank/l3c0.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `title` | `title` | `String` |

### `l3q`

`ru/gazprombank/android/mobilebank/l3q.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `w3h0` |
| `kinds` | `kinds` | `List<String>` |
| `schedules` | `schedules` | `List<Object>` |
| `schedule` | `schedule` | `String` |
| `isOpen` | `isOpen` | `Boolean` |
| `degree` | `degree` | `S65LE0craimav3btbIoKDen3zzl0` |
| `fileUrl` | `file_url` | `String` |
| `isJuric` | `isJuric` | `Boolean` |
| `isPhys` | `isPhys` | `Boolean` |

### `l46`

`ru/gazprombank/android/mobilebank/l46.java` - class

| Field | JSON | Type |
|---|---|---|
| `fundingIndicatorsCalcData` | `fundingIndicatorsCalcData` | `w36` |

### `l4g`

`ru/gazprombank/android/mobilebank/l4g.java` - class

| Field | JSON | Type |
|---|---|---|
| `filter` | `filter` | `Hxp7cgpylxLOkTXDOpqpVUo71` |
| `showAttributesOnly` | `showAttributesOnly` | `boolean` |

### `l4i`

`ru/gazprombank/android/mobilebank/l4i.java` - class

| Field | JSON | Type |
|---|---|---|
| `screens` | `bottomSheets` | `List<String>` |

### `l4z`

`ru/gazprombank/android/mobilebank/l4z.java` - class

| Field | JSON | Type |
|---|---|---|
| `services` | `services` | `List<k4z>` |

### `l5vcXjrE2P4qFkmmYzOE4FvFIfKMf`

`ru/gazprombank/android/mobilebank/l5vcXjrE2P4qFkmmYzOE4FvFIfKMf.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `name` | `name` | `String` |

### `l890`

`ru/gazprombank/android/mobilebank/l890.java` - class

| Field | JSON | Type |
|---|---|---|
| `link` | `link` | `String` |
| `linkType` | `linkType` | `String` |
| `id` | `id` | `String` |
| `title` | `title` | `String` |
| `image` | `image` | `String` |

### `l8j0`

`ru/gazprombank/android/mobilebank/l8j0.java` - class

| Field | JSON | Type |
|---|---|---|
| `contextId` | `contextId` | `String` |

### `l8v`

`ru/gazprombank/android/mobilebank/l8v.java` - class

| Field | JSON | Type |
|---|---|---|
| `amountCoins` | `amountCoins` | `String` |
| `description` | `description` | `String` |
| `merchantName` | `merchantName` | `String` |
| `discountAmount` | `discount_amount` | `String` |
| `commissionAmount` | `comission_amount` | `String` |
| `currency` | `currency` | `String` |

### `L8ZhLVsdXE0BGSHaixGhYajew`

`ru/gazprombank/android/mobilebank/L8ZhLVsdXE0BGSHaixGhYajew.java` - class

| Field | JSON | Type |
|---|---|---|
| `color` | `color` | `String` |
| `description` | `description` | `List<D6hsLA6V8T8sAKCS07u2e>` |
| `title` | `title` | `String` |

### `l9a0`

`ru/gazprombank/android/mobilebank/l9a0.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `subtitle` | `subtitle` | `String` |
| `value` | `value` | `Boolean` |
| `enable` | `enable` | `Boolean` |

### `l9w`

`ru/gazprombank/android/mobilebank/l9w.java` - class

| Field | JSON | Type |
|---|---|---|
| `blockTitle` | `blockTitle` | `String` |
| `offers` | `offers` | `List<npp>` |

### `L9y9g87MpJlt`

`ru/gazprombank/android/mobilebank/L9y9g87MpJlt.java` - class

| Field | JSON | Type |
|---|---|---|
| `extId` | `extId` | `String` |
| `filter` | `filter` | `x15` |

### `laa0`

`ru/gazprombank/android/mobilebank/laa0.java` - class

| Field | JSON | Type |
|---|---|---|
| `insuranceCode` | `insuranceCode` | `String` |
| `tag` | `tag` | `CrUrKONv14urtbMVhC` |
| `selected` | `selected` | `Boolean` |
| `position` | `position` | `Integer` |
| `title` | `title` | `String` |
| `subtitle` | `subtitle` | `String` |

### `LabelEntity`

`ru/gazprombank/mobile/bank/feature_nbo/data/model/LabelEntity.java` - class

| Field | JSON | Type |
|---|---|---|
| `backgroundStyle` | `backgroundStyle` | `String` |
| `type` | `type` | `Type` |
| `text` | `text` | `String` |
| `textStyle` | `textStyle` | `String` |
| `isTime` | `isTime` | `boolean` |

### `LandingBannerResponse`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus/data/model/landing_page/LandingBannerResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `imageDS` | `imageDS` | `String` |
| `button` | `button` | `CrmActionResponse` |
| `descriptionColor` | `descriptionColor` | `String` |
| `description` | `description` | `String` |
| `numbers` | `numbers` | `String` |
| `title` | `title` | `String` |
| `titleColor` | `titleColor` | `String` |
| `overline` | `overline` | `String` |

### `LandingConditionsResponse`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus/data/model/landing_page/LandingConditionsResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `linkAction` | `linkAction` | `String` |
| `titleColor` | `titleColor` | `String` |
| `condition` | `condition` | `List<Condition>` |
| `linkText` | `linkText` | `String` |

### `LandingCustomPageResponse`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus/data/model/landing_page/LandingCustomPageResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `buttonsInfo` | `buttonsInfo` | `List<CrmActionResponse>` |
| `benefitsWithCard` | `benefitsWithCard` | `BenefitsWithCardResponse` |
| `steps` | `steps` | `CrmStepResponse` |
| `conditions` | `conditions` | `LandingConditionsResponse` |
| `landingCode` | `landingCode` | `String` |
| `actionLink` | `actionLink` | `CrmActionResponse` |
| `buttons` | `buttons` | `List<CrmActionResponse>` |
| `banner` | `banner` | `LandingBannerResponse` |
| `topBenefitsCell` | `topBenefitsCell` | `List<TopBenefitCellResponse>` |

### `las`

`ru/gazprombank/android/mobilebank/las.java` - class

| Field | JSON | Type |
|---|---|---|
| `amountTotals` | `amountTotals` | `List<kas>` |

### `lAYI7joGjYlHIMaGy740vJIgbDca`

`ru/gazprombank/android/mobilebank/lAYI7joGjYlHIMaGy740vJIgbDca.java` - class

| Field | JSON | Type |
|---|---|---|
| `devices` | `devices` | `List<YTfxYmDq5Hq9qXpDxBc>` |

### `Lazy`

`kotlin/Lazy.java` - interface

| Field | JSON | Type |
|---|---|---|

### `lb90`

`ru/gazprombank/android/mobilebank/lb90.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `hasIcon` | `isIcon` | `Boolean` |
| `link` | `link` | `xb90` |

### `lbe0`

`ru/gazprombank/android/mobilebank/lbe0.java` - class

| Field | JSON | Type |
|---|---|---|
| `tariffs` | `tariffs` | `List<sJZAY15P3ZpovH6yaM>` |

### `Lbn6V0wJEG7U5`

`ru/gazprombank/android/mobilebank/Lbn6V0wJEG7U5.java` - class

| Field | JSON | Type |
|---|---|---|
| `scenarioId` | `scenarioId` | `String` |
| `native` | `native` | `kB74TL8RbY4OZnZC3ySMdV` |

### `ld5`

`ru/gazprombank/android/mobilebank/ld5.java` - class

| Field | JSON | Type |
|---|---|---|
| `scenarioId` | `scenarioId` | `String` |
| `operationValues` | `operation` | `las` |
| `scenarioCode` | `scenarioCode` | `String` |
| `title` | `buttonSheetText` | `String` |
| `buttonText` | `buttonText` | `String` |

### `Ld6KYF0k5jqnGYPJjPCwOvg4`

`ru/gazprombank/android/mobilebank/Ld6KYF0k5jqnGYPJjPCwOvg4.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `additionalInfo` | `additionalInfo` | `String` |
| `isColored` | `isColored` | `Boolean` |
| `backgroundImageUrl` | `backgroundImageUrl` | `String` |

### `ld70`

`ru/gazprombank/android/mobilebank/ld70.java` - class

| Field | JSON | Type |
|---|---|---|
| `values` | `values` | `List<nd70>` |

### `ldu`

`ru/gazprombank/android/mobilebank/ldu.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `image` | `image` | `String` |
| `link` | `link` | `String` |
| `position` | `position` | `String` |
| `title` | `title` | `String` |

### `LEX3AUrbhP`

`ru/gazprombank/android/mobilebank/LEX3AUrbhP.java` - class

| Field | JSON | Type |
|---|---|---|
| `latitude` | `latitude` | `String` |
| `longitude` | `longitude` | `String` |

### `lf9`

`ru/gazprombank/android/mobilebank/lf9.java` - class

| Field | JSON | Type |
|---|---|---|
| `image` | `image` | `String` |
| `title` | `title` | `String` |
| `description` | `description` | `String` |

### `lg30`

`ru/gazprombank/android/mobilebank/lg30.java` - class

| Field | JSON | Type |
|---|---|---|
| `names` | `settingNames` | `List<String>` |

### `lhh0`

`ru/gazprombank/android/mobilebank/lhh0.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |

### `Limits`

`ru/gazprombank/mobile/bank/feature_products_api/card/data/model/Limits.java` - class

| Field | JSON | Type |
|---|---|---|
| `maxBalance` | `maxBalance` | `zmkTOpLAyUM` |
| `maxTransferAmount` | `maxTransferAmount` | `zmkTOpLAyUM` |

### `Link`

`ru/gazprombank/mobile/bank/insuranceserviceproducts/data/api/response/Link.java` - class

| Field | JSON | Type |
|---|---|---|
| `linkMb` | `linkMb` | `String` |
| `linkType` | `linkType` | `String` |

### `LinkedTreeMap`

`com/google/gson/internal/LinkedTreeMap.java` - class

| Field | JSON | Type |
|---|---|---|
| `allowNullValues` | `allowNullValues` | `boolean` |
| `comparator` | `comparator` | `Comparator<? super K>` |
| `entrySet` | `entrySet` | `LinkedTreeMap<K, V>.EntrySet` |
| `header` | `header` | `Node<K, V>` |
| `keySet` | `keySet` | `LinkedTreeMap<K, V>.KeySet` |
| `modCount` | `modCount` | `int` |
| `root` | `root` | `Node<K, V>` |
| `size` | `size` | `int` |

### `lis`

`ru/gazprombank/android/mobilebank/lis.java` - class

| Field | JSON | Type |
|---|---|---|
| `filter` | `filter` | `t15` |
| `paging` | `paging` | `kxt` |

### `Listener`

`okhttp3/internal/http2/Http2Connection.java` - class

| Field | JSON | Type |
|---|---|---|

### `lix`

`ru/gazprombank/android/mobilebank/lix.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `colorToken` | `colorToken` | `String` |
| `color` | `color` | `String` |
| `amount` | `amount` | `zmkTOpLAyUM` |
| `roundedPercent` | `roundedPercent` | `Float` |
| `countOperations` | `countOperations` | `String` |
| `iconColor` | `iconColor` | `String` |
| `icon` | `icon` | `vkw` |
| `name` | `name` | `String` |
| `percent` | `percent` | `float` |

### `lJCrFiCYIewH2L`

`ru/gazprombank/android/mobilebank/lJCrFiCYIewH2L.java` - class

| Field | JSON | Type |
|---|---|---|
| `rate` | `rate` | `double` |
| `maxTerm` | `maxTerm` | `int` |
| `minSum` | `minSum` | `double` |
| `maxSum` | `maxSum` | `double` |
| `minTerm` | `minTerm` | `int` |

### `ljh0`

`ru/gazprombank/android/mobilebank/ljh0.java` - class

| Field | JSON | Type |
|---|---|---|
| `items` | `items` | `List<ejh0>` |

### `lkU4xmAwcTTMx`

`ru/gazprombank/android/mobilebank/lkU4xmAwcTTMx.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `description` | `description` | `String` |
| `icon` | `icon` | `String` |

### `ll`

`ru/gazprombank/android/mobilebank/ll.java` - class

| Field | JSON | Type |
|---|---|---|
| `startMessages` | `startMessages` | `List<njl>` |
| `finishMessages` | `finishMessages` | `List<njl>` |
| `documents` | `documents` | `hk` |

### `ll9huK31DxKe5sHyQs8BFniJOTBSY`

`ru/gazprombank/android/mobilebank/ll9huK31DxKe5sHyQs8BFniJOTBSY.java` - class

| Field | JSON | Type |
|---|---|---|
| `devices` | `devices` | `List<Dokc679fIYWwRFQUkSjx4OEw8>` |

### `lna0`

`ru/gazprombank/android/mobilebank/lna0.java` - class

| Field | JSON | Type |
|---|---|---|
| `orderId` | `orderId` | `String` |
| `email` | `email` | `String` |

### `Loan`

`ru/gazprombank/mobile/bank/feature_products_api/card/data/model/Loan.java` - class

| Field | JSON | Type |
|---|---|---|
| `comCardService` | `comCardService` | `emp` |
| `creditAmount` | `creditAmount` | `emp` |
| `debtAmount` | `debtAmount` | `emp` |
| `mandatoryPayment` | `mandatoryPayment` | `emp` |
| `minPayment` | `minPayment` | `emp` |
| `overdue` | `overdue` | `CardOverdue` |
| `penaltyAmount` | `penaltyAmount` | `emp` |
| `percentPaymentAmount` | `percentPaymentAmount` | `emp` |
| `restAmount` | `restAmount` | `emp` |
| `restructuringPayGraph` | `restructuringPayGraph` | `emp` |
| `technicalOverdraft` | `technicalOverdraft` | `emp` |
| `totalMinPayment` | `totalMinPayment` | `emp` |
| `totalRestAmount` | `totalRestAmount` | `emp` |

### `Locale`

`androidx/compose/ui/text/intl/Locale.java` - class

| Field | JSON | Type |
|---|---|---|
| `platformLocale` | `platformLocale` | `java.util.Locale` |

### `Location`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus/data/model/dynamic_content/DynamicContentResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `MANAGE_PRIVILEGES` | `MANAGE_PRIVILEGES` | `enum` |
| `PAYMENT_PRIVILEGES` | `PAYMENT_PRIVILEGES` | `enum` |
| `PROMOSCREEN_PRIVILEGES` | `PROMOSCREEN_PRIVILEGES` | `enum` |

### `LocationInfoResponse`

`ru/gazprombank/mobile/bank/feature_currency_issue/data/model/LocationInfoResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `infobannerMessage` | `infobannerMessage` | `String` |
| `orderParameters` | `orderParameters` | `List<OrderParameterResponse>` |

### `loj`

`ru/gazprombank/android/mobilebank/loj.java` - class

| Field | JSON | Type |
|---|---|---|
| `extId` | `extId` | `String` |
| `maskedCardNumber` | `maskNum` | `String` |
| `clientHash` | `clientHash` | `String` |

### `lol`

`ru/gazprombank/android/mobilebank/lol.java` - class

| Field | JSON | Type |
|---|---|---|
| `channel` | `channel` | `String` |

### `LongSerializationPolicy`

`com/google/gson/LongSerializationPolicy.java` - enum

| Field | JSON | Type |
|---|---|---|

### `lp`

`ru/gazprombank/android/mobilebank/lp.java` - class

| Field | JSON | Type |
|---|---|---|
| `orderId` | `orderId` | `String` |

### `lpThEwzPwkD`

`ru/gazprombank/android/mobilebank/lpThEwzPwkD.java` - class

| Field | JSON | Type |
|---|---|---|
| `tooltip` | `tooltip` | `String` |
| `amount` | `amount` | `double` |
| `currency` | `currency` | `int` |

### `lsm`

`ru/gazprombank/android/mobilebank/lsm.java` - class

| Field | JSON | Type |
|---|---|---|
| `name` | `name` | `String` |
| `nameWithRegion` | `nameWithRegion` | `String` |

### `ltg`

`ru/gazprombank/android/mobilebank/ltg.java` - class

| Field | JSON | Type |
|---|---|---|
| `startDate` | `startDate` | `Long` |
| `expDate` | `expDate` | `Long` |
| `status` | `status` | `sxb0` |

### `lv6`

`ru/gazprombank/android/mobilebank/lv6.java` - class

| Field | JSON | Type |
|---|---|---|
| `latitude` | `latitude` | `String` |
| `longitude` | `longitude` | `String` |

### `LvBjZHDsfbZxCh`

`ru/gazprombank/android/mobilebank/LvBjZHDsfbZxCh.java` - class

| Field | JSON | Type |
|---|---|---|
| `iconId` | `iconId` | `int` |
| `iconColor` | `iconColor` | `String` |
| `icon` | `media` | `tgh0` |

### `lw60`

`ru/gazprombank/android/mobilebank/lw60.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `steps` | `steps` | `List<nw60>` |

### `LW7Pju97NLQjTkN1uCe`

`ru/gazprombank/android/mobilebank/LW7Pju97NLQjTkN1uCe.java` - class

| Field | JSON | Type |
|---|---|---|
| `fromTime` | `fromTime` | `String` |
| `toTime` | `toTime` | `String` |
| `value` | `value` | `String` |
| `label` | `label` | `String` |

### `lw90`

`ru/gazprombank/android/mobilebank/lw90.java` - class

| Field | JSON | Type |
|---|---|---|
| `subTabProperties` | `subTabProperties` | `List<rzd0>` |

### `lwi0`

`ru/gazprombank/android/mobilebank/lwi0.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `name` | `name` | `String` |
| `parent` | `parent` | `String` |

### `lwz`

`ru/gazprombank/android/mobilebank/lwz.java` - class

| Field | JSON | Type |
|---|---|---|
| `header` | `header` | `String` |
| `list` | `list` | `List<CrUrKONv14urtbMVhC>` |

### `ly00`

`ru/gazprombank/android/mobilebank/ly00.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `productId` | `String` |
| `isFavourite` | `isFavourite` | `boolean` |

### `ly6`

`ru/gazprombank/android/mobilebank/ly6.java` - class

| Field | JSON | Type |
|---|---|---|
| `meta` | `meta` | `MetaChannelInfo` |
| `data` | `data` | `my6` |

### `lz6`

`ru/gazprombank/android/mobilebank/lz6.java` - class

| Field | JSON | Type |
|---|---|---|
| `values` | `objValues` | `List<mz6>` |

### `LzjLTVRtid`

`ru/gazprombank/android/mobilebank/LzjLTVRtid.java` - class

| Field | JSON | Type |
|---|---|---|
| `stage` | `stage` | `String` |
| `inputs` | `inputs` | `List<aqd3ezH3OINunPLflxEj8>` |

### `m00HC1pKc4ogc7zA4eG`

`ru/gazprombank/android/mobilebank/m00HC1pKc4ogc7zA4eG.java` - class

| Field | JSON | Type |
|---|---|---|
| `iconBackgroundId` | `iconBackgroundId` | `int` |
| `iconBackgroundColor` | `iconBackgroundColor` | `String` |
| `iconBackgroundColorToken` | `iconBackgroundColorToken` | `String` |

### `m07`

`ru/gazprombank/android/mobilebank/m07.java` - class

| Field | JSON | Type |
|---|---|---|
| `pageSize` | `pageSize` | `int` |
| `pageNumber` | `pageNumber` | `int` |

### `m0u`

`ru/gazprombank/android/mobilebank/m0u.java` - class

| Field | JSON | Type |
|---|---|---|
| `key` | `key` | `String` |
| `value` | `value` | `String` |

### `m17`

`ru/gazprombank/android/mobilebank/m17.java` - class

| Field | JSON | Type |
|---|---|---|
| `agreements` | `agreements` | `List<k17>` |

### `m1zaeMiNWIQa5mF`

`ru/gazprombank/android/mobilebank/m1zaeMiNWIQa5mF.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `CreditCardInsuranceContactTypeDto` |
| `value` | `value` | `String` |
| `additionalInfo` | `additionalInfo` | `String` |

### `m2f`

`ru/gazprombank/android/mobilebank/m2f.java` - class

| Field | JSON | Type |
|---|---|---|
| `signCodeRequest` | `signCodeRequest` | `String` |

### `m320`

`ru/gazprombank/android/mobilebank/m320.java` - class

| Field | JSON | Type |
|---|---|---|
| `overdueDebtStartDate` | `overdueDebtStartDate` | `String` |
| `availableDays` | `availableDays` | `List<CrUrKONv14urtbMVhC>` |
| `promisedPaymentDate` | `promisedPaymentDate` | `String` |
| `promisedPaymentStatus` | `promisedPaymentStatus` | `String` |
| `availableDaysCount` | `availableDaysCount` | `int` |

### `m4g`

`ru/gazprombank/android/mobilebank/m4g.java` - class

| Field | JSON | Type |
|---|---|---|
| `filter` | `filter` | `Hxp7cgpylxLOkTXDOpqpVUo71` |
| `showAttributesOnly` | `showAttributesOnly` | `boolean` |

### `m4i`

`ru/gazprombank/android/mobilebank/m4i.java` - class

| Field | JSON | Type |
|---|---|---|
| `bottomSheets` | `bottomSheets` | `List<CrUrKONv14urtbMVhC>` |

### `m4z`

`ru/gazprombank/android/mobilebank/m4z.java` - class

| Field | JSON | Type |
|---|---|---|
| `officeCode` | `officeCode` | `String` |
| `visitService` | `visitService` | `String` |
| `length` | `length` | `Integer` |
| `timeSlots` | `timeSlots` | `List<CrUrKONv14urtbMVhC>` |

### `m5n`

`ru/gazprombank/android/mobilebank/m5n.java` - class

| Field | JSON | Type |
|---|---|---|
| `isStateSupport` | `isStateSupport` | `Boolean` |
| `applicationLink` | `ref` | `String` |
| `programCode` | `code` | `String` |
| `information` | `information` | `String` |
| `fullDescription` | `fullDescription` | `String` |
| `name` | `name` | `String` |
| `link` | `link` | `n5n` |
| `requirements` | `requirements` | `List<String>` |
| `rate` | `rate` | `String` |
| `shortDescription` | `shortDescription` | `String` |

### `M5wDZRfovHIqsI2A7ysXqh5Mxt2CD`

`ru/gazprombank/android/mobilebank/M5wDZRfovHIqsI2A7ysXqh5Mxt2CD.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `subtitle` | `subtitle` | `String` |
| `purposeInfo` | `items` | `List<v330>` |

### `m6sQJKIhVKfau0veGTFg`

`ru/gazprombank/android/mobilebank/m6sQJKIhVKfau0veGTFg.java` - class

| Field | JSON | Type |
|---|---|---|
| `bik` | `bik` | `String` |
| `name` | `name` | `String` |
| `icon` | `icon` | `String` |

### `m7b0`

`ru/gazprombank/android/mobilebank/m7b0.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `titleStyle` | `titleStyle` | `String` |
| `label` | `label` | `LabelEntity` |

### `m8zGvzEZgOf9KcyrqbyL`

`ru/gazprombank/android/mobilebank/m8zGvzEZgOf9KcyrqbyL.java` - class

| Field | JSON | Type |
|---|---|---|
| `settlement` | `settlement` | `String` |
| `metro` | `metro` | `List<avl>` |
| `fullAddress` | `fullAddress` | `String` |
| `shortAddress` | `shortAddress` | `String` |
| `geolocation` | `geolocation` | `mv6` |

### `m9a0`

`ru/gazprombank/android/mobilebank/m9a0.java` - class

| Field | JSON | Type |
|---|---|---|
| `position` | `position` | `Integer` |
| `illustration` | `illustration` | `String` |
| `icon` | `icon` | `String` |
| `title` | `title` | `String` |
| `value` | `value` | `String` |
| `subtitle` | `subtitle` | `String` |

### `maa0`

`ru/gazprombank/android/mobilebank/maa0.java` - class

| Field | JSON | Type |
|---|---|---|
| `position` | `position` | `Integer` |
| `type` | `type` | `String` |
| `urlText` | `urlText` | `String` |
| `url` | `url` | `String` |

### `Markdown`

`ru/gazprombank/mobile/bank/core_network/model/Markdown.java` - class

| Field | JSON | Type |
|---|---|---|
| `value` | `value` | `String` |

### `MarkerTypeResponse`

`ru/gazprombank/mobile/bank/featurecurrency/data/model/marker/MarkerTypeResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `BUY` | `BANK_BUY` | `enum` |
| `SELL` | `BANK_SELL` | `enum` |

### `MarketPlace`

`ru/gazprombank/mobile/bank/feature_force_update/api/model/MarketPlace.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `url` | `url` | `String` |

### `mb80`

`ru/gazprombank/android/mobilebank/mb80.java` - class

| Field | JSON | Type |
|---|---|---|
| `pageNumber` | `pageNumber` | `int` |
| `pageSize` | `pageSize` | `int` |
| `total` | `total` | `int` |

### `mb90`

`ru/gazprombank/android/mobilebank/mb90.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `String` |
| `isActive` | `isActive` | `boolean` |
| `name` | `name` | `String` |

### `mbe0`

`ru/gazprombank/android/mobilebank/mbe0.java` - class

| Field | JSON | Type |
|---|---|---|
| `items` | `tariffInfo` | `List<xae0>` |
| `modal` | `modal` | `List<ebe0>` |

### `mc`

`ru/gazprombank/android/mobilebank/mc.java` - class

| Field | JSON | Type |
|---|---|---|
| `isHidden` | `isHidden` | `Boolean` |
| `state` | `state` | `dh10` |
| `detailsWarnings` | `detailsWarnings` | `List<ii10>` |
| `requisites` | `requisites` | `ScreenModel` |
| `metalBalance` | `metalBalance` | `emp` |
| `balance` | `balance` | `emp` |
| `productImageUrl` | `productImageUrl` | `String` |
| `isFavorite` | `isFavourite` | `Boolean` |
| `extId` | `extId` | `String` |
| `displayNumber` | `contractNumber` | `String` |
| `name` | `name` | `w610` |
| `warnings` | `warnings` | `List<ii10>` |
| `contractCreationDate` | `contractStartDate` | `String` |
| `colorScheme` | `colorScheme` | `ms00` |
| `productIconUrl` | `productIconUrl` | `String` |
| `account` | `account` | `h8` |

### `mcr`

`ru/gazprombank/android/mobilebank/mcr.java` - class

| Field | JSON | Type |
|---|---|---|
| `entries` | `dictionaryEntries` | `List<w130>` |
| `loadErrors` | `loadErrors` | `List<MessageError>` |

### `MdfuHkTyMKk7ll0gPtylorvMGumU`

`ru/gazprombank/android/mobilebank/MdfuHkTyMKk7ll0gPtylorvMGumU.java` - class

| Field | JSON | Type |
|---|---|---|
| `settlementType` | `settlementType` | `String` |
| `settlement` | `settlement` | `String` |
| `region` | `region` | `String` |
| `location` | `location` | `String` |
| `fullAddress` | `fullAddress` | `String` |
| `regionType` | `regionType` | `String` |
| `fiasId` | `fiasId` | `String` |
| `kladrCode` | `kladrCode` | `String` |
| `fiasCode` | `fiasCode` | `String` |
| `metro` | `metro` | `List<bvl>` |
| `nearestSubway` | `nearestSubway` | `String` |

### `mdMNnDxRvid7SG`

`ru/gazprombank/android/mobilebank/mdMNnDxRvid7SG.java` - class

| Field | JSON | Type |
|---|---|---|
| `tag` | `tag` | `akuL9YwS0WHahr` |

### `mdu`

`ru/gazprombank/android/mobilebank/mdu.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `icon` | `icon` | `String` |
| `name` | `name` | `String` |
| `availableProducts` | `availableProducts` | `Va8yPEdr0J5` |

### `MediaType`

`okhttp3/MediaType.java` - class

| Field | JSON | Type |
|---|---|---|
| `mediaType` | `mediaType` | `String` |
| `parameterNamesAndValues` | `parameterNamesAndValues` | `String[]` |
| `subtype` | `subtype` | `String` |
| `type` | `type` | `String` |

### `Message`

`ru/gazprombank/mobile/bank/core_network/model/baseresponse/Message.java` - class

| Field | JSON | Type |
|---|---|---|
| `formValid` | `formValid` | `List<FormValid>` |
| `info` | `info` | `Info` |

### `MessageElement`

`ru/gazprombank/mobile/bank/core_network/model/MessageElement.java` - class

| Field | JSON | Type |
|---|---|---|
| `error` | `error` | `MessageError` |
| `id` | `id` | `String` |
| `markup` | `markup` | `String` |

### `MessageError`

`ru/gazprombank/mobile/bank/core_network/model/MessageError.java` - class

| Field | JSON | Type |
|---|---|---|
| `message` | `message` | `String` |
| `severity` | `severity` | `String` |
| `type` | `type` | `String` |

### `MessageHistoryResponse`

`ru/gazprombank/mobile/bank/chat/internal/data/model/MessageHistoryResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `status` | `status` | `String` |
| `messages` | `messages` | `List<ContentDto>` |
| `agentInfo` | `agentInfo` | `AgentInfoDto` |
| `allowedToSendMessages` | `allowedToSendMessages` | `Boolean` |

### `MessageResponse`

`ru/gazprombank/mobile/bank/feature_force_update/api/model/MessageResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `body` | `body` | `String` |
| `header` | `header` | `String` |

### `MetaChannelInfo`

`ru/gazprombank/mobile/bank/core_network/model/baserequest/MetaChannelInfo.java` - class

| Field | JSON | Type |
|---|---|---|
| `channel` | `channel` | `String` |
| `systemId` | `systemId` | `String` |

### `MetaRequest`

`ru/gazprombank/mobile/bank/core_network/model/baserequest/MetaRequest.java` - class

| Field | JSON | Type |
|---|---|---|
| `meta` | `meta` | `MetaChannelInfo` |

### `Metrics`

`ru/gazprombank/mobile/bank/feature_private_service_package/data/model/ClientPrivilegesScreenResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `screenName` | `screenName` | `String` |
| `metricTypes` | `metricTypes` | `List<MetricType>` |

### `MetricType`

`ru/gazprombank/mobile/bank/feature_private_service_package/data/model/ClientPrivilegesScreenResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `SCROLL` | `scroll` | `enum` |

### `MetroStationResponse`

`ru/gazprombank/mobile/bank/feature_currency_issue/data/model/MetroStationResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `stationName` | `stationName` | `String` |
| `lineColor` | `lineColor` | `String` |

### `mgs`

`ru/gazprombank/android/mobilebank/mgs.java` - class

| Field | JSON | Type |
|---|---|---|
| `data` | `data` | `ogs` |
| `meta` | `meta` | `MetaChannelInfo` |

### `mgw`

`ru/gazprombank/android/mobilebank/mgw.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `text` | `text` | `String` |
| `input` | `input` | `jgw` |

### `mhh0`

`ru/gazprombank/android/mobilebank/mhh0.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `name` | `name` | `String` |

### `MhRitvTIbc7MwURtcOKOkzL9MifDM`

`ru/gazprombank/android/mobilebank/MhRitvTIbc7MwURtcOKOkzL9MifDM.java` - class

| Field | JSON | Type |
|---|---|---|
| `name` | `name` | `String` |
| `code` | `code` | `String` |
| `date` | `date` | `String` |

### `mIIcdnruvlFZmNfxcco7V`

`ru/gazprombank/android/mobilebank/mIIcdnruvlFZmNfxcco7V.java` - class

| Field | JSON | Type |
|---|---|---|
| `branchCode` | `branchCode` | `String` |
| `code` | `code` | `String` |
| `fullName` | `fullName` | `String` |
| `department` | `department` | `ddLv9jyWFMScVPtIY5gbwH` |

### `mis`

`ru/gazprombank/android/mobilebank/mis.java` - class

| Field | JSON | Type |
|---|---|---|
| `items` | `items` | `List<asg>` |

### `mix`

`ru/gazprombank/android/mobilebank/mix.java` - class

| Field | JSON | Type |
|---|---|---|
| `parentCategoryName` | `parentCategoryName` | `String` |
| `type` | `type` | `String` |
| `totalAmount` | `totalAmount` | `zmkTOpLAyUM` |
| `categories` | `categories` | `List<lix>` |

### `Mj0pQJKMOtbmxI8a0ytZUjgJIGR`

`ru/gazprombank/android/mobilebank/Mj0pQJKMOtbmxI8a0ytZUjgJIGR.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `relevanceDate` | `relevanceDate` | `String` |
| `sunQuantity` | `sunQuantity` | `String` |
| `sumAmount` | `sumAmount` | `zmkTOpLAyUM` |
| `subType` | `subType` | `I5i5ygmVtvCNBv4ikKD` |
| `name` | `name` | `String` |
| `number` | `number` | `String` |

### `mJ4F0ISX19`

`ru/gazprombank/android/mobilebank/mJ4F0ISX19.java` - class

| Field | JSON | Type |
|---|---|---|
| `client` | `client` | `IKD84Z5rybhb74Da5Nz0Cc` |
| `offersHash` | `offersHash` | `List<msp>` |
| `offers` | `offers` | `List<mpp>` |
| `presentationTemplate` | `presentationTemplate` | `String` |
| `ghostProducts` | `productGhost` | `List<r47>` |

### `mjGFCJ6Izhpel`

`ru/gazprombank/android/mobilebank/mjGFCJ6Izhpel.java` - class

| Field | JSON | Type |
|---|---|---|
| `product` | `product` | `Zrfra1t6iUDdZ6tWkaNI` |
| `filter` | `filter` | `sJZAY15P3ZpovH6yaM` |
| `clientContext` | `clientContext` | `CrUrKONv14urtbMVhC` |

### `mk90`

`ru/gazprombank/android/mobilebank/mk90.java` - class

| Field | JSON | Type |
|---|---|---|
| `filter` | `filter` | `y15` |

### `MKObGgFxle8bZVORgUwQ`

`ru/gazprombank/android/mobilebank/MKObGgFxle8bZVORgUwQ.java` - class

| Field | JSON | Type |
|---|---|---|
| `productRisk` | `productRisk` | `V8w4Lds9eZiAhD` |
| `id` | `id` | `String` |
| `image` | `image` | `String` |
| `mutualFund` | `mutualFund` | `XwrjolkOdw` |
| `description` | `description` | `nUwVbut0LZv6v9WM1Q6zDgsNSm9` |
| `relativeYield` | `relativeYield` | `OEFbOXFPU58Ku` |
| `tariffInfo` | `tariffInfo` | `Iw88JIrhsMIq9wzPhRNfDtDVl` |
| `teaser` | `teaser` | `String` |
| `name` | `name` | `String` |
| `document` | `document` | `iNI5UYU5QyDDahiS545I4qY` |
| `type` | `type` | `String` |
| `refundTax` | `refundTax` | `TXhgYWpnrgnjKW` |
| `contribution` | `contribution` | `kHilDT8ZXPv0nsZFsUjjX9Bn8F` |
| `info` | `info` | `n11zf5UTDWJf3hnP2hCCvUoegWBic` |
| `netAsset` | `netAsset` | `lpThEwzPwkD` |
| `issuanceInfo` | `issuanceInfo` | `pB8mfzC58tVNrPB5h1y69DS` |
| `recommendedPeriod` | `recommendedPeriod` | `pHghJhE3yblFRxf5` |
| `displayName` | `displayName` | `String` |
| `companyLink` | `companyLink` | `String` |
| `icon` | `icon` | `String` |

### `mku`

`ru/gazprombank/android/mobilebank/mku.java` - class

| Field | JSON | Type |
|---|---|---|
| `partnersList` | `partnersList` | `List<ldu>` |
| `title` | `title` | `String` |

### `mlRL07QXjPFuVka3b`

`ru/gazprombank/android/mobilebank/mlRL07QXjPFuVka3b.java` - class

| Field | JSON | Type |
|---|---|---|
| `saleChannelName` | `saleChannelName` | `String` |
| `creditProfileParameters` | `creditProfileParameters` | `pzTiVGYPbInaywJpAaof` |

### `mlx`

`ru/gazprombank/android/mobilebank/mlx.java` - class

| Field | JSON | Type |
|---|---|---|
| `dictionaryEntries` | `dictionaryEntries` | `List<ZfiJJwpt7ozkYAUZEnHrD>` |

### `mlzQn2vybNar64Ae7qRZz1TErx7`

`ru/gazprombank/android/mobilebank/mlzQn2vybNar64Ae7qRZz1TErx7.java` - class

| Field | JSON | Type |
|---|---|---|
| `systemName` | `systemName` | `String` |
| `systemVersion` | `systemVersion` | `String` |

### `mna0`

`ru/gazprombank/android/mobilebank/mna0.java` - class

| Field | JSON | Type |
|---|---|---|

### `mol`

`ru/gazprombank/android/mobilebank/mol.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `String` |
| `header` | `header` | `String` |
| `items` | `items` | `List<ool>` |

### `MortgageApplicationStatusDto`

`ru/gazprombank/mobile/bank/feature_mortgage_application/data/model/MortgageApplicationStatusDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `APPROVED_TURBO` | `approved` | `enum` |
| `APPROVED_FULL` | `approved_full` | `enum` |
| `APPROVED_MULTI` | `approved_multi` | `enum` |
| `NOT_SALARY_CLIENT` | `not_salary_client` | `enum` |
| `IN_PROGRESS` | `in_progress` | `enum` |
| `NO_STATUS` | `no_status` | `enum` |
| `REJECTED` | `rejected` | `enum` |
| `REJECTED_CLIENT` | `client_rejected` | `enum` |
| `DECLINE_CONSENT_DP` | `decline_consent_dp` | `enum` |

### `MortgageApplicationStatusTypeDto`

`ru/gazprombank/mobile/bank/feature_mortgage_application/data/model/MortgageApplicationStatusTypeDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `DRAFT` | `draft` | `enum` |
| `WILL` | `will` | `enum` |

### `MortgageAppScenarioStatusCode`

`ru/gazprombank/mobile/bank/feature_mortgage_application/data/model/MortgageAppScenarioStatusCode.java` - class

| Field | JSON | Type |
|---|---|---|
| `DECLINE` | `DECLINE` | `enum` |
| `DECLINE_CONSENT_DP` | `DECLINE_CONSENT_DP` | `enum` |
| `DECLINE_NON_SALARY_CLIENT` | `DECLINE_NON_SALARY_CLIENT` | `enum` |
| `NOT_SALARY_CLIENT` | `NOT_SALARY_CLIENT` | `enum` |
| `APPROVED_MULTI` | `APPROVED_MULTI` | `enum` |
| `PROCESS` | `PROCESS` | `enum` |
| `ERROR` | `ERROR` | `enum` |

### `MortgageInsuranceLinkActionType`

`ru/gazprombank/mobile/bank/feature_mortgage_insurance/data/model/MortgageInsuranceLinkActionType.java` - class

| Field | JSON | Type |
|---|---|---|
| `URL` | `URL` | `enum` |
| `EMAIL` | `EMAIL` | `enum` |

### `MortgageInsuranceProlongationStatus`

`ru/gazprombank/mobile/bank/feature_mortgage_insurance/data/model/MortgageInsuranceProlongationStatus.java` - class

| Field | JSON | Type |
|---|---|---|
| `ACCEPTED` | `accepted` | `enum` |
| `COMPLETED` | `completed` | `enum` |
| `ERROR` | `error` | `enum` |

### `mpk`

`ru/gazprombank/android/mobilebank/mpk.java` - class

| Field | JSON | Type |
|---|---|---|
| `clientBranchId` | `clientBranchId` | `String` |
| `employeeEmail` | `employeeEmail` | `String` |
| `employeeMobilePhone` | `employeeMobilePhone` | `String` |
| `employeePhone` | `employeePhone` | `String` |
| `employeeBranchId` | `employeeCurrentBranchId` | `String` |
| `employeeLogin` | `employeeLogin` | `String` |
| `assignmentStartDate` | `assignmentStartDate` | `String` |
| `isChangeManagerInProcess` | `changeManager` | `Boolean` |
| `employeeName` | `employeeFullName` | `String` |
| `employeeRole` | `employeeRoleDescription` | `String` |

### `mpp`

`ru/gazprombank/android/mobilebank/mpp.java` - class

| Field | JSON | Type |
|---|---|---|
| `bannerLkId` | `bannerLkId` | `String` |
| `productAmount` | `productAmount` | `fg00` |
| `contactId` | `contactId` | `String` |
| `label` | `label` | `LabelEntity` |
| `description` | `description` | `String` |
| `cardProduct` | `cardProduct` | `B6a8t1poJ7sYSUpTZE33cP` |
| `smallView` | `smallView` | `m7b0` |
| `endDate` | `endDate` | `String` |
| `productRate` | `productRate` | `w910` |
| `startDate` | `startDate` | `String` |
| `priority` | `priority` | `String` |
| `term` | `term` | `rke0` |
| `offerId` | `offerId` | `String` |
| `segment` | `segment` | `String` |
| `depositProduct` | `deposit` | `B6a8t1poJ7sYSUpTZE33cP` |
| `advBadge` | `advBadge` | `AdvBadge` |
| `descriptionStyle` | `descriptionStyle` | `String` |
| `productType` | `product` | `oGG367fGA8c2` |
| `creditProduct` | `credit` | `B6a8t1poJ7sYSUpTZE33cP` |
| `actionButton` | `actionButton` | `ActionButton` |
| `tabs` | `tabs` | `List<VuH7xzyV3nF45AE9vZeREryMWn>` |
| `info` | `channelAdditionalInfo` | `a8LS303YobUgEXFLtX` |
| `offerName` | `offerName` | `String` |
| `closeButton` | `closeButton` | `f2MISPOw3PqUHnhJcCMjT5qfb` |
| `offerNameStyle` | `offerNameStyle` | `String` |

### `mptx04AooUGxVXbTx5XYb1hDQQ`

`ru/gazprombank/android/mobilebank/mptx04AooUGxVXbTx5XYb1hDQQ.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `description` | `description` | `String` |

### `mr`

`ru/gazprombank/android/mobilebank/mr.java` - class

| Field | JSON | Type |
|---|---|---|
| `screen` | `screen` | `ScreenModel` |
| `authorization` | `authorization` | `AuthorizationModel` |
| `native` | `native` | `yqn` |
| `scenarioId` | `scenarioId` | `String` |

### `ms00`

`ru/gazprombank/android/mobilebank/ms00.java` - class

| Field | JSON | Type |
|---|---|---|
| `primary` | `primary` | `String` |
| `gradientFrom` | `gradientFrom` | `String` |
| `secondary` | `secondary` | `String` |
| `default` | `default` | `String` |
| `gradientTo` | `gradientTo` | `String` |

### `MSaynduMwUSG`

`ru/gazprombank/android/mobilebank/MSaynduMwUSG.java` - class

| Field | JSON | Type |
|---|---|---|
| `categories` | `categories` | `List<String>` |
| `title` | `title` | `String` |

### `msp`

`ru/gazprombank/android/mobilebank/msp.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `String` |
| `hash` | `hash` | `String` |

### `mtc0`

`ru/gazprombank/android/mobilebank/mtc0.java` - class

| Field | JSON | Type |
|---|---|---|
| `subTabs` | `subTabs` | `List<vqc0>` |

### `mtFfU18l94I`

`ru/gazprombank/android/mobilebank/mtFfU18l94I.java` - class

| Field | JSON | Type |
|---|---|---|
| `name` | `serviceName` | `String` |
| `restrictionReason` | `reason` | `String` |
| `isAvailable` | `isAvailable` | `boolean` |
| `displayName` | `serviceDisplayName` | `String` |
| `displayDescription` | `serviceDisplayDescription` | `String` |
| `isConnected` | `isConnected` | `boolean` |

### `MTRZ6ktxvMXnMzPX4gH`

`ru/gazprombank/android/mobilebank/MTRZ6ktxvMXnMzPX4gH.java` - class

| Field | JSON | Type |
|---|---|---|
| `channel` | `channel` | `String` |
| `systemId` | `systemId` | `String` |

### `MultipartBody`

`okhttp3/MultipartBody.java` - class

| Field | JSON | Type |
|---|---|---|
| `boundaryByteString` | `boundaryByteString` | `ByteString` |
| `contentLength` | `contentLength` | `long` |
| `contentType` | `contentType` | `MediaType` |
| `parts` | `parts` | `List<Part>` |
| `type` | `type` | `MediaType` |
| `boundary` | `boundary` | `ByteString` |
| `parts` | `parts` | `List<Part>` |
| `type` | `type` | `MediaType` |

### `mUy225xGeqb9`

`ru/gazprombank/android/mobilebank/mUy225xGeqb9.java` - class

| Field | JSON | Type |
|---|---|---|
| `icon` | `icon` | `String` |
| `issuer` | `issuer` | `String` |
| `subtitle` | `subtitle` | `String` |
| `amount` | `amount` | `double` |
| `currency` | `currency` | `String` |
| `title` | `title` | `String` |

### `mv6`

`ru/gazprombank/android/mobilebank/mv6.java` - class

| Field | JSON | Type |
|---|---|---|
| `longitude` | `longitude` | `double` |
| `latitude` | `latitude` | `double` |

### `mvz`

`ru/gazprombank/android/mobilebank/mvz.java` - class

| Field | JSON | Type |
|---|---|---|
| `filter` | `filter` | `CrUrKONv14urtbMVhC` |

### `mw90`

`ru/gazprombank/android/mobilebank/mw90.java` - class

| Field | JSON | Type |
|---|---|---|
| `tabProperties` | `tabProperties` | `List<szd0>` |
| `subTabProperties` | `subTabProperties` | `List<szd0>` |

### `mwCLKy1G0jgGL8g0jvPDrT3skhc`

`ru/gazprombank/android/mobilebank/mwCLKy1G0jgGL8g0jvPDrT3skhc.java` - class

| Field | JSON | Type |
|---|---|---|
| `creditProfileTypeCodes` | `creditProfileTypeCodes` | `List<String>` |
| `periodCreateApp` | `periodCreateApp` | `String` |

### `MWe5syUR75FelDITyOU9uG9yJDds`

`ru/gazprombank/android/mobilebank/MWe5syUR75FelDITyOU9uG9yJDds.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `bankDepartment` | `department` | `IJVuSK1U5G2K7CEW2uzDsN` |

### `mx6`

`ru/gazprombank/android/mobilebank/mx6.java` - class

| Field | JSON | Type |
|---|---|---|
| `filter` | `filter` | `CrUrKONv14urtbMVhC` |

### `mxDcsAk7RhgMrwo1QghrY`

`ru/gazprombank/android/mobilebank/mxDcsAk7RhgMrwo1QghrY.java` - class

| Field | JSON | Type |
|---|---|---|
| `active` | `active` | `String` |
| `device` | `device` | `DgM8SAnfH83h9vB5EzSMVbxmzx` |
| `app` | `app` | `String` |
| `bindDeviceInfo` | `agent` | `g18UCyTETIoDJa65J95V5ugB` |
| `isCurrent` | `current` | `boolean` |
| `token` | `token` | `String` |

### `my6`

`ru/gazprombank/android/mobilebank/my6.java` - class

| Field | JSON | Type |
|---|---|---|
| `filter` | `filter` | `ny6` |
| `clientContext` | `clientContext` | `suTLKXb8Hr6iFCbrcabG39h` |

### `mYHjrbbtyXof9c3z7qqJlionIo`

`ru/gazprombank/android/mobilebank/mYHjrbbtyXof9c3z7qqJlionIo.java` - class

| Field | JSON | Type |
|---|---|---|
| `region` | `region` | `l5vcXjrE2P4qFkmmYzOE4FvFIfKMf` |

### `myi0`

`ru/gazprombank/android/mobilebank/myi0.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `String` |
| `isActive` | `isActive` | `Boolean` |
| `isHomeScreen` | `isHomeScreen` | `Boolean` |
| `title` | `title` | `String` |
| `description` | `description` | `String` |
| `value` | `value` | `String` |

### `MyProductsActionParamResponse`

`ru/gazprombank/mobile/bank/insuranceserviceproducts/data/api/response/MyProductsActionParamResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `value` | `value` | `String` |

### `MyProductsActionResponse`

`ru/gazprombank/mobile/bank/insuranceserviceproducts/data/api/response/MyProductsActionResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `actionText` | `actionText` | `String` |
| `scenarioId` | `scenarioId` | `String` |
| `params` | `params` | `List<MyProductsActionParamResponse>` |

### `MyProductsResponse`

`ru/gazprombank/mobile/bank/insuranceserviceproducts/data/api/response/MyProductsResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `icon` | `icon` | `String` |
| `consentApi` | `consentApi` | `String` |
| `sheet` | `sheet` | `MyProductsSheetResponse` |

### `MyProductsScreenElementResponse`

`ru/gazprombank/mobile/bank/insuranceserviceproducts/data/api/response/MyProductsScreenElementResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `String` |
| `action` | `action` | `MyProductsActionResponse` |
| `text` | `text` | `String` |
| `code` | `code` | `String` |
| `required` | `required` | `Boolean` |

### `MyProductsSheetResponse`

`ru/gazprombank/mobile/bank/insuranceserviceproducts/data/api/response/MyProductsSheetResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `description` | `description` | `String` |
| `errorText` | `errorText` | `String` |
| `screenElements` | `screenElements` | `List<MyProductsScreenElementResponse>` |

### `mz6`

`ru/gazprombank/android/mobilebank/mz6.java` - class

| Field | JSON | Type |
|---|---|---|
| `level` | `level` | `String` |
| `code` | `code` | `String` |
| `name` | `name` | `String` |
| `kinds` | `objValues` | `List<nz6>` |

### `N`

`ru/bgs/pcm/N.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `Context` |

### `n0`

`ru/bgs/pcm/n0.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `C2677c` |
| `b` | `b` | `C2703v` |
| `c` | `c` | `s0` |
| `d` | `d` | `List<String>` |

### `n04`

`ru/gazprombank/android/mobilebank/n04.java` - class

| Field | JSON | Type |
|---|---|---|
| `orderId` | `orderId` | `String` |
| `values` | `values` | `List<vdi0>` |
| `command` | `command` | `Command` |
| `screenStage` | `screenStage` | `String` |
| `screenId` | `screenId` | `String` |
| `clientContext` | `clientContext` | `nFxbpcETG5Hmwe` |

### `n07`

`ru/gazprombank/android/mobilebank/n07.java` - class

| Field | JSON | Type |
|---|---|---|
| `segmentPath` | `segmentPath` | `List<String>` |
| `paginate` | `paginate` | `axt` |

### `n0f`

`ru/gazprombank/android/mobilebank/n0f.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `description` | `description` | `String` |

### `n11zf5UTDWJf3hnP2hCCvUoegWBic`

`ru/gazprombank/android/mobilebank/n11zf5UTDWJf3hnP2hCCvUoegWBic.java` - class

| Field | JSON | Type |
|---|---|---|
| `heading` | `heading` | `String` |
| `value` | `value` | `String` |

### `n2f`

`ru/gazprombank/android/mobilebank/n2f.java` - class

| Field | JSON | Type |
|---|---|---|
| `platform` | `platform` | `String` |
| `version` | `version` | `String` |

### `n310`

`ru/gazprombank/android/mobilebank/n310.java` - class

| Field | JSON | Type |
|---|---|---|
| `item` | `item` | `T` |
| `screen` | `screen` | `ScreenModel` |

### `n3e0`

`ru/gazprombank/android/mobilebank/n3e0.java` - class

| Field | JSON | Type |
|---|---|---|
| `backgroundStyle` | `backgroundStyle` | `String` |
| `text` | `text` | `String` |
| `textStyle` | `textStyle` | `String` |

### `n3r`

`ru/gazprombank/android/mobilebank/n3r.java` - class

| Field | JSON | Type |
|---|---|---|
| `partnerLogo` | `partner.largeIcon` | `pdr` |

### `n4g`

`ru/gazprombank/android/mobilebank/n4g.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `Integer` |
| `location` | `location` | `String` |
| `version` | `version` | `Integer` |
| `zone` | `zone` | `String` |
| `channel` | `channel` | `String` |

### `N4iEtEL7opMTfirZgxgUBtAmZ8`

`ru/gazprombank/android/mobilebank/N4iEtEL7opMTfirZgxgUBtAmZ8.java` - class

| Field | JSON | Type |
|---|---|---|
| `bonusBanners` | `bonusBanners` | `List<tOBnT4DmeEG7pI73QN6WibMp>` |

### `n5n`

`ru/gazprombank/android/mobilebank/n5n.java` - class

| Field | JSON | Type |
|---|---|---|
| `name` | `name` | `String` |
| `url` | `url` | `String` |

### `n9dGnI1qUziixM8zA3Wc`

`ru/gazprombank/android/mobilebank/n9dGnI1qUziixM8zA3Wc.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `value` | `value` | `String` |
| `info` | `info` | `String` |
| `comment` | `comment` | `String` |

### `naa0`

`ru/gazprombank/android/mobilebank/naa0.java` - class

| Field | JSON | Type |
|---|---|---|
| `position` | `position` | `Integer` |
| `paragraph` | `paragraph` | `String` |

### `NameAndCodeModel`

`ru/gazprombank/mobile/bank/core_network/model/baseresponse/NameAndCodeModel.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `name` | `name` | `String` |

### `Native`

`ru/gazprombank/mobile/bank/digital_ruble/feature_accept_docs/data/Native.java` - class

| Field | JSON | Type |
|---|---|---|
| `fiId` | `fiId` | `FiId` |
| `participantId` | `participantId` | `ParticipantId` |
| `participantWalletId` | `participantWalletId` | `ParticipantWalletId` |

### `NativeObject`

`com/yandex/runtime/NativeObject.java` - class

| Field | JSON | Type |
|---|---|---|
| `canBeDeletedInBackground` | `canBeDeletedInBackground` | `boolean` |
| `nativeObject` | `nativeObject` | `long` |

### `NboBanner`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/NboBanner.java` - class

| Field | JSON | Type |
|---|---|---|
| `buttonText` | `button` | `String` |
| `icon` | `icon` | `String` |
| `subtitle` | `subtitle` | `String` |
| `title` | `title` | `String` |

### `NboProduct`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/NboProduct.java` - class

| Field | JSON | Type |
|---|---|---|
| `bigBanner` | `bigBanner` | `NboBanner` |
| `code` | `code` | `String` |
| `smallBanner` | `smallBanner` | `NboBanner` |

### `NboRequest`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/NboRequest.java` - class

| Field | JSON | Type |
|---|---|---|
| `bigBanner` | `bigBanner` | `NboBanner` |
| `products` | `products` | `List<NboProduct>` |
| `smallBanner` | `smallBanner` | `NboBanner` |
| `visible` | `visible` | `Boolean` |

### `NboRequestData`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/NboRequestData.java` - class

| Field | JSON | Type |
|---|---|---|
| `callPoint` | `callPoint` | `String` |
| `visible` | `visible` | `Boolean` |
| `visitPurposeCode` | `visitPurposeCode` | `String` |

### `nd70`

`ru/gazprombank/android/mobilebank/nd70.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `value` | `value` | `String` |
| `displayValue` | `displayValue` | `String` |

### `NDRc9MRlm2E`

`ru/gazprombank/android/mobilebank/NDRc9MRlm2E.java` - class

| Field | JSON | Type |
|---|---|---|
| `departmentCodes` | `departmentCodes` | `List<String>` |
| `types` | `types` | `List<CurrencyRateMarkTypeData>` |
| `segmentTypes` | `segmentTypes` | `List<String>` |
| `baseCurrency` | `baseCurrencies` | `List<String>` |

### `ndSVPHYv5kcidAEOCh8XjFUy7g`

`ru/gazprombank/android/mobilebank/ndSVPHYv5kcidAEOCh8XjFUy7g.java` - class

| Field | JSON | Type |
|---|---|---|
| `events` | `events` | `CrUrKONv14urtbMVhC` |

### `NDUQwhMaU7`

`ru/gazprombank/android/mobilebank/NDUQwhMaU7.java` - class

| Field | JSON | Type |
|---|---|---|
| `order` | `order` | `Integer` |
| `header` | `header` | `String` |
| `description` | `description` | `String` |

### `nel`

`ru/gazprombank/android/mobilebank/nel.java` - class

| Field | JSON | Type |
|---|---|---|
| `informerForBpl` | `informerForBpl` | `aH5O0f5I5uO46j5UM` |
| `questions` | `questions` | `List<XuDpQxsi03>` |
| `buttonTitle` | `buttonTitle` | `String` |
| `bonusLoyaltyBalanceLastPeriod` | `bonusLoyaltyBalanceLastPeriod` | `Hxp7cgpylxLOkTXDOpqpVUo71` |
| `informerForExpense` | `informerForExpense` | `pQIvx1Ifzq6` |
| `bonusLoyaltyAlert` | `bonusLoyaltyAlert` | `CrUrKONv14urtbMVhC` |
| `bonusLoyaltyCategories` | `bonusLoyaltyCategories` | `sJZAY15P3ZpovH6yaM` |
| `bonusLoyaltyHelp` | `bonusLoyaltyHelp` | `Zrfra1t6iUDdZ6tWkaNI` |
| `title` | `title` | `String` |
| `introslide` | `introslide` | `List<fU7UGnB8OWgIGAqitOZQ>` |
| `statuses` | `statuses` | `List<bxxET2HCTp>` |
| `informerButton` | `informerButton` | `String` |
| `informerTitle` | `informerTitle` | `String` |
| `bonusLoyaltyOpenAccount` | `bonusLoyaltyOpenAccount` | `giokf9pMDoMP61F5iAFcyUoihjCf` |
| `bonusLoyaltyNoPoints` | `bonusLoyaltyNoPoints` | `dn3Mz87n8Q1m9TgIWgDZ` |

### `NetworkTimeouts`

`ru/bgs/pcm/model/NetworkTimeouts.java` - class

| Field | JSON | Type |
|---|---|---|
| `connectTimeout` | `connectTimeout` | `long` |
| `readTimeout` | `readTimeout` | `long` |
| `writeTimeout` | `writeTimeout` | `long` |

### `NF6LI2vgjic8MXabPIsIxJHhjAhj`

`ru/gazprombank/android/mobilebank/NF6LI2vgjic8MXabPIsIxJHhjAhj.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `cardId` | `cardId` | `String` |
| `shortName` | `shortName` | `String` |
| `paySystem` | `paySystem` | `String` |
| `cardCategory` | `cardCategory` | `String` |
| `name` | `name` | `String` |
| `mediaType` | `mediaType` | `String` |
| `personificationType` | `personificationType` | `String` |
| `reissueRate` | `reissueRate` | `ba50` |
| `descriptionMessages` | `descriptionMessages` | `List<Q234rLcOO8RlMlDz6nvYw1V>` |
| `detailName` | `detailName` | `String` |
| `isPublished` | `isPublished` | `boolean` |

### `nf9`

`ru/gazprombank/android/mobilebank/nf9.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `required` | `required` | `Boolean` |
| `text` | `text` | `String` |
| `anchor` | `anchor` | `String` |
| `link` | `link` | `String` |

### `nFxbpcETG5Hmwe`

`ru/gazprombank/android/mobilebank/nFxbpcETG5Hmwe.java` - class

| Field | JSON | Type |
|---|---|---|
| `version` | `version` | `String` |
| `clientDateTime` | `clientDateTime` | `String` |
| `way` | `way` | `String` |

### `nG5USXyIE1oErWbpNt3AX`

`ru/gazprombank/android/mobilebank/nG5USXyIE1oErWbpNt3AX.java` - class

| Field | JSON | Type |
|---|---|---|
| `uuid` | `uuid` | `String` |
| `banners` | `banners` | `List<AdditionalProductsBanner>` |
| `action` | `action` | `AdditionalProductsAction` |
| `maxElements` | `maxElements` | `int` |
| `title` | `title` | `String` |
| `titleStyle` | `titleStyle` | `String` |
| `backgroundStyle` | `backgroundStyle` | `String` |

### `nge0`

`ru/gazprombank/android/mobilebank/nge0.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `auto` | `auto` | `hge0` |
| `categoryCode` | `categoryCode` | `String` |
| `scenarioId` | `scenarioId` | `String` |
| `description` | `description` | `String` |
| `isPeriodic` | `isPeriodic` | `boolean` |

### `nh70`

`ru/gazprombank/android/mobilebank/nh70.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `String` |
| `label` | `label` | `String` |
| `value` | `value` | `String` |
| `action` | `action` | `d310` |

### `nhh0`

`ru/gazprombank/android/mobilebank/nhh0.java` - class

| Field | JSON | Type |
|---|---|---|
| `name` | `name` | `String` |

### `nhq`

`ru/gazprombank/android/mobilebank/nhq.java` - class

| Field | JSON | Type |
|---|---|---|
| `messages` | `availability_info` | `List<OmniSonMessageResponse>` |

### `nif0`

`ru/gazprombank/android/mobilebank/nif0.java` - class

| Field | JSON | Type |
|---|---|---|
| `dateFrom` | `dateFrom` | `String` |
| `dateTo` | `dateTo` | `String` |
| `amount` | `amount` | `String` |

### `nik`

`ru/gazprombank/android/mobilebank/nik.java` - class

| Field | JSON | Type |
|---|---|---|
| `paymentId` | `gppTrxId` | `String` |
| `paymentCardId` | `extId` | `String` |

### `nipmNmlHMMHrURXDX`

`ru/gazprombank/android/mobilebank/nipmNmlHMMHrURXDX.java` - class

| Field | JSON | Type |
|---|---|---|
| `accNumber` | `accNumber` | `String` |
| `isActive` | `isActive` | `Boolean` |
| `startDate` | `startDate` | `String` |
| `endDate` | `endDate` | `String` |

### `NIrqdZk5OJIWsRsKp9eo`

`ru/gazprombank/android/mobilebank/NIrqdZk5OJIWsRsKp9eo.java` - class

| Field | JSON | Type |
|---|---|---|
| `uuid` | `uuid` | `String` |
| `cellData` | `cellData` | `jN1Qc0hFD2i4Jfyt` |

### `nix`

`ru/gazprombank/android/mobilebank/nix.java` - class

| Field | JSON | Type |
|---|---|---|
| `dateFrom` | `dateFrom` | `String` |
| `direction` | `direction` | `List<String>` |
| `outputType` | `outputType` | `String` |
| `merchName` | `merchName` | `String` |
| `dateTo` | `dateTo` | `String` |
| `extIds` | `extIds` | `List<String>` |
| `groupCount` | `groupCount` | `Integer` |

### `njl`

`ru/gazprombank/android/mobilebank/njl.java` - class

| Field | JSON | Type |
|---|---|---|
| `items` | `items` | `List<xsg>` |

### `nk80`

`ru/gazprombank/android/mobilebank/nk80.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `metadata` | `metadata` | `List<mol>` |
| `additionalConditions` | `additionalConditions` | `goTIeaWH5HzYKhmib8` |
| `selectionDate` | `selectionDate` | `String` |
| `description` | `description` | `String` |
| `name` | `name` | `String` |
| `iconUrl` | `iconUrl` | `String` |
| `mccCodes` | `mccCodes` | `List<String>` |

### `nk90`

`ru/gazprombank/android/mobilebank/nk90.java` - class

| Field | JSON | Type |
|---|---|---|
| `filter` | `filter` | `r15` |

### `nkh0`

`ru/gazprombank/android/mobilebank/nkh0.java` - class

| Field | JSON | Type |
|---|---|---|
| `key` | `key` | `String` |
| `value` | `value` | `String` |

### `nkLbvdyJSa9`

`ru/gazprombank/android/mobilebank/nkLbvdyJSa9.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `items` | `items` | `List<mptx04AooUGxVXbTx5XYb1hDQQ>` |

### `nkm`

`ru/gazprombank/android/mobilebank/nkm.java` - class

| Field | JSON | Type |
|---|---|---|
| `key` | `key` | `String` |
| `value` | `value` | `String` |

### `nkoii8PHh6wJoBjLF8`

`ru/gazprombank/android/mobilebank/nkoii8PHh6wJoBjLF8.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `ratePoints` | `ratePoints` | `List<YIMbfX7I71CxG0XGKlpg1L4QGvu>` |
| `additionalServicePoints` | `additionalServicePoints` | `List<oIryYj3SlOqA>` |
| `name` | `name` | `String` |
| `description` | `description` | `String` |
| `discount` | `discount` | `double` |

### `nLd1GIYg3lkK3Db16rZWSycc`

`ru/gazprombank/android/mobilebank/nLd1GIYg3lkK3Db16rZWSycc.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `steps` | `steps` | `List<sJZAY15P3ZpovH6yaM>` |
| `examples` | `examples` | `List<Hxp7cgpylxLOkTXDOpqpVUo71>` |
| `blocks` | `blocks` | `List<CrUrKONv14urtbMVhC>` |

### `NLW7qMgAhtjsmTYOPv`

`ru/gazprombank/android/mobilebank/NLW7qMgAhtjsmTYOPv.java` - class

| Field | JSON | Type |
|---|---|---|
| `partners` | `partners` | `List<buq>` |

### `nMjkOsjp7R5OcX6MlkdYQtCGylh`

`ru/gazprombank/android/mobilebank/nMjkOsjp7R5OcX6MlkdYQtCGylh.java` - class

| Field | JSON | Type |
|---|---|---|
| `header` | `header` | `String` |
| `text` | `text` | `String` |
| `actions` | `actions` | `List<Eyg9l6mzoQNEkQk5y4JsD>` |

### `nna0`

`ru/gazprombank/android/mobilebank/nna0.java` - class

| Field | JSON | Type |
|---|---|---|
| `count` | `count` | `Integer` |
| `documentList` | `documentList` | `List<zka0>` |

### `nni0`

`ru/gazprombank/android/mobilebank/nni0.java` - class

| Field | JSON | Type |
|---|---|---|
| `orderId` | `orderId` | `String` |

### `no2`

`ru/gazprombank/android/mobilebank/no2.java` - class

| Field | JSON | Type |
|---|---|---|
| `extId` | `extId` | `String` |
| `filter` | `filter` | `zm2` |
| `jsonOutputFormat` | `jsonOutputFormat` | `String` |

### `Node`

`com/google/gson/internal/LinkedTreeMap.java` - class

| Field | JSON | Type |
|---|---|---|
| `allowNullValue` | `allowNullValue` | `boolean` |
| `height` | `height` | `int` |
| `key` | `key` | `K` |
| `left` | `left` | `Node<K, V>` |
| `next` | `next` | `Node<K, V>` |
| `parent` | `parent` | `Node<K, V>` |
| `prev` | `prev` | `Node<K, V>` |
| `right` | `right` | `Node<K, V>` |
| `value` | `value` | `V` |

### `nog`

`ru/gazprombank/android/mobilebank/nog.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `extParameters` | `extParameters` | `d94` |
| `scenarioId` | `scenarioId` | `String` |
| `amount` | `amount` | `String` |
| `description` | `description` | `String` |
| `date` | `date` | `String` |

### `np29UJuLuq3R`

`ru/gazprombank/android/mobilebank/np29UJuLuq3R.java` - class

| Field | JSON | Type |
|---|---|---|
| `version` | `version` | `String` |
| `clientDateTime` | `clientDateTime` | `String` |
| `way` | `way` | `String` |

### `npa0`

`ru/gazprombank/android/mobilebank/npa0.java` - class

| Field | JSON | Type |
|---|---|---|
| `orderId` | `orderId` | `String` |
| `title` | `title` | `String` |
| `value` | `value` | `String` |

### `npj`

`ru/gazprombank/android/mobilebank/npj.java` - class

| Field | JSON | Type |
|---|---|---|
| `isMaster` | `isMaster` | `Boolean` |
| `dataPackage` | `package` | `CrUrKONv14urtbMVhC` |

### `npp`

`ru/gazprombank/android/mobilebank/npp.java` - class

| Field | JSON | Type |
|---|---|---|
| `promoActionId` | `promoActionId` | `String` |
| `linkType` | `linkType` | `String` |
| `linkUrl` | `linkUrl` | `String` |
| `badges` | `badges` | `List<DXU9dU4eREqrQSfcTKtCuY4>` |
| `monthText` | `monthText` | `String` |
| `displayOrder` | `displayOrder` | `int` |
| `style` | `style` | `hqc0` |
| `isParticipating` | `isParticipating` | `boolean` |
| `title` | `title` | `String` |

### `nr4`

`ru/gazprombank/android/mobilebank/nr4.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `title` | `title` | `String` |

### `nre`

`ru/gazprombank/android/mobilebank/nre.java` - class

| Field | JSON | Type |
|---|---|---|
| `grn` | `grn` | `String` |
| `goal` | `goal` | `String` |
| `brand` | `brandName` | `String` |
| `model` | `modelName` | `String` |
| `yearOfManufacture` | `yearOfManufacture` | `String` |

### `ns90`

`ru/gazprombank/android/mobilebank/ns90.java` - class

| Field | JSON | Type |
|---|---|---|
| `list` | `list` | `List<ge70>` |

### `nsm`

`ru/gazprombank/android/mobilebank/nsm.java` - class

| Field | JSON | Type |
|---|---|---|
| `cities` | `cities` | `List<lsm>` |

### `nsp`

`ru/gazprombank/android/mobilebank/nsp.java` - class

| Field | JSON | Type |
|---|---|---|
| `validTo` | `validTo` | `String` |
| `offers` | `offers` | `List<AqYl5yfCOJq5Lnak6VT>` |
| `screenTitle` | `screenTitle` | `String` |
| `appNumber` | `appNumber` | `String` |
| `rejectScenario` | `rejectScenario` | `yb50` |

### `ntc0`

`ru/gazprombank/android/mobilebank/ntc0.java` - class

| Field | JSON | Type |
|---|---|---|
| `uuid` | `uuid` | `String` |
| `subTabs` | `subTabs` | `List<wqc0>` |
| `colorTitle` | `colorTitle` | `String` |
| `title` | `title` | `String` |
| `visible` | `visible` | `Boolean` |
| `tab` | `tab` | `String` |
| `tabStatus` | `tabStatus` | `String` |
| `position` | `position` | `Integer` |

### `NTcyMbdTQrBKhgjoeV7zIZ`

`ru/gazprombank/android/mobilebank/NTcyMbdTQrBKhgjoeV7zIZ.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `description` | `description` | `String` |

### `ntd0`

`ru/gazprombank/android/mobilebank/ntd0.java` - class

| Field | JSON | Type |
|---|---|---|
| `systemId` | `systemId` | `String` |
| `rawId` | `rawId` | `String` |

### `ntg`

`ru/gazprombank/android/mobilebank/ntg.java` - class

| Field | JSON | Type |
|---|---|---|
| `screenId` | `screenId` | `String` |
| `icon` | `icon` | `String` |
| `email` | `email` | `String` |
| `phone` | `phone` | `String` |
| `app` | `app` | `UrJHTE3TFrJmITgEIR` |
| `screenType` | `screenType` | `ScreenTypeResponse` |
| `name` | `name` | `String` |
| `copy` | `copy` | `String` |
| `file` | `file` | `String` |
| `web` | `web` | `String` |

### `nueAAkVCoKC`

`ru/gazprombank/android/mobilebank/nueAAkVCoKC.java` - class

| Field | JSON | Type |
|---|---|---|
| `ownerName` | `ownerName` | `String` |
| `repayments` | `repayments` | `List<f3LQb0FZrbl0Rlb1oX1zpKf2RS>` |
| `contractCloseDatePlan` | `contractCloseDatePlan` | `String` |
| `contractNumber` | `contractNumber` | `String` |
| `contractCreationDate` | `contractCreationDate` | `String` |
| `contractStartDate` | `contractStartDate` | `String` |

### `nuMxwKGFW7Xs6pVXgU`

`ru/gazprombank/android/mobilebank/nuMxwKGFW7Xs6pVXgU.java` - class

| Field | JSON | Type |
|---|---|---|
| `atmPartners` | `atmPartners` | `List<CrUrKONv14urtbMVhC>` |

### `nUwVbut0LZv6v9WM1Q6zDgsNSm9`

`ru/gazprombank/android/mobilebank/nUwVbut0LZv6v9WM1Q6zDgsNSm9.java` - class

| Field | JSON | Type |
|---|---|---|
| `heading` | `heading` | `String` |
| `value` | `value` | `String` |

### `nw10`

`ru/gazprombank/android/mobilebank/nw10.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `programDetailInfo` | `programDetailInfo` | `yw10` |
| `programDetailBanners` | `programDetailBanners` | `List<tw10>` |
| `bannerImage` | `bannerImage` | `String` |
| `colorBackground` | `colorBackground` | `String` |
| `description` | `description` | `String` |

### `nw60`

`ru/gazprombank/android/mobilebank/nw60.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `description` | `description` | `String` |

### `ny6`

`ru/gazprombank/android/mobilebank/ny6.java` - class

| Field | JSON | Type |
|---|---|---|
| `currency` | `showCurrency` | `String` |

### `nym`

`ru/gazprombank/android/mobilebank/nym.java` - class

| Field | JSON | Type |
|---|---|---|
| `extId` | `extId` | `String` |
| `kinds` | `kinds` | `List<String>` |

### `Nz44dO3MC4Xv`

`ru/gazprombank/android/mobilebank/Nz44dO3MC4Xv.java` - class

| Field | JSON | Type |
|---|---|---|
| `fieldTitle` | `title` | `String` |
| `fieldHint` | `fieldHint` | `String` |

### `nz6`

`ru/gazprombank/android/mobilebank/nz6.java` - class

| Field | JSON | Type |
|---|---|---|
| `level` | `level` | `String` |
| `code` | `code` | `String` |
| `name` | `name` | `String` |
| `types` | `objValues` | `List<sz6>` |

### `o020`

`ru/gazprombank/android/mobilebank/o020.java` - class

| Field | JSON | Type |
|---|---|---|
| `extId` | `extId` | `String` |

### `o07`

`ru/gazprombank/android/mobilebank/o07.java` - class

| Field | JSON | Type |
|---|---|---|
| `data` | `data` | `n07` |
| `meta` | `meta` | `MetaChannelInfo` |

### `O11JFVygLsvN3`

`ru/gazprombank/android/mobilebank/O11JFVygLsvN3.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `name` | `name` | `String` |
| `department` | `department` | `YQ5HYJxqizDJ9DSixHeMZcxQmc6A` |

### `o150`

`ru/gazprombank/android/mobilebank/o150.java` - class

| Field | JSON | Type |
|---|---|---|
| `contractRefinance` | `contractRefinance` | `String` |
| `refinBranchCode` | `refinBranchCode` | `String` |
| `minPersonalSum` | `minPersonalSum` | `Double` |
| `refinMonthlyPayment` | `refinMonthlyPayment` | `Double` |
| `sumRefinance` | `sumRefinance` | `Double` |
| `refinPercentAmount` | `refinPercentAmount` | `Double` |
| `refinDebtAmount` | `refinDebtAmount` | `Double` |

### `o270`

`ru/gazprombank/android/mobilebank/o270.java` - class

| Field | JSON | Type |
|---|---|---|
| `actionCaption` | `actionCaption` | `String` |
| `steps` | `steps` | `w3c0` |
| `mainSubTitle` | `mainSubTitle` | `String` |
| `mainTitle` | `mainTitle` | `String` |
| `privileges` | `privileges` | `aa00` |

### `o3n`

`ru/gazprombank/android/mobilebank/o3n.java` - class

| Field | JSON | Type |
|---|---|---|
| `question` | `question` | `String` |
| `actionType` | `actionType` | `MortgageInsuranceLinkActionType` |
| `answer` | `answer` | `String` |
| `anchor` | `anchor` | `String` |
| `link` | `action` | `String` |

### `o3r`

`ru/gazprombank/android/mobilebank/o3r.java` - class

| Field | JSON | Type |
|---|---|---|
| `screen` | `screen` | `ScreenModel` |
| `native` | `native` | `n3r` |

### `o450`

`ru/gazprombank/android/mobilebank/o450.java` - class

| Field | JSON | Type |
|---|---|---|
| `url` | `url` | `String` |
| `code` | `code` | `String` |

### `o46`

`ru/gazprombank/android/mobilebank/o46.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `posAmountIsCompleted` | `posAmountIsCompleted` | `Boolean` |
| `posAmount` | `posAmount` | `Integer` |
| `aggregatedBalanceIsCompleted` | `aggregatedBalanceIsCompleted` | `Boolean` |
| `aggregatedBalance` | `aggregatedBalance` | `Integer` |
| `code` | `code` | `String` |
| `salaryAmount` | `salaryAmount` | `Integer` |
| `isCompleted` | `isCompleted` | `boolean` |
| `salaryAmountIsCompleted` | `salaryAmountIsCompleted` | `Boolean` |
| `name` | `name` | `String` |
| `shortName` | `shortName` | `String` |

### `o5d0`

`ru/gazprombank/android/mobilebank/o5d0.java` - class

| Field | JSON | Type |
|---|---|---|
| `answers` | `answers` | `List<p5d0>` |
| `screenCode` | `screenCode` | `String` |

### `o650`

`ru/gazprombank/android/mobilebank/o650.java` - class

| Field | JSON | Type |
|---|---|---|
| `instanceId` | `instanceId` | `String` |
| `sdkCryptogram` | `sdkCryptogram` | `String` |
| `partnerUserId` | `partnerUserId` | `String` |

### `o6a0`

`ru/gazprombank/android/mobilebank/o6a0.java` - class

| Field | JSON | Type |
|---|---|---|
| `primary` | `primary` | `String` |

### `o75`

`ru/gazprombank/android/mobilebank/o75.java` - class

| Field | JSON | Type |
|---|---|---|
| `productsAmounts` | `productCounters` | `gg00` |
| `productShowcase` | `productShowcase` | `List<rg10>` |

### `O7FFzU0aComWFj5ck4vxG8MaLZiD7`

`ru/gazprombank/android/mobilebank/O7FFzU0aComWFj5ck4vxG8MaLZiD7.java` - class

| Field | JSON | Type |
|---|---|---|
| `agreementId` | `agreementId` | `String` |
| `tradingPlatformsBalancesSumm` | `tradingPlatformsBalancesSumm` | `List<Object>` |
| `fullBalancesSumm` | `fullBalancesSumm` | `List<i16>` |
| `agreementNumber` | `agreementNumber` | `String` |
| `agreementType` | `agreementType` | `String` |
| `actualDate` | `actualDate` | `String` |

### `o9g`

`ru/gazprombank/android/mobilebank/o9g.java` - class

| Field | JSON | Type |
|---|---|---|
| `extId` | `extId` | `String` |
| `isBlocked` | `isBlocked` | `boolean` |
| `moneyAccounts` | `moneyAccounts` | `List<tgm>` |
| `closeDate` | `closeDate` | `String` |
| `number` | `number` | `String` |
| `brief` | `brief` | `String` |
| `openingDate` | `openingDate` | `String` |

### `Ob3wu0douDH`

`ru/gazprombank/android/mobilebank/Ob3wu0douDH.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `texts` | `texts` | `List<yzGz2RQiIyF0ca1X2LVNNuLtDL>` |
| `informer` | `informer` | `String` |
| `action` | `action` | `GqFebpuIQcpP54VsAnNaqMA` |

### `obu`

`ru/gazprombank/android/mobilebank/obu.java` - class

| Field | JSON | Type |
|---|---|---|
| `key` | `key` | `String` |
| `value` | `value` | `String` |
| `displayValue` | `displayValue` | `String` |

### `ODRSDPQdSR9ySWwE7RUOjvgaY`

`ru/gazprombank/android/mobilebank/ODRSDPQdSR9ySWwE7RUOjvgaY.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |

### `OEFbOXFPU58Ku`

`ru/gazprombank/android/mobilebank/OEFbOXFPU58Ku.java` - class

| Field | JSON | Type |
|---|---|---|
| `tooltip` | `tooltip` | `String` |
| `date` | `date` | `String` |
| `value` | `value` | `String` |
| `period` | `period` | `int` |
| `periodType` | `periodType` | `String` |

### `of00`

`ru/gazprombank/android/mobilebank/of00.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `String` |
| `elements` | `elements` | `List<t6a0>` |

### `Offense`

`ru/gazprombank/mobile/bank/feature_payment_uin_api/domain/model/Offense.java` - class

| Field | JSON | Type |
|---|---|---|
| `address` | `address` | `Address` |
| `articleCode` | `articleCode` | `String` |
| `coordinates` | `coordinates` | `Coordinates` |
| `date` | `date` | `String` |
| `departmentCode` | `departmentCode` | `String` |
| `departmentName` | `departmentName` | `String` |
| `legalAct` | `legalAct` | `String` |
| `name` | `name` | `String` |
| `registrationPlate` | `registrationPlate` | `String` |

### `OfficeInfoResponse`

`ru/gazprombank/mobile/bank/feature_currency_issue/data/model/OfficeInfoResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `departmentCode` | `departmentCode` | `String` |
| `closestStations` | `closestStations` | `List<MetroStationResponse>` |
| `tags` | `tags` | `List<TagResponse>` |
| `currencies` | `currencies` | `List<CurrencyInfoResponse>` |
| `officeAddress` | `officeAddress` | `String` |
| `officeName` | `officeName` | `String` |
| `schedule` | `schedule` | `String` |

### `ofw`

`ru/gazprombank/android/mobilebank/ofw.java` - class

| Field | JSON | Type |
|---|---|---|
| `categories` | `categories` | `List<rfw>` |

### `og30`

`ru/gazprombank/android/mobilebank/og30.java` - class

| Field | JSON | Type |
|---|---|---|
| `qrTurboData` | `settingParameters` | `String` |

### `oGG367fGA8c2`

`ru/gazprombank/android/mobilebank/oGG367fGA8c2.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `name` | `name` | `String` |
| `type` | `type` | `String` |

### `ogr`

`ru/gazprombank/android/mobilebank/ogr.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `isDisabled` | `isDisabled` | `String` |
| `isVisible` | `visible` | `Boolean` |
| `label` | `label` | `String` |
| `additionalIconUrl` | `additionalIconUrl` | `String` |
| `parentId` | `parentId` | `String` |
| `params` | `params` | `rgr` |
| `operation` | `operation` | `pgr` |
| `order` | `order` | `String` |
| `icon` | `icon` | `String` |

### `ogs`

`ru/gazprombank/android/mobilebank/ogs.java` - class

| Field | JSON | Type |
|---|---|---|
| `scenarioId` | `scenarioId` | `String` |
| `actionCode` | `actionCode` | `String` |
| `appNumber` | `appNumber` | `String` |
| `offerId` | `offerId` | `String` |
| `accessKey` | `accessKey` | `String` |
| `preapprovedId` | `preapprovedId` | `String` |
| `params` | `params` | `List<UoMSS84C4HAGPa8G>` |
| `segmentSubtypeCode` | `segmentSubtypeCode` | `String` |
| `mobileVersionNumber` | `mobileVersionNumber` | `String` |

### `ohh0`

`ru/gazprombank/android/mobilebank/ohh0.java` - class

| Field | JSON | Type |
|---|---|---|
| `filter` | `filter` | `nhh0` |
| `products` | `products` | `List<String>` |

### `ohm`

`ru/gazprombank/android/mobilebank/ohm.java` - class

| Field | JSON | Type |
|---|---|---|
| `categories` | `categories` | `evUXziu2XyMKNhLDzB9tXSkWu` |
| `action` | `action` | `List<vsZ37pYGW14mBqzXMrnExM>` |
| `categoriesAvailableCount` | `categoriesAvailableCount` | `String` |
| `maxPercent` | `maxPercent` | `String` |
| `reportMonth` | `reportMonth` | `String` |

### `OHtb8pfVco`

`ru/gazprombank/android/mobilebank/OHtb8pfVco.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `name` | `name` | `String` |

### `oik`

`ru/gazprombank/android/mobilebank/oik.java` - class

| Field | JSON | Type |
|---|---|---|
| `state` | `state` | `String` |
| `returnURL` | `returnUrl` | `String` |
| `interceptionURL` | `interceptionUrl` | `String` |

### `oIryYj3SlOqA`

`ru/gazprombank/android/mobilebank/oIryYj3SlOqA.java` - class

| Field | JSON | Type |
|---|---|---|
| `rate` | `rate` | `double` |
| `maxTerm` | `maxTerm` | `int` |
| `minSum` | `minSum` | `double` |
| `maxSum` | `maxSum` | `double` |
| `minTerm` | `minTerm` | `int` |

### `oix`

`ru/gazprombank/android/mobilebank/oix.java` - class

| Field | JSON | Type |
|---|---|---|
| `dateFrom` | `dateFrom` | `String` |
| `dateTo` | `dateTo` | `String` |
| `merchantCount` | `merchantCount` | `int` |
| `extIds` | `extIds` | `List<String>` |

### `ojr`

`ru/gazprombank/android/mobilebank/ojr.java` - class

| Field | JSON | Type |
|---|---|---|
| `isFraud` | `isFraud` | `boolean` |
| `status` | `status` | `String` |
| `resolution` | `resolution` | `String` |

### `ojx`

`ru/gazprombank/android/mobilebank/ojx.java` - class

| Field | JSON | Type |
|---|---|---|
| `filter` | `filter` | `oix` |

### `ok90`

`ru/gazprombank/android/mobilebank/ok90.java` - class

| Field | JSON | Type |
|---|---|---|
| `cardServiceRates` | `cardServiceRates` | `yj90` |

### `OKfgGXFnTyxhLV7RlakJ`

`ru/gazprombank/android/mobilebank/OKfgGXFnTyxhLV7RlakJ.java` - class

| Field | JSON | Type |
|---|---|---|
| `infoText` | `infoText` | `String` |
| `devicesId` | `devicesId` | `String` |
| `isOldUsd` | `isOldUsd` | `Boolean` |
| `exchangeRates` | `exchangeRates` | `List<PD1UBGMUtUtTwb>` |
| `commonAccess` | `commonAccess` | `Boolean` |
| `currenciesBuy` | `currenciesBuy` | `List<String>` |
| `currenciesSell` | `currenciesSell` | `List<String>` |
| `departmentCode` | `departmentCode` | `String` |
| `isNewUsd` | `isNewUsd` | `Boolean` |
| `isFunctioning` | `isFunctioning` | `Boolean` |
| `installationLocation` | `installationLocation` | `String` |
| `balance` | `balance` | `List<YPWvHklNOL5ZY>` |
| `worksAlways` | `worksAlways` | `Boolean` |
| `workingHours` | `workingHours` | `String` |
| `banknotes` | `banknotes` | `List<DNPFRnqOPzkee9jrXtFao6>` |
| `isCurrencyExchangeAvailable` | `isCurrencyExchangeAvailable` | `Boolean` |
| `address` | `address` | `m8zGvzEZgOf9KcyrqbyL` |

### `okh0`

`ru/gazprombank/android/mobilebank/okh0.java` - class

| Field | JSON | Type |
|---|---|---|
| `entities` | `entities` | `List<ikh0>` |

### `OkHttpClient`

`okhttp3/OkHttpClient.java` - class

| Field | JSON | Type |
|---|---|---|
| `authenticator` | `authenticator` | `Authenticator` |
| `cache` | `cache` | `Cache` |
| `callTimeoutMillis` | `callTimeoutMillis` | `int` |
| `certificateChainCleaner` | `certificateChainCleaner` | `CertificateChainCleaner` |
| `certificatePinner` | `certificatePinner` | `CertificatePinner` |
| `connectTimeoutMillis` | `connectTimeoutMillis` | `int` |
| `connectionPool` | `connectionPool` | `ConnectionPool` |
| `connectionSpecs` | `connectionSpecs` | `List<ConnectionSpec>` |
| `cookieJar` | `cookieJar` | `CookieJar` |
| `dispatcher` | `dispatcher` | `Dispatcher` |
| `dns` | `dns` | `Dns` |
| `eventListenerFactory` | `eventListenerFactory` | `EventListener.Factory` |
| `followRedirects` | `followRedirects` | `boolean` |
| `followSslRedirects` | `followSslRedirects` | `boolean` |
| `hostnameVerifier` | `hostnameVerifier` | `HostnameVerifier` |
| `interceptors` | `interceptors` | `List<Interceptor>` |
| `minWebSocketMessageToCompress` | `minWebSocketMessageToCompress` | `long` |
| `networkInterceptors` | `networkInterceptors` | `List<Interceptor>` |
| `pingIntervalMillis` | `pingIntervalMillis` | `int` |
| `protocols` | `protocols` | `List<Protocol>` |
| `proxy` | `proxy` | `Proxy` |
| `proxyAuthenticator` | `proxyAuthenticator` | `Authenticator` |
| `proxySelector` | `proxySelector` | `ProxySelector` |
| `readTimeoutMillis` | `readTimeoutMillis` | `int` |
| `retryOnConnectionFailure` | `retryOnConnectionFailure` | `boolean` |
| `routeDatabase` | `routeDatabase` | `RouteDatabase` |
| `socketFactory` | `socketFactory` | `SocketFactory` |
| `sslSocketFactoryOrNull` | `sslSocketFactoryOrNull` | `SSLSocketFactory` |
| `writeTimeoutMillis` | `writeTimeoutMillis` | `int` |
| `x509TrustManager` | `x509TrustManager` | `X509TrustManager` |

### `okm`

`ru/gazprombank/android/mobilebank/okm.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `MortgageAppScenarioStatusCode` |
| `params` | `params` | `List<nkm>` |

### `OkpForceUpdateResponse`

`ru/gazprombank/mobile/bank/feature_force_update/api/model/OkpForceUpdateResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `update` | `update` | `ResponseUpdate` |

### `oku`

`ru/gazprombank/android/mobilebank/oku.java` - class

| Field | JSON | Type |
|---|---|---|
| `uuid` | `uuid` | `String` |
| `partnerBenefit` | `partnerBenefit` | `rgu` |
| `bannerImage` | `bannerImage` | `String` |
| `logoImage` | `logoImage` | `String` |
| `colorDescription` | `colorDescription` | `String` |
| `partnerCode` | `partnerCode` | `String` |
| `segments` | `segments` | `List<String>` |
| `titles` | `titles` | `List<rcf0>` |
| `description` | `description` | `String` |

### `ol`

`ru/gazprombank/android/mobilebank/ol.java` - class

| Field | JSON | Type |
|---|---|---|
| `documents` | `documents` | `List<re>` |

### `OmniSonMessageResponse`

`ru/gazprombank/mobile/bank/featureomnison/data/api/model/response/OmniSonMessageResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `zone` | `zone` | `Zone` |
| `channel` | `channel` | `String` |
| `subject` | `subject` | `String` |
| `clientText` | `client_text` | `String` |
| `priority` | `priority` | `Priority` |

### `omy`

`ru/gazprombank/android/mobilebank/omy.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `items` | `items` | `List<pmy>` |

### `ON85SMlFlOS`

`ru/gazprombank/android/mobilebank/ON85SMlFlOS.java` - class

| Field | JSON | Type |
|---|---|---|
| `appStageCode` | `appStageCode` | `String` |
| `appStageShortStatus` | `appStageShortStatus` | `String` |
| `appStageFullTitle` | `appStageFullTitle` | `String` |
| `appStageDescription` | `appStageDescription` | `String` |
| `appStageShortTitle` | `appStageShortTitle` | `String` |

### `ona0`

`ru/gazprombank/android/mobilebank/ona0.java` - class

| Field | JSON | Type |
|---|---|---|
| `count` | `count` | `Integer` |
| `documentList` | `documentList` | `List<edf0>` |

### `OnboardingBenefitsResponse`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus/data/model/onboarding/OnboardingBenefitsResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `firstUnit` | `firstUnit` | `BenefitResponse` |
| `secondUnit` | `secondUnit` | `BenefitResponse` |
| `thirdUnit` | `thirdUnit` | `BenefitResponse` |
| `fourthUnit` | `fourthUnit` | `BenefitResponse` |

### `OnboardingResponse`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus/data/model/onboarding/OnboardingResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `onboardingPlus` | `onboardingPlus` | `List<OnboardingBenefitsResponse>` |

### `oo2`

`ru/gazprombank/android/mobilebank/oo2.java` - class

| Field | JSON | Type |
|---|---|---|
| `wills` | `wills` | `List<sm2>` |

### `oo50`

`ru/gazprombank/android/mobilebank/oo50.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `docId` | `String` |
| `name` | `docName` | `String` |
| `status` | `docStatus` | `String` |
| `date` | `responseDateTime` | `Long` |

### `ool`

`ru/gazprombank/android/mobilebank/ool.java` - class

| Field | JSON | Type |
|---|---|---|
| `header` | `header` | `String` |
| `description` | `description` | `String` |

### `Operation`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/request/Operation.java` - class

| Field | JSON | Type |
|---|---|---|
| `relationOrderId` | `relationOrderId` | `String` |
| `values` | `values` | `List<IValue>` |

### `OperationDetails`

`ru/gazprombank/mobile/bank/digital_ruble/feature_operation_suspension/data/model/OperationDetails.java` - class

| Field | JSON | Type |
|---|---|---|
| `creationDate` | `dfmMessageTimestamp` | `String` |
| `recipientId` | `recipientId` | `String` |
| `extId` | `productId` | `String` |
| `oneTimeDate` | `setOneTimeDate` | `String` |
| `setName` | `setName` | `String` |
| `amount` | `amount` | `String` |
| `senderBankAccount` | `senderBankAccount` | `String` |
| `senderWalletId` | `senderWalletId` | `String` |
| `recipientPam` | `recipientPam` | `String` |
| `recipientWalletId` | `recipientWalletId` | `String` |
| `transactionId` | `setId` | `String` |
| `dayOfMonth` | `setDayOfMonth` | `String` |
| `purpose` | `purpose` | `String` |
| `recipientDcAccountId` | `recipientDcAccountId` | `String` |
| `endOfMonth` | `setEndOfMonth` | `String` |
| `recipientPhone` | `recipientPhone` | `String` |
| `senderId` | `senderId` | `String` |

### `OperationLog`

`net/zetetic/database/sqlcipher/SQLiteConnection.java` - class

| Field | JSON | Type |
|---|---|---|
| `KIELmLjdw4IC9` | `KIELmLjdw4IC9` | `Operation[]` |
| `WEertYapMPULr22HJleUSwV2hI` | `WEertYapMPULr22HJleUSwV2hI` | `int` |
| `vtAOKw6oZCCLCnpCXjK` | `vtAOKw6oZCCLCnpCXjK` | `int` |

### `OperationsValues`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/OperationsValues.java` - class

| Field | JSON | Type |
|---|---|---|
| `values` | `values` | `List<String>` |

### `OperatorDto`

`ru/gazprombank/mobile/bank/chat/internal/data/model/OperatorDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `Integer` |
| `name` | `name` | `String` |
| `role` | `role` | `String` |
| `photoUrl` | `photoUrl` | `String` |

### `OptionalDto`

`ru/gazprombank/mobile/bank/chat/internal/data/model/OptionalDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `name` | `name` | `String` |
| `type` | `type` | `String` |
| `size` | `size` | `int` |

### `OrderParameterResponse`

`ru/gazprombank/mobile/bank/feature_currency_issue/data/model/OrderParameterResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `cityName` | `cityName` | `String` |
| `offices` | `offices` | `List<OfficeInfoResponse>` |

### `oRg86CCfeUwdbF851DbW8yEul5vYu`

`ru/gazprombank/android/mobilebank/oRg86CCfeUwdbF851DbW8yEul5vYu.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `name` | `name` | `String` |

### `ot9`

`ru/gazprombank/android/mobilebank/ot9.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `action` | `action` | `ReUetWldwsWE` |
| `code` | `code` | `String` |
| `icon` | `icon` | `String` |
| `iconColor` | `iconColor` | `String` |

### `otb0`

`ru/gazprombank/android/mobilebank/otb0.java` - class

| Field | JSON | Type |
|---|---|---|
| `orderId` | `orderId` | `String` |

### `Output`

`ru/gazprombank/mobile/bank/core_network/model/Output.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `name` | `name` | `String` |
| `value` | `value` | `String` |

### `ov90`

`ru/gazprombank/android/mobilebank/ov90.java` - class

| Field | JSON | Type |
|---|---|---|
| `blocks` | `blocks` | `List<String>` |
| `callPoint` | `callPoint` | `String` |
| `sizes` | `sizes` | `List<ru.gazprombank.mobile.bank.feature_storefront.product.data.model.CrUrKONv14urtbMVhC>` |
| `storefrontName` | `storefrontName` | `String` |
| `tabs` | `tabs` | `List<ey90>` |

### `OvcGCDH2hrRCd`

`ru/gazprombank/android/mobilebank/OvcGCDH2hrRCd.java` - class

| Field | JSON | Type |
|---|---|---|
| `suggestions` | `suggestions` | `List<dyc0>` |

### `ove`

`ru/gazprombank/android/mobilebank/ove.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `inactiveTitle` | `inactiveTitle` | `String` |
| `description` | `description` | `String` |

### `ovElCjlOLn21UHNeN`

`ru/gazprombank/android/mobilebank/ovElCjlOLn21UHNeN.java` - class

| Field | JSON | Type |
|---|---|---|
| `version` | `version` | `String` |
| `clientDateTime` | `clientDateTime` | `String` |
| `way` | `way` | `String` |

### `Overdue`

`ru/gazprombank/mobile/bank/feature_products_api/card/data/model/Overdue.java` - class

| Field | JSON | Type |
|---|---|---|
| `totalAmount` | `totalAmount` | `emp` |

### `ow10`

`ru/gazprombank/android/mobilebank/ow10.java` - class

| Field | JSON | Type |
|---|---|---|
| `uuid` | `uuid` | `String` |
| `programDetailBanners` | `programDetailBanners` | `List<vw10>` |
| `colorDescription` | `colorDescription` | `String` |
| `description` | `description` | `String` |
| `colorBackground` | `colorBackground` | `String` |
| `title` | `title` | `String` |
| `programDetailInfo` | `programDetailInfo` | `zw10` |
| `colorTitle` | `colorTitle` | `String` |
| `bannerImage` | `bannerImage` | `String` |

### `ox6`

`ru/gazprombank/android/mobilebank/ox6.java` - class

| Field | JSON | Type |
|---|---|---|
| `departments` | `departments` | `List<CrUrKONv14urtbMVhC>` |

### `oxm`

`ru/gazprombank/android/mobilebank/oxm.java` - class

| Field | JSON | Type |
|---|---|---|
| `requestId` | `requestId` | `String` |
| `status` | `status` | `String` |

### `oxt`

`ru/gazprombank/android/mobilebank/oxt.java` - class

| Field | JSON | Type |
|---|---|---|
| `amount` | `amount` | `Integer` |
| `currency` | `currency` | `ccCp9HU6MJGmottJpWqO93L` |

### `oy6`

`ru/gazprombank/android/mobilebank/oy6.java` - class

| Field | JSON | Type |
|---|---|---|
| `totalAmount` | `totalAmount` | `emp` |
| `generalInformationLabels` | `generalInformationLabels` | `List<List<vdCX558ydeNdlIqg>>` |
| `contractInformationLabel` | `contractInformationLabel` | `String` |
| `currency` | `currency` | `d0ZZZO71asyaGeGHQJ4MNkHoUhe` |
| `platformGroups` | `platformGroups` | `List<CrUrKONv14urtbMVhC>` |
| `platforms` | `platforms` | `List<tgy>` |
| `products` | `products` | `sk10` |

### `oym`

`ru/gazprombank/android/mobilebank/oym.java` - class

| Field | JSON | Type |
|---|---|---|
| `client` | `client` | `bxm` |
| `contractRegistration` | `contractRegistration` | `oxm` |
| `waiting` | `waiting` | `y4n` |
| `regions` | `regions` | `List<t3n>` |
| `declarations` | `declarations` | `List<eym>` |
| `professions` | `professions` | `List<String>` |
| `sportKinds` | `sports` | `List<u4n>` |

### `oz6`

`ru/gazprombank/android/mobilebank/oz6.java` - class

| Field | JSON | Type |
|---|---|---|
| `level` | `level` | `String` |
| `recordPaginate` | `recordPaginate` | `rz6` |
| `records` | `records` | `List<pz6>` |

### `p0`

`ru/bgs/pcm/p0.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `Context` |
| `b` | `b` | `N` |
| `c` | `c` | `NotificationManager` |

### `p07`

`ru/gazprombank/android/mobilebank/p07.java` - class

| Field | JSON | Type |
|---|---|---|
| `forSign` | `forSign` | `CrUrKONv14urtbMVhC` |

### `p0f0`

`ru/gazprombank/android/mobilebank/p0f0.java` - class

| Field | JSON | Type |
|---|---|---|
| `survey` | `survey` | `Hxp7cgpylxLOkTXDOpqpVUo71` |

### `p150`

`ru/gazprombank/android/mobilebank/p150.java` - class

| Field | JSON | Type |
|---|---|---|
| `refinancePaymentTitle` | `refinancePaymentTitle` | `String` |
| `text` | `text` | `String` |
| `subTitle` | `subTitle` | `String` |
| `refinanceTotalCount` | `refinanceTotalCount` | `int` |
| `refinanceCount` | `refinanceCount` | `int` |
| `newPaymentTitle` | `newPaymentTitle` | `String` |
| `refinancePayment` | `refinancePayment` | `double` |
| `refinanceAmount` | `refinanceAmount` | `double` |

### `p1t`

`ru/gazprombank/android/mobilebank/p1t.java` - class

| Field | JSON | Type |
|---|---|---|
| `draftId` | `draftId` | `String` |
| `get` | `get` | `bz6` |
| `update` | `update` | `kuh0` |

### `p2f`

`ru/gazprombank/android/mobilebank/p2f.java` - class

| Field | JSON | Type |
|---|---|---|
| `meta` | `meta` | `MetaChannelInfo` |

### `p2i`

`ru/gazprombank/android/mobilebank/p2i.java` - class

| Field | JSON | Type |
|---|---|---|
| `currentMonth` | `currentMonth` | `zEh2JSadt3laQUTa06bjQTNlmrSc` |
| `previousMonthsLevel` | `previousMonths` | `lwz` |

### `p2x9GoicflA851tmCHl0bi33y2OSH`

`ru/gazprombank/android/mobilebank/p2x9GoicflA851tmCHl0bi33y2OSH.java` - class

| Field | JSON | Type |
|---|---|---|
| `msisdn` | `msisdn` | `String` |
| `sum` | `summ` | `String` |
| `currency` | `currency` | `String` |

### `p320`

`ru/gazprombank/android/mobilebank/p320.java` - class

| Field | JSON | Type |
|---|---|---|
| `extId` | `extId` | `String` |
| `inputFields` | `inputFields` | `CrUrKONv14urtbMVhC` |

### `p4r`

`ru/gazprombank/android/mobilebank/p4r.java` - class

| Field | JSON | Type |
|---|---|---|
| `meta` | `meta` | `MetaChannelInfo` |

### `p5d0`

`ru/gazprombank/android/mobilebank/p5d0.java` - class

| Field | JSON | Type |
|---|---|---|
| `key` | `key` | `String` |
| `question` | `question` | `String` |
| `type` | `type` | `String` |
| `value` | `value` | `List<String>` |

### `p5i0`

`ru/gazprombank/android/mobilebank/p5i0.java` - class

| Field | JSON | Type |
|---|---|---|
| `meta` | `meta` | `kol` |

### `p650`

`ru/gazprombank/android/mobilebank/p650.java` - class

| Field | JSON | Type |
|---|---|---|
| `nspkCryptogram` | `nspkCryptogram` | `String` |
| `instanceId` | `instanceId` | `String` |

### `p710`

`ru/gazprombank/android/mobilebank/p710.java` - class

| Field | JSON | Type |
|---|---|---|
| `paySystem` | `paySystem` | `CrUrKONv14urtbMVhC` |
| `name` | `name` | `String` |
| `clientName` | `clientName` | `String` |
| `code` | `code` | `String` |
| `icon` | `icon` | `String` |

### `p9a0`

`ru/gazprombank/android/mobilebank/p9a0.java` - class

| Field | JSON | Type |
|---|---|---|
| `position` | `position` | `Integer` |
| `links` | `links` | `List<maa0>` |
| `displayValue` | `displayValue` | `String` |
| `value` | `value` | `String` |
| `type` | `type` | `String` |
| `title` | `title` | `String` |
| `bottomSheetInternal` | `bottomSheetInternal` | `j9a0` |
| `rightPart` | `rightPart` | `q9a0` |
| `leftPart` | `leftPart` | `q9a0` |
| `subtitle` | `subtitle` | `String` |
| `additional` | `additional` | `String` |

### `paa0`

`ru/gazprombank/android/mobilebank/paa0.java` - class

| Field | JSON | Type |
|---|---|---|
| `displayValue` | `displayValue` | `String` |
| `value` | `value` | `Double` |

### `pae0`

`ru/gazprombank/android/mobilebank/pae0.java` - class

| Field | JSON | Type |
|---|---|---|
| `textOut` | `textOut` | `String` |
| `textIn` | `textIn` | `String` |
| `color` | `color` | `String` |

### `Parameters`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/Parameters.java` - class

| Field | JSON | Type |
|---|---|---|
| `key` | `key` | `String` |
| `list` | `list` | `List<ParametersListItem>` |
| `maxValue` | `maxValue` | `String` |
| `minValue` | `minValue` | `String` |
| `name` | `name` | `String` |
| `value` | `value` | `String` |

### `ParametersListItem`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/ParametersListItem.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `key` | `key` | `String` |
| `value` | `value` | `String` |

### `ParsedCurrentTicket`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/ParsedCurrentTicket.java` - class

| Field | JSON | Type |
|---|---|---|
| `days` | `days` | `Integer` |
| `endDate` | `endDate` | `String` |
| `key` | `key` | `String` |
| `originalValue` | `originalValue` | `String` |
| `price` | `price` | `String` |
| `typeTicket` | `typeTicket` | `String` |
| `unit` | `unit` | `String` |

### `ParsedTicket`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/ParsedTicket.java` - class

| Field | JSON | Type |
|---|---|---|
| `amount` | `amount` | `String` |
| `cleanValue` | `cleanValue` | `String` |
| `days` | `days` | `Integer` |
| `originalKey` | `originalKey` | `String` |
| `originalValue` | `originalValue` | `String` |
| `typeTicket` | `typeTicket` | `String` |
| `unit` | `unit` | `String` |

### `Part`

`retrofit2/http/Part.java` - interface

| Field | JSON | Type |
|---|---|---|

### `ParticipantId`

`ru/gazprombank/mobile/bank/digital_ruble/feature_accept_docs/data/ParticipantId.java` - class

| Field | JSON | Type |
|---|---|---|
| `value` | `value` | `String` |

### `ParticipantWalletId`

`ru/gazprombank/mobile/bank/digital_ruble/feature_accept_docs/data/ParticipantWalletId.java` - class

| Field | JSON | Type |
|---|---|---|
| `value` | `value` | `String` |

### `Partner`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus/data/model/dynamic_content/DynamicContentResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `tariffCode` | `tariffCode` | `String` |
| `tariffStatus` | `tariffStatus` | `TariffStatus` |
| `partnersShowcaseButton` | `partnersShowcaseButton` | `Action` |

### `PartnersBlock`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus/data/model/dynamic_content/DynamicContentResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `BlockType` |
| `items` | `items` | `List<Partner>` |

### `PayerBanks`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/PayerBanks.java` - class

| Field | JSON | Type |
|---|---|---|
| `entries` | `dictionaryEntries` | `List<BankModel>` |

### `PayerPhoneContacts`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/PayerPhoneContacts.java` - class

| Field | JSON | Type |
|---|---|---|
| `entries` | `dictionaryEntries` | `List<ValueAndLabel>` |

### `PayerTransferHistory`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/PayerTransferHistory.java` - class

| Field | JSON | Type |
|---|---|---|
| `entries` | `dictionaryEntries` | `List<PayerTransferHistoryItem>` |

### `PayerTransferHistoryItem`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/PayerTransferHistoryItem.java` - class

| Field | JSON | Type |
|---|---|---|
| `amount` | `amount` | `String` |
| `amountCurrency` | `amountCurrency` | `String` |
| `message` | `purpose` | `String` |
| `operationDate` | `operationDate` | `String` |
| `recipientBankId` | `recipientBankId` | `String` |
| `recipientBankName` | `recipientBankName` | `String` |
| `recipientName` | `recipientPam` | `String` |
| `recipientPhone` | `recipientPhone` | `String` |

### `PaymentsMethodData`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/PaymentsMethodData.java` - class

| Field | JSON | Type |
|---|---|---|
| `icon` | `icon` | `String` |
| `isSbpConsent` | `isSbpConsent` | `boolean` |
| `isTurbo` | `isTurbo` | `boolean` |
| `maxAmount` | `maxNumber` | `String` |
| `minAmount` | `minNumber` | `String` |
| `paymentMethodName` | `paymentMethodName` | `String` |
| `qrType` | `qrType` | `String` |
| `scenarioDescription` | `scenarioDescription` | `String` |
| `scenarioId` | `scenarioId` | `String` |
| `scenarioName` | `scenarioName` | `String` |

### `PaymentSystem`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/PaymentSystem.java` - class

| Field | JSON | Type |
|---|---|---|
| `binRanges` | `binRanges` | `List<BinRange>` |
| `code` | `code` | `String` |
| `icon` | `icon` | `String` |
| `name` | `name` | `String` |

### `PaymentType`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus_base/data/model/TariffResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `POINTS` | `POINTS` | `enum` |
| `RUR` | `RUR` | `enum` |

### `paz`

`ru/gazprombank/android/mobilebank/paz.java` - class

| Field | JSON | Type |
|---|---|---|
| `settings` | `settings` | `lw90` |
| `subscriptionPrograms` | `subscriptionPrograms` | `List<mtc0>` |
| `premiumManager` | `premiumManager` | `roz` |

### `pB8mfzC58tVNrPB5h1y69DS`

`ru/gazprombank/android/mobilebank/pB8mfzC58tVNrPB5h1y69DS.java` - class

| Field | JSON | Type |
|---|---|---|
| `displayName` | `displayName` | `String` |
| `points` | `points` | `List<i8rRwkc5qj>` |

### `pbe0`

`ru/gazprombank/android/mobilebank/pbe0.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `String` |
| `linkTo` | `linkTo` | `String` |
| `indexEnd` | `indexEnd` | `Integer` |
| `indexStart` | `indexStart` | `Integer` |
| `text` | `text` | `String` |
| `linkText` | `linkText` | `String` |
| `modalId` | `modalId` | `String` |

### `pbx`

`ru/gazprombank/android/mobilebank/pbx.java` - class

| Field | JSON | Type |
|---|---|---|
| `dateFrom` | `dateFrom` | `String` |
| `dateTo` | `dateTo` | `String` |
| `extIds` | `extIds` | `List<String>` |
| `merchantName` | `merchantName` | `String` |

### `PcrAccount`

`ru/gazprombank/mobile/digital_ruble/core/data/model/PcrAccount.java` - class

| Field | JSON | Type |
|---|---|---|
| `participantId` | `participantId` | `String` |
| `participantWalletId` | `participantWalletId` | `String` |
| `pcrAccountNumber` | `pcrAccountNumber` | `String` |
| `pcrContractDate` | `pcrContractDate` | `String` |
| `pcrContractNumber` | `pcrContractNumber` | `String` |
| `pcrWalletStatus` | `pcrWalletStatus` | `String` |

### `PD1UBGMUtUtTwb`

`ru/gazprombank/android/mobilebank/PD1UBGMUtUtTwb.java` - class

| Field | JSON | Type |
|---|---|---|
| `baseCurrency` | `baseCurrency` | `String` |
| `quoteCurrency` | `quoteCurrency` | `String` |
| `sellRate` | `sellRate` | `String` |

### `PdfViewer`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/PdfViewer.java` - class

| Field | JSON | Type |
|---|---|---|
| `specific` | `specific` | `Specific` |

### `PDO8CK8ff7x`

`ru/gazprombank/android/mobilebank/PDO8CK8ff7x.java` - class

| Field | JSON | Type |
|---|---|---|
| `primaryButtonText` | `primaryButtonText` | `String` |
| `secondaryButtonText` | `secondaryButtonText` | `String` |

### `pdr`

`ru/gazprombank/android/mobilebank/pdr.java` - class

| Field | JSON | Type |
|---|---|---|
| `value` | `value` | `String` |

### `pe`

`ru/gazprombank/android/mobilebank/pe.java` - class

| Field | JSON | Type |
|---|---|---|
| `productEntries` | `productEntries` | `List<cy00>` |

### `Period`

`ru/gazprombank/mobile/bank/digital_ruble/feature_autotransaction/data/model/FinishedAutoTranListRequestData.java` - class

| Field | JSON | Type |
|---|---|---|
| `endDateTime` | `endDateTime` | `String` |
| `startDateTime` | `startDateTime` | `String` |

### `PeriodTypeData`

`ru/gazprombank/mobile/bank/featurecurrency/data/model/metal/PeriodTypeData.java` - class

| Field | JSON | Type |
|---|---|---|
| `YEAR` | `YEAR` | `enum` |
| `HALF_YEAR` | `HALF_YEAR` | `enum` |
| `FULL_TIME` | `FULL_TIME` | `enum` |

### `pf5`

`ru/gazprombank/android/mobilebank/pf5.java` - class

| Field | JSON | Type |
|---|---|---|
| `portfolioIncome` | `portfolioIncome` | `float` |
| `initialCapitalProducts` | `initialCapitalProducts` | `List<tf5>` |
| `initialReplenishmentProducts` | `initialReplenishmentProducts` | `List<tf5>` |

### `pf9`

`ru/gazprombank/android/mobilebank/pf9.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `agreementItems` | `items` | `List<nf9>` |
| `errorMessage` | `errorMessage` | `String` |
| `secondaryButtonVisible` | `secondaryButtonVisible` | `Boolean` |
| `secondaryButtonName` | `secondaryButtonName` | `String` |
| `description` | `description` | `String` |
| `mainCheckboxName` | `mainCheckboxName` | `String` |
| `primaryButtonName` | `primaryButtonName` | `String` |

### `pg40`

`ru/gazprombank/android/mobilebank/pg40.java` - class

| Field | JSON | Type |
|---|---|---|
| `tipId` | `tipId` | `String` |
| `text` | `text` | `String` |
| `header` | `header` | `String` |

### `pg5`

`ru/gazprombank/android/mobilebank/pg5.java` - class

| Field | JSON | Type |
|---|---|---|
| `data` | `data` | `kg5` |

### `pgr`

`ru/gazprombank/android/mobilebank/pgr.java` - class

| Field | JSON | Type |
|---|---|---|
| `scenarioId` | `scenarioId` | `String` |
| `relationOrderId` | `relationOrderId` | `String` |
| `values` | `values` | `List<qgr>` |

### `ph5`

`ru/gazprombank/android/mobilebank/ph5.java` - class

| Field | JSON | Type |
|---|---|---|
| `filter` | `filter` | `v7c0` |

### `ph70`

`ru/gazprombank/android/mobilebank/ph70.java` - class

| Field | JSON | Type |
|---|---|---|
| `monthlyPayment` | `monthlyPayment` | `fim` |
| `header` | `header` | `String` |
| `optionsAgreement` | `optionsAgreement` | `tfs` |
| `buttons` | `buttons` | `XgQCMwonUYGPA` |
| `bundlesResponse` | `bundles` | `x1xLqu7ypZEqejT02Fo0xfdiJ` |
| `pledge` | `pledge` | `omy` |
| `promo` | `promo` | `gepCRnLY8A3` |
| `creditPurpose` | `creditPurpose` | `M5wDZRfovHIqsI2A7ysXqh5Mxt2CD` |
| `sumTerm` | `sumTerm` | `v1d0` |

### `phe`

`ru/gazprombank/android/mobilebank/phe.java` - class

| Field | JSON | Type |
|---|---|---|
| `color` | `color` | `String` |
| `descriptionList` | `descriptionList` | `List<swAkV4Yrb9zTbxi>` |
| `title` | `title` | `String` |

### `pHeiHYwijCZa3yVr9utlZa5kZSzyF`

`ru/gazprombank/android/mobilebank/pHeiHYwijCZa3yVr9utlZa5kZSzyF.java` - class

| Field | JSON | Type |
|---|---|---|
| `additionalDescription` | `additionalDescription` | `String` |
| `insuranceActions` | `insuranceActions` | `List<RiKo0quyB5cowxWhm681yrDuVhv>` |

### `pHghJhE3yblFRxf5`

`ru/gazprombank/android/mobilebank/pHghJhE3yblFRxf5.java` - class

| Field | JSON | Type |
|---|---|---|
| `tooltip` | `tooltip` | `String` |
| `period` | `period` | `int` |
| `type` | `type` | `String` |

### `phh0`

`ru/gazprombank/android/mobilebank/phh0.java` - class

| Field | JSON | Type |
|---|---|---|
| `products` | `products` | `List<ghh0>` |

### `Phone`

`ru/gazprombank/mobile/digital_ruble/core/data/model/Phone.java` - class

| Field | JSON | Type |
|---|---|---|
| `phone` | `phone` | `String` |
| `type` | `type` | `String` |

### `PhWZR91b5kYb2UKYf6nh8Z`

`ru/gazprombank/android/mobilebank/PhWZR91b5kYb2UKYf6nh8Z.java` - class

| Field | JSON | Type |
|---|---|---|
| `items` | `items` | `List<ScMQ6I564RIpc9tiIcJ>` |

### `PHz1X5yVAiCd`

`ru/gazprombank/android/mobilebank/PHz1X5yVAiCd.java` - class

| Field | JSON | Type |
|---|---|---|
| `amount` | `amount` | `String` |
| `currency` | `currency` | `String` |

### `Pin`

`okhttp3/CertificatePinner.java` - class

| Field | JSON | Type |
|---|---|---|
| `hash` | `hash` | `ByteString` |
| `hashAlgorithm` | `hashAlgorithm` | `String` |
| `pattern` | `pattern` | `String` |

### `piq`

`ru/gazprombank/android/mobilebank/piq.java` - class

| Field | JSON | Type |
|---|---|---|
| `url` | `url` | `String` |
| `scenarioId` | `scenarioId` | `String` |

### `pjx`

`ru/gazprombank/android/mobilebank/pjx.java` - class

| Field | JSON | Type |
|---|---|---|
| `merchants` | `merchants` | `List<wix>` |

### `pk90`

`ru/gazprombank/android/mobilebank/pk90.java` - class

| Field | JSON | Type |
|---|---|---|
| `cardServiceRates` | `cardServiceRates` | `zj90` |

### `pkh0`

`ru/gazprombank/android/mobilebank/pkh0.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `button` | `button` | `Action` |
| `action` | `action` | `Action` |
| `detailsColor` | `detailsColor` | `String` |
| `image` | `image` | `String` |
| `name` | `name` | `String` |
| `details` | `details` | `String` |

### `plnZa9PxF9uR7sn`

`ru/gazprombank/android/mobilebank/plnZa9PxF9uR7sn.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `description` | `description` | `String` |
| `items` | `items` | `List<Z0iUUmN4dZ94N>` |

### `pls`

`ru/gazprombank/android/mobilebank/pls.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `description` | `description` | `String` |
| `name` | `name` | `String` |
| `clientName` | `clientName` | `String` |
| `clientCode` | `clientCode` | `String` |

### `pmy`

`ru/gazprombank/android/mobilebank/pmy.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `String` |
| `rightTag` | `rightTag` | `String` |
| `leftTag` | `leftTag` | `String` |
| `description` | `description` | `String` |
| `icon` | `icon` | `String` |
| `title` | `title` | `String` |
| `subtitle` | `subtitle` | `String` |

### `po7jFFlkvdW8O4`

`ru/gazprombank/android/mobilebank/po7jFFlkvdW8O4.java` - class

| Field | JSON | Type |
|---|---|---|
| `creditLimit` | `creditLimit` | `String` |
| `creditType` | `creditType` | `String` |
| `openDate` | `openDate` | `String` |
| `creditBureauSources` | `creditBureauSources` | `List<Q83YAbsmtotUrnBUU69xs>` |

### `POBVb1ZYCiDQgqhaEAPwYg6HK`

`ru/gazprombank/android/mobilebank/POBVb1ZYCiDQgqhaEAPwYg6HK.java` - class

| Field | JSON | Type |
|---|---|---|
| `cardReissue` | `cardReissue` | `Q2imRlVrFHmtkioAhQ` |

### `poEpDgzze8`

`ru/gazprombank/android/mobilebank/poEpDgzze8.java` - class

| Field | JSON | Type |
|---|---|---|
| `baseCurrencies` | `baseCurrencies` | `List<String>` |

### `PolicyAdvice`

`ru/gazprombank/mobile/bank/core_network/model/baseresponse/PolicyAdvice.java` - class

| Field | JSON | Type |
|---|---|---|
| `realm` | `realm` | `String` |
| `service` | `service` | `String` |
| `url` | `url` | `String` |

### `PopupData`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/PopupData.java` - class

| Field | JSON | Type |
|---|---|---|
| `specific` | `specific` | `PopupDataSpecific` |

### `PopupDataBodyElementModel`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/PopupDataBodyElementModel.java` - class

| Field | JSON | Type |
|---|---|---|
| `component` | `component` | `String` |
| `groups` | `groups` | `List<ScreenLoadGroupModel>` |
| `id` | `id` | `String` |

### `PopupDataFooterElementModel`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/PopupDataFooterElementModel.java` - class

| Field | JSON | Type |
|---|---|---|
| `strict` | `strict` | `boolean` |
| `values` | `dictionaryEntries` | `List<DictionaryEntryWithType>` |

### `PopupDataSpecific`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/PopupDataSpecific.java` - class

| Field | JSON | Type |
|---|---|---|
| `body` | `body` | `PopupDataBodyElementModel` |
| `footer` | `footer` | `PopupDataFooterElementModel` |
| `header` | `header` | `String` |

### `ppp`

`ru/gazprombank/android/mobilebank/ppp.java` - class

| Field | JSON | Type |
|---|---|---|
| `scenarioId` | `id` | `String` |
| `clientContext` | `clientContext` | `ClientContext` |
| `operation` | `operation` | `Operation` |

### `PQ8gVEPxzsQccqp`

`ru/gazprombank/android/mobilebank/PQ8gVEPxzsQccqp.java` - class

| Field | JSON | Type |
|---|---|---|
| `matchingRuleId` | `matchingRuleId` | `long` |
| `messageType` | `messageType` | `String` |

### `pQIvx1Ifzq6`

`ru/gazprombank/android/mobilebank/vz70.java` - class

| Field | JSON | Type |
|---|---|---|
| `name` | `name` | `String` |
| `operations` | `operations` | `List<sJZAY15P3ZpovH6yaM>` |
| `records` | `records` | `List<giokf9pMDoMP61F5iAFcyUoihjCf>` |
| `pagination` | `pagination` | `dn3Mz87n8Q1m9TgIWgDZ` |
| `pages` | `pages` | `List<Zrfra1t6iUDdZ6tWkaNI>` |
| `entityId` | `entityId` | `String` |
| `entityType` | `entityType` | `EntityType` |
| `featureToggles` | `featureToggles` | `List<CrUrKONv14urtbMVhC>` |

### `pql`

`ru/gazprombank/android/mobilebank/pql.java` - class

| Field | JSON | Type |
|---|---|---|
| `baseCurrency` | `baseCurrency` | `String` |
| `period` | `period` | `PeriodTypeData` |

### `pr`

`ru/gazprombank/android/mobilebank/pr.java` - class

| Field | JSON | Type |
|---|---|---|
| `clientContext` | `clientContext` | `nFxbpcETG5Hmwe` |
| `accessKey` | `accessKey` | `String` |

### `pr00`

`ru/gazprombank/android/mobilebank/pr00.java` - class

| Field | JSON | Type |
|---|---|---|
| `uuid` | `uuid` | `String` |
| `productBanners` | `productBanners` | `List<di00>` |
| `colorTitle` | `colorTitle` | `String` |
| `title` | `title` | `String` |
| `visible` | `visible` | `Boolean` |
| `tab` | `tab` | `String` |
| `tabStatus` | `tabStatus` | `String` |
| `position` | `position` | `Integer` |

### `PreparedStatement`

`net/zetetic/database/sqlcipher/SQLiteConnection.java` - class

| Field | JSON | Type |
|---|---|---|
| `KIELmLjdw4IC9` | `KIELmLjdw4IC9` | `PreparedStatement` |
| `MBpqWUR4XW219NL` | `MBpqWUR4XW219NL` | `boolean` |
| `P28Ui5MTHrXDunsxSNDaQxLK24` | `P28Ui5MTHrXDunsxSNDaQxLK24` | `boolean` |
| `Q7v3h2ThOB67pGmE` | `Q7v3h2ThOB67pGmE` | `boolean` |
| `SrMsnOxHca8p4` | `SrMsnOxHca8p4` | `int` |
| `WEertYapMPULr22HJleUSwV2hI` | `WEertYapMPULr22HJleUSwV2hI` | `String` |
| `vtAOKw6oZCCLCnpCXjK` | `vtAOKw6oZCCLCnpCXjK` | `long` |
| `y1MILgyczU8Mgnj8Qa62hCIyx` | `y1MILgyczU8Mgnj8Qa62hCIyx` | `int` |

### `PreparedStatementCache`

`net/zetetic/database/sqlcipher/SQLiteConnection.java` - class

| Field | JSON | Type |
|---|---|---|

### `PrintReceipt`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/PrintReceipt.java` - class

| Field | JSON | Type |
|---|---|---|
| `visible` | `visible` | `boolean` |

### `PrintRequestData`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/request/PrintRequestData.java` - class

| Field | JSON | Type |
|---|---|---|
| `clientContext` | `clientContext` | `ClientContext` |
| `command` | `command` | `Command` |
| `orderId` | `orderId` | `String` |
| `screenId` | `screenId` | `String` |
| `screenStage` | `screenStage` | `String` |
| `values` | `values` | `List<Value>` |

### `Priority`

`ru/gazprombank/mobile/bank/featureomnison/data/api/model/response/OmniSonMessageResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `CRITICAL` | `CRITICAL` | `enum` |
| `HIGH` | `HIGH` | `enum` |
| `NORMAL` | `NORMAL` | `enum` |
| `LOW` | `LOW` | `enum` |

### `PrivilegeAccrualsResponse`

`ru/gazprombank/mobile/bank/feature_private_service_package/data/model/PrivilegeAccrualsResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `cards` | `cards` | `List<Card>` |
| `currencies` | `currencies` | `List<Hxp7cgpylxLOkTXDOpqpVUo71>` |
| `accruals` | `accruals` | `List<CrUrKONv14urtbMVhC>` |

### `PrivilegesBannersResponse`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus/data/model/banners/PrivilegesBannersResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `banners` | `banners` | `List<BannerResponse>` |

### `PrivilegesInfoResponse`

`ru/gazprombank/mobile/bank/feature_private_service_package/data/model/PrivilegesInfoResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `status` | `status` | `boolean` |
| `privilegesCount` | `privilegesCount` | `String` |
| `expDate` | `expDate` | `String` |
| `warning` | `warning` | `String` |
| `statusDetailed` | `statusDetailed` | `StatusDetailed` |
| `product` | `product` | `String` |
| `cards` | `cards` | `List<ib00>` |

### `ProductBannerModel`

`ru/gazprombank/mobile/bank/feature_storefront/product/data/model/ProductBannerModel.java` - class

| Field | JSON | Type |
|---|---|---|
| `bannerImage` | `bannerImage` | `String` |
| `targetParameters` | `targetParameters` | `List<i6e0>` |
| `target` | `target` | `String` |
| `imagePosition` | `imagePosition` | `ImagePositionType` |
| `description` | `description` | `String` |
| `bannerType` | `bannerType` | `BannerType` |
| `title` | `title` | `String` |
| `colorDescription` | `colorDescription` | `String` |
| `colorTitle` | `colorTitle` | `String` |
| `callType` | `callType` | `CallType` |
| `color` | `color` | `String` |

### `ProductData`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/ProductData.java` - class

| Field | JSON | Type |
|---|---|---|
| `bankaIcon` | `dsBankaIcon` | `String` |
| `branchCode` | `branchCode` | `String` |
| `briefCode` | `briefCode` | `String` |
| `icon` | `icon` | `String` |
| `isMain` | `isMain` | `Boolean` |
| `isOverdraft` | `isOverdraft` | `Boolean` |
| `label` | `label` | `String` |
| `labelName` | `originalName` | `String` |
| `maskNum` | `maskNum` | `String` |
| `productInfo` | `productInfo` | `ProductInfo` |
| `typeCode` | `typeCode` | `String` |
| `value` | `value` | `String` |

### `ProductInfo`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/ProductInfo.java` - class

| Field | JSON | Type |
|---|---|---|
| `balance` | `balance` | `IdAndValue` |
| `currency` | `currency` | `IdAndValue` |

### `ProductsBlock`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus/data/model/dynamic_content/DynamicContentResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `items` | `items` | `List<Item>` |

### `Profit`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus/data/model/client_profit/ClientProfitResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `Type` |
| `title` | `title` | `String` |
| `currency` | `currency` | `String` |
| `amount` | `amount` | `Integer` |
| `profitResult` | `profitResult` | `String` |
| `code` | `code` | `String` |
| `bottomSheet` | `bottomSheet` | `CrUrKONv14urtbMVhC` |
| `text` | `text` | `String` |
| `image` | `image` | `String` |
| `textCrossed` | `textCrossed` | `String` |
| `rank` | `rank` | `int` |
| `status` | `status` | `Status` |

### `ProlongationApplicationStatusCode`

`ru/gazprombank/mobile/bank/feature_mortgage_insurance/data/model/ProlongationApplicationStatusCode.java` - class

| Field | JSON | Type |
|---|---|---|
| `PAYMENT_PROCESSING` | `paymentProcessing` | `enum` |
| `INSURANCE_PAID` | `paymentInsurance` | `enum` |
| `INSURANCE_PERIOD_ENDED` | `insurancePeriodEnd` | `enum` |
| `PROLONGATION_INSURANCE` | `prolongationInsurance` | `enum` |
| `SEND_DOCUMENTS` | `sendDocuments` | `enum` |

### `PromoBlockResponse`

`ru/gazprombank/mobile/bank/insuranceserviceproductsapi/data/PromoBlockResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `cells` | `cells` | `List<PromoCellResponse>` |
| `title` | `title` | `String` |
| `ordinal` | `ordinal` | `Integer` |
| `imageUrl` | `imageUrl` | `String` |
| `id` | `id` | `String` |
| `button` | `button` | `PromoButtonResponse` |
| `collapsed` | `collapsed` | `Boolean` |
| `description` | `description` | `String` |

### `PromoButtonResponse`

`ru/gazprombank/mobile/bank/insuranceserviceproductsapi/data/PromoButtonResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `title` | `title` | `String` |
| `scenarioId` | `scenarioId` | `String` |
| `url` | `url` | `String` |
| `linkType` | `linkType` | `String` |

### `PromoCellResponse`

`ru/gazprombank/mobile/bank/insuranceserviceproductsapi/data/PromoCellResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `title` | `title` | `String` |
| `icon` | `icon` | `String` |
| `imageUrl` | `imageUrl` | `String` |
| `collapsed` | `collapsed` | `Boolean` |
| `description` | `description` | `String` |
| `files` | `files` | `List<PromoFileResponse>` |

### `PromoDataResponse`

`ru/gazprombank/mobile/bank/insuranceserviceproductsapi/data/PromoDataResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `data` | `data` | `Map<String, CommonPromoBlockResponse>` |
| `status` | `status` | `String` |

### `PromoFileResponse`

`ru/gazprombank/mobile/bank/insuranceserviceproductsapi/data/PromoFileResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `type` | `type` | `String` |
| `url` | `url` | `String` |

### `PromotionStatusResponse`

`ru/gazprombank/mobile/bank/featurecurrency/data/model/PromotionStatusResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `ACTIVE` | `USER_PROMOTION_STATUS_ACTIVE` | `enum` |
| `INACTIVE` | `USER_PROMOTION_STATUS_INACTIVE` | `enum` |

### `PromptColor`

`ru/gazprombank/mobile/bank/feature_mortgage_common/models/PromptColor.java` - class

| Field | JSON | Type |
|---|---|---|
| `GREEN` | `GREEN` | `enum` |
| `RED` | `RED` | `enum` |
| `BLUE` | `BLUE` | `enum` |

### `Properties`

`ru/gazprombank/mobile/bank/core_network/model/Properties.java` - class

| Field | JSON | Type |
|---|---|---|
| `isSpecial` | `isSpecial` | `Boolean` |

### `Protocol`

`okhttp3/Protocol.java` - enum

| Field | JSON | Type |
|---|---|---|

### `Provider`

`ru/gazprombank/mobile/bank/feature_payment_uin_api/domain/model/Provider.java` - class

| Field | JSON | Type |
|---|---|---|
| `accountNum` | `accountNum` | `String` |
| `bank` | `bank` | `Bank` |
| `inn` | `inn` | `String` |
| `kpp` | `kpp` | `String` |
| `name` | `name` | `String` |

### `Proxy`

`ru/vk/store/provider/analytics/AnalyticsProvider.java` - class

| Field | JSON | Type |
|---|---|---|
| `mRemote` | `mRemote` | `IBinder` |

### `psc0`

`ru/gazprombank/android/mobilebank/psc0.java` - class

| Field | JSON | Type |
|---|---|---|
| `uuid` | `uuid` | `String` |
| `colorDescription` | `colorDescription` | `String` |
| `title` | `title` | `String` |
| `colorTitle` | `colorTitle` | `String` |
| `description` | `description` | `String` |

### `psL88nWJVTukBPjnhbfg8QO`

`ru/gazprombank/android/mobilebank/psL88nWJVTukBPjnhbfg8QO.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `int` |
| `header` | `header` | `String` |
| `text` | `text` | `String` |

### `pt00`

`ru/gazprombank/android/mobilebank/pt00.java` - class

| Field | JSON | Type |
|---|---|---|
| `productReferralId` | `productReferralId` | `String` |

### `ptb0`

`ru/gazprombank/android/mobilebank/ptb0.java` - class

| Field | JSON | Type |
|---|---|---|
| `orderId` | `orderId` | `String` |

### `ptg`

`ru/gazprombank/android/mobilebank/ptg.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `name` | `name` | `String` |
| `clientCode` | `clientCode` | `String` |
| `clientName` | `clientName` | `String` |

### `pth0`

`ru/gazprombank/android/mobilebank/pth0.java` - class

| Field | JSON | Type |
|---|---|---|
| `filter` | `filter` | `Hxp7cgpylxLOkTXDOpqpVUo71` |
| `showAttributesOnly` | `showAttributesOnly` | `boolean` |

### `ptm`

`ru/gazprombank/android/mobilebank/ptm.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `description` | `description` | `String` |
| `block` | `block` | `stm` |
| `button` | `button` | `String` |

### `PushObserver`

`okhttp3/internal/http2/PushObserver.java` - interface

| Field | JSON | Type |
|---|---|---|

### `PushProvider`

`ru/bgs/pcm/cloud/PushProvider.java` - interface

| Field | JSON | Type |
|---|---|---|

### `pv70`

`ru/gazprombank/android/mobilebank/pv70.java` - class

| Field | JSON | Type |
|---|---|---|
| `category` | `category` | `List<Integer>` |
| `dateFrom` | `dateFrom` | `Long` |
| `dateTo` | `dateTo` | `Long` |
| `phrase` | `phrase` | `String` |

### `pvt`

`ru/gazprombank/android/mobilebank/pvt.java` - class

| Field | JSON | Type |
|---|---|---|
| `number` | `number` | `int` |
| `size` | `size` | `int` |

### `pw6`

`ru/gazprombank/android/mobilebank/pw6.java` - class

| Field | JSON | Type |
|---|---|---|
| `filter` | `filter` | `CrUrKONv14urtbMVhC` |

### `pw60`

`ru/gazprombank/android/mobilebank/pw60.java` - class

| Field | JSON | Type |
|---|---|---|
| `question` | `question` | `String` |
| `answer` | `answer` | `String` |

### `pxm`

`ru/gazprombank/android/mobilebank/pxm.java` - class

| Field | JSON | Type |
|---|---|---|
| `extId` | `extId` | `String` |
| `title` | `title` | `v4n` |
| `realEstate` | `estate` | `q3n` |
| `health` | `insured` | `pzm` |
| `kinds` | `kinds` | `List<String>` |
| `regionCode` | `regionCode` | `String` |
| `insurant` | `insurant` | `l0n` |

### `pXRxEixfKhqu08XBtcSjG7uWW`

`ru/gazprombank/android/mobilebank/pXRxEixfKhqu08XBtcSjG7uWW.java` - class

| Field | JSON | Type |
|---|---|---|
| `brands` | `brands` | `List<SIWP6DPbL0A>` |

### `py6`

`ru/gazprombank/android/mobilebank/py6.java` - class

| Field | JSON | Type |
|---|---|---|
| `productId` | `productId` | `String` |

### `pz6`

`ru/gazprombank/android/mobilebank/pz6.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `typeCode` | `typeCode` | `String` |
| `kindName` | `kindName` | `String` |
| `kindCode` | `kindCode` | `String` |
| `providerName` | `providerName` | `String` |
| `categoryCode` | `categoryCode` | `String` |
| `arbitrary` | `arbitrary` | `qz6` |
| `typeName` | `typeName` | `String` |
| `icon` | `icon` | `String` |
| `name` | `name` | `String` |
| `categoryName` | `categoryName` | `String` |
| `providerInn` | `providerInn` | `String` |

### `pzm`

`ru/gazprombank/android/mobilebank/pzm.java` - class

| Field | JSON | Type |
|---|---|---|
| `profession` | `profession` | `String` |
| `job` | `job` | `String` |
| `sport` | `sport` | `List<String>` |

### `pzTiVGYPbInaywJpAaof`

`ru/gazprombank/android/mobilebank/pzTiVGYPbInaywJpAaof.java` - class

| Field | JSON | Type |
|---|---|---|
| `dynamicsCalcTime` | `dynamicsCalcTime` | `String` |
| `ratingLevel` | `ratingLevel` | `Integer` |
| `dynamics` | `dynamics` | `Integer` |

### `q07`

`ru/gazprombank/android/mobilebank/q07.java` - class

| Field | JSON | Type |
|---|---|---|
| `period` | `period` | `CrUrKONv14urtbMVhC` |

### `Q0BLPEp4bqMm7JDnfZMGNHce`

`ru/gazprombank/android/mobilebank/Q0BLPEp4bqMm7JDnfZMGNHce.java` - class

| Field | JSON | Type |
|---|---|---|
| `name` | `name` | `String` |
| `description` | `description` | `String` |
| `value` | `value` | `String` |

### `q1d0`

`ru/gazprombank/android/mobilebank/q1d0.java` - class

| Field | JSON | Type |
|---|---|---|
| `step` | `step` | `int` |
| `initValue` | `initValue` | `int` |

### `q1t`

`ru/gazprombank/android/mobilebank/q1t.java` - class

| Field | JSON | Type |
|---|---|---|
| `draftId` | `draftId` | `String` |
| `steps` | `steps` | `x3c0` |

### `Q234rLcOO8RlMlDz6nvYw1V`

`ru/gazprombank/android/mobilebank/Q234rLcOO8RlMlDz6nvYw1V.java` - class

| Field | JSON | Type |
|---|---|---|
| `screen` | `screen` | `String` |
| `image` | `image` | `String` |
| `type` | `type` | `String` |
| `title` | `title` | `String` |
| `comment` | `comment` | `String` |

### `q2f`

`ru/gazprombank/android/mobilebank/q2f.java` - class

| Field | JSON | Type |
|---|---|---|
| `signCodeRequest` | `signCodeRequest` | `String` |

### `Q2imRlVrFHmtkioAhQ`

`ru/gazprombank/android/mobilebank/Q2imRlVrFHmtkioAhQ.java` - class

| Field | JSON | Type |
|---|---|---|
| `card` | `card` | `fWhXmRNqXqb` |
| `cardAlternatives` | `cardAlternatives` | `List<NF6LI2vgjic8MXabPIsIxJHhjAhj>` |

### `q3n`

`ru/gazprombank/android/mobilebank/q3n.java` - class

| Field | JSON | Type |
|---|---|---|
| `address` | `address` | `String` |

### `q4r`

`ru/gazprombank/android/mobilebank/q4r.java` - class

| Field | JSON | Type |
|---|---|---|
| `hasExternalConsents` | `hasExternalConsents` | `boolean` |

### `q5n`

`ru/gazprombank/android/mobilebank/q5n.java` - class

| Field | JSON | Type |
|---|---|---|
| `specification` | `specification` | `m5n` |
| `conditions` | `conditions` | `List<k5n>` |

### `q600`

`ru/gazprombank/android/mobilebank/q600.java` - class

| Field | JSON | Type |
|---|---|---|
| `privilegeCode` | `privilege` | `String` |

### `q6Bqw6Hu0fo6J24DY071m8LQ8jAfI`

`ru/gazprombank/android/mobilebank/q6Bqw6Hu0fo6J24DY071m8LQ8jAfI.java` - class

| Field | JSON | Type |
|---|---|---|
| `bank` | `bank` | `XbgA7URGqRp94O` |
| `exchangeRates` | `exchangeRates` | `List<B0BtZZAeLdROr9rK6mjr8WfAFv2p0<ZLKpfc3AsuJHs3ZHHMpsnSOGFiOY>>` |

### `Q6HguFLYzvfxyHIuLi`

`ru/gazprombank/android/mobilebank/Q6HguFLYzvfxyHIuLi.java` - class

| Field | JSON | Type |
|---|---|---|
| `number` | `number` | `int` |
| `title` | `title` | `String` |
| `description` | `description` | `String` |

### `Q83YAbsmtotUrnBUU69xs`

`ru/gazprombank/android/mobilebank/Q83YAbsmtotUrnBUU69xs.java` - class

| Field | JSON | Type |
|---|---|---|
| `creditBureauName` | `creditBureauName` | `String` |

### `q850`

`ru/gazprombank/android/mobilebank/q850.java` - class

| Field | JSON | Type |
|---|---|---|
| `isPossibilityReissue` | `isPossibilityReissue` | `boolean` |
| `reason` | `reason` | `List<xr40>` |

### `q8i`

`ru/gazprombank/android/mobilebank/q8i.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `name` | `name` | `String` |

### `q8v`

`ru/gazprombank/android/mobilebank/q8v.java` - class

| Field | JSON | Type |
|---|---|---|
| `paymentId` | `gppTrxId` | `String` |

### `q990`

`ru/gazprombank/android/mobilebank/q990.java` - class

| Field | JSON | Type |
|---|---|---|
| `buttonName` | `buttonName` | `String` |
| `title` | `title` | `String` |
| `values` | `values` | `List<gl90>` |

### `q9a0`

`ru/gazprombank/android/mobilebank/q9a0.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `String` |
| `value` | `value` | `String` |
| `color` | `color` | `String` |
| `items` | `items` | `List<CrUrKONv14urtbMVhC>` |

### `qaa0`

`ru/gazprombank/android/mobilebank/qaa0.java` - class

| Field | JSON | Type |
|---|---|---|
| `label` | `label` | `String` |
| `hyperLinkText` | `hyperlinkText` | `String` |
| `listItems` | `listItems` | `List<naa0>` |

### `qb80`

`ru/gazprombank/android/mobilebank/qb80.java` - class

| Field | JSON | Type |
|---|---|---|
| `segment` | `segment` | `za80` |
| `paginate` | `paginate` | `mb80` |

### `qbx`

`ru/gazprombank/android/mobilebank/qbx.java` - class

| Field | JSON | Type |
|---|---|---|
| `headerName` | `headerName` | `String` |
| `totalAmount` | `totalAmount` | `zmkTOpLAyUM` |
| `dashboard` | `dashboard` | `rbx` |

### `qea0`

`ru/gazprombank/android/mobilebank/qea0.java` - class

| Field | JSON | Type |
|---|---|---|
| `value` | `value` | `String` |
| `subtitle` | `subtitle` | `String` |
| `color` | `color` | `String` |

### `qf30`

`ru/gazprombank/android/mobilebank/qf30.java` - class

| Field | JSON | Type |
|---|---|---|
| `isTurbo` | `isTurbo` | `Boolean` |
| `turboLimit` | `turboLimit` | `String` |
| `turboPayerProductExtId` | `turboPayerProductExtId` | `String` |

### `qfw`

`ru/gazprombank/android/mobilebank/qfw.java` - class

| Field | JSON | Type |
|---|---|---|
| `categoryId` | `categoryId` | `String` |
| `direction` | `direction` | `String` |
| `isCustom` | `isCustom` | `boolean` |

### `qg05leRfL59TNvA7nrz9k4WQ`

`ru/gazprombank/android/mobilebank/qg05leRfL59TNvA7nrz9k4WQ.java` - class

| Field | JSON | Type |
|---|---|---|
| `minVisibleItems` | `minVisibleItems` | `Integer` |
| `items` | `items` | `List<khB8BnKIFrJhWh>` |

### `qgr`

`ru/gazprombank/android/mobilebank/qgr.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `displayValue` | `displayValue` | `String` |
| `value` | `value` | `String` |

### `qh5`

`ru/gazprombank/android/mobilebank/qh5.java` - class

| Field | JSON | Type |
|---|---|---|
| `channel` | `channel` | `String` |
| `zone` | `zone` | `String` |
| `version` | `version` | `Integer` |
| `fireBenefits` | `fireBenefits` | `List<kh5>` |
| `id` | `id` | `Integer` |
| `location` | `location` | `String` |

### `qh70`

`ru/gazprombank/android/mobilebank/qh70.java` - class

| Field | JSON | Type |
|---|---|---|
| `optionsAgreement` | `optionsAgreement` | `r890` |
| `tariff` | `tariff` | `fce0` |
| `bundleInfo` | `bundleStaticInfo` | `XuEKY2dGV830GbmgXEWndTbgb` |
| `maxTerm` | `maxTerm` | `int` |
| `termTitle` | `termTitle` | `String` |
| `minTerm` | `minTerm` | `int` |
| `refinancing` | `refinancing` | `p150` |
| `maxAmount` | `maxAmount` | `double` |
| `minAmount` | `minAmount` | `double` |
| `informer` | `informer` | `n0f` |
| `monthlyPayment` | `monthlyPayment` | `gim` |
| `amountTooltip` | `amountTooltip` | `String` |
| `amountStep` | `amountStep` | `int` |
| `saveButtonTitle` | `saveButtonTitle` | `String` |
| `amountTitle` | `amountTitle` | `String` |
| `discountRateInfo` | `discountRateInfo` | `a2` |
| `amountAndTermTitle` | `amountAndTermTitle` | `String` |
| `creditDirection` | `creditDirection` | `String` |
| `bundles` | `bundles` | `List<snT1ZaurOEWG>` |

### `qI7uXl3okp6`

`ru/gazprombank/android/mobilebank/qI7uXl3okp6.java` - class

| Field | JSON | Type |
|---|---|---|
| `uuid` | `uuid` | `String` |
| `banners` | `benefitBanners` | `List<BenefitBanner>` |
| `widgets` | `benefitWidgets` | `List<BenefitWidget>` |
| `action` | `action` | `Action` |
| `location` | `location` | `String` |
| `title` | `title` | `String` |
| `titleStyle` | `titleStyle` | `String` |
| `backgroundStyle` | `backgroundStyle` | `String` |

### `qin`

`ru/gazprombank/android/mobilebank/qin.java` - class

| Field | JSON | Type |
|---|---|---|
| `products` | `products` | `List<sJZAY15P3ZpovH6yaM>` |
| `total` | `total` | `Zrfra1t6iUDdZ6tWkaNI` |
| `includeHidden` | `includeHidden` | `boolean` |
| `additionalInfoList` | `additionalInfo` | `List<CrUrKONv14urtbMVhC>` |

### `qjx`

`ru/gazprombank/android/mobilebank/qjx.java` - class

| Field | JSON | Type |
|---|---|---|
| `dateFrom` | `dateFrom` | `String` |
| `direction` | `direction` | `String` |
| `extIds` | `extIds` | `List<String>` |
| `dateTo` | `dateTo` | `String` |
| `merchName` | `merchantName` | `String` |
| `categoryCode` | `categoryCode` | `String` |

### `qk90`

`ru/gazprombank/android/mobilebank/qk90.java` - class

| Field | JSON | Type |
|---|---|---|
| `name` | `name` | `String` |
| `deeplink` | `deeplink` | `String` |
| `description` | `description` | `String` |
| `icon` | `icon` | `String` |
| `darkIcon` | `iconDark` | `String` |

### `ql`

`ru/gazprombank/android/mobilebank/ql.java` - class

| Field | JSON | Type |
|---|---|---|
| `documents` | `data` | `List<CrUrKONv14urtbMVhC>` |

### `ql90`

`ru/gazprombank/android/mobilebank/ql90.java` - class

| Field | JSON | Type |
|---|---|---|
| `serviceList` | `serviceList` | `List<l890>` |
| `title` | `title` | `String` |

### `qlj0`

`ru/gazprombank/android/mobilebank/qlj0.java` - class

| Field | JSON | Type |
|---|---|---|
| `scenarios` | `scenarios` | `List<String>` |

### `qnl`

`ru/gazprombank/android/mobilebank/qnl.java` - class

| Field | JSON | Type |
|---|---|---|
| `instanceId` | `instanceId` | `String` |

### `QNN40JsXcz7OphDADZn3`

`ru/gazprombank/android/mobilebank/QNN40JsXcz7OphDADZn3.java` - class

| Field | JSON | Type |
|---|---|---|
| `orders` | `orders` | `List<cvKbP33zKVY2IivY8t9Pg>` |

### `qOAn5hPS30T1Ce`

`ru/gazprombank/android/mobilebank/qOAn5hPS30T1Ce.java` - class

| Field | JSON | Type |
|---|---|---|
| `date` | `date` | `String` |
| `exchangeRates` | `exchangeRates` | `List<aUgSbDzbqyy9F84Z9G7vC>` |

### `qoxZabSWzpmBREfMP`

`ru/gazprombank/android/mobilebank/qoxZabSWzpmBREfMP.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `displayName` | `displayName` | `String` |
| `status` | `status` | `l11rZ3qPLIwDDYq2U1jeeWN8` |

### `qpp`

`ru/gazprombank/android/mobilebank/qpp.java` - class

| Field | JSON | Type |
|---|---|---|
| `sumValue` | `sumValue` | `int` |
| `commissionProducts` | `commissionProducts` | `List<XJyPJtqxHZoKIyeWTmqKH>` |
| `services` | `services` | `List<UYCfbKSBOazx>` |
| `bundleCode` | `bundleCode` | `String` |
| `creditPurposeCode` | `creditPurposeCode` | `String` |
| `termValue` | `termValue` | `int` |
| `totalSum` | `totalSum` | `String` |
| `effectiveRate` | `effectiveRate` | `String` |
| `rate` | `rate` | `String` |
| `monthlyPayment` | `monthlyPayment` | `int` |
| `pledgeType` | `pledgeType` | `String` |

### `qql`

`ru/gazprombank/android/mobilebank/qql.java` - class

| Field | JSON | Type |
|---|---|---|
| `metalCode` | `metalCode` | `String` |
| `points` | `points` | `List<aqy>` |

### `qqL61Gt7rdwrYVxleGduZ`

`ru/gazprombank/android/mobilebank/qqL61Gt7rdwrYVxleGduZ.java` - class

| Field | JSON | Type |
|---|---|---|
| `value` | `value` | `String` |
| `type` | `type` | `String` |
| `categoryId` | `categoryId` | `String` |

### `qr`

`ru/gazprombank/android/mobilebank/qr.java` - class

| Field | JSON | Type |
|---|---|---|
| `conditionsChangedInfo` | `conditionsChangedInfo` | `String` |
| `agreements` | `agreements` | `List<tucINqq7Kl1Jd5GfVLQlsDfZzj>` |

### `Qr6eTnLdYyQhoNtacOKG2oin`

`ru/gazprombank/android/mobilebank/Qr6eTnLdYyQhoNtacOKG2oin.java` - class

| Field | JSON | Type |
|---|---|---|
| `draftId` | `draftId` | `String` |
| `status` | `status` | `CalculationStatus` |
| `offers` | `offers` | `List<rPe5loZ46pNhXOtwt>` |

### `QRGaOu7ATLW0Ob0C2jZ161LCa0d`

`ru/gazprombank/android/mobilebank/QRGaOu7ATLW0Ob0C2jZ161LCa0d.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `displayName` | `displayName` | `String` |
| `isEnabled` | `isEnabled` | `boolean` |
| `status` | `status` | `VTlzyiYdvzhy9pLuMsdKAU` |

### `qsc0`

`ru/gazprombank/android/mobilebank/qsc0.java` - class

| Field | JSON | Type |
|---|---|---|
| `uuid` | `uuid` | `String` |
| `subscriptionConditionBanners` | `subscriptionConditionBanners` | `List<psc0>` |
| `colorDescription` | `colorDescription` | `String` |
| `title` | `title` | `String` |
| `colorTitle` | `colorTitle` | `String` |
| `description` | `description` | `String` |

### `qsxhf5Bch3lP9LloPOAdZXza4u`

`ru/gazprombank/android/mobilebank/qsxhf5Bch3lP9LloPOAdZXza4u.java` - class

| Field | JSON | Type |
|---|---|---|
| `debitCard` | `debitCard` | `IYo5Tf9Af7gSpDP7` |

### `qtb0`

`ru/gazprombank/android/mobilebank/qtb0.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `params` | `params` | `List<CrUrKONv14urtbMVhC>` |
| `time` | `setTime` | `Long` |
| `name` | `name` | `String` |
| `isFinal` | `isFinal` | `Boolean` |
| `flow` | `flow` | `String` |

### `qth0`

`ru/gazprombank/android/mobilebank/qth0.java` - class

| Field | JSON | Type |
|---|---|---|
| `categories` | `categories` | `List<ZkfUiSsCLYTovVNqA>` |
| `tape` | `tapes` | `List<b6e0>` |

### `qtm`

`ru/gazprombank/android/mobilebank/qtm.java` - class

| Field | JSON | Type |
|---|---|---|
| `amount` | `amount` | `String` |
| `number` | `number` | `String` |
| `startDate` | `startDate` | `String` |

### `QuestionDto`

`ru/gazprombank/mobile/bank/chat/internal/data/model/QuestionDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `text` | `text` | `String` |
| `displayText` | `displayText` | `String` |
| `minValue` | `minValue` | `Integer` |
| `maxValue` | `maxValue` | `Integer` |

### `qui`

`ru/gazprombank/android/mobilebank/qui.java` - class

| Field | JSON | Type |
|---|---|---|
| `isCreditBureauConsentValid` | `isCreditBureauConsentValid` | `Boolean` |
| `alternativeLoan` | `alternativeLoan` | `CrUrKONv14urtbMVhC` |
| `limit` | `limit` | `Hxp7cgpylxLOkTXDOpqpVUo71` |
| `loan` | `loan` | `sJZAY15P3ZpovH6yaM` |
| `status` | `status` | `Zrfra1t6iUDdZ6tWkaNI` |

### `QuickReplyDto`

`ru/gazprombank/mobile/bank/chat/internal/data/model/QuickReplyDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `Integer` |
| `text` | `text` | `String` |

### `QuoteDto`

`ru/gazprombank/mobile/bank/chat/internal/data/model/QuoteDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `receivedDate` | `receivedDate` | `String` |
| `operator` | `operator` | `OperatorDto` |
| `attachments` | `attachments` | `List<AttachmentDto>` |
| `text` | `text` | `String` |
| `uuid` | `uuid` | `String` |

### `qv90`

`ru/gazprombank/android/mobilebank/qv90.java` - class

| Field | JSON | Type |
|---|---|---|
| `sizes` | `sizes` | `List<ru.gazprombank.mobile.bank.featureslides.data.model.CrUrKONv14urtbMVhC>` |

### `QV9629KSC4reJIn6jx0`

`ru/gazprombank/android/mobilebank/QV9629KSC4reJIn6jx0.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `description` | `description` | `String` |

### `qw10`

`ru/gazprombank/android/mobilebank/qw10.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `title` | `title` | `String` |
| `bannerImage` | `bannerImage` | `String` |
| `description` | `description` | `String` |

### `qw3`

`ru/gazprombank/android/mobilebank/qw3.java` - class

| Field | JSON | Type |
|---|---|---|
| `icon` | `icon` | `String` |
| `description` | `description` | `String` |

### `QwHdKwKUbGFcAnumG07AAyl8m1p0`

`ru/gazprombank/android/mobilebank/QwHdKwKUbGFcAnumG07AAyl8m1p0.java` - class

| Field | JSON | Type |
|---|---|---|
| `intervals` | `intervals` | `List<LW7Pju97NLQjTkN1uCe>` |

### `qx6`

`ru/gazprombank/android/mobilebank/qx6.java` - class

| Field | JSON | Type |
|---|---|---|
| `extFileId` | `extFileId` | `String` |
| `destinationSystem` | `destinationSystem` | `String` |

### `qx80`

`ru/gazprombank/android/mobilebank/qx80.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `description` | `description` | `String` |

### `qy6`

`ru/gazprombank/android/mobilebank/qy6.java` - class

| Field | JSON | Type |
|---|---|---|
| `product` | `product` | `MKObGgFxle8bZVORgUwQ` |

### `QyEJLXdksDQI`

`ru/gazprombank/android/mobilebank/QyEJLXdksDQI.java` - class

| Field | JSON | Type |
|---|---|---|
| `header` | `header` | `String` |
| `elements` | `elements` | `List<a93>` |

### `QYQ0i7FgUDlVvzAAfrlmqMyipBR`

`ru/gazprombank/android/mobilebank/QYQ0i7FgUDlVvzAAfrlmqMyipBR.java` - class

| Field | JSON | Type |
|---|---|---|
| `subscriptions` | `subscriptions` | `List<utc0>` |
| `entities` | `entities` | `List<wk3>` |

### `qz6`

`ru/gazprombank/android/mobilebank/qz6.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `serviceDescription` | `String` |

### `qz70`

`ru/gazprombank/android/mobilebank/qz70.java` - class

| Field | JSON | Type |
|---|---|---|
| `entryPoint` | `entryPoint` | `SearchEntryPointType` |
| `pagination` | `pagination` | `CrUrKONv14urtbMVhC` |
| `size` | `size` | `Integer` |
| `entityTypes` | `searchTypes` | `Collection<EntityType>` |
| `clientVersion` | `clientVersion` | `String` |
| `searchString` | `searchString` | `String` |

### `qzv`

`ru/gazprombank/android/mobilebank/qzv.java` - class

| Field | JSON | Type |
|---|---|---|
| `rankedPercent` | `rankedPercent` | `String` |
| `currency` | `currency` | `String` |

### `r09tTUFG8usuVv7wofE4yAgAwgi7D`

`ru/gazprombank/android/mobilebank/r09tTUFG8usuVv7wofE4yAgAwgi7D.java` - class

| Field | JSON | Type |
|---|---|---|
| `dfaId` | `dfaId` | `String` |
| `status` | `status` | `f39HgWIKsE891bxcxGjsh97` |
| `currency` | `currency` | `String` |
| `positionValue` | `positionValue` | `Double` |
| `redemptionDate` | `redemptionDate` | `String` |
| `icon` | `icon` | `String` |
| `ticker` | `ticker` | `String` |
| `name` | `name` | `String` |
| `earlyRedemption` | `earlyRedemption` | `qoxZabSWzpmBREfMP` |

### `r15`

`ru/gazprombank/android/mobilebank/r15.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `String` |
| `subType` | `subType` | `String` |
| `card` | `card` | `CrUrKONv14urtbMVhC` |

### `r3h0`

`ru/gazprombank/android/mobilebank/r3h0.java` - class

| Field | JSON | Type |
|---|---|---|
| `contractVersion` | `contractVersion` | `int` |
| `id` | `id` | `String` |
| `timestamp` | `timestamp` | `long` |
| `senderPublicKey` | `senderPublicKey` | `String` |
| `sender` | `sender` | `String` |
| `contractId` | `contractId` | `String` |
| `atomicBadge` | `atomicBadge` | `JGRvBXkpqUq` |
| `version` | `version` | `int` |
| `params` | `params` | `List<s3h0>` |
| `proofs` | `proofs` | `List<String>` |
| `fee` | `fee` | `int` |
| `type` | `type` | `int` |

### `r3i0`

`ru/gazprombank/android/mobilebank/r3i0.java` - class

| Field | JSON | Type |
|---|---|---|
| `meta` | `meta` | `MetaChannelInfo` |
| `data` | `data` | `Hxp7cgpylxLOkTXDOpqpVUo71` |

### `r47`

`ru/gazprombank/android/mobilebank/r47.java` - class

| Field | JSON | Type |
|---|---|---|
| `productTypeRaw` | `ghostType` | `String` |
| `descriptionStyle` | `descriptionStyle` | `String` |
| `label` | `label` | `LabelEntity` |
| `description` | `description` | `String` |
| `priority` | `priority` | `Integer` |
| `offerNameStyle` | `offerNameStyle` | `String` |
| `productType` | `product` | `oGG367fGA8c2` |
| `offerId` | `offerId` | `String` |
| `action` | `actionButton` | `ActionButton` |
| `textValue` | `textValue` | `String` |
| `extraLabel` | `extraLabel` | `LabelEntity` |
| `iconUrl` | `iconUrl` | `String` |
| `iconStyle` | `iconStyle` | `String` |
| `contactId` | `contactId` | `String` |
| `offerName` | `offerName` | `String` |

### `R4YMQi8MlHQw3Ewmp`

`ru/gazprombank/android/mobilebank/R4YMQi8MlHQw3Ewmp.java` - class

| Field | JSON | Type |
|---|---|---|
| `data` | `data` | `CrUrKONv14urtbMVhC` |
| `meta` | `meta` | `Hxp7cgpylxLOkTXDOpqpVUo71` |

### `r5cRtUzLasU1KS8`

`ru/gazprombank/android/mobilebank/r5cRtUzLasU1KS8.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `description` | `description` | `String` |
| `items` | `items` | `List<ZKNjOZy7kLy6BgF3xeTL8j5H0w4h>` |

### `r710`

`ru/gazprombank/android/mobilebank/r710.java` - class

| Field | JSON | Type |
|---|---|---|
| `orderId` | `orderId` | `String` |
| `values` | `values` | `List<b810>` |
| `state` | `state` | `a810` |
| `date` | `date` | `Long` |
| `icon` | `icon` | `String` |
| `relationOrderId` | `relationOrderId` | `String` |
| `draft` | `draft` | `s710` |
| `isMoneyPlus` | `isMoneyPlus` | `Boolean` |
| `order4client` | `order4client` | `String` |
| `isDelivery` | `isDelivery` | `Boolean` |
| `scenarioId` | `scenarioId` | `String` |

### `r7a0`

`ru/gazprombank/android/mobilebank/r7a0.java` - class

| Field | JSON | Type |
|---|---|---|
| `position` | `position` | `Integer` |
| `analyticsType` | `analyticsType` | `String` |
| `title` | `title` | `String` |
| `icon` | `icon` | `String` |
| `link` | `mbLink` | `String` |

### `r890`

`ru/gazprombank/android/mobilebank/r890.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `link` | `link` | `String` |

### `r8v`

`ru/gazprombank/android/mobilebank/r8v.java` - class

| Field | JSON | Type |
|---|---|---|
| `cards` | `dboCardList` | `List<k8v>` |
| `data` | `payment` | `l8v` |

### `r9a0`

`ru/gazprombank/android/mobilebank/r9a0.java` - class

| Field | JSON | Type |
|---|---|---|
| `productType` | `productType` | `String` |
| `minVersion` | `minVersion` | `String` |
| `currencyChar` | `currencyChar` | `String` |
| `currencyNumCode` | `currencyNumCode` | `String` |
| `widgetPosition` | `widgetPosition` | `String` |
| `productCode` | `productCode` | `String` |
| `maxVersion` | `maxVersion` | `String` |
| `excludeVersions` | `excludeVersions` | `List<String>` |
| `productCodeNew` | `productCodeNew` | `String` |
| `productCodeNg` | `productCodeNg` | `String` |

### `r9o`

`ru/gazprombank/android/mobilebank/r9o.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |

### `rA7ANmxKKxcEkAeLPpiOwn`

`ru/gazprombank/android/mobilebank/rA7ANmxKKxcEkAeLPpiOwn.java` - class

| Field | JSON | Type |
|---|---|---|
| `number` | `number` | `String` |
| `ordersAmount` | `ordersAmount` | `Double` |
| `status` | `status` | `ai32b9B0rt7yt` |
| `amount` | `amount` | `Double` |
| `name` | `name` | `String` |
| `currency` | `currency` | `String` |

### `raa0`

`ru/gazprombank/android/mobilebank/raa0.java` - class

| Field | JSON | Type |
|---|---|---|
| `position` | `position` | `Integer` |
| `chipInformer` | `chipInformer` | `String` |
| `payInterestMethod` | `payInterestMethod` | `String` |
| `isCapitalization` | `isCapitalization` | `Boolean` |
| `label` | `label` | `String` |
| `chipLabel` | `chipLabel` | `String` |
| `termSelectorKey` | `termSelectorKey` | `String` |

### `rAFat0IauecFqVVW4s9vcagXbEvVs`

`ru/gazprombank/android/mobilebank/rAFat0IauecFqVVW4s9vcagXbEvVs.java` - class

| Field | JSON | Type |
|---|---|---|
| `bank` | `bank` | `O11JFVygLsvN3` |
| `exchangeRates` | `exchangeRates` | `List<yz3>` |

### `rapxSaz6cGIbF0KBGgrQzeFfYpVro`

`ru/gazprombank/android/mobilebank/rapxSaz6cGIbF0KBGgrQzeFfYpVro.java` - class

| Field | JSON | Type |
|---|---|---|
| `departments` | `departments` | `List<q6Bqw6Hu0fo6J24DY071m8LQ8jAfI>` |

### `rbg`

`ru/gazprombank/android/mobilebank/rbg.java` - class

| Field | JSON | Type |
|---|---|---|
| `key` | `key` | `String` |
| `value` | `value` | `String` |

### `rbx`

`ru/gazprombank/android/mobilebank/rbx.java` - class

| Field | JSON | Type |
|---|---|---|
| `periodNumber` | `type` | `int` |
| `amountAverage` | `amountAverage` | `Long` |
| `months` | `months` | `List<sbx>` |

### `rcf0`

`ru/gazprombank/android/mobilebank/rcf0.java` - class

| Field | JSON | Type |
|---|---|---|
| `uuid` | `uuid` | `String` |
| `isBig` | `isBig` | `Boolean` |
| `text` | `text` | `String` |
| `colorText` | `colorText` | `String` |
| `isCrossed` | `isCrossed` | `Boolean` |

### `RD6glyyhux`

`ru/gazprombank/android/mobilebank/RD6glyyhux.java` - class

| Field | JSON | Type |
|---|---|---|
| `authTimeStamp` | `authTimestamp` | `Long` |
| `operationExtId` | `operationExtId` | `String` |
| `pageSize` | `pageSize` | `int` |

### `re`

`ru/gazprombank/android/mobilebank/re.java` - class

| Field | JSON | Type |
|---|---|---|
| `scanType` | `scanType` | `eb70` |
| `necessityType` | `necessityType` | `r9o` |

### `Reader`

`okhttp3/internal/http2/Hpack.java` - class

| Field | JSON | Type |
|---|---|---|
| `dynamicTable` | `dynamicTable` | `Header[]` |
| `dynamicTableByteCount` | `dynamicTableByteCount` | `int` |
| `headerCount` | `headerCount` | `int` |
| `headerList` | `headerList` | `List<Header>` |
| `headerTableSizeSetting` | `headerTableSizeSetting` | `int` |
| `maxDynamicTableByteCount` | `maxDynamicTableByteCount` | `int` |
| `nextHeaderIndex` | `nextHeaderIndex` | `int` |
| `source` | `source` | `BufferedSource` |

### `ReaderRunnable`

`okhttp3/internal/http2/Http2Connection.java` - class

| Field | JSON | Type |
|---|---|---|
| `reader` | `reader` | `Http2Reader` |

### `RealCall`

`okhttp3/internal/connection/RealCall.java` - class

| Field | JSON | Type |
|---|---|---|
| `callStackTrace` | `callStackTrace` | `Object` |
| `canceled` | `canceled` | `boolean` |
| `client` | `client` | `OkHttpClient` |
| `connection` | `connection` | `RealConnection` |
| `connectionPool` | `connectionPool` | `RealConnectionPool` |
| `connectionToCancel` | `connectionToCancel` | `RealConnection` |
| `eventListener` | `eventListener` | `EventListener` |
| `exchange` | `exchange` | `Exchange` |
| `exchangeFinder` | `exchangeFinder` | `ExchangeFinder` |
| `executed` | `executed` | `AtomicBoolean` |
| `expectMoreExchanges` | `expectMoreExchanges` | `boolean` |
| `forWebSocket` | `forWebSocket` | `boolean` |
| `interceptorScopedExchange` | `interceptorScopedExchange` | `Exchange` |
| `originalRequest` | `originalRequest` | `Request` |
| `requestBodyOpen` | `requestBodyOpen` | `boolean` |
| `responseBodyOpen` | `responseBodyOpen` | `boolean` |
| `timeout` | `timeout` | `RealCall$timeout$1` |
| `timeoutEarlyExit` | `timeoutEarlyExit` | `boolean` |

### `RealConnection`

`okhttp3/internal/connection/RealConnection.java` - class

| Field | JSON | Type |
|---|---|---|
| `allocationLimit` | `allocationLimit` | `int` |
| `calls` | `calls` | `List<Reference<RealCall>>` |
| `connectionPool` | `connectionPool` | `RealConnectionPool` |
| `handshake` | `handshake` | `Handshake` |
| `http2Connection` | `http2Connection` | `Http2Connection` |
| `idleAtNs` | `idleAtNs` | `long` |
| `noCoalescedConnections` | `noCoalescedConnections` | `boolean` |
| `noNewExchanges` | `noNewExchanges` | `boolean` |
| `protocol` | `protocol` | `Protocol` |
| `rawSocket` | `rawSocket` | `Socket` |
| `refusedStreamCount` | `refusedStreamCount` | `int` |
| `route` | `route` | `Route` |
| `routeFailureCount` | `routeFailureCount` | `int` |
| `sink` | `sink` | `BufferedSink` |
| `socket` | `socket` | `Socket` |
| `source` | `source` | `BufferedSource` |
| `successCount` | `successCount` | `int` |

### `RealConnectionPool`

`okhttp3/internal/connection/RealConnectionPool.java` - class

| Field | JSON | Type |
|---|---|---|
| `cleanupQueue` | `cleanupQueue` | `TaskQueue` |
| `cleanupTask` | `cleanupTask` | `RealConnectionPool$cleanupTask$1` |
| `connections` | `connections` | `ConcurrentLinkedQueue<RealConnection>` |
| `keepAliveDurationNs` | `keepAliveDurationNs` | `long` |
| `maxIdleConnections` | `maxIdleConnections` | `int` |

### `RecipientInfo`

`ru/gazprombank/mobile/bank/digital_ruble/feature_autotransaction/data/model/AutoTranDetailsData.java` - class

| Field | JSON | Type |
|---|---|---|
| `recipientId` | `recipientId` | `String` |
| `recipientPAM` | `recipientPAM` | `String` |
| `recipientPhone` | `recipientPhone` | `String` |
| `recipientWalletId` | `recipientWalletId` | `String` |

### `rEEj6YFOpKV01Z8P`

`ru/gazprombank/android/mobilebank/rEEj6YFOpKV01Z8P.java` - class

| Field | JSON | Type |
|---|---|---|
| `categoriesByMonth` | `categoriesByMonth` | `List<ohm>` |
| `action` | `action` | `qqL61Gt7rdwrYVxleGduZ` |

### `Reference`

`androidx/constraintlayout/core/state/Reference.java` - interface

| Field | JSON | Type |
|---|---|---|

### `ReflectionAccessFilter`

`com/google/gson/ReflectionAccessFilter.java` - interface

| Field | JSON | Type |
|---|---|---|

### `RegistrationData`

`ru/gazprombank/mobile/bank/core_network/model/RegistrationData.java` - class

| Field | JSON | Type |
|---|---|---|
| `inputs` | `inputs` | `List<Input>` |
| `stage` | `stage` | `String` |

### `RegistrationRequest`

`ru/gazprombank/mobile/bank/core_network/model/RegistrationRequest.java` - class

| Field | JSON | Type |
|---|---|---|
| `data` | `data` | `RegistrationData` |
| `meta` | `meta` | `MetaChannelInfo` |

### `rei0`

`ru/gazprombank/android/mobilebank/rei0.java` - class

| Field | JSON | Type |
|---|---|---|
| `value` | `value` | `T` |

### `RelatedInfo`

`ru/gazprombank/mobile/bank/core_network/model/RelatedInfo.java` - class

| Field | JSON | Type |
|---|---|---|
| `deepLink` | `deepLink` | `Deeplink` |

### `Request`

`okhttp3/Request.java` - class

| Field | JSON | Type |
|---|---|---|
| `body` | `body` | `RequestBody` |
| `headers` | `headers` | `Headers` |
| `lazyCacheControl` | `lazyCacheControl` | `CacheControl` |
| `method` | `method` | `String` |
| `tags` | `tags` | `Map<Class<?>, Object>` |
| `url` | `url` | `HttpUrl` |

### `RequestBody`

`okhttp3/RequestBody.java` - class

| Field | JSON | Type |
|---|---|---|

### `RequestDataOperationValue`

`ru/gazprombank/mobile/bank/RequestDataOperationValue.java` - class

| Field | JSON | Type |
|---|---|---|
| `displayValue` | `displayValue` | `String` |
| `id` | `id` | `String` |
| `value` | `value` | `String` |

### `ResponseParams`

`ru/gazprombank/mobile/bank/core_network/model/baseresponse/ResponseParams.java` - class

| Field | JSON | Type |
|---|---|---|
| `name` | `name` | `String` |
| `value` | `value` | `String` |

### `ResponseUpdate`

`ru/gazprombank/mobile/bank/feature_force_update/api/model/ResponseUpdate.java` - class

| Field | JSON | Type |
|---|---|---|
| `marketPlaces` | `marketPlaces` | `List<MarketPlace>` |
| `message` | `message` | `MessageResponse` |
| `type` | `type` | `String` |
| `updateDeadline` | `updateDeadline` | `String` |

### `Restriction`

`ru/gazprombank/mobile/digital_ruble/core/data/model/Restriction.java` - class

| Field | JSON | Type |
|---|---|---|
| `documentBasis` | `documentBasis` | `Document` |
| `restrictionName` | `restrictionName` | `String` |

### `ReUetWldwsWE`

`ru/gazprombank/android/mobilebank/ReUetWldwsWE.java` - class

| Field | JSON | Type |
|---|---|---|
| `callType` | `callType` | `CallTypeData` |
| `target` | `target` | `String` |
| `targetParameters` | `targetParameters` | `List<k6e0>` |
| `content` | `content` | `List<XP5DuJimpGKeeLgPhfEpYG>` |

### `rf`

`ru/gazprombank/android/mobilebank/rf.java` - class

| Field | JSON | Type |
|---|---|---|
| `name` | `name` | `String` |
| `type` | `type` | `String` |
| `docMessages` | `docMessages` | `List<njl>` |

### `RFHwSJCGHSGVM9lYmOiNI0WKHfmU`

`ru/gazprombank/android/mobilebank/RFHwSJCGHSGVM9lYmOiNI0WKHfmU.java` - class

| Field | JSON | Type |
|---|---|---|
| `bundles` | `bundles` | `List<ThMRKmjCXpAjNbW4Csm>` |
| `code` | `code` | `String` |
| `name` | `name` | `String` |

### `rfw`

`ru/gazprombank/android/mobilebank/rfw.java` - class

| Field | JSON | Type |
|---|---|---|
| `categoryId` | `id` | `String` |
| `direction` | `direction` | `String` |
| `isCustom` | `isCustom` | `boolean` |

### `rg10`

`ru/gazprombank/android/mobilebank/rg10.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `String` |
| `products` | `products` | `List<cc5>` |
| `amountTotals` | `totalAmount` | `hg00` |
| `title` | `title` | `String` |
| `action` | `actionLink` | `ec5` |
| `specialInformer` | `specialInformer` | `ld5` |

### `rg9`

`ru/gazprombank/android/mobilebank/rg9.java` - class

| Field | JSON | Type |
|---|---|---|
| `codeChallenge` | `codeChallenge` | `String` |

### `rgh0`

`ru/gazprombank/android/mobilebank/rgh0.java` - class

| Field | JSON | Type |
|---|---|---|
| `value` | `value` | `String` |
| `currency` | `currency` | `String` |

### `rgr`

`ru/gazprombank/android/mobilebank/rgr.java` - class

| Field | JSON | Type |
|---|---|---|
| `scenario` | `scenario` | `sgr` |
| `urlCode` | `urlCode` | `String` |
| `authTimestamp` | `content/authTimestamp` | `Long` |
| `extOperationId` | `content/extOperationId` | `String` |
| `templateId` | `templateId` | `String` |
| `extId` | `content/extId` | `String` |
| `operExtId` | `content/operExtId` | `String` |

### `rgu`

`ru/gazprombank/android/mobilebank/rgu.java` - class

| Field | JSON | Type |
|---|---|---|
| `uuid` | `uuid` | `String` |
| `description` | `description` | `String` |
| `colorBackground` | `colorBackground` | `String` |
| `bannerImage` | `bannerImage` | `String` |
| `colorTitle` | `colorTitle` | `String` |
| `header` | `header` | `String` |
| `action` | `action` | `YrLeJuo25FZdtQqZGSm0oXWA` |
| `colorDescription` | `colorDescription` | `String` |
| `colorAboutPartner` | `colorAboutPartner` | `String` |
| `aboutPartner` | `aboutPartner` | `String` |
| `colorHeader` | `colorHeader` | `String` |
| `title` | `title` | `String` |

### `rh5`

`ru/gazprombank/android/mobilebank/rh5.java` - class

| Field | JSON | Type |
|---|---|---|
| `tokenId` | `tokenId` | `String` |

### `rHnQjGrGsLRANIJz7T4`

`ru/gazprombank/android/mobilebank/rHnQjGrGsLRANIJz7T4.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `name` | `name` | `String` |
| `fullName` | `fullName` | `String` |

### `rhx`

`ru/gazprombank/android/mobilebank/rhx.java` - class

| Field | JSON | Type |
|---|---|---|
| `timeType` | `timeType` | `String` |
| `amount` | `amount` | `zmkTOpLAyUM` |
| `subcategoryName` | `subcategoryName` | `String` |

### `ri5`

`ru/gazprombank/android/mobilebank/ri5.java` - class

| Field | JSON | Type |
|---|---|---|
| `meta` | `meta` | `MetaChannelInfo` |

### `RiKo0quyB5cowxWhm681yrDuVhv`

`ru/gazprombank/android/mobilebank/RiKo0quyB5cowxWhm681yrDuVhv.java` - class

| Field | JSON | Type |
|---|---|---|
| `order` | `order` | `Integer` |
| `header` | `header` | `String` |
| `description` | `description` | `String` |
| `showCallBottomSheet` | `showCallBottomSheet` | `Boolean` |

### `RIqnSGTFIr39iGxBEa`

`ru/gazprombank/android/mobilebank/RIqnSGTFIr39iGxBEa.java` - class

| Field | JSON | Type |
|---|---|---|
| `filter` | `filter` | `jCc3uo2nZmWFz92D1ftLPgludQL` |

### `rjd0`

`ru/gazprombank/android/mobilebank/rjd0.java` - class

| Field | JSON | Type |
|---|---|---|
| `address` | `address` | `MdfuHkTyMKk7ll0gPtylorvMGumU` |
| `returnPeriod` | `returnPeriod` | `String` |

### `rjx`

`ru/gazprombank/android/mobilebank/rjx.java` - class

| Field | JSON | Type |
|---|---|---|
| `filter` | `filter` | `qjx` |

### `rke0`

`ru/gazprombank/android/mobilebank/rke0.java` - class

| Field | JSON | Type |
|---|---|---|
| `unit` | `unit` | `String` |
| `value` | `value` | `String` |
| `display` | `display` | `String` |

### `rl90`

`ru/gazprombank/android/mobilebank/rl90.java` - class

| Field | JSON | Type |
|---|---|---|
| `uuid` | `uuid` | `String` |
| `banners` | `banners` | `List<ServiceBanner>` |
| `action` | `action` | `Action` |
| `title` | `title` | `String` |
| `titleStyle` | `titleStyle` | `String` |
| `backgroundStyle` | `backgroundStyle` | `String` |

### `rlj0`

`ru/gazprombank/android/mobilebank/rlj0.java` - class

| Field | JSON | Type |
|---|---|---|
| `scenarios` | `scenarios` | `List<CrUrKONv14urtbMVhC>` |

### `rln`

`ru/gazprombank/android/mobilebank/rln.java` - class

| Field | JSON | Type |
|---|---|---|
| `name` | `name` | `String` |
| `products` | `products` | `List<yln>` |
| `emptyListText` | `emptyListText` | `String` |

### `rnl`

`ru/gazprombank/android/mobilebank/rnl.java` - class

| Field | JSON | Type |
|---|---|---|
| `instanceId` | `instanceId` | `String` |
| `messageId` | `messageId` | `String` |
| `message` | `message` | `CrUrKONv14urtbMVhC` |

### `rO7MzF7G2WygNil`

`ru/gazprombank/android/mobilebank/rO7MzF7G2WygNil.java` - class

| Field | JSON | Type |
|---|---|---|
| `fullName` | `fullName` | `String` |
| `services` | `services` | `List<mb90>` |
| `paySystem` | `paySystem` | `String` |

### `rol`

`ru/gazprombank/android/mobilebank/rol.java` - class

| Field | JSON | Type |
|---|---|---|
| `ad` | `ad` | `CrUrKONv14urtbMVhC` |
| `percentUp5mln3Year` | `percentUp5mln3Year` | `String` |
| `frequencyPayment` | `frequencyPayment` | `String` |
| `durationUrgentPayment` | `durationUrgentPayment` | `String` |
| `maxAmountCofinancing` | `maxAmountCofinancing` | `String` |
| `isButtonsBottomForced` | `isButtonsBottomForced` | `Boolean` |
| `thresholdValue` | `thresholdValue` | `String` |
| `percentUp5mln5Year` | `percentUp5mln5Year` | `String` |
| `percentFrom5mln5Year` | `percentFrom5mln5Year` | `String` |
| `percentFrom5mln3Year` | `percentFrom5mln3Year` | `String` |
| `investmentIncome` | `investmentIncome` | `String` |
| `frequencyContributions` | `frequencyContributions` | `String` |

### `Route`

`okhttp3/Route.java` - class

| Field | JSON | Type |
|---|---|---|
| `address` | `address` | `Address` |
| `proxy` | `proxy` | `Proxy` |
| `socketAddress` | `socketAddress` | `InetSocketAddress` |

### `RouteDatabase`

`okhttp3/internal/connection/RouteDatabase.java` - class

| Field | JSON | Type |
|---|---|---|
| `failedRoutes` | `failedRoutes` | `Set<Route>` |

### `RouteSelector`

`okhttp3/internal/connection/RouteSelector.java` - class

| Field | JSON | Type |
|---|---|---|
| `address` | `address` | `Address` |
| `call` | `call` | `Call` |
| `eventListener` | `eventListener` | `EventListener` |
| `inetSocketAddresses` | `inetSocketAddresses` | `List<? extends InetSocketAddress>` |
| `nextProxyIndex` | `nextProxyIndex` | `int` |
| `postponedRoutes` | `postponedRoutes` | `List<Route>` |
| `proxies` | `proxies` | `List<? extends Proxy>` |
| `routeDatabase` | `routeDatabase` | `RouteDatabase` |

### `roz`

`ru/gazprombank/android/mobilebank/roz.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `premiumManagerDescription` | `String` |
| `requestCallBackDetails` | `requestСallBack` | `xs50` |
| `items` | `premiumManagerItems` | `List<toz>` |
| `changeManagerDetails` | `changeManagerDetails` | `wd1upyO5beMtB3etTs` |
| `rateManagerDetails` | `rateManager` | `ui40` |

### `rp2`

`ru/gazprombank/android/mobilebank/rp2.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `name` | `name` | `String` |
| `isFinal` | `isFinal` | `Boolean` |

### `rPe5loZ46pNhXOtwt`

`ru/gazprombank/android/mobilebank/rPe5loZ46pNhXOtwt.java` - class

| Field | JSON | Type |
|---|---|---|
| `calculationId` | `calculationId` | `String` |
| `startDate` | `startDate` | `String` |
| `icon` | `icon` | `String` |
| `priority` | `priority` | `String` |
| `rate` | `rate` | `String` |
| `companyCode` | `companyCode` | `String` |
| `upSales` | `upSales` | `List<ksh0>` |
| `companyName` | `companyName` | `String` |
| `price` | `price` | `String` |

### `rpm`

`ru/gazprombank/android/mobilebank/rpm.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `params` | `params` | `List<nkm>` |
| `scenarioId` | `scenarioId` | `String` |
| `name` | `name` | `MortgageApplicationStatusTypeDto` |
| `status` | `status` | `MortgageApplicationStatusDto` |
| `accessKey` | `accessKey` | `String` |

### `rrh0`

`ru/gazprombank/android/mobilebank/rrh0.java` - class

| Field | JSON | Type |
|---|---|---|
| `conditionName` | `conditionName` | `String` |
| `conditionColor` | `conditionColor` | `String` |
| `conditionTag` | `conditionTag` | `String` |
| `categories` | `categories` | `List<A3nYXrWBUv4t9C7BG9L9VGYie0>` |

### `rrkjoz1LDlCvo9vPJ`

`ru/gazprombank/android/mobilebank/rrkjoz1LDlCvo9vPJ.java` - class

| Field | JSON | Type |
|---|---|---|
| `name` | `name` | `String` |
| `position` | `position` | `Integer` |
| `remainingAmount` | `remainingAmount` | `String` |
| `kind` | `kind` | `String` |
| `amount` | `amountLimit` | `String` |
| `actualAmount` | `actualAmount` | `String` |

### `rtb0`

`ru/gazprombank/android/mobilebank/rtb0.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `params` | `params` | `List<CrUrKONv14urtbMVhC>` |
| `time` | `setTime` | `Long` |
| `name` | `name` | `String` |
| `isFinal` | `isFinal` | `Boolean` |
| `flow` | `flow` | `String` |

### `rtc0`

`ru/gazprombank/android/mobilebank/rtc0.java` - class

| Field | JSON | Type |
|---|---|---|
| `uuid` | `uuid` | `String` |
| `colorDescription` | `colorDescription` | `String` |
| `description` | `description` | `String` |
| `bannerImage` | `bannerImage` | `String` |
| `colorCrossed` | `colorCrossed` | `String` |
| `title` | `title` | `String` |
| `colorTitle` | `colorTitle` | `String` |
| `titleCrossed` | `titleCrossed` | `String` |

### `rtm`

`ru/gazprombank/android/mobilebank/rtm.java` - class

| Field | JSON | Type |
|---|---|---|
| `brief` | `brief` | `String` |

### `ru`

`ru/gazprombank/android/mobilebank/ru.java` - class

| Field | JSON | Type |
|---|---|---|

### `rvz`

`ru/gazprombank/android/mobilebank/rvz.java` - class

| Field | JSON | Type |
|---|---|---|
| `headers` | `headers` | `List<CrUrKONv14urtbMVhC>` |
| `products` | `products` | `List<sJZAY15P3ZpovH6yaM>` |

### `rw10`

`ru/gazprombank/android/mobilebank/rw10.java` - class

| Field | JSON | Type |
|---|---|---|
| `uuid` | `uuid` | `String` |
| `colorDescription` | `colorDescription` | `String` |
| `description` | `description` | `String` |
| `bannerImage` | `bannerImage` | `String` |
| `code` | `code` | `String` |
| `title` | `title` | `String` |
| `colorTitle` | `colorTitle` | `String` |

### `rw6`

`ru/gazprombank/android/mobilebank/rw6.java` - class

| Field | JSON | Type |
|---|---|---|
| `currencyAmounts` | `currencyAmount` | `List<sJZAY15P3ZpovH6yaM>` |
| `cashOrders` | `cashOrder` | `List<CrUrKONv14urtbMVhC>` |

### `rw60`

`ru/gazprombank/android/mobilebank/rw60.java` - class

| Field | JSON | Type |
|---|---|---|
| `logo` | `logo` | `String` |
| `questions` | `questions` | `List<pw60>` |
| `benefits` | `benefits` | `List<ew60>` |
| `offer` | `offer` | `lw60` |
| `agreementLink` | `agreementLink` | `String` |
| `title` | `title` | `String` |
| `services` | `services` | `List<sw60>` |
| `subtitle` | `subtitle` | `String` |
| `actionButtonName` | `actionButtonName` | `String` |

### `rym`

`ru/gazprombank/android/mobilebank/rym.java` - class

| Field | JSON | Type |
|---|---|---|
| `text` | `text` | `String` |
| `image` | `imageUrl` | `fym` |
| `additional` | `additional` | `dym` |

### `rz6`

`ru/gazprombank/android/mobilebank/rz6.java` - class

| Field | JSON | Type |
|---|---|---|
| `offset` | `offset` | `int` |
| `limit` | `limit` | `int` |
| `total` | `total` | `int` |

### `rz70`

`ru/gazprombank/android/mobilebank/rz70.java` - class

| Field | JSON | Type |
|---|---|---|
| `data` | `data` | `sz70` |
| `meta` | `meta` | `MetaChannelInfo` |

### `rz9`

`ru/gazprombank/android/mobilebank/rz9.java` - class

| Field | JSON | Type |
|---|---|---|
| `pageSize` | `pageSize` | `int` |
| `pageNumber` | `pageNumber` | `int` |
| `isLastPage` | `isLastPage` | `Boolean` |

### `rzd0`

`ru/gazprombank/android/mobilebank/rzd0.java` - class

| Field | JSON | Type |
|---|---|---|
| `tab` | `tab` | `String` |
| `name` | `name` | `String` |

### `s0`

`ru/bgs/pcm/s0.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `C2704w` |
| `b` | `b` | `ILogger` |
| `c` | `c` | `SharedPreferences` |

### `s0a0`

`ru/gazprombank/android/mobilebank/s0a0.java` - class

| Field | JSON | Type |
|---|---|---|
| `productReferralId` | `productReferralId` | `String` |

### `s1z`

`ru/gazprombank/android/mobilebank/s1z.java` - class

| Field | JSON | Type |
|---|---|---|
| `operations` | `operations` | `List<String>` |

### `s280`

`ru/gazprombank/android/mobilebank/s280.java` - class

| Field | JSON | Type |
|---|---|---|
| `searchSuggests` | `search_suggests` | `List<e280>` |

### `s2f`

`ru/gazprombank/android/mobilebank/s2f.java` - class

| Field | JSON | Type |
|---|---|---|
| `value` | `value` | `Double` |
| `currency` | `currency` | `String` |

### `s2n`

`ru/gazprombank/android/mobilebank/s2n.java` - class

| Field | JSON | Type |
|---|---|---|
| `mortgages` | `mortgageList` | `List<b6n>` |

### `s36`

`ru/gazprombank/android/mobilebank/s36.java` - class

| Field | JSON | Type |
|---|---|---|
| `error` | `error` | `Hxp7cgpylxLOkTXDOpqpVUo71` |
| `downgradeInformer` | `downgradeInformer` | `CrUrKONv14urtbMVhC` |
| `warning` | `warning` | `Hxp7cgpylxLOkTXDOpqpVUo71` |
| `fundingIndicatorsCalcData` | `fundingIndicatorsCalcData` | `sJZAY15P3ZpovH6yaM` |
| `fundingSuccessInfo` | `fundingSuccessInfo` | `Zrfra1t6iUDdZ6tWkaNI` |

### `s3h0`

`ru/gazprombank/android/mobilebank/s3h0.java` - class

| Field | JSON | Type |
|---|---|---|
| `key` | `key` | `String` |
| `type` | `type` | `String` |
| `value` | `value` | `String` |

### `s3i0`

`ru/gazprombank/android/mobilebank/s3i0.java` - class

| Field | JSON | Type |
|---|---|---|
| `userInfo` | `client` | `b3i0` |

### `s3p`

`ru/gazprombank/android/mobilebank/s3p.java` - class

| Field | JSON | Type |
|---|---|---|
| `link` | `link` | `String` |
| `header` | `header` | `String` |
| `elements` | `elements` | `List<String>` |
| `annotation` | `annotation` | `String` |

### `S65LE0craimav3btbIoKDen3zzl0`

`ru/gazprombank/android/mobilebank/S65LE0craimav3btbIoKDen3zzl0.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `value` | `value` | `String` |

### `s710`

`ru/gazprombank/android/mobilebank/s710.java` - class

| Field | JSON | Type |
|---|---|---|
| `accessKey` | `accessKey` | `String` |

### `s930`

`ru/gazprombank/android/mobilebank/s930.java` - class

| Field | JSON | Type |
|---|---|---|
| `data` | `data` | `g830` |
| `meta` | `meta` | `MetaChannelInfo` |

### `s9a0`

`ru/gazprombank/android/mobilebank/s9a0.java` - class

| Field | JSON | Type |
|---|---|---|
| `position` | `position` | `Integer` |
| `value` | `value` | `String` |
| `icon` | `icon` | `String` |
| `dependencies` | `dependencies` | `List<vaa0>` |

### `s9m`

`ru/gazprombank/android/mobilebank/s9m.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `name` | `name` | `String` |
| `category` | `category` | `String` |

### `S9pBxKxj8cTGi`

`ru/gazprombank/android/mobilebank/S9pBxKxj8cTGi.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `name` | `name` | `String` |

### `saa0`

`ru/gazprombank/android/mobilebank/saa0.java` - class

| Field | JSON | Type |
|---|---|---|
| `visible` | `visible` | `Boolean` |
| `isChips` | `isChips` | `Boolean` |
| `subtitle` | `subtitle` | `String` |
| `items` | `items` | `List<raa0>` |

### `sae0`

`ru/gazprombank/android/mobilebank/sae0.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `subtitle` | `subTitle` | `String` |
| `text` | `text` | `List<pbe0>` |

### `sbf0`

`ru/gazprombank/android/mobilebank/sbf0.java` - class

| Field | JSON | Type |
|---|---|---|
| `text` | `text` | `String` |
| `textStyle` | `textStyle` | `String` |
| `isCrossed` | `isCrossed` | `Boolean` |
| `isBig` | `isBig` | `Boolean` |

### `SbpFreeAvailable`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/SbpFreeAvailable.java` - class

| Field | JSON | Type |
|---|---|---|
| `extId` | `extId` | `String` |
| `maskedPan` | `maskedPan` | `String` |
| `message` | `messageFreeAvailable` | `String` |

### `sbx`

`ru/gazprombank/android/mobilebank/sbx.java` - class

| Field | JSON | Type |
|---|---|---|
| `number` | `number` | `int` |
| `monthNumber` | `monthNumber` | `int` |
| `year` | `year` | `int` |
| `amount` | `amount` | `zmkTOpLAyUM` |

### `scbpTdjv5c8pwzlDsiK`

`ru/gazprombank/android/mobilebank/scbpTdjv5c8pwzlDsiK.java` - class

| Field | JSON | Type |
|---|---|---|
| `servicesStandardBiometry` | `servicesStandardBiometry` | `UAyngAdaeJgnD` |
| `servicesDefault` | `servicesDefault` | `UAyngAdaeJgnD` |

### `ScenarioId`

`ru/gazprombank/mobile/bank/core_network/model/baseresponse/ScenarioId.java` - class

| Field | JSON | Type |
|---|---|---|
| `scenarioId` | `scenarioId` | `String` |

### `ScMQ6I564RIpc9tiIcJ`

`ru/gazprombank/android/mobilebank/ScMQ6I564RIpc9tiIcJ.java` - class

| Field | JSON | Type |
|---|---|---|
| `icon` | `icon` | `String` |
| `title` | `title` | `String` |
| `description` | `description` | `String` |

### `Screen`

`ru/gazprombank/mobile/bank/digital_ruble/feature_accept_docs/domain/data/response/Screen.java` - class

| Field | JSON | Type |
|---|---|---|
| `stage` | `stage` | `String` |
| `success` | `success` | `Boolean` |

### `ScreenLoadGroupElementModel`

`ru/gazprombank/mobile/bank/core_network/model/ScreenLoadGroupElementModel.java` - class

| Field | JSON | Type |
|---|---|---|
| `component` | `component` | `String` |
| `description` | `description` | `String` |
| `help` | `help` | `String` |
| `id` | `id` | `String` |
| `informer` | `informer` | `ElementInformer` |
| `label` | `label` | `String` |
| `placeholder` | `placeholder` | `String` |
| `specific` | `specific` | `ElementSpecific` |
| `style` | `style` | `ScreenLoadGroupElementStyleModel` |
| `type` | `type` | `String` |
| `value` | `value` | `String` |

### `ScreenLoadGroupElementStyleModel`

`ru/gazprombank/mobile/bank/core_network/model/ScreenLoadGroupElementStyleModel.java` - class

| Field | JSON | Type |
|---|---|---|
| `label` | `label` | `Style` |
| `size` | `size` | `String` |
| `value` | `value` | `Style` |

### `ScreenLoadGroupModel`

`ru/gazprombank/mobile/bank/core_network/model/ScreenLoadGroupModel.java` - class

| Field | JSON | Type |
|---|---|---|
| `component` | `component` | `String` |
| `description` | `description` | `String` |
| `elements` | `elements` | `List<ScreenLoadGroupElementModel>` |
| `id` | `id` | `String` |
| `required` | `required` | `Boolean` |
| `visible` | `visible` | `Boolean` |

### `ScreenLoadModel`

`ru/gazprombank/mobile/bank/core_network/model/ScreenLoadModel.java` - class

| Field | JSON | Type |
|---|---|---|
| `commands` | `commands` | `List<Command>` |
| `defCommandId` | `defCommandId` | `String` |
| `groups` | `groups` | `List<ScreenLoadGroupModel>` |
| `header` | `header` | `String` |
| `id` | `id` | `String` |

### `ScreenMessage`

`ru/gazprombank/mobile/bank/core_network/model/ScreenMessage.java` - class

| Field | JSON | Type |
|---|---|---|
| `elements` | `elements` | `List<MessageElement>` |

### `ScreenModel`

`ru/gazprombank/mobile/bank/core_network/model/ScreenModel.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `load` | `load` | `ScreenLoadModel` |
| `loads` | `loads` | `List<ScreenLoadModel>` |
| `message` | `message` | `ScreenMessage` |
| `orderId` | `orderId` | `String` |
| `stage` | `stage` | `String` |
| `success` | `success` | `Boolean` |

### `ScreenTypeResponse`

`ru/gazprombank/mobile/bank/feature_private_service_package/data/model/ScreenTypeResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `SCREEN` | `screen` | `enum` |
| `POPUP` | `popup` | `enum` |

### `sdi0`

`ru/gazprombank/android/mobilebank/sdi0.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `value` | `value` | `String` |

### `se`

`ru/gazprombank/android/mobilebank/se.java` - class

| Field | JSON | Type |
|---|---|---|
| `icon` | `icon` | `String` |
| `actionType` | `actionType` | `String` |
| `companyId` | `companyId` | `String` |
| `title` | `title` | `String` |
| `actionUrl` | `actionUrl` | `String` |

### `SearchEntryPointType`

`ru/gazprombank/mobile/bank/feature_app_search_data/data/model/serversearch/SearchEntryPointType.java` - class

| Field | JSON | Type |
|---|---|---|
| `HISTORY` | `HISTORY` | `enum` |
| `OTHER` | `OTHER` | `enum` |

### `SearchInitialResponse`

`ru/gazprombank/mobile/bank/feature_app_search_data/data/model/initial/SearchInitialResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `section` | `section` | `List<dn3Mz87n8Q1m9TgIWgDZ>` |
| `mascotStates` | `states` | `List<sJZAY15P3ZpovH6yaM>` |
| `latestSearch` | `latestSearch` | `List<Hxp7cgpylxLOkTXDOpqpVUo71>` |
| `tip` | `tip` | `giokf9pMDoMP61F5iAFcyUoihjCf` |
| `userGroup` | `userGroup` | `String` |

### `Section`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus/data/model/client_profit/ClientProfitResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `Type` |
| `groups` | `groups` | `List<Group>` |
| `rank` | `rank` | `int` |
| `title` | `title` | `String` |
| `description` | `description` | `String` |

### `sei0`

`ru/gazprombank/android/mobilebank/sei0.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `value` | `value` | `String` |

### `SelectedNative`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/SelectedNative.java` - class

| Field | JSON | Type |
|---|---|---|
| `agreementSbp` | `agreementSbp` | `AgreementSbp` |
| `amount` | `amount` | `Amount` |
| `brandName` | `payment.brand.name` | `ValueAndLabel` |
| `commissionInfo` | `commissionInfo` | `CommissionInfoData` |
| `confirmationSetupBanner` | `payment.replenishment.confirmation.banner` | `ConfirmationSetupBanner` |
| `currency` | `currency` | `ValueAndLabel` |
| `defaultBankLabel` | `defaultBankLabel` | `ValueAndVisible` |
| `defaultBankName` | `defaultBankName` | `ValueAndVisible` |
| `deleteDefaultBank` | `deleteDefaultBank` | `ValueAndVisible` |
| `documentType` | `subscription.documentType` | `SubscriptionDocumentType` |
| `entityName` | `payment.legal.entity.name` | `ValueAndLabel` |
| `errorCode` | `errorCode` | `Value` |
| `esiaOAuthUrl` | `EsiaOAuthUrl` | `Value` |
| `gpbByDefault` | `gpbByDefault` | `ValueAndVisible` |
| `header1` | `payment.sbp.header1` | `ValueAndVisible` |
| `headerAgreement` | `headerAgreement` | `Value` |
| `headerAgreement1` | `headerAgreement1` | `Value` |
| `headerAgreement2` | `headerAgreement2` | `Value` |
| `headerPayment` | `headerPayment` | `ValueAndLabel` |
| `infoCreditCardDescription` | `infoCreditCardDescription` | `Value` |
| `infoCreditCardTitle` | `infoCreditCardTitle` | `Value` |
| `inn` | `inn` | `ValueAndLabel` |
| `internalHeading1` | `payment.internal.heading1` | `Value` |
| `internalNote1` | `payment.internal.note1` | `Value` |
| `internalSettingsProducts` | `internalSettingsProducts` | `ExtId` |
| `kbk` | `payment.kbk` | `ValueAndLabel` |
| `kboRules` | `kboRules` | `ValueAndLabel` |
| `mcc` | `mcc` | `ValueAndLabel` |
| `me2meActiveBanks` | `me2meActiveBanks` | `SenderSbpBankList` |
| `me2meRecipientProductExtId` | `me2meRecipientProductExtId` | `ExtId` |
| `me2meSenderBanks` | `me2meSenderBanks` | `SenderSbpBankList` |
| `merchantAmount` | `merchantAmount` | `Value` |
| `merchantIcon` | `merchantIcon` | `DictionaryEntry` |
| `merchantName` | `merchantName` | `Value` |
| `noteAgreement` | `noteAgreement` | `Value` |
| `noteAgreement1` | `noteAgreement1` | `Value` |
| `noteAgreement2` | `noteAgreement2` | `Value` |
| `notePayment` | `notePayment` | `Value` |
| `oktmo` | `payment.oktmo` | `ValueAndLabel` |
| `orderAmount` | `orderAmount` | `Value` |
| `orderFuel` | `orderFuel` | `Value` |
| `orderFuelName` | `orderFuelName` | `Value` |
| `orderId` | `orderId` | `Value` |
| `orderPump` | `orderPump` | `Value` |
| `orderStation` | `orderStation` | `Value` |
| `orderValue` | `orderValue` | `Value` |
| `orgName` | `orgName` | `Value` |
| `parameters` | `parameters` | `List<Parameters>` |
| `parsedCurrentTickets` | `parsedCurrentTickets` | `List<ParsedCurrentTicket>` |
| `parsedTickets` | `parsedTickets` | `List<ParsedTicket>` |
| `payerBankAmount` | `payerBankAmount` | `Value` |
| `payerBanks` | `payerBanks` | `PayerBanks` |
| `payerIdMasked` | `payerIdMasked` | `Value` |
| `payerName` | `payerName` | `Value` |
| `payerPhoneContacts` | `payerPhoneContacts` | `PayerPhoneContacts` |
| `payerProductExtId` | `payment.payerProduct.extId` | `ExtId` |
| `payerTransferHistory` | `payerTransferHistory` | `PayerTransferHistory` |
| `paymentBasis` | `payment.basis` | `ValueAndLabel` |
| `paymentConversionRate` | `payment.conversionRate` | `Value` |
| `paymentCustomCode` | `payment.customs.code` | `ValueAndLabel` |
| `paymentDocumentDate` | `payment.document.date` | `ValueAndLabel` |
| `paymentDocumentNumber` | `payment.document.number` | `ValueAndLabel` |
| `paymentExecutionPeriod` | `paymentExecutionPeriod` | `Value` |
| `paymentMaxAmount` | `paymentMaxAmount` | `Value` |
| `paymentMinAmount` | `paymentMinAmount` | `Value` |
| `paymentMinMaxAmount` | `paymentMinMaxAmount` | `Value` |
| `paymentPriority` | `payment.priority` | `ValueAndLabel` |
| `paymentPurpose` | `paymentPurpose` | `ValueAndLabel` |
| `paymentRecipientAccount` | `paymentRecipientAccount` | `ValueAndLabel` |
| `paymentRedirectUrl` | `paymentRedirectUrl` | `Value` |
| `paymentSbpNote2` | `paymentSbpNote2` | `ValueAndVisible` |
| `paymentSbpNote3` | `paymentSbpNote3` | `ValueAndVisible` |
| `paymentType` | `paymentType` | `Value` |
| `paymentUin` | `payment.uin` | `ValueAndLabel` |
| `pdfViewer` | `pdfViewer.1` | `PdfViewer` |
| `personalAccount` | `subscription.personalAccount` | `SubscriptionValue` |
| `qrTurbo` | `qrTurbo` | `Boolean` |
| `recipientBank` | `payment.recipient.bank.name` | `DictionaryEntries` |
| `recipientBankAmount` | `payment.recipient.bank.amount` | `Value` |
| `recipientKpp` | `payment.recipient.kpp` | `ValueAndLabel` |
| `recipientOgrn` | `payment.recipient.ogrn` | `ValueAndLabel` |
| `recipientProductExtId` | `payment.recipientProduct.extId` | `ExtId` |
| `recipientProductExtIds` | `recipientProductExtIds` | `Map<String, ExtId>` |
| `sbpFreeAvailable` | `sbpFreeAvailable` | `SbpFreeAvailable` |
| `sbpProductExtId` | `sbpProductExtId` | `ExtId` |
| `serviceImage` | `service.image` | `Value` |
| `serviceInn` | `service.inn` | `Value` |
| `serviceKindCode` | `service.kindCode` | `Value` |
| `serviceName` | `service.name` | `Value` |
| `serviceScenarioId` | `service.scenarioId` | `Value` |
| `serviceTypeCode` | `service.typeCode` | `Value` |
| `sessionId` | `sessionId` | `Value` |
| `source` | `payment.limit.info` | `Source` |
| `subscriptionName` | `subscription.name` | `SubscriptionValue` |
| `subscriptionType` | `subscription.subscriptionType` | `Value` |
| `upcParameters` | `upcParameters` | `UpcParameters` |
| `webView` | `webView` | `Value` |
| `withDrawInfoTargetProductList` | `payment.withdrawInfoTargetProductList` | `WithdrawInfoTargetProductList` |
| `x2gBudgetField101` | `budget.field101` | `Value` |
| `x2gBudgetField104` | `budget.field104` | `Value` |
| `x2gBudgetField105` | `budget.field105` | `Value` |
| `x2gBudgetField106` | `budget.field106` | `Value` |
| `x2gBudgetField107` | `budget.field107` | `Value` |
| `x2gBudgetField108` | `budget.field108` | `Value` |
| `x2gBudgetField109` | `budget.field109` | `Value` |
| `x2gChargeAmount` | `charge.amount` | `Value` |
| `x2gChargeKpr` | `charge.kpr` | `Value` |
| `x2gChargePurpose` | `charge.purpose` | `Value` |
| `x2gChargeUin` | `charge.uin` | `Value` |
| `x2gPayeeAccountNumber` | `payee.accountNumber` | `Value` |
| `x2gPayeeBic` | `payee.bic` | `Value` |
| `x2gPayeeCorrBankAccount` | `payee.corrBankAccount` | `Value` |
| `x2gPayeeInn` | `payee.inn` | `Value` |
| `x2gPayeeKpp` | `payee.kpp` | `Value` |
| `x2gPayeeName` | `payee.name` | `Value` |
| `x2gPayerDocumentNumber` | `payer.documentNumber` | `Value` |
| `x2gPayerDocumentType` | `payer.documentType` | `Value` |
| `x2gPayerFullName` | `payer.fullName` | `Value` |
| `x2gPayerInn` | `payer.inn` | `Value` |

### `SelectedRequestData`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/request/SelectedRequestData.java` - class

| Field | JSON | Type |
|---|---|---|
| `clientContext` | `clientContext` | `ClientContext` |
| `id` | `id` | `String` |
| `operation` | `operation` | `Operation` |

### `SelectedResponseData`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/SelectedResponseData.java` - class

| Field | JSON | Type |
|---|---|---|
| `native` | `native` | `SelectedNative` |
| `scenarioId` | `scenarioId` | `String` |
| `screen` | `screen` | `ScreenModel` |

### `Selection`

`okhttp3/internal/connection/RouteSelector.java` - class

| Field | JSON | Type |
|---|---|---|
| `nextRouteIndex` | `nextRouteIndex` | `int` |
| `routes` | `routes` | `List<Route>` |

### `SelectionType`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus/data/model/conditions/ConsentResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `USER_SELECTABLE` | `userSelectable` | `enum` |
| `INCLUDED` | `included` | `enum` |

### `SenderSbpBank`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/SenderSbpBank.java` - class

| Field | JSON | Type |
|---|---|---|
| `bankName` | `label` | `String` |
| `bankSbpId` | `id` | `String` |
| `icon` | `icon` | `String` |

### `SenderSbpBankList`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/SenderSbpBankList.java` - class

| Field | JSON | Type |
|---|---|---|
| `entries` | `subElements` | `List<SenderSbpBank>` |

### `ServiceAction`

`ru/gazprombank/mobile/bank/feature_storefront/product/data/model/ServiceAction.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `ActionType` |
| `callType` | `callType` | `CallType` |
| `target` | `target` | `String` |
| `targetParameters` | `targetParameters` | `List<i6e0>` |

### `ServiceActionDto`

`ru/gazprombank/mobile/bank/feature_mortgage_services/data/model/ServiceActionDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `SEND_DOCS` | `sendDocuments` | `enum` |
| `OFFICE` | `registrationOffice` | `enum` |

### `ServiceBanner`

`ru/gazprombank/mobile/bank/feature_storefront/product/data/model/ServiceBanner.java` - class

| Field | JSON | Type |
|---|---|---|
| `uuid` | `uuid` | `String` |
| `descriptionStyle` | `descriptionStyle` | `String` |
| `description` | `description` | `String` |
| `titleStyle` | `titleStyle` | `String` |
| `title` | `title` | `String` |
| `productCode` | `productCode` | `String` |
| `label` | `label` | `CrUrKONv14urtbMVhC` |
| `bannerImage` | `bannerImage` | `String` |
| `action` | `action` | `ServiceAction` |
| `backgroundStyle` | `backgroundStyle` | `String` |
| `bannerType` | `bannerType` | `ServiceBannerType` |
| `imagePosition` | `imagePosition` | `ServiceImagePositionType` |

### `ServiceBannerType`

`ru/gazprombank/mobile/bank/feature_storefront/product/data/model/ServiceBanner.java` - class

| Field | JSON | Type |
|---|---|---|
| `FULL_WIDTH` | `serviceFullwidth` | `enum` |
| `NORMAL` | `serviceNormal` | `enum` |

### `ServiceDescriptionItemTypeDto`

`ru/gazprombank/mobile/bank/feature_mortgage_services/data/model/ServiceDescriptionItemTypeDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `BULLET` | `bullet` | `enum` |
| `TEXT` | `text` | `enum` |
| `CELL` | `cell` | `enum` |

### `ServiceImagePositionType`

`ru/gazprombank/mobile/bank/feature_storefront/product/data/model/ServiceBanner.java` - class

| Field | JSON | Type |
|---|---|---|
| `CENTER` | `CENTER` | `enum` |
| `RIGHT` | `RIGHT` | `enum` |

### `ServiceMessage`

`ru/gazprombank/mobile/digital_ruble/core/data/model/DigitalRubleInfoResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `description` | `description` | `String` |
| `operationRestrictions` | `operationRestrictions` | `List<String>` |
| `title` | `title` | `String` |
| `type` | `type` | `String` |

### `Settings`

`okhttp3/internal/http2/Settings.java` - class

| Field | JSON | Type |
|---|---|---|
| `set` | `set` | `int` |
| `values` | `values` | `int[]` |

### `sf9`

`ru/gazprombank/android/mobilebank/sf9.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `link` | `link` | `String` |

### `sfs`

`ru/gazprombank/android/mobilebank/sfs.java` - class

| Field | JSON | Type |
|---|---|---|
| `businessKey` | `businessKey` | `long` |
| `commissionProducts` | `commissionProducts` | `List<gfs>` |

### `sg70`

`ru/gazprombank/android/mobilebank/sg70.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `products` | `products` | `List<ud00>` |

### `sg9`

`ru/gazprombank/android/mobilebank/sg9.java` - class

| Field | JSON | Type |
|---|---|---|
| `userToken` | `userToken` | `String` |

### `sgh0`

`ru/gazprombank/android/mobilebank/sgh0.java` - class

| Field | JSON | Type |
|---|---|---|
| `media` | `media` | `tgh0` |

### `sgr`

`ru/gazprombank/android/mobilebank/sgr.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |

### `sh20`

`ru/gazprombank/android/mobilebank/sh20.java` - class

| Field | JSON | Type |
|---|---|---|
| `image` | `image` | `String` |
| `calculator` | `calculator` | `CrUrKONv14urtbMVhC` |
| `faq` | `faq` | `Hxp7cgpylxLOkTXDOpqpVUo71` |
| `serviceAdvantages` | `serviceAdvantages` | `List<sJZAY15P3ZpovH6yaM>` |
| `disclaimer` | `disclaimer` | `String` |
| `title` | `title` | `String` |
| `subtitle` | `subtitle` | `String` |
| `actionName` | `actionName` | `String` |

### `ShapeType`

`ru/gazprombank/mobile/bank/feature_storefront/product/data/model/BannerLabel.java` - class

| Field | JSON | Type |
|---|---|---|
| `FILLED` | `FILLED` | `enum` |
| `BORDER` | `BORDER` | `enum` |

### `sIDjhQ3LGVrk7LvrTVJAUYOfNx`

`ru/gazprombank/android/mobilebank/sIDjhQ3LGVrk7LvrTVJAUYOfNx.java` - class

| Field | JSON | Type |
|---|---|---|
| `link` | `linkForConciergeApp` | `String` |

### `SignAdvice`

`ru/gazprombank/mobile/bank/core_network/model/baseresponse/SignAdvice.java` - class

| Field | JSON | Type |
|---|---|---|
| `action` | `action` | `String` |
| `idTransaction` | `idTransaction` | `String` |
| `signCodeRequest` | `signCodeRequest` | `String` |
| `signService` | `signService` | `String` |
| `url` | `url` | `String` |

### `sin`

`ru/gazprombank/android/mobilebank/sin.java` - class

| Field | JSON | Type |
|---|---|---|
| `filter` | `filter` | `Hxp7cgpylxLOkTXDOpqpVUo71` |
| `isCache` | `isCache` | `Boolean` |

### `SIWP6DPbL0A`

`ru/gazprombank/android/mobilebank/SIWP6DPbL0A.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `name` | `name` | `String` |

### `Size`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus/data/model/dynamic_content/DynamicContentResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `M` | `M` | `enum` |
| `L` | `L` | `enum` |

### `Sj2Y6B6ihFF28F0`

`ru/gazprombank/android/mobilebank/Sj2Y6B6ihFF28F0.java` - class

| Field | JSON | Type |
|---|---|---|
| `path` | `path` | `String` |
| `code` | `code` | `String` |

### `sjf`

`ru/gazprombank/android/mobilebank/sjf.java` - class

| Field | JSON | Type |
|---|---|---|
| `termDay` | `termDay` | `Integer` |
| `coefficient` | `coefficient` | `BigDecimal` |

### `sjx`

`ru/gazprombank/android/mobilebank/sjx.java` - class

| Field | JSON | Type |
|---|---|---|
| `amount` | `totalAmount` | `zmkTOpLAyUM` |
| `headerName` | `headerName` | `String` |

### `sJZAY15P3ZpovH6yaM`

`ru/gazprombank/android/mobilebank/rw6.java` - class

| Field | JSON | Type |
|---|---|---|
| `numCode` | `numCode` | `String` |
| `charCode` | `charCode` | `String` |
| `amount` | `amount` | `String` |

### `sk10`

`ru/gazprombank/android/mobilebank/sk10.java` - class

| Field | JSON | Type |
|---|---|---|
| `platform` | `platform` | `List<vk10>` |

### `Sl1KEdlFNW`

`ru/gazprombank/android/mobilebank/Sl1KEdlFNW.java` - class

| Field | JSON | Type |
|---|---|---|
| `items` | `items` | `List<atfu2svPwCyf366My44yCeKLfE5z>` |

### `SL8c6F1dGT9PZ34tkmcjWZx2uCF2`

`ru/gazprombank/android/mobilebank/SL8c6F1dGT9PZ34tkmcjWZx2uCF2.java` - class

| Field | JSON | Type |
|---|---|---|
| `deviceId` | `deviceId` | `String` |
| `fingerprint` | `fingerprint` | `String` |

### `SLXkhPxAU4zb`

`ru/gazprombank/android/mobilebank/SLXkhPxAU4zb.java` - class

| Field | JSON | Type |
|---|---|---|
| `promotionId` | `promotionId` | `String` |

### `sm2`

`ru/gazprombank/android/mobilebank/sm2.java` - class

| Field | JSON | Type |
|---|---|---|
| `orderId` | `orderId` | `String` |
| `values` | `values` | `List<sp2>` |
| `state` | `state` | `rp2` |
| `relationOrderId` | `relationOrderId` | `String` |
| `order4client` | `order4client` | `String` |
| `date` | `date` | `Long` |

### `smf`

`ru/gazprombank/android/mobilebank/smf.java` - class

| Field | JSON | Type |
|---|---|---|
| `contracts` | `contracts` | `List<CrUrKONv14urtbMVhC>` |

### `sn0`

`ru/gazprombank/android/mobilebank/sn0.java` - class

| Field | JSON | Type |
|---|---|---|
| `fingerprint` | `fingerprint` | `String` |

### `snm`

`ru/gazprombank/android/mobilebank/snm.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `steps` | `steps` | `List<vnm>` |

### `snT1ZaurOEWG`

`ru/gazprombank/android/mobilebank/snT1ZaurOEWG.java` - class

| Field | JSON | Type |
|---|---|---|
| `offerOptionId` | `offerOptionId` | `String` |
| `description` | `description` | `String` |
| `rateTitle` | `rateTitle` | `String` |
| `options` | `options` | `List<hfs>` |
| `payments` | `payments` | `gov` |
| `currentTerm` | `currentTerm` | `int` |
| `code` | `code` | `String` |
| `discount` | `discount` | `g2` |
| `isShowAgreement` | `isShowAgreement` | `boolean` |
| `totalCreditCost` | `totalCreditCost` | `String` |
| `pskAndRateTitle` | `pskAndRateTitle` | `String` |
| `highlightTitle` | `highlightTitle` | `String` |
| `title` | `title` | `String` |
| `currentAmount` | `currentAmount` | `double` |

### `SNz6QSl5U1NiHtpWQoiKYG66kEFT`

`ru/gazprombank/android/mobilebank/SNz6QSl5U1NiHtpWQoiKYG66kEFT.java` - class

| Field | JSON | Type |
|---|---|---|
| `sheetTitle` | `title` | `String` |
| `options` | `options` | `List<String>` |

### `SOTemplateInfoRequest`

`ru/gazprombank/mobile/bank/digital_ruble/feature_operation_suspension/data/model/SOTemplateInfoRequest.java` - class

| Field | JSON | Type |
|---|---|---|
| `operationId` | `operationId` | `String` |

### `SOTemplateInfoResponse`

`ru/gazprombank/mobile/bank/digital_ruble/feature_operation_suspension/data/model/SOTemplateInfoResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `operationType` | `operationType` | `String` |
| `operationDetails` | `operationDetails` | `OperationDetails` |
| `templateOperationId` | `templateOperationId` | `String` |
| `templateStatus` | `templateStatus` | `String` |
| `templateExpirationDate` | `templateExpirationDate` | `String` |

### `Source`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/Source.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |

### `sp2`

`ru/gazprombank/android/mobilebank/sp2.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `value` | `value` | `String` |

### `SpecialInformerButton`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/SpecialInformerButton.java` - class

| Field | JSON | Type |
|---|---|---|
| `link` | `link` | `String` |
| `text` | `text` | `String` |

### `SpecialInformerEntry`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/SpecialInformerEntry.java` - class

| Field | JSON | Type |
|---|---|---|
| `bgColor` | `bgcolor` | `String` |
| `button` | `button` | `SpecialInformerButton` |
| `text` | `text` | `String` |

### `Specific`

`ru/gazprombank/mobile/bank/core_network/model/Specific.java` - class

| Field | JSON | Type |
|---|---|---|
| `finish` | `finish` | `Finish` |
| `screenLoadId` | `screenLoadId` | `String` |

### `SPyRhu6r9lu3mmh1oT`

`ru/gazprombank/android/mobilebank/SPyRhu6r9lu3mmh1oT.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `actionButton` | `actionButton` | `ivyiyJSRR6B` |
| `background` | `background` | `String` |
| `icon` | `icon` | `String` |
| `tagMain` | `tagMain` | `n3e0` |

### `SQLiteConnection`

`net/zetetic/database/sqlcipher/SQLiteConnection.java` - class

| Field | JSON | Type |
|---|---|---|
| `mCancellationSignalAttachCount` | `mCancellationSignalAttachCount` | `int` |
| `mCloseGuard` | `mCloseGuard` | `CloseGuard` |
| `mConfiguration` | `mConfiguration` | `SQLiteDatabaseConfiguration` |
| `mConnectionId` | `mConnectionId` | `int` |
| `mConnectionPtr` | `mConnectionPtr` | `long` |
| `mIsPrimaryConnection` | `mIsPrimaryConnection` | `boolean` |
| `mIsReadOnlyConnection` | `mIsReadOnlyConnection` | `boolean` |
| `mOnlyAllowReadOnlyOperations` | `mOnlyAllowReadOnlyOperations` | `boolean` |
| `mPool` | `mPool` | `SQLiteConnectionPool` |
| `mPreparedStatementCache` | `mPreparedStatementCache` | `PreparedStatementCache` |
| `mPreparedStatementPool` | `mPreparedStatementPool` | `PreparedStatement` |
| `mRecentOperations` | `mRecentOperations` | `OperationLog` |

### `SQLiteConnectionPool`

`net/zetetic/database/sqlcipher/SQLiteConnectionPool.java` - class

| Field | JSON | Type |
|---|---|---|
| `RMguRqNcFIFW8xGuzwHjT` | `RMguRqNcFIFW8xGuzwHjT` | `int` |
| `UNtp2X3svMt5lAD4TA32jfbgHI` | `UNtp2X3svMt5lAD4TA32jfbgHI` | `SQLiteConnection` |
| `b361C0p1VEb5LWXNV6` | `b361C0p1VEb5LWXNV6` | `int` |
| `bVqFXmGjVChySVGjDB0QK9r` | `bVqFXmGjVChySVGjDB0QK9r` | `SQLiteDatabaseConfiguration` |
| `ejpF0RvISsBW6hIW3JXsF4i` | `ejpF0RvISsBW6hIW3JXsF4i` | `ConnectionWaiter` |
| `geB3YnywQjw9RmvXEl2fty3` | `geB3YnywQjw9RmvXEl2fty3` | `boolean` |
| `wFnJSHywCxTLoD8i` | `wFnJSHywCxTLoD8i` | `ConnectionWaiter` |
| `WohoZ2NO2zKwlGH9E` | `WohoZ2NO2zKwlGH9E` | `CloseGuard` |
| `bG9EqcSexTEMreYX` | `bG9EqcSexTEMreYX` | `Object` |
| `R4e5HTIpodKuIB56p8nDL0is6` | `R4e5HTIpodKuIB56p8nDL0is6` | `AtomicBoolean` |
| `FKutGtPDOjhejSqeJixa4HcsWbf` | `FKutGtPDOjhejSqeJixa4HcsWbf` | `ArrayList<SQLiteConnection>` |
| `Eu0lN1bN36B7` | `Eu0lN1bN36B7` | `WeakHashMap<SQLiteConnection, AcquiredConnectionStatus>` |

### `SQLiteCustomFunction`

`net/zetetic/database/sqlcipher/SQLiteCustomFunction.java` - class

| Field | JSON | Type |
|---|---|---|
| `KIELmLjdw4IC9` | `KIELmLjdw4IC9` | `SQLiteDatabase.CustomFunction` |
| `name` | `name` | `String` |
| `numArgs` | `numArgs` | `int` |

### `SQLiteDatabase`

`net/zetetic/database/sqlcipher/SQLiteDatabase.java` - class

| Field | JSON | Type |
|---|---|---|
| `mConfigurationLocked` | `mConfigurationLocked` | `SQLiteDatabaseConfiguration` |
| `mConnectionPoolLocked` | `mConnectionPoolLocked` | `SQLiteConnectionPool` |
| `mCursorFactory` | `mCursorFactory` | `CursorFactory` |
| `mErrorHandler` | `mErrorHandler` | `DatabaseErrorHandler` |
| `mHasAttachedDbsLocked` | `mHasAttachedDbsLocked` | `boolean` |
| `mLock` | `mLock` | `Object` |
| `mCloseGuardLocked` | `mCloseGuardLocked` | `CloseGuard` |

### `SQLiteDatabaseConfiguration`

`net/zetetic/database/sqlcipher/SQLiteDatabaseConfiguration.java` - class

| Field | JSON | Type |
|---|---|---|
| `KIELmLjdw4IC9` | `KIELmLjdw4IC9` | `String` |
| `MBpqWUR4XW219NL` | `MBpqWUR4XW219NL` | `SQLiteDatabaseHook` |
| `P28Ui5MTHrXDunsxSNDaQxLK24` | `P28Ui5MTHrXDunsxSNDaQxLK24` | `byte[]` |
| `Q7v3h2ThOB67pGmE` | `Q7v3h2ThOB67pGmE` | `boolean` |
| `SrMsnOxHca8p4` | `SrMsnOxHca8p4` | `Locale` |
| `WEertYapMPULr22HJleUSwV2hI` | `WEertYapMPULr22HJleUSwV2hI` | `String` |
| `maEDHX7enCAth8SVpY7H8uG2` | `maEDHX7enCAth8SVpY7H8uG2` | `ArrayList<SQLiteCustomFunction>` |
| `vtAOKw6oZCCLCnpCXjK` | `vtAOKw6oZCCLCnpCXjK` | `int` |
| `y1MILgyczU8Mgnj8Qa62hCIyx` | `y1MILgyczU8Mgnj8Qa62hCIyx` | `int` |

### `SQLiteDatabaseHook`

`net/zetetic/database/sqlcipher/SQLiteDatabaseHook.java` - interface

| Field | JSON | Type |
|---|---|---|

### `SQsOfJxizDPC`

`ru/gazprombank/android/mobilebank/SQsOfJxizDPC.java` - class

| Field | JSON | Type |
|---|---|---|
| `address` | `address` | `String` |
| `fiasCode` | `fiasCode` | `String` |
| `scenarioId` | `scenarioId` | `String` |

### `sRccWHqspXdjruSLCfpQvuL`

`ru/gazprombank/android/mobilebank/sRccWHqspXdjruSLCfpQvuL.java` - class

| Field | JSON | Type |
|---|---|---|
| `orderId` | `orderId` | `String` |
| `orderForClient` | `order4client` | `String` |

### `SslConfig`

`ru/bgs/pcm/http/SslConfig.java` - class

| Field | JSON | Type |
|---|---|---|
| `keyStore` | `keyStore` | `KeyStore` |
| `isVerifyHostName` | `isVerifyHostName` | `boolean` |
| `pins` | `pins` | `Set<C2674a0>` |
| `tlsConnSpecs` | `tlsConnSpecs` | `List<TlsConnSpec>` |
| `trustManager` | `trustManager` | `X509TrustManager` |

### `Status`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus/data/model/client_profit/ClientProfitResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `ACTIVE` | `ACTIVE` | `enum` |
| `INACTIVE` | `inactive` | `enum` |
| `IN_PROGRESS` | `inProgress` | `enum` |
| `CALCULATED` | `calculated` | `enum` |

### `StatusDetailed`

`ru/gazprombank/mobile/bank/feature_private_service_package/data/model/PrivilegesInfoResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `ACTIVE` | `ACTIVE` | `enum` |
| `INACTIVE` | `inactive` | `enum` |
| `SUSPENDED` | `suspended` | `enum` |
| `EXPIRING` | `expiring` | `enum` |

### `StatusScreen`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus/data/model/dynamic_content/DynamicContentResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `tariffCodes` | `tariffCodes` | `List<String>` |
| `confirmButtonText` | `confirmButtonText` | `String` |
| `description` | `description` | `String` |
| `title` | `title` | `String` |
| `optionCodes` | `optionCodes` | `List<String>` |
| `type` | `type` | `Type` |
| `imageMb` | `imageMb` | `String` |

### `StatusText`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/StatusText.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `help` | `help` | `String` |
| `iconExtra` | `iconExtra` | `String` |
| `label` | `label` | `String` |
| `placeholder` | `placeholder` | `String` |
| `text` | `text` | `String` |

### `Step`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus/data/model/landing_page/CrmStepResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `position` | `position` | `int` |
| `titleColor` | `titleColor` | `String` |
| `subtitle` | `subtitle` | `String` |
| `subtitleColor` | `subtitleColor` | `String` |

### `stk`

`ru/gazprombank/android/mobilebank/stk.java` - class

| Field | JSON | Type |
|---|---|---|
| `ne` | `ne` | `imh` |
| `sw` | `sw` | `imh` |

### `stm`

`ru/gazprombank/android/mobilebank/stm.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `description` | `description` | `List<String>` |
| `locationLink` | `locationLink` | `String` |
| `location` | `location` | `String` |

### `Stop`

`com/yandex/mapkit/transport/masstransit/Stop.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `id__is_initialized` | `id__is_initialized` | `boolean` |
| `name` | `name` | `String` |
| `name__is_initialized` | `name__is_initialized` | `boolean` |
| `nativeObject` | `nativeObject` | `NativeObject` |

### `StreamTimeout`

`okhttp3/internal/http2/Http2Stream.java` - class

| Field | JSON | Type |
|---|---|---|

### `Strictness`

`com/google/gson/Strictness.java` - enum

| Field | JSON | Type |
|---|---|---|
| `LENIENT` | `LENIENT` | `enum` |
| `LEGACY_STRICT` | `LEGACY_STRICT` | `enum` |

### `Style`

`ru/gazprombank/mobile/bank/core_network/model/ScreenLoadGroupElementStyleModel.java` - class

| Field | JSON | Type |
|---|---|---|
| `color` | `color` | `String` |
| `typography` | `typography` | `String` |

### `SubscriptionDocumentType`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/SubscriptionDocumentType.java` - class

| Field | JSON | Type |
|---|---|---|
| `dictionaryEntries` | `dictionaryEntries` | `List<DictionaryEntry>` |

### `SubscriptionValue`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/SubscriptionValue.java` - class

| Field | JSON | Type |
|---|---|---|
| `keyboard` | `keyboard` | `String` |
| `maxLength` | `maxLength` | `Integer` |
| `minLength` | `minLength` | `Integer` |
| `placeholder` | `placeholder` | `String` |
| `value` | `value` | `String` |

### `suTLKXb8Hr6iFCbrcabG39h`

`ru/gazprombank/android/mobilebank/suTLKXb8Hr6iFCbrcabG39h.java` - class

| Field | JSON | Type |
|---|---|---|
| `requiredApi` | `requiredApi` | `String` |

### `svz`

`ru/gazprombank/android/mobilebank/svz.java` - class

| Field | JSON | Type |
|---|---|---|
| `officeCode` | `officeCode` | `String` |
| `visitService` | `visitService` | `String` |
| `startInterval` | `startInterval` | `String` |
| `endInterval` | `endInterval` | `String` |

### `sw60`

`ru/gazprombank/android/mobilebank/sw60.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `title` | `title` | `String` |
| `description` | `description` | `String` |
| `popup` | `popup` | `ww60` |

### `sw9`

`ru/gazprombank/android/mobilebank/sw9.java` - class

| Field | JSON | Type |
|---|---|---|
| `filter` | `filter` | `CrUrKONv14urtbMVhC` |

### `swAkV4Yrb9zTbxi`

`ru/gazprombank/android/mobilebank/swAkV4Yrb9zTbxi.java` - class

| Field | JSON | Type |
|---|---|---|
| `icon` | `icon` | `String` |
| `subtitle` | `subtitle` | `tTzQSLHAywZ0JA6qBblVB` |
| `title` | `title` | `tTzQSLHAywZ0JA6qBblVB` |

### `sxb0`

`ru/gazprombank/android/mobilebank/sxb0.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |

### `sxe7fksi5VxtRc`

`ru/gazprombank/android/mobilebank/sxe7fksi5VxtRc.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `isActual` | `isActual` | `boolean` |
| `revokeDate` | `revokeDate` | `String` |
| `mnemonics` | `mnemonics` | `String` |
| `startDate` | `agreementStartDate` | `String` |
| `endDate` | `agreementEndDate` | `String` |

### `sxm`

`ru/gazprombank/android/mobilebank/sxm.java` - class

| Field | JSON | Type |
|---|---|---|
| `requestId` | `requestId` | `String` |
| `status` | `status` | `String` |

### `sy6`

`ru/gazprombank/android/mobilebank/sy6.java` - class

| Field | JSON | Type |
|---|---|---|
| `scenarioId` | `scenarioId` | `String` |
| `items` | `items` | `List<dy6>` |
| `mcRequisites` | `mcRequisites` | `String` |
| `productTypes` | `productTypes` | `List<fy6>` |

### `syr`

`ru/gazprombank/android/mobilebank/syr.java` - class

| Field | JSON | Type |
|---|---|---|
| `operation` | `operation` | `tyr` |
| `screen` | `screen` | `ScreenModel` |

### `sz6`

`ru/gazprombank/android/mobilebank/sz6.java` - class

| Field | JSON | Type |
|---|---|---|
| `level` | `level` | `String` |
| `code` | `code` | `String` |
| `name` | `name` | `String` |
| `scenarios` | `objValues` | `List<oz6>` |

### `sz70`

`ru/gazprombank/android/mobilebank/sz70.java` - class

| Field | JSON | Type |
|---|---|---|
| `settings` | `settings` | `x180` |
| `filters` | `filters` | `List<tz70>` |
| `paginate` | `paginate` | `uz70` |

### `szd0`

`ru/gazprombank/android/mobilebank/szd0.java` - class

| Field | JSON | Type |
|---|---|---|
| `name` | `name` | `String` |
| `image` | `image` | `String` |
| `tab` | `tab` | `String` |

### `T`

`ru/bgs/pcm/T.java` - interface

| Field | JSON | Type |
|---|---|---|

### `t07`

`ru/gazprombank/android/mobilebank/t07.java` - class

| Field | JSON | Type |
|---|---|---|
| `clientVersion` | `clientVersion` | `String` |
| `code` | `code` | `String` |
| `scenarioId` | `scenarioId` | `String` |

### `t15`

`ru/gazprombank/android/mobilebank/t15.java` - class

| Field | JSON | Type |
|---|---|---|
| `dateFrom` | `dateFrom` | `String` |
| `dateTo` | `dateTo` | `String` |
| `orderStatus` | `orderStatus` | `List<String>` |

### `t1n`

`ru/gazprombank/android/mobilebank/t1n.java` - class

| Field | JSON | Type |
|---|---|---|
| `insuranceNumber` | `insuranceNumber` | `String` |
| `endDate` | `endDate` | `String` |

### `t3h0`

`ru/gazprombank/android/mobilebank/t3h0.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `name` | `name` | `String` |

### `T3Jrd6bAEYPYAu66Wjcg9EDofvDL`

`ru/gazprombank/android/mobilebank/T3Jrd6bAEYPYAu66Wjcg9EDofvDL.java` - class

| Field | JSON | Type |
|---|---|---|
| `operation` | `operation` | `CrUrKONv14urtbMVhC` |

### `t3n`

`ru/gazprombank/android/mobilebank/t3n.java` - class

| Field | JSON | Type |
|---|---|---|
| `name` | `name` | `String` |
| `code` | `code` | `String` |

### `t4g`

`ru/gazprombank/android/mobilebank/t4g.java` - class

| Field | JSON | Type |
|---|---|---|
| `uuid` | `uuid` | `String` |
| `introslides` | `introslides` | `f7g` |
| `action` | `action` | `IntroSlidesAction` |
| `title` | `title` | `String` |
| `titleStyle` | `titleStyle` | `String` |
| `backgroundStyle` | `backgroundStyle` | `String` |

### `t4z`

`ru/gazprombank/android/mobilebank/t4z.java` - class

| Field | JSON | Type |
|---|---|---|
| `operation` | `operation` | `CrUrKONv14urtbMVhC` |

### `t5i0`

`ru/gazprombank/android/mobilebank/t5i0.java` - class

| Field | JSON | Type |
|---|---|---|
| `userSettings` | `userSettings` | `List<xsd0>` |
| `timestamp` | `timeStamp` | `Long` |

### `t6a0`

`ru/gazprombank/android/mobilebank/t6a0.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `icon` | `icon` | `String` |
| `typeComponent` | `typeComponent` | `String` |
| `isVisible` | `visible` | `Boolean` |
| `isDisabled` | `isDisabled` | `Boolean` |
| `alias` | `alias` | `String` |
| `parentId` | `parentId` | `String` |
| `description` | `description` | `String` |
| `params` | `params` | `u6a0` |
| `colorScheme` | `colorScheme` | `o6a0` |
| `operation` | `operation` | `pgr` |
| `order` | `order` | `String` |
| `label` | `label` | `String` |

### `t6f0`

`ru/gazprombank/android/mobilebank/t6f0.java` - class

| Field | JSON | Type |
|---|---|---|
| `tile` | `tile` | `stk` |
| `atms` | `atms` | `List<OKfgGXFnTyxhLV7RlakJ>` |

### `t930`

`ru/gazprombank/android/mobilebank/t930.java` - class

| Field | JSON | Type |
|---|---|---|
| `scenarios` | `scenarios` | `List<v930>` |
| `qrTurbo` | `qrTurbo` | `qf30` |
| `operation` | `operation` | `i930` |
| `code` | `code` | `String` |
| `message` | `message` | `String` |
| `request` | `request` | `u930` |

### `t9a0`

`ru/gazprombank/android/mobilebank/t9a0.java` - class

| Field | JSON | Type |
|---|---|---|
| `position` | `position` | `Integer` |
| `title` | `title` | `String` |
| `subtitle` | `subtitle` | `String` |
| `value` | `value` | `Boolean` |

### `ta10`

`ru/gazprombank/android/mobilebank/ta10.java` - class

| Field | JSON | Type |
|---|---|---|
| `offerId` | `offerId` | `String` |
| `offer` | `offer` | `AqYl5yfCOJq5Lnak6VT` |
| `contactId` | `contactId` | `String` |
| `code` | `code` | `String` |
| `preapprovedId` | `preapprovedId` | `String` |
| `scenarioId` | `scenarioId` | `String` |
| `offerUrl` | `offerUrl` | `String` |

### `taa0`

`ru/gazprombank/android/mobilebank/taa0.java` - class

| Field | JSON | Type |
|---|---|---|
| `position` | `position` | `Integer` |
| `enable` | `enable` | `Boolean` |
| `optionCode` | `optionCode` | `String` |
| `profitToggleOff` | `profitToggleOff` | `String` |
| `profitToggleOn` | `profitToggleOn` | `String` |
| `code` | `code` | `String` |
| `title` | `title` | `String` |
| `tag` | `tag` | `uaa0` |
| `value` | `value` | `Boolean` |
| `privilegeScenario` | `privilegeScenario` | `String` |
| `linkText` | `linkText` | `String` |
| `subtitle` | `subtitle` | `String` |
| `alias` | `alias` | `String` |

### `TabXr359pQlD`

`ru/gazprombank/android/mobilebank/TabXr359pQlD.java` - class

| Field | JSON | Type |
|---|---|---|
| `bank` | `bank` | `MWe5syUR75FelDITyOU9uG9yJDds` |
| `exchangeRates` | `exchangeRates` | `List<a04>` |

### `tae0`

`ru/gazprombank/android/mobilebank/tae0.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `List<sae0>` |
| `payPeriod` | `payPeriod` | `List<gbe0>` |

### `Tag`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus/data/model/client_profit/ClientProfitResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `icon` | `icon` | `String` |
| `helpScreen` | `helpScreen` | `HelpScreen` |

### `TagResponse`

`ru/gazprombank/mobile/bank/feature_currency_issue/data/model/TagResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `text` | `text` | `String` |

### `TapeItemActionModel`

`ru/gazprombank/mobile/bank/featureslides/data/model/TapeItemActionModel.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `ActionType` |
| `button` | `button` | `Button` |
| `targetParameters` | `targetParameters` | `List<CrUrKONv14urtbMVhC>` |
| `title` | `title` | `String` |
| `callType` | `callType` | `CallType` |
| `target` | `target` | `String` |

### `Tariff`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus/data/model/cashback_pref_codes/CashbackPrefCodesResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `subCode` | `subCode` | `String` |
| `prefCodes` | `prefCodes` | `List<String>` |

### `TariffDiscountResponse`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus/data/model/conditions/TariffDiscountResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `discountType` | `DiscountType` |
| `discountPercent` | `discountPercent` | `Integer` |
| `discountCode` | `discountCode` | `String` |
| `tariffState` | `tariffState` | `TariffState` |
| `tariffCode` | `tariffCode` | `String` |
| `name` | `name` | `String` |
| `fixedDiscount` | `fixedDiscount` | `Integer` |
| `imageLink` | `imageLinkMb` | `String` |
| `totalCostPeriod` | `totalCostPeriod` | `String` |
| `description` | `description` | `String` |
| `duration` | `duration` | `int` |

### `TariffInfoResponse`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus_base/data/model/TariffInfoResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `consents` | `consents` | `List<IvzMHraN3yyumo6Crqc>` |
| `tariffs` | `tariffs` | `List<TariffResponse>` |
| `isOnboardingMassAvailable` | `isOnboardingMassAvailable` | `boolean` |
| `exGratias` | `exGratia` | `List<ExGratia>` |

### `TariffPreferencesResponse`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus/data/model/conditions/TariffPreferencesResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `iconLink` | `iconLink` | `String` |
| `bottomSheet` | `bottomsheet` | `CrUrKONv14urtbMVhC` |
| `imageLink` | `imageLink` | `String` |
| `textCrossOut` | `textCrossOut` | `String` |
| `text` | `text` | `String` |
| `type` | `type` | `Type` |
| `isPremium` | `isPremium` | `Boolean` |
| `currency` | `currency` | `String` |
| `maxCount` | `maxCount` | `String` |
| `leftCount` | `leftCount` | `String` |
| `name` | `name` | `String` |
| `description` | `description` | `String` |

### `TariffResponse`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus_base/data/model/TariffResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `paymentType` | `paymentType` | `PaymentType` |
| `endDateWithCategory` | `endDateWithCategory` | `String` |
| `options` | `options` | `List<Hxp7cgpylxLOkTXDOpqpVUo71>` |
| `endDate` | `endDate` | `String` |
| `startDate` | `startDate` | `String` |
| `subName` | `subName` | `String` |
| `fundingLevel` | `fundingLevel` | `String` |
| `subCode` | `subCode` | `String` |
| `nextPeriod` | `nextPeriod` | `CrUrKONv14urtbMVhC` |
| `isActive` | `isActive` | `boolean` |
| `isFirstMonth` | `isFirstMonth` | `boolean` |
| `currentPeriod` | `currentPeriod` | `CrUrKONv14urtbMVhC` |
| `isAutoPayment` | `isAutoPayment` | `boolean` |
| `name` | `name` | `String` |
| `fullName` | `fullName` | `String` |

### `TariffState`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus/data/model/conditions/TariffDiscountResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `CONNECTED` | `connected` | `enum` |
| `UNCONNECTED` | `unconnected` | `enum` |

### `TariffStatus`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus/data/model/dynamic_content/DynamicContentResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `CONNECTED` | `connected` | `enum` |
| `UNCONNECTED` | `unconnected` | `enum` |

### `Task`

`okhttp3/internal/concurrent/Task.java` - class

| Field | JSON | Type |
|---|---|---|
| `cancelable` | `cancelable` | `boolean` |
| `name` | `name` | `String` |
| `nextExecuteNanoTime` | `nextExecuteNanoTime` | `long` |
| `queue` | `queue` | `TaskQueue` |

### `TaskQueue`

`okhttp3/internal/concurrent/TaskQueue.java` - class

| Field | JSON | Type |
|---|---|---|
| `activeTask` | `activeTask` | `Task` |
| `cancelActiveTask` | `cancelActiveTask` | `boolean` |
| `futureTasks` | `futureTasks` | `List<Task>` |
| `name` | `name` | `String` |
| `shutdown` | `shutdown` | `boolean` |
| `taskRunner` | `taskRunner` | `TaskRunner` |

### `TaskRunner`

`okhttp3/internal/concurrent/TaskRunner.java` - class

| Field | JSON | Type |
|---|---|---|
| `backend` | `backend` | `Backend` |
| `busyQueues` | `busyQueues` | `List<TaskQueue>` |
| `coordinatorWaiting` | `coordinatorWaiting` | `boolean` |
| `coordinatorWakeUpAt` | `coordinatorWakeUpAt` | `long` |
| `nextQueueName` | `nextQueueName` | `int` |
| `readyQueues` | `readyQueues` | `List<TaskQueue>` |
| `runnable` | `runnable` | `Runnable` |

### `TCUsRtDr6xsWp8`

`ru/gazprombank/android/mobilebank/TCUsRtDr6xsWp8.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `description` | `description` | `String` |

### `td7`

`ru/gazprombank/android/mobilebank/td7.java` - class

| Field | JSON | Type |
|---|---|---|
| `orderId` | `orderId` | `String` |

### `tdi0`

`ru/gazprombank/android/mobilebank/tdi0.java` - class

| Field | JSON | Type |
|---|---|---|
| `value` | `value` | `String` |

### `te`

`ru/gazprombank/android/mobilebank/te.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `name` | `name` | `String` |

### `tei0`

`ru/gazprombank/android/mobilebank/tei0.java` - class

| Field | JSON | Type |
|---|---|---|
| `metalCode` | `metalCode` | `String` |
| `displayName` | `displayName` | `String` |

### `teNa2rgpDO`

`ru/gazprombank/android/mobilebank/teNa2rgpDO.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `clientContext` | `clientContext` | `np29UJuLuq3R` |

### `Text`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus/data/model/banners/BannerResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `textConnected` | `textConnected` | `String` |
| `textConnectedColor` | `textConnectedColor` | `String` |
| `textUnconnected` | `textUnconnected` | `String` |
| `textUnconnectedColor` | `textUnconnectedColor` | `String` |

### `TextItem`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus/data/model/banners/BottomSheetBannerResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `text` | `text` | `String` |
| `textColor` | `textColor` | `String` |

### `tf5`

`ru/gazprombank/android/mobilebank/tf5.java` - class

| Field | JSON | Type |
|---|---|---|
| `productName` | `productName` | `String` |
| `value` | `value` | `int` |

### `tf6ZxGFPB7XYBJ`

`ru/gazprombank/android/mobilebank/tf6ZxGFPB7XYBJ.java` - class

| Field | JSON | Type |
|---|---|---|
| `cards` | `cards` | `List<CrUrKONv14urtbMVhC>` |

### `tf9`

`ru/gazprombank/android/mobilebank/tf9.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `steps` | `steps` | `List<vf9>` |

### `tfdeHjbobzsEgZEg1eIFi3XXTOzv`

`ru/gazprombank/android/mobilebank/tfdeHjbobzsEgZEg1eIFi3XXTOzv.java` - class

| Field | JSON | Type |
|---|---|---|
| `extId` | `extId` | `String` |
| `loadsId` | `loadsId` | `String` |

### `tfs`

`ru/gazprombank/android/mobilebank/tfs.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `link` | `link` | `String` |
| `scenarioId` | `scenarioId` | `String` |

### `tgh0`

`ru/gazprombank/android/mobilebank/tgh0.java` - class

| Field | JSON | Type |
|---|---|---|
| `typeCode` | `typeCode` | `String` |
| `iconBackgroundColorToken` | `iconBackgroundColorToken` | `String` |
| `iconBackgroundColor` | `iconBackgroundColor` | `String` |
| `categoryCode` | `categoryCode` | `String` |
| `fileCode` | `fileCode` | `String` |
| `iconColor` | `iconColor` | `String` |

### `tgm`

`ru/gazprombank/android/mobilebank/tgm.java` - class

| Field | JSON | Type |
|---|---|---|
| `number306` | `number306` | `String` |
| `tradingPlatforms` | `tradingPlatforms` | `List<ekf0>` |
| `currencyName` | `currencyName` | `String` |
| `openingDate` | `openingDate` | `String` |
| `closeDate` | `closeDate` | `String` |
| `currencyCode` | `currencyCode` | `String` |

### `tgr`

`ru/gazprombank/android/mobilebank/tgr.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `String` |
| `elements` | `elements` | `List<ogr>` |

### `tgy`

`ru/gazprombank/android/mobilebank/tgy.java` - class

| Field | JSON | Type |
|---|---|---|
| `name` | `name` | `String` |
| `infoBlocks` | `infoBlocks` | `List<use>` |
| `showContracts` | `showContracts` | `Boolean` |
| `labels` | `labels` | `List<List<vdCX558ydeNdlIqg>>` |
| `openPlatformCode` | `openPlatformCode` | `String` |
| `code` | `code` | `String` |
| `amount` | `amount` | `zmkTOpLAyUM` |
| `actions` | `actions` | `List<TOLtoOkdPmw2p21d>` |

### `th20`

`ru/gazprombank/android/mobilebank/th20.java` - class

| Field | JSON | Type |
|---|---|---|
| `button` | `button` | `tTzQSLHAywZ0JA6qBblVB` |
| `title` | `title` | `String` |
| `subtitle` | `subtitle` | `String` |
| `openList` | `openList` | `L8ZhLVsdXE0BGSHaixGhYajew` |
| `iconList` | `iconList` | `phe` |
| `list` | `list` | `TRTucFyeELppi3RQkW` |
| `media` | `media` | `String` |

### `th30`

`ru/gazprombank/android/mobilebank/th30.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `description` | `description` | `List<tWhWnDBpZuZH0mHSrp>` |

### `Theme`

`ru/gazprombank/mobile/bank/feature_nbo/data/model/AdvBadge.java` - class

| Field | JSON | Type |
|---|---|---|
| `LIGHT` | `light` | `enum` |
| `DARK` | `dark` | `enum` |
| `STATIC_LIGHT` | `staticLight` | `enum` |
| `STATIC_DARK` | `staticDark` | `enum` |

### `theouvZcuSyO4W6PlT4KzNpd`

`ru/gazprombank/android/mobilebank/theouvZcuSyO4W6PlT4KzNpd.java` - class

| Field | JSON | Type |
|---|---|---|
| `number` | `number` | `String` |
| `code` | `code` | `String` |
| `creationDate` | `creationDate` | `String` |

### `ThMRKmjCXpAjNbW4Csm`

`ru/gazprombank/android/mobilebank/ThMRKmjCXpAjNbW4Csm.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `cost` | `cost` | `Integer` |
| `name` | `name` | `String` |
| `validityMonths` | `validityMonths` | `Integer` |

### `Thread`

`com/yandex/mapkit/transport/masstransit/Thread.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `description__is_initialized` | `description__is_initialized` | `boolean` |
| `essentialStops` | `essentialStops` | `List<Stop>` |
| `essentialStops__is_initialized` | `essentialStops__is_initialized` | `boolean` |
| `id` | `id` | `String` |
| `id__is_initialized` | `id__is_initialized` | `boolean` |
| `nativeObject` | `nativeObject` | `NativeObject` |

### `ThreadDto`

`ru/gazprombank/mobile/bank/chat/internal/data/model/ThreadDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `int` |
| `state` | `state` | `String` |

### `TitleType`

`ru/gazprombank/mobile/bank/feature_private_service_package/data/model/GroupResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `BLOCK` | `block` | `enum` |
| `LABEL` | `label` | `enum` |
| `GROUP` | `group` | `enum` |

### `tj10`

`ru/gazprombank/android/mobilebank/tj10.java` - class

| Field | JSON | Type |
|---|---|---|
| `filter` | `filter` | `sJZAY15P3ZpovH6yaM` |
| `client` | `client` | `Hxp7cgpylxLOkTXDOpqpVUo71` |

### `TJGWrQZPrXjcxGodoTYTbT3B3iG`

`ru/gazprombank/android/mobilebank/TJGWrQZPrXjcxGodoTYTbT3B3iG.java` - class

| Field | JSON | Type |
|---|---|---|
| `name` | `name` | `String` |
| `description` | `description` | `String` |
| `icon` | `icon` | `String` |

### `tjx`

`ru/gazprombank/android/mobilebank/tjx.java` - class

| Field | JSON | Type |
|---|---|---|
| `filter` | `filter` | `qjx` |
| `pagination` | `pagination` | `rz9` |

### `TknHSAi5NWsrAP`

`ru/gazprombank/android/mobilebank/TknHSAi5NWsrAP.java` - class

| Field | JSON | Type |
|---|---|---|
| `dates` | `dates` | `List<ca3tUHZ3YPwYeZ>` |

### `tla0`

`ru/gazprombank/android/mobilebank/tla0.java` - class

| Field | JSON | Type |
|---|---|---|
| `orderId` | `orderId` | `String` |

### `TlsConnSpec`

`ru/bgs/pcm/http/TlsConnSpec.java` - class

| Field | JSON | Type |
|---|---|---|

### `TlsVersion`

`okhttp3/TlsVersion.java` - enum

| Field | JSON | Type |
|---|---|---|

### `tm00`

`ru/gazprombank/android/mobilebank/tm00.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `months` | `months` | `Integer` |
| `cost` | `cost` | `double` |
| `info` | `info` | `ove` |

### `tn0`

`ru/gazprombank/android/mobilebank/tn0.java` - class

| Field | JSON | Type |
|---|---|---|
| `license` | `licenseNumber` | `String` |

### `tNcS98L0a1tfkfS9lSpdrrMBc`

`ru/gazprombank/android/mobilebank/tNcS98L0a1tfkfS9lSpdrrMBc.java` - class

| Field | JSON | Type |
|---|---|---|
| `currency` | `currency` | `String` |
| `dfaId` | `dfaId` | `String` |
| `ticker` | `ticker` | `String` |
| `offeringSaleEndDate` | `offeringSaleEndDate` | `String` |
| `offeringSaleStartDate` | `offeringSaleStartDate` | `String` |
| `paymentFrequency` | `paymentFrequency` | `f50OKqORplkhmE` |
| `documents` | `documents` | `List<aa30A6SkPAF68P>` |
| `redemptionDate` | `redemptionDate` | `String` |
| `earlyRedemption` | `earlyRedemption` | `ts8IeqwKrcevK2Dvf7` |
| `issuer` | `issuer` | `Ic7OAfWc26HAcIcwT9lSgezl2Rj` |
| `name` | `name` | `String` |
| `offeringEndDate` | `offeringEndDate` | `String` |
| `interestRateType` | `interestRateType` | `f50OKqORplkhmE` |
| `quantity` | `quantity` | `double` |
| `insurance` | `insurance` | `f50OKqORplkhmE` |
| `status` | `status` | `String` |
| `interestRate` | `interestRate` | `double` |
| `amount` | `amount` | `double` |
| `orderStatus` | `orderStatus` | `f50OKqORplkhmE` |

### `tnm`

`ru/gazprombank/android/mobilebank/tnm.java` - class

| Field | JSON | Type |
|---|---|---|
| `name` | `name` | `String` |
| `shortDescription` | `shortDescription` | `String` |
| `isStateSupport` | `isStateSupport` | `Boolean` |

### `tOBnT4DmeEG7pI73QN6WibMp`

`ru/gazprombank/android/mobilebank/tOBnT4DmeEG7pI73QN6WibMp.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `bottomSheetDataRsp` | `bottomSheet` | `Ob3wu0douDH` |
| `imageUrl` | `imageUrl` | `String` |
| `title` | `title` | `String` |
| `subtitle` | `subtitle` | `String` |
| `button` | `button` | `String` |

### `TokenStatusChanging$Request`

`ru/gazprombank/mobile/bank/feature/cardtokenization/hce/mir/data/wallet/remote/model/TokenStatusChanging$Request.java` - class

| Field | JSON | Type |
|---|---|---|

### `TOLtoOkdPmw2p21d`

`ru/gazprombank/android/mobilebank/TOLtoOkdPmw2p21d.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `String` |
| `elements` | `elements` | `List<v83>` |

### `ToNumberStrategy`

`com/google/gson/ToNumberStrategy.java` - interface

| Field | JSON | Type |
|---|---|---|

### `TopBenefitCellResponse`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus/data/model/landing_page/TopBenefitCellResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `position` | `position` | `int` |
| `crossValueColor` | `crossValueColor` | `String` |
| `crossValue` | `crossValue` | `String` |
| `valueColor` | `valueColor` | `String` |
| `text` | `text` | `String` |
| `textColor` | `textColor` | `String` |
| `value` | `value` | `String` |

### `TopSection`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus/data/model/client_profit/ClientProfitResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `calendarDateFrom` | `calendarDateFrom` | `String` |
| `totalAmountCurrency` | `totalAmountCurrency` | `String` |
| `totalAmountProfit` | `totalAmount` | `int` |
| `description` | `description` | `String` |
| `title` | `title` | `String` |
| `calendarDateTo` | `calendarDateTo` | `String` |
| `includeTariffs` | `includeTariffs` | `List<String>` |
| `totalAmountResult` | `totalAmountResult` | `String` |
| `periodInfo` | `periodInfo` | `CrUrKONv14urtbMVhC` |
| `period` | `period` | `String` |
| `commentText` | `commentText` | `String` |
| `type` | `type` | `Type` |

### `TopUpBanner`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/TopUpBanner.java` - class

| Field | JSON | Type |
|---|---|---|
| `analyticsType` | `analyticsType` | `String` |
| `description` | `description` | `String` |
| `iconUrl` | `icon` | `String` |
| `operationValues` | `operationValues` | `List<RequestDataOperationValue>` |
| `scenarioId` | `scenarioId` | `String` |
| `visible` | `visible` | `boolean` |

### `toz`

`ru/gazprombank/android/mobilebank/toz.java` - class

| Field | JSON | Type |
|---|---|---|
| `name` | `name` | `String` |
| `title` | `title` | `String` |
| `description` | `description` | `String` |
| `icon` | `icon` | `String` |

### `tp60`

`ru/gazprombank/android/mobilebank/tp60.java` - class

| Field | JSON | Type |
|---|---|---|
| `outputs` | `outputs` | `List<Output>` |
| `url` | `url` | `String` |
| `stage` | `stage` | `String` |

### `tPn4vMiEMqYtMIRWlqutDhgmZ`

`ru/gazprombank/android/mobilebank/tPn4vMiEMqYtMIRWlqutDhgmZ.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `action` | `action` | `EtHFAPiMzqTXP4jgBvAnTjfEAQb` |

### `TQuJEo7tKeIv14M`

`ru/gazprombank/android/mobilebank/TQuJEo7tKeIv14M.java` - class

| Field | JSON | Type |
|---|---|---|
| `documents` | `documents` | `List<Document>` |

### `tr70`

`ru/gazprombank/android/mobilebank/tr70.java` - class

| Field | JSON | Type |
|---|---|---|
| `platform` | `platform` | `String` |
| `sessionId` | `sessionId` | `String` |
| `content` | `content` | `String` |
| `stream` | `stream` | `Boolean` |

### `TransferBanner`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/TransferBanner.java` - class

| Field | JSON | Type |
|---|---|---|
| `button1Link` | `button1link` | `String` |
| `button1Text` | `button1text` | `String` |
| `button2Text` | `button2text` | `String` |
| `description` | `description` | `String` |
| `icon` | `icon` | `String` |
| `title` | `title` | `String` |

### `TransferRulesData`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/TransferRulesData.java` - class

| Field | JSON | Type |
|---|---|---|
| `label` | `label` | `String` |
| `value` | `value` | `String` |
| `visible` | `visible` | `Boolean` |

### `TRbz5gKg55g8`

`ru/gazprombank/android/mobilebank/TRbz5gKg55g8.java` - class

| Field | JSON | Type |
|---|---|---|
| `name` | `name` | `String` |
| `type` | `type` | `String` |
| `isActive` | `isActive` | `Boolean` |

### `TRTucFyeELppi3RQkW`

`ru/gazprombank/android/mobilebank/TRTucFyeELppi3RQkW.java` - class

| Field | JSON | Type |
|---|---|---|
| `color` | `color` | `String` |
| `description` | `description` | `List<tTzQSLHAywZ0JA6qBblVB>` |
| `title` | `title` | `String` |

### `ts8IeqwKrcevK2Dvf7`

`ru/gazprombank/android/mobilebank/ts8IeqwKrcevK2Dvf7.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `tooltip` | `tooltip` | `QV9629KSC4reJIn6jx0` |
| `displayName` | `displayName` | `String` |
| `startDate` | `startDate` | `String` |
| `endDate` | `endDate` | `String` |

### `tsc0`

`ru/gazprombank/android/mobilebank/tsc0.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `iconUri` | `iconUri` | `String` |
| `subscriptionName` | `subscriptionName` | `String` |
| `legalEntityName` | `legalEntityName` | `String` |
| `lastPaymentStatus` | `lastPaymentStatus` | `int` |

### `ttc0`

`ru/gazprombank/android/mobilebank/ttc0.java` - class

| Field | JSON | Type |
|---|---|---|
| `infoIcon` | `infoIcon` | `aue` |
| `uuid` | `uuid` | `String` |
| `subscriptionTabBannerBenefits` | `subscriptionTabBannerBenefits` | `List<rtc0>` |
| `title` | `title` | `String` |
| `colorDividingScreenText` | `colorDividingScreenText` | `String` |
| `titleImage` | `titleImage` | `String` |
| `colorBackground` | `colorBackground` | `String` |
| `bannerImage` | `bannerImage` | `String` |
| `colorPromoScreenText` | `colorPromoScreenText` | `String` |
| `tab` | `tab` | `String` |
| `dividingScreenText` | `dividingScreenText` | `String` |
| `colorTitle` | `colorTitle` | `String` |
| `promoScreenText` | `promoScreenText` | `String` |
| `colorDescription` | `colorDescription` | `String` |
| `description` | `description` | `String` |
| `tabStatus` | `tabStatus` | `String` |
| `logoImage` | `logoImage` | `String` |

### `TtYaSLXwW2DsVegK92i`

`ru/gazprombank/android/mobilebank/TtYaSLXwW2DsVegK92i.java` - class

| Field | JSON | Type |
|---|---|---|
| `data` | `data` | `ru.gazprombank.mobile.bank.featureqr.data.CrUrKONv14urtbMVhC` |
| `meta` | `meta` | `MetaChannelInfo` |

### `tTzQSLHAywZ0JA6qBblVB`

`ru/gazprombank/android/mobilebank/tTzQSLHAywZ0JA6qBblVB.java` - class

| Field | JSON | Type |
|---|---|---|
| `color` | `color` | `String` |
| `text` | `text` | `String` |

### `tucINqq7Kl1Jd5GfVLQlsDfZzj`

`ru/gazprombank/android/mobilebank/tucINqq7Kl1Jd5GfVLQlsDfZzj.java` - class

| Field | JSON | Type |
|---|---|---|
| `url` | `url` | `String` |
| `textUrl` | `textUrl` | `String` |
| `type` | `type` | `String` |
| `isRequired` | `isRequired` | `boolean` |
| `text` | `text` | `String` |

### `Tuy3hbkQOaauAqJgfabow4`

`ru/gazprombank/android/mobilebank/Tuy3hbkQOaauAqJgfabow4.java` - class

| Field | JSON | Type |
|---|---|---|
| `bestPosition` | `bestPosition` | `Integer` |
| `worstPosition` | `worstPosition` | `Integer` |

### `tw10`

`ru/gazprombank/android/mobilebank/tw10.java` - class

| Field | JSON | Type |
|---|---|---|
| `text` | `text` | `String` |
| `programBannerParameters` | `programBannersParameters` | `List<hw10>` |
| `colorDescription` | `colorDescription` | `String` |
| `colorText` | `colorText` | `String` |
| `bannerImage` | `bannerImage` | `String` |
| `description` | `description` | `String` |

### `tw9`

`ru/gazprombank/android/mobilebank/tw9.java` - class

| Field | JSON | Type |
|---|---|---|
| `bonusAccounts` | `bonusAccount` | `List<CrUrKONv14urtbMVhC>` |

### `twb0`

`ru/gazprombank/android/mobilebank/twb0.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `description` | `description` | `String` |

### `tWhWnDBpZuZH0mHSrp`

`ru/gazprombank/android/mobilebank/tWhWnDBpZuZH0mHSrp.java` - class

| Field | JSON | Type |
|---|---|---|
| `text` | `text` | `String` |
| `isBullet` | `isBullet` | `boolean` |

### `tWnq5dGXeCg`

`ru/gazprombank/android/mobilebank/tWnq5dGXeCg.java` - class

| Field | JSON | Type |
|---|---|---|
| `meta` | `meta` | `MTRZ6ktxvMXnMzPX4gH` |
| `data` | `data` | `fzJXSPeuOQGJ5anc` |

### `TXhgYWpnrgnjKW`

`ru/gazprombank/android/mobilebank/TXhgYWpnrgnjKW.java` - class

| Field | JSON | Type |
|---|---|---|
| `tooltip` | `tooltip` | `String` |
| `tax` | `tax` | `double` |
| `currency` | `currency` | `int` |

### `ty3`

`ru/gazprombank/android/mobilebank/ty3.java` - class

| Field | JSON | Type |
|---|---|---|
| `click` | `click` | `List<hei0>` |
| `close` | `close` | `List<hei0>` |

### `ty6`

`ru/gazprombank/android/mobilebank/ty6.java` - class

| Field | JSON | Type |
|---|---|---|
| `productType` | `productType` | `String` |

### `ty6uzNRGbw6jWWFk2BJBg08EcUN0`

`ru/gazprombank/android/mobilebank/ty6uzNRGbw6jWWFk2BJBg08EcUN0.java` - class

| Field | JSON | Type |
|---|---|---|
| `consentId` | `consentId` | `String` |
| `apks` | `apks` | `hhg0` |
| `consentDocuments` | `consentForms` | `List<kNCCMzo2XeBDCs3BU2SDq>` |
| `expirationDateTime` | `expirationDateTime` | `String` |
| `cards` | `cards` | `List<zvq>` |
| `metalAccounts` | `metalAccounts` | `List<v4r>` |

### `tyi0`

`ru/gazprombank/android/mobilebank/tyi0.java` - class

| Field | JSON | Type |
|---|---|---|
| `boxType` | `typeBox` | `String` |

### `Type`

`ru/gazprombank/mobile/bank/feature_gazprom_bonus/data/model/dynamic_content/DynamicContentResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `STOP_PAY_WITH_POINTS` | `STOP_PAY_WITH_POINTS` | `enum` |
| `START_PAY_WITH_POINTS` | `START_PAY_WITH_POINTS` | `enum` |

### `TypeAdapter`

`com/google/gson/TypeAdapter.java` - class

| Field | JSON | Type |
|---|---|---|

### `TypeAdapterFactory`

`com/google/gson/TypeAdapterFactory.java` - interface

| Field | JSON | Type |
|---|---|---|

### `TypeToken`

`com/google/gson/reflect/TypeToken.java` - class

| Field | JSON | Type |
|---|---|---|
| `hashCode` | `hashCode` | `int` |
| `rawType` | `rawType` | `Class<? super T>` |
| `type` | `type` | `Type` |

### `tyr`

`ru/gazprombank/android/mobilebank/tyr.java` - class

| Field | JSON | Type |
|---|---|---|
| `payerFIO` | `payerFIO` | `String` |
| `recipientBankFullName` | `recipientBankFullName` | `String` |
| `transactionId` | `transactionId` | `String` |
| `kindTrans` | `kindTrans` | `ywr` |
| `state` | `state` | `v0s` |
| `boutrnno` | `boutrnno` | `String` |
| `documentDate` | `documentDate` | `String` |
| `kbk` | `kbk` | `String` |
| `payerBic` | `payerBic` | `String` |
| `documentNumber` | `documentNumber` | `String` |
| `creditName` | `creditName` | `String` |
| `extOperationId` | `extOperationId` | `String` |
| `recipient` | `recipient` | `String` |
| `mainDebtAmount` | `mainDebtAmount` | `String` |
| `overduePenyDebtAmount` | `overduePenyDebtAmount` | `String` |
| `description` | `description` | `String` |
| `informer` | `informer` | `wyr` |
| `clientOperationCode` | `clientOperationCode` | `String` |
| `authCode` | `authCode` | `String` |
| `totalCommission` | `totalCommission` | `zmkTOpLAyUM` |
| `recipientFIO` | `recipientFIO` | `String` |
| `providerName` | `providerName` | `String` |
| `widgets` | `widgets` | `xyr` |
| `cashbackType` | `cashbackType` | `String` |
| `stateReason` | `stateReason` | `String` |
| `operationMerchName` | `operationMerchName` | `String` |
| `category` | `category` | `uyr` |
| `cashbackRate` | `cashbackRate` | `String` |
| `transDate` | `transDate` | `String` |
| `dueLawAmount` | `dueLawAmount` | `String` |
| `scenarioId` | `scenarioId` | `String` |
| `defaultCategoryName` | `defaultCategoryName` | `String` |
| `overduePercentDebtAmount` | `overduePercentDebtAmount` | `String` |
| `payerMaskPan` | `payerMaskPan` | `String` |
| `operationMCC` | `operationMCC` | `String` |
| `clientOperationName` | `clientOperationName` | `String` |
| `virtualNum` | `virtualNum` | `String` |
| `overduePenyPercentAmount` | `overduePenyPercentAmount` | `String` |
| `isSbp` | `isSBP` | `Boolean` |
| `commission` | `commission` | `zmkTOpLAyUM` |
| `authTimestamp` | `authTimestamp` | `long` |
| `utrnno` | `utrnno` | `String` |
| `sbpTransactionId` | `sbpTransactionId` | `String` |
| `purpose` | `purpose` | `String` |
| `recipientInn` | `recipientInn` | `String` |
| `operationAddress` | `operationAddress` | `String` |
| `id` | `id` | `String` |
| `rrn` | `rrn` | `String` |
| `recipientMaskPan` | `recipientMaskPan` | `String` |
| `totalAmount` | `totalAmount` | `zmkTOpLAyUM` |
| `actions` | `actions` | `List<tgr>` |
| `recipientKpp` | `recipientKpp` | `String` |
| `taxPeriod` | `taxPeriod` | `String` |
| `operationCode` | `operationCode` | `String` |
| `informers` | `informers` | `List<azr>` |
| `terminalId` | `terminalId` | `String` |
| `targetAmount` | `targetAmount` | `zmkTOpLAyUM` |
| `recipientBic` | `recipientBic` | `String` |
| `conversRate` | `conversRate` | `String` |
| `sourceAmount` | `sourceAmount` | `zmkTOpLAyUM` |
| `oktmo` | `oktmo` | `String` |
| `payerPhone` | `payerPhone` | `String` |
| `paymentBasis` | `paymentBasis` | `String` |
| `uin` | `uin` | `String` |
| `isCompensation` | `isCompensation` | `Boolean` |
| `userPurpose` | `userPurpose` | `String` |
| `reportType` | `reportType` | `String` |
| `otherDebtAmount` | `otherDebtAmount` | `String` |
| `percentAmount` | `percentAmount` | `String` |
| `icon` | `icon` | `sgh0` |
| `upno` | `upno` | `String` |
| `overdueMainDebtAmount` | `overdueMainDebtAmount` | `String` |
| `insuranceAmount` | `insuranceAmount` | `String` |
| `details` | `details` | `List<Object>` |
| `cashbackAmount` | `cashbackAmount` | `zmkTOpLAyUM` |
| `pointDisplayName` | `pointDisplayName` | `String` |
| `claim` | `claim` | `ojr` |
| `penaltyAmount` | `penaltyAmount` | `String` |
| `repaymentSources` | `repaymentSources` | `List<Object>` |
| `recipientBankCorrAccNumber` | `recipientBankCorrAccNumber` | `String` |
| `transType` | `transType` | `ywr` |
| `transCommission` | `transCommission` | `zmkTOpLAyUM` |
| `transAmount` | `transAmount` | `zmkTOpLAyUM` |
| `isTemplateAllowed` | `isTemplateAllowed` | `Boolean` |
| `payerAccNumber` | `payerAccNumber` | `String` |
| `phTransTypeCode` | `phTransTypeCode` | `String` |
| `recipientPhone` | `recipientPhone` | `String` |
| `authAmount` | `authAmount` | `zmkTOpLAyUM` |
| `authDate` | `authDate` | `String` |
| `payerBankFullName` | `payerBankFullName` | `String` |
| `overduePercentAmount` | `overduePercentAmount` | `String` |
| `recipientAccNumber` | `recipientAccNumber` | `String` |
| `dateForScreen` | `dateForScreen` | `String` |
| `direction` | `direction` | `String` |
| `isCanceled` | `isCanceled` | `Boolean` |

### `tz70`

`ru/gazprombank/android/mobilebank/tz70.java` - class

| Field | JSON | Type |
|---|---|---|
| `categoryCode` | `categoryCode` | `String` |
| `query` | `query` | `String` |
| `kindCode` | `kindCode` | `String` |
| `typeCode` | `typeCode` | `String` |

### `tzrwPq6kvfRJe`

`ru/gazprombank/android/mobilebank/tzrwPq6kvfRJe.java` - class

| Field | JSON | Type |
|---|---|---|
| `orderInfo` | `orderInfo` | `jis` |
| `offersInfo` | `offersInfo` | `nsp` |

### `U`

`ru/bgs/pcm/U.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `Context` |

### `u0`

`ru/gazprombank/android/mobilebank/u0.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `code` | `code` | `String` |
| `button` | `button` | `String` |
| `header` | `header` | `String` |
| `tag` | `tag` | `i2` |
| `status` | `status` | `i2` |

### `u07`

`ru/gazprombank/android/mobilebank/u07.java` - class

| Field | JSON | Type |
|---|---|---|
| `survey` | `survey` | `giokf9pMDoMP61F5iAFcyUoihjCf` |

### `u1z`

`ru/gazprombank/android/mobilebank/u1z.java` - class

| Field | JSON | Type |
|---|---|---|
| `screenName` | `screenName` | `String` |
| `events` | `events` | `List<qw3>` |

### `u2AoFmHRMS`

`ru/gazprombank/android/mobilebank/u2AoFmHRMS.java` - class

| Field | JSON | Type |
|---|---|---|
| `design` | `design` | `String` |
| `creditType` | `creditType` | `String` |
| `contractCloseDatePlan` | `contractCloseDatePlan` | `String` |
| `productIconUrl` | `productIconUrl` | `String` |
| `isHidden` | `isHidden` | `Boolean` |
| `isCreditHoliday` | `isCreditHoliday` | `Boolean` |
| `discountRateInfo` | `discountRateInfo` | `z1` |
| `isSafe` | `isSafe` | `Boolean` |
| `detailsWarnings` | `detailsWarnings` | `List<ii10>` |
| `minPayment` | `minTotalPayment` | `emp` |
| `state` | `state` | `dh10` |
| `balance` | `debtAmount` | `emp` |
| `detail` | `detail` | `hkeg0LhRzWurVK0wCRg` |
| `displayNumber` | `contractNumber` | `String` |
| `requisites` | `requisites` | `ScreenModel` |
| `creditAmount` | `creditAmount` | `emp` |
| `contractCreationDate` | `contractCreationDate` | `String` |
| `extId` | `extId` | `String` |
| `warnings` | `warnings` | `List<ii10>` |
| `name` | `name` | `w610` |
| `percentRate` | `percentRate` | `Float` |
| `isBorrower` | `isBorrower` | `Boolean` |
| `restAmount` | `restAmount` | `emp` |
| `productImageUrl` | `productImageUrl` | `String` |
| `isWorking` | `isWorking` | `Boolean` |
| `actions` | `actions` | `List<of00>` |
| `colorScheme` | `colorScheme` | `ms00` |
| `topUpInfo` | `topupInfo` | `ahf0` |
| `isFavorite` | `isFavourite` | `Boolean` |

### `u350`

`ru/gazprombank/android/mobilebank/u350.java` - class

| Field | JSON | Type |
|---|---|---|
| `token` | `refreshToken` | `String` |
| `grantType` | `grantType` | `String` |

### `U4Bz6SU43U8YKVfR47xsANSAs`

`ru/gazprombank/android/mobilebank/U4Bz6SU43U8YKVfR47xsANSAs.java` - class

| Field | JSON | Type |
|---|---|---|

### `u4n`

`ru/gazprombank/android/mobilebank/u4n.java` - class

| Field | JSON | Type |
|---|---|---|
| `name` | `name` | `String` |
| `isFavorite` | `isFavorite` | `Boolean` |

### `u68ORXvxex73GnOJOQwB1`

`ru/gazprombank/android/mobilebank/u68ORXvxex73GnOJOQwB1.java` - class

| Field | JSON | Type |
|---|---|---|
| `minDayVisit` | `check.restrictions.min.day.visit` | `rei0<String>` |
| `cashOrderOfficesInfo` | `cashOrderOfficesInfo` | `rei0<String>` |
| `currency` | `check.restrictions.currency` | `rei0<String>` |
| `maxDayVisit` | `check.restrictions.max.day.visit` | `rei0<String>` |
| `exceptionDates` | `check.restrictions.exception.dates` | `rei0<String>` |
| `quantityLimit` | `check.restrictions.quantity` | `rei0<String>` |

### `u6a0`

`ru/gazprombank/android/mobilebank/u6a0.java` - class

| Field | JSON | Type |
|---|---|---|
| `urlCode` | `urlCode` | `String` |
| `extId` | `extId` | `String` |
| `scenarioId` | `scenario/id` | `String` |

### `u6f0`

`ru/gazprombank/android/mobilebank/u6f0.java` - class

| Field | JSON | Type |
|---|---|---|
| `tile` | `tile` | `stk` |
| `departments` | `departments` | `List<rAFat0IauecFqVVW4s9vcagXbEvVs>` |

### `u7c0`

`ru/gazprombank/android/mobilebank/u7c0.java` - class

| Field | JSON | Type |
|---|---|---|
| `location` | `location` | `String` |
| `version` | `version` | `Integer` |
| `zone` | `zone` | `String` |

### `u930`

`ru/gazprombank/android/mobilebank/u930.java` - class

| Field | JSON | Type |
|---|---|---|
| `qr` | `qr` | `String` |

### `u9a0`

`ru/gazprombank/android/mobilebank/u9a0.java` - class

| Field | JSON | Type |
|---|---|---|
| `position` | `position` | `Integer` |
| `title` | `title` | `String` |
| `value` | `value` | `Boolean` |
| `dependencies` | `dependencies` | `List<t9a0>` |

### `ua10`

`ru/gazprombank/android/mobilebank/ua10.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `name` | `name` | `String` |

### `uaa0`

`ru/gazprombank/android/mobilebank/uaa0.java` - class

| Field | JSON | Type |
|---|---|---|
| `text` | `text` | `String` |
| `color` | `color` | `String` |

### `UAyngAdaeJgnD`

`ru/gazprombank/android/mobilebank/UAyngAdaeJgnD.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `items` | `items` | `List<Z0iUUmN4dZ94N>` |

### `ubf0`

`ru/gazprombank/android/mobilebank/ubf0.java` - class

| Field | JSON | Type |
|---|---|---|
| `uuid` | `uuid` | `String` |
| `titleData` | `titleData` | `wbf0` |

### `ud00`

`ru/gazprombank/android/mobilebank/ud00.java` - class

| Field | JSON | Type |
|---|---|---|
| `position` | `position` | `int` |
| `extId` | `extId` | `String` |

### `udh0`

`ru/gazprombank/android/mobilebank/udh0.java` - class

| Field | JSON | Type |
|---|---|---|
| `token` | `refreshToken` | `String` |

### `udi0`

`ru/gazprombank/android/mobilebank/udi0.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `value` | `value` | `String` |

### `uDTk3OP4OB4Q31DGmjjKJj`

`ru/gazprombank/android/mobilebank/uDTk3OP4OB4Q31DGmjjKJj.java` - class

| Field | JSON | Type |
|---|---|---|
| `currency` | `currency` | `String` |
| `denomination` | `denomination` | `String` |
| `cashInAvailable` | `cashInAvailable` | `Boolean` |
| `withdrawAvailable` | `withdrawAvailable` | `Boolean` |

### `udu`

`ru/gazprombank/android/mobilebank/udu.java` - class

| Field | JSON | Type |
|---|---|---|
| `titles` | `titles` | `List<sbf0>` |
| `visible` | `visible` | `Boolean` |
| `uuid` | `uuid` | `String` |
| `action` | `action` | `Action` |
| `bannerImage` | `bannerImage` | `String` |
| `description` | `description` | `String` |
| `partnerCode` | `partnerCode` | `String` |
| `sourceCode` | `sourceCode` | `String` |
| `partnerBrand` | `partnerBrand` | `String` |
| `descriptionStyle` | `descriptionStyle` | `String` |
| `logoImage` | `logoImage` | `String` |

### `ue5`

`ru/gazprombank/android/mobilebank/ue5.java` - class

| Field | JSON | Type |
|---|---|---|
| `goalName` | `goalName` | `String` |
| `investmentYield` | `investmentYield` | `int` |
| `tax` | `tax` | `int` |
| `goalYear` | `goalYear` | `int` |
| `goalPriceWithInflation` | `goalPriceWithInflation` | `int` |
| `goalSysName` | `goalSysName` | `String` |
| `portfolio` | `portfolio` | `pf5` |
| `initialReplenishment` | `initialReplenishment` | `int` |
| `initialCapital` | `initialCapital` | `int` |

### `Ug1OCSvUpgWNb02KfP`

`ru/gazprombank/android/mobilebank/Ug1OCSvUpgWNb02KfP.java` - class

| Field | JSON | Type |
|---|---|---|
| `banner` | `banner` | `wokmmpLLzHmYxZqLoXxPVlr` |

### `ug4`

`ru/gazprombank/android/mobilebank/ug4.java` - class

| Field | JSON | Type |
|---|---|---|
| `answer` | `answer` | `String` |
| `question` | `question` | `String` |

### `ugf0`

`ru/gazprombank/android/mobilebank/ugf0.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `subtitle` | `subtitle` | `String` |
| `button` | `button` | `String` |

### `ugIyT3SnOr6n`

`ru/gazprombank/android/mobilebank/ugIyT3SnOr6n.java` - class

| Field | JSON | Type |
|---|---|---|
| `name` | `name` | `String` |
| `value` | `value` | `Object` |

### `uh20`

`ru/gazprombank/android/mobilebank/uh20.java` - class

| Field | JSON | Type |
|---|---|---|
| `button` | `button` | `String` |
| `code` | `code` | `String` |

### `ui40`

`ru/gazprombank/android/mobilebank/ui40.java` - class

| Field | JSON | Type |
|---|---|---|
| `buttonText` | `buttonText` | `String` |
| `icon` | `icon` | `String` |

### `uj10`

`ru/gazprombank/android/mobilebank/uj10.java` - class

| Field | JSON | Type |
|---|---|---|
| `cartCount` | `cartCount` | `String` |
| `products` | `products` | `List<CrUrKONv14urtbMVhC>` |

### `uj90`

`ru/gazprombank/android/mobilebank/uj90.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `cardId` | `cardId` | `String` |
| `shortName` | `shortName` | `String` |
| `paySystem` | `paySystem` | `ek90` |
| `cardCategory` | `cardCategory` | `wj90` |
| `name` | `name` | `String` |
| `personificationType` | `personificationType` | `gk90` |
| `ratesShortTariffUrl` | `ratesShortTariffUrl` | `String` |
| `ratesUrl` | `ratesUrl` | `String` |
| `detailName` | `detailName` | `String` |
| `isPublished` | `isPublished` | `boolean` |

### `ukqZLikhWGdz43CyNUuxmpS0kn573`

`ru/gazprombank/android/mobilebank/jof.java` - class

| Field | JSON | Type |
|---|---|---|
| `image` | `image` | `String` |
| `title` | `title` | `String` |
| `sheetLinkType` | `sheetLinkType` | `String` |

### `ule0`

`ru/gazprombank/android/mobilebank/ule0.java` - class

| Field | JSON | Type |
|---|---|---|
| `initValue` | `initValue` | `int` |

### `uLuXVRK8S9avfWiDGiqQh1hCEF`

`ru/gazprombank/android/mobilebank/uLuXVRK8S9avfWiDGiqQh1hCEF.java` - class

| Field | JSON | Type |
|---|---|---|
| `extId` | `extId` | `String` |
| `card` | `card` | `CrUrKONv14urtbMVhC` |
| `cardToken` | `cardToken` | `Hxp7cgpylxLOkTXDOpqpVUo71` |
| `instanceId` | `instanceId` | `String` |
| `walletId` | `walletId` | `String` |
| `deviceId` | `deviceId` | `String` |

### `umGbkMzZfg002OkkM6yy`

`ru/gazprombank/android/mobilebank/umGbkMzZfg002OkkM6yy.java` - class

| Field | JSON | Type |
|---|---|---|
| `rate` | `rate` | `double` |
| `maxTerm` | `maxTerm` | `int` |
| `minSum` | `minSum` | `double` |
| `maxSum` | `maxSum` | `double` |
| `minTerm` | `minTerm` | `int` |

### `UncompletedOperations`

`ru/gazprombank/mobile/digital_ruble/core/data/model/DigitalRubleInfoResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `cbdcOper` | `cbdcOper` | `ArrayList<CbdcOper>` |

### `unm`

`ru/gazprombank/android/mobilebank/unm.java` - class

| Field | JSON | Type |
|---|---|---|
| `logo` | `logo` | `String` |
| `nextSteps` | `nextSteps` | `snm` |
| `title` | `title` | `String` |
| `subtitle` | `subtitle` | `String` |
| `programs` | `programs` | `Map<String, tnm>` |

### `UNsdyvQgRvPS0`

`ru/gazprombank/android/mobilebank/UNsdyvQgRvPS0.java` - class

| Field | JSON | Type |
|---|---|---|
| `nextStep` | `nextStep` | `evo` |
| `operationValues` | `operationValues` | `List<irp>` |

### `UoMSS84C4HAGPa8G`

`ru/gazprombank/android/mobilebank/UoMSS84C4HAGPa8G.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `value` | `value` | `String` |

### `UpcParameters`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/UpcParameters.java` - class

| Field | JSON | Type |
|---|---|---|
| `amount` | `amount` | `String` |
| `inn` | `inn` | `String` |
| `mcc` | `mcc` | `String` |
| `merchantIcon` | `merchantIcon` | `String` |
| `merchantId` | `merchantId` | `String` |
| `merchantName` | `merchantName` | `String` |
| `orgName` | `orgName` | `String` |
| `paymentsMethodParameters` | `paymentsMethodParameters` | `List<PaymentsMethodData>` |
| `purpose` | `purpose` | `String` |

### `Upu12r48xx`

`ru/gazprombank/android/mobilebank/Upu12r48xx.java` - class

| Field | JSON | Type |
|---|---|---|
| `connectedStatus` | `result` | `String` |
| `biometricsStatus` | `biometricsStatus` | `zkXUYbO0Ubgq1ufHzijF75Kv` |
| `agreement` | `agreement` | `sxe7fksi5VxtRc` |
| `services` | `services` | `List<mtFfU18l94I>` |

### `uq3REmXpfTJExNfvoI`

`ru/gazprombank/android/mobilebank/uq3REmXpfTJExNfvoI.java` - class

| Field | JSON | Type |
|---|---|---|
| `operationId` | `operationId` | `Long` |

### `UqrJPrxYglE8O2jEOys9yRayHf`

`ru/gazprombank/android/mobilebank/UqrJPrxYglE8O2jEOys9yRayHf.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `serviceInfo` | `serviceInfo` | `za90` |
| `serviceRatePoints` | `serviceRatePoints` | `List<ygf>` |
| `ratePoints` | `ratePoints` | `List<zi40>` |
| `info` | `info` | `ove` |

### `ur70`

`ru/gazprombank/android/mobilebank/ur70.java` - class

| Field | JSON | Type |
|---|---|---|
| `sessionId` | `sessionId` | `String` |
| `content` | `content` | `String` |
| `last` | `last` | `boolean` |
| `action` | `action` | `String` |

### `UrJHTE3TFrJmITgEIR`

`ru/gazprombank/android/mobilebank/UrJHTE3TFrJmITgEIR.java` - class

| Field | JSON | Type |
|---|---|---|
| `url` | `android` | `String` |

### `use`

`ru/gazprombank/android/mobilebank/use.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `preview` | `preview` | `String` |
| `fullText` | `fullText` | `String` |

### `USNbJOBzNjHsisNAXP`

`ru/gazprombank/android/mobilebank/USNbJOBzNjHsisNAXP.java` - class

| Field | JSON | Type |
|---|---|---|
| `cityWithType` | `city_with_type` | `String` |
| `settlement` | `settlement` | `String` |
| `streetTypeFull` | `street_type_full` | `String` |
| `house` | `house` | `String` |
| `areaTypeFull` | `area_type_full` | `String` |
| `streetKladrId` | `street_kladr_id` | `String` |
| `settlementKladrId` | `settlement_kladr_id` | `String` |
| `postalCode` | `postal_code` | `String` |
| `settlementType` | `settlement_type` | `String` |
| `taxOffice` | `tax_office` | `String` |
| `areaType` | `area_type` | `String` |
| `regionIsoCode` | `region_iso_code` | `String` |
| `streetWithType` | `street_with_type` | `String` |
| `timezone` | `timezone` | `String` |
| `areaFiasId` | `area_fias_id` | `String` |
| `cityType` | `city_type` | `String` |
| `houseCadnum` | `house_cadnum` | `String` |
| `regionKladrId` | `region_kladr_id` | `String` |
| `fiasLevel` | `fias_level` | `String` |
| `area` | `area` | `String` |
| `settlementFiasId` | `settlement_fias_id` | `String` |
| `regionFiasId` | `region_fias_id` | `String` |
| `flat` | `flat` | `String` |
| `capitalMarker` | `capital_marker` | `String` |
| `blockTypeFull` | `block_type_full` | `String` |
| `federalDistrict` | `federal_district` | `String` |
| `okato` | `okato` | `String` |
| `longitude` | `geo_lon` | `String` |
| `cityDistrict` | `city_district` | `String` |
| `streetType` | `street_type` | `String` |
| `oktmo` | `oktmo` | `String` |
| `flatType` | `flat_type` | `String` |
| `areaWithType` | `area_with_type` | `String` |
| `postalBox` | `postal_box` | `String` |
| `cityDistrictTypeFull` | `city_district_type_full` | `String` |
| `cityDistrictWithType` | `city_district_with_type` | `String` |
| `street` | `street` | `String` |
| `cityTypeFull` | `city_type_full` | `String` |
| `flatTypeFull` | `flat_type_full` | `String` |
| `latitude` | `geo_lat` | `String` |
| `qcGeo` | `qc_geo` | `String` |
| `region` | `region` | `String` |
| `flatFiasId` | `flat_fias_id` | `String` |
| `houseFiasId` | `house_fias_id` | `String` |
| `houseType` | `house_type` | `String` |
| `cityDistrictFiasId` | `city_district_fias_id` | `String` |
| `flatCadnum` | `flat_cadnum` | `String` |
| `fiasActualityState` | `fias_actuality_state` | `String` |
| `cityDistrictType` | `city_district_type` | `String` |
| `houseTypeFull` | `house_type_full` | `String` |
| `kladrId` | `kladr_id` | `String` |
| `settlementTypeFull` | `settlement_type_full` | `String` |
| `regionWithType` | `region_with_type` | `String` |
| `taxOfficeLegal` | `tax_office_legal` | `String` |
| `settlementWithType` | `settlement_with_type` | `String` |
| `fiasId` | `fias_id` | `String` |
| `geonameId` | `geoname_id` | `String` |
| `houseKladrId` | `house_kladr_id` | `String` |
| `blockType` | `block_type` | `String` |
| `areaKladrId` | `area_kladr_id` | `String` |
| `regionTypeFull` | `region_type_full` | `String` |
| `cityFiasId` | `city_fias_id` | `String` |
| `city` | `city` | `String` |
| `regionType` | `region_type` | `String` |
| `country` | `country` | `String` |
| `streetFiasId` | `street_fias_id` | `String` |
| `source` | `source` | `String` |
| `cityKladrId` | `city_kladr_id` | `String` |
| `countryIsoCode` | `country_iso_code` | `String` |
| `cityDistrictKladrId` | `city_district_kladr_id` | `String` |
| `block` | `block` | `String` |

### `utc0`

`ru/gazprombank/android/mobilebank/utc0.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `image` | `image` | `String` |
| `icon` | `icon` | `String` |
| `segmentCode` | `segmentCode` | `String` |
| `statusMessage` | `statusMessage` | `String` |
| `name` | `name` | `String` |
| `parameters` | `parameters` | `List<gbu>` |
| `billingType` | `billingType` | `String` |
| `invoices` | `invoices` | `List<nog>` |
| `orderNumber` | `orderNumber` | `String` |
| `details` | `details` | `String` |
| `status` | `status` | `String` |

### `uuaqjrLoKRWoBrufH5AkqBJdb4p2`

`ru/gazprombank/android/mobilebank/uuaqjrLoKRWoBrufH5AkqBJdb4p2.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `name` | `name` | `String` |

### `uvd80cFgUee2p7o`

`ru/gazprombank/android/mobilebank/uvd80cFgUee2p7o.java` - class

| Field | JSON | Type |
|---|---|---|
| `fieldTitle` | `dateTitle` | `String` |
| `fieldHint` | `dateDescription` | `String` |
| `sheetTitle` | `dateAction` | `String` |

### `uw60`

`ru/gazprombank/android/mobilebank/uw60.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `description` | `description` | `String` |

### `uwQsoX8n3uKlvyiXTe198mGvB1`

`ru/gazprombank/android/mobilebank/uwQsoX8n3uKlvyiXTe198mGvB1.java` - class

| Field | JSON | Type |
|---|---|---|
| `devices` | `devices` | `List<hlRm8KFEu4wRXVKSV>` |

### `uXlxgu7qgUZG`

`ru/gazprombank/android/mobilebank/uXlxgu7qgUZG.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `t3h0` |
| `sumAmount` | `sumAmount` | `zmkTOpLAyUM` |

### `uy6`

`ru/gazprombank/android/mobilebank/uy6.java` - class

| Field | JSON | Type |
|---|---|---|
| `products` | `products` | `sy6` |

### `UYCfbKSBOazx`

`ru/gazprombank/android/mobilebank/UYCfbKSBOazx.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `rate` | `tariffRate` | `String` |

### `uyi0`

`ru/gazprombank/android/mobilebank/uyi0.java` - class

| Field | JSON | Type |
|---|---|---|
| `rates` | `rates` | `List<azi0>` |
| `questions` | `questions` | `List<yyi0>` |

### `uYKhvTHOpfpPUsfcwur30dWzYh`

`ru/gazprombank/android/mobilebank/uYKhvTHOpfpPUsfcwur30dWzYh.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `commissions` | `comissions` | `List<CrUrKONv14urtbMVhC>` |

### `uyr`

`ru/gazprombank/android/mobilebank/uyr.java` - class

| Field | JSON | Type |
|---|---|---|
| `categoryName` | `categoryName` | `String` |
| `modifiedCategoryId` | `modifiedCategoryId` | `String` |
| `automationRuleId` | `automationRuleId` | `String` |
| `automationRule` | `automationRule` | `vyr` |

### `uz6`

`ru/gazprombank/android/mobilebank/uz6.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `message` | `message` | `String` |
| `displayMessage` | `displayMessage` | `String` |
| `agreements` | `agreements` | `List<O7FFzU0aComWFj5ck4vxG8MaLZiD7>` |

### `uz70`

`ru/gazprombank/android/mobilebank/uz70.java` - class

| Field | JSON | Type |
|---|---|---|
| `pageSize` | `pageSize` | `int` |
| `pageNumber` | `pageNumber` | `int` |

### `V`

`ru/bgs/pcm/V.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `C2699r` |
| `b` | `b` | `U` |
| `c` | `c` | `p0` |
| `d` | `d` | `C2675b` |
| `e` | `e` | `IImageLoader` |
| `f` | `f` | `j0` |
| `g` | `g` | `n0` |
| `h` | `h` | `K` |
| `i` | `i` | `C2682e0` |
| `j` | `j` | `ILogger` |
| `k` | `k` | `String` |

### `v07`

`ru/gazprombank/android/mobilebank/v07.java` - class

| Field | JSON | Type |
|---|---|---|
| `surveyCode` | `surveyCode` | `String` |
| `properties` | `properties` | `xy20` |

### `v0s`

`ru/gazprombank/android/mobilebank/v0s.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `name` | `name` | `String` |

### `v0sMm0OQRcKBpIawpqr`

`ru/gazprombank/android/mobilebank/v0sMm0OQRcKBpIawpqr.java` - class

| Field | JSON | Type |
|---|---|---|
| `businessKey` | `businessKey` | `long` |
| `approvedOfferId` | `approvedOfferId` | `String` |
| `offerOptionId` | `offerOptionId` | `String` |
| `additionalParameter` | `additionalParameters` | `List<hdTZjQJKsdMLK6OgpvQmI7bW>` |

### `v1`

`ru/gazprombank/android/mobilebank/v1.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `code` | `code` | `String` |
| `tag` | `tag` | `c2` |
| `description` | `description` | `String` |
| `button` | `button` | `String` |

### `v15`

`ru/gazprombank/android/mobilebank/v15.java` - class

| Field | JSON | Type |
|---|---|---|
| `dateFrom` | `dateFrom` | `String` |
| `dateTo` | `dateTo` | `String` |
| `direction` | `direction` | `List<String>` |
| `accountId` | `accountId` | `List<String>` |

### `v190`

`ru/gazprombank/android/mobilebank/v190.java` - class

| Field | JSON | Type |
|---|---|---|
| `meta` | `meta` | `MetaChannelInfo` |
| `data` | `data` | `C3pQZLY7fnK6BnO9ys` |

### `v1d0`

`ru/gazprombank/android/mobilebank/v1d0.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `nonSalary` | `nonSalary` | `v3p` |
| `term` | `term` | `ule0` |
| `sum` | `sum` | `q1d0` |
| `sumTitle` | `sumTitle` | `String` |
| `termTitle` | `termTitle` | `String` |
| `expanded` | `expanded` | `boolean` |

### `v1f`

`ru/gazprombank/android/mobilebank/v1f.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `priceChangeDir` | `priceChangeDir` | `AmountChangeDirection` |
| `ingotPrice` | `ingotPrice` | `double` |
| `gramPrice` | `gramPrice` | `double` |
| `metalCode` | `metalCode` | `String` |
| `dealType` | `dealType` | `DealTypeResponse` |
| `ingotWeight` | `ingotWeight` | `int` |

### `V1yHOHQUci9ampFyWXJPxiFWhvQ`

`ru/gazprombank/android/mobilebank/V1yHOHQUci9ampFyWXJPxiFWhvQ.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `color` | `color` | `String` |
| `backgroundColor` | `backgroundColor` | `String` |
| `shape` | `shape` | `CategoryResponseShapeType` |

### `v330`

`ru/gazprombank/android/mobilebank/v330.java` - class

| Field | JSON | Type |
|---|---|---|
| `icon` | `icon` | `String` |
| `title` | `title` | `String` |
| `code` | `code` | `String` |

### `v350`

`ru/gazprombank/android/mobilebank/v350.java` - class

| Field | JSON | Type |
|---|---|---|
| `accessToken` | `accessToken` | `String` |
| `expiresIn` | `expiresIn` | `String` |
| `refreshToken` | `refreshToken` | `String` |
| `tokenType` | `tokenType` | `String` |

### `v3h0`

`ru/gazprombank/android/mobilebank/v3h0.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |

### `v3p`

`ru/gazprombank/android/mobilebank/v3p.java` - class

| Field | JSON | Type |
|---|---|---|
| `limitCreditSum` | `limitCreditSum` | `int` |
| `notification` | `notification` | `String` |
| `info` | `info` | `s3p` |

### `v4n`

`ru/gazprombank/android/mobilebank/v4n.java` - class

| Field | JSON | Type |
|---|---|---|
| `ownershipPeriod` | `estateOwnershipPeriod` | `String` |

### `v4r`

`ru/gazprombank/android/mobilebank/v4r.java` - class

| Field | JSON | Type |
|---|---|---|
| `accountId` | `accountId` | `String` |
| `balance` | `balance` | `PHz1X5yVAiCd` |
| `icon` | `iconUrl` | `String` |
| `accountName` | `accountName` | `String` |
| `accountNumber` | `maskedAccountNumber` | `String` |
| `metalType` | `metalType` | `String` |

### `v4W3nsber0RnxF`

`ru/gazprombank/android/mobilebank/v4W3nsber0RnxF.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `icon` | `icon` | `sgh0` |
| `direction` | `direction` | `String` |
| `isCustom` | `isCustom` | `boolean` |
| `backgroundColorToken` | `backgroundColorToken` | `String` |
| `name` | `name` | `String` |
| `iconColor` | `iconColor` | `String` |
| `backgroundColor` | `backgroundColor` | `String` |

### `v64`

`ru/gazprombank/android/mobilebank/v64.java` - class

| Field | JSON | Type |
|---|---|---|
| `balanceDescription` | `balanceDescription` | `String` |
| `expenseRates` | `expenseRates` | `List<sJZAY15P3ZpovH6yaM>` |

### `v7c0`

`ru/gazprombank/android/mobilebank/v7c0.java` - class

| Field | JSON | Type |
|---|---|---|
| `location` | `location` | `String` |
| `version` | `version` | `Integer` |
| `zone` | `zone` | `String` |

### `v83`

`ru/gazprombank/android/mobilebank/v83.java` - class

| Field | JSON | Type |
|---|---|---|
| `component` | `component` | `String` |
| `disabled` | `disabled` | `Boolean` |
| `params` | `params` | `List<k0u>` |
| `visible` | `visible` | `Boolean` |
| `label` | `label` | `String` |
| `alias` | `alias` | `String` |
| `type` | `type` | `String` |
| `colorScheme` | `colorScheme` | `ms00` |
| `icon` | `icon` | `String` |
| `iconUrl` | `iconUrl` | `String` |
| `secondaryIcon` | `secondaryIcon` | `String` |
| `id` | `id` | `String` |
| `order` | `order` | `String` |

### `V86mga9CoQV5Z5PqUg6YH0n`

`ru/gazprombank/android/mobilebank/V86mga9CoQV5Z5PqUg6YH0n.java` - class

| Field | JSON | Type |
|---|---|---|
| `image` | `image` | `Sj2Y6B6ihFF28F0` |
| `title` | `title` | `String` |
| `description` | `description` | `String` |
| `items` | `items` | `List<ODRSDPQdSR9ySWwE7RUOjvgaY>` |

### `V8w4Lds9eZiAhD`

`ru/gazprombank/android/mobilebank/V8w4Lds9eZiAhD.java` - class

| Field | JSON | Type |
|---|---|---|
| `tooltip` | `tooltip` | `String` |
| `riskLevel` | `riskLevel` | `int` |

### `v930`

`ru/gazprombank/android/mobilebank/v930.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `provider` | `provider` | `j130` |
| `type` | `type` | `kd70` |
| `kind` | `kind` | `kd70` |
| `category` | `category` | `kd70` |
| `icon` | `icon` | `String` |
| `town` | `town` | `String` |
| `kpp` | `kpp` | `String` |
| `inn` | `inn` | `String` |
| `code` | `code` | `String` |
| `name` | `name` | `String` |

### `v94`

`ru/gazprombank/android/mobilebank/v94.java` - class

| Field | JSON | Type |
|---|---|---|
| `location` | `location` | `String` |
| `position` | `position` | `Integer` |

### `v9a0`

`ru/gazprombank/android/mobilebank/v9a0.java` - class

| Field | JSON | Type |
|---|---|---|
| `position` | `position` | `Integer` |
| `subtitle` | `subtitle` | `String` |
| `toolTipText` | `toolTipText` | `String` |
| `footnote` | `footnote` | `String` |

### `Va8yPEdr0J5`

`ru/gazprombank/android/mobilebank/Va8yPEdr0J5.java` - class

| Field | JSON | Type |
|---|---|---|
| `cards` | `cards` | `boolean` |
| `metalAccounts` | `metalAccounts` | `boolean` |

### `va90`

`ru/gazprombank/android/mobilebank/va90.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `buttonAction` | `button` | `ServiceActionDto` |
| `steps` | `steps` | `List<vk90>` |
| `informer` | `informer` | `lb90` |
| `commission` | `commission` | `j990` |
| `icon` | `icon` | `String` |
| `title` | `title` | `String` |
| `subTitle` | `subtitle` | `String` |

### `vaa0`

`ru/gazprombank/android/mobilebank/vaa0.java` - class

| Field | JSON | Type |
|---|---|---|
| `url` | `url` | `String` |

### `Value`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/request/Value.java` - class

| Field | JSON | Type |
|---|---|---|
| `displayValue` | `displayValue` | `String` |
| `id` | `id` | `String` |
| `value` | `value` | `String` |

### `ValueAndLabel`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/ValueAndLabel.java` - class

| Field | JSON | Type |
|---|---|---|
| `label` | `label` | `String` |
| `value` | `value` | `String` |

### `ValueAndVisible`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/ValueAndVisible.java` - class

| Field | JSON | Type |
|---|---|---|
| `value` | `value` | `String` |
| `visible` | `visible` | `Boolean` |

### `Values`

`ru/gazprombank/mobile/bank/digital_ruble/feature_accept_docs/domain/data/Values.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `value` | `value` | `String` |

### `ValueString`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/ValueString.java` - class

| Field | JSON | Type |
|---|---|---|
| `value` | `value` | `String` |

### `vbA6l43OgKunGMhF8kQFnps3W1DE`

`ru/gazprombank/android/mobilebank/vbA6l43OgKunGMhF8kQFnps3W1DE.java` - class

| Field | JSON | Type |
|---|---|---|
| `jsonOutputFormat` | `jsonOutputFormat` | `String` |
| `filter` | `filter` | `h35` |
| `mobileVersionNumber` | `mobileVersionNumber` | `String` |

### `vbi`

`ru/gazprombank/android/mobilebank/vbi.java` - class

| Field | JSON | Type |
|---|---|---|
| `startCharIndex` | `startCharIndex` | `String` |
| `endCharIndex` | `endCharIndex` | `String` |
| `action` | `action` | `ReUetWldwsWE` |

### `VBsiac4hy3oN2LZPgxY9sBf7C`

`ru/gazprombank/android/mobilebank/VBsiac4hy3oN2LZPgxY9sBf7C.java` - class

| Field | JSON | Type |
|---|---|---|
| `native` | `native` | `u68ORXvxex73GnOJOQwB1` |
| `screen` | `screen` | `ScreenModel` |

### `vc5ZanPTca1kSmNJ9pBj`

`ru/gazprombank/android/mobilebank/vc5ZanPTca1kSmNJ9pBj.java` - class

| Field | JSON | Type |
|---|---|---|
| `orderId` | `orderId` | `String` |
| `values` | `values` | `ArrayList<sei0>` |
| `screenStage` | `screenStage` | `String` |
| `screenId` | `screenId` | `String` |
| `command` | `command` | `vTmnNtpTi2kZQh0TNqQqUBa5zVBW` |

### `vcszZXCvACYkK5ofznmM4x9HmgOG`

`ru/gazprombank/android/mobilebank/vcszZXCvACYkK5ofznmM4x9HmgOG.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `text` | `text` | `String` |

### `vd70`

`ru/gazprombank/android/mobilebank/vd70.java` - class

| Field | JSON | Type |
|---|---|---|
| `label` | `label` | `String` |
| `required` | `required` | `Boolean` |
| `visible` | `visible` | `String` |
| `value` | `value` | `String` |
| `placeholder` | `placeholder` | `String` |
| `description` | `description` | `String` |

### `vdCX558ydeNdlIqg`

`ru/gazprombank/android/mobilebank/vdCX558ydeNdlIqg.java` - class

| Field | JSON | Type |
|---|---|---|
| `text` | `text` | `String` |
| `link` | `link` | `String` |

### `vdi0`

`ru/gazprombank/android/mobilebank/vdi0.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `value` | `value` | `String` |

### `VDnHf84uBege2`

`ru/gazprombank/android/mobilebank/VDnHf84uBege2.java` - class

| Field | JSON | Type |
|---|---|---|
| `uuid` | `uuid` | `String` |
| `action` | `action` | `Action` |
| `location` | `location` | `String` |
| `title` | `title` | `String` |
| `titleStyle` | `titleStyle` | `String` |
| `backgroundStyle` | `backgroundStyle` | `String` |

### `veh0`

`ru/gazprombank/android/mobilebank/veh0.java` - class

| Field | JSON | Type |
|---|---|---|
| `uniBlocks` | `uniBlocks` | `List<hfh0>` |

### `vf9`

`ru/gazprombank/android/mobilebank/vf9.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `description` | `description` | `String` |
| `additionalInfo` | `additionalInfo` | `sf9` |

### `vHN68zFH8UhfPO6EheG4V4DYHM9`

`ru/gazprombank/android/mobilebank/vHN68zFH8UhfPO6EheG4V4DYHM9.java` - class

| Field | JSON | Type |
|---|---|---|
| `label` | `label` | `String` |
| `callType` | `callType` | `String` |
| `target` | `target` | `String` |

### `vi6`

`ru/gazprombank/android/mobilebank/vi6.java` - class

| Field | JSON | Type |
|---|---|---|
| `reportId` | `reportId` | `int` |
| `email` | `mail` | `String` |

### `ViewContractRequest`

`ru/gazprombank/mobile/bank/digital_ruble/feature_accept_docs/data/ViewContractRequest.java` - class

| Field | JSON | Type |
|---|---|---|
| `orderId` | `orderId` | `String` |

### `ViewTypeResponse`

`ru/gazprombank/mobile/bank/feature_private_service_package/data/model/ViewTypeResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `SOLID` | `solid` | `enum` |
| `DIVIDED` | `divided` | `enum` |
| `ISOLATED` | `isolated` | `enum` |

### `vj90`

`ru/gazprombank/android/mobilebank/vj90.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `cardId` | `cardId` | `String` |
| `shortName` | `shortName` | `String` |
| `paySystem` | `paySystem` | `fk90` |
| `cardCategory` | `cardCategory` | `xj90` |
| `name` | `name` | `String` |
| `personificationType` | `personificationType` | `hk90` |
| `ratesShortTariffUrl` | `ratesShortTariffUrl` | `String` |
| `ratesUrl` | `ratesUrl` | `String` |
| `detailName` | `detailName` | `String` |
| `isPublished` | `isPublished` | `boolean` |

### `vju`

`ru/gazprombank/android/mobilebank/vju.java` - class

| Field | JSON | Type |
|---|---|---|
| `amount` | `amount` | `String` |
| `frontRequestId` | `frontRequestId` | `String` |
| `termDays` | `termDays` | `int` |
| `commissionAmount` | `commissionAmount` | `String` |
| `isCreditBureauConsentGiven` | `isCreditBureauConsentGiven` | `Boolean` |

### `vk10`

`ru/gazprombank/android/mobilebank/vk10.java` - class

| Field | JSON | Type |
|---|---|---|
| `name` | `name` | `String` |
| `code` | `code` | `String` |
| `amount` | `amount` | `zmkTOpLAyUM` |
| `assets` | `assets` | `List<uXlxgu7qgUZG>` |

### `vk90`

`ru/gazprombank/android/mobilebank/vk90.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `link` | `link` | `xb90` |
| `fullDescription` | `fullDescription` | `q990` |
| `title` | `title` | `String` |
| `comment` | `comment` | `String` |
| `shortDescription` | `shortDescription` | `String` |

### `vkw`

`ru/gazprombank/android/mobilebank/vkw.java` - class

| Field | JSON | Type |
|---|---|---|
| `media` | `media` | `wkw` |

### `vm00`

`ru/gazprombank/android/mobilebank/vm00.java` - class

| Field | JSON | Type |
|---|---|---|
| `action` | `action` | `ReUetWldwsWE` |
| `rightIcon` | `rightIcon` | `String` |
| `code` | `code` | `String` |
| `name` | `name` | `String` |
| `leftIcon` | `leftIcon` | `String` |

### `vna0`

`ru/gazprombank/android/mobilebank/vna0.java` - class

| Field | JSON | Type |
|---|---|---|
| `haveNumbers` | `haveNumbers` | `boolean` |
| `numbers` | `numbers` | `List<wna0>` |
| `esimIssues` | `esim` | `List<iw3>` |

### `vnm`

`ru/gazprombank/android/mobilebank/vnm.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `title` | `title` | `String` |
| `description` | `description` | `String` |

### `VoluntaryInsuranceBoxQuestionTypeDto`

`ru/gazprombank/mobile/bank/feature_voluntary_insurance/data/model/VoluntaryInsuranceBoxQuestionTypeDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `BULLET` | `bullet` | `enum` |
| `NUMBER` | `number` | `enum` |

### `vq`

`ru/gazprombank/android/mobilebank/vq.java` - class

| Field | JSON | Type |
|---|---|---|
| `draftId` | `draftId` | `String` |
| `info` | `info` | `nre` |

### `vqc0`

`ru/gazprombank/android/mobilebank/vqc0.java` - class

| Field | JSON | Type |
|---|---|---|
| `subTab` | `subTab` | `String` |
| `subTabStatus` | `subTabStatus` | `String` |
| `programBenefits` | `programBenefits` | `List<qw10>` |
| `programBenefitsDetail` | `programBenefitsDetail` | `nw10` |

### `vqj`

`ru/gazprombank/android/mobilebank/vqj.java` - class

| Field | JSON | Type |
|---|---|---|
| `name` | `name` | `String` |

### `VrlIofeirdeimCv`

`ru/gazprombank/android/mobilebank/VrlIofeirdeimCv.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `subtitle` | `subtitle` | `String` |
| `image` | `image` | `String` |

### `Vs4NkZ5pFR2Sgkd4oQ4qo26A4wu`

`ru/gazprombank/android/mobilebank/Vs4NkZ5pFR2Sgkd4oQ4qo26A4wu.java` - class

| Field | JSON | Type |
|---|---|---|
| `departments` | `departments` | `List<TabXr359pQlD>` |

### `vsZ37pYGW14mBqzXMrnExM`

`ru/gazprombank/android/mobilebank/vsZ37pYGW14mBqzXMrnExM.java` - class

| Field | JSON | Type |
|---|---|---|
| `header` | `header` | `String` |
| `items` | `items` | `List<bsg>` |
| `button` | `button` | `FXejboQiUF598` |
| `categoryId` | `categoryId` | `String` |

### `VTlzyiYdvzhy9pLuMsdKAU`

`ru/gazprombank/android/mobilebank/VTlzyiYdvzhy9pLuMsdKAU.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `displayName` | `displayName` | `String` |

### `vtm`

`ru/gazprombank/android/mobilebank/vtm.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `description` | `description` | `String` |
| `buttonAccept` | `buttonAccept` | `String` |
| `buttonError` | `buttonError` | `String` |

### `vTmnNtpTi2kZQh0TNqQqUBa5zVBW`

`ru/gazprombank/android/mobilebank/vTmnNtpTi2kZQh0TNqQqUBa5zVBW.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `type` | `type` | `String` |

### `VuH7xzyV3nF45AE9vZeREryMWn`

`ru/gazprombank/android/mobilebank/VuH7xzyV3nF45AE9vZeREryMWn.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |

### `vw10`

`ru/gazprombank/android/mobilebank/vw10.java` - class

| Field | JSON | Type |
|---|---|---|
| `uuid` | `uuid` | `String` |
| `programBannersParameters` | `programBannersParameters` | `List<jw10>` |
| `colorDescription` | `colorDescription` | `String` |
| `description` | `description` | `String` |
| `text` | `text` | `String` |
| `colorText` | `colorText` | `String` |
| `bannerImage` | `bannerImage` | `String` |

### `vx3`

`ru/gazprombank/android/mobilebank/vx3.java` - class

| Field | JSON | Type |
|---|---|---|
| `actionType` | `actionType` | `String` |
| `provider` | `provider` | `Hxp7cgpylxLOkTXDOpqpVUo71` |
| `timeStamp` | `timestamp` | `long` |
| `eventDescription` | `eventDescription` | `String` |
| `subtype` | `subtype` | `String` |
| `subchannel` | `subchannel` | `String` |
| `transactionData` | `transactionData` | `sJZAY15P3ZpovH6yaM` |
| `channel` | `channel` | `String` |
| `type` | `type` | `String` |

### `vxOfZvJhfbHIa9`

`ru/gazprombank/android/mobilebank/vxOfZvJhfbHIa9.java` - class

| Field | JSON | Type |
|---|---|---|
| `amount` | `amount` | `String` |
| `currency` | `currency` | `String` |

### `vYmDEILo9K`

`ru/gazprombank/android/mobilebank/vYmDEILo9K.java` - class

| Field | JSON | Type |
|---|---|---|
| `dfaId` | `dfaId` | `String` |
| `tx` | `tx` | `r3h0` |

### `vyr`

`ru/gazprombank/android/mobilebank/vyr.java` - class

| Field | JSON | Type |
|---|---|---|
| `matchingRuleId` | `matchingRuleId` | `long` |
| `messageType` | `messageType` | `String` |

### `vz6`

`ru/gazprombank/android/mobilebank/vz6.java` - class

| Field | JSON | Type |
|---|---|---|
| `meta` | `meta` | `MetaChannelInfo` |
| `data` | `data` | `CrUrKONv14urtbMVhC` |

### `vz70`

`ru/gazprombank/android/mobilebank/vz70.java` - class

| Field | JSON | Type |
|---|---|---|
| `sections` | `section` | `List<pQIvx1Ifzq6>` |
| `products` | `products` | `List<aH5O0f5I5uO46j5UM>` |
| `rankingRuleUuid` | `rankingRuleUuid` | `String` |
| `isInPositiveGroup` | `isInPositiveGroup` | `Boolean` |

### `vzv`

`ru/gazprombank/android/mobilebank/vzv.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `name` | `name` | `String` |

### `w07`

`ru/gazprombank/android/mobilebank/w07.java` - class

| Field | JSON | Type |
|---|---|---|
| `meta` | `meta` | `MetaChannelInfo` |
| `data` | `data` | `CrUrKONv14urtbMVhC` |

### `w130`

`ru/gazprombank/android/mobilebank/w130.java` - class

| Field | JSON | Type |
|---|---|---|
| `value` | `value` | `String` |
| `providerIcon` | `icon` | `String` |
| `providerName` | `label` | `String` |

### `w15`

`ru/gazprombank/android/mobilebank/w15.java` - class

| Field | JSON | Type |
|---|---|---|
| `dateFrom` | `dateFrom` | `String` |
| `tags` | `tags` | `d55` |
| `cashbackCurrency` | `cashbackCurrency` | `List<String>` |
| `isCompensation` | `isCompensation` | `Boolean` |
| `dateTo` | `dateTo` | `String` |
| `extIds` | `extIds` | `List<String>` |
| `direction` | `direction` | `String` |

### `w1f`

`ru/gazprombank/android/mobilebank/w1f.java` - class

| Field | JSON | Type |
|---|---|---|
| `url` | `url` | `String` |
| `scenarioId` | `scenarioId` | `String` |

### `w36`

`ru/gazprombank/android/mobilebank/w36.java` - class

| Field | JSON | Type |
|---|---|---|
| `balanceSum` | `balanceSum` | `BigDecimal` |
| `salarySum` | `salarySum` | `BigDecimal` |
| `transactionsSum` | `transactionsSum` | `BigDecimal` |
| `fundingLevelList` | `fundingLevelList` | `List<o46>` |

### `w3c0`

`ru/gazprombank/android/mobilebank/w3c0.java` - class

| Field | JSON | Type |
|---|---|---|
| `frameTitle` | `frameTitle` | `String` |
| `step` | `step` | `List<nr4>` |
| `tabName` | `tabName` | `String` |

### `w3h0`

`ru/gazprombank/android/mobilebank/w3h0.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `name` | `name` | `String` |

### `w4f`

`ru/gazprombank/android/mobilebank/w4f.java` - class

| Field | JSON | Type |
|---|---|---|
| `header` | `header` | `String` |
| `text` | `text` | `String` |

### `w4r`

`ru/gazprombank/android/mobilebank/w4r.java` - class

| Field | JSON | Type |
|---|---|---|
| `accountId` | `accountId` | `String` |
| `balance` | `balance` | `vxOfZvJhfbHIa9` |
| `accountName` | `accountName` | `String` |
| `accountNumber` | `maskedAccountNumber` | `String` |
| `metalType` | `metalType` | `String` |

### `w5p`

`ru/gazprombank/android/mobilebank/w5p.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `title` | `title` | `String` |
| `image` | `image` | `String` |
| `link` | `link` | `String` |
| `timestamp` | `timestamp` | `long` |
| `category` | `category` | `String` |
| `isRead` | `isRead` | `boolean` |
| `message` | `message` | `String` |

### `w610`

`ru/gazprombank/android/mobilebank/w610.java` - class

| Field | JSON | Type |
|---|---|---|
| `short` | `short` | `String` |
| `client` | `client` | `String` |

### `w6r`

`ru/gazprombank/android/mobilebank/w6r.java` - class

| Field | JSON | Type |
|---|---|---|
| `cursor` | `cursor` | `RD6glyyhux` |
| `filter` | `filter` | `v15` |

### `w7c0`

`ru/gazprombank/android/mobilebank/w7c0.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `action` | `action` | `Action` |

### `w8a0`

`ru/gazprombank/android/mobilebank/w8a0.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `String` |
| `color` | `color` | `String` |

### `w8j0`

`ru/gazprombank/android/mobilebank/w8j0.java` - class

| Field | JSON | Type |
|---|---|---|
| `blacklist` | `blacklist` | `List<String>` |
| `deeplinkWhitelist` | `deeplinkWhitelist` | `List<String>` |
| `hideUrlNameList` | `hideUrlNameList` | `List<String>` |

### `w910`

`ru/gazprombank/android/mobilebank/w910.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `String` |
| `value` | `value` | `double` |

### `w9a0`

`ru/gazprombank/android/mobilebank/w9a0.java` - class

| Field | JSON | Type |
|---|---|---|
| `isCalcIncomeTwo` | `isCalcIncomeTwo` | `Boolean` |
| `visible` | `visible` | `Boolean` |
| `enabledSum` | `enabledSum` | `Double` |
| `groupId` | `groupId` | `Integer` |
| `endSum` | `endSum` | `Double` |
| `icon` | `icon` | `String` |
| `startTerm` | `startTerm` | `Integer` |
| `subtitle` | `subtitle` | `String` |
| `displayValue` | `displayValue` | `String` |
| `enabledTerms` | `enabledTerms` | `List<Integer>` |
| `position` | `position` | `Integer` |
| `startSum` | `startSum` | `Double` |
| `priorityInGroup` | `priorityInGroup` | `Integer` |
| `isTermLimit` | `isTermLimit` | `Boolean` |
| `endDate` | `endDate` | `Integer` |
| `endTerm` | `endTerm` | `Integer` |
| `startDate` | `startDate` | `Integer` |
| `title` | `title` | `String` |
| `availableFor` | `availableFor` | `List<String>` |
| `value` | `value` | `Double` |

### `w9r`

`ru/gazprombank/android/mobilebank/w9r.java` - class

| Field | JSON | Type |
|---|---|---|
| `authTimestamp` | `authTimestamp` | `Long` |
| `operationExtId` | `operationExtId` | `String` |

### `waa0`

`ru/gazprombank/android/mobilebank/waa0.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `String` |
| `icon` | `icon` | `String` |
| `availableCurrency` | `availableCurrency` | `List<String>` |
| `dependencies` | `dependencies` | `List<String>` |
| `title` | `title` | `String` |
| `value` | `value` | `String` |
| `position` | `position` | `Integer` |

### `wae0`

`ru/gazprombank/android/mobilebank/wae0.java` - class

| Field | JSON | Type |
|---|---|---|
| `value` | `value` | `String` |
| `measure` | `measure` | `String` |

### `Wallet`

`ru/gazprombank/mobile/digital_ruble/core/data/model/DigitalRubleInfoResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `availableBalance` | `cbdcWalletBal` | `String` |
| `balanceUpdateDate` | `balanceUpdateDate` | `Long` |
| `blockedBalance` | `cbdcBlockedWalletBal` | `String` |
| `cbdcPrsnId` | `cbdcPrsnId` | `String` |
| `cbdcWalletActual` | `cbdcWalletActual` | `Long` |
| `cbdcWalletCur` | `cbdcWalletCur` | `String` |
| `cbdcWalletHstrMsg` | `cbdcMsg` | `List<String>` |
| `cbdcWalletId` | `cbdcWalletId` | `String` |
| `cbdcWalletSts` | `cbdcWalletSts` | `String` |
| `dwAccountNumber` | `cbdcWalletNumber` | `String` |
| `hasWalletRestrictions` | `hasWalletRestrictions` | `Boolean` |
| `intermediaryName` | `intermediaryName` | `String` |
| `oidEsia` | `oidEsia` | `String` |
| `ptcptKeyCerSts` | `ptcptKeyCerSts` | `String` |
| `totalBalance` | `cbdcCurrentWalletBal` | `String` |
| `uncompletedOperations` | `cbdcOper` | `UncompletedOperations` |
| `walletStatusReasonCode` | `walletStatusReasonCode` | `String` |

### `wap`

`ru/gazprombank/android/mobilebank/wap.java` - class

| Field | JSON | Type |
|---|---|---|
| `countUnread` | `count` | `int` |

### `Warning`

`ru/gazprombank/mobile/bank/core_network/model/baseresponse/Warning.java` - class

| Field | JSON | Type |
|---|---|---|
| `details` | `details` | `List<WarningDetails>` |

### `WarningDetails`

`ru/gazprombank/mobile/bank/core_network/model/baseresponse/WarningDetails.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `displayMessage` | `displayMessage` | `String` |
| `params` | `params` | `List<WarningDetailsParams>` |
| `severity` | `severity` | `String` |

### `WarningDetailsParams`

`ru/gazprombank/mobile/bank/core_network/model/baseresponse/WarningDetailsParams.java` - class

| Field | JSON | Type |
|---|---|---|
| `key` | `key` | `String` |
| `value` | `value` | `String` |

### `wbf0`

`ru/gazprombank/android/mobilebank/wbf0.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `locationMark` | `locationMark` | `String` |

### `WcdPmLaxiwc7uW`

`ru/gazprombank/android/mobilebank/WcdPmLaxiwc7uW.java` - class

| Field | JSON | Type |
|---|---|---|
| `branchCode` | `branchCode` | `String` |
| `department` | `department` | `ddLv9jyWFMScVPtIY5gbwH` |
| `branchFullName` | `branchFullName` | `String` |
| `code` | `code` | `String` |
| `fullName` | `fullName` | `String` |

### `wcKOuAthOHD`

`ru/gazprombank/android/mobilebank/wcKOuAthOHD.java` - class

| Field | JSON | Type |
|---|---|---|
| `stage` | `stage` | `String` |
| `outputs` | `outputs` | `List<Q0BLPEp4bqMm7JDnfZMGNHce>` |
| `tokenId` | `tokenId` | `String` |
| `properties` | `properties` | `FhQB3gHl4m6ddJCev0p` |

### `wd1upyO5beMtB3etTs`

`ru/gazprombank/android/mobilebank/wd1upyO5beMtB3etTs.java` - class

| Field | JSON | Type |
|---|---|---|
| `name` | `name` | `String` |
| `additionalInfo` | `additionalInfo` | `PDO8CK8ff7x` |
| `icon` | `icon` | `String` |
| `description` | `description` | `String` |
| `title` | `title` | `String` |
| `buttonText` | `buttonText` | `String` |
| `applicationInProgress` | `applicationInProgress` | `lkU4xmAwcTTMx` |
| `responseSuccess` | `responseSuccess` | `String` |
| `responseError` | `responseError` | `String` |

### `wd70`

`ru/gazprombank/android/mobilebank/wd70.java` - class

| Field | JSON | Type |
|---|---|---|
| `records` | `records` | `List<vd70>` |

### `wf5`

`ru/gazprombank/android/mobilebank/wf5.java` - class

| Field | JSON | Type |
|---|---|---|
| `reportId` | `reportId` | `int` |
| `goalMainName` | `goalMainName` | `String` |
| `goalsIncome` | `goalsIncome` | `Float` |
| `initialCapital` | `initialCapital` | `BigDecimal` |
| `isLast` | `isLast` | `boolean` |
| `reportScenario` | `reportScenario` | `String` |
| `createAt` | `createAt` | `String` |
| `generateStatus` | `generateStatus` | `String` |

### `WfIIuF885utsO3cy7fU6NKSeel`

`ru/gazprombank/android/mobilebank/WfIIuF885utsO3cy7fU6NKSeel.java` - class

| Field | JSON | Type |
|---|---|---|
| `sumAmount` | `sumAmount` | `zmkTOpLAyUM` |
| `charCode` | `charCode` | `String` |
| `nameForClients` | `nameForClients` | `String` |

### `wgm`

`ru/gazprombank/android/mobilebank/wgm.java` - class

| Field | JSON | Type |
|---|---|---|
| `businessKey` | `businessKey` | `String` |

### `wgr`

`ru/gazprombank/android/mobilebank/wgr.java` - class

| Field | JSON | Type |
|---|---|---|
| `categories` | `categories` | `List<v4W3nsber0RnxF>` |

### `wgw`

`ru/gazprombank/android/mobilebank/wgw.java` - class

| Field | JSON | Type |
|---|---|---|
| `categoryId` | `categoryId` | `String` |
| `isCustom` | `isCustom` | `boolean` |

### `WHRSU1VXbiZLo`

`ru/gazprombank/android/mobilebank/WHRSU1VXbiZLo.java` - class

| Field | JSON | Type |
|---|---|---|
| `meta` | `meta` | `MetaChannelInfo` |

### `wi50`

`ru/gazprombank/android/mobilebank/wi50.java` - class

| Field | JSON | Type |
|---|---|---|
| `extId` | `extId` | `String` |
| `productIcon` | `productIcon` | `String` |
| `missingAmount` | `missingAmount` | `emp` |
| `balance` | `balance` | `emp` |
| `maskNum` | `maskNum` | `String` |
| `typeCode` | `typeCode` | `String` |
| `name` | `name` | `String` |
| `clientName` | `clientName` | `String` |

### `wi6`

`ru/gazprombank/android/mobilebank/wi6.java` - class

| Field | JSON | Type |
|---|---|---|
| `generateStatus` | `generateStatus` | `String` |

### `wiAU9cPTF595U`

`ru/gazprombank/android/mobilebank/wiAU9cPTF595U.java` - class

| Field | JSON | Type |
|---|---|---|
| `value` | `value` | `String` |

### `wiCqVGwtGEgBONGnVOpBC7E`

`ru/gazprombank/android/mobilebank/wiCqVGwtGEgBONGnVOpBC7E.java` - class

| Field | JSON | Type |
|---|---|---|
| `amount` | `amount` | `String` |
| `term` | `term` | `Integer` |

### `WidgetType`

`ru/gazprombank/mobile/bank/feature_storefront/product/data/model/BenefitWidget.java` - class

| Field | JSON | Type |
|---|---|---|
| `CASHBACK` | `cashBack` | `enum` |
| `REFPROGRAM` | `refProgram` | `enum` |

### `wis`

`ru/gazprombank/android/mobilebank/wis.java` - class

| Field | JSON | Type |
|---|---|---|
| `deviceId` | `deviceId` | `String` |
| `reportType` | `docType` | `String` |
| `cbdcMessage` | `cbdcMessage` | `String` |
| `fingerprint` | `fingerprint` | `String` |
| `walletId` | `participantWalletId` | `String` |
| `clientId` | `participantId` | `String` |

### `WithDrawInfoSpecific`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/WithDrawInfoSpecific.java` - class

| Field | JSON | Type |
|---|---|---|
| `codes` | `briefCodes` | `List<String>` |
| `description` | `description` | `String` |

### `WithdrawInfoTargetProductList`

`com/gazprombank/mobile/bank/base_payment_transfer/data/model/response/WithdrawInfoTargetProductList.java` - class

| Field | JSON | Type |
|---|---|---|
| `entries` | `specific` | `WithDrawInfoSpecific` |

### `wix`

`ru/gazprombank/android/mobilebank/wix.java` - class

| Field | JSON | Type |
|---|---|---|
| `merchantPointName` | `merchantPointName` | `String` |
| `numberTransactions` | `numberTransactions` | `int` |
| `icon` | `icon` | `vkw` |
| `amount` | `totalAmount` | `zmkTOpLAyUM` |

### `wj90`

`ru/gazprombank/android/mobilebank/wj90.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `name` | `name` | `String` |

### `WjdfBziD8hdy`

`ru/gazprombank/android/mobilebank/WjdfBziD8hdy.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `categories` | `categories` | `List<String>` |

### `wjp`

`ru/gazprombank/android/mobilebank/wjp.java` - class

| Field | JSON | Type |
|---|---|---|
| `meta` | `meta` | `MetaChannelInfo` |

### `wju`

`ru/gazprombank/android/mobilebank/wju.java` - class

| Field | JSON | Type |
|---|---|---|
| `webViewLink` | `webViewLink` | `String` |
| `webViewLinkExpirationTime` | `webViewLinkExpirationTime` | `String` |
| `code` | `code` | `String` |

### `wk3`

`ru/gazprombank/android/mobilebank/wk3.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `status` | `status` | `String` |
| `orderNumber` | `orderNumber` | `String` |
| `subscriptionIds` | `subscriptionIds` | `List<String>` |
| `type` | `type` | `String` |
| `name` | `name` | `String` |
| `parameters` | `parameters` | `List<obu>` |
| `details` | `details` | `String` |
| `image` | `image` | `String` |

### `wkw`

`ru/gazprombank/android/mobilebank/wkw.java` - class

| Field | JSON | Type |
|---|---|---|
| `categoryCode` | `categoryCode` | `String` |
| `iconBackgroundColorToken` | `iconBackgroundColorToken` | `String` |
| `iconBackgroundColor` | `iconBackgroundColor` | `String` |
| `iconColor` | `iconColor` | `String` |
| `fileCode` | `fileCode` | `String` |
| `widgetFileCode` | `widgetFileCode` | `String` |
| `typeCode` | `typeCode` | `String` |

### `wna0`

`ru/gazprombank/android/mobilebank/wna0.java` - class

| Field | JSON | Type |
|---|---|---|
| `msisdn` | `msisdn` | `String` |
| `subscriberId` | `subscriberId` | `String` |
| `tariffPlanId` | `tariffPlanId` | `String` |
| `subscriberFee` | `subscriberFee` | `List<xrc0>` |

### `wnj`

`ru/gazprombank/android/mobilebank/wnj.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `icc` | `icc` | `String` |
| `cardMask` | `cardMask` | `String` |
| `cardHash` | `cardHash` | `String` |
| `loyaltyEndDate` | `loyaltyEndDate` | `String` |
| `gpbGuid` | `gpbGuid` | `String` |
| `msisdn` | `msisdn` | `String` |
| `channel` | `channel` | `String` |
| `changeReason` | `changeReason` | `String` |
| `subscriberId` | `subscriberId` | `String` |
| `loyaltyStartDate` | `loyaltyStartDate` | `String` |

### `wokmmpLLzHmYxZqLoXxPVlr`

`ru/gazprombank/android/mobilebank/wokmmpLLzHmYxZqLoXxPVlr.java` - class

| Field | JSON | Type |
|---|---|---|
| `image` | `image` | `Sj2Y6B6ihFF28F0` |
| `title` | `title` | `String` |
| `description` | `description` | `String` |
| `items` | `items` | `List<ODRSDPQdSR9ySWwE7RUOjvgaY>` |

### `wqc0`

`ru/gazprombank/android/mobilebank/wqc0.java` - class

| Field | JSON | Type |
|---|---|---|
| `uuid` | `uuid` | `String` |
| `programBenefitsDetail` | `programBenefitsDetail` | `ow10` |
| `programBenefits` | `programBenefits` | `List<rw10>` |
| `colorTextLink` | `colorTextLink` | `String` |
| `subTab` | `subTab` | `String` |
| `subTabStatus` | `subTabStatus` | `String` |
| `textLink` | `textLink` | `String` |

### `WQCKnz1AYXmLrostxkVuTJDQ50`

`ru/gazprombank/android/mobilebank/WQCKnz1AYXmLrostxkVuTJDQ50.java` - class

| Field | JSON | Type |
|---|---|---|
| `informerTitle` | `informerTitle` | `String` |
| `statuses` | `statuses` | `List<dYCxtan7ZWiRjt0FrYyn3LfHIjmxX>` |
| `informerButton` | `informerButton` | `String` |
| `title` | `title` | `String` |
| `buttonTitle` | `buttonTitle` | `String` |

### `wqn`

`ru/gazprombank/android/mobilebank/wqn.java` - class

| Field | JSON | Type |
|---|---|---|
| `cards` | `payment.payerProduct.extId` | `yx00` |
| `metalAccount` | `payment.payerMetalAccount.extId` | `yx00` |
| `partnerName` | `partner.name` | `tdi0` |

### `Writer`

`okhttp3/internal/http2/Hpack.java` - class

| Field | JSON | Type |
|---|---|---|
| `dynamicTable` | `dynamicTable` | `Header[]` |
| `dynamicTableByteCount` | `dynamicTableByteCount` | `int` |
| `emitDynamicTableSizeUpdate` | `emitDynamicTableSizeUpdate` | `boolean` |
| `headerCount` | `headerCount` | `int` |
| `headerTableSizeSetting` | `headerTableSizeSetting` | `int` |
| `maxDynamicTableByteCount` | `maxDynamicTableByteCount` | `int` |
| `nextHeaderIndex` | `nextHeaderIndex` | `int` |
| `out` | `out` | `Buffer` |
| `smallestHeaderTableSizeSetting` | `smallestHeaderTableSizeSetting` | `int` |
| `useCompression` | `useCompression` | `boolean` |

### `wtk`

`ru/gazprombank/android/mobilebank/wtk.java` - class

| Field | JSON | Type |
|---|---|---|
| `tiles` | `tiles` | `List<stk>` |

### `wtm`

`ru/gazprombank/android/mobilebank/wtm.java` - class

| Field | JSON | Type |
|---|---|---|
| `base` | `base` | `qtm` |
| `realty` | `realty` | `cum` |

### `wuf`

`ru/gazprombank/android/mobilebank/wuf.java` - class

| Field | JSON | Type |
|---|---|---|
| `position` | `position` | `Integer` |
| `calculationType` | `calculationType` | `String` |
| `button` | `button` | `CrUrKONv14urtbMVhC` |
| `items` | `items` | `List<xuf>` |
| `minVersion` | `minVersion` | `String` |
| `maxVersion` | `maxVersion` | `String` |
| `errorText` | `errorText` | `String` |

### `wvhYaG23xcGF3pl9JgoblccO78tr`

`ru/gazprombank/android/mobilebank/wvhYaG23xcGF3pl9JgoblccO78tr.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `items` | `items` | `List<Q6HguFLYzvfxyHIuLi>` |

### `ww60`

`ru/gazprombank/android/mobilebank/ww60.java` - class

| Field | JSON | Type |
|---|---|---|
| `buttonName` | `buttonName` | `String` |
| `title` | `title` | `String` |
| `description` | `description` | `String` |
| `details` | `details` | `List<uw60>` |

### `wy6`

`ru/gazprombank/android/mobilebank/wy6.java` - class

| Field | JSON | Type |
|---|---|---|
| `data` | `data` | `CrUrKONv14urtbMVhC` |
| `meta` | `meta` | `Hxp7cgpylxLOkTXDOpqpVUo71` |

### `WyA78rtdCj`

`ru/gazprombank/android/mobilebank/WyA78rtdCj.java` - class

| Field | JSON | Type |
|---|---|---|
| `publicKey` | `publicKey` | `String` |
| `orderId` | `orderId` | `String` |

### `wyr`

`ru/gazprombank/android/mobilebank/wyr.java` - class

| Field | JSON | Type |
|---|---|---|
| `text` | `text` | `String` |
| `icon` | `icon` | `sgh0` |

### `wz6`

`ru/gazprombank/android/mobilebank/wz6.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `message` | `message` | `String` |
| `displayMessage` | `displayMessage` | `String` |
| `instruments` | `instruments` | `kif` |

### `wz70`

`ru/gazprombank/android/mobilebank/wz70.java` - class

| Field | JSON | Type |
|---|---|---|
| `categories` | `scenarios` | `List<xz70>` |

### `x07`

`ru/gazprombank/android/mobilebank/x07.java` - class

| Field | JSON | Type |
|---|---|---|
| `templates` | `templates` | `List<a17>` |

### `x1`

`ru/gazprombank/android/mobilebank/x1.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `subtitle` | `subtitle` | `String` |
| `items` | `items` | `List<v1>` |

### `x15`

`ru/gazprombank/android/mobilebank/x15.java` - class

| Field | JSON | Type |
|---|---|---|
| `reason` | `reason` | `List<String>` |

### `x180`

`ru/gazprombank/android/mobilebank/x180.java` - class

| Field | JSON | Type |
|---|---|---|
| `popularOnly` | `popularOnly` | `Boolean` |
| `scenarioPossible` | `scenarioPossible` | `List<String>` |

### `x1q`

`ru/gazprombank/android/mobilebank/x1q.java` - class

| Field | JSON | Type |
|---|---|---|
| `legalWeekday` | `legalWeekday` | `String` |
| `physicalDays` | `physicalDays` | `String` |
| `physicalFull` | `physicalFull` | `String` |
| `specialPhysicalWeekday` | `specialPhysicalWeekday` | `String` |
| `physicalWeekday` | `physicalWeekday` | `String` |
| `specialLegalWeekday` | `specialLegalWeekday` | `String` |
| `legalDays` | `legalDays` | `String` |
| `legalFull` | `legalFull` | `String` |
| `physicalHoliday` | `physicalHoliday` | `String` |

### `x1xLqu7ypZEqejT02Fo0xfdiJ`

`ru/gazprombank/android/mobilebank/x1xLqu7ypZEqejT02Fo0xfdiJ.java` - class

| Field | JSON | Type |
|---|---|---|
| `initCode` | `initCode` | `String` |
| `buttons` | `buttons` | `Zkctagjx1U1kkJ6VnnXXJtC7T` |
| `notSelectedBundleErrorText` | `notSelectedBundleErrorText` | `String` |

### `x3c0`

`ru/gazprombank/android/mobilebank/x3c0.java` - class

| Field | JSON | Type |
|---|---|---|
| `stepGrn` | `stepGrnOsago` | `String` |
| `stepConfirmation` | `stepConfirmationOsago` | `String` |
| `stepDrivers` | `stepDriversOsago` | `String` |
| `stepOwner` | `stepOwnerOsago` | `String` |
| `stepVehicle` | `stepVehicleOsago` | `String` |
| `stepVehicleDocuments` | `stepVehicleDocumentsOsago` | `String` |
| `stepInsurant` | `stepInsurantOsago` | `String` |

### `X3wEjthzXdUQfsR2msIH0x`

`ru/gazprombank/android/mobilebank/X3wEjthzXdUQfsR2msIH0x.java` - class

| Field | JSON | Type |
|---|---|---|
| `creditProfiles` | `creditProfiles` | `List<mlRL07QXjPFuVka3b>` |
| `currentPageNumber` | `currentPageNumber` | `Integer` |
| `totalPagesCount` | `totalPagesCount` | `Integer` |
| `totalCount` | `totalCount` | `Integer` |

### `x5n`

`ru/gazprombank/android/mobilebank/x5n.java` - class

| Field | JSON | Type |
|---|---|---|
| `products` | `products` | `List<q5n>` |

### `x6r`

`ru/gazprombank/android/mobilebank/x6r.java` - class

| Field | JSON | Type |
|---|---|---|
| `pagination` | `pagination` | `cxt` |
| `operations` | `operations` | `List<fgr>` |

### `x710`

`ru/gazprombank/android/mobilebank/x710.java` - class

| Field | JSON | Type |
|---|---|---|
| `key` | `key` | `String` |
| `value` | `value` | `String` |

### `x7dayuwlPyw6BVC1t6Fi1mtqlWW`

`ru/gazprombank/android/mobilebank/x7dayuwlPyw6BVC1t6Fi1mtqlWW.java` - class

| Field | JSON | Type |
|---|---|---|
| `isCreditCards` | `isCreditCards` | `boolean` |

### `x8a0`

`ru/gazprombank/android/mobilebank/x8a0.java` - class

| Field | JSON | Type |
|---|---|---|
| `text` | `text` | `String` |
| `color` | `color` | `String` |

### `X8Dt8OKv9pC2xN7hZvaOKN5`

`ru/gazprombank/android/mobilebank/X8Dt8OKv9pC2xN7hZvaOKN5.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `String` |
| `isFilled` | `isFilled` | `boolean` |

### `x970`

`ru/gazprombank/android/mobilebank/x970.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `extId` | `extId` | `String` |
| `typeName` | `typeName` | `String` |
| `maskNum` | `maskNum` | `String` |
| `device` | `device` | `String` |
| `connectionDate` | `connectionDate` | `String` |
| `account` | `account` | `String` |

### `x9a0`

`ru/gazprombank/android/mobilebank/x9a0.java` - class

| Field | JSON | Type |
|---|---|---|
| `visible` | `visible` | `Boolean` |
| `explicationInfoMore` | `explicationInfoMore` | `qaa0` |
| `dependencies` | `dependencies` | `List<w9a0>` |
| `makeGroupSum` | `makeGroupSum` | `Boolean` |
| `limit` | `limit` | `Double` |
| `position` | `position` | `Integer` |
| `validateGroup` | `validateGroup` | `List<xci0>` |
| `title` | `title` | `String` |
| `subtitle` | `subtitle` | `String` |

### `x9m`

`ru/gazprombank/android/mobilebank/x9m.java` - class

| Field | JSON | Type |
|---|---|---|
| `categories` | `categories` | `List<String>` |
| `brandId` | `brandId` | `String` |

### `x9r`

`ru/gazprombank/android/mobilebank/x9r.java` - class

| Field | JSON | Type |
|---|---|---|
| `operation` | `operation` | `y9r` |
| `screen` | `screen` | `bar` |

### `xa10`

`ru/gazprombank/android/mobilebank/xa10.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `productId` | `String` |
| `isSafe` | `isSafe` | `boolean` |

### `xaa0`

`ru/gazprombank/android/mobilebank/xaa0.java` - class

| Field | JSON | Type |
|---|---|---|
| `promoProductName` | `promoProductName` | `String` |
| `promoSubtitleTexts` | `promoSubtitleTexts` | `List<zaa0>` |
| `navbarRateSuffix` | `navbarRateSuffix` | `String` |
| `promoHeaderRatePrefix` | `promoHeaderRatePrefix` | `String` |
| `promoHeaderRateSuffix` | `promoHeaderRateSuffix` | `String` |
| `navbarRatePrefix` | `navbarRatePrefix` | `String` |

### `xae0`

`ru/gazprombank/android/mobilebank/xae0.java` - class

| Field | JSON | Type |
|---|---|---|
| `name` | `name` | `String` |
| `badge` | `badge` | `List<pae0>` |
| `displayPriceStrike` | `displayPriceStrike` | `String` |
| `priority` | `priority` | `Integer` |
| `mnp` | `mnp` | `String` |
| `sms` | `sms` | `wae0` |
| `subtitle` | `subtitle` | `String` |
| `displayPrice` | `displayPrice` | `String` |
| `payPeriod` | `payPeriod` | `List<gbe0>` |
| `color` | `color` | `String` |
| `conditions` | `conditions` | `List<tae0>` |
| `privilege` | `privilege` | `List<hbe0>` |
| `min` | `min` | `wae0` |
| `internet` | `internet` | `wae0` |

### `xb90`

`ru/gazprombank/android/mobilebank/xb90.java` - class

| Field | JSON | Type |
|---|---|---|
| `name` | `name` | `String` |
| `url` | `url` | `String` |

### `XbgA7URGqRp94O`

`ru/gazprombank/android/mobilebank/XbgA7URGqRp94O.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `name` | `name` | `String` |
| `department` | `department` | `cNVtlj1Gmp5ejcZZmAYoH9BXW` |

### `xci0`

`ru/gazprombank/android/mobilebank/xci0.java` - class

| Field | JSON | Type |
|---|---|---|
| `groupId` | `groupId` | `Integer` |
| `makeGroup` | `makeGroup` | `String` |

### `Xd7klbzppQODhKfUbi2zymK`

`ru/gazprombank/android/mobilebank/Xd7klbzppQODhKfUbi2zymK.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `insuranceActionsBlock` | `insuranceActionsBlock` | `pHeiHYwijCZa3yVr9utlZa5kZSzyF` |
| `supportInfo` | `supportInfo` | `List<NDUQwhMaU7>` |
| `documents` | `documents` | `List<AtFoSR7yA4wVKGII>` |
| `generalInformation` | `generalInformation` | `qg05leRfL59TNvA7nrz9k4WQ` |
| `insuranceName` | `insuranceName` | `String` |
| `contacts` | `contacts` | `List<m1zaeMiNWIQa5mF>` |
| `pendingPaymentMessage` | `pendingPaymentMessage` | `String` |
| `status` | `status` | `CreditCardInsuranceStatusDto` |

### `XdjFastq2Gr5EwFLbPelB`

`ru/gazprombank/android/mobilebank/XdjFastq2Gr5EwFLbPelB.java` - class

| Field | JSON | Type |
|---|---|---|
| `accounts` | `accounts` | `List<CrUrKONv14urtbMVhC>` |

### `xe20`

`ru/gazprombank/android/mobilebank/xe20.java` - class

| Field | JSON | Type |
|---|---|---|
| `displayName` | `displayName` | `String` |
| `value` | `value` | `String` |
| `example` | `example` | `String` |

### `xfs`

`ru/gazprombank/android/mobilebank/xfs.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `benefit` | `benefit` | `boolean` |

### `xfw`

`ru/gazprombank/android/mobilebank/xfw.java` - class

| Field | JSON | Type |
|---|---|---|
| `planAmount` | `planAmount` | `long` |
| `categoryId` | `categoryId` | `String` |
| `isCustom` | `isCustom` | `boolean` |

### `XgQCMwonUYGPA`

`ru/gazprombank/android/mobilebank/XgQCMwonUYGPA.java` - class

| Field | JSON | Type |
|---|---|---|
| `continueText` | `continueButton` | `String` |

### `xgr`

`ru/gazprombank/android/mobilebank/xgr.java` - class

| Field | JSON | Type |
|---|---|---|
| `categoryName` | `categoryName` | `String` |
| `modifiedCategoryId` | `modifiedCategoryId` | `String` |
| `automationRuleId` | `automationRuleId` | `String` |
| `automationRule` | `automationRule` | `PQ8gVEPxzsQccqp` |

### `xhx`

`ru/gazprombank/android/mobilebank/xhx.java` - class

| Field | JSON | Type |
|---|---|---|
| `filter` | `filter` | `nix` |

### `xia0`

`ru/gazprombank/android/mobilebank/xia0.java` - class

| Field | JSON | Type |
|---|---|---|
| `signCodeRequest` | `signCodeRequest` | `String` |
| `stage` | `stage` | `String` |
| `inputs` | `inputs` | `List<Input>` |

### `xj90`

`ru/gazprombank/android/mobilebank/xj90.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `name` | `name` | `String` |

### `xjn`

`ru/gazprombank/android/mobilebank/xjn.java` - class

| Field | JSON | Type |
|---|---|---|
| `includeHidden` | `includeHidden` | `boolean` |
| `products` | `products` | `List<CrUrKONv14urtbMVhC>` |
| `isCache` | `isCache` | `Boolean` |

### `XJyPJtqxHZoKIyeWTmqKH`

`ru/gazprombank/android/mobilebank/XJyPJtqxHZoKIyeWTmqKH.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `cost` | `cost` | `String` |

### `xkvqK75O13`

`ru/gazprombank/android/mobilebank/xkvqK75O13.java` - class

| Field | JSON | Type |
|---|---|---|
| `filter` | `filter` | `poEpDgzze8` |

### `Xn2K9io56TT9tdtE8PPjEJGLRZ8v`

`ru/gazprombank/android/mobilebank/Xn2K9io56TT9tdtE8PPjEJGLRZ8v.java` - class

| Field | JSON | Type |
|---|---|---|
| `steps` | `steps` | `sJZAY15P3ZpovH6yaM` |

### `XP5DuJimpGKeeLgPhfEpYG`

`ru/gazprombank/android/mobilebank/XP5DuJimpGKeeLgPhfEpYG.java` - class

| Field | JSON | Type |
|---|---|---|
| `rightValue` | `rightValue` | `String` |
| `illustrationRight` | `illustrationRight` | `String` |
| `endDate` | `endDate` | `String` |
| `descriptionMinError` | `descriptionMinError` | `String` |
| `dynamicTitleColor` | `dynamicTitleColor` | `String` |
| `type` | `type` | `String` |
| `iconRight` | `iconRight` | `String` |
| `progressBar` | `progressbar` | `String` |
| `actionType` | `action` | `ReUetWldwsWE` |
| `descriptionMaxError` | `descriptionMaxError` | `String` |
| `numberBackgroundColor` | `numberBackgroundColor` | `String` |
| `rightDescription` | `rightDescription` | `String` |
| `iconColor` | `iconColor` | `String` |
| `tooltip` | `tooltip` | `String` |
| `dynamicTitle` | `dynamicTitle` | `String` |
| `icon` | `icon` | `String` |
| `description` | `description` | `String` |
| `hint` | `hint` | `ot9` |
| `image` | `image` | `String` |
| `title` | `title` | `String` |
| `options` | `options` | `List<itg>` |
| `step` | `step` | `String` |
| `links` | `links` | `List<vbi>` |
| `numberColor` | `numberColor` | `String` |
| `max` | `max` | `String` |
| `defaultValue` | `defaultValue` | `String` |
| `illustrationLeft` | `illustrationLeft` | `String` |
| `code` | `code` | `String` |
| `id` | `id` | `String` |
| `value` | `value` | `String` |
| `number` | `number` | `String` |
| `leftValue` | `leftValue` | `String` |
| `subtitleColor` | `subtitleColor` | `String` |
| `backgroundColor` | `backgroundColor` | `String` |
| `titleColor` | `titleColor` | `String` |
| `placeholder` | `placeholder` | `String` |
| `leftDescription` | `leftDescription` | `String` |
| `subtitle` | `subtitle` | `String` |
| `min` | `min` | `String` |

### `xp60`

`ru/gazprombank/android/mobilebank/xp60.java` - class

| Field | JSON | Type |
|---|---|---|
| `meta` | `meta` | `MetaChannelInfo` |
| `data` | `data` | `T` |

### `xq`

`ru/gazprombank/android/mobilebank/xq.java` - class

| Field | JSON | Type |
|---|---|---|
| `accessKey` | `accessKey` | `String` |
| `isNativeStart` | `isNativeStart` | `Boolean` |

### `xqn`

`ru/gazprombank/android/mobilebank/xqn.java` - class

| Field | JSON | Type |
|---|---|---|
| `providers` | `partnerId` | `edr` |
| `availablePartners` | `availablePartners` | `List<mdu>` |

### `xr40`

`ru/gazprombank/android/mobilebank/xr40.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `int` |
| `name` | `name` | `String` |

### `xr70`

`ru/gazprombank/android/mobilebank/xr70.java` - class

| Field | JSON | Type |
|---|---|---|
| `suggestions` | `suggestions` | `List<cyc0>` |

### `xrc0`

`ru/gazprombank/android/mobilebank/xrc0.java` - class

| Field | JSON | Type |
|---|---|---|
| `msisdn` | `msisdn` | `String` |
| `date` | `date` | `long` |
| `sum` | `summ` | `String` |
| `currency` | `currency` | `String` |

### `xs50`

`ru/gazprombank/android/mobilebank/xs50.java` - class

| Field | JSON | Type |
|---|---|---|
| `name` | `name` | `String` |
| `requestError` | `requestError` | `CABwO2puMvcQ` |
| `requestSuccess` | `requestSuccess` | `CABwO2puMvcQ` |
| `callBackTypes` | `callBackTypes` | `List<f59hkZDX1aP6>` |
| `buttonText` | `buttonText` | `String` |
| `title` | `title` | `String` |
| `description` | `description` | `String` |

### `xsd0`

`ru/gazprombank/android/mobilebank/xsd0.java` - class

| Field | JSON | Type |
|---|---|---|
| `settingName` | `settingName` | `String` |
| `adjustments` | `adjustments` | `List<esd0>` |

### `xsg`

`ru/gazprombank/android/mobilebank/xsg.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `String` |
| `actionDetails` | `actionDetails` | `D1p4goqgX81iPqELdyv0` |
| `text` | `text` | `String` |
| `textUrl` | `textUrl` | `String` |
| `action` | `action` | `String` |

### `xSL35q0UtsaeyL`

`ru/gazprombank/android/mobilebank/xSL35q0UtsaeyL.java` - class

| Field | JSON | Type |
|---|---|---|
| `label` | `label` | `String` |
| `info` | `info` | `PhWZR91b5kYb2UKYf6nh8Z` |
| `steps` | `steps` | `nkLbvdyJSa9` |
| `actionButton` | `actionButton` | `Dh8DVpnmoVFmoN` |

### `XuDpQxsi03`

`ru/gazprombank/mobile/bank/feature_credit_card_detail_info/data/models/CardDetails.java` - class

| Field | JSON | Type |
|---|---|---|
| `programName` | `programName` | `String` |

### `XuEKY2dGV830GbmgXEWndTbgb`

`ru/gazprombank/android/mobilebank/XuEKY2dGV830GbmgXEWndTbgb.java` - class

| Field | JSON | Type |
|---|---|---|
| `selectedButton` | `selectedButton` | `String` |
| `nonSelectedButton` | `nonSelectedButton` | `String` |
| `options` | `options` | `List<hfs>` |

### `xuf`

`ru/gazprombank/android/mobilebank/xuf.java` - class

| Field | JSON | Type |
|---|---|---|
| `insuranceCode` | `insuranceCode` | `String` |
| `profits` | `profits` | `List<CrUrKONv14urtbMVhC>` |
| `link` | `link` | `maa0` |
| `bottomSheetId` | `bottomSheetId` | `String` |
| `selected` | `selected` | `Boolean` |
| `position` | `position` | `Integer` |
| `tag` | `tag` | `laa0.CrUrKONv14urtbMVhC` |
| `titleStyled` | `titleStyled` | `List<Hxp7cgpylxLOkTXDOpqpVUo71>` |
| `title` | `title` | `String` |
| `subtitle` | `subtitle` | `String` |

### `xv6`

`ru/gazprombank/android/mobilebank/xv6.java` - class

| Field | JSON | Type |
|---|---|---|
| `file` | `file` | `CrUrKONv14urtbMVhC` |

### `xvl`

`ru/gazprombank/android/mobilebank/xvl.java` - class

| Field | JSON | Type |
|---|---|---|
| `productStatus` | `difstatus` | `awl` |
| `migrationStatus` | `migrationStatus` | `String` |

### `xw00`

`ru/gazprombank/android/mobilebank/xw00.java` - class

| Field | JSON | Type |
|---|---|---|
| `referralProgramProduct` | `referralProgramProduct` | `Hxp7cgpylxLOkTXDOpqpVUo71` |
| `referralProgramInformation` | `referralProgramInformation` | `CrUrKONv14urtbMVhC` |

### `xw6`

`ru/gazprombank/android/mobilebank/xw6.java` - class

| Field | JSON | Type |
|---|---|---|
| `deviceId` | `deviceId` | `String` |
| `cbdcMessage` | `cbdcMessage` | `String` |
| `fingerprint` | `fingerprint` | `String` |
| `walletId` | `participantWalletId` | `String` |
| `clientId` | `participantId` | `String` |

### `xWdBgnyYGEPq6`

`ru/gazprombank/android/mobilebank/xWdBgnyYGEPq6.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `int` |
| `header` | `header` | `String` |
| `answers` | `answers` | `List<jJwidD6ZqQJNzGHEMoYmQMCm>` |

### `XwrjolkOdw`

`ru/gazprombank/android/mobilebank/XwrjolkOdw.java` - class

| Field | JSON | Type |
|---|---|---|
| `tooltip` | `tooltip` | `String` |
| `price` | `price` | `double` |
| `currency` | `currency` | `int` |
| `date` | `date` | `String` |

### `xy20`

`ru/gazprombank/android/mobilebank/xy20.java` - class

| Field | JSON | Type |
|---|---|---|
| `appealId` | `id` | `Long` |
| `caseNumber` | `number` | `Long` |
| `alertLine` | `cflLine` | `Long` |
| `alertId` | `alertId` | `Long` |
| `queueId` | `t` | `Long` |
| `communicationId` | `communicationId` | `Long` |
| `date` | `date` | `String` |
| `uniqueEventId1` | `e1` | `Long` |
| `uniqueEventId2` | `e2` | `Long` |

### `xy6`

`ru/gazprombank/android/mobilebank/xy6.java` - class

| Field | JSON | Type |
|---|---|---|
| `clients` | `clients` | `List<xvl>` |

### `xylIGF0hJv`

`ru/gazprombank/android/mobilebank/xylIGF0hJv.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `questions` | `questions` | `List<xWdBgnyYGEPq6>` |
| `benefits` | `benefits` | `List<psL88nWJVTukBPjnhbfg8QO>` |
| `text` | `text` | `String` |
| `benefitsHeader` | `benefitsHeader` | `String` |
| `questionsHeader` | `questionsHeader` | `String` |

### `xyr`

`ru/gazprombank/android/mobilebank/xyr.java` - class

| Field | JSON | Type |
|---|---|---|
| `merchantPurchases` | `merchantPurchases` | `zyr` |
| `cashback` | `cashback` | `yyr` |

### `xz6`

`ru/gazprombank/android/mobilebank/xz6.java` - class

| Field | JSON | Type |
|---|---|---|
| `productCode` | `product` | `String` |
| `meta` | `meta` | `rol` |
| `productBlocks` | `productBlocks` | `List<gk00>` |
| `confirmation` | `confirmation` | `String` |
| `button` | `button` | `vm00` |
| `displayName` | `displayName` | `String` |
| `buttonsGroup` | `buttonsGroup` | `List<vm00>` |
| `description` | `description` | `String` |
| `imageUrl` | `imageUrl` | `String` |

### `xz70`

`ru/gazprombank/android/mobilebank/xz70.java` - class

| Field | JSON | Type |
|---|---|---|
| `categoryCode` | `categoryCode` | `String` |
| `paginate` | `paginate` | `yz70` |
| `scenarios` | `records` | `List<zz70>` |

### `y07`

`ru/gazprombank/android/mobilebank/y07.java` - class

| Field | JSON | Type |
|---|---|---|
| `status` | `status` | `String` |
| `description` | `description` | `String` |

### `y15`

`ru/gazprombank/android/mobilebank/y15.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `String` |
| `subType` | `subType` | `String` |
| `card` | `card` | `CrUrKONv14urtbMVhC` |

### `y3e0`

`ru/gazprombank/android/mobilebank/y3e0.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `type` | `type` | `String` |

### `y4n`

`ru/gazprombank/android/mobilebank/y4n.java` - class

| Field | JSON | Type |
|---|---|---|
| `carousel` | `carousel` | `List<String>` |
| `attemptCount` | `numberAttempts` | `Integer` |
| `attemptTime` | `attemptTime` | `Integer` |

### `y7q`

`ru/gazprombank/android/mobilebank/y7q.java` - class

| Field | JSON | Type |
|---|---|---|
| `directorate` | `directorate` | `b6ZD7ALEfB6gaBKB6VoajXpOW` |
| `openDate` | `openDate` | `String` |
| `workloadInfo` | `workloadInfo` | `gvj0` |
| `bank` | `bank` | `WcdPmLaxiwc7uW` |
| `isUto` | `isUto` | `Boolean` |
| `isBiometric` | `isBiometric` | `Boolean` |
| `isFunctioning` | `isFunctioning` | `Boolean` |
| `isAccessibility` | `isAccessibility` | `Boolean` |
| `isPremium` | `isPremium` | `Boolean` |
| `closeDate` | `closeDate` | `String` |
| `services` | `services` | `List<l3q>` |
| `distance` | `distance` | `Integer` |
| `geolocation` | `geolocation` | `lv6` |
| `address` | `address` | `bup` |
| `isPhys` | `isPhys` | `Boolean` |
| `vspCode` | `vspCode` | `String` |
| `schedules` | `schedules` | `List<Object>` |
| `isAtmPresence` | `isAtmPresence` | `Boolean` |
| `forDisabled` | `forDisabled` | `Boolean` |
| `isEsiaCenter` | `isEsiaCenter` | `Boolean` |
| `limitedMobilityConditions` | `limitedMobilityConditions` | `List<q8i>` |
| `schedule` | `schedule` | `x1q` |
| `isParking` | `isParking` | `Boolean` |
| `isAppointment` | `isAppointment` | `Boolean` |
| `isJuric` | `isJuric` | `Boolean` |
| `isPersonalManager` | `isPersonalManager` | `Boolean` |
| `mail` | `mail` | `List<Object>` |
| `limitedMobilityCondition` | `limitedMobilityCondition` | `String` |
| `isSelfService` | `isSelfService` | `Boolean` |
| `dutyOffices` | `dutyOffices` | `List<Object>` |
| `phone` | `phone` | `List<Object>` |
| `moscowTimeDifference` | `moscowTimeDifference` | `String` |
| `notice` | `notice` | `String` |

### `y8a0`

`ru/gazprombank/android/mobilebank/y8a0.java` - class

| Field | JSON | Type |
|---|---|---|
| `position` | `position` | `Integer` |
| `alias` | `alias` | `String` |
| `bannerToShow` | `bannerToShow` | `String` |

### `y8Gn1QWo8Ua2Oxrd`

`ru/gazprombank/android/mobilebank/y8Gn1QWo8Ua2Oxrd.java` - class

| Field | JSON | Type |
|---|---|---|
| `discountRateInfo` | `discountRateInfo` | `a2` |
| `draftInfo` | `draftInfo` | `qr` |
| `sliderSumStep` | `sliderSumStep` | `int` |
| `promo` | `promo` | `uh20` |
| `relationOrderId` | `relationOrderId` | `String` |
| `serviceBundles` | `serviceBundles` | `List<z890>` |
| `additionalButton` | `additionalButton` | `YMIMczlPrhnWkMm6K` |
| `scenarioId` | `scenarioId` | `String` |
| `calcStrategy` | `calcStrategy` | `String` |
| `isPacketPreapprovedType` | `isPacketPreapprovedType` | `Boolean` |
| `preapprovedFlag` | `preapprovedFlag` | `Boolean` |
| `refinance` | `refinance` | `o150` |
| `sliderTermStep` | `sliderTermStep` | `int` |
| `productBundles` | `productBundles` | `List<tm00>` |
| `tariffUrl` | `tariffUrl` | `String` |
| `allAvailableOptions` | `allAvailableOptions` | `eK7RimoIECUD2OVWxGsYl0n` |
| `services` | `services` | `List<UqrJPrxYglE8O2jEOys9yRayHf>` |
| `optionsAgreement` | `optionsAgreement` | `tfs` |
| `effectiveRate` | `effectiveRate` | `d23` |
| `initSum` | `initSum` | `int` |
| `discountResponse` | `discount` | `f2` |
| `initTerm` | `initTerm` | `int` |

### `y970`

`ru/gazprombank/android/mobilebank/y970.java` - class

| Field | JSON | Type |
|---|---|---|
| `bindings` | `bindings` | `List<x970>` |

### `y9a0`

`ru/gazprombank/android/mobilebank/y9a0.java` - class

| Field | JSON | Type |
|---|---|---|
| `filterCurrency` | `filterCurrency` | `List<z9a0>` |
| `filterProducts` | `filterProducts` | `List<waa0>` |
| `filterTerms` | `filterTerm` | `List<waa0>` |

### `y9m`

`ru/gazprombank/android/mobilebank/y9m.java` - class

| Field | JSON | Type |
|---|---|---|
| `models` | `models` | `List<s9m>` |

### `y9r`

`ru/gazprombank/android/mobilebank/y9r.java` - class

| Field | JSON | Type |
|---|---|---|
| `operationExtId` | `operationExtId` | `String` |
| `amount` | `amount` | `zmkTOpLAyUM` |
| `isSbp` | `isSbp` | `Boolean` |
| `operationDate` | `operationDate` | `String` |
| `direction` | `direction` | `String` |
| `code` | `code` | `String` |
| `authTimestamp` | `authTimestamp` | `long` |
| `icon` | `icon` | `z5r` |
| `title` | `title` | `String` |
| `purpose` | `purpose` | `String` |
| `status` | `status` | `z9r` |
| `subTitle` | `subTitle` | `String` |
| `accountId` | `accountId` | `String` |
| `bankCode` | `bankCode` | `String` |

### `ya90`

`ru/gazprombank/android/mobilebank/ya90.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `screenType` | `screenType` | `String` |

### `yaa0`

`ru/gazprombank/android/mobilebank/yaa0.java` - class

| Field | JSON | Type |
|---|---|---|
| `promoHeader` | `promoHeader` | `xaa0` |
| `conditionsData` | `conditionsData` | `s9a0` |
| `conditionsInfo` | `conditionsInfo` | `u9a0` |
| `explicationInfo` | `explicationInfo` | `x9a0` |
| `bannerControl` | `bannerControl` | `List<y8a0>` |
| `contractRate` | `contractRate` | `v9a0` |
| `consents` | `consents` | `List<yZX9QP06Yrb8lowyJ>` |
| `benefitsData` | `benefitsData` | `d9a0` |
| `insurances` | `insurances` | `List<wuf>` |
| `uniBlocks` | `uniBlocks` | `List<eba0>` |
| `calculatorInfo` | `calculatorInfo` | `k9a0` |
| `bannerPromo` | `bannerPromo` | `List<b9a0>` |

### `yb50`

`ru/gazprombank/android/mobilebank/yb50.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `String` |
| `action` | `action` | `String` |

### `ye20`

`ru/gazprombank/android/mobilebank/ye20.java` - class

| Field | JSON | Type |
|---|---|---|
| `icon` | `icon` | `String` |
| `name` | `name` | `String` |
| `teaser` | `teaser` | `String` |

### `ye6`

`ru/gazprombank/android/mobilebank/ye6.java` - class

| Field | JSON | Type |
|---|---|---|
| `rawId` | `rawId` | `String` |
| `scenarioId` | `scenarioId` | `String` |

### `yEimETtEsKCcaDN6cb4mkekjk77`

`ru/gazprombank/android/mobilebank/yEimETtEsKCcaDN6cb4mkekjk77.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `signed` | `signed` | `boolean` |

### `yf6`

`ru/gazprombank/android/mobilebank/yf6.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `faq` | `faq` | `List<if8>` |
| `benefits` | `benefits` | `List<if8>` |
| `iosAppLink` | `iosAppLink` | `String` |
| `description` | `description` | `String` |
| `imageUrl` | `imageUrl` | `String` |
| `androidAppLink` | `androidAppLink` | `String` |

### `yf6oPmSUgJAPfd4K`

`ru/gazprombank/android/mobilebank/yf6oPmSUgJAPfd4K.java` - class

| Field | JSON | Type |
|---|---|---|
| `values` | `values` | `List<zVda3rGct6jMyjS4TJ99M7MvgOyp>` |

### `yf7`

`ru/gazprombank/android/mobilebank/yf7.java` - class

| Field | JSON | Type |
|---|---|---|
| `requestConsents` | `requestConsents` | `Boolean` |

### `yf9`

`ru/gazprombank/android/mobilebank/yf9.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `location` | `location` | `zf9` |

### `yfLZynup0fepaiiac6zRA`

`ru/gazprombank/android/mobilebank/yfLZynup0fepaiiac6zRA.java` - class

| Field | JSON | Type |
|---|---|---|
| `creditProfileId` | `creditProfileId` | `String` |
| `clientId` | `clientId` | `String` |

### `ygf`

`ru/gazprombank/android/mobilebank/ygf.java` - class

| Field | JSON | Type |
|---|---|---|
| `rate` | `rate` | `double` |
| `minSum` | `minSum` | `double` |
| `maxSum` | `maxSum` | `double` |

### `ygr`

`ru/gazprombank/android/mobilebank/ygr.java` - class

| Field | JSON | Type |
|---|---|---|
| `categoryId` | `categoryId` | `String` |
| `operationId` | `operationId` | `String` |
| `authTimestamp` | `authTimestamp` | `long` |
| `isCustom` | `isCustom` | `boolean` |

### `yh00`

`ru/gazprombank/android/mobilebank/yh00.java` - class

| Field | JSON | Type |
|---|---|---|
| `uuid` | `uuid` | `String` |
| `detailInfoBanners` | `detailInfoBanners` | `List<IjCucFVZfe>` |
| `colorDescription` | `colorDescription` | `String` |
| `description` | `description` | `String` |
| `colorBackground` | `colorBackground` | `String` |
| `title` | `title` | `String` |
| `colorTitle` | `colorTitle` | `String` |
| `bannerImage` | `bannerImage` | `String` |

### `yhe`

`ru/gazprombank/android/mobilebank/yhe.java` - class

| Field | JSON | Type |
|---|---|---|
| `typeCode` | `typeCode` | `String` |
| `categoryCode` | `categoryCode` | `String` |
| `fileCode` | `fileCode` | `String` |

### `yhq`

`ru/gazprombank/android/mobilebank/yhq.java` - class

| Field | JSON | Type |
|---|---|---|
| `meta` | `meta` | `MetaChannelInfo` |

### `yhx`

`ru/gazprombank/android/mobilebank/yhx.java` - class

| Field | JSON | Type |
|---|---|---|
| `months` | `months` | `List<zhx>` |
| `debitSumAverage` | `debitSumAverage` | `Long` |

### `yi40`

`ru/gazprombank/android/mobilebank/yi40.java` - class

| Field | JSON | Type |
|---|---|---|
| `rate` | `rate` | `double` |
| `realEstateRegionCode` | `realEstateRegionCode` | `List<String>` |
| `maxTerm` | `maxTerm` | `int` |
| `minSum` | `minSum` | `double` |
| `maxSum` | `maxSum` | `double` |
| `minTerm` | `minTerm` | `int` |

### `yia0`

`ru/gazprombank/android/mobilebank/yia0.java` - class

| Field | JSON | Type |
|---|---|---|
| `signCodeRequest` | `signCodeRequest` | `String` |
| `signCode` | `signCode` | `String` |

### `YIMbfX7I71CxG0XGKlpg1L4QGvu`

`ru/gazprombank/android/mobilebank/YIMbfX7I71CxG0XGKlpg1L4QGvu.java` - class

| Field | JSON | Type |
|---|---|---|
| `rate` | `rate` | `double` |
| `maxTerm` | `maxTerm` | `int` |
| `minTerm` | `minTerm` | `int` |
| `baseRate` | `baseRate` | `double` |
| `minSum` | `minSum` | `double` |
| `maxSum` | `maxSum` | `double` |

### `yiu`

`ru/gazprombank/android/mobilebank/yiu.java` - class

| Field | JSON | Type |
|---|---|---|
| `uuid` | `uuid` | `String` |
| `partnerBanners` | `partnerBanners` | `List<udu>` |
| `action` | `action` | `Action` |
| `title` | `title` | `String` |
| `titleStyle` | `titleStyle` | `String` |
| `backgroundStyle` | `backgroundStyle` | `String` |

### `yIuGP7sVlzsYDvcqEKeX3K9iV`

`ru/gazprombank/android/mobilebank/yIuGP7sVlzsYDvcqEKeX3K9iV.java` - class

| Field | JSON | Type |
|---|---|---|
| `subscriptions` | `subscriptions` | `List<utc0>` |

### `yj90`

`ru/gazprombank/android/mobilebank/yj90.java` - class

| Field | JSON | Type |
|---|---|---|
| `card` | `card` | `uj90` |
| `rates` | `rates` | `List<Object>` |

### `yln`

`ru/gazprombank/android/mobilebank/yln.java` - class

| Field | JSON | Type |
|---|---|---|
| `header` | `header` | `String` |
| `baseInfo` | `baseInfo` | `List<h310>` |
| `contractCreatedAt` | `contractCreatedAt` | `String` |
| `contractNumber` | `contractNumber` | `String` |
| `state` | `state` | `String` |
| `policyStatus` | `policyStatus` | `iwy` |
| `description` | `description` | `String` |

### `ylz`

`ru/gazprombank/android/mobilebank/ylz.java` - class

| Field | JSON | Type |
|---|---|---|
| `insuranceInfo` | `insuranceInfo` | `Zrfra1t6iUDdZ6tWkaNI` |
| `insuranceNew` | `insuranceNew` | `dn3Mz87n8Q1m9TgIWgDZ` |
| `footer` | `footer` | `String` |

### `YMIMczlPrhnWkMm6K`

`ru/gazprombank/android/mobilebank/YMIMczlPrhnWkMm6K.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `link` | `link` | `String` |

### `yn30`

`ru/gazprombank/android/mobilebank/yn30.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `Integer` |
| `code` | `code` | `String` |
| `url` | `url` | `String` |
| `name` | `name` | `String` |
| `toggles` | `toggles` | `List<String>` |
| `deepLink` | `dpLink` | `String` |

### `yNMwVCyvMA4JnE2hNGbZCOg7`

`ru/gazprombank/android/mobilebank/yNMwVCyvMA4JnE2hNGbZCOg7.java` - class

| Field | JSON | Type |
|---|---|---|
| `productCode` | `product_code` | `String` |
| `keywords` | `keywords` | `String` |

### `yon`

`ru/gazprombank/android/mobilebank/yon.java` - class

| Field | JSON | Type |
|---|---|---|
| `header` | `header` | `String` |
| `categories` | `categories` | `List<rln>` |

### `yoVvK0y7kBzJySd7QgMQML2hqbP`

`ru/gazprombank/android/mobilebank/yoVvK0y7kBzJySd7QgMQML2hqbP.java` - class

| Field | JSON | Type |
|---|---|---|
| `systemName` | `systemName` | `String` |
| `systemVersion` | `systemVersion` | `String` |

### `YPj1u0w4lxutpDhE0Yw`

`ru/gazprombank/android/mobilebank/YPj1u0w4lxutpDhE0Yw.java` - class

| Field | JSON | Type |
|---|---|---|
| `percent` | `percent` | `Double` |
| `state` | `state` | `String` |
| `text` | `text` | `String` |

### `YPWvHklNOL5ZY`

`ru/gazprombank/android/mobilebank/YPWvHklNOL5ZY.java` - class

| Field | JSON | Type |
|---|---|---|
| `currency` | `currency` | `String` |
| `color` | `color` | `String` |
| `note` | `note` | `String` |

### `YQ5HYJxqizDJ9DSixHeMZcxQmc6A`

`ru/gazprombank/android/mobilebank/YQ5HYJxqizDJ9DSixHeMZcxQmc6A.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `schedule` | `schedule` | `List<if70>` |
| `oldUsdInStock` | `oldUsdInStock` | `Boolean` |
| `newUsdInStock` | `newUsdInStock` | `Boolean` |
| `name` | `name` | `String` |
| `address` | `address` | `m8zGvzEZgOf9KcyrqbyL` |
| `cashPreorder` | `cashPreorder` | `Boolean` |

### `YqkjfTkFImMGYy`

`ru/gazprombank/android/mobilebank/YqkjfTkFImMGYy.java` - class

| Field | JSON | Type |
|---|---|---|
| `trustedSender` | `trustedSender` | `String` |
| `documents` | `documents` | `List<aa30A6SkPAF68P>` |
| `name` | `name` | `String` |
| `issuer` | `issuer` | `Ic7OAfWc26HAcIcwT9lSgezl2Rj` |
| `estimatedIncome` | `estimatedIncome` | `double` |
| `insurance` | `insurance` | `f50OKqORplkhmE` |
| `interestRate` | `interestRate` | `double` |
| `contractVersion` | `contractVersion` | `Integer` |
| `interestRateType` | `interestRateType` | `f50OKqORplkhmE` |
| `totalCost` | `totalCost` | `double` |
| `ticker` | `ticker` | `String` |
| `type` | `type` | `f50OKqORplkhmE` |
| `paymentFrequency` | `paymentFrequency` | `f50OKqORplkhmE` |
| `offeringSaleEndDate` | `offeringSaleEndDate` | `String` |
| `quantity` | `quantity` | `double` |
| `redemptionDate` | `redemptionDate` | `String` |
| `contractId` | `contractId` | `String` |
| `earlyRedemption` | `earlyRedemption` | `QRGaOu7ATLW0Ob0C2jZ161LCa0d` |
| `transactionType` | `transactionType` | `String` |
| `accountId` | `accountId` | `String` |
| `currency` | `currency` | `String` |

### `yqn`

`ru/gazprombank/android/mobilebank/yqn.java` - class

| Field | JSON | Type |
|---|---|---|
| `docs` | `docs` | `pe` |

### `yrc0`

`ru/gazprombank/android/mobilebank/yrc0.java` - class

| Field | JSON | Type |
|---|---|---|
| `subscriberFee` | `subscriberFee` | `List<xrc0>` |

### `YrLeJuo25FZdtQqZGSm0oXWA`

`ru/gazprombank/android/mobilebank/YrLeJuo25FZdtQqZGSm0oXWA.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `String` |
| `title` | `title` | `String` |
| `callType` | `callType` | `String` |
| `target` | `target` | `String` |

### `yTfxVbp09RaGVqx4OKmg3K`

`ru/gazprombank/android/mobilebank/yTfxVbp09RaGVqx4OKmg3K.java` - class

| Field | JSON | Type |
|---|---|---|
| `name` | `name` | `String` |
| `code` | `code` | `String` |
| `amount` | `amount` | `zmkTOpLAyUM` |
| `currency` | `currency` | `List<WfIIuF885utsO3cy7fU6NKSeel>` |

### `YTfxYmDq5Hq9qXpDxBc`

`ru/gazprombank/android/mobilebank/YTfxYmDq5Hq9qXpDxBc.java` - class

| Field | JSON | Type |
|---|---|---|
| `tid` | `tid` | `String` |
| `additionalInfo` | `additionalInfo` | `rO7MzF7G2WygNil` |
| `banknotes` | `banknotes` | `List<uDTk3OP4OB4Q31DGmjjKJj>` |
| `approximateCashAmount` | `approximateCashAmount` | `String` |
| `isAvailable` | `isAvailable` | `Boolean` |

### `yv10`

`ru/gazprombank/android/mobilebank/yv10.java` - class

| Field | JSON | Type |
|---|---|---|
| `deposit` | `deposit` | `CrUrKONv14urtbMVhC` |

### `yv6`

`ru/gazprombank/android/mobilebank/yv6.java` - class

| Field | JSON | Type |
|---|---|---|
| `orderId` | `orderId` | `String` |
| `requestFields` | `requestFields` | `List<String>` |

### `yw00`

`ru/gazprombank/android/mobilebank/yw00.java` - class

| Field | JSON | Type |
|---|---|---|
| `item` | `item` | `T` |
| `screen` | `screen` | `ScreenModel` |

### `yw10`

`ru/gazprombank/android/mobilebank/yw10.java` - class

| Field | JSON | Type |
|---|---|---|
| `text` | `text` | `String` |
| `colorText` | `colorText` | `String` |
| `iconUrl` | `icon` | `String` |
| `pdfUrl` | `infoLink` | `String` |

### `ywr`

`ru/gazprombank/android/mobilebank/ywr.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `name` | `name` | `String` |

### `yx00`

`ru/gazprombank/android/mobilebank/yx00.java` - class

| Field | JSON | Type |
|---|---|---|
| `entries` | `productEntries` | `List<ay00>` |
| `loadErrors` | `loadErrors` | `List<MessageError>` |

### `yxc0`

`ru/gazprombank/android/mobilebank/yxc0.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `welcomeMessage` | `welcomeMessage` | `String` |
| `quickMessages` | `quickMessages` | `List<String>` |

### `yxv`

`ru/gazprombank/android/mobilebank/yxv.java` - class

| Field | JSON | Type |
|---|---|---|
| `sectionName` | `sectionName` | `String` |
| `rightAdvantagesSubtitle` | `rightAdvantagesSubtitle` | `String` |
| `rightAdvantagesTitle` | `rightAdvantagesTitle` | `String` |
| `leftAdvantagesSubtitle` | `leftAdvantagesSubtitle` | `String` |
| `leftAdvantagesTitle` | `leftAdvantagesTitle` | `String` |
| `title` | `title` | `String` |
| `toRedirectV2` | `toRedirectMbV2` | `String` |
| `code` | `code` | `String` |
| `toRedirect` | `toRedirectMb` | `String` |
| `imageUrl` | `imageUrl` | `String` |
| `rateTitle` | `rateTitle` | `String` |
| `rateSubtitle` | `rateSubtitle` | `String` |

### `yyi0`

`ru/gazprombank/android/mobilebank/yyi0.java` - class

| Field | JSON | Type |
|---|---|---|
| `question` | `question` | `String` |
| `answer` | `answer` | `String` |
| `type` | `listType` | `VoluntaryInsuranceBoxQuestionTypeDto` |

### `yyr`

`ru/gazprombank/android/mobilebank/yyr.java` - class

| Field | JSON | Type |
|---|---|---|
| `icon` | `icon` | `sgh0` |

### `yz3`

`ru/gazprombank/android/mobilebank/yz3.java` - class

| Field | JSON | Type |
|---|---|---|
| `segmentType` | `segmentType` | `String` |
| `sellRate` | `sellRate` | `String` |
| `buyRate` | `buyRate` | `String` |
| `baseCurrency` | `baseCurrency` | `String` |
| `quoteCurrency` | `quoteCurrency` | `String` |
| `dateTime` | `dateTime` | `String` |

### `yz70`

`ru/gazprombank/android/mobilebank/yz70.java` - class

| Field | JSON | Type |
|---|---|---|
| `pageNumber` | `pageNumber` | `int` |
| `pageSize` | `pageSize` | `int` |
| `total` | `total` | `int` |

### `yzGz2RQiIyF0ca1X2LVNNuLtDL`

`ru/gazprombank/android/mobilebank/yzGz2RQiIyF0ca1X2LVNNuLtDL.java` - class

| Field | JSON | Type |
|---|---|---|
| `text` | `text` | `String` |
| `isBullet` | `isBullet` | `Boolean` |
| `style` | `style` | `String` |

### `yzm`

`ru/gazprombank/android/mobilebank/yzm.java` - class

| Field | JSON | Type |
|---|---|---|
| `companyName` | `companyName` | `String` |
| `insurancePremium` | `insurancePremium` | `String` |
| `prolongation` | `prolongation` | `k2n` |
| `endDate` | `endDate` | `String` |
| `startDate` | `startDate` | `String` |
| `kinds` | `kinds` | `List<String>` |
| `number` | `number` | `String` |
| `siteUrl` | `companyLink` | `String` |
| `prompt` | `prompt` | `String` |
| `phoneNumber` | `companyPhoneNumber` | `String` |
| `promptColor` | `promptColor` | `PromptColor` |
| `creationDate` | `creationDate` | `String` |
| `insuranceName` | `insuranceName` | `String` |

### `yZX9QP06Yrb8lowyJ`

`ru/gazprombank/android/mobilebank/yZX9QP06Yrb8lowyJ.java` - class

| Field | JSON | Type |
|---|---|---|
| `position` | `position` | `Integer` |
| `visibleConditions` | `visibleConditions` | `List<String>` |
| `checkboxes` | `checkboxes` | `List<CrUrKONv14urtbMVhC>` |
| `headers` | `headers` | `List<Hxp7cgpylxLOkTXDOpqpVUo71>` |
| `minVersion` | `minVersion` | `String` |
| `maxVersion` | `maxVersion` | `String` |
| `errorText` | `errorText` | `String` |

### `z04JZwTnKaS4VWySbiQaerUs0n`

`ru/gazprombank/android/mobilebank/z04JZwTnKaS4VWySbiQaerUs0n.java` - class

| Field | JSON | Type |
|---|---|---|
| `screen` | `screen` | `ScreenModel` |

### `z07`

`ru/gazprombank/android/mobilebank/z07.java` - class

| Field | JSON | Type |
|---|---|---|
| `primary` | `primary` | `String` |
| `gradientTo` | `gradientTo` | `String` |
| `secondary` | `secondary` | `String` |
| `default` | `default` | `String` |
| `gradientFrom` | `gradientFrom` | `String` |

### `z0a0`

`ru/gazprombank/android/mobilebank/z0a0.java` - class

| Field | JSON | Type |
|---|---|---|
| `referralProgramProductLink` | `referralProgramProductLink` | `CrUrKONv14urtbMVhC` |

### `Z0iUUmN4dZ94N`

`ru/gazprombank/android/mobilebank/Z0iUUmN4dZ94N.java` - class

| Field | JSON | Type |
|---|---|---|
| `icon` | `icon` | `String` |
| `title` | `title` | `String` |
| `strikethroughText` | `strikethroughText` | `String` |
| `description` | `description` | `String` |

### `z1`

`ru/gazprombank/android/mobilebank/z1.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `subtitle` | `subtitle` | `String` |
| `status` | `status` | `i2` |
| `content` | `content` | `d1` |

### `z15`

`ru/gazprombank/android/mobilebank/z15.java` - class

| Field | JSON | Type |
|---|---|---|
| `quoteCurrency` | `quoteCurrency` | `String` |
| `types` | `types` | `List<String>` |
| `location` | `clientGeolocation` | `LEX3AUrbhP` |

### `z190`

`ru/gazprombank/android/mobilebank/z190.java` - class

| Field | JSON | Type |
|---|---|---|
| `extFileId` | `extFileId` | `String` |
| `sendInfo` | `sendInfo` | `CrUrKONv14urtbMVhC` |

### `z1n`

`ru/gazprombank/android/mobilebank/z1n.java` - class

| Field | JSON | Type |
|---|---|---|
| `requestId` | `requestId` | `String` |

### `Z1zVarEA8A0yaOfQAQJHwZDXq`

`ru/gazprombank/android/mobilebank/Z1zVarEA8A0yaOfQAQJHwZDXq.java` - class

| Field | JSON | Type |
|---|---|---|
| `orderId` | `orderId` | `String` |

### `z2g`

`ru/gazprombank/android/mobilebank/z2g.java` - class

| Field | JSON | Type |
|---|---|---|
| `fromTime` | `fromTime` | `String` |
| `toTime` | `toTime` | `String` |

### `z4z`

`ru/gazprombank/android/mobilebank/z4z.java` - class

| Field | JSON | Type |
|---|---|---|
| `orderId` | `orderId` | `String` |
| `order4Client` | `order4Client` | `String` |

### `z5r`

`ru/gazprombank/android/mobilebank/z5r.java` - class

| Field | JSON | Type |
|---|---|---|
| `media` | `media` | `a6r` |

### `z890`

`ru/gazprombank/android/mobilebank/z890.java` - class

| Field | JSON | Type |
|---|---|---|
| `serviceCode` | `serviceCode` | `String` |
| `minSum` | `minSum` | `BigDecimal` |
| `maxTerm` | `maxTerm` | `Integer` |
| `minTerm` | `minTerm` | `Integer` |
| `options` | `options` | `List<xfs>` |
| `title` | `title` | `String` |
| `code` | `code` | `String` |
| `maxSum` | `maxSum` | `BigDecimal` |
| `header` | `header` | `String` |
| `bundleTerm` | `bundleTerm` | `Integer` |
| `highlightTitle` | `highlightTitle` | `String` |
| `description` | `description` | `String` |

### `z8a0`

`ru/gazprombank/android/mobilebank/z8a0.java` - class

| Field | JSON | Type |
|---|---|---|
| `binfoTitle` | `binfoTitle` | `String` |
| `binfoMore` | `binfoMore` | `List<h9a0>` |
| `binfoAnnotation` | `binfoAnnotation` | `String` |
| `binfoInstruction` | `binfoInstruction` | `String` |
| `binfoSubTitle` | `binfoSubTitle` | `String` |
| `binfoUl` | `binfoUl` | `List<g9a0>` |

### `z8o`

`ru/gazprombank/android/mobilebank/z8o.java` - class

| Field | JSON | Type |
|---|---|---|
| `operations` | `operations` | `List<hei0>` |
| `events` | `events` | `ty3` |

### `z8w`

`ru/gazprombank/android/mobilebank/z8w.java` - class

| Field | JSON | Type |
|---|---|---|
| `client` | `client` | `CrUrKONv14urtbMVhC` |

### `z9a0`

`ru/gazprombank/android/mobilebank/z9a0.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `String` |
| `currencyChar` | `currencyChar` | `String` |
| `value` | `value` | `String` |
| `currencyNumCode` | `currencyNumCode` | `String` |
| `position` | `position` | `Integer` |

### `z9r`

`ru/gazprombank/android/mobilebank/z9r.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `name` | `name` | `String` |

### `za80`

`ru/gazprombank/android/mobilebank/za80.java` - class

| Field | JSON | Type |
|---|---|---|
| `code` | `code` | `String` |
| `name` | `name` | `String` |
| `segments` | `segments` | `List<e980>` |
| `scenarios` | `scenarios` | `List<cd70>` |

### `za90`

`ru/gazprombank/android/mobilebank/za90.java` - class

| Field | JSON | Type |
|---|---|---|
| `serviceName` | `serviceName` | `String` |
| `details` | `details` | `bKLLP7Lw6f4chudy` |
| `description` | `description` | `String` |
| `detailsButton` | `detailsButton` | `String` |
| `totalSumInfo` | `totalSumInfo` | `String` |

### `zaa0`

`ru/gazprombank/android/mobilebank/zaa0.java` - class

| Field | JSON | Type |
|---|---|---|
| `key` | `key` | `Integer` |
| `value` | `value` | `String` |
| `availableFor` | `availableFor` | `List<String>` |

### `zb4`

`ru/gazprombank/android/mobilebank/zb4.java` - class

| Field | JSON | Type |
|---|---|---|
| `faqPoints` | `FAQPoint` | `List<qx80>` |

### `zbUKPjWc1DnUgCZt`

`ru/gazprombank/android/mobilebank/zbUKPjWc1DnUgCZt.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `description` | `description` | `String` |
| `items` | `items` | `List<GRrOBQg9r0>` |

### `zcq`

`ru/gazprombank/android/mobilebank/zcq.java` - class

| Field | JSON | Type |
|---|---|---|
| `requestData` | `data` | `adq` |
| `meta` | `meta` | `MetaChannelInfo` |

### `ze4`

`ru/gazprombank/android/mobilebank/ze4.java` - class

| Field | JSON | Type |
|---|---|---|
| `screenName` | `screenName` | `String` |
| `questions` | `questions` | `List<th30>` |

### `ZE6Ien2sDT2rZCYM7k7jYszm`

`ru/gazprombank/android/mobilebank/ZE6Ien2sDT2rZCYM7k7jYszm.java` - class

| Field | JSON | Type |
|---|---|---|
| `native` | `native` | `HC8pa4P7j1lOLcVIQANN` |
| `screen` | `screen` | `ScreenModel` |

### `zEh2JSadt3laQUTa06bjQTNlmrSc`

`ru/gazprombank/android/mobilebank/zEh2JSadt3laQUTa06bjQTNlmrSc.java` - class

| Field | JSON | Type |
|---|---|---|
| `month` | `month` | `String` |
| `points` | `points` | `sJZAY15P3ZpovH6yaM` |
| `leftovers` | `leftovers` | `CrUrKONv14urtbMVhC` |
| `levelList` | `level` | `Hxp7cgpylxLOkTXDOpqpVUo71` |

### `zf5`

`ru/gazprombank/android/mobilebank/zf5.java` - class

| Field | JSON | Type |
|---|---|---|
| `reports` | `report` | `List<wf5>` |

### `zf9`

`ru/gazprombank/android/mobilebank/zf9.java` - class

| Field | JSON | Type |
|---|---|---|
| `mobile` | `mobile` | `String` |

### `ZfiJJwpt7ozkYAUZEnHrD`

`ru/gazprombank/android/mobilebank/ZfiJJwpt7ozkYAUZEnHrD.java` - class

| Field | JSON | Type |
|---|---|---|
| `value` | `value` | `String` |
| `label` | `label` | `String` |

### `zgh0`

`ru/gazprombank/android/mobilebank/zgh0.java` - class

| Field | JSON | Type |
|---|---|---|
| `extOperationId` | `extOperationId` | `String` |
| `authTimestamp` | `authTimestamp` | `long` |

### `zgr`

`ru/gazprombank/android/mobilebank/zgr.java` - class

| Field | JSON | Type |
|---|---|---|
| `categoryId` | `categoryId` | `String` |
| `authTimestamp` | `authTimestamp` | `long` |
| `matchingRuleId` | `matchingRuleId` | `long` |
| `isCustom` | `isCustom` | `boolean` |
| `operationId` | `operationId` | `String` |

### `zhx`

`ru/gazprombank/android/mobilebank/zhx.java` - class

| Field | JSON | Type |
|---|---|---|
| `number` | `number` | `int` |
| `creditSum` | `creditSum` | `zmkTOpLAyUM` |
| `debitSum` | `debitSum` | `zmkTOpLAyUM` |
| `debitPlan` | `debitPlan` | `b4hZYOEEkcwOb1` |

### `zi40`

`ru/gazprombank/android/mobilebank/zi40.java` - class

| Field | JSON | Type |
|---|---|---|
| `rate` | `rate` | `double` |
| `rateDiscountForSalaryClient` | `rateDiscountForSalaryClient` | `Double` |
| `maxTerm` | `maxTerm` | `int` |
| `minSum` | `minSum` | `double` |
| `maxSum` | `maxSum` | `double` |
| `minTerm` | `minTerm` | `int` |

### `zj90`

`ru/gazprombank/android/mobilebank/zj90.java` - class

| Field | JSON | Type |
|---|---|---|
| `card` | `card` | `vj90` |
| `rates` | `rates` | `List<Object>` |

### `zka0`

`ru/gazprombank/android/mobilebank/zka0.java` - class

| Field | JSON | Type |
|---|---|---|
| `scenarioName` | `scenarioName` | `String` |
| `orderId` | `orderId` | `String` |
| `date` | `date` | `Long` |

### `Zkctagjx1U1kkJ6VnnXXJtC7T`

`ru/gazprombank/android/mobilebank/Zkctagjx1U1kkJ6VnnXXJtC7T.java` - class

| Field | JSON | Type |
|---|---|---|
| `selectedButton` | `selectedButton` | `String` |
| `nonSelectedButton` | `nonSelectedButton` | `String` |

### `zke`

`ru/gazprombank/android/mobilebank/zke.java` - class

| Field | JSON | Type |
|---|---|---|
| `type` | `type` | `String` |
| `value` | `value` | `String` |
| `color` | `color` | `String` |

### `ZkfUiSsCLYTovVNqA`

`ru/gazprombank/android/mobilebank/ZkfUiSsCLYTovVNqA.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `title` | `title` | `String` |
| `img` | `bannerImage` | `String` |

### `ZkN6RdSwTrkW`

`ru/gazprombank/android/mobilebank/ZkN6RdSwTrkW.java` - class

| Field | JSON | Type |
|---|---|---|
| `screenElements` | `screenElements` | `ph70` |
| `baseOffers` | `baseOffers` | `List<c6udZmqUMvGfSmnp>` |
| `businessKey` | `businessKey` | `Long` |

### `ZKNjOZy7kLy6BgF3xeTL8j5H0w4h`

`ru/gazprombank/android/mobilebank/ZKNjOZy7kLy6BgF3xeTL8j5H0w4h.java` - class

| Field | JSON | Type |
|---|---|---|
| `title` | `title` | `String` |
| `description` | `description` | `String` |

### `zkXUYbO0Ubgq1ufHzijF75Kv`

`ru/gazprombank/android/mobilebank/zkXUYbO0Ubgq1ufHzijF75Kv.java` - class

| Field | JSON | Type |
|---|---|---|
| `status` | `statusName` | `String` |
| `name` | `statusDisplayName` | `String` |
| `verifications` | `modalities` | `List<kuHVV9svaBFk>` |

### `ZLKpfc3AsuJHs3ZHHMpsnSOGFiOY`

`ru/gazprombank/android/mobilebank/ZLKpfc3AsuJHs3ZHHMpsnSOGFiOY.java` - class

| Field | JSON | Type |
|---|---|---|
| `sumFrom` | `sumFrom` | `String` |
| `buyCash` | `buyCash` | `String` |
| `sellCash` | `sellCash` | `String` |

### `zm2`

`ru/gazprombank/android/mobilebank/zm2.java` - class

| Field | JSON | Type |
|---|---|---|
| `startDate` | `startDate` | `String` |
| `endDate` | `endDate` | `String` |

### `zmkTOpLAyUM`

`ru/gazprombank/android/mobilebank/zmkTOpLAyUM.java` - class

| Field | JSON | Type |
|---|---|---|
| `value` | `value` | `String` |
| `currency` | `currency` | `String` |

### `zn50`

`ru/gazprombank/android/mobilebank/zn50.java` - class

| Field | JSON | Type |
|---|---|---|
| `reports` | `documents` | `List<oo50>` |

### `zof`

`ru/gazprombank/android/mobilebank/zof.java` - class

| Field | JSON | Type |
|---|---|---|
| `rate` | `rate` | `double` |
| `maxTerm` | `maxTerm` | `int` |
| `minSum` | `minSum` | `double` |
| `maxSum` | `maxSum` | `double` |
| `minTerm` | `minTerm` | `int` |

### `Zone`

`ru/gazprombank/mobile/bank/featureomnison/data/api/model/response/OmniSonMessageResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `AUTH` | `AUTH` | `enum` |
| `NOAUTH` | `NOAUTH` | `enum` |
| `ALL` | `ALL` | `enum` |

### `ZoTBqzkTuvgXbuoubPHar2q`

`ru/gazprombank/android/mobilebank/ZoTBqzkTuvgXbuoubPHar2q.java` - class

| Field | JSON | Type |
|---|---|---|
| `position` | `position` | `Integer` |
| `analyticsType` | `analyticsType` | `String` |
| `link` | `mbLink` | `String` |
| `title` | `title` | `String` |
| `description` | `description` | `String` |
| `icon` | `icon` | `String` |

### `zpl`

`ru/gazprombank/android/mobilebank/zpl.java` - class

| Field | JSON | Type |
|---|---|---|
| `dealType` | `dealType` | `DealTypeResponse` |
| `isVip` | `isVip` | `boolean` |
| `metalCodes` | `metalCodes` | `List<String>` |

### `zpn`

`ru/gazprombank/android/mobilebank/zpn.java` - class

| Field | JSON | Type |
|---|---|---|
| `payment` | `payment` | `String` |
| `full` | `full` | `String` |
| `short` | `short` | `String` |

### `zqk`

`ru/gazprombank/android/mobilebank/zqk.java` - class

| Field | JSON | Type |
|---|---|---|
| `tilesWithAtms` | `tiles` | `List<t6f0>` |

### `zqn`

`ru/gazprombank/android/mobilebank/zqn.java` - class

| Field | JSON | Type |
|---|---|---|
| `phoneContacts` | `phoneContacts` | `mlx` |

### `zr`

`ru/gazprombank/android/mobilebank/zr.java` - class

| Field | JSON | Type |
|---|---|---|
| `accessKey` | `accessKey` | `String` |

### `zr40`

`ru/gazprombank/android/mobilebank/zr40.java` - class

| Field | JSON | Type |
|---|---|---|
| `period` | `period` | `Integer` |
| `periodType` | `periodType` | `String` |

### `Zrfra1t6iUDdZ6tWkaNI`

`ru/gazprombank/android/mobilebank/dzv.java` - class

| Field | JSON | Type |
|---|---|---|
| `imageUrl` | `imageUrl` | `String` |
| `title` | `title` | `String` |
| `subtitle` | `subtitle` | `String` |

### `zSFv45y92IaCvb9rFLVGt6Xk1y8`

`ru/gazprombank/android/mobilebank/zSFv45y92IaCvb9rFLVGt6Xk1y8.java` - class

| Field | JSON | Type |
|---|---|---|
| `outputs` | `outputs` | `List<OHtb8pfVco>` |

### `zsyFCBW4ubv2KRyGFuD9BM4v7`

`ru/gazprombank/android/mobilebank/zsyFCBW4ubv2KRyGFuD9BM4v7.java` - class

| Field | JSON | Type |
|---|---|---|
| `phoneNumber` | `phoneNumber` | `String` |
| `domainCode` | `domainCode` | `String` |
| `communicationProfile` | `communicationProfile` | `List<FhgKSCIwnd5aS>` |

### `zt40`

`ru/gazprombank/android/mobilebank/zt40.java` - class

| Field | JSON | Type |
|---|---|---|
| `filter` | `filter` | `CrUrKONv14urtbMVhC` |
| `pagination` | `pagination` | `Hxp7cgpylxLOkTXDOpqpVUo71` |

### `ztp`

`ru/gazprombank/android/mobilebank/ztp.java` - class

| Field | JSON | Type |
|---|---|---|
| `officeSettlement` | `officeSettlement` | `String` |
| `officeCode` | `officeCode` | `String` |
| `officeAddress` | `officeAddress` | `String` |
| `officeName` | `officeName` | `String` |

### `ztz`

`ru/gazprombank/android/mobilebank/ztz.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `clientContext` | `clientContext` | `hmkiPrB4gLQwMTokh2` |
| `operation` | `operation` | `jgr` |

### `zug0`

`ru/gazprombank/android/mobilebank/zug0.java` - class

| Field | JSON | Type |
|---|---|---|
| `settingNames` | `settingNames` | `List<String>` |

### `zv6`

`ru/gazprombank/android/mobilebank/zv6.java` - class

| Field | JSON | Type |
|---|---|---|
| `orderForClient` | `order4client` | `String` |
| `orderDate` | `orderDate` | `Long` |
| `files` | `files` | `List<CrUrKONv14urtbMVhC>` |

### `ZVD1zXt5ExoYmByVCEW07`

`ru/gazprombank/android/mobilebank/ZVD1zXt5ExoYmByVCEW07.java` - class

| Field | JSON | Type |
|---|---|---|
| `device` | `device` | `mlzQn2vybNar64Ae7qRZz1TErx7` |
| `featureFlags` | `featureFlags` | `fm4` |
| `callPoint` | `callPoint` | `String` |
| `cacheless` | `cacheless` | `Boolean` |
| `visitPurposes` | `visitPurposes` | `List<jwi0>` |

### `zVda3rGct6jMyjS4TJ99M7MvgOyp`

`ru/gazprombank/android/mobilebank/zVda3rGct6jMyjS4TJ99M7MvgOyp.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `value` | `value` | `String` |
| `displayValue` | `displayValue` | `String` |

### `ZvDpXucy7EXnwrbF31P1qyjED98M`

`ru/gazprombank/android/mobilebank/ZvDpXucy7EXnwrbF31P1qyjED98M.java` - class

| Field | JSON | Type |
|---|---|---|
| `deviceId` | `deviceId` | `String` |
| `walletId` | `walletId` | `String` |
| `extId` | `extId` | `String` |

### `zvg0`

`ru/gazprombank/android/mobilebank/zvg0.java` - class

| Field | JSON | Type |
|---|---|---|
| `uuid` | `uuid` | `String` |
| `banners` | `banners` | `List<evg0>` |
| `action` | `action` | `Action` |
| `title` | `title` | `String` |
| `titleStyle` | `titleStyle` | `String` |
| `backgroundStyle` | `backgroundStyle` | `String` |

### `zvq`

`ru/gazprombank/android/mobilebank/zvq.java` - class

| Field | JSON | Type |
|---|---|---|
| `paymentCardId` | `paymentCardId` | `String` |
| `balance` | `balance` | `PHz1X5yVAiCd` |
| `paymentCardName` | `paymentCardName` | `String` |
| `PAN` | `PAN` | `String` |
| `cardScheme` | `cardScheme` | `String` |
| `paymentCardType` | `paymentCardType` | `String` |

### `ZvXI0ywkZpvFpADXUppjzwKZu`

`ru/gazprombank/android/mobilebank/ZvXI0ywkZpvFpADXUppjzwKZu.java` - class

| Field | JSON | Type |
|---|---|---|
| `theme` | `theme` | `String` |
| `erid` | `erid` | `String` |
| `title` | `title` | `String` |
| `name` | `name` | `String` |
| `inn` | `inn` | `String` |

### `ZvYMtoBP21JCsRj9S6IKH`

`ru/gazprombank/android/mobilebank/ZvYMtoBP21JCsRj9S6IKH.java` - class

| Field | JSON | Type |
|---|---|---|
| `meta` | `meta` | `MetaChannelInfo` |

### `zw10`

`ru/gazprombank/android/mobilebank/zw10.java` - class

| Field | JSON | Type |
|---|---|---|
| `text` | `text` | `String` |
| `colorText` | `colorText` | `String` |
| `icon` | `icon` | `String` |
| `iconLink` | `infoLink` | `String` |

### `zw40`

`ru/gazprombank/android/mobilebank/zw40.java` - class

| Field | JSON | Type |
|---|---|---|
| `serviceCode` | `serviceCode` | `String` |
| `appId` | `appId` | `String` |
| `deviceId` | `deviceId` | `String` |

### `zx40`

`ru/gazprombank/android/mobilebank/zx40.java` - class

| Field | JSON | Type |
|---|---|---|
| `callbackUrl` | `callbackURL` | `String` |

### `zY2NQ4et5wl`

`ru/gazprombank/android/mobilebank/zY2NQ4et5wl.java` - class

| Field | JSON | Type |
|---|---|---|
| `description` | `description` | `String` |
| `showDetails` | `showDetails` | `Boolean` |
| `assets` | `assets` | `List<Mj0pQJKMOtbmxI8a0ytZUjgJIGR>` |
| `amount` | `amount` | `zmkTOpLAyUM` |
| `relevanceDate` | `relevanceDate` | `String` |
| `name` | `name` | `String` |
| `infoBlocks` | `infoBlocks` | `List<use>` |
| `code` | `code` | `String` |
| `nameForClients` | `nameForClients` | `String` |

### `zyr`

`ru/gazprombank/android/mobilebank/zyr.java` - class

| Field | JSON | Type |
|---|---|---|
| `icon` | `icon` | `sgh0` |

### `zz6`

`ru/gazprombank/android/mobilebank/zz6.java` - class

| Field | JSON | Type |
|---|---|---|
| `accountType` | `accountType` | `String` |
| `broker` | `broker` | `String` |

### `zz70`

`ru/gazprombank/android/mobilebank/zz70.java` - class

| Field | JSON | Type |
|---|---|---|
| `id` | `id` | `String` |
| `providerName` | `providerName` | `String` |
| `name` | `name` | `String` |
| `kindName` | `kindName` | `String` |
| `typeCode` | `typeCode` | `String` |
| `categoryCode` | `categoryCode` | `String` |
| `providerInn` | `providerInn` | `String` |
| `arbitrary` | `arbitrary` | `a080` |
| `icon` | `icon` | `String` |
| `categoryName` | `categoryName` | `String` |
| `kindCode` | `kindCode` | `String` |

## 7. Retrofit annotation legend

Retrofit's annotations are **not obfuscated** in this APK: the `retrofit2.http.*` classes are present under their original names and the app's service interfaces import them directly (e.g. `import retrofit2.http.POST;` in `.../base_payment_transfer/data/api/PaymentTransferApi.java`). Each annotation therefore maps to itself.

| Obfuscated | Retrofit annotation | Evidence |
|---|---|---|
| `@GET` | `@GET` | `retrofit2/http/GET.java`; 124 use sites |
| `@POST` | `@POST` | `retrofit2/http/POST.java`; 418 use sites |
| `@PUT` | `@PUT` | `retrofit2/http/PUT.java`; 1 use site |
| `@Path` | `@Path` | annotation value equals a `{placeholder}` in the path |
| `@Query` / `@QueryMap` / `@QueryName` | same | non-placeholder parameters; `Map<String, String>` for `@QueryMap` |
| `@Header` / `@HeaderMap` | same | value is an HTTP header name (`GPB-sign`, `In-App-Request-Cooldown`, ...) |
| `@Body` | `@Body` | no-member annotation on the request payload object |
| `@Part` / `@PartMap` / `@Multipart` | same | upload methods |
| `@Field` / `@FieldMap` / `@FormUrlEncoded` | same | form-encoded methods |
| `@Url`, `@Streaming`, `@Tag`, `@Headers`, `@HTTP` | same | `@Url` = dynamic URL parameter; `@Streaming` = raw `ResponseBody` responses |

`@PATCH`, `@DELETE`, `@HEAD` and `@OPTIONS` have no use sites in this build. Non-Retrofit annotations in the catalog are kept as-is: `@Nullable` (androidx.annotation) marks nullable parameters, and Kotlin `@Metadata` is used only for module grouping (not shown in the tables). Two rows (`ysk0`) come from Huawei's bundled rest client (`com.huawei.hms.network.restclient.anno.*`), whose annotation names (`@GET`, `@POST`, `@Url`, `@HeaderMap`, `@Body`) coincide with Retrofit's.

## 8. Caveats

- One build only: `gazprombank.apk` 6.6.2 (versionCode 606021); endpoints and obfuscated names are build-specific.
- Paths are listed without a base URL; the Retrofit instance serving an interface is not resolved per interface (several hosts exist - see section 3).
- Dynamic-URL endpoints (`@Url`) have an empty Path cell rendered as *(dynamic URL)*.
- No credentials, tokens, keys or certificate bodies are reproduced; secrets are described by role only.
- 236 classes failed to decompile in the jadx run and are missing from the source tree; endpoint and DTO counts are therefore lower bounds for those classes.
- Ktor-based service interfaces (e.g. `AuthApi`) are not Retrofit and are not part of the endpoint catalog.
- Some Retrofit interfaces belong to bundled third-party SDKs; they are listed with their SDK module name.
- Hosts assembled at runtime (`.gpb.ru` allow-lists, deeplink authorities such as `sbpgpb.ru`/`openapigpb.ru`) do not appear as full URLs.
- DTO schemas are parsed heuristically from jadx output: generic type arguments are kept as text, Kotlin interfaces/properties may show no fields, and duplicate simple class names are resolved by import/package heuristics.
