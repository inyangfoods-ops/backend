from decimal import Decimal, InvalidOperation
import uuid

import requests
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from cart.models import Cart
from store.models import calculate_delivery_datetime
from store.tasks import dispatch_task, notify_admin_new_order, send_order_receipt

from .models import Order, OrderItem, Payment


RECENT_ORDER_SESSION_KEY = "recent_order_ids"
PAYMENT_CHANNELS = {"paystack", "flutterwave", "bank_transfer"}
ONLINE_PAYMENT_CHANNELS = {"paystack", "flutterwave"}
PLACEHOLDER_TOKENS = ("xxxx", "placeholder", "change-me")


def value_is_configured(value):
    text = (value or "").strip()
    lowered = text.lower()
    return bool(text) and not any(token in lowered for token in PLACEHOLDER_TOKENS)


def gateway_is_configured(*values):
    return all(value_is_configured(value) for value in values)


def get_user_cart(request):
    if request.user.is_authenticated:
        return Cart.objects.filter(user=request.user).first()

    session_key = request.session.session_key
    if session_key:
        return Cart.objects.filter(session_key=session_key, user=None).first()
    return None


def remember_order_in_session(request, order_id):
    order_ids = request.session.get(RECENT_ORDER_SESSION_KEY, [])
    order_ids = [value for value in order_ids if value != order_id]
    request.session[RECENT_ORDER_SESSION_KEY] = [order_id, *order_ids][:10]
    request.session.modified = True


def user_can_access_order(request, order):
    if request.user.is_authenticated:
        if request.user.is_staff or order.user_id == request.user.id:
            return True

    return order.id in request.session.get(RECENT_ORDER_SESSION_KEY, [])


def get_authorized_order(request, order_id):
    order = get_object_or_404(
        Order.objects.select_related("user").prefetch_related(
            "items__product__images",
            "items__variant__variant",
            "payments",
        ),
        id=order_id,
    )

    if not user_can_access_order(request, order):
        raise Http404("Order not found.")

    return order


def get_bank_transfer_details():
    return {
        "bank_name": getattr(settings, "BANK_NAME", "").strip(),
        "account_name": getattr(settings, "BANK_ACCOUNT_NAME", "").strip(),
        "account_number": getattr(settings, "BANK_ACCOUNT_NUMBER", "").strip(),
    }


def bank_transfer_is_configured(details=None):
    details = details or get_bank_transfer_details()
    return all(details.values())


def get_latest_payment(order, channel=None, statuses=None):
    payments = order.payments.order_by("-created")
    if channel:
        payments = payments.filter(channel=channel)
    if statuses:
        payments = payments.filter(status__in=statuses)
    return payments.first()


def quantize_amount(value):
    return Decimal(str(value)).quantize(Decimal("0.01"))


def build_checkout_context(request, cart_items):
    enriched_items = []
    total = Decimal("0.00")
    max_delivery_hours = 0

    for item in cart_items:
        if item.variant:
            in_stock = item.variant.stock >= item.quantity
            stock_label = item.variant.variant.name
            variant_name = item.variant.variant.name
        else:
            in_stock = item.product.stock >= item.quantity
            stock_label = item.product.name
            variant_name = ""

        if not in_stock:
            messages.error(request, f"'{stock_label}' does not have enough stock.")
            return None

        total += item.subtotal
        max_delivery_hours = max(max_delivery_hours, item.product.delivery_time_hours or 0)

        enriched_items.append(
            {
                "id": item.id,
                "product": item.product,
                "variant": item.variant,
                "variant_name": variant_name,
                "quantity": item.quantity,
                "price": item.price,
                "subtotal": item.subtotal,
            }
        )

    delivery_datetime = (
        calculate_delivery_datetime(timezone.now(), max_delivery_hours)
        if max_delivery_hours
        else None
    )

    payment_options = (
        ["full_payment", "partial_payment"]
        if total >= Decimal("10000")
        else ["pay_on_delivery", "full_payment"]
    )

    if request.user.is_authenticated:
        customer_defaults = {
            "first_name": request.user.first_name,
            "last_name": request.user.last_name,
            "email": request.user.email,
            "phone": request.user.phone_number,
        }
    else:
        customer_defaults = {
            "first_name": "",
            "last_name": "",
            "email": "",
            "phone": "",
        }

    return {
        "cart_items": enriched_items,
        "total": total,
        "delivery_datetime": delivery_datetime,
        "max_delivery_hours": max_delivery_hours,
        "payment_options": payment_options,
        "customer_defaults": customer_defaults,
    }


