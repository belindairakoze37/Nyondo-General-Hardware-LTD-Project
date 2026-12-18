from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from web.models import Deposit, Payment


class Command(BaseCommand):
    help = "Safely link unlinked deposits to exactly one matching payment."

    def add_arguments(self, parser):
        parser.add_argument(
            "--apply",
            action="store_true",
            help="Apply the links. Without this flag, only a dry run is printed.",
        )

    def handle(self, *args, **options):
        apply_changes = options["apply"]

        with transaction.atomic():
            deposits = list(
                Deposit.objects.select_for_update()
                .filter(payment__isnull=True)
                .select_related("sale")
                .order_by("pk")
            )
            candidates_by_deposit = {}
            skipped = []

            for deposit in deposits:
                if timezone.is_aware(deposit.date):
                    deposit_date = timezone.localtime(deposit.date).date()
                else:
                    deposit_date = deposit.date.date()

                candidates_by_deposit[deposit.pk] = [
                    payment
                    for payment in Payment.objects.filter(
                        sale_id=deposit.sale_id,
                        amount=deposit.amount,
                        deposit__isnull=True,
                    ).order_by("pk")
                    if (payment.method or "").strip().lower()
                    == (deposit.payment_method or "").strip().lower()
                    and payment.payment_date == deposit_date
                ]

            payment_claim_counts = {}
            for candidates in candidates_by_deposit.values():
                if len(candidates) == 1:
                    payment_id = candidates[0].pk
                    payment_claim_counts[payment_id] = payment_claim_counts.get(payment_id, 0) + 1

            plans = []
            for deposit in deposits:
                candidates = candidates_by_deposit[deposit.pk]
                if len(candidates) == 0:
                    skipped.append((deposit.pk, "no match"))
                elif len(candidates) > 1:
                    skipped.append((deposit.pk, "ambiguous match"))
                elif payment_claim_counts[candidates[0].pk] > 1:
                    skipped.append((deposit.pk, "payment matches multiple deposits"))
                else:
                    plans.append((deposit, candidates[0]))

            for deposit, payment in plans:
                self.stdout.write(
                    f"LINK deposit {deposit.pk} -> payment {payment.pk}"
                )
            for deposit_id, reason in skipped:
                self.stdout.write(
                    f"SKIP deposit {deposit_id}: {reason}"
                )

            if apply_changes:
                for deposit, payment in plans:
                    Deposit.objects.filter(pk=deposit.pk, payment__isnull=True).update(
                        payment=payment
                    )
                self.stdout.write(
                    f"APPLIED: {len(plans)} linked, {len(skipped)} skipped"
                )
            else:
                self.stdout.write(
                    f"DRY RUN: {len(plans)} would be linked, "
                    f"{len(skipped)} would be skipped; nothing changed"
                )
