from django.core.cache import cache
from django.db.models import Max, Prefetch, Q, Sum
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render

from orders.models import Order
from pages.models import BlogPost

from .models import Category, Product, ProductVariant


CACHE_SHORT = 60 * 5
CACHE_MEDIUM = 60 * 15
CACHE_LONG = 60 * 60
CACHE_VARIANT = 60 * 30
RECIPE_RECOMMENDATION_LIMIT = 2

ACTIVE_VARIANTS_PREFETCH = Prefetch(
    "variants",
    queryset=ProductVariant.objects.filter(is_active=True).select_related("variant"),
)
RECIPE_PRODUCTS_PREFETCH = Prefetch(
    "related_products",
    queryset=Product.objects.filter(available=True)
    .select_related("category")
    .prefetch_related("images", ACTIVE_VARIANTS_PREFETCH),
)
ACTIVE_ORDER_STATUSES = [status for status, _label in Order.STATUS_CHOICES if status != "cancelled"]


def store_home(request):
    cache_key = "store_home_categories"
    categories = cache.get(cache_key)

    if not categories:
        categories = list(
            Category.objects.prefetch_related(
                Prefetch(
                    "products",
                    queryset=Product.objects.filter(available=True)
                    .select_related("category")
                    .prefetch_related("images", ACTIVE_VARIANTS_PREFETCH),
                )
            )
        )
        cache.set(cache_key, categories, CACHE_LONG)

    return render(request, "store/home.html", {"categories": categories})


def get_product_detail_base_context(slug):
    cache_key = f"product_detail_base_{slug}"
    context = cache.get(cache_key)

    if context:
        return context

    product = get_object_or_404(
        Product.objects.select_related("category").prefetch_related(
            "images",
            ACTIVE_VARIANTS_PREFETCH,
        ),
        slug=slug,
        available=True,
    )

    variants = list(product.variants.all())
    default_variant = next((variant for variant in variants if variant.is_default), None)
    if default_variant is None and variants:
        default_variant = variants[0]

    context = {
        "product": product,
        "variants": variants,
        "default_variant": default_variant,
    }
    cache.set(cache_key, context, CACHE_MEDIUM)
    return context


def build_recommendation_card(product, slot, badge, title, description, recipe_post=None):
    return {
        "product": product,
        "slot": slot,
        "badge": badge,
        "title": title,
        "description": description,
        "recipe_post": recipe_post,
    }


def append_recommendation(cards, seen_ids, product, slot, badge, title, description, recipe_post=None):
    if not product or product.id in seen_ids:
        return False

    cards.append(
        build_recommendation_card(
            product=product,
            slot=slot,
            badge=badge,
            title=title,
            description=description,
            recipe_post=recipe_post,
        )
    )
    seen_ids.add(product.id)
    return True


def get_repeat_order_candidate(request, current_product, excluded_ids):
    personal_choice = None
    if request.user.is_authenticated:
        personal_choice = (
            Product.objects.filter(
                available=True,
                orderitem__order__user=request.user,
                orderitem__order__status__in=ACTIVE_ORDER_STATUSES,
            )
            .exclude(id__in=excluded_ids)
            .annotate(
                total_quantity=Sum("orderitem__quantity"),
                last_ordered=Max("orderitem__order__created"),
            )
            .order_by("-total_quantity", "-last_ordered", "name")
            .first()
        )
        if personal_choice:
            return personal_choice, True

    popular_choice = (
        Product.objects.filter(
            available=True,
            orderitem__order__status__in=ACTIVE_ORDER_STATUSES,
        )
        .exclude(id__in=excluded_ids)
        .annotate(
            total_quantity=Sum("orderitem__quantity"),
            last_ordered=Max("orderitem__order__created"),
        )
        .filter(total_quantity__gt=0)
        .order_by("-total_quantity", "-last_ordered", "-is_top_seller", "name")
        .first()
    )
    if popular_choice:
        return popular_choice, False

    fallback_choice = (
        Product.objects.filter(available=True)
        .exclude(id__in=excluded_ids)
        .order_by("-is_top_seller", "-featured", "name")
        .first()
    )
    return fallback_choice, False


