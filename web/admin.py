from django.contrib import admin
from django.db import transaction
from . models import SupplierCredit
from . models import Supplier
from . models import Sale
from . models import Stock
from . models import Customer
from . models import Deposit
from . models import Payment
from .services import apply_payment_deltas_to_sales

# Register your models here.

admin.site.register(Supplier)
admin.site.register(Stock)
admin.site.register(Sale)
admin.site.register(Customer)
admin.site.register(SupplierCredit)
admin.site.register(Deposit)


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    def save_model(self, request, obj, form, change):
        with transaction.atomic():
            old_payment = None
            if change:
                old_payment = Payment.objects.select_for_update().filter(
                    pk=obj.pk
                ).values("sale_id", "amount").first()

            obj.save()
            deltas = {}
            if old_payment:
                deltas[old_payment["sale_id"]] = -old_payment["amount"]
            deltas[obj.sale_id] = deltas.get(obj.sale_id, 0) + obj.amount
            apply_payment_deltas_to_sales(deltas)

    def delete_model(self, request, obj):
        with transaction.atomic():
            payment = Payment.objects.select_for_update().get(pk=obj.pk)
            sale_id = payment.sale_id
            amount = payment.amount
            payment.delete()
            apply_payment_deltas_to_sales({sale_id: -amount})

    def delete_queryset(self, request, queryset):
        with transaction.atomic():
            payments = list(
                queryset.select_for_update().order_by("pk")
            )
            deltas = {}
            for payment in payments:
                deltas[payment.sale_id] = (
                    deltas.get(payment.sale_id, 0) - payment.amount
                )
            if payments:
                Payment.objects.filter(
                    pk__in=[payment.pk for payment in payments]
                ).delete()
                apply_payment_deltas_to_sales(deltas)


