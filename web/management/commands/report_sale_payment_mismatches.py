from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db.models import Sum

from web.models import Payment, Sale


class Command(BaseCommand):
    help = "Report sales whose recorded paid/balance figures differ from payment rows."

    def handle(self, *args, **options):
        mismatches = 0
        for sale in Sale.objects.select_related("customer", "product").order_by("pk"):
            payment_total = (
                Payment.objects.filter(sale=sale).aggregate(total=Sum("amount"))["total"]
                or Decimal("0.00")
            )
            paid_at_sale = sale.amount_paid - payment_total
            expected_balance = sale.final_total - sale.amount_paid
            overpaid = sale.amount_paid > sale.final_total
            balance_mismatch = sale.balance_due != expected_balance

            if overpaid or balance_mismatch:
                mismatches += 1
                self.stdout.write(
                    "MISMATCH "
                    f"sale {sale.pk}: "
                    f"paid_amount={sale.amount_paid or Decimal('0.00'):.2f}, "
                    f"payment_sum={payment_total:.2f}, "
                    f"paid_at_time_of_sale={paid_at_sale:.2f}, "
                    f"balance_due={sale.balance_due or Decimal('0.00'):.2f}, "
                    f"expected_balance={expected_balance:.2f}, "
                    f"final_total={sale.final_total:.2f}, "
                    f"issue={'paid amount exceeds final total' if overpaid else 'balance mismatch'}"
                )

        if mismatches == 0:
            self.stdout.write("OK: no overpaid sales or balance mismatches found")
