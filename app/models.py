import re
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, ClassVar

from bson import ObjectId
from pymongo import DESCENDING
from werkzeug.security import generate_password_hash

from app.extensions import mongo


ABOUT_TEXT_DEFAULTS = {
    "home_story": "Founded in 2018, GOGLA is a Christian-based girls’ ministry dedicated to transforming the lives of teenage girls.",
    "home_reach": "We engage girls, families, schools, and communities through outreach, conferences, and online programs.",
    "home_approach": "We equip, nurture, and empower girls through faith-centered teaching, holistic development, and mentorship.",
    "about_story": "We are a community committed to transforming lives through faith, learning, and caring relationships.",
    "about_reach": "We connect with girls, families, schools, and communities through outreach, conferences, and digital resources.",
    "about_approach": "We equip, nurture, and empower young girls through faith-centered teaching, holistic development, and mentorship.",
}


class MongoModel:
    collection_name: ClassVar[str]

    @classmethod
    def collection(cls):
        if not cls.collection_name:
            raise NotImplementedError("Mongo model subclasses must define collection_name.")
        return mongo.db[cls.collection_name]

    def insert(self):
        result = self.collection().insert_one(self.to_document())
        return result.inserted_id

    def to_document(self) -> dict[str, Any]:
        raise NotImplementedError


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    if not slug:
        raise ValueError("A title must contain letters or numbers to create a URL slug.")
    return slug[:180]


@dataclass(slots=True)
class Content(MongoModel):
    collection_name: ClassVar[str] = ""
    title: str
    slug: str
    summary: str
    body: str
    status: str
    created_at: datetime
    updated_at: datetime
    created_by: ObjectId
    updated_by: ObjectId
    published_at: datetime | None = None
    sort_order: int | None = None
    type: str | None = None
    audience: str | None = None
    kind: str | None = None
    secure_url: str | None = None
    alt_text: str | None = None
    caption: str | None = None
    storage_key: str | None = None
    file_size_bytes: int | None = None
    image_url: str | None = None
    image_alt_text: str | None = None
    image_storage_key: str | None = None
    hero_enabled: bool = False
    hero_order: int = 0

    @classmethod
    def from_form(cls, form, actor_id, existing=None):
        if not cls.collection_name:
            raise NotImplementedError("Use a concrete content model.")
        now = datetime.now(timezone.utc)
        existing = existing or {}
        status = form.status.data
        published_at = None
        if status == "published":
            published_at = existing.get("published_at") or now

        model = cls(
            title=form.title.data.strip(),
            slug=_slugify(form.slug.data or form.title.data),
            summary=(form.summary.data or "").strip(),
            body=(form.body.data or "").strip(),
            status=status,
            created_at=existing.get("created_at") or now,
            updated_at=now,
            created_by=existing.get("created_by") or actor_id,
            updated_by=actor_id,
            published_at=published_at,
            image_url=existing.get("image_url"),
            image_alt_text=(
                (getattr(form, "image_alt_text", None).data or "").strip()
                if getattr(form, "image_alt_text", None)
                else existing.get("image_alt_text", "")
            ),
            image_storage_key=existing.get("image_storage_key"),
        )
        if cls.collection_name == "programs":
            model.sort_order = form.sort_order.data or 0
        elif cls.collection_name == "resources":
            model.type = (form.type.data or "article").strip()
            model.audience = (form.audience.data or "").strip()
            model.secure_url = (form.secure_url.data or "").strip() or None
        elif cls.collection_name == "media":
            model.kind = (form.type.data or "image").strip()
            model.type = model.kind
            model.secure_url = (form.secure_url.data or "").strip() or None
            model.alt_text = (form.alt_text.data or "").strip()
            model.caption = (form.caption.data or "").strip()
            model.storage_key = existing.get("storage_key")
            model.file_size_bytes = existing.get("file_size_bytes")
            hero_field = getattr(form, "hero_enabled", None)
            model.hero_enabled = bool(
                hero_field.data if hero_field is not None
                else existing.get("hero_enabled", False)
            )
            model.hero_order = int(existing.get("hero_order", 0))
        return model

    @classmethod
    def from_upload(cls, title, alt_text, stored, actor_id):
        if cls.collection_name != "media":
            raise TypeError("File uploads can only create media documents.")
        now = datetime.now(timezone.utc)
        title = title.strip()
        return cls(
            title=title,
            slug=_slugify(title),
            summary="",
            body="",
            status="published",
            created_at=now,
            updated_at=now,
            created_by=actor_id,
            updated_by=actor_id,
            published_at=now,
            type=stored["kind"],
            kind=stored["kind"],
            secure_url=stored["secure_url"],
            alt_text=(alt_text or "").strip(),
            caption="",
            storage_key=stored["storage_key"],
            file_size_bytes=stored.get("file_size_bytes"),
            hero_enabled=False,
            hero_order=0,
        )

    @classmethod
    def list_published(
        cls, filters=None, sort_by="published_at", direction=DESCENDING, limit=None
    ):
        query = dict(filters or {})
        query["status"] = "published"
        cursor = cls.collection().find(query).sort(sort_by, direction)
        if limit is not None:
            cursor = cursor.limit(limit)
        return list(cursor)

    @classmethod
    def find_published_by_slug(cls, slug, filters=None):
        query = dict(filters or {})
        query.update({"slug": slug, "status": "published"})
        return cls.collection().find_one(query)

    @classmethod
    def list_admin(cls, limit=200):
        return list(cls.collection().find().sort("updated_at", DESCENDING).limit(limit))

    @classmethod
    def find_by_id(cls, object_id):
        return cls.collection().find_one({"_id": object_id})

    @classmethod
    def archive(cls, object_id):
        return cls.collection().update_one(
            {"_id": object_id},
            {
                "$set": {
                    "status": "archived",
                    "updated_at": datetime.now(timezone.utc),
                }
            },
        )

    def to_document(self):
        document: dict[str, Any] = {
            "title": self.title,
            "slug": self.slug,
            "summary": self.summary,
            "body": self.body,
            "status": self.status,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "created_by": self.created_by,
            "updated_by": self.updated_by,
            "published_at": self.published_at,
        }
        optional_fields = (
            "sort_order",
            "type",
            "audience",
            "kind",
            "secure_url",
            "alt_text",
            "caption",
            "storage_key",
            "file_size_bytes",
            "image_url",
            "image_alt_text",
            "image_storage_key",
            "hero_enabled",
            "hero_order",
        )
        for field in optional_fields:
            if field in {"hero_enabled", "hero_order"} and self.collection_name != "media":
                continue
            value = getattr(self, field)
            if value is not None:
                document[field] = value
        return document


