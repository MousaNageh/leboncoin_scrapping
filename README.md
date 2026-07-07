# Leboncoin Real-Estate Agents Scraper

A [Scrapy](https://scrapy.org/) crawler that collects professional real-estate
agents (pro *boutiques*) from **leboncoin.fr** and stores them in MongoDB.

The spiders walk the pro directory (SERP) and save one document per agent into
the **`leboncoin_agents`** collection. For each agent they also build and store
the public boutique URL as `details_url`, ready for later enrichment.

Every write is an upsert by `store_id`, so the crawl is **idempotent** and
**resumable**.

The hard part of this site is **DataDome**, the anti-bot system in front of
`leboncoin.fr`. There are **two spiders**, differing only in how they get past
it:

| Spider | Anti-bot strategy | When to use |
|---|---|---|
| `agents` | Routes every request through **ScrapingBee** (residential IP + fingerprint + DataDome handled for you); `buildId` is discovered automatically. | Default. Reliable, unattended, costs ScrapingBee credits. |
| `agents_without_proxy` | **No proxy** — hits leboncoin from your own IP with a real Chrome TLS fingerprint, using a `buildId` + `datadome` cookie + User-Agent you capture from a browser (`.env`). | Free, but the session is short-lived and IP/UA-bound; refresh the values when you start getting 403s. |

Both share the same parsing, item shape and MongoDB pipeline — see
[How we beat DataDome](#how-we-beat-datadome).

---

## Table of contents

- [Requirements](#requirements)
- [Environment variables](#environment-variables)
- [How to run](#how-to-run)
  - [Local (Python)](#local-python)
  - [`agents_without_proxy` — no-proxy spider](#agents_without_proxy--no-proxy-spider)
  - [Docker](#docker)
- [Project layout](#project-layout)
- [The request lifecycle](#the-request-lifecycle)
- [How we beat DataDome](#how-we-beat-datadome)
- [Data model](#data-model)

---

## Requirements

- Python 3.11+
- MongoDB (Atlas or self-hosted)
- A **ScrapingBee account** — its API key is used to proxy every request
  (residential IP + fingerprint + DataDome handling).

Dependencies (`requirements.txt`):

| Package | Why |
|---|---|
| `scrapy` | Crawling framework (engine, scheduler, middlewares, pipelines). |
| `scrapy-impersonate` | Download handler with a **real browser TLS/JA3 fingerprint** (curl_cffi under the hood); also lets us skip cert verification for ScrapingBee's MITM proxy. |
| `pymongo[srv]` | MongoDB driver (`srv` = Atlas connection strings). |
| `python-dotenv` | Loads config from `.env`. |

---

## Environment variables

Copy the template and fill it in:

```bash
cp .env.example .env
```

For the default `agents` spider, every request is routed through **ScrapingBee**,
which supplies the residential IP, browser fingerprint and DataDome handling;
`buildId` is read automatically from the homepage, so the only thing you must
provide is `SCRAPINGBEE_API_KEY`.

| Variable | Required | Default | Description |
|---|---|---|---|
| `MONGO_URI` | ✅ | `mongodb://localhost:27017` | MongoDB connection string. For Atlas use the `mongodb+srv://…` form. |
| `MONGO_DB` | | `leboncoin` | Database name. The `leboncoin_agents` collection is created inside it. |
| `SCRAPINGBEE_API_KEY` | ✅ (for `agents`) | — | ScrapingBee API key. Without it the `agents` crawl aborts at startup. Not used by `agents_without_proxy`. |
| `SCRAPINGBEE_PARAMS` | | `render_js=false&premium_proxy=true&country_code=fr` | Override ScrapingBee proxy params. |
| `MAX_AGENTS` | | `50000` | Stop paginating once this many agents have been collected. |
| `FETCH_DETAILS` | | `true` | `true` = also fetch each agent's boutique detail; `false` = save only the directory-card overview (no detail requests). |
| `CONCURRENT_REQUESTS` | | `4` | Parallel requests (also per-domain). Keep it modest. |
| `DOWNLOAD_DELAY` | | `1` | Base delay (seconds) between requests; randomized and combined with AutoThrottle. |
| `LOG_LEVEL` | | `INFO` | Scrapy log level (`DEBUG`, `INFO`, `WARNING`, …). |

The **`agents_without_proxy`** spider (no proxy) needs a browser session instead of a
ScrapingBee key. These are ignored by the default `agents` spider:

| Variable | Required | Default | Description |
|---|---|---|---|
| `LBC_BUILD_ID` | ✅ (for `agents_without_proxy`) | — | Next.js `buildId`. In DevTools: `__NEXT_DATA__.buildId`, or the `/_next/data/<buildId>/` path in the Network tab. |
| `LBC_DATADOME` | ✅ (for `agents_without_proxy`) | — | The `datadome` cookie value (Application → Cookies → `www.leboncoin.fr`). |
| `LBC_USER_AGENT` | ✅ (for `agents_without_proxy`) | — | The browser User-Agent that obtained the cookie. DataDome binds the token to UA + IP, so it must match. |

All three are mandatory for `agents_without_proxy`: if any is missing the spider
**raises immediately** (`CloseSpider`) rather than crawling into a wall of 403s.

> **These expire.** `buildId` changes on every leboncoin deploy and the
> `datadome` cookie is short-lived and bound to the IP/UA that created it.
> Re-capture all three from a fresh browser session (on the same IP the crawl
> runs from) whenever `agents_without_proxy` starts returning HTTP 403.

---

## How to run

### Local (Python)

```bash
# 1. Install deps
pip install -r requirements.txt

# 2. Configure
cp .env.example .env      # then edit .env — set MONGO_URI and SCRAPINGBEE_API_KEY

# 3. Run the crawl — collect agents from the directory (up to MAX_AGENTS)
scrapy crawl agents
```

**Resume support:** the spider writes its scheduler state to a `JOBDIR`
(`jobdir/agents`, set in its `custom_settings`). If a run is interrupted
(`Ctrl-C` once, gracefully), re-run the same command and it continues where it
left off. Because every write is an upsert by `store_id`, re-running is always
safe.

### `agents_without_proxy` — no-proxy spider

Same output as `agents`, but it skips ScrapingBee and hits leboncoin from your
own IP. Instead of a ScrapingBee key it needs a browser session in `.env`
(`LBC_BUILD_ID`, `LBC_DATADOME`, `LBC_USER_AGENT` — see
[Environment variables](#environment-variables)).

How to capture them (Chrome/Firefox DevTools, on the same network the crawl will
run from):

1. Open <https://www.leboncoin.fr/boutiques/immobilier/toutes_categories> and let
   it load (solve the DataDome challenge if prompted).
2. **`LBC_BUILD_ID`** — Console: `__NEXT_DATA__.buildId`, or copy the
   `/_next/data/<buildId>/…` segment from any request in the Network tab.
3. **`LBC_DATADOME`** — Application → Cookies → `www.leboncoin.fr` → value of the
   `datadome` cookie.
4. **`LBC_USER_AGENT`** — Console: `navigator.userAgent`.

```bash
# after filling LBC_* in .env
scrapy crawl agents_without_proxy
```

It keeps its own resume state in `jobdir/agents_without_proxy` (separate from `agents`).
When requests start returning HTTP 403, the session expired — re-capture the
three values and run again.

### Docker

The image is a slim Python base (no browser needed — every request is proxied
through ScrapingBee).

```bash
# Build
docker compose build

# Run the crawl (proxied)
docker compose run --rm leboncoin_scrapper scrapy crawl agents

# …or the no-proxy spider (reads LBC_* from .env, via env_file)
docker compose run --rm leboncoin_scrapper scrapy crawl agents_without_proxy
```

`jobdir/` and `data/` are volume-mounted so resume state survives container
restarts.

> **Do not manually change the directories Docker creates** (`jobdir/`, `data/`).
> The service runs as your host user via `user: "${UID:-1000}:${GID:-1000}"` in
> [docker-compose.yml](docker-compose.yml), so the container writes them with the
> right ownership automatically — no `chmod`/`chown` needed. On a machine whose
> user isn't uid/gid 1000, launch with `UID=$(id -u) GID=$(id -g) docker compose
> run ...` instead of `chown`-ing afterwards. Let Scrapy manage `jobdir/`; to
> start a fresh crawl just delete it (`rm -rf jobdir/agents`), don't edit its
> contents.

---

## Project layout

```
leboncoin/
├── settings.py        # Scrapy config: middlewares, throttling, download handler
├── items.py           # AgentOverviewItem, AgentDetailItem
├── middlewares.py     # ScrapingBeeMiddleware — proxies every request
├── pipelines.py       # MongoPipeline — upsert into the single leboncoin_agents collection
└── spiders/
    ├── agents.py                # proxied spider (ScrapingBee): directory + details
    └── agents_without_proxy.py  # no-proxy spider: same output, buildId+datadome from .env
```

---

## The request lifecycle

Every request follows Scrapy's Engine → Scheduler → Downloader → Spider →
Pipeline path. What's specific to this project is the **downloader middleware
chain**, configured in [`settings.py`](leboncoin/settings.py):

```python
DOWNLOADER_MIDDLEWARES = {
    "leboncoin.middlewares.ScrapingBeeMiddleware": 340,
    "scrapy.downloadermiddlewares.useragent.UserAgentMiddleware": None,  # disabled
}
```

`UserAgentMiddleware` is disabled because ScrapingBee sets the browser
User-Agent/fingerprint at the target — we don't add Scrapy's.

```
 Spider.start()  ──►  yields scrapy.Request
        │
        ▼
     ENGINE ──► SCHEDULER  (dedup by fingerprint, persist to JOBDIR for resume)
        │  ◄────────┘  (engine pulls next request when a concurrency slot is free)
        ▼
 ┌──────────── DOWNLOADER MIDDLEWARE — process_request ─────────────────────────┐
 │ 340 ScrapingBeeMiddleware:                                                     │
 │        request.meta["proxy"] = ScrapingBee proxy endpoint (API key + params)  │
 │        request.meta["impersonate_args"]["verify"] = False  (ScrapingBee MITM) │
 └───────────────────────────────────────────────────────────────────────────────┘
        │
        ▼
   DOWNLOAD HANDLER = scrapy-impersonate (curl_cffi, chrome131 TLS/JA3 fingerprint)
        │
        ▼   HTTPS request, through ScrapingBee's proxy
   ══ ScrapingBee ══►  www.leboncoin.fr  (clears DataDome, residential FR IP) ══
        │
        ▼   HTTP response (DataDome already cleared)
     ENGINE ──►  Spider.parse_*()   (extracts data, yields Items and/or Requests)
        │
        ▼
   ITEM PIPELINES ──► 300 MongoPipeline  (upsert by store_id into leboncoin_agents)
```

Key points:

- **All anti-bot handling is delegated to ScrapingBee** at the downloader layer,
  so it applies to every network hit regardless of spider or callback.
- `403`/`429`/`5xx` are treated as retryable (`RETRY_HTTP_CODES` in settings),
  and AutoThrottle keeps the request rate gentle.

---

## How we beat DataDome

DataDome blocks bots on two levels — a **TLS/JA3 handshake fingerprint** and a
**JS/cookie challenge** (the `datadome` cookie). Solving both reliably from a
datacenter IP is the hard part, so the project **delegates it to ScrapingBee**.

Every request is routed through ScrapingBee's proxy by
[`ScrapingBeeMiddleware`](leboncoin/middlewares.py):

```python
PROXY_HOST     = "proxy.scrapingbee.com:8886"
DEFAULT_PARAMS = "render_js=false&premium_proxy=true&country_code=fr"
# request.meta["proxy"] = http://{API_KEY}:{PARAMS}@{PROXY_HOST}
```

ScrapingBee supplies a clean **residential French IP**, a real browser
fingerprint, and clears the DataDome challenge on its side — so responses come
back already authorized, with no `datadome` cookie or headless browser to manage
on our end.

One detail: ScrapingBee's proxy **MITMs TLS** (it presents its own certificate).
The download handler is still `scrapy-impersonate` (curl_cffi, chrome131), so the
middleware passes `impersonate_args={"verify": False}` to skip cert
verification for the proxy:

```python
DOWNLOAD_HANDLERS = {
    "http":  "scrapy_impersonate.ImpersonateDownloadHandler",
    "https": "scrapy_impersonate.ImpersonateDownloadHandler",
}
IMPERSONATE_BROWSER = "chrome131"
```

**Cost note:** ScrapingBee bills per request, and premium requests cost more
credits. A full crawl is ~1 list request per 30 agents plus 1 detail request per
agent (≈ 68k requests for the whole directory), so keep `MAX_AGENTS` in mind.

---

## Data model

**One** MongoDB collection, `leboncoin_agents`, keyed (unique index) on
`store_id`. Each agent is a single document built from the directory card. Every
write is an upsert, so re-runs update in place instead of duplicating.

```jsonc
{
  "store_id": 4308883,                                  // unique key (online_store_id)
  "user_id": "fe4511e8-04a7-42a4-8e27-b251a53eec27",   // owner.userId
  "name": "007 agent i - Agence immobilière à Montmélian",
  "category": "property",
  "city": "Montmélian",
  "department": "73",
  "location": "Savoie",                                 // dpt_label
  "logo_url": "https://img.leboncoin.fr/...",
  "details_url": "https://www.leboncoin.fr/boutique/4308883/007_agent_i_..._montmelian.htm",
  "store_url": "https://www.leboncoin.fr/boutique/4308883/...",
  "source_page": "https://www.leboncoin.fr/boutiques/immobilier/toutes_categories/?page=1",
  "first_seen_at": "…", "updated_at": "…", "scraped_at": "…"
}
```

The **boutique detail URL** (`details_url`) is built deterministically from the
card, no extra request needed to discover it:

    /boutique/{online_store_id}/{slugified online_store_name}.htm

where the slug lowercases the name, strips accents, and collapses any run of
non-alphanumerics into a single `_` (see `_slugify` in the spider). It's stored
so a later step could fetch each boutique page for richer profile data.

> **Note:** the directory-card paths are confirmed against a live payload.
