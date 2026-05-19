from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, F, Q, Sum, Value
from django.db.models.functions import Coalesce
from django.http import HttpResponseRedirect
from django.shortcuts import redirect
from django.urls import reverse, reverse_lazy
from django.views.generic import CreateView, DeleteView, DetailView, ListView, TemplateView, UpdateView

from accounts.models import CustomerUser
from orders.models import Order, OrderItem
from pages.models import BlogPost
from store.models import Category, Product, ProductVariant

from .analytics import DATE_RANGE_OPTIONS, get_dashboard_payload, get_date_range_key
from .forms import (
    BlogPostForm,
    CategoryForm,
    CouponForm,
    DashboardSettingForm,
    InventoryMovementForm,
    OrderStatusForm,
    ProductForm,
    ProductImageFormSet,
    ProductVariantFormSet,
    ReviewForm,
    UserProfileForm,
)
from .models import Coupon, DashboardSetting, InventoryMovement, Review
from .navigation import NAVIGATION_ITEMS


class DashboardAccessMixin(LoginRequiredMixin, UserPassesTestMixin):
    login_url = "accounts:login"
    active_nav = "overview"
    page_title = ""
    page_description = ""
    permission_required = None

    def test_func(self):
        user = self.request.user
        if not user.is_authenticated or not user.is_staff:
            return False

        permissions = self.permission_required
        if not permissions:
            return True
        if isinstance(permissions, str):
            permissions = (permissions,)
        return user.is_superuser or user.has_perms(permissions)

    def handle_no_permission(self):
        messages.error(self.request, "You do not have permission to access that area.")
        if not self.request.user.is_authenticated:
            return super().handle_no_permission()
        return redirect("store:store_home")

    def get_date_range_key(self):
        return get_date_range_key(self.request.GET.get("date_range"))

    def build_notifications(self):
        pending = Order.objects.filter(status__in=["pending", "awaiting_payment", "paid"]).count()
        low_stock = Product.objects.filter(stock__lte=F("reorder_level")).count()
        return [
            {"label": "Pending fulfilment", "value": pending, "tone": "warning", "icon": "clock"},
            {"label": "Low stock alerts", "value": low_stock, "tone": "danger", "icon": "alert-triangle"},
        ]

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        notifications = self.build_notifications()
        context.update(
            {
                "dashboard_nav_items": NAVIGATION_ITEMS,
                "dashboard_active_nav": self.active_nav,
                "dashboard_page_title": self.page_title,
                "dashboard_page_description": self.page_description,
                "dashboard_date_range": self.get_date_range_key(),
                "dashboard_range_options": DATE_RANGE_OPTIONS,
                "dashboard_notifications": notifications,
                "dashboard_total_alerts": sum(item["value"] for item in notifications),
            }
        )
        return context


class SearchableListView(DashboardAccessMixin, ListView):
    paginate_by = 10
    search_fields = ()
    order_field = "-id"
    search_query_param = "q"

    def get_search_query(self):
        return self.request.GET.get(self.search_query_param, "").strip()

    def get_ordering(self):
        return self.request.GET.get("sort", self.order_field)

    def get_queryset(self):
        queryset = super().get_queryset()
        query = self.get_search_query()
        if query and self.search_fields:
            search = Q()
            for field in self.search_fields:
                search |= Q(**{f"{field}__icontains": query})
            queryset = queryset.filter(search)
        return queryset.order_by(self.get_ordering())

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["search_query"] = self.get_search_query()
        context["sort_value"] = self.get_ordering()
        return context


def normalize_product_assets(product):
    variants = list(product.variants.filter(is_active=True).order_by("-is_default", "sort_order", "id"))
    if variants:
        primary_variant = next((variant for variant in variants if variant.is_default), variants[0])
        product.variants.exclude(pk=primary_variant.pk).update(is_default=False)
        if not primary_variant.is_default:
            primary_variant.is_default = True
            primary_variant.save(update_fields=["is_default"])

    images = list(product.images.order_by("-is_primary", "sort_order", "id"))
    if images:
        primary_image = next((image for image in images if image.is_primary), images[0])
        product.images.exclude(pk=primary_image.pk).update(is_primary=False)
        if not primary_image.is_primary:
            primary_image.is_primary = True
            primary_image.save(update_fields=["is_primary"])


