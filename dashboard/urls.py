from django.urls import path
from django.views.generic import RedirectView

from . import views

app_name = "dashboard"

urlpatterns = [
    path("", views.DashboardHomeView.as_view(), name="overview"),
    path("products/", views.ProductListView.as_view(), name="product_list"),
    path("products/add/", views.ProductCreateView.as_view(), name="product_add"),
    path("products/<int:pk>/edit/", views.ProductUpdateView.as_view(), name="product_edit"),
    path("products/<int:pk>/delete/", views.ProductDeleteView.as_view(), name="product_delete"),
    path("product-variants/", views.ProductVariantListView.as_view(), name="product_variant_list"),
    path("categories/", views.CategoryListView.as_view(), name="category_list"),
    path("categories/<int:pk>/edit/", views.CategoryUpdateView.as_view(), name="category_edit"),
    path("categories/<int:pk>/delete/", views.CategoryDeleteView.as_view(), name="category_delete"),
    path("orders/", views.OrderListView.as_view(), name="order_list"),
    path("orders/<int:pk>/", views.OrderDetailView.as_view(), name="order_detail"),
    path("orders/<int:pk>/status/", views.OrderStatusUpdateView.as_view(), name="order_status_update"),
    path("order-items/", views.OrderItemListView.as_view(), name="order_item_list"),
    path("customers/", views.CustomerListView.as_view(), name="customer_list"),
    path("inventory/", views.InventoryDashboardView.as_view(), name="inventory"),
    path("inventory/movements/add/", views.InventoryMovementCreateView.as_view(), name="inventory_movement_add"),
    path("analytics/", views.AnalyticsDashboardView.as_view(), name="analytics"),
    path("blog-posts/", views.BlogPostListView.as_view(), name="blog_post_list"),
    path("blog-posts/add/", views.BlogPostCreateView.as_view(), name="blog_post_add"),
    path("blog-posts/<int:pk>/edit/", views.BlogPostUpdateView.as_view(), name="blog_post_edit"),
    path("blog-posts/<int:pk>/delete/", views.BlogPostDeleteView.as_view(), name="blog_post_delete"),
    path("coupons/", views.CouponListView.as_view(), name="coupon_list"),
    path("coupons/add/", views.CouponCreateView.as_view(), name="coupon_add"),
    path("coupons/<int:pk>/edit/", views.CouponUpdateView.as_view(), name="coupon_edit"),
    path("coupons/<int:pk>/delete/", views.CouponDeleteView.as_view(), name="coupon_delete"),
    path("reviews/", views.ReviewListView.as_view(), name="review_list"),
    path("reviews/add/", views.ReviewCreateView.as_view(), name="review_add"),
    path("reviews/<int:pk>/edit/", views.ReviewUpdateView.as_view(), name="review_edit"),
    path("reviews/<int:pk>/delete/", views.ReviewDeleteView.as_view(), name="review_delete"),
    path("users/", views.UserListView.as_view(), name="user_list"),
    path("users/<int:pk>/edit/", views.UserUpdateView.as_view(), name="user_edit"),
    path("settings/", views.SettingsView.as_view(), name="settings"),
    path("logout/", RedirectView.as_view(pattern_name="accounts:logout", permanent=False), name="logout"),
]
