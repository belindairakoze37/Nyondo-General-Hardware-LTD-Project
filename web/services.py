from decimal import Decimal

from django.db import transaction

from .models import Sale


def apply_payment_deltas_to_sales(deltas):
    combined_deltas = {}
    for sale_id, delta in deltas.items():
        combined_deltas[sale_id] = (
            combined_deltas.get(sale_id, Decimal("0.00")) + delta
        )
    combined_deltas = {
        sale_id: delta
        for sale_id, delta in combined_deltas.items()
        if delta
    }
    if not combined_deltas:
        return

    with transaction.atomic():
        sales = list(
            Sale.objects.select_for_update()
            .filter(pk__in=combined_deltas)
            .order_by("pk")
        )
        found_ids = {sale.pk for sale in sales}
        missing_ids = set(combined_deltas) - found_ids
        if missing_ids:
            missing = ", ".join(str(sale_id) for sale_id in sorted(missing_ids))
            raise Sale.DoesNotExist(f"Sale(s) not found: {missing}")

        for sale in sales:
            sale.amount_paid = (
                sale.amount_paid or Decimal("0.00")
            ) + combined_deltas[sale.pk]
            sale.balance_due = sale.final_total - sale.amount_paid
            sale.is_fully_paid = sale.balance_due <= 0
            sale.save(update_fields=["amount_paid", "balance_due", "is_fully_paid"])