def validate_checkout_payload(post_data):
    payload = {
        "first_name": post_data.get("first_name", "").strip(),
        "last_name": post_data.get("last_name", "").strip(),
        "email": post_data.get("email", "").strip(),
        "phone": post_data.get("phone", "").strip(),
        "address": post_data.get("address", "").strip(),
        "city": post_data.get("city", "").strip(),
        "state": post_data.get("state", "").strip(),
    }

    errors = []
    for field_name, value in payload.items():
        if not value:
            errors.append(f"{field_name.replace('_', ' ').title()} is required.")

    if payload["email"]:
        try:
            validate_email(payload["email"])
        except ValidationError:
            errors.append("Enter a valid email address.")

    phone_number = payload["phone"]
    if phone_number and (
        not phone_number.lstrip("+").isdigit()
        or len(phone_number.lstrip("+")) < 10
        or len(phone_number.lstrip("+")) > 15
    ):
        errors.append("Enter a valid phone number between 10 and 15 digits.")

    return payload, errors


def verify_paystack_payment(payment):
    secret_key = getattr(settings, "PAYSTACK_SECRET_KEY", "")
    if not gateway_is_configured(secret_key):
        return False, "Paystack secret key is not configured."

    try:
        response = requests.get(
            f"https://api.paystack.co/transaction/verify/{payment.reference}",
            headers={"Authorization": f"Bearer {secret_key}"},
            timeout=30,
        )
        response.raise_for_status()
        payload = response.json()
        data = payload.get("data") or {}

        if payload.get("status") is not True or data.get("status") != "success":
            return False, "Paystack did not confirm the transaction as successful."
        if data.get("reference") != payment.reference:
            return False, "Paystack returned a different payment reference."
        if data.get("currency") != "NGN":
            return False, "Paystack returned an unexpected currency."

        verified_amount = quantize_amount(Decimal(str(data.get("amount", "0"))) / Decimal("100"))
        if verified_amount != quantize_amount(payment.amount):
            return False, "Paystack returned an unexpected payment amount."

        return True, ""
    except (InvalidOperation, TypeError, ValueError, requests.RequestException):
        return False, "We could not verify your Paystack payment at this time."


def verify_flutterwave_payment(payment, transaction_id):
    secret_key = getattr(settings, "FLUTTERWAVE_SECRET_KEY", "")
    if not gateway_is_configured(secret_key):
        return False, "Flutterwave secret key is not configured."
    if not transaction_id:
        return False, "Flutterwave did not provide a transaction ID."

    try:
        response = requests.get(
            f"https://api.flutterwave.com/v3/transactions/{transaction_id}/verify",
            headers={"Authorization": f"Bearer {secret_key}"},
            timeout=30,
        )
        response.raise_for_status()
        payload = response.json()
        data = payload.get("data") or {}

        if payload.get("status") != "success" or data.get("status") != "successful":
            return False, "Flutterwave did not confirm the transaction as successful."
        if data.get("tx_ref") != payment.reference:
            return False, "Flutterwave returned a different payment reference."
        if data.get("currency") != "NGN":
            return False, "Flutterwave returned an unexpected currency."

        verified_amount = quantize_amount(data.get("amount", "0"))
        if verified_amount != quantize_amount(payment.amount):
            return False, "Flutterwave returned an unexpected payment amount."

        return True, ""
    except (InvalidOperation, TypeError, ValueError, requests.RequestException):
        return False, "We could not verify your Flutterwave payment at this time."


def build_bank_transfer_context(order):
    bank_details = get_bank_transfer_details()
    return {
        "order": order,
        "amount_to_pay": order.get_required_payment_amount(),
        "bank_details": bank_details,
        "bank_transfer_ready": bank_transfer_is_configured(bank_details),
    }


