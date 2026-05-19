from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone
from django.utils.text import slugify

from store.models import Category, Product, ProductVariant


def build_unique_code(instance, field_name, prefix, source_value):
    token = slugify(source_value or prefix).upper().replace("-", "")[:12] or prefix
    candidate = f"{prefix}-{token}"
    counter = 1

    while instance.__class__.objects.exclude(pk=instance.pk).filter(**{field_name: candidate}).exists():
        candidate = f"{prefix}-{token}-{counter}"
        counter += 1

    return candidate[:64]


class DashboardSetting(models.Model):
    site_name = models.CharField(max_length=120, default="EtteFoods Control")
    support_email = models.EmailField(blank=True)
    support_phone = models.CharField(max_length=20, blank=True)
    warehouse_city = models.CharField(max_length=80, default="Port Harcourt")
    default_currency = models.CharField(max_length=8, default="NGN")
    low_stock_threshold = models.PositiveIntegerField(default=10)
    order_sla_hours = models.PositiveIntegerField(default=24)
    enable_live_notifications = models.BooleanField(default=True)
    maintenance_note = models.CharField(max_length=255, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Dashboard Setting"
        verbose_name_plural = "Dashboard Settings"

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        return

    @classmethod
    def get_solo(cls):
        obj, _ = cls.objects.get_or_create(
            pk=1,
            defaults={
                "site_name": "EtteFoods Control",
                "warehouse_city": "Port Harcourt",
                "default_currency": "NGN",
            },
        )
        return obj

    def __str__(self):
        return self.site_name


class InventoryMovement(models.Model):
    class MovementType(models.TextChoices):
        RESTOCK = "restock", "Restock"
        SALE = "sale", "Sale"
        ADJUSTMENT = "adjustment", "Adjustment"
        RETURN = "return", "Return"
        DAMAGE = "damage", "Damaged"

    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="inventory_movements")
    variant = models.ForeignKey(
        ProductVariant,
        on_delete=models.CASCADE,
        blank=True,
        null=True,
        related_name="inventory_movements",
    )
    movement_type = models.CharField(max_length=20, choices=MovementType.choices)
    quantity = models.IntegerField()
    previous_stock = models.IntegerField(default=0)
    new_stock = models.IntegerField(default=0)
    reference = models.CharField(max_length=80, blank=True)
    note = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="inventory_movements_created",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["movement_type", "created_at"])]

    def clean(self):
        if self.variant and self.variant.product_id != self.product_id:
            raise ValidationError("The selected variant does not belong to the selected product.")

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def apply(self, actor=None):
        stock_object = self.variant if self.variant_id else self.product
        previous_stock = stock_object.stock
        target_stock = previous_stock + self.quantity

        if target_stock < 0:
            raise ValidationError("This movement would reduce stock below zero.")

        stock_object.stock = target_stock
        stock_object.save(update_fields=["stock"])

        self.previous_stock = previous_stock
        self.new_stock = target_stock
        if actor and not self.created_by_id:
            self.created_by = actor
        self.save()
        return self

    def __str__(self):
        return f"{self.get_movement_type_display()} - {self.product.name}"


class Coupon(models.Model):
    class DiscountType(models.TextChoices):
        PERCENTAGE = "percentage", "Percentage"
        FIXED = "fixed", "Fixed amount"

    code = models.CharField(max_length=32, unique=True)
    name = models.CharField(max_length=120)
    description = models.TextField(blank=True)
    discount_type = models.CharField(max_length=20, choices=DiscountType.choices)
    value = models.DecimalField(max_digits=10, decimal_places=2)
    min_order_value = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    max_discount_value = models.DecimalField(max_digits=10, decimal_places=2, blank=True, null=True)
    starts_at = models.DateTimeField(default=timezone.now)
    ends_at = models.DateTimeField(blank=True, null=True)
    usage_limit = models.PositiveIntegerField(default=0, help_text="0 means unlimited")
    usage_count = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    applicable_categories = models.ManyToManyField(Category, blank=True, related_name="coupons")
    applicable_products = models.ManyToManyField(Product, blank=True, related_name="coupons")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def clean(self):
        if self.ends_at and self.ends_at <= self.starts_at:
            raise ValidationError("Coupon end date must be after the start date.")

    def save(self, *args, **kwargs):
        if not self.code:
            self.code = build_unique_code(self, "code", "CPN", self.name)
        self.code = self.code.upper()
        self.full_clean()
        super().save(*args, **kwargs)

    @property
    def is_live(self):
        now = timezone.now()
        within_dates = self.starts_at <= now and (self.ends_at is None or self.ends_at >= now)
        within_usage = self.usage_limit == 0 or self.usage_count < self.usage_limit
        return self.is_active and within_dates and within_usage

    def __str__(self):
        return self.code


class Review(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="reviews")
    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="product_reviews",
    )
    title = models.CharField(max_length=150)
    content = models.TextField()
    rating = models.PositiveSmallIntegerField(default=5)
    is_approved = models.BooleanField(default=False)
    is_featured = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def clean(self):
        if self.rating < 1 or self.rating > 5:
            raise ValidationError("Ratings must be between 1 and 5.")

    def __str__(self):
        return f"{self.product.name} review ({self.rating}/5)"
