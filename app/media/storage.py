import uuid

import boto3
from botocore.exceptions import BotoCoreError, ClientError
from flask import current_app
from werkzeug.utils import secure_filename

from app.config import storage_public_origin


class StorageError(RuntimeError):
    pass


_SIGNATURES = {
    ".jpg": (b"\xff\xd8\xff", "image/jpeg", "image"),
    ".jpeg": (b"\xff\xd8\xff", "image/jpeg", "image"),
    ".png": (b"\x89PNG\r\n\x1a\n", "image/png", "image"),
    ".webp": (b"RIFF", "image/webp", "image"),
    ".pdf": (b"%PDF-", "application/pdf", "resource"),
}


MAX_HERO_IMAGE_BYTES = 3 * 1024 * 1024


def _storage_client():
    config = current_app.config
    return boto3.client(
        "s3",
        endpoint_url=config.get("STORAGE_ENDPOINT_URL") or None,
        region_name=config.get("STORAGE_REGION") or None,
        aws_access_key_id=config.get("STORAGE_ACCESS_KEY_ID") or None,
        aws_secret_access_key=config.get("STORAGE_SECRET_ACCESS_KEY") or None,
    )


def upload_to_storage(file_storage, allowed_kinds=None, max_bytes=None):
    config = current_app.config
    if not config.get("STORAGE_BUCKET"):
        raise StorageError("External file storage is not configured.")
    base_url = config.get("STORAGE_PUBLIC_BASE_URL", "").rstrip("/")
    try:
        if not storage_public_origin(base_url):
            raise ValueError
    except ValueError:
        raise StorageError("STORAGE_PUBLIC_BASE_URL must be a valid HTTPS URL.") from None
    safe_name = secure_filename(file_storage.filename or "")
    extension = "." + safe_name.rsplit(".", 1)[-1].lower() if "." in safe_name else ""
    signature = _SIGNATURES.get(extension)
    if not signature:
        raise StorageError("Only JPG, PNG, WebP, and PDF files are allowed.")
    if allowed_kinds is not None and signature[2] not in allowed_kinds:
        raise StorageError("Choose an image file.")

    limit = int(max_bytes or config["MAX_CONTENT_LENGTH"])
    content = file_storage.stream.read(limit + 1)
    if not content or len(content) > limit:
        raise StorageError("File is empty or exceeds the upload size limit.")
    magic, content_type, kind = signature
    if not content.startswith(magic):
        raise StorageError("File content does not match its extension.")
    if extension == ".webp" and content[8:12] != b"WEBP":
        raise StorageError("Invalid WebP file.")

    key = f"gogla/{kind}/{uuid.uuid4().hex}{extension}"
    client = _storage_client()
    options = {
        "Bucket": config["STORAGE_BUCKET"],
        "Key": key,
        "Body": content,
        "ContentType": content_type,
    }
    if not config.get("STORAGE_ENDPOINT_URL"):
        options["ServerSideEncryption"] = "AES256"
    try:
        client.put_object(**options)
    except (BotoCoreError, ClientError) as error:
        raise StorageError("The file could not be uploaded. Try again later.") from error
    return {
        "storage_key": key,
        "secure_url": f"{base_url}/{key}",
        "kind": kind,
        "content_type": content_type,
        "file_size_bytes": len(content),
    }


def delete_from_storage(storage_key):
    if not storage_key:
        raise StorageError("The media record does not have a storage key.")
    config = current_app.config
    if not config.get("STORAGE_BUCKET"):
        raise StorageError("External file storage is not configured.")
    client = _storage_client()
    try:
        client.delete_object(Bucket=config["STORAGE_BUCKET"], Key=storage_key)
    except (BotoCoreError, ClientError) as error:
        raise StorageError("The stored file could not be deleted. Try again later.") from error
