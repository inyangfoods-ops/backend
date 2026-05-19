from django.urls import path
from . import views

app_name = 'store'

urlpatterns = [
    # Home / product listing
    path('', views.store_home, name='store_home'),

    # Category-based product listing
    path('category/<slug:slug>/', views.category_products, name='category_products'),

    # Product detail page
    path('product/<slug:slug>/', views.product_detail, name='product_detail'),
    
    #Search
    path('search/', views.search, name='search'),
    path("variant/<int:product_id>/<int:variant_id>/", views.variant_detail, name="variant_detail"),
    path('ajax_search/', views.ajax_search, name='ajax_search'),
]
