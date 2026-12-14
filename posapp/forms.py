from datetime import timedelta
from decimal import Decimal

from django import forms
from django.utils import timezone

from .models import Product


MAX_PRICE_CENTS = 9_000_000_000_000_000
MAX_STOCK = 2_147_483_647


class ProductForm(forms.Form):
    sku = forms.CharField(max_length=50)
    name = forms.CharField(max_length=200)
    price = forms.DecimalField(
        max_digits=16,
        decimal_places=2,
        min_value=Decimal("0.00"),
        help_text="Use up to two decimal places.",
    )
    stock = forms.IntegerField(min_value=0, max_value=MAX_STOCK)

    def __init__(self, *args, product=None, **kwargs):
        self.product = product
        initial = kwargs.setdefault("initial", {})
        if product is not None:
            initial.setdefault("sku", product.sku)
            initial.setdefault("name", product.name)
            initial.setdefault("price", Decimal(product.price_cents) / 100)
            initial.setdefault("stock", product.stock)
        super().__init__(*args, **kwargs)

    def clean_sku(self):
        sku = self.cleaned_data["sku"].strip()
        matches = Product.objects.filter(sku__iexact=sku)
        if self.product is not None:
            matches = matches.exclude(pk=self.product.pk)
        if matches.exists():
            raise forms.ValidationError("A product with this SKU already exists.")
        return sku

    def clean_name(self):
        return self.cleaned_data["name"].strip()

    def clean_price(self):
        price_cents = int(self.cleaned_data["price"] * 100)
        if price_cents > MAX_PRICE_CENTS:
            raise forms.ValidationError("Price is above the supported limit.")
        return self.cleaned_data["price"]


class AddToCartForm(forms.Form):
    product = forms.ModelChoiceField(queryset=Product.objects.none())
    quantity = forms.IntegerField(min_value=1, max_value=9999, initial=1)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["product"].queryset = Product.objects.filter(stock__gt=0)


class ReportFilterForm(forms.Form):
    start_date = forms.DateField(
        input_formats=("%Y-%m-%d",),
        widget=forms.DateInput(attrs={"type": "date"}),
    )
    end_date = forms.DateField(
        input_formats=("%Y-%m-%d",),
        widget=forms.DateInput(attrs={"type": "date"}),
    )

    def __init__(self, *args, **kwargs):
        initial = kwargs.setdefault("initial", {})
        today = timezone.localdate()
        initial.setdefault("start_date", today - timedelta(days=30))
        initial.setdefault("end_date", today)
        super().__init__(*args, **kwargs)

    def clean(self):
        cleaned_data = super().clean()
        start = cleaned_data.get("start_date")
        end = cleaned_data.get("end_date")
        if start and end and start > end:
            self.add_error("end_date", "The end date must be on or after the start date.")
        return cleaned_data