def get_same_category_candidate(current_product, excluded_ids):
    return (
        Product.objects.filter(category=current_product.category, available=True)
        .exclude(id__in=excluded_ids)
        .order_by("-featured", "-is_top_seller", "-created")
        .first()
    )


def get_recipe_posts(current_product):
    querysets = [
        BlogPost.objects.filter(is_published=True, related_products=current_product),
        BlogPost.objects.filter(is_published=True, related_products__category=current_product.category),
        BlogPost.objects.filter(
            is_published=True,
        ).filter(
            Q(category__name__icontains="recipe")
            | Q(title__icontains="recipe")
            | Q(excerpt__icontains="recipe")
            | Q(content__icontains=current_product.name)
            | Q(content__icontains=current_product.category.name)
        ),
    ]

    posts = []
    seen_post_ids = set()
    for queryset in querysets:
        for post in (
            queryset.select_related("category", "author")
            .prefetch_related(RECIPE_PRODUCTS_PREFETCH)
            .distinct()
            .order_by("-is_featured", "-published_at", "-created")
        ):
            if post.id in seen_post_ids:
                continue
            posts.append(post)
            seen_post_ids.add(post.id)

    return posts


def get_recipe_recommendations(current_product, seen_ids):
    cards = []
    recipe_posts = get_recipe_posts(current_product)

    # Prefer spreading suggestions across different recipes first.
    for post in recipe_posts:
        for related_product in post.related_products.all():
            if related_product.id in seen_ids or related_product.id == current_product.id:
                continue
            if append_recommendation(
                cards,
                seen_ids,
                related_product,
                slot="recipe_ingredient",
                badge="Recipe ingredient",
                title="Cook it with this recipe pairing",
                description="Suggested from our recipe journal to help complete a practical meal basket.",
                recipe_post=post,
            ):
                break
        if len(cards) >= RECIPE_RECOMMENDATION_LIMIT:
            return cards

    # If recipe data is thin, take extra ingredients from the same recipes.
    for post in recipe_posts:
        for related_product in post.related_products.all():
            if related_product.id in seen_ids or related_product.id == current_product.id:
                continue
            append_recommendation(
                cards,
                seen_ids,
                related_product,
                slot="recipe_ingredient",
                badge="Recipe ingredient",
                title="Cook it with this recipe pairing",
                description="Suggested from our recipe journal to help complete a practical meal basket.",
                recipe_post=post,
            )
            if len(cards) >= RECIPE_RECOMMENDATION_LIMIT:
                return cards

    return cards


def get_fallback_recommendations(current_product, seen_ids, limit):
    cards = []
    fallback_products = (
        Product.objects.filter(available=True)
        .exclude(id__in=seen_ids | {current_product.id})
        .order_by("-is_top_seller", "-featured", "-created")[:limit]
    )

    for product in fallback_products:
        append_recommendation(
            cards,
            seen_ids,
            product,
            slot="store_pick",
            badge="EtteFoods pick",
            title="Add another staple to the basket",
            description="A strong-selling product that pairs well with busy shopping runs.",
        )

    return cards


