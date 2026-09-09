# IMD data & API access — investigation record

**Investigated:** 2026-09-07, from this machine, against live IMD infrastructure.
**Method:** direct HTTP probes (`curl`) plus the official API reference page.
**Status of prior work in this repo:** `imd_endpoints.py` is **out of date and wrong** — see §17.

Nothing here is inferred from what the frontend "needs". Every status code below was
observed. No endpoint has been invented.

---

## 1. Does IMD provide a relevant API?

**Yes.** `https://api.imd.gov.in` is live and hosts an official reference at
[`/public/api_reference.html`](https://api.imd.gov.in/public/api_reference.html)
(HTTP 200, fetched 2026-09-07) listing **28 endpoints** under `/api/v1/`.

Rainfall/weather endpoints relevant to this project:

| Endpoint (`/api/v1/...`) | Product | Spatial unit |
|---|---|---|
| `state_district_rainfall_forecast` | 5-day rainfall forecast | **district** |
| `subdivision_rainfall_forecast` | 7-day rainfall forecast | subdivision (36) |
| `districtrainfall` | observed daily/weekly/cumulative/monthly rainfall + departure class | **district** |
| `staterainfall` | observed rainfall | state |
| `aws_data` | AWS/ARG observations (`id`=station, `sid`=state 1-36) | **point / station** |
| `current_wx` | current weather | station |
| `districtnowcast` / `stationnowcast` | nowcast warnings | district / station |
| `basinqpf` | 5-day quantitative precipitation forecast | river basin |
| `districtwarning` / `subdivisionwarning` | 5-day warnings | district / subdivision |
| `cityforecast`, `cityforecastloc` | 7-day city forecast | city |
| `agromet_advisory` | agromet bulletins | district |

Supporting lookups: `cityforecast_mapping`, `aws_data_mapping`.

**The finest rainfall units IMD's API offers are district and station. There is no
panchayat, block or village rainfall endpoint.** This is the most important line in
this document.

---

## 2-5. Authentication, credential type, cost

**Authentication is required. Confirmed, not assumed.** Eight endpoints were probed
unauthenticated on 2026-09-07; all eight returned identical
`HTTP 401 {"error":"API key missing"}`:

```
401  state_district_rainfall_forecast     401  current_wx
401  subdivision_rainfall_forecast        401  cityforecast_mapping
401  districtrainfall                     401  districtnowcast
401  aws_data?sid=1                       401  basinqpf
```

The credential scheme was then determined by watching how the error text changes:

| Headers sent | Response |
|---|---|
| *(none)* | `{"error":"API key missing"}` |
| `x-api-key: <probe>` | `{"error":"Authorization header missing or invalid"}` |
| `Authorization: <probe>` (no Bearer) | `{"error":"Authorization header missing or invalid"}` |
| `x-api-key: <probe>` + `Authorization: Bearer <probe>` | `{"error":"Invalid or expired JWT token"}` |
| `?api_key=<probe>` (query string) | `{"error":"API key missing"}` — query style **not** accepted |

**IMD therefore requires two credentials together:**

1. a **static API key** in the `x-api-key` header, and
2. a **short-lived JWT** in `Authorization: Bearer <jwt>`.

The probe value used was the literal string `TESTPROBE`. **No real key was used,
guessed, or fabricated.**

**Obtaining them.** `/public/register.php` and `/public/login.php` are both live
(HTTP 200) — self-service registration exists, with a CAPTCHA and a declared-purpose
profile. The form states: *"If you are registering for a government organization, you
must use your official email address ending with gov.in, nic.in, cdot.in, cdac.in,
nhai.org and icar.org.in"*, which implies non-government applicants register with an
ordinary address. `/public/pricing.php` returns **404** and no fee is advertised, so
access appears free of charge but **conditional on an approved declared purpose**.

Third-party reports of IP whitelisting exist. Whether whitelisting still applies
**cannot be determined without an account**, so it is recorded as an open risk, not a
fact.

---

## 6-11. What the data actually is

| Question | Answer |
|---|---|
| Spatial resolution | district (~780), subdivision (36), city, river basin, **station points** |
| Temporal resolution | nowcast (~3 h), daily, 5-day and 7-day forecast horizons |
| Historical observations | **Not from this API.** `districtrainfall` gives current-season cumulative/departure only. Long historical series come from the separate IMD Pune download portals — see `DATA_SOURCES.md` |
| Forecast products | **Yes** — 5-day district rainfall, 7-day subdivision rainfall, basin QPF |
| **Panchayat-level observations** | **NO. These do not exist in this API.** |

Station density, for scale: IMD's 2025 annual report gives **1,008 AWS + 1,382 ARG =
2,395** rain-measuring stations against **255,335** gram panchayats — roughly **one IMD
station per 107 panchayats**. IMD also closed its public AWS/ARG web portal in May 2025,
consistent with the 401s observed above; the API is now the route.

---

## 12-13. Rate limits and licensing

**Rate limits:** not documented in the API reference, not stated in the terms. Treat as
unknown. The backend must implement conservative throttling and caching regardless.

**Licensing**, quoted from [`/public/terms.php`](https://api.imd.gov.in/public/terms.php):

> "The portal, APIs, and related content remain the property of IMD or its licensors."
>
> "Use API data only for lawful and authorized purposes described in your profile submission."
>
> "Do not resell, republish, or redistribute data in violation of IMD usage rules or applicable law."

No attribution clause is specified. No explicit commercial prohibition, but use is bound
to **the purpose declared at registration**.

---

## 14. Can an SIH / demo deployment legally and technically use this?

**Technically: yes, once credentialled.** The endpoints are live and documented.

**Legally: conditional, and this needs care.** Two clauses bind us:

1. Use must match the **purpose declared at registration**. A registration describing a
   student research rainfall-visualisation project does not authorise a public
   agricultural advisory service. If the project's purpose changes, the registration
   must change with it.
2. **Redistribution is restricted.** A public frontend serving IMD forecast values to
   anonymous visitors is arguably republication. The architecture must therefore keep
   IMD data server-side, serve **derived model output** rather than raw IMD feeds, and
   be able to state provenance and withdraw data on request.

**Recommendation:** register describing the project truthfully as a research/educational
rainfall downscaling prototype, and keep the deployment access-limited until the declared
purpose and the actual deployment agree.

---

## 15. What I need from you — but not yet

> **IMD credentials are required before any live integration can proceed.**

Specifically **two** values, obtained together from one registered account at
`https://api.imd.gov.in/public/register.php`:

| Name | What it is | Where it goes |
|---|---|---|
| `IMD_API_KEY` | static key issued on registration, sent as `x-api-key` | server-side `.env` only |
| `IMD_USERNAME` / `IMD_PASSWORD` | account credentials exchanged for the short-lived `Authorization: Bearer` JWT | server-side `.env` only |

Because the JWT is short-lived, the backend must hold the account credentials and
**refresh the token itself**. A pasted one-off JWT will expire and is not sufficient.

**Do not paste any of these into this chat, into source code, or into a commit.** They
belong in `.env`, which is git-ignored. `.env.example` holds the placeholder names only.
I have not created, guessed, or stored any credential value.

**I am not asking you to obtain these yet.** A key unblocks *district-level live
forecasting*. It does **not** unblock panchayat-level prediction, which is blocked by
something no credential can fix — see `PANCHAYAT_READINESS_AUDIT.md` §7.

---

## 16. Required architecture once a key exists

```
Browser  ->  our backend (holds x-api-key, refreshes JWT)  ->  api.imd.gov.in
```

The browser must **never** hold either credential. No IMD call may originate from
`index.html`. A key in frontend JavaScript is a published key.

---

## 17. Correction to existing repo code

`imd_endpoints.py` was written when `api_reference.html` returned 404. Its three endpoint
paths are **guesses that are now known to be wrong**:

| In `imd_endpoints.py` (guess) | Actual |
|---|---|
| `/api/districtwise_rainfall_forecast.php` | `/api/v1/state_district_rainfall_forecast` |
| `/api/agromet_advisory.php` | `/api/v1/agromet_advisory` |
| `/api/aws_arg_data.php` | `/api/v1/aws_data` |
| `AUTH_STYLE = "bearer"` alone | **both** `x-api-key` **and** Bearer JWT |
| `TOKEN_PATH = "/api/token"` | unconfirmed; `/api/v1/{login,token,auth}` all 401 behind the key |

The file's own header says these were unverified, and `VERIFIED_AGAINST_OFFICIAL_DOCS =
False` — the file worked as designed. **I have not edited it.** Correcting it is
implementation work, not audit work, and it should be done in one commit with a live key
available to verify each path.

---

## Sources

- [IMD API Management platform](https://api.imd.gov.in/)
- [IMD API reference (28 endpoints)](https://api.imd.gov.in/public/api_reference.html)
- [IMD API terms of use](https://api.imd.gov.in/public/terms.php)
- [IMD APIs listing page](https://mausam.imd.gov.in/responsive/apis.php) — *unreachable from this machine (connection refused), 2026-09-07*
- [Down To Earth: IMD locking up its AWS/ARG data portal](https://www.downtoearth.org.in/climate-change/imd-locking-up-its-awsarg-data-portal-hampers-public-weather-alerts-experts)
