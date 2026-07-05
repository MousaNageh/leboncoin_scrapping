"""Agents spider.

Collects professional real-estate agents from leboncoin's pro directory and
saves one document per agent into the `leboncoin_agents` collection.

Data source — the Next.js **data API** (same payload as the page's
`__NEXT_DATA__`, but delivered as plain JSON, so no HTML parsing):

    https://www.leboncoin.fr/_next/data/{buildId}/boutiques/immobilier/
        toutes_categories{/p-N}.json?activitySector=immobilier

    -> { "pageProps": { "data": { limit, offset, total, items[] } } }

`buildId` changes on every leboncoin deploy, so it can't be hardcoded: we fetch
the HTML listing once to read it (`__NEXT_DATA__.buildId`), then page through the
JSON endpoint. Pagination follows the site's `/p-N` route.

Each item:
    online_store_id   -> store_id (join key)
    online_store_name -> name
    owner.userId      -> user_id
    logo.{...}, location.{city,region,region_label,department,dpt_label}

For every agent we also follow its public boutique page (`details_url`, built
from id + name) and store those fields under `details` (see parse_detail).

NOTE: these endpoints are behind DataDome; requests go through ScrapingBee
(ScrapingBeeMiddleware), which supplies the IP/fingerprint and clears it.
"""
import datetime
import json
import re
import unicodedata

import scrapy

from ..items import AgentDetailItem, AgentOverviewItem

HOME_URL = "https://www.leboncoin.fr/"
SECTOR = "immobilier"
LIST_PATH = f"boutiques/{SECTOR}/toutes_categories"
LIST_URL = f"https://www.leboncoin.fr/{LIST_PATH}"
NEXT_DATA_URL = (
    "https://www.leboncoin.fr/_next/data/{build_id}/"
    f"{LIST_PATH}{{suffix}}.json?activitySector={SECTOR}"
)

WEBSITE_DETAIL_URL = "https://www.leboncoin.fr/boutique/{store_id}/{slug}.htm"

DETAIL_DATA_URL = (
    "https://www.leboncoin.fr/_next/data/{build_id}/boutique/{store_id}.json"
    "?id={store_id}"
)

NEXT_DATA_HEADERS = {"x-nextjs-data": "1", "Accept": "*/*"}


def _slugify(name: str) -> str:
    """Reproduce leboncoin's boutique-URL slug: strip accents, lowercase,
    and collapse any run of non-alphanumerics into a single underscore."""
    n = unicodedata.normalize("NFKD", name or "")
    n = n.encode("ascii", "ignore").decode("ascii").lower()
    n = re.sub(r"[^a-z0-9]+", "_", n)
    return n.strip("_")


