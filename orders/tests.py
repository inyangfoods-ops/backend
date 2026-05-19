from decimal import Decimal
from unittest.mock import patch

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import CustomerUser
from cart.models import Cart, CartItem
from store.models import Category, Product, ProductVariant, Variant

from .models import Order, OrderItem, Payment


TEST_OVERRIDES = override_settings(
    ALLOWED_HOSTS=["testserver", "localhost", "127.0.0.1"],
    CACHES={
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            "LOCATION": "ettefoods-order-tests",
        }
    },
    SESSION_ENGINE="django.contrib.sessions.backends.db",
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)


@TEST_OVERRIDES
class OrderFlowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        suffix = cls.__name__.lower()
        cls.category = Category.objects.create(name="Staples", slug=f"staples-{suffix}")
        cls.variant_type = Variant.objects.create(name=f"Bag-{suffix}")
        cls.product = Product.objects.create(
            category=cls.category,
            name=f"Rice {suffix}",
            slug=f"rice-{suffix}",
            description="Premium rice",
            size="5kg",
            base_price=Decimal("5000.00"),
            image=SimpleUploadedFile("rice.jpg", b"rice-image", content_type="image/jpeg"),
            stock=25,
            delivery_time_hours=6,
            available=True,
        )
        cls.product_variant = ProductVariant.objects.create(
            product=cls.product,
            variant=cls.variant_type,
            price=Decimal("5200.00"),
            stock=25,
            is_active=True,
            is_default=True,
        )
        cls.user = CustomerUser.objects.create_user(
            email="orders@example.com",
            password="StrongPass123!",
            first_name="Order",
            last_name="User",
            phone_number="+2348012340000",
        )

    def setUp(self):
        cache.clear()

    def create_guest_cart(self, quantity=1):
        session = self.client.session
        session.save()
        cart = Cart.objects.create(session_key=session.session_key, user=None)
        CartItem.objects.create(
            cart=cart,
            product=self.product,
            variant=self.product_variant,
            quantity=quantity,
        )
        return cart

    def create_order(self, payment_method="full_payment", user=None):
        order = Order.objects.create(
            user=user,
            first_name="Ada",
            last_name="Buyer",
            email="ada@example.com",
            phone="+2348011112233",
            address="1 Market Road",
            city="Port Harcourt",
            state="Rivers",
            payment_method=payment_method,
            payment_channel="",
        )
        OrderItem.objects.create(
            order=order,
            product=self.product,
            variant=self.product_variant,
            quantity=1,
            price=self.product_variant.price,
        )
        order.recalculate()
        return order

    def test_checkout_context_includes_delivery_datetime(self):
        self.create_guest_cart()

        response = self.client.get(reverse("orders:checkout"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["max_delivery_hours"], 6)
        self.assertIsNotNone(response.context["delivery_datetime"])

    def test_guest_can_view_order_detail_after_checkout(self):
        self.create_guest_cart()

        with patch("orders.views.notify_admin_new_order") as notify_admin_mock:
            with patch("orders.views.send_order_receipt") as receipt_mock:
                with self.captureOnCommitCallbacks(execute=True):
                    response = self.client.post(
                        reverse("orders:checkout"),
                        {
                            "first_name": "Guest",
                            "last_name": "Buyer",
                            "email": "guest@example.com",
                            "phone": "+2348011110000",
                            "address": "12 Aba Road",
                            "city": "Port Harcourt",
                            "state": "Rivers",
                            "payment_method": "pay_on_delivery",
                        },
                    )

        order = Order.objects.get(email="guest@example.com")

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse("orders:order_detail", args=[order.id]))
        notify_admin_mock.assert_called_once_with(order.id)
        receipt_mock.assert_called_once_with(order.id)

        detail_response = self.client.get(reverse("orders:order_detail", args=[order.id]))

        self.assertEqual(detail_response.status_code, 200)
        self.assertContains(detail_response, order.ref_code)

    def test_bank_transfer_submission_does_not_duplicate_payment_record(self):
        order = self.create_order(user=self.user)
        self.client.force_login(self.user)

        initiate_response = self.client.post(
            reverse("orders:initiate_payment", args=[order.id]),
            {"payment_channel": "bank_transfer"},
        )

        self.assertEqual(initiate_response.status_code, 302)
        self.assertEqual(order.payments.filter(channel="bank_transfer").count(), 1)

        confirm_response = self.client.post(reverse("orders:bank_transfer", args=[order.id]))

        order.refresh_from_db()

        self.assertEqual(confirm_response.status_code, 302)
        self.assertEqual(order.payments.filter(channel="bank_transfer").count(), 1)
        self.assertEqual(order.payment_channel, "bank_transfer")
        self.assertEqual(order.status, "awaiting_payment")

    def test_paid_order_redirects_away_from_payment_selection(self):
        order = self.create_order(user=self.user)
        order.record_payment()
        self.client.force_login(self.user)

        response = self.client.get(reverse("orders:payment_selection", args=[order.id]))

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse("orders:order_detail", args=[order.id]))

    def test_successful_payment_updates_order_via_signal(self):
        order = self.create_order(payment_method="full_payment", user=self.user)
        payment = Payment.objects.create(
            order=order,
            amount=order.get_required_payment_amount(),
            channel="bank_transfer",
            reference="bank-transfer-test",
            status="pending",
        )

        with patch("store.signals.notify_payment_confirmed") as notify_payment_mock:
            with self.captureOnCommitCallbacks(execute=True):
                payment.status = "successful"
                payment.save(update_fields=["status"])

        order.refresh_from_db()

        self.assertEqual(order.status, "paid")
        self.assertTrue(order.paid)
        self.assertEqual(order.amount_paid, order.total_price)
        self.assertEqual(order.balance_due, Decimal("0.00"))
        notify_payment_mock.assert_called_once_with(order.id, payment.id)
