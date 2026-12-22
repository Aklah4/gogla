import hashlib
import hmac

from app import create_app
from app.donations.providers import PaystackProvider


def test_paystack_webhook_signature_matches_raw_request_body():
    app = create_app(
        {
            "TESTING": True,
            "AUTO_INIT_DB": False,
            "SECRET_KEY": "test-key",
            "PAYSTACK_WEBHOOK_SECRET": "webhook-secret",
        }
    )
    body = b'{"event":"charge.success"}'
    signature = hmac.new(
        b"webhook-secret", body, hashlib.sha512
    ).hexdigest()

    with app.app_context():
        provider = PaystackProvider()

        assert provider.verify_webhook_signature(body, signature)
        assert not provider.verify_webhook_signature(body, "invalid")
