from django import template


register = template.Library()


@register.filter
def money(cents):
    try:
        value = int(cents)
    except (TypeError, ValueError):
        return "0.00"
    return f"{value // 100}.{value % 100:02d}"
