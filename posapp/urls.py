from django.urls import path

from . import views


app_name = "pos"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("profile/", views.admin_profile, name="profile"),
    path("products/", views.product_list, name="product_list"),
    path("products/new/", views.product_create, name="product_create"),
    path("products/<int:product_id>/edit/", views.product_edit, name="product_edit"),
    path("products/<int:product_id>/delete/", views.product_delete, name="product_delete"),
    path("cart/", views.cart_view, name="cart"),
    path("cart/add/", views.cart_add, name="cart_add"),
    path("cart/remove/<int:product_id>/", views.cart_remove, name="cart_remove"),
    path("cart/clear/", views.cart_clear, name="cart_clear"),
    path("checkout/", views.checkout, name="checkout"),
    path("sales/<int:sale_id>/", views.sale_detail, name="sale_detail"),
    path("reports/", views.sales_report, name="sales_report"),
    path("reports/export/", views.export_sales_report, name="export_sales_report"),
]
