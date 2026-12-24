from app import create_app
from app.admin.forms import ContentForm
from app.models import (
    Donation,
    Inquiry,
    Media,
    Program,
    Resource,
    SiteSettings,
    StaffAccount,
    Story,
)
from app.media.storage import StorageError
import app.admin.routes as admin_routes
from bson import ObjectId
from flask import render_template
import pytest


def _test_app():
    return create_app(
        {
            "TESTING": True,
            "AUTO_INIT_DB": False,
            "SECRET_KEY": "test-key",
            "WTF_CSRF_ENABLED": False,
        }
    )


def test_public_page_render_and_security_header(monkeypatch):
    monkeypatch.setattr(Media, "list_published", lambda **kwargs: [])
    response = _test_app().test_client().get("/about")

    assert response.status_code == 200
    assert b"Transforming lives since 2018" in response.data
    assert response.headers["X-Content-Type-Options"] == "nosniff"


def test_unknown_page_returns_custom_not_found_page():
    response = _test_app().test_client().get("/does-not-exist")

    assert response.status_code == 404
    assert b"Page not found" in response.data


def test_admin_dashboard_uses_sidebar_instead_of_public_navigation(monkeypatch):
    class Collection:
        def find_one(self, query):
            return {"_id": query["_id"], "email": "staff@example.com", "role": "admin"}

        def count_documents(self, query):
            return 0

        def find(self):
            return self

        def sort(self, *args):
            return self

        def limit(self, count):
            return []

    collection = Collection()
    for model in (StaffAccount, Inquiry, Donation):
        monkeypatch.setattr(model, "collection", lambda: collection)

    client = _test_app().test_client()
    login = client.get("/admin/login")
    with client.session_transaction() as session:
        session["_user_id"] = str(ObjectId())
        session["_fresh"] = True
    dashboard = client.get("/admin/")

    assert login.status_code == 200
    assert b'aria-label="Main navigation"' in login.data
    assert b'aria-controls="public-navigation" aria-expanded="false"' in login.data
    assert b"static/js/navigation.js" in login.data
    assert dashboard.status_code == 200
    assert b'aria-label="Admin navigation"' in dashboard.data
    assert b'aria-label="Main navigation"' not in dashboard.data
    assert b"static/js/motion.js" not in dashboard.data
    assert b"static/js/navigation.js" not in dashboard.data
    for path in (
        b"/admin/content/programs",
        b"/admin/content/stories",
        b"/admin/content/resources",
        b"/admin/content/media",
        b"/admin/inquiries",
        b"/admin/donations",
        b"/admin/settings",
    ):
        assert b'href="' + path + b'"' in dashboard.data
    assert b'action="/admin/logout"' in dashboard.data
    assert b'href="/admin/login">Staff</a>' not in dashboard.data


def test_dashboard_sidebar_respects_finance_role(monkeypatch):
    class Collection:
        def find_one(self, query):
            return {"_id": query["_id"], "email": "finance", "role": "finance"}

        def count_documents(self, query):
            return 0

        def find(self):
            return self

        def sort(self, *args):
            return self

        def limit(self, count):
            return []

    collection = Collection()
    for model in (StaffAccount, Inquiry, Donation):
        monkeypatch.setattr(model, "collection", lambda: collection)

    client = _test_app().test_client()
    with client.session_transaction() as session:
        session["_user_id"] = str(ObjectId())
        session["_fresh"] = True
    dashboard = client.get("/admin/")

    assert dashboard.status_code == 200
    assert b'href="/admin/donations"' in dashboard.data
    assert b'href="/admin/inquiries"' not in dashboard.data
    assert b'href="/admin/content/programs"' not in dashboard.data
    assert b'href="/admin/settings"' not in dashboard.data
    assert b"Recent donations" in dashboard.data


