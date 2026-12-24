from datetime import datetime, timezone

from bson import ObjectId
from bson.errors import InvalidId
from flask import abort, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from pymongo import DESCENDING
from pymongo.errors import DuplicateKeyError, PyMongoError
from werkzeug.security import check_password_hash, generate_password_hash

from app.admin import bp
from app.admin.forms import (
    AboutImageForm,
    AboutTextForm,
    ChangePasswordForm,
    ContentForm,
    SettingsForm,
    UploadForm,
)
from app.extensions import limiter
from app.media.storage import (
    MAX_HERO_IMAGE_BYTES,
    StorageError,
    delete_from_storage,
    upload_to_storage,
)
from app.models import (
    ABOUT_TEXT_DEFAULTS,
    CONTENT_MODELS,
    Donation,
    Inquiry,
    Media,
    Program,
    Resource,
    SiteSettings,
    StaffAccount,
    Story,
)
from app.services.donations import send_donation_acknowledgement


def _require_roles(*roles):
    if current_user.role not in roles:
        abort(403)


def _object_id(value):
    try:
        return ObjectId(value)
    except (InvalidId, TypeError):
        abort(404)


def _uploaded_content_image(form, kind):
    if kind not in {"programs", "stories", "resources"}:
        return None
    image = form.image_file.data
    if image is None or not image.filename:
        return None
    try:
        return upload_to_storage(image, allowed_kinds={"image"})
    except StorageError as error:
        current_app.logger.exception("Content image upload failed.")
        flash(str(error), "error")
        return False


def _hero_collection():
    return Media.collection()


def _hero_photos(exclude_id=None):
    photos = []
    for item in _hero_collection().find({"hero_enabled": True, "kind": "image"}):
        if exclude_id is not None and item["_id"] == exclude_id:
            continue
        photos.append(item)
    return sorted(
        photos,
        key=lambda item: (int(item.get("hero_order", 0)), str(item["_id"])),
    )


def _normalize_hero_order(exclude_id=None):
    for index, item in enumerate(
        _hero_photos(exclude_id=exclude_id),
        start=1,
    ):
        _hero_collection().update_one(
            {"_id": item["_id"]},
            {"$set": {"hero_order": index}},
        )


def _contains_asset(document, url, storage_key):
    if isinstance(document, dict):
        for key, value in document.items():
            if key in {"secure_url", "image_url", "storage_key", "image_storage_key"}:
                if value == url or (storage_key and value == storage_key):
                    return True
            if _contains_asset(value, url, storage_key):
                return True
    elif isinstance(document, list):
        return any(_contains_asset(value, url, storage_key) for value in document)
    else:
        return bool(url and document == url) or bool(storage_key and document == storage_key)
    return False


def _media_is_used_elsewhere(item):
    url = item.get("secure_url")
    storage_key = item.get("storage_key")
    for model in (Program, Story):
        queries = [
            {"image_url": url},
            {"image_storage_key": storage_key},
        ] if url or storage_key else []
        for query in queries:
            if any(value is not None for value in query.values()) and model.collection().find_one(query):
                return True

    for query in (
        {"secure_url": url},
        {"storage_key": storage_key},
        {"image_url": url},
        {"image_storage_key": storage_key},
    ):
        if any(value is not None for value in query.values()) and Resource.collection().find_one(query):
            return True

    media_query = {"$or": []}
    if url:
        media_query["$or"].append({"secure_url": url})
    if storage_key:
        media_query["$or"].append({"storage_key": storage_key})
    if media_query["$or"]:
        media_query["_id"] = {"$ne": item["_id"]}
        if Media.collection().find_one(media_query):
            return True

    settings = SiteSettings.collection().find_one({"_id": "global"})
    if settings and _contains_asset(settings, url, storage_key):
        return True
    return False


def _existing_image_can_be_hero(item):
    if item.get("kind") != "image":
        return False, "Only uploaded image media can be added to the home hero."
    size = item.get("file_size_bytes")
    if not isinstance(size, int) or size <= 0:
        return False, "Only uploaded image files with known size can be added to the home hero."
    if size > MAX_HERO_IMAGE_BYTES:
        return False, "Hero photos must be 3 MB or smaller."
    if not item.get("storage_key"):
        return False, "Only uploaded image files can be added to the home hero."
    return True, None


