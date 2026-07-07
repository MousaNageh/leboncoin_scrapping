import scrapy
from scrapy.exceptions import CloseSpider

from .agents import LIST_URL, NEXT_DATA_URL, AgentsSpider

STATIC_HEADERS = {
    "Accept": "*/*",
    "Accept-Language": "en-US,en;q=0.5",
    "Referer": LIST_URL,
    "x-nextjs-data": "1",
    "Sec-Fetch-Dest": "empty",
    "Sec-Fetch-Mode": "cors",
    "Sec-Fetch-Site": "same-origin",
    "Priority": "u=4",
}


class AgentsWithoutProxySpider(AgentsSpider):
    name = "agents_without_proxy"

    custom_settings = {
        "JOBDIR": "jobdir/agents_without_proxy",
        "DOWNLOADER_MIDDLEWARES": {
            "leboncoin.middlewares.ScrapingBeeMiddleware": None,
        },
    }

    async def start(self):
        self.max_agents = self.settings.getint("MAX_AGENTS", 50000)
        self.fetch_details = self.settings.getbool("FETCH_DETAILS", True)
        self.agents_seen = 0

        self.build_id = self.settings.get("LBC_BUILD_ID", "")
        self.datadome = self.settings.get("LBC_DATADOME", "")
        self.user_agent = self.settings.get("LBC_USER_AGENT", "")

        missing = [name for name, val in (
            ("LBC_BUILD_ID", self.build_id),
            ("LBC_DATADOME", self.datadome),
            ("LBC_USER_AGENT", self.user_agent),
        ) if not val]
        if missing:
            raise CloseSpider(
                f"agents_without_proxy requires {', '.join(missing)} in .env "
                "(capture buildId + datadome cookie + User-Agent from a browser "
                "session on this IP). Aborting.")

        self.logger.info(
            "Crawl without proxy — buildId=%s, target=%d agents, "
            "fetch_details=%s", self.build_id, self.max_agents, self.fetch_details)

        url = NEXT_DATA_URL.format(build_id=self.build_id, suffix="")  # page 1
        self.logger.info("STEP 1: requesting agents list page 1 -> %s", url)
        yield self._req(url, self.parse_json,
                        {"page": 1, "build_id": self.build_id})

    def _req(self, url, callback, meta):
        headers = dict(STATIC_HEADERS)
        headers["User-Agent"] = self.user_agent
        cookies = {"datadome": self.datadome} if self.datadome else None
        return scrapy.Request(url, callback=callback, headers=headers,
                              cookies=cookies, meta=meta)
