# ruff: noqa: E402 — sys.path must include repo root before importing project modules
"""Unit tests for the E-Commerce Shopping Co-Pilot (safety, tools, DB, bridge, prompts)."""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import prompts
import safety_gate
from Tools import ecommerce_tool as ec


class TestCheckoutSafetyGuardrails(unittest.TestCase):
    def test_blocks_buy_now_and_checkout_buttons(self) -> None:
        for label in (
            "Buy Now",
            "Proceed to Buy",
            "Proceed to Checkout",
            "Place Order",
            "Place Your Order",
            "Pay Now",
            "Complete Payment",
            "Confirm Order",
            "Submit Order",
            "1-Click Buy",
        ):
            blocked, reason = safety_gate.is_checkout_blocked(label)
            self.assertTrue(blocked, f"Expected block for: {label}")
            self.assertIn("checkout safety", reason.lower())

    def test_blocks_payment_and_upi_inputs(self) -> None:
        for field in ("UPI ID", "Enter card number", "CVV", "Expiry Date", "Net Banking", "Razorpay", "Enter OTP"):
            blocked, _ = safety_gate.is_checkout_blocked(field, is_input=True)
            self.assertTrue(blocked, f"Expected block for input: {field}")

    def test_allows_add_to_cart_and_bag(self) -> None:
        for label in ("Add to Cart", "ADD TO BAG", "Move to Cart", "Go to Bag"):
            blocked, _ = safety_gate.is_checkout_blocked(label)
            self.assertFalse(blocked, f"Should allow: {label}")

    def test_guard_action_blocks_even_when_auto_approve_enabled(self) -> None:
        with patch.dict(os.environ, {"NOVA_SAFETY_AUTO_APPROVE": "1"}):
            res = asyncio.run(safety_gate.guard_action("test_click", "Click Buy Now button"))
        self.assertIsNotNone(res)
        self.assertIn("blocked", res.lower())

    def test_assert_checkout_safe_raises_permission_error(self) -> None:
        with self.assertRaises(PermissionError):
            safety_gate.assert_checkout_safe("Place Order")


class TestParsersAndFormatting(unittest.TestCase):
    def test_inr_indian_grouping(self) -> None:
        self.assertEqual(ec._format_inr(999), "₹999")
        self.assertEqual(ec._format_inr(1299), "₹1,299")
        self.assertEqual(ec._format_inr(125999), "₹1,25,999")

    def test_parse_amazon_html(self) -> None:
        html = """
        <div data-component-type="s-search-result" data-asin="B0TEST1234">
          <h2><a href="/dp/B0TEST1234?tag=abc"><span>Noise Buds Wireless Earbuds</span></a></h2>
          <span class="a-price"><span class="a-offscreen">₹1,299</span></span>
          <span class="a-price a-text-price"><span class="a-offscreen">₹2,999</span></span>
          <span class="a-icon-alt">4.3 out of 5 stars</span>
          <img class="s-image" src="https://m.media-amazon.com/images/test.jpg" />
        </div>
        """
        items = ec._parse_amazon_html(html)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["store"], "amazon")
        self.assertEqual(items[0]["price"], 1299)
        self.assertEqual(items[0]["originalPrice"], 2999)
        self.assertEqual(items[0]["rating"], 4.3)
        self.assertEqual(items[0]["discountPct"], 57)
        self.assertNotIn("tag=abc", items[0]["productUrl"])

    def test_parse_flipkart_html(self) -> None:
        html = """
        <div data-id="MOB123">
          <a href="/boAt-airdopes/p/itm123&lid=LST1">
            <img src="https://rukminim2.flixcart.com/test.jpg" />
          </a>
          <div class="KzDlHZ">boAt Airdopes 141 Earbuds</div>
          <div class="Nx9bqj">₹999</div>
          <div class="yRaY8j">₹4,490</div>
          <div class="XQDdHH">4.2</div>
        </div>
        """
        items = ec._parse_flipkart_html(html)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["store"], "flipkart")
        self.assertEqual(items[0]["price"], 999)
        self.assertEqual(items[0]["rating"], 4.2)

    def test_parse_ajio_json(self) -> None:
        payload = {
            "products": [
                {
                    "name": "Running Sneakers",
                    "fnlColorVariantData": {"brandName": "Puma"},
                    "price": {"value": 2499},
                    "wasPriceData": {"value": 4999},
                    "url": "/puma-running-sneakers/p/123456",
                    "averageRating": 4.5,
                    "images": [{"url": "https://assets.ajio.com/shoe.jpg"}],
                    "availableSizes": ["UK 7", "UK 8", "UK 9"],
                }
            ]
        }
        items = ec._parse_ajio_json(payload)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["title"], "Puma Running Sneakers")
        self.assertEqual(items[0]["discountPct"], 50)
        self.assertEqual(items[0]["sizes"], ["UK 7", "UK 8", "UK 9"])

    def test_parse_visual_product_keywords(self) -> None:
        parsed = ec.parse_visual_product_keywords(
            'Sure! {"product_type": "sneakers", "brand": "Nike", "color": "white", "style": "low-top", "search_query": "Nike white low-top sneakers"}'
        )
        self.assertEqual(parsed["search_query"], "Nike white low-top sneakers")
        self.assertEqual(parsed["brand"], "Nike")

        plain = ec.parse_visual_product_keywords("Black leather bomber jacket men")
        self.assertIn("Black", plain["search_query"])