def test_content_page_keeps_sidebar_and_marks_current_section(monkeypatch):
    class Collection:
        def find_one(self, query):
            return {"_id": query["_id"], "email": "editor", "role": "editor"}

    monkeypatch.setattr(StaffAccount, "collection", lambda: Collection())
    monkeypatch.setattr(Program, "list_admin", lambda: [])
    client = _test_app().test_client()
    with client.session_transaction() as session:
        session["_user_id"] = str(ObjectId())
        session["_fresh"] = True

    response = client.get("/admin/content/programs")

    assert response.status_code == 200
    assert b'aria-label="Admin navigation"' in response.data
    assert b'href="/admin/content/programs" aria-current="page"' in response.data
    assert b'href="/admin/content/programs/new"' in response.data
    assert b'href="/admin/donations"' not in response.data
    assert b'href="/admin/settings"' not in response.data


def test_homepage_shows_contact_in_navigation_not_footer(monkeypatch):
    for model in (Media, Program, Story):
        monkeypatch.setattr(model, "list_published", lambda **kwargs: [])

    response = _test_app().test_client().get("/")

    assert response.status_code == 200
    navigation = response.data.split(b'<nav id="public-navigation"', 1)[1].split(b"</nav>", 1)[0]
    footer = response.data.split(b'<footer class="site-footer">', 1)[1].split(b"</footer>", 1)[0]
    assert b'href="/contact">Contact</a>' in navigation
    assert b'href="/contact">Contact</a>' not in footer
    assert b'href="/admin/login">Staff</a>' not in footer


def test_homepage_uses_cms_images_for_its_sections(monkeypatch):
    program = {
        "title": "Community outreach",
        "slug": "community-outreach",
        "summary": "Mentorship and workshops for girls.",
        "image_url": "https://cdn.example.org/outreach.jpg",
        "image_alt_text": "Girls at an outreach event",
    }
    image = {
        "secure_url": "https://cdn.example.org/community.jpg",
        "alt_text": "GOGLA community",
    }
    monkeypatch.setattr(Program, "list_published", lambda **kwargs: [program])
    monkeypatch.setattr(Story, "list_published", lambda **kwargs: [])
    monkeypatch.setattr(Media, "list_published", lambda **kwargs: [image])

    response = _test_app().test_client().get("/")

    assert response.status_code == 200
    assert b"About Us" in response.data
    assert b"Our Core Values" in response.data
    assert b"Our Impact" in response.data
    assert b"Community outreach" in response.data
    assert b"https://cdn.example.org/outreach.jpg" in response.data


@pytest.mark.parametrize("photo_count", [0, 1, 2, 3, 12])
def test_homepage_renders_enabled_hero_photos_and_keeps_fallback_content(
    monkeypatch, photo_count
):
    enabled_photos = [
        {
            "secure_url": f"https://cdn.example.org/hero-{index}.jpg",
            "alt_text": f"Hero image {index}",
            "hero_enabled": True,
            "hero_order": index,
            "kind": "image",
            "status": "published",
        }
        for index in range(photo_count)
    ]
    calls = []

    def list_media(**kwargs):
        calls.append(kwargs)
        filters = kwargs.get("filters", {})
        if filters.get("hero_enabled"):
            return enabled_photos[:12]
        return []

    monkeypatch.setattr(Media, "list_published", list_media)
    monkeypatch.setattr(Program, "list_published", lambda **kwargs: [])
    monkeypatch.setattr(Story, "list_published", lambda **kwargs: [])

    response = _test_app().test_client().get("/")

    assert response.status_code == 200
    assert b"Empowering girls to discover their identity" in response.data
    hero_query = next(call for call in calls if call.get("filters", {}).get("hero_enabled"))
    assert hero_query == {
        "filters": {"kind": "image", "hero_enabled": True},
        "sort_by": "hero_order",
        "direction": 1,
        "limit": 12,
    }
    assert response.data.count(b'class="hero-photo"') == photo_count
    hero = response.data.split(b'<section class="home-hero">', 1)[1].split(
        b"</section>", 1
    )[0]
    assert hero.count(b"Girls of Gold Life Academy") == 1
    assert hero.index(b"hero-logo") < hero.index(b"Rebranding the Girl Child")
    assert hero.index(b"Rebranding the Girl Child") < hero.index(b"<h1>Empowering")
    assert hero.index(b"<h1>Empowering") < hero.index(b"GOGLA News")
    assert hero.index(b"GOGLA News") < hero.index(b"Support our work")
    if photo_count:
        assert b'class="hero-photo-scroller"' in response.data
        assert b'class="hero-photo-toggle" type="button" hidden>Pause photos</button>' in hero
        assert hero.index(b"Rebranding the Girl Child") < hero.index(b'class="hero-photo-frame"')
        assert hero.index(b'class="hero-photo-frame"') < hero.index(b"<h1>Empowering")
    else:
        assert b'class="hero-photo-scroller"' not in response.data
        assert b'class="hero-photo-toggle"' not in hero


