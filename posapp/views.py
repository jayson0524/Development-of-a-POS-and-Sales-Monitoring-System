import csv
import logging
from datetime import timedelta
from functools import wraps

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth import views as auth_views
from django.contrib.auth.views import redirect_to_login
from django.db import DatabaseError, IntegrityError, transaction
from django.db.models import Count, F, Q, Sum
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .forms import AddToCartForm, ProductForm, ReportFilterForm
from .models import (
    LOW_STOCK_THRESHOLD,
    LoginThrottle,
    Product,
    Sale,
    SaleItem,
    StockAdjustment,
)


logger = logging.getLogger(__name__)
MAX_LOGIN_ATTEMPTS = 5
LOCKOUT_SECONDS = 30
MAX_SQLITE_INTEGER = 9_223_372_036_854_775_807


def _staff_required(view_func):
    @wraps(view_func)
    def wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path(), "login")
        if not request.user.is_staff:
            raise PermissionDenied
        return view_func(request, *args, **kwargs)

    return wrapped


def _normalized_username(username):
    return username.strip().casefold()[:150]


def _get_login_throttle(username):
    normalized = _normalized_username(username)
    if not normalized:
        return None
    user_model = get_user_model()
    username_lookup = f"{user_model.USERNAME_FIELD}__iexact"
    if not user_model._default_manager.filter(
        **{username_lookup: normalized}
    ).exists():
        return None
    throttle, _created = LoginThrottle.objects.get_or_create(username=normalized)
    return throttle


def _lockout_remaining(throttle, now=None):
    if throttle is None or throttle.locked_until is None:
        return 0
    now = now or timezone.now()
    if throttle.locked_until > now:
        return max(1, int((throttle.locked_until - now).total_seconds()) + 1)
    throttle.failed_attempts = 0
    throttle.locked_until = None
    throttle.save(update_fields=("failed_attempts", "locked_until"))
    return 0


class AdminLoginView(auth_views.LoginView):
    def post(self, request, *args, **kwargs):
        throttle = LoginThrottle.objects.filter(
            username=_normalized_username(request.POST.get("username", ""))
        ).first()
        remaining = _lockout_remaining(throttle)
        if remaining:
            form = self.get_form()
            form.add_error(
                None,
                f"Too many failed attempts. Try again in about {remaining} seconds.",
            )
            return self.render_to_response(self.get_context_data(form=form))
        return super().post(request, *args, **kwargs)

    def form_valid(self, form):
        throttle = _get_login_throttle(form.cleaned_data.get("username", ""))
        remaining = _lockout_remaining(throttle)
        if remaining:
            form.add_error(
                None,
                f"Too many failed attempts. Try again in about {remaining} seconds.",
            )
            return self.render_to_response(self.get_context_data(form=form))
        if throttle is not None:
            throttle.delete()
        return super().form_valid(form)

    def form_invalid(self, form):
        throttle = _get_login_throttle(self.request.POST.get("username", ""))
        if throttle is not None:
            remaining = _lockout_remaining(throttle)
            if remaining:
                form.add_error(
                    None,
                    f"Too many failed attempts. Try again in about {remaining} seconds.",
                )
            else:
                throttle.failed_attempts += 1
                if throttle.failed_attempts >= MAX_LOGIN_ATTEMPTS:
                    throttle.locked_until = timezone.now() + timedelta(
                        seconds=LOCKOUT_SECONDS
                    )
                    form.add_error(
                        None,
                        f"Too many failed attempts. Login is locked for "
                        f"{LOCKOUT_SECONDS} seconds.",
                    )
                throttle.save(update_fields=("failed_attempts", "locked_until"))
        return super().form_invalid(form)


@_staff_required
def dashboard(request):
    today_sales = Sale.objects.filter(created_at__date=timezone.localdate())
    low_stock_products = Product.objects.filter(
        stock__lte=LOW_STOCK_THRESHOLD
    ).order_by("stock", "name")
    return render(
        request,
        "pos/dashboard.html",
        {
            "product_count": Product.objects.count(),
            "low_stock_threshold": LOW_STOCK_THRESHOLD,
            "low_stock_count": low_stock_products.count(),
            "low_stock_products": low_stock_products,
            "today_sale_count": today_sales.count(),
            "today_revenue_cents": today_sales.aggregate(
                total=Sum("total_cents")
            )["total"]
            or 0,
            "recent_sales": Sale.objects.prefetch_related("items")[:8],
        },
    )


@_staff_required
def admin_profile(request):
    return render(request, "pos/admin_profile.html")


@_staff_required
def product_list(request):
    query = request.GET.get("q", "").strip()
    products = Product.objects.all()
    if query:
        products = products.filter(Q(sku__icontains=query) | Q(name__icontains=query))
    return render(
        request,
        "pos/product_list.html",
        {"products": products, "query": query},
    )