class TestAsyncShoppingWorkflows(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self._db_patch = patch.dict(os.environ, {"NOVA_DB_PATH": str(Path(self._tmp.name) / "nova.db")})
        self._db_patch.start()

    def tearDown(self) -> None:
        self._db_patch.stop()
        self._tmp.cleanup()

    def test_search_products_parallel_sort_and_no_raw_urls(self) -> None:
        sample_amz = [
            {
                "id": "a1",
                "title": "Earbuds Alpha",
                "store": "amazon",
                "storeLabel": "Amazon.in",
                "price": 1599,
                "priceFormatted": "₹1,599",
                "rating": 4.2,
                "productUrl": "https://www.amazon.in/dp/B0ALPHA",
                "fallback": False,
            }
        ]
        sample_fk = [
            {
                "id": "f1",
                "title": "Earbuds Beta",
                "store": "flipkart",
                "storeLabel": "Flipkart",
                "price": 1199,
                "priceFormatted": "₹1,199",
                "rating": 4.4,
                "productUrl": "https://www.flipkart.com/beta/p/123",
                "fallback": False,
            }
        ]
        sample_ajio = [ec._fallback_card("ajio", "earbuds", "Anti-bot check")]

        async def _fake_fetch(store: str, query: str, limit: int = 6):
            return {"amazon": sample_amz, "flipkart": sample_fk, "ajio": sample_ajio}[store]

        with (
            patch.object(ec, "_fetch_store_products", side_effect=_fake_fetch),
            patch.object(ec, "_emit_shopping_event", new_callable=AsyncMock) as mock_emit,
        ):
            res = asyncio.run(ec.search_products_impl("earbuds", max_price=2000, sort_by="price_asc"))

        self.assertTrue(res["ok"])
        real_items = [p for p in res["products"] if not p.get("fallback")]
        self.assertEqual([p["store"] for p in real_items], ["flipkart", "amazon"])
        self.assertNotIn("https://", res["spokenSummary"])
        self.assertIn("₹1,199", res["spokenSummary"])
        mock_emit.assert_awaited_once()

    def test_price_watch_crud_and_drop_alert(self) -> None:
        watch = ec.save_price_watch(
            "https://www.amazon.in/dp/B0WATCH",
            "amazon",
            target_price=1200,
            title="Test Watch Earbuds",
            current_price=1500,
        )
        self.assertEqual(watch["targetPrice"], 1200)
        self.assertEqual(len(ec.list_price_watches()), 1)

        fake_resp = MagicMock()
        fake_resp.status_code = 200
        fake_resp.text = '<html><h1 id="productTitle">Test Watch Earbuds</h1><span class="a-price"><span class="a-offscreen">₹1,099</span></span></html>'

        fake_client = AsyncMock()
        fake_client.get.return_value = fake_resp
        fake_client.__aenter__.return_value = fake_client
        fake_client.__aexit__.return_value = None

        with (
            patch.object(ec.httpx, "AsyncClient", return_value=fake_client),
            patch.object(ec, "_emit_shopping_event", new_callable=AsyncMock) as mock_emit,
        ):
            alerts = asyncio.run(ec.check_price_watches_once())

        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0]["price"], 1099)
        self.assertIn("₹1,099", alerts[0]["reason"])
        mock_emit.assert_awaited_once()

        self.assertTrue(ec.delete_price_watch(watch["id"]))
        self.assertEqual(len(ec.list_price_watches()), 0)

    def test_add_to_cart_requires_size_for_ajio_apparel(self) -> None:
        res = asyncio.run(
            ec.add_to_cart_impl(
                "https://www.ajio.com/nike-running-shoes/p/460123",
                store="ajio",
                size="",
                title="Nike Running Shoes",
            )
        )
        self.assertFalse(res["ok"])
        self.assertTrue(res.get("needsSize"))

    def test_add_to_cart_blocks_checkout_url(self) -> None:
        res = asyncio.run(
            ec.add_to_cart_impl(
                "https://www.amazon.in/checkout/payment/confirm",
                store="amazon",
            )
        )
        self.assertFalse(res["ok"])
        self.assertTrue(res.get("blocked"))

    def test_add_to_cart_saves_item_and_emits_event(self) -> None:
        fake_pw_result = {
            "ok": True,
            "title": "Sony WH-CH520 Headphones",
            "store": "amazon",
            "storeLabel": "Amazon.in",
            "price": 3990,
            "size": "",
            "color": "black",
            "variantNote": "color black",
            "clickedLabel": "Add to Cart",
            "cartCountBefore": 0,
            "cartCountAfter": 1,
            "verifiedIncrement": True,
        }
        with (
            patch.object(ec, "_add_to_cart_playwright_sync", return_value=fake_pw_result),
            patch.object(ec, "_emit_shopping_event", new_callable=AsyncMock) as mock_emit,
        ):
            res = asyncio.run(
                ec.add_to_cart_impl("https://www.amazon.in/dp/B0SONY520", store="amazon", color="black")
            )
        self.assertTrue(res["ok"])
        self.assertTrue(res["verifiedIncrement"])
        self.assertEqual(len(ec.list_cart_items()), 1)
        mock_emit.assert_awaited_once()

    def test_classify_order_status_and_prompt_rules(self) -> None:
        self.assertEqual(ec._classify_order_status("Your Amazon order has shipped"), "Shipped")
        self.assertEqual(ec._classify_order_status("Out for delivery today"), "Out for delivery")
        self.assertEqual(ec._classify_order_status("Refund processed for your return"), "Refund")
        self.assertEqual(ec._classify_order_status("Delivered on 22 Dec"), "Delivered")
        self.assertEqual(ec._match_store_from_email("auto-confirm@amazon.in", "Order"), "amazon")
        self.assertEqual(ec._match_store_from_email("noreply@flipkart.com", "Shipped"), "flipkart")
        self.assertEqual(ec._match_store_from_email("updates@ajio.com", "Bag"), "ajio")

        self.assertIn("SHOPPING_SYSTEM_PROMPT", dir(prompts))
        instr = prompts.build_agent_instruction(window_title="Test")
        self.assertIn("E-Commerce & Shopping Co-Pilot", instr)
        self.assertIn("Never read raw URLs", instr)
        self.assertIn("NEVER place an order", instr)


class TestWiringPresence(unittest.TestCase):
    def test_agent_and_token_server_register_shopping_features(self) -> None:
        agent_src = (ROOT / "agent.py").read_text(encoding="utf-8")
        for tool_name in (
            "search_products",
            "add_to_cart",
            "track_product_price",
            "shop_from_screen",
            "check_order_status",
        ):
            self.assertIn(tool_name, agent_src)

        server_src = (ROOT / "nova_ui" / "token_server.py").read_text(encoding="utf-8")
        self.assertIn("shopping_update", server_src)
        self.assertIn("/shopping/state", server_src)
        self.assertIn("/shopping/cart/add", server_src)
        self.assertIn("/shopping/watches/add", server_src)


if __name__ == "__main__":
    unittest.main()
