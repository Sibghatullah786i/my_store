from django.urls import path
from . import views

app_name = "store"

urlpatterns = [
    path("", views.home, name="home"),
    path("category/", views.category_list, name="category_list"),
    path("product/<slug:slug>/", views.product_detail, name="product_detail"),
    path("search/", views.search_results, name="search_results"),
]
