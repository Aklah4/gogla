from io import BytesIO
import re

from bson import ObjectId
import pytest
from pymongo.errors import AutoReconnect

from app import create_app
import app.admin.routes as admin_routes
from app.models import Media, Program, Resource, SiteSettings, StaffAccount, Story


@pytest.fixture
def about_setup(monkeypatch):
    settings = {}
    media_records = []
    uploaded = []
    deleted = []
    role = {"value": "editor"}

    class StaffCollection:
        def find_one(self, query):
            return {"_id": query["_id"], "email": "staff", "role": role["value"]}

    class SettingsCollection:
        def find_one(self, query):
            return settings

        def update_one(self, query, update, upsert=False):
            assert query == {"_id": "global"}
            assert upsert
            settings.update(update["$set"])

    class S3Client:
        def put_object(self, **kwargs):
            uploaded.append(kwargs)

        def delete_object(self, **kwargs):
            deleted.append(kwargs)

    monkeypatch.setattr(StaffAccount, "collection", lambda: StaffCollection())
    monkeypatch.setattr(SiteSettings, "collection", lambda: SettingsCollection())
    monkeypatch.setattr(Media, "insert", lambda self: media_records.append(self.to_document()))
    monkeypatch.setattr(Media, "list_admin", lambda: [])
    monkeypatch.setattr(Media, "list_published", lambda **kwargs: [])
    monkeypatch.setattr(Program, "list_published", lambda **kwargs: [])
    monkeypatch.setattr(Story, "list_published", lambda **kwargs: [])
    monkeypatch.setattr("app.media.storage.boto3.client", lambda *args, **kwargs: S3Client())

    def make_client(csrf=False):
        app = create_app(
            {
                "TESTING": True,
                "AUTO_INIT_DB": False,
                "SECRET_KEY": "test-key",
                "WTF_CSRF_ENABLED": csrf,
                "STORAGE_BUCKET": "test-bucket",
                "STORAGE_PUBLIC_BASE_URL": "https://cdn.example.org",
                "STORAGE_ENDPOINT_URL": "",
            }
        )
        app.context_processor(lambda: {"site_settings": settings})
        client = app.test_client()
        with client.session_transaction() as session:
            session["_user_id"] = str(ObjectId())
            session["_fresh"] = True
        return client

    return make_client, settings, media_records, uploaded, deleted, role


def _upload(client, content=b"\xff\xd8\xfftest", filename="photo.jpg", alt="Girls learning"):
    return client.post(
        "/admin/media/about-image",
        data={"file": (BytesIO(content), filename), "alt_text": alt},
    )


def test_about_upload_replaces_preview_and_home_image_without_deleting_old_file(about_setup):
    make_client, settings, media_records, uploaded, deleted, _ = about_setup
    client = make_client()

    assert _upload(client).status_code == 302
    old_image = settings["about_image"].copy()
    assert _upload(client, alt="New image").status_code == 302

    image = settings["about_image"]
    assert image["secure_url"] != old_image["secure_url"]
    assert image["alt_text"] == "New image"
    assert len(uploaded) == len(media_records) == 2
    assert all(record["status"] == "draft" for record in media_records)
    assert all(record["published_at"] is None for record in media_records)
    assert deleted == []
    page = client.get("/admin/content/media").get_data(as_text=True)
    assert "About Us image" in page
    assert 'for="about-image-file"' in page
    assert 'id="about-image-file"' in page
    assert 'for="about-image-alt-text"' in page
    assert 'id="about-image-alt-text"' in page
    assert image["secure_url"] in page
    assert 'alt="New image"' in page
    home = client.get("/").get_data(as_text=True)
    assert f'src="{image["secure_url"]}" alt="New image"' in home
    assert old_image["secure_url"] not in home


