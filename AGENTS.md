# AGENTS.md - Documenting bank APIs from Android APKs

This repository holds reverse-engineered API notes for banking Android apps. Each bank gets
exactly one document at the repository root: `<bank>.md` (e.g. `alfa-bank.md`). Every such
document MUST follow the same structure and notation so that banks can be compared side by side
and machine-read. This file describes the process and the format contract.

## 1. Deliverables and definition of done

For an APK `<bank>.apk`:

1. `<bank>.md` at the repository root, following section 4 of this file exactly.
2. Every HTTP endpoint found in the app's own code and bundled SDKs is listed (no filtering
   by importance, no "top 100").
3. Each endpoint row states: HTTP verb, path, path/query/header parameters with types and
   nullability, request body/part type, static headers, method flags, and response type.
4. Every request/response type referenced by an endpoint has a schema section (fields, JSON
   names, types), reachable transitively through field types.
5. A "Retrofit annotation legend" section documents the per-APK obfuscated annotation names.
6. Nothing that can act as a credential (tokens, keys, device secrets) is reproduced - only
   their role is described.

## 2. Tooling and workspace

Work in `/tmp/opencode/<bank>` (never in the repository, never in the generic system temp dir).
Required tools: `unzip`, `strings`, `python3`, `java` (11+), and **jadx** (1.5.x is known good):

```bash
# one-time: get jadx (check the latest release tag on GitHub)
curl -sL -o /tmp/opencode/jadx.zip \
  https://github.com/skylot/jadx/releases/download/v1.5.1/jadx-1.5.1.zip
mkdir -p /tmp/opencode/jadx && cd /tmp/opencode/jadx && unzip -o -q ../jadx.zip
```

Optional: `androguard` (install into a venv - system Python refuses `pip install` with PEP 668)
for resource-table inspection. `apktool` is an acceptable alternative for resources.

Never commit decompiled sources or extracted assets to this repository; only `<bank>.md`.

## 3. Process

### Step 1 - Inventory

```bash
ls -lh <bank>.apk && file <bank>.apk
mkdir -p /tmp/opencode/<bank> && cd /tmp/opencode/<bank>
unzip -o -q /path/to/<bank>.apk
ls *.dex | wc -l            # multidex?
ls assets res lib          # config files, native libs, resources
```

Record package id, `versionName`, `versionCode`, `minSdk`/`targetSdk` (readable from
`AndroidManifest.xml` after jadx, or via androguard).

### Step 2 - Decompile

```bash
cd /tmp/opencode/jadx
JAVA_OPTS="-Xmx6g" ./bin/jadx -d /tmp/opencode/<bank>-src --no-res \
  --threads-count 8 /path/to/<bank>.apk
# resources only, if you need res/values strings later:
JAVA_OPTS="-Xmx4g" ./bin/jadx -d /tmp/opencode/<bank>-res --no-src /path/to/<bank>.apk
```

jadx reports decompilation errors per class; a few hundred errors on a 150 MB APK is normal.
Do not silently drop classes that failed - note them in the caveats section.

### Step 2b - Raw string pass (hosts, URLs, magic constants)

```bash
for f in classes*.dex; do strings -n 6 "$f"; done > strings-all.txt
grep -E 'https?://' strings-all.txt | sort -u            # hosts / base URLs
grep -E '^(/|v[0-9]/|api/)' strings-all.txt | sort -u    # path fragments
```

In dex files each string is prefixed by its ULEB128 length byte, so a leading stray character
(e.g. `'https://...`) is normal. Filter the noise (W3C, Google, Apache, Kotlin, Huawei, OkHttp,
static HTML blobs) by context, not by discarding anything that looks unfamiliar.

### Step 3 - Identify the networking stack and the obfuscated annotations

