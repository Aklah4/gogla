import os

from flask import Flask

from app.config import DevelopmentConfig, ProductionConfig, storage_public_origin
from app.db import ensure_site_settings, init_indexes
from app.extensions import csrf, limiter, login_manager, mail, mongo
from app.models import ABOUT_TEXT_DEFAULTS, SiteSettings


def create_app(config_object=None):
    app = Flask(__name__, instance_relative_config=True)

    if config_object is None:
        config_object = (
            ProductionConfig if os.getenv("APP_ENV") == "production"
            else DevelopmentConfig
        )
    if isinstance(config_object, dict):
        app.config.from_object(DevelopmentConfig)
        app.config.update(config_object)
    else:
        app.config.from_object(config_object)
    if config_object is ProductionConfig:
        ProductionConfig.validate()
    if not app.config.get("SECRET_KEY"):
        raise RuntimeError("SECRET_KEY must be configured.")
    storage_origin = storage_public_origin(app.config.get("STORAGE_PUBLIC_BASE_URL", ""))
    os.makedirs(app.instance_path, exist_ok=True)

    mongo.init_app(app)
    login_manager.init_app(app)
    csrf.init_app(app)
    limiter.init_app(app)
    mail.init_app(app)

    from app.admin import bp as admin_bp
    from app.auth import bp as auth_bp
    from app.donations import bp as donations_bp
    from app.main import bp as main_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(donations_bp)

    from app.errors import register_error_handlers

    register_error_handlers(app)

    @app.context_processor
    def inject_site_settings():
        if app.config.get("TESTING") or not app.config.get("AUTO_INIT_DB"):
            settings = {}
        else:
            settings = SiteSettings.collection().find_one({"_id": "global"}) or {}
        return {"site_settings": settings, "about_text_defaults": ABOUT_TEXT_DEFAULTS}

    @app.after_request
    def add_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault(
            "Content-Security-Policy",
            f"default-src 'self'; img-src 'self'{f' {storage_origin}' if storage_origin else ''}; "
            "style-src 'self' https://fonts.googleapis.com; "
            "font-src 'self' https://fonts.gstatic.com; script-src 'self'; frame-ancestors 'none'; "
            "frame-src 'self' https://www.youtube-nocookie.com https://www.tiktok.com "
            "https://www.instagram.com https://www.facebook.com; "
            "base-uri 'self'; form-action 'self' https://checkout.paystack.com",
        )
        if app.config.get("SESSION_COOKIE_SECURE"):
            response.headers.setdefault(
                "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
            )
        return response

    if app.config.get("AUTO_INIT_DB") and not app.config.get("TESTING"):
        with app.app_context():
            init_indexes()
            ensure_site_settings()

    return app
