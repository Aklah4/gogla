import hashlib
import json

from flask import abort, current_app, request

from app.donations import bp
from app.donations.providers import PaystackProvider, PaymentProviderError
from app.donations.routes import apply_verified_success
from app.extensions import csrf
from app.models import Donation
from app.services.donations import send_donation_acknowledgement


@bp.post("/webhooks/paystack")
@csrf.exempt
def paystack_webhook():
    raw_body = request.get_data(cache=True)
    provider = PaystackProvider()
    if not provider.verify_webhook_signature(
        raw_body, request.headers.get("x-paystack-signature", "")
    ):
        abort(400)
    try:
        event = json.loads(raw_body)
    except (UnicodeDecodeError, json.JSONDecodeError):
        abort(400)
    if not isinstance(event, dict):
        abort(400)
    if event.get("event") != "charge.success":
        return "", 204
    event_data = event.get("data")
    if not isinstance(event_data, dict) or not event_data.get("reference"):
        abort(400)
    try:
        verified = provider.verify_transaction(event_data["reference"])
    except PaymentProviderError:
        current_app.logger.exception("Paystack transaction verification failed.")
        abort(502)
    event_id = "charge.success:" + hashlib.sha256(
        str(verified.get("id", event_data["reference"])).encode("utf-8")
    ).hexdigest()
    if not apply_verified_success(event_id, verified):
        current_app.logger.warning(
            "Paystack success event did not match a pending GOGLA donation."
        )
        abort(400)
    donation = Donation.collection().find_one(
        {"reference": verified.get("reference")}
    )
    if donation:
        send_donation_acknowledgement(donation["_id"])
    return "", 200
