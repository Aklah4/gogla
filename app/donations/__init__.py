from flask import Blueprint

bp = Blueprint("donations", __name__)

from app.donations import routes, webhooks  # noqa: E402,F401
