from smtplib import SMTPException

from flask import abort, current_app, flash, redirect, render_template, url_for
from flask_mail import Message

from app.extensions import limiter, mail
from app.media.embeds import trusted_embed_url
from app.models import Inquiry, Media, Program, Resource, Story
from app.main import bp
from app.main.forms import InquiryForm


@bp.get("/")
def home():
    programs = Program.list_published(sort_by="sort_order", direction=1, limit=6)
    stories = Story.list_published(limit=3)
    images = Media.list_published(filters={"kind": "image"}, limit=6)
    hero_images = Media.list_published(
        filters={"kind": "image", "hero_enabled": True},
        sort_by="hero_order",
        direction=1,
        limit=12,
    )
    return render_template(
        "main/home.html",
        programs=programs,
        stories=stories,
        images=images,
        hero_images=hero_images,
    )


@bp.get("/about")
def about():
    images = Media.list_published(filters={"kind": "image"}, limit=6)
    stories = Story.list_published(limit=4)
    return render_template("main/about.html", images=images, stories=stories)


@bp.get("/programs")
def programs():
    items = Program.list_published(sort_by="sort_order", direction=1)
    return render_template("main/content_list.html", title="Our Programs", items=items)


@bp.get("/programs/<slug>")
def program_detail(slug):
    item = Program.find_published_by_slug(slug)
    if not item:
        abort(404)
    return render_template("main/content_detail.html", item=item, content_type="Program")


@bp.get("/impact")
def impact():
    items = Story.list_published()
    return render_template("main/content_list.html", title="Our Impact", items=items)


@bp.get("/blog")
def blog():
    items = Resource.list_published(filters={"type": "blog"}, limit=100)
    return render_template("main/content_list.html", title="Blog", items=items)


@bp.get("/blog/<slug>")
def blog_detail(slug):
    item = Resource.find_published_by_slug(slug, filters={"type": "blog"})
    if not item:
        abort(404)
    return render_template("main/content_detail.html", item=item, content_type="Blog post")


@bp.get("/stories/<slug>")
def story_detail(slug):
    item = Story.find_published_by_slug(slug)
    if not item:
        abort(404)
    return render_template("main/content_detail.html", item=item, content_type="Impact story")


@bp.get("/library")
def library():
    items = Resource.list_published(filters={"type": {"$ne": "blog"}})
    return render_template("main/content_list.html", title="Digital Library", items=items)


@bp.get("/library/<slug>")
def resource_detail(slug):
    item = Resource.find_published_by_slug(slug)
    if not item:
        abort(404)
    return render_template("main/content_detail.html", item=item, content_type="Resource")


@bp.get("/media")
def media_gallery():
    items = Media.list_published(sort_by="created_at", limit=60)
    for item in items:
        item["embed_url"] = trusted_embed_url(item.get("secure_url", ""))
    return render_template("main/media.html", items=items)


@bp.route("/contact", methods=["GET", "POST"])
@limiter.limit("5 per hour", methods=["POST"])
def contact():
    form = InquiryForm()
    if form.validate_on_submit():
        # Honeypot field is hidden from people; discard bot submissions as a bad request.
        if form.website.data:
            return render_template("main/contact.html", form=form), 400
        inquiry = Inquiry.from_form(form)
        inquiry_id = inquiry.insert()
        notification_failed = False
        recipient = current_app.config.get("STAFF_NOTIFICATION_EMAIL")
        if recipient and current_app.config.get("MAIL_DEFAULT_SENDER"):
            try:
                mail.send(
                    Message(
                        subject=f"GOGLA inquiry: {inquiry.category}",
                        recipients=[recipient],
                        body=(
                            f"From: {inquiry.name} <{inquiry.email}>\n"
                            f"Phone: {inquiry.phone}\n\n{inquiry.message}"
                        ),
                    )
                )
            except (OSError, SMTPException):
                current_app.logger.exception(
                    "Inquiry %s was saved but staff notification failed.",
                    inquiry_id,
                )
                notification_failed = True
        else:
            current_app.logger.warning(
                "Inquiry %s was saved but staff email notifications are not configured.",
                inquiry_id,
            )
            notification_failed = True
        if notification_failed:
            flash("Your inquiry was received, but staff notification is delayed.", "warning")
        else:
            flash("Thank you. Your inquiry has been received.", "success")
        return redirect(url_for("main.contact"))
    return render_template("main/contact.html", form=form)