The app is almost certainly OkHttp + Retrofit (possibly Gson/Moshi/kotlinx-serialization).
R8/ProGuard may rename Retrofit's annotations, so **never hardcode the names from another bank's
document** (e.g. Alfa's `@s5h`) - re-derive them for each APK.

1. Find `retrofit2/Retrofit.java` (or a repackaged equivalent) in the sources; its presence
   confirms Retrofit.
2. Find annotation declarations: `grep -rn 'public @interface' <src>`. Retrofit annotation
   copies are plain `@Retention(RUNTIME)` annotations with members from this table:

| Members | Retrofit annotation candidates |
|---|---|
| `String value() default ""` | `@GET`, `@POST`, `@PUT`, `@DELETE`, `@PATCH`, `@HEAD`, `@OPTIONS`, `@Header` |
| `String value()` + `boolean encoded()` | `@Path`, `@Query`, `@QueryName`, `@Field` |
| `String value()` + `boolean allowUnsafeNonAsciiValues()` | `@Header` (Retrofit 2.9+) |
| `String value() default ""` + `String encoding() default "binary"` | `@Part` |
| `String[] value()` + `boolean allowUnsafeNonAsciiValues()` | `@Headers` |
| no members | `@Body`, `@Url`, `@Multipart`, `@Streaming`, `@FormUrlEncoded` |

3. Decide by use sites (frequency + semantics), and write the evidence into the legend:
   - the most frequent method annotation is `@GET`; confirm `@POST`/`@PUT`/`@PATCH`/`@DELETE`
     with a generic client interface if present (an interface with one method per verb taking
     `@Url`, `@Body`, `@QueryMap` makes the mapping trivial and unambiguous);
   - `@Path`: the annotation value equals a `{placeholder}` in the path;
   - `@Query`: not a placeholder; ends up in the query string; `@QueryMap` applies to
     `Map<String, String>`;
   - `@Header`: value looks like an HTTP header (`UPPER-CASE-WITH-DASHES`), parameter is
     `String`/`boolean`/`int`;
   - `@Body`: no-member annotation on the payload object, usually right before
     `Continuation<? super T>`;
   - `@Url`: `String` parameter on a method with no path value;
   - `@Multipart` + `@Part`: upload methods;
   - `@Streaming`: method returning `ResponseBody`/`Response<ResponseBody>`.
4. If the app is *not* obfuscated, `retrofit2.http.*` names are used directly - skip inference
   but still document the legend ("names are not obfuscated").

### Step 4 - Hosts and base URLs

Collect every `HttpUrl.get(...)`/`baseUrl(...)` constant and the strings from Step 2b. Group them:

- primary API host(s) and each path prefix (`/mobile/api/`, `/mobile-public/api/`,
  `/mobile/restricted/`, chat/websocket hosts, auth/passport hosts, ...);
- per-domain hosts (investment, digital assets, open-banking/money-box, statements, push,
  anti-fraud, metrics, crash reporting, QR/payment links, test/debug twins);
- static/web-flow hosts that are not APIs - list them separately or omit with a note.

Document each in the Hosts table with purpose + evidence file. If a host is built from parts at
runtime, say so. Also look for host allow-lists used by interceptors (`*.alfabank.ru` style).

### Step 5 - Common headers, auth, interceptors

Find OkHttp `Interceptor` implementations (`grep -rn 'implements Interceptor'`). For each,
record the headers it adds, e.g. device info (`DEVICE-ID`, `APP-VERSION`, `OS-VERSION`),
`Authorization: Bearer`, tracing (`X-B3-*`), timezone, UI-container tags, protocol headers.
Record the token model: storage keys, relaying parties/clients, refresh trigger (HTTP 419/401),
passport/auth hosts, device-secret/passcode headers, pinning (TrustKit/pin-set), attestation.
Describe secrets by role only.

### Step 6 - Parse the endpoint catalog

Write a parser (Python is fine) over the decompiled sources:

- Walk all `.java` files. For each method declaration line that ends with `;`, collect the
  preceding `@...` lines and the inline parameter annotations.
- Keep methods carrying a verb annotation. Extract verb, path, method annotations, and for
  each parameter: annotation kind (`path`, `query`, `query-map`, `header`, `body`, `part`,
  `url`), annotation value (parameter/header name), Java type, nullability (`@Nullable`).
- Response type: the method return type; unwrap `Single`, `Observable`, `Flowable`, `Maybe`,
  `Call`, `Response`, `Deferred`, `Flow`; for `suspend` functions (`Object` return) use the
  `Continuation<? super T>` parameter's `T`; trim an unbalanced trailing `>` left by
  `Continuation<...>`.
- Module/group: Kotlin `@Metadata` keeps the original module name as the last
  `"<name>_release"` string in `d2`. Use it. For third-party SDKs without metadata, use the
  interface/package name and an override map (document the inference).
- Parameter names: `@Path`/`@Query`/`@Header` values are already semantic. The Kotlin
  metadata `d2` array also contains original parameter names if needed for `@Body`.
- Deduplicate nothing: two interfaces may legitimately declare the same path.

Emit an intermediate JSON (`endpoints.json`) with one object per endpoint so the document
generator is deterministic and re-runnable.

### Step 7 - Resolve DTO schemas

- Build an index: simple class name -> source files. Parse each file's `import` statements to
  disambiguate identical simple names (duplicates are common in big apps: `AccountDto` may
  exist in several packages - prefer the import used by the interface, else app packages over
  libraries, and always print the source path).
- Collect types referenced by endpoints (response, body, part). Walk field types transitively.
- Parse fields at class-body indentation (`^\s{4}` in jadx output): type, name, and
  `@SerialName("...")`/`@SerializedName("...")` on the preceding lines (last one wins; look at
  the current member only, not the previous one).
- Enums: list constants with their `@SerializedName` wire values when available.
- Skip framework noise (`INSTANCE`, `Companion`, `$VALUES`, static int constants) and
  library-package classes in the appendix.
- Emit `dtos.json`.

### Step 8 - Generate `<bank>.md`

Assemble the document from the JSON intermediates plus hand-written overview/hosts/headers
sections. Deterministic ordering:

- modules: alphabetical, with the catch-all `other` module last;
- interfaces inside a module: by endpoint count (desc), then name;
- endpoints inside an interface: source order;
- DTO appendix: case-insensitive alphabetical.

### Step 9 - Verification

- Parsed endpoint count equals the number of verb-annotation occurrences in the sources.
  Double-check no-argument annotations (`@GET` with no path) are counted - a `grep '@GET\('`
  style check undercounts and is wrong.
- Row count in the document equals the parsed count
  (`grep -cE '^\| (GET|POST|PUT|DELETE|PATCH) \|' <bank>.md`).
- Spot-check 3-5 endpoints against the source file.
- Every endpoint with a body/response type has a schema section (or is a primitive/`Unit`).
- No unescaped `|` inside table cells (escape as `\|`).
- The document renders: table rows have consistent column counts per table.

## 4. Document format contract (must match `alfa-bank.md`)

Section order and headings:

1. Title: `# <Bank> Android app (\`<bank>.apk\`) - reverse-engineering notes`
2. One intro paragraph, then a two-column facts table with rows: App package, Version, SDK,
   APK, Endpoints catalogued (with per-verb counts), Interfaces, Feature modules, DTO schemas,
   Tooling.
3. A blockquote: paths are exactly as in the annotations, relative to the Retrofit base URL,
   `{placeholder}` = path parameter.
4. `## Contents` - numbered links to sections 1-8.
5. `## 1. App overview and obfuscation` - architecture, R8/obfuscation notes, metadata, scope.
6. `## 2. Transport stack` - OkHttp/Retrofit, Rx/coroutines, WebSocket, SSE, pinning.
7. `## 3. Hosts and base URLs` - table `| Base URL | Purpose | Evidence in code |`.
8. `## 4. Common headers, auth and interceptors`
   - `### 4.1 Headers added globally` - table `| Header | Value |`
   - `### 4.2 Authentication model` - bullets: token storage, relaying parties, refresh
     (419/401), passport hosts, device secrets/signing.
9. `## 5. Endpoint catalog`
   - Legend bullets for Verb / Path / Params.
   - Quick stats table `| Module | Endpoints | Interfaces |` where the module name links to
     its section anchor.
   - For each module: `### 5.<N> \`<module>\` (<n> endpoint(s))`, then per interface
     `#### \`<Interface>\``, `*Source:* \`<path>\``, and a table:

     ```
     | Verb | Path | Params / body / headers | Response |
     |---|---|---|---|
     ```

     Params cell notation, `<br>`-separated, in this order: `path: \`name\` (\`Type\`)`,
     `query: \`name\` (\`Type\`)`, `query-map: \`Type\``, `header: \`NAME\` (\`Type\`)`,
     `body: \`Type\``, `part: \`Type\``, `url: dynamic (\`@Url\`)`,
     `[multipart]`/`[streaming]`/`[form-urlencoded]`, `hdr: \`Header: value\``.
     Nullable types get a `?` suffix after the type's closing backtick, e.g.
     `query: \`project\` (\`String\`?)`. Empty cell: `-`. Dynamic path: `*(dynamic URL)*`.
     Every type and every parameter/header name is wrapped in backticks; the response
     column is a single backticked type.
10. `## 6. DTO schemas` - intro, then per type: `### \`Name\``, source path + kind line,
    table `| Field | JSON | Type |` (JSON = serialized name or field name; enum rows use
    `enum` as type).
11. `## 7. Retrofit annotation legend` - table `| Obfuscated | Retrofit annotation | Evidence |`
    plus a note for non-Retrofit annotations.
12. `## 8. Caveats` - one build only, base URL not resolved per interface, obfuscated names
    build-specific, dynamic-URL endpoints, no secrets reproduced, dex classes that failed to
    decompile.

Invariants: the same table columns, the same notation tokens, the same section numbering.
A reader must be able to diff two bank documents section by section.

## 5. Repository conventions

- `alfa-bank.apk` and `alfa-bank.md` live at the root; do the same for every bank:
  `<bank>.apk` (input, if present) and `<bank>.md` (output).
- One document per bank; never merge two banks into one file.
- Keep parser/generator scripts out of the repository unless asked - the intermediate JSON
  lives in the scratch workspace.
- Never put credentials, tokens, private keys or full certificate bodies into a document.
- Treat all decompiled sources as disposable scratch data; re-derive them from the APK.