def test_homepage_query_excludes_hidden_hero_photos(monkeypatch):
    photos = [
        {
            "secure_url": "https://cdn.example.org/visible.jpg",
            "alt_text": "Visible",
            "hero_enabled": True,
        },
        {
            "secure_url": "https://cdn.example.org/hidden.jpg",
            "alt_text": "Hidden",
            "hero_enabled": False,
        },
    ]

    def list_media(**kwargs):
        if kwargs.get("filters", {}).get("hero_enabled"):
            return [photo for photo in photos if photo["hero_enabled"]]
        return []

    monkeypatch.setattr(Media, "list_published", list_media)
    monkeypatch.setattr(Program, "list_published", lambda **kwargs: [])
    monkeypatch.setattr(Story, "list_published", lambda **kwargs: [])

    response = _test_app().test_client().get("/")

    assert b"https://cdn.example.org/visible.jpg" in response.data
    assert b"https://cdn.example.org/hidden.jpg" not in response.data


def test_motion_script_is_loaded_on_public_homepage(monkeypatch):
    for model in (Media, Program, Story):
        monkeypatch.setattr(model, "list_published", lambda **kwargs: [])

    public_response = _test_app().test_client().get("/")
    assert b"static/js/motion.js" in public_response.data


def test_program_editor_exposes_featured_image_upload():
    app = _test_app()

    with app.test_request_context("/admin/content/programs/new"):
        page = render_template(
            "admin/content_form.html",
            form=ContentForm(),
            kind="programs",
            heading="New content",
        )

    assert 'enctype="multipart/form-data"' in page
    assert 'name="image_file"' in page
    assert 'name="image_alt_text"' in page


def test_editor_can_hide_hero_photo(monkeypatch):
    item_id = ObjectId()
    item = {"_id": item_id, "hero_enabled": True, "hero_order": 1}

    class StaffCollection:
        def find_one(self, query):
            return {
                "_id": query["_id"],
                "email": "editor",
                "name": "Editor",
                "role": "editor",
                "active": True,
            }

    class MediaCollection:
        def find(self, query=None):
            return []

        def update_one(self, query, update):
            assert query == {"_id": item_id}

    monkeypatch.setattr(StaffAccount, "collection", lambda: StaffCollection())
    monkeypatch.setattr(Media, "collection", lambda: MediaCollection())
    monkeypatch.setattr(Media, "find_by_id", lambda object_id: item)

    app = _test_app()
    client = app.test_client()
    with client.session_transaction() as session:
        session["_user_id"] = str(ObjectId())
        session["_fresh"] = True

    response = client.post(f"/admin/content/media/{item_id}/hero-hide")

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/admin/content/media")


def test_editor_can_reorder_hero_photos(monkeypatch):
    first_id = ObjectId()
    second_id = ObjectId()

    class StaffCollection:
        def find_one(self, query):
            return {
                "_id": query["_id"],
                "email": "editor",
                "name": "Editor",
                "role": "editor",
                "active": True,
            }

    class MediaCollection:
        def update_one(self, query, update):
            assert "_id" in query
            assert "hero_order" in update["$set"]

    monkeypatch.setattr(StaffAccount, "collection", lambda: StaffCollection())
    monkeypatch.setattr(Media, "collection", lambda: MediaCollection())
    monkeypatch.setattr(
        admin_routes,
        "_hero_photos",
        lambda: [
            {"_id": first_id, "hero_order": 1},
            {"_id": second_id, "hero_order": 2},
        ],
    )

    app = _test_app()
    client = app.test_client()
    with client.session_transaction() as session:
        session["_user_id"] = str(ObjectId())
        session["_fresh"] = True

    response = client.post(
        f"/admin/content/media/{second_id}/hero/up"
    )

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/admin/content/media")


