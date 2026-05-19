from decimal import Decimal

from django.core.cache import cache
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from store.models import Category, Product, ProductVariant, Variant

from .models import BlogCategory, BlogPost


TEST_OVERRIDES = override_settings(
    ALLOWED_HOSTS=["testserver", "localhost", "127.0.0.1"],
    CACHES={
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            "LOCATION": "ettefoods-page-tests",
        }
    },
    SESSION_ENGINE="django.contrib.sessions.backends.db",
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    CONTACT_EMAIL="ettefoodsng@gmail.com",
    DEFAULT_FROM_EMAIL="EtteFoods <ettefoodsng@gmail.com>",
)


@TEST_OVERRIDES
class PageViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        suffix = cls.__name__.lower()
        cls.category = Category.objects.create(name="Vegetables", slug=f"vegetables-{suffix}")
        cls.variant_type = Variant.objects.create(name=f"Fresh-{suffix}")
        cls.product = Product.objects.create(
            category=cls.category,
            name=f"Tomatoes {suffix}",
            slug=f"tomatoes-{suffix}",
            description="Fresh tomatoes",
            size="Basket",
            base_price=Decimal("3000.00"),
            image=SimpleUploadedFile("tomatoes.jpg", b"tomato-image", content_type="image/jpeg"),
            stock=12,
            delivery_time_hours=4,
            available=True,
        )
        ProductVariant.objects.create(
            product=cls.product,
            variant=cls.variant_type,
            price=Decimal("3200.00"),
            stock=12,
            is_active=True,
            is_default=True,
        )

        cls.blog_category = BlogCategory.objects.create(name="Recipes", slug=f"recipes-{suffix}")
        cls.post = BlogPost.objects.create(
            category=cls.blog_category,
            title="How to Build a Soup Base",
            slug=f"soup-base-{suffix}",
            excerpt="A quick guide to building a better soup base.",
            content="<p>Start with aromatics and balanced seasoning.</p>",
            is_featured=True,
        )
        cls.post.related_products.add(cls.product)

    def setUp(self):
        cache.clear()

    def test_gallery_uses_real_catalog_products(self):
        response = self.client.get(reverse("pages:gallery"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.product.name)
        self.assertContains(response, reverse("store:product_detail", args=[self.product.slug]), html=False)

    def test_blog_pages_render_with_namespaced_links(self):
        blog_response = self.client.get(reverse("pages:blog"))
        detail_response = self.client.get(reverse("pages:blog_detail", args=[self.post.slug]))

        self.assertEqual(blog_response.status_code, 200)
        self.assertContains(blog_response, reverse("pages:blog_detail", args=[self.post.slug]), html=False)

        self.assertEqual(detail_response.status_code, 200)
        self.assertContains(detail_response, reverse("store:product_detail", args=[self.product.slug]), html=False)

    def test_careers_post_redirects_with_success_message(self):
        response = self.client.post(
            reverse("pages:careers"),
            {
                "first_name": "Ada",
                "last_name": "Okafor",
                "email": "ada@example.com",
                "phone": "+2348012345678",
                "role": "Frontend Engineer",
                "message": "I would love to help improve the storefront UX.",
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Application received")

    def test_contact_post_sends_email_to_support(self):
        response = self.client.post(
            reverse("pages:contact"),
            {
                "name": "Ada Okafor",
                "email": "ada@example.com",
                "message": "Please help me with my order.",
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Thanks for reaching out")
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["ettefoodsng@gmail.com"])
        self.assertEqual(mail.outbox[0].reply_to, ["ada@example.com"])
        self.assertIn("Please help me with my order.", mail.outbox[0].body)
