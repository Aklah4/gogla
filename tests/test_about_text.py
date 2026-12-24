import re

import pytest
from bson import ObjectId

from app import create_app
from app.models import ABOUT_TEXT_DEFAULTS, Media, Program, SiteSettings, StaffAccount, Story


@pytest.fixture
def about_text_setup(monkeypatch):
    settings = {"donation": {"currency": "NGN", "minimum_minor": 100}, "contact_email": "contact@example.org"}
    account = {"_id": ObjectId(), "email": "admin", "role": "admin", "active": True}

    class SettingsCollection:
        def find_one(self, query):
            assert query == {"_id": "global"}
            return settings

        def update_one(self, query, update, upsert=False):
            assert query == {"_id": "global"}
            assert upsert
            settings.update(update["$set"])

    class StaffCollection:
        def find_one(self, query):
            return account if query["_id"] == account["_id"] else None

    monkeypatch.setattr(SiteSettings, "collection", lambda: SettingsCollection())
    monkeypatch.setattr(StaffAccount, "collection", lambda: StaffCollection())
    for model in (Media, Program, Story):
        monkeypatch.setattr(model, "list_published", lambda **kwargs: [])

    app = create_app(
        {"TESTING": True, "AUTO_INIT_DB": False, "SECRET_KEY": "test-key",
         "WTF_CSRF_ENABLED": False}
    )
    app.context_processor(lambda: {"site_settings": settings})
    client = app.test_client()
    with client.session_transaction() as session:
        session["_user_id"] = str(account["_id"])
        session["_fresh"] = True
    return app, client, settings, account


def test_admin_can_edit_each_pages_text_without_affecting_other_settings(about_text_setup):
    _, client, settings, _ = about_text_setup
    for path, prefix in (("/", "home"), ("/about", "about")):
        page = client.get(path)
        assert page.status_code == 200
        for section in ("story", "reach", "approach"):
            assert ABOUT_TEXT_DEFAULTS[f"{prefix}_{section}"].encode() in page.data

    form_page = client.get("/admin/settings")
    for default in ABOUT_TEXT_DEFAULTS.values():
        assert default.encode() in form_page.data

    values = {name: f"Updated {name} <strong>text</strong>" for name in ABOUT_TEXT_DEFAULTS}
    assert client.post("/admin/settings/about-text", data=values).status_code == 302
    assert settings["about_text"] == values
    assert settings["contact_email"] == "contact@example.org"
    assert settings["donation"] == {"currency": "NGN", "minimum_minor": 100}

    for path, prefix in (("/", "home"), ("/about", "about")):
        page = client.get(path)
        for section in ("story", "reach", "approach"):
            assert f"Updated {prefix}_{section} &lt;strong&gt;text&lt;/strong&gt;".encode() in page.data
        other = "about" if prefix == "home" else "home"
        assert f"Updated {other}_story".encode() not in page.data

    page = client.get("/admin/settings")
    for name in values:
        assert f"Updated {name}".encode() in page.data


@pytest.mark.parametrize("invalid", [" ", "x" * 1001])
def test_invalid_text_is_not_saved(about_text_setup, invalid):
    _, client, settings, _ = about_text_setup
    values = dict(ABOUT_TEXT_DEFAULTS, home_story=invalid)
    response = client.post("/admin/settings/about-text", data=values)
    assert response.status_code == 400
    assert "about_text" not in settings
    assert b'action="/admin/settings"' in response.data
    assert b"Change password" in response.data
    assert b'href="/admin/settings" aria-current="page"' in response.data


def test_missing_text_fields_use_current_defaults(about_text_setup):
    _, client, settings, _ = about_text_setup
    settings["about_text"] = {"home_story": "Custom story"}
    assert b"Custom story" in client.get("/").data
    assert ABOUT_TEXT_DEFAULTS["home_reach"].encode() in client.get("/").data
    assert ABOUT_TEXT_DEFAULTS["about_story"].encode() in client.get("/about").data
    assert ABOUT_TEXT_DEFAULTS["about_approach"].encode() in client.get("/admin/settings").data


def test_about_text_requires_admin_and_csrf(about_text_setup):
    app, client, settings, account = about_text_setup
    account["role"] = "editor"
    assert client.post("/admin/settings/about-text", data=ABOUT_TEXT_DEFAULTS).status_code == 403
    assert "about_text" not in settings
    account["role"] = "admin"
    app.config["WTF_CSRF_ENABLED"] = True
    assert client.post("/admin/settings/about-text", data=ABOUT_TEXT_DEFAULTS).status_code == 400
    page = client.get("/admin/settings")
    token = re.search(rb'name="csrf_token" type="hidden" value="([^"]+)"', page.data).group(1).decode()
    assert client.post(
        "/admin/settings/about-text", data={**ABOUT_TEXT_DEFAULTS, "csrf_token": token}
    ).status_code == 302
    assert settings["about_text"] == ABOUT_TEXT_DEFAULTS
