from datetime import datetime, timedelta, timezone
import unittest
from unittest.mock import Mock
from uuid import uuid4

from checkout_orchestrator.domain import Checkout, CheckoutConflict, Stage
from checkout_orchestrator.services.inventory import InventoryGateway


class InventoryGatewayTests(unittest.TestCase):
    def setUp(self):
        self.upstream = Mock()
        self.upstream.config.inventory_api_internal_url = "http://inventory:8040"
        self.upstream.context.return_value = "context"
        self.response = self.upstream.client.post.return_value
        self.response.json.return_value = {"id": str(uuid4()), "status": "ACTIVE", "expires_at": "2030-01-01T00:00:00+00:00"}
        self.checkout = Checkout(uuid4(), "customer", {}, Stage.QUOTED, {"quote": {
            "expires_at": (datetime.now(timezone.utc) + timedelta(minutes=2)).isoformat(),
            "cart_lines": [{"sku": "SKU-1", "quantity": 2}, {"sku": "SKU-1", "quantity": 3}],
        }})

    def test_reservation_reuses_checkout_key_and_aggregates_stock(self):
        gateway = InventoryGateway(self.upstream)
        self.assertEqual(gateway.reserve(self.checkout), gateway.reserve(self.checkout))
        self.upstream.context.assert_called_with("inventory_fixture", "inventory-reservations-api", "checkout")
        first, second = self.upstream.client.post.call_args_list
        self.assertEqual(first, second)
        self.assertEqual(first.kwargs["json"]["idempotency_key"], f"checkout:{self.checkout.id}")
        self.assertEqual(first.kwargs["json"]["lines"], [{"sku": "SKU-1", "quantity": 5}])

    def test_expired_quote_does_not_reserve_stock(self):
        self.checkout.state["quote"]["expires_at"] = "2020-01-01T00:00:00+00:00"
        with self.assertRaises(CheckoutConflict):
            InventoryGateway(self.upstream).reserve(self.checkout)
        self.upstream.client.post.assert_not_called()

    def test_expired_reservation_cannot_be_used_to_create_an_order(self):
        self.response.json.return_value["status"] = "EXPIRED"
        with self.assertRaises(CheckoutConflict):
            InventoryGateway(self.upstream).reserve(self.checkout)