class AgentsSpider(scrapy.Spider):
    name = "agents"

    custom_settings = {
        "JOBDIR": "jobdir/agents",
    }

    async def start(self):
        self.max_agents = self.settings.getint("MAX_AGENTS", 50000)
        self.fetch_details = self.settings.getbool("FETCH_DETAILS", True)
        self.agents_seen = 0
        self.logger.info("Crawl via ScrapingBee — target=%d agents, fetch_details=%s",
                         self.max_agents, self.fetch_details)
        self.logger.info("STEP 1: requesting homepage %s (read buildId)", HOME_URL)
        yield scrapy.Request(HOME_URL, callback=self.get_build_id, dont_filter=True)

    def get_build_id(self, response):
        build_id = (self._next_data(response) or {}).get("buildId")
        if not build_id:
            self.logger.error("Could not read buildId (HTTP %s) from %s",
                              response.status, response.url)
            return
        self.logger.info("STEP 2: buildId=%s (HTTP %s)", build_id, response.status)

        url = NEXT_DATA_URL.format(build_id=build_id, suffix="")  # page 1
        self.logger.info("STEP 3: requesting agents list page 1 -> %s", url)
        yield self._req(url, self.parse_json, {"page": 1, "build_id": build_id})

    def _req(self, url, callback, meta):
        return scrapy.Request(url, callback=callback,
                              headers=NEXT_DATA_HEADERS, meta=meta)

    
    def parse_json(self, response):
        page = response.meta["page"]
        try:
            payload = json.loads(response.text)
        except json.JSONDecodeError:
            self.logger.error("Non-JSON data-API response (HTTP %s) on %s",
                              response.status, response.url)
            return
        data = self._dig(payload, "pageProps", "data") or {}
        self.logger.info(
            "STEP 3/5: agents list page %d ok — %d items (offset=%s, total=%s)",
            page, len(data.get("items") or []), data.get("offset"), data.get("total"))
        yield from self._handle_page(
            data, response, response.meta["build_id"], page)

    def _handle_page(self, data, response, build_id, page):
        items = data.get("items") or []
        now = datetime.datetime.now(datetime.timezone.utc).isoformat()

        emitted = 0
        for store in items:
            owner = store.get("owner") or {}
            logo = store.get("logo") or {}
            loc = store.get("location") or {}

            store_id = store.get("online_store_id")
            if not store_id:
                continue

            name = store.get("online_store_name")
            details_url = None
            if name:
                details_url = WEBSITE_DETAIL_URL.format(
                    store_id=store_id, slug=_slugify(name))

            yield AgentOverviewItem(
                user_id=owner.get("userId"),
                store_id=store_id,
                name=name,
                category=store.get("activitySector") or owner.get("activitySector")
                or "property",
                location=loc.get("dpt_label") or loc.get("region_label"),
                city=loc.get("city"),
                department=loc.get("department"),
                logo_url=logo.get("large") or logo.get("small") or logo.get("thumbnail"),
                store_url=details_url,
                details_url=details_url,
                source_page=response.url,
                scraped_at=now,
            )

            emitted += 1
            # Only follow the boutique detail when FETCH_DETAILS is enabled.
            if self.fetch_details:
                self.logger.debug("  saved agent store_id=%s (%s) -> fetching details",
                                  store_id, name)
                yield self._req(
                    DETAIL_DATA_URL.format(build_id=build_id, store_id=store_id),
                    self.parse_detail, {"store_id": store_id})

        self.agents_seen += emitted
        self.logger.info(
            "STEP 4: page %d — emitted %d agents (total %d/%d), queued %d details",
            page, emitted, self.agents_seen, self.max_agents,
            emitted if self.fetch_details else 0)

        if items and self.agents_seen < self.max_agents:
            nxt = page + 1
            url = NEXT_DATA_URL.format(build_id=build_id, suffix=f"/p-{nxt}")
            self.logger.info("STEP 3: queueing next list page %d -> %s", nxt, url)
            yield self._req(url, self.parse_json,
                            {"page": nxt, "build_id": build_id})

    # ---- boutique detail via the JSON data API ---------------------------
    def parse_detail(self, response):
        store_id = response.meta["store_id"]
        try:
            payload = json.loads(response.text)
        except json.JSONDecodeError:
            self.logger.error("Non-JSON boutique detail (HTTP %s) on %s",
                              response.status, response.url)
            return

        data = self._dig(payload, "pageProps", "data") or {}
        owner = data.get("owner") or {}
        loc = data.get("location") or {}
        ads = self._dig(payload, "pageProps", "adsData") or {}
        prestations = [p.get("display_name")
                       for p in (data.get("prestations") or [])
                       if p.get("display_name")]

        self.logger.info(
            "STEP 5/5: details for store_id=%s (siren=%s, %d listings) saved",
            store_id, owner.get("siren"), ads.get("total") or 0)

        yield AgentDetailItem(
            store_id=store_id,
            siren=owner.get("siren"),
            siret=owner.get("siret"),
            active_since=owner.get("activeSince"),
            slogan=data.get("slogan"),
            description=data.get("description"),
            opening_hours=data.get("opening_hours"),
            website=data.get("website_url"),
            prestations=prestations or None,
            address=data.get("address") or loc.get("address"),
            zipcode=data.get("zipcode") or loc.get("zipcode"),
            lat=loc.get("lat"),
            lng=loc.get("lng"),
            rating=data.get("rating"),
            listings_count=ads.get("total"),
            raw=data,
            detail_url=response.url,
        )

    @staticmethod
    def _next_data(response):
        raw = response.css("script#__NEXT_DATA__::text").get()
        if not raw:
            return None
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return None

    @staticmethod
    def _dig(d, *keys):
        for k in keys:
            if not isinstance(d, dict):
                return None
            d = d.get(k)
        return d
