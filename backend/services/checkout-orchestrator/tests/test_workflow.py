from dataclasses import replace
import unittest
from unittest.mock import Mock
from uuid import uuid4

from checkout_orchestrator.domain import Checkout, OrderRejected, Stage
from checkout_orchestrator.services.checkout import CheckoutService


class CheckoutWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.key = uuid4()
        self.checkout = Checkout(self.key, "customer", {"cart_id": str(uuid4())}, Stage.STARTED, {})
        self.store = Mock()
        self.store.begin.side_effect = lambda *_: self.checkout
        self.store.advance.side_effect = self.advance
        self.store.get.side_effect = lambda *_: self.checkout
        self.commerce = Mock()
        self.commerce.quote.return_value = {"id": str(uuid4())}
        self.commerce.reserve.return_value = {"reservation_id": "reservation"}
        self.commerce.create_order.return_value = "order"
        self.service = CheckoutService(self.store, self.commerce)

    def advance(self, checkout, stage, state):
        self.checkout = replace(checkout, stage=stage, state=state)
        return self.checkout

    def submit(self):
        return self.service.submit(self.key, "customer", self.checkout.request)

    def test_checkout_persists_free_delivery_for_order_creation(self):
        self.checkout = replace(self.checkout, request={**self.checkout.request, "delivery_minor": 4900})
        self.assertEqual(self.submit().state["delivery_minor"], 0)
        order_checkout = self.commerce.create_order.call_args.args[0]
        self.assertEqual(order_checkout.state["delivery_minor"], 0)

    def test_retry_returns_saved_order(self):
        self.assertEqual(self.submit().stage, Stage.ORDER_CREATED)
        self.assertEqual(self.submit().state["order_id"], "order")
        self.commerce.create_order.assert_called_once()
        self.commerce.complete_cart.assert_called_once()

    def test_cart_timeout_retries_against_the_existing_order(self):
        self.commerce.complete_cart.side_effect = [TimeoutError(), None]
        with self.assertRaises(TimeoutError):
            self.submit()
        self.assertEqual(self.checkout.stage, Stage.ORDER_CREATED)
        self.assertEqual(self.submit().state["order_id"], "order")
        self.commerce.create_order.assert_called_once()
        self.assertEqual(self.commerce.complete_cart.call_count, 2)

    def test_cod_retry_confirms_stock_before_cart_cleanup(self):
        self.checkout = replace(self.checkout, request={**self.checkout.request, "payment_method": "COD"})
        self.commerce.confirm_cod.side_effect = [TimeoutError(), None]
        with self.assertRaises(TimeoutError):
            self.submit()
        self.commerce.complete_cart.assert_not_called()
        self.assertEqual(self.checkout.state["order_id"], "order")
        self.assertTrue(self.submit().state["cod_confirmed"])
        self.assertTrue(self.submit().state["cart_completed"])
        self.commerce.create_order.assert_called_once()
        self.commerce.complete_cart.assert_called_once()
        self.assertEqual(self.commerce.confirm_cod.call_count, 2)

    def test_uncertain_order_outcome_preserves_reservation_for_retry(self):
        self.commerce.create_order.side_effect = [TimeoutError(), "order"]
        with self.assertRaises(TimeoutError):
            self.submit()
        self.assertEqual(self.checkout.stage, Stage.RESERVED)
        self.commerce.release.assert_not_called()
        self.assertEqual(self.submit().stage, Stage.ORDER_CREATED)
        self.commerce.reserve.assert_called_once()
        first, second = self.commerce.create_order.call_args_list
        self.assertEqual(first, second)

    def test_definitive_rejection_retries_release_after_timeout(self):
        self.commerce.create_order.side_effect = OrderRejected()
        self.commerce.release.side_effect = [TimeoutError(), None]
        with self.assertRaises(TimeoutError):
            self.submit()
        self.assertEqual(self.checkout.stage, Stage.RELEASING)
        self.assertEqual(self.submit().stage, Stage.FAILED)
        self.commerce.create_order.assert_called_once()