def _save_product(request, product=None):
    if request.method == "POST":
        form = ProductForm(request.POST, product=product)
        if form.is_valid():
            if product is None:
                product = Product()
            previous_stock = product.stock if product.pk else 0
            product.sku = form.cleaned_data["sku"]
            product.name = form.cleaned_data["name"]
            product.price_cents = int(form.cleaned_data["price"] * 100)
            product.stock = form.cleaned_data["stock"]
            try:
                with transaction.atomic():
                    product.save()
                    if product.stock != previous_stock:
                        StockAdjustment.objects.create(
                            product=product,
                            sku=product.sku,
                            product_name=product.name,
                            quantity=abs(product.stock - previous_stock),
                            previous_stock=previous_stock,
                            resulting_stock=product.stock,
                            created_by=request.user,
                        )
            except IntegrityError:
                form.add_error("sku", "A product with this SKU already exists.")
            else:
                messages.success(request, "Product saved.")
                return redirect("pos:product_list")
    else:
        form = ProductForm(product=product)
    return render(
        request,
        "pos/product_form.html",
        {"form": form, "product": product},
    )


@_staff_required
def product_create(request):
    return _save_product(request)


@_staff_required
def product_edit(request, product_id):
    product = get_object_or_404(Product, pk=product_id)
    response = _save_product(request, product)
    return response


@_staff_required
@require_POST
def product_delete(request, product_id):
    product = get_object_or_404(Product, pk=product_id)
    product.delete()
    messages.success(request, "Product deleted. Existing sale records are retained.")
    return redirect("pos:product_list")


def _cart_lines(request):
    cart = request.session.get("cart", {})
    if not isinstance(cart, dict):
        request.session["cart"] = {}
        return [], 0
    lines = []
    total_cents = 0
    stale_keys = []
    for product_key, raw_quantity in cart.items():
        try:
            product_id = int(product_key)
            quantity = int(raw_quantity)
        except (TypeError, ValueError):
            stale_keys.append(product_key)
            continue
        product = Product.objects.filter(pk=product_id).first()
        if product is None or quantity < 1:
            stale_keys.append(product_key)
            continue
        line_total = product.price_cents * quantity
        lines.append(
            {
                "product": product,
                "quantity": quantity,
                "line_total_cents": line_total,
            }
        )
        total_cents += line_total
    if stale_keys:
        for key in stale_keys:
            cart.pop(key, None)
        request.session["cart"] = cart
        messages.warning(request, "Unavailable items were removed from your cart.")
    return lines, total_cents


@_staff_required
def cart_view(request):
    lines, total_cents = _cart_lines(request)
    return render(
        request,
        "pos/cart.html",
        {
            "lines": lines,
            "total_cents": total_cents,
            "add_form": AddToCartForm(),
        },
    )


@_staff_required
@require_POST
def cart_add(request):
    form = AddToCartForm(request.POST)
    if not form.is_valid():
        for error in form.errors.values():
            messages.error(request, " ".join(error))
        return redirect("pos:cart")
    product = form.cleaned_data["product"]
    quantity = form.cleaned_data["quantity"]
    cart = request.session.get("cart", {})
    if not isinstance(cart, dict):
        cart = {}
    product_key = str(product.pk)
    try:
        existing_quantity = int(cart.get(product_key, 0))
    except (TypeError, ValueError):
        existing_quantity = 0
    if existing_quantity + quantity > product.stock:
        messages.error(
            request,
            f"Only {product.stock} unit(s) of {product.name} are in stock.",
        )
        return redirect("pos:cart")
    cart[product_key] = existing_quantity + quantity
    request.session["cart"] = cart
    messages.success(request, f"Added {product.name} to the cart.")
    return redirect("pos:cart")


@_staff_required
@require_POST
def cart_remove(request, product_id):
    cart = request.session.get("cart", {})
    if isinstance(cart, dict):
        cart.pop(str(product_id), None)
        request.session["cart"] = cart
    return redirect("pos:cart")


@_staff_required
@require_POST
def cart_clear(request):
    request.session["cart"] = {}
    return redirect("pos:cart")


