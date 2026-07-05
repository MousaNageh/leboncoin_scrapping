"""Downloader middleware.

`ScrapingBeeMiddleware` routes every request through ScrapingBee's proxy, which
supplies the residential IP, real browser fingerprint and DataDome handling.
"""
import logging

from scrapy.exceptions import NotConfigured

logger = logging.getLogger(__name__)


class ScrapingBeeMiddleware:

    PROXY_HOST = "proxy.scrapingbee.com:8886"
    DEFAULT_PARAMS = "render_js=false&premium_proxy=true&country_code=fr"

    def __init__(self, api_key: str, params: str):
        self.proxy = f"http://{api_key}:{params}@{self.PROXY_HOST}"
        logger.info("ScrapingBee proxy active (params: %s)", params)

    @classmethod
    def from_crawler(cls, crawler):
        api_key = crawler.settings.get("SCRAPINGBEE_API_KEY", "")
        if not api_key:
            raise NotConfigured("SCRAPINGBEE_API_KEY is not set")
        params = crawler.settings.get("SCRAPINGBEE_PARAMS") or cls.DEFAULT_PARAMS
        return cls(api_key, params)

    def process_request(self, request):
        # Route every request through ScrapingBee's proxy.
        request.meta["proxy"] = self.proxy
        # ScrapingBee's proxy presents its own TLS cert (MITM) — don't verify it.
        args = dict(request.meta.get("impersonate_args") or {})
        args.setdefault("verify", False)
        request.meta["impersonate_args"] = args
