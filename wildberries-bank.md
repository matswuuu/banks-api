# WB Bank (Wildberries Bank) Android app (`wildberries-bank.apk`) - reverse-engineering notes

Static analysis of the WB Bank Android APK (the banking app of the Wildberries marketplace): HTTP hosts, global headers, authentication, and a catalog of the HTTP endpoints called by the app and by its bundled Retrofit SDKs, plus the schemas of the serialized DTOs they use. The app's own API layer is not Retrofit (see section 2), so the catalog is built from the request call sites of its custom Ktor/OkHttp client layer.

| | |
|---|---|
| App package | `ru.wildberries.bank` |
| Version | `7.9.4002-rustore` (versionCode `61108`) |
| SDK | min 26, target/compile 36 |
| APK | 182 MB, 10 `classes*.dex`, ~133k class entries, 87,319 decompiled source files |
| Endpoints catalogued | **434** (211 GET, 210 POST, 7 PUT, 1 PATCH, 5 DELETE) |
| Interfaces | 291 request/service interfaces |
| Feature modules | 50 (package-derived groups) |
| DTO schemas | 721 types with fields or serializer descriptors |
| Tooling | `jadx` 1.5.1 (per-dex decompilation), `androguard` for dex coverage, regex/JSON parsing scripts |

> Paths are listed exactly as written in the source (string constants of the URL builders). They are relative to the host of the `ServerUrls.Spec` named in each row - see [Hosts and base URLs](#3-hosts-and-base-urls). `{}` marks a dynamic path segment (a value interpolated at runtime); `{placeholder}` marks an annotated Retrofit path parameter in bundled SDK interfaces.

## Contents

1. [App overview and obfuscation](#1-app-overview-and-obfuscation)
2. [Transport stack](#2-transport-stack)
3. [Hosts and base URLs](#3-hosts-and-base-urls)
4. [Common headers, auth and interceptors](#4-common-headers-auth-and-interceptors)
5. [Endpoint catalog](#5-endpoint-catalog) - 50 modules, 434 endpoints
6. [DTO schemas](#6-dto-schemas) - 721 models
7. [Retrofit annotation legend](#7-retrofit-annotation-legend)
8. [Caveats](#8-caveats)

## 1. App overview and obfuscation

WB Bank (ВБ Банк) is the banking application of the Wildberries marketplace. It is a large, multi-module Kotlin application (Jetpack Compose and classic views, Dagger + Toothpick dependency injection, kotlinx.serialization, OkHttp with a bundled Cronet engine, Ktor HTTP client for identity/SDK flows, Room/SQLCipher local storage, Coil image loading, MapLibre maps).

Obfuscation is R8/ProGuard in full mode:

- The APK has 10 `classes*.dex` files; the app packages (`ru.wildberries.*`) keep readable package names in most features, but a large share of classes is flattened into the single package `defpackage` with short names (`a`, `b`, `yz8`, ...). Helper and DTO classes are routinely renamed.
- Kotlin `@Metadata` annotations were stripped, so original module names and parameter names are not recoverable. Modules in section 5 are therefore grouped by package prefix (e.g. `fintech.deposit`), and DTO property names are obfuscated (`a`, `b`, ...) while JSON names come from the kotlinx.serialization descriptors.
- Retrofit's HTTP annotations were renamed too (the app ships Retrofit for bundled SDKs): `@GET` became `@w34`, `@POST` became `@n57`, `@Path` became `@h97`, etc. Section 7 has the full mapping, derived from the decompiled Retrofit `RequestFactory` (`defpackage.nu8`).
- Native code is present for Cronet, MapLibre, SQLCipher, libsodium, ML Kit OCR/barcode, Sentry and the antibot SDK; this document covers the Java/Kotlin layer only.

## 2. Transport stack

- **Custom request layer, not Retrofit.** Feature data sources build an `io.ktor.http.Url` from a `ServerUrls.Retriever` (one per host spec), append path segments with `URLBuilderKt.d(...)`/`WbUrlBuilder.d(...)`, and execute a `WbBankAuthenticatedRequest` (`Get`, `Post`, `Put`, `Patch`, `Delete`, `Head`) or a `FintechRequest` through `WbBankAuthenticatedRequestPerformer`. `FintechRequestPerformerImpl` is the non-secure-zone variant.
- **OkHttp** is the executing engine (`OkHttpClientProvider`), with an optional **Cronet** interceptor backed by the bundled Chromium network stack (`libcronet.143.0.7445.0.so`, `CronetOkHttpClientProvider`). Interceptors add headers, trace tokens, CDN/media tags, localization and timeouts. A custom `Dns` (`WbDns`) wraps system DNS resolution (nameservers `ns1.wildberries.ru`/`ns2.wildberries.ru`).
- **Ktor client** is used by SDK/identity code (WBID auth, captcha request performer, antibot SDK); Ktor WebSocket and SSE engines are bundled (`io.ktor.client.engine.okhttp.OkHttpWebsocketSession`, `OkHttpSSESession`) but no WebSocket/SSE endpoint was found in the app's own code.
- **Retrofit** (repackaged/obfuscated) is present and used by bundled SDKs - the catalog contains the SPay payment SDK interfaces with `Single`/`Observable`-style return types.
- **kotlinx.serialization** JSON (`JsonBody`) encodes request bodies; responses are decoded through `TypeReference`/serializer descriptors.
- **Certificate trust**: `res/xml/network_security_config.xml` defines custom trust anchors (the bundled `assets/cacert.pem`, Huawei and GRS BKS keystores, and raw PEM roots) instead of a pin-set; cleartext HTTP is permitted only for a few mobile-identity hosts (`balance.beeline.ru`, `mobileid.megafon.ru`, `idgw.mobileid.mts.ru`, `m-c.t2.ru`, `he-mc.t2.ru`). The antibot SDK additionally downloads dynamic SSL pins from its `api/v1/get-ssl-pins` endpoint.
- **Request signing**: HMAC-SHA256 over the request content (`x-hmac-content`, `x-hmac-auth`) with an RSA signing key pair and a server-issued encrypted HMAC key; see 4.2.

## 3. Hosts and base URLs

Base URLs are not hardcoded in production: each API host is a `ru.wildberries.serverurls.ServerUrls.Spec` whose value is delivered by remote configuration and cached in preferences. The table lists every spec found in the APK with its spec key, the hardcoded default (if any) and the stage override used on debug/stage builds. `remote config` means the URL only exists at runtime.

| Base URL | Purpose | Evidence in code |
|---|---|---|
| remote config (`acceptorBaseURL`)<br>stage: `https://balance-legal-stage.wb.ru/api/acceptors-individual-core` | AcceptorBase | `ru/wildberries/fintech/acceptor/data/AcceptorBaseUrlSpec.java` |
| remote config (`acceptorLinkDocument`)<br>stage: `https://wb-bank.ru/documents/poryadok-naznacheniya-ul.pdf` | AcceptorLegalDoc | `ru/wildberries/fintech/acceptor/data/AcceptorLegalDocUrlSpec.java` |
| remote config (`accountTariffsURL`) | AccountTariffs | `ru/wildberries/fintech/account/details/impl/AccountTariffsURLSpec.java` |
| remote config (`adultSubjectsList`) | AdultSubjectsList | `ru/wildberries/serverconfig/url/AdultSubjectsListSpec.java` |
| remote config (`appStatStart`) | AppStatStart | `ru/wildberries/serverconfig/url/AppStatStartSpec.java` |
| remote config (`bankAppCurrentStoreUrl`) | App update | `ru/wildberries/bank/appupdate/config/AppUpdateUrlSpec.java` |
| remote config (`newAuthService`)<br>stage: `https://stage-auth.wb.ru` | Authentication service | `ru/wildberries/auth/data/jwt/remote/AuthServiceSpec.java` |
| `https://wb-balance.wildberries.ru/wb-balance/api/v1` | Balance display mode API | `ru/wildberries/fintech/dashboard/impl/data/BalanceDisplayModeHostSpec.java` |
| remote config (`changePhoneDboEndFlowWbIdUrl`) | BankChangePhoneDboEndFlowUrl | `ru/wildberries/fintech/changephone/BankChangePhoneDboEndFlowUrl.java` |
| remote config (`changePhoneDboStartFlowUrl`) | BankChangePhoneDboStartFlowUrl | `ru/wildberries/fintech/changephone/BankChangePhoneDboStartFlowUrl.java` |
| `https://gosuslugi.ru/callback` | BankChangePhoneEsiaRedirectUrl | `ru/wildberries/fintech/changephone/BankChangePhoneEsiaRedirectUrl.java` |
| remote config (`bankChatGatewayHost`) | Chat gateway | `ru/wildberries/fintech/dbo/chat/integration/BankChatGatewaySpec.java` |
| remote config (`bankChatWebviewURL`) | Chat web view | `ru/wildberries/fintech/dbo/chat/impl/domain/BankChatWebviewURLSpec.java` |
| remote config (`bankGatewayHostOriginal`)<br>stage: `https://balance-legal-stage.wb.ru/` | Main bank gateway API (primary host for most banking calls) | `ru/wildberries/fintech/common/bankgateway/BankGatewayHostOriginalSpec.java` |
| remote config (`bankGatewayHost`)<br>stage: `https://betta-stg.wildberries.ru/` | Bank gateway API (alternative/overridable host) | `ru/wildberries/fintech/common/bankgateway/BankGatewayHostSpec.java` |
| remote config (`loyaltyBadgesBonusColorsUrl`) | Bonus | `ru/wildberries/loyalty/common/impl/badges/BonusSpec.java` |
| remote config (`carLoansHost`)<br>stage: `https://finance-stage-dm.wb.ru/api/carloans` | Car loans API | `ru/wildberries/insurances/auto/autocredit/data/CarLoansHostSpec.java` |
| remote config (`salaryCardTarifsAndLimitsLinkDocument`) | CardTariffsDocument | `ru/wildberries/fintech/bankcard/tariff/data/CardTariffsDocumentSpec.java` |
| `https://wb-bank.ru/apps` | CashLoansAppUpdate | `ru/wildberries/fintech/loan/onboarding/application/hardupdate/domain/CashLoansAppUpdateUrlSpec.java` |
| `https://static-basket-02.wbbasket.ru/vol30/wallet_resource/terms_cashback_RWB_1912024_fin` | CashbackAgreement | `ru/wildberries/walletcashback/domain/about/CashbackAgreementSpec.java` |
| remote config (`cdnConfigUrl`) | CdnConfig | `ru/wildberries/serverconfig/url/CdnConfigUrlSpec.java` |
| remote config (`dataCheckerURL`)<br>stage: `https://betta-stg.wildberries.ru/` | VPN blocker check | `ru/wildberries/vpnblocker/data/CheckVpnBlockerHostSpec.java` |
| remote config (`consumerServicesHost`)<br>stage: `http://consumer-service.consumer-services.k8s.dev-el` | ConsumerServices | `ru/wildberries/fintech/servicepackages/data/ConsumerServicesHostSpec.java` |
| remote config (`coursesRub`) | CoursesRub | `ru/wildberries/serverconfig/url/CoursesRubSpec.java` |
| remote config (`cryptoAuthorizationHost`)<br>stage: `https://sdk.dev.wbdevel.net/v2.0` | Crypto authorization SDK | `ru/wildberries/fintech/replenishcrypto/whitebirdauthsdk/CryptoAuthorizationHostSpec.java` |
| remote config (`dfaHost`)<br>stage: `https://dfa-stage.wb.ru/` | Digital financial assets (DFA) API | `ru/wildberries/fintech/dfa/impl/DFAHostSpec.java` |
| remote config (`dboRedirectURLFromESIA`) | DboRedirectURLFromESIA | `ru/wildberries/fintech/account/gosuslugi/update/DboRedirectURLFromESIASpec.java` |
| remote config (`dboRedirectURLFromESIA`) | DboRedirectURLFromESIA | `ru/wildberries/fintech/account/onboarding/promo/account/DboRedirectURLFromESIASpec.java` |
| remote config (`dboRedirectURLFromESIA`) | DboRedirectURLFromESIA | `ru/wildberries/securezone/esia/DboRedirectURLFromESIASpec.java` |
| remote config (`deliveryCode`) | Delivery code / OTP API | `ru/wildberries/serverconfig/url/DeliveryCodeSpec.java` |
| remote config (`esiaUpdateDataUrl`) | EsiaUpdateData | `ru/wildberries/fintech/account/onboarding/gosuslugi/needdataupdate/presentation/EsiaUpdateDataUrlSpec.java` |
| remote config (`esiaUpdateDataUrl`) | EsiaUpdateData | `ru/wildberries/fintech/account/onboarding/personaldatacheckerror/presentation/EsiaUpdateDataUrlSpec.java` |
| remote config (`TipsOutHostBack`)<br>stage: `https://betta-stg.wildberries.ru/wb-tips` | External tips API | `ru/wildberries/externaltips/config/ExternalTipsUrlSpec.java` |
| remote config (`fintechAccountOnboardingStaticPath`) | FintechAccountOnboardingStaticPath | `ru/wildberries/fintech/account/interest/impl/common/data/FintechAccountOnboardingStaticPathSpec.java` |
| remote config (`fintechBannerAgregator`)<br>stage: `https://betta-stg.wildberries.ru/fin-banners-bt` | Banner aggregator | `ru/wildberries/fintech/dashboard/impl/data/FintechBannerAggregatorHostSpec.java` |
| remote config (`FintechLoyaltyBalances`)<br>stage: `https://loyalty-balances-stg.wb.ru` | Loyalty balance API | `ru/wildberries/walletcashback/data/FintechLoyaltyBalanceSpec.java` |
| remote config (`FintechLoyaltyProxy`)<br>stage: `https://lb-stg.wildberries.ru/lkl-proxy` | Loyalty proxy API | `ru/wildberries/walletcashback/data/FintechLoyaltyProxyHostSpec.java` |
| remote config (`hostFintechMobilePayments`) | FintechMobilePayment | `ru/wildberries/fintech/common/bankgateway/FintechMobilePaymentHost.java` |
| remote config (`fintechTransfersExtendedHistoryDetailsHost`)<br>stage: `https://betta-stg.wildberries.ru` | FintechTransfersExtendedHistoryDetails | `ru/wildberries/fintech/common/bankgateway/FintechTransfersExtendedHistoryDetailsHost.java` |
| remote config (`fpsApiPaywb`)<br>stage: `https://sbp-dict-external.dev.paywb.com` | SBP fast payment service dictionary | `ru/wildberries/payments/sbp/data/FpsApiPaywbSpec.java` |
| remote config (`infraGatewayService`)<br>stage: `http://wbx-site-utility-ingress-controller.wbx-site-utility.k8s.stage-el/king-proxy/` | Generic gateway proxy | `ru/wildberries/serverconfig/url/GatewayProxySpec.java` |
| remote config (`giftCardsInfoUrl`) | GiftCardsInfo | `ru/wildberries/serverconfig/url/GiftCardsInfoUrlSpec.java` |
| remote config (`goldBarsActsHost`) | GoldBars | `ru/wildberries/fintech/dashboard/impl/data/GoldBarsHostSpec.java` |
| remote config (`individualInsuranceHost`)<br>stage: `http://insurance-ingress-controller.insurance.k8s.stage-dm` | Individual insurance API | `ru/wildberries/insurances/individual/data/IndividualInsuranceHostSpec.java` |
| remote config (`installmentAggregatorHost`) | InstallmentAggregator | `ru/wildberries/serverconfig/url/InstallmentAggregatorHostSpec.java` |
| remote config (`installments`)<br>stage: `https://betta-stg.wildberries.ru` | Installments API | `ru/wildberries/fintech/pdl/data/smsnotification/InstallmentsSpec.java` |
| `https://finance.wb.ru/api/wb-api-gateway-commission`<br>stage: `https://balance-legal-stage.wb.ru/api/osago-service-car-insurance` | Insurance API gateway | `ru/wildberries/insurances/individual/data/InsuranceApiGatewayHostSpec.java` |
| remote config (`variableCommissionProductHost`)<br>stage: `http://offer-catalog.commission.k8s.stage-dm/` | InsuranceVariableCommissionProduct | `ru/wildberries/insurances/individual/data/InsuranceVariableCommissionProductHostSpec.java` |
| remote config (`transfersIntlHost`)<br>stage: `http://payhub.transfer.k8s.dev-el` | International transfers API | `ru/wildberries/fintech/internationaltransfers/api/common/InternationalTransfersHostSpec.java` |
| remote config (`transfersIntlHost`)<br>stage: `http://payhub.transfer.k8s.dev-el` | International transfers API | `ru/wildberries/fintech/operationhistory/common/data/InternationalTransfersHostSpec.java` |
| remote config (`internationalVirtualCardPromoButtonLink`) | InternationalVirtualCardRedirect | `ru/wildberries/fintech/dashboard/impl/presentation/promoscreens/virtualcard/presentation/InternationalVirtualCardRedirectUrlSpec.java` |
| remote config (`lapiHost`) | Lapi | `ru/wildberries/serverconfig/url/LapiHostSpec.java` |
| remote config (`localBasketPoints`)<br>stage: `https://betta-stg.wildberries.ru/` | Pickup point storage API | `ru/wildberries/serverconfig/url/LocalBasketPointsSpec.java` |
| remote config (`logServiceUrl`) | LogService | `ru/wildberries/serverconfig/url/LogServiceUrlSpec.java` |
| remote config (`loyaltyCbBshRecUrl`) | LoyaltyCbBshRec | `ru/wildberries/walletcashback/data/LoyaltyCbBshRecUrlSpec.java` |
| remote config (`marketingInfo`) | Marketing info API | `ru/wildberries/serverconfig/url/MarketingInfoSpec.java` |
| remote config (`mirLoyaltyRedirectUrl`) | MirLoyaltyRedirect | `ru/wildberries/fintech/bankcard/mirloyalty/status/data/MirLoyaltyRedirectSpec.java` |
| remote config (`mirPayAppDownloadUrl`) | MirPayAppDownload | `ru/wildberries/fintech/bankcard/mirpay/bottomsheet/data/MirPayAppDownloadSpec.java` |
| remote config (`MKKServiceHost`)<br>stage: `https://betta-stg.wildberries.ru` | Microcredit (MKK) API | `ru/wildberries/fintech/mkk/data/MkkSpec.java` |
| remote config (`investProductHost`)<br>stage: `https://invest-stage.wb.ru/` | Investment products API | `ru/wildberries/fintech/invest/common/impl/MobileProductsHostSpec.java` |
| remote config (`trpmPsiDssHost`)<br>stage: `https://dbo-transfers-ingress-controller.dbo-transfers.k8s.dev-xs/trpm-card-service-feature-trp-852/public` | International transfers PCI DSS service | `ru/wildberries/fintech/internationaltransfers/multitransfer/impl/common/data/MultitransferPciDssHostSpec.java` |
| remote config (`napiHost`) | Napi | `ru/wildberries/serverconfig/url/NapiHostSpec.java` |
| remote config | ObserveRevokeSelfRestrictionEsiaUrlUseCase | `ru/wildberries/fintech/wbboost/application/decline/bank/data/ObserveRevokeSelfRestrictionEsiaUrlUseCase.java` |
| remote config (`fintechOpenbankingPartnerAppUrl`) | OpenBankingPartnerApp | `ru/wildberries/fintech/bank/openbanking/impl/alert/OpenBankingPartnerAppUrlSpec.java` |
| remote config (`osagoMarketingMaterialsAgreementURL`) | OsagoAdsConsentPdf | `ru/wildberries/insurances/auto/osago/consent/OsagoAdsConsentPdfUrlSpec.java` |
| remote config (`osagoClientFAQ`) | OsagoClientFaq | `ru/wildberries/insurances/auto/osago/v2/auto/offerpayment/OsagoClientFaqUrlSpec.java` |
| `https://finance.wb.ru/`<br>stage: `https://balance-legal-stage.wb.ru/` | OSAGO insurance API | `ru/wildberries/insurances/individual/data/OsagoHostSpec.java` |
| remote config (`OsagoBaseUrl`) | OsagoPartner | `ru/wildberries/insurances/auto/osago/OsagoPartnerHostSpec.java` |
| `https://android-test.example.com/fail` | OsagoPaymentFailure | `ru/wildberries/insurances/auto/osago/v2/auto/offerpayment/OsagoPaymentFailureUrlSpec.java` |
| `https://android-test.example.com/return` | OsagoPaymentSuccess | `ru/wildberries/insurances/auto/osago/v2/auto/offerpayment/OsagoPaymentSuccessUrlSpec.java` |
| remote config (`osagoServiceAgreementURL`) | OsagoUserConsentPdf | `ru/wildberries/insurances/auto/osago/consent/OsagoUserConsentPdfUrlSpec.java` |
| remote config (`imageGenerationBaseUrl`) | PainterGeneration | `ru/wildberries/imagetools/data/PainterGenerationUrlSpec.java` |
| remote config (`paymentMobileGateway`)<br>stage: `https://mobile-gateway.dev.paywb.com/mobile_api/` | Mobile payment gateway | `ru/wildberries/payments/gateway/api/data/PaymentMobileGatewaySpec.java` |
| remote config (`piggyBankHost`)<br>stage: `https://invest-stage.wb.ru/` | Piggy bank (savings) API | `ru/wildberries/fintech/moneybox/api/PiggyBankHostSpec.java` |
| remote config (`primaryMarketHost`)<br>stage: `https://invest-stage.wb.ru/` | Primary market (investments) API | `ru/wildberries/fintech/primarymarket/impl/PrimaryMarketHostSpec.java` |
| remote config (`productInsuranceHost`)<br>stage: `https://product-insurance-stage.wb.ru/app-gateway` | Product insurance API | `ru/wildberries/insurances/product/data/ProductInsuranceHostSpec.java` |
| remote config (`pushMarketing`) | PushMarketingHostOriginal | `ru/wildberries/bank/push/data/PushMarketingHostOriginalSpec.java` |
| remote config (`pushTokensInWbxBell`)<br>stage: `https://wbx-bell-services-stage.wb.ru/tokens-proxy` | Push tokens proxy | `ru/wildberries/subscriptions/PushTokensInWbxBellHostSpec.java` |
| remote config (`refundFullConditions`) | RefundFullConditions | `ru/wildberries/serverconfig/url/RefundFullConditionsSpec.java` |
| remote config (`cryptoProviderHost`)<br>stage: `https://cdp-stage.wb.ru` | Crypto top-up API | `ru/wildberries/fintech/replenishcrypto/common/util/ReplenishCryptoSpec.java` |
| remote config (`sellerInsuranceUrl`)<br>stage: `https://seller-insurance.portal-stage.wb.ru/aggregator/` | Seller insurance API | `ru/wildberries/insurances/seller/domain/SellerInsuranceHotsSpec.java` |
| remote config (`promoScreenSourceURL`) | ServicesSetting | `ru/wildberries/fintech/transfer/ServicesSettingSpec.java` |
| remote config (`sessionStorageHost`)<br>stage: `https://session-storage.wb.ru` | Session storage API | `ru/wildberries/usersessions/data/SessionStorageHostSpec.java` |
| remote config (`authGatewayHost`) | SessionStorage | `ru/wildberries/usersessions/data/sessionStorage/SessionStorageSpec.java` |
| remote config (`splitterWb`) | SplitterWb | `ru/wildberries/serverconfig/url/SplitterWbSpec.java` |
| remote config (`ssoHost`)<br>stage: `https://sso-stage.wb.ru` | SSO authentication service | `ru/wildberries/auth/data/jwt/remote/SsoServiceSpec.java` |
| remote config (`statisticCollector`) | StatisticCollector | `ru/wildberries/serverconfig/url/StatisticCollectorSpec.java` |
| remote config (`loyaltyBadgesTaskColorsUrl`) | Task | `ru/wildberries/loyalty/common/impl/badges/TaskSpec.java` |
| remote config (`textTranslationConfig`) | TextTranslationServer | `ru/wildberries/texttranslation/TextTranslationServerUrlSpec.java` |
| remote config | UserAgreementUrlRetriever | `ru/wildberries/insurances/common/utils/UserAgreementUrlRetriever.java` |
| remote config (`userGrade`)<br>stage: `https://betta-stg.wildberries.ru/user-grade-proxy/` | User grade proxy | `ru/wildberries/usergrade/UserGradeSpec.java` |
| remote config (`WBSalaryCardOperationHistory`)<br>stage: `https://balance-legal-stage.wb.ru` | WBSalaryCardOperationHistory | `ru/wildberries/fintech/common/bankgateway/WBSalaryCardOperationHistory.java` |
| remote config (`warehouseData`)<br>stage: `https://betta-stg.wildberries.ru/` | WarehouseData | `ru/wildberries/serverconfig/url/WarehouseDataSpec.java` |
| remote config (`wbBalance`)<br>stage: `https://betta-stg.wildberries.ru` | WB Balance API | `ru/wildberries/serverconfig/url/WbBalanceSpec.java` |
| remote config (`redirectFromWbBoostPromoBalansAnonUpridUrl`) | WbBoostPromoBalansAnonUprid | `ru/wildberries/fintech/wbboost/application/promo/domain/WbBoostPromoBalansAnonUpridUrlSpec.java` |
| remote config (`wbBoostTariffLink`) | WbBoostTariffsLink | `ru/wildberries/fintech/wbboost/management/dashboard/domain/WbBoostTariffsLink.java` |
| remote config (`wbIdRedirectHost`) | WBID redirect host | `ru/wildberries/auth/toggles/WbIdRedirectHostSpec.java` |
| remote config (`wbIdService`) | WBID identity service | `ru/wildberries/auth/toggles/WbIdServiceHostSpec.java` |
| remote config (`wbPayFuel`)<br>stage: `https://fueling.dev.paywb.com` | WB Pay fuel API | `ru/wildberries/wbpay/fuel/data/WbPayFuelSpec.java` |
| remote config (`rwbpay`)<br>stage: `https://rwbpay.dev.paywb.com` | WB Pay gateway | `ru/wildberries/serverconfig/url/WbPayGatewaySpec.java` |
| remote config (`wbWallet`)<br>stage: `https://betta-stg.wildberries.ru` | WB Wallet API | `ru/wildberries/serverconfig/url/WbWalletSpec.java` |
| `https://www.wildberries.ru/webview/year-results` | YearSummaryShare | `ru/wildberries/webview/yearsummary/YearSummaryShareUrlSpec.java` |

Additional hosts found in code or resources (outside the `ServerUrls` registry):

| Base URL | Purpose | Evidence in code |
|---|---|---|
| `https://online.wb-bank.ru` | Bank web flows and deep links (wallet onboarding, loan ESIA callback) | `BankWebChangePhoneLinkMatcher`, `DeeplinkGraph`, `FeatureInitializer` |
| `https://wb-bank.ru` | Public site: legal documents, tariffs, app guide | URL constants in `acceptor`, `insurances`, `wbboost` features |
| `https://id.wb.ru` | WBID identity / user-profile API | `https://id.wb.ru/user-profile/api/v3/oidc/userinfo` string |
| `https://session-storage.wb.ru` | Session storage API | `SessionStorageHostSpec` |
| `https://finance.wb.ru` | Insurance gateway and antifraud API | `InsuranceApiGatewayHostSpec`, `OsagoHostSpec`, `AntiFraudService` |
| `https://wb-balance.wildberries.ru` | WB Balance API | `BalanceDisplayModeHostSpec`, `XCanaryModeHeaderProviderImpl` |
| `https://antibot.wildberries.ru` | Antibot SDK base URL | antibot SDK config strings |
| `https://wildtracker.wb.ru/fingerprint/check` | Device fingerprinting endpoint | dex string |
| `https://a.wb.ru/m/batch` | Analytics event batching | `HttpTransport` / analytics config |
| `https://acollector.wb.ru` | Logs, traces and analytics collector | `acollector.wb.ru/logs/v2`, `/traces/v1/traces` |
| `https://sentry.wb.ru` | Sentry crash reporting DSN host | dex string `@sentry.wb.ru/2668` |
| `https://qr.nspk.ru, https://sub.nspk.ru` | SBP bank logo images | dex strings |
| `https://payment.mts.ru` | Partner payment links (games and services) | dex strings |
| `https://static-basket-01.wb.ru, https://static-basket-02.wbbasket.ru` | Static image assets | dex strings |
| `https://wb-maps.wb.ru/api` | Map tiles / style API | `/api/tiles/style/` string |
| `https://gosuslugi.ru` | ESIA (state services) authorization redirect and callback | `BankChangePhoneEsiaRedirectUrl`, `DboRedirectURLFromESIASpec` |
| `https://betta-stg.wildberries.ru` | Stage gateway host (many specs override to it) | stage override constants |
| `https://mobile-gateway.dev.paywb.com/mobile_api/` | Development payment gateway | `PaymentMobileGatewaySpec` |
| `https://rwbpay.dev.paywb.com` | Development WB Pay gateway | `WbPayGatewaySpec` |
| `https://fueling.dev.paywb.com` | Development fuel API | `WbPayFuelSpec` |
| `https://sdk.dev.wbdevel.net/v2.0` | Crypto authorization SDK | `CryptoAuthorizationHostSpec` |

## 4. Common headers, auth and interceptors

### 4.1 Headers added globally

`ru.wildberries.network.okhttp.AddExtraHeadersInterceptor` and `ru.wildberries.bank.auth.signin.data.BankExtraHeaders` add the following to outgoing requests of the shared OkHttp clients:

| Header | Value |
|---|---|
| `Wb-AppType` | `android-bank-fl` |
| `Wb-AppVersion` | app version name |
| `Site-Locale` | country locale (e.g. `RU`) |
| `WB-AppLanguage` | selected application language |
| `devicename` | `Android, <Build.MODEL>(<Build.PRODUCT>)` |
| `deviceId` | device installation id (when the request opts in) |
| `serviceType` | push service type |
| `deviceToken` | push token, when available |
| `User-Agent` | custom WB user agent (feature-flagged / N11 app type) |
| `Wb-AppReferer` | app referer value |
| `X-Canary-Mode` | canary-mode value for canary-enabled hosts |
| `wb-appstate` | `1` when the request is authenticated (`Authorization` or `XWbuid` present) |
| `Cookie` | `wbx-validation-key=<validation key>` for JWT-tagged requests |

Bank API requests add secure-zone and signing headers:

| Header | Value / when |
|---|---|
| `wb-bank-access-token` | bank access token (secure-zone, PDF viewer and document downloads) |
| `x-platform-session-id` | platform session id (secure zone) |
| `deviceId` | installation id on document downloads |
| `x-bank-user-id` | bank user id (partner payments, insurance, vehicle catalog) |
| `x-signature`, `x-signature-date` | request signature and its date (partner payments) |
| `x-hmac-content` | HMAC-SHA256 digest of the request content |
| `x-hmac-auth` | `HMAC-SHA256 Credential=<key-id>&SignedHeaders=x-hmac-content&Signature=<base64>` |
| `x-access-token` | WBID access token on WBID requests |
| `x-rwb-trace` | trace token (performance tracing interceptor and Cronet listener) |
| `x-media-content` | media-content tag forwarded for CDN requests |
| `X-Request-Seal` | request seal header used by search/product requests |
| `X-Correlation-ID`, `X-Scope-OrgID` | observability correlation headers |
| `X-Guardium-Antibot-*`, `X-AntiBot-*` | antibot SDK version/integrity/key-envelope/signature headers |
| `Proxy-Authorization` | stripped/ignored in error headers (never logged) |

### 4.2 Authentication model

- **WBID JWT session.** The access token is a JWT; it is decoded client-side (`AccessToken.Payload`) and sent as `Authorization: Bearer <access token>`. The companion validation key is sent as `Cookie: wbx-validation-key=<key>` (also `X-WBID-Validation-Key` on some flows). Tokens are persisted in Room tables `WBIDLocalUserEntity` and `AuthLocalUserEntity` (columns `user_id`, `encoded_access_token`, `validation_key`, `refresh_token`, `is_access_token_actual`, `is_active`), with SQLCipher encryption.
- **Bank session.** Secure-zone requests carry `wb-bank-access-token` plus `x-platform-session-id`; the bank access token is stored separately and cleared by `ClearWbBankAccessTokenUseCaseImpl`.
- **Refresh.** `TokenRefreshUseCaseImpl`/`RefreshTokenUseCaseImpl` refresh tokens through `api/auth-core/auth/token/refresh`; the refresh cadence is governed by the `fintech2FARefreshTokenSec` setting (default 60 s). On HTTP 401/403 with an empty body the interceptor logs the user out when the URL is eligible (`LogoutOnUnAuthErrorUseCase`).
- **HMAC signing.** A device-bound RSA key pair signs requests; the HMAC signing key is fetched encrypted from `/api/pki/public/v1/hmac/get-key` and decrypted locally (`CreateHmacHeadersForRequestUseCase`). On HMAC errors `HmacAuthExceptionResponseHandlerImpl` recreates the key and retries the original request.
- **Secure zone.** PIN set/change/reset/validate, OTP and biometric flows (`ru.wildberries.securezone.enter.*`) guard sensitive operations; PINs are encrypted before transmission (`SetPinRequest`, `AuthorizePinRequestDto`).
- **WBID login.** Authorization-code/SSO flows against `auth-core`/`sso` hosts, with ESIA (Gosuslugi) redirect callbacks and captcha challenges (`/api/challenge*`).
- **Secrets.** Token values, validation keys, HMAC keys and certificate bodies are deliberately not reproduced; only their role and the header/storage names are documented.

## 5. Endpoint catalog

Grouped by feature module (package-derived, see section 1), then by the class that declares the request. Every row is one HTTP request call site (rows with the same class, verb and path are merged).

**Column legend**

- **Verb** - HTTP method (`GET`, `POST`, `PUT`, `PATCH`, `DELETE`, `HEAD`).
- **Path** - path built by the URL builder, exactly as in the source; `{}` is a runtime path segment; *(dynamic URL)* means the whole URL is passed at runtime.
- **Params / body / headers** - `host:` is the `ServerUrls.Spec` that supplies the base URL; `body:` is the serialized request type; `path:`, `query:`, `query-map:`, `query-name:`, `header:`, `header-map:`, `field:`, `field-map:`, `part:`, `part-map:`, `tag:`, `url:` are Retrofit parameter kinds (bundled SDK interfaces only); `Type?` is nullable; `[multipart]`, `[form-urlencoded]` are method-level flags; `hdr:` lines are static `@Headers`.
- **Response** - deserialized response type (element type of the call wrapper for SDK interfaces).

Quick stats:

| Module | Endpoints | Interfaces |
|---|---|---|
| [`bank.auth`](#51-bankauth) | 1 | 1 |
| [`bank.fintechsdkintegration`](#52-bankfintechsdkintegration) | 3 | 1 |
| [`bank.openwallet`](#53-bankopenwallet) | 1 | 1 |
| [`bank.walletstatus`](#54-bankwalletstatus) | 2 | 1 |
| [`fintech.acceptor`](#55-fintechacceptor) | 8 | 5 |
| [`fintech.account`](#56-fintechaccount) | 23 | 18 |
| [`fintech.balance`](#57-fintechbalance) | 1 | 1 |
| [`fintech.bankcard`](#58-fintechbankcard) | 20 | 15 |
| [`fintech.changephone`](#59-fintechchangephone) | 5 | 3 |
| [`fintech.core`](#510-fintechcore) | 2 | 1 |
| [`fintech.creditrating`](#511-fintechcreditrating) | 9 | 3 |
| [`fintech.dashboard`](#512-fintechdashboard) | 6 | 4 |
| [`fintech.data`](#513-fintechdata) | 5 | 1 |
| [`fintech.dbo`](#514-fintechdbo) | 1 | 1 |
| [`fintech.deposit`](#515-fintechdeposit) | 21 | 11 |
| [`fintech.dfa`](#516-fintechdfa) | 28 | 27 |
| [`fintech.internationaltransfers`](#517-fintechinternationaltransfers) | 17 | 12 |
| [`fintech.invest`](#518-fintechinvest) | 2 | 2 |
| [`fintech.loan`](#519-fintechloan) | 10 | 7 |
| [`fintech.loyalty`](#520-fintechloyalty) | 6 | 5 |
| [`fintech.mkk`](#521-fintechmkk) | 8 | 6 |
| [`fintech.moneybox`](#522-fintechmoneybox) | 21 | 21 |
| [`fintech.offer`](#523-fintechoffer) | 5 | 3 |
| [`fintech.onboarding`](#524-fintechonboarding) | 16 | 6 |
| [`fintech.operationhistory`](#525-fintechoperationhistory) | 10 | 10 |
| [`fintech.operationshistory`](#526-fintechoperationshistory) | 5 | 3 |
| [`fintech.paidnotifications`](#527-fintechpaidnotifications) | 5 | 3 |
| [`fintech.pdl`](#528-fintechpdl) | 1 | 1 |
| [`fintech.primarymarket`](#529-fintechprimarymarket) | 27 | 26 |
| [`fintech.referralprogram`](#530-fintechreferralprogram) | 3 | 3 |
| [`fintech.replenish`](#531-fintechreplenish) | 15 | 4 |
| [`fintech.savingsaccount`](#532-fintechsavingsaccount) | 19 | 17 |
| [`fintech.sbp`](#533-fintechsbp) | 5 | 2 |
| [`fintech.transfer`](#534-fintechtransfer) | 38 | 21 |
| [`fintech.transfersentrypoint`](#535-fintechtransfersentrypoint) | 3 | 3 |
| [`fintech.wallet`](#536-fintechwallet) | 7 | 3 |
| [`fintech.wbbanklogger`](#537-fintechwbbanklogger) | 1 | 1 |
| [`fintech.wbboost`](#538-fintechwbboost) | 15 | 11 |
| [`insurances.auto`](#539-insurancesauto) | 2 | 1 |
| [`sdk.spay`](#540-sdkspay) | 24 | 3 |
| [`securezone.activesessions`](#541-securezoneactivesessions) | 3 | 1 |
| [`securezone.enter`](#542-securezoneenter) | 12 | 12 |
| [`securezone.hmac`](#543-securezonehmac) | 1 | 1 |
| [`securezone.tokenrefresh`](#544-securezonetokenrefresh) | 1 | 1 |
| [`walletcashback.data`](#545-walletcashbackdata) | 2 | 1 |
| [`walletcashback.walletcashbackscreen`](#546-walletcashbackwalletcashbackscreen) | 2 | 2 |
| [`walletpayqrcode.common`](#547-walletpayqrcodecommon) | 1 | 1 |
| [`walletpayqrcode.paymentscreen`](#548-walletpayqrcodepaymentscreen) | 3 | 2 |
| [`walletpayqrcode.uniqr`](#549-walletpayqrcodeuniqr) | 3 | 1 |
| [`withdrawal.data`](#550-withdrawaldata) | 5 | 1 |

### 5.1 `bank.auth` (1 endpoint)

#### `CheckOtpRecoveryDataSource`

*Source:* `ru/wildberries/bank/auth/signin/data/CheckOtpRecoveryDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `api/auth-core/auth/otp/check/recovery` | host: `BankGatewayHostOriginalSpec`<br>body: `CheckOtpRecoveryRequest` | `CheckOtpRecoveryResponse` |

### 5.2 `bank.fintechsdkintegration` (3 endpoints)

#### `FintechShippingsDataSource`

*Source:* `ru/wildberries/bank/fintechsdkintegration/bankcard/shipping/FintechShippingsDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| PUT | `/delivery-points-storage/api/v1/user/point` | host: `LocalBasketPointsSpec`<br>body: `AddPickPointRequest` | `Unit` |
| DELETE | `{}` | host: `LocalBasketPointsSpec` | `Unit` |
| GET | `/delivery-points-storage/api/v2/user/points` | host: `LocalBasketPointsSpec` | `SavedShippingsResponseV2DTO` |

### 5.3 `bank.openwallet` (1 endpoint)

#### `BankCreateWalletDataSource`

*Source:* `ru/wildberries/bank/openwallet/data/BankCreateWalletDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/wb-wallet/api/v2/wallet/create` | host: `WbWalletSpec`<br>body: `CreateWalletRequestDto` | `Unit` |

### 5.4 `bank.walletstatus` (2 endpoints)

#### `BankRemoteWalletStatusDataSourceImpl`

*Source:* `ru/wildberries/bank/walletstatus/BankRemoteWalletStatusDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/wb-wallet/api/v1/wallet/check` | host: `WbWalletSpec` | `WalletStatusDto` |
| GET | `/api/auth-core/v1/wallet/check` | host: `BankGatewayHostOriginalSpec` | `WalletStatusDto` |

### 5.5 `fintech.acceptor` (8 endpoints)

#### `UserRelationDetailsDataSource`

*Source:* `ru/wildberries/fintech/acceptor/data/details/datasource/UserRelationDetailsDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `v1/relations/acceptor/approve` | host: `AcceptorBaseUrlSpec`<br>body: `ApproveAcceptorRequestDto` | - |
| POST | `v1/relations/acceptor/remove` | host: `AcceptorBaseUrlSpec`<br>body: `RemoveAcceptorRequestDto` | - |
| GET | `{}` | host: `AcceptorBaseUrlSpec` | `UserRelationDetailsDto` |

#### `OperationDetailsDataSource`

*Source:* `ru/wildberries/fintech/acceptor/data/operations/datasource/OperationDetailsDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `v1/operations/acceptor/approve` | host: `AcceptorBaseUrlSpec`<br>body: `ApproveOperationRequestDto` | - |
| GET | `{}` | host: `AcceptorBaseUrlSpec` | `String`<br>`OperationDetailsDto` |

#### `AssignAcceptorDataSource`

*Source:* `ru/wildberries/fintech/acceptor/data/assign/datasource/AssignAcceptorDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `v1/relations/acceptor/assign` | host: `AcceptorBaseUrlSpec`<br>body: `AssignAcceptorRequestDto` | - |

#### `CheckAcceptorDataSource`

*Source:* `ru/wildberries/fintech/acceptor/data/check/datasource/CheckAcceptorDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `v1/relations/acceptor/check` | host: `AcceptorBaseUrlSpec`<br>body: `CheckAcceptorRequestDto` | `CheckAcceptorResponseDto` |

#### `UserRelationsDataSource`

*Source:* `ru/wildberries/fintech/acceptor/data/relations/datasource/UserRelationsDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `v1/customer/status/full` | host: `AcceptorBaseUrlSpec` | `UsersRelationStateDto` |

### 5.6 `fintech.account` (23 endpoints)

#### `AccountClosingRemoteDataSourceImpl`

*Source:* `ru/wildberries/fintech/account/closing/data/AccountClosingRemoteDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/retail-account-closure/v1/closures{}` | host: `BankGatewayHostOriginalSpec` | `AccountClosingResponseDto` |
| POST | `/api/retail-account-closure/v1/closures` | host: `BankGatewayHostOriginalSpec` | `AccountClosingResponseDto` |
| POST | `/api/retail-account-closure/v1/closures{}requisites` | host: `BankGatewayHostOriginalSpec`<br>body: `SubmitRequisitesRequestDto` | `AccountClosingResponseDto` |

#### `AccountDetailsDataSourceImpl`

*Source:* `ru/wildberries/fintech/account/details/impl/data/AccountDetailsDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | *(dynamic URL)* | host: `BankGatewayHostOriginalSpec` | `AccountDetailsDto` |
| GET | `/api/product/v1/get-accounts-by-user` | host: `BankGatewayHostOriginalSpec` | `AccountDetailsDto` |

#### `ChallengeDataSource`

*Source:* `ru/wildberries/fintech/account/onboarding/statusdata/impl/ChallengeDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/challenge/status` | host: `BankGatewayHostOriginalSpec`<br>body: `ChallengeStatusRequestDto` | `GetChallengeStatusResponseDto` |
| POST | `/api/challenge/last` | host: `BankGatewayHostOriginalSpec`<br>body: `LastChallengeRequestDto` | `LastChallengeResponseDto` |

#### `GosuslugiUpdateDataSourceImpl`

*Source:* `ru/wildberries/fintech/account/gosuslugi/update/data/GosuslugiUpdateDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/challenge/update` | host: `BankGatewayHostOriginalSpec`<br>body: `GosuslugiUpdateRequestDto` | `GosuslugiUpdateResponseDto` |
| POST | `/api/challenge` | host: `BankGatewayHostOriginalSpec`<br>body: `InitiateGosuslugiUpdateRequestDto` | `InitiateGosuslugiUpdateResponseDto` |

#### `AccountInterestEarnedDataSourceImpl`

*Source:* `ru/wildberries/fintech/account/interest/impl/common/data/AccountInterestEarnedDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `{}` | host: `BankGatewayHostOriginalSpec` | `AccountInterestEarnedDto` |

#### `AccountOffersDataSource`

*Source:* `ru/wildberries/fintech/account/interest/impl/common/data/AccountOffersDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/product/v1/get-account-offers` | host: `BankGatewayHostOriginalSpec` | `AccountOffer` |

#### `AccountOnboardingIdentificationPVZPickupPointsDataSourceImpl`

*Source:* `ru/wildberries/fintech/account/onboarding/identification/pvz/map/data/AccountOnboardingIdentificationPVZPickupPointsDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | *(dynamic URL)* | host: `BankGatewayHostOriginalSpec` | `List` |

#### `AccountOnboardingUnepResignStatusDataSourceImpl`

*Source:* `ru/wildberries/fintech/account/onboarding/initiateonboarding/data/AccountOnboardingUnepResignStatusDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/challenge` | host: `BankGatewayHostOriginalSpec`<br>body: `AccountOnboardingStatusRequestDto` | `AccountOnboardingUnepStatusResponseDto` |

#### `AccountOnboardingUpdatePersonalDataDataSourceImpl`

*Source:* `ru/wildberries/fintech/account/onboarding/personaldatacheckerror/data/AccountOnboardingUpdatePersonalDataDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/challenge/update` | host: `BankGatewayHostOriginalSpec`<br>body: `AccountOnboardingUpdatePersonalDataChallengeUpdateRequestDto` | `AccountOnboardingUpdatePersonalDataChallengeUpdateResponseDto` |

#### `AddressSuggestionsDataSourceImpl`

*Source:* `ru/wildberries/fintech/account/onboarding/common/selectaddressbottomsheet/data/AddressSuggestionsDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/dadata/suggestions/api/4_1/rs/suggest/address` | host: `BankGatewayHostOriginalSpec`<br>body: `GetAddressSuggestionsRequestDto` | `GetAddressSuggestionsResponseDto` |

#### `CancelOnboardingDataSourceImpl`

*Source:* `ru/wildberries/fintech/account/onboarding/data/CancelOnboardingDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/challenge/cancel` | host: `BankGatewayHostOriginalSpec`<br>body: `CancelOnboardingRequestDto` | `CancelOnboardingResponseDto` |

#### `DocumentsDataSourceImpl`

*Source:* `ru/wildberries/fintech/account/onboarding/signdocuments/data/DocumentsDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/challenge/get_documents` | host: `BankGatewayHostOriginalSpec`<br>body: `GetDocumentsRequestDto` | `JsonElement` |

#### `PickAddressNewUpdateAddressDataSourceImpl`

*Source:* `ru/wildberries/fintech/account/onboarding/pickaddressnew/common/data/PickAddressNewUpdateAddressDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/challenge/update` | host: `BankGatewayHostOriginalSpec`<br>body: `PickAddressNewUpdateAddressRequestDto` | `PickAddressNewUpdateAddressResponseDto` |

#### `SignDocumentsDataSourceImpl`

*Source:* `ru/wildberries/fintech/account/onboarding/signdocuments/data/SignDocumentsDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | *(dynamic URL)* | host: `BankGatewayHostOriginalSpec`<br>body: `SignDocumentsRequestDto`<br>body: `SignSingleDocumentsRequestDto`<br>body: `SignSingleDocumentsWithOtpRequestDto` | `SignDocumentsResponseDto` |

#### `SmsCodeIdentificationDataSourceImpl`

*Source:* `ru/wildberries/fintech/account/onboarding/identification/sms/data/SmsCodeIdentificationDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/challenge/update` | host: `BankGatewayHostOriginalSpec`<br>body: `SmsCodeIdentificationRequestDto` | `SmsCodeIdentificationResponseDto` |

#### `UpdateAddressDataSourceImpl`

*Source:* `ru/wildberries/fintech/account/onboarding/pickaddress/intro/data/UpdateAddressDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/challenge/update` | host: `BankGatewayHostOriginalSpec`<br>body: `UpdateAddressRequestDto` | `UpdateAddressResponseDto` |

#### `UpdateBirthDateDataSourceImpl`

*Source:* `ru/wildberries/fintech/account/onboarding/identification/mtsid/birthdateselection/data/UpdateBirthDateDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/challenge/update` | host: `BankGatewayHostOriginalSpec`<br>body: `UpdateBirthDateRequestDto` | `UpdateBirthDateResponseDto` |

#### `UpdateChallengeDataSourceImpl`

*Source:* `ru/wildberries/fintech/account/onboarding/common/data/UpdateChallengeDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/challenge/update` | host: `BankGatewayHostOriginalSpec`<br>body: `UpdateChallengeRequestDto` | `UpdateChallengeResponseDto` |

### 5.7 `fintech.balance` (1 endpoint)

#### `RemoteBalanceDataSource`

*Source:* `ru/wildberries/fintech/balance/impl/data/RemoteBalanceDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `wb-balance/api/v1/balance/money` | host: `WbBalanceSpec` | `BalanceDto` |

### 5.8 `fintech.bankcard` (20 endpoints)

#### `AdditionalCardAvailabilityDataSource`

*Source:* `ru/wildberries/fintech/bankcard/common/additionalcard/data/AdditionalCardAvailabilityDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/card-offers/v1/offer/check-additional-card` | host: `BankGatewayHostOriginalSpec` | `AdditionalCardAvailabilityDto` |
| GET | `/api/card-offers/v2/offer/check-additional-card` | host: `BankGatewayHostOriginalSpec` | `AdditionalCardAvailabilityV2Dto` |

#### `LimitsDataSourceImpl`

*Source:* `ru/wildberries/fintech/bankcard/limits/common/data/LimitsDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/card-tariff/v1/limits` | host: `BankGatewayHostOriginalSpec` | `CustomerLimitsInfoResponseDto` |
| POST | `/api/card-tariff/v1/limits` | host: `BankGatewayHostOriginalSpec`<br>body: `PostCardLimitRequestDto` | `PostCardLimitResponseDto` |

#### `MirLoyaltyDataSource`

*Source:* `ru/wildberries/fintech/bankcard/mirloyalty/common/data/MirLoyaltyDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/payment-cards/v1/card/loyalty/agreements` | host: `BankGatewayHostOriginalSpec` | `MirLoyaltyAgreementsResponseDto` |
| POST | `{}` | host: `BankGatewayHostOriginalSpec` | `MirLoyaltyActivationResultResponseDto` |

#### `OffersDataSourceImpl`

*Source:* `ru/wildberries/fintech/bankcard/common/data/OffersDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/card-offers/v1/offer/active` | host: `BankGatewayHostOriginalSpec` | `V1` |
| GET | `/api/card-offers/v2/offer/active` | host: `BankGatewayHostOriginalSpec` | `V2` |

#### `ShippingsForCardRemoteDataSource`

*Source:* `ru/wildberries/fintech/bankcard/order/shipping/data/ShippingsForCardRemoteDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/card-offers/v2/offer/create-additional-card` | host: `BankGatewayHostOriginalSpec`<br>body: `AdditionalCardOrderV2RequestDto` | `CardOrderV2ResponseDto` |
| POST | `/api/card-offers/v2/offer/create-order` | host: `BankGatewayHostOriginalSpec`<br>body: `CardOrderV2RequestDto` | `CardOrderV2ResponseDto` |

#### `ActivateCardDataSourceImpl`

*Source:* `ru/wildberries/fintech/bankcard/activation/data/ActivateCardDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/cardinventory/v1/card/activation` | host: `BankGatewayHostOriginalSpec`<br>body: `ActivateCardRequestDto` | `Unit` |

#### `BankCardOperationHistoryDataSourceImpl`

*Source:* `ru/wildberries/fintech/bankcard/operationhistory/list/data/BankCardOperationHistoryDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `{}` | host: `BankGatewayHostOriginalSpec` | `BankCardOperationDetailsResponseDto` |

#### `BankCardRequisitesDataSource`

*Source:* `ru/wildberries/fintech/bankcard/details/requisites/data/BankCardRequisitesDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/card-secure/v1/card/details` | host: `BankGatewayHostOriginalSpec`<br>body: `GetCardRequisitesRequestDto` | `GetCardRequisitesResponseDto` |

#### `CardPromoCampaignDataSource`

*Source:* `ru/wildberries/fintech/bankcard/promotion/campaign/data/CardPromoCampaignDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | *(dynamic URL)* | host: `BankGatewayHostOriginalSpec` | `CardPromoCampaignRewardsResponseDto` |

#### `ChangeCardStatusDataSource`

*Source:* `ru/wildberries/fintech/bankcard/details/common/data/ChangeCardStatusDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| PUT | `/api/payment-cards/v1/card/status/client` | host: `BankGatewayHostOriginalSpec`<br>body: `UpdateCardStatusRequestDto` | `Unit` |

#### `EncryptCardDataSource`

*Source:* `ru/wildberries/fintech/bankcard/mirpay/bottomsheet/data/EncryptCardDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/payment-cards/v1/tokenization/encrypt` | host: `BankGatewayHostOriginalSpec` | `EncryptCardResponseDto` |

#### `GetCardActivatePublicKeyDataSourceImpl`

*Source:* `ru/wildberries/fintech/bankcard/activation/data/GetCardActivatePublicKeyDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/cardinventory/v1/card/get-public-key` | host: `BankGatewayHostOriginalSpec` | - |

#### `GetPinPublicKeyDataSourceImpl`

*Source:* `ru/wildberries/fintech/bankcard/setpin/setpin/data/GetPinPublicKeyDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/card-secure/v1/pin/get-public-key` | host: `BankGatewayHostOriginalSpec` | - |

#### `RenameCardDataSourceImpl`

*Source:* `ru/wildberries/fintech/bankcard/rename/data/RenameCardDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/payment-cards/v1/card/set-name` | host: `BankGatewayHostOriginalSpec`<br>body: `RenameCardRequestDto` | `Unit` |

#### `SetPinDataSourceImpl`

*Source:* `ru/wildberries/fintech/bankcard/setpin/setpin/data/SetPinDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| PUT | `/api/card-secure/v1/pin/set` | host: `BankGatewayHostOriginalSpec`<br>body: `SetPinRequestDto` | `Unit` |

### 5.9 `fintech.changephone` (5 endpoints)

#### `BankChangePhoneSignatureServiceDataSourceImpl`

*Source:* `ru/wildberries/fintech/changephone/data/BankChangePhoneSignatureServiceDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `{}` | host: `BankGatewayHostOriginalSpec` | `BankChangePhoneGetSignProcessResponseDto` |
| POST | `{}` | host: `BankGatewayHostOriginalSpec`<br>body: `BankChangePhonePostVerifyOtpSignatureServiceRequestDto` | `Unit` |
| POST | `/api/signature-service/v1/sign/process/verify` | host: `BankGatewayHostOriginalSpec`<br>body: `BankChangePhonePostVerifySignedDocumentsRequestDto` | `Unit` |

#### `BankChangePhoneOrchestratorServiceWithBankAuthDataSourceImpl`

*Source:* `ru/wildberries/fintech/changephone/data/BankChangePhoneOrchestratorServiceWithBankAuthDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `{}` | host: `BankGatewayHostOriginalSpec`<br>body: `BankChangePhonePostVerifyOtpRequestDto` | `BankChangePhonePostSignProcessResponseDto`<br>`BankChangePhonePostVerifyOtpResponseDto` |

#### `BankChangePhoneReportServiceDataSourceImpl`

*Source:* `ru/wildberries/fintech/changephone/data/BankChangePhoneReportServiceDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `{}` | host: `BankGatewayHostOriginalSpec` | `BankChangePhoneGetDownloadLinkResponseDto` |

### 5.10 `fintech.core` (2 endpoints)

#### `HintsRemoteDataSourceImpl`

*Source:* `ru/wildberries/fintech/core/tooltip/impl/data/datasource/HintsRemoteDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | *(dynamic URL)* | host: `BankGatewayHostOriginalSpec` | `HintsResponseDto` |
| POST | *(dynamic URL)* | host: `BankGatewayHostOriginalSpec`<br>body: `HintStateRequestDto` | - |

### 5.11 `fintech.creditrating` (9 endpoints)

#### `SigningDataSourceImpl`

*Source:* `ru/wildberries/fintech/creditrating/signature/data/SigningDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/credit-rating-bank-platform/v1/signing` | host: `BankGatewayHostOriginalSpec`<br>body: `CreateSigningRequestDto` | `CreateSigningResponseDto` |
| GET | `{}` | host: `BankGatewayHostOriginalSpec` | `GetSignProcessStatusResponseDto`<br>`StartSignProcessResponseDto` |
| POST | `{}` | host: `BankGatewayHostOriginalSpec`<br>body: `VerifyOtpRequestDto` | `Unit` |
| POST | `/api/signature-service/v1/sign/process/verify` | host: `BankGatewayHostOriginalSpec`<br>body: `VerifySignedRequestDto` | `Unit` |

#### `ConsentDataSourceImpl`

*Source:* `ru/wildberries/fintech/creditrating/common/data/ConsentDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/credit-rating-bank-platform/v1/consent/exists` | host: `BankGatewayHostOriginalSpec` | `CheckConsentResponseDto` |
| POST | `/api/credit-rating-bank-platform/v1/consent` | host: `BankGatewayHostOriginalSpec`<br>body: `CreateConsentRequestDto` | `CreateConsentResponseDto` |
| GET | `apicredit-rating-bank-platformv1consent{}link` | host: `BankGatewayHostOriginalSpec` | `GetDocumentLinkResponseDto` |

#### `RatingDataSourceImpl`

*Source:* `ru/wildberries/fintech/creditrating/common/data/RatingDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/credit-rating-bank-platform/v1/rating` | host: `BankGatewayHostOriginalSpec`<br>body: `CalculateRatingRequestDto` | `Unit` |
| GET | `/api/credit-rating-bank-platform/v2/rating` | host: `BankGatewayHostOriginalSpec` | `GetRatingResponseDto` |

### 5.12 `fintech.dashboard` (6 endpoints)

#### `ActsDataSource`

*Source:* `ru/wildberries/fintech/dashboard/impl/data/ActsDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/goldbars/v1/acts` | host: `GoldBarsHostSpec` | `ActsResponse` |
| POST | `/api/goldbars/v1/sign-act` | host: `GoldBarsHostSpec`<br>body: `SignActRequest` | `Unit` |

#### `FintechBannerAggregatorDataSource`

*Source:* `ru/wildberries/fintech/dashboard/impl/data/FintechBannerAggregatorDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/v1/banners` | host: `FintechBannerAggregatorHostSpec`<br>body: `GetBannersRequest` | `FintechCarouselBannerResponseDto` |
| POST | `/api/v2/banners` | host: `FintechBannerAggregatorHostSpec`<br>body: `WalletTypeRequest` | `FintechHybridCarouselBannerResponseDto` |

#### `GlobalSearchDataSource`

*Source:* `ru/wildberries/fintech/dashboard/globalsearch/data/GlobalSearchDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | *(dynamic URL)* | host: `BankGatewayHostOriginalSpec`<br>body: `SearchQueryRequestDto`<br>body: `SearchTypeaheadRequestDto` | `SearchResponseDto`<br>`SearchTypeaheadResponseDto` |

#### `MonthlyExpensesDataSource`

*Source:* `ru/wildberries/fintech/dashboard/impl/data/expenses/MonthlyExpensesDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/wb-balance/api/v1/balance/expenses` | host: `WbBalanceSpec` | `MonthlyExpensesResponseDto` |

### 5.13 `fintech.data` (5 endpoints)

#### `StatementListDataSourceImpl`

*Source:* `ru/wildberries/fintech/data/StatementListDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | *(dynamic URL)* | host: `BankGatewayHostOriginalSpec` | `List` |
| GET | `api/account-reports/v2/reports/available/individual` | host: `BankGatewayHostOriginalSpec` | `List` |
| GET | `{}` | host: `BankGatewayHostOriginalSpec` | `StatementFileUrlResponse` |
| POST | `api/account-reports/v1/reports/history` | host: `BankGatewayHostOriginalSpec`<br>body: `DepositAccountStatementRequest` | `StatementsResponse` |
| POST | `api/account-reports/v2/reports/history` | host: `BankGatewayHostOriginalSpec`<br>body: `DepositAccountStatementRequestV3` | `StatementsResponse` |

### 5.14 `fintech.dbo` (1 endpoint)

#### `FindProductsDataSourceImpl`

*Source:* `ru/wildberries/fintech/dbo/common/impl/data/FindProductsDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | *(dynamic URL)* | host: `BankGatewayHostOriginalSpec` | `FindProductsResponse` |

### 5.15 `fintech.deposit` (21 endpoints)

#### `RefillDepositDataSourceImpl`

*Source:* `ru/wildberries/fintech/deposit/impl/replenish/data/RefillDepositDataSourceImpl$confirmRefillAgreement$2.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/deposit-fl-core/v1/print/agreement` | host: `BankGatewayHostOriginalSpec`<br>body: `AgreementConfirmationRequest` | - |
| GET | `/api/deposit-fl-core/v1/deposit/refill{}` | host: `BankGatewayHostOriginalSpec` | `DepositRefillingStatusResponse` |
| POST | `/api/deposit-fl-core/v2/deposit/refill` | host: `BankGatewayHostOriginalSpec`<br>body: `DepositRefillRequest` | `DepositRefillResponse` |
| POST | `/api/deposit-fl-core/v1/deposit/refill/secondary` | host: `BankGatewayHostOriginalSpec`<br>body: `DepositSecondaryRefillRequest` | `Unit` |
| POST | `/api/deposit-fl-core/v3/deposit/refill` | host: `BankGatewayHostOriginalSpec`<br>body: `DepositRefillRequest` | `DepositRefillResponseV3` |

#### `ChallengeV1DataSourceImpl`

*Source:* `ru/wildberries/fintech/deposit/impl/common/challenge/data/ChallengeV1DataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/challenge/status` | host: `BankGatewayHostOriginalSpec`<br>body: `ChallengeStatusV1Request` | `ChallengeStatusV1Response` |
| POST | `/api/challenge/last` | host: `BankGatewayHostOriginalSpec`<br>body: `ChallengeLastV1Request` | `ChallengeLastV1Response` |
| POST | `/api/challenge` | host: `BankGatewayHostOriginalSpec`<br>body: `ChallengeV1Request` | `ChallengeV1Response` |

#### `OpenDepositDataSourceImpl`

*Source:* `ru/wildberries/fintech/deposit/impl/open/data/OpenDepositDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/challenge/get_documents` | host: `BankGatewayHostOriginalSpec`<br>body: `ChallengeGetDocumentRequest` | `ChallengeGetDocumentResponse` |
| GET | `/api/deposit-fl-core/v1/rates` | host: `BankGatewayHostOriginalSpec` | `DepositResponse` |
| POST | `/api/challenge/sign_document` | host: `BankGatewayHostOriginalSpec`<br>body: `ChallengeSignDocumentRequest` | `ChallengeSignDocumentResponse` |

#### `DepositRatesDataSource`

*Source:* `ru/wildberries/fintech/deposit/impl/calculator/data/DepositRatesDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/deposit-fl-core/v2/rates` | host: `BankGatewayHostOriginalSpec` | `DepositRatesResponse` |
| GET | `/api/deposit-fl-core/v3/rates` | host: `BankGatewayHostOriginalSpec` | `DepositRatesResponse` |

#### `DepositWithdrawDataSourceImpl`

*Source:* `ru/wildberries/fintech/deposit/impl/transfer/enteramount/data/DepositWithdrawDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/deposit-fl-core/v1/deposit/withdraw{}` | host: `BankGatewayHostOriginalSpec` | `DepositWithdrawStatusResponse` |
| POST | `/api/deposit-fl-core/v1/deposit/withdraw` | host: `BankGatewayHostOriginalSpec`<br>body: `DepositWithdrawRequest` | `Unit` |

#### `CloseDepositDataSourceImpl`

*Source:* `ru/wildberries/fintech/deposit/impl/close/data/CloseDepositDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/deposit-fl-core/v1/deposit/close` | host: `BankGatewayHostOriginalSpec`<br>body: `CloseDepositRequest` | `CloseDepositResponse` |

#### `DepositClosingStatusDataSource`

*Source:* `ru/wildberries/fintech/deposit/impl/closeresult/data/DepositClosingStatusDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `{}` | host: `BankGatewayHostOriginalSpec` | `DepositClosingStatusResponse` |

#### `DepositNameDataSource`

*Source:* `ru/wildberries/fintech/deposit/impl/rename/data/DepositNameDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| PUT | `/api/deposit-fl-core/v1/deposit/{}/name` | host: `BankGatewayHostOriginalSpec`<br>body: `DepositNameRequest` | `DepositNameResponse` |

#### `DepositRatesV3RemoteDataSource`

*Source:* `ru/wildberries/fintech/deposit/impl/common/data/rates/DepositRatesV3RemoteDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/deposit-fl-core/v3/rates` | host: `BankGatewayHostOriginalSpec` | `DepositRatesResponse` |

#### `OrderCloseDepositDataSourceImpl`

*Source:* `ru/wildberries/fintech/deposit/impl/dashboard/data/OrderCloseDepositDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `{}` | host: `BankGatewayHostOriginalSpec` | - |

#### `SbpIncomingTransferDataSource`

*Source:* `ru/wildberries/fintech/deposit/impl/transfer/enteramount/data/SbpIncomingTransferDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/wb-wallet/api/v1/wallet/tx/incoming` | host: `WbWalletSpec`<br>body: `SbpIncomingTransferRequest` | `SbpIncomingTransferResponse` |

### 5.16 `fintech.dfa` (28 endpoints)

#### `GetDFAAssetDataSourceImpl`

*Source:* `ru/wildberries/fintech/dfa/impl/common/data/GetDFAAssetDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/dfa/v1/get-asset` | host: `DFAHostSpec` | `DFAAssetDto` |
| GET | `/api/dfa/v1/get-asset-by-claim` | host: `DFAHostSpec` | `DFAAssetDto` |

#### `DFAPrepareBalanceReplenishmentDataSourceImpl`

*Source:* `ru/wildberries/fintech/dfa/impl/transfer/confirmation/data/DFAPrepareBalanceReplenishmentDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/dfa/v1/prepare-balance-replenishment` | host: `DFAHostSpec`<br>body: `DFAPrepareBalanceReplenishmentRequestDTO` | `DFAPrepareBalanceReplenishmentDTO` |

#### `DFARefillConfirmationDataSourceImpl`

*Source:* `ru/wildberries/fintech/dfa/impl/transfer/refill/data/DFARefillConfirmationDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/dfa/v2/balance-replenishment` | host: `DFAHostSpec`<br>body: `Request` | `Unit` |

#### `DFATransferOperationStatusDataSourceImpl`

*Source:* `ru/wildberries/fintech/dfa/impl/transfer/confirmation/data/DFATransferOperationStatusDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/dfa/v1/get-update-balance-status` | host: `DFAHostSpec` | `DFATransferStatusDTO` |

#### `DFAWithdrawConfirmationDataSourceImpl`

*Source:* `ru/wildberries/fintech/dfa/impl/transfer/withdraw/data/DFAWithdrawConfirmationDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/dfa/v1/balance-withdrawal` | host: `DFAHostSpec`<br>body: `Request` | `DFATransferConfirmationDTO` |

#### `GetAlertsDataSourceImpl`

*Source:* `ru/wildberries/fintech/dfa/impl/alerts/data/GetAlertsDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/dfa/v1/get-main-page-alerts` | host: `DFAHostSpec` | `DFAAlertsDto` |

#### `GetAssetGroupDataSourceImpl`

*Source:* `ru/wildberries/fintech/dfa/impl/assets/data/GetAssetGroupDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/dfa/v1/get-asset-group` | host: `DFAHostSpec` | `DFAAssetDataDTO` |

#### `GetClaimPreviewDataSourceImpl`

*Source:* `ru/wildberries/fintech/dfa/impl/purchase/claimpreview/data/GetClaimPreviewDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/dfa/v1/get-claim-preview` | host: `DFAHostSpec` | `DFAClaimPreviewDto` |

#### `GetDFABalanceDataSourceImpl`

*Source:* `ru/wildberries/fintech/dfa/impl/common/data/GetDFABalanceDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/dfa/v1/get-balance` | host: `DFAHostSpec` | `DFABalanceDto` |

#### `GetDFACalculatorIncomeDataSource`

*Source:* `ru/wildberries/fintech/dfa/impl/purchase/calculator/data/GetDFACalculatorIncomeDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/dfa/v1/get-expected-income` | host: `DFAHostSpec` | `DFACalculatorIncomeDto` |

#### `GetDFAOffersDataSourceImpl`

*Source:* `ru/wildberries/fintech/dfa/impl/common/data/GetDFAOffersDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/dfa/v1/get-offers` | host: `DFAHostSpec` | `DFAOffersDto` |

#### `GetDFAOnboardingDocumentsDataSourceImpl`

*Source:* `ru/wildberries/fintech/dfa/impl/onboarding/documents/data/GetDFAOnboardingDocumentsDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/dfa/v2/get-onboarding-documents` | host: `DFAHostSpec` | `GetDFAOnboardingDocumentsDto` |

#### `GetDFAOnboardingStateRemoteDataSourceImpl`

*Source:* `ru/wildberries/fintech/dfa/impl/common/data/GetDFAOnboardingStateRemoteDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/dfa/v1/get-onboarding-state` | host: `DFAHostSpec` | `OnboardingStateDTO` |

#### `GetDFAPortfolioDataSourceImpl`

*Source:* `ru/wildberries/fintech/dfa/impl/dashboard/data/GetDFAPortfolioDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/dfa/v1/get-portfolio` | host: `DFAHostSpec` | `DFAPortfolioDto` |

#### `GetDFAPromoDataSourceImpl`

*Source:* `ru/wildberries/fintech/dfa/impl/common/data/GetDFAPromoDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/dfa/v1/get-promo` | host: `DFAHostSpec` | `DFAPromoDto` |

#### `GetDocumentsDataSourceImpl`

*Source:* `ru/wildberries/fintech/dfa/impl/settings/documents/data/GetDocumentsDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/dfa/v1/settings/get-documents` | host: `DFAHostSpec` | `GetDocumentsResponseDto` |

#### `GetGetExpectedIncomeDataSourceImpl`

*Source:* `ru/wildberries/fintech/dfa/impl/list/data/GetGetExpectedIncomeDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/dfa/v1/get-expected-income` | host: `DFAHostSpec` | `ExpectedIncomeDTO` |

#### `GetHistoryDataSourceImpl`

*Source:* `ru/wildberries/fintech/dfa/impl/operationhistory/list/data/GetHistoryDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/dfa/v1/get-history` | host: `DFAHostSpec` | `OperationHistoryDto` |

#### `GetHistoryOperationDataSourceImpl`

*Source:* `ru/wildberries/fintech/dfa/impl/operationhistory/details/data/GetHistoryOperationDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/dfa/v1/get-history-operation` | host: `DFAHostSpec` | `OperationDetailsDto` |

#### `GetShowcaseDataSourceImpl`

*Source:* `ru/wildberries/fintech/dfa/impl/showcase/data/GetShowcaseDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/dfa/v1/get-showcase` | host: `DFAHostSpec` | `ShowcaseDto` |

#### `GetShowcaseV2DataSourceImpl`

*Source:* `ru/wildberries/fintech/dfa/impl/showcase/data/GetShowcaseV2DataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/dfa/v2/get-showcase` | host: `DFAHostSpec` | `ShowcaseV2Dto` |

#### `GetStatementsDataSourceImpl`

*Source:* `ru/wildberries/fintech/dfa/impl/settings/statement/data/GetStatementsDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/dfa/v1/settings/get-statements` | host: `DFAHostSpec` | `GetStatementsResponseDto` |

#### `OrderAccountStatementDataSourceImpl`

*Source:* `ru/wildberries/fintech/dfa/impl/settings/statement/data/OrderAccountStatementDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/dfa/v1/settings/order-account-statement` | host: `DFAHostSpec`<br>body: `OrderAccountStatementRequestDto` | `Unit` |

#### `ReadAlertsDataSourceImpl`

*Source:* `ru/wildberries/fintech/dfa/impl/dashboard/data/ReadAlertsDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/dfa/v1/read-alerts` | host: `DFAHostSpec`<br>body: `Request` | `Unit` |

#### `RequestOtpForSignDFAAgreementsDataSourceImpl`

*Source:* `ru/wildberries/fintech/dfa/impl/onboarding/signagreements/data/RequestOtpForSignDFAAgreementsDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/dfa/v1/request-otp-for-sign-onboarding-documents` | host: `DFAHostSpec` | `RequestOtpForSignDFAAgreementsDto` |

#### `SetEmailDataSourceImpl`

*Source:* `ru/wildberries/fintech/dfa/impl/onboarding/emailinput/data/SetEmailDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/dfa/v1/set-email` | host: `DFAHostSpec`<br>body: `SetEmailRequestDTO` | `SetEmailDTO` |

#### `SignDFAOnboardingAgreementsDataSourceImpl`

*Source:* `ru/wildberries/fintech/dfa/impl/onboarding/signagreements/data/SignDFAOnboardingAgreementsDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/dfa/v1/sign-onboarding-agreements` | host: `DFAHostSpec`<br>body: `SignDFAOnboardingAgreementsRequest` | `Unit` |

### 5.17 `fintech.internationaltransfers` (17 endpoints)

#### `MultitransferEnterCardDataSource`

*Source:* `ru/wildberries/fintech/internationaltransfers/multitransfer/impl/entercard/data/MultitransferEnterCardDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/v1/public-key` | - | `MultitransferPublicKeyDto` |
| POST | `/api/v1/card/resolve` | body: `MultitransferCardResolveRequestDto` | `MultitransferCardResolveResponseDto` |
| POST | `api/trpm-acceptance-international/v2/cards/validate` | body: `MultitransferCardValidateRequestDto` | `MultitransferCardValidateResponseDto` |

#### `InternationalTransfersDigitalProductsDataSource`

*Source:* `ru/wildberries/fintech/internationaltransfers/impl/nativepaydigitalservice/digitalservices/data/InternationalTransfersDigitalProductsDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `api/trpm-acceptance-digital/v2/info/games` | host: `BankGatewayHostOriginalSpec` | `InternationalTransfersDigitalGamesResponseDto` |
| GET | `api/trpm-acceptance-digital/v2/info/services` | host: `BankGatewayHostOriginalSpec` | `InternationalTransfersDigitalServicesResponseDto` |

#### `InternationalTransfersNativePayDigitalServiceDataSource`

*Source:* `ru/wildberries/fintech/internationaltransfers/impl/nativepaydigitalservice/nativepay/data/InternationalTransfersNativePayDigitalServiceDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `api/trpm-acceptance-digital/v2/info/scenarios/{}/form` | host: `BankGatewayHostOriginalSpec` | `InternationalTransfersNativePayDigitalServiceResponseDto` |
| POST | `api/trpm-acceptance-digital/v2/services/{}/check` | host: `BankGatewayHostOriginalSpec`<br>body: `InternationalTransfersNativePayDigitalServiceCheckRequestDto` | `InternationalTransfersNativePayDigitalServiceCheckResponseDto` |

#### `MultitransferCreateTransferDataSource`

*Source:* `ru/wildberries/fintech/internationaltransfers/multitransfer/impl/createtransfer/data/MultitransferCreateTransferDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `api/trpm-acceptance-international/v1/transfer/execute` | host: `BankGatewayHostOriginalSpec`<br>body: `MultitransferExecuteRequestDto` | `MultitransferExecuteResponse` |
| POST | `api/trpm-acceptance-international/v2/transfer` | host: `BankGatewayHostOriginalSpec`<br>body: `MultitransferTransferRequestDto` | `MultitransferTransferResponse` |

#### `CustomerMeDataSource`

*Source:* `ru/wildberries/fintech/internationaltransfers/impl/common/data/CustomerMeDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | *(dynamic URL)* | host: `BankGatewayHostOriginalSpec` | `CustomerMeDetailResponseDto`<br>`CustomerMeDetailResponseV2Dto` |

#### `InternationalTransfersNativePayDigitalServiceConfirmationDataSource`

*Source:* `ru/wildberries/fintech/internationaltransfers/impl/nativepaydigitalservice/confirmation/data/InternationalTransfersNativePayDigitalServiceConfirmationDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `api/trpm-acceptance-digital/v2/services/{}/pay` | host: `BankGatewayHostOriginalSpec`<br>body: `InternationalTransfersNativePayDigitalServiceConfirmationPayRequestDto` | `InternationalTransfersNativePayDigitalServiceConfirmationPayResponseDto` |

#### `MultitransferBankDataSource`

*Source:* `ru/wildberries/fintech/internationaltransfers/multitransfer/impl/enterphone/data/MultitransferBankDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `api/trpm-acceptance-international/v1/info/banks` | host: `BankGatewayHostOriginalSpec` | `MultitransferBankListDto` |

#### `MultitransferCountriesDataSource`

*Source:* `ru/wildberries/fintech/internationaltransfers/multitransfer/impl/countries/data/MultitransferCountriesDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `api/trpm-acceptance-international/v2/info/countries` | host: `BankGatewayHostOriginalSpec` | `List` |

#### `MultitransferDirectionInfoDataSource`

*Source:* `ru/wildberries/fintech/internationaltransfers/multitransfer/impl/common/data/MultitransferDirectionInfoDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `api/trpm-acceptance-international/v1/info/forms` | host: `BankGatewayHostOriginalSpec` | `MultitransferDirectionInfoDto` |

#### `MultitransferDirectionsDataSource`

*Source:* `ru/wildberries/fintech/internationaltransfers/multitransfer/impl/paymentmethods/data/MultitransferDirectionsDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `api/trpm-acceptance-international/v2/info/directions` | host: `BankGatewayHostOriginalSpec` | `List` |

#### `MultitransferEnterAmountDataSource`

*Source:* `ru/wildberries/fintech/internationaltransfers/multitransfer/impl/enteramount/data/MultitransferEnterAmountDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `api/trpm-acceptance-international/v3/transfer/commission` | host: `BankGatewayHostOriginalSpec`<br>body: `MultitransferEnterAmountCommissionRequestDto` | `MultitransferEnterAmountCommissionResponseDto` |

#### `MultitransferRecentsDataSource`

*Source:* `ru/wildberries/fintech/internationaltransfers/multitransfer/impl/recents/data/MultitransferRecentsDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `api/trpm-acceptance-international/v1/transfers/recents` | host: `BankGatewayHostOriginalSpec` | `MultitransferRecentsResponseDto` |

### 5.18 `fintech.invest` (2 endpoints)

#### `InvestStatusDataSourceImpl`

*Source:* `ru/wildberries/fintech/invest/common/impl/data/InvestStatusDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/v2/status` | host: `MobileProductsHostSpec` | `InvestStatusResponse` |

#### `MobileProductsDataSourceImpl`

*Source:* `ru/wildberries/fintech/invest/common/impl/data/MobileProductsDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/mobile/products` | host: `MobileProductsHostSpec` | `MobileProductsResponse` |

### 5.19 `fintech.loan` (10 endpoints)

#### `LoanHolidaysDataSourceImpl`

*Source:* `ru/wildberries/fintech/loan/management/common/data/LoanHolidaysDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `{}` | host: `BankGatewayHostOriginalSpec` | `LoanPaymentHolidayDto` |
| POST | `{}` | host: `BankGatewayHostOriginalSpec`<br>body: `LoanHolidaysCreateRequestDto` | `LoanHolidaysResponseDto` |

#### `LoanManagementDataSourceImpl`

*Source:* `ru/wildberries/fintech/loan/management/common/data/LoanManagementDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | *(dynamic URL)* | host: `BankGatewayHostOriginalSpec` | `LoanSecurityDocumentsResponseDto`<br>`LoanPaymentScheduleResponseRawDto`<br>`LoanPaymentScheduleResponseRawV2Dto`<br>`LoanPaymentScheduleResponseV3Dto`<br>`RepaymentFullSumResponseDto` |
| POST | *(dynamic URL)* | host: `BankGatewayHostOriginalSpec`<br>body: `EarlyRepaymentRequestDto`<br>body: `NewCalcRequestDto` | `Unit`<br>`NewCalcResponseDto` |

#### `LoanReportDataSourceImpl`

*Source:* `ru/wildberries/fintech/loan/management/common/data/LoanReportDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `api/account-reports/v1/reports/sync` | host: `BankGatewayHostOriginalSpec`<br>body: `LoanPaymentScheduleReportRequest` | `LoanPaymentScheduleReportResponse` |
| GET | `{}` | host: `BankGatewayHostOriginalSpec` | `LoanPaymentScheduleReportResponse` |

#### `LoanAccruedInterestSumDataSourceImpl`

*Source:* `ru/wildberries/fintech/loan/management/common/data/LoanAccruedInterestSumDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `{}` | host: `BankGatewayHostOriginalSpec` | `LoanAccruedInterestSumDto` |

#### `LoanComfortCancellationDataSourceImpl`

*Source:* `ru/wildberries/fintech/loan/management/comfortdeclineguide/data/LoanComfortCancellationDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | *(dynamic URL)* | host: `BankGatewayHostOriginalSpec`<br>body: `LoanComfortCancellationRequestDto` | `Unit` |

#### `LoanNameDataSource`

*Source:* `ru/wildberries/fintech/loan/management/rename/data/LoanNameDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| PUT | `/api/bank-fl-products/loan-core/public/v1/loans/{}/custom-name` | host: `BankGatewayHostOriginalSpec`<br>body: `LoanNameRequest` | `LoanNameResponse` |

#### `LoanOnboardingCalculatorDataSourceImpl`

*Source:* `ru/wildberries/fintech/loan/onboarding/calculator/data/LoanOnboardingCalculatorDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `{}` | host: `BankGatewayHostOriginalSpec`<br>body: `LoanOnboardingPostAnnuityPaymentRequestDto`<br>body: `LoanOnboardingPostAnnuityPaymentV2RequestDto` | `LoanOnboardingPostAnnuityPaymentResponseDto`<br>`LoanOnboardingPostAnnuityPaymentV2ResponseDto` |

### 5.20 `fintech.loyalty` (6 endpoints)

#### `SelectCategoriesV2DataSource`

*Source:* `ru/wildberries/fintech/loyalty/cashbackcategories/selectcategoriesredesign/data/SelectCategoriesV2DataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/loyalty-gateway-wb-loyalty/api/v2/loyalty/selection-windows` | host: `BankGatewayHostOriginalSpec` | `SelectionWindowsDtoV2` |
| POST | `/api/loyalty-gateway-wb-loyalty/api/v2/loyalty/categories` | host: `BankGatewayHostOriginalSpec`<br>body: `SelectCategoriesDtoV2` | - |

#### `CardCashbackPromoDataSource`

*Source:* `ru/wildberries/fintech/loyalty/cashbackpromo/data/CardCashbackPromoDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/loyalty-gateway-wb-loyalty/api/v1/loyalty/promotion-info` | host: `BankGatewayHostOriginalSpec` | `PromotionInfoResponseDto` |

#### `CashbackWidgetDataSource`

*Source:* `ru/wildberries/fintech/loyalty/cashbackwidget/impl/common/data/CashbackWidgetDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/loyalty-gateway-wb-loyalty/api/v1/loyalty/client-info` | host: `BankGatewayHostOriginalSpec` | `CashbackWidgetResponseDto` |

#### `CashbackWidgetV2DataSource`

*Source:* `ru/wildberries/fintech/loyalty/cashbackwidget/impl/cashbackloyaltywidgetredesign/data/CashbackWidgetV2DataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/loyalty-gateway-wb-loyalty/api/v2/loyalty/client-info` | host: `BankGatewayHostOriginalSpec` | `CashbackWidgetResponseDtoV2` |

#### `SelectCategoriesDataSource`

*Source:* `ru/wildberries/fintech/loyalty/cashbackcategories/selectcategories/data/SelectCategoriesDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/loyalty-gateway-wb-loyalty/api/v1/loyalty/selection-windows` | host: `BankGatewayHostOriginalSpec` | `SelectionWindowsDto` |

### 5.21 `fintech.mkk` (8 endpoints)

#### `MkkOnboardingAddressRemoteDataSource`

*Source:* `ru/wildberries/fintech/mkk/data/onboarding/address/MkkOnboardingAddressRemoteDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `mkk/api/v1/onboarding/address/suggest` | host: `MkkSpec` | `GetMkkAddressSuggestionsResponseDto` |
| POST | `mkk/api/v1/onboarding/address/proceed` | host: `MkkSpec`<br>body: `AddressProceedRequest` | `MkkOnboardingStatusDto` |

#### `PdlMkkRepaymentDatasource`

*Source:* `ru/wildberries/fintech/mkk/data/repayment/datasource/remote/PdlMkkRepaymentDatasource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | *(dynamic URL)* | host: `MkkSpec`<br>body: `PdlMkkRepaymentRequest` | `PdlMkkRepaymentResponseDto` |
| GET | *(dynamic URL)* | host: `MkkSpec` | `PdlMkkPaymentStatusDto` |

#### `MkkCheckoutDocumentRemoteDataSource`

*Source:* `ru/wildberries/fintech/mkk/data/documents/datasource/remote/MkkCheckoutDocumentRemoteDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/mkk/api/v1/checkout_document` | host: `MkkSpec` | `MkkCheckoutDocumentResponseDto` |

#### `MkkUserDocumentsRemoteDataSource`

*Source:* `ru/wildberries/fintech/mkk/data/documents/datasource/remote/MkkUserDocumentsRemoteDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/{}/api/v1/documents/user` | - | `DocumentsResponse` |

#### `OnboardingEsiaRemoteDataSource`

*Source:* `ru/wildberries/fintech/mkk/data/onboarding/incomeverification/OnboardingEsiaRemoteDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `mkk/api/v1/onboarding/esia/proceed` | host: `MkkSpec`<br>body: `EsiaProceedRequestBody` | `MkkOnboardingStatusDto` |

#### `PdlMkkPaylineDataSourceImpl`

*Source:* `ru/wildberries/fintech/mkk/data/payline/PdlMkkPaylineDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/installments/api/v2/user/installments/payline` | host: `InstallmentsSpec` | `PdlMkkPaylineDto` |

### 5.22 `fintech.moneybox` (21 endpoints)

#### `AddWithdrawMethodDataSourceImpl`

*Source:* `ru/wildberries/fintech/moneybox/impl/withdrawrequisites/signmethod/data/AddWithdrawMethodDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/investors/client/v2/add-withdraw-method` | host: `PiggyBankHostSpec`<br>body: `AddWithdrawMethodRequestDto` | `Unit` |

#### `AgreementsDataSourceImpl`

*Source:* `ru/wildberries/fintech/moneybox/impl/onboarding/agreements/firststep/data/AgreementsDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/onboarding/client/v1/get-onboarding-agreements` | host: `PiggyBankHostSpec` | `GetAgreementsResponseDto` |

#### `DocumentsDataSourceImpl`

*Source:* `ru/wildberries/fintech/moneybox/impl/dashboard/documents/data/DocumentsDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/investors/client/v1/get-documents` | host: `PiggyBankHostSpec` | `GetDocumentsResponseDto` |

#### `FaqDataSourceImpl`

*Source:* `ru/wildberries/fintech/moneybox/impl/dashboard/questionsandanswers/data/FaqDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/app-gateway/client/v1/get-faq` | host: `PiggyBankHostSpec` | `GetFaqResponseDto` |

#### `GetDefaultAnnualPercentDataSourceImpl`

*Source:* `ru/wildberries/fintech/moneybox/impl/common/data/GetDefaultAnnualPercentDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/app-gateway/client/v1/get-default-annual-percent` | host: `PiggyBankHostSpec` | `GetDefaultAnnualPercentResponseDto` |

#### `GetInvestLimitsDataSourceImpl`

*Source:* `ru/wildberries/fintech/moneybox/impl/dashboard/data/GetInvestLimitsDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/app-gateway/client/v1/get-investor-income-limits` | host: `PiggyBankHostSpec` | `InvestLimitsDto` |

#### `GetOnboardingStateDataSourceImpl`

*Source:* `ru/wildberries/fintech/moneybox/impl/common/data/GetOnboardingStateDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/onboarding/client/v1/get-onboarding-state` | host: `PiggyBankHostSpec` | `GetOnboardingStateDto` |

#### `GetPromoInfoDataSourceImpl`

*Source:* `ru/wildberries/fintech/moneybox/impl/common/data/GetPromoInfoDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/app-gateway/client/v1/get-start-info` | host: `PiggyBankHostSpec` | `PromoInfoDto` |

#### `MoneyboxAddressSuggestionsDataSourceImpl`

*Source:* `ru/wildberries/fintech/moneybox/impl/onboarding/address/data/MoneyboxAddressSuggestionsDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/onboarding/client/v1/get-address-suggestions` | host: `PiggyBankHostSpec` | `MoneyboxAddressSuggestionsResponseDto` |

#### `MoneyboxBicDataSourceImpl`

*Source:* `ru/wildberries/fintech/moneybox/impl/requisites/data/MoneyboxBicDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/investors/client/v1/banks` | host: `PiggyBankHostSpec` | `List` |

#### `MoneyboxOutcomeLimitsDataSourceImpl`

*Source:* `ru/wildberries/fintech/moneybox/impl/common/data/MoneyboxOutcomeLimitsDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/app-gateway/client/v1/get-investor-outcome-limits` | host: `PiggyBankHostSpec` | `MoneyboxOutcomeLimitsDto` |

#### `MoneyboxProfitInfoDataSourceImpl`

*Source:* `ru/wildberries/fintech/moneybox/impl/common/data/MoneyboxProfitInfoDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/basic-strategy-processor/client/v1/get-profit-info` | host: `PiggyBankHostSpec` | `MoneyboxProfitInfoDto` |

#### `MoneyboxSetSuggestedAddressDataSourceImpl`

*Source:* `ru/wildberries/fintech/moneybox/impl/onboarding/address/data/MoneyboxSetSuggestedAddressDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/onboarding/client/v1/set-suggested-address` | host: `PiggyBankHostSpec`<br>body: `MoneyboxSetSuggestedAddressRequestDto` | `Unit` |

#### `MoneyboxValidateWithdrawMethodsDataSourceImpl`

*Source:* `ru/wildberries/fintech/moneybox/impl/common/data/MoneyboxValidateWithdrawMethodsDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/investors/client/v1/validate-withdraw-methods` | host: `PiggyBankHostSpec`<br>body: `ValidateWithdrawMethodsDto` | `Unit` |

#### `MoneyboxWithdrawMethodsDataSourceImpl`

*Source:* `ru/wildberries/fintech/moneybox/impl/common/data/MoneyboxWithdrawMethodsDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/investors/client/v1/get-investor-withdraw-methods` | host: `PiggyBankHostSpec` | `MoneyboxWithdrawMethodsDto` |

#### `ReplenishmentDataSourceImpl`

*Source:* `ru/wildberries/fintech/moneybox/impl/replenishment/data/ReplenishmentDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/wb-balance/api/v1/investor/income-wallet` | host: `WbBalanceSpec`<br>body: `PostMoneyRequestDataDto` | `Unit` |

#### `ReplenishmentStatusDataSourceImpl`

*Source:* `ru/wildberries/fintech/moneybox/impl/replenishment/data/ReplenishmentStatusDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `{}` | host: `WbBalanceSpec` | `ReplenishmentStatusDto` |

#### `RequestOtpForSignOnboardingAgreementsDataSourceImpl`

*Source:* `ru/wildberries/fintech/moneybox/impl/onboarding/signagreements/data/RequestOtpForSignOnboardingAgreementsDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/crit-action/client/v1/request-otp-for-sign-onboarding-agreements` | host: `PiggyBankHostSpec` | `RequestOtpForSignOnboardingAgreementsResponseDto` |

#### `SignOnboardingAgreementsDataSourceImpl`

*Source:* `ru/wildberries/fintech/moneybox/impl/onboarding/signagreements/data/SignOnboardingAgreementsDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/onboarding/client/v1/sign-onboarding-agreements` | host: `PiggyBankHostSpec`<br>body: `SignOnboardingAgreementsRequestDto` | `Unit` |

#### `StartOnboardingDataSourceImpl`

*Source:* `ru/wildberries/fintech/moneybox/impl/common/data/StartOnboardingDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/onboarding/client/v1/start-onboarding` | host: `PiggyBankHostSpec` | `Unit` |

#### `WithdrawDataSourceImpl`

*Source:* `ru/wildberries/fintech/moneybox/impl/common/data/WithdrawDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/app-gateway/client/v2/outcome-by-requisite` | host: `PiggyBankHostSpec`<br>body: `WithdrawRequestDto` | `MoneyboxConfirmationOtpResponse` |

### 5.23 `fintech.offer` (5 endpoints)

#### `AlertsDataSource`

*Source:* `ru/wildberries/fintech/offer/alerts/data/AlertsDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `api/shared-user-alerts-management-bank-platform/v1/alerts` | host: `BankGatewayHostOriginalSpec`<br>body: `AlertsRequestDto` | `List` |
| POST | `/api/shared-user-alerts-management-bank-platform/v1/alerts/state` | host: `BankGatewayHostOriginalSpec`<br>body: `AlertStateRequestDto` | `Unit` |

#### `OffersPromoDataSource`

*Source:* `ru/wildberries/fintech/offer/core/data/OffersPromoDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/offers-api/v1/product/offers` | host: `BankGatewayHostOriginalSpec`<br>body: `OffersPromoRequestDto` | `OffersPromoResponseDto` |
| POST | `/api/offers-api/v1/offer/state` | host: `BankGatewayHostOriginalSpec`<br>body: `OffersPromoStateRequestDto` | `Unit` |

#### `ProductsShowcaseDataSource`

*Source:* `ru/wildberries/fintech/offer/productshowcase/data/ProductsShowcaseDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/offers-api/v1/product/showcase` | host: `BankGatewayHostOriginalSpec`<br>body: `ProductsShowcaseRequestDto` | `ProductsShowcaseResponseDto` |

### 5.24 `fintech.onboarding` (16 endpoints)

#### `OnboardingApplicationDataSourceImpl`

*Source:* `ru/wildberries/fintech/onboarding/common/application/data/OnboardingApplicationDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/loan-requests/v1/application/cancel` | host: `BankGatewayHostOriginalSpec`<br>body: `OnboardingApplicationPostApplicationCancelRequestDto` | - |
| POST | `/api/loan-requests/v1/application` | host: `BankGatewayHostOriginalSpec`<br>body: `OnboardingApplicationPostCreateApplicationWithMetaDataRequestDto` | `LoanOnboardingApplicationErrorResponseDto` |
| POST | `/api/loan-requests/v2/application/last` | host: `BankGatewayHostOriginalSpec`<br>body: `OnboardingApplicationPostApplicationLastRequestDto` | - |
| POST | `/api/loan-requests/v1/application/status` | host: `BankGatewayHostOriginalSpec`<br>body: `OnboardingApplicationPostApplicationStatusRequestDto` | - |
| POST | `/api/loan-requests/v1/application/update` | host: `BankGatewayHostOriginalSpec`<br>body: `OnboardingApplicationPostUpdateApplicationWithMetaDataRequestDto` | - |
| POST | `/api/loan-requests/v1/esia/auth` | host: `BankGatewayHostOriginalSpec`<br>body: `OnboardingPostGosuslugiAuthRequest` | `OnboardingPostGosuslugiAuthResponse` |
| POST | `/api/loan-requests/v1/esia/callback` | host: `BankGatewayHostOriginalSpec`<br>body: `OnboardingPostGosuslugiCallbackRequest` | `Unit` |
| POST | `/api/loan-requests/v1/digital-profile/esia/v2/auth` | host: `BankGatewayHostOriginalSpec`<br>body: `OnboardingPostGosuslugiRedirectUrlRequest` | `OnboardingPostGosuslugiAuthResponse` |

#### `OnboardingSignDocumentsDataSourceImpl`

*Source:* `ru/wildberries/fintech/onboarding/common/signdocuments/data/OnboardingSignDocumentsDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `{}` | host: `BankGatewayHostOriginalSpec` | `OnboardingGetSignProcessStatusResponseDto`<br>`OnboardingGetStartSignProcessResponseDto` |
| POST | `{}` | host: `BankGatewayHostOriginalSpec`<br>body: `OnboardingPostVerifyOtpRequestDto` | `Unit` |
| POST | `/api/signature-service/v1/sign/process/verify` | host: `BankGatewayHostOriginalSpec`<br>body: `OnboardingPostVerifySignedDocumentsRequestDto` | `Unit` |

#### `OnboardingGosuslugiDataSourceImpl`

*Source:* `ru/wildberries/fintech/onboarding/common/gosuslugi/data/OnboardingGosuslugiDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/callbacks/esia` | host: `BankGatewayHostOriginalSpec` | `Unit` |
| POST | `/api/digital-profile/esia/v2/auth` | host: `BankGatewayHostOriginalSpec`<br>body: `OnboardingPostGosuslugiRedirectUrlRequest` | `OnboardingPostGosuslugiAuthResponse` |

#### `OnboardingAddressManualDataSourceImpl`

*Source:* `ru/wildberries/fintech/onboarding/common/address/manual/data/OnboardingAddressManualDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `api/loan-requests/v1/application/address/check` | host: `BankGatewayHostOriginalSpec`<br>body: `OnboardingAddressManualRequestDto` | `OnboardingAddressManualResponseDto` |

#### `OnboardingAddressSearchDataSourceImpl`

*Source:* `ru/wildberries/fintech/onboarding/common/address/search/data/OnboardingAddressSearchDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/dadata/suggestions/api/4_1/rs/suggest/address` | host: `BankGatewayHostOriginalSpec`<br>body: `OnboardingPostAddressSuggestRequestDto` | `OnboardingPostAddressSuggestResponseDto` |

#### `OnboardingSearchOrganizationDataSourceImpl`

*Source:* `ru/wildberries/fintech/onboarding/common/organization/searchorganization/data/OnboardingSearchOrganizationDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/dadata/suggestions/api/4_1/rs/suggest/party` | host: `BankGatewayHostOriginalSpec`<br>body: `OnboardingPostSearchOrganizationRequestDto` | `OnboardingPostSearchOrganizationResponseDto` |

### 5.25 `fintech.operationhistory` (10 endpoints)

#### `OperationDetailsDataSource`

*Source:* `ru/wildberries/fintech/operationhistory/common/data/OperationDetailsDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/history-details/v1/operations/details/deeplink` | host: `BankGatewayHostOriginalSpec` | `OperationDetailsDto` |

#### `OperationDetailsReceiptDataSource`

*Source:* `ru/wildberries/fintech/operationhistory/operationdetails/data/OperationDetailsReceiptDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/account-reports/v1/reports/by-operation` | host: `BankGatewayHostOriginalSpec`<br>body: `TransactionReceiptRequestDto` | `TransactionReceiptDto` |

#### `OperationHistoryBalanceAggregatesRemoteDataSource`

*Source:* `ru/wildberries/fintech/operationhistory/operationshistory/v3/data/OperationHistoryBalanceAggregatesRemoteDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/history-details/v3/aggregates` | host: `BankGatewayHostOriginalSpec`<br>body: `OperationHistoryBalanceAggregatesRequestDto` | `OperationHistoryBalanceAggregatesDto` |

#### `OperationHistoryDepositDetailsDataSource`

*Source:* `ru/wildberries/fintech/operationhistory/common/data/OperationHistoryDepositDetailsDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `{}` | host: `BankGatewayHostOriginalSpec` | `OperationDetailsDto` |

#### `OperationHistoryFiltersRemoteDataSource`

*Source:* `ru/wildberries/fintech/operationhistory/operationshistory/v3/data/OperationHistoryFiltersRemoteDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/history-details/v3/filters` | host: `BankGatewayHostOriginalSpec` | `OperationHistoryFiltersDto` |

#### `OperationHistoryLoanDetailsDataSource`

*Source:* `ru/wildberries/fintech/operationhistory/common/data/OperationHistoryLoanDetailsDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `{}` | host: `BankGatewayHostOriginalSpec` | `OperationDetailsDto` |

#### `OperationHistoryMoneyBoxDetailsDataSource`

*Source:* `ru/wildberries/fintech/operationhistory/common/data/OperationHistoryMoneyBoxDetailsDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `apiapp-gatewayclientv1get-operation-info` | host: `PiggyBankHostSpec` | `MoneyboxOperationHistoryDetailsDto` |

#### `OperationHistoryOpsosDetailsDataSource`

*Source:* `ru/wildberries/fintech/operationhistory/common/data/OperationHistoryOpsosDetailsDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/v1/opsos/payment/{}/status` | host: `FintechMobilePaymentHost` | `GetOpsosPaymentStatusDto` |

#### `OperationHistorySavingsDetailsDataSource`

*Source:* `ru/wildberries/fintech/operationhistory/common/data/OperationHistorySavingsDetailsDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `{}` | host: `BankGatewayHostOriginalSpec` | `OperationDetailsDto` |

#### `OperationHistoryV2RemoteDataSourceImpl`

*Source:* `ru/wildberries/fintech/operationhistory/common/data/OperationHistoryV2RemoteDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | *(dynamic URL)* | host: `BankGatewayHostOriginalSpec` | `OperationsResponseDto` |

### 5.26 `fintech.operationshistory` (5 endpoints)

#### `FintechOperationHistoryRemoteDataSource`

*Source:* `ru/wildberries/fintech/operationshistory/impl/data/datasource/FintechOperationHistoryRemoteDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `api/history-details/v1/operations/{}/document` | - | `TransactionReceiptDto` |
| GET | `/wb-wallet/api/v1/wallet/tx/info` | - | `OperationHistoryDetailsDto` |
| GET | `/api/history-details/v1/operations/{}/document` | - | `TransactionReceiptDto` |

#### `FintechExtendedOperationDetailsDataSource`

*Source:* `ru/wildberries/fintech/operationshistory/impl/data/datasource/FintechExtendedOperationDetailsDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `{}` | host: `FintechTransfersExtendedHistoryDetailsHost` | `ExtendedTransactionOperationDetailsDto` |

#### `MoneyboxOperationHistoryDetailsDataSource`

*Source:* `ru/wildberries/fintech/operationshistory/impl/data/datasource/MoneyboxOperationHistoryDetailsDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `apiapp-gatewayclientv1get-operation-info` | host: `PiggyBankHostSpec` | `MoneyboxOperationHistoryDetailsDto` |

### 5.27 `fintech.paidnotifications` (5 endpoints)

#### `PaidNotificationsCounterRemoteDataSource`

*Source:* `ru/wildberries/fintech/paidnotifications/impl/data/datasource/PaidNotificationsCounterRemoteDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/notification-bell/v1/notification/count` | host: `BankGatewayHostOriginalSpec` | `NotificationCountDto` |
| POST | `/api/notification-bell/v1/notifications/read` | host: `BankGatewayHostOriginalSpec` | `Unit` |

#### `WalletServicesRemoteDataSource`

*Source:* `ru/wildberries/fintech/paidnotifications/impl/data/datasource/WalletServicesRemoteDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/wb-wallet/api/v1/wallet/client/services` | host: `WbWalletSpec` | `WalletServiceListDto` |
| POST | `{}` | host: `WbWalletSpec`<br>body: `WalletServiceStatusRequestDto` | `Unit` |

#### `NotificationsRemoteDataSource`

*Source:* `ru/wildberries/fintech/paidnotifications/impl/data/datasource/NotificationsRemoteDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/notification-bell/v1/notification` | host: `BankGatewayHostOriginalSpec` | `NotificationsDetailsDto` |

### 5.28 `fintech.pdl` (1 endpoint)

#### `PdlOnboardingAddressRemoteDataSource`

*Source:* `ru/wildberries/fintech/pdl/data/onboarding/address/PdlOnboardingAddressRemoteDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `installments/api/v1/address/suggest` | host: `InstallmentsSpec` | `GetPdlAddressSuggestionsResponseDto` |

### 5.29 `fintech.primarymarket` (27 endpoints)

#### `GetPrimaryMarketAssetDataSourceImpl`

*Source:* `ru/wildberries/fintech/primarymarket/impl/common/data/GetPrimaryMarketAssetDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/primary/v1/get-asset` | host: `PrimaryMarketHostSpec` | `PrimaryMarketAssetDto` |
| GET | `/api/primary/v1/get-asset-by-claim` | host: `PrimaryMarketHostSpec` | `PrimaryMarketAssetDto` |

#### `GetAssetGroupDataSourceImpl`

*Source:* `ru/wildberries/fintech/primarymarket/impl/assets/data/GetAssetGroupDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/primary/v1/get-asset-group` | host: `PrimaryMarketHostSpec` | `PrimaryMarketAssetDataDTO` |

#### `GetClaimPreviewDataSourceImpl`

*Source:* `ru/wildberries/fintech/primarymarket/impl/purchase/claimpreview/data/GetClaimPreviewDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/primary/v1/get-claim-preview` | host: `PrimaryMarketHostSpec` | `PrimaryMarketClaimPreviewDto` |

#### `GetDocumentsDataSourceImpl`

*Source:* `ru/wildberries/fintech/primarymarket/impl/settings/documents/data/GetDocumentsDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/primary/v1/settings/get-documents` | host: `PrimaryMarketHostSpec` | `GetDocumentsResponseDto` |

#### `GetGetExpectedIncomeDataSourceImpl`

*Source:* `ru/wildberries/fintech/primarymarket/impl/list/data/GetGetExpectedIncomeDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/primary/v1/get-expected-income` | host: `PrimaryMarketHostSpec` | `ExpectedIncomeDTO` |

#### `GetHistoryDataSourceImpl`

*Source:* `ru/wildberries/fintech/primarymarket/impl/operationhistory/list/data/GetHistoryDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/primary/v1/get-history` | host: `PrimaryMarketHostSpec` | `OperationHistoryDto` |

#### `GetHistoryOperationDataSourceImpl`

*Source:* `ru/wildberries/fintech/primarymarket/impl/operationhistory/details/data/GetHistoryOperationDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/primary/v1/get-history-operation` | host: `PrimaryMarketHostSpec` | `OperationDetailsDto` |

#### `GetPrimaryMarketBalanceDataSourceImpl`

*Source:* `ru/wildberries/fintech/primarymarket/impl/common/data/GetPrimaryMarketBalanceDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/primary/v1/get-balance` | host: `PrimaryMarketHostSpec` | `PrimaryMarketBalanceDto` |

#### `GetPrimaryMarketOffersDataSourceImpl`

*Source:* `ru/wildberries/fintech/primarymarket/impl/common/data/GetPrimaryMarketOffersDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/primary/v1/get-offers` | host: `PrimaryMarketHostSpec` | `PrimaryMarketOffersDto` |

#### `GetPrimaryMarketOnboardingDocumentsDataSourceImpl`

*Source:* `ru/wildberries/fintech/primarymarket/impl/onboarding/documents/data/GetPrimaryMarketOnboardingDocumentsDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/primary/v1/get-onboarding-documents` | host: `PrimaryMarketHostSpec` | `GetPrimaryMarketOnboardingDocumentsDto` |

#### `GetPrimaryMarketOnboardingStateRemoteDataSourceImpl`

*Source:* `ru/wildberries/fintech/primarymarket/impl/common/data/GetPrimaryMarketOnboardingStateRemoteDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/primary/v1/get-onboarding-state` | host: `PrimaryMarketHostSpec` | `OnboardingStateDTO` |

#### `GetPrimaryMarketPortfolioDataSourceImpl`

*Source:* `ru/wildberries/fintech/primarymarket/impl/dashboard/data/GetPrimaryMarketPortfolioDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/primary/v1/get-portfolio` | host: `PrimaryMarketHostSpec` | `PrimaryMarketPortfolioDto` |

#### `GetPrimaryMarketPromoDataSourceImpl`

*Source:* `ru/wildberries/fintech/primarymarket/impl/common/data/GetPrimaryMarketPromoDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/primary/v1/get-promo` | host: `PrimaryMarketHostSpec` | `PrimaryMarketPromoDto` |

#### `GetPrimaryMarketSettingsDataSourceImpl`

*Source:* `ru/wildberries/fintech/primarymarket/impl/settings/data/GetPrimaryMarketSettingsDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/primary/v1/get-settings` | host: `PrimaryMarketHostSpec` | `PrimaryMarketSettingsDto` |

#### `GetQuestionsDataSourceImpl`

*Source:* `ru/wildberries/fintech/primarymarket/impl/settings/faq/data/GetQuestionsDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/primary/v1/settings/get-questions` | host: `PrimaryMarketHostSpec` | `GetQuestionsResponseDto` |

#### `GetShowcaseDataSourceImpl`

*Source:* `ru/wildberries/fintech/primarymarket/impl/showcase/data/GetShowcaseDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/primary/v1/get-showcase` | host: `PrimaryMarketHostSpec` | `ShowcaseDto` |

#### `GetStatementsDataSourceImpl`

*Source:* `ru/wildberries/fintech/primarymarket/impl/settings/statement/data/GetStatementsDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/primary/v1/settings/get-statements` | host: `PrimaryMarketHostSpec` | `GetStatementsResponseDto` |

#### `OrderAccountStatementDataSourceImpl`

*Source:* `ru/wildberries/fintech/primarymarket/impl/settings/statement/data/OrderAccountStatementDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/primary/v1/settings/order-account-statement` | host: `PrimaryMarketHostSpec`<br>body: `OrderAccountStatementRequestDto` | `Unit` |

#### `PrimaryMarketPrepareBalanceReplenishmentDataSourceImpl`

*Source:* `ru/wildberries/fintech/primarymarket/impl/transfer/confirmation/data/PrimaryMarketPrepareBalanceReplenishmentDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/primary/v1/prepare-balance-replenishment` | host: `PrimaryMarketHostSpec`<br>body: `PrimaryMarketPrepareBalanceReplenishmentRequestDTO` | `PrimaryMarketPrepareBalanceReplenishmentDTO` |

#### `PrimaryMarketRefillConfirmationDataSourceImpl`

*Source:* `ru/wildberries/fintech/primarymarket/impl/transfer/refill/data/PrimaryMarketRefillConfirmationDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/primary/v1/balance-replenishment` | host: `PrimaryMarketHostSpec`<br>body: `Request` | `Unit` |

#### `PrimaryMarketTransferOperationStatusDataSourceImpl`

*Source:* `ru/wildberries/fintech/primarymarket/impl/transfer/confirmation/data/PrimaryMarketTransferOperationStatusDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/primary/v1/get-update-balance-status` | host: `PrimaryMarketHostSpec` | `PrimaryMarketTransferStatusDTO` |

#### `PrimaryMarketWithdrawConfirmationDataSourceImpl`

*Source:* `ru/wildberries/fintech/primarymarket/impl/transfer/withdraw/data/PrimaryMarketWithdrawConfirmationDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/primary/v1/balance-withdrawal` | host: `PrimaryMarketHostSpec`<br>body: `Request` | `PrimaryMarketTransferConfirmationDTO` |

#### `ReadAlertsDataSourceImpl`

*Source:* `ru/wildberries/fintech/primarymarket/impl/dashboard/data/ReadAlertsDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/primary/v1/read-alerts` | host: `PrimaryMarketHostSpec`<br>body: `Request` | `Unit` |

#### `RequestOtpForSignPrimaryMarketAgreementsDataSourceImpl`

*Source:* `ru/wildberries/fintech/primarymarket/impl/onboarding/signagreements/data/RequestOtpForSignPrimaryMarketAgreementsDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/primary/v1/request-otp-for-sign-onboarding-documents` | host: `PrimaryMarketHostSpec` | `RequestOtpForSignPrimaryMarketAgreementsDto` |

#### `SetEmailDataSourceImpl`

*Source:* `ru/wildberries/fintech/primarymarket/impl/onboarding/emailinput/data/SetEmailDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/primary/v1/set-email` | host: `PrimaryMarketHostSpec`<br>body: `SetEmailRequestDTO` | `SetEmailDTO` |

#### `SignPrimaryMarketOnboardingAgreementsDataSourceImpl`

*Source:* `ru/wildberries/fintech/primarymarket/impl/onboarding/signagreements/data/SignPrimaryMarketOnboardingAgreementsDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/primary/v1/sign-onboarding-agreements` | host: `PrimaryMarketHostSpec`<br>body: `SignPrimaryMarketOnboardingAgreementsRequest` | `Unit` |

### 5.30 `fintech.referralprogram` (3 endpoints)

#### `ReferralInviterDataSource`

*Source:* `ru/wildberries/fintech/referralprogram/inviter/data/ReferralInviterDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/referral-program-bank-platform/v1/reference` | host: `BankGatewayHostOriginalSpec`<br>body: `GetShareLinkRequestDto` | `GetShareLinkDto` |

#### `ReferralPromoContentDataSource`

*Source:* `ru/wildberries/fintech/referralprogram/common/data/ReferralPromoContentDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/referral-program-bank-platform/v1/promo/content` | host: `BankGatewayHostOriginalSpec`<br>body: `GetReferralPromoContentRequestDto` | `ReferralPromoContentDto` |

#### `ReferralReceiverDataSource`

*Source:* `ru/wildberries/fintech/referralprogram/receiver/data/ReferralReceiverDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/referral-program-bank-platform/v1/connection{}` | host: `BankGatewayHostOriginalSpec`<br>body: `PostReferralConnectionRequestDto` | `Unit` |

### 5.31 `fintech.replenish` (15 endpoints)

#### `Me2MeBanksApi`

*Source:* `ru/wildberries/fintech/replenish/me2me/impl/data/Me2MeBanksApi.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| DELETE | `/wb-wallet/api/v1/wallet/banks/default` | host: `WbWalletSpec`<br>body: `Me2MeOperationRequestDTO` | `SbpOperationResultDTO` |
| DELETE | `/wb-wallet/api/v1/wallet/banks/default/otp` | host: `WbWalletSpec`<br>body: `Me2MeOperationRequestDTO` | `SbpOperationResultDTO` |
| GET | `/wb-wallet/api/v1/wallet/banks/default` | host: `WbWalletSpec` | `Me2MeBankDTO` |
| GET | `/wb-wallet/api/v1/wallet/banks/default-for-settings` | host: `WbWalletSpec` | `Me2MeBankDTO` |
| GET | `/wb-wallet/api/v2/wallet/banks/default` | host: `WbWalletSpec` | `DefaultBankInfoDTO` |
| GET | `/wb-wallet/api/v1/wallet/banks/frequent` | host: `WbWalletSpec` | `Me2MeFrequentBanksDTO` |
| POST | `/wb-wallet/api/v1/wallet/banks/default` | host: `WbWalletSpec`<br>body: `Me2MeOperationRequestDTO` | - |
| PATCH | `/wb-wallet/api/v1/wallet/banks/default` | host: `WbWalletSpec`<br>body: `Me2MeOperationRequestDTO` | `SbpOperationResultDTO` |

#### `WalletClientCommandsRemoteDataSource`

*Source:* `ru/wildberries/fintech/replenish/auto/impl/data/sources/WalletClientCommandsRemoteDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| DELETE | `wb-wallet/api/v1/wallet/client/commands{}` | host: `WbWalletSpec`<br>body: `WalletClientCommandDeleteRequestDto` | `Unit` |
| PUT | `wb-wallet/api/v1/wallet/client/commands{}` | host: `WbWalletSpec`<br>body: `WalletClientCommandEditRequestDto` | `WalletClientCommandEditDto` |
| GET | `wb-wallet/api/v1/wallet/client/commands` | host: `WbWalletSpec` | `WalletClientCommandListDto` |
| POST | `wb-wallet/api/v1/wallet/client/commands` | host: `WbWalletSpec`<br>body: `WalletClientCommandCreateRequestDto` | `WalletClientCommandCreateDto` |

#### `MirCardReplenishRemoteDataSource`

*Source:* `ru/wildberries/fintech/replenish/card/impl/data/MirCardReplenishRemoteDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/wb-wallet/api/v1/incoming-transfers/mir/link{}{}` | host: `WbWalletSpec` | `MirCardReplenishLinkResponseDto` |
| GET | `/wb-wallet/api/v1/incoming-transfers/mir/status{}{}` | host: `WbWalletSpec` | `MirCardReplenishStatusResponseDto` |

#### `Me2MeReplenishApi`

*Source:* `ru/wildberries/fintech/replenish/me2me/impl/data/Me2MeReplenishApi.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/wb-wallet/api/v1/wallet/tx/incoming` | host: `WbWalletSpec`<br>body: `Me2MeReplenishRequestDto` | `Me2MeReplenishResponseDto` |

### 5.32 `fintech.savingsaccount` (19 endpoints)

#### `SavingsAccountApplicationDataSource`

*Source:* `ru/wildberries/fintech/savingsaccount/promo/data/SavingsAccountApplicationDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/bank-fl-products/savings-request/api/v1/applications` | host: `BankGatewayHostOriginalSpec` | `SavingsAccountApplicationResponse` |
| POST | `/api/bank-fl-products/savings-request/api/v2/applications` | host: `BankGatewayHostOriginalSpec`<br>body: `SavingsAccountApplicationV2Request` | `SavingsAccountApplicationResponse` |

#### `SavingsAccountRatesDataSource`

*Source:* `ru/wildberries/fintech/savingsaccount/common/data/SavingsAccountRatesDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/bank-fl-products/savings-request/api/v1/rates` | host: `BankGatewayHostOriginalSpec` | `SavingsAccountRatesResponse` |
| GET | `/api/bank-fl-products/savings-core/v1/rates` | host: `BankGatewayHostOriginalSpec` | `SavingsCoreRatesResponse` |

#### `AccountsBalanceDataSource`

*Source:* `ru/wildberries/fintech/savingsaccount/balances/data/AccountsBalanceDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/accounts-turnover/v1/accounts/balances` | host: `BankGatewayHostOriginalSpec`<br>body: `AccountsBalanceRequest` | `AccountsBalanceResponse` |

#### `SavingsAccountActiveDataSource`

*Source:* `ru/wildberries/fintech/savingsaccount/promo/data/SavingsAccountActiveDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/bank-fl-products/savings-request/api/v1/applications/active` | host: `BankGatewayHostOriginalSpec` | - |

#### `SavingsAccountApplicationDocumentsDataSource`

*Source:* `ru/wildberries/fintech/savingsaccount/promo/data/SavingsAccountApplicationDocumentsDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/bank-fl-products/savings-request/api/v1/applications/{}/documents` | host: `BankGatewayHostOriginalSpec` | `SavingsAccountApplicationDocumentsResponse` |

#### `SavingsAccountApplicationSignDataSource`

*Source:* `ru/wildberries/fintech/savingsaccount/promo/data/SavingsAccountApplicationSignDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/bank-fl-products/savings-request/api/v1/applications/{}/sign` | host: `BankGatewayHostOriginalSpec`<br>body: `SavingsAccountApplicationSignRequest` | - |

#### `SavingsAccountApplicationStatusDataSource`

*Source:* `ru/wildberries/fintech/savingsaccount/promo/data/SavingsAccountApplicationStatusDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/bank-fl-products/savings-request/api/v2/applications/{}/status` | host: `BankGatewayHostOriginalSpec` | `SavingsAccountApplicationStatusResponse` |

#### `SavingsAccountCloseRequestDataSource`

*Source:* `ru/wildberries/fintech/savingsaccount/close/data/SavingsAccountCloseRequestDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/bank-fl-products/savings-core/v1/accounts/{}/close-request` | host: `BankGatewayHostOriginalSpec`<br>body: `SavingsAccountCloseRequestRequest` | `SavingsAccountCloseRequestResponse` |

#### `SavingsAccountCloseRequestDocumentsDataSource`

*Source:* `ru/wildberries/fintech/savingsaccount/close/data/SavingsAccountCloseRequestDocumentsDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/bank-fl-products/savings-core/v1/accounts/{}/close-request/documents` | host: `BankGatewayHostOriginalSpec` | `SavingsAccountCloseRequestDocumentsResponse` |

#### `SavingsAccountCloseRequestSignDataSource`

*Source:* `ru/wildberries/fintech/savingsaccount/close/data/SavingsAccountCloseRequestSignDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/bank-fl-products/savings-core/v1/accounts/{}/close-request/sign` | host: `BankGatewayHostOriginalSpec`<br>body: `SavingsAccountCloseRequestSignRequest` | - |

#### `SavingsAccountCloseRequestStatusDataSource`

*Source:* `ru/wildberries/fintech/savingsaccount/close/data/SavingsAccountCloseRequestStatusDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/bank-fl-products/savings-core/v1/accounts/{}/close-request/status` | host: `BankGatewayHostOriginalSpec` | - |

#### `SavingsAccountDataSource`

*Source:* `ru/wildberries/fintech/savingsaccount/dashboard/data/SavingsAccountDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `{}` | host: `BankGatewayHostOriginalSpec` | `SavingsAccountResponse`<br>`SavingsAccountV2Response` |

#### `SavingsAccountFundDataSource`

*Source:* `ru/wildberries/fintech/savingsaccount/transfer/enteramount/data/SavingsAccountFundDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/bank-fl-products/savings-core/v1/fund` | host: `BankGatewayHostOriginalSpec`<br>body: `SavingsAccountFundRequest` | `Unit` |

#### `SavingsAccountNameDataSource`

*Source:* `ru/wildberries/fintech/savingsaccount/rename/data/SavingsAccountNameDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| PUT | `/api/bank-fl-products/savings-core/v1/accounts/{}/name` | host: `BankGatewayHostOriginalSpec`<br>body: `SavingsAccountNameRequest` | `SavingsAccountNameResponse` |

#### `SavingsAccountOperationStatusDataSource`

*Source:* `ru/wildberries/fintech/savingsaccount/transfer/result/data/SavingsAccountOperationStatusDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `{}` | host: `BankGatewayHostOriginalSpec` | `SavingsAccountOperationStatusResponse` |

#### `SavingsAccountPaymentStatusDataSource`

*Source:* `ru/wildberries/fintech/savingsaccount/transfer/result/data/SavingsAccountPaymentStatusDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `{}` | host: `BankGatewayHostOriginalSpec` | `SavingsAccountPaymentStatusResponse` |

#### `SavingsAccountWithdrawDataSource`

*Source:* `ru/wildberries/fintech/savingsaccount/transfer/enteramount/data/SavingsAccountWithdrawDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/bank-fl-products/savings-core/v1/withdraw` | host: `BankGatewayHostOriginalSpec`<br>body: `SavingsAccountWithdrawRequest` | `Unit` |

### 5.33 `fintech.sbp` (5 endpoints)

#### `Me2MePullSbpPaymentDataSourceImpl`

*Source:* `ru/wildberries/fintech/sbp/me2mepull/impl/common/data/Me2MePullSbpPaymentDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/wb-wallet/api/v1/wallet/banks` | host: `WbWalletSpec` | `WbWalletErrorDTO` |
| GET | `/wb-wallet/api/v1/me2me/permanent-permission` | host: `WbWalletSpec` | `WbWalletErrorDTO` |
| GET | `/wb-wallet/api/v1/outgoing-transfer/me2me/alive{}` | host: `WbWalletSpec` | `TransactionStatusDto` |
| POST | `/wb-wallet/api/v1/wallet/tx/outgoing{}` | host: `WbWalletSpec`<br>body: `TransferByPushRequestDto` | `Unit` |

#### `TransferByPushApi`

*Source:* `ru/wildberries/fintech/sbp/transferbypush/data/TransferByPushApi.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/wb-wallet/api/v1/wallet/tx/outgoing{}` | host: `WbWalletSpec`<br>body: `TransferByPushRequestDto` | `Unit` |

### 5.34 `fintech.transfer` (38 endpoints)

#### `UinPaymentDataSourceImpl`

*Source:* `ru/wildberries/fintech/transfer/uin/data/UinPaymentDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| DELETE | `{}` | host: `BankGatewayHostOriginalSpec` | `Unit` |
| GET | `api/product/v2/find-products` | host: `BankGatewayHostOriginalSpec` | `AvailableBoostProducts` |
| GET | `api/trpm-debts-gis-gmp/v1/debts` | host: `BankGatewayHostOriginalSpec` | `DebtsResponseDto` |
| GET | `{}` | host: `BankGatewayHostOriginalSpec` | `UinPaymentConfirmDto`<br>`SearchDebtsResponseDto` |
| POST | `api/trpm-acceptance-budget/v1/commissions` | host: `BankGatewayHostOriginalSpec`<br>body: `PostCommissionsRequestDto` | `CommissionResponseDto` |
| POST | `api/trpm-acceptance-budget/v1/payments/prepare` | host: `BankGatewayHostOriginalSpec`<br>body: `PostUinPaymentPrepareRequestDto` | `UinPaymentPrepareResponseDto` |

#### `OpsosDataSourceImpl`

*Source:* `ru/wildberries/fintech/transfer/common/data/OpsosDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/v1/opsos/operators` | host: `FintechMobilePaymentHost` | `GetOpsosOperatorsResponseDto` |
| GET | `{}` | host: `FintechMobilePaymentHost` | `GetOpsosOperatorForPhoneNumberDto`<br>`GetOpsosPaymentStatusDto` |
| GET | `/api/v1/opsos/recent_recipients` | host: `FintechMobilePaymentHost` | `GetOpsosRecentRecipientsResponseDto` |
| POST | `{}` | host: `FintechMobilePaymentHost`<br>body: `PostOpsosRequestDto` | `PostOpsosPaymentResponseDto` |
| POST | `/api/v1/opsos/register` | host: `FintechMobilePaymentHost`<br>body: `PostOpsosRegisterRequestDto` | `PostOpsosRegisterResponseDto` |

#### `InsideWbBankTransactionDataSourceImpl`

*Source:* `ru/wildberries/fintech/transfer/confirmation/data/wbbank/InsideWbBankTransactionDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `{}` | host: `WbWalletSpec` | `InsideWbBankTransactionStatusResponseDto` |
| POST | `/wb-wallet/api/v1/wallet/internal-transfers` | host: `WbWalletSpec`<br>body: `InsideWbBankTransactionRequestDto` | `Unit` |
| POST | `/wb-wallet/api/wallet/internal-transfers/by-phone` | host: `WbWalletSpec`<br>body: `InsideWbBankTransactionByPhoneRequestDto` | `Unit` |

#### `CommunalTransferDataSourceImpl`

*Source:* `ru/wildberries/fintech/transfer/communal/data/CommunalTransferDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/trpm-acceptance-requisites/v1/banks` | host: `BankGatewayHostOriginalSpec` | `BankSearchResponseDto` |
| POST | `api/trpm-acceptance-requisites/v1/commissions` | host: `BankGatewayHostOriginalSpec`<br>body: `PostCommissionsRequestDto` | `PostCommissionsResponseDto` |

#### `InsideWbBankTransactionOldDataSourceImpl`

*Source:* `ru/wildberries/fintech/transfer/confirmationold/data/wbbank/InsideWbBankTransactionOldDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `{}` | host: `WbWalletSpec` | `InsideWbBankTransactionStatusResponseOldDto` |
| POST | `/wb-wallet/api/v1/wallet/internal-transfers` | host: `WbWalletSpec`<br>body: `InsideWbBankTransactionRequestOldDto` | `Unit` |

#### `PatentDataSourceImpl`

*Source:* `ru/wildberries/fintech/transfer/patent/impl/patentdetails/data/PatentDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `api/trpm-acceptance-requisites/v1/commissions` | host: `BankGatewayHostOriginalSpec`<br>body: `PostCommissionRequestDto` | `GetCommissionResponseDto` |
| GET | `{}` | host: `BankGatewayHostOriginalSpec` | `GetPaymentStatusResponseDto` |

#### `PostPaymentPrepareDataSourceImpl`

*Source:* `ru/wildberries/fintech/transfer/communal/data/PostPaymentPrepareDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `api/trpm-acceptance-requisites/v1/payments/prepare` | host: `BankGatewayHostOriginalSpec`<br>body: `PostPaymentsPrepareRequestDto` | `PostPaymentsPrepareResponseDto` |
| GET | `{}` | host: `BankGatewayHostOriginalSpec` | `GetPaymentStatusResponseDto` |

#### `SbpTransactionDataSourceImpl`

*Source:* `ru/wildberries/fintech/transfer/confirmation/data/sbp/SbpTransactionDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `{}` | host: `FintechTransfersExtendedHistoryDetailsHost` | `TransactionOperationDetailsDto` |
| POST | `/wb-wallet/api/v1/wallet/confirm` | host: `WbWalletSpec` | `Unit` |

#### `SbpTransactionOldDataSourceImpl`

*Source:* `ru/wildberries/fintech/transfer/confirmationold/data/sbp/SbpTransactionOldDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `{}` | host: `FintechTransfersExtendedHistoryDetailsHost` | `TransactionOperationDetailsOldDto` |
| POST | `/wb-wallet/api/v1/wallet/confirm` | host: `WbWalletSpec` | `Unit` |

#### `BetweenAccountsSavingsDetailsDataSourceImpl`

*Source:* `ru/wildberries/fintech/transfer/betweenaccounts/data/BetweenAccountsSavingsDetailsDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `{}` | host: `BankGatewayHostOriginalSpec` | `DetailsResponse` |

#### `GetBanksDataSourceImpl`

*Source:* `ru/wildberries/fintech/transfer/legal/data/GetBanksDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/trpm-acceptance-requisites/v1/banks` | host: `BankGatewayHostOriginalSpec` | `BankSearchResponseDto` |

#### `GetPaymentsStatusDataSourceImpl`

*Source:* `ru/wildberries/fintech/transfer/communal/data/GetPaymentsStatusDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `{}` | host: `BankGatewayHostOriginalSpec` | `GetPaymentStatusResponseDto` |

#### `GetTransferTargetSelectionPopularContactsDataSourceImpl`

*Source:* `ru/wildberries/fintech/transfer/transfertarget/data/GetTransferTargetSelectionPopularContactsDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/wb-wallet/api/v1/wallet/client/receivers` | host: `WbWalletSpec` | `TransferTargetSelectionPopularContactListDto` |

#### `LegalTransferDataSourceImpl`

*Source:* `ru/wildberries/fintech/transfer/legal/data/LegalTransferDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `api/trpm-acceptance-requisites/v1/commissions` | host: `BankGatewayHostOriginalSpec`<br>body: `PostCommissionsRequestDto` | `PostCommissionsResponseDto` |

#### `QrCodeInfoDataSourceImpl`

*Source:* `ru/wildberries/fintech/transfer/qrscan/impl/common/data/datasource/QrCodeInfoDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/trpm-qr/v1/qr-codes` | host: `BankGatewayHostOriginalSpec`<br>body: `QrCodeInfoRequestDto` | `QrCodeInfoResponseDto` |

#### `ReceiverInfoDataSourceImpl`

*Source:* `ru/wildberries/fintech/transfer/common/data/ReceiverInfoDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/wb-wallet/api/v1/wallet/outgoing/receiver-info` | host: `WbWalletSpec` | `GetReceiverInfoResponseDto` |

#### `RegionsDataSourceImpl`

*Source:* `ru/wildberries/fintech/transfer/patent/impl/chooseregion/data/RegionsDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `api/trpm-acceptance-requisites/v1/regions` | host: `BankGatewayHostOriginalSpec` | `SelectRegionResponseDto` |

#### `SubscriptionsDataSourceImpl`

*Source:* `ru/wildberries/fintech/transfer/paymentWithoutConfirmation/data/SubscriptionsDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/wb-wallet/api/v1/subscription/sbp` | host: `WbWalletSpec` | `GetSubscriptionsRequestDto` |

#### `TransferEnterAmountRemoteDataSourceImpl`

*Source:* `ru/wildberries/fintech/transfer/enteramount/c2c/data/TransferEnterAmountRemoteDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/wb-wallet/api/v1/wallet/tx/info` | host: `WbWalletSpec` | `TransactionDetailsInfoDto` |

#### `WalletBanksDataSourceImpl`

*Source:* `ru/wildberries/fintech/transfer/transfertarget/data/WalletBanksDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/wb-wallet/api/v1/wallet/banks` | host: `WbWalletSpec` | `GetWalletBanksResponseDto` |

#### `WalletTransferDataSourceImpl`

*Source:* `ru/wildberries/fintech/transfer/enteramount/common/data/WalletTransferDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/wb-wallet/api/v1/wallet/transfer` | host: `WbWalletSpec`<br>body: `TransferInitializationRequestDto` | `TransferInitializationResponseDto` |

### 5.35 `fintech.transfersentrypoint` (3 endpoints)

#### `MenuDataSourceImpl`

*Source:* `ru/wildberries/fintech/transfersentrypoint/data/MenuDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/v1/menu` | host: `FintechMobilePaymentHost` | `GetMenuResponseDto` |

#### `TransferEntryPointReceiverContactsDataSourceImpl`

*Source:* `ru/wildberries/fintech/transfersentrypoint/data/TransferEntryPointReceiverContactsDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/wb-wallet/api/v1/wallet/client/receivers` | host: `WbWalletSpec` | `TransferEntryPointReceiverContactListDto` |

#### `WithdrawalCardsRemoteDataSource`

*Source:* `ru/wildberries/fintech/transfersentrypoint/data/WithdrawalCardsRemoteDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/wb-balance/api/v2/balance/cards` | host: `WbBalanceSpec` | `WithdrawalCardsResponseDto` |

### 5.36 `fintech.wallet` (7 endpoints)

#### `WalletDataSourceImpl`

*Source:* `ru/wildberries/fintech/wallet/status/impl/data/WalletDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/wb-wallet/api/v2/wallet/create` | host: `WbWalletSpec`<br>body: `CreateWalletRequestDto` | `Unit` |
| POST | `/wb-wallet/api/v1/wallet/create` | host: `WbWalletSpec`<br>body: `CreateWalletRequestDto` | `ActionWithWalletResponseDto` |
| POST | `/wb-wallet/api/v1/wallet/government/services/refresh` | host: `WbWalletSpec`<br>body: `CreateWalletRequestDto` | `ActionWithWalletResponseDto` |
| POST | `/wb-wallet/api/v2/wallet/update` | host: `WbWalletSpec`<br>body: `CreateWalletRequestDto` | `ActionWithWalletResponseDto` |

#### `SpendGoalDataSourceImpl`

*Source:* `ru/wildberries/fintech/wallet/spendgoal/impl/data/SpendGoalDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | *(dynamic URL)* | host: `WbBalanceSpec`<br>body: `SpendGoalAcceptRequestDto` | `Unit` |
| GET | *(dynamic URL)* | host: `WbBalanceSpec` | `SpendGoalConditionDto` |

#### `RemoteWalletStatusDataSourceImpl`

*Source:* `ru/wildberries/fintech/wallet/status/impl/data/RemoteWalletStatusDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/wb-wallet/api/v1/wallet/check` | - | `WalletStatusDto` |

### 5.37 `fintech.wbbanklogger` (1 endpoint)

#### `BankLoggerDataSource`

*Source:* `ru/wildberries/fintech/wbbanklogger/impl/data/datasource/BankLoggerDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `api/bank-logger/v1/logs` | host: `BankGatewayHostOriginalSpec`<br>body: `BankRequestDto` | `BankResponseDto` |

### 5.38 `fintech.wbboost` (15 endpoints)

#### `TransferWbBoostDataSourceImpl`

*Source:* `ru/wildberries/fintech/wbboost/management/dashboard/screens/transfer/confirmation/data/TransferWbBoostDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `{}` | host: `BankGatewayHostOriginalSpec` | `TransferStatusResponseDto` |
| POST | `/api/credit-cards-redemption/public/v1/redemptions` | host: `BankGatewayHostOriginalSpec`<br>body: `TransferWbBoostRequestDto` | `TransferWbBoostResponseDto` |
| POST | `/api/credit-cards-redemption/public/v2/redemptions` | host: `BankGatewayHostOriginalSpec`<br>body: `TransferWbBoostRequestDto` | `TransferWbBoostResponseDto` |

#### `WbBoostSignDocumentsDataSource`

*Source:* `ru/wildberries/fintech/wbboost/management/dashboard/screens/termination/signdocuments/data/WbBoostSignDocumentsDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `{}` | host: `BankGatewayHostOriginalSpec` | `WbBoostGetSignProcessResponseDto` |
| POST | `{}` | host: `BankGatewayHostOriginalSpec`<br>body: `WbBoostVerifyOtpRequestDto` | `Unit` |
| POST | `/api/loan-requests/v1/application/{}/sign/process/verify` | host: `BankGatewayHostOriginalSpec`<br>body: `WbBoostVerifySignedDocumentsRequestDto` | `Unit` |

#### `WbBoostAddressSearchDataSourceImpl`

*Source:* `ru/wildberries/fintech/wbboost/application/organization/address/search/data/WbBoostAddressSearchDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/dadata/suggestions/api/4_1/rs/suggest/address` | host: `BankGatewayHostOriginalSpec`<br>body: `WbBoostPostAddressSuggestRequestDto` | `WbBoostPostAddressSuggestResponseDto` |

#### `WbBoostApplicationBannerDataSourceImpl`

*Source:* `ru/wildberries/fintech/wbboost/application/banner/data/WbBoostApplicationBannerDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `api/offers-api/v1/product/offer` | host: `BankGatewayHostOriginalSpec`<br>body: `WbBoostApplicationBannerRequestDto` | `WbBoostApplicationBannerResponseDto` |

#### `WbBoostCancelFrozenAmountDataSourceImpl`

*Source:* `ru/wildberries/fintech/wbboost/application/decline/user/data/WbBoostCancelFrozenAmountDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/loan-requests/v1/application/frozen_amount_cancel` | host: `BankGatewayHostOriginalSpec`<br>body: `WbBoostCancelFrozenAmountRequestDto` | `WbBoostCancelFrozenAmountResponseDto` |

#### `WbBoostChangeModeDataSourceImpl`

*Source:* `ru/wildberries/fintech/wbboost/management/dashboard/data/WbBoostChangeModeDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/credit-cards-redemption/public/v1/charge-mode` | host: `BankGatewayHostOriginalSpec`<br>body: `ChangeModeRequestDto` | `WbResponse` |

#### `WbBoostDashboardDebtDetailsDataSourceImpl`

*Source:* `ru/wildberries/fintech/wbboost/management/dashboard/screens/modal/debt/data/WbBoostDashboardDebtDetailsDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `{}` | host: `BankGatewayHostOriginalSpec` | `WbBoostDashboardDebtDetailsResponseDto` |

#### `WbBoostDetailsDataSourceImpl`

*Source:* `ru/wildberries/fintech/wbboost/management/entrypoint/primarymoney/data/WbBoostDetailsDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/credit-cards-core/public/v1/credit-lines` | host: `BankGatewayHostOriginalSpec` | `WbBoostDetailsResponse` |

#### `WbBoostDocumentDownloadDataSourceImpl`

*Source:* `ru/wildberries/fintech/wbboost/application/incomedataandsigning/data/WbBoostDocumentDownloadDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `{}` | host: `BankGatewayHostOriginalSpec` | `WbBoostDocumentDownloadResponseDto` |

#### `WbBoostSearchOrganizationDataSourceImpl`

*Source:* `ru/wildberries/fintech/wbboost/application/organization/searchorganization/data/WbBoostSearchOrganizationDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/dadata/suggestions/api/4_1/rs/suggest/party` | host: `BankGatewayHostOriginalSpec`<br>body: `WbBoostPostSearchOrganizationRequestDto` | `WbBoostPostSearchOrganizationResponseDto` |

#### `WbBoostTerminationSource`

*Source:* `ru/wildberries/fintech/wbboost/management/dashboard/screens/termination/data/WbBoostTerminationSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/loan-requests/v1/application/{}/wbb-boost-termination/extend-signing-period` | host: `BankGatewayHostOriginalSpec` | `Unit` |

### 5.39 `insurances.auto` (2 endpoints)

#### `RemoteOsagoApplicationDataSource`

*Source:* `ru/wildberries/insurances/auto/osago/v2/auto/application/data/datasource/RemoteOsagoApplicationDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | *(dynamic URL)* | host: `OsagoHostSpec`<br>body: `OsagoCreateApplicationRequestDto` | `OsagoApplicationResponseDto` |
| GET | *(dynamic URL)* | host: `OsagoHostSpec` | `OsagoOfferDetailsDto`<br>`OsagoOffersResponseDto` |

### 5.40 `sdk.spay` (24 endpoints)

#### `jl`

*Source:* `npi/spay/jl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `sdk-gateway/v3/checkBinding` | query: `sessionId` (String) | `Map<String, Object>` |
| POST | `sdk-gateway/v1/revokeTokenSdk` | - | `Unit` |
| POST | `sdk-gateway/v1/createPaymentPlan` | body: `PaymentBnplPlanRequestBody` | `PartsPaymentPlanBnplResponseBodyDto` |
| POST | `sdk-gateway/v3/bindingSession` | body: `BindingV3SessionIdRequestBody` | `BindingV3SessionResponseBodyDto` |
| POST | `sdk-gateway/v3/listCards` | body: `ListOfCardsRequestBody` | `ListOfCardsResponseBodyDto` |
| POST | `sdk-gateway/v1/confirmBindingOtp` | body: `ConfirmBindingOtpRequestBody` | `Unit` |
| POST | `sdk-gateway/v2/paymentPlanBnpl` | body: `PaymentBnplPlanRequestBody` | `PaymentPlanBnplResponseBodyDto` |
| POST | `sdk-gateway/v1/paymentOrder` | body: `PaymentOrderRequestBody` | `PaymentOrderResponseBodyDto` |
| POST | `sdk-gateway/v1/createOtp` | body: `CreateOtpSdkRequestBody` | `CreateOtpSdkResponseBodyDto` |
| POST | `sdk-gateway/v1/paymentToken` | body: `PaymentTokenRequestBody` | `PaymentTokenResponseBodyDto`<br>`Unit` |
| POST | `sdk-gateway/v1/sessionId` | body: `SessionIdRequestBody` | `SessionIdResponseBodyDto` |
| POST | `sdk-gateway/v1/confirmOtp` | body: `ConfirmOtpRequestBody` | `ConfirmOtpResponseBodyDto` |
| POST | `sdk-gateway/v1/createBindingOtp` | body: `CreateBindingOtpRequestBody` | `CreateBindingOtpResponseBodyDto` |
| POST | `sdk-gateway/v1/bindingSession` | body: `BindingSessionIdRequestBody` | `BindingSessionResponseBodyDto` |
| POST | `sdk-gateway/v1/statusReport` | body: `StatusReportRequestBody` | `Unit` |
| POST | `sdk-gateway/v1/listPaymentAccounts` | body: `ListOfCardsRequestBody` | `ListOfCardsResponseBodyDto` |
| POST | `sdk-gateway/v2/payBinding` | body: `PayBindingRequestBody` | `PayBindingResponseBodyDto` |
| POST | `sdk-gateway/v2/payOnline` | body: `PayOnlineRequestBody` | `Unit` |
| POST | *(dynamic URL)* | url: dynamic (`@Url`)<br>body: `SdkAuthRequestBody` | `SdkAuthResponseBodyDto` |
| POST | `sdk-gateway/v1/payBinding` | body: `PayBindingRequestBody` | `Unit` |
| POST | `sdk-gateway/{version}/orderSpasiboBonuses` | path: `version` (String)<br>body: `SpasiboBonusesRequestBody` | `SpasiboBonusesResponseBodyDto` |

#### `os`

*Source:* `npi/spay/os.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | *(dynamic URL)* | url: dynamic (`@Url`) | `String` |
| GET | `sdk-gateway/v1/remoteConfigAndroidv4` | - | `SPaySdkConfigDto` |

#### `fk`

*Source:* `npi/spay/fk.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | *(dynamic URL)* | url: dynamic (`@Url`) | `ca4` |

### 5.41 `securezone.activesessions` (3 endpoints)

#### `ActiveSessionsDataSource`

*Source:* `ru/wildberries/securezone/activesessions/data/impl/ActiveSessionsDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `api/auth-core/auth/sessions/{}/delete` | host: `BankGatewayHostOriginalSpec` | `Unit` |
| POST | `/api/auth-core/auth/sessions/delete` | host: `BankGatewayHostOriginalSpec` | `Unit` |
| GET | `/api/auth-core/auth/sessions` | host: `BankGatewayHostOriginalSpec` | `SessionsDto` |

### 5.42 `securezone.enter` (12 endpoints)

#### `AuthorizePinDataSourceImpl`

*Source:* `ru/wildberries/securezone/enter/enterpin/data/AuthorizePinDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/auth-core/auth/pin` | host: `BankGatewayHostOriginalSpec`<br>body: `AuthorizePinRequestDto` | `AuthorizePinResponseDto` |

#### `ChangePinForAnonymousWalletDataSourceImpl`

*Source:* `ru/wildberries/securezone/enter/setpin/data/ChangePinForAnonymousWalletDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/auth-core/auth/pin/reset` | host: `BankGatewayHostOriginalSpec`<br>body: `ChangePinForAnonymousWalletRequestDto` | `ChangePinResponseDto` |

#### `ChangePinForVerifiedOrHigherWalletDataSourceImpl`

*Source:* `ru/wildberries/securezone/enter/setpin/data/ChangePinForVerifiedOrHigherWalletDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `api/auth-core/auth/pin/change` | host: `BankGatewayHostOriginalSpec`<br>body: `ChangePinForVerifiedWalletRequestDto` | `ChangePinResponseDto` |

#### `CheckTokenDataSourceImpl`

*Source:* `ru/wildberries/securezone/enter/loading/data/CheckTokenDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `api/auth-core/auth/check-token` | host: `BankGatewayHostOriginalSpec` | `CheckTokenResponseDto` |

#### `EnterOtpDataSourceImpl`

*Source:* `ru/wildberries/securezone/enter/enterotp/data/EnterOtpDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | *(dynamic URL)* | body: `EnterOtpCheckOtpRequest` | `EnterOtpCheckOtpResponseDto`<br>`EnterOtpSendOtpResponse` |

#### `EsiaDataSourceImpl`

*Source:* `ru/wildberries/securezone/enter/esiadata/data/EsiaDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/auth-core/esia` | host: `BankGatewayHostOriginalSpec`<br>body: `EsiaDataRequestDto` | `EsiaDataResponseDto` |

#### `GosuslugiCallbackDataSourceImpl`

*Source:* `ru/wildberries/securezone/enter/resetaccess/data/GosuslugiCallbackDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | *(dynamic URL)* | host: `BankGatewayHostOriginalSpec` | `GosuslugiCallbackDto` |

#### `ResetAccessDataSourceImpl`

*Source:* `ru/wildberries/securezone/enter/resetaccess/data/ResetAccessDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/auth-core/esia/check` | host: `BankGatewayHostOriginalSpec`<br>body: `ResetAccessStatusRequestDto` | `ResetAccessStatusResponseDto` |

#### `ResetPinForAnonymousWalletDataSourceImpl`

*Source:* `ru/wildberries/securezone/enter/setpin/data/ResetPinForAnonymousWalletDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/auth-core/auth/pin/reset` | host: `BankGatewayHostOriginalSpec`<br>body: `ResetPinForAnonymousWalletRequestDto` | `ResetPinResponseDto` |

#### `ResetPinForVerifiedOrHigherWalletDataSourceImpl`

*Source:* `ru/wildberries/securezone/enter/setpin/data/ResetPinForVerifiedOrHigherWalletDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/auth-core/auth/pin/reset` | host: `BankGatewayHostOriginalSpec`<br>body: `ResetPinForVerifiedOrHigherWalletRequestDto` | `ResetPinResponseDto` |

#### `SetPinDataSourceImpl`

*Source:* `ru/wildberries/securezone/enter/setpin/data/SetPinDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/auth-core/auth/pin/set` | host: `BankGatewayHostOriginalSpec`<br>body: `SetPinRequestDto` | `SetPinResponseDto` |

#### `ValidatePinDataSourceImpl`

*Source:* `ru/wildberries/securezone/enter/setpin/data/ValidatePinDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `api/auth-core/pin/validate` | host: `BankGatewayHostOriginalSpec`<br>body: `ValidatePinRequestDto` | `ValidatePinResponseDto` |

### 5.43 `securezone.hmac` (1 endpoint)

#### `HmacEncryptedSigningKeyDataSourceImpl`

*Source:* `ru/wildberries/securezone/hmac/data/HmacEncryptedSigningKeyDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/api/pki/public/v1/hmac/get-key` | host: `BankGatewayHostOriginalSpec`<br>body: `HmacGetEncryptedSigningKeyRequestDto` | `HmacGetEncryptedSigningKeyResponseDto` |

### 5.44 `securezone.tokenrefresh` (1 endpoint)

#### `TokenRefreshDataSource`

*Source:* `ru/wildberries/securezone/tokenrefresh/TokenRefreshDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `api/auth-core/auth/token/refresh` | host: `BankGatewayHostOriginalSpec` | `Unit` |

### 5.45 `walletcashback.data` (2 endpoints)

#### `CashbackRebrandedHistoryRemoteDataSource`

*Source:* `ru/wildberries/walletcashback/data/CashbackRebrandedHistoryRemoteDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/wb-bank/api/v1/bonuses/info` | host: `FintechLoyaltyProxyHostSpec` | `CashbackInfoResponseDto` |
| GET | `/wb-bank/api/v1/bonuses/history` | host: `FintechLoyaltyProxyHostSpec` | `CashbackRebrandedHistoryResponseDto` |

### 5.46 `walletcashback.walletcashbackscreen` (2 endpoints)

#### `BalanceDiscountDataSourceImpl`

*Source:* `ru/wildberries/walletcashback/walletcashbackscreen/data/BalanceDiscountDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/wb-balance/api/v1/balance/discount` | host: `WbBalanceSpec` | `BalanceDiscountResponseDto` |

#### `WalletCashbackHowToDataSource`

*Source:* `ru/wildberries/walletcashback/walletcashbackscreen/data/WalletCashbackHowToDataSource.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/api/loyalty-gateway-wb-loyalty/api/v1/loyalty/earning-berries-rules` | host: `BankGatewayHostOriginalSpec` | `WalletCashbackHowToResponseDto` |

### 5.47 `walletpayqrcode.common` (1 endpoint)

#### `QrCodeInfoDataSourceImpl`

*Source:* `ru/wildberries/walletpayqrcode/common/data/datasource/QrCodeInfoDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/wb-wallet/api/v1/wallet/qrc/outgoing-transfers/info` | host: `WbWalletSpec` | `QrCodeInfoResponse` |

### 5.48 `walletpayqrcode.paymentscreen` (3 endpoints)

#### `PaymentStatusDataSourceImpl`

*Source:* `ru/wildberries/walletpayqrcode/paymentscreen/data/PaymentStatusDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/wb-wallet/api/v1/wallet/qrc/outgoing-transfers/status` | host: `WbWalletSpec` | `PaymentStatusResponseDto` |
| GET | `{}` | host: `WbWalletSpec` | `PaymentStatusResponseDto` |

#### `PaymentInitiationDataSourceImpl`

*Source:* `ru/wildberries/walletpayqrcode/paymentscreen/data/PaymentInitiationDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| POST | `/wb-wallet/api/v1/wallet/qrc/outgoing-transfers` | host: `WbWalletSpec`<br>body: `InitiatePaymentRequestDto` | `InitiatePaymentResponseDto` |

### 5.49 `walletpayqrcode.uniqr` (3 endpoints)

#### `UniQrDataSourceImpl`

*Source:* `ru/wildberries/walletpayqrcode/uniqr/data/UniQrDataSourceImpl.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `/wb-wallet/api/v1/wallet/qrc/outgoing-transfers/status` | host: `WbWalletSpec` | `UniQrPaymentStatusResponseDto` |
| GET | `{}` | host: `WbWalletSpec` | `UniQrPaymentStatusResponseDto` |
| POST | `/wb-wallet/api/v1/wallet/qrc/outgoing-transfers` | host: `WbWalletSpec`<br>body: `UniQrPaymentRequestDto` | `UniQrPaymentResponseDto` |

### 5.50 `withdrawal.data` (5 endpoints)

#### `WithdrawalRepository`

*Source:* `ru/wildberries/withdrawal/data/WithdrawalRepository.java`

| Verb | Path | Params / body / headers | Response |
|---|---|---|---|
| GET | `{}` | host: `WbWalletSpec` | `TransferInternalStatusResponseDto` |
| GET | `/wb-wallet/api/v1/wallet/tx/outgoing/status` | host: `WbWalletSpec` | `TransferByPhoneStatusResponseDto` |
| POST | `/wb-wallet/api/v1/wallet/internal-transfers` | host: `WbWalletSpec`<br>body: `InternalTransferRequestDto` | `Unit` |
| POST | `/wb-wallet/api/v1/wallet/transfer` | host: `WbWalletSpec`<br>body: `TransferInitializationRequestDto` | `TransferInitializationResponseDto` |
| POST | `/wb-wallet/api/v1/wallet/confirm` | host: `WbWalletSpec` | `Unit` |

## 6. DTO schemas

Types reachable from the catalog's request bodies and response types. Field names are obfuscated by R8; the JSON column is the wire name taken from the kotlinx.serialization descriptor (or the field name when no descriptor is available). Types are the declared Java/Kotlin types. Enums list their constants.

### `a`

*Source:* `ru/wildberries/composeutils/a.java` - class

| Field | JSON | Type |
|---|---|---|
| - | - | - |

### `AccountClosingResponseDto`

*Source:* `ru/wildberries/fintech/account/closing/data/AccountClosingResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `closureId` | `String` |
| `b` | `status` | `String` |
| `c` | `checkGroups` | `List` |
| `d` | `recipientName` | `String` |
| `e` | `signedDocument` | `SignedDocumentDto` |
| `f` | `signProcessId` | `String` |
| `g` | `errors` | `List` |
| `h` | `buttons` | `List` |

### `AccountDetailsDto`

*Source:* `ru/wildberries/fintech/account/details/impl/data/AccountDetailsDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `items` | `List` |

### `AccountInterestEarnedDto`

*Source:* `ru/wildberries/fintech/account/interest/impl/common/data/AccountInterestEarnedDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `yesterday` | `YesterdayDto` |
| `b` | `interest` | `List` |

### `AccountOffer`

*Source:* `ru/wildberries/fintech/account/interest/impl/common/data/model/AccountOffer.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `titleBlock` | `Header` |
| `b` | `infoBlock` | `Block` |
| `c` | `questionsBlock` | `Block` |

### `AccountOnboardingStatusRequestDto`

*Source:* `ru/wildberries/fintech/account/onboarding/initiateonboarding/data/AccountOnboardingStatusRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `challenge_type` | `String` |

### `AccountOnboardingUnepStatusResponseDto`

*Source:* `ru/wildberries/fintech/account/onboarding/initiateonboarding/data/AccountOnboardingUnepStatusResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `status` | `String` |
| `b` | `challenge_type` | `String` |
| `c` | `challenge_id` | `String` |
| `d` | `params` | `JsonObject` |

### `AccountOnboardingUpdatePersonalDataChallengeUpdateRequestDto`

*Source:* `ru/wildberries/fintech/account/onboarding/personaldatacheckerror/data/AccountOnboardingUpdatePersonalDataChallengeUpdateRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `challenge_id` | `String` |
| `b` | `challenge_type` | `String` |
| `c` | `update_values` | `List` |

### `AccountOnboardingUpdatePersonalDataChallengeUpdateResponseDto`

*Source:* `ru/wildberries/fintech/account/onboarding/personaldatacheckerror/data/AccountOnboardingUpdatePersonalDataChallengeUpdateResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `status` | `String` |
| `b` | `params` | `JsonObject` |

### `AccountsBalanceRequest`

*Source:* `ru/wildberries/fintech/savingsaccount/balances/data/model/AccountsBalanceRequest.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `accounts` | `List` |

### `AccountsBalanceResponse`

*Source:* `ru/wildberries/fintech/savingsaccount/balances/data/model/AccountsBalanceResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `accounts` | `List` |

### `AccountStatementDto`

*Source:* `ru/wildberries/fintech/dfa/impl/settings/statement/data/AccountStatementDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `title` | `String` |
| `b` | `subtitle` | `String` |
| `c` | `startDatePicker` | `DatePickerDto` |
| `d` | `endDatePicker` | `DatePickerDto` |

### `Action`

*Source:* `ru/wildberries/data/Action.java` - class

| Field | JSON | Type |
|---|---|---|
| `action` | `action` | `int` |
| `formName` | `formName` | `String` |
| `method` | `method` | `String` |
| `name` | `name` | `String` |
| `url` | `url` | `String` |

### `ActionButton`

*Source:* `ru/wildberries/composeui/elements/ActionButton.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `DropdownMenu` |

### `ActionWithWalletResponseDto`

*Source:* `ru/wildberries/fintech/wallet/status/api/data/model/ActionWithWalletResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `redirectUri` | `String` |

### `ActivateCardRequestDto`

*Source:* `ru/wildberries/fintech/bankcard/activation/data/ActivateCardRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `offerId` | `String` |
| `b` | `encryptedPan` | `String` |

### `ActsResponse`

*Source:* `ru/wildberries/fintech/dashboard/impl/data/model/ActsResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `acts` | `List` |

### `AdditionalCardAvailabilityDto`

*Source:* `ru/wildberries/fintech/bankcard/common/additionalcard/data/AdditionalCardAvailabilityDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `code` | `String` |
| `b` | `message` | `String` |
| `c` | `data` | `AvailableOptionsResponse` |

### `AdditionalCardAvailabilityV2Dto`

*Source:* `ru/wildberries/fintech/bankcard/common/additionalcard/data/AdditionalCardAvailabilityV2Dto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `code` | `String` |
| `b` | `message` | `String` |
| `c` | `data` | `AvailabilityData` |

### `AdditionalCardOrderV2RequestDto`

*Source:* `ru/wildberries/fintech/bankcard/order/shipping/data/AdditionalCardOrderV2RequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `pvzId` | `Long` |
| `b` | `address` | `String` |
| `c` | `lat` | `String` |
| `d` | `lon` | `String` |
| `e` | `cardFactor` | `CardFactor` |
| `f` | `cardDesign` | `String` |

### `AddPickPointRequest`

*Source:* `ru/wildberries/bank/fintechsdkintegration/bankcard/shipping/AddPickPointRequest.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `id` | `long` |

### `Address`

*Source:* `ru/wildberries/data/basket/local/Address.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `long` |
| `b` | `b` | `String` |
| `c` | `c` | `String` |
| `d` | `d` | `Location` |
| `e` | `e` | `Shipping$Type` |
| `f` | `f` | `long` |
| `g` | `g` | `long` |
| `h` | `h` | `Float` |
| `i` | `i` | `String` |
| `j` | `j` | `CountryCode` |
| `k` | `k` | `String` |
| `l` | `l` | `String` |
| `m` | `m` | `String` |
| `n` | `n` | `int` |
| `o` | `o` | `Integer` |
| `p` | `p` | `Boolean` |
| `q` | `q` | `String` |

### `AddressProceedRequest`

*Source:* `ru/wildberries/fintech/mkk/data/onboarding/address/AddressProceedRequest.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `onboarding_id` | `String` |
| `b` | `address` | `String` |
| `c` | `meta` | `OnboardingMeta` |

### `AddressSuggestion`

*Source:* `ru/wildberries/fintech/account/onboarding/domain/AddressSuggestion.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `String` |
| `b` | `b` | `Data` |

### `AddWithdrawMethodRequestDto`

*Source:* `ru/wildberries/fintech/moneybox/impl/withdrawrequisites/signmethod/data/AddWithdrawMethodRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `deviceFingerprintDto` | `DeviceFingerprintExtendedDto` |
| `b` | `withdrawMethodType` | `String` |
| `c` | `bank` | `String` |
| `d` | `bik` | `String` |
| `e` | `account` | `String` |

### `AgreementConfirmationRequest`

*Source:* `ru/wildberries/fintech/deposit/impl/replenish/data/model/AgreementConfirmationRequest.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `deposit_name` | `String` |
| `b` | `mgs_at_deposit_opening_date` | `String` |
| `c` | `rate_at_deposit_opening_date` | `String` |
| `d` | `deposited_amount` | `String` |
| `e` | `deposit_term` | `String` |

### `AlertsRequestDto`

*Source:* `ru/wildberries/fintech/offer/alerts/data/models/AlertsRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `params` | `Params` |

### `AlertStateRequestDto`

*Source:* `ru/wildberries/fintech/offer/alerts/data/models/AlertStateRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `alertId` | `String` |
| `b` | `stateEvent` | `StateEvent` |
| `c` | `additionalData` | `String` |

### `Amount`

*Source:* `ru/wildberries/fintech/dfa/impl/operationhistory/details/data/Amount.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `value` | `int` |
| `b` | `text` | `String` |
| `c` | `masked` | `String` |

### `AmountType`

*Source:* `ru/wildberries/fintech/internationaltransfers/multitransfer/impl/enteramount/data/AmountType.java` - enum

| Field | JSON | Type |
|---|---|---|
| `Accepted` | `Accepted` | enum |
| `Withdraw` | `Withdraw` | enum |

### `AndroidData`

*Source:* `ru/wildberries/wbpay/api/data/models/AndroidData.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `build_board` | `String` |
| `b` | `build_bootloader` | `String` |
| `c` | `build_brand` | `String` |
| `d` | `build_device` | `String` |
| `e` | `build_display` | `String` |
| `f` | `build_fingerprint` | `String` |
| `g` | `build_hardware` | `String` |
| `h` | `build_d` | `String` |
| `i` | `build_manufacturer` | `String` |
| `j` | `build_product` | `String` |
| `k` | `build_radio` | `String` |
| `l` | `display_metrics_density` | `String` |
| `m` | `display_metrics_density_dpi` | `String` |
| `n` | `display_metrics_scaled_density` | `String` |
| `o` | `package_manager_get_system_available_features` | `String` |
| `p` | `package_manager_get_system_shared_library_names` | `String` |
| `q` | `stat_fs_get_total_bytes` | `String` |
| `r` | `telephony_manager_group_identifier_level1` | `String` |

### `AndroidDataDto`

*Source:* `ru/wildberries/fintech/wallet/status/api/data/model/AndroidDataDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `buildBoard` | `String` |
| `b` | `buildBootloader` | `String` |
| `c` | `buildBrand` | `String` |
| `d` | `buildDevice` | `String` |
| `e` | `buildDisplay` | `String` |
| `f` | `buildFingerprint` | `String` |
| `g` | `buildHardware` | `String` |
| `h` | `buildD` | `String` |
| `i` | `buildManufacturer` | `String` |
| `j` | `buildProduct` | `String` |
| `k` | `buildRadio` | `String` |
| `l` | `displayMetricsDensity` | `String` |
| `m` | `displayMetricsDensityDpi` | `String` |
| `n` | `displayMetricsScaledDensity` | `String` |

### `ApproveAcceptorRequestDto`

*Source:* `ru/wildberries/fintech/acceptor/data/details/model/ApproveAcceptorRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `relation_id` | `String` |
| `b` | `solution` | `ApproveSolutionTypeDto` |

### `ApproveOperationRequestDto`

*Source:* `ru/wildberries/fintech/acceptor/data/operations/model/approve/ApproveOperationRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `decisions` | `List` |

### `ApproveSolutionTypeDto`

*Source:* `ru/wildberries/fintech/acceptor/data/details/model/ApproveSolutionTypeDto.java` - enum

| Field | JSON | Type |
|---|---|---|
| `Accept` | `Accept` | enum |
| `Reject` | `Reject` | enum |

### `AssetsBlockDto`

*Source:* `ru/wildberries/fintech/dfa/impl/dashboard/data/AssetsBlockDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `title` | `String` |
| `b` | `subtitle` | `String` |
| `c` | `balance` | `BalanceDto` |
| `d` | `assetGroups` | `List` |

### `AssignAcceptorRequestDto`

*Source:* `ru/wildberries/fintech/acceptor/data/assign/model/AssignAcceptorRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `phone_number` | `String` |
| `b` | `customer_id_acceptor` | `String` |
| `c` | `categories` | `List` |

### `AuthorizePinRequestDto`

*Source:* `ru/wildberries/securezone/enter/enterpin/data/AuthorizePinRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `encrypted_pin` | `String` |
| `b` | `public_key` | `String` |

### `AuthorizePinResponseDto`

*Source:* `ru/wildberries/securezone/enter/enterpin/data/AuthorizePinResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `attempts_left` | `Integer` |
| `b` | `status` | `AuthorizePinStatusDto` |

### `AuthorizePinStatusDto`

*Source:* `ru/wildberries/securezone/enter/enterpin/data/AuthorizePinStatusDto.java` - enum

| Field | JSON | Type |
|---|---|---|
| `InvalidPin` | `InvalidPin` | enum |
| `NetworkError` | `NetworkError` | enum |
| `OK` | `OK` | enum |
| `PublicKeyChanged` | `PublicKeyChanged` | enum |
| `TwoFactorAuthBlocked` | `TwoFactorAuthBlocked` | enum |

### `AvailableBoostProducts`

*Source:* `ru/wildberries/fintech/transfer/uin/data/model/AvailableBoostProducts.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `wb_boost_products` | `List` |

### `AwarenessBlock`

*Source:* `ru/wildberries/fintech/dfa/impl/common/data/AwarenessBlock.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `title` | `String` |
| `b` | `subtitle` | `String` |
| `c` | `url` | `String` |
| `d` | `icon` | `Icon` |

### `BalanceDiscountResponseDto`

*Source:* `ru/wildberries/walletcashback/walletcashbackscreen/data/BalanceDiscountResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `data` | `Data` |

### `BalanceDto`

*Source:* `ru/wildberries/data/balance/BalanceDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `A` | `available_funds_wallet_rub` | `WalletDetailsDto` |
| `B` | `available_funds_rub` | `ConfigDto` |
| `a` | `moneyBalance` | `PennyPrice` |
| `b` | `bonusBalance` | `PennyPrice` |
| `c` | `walletBalance` | `PennyPrice` |
| `d` | `rubBalance` | `PennyPrice` |
| `e` | `limit` | `PennyPrice` |
| `f` | `wallet-monthly-expenses` | `PennyPrice` |
| `g` | `wallet_balance_rub` | `BigDecimal` |
| `h` | `wallet-monthly-limit` | `PennyPrice` |
| `i` | `max-available-amount` | `PennyPrice` |
| `j` | `discount_balance` | `PennyPrice` |
| `k` | `not-authorized-orders` | `PennyPrice` |
| `l` | `piggy_bank_rub` | `PennyPrice` |
| `m` | `timestamp` | `NotAuthorizedOrdersDto` |
| `n` | `sign` | `PennyPrice` |
| `o` | `sources-visibility` | `long` |
| `p` | `discount` | `String` |
| `q` | `discounts_conditions` | `SourcesVisibility` |
| `r` | `boost_balance_rub` | `DiscountLimitDto` |
| `s` | `full_money_rub` | `DiscountsConditionsDto` |
| `t` | `available_money_rub` | `PennyPrice` |
| `u` | `max_order_amount` | `FullMoneyRubDto` |
| `v` | `max_order_amount_pdl` | `AvailableMoneyRubDto` |
| `w` | `max_order_amount_pharm` | `PennyPrice` |
| `x` | `wallet_max_topup` | `PennyPrice` |
| `y` | `wallet_details` | `PennyPrice` |
| `z` | `config` | `PennyPrice` |

### `BankCardOperationDetailsResponseDto`

*Source:* `ru/wildberries/fintech/bankcard/operationhistory/list/data/BankCardOperationDetailsResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `dt` | `OffsetDateTime` |
| `b` | `typeOperation` | `String` |
| `c` | `amount` | `PennyPrice` |
| `d` | `cardTransactionDetails` | `CardTransactionDetails` |

### `BankChangePhoneGetDownloadLinkResponseDto`

*Source:* `ru/wildberries/fintech/changephone/data/BankChangePhoneGetDownloadLinkResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `link` | `String` |

### `BankChangePhoneGetSignProcessResponseDto`

*Source:* `ru/wildberries/fintech/changephone/data/BankChangePhoneGetSignProcessResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `status` | `String` |
| `b` | `type` | `String` |
| `c` | `documents` | `List` |
| `d` | `agreements` | `List` |

### `BankChangePhonePostSignProcessResponseDto`

*Source:* `ru/wildberries/fintech/changephone/data/BankChangePhonePostSignProcessResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `processId` | `String` |
| `b` | `reportId` | `String` |

### `BankChangePhonePostVerifyOtpRequestDto`

*Source:* `ru/wildberries/fintech/changephone/data/BankChangePhonePostVerifyOtpRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `otpId` | `String` |

### `BankChangePhonePostVerifyOtpResponseDto`

*Source:* `ru/wildberries/fintech/changephone/data/BankChangePhonePostVerifyOtpResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `status` | `String` |

### `BankChangePhonePostVerifyOtpSignatureServiceRequestDto`

*Source:* `ru/wildberries/fintech/changephone/data/BankChangePhonePostVerifyOtpSignatureServiceRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `otpId` | `String` |
| `b` | `otpDate` | `long` |

### `BankChangePhonePostVerifySignedDocumentsRequestDto`

*Source:* `ru/wildberries/fintech/changephone/data/BankChangePhonePostVerifySignedDocumentsRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `processId` | `String` |
| `b` | `signDate` | `long` |
| `c` | `deviceId` | `String` |
| `d` | `sessionId` | `String` |
| `e` | `otpId` | `String` |
| `f` | `agreements` | `List` |
| `g` | `documents` | `List` |
| `h` | `signLogParams` | `SignLogParams` |

### `BankProductTypeDto`

*Source:* `ru/wildberries/fintech/wbbanklogger/impl/data/model/BankProductTypeDto.java` - enum

| Field | JSON | Type |
|---|---|---|
| `Account` | `Account` | enum |
| `Card` | `Card` | enum |

### `BankRequestDto`

*Source:* `ru/wildberries/fintech/wbbanklogger/impl/data/model/BankRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `event_type` | `String` |
| `b` | `event_id` | `String` |
| `c` | `meta` | `MetaDto` |

### `BankResponseDto`

*Source:* `ru/wildberries/fintech/wbbanklogger/impl/data/model/BankResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `status` | `String` |

### `BankSearchResponseDto`

*Source:* `ru/wildberries/fintech/transfer/communal/data/model/BankSearchResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `banks` | `List` |

### `BannerDto`

*Source:* `ru/wildberries/fintech/offer/common/banner/data/BannerDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `title` | `String` |
| `b` | `text` | `String` |
| `c` | `textColor` | `ThemedStringDto` |
| `d` | `pictureUrl` | `ThemedStringDto` |
| `e` | `backgroundColor` | `ThemedStringDto` |
| `f` | `backgroundPicture` | `ThemedStringDto` |
| `g` | `htmlData` | `VideoBanner` |
| `h` | `deeplink` | `String` |
| `i` | `primaryButton` | `ActionButton` |
| `j` | `disclaimer` | `Disclaimer` |

### `BindingSessionIdRequestBody`

*Source:* `spay/sdk/domain/model/request/BindingSessionIdRequestBody.java` - class

| Field | JSON | Type |
|---|---|---|
| `bindingId` | `bindingId` | `String` |
| `orderId` | `orderId` | `String` |

### `BindingSessionResponseBodyDto`

*Source:* `spay/sdk/data/dto/response/binding/BindingSessionResponseBodyDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `sessionId` | `sessionId` | `String` |

### `BindingV3SessionIdRequestBody`

*Source:* `spay/sdk/domain/model/request/BindingV3SessionIdRequestBody.java` - class

| Field | JSON | Type |
|---|---|---|
| `bindingId` | `bindingId` | `String` |
| `deviceInfo` | `deviceInfo` | `String` |
| `orderId` | `orderId` | `String` |

### `BindingV3SessionResponseBodyDto`

*Source:* `spay/sdk/data/dto/response/binding/BindingV3SessionResponseBodyDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `cardRegion` | `cardRegion` | `String` |
| `checkResult` | `checkResult` | `Map<String, Object>` |
| `features` | `features` | `String` |
| `fraudMonCheckResult` | `fraudMonCheckResult` | `FraudMonCheckResultResponseBodyDto` |
| `sessionId` | `sessionId` | `String` |

### `Block`

*Source:* `ru/wildberries/fintech/dbo/common/ui/promo/Block.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `String` |
| `b` | `b` | `PaddingValues` |
| `c` | `c` | `Function2` |

### `BlockOptionalDto`

*Source:* `ru/wildberries/fintech/servicepackages/data/serviceproduct/model/BlockOptionalDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `hint` | `String` |
| `b` | `title` | `String` |
| `c` | `text` | `String` |

### `BnplPaymentDto`

*Source:* `spay/sdk/data/dto/response/bnpl/BnplPaymentDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `amount` | `amount` | `Long` |
| `currencyCode` | `currencyCode` | `String` |
| `date` | `date` | `String` |

### `BudgetDocumentDto`

*Source:* `ru/wildberries/fintech/transfer/uin/data/model/BudgetDocumentDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `typeCode` | `String` |
| `b` | `number` | `String` |
| `c` | `date` | `String` |

### `BudgetDto`

*Source:* `ru/wildberries/fintech/transfer/uin/data/model/BudgetDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `legalActInfo` | `String` |
| `b` | `taxPaymentReason` | `String` |
| `c` | `payerStatus` | `String` |
| `d` | `document` | `BudgetDocumentDto` |
| `e` | `taxPeriod` | `String` |
| `f` | `customsCode` | `String` |
| `g` | `yearTaxPeriod` | `String` |

### `Button`

*Source:* `ru/wildberries/fintech/transfer/partners/network/data/models/common/Button.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `action` | `Action` |
| `b` | `type` | `Type` |
| `c` | `text` | `String` |

### `ButtonBnplDto`

*Source:* `spay/sdk/data/dto/response/bnpl/ButtonBnplDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `activeButtonLogo` | `activeButtonLogo` | `String` |
| `content` | `content` | `String` |
| `header` | `header` | `String` |
| `inactiveButtonLogo` | `inactiveButtonLogo` | `String` |

### `ButtonBnplPartsDto`

*Source:* `spay/sdk/data/dto/response/bnpl/ButtonBnplPartsDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `buttonLogo` | `buttonLogo` | `String` |
| `buttonLogoInactive` | `buttonLogoInactive` | `String` |
| `content` | `content` | `String` |
| `contentInactive` | `contentInactive` | `String` |
| `header` | `header` | `String` |
| `headerInactive` | `headerInactive` | `String` |

### `ca4`

*Source:* `defpackage/ca4.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `w03` |

### `CacheControl`

*Source:* `okhttp3/CacheControl.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `boolean` |
| `b` | `b` | `boolean` |
| `c` | `c` | `int` |
| `d` | `d` | `int` |
| `e` | `e` | `boolean` |
| `f` | `f` | `boolean` |
| `g` | `g` | `boolean` |
| `h` | `h` | `int` |
| `i` | `i` | `int` |
| `j` | `j` | `boolean` |
| `k` | `k` | `boolean` |
| `l` | `l` | `boolean` |
| `m` | `m` | `String` |

### `CalculateRatingRequestDto`

*Source:* `ru/wildberries/fintech/creditrating/common/data/CalculateRatingRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `operationId` | `String` |
| `b` | `deviceFingerprint` | `DeviceFingerprintExtendedDto` |

### `CamelCaseSealDTO`

*Source:* `ru/wildberries/securezone/CamelCaseSealDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `deviceID` | `String` |
| `b` | `sessionID` | `String` |
| `c` | `userID` | `String` |
| `d` | `userShardID` | `String` |
| `e` | `signedAt` | `OffsetDateTime` |
| `f` | `signature` | `String` |
| `g` | `type` | `String` |

### `CampaignStatus`

*Source:* `ru/wildberries/fintech/bankcard/promotion/campaign/data/CampaignStatus.java` - enum

| Field | JSON | Type |
|---|---|---|
| `ACTIVE` | `ACTIVE` | enum |
| `FINISHED` | `FINISHED` | enum |

### `CancelOnboardingRequestDto`

*Source:* `ru/wildberries/fintech/account/onboarding/data/CancelOnboardingRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `challenge_id` | `String` |
| `b` | `challenge_type` | `String` |

### `CancelOnboardingResponseDto`

*Source:* `ru/wildberries/fintech/account/onboarding/data/CancelOnboardingResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `status` | `String` |
| `b` | `challenge_type` | `String` |
| `c` | `challenge_id` | `String` |
| `d` | `parent_challenge_id` | `String` |
| `e` | `parent_challenge_type` | `String` |
| `f` | `params` | `JsonObject` |

### `CardFactor`

*Source:* `ru/wildberries/fintech/bankcard/offerscards/CardFactor.java` - enum

| Field | JSON | Type |
|---|---|---|
| `PLASTIC_CARD` | `PLASTIC_CARD` | enum |
| `STICKER` | `STICKER` | enum |
| `VIRTUAL_CARD` | `VIRTUAL_CARD` | enum |

### `CardId`

*Source:* `ru/wildberries/fintech/bankcard/common/domain/CardId.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `value` | `long` |

### `CardOrderV2RequestDto`

*Source:* `ru/wildberries/fintech/bankcard/order/shipping/data/CardOrderV2RequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `offerId` | `String` |
| `b` | `pvzId` | `Long` |
| `c` | `address` | `String` |
| `d` | `lat` | `String` |
| `e` | `lon` | `String` |
| `f` | `cardFactor` | `CardFactor` |
| `g` | `cardDesign` | `String` |

### `CardOrderV2ResponseDto`

*Source:* `ru/wildberries/fintech/bankcard/order/shipping/data/CardOrderV2ResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `data` | `CardOrderV2Data` |

### `CardPaymentSystem`

*Source:* `ru/wildberries/fintech/internationaltransfers/multitransfer/impl/entercard/data/CardPaymentSystem.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `id` | `String` |
| `b` | `name` | `String` |
| `c` | `icon` | `String` |

### `CardPromoCampaignRewardsResponseDto`

*Source:* `ru/wildberries/fintech/bankcard/promotion/campaign/data/CardPromoCampaignRewardsResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `campaign` | `CardPromoCampaignStatusDto` |
| `b` | `rewards` | `List` |

### `CardPromoCampaignStatusDto`

*Source:* `ru/wildberries/fintech/bankcard/promotion/campaign/data/CardPromoCampaignStatusDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `code` | `String` |
| `b` | `status` | `CampaignStatus` |
| `c` | `participationStatus` | `ParticipationStatus` |
| `d` | `joinedAt` | `String` |

### `CardStatus`

*Source:* `ru/wildberries/fintech/internationaltransfers/multitransfer/impl/entercard/data/CardStatus.java` - enum

| Field | JSON | Type |
|---|---|---|
| `Available` | `Available` | enum |
| `Unavailable` | `Unavailable` | enum |

### `CashbackIconsDto`

*Source:* `ru/wildberries/walletcashback/data/dto/CashbackIconsDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `pending_bonuses` | `String` |
| `b` | `currency_icons` | `List` |
| `c` | `operations_icons` | `List` |

### `CashbackInfoResponseDto`

*Source:* `ru/wildberries/walletcashback/data/dto/CashbackInfoResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `state` | `int` |
| `b` | `data` | `Data` |

### `CashbackRebrandedHistoryDataDto`

*Source:* `ru/wildberries/walletcashback/data/dto/CashbackRebrandedHistoryDataDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `history` | `List` |
| `b` | `icons` | `CashbackIconsDto` |

### `CashbackRebrandedHistoryResponseDto`

*Source:* `ru/wildberries/walletcashback/data/dto/CashbackRebrandedHistoryResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `state` | `int` |
| `b` | `data` | `CashbackRebrandedHistoryDataDto` |

### `CashbackWidgetResponseDto`

*Source:* `ru/wildberries/fintech/loyalty/cashbackwidget/impl/common/data/CashbackWidgetResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `title` | `String` |
| `b` | `subtitle` | `String` |
| `c` | `stickerTitle` | `String` |
| `d` | `banner` | `BannerDto` |
| `e` | `previousMonth` | `PreviousMonthPayout` |
| `f` | `currentMonth` | `CurrentMonthPayout` |

### `CashbackWidgetResponseDtoV2`

*Source:* `ru/wildberries/fintech/loyalty/cashbackwidget/impl/cashbackloyaltywidgetredesign/data/entity/CashbackWidgetResponseDtoV2.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `currentMonthBalance` | `CurrentMonthBalance` |
| `b` | `previousMonthBalance` | `PreviousMonthBalance` |

### `Category`

*Source:* `ru/wildberries/fintech/transfer/partners/network/data/models/common/Category.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `id` | `int` |
| `b` | `name` | `String` |

### `ChallengeGetDocumentRequest`

*Source:* `ru/wildberries/fintech/deposit/impl/open/data/model/ChallengeGetDocumentRequest.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `challenge_id` | `String` |
| `b` | `challenge_type` | `ChallengeV1TypeRequest` |

### `ChallengeGetDocumentResponse`

*Source:* `ru/wildberries/fintech/deposit/impl/open/data/model/ChallengeGetDocumentResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `status` | `String` |
| `b` | `challenge_type` | `String` |
| `c` | `challenge_id` | `String` |
| `d` | `documents` | `List` |

### `ChallengeLastV1Request`

*Source:* `ru/wildberries/fintech/deposit/impl/common/challenge/data/model/last/ChallengeLastV1Request.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `challenge_type` | `ChallengeV1TypeRequest` |

### `ChallengeLastV1Response`

*Source:* `ru/wildberries/fintech/deposit/impl/common/challenge/data/model/last/ChallengeLastV1Response.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `status` | `String` |
| `b` | `challenge_id` | `String` |

### `ChallengeSignDocumentRequest`

*Source:* `ru/wildberries/fintech/deposit/impl/open/data/model/ChallengeSignDocumentRequest.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `challenge_id` | `String` |
| `b` | `challenge_type` | `ChallengeV1TypeRequest` |
| `c` | `signature` | `String` |
| `d` | `signed_file_type` | `String` |

### `ChallengeSignDocumentResponse`

*Source:* `ru/wildberries/fintech/deposit/impl/open/data/model/ChallengeSignDocumentResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `status` | `String` |
| `b` | `challenge_type` | `String` |
| `c` | `challenge_id` | `String` |

### `ChallengeStatusRequestDto`

*Source:* `ru/wildberries/fintech/account/onboarding/statusdata/impl/ChallengeStatusRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `challenge_id` | `String` |
| `b` | `challenge_type` | `String` |

### `ChallengeStatusV1Request`

*Source:* `ru/wildberries/fintech/deposit/impl/common/challenge/data/model/status/ChallengeStatusV1Request.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `challenge_id` | `String` |
| `b` | `challenge_type` | `ChallengeV1TypeRequest` |

### `ChallengeStatusV1Response`

*Source:* `ru/wildberries/fintech/deposit/impl/common/challenge/data/model/status/ChallengeStatusV1Response.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `status` | `String` |
| `b` | `challenge_type` | `String` |
| `c` | `challenge_id` | `String` |
| `d` | `params` | `Map` |

### `ChallengeV1Request`

*Source:* `ru/wildberries/fintech/deposit/impl/common/challenge/data/model/ChallengeV1Request.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `challenge_type` | `ChallengeV1TypeRequest` |
| `b` | `rate_id` | `String` |

### `ChallengeV1Response`

*Source:* `ru/wildberries/fintech/deposit/impl/common/challenge/data/model/ChallengeV1Response.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `status` | `String` |
| `b` | `challenge_type` | `String` |
| `c` | `challenge_id` | `String` |

### `ChallengeV1TypeRequest`

*Source:* `ru/wildberries/fintech/deposit/impl/common/challenge/data/model/ChallengeV1TypeRequest.java` - enum

| Field | JSON | Type |
|---|---|---|
| `INDIVIDUAL_DEPOSIT` | `INDIVIDUAL_DEPOSIT` | enum |

### `ChangeModeRequestDto`

*Source:* `ru/wildberries/fintech/wbboost/management/dashboard/data/ChangeModeRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `boost_priority` | `String` |

### `ChangePinForAnonymousWalletRequestDto`

*Source:* `ru/wildberries/securezone/enter/setpin/data/ChangePinForAnonymousWalletRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `encrypted_pin` | `String` |
| `b` | `otp_id` | `String` |

### `ChangePinForVerifiedWalletRequestDto`

*Source:* `ru/wildberries/securezone/enter/setpin/data/ChangePinForVerifiedWalletRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `current_encrypted_pin` | `String` |
| `b` | `new_encrypted_pin` | `String` |

### `ChangePinResponseDto`

*Source:* `ru/wildberries/securezone/enter/setpin/data/ChangePinResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `status` | `ChangePinStatusDto` |

### `ChangePinStatusDto`

*Source:* `ru/wildberries/securezone/enter/setpin/data/ChangePinStatusDto.java` - enum

| Field | JSON | Type |
|---|---|---|
| `BadOtpId` | `BadOtpId` | enum |
| `InvalidPin` | `InvalidPin` | enum |
| `InvalidSignature` | `InvalidSignature` | enum |
| `Ok` | `Ok` | enum |
| `PublicKeyChanged` | `PublicKeyChanged` | enum |

### `CheckAcceptorRequestDto`

*Source:* `ru/wildberries/fintech/acceptor/data/check/model/CheckAcceptorRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `phone_number` | `String` |

### `CheckAcceptorResponseDto`

*Source:* `ru/wildberries/fintech/acceptor/data/check/model/CheckAcceptorResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `full_name` | `String` |
| `b` | `customer_id_acceptor` | `String` |
| `c` | `solution` | `CheckSolutionTypeDto` |
| `d` | `categories` | `List` |

### `CheckConsentResponseDto`

*Source:* `ru/wildberries/fintech/creditrating/common/data/CheckConsentResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `hasConsent` | `boolean` |

### `CheckOtpRecoveryRequest`

*Source:* `ru/wildberries/bank/auth/signin/data/CheckOtpRecoveryRequest.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `otp_id` | `String` |

### `CheckOtpRecoveryResponse`

*Source:* `ru/wildberries/bank/auth/signin/data/CheckOtpRecoveryResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `status` | `CheckOtpRecoveryStatus` |

### `CheckOtpRecoveryStatus`

*Source:* `ru/wildberries/bank/auth/signin/data/CheckOtpRecoveryStatus.java` - enum

| Field | JSON | Type |
|---|---|---|
| `BAD_OTP_ID` | `BAD_OTP_ID` | enum |
| `INVALID_SIGNATURE` | `INVALID_SIGNATURE` | enum |
| `OK` | `OK` | enum |
| `OTP_EXPIRED` | `OTP_EXPIRED` | enum |
| `USER_CONFLICT` | `USER_CONFLICT` | enum |
| `USER_NOT_FOUND` | `USER_NOT_FOUND` | enum |

### `CheckSolutionTypeDto`

*Source:* `ru/wildberries/fintech/acceptor/data/check/model/CheckSolutionTypeDto.java` - enum

| Field | JSON | Type |
|---|---|---|
| `Allowed` | `Allowed` | enum |
| `Rejected` | `Rejected` | enum |

### `CheckTokenResponseDto`

*Source:* `ru/wildberries/securezone/enter/loading/data/CheckTokenResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `status` | `CheckTokenResponseStatusDto` |

### `CheckTokenResponseStatusDto`

*Source:* `ru/wildberries/securezone/enter/loading/data/CheckTokenResponseStatusDto.java` - enum

| Field | JSON | Type |
|---|---|---|
| `Blocked2FA` | `Blocked2FA` | enum |
| `Need2FA` | `Need2FA` | enum |
| `NeedAuth` | `NeedAuth` | enum |
| `NotSet2FA` | `NotSet2FA` | enum |
| `OK` | `OK` | enum |
| `PublicKeyChanged` | `PublicKeyChanged` | enum |

### `CipherSuite`

*Source:* `okhttp3/CipherSuite.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `String` |

### `ClientProduct`

*Source:* `ru/wildberries/fintech/transfer/legal/data/model/ClientProduct.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `id` | `String` |
| `b` | `type` | `String` |

### `ClientProductDto`

*Source:* `ru/wildberries/fintech/transfer/uin/data/model/ClientProductDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `id` | `String` |
| `b` | `type` | `String` |

### `CloseDepositRequest`

*Source:* `ru/wildberries/fintech/deposit/impl/close/data/model/CloseDepositRequest.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `otp_id` | `String` |
| `b` | `deposit_id` | `String` |

### `CloseDepositResponse`

*Source:* `ru/wildberries/fintech/deposit/impl/close/data/model/CloseDepositResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `status` | `Status` |
| `b` | `failure_reason` | `String` |
| `c` | `tx_id` | `String` |

### `CommissionResponseDto`

*Source:* `ru/wildberries/fintech/transfer/uin/data/model/CommissionResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `paySum` | `MoneyDto` |
| `b` | `commissionSum` | `MoneyDto` |
| `c` | `totalSum` | `MoneyDto` |

### `Communal`

*Source:* `ru/wildberries/fintech/transfer/legal/data/model/Communal.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `personalAccount` | `String` |
| `b` | `period` | `String` |

### `CommunalTransferMoneyDto`

*Source:* `ru/wildberries/fintech/transfer/communal/data/common/CommunalTransferMoneyDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `amount` | `PennyPrice` |
| `b` | `currencyCode` | `String` |

### `ConfirmBindingOtpRequestBody`

*Source:* `spay/sdk/domain/model/request/ConfirmBindingOtpRequestBody.java` - class

| Field | JSON | Type |
|---|---|---|
| `otpHash` | `otpHash` | `String` |
| `sessionId` | `sessionId` | `String` |

### `ConfirmOtpRequestBody`

*Source:* `spay/sdk/domain/model/request/ConfirmOtpRequestBody.java` - class

| Field | JSON | Type |
|---|---|---|
| `bankInvoiceId` | `bankInvoiceId` | `String` |
| `bindingId` | `bindingId` | `String` |
| `environmentParams` | `environmentParams` | `String` |
| `merchantLogin` | `merchantLogin` | `String` |
| `orderNumber` | `orderNumber` | `String` |
| `otpHash` | `otpHash` | `String` |
| `sessionId` | `sessionId` | `String` |

### `ConfirmOtpResponseBodyDto`

*Source:* `spay/sdk/data/dto/response/otp/ConfirmOtpResponseBodyDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `errorCode` | `errorCode` | `String` |
| `errorMessage` | `errorMessage` | `String` |

### `Content`

*Source:* `org/tensorflow/lite/support/metadata/schema/Content.java` - class

| Field | JSON | Type |
|---|---|---|
| - | - | - |

### `CountryCode`

*Source:* `ru/wildberries/language/CountryCode.java` - enum

| Field | JSON | Type |
|---|---|---|
| `AM` | `AM` | enum |
| `AZ` | `AZ` | enum |
| `BY` | `BY` | enum |
| `ET` | `ET` | enum |
| `GE` | `GE` | enum |
| `IL` | `IL` | enum |
| `KG` | `KG` | enum |
| `KZ` | `KZ` | enum |
| `RU` | `RU` | enum |
| `TJ` | `TJ` | enum |
| `TZ` | `TZ` | enum |
| `UZ` | `UZ` | enum |

### `CreateBindingOtpRequestBody`

*Source:* `spay/sdk/domain/model/request/CreateBindingOtpRequestBody.java` - class

| Field | JSON | Type |
|---|---|---|
| `sessionId` | `sessionId` | `String` |

### `CreateBindingOtpResponseBodyDto`

*Source:* `spay/sdk/data/dto/response/binding/CreateBindingOtpResponseBodyDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `cardNumber` | `cardNumber` | `String` |
| `mobilePhone` | `mobilePhone` | `String` |

### `CreateConsentRequestDto`

*Source:* `ru/wildberries/fintech/creditrating/common/data/CreateConsentRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `operationId` | `String` |

### `CreateConsentResponseDto`

*Source:* `ru/wildberries/fintech/creditrating/common/data/CreateConsentResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `documentId` | `String` |

### `CreateOtpSdkRequestBody`

*Source:* `spay/sdk/domain/model/request/CreateOtpSdkRequestBody.java` - class

| Field | JSON | Type |
|---|---|---|
| `bankInvoiceId` | `bankInvoiceId` | `String` |
| `paymentId` | `paymentId` | `int` |
| `sessionId` | `sessionId` | `String` |

### `CreateOtpSdkResponseBodyDto`

*Source:* `spay/sdk/data/dto/response/otp/CreateOtpSdkResponseBodyDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `errorCode` | `errorCode` | `String` |
| `errorMessage` | `errorMessage` | `String` |
| `mobilePhone` | `mobilePhone` | `String` |

### `CreateSigningRequestDto`

*Source:* `ru/wildberries/fintech/creditrating/signature/data/CreateSigningRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `operationId` | `String` |
| `b` | `documentId` | `String` |

### `CreateSigningResponseDto`

*Source:* `ru/wildberries/fintech/creditrating/signature/data/CreateSigningResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `processId` | `String` |

### `CreateWalletRequestDto`

*Source:* `ru/wildberries/fintech/wallet/status/api/data/model/CreateWalletRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `phoneNumber` | `String` |
| `b` | `offerAcceptanceDt` | `OffsetDateTime` |
| `c` | `isAcceptedPersonalDataSharing` | `boolean` |
| `d` | `personalDataSharingAcceptanceDate` | `OffsetDateTime` |
| `e` | `email` | `String` |
| `f` | `deviceFingerprint` | `DeviceFingerprintDto` |
| `g` | `wbClub` | `Boolean` |

### `CurrencyDto`

*Source:* `ru/wildberries/fintech/wbbanklogger/impl/data/model/CurrencyDto.java` - enum

| Field | JSON | Type |
|---|---|---|
| `Rub` | `Rub` | enum |

### `CustomerLimitsInfoResponseDto`

*Source:* `ru/wildberries/fintech/bankcard/limits/common/data/CustomerLimitsInfoResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `customerAccounts` | `List` |

### `CustomerMeDetailResponseDto`

*Source:* `ru/wildberries/fintech/internationaltransfers/impl/common/data/CustomerMeDetailResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `id` | `String` |
| `b` | `short_name` | `String` |
| `c` | `onboarding_passed` | `Boolean` |
| `d` | `passport` | `PassportResponseDto` |
| `e` | `tax_resident` | `Boolean` |
| `f` | `wb_employee_info` | `WbEmployeeInfoDto` |
| `g` | `is_nonres_client` | `Boolean` |

### `CustomerMeDetailResponseV2Dto`

*Source:* `ru/wildberries/fintech/internationaltransfers/impl/common/data/CustomerMeDetailResponseV2Dto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `customer_id` | `String` |
| `b` | `short_name` | `String` |
| `c` | `onboarding_passed` | `Boolean` |
| `d` | `passport` | `PassportResponseDto` |
| `e` | `tax_resident` | `Boolean` |
| `f` | `wb_employee_info` | `WbEmployeeInfoDto` |
| `g` | `is_nonres_client` | `Boolean` |

### `Data`

*Source:* `ru/wildberries/pdfviewer/presentation/Data.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `Uri` |
| `b` | `b` | `ImmutableList` |
| `c` | `c` | `boolean` |

### `DatePickerDto`

*Source:* `ru/wildberries/fintech/dfa/impl/settings/statement/data/DatePickerDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `title` | `String` |
| `b` | `subtitle` | `String` |
| `c` | `range` | `List` |

### `DebtDto`

*Source:* `ru/wildberries/fintech/transfer/uin/data/model/DebtDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `status` | `SearchDebtsSubStatus` |
| `b` | `iconUrl` | `String` |
| `c` | `id` | `String` |
| `d` | `uin` | `String` |
| `e` | `requisiteCheckCode` | `String` |
| `f` | `payee` | `PayeeDto` |
| `g` | `payer` | `PayerDto` |
| `h` | `factPayer` | `FactPayerDto` |
| `i` | `purpose` | `String` |
| `j` | `debtDate` | `OffsetDateTime` |
| `k` | `expireDate` | `OffsetDateTime` |
| `l` | `budget` | `BudgetDto` |
| `m` | `payment` | `PaymentDto` |
| `n` | `fields` | `List` |

### `DebtsResponseDto`

*Source:* `ru/wildberries/fintech/transfer/uin/data/model/DebtsResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `items` | `List` |

### `DefaultBankInfoDTO`

*Source:* `ru/wildberries/fintech/replenish/me2me/impl/data/DefaultBankInfoDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `sbpDefaultBank` | `Me2MeBankDTO` |
| `b` | `wbBank` | `WbBankDTO` |

### `DepositAccountStatementRequest`

*Source:* `ru/wildberries/fintech/data/model/DepositAccountStatementRequest.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `pagination` | `Pagination` |
| `b` | `reportTypes` | `List` |

### `DepositAccountStatementRequestV3`

*Source:* `ru/wildberries/fintech/data/model/DepositAccountStatementRequestV3.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `pagination` | `Pagination` |
| `b` | `entryPoint` | `String` |

### `DepositClosingStatusResponse`

*Source:* `ru/wildberries/fintech/deposit/impl/closeresult/data/models/DepositClosingStatusResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `status` | `String` |
| `b` | `actualAmount` | `PennyPrice` |

### `DepositNameRequest`

*Source:* `ru/wildberries/fintech/deposit/impl/rename/data/models/DepositNameRequest.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `name` | `String` |

### `DepositNameResponse`

*Source:* `ru/wildberries/fintech/deposit/impl/rename/data/models/DepositNameResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `name` | `String` |

### `DepositRatesResponse`

*Source:* `ru/wildberries/fintech/deposit/impl/open/data/model/DepositRatesResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `id` | `String` |
| `b` | `term` | `int` |
| `c` | `term_chrono_unit` | `TermChronoUnit` |
| `d` | `interest` | `int` |
| `e` | `interest_mgs` | `int` |
| `f` | `conditions_url` | `String` |

### `DepositRefillingStatusResponse`

*Source:* `ru/wildberries/fintech/deposit/impl/replenish/data/model/DepositRefillingStatusResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `status` | `String` |
| `b` | `failure_reason` | `String` |
| `c` | `tx_id` | `String` |

### `DepositRefillRequest`

*Source:* `ru/wildberries/fintech/deposit/impl/replenish/data/model/DepositRefillRequest.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `tx_id` | `String` |
| `b` | `deposit_id` | `String` |
| `c` | `amount` | `PennyPrice` |
| `d` | `source` | `String` |
| `e` | `agreement_content` | `String` |
| `f` | `agreement_signature` | `String` |
| `g` | `device_fingerprint` | `DeviceFingerprintExtendedDto` |
| `h` | `operation_signature` | `String` |

### `DepositRefillResponse`

*Source:* `ru/wildberries/fintech/deposit/impl/replenish/data/model/DepositRefillResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `status` | `PaymentStatus` |
| `b` | `failure_reason` | `FailureReason` |
| `c` | `sbp_tx_id` | `String` |

### `DepositRefillResponseV3`

*Source:* `ru/wildberries/fintech/deposit/impl/replenish/data/model/DepositRefillResponseV3.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `sbp_tx_id` | `String` |

### `DepositResponse`

*Source:* `ru/wildberries/fintech/deposit/impl/open/data/model/DepositResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `rateProducts` | `List` |

### `DepositSecondaryRefillRequest`

*Source:* `ru/wildberries/fintech/deposit/impl/transfer/enteramount/data/model/DepositSecondaryRefillRequest.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `tx_id` | `String` |
| `b` | `deposit_id` | `String` |
| `c` | `amount` | `PennyPrice` |
| `d` | `operation_signature` | `String` |
| `e` | `device_fingerprint` | `DeviceFingerprintExtendedDto` |

### `DepositWithdrawRequest`

*Source:* `ru/wildberries/fintech/deposit/impl/transfer/enteramount/data/model/DepositWithdrawRequest.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `request_id` | `String` |
| `b` | `deposit_id` | `String` |
| `c` | `amount` | `PennyPrice` |

### `DepositWithdrawStatusResponse`

*Source:* `ru/wildberries/fintech/deposit/impl/transfer/enteramount/data/model/DepositWithdrawStatusResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `status` | `String` |
| `b` | `failure_reason` | `String` |
| `c` | `tx_id` | `String` |

### `Details`

*Source:* `ru/wildberries/fintech/dfa/impl/common/data/Details.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `title` | `String` |
| `b` | `text` | `String` |
| `c` | `okButtonText` | `String` |

### `DetailsDto`

*Source:* `ru/wildberries/fintech/servicepackages/data/serviceproduct/model/DetailsDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `picture` | `String` |
| `b` | `blockFaq` | `List` |
| `c` | `blockIncluded` | `List` |
| `d` | `blockOptional` | `BlockOptionalDto` |
| `e` | `blockInformation` | `List` |

### `DeviceFingerprintDto`

*Source:* `ru/wildberries/fintech/wallet/status/api/data/model/DeviceFingerprintDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `operationDt` | `OffsetDateTime` |
| `b` | `ipAddress` | `String` |
| `c` | `macAddress` | `String` |
| `d` | `phoneNumber` | `String` |
| `e` | `mobileData` | `MobileDataDto` |
| `f` | `androidData` | `AndroidDataDto` |

### `DeviceFingerprintExtendedDto`

*Source:* `ru/wildberries/fintech/wallet/status/api/data/model/DeviceFingerprintExtendedDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `deviceTypeId` | `int` |
| `b` | `operationDt` | `OffsetDateTime` |
| `c` | `ipAddress` | `String` |
| `d` | `macAddress` | `String` |
| `e` | `phoneNumber` | `String` |
| `f` | `mobileData` | `MobileDataDto` |
| `g` | `androidData` | `AndroidDataDto` |

### `DeviceFingerprintOldDto`

*Source:* `ru/wildberries/fintech/transfer/confirmationold/data/DeviceFingerprintOldDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `deviceTypeId` | `int` |
| `b` | `operationDt` | `OffsetDateTime` |
| `c` | `ipAddress` | `String` |
| `d` | `macAddress` | `String` |
| `e` | `phoneNumber` | `String` |
| `f` | `mobileData` | `MobileDataDto` |
| `g` | `androidData` | `AndroidDataDto` |

### `DeviceInfoSnakeCaseDto`

*Source:* `ru/wildberries/fintech/wallet/status/api/data/model/DeviceInfoSnakeCaseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `device_type_id` | `Integer` |
| `b` | `mac_address` | `String` |
| `c` | `android_data` | `AndroidDataDto` |
| `d` | `mobile_data` | `MobileDataDto` |
| `e` | `operation_dt` | `OffsetDateTime` |
| `f` | `ip_address` | `String` |
| `g` | `phone_number` | `String` |

### `DFAAlertsDto`

*Source:* `ru/wildberries/fintech/dfa/impl/alerts/data/DFAAlertsDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `alerts` | `List` |

### `DFAAssetDataDTO`

*Source:* `ru/wildberries/fintech/dfa/impl/assets/data/DFAAssetDataDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `groupId` | `String` |
| `b` | `title` | `String` |
| `c` | `subtitle` | `String` |
| `d` | `icon` | `Icon` |
| `e` | `assets` | `List` |

### `DFAAssetDto`

*Source:* `ru/wildberries/fintech/dfa/impl/common/data/DFAAssetDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `assetId` | `String` |
| `b` | `title` | `String` |
| `c` | `groupBlock` | `AssetGroup` |
| `d` | `propertiesBlock` | `Properties` |
| `e` | `datesBlock` | `Dates` |
| `f` | `documentsBlock` | `Documents` |
| `g` | `issuerBlock` | `Issuer` |
| `h` | `assetAvailableForPurchase` | `boolean` |
| `i` | `registerButtonText` | `String` |
| `j` | `buyButtonText` | `String` |

### `DFABalanceDto`

*Source:* `ru/wildberries/fintech/dfa/impl/common/data/DFABalanceDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `balance` | `DFABalancePropertiesDto` |

### `DFABalancePropertiesDto`

*Source:* `ru/wildberries/fintech/dfa/impl/common/data/DFABalancePropertiesDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `title` | `String` |
| `b` | `icon` | `Icon` |
| `c` | `amount` | `Amount` |

### `DFACalculatorIncomeDto`

*Source:* `ru/wildberries/fintech/dfa/impl/purchase/calculator/data/DFACalculatorIncomeDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `incomeBlocks` | `List` |
| `b` | `paymentSchedule` | `ExpectedIncomeScheduleDto` |

### `DFAClaimPreviewDto`

*Source:* `ru/wildberries/fintech/dfa/impl/purchase/claimpreview/data/DFAClaimPreviewDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `claimId` | `String` |
| `b` | `title` | `String` |
| `c` | `asset` | `Asset` |
| `d` | `extraProperties` | `List` |
| `e` | `documents` | `List` |

### `DFAOffersDto`

*Source:* `ru/wildberries/fintech/dfa/impl/common/data/DFAOffersDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `offers` | `List` |
| `b` | `limits` | `Limits` |
| `c` | `calculationTitle` | `String` |

### `DFAPortfolioDto`

*Source:* `ru/wildberries/fintech/dfa/impl/dashboard/data/DFAPortfolioDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `summaryBlock` | `SummaryBlockDto` |
| `b` | `assetsBlock` | `AssetsBlockDto` |

### `DFAPrepareBalanceReplenishmentDTO`

*Source:* `ru/wildberries/fintech/dfa/impl/transfer/confirmation/data/DFAPrepareBalanceReplenishmentDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `txId` | `String` |
| `b` | `opType` | `int` |

### `DFAPrepareBalanceReplenishmentRequestDTO`

*Source:* `ru/wildberries/fintech/dfa/impl/transfer/confirmation/data/DFAPrepareBalanceReplenishmentRequestDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `idempotencyKey` | `String` |

### `DfaProductBottomSheetResponse`

*Source:* `ru/wildberries/fintech/invest/common/impl/data/DfaProductBottomSheetResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `title` | `String` |
| `b` | `subtitle` | `String` |
| `c` | `navigationText` | `String` |
| `d` | `buttons` | `List` |

### `DFAProductResponse`

*Source:* `ru/wildberries/fintech/dbo/common/impl/data/model/DFAProductResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `product_id` | `String` |
| `b` | `created_at` | `OffsetDateTime` |

### `DfaProductResponse`

*Source:* `ru/wildberries/fintech/invest/common/impl/data/DfaProductResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `title` | `String` |
| `b` | `onboardingStage` | `String` |
| `c` | `promoPercent` | `String` |
| `d` | `balance` | `MoneyDto` |
| `e` | `assetsCount` | `int` |
| `f` | `screen` | `DfaProductScreenResponse` |
| `g` | `bottomSheet` | `DfaProductBottomSheetResponse` |

### `DfaProductScreenResponse`

*Source:* `ru/wildberries/fintech/invest/common/impl/data/DfaProductScreenResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `title` | `String` |
| `b` | `message` | `String` |

### `DFAPromoDto`

*Source:* `ru/wildberries/fintech/dfa/impl/common/data/DFAPromoDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `mainBlock` | `MainBlock` |
| `b` | `offersBlock` | `OffersBlock` |
| `c` | `howToBuyDfaBlock` | `HowToBuyDfaBlock` |
| `d` | `faqBlock` | `FaqBlock` |
| `e` | `awarenessBlock` | `AwarenessBlock` |
| `f` | `registerButtonText` | `String` |
| `g` | `privacyPolicyText` | `String` |

### `DFATransferConfirmationDTO`

*Source:* `ru/wildberries/fintech/dfa/impl/transfer/confirmation/data/DFATransferConfirmationDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `txId` | `String` |

### `DFATransferStatusDTO`

*Source:* `ru/wildberries/fintech/dfa/impl/transfer/confirmation/data/DFATransferStatusDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `status` | `String` |
| `b` | `document` | `DocumentDto` |

### `DiscountDto`

*Source:* `ru/wildberries/fintech/transfer/uin/data/model/DiscountDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `paySumWithDiscount` | `MoneyDto` |
| `b` | `discountTo` | `LocalDate` |
| `c` | `discountPercent` | `String` |
| `d` | `discountCoeff` | `String` |
| `e` | `discountFix` | `String` |

### `DocumentDto`

*Source:* `ru/wildberries/fintech/mkk/data/onboarding/status/model/DocumentDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `doc_name` | `String` |
| `b` | `url` | `String` |
| `c` | `priority` | `int` |
| `d` | `raw_title` | `String` |

### `Documents`

*Source:* `ru/wildberries/fintech/moneybox/impl/dashboard/documents/domain/Documents.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `List` |

### `DocumentsResponse`

*Source:* `ru/wildberries/fintech/mkk/data/documents/model/DocumentsResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `documents` | `List` |

### `DropdownMenu`

*Source:* `ru/wildberries/composeui/elements/DropdownMenu.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `Modifier` |
| `b` | `b` | `boolean` |
| `c` | `c` | `Function0` |
| `d` | `d` | `Function2` |

### `dt1`

*Source:* `defpackage/dt1.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `int` |
| `b` | `b` | `int` |
| `c` | `c` | `Object` |

### `EarlyRepaymentRequestDto`

*Source:* `ru/wildberries/fintech/loan/management/common/data/EarlyRepaymentRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `requestId` | `String` |
| `b` | `loanId` | `String` |
| `c` | `earlyCreationInfo` | `EarlyCreationInfo` |

### `EncryptCardResponseDto`

*Source:* `ru/wildberries/fintech/bankcard/mirpay/bottomsheet/data/EncryptCardResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `encryptedCardData` | `String` |

### `EnterOtpCheckOtpRequest`

*Source:* `ru/wildberries/securezone/enter/enterotp/data/EnterOtpCheckOtpRequest.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `otp_id` | `String` |
| `b` | `otp_code` | `String` |

### `EnterOtpCheckOtpResponseDto`

*Source:* `ru/wildberries/securezone/enter/enterotp/data/EnterOtpCheckOtpResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `status` | `EnterOtpCheckOtpStatus` |

### `EnterOtpCheckOtpStatus`

*Source:* `ru/wildberries/securezone/enter/enterotp/data/EnterOtpCheckOtpStatus.java` - enum

| Field | JSON | Type |
|---|---|---|
| `BadCode` | `BadCode` | enum |
| `Limited` | `Limited` | enum |
| `OK` | `OK` | enum |
| `OtpExpired` | `OtpExpired` | enum |
| `UserConflict` | `UserConflict` | enum |
| `UserNotFound` | `UserNotFound` | enum |

### `EnterOtpSendOtpResponse`

*Source:* `ru/wildberries/securezone/enter/enterotp/data/EnterOtpSendOtpResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `status` | `EnterOtpSendOtpStatus` |
| `b` | `payload` | `EnterOtpSendOtpResponsePayload` |

### `EnterOtpSendOtpResponsePayload`

*Source:* `ru/wildberries/securezone/enter/enterotp/data/EnterOtpSendOtpResponsePayload.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `otp_id` | `String` |
| `b` | `ttl` | `Integer` |
| `c` | `phone_number` | `String` |
| `d` | `transport_type` | `TransportType` |
| `e` | `captcha` | `byte[]` |

### `EnterOtpSendOtpStatus`

*Source:* `ru/wildberries/securezone/enter/enterotp/data/EnterOtpSendOtpStatus.java` - enum

| Field | JSON | Type |
|---|---|---|
| `Limited` | `Limited` | enum |
| `NeedCaptcha` | `NeedCaptcha` | enum |
| `OK` | `OK` | enum |

### `EntryPoint`

*Source:* `ru/wildberries/replenishcrypto/api/models/EntryPoint.java` - interface

| Field | JSON | Type |
|---|---|---|
| - | - | - |

### `Error`

*Source:* `ru/wildberries/fintech/transfer/legal/data/Error.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `err_code` | `ErrorCode` |
| `b` | `err_data` | `ErrorData` |

### `ErrorCode`

*Source:* `ru/wildberries/webview/share/ErrorCode.java` - enum

| Field | JSON | Type |
|---|---|---|
| `ATTACHMENTS_LIMIT_EXCEEDED` | `ATTACHMENTS_LIMIT_EXCEEDED` | enum |
| `ATTACHMENT_TOO_LARGE` | `ATTACHMENT_TOO_LARGE` | enum |
| `FEATURE_DISABLED` | `FEATURE_DISABLED` | enum |
| `INVALID_BASE64` | `INVALID_BASE64` | enum |
| `INVALID_MIME` | `INVALID_MIME` | enum |
| `INVALID_REQUEST` | `INVALID_REQUEST` | enum |
| `NO_SHARE_DATA` | `NO_SHARE_DATA` | enum |
| `SYSTEM_ERROR` | `SYSTEM_ERROR` | enum |

### `ErrorData`

*Source:* `ru/wildberries/fintech/transfer/legal/data/ErrorData.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `header` | `String` |
| `b` | `text` | `String` |

### `EsiaDataRequestDto`

*Source:* `ru/wildberries/securezone/enter/esiadata/data/EsiaDataRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `redirect_url` | `String` |

### `EsiaDataResponseDto`

*Source:* `ru/wildberries/securezone/enter/esiadata/data/EsiaDataResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `url` | `String` |
| `b` | `esia_operation_id` | `String` |

### `EsiaProceedRequestBody`

*Source:* `ru/wildberries/fintech/mkk/data/onboarding/incomeverification/EsiaProceedRequestBody.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `onboarding_id` | `String` |
| `b` | `code` | `String` |
| `c` | `state` | `String` |
| `d` | `error` | `String` |
| `e` | `error_description` | `String` |
| `f` | `meta` | `OnboardingMeta` |

### `ExpectedIncomeAmountDTO`

*Source:* `ru/wildberries/fintech/dfa/impl/list/data/ExpectedIncomeAmountDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `text` | `String` |

### `ExpectedIncomeDTO`

*Source:* `ru/wildberries/fintech/dfa/impl/list/data/ExpectedIncomeDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `expectedIncome` | `ExpectedIncomeAmountDTO` |
| `b` | `expectedIncomeInfo` | `String` |

### `ExpectedIncomeScheduleDto`

*Source:* `ru/wildberries/fintech/dfa/impl/purchase/calculator/data/ExpectedIncomeScheduleDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `buttonText` | `String` |
| `b` | `title` | `String` |
| `c` | `values` | `List` |

### `ExtendedTransactionOperationDetailsDto`

*Source:* `ru/wildberries/fintech/operationshistory/impl/data/models/ExtendedTransactionOperationDetailsDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `title` | `String` |
| `b` | `status` | `StatusDto` |
| `c` | `date` | `String` |
| `d` | `details` | `DetailsDto` |
| `e` | `reason` | `Integer` |
| `f` | `currency` | `String` |
| `g` | `amount` | `PennyPrice` |
| `h` | `direction` | `DirectionDto` |
| `i` | `isSbp` | `Boolean` |

### `FactPayerDto`

*Source:* `ru/wildberries/fintech/transfer/uin/data/model/FactPayerDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `name` | `String` |
| `b` | `inn` | `String` |
| `c` | `kpp` | `String` |
| `d` | `type` | `String` |
| `e` | `docId` | `String` |

### `FaqBlock`

*Source:* `ru/wildberries/fintech/dfa/impl/common/data/FaqBlock.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `title` | `String` |
| `b` | `questions` | `List` |

### `FindProductsResponse`

*Source:* `ru/wildberries/fintech/dbo/common/impl/data/model/FindProductsResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `customer_id` | `String` |
| `b` | `card_products` | `List` |
| `c` | `account_products` | `List` |
| `d` | `individual_loan_summary` | `IndividualLoanSummaryResponse` |
| `e` | `individual_loan_products` | `List` |
| `f` | `piggy_bank_product` | `PiggyBankProductResponse` |
| `g` | `digital_financial_assets_product` | `DFAProductResponse` |
| `h` | `individual_deposit_products` | `List` |
| `i` | `individual_savings_products` | `List` |
| `j` | `gold_bars_orders` | `List` |
| `k` | `wb_boost_products` | `List` |

### `FintechCarouselBannerResponseDto`

*Source:* `ru/wildberries/fintech/dashboard/impl/data/model/FintechCarouselBannerResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `banners` | `List` |

### `FintechHybridCarouselBannerResponseDto`

*Source:* `ru/wildberries/fintech/dashboard/impl/data/model/FintechHybridCarouselBannerResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `List` |

### `ForecastProfit`

*Source:* `ru/wildberries/fintech/moneybox/impl/common/data/ForecastProfit.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `description` | `String` |
| `b` | `amount` | `Amount` |

### `Form`

*Source:* `ru/wildberries/data/Form.java` - class

| Field | JSON | Type |
|---|---|---|
| `formElements` | `formElements` | `List<FormElement>` |
| `mode` | `mode` | `int` |
| `name` | `name` | `String` |

### `FormElement`

*Source:* `ru/wildberries/data/FormElement.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `name` | `String` |
| `b` | `path` | `String` |
| `c` | `value` | `String` |
| `d` | `rules` | `List` |

### `FraudMonCheckResultResponseBodyDto`

*Source:* `spay/sdk/data/dto/response/binding/FraudMonCheckResultResponseBodyDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `actionCode` | `actionCode` | `String` |
| `formParameters` | `formParameters` | `FraudMonCheckResultResponseBodyDto.FormParametersResponseBodyDto` |
| `ruleName` | `ruleName` | `String` |

### `FraudMonInfo`

*Source:* `spay/sdk/domain/model/FraudMonInfo.java` - class

| Field | JSON | Type |
|---|---|---|
| `resolution` | `resolution` | `String` |

### `GetAddressSuggestionsRequestDto`

*Source:* `ru/wildberries/fintech/account/onboarding/common/selectaddressbottomsheet/data/GetAddressSuggestionsRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `query` | `String` |
| `b` | `to_bound` | `Bound` |

### `GetAddressSuggestionsResponseDto`

*Source:* `ru/wildberries/fintech/account/onboarding/common/selectaddressbottomsheet/data/GetAddressSuggestionsResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `suggestions` | `List` |

### `GetAgreementsResponseDto`

*Source:* `ru/wildberries/fintech/moneybox/impl/onboarding/agreements/firststep/data/GetAgreementsResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `agreements` | `List` |

### `GetBannersRequest`

*Source:* `ru/wildberries/fintech/dashboard/impl/data/model/GetBannersRequest.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `params` | `WalletTypeRequest` |

### `GetCardRequisitesRequestDto`

*Source:* `ru/wildberries/fintech/bankcard/details/requisites/data/GetCardRequisitesRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `cardId` | `long` |
| `b` | `pubKey` | `String` |

### `GetCardRequisitesResponseDto`

*Source:* `ru/wildberries/fintech/bankcard/details/requisites/data/GetCardRequisitesResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `data` | `Data` |

### `GetChallengeStatusResponseDto`

*Source:* `ru/wildberries/fintech/account/onboarding/statusdata/impl/GetChallengeStatusResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `status` | `String` |
| `b` | `parent_challenge_id` | `String` |
| `c` | `parent_challenge_type` | `String` |
| `d` | `params` | `JsonObject` |

### `GetCommissionResponseDto`

*Source:* `ru/wildberries/fintech/transfer/patent/impl/patentdetails/data/dto/GetCommissionResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `paySum` | `MoneyDto` |
| `b` | `commissionSum` | `MoneyDto` |
| `c` | `totalSum` | `MoneyDto` |

### `GetDefaultAnnualPercentResponseDto`

*Source:* `ru/wildberries/fintech/moneybox/impl/common/data/GetDefaultAnnualPercentResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `annualPercent` | `double` |

### `GetDFAOnboardingDocumentsDto`

*Source:* `ru/wildberries/fintech/dfa/impl/onboarding/documents/data/GetDFAOnboardingDocumentsDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `screens` | `List` |

### `GetDocumentLinkResponseDto`

*Source:* `ru/wildberries/fintech/creditrating/common/data/GetDocumentLinkResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `link` | `String` |

### `GetDocumentsRequestDto`

*Source:* `ru/wildberries/fintech/account/onboarding/signdocuments/data/GetDocumentsRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `challenge_id` | `String` |
| `b` | `challenge_type` | `String` |

### `GetDocumentsResponseDto`

*Source:* `ru/wildberries/fintech/dfa/impl/settings/documents/data/GetDocumentsResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `title` | `String` |
| `b` | `documents` | `List` |

### `GetFaqResponseDto`

*Source:* `ru/wildberries/fintech/moneybox/impl/dashboard/questionsandanswers/data/GetFaqResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `piggyBank` | `List` |

### `GetMenuResponseDto`

*Source:* `ru/wildberries/fintech/transfersentrypoint/data/GetMenuResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `result` | `Result` |

### `GetMkkAddressSuggestionsResponseDto`

*Source:* `ru/wildberries/fintech/mkk/data/onboarding/address/GetMkkAddressSuggestionsResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `suggestions` | `List` |

### `GetOnboardingStateBottomSheetDto`

*Source:* `ru/wildberries/fintech/moneybox/impl/common/data/GetOnboardingStateBottomSheetDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `navigationText` | `String` |
| `b` | `title` | `String` |
| `c` | `subtitle` | `String` |
| `d` | `icon` | `GetOnboardingStateIconDto` |
| `e` | `buttons` | `List` |

### `GetOnboardingStateDto`

*Source:* `ru/wildberries/fintech/moneybox/impl/common/data/GetOnboardingStateDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `onboardingType` | `String` |
| `b` | `action` | `String` |
| `c` | `bottomSheet` | `GetOnboardingStateBottomSheetDto` |
| `d` | `screen` | `GetOnboardingStateScreenDto` |

### `GetOnboardingStateIconDto`

*Source:* `ru/wildberries/fintech/moneybox/impl/common/data/GetOnboardingStateIconDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `lightThemeUrl` | `String` |
| `b` | `darkThemeUrl` | `String` |

### `GetOnboardingStateScreenDto`

*Source:* `ru/wildberries/fintech/moneybox/impl/common/data/GetOnboardingStateScreenDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `navigationText` | `String` |
| `b` | `title` | `String` |
| `c` | `message` | `String` |
| `d` | `icon` | `GetOnboardingStateIconDto` |
| `e` | `buttons` | `List` |

### `GetOpsosOperatorForPhoneNumberDto`

*Source:* `ru/wildberries/fintech/transfer/common/data/GetOpsosOperatorForPhoneNumberDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `result` | `Result` |

### `GetOpsosOperatorsResponseDto`

*Source:* `ru/wildberries/fintech/transfer/common/data/GetOpsosOperatorsResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `result` | `Result` |

### `GetOpsosPaymentStatusDto`

*Source:* `ru/wildberries/fintech/transfer/common/data/GetOpsosPaymentStatusDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `result` | `Result` |

### `GetOpsosRecentRecipientsResponseDto`

*Source:* `ru/wildberries/fintech/transfer/common/data/GetOpsosRecentRecipientsResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `result` | `Result` |

### `GetPaymentStatusResponseDto`

*Source:* `ru/wildberries/fintech/transfer/patent/impl/patentdetails/data/dto/GetPaymentStatusResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `id` | `String` |
| `b` | `status` | `PatentPaymentStatusDto` |

### `GetPdlAddressSuggestionsResponseDto`

*Source:* `ru/wildberries/fintech/pdl/data/onboarding/address/GetPdlAddressSuggestionsResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `suggestions` | `List` |

### `GetPrimaryMarketOnboardingDocumentsDto`

*Source:* `ru/wildberries/fintech/primarymarket/impl/onboarding/documents/data/GetPrimaryMarketOnboardingDocumentsDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `screens` | `List` |

### `GetQuestionsResponseDto`

*Source:* `ru/wildberries/fintech/primarymarket/impl/settings/faq/data/GetQuestionsResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `title` | `String` |
| `b` | `questions` | `List` |

### `GetRatingResponseDto`

*Source:* `ru/wildberries/fintech/creditrating/common/data/GetRatingResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `status` | `String` |
| `b` | `nextPollAfterSec` | `Integer` |
| `c` | `rating` | `Rating` |
| `d` | `publicOfferLink` | `String` |

### `GetReceiverInfoResponseDto`

*Source:* `ru/wildberries/fintech/transfer/common/data/GetReceiverInfoResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `sbpDefaultBank` | `SbpDefaultBank` |
| `b` | `wbBank` | `WbBank` |
| `c` | `popularReceiverBanks` | `List` |

### `GetReferralPromoContentRequestDto`

*Source:* `ru/wildberries/fintech/referralprogram/common/data/GetReferralPromoContentRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `params` | `Params` |

### `GetShareLinkDto`

*Source:* `ru/wildberries/fintech/referralprogram/inviter/data/GetShareLinkDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `referenceLink` | `String` |
| `b` | `message` | `String` |
| `c` | `content` | `Content` |

### `GetShareLinkRequestDto`

*Source:* `ru/wildberries/fintech/referralprogram/inviter/data/GetShareLinkRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `deviceFingerprint` | `DeviceFingerprintExtendedDto` |
| `b` | `product` | `Product` |

### `GetSignProcessStatusResponseDto`

*Source:* `ru/wildberries/fintech/creditrating/signature/data/GetSignProcessStatusResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `status` | `String` |

### `GetStatementsResponseDto`

*Source:* `ru/wildberries/fintech/dfa/impl/settings/statement/data/GetStatementsResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `orderBlock` | `OrderBlockDto` |
| `b` | `readyBlock` | `ReadyBlockDto` |

### `GetSubscriptionsRequestDto`

*Source:* `ru/wildberries/fintech/transfer/GetSubscriptionsRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `code` | `String` |
| `b` | `message` | `String` |
| `c` | `requestId` | `String` |
| `d` | `subscriptions` | `List` |

### `GetWalletBanksResponseDto`

*Source:* `ru/wildberries/fintech/transfer/transfertarget/data/GetWalletBanksResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `banks` | `List` |

### `gj9`

*Source:* `defpackage/gj9.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `HashMap` |
| `b` | `b` | `gj9` |

### `GosuslugiCallbackDto`

*Source:* `ru/wildberries/securezone/enter/resetaccess/data/GosuslugiCallbackDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `error` | `Error` |
| `b` | `operationId` | `String` |

### `GosuslugiUpdateRequestDto`

*Source:* `ru/wildberries/fintech/account/gosuslugi/update/data/GosuslugiUpdateRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `challenge_id` | `String` |
| `b` | `challenge_type` | `String` |
| `c` | `update_values` | `List` |

### `GosuslugiUpdateResponseDto`

*Source:* `ru/wildberries/fintech/account/gosuslugi/update/data/GosuslugiUpdateResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `challenge_id` | `String` |
| `b` | `challenge_type` | `String` |
| `c` | `status` | `String` |
| `d` | `params` | `JsonObject` |

### `GraphBnplDto`

*Source:* `spay/sdk/data/dto/response/bnpl/GraphBnplDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `content` | `content` | `String` |
| `count` | `count` | `String` |
| `header` | `header` | `String` |
| `payments` | `payments` | `List<BnplPaymentDto>` |
| `text` | `text` | `String` |

### `Handshake`

*Source:* `okhttp3/Handshake.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `TlsVersion` |
| `b` | `b` | `CipherSuite` |
| `c` | `c` | `List` |
| `d` | `d` | `Lazy` |

### `Header`

*Source:* `ru/wildberries/insurances/individual/presentation/newpromo/screen/Header.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `TextOrResource` |
| `b` | `b` | `TextOrResource` |
| `c` | `c` | `String` |
| `d` | `d` | `ImageUrlOrDrawableResource` |
| `e` | `e` | `String` |

### `Headers`

*Source:* `okhttp3/Headers.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `String[]` |

### `HintsResponseDto`

*Source:* `ru/wildberries/fintech/core/tooltip/impl/data/dto/HintsResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `hints` | `List` |

### `HintStateRequestDto`

*Source:* `ru/wildberries/fintech/core/tooltip/impl/data/dto/HintStateRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `contentId` | `String` |
| `b` | `stateEvent` | `StateEvent` |
| `c` | `offerPlace` | `String` |
| `d` | `additionalData` | `String` |

### `History`

*Source:* `ru/wildberries/fintech/transfer/common/freerequisites/data/model/History.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `id` | `String` |

### `HmacGetEncryptedSigningKeyRequestDto`

*Source:* `ru/wildberries/securezone/hmac/data/HmacGetEncryptedSigningKeyRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `public_key` | `String` |

### `HmacGetEncryptedSigningKeyResponseDto`

*Source:* `ru/wildberries/securezone/hmac/data/HmacGetEncryptedSigningKeyResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `key_id` | `String` |
| `b` | `hmac_key` | `String` |

### `HowToBuyDfaBlock`

*Source:* `ru/wildberries/fintech/dfa/impl/common/data/HowToBuyDfaBlock.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `title` | `String` |
| `b` | `methods` | `List` |

### `HowToBuyPrimaryMarketBlock`

*Source:* `ru/wildberries/fintech/primarymarket/impl/common/data/HowToBuyPrimaryMarketBlock.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `title` | `String` |
| `b` | `methods` | `List` |

### `i10`

*Source:* `defpackage/i10.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `int` |
| `b` | `b` | `String[]` |
| `c` | `c` | `Object[]` |

### `Icon`

*Source:* `ru/wildberries/fintech/dfa/impl/common/data/Icon.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `lightThemeUrl` | `String` |
| `b` | `darkThemeUrl` | `String` |

### `ImageUrlOrDrawableResource`

*Source:* `ru/wildberries/insurances/api/utils/ImageUrlOrDrawableResource.java` - class

| Field | JSON | Type |
|---|---|---|
| - | - | - |

### `IndividualLoanSummaryResponse`

*Source:* `ru/wildberries/fintech/dbo/common/impl/data/model/IndividualLoanSummaryResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `total_loan_amount` | `PennyPrice` |
| `b` | `overdue_amount` | `PennyPrice` |
| `c` | `overdue_days` | `Integer` |
| `d` | `general_debt_loan` | `PennyPrice` |
| `e` | `next_payment_date` | `LocalDate` |
| `f` | `next_payment_amount` | `PennyPrice` |
| `g` | `planned_payment_paid_amount` | `PennyPrice` |
| `h` | `planned_payment_paid_date` | `LocalDate` |
| `i` | `overdue` | `Boolean` |
| `j` | `schedule_loan_id` | `String` |
| `k` | `timestamp` | `OffsetDateTime` |

### `InitiateGosuslugiUpdateRequestDto`

*Source:* `ru/wildberries/fintech/account/gosuslugi/update/data/InitiateGosuslugiUpdateRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `challenge_type` | `String` |
| `b` | `device_type_id` | `Integer` |
| `c` | `callback_uri` | `String` |
| `d` | `mac_address` | `String` |
| `e` | `android_data` | `Fingerprint.AndroidDataDto` |
| `f` | `mobile_data` | `Fingerprint.MobileDataDto` |
| `g` | `mobile_app_data` | `Fingerprint.MobileAppDataDto` |

### `InitiateGosuslugiUpdateResponseDto`

*Source:* `ru/wildberries/fintech/account/gosuslugi/update/data/InitiateGosuslugiUpdateResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `status` | `String` |
| `b` | `challenge_type` | `String` |
| `c` | `challenge_id` | `String` |
| `d` | `params` | `JsonObject` |

### `InitiatePaymentRequestDto`

*Source:* `ru/wildberries/walletpayqrcode/paymentscreen/data/InitiatePaymentRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `amount` | `PennyPrice` |
| `b` | `deviceFingerprint` | `DeviceFingerprintDto` |
| `c` | `qrcID` | `String` |
| `d` | `qrType` | `QrCodeType` |
| `e` | `seal` | `SealDTO` |
| `f` | `txID` | `String` |
| `g` | `userID` | `String` |
| `h` | `createSubscription` | `boolean` |

### `InitiatePaymentResponseDto`

*Source:* `ru/wildberries/walletpayqrcode/paymentscreen/data/InitiatePaymentResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `intTrxID` | `String` |
| `b` | `authCode` | `String` |

### `InsideWbBankTransactionByPhoneRequestDto`

*Source:* `ru/wildberries/fintech/transfer/confirmation/data/wbbank/InsideWbBankTransactionByPhoneRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `amount` | `PennyPrice` |
| `b` | `comment` | `String` |
| `c` | `deviceFingerprint` | `DeviceFingerprintDto` |
| `d` | `phoneReceiver` | `String` |
| `e` | `seal` | `CamelCaseSealDTO` |
| `f` | `transferType` | `String` |
| `g` | `txId` | `String` |
| `h` | `wbUserIdSender` | `String` |

### `InsideWbBankTransactionRequestDto`

*Source:* `ru/wildberries/fintech/transfer/confirmation/data/wbbank/InsideWbBankTransactionRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `txId` | `String` |
| `b` | `amount` | `PennyPrice` |
| `c` | `receiverBankId` | `String` |
| `d` | `receiverPhone` | `String` |
| `e` | `deviceFingerprint` | `DeviceFingerprintDto` |
| `f` | `seal` | `CamelCaseSealDTO` |
| `g` | `wbUserIdReceiver` | `String` |
| `h` | `wbUserIdSender` | `String` |
| `i` | `comment` | `String` |
| `j` | `transferType` | `String` |

### `InsideWbBankTransactionRequestOldDto`

*Source:* `ru/wildberries/fintech/transfer/confirmationold/data/wbbank/InsideWbBankTransactionRequestOldDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `txId` | `String` |
| `b` | `amount` | `PennyPrice` |
| `c` | `receiverBankId` | `String` |
| `d` | `receiverPhone` | `String` |
| `e` | `deviceFingerprint` | `DeviceFingerprintOldDto` |
| `f` | `seal` | `CamelCaseSealDTO` |
| `g` | `wbUserIdReceiver` | `String` |
| `h` | `wbUserIdSender` | `String` |
| `i` | `comment` | `String` |
| `j` | `transferType` | `String` |

### `InsideWbBankTransactionStatus`

*Source:* `ru/wildberries/fintech/transfer/confirmation/domain/wbbank/InsideWbBankTransactionStatus.java` - enum

| Field | JSON | Type |
|---|---|---|
| `Failed` | `Failed` | enum |
| `InProcess` | `InProcess` | enum |
| `Successful` | `Successful` | enum |

### `InsideWbBankTransactionStatusOld`

*Source:* `ru/wildberries/fintech/transfer/confirmationold/domain/wbbank/InsideWbBankTransactionStatusOld.java` - enum

| Field | JSON | Type |
|---|---|---|
| `Failed` | `Failed` | enum |
| `InProcess` | `InProcess` | enum |
| `NeedAccept` | `NeedAccept` | enum |
| `Successful` | `Successful` | enum |

### `InsideWbBankTransactionStatusResponseDto`

*Source:* `ru/wildberries/fintech/transfer/confirmation/data/wbbank/InsideWbBankTransactionStatusResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `status` | `InsideWbBankTransactionStatus` |

### `InsideWbBankTransactionStatusResponseOldDto`

*Source:* `ru/wildberries/fintech/transfer/confirmationold/data/wbbank/InsideWbBankTransactionStatusResponseOldDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `status` | `InsideWbBankTransactionStatusOld` |

### `InternalTransferRequestDto`

*Source:* `ru/wildberries/withdrawal/data/model/InternalTransferRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `txId` | `String` |
| `b` | `amount` | `PennyPrice` |
| `c` | `receiverBankId` | `String` |
| `d` | `receiverPhone` | `String` |
| `e` | `deviceFingerprint` | `DeviceFingerprintDto` |
| `f` | `seal` | `CamelCaseSealDTO` |
| `g` | `wbUserIdReceiver` | `String` |
| `h` | `wbUserIdSender` | `String` |
| `i` | `transferType` | `String` |

### `InternationalTransfersDigitalGamesResponseDto`

*Source:* `ru/wildberries/fintech/internationaltransfers/impl/nativepaydigitalservice/digitalservices/data/InternationalTransfersDigitalGamesResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `games` | `List` |

### `InternationalTransfersDigitalServicesResponseDto`

*Source:* `ru/wildberries/fintech/internationaltransfers/impl/nativepaydigitalservice/digitalservices/data/InternationalTransfersDigitalServicesResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `services` | `List` |

### `InternationalTransfersNativePayDigitalServiceCheckRequestDto`

*Source:* `ru/wildberries/fintech/internationaltransfers/impl/nativepaydigitalservice/nativepay/data/InternationalTransfersNativePayDigitalServiceCheckRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `scenarioId` | `String` |
| `b` | `idempotencyKey` | `String` |
| `c` | `login` | `String` |
| `d` | `amount` | `String` |
| `e` | `currencyId` | `String` |
| `f` | `variantId` | `String` |
| `g` | `details` | `Details` |

### `InternationalTransfersNativePayDigitalServiceCheckResponseDto`

*Source:* `ru/wildberries/fintech/internationaltransfers/impl/nativepaydigitalservice/nativepay/data/InternationalTransfersNativePayDigitalServiceCheckResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `isValid` | `boolean` |
| `b` | `payAmount` | `String` |
| `c` | `payCurrency` | `String` |
| `d` | `payCurrencySign` | `String` |
| `e` | `receiveAmounts` | `Map` |
| `f` | `commission` | `String` |
| `g` | `rateDate` | `String` |
| `h` | `expiresAt` | `String` |
| `i` | `errorCode` | `String` |

### `InternationalTransfersNativePayDigitalServiceConfirmationPayFingerprintDto`

*Source:* `ru/wildberries/fintech/internationaltransfers/impl/nativepaydigitalservice/confirmation/data/InternationalTransfersNativePayDigitalServiceConfirmationPayFingerprintDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `mobileData` | `MobileData` |
| `b` | `androidData` | `AndroidData` |

### `InternationalTransfersNativePayDigitalServiceConfirmationPayRequestDto`

*Source:* `ru/wildberries/fintech/internationaltransfers/impl/nativepaydigitalservice/confirmation/data/InternationalTransfersNativePayDigitalServiceConfirmationPayRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `account` | `String` |
| `b` | `accountNumber` | `String` |
| `c` | `amount` | `String` |
| `d` | `currencyId` | `String` |
| `e` | `payAmount` | `String` |
| `f` | `payCurrency` | `String` |
| `g` | `receiveAmounts` | `Map` |
| `h` | `idempotencyKey` | `String` |
| `i` | `scenarioId` | `String` |
| `j` | `variantId` | `String` |
| `k` | `seal` | `InternationalTransfersNativePayDigitalServiceConfirmationPaySealDto` |
| `l` | `signature` | `InternationalTransfersNativePayDigitalServiceConfirmationPaySignatureDto` |
| `m` | `details` | `Details` |

### `InternationalTransfersNativePayDigitalServiceConfirmationPayResponseDto`

*Source:* `ru/wildberries/fintech/internationaltransfers/impl/nativepaydigitalservice/confirmation/data/InternationalTransfersNativePayDigitalServiceConfirmationPayResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `status` | `Status` |
| `b` | `transactionId` | `String` |
| `c` | `statusMessage` | `String` |

### `InternationalTransfersNativePayDigitalServiceConfirmationPaySealDto`

*Source:* `ru/wildberries/fintech/internationaltransfers/impl/nativepaydigitalservice/confirmation/data/InternationalTransfersNativePayDigitalServiceConfirmationPaySealDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `device_id` | `String` |
| `b` | `session_id` | `String` |
| `c` | `user_id` | `String` |
| `d` | `user_shard_id` | `String` |
| `e` | `type` | `String` |
| `f` | `amount` | `String` |
| `g` | `currency` | `String` |
| `h` | `op_type` | `String` |
| `i` | `signature` | `String` |
| `j` | `signed_at` | `OffsetDateTime` |

### `InternationalTransfersNativePayDigitalServiceConfirmationPaySignatureDto`

*Source:* `ru/wildberries/fintech/internationaltransfers/impl/nativepaydigitalservice/confirmation/data/InternationalTransfersNativePayDigitalServiceConfirmationPaySignatureDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `signatureDate` | `OffsetDateTime` |
| `b` | `deviceType` | `String` |
| `c` | `applicationVersion` | `String` |
| `d` | `fingerprint` | `InternationalTransfersNativePayDigitalServiceConfirmationPayFingerprintDto` |

### `InternationalTransfersNativePayDigitalServiceResponseDto`

*Source:* `ru/wildberries/fintech/internationaltransfers/impl/nativepaydigitalservice/nativepay/data/InternationalTransfersNativePayDigitalServiceResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `serviceId` | `String` |
| `b` | `actionType` | `String` |
| `c` | `form` | `Form` |

### `InvestLimitsDto`

*Source:* `ru/wildberries/fintech/moneybox/impl/dashboard/data/InvestLimitsDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `minIncomeAmount` | `MinIncomeAmount` |
| `b` | `maxIncomeAmount` | `MaxIncomeAmount` |
| `c` | `incomeDocHtml` | `String` |

### `InvestStatusResponse`

*Source:* `ru/wildberries/fintech/invest/common/impl/data/InvestStatusResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `dfa` | `ProductAvailabilityResponse` |
| `b` | `piggyBank` | `ProductAvailabilityResponse` |

### `IssuerCountry`

*Source:* `ru/wildberries/fintech/internationaltransfers/multitransfer/impl/entercard/data/IssuerCountry.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `countryId` | `String` |
| `b` | `countryISO3` | `String` |
| `c` | `name` | `String` |
| `d` | `icon` | `String` |

### `l87`

*Source:* `defpackage/l87.java` - class

| Field | JSON | Type |
|---|---|---|
| - | - | - |

### `LastChallengeRequestDto`

*Source:* `ru/wildberries/fintech/account/onboarding/statusdata/impl/LastChallengeRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `challenge_type` | `String` |

### `LastChallengeResponseDto`

*Source:* `ru/wildberries/fintech/account/onboarding/statusdata/impl/LastChallengeResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `challenge_id` | `String` |
| `b` | `parent_challenge_id` | `String` |
| `c` | `parent_challenge_type` | `String` |

### `Lazy`

*Source:* `kotlin/Lazy.java` - interface

| Field | JSON | Type |
|---|---|---|
| - | - | - |

### `Limits`

*Source:* `ru/wildberries/fintech/dfa/impl/common/data/Limits.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `text` | `String` |
| `b` | `amount` | `Amount` |
| `c` | `details` | `Details` |

### `ListOfCardsRequestBody`

*Source:* `spay/sdk/domain/model/request/ListOfCardsRequestBody.java` - class

| Field | JSON | Type |
|---|---|---|
| `merchantLogin` | `merchantLogin` | `String` |
| `orderId` | `orderId` | `String` |
| `priorityCardOnly` | `priorityCardOnly` | `Boolean` |
| `sessionId` | `sessionId` | `String` |

### `ListOfCardsResponseBodyDto`

*Source:* `spay/sdk/data/dto/response/listOfCards/ListOfCardsResponseBodyDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `formInfoDto` | `formInfoDto` | `FormInfoDto` |
| `merchantInfoDto` | `merchantInfoDto` | `MerchantInfoDto` |
| `orderInfoDto` | `orderInfoDto` | `OrderInfoDto` |
| `paymentToolInfoDto` | `paymentToolInfoDto` | `PaymentToolInfoDto` |
| `promoInfoDto` | `promoInfoDto` | `PromoInfoDto` |
| `userInfoDto` | `userInfoDto` | `UserInfoDto` |

### `LoanAccruedInterestSumDto`

*Source:* `ru/wildberries/fintech/loan/management/common/data/LoanAccruedInterestSumDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `accruedInterestSum` | `PennyPrice` |

### `LoanComfortCancellationRequestDto`

*Source:* `ru/wildberries/fintech/loan/management/comfortdeclineguide/data/LoanComfortCancellationRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `loanId` | `String` |
| `b` | `requestId` | `String` |
| `c` | `serviceCode` | `String` |

### `LoanHolidaysCreateRequestDto`

*Source:* `ru/wildberries/fintech/loan/management/common/data/LoanHolidaysCreateRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `requestId` | `String` |
| `b` | `loanId` | `String` |
| `c` | `typeCode` | `String` |
| `d` | `operationType` | `String` |

### `LoanHolidaysResponseDto`

*Source:* `ru/wildberries/fintech/loan/management/common/data/LoanHolidaysResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `currentHoliday` | `LoanPaymentHolidayDto.CurrentHoliday` |

### `LoanNameRequest`

*Source:* `ru/wildberries/fintech/loan/management/rename/data/LoanNameRequest.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `custom_name` | `String` |

### `LoanNameResponse`

*Source:* `ru/wildberries/fintech/loan/management/rename/data/LoanNameResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `custom_name` | `String` |

### `LoanOnboardingApplicationErrorResponseDto`

*Source:* `ru/wildberries/fintech/onboarding/common/application/data/LoanOnboardingApplicationErrorResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `error_code` | `int` |
| `b` | `error_key` | `String` |
| `c` | `error_description` | `String` |
| `d` | `error_data` | `ErrorData` |
| `e` | `can_decline_application` | `Boolean` |

### `LoanOnboardingPostAnnuityPaymentRequestDto`

*Source:* `ru/wildberries/fintech/loan/onboarding/calculator/data/LoanOnboardingPostAnnuityPaymentRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `application_id` | `String` |
| `b` | `application_uuid` | `String` |
| `c` | `offer_id` | `String` |
| `d` | `sum_loan` | `PennyPrice` |

### `LoanOnboardingPostAnnuityPaymentResponseDto`

*Source:* `ru/wildberries/fintech/loan/onboarding/calculator/data/LoanOnboardingPostAnnuityPaymentResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `annuity_payments` | `List` |
| `b` | `min_amount` | `PennyPrice` |
| `c` | `max_amount` | `PennyPrice` |
| `d` | `range_psk` | `String` |

### `LoanOnboardingPostAnnuityPaymentV2RequestDto`

*Source:* `ru/wildberries/fintech/loan/onboarding/calculator/data/LoanOnboardingPostAnnuityPaymentV2RequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `application_id` | `String` |
| `b` | `sum_loan` | `PennyPrice` |

### `LoanOnboardingPostAnnuityPaymentV2ResponseDto`

*Source:* `ru/wildberries/fintech/loan/onboarding/calculator/data/LoanOnboardingPostAnnuityPaymentV2ResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `chips` | `List` |
| `b` | `min_amount` | `PennyPrice` |
| `c` | `max_amount` | `PennyPrice` |

### `LoanPaymentHolidayDto`

*Source:* `ru/wildberries/fintech/loan/management/common/data/LoanPaymentHolidayDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `creationAvailable` | `boolean` |
| `b` | `rejectReason` | `String` |
| `c` | `errorDescription` | `String` |
| `d` | `holidayPreview` | `HolidayPreview` |
| `e` | `currentHoliday` | `CurrentHoliday` |

### `LoanPaymentScheduleReportRequest`

*Source:* `ru/wildberries/fintech/loan/management/common/data/LoanPaymentScheduleReportRequest.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `reportType` | `String` |
| `b` | `reportFormat` | `String` |
| `c` | `customParams` | `JsonObject` |

### `LoanPaymentScheduleReportResponse`

*Source:* `ru/wildberries/fintech/loan/management/common/data/LoanPaymentScheduleReportResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `id` | `String` |
| `b` | `reportType` | `String` |
| `c` | `reportFormat` | `String` |
| `d` | `link` | `String` |

### `LoanPaymentScheduleResponseRawDto`

*Source:* `ru/wildberries/fintech/loan/management/common/data/LoanPaymentScheduleResponseRawDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `loanId` | `String` |
| `b` | `remainingPaymentsCount` | `int` |
| `c` | `remainingAmount` | `PennyPrice` |
| `d` | `currency` | `String` |
| `e` | `schedule` | `JsonArray` |
| `f` | `docDownInfo` | `JsonObject` |

### `LoanPaymentScheduleResponseRawV2Dto`

*Source:* `ru/wildberries/fintech/loan/management/common/data/LoanPaymentScheduleResponseRawV2Dto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `loanId` | `String` |
| `b` | `remainingPaymentsCount` | `int` |
| `c` | `remainingAmount` | `PennyPrice` |
| `d` | `currency` | `String` |
| `e` | `schedule` | `JsonArray` |
| `f` | `docDownInfo` | `JsonObject` |

### `LoanPaymentScheduleResponseV3Dto`

*Source:* `ru/wildberries/fintech/loan/management/common/data/LoanPaymentScheduleResponseV3Dto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `loanId` | `String` |
| `b` | `remainingPaymentsCount` | `int` |
| `c` | `remainingAmount` | `PennyPrice` |
| `d` | `currency` | `String` |
| `e` | `schedule` | `List` |

### `LoanSecurityDocumentsResponseDto`

*Source:* `ru/wildberries/fintech/loan/management/common/data/LoanSecurityDocumentsResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `loanId` | `String` |
| `b` | `loanApplicationId` | `String` |
| `c` | `loanNumber` | `String` |
| `d` | `docs` | `List` |

### `Location`

*Source:* `ru/wildberries/data/map/Location.java` - class

| Field | JSON | Type |
|---|---|---|
| `latitude` | `latitude` | `double` |
| `longitude` | `longitude` | `double` |

### `m87`

*Source:* `defpackage/m87.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `boolean` |
| `b` | `b` | `boolean` |

### `MainBlock`

*Source:* `ru/wildberries/fintech/dfa/impl/common/data/MainBlock.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `title` | `String` |
| `b` | `subtitle` | `String` |
| `c` | `icon` | `Icon` |
| `d` | `benefits` | `List` |
| `e` | `documents` | `List` |

### `MaxOutcomeAmountDto`

*Source:* `ru/wildberries/fintech/moneybox/impl/common/data/MaxOutcomeAmountDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `currencyCode` | `int` |
| `b` | `amountUnscaled` | `PennyPrice` |
| `c` | `scale` | `int` |

### `Me2MeBankDTO`

*Source:* `ru/wildberries/fintech/replenish/me2me/impl/data/Me2MeBankDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `id` | `String` |
| `b` | `name` | `String` |
| `c` | `nameRu` | `String` |
| `d` | `bic` | `String` |
| `e` | `image` | `String` |
| `f` | `package_name` | `String` |

### `Me2MeFrequentBanksDTO`

*Source:* `ru/wildberries/fintech/replenish/me2me/impl/data/Me2MeFrequentBanksDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `banks` | `List` |

### `Me2MeOperationRequestDTO`

*Source:* `ru/wildberries/fintech/replenish/me2me/impl/data/Me2MeOperationRequestDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `operationId` | `String` |
| `b` | `otp` | `String` |

### `Me2MeReplenishRequestDto`

*Source:* `ru/wildberries/fintech/replenish/me2me/impl/data/Me2MeReplenishRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `txId` | `String` |
| `b` | `amount` | `PennyPrice` |
| `c` | `paymentPurpose` | `String` |
| `d` | `senderBankId` | `String` |
| `e` | `seal` | `SealDTO` |
| `f` | `deviceFingerprint` | `DeviceFingerprintDto` |

### `Me2MeReplenishResponseDto`

*Source:* `ru/wildberries/fintech/replenish/me2me/impl/data/Me2MeReplenishResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `status` | `Me2MeReplenishStatus` |

### `Me2MeReplenishStatus`

*Source:* `ru/wildberries/fintech/replenish/me2me/impl/data/Me2MeReplenishStatus.java` - enum

| Field | JSON | Type |
|---|---|---|
| `STATUS_ABORTED` | `STATUS_ABORTED` | enum |
| `STATUS_COMPLETED` | `STATUS_COMPLETED` | enum |
| `STATUS_PROCESSING` | `STATUS_PROCESSING` | enum |
| `STATUS_UNKNOWN` | `STATUS_UNKNOWN` | enum |

### `MetaDto`

*Source:* `ru/wildberries/fintech/wbbanklogger/impl/data/model/MetaDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `platform` | `String` |
| `b` | `session_id` | `String` |
| `c` | `amount` | `String` |
| `d` | `currency` | `CurrencyDto` |
| `e` | `transfer_type` | `String` |
| `f` | `operation_id` | `String` |
| `g` | `error_code` | `String` |
| `h` | `document_id` | `String` |
| `i` | `document_type` | `String` |
| `j` | `signature_method` | `String` |
| `k` | `product_type` | `BankProductTypeDto` |
| `l` | `source_screen` | `String` |

### `MirCardReplenishLinkResponseDto`

*Source:* `ru/wildberries/fintech/replenish/card/impl/data/model/MirCardReplenishLinkResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `check_3ds_link` | `String` |
| `b` | `wait_payment_url` | `String` |

### `MirCardReplenishStatusDto`

*Source:* `ru/wildberries/fintech/replenish/card/impl/data/model/MirCardReplenishStatusDto.java` - enum

| Field | JSON | Type |
|---|---|---|
| `CREATED` | `CREATED` | enum |
| `FAILED` | `FAILED` | enum |
| `IN_PROGRESS` | `IN_PROGRESS` | enum |
| `SUCCEEDED` | `SUCCEEDED` | enum |

### `MirCardReplenishStatusResponseDto`

*Source:* `ru/wildberries/fintech/replenish/card/impl/data/model/MirCardReplenishStatusResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `status` | `MirCardReplenishStatusDto` |

### `MirLoyaltyActivationResultDto`

*Source:* `ru/wildberries/fintech/bankcard/mirloyalty/common/data/MirLoyaltyActivationResultDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `cardId` | `CardId` |
| `b` | `offerId` | `String` |
| `c` | `errorCode` | `String` |
| `d` | `status` | `String` |

### `MirLoyaltyActivationResultResponseDto`

*Source:* `ru/wildberries/fintech/bankcard/mirloyalty/common/data/MirLoyaltyActivationResultResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `data` | `MirLoyaltyActivationResultDto` |

### `MirLoyaltyAgreementsDataDto`

*Source:* `ru/wildberries/fintech/bankcard/mirloyalty/common/data/MirLoyaltyAgreementsDataDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `version` | `String` |
| `b` | `agreements` | `List` |

### `MirLoyaltyAgreementsResponseDto`

*Source:* `ru/wildberries/fintech/bankcard/mirloyalty/common/data/MirLoyaltyAgreementsResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `data` | `MirLoyaltyAgreementsDataDto` |

### `MkkCheckoutDocumentResponseDto`

*Source:* `ru/wildberries/fintech/mkk/data/documents/model/MkkCheckoutDocumentResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `doc_name` | `String` |
| `b` | `raw_title` | `String` |
| `c` | `created_at` | `String` |
| `d` | `url` | `String` |

### `MkkOnboardingStatusDto`

*Source:* `ru/wildberries/fintech/mkk/data/onboarding/status/model/MkkOnboardingStatusDto.java` - interface

| Field | JSON | Type |
|---|---|---|
| - | - | - |

### `MobileData`

*Source:* `ru/wildberries/wbpay/api/data/models/MobileData.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `bluetooth_mac` | `String` |
| `b` | `wifi_mac` | `String` |
| `c` | `device_model` | `String` |
| `d` | `device_name` | `String` |
| `e` | `device_id` | `String` |
| `f` | `iccid` | `String` |
| `g` | `imsi` | `String` |
| `h` | `imei` | `String` |
| `i` | `latitude` | `String` |
| `j` | `locale` | `String` |
| `k` | `longitude` | `String` |
| `l` | `os_name` | `String` |
| `m` | `os_version` | `String` |
| `n` | `screen_resolution` | `String` |
| `o` | `serial_number` | `String` |
| `p` | `time_zone` | `String` |

### `MobileDataDto`

*Source:* `ru/wildberries/fintech/wallet/status/api/data/model/MobileDataDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `bluetoothMac` | `String` |
| `b` | `deviceModel` | `String` |
| `c` | `deviceName` | `String` |
| `d` | `deviceId` | `String` |
| `e` | `iccid` | `String` |
| `f` | `imei` | `String` |
| `g` | `imsi` | `String` |
| `h` | `latitude` | `String` |
| `i` | `locale` | `String` |
| `j` | `longitude` | `String` |
| `k` | `macAddress` | `String` |
| `l` | `osName` | `String` |
| `m` | `osVersion` | `String` |
| `n` | `phoneNumber` | `String` |
| `o` | `screenResolution` | `String` |
| `p` | `serialNumber` | `String` |
| `q` | `timeZone` | `String` |
| `r` | `wifiMac` | `String` |
| `s` | `antifraudSessionId` | `String` |

### `MobileProductsResponse`

*Source:* `ru/wildberries/fintech/invest/common/impl/data/MobileProductsResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `primaryMarket` | `PrimaryMarketProductResponse` |
| `b` | `dfa` | `DfaProductResponse` |
| `c` | `piggyBank` | `MoneyboxProductResponse` |

### `Money2`

*Source:* `ru/wildberries/main/money/Money2.java` - class

| Field | JSON | Type |
|---|---|---|
| - | - | - |

### `MoneyboxAddressSuggestionsResponseDto`

*Source:* `ru/wildberries/fintech/moneybox/impl/onboarding/address/data/MoneyboxAddressSuggestionsResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `suggestions` | `List` |

### `MoneyboxBottomSheetResponse`

*Source:* `ru/wildberries/fintech/invest/common/impl/data/MoneyboxBottomSheetResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `navigationText` | `String` |
| `b` | `title` | `String` |
| `c` | `subtitle` | `String` |
| `d` | `icon` | `MoneyboxIconResponse` |
| `e` | `buttons` | `List` |

### `MoneyboxConfirmationOtpResponse`

*Source:* `ru/wildberries/fintech/moneybox/impl/common/data/MoneyboxConfirmationOtpResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `tx_id` | `String` |

### `MoneyboxForecastProfitResponse`

*Source:* `ru/wildberries/fintech/invest/common/impl/data/MoneyboxForecastProfitResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `description` | `String` |
| `b` | `amount` | `MoneyDto` |

### `MoneyboxIconResponse`

*Source:* `ru/wildberries/fintech/invest/common/impl/data/MoneyboxIconResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `lightThemeUrl` | `String` |
| `b` | `darkThemeUrl` | `String` |

### `MoneyboxOperationHistoryDetailsDto`

*Source:* `ru/wildberries/fintech/operationhistory/common/data/MoneyboxOperationHistoryDetailsDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `datetime` | `OffsetDateTime` |
| `b` | `amount` | `AmountDto` |
| `c` | `status` | `OperationStatus` |
| `d` | `tx_id` | `String` |
| `e` | `operationId` | `String` |
| `f` | `displayName` | `String` |
| `g` | `operationType` | `OperationType` |
| `h` | `account` | `String` |
| `i` | `bankInfo` | `BankInfoDto` |

### `MoneyboxOutcomeLimitsDto`

*Source:* `ru/wildberries/fintech/moneybox/impl/common/data/MoneyboxOutcomeLimitsDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `maxOutcomeAmount` | `MaxOutcomeAmountDto` |

### `MoneyboxProductResponse`

*Source:* `ru/wildberries/fintech/invest/common/impl/data/MoneyboxProductResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `title` | `String` |
| `b` | `onboardingStage` | `String` |
| `c` | `promoPercent` | `String` |
| `d` | `balance` | `MoneyDto` |
| `e` | `snackbarText` | `String` |
| `f` | `showTile` | `boolean` |
| `g` | `deeplink` | `String` |
| `h` | `textInCard` | `String` |
| `i` | `screen` | `MoneyboxScreenResponse` |
| `j` | `bottomSheet` | `MoneyboxBottomSheetResponse` |
| `k` | `profitInfo` | `MoneyboxProfitInfoResponse` |

### `MoneyboxProfitInfoDto`

*Source:* `ru/wildberries/fintech/moneybox/impl/common/data/MoneyboxProfitInfoDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `annualPercent` | `float` |
| `b` | `forecastProfit` | `ForecastProfit` |
| `c` | `allTimeProfit` | `Amount` |

### `MoneyboxProfitInfoResponse`

*Source:* `ru/wildberries/fintech/invest/common/impl/data/MoneyboxProfitInfoResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `annualPercent` | `Double` |
| `b` | `forecastProfit` | `MoneyboxForecastProfitResponse` |
| `c` | `yesterdayProfit` | `MoneyDto` |
| `d` | `allTimeProfit` | `MoneyDto` |

### `MoneyboxScreenResponse`

*Source:* `ru/wildberries/fintech/invest/common/impl/data/MoneyboxScreenResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `navigationText` | `String` |
| `b` | `title` | `String` |
| `c` | `message` | `String` |
| `d` | `buttons` | `List` |
| `e` | `icon` | `MoneyboxIconResponse` |

### `MoneyboxSetSuggestedAddressRequestDto`

*Source:* `ru/wildberries/fintech/moneybox/impl/onboarding/address/data/MoneyboxSetSuggestedAddressRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `addressSuggestion` | `MoneyboxAddressSuggestionsResponseDto.AddressSuggestion` |

### `MoneyboxWithdrawMethodsDto`

*Source:* `ru/wildberries/fintech/moneybox/impl/common/data/MoneyboxWithdrawMethodsDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `methods` | `List` |

### `MoneyDto`

*Source:* `ru/wildberries/fintech/transfer/patent/impl/patentdetails/data/dto/MoneyDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `amount` | `PennyPrice` |
| `b` | `currencyCode` | `String` |

### `MoneyRequestDto`

*Source:* `ru/wildberries/fintech/transfer/patent/impl/patentdetails/data/dto/MoneyRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `amount` | `String` |
| `b` | `currencyCode` | `String` |

### `MonthlyExpensesResponseDto`

*Source:* `ru/wildberries/fintech/dashboard/impl/data/expenses/MonthlyExpensesResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `data` | `Expenses` |

### `mq9`

*Source:* `defpackage/mq9.java` - class

| Field | JSON | Type |
|---|---|---|
| `d` | `d` | `zi3` |

### `MultitransferBankListDto`

*Source:* `ru/wildberries/fintech/internationaltransfers/multitransfer/impl/common/data/MultitransferBankListDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `items` | `List` |

### `MultitransferCardResolveRequestDto`

*Source:* `ru/wildberries/fintech/internationaltransfers/multitransfer/impl/entercard/data/MultitransferCardResolveRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `encryptedPan` | `String` |
| `b` | `keyId` | `String` |

### `MultitransferCardResolveResponseDto`

*Source:* `ru/wildberries/fintech/internationaltransfers/multitransfer/impl/entercard/data/MultitransferCardResolveResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `externalCardId` | `String` |

### `MultitransferCardValidateRequestDto`

*Source:* `ru/wildberries/fintech/internationaltransfers/multitransfer/impl/entercard/data/MultitransferCardValidateRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `directionId` | `String` |
| `b` | `countryId` | `String` |
| `c` | `cardPrefix` | `String` |

### `MultitransferCardValidateResponseDto`

*Source:* `ru/wildberries/fintech/internationaltransfers/multitransfer/impl/entercard/data/MultitransferCardValidateResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `status` | `CardStatus` |
| `b` | `cardPrefix` | `String` |
| `c` | `cardPaymentSystem` | `CardPaymentSystem` |
| `d` | `issuerCountry` | `IssuerCountry` |
| `e` | `availableCurrencies` | `List` |
| `f` | `reasonCode` | `UnavailableReasonCode` |

### `MultitransferDirectionInfoDto`

*Source:* `ru/wildberries/fintech/internationaltransfers/multitransfer/impl/common/data/MultitransferDirectionInfoDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `directionId` | `String` |
| `b` | `operationType` | `OperationTypeDto` |
| `c` | `enterRecipientData` | `EnterRecipientData` |

### `MultitransferEnterAmountCommissionRequestDto`

*Source:* `ru/wildberries/fintech/internationaltransfers/multitransfer/impl/enteramount/data/MultitransferEnterAmountCommissionRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `amount` | `String` |
| `b` | `amountType` | `AmountType` |
| `c` | `currencyId` | `String` |
| `d` | `paymentSystemId` | `String` |
| `e` | `directionId` | `String` |
| `f` | `data` | `List` |
| `g` | `bankId` | `String` |

### `MultitransferEnterAmountCommissionResponseDto`

*Source:* `ru/wildberries/fintech/internationaltransfers/multitransfer/impl/enteramount/data/MultitransferEnterAmountCommissionResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `commissionId` | `String` |
| `b` | `commission` | `BigDecimal` |
| `c` | `currencyId` | `String` |
| `d` | `paySumTotal` | `BigDecimal` |
| `e` | `withdrawSum` | `BigDecimal` |
| `f` | `rate` | `String` |
| `g` | `paymentSystemId` | `String` |
| `h` | `routeId` | `String` |

### `MultitransferExecuteRequestDto`

*Source:* `ru/wildberries/fintech/internationaltransfers/multitransfer/impl/createtransfer/data/MultitransferExecuteRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `transferId` | `String` |
| `b` | `seal` | `MultitransferExecuteRequestSealDto` |
| `c` | `signature` | `MultitransferSignatureDto` |

### `MultitransferExecuteRequestSealDto`

*Source:* `ru/wildberries/fintech/internationaltransfers/multitransfer/impl/createtransfer/data/MultitransferExecuteRequestSealDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `device_id` | `String` |
| `b` | `session_id` | `String` |
| `c` | `user_id` | `String` |
| `d` | `user_shard_id` | `String` |
| `e` | `signed_at` | `OffsetDateTime` |
| `f` | `signature` | `String` |
| `g` | `type` | `String` |
| `h` | `amount` | `String` |
| `i` | `currency` | `String` |
| `j` | `op_type` | `String` |

### `MultitransferExecuteResponse`

*Source:* `ru/wildberries/fintech/internationaltransfers/multitransfer/impl/createtransfer/data/MultitransferExecuteResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `directionId` | `String` |
| `b` | `currencyId` | `String` |
| `c` | `info` | `Info` |
| `d` | `status` | `String` |
| `e` | `commission` | `BigDecimal` |
| `f` | `withdrawSum` | `BigDecimal` |
| `g` | `paySumTotal` | `BigDecimal` |
| `h` | `rate` | `String` |
| `i` | `transferId` | `String` |

### `MultitransferFingerprintDto`

*Source:* `ru/wildberries/fintech/internationaltransfers/multitransfer/impl/createtransfer/data/MultitransferFingerprintDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `mobileData` | `MobileData` |
| `b` | `androidData` | `AndroidData` |

### `MultitransferPublicKeyDto`

*Source:* `ru/wildberries/fintech/internationaltransfers/multitransfer/impl/entercard/data/MultitransferPublicKeyDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `publicKey` | `String` |
| `b` | `keyId` | `String` |

### `MultitransferRecentsResponseDto`

*Source:* `ru/wildberries/fintech/internationaltransfers/multitransfer/impl/recents/data/MultitransferRecentsResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `items` | `List` |

### `MultitransferSignatureDto`

*Source:* `ru/wildberries/fintech/internationaltransfers/multitransfer/impl/createtransfer/data/MultitransferSignatureDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `deviceType` | `String` |
| `b` | `applicationVersion` | `String` |
| `c` | `fingerprint` | `MultitransferFingerprintDto` |

### `MultitransferTransferRequestDto`

*Source:* `ru/wildberries/fintech/internationaltransfers/multitransfer/impl/createtransfer/data/MultitransferTransferRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `seal` | `MultitransferTransferRequestSeal` |
| `b` | `signature` | `MultitransferSignatureDto` |
| `c` | `directionId` | `String` |
| `d` | `operationType` | `OperationTypeDto` |
| `e` | `data` | `List` |
| `f` | `currencyId` | `String` |
| `g` | `amount` | `String` |
| `h` | `amountType` | `String` |
| `i` | `idempotencyKey` | `String` |
| `j` | `paymentSystemId` | `String` |
| `k` | `accountNumber` | `String` |
| `l` | `commissionId` | `String` |
| `m` | `routeId` | `String` |

### `MultitransferTransferRequestSeal`

*Source:* `ru/wildberries/fintech/internationaltransfers/multitransfer/impl/createtransfer/data/MultitransferTransferRequestSeal.java` - interface

| Field | JSON | Type |
|---|---|---|
| - | - | - |

### `MultitransferTransferResponse`

*Source:* `ru/wildberries/fintech/internationaltransfers/multitransfer/impl/createtransfer/data/MultitransferTransferResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `amount` | `PennyPrice` |
| `b` | `amountType` | `String` |
| `c` | `currencyId` | `String` |
| `d` | `directionId` | `String` |
| `e` | `paySumTotal` | `BigDecimal` |
| `f` | `withdrawSum` | `BigDecimal` |
| `g` | `rate` | `String` |
| `h` | `commission` | `BigDecimal` |
| `i` | `status` | `MultitransferTransferStatus` |
| `j` | `summary` | `Summary` |
| `k` | `transferId` | `String` |
| `l` | `transferNumber` | `String` |

### `MultitransferTransferStatus`

*Source:* `ru/wildberries/fintech/internationaltransfers/multitransfer/impl/createtransfer/data/MultitransferTransferStatus.java` - enum

| Field | JSON | Type |
|---|---|---|
| `Approved` | `Approved` | enum |
| `Confirmed` | `Confirmed` | enum |
| `Created` | `Created` | enum |
| `Error` | `Error` | enum |
| `Rejected` | `Rejected` | enum |

### `NewCalcRequestDto`

*Source:* `ru/wildberries/fintech/loan/management/common/data/NewCalcRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `earlyPaySum` | `PennyPrice` |
| `b` | `requestType` | `Type` |

### `NewCalcResponseDto`

*Source:* `ru/wildberries/fintech/loan/management/common/data/NewCalcResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `loanId` | `String` |
| `b` | `requestType` | `String` |
| `c` | `annuity` | `PennyPrice` |
| `d` | `debtLoan` | `PennyPrice` |
| `e` | `remainingPayments` | `int` |
| `f` | `dateEnd` | `LocalDate` |

### `NotificationCountDto`

*Source:* `ru/wildberries/fintech/paidnotifications/impl/data/dto/NotificationCountDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `count` | `Integer` |

### `NotificationsDetailsDto`

*Source:* `ru/wildberries/fintech/paidnotifications/impl/data/dto/NotificationsDetailsDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `notifications` | `List` |
| `b` | `nextCursorToken` | `String` |

### `nq9`

*Source:* `defpackage/nq9.java` - class

| Field | JSON | Type |
|---|---|---|
| `d` | `d` | `zi3` |

### `Offer`

*Source:* `ru/wildberries/fintech/dfa/impl/common/data/Offer.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `assetId` | `String` |
| `b` | `title` | `String` |
| `c` | `period` | `String` |
| `d` | `price` | `String` |
| `e` | `profit` | `String` |
| `f` | `icon` | `Icon` |
| `g` | `sortOrder` | `int` |

### `OffersBlock`

*Source:* `ru/wildberries/fintech/dfa/impl/common/data/OffersBlock.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `title` | `String` |
| `b` | `offers` | `List` |

### `OffersPromoRequestDto`

*Source:* `ru/wildberries/fintech/offer/core/data/OffersPromoRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `offerPlaces` | `List` |
| `b` | `params` | `Params` |

### `OffersPromoResponseDto`

*Source:* `ru/wildberries/fintech/offer/core/data/OffersPromoResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `config` | `OffersConfigDto` |
| `b` | `offers` | `Map` |

### `OffersPromoStateRequestDto`

*Source:* `ru/wildberries/fintech/offer/core/data/OffersPromoStateRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `contentId` | `String` |
| `b` | `stateEvent` | `StateEvent` |
| `c` | `offerPlace` | `String` |
| `d` | `additionalData` | `String` |

### `om1`

*Source:* `defpackage/om1.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `String[]` |
| `b` | `b` | `Reader` |
| `c` | `c` | `char[]` |
| `d` | `d` | `int` |
| `e` | `e` | `int` |
| `f` | `f` | `int` |
| `g` | `g` | `int` |
| `h` | `h` | `int` |
| `i` | `i` | `boolean` |
| `j` | `j` | `ArrayList` |
| `k` | `k` | `int` |
| `l` | `l` | `String` |
| `m` | `m` | `int` |

### `OnboardingAddressManualErrorDto`

*Source:* `ru/wildberries/fintech/onboarding/common/address/common/data/OnboardingAddressManualErrorDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `postal_code` | `String` |
| `b` | `region` | `String` |
| `c` | `city` | `String` |
| `d` | `street` | `String` |
| `e` | `house` | `String` |
| `f` | `block` | `String` |
| `g` | `flat` | `String` |
| `h` | `message` | `String` |

### `OnboardingAddressManualRequestDto`

*Source:* `ru/wildberries/fintech/onboarding/common/address/manual/data/OnboardingAddressManualRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `application_id` | `String` |
| `b` | `address` | `Address` |

### `OnboardingAddressManualResponseDto`

*Source:* `ru/wildberries/fintech/onboarding/common/address/manual/data/OnboardingAddressManualResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `valid` | `boolean` |
| `b` | `errors` | `OnboardingAddressManualErrorDto` |

### `OnboardingApplicationMetaDataDto`

*Source:* `ru/wildberries/fintech/onboarding/common/application/data/OnboardingApplicationMetaDataDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `geolocation` | `Geolocation` |
| `b` | `device_fingerprint` | `DeviceFingerprintExtendedDto` |
| `c` | `channel` | `String` |
| `d` | `entry_point` | `String` |
| `e` | `entry_date` | `String` |

### `OnboardingApplicationPostApplicationCancelRequestDto`

*Source:* `ru/wildberries/fintech/onboarding/common/application/data/OnboardingApplicationPostApplicationCancelRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `application_id` | `String` |

### `OnboardingApplicationPostApplicationLastRequestDto`

*Source:* `ru/wildberries/fintech/onboarding/common/application/data/OnboardingApplicationPostApplicationLastRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `product_name` | `String` |

### `OnboardingApplicationPostApplicationStatusRequestDto`

*Source:* `ru/wildberries/fintech/onboarding/common/application/data/OnboardingApplicationPostApplicationStatusRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `application_id` | `String` |

### `OnboardingApplicationPostCreateApplicationWithMetaDataRequestDto`

*Source:* `ru/wildberries/fintech/onboarding/common/application/data/OnboardingApplicationPostCreateApplicationWithMetaDataRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `product_name` | `String` |
| `b` | `offer` | `Offer` |
| `c` | `meta_data` | `OnboardingApplicationMetaDataDto` |
| `d` | `params` | `Params` |

### `OnboardingApplicationPostUpdateApplicationWithMetaDataRequestDto`

*Source:* `ru/wildberries/fintech/onboarding/common/application/data/OnboardingApplicationPostUpdateApplicationWithMetaDataRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `application_id` | `String` |
| `b` | `client_state` | `String` |
| `c` | `update_values` | `JsonObject` |
| `d` | `meta_data` | `OnboardingApplicationMetaDataDto` |

### `OnboardingGetSignProcessStatusResponseDto`

*Source:* `ru/wildberries/fintech/onboarding/common/signdocuments/data/OnboardingGetSignProcessStatusResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `status` | `String` |

### `OnboardingGetStartSignProcessResponseDto`

*Source:* `ru/wildberries/fintech/onboarding/common/signdocuments/data/OnboardingGetStartSignProcessResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `status` | `String` |
| `b` | `operationType` | `String` |
| `c` | `documents` | `List` |
| `d` | `agreements` | `List` |

### `OnboardingHeaders`

*Source:* `ru/wildberries/fintech/mkk/data/onboarding/common/OnboardingHeaders.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `deviceModel` | `String` |
| `b` | `deviceName` | `String` |
| `c` | `deviceId` | `String` |
| `d` | `latitude` | `String` |
| `e` | `locale` | `String` |
| `f` | `osName` | `String` |
| `g` | `osVersion` | `String` |
| `h` | `phoneNumber` | `String` |
| `i` | `screenResolution` | `String` |
| `j` | `timeZone` | `String` |
| `k` | `antifraudSessionId` | `String` |

### `OnboardingMeta`

*Source:* `ru/wildberries/fintech/mkk/data/onboarding/common/OnboardingMeta.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `headers` | `OnboardingHeaders` |
| `b` | `wbAuid` | `String` |
| `c` | `currency_id` | `String` |
| `d` | `available_limit` | `String` |

### `OnboardingPostAddressSuggestRequestDto`

*Source:* `ru/wildberries/fintech/onboarding/common/address/search/data/OnboardingPostAddressSuggestRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `query` | `String` |
| `b` | `count` | `int` |
| `c` | `division` | `String` |
| `d` | `from_bound` | `Bound` |
| `e` | `to_bound` | `Bound` |
| `f` | `language` | `String` |

### `OnboardingPostAddressSuggestResponseDto`

*Source:* `ru/wildberries/fintech/onboarding/common/address/search/data/OnboardingPostAddressSuggestResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `suggestions` | `List` |

### `OnboardingPostGosuslugiAuthRequest`

*Source:* `ru/wildberries/fintech/onboarding/common/gosuslugi/data/OnboardingPostGosuslugiAuthRequest.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `applicationId` | `String` |
| `b` | `operationId` | `String` |
| `c` | `identifications` | `List` |
| `d` | `redirectUrl` | `String` |
| `e` | `userId` | `String` |

### `OnboardingPostGosuslugiAuthResponse`

*Source:* `ru/wildberries/fintech/onboarding/common/gosuslugi/data/OnboardingPostGosuslugiAuthResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `url` | `String` |
| `b` | `state` | `String` |

### `OnboardingPostGosuslugiCallbackRequest`

*Source:* `ru/wildberries/fintech/onboarding/common/gosuslugi/data/OnboardingPostGosuslugiCallbackRequest.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `state` | `String` |
| `b` | `code` | `String` |
| `c` | `error` | `String` |
| `d` | `errorDescription` | `String` |

### `OnboardingPostGosuslugiRedirectUrlRequest`

*Source:* `ru/wildberries/fintech/onboarding/common/gosuslugi/data/OnboardingPostGosuslugiRedirectUrlRequest.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `operationId` | `String` |
| `b` | `identifications` | `List` |
| `c` | `redirectUrl` | `String` |
| `d` | `userId` | `String` |
| `e` | `initiator` | `String` |

### `OnboardingPostSearchOrganizationRequestDto`

*Source:* `ru/wildberries/fintech/onboarding/common/organization/searchorganization/data/OnboardingPostSearchOrganizationRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `query` | `String` |
| `b` | `count` | `int` |

### `OnboardingPostSearchOrganizationResponseDto`

*Source:* `ru/wildberries/fintech/onboarding/common/organization/searchorganization/data/OnboardingPostSearchOrganizationResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `suggestions` | `List` |

### `OnboardingPostVerifyOtpRequestDto`

*Source:* `ru/wildberries/fintech/onboarding/common/signdocuments/data/OnboardingPostVerifyOtpRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `otpId` | `String` |
| `b` | `otpDate` | `long` |

### `OnboardingPostVerifySignedDocumentsRequestDto`

*Source:* `ru/wildberries/fintech/onboarding/common/signdocuments/data/OnboardingPostVerifySignedDocumentsRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `processId` | `String` |
| `b` | `signDate` | `long` |
| `c` | `signLogParams` | `SignLogParams` |
| `d` | `agreements` | `List` |
| `e` | `documents` | `List` |

### `OnboardingStateDTO`

*Source:* `ru/wildberries/fintech/dfa/impl/common/data/OnboardingStateDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `stage` | `String` |
| `b` | `title` | `String` |
| `c` | `waitingForEmailConfirmationData` | `WaitingForEmailConfirmationData` |
| `d` | `subtitle` | `String` |
| `e` | `icon` | `Icon` |

### `OperationDetailsDto`

*Source:* `ru/wildberries/fintech/dfa/impl/operationhistory/details/data/OperationDetailsDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `operationId` | `String` |
| `b` | `operationDate` | `OffsetDateTime` |
| `c` | `title` | `String` |
| `d` | `icon` | `Icon` |
| `e` | `amount` | `Amount` |
| `f` | `details` | `List` |

### `OperationHistoryBalanceAggregatesDto`

*Source:* `ru/wildberries/fintech/operationhistory/operationshistory/v3/data/OperationHistoryBalanceAggregatesDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `buckets` | `List` |
| `b` | `next` | `OffsetDateTime` |

### `OperationHistoryBalanceAggregatesRequestDto`

*Source:* `ru/wildberries/fintech/operationhistory/operationshistory/v3/data/OperationHistoryBalanceAggregatesRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `entryPoint` | `String` |
| `b` | `next` | `OffsetDateTime` |
| `c` | `filters` | `List` |

### `OperationHistoryDetailsDto`

*Source:* `ru/wildberries/fintech/operationshistory/impl/data/models/OperationHistoryDetailsDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `dt` | `String` |
| `b` | `operationDt` | `String` |
| `c` | `userId` | `String` |
| `d` | `type_operation` | `String` |
| `e` | `opType` | `Integer` |
| `f` | `txId` | `String` |
| `g` | `amount` | `PennyPrice` |
| `h` | `accountNumber` | `String` |
| `i` | `brandName` | `String` |
| `j` | `legalEntityName` | `String` |
| `k` | `bankName` | `String` |
| `l` | `receiverBankName` | `String` |
| `m` | `senderBankName` | `String` |
| `n` | `paymentPurpose` | `String` |
| `o` | `trxId` | `String` |
| `p` | `meta` | `String` |
| `q` | `receiverPhone` | `String` |
| `r` | `senderPhone` | `String` |
| `s` | `fioShort` | `String` |

### `OperationHistoryDto`

*Source:* `ru/wildberries/fintech/dfa/impl/operationhistory/list/data/OperationHistoryDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `title` | `String` |
| `b` | `operations` | `List` |
| `c` | `nextPageToken` | `String` |

### `OperationHistoryFiltersDto`

*Source:* `ru/wildberries/fintech/operationhistory/operationshistory/v3/data/OperationHistoryFiltersDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `filters` | `List` |

### `OperationsResponseDto`

*Source:* `ru/wildberries/fintech/operationhistory/common/data/OperationsResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `operations` | `List` |
| `b` | `next` | `String` |

### `OperationStatus`

*Source:* `ru/wildberries/fintech/acceptor/domain/operations/OperationStatus.java` - enum

| Field | JSON | Type |
|---|---|---|
| `Cancelled` | `Cancelled` | enum |
| `Completed` | `Completed` | enum |
| `Confirmed` | `Confirmed` | enum |
| `Expired` | `Expired` | enum |
| `Rejected` | `Rejected` | enum |
| `WaitDecision` | `WaitDecision` | enum |

### `OperationType`

*Source:* `ru/wildberries/fintech/moneybox/impl/common/presentation/OperationType.java` - enum

| Field | JSON | Type |
|---|---|---|
| `REPLENISHMENT` | `REPLENISHMENT` | enum |
| `WITHDRAWAL` | `WITHDRAWAL` | enum |

### `OperationTypeDto`

*Source:* `ru/wildberries/fintech/internationaltransfers/multitransfer/impl/common/data/OperationTypeDto.java` - enum

| Field | JSON | Type |
|---|---|---|
| `Account` | `Account` | enum |
| `Card` | `Card` | enum |
| `Cash` | `Cash` | enum |
| `IBan` | `IBan` | enum |
| `Mobile` | `Mobile` | enum |
| `Wallet` | `Wallet` | enum |
| `WalletMobileNumber` | `WalletMobileNumber` | enum |

### `oq9`

*Source:* `defpackage/oq9.java` - class

| Field | JSON | Type |
|---|---|---|
| `d` | `d` | `zi3` |
| `e` | `e` | `String` |
| `f` | `f` | `zi3` |
| `g` | `g` | `zi3` |
| `h` | `h` | `boolean` |

### `OrderAccountStatementRequestDto`

*Source:* `ru/wildberries/fintech/dfa/impl/settings/statement/data/OrderAccountStatementRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `startDate` | `String` |
| `b` | `endDate` | `String` |

### `OrderBlockDto`

*Source:* `ru/wildberries/fintech/dfa/impl/settings/statement/data/OrderBlockDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `title` | `String` |
| `b` | `accountStatement` | `AccountStatementDto` |
| `c` | `orderButtonText` | `String` |

### `OsagoApplicationDto`

*Source:* `ru/wildberries/insurances/auto/osago/v2/auto/application/data/model/OsagoApplicationDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `id` | `String` |
| `b` | `policyStartDate` | `String` |
| `c` | `unlimitedDrivers` | `Boolean` |
| `d` | `vehicle` | `OsagoVehicleDto` |
| `e` | `insurer` | `OsagoInsurerDto` |
| `f` | `owner` | `OsagoOwnerDto` |
| `g` | `drivers` | `List` |

### `OsagoApplicationResponseDto`

*Source:* `ru/wildberries/insurances/auto/osago/v2/auto/application/data/model/OsagoApplicationResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `application` | `OsagoApplicationDto` |

### `OsagoCreateApplicationRequestDto`

*Source:* `ru/wildberries/insurances/auto/osago/v2/auto/application/data/model/OsagoCreateApplicationRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `licensePlate` | `String` |

### `OsagoInsurerDto`

*Source:* `ru/wildberries/insurances/auto/osago/v2/auto/application/data/model/OsagoInsurerDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `id` | `String` |
| `b` | `lastName` | `String` |
| `c` | `firstName` | `String` |
| `d` | `middleName` | `String` |
| `e` | `birthDate` | `String` |
| `f` | `phone` | `String` |
| `g` | `email` | `String` |
| `h` | `passportSeries` | `String` |
| `i` | `passportNumber` | `String` |
| `j` | `passportIssueDate` | `String` |
| `k` | `registrationAddress` | `String` |

### `OsagoOfferDetailsDto`

*Source:* `ru/wildberries/insurances/auto/osago/v2/auto/application/data/model/OsagoOfferDetailsDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `id` | `String` |
| `b` | `status` | `String` |
| `c` | `price` | `Double` |
| `d` | `dateActionBegin` | `String` |
| `e` | `dateActionEnd` | `String` |
| `f` | `paymentUrl` | `String` |
| `g` | `insurer` | `OsagoOfferPersonInfoDto` |
| `h` | `owner` | `OsagoOfferPersonInfoDto` |
| `i` | `vehicle` | `OsagoOfferVehicleInfoDto` |
| `j` | `drivers` | `List` |

### `OsagoOfferPersonInfoDto`

*Source:* `ru/wildberries/insurances/auto/osago/v2/auto/application/data/model/OsagoOfferPersonInfoDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `lastName` | `String` |
| `b` | `firstName` | `String` |
| `c` | `middleName` | `String` |

### `OsagoOffersResponseDto`

*Source:* `ru/wildberries/insurances/auto/osago/v2/auto/application/data/model/OsagoOffersResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `status` | `String` |
| `b` | `data` | `List` |

### `OsagoOfferVehicleInfoDto`

*Source:* `ru/wildberries/insurances/auto/osago/v2/auto/application/data/model/OsagoOfferVehicleInfoDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `markName` | `String` |
| `b` | `modelName` | `String` |

### `OsagoOwnerDto`

*Source:* `ru/wildberries/insurances/auto/osago/v2/auto/application/data/model/OsagoOwnerDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `id` | `String` |
| `b` | `lastName` | `String` |
| `c` | `firstName` | `String` |
| `d` | `middleName` | `String` |
| `e` | `birthDate` | `String` |
| `f` | `isInsurer` | `Boolean` |
| `g` | `passportSeries` | `String` |
| `h` | `passportNumber` | `String` |
| `i` | `passportIssueDate` | `String` |
| `j` | `registrationAddress` | `String` |

### `OsagoVehicleDto`

*Source:* `ru/wildberries/insurances/auto/osago/v2/auto/application/data/model/OsagoVehicleDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `id` | `String` |
| `b` | `licensePlate` | `String` |
| `c` | `year` | `Integer` |
| `d` | `power` | `Integer` |
| `e` | `vin` | `String` |
| `f` | `bodyNumber` | `String` |
| `g` | `chassisNumber` | `String` |
| `h` | `stsSeries` | `String` |
| `i` | `stsNumber` | `String` |
| `j` | `stsIssueDate` | `String` |
| `k` | `ptsSeries` | `String` |
| `l` | `ptsNumber` | `String` |
| `m` | `ptsIssueDate` | `String` |
| `n` | `eptsNumber` | `String` |
| `o` | `eptsIssueDate` | `String` |
| `p` | `markId` | `Integer` |
| `q` | `markName` | `String` |
| `r` | `modelId` | `Integer` |
| `s` | `modelName` | `String` |
| `t` | `category` | `String` |

### `Params`

*Source:* `ru/wildberries/fintech/wallet/limits/impl/domain/Params.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `User` |
| `b` | `b` | `WalletFunctionalityAvailability` |
| `c` | `c` | `WalletLimits` |

### `ParticipationStatus`

*Source:* `ru/wildberries/fintech/bankcard/promotion/campaign/data/ParticipationStatus.java` - enum

| Field | JSON | Type |
|---|---|---|
| `NOT_PARTICIPATING` | `NOT_PARTICIPATING` | enum |
| `PARTICIPATING` | `PARTICIPATING` | enum |

### `PartsGraphBnplDto`

*Source:* `spay/sdk/data/dto/response/bnpl/PartsGraphBnplDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `content` | `content` | `String` |
| `count` | `count` | `String` |
| `header` | `header` | `String` |
| `singleProductSixPart` | `singleProductSixPart` | `List<SixPartPayDto>` |
| `text` | `text` | `String` |

### `PartsPaymentPlanBnplResponseBodyDto`

*Source:* `spay/sdk/data/dto/response/PartsPaymentPlanBnplResponseBodyDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `buttonBnpl` | `buttonBnpl` | `ButtonBnplPartsDto` |
| `graphBnpl` | `graphBnpl` | `PartsGraphBnplDto` |
| `isBnplEnabled` | `isBnplEnabled` | `Boolean` |
| `offerText` | `offerText` | `String` |
| `offerUrl` | `offerUrl` | `String` |

### `PatentPaymentStatusDto`

*Source:* `ru/wildberries/fintech/transfer/patent/impl/confirmation/data/PatentPaymentStatusDto.java` - enum

| Field | JSON | Type |
|---|---|---|
| `CANCELED` | `CANCELED` | enum |
| `ERROR` | `ERROR` | enum |
| `EXECUTED` | `EXECUTED` | enum |
| `PROCESSING` | `PROCESSING` | enum |
| `REFUSED` | `REFUSED` | enum |

### `PayBindingRequestBody`

*Source:* `spay/sdk/domain/model/request/PayBindingRequestBody.java` - class

| Field | JSON | Type |
|---|---|---|
| `sessionId` | `sessionId` | `String` |

### `PayBindingResponseBodyDto`

*Source:* `spay/sdk/data/dto/response/binding/PayBindingResponseBodyDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `formUrl` | `formUrl` | `String` |
| `result` | `result` | `String` |

### `PayeeDto`

*Source:* `ru/wildberries/fintech/transfer/uin/data/model/PayeeDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `accountNumber` | `String` |
| `b` | `bic` | `String` |
| `c` | `inn` | `String` |
| `d` | `kbk` | `String` |
| `e` | `kpp` | `String` |
| `f` | `oktmo` | `String` |
| `g` | `name` | `String` |
| `h` | `shortName` | `String` |
| `i` | `bankCorrAccount` | `String` |

### `PayerDto`

*Source:* `ru/wildberries/fintech/transfer/uin/data/model/PayerDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `name` | `String` |
| `b` | `inn` | `String` |
| `c` | `docId` | `String` |

### `PaymentBnplPlanRequestBody`

*Source:* `spay/sdk/domain/model/request/PaymentBnplPlanRequestBody.java` - class

| Field | JSON | Type |
|---|---|---|
| `merchantLogin` | `merchantLogin` | `String` |
| `orderId` | `orderId` | `String` |
| `sessionId` | `sessionId` | `String` |

### `PaymentDto`

*Source:* `ru/wildberries/fintech/transfer/uin/data/model/PaymentDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `paySum` | `MoneyDto` |
| `b` | `discount` | `DiscountDto` |
| `c` | `paymentPeriod` | `PaymentPeriodDto` |

### `PaymentOrderRequestBody`

*Source:* `spay/sdk/domain/model/request/PaymentOrderRequestBody.java` - class

| Field | JSON | Type |
|---|---|---|
| `bindingNotNeeded` | `bindingNotNeeded` | `Boolean` |
| `jsonParams` | `jsonParams` | `Map<String, String>` |
| `merchantLogin` | `merchantLogin` | `String` |
| `operationId` | `operationId` | `String` |
| `orderId` | `orderId` | `String` |
| `paymentToken` | `paymentToken` | `String` |
| `paymentTokenId` | `paymentTokenId` | `String` |
| `termUrl` | `termUrl` | `String` |
| `threeDSMethodNotificationUrl` | `threeDSMethodNotificationUrl` | `String` |

### `PaymentOrderResponseBodyDto`

*Source:* `spay/sdk/data/dto/response/PaymentOrderResponseBodyDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `acsRenderingType` | `acsRenderingType` | `String` |
| `acsSignedContent` | `acsSignedContent` | `String` |
| `acsUrl` | `acsUrl` | `String` |
| `cReq` | `cReq` | `String` |
| `description` | `description` | `String` |
| `errorCode` | `errorCode` | `String` |
| `formUrl` | `formUrl` | `String` |
| `info` | `info` | `String` |
| `operationId` | `operationId` | `String` |
| `paReq` | `paReq` | `String` |
| `redirect` | `redirect` | `String` |
| `termUrl` | `termUrl` | `String` |
| `threeDSMethodData` | `threeDSMethodData` | `String` |
| `threeDSMethodNotificationUrl` | `threeDSMethodNotificationUrl` | `String` |
| `threeDSMethodUrl` | `threeDSMethodUrl` | `String` |
| `threeDSServerTransId` | `threeDSServerTransId` | `String` |

### `PaymentPeriodDto`

*Source:* `ru/wildberries/fintech/transfer/uin/data/model/PaymentPeriodDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `description` | `String` |
| `b` | `type` | `String` |
| `c` | `paymentTerm` | `OffsetDateTime` |

### `PaymentPlanBnplResponseBodyDto`

*Source:* `spay/sdk/data/dto/response/PaymentPlanBnplResponseBodyDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `buttonBnpl` | `buttonBnpl` | `ButtonBnplDto` |
| `graphBnpl` | `graphBnpl` | `GraphBnplDto` |
| `isBnplEnabled` | `isBnplEnabled` | `Boolean` |
| `offerText` | `offerText` | `String` |
| `offerUrl` | `offerUrl` | `String` |

### `PaymentStatus`

*Source:* `ru/wildberries/fintech/common/presentation/models/PaymentStatus.java` - enum

| Field | JSON | Type |
|---|---|---|
| `Failure` | `Failure` | enum |
| `Pending` | `Pending` | enum |
| `Success` | `Success` | enum |

### `PaymentStatusDto`

*Source:* `ru/wildberries/fintech/mkk/data/repayment/model/PaymentStatusDto.java` - enum

| Field | JSON | Type |
|---|---|---|
| `FAILED` | `FAILED` | enum |
| `PROCESSING` | `PROCESSING` | enum |
| `SUCCESS` | `SUCCESS` | enum |
| `UNKNOWN` | `UNKNOWN` | enum |

### `PaymentStatusResponseDto`

*Source:* `ru/wildberries/walletpayqrcode/paymentscreen/data/PaymentStatusResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `paymentStatus` | `PaymentStatusStatusDto` |
| `b` | `statusCode` | `String` |
| `c` | `statusInfo` | `String` |
| `d` | `operationDateTime` | `OffsetDateTime` |
| `e` | `redirectUrl` | `String` |
| `f` | `accountNumber` | `String` |
| `g` | `memberId` | `String` |
| `h` | `paymentPurpose` | `String` |
| `i` | `qrType` | `String` |
| `j` | `receiverBankAccount` | `String` |
| `k` | `receiverBankName` | `String` |
| `l` | `statusCodestatusCode` | `String` |
| `m` | `trxId` | `String` |

### `PaymentStatusStatusDto`

*Source:* `ru/wildberries/walletpayqrcode/paymentscreen/data/PaymentStatusStatusDto.java` - enum

| Field | JSON | Type |
|---|---|---|
| `Failure` | `Failure` | enum |
| `Pending` | `Pending` | enum |
| `Success` | `Success` | enum |

### `PaymentTokenRequestBody`

*Source:* `spay/sdk/domain/model/request/PaymentTokenRequestBody.java` - class

| Field | JSON | Type |
|---|---|---|
| `deviceInfo` | `deviceInfo` | `String` |
| `fraudMonInfo` | `fraudMonInfo` | `FraudMonInfo` |
| `isBnplEnabled` | `isBnplEnabled` | `boolean` |
| `merchantLogin` | `merchantLogin` | `String` |
| `orderId` | `orderId` | `String` |
| `paymentId` | `paymentId` | `int` |
| `sessionId` | `sessionId` | `String` |

### `PaymentTokenResponseBodyDto`

*Source:* `spay/sdk/data/dto/response/PaymentTokenResponseBodyDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `initiateBankInvoiceId` | `initiateBankInvoiceId` | `String` |
| `paymentToken` | `paymentToken` | `String` |

### `PayOnlineRequestBody`

*Source:* `spay/sdk/domain/model/request/PayOnlineRequestBody.java` - class

| Field | JSON | Type |
|---|---|---|
| `deviceInfo` | `deviceInfo` | `String` |
| `fraudMonInfo` | `fraudMonInfo` | `FraudMonInfo` |
| `isBnplEnabled` | `isBnplEnabled` | `boolean` |
| `merchantLogin` | `merchantLogin` | `String` |
| `orderId` | `orderId` | `String` |
| `paymentId` | `paymentId` | `int` |
| `paymentInBonuses` | `paymentInBonuses` | `Boolean` |
| `priorityCardOnly` | `priorityCardOnly` | `Boolean` |
| `sessionId` | `sessionId` | `String` |
| `sumBonuses` | `sumBonuses` | `Object` |
| `userName` | `userName` | `String` |

### `PdlMkkPaylineDetalizationDto`

*Source:* `ru/wildberries/fintech/mkk/data/payline/model/PdlMkkPaylineDetalizationDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `interestSum` | `PennyPrice` |
| `b` | `paymentsSum` | `PennyPrice` |
| `c` | `pennySum` | `PennyPrice` |
| `d` | `principalSum` | `PennyPrice` |
| `e` | `totalDebt` | `PennyPrice` |

### `PdlMkkPaylineDto`

*Source:* `ru/wildberries/fintech/mkk/data/payline/model/PdlMkkPaylineDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `detalization` | `PdlMkkPaylineDetalizationDto` |
| `b` | `nextExecuteAt` | `String` |
| `c` | `paylines` | `List` |

### `PdlMkkPaymentStatusDto`

*Source:* `ru/wildberries/fintech/mkk/data/repayment/model/PdlMkkPaymentStatusDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `status` | `PaymentStatusDto` |

### `PdlMkkRepaymentMeta`

*Source:* `ru/wildberries/fintech/mkk/data/repayment/model/PdlMkkRepaymentMeta.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `headers` | `OnboardingHeaders` |
| `b` | `wbAuid` | `String` |

### `PdlMkkRepaymentRequest`

*Source:* `ru/wildberries/fintech/mkk/data/repayment/model/PdlMkkRepaymentRequest.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `amount` | `PennyPrice` |
| `b` | `meta` | `PdlMkkRepaymentMeta` |
| `c` | `source_payment` | `String` |

### `PdlMkkRepaymentResponseDto`

*Source:* `ru/wildberries/fintech/mkk/data/repayment/model/PdlMkkRepaymentResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `status` | `PaymentStatusDto` |
| `b` | `paymentId` | `String` |

### `PennyPrice`

*Source:* `ru/wildberries/main/money/PennyPrice.java` - class

| Field | JSON | Type |
|---|---|---|
| `decimal` | `decimal` | `BigDecimal` |

### `PersonInfoDto`

*Source:* `ru/wildberries/fintech/acceptor/data/details/model/PersonInfoDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `full_name` | `String` |
| `b` | `phone_number` | `String` |
| `c` | `customer_id` | `String` |

### `PickAddressNewUpdateAddressRequestDto`

*Source:* `ru/wildberries/fintech/account/onboarding/pickaddressnew/common/data/PickAddressNewUpdateAddressRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `challenge_id` | `String` |
| `b` | `challenge_type` | `String` |
| `c` | `update_values` | `List` |

### `PickAddressNewUpdateAddressResponseDto`

*Source:* `ru/wildberries/fintech/account/onboarding/pickaddressnew/common/data/PickAddressNewUpdateAddressResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `status` | `String` |
| `b` | `params` | `JsonObject` |

### `PiggyBankProductResponse`

*Source:* `ru/wildberries/fintech/dbo/common/impl/data/model/PiggyBankProductResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `product_id` | `String` |
| `b` | `created_at` | `OffsetDateTime` |

### `PostCardLimitRequestDto`

*Source:* `ru/wildberries/fintech/bankcard/limits/common/data/PostCardLimitRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `cardNspkId` | `long` |
| `b` | `limits` | `List` |

### `PostCardLimitResponseDto`

*Source:* `ru/wildberries/fintech/bankcard/limits/common/data/PostCardLimitResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `code` | `String` |

### `PostCommissionRequestDto`

*Source:* `ru/wildberries/fintech/transfer/patent/impl/patentdetails/data/dto/PostCommissionRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `category` | `String` |
| `b` | `accountNumber` | `String` |
| `c` | `bic` | `String` |
| `d` | `inn` | `String` |
| `e` | `clientProduct` | `ClientProduct` |
| `f` | `paySum` | `MoneyRequestDto` |

### `PostCommissionsRequestDto`

*Source:* `ru/wildberries/fintech/transfer/uin/data/model/PostCommissionsRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `category` | `String` |
| `b` | `uin` | `String` |
| `c` | `accountNumber` | `String` |
| `d` | `bic` | `String` |
| `e` | `inn` | `String` |
| `f` | `kbk` | `String` |
| `g` | `kpp` | `String` |
| `h` | `oktmo` | `String` |
| `i` | `clientProduct` | `ClientProductDto` |
| `j` | `paySum` | `MoneyRequestDto` |

### `PostCommissionsResponseDto`

*Source:* `ru/wildberries/fintech/transfer/communal/data/model/PostCommissionsResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `paySum` | `CommunalTransferMoneyDto` |
| `b` | `commissionSum` | `CommunalTransferMoneyDto` |
| `c` | `totalSum` | `CommunalTransferMoneyDto` |

### `PostMoneyRequestDataDto`

*Source:* `ru/wildberries/fintech/moneybox/impl/replenishment/data/PostMoneyRequestDataDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `data` | `PostMoneyRequestDto` |

### `PostMoneyRequestDto`

*Source:* `ru/wildberries/fintech/moneybox/impl/replenishment/data/PostMoneyRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `amount` | `PennyPrice` |
| `b` | `operation_id` | `String` |
| `c` | `bank_operation_id` | `String` |
| `d` | `seal` | `SealDTO` |
| `e` | `deviceFingerprint` | `DeviceFingerprintDto` |

### `PostOpsosPaymentResponseDto`

*Source:* `ru/wildberries/fintech/transfer/common/data/PostOpsosPaymentResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `error_code` | `String` |
| `b` | `result` | `Result` |

### `PostOpsosRegisterRequestDto`

*Source:* `ru/wildberries/fintech/transfer/common/data/PostOpsosRegisterRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `amount` | `PennyPrice` |
| `b` | `currency` | `int` |
| `c` | `operator_code` | `String` |
| `d` | `phone` | `String` |

### `PostOpsosRegisterResponseDto`

*Source:* `ru/wildberries/fintech/transfer/common/data/PostOpsosRegisterResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `result` | `Result` |

### `PostOpsosRequestDto`

*Source:* `ru/wildberries/fintech/transfer/common/data/PostOpsosRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `device_info` | `DeviceInfoSnakeCaseDto` |
| `b` | `seal` | `SealDto` |

### `PostPaymentsPrepareRequestDto`

*Source:* `ru/wildberries/fintech/transfer/common/freerequisites/data/model/PostPaymentsPrepareRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `category` | `Category` |
| `b` | `requisites` | `Requisites` |
| `c` | `qr` | `Qr` |
| `d` | `history` | `History` |

### `PostPaymentsPrepareResponseDto`

*Source:* `ru/wildberries/fintech/transfer/common/freerequisites/data/model/PostPaymentsPrepareResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `Category` |
| `b` | `b` | `Type` |
| `c` | `c` | `String` |
| `d` | `d` | `String` |
| `e` | `e` | `String` |
| `f` | `f` | `String` |
| `g` | `g` | `String` |
| `h` | `h` | `String` |
| `i` | `i` | `String` |
| `j` | `j` | `String` |
| `k` | `k` | `Communal` |
| `l` | `l` | `PaySum` |
| `m` | `m` | `List` |
| `n` | `n` | `String` |
| `o` | `o` | `String` |
| `p` | `p` | `Source` |
| `q` | `q` | `long` |

### `PostReferralConnectionRequestDto`

*Source:* `ru/wildberries/fintech/referralprogram/receiver/data/PostReferralConnectionRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `deviceFingerprint` | `DeviceFingerprintExtendedDto` |

### `PostUinPaymentPrepareRequestDto`

*Source:* `ru/wildberries/fintech/transfer/uin/data/model/PostUinPaymentPrepareRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `category` | `String` |
| `b` | `qr` | `Qr` |

### `PrimaryMarketAssetDataDTO`

*Source:* `ru/wildberries/fintech/primarymarket/impl/assets/data/PrimaryMarketAssetDataDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `groupId` | `String` |
| `b` | `title` | `String` |
| `c` | `subtitle` | `String` |
| `d` | `icon` | `Icon` |
| `e` | `assets` | `List` |

### `PrimaryMarketAssetDto`

*Source:* `ru/wildberries/fintech/primarymarket/impl/common/data/PrimaryMarketAssetDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `assetId` | `String` |
| `b` | `title` | `String` |
| `c` | `groupBlock` | `AssetGroup` |
| `d` | `propertiesBlock` | `Properties` |
| `e` | `datesBlock` | `Dates` |
| `f` | `documentsBlock` | `Documents` |
| `g` | `issuerBlock` | `Issuer` |
| `h` | `assetAvailableForPurchase` | `boolean` |
| `i` | `registerButtonText` | `String` |
| `j` | `buyButtonText` | `String` |

### `PrimaryMarketBalanceDto`

*Source:* `ru/wildberries/fintech/primarymarket/impl/common/data/PrimaryMarketBalanceDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `balance` | `PrimaryMarketBalancePropertiesDto` |

### `PrimaryMarketBalancePropertiesDto`

*Source:* `ru/wildberries/fintech/primarymarket/impl/common/data/PrimaryMarketBalancePropertiesDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `title` | `String` |
| `b` | `icon` | `Icon` |
| `c` | `amount` | `Amount` |

### `PrimaryMarketClaimPreviewDto`

*Source:* `ru/wildberries/fintech/primarymarket/impl/purchase/claimpreview/data/PrimaryMarketClaimPreviewDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `claimId` | `String` |
| `b` | `title` | `String` |
| `c` | `asset` | `Asset` |
| `d` | `extraProperties` | `List` |
| `e` | `documents` | `List` |

### `PrimaryMarketOffersDto`

*Source:* `ru/wildberries/fintech/primarymarket/impl/common/data/PrimaryMarketOffersDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `offers` | `List` |
| `b` | `limits` | `Limits` |

### `PrimaryMarketPortfolioDto`

*Source:* `ru/wildberries/fintech/primarymarket/impl/dashboard/data/PrimaryMarketPortfolioDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `summaryBlock` | `SummaryBlockDto` |
| `b` | `assetsBlock` | `AssetsBlockDto` |

### `PrimaryMarketPrepareBalanceReplenishmentDTO`

*Source:* `ru/wildberries/fintech/primarymarket/impl/transfer/confirmation/data/PrimaryMarketPrepareBalanceReplenishmentDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `txId` | `String` |
| `b` | `opType` | `int` |

### `PrimaryMarketPrepareBalanceReplenishmentRequestDTO`

*Source:* `ru/wildberries/fintech/primarymarket/impl/transfer/confirmation/data/PrimaryMarketPrepareBalanceReplenishmentRequestDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `idempotencyKey` | `String` |

### `PrimaryMarketProductResponse`

*Source:* `ru/wildberries/fintech/invest/common/impl/data/PrimaryMarketProductResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `onboardingStage` | `String` |
| `b` | `promoPercent` | `String` |
| `c` | `balance` | `MoneyDto` |

### `PrimaryMarketPromoDto`

*Source:* `ru/wildberries/fintech/primarymarket/impl/common/data/PrimaryMarketPromoDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `MainBlock` |
| `b` | `b` | `OffersBlock` |
| `c` | `c` | `HowToBuyPrimaryMarketBlock` |
| `d` | `d` | `FaqBlock` |
| `e` | `e` | `AwarenessBlock` |
| `f` | `f` | `String` |
| `g` | `g` | `String` |

### `PrimaryMarketSettingsDto`

*Source:* `ru/wildberries/fintech/primarymarket/impl/settings/data/PrimaryMarketSettingsDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `title` | `String` |
| `b` | `infoBlock` | `SettingsInfoBlockDto` |
| `c` | `helpBlock` | `SettingsHelpBlockDto` |

### `PrimaryMarketTransferConfirmationDTO`

*Source:* `ru/wildberries/fintech/primarymarket/impl/transfer/confirmation/data/PrimaryMarketTransferConfirmationDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `txId` | `String` |

### `PrimaryMarketTransferStatusDTO`

*Source:* `ru/wildberries/fintech/primarymarket/impl/transfer/confirmation/data/PrimaryMarketTransferStatusDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `status` | `String` |
| `b` | `document` | `DocumentDto` |

### `Product`

*Source:* `ru/wildberries/fintech/domain/model/Product.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `String` |
| `b` | `b` | `String` |
| `c` | `c` | `ProductType` |
| `d` | `d` | `String` |
| `e` | `e` | `LocalDateTime` |
| `f` | `f` | `Money2` |

### `ProductAvailabilityResponse`

*Source:* `ru/wildberries/fintech/invest/common/impl/data/ProductAvailabilityResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `status` | `ProductAvailabilityStatusResponse` |
| `b` | `displayText` | `String` |
| `c` | `refreshAt` | `OffsetDateTime` |

### `ProductAvailabilityStatusResponse`

*Source:* `ru/wildberries/fintech/invest/common/impl/data/ProductAvailabilityStatusResponse.java` - enum

| Field | JSON | Type |
|---|---|---|
| `DEGRADED` | `DEGRADED` | enum |
| `DOWN_FOR_MAINTENANCE` | `DOWN_FOR_MAINTENANCE` | enum |
| `UP_AND_RUNNING` | `UP_AND_RUNNING` | enum |

### `ProductsShowcaseHeaderDto`

*Source:* `ru/wildberries/fintech/offer/productshowcase/data/models/ProductsShowcaseHeaderDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `headerId` | `String` |
| `b` | `content` | `Content` |

### `ProductsShowcaseRequestDto`

*Source:* `ru/wildberries/fintech/offer/productshowcase/data/models/ProductsShowcaseRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `params` | `Params` |

### `ProductsShowcaseResponseDto`

*Source:* `ru/wildberries/fintech/offer/productshowcase/data/models/ProductsShowcaseResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `header` | `ProductsShowcaseHeaderDto` |
| `b` | `groups` | `List` |

### `ProductType`

*Source:* `ru/wildberries/insurances/api/ProductType.java` - enum

| Field | JSON | Type |
|---|---|---|
| `TYPE_0` | `TYPE_0` | enum |
| `TYPE_1` | `TYPE_1` | enum |
| `TYPE_2` | `TYPE_2` | enum |
| `TYPE_3` | `TYPE_3` | enum |
| `TYPE_4` | `TYPE_4` | enum |
| `TYPE_5` | `TYPE_5` | enum |
| `TYPE_6` | `TYPE_6` | enum |
| `TYPE_99` | `TYPE_99` | enum |

### `PromoInfoDto`

*Source:* `ru/wildberries/fintech/moneybox/impl/common/data/PromoInfoDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `titleBlock` | `TitleBlockDto` |
| `b` | `infoBlock` | `InfoBlockDto` |
| `c` | `interestRateBlock` | `InterestRateBlockDto` |
| `d` | `howToStartBlock` | `HowToStartBlockDto` |
| `e` | `questionsBlock` | `QuestionsBlockDto` |
| `f` | `startBlock` | `StartBlockDto` |

### `PromotionInfoResponseDto`

*Source:* `ru/wildberries/fintech/loyalty/cashbackpromo/data/PromotionInfoResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `backgroundImageUrl` | `String` |
| `b` | `conditions` | `ConditionsDto` |
| `c` | `info` | `List` |
| `d` | `questions` | `List` |
| `e` | `subtitle` | `String` |
| `f` | `title` | `String` |

### `Protocol`

*Source:* `okhttp3/Protocol.java` - enum

| Field | JSON | Type |
|---|---|---|
| `HTTP_1_0` | `HTTP_1_0` | enum |
| `HTTP_1_1` | `HTTP_1_1` | enum |
| `SPDY_3` | `SPDY_3` | enum |
| `HTTP_2` | `HTTP_2` | enum |
| `H2_PRIOR_KNOWLEDGE` | `H2_PRIOR_KNOWLEDGE` | enum |
| `QUIC` | `QUIC` | enum |

### `q87`

*Source:* `defpackage/q87.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `vz9` |
| `b` | `b` | `l87` |
| `c` | `c` | `m87` |
| `d` | `d` | `gj9` |

### `qq9`

*Source:* `defpackage/qq9.java` - class

| Field | JSON | Type |
|---|---|---|
| - | - | - |

### `Qr`

*Source:* `ru/wildberries/fintech/transfer/common/freerequisites/data/model/Qr.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `id` | `String` |

### `QrCodeInfoRequestDto`

*Source:* `ru/wildberries/fintech/transfer/qrscan/impl/common/data/dto/QrCodeInfoRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `qr` | `String` |
| `b` | `entryPoint` | `EntryPoint` |

### `QrCodeInfoResponse`

*Source:* `ru/wildberries/walletpayqrcode/common/data/dto/QrCodeInfoResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `requestId` | `String` |
| `b` | `paymentPurpose` | `String` |
| `c` | `brandName` | `String` |
| `d` | `qrType` | `QrType` |
| `e` | `qrcId` | `String` |
| `f` | `amount` | `PennyPrice` |
| `g` | `currency` | `String` |
| `h` | `scenario` | `Scenario` |
| `i` | `subscriptionPurpose` | `String` |
| `j` | `subscriptionServiceId` | `String` |
| `k` | `legalEntityName` | `String` |
| `l` | `imageUrl` | `String` |
| `m` | `subscriptionServiceName` | `String` |
| `n` | `additionalData` | `List` |
| `o` | `amountEditable` | `Boolean` |
| `p` | `mcc` | `String` |
| `q` | `legalEntityInn` | `String` |

### `QrCodeInfoResponseDto`

*Source:* `ru/wildberries/fintech/transfer/qrscan/impl/common/data/dto/QrCodeInfoResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `id` | `String` |
| `b` | `type` | `String` |
| `c` | `data` | `QrData` |

### `QrCodeType`

*Source:* `ru/wildberries/walletpayqrcode/paymentscreen/data/QrCodeType.java` - enum

| Field | JSON | Type |
|---|---|---|
| `SberPay` | `SberPay` | enum |
| `Sbp` | `Sbp` | enum |

### `QrType`

*Source:* `ru/wildberries/walletpayqrcode/common/domain/models/QrType.java` - enum

| Field | JSON | Type |
|---|---|---|
| `SBER` | `SBER` | enum |
| `SBP` | `SBP` | enum |
| `Unknown` | `Unknown` | enum |

### `qt9`

*Source:* `defpackage/qt9.java` - enum

| Field | JSON | Type |
|---|---|---|
| `AfterAttributeName` | `AfterAttributeName` | enum |
| `AfterAttributeValue_quoted` | `AfterAttributeValue_quoted` | enum |
| `AfterDoctypeName` | `AfterDoctypeName` | enum |
| `AfterDoctypePublicIdentifier` | `AfterDoctypePublicIdentifier` | enum |
| `AfterDoctypePublicKeyword` | `AfterDoctypePublicKeyword` | enum |
| `AfterDoctypeSystemIdentifier` | `AfterDoctypeSystemIdentifier` | enum |
| `AfterDoctypeSystemKeyword` | `AfterDoctypeSystemKeyword` | enum |
| `AttributeName` | `AttributeName` | enum |
| `AttributeValue_doubleQuoted` | `AttributeValue_doubleQuoted` | enum |
| `AttributeValue_singleQuoted` | `AttributeValue_singleQuoted` | enum |
| `AttributeValue_unquoted` | `AttributeValue_unquoted` | enum |
| `BeforeAttributeName` | `BeforeAttributeName` | enum |
| `BeforeAttributeValue` | `BeforeAttributeValue` | enum |
| `BeforeDoctypeName` | `BeforeDoctypeName` | enum |
| `BeforeDoctypePublicIdentifier` | `BeforeDoctypePublicIdentifier` | enum |
| `BeforeDoctypeSystemIdentifier` | `BeforeDoctypeSystemIdentifier` | enum |
| `BetweenDoctypePublicAndSystemIdentifiers` | `BetweenDoctypePublicAndSystemIdentifiers` | enum |
| `BogusComment` | `BogusComment` | enum |
| `BogusDoctype` | `BogusDoctype` | enum |
| `CdataSection` | `CdataSection` | enum |
| `CharacterReferenceInData` | `CharacterReferenceInData` | enum |
| `CharacterReferenceInRcdata` | `CharacterReferenceInRcdata` | enum |
| `Comment` | `Comment` | enum |
| `CommentEnd` | `CommentEnd` | enum |
| `CommentEndBang` | `CommentEndBang` | enum |
| `CommentEndDash` | `CommentEndDash` | enum |
| `CommentStart` | `CommentStart` | enum |
| `CommentStartDash` | `CommentStartDash` | enum |
| `Data` | `Data` | enum |
| `Doctype` | `Doctype` | enum |
| `DoctypeName` | `DoctypeName` | enum |
| `DoctypePublicIdentifier_doubleQuoted` | `DoctypePublicIdentifier_doubleQuoted` | enum |
| `DoctypePublicIdentifier_singleQuoted` | `DoctypePublicIdentifier_singleQuoted` | enum |
| `DoctypeSystemIdentifier_doubleQuoted` | `DoctypeSystemIdentifier_doubleQuoted` | enum |
| `DoctypeSystemIdentifier_singleQuoted` | `DoctypeSystemIdentifier_singleQuoted` | enum |
| `EndTagOpen` | `EndTagOpen` | enum |
| `MarkupDeclarationOpen` | `MarkupDeclarationOpen` | enum |
| `MarkupProcessingOpen` | `MarkupProcessingOpen` | enum |
| `PLAINTEXT` | `PLAINTEXT` | enum |
| `RCDATAEndTagName` | `RCDATAEndTagName` | enum |
| `RCDATAEndTagOpen` | `RCDATAEndTagOpen` | enum |
| `Rawtext` | `Rawtext` | enum |
| `RawtextEndTagName` | `RawtextEndTagName` | enum |
| `RawtextEndTagOpen` | `RawtextEndTagOpen` | enum |
| `RawtextLessthanSign` | `RawtextLessthanSign` | enum |
| `Rcdata` | `Rcdata` | enum |
| `RcdataLessthanSign` | `RcdataLessthanSign` | enum |
| `ScriptData` | `ScriptData` | enum |
| `ScriptDataDoubleEscapeEnd` | `ScriptDataDoubleEscapeEnd` | enum |
| `ScriptDataDoubleEscapeStart` | `ScriptDataDoubleEscapeStart` | enum |
| `ScriptDataDoubleEscaped` | `ScriptDataDoubleEscaped` | enum |
| `ScriptDataDoubleEscapedDash` | `ScriptDataDoubleEscapedDash` | enum |
| `ScriptDataDoubleEscapedDashDash` | `ScriptDataDoubleEscapedDashDash` | enum |
| `ScriptDataDoubleEscapedLessthanSign` | `ScriptDataDoubleEscapedLessthanSign` | enum |
| `ScriptDataEndTagName` | `ScriptDataEndTagName` | enum |
| `ScriptDataEndTagOpen` | `ScriptDataEndTagOpen` | enum |
| `ScriptDataEscapeStart` | `ScriptDataEscapeStart` | enum |
| `ScriptDataEscapeStartDash` | `ScriptDataEscapeStartDash` | enum |
| `ScriptDataEscaped` | `ScriptDataEscaped` | enum |
| `ScriptDataEscapedDash` | `ScriptDataEscapedDash` | enum |
| `ScriptDataEscapedDashDash` | `ScriptDataEscapedDashDash` | enum |
| `ScriptDataEscapedEndTagName` | `ScriptDataEscapedEndTagName` | enum |
| `ScriptDataEscapedEndTagOpen` | `ScriptDataEscapedEndTagOpen` | enum |
| `ScriptDataEscapedLessthanSign` | `ScriptDataEscapedLessthanSign` | enum |
| `ScriptDataLessthanSign` | `ScriptDataLessthanSign` | enum |
| `SelfClosingStartTag` | `SelfClosingStartTag` | enum |
| `TagName` | `TagName` | enum |
| `TagOpen` | `TagOpen` | enum |

### `ReadyBlockDto`

*Source:* `ru/wildberries/fintech/dfa/impl/settings/statement/data/ReadyBlockDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `title` | `String` |
| `b` | `statements` | `List` |

### `ReferralPromoContentDto`

*Source:* `ru/wildberries/fintech/referralprogram/common/data/ReferralPromoContentDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `referralType` | `String` |
| `b` | `flowException` | `FlowException` |
| `c` | `content` | `Content` |

### `RelationParticipantDto`

*Source:* `ru/wildberries/fintech/acceptor/data/relations/model/RelationParticipantDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `relation_id` | `String` |
| `b` | `updated_at` | `OffsetDateTime` |
| `c` | `full_name` | `String` |
| `d` | `phone_number` | `String` |
| `e` | `categories` | `List` |
| `f` | `status` | `RelationStatusDto` |
| `g` | `customer_id` | `String` |

### `RelationStatusDto`

*Source:* `ru/wildberries/fintech/acceptor/data/relations/model/RelationStatusDto.java` - enum

| Field | JSON | Type |
|---|---|---|
| `Active` | `Active` | enum |
| `Blocked` | `Blocked` | enum |
| `BlockedRemovingInProgress` | `BlockedRemovingInProgress` | enum |
| `Expired` | `Expired` | enum |
| `Rejected` | `Rejected` | enum |
| `Removed` | `Removed` | enum |
| `RemovingInProgress` | `RemovingInProgress` | enum |
| `WaitDecision` | `WaitDecision` | enum |

### `RemoveAcceptorRequestDto`

*Source:* `ru/wildberries/fintech/acceptor/data/details/model/RemoveAcceptorRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `relation_id` | `String` |

### `RenameCardRequestDto`

*Source:* `ru/wildberries/fintech/bankcard/rename/data/RenameCardRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `cardId` | `long` |
| `b` | `cardName` | `String` |

### `RepaymentFullSumResponseDto`

*Source:* `ru/wildberries/fintech/loan/management/common/data/RepaymentFullSumResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `loanId` | `String` |
| `b` | `fullRepaymentSum` | `PennyPrice` |
| `c` | `fullPDPSum` | `PennyPrice` |
| `d` | `dateDebt` | `LocalDate` |

### `ReplenishmentStatusDto`

*Source:* `ru/wildberries/fintech/moneybox/impl/replenishment/data/ReplenishmentStatusDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `data` | `Data` |

### `Request`

*Source:* `wildberries/molly/sentry/protocol/Request.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `String` |
| `b` | `b` | `String` |
| `c` | `c` | `String` |
| `d` | `d` | `Object` |
| `e` | `e` | `String` |
| `f` | `f` | `ConcurrentHashMap` |
| `g` | `g` | `ConcurrentHashMap` |
| `h` | `h` | `Long` |
| `i` | `i` | `ConcurrentHashMap` |
| `j` | `j` | `String` |
| `k` | `k` | `String` |
| `l` | `l` | `ConcurrentHashMap` |

### `RequestOtpForSignDFAAgreementsDto`

*Source:* `ru/wildberries/fintech/dfa/impl/onboarding/signagreements/data/RequestOtpForSignDFAAgreementsDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `sticker` | `String` |

### `RequestOtpForSignOnboardingAgreementsResponseDto`

*Source:* `ru/wildberries/fintech/moneybox/impl/onboarding/signagreements/data/RequestOtpForSignOnboardingAgreementsResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `sticker` | `String` |

### `RequestOtpForSignPrimaryMarketAgreementsDto`

*Source:* `ru/wildberries/fintech/primarymarket/impl/onboarding/signagreements/data/RequestOtpForSignPrimaryMarketAgreementsDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `sticker` | `String` |

### `Requisites`

*Source:* `ru/wildberries/fintech/transfer/common/freerequisites/data/model/Requisites.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `bic` | `String` |
| `b` | `accountNumber` | `String` |

### `ResetAccessStatusDto`

*Source:* `ru/wildberries/securezone/enter/resetaccess/data/ResetAccessStatusDto.java` - enum

| Field | JSON | Type |
|---|---|---|
| `Error` | `Error` | enum |
| `Ok` | `Ok` | enum |
| `PhoneMismatch` | `PhoneMismatch` | enum |
| `WaitingForVerification` | `WaitingForVerification` | enum |

### `ResetAccessStatusRequestDto`

*Source:* `ru/wildberries/securezone/enter/resetaccess/data/ResetAccessStatusRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `esia_operation_id` | `String` |

### `ResetAccessStatusResponseDto`

*Source:* `ru/wildberries/securezone/enter/resetaccess/data/ResetAccessStatusResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `status` | `ResetAccessStatusDto` |

### `ResetPinForAnonymousWalletRequestDto`

*Source:* `ru/wildberries/securezone/enter/setpin/data/ResetPinForAnonymousWalletRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `encrypted_pin` | `String` |
| `b` | `otp_id` | `String` |

### `ResetPinForVerifiedOrHigherWalletRequestDto`

*Source:* `ru/wildberries/securezone/enter/setpin/data/ResetPinForVerifiedOrHigherWalletRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `encrypted_pin` | `String` |
| `b` | `esia_operation_id` | `String` |

### `ResetPinResponseDto`

*Source:* `ru/wildberries/securezone/enter/setpin/data/ResetPinResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `status` | `ResetPinStatus` |
| `b` | `session_id` | `String` |

### `ResetPinStatus`

*Source:* `ru/wildberries/securezone/enter/setpin/data/ResetPinStatus.java` - enum

| Field | JSON | Type |
|---|---|---|
| `InvalidPin` | `InvalidPin` | enum |
| `NetworkError` | `NetworkError` | enum |
| `OK` | `OK` | enum |
| `PublicKeyChanged` | `PublicKeyChanged` | enum |

### `Response`

*Source:* `okhttp3/Response.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `Request` |
| `b` | `b` | `Protocol` |
| `c` | `c` | `String` |
| `d` | `d` | `int` |
| `e` | `e` | `Handshake` |
| `f` | `f` | `Headers` |
| `g` | `g` | `ResponseBody` |
| `h` | `h` | `Response` |
| `i` | `i` | `Response` |
| `j` | `j` | `Response` |
| `k` | `k` | `long` |
| `l` | `l` | `long` |
| `m` | `m` | `Exchange` |
| `n` | `n` | `CacheControl` |

### `ResponseBody`

*Source:* `okhttp3/ResponseBody.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `BomAwareReader` |

### `rq9`

*Source:* `defpackage/rq9.java` - class

| Field | JSON | Type |
|---|---|---|
| - | - | - |

### `SavedShippingsResponseV2DTO`

*Source:* `ru/wildberries/data/remote/v2/SavedShippingsResponseV2DTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `couriers` | `List` |
| `b` | `points` | `List` |
| `c` | `postamats` | `List` |
| `d` | `smart` | `List` |

### `SavingsAccountApplicationDocumentsResponse`

*Source:* `ru/wildberries/fintech/savingsaccount/promo/data/models/SavingsAccountApplicationDocumentsResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `documents` | `List` |
| `b` | `process_id` | `String` |
| `c` | `sign_date` | `int` |

### `SavingsAccountApplicationResponse`

*Source:* `ru/wildberries/fintech/savingsaccount/promo/data/models/SavingsAccountApplicationResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `id` | `String` |

### `SavingsAccountApplicationSignRequest`

*Source:* `ru/wildberries/fintech/savingsaccount/promo/data/models/SavingsAccountApplicationSignRequest.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `signatures` | `List` |
| `b` | `sign_log_params` | `LogParams` |

### `SavingsAccountApplicationStatusResponse`

*Source:* `ru/wildberries/fintech/savingsaccount/promo/data/models/SavingsAccountApplicationStatusResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `id` | `String` |
| `b` | `status` | `String` |
| `c` | `savings_id` | `String` |
| `d` | `error` | `Error` |

### `SavingsAccountApplicationV2Request`

*Source:* `ru/wildberries/fintech/savingsaccount/promo/data/models/SavingsAccountApplicationV2Request.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `productCode` | `String` |

### `SavingsAccountCloseRequestDocumentsResponse`

*Source:* `ru/wildberries/fintech/savingsaccount/close/data/models/SavingsAccountCloseRequestDocumentsResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `documents` | `List` |
| `b` | `process_id` | `String` |
| `c` | `sign_date` | `int` |

### `SavingsAccountCloseRequestRequest`

*Source:* `ru/wildberries/fintech/savingsaccount/close/data/models/SavingsAccountCloseRequestRequest.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `savings_id` | `String` |

### `SavingsAccountCloseRequestResponse`

*Source:* `ru/wildberries/fintech/savingsaccount/close/data/models/SavingsAccountCloseRequestResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `id` | `String` |

### `SavingsAccountCloseRequestSignRequest`

*Source:* `ru/wildberries/fintech/savingsaccount/close/data/models/SavingsAccountCloseRequestSignRequest.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `signatures` | `List` |
| `b` | `sign_log_params` | `SignLogParams` |

### `SavingsAccountFundRequest`

*Source:* `ru/wildberries/fintech/savingsaccount/transfer/enteramount/data/models/SavingsAccountFundRequest.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `tx_id` | `String` |
| `b` | `savings_id` | `String` |
| `c` | `amount` | `PennyPrice` |
| `d` | `operation_signature` | `String` |
| `e` | `source` | `String` |

### `SavingsAccountNameRequest`

*Source:* `ru/wildberries/fintech/savingsaccount/rename/data/models/SavingsAccountNameRequest.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `name` | `String` |

### `SavingsAccountNameResponse`

*Source:* `ru/wildberries/fintech/savingsaccount/rename/data/models/SavingsAccountNameResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `name` | `String` |

### `SavingsAccountOperationStatusResponse`

*Source:* `ru/wildberries/fintech/savingsaccount/transfer/result/data/SavingsAccountOperationStatusResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `statusTitle` | `String` |

### `SavingsAccountPaymentStatusResponse`

*Source:* `ru/wildberries/fintech/savingsaccount/transfer/result/data/SavingsAccountPaymentStatusResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `status` | `String` |
| `b` | `failure_reason` | `String` |

### `SavingsAccountRatesResponse`

*Source:* `ru/wildberries/fintech/savingsaccount/common/data/models/SavingsAccountRatesResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `products` | `List` |

### `SavingsAccountResponse`

*Source:* `ru/wildberries/fintech/savingsaccount/dashboard/data/models/SavingsAccountResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `blocked_amount` | `PennyPrice` |
| `b` | `is_closing` | `boolean` |

### `SavingsAccountV2Response`

*Source:* `ru/wildberries/fintech/savingsaccount/dashboard/data/models/SavingsAccountV2Response.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `id` | `String` |
| `b` | `customer_id` | `String` |
| `c` | `name` | `String` |
| `d` | `number` | `String` |
| `e` | `open_date` | `String` |
| `f` | `close_date` | `String` |
| `g` | `status` | `String` |
| `h` | `product_id` | `String` |
| `i` | `product_code` | `String` |
| `j` | `product_name` | `String` |
| `k` | `interest_rate` | `int` |
| `l` | `product_doc_url` | `String` |
| `m` | `blocked_amount` | `Long` |
| `n` | `is_closing` | `boolean` |
| `o` | `bonuses` | `List` |

### `SavingsAccountWithdrawRequest`

*Source:* `ru/wildberries/fintech/savingsaccount/transfer/enteramount/data/models/SavingsAccountWithdrawRequest.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `tx_id` | `String` |
| `b` | `savings_id` | `String` |
| `c` | `amount` | `PennyPrice` |

### `SavingsCoreRatesResponse`

*Source:* `ru/wildberries/fintech/savingsaccount/common/data/models/SavingsCoreRatesResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `products` | `List` |

### `SbpIncomingTransferRequest`

*Source:* `ru/wildberries/fintech/deposit/impl/transfer/enteramount/data/model/SbpIncomingTransferRequest.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `txId` | `String` |
| `b` | `amount` | `PennyPrice` |
| `c` | `paymentPurpose` | `String` |
| `d` | `senderBankId` | `String` |
| `e` | `seal` | `SealDTO` |
| `f` | `deviceFingerprint` | `DeviceFingerprintExtendedDto` |

### `SbpIncomingTransferResponse`

*Source:* `ru/wildberries/fintech/deposit/impl/transfer/enteramount/data/model/SbpIncomingTransferResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `status` | `String` |

### `SbpOperationResultDTO`

*Source:* `ru/wildberries/fintech/replenish/me2me/impl/data/SbpOperationResultDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `status` | `String` |

### `SdkAuthRequestBody`

*Source:* `spay/sdk/domain/model/request/SdkAuthRequestBody.java` - class

| Field | JSON | Type |
|---|---|---|
| `authCode` | `authCode` | `String` |
| `authMethod` | `authMethod` | `String` |
| `deviceInfo` | `deviceInfo` | `String` |
| `merchantLogin` | `merchantLogin` | `String` |
| `orderId` | `orderId` | `String` |
| `redirectUri` | `redirectUri` | `String` |
| `resourceName` | `resourceName` | `String` |
| `sessionId` | `sessionId` | `String` |
| `state` | `state` | `String` |

### `SdkAuthResponseBodyDto`

*Source:* `spay/sdk/data/dto/response/SdkAuthResponseBodyDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `isOtpNeed` | `isOtpNeed` | `Boolean` |
| `logoUrl` | `logoUrl` | `String` |
| `merchantName` | `merchantName` | `String` |
| `sessionId` | `sessionId` | `String` |
| `userInfo` | `userInfo` | `UserInfoDto` |

### `SealDTO`

*Source:* `ru/wildberries/securezone/SealDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `device_id` | `String` |
| `b` | `session_id` | `String` |
| `c` | `user_id` | `String` |
| `d` | `user_shard_id` | `String` |
| `e` | `signed_at` | `OffsetDateTime` |
| `f` | `signature` | `String` |
| `g` | `type` | `String` |

### `SearchDebtsResponseDto`

*Source:* `ru/wildberries/fintech/transfer/uin/data/model/SearchDebtsResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `searchId` | `String` |
| `b` | `status` | `SearchDebtsStatus` |
| `c` | `subStatus` | `SearchDebtsSubStatus` |
| `d` | `userMessage` | `String` |
| `e` | `searchDelay` | `Long` |
| `f` | `searchPolling` | `Long` |
| `g` | `isNew` | `Boolean` |
| `h` | `createdAt` | `OffsetDateTime` |
| `i` | `finishedAt` | `OffsetDateTime` |
| `j` | `debt` | `DebtDto` |

### `SearchDebtsStatus`

*Source:* `ru/wildberries/fintech/transfer/uin/data/model/SearchDebtsStatus.java` - enum

| Field | JSON | Type |
|---|---|---|
| `ERROR` | `ERROR` | enum |
| `FOUND` | `FOUND` | enum |
| `NOT_FOUND` | `NOT_FOUND` | enum |
| `SEARCHING` | `SEARCHING` | enum |

### `SearchDebtsSubStatus`

*Source:* `ru/wildberries/fintech/transfer/uin/data/model/SearchDebtsSubStatus.java` - enum

| Field | JSON | Type |
|---|---|---|
| `PAID` | `PAID` | enum |
| `UNPAID` | `UNPAID` | enum |

### `SearchQueryRequestDto`

*Source:* `ru/wildberries/fintech/dashboard/globalsearch/data/model/SearchQueryRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `query` | `String` |
| `b` | `locale` | `String` |
| `c` | `app-version` | `String` |

### `SearchResponseDto`

*Source:* `ru/wildberries/fintech/dashboard/globalsearch/data/model/SearchResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `top-section-id` | `String` |
| `b` | `groups` | `List` |

### `SearchTypeaheadRequestDto`

*Source:* `ru/wildberries/fintech/dashboard/globalsearch/data/model/SearchTypeaheadRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `query` | `String` |
| `b` | `locale` | `String` |
| `c` | `app-version` | `String` |

### `SearchTypeaheadResponseDto`

*Source:* `ru/wildberries/fintech/dashboard/globalsearch/data/model/SearchTypeaheadResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `documents` | `List` |
| `b` | `suggestions` | `List` |

### `SelectCategoriesDtoV2`

*Source:* `ru/wildberries/fintech/loyalty/cashbackcategories/selectcategoriesredesign/data/entity/SelectCategoriesDtoV2.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `month` | `String` |
| `b` | `selectedCategoryRules` | `List` |

### `SelectionWindowsDto`

*Source:* `ru/wildberries/fintech/loyalty/cashbackcategories/selectcategories/data/entity/SelectionWindowsDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `maxAvailableCategories` | `int` |
| `b` | `currentMonth` | `MonthCategoriesDto` |
| `c` | `nextMonth` | `MonthCategoriesDto` |

### `SelectionWindowsDtoV2`

*Source:* `ru/wildberries/fintech/loyalty/cashbackcategories/selectcategoriesredesign/data/entity/SelectionWindowsDtoV2.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `maxAvailableCategories` | `int` |
| `b` | `currentMonth` | `MonthCategoriesV2Dto` |
| `c` | `nextMonth` | `MonthCategoriesV2Dto` |

### `SelectRegionResponseDto`

*Source:* `ru/wildberries/fintech/transfer/patent/impl/chooseregion/data/SelectRegionResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `regions` | `List` |

### `SessionIdRequestBody`

*Source:* `spay/sdk/domain/model/request/SessionIdRequestBody.java` - class

| Field | JSON | Type |
|---|---|---|
| `bindingId` | `bindingId` | `String` |
| `merchantLogin` | `merchantLogin` | `String` |
| `orderId` | `orderId` | `String` |
| `redirectUri` | `redirectUri` | `String` |

### `SessionIdResponseBodyDto`

*Source:* `spay/sdk/data/dto/response/SessionIdResponseBodyDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `clientId` | `clientId` | `String` |
| `clientIdPhone` | `clientIdPhone` | `String` |
| `codeChallenge` | `codeChallenge` | `String` |
| `codeChallengeMethod` | `codeChallengeMethod` | `String` |
| `deeplink` | `deeplink` | `String` |
| `isBnplEnabled` | `isBnplEnabled` | `Boolean` |
| `nonce` | `nonce` | `String` |
| `refreshTokenIsActive` | `refreshTokenIsActive` | `Boolean` |
| `scope` | `scope` | `String` |
| `sessionId` | `sessionId` | `String` |
| `state` | `state` | `String` |

### `SessionsDto`

*Source:* `ru/wildberries/securezone/activesessions/data/impl/SessionsDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `sessions` | `List` |

### `SetEmailDTO`

*Source:* `ru/wildberries/fintech/dfa/impl/onboarding/emailinput/data/SetEmailDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `sticker` | `String` |
| `b` | `secondsBeforeRetry` | `int` |

### `SetEmailRequestDTO`

*Source:* `ru/wildberries/fintech/dfa/impl/onboarding/emailinput/data/SetEmailRequestDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `email` | `String` |

### `SetPinRequestDto`

*Source:* `ru/wildberries/fintech/bankcard/setpin/setpin/data/SetPinRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `otpId` | `String` |
| `b` | `cardId` | `long` |
| `c` | `cardInfo` | `String` |

### `SetPinResponseDto`

*Source:* `ru/wildberries/securezone/enter/setpin/data/SetPinResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `status` | `SetPinStatus` |

### `SetPinStatus`

*Source:* `ru/wildberries/securezone/enter/setpin/data/SetPinStatus.java` - enum

| Field | JSON | Type |
|---|---|---|
| `InvalidPin` | `InvalidPin` | enum |
| `NetworkError` | `NetworkError` | enum |
| `OK` | `OK` | enum |
| `PublicKeyChanged` | `PublicKeyChanged` | enum |

### `SettingsHelpBlockDto`

*Source:* `ru/wildberries/fintech/primarymarket/impl/settings/data/SettingsHelpBlockDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `title` | `String` |
| `b` | `faq` | `SettingsItemDto` |
| `c` | `support` | `SettingsItemDto` |

### `SettingsInfoBlockDto`

*Source:* `ru/wildberries/fintech/primarymarket/impl/settings/data/SettingsInfoBlockDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `title` | `String` |
| `b` | `statements` | `SettingsItemDto` |
| `c` | `documents` | `SettingsItemDto` |

### `SettingsItemDto`

*Source:* `ru/wildberries/fintech/primarymarket/impl/settings/data/SettingsItemDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `title` | `String` |
| `b` | `subtitle` | `String` |

### `ShowcaseDisplayTypeDto`

*Source:* `ru/wildberries/fintech/dfa/impl/showcase/data/ShowcaseDisplayTypeDto.java` - enum

| Field | JSON | Type |
|---|---|---|
| `Asset` | `Asset` | enum |
| `Issuer` | `Issuer` | enum |

### `ShowcaseDto`

*Source:* `ru/wildberries/fintech/dfa/impl/showcase/data/ShowcaseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `title` | `String` |
| `b` | `offers` | `List` |

### `ShowcaseV2Dto`

*Source:* `ru/wildberries/fintech/dfa/impl/showcase/data/ShowcaseV2Dto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `title` | `String` |
| `b` | `displayType` | `ShowcaseDisplayTypeDto` |
| `c` | `issuers` | `List` |
| `d` | `assets` | `List` |

### `SignActRequest`

*Source:* `ru/wildberries/fintech/dashboard/impl/data/model/SignActRequest.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `order_id` | `String` |
| `b` | `signature` | `String` |

### `SignDFAOnboardingAgreementsRequest`

*Source:* `ru/wildberries/fintech/dfa/impl/onboarding/signagreements/data/SignDFAOnboardingAgreementsRequest.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `sticker` | `String` |
| `b` | `otp` | `String` |

### `SignDocumentsRequestDto`

*Source:* `ru/wildberries/fintech/account/onboarding/signdocuments/data/SignDocumentsRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `challenge_id` | `String` |
| `b` | `challenge_type` | `String` |
| `c` | `signature` | `String` |
| `d` | `otp_id` | `String` |

### `SignDocumentsResponseDto`

*Source:* `ru/wildberries/fintech/account/onboarding/signdocuments/data/SignDocumentsResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `status` | `String` |
| `b` | `params` | `JsonObject` |

### `SignOnboardingAgreementsRequestDto`

*Source:* `ru/wildberries/fintech/moneybox/impl/onboarding/signagreements/data/SignOnboardingAgreementsRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `sticker` | `String` |
| `b` | `otp` | `String` |

### `SignPrimaryMarketOnboardingAgreementsRequest`

*Source:* `ru/wildberries/fintech/primarymarket/impl/onboarding/signagreements/data/SignPrimaryMarketOnboardingAgreementsRequest.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `sticker` | `String` |
| `b` | `otp` | `String` |

### `SignSingleDocumentsRequestDto`

*Source:* `ru/wildberries/fintech/account/onboarding/signdocuments/data/SignSingleDocumentsRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `challenge_id` | `String` |
| `b` | `challenge_type` | `String` |
| `c` | `signature` | `String` |
| `d` | `signed_file_type` | `String` |

### `SignSingleDocumentsWithOtpRequestDto`

*Source:* `ru/wildberries/fintech/account/onboarding/signdocuments/data/SignSingleDocumentsWithOtpRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `challenge_id` | `String` |
| `b` | `challenge_type` | `String` |
| `c` | `signature` | `String` |
| `d` | `signed_file_type` | `String` |
| `e` | `otp_id` | `String` |

### `SixPartPayDto`

*Source:* `spay/sdk/data/dto/response/bnpl/SixPartPayDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `clientCommission` | `clientCommission` | `int` |
| `count` | `count` | `int` |
| `payments` | `payments` | `List<BnplPaymentDto>` |

### `SmsCodeIdentificationRequestDto`

*Source:* `ru/wildberries/fintech/account/onboarding/identification/sms/domain/SmsCodeIdentificationRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `challenge_id` | `String` |
| `b` | `challenge_type` | `String` |
| `c` | `update_values` | `List` |

### `SmsCodeIdentificationResponseDto`

*Source:* `ru/wildberries/fintech/account/onboarding/identification/sms/data/SmsCodeIdentificationResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `status` | `String` |
| `b` | `params` | `JsonObject` |

### `Source`

*Source:* `okio/Source.java` - interface

| Field | JSON | Type |
|---|---|---|
| - | - | - |

### `SpasiboBonusesRequestBody`

*Source:* `spay/sdk/domain/model/request/SpasiboBonusesRequestBody.java` - class

| Field | JSON | Type |
|---|---|---|
| `sessionId` | `sessionId` | `String` |

### `SpasiboBonusesResponseBodyDto`

*Source:* `spay/sdk/data/dto/response/spasibo/SpasiboBonusesResponseBodyDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `loyaltyAppInfoDto` | `loyaltyAppInfoDto` | `LoyaltyInfoDto` |
| `precalculateBonusesInfoDto` | `precalculateBonusesInfoDto` | `PrecalculateBonusesInfoDto` |

### `SPaySdkConfigDto`

*Source:* `spay/sdk/data/dto/response/SPaySdkConfigDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `featuresToggle` | `featuresToggle` | `ArrayList<FeatureToggleDto>` |
| `images` | `images` | `ImagesDto` |
| `localization` | `localization` | `LocalizationDto` |
| `schemas` | `schemas` | `ArrayList<SchemaDto>` |
| `sslPins` | `sslPins` | `ArrayList<String>` |
| `version` | `version` | `String` |
| `versionInfoDto` | `versionInfoDto` | `VersionInfoDto` |

### `SpendGoalAcceptRequestDto`

*Source:* `ru/wildberries/fintech/wallet/spendgoal/impl/data/SpendGoalAcceptRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `goal_id` | `String` |

### `SpendGoalConditionDto`

*Source:* `ru/wildberries/fintech/wallet/spendgoal/impl/data/SpendGoalConditionDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `goal_id` | `String` |
| `b` | `status` | `String` |
| `c` | `conditions` | `Conditions` |
| `d` | `accepted` | `boolean` |
| `e` | `days_left` | `int` |
| `f` | `reward_month` | `String` |

### `sq9`

*Source:* `defpackage/sq9.java` - class

| Field | JSON | Type |
|---|---|---|
| `d` | `d` | `zi3` |
| `e` | `e` | `String` |
| `f` | `f` | `boolean` |
| `g` | `g` | `i10` |
| `h` | `h` | `zi3` |
| `i` | `i` | `zi3` |
| `j` | `j` | `boolean` |

### `StartSignProcessResponseDto`

*Source:* `ru/wildberries/fintech/creditrating/signature/data/StartSignProcessResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `status` | `String` |
| `b` | `type` | `String` |
| `c` | `operationType` | `String` |
| `d` | `agreements` | `List` |

### `StatementFileUrlResponse`

*Source:* `ru/wildberries/fintech/data/model/StatementFileUrlResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `link` | `String` |

### `StatementsResponse`

*Source:* `ru/wildberries/fintech/data/model/StatementsResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `content` | `List` |

### `Status`

*Source:* `ru/wildberries/data/db/giftcards/Status.java` - enum

| Field | JSON | Type |
|---|---|---|
| `Applied` | `Applied` | enum |
| `BalanceError` | `BalanceError` | enum |
| `Created` | `Created` | enum |
| `Draft` | `Draft` | enum |
| `Empty` | `Empty` | enum |
| `Expired` | `Expired` | enum |
| `Frozen` | `Frozen` | enum |
| `Issued` | `Issued` | enum |
| `NotPaid` | `NotPaid` | enum |
| `PayError` | `PayError` | enum |
| `Processed` | `Processed` | enum |
| `Refund` | `Refund` | enum |
| `SendMPM` | `SendMPM` | enum |

### `StatusDto`

*Source:* `ru/wildberries/performance/client/dto/StatusDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `code` | `int` |
| `b` | `message` | `String` |

### `StatusReportRequestBody`

*Source:* `spay/sdk/domain/model/request/StatusReportRequestBody.java` - class

| Field | JSON | Type |
|---|---|---|
| `sessionId` | `sessionId` | `String` |
| `status` | `status` | `int` |

### `SubmitRequisitesRequestDto`

*Source:* `ru/wildberries/fintech/account/closing/data/SubmitRequisitesRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `bic` | `String` |
| `b` | `accountNumber` | `String` |

### `Summary`

*Source:* `ru/wildberries/data/db/order/Summary.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `Money2` |
| `b` | `b` | `Money2` |
| `c` | `c` | `Money2` |

### `SummaryBlockDto`

*Source:* `ru/wildberries/fintech/dfa/impl/dashboard/data/SummaryBlockDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `title` | `String` |
| `b` | `subtitle` | `String` |
| `c` | `amount` | `MoneyDto` |
| `d` | `profitText` | `String` |
| `e` | `buyButtonText` | `String` |
| `f` | `refillButtonText` | `String` |
| `g` | `historyButtonText` | `String` |
| `h` | `alerts` | `List` |

### `TermChronoUnit`

*Source:* `ru/wildberries/fintech/dbo/common/domain/model/TermChronoUnit.java` - enum

| Field | JSON | Type |
|---|---|---|
| `DAY` | `DAY` | enum |
| `MONTH` | `MONTH` | enum |
| `YEAR` | `YEAR` | enum |

### `TextOrResource`

*Source:* `ru/wildberries/util/TextOrResource.java` - class

| Field | JSON | Type |
|---|---|---|
| - | - | - |

### `ThemedStringDto`

*Source:* `ru/wildberries/fintech/offer/alerts/data/models/ThemedStringDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `light` | `String` |
| `b` | `dark` | `String` |

### `TlsVersion`

*Source:* `okhttp3/TlsVersion.java` - enum

| Field | JSON | Type |
|---|---|---|
| `TLS_1_3` | `TLS_1_3` | enum |
| `TLS_1_2` | `TLS_1_2` | enum |
| `TLS_1_1` | `TLS_1_1` | enum |
| `TLS_1_0` | `TLS_1_0` | enum |
| `SSL_3_0` | `SSL_3_0` | enum |

### `TransactionDetailsInfoDto`

*Source:* `ru/wildberries/fintech/transfer/enteramount/c2c/data/TransactionDetailsInfoDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `PennyPrice` |
| `b` | `b` | `String` |
| `c` | `c` | `String` |
| `d` | `d` | `String` |
| `e` | `e` | `String` |
| `f` | `f` | `String` |
| `g` | `g` | `String` |
| `h` | `h` | `Integer` |
| `i` | `i` | `String` |
| `j` | `j` | `String` |
| `k` | `k` | `String` |
| `l` | `l` | `String` |
| `m` | `m` | `String` |
| `n` | `n` | `Lazy` |

### `TransactionInternalStatus`

*Source:* `ru/wildberries/withdrawal/data/model/TransactionInternalStatus.java` - enum

| Field | JSON | Type |
|---|---|---|
| `Failed` | `Failed` | enum |
| `InProcess` | `InProcess` | enum |
| `Successful` | `Successful` | enum |

### `TransactionOperationDetailsDto`

*Source:* `ru/wildberries/fintech/transfer/confirmation/data/sbp/TransactionOperationDetailsDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `title` | `String` |
| `b` | `status` | `StatusDto` |
| `c` | `date` | `OffsetDateTime` |
| `d` | `details` | `DetailsDto` |
| `e` | `reason` | `Integer` |
| `f` | `currency` | `String` |
| `g` | `amount` | `PennyPrice` |
| `h` | `direction` | `DirectionDto` |
| `i` | `err_code` | `ErrorCode` |
| `j` | `err_data` | `ErrorData` |
| `k` | `isSbp` | `Boolean` |

### `TransactionOperationDetailsOldDto`

*Source:* `ru/wildberries/fintech/transfer/confirmationold/data/sbp/TransactionOperationDetailsOldDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `title` | `String` |
| `b` | `status` | `StatusDto` |
| `c` | `date` | `OffsetDateTime` |
| `d` | `details` | `DetailsDto` |
| `e` | `reason` | `Integer` |
| `f` | `currency` | `String` |
| `g` | `amount` | `PennyPrice` |
| `h` | `direction` | `DirectionDto` |
| `i` | `err_code` | `ErrorCode` |
| `j` | `err_data` | `ErrorData` |
| `k` | `isSbp` | `Boolean` |

### `TransactionReceiptDto`

*Source:* `ru/wildberries/fintech/operationhistory/operationdetails/data/TransactionReceiptDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `link` | `String` |

### `TransactionReceiptRequestDto`

*Source:* `ru/wildberries/fintech/operationhistory/operationdetails/data/TransactionReceiptRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `txId` | `String` |
| `b` | `reportType` | `String` |
| `c` | `reason` | `String` |

### `TransactionStatus`

*Source:* `ru/wildberries/withdrawal/data/model/TransactionStatus.java` - enum

| Field | JSON | Type |
|---|---|---|
| `Created` | `Created` | enum |
| `Failed` | `Failed` | enum |
| `InProcess` | `InProcess` | enum |
| `InsufficientFunds` | `InsufficientFunds` | enum |
| `Returned` | `Returned` | enum |
| `Successful` | `Successful` | enum |

### `TransactionStatusDto`

*Source:* `ru/wildberries/fintech/sbp/me2mepull/impl/common/data/TransactionStatusDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `senderUserId` | `String` |
| `b` | `txId` | `String` |
| `c` | `amount` | `PennyPrice` |
| `d` | `status` | `String` |

### `TransferByPhoneStatusResponseDto`

*Source:* `ru/wildberries/withdrawal/data/model/TransferByPhoneStatusResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `txId` | `String` |
| `b` | `lastStatusId` | `TransactionStatus` |

### `TransferByPushRequestDto`

*Source:* `ru/wildberries/fintech/sbp/me2mepull/impl/common/data/TransferByPushRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `deviceFingerprint` | `DeviceFingerprintExtendedDto` |
| `b` | `isPermanentPermission` | `boolean` |

### `TransferEntryPointReceiverContactListDto`

*Source:* `ru/wildberries/fintech/transfersentrypoint/data/TransferEntryPointReceiverContactListDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `receivers` | `List` |

### `TransferInitializationRequestDto`

*Source:* `ru/wildberries/fintech/transfer/enteramount/common/data/TransferInitializationRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `txId` | `String` |
| `b` | `amount` | `PennyPrice` |
| `c` | `receiverBankId` | `String` |
| `d` | `receiverPhone` | `String` |
| `e` | `deviceFingerprint` | `DeviceFingerprintDto` |
| `f` | `seal` | `SealDTO` |
| `g` | `paymentPurpose` | `String` |

### `TransferInitializationResponseDto`

*Source:* `ru/wildberries/fintech/transfer/enteramount/common/data/TransferInitializationResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `pam` | `String` |

### `TransferInternalStatusResponseDto`

*Source:* `ru/wildberries/withdrawal/data/model/TransferInternalStatusResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `status` | `TransactionInternalStatus` |

### `TransferStatusResponseDto`

*Source:* `ru/wildberries/fintech/wbboost/management/dashboard/screens/transfer/confirmation/data/TransferStatusResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `status` | `String` |

### `TransferTargetSelectionPopularContactListDto`

*Source:* `ru/wildberries/fintech/transfer/transfertarget/data/TransferTargetSelectionPopularContactListDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `receivers` | `List` |

### `TransferWbBoostRequestDto`

*Source:* `ru/wildberries/fintech/wbboost/management/dashboard/screens/transfer/confirmation/data/TransferWbBoostRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `txId` | `String` |
| `b` | `creditId` | `String` |
| `c` | `amount` | `PennyPrice` |
| `d` | `currency` | `String` |
| `e` | `opType` | `int` |

### `TransferWbBoostResponseDto`

*Source:* `ru/wildberries/fintech/wbboost/management/dashboard/screens/transfer/confirmation/data/TransferWbBoostResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `id` | `String` |
| `b` | `status` | `String` |
| `c` | `date` | `String` |

### `Type`

*Source:* `ru/wildberries/data/db/giftcards/Type.java` - enum

| Field | JSON | Type |
|---|---|---|
| `Default` | `Default` | enum |
| `Physical` | `Physical` | enum |

### `u03`

*Source:* `defpackage/u03.java` - enum

| Field | JSON | Type |
|---|---|---|
| `html` | `html` | enum |
| `xml` | `xml` | enum |

### `UinPaymentConfirmDto`

*Source:* `ru/wildberries/fintech/transfer/uin/data/model/UinPaymentConfirmDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `id` | `String` |
| `b` | `upno` | `String` |
| `c` | `status` | `UinPaymentStatusDto` |
| `d` | `statusName` | `String` |
| `e` | `polling` | `UinPolling` |
| `f` | `errors` | `List` |

### `UinPaymentPrepareResponseDto`

*Source:* `ru/wildberries/fintech/transfer/uin/data/model/UinPaymentPrepareResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `uin` | `String` |

### `UinPaymentStatusDto`

*Source:* `ru/wildberries/fintech/transfer/uin/data/model/UinPaymentStatusDto.java` - enum

| Field | JSON | Type |
|---|---|---|
| `CANCELED` | `CANCELED` | enum |
| `ERROR` | `ERROR` | enum |
| `EXECUTED` | `EXECUTED` | enum |
| `PROCESSING` | `PROCESSING` | enum |
| `REFUSED` | `REFUSED` | enum |

### `UinPolling`

*Source:* `ru/wildberries/fintech/transfer/uin/data/model/UinPolling.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `ttl` | `long` |
| `b` | `delay` | `long` |

### `UnavailableReasonCode`

*Source:* `ru/wildberries/fintech/internationaltransfers/multitransfer/impl/entercard/data/UnavailableReasonCode.java` - enum

| Field | JSON | Type |
|---|---|---|
| `CountryMismatch` | `CountryMismatch` | enum |
| `NoAvailableCurrencies` | `NoAvailableCurrencies` | enum |
| `UnknownCardPaymentSystem` | `UnknownCardPaymentSystem` | enum |
| `UnknownCountry` | `UnknownCountry` | enum |

### `UniQrPaymentRequestDto`

*Source:* `ru/wildberries/walletpayqrcode/uniqr/data/model/UniQrPaymentRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `amount` | `PennyPrice` |
| `b` | `createSubscription` | `Boolean` |
| `c` | `deviceFingerprint` | `DeviceFingerprintExtendedDto` |
| `d` | `qrType` | `ServiceName` |
| `e` | `qrcID` | `String` |
| `f` | `seal` | `SealDTO` |
| `g` | `txID` | `String` |
| `h` | `userID` | `String` |

### `UniQrPaymentResponseDto`

*Source:* `ru/wildberries/walletpayqrcode/uniqr/data/model/UniQrPaymentResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `requestId` | `String` |
| `b` | `code` | `String` |
| `c` | `intTrxID` | `String` |
| `d` | `authCode` | `String` |
| `e` | `message` | `String` |

### `UniQrPaymentStatus`

*Source:* `ru/wildberries/walletpayqrcode/uniqr/data/model/UniQrPaymentStatus.java` - enum

| Field | JSON | Type |
|---|---|---|
| `FAILED` | `FAILED` | enum |
| `PENDING` | `PENDING` | enum |
| `SUCCEEDED` | `SUCCEEDED` | enum |

### `UniQrPaymentStatusResponseDto`

*Source:* `ru/wildberries/walletpayqrcode/uniqr/data/model/UniQrPaymentStatusResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `accountNumber` | `String` |
| `b` | `legalEntityName` | `String` |
| `c` | `memberId` | `String` |
| `d` | `operationDateTime` | `OffsetDateTime` |
| `e` | `paymentPurpose` | `String` |
| `f` | `paymentStatus` | `UniQrPaymentStatus` |
| `g` | `qrType` | `String` |
| `h` | `receiverBankAccount` | `String` |
| `i` | `receiverBankName` | `String` |
| `j` | `redirectUrl` | `String` |
| `k` | `statusCode` | `String` |
| `l` | `statusInfo` | `String` |
| `m` | `trxId` | `String` |

### `UpdateAddressRequestDto`

*Source:* `ru/wildberries/fintech/account/onboarding/pickaddress/intro/data/UpdateAddressRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `challenge_id` | `String` |
| `b` | `challenge_type` | `String` |
| `c` | `update_values` | `List` |

### `UpdateAddressResponseDto`

*Source:* `ru/wildberries/fintech/account/onboarding/pickaddress/intro/data/UpdateAddressResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `status` | `String` |
| `b` | `params` | `JsonObject` |

### `UpdateBirthDateRequestDto`

*Source:* `ru/wildberries/fintech/account/onboarding/identification/mtsid/birthdateselection/domain/UpdateBirthDateRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `challenge_id` | `String` |
| `b` | `challenge_type` | `String` |
| `c` | `update_values` | `List` |

### `UpdateBirthDateResponseDto`

*Source:* `ru/wildberries/fintech/account/onboarding/identification/mtsid/birthdateselection/data/UpdateBirthDateResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `status` | `String` |
| `b` | `params` | `JsonObject` |

### `UpdateCardStatusRequestDto`

*Source:* `ru/wildberries/fintech/bankcard/details/common/data/UpdateCardStatusRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `cardId` | `long` |
| `b` | `status` | `String` |

### `UpdateChallengeRequestDto`

*Source:* `ru/wildberries/fintech/account/onboarding/common/data/UpdateChallengeRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `challenge_id` | `String` |
| `b` | `challenge_type` | `String` |
| `c` | `update_values` | `List` |

### `UpdateChallengeResponseDto`

*Source:* `ru/wildberries/fintech/account/onboarding/common/data/UpdateChallengeResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `status` | `String` |
| `b` | `params` | `JsonObject` |

### `uq9`

*Source:* `defpackage/uq9.java` - class

| Field | JSON | Type |
|---|---|---|
| `k` | `k` | `boolean` |

### `Uri`

*Source:* `coil3/Uri.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `String` |
| `b` | `b` | `String` |
| `c` | `c` | `String` |
| `d` | `d` | `String` |
| `e` | `e` | `String` |

### `User`

*Source:* `ru/wildberries/domain/user/User.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `int` |
| `b` | `b` | `String` |
| `c` | `c` | `String` |
| `d` | `d` | `String` |
| `e` | `e` | `String` |
| `f` | `f` | `String` |

### `UserInfoDto`

*Source:* `spay/sdk/data/dto/response/UserInfoDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `firstName` | `firstName` | `String` |
| `gender` | `gender` | `Integer` |
| `lastName` | `lastName` | `String` |
| `mobilePhone` | `mobilePhone` | `String` |

### `UserRelationDetailsDto`

*Source:* `ru/wildberries/fintech/acceptor/data/details/model/UserRelationDetailsDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `updated_at` | `OffsetDateTime` |
| `b` | `relation_id` | `String` |
| `c` | `categories` | `List` |
| `d` | `status` | `RelationStatusDto` |
| `e` | `acceptor` | `PersonInfoDto` |
| `f` | `dependent` | `PersonInfoDto` |

### `UsersRelationStateDto`

*Source:* `ru/wildberries/fintech/acceptor/data/relations/model/UsersRelationStateDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `acceptor` | `RelationParticipantDto` |
| `b` | `dependents` | `List` |
| `c` | `alerts` | `List` |

### `v03`

*Source:* `defpackage/v03.java` - enum

| Field | JSON | Type |
|---|---|---|
| `limitedQuirks` | `limitedQuirks` | enum |
| `noQuirks` | `noQuirks` | enum |
| `quirks` | `quirks` | enum |

### `ValidatePinRequestDto`

*Source:* `ru/wildberries/securezone/enter/setpin/data/ValidatePinRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `encrypted_pin` | `String` |

### `ValidatePinResponseDto`

*Source:* `ru/wildberries/securezone/enter/setpin/data/ValidatePinResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `status` | `Status` |
| `b` | `errors` | `List` |

### `ValidateWithdrawMethodsDto`

*Source:* `ru/wildberries/fintech/moneybox/impl/common/data/ValidateWithdrawMethodsDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `deviceFingerprint` | `DeviceFingerprintExtendedDto` |
| `b` | `withdrawMethodType` | `String` |
| `c` | `bank` | `String` |
| `d` | `bik` | `String` |
| `e` | `account` | `String` |

### `VerifyOtpRequestDto`

*Source:* `ru/wildberries/fintech/creditrating/signature/data/VerifyOtpRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `otpId` | `String` |
| `b` | `otpDate` | `long` |

### `VerifySignedRequestDto`

*Source:* `ru/wildberries/fintech/creditrating/signature/data/VerifySignedRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `processId` | `String` |
| `b` | `signDate` | `long` |
| `c` | `deviceId` | `String` |
| `d` | `sessionId` | `String` |
| `e` | `signLogParams` | `SignLogParams` |
| `f` | `otpId` | `String` |
| `g` | `agreements` | `List` |

### `vz9`

*Source:* `defpackage/vz9.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `q87` |
| `b` | `b` | `om1` |
| `c` | `c` | `zq9` |
| `d` | `d` | `w03` |
| `e` | `e` | `ArrayList` |
| `f` | `f` | `String` |
| `g` | `g` | `dt1` |
| `h` | `h` | `m87` |
| `i` | `i` | `gj9` |
| `j` | `j` | `rq9` |
| `k` | `k` | `qq9` |

### `w03`

*Source:* `defpackage/w03.java` - class

| Field | JSON | Type |
|---|---|---|
| `j` | `j` | `a` |
| `k` | `k` | `q87` |
| `l` | `l` | `v03` |

### `WalletCashbackHowToResponseDto`

*Source:* `ru/wildberries/walletcashback/walletcashbackscreen/data/WalletCashbackHowToResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `widget` | `Widget` |
| `b` | `bottomSheet` | `BottomSheet` |

### `WalletClientCommandCreateDto`

*Source:* `ru/wildberries/fintech/replenish/auto/impl/data/dto/WalletClientCommandCreateDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `command` | `WalletClientCommandDto` |

### `WalletClientCommandCreateRequestDto`

*Source:* `ru/wildberries/fintech/replenish/auto/impl/data/dto/WalletClientCommandCreateRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `bankId` | `String` |
| `b` | `commandId` | `String` |
| `c` | `deviceFingerprint` | `DeviceFingerprintExtendedDto` |
| `d` | `seal` | `SealDTO` |
| `e` | `type` | `WalletClientCommandTypeDto` |
| `f` | `fixedBalanceAmount` | `PennyPrice` |
| `g` | `recurringPaymentAmount` | `PennyPrice` |
| `h` | `recurringPaymentDay` | `Integer` |

### `WalletClientCommandDeleteRequestDto`

*Source:* `ru/wildberries/fintech/replenish/auto/impl/data/dto/WalletClientCommandDeleteRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `seal` | `SealDTO` |

### `WalletClientCommandDto`

*Source:* `ru/wildberries/fintech/replenish/auto/impl/data/dto/WalletClientCommandDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `attempts` | `Integer` |
| `b` | `bankId` | `String` |
| `c` | `fixedBalanceAmount` | `PennyPrice` |
| `d` | `id` | `String` |
| `e` | `reason` | `Reason` |
| `f` | `recurringPaymentAmount` | `PennyPrice` |
| `g` | `recurringPaymentDay` | `Integer` |
| `h` | `testOperationTime` | `Integer` |
| `i` | `status` | `Status` |
| `j` | `type` | `WalletClientCommandTypeDto` |

### `WalletClientCommandEditDto`

*Source:* `ru/wildberries/fintech/replenish/auto/impl/data/dto/WalletClientCommandEditDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `command` | `WalletClientCommandDto` |

### `WalletClientCommandEditRequestDto`

*Source:* `ru/wildberries/fintech/replenish/auto/impl/data/dto/WalletClientCommandEditRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `seal` | `SealDTO` |
| `b` | `fixedBalanceAmount` | `PennyPrice` |
| `c` | `recurringPaymentAmount` | `PennyPrice` |
| `d` | `recurringPaymentDay` | `Integer` |

### `WalletClientCommandListDto`

*Source:* `ru/wildberries/fintech/replenish/auto/impl/data/dto/WalletClientCommandListDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `availablePromotions` | `List` |
| `b` | `commands` | `List` |

### `WalletClientCommandTypeDto`

*Source:* `ru/wildberries/fintech/replenish/auto/impl/data/dto/WalletClientCommandTypeDto.java` - enum

| Field | JSON | Type |
|---|---|---|
| `BALANCE` | `BALANCE` | enum |
| `PAYMENT` | `PAYMENT` | enum |
| `RECURRING` | `RECURRING` | enum |

### `WalletFunctionalityAvailability`

*Source:* `ru/wildberries/fintech/wallet/status/api/domain/model/WalletFunctionalityAvailability.java` - enum

| Field | JSON | Type |
|---|---|---|
| `BY` | `BY` | enum |
| `NONE` | `NONE` | enum |
| `RU` | `RU` | enum |

### `WalletLimits`

*Source:* `ru/wildberries/fintech/wallet/limits/api/domain/model/WalletLimits.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `Limits` |
| `b` | `b` | `Limits` |
| `c` | `c` | `Limits` |

### `WalletServiceListDto`

*Source:* `ru/wildberries/fintech/paidnotifications/impl/data/dto/WalletServiceListDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `services` | `List` |

### `WalletServiceStatusDto`

*Source:* `ru/wildberries/fintech/paidnotifications/impl/data/dto/WalletServiceStatusDto.java` - enum

| Field | JSON | Type |
|---|---|---|
| `Active` | `Active` | enum |
| `Blocked` | `Blocked` | enum |
| `Inactive` | `Inactive` | enum |
| `Pending` | `Pending` | enum |

### `WalletServiceStatusRequestDto`

*Source:* `ru/wildberries/fintech/paidnotifications/impl/data/dto/WalletServiceStatusRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `status` | `WalletServiceStatusDto` |
| `b` | `deviceFingerprint` | `DeviceFingerprintExtendedDto` |
| `c` | `seal` | `SealDTO` |

### `WalletStatusDto`

*Source:* `ru/wildberries/fintech/wallet/status/impl/data/model/WalletStatusDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `id` | `String` |
| `b` | `state` | `String` |
| `c` | `openingState` | `String` |
| `d` | `upgradeFrom` | `String` |
| `e` | `error` | `String` |
| `f` | `kind` | `String` |
| `g` | `accountOnboardingPassed` | `Boolean` |
| `h` | `stateDescription` | `Integer` |
| `i` | `openRejectDescription` | `Integer` |
| `j` | `feedback` | `String` |

### `WalletTypeRequest`

*Source:* `ru/wildberries/fintech/dashboard/impl/data/model/WalletTypeRequest.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `walletType` | `String` |
| `b` | `state` | `String` |
| `c` | `anonymousTargetDiscount` | `Integer` |
| `d` | `verifiedTargetDiscount` | `Integer` |
| `e` | `accountTargetDiscount` | `Integer` |
| `f` | `currentDiscount` | `Integer` |

### `WbBank`

*Source:* `ru/wildberries/fintech/replenish/me2me/api/domain/bank/WbBank.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `String` |
| `b` | `b` | `String` |
| `c` | `c` | `String` |
| `d` | `d` | `String` |

### `WbBankDTO`

*Source:* `ru/wildberries/fintech/replenish/me2me/impl/data/WbBankDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `receiverUserID` | `String` |
| `b` | `receiverPAM` | `String` |
| `c` | `id` | `String` |
| `d` | `image` | `String` |

### `WbBoostApplicationBannerRequestDto`

*Source:* `ru/wildberries/fintech/wbboost/application/banner/data/WbBoostApplicationBannerRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `productName` | `String` |
| `b` | `offerPlace` | `String` |

### `WbBoostApplicationBannerResponseDto`

*Source:* `ru/wildberries/fintech/wbboost/application/banner/data/WbBoostApplicationBannerResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `offer` | `Offer` |

### `WbBoostCancelFrozenAmountRequestDto`

*Source:* `ru/wildberries/fintech/wbboost/application/decline/user/data/WbBoostCancelFrozenAmountRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `application_id` | `String` |

### `WbBoostCancelFrozenAmountResponseDto`

*Source:* `ru/wildberries/fintech/wbboost/application/decline/user/data/WbBoostCancelFrozenAmountResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `application_id` | `String` |
| `b` | `client_state` | `String` |

### `WbBoostDashboardDebtDetailsResponseDto`

*Source:* `ru/wildberries/fintech/wbboost/management/dashboard/screens/modal/debt/data/WbBoostDashboardDebtDetailsResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `title` | `String` |
| `b` | `subtitle` | `String` |
| `c` | `details` | `List` |
| `d` | `total` | `Total` |
| `e` | `button` | `Button` |

### `WbBoostDetailsResponse`

*Source:* `ru/wildberries/fintech/wbboost/management/entrypoint/primarymoney/data/WbBoostDetailsResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `wb_boost_products` | `List` |

### `WbBoostDocumentDownloadResponseDto`

*Source:* `ru/wildberries/fintech/wbboost/application/incomedataandsigning/data/WbBoostDocumentDownloadResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `link` | `String` |

### `WbBoostGetSignProcessResponseDto`

*Source:* `ru/wildberries/fintech/wbboost/management/dashboard/screens/termination/signdocuments/data/WbBoostGetSignProcessResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `status` | `String` |
| `b` | `operationType` | `String` |
| `c` | `documents` | `List` |
| `d` | `agreements` | `List` |

### `WbBoostPostAddressSuggestRequestDto`

*Source:* `ru/wildberries/fintech/wbboost/application/organization/address/search/data/WbBoostPostAddressSuggestRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `query` | `String` |
| `b` | `count` | `int` |
| `c` | `division` | `String` |
| `d` | `from_bound` | `Bound` |
| `e` | `to_bound` | `Bound` |
| `f` | `language` | `String` |

### `WbBoostPostAddressSuggestResponseDto`

*Source:* `ru/wildberries/fintech/wbboost/application/organization/address/search/data/WbBoostPostAddressSuggestResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `suggestions` | `List` |

### `WbBoostPostSearchOrganizationRequestDto`

*Source:* `ru/wildberries/fintech/wbboost/application/organization/searchorganization/data/WbBoostPostSearchOrganizationRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `query` | `String` |
| `b` | `count` | `int` |

### `WbBoostPostSearchOrganizationResponseDto`

*Source:* `ru/wildberries/fintech/wbboost/application/organization/searchorganization/data/WbBoostPostSearchOrganizationResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `suggestions` | `List` |

### `WbBoostVerifyOtpRequestDto`

*Source:* `ru/wildberries/fintech/wbboost/management/dashboard/screens/termination/signdocuments/data/WbBoostVerifyOtpRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `otpId` | `String` |
| `b` | `otpDate` | `long` |

### `WbBoostVerifySignedDocumentsRequestDto`

*Source:* `ru/wildberries/fintech/wbboost/management/dashboard/screens/termination/signdocuments/data/WbBoostVerifySignedDocumentsRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `processId` | `String` |
| `b` | `signDate` | `long` |
| `c` | `deviceId` | `String` |
| `d` | `sessionId` | `String` |
| `e` | `otpId` | `String` |
| `f` | `signLogParams` | `SignLogParams` |
| `g` | `documents` | `List` |

### `WbEmployeeInfoDto`

*Source:* `ru/wildberries/fintech/internationaltransfers/impl/common/data/WbEmployeeInfoDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `employee_id` | `String` |
| `b` | `employee_is_fired` | `Boolean` |

### `WbResponse`

*Source:* `com/wildberries/ru/network/WbResponse.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `Response` |

### `WbWalletErrorDTO`

*Source:* `ru/wildberries/fintech/sbp/me2mepull/impl/common/data/WbWalletErrorDTO.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `err_code` | `ErrorCode` |
| `b` | `err_data` | `ErrorData` |

### `WithdrawalCardsResponseDto`

*Source:* `ru/wildberries/fintech/transfersentrypoint/data/WithdrawalCardsResponseDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `cards` | `List` |
| `b` | `available_withdrawal_types` | `List` |

### `WithdrawRequestDto`

*Source:* `ru/wildberries/fintech/moneybox/impl/common/data/WithdrawRequestDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `idempotencyKey` | `String` |
| `b` | `amount` | `AmountWithdrawal` |
| `c` | `deviceFingerprint` | `DeviceFingerprintExtendedDto` |
| `d` | `withdrawId` | `String` |
| `e` | `newWithdraw` | `NewWithdraw` |

### `YesterdayDto`

*Source:* `ru/wildberries/fintech/account/interest/impl/common/data/YesterdayDto.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `amount` | `PennyPrice` |

### `zi3`

*Source:* `defpackage/zi3.java` - class

| Field | JSON | Type |
|---|---|---|
| `b` | `b` | `Object` |
| `c` | `c` | `Object` |

### `zq9`

*Source:* `defpackage/zq9.java` - class

| Field | JSON | Type |
|---|---|---|
| `a` | `a` | `om1` |
| `b` | `b` | `l87` |
| `g` | `g` | `u03` |
| `h` | `h` | `rq9` |
| `i` | `i` | `qq9` |
| `j` | `j` | `sq9` |
| `n` | `n` | `uq9` |
| `o` | `o` | `String` |
| `p` | `p` | `String` |
| `q` | `q` | `int` |
| `c` | `c` | `qt9` |
| `d` | `d` | `dt1` |
| `e` | `e` | `boolean` |
| `f` | `f` | `zi3` |
| `k` | `k` | `mq9` |
| `l` | `l` | `oq9` |
| `m` | `m` | `nq9` |
| `r` | `r` | `int` |
| `s` | `s` | `int[]` |
| `t` | `t` | `int[]` |

## 7. Retrofit annotation legend

R8 renamed Retrofit's annotation classes. The mapping was reconstructed from the decompiled Retrofit `RequestFactory`/`ServiceMethod` (`defpackage.nu8`, recovered with `--show-bad-code`) where each annotation is dispatched by an `instanceof` chain calling `parseHttpMethodAndPath("<VERB>", ...)` or a parameter handler (`@Path` placeholder validation, `@QueryMap` Map<String, ...> checks, `@Body` multiple-body check, etc.).

| Obfuscated | Retrofit annotation | Evidence |
|---|---|---|
| `@w34` | `@GET` | `parseHttpMethodAndPath("GET", value, false)` |
| `@n57` | `@POST` | `parseHttpMethodAndPath("POST", value, true)` |
| `@q57` | `@PUT` | `parseHttpMethodAndPath("PUT", value, true)` |
| `@gf2` | `@DELETE` | `parseHttpMethodAndPath("DELETE", value, false)` |
| `@h57` | `@PATCH` | `parseHttpMethodAndPath("PATCH", value, true)` |
| `@l94` | `@HEAD` | `parseHttpMethodAndPath("HEAD", value, false)` |
| `@js6` | `@OPTIONS` | `parseHttpMethodAndPath("OPTIONS", value, false)` |
| `@p94` | `@HTTP` | members `method()`, `path()`, `hasBody()` |
| `@oa4` | `@Headers` | `String[] value()`; parses `Name: Value` pairs |
| `@h97` | `@Path` | `value()` + `encoded()`; checks `{placeholder}` in URL |
| `@fw7` | `@Query` | `value()` + `encoded()`; appends to query string |
| `@hw7` | `@QueryName` | `encoded()` only; no name |
| `@gw7` | `@QueryMap` | `encoded()`; parameter must be `Map<String, ...>` |
| `@ga4` | `@Header` | `value()`; header name |
| `@ma4` | `@HeaderMap` | parameter must be `Map<String, ...>` |
| `@vn3` | `@Field` | `value()` + `encoded()`; requires form encoding |
| `@yn3` | `@FieldMap` | requires form encoding |
| `@w87` | `@Part` | `value()` + `encoding()`; requires multipart |
| `@x87` | `@PartMap` | `encoding()`; requires multipart |
| `@by0` | `@Body` | no members; single body check |
| `@v8a` | `@Url` | no members; `HttpUrl`/`String`/`URI` parameters |
| `@cj9` | `@Tag` | no members; duplicate-tag check |
| `@py3` | `@Multipart` | sets multipart flag; conflicts with form encoding |
| `@ph6` | `@FormUrlEncoded` | sets form-encoded flag; conflicts with multipart |
| `@m19` | `@SkipCallbackExecutor` | checked by the call-adapter factory `un2`; not used on any service method |

`@Streaming` is not present in this build (its class was removed by R8 as unused). Non-Retrofit annotation classes with similar shapes (e.g. `@fu8` = Gson `@SerializedName`, `@gx0` from Firebase, `@m19`-adjacent converter annotations) are not part of the HTTP mapping.

## 8. Caveats

- Static analysis of one APK build (`7.9.4002-rustore`). Paths, host specs, DTO types and header names are exact string constants from the code, but which host serves a given path is only as good as the `ServerUrls.Spec` reference found in the same method (or class constructor).
- The jadx decompilation of the 10 dex files emitted 87,319 source files. About 4,200 class entries (~3%) could not be emitted (per-dex error counts range from 19 to 75 plus known jadx `codeCache` NPEs); endpoints or DTOs declared only in those classes may be missing.
- Production base URLs are supplied by remote configuration at runtime and are not present in the APK; the table in section 3 shows spec keys and stage override URLs. Several hosts therefore have no hardcoded URL.
- `{}` marks a dynamic path segment whose runtime value is a method argument; 25 catalog rows have no recoverable path at all and are marked *(dynamic URL)*.
- Module names are package-derived because Kotlin `@Metadata` was stripped by R8. Interface names are the decompiled class names and are build-specific.
- DTO field names are obfuscated. JSON names come from `PluginGeneratedSerialDescriptor` element names; the field-to-JSON mapping uses the synthetic serialization constructor when it survived, otherwise declaration order. 13 referenced types are marker interfaces, sealed-class holders or enums whose members could not be recovered and are listed with an empty schema; nested sealed variants (e.g. `OffersResponseDto.V1`) are described inside their enclosing type.
- Only HTTP endpoints in the app's own banking layer and in bundled Retrofit SDK interfaces are catalogued. Internal endpoints of third-party SDKs (analytics, crash reporting, maps, ML) are out of scope beyond the hosts listed in section 3.
- No credential is reproduced: tokens, validation keys, HMAC keys and certificate bodies are described by role only.
