from cart.models import Cart, CartItem


def merge_session_cart_to_db(request, guest_session_key=None):
    """
    Merge the guest cart tied to the pre-login session key into the
    authenticated user's cart.
    """
    if not getattr(request.user, "is_authenticated", False):
        return

    guest_session_key = guest_session_key or request.session.session_key

    if not guest_session_key:
        request.session.pop("cart", None)
        return

    guest_cart = (
        Cart.objects.filter(user=None, session_key=guest_session_key)
        .prefetch_related("items__product", "items__variant")
        .first()
    )

    if guest_cart is None:
        request.session.pop("cart", None)
        request.session.modified = True
        return

    user_cart, _ = Cart.objects.get_or_create(
        user=request.user,
        defaults={"session_key": None},
    )

    for guest_item in guest_cart.items.select_related("product", "variant"):
        cart_item, created = CartItem.objects.get_or_create(
            cart=user_cart,
            variant=guest_item.variant,
            defaults={
                "product": guest_item.product,
                "quantity": guest_item.quantity,
            },
        )

        if not created:
            cart_item.quantity += guest_item.quantity
            if cart_item.product_id != guest_item.product_id:
                cart_item.product = guest_item.product
            cart_item.save(update_fields=["quantity", "product"])

    guest_cart.delete()
    request.session.pop("cart", None)
    request.session.modified = True


def load_db_cart_to_session(request):
    """
    Clear leftover legacy session cart data. The current cart implementation
    reads directly from the database cart keyed by user/session.
    """
    if "cart" in request.session:
        del request.session["cart"]
        request.session.modified = True
