import json
from decimal import Decimal

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from cart.models import Cart
from store.models import Category, Product, ProductVariant, Variant

from .models import CustomerUser


TEST_OVERRIDES = override_settings(
    ALLOWED_HOSTS=["testserver", "localhost", "127.0.0.1"],
    CACHES={
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            "LOCATION": "ettefoods-auth-tests",
        }
    },
    SESSION_ENGINE="django.contrib.sessions.backends.db",
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)


@TEST_OVERRIDES
class AuthFlowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        suffix = cls.__name__.lower()
        cls.category = Category.objects.create(name="Fresh Food", slug=f"fresh-food-{suffix}")
        cls.variant_type = Variant.objects.create(name=f"Standard-{suffix}")
        cls.product = Product.objects.create(
            category=cls.category,
            name=f"Pepper {suffix}",
            slug=f"pepper-{suffix}",
            description="Fresh pepper",
            size="1kg",
            base_price=Decimal("2500.00"),
            image=SimpleUploadedFile("pepper.jpg", b"pepper-image", content_type="image/jpeg"),
            stock=20,
            delivery_time_hours=3,
            available=True,
        )
        cls.product_variant = ProductVariant.objects.create(
            product=cls.product,
            variant=cls.variant_type,
            price=Decimal("2600.00"),
            stock=20,
            is_active=True,
            is_default=True,
        )

    def setUp(self):
        cache.clear()

    def test_login_page_uses_email_field(self):
        response = self.client.get(reverse("accounts:login"))

        self.assertContains(response, 'name="email"', html=False)
        self.assertNotContains(response, 'name="username"', html=False)

    def test_register_logout_and_login_with_email(self):
        register_response = self.client.post(
            reverse("accounts:register"),
            {
                "email": "ada@example.com",
                "password": "StrongPass123!",
                "first_name": "Ada",
                "last_name": "Lovelace",
                "phone_number": "+2348012345678",
            },
        )

        self.assertEqual(register_response.status_code, 302)
        self.assertEqual(register_response.url, reverse("orders:checkout"))
        self.assertTrue(CustomerUser.objects.filter(email="ada@example.com").exists())

        self.client.get(reverse("accounts:logout"))

        login_response = self.client.post(
            reverse("accounts:login"),
            {
                "email": "ada@example.com",
                "password": "StrongPass123!",
            },
        )

        self.assertEqual(login_response.status_code, 302)
        self.assertEqual(login_response.url, reverse("store:store_home"))
        self.assertIn("_auth_user_id", self.client.session)

        home_response = self.client.get(reverse("store:store_home"))
        self.assertContains(home_response, "Ada")

    def test_guest_cart_merges_when_user_logs_in(self):
        user = CustomerUser.objects.create_user(
            email="merge@example.com",
            password="StrongPass123!",
            first_name="Merge",
            last_name="User",
            phone_number="+2348098765432",
        )

        add_response = self.client.post(
            reverse("cart:add"),
            data=json.dumps(
                {
                    "product_id": self.product.id,
                    "variant_id": self.product_variant.id,
                    "quantity": 2,
                }
            ),
            content_type="application/json",
        )

        self.assertEqual(add_response.status_code, 200)

        guest_session_key = self.client.session.session_key
        self.assertTrue(Cart.objects.filter(user=None, session_key=guest_session_key).exists())

        login_response = self.client.post(
            reverse("accounts:login"),
            {
                "email": user.email,
                "password": "StrongPass123!",
            },
        )

        self.assertEqual(login_response.status_code, 302)
        user_cart = Cart.objects.get(user=user)
        user_item = user_cart.items.get(variant=self.product_variant)

        self.assertEqual(user_item.quantity, 2)
        self.assertFalse(Cart.objects.filter(user=None, session_key=guest_session_key).exists())
