from decimal import Decimal
from io import StringIO

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import RequestFactory, TestCase
from django.urls import reverse

from web.admin import PaymentAdmin
from web.models import Customer, Deposit, Payment, Sale, Stock
from web.services import apply_payment_deltas_to_sales


def create_payment_and_apply_delta(sale, amount, method="cash"):
    payment = Payment.objects.create(
        sale=sale,
        amount=amount,
        method=method,
    )
    apply_payment_deltas_to_sales({sale.pk: amount})
    return payment


class DepositEditTestCase(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_superuser(
            username="testadmin",
            email="test@example.com",
            password="testpass",
        )
        self.client.force_login(user)

        self.customer = Customer.objects.create(
            name="Test Customer",
            nin="TEST-NIN-1",
        )
        self.other_customer = Customer.objects.create(
            name="Other Customer",
            nin="TEST-NIN-2",
        )
        self.stock = Stock.objects.create(
            product_name="Test Stock",
            category="hardware",
            quantity=100,
            unit="pcs",
            unit_cost=Decimal("40.00"),
            selling_price=Decimal("100.00"),
        )
        self.sale = Sale.objects.create(
            product=self.stock,
            customer=self.customer,
            quantity_sold=10,
            unit_selling_price=Decimal("100.00"),
            unit_cost_price=Decimal("40.00"),
            transport_fee=Decimal("0.00"),
            amount_paid=Decimal("0.00"),
        )
        self.sale.balance_due = Decimal("900.00")
        self.sale.save(update_fields=["balance_due", "is_fully_paid"])

        self.other_sale = Sale.objects.create(
            product=self.stock,
            customer=self.customer,
            quantity_sold=5,
            unit_selling_price=Decimal("100.00"),
            unit_cost_price=Decimal("40.00"),
            transport_fee=Decimal("0.00"),
            amount_paid=Decimal("0.00"),
        )
        self.other_sale.balance_due = Decimal("300.00")
        self.other_sale.save(update_fields=["balance_due", "is_fully_paid"])
        create_payment_and_apply_delta(
            self.other_sale,
            Decimal("200.00"),
        )

        self.payment = create_payment_and_apply_delta(
            self.sale,
            Decimal("100.00"),
        )
        self.payment.payment_date = self.payment.payment_date
        self.deposit = Deposit.objects.create(
            sale=self.sale,
            payment=self.payment,
            customer_name=self.customer,
            amount=Decimal("100.00"),
            payment_method="cash",
        )

    def post_edit(self, **overrides):
        data = {
            "customer_name": self.customer.pk,
            "sale": self.sale.pk,
            "amount": "100.00",
            "payment_method": "cash",
        }
        data.update(overrides)
        return self.client.post(reverse("edit_deposit", args=[self.deposit.pk]), data)

    def refresh_all(self):
        self.deposit.refresh_from_db()
        self.payment.refresh_from_db()
        self.sale.refresh_from_db()
        self.other_sale.refresh_from_db()

    def test_save_with_same_amount_keeps_balances_unchanged(self):
        response = self.post_edit()
        self.assertRedirects(response, reverse("deposit_list"))
        self.refresh_all()
        self.assertEqual(self.deposit.amount, Decimal("100.00"))
        self.assertEqual(self.sale.amount_paid, Decimal("100.00"))
        self.assertEqual(self.sale.balance_due, Decimal("900.00"))

    def test_increase_replaces_old_amount(self):
        response = self.post_edit(amount="150.00")
        self.assertRedirects(response, reverse("deposit_list"))
        self.refresh_all()
        self.assertEqual(self.deposit.amount, Decimal("150.00"))
        self.assertEqual(self.payment.amount, Decimal("150.00"))
        self.assertEqual(self.sale.amount_paid, Decimal("150.00"))
        self.assertEqual(self.sale.balance_due, Decimal("850.00"))

    def test_reduction_replaces_old_amount(self):
        response = self.post_edit(amount="40.00")
        self.assertRedirects(response, reverse("deposit_list"))
        self.refresh_all()
        self.assertEqual(self.deposit.amount, Decimal("40.00"))
        self.assertEqual(self.payment.amount, Decimal("40.00"))
        self.assertEqual(self.sale.amount_paid, Decimal("40.00"))
        self.assertEqual(self.sale.balance_due, Decimal("960.00"))

    def test_move_updates_both_sales(self):
        response = self.post_edit(sale=self.other_sale.pk)
        self.assertRedirects(response, reverse("deposit_list"))
        self.refresh_all()
        self.assertEqual(self.deposit.sale_id, self.other_sale.pk)
        self.assertEqual(self.payment.sale_id, self.other_sale.pk)
        self.assertEqual(self.sale.amount_paid, Decimal("0.00"))
        self.assertEqual(self.sale.balance_due, Decimal("1000.00"))
        self.assertEqual(self.other_sale.amount_paid, Decimal("300.00"))
        self.assertEqual(self.other_sale.balance_due, Decimal("200.00"))

    def test_amount_too_high_is_rejected(self):
        response = self.post_edit(amount="1000.01")
        self.assertEqual(response.status_code, 200)
        self.assertFormError(response.context["form"], "amount",
                             "Amount cannot exceed the available balance of UGX 1,000.00.")
        self.refresh_all()
        self.assertEqual(self.deposit.amount, Decimal("100.00"))

    def test_customer_sale_mismatch_is_rejected(self):
        response = self.post_edit(
            customer_name=self.other_customer.pk,
            sale=self.other_sale.pk,
        )
        self.assertEqual(response.status_code, 200)
        self.assertFormError(response.context["form"], "sale",
                             "Choose a sale belonging to the selected customer.")

    def test_deposit_without_linked_payment_is_refused(self):
        self.deposit.payment = None
        self.deposit.save(update_fields=["payment"])
        response = self.post_edit(amount="125.00")
        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            "This deposit has no safely linked payment record and cannot be edited.",
        )
        self.deposit.refresh_from_db()
        self.payment.refresh_from_db()
        self.assertEqual(self.deposit.amount, Decimal("100.00"))
        self.assertEqual(self.payment.amount, Decimal("100.00"))

    def test_create_payment_adds_to_existing_sale_paid_amount(self):
        response = self.client.post(reverse("add_payment"), {
            "sale": str(self.sale.pk),
            "amount": "100.00",
            "method": "cash",
        })
        self.assertRedirects(response, reverse("payment_history"))
        self.sale.refresh_from_db()
        self.assertEqual(self.sale.amount_paid, Decimal("200.00"))
        self.assertEqual(self.sale.balance_due, Decimal("800.00"))
        created_deposit = Deposit.objects.filter(
            sale=self.sale,
            amount=Decimal("100.00"),
            payment__isnull=False,
        ).order_by("-pk").first()
        self.assertIsNotNone(created_deposit)
        self.assertEqual(created_deposit.payment.sale_id, self.sale.pk)

    def test_delete_deposit_subtracts_payment_amount(self):
        response = self.client.post(
            reverse("delete_deposit", args=[self.deposit.pk])
        )
        self.assertRedirects(response, reverse("deposit_list"))
        self.sale.refresh_from_db()
        self.assertFalse(Deposit.objects.filter(pk=self.deposit.pk).exists())
        self.assertFalse(Payment.objects.filter(pk=self.payment.pk).exists())
        self.assertEqual(self.sale.amount_paid, Decimal("0.00"))
        self.assertEqual(self.sale.balance_due, Decimal("1000.00"))


