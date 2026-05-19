from django.core.cache import cache
from django.db import transaction
from django.db.models.signals import post_delete, post_save, pre_save
from django.dispatch import receiver

from orders.models import Payment

from .models import Category, Product
from .tasks import dispatch_task, notify_payment_confirmed


# =========================
# PRODUCT CACHE SIGNALS
# =========================
@receiver([post_save, post_delete], sender=Product)
def clear_product_cache(sender, instance, **kwargs):
    cache.delete(f"product_detail_{instance.slug}")
    cache.delete(f"product_detail_base_{instance.slug}")
    cache.delete("featured_products")
    cache.delete("store_home_categories")
    try:
        cache.delete_pattern("*search_*")
    except AttributeError:
        pass


# =========================
# CATEGORY CACHE SIGNALS
# =========================
@receiver([post_save, post_delete], sender=Category)
def clear_category_cache(sender, instance, **kwargs):
    cache.delete(f"category_products_{instance.slug}")
    cache.delete("all_categories")
    cache.delete("store_home_categories")


# =========================
# PAYMENT NOTIFICATION SIGNALS
# =========================
@receiver(pre_save, sender=Payment)
def remember_previous_payment_status(sender, instance, **kwargs):
    if not instance.pk:
        instance._previous_status = None
        return

    instance._previous_status = (
        Payment.objects.filter(pk=instance.pk).values_list("status", flat=True).first()
    )


@receiver(post_save, sender=Payment)
def on_payment_confirmed(sender, instance, created, **kwargs):
    previous_status = getattr(instance, "_previous_status", None)

    if instance.status != "successful":
        return
    if not created and previous_status == "successful":
        return

    order = instance.order
    if not order.paid:
        order.record_payment(amount=instance.amount)

    transaction.on_commit(
        lambda order_id=order.id, payment_id=instance.id: dispatch_task(
            notify_payment_confirmed,
            order_id,
            payment_id,
        )
    )
