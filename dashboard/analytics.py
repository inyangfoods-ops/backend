import json
from datetime import timedelta

from django.core.serializers.json import DjangoJSONEncoder
from django.db.models import Count, F, Q, Sum, Value
from django.db.models.functions import Coalesce, TruncDate, TruncMonth, TruncWeek
from django.utils import timezone

from accounts.models import CustomerUser
from orders.models import Order, OrderItem
from store.models import Product, ProductVariant

from .models import InventoryMovement


DATE_RANGE_OPTIONS = {
    "weekly": {"days": 7, "label": "Last 7 days", "trunc": TruncDate},
    "monthly": {"days": 30, "label": "Last 30 days", "trunc": TruncWeek},
    "quarterly": {"days": 90, "label": "Last 90 days", "trunc": TruncWeek},
    "yearly": {"days": 365, "label": "Last 12 months", "trunc": TruncMonth},
}


def get_date_range_key(value):
    return value if value in DATE_RANGE_OPTIONS else "monthly"


def get_date_range(value):
    key = get_date_range_key(value)
    option = DATE_RANGE_OPTIONS[key]
    end = timezone.now()
    start = end - timedelta(days=option["days"])
    return {
        "key": key,
        "label": option["label"],
        "start": start,
        "end": end,
        "trunc": option["trunc"],
        "days": option["days"],
    }


def serialize_chart(chart_type, labels, datasets, options=None):
    return json.dumps(
        {
            "type": chart_type,
            "data": {"labels": labels, "datasets": datasets},
            "options": options or {},
        },
        cls=DjangoJSONEncoder,
    )


def percentage_change(current, previous):
    if not previous:
        return 100.0 if current else 0.0
    return round(((current - previous) / previous) * 100, 1)


def bucket_queryset(queryset, field_name, value_expression, trunc):
    return (
        queryset.annotate(bucket=trunc(field_name))
        .values("bucket")
        .annotate(total=Coalesce(value_expression, Value(0)))
        .order_by("bucket")
    )


def bucket_labels(entries):
    values = []
    for entry in entries:
        bucket = entry["bucket"]
        values.append(bucket.strftime("%d %b") if hasattr(bucket, "strftime") else str(bucket))
    return values


def build_revenue_series(range_key):
    date_range = get_date_range(range_key)
    current = Order.objects.filter(created__gte=date_range["start"]).exclude(status="cancelled")
    previous_start = date_range["start"] - timedelta(days=date_range["days"])
    previous = Order.objects.filter(created__gte=previous_start, created__lt=date_range["start"]).exclude(
        status="cancelled"
    )

    grouped = list(bucket_queryset(current, "created", Sum("total_price"), date_range["trunc"]))
    labels = bucket_labels(grouped)
    values = [float(entry["total"]) for entry in grouped]
    current_total = float(current.aggregate(total=Coalesce(Sum("total_price"), Value(0)))["total"])
    previous_total = float(previous.aggregate(total=Coalesce(Sum("total_price"), Value(0)))["total"])

    return {
        "range": date_range,
        "labels": labels,
        "values": values,
        "current_total": current_total,
        "previous_total": previous_total,
        "delta": percentage_change(current_total, previous_total),
    }


def build_order_series(range_key):
    date_range = get_date_range(range_key)
    grouped = list(bucket_queryset(Order.objects.filter(created__gte=date_range["start"]), "created", Count("id"), date_range["trunc"]))
    return {"labels": bucket_labels(grouped), "values": [int(entry["total"]) for entry in grouped]}


def build_inventory_movement_series(range_key):
    date_range = get_date_range(range_key)
    grouped = list(
        bucket_queryset(
            InventoryMovement.objects.filter(created_at__gte=date_range["start"]),
            "created_at",
            Sum("quantity"),
            date_range["trunc"],
        )
    )
    return {"labels": bucket_labels(grouped), "values": [int(entry["total"]) for entry in grouped]}


def build_inventory_distribution():
    healthy = Product.objects.filter(stock__gt=F("reorder_level")).count()
    low = Product.objects.filter(stock__gt=0, stock__lte=F("reorder_level")).count()
    out = Product.objects.filter(stock=0).count()
    return {"labels": ["Healthy", "Low stock", "Out of stock"], "values": [healthy, low, out]}


def build_top_products(limit=6):
    return list(
        OrderItem.objects.select_related("product")
        .values("product__name")
        .annotate(
            units_sold=Coalesce(Sum("quantity"), Value(0)),
            revenue=Coalesce(Sum(F("price") * F("quantity")), Value(0)),
        )
        .order_by("-units_sold")[:limit]
    )


def build_dead_stock(limit=6):
    horizon = timezone.now() - timedelta(days=60)
    return list(
        Product.objects.annotate(
            recent_units=Coalesce(
                Sum("orderitem__quantity", filter=Q(orderitem__order__created__gte=horizon)),
                Value(0),
            ),
        )
        .filter(stock__gt=0, recent_units=0)
        .order_by("-stock")[:limit]
    )


def build_customer_metrics():
    current_period = timezone.now() - timedelta(days=30)
    previous_period = current_period - timedelta(days=30)
    current = CustomerUser.objects.filter(date_joined__gte=current_period).count()
    previous = CustomerUser.objects.filter(date_joined__gte=previous_period, date_joined__lt=current_period).count()
    return {"total": CustomerUser.objects.count(), "delta": percentage_change(current, previous)}