class DepositBackfillTestCase(TestCase):
    def setUp(self):
        self.customer = Customer.objects.create(
            name="Backfill Customer",
            nin="BACKFILL-NIN",
        )
        self.stock = Stock.objects.create(
            product_name="Backfill Stock",
            category="hardware",
            quantity=100,
            unit="pcs",
            unit_cost=Decimal("40.00"),
            selling_price=Decimal("100.00"),
        )
        self.sale = Sale.objects.create(
            product=self.stock,
            customer=self.customer,
            quantity_sold=10,
            unit_selling_price=Decimal("100.00"),
            unit_cost_price=Decimal("40.00"),
            transport_fee=Decimal("0.00"),
            amount_paid=Decimal("0.00"),
        )

    def make_deposit_and_payment(self, amount, method="cash", date=None):
        payment = create_payment_and_apply_delta(
            self.sale,
            amount,
            method,
        )
        deposit = Deposit.objects.create(
            sale=self.sale,
            customer_name=self.customer,
            amount=amount,
            payment_method=method,
        )
        if date is not None:
            Payment.objects.filter(pk=payment.pk).update(payment_date=date)
            Deposit.objects.filter(pk=deposit.pk).update(date=date)
        return deposit, payment

    def run_backfill(self):
        output = StringIO()
        call_command("backfill_deposit_payments", "--apply", stdout=output)
        return output.getvalue()

    def test_backfill_links_one_match(self):
        deposit, payment = self.make_deposit_and_payment(
            Decimal("75.00"),
            date="2026-12-18",
        )
        output = self.run_backfill()
        deposit.refresh_from_db()
        self.assertEqual(deposit.payment_id, payment.pk)
        self.assertIn(
            f"LINK deposit {deposit.pk} -> payment {payment.pk}",
            output,
        )

    def test_backfill_skips_no_match(self):
        deposit, payment = self.make_deposit_and_payment(
            Decimal("80.00"),
            method="cash",
        )
        Payment.objects.filter(pk=payment.pk).update(method="mobile_money")
        output = self.run_backfill()
        deposit.refresh_from_db()
        self.assertIsNone(deposit.payment_id)
        self.assertIn(f"SKIP deposit {deposit.pk}: no match", output)

    def test_backfill_skips_ambiguous_match(self):
        deposit = Deposit.objects.create(
            sale=self.sale,
            customer_name=self.customer,
            amount=Decimal("90.00"),
            payment_method="cash",
        )
        for _ in range(2):
            create_payment_and_apply_delta(
                self.sale,
                Decimal("90.00"),
            )
        output = self.run_backfill()
        deposit.refresh_from_db()
        self.assertIsNone(deposit.payment_id)
        self.assertIn(f"SKIP deposit {deposit.pk}: ambiguous match", output)


