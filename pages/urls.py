from django.urls import path
from . import views

app_name = 'pages'

urlpatterns = [
    path('', views.home, name='home'),
    path('about/', views.about, name='about'),
    path('gallery/', views.gallery, name='gallery'),
    path('contact/', views.contact, name='contact'),
    path('return-policy/', views.return_policy, name='return'),
    path('terms/', views.terms, name ='terms'),
    path('careers/', views.careers, name='careers'),
    path('blog/', views.blog, name='blog'),
    path('blog/<slug:slug>/', views.blog_detail, name='blog_detail'),
    path('press/', views.press, name='press'),
    path('help/', views.help, name='help'),
    path('privacy/', views.privacy, name="privacy"),
    path('shipping/', views.shipping, name='shipping'),
]
