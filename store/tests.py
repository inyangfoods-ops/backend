from decimal import Decimal

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from accounts.models import CustomerUser
from orders.models import Order, OrderItem
from pages.models import BlogCategory, BlogPost

from .models import Category, Product, ProductVariant, Variant


TEST_OVERRIDES = override_settings(
    ALLOWED_HOSTS=["testserver", "localhost", "127.0.0.1"],
    CACHES={
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            "LOCATION": "ettefoods-store-tests",
        }
    },
    SESSION_ENGINE="django.contrib.sessions.backends.db",
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)


@TEST_OVERRIDES
class StoreHomeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        suffix = cls.__name__.lower()
        category = Category.objects.create(name="Vegetables", slug=f"vegetables-{suffix}")
        variant = Variant.objects.create(name=f"Pack-{suffix}")
        product = Product.objects.create(
            category=category,
            name=f"Leafy Greens {suffix}",
            slug=f"leafy-greens-{suffix}",
            description="Fresh vegetables",
            size="2kg",
            base_price=Decimal("1800.00"),
            image=SimpleUploadedFile("greens.jpg", b"greens-image", content_type="image/jpeg"),
            stock=30,
            delivery_time_hours=2,
            available=True,
        )
        ProductVariant.objects.create(
            product=product,
            variant=variant,
            price=Decimal("1800.00"),
            stock=30,
            is_active=True,
            is_default=True,
        )
        cls.user = CustomerUser.objects.create_user(
            email="store-user@example.com",
            password="StrongPass123!",
            first_name="Store",
            last_name="User",
            phone_number="+2348011122233",
        )

    def setUp(self):
        cache.clear()

    def test_store_home_renders_current_user_even_after_anonymous_request(self):
        anonymous_client = Client()
        anonymous_response = anonymous_client.get(reverse("store:store_home"))
        self.assertContains(anonymous_response, "Login")

        authenticated_client = Client()
        authenticated_client.force_login(self.user)
        authenticated_response = authenticated_client.get(reverse("store:store_home"))

        self.assertContains(authenticated_response, "Store")
        self.assertNotContains(authenticated_response, 'href="/accounts/login/"', html=False)


@TEST_OVERRIDES
class ProductDetailRecommendationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        suffix = cls.__name__.lower()
        cls.user = CustomerUser.objects.create_user(
            email="recommendation-user@example.com",
            password="StrongPass123!",
            first_name="Recipe",
            last_name="Shopper",
            phone_number="+2348099988877",
        )

        cls.primary_category = Category.objects.create(name="Soup Base", slug=f"soup-base-{suffix}")
        cls.secondary_category = Category.objects.create(name="Proteins", slug=f"proteins-{suffix}")
        cls.recipe_category = BlogCategory.objects.create(name="Recipes", slug=f"recipes-{suffix}")

        cls.variant_type = Variant.objects.create(name=f"Family pack-{suffix}")

        def make_product(name, slug, category, price):
            product = Product.objects.create(
                category=category,
                name=name,
                slug=slug,
                description=f"{name} description",
                size="Pack",
                base_price=price,
                image=SimpleUploadedFile(f"{slug}.jpg", b"image-bytes", content_type="image/jpeg"),
                stock=20,
                delivery_time_hours=4,
                available=True,
            )
            ProductVariant.objects.create(
                product=product,
                variant=cls.variant_type,
                price=price,
                stock=20,
                is_active=True,
                is_default=True,
            )
            return product

        cls.current_product = make_product(
            "Fresh Tomatoes",
            f"fresh-tomatoes-{suffix}",
            cls.primary_category,
            Decimal("3000.00"),
        )
        cls.same_category_product = make_product(
            "Fresh Pepper",
            f"fresh-pepper-{suffix}",
            cls.primary_category,
            Decimal("2600.00"),
        )
        cls.repeat_order_product = make_product(
            "Native Chicken",
            f"native-chicken-{suffix}",
            cls.secondary_category,
            Decimal("12000.00"),
        )
        cls.recipe_product_one = make_product(
            "Palm Oil",
            f"palm-oil-{suffix}",
            cls.secondary_category,
            Decimal("4500.00"),
        )
        cls.recipe_product_two = make_product(
            "Crayfish",
            f"crayfish-{suffix}",
            cls.secondary_category,
            Decimal("3800.00"),
        )

        cls.recipe_post = BlogPost.objects.create(
            category=cls.recipe_category,
            title="Rich Egusi Soup Recipe",
            slug=f"rich-egusi-soup-{suffix}",
            excerpt="Ingredients that help build a richer soup basket.",
            content="<p>Use tomatoes, palm oil, crayfish, and protein to build the flavor base.</p>",
            is_featured=True,
        )
        cls.recipe_post.related_products.add(
            cls.current_product,
            cls.recipe_product_one,
            cls.recipe_product_two,
        )

        order = Order.objects.create(
            user=cls.user,
            first_name="Recipe",
            last_name="Shopper",
            email=cls.user.email,
            phone=cls.user.phone_number,
            address="12 Market Road",
            city="Port Harcourt",
            state="Rivers",
            payment_method="full_payment",
            payment_channel="paystack",
            status="paid",
        )
        OrderItem.objects.create(
            order=order,
            product=cls.repeat_order_product,
            variant=cls.repeat_order_product.default_variant,
            quantity=3,
            price=cls.repeat_order_product.active_price,
        )
        order.recalculate()

    def setUp(self):
        cache.clear()

    def test_product_detail_builds_repeat_same_category_and_recipe_recommendations(self):
        anonymous_client = Client()
        anonymous_client.get(reverse("store:product_detail", args=[self.current_product.slug]))

        authenticated_client = Client()
        authenticated_client.force_login(self.user)
        response = authenticated_client.get(reverse("store:product_detail", args=[self.current_product.slug]))

        self.assertEqual(response.status_code, 200)
        cards = response.context["recommendation_cards"]
        self.assertEqual([card["slot"] for card in cards[:4]], [
            "repeat_order",
            "same_category",
            "recipe_ingredient",
            "recipe_ingredient",
        ])
        self.assertEqual(cards[0]["product"], self.repeat_order_product)
        self.assertEqual(cards[1]["product"], self.same_category_product)
        self.assertEqual({cards[2]["product"], cards[3]["product"]}, {self.recipe_product_one, self.recipe_product_two})
        self.assertContains(response, self.repeat_order_product.name)
        self.assertContains(response, self.same_category_product.name)
        self.assertContains(response, self.recipe_post.title)
