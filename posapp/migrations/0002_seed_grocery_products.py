from django.db import migrations


GROCERY_PRODUCTS = (
    ("GROC-001", "Rice (1 kg)", 6500, 40),
    ("GROC-002", "Fresh milk (1 L)", 11000, 24),
    ("GROC-003", "Sliced bread (loaf)", 7500, 20),
    ("GROC-004", "Eggs (dozen)", 18000, 15),
    ("GROC-005", "Cooking oil (1 L)", 15000, 18),
    ("GROC-006", "White sugar (1 kg)", 7000, 25),
    ("GROC-007", "All-purpose flour (1 kg)", 6500, 20),
    ("GROC-008", "Instant noodles (pack)", 4000, 36),
    ("GROC-009", "Canned sardines", 3500, 30),
    ("GROC-010", "Ground coffee (small pack)", 12000, 16),
)


def add_grocery_products(apps, schema_editor):
    Product = apps.get_model("posapp", "Product")
    database = schema_editor.connection.alias
    for sku, name, price_cents, stock in GROCERY_PRODUCTS:
        if not Product.objects.using(database).filter(sku__iexact=sku).exists():
            Product.objects.using(database).create(
                sku=sku,
                name=name,
                price_cents=price_cents,
                stock=stock,
            )


class Migration(migrations.Migration):
    dependencies = [
        ("posapp", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(add_grocery_products, migrations.RunPython.noop),
    ]
