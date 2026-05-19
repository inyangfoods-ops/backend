from django.contrib import admin

from .models import Coupon, DashboardSetting, InventoryMovement, Review


@admin.register(DashboardSetting)
class DashboardSettingAdmin(admin.ModelAdmin):
    list_display = ("site_name", "support_email", "default_currency", "updated_at")


@admin.register(InventoryMovement)
class InventoryMovementAdmin(admin.ModelAdmin):
    list_display = (
        "created_at",
        "movement_type",
        "product",
        "variant",
        "quantity",
        "previous_stock",
        "new_stock",
        "created_by",
    )
    list_filter = ("movement_type", "created_at")
    search_fields = ("product__name", "variant__sku", "reference", "note")


@admin.register(Coupon)
class CouponAdmin(admin.ModelAdmin):
    list_display = (
        "code",
        "name",
        "discount_type",
        "value",
        "usage_limit",
        "usage_count",
        "is_active",
    )
    list_filter = ("discount_type", "is_active")
    search_fields = ("code", "name")
    filter_horizontal = ("applicable_categories", "applicable_products")


@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    list_display = ("product", "customer", "rating", "is_approved", "is_featured", "created_at")
    list_filter = ("rating", "is_approved", "is_featured")
    search_fields = ("product__name", "customer__email", "title", "content")
