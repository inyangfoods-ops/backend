from django.core.cache import cache

from cart.models import CartItem
from store.models import Category, Product


def get_cached_categories():
    categories = cache.get("all_categories")
    if not categories:
        categories = list(Category.objects.values())
        cache.set("all_categories", categories, timeout=60 * 60)
    return categories


def get_featured_products():
    products = cache.get("featured_products")
    if not products:
        products = list(Product.objects.filter(available=True, is_top_seller=True).values())
        cache.set("featured_products", products, timeout=60 * 20)
    return products


def get_cart_count(user_id):
    cache_key = f"cart_count_{user_id}"
    count = cache.get(cache_key)
    if count is None:
        count = CartItem.objects.filter(cart__user_id=user_id).count()
        cache.set(cache_key, count, timeout=60 * 5)
    return count
