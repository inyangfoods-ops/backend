from django.contrib import messages
from django.conf import settings
from django.core.mail import EmailMessage
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404, redirect, render

from store.models import Product, ProductVariant

from .models import BlogCategory, BlogPost


ACTIVE_VARIANTS = Prefetch(
    "variants",
    queryset=ProductVariant.objects.filter(is_active=True).select_related("variant"),
)


def home(request):
    top_sellers = (
        Product.objects.filter(available=True, is_top_seller=True)
        .select_related("category")
        .prefetch_related("images", ACTIVE_VARIANTS)[:8]
    )

    return render(request, "pages/home.html", {"top_sellers": top_sellers})


def blog(request):
    category_slug = request.GET.get("category")
    posts = BlogPost.objects.select_related("category", "author").filter(is_published=True)

    if category_slug:
        posts = posts.filter(category__slug=category_slug)

    featured_post = posts.filter(is_featured=True).first() or posts.first()
    if featured_post:
        posts = posts.exclude(id=featured_post.id)

    categories = BlogCategory.objects.all()
    return render(
        request,
        "pages/blog.html",
        {
            "posts": posts,
            "featured_post": featured_post,
            "categories": categories,
        },
    )


def blog_detail(request, slug):
    related_products_prefetch = Prefetch(
        "related_products",
        queryset=Product.objects.filter(available=True)
        .select_related("category")
        .prefetch_related("images", ACTIVE_VARIANTS),
    )

    post = get_object_or_404(
        BlogPost.objects.select_related("category", "author").prefetch_related(related_products_prefetch),
        slug=slug,
        is_published=True,
    )
    related_products = post.related_products.all()

    if not related_products.exists() and post.category:
        related_products = Product.objects.filter(
            category__name__icontains=post.category.name,
            available=True,
        ).select_related("category").prefetch_related("images", ACTIVE_VARIANTS)[:4]

    related_posts = BlogPost.objects.filter(category=post.category, is_published=True).exclude(id=post.id)[:3]

    return render(
        request,
        "pages/blog_detail.html",
        {
            "post": post,
            "related_posts": related_posts,
            "related_products": related_products,
        },
    )


def about(request):
    return render(request, "pages/about.html")


def contact(request):
    contact_context = {
        "contact_email": settings.CONTACT_EMAIL,
        "contact_phone": settings.CONTACT_PHONE,
        "contact_address": settings.CONTACT_ADDRESS,
    }

    if request.method == "POST":
        name = request.POST.get("name", "").strip()
        email = request.POST.get("email", "").strip()
        message = request.POST.get("message", "").strip()

        if not name or not email or not message:
            messages.error(request, "Please complete every field before sending your message.")
        else:
            email_message = EmailMessage(
                subject=f"New EtteFoods contact message from {name}",
                body=(
                    f"Name: {name}\n"
                    f"Email: {email}\n\n"
                    f"Message:\n{message}"
                ),
                from_email=settings.DEFAULT_FROM_EMAIL,
                to=[settings.CONTACT_EMAIL],
                reply_to=[email],
            )
            try:
                email_message.send(fail_silently=False)
            except Exception:
                messages.error(request, "We could not send your message right now. Please email us directly.")
            else:
                messages.success(request, "Thanks for reaching out. We will get back to you shortly.")
                return redirect("pages:contact")

    return render(request, "pages/contact.html", contact_context)


def gallery(request):
    products = (
        Product.objects.filter(available=True)
        .select_related("category")
        .prefetch_related("images", ACTIVE_VARIANTS)[:12]
    )
    return render(request, "pages/gallery.html", {"products": products})


def press(request):
    return render(request, "pages/press.html")


def careers(request):
    if request.method == "POST":
        required_fields = [
            request.POST.get("first_name", "").strip(),
            request.POST.get("last_name", "").strip(),
            request.POST.get("email", "").strip(),
            request.POST.get("phone", "").strip(),
            request.POST.get("role", "").strip(),
        ]

        if not all(required_fields):
            messages.error(request, "Please complete the required fields before submitting your application.")
        else:
            messages.success(
                request,
                "Application received. Our team will review it and follow up through the contact details you provided.",
            )
            return redirect("pages:careers")

    return render(request, "pages/careers.html")


def return_policy(request):
    return render(request, "pages/return_policy.html")


def terms(request):
    return render(request, "pages/terms.html")


def help(request):
    return render(request, "pages/help.html")


def privacy(request):
    return render(request, "pages/privacy.html")


def shipping(request):
    return render(request, "pages/shipping.html")