def test_editor_can_upload_hero_photo(monkeypatch):
    class StaffCollection:
        def find_one(self, query):
            return {
                "_id": query["_id"],
                "email": "editor",
                "name": "Editor",
                "role": "editor",
                "active": True,
            }

    class FakeUploadForm:
        def __init__(self):
            self.hero_enabled = type("Field", (), {"data": True})()
            self.alt_text = type("Field", (), {"data": "Girls at an event"})()
            self.title = type("Field", (), {"data": "Hero photo"})()
            self.file = type("Field", (), {"data": object()})()

        def validate_on_submit(self):
            return True

    class FakeDocument:
        hero_enabled = False
        hero_order = 0

        def insert(self):
            return ObjectId()

    monkeypatch.setattr(StaffAccount, "collection", lambda: StaffCollection())
    monkeypatch.setattr(admin_routes, "UploadForm", FakeUploadForm)
    monkeypatch.setattr(admin_routes, "_hero_photos", lambda: [])
    monkeypatch.setattr(
        admin_routes,
        "upload_to_storage",
        lambda *args, **kwargs: {
            "storage_key": "gogla/image/photo.jpg",
            "secure_url": "https://cdn.example.org/photo.jpg",
            "kind": "image",
            "file_size_bytes": 1000,
        },
    )
    monkeypatch.setattr(
        Media,
        "from_upload",
        lambda *args, **kwargs: FakeDocument(),
    )

    app = _test_app()
    client = app.test_client()
    with client.session_transaction() as session:
        session["_user_id"] = str(ObjectId())
        session["_fresh"] = True

    response = client.post("/admin/media/upload")

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/admin/content/media")


def test_editor_cannot_permanently_delete_media(monkeypatch):
    item_id = ObjectId()

    class StaffCollection:
        def find_one(self, query):
            return {
                "_id": query["_id"],
                "email": "editor",
                "name": "Editor",
                "role": "editor",
                "active": True,
            }

    monkeypatch.setattr(StaffAccount, "collection", lambda: StaffCollection())

    app = _test_app()
    client = app.test_client()
    with client.session_transaction() as session:
        session["_user_id"] = str(ObjectId())
        session["_fresh"] = True

    response = client.post(f"/admin/content/media/{item_id}/delete-permanent")

    assert response.status_code == 403


def test_hero_mutation_requires_csrf(monkeypatch):
    item_id = ObjectId()

    class StaffCollection:
        def find_one(self, query):
            return {
                "_id": query["_id"],
                "email": "admin",
                "name": "Admin",
                "role": "admin",
                "active": True,
            }

    monkeypatch.setattr(StaffAccount, "collection", lambda: StaffCollection())

    app = create_app(
        {
            "TESTING": True,
            "AUTO_INIT_DB": False,
            "SECRET_KEY": "test-key",
            "WTF_CSRF_ENABLED": True,
        }
    )
    client = app.test_client()
    with client.session_transaction() as session:
        session["_user_id"] = str(ObjectId())
        session["_fresh"] = True

    response = client.post(f"/admin/content/media/{item_id}/hero-hide")

    assert response.status_code == 400


def test_permanent_delete_is_blocked_for_elsewhere_usage(monkeypatch):
    item_id = ObjectId()
    item = {
        "_id": item_id,
        "title": "Shared photo",
        "secure_url": "https://cdn.example.org/shared.jpg",
        "storage_key": "gogla/image/shared.jpg",
    }

    class StaffCollection:
        def find_one(self, query):
            return {
                "_id": query["_id"],
                "email": "admin",
                "name": "Admin",
                "role": "admin",
                "active": True,
            }

    monkeypatch.setattr(StaffAccount, "collection", lambda: StaffCollection())
    monkeypatch.setattr(Media, "find_by_id", lambda object_id: item)
    monkeypatch.setattr(admin_routes, "_media_is_used_elsewhere", lambda media: True)

    app = _test_app()
    client = app.test_client()
    with client.session_transaction() as session:
        session["_user_id"] = str(ObjectId())
        session["_fresh"] = True

    response = client.post(f"/admin/content/media/{item_id}/delete-permanent")

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/admin/content/media")


