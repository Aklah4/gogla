import re
from types import SimpleNamespace

import pytest
from bson import ObjectId
from werkzeug.security import check_password_hash, generate_password_hash

from app import create_app
from app.models import Inquiry, SiteSettings, StaffAccount


@pytest.fixture
def admin_setup(monkeypatch):
    account = {
        "_id": ObjectId(),
        "email": "admin",
        "role": "admin",
        "active": True,
        "password_hash": generate_password_hash("old-password-123"),
    }
    records = [
        {"_id": ObjectId(), "name": "First", "email": "first@example.org"},
        {"_id": ObjectId(), "name": "Second", "email": "second@example.org"},
    ]

    class StaffCollection:
        def find_one(self, query):
            return account if all(account.get(key) == value for key, value in query.items()) else None

        def update_one(self, query, update):
            if not self.find_one(query):
                return SimpleNamespace(matched_count=0)
            account.update(update["$set"])
            return SimpleNamespace(matched_count=1)

    class InquiryCollection:
        def find(self):
            return self

        def sort(self, *args):
            return self

        def limit(self, count):
            return records[:count]

        def delete_one(self, query):
            matching = next((item for item in records if item["_id"] == query["_id"]), None)
            if matching:
                records.remove(matching)
            return SimpleNamespace(deleted_count=int(matching is not None))

        def delete_many(self, query):
            assert query == {}
            count = len(records)
            records.clear()
            return SimpleNamespace(deleted_count=count)

    class SettingsCollection:
        def find_one(self, query):
            return {"donation": {"currency": "NGN", "minimum_minor": 100}}

    monkeypatch.setattr(StaffAccount, "collection", lambda: StaffCollection())
    monkeypatch.setattr(Inquiry, "collection", lambda: InquiryCollection())
    monkeypatch.setattr(SiteSettings, "collection", lambda: SettingsCollection())
    app = create_app(
        {"TESTING": True, "AUTO_INIT_DB": False, "SECRET_KEY": "test-key",
         "WTF_CSRF_ENABLED": False}
    )
    client = app.test_client()
    with client.session_transaction() as session:
        session["_user_id"] = str(account["_id"])
        session["_fresh"] = True
    return app, client, account, records


def test_admin_changes_password_and_can_log_in_with_it(admin_setup):
    _, client, account, _ = admin_setup
    page = client.get("/admin/settings")
    assert b"Change password" in page.data
    response = client.post(
        "/admin/settings/password",
        data={"current_password": "old-password-123", "new_password": "new-password-123",
              "confirm_password": "new-password-123"},
    )
    assert response.status_code == 302
    assert check_password_hash(account["password_hash"], "new-password-123")
    with client.session_transaction() as session:
        session.clear()
    assert b"not recognized" in client.post(
        "/admin/login", data={"email": "admin", "password": "old-password-123"}
    ).data
    assert client.post(
        "/admin/login", data={"email": "admin", "password": "new-password-123"}
    ).status_code == 302


@pytest.mark.parametrize(
    ("current", "new", "confirm", "message"),
    [
        ("wrong", "new-password-123", "new-password-123", b"Current password is incorrect"),
        ("old-password-123", "short", "short", b"Field must be between"),
        ("old-password-123", "new-password-123", "different-password", b"Passwords must match"),
    ],
)
def test_password_validation_preserves_existing_password(admin_setup, current, new, confirm, message):
    _, client, account, _ = admin_setup
    response = client.post(
        "/admin/settings/password",
        data={"current_password": current, "new_password": new, "confirm_password": confirm},
    )
    assert response.status_code == 400
    assert message in response.data
    assert check_password_hash(account["password_hash"], "old-password-123")


def test_delete_individual_and_all_inquiries(admin_setup):
    _, client, _, records = admin_setup
    first, second = [item["_id"] for item in records]
    records.extend({"_id": ObjectId()} for _ in range(301))
    page = client.get("/admin/inquiries")
    assert b"Delete all inquiries" in page.data
    assert b"Delete inquiry" in page.data
    assert client.post(f"/admin/inquiries/{first}/delete").status_code == 302
    assert records[0]["_id"] == second
    assert len(records) == 302
    assert client.post(f"/admin/inquiries/{first}/delete").status_code == 404
    assert client.post("/admin/inquiries/not-an-id/delete").status_code == 404
    assert client.post("/admin/inquiries/delete-all").status_code == 302
    assert records == []


def test_delete_and_password_actions_require_admin(admin_setup):
    _, client, account, records = admin_setup
    inquiry_id = records[0]["_id"]
    account["role"] = "editor"
    page = client.get("/admin/inquiries")
    assert b"Delete inquiry" not in page.data
    for path in (f"/admin/inquiries/{inquiry_id}/delete", "/admin/inquiries/delete-all",
                 "/admin/settings/password"):
        assert client.post(path).status_code == 403
    assert len(records) == 2
    with client.session_transaction() as session:
        session.clear()
    assert client.post("/admin/inquiries/delete-all").status_code == 302


def test_new_post_actions_require_csrf(admin_setup):
    app, client, account, records = admin_setup
    app.config["WTF_CSRF_ENABLED"] = True
    inquiry_id = records[0]["_id"]
    for path in (f"/admin/inquiries/{inquiry_id}/delete", "/admin/inquiries/delete-all",
                 "/admin/settings/password"):
        assert client.post(path).status_code == 400
    page = client.get("/admin/inquiries")
    token = re.search(rb'name="csrf_token" value="([^"]+)"', page.data).group(1).decode()
    assert client.post(
        f"/admin/inquiries/{inquiry_id}/delete", data={"csrf_token": token}
    ).status_code == 302
    settings = client.get("/admin/settings")
    token = re.search(rb'name="csrf_token" type="hidden" value="([^"]+)"', settings.data).group(1).decode()
    assert client.post(
        "/admin/settings/password",
        data={"csrf_token": token, "current_password": "old-password-123",
              "new_password": "new-password-123", "confirm_password": "new-password-123"},
    ).status_code == 302
    assert check_password_hash(account["password_hash"], "new-password-123")
    assert client.post("/admin/inquiries/delete-all", data={"csrf_token": token}).status_code == 302
    assert records == []


def test_invalid_site_settings_still_renders_password_form(admin_setup):
    _, client, _, _ = admin_setup
    response = client.post("/admin/settings", data={"currency": "invalid"})
    assert response.status_code == 400
    assert b"Change password" in response.data