@bp.get("/")
@login_required
def dashboard():
    can_view_donations = current_user.role in {"admin", "finance"}
    return render_template(
        "admin/dashboard.html",
        inquiries=Inquiry.collection().count_documents({"status": "new"}),
        overdue=Inquiry.collection().count_documents(
            {"status": {"$nin": ["resolved", "closed"]},
             "response_due_at": {"$lt": datetime.now(timezone.utc)}}
        ),
        donations=(
            list(Donation.collection().find().sort("created_at", DESCENDING).limit(8))
            if can_view_donations
            else []
        ),
    )


@bp.get("/content/<kind>")
@login_required
def content_list(kind):
    _require_roles("admin", "editor")
    model = CONTENT_MODELS.get(kind)
    if model is None:
        abort(404)
    items = model.list_admin()
    return render_template(
        "admin/content_list.html",
        kind=kind,
        items=items,
        upload_form=UploadForm(),
        about_image_form=AboutImageForm() if kind == "media" else None,
    )


@bp.route("/content/<kind>/new", methods=["GET", "POST"])
@login_required
def content_new(kind):
    _require_roles("admin", "editor")
    model = CONTENT_MODELS.get(kind)
    if model is None:
        abort(404)
    form = ContentForm()
    if form.validate_on_submit():
        if kind == "media" and (
            form.type.data not in {"image", "video", "social", "resource"}
            or not form.secure_url.data
        ):
            form.type.errors.append(
                "Choose a supported media type and provide an HTTPS URL."
            )
            return render_template(
                "admin/content_form.html", form=form, kind=kind, heading="New content"
            )
        try:
            content = model.from_form(form, ObjectId(current_user.id))
        except ValueError as error:
            form.slug.errors.append(str(error))
            return render_template(
                "admin/content_form.html", form=form, kind=kind, heading="New content"
            )
        stored_image = _uploaded_content_image(form, kind)
        if stored_image is False:
            return render_template(
                "admin/content_form.html", form=form, kind=kind, heading="New content"
            ), 400
        try:
            document = content.to_document()
            if stored_image:
                document.update(
                    image_url=stored_image["secure_url"],
                    image_storage_key=stored_image["storage_key"],
                    image_alt_text=(form.image_alt_text.data or "").strip(),
                )
            if kind == "media":
                hero_enabled = bool(form.hero_enabled.data)
                if hero_enabled:
                    if not (form.alt_text.data or "").strip():
                        form.alt_text.errors.append(
                            "Alt text is required for a photo in the home hero."
                        )
                        return render_template(
                            "admin/content_form.html",
                            form=form,
                            kind=kind,
                            heading="New content",
                        ), 400
                    flash(
                        "Hero photos must be uploaded through the media uploader.",
                        "error",
                    )
                    return render_template(
                        "admin/content_form.html",
                        form=form,
                        kind=kind,
                        heading="New content",
                    ), 400
                document["hero_enabled"] = hero_enabled
                document["hero_order"] = (
                    len(_hero_photos()) + 1 if hero_enabled else 0
                )
            model.collection().insert_one(document)
        except DuplicateKeyError:
            form.slug.errors.append("That slug is already in use.")
        else:
            flash("Content saved.", "success")
            return redirect(url_for("admin.content_list", kind=kind))
    return render_template("admin/content_form.html", form=form, kind=kind, heading="New content")


