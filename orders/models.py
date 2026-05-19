from decimal import Decimal
import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.utils import timezone

from store.models import Product, ProductVariant, calculate_delivery_datetime


class Order(models.Model):
    STATUS_CHOICES = [
        ("pending", "Pending"),
        ("awaiting_payment", "Awaiting Payment"),
        ("paid", "Paid"),
        ("processing", "Processing"),
        ("shipped", "Shipped"),
        ("delivered", "Delivered"),
        ("cancelled", "Cancelled"),
    ]

    PAYMENT_METHOD_CHOICES = [
        ("pay_on_delivery", "Pay on Delivery"),
        ("full_payment", "Full Payment"),
        ("partial_payment", "70% Upfront"),
    ]

    PAYMENT_CHANNEL_CHOICES = [
        ("paystack", "Paystack"),
        ("flutterwave", "Flutterwave"),
        ("bank_transfer", "Bank Transfer"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="orders",
    )
    first_name = models.CharField(max_length=50)
    last_name = models.CharField(max_length=50)
    email = models.EmailField()
    phone = models.CharField(max_length=20)
    address = models.CharField(max_length=255)
    city = models.CharField(max_length=100)
    state = models.CharField(max_length=100)
    total_price = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    amount_paid = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    balance_due = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    paid = models.BooleanField(default=False)
    payment_method = models.CharField(max_length=20, choices=PAYMENT_METHOD_CHOICES, blank=True, null=True)
    payment_channel = models.CharField(max_length=20, choices=PAYMENT_CHANNEL_CHOICES, blank=True, null=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="pending")
    tracking_reference = models.CharField(max_length=80, blank=True)
    internal_note = models.TextField(blank=True)
    inventory_allocated = models.BooleanField(default=False)
    ref_code = models.CharField(max_length=100, unique=True, blank=True)
    delivery_date = models.DateTimeField(blank=True, null=True)
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created"]

    def __str__(self):
        customer = self.user.email if self.user_id else self.email
        return f"Order #{self.id} - {customer}"

    def get_total_cost(self):
        return sum(item.get_cost() for item in self.items.all())

    def get_total_items(self):
        return sum(item.quantity for item in self.items.all())

    def calculate_delivery(self):
        items = self.items.all()
        if not items.exists():
            return None

        max_hours = max(item.product.delivery_time_hours for item in items)
        return calculate_delivery_datetime(timezone.now(), max_hours)

    def get_required_payment_amount(self):
        if self.payment_method == "partial_payment":
            return (self.total_price * Decimal("0.70")).quantize(Decimal("0.01"))
        if self.payment_method == "full_payment":
            return self.total_price
        return Decimal("0.00")

    def set_initial_payment_state(self):
        self.amount_paid = Decimal("0.00")
        self.balance_due = self.total_price
        self.paid = False

        if self.payment_method and self.payment_method != "pay_on_delivery":
            self.status = "awaiting_payment"
        else:
            self.status = "pending"

    def record_payment(self, amount=None):
        payment_amount = amount if amount is not None else self.get_required_payment_amount()
        payment_amount = Decimal(payment_amount).quantize(Decimal("0.01"))

        if self.payment_method == "partial_payment":
            self.amount_paid = payment_amount
            self.balance_due = max(self.total_price - payment_amount, Decimal("0.00"))
            self.paid = self.balance_due == Decimal("0.00")
        else:
            self.amount_paid = payment_amount or self.total_price
            self.balance_due = max(self.total_price - self.amount_paid, Decimal("0.00"))
            self.paid = self.balance_due == Decimal("0.00")

        self.status = "paid"
        self.save(update_fields=["amount_paid", "balance_due", "paid", "status", "updated"])

    def save(self, *args, **kwargs):
        if not self.ref_code:
            self.ref_code = str(uuid.uuid4()).replace("-", "")[:12]
        super().save(*args, **kwargs)

    def recalculate(self):
        self.total_price = self.get_total_cost()

        if not self.delivery_date:
            self.delivery_date = self.calculate_delivery()

        self.set_initial_payment_state()

        Order.objects.filter(pk=self.pk).update(
            total_price=self.total_price,
            delivery_date=self.delivery_date,
            amount_paid=self.amount_paid,
            balance_due=self.balance_due,
            paid=self.paid,
            status=self.status,
        )

        self.refresh_from_db(fields=["total_price", "delivery_date", "amount_paid", "balance_due", "paid", "status"])

    @property
    def customer_name(self):
        return f"{self.first_name} {self.last_name}".strip()

    @property
    def payment_status(self):
        if self.paid:
            return "paid_in_full"
        if self.amount_paid > 0:
            return "deposit_paid"
        if self.payment_method == "pay_on_delivery":
            return "cash_on_delivery"
        return "pending"

    def allocate_inventory(self, actor=None):
        if self.inventory_allocated:
            return

        from dashboard.models import InventoryMovement

        with transaction.atomic():
            for item in self.items.select_related("product", "variant").all():
                stock_object = item.variant if item.variant_id else item.product
                previous_stock = stock_object.stock
                if previous_stock < item.quantity:
                    raise ValidationError(
                        f"Not enough stock for {item.product.name}. Available: {previous_stock}, requested: {item.quantity}."
                    )

                stock_object.stock = previous_stock - item.quantity
                stock_object.save(update_fields=["stock"])

                InventoryMovement.objects.create(
                    product=item.product,
                    variant=item.variant,
                    movement_type=InventoryMovement.MovementType.SALE,
                    quantity=-item.quantity,
                    previous_stock=previous_stock,
                    new_stock=stock_object.stock,
                    note=f"Inventory allocated for order #{self.id}.",
                    reference=self.ref_code,
                    created_by=actor,
                )

            self.inventory_allocated = True
            self.save(update_fields=["inventory_allocated", "updated"])

    def release_inventory(self, actor=None):
        if not self.inventory_allocated:
            return

        from dashboard.models import InventoryMovement

        with transaction.atomic():
            for item in self.items.select_related("product", "variant").all():
                stock_object = item.variant if item.variant_id else item.product
                previous_stock = stock_object.stock
                stock_object.stock = previous_stock + item.quantity
                stock_object.save(update_fields=["stock"])

                InventoryMovement.objects.create(
                    product=item.product,
                    variant=item.variant,
                    movement_type=InventoryMovement.MovementType.RETURN,
                    quantity=item.quantity,
                    previous_stock=previous_stock,
                    new_stock=stock_object.stock,
                    note=f"Inventory returned from order #{self.id}.",
                    reference=self.ref_code,
                    created_by=actor,
                )

            self.inventory_allocated = False
            self.save(update_fields=["inventory_allocated", "updated"])


class OrderItem(models.Model):
    order = models.ForeignKey(Order, related_name="items", on_delete=models.CASCADE)
    product = models.ForeignKey(Product, on_delete=models.CASCADE)
    variant = models.ForeignKey(ProductVariant, on_delete=models.SET_NULL, null=True, blank=True)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    quantity = models.PositiveIntegerField(default=1)

    def __str__(self):
        if self.variant:
            return f"{self.product.name} ({self.variant.variant.name})"
        return self.product.name

    def get_cost(self):
        return self.price * self.quantity

    def save(self, *args, **kwargs):
        if self.variant:
            self.price = self.variant.active_price
        else:
            self.price = self.product.active_price
        super().save(*args, **kwargs)


class Payment(models.Model):
    STATUS_CHOICES = [
        ("pending", "Pending"),
        ("successful", "Successful"),
        ("failed", "Failed"),
    ]

    order = models.ForeignKey(Order, related_name="payments", on_delete=models.CASCADE)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    channel = models.CharField(max_length=20)
    reference = models.CharField(max_length=100, unique=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="pending")
    created = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Order #{self.order.id} - NGN {self.amount} - {self.status}"