class Program(Content):
    collection_name = "programs"


class Story(Content):
    collection_name = "stories"


class Resource(Content):
    collection_name = "resources"


class Media(Content):
    collection_name = "media"


CONTENT_MODELS = {
    "programs": Program,
    "stories": Story,
    "resources": Resource,
    "media": Media,
}


@dataclass(slots=True)
class Inquiry(MongoModel):
    collection_name: ClassVar[str] = "inquiries"
    name: str
    email: str
    phone: str
    category: str
    message: str
    received_at: datetime
    response_due_at: datetime
    updated_at: datetime
    status: str = "new"
    assigned_to: ObjectId | None = None
    notes: list[dict[str, Any]] | None = None

    @classmethod
    def from_form(cls, form):
        now = datetime.now(timezone.utc)
        return cls(
            name=form.name.data.strip(),
            email=form.email.data.strip().lower(),
            phone=form.phone.data.strip(),
            category=form.category.data,
            message=form.message.data.strip(),
            received_at=now,
            response_due_at=now + timedelta(hours=24),
            updated_at=now,
            notes=[],
        )

    def to_document(self):
        return {
            "name": self.name,
            "email": self.email,
            "phone": self.phone,
            "category": self.category,
            "message": self.message,
            "status": self.status,
            "assigned_to": self.assigned_to,
            "notes": self.notes or [],
            "received_at": self.received_at,
            "response_due_at": self.response_due_at,
            "updated_at": self.updated_at,
        }


@dataclass(slots=True)
class Donation(MongoModel):
    collection_name: ClassVar[str] = "donations"
    donor: dict[str, str]
    amount_minor: int
    currency: str
    provider: str
    reference: str
    created_at: datetime
    status: str = "pending"
    provider_transaction_id: str | None = None
    paid_at: datetime | None = None
    acknowledgement_status: str = "pending"
    processed_event_ids: list[str] | None = None

    @classmethod
    def for_checkout(
        cls, name, email, phone, amount_minor, currency, provider
    ):
        return cls(
            donor={
                "name": name.strip(),
                "email": email.strip().lower(),
                "phone": phone.strip(),
            },
            amount_minor=amount_minor,
            currency=currency.upper(),
            provider=provider,
            reference=secrets.token_urlsafe(24),
            created_at=datetime.now(timezone.utc),
            processed_event_ids=[],
        )

    def to_document(self):
        return {
            "donor": self.donor,
            "amount_minor": self.amount_minor,
            "currency": self.currency,
            "provider": self.provider,
            "reference": self.reference,
            "created_at": self.created_at,
            "status": self.status,
            "provider_transaction_id": self.provider_transaction_id,
            "paid_at": self.paid_at,
            "acknowledgement_status": self.acknowledgement_status,
            "processed_event_ids": self.processed_event_ids or [],
        }


@dataclass(slots=True)
class SiteSettings(MongoModel):
    collection_name: ClassVar[str] = "site_settings"
    organization_name: str
    contact_email: str
    whatsapp_number: str
    social_links: dict[str, str]
    donation: dict[str, Any]

    @classmethod
    def defaults(cls, currency, minimum_minor):
        return cls(
            organization_name="Girls of Gold Life Academy",
            contact_email="",
            whatsapp_number="",
            social_links={},
            donation={"currency": currency, "minimum_minor": minimum_minor},
        )

    def to_document(self):
        return {
            "organization_name": self.organization_name,
            "contact_email": self.contact_email,
            "whatsapp_number": self.whatsapp_number,
            "social_links": self.social_links,
            "donation": self.donation,
        }


@dataclass(slots=True)
class StaffAccount(MongoModel):
    collection_name: ClassVar[str] = "staff_users"
    email: str
    name: str
    password_hash: str
    role: str = "admin"
    active: bool = True

    @classmethod
    def for_seed(cls, email, name, password):
        return cls(
            email=email.strip().lower(),
            name=name.strip(),
            password_hash=generate_password_hash(password),
        )

    def to_document(self):
        return {
            "email": self.email,
            "name": self.name,
            "password_hash": self.password_hash,
            "role": self.role,
            "active": self.active,
        }


class WebhookEvent(MongoModel):
    collection_name = "webhook_events"