@bp.route("/content/<kind>/<item_id>/edit", methods=["GET", "POST"])
@login_required
def content_edit(kind, item_id):
    _require_roles("admin", "editor")
    model = CONTENT_MODELS.get(kind)
    if model is None:
        abort(404)
    object_id = _object_id(item_id)
    collection = model.collection()
    item = model.find_by_id(object_id)
    if not item:
        abort(404)
    form = ContentForm(data=item)
    if kind == "media":
        form.type.data = item.get("kind", "image")
        form.hero_enabled.data = bool(item.get("hero_enabled", False))
    if form.validate_on_submit():
        if kind == "media" and (
            form.type.data not in {"image", "video", "social", "resource"}
            or not form.secure_url.data
        ):
            form.type.errors.append(
                "Choose a supported media type and provide an HTTPS URL."
            )
            return render_template(
                "admin/content_form.html", form=form, kind=kind, heading="Edit content",
                item=item,
            )
        stored_image = _uploaded_content_image(form, kind)
        if stored_image is False:
            return render_template(
                "admin/content_form.html", form=form, kind=kind, heading="Edit content",
                item=item,
            ), 400
        try:
            update = model.from_form(
                form, ObjectId(current_user.id), existing=item
            ).to_document()
        except ValueError as error:
            form.slug.errors.append(str(error))
            return render_template(
                "admin/content_form.html", form=form, kind=kind, heading="Edit content",
                item=item,
            )
        update["updated_at"] = datetime.now(timezone.utc)
        if kind == "media":
            hero_enabled = bool(form.hero_enabled.data)
            if hero_enabled and not (form.alt_text.data or "").strip():
                form.alt_text.errors.append(
                    "Alt text is required for a photo in the home hero."
                )
                return render_template(
                    "admin/content_form.html",
                    form=form,
                    kind=kind,
                    heading="Edit content",
                    item=item,
                ), 400
            if hero_enabled and not item.get("hero_enabled", False):
                valid, error = _existing_image_can_be_hero(item)
                if not valid:
                    form.hero_enabled.errors.append(error)
                    return render_template(
                        "admin/content_form.html",
                        form=form,
                        kind=kind,
                        heading="Edit content",
                        item=item,
                    ), 400
            hero_enabled_count = len(_hero_photos(exclude_id=object_id))
            if hero_enabled and not item.get("hero_enabled", False):
                if hero_enabled_count >= 12:
                    flash("The home hero can contain at most 12 photos.", "error")
                    return render_template(
                        "admin/content_form.html",
                        form=form,
                        kind=kind,
                        heading="Edit content",
                        item=item,
                    ), 400
            update["hero_enabled"] = hero_enabled
            update["hero_order"] = (
                int(item.get("hero_order", 0))
                if hero_enabled and item.get("hero_enabled", False)
                else (
                    hero_enabled_count + 1
                    if hero_enabled
                    else 0
                )
            )
        if stored_image:
            update.update(
                image_url=stored_image["secure_url"],
                image_storage_key=stored_image["storage_key"],
                image_alt_text=(form.image_alt_text.data or "").strip(),
            )
        try:
            collection.update_one({"_id": object_id}, {"$set": update})
        except DuplicateKeyError:
            form.slug.errors.append("That slug is already in use.")
        else:
            if kind == "media":
                _normalize_hero_order()
            flash("Content updated.", "success")
            return redirect(url_for("admin.content_list", kind=kind))
    return render_template(
        "admin/content_form.html", form=form, kind=kind, heading="Edit content",
        item=item,
    )


@bp.post("/content/<kind>/<item_id>/delete")
@login_required
def content_archive(kind, item_id):
    _require_roles("admin", "editor")
    model = CONTENT_MODELS.get(kind)
    if model is None:
        abort(404)
    result = model.archive(_object_id(item_id))
    if result.matched_count == 0:
        abort(404)
    flash("Content archived.", "success")
    return redirect(url_for("admin.content_list", kind=kind))


@bp.post("/content/media/<item_id>/hero-hide")
@login_required
def media_hide_hero(item_id):
    _require_roles("admin", "editor")
    object_id = _object_id(item_id)
    item = Media.find_by_id(object_id)
    if not item:
        abort(404)
    Media.collection().update_one(
        {"_id": object_id},
        {"$set": {"hero_enabled": False, "hero_order": 0}},
    )
    _normalize_hero_order()
    flash("Photo removed from the home hero.", "success")
    return redirect(url_for("admin.content_list", kind="media"))


