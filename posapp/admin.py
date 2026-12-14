from django.contrib import admin

from .models import LoginThrottle, Product, Sale, SaleItem, StockAdjustment


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ("sku", "name", "price_cents", "stock")
    search_fields = ("sku", "name")
    ordering = ("name",)


class SaleItemInline(admin.TabularInline):
    model = SaleItem
    extra = 0
    readonly_fields = (
        "product",
        "sku",
        "product_name",
        "quantity",
        "unit_price_cents",
        "line_total_cents",
    )
    can_delete = False


@admin.register(Sale)
class SaleAdmin(admin.ModelAdmin):
    list_display = ("id", "created_at", "total_cents")
    date_hierarchy = "created_at"
    inlines = (SaleItemInline,)
    readonly_fields = ("created_at", "total_cents")


admin.site.register(LoginThrottle)


@admin.register(StockAdjustment)
class StockAdjustmentAdmin(admin.ModelAdmin):
    list_display = (
        "created_at",
        "sku",
        "product_name",
        "previous_stock",
        "resulting_stock",
        "created_by",
    )
    readonly_fields = (
        "product",
        "sku",
        "product_name",
        "quantity",
        "previous_stock",
        "resulting_stock",
        "created_at",
        "created_by",
    )
