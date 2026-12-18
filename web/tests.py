from datetime import timedelta
from decimal import Decimal
from io import StringIO

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.middleware.csrf import get_token
from django.test import Client, RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone

from web.admin import PaymentAdmin
from web.models import Customer, Deposit, Payment, Sale, Stock, Supplier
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


class SalesDashboardViewTestCase(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_superuser(
            username="salesdashboardadmin",
            email="salesdashboard@example.com",
            password="testpass",
        )
        self.client.force_login(user)
        customer = Customer.objects.create(
            name="Dashboard Customer",
            nin="SALES-DASHBOARD-1",
        )
        stock = Stock.objects.create(
            product_name="Dashboard Hammer",
            category="hardware",
            quantity=20,
            unit="pcs",
            unit_cost=Decimal("400.00"),
            selling_price=Decimal("1000.00"),
        )
        self.sale = Sale.objects.create(
            product=stock,
            customer=customer,
            quantity_sold=2,
            unit_selling_price=Decimal("1000.00"),
            unit_cost_price=Decimal("400.00"),
            transport_fee=Decimal("300.00"),
            amount_paid=Decimal("0.00"),
        )

    def test_dashboard_renders_live_metrics_recent_sales_and_links(self):
        response = self.client.get(reverse("sale_dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["total_sales_today"], Decimal("2300.00"))
        self.assertEqual(response.context["total_revenue"], Decimal("2300.00"))
        self.assertEqual(response.context["total_transport"], Decimal("300.00"))
        self.assertEqual(response.context["total_transactions"], 1)
        self.assertEqual(response.context["total_profit"], Decimal("1200.00"))
        self.assertEqual(
            response.context["best_selling"]["product__product_name"],
            "Dashboard Hammer",
        )
        self.assertEqual(list(response.context["recent_sales"]), [self.sale])
        self.assertContains(response, "Track your sales performance and business growth.")
        self.assertContains(response, "UGX 2,300")
        self.assertContains(response, "UGX 300")
        self.assertContains(response, "UGX 1,200")
        self.assertContains(response, "Today's Sales")
        self.assertContains(response, "Total Revenue")
        self.assertContains(response, "Transport Fees")
        self.assertContains(response, "Total Sales Transactions")
        self.assertContains(response, "Total Profit")
        self.assertContains(response, "Best Seller")
        self.assertContains(response, "Dashboard Hammer")
        self.assertContains(response, "Recent Transactions")
        self.assertContains(response, "Top Selling Products")
        self.assertContains(response, "Quantity")
        self.assertContains(response, "Transport")
        self.assertContains(response, "Total (UGX)")
        self.assertContains(response, "Date")
        self.assertContains(response, reverse("sale_list"))
        self.assertContains(response, f"{reverse('sale_list')}?sort=top")
        self.assertContains(response, "sale_dashboard.css?v=3")
        self.assertContains(response, 'aria-label="Breadcrumb"')
        self.assertContains(response, '<li class="active">')


class StockDashboardViewTestCase(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_superuser(
            username="stockdashboardadmin",
            email="stockdashboard@example.com",
            password="testpass",
        )
        self.client.force_login(user)
        Supplier.objects.create(
            name="Dashboard Supplier",
            email="supplier@example.com",
            address="Kampala",
            contact="256770000001",
        )
        self.low_stock = Stock.objects.create(
            product_name="Dashboard Low Stock",
            category="hardware",
            quantity=5,
            minimum_stock_level=8,
            reorder_quantity=20,
            unit="pcs",
            unit_cost=Decimal("1000.00"),
            selling_price=Decimal("1500.00"),
        )
        self.out_of_stock = Stock.objects.create(
            product_name="Dashboard Out of Stock",
            category="hardware",
            quantity=0,
            minimum_stock_level=10,
            unit="pcs",
            unit_cost=Decimal("3000.00"),
            selling_price=Decimal("4000.00"),
        )
        self.healthy_stock = Stock.objects.create(
            product_name="Dashboard Healthy Stock",
            category="hardware",
            quantity=20,
            minimum_stock_level=10,
            unit="pcs",
            unit_cost=Decimal("500.00"),
            selling_price=Decimal("800.00"),
        )

    def test_dashboard_renders_live_metrics_alerts_and_actions(self):
        response = self.client.get(reverse("stock_dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["total_value"], Decimal("15000.00"))
        self.assertEqual(response.context["total_stock_items"], 3)
        self.assertEqual(response.context["total_units"], 25)
        self.assertEqual(response.context["low_stock_count"], 1)
        self.assertEqual(response.context["out_of_stock_count"], 1)
        self.assertEqual(response.context["supplier_count"], 1)
        self.assertEqual(
            list(response.context["low_stock"]),
            [self.out_of_stock, self.low_stock],
        )
        self.assertContains(response, 'class="stock-nav-toggle"')
        self.assertContains(response, 'aria-label="Breadcrumb"')
        self.assertContains(response, "UGX 15,000.00")
        self.assertContains(response, "1,000.00")
        self.assertNotContains(response, "1,500.00")
        self.assertContains(response, "Dashboard Low Stock")
        self.assertContains(response, "Dashboard Out of Stock")
        self.assertContains(response, "Minimum 8")
        self.assertContains(response, "Suggested reorder: 20")
        self.assertContains(response, "Low Stock")
        self.assertContains(response, "Out of Stock")
        self.assertContains(response, "Stock Summary")
        self.assertContains(response, "Unit Cost (UGX)")
        self.assertContains(response, "Add Stock")
        self.assertContains(response, reverse("stock_list") + "?status=low")
        self.assertContains(response, reverse("add_stock"))
        self.assertContains(response, reverse("supplier_list"))
        self.assertContains(response, reverse("supplier_credit_list"))
        self.assertContains(response, "stock_dashboard.css?v=1")
        self.assertContains(response, "stock_dashboard.js?v=1")

    def test_low_stock_list_filter_uses_each_products_minimum_level(self):
        response = self.client.get(reverse("stock_list"), {"status": "low"})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Dashboard Low Stock")
        self.assertContains(response, "Dashboard Out of Stock")
        self.assertNotContains(response, "Dashboard Healthy Stock")

    def test_empty_dashboard_displays_zero_metrics_and_empty_alert_state(self):
        Stock.objects.all().delete()
        Supplier.objects.all().delete()

        response = self.client.get(reverse("stock_dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["total_value"], Decimal("0.00"))
        self.assertEqual(response.context["total_stock_items"], 0)
        self.assertEqual(response.context["total_units"], 0)
        self.assertEqual(response.context["low_stock_count"], 0)
        self.assertEqual(response.context["out_of_stock_count"], 0)
        self.assertEqual(response.context["supplier_count"], 0)
        self.assertContains(response, "All stock levels are healthy")


class StockDetailsViewTestCase(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_superuser(
            username="stockdetailsadmin",
            email="stockdetails@example.com",
            password="testpass",
        )
        self.client.force_login(user)
        self.supplier = Supplier.objects.create(
            name="Details Supplier",
            email="details-supplier@example.com",
            address="Kampala",
            contact="256770000003",
        )
        self.due_date = timezone.localdate() + timedelta(days=30)
        self.stock = Stock.objects.create(
            product_name="Iron Bar - 10mm",
            category="steel",
            description="High-tensile reinforcement bar.",
            quantity=12,
            minimum_stock_level=10,
            maximum_stock_level=100,
            reorder_quantity=40,
            unit="pcs",
            unit_cost=Decimal("125.50"),
            selling_price=Decimal("300.00"),
            supplier=self.supplier,
            payment_method="credit",
            credit_due_date=self.due_date,
            is_paid=False,
            notes="Inspect packaging on arrival.",
        )

    def test_details_show_live_product_information_and_actions(self):
        response = self.client.get(
            reverse("stock_details", args=[self.stock.pk])
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["stock"], self.stock)
        self.assertEqual(response.context["stock_value"], Decimal("1506.00"))
        self.assertEqual(response.context["stock_progress_max"], 100)
        self.assertEqual(response.context["stock_progress_value"], 12)
        self.assertEqual(response.context["stock_status_label"], "Low Stock")
        self.assertEqual(response.context["stock_status_class"], "low")
        self.assertFalse(response.context["stock_reorder_warning"])
        self.assertContains(response, "Stock Details")
        self.assertContains(response, "Iron Bar - 10mm")
        self.assertContains(response, "Steel / Iron Bars")
        self.assertContains(response, "High-tensile reinforcement bar.")
        self.assertContains(response, "UGX 1,506")
        self.assertContains(response, "UGX 126")
        self.assertContains(response, "UGX 300")
        self.assertContains(response, self.supplier.name)
        self.assertContains(response, "Credit (Pay Later)")
        self.assertContains(response, "Inspect packaging on arrival.")
        self.assertContains(response, reverse("edit_stock", args=[self.stock.pk]), count=1)
        self.assertContains(response, reverse("stock_list"))
        self.assertContains(response, "stock_details.css?v=1")
        self.assertContains(response, "stock_details.js?v=1")
        self.assertContains(response, 'aria-label="Breadcrumb"')

    def test_statuses_and_progress_use_saved_stock_levels(self):
        expected_statuses = [
            (0, "Out of Stock", "out", "critical"),
            (5, "Critical", "critical", "critical"),
            (20, "Low Stock", "low", "low"),
            (40, "Normal", "normal", "normal"),
            (101, "Overstock", "overstock", "overstock"),
        ]

        for quantity, label, status_class, progress_class in expected_statuses:
            with self.subTest(quantity=quantity):
                stock = Stock.objects.create(
                    product_name="Status Product {0}".format(quantity),
                    category="hardware",
                    quantity=quantity,
                    minimum_stock_level=10,
                    maximum_stock_level=100,
                    unit_cost=Decimal("10.00"),
                    selling_price=Decimal("15.00"),
                )
                response = self.client.get(
                    reverse("stock_details", args=[stock.pk])
                )

                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.context["stock_status_label"], label)
                self.assertEqual(response.context["stock_status_class"], status_class)
                self.assertEqual(response.context["stock_progress_class"], progress_class)
                self.assertEqual(
                    response.context["stock_progress_value"],
                    min(quantity, 100),
                )

    def test_reorder_warning_and_empty_notes_state(self):
        self.stock.quantity = 8
        self.stock.notes = ""
        self.stock.save()

        response = self.client.get(
            reverse("stock_details", args=[self.stock.pk])
        )

        self.assertTrue(response.context["stock_reorder_warning"])
        self.assertContains(response, "At or below the reorder level")
        self.assertContains(response, "No notes recorded for this item.")


class DepositReceiptViewTestCase(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_superuser(
            username="receiptadmin",
            email="receipt@example.com",
            password="testpass",
        )
        self.client.force_login(user)
        self.customer = Customer.objects.create(
            name="Receipt Customer",
            nin="DEPOSIT-RECEIPT-1",
        )
        stock = Stock.objects.create(
            product_name="Deposit Receipt Stock",
            category="hardware",
            quantity=100,
            unit="pcs",
            unit_cost=Decimal("40.00"),
            selling_price=Decimal("100.00"),
        )
        self.sale = Sale.objects.create(
            product=stock,
            customer=self.customer,
            quantity_sold=10,
            unit_selling_price=Decimal("100.00"),
            unit_cost_price=Decimal("40.00"),
            transport_fee=Decimal("0.00"),
            amount_paid=Decimal("350.00"),
        )
        self.deposit = Deposit.objects.create(
            sale=self.sale,
            customer_name=self.customer,
            amount=Decimal("250.00"),
            payment_method="mobile_money",
        )

    def test_receipt_shows_transaction_totals_and_print_actions(self):
        response = self.client.get(
            reverse("deposit_receipt", args=[self.deposit.pk])
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["balance"], Decimal("650.00"))
        self.assertContains(response, f"DEP-{self.deposit.pk}")
        self.assertContains(response, "Receipt Customer")
        self.assertContains(response, "Mobile Money")
        self.assertContains(response, "UGX 250.00")
        self.assertContains(response, "UGX 650.00")
        self.assertContains(response, "Deposit recorded on")
        self.assertContains(response, "deposit_receipt.css?v=2")
        self.assertContains(response, 'onclick="window.print()"')
        self.assertContains(response, '<li class="active">')
        self.assertContains(response, 'aria-label="Breadcrumb"')
        self.assertContains(response, reverse("deposit_list"))


class DepositDashboardViewTestCase(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_superuser(
            username="depositadmin",
            email="deposits@example.com",
            password="testpass",
        )
        self.client.force_login(user)
        self.customer = Customer.objects.create(
            name="Deposit Customer",
            nin="DEPOSIT-DASHBOARD-1",
        )
        stock = Stock.objects.create(
            product_name="Deposit Dashboard Stock",
            category="hardware",
            quantity=10,
            unit="pcs",
            unit_cost=Decimal("500.00"),
            selling_price=Decimal("1000.00"),
        )
        sale = Sale.objects.create(
            product=stock,
            customer=self.customer,
            quantity_sold=1,
            unit_selling_price=Decimal("1000.00"),
            unit_cost_price=Decimal("500.00"),
            amount_paid=Decimal("0.00"),
        )
        Deposit.objects.create(
            sale=sale,
            customer_name=self.customer,
            amount=Decimal("1250000.00"),
            payment_method="cash",
            date=timezone.now(),
        )

    def test_dashboard_shows_dynamic_totals_and_whole_ugx_amounts(self):
        response = self.client.get(reverse("deposit_list"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["deposit_count"], 1)
        self.assertEqual(response.context["total_amount"], Decimal("1250000.00"))
        self.assertEqual(response.context["customer_count"], 1)
        self.assertContains(response, 'aria-label="Breadcrumb"')
        self.assertContains(response, "Deposit Dashboard")
        self.assertContains(response, "UGX 1,250,000")
        self.assertNotContains(response, "UGX 1,250,000.00")
        self.assertContains(response, "deposit_list.css?v=6")
        self.assertContains(response, "Deposit Customer")


class PaymentHistoryViewTestCase(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser(
            username="historyadmin",
            email="history@example.com",
            password="testpass",
        )
        self.client.force_login(self.user)

        self.customer = Customer.objects.create(
            name="Alice Hardware",
            contact="256770000001",
            nin="PAYMENT-HISTORY-1",
        )
        self.other_customer = Customer.objects.create(
            name="Brian Supplies",
            contact="256770000002",
            nin="PAYMENT-HISTORY-2",
        )
        self.stock = Stock.objects.create(
            product_name="History Stock",
            category="hardware",
            quantity=50,
            unit="pcs",
            unit_cost=Decimal("500.00"),
            selling_price=Decimal("1000.00"),
        )
        self.sale = Sale.objects.create(
            product=self.stock,
            customer=self.customer,
            quantity_sold=1,
            unit_selling_price=Decimal("1000.00"),
            unit_cost_price=Decimal("500.00"),
            amount_paid=Decimal("0.00"),
        )
        self.other_sale = Sale.objects.create(
            product=self.stock,
            customer=self.other_customer,
            quantity_sold=1,
            unit_selling_price=Decimal("1000.00"),
            unit_cost_price=Decimal("500.00"),
            amount_paid=Decimal("0.00"),
        )

        today = timezone.localdate()
        self.today_payment = self.make_payment(
            self.sale,
            Decimal("100.00"),
            "cash",
            today,
        )
        self.recent_payment = self.make_payment(
            self.sale,
            Decimal("200.00"),
            "mobile_money",
            today - timedelta(days=2),
        )
        self.old_payment = self.make_payment(
            self.other_sale,
            Decimal("300.00"),
            "bank_transfer",
            today - timedelta(days=10),
        )

    def make_payment(self, sale, amount, method, payment_date):
        payment = create_payment_and_apply_delta(sale, amount, method)
        Payment.objects.filter(pk=payment.pk).update(payment_date=payment_date)
        return payment

    def test_history_shows_database_summary_and_sale_actions(self):
        response = self.client.get(reverse("payment_history"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["total_transactions"], 3)
        self.assertEqual(response.context["total_collected"], Decimal("600.00"))
        self.assertEqual(response.context["active_customers"], 2)
        self.assertContains(response, "Payment History")
        self.assertContains(response, 'aria-label="Breadcrumb"')
        self.assertContains(response, "Track and manage customer payments, monitor collections and review transaction records.")
        self.assertContains(response, reverse("sale_dashboard"))
        self.assertContains(response, '<li class="active">')
        self.assertContains(response, "payment_history.css?v=10")
        self.assertContains(response, "Total Transactions")
        self.assertContains(response, "3")
        self.assertContains(response, "UGX 600")
        self.assertNotContains(response, "UGX 600.00")
        self.assertContains(response, "2")
        self.assertContains(
            response,
            reverse("sale_details", args=[self.sale.pk]),
        )
        self.assertContains(
            response,
            reverse("sale_receipt", args=[self.sale.pk]),
        )
        self.assertNotContains(response, "payment-action--delete")
        self.assertNotContains(response, "payment-delete-dialog")

    def test_customer_name_phone_and_sale_id_search(self):
        by_name = self.client.get(reverse("payment_history"), {"q": "Alice"})
        self.assertContains(by_name, "Alice Hardware")
        self.assertNotContains(by_name, "Brian Supplies")

        by_phone = self.client.get(
            reverse("payment_history"),
            {"q": "256770000002"},
        )
        self.assertContains(by_phone, "Brian Supplies")
        self.assertNotContains(by_phone, "Alice Hardware")

        by_sale_id = self.client.get(
            reverse("payment_history"),
            {"q": str(self.other_sale.pk)},
        )
        self.assertContains(by_sale_id, f"#{self.other_sale.pk}")
        self.assertNotContains(by_sale_id, f"#{self.sale.pk}")

        by_sale_reference = self.client.get(
            reverse("payment_history"),
            {"q": f"Sale #{self.other_sale.pk}"},
        )
        self.assertContains(by_sale_reference, f"#{self.other_sale.pk}")
        self.assertNotContains(by_sale_reference, f"#{self.sale.pk}")

    def test_payment_method_date_filters_and_reset(self):
        by_method = self.client.get(
            reverse("payment_history"),
            {"method": "mobile_money"},
        )
        self.assertContains(by_method, "Alice Hardware")
        self.assertNotContains(by_method, "Brian Supplies")
        self.assertContains(by_method, "Reset filters")

        today = self.client.get(
            reverse("payment_history"),
            {"date_range": "today"},
        )
        self.assertContains(today, "UGX 100")
        self.assertNotContains(today, "UGX 200")

        last_week = self.client.get(
            reverse("payment_history"),
            {"date_range": "last_7_days"},
        )
        self.assertContains(last_week, "Alice Hardware")
        self.assertNotContains(last_week, "Brian Supplies")

    def test_pagination_preserves_active_filters(self):
        for index in range(11):
            self.make_payment(
                self.sale,
                Decimal("10.00"),
                "cash",
                timezone.localdate(),
            )

        response = self.client.get(
            reverse("payment_history"),
            {"method": "cash"},
        )
        self.assertEqual(response.context["page_obj"].number, 1)
        self.assertEqual(response.context["paginator"].count, 12)
        self.assertContains(response, "Showing 1–10 of 12 payments")
        self.assertContains(response, "method=cash&amp;page=2")

        second_page = self.client.get(
            reverse("payment_history"),
            {"method": "cash", "page": "2"},
        )
        self.assertEqual(second_page.context["page_obj"].number, 2)
        self.assertContains(second_page, "method=cash&amp;page=1")

    def test_sale_and_receipt_links_open_existing_views(self):
        sale_details = self.client.get(
            reverse("sale_details", args=[self.sale.pk])
        )
        receipt = self.client.get(reverse("sale_receipt", args=[self.sale.pk]))
        self.assertEqual(sale_details.status_code, 200)
        self.assertEqual(receipt.status_code, 200)

    def test_delete_is_post_only_and_removes_only_selected_payment(self):
        Deposit.objects.create(
            sale=self.sale,
            payment=self.today_payment,
            customer_name=self.customer,
            amount=self.today_payment.amount,
            payment_method=self.today_payment.method,
        )
        delete_url = reverse(
            "delete_payment_history",
            args=[self.today_payment.pk],
        )

        get_response = self.client.get(delete_url)
        self.assertEqual(get_response.status_code, 405)
        self.assertTrue(Payment.objects.filter(pk=self.today_payment.pk).exists())

        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.user)
        csrf_request = RequestFactory().get(reverse("payment_history"))
        csrf_token = get_token(csrf_request)
        csrf_client.cookies["csrftoken"] = csrf_request.META["CSRF_COOKIE"]
        denied_response = csrf_client.post(delete_url, {
            "next": f"{reverse('payment_history')}?q=Alice",
        })
        self.assertEqual(denied_response.status_code, 403)
        self.assertTrue(Payment.objects.filter(pk=self.today_payment.pk).exists())

        response = csrf_client.post(delete_url, {
            "next": f"{reverse('payment_history')}?q=Alice",
        }, HTTP_X_CSRFTOKEN=csrf_token)
        self.assertRedirects(
            response,
            f"{reverse('payment_history')}?q=Alice",
            fetch_redirect_response=False,
        )
        self.assertFalse(Payment.objects.filter(pk=self.today_payment.pk).exists())
        self.assertFalse(
            Deposit.objects.filter(payment_id=self.today_payment.pk).exists()
        )
        self.assertTrue(Payment.objects.filter(pk=self.recent_payment.pk).exists())
        self.assertTrue(Payment.objects.filter(pk=self.old_payment.pk).exists())

        self.sale.refresh_from_db()
        self.assertEqual(self.sale.amount_paid, Decimal("200.00"))
        self.assertEqual(self.sale.balance_due, Decimal("800.00"))

    def test_history_requires_login(self):
        self.client.logout()
        response = self.client.get(reverse("payment_history"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/users/login/", response.url)
