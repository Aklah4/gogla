from flask import current_app
from pymongo import ASCENDING, DESCENDING

from app.extensions import mongo
from app.models import SiteSettings


def init_indexes():
    db = mongo.db
    db.command("ping")
    db.staff_users.create_index([("email", ASCENDING)], unique=True)

    for collection in ("programs", "stories", "resources"):
        db[collection].create_index([("slug", ASCENDING)], unique=True)

    db.programs.create_index([("status", ASCENDING), ("sort_order", ASCENDING)])
    db.stories.create_index([("status", ASCENDING), ("published_at", DESCENDING)])
    db.resources.create_index(
        [("status", ASCENDING), ("type", ASCENDING), ("published_at", DESCENDING)]
    )
    db.media.create_index([("kind", ASCENDING), ("created_at", DESCENDING)])
    db.inquiries.create_index([("status", ASCENDING), ("received_at", DESCENDING)])
    db.donations.create_index([("status", ASCENDING), ("created_at", DESCENDING)])
    db.donations.create_index([("reference", ASCENDING)], unique=True)
    db.donations.create_index(
        [("provider_transaction_id", ASCENDING)],
        unique=True,
        partialFilterExpression={
            "provider_transaction_id": {"$type": "string"}
        },
    )
    db.webhook_events.create_index(
        [("provider", ASCENDING), ("event_id", ASCENDING)], unique=True
    )


def ensure_site_settings():
    defaults = SiteSettings.defaults(
        currency=current_app.config["DONATION_CURRENCY"],
        minimum_minor=current_app.config["DONATION_MINIMUM_MINOR"],
    )
    SiteSettings.collection().update_one(
        {"_id": "global"},
        {"$setOnInsert": defaults.to_document()},
        upsert=True,
    )
