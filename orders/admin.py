from django.contrib import admin

from .models import Order, OrderItem, Payment


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    readonly_fields = ("product", "variant", "price", "quantity")


class PaymentInline(admin.TabularInline):
    model = Payment
    extra = 0
    readonly_fields = ("amount", "channel", "reference", "status", "created")


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "customer_name",
        "total_price",
        "payment_method",
        "payment_channel",
        "amount_paid",
        "balance_due",
        "paid",
        "status",
        "inventory_allocated",
        "tracking_reference",
        "created",
    )
    list_filter = ("status", "paid", "payment_method", "payment_channel", "inventory_allocated", "created")
    search_fields = ("first_name", "last_name", "email", "ref_code", "tracking_reference")
    readonly_fields = ("total_price", "amount_paid", "balance_due", "delivery_date", "ref_code")
    inlines = [OrderItemInline, PaymentInline]


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ("order", "amount", "channel", "reference", "status", "created")
    list_filter = ("channel", "status", "created")
    search_fields = ("reference", "order__id")


@admin.register(OrderItem)
class OrderItemAdmin(admin.ModelAdmin):
    list_display = ("order", "product", "variant", "price", "quantity")
