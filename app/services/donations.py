from smtplib import SMTPException

from flask import current_app
from flask_mail import Message
from pymongo import ReturnDocument

from app.extensions import mail
from app.models import Donation


def send_donation_acknowledgement(donation_id, retry=False):
    allowed_statuses = ["pending"]
    if retry:
        allowed_statuses.extend(["failed", "not_configured"])
    donation = Donation.collection().find_one_and_update(
        {
            "_id": donation_id,
            "status": "paid",
            "acknowledgement_status": {"$in": allowed_statuses},
        },
        {"$set": {"acknowledgement_status": "sending"}},
        return_document=ReturnDocument.AFTER,
    )
    if donation is None:
        return "already_sent_or_in_progress"
    if not current_app.config.get("MAIL_DEFAULT_SENDER"):
        Donation.collection().update_one(
            {"_id": donation_id, "acknowledgement_status": "sending"},
            {"$set": {"acknowledgement_status": "not_configured"}},
        )
        current_app.logger.warning(
            "Donation %s was paid but email acknowledgements are not configured.",
            donation_id,
        )
        return "not_configured"
    try:
        mail.send(
            Message(
                subject="Thank you for supporting GOGLA",
                recipients=[donation["donor"]["email"]],
                body=(
                    f"Thank you, {donation['donor']['name']}, for your donation "
                    "to Girls of Gold Life Academy."
                ),
            )
        )
    except (OSError, SMTPException, ValueError):
        Donation.collection().update_one(
            {"_id": donation_id, "acknowledgement_status": "sending"},
            {"$set": {"acknowledgement_status": "failed"}},
        )
        current_app.logger.exception(
            "Donation acknowledgement failed for donation %s", donation_id
        )
        return "failed"
    Donation.collection().update_one(
        {"_id": donation_id, "acknowledgement_status": "sending"},
        {"$set": {"acknowledgement_status": "sent"}},
    )
    return "sent"