class DashboardHomeView(DashboardAccessMixin, TemplateView):
    template_name = "dashboard/overview.html"
    active_nav = "overview"
    page_title = "Operational Dashboard"
    page_description = "Live commerce performance, fulfilment momentum, and inventory risk in one premium command center."

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(get_dashboard_payload(self.get_date_range_key()))
        context["recent_orders"] = (
            Order.objects.select_related("user").prefetch_related("items__product").order_by("-created")[:8]
        )
        context["low_stock_products"] = Product.objects.filter(stock__lte=F("reorder_level")).order_by("stock")[:6]
        context["inventory_movements"] = InventoryMovement.objects.select_related("product", "variant", "created_by")[:8]
        return context


class ProductListView(SearchableListView):
    template_name = "dashboard/products/list.html"
    model = Product
    active_nav = "products"
    page_title = "Products"
    page_description = "Manage catalog pricing, SKU health, availability, and merchandising."
    search_fields = ("name", "sku", "description", "category__name")
    order_field = "-updated"

    def get_queryset(self):
        queryset = super().get_queryset().select_related("category").prefetch_related("variants", "images")
        category = self.request.GET.get("category")
        status = self.request.GET.get("status")
        if category:
            queryset = queryset.filter(category__slug=category)
        if status:
            queryset = queryset.filter(status=status)
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["category_filter"] = self.request.GET.get("category", "")
        context["status_filter"] = self.request.GET.get("status", "")
        context["categories"] = Category.objects.all()
        context["status_choices"] = Product.Status.choices
        return context


class ProductFormMixin(DashboardAccessMixin):
    model = Product
    form_class = ProductForm
    success_url = reverse_lazy("dashboard:product_list")
    permission_required = "store.change_product"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        if self.request.POST:
            context["variant_formset"] = ProductVariantFormSet(
                self.request.POST,
                self.request.FILES,
                instance=self.object,
                prefix="variants",
            )
            context["gallery_formset"] = ProductImageFormSet(
                self.request.POST,
                self.request.FILES,
                instance=self.object,
                prefix="gallery",
            )
        else:
            context["variant_formset"] = ProductVariantFormSet(instance=self.object, prefix="variants")
            context["gallery_formset"] = ProductImageFormSet(instance=self.object, prefix="gallery")
        return context

    def form_valid(self, form):
        context = self.get_context_data()
        variant_formset = context["variant_formset"]
        gallery_formset = context["gallery_formset"]

        if not variant_formset.is_valid() or not gallery_formset.is_valid():
            return self.form_invalid(form)

        with transaction.atomic():
            self.object = form.save()
            variant_formset.instance = self.object
            gallery_formset.instance = self.object
            variant_formset.save()
            gallery_formset.save()
            normalize_product_assets(self.object)

        messages.success(self.request, f"Product '{self.object.name}' saved successfully.")
        return HttpResponseRedirect(self.get_success_url())


class ProductCreateView(ProductFormMixin, CreateView):
    template_name = "dashboard/products/form.html"
    active_nav = "products"
    page_title = "Add Product"
    page_description = "Create a richly merchandised product with images, variants, pricing, and stock controls."
    permission_required = "store.add_product"


class ProductUpdateView(ProductFormMixin, UpdateView):
    template_name = "dashboard/products/form.html"
    active_nav = "products"
    page_title = "Edit Product"
    page_description = "Refine merchandising, inventory controls, and variant detail from a single workspace."


class ProductDeleteView(DashboardAccessMixin, DeleteView):
    template_name = "dashboard/products/confirm_delete.html"
    model = Product
    success_url = reverse_lazy("dashboard:product_list")
    active_nav = "products"
    page_title = "Delete Product"
    page_description = "Confirm removal of this catalog entry."
    permission_required = "store.delete_product"

    def delete(self, request, *args, **kwargs):
        messages.success(request, "Product deleted successfully.")
        return super().delete(request, *args, **kwargs)


class ProductVariantListView(SearchableListView):
    template_name = "dashboard/products/variants.html"
    model = ProductVariant
    active_nav = "product-variants"
    page_title = "Product Variants"
    page_description = "Track pack sizes, packaging formats, pricing ladders, and stock coverage per variant."
    search_fields = ("product__name", "variant__name", "sku", "weight_label", "packaging_type")
    order_field = "product__name"

    def get_queryset(self):
        queryset = super().get_queryset().select_related("product", "variant", "product__category")
        if self.request.GET.get("activity") == "low":
            queryset = queryset.filter(stock__lte=F("low_stock_threshold"))
        return queryset