@bp.post("/content/media/<item_id>/hero/<direction>")
@login_required
def media_move_hero(item_id, direction):
    _require_roles("admin", "editor")
    if direction not in {"up", "down"}:
        abort(404)
    object_id = _object_id(item_id)
    photos = _hero_photos()
    target_index = next(
        (index for index, item in enumerate(photos) if item["_id"] == object_id),
        None,
    )
    if target_index is None:
        abort(404)
    swap_index = target_index - 1 if direction == "up" else target_index + 1
    if swap_index < 0 or swap_index >= len(photos):
        abort(400)
    photos[target_index], photos[swap_index] = (
        photos[swap_index],
        photos[target_index],
    )
    for index, item in enumerate(photos, start=1):
        Media.collection().update_one(
            {"_id": item["_id"]},
            {"$set": {"hero_order": index}},
        )
    flash("Hero photo order updated.", "success")
    return redirect(url_for("admin.content_list", kind="media"))


@bp.post("/content/media/<item_id>/delete-permanent")
@login_required
def media_delete_permanent(item_id):
    _require_roles("admin")
    object_id = _object_id(item_id)
    item = Media.find_by_id(object_id)
    if not item:
        abort(404)
    if _media_is_used_elsewhere(item):
        flash(
            "This image is used elsewhere and cannot be permanently deleted.",
            "error",
        )
        return redirect(url_for("admin.content_list", kind="media"))
    try:
        delete_from_storage(item.get("storage_key"))
    except StorageError as error:
        current_app.logger.exception("Permanent media deletion failed.")
        flash(str(error), "error")
        return redirect(url_for("admin.content_list", kind="media"))
    result = Media.collection().delete_one({"_id": object_id})
    if result.deleted_count == 0:
        abort(404)
    _normalize_hero_order()
    flash("Media permanently deleted.", "success")
    return redirect(url_for("admin.content_list", kind="media"))


@bp.route("/media/upload", methods=["POST"])
@login_required
def media_upload():
    _require_roles("admin", "editor")
    form = UploadForm()
    if not form.validate_on_submit():
        flash("Choose a file and provide a title.", "error")
        return redirect(url_for("admin.content_list", kind="media"))
    if form.hero_enabled.data and not (form.alt_text.data or "").strip():
        flash("Alt text is required for a photo in the home hero.", "error")
        return redirect(url_for("admin.content_list", kind="media"))
    if form.hero_enabled.data and len(_hero_photos()) >= 12:
        flash("The home hero can contain at most 12 photos.", "error")
        return redirect(url_for("admin.content_list", kind="media"))
    try:
        stored = upload_to_storage(
            form.file.data,
            allowed_kinds={"image"} if form.hero_enabled.data else None,
            max_bytes=MAX_HERO_IMAGE_BYTES if form.hero_enabled.data else None,
        )
    except StorageError as error:
        current_app.logger.exception("Media upload failed.")
        flash(str(error), "error")
        return redirect(url_for("admin.content_list", kind="media"))
    document = Media.from_upload(
        form.title.data,
        form.alt_text.data,
        stored,
        ObjectId(current_user.id),
    )
    document.hero_enabled = bool(form.hero_enabled.data)
    document.hero_order = len(_hero_photos()) + 1 if document.hero_enabled else 0
    try:
        document.insert()
    except DuplicateKeyError:
        try:
            delete_from_storage(stored["storage_key"])
        except StorageError as cleanup_error:
            current_app.logger.exception(
                "Uploaded file cleanup failed after duplicate media record."
            )
            flash(
                f"The media record was rejected and storage cleanup failed: {cleanup_error}",
                "error",
            )
        else:
            flash("That media title is already in use; the uploaded file was removed.", "error")
        return redirect(url_for("admin.content_list", kind="media"))
    flash("Media uploaded.", "success")
    return redirect(url_for("admin.content_list", kind="media"))


