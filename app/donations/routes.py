from datetime import datetime, timezone

from flask import abort, current_app, redirect, render_template, request, url_for
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from app.donations import bp
from app.donations.forms import DonationForm
from app.donations.providers import PaystackProvider, PaymentProviderError
from app.donations.service import DonationValidationError, amount_to_minor_units
from app.extensions import limiter
from app.models import Donation, SiteSettings, WebhookEvent


@bp.route("/donate", methods=["GET", "POST"])
@limiter.limit("5 per hour", methods=["POST"])
def donate():
    if current_app.config["PAYMENT_PROVIDER"] != "paystack":
        abort(503)
    settings = SiteSettings.collection().find_one({"_id": "global"}) or {}
    donation_settings = settings.get("donation", {})
    currency = donation_settings.get(
        "currency", current_app.config["DONATION_CURRENCY"]
    ).upper()
    minimum_minor = int(
        donation_settings.get(
            "minimum_minor", current_app.config["DONATION_MINIMUM_MINOR"]
        )
    )
    form = DonationForm()
    if form.validate_on_submit():
        try:
            amount_minor = amount_to_minor_units(form.amount.data, currency)
            if amount_minor < minimum_minor:
                form.amount.errors.append("Amount is below the current minimum.")
            else:
                donation_model = Donation.for_checkout(
                    form.name.data,
                    form.email.data,
                    form.phone.data,
                    amount_minor,
                    currency,
                    current_app.config["PAYMENT_PROVIDER"],
                )
                donation_id = donation_model.insert()
                donation = donation_model.to_document()
                donation["_id"] = donation_id
                provider = PaystackProvider()
                try:
                    checkout = provider.initialize(
                        donation, url_for("donations.return_page", _external=True)
                    )
                except PaymentProviderError:
                    Donation.collection().update_one(
                        {"_id": donation_id},
                        {"$set": {"status": "checkout_failed"}},
                    )
                    current_app.logger.exception(
                        "Checkout initialization failed for donation %s", donation_id
                    )
                    abort(502)
                Donation.collection().update_one(
                    {"_id": donation_id},
                    {
                        "$set": {
                            "provider_checkout_id": checkout.get("reference"),
                            "checkout_url": checkout["authorization_url"],
                        }
                    },
                )
                return redirect(checkout["authorization_url"], code=303)
        except DonationValidationError as error:
            form.amount.errors.append(str(error))
    return render_template(
        "donations/donate.html",
        form=form,
        currency=currency,
        minimum_minor=minimum_minor,
        minimum_display=minimum_minor / (100 if currency not in {"JPY", "KRW"} else 1),
    )


@bp.get("/donate/return")
def return_page():
    reference = request.args.get("reference", "")
    donation = (
        Donation.collection().find_one({"reference": reference}) if reference else None
    )
    return render_template("donations/return.html", donation=donation)


def apply_verified_success(event_id, provider_data):
    metadata = provider_data.get("metadata") or {}
    if not isinstance(metadata, dict):
        return False
    donation_id = metadata.get("gogla_donation_id")
    reference = provider_data.get("reference")
    if not donation_id or not reference:
        return False

    from bson import ObjectId
    from bson.errors import InvalidId

    try:
        object_id = ObjectId(donation_id)
    except (InvalidId, TypeError):
        return False

    donation = Donation.collection().find_one(
        {"_id": object_id, "reference": reference, "provider": "paystack"}
    )
    if not donation:
        return False
    try:
        verified_amount = int(provider_data.get("amount", -1))
    except (TypeError, ValueError):
        return False
    if (
        provider_data.get("status") != "success"
        or verified_amount != donation["amount_minor"]
        or str(provider_data.get("currency", "")).upper() != donation["currency"]
    ):
        return False

    if not provider_data.get("id"):
        return False
    transaction_id = str(provider_data["id"])
    try:
        updated = Donation.collection().find_one_and_update(
            {
                "_id": object_id,
                "status": {"$in": ["pending", "checkout_failed"]},
                "amount_minor": donation["amount_minor"],
                "currency": donation["currency"],
                "processed_event_ids": {"$ne": event_id},
            },
            {
                "$set": {
                    "status": "paid",
                    "paid_at": datetime.now(timezone.utc),
                    "provider_transaction_id": transaction_id,
                },
                "$addToSet": {"processed_event_ids": event_id},
            },
            return_document=ReturnDocument.AFTER,
        )
    except DuplicateKeyError:
        return False
    if updated is None:
        existing = Donation.collection().find_one({"_id": object_id})
        if not existing or existing.get("status") != "paid":
            return False
        if existing.get("provider_transaction_id") != transaction_id:
            return False

    try:
        WebhookEvent.collection().update_one(
            {"provider": "paystack", "event_id": event_id},
            {
                "$setOnInsert": {
                    "provider": "paystack",
                    "event_id": event_id,
                    "received_at": datetime.now(timezone.utc),
                },
                "$set": {"processed_at": datetime.now(timezone.utc), "outcome": "paid"},
            },
            upsert=True,
        )
    except DuplicateKeyError:
        pass
    return True
