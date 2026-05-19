from datetime import time, timedelta

from django.db import models
from django.urls import reverse
from django.utils.text import slugify


def build_unique_sku(instance, prefix, source_value):
    token = slugify(source_value or prefix).upper().replace("-", "")[:10] or prefix
    candidate = f"{prefix}-{token}"
    counter = 1

    while instance.__class__.objects.exclude(pk=instance.pk).filter(sku=candidate).exists():
        candidate = f"{prefix}-{token}-{counter}"
        counter += 1

    return candidate[:64]


class Category(models.Model):
    name = models.CharField(max_length=100)
    slug = models.SlugField(unique=True)
    description = models.TextField(blank=True)
    accent_color = models.CharField(max_length=20, default="#22c55e")
    is_active = models.BooleanField(default=True)

    class Meta:
        verbose_name_plural = "Categories"
        ordering = ["name"]

    def __str__(self):
        return self.name


class Product(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        ACTIVE = "active", "Active"
        ARCHIVED = "archived", "Archived"

    category = models.ForeignKey(Category, on_delete=models.CASCADE, related_name="products")
    name = models.CharField(max_length=200)
    slug = models.SlugField(unique=True)
    sku = models.CharField(max_length=64, unique=True, blank=True)
    description = models.TextField(blank=True)
    size = models.CharField(max_length=100, help_text="e.g. 1kg, 5kg, Paint bucket, Derica")
    base_price = models.DecimalField(max_digits=10, decimal_places=2)
    compare_at_price = models.DecimalField(max_digits=10, decimal_places=2, blank=True, null=True)
    discount_price = models.DecimalField(max_digits=10, decimal_places=2, blank=True, null=True)
    image = models.ImageField(upload_to="products/")
    stock = models.PositiveIntegerField(default=0)
    reorder_level = models.PositiveIntegerField(default=10)
    delivery_time_hours = models.PositiveIntegerField(
        help_text="Enter delivery time in hours (e.g. 2, 5, 24)"
    )
    available = models.BooleanField(default=True)
    is_top_seller = models.BooleanField(default=False)
    featured = models.BooleanField(default=False)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.ACTIVE)
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created"]

    def __str__(self):
        return f"{self.name} ({self.size})"

    def get_absolute_url(self):
        return reverse("store:product_detail", args=[self.slug])

    def get_main_image(self):
        if self.image:
            return self.image.url

        first_image = self.images.order_by("-is_primary", "sort_order", "id").first()
        if first_image and first_image.image:
            return first_image.image.url

        return "/static/images/no-image.png"

    @property
    def active_price(self):
        if self.discount_price and self.discount_price > 0 and self.discount_price < self.base_price:
            return self.discount_price
        return self.base_price

    @property
    def is_low_stock(self):
        return self.stock <= self.reorder_level

    @property
    def stock_state(self):
        if self.stock == 0:
            return "out"
        if self.is_low_stock:
            return "low"
        return "healthy"

    @property
    def default_variant(self):
        variants = list(self.variants.filter(is_active=True).order_by("-is_default", "sort_order", "id"))
        if not variants:
            return None
        return variants[0]

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        if not self.sku:
            self.sku = build_unique_sku(self, "PRD", self.slug or self.name)
        if self.status != self.Status.ACTIVE:
            self.available = False
        super().save(*args, **kwargs)


class Variant(models.Model):
    name = models.CharField(max_length=100, unique=True, help_text="e.g. Whole, Sliced, Blended")

    def __str__(self):
        return self.name


class ProductVariant(models.Model):
    product = models.ForeignKey(Product, related_name="variants", on_delete=models.CASCADE)
    variant = models.ForeignKey(Variant, on_delete=models.CASCADE)
    sku = models.CharField(max_length=64, unique=True, blank=True)
    weight_label = models.CharField(max_length=80, blank=True)
    packaging_type = models.CharField(max_length=80, blank=True)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    compare_at_price = models.DecimalField(max_digits=10, decimal_places=2, blank=True, null=True)
    discount_price = models.DecimalField(max_digits=10, decimal_places=2, blank=True, null=True)
    stock = models.PositiveIntegerField(default=0)
    low_stock_threshold = models.PositiveIntegerField(default=5)
    image = models.ImageField(upload_to="products/variants/", blank=True, null=True)
    is_active = models.BooleanField(default=True)
    is_default = models.BooleanField(default=False)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "id"]

    def __str__(self):
        return f"{self.product.name} - {self.variant.name}"

    @property
    def display_name(self):
        parts = [self.variant.name]
        if self.weight_label:
            parts.append(self.weight_label)
        if self.packaging_type:
            parts.append(self.packaging_type)
        return " / ".join(parts)

    @property
    def active_price(self):
        if self.discount_price and self.discount_price > 0 and self.discount_price < self.price:
            return self.discount_price
        return self.price

    @property
    def is_low_stock(self):
        return self.stock <= self.low_stock_threshold

    def save(self, *args, **kwargs):
        if not self.sku:
            self.sku = build_unique_sku(
                self,
                "VAR",
                f"{self.product.slug}-{self.variant.name}-{self.weight_label}-{self.packaging_type}",
            )
        super().save(*args, **kwargs)


class ProductImage(models.Model):
    product = models.ForeignKey(Product, related_name="images", on_delete=models.CASCADE)
    image = models.ImageField(upload_to="products/gallery/")
    alt_text = models.CharField(max_length=200, blank=True)
    is_primary = models.BooleanField(default=False)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-is_primary", "sort_order", "id"]

    def __str__(self):
        return f"{self.product.name} Image"


def calculate_delivery_datetime(start_datetime, total_hours):
    work_start = time(7, 0)
    work_end = time(17, 0)

    current = start_datetime
    remaining_hours = total_hours

    while remaining_hours > 0:
        if current.time() < work_start:
            current = current.replace(hour=7, minute=0, second=0)
        elif current.time() >= work_end:
            current = (current + timedelta(days=1)).replace(hour=7, minute=0, second=0)
        else:
            end_today = current.replace(hour=17, minute=0, second=0)
            available_hours = (end_today - current).seconds // 3600

            if remaining_hours <= available_hours:
                current += timedelta(hours=remaining_hours)
                remaining_hours = 0
            else:
                remaining_hours -= available_hours
                current = (current + timedelta(days=1)).replace(hour=7, minute=0, second=0)

    return current