class CounterPaymentDepositTestCase(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_superuser(
            username="counteradmin",
            email="counter@example.com",
            password="testpass",
        )
        self.client.force_login(user)
        self.customer = Customer.objects.create(
            name="Counter Customer",
            nin="COUNTER-NIN",
        )
        self.stock = Stock.objects.create(
            product_name="Counter Stock",
            category="hardware",
            quantity=100,
            unit="pcs",
            unit_cost=Decimal("20000.00"),
            selling_price=Decimal("33000.00"),
        )

    def create_counter_sale(self, name, amount_paid):
        customer = Customer.objects.create(
            name=name,
            nin=f"{name.upper().replace(' ', '-')}-NIN",
        )
        return Sale.objects.create(
            product=self.stock,
            customer=customer,
            quantity_sold=10,
            unit_selling_price=Decimal("33000.00"),
            unit_cost_price=Decimal("20000.00"),
            transport_fee=Decimal("0.00"),
            amount_paid=amount_paid,
        )

    def create_deposit_for_sale(self, sale, amount):
        response = self.client.post(reverse("add_payment"), {
            "sale": str(sale.pk),
            "amount": str(amount),
            "method": "cash",
        })
        self.assertRedirects(response, reverse("payment_history"))
        return Deposit.objects.get(sale=sale)

    def test_payment_save_does_not_change_sale_totals(self):
        sale = self.create_counter_sale(
            "Direct Payment",
            Decimal("200000.00"),
        )
        Payment.objects.create(
            sale=sale,
            amount=Decimal("50000.00"),
            method="cash",
        )
        sale.refresh_from_db()
        self.assertEqual(sale.amount_paid, Decimal("200000.00"))
        self.assertEqual(sale.balance_due, Decimal("130000.00"))

        apply_payment_deltas_to_sales({sale.pk: Decimal("50000.00")})
        sale.refresh_from_db()
        self.assertEqual(sale.amount_paid, Decimal("250000.00"))
        self.assertEqual(sale.balance_due, Decimal("80000.00"))

    def test_payment_admin_add_edit_delete_and_bulk_delete_use_deltas(self):
        sale = self.create_counter_sale(
            "Admin Payment",
            Decimal("200000.00"),
        )
        payment_admin = PaymentAdmin(Payment, admin.site)
        request = RequestFactory().post("/admin/web/payment/")

        payment = Payment(
            sale=sale,
            amount=Decimal("130000.00"),
            method="cash",
        )
        payment_admin.save_model(request, payment, form=None, change=False)
        sale.refresh_from_db()
        self.assertEqual(sale.amount_paid, Decimal("330000.00"))

        payment.amount = Decimal("100000.00")
        payment_admin.save_model(request, payment, form=None, change=True)
        sale.refresh_from_db()
        self.assertEqual(sale.amount_paid, Decimal("300000.00"))
        self.assertEqual(sale.balance_due, Decimal("30000.00"))

        payment_admin.delete_model(request, payment)
        sale.refresh_from_db()
        self.assertEqual(sale.amount_paid, Decimal("200000.00"))
        self.assertEqual(sale.balance_due, Decimal("130000.00"))

        bulk_payment = Payment(
            sale=sale,
            amount=Decimal("25000.00"),
            method="cash",
        )
        payment_admin.save_model(request, bulk_payment, form=None, change=False)
        payment_admin.delete_queryset(
            request,
            Payment.objects.filter(pk=bulk_payment.pk),
        )
        sale.refresh_from_db()
        self.assertEqual(sale.amount_paid, Decimal("200000.00"))
        self.assertEqual(sale.balance_due, Decimal("130000.00"))

    def test_counter_payment_survives_create_edit_and_delete(self):
        sale = self.create_counter_sale(
            "Counter Sale",
            Decimal("200000.00"),
        )
        self.assertFalse(Payment.objects.filter(sale=sale).exists())
        deposit = self.create_deposit_for_sale(sale, Decimal("130000.00"))

        sale.refresh_from_db()
        self.assertEqual(sale.amount_paid, Decimal("330000.00"))
        self.assertEqual(sale.balance_due, Decimal("0.00"))
        self.assertTrue(sale.is_fully_paid)

        response = self.client.post(
            reverse("edit_deposit", args=[deposit.pk]),
            {
                "customer_name": sale.customer_id,
                "sale": sale.pk,
                "amount": "100000.00",
                "payment_method": "cash",
            },
        )
        self.assertRedirects(response, reverse("deposit_list"))
        sale.refresh_from_db()
        self.assertEqual(sale.amount_paid, Decimal("300000.00"))
        self.assertEqual(sale.balance_due, Decimal("30000.00"))
        self.assertFalse(sale.is_fully_paid)

        response = self.client.post(reverse("delete_deposit", args=[deposit.pk]))
        self.assertRedirects(response, reverse("deposit_list"))
        sale.refresh_from_db()
        self.assertEqual(sale.amount_paid, Decimal("200000.00"))
        self.assertEqual(sale.balance_due, Decimal("130000.00"))
        self.assertFalse(sale.is_fully_paid)

    def test_moving_deposit_preserves_both_counter_payments(self):
        old_sale = self.create_counter_sale(
            "Old Counter Sale",
            Decimal("200000.00"),
        )
        target_sale = self.create_counter_sale(
            "Target Counter Sale",
            Decimal("100000.00"),
        )
        self.assertFalse(Payment.objects.filter(sale__in=[old_sale, target_sale]).exists())
        deposit = self.create_deposit_for_sale(old_sale, Decimal("130000.00"))

        response = self.client.post(
            reverse("edit_deposit", args=[deposit.pk]),
            {
                "customer_name": target_sale.customer_id,
                "sale": target_sale.pk,
                "amount": "130000.00",
                "payment_method": "cash",
            },
        )
        self.assertRedirects(response, reverse("deposit_list"))
        old_sale.refresh_from_db()
        target_sale.refresh_from_db()
        deposit.refresh_from_db()

        self.assertEqual(deposit.sale_id, target_sale.pk)
        self.assertEqual(old_sale.amount_paid, Decimal("200000.00"))
        self.assertEqual(old_sale.balance_due, Decimal("130000.00"))
        self.assertEqual(target_sale.amount_paid, Decimal("230000.00"))
        self.assertEqual(target_sale.balance_due, Decimal("100000.00"))

    def test_mismatch_report_treats_counter_payment_as_informational(self):
        sale = self.create_counter_sale(
            "Report Counter Sale",
            Decimal("200000.00"),
        )
        output = StringIO()
        call_command("report_sale_payment_mismatches", stdout=output)
        self.assertIn("no overpaid sales or balance mismatches found", output.getvalue())

        Sale.objects.filter(pk=sale.pk).update(balance_due=Decimal("120000.00"))
        output = StringIO()
        call_command("report_sale_payment_mismatches", stdout=output)
        report = output.getvalue()
        self.assertIn(f"sale {sale.pk}", report)
        self.assertIn("paid_at_time_of_sale=200000.00", report)
        self.assertIn("issue=balance mismatch", report)

        Sale.objects.filter(pk=sale.pk).update(
            amount_paid=Decimal("340000.00"),
            balance_due=Decimal("-10000.00"),
        )
        output = StringIO()
        call_command("report_sale_payment_mismatches", stdout=output)
        report = output.getvalue()
        self.assertIn("paid_at_time_of_sale=340000.00", report)
        self.assertIn("issue=paid amount exceeds final total", report)