@bp.post("/media/about-image")
@login_required
def upload_about_image():
    _require_roles("admin", "editor")
    form = AboutImageForm()
    if not form.validate_on_submit() or not (form.alt_text.data or "").strip():
        flash("Choose an image and provide alt text.", "error")
        return redirect(url_for("admin.content_list", kind="media"))
    try:
        stored = upload_to_storage(
            form.file.data,
            allowed_kinds={"image"},
            max_bytes=MAX_HERO_IMAGE_BYTES,
        )
    except StorageError as error:
        current_app.logger.exception("About Us image upload failed.")
        flash(str(error), "error")
        return redirect(url_for("admin.content_list", kind="media"))

    alt_text = form.alt_text.data.strip()
    media = Media.from_upload(
        "About Us image", alt_text, stored, ObjectId(current_user.id)
    )
    media.status = "draft"
    media.published_at = None
    try:
        media.insert()
    except PyMongoError:
        current_app.logger.exception("Could not save About Us image media record.")
        flash("The image could not be saved; the uploaded file may remain in storage.", "error")
        return redirect(url_for("admin.content_list", kind="media"))
    try:
        SiteSettings.collection().update_one(
            {"_id": "global"},
            {"$set": {
                "about_image": {
                    "secure_url": stored["secure_url"],
                    "storage_key": stored["storage_key"],
                    "alt_text": alt_text,
                },
                "updated_at": datetime.now(timezone.utc),
                "updated_by": ObjectId(current_user.id),
            }},
            upsert=True,
        )
    except PyMongoError:
        current_app.logger.exception("Could not update About Us image setting.")
        flash("The image was saved to media, but its display setting could not be confirmed.", "error")
        return redirect(url_for("admin.content_list", kind="media"))
    flash("About Us image updated.", "success")
    return redirect(url_for("admin.content_list", kind="media"))


@bp.get("/inquiries")
@login_required
def inquiries():
    _require_roles("admin", "editor")
    items = list(
        Inquiry.collection().find().sort("received_at", DESCENDING).limit(300)
    )
    return render_template("admin/inquiries.html", items=items)


@bp.post("/inquiries/<inquiry_id>/status")
@login_required
def inquiry_status(inquiry_id):
    _require_roles("admin", "editor")
    status = request.form.get("status")
    if status not in {"new", "in_progress", "waiting", "resolved", "closed"}:
        abort(400)
    result = Inquiry.collection().update_one(
        {"_id": _object_id(inquiry_id)},
        {
            "$set": {
                "status": status,
                "updated_at": datetime.now(timezone.utc),
                "assigned_to": ObjectId(current_user.id),
            }
        },
    )
    if not result.matched_count:
        abort(404)
    return redirect(url_for("admin.inquiries"))


@bp.post("/inquiries/<inquiry_id>/delete")
@login_required
def inquiry_delete(inquiry_id):
    _require_roles("admin")
    result = Inquiry.collection().delete_one({"_id": _object_id(inquiry_id)})
    if not result.deleted_count:
        abort(404)
    flash("Inquiry deleted.", "success")
    return redirect(url_for("admin.inquiries"))


@bp.post("/inquiries/delete-all")
@login_required
def inquiries_delete_all():
    _require_roles("admin")
    result = Inquiry.collection().delete_many({})
    flash(f"Deleted {result.deleted_count} inquiries.", "success")
    return redirect(url_for("admin.inquiries"))


@bp.get("/donations")
@login_required
def donations():
    _require_roles("admin", "finance")
    items = list(
        Donation.collection().find().sort("created_at", DESCENDING).limit(500)
    )
    return render_template("admin/donations.html", items=items)


def _settings_form():
    data = SiteSettings.collection().find_one({"_id": "global"}) or {}
    form = SettingsForm(formdata=None, data=data.get("donation", {}))
    form.contact_email.data = data.get("contact_email", "")
    form.whatsapp_number.data = data.get("whatsapp_number", "")
    social_links = data.get("social_links", {})
    for platform in ("instagram", "facebook", "tiktok", "youtube"):
        getattr(form, f"{platform}_url").data = social_links.get(platform, "")
    return data, form


def _about_text_form(data):
    return AboutTextForm(
        formdata=None, data={**ABOUT_TEXT_DEFAULTS, **data.get("about_text", {})}
    )


@bp.get("/settings")
@login_required
def settings():
    _require_roles("admin")
    data, form = _settings_form()
    return render_template(
        "admin/settings.html", settings=data, form=form, password_form=ChangePasswordForm(),
        about_text_form=_about_text_form(data),
    )


