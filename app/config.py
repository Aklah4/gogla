import os
import re
from ipaddress import IPv6Address
from urllib.parse import quote, urlsplit, urlunsplit

from dotenv import load_dotenv

load_dotenv()


def storage_public_origin(base_url):
    if not base_url:
        return None
    try:
        parts = urlsplit(base_url)
        hostname = parts.hostname
        port = parts.port
        if (
            parts.scheme != "https"
            or not hostname
            or parts.username is not None
            or parts.password is not None
            or parts.query
            or parts.fragment
            or any(char.isspace() for char in base_url)
        ):
            raise ValueError
        if ":" in hostname:
            host = f"[{IPv6Address(hostname)}]"
        else:
            labels = hostname.split(".")
            if not all(
                re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
                for label in labels
            ):
                raise ValueError
            host = hostname
        return f"https://{host}{f':{port}' if port is not None else ''}"
    except ValueError:
        raise ValueError("STORAGE_PUBLIC_BASE_URL must be a valid HTTPS URL.") from None


def _mongo_uri():
    uri = os.getenv("MONGODB_URI", "")
    database = os.getenv("MONGODB_DATABASE", "gogla")
    if not uri:
        return f"mongodb://localhost:27017/{quote(database)}"
    parts = urlsplit(uri)
    if parts.scheme.startswith("mongodb") and parts.path in ("", "/"):
        return urlunsplit(parts._replace(path=f"/{quote(database)}"))
    return uri


class BaseConfig:
    SECRET_KEY = os.getenv("SECRET_KEY")
    MONGO_URI = _mongo_uri()
    MONGO_DATABASE = os.getenv("MONGODB_DATABASE", "gogla")
    MAX_CONTENT_LENGTH = int(os.getenv("MAX_CONTENT_LENGTH", str(16 * 1024 * 1024)))
    WTF_CSRF_TIME_LIMIT = 3600
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    REMEMBER_COOKIE_HTTPONLY = True
    LOGIN_VIEW = "auth.login"
    DONATION_CURRENCY = os.getenv("DONATION_CURRENCY", "NGN").upper()
    DONATION_MINIMUM_MINOR = int(os.getenv("DONATION_MINIMUM_MINOR", "100000"))
    PAYMENT_PROVIDER = os.getenv("PAYMENT_PROVIDER", "paystack").lower()
    PAYSTACK_SECRET_KEY = os.getenv("PAYSTACK_SECRET_KEY", "")
    PAYSTACK_WEBHOOK_SECRET = os.getenv("PAYSTACK_WEBHOOK_SECRET", "")
    STORAGE_BUCKET = os.getenv("STORAGE_BUCKET", "")
    STORAGE_REGION = os.getenv("STORAGE_REGION", "")
    STORAGE_ACCESS_KEY_ID = os.getenv("STORAGE_ACCESS_KEY_ID", "")
    STORAGE_SECRET_ACCESS_KEY = os.getenv("STORAGE_SECRET_ACCESS_KEY", "")
    STORAGE_PUBLIC_BASE_URL = os.getenv("STORAGE_PUBLIC_BASE_URL", "")
    STORAGE_ENDPOINT_URL = os.getenv("STORAGE_ENDPOINT_URL", "")
    MAIL_SERVER = os.getenv("MAIL_SERVER", "")
    MAIL_PORT = int(os.getenv("MAIL_PORT", "587"))
    MAIL_USE_TLS = os.getenv("MAIL_USE_TLS", "true").lower() == "true"
    MAIL_USERNAME = os.getenv("MAIL_USERNAME", "")
    MAIL_PASSWORD = os.getenv("MAIL_PASSWORD", "")
    MAIL_DEFAULT_SENDER = os.getenv("MAIL_DEFAULT_SENDER", "")
    STAFF_NOTIFICATION_EMAIL = os.getenv("STAFF_NOTIFICATION_EMAIL", "")
    RATELIMIT_STORAGE_URI = os.getenv("RATELIMIT_STORAGE_URI", "memory://")
    RATELIMIT_HEADERS_ENABLED = True
    AUTO_INIT_DB = True
    TRUSTED_HOSTS = None


class DevelopmentConfig(BaseConfig):
    DEBUG = True
    SESSION_COOKIE_SECURE = False


class ProductionConfig(BaseConfig):
    DEBUG = False
    SESSION_COOKIE_SECURE = True
    PREFERRED_URL_SCHEME = "https"

    @classmethod
    def validate(cls):
        if not cls.SECRET_KEY:
            raise RuntimeError("SECRET_KEY must be configured in production.")
        if not os.getenv("MONGODB_URI"):
            raise RuntimeError("MONGODB_URI must be configured in production.")
        if cls.PAYMENT_PROVIDER != "paystack":
            raise RuntimeError("This application currently supports Paystack only.")
        if not cls.PAYSTACK_SECRET_KEY:
            raise RuntimeError("PAYSTACK_SECRET_KEY must be configured in production.")
