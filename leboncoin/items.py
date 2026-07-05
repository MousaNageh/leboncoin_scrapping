"""Item definitions for the two data sources required by the task:

1. Overview / SERP card  -> AgentOverviewItem  (top-level document fields)
2. Agent boutique page   -> AgentDetailItem    (nested under `details`)

Both are keyed by `store_id` so the boutique detail is upserted onto the same
document the directory card created. AgentDetailItem holds ONLY the fields the
boutique page adds — anything already on the card stays on AgentOverviewItem.
"""
import scrapy


class AgentOverviewItem(scrapy.Item):
   
    user_id = scrapy.Field()
    store_id = scrapy.Field()

    name = scrapy.Field()
    category = scrapy.Field()
    location = scrapy.Field()          
    city = scrapy.Field()
    department = scrapy.Field()
    logo_url = scrapy.Field()
    store_url = scrapy.Field()
    details_url = scrapy.Field()       

    
    source_page = scrapy.Field()
    scraped_at = scrapy.Field()


class AgentDetailItem(scrapy.Item):
    # Only the fields the boutique data API adds. Fields already on the
    # directory card (name, city, user_id, scraped_at) are not repeated here;
    # `store_id` is kept solely as the join key.
    store_id = scrapy.Field()

    # Legal / registration (from owner.*)
    siren = scrapy.Field()
    siret = scrapy.Field()
    active_since = scrapy.Field()      # owner.activeSince

    # Profile
    slogan = scrapy.Field()
    description = scrapy.Field()
    opening_hours = scrapy.Field()
    website = scrapy.Field()           # website_url
    prestations = scrapy.Field()       # list of service display names

    # Finer location than the card
    address = scrapy.Field()
    zipcode = scrapy.Field()
    lat = scrapy.Field()
    lng = scrapy.Field()

    # Reputation / activity
    rating = scrapy.Field()
    listings_count = scrapy.Field()    # adsData.total

    # Full store-profile JSON, untouched.
    raw = scrapy.Field()

    detail_url = scrapy.Field()
