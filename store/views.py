from django.shortcuts import render, get_object_or_404
from django.db.models import Q
from .models import Category, Product


def home(request):
    featured_products = Product.objects.filter(is_active=True, is_featured=True)[:8]
    top_categories = Category.objects.filter(parent__isnull=True, is_active=True)
    return render(request, "store/home.html", {
        "featured_products": featured_products,
        "top_categories": top_categories,
    })


def category_list(request):
    category_slug = request.GET.get("category")
    category = None
    products = Product.objects.filter(is_active=True)

    if category_slug:
        category = get_object_or_404(Category, slug=category_slug)
        # include products from this category AND its subcategories
        subcategory_ids = list(category.subcategories.values_list("id", flat=True))
        products = products.filter(category_id__in=[category.id] + subcategory_ids)

    top_categories = Category.objects.filter(parent__isnull=True, is_active=True)

    return render(request, "store/category_list.html", {
        "category": category,
        "products": products,
        "top_categories": top_categories,
    })


def product_detail(request, slug):
    product = get_object_or_404(Product, slug=slug, is_active=True)
    related_products = Product.objects.filter(
        category=product.category, is_active=True
    ).exclude(id=product.id)[:4]

    return render(request, "store/product_detail.html", {
        "product": product,
        "related_products": related_products,
    })


def search_results(request):
    query = request.GET.get("q", "").strip()
    products = Product.objects.none()

    if query:
        products = Product.objects.filter(
            Q(name__icontains=query) | Q(description__icontains=query),
            is_active=True,
        )

    return render(request, "store/search_results.html", {
        "products": products,
        "query": query,
    })
