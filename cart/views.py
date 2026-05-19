import json

from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from store.models import Product, ProductVariant

from .models import Cart, CartItem


def get_or_create_cart(request):
    if request.user.is_authenticated:
        cart, _ = Cart.objects.get_or_create(user=request.user, session_key=None)
    else:
        if not request.session.session_key:
            request.session.create()
        session_key = request.session.session_key
        cart, _ = Cart.objects.get_or_create(session_key=session_key, user=None)
    return cart


def get_cart_total_items(cart):
    return sum(item.quantity for item in cart.items.all())


def get_cart_total_price(cart):
    return sum(item.subtotal for item in cart.items.all())


@require_POST
def add_to_cart(request):
    try:
        data = json.loads(request.body)
        product_id = data.get("product_id")
        variant_id = data.get("variant_id")
        quantity = int(data.get("quantity", 1))
    except (json.JSONDecodeError, ValueError, TypeError):
        return JsonResponse({"success": False, "error": "Invalid request data."}, status=400)

    if not product_id or not variant_id:
        return JsonResponse(
            {"success": False, "error": "product_id and variant_id are required."},
            status=400,
        )
    if quantity < 1:
        return JsonResponse(
            {"success": False, "error": "Quantity must be at least 1."},
            status=400,
        )

    product = get_object_or_404(Product, id=product_id)
    variant = get_object_or_404(ProductVariant, id=variant_id, product=product)
    if quantity > variant.stock:
        return JsonResponse(
            {
                "success": False,
                "error": f"Only {variant.stock} unit(s) of this item are currently available.",
            },
            status=400,
        )

    cart = get_or_create_cart(request)

    cart_item, created = CartItem.objects.get_or_create(
        cart=cart,
        variant=variant,
        defaults={
            "product": product,
            "quantity": quantity,
        },
    )

    if not created:
        if cart_item.quantity + quantity > variant.stock:
            return JsonResponse(
                {
                    "success": False,
                    "error": f"Only {variant.stock} unit(s) of this item are currently available.",
                },
                status=400,
            )
        cart_item.quantity += quantity
        cart_item.save()

    return JsonResponse(
        {
            "success": True,
            "total_items": get_cart_total_items(cart),
            "message": f'"{product.name} - {variant.variant.name}" added to cart!',
        }
    )


@require_POST
def update_cart_item(request, item_id):
    try:
        data = json.loads(request.body)
        quantity = int(data.get("quantity", 1))
    except (json.JSONDecodeError, ValueError, TypeError):
        return JsonResponse({"success": False, "error": "Invalid data."}, status=400)

    cart = get_or_create_cart(request)
    cart_item = get_object_or_404(CartItem, id=item_id, cart=cart)

    if quantity < 1:
        cart_item.delete()
        item_subtotal = 0
    else:
        if quantity > cart_item.variant.stock:
            return JsonResponse(
                {
                    "success": False,
                    "error": f"Only {cart_item.variant.stock} unit(s) of this item are currently available.",
                },
                status=400,
            )
        cart_item.quantity = quantity
        cart_item.save()
        item_subtotal = float(cart_item.subtotal)

    total_price = get_cart_total_price(cart)
    total_items = get_cart_total_items(cart)

    return JsonResponse(
        {
            "success": True,
            "total_items": total_items,
            "total_price": float(total_price),
            "item_subtotal": item_subtotal,
            "cart_empty": total_items == 0,
        }
    )


@require_POST
def remove_from_cart(request, item_id):
    cart = get_or_create_cart(request)
    cart_item = get_object_or_404(CartItem, id=item_id, cart=cart)
    cart_item.delete()

    total_items = get_cart_total_items(cart)
    total_price = get_cart_total_price(cart)

    return JsonResponse(
        {
            "success": True,
            "total_items": total_items,
            "total_price": float(total_price),
            "cart_empty": total_items == 0,
        }
    )


def cart_detail(request):
    cart = get_or_create_cart(request)
    cart_items = cart.items.select_related("product", "variant", "variant__variant").prefetch_related("product__images").all()

    delivery_times = [
        item.product.delivery_time_hours
        for item in cart_items
        if hasattr(item.product, "delivery_time_hours") and item.product.delivery_time_hours
    ]
    max_delivery_time = f"{max(delivery_times)} hours" if delivery_times else "Calculated at checkout"

    return render(
        request,
        "cart/detail.html",
        {
            "cart": cart,
            "cart_items": cart_items,
            "total_items": get_cart_total_items(cart),
            "total_price": get_cart_total_price(cart),
            "max_delivery_time": max_delivery_time,
        },
    )


@require_POST
def clear_cart(request):
    cart = get_or_create_cart(request)
    cart.items.all().delete()
    return redirect("cart:detail")