def test_storage_failure_keeps_database_record(monkeypatch):
    item_id = ObjectId()
    item = {
        "_id": item_id,
        "title": "Hero photo",
        "secure_url": "https://cdn.example.org/hero.jpg",
        "storage_key": "gogla/image/hero.jpg",
    }
    deleted = []

    class StaffCollection:
        def find_one(self, query):
            return {
                "_id": query["_id"],
                "email": "admin",
                "name": "Admin",
                "role": "admin",
                "active": True,
            }

    class MediaCollection:
        def delete_one(self, query):
            deleted.append(query)
            return type("Result", (), {"deleted_count": 1})()

    monkeypatch.setattr(StaffAccount, "collection", lambda: StaffCollection())
    monkeypatch.setattr(Media, "collection", lambda: MediaCollection())
    monkeypatch.setattr(Media, "find_by_id", lambda object_id: item)
    monkeypatch.setattr(admin_routes, "_media_is_used_elsewhere", lambda media: False)

    def fail_delete(storage_key):
        raise StorageError("The stored file could not be deleted.")

    monkeypatch.setattr(admin_routes, "delete_from_storage", fail_delete)

    app = _test_app()
    client = app.test_client()
    with client.session_transaction() as session:
        session["_user_id"] = str(ObjectId())
        session["_fresh"] = True

    response = client.post(f"/admin/content/media/{item_id}/delete-permanent")

    assert response.status_code == 302
    assert deleted == []


def test_existing_pdf_cannot_be_enabled_as_hero():
    valid, error = admin_routes._existing_image_can_be_hero(
        {
            "kind": "resource",
            "storage_key": "gogla/resource/document.pdf",
            "file_size_bytes": 1000,
        }
    )
    assert valid is False
    assert "Only uploaded image" in error


def test_existing_image_over_three_mb_cannot_be_enabled_as_hero():
    valid, error = admin_routes._existing_image_can_be_hero(
        {
            "kind": "image",
            "storage_key": "gogla/image/large.jpg",
            "file_size_bytes": 3 * 1024 * 1024 + 1,
        }
    )
    assert valid is False
    assert "3 MB" in error


def test_existing_image_at_three_mb_can_be_enabled_as_hero():
    valid, error = admin_routes._existing_image_can_be_hero(
        {
            "kind": "image",
            "storage_key": "gogla/image/photo.jpg",
            "file_size_bytes": 3 * 1024 * 1024,
        }
    )
    assert valid is True
    assert error is None


def test_usage_check_covers_content_media_and_site_settings(monkeypatch):
    item = {
        "_id": ObjectId(),
        "secure_url": "https://cdn.example.org/shared.jpg",
        "storage_key": "gogla/image/shared.jpg",
    }

    class EmptyCollection:
        def find_one(self, query):
            return None

    monkeypatch.setattr(Program, "collection", lambda: EmptyCollection())
    monkeypatch.setattr(Story, "collection", lambda: EmptyCollection())
    monkeypatch.setattr(Resource, "collection", lambda: EmptyCollection())
    monkeypatch.setattr(Media, "collection", lambda: EmptyCollection())

    class SettingsCollection:
        def find_one(self, query):
            return {
                "_id": "global",
                "social_links": {
                    "instagram": "https://cdn.example.org/shared.jpg",
                },
            }

    monkeypatch.setattr(SiteSettings, "collection", lambda: SettingsCollection())

    assert admin_routes._media_is_used_elsewhere(item) is True


def test_usage_check_detects_url_and_storage_key_across_content_types(monkeypatch):
    item = {
        "_id": ObjectId(),
        "secure_url": "https://cdn.example.org/shared.jpg",
        "storage_key": "gogla/image/shared.jpg",
    }

    class MatchingCollection:
        def find_one(self, query):
            return {"matched": True}

    class EmptySettingsCollection:
        def find_one(self, query):
            return None

    for model in (Program, Story, Resource, Media):
        monkeypatch.setattr(model, "collection", lambda matching=MatchingCollection(): matching)
        assert admin_routes._media_is_used_elsewhere(item) is True

    monkeypatch.setattr(SiteSettings, "collection", lambda: EmptySettingsCollection())
