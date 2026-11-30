from decimal import Decimal

from django.test import TestCase
from django.contrib.auth.models import User
from django.urls import reverse
from django.db import IntegrityError, transaction

from menu.models import Food
from orders.models import MAX_CART_QUANTITY, CartItem, Order, OrderItem


class CheckoutWorkflowTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="checkout-customer",
            password="test-password",
        )
        self.food = Food.objects.create(
            name="Latte",
            category="Coffee",
            price="120.00",
        )
        CartItem.objects.create(user=self.user, food=self.food, quantity=2)
        self.client.force_login(self.user)

    def test_invalid_delivery_data_does_not_create_order(self):
        response = self.client.post(reverse("orders:place_order"), {
            "name": "Customer",
            "phone": "invalid",
            "address": "1 Main Street",
            "city": "Sandur",
            "pincode": "123",
        })

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["form"].errors.keys(), {"phone", "pincode"})
        self.assertFalse(Order.objects.exists())
        self.assertTrue(CartItem.objects.filter(user=self.user).exists())

    def test_valid_delivery_data_creates_order_and_clears_cart(self):
        response = self.client.post(reverse("orders:place_order"), {
            "name": "Customer",
            "phone": "+91 98765 43210",
            "address": "1 Main Street",
            "city": "Sandur",
            "pincode": "583119",
        })

        order = Order.objects.get(user=self.user)
        self.assertRedirects(
            response,
            reverse("orders:order_success", args=[order.order_number]),
            fetch_redirect_response=False,
        )
        self.assertEqual(order.total, order.subtotal + order.delivery_fee)
        self.assertFalse(CartItem.objects.filter(user=self.user).exists())

    def test_cart_image_uses_media_url(self):
        self.food.image = "foods/latte.jpg"
        self.food.save(update_fields=["image"])

        response = self.client.get(reverse("orders:cart"))

        self.assertContains(response, "/media/foods/latte.jpg")

    def test_ajax_add_to_cart_returns_quantity_without_redirecting(self):
        response = self.client.post(
            reverse("orders:add_to_cart", args=[self.food.pk]),
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
            HTTP_ACCEPT="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {
            "success": True,
            "message": "Added Latte to your cart.",
            "cart_quantity": 3,
        })
        self.assertEqual(CartItem.objects.get(user=self.user, food=self.food).quantity, 3)

    def test_external_referer_is_not_used_for_redirect(self):
        response = self.client.get(
            reverse("orders:add_to_cart", args=[self.food.pk]),
            HTTP_REFERER="https://example.invalid/",
        )

        self.assertRedirects(response, "/", fetch_redirect_response=False)

    def test_cart_increment_cannot_exceed_quantity_limit(self):
        CartItem.objects.filter(user=self.user, food=self.food).update(
            quantity=MAX_CART_QUANTITY,
        )

        response = self.client.post(
            reverse("orders:update_cart_item", args=[CartItem.objects.get(user=self.user).pk]),
            {"action": "increment"},
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(CartItem.objects.get(user=self.user).quantity, MAX_CART_QUANTITY)

    def test_cart_rejects_zero_and_over_limit_quantities_in_database(self):
        cart_item = CartItem.objects.get(user=self.user)
        for quantity in (0, MAX_CART_QUANTITY + 1):
            with self.subTest(quantity=quantity):
                with self.assertRaises(IntegrityError), transaction.atomic():
                    CartItem.objects.filter(pk=cart_item.pk).update(quantity=quantity)

    def test_order_history_includes_items_and_customer_order_status(self):
        order = Order.objects.create(
            user=self.user,
            order_number="CAF-HISTORY-ORDER",
            customer_name="Customer",
            phone="1234567890",
            address="1 Main Street",
            city="Sandur",
            pincode="583119",
            subtotal=Decimal("240.00"),
            delivery_fee=Decimal("40.00"),
            total=Decimal("280.00"),
        )
        OrderItem.objects.create(
            order=order,
            food=self.food,
            quantity=2,
            price=self.food.price,
            subtotal=Decimal("240.00"),
        )

        response = self.client.get(reverse("orders:my_orders"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Latte")
        self.assertContains(response, "Pending")