@_staff_required
@require_POST
def checkout(request):
    cart = request.session.get("cart", {})
    if not isinstance(cart, dict) or not cart:
        messages.error(request, "Add at least one product before checkout.")
        return redirect("pos:cart")

    low_stock_names = []

    low_stock_names = []
    try:
        with transaction.atomic():
            sale = Sale.objects.create()
            total_cents = 0
            for product_key, raw_quantity in sorted(cart.items()):
                product_id = int(product_key)
                quantity = int(raw_quantity)
                if quantity < 1:
                    raise ValueError("Cart contains an invalid quantity.")
                product = Product.objects.select_for_update().get(pk=product_id)
                if product.stock < quantity:
                    raise ValueError(f"Not enough stock for {product.name}.")
                line_total = product.price_cents * quantity
                if (
                    line_total > MAX_SQLITE_INTEGER
                    or total_cents + line_total > MAX_SQLITE_INTEGER
                ):
                    raise ValueError("Sale total exceeds the supported limit.")
                updated = Product.objects.filter(
                    pk=product.pk, stock__gte=quantity
                ).update(stock=F("stock") - quantity)
                if updated != 1:
                    raise ValueError(f"Not enough stock for {product.name}.")
                remaining_stock = product.stock - quantity
                if remaining_stock <= LOW_STOCK_THRESHOLD:
                    low_stock_names.append(
                        f"{product.name} ({remaining_stock} left)"
                    )
                StockAdjustment.objects.create(
                    product=product,
                    sku=product.sku,
                    product_name=product.name,
                    quantity=quantity,
                    previous_stock=product.stock,
                    resulting_stock=remaining_stock,
                    created_by=request.user,
                )
                SaleItem.objects.create(
                    sale=sale,
                    product=product,
                    sku=product.sku,
                    product_name=product.name,
                    quantity=quantity,
                    unit_price_cents=product.price_cents,
                    line_total_cents=line_total,
                )
                total_cents += line_total
            sale.total_cents = total_cents
            sale.save(update_fields=("total_cents",))
    except (ValueError, TypeError, Product.DoesNotExist) as exc:
        messages.error(request, str(exc) or "The sale could not be completed.")
        return redirect("pos:cart")
    except DatabaseError:
        logger.exception("Database error during POS checkout")
        messages.error(
            request,
            "The sale could not be saved because of a database error. Try again.",
        )
        return redirect("pos:cart")

    request.session["cart"] = {}
    messages.success(request, f"Sale #{sale.pk} completed.")
    if low_stock_names:
        messages.warning(
            request,
            "Low stock: " + ", ".join(low_stock_names) + ".",
        )
    return redirect("pos:sale_detail", sale_id=sale.pk)


@_staff_required
def sale_detail(request, sale_id):
    sale = get_object_or_404(Sale.objects.prefetch_related("items"), pk=sale_id)
    return render(request, "pos/sale_detail.html", {"sale": sale})


def _report_values(request):
    form = ReportFilterForm(request.GET or None)
    if form.is_bound:
        if not form.is_valid():
            return form, None, None
        start = form.cleaned_data["start_date"]
        end = form.cleaned_data["end_date"]
    else:
        start = form.initial["start_date"]
        end = form.initial["end_date"]
    return form, start, end


@_staff_required
def sales_report(request):
    form, start, end = _report_values(request)
    if start is None:
        sales = Sale.objects.none()
        items = SaleItem.objects.none()
        sale_count = 0
        total_cents = 0
    else:
        sales = Sale.objects.filter(
            created_at__date__range=(start, end)
        ).prefetch_related("items")
        items = (
            SaleItem.objects.filter(sale__created_at__date__range=(start, end))
            .select_related("sale")
            .order_by("-sale__created_at", "-sale_id", "id")
        )
        summary = sales.aggregate(count=Count("id"), revenue=Sum("total_cents"))
        sale_count = summary["count"]
        total_cents = summary["revenue"] or 0
    return render(
        request,
        "pos/sales_report.html",
        {
            "form": form,
            "sales": sales,
            "items": items,
            "sale_count": sale_count,
            "total_cents": total_cents,
            "start_date": start,
            "end_date": end,
        },
    )


@_staff_required
def export_sales_report(request):
    form, start, end = _report_values(request)
    if start is None:
        messages.error(request, "Enter a valid date range before exporting.")
        return redirect("pos:sales_report")
    items = (
        SaleItem.objects.filter(sale__created_at__date__range=(start, end))
        .select_related("sale")
        .order_by("-sale__created_at", "-sale_id", "id")
    )
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = (
        f'attachment; filename="sales-report-{start.isoformat()}-'
        f'{end.isoformat()}.csv"'
    )
    response.write("\ufeff")
    writer = csv.writer(response)
    writer.writerow(
        (
            "Sale ID",
            "Date/time",
            "SKU",
            "Product",
            "Quantity",
            "Unit price",
            "Line total",
        )
    )
    for item in items:
        writer.writerow(
            (
                item.sale_id,
                timezone.localtime(item.sale.created_at).isoformat(),
                item.sku,
                item.product_name,
                item.quantity,
                f"{item.unit_price_cents // 100}.{item.unit_price_cents % 100:02d}",
                f"{item.line_total_cents // 100}.{item.line_total_cents % 100:02d}",
            )
        )
    return response