def checkout(request):
    cart = get_user_cart(request)

    if not cart or not cart.items.exists():
        messages.warning(request, "Your cart is empty.")
        return redirect("cart:detail")

    cart_items = cart.items.select_related("product", "variant", "variant__variant").all()
    context = build_checkout_context(request, cart_items)

    if context is None:
        return redirect("cart:detail")

    if request.method == "POST":
        payment_method = request.POST.get("payment_method", "").strip()
        if payment_method not in context["payment_options"]:
            messages.error(request, "Invalid payment option selected.")
            return redirect("orders:checkout")

        order_payload, validation_errors = validate_checkout_payload(request.POST)
        if validation_errors:
            for error in validation_errors:
                messages.error(request, error)
            return redirect("orders:checkout")

        order = Order.objects.create(
            user=request.user if request.user.is_authenticated else None,
            payment_method=payment_method,
            payment_channel="",
            **order_payload,
        )

        for item in context["cart_items"]:
            OrderItem.objects.create(
                order=order,
                product=item["product"],
                variant=item["variant"],
                quantity=item["quantity"],
                price=item["price"],
            )

        order.recalculate()
        remember_order_in_session(request, order.id)
        cart.items.all().delete()

        transaction.on_commit(
            lambda order_id=order.id: dispatch_task(notify_admin_new_order, order_id)
        )
        transaction.on_commit(
            lambda order_id=order.id: dispatch_task(send_order_receipt, order_id)
        )

        if payment_method == "pay_on_delivery":
            messages.success(
                request,
                "Order placed successfully. We will contact you before dispatch.",
            )
            return redirect("orders:order_detail", order_id=order.id)

        return redirect("orders:payment_selection", order_id=order.id)

    return render(request, "orders/checkout.html", context)


def payment_selection(request, order_id):
    order = get_authorized_order(request, order_id)

    if order.paid:
        messages.info(request, "This order has already been paid for.")
        return redirect("orders:order_detail", order_id=order.id)

    if order.payment_method == "pay_on_delivery":
        return redirect("orders:order_detail", order_id=order.id)

    return render(
        request,
        "orders/payment_selection.html",
        {
            "order": order,
            "amount_to_pay": order.get_required_payment_amount(),
        },
    )


def initiate_payment(request, order_id):
    order = get_authorized_order(request, order_id)
    payment_channel = request.POST.get("payment_channel") or request.GET.get("payment_channel")

    if order.paid:
        messages.info(request, "This order has already been paid for.")
        return redirect("orders:order_detail", order_id=order.id)

    if order.payment_method == "pay_on_delivery":
        messages.info(request, "This order will be settled on delivery.")
        return redirect("orders:order_detail", order_id=order.id)

    if payment_channel not in PAYMENT_CHANNELS:
        messages.error(request, "Select a valid payment channel.")
        return redirect("orders:payment_selection", order_id=order.id)

    if payment_channel == "paystack" and not gateway_is_configured(
        getattr(settings, "PAYSTACK_PUBLIC_KEY", ""),
        getattr(settings, "PAYSTACK_SECRET_KEY", ""),
    ):
        messages.error(request, "Paystack is not fully configured yet.")
        return redirect("orders:payment_selection", order_id=order.id)

    if payment_channel == "flutterwave" and not gateway_is_configured(
        getattr(settings, "FLUTTERWAVE_PUBLIC_KEY", ""),
        getattr(settings, "FLUTTERWAVE_SECRET_KEY", ""),
    ):
        messages.error(request, "Flutterwave is not fully configured yet.")
        return redirect("orders:payment_selection", order_id=order.id)

    if payment_channel == "bank_transfer" and not bank_transfer_is_configured():
        messages.error(request, "Bank transfer details are not configured yet.")
        return redirect("orders:payment_selection", order_id=order.id)

    order.payment_channel = payment_channel
    order.save(update_fields=["payment_channel", "updated"])

    Payment.objects.create(
        order=order,
        amount=order.get_required_payment_amount(),
        channel=payment_channel,
        reference=uuid.uuid4().hex,
    )

    if payment_channel == "paystack":
        return redirect("orders:paystack_payment", order_id=order.id)
    if payment_channel == "flutterwave":
        return redirect("orders:flutterwave_payment", order_id=order.id)

    messages.info(request, "Use the bank details below to complete your transfer.")
    return redirect("orders:bank_transfer", order_id=order.id)


def paystack_payment(request, order_id):
    order = get_authorized_order(request, order_id)
    payment = get_latest_payment(order, channel="paystack")
    if payment is None:
        messages.info(request, "Start a Paystack payment attempt first.")
        return redirect("orders:payment_selection", order_id=order.id)

    public_key = getattr(settings, "PAYSTACK_PUBLIC_KEY", "")
    secret_key = getattr(settings, "PAYSTACK_SECRET_KEY", "")
    return render(
        request,
        "orders/paystack_payment.html",
        {
            "order": order,
            "payment": payment,
            "payment_reference": payment.reference,
            "amount_to_pay": order.get_required_payment_amount(),
            "paystack_public_key": public_key,
            "gateway_ready": gateway_is_configured(public_key, secret_key),
        },
    )


