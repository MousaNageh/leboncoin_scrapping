"""MongoDB storage pipeline.

Everything lands in a SINGLE collection, `leboncoin_agents`, one document per
agent keyed by `store_id` (the boutique's numeric id):

    {
      store_id, user_id, name, city, department, details_url, ...   # directory card
      details: { siren, description, phone, email, ..., raw },      # boutique page
      first_seen_at, updated_at, details_updated_at,
    }

The overview item (from the directory listing) sets the top-level fields; the
detail item (from the boutique page) is nested under `details`. Both upsert by
`store_id`, so the two arrive independently and merge into the same document, and
re-runs are idempotent.
"""
import datetime
import logging

import pymongo
from itemadapter import ItemAdapter

from .items import AgentDetailItem, AgentOverviewItem

logger = logging.getLogger(__name__)

COLLECTION = "leboncoin_agents"


class MongoPipeline:
    def __init__(self, mongo_uri: str, mongo_db: str):
        self.mongo_uri = mongo_uri
        self.mongo_db = mongo_db
        self.client = None
        self.db = None

    @classmethod
    def from_crawler(cls, crawler):
        return cls(
            mongo_uri=crawler.settings.get("MONGO_URI"),
            mongo_db=crawler.settings.get("MONGO_DB", "leboncoin"),
        )

    # Scrapy >= 2.13: these no longer take a `spider` argument.
    def open_spider(self):
        self.client = pymongo.MongoClient(self.mongo_uri)
        self.db = self.client[self.mongo_db]
        self.db[COLLECTION].create_index("store_id", unique=True)

    def close_spider(self):
        if self.client:
            self.client.close()

    def process_item(self, item):
        doc = dict(ItemAdapter(item).asdict())
        store_id = doc.get("store_id")
        if not store_id:
            logger.warning("Dropping item without store_id: %r", doc)
            return item

        now = datetime.datetime.now(datetime.timezone.utc)

        if isinstance(item, AgentDetailItem):
            # Nest the boutique-page fields under `details` (store_id is the
            # match key, not part of the nested payload).
            doc.pop("store_id", None)
            update = {
                "$set": {"details": doc, "details_updated_at": now},
                "$setOnInsert": {"first_seen_at": now},
            }
        elif isinstance(item, AgentOverviewItem):
            doc["updated_at"] = now
            update = {
                "$set": doc,
                "$setOnInsert": {"first_seen_at": now},
            }
        else:
            return item

        self.db[COLLECTION].update_one({"store_id": store_id}, update, upsert=True)
        return item
