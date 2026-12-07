import unittest
from unittest.mock import patch
from datetime import datetime, timezone
from uuid import uuid4

import jwt
from fastapi.testclient import TestClient
from pydantic import ValidationError

from checkout_orchestrator.api.routes import view
from checkout_orchestrator.api.schemas import DeliveryAddress
from checkout_orchestrator.config.settings import Settings, settings
from checkout_orchestrator.domain import Checkout, Stage
from checkout_orchestrator.main import app


class CheckoutApiTests(unittest.TestCase):
    def setUp(self):
        self.key = "test-signing-key-" * 3
        self.config = Settings(
            tenant_context_signing_secret=self.key, tenant_context_broker_token=self.key,
            checkout_oidc_issuer="https://example.test/realms/local",
            checkout_oidc_jwks_url="https://example.test/certs",
            control_plane_internal_url="http://platform-control",
            cart_api_internal_url="http://cart", pricing_api_internal_url="http://pricing",
        )
        app.dependency_overrides[settings] = lambda: self.config
        self.addCleanup(app.dependency_overrides.clear)
        self.client = TestClient(app)
        self.path = f"/api/v1/checkouts/{uuid4()}"

    def test_requires_customer(self):
        self.assertEqual(self.client.get(self.path).status_code, 401)

    def test_delivery_phone_is_optional_and_validated(self):
        address = dict(recipient="Customer", address_line="Street", city="City", region="Region",
                       postal_code="10000", country_code="IN")
        self.assertEqual(DeliveryAddress(**address).model_dump(exclude_none=True), address)
        self.assertEqual(DeliveryAddress(**address, phone="+911234567890").phone, "+911234567890")
        with self.assertRaises(ValidationError):
            DeliveryAddress(**address, phone="invalid")

    def test_review_uses_frozen_price_lines_and_matches_names_by_variant(self):
        product, variant = str(uuid4()), str(uuid4())
        state = {"delivery_minor": 0, "quote": {"currency": "INR", "total_minor": 4500,
                 "cart_lines": [{"product_id": product, "variant_id": None, "name": "Single"},
                                {"product_id": product, "variant_id": variant, "name": "Pack"}],
                 "lines": [{"product_id": product, "variant_id": variant,
                            "quantity": 2, "line_total_minor": 4500}]}}
        result = view(Checkout(uuid4(), "customer", {}, Stage.QUOTED, state))
        self.assertEqual([line.model_dump() for line in result.lines],
                         [{"name": "Pack", "quantity": 2, "line_total_minor": 4500}])

    def test_rejects_wrong_channel_before_customer_lookup(self):
        now = int(datetime.now(timezone.utc).timestamp())
        token = jwt.encode({
            "iss": "platform-control-plane", "aud": "checkout-api", "channel": "tenant_admin",
            "iat": now, "exp": now + 60, "tenant_id": str(uuid4()), "hostname": "shop.test",
            "database_name": "tenant", "schema_name": "checkout", "runtime_role": "runtime",
            "secret_reference": "local-volume://test.json",
        }, self.key, algorithm="HS256")
        with patch("checkout_orchestrator.api.dependencies.customer_subject") as customer:
            response = self.client.get(self.path, headers={
                "Authorization": "Bearer test", "X-Tenant-Context": token,
            })
            self.assertEqual(response.status_code, 401)
            customer.assert_not_called()


if __name__ == "__main__":
    unittest.main()
