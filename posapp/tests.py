from datetime import date

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import LoginThrottle, Product, Sale, SaleItem, StockAdjustment


class PosWorkflowTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.admin = user_model.objects.create_superuser(
            username="admin",
            email="admin@example.com",
            password="Secure-test-password-2026!",
        )
        self.product = Product.objects.create(
            sku="SKU-001",
            name="Sample product",
            price_cents=1099,
            stock=5,
        )
        self.client.force_login(self.admin)

    def test_dashboard_requires_staff_login(self):
        self.client.logout()
        response = self.client.get(reverse("pos:dashboard"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response.url)
        self.client.force_login(self.admin)
        self.assertEqual(
            self.client.get(reverse("pos:dashboard")).status_code,
            200,
        )

    def test_admin_profile_contains_password_action(self):
        response = self.client.get(reverse("pos:profile"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Admin profile")
        self.assertContains(response, reverse("password_change"))

    def test_dashboard_warns_for_stock_ten_or_less(self):
        Product.objects.create(
            sku="LOW-009",
            name="Low stock item",
            price_cents=500,
            stock=9,
        )
        Product.objects.create(
            sku="OK-010",
            name="Ten in stock item",
            price_cents=500,
            stock=10,
        )

        response = self.client.get(reverse("pos:dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["low_stock_count"], 3)
        self.assertContains(response, "Low-stock alert")
        self.assertContains(response, "Low stock item (LOW-009)")
        self.assertContains(response, "Ten in stock item")

    def test_product_list_marks_stock_ten_or_less(self):
        Product.objects.create(
            sku="LOW-LIST",
            name="Low list stock",
            price_cents=500,
            stock=9,
        )
        Product.objects.create(
            sku="NORMAL-LIST",
            name="Normal list stock",
            price_cents=500,
            stock=10,
        )

        response = self.client.get(reverse("pos:product_list"))

        self.assertContains(response, '<span class="stock-low">9</span>', html=True)
        self.assertContains(response, '<span class="stock-low">10</span>', html=True)

    def test_grocery_starter_products_are_seeded(self):
        self.assertTrue(Product.objects.filter(sku="GROC-001").exists())
        self.assertTrue(Product.objects.filter(sku="GROC-010").exists())
        rice = Product.objects.get(sku="GROC-001")
        self.assertEqual(rice.name, "Rice (1 kg)")
        self.assertEqual(rice.price_cents, 6500)
        self.assertGreater(rice.stock, 0)

    def test_authenticated_non_staff_user_is_forbidden(self):
        user = get_user_model().objects.create_user(
            username="cashier",
            password="Secure-cashier-password-2026!",
        )
        self.client.force_login(user)
        response = self.client.get(reverse("pos:dashboard"))
        self.assertEqual(response.status_code, 403)

    def test_product_creation_stores_price_as_exact_cents(self):
        response = self.client.post(
            reverse("pos:product_create"),
            {
                "sku": "SKU-002",
                "name": "Second product",
                "price": "12.35",
                "stock": "7",
            },
        )
        self.assertRedirects(response, reverse("pos:product_list"))
        product = Product.objects.get(sku="SKU-002")
        self.assertEqual(product.price_cents, 1235)
        self.assertEqual(product.stock, 7)

    def test_product_edit_and_delete_crud(self):
        response = self.client.post(
            reverse("pos:product_edit", kwargs={"product_id": self.product.pk}),
            {
                "sku": "SKU-UPDATED",
                "name": "Updated product",
                "price": "8.75",
                "stock": "12",
            },
        )
        self.assertRedirects(response, reverse("pos:product_list"))
        self.product.refresh_from_db()
        self.assertEqual(self.product.sku, "SKU-UPDATED")
        self.assertEqual(self.product.name, "Updated product")
        self.assertEqual(self.product.price_cents, 875)
        self.assertEqual(self.product.stock, 12)

        sale = Sale.objects.create(total_cents=1099)
        item = SaleItem.objects.create(
            sale=sale,
            product=self.product,
            sku=self.product.sku,
            product_name=self.product.name,
            quantity=1,
            unit_price_cents=1099,
            line_total_cents=1099,
        )
        response = self.client.post(
            reverse("pos:product_delete", kwargs={"product_id": self.product.pk})
        )
        self.assertRedirects(response, reverse("pos:product_list"))
        self.assertFalse(Product.objects.filter(pk=self.product.pk).exists())
        item.refresh_from_db()
        self.assertIsNone(item.product_id)
        self.assertEqual(item.product_name, "Updated product")

    def test_product_delete_requires_post(self):
        response = self.client.get(
            reverse("pos:product_delete", kwargs={"product_id": self.product.pk})
        )
        self.assertEqual(response.status_code, 405)
        self.assertTrue(Product.objects.filter(pk=self.product.pk).exists())

    def test_editing_stock_records_adjustment_history(self):
        response = self.client.post(
            reverse("pos:product_edit", kwargs={"product_id": self.product.pk}),
            {
                "sku": self.product.sku,
                "name": self.product.name,
                "price": "10.99",
                "stock": "15",
            },
        )

        self.assertRedirects(response, reverse("pos:product_list"))
        adjustment = StockAdjustment.objects.get(product=self.product)
        self.assertEqual(adjustment.previous_stock, 5)
        self.assertEqual(adjustment.resulting_stock, 15)
        self.assertEqual(adjustment.quantity, 10)
        self.assertEqual(adjustment.created_by, self.admin)

        response = self.client.get(
            reverse("pos:product_edit", kwargs={"product_id": self.product.pk})
        )
        self.assertContains(response, "Stock adjustment history")
        self.assertContains(response, "+10")

    def test_checkout_records_sale_and_decrements_inventory(self):
        response = self.client.post(
            reverse("pos:cart_add"),
            {"product": self.product.pk, "quantity": "2"},
        )
        self.assertRedirects(response, reverse("pos:cart"))
        cart_page = self.client.get(reverse("pos:cart"))
        self.assertContains(cart_page, "Complete and record this sale?")
        self.assertContains(
            cart_page,
            "This will finalize the sale and update inventory.",
        )

        response = self.client.post(reverse("pos:checkout"))
        sale = Sale.objects.get()
        item = SaleItem.objects.get(sale=sale)

        self.assertRedirects(
            response, reverse("pos:sale_detail", kwargs={"sale_id": sale.pk})
        )
        self.assertEqual(sale.total_cents, 2198)
        self.assertEqual(item.unit_price_cents, 1099)
        self.assertEqual(item.line_total_cents, 2198)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 3)
        self.assertEqual(self.client.session.get("cart"), {})

    def test_checkout_rejects_stale_cart_without_recording_sale(self):
        session = self.client.session
        session["cart"] = {str(self.product.pk): 6}
        session.save()

        response = self.client.post(reverse("pos:checkout"))

        self.assertRedirects(response, reverse("pos:cart"))
        self.assertEqual(Sale.objects.count(), 0)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 5)

    def test_report_and_csv_export_include_sale_items(self):
        sale = Sale.objects.create(total_cents=2198)
        SaleItem.objects.create(
            sale=sale,
            product=self.product,
            sku=self.product.sku,
            product_name=self.product.name,
            quantity=2,
            unit_price_cents=1099,
            line_total_cents=2198,
        )
        today = timezone.localdate().isoformat()
        params = {"start_date": today, "end_date": today}

        report = self.client.get(reverse("pos:sales_report"), params)
        export = self.client.get(reverse("pos:export_sales_report"), params)

        self.assertEqual(report.status_code, 200)
        self.assertContains(report, "21.98")
        self.assertEqual(export.status_code, 200)
        self.assertTrue(export["Content-Type"].startswith("text/csv"))
        self.assertIn("SKU-001", export.content.decode("utf-8-sig"))

    def test_report_rejects_reversed_date_range(self):
        response = self.client.get(
            reverse("pos:sales_report"),
            {"start_date": date(2026, 12, 14), "end_date": date(2026, 12, 1)},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "end date must be on or after the start date")


class AdminLoginThrottleTests(TestCase):
    def setUp(self):
        get_user_model().objects.create_superuser(
            username="admin",
            email="admin@example.com",
            password="Secure-test-password-2026!",
        )

    def test_repeated_login_failures_lock_admin_account(self):
        login_url = reverse("login")
        for _ in range(5):
            response = self.client.post(
                login_url,
                {"username": "admin", "password": "incorrect-password"},
            )
        self.assertEqual(response.status_code, 200)
        throttle = LoginThrottle.objects.get(username="admin")
        self.assertEqual(throttle.failed_attempts, 5)
        self.assertGreater(throttle.locked_until, timezone.now())

        response = self.client.post(
            login_url,
            {"username": "admin", "password": "Secure-test-password-2026!"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.wsgi_request.user.is_authenticated)

    def test_valid_admin_login_redirects_to_dashboard(self):
        response = self.client.post(
            reverse("login"),
            {"username": "admin", "password": "Secure-test-password-2026!"},
        )
        self.assertRedirects(response, reverse("pos:dashboard"))

    def test_password_change_keeps_current_session_authenticated(self):
        self.client.force_login(get_user_model().objects.get(username="admin"))
        response = self.client.post(
            reverse("password_change"),
            {
                "old_password": "Secure-test-password-2026!",
                "new_password1": "New-Unique-Password-2026!",
                "new_password2": "New-Unique-Password-2026!",
            },
        )
        user = get_user_model().objects.get(username="admin")

        self.assertRedirects(response, reverse("password_change_done"))
        self.assertTrue(user.check_password("New-Unique-Password-2026!"))
        self.assertFalse(user.check_password("Secure-test-password-2026!"))
        self.assertEqual(
            self.client.get(reverse("pos:dashboard")).status_code,
            200,
        )

    def test_password_change_rejects_wrong_current_password(self):
        admin = get_user_model().objects.get(username="admin")
        self.client.force_login(admin)
        response = self.client.post(
            reverse("password_change"),
            {
                "old_password": "wrong-current-password",
                "new_password1": "New-Unique-Password-2026!",
                "new_password2": "New-Unique-Password-2026!",
            },
        )
        admin.refresh_from_db()

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Your old password was entered incorrectly")
        self.assertTrue(admin.check_password("Secure-test-password-2026!"))

    def test_password_change_rejects_weak_new_password(self):
        admin = get_user_model().objects.get(username="admin")
        self.client.force_login(admin)
        response = self.client.post(
            reverse("password_change"),
            {
                "old_password": "Secure-test-password-2026!",
                "new_password1": "admin123",
                "new_password2": "admin123",
            },
        )
        admin.refresh_from_db()

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "This password is too short")
        self.assertTrue(admin.check_password("Secure-test-password-2026!"))

    def test_password_change_requires_login(self):
        response = self.client.get(reverse("password_change"))

        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response.url)

    def test_login_form_has_show_password_toggle(self):
        response = self.client.get(reverse("login"))

        self.assertContains(
            response,
            'data-password-toggle="id_password"',
            html=False,
        )

    def test_password_change_form_has_show_password_toggles(self):
        self.client.force_login(get_user_model().objects.get(username="admin"))

        response = self.client.get(reverse("password_change"))

        self.assertEqual(response.status_code, 200)
        for field_id in ("id_old_password", "id_new_password1", "id_new_password2"):
            self.assertContains(
                response,
                f'data-password-toggle="{field_id}"',
                html=False,
            )
