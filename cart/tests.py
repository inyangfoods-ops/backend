import json
from decimal import Decimal

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from store.models import Category, Product, ProductVariant, Variant

from .models import Cart


TEST_OVERRIDES = override_settings(
    ALLOWED_HOSTS=["testserver", "localhost", "127.0.0.1"],
    CACHES={
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            "LOCATION": "ettefoods-cart-tests",
        }
    },
    SESSION_ENGINE="django.contrib.sessions.backends.db",
)


@TEST_OVERRIDES
class CartFlowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        suffix = cls.__name__.lower()
        cls.category = Category.objects.create(name="Proteins", slug=f"proteins-{suffix}")
        cls.variant_type = Variant.objects.create(name=f"Whole-{suffix}")
        cls.product = Product.objects.create(
            category=cls.category,
            name=f"Chicken {suffix}",
            slug=f"chicken-{suffix}",
            description="Fresh chicken",
            size="1 pack",
            base_price=Decimal("5000.00"),
            image=SimpleUploadedFile("chicken.jpg", b"chicken-image", content_type="image/jpeg"),
            stock=15,
            delivery_time_hours=5,
            available=True,
        )
        cls.product_variant = ProductVariant.objects.create(
            product=cls.product,
            variant=cls.variant_type,
            price=Decimal("5200.00"),
            stock=15,
            is_active=True,
            is_default=True,
        )

    def setUp(self):
        cache.clear()

    def test_first_add_to_cart_respects_requested_quantity(self):
        response = self.client.post(
            reverse("cart:add"),
            data=json.dumps(
                {
                    "product_id": self.product.id,
                    "variant_id": self.product_variant.id,
                    "quantity": 3,
                }
            ),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)

        cart = Cart.objects.get(user=None, session_key=self.client.session.session_key)
        item = cart.items.get(variant=self.product_variant)

        self.assertEqual(item.quantity, 3)

    def test_store_home_buttons_use_default_variant(self):
        response = self.client.get(reverse("store:store_home"))

        self.assertContains(response, f'data-product-id="{self.product.id}"', html=False)
        self.assertContains(response, f'data-variant-id="{self.product_variant.id}"', html=False)
