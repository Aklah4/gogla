import pytest
from bson import ObjectId
from werkzeug.security import generate_password_hash

from app import create_app
from app.models import StaffAccount
from scripts import seed_admin


@pytest.mark.parametrize("identifier", ["ADMIN", "admin@example.org", "not-an-email"])
def test_admin_login_accepts_stored_identifier(monkeypatch, identifier):
    stored = identifier.lower()
    account = {
        "_id": ObjectId(),
        "email": stored,
        "password_hash": generate_password_hash("a-strong-password"),
        "active": True,
    }

    class Collection:
        def find_one(self, query):
            return account if query == {"email": stored, "active": True} else None

        def update_one(self, query, update):
            assert query == {"_id": account["_id"]}

    monkeypatch.setattr(StaffAccount, "collection", lambda: Collection())
    app = create_app(
        {
            "TESTING": True,
            "AUTO_INIT_DB": False,
            "SECRET_KEY": "test-key",
            "WTF_CSRF_ENABLED": False,
        }
    )
    response = app.test_client().post(
        "/admin/login", data={"email": f" {identifier} ", "password": "a-strong-password"}
    )

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/admin/")


def test_admin_login_rejects_wrong_password(monkeypatch):
    account = {
        "_id": ObjectId(),
        "email": "admin",
        "password_hash": generate_password_hash("a-strong-password"),
        "active": True,
    }

    class Collection:
        def find_one(self, query):
            return account

    monkeypatch.setattr(StaffAccount, "collection", lambda: Collection())
    app = create_app(
        {
            "TESTING": True,
            "AUTO_INIT_DB": False,
            "SECRET_KEY": "test-key",
            "WTF_CSRF_ENABLED": False,
        }
    )
    response = app.test_client().post(
        "/admin/login", data={"email": "admin", "password": "wrong"}
    )

    assert response.status_code == 200
    assert b"not recognized" in response.data


def test_seed_admin_accepts_username(monkeypatch, capsys):
    class Collection:
        def update_one(self, query, update, upsert):
            assert query == {"email": "admin"}
            assert update["$setOnInsert"]["email"] == "admin"
            assert upsert
            return type("Result", (), {"upserted_id": ObjectId()})()

    answers = iter([" Admin ", "Admin Name"])
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))
    monkeypatch.setattr(seed_admin.getpass, "getpass", lambda prompt: "a-strong-password")
    monkeypatch.setattr(StaffAccount, "collection", lambda: Collection())
    app = create_app({"TESTING": True, "AUTO_INIT_DB": False, "SECRET_KEY": "test-key"})
    monkeypatch.setattr(seed_admin, "create_app", lambda: app)

    seed_admin.main()

    assert "Admin account created." in capsys.readouterr().out
