from datetime import datetime
from types import SimpleNamespace

from bson import ObjectId
from werkzeug.security import check_password_hash

from app.models import Donation, Media, Program, SiteSettings, StaffAccount


def test_program_model_builds_persistable_document():
    form = SimpleNamespace(
        title=SimpleNamespace(data="Street to School"),
        slug=SimpleNamespace(data=""),
        summary=SimpleNamespace(data="Helping girls return to education."),
        body=SimpleNamespace(data="Program details."),
        status=SimpleNamespace(data="published"),
        sort_order=SimpleNamespace(data=2),
        image_alt_text=SimpleNamespace(data="Girls at the workshop"),
    )
    actor_id = ObjectId()

    document = Program.from_form(form, actor_id).to_document()

    assert document["slug"] == "street-to-school"
    assert document["status"] == "published"
    assert document["sort_order"] == 2
    assert document["created_by"] == actor_id
    assert document["image_alt_text"] == "Girls at the workshop"
    assert isinstance(document["created_at"], datetime)


def test_donation_model_stores_integer_minor_units_and_generates_reference():
    donation = Donation.for_checkout(
        "A Donor", "DONOR@example.org", "+2348000000000", 125000, "ngn", "paystack"
    ).to_document()

    assert donation["amount_minor"] == 125000
    assert donation["currency"] == "NGN"
    assert donation["donor"]["email"] == "donor@example.org"
    assert donation["reference"]
    assert donation["status"] == "pending"


def test_staff_seed_model_hashes_the_password():
    account = StaffAccount.for_seed(
        "ADMIN@example.org", "GOGLA Admin", "a-very-long-test-password"
    ).to_document()

    assert account["email"] == "admin@example.org"
    assert check_password_hash(account["password_hash"], "a-very-long-test-password")
    assert account["password_hash"] != "a-very-long-test-password"


def test_site_settings_model_creates_initial_defaults():
    settings = SiteSettings.defaults("NGN", 100000).to_document()

    assert settings["donation"] == {"currency": "NGN", "minimum_minor": 100000}
    assert settings["social_links"] == {}


def test_media_edit_preserves_hero_fields():
    form = SimpleNamespace(
        title=SimpleNamespace(data="Community photo"),
        slug=SimpleNamespace(data="community-photo"),
        summary=SimpleNamespace(data=""),
        body=SimpleNamespace(data=""),
        status=SimpleNamespace(data="published"),
        type=SimpleNamespace(data="image"),
        secure_url=SimpleNamespace(data="https://cdn.example.org/community.jpg"),
        alt_text=SimpleNamespace(data="Girls at a GOGLA event"),
        caption=SimpleNamespace(data=""),
        hero_enabled=SimpleNamespace(data=True),
    )
    existing = {
        "hero_enabled": True,
        "hero_order": 4,
        "storage_key": "gogla/image/existing.jpg",
        "file_size_bytes": 12345,
        "created_at": datetime.now(),
    }

    document = Media.from_form(
        form,
        ObjectId(),
        existing=existing,
    ).to_document()

    assert document["hero_enabled"] is True
    assert document["hero_order"] == 4
    assert document["storage_key"] == "gogla/image/existing.jpg"
    assert document["file_size_bytes"] == 12345
