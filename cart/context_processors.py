from .models import Cart

def cart_count(request):
    try:
        if request.user.is_authenticated:
            cart = Cart.objects.filter(user=request.user, session_key=None).first()
        else:
            session_key = request.session.session_key
            cart = Cart.objects.filter(session_key=session_key, user=None).first() if session_key else None

        count = sum(item.quantity for item in cart.items.all()) if cart else 0
    except Exception:
        count = 0

    return {'cart_count': count}