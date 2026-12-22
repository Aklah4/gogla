from io import BytesIO

import pytest
from werkzeug.datastructures import FileStorage

from app import create_app
from app.media.storage import (
    MAX_HERO_IMAGE_BYTES,
    StorageError,
    delete_from_storage,
    upload_to_storage,
)


def test_featured_image_upload_rejects_non_image_files():
    app = create_app(
        {
            "TESTING": True,
            "AUTO_INIT_DB": False,
            "SECRET_KEY": "test-key",
            "STORAGE_BUCKET": "test-bucket",
            "STORAGE_PUBLIC_BASE_URL": "https://cdn.example.org",
        }
    )
    pdf = FileStorage(stream=BytesIO(b"%PDF-1.7"), filename="document.pdf")

    with app.app_context(), pytest.raises(StorageError, match="Choose an image"):
        upload_to_storage(pdf, allowed_kinds={"image"})


def test_hero_upload_limit_is_three_megabytes():
    assert MAX_HERO_IMAGE_BYTES == 3 * 1024 * 1024


def test_storage_delete_uses_configured_bucket(monkeypatch):
    app = create_app(
        {
            "TESTING": True,
            "AUTO_INIT_DB": False,
            "SECRET_KEY": "test-key",
            "STORAGE_BUCKET": "test-bucket",
            "STORAGE_REGION": "eu-west-1",
            "STORAGE_ACCESS_KEY_ID": "test-access",
            "STORAGE_SECRET_ACCESS_KEY": "test-secret",
        }
    )

    class Client:
        def __init__(self):
            self.deleted = None

        def delete_object(self, **kwargs):
            self.deleted = kwargs

    client = Client()
    monkeypatch.setattr("app.media.storage.boto3.client", lambda *args, **kwargs: client)

    with app.app_context():
        delete_from_storage("gogla/image/photo.jpg")

    assert client.deleted == {
        "Bucket": "test-bucket",
        "Key": "gogla/image/photo.jpg",
    }


@pytest.mark.parametrize(
    ("endpoint", "region"),
    [(None, "eu-west-1"), ("https://account.r2.cloudflarestorage.com", "auto")],
)
def test_upload_and_delete_use_the_same_s3_configuration(monkeypatch, endpoint, region):
    calls = []

    class Client:
        def put_object(self, **kwargs):
            calls.append(("put", kwargs))

        def delete_object(self, **kwargs):
            calls.append(("delete", kwargs))

    def make_client(service, **kwargs):
        assert service == "s3"
        assert kwargs == {
            "endpoint_url": endpoint,
            "region_name": region,
            "aws_access_key_id": "test-access",
            "aws_secret_access_key": "test-secret",
        }
        return Client()

    monkeypatch.setattr("app.media.storage.boto3.client", make_client)
    app = create_app(
        {
            "TESTING": True,
            "AUTO_INIT_DB": False,
            "SECRET_KEY": "test-key",
            "STORAGE_BUCKET": "test-bucket",
            "STORAGE_REGION": region,
            "STORAGE_ACCESS_KEY_ID": "test-access",
            "STORAGE_SECRET_ACCESS_KEY": "test-secret",
            "STORAGE_ENDPOINT_URL": endpoint,
            "STORAGE_PUBLIC_BASE_URL": "https://cdn.example.org/assets",
        }
    )
    file = FileStorage(stream=BytesIO(b"\xff\xd8\xfftest"), filename="photo.jpg")

    with app.app_context():
        stored = upload_to_storage(file)
        delete_from_storage(stored["storage_key"])

    put = calls[0][1]
    assert calls[0][0] == "put"
    assert put["Bucket"] == "test-bucket"
    assert put["Key"] == stored["storage_key"]
    assert put["Body"] == b"\xff\xd8\xfftest"
    assert put["ContentType"] == "image/jpeg"
    if endpoint is None:
        assert put["ServerSideEncryption"] == "AES256"
    else:
        assert "ServerSideEncryption" not in put
    assert stored["secure_url"] == f"https://cdn.example.org/assets/{stored['storage_key']}"
    assert calls[1] == ("delete", {"Bucket": "test-bucket", "Key": stored["storage_key"]})


@pytest.mark.parametrize(
    "base_url",
    [
        "http://cdn.example.org",
        "https://cdn.example.org;img-src *",
        "https://user:password@cdn.example.org",
        "https://*.example.org",
        "https://cdn.example.org/path?query=value",
    ],
)
def test_invalid_public_storage_url_is_rejected(base_url):
    with pytest.raises(ValueError, match="STORAGE_PUBLIC_BASE_URL"):
        create_app(
            {
                "TESTING": True,
                "AUTO_INIT_DB": False,
                "SECRET_KEY": "test-key",
                "STORAGE_PUBLIC_BASE_URL": base_url,
            }
        )


@pytest.mark.parametrize(
    ("base_url", "expected_img_src"),
    [
        ("", "img-src 'self'"),
        ("https://cdn.example.org:8443/path", "img-src 'self' https://cdn.example.org:8443"),
    ],
)
def test_csp_restricts_images_to_storage_origin(base_url, expected_img_src):
    app = create_app(
        {
            "TESTING": True,
            "AUTO_INIT_DB": False,
            "SECRET_KEY": "test-key",
            "STORAGE_PUBLIC_BASE_URL": base_url,
        }
    )

    response = app.test_client().get("/does-not-exist")
    directives = response.headers["Content-Security-Policy"].split("; ")

    assert expected_img_src in directives
