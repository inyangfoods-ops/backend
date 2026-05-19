from django.urls import path

from . import views

app_name = "orders"

urlpatterns = [
    path("checkout/", views.checkout, name="checkout"),
    path("payment/<int:order_id>/", views.payment_selection, name="payment_selection"),
    path("payment/<int:order_id>/initiate/", views.initiate_payment, name="initiate_payment"),
    path("payment/<int:order_id>/paystack/", views.paystack_payment, name="paystack_payment"),
    path("payment/<int:order_id>/flutterwave/", views.flutterwave_payment, name="flutterwave_payment"),
    path("payment/<int:order_id>/bank/", views.bank_transfer, name="bank_transfer"),
    path(
        "payment/<int:order_id>/verify/<str:payment_channel>/",
        views.verify_payment,
        name="verify_payment",
    ),
    path("payment/<int:order_id>/success/", views.payment_success, name="payment_success"),
    path("payment/<int:order_id>/failed/", views.payment_failed, name="payment_failed"),
    path("payment/<int:order_id>/pending/", views.payment_pending, name="payment_pending"),
    path("", views.user_orders, name="user_orders"),
    path("<int:order_id>/", views.order_detail, name="order_detail"),
]
