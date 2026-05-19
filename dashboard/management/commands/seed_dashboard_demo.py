import random
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.utils.text import slugify

from dashboard.models import Coupon, DashboardSetting, InventoryMovement, Review
from orders.models import Order, OrderItem, Payment
from pages.models import BlogCategory, BlogPost
from store.models import Category, Product, ProductVariant, Variant


User = get_user_model()


class Command(BaseCommand):
    help = "Seed premium admin dashboard demo data."

    def handle(self, *args, **options):
        DashboardSetting.get_solo()

        staff_user, _ = User.objects.get_or_create(
            email="ops@ettefoods.com",
            defaults={
                "phone_number": "+2348000000001",
                "first_name": "Ops",
                "last_name": "Lead",
                "is_staff": True,
                "role": User.Role.ADMIN,
            },
        )

        if not staff_user.has_usable_password():
            staff_user.set_password("ChangeMe123!")
            staff_user.save(update_fields=["password"])

        categories = []
        for index, name in enumerate(["Fresh Produce", "Proteins", "Pantry", "Swallows", "Beverages"], start=1):
            category, _ = Category.objects.get_or_create(
                slug=slugify(name),
                defaults={
                    "name": name,
                    "description": f"Demo category for {name.lower()}",
                    "accent_color": ["#22c55e", "#10b981", "#84cc16", "#0f766e", "#16a34a"][index - 1],
                },
            )
            categories.append(category)

        variant_options = []
        for name in ["Retail Pack", "Family Pack", "Bulk Pack", "Premium Cut", "Market Tray"]:
            variant, _ = Variant.objects.get_or_create(name=name)
            variant_options.append(variant)

        products = []
        for index in range(12):
            category = categories[index % len(categories)]
            product, _ = Product.objects.get_or_create(
                slug=f"demo-product-{index + 1}",
                defaults={
                    "category": category,
                    "name": f"{category.name} Item {index + 1}",
                    "description": "Premium sample product for dashboard previews and operational demos.",
                    "size": random.choice(["1kg", "3kg", "5kg", "Large pack"]),
                    "base_price": Decimal(random.randint(2500, 22000)),
                    "discount_price": Decimal(random.randint(2000, 18000)),
                    "compare_at_price": Decimal(random.randint(3000, 26000)),
                    "stock": random.randint(0, 40),
                    "reorder_level": random.randint(4, 10),
                    "delivery_time_hours": random.choice([4, 6, 12, 24]),
                    "available": True,
                    "featured": index % 3 == 0,
                    "is_top_seller": index % 4 == 0,
                },
            )
            products.append(product)

            for variant_index in range(2):
                ProductVariant.objects.get_or_create(
                    product=product,
                    variant=variant_options[(index + variant_index) % len(variant_options)],
                    weight_label=random.choice(["500g", "1kg", "2kg", "5kg"]),
                    packaging_type=random.choice(["Bag", "Crate", "Bowl", "Vacuum pack"]),
                    defaults={
                        "price": product.base_price + Decimal(variant_index * 500),
                        "discount_price": product.discount_price,
                        "compare_at_price": product.compare_at_price,
                        "stock": max(product.stock - (variant_index * 2), 0),
                        "low_stock_threshold": product.reorder_level,
                        "is_default": variant_index == 0,
                    },
                )

        blog_category, _ = BlogCategory.objects.get_or_create(
            slug="operations-insights",
            defaults={"name": "Operations Insights", "description": "Demo editorial category"},
        )

        for index in range(4):
            post, _ = BlogPost.objects.get_or_create(
                slug=f"dashboard-demo-post-{index + 1}",
                defaults={
                    "category": blog_category,
                    "author": staff_user,
                    "title": f"Dashboard Demo Post {index + 1}",
                    "excerpt": "Short editorial excerpt for the dashboard blog CMS demo.",
                    "content": "<h2>Operational content</h2><p>This seeded article helps preview the admin editor.</p>",
                    "seo_title": f"Dashboard Demo Post {index + 1}",
                    "seo_description": "SEO description for seeded content.",
                    "seo_keywords": "ettefoods, dashboard, demo",
                    "is_featured": index == 0,
                    "is_published": True,
                },
            )
            post.related_products.set(products[index:index + 3])

        for index in range(8):
            customer, _ = User.objects.get_or_create(
                email=f"customer{index + 1}@ettefoods.com",
                defaults={
                    "phone_number": f"+23480000010{index}",
                    "first_name": f"Customer{index + 1}",
                    "last_name": "Demo",
                    "role": User.Role.CUSTOMER,
                },
            )

            if not customer.has_usable_password():
                customer.set_password("ChangeMe123!")
                customer.save(update_fields=["password"])

            order, created = Order.objects.get_or_create(
                ref_code=f"DEMOORDER{index + 1:03d}",
                defaults={
                    "user": customer,
                    "first_name": customer.first_name,
                    "last_name": customer.last_name,
                    "email": customer.email,
                    "phone": customer.phone_number,
                    "address": "12 Demo Street",
                    "city": "Port Harcourt",
                    "state": "Rivers",
                    "payment_method": random.choice(["full_payment", "partial_payment", "pay_on_delivery"]),
                    "payment_channel": random.choice(["paystack", "flutterwave", "bank_transfer"]),
                    "status": random.choice(["pending", "paid", "processing", "shipped", "delivered"]),
                    "tracking_reference": f"TRK-{index + 1:04d}",
                },
            )

            if created or not order.items.exists():
                total = Decimal("0.00")
                for product in random.sample(products, k=2):
                    variant = product.variants.first()
                    quantity = random.randint(1, 3)
                    item = OrderItem.objects.create(
                        order=order,
                        product=product,
                        variant=variant,
                        quantity=quantity,
                        price=variant.active_price if variant else product.active_price,
                    )
                    total += item.get_cost()
                order.total_price = total
                if order.payment_method == "partial_payment":
                    order.amount_paid = (total * Decimal("0.70")).quantize(Decimal("0.01"))
                    order.balance_due = total - order.amount_paid
                    order.paid = False
                elif order.payment_method == "full_payment":
                    order.amount_paid = total
                    order.balance_due = Decimal("0.00")
                    order.paid = True
                else:
                    order.amount_paid = Decimal("0.00")
                    order.balance_due = total
                    order.paid = False
                order.save()

                if order.payment_method != "pay_on_delivery":
                    Payment.objects.get_or_create(
                        order=order,
                        reference=f"PAYDEMO{index + 1:03d}",
                        defaults={
                            "amount": order.amount_paid or order.get_required_payment_amount(),
                            "channel": order.payment_channel or "paystack",
                            "status": "successful" if order.amount_paid else "pending",
                        },
                    )

        Coupon.objects.get_or_create(
            code="WELCOME10",
            defaults={
                "name": "Welcome Discount",
                "discount_type": Coupon.DiscountType.PERCENTAGE,
                "value": Decimal("10.00"),
                "min_order_value": Decimal("5000.00"),
                "usage_limit": 100,
            },
        )

        for product in products[:5]:
            Review.objects.get_or_create(
                product=product,
                customer=staff_user,
                title=f"{product.name} exceeded expectations",
                defaults={
                    "content": "Fresh quality, clean packaging, and dependable delivery experience.",
                    "rating": random.randint(4, 5),
                    "is_approved": True,
                    "is_featured": random.choice([True, False]),
                },
            )

        for product in products[:6]:
            InventoryMovement.objects.create(
                product=product,
                variant=product.variants.first(),
                movement_type=random.choice(
                    [InventoryMovement.MovementType.RESTOCK, InventoryMovement.MovementType.ADJUSTMENT]
                ),
                quantity=random.randint(3, 15),
                previous_stock=max(product.stock - 5, 0),
                new_stock=product.stock,
                reference=f"DEMO-STK-{product.id}",
                note="Seeded inventory movement for analytics previews.",
                created_by=staff_user,
            )

        self.stdout.write(self.style.SUCCESS("Dashboard demo data seeded successfully."))