class CategoryListView(SearchableListView, CreateView):
    template_name = "dashboard/products/categories.html"
    model = Category
    form_class = CategoryForm
    active_nav = "categories"
    page_title = "Categories"
    page_description = "Control catalog grouping, accent branding, and storefront availability."
    search_fields = ("name", "slug", "description")
    success_url = reverse_lazy("dashboard:category_list")
    permission_required = "store.add_category"

    def post(self, request, *args, **kwargs):
        self.object_list = self.get_queryset()
        return super().post(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["form"] = kwargs.get("form") or self.get_form()
        return context

    def form_valid(self, form):
        messages.success(self.request, f"Category '{form.instance.name}' created.")
        return super().form_valid(form)


class CategoryUpdateView(DashboardAccessMixin, UpdateView):
    template_name = "dashboard/products/category_form.html"
    model = Category
    form_class = CategoryForm
    success_url = reverse_lazy("dashboard:category_list")
    active_nav = "categories"
    page_title = "Edit Category"
    page_description = "Adjust naming, merchandising description, and accent styling."
    permission_required = "store.change_category"

    def form_valid(self, form):
        messages.success(self.request, f"Category '{form.instance.name}' updated.")
        return super().form_valid(form)


class CategoryDeleteView(DashboardAccessMixin, DeleteView):
    template_name = "dashboard/products/category_confirm_delete.html"
    model = Category
    success_url = reverse_lazy("dashboard:category_list")
    active_nav = "categories"
    page_title = "Delete Category"
    page_description = "Confirm category removal."
    permission_required = "store.delete_category"


class OrderListView(SearchableListView):
    template_name = "dashboard/orders/list.html"
    model = Order
    active_nav = "orders"
    page_title = "Orders"
    page_description = "Monitor conversion, payment readiness, fulfilment status, and shipment progression."
    search_fields = ("first_name", "last_name", "email", "ref_code", "tracking_reference")
    order_field = "-created"

    def get_queryset(self):
        queryset = super().get_queryset().prefetch_related("items__product", "payments")
        status = self.request.GET.get("status")
        if status:
            queryset = queryset.filter(status=status)
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["status_filter"] = self.request.GET.get("status", "")
        context["status_counts"] = {choice[0]: Order.objects.filter(status=choice[0]).count() for choice in Order.STATUS_CHOICES}
        return context


class OrderItemListView(SearchableListView):
    template_name = "dashboard/orders/items.html"
    model = OrderItem
    active_nav = "order-items"
    page_title = "Order Items"
    page_description = "Inspect ordered units, pricing detail, and product demand patterns at line-item level."
    search_fields = ("order__ref_code", "product__name", "variant__sku")
    order_field = "-order__created"

    def get_queryset(self):
        return super().get_queryset().select_related("order", "product", "variant", "variant__variant")


class OrderDetailView(DashboardAccessMixin, DetailView):
    template_name = "dashboard/orders/detail.html"
    model = Order
    active_nav = "orders"
    page_title = "Order Detail"
    page_description = "Payment detail, customer context, fulfilment workflow, and invoice-ready line items."

    def get_queryset(self):
        return Order.objects.select_related("user").prefetch_related("items__product", "items__variant__variant", "payments")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["status_form"] = OrderStatusForm(instance=self.object)
        return context


class OrderStatusUpdateView(DashboardAccessMixin, UpdateView):
    model = Order
    form_class = OrderStatusForm
    permission_required = "orders.change_order"

    def get_success_url(self):
        return reverse("dashboard:order_detail", kwargs={"pk": self.object.pk})

    def form_valid(self, form):
        previous_status = self.object.status
        self.object = form.save(commit=False)
        try:
            if self.object.status == "processing" and not self.object.inventory_allocated:
                self.object.allocate_inventory(actor=self.request.user)
            elif self.object.status == "cancelled" and self.object.inventory_allocated and previous_status != "cancelled":
                self.object.release_inventory(actor=self.request.user)
        except ValidationError as exc:
            messages.error(self.request, exc.message)
            return redirect("dashboard:order_detail", pk=self.object.pk)

        self.object.save()
        messages.success(self.request, f"Order #{self.object.id} updated to {self.object.get_status_display()}.")
        return redirect(self.get_success_url())


class CustomerListView(SearchableListView):
    template_name = "dashboard/customers/list.html"
    model = CustomerUser
    active_nav = "customers"
    page_title = "Customers"
    page_description = "Understand account growth, repeat purchase activity, and revenue contribution."
    search_fields = ("first_name", "last_name", "email", "phone_number")
    order_field = "-date_joined"

    def get_queryset(self):
        return super().get_queryset().annotate(
            total_orders=Coalesce(Count("orders", distinct=True), Value(0)),
            revenue=Coalesce(Sum("orders__total_price"), Value(0)),
        )


class InventoryDashboardView(DashboardAccessMixin, TemplateView):
    template_name = "dashboard/inventory/overview.html"
    active_nav = "inventory"
    page_title = "Inventory"
    page_description = "Restock faster, spot depletion risk early, and audit every stock movement with confidence."

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        payload = get_dashboard_payload(self.get_date_range_key())
        context["stock_movement_chart"] = payload["stock_movement_chart"]
        context["inventory_pie_chart"] = payload["inventory_pie_chart"]
        context["inventory_form"] = InventoryMovementForm()
        context["low_stock_products"] = Product.objects.filter(stock__lte=F("reorder_level")).select_related("category")[:8]
        context["out_of_stock_products"] = Product.objects.filter(stock=0).select_related("category")[:8]
        context["inventory_movements"] = InventoryMovement.objects.select_related("product", "variant", "created_by")[:12]
        context["variant_hotspots"] = ProductVariant.objects.filter(stock__lte=F("low_stock_threshold")).select_related("product", "variant")[:10]
        return context


class InventoryMovementCreateView(DashboardAccessMixin, CreateView):
    form_class = InventoryMovementForm
    permission_required = "dashboard.add_inventorymovement"

    def post(self, request, *args, **kwargs):
        form = self.get_form()
        if form.is_valid():
            movement = form.save(commit=False)
            movement.created_by = request.user
            try:
                movement.apply(actor=request.user)
            except ValidationError as exc:
                messages.error(request, exc.message)
                return redirect("dashboard:inventory")
            messages.success(request, "Inventory movement recorded successfully.")
        else:
            messages.error(request, "Please fix the inventory form errors and try again.")
        return redirect("dashboard:inventory")


class AnalyticsDashboardView(DashboardAccessMixin, TemplateView):
    template_name = "dashboard/analytics/overview.html"
    active_nav = "analytics"
    page_title = "Analytics"
    page_description = "Deep-dive revenue, fulfilment throughput, top products, stock velocity, and dead inventory."

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(get_dashboard_payload(self.get_date_range_key()))
        return context


class BlogPostListView(SearchableListView):
    template_name = "dashboard/blog/list.html"
    model = BlogPost
    active_nav = "blog"
    page_title = "Blog Posts"
    page_description = "Run editorial operations with publication controls, product linking, and SEO fields."
    search_fields = ("title", "slug", "excerpt", "content")
    order_field = "-updated"

    def get_queryset(self):
        return super().get_queryset().select_related("category", "author")


class BlogPostCreateView(DashboardAccessMixin, CreateView):
    template_name = "dashboard/blog/form.html"
    model = BlogPost
    form_class = BlogPostForm
    success_url = reverse_lazy("dashboard:blog_post_list")
    active_nav = "blog"
    page_title = "Add Blog Post"
    page_description = "Create rich editorial content with product cross-links and search-ready metadata."
    permission_required = "pages.add_blogpost"

    def get_initial(self):
        initial = super().get_initial()
        initial["author"] = self.request.user
        return initial

    def form_valid(self, form):
        messages.success(self.request, f"Blog post '{form.instance.title}' created.")
        return super().form_valid(form)


class BlogPostUpdateView(DashboardAccessMixin, UpdateView):
    template_name = "dashboard/blog/form.html"
    model = BlogPost
    form_class = BlogPostForm
    success_url = reverse_lazy("dashboard:blog_post_list")
    active_nav = "blog"
    page_title = "Edit Blog Post"
    page_description = "Tune content structure, publication workflow, and search presentation."
    permission_required = "pages.change_blogpost"

    def form_valid(self, form):
        messages.success(self.request, f"Blog post '{form.instance.title}' updated.")
        return super().form_valid(form)


class BlogPostDeleteView(DashboardAccessMixin, DeleteView):
    template_name = "dashboard/blog/confirm_delete.html"
    model = BlogPost
    success_url = reverse_lazy("dashboard:blog_post_list")
    active_nav = "blog"
    page_title = "Delete Blog Post"
    page_description = "Confirm removal of this editorial entry."
    permission_required = "pages.delete_blogpost"


class CouponListView(SearchableListView):
    template_name = "dashboard/settings/coupons.html"
    model = Coupon
    active_nav = "coupons"
    page_title = "Coupons"
    page_description = "Create targeted discount programs with clear validity windows and usage controls."
    search_fields = ("code", "name", "description")
    order_field = "-updated_at"


class CouponCreateView(DashboardAccessMixin, CreateView):
    template_name = "dashboard/settings/coupon_form.html"
    model = Coupon
    form_class = CouponForm
    success_url = reverse_lazy("dashboard:coupon_list")
    active_nav = "coupons"
    page_title = "Add Coupon"
    page_description = "Launch a new promotional rule with product and category targeting."
    permission_required = "dashboard.add_coupon"

    def form_valid(self, form):
        messages.success(self.request, f"Coupon '{form.instance.code or form.instance.name}' saved.")
        return super().form_valid(form)


class CouponUpdateView(DashboardAccessMixin, UpdateView):
    template_name = "dashboard/settings/coupon_form.html"
    model = Coupon
    form_class = CouponForm
    success_url = reverse_lazy("dashboard:coupon_list")
    active_nav = "coupons"
    page_title = "Edit Coupon"
    page_description = "Refine promotional targeting, timing, and guardrails."
    permission_required = "dashboard.change_coupon"


class CouponDeleteView(DashboardAccessMixin, DeleteView):
    template_name = "dashboard/settings/coupon_confirm_delete.html"
    model = Coupon
    success_url = reverse_lazy("dashboard:coupon_list")
    active_nav = "coupons"
    page_title = "Delete Coupon"
    page_description = "Confirm coupon removal."
    permission_required = "dashboard.delete_coupon"


class ReviewListView(SearchableListView):
    template_name = "dashboard/settings/reviews.html"
    model = Review
    active_nav = "reviews"
    page_title = "Reviews"
    page_description = "Moderate proof points, feature standout testimonials, and keep rating quality high."
    search_fields = ("title", "content", "product__name", "customer__email")
    order_field = "-updated_at"

    def get_queryset(self):
        queryset = super().get_queryset().select_related("product", "customer")
        approval = self.request.GET.get("approval")
        if approval == "approved":
            queryset = queryset.filter(is_approved=True)
        elif approval == "pending":
            queryset = queryset.filter(is_approved=False)
        return queryset


class ReviewCreateView(DashboardAccessMixin, CreateView):
    template_name = "dashboard/settings/review_form.html"
    model = Review
    form_class = ReviewForm
    success_url = reverse_lazy("dashboard:review_list")
    active_nav = "reviews"
    page_title = "Add Review"
    page_description = "Create or import curated product feedback for merchandising or trust proof."
    permission_required = "dashboard.add_review"

    def form_valid(self, form):
        messages.success(self.request, "Review saved.")
        return super().form_valid(form)


class ReviewUpdateView(DashboardAccessMixin, UpdateView):
    template_name = "dashboard/settings/review_form.html"
    model = Review
    form_class = ReviewForm
    success_url = reverse_lazy("dashboard:review_list")
    active_nav = "reviews"
    page_title = "Edit Review"
    page_description = "Moderate content, approval status, and feature placement."
    permission_required = "dashboard.change_review"


class ReviewDeleteView(DashboardAccessMixin, DeleteView):
    template_name = "dashboard/settings/review_confirm_delete.html"
    model = Review
    success_url = reverse_lazy("dashboard:review_list")
    active_nav = "reviews"
    page_title = "Delete Review"
    page_description = "Confirm review removal."
    permission_required = "dashboard.delete_review"


class UserListView(SearchableListView):
    template_name = "dashboard/users/list.html"
    model = CustomerUser
    active_nav = "users"
    page_title = "Users"
    page_description = "Manage backoffice access, customer roles, staff states, and dashboard theme preference."
    search_fields = ("first_name", "last_name", "email", "phone_number", "role")
    order_field = "-date_joined"


class UserUpdateView(DashboardAccessMixin, UpdateView):
    template_name = "dashboard/users/form.html"
    model = CustomerUser
    form_class = UserProfileForm
    success_url = reverse_lazy("dashboard:user_list")
    active_nav = "users"
    page_title = "Edit User"
    page_description = "Update role assignments, support contact detail, and account state."
    permission_required = "accounts.change_customeruser"

    def form_valid(self, form):
        messages.success(self.request, f"User '{form.instance.email}' updated.")
        return super().form_valid(form)


class SettingsView(DashboardAccessMixin, UpdateView):
    template_name = "dashboard/settings/general.html"
    form_class = DashboardSettingForm
    success_url = reverse_lazy("dashboard:settings")
    active_nav = "settings"
    page_title = "Settings"
    page_description = "Centralize support contacts, low-stock policy, SLA defaults, and dashboard copy."
    permission_required = "dashboard.change_dashboardsetting"

    def get_object(self, queryset=None):
        return DashboardSetting.get_solo()

    def form_valid(self, form):
        messages.success(self.request, "Dashboard settings updated successfully.")
        return super().form_valid(form)
