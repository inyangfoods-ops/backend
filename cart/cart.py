from decimal import Decimal
from django.conf import settings
from django.core.cache import cache
from store.models import Product


class Cart:
    def __init__(self, request):
        self.session = request.session
        self.user = request.user if request.user.is_authenticated else None
        self.cart_key = settings.CART_SESSION_ID

        self.cart = self._load_cart()

    # =========================
    # LOAD CART (CACHE + SESSION)
    # =========================
    def _load_cart(self):
        if self.user:
            cache_key = f"cart_{self.user.id}"
            cart = cache.get(cache_key)

            if cart is None:
                cart = self.session.get(self.cart_key, {})
                cache.set(cache_key, cart, timeout=60 * 60)  # 1 hour

        else:
            cart = self.session.get(self.cart_key, {})

        return cart

    # =========================
    # SAVE CART
    # =========================
    def save(self):
        # Save to session
        self.session[self.cart_key] = self.cart
        self.session.modified = True

        # Save to Redis cache
        if self.user:
            cache_key = f"cart_{self.user.id}"
            cache.set(cache_key, self.cart, timeout=60 * 60)

    # =========================
    # ADD PRODUCT
    # =========================
    def add(self, product, quantity=1, update_quantity=False):
        product_id = str(product.id)

        if product_id not in self.cart:
            self.cart[product_id] = {
                'quantity': 0,
                'price': str(product.price)
            }

        if update_quantity:
            self.cart[product_id]['quantity'] = quantity
        else:
            self.cart[product_id]['quantity'] += quantity

        self.save()

    # =========================
    # REMOVE PRODUCT
    # =========================
    def remove(self, product):
        product_id = str(product.id)

        if product_id in self.cart:
            del self.cart[product_id]
            self.save()

    # =========================
    # ITERATE CART ITEMS
    # =========================
    def __iter__(self):
        product_ids = self.cart.keys()
        products = Product.objects.filter(id__in=product_ids)

        cart = self.cart.copy()

        for product in products:
            cart[str(product.id)]['product'] = product

        for item in cart.values():
            item['price'] = Decimal(item['price'])
            item['total_price'] = item['price'] * item['quantity']
            yield item

    # =========================
    # TOTAL ITEMS
    # =========================
    def __len__(self):
        return sum(item['quantity'] for item in self.cart.values())

    # =========================
    # TOTAL PRICE
    # =========================
    def get_total_price(self):
        return sum(
            Decimal(item['price']) * item['quantity']
            for item in self.cart.values()
        )

    # =========================
    # CLEAR CART
    # =========================
    def clear(self):
        if self.user:
            cache.delete(f"cart_{self.user.id}")

        if self.cart_key in self.session:
            del self.session[self.cart_key]

        self.session.modified = True