def get_dashboard_payload(range_key):
    revenue = build_revenue_series(range_key)
    weekly_revenue = build_revenue_series("weekly")
    monthly_revenue = build_revenue_series("monthly")
    orders = build_order_series(range_key)
    movement = build_inventory_movement_series(range_key)
    inventory = build_inventory_distribution()
    customers = build_customer_metrics()
    date_range = revenue["range"]

    pending_orders = Order.objects.filter(status__in=["pending", "awaiting_payment", "paid"]).count()
    delivered_orders = Order.objects.filter(status="delivered").count()
    total_orders = Order.objects.count()
    low_stock = Product.objects.filter(stock__lte=F("reorder_level")).count()

    cards = [
        {
            "title": "Total Revenue",
            "value": f"NGN {revenue['current_total']:,.0f}",
            "delta": revenue["delta"],
            "icon": "wallet",
            "trend": "up" if revenue["delta"] >= 0 else "down",
            "subtitle": date_range["label"],
            "sparkline": revenue["values"][-8:] or [0],
        },
        {
            "title": "Weekly Revenue",
            "value": f"NGN {weekly_revenue['current_total']:,.0f}",
            "delta": weekly_revenue["delta"],
            "icon": "calendar",
            "trend": "up" if weekly_revenue["delta"] >= 0 else "down",
            "subtitle": "Compared with last week",
            "sparkline": weekly_revenue["values"][-7:] or [0],
        },
        {
            "title": "Monthly Revenue",
            "value": f"NGN {monthly_revenue['current_total']:,.0f}",
            "delta": monthly_revenue["delta"],
            "icon": "bar-chart-3",
            "trend": "up" if monthly_revenue["delta"] >= 0 else "down",
            "subtitle": "Compared with last month",
            "sparkline": monthly_revenue["values"][-8:] or [0],
        },
        {
            "title": "Total Orders",
            "value": f"{total_orders:,}",
            "delta": percentage_change(orders["values"][-1] if orders["values"] else 0, orders["values"][-2] if len(orders["values"]) > 1 else 0),
            "icon": "shopping-bag",
            "trend": "up",
            "subtitle": date_range["label"],
            "sparkline": orders["values"][-8:] or [0],
        },
        {
            "title": "Pending Orders",
            "value": f"{pending_orders:,}",
            "delta": 0,
            "icon": "clock",
            "trend": "neutral",
            "subtitle": "Needs action",
            "sparkline": [pending_orders, max(pending_orders - 1, 0), pending_orders],
        },
        {
            "title": "Delivered Orders",
            "value": f"{delivered_orders:,}",
            "delta": 0,
            "icon": "package-check",
            "trend": "up",
            "subtitle": "Completed lifecycle",
            "sparkline": [max(delivered_orders - 2, 0), max(delivered_orders - 1, 0), delivered_orders],
        },
        {
            "title": "Customers",
            "value": f"{customers['total']:,}",
            "delta": customers["delta"],
            "icon": "users",
            "trend": "up" if customers["delta"] >= 0 else "down",
            "subtitle": "30-day acquisition",
            "sparkline": [max(customers["total"] - 5, 0), max(customers["total"] - 2, 0), customers["total"]],
        },
        {
            "title": "Low Stock Alerts",
            "value": f"{low_stock:,}",
            "delta": 0,
            "icon": "alert-triangle",
            "trend": "down" if low_stock else "up",
            "subtitle": "Items near depletion",
            "sparkline": [low_stock + 2, max(low_stock + 1, 0), low_stock],
        },
    ]

    common_scales = {
        "x": {"grid": {"display": False}, "ticks": {"color": "#64748b"}},
        "y": {"grid": {"color": "rgba(255,255,255,0.06)"}, "ticks": {"color": "#64748b"}},
    }

    return {
        "range": date_range,
        "cards": cards,
        "sales_chart": serialize_chart(
            "line",
            revenue["labels"],
            [
                {
                    "label": "Sales",
                    "data": revenue["values"],
                    "borderColor": "#34d399",
                    "backgroundColor": "rgba(52, 211, 153, 0.16)",
                    "fill": False,
                    "tension": 0.35,
                }
            ],
            {"maintainAspectRatio": False, "plugins": {"legend": {"display": False}}, "scales": common_scales},
        ),
        "orders_chart": serialize_chart(
            "bar",
            orders["labels"],
            [{"label": "Orders", "data": orders["values"], "backgroundColor": "rgba(16, 185, 129, 0.82)", "borderRadius": 999, "maxBarThickness": 22}],
            {"maintainAspectRatio": False, "plugins": {"legend": {"display": False}}, "scales": common_scales},
        ),
        "revenue_area_chart": serialize_chart(
            "line",
            revenue["labels"],
            [{"label": "Revenue", "data": revenue["values"], "borderColor": "#10b981", "backgroundColor": "rgba(16, 185, 129, 0.22)", "fill": True, "tension": 0.4}],
            {"maintainAspectRatio": False, "plugins": {"legend": {"display": False}}, "scales": common_scales},
        ),
        "inventory_pie_chart": serialize_chart(
            "doughnut",
            inventory["labels"],
            [{"label": "Inventory Health", "data": inventory["values"], "backgroundColor": ["#34d399", "#f59e0b", "#fb7185"], "borderColor": "rgba(14, 16, 25, 0.95)", "borderWidth": 4}],
            {"maintainAspectRatio": False, "cutout": "70%", "plugins": {"legend": {"labels": {"color": "#cbd5e1"}}}},
        ),
        "stock_movement_chart": serialize_chart(
            "bar",
            movement["labels"],
            [{"label": "Stock movement", "data": movement["values"], "backgroundColor": "rgba(148, 163, 184, 0.9)", "borderRadius": 999}],
            {"maintainAspectRatio": False, "plugins": {"legend": {"display": False}}, "scales": common_scales},
        ),
        "top_products": build_top_products(),
        "dead_stock": build_dead_stock(),
        "low_stock_variants": list(ProductVariant.objects.filter(stock__lte=F("low_stock_threshold")).select_related("product", "variant")[:8]),
    }
