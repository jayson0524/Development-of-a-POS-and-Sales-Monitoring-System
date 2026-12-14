from django.conf import settings
from django.db import models
from django.db.models.functions import Lower


LOW_STOCK_THRESHOLD = 10


class Product(models.Model):
    sku = models.CharField(max_length=50)
    name = models.CharField(max_length=200)
    price_cents = models.PositiveBigIntegerField()
    stock = models.PositiveIntegerField()

    class Meta:
        ordering = ("name",)
        constraints = [
            models.UniqueConstraint(
                Lower("sku"), name="product_sku_case_insensitive_unique"
            )
        ]

    def __str__(self):
        return f"{self.sku} - {self.name}"

    @property
    def is_low_stock(self):
        return self.stock <= LOW_STOCK_THRESHOLD


class Sale(models.Model):
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    total_cents = models.PositiveBigIntegerField(default=0)

    class Meta:
        ordering = ("-created_at", "-id")

    def __str__(self):
        return f"Sale #{self.pk}"


class SaleItem(models.Model):
    sale = models.ForeignKey(Sale, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(
        Product,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="sale_items",
    )
    sku = models.CharField(max_length=50)
    product_name = models.CharField(max_length=200)
    quantity = models.PositiveIntegerField()
    unit_price_cents = models.PositiveBigIntegerField()
    line_total_cents = models.PositiveBigIntegerField()

    class Meta:
        ordering = ("id",)

    def __str__(self):
        return f"{self.product_name} × {self.quantity}"


class StockAdjustment(models.Model):
    product = models.ForeignKey(
        Product,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="stock_adjustments",
    )
    sku = models.CharField(max_length=50)
    product_name = models.CharField(max_length=200)
    quantity = models.PositiveIntegerField()
    previous_stock = models.PositiveIntegerField()
    resulting_stock = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="stock_adjustments",
    )

    class Meta:
        ordering = ("-created_at", "-id")

    def __str__(self):
        return f"{self.sku}: {self.previous_stock} -> {self.resulting_stock}"


class LoginThrottle(models.Model):
    username = models.CharField(max_length=150, unique=True)
    failed_attempts = models.PositiveSmallIntegerField(default=0)
    locked_until = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return self.username
