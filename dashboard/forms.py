from django import forms
from django.forms import inlineformset_factory

from accounts.models import CustomerUser
from orders.models import Order
from pages.models import BlogPost
from store.models import Category, Product, ProductImage, ProductVariant, Variant

from .models import Coupon, DashboardSetting, InventoryMovement, Review


class StyledFormMixin:
    input_class = (
        "w-full rounded-2xl border border-white/10 bg-white/5 px-4 py-3 text-sm text-white "
        "placeholder:text-slate-500 focus:border-emerald-400 focus:outline-none "
        "focus:ring-4 focus:ring-emerald-500/10"
    )
    checkbox_class = "h-4 w-4 rounded border-white/15 bg-white/5 text-emerald-500 focus:ring-emerald-500/20"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            widget = field.widget
            if isinstance(widget, forms.CheckboxInput):
                widget.attrs["class"] = self.checkbox_class
            else:
                widget.attrs["class"] = self.input_class
            if isinstance(widget, forms.Textarea):
                widget.attrs.setdefault("rows", 4)


class CategoryForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Category
        fields = ("name", "slug", "description", "accent_color", "is_active")


class VariantDefinitionForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Variant
        fields = ("name",)


class ProductForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Product
        fields = (
            "category",
            "name",
            "slug",
            "sku",
            "description",
            "size",
            "base_price",
            "discount_price",
            "compare_at_price",
            "stock",
            "reorder_level",
            "delivery_time_hours",
            "available",
            "is_top_seller",
            "featured",
            "status",
            "image",
        )

    def clean(self):
        cleaned_data = super().clean()
        base_price = cleaned_data.get("base_price")
        discount_price = cleaned_data.get("discount_price")
        if base_price and discount_price and discount_price >= base_price:
            self.add_error("discount_price", "Discount price must be below the base price.")
        return cleaned_data


class ProductVariantForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = ProductVariant
        fields = (
            "variant",
            "sku",
            "weight_label",
            "packaging_type",
            "price",
            "discount_price",
            "compare_at_price",
            "stock",
            "low_stock_threshold",
            "is_active",
            "is_default",
            "sort_order",
            "image",
        )


class ProductImageForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = ProductImage
        fields = ("image", "alt_text", "is_primary", "sort_order")


ProductVariantFormSet = inlineformset_factory(
    Product,
    ProductVariant,
    form=ProductVariantForm,
    extra=1,
    can_delete=True,
)


ProductImageFormSet = inlineformset_factory(
    Product,
    ProductImage,
    form=ProductImageForm,
    extra=1,
    can_delete=True,
)


class OrderStatusForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Order
        fields = ("status", "tracking_reference", "internal_note")


class InventoryMovementForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = InventoryMovement
        fields = ("movement_type", "product", "variant", "quantity", "reference", "note")

    def clean(self):
        cleaned_data = super().clean()
        product = cleaned_data.get("product")
        variant = cleaned_data.get("variant")
        quantity = cleaned_data.get("quantity")

        if variant and product and variant.product_id != product.id:
            self.add_error("variant", "The selected variant does not belong to this product.")
        if quantity == 0:
            self.add_error("quantity", "Quantity cannot be zero.")
        return cleaned_data


class BlogPostForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = BlogPost
        fields = (
            "category",
            "author",
            "title",
            "slug",
            "image",
            "excerpt",
            "content",
            "seo_title",
            "seo_description",
            "seo_keywords",
            "related_products",
            "is_featured",
            "is_published",
            "published_at",
        )
        widgets = {
            "published_at": forms.DateTimeInput(attrs={"type": "datetime-local"}),
            "related_products": forms.SelectMultiple(attrs={"size": 6}),
        }


class CouponForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Coupon
        fields = (
            "code",
            "name",
            "description",
            "discount_type",
            "value",
            "min_order_value",
            "max_discount_value",
            "starts_at",
            "ends_at",
            "usage_limit",
            "usage_count",
            "is_active",
            "applicable_categories",
            "applicable_products",
        )
        widgets = {
            "starts_at": forms.DateTimeInput(attrs={"type": "datetime-local"}),
            "ends_at": forms.DateTimeInput(attrs={"type": "datetime-local"}),
            "applicable_categories": forms.SelectMultiple(attrs={"size": 5}),
            "applicable_products": forms.SelectMultiple(attrs={"size": 6}),
        }


class ReviewForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Review
        fields = (
            "product",
            "customer",
            "title",
            "content",
            "rating",
            "is_approved",
            "is_featured",
        )


class UserProfileForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = CustomerUser
        fields = (
            "first_name",
            "last_name",
            "email",
            "phone_number",
            "role",
            "theme_preference",
            "avatar",
            "is_staff",
            "is_active",
        )


class DashboardSettingForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = DashboardSetting
        fields = (
            "site_name",
            "support_email",
            "support_phone",
            "warehouse_city",
            "default_currency",
            "low_stock_threshold",
            "order_sla_hours",
            "enable_live_notifications",
            "maintenance_note",
        )
