import hashlib
import hmac

import requests
from flask import current_app


class PaymentProviderError(RuntimeError):
    pass


class PaystackProvider:
    API_BASE = "https://api.paystack.co"

    @property
    def secret_key(self):
        key = current_app.config.get("PAYSTACK_SECRET_KEY")
        if not key:
            raise PaymentProviderError("Paystack is not configured.")
        return key

    def initialize(self, donation, callback_url):
        response = requests.post(
            f"{self.API_BASE}/transaction/initialize",
            headers={"Authorization": f"Bearer {self.secret_key}"},
            json={
                "email": donation["donor"]["email"],
                "amount": donation["amount_minor"],
                "currency": donation["currency"],
                "reference": donation["reference"],
                "callback_url": callback_url,
                "metadata": {"gogla_donation_id": str(donation["_id"])},
            },
            timeout=15,
        )
        try:
            response.raise_for_status()
            payload = response.json()
        except (requests.RequestException, ValueError) as error:
            raise PaymentProviderError("Payment checkout could not be initialized.") from error
        if not isinstance(payload, dict):
            raise PaymentProviderError("Payment provider returned an invalid checkout response.")
        data = payload.get("data")
        if not isinstance(data, dict):
            raise PaymentProviderError("Payment provider returned an invalid checkout response.")
        if not payload.get("status") or not data.get("authorization_url"):
            raise PaymentProviderError("Payment provider returned an invalid checkout response.")
        return data

    def verify_webhook_signature(self, raw_body, signature):
        secret = (
            current_app.config.get("PAYSTACK_WEBHOOK_SECRET")
            or current_app.config.get("PAYSTACK_SECRET_KEY")
        )
        if not secret or not signature:
            return False
        expected = hmac.new(
            secret.encode("utf-8"), raw_body, hashlib.sha512
        ).hexdigest()
        return hmac.compare_digest(expected, signature)

    def verify_transaction(self, reference):
        response = requests.get(
            f"{self.API_BASE}/transaction/verify/{reference}",
            headers={"Authorization": f"Bearer {self.secret_key}"},
            timeout=15,
        )
        try:
            response.raise_for_status()
            payload = response.json()
        except (requests.RequestException, ValueError) as error:
            raise PaymentProviderError("Payment transaction could not be verified.") from error
        if (
            not isinstance(payload, dict)
            or not payload.get("status")
            or not isinstance(payload.get("data"), dict)
        ):
            raise PaymentProviderError("Payment provider returned an invalid verification response.")
        return payload["data"]
