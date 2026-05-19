from django.contrib import admin
from django.utils.html import format_html

from .models import Category, Product, ProductImage, ProductVariant, Variant


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "is_active", "accent_color")
    list_filter = ("is_active",)
    prepopulated_fields = {"slug": ("name",)}
    search_fields = ("name", "description")


@admin.register(Variant)
class VariantAdmin(admin.ModelAdmin):
    list_display = ("name",)
    search_fields = ("name",)


class ProductVariantInline(admin.TabularInline):
    model = ProductVariant
    extra = 1
    fields = (
        "variant",
        "sku",
        "weight_label",
        "packaging_type",
        "price",
        "discount_price",
        "stock",
        "is_default",
        "image_preview",
    )
    readonly_fields = ("image_preview",)

    def image_preview(self, obj):
        if obj.image:
            return format_html('<img src="{}" width="60" height="60" style="object-fit:cover;" />', obj.image.url)
        return "-"

    image_preview.short_description = "Preview"


class ProductImageInline(admin.TabularInline):
    model = ProductImage
    extra = 1
    fields = ("image", "alt_text", "is_primary", "sort_order", "image_preview")
    readonly_fields = ("image_preview",)

    def image_preview(self, obj):
        if obj.image:
            return format_html('<img src="{}" width="60" height="60" style="object-fit:cover;" />', obj.image.url)
        return "-"

    image_preview.short_description = "Preview"


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "category",
        "sku",
        "active_price",
        "stock",
        "reorder_level",
        "status",
        "available",
        "is_top_seller",
        "featured",
        "image_preview",
    )
    list_filter = ("status", "available", "is_top_seller", "featured", "category")
    search_fields = ("name", "description", "sku")
    prepopulated_fields = {"slug": ("name",)}
    list_editable = ("status", "available", "is_top_seller", "featured")
    inlines = [ProductVariantInline, ProductImageInline]

    def active_price(self, obj):
        return obj.active_price

    def image_preview(self, obj):
        if obj.image:
            return format_html('<img src="{}" width="60" height="60" style="object-fit:cover;" />', obj.image.url)
        return "-"

    image_preview.short_description = "Image"


@admin.register(ProductVariant)
class ProductVariantAdmin(admin.ModelAdmin):
    list_display = (
        "product",
        "variant",
        "sku",
        "display_name",
        "active_price",
        "stock",
        "low_stock_threshold",
        "is_default",
        "image_preview",
    )
    list_filter = ("variant", "is_default", "is_active")
    search_fields = ("product__name", "variant__name", "sku", "weight_label", "packaging_type")
    list_editable = ("stock", "low_stock_threshold", "is_default")

    def image_preview(self, obj):
        if obj.image:
            return format_html('<img src="{}" width="60" height="60" style="object-fit:cover;" />', obj.image.url)
        return "-"

    image_preview.short_description = "Preview"


@admin.register(ProductImage)
class ProductImageAdmin(admin.ModelAdmin):
    list_display = ("product", "is_primary", "sort_order", "image_preview", "alt_text")

    def image_preview(self, obj):
        if obj.image:
            return format_html('<img src="{}" width="60" height="60" style="object-fit:cover;" />', obj.image.url)
        return "-"

    image_preview.short_description = "Preview"
