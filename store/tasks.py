import logging

from celery import shared_task
from django.conf import settings

from orders.models import Order, Payment
from .services.notifications import EmailService, SMSService


logger = logging.getLogger(__name__)


def dispatch_task(task, *args, **kwargs):
    broker_url = (getattr(settings, "CELERY_BROKER_URL", "") or "").strip()
    eager = getattr(settings, "CELERY_TASK_ALWAYS_EAGER", False)

    if eager or not broker_url:
        return task(*args, **kwargs)

    try:
        return task.delay(*args, **kwargs)
    except Exception:
        logger.exception(
            "Falling back to synchronous execution for task %s.",
            getattr(task, "name", repr(task)),
        )
        return task(*args, **kwargs)


def get_customer_name(order):
    full_name = f"{order.first_name} {order.last_name}".strip()
    return full_name or order.email or "Customer"


def get_site_url():
    return getattr(settings, "SITE_URL", "http://localhost:8000").rstrip("/")


def get_payment_channel_label(payment):
    if not payment or not payment.channel:
        return ""
    return payment.channel.replace("_", " ").title()


def build_notification_context(order, payment=None):
    site_url = get_site_url()
    return {
        "order": order,
        "payment": payment,
        "customer_name": get_customer_name(order),
        "item_count": order.items.count(),
        "payment_channel_label": get_payment_channel_label(payment),
        "site_url": site_url,
        "order_url": f"{site_url}/orders/{order.id}/",
        "support_email": getattr(settings, "ORDER_ALERT_EMAIL", ""),
    }


@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def notify_admin_new_order(self, order_id):
    try:
        order = Order.objects.select_related("user").prefetch_related(
            "items__product",
            "items__variant__variant",
        ).get(id=order_id)

        customer_name = get_customer_name(order)
        admin_phone = getattr(settings, "ORDER_ALERT_PHONE", "")
        admin_email = getattr(settings, "ORDER_ALERT_EMAIL", "")

        if admin_phone:
            sms = SMSService()
            sms_sent = sms.send(
                to_number=admin_phone,
                message=(
                    f"New Order! Ref: {order.ref_code}\n"
                    f"Customer: {customer_name}\n"
                    f"Phone: {order.phone}\n"
                    f"Total: NGN {order.total_price:,.2f}\n"
                    f"Payment: {order.get_payment_method_display()}\n"
                    f"Items: {order.items.count()}"
                ),
            )
            if not sms_sent:
                logger.warning(
                    "notify_admin_new_order: SMS could not be sent to %s for order %s",
                    admin_phone,
                    order.ref_code,
                )

        if admin_email:
            EmailService().send(
                to_email=admin_email,
                subject=f"New Order Received: {order.ref_code}",
                template="new_order_admin",
                context=build_notification_context(order),
            )

    except Order.DoesNotExist:
        logger.error("notify_admin_new_order: Order %s not found", order_id)
    except Exception as exc:
        logger.error("notify_admin_new_order failed for order %s: %s", order_id, exc)
        raise self.retry(exc=exc)


@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def send_order_receipt(self, order_id):
    try:
        order = Order.objects.select_related("user").prefetch_related(
            "items__product",
            "items__variant__variant",
        ).get(id=order_id)

        recipient = order.email or (order.user.email if order.user_id else "")
        if not recipient:
            logger.warning("send_order_receipt: No email for order %s - skipping", order_id)
            return

        EmailService().send(
            to_email=recipient,
            subject=f"Your EtteFoods Order Confirmation: {order.ref_code}",
            template="order_receipt",
            context=build_notification_context(order),
        )

    except Order.DoesNotExist:
        logger.error("send_order_receipt: Order %s not found", order_id)
    except Exception as exc:
        logger.error("send_order_receipt failed for order %s: %s", order_id, exc)
        raise self.retry(exc=exc)


@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def notify_payment_confirmed(self, order_id, payment_id=None):
    try:
        order = Order.objects.select_related("user").prefetch_related(
            "items__product",
            "items__variant__variant",
        ).get(id=order_id)

        payment = None
        if payment_id:
            payment = Payment.objects.filter(id=payment_id, order_id=order_id).first()
        if payment is None:
            payment = order.payments.filter(status="successful").order_by("-created").first()

        recipient = order.email or (order.user.email if order.user_id else "")
        if recipient:
            EmailService().send(
                to_email=recipient,
                subject=f"Payment Confirmed - Order {order.ref_code} is Being Processed",
                template="payment_confirmed",
                context=build_notification_context(order, payment=payment),
            )
        else:
            logger.warning(
                "notify_payment_confirmed: No email for order %s - skipping",
                order_id,
            )

        if order.phone:
            sms = SMSService()
            sms_sent = sms.send(
                to_number=order.phone,
                message=(
                    f"Hi {order.first_name}, your payment of "
                    f"NGN {order.total_price:,.2f} for order {order.ref_code} "
                    "has been confirmed. We are now processing your order."
                ),
            )
            if not sms_sent:
                logger.warning(
                    "notify_payment_confirmed: SMS could not be sent to %s for order %s",
                    order.phone,
                    order.ref_code,
                )

    except Order.DoesNotExist:
        logger.error("notify_payment_confirmed: Order %s not found", order_id)
    except Exception as exc:
        logger.error("notify_payment_confirmed failed for order %s: %s", order_id, exc)
        raise self.retry(exc=exc)
