import sqlite3
from dataclasses import dataclass
from pathlib import Path

from django.apps import apps
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import DEFAULT_DB_ALIAS, transaction


@dataclass(frozen=True)
class ModelSpec:
    label: str
    lookup_fields: tuple[str, ...] = ()


MODEL_SPECS = (
    ModelSpec("accounts.CustomerUser", ("email",)),
    ModelSpec("store.Category", ("slug",)),
    ModelSpec("store.Product", ("slug",)),
    ModelSpec("store.Variant", ("name",)),
    ModelSpec("store.ProductVariant", ("sku",)),
    ModelSpec("store.ProductImage"),
    ModelSpec("pages.BlogCategory", ("slug",)),
    ModelSpec("pages.BlogPost", ("slug",)),
    ModelSpec("cart.Cart"),
    ModelSpec("cart.CartItem"),
    ModelSpec("orders.Order", ("ref_code",)),
    ModelSpec("orders.OrderItem"),
    ModelSpec("orders.Payment", ("reference",)),
    ModelSpec("dashboard.DashboardSetting"),
    ModelSpec("dashboard.InventoryMovement"),
    ModelSpec("dashboard.Coupon", ("code",)),
    ModelSpec("dashboard.Review"),
)


class Command(BaseCommand):
    help = "Compare a legacy sqlite database with the default PostgreSQL database and optionally copy missing rows."

    def add_arguments(self, parser):
        parser.add_argument(
            "--sqlite-path",
            default=str(settings.BASE_DIR / "db.sqlite3"),
            help="Path to the legacy sqlite database file.",
        )
        parser.add_argument(
            "--models",
            nargs="*",
            help="Optional app.Model labels to limit comparison or copy.",
        )
        parser.add_argument(
            "--apply",
            action="store_true",
            help="Copy rows that are missing from PostgreSQL.",
        )

    def handle(self, *args, **options):
        sqlite_path = Path(options["sqlite_path"]).expanduser().resolve()
        if not sqlite_path.exists():
            raise CommandError(f"SQLite file not found: {sqlite_path}")

        default_engine = settings.DATABASES[DEFAULT_DB_ALIAS]["ENGINE"]
        if "postgresql" not in default_engine:
            raise CommandError(
                "The default database must be PostgreSQL before running this reconciliation command."
            )

        selected_specs = self.get_selected_specs(options.get("models") or [])
        self.stdout.write(f"SQLite source: {sqlite_path}")
        self.stdout.write(f"Default target: {settings.DATABASES[DEFAULT_DB_ALIAS]['NAME']}")

        with sqlite3.connect(sqlite_path) as source_connection:
            source_connection.row_factory = sqlite3.Row
            copied_totals = {}

            for spec in selected_specs:
                model = apps.get_model(spec.label)
                copied = self.process_model(
                    source_connection=source_connection,
                    model=model,
                    spec=spec,
                    apply_changes=options["apply"],
                )
                copied_totals[spec.label] = copied

            if options["apply"]:
                self.stdout.write(self.style.SUCCESS("SQLite reconciliation finished."))
                for label, copied in copied_totals.items():
                    self.stdout.write(f"  {label}: copied {copied} row(s)")
            else:
                self.stdout.write(
                    self.style.WARNING("Dry run only. Re-run with --apply to copy missing rows.")
                )

    def get_selected_specs(self, requested_labels):
        if not requested_labels:
            return MODEL_SPECS

        requested = {label.lower() for label in requested_labels}
        selected = [spec for spec in MODEL_SPECS if spec.label.lower() in requested]
        missing = requested - {spec.label.lower() for spec in selected}
        if missing:
            valid = ", ".join(spec.label for spec in MODEL_SPECS)
            raise CommandError(f"Unknown model labels: {', '.join(sorted(missing))}. Valid labels: {valid}")
        return selected

    def process_model(self, source_connection, model, spec, apply_changes):
        table_name = model._meta.db_table
        if not self.sqlite_table_exists(source_connection, table_name):
            self.stdout.write(f"{spec.label}: sqlite table missing ({table_name})")
            return 0

        source_columns = self.get_sqlite_columns(source_connection, table_name)
        source_count = self.sqlite_count(source_connection, table_name)
        target_count = model.objects.using(DEFAULT_DB_ALIAS).count()
        self.stdout.write(f"{spec.label}: sqlite={source_count} postgres={target_count}")

        if source_count == 0:
            self.sync_many_to_many(source_connection, model, apply_changes)
            return 0

        copied = 0
        rows = self.fetch_sqlite_rows(source_connection, model, source_columns)

        with transaction.atomic(using=DEFAULT_DB_ALIAS):
            for row in rows:
                target_object = self.find_existing_target(model, spec.lookup_fields, row)
                if target_object is None and apply_changes:
                    target_object = self.create_target_object(model, row)
                    copied += 1
                elif target_object is None:
                    continue

            self.sync_many_to_many(source_connection, model, apply_changes)

        return copied

    def fetch_sqlite_rows(self, source_connection, model, source_columns):
        field_columns = [
            field.column
            for field in model._meta.local_fields
            if field.column in source_columns
        ]
        if not field_columns:
            return []

        ordered_columns = ", ".join(f'"{column}"' for column in field_columns)
        query = f'SELECT {ordered_columns} FROM "{model._meta.db_table}" ORDER BY "{model._meta.pk.column}"'
        return source_connection.execute(query).fetchall()

    def find_existing_target(self, model, lookup_fields, row):
        pk_column = model._meta.pk.column
        pk_value = row[pk_column] if pk_column in row.keys() else None
        if pk_value is not None:
            existing = model.objects.using(DEFAULT_DB_ALIAS).filter(pk=pk_value).first()
            if existing is not None:
                return existing

        for field_name in lookup_fields:
            field = model._meta.get_field(field_name)
            if field.column not in row.keys():
                continue
            value = row[field.column]
            if value in (None, ""):
                continue
            existing = model.objects.using(DEFAULT_DB_ALIAS).filter(**{field_name: value}).first()
            if existing is not None:
                return existing

        return None

    def create_target_object(self, model, row):
        values = {}
        for field in model._meta.local_fields:
            if field.column not in row.keys():
                continue
            raw_value = row[field.column]
            if raw_value is None:
                values[field.attname] = None
                continue
            if field.many_to_one:
                values[field.attname] = field.target_field.to_python(raw_value)
            else:
                values[field.attname] = field.to_python(raw_value)

        instance = model(**values)
        instance.save(using=DEFAULT_DB_ALIAS, force_insert=True)
        return instance

    def sync_many_to_many(self, source_connection, model, apply_changes):
        for field in model._meta.local_many_to_many:
            through_model = field.remote_field.through
            if not through_model._meta.auto_created:
                continue

            through_table = through_model._meta.db_table
            if not self.sqlite_table_exists(source_connection, through_table):
                continue

            source_column = field.m2m_column_name()
            target_column = field.m2m_reverse_name()
            query = (
                f'SELECT "{source_column}", "{target_column}" '
                f'FROM "{through_table}" ORDER BY "{source_column}", "{target_column}"'
            )

            for source_pk, related_pk in source_connection.execute(query).fetchall():
                target_object = model.objects.using(DEFAULT_DB_ALIAS).filter(pk=source_pk).first()
                if target_object is None:
                    continue
                related_model = field.remote_field.model
                if not related_model.objects.using(DEFAULT_DB_ALIAS).filter(pk=related_pk).exists():
                    continue

                if not apply_changes:
                    continue

                manager = getattr(target_object, field.name)
                if not manager.filter(pk=related_pk).exists():
                    manager.add(related_pk)

    def sqlite_table_exists(self, source_connection, table_name):
        row = source_connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name = ?",
            [table_name],
        ).fetchone()
        return row is not None

    def get_sqlite_columns(self, source_connection, table_name):
        rows = source_connection.execute(f'PRAGMA table_info("{table_name}")').fetchall()
        return {row[1] for row in rows}

    def sqlite_count(self, source_connection, table_name):
        row = source_connection.execute(f'SELECT COUNT(1) FROM "{table_name}"').fetchone()
        return row[0]
