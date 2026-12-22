from datetime import datetime, timezone
from urllib.parse import urljoin, urlsplit

from flask import flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user
from werkzeug.security import check_password_hash

from app.auth import bp
from app.auth.forms import LoginForm
from app.auth.user import StaffUser
from app.extensions import limiter
from app.models import StaffAccount


def _is_safe_redirect(target):
    if not target:
        return False
    host_url = urlsplit(request.host_url)
    redirect_url = urlsplit(urljoin(request.host_url, target))
    return redirect_url.scheme in ("http", "https") and host_url.netloc == redirect_url.netloc


@bp.route("/admin/login", methods=["GET", "POST"])
@limiter.limit("10 per minute")
def login():
    if current_user.is_authenticated:
        return redirect(url_for("admin.dashboard"))
    form = LoginForm()
    if form.validate_on_submit():
        identifier = form.email.data.strip().lower()
        document = StaffAccount.collection().find_one(
            {"email": identifier, "active": True}
        )
        if document and check_password_hash(document["password_hash"], form.password.data):
            login_user(StaffUser(document), remember=False)
            StaffAccount.collection().update_one(
                {"_id": document["_id"]},
                {"$set": {"last_login_at": datetime.now(timezone.utc)}},
            )
            target = request.args.get("next")
            return redirect(target if _is_safe_redirect(target) else url_for("admin.dashboard"))
        flash("The username, email, or password was not recognized.", "error")
    return render_template("auth/login.html", form=form)


@bp.post("/admin/logout")
@login_required
def logout():
    logout_user()
    flash("You have been signed out.", "success")
    return redirect(url_for("main.home"))