@bp.post("/settings")
@login_required
def update_settings():
    _require_roles("admin")
    form = SettingsForm()
    if not form.validate_on_submit():
        data = SiteSettings.collection().find_one({"_id": "global"}) or {}
        return render_template(
            "admin/settings.html", settings=data, form=form,
            password_form=ChangePasswordForm(formdata=None),
            about_text_form=_about_text_form(data),
        ), 400
    social_links = {
        platform: getattr(form, f"{platform}_url").data.strip()
        for platform in ("instagram", "facebook", "tiktok", "youtube")
        if getattr(form, f"{platform}_url").data
    }
    SiteSettings.collection().update_one(
        {"_id": "global"},
        {
            "$set": {
                "donation.currency": form.currency.data,
                "donation.minimum_minor": form.minimum_minor.data,
                "contact_email": (form.contact_email.data or "").strip().lower(),
                "whatsapp_number": (form.whatsapp_number.data or "").strip(),
                "social_links": social_links,
                "updated_at": datetime.now(timezone.utc),
                "updated_by": ObjectId(current_user.id),
            }
        },
        upsert=True,
    )
    flash("Site settings updated.", "success")
    return redirect(url_for("admin.settings"))


@bp.post("/settings/about-text")
@login_required
def update_about_text():
    _require_roles("admin")
    about_text_form = AboutTextForm()
    if not about_text_form.validate_on_submit():
        data, form = _settings_form()
        return render_template(
            "admin/settings.html", settings=data, form=form,
            password_form=ChangePasswordForm(formdata=None), about_text_form=about_text_form,
        ), 400
    SiteSettings.collection().update_one(
        {"_id": "global"},
        {"$set": {
            "about_text": {
                name: getattr(about_text_form, name).data.strip()
                for name in ABOUT_TEXT_DEFAULTS
            },
            "updated_at": datetime.now(timezone.utc),
            "updated_by": ObjectId(current_user.id),
        }},
        upsert=True,
    )
    flash("Section text updated.", "success")
    return redirect(url_for("admin.settings"))


@bp.post("/settings/password")
@login_required
@limiter.limit("10 per minute")
def change_password():
    _require_roles("admin")
    password_form = ChangePasswordForm()
    if password_form.validate_on_submit():
        account_id = ObjectId(current_user.id)
        account = StaffAccount.collection().find_one({"_id": account_id, "active": True})
        if not account:
            abort(404)
        if not check_password_hash(account["password_hash"], password_form.current_password.data):
            password_form.current_password.errors.append("Current password is incorrect.")
        else:
            result = StaffAccount.collection().update_one(
                {"_id": account_id, "active": True, "password_hash": account["password_hash"]},
                {"$set": {"password_hash": generate_password_hash(password_form.new_password.data)}},
            )
            if not result.matched_count:
                flash("Password could not be changed. Please try again.", "error")
            else:
                flash("Password changed successfully.", "success")
                return redirect(url_for("admin.settings"))
    data, form = _settings_form()
    return render_template(
        "admin/settings.html", settings=data, form=form, password_form=password_form,
        about_text_form=_about_text_form(data),
    ), 400


@bp.get("/donations/<donation_id>")
@login_required
def donation_detail(donation_id):
    _require_roles("admin", "finance")
    item = Donation.collection().find_one({"_id": _object_id(donation_id)})
    if not item:
        abort(404)
    return render_template("admin/donation_detail.html", item=item)


@bp.post("/donations/<donation_id>/resend-acknowledgement")
@login_required
def resend_acknowledgement(donation_id):
    _require_roles("admin", "finance")
    item = Donation.collection().find_one(
        {"_id": _object_id(donation_id), "status": "paid"}
    )
    if not item:
        abort(404)
    result = send_donation_acknowledgement(item["_id"], retry=True)
    if result == "sent":
        flash("Acknowledgement sent.", "success")
    elif result == "not_configured":
        flash("Email settings are incomplete; acknowledgement was not sent.", "error")
    elif result == "failed":
        flash("Email delivery failed. Check mail settings and try again.", "error")
    else:
        flash("Acknowledgement is already sent or currently being processed.", "warning")
    return redirect(url_for("admin.donation_detail", donation_id=donation_id))