def build_product_recommendations(request, current_product):
    cards = []
    seen_ids = {current_product.id}

    repeat_product, is_personal = get_repeat_order_candidate(request, current_product, seen_ids)
    if repeat_product:
        append_recommendation(
            cards,
            seen_ids,
            repeat_product,
            slot="repeat_order",
            badge="Your repeat order" if is_personal else "Popular reorder",
            title="Bring back a product that already converts",
            description=(
                "You have ordered this before, so it is a strong reorder prompt while the customer is ready to buy."
                if is_personal
                else "A frequently reordered product that helps turn this page into a fuller basket."
            ),
        )

    same_category_product = get_same_category_candidate(current_product, seen_ids)
    if same_category_product:
        append_recommendation(
            cards,
            seen_ids,
            same_category_product,
            slot="same_category",
            badge=f"More from {current_product.category.name}",
            title="Keep the customer inside the same aisle",
            description="A same-category option gives shoppers an easy next add-on without changing shopping intent.",
        )

    cards.extend(get_recipe_recommendations(current_product, seen_ids))

    if len(cards) < 4:
        cards.extend(get_fallback_recommendations(current_product, seen_ids, 4 - len(cards)))

    return cards[:4]


def category_products(request, slug):
    cache_key = f"category_products_{slug}"
    data = cache.get(cache_key)

    if not data:
        category = get_object_or_404(Category, slug=slug)
        products = list(
            Product.objects.filter(category=category, available=True)
            .select_related("category")
            .prefetch_related("images", ACTIVE_VARIANTS_PREFETCH)
        )
        data = {"category": category, "products": products}
        cache.set(cache_key, data, CACHE_MEDIUM)

    return render(request, "store/category_products.html", data)


def product_detail(request, slug):
    base_context = get_product_detail_base_context(slug)
    context = {
        **base_context,
        "recommendation_cards": build_product_recommendations(request, base_context["product"]),
    }
    return render(request, "store/product_detail.html", context)


def search(request):
    query = request.GET.get("q", "").strip()
    products = Product.objects.none()

    if query:
        cache_key = f"search_{query.lower().replace(' ', '_')}"
        products = cache.get(cache_key)

        if products is None:
            products = list(
                Product.objects.filter(
                    Q(name__icontains=query) | Q(description__icontains=query),
                    available=True,
                )
                .select_related("category")
                .prefetch_related("images", ACTIVE_VARIANTS_PREFETCH)
            )
            cache.set(cache_key, products, CACHE_SHORT)

    return render(request, "store/search.html", {"products": products, "query": query})


def ajax_search(request):
    query = request.GET.get("q", "").strip()
    data = []

    if query:
        cache_key = f"ajax_search_{query.lower().replace(' ', '_')}"
        data = cache.get(cache_key)

        if data is None:
            results = (
                Product.objects.filter(
                    Q(name__icontains=query) | Q(description__icontains=query),
                    available=True,
                )
                .prefetch_related("images")[:10]
            )

            data = [
                {
                    "name": product.name,
                    "price": str(product.active_price),
                    "compare_at_price": str(product.compare_at_price or ""),
                    "image": product.get_main_image(),
                    "url": product.get_absolute_url(),
                    "slug": product.slug,
                    "delivery_time_hours": product.delivery_time_hours,
                }
                for product in results
            ]
            cache.set(cache_key, data, CACHE_SHORT)

    return JsonResponse({"products": data})


def variant_detail(request, product_id, variant_id):
    cache_key = f"variant_{product_id}_{variant_id}"
    data = cache.get(cache_key)

    if not data:
        variant = get_object_or_404(
            ProductVariant.objects.select_related("product", "variant"),
            id=variant_id,
            product_id=product_id,
            is_active=True,
        )

        data = {
            "variant_name": variant.variant.name,
            "price": str(variant.active_price),
            "image": variant.image.url if variant.image else variant.product.get_main_image(),
            "stock": variant.stock,
            "delivery_time_hours": variant.product.delivery_time_hours,
        }
        cache.set(cache_key, data, CACHE_VARIANT)

    return JsonResponse(data)


def invalidate_product_cache(slug):
    cache.delete(f"product_detail_{slug}")
    cache.delete(f"product_detail_base_{slug}")
    cache.delete("store_home_categories")


def invalidate_category_cache(slug):
    cache.delete(f"category_products_{slug}")
    cache.delete("store_home_categories")