@pytest.mark.parametrize("failure_point", ["media", "settings"])
def test_about_upload_reports_database_failure(about_setup, monkeypatch, failure_point):
    make_client, settings, media_records, uploaded, deleted, _ = about_setup
    client = make_client()

    def fail(*args, **kwargs):
        raise AutoReconnect("database unavailable")

    if failure_point == "media":
        monkeypatch.setattr(Media, "insert", fail)
    else:
        class FailingSettingsCollection:
            update_one = staticmethod(fail)

        monkeypatch.setattr(SiteSettings, "collection", lambda: FailingSettingsCollection())

    response = _upload(client)
    assert response.status_code == 302
    assert len(uploaded) == 1
    assert len(media_records) == (failure_point == "settings")
    assert not settings
    assert not deleted
    with client.session_transaction() as session:
        assert any(category == "error" for category, _ in session["_flashes"])


def test_home_about_placeholder_does_not_use_general_media(about_setup, monkeypatch):
    make_client, _, _, _, _, _ = about_setup
    general = {"secure_url": "https://cdn.example.org/general.jpg", "alt_text": "General"}
    monkeypatch.setattr(
        Media,
        "list_published",
        lambda **kwargs: [] if kwargs.get("filters", {}).get("hero_enabled") else [general],
    )

    home = make_client().get("/").get_data(as_text=True)
    about_section = home.split('<section class="section home-about-section">', 1)[1].split(
        "</section>", 1
    )[0]
    assert 'class="home-about-placeholder"' in about_section
    assert general["secure_url"] not in about_section


@pytest.mark.parametrize(
    ("content", "filename"),
    [(b"%PDF-1.7", "file.pdf"), (b"\xff\xd8\xff" + b"x" * (3 * 1024 * 1024), "big.jpg")],
)
def test_about_upload_rejects_nonimages_and_oversized_files(about_setup, content, filename):
    make_client, settings, media_records, uploaded, _, _ = about_setup
    response = _upload(make_client(), content=content, filename=filename)
    assert response.status_code == 302
    assert not settings
    assert not media_records
    assert not uploaded


@pytest.mark.parametrize("role", ["admin", "editor", "finance"])
def test_about_upload_permissions(about_setup, role):
    make_client, settings, _, uploaded, _, active_role = about_setup
    active_role["value"] = role
    response = _upload(make_client())
    assert response.status_code == (403 if role == "finance" else 302)
    assert bool(settings) == bool(uploaded) == (role != "finance")


def test_about_upload_requires_csrf(about_setup):
    make_client, settings, _, uploaded, _, _ = about_setup
    client = make_client(csrf=True)
    assert _upload(client).status_code == 400
    assert not settings
    assert not uploaded

    page = client.get("/admin/content/media").get_data(as_text=True)
    form = page.split('action="/admin/media/about-image"', 1)[1].split("</form>", 1)[0]
    token = re.search(r'name="csrf_token" type="hidden" value="([^"]+)"', form)
    assert token
    response = client.post(
        "/admin/media/about-image",
        data={
            "file": (BytesIO(b"\xff\xd8\xfftest"), "photo.jpg"),
            "alt_text": "Girls learning",
            "csrf_token": token.group(1),
        },
    )
    assert response.status_code == 302
    assert settings["about_image"]["alt_text"] == "Girls learning"


def test_active_about_image_blocks_permanent_media_deletion(about_setup, monkeypatch):
    make_client, settings, _, _, deleted, role = about_setup
    role["value"] = "admin"
    item_id = ObjectId()
    item = {
        "_id": item_id,
        "secure_url": "https://cdn.example.org/image.jpg",
        "storage_key": "gogla/image/image.jpg",
    }
    settings["about_image"] = {
        "secure_url": item["secure_url"],
        "storage_key": item["storage_key"],
        "alt_text": "Image",
    }

    class EmptyCollection:
        def find_one(self, query):
            return None

    for model in (Program, Story, Resource, Media):
        monkeypatch.setattr(model, "collection", lambda: EmptyCollection())
    monkeypatch.setattr(Media, "find_by_id", lambda object_id: item)
    monkeypatch.setattr(admin_routes, "delete_from_storage", lambda key: deleted.append(key))

    client = make_client()
    response = client.post(f"/admin/content/media/{item_id}/delete-permanent")
    assert response.status_code == 302
    assert deleted == []
    with client.session_transaction() as session:
        assert any("used elsewhere" in message for _, message in session["_flashes"])