def flutterwave_payment(request, order_id):
    order = get_authorized_order(request, order_id)
    payment = get_latest_payment(order, channel="flutterwave")
    if payment is None:
        messages.info(request, "Start a Flutterwave payment attempt first.")
        return redirect("orders:payment_selection", order_id=order.id)

    public_key = getattr(settings, "FLUTTERWAVE_PUBLIC_KEY", "")
    secret_key = getattr(settings, "FLUTTERWAVE_SECRET_KEY", "")
    return render(
        request,
        "orders/flutterwave_payment.html",
        {
            "order": order,
            "payment": payment,
            "payment_reference": payment.reference,
            "amount_to_pay": order.get_required_payment_amount(),
            "flutterwave_public_key": public_key,
            "gateway_ready": gateway_is_configured(public_key, secret_key),
        },
    )


def bank_transfer(request, order_id):
    order = get_authorized_order(request, order_id)
    context = build_bank_transfer_context(order)

    if not context["bank_transfer_ready"]:
        messages.error(request, "Bank transfer details are not configured yet.")
        return redirect("orders:payment_selection", order_id=order.id)

    if request.method == "POST":
        latest_payment = get_latest_payment(
            order,
            channel="bank_transfer",
            statuses=["pending", "failed"],
        )
        if latest_payment is None:
            Payment.objects.create(
                order=order,
                amount=order.get_required_payment_amount(),
                channel="bank_transfer",
                reference=uuid.uuid4().hex,
            )

        order.payment_channel = "bank_transfer"
        order.status = "awaiting_payment"
        order.save(update_fields=["payment_channel", "status", "updated"])

        messages.success(request, "Transfer marked as submitted. We will confirm it shortly.")
        return redirect("orders:order_detail", order_id=order.id)

    return render(request, "orders/bank_transfer.html", context)


def verify_payment(request, order_id, payment_channel):
    if payment_channel not in ONLINE_PAYMENT_CHANNELS:
        raise Http404("Payment channel not found.")

    order = get_authorized_order(request, order_id)
    payment_reference = request.GET.get("reference") or request.GET.get("tx_ref")
    if not payment_reference:
        messages.error(request, "We could not identify the payment reference to verify.")
        return redirect("orders:payment_selection", order_id=order.id)

    payment = order.payments.filter(
        channel=payment_channel,
        reference=payment_reference,
    ).order_by("-created").first()
    if payment is None:
        messages.error(request, "We could not match this payment attempt to your order.")
        return redirect("orders:payment_selection", order_id=order.id)

    if payment.status == "successful":
        return redirect("orders:payment_success", order_id=order.id)

    if payment_channel == "paystack":
        verified, error_message = verify_paystack_payment(payment)
    else:
        verified, error_message = verify_flutterwave_payment(
            payment,
            request.GET.get("transaction_id"),
        )

    if not verified:
        if payment.status == "pending":
            payment.status = "failed"
            payment.save(update_fields=["status"])
        messages.error(request, error_message or "We could not verify your payment.")
        return redirect("orders:payment_failed", order_id=order.id)

    payment.status = "successful"
    payment.save(update_fields=["status"])
    messages.success(request, "Payment successful. Your order is now being processed.")
    return redirect("orders:payment_success", order_id=order.id)


def payment_success(request, order_id):
    order = get_authorized_order(request, order_id)
    return render(request, "orders/payment_success.html", {"order": order})


def payment_failed(request, order_id):
    order = get_authorized_order(request, order_id)
    return render(request, "orders/payment_failed.html", {"order": order})


def payment_pending(request, order_id):
    order = get_authorized_order(request, order_id)
    return render(request, "orders/bank_transfer.html", build_bank_transfer_context(order))


@login_required
def user_orders(request):
    orders = request.user.orders.prefetch_related("items__product", "items__variant__variant").all()
    return render(request, "orders/user_orders.html", {"orders": orders})


def order_detail(request, order_id):
    order = get_authorized_order(request, order_id)
    return render(request, "orders/order_detail.html", {"order": order})
