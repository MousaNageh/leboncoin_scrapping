"""Scrapy settings for the leboncoin crawler.

Values that differ between environments are read from the .env file so no
secrets live in the code.
"""
import os

from dotenv import load_dotenv

load_dotenv()

BOT_NAME = "leboncoin"

SPIDER_MODULES = ["leboncoin.spiders"]
NEWSPIDER_MODULE = "leboncoin.spiders"

ROBOTSTXT_OBEY = False 

# ---------------------------------------------------------------------------
# Download handler: route http/https through scrapy-impersonate so every
# request carries a real browser TLS/JA3 fingerprint (curl_cffi under the hood).
# This is what lets us slip past DataDome's TLS-level checks.
# ---------------------------------------------------------------------------
DOWNLOAD_HANDLERS = {
    "http": "scrapy_impersonate.ImpersonateDownloadHandler",
    "https": "scrapy_impersonate.ImpersonateDownloadHandler",
}
TWISTED_REACTOR = "twisted.internet.asyncioreactor.AsyncioSelectorReactor"

IMPERSONATE_BROWSER = "chrome131"

# ---------------------------------------------------------------------------
# Middlewares
# ---------------------------------------------------------------------------
DOWNLOADER_MIDDLEWARES = {
    # Route every request through ScrapingBee (residential IP + fingerprint +
    # DataDome handling). Requires SCRAPINGBEE_API_KEY.
    "leboncoin.middlewares.ScrapingBeeMiddleware": 340,
    # ScrapingBee sets the fingerprint/UA at the target; don't add Scrapy's UA.
    "scrapy.downloadermiddlewares.useragent.UserAgentMiddleware": None,
}

# ---------------------------------------------------------------------------
# Pipelines
# ---------------------------------------------------------------------------
ITEM_PIPELINES = {
    "leboncoin.pipelines.MongoPipeline": 300,
}

# --- MongoDB (from .env) ---
MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017")
MONGO_DB = os.getenv("MONGO_DB", "leboncoin")

# ---------------------------------------------------------------------------
# Politeness / throttling — keep it gentle (also limits the free-DB write rate).
# ---------------------------------------------------------------------------
CONCURRENT_REQUESTS = int(os.getenv("CONCURRENT_REQUESTS", "8"))
CONCURRENT_REQUESTS_PER_DOMAIN = int(os.getenv("CONCURRENT_REQUESTS", "8"))
DOWNLOAD_DELAY = float(os.getenv("DOWNLOAD_DELAY", "0.5"))
RANDOMIZE_DOWNLOAD_DELAY = True

AUTOTHROTTLE_ENABLED = True
AUTOTHROTTLE_START_DELAY = 1.0
AUTOTHROTTLE_MAX_DELAY = 30.0
AUTOTHROTTLE_TARGET_CONCURRENCY = 4.0

# --- Retries: transient upstream/proxy errors are retryable ---
RETRY_ENABLED = True
RETRY_TIMES = 5
RETRY_HTTP_CODES = [403, 429, 500, 502, 503, 504, 522, 524]

DOWNLOAD_TIMEOUT = 30

# --- Resume support: `scrapy crawl <spider> -s JOBDIR=jobdir/<spider>` ---
# (Set per-run so overview and detail crawls keep separate state.)

LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")

# Stop paginating once this many agents (overview items) have been collected.
MAX_AGENTS = int(os.getenv("MAX_AGENTS", "50000"))

# When true, also fetch each agent's boutique detail (siren, description, etc.);
# when false, only the directory-card overview is saved (no detail requests).
FETCH_DETAILS = os.getenv("FETCH_DETAILS", "true").lower() in ("1", "true", "yes")

# --- ScrapingBee proxy (required by the `agents` spider) --------------------
# Every request is routed through ScrapingBee, which supplies the residential IP,
# browser fingerprint and DataDome handling. SCRAPINGBEE_API_KEY is mandatory.
SCRAPINGBEE_API_KEY = os.getenv("SCRAPINGBEE_API_KEY", "")
# Proxy params (empty -> ScrapingBeeMiddleware.DEFAULT_PARAMS).
SCRAPINGBEE_PARAMS = os.getenv("SCRAPINGBEE_PARAMS", "")

# --- No-proxy spider: `scrapy crawl agents_without_proxy` -------------------
# The direct spider skips ScrapingBee and hits leboncoin from your own IP, so
# DataDome must be satisfied with a session captured from a real browser:
#   LBC_BUILD_ID    Next.js buildId (__NEXT_DATA__.buildId)
#   LBC_DATADOME    the `datadome` cookie value from that same session
#   LBC_USER_AGENT  the browser UA that obtained the cookie (DataDome binds to it)
LBC_BUILD_ID = os.getenv("LBC_BUILD_ID", "")
LBC_DATADOME = os.getenv("LBC_DATADOME", "")
LBC_USER_AGENT = os.getenv("LBC_USER_AGENT", "")

# ---------------------------------------------------------------------------
# Logging: keep console output (Scrapy's default) AND persist to a rotating
# file at data/crawl.log so history survives across runs without growing
# unbounded. Rotation is size-based; tune via env.
#   LOG_DIR           directory for the log file          (default: data)
#   LOG_MAX_BYTES     rotate once the file exceeds this    (default: 10 MB)
#   LOG_BACKUP_COUNT  how many rotated files to keep       (default: 5)
# ---------------------------------------------------------------------------
import logging  # noqa: E402
from logging.handlers import RotatingFileHandler  # noqa: E402

LOG_DIR = os.getenv("LOG_DIR", "data")
LOG_FILE_PATH = os.path.join(LOG_DIR, "crawl.log")


def _install_rotating_log_handler():
    root = logging.getLogger()
    # Guard against duplicate handlers if settings are imported more than once.
    if any(getattr(h, "_leboncoin_rotating", False) for h in root.handlers):
        return
    os.makedirs(LOG_DIR, exist_ok=True)
    handler = RotatingFileHandler(
        LOG_FILE_PATH,
        maxBytes=int(os.getenv("LOG_MAX_BYTES", str(10 * 1024 * 1024))),
        backupCount=int(os.getenv("LOG_BACKUP_COUNT", "5")),
        encoding="utf-8",
    )
    handler._leboncoin_rotating = True  # marker for the guard above
    handler.setLevel(LOG_LEVEL)
    handler.setFormatter(logging.Formatter(
        "%(asctime)s [%(name)s] %(levelname)s: %(message)s"
    ))
    root.addHandler(handler)


_install_rotating_log_handler()

REQUEST_FINGERPRINTER_IMPLEMENTATION = "2.7"
FEED_EXPORT_ENCODING = "utf-8"
