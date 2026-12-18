import datetime
import re
from datetime import timedelta
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Count, DecimalField, ExpressionWrapper, F, Q, Sum
from django.db.models.deletion import ProtectedError
from django.db.models.functions import TruncDate
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from web.forms import (
    AddSaleForm,
    CustomerCreateForm,
    CustomerEditForm,
    DepositEditForm,
    EditSaleForm,
    StockForm,
    SupplierCreditForm,
    SupplierCreditPaymentForm,
    SupplierForm,
)
from web.models import (
    Customer,
    Deposit,
    Payment,
    Sale,
    Stock,
    Supplier,
    SupplierCredit,
    SupplierCreditPayment,
)
from web.services import apply_payment_deltas_to_sales

# Create your views here.

def index(request):
   
    return render(request,"index.html")

    
@login_required
def stock_list(request):
    all_stocks = Stock.objects.select_related("supplier")
    search_query = request.GET.get("q", "").strip()
    category = request.GET.get("category", "").strip()
    low_stock_only = request.GET.get("status") == "low"

    if search_query:
        all_stocks = all_stocks.filter(product_name__icontains=search_query)

    if category:
        all_stocks = all_stocks.filter(category=category)

    if low_stock_only:
        all_stocks = all_stocks.filter(quantity__lte=F("minimum_stock_level"))

    stock_metrics = Stock.objects.aggregate(
        total_items=Count("pk"),
        total_quantity=Sum("quantity"),
        total_value=Sum(
            ExpressionWrapper(
                F("quantity") * F("unit_cost"),
                output_field=DecimalField(max_digits=20, decimal_places=2),
            )
        ),
        low_stock_count=Count(
            "pk",
            filter=Q(quantity__gt=0, quantity__lte=F("minimum_stock_level")),
        ),
    )
    paginator = Paginator(
        all_stocks.order_by("-pk"),
        10,
    )
    page_obj = paginator.get_page(request.GET.get("page"))

    pagination_parameters = request.GET.copy()
    pagination_parameters.pop("page", None)
    pagination_query = pagination_parameters.urlencode()

    low_stock_parameters = pagination_parameters.copy()
    low_stock_parameters["status"] = "low"
    low_stock_query = low_stock_parameters.urlencode()

    all_stock_parameters = pagination_parameters.copy()
    all_stock_parameters.pop("status", None)
    all_stock_query = all_stock_parameters.urlencode()

    context = {
        "stocks": page_obj.object_list,
        "page_obj": page_obj,
        "paginator": paginator,
        "pagination_query": pagination_query,
        "search_query": search_query,
        "selected_category": category,
        "category_choices": Stock.CATEGORY_CHOICES,
        "low_stock_only": low_stock_only,
        "low_stock_query": low_stock_query,
        "all_stock_query": all_stock_query,
        "has_filters": bool(search_query or category or low_stock_only),
        "total_items": stock_metrics["total_items"] or 0,
        "total_quantity": stock_metrics["total_quantity"] or 0,
        "total_stock_value": stock_metrics["total_value"] or Decimal("0.00"),
        "low_stock_count": stock_metrics["low_stock_count"] or 0,
    }

    return render(request, "stock_list.html", context)

@login_required
def add_stock(request):
    if request.method == "POST":
        form = StockForm(request.POST)
        if form.is_valid():
            # Extract key fields for matching existing stock
            product_name = form.cleaned_data['product_name']
            category = form.cleaned_data['category']
            unit_cost = form.cleaned_data['unit_cost']
            selling_price = form.cleaned_data['selling_price']
            quantity_to_add = form.cleaned_data['quantity']
            
            # Try to find an existing stock with matching product details
            try:
                existing_stock = Stock.objects.get(
                    product_name=product_name,
                    category=category,
                    unit_cost=unit_cost,
                    selling_price=selling_price
                )
                # Update existing stock quantity
                existing_stock.quantity += quantity_to_add
                existing_stock.save()
                messages.success(
                    request, 
                    f"Stock quantity updated successfully! New total: {existing_stock.quantity} units"
                )
            except Stock.DoesNotExist:
                # Create new stock record when no matching product exists
                form.save()
                messages.success(request, "New product added to stock successfully!")
            
            return redirect('stock_list')
        else:
            messages.error(request, "Please correct the errors below.")
    else:
        form = StockForm()

    return render(request, "add_stock.html", {"form": form})

@login_required
def edit_stock(request, pk):
    stock = get_object_or_404(Stock, pk=pk)

    if request.method == "POST":
        form = StockForm(request.POST, instance=stock)
        if form.is_valid():
            form.save()
            messages.success(request, "Stock updated successfully")
            return redirect("stock_list")
        messages.error(request, "Please correct the errors below.")
    else:
        form = StockForm(instance=stock)

    return render(request, "edit_stock.html", {
        'stock': stock,
        'form': form
    })


def _supplier_credit_payment_status(stock_id):
    credit_status = SupplierCredit.objects.filter(stock_id=stock_id).aggregate(
        credit_count=Count("pk"),
        outstanding_count=Count(
            "pk",
            filter=Q(amount_paid__lt=F("amount_owed")),
        ),
    )
    if not credit_status["credit_count"]:
        return None
    return credit_status["outstanding_count"] == 0


def _sync_stock_payment_status_from_supplier_credits(stock_id):
    stock = Stock.objects.select_for_update().get(pk=stock_id)
    payment_status = _supplier_credit_payment_status(stock_id)
    if payment_status is not None:
        Stock.objects.filter(pk=stock.pk).update(is_paid=payment_status)
    return payment_status


@login_required
def stock_dashboard(request):
    stock_metrics = Stock.objects.aggregate(
        total_value=Sum(
            ExpressionWrapper(
                F("quantity") * F("unit_cost"),
                output_field=DecimalField(max_digits=20, decimal_places=2),
            )
        ),
        total_items=Count("pk"),
        total_units=Sum("quantity"),
        low_stock_items=Count(
            "pk",
            filter=Q(quantity__gt=0, quantity__lte=F("minimum_stock_level")),
        ),
        out_of_stock_items=Count("pk", filter=Q(quantity=0)),
    )
    low_stock = Stock.objects.filter(
        Q(quantity=0)
        | Q(quantity__gt=0, quantity__lte=F("minimum_stock_level"))
    ).order_by("quantity", "product_name")[:8]
    recent_stocks = Stock.objects.order_by("product_name", "pk")[:7]
    
    context = {
        "total_value": stock_metrics["total_value"] or Decimal("0.00"),
        "total_stock_items": stock_metrics["total_items"] or 0,
        "total_units": stock_metrics["total_units"] or 0,
        "low_stock_count": stock_metrics["low_stock_items"] or 0,
        "out_of_stock_count": stock_metrics["out_of_stock_items"] or 0,
        "supplier_count": Supplier.objects.count(),
        "low_stock": low_stock,
        "stocks": recent_stocks,
    }
    return render(request, "stock_dashboard.html", context)


@login_required
def stock_details(request, pk):
    stock = get_object_or_404(
        Stock.objects.select_related("supplier"),
        pk=pk,
    )
    supplier_credit_payment_status = _supplier_credit_payment_status(stock.pk)
    stock_payment_is_paid = (
        stock.is_paid
        if supplier_credit_payment_status is None
        else supplier_credit_payment_status
    )

    status_details = {
        "critical": ("Critical", "critical"),
        "low": ("Low Stock", "low"),
        "normal": ("Normal", "normal"),
        "overstock": ("Overstock", "overstock"),
    }
    if stock.quantity <= 0:
        stock_status_label, stock_status_class = "Out of Stock", "out"
    else:
        stock_status_label, stock_status_class = status_details.get(
            stock.status,
            ("Normal", "normal"),
        )

    stock_progress_max = max(stock.maximum_stock_level, 1)

    context = {
        "stock": stock,
        "stock_payment_is_paid": stock_payment_is_paid,
        "stock_value": stock.quantity * stock.unit_cost,
        "stock_profit": stock.selling_price - stock.unit_cost,
        "stock_progress_percent": min(
            100,
            max(0, round(stock.quantity * 100 / stock_progress_max)),
        ),
        "stock_progress_max": stock_progress_max,
        "stock_progress_value": min(max(stock.quantity, 0), stock_progress_max),
        "stock_status_label": stock_status_label,
        "stock_status_class": stock_status_class,
        "stock_progress_class": (
            "critical"
            if stock_status_class in ("critical", "out")
            else stock_status_class
        ),
        "stock_reorder_warning": stock.quantity <= stock.minimum_stock_level,
    }
    return render(request, "stock_details.html", context)



@login_required
def supplier_list(request):
    all_suppliers = Supplier.objects.order_by("-pk")
    context = {
        'suppliers':all_suppliers
    }
    return render (request, "supplier_list.html", context)


@login_required
def add_supplier(request):
    if request.method == "POST":
        form = SupplierForm(request.POST)
        if request.FILES:
            form.is_valid()
            form.add_error(None, "File uploads are not allowed for suppliers.")
        elif form.is_valid():
            form.save()
            messages.success(request, "Supplier added successfully")
            return redirect('supplier_list')
        messages.error(request, "Please correct the errors below.")
    else:
        form = SupplierForm()

    return render(request, "add_supplier.html", {"form": form})


@login_required
def edit_supplier(request, pk):
    supplier = get_object_or_404(Supplier, pk=pk)

    if request.method == "POST":
        sent_name = request.POST.get("name")
        sent_email = request.POST.get("email")
        sent_contact = request.POST.get("contact")
        sent_address = request.POST.get("address")

        phone_pattern = r'^(\+256|256|0)7\d{8}$'

        if not re.match(phone_pattern, sent_contact):
            messages.error(request, "Enter a valid Ugandan phone number.")

            context = {
                "supplier": supplier,
                "form_data": request.POST
            }

            return render(request, "edit_supplier.html", context)

        supplier.name = sent_name
        supplier.email = sent_email
        supplier.contact = sent_contact
        supplier.address = sent_address

        supplier.save()

        messages.success(request, "Supplier updated successfully")
        return redirect('supplier_list')

    return render(request, "edit_supplier.html", {"supplier": supplier})
    
@login_required
def delete_supplier(request,pk):
    supplier = get_object_or_404(Supplier, pk=pk)
    supplier.delete()
    return redirect('supplier_list')



@login_required
def supplier_credit_list(request):

    credits = SupplierCredit.objects.select_related(
        "supplier",
        "stock",
    ).order_by("-id")
    paginator = Paginator(credits, 10)
    page_obj = paginator.get_page(request.GET.get("page"))

    total_credit = SupplierCredit.objects.aggregate(
        total=Sum('amount_owed')
    )['total'] or 0

    total_paid = SupplierCredit.objects.aggregate(
        total=Sum('amount_paid')
    )['total'] or 0

    total_balance = total_credit - total_paid

    context = {
        "credits": page_obj.object_list,
        "page_obj": page_obj,
        "paginator": paginator,
        "today": timezone.localdate(),
        "total_credit": total_credit,
        "total_paid": total_paid,
        "total_balance": total_balance,
    }

    return render( request, "supplier_credit_list.html", context)


@login_required
def add_supplier_credit(request):

    if request.method == "POST":
        form = SupplierCreditForm(request.POST)
        if form.is_valid():
            with transaction.atomic():
                credit = form.save()
                if credit.amount_paid > Decimal("0"):
                    SupplierCreditPayment.objects.create(
                        supplier_credit=credit,
                        amount=credit.amount_paid,
                    )
                _sync_stock_payment_status_from_supplier_credits(
                    credit.stock_id
                )
            messages.success(request, "Supplier credit added successfully")
            return redirect('supplier_credit_list')
        messages.error(request, "Please correct the errors below.")
    else:
        form = SupplierCreditForm()

    context = {
        "form": form
    }

    return render( request, "add_supplier_credit.html", context)


@login_required
def pay_supplier_credit(request, credit_id):

    if request.method == "POST":
        with transaction.atomic():
            credit = get_object_or_404(
                SupplierCredit.objects.select_for_update(),
                id=credit_id,
            )
            form = SupplierCreditPaymentForm(request.POST, credit=credit)
            if credit.is_cleared or credit.balance <= Decimal("0"):
                messages.error(
                    request,
                    "This supplier credit has no outstanding balance.",
                )
            elif form.is_valid():
                payment_amount = form.cleaned_data["payment"]
                credit.amount_paid += payment_amount
                credit.save(update_fields=["amount_paid", "is_cleared"])
                SupplierCreditPayment.objects.create(
                    supplier_credit=credit,
                    amount=payment_amount,
                )
                _sync_stock_payment_status_from_supplier_credits(
                    credit.stock_id
                )
                messages.success(
                    request,
                    f"Supplier credit payment of UGX {payment_amount:,.2f} saved successfully.",
                )
                return redirect("supplier_credit_list")
            else:
                messages.error(request, "Please correct the errors below.")
    else:
        credit = get_object_or_404(
            SupplierCredit.objects.select_related("supplier", "stock"),
            id=credit_id,
        )
        form = SupplierCreditPaymentForm(credit=credit)

    context = {
        "credit": credit,
        "form": form
    }

    return render(request, "pay_supplier_credit.html", context)


@login_required
def supplier_credit_detail(request, credit_id):

    credit = get_object_or_404(
        SupplierCredit.objects.select_related("supplier", "stock"),
        id=credit_id
    )

    payment_progress = Decimal("0.00")
    if credit.amount_owed > Decimal("0"):
        payment_progress = min(
            max(
                credit.amount_paid / credit.amount_owed * Decimal("100"),
                Decimal("0"),
            ),
            Decimal("100"),
        )

    context = {
        "credit": credit,
        "payments": credit.payments.all(),
        "payment_progress": payment_progress,
        "today": timezone.localdate(),
    }

    return render( request, "supplier_credit_detail.html", context)



@login_required
def customer_list(request):
    search_query = request.GET.get("q", "").strip()
    all_customers = Customer.objects.all().order_by("name", "pk")
    if search_query:
        all_customers = all_customers.filter(
            Q(name__icontains=search_query)
            | Q(email__icontains=search_query)
            | Q(nin__icontains=search_query)
            | Q(contact__icontains=search_query)
        ).distinct()

    customers_page = Paginator(all_customers, 12).get_page(request.GET.get("page"))
    contact_count = Customer.objects.filter(
        Q(contact__isnull=False) & ~Q(contact="")
        | Q(email__isnull=False) & ~Q(email="")
    ).count()
    outstanding_credit_count = (
        Sale.objects.filter(
            is_fully_paid=False,
            balance_due__gt=Decimal("0.00"),
            customer__isnull=False,
        )
        .values("customer_id")
        .distinct()
        .count()
    )
    context = {
        "customers": customers_page,
        "search_query": search_query,
        "total_customers": Customer.objects.count(),
        "customers_with_contact": contact_count,
        "customers_with_credit": outstanding_credit_count,
    }
    return render(request, "customer_list.html", context)


@login_required
def add_customer(request):
    if request.method == "POST":
        form = CustomerCreateForm(request.POST)
        if form.is_valid():
            try:
                with transaction.atomic():
                    form.save()
            except IntegrityError:
                form.add_error("nin", "A customer with this NIN already exists.")
            else:
                messages.success(request, "Customer registered successfully.")
                return redirect("customer_list")

        messages.error(request, "Please correct the highlighted fields and try again.")
    else:
        form = CustomerCreateForm()

    return render(request, "add_customer.html", {"form": form})


@login_required
def edit_customer(request,pk):
    customer = get_object_or_404(Customer,pk=pk)
    if request.method == "POST":
        form = CustomerEditForm(request.POST, instance=customer)
        if form.is_valid():
            form.save()
            messages.success(request, "Customer information updated successfully.")
            return redirect("customer_list")
        messages.error(request, "Please correct the highlighted fields and try again.")
    else:
        form = CustomerEditForm(instance=customer)

    return render(request, "edit_customer.html", {"customer": customer, "form": form})


@login_required
@require_POST
def delete_customer(request,pk):
    customer = get_object_or_404(Customer, pk=pk)
    if Sale.objects.filter(customer=customer).exists() or Deposit.objects.filter(customer_name=customer).exists():
        messages.error(
            request,
            "This customer has sales or deposit history and cannot be deleted. The financial records have been preserved.",
        )
        return redirect("customer_list")

    try:
        customer.delete()
    except ProtectedError:
        messages.error(
            request,
            "This customer has linked records that prevent deletion. The customer and its history have been preserved.",
        )
        return redirect("customer_list")

    messages.success(request, "Customer deleted successfully.")
    return redirect('customer_list')




@login_required
def sale_list(request):
    all_sales = Sale.objects.select_related("customer", "product").order_by("-sale_date", "-pk")

    search_query = request.GET.get("q", "").strip()
    status_filter = request.GET.get("status", "").strip().lower()

    if search_query:
        all_sales = all_sales.filter(
            Q(customer__name__icontains=search_query)
            | Q(product__product_name__icontains=search_query)
        )

    if status_filter == "paid":
        all_sales = all_sales.filter(is_fully_paid=True)
    elif status_filter == "pending":
        all_sales = all_sales.filter(is_fully_paid=False)

    summary = Sale.objects.aggregate(
        total_sales=Sum("final_total"),
        amount_paid=Sum("amount_paid"),
        balance_due=Sum("balance_due"),
        pending_count=Count("pk", filter=Q(is_fully_paid=False)),
    )

    from django.core.paginator import Paginator
    sales_page = Paginator(all_sales, 12).get_page(request.GET.get("page"))
    context = {
        "sales": sales_page,
        "page_obj": sales_page,
        "search_query": search_query,
        "status_filter": status_filter,
        "summary": summary,
    }
    return render(request, "sale_list.html", context)


@login_required
def add_sale(request):
    customers = Customer.objects.all()
    stocks = Stock.objects.all()
    profile = getattr(request.user, "profile", None)
    can_view_cost = request.user.is_superuser or getattr(profile, "role", None) in {"admin", "store_manager"}
    

    if request.method == "POST":
        form = AddSaleForm(request.POST)
        if form.is_valid():
            customer = form.cleaned_data["customer"]
            product = form.cleaned_data["product"]
            sent_is_fully_paid = form.cleaned_data["is_fully_paid"]
            quantity_sold = form.cleaned_data["quantity_sold"]


            newSale = Sale()
            newSale.customer = customer
            newSale.payment_method = form.cleaned_data["payment_method"]
            newSale.product = product
            newSale.due_date = form.cleaned_data["due_date"]
            newSale.sold_by = form.cleaned_data["sold_by"]
            newSale.distance_km = form.cleaned_data["distance_km"]

        
            newSale.quantity_sold = quantity_sold

    
            newSale.unit_selling_price = product.selling_price
            newSale.unit_cost_price = product.unit_cost
            newSale.notes = form.cleaned_data["notes"]

        
            newSale.amount_paid = form.cleaned_data["amount_paid"]

            total_amount = newSale.quantity_sold * newSale.unit_selling_price

    
            if newSale.distance_km <= 10 and total_amount >= 500000:
                newSale.transport_fee = 0
            else:
                newSale.transport_fee = 30000

        
            newSale.save()

        
            if sent_is_fully_paid:
                newSale.amount_paid = newSale.final_total
                newSale.balance_due = 0
                newSale.is_fully_paid = True

        
            else:
                newSale.balance_due = newSale.final_total - newSale.amount_paid

            
                if newSale.balance_due <= 0:
                    newSale.is_fully_paid = True
                    newSale.balance_due = 0
                else:
                    newSale.is_fully_paid = False

            newSale.save()

            messages.success(request, "Sale added successfully")
            return redirect('sale_list')
        messages.error(request, "Please correct the errors below.")
    else:
        form = AddSaleForm()

    context = {
        "customers": customers,
        "stocks": stocks,
        "form": form,
        "can_view_cost": can_view_cost,
    }

    return render(request, "add_sale.html", context)


@login_required
def edit_sale(request,pk):
    profile = getattr(request.user, "profile", None)
    can_view_cost = request.user.is_superuser or getattr(profile, "role", None) in {"admin", "store_manager"}
    kampala = ZoneInfo("Africa/Kampala")
    sale = get_object_or_404(Sale.objects.select_related("customer", "product"), pk=pk)
    customers = Customer.objects.all()
    stocks = Stock.objects.all()
    stock_options = [
        {
            "stock": stock,
            "available": stock.quantity + (sale.quantity_sold if stock.pk == sale.product_id else 0),
        }
        for stock in stocks
    ]

    if request.method == "POST":
        form = EditSaleForm(request.POST, can_view_cost=can_view_cost)
        if form.is_valid():
            saved = False
            with transaction.atomic():
                sale = get_object_or_404(
                    Sale.objects.select_for_update(), pk=pk
                )
                old_product = Stock.objects.select_for_update().get(pk=sale.product_id)
                new_product_id = form.cleaned_data["product"].pk
                new_product = old_product if new_product_id == old_product.pk else Stock.objects.select_for_update().get(pk=new_product_id)
                new_quantity = form.cleaned_data["quantity_sold"]
                available_for_edit = new_product.quantity + (sale.quantity_sold if new_product.pk == old_product.pk else 0)

                if new_quantity > available_for_edit:
                    form.add_error(
                        "quantity_sold",
                        f"Only {available_for_edit} units are available for this sale.",
                    )
                else:
                    if new_product.pk == old_product.pk:
                        old_product.quantity += sale.quantity_sold - new_quantity
                        old_product.save()
                    else:
                        old_product.quantity += sale.quantity_sold
                        old_product.save()
                        new_product.quantity -= new_quantity
                        new_product.save()

                    sale.customer = form.cleaned_data["customer"]
                    sale.product = new_product
                    sale.quantity_sold = new_quantity
                    sale.unit_selling_price = form.cleaned_data["unit_selling_price"]
                    if can_view_cost:
                        sale.unit_cost_price = form.cleaned_data["unit_cost_price"]
                    sale.distance_km = form.cleaned_data["distance_km"]
                    sale.payment_method = form.cleaned_data["payment_method"]
                    sale.sold_by = form.cleaned_data["sold_by"]
                    submitted_sale_date = form.cleaned_data["sale_date"]
                    if submitted_sale_date:
                        existing_local_time = timezone.localtime(sale.sale_date, kampala).time()
                        sale.sale_date = datetime.datetime.combine(
                            submitted_sale_date.date(), existing_local_time
                        ).replace(tzinfo=kampala)
                    sale.due_date = form.cleaned_data["due_date"]
                    sale.amount_paid = form.cleaned_data["amount_paid"]
                    sale.notes = form.cleaned_data["notes"]
                    sale.is_fully_paid = form.cleaned_data["is_fully_paid"]

                    if sale.distance_km <= 10 and sale.quantity_sold * sale.unit_selling_price >= 500000:
                        sale.transport_fee = 0
                    else:
                        sale.transport_fee = 30000

                    sale.save()
                    saved = True

            if saved:
                messages.success(request, "Sale updated successfully")
                return redirect('sale_list')
    else:
        form = EditSaleForm(initial={
            "customer": sale.customer,
            "product": sale.product,
            "quantity_sold": sale.quantity_sold,
            "unit_selling_price": sale.unit_selling_price,
            "unit_cost_price": sale.unit_cost_price,
            "payment_method": sale.payment_method,
            "distance_km": sale.distance_km,
            "amount_paid": sale.amount_paid,
            "sale_date": sale.sale_date and timezone.localtime(sale.sale_date, kampala).date(),
            "due_date": sale.due_date and sale.due_date.date(),
            "sold_by": sale.sold_by,
            "notes": sale.notes,
            "is_fully_paid": sale.is_fully_paid,
        }, can_view_cost=can_view_cost)

    context = {
        "customers":customers,
        "stocks":stocks,
        "stock_options": stock_options,
        "sale":sale,
        "form": form,
        "can_view_cost": can_view_cost,
    }

    return render(request,"edit_sale.html", context)


@login_required
def sale_dashboard(request):
    all_sale = Sale.objects.all()
    recent_sales = Sale.objects.all().order_by('-sale_date')[:10]
    current_date = datetime.date.today()
    total_revenue = Sale.objects.aggregate(
        total=Sum('final_total')
    )['total'] or 0

    total_transport = Sale.objects.aggregate(
        total=Sum('transport_fee')
    )['total'] or 0
    sales_date = timezone.now().date()
    today_sales = Sale.objects.filter(
    sale_date__date=sales_date
    ).aggregate(
    total=Sum('final_total')
    )['total'] or 0


    total_transactions = Sale.objects.aggregate(
        total=Count('id')
    )['total'] or 0

    best_selling = (
    Sale.objects
    .values('product__product_name')
    .annotate(total_sold=Sum('quantity_sold'))
    .order_by('-total_sold')
    .first()
    )

    top_products = (
    Sale.objects
    .values('product__product_name')
    .annotate(
        total_sold=Sum('quantity_sold'),
        total_revenue=Sum('final_total')
    )
    .order_by('-total_sold')[:5]
)

    total_profit = 0 
    for sale in all_sale:
        total_profit += Decimal(sale.profit)
    quantity_sold = Sale.objects.aggregate(total=Sum('quantity_sold'))['total'] or 0

    context = {
        "current_date": current_date,
        "recent_sales":recent_sales,
        "total_transactions":total_transactions,
        "total_profit":total_profit,
        "total_transport":total_transport,
        "quantity_sold":quantity_sold,
        "date":current_date,
        "total_revenue":total_revenue,
        "total_sales_today": today_sales,
        "best_selling":best_selling,
        "top_products":top_products
    }

    return render(request,"sale_dashboard.html", context)


@login_required
def credit_list(request):
    kampala = ZoneInfo("Africa/Kampala")
    today = timezone.localdate(timezone=kampala)
    day_start = datetime.datetime.combine(today, datetime.time.min, tzinfo=kampala)
    week_end = datetime.datetime.combine(today + timedelta(days=7), datetime.time.min, tzinfo=kampala)

    open_sales = Sale.objects.filter(
        is_fully_paid=False,
        balance_due__gt=Decimal("0.00"),
    ).select_related("customer", "product")

    search_query = request.GET.get("q", "").strip()
    status_filter = request.GET.get("status", "all").strip().lower()
    sort_by = request.GET.get("sort", "due")
    if search_query:
        search = Q(customer__name__icontains=search_query) | Q(
            customer__contact__icontains=search_query
        ) | Q(product__product_name__icontains=search_query)
        if search_query.isdigit():
            search |= Q(pk=int(search_query))
        open_sales = open_sales.filter(search)

    if status_filter == "overdue":
        open_sales = open_sales.filter(due_date__lt=day_start)
    elif status_filter == "due_soon":
        open_sales = open_sales.filter(due_date__gte=day_start, due_date__lt=week_end)
    elif status_filter == "upcoming":
        open_sales = open_sales.filter(due_date__gte=week_end)
    elif status_filter == "no_date":
        open_sales = open_sales.filter(due_date__isnull=True)
    else:
        status_filter = "all"

    if sort_by == "balance":
        open_sales = open_sales.order_by("-balance_due", "due_date", "-sale_date")
    elif sort_by == "recent":
        open_sales = open_sales.order_by("-sale_date", "-pk")
    else:
        sort_by = "due"
        open_sales = open_sales.order_by(F("due_date").asc(nulls_last=True), "-balance_due", "-sale_date")

    outstanding_summary = Sale.objects.filter(
        is_fully_paid=False,
        balance_due__gt=Decimal("0.00"),
    )
    overdue_sales = outstanding_summary.filter(due_date__lt=day_start)
    total_outstanding = outstanding_summary.aggregate(total=Sum("balance_due"))["total"] or Decimal("0.00")
    customer_count = outstanding_summary.exclude(customer__isnull=True).values("customer_id").distinct().count()

    from django.core.paginator import Paginator
    credit_sales = Paginator(open_sales, 20).get_page(request.GET.get("page"))
    for sale in credit_sales:
        sale.credit_due_date = timezone.localtime(sale.due_date, kampala).date() if sale.due_date else None
        if sale.credit_due_date and sale.credit_due_date < today:
            sale.credit_status = "Overdue"
            sale.credit_status_class = "overdue"
        elif sale.credit_due_date and sale.credit_due_date <= today + timedelta(days=7):
            sale.credit_status = "Due soon"
            sale.credit_status_class = "due-soon"
        elif sale.credit_due_date:
            sale.credit_status = "Not yet due"
            sale.credit_status_class = "upcoming"
        else:
            sale.credit_status = "No due date"
            sale.credit_status_class = "no-date"

    context = {
        "credit_sales":credit_sales,
        "today":today,
        "customer_count":customer_count,
        "total_outstanding":total_outstanding,
        "overdue_count":overdue_sales.count(),
        "search_query":search_query,
        "status_filter":status_filter,
        "sort_by":sort_by,
    }
    return render(request, "customer_credit_list.html", context)


@login_required
def sale_details(request,pk):
    sale = get_object_or_404(
        Sale.objects.select_related("customer", "product"), pk=pk
    )
    kampala = ZoneInfo("Africa/Kampala")
    local_sale_time = timezone.localtime(sale.sale_date, kampala)
    today_kampala = timezone.localdate(timezone=kampala)
    due_date_local = timezone.localtime(sale.due_date, kampala).date() if sale.due_date else None
    balance_due = sale.balance_due or Decimal("0.00")
    if balance_due <= 0:
        payment_status = "Paid"
        payment_status_class = "paid"
    elif due_date_local and due_date_local < today_kampala:
        payment_status = "Overdue"
        payment_status_class = "overdue"
    elif (sale.amount_paid or Decimal("0.00")) > 0:
        payment_status = "Partially Paid"
        payment_status_class = "partial"
    else:
        payment_status = "Pending Payment"
        payment_status_class = "pending"

    profile = getattr(request.user, "profile", None)
    can_view_cost = request.user.is_superuser or getattr(profile, "role", None) in {"admin", "store_manager"}
    context = {
        "sale": sale,
        "local_sale_time": local_sale_time,
        "due_date_local": due_date_local,
        "balance_due_display": max(balance_due, Decimal("0.00")),
        "payment_status": payment_status,
        "payment_status_class": payment_status_class,
        "can_view_cost": can_view_cost,
    }
    return render(request,"sale_details.html",context)


@login_required
def sale_receipt(request, pk):
    sale = get_object_or_404(
        Sale.objects.select_related("customer", "product"), pk=pk
    )
    kampala = ZoneInfo("Africa/Kampala")
    local_sale_time = timezone.localtime(sale.sale_date, kampala)
    today_kampala = timezone.localdate(timezone=kampala)
    due_date_local = (
        timezone.localtime(sale.due_date, kampala).date()
        if sale.due_date else None
    )
    balance_due = sale.balance_due or Decimal("0.00")
    if balance_due <= 0:
        payment_status = "Paid"
        payment_status_class = "paid"
    elif due_date_local and due_date_local < today_kampala:
        payment_status = "Overdue"
        payment_status_class = "overdue"
    elif (sale.amount_paid or Decimal("0.00")) > 0:
        payment_status = "Partially Paid"
        payment_status_class = "partial"
    else:
        payment_status = "Pending Payment"
        payment_status_class = "pending"

    context = {
        "sale": sale,
        "receipt_type": "sale",
        "local_sale_time": local_sale_time,
        "payment_status": payment_status,
        "payment_status_class": payment_status_class,
        "business": {
            "name": "Nyondo General Hardware",
            "location": "Nansana, Kampala",
            "phone": "+256781714327",
        },
    }
    return render(request, "sale_receipt.html", context)


@login_required
def payment(request):
    return render(request, "payment.html")


@login_required
def add_payment(request):
    sales = Sale.objects.filter(
        is_fully_paid=False,
        balance_due__gt=Decimal("0.00"),
    ).select_related("customer", "product").order_by("due_date", "sale_date")
    selected_sale_id = request.GET.get("sale", "")
    amount_value = ""
    method_value = "cash"

    if request.method == "POST":
        selected_sale_id = request.POST.get("sale", "")
        amount_value = request.POST.get("amount", "")
        method_value = request.POST.get("method", "cash")
        _selected_sale = None
        error_message = None

        with transaction.atomic():
            sale = Sale.objects.select_for_update().filter(
                id=selected_sale_id
            ).select_related("customer", "product").first()

            if sale is None:
                error_message = "Choose a valid sale before recording a payment."
            elif sale.is_fully_paid or (sale.balance_due or Decimal("0.00")) <= 0:
                error_message = "This sale has no outstanding balance to pay."
            else:
                try:
                    amount = Decimal(amount_value)
                except (InvalidOperation, TypeError, ValueError):
                    amount = None

                valid_methods = dict(Payment.PAYMENT_METHOD_CHOICES)
                if amount is None or not amount.is_finite() or amount <= 0:
                    error_message = "Enter a valid payment amount greater than zero."
                elif amount.as_tuple().exponent < -2 or amount.adjusted() >= 10:
                    error_message = "Enter a supported amount with no more than two decimal places."
                elif amount > sale.balance_due:
                    error_message = "Payment cannot exceed the outstanding balance."
                elif method_value not in valid_methods:
                    error_message = "Choose a valid payment method."
                else:
                    payment = Payment(
                        sale=sale,
                        amount=amount,
                        method=method_value,
                    )
                    payment.save()
                    apply_payment_deltas_to_sales({sale.pk: amount})

                    Deposit.objects.create(
                        customer_name=sale.customer,
                        amount=payment.amount,
                        sale=sale,
                        payment=payment,
                        payment_method=payment.method,
                    )

        if error_message:
            messages.error(request, error_message)
            context = {
                "sales": sales,
                "selected_sale_id": selected_sale_id,
                "amount_value": amount_value,
                "method_value": method_value,
            }
            return render(request, "add_payment.html", context, status=400)

        messages.success(request, "Payment recorded successfully.")
        return redirect('payment_history')

    context = {
        "sales": sales,
        "selected_sale_id": selected_sale_id,
        "amount_value": amount_value,
        "method_value": method_value,
    }

    return render(request, "add_payment.html", context)


@login_required
def payment_history(request):
    today = timezone.localdate()
    query = request.GET.get("q", "").strip()
    selected_method = request.GET.get("method", "").strip()
    selected_date_range = request.GET.get("date_range", "all").strip()

    payments = Payment.objects.select_related(
        "sale",
        "sale__customer",
    ).order_by("-payment_date", "-pk")
    if query:
        sale_id_match = re.fullmatch(
            r"(?:sale\s*#?\s*)?(\d+)",
            query,
            flags=re.IGNORECASE,
        )
        if sale_id_match and Sale.objects.filter(
            pk=int(sale_id_match.group(1))
        ).exists():
            payments = payments.filter(sale_id=int(sale_id_match.group(1)))
        else:
            payments = payments.filter(
                Q(sale__customer__name__icontains=query)
                | Q(sale__customer__contact__icontains=query)
            )

    valid_methods = dict(Payment.PAYMENT_METHOD_CHOICES)
    if selected_method not in valid_methods:
        selected_method = ""
    if selected_method:
        payments = payments.filter(method=selected_method)

    date_ranges = {
        "all": "All dates",
        "today": "Today",
        "last_7_days": "Last 7 days",
        "this_month": "This month",
    }
    if selected_date_range not in date_ranges:
        selected_date_range = "all"
    if selected_date_range == "today":
        payments = payments.filter(payment_date=today)
    elif selected_date_range == "last_7_days":
        payments = payments.filter(
            payment_date__gte=today - timedelta(days=6),
            payment_date__lte=today,
        )
    elif selected_date_range == "this_month":
        payments = payments.filter(payment_date__gte=today.replace(day=1))

    paginator = Paginator(payments, 10)
    page_obj = paginator.get_page(request.GET.get("page"))
    filter_params = request.GET.copy()
    filter_params.pop("page", None)
    payment_totals = Payment.objects.aggregate(total_collected=Sum("amount"))
    context = {
        "payments": page_obj.object_list,
        "page_obj": page_obj,
        "paginator": paginator,
        "page_range": paginator.get_elided_page_range(page_obj.number),
        "page_ellipsis": paginator.ELLIPSIS,
        "filter_query": filter_params.urlencode(),
        "query": query,
        "selected_method": selected_method,
        "selected_date_range": selected_date_range,
        "payment_methods": Payment.PAYMENT_METHOD_CHOICES,
        "date_ranges": date_ranges,
        "total_transactions": Payment.objects.count(),
        "total_collected": payment_totals["total_collected"] or Decimal("0.00"),
        "active_customers": Payment.objects.filter(
            sale__customer__isnull=False,
        ).values("sale__customer_id").distinct().count(),
    }

    return render(
        request,
        "payment_history.html",
        context
    )


@login_required
@require_POST
def delete_payment_history(request, pk):
    return_url = request.POST.get("next", "")
    error_message = None

    with transaction.atomic():
        payment = get_object_or_404(
            Payment.objects.select_for_update(),
            pk=pk,
        )
        sale = Sale.objects.select_for_update().get(pk=payment.sale_id)
        deposit = Deposit.objects.select_for_update().filter(
            payment_id=payment.pk
        ).first()

        if deposit and (
            deposit.sale_id != sale.pk
            or deposit.amount != payment.amount
            or deposit.payment_method != payment.method
        ):
            error_message = (
                "The linked deposit does not match this payment, so neither record was changed."
            )
        else:
            if deposit:
                deposit.delete()
            payment.delete()
            apply_payment_deltas_to_sales({sale.pk: -payment.amount})

    if error_message:
        messages.error(request, error_message)
    else:
        messages.success(request, "Payment deleted successfully.")

    if not url_has_allowed_host_and_scheme(
        return_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return redirect("payment_history")
    return redirect(return_url)


@login_required
def deposit_receipt(request, pk):
    deposit = get_object_or_404(Deposit, pk=pk)

    sale = deposit.sale
    sale_total = sale.final_total or Decimal(0)
    paid_amount = sale.amount_paid or Decimal(0)

    balance = sale_total - paid_amount
    context = {
        "deposit": deposit,
        "sale": sale,
        "balance": balance,
        "sale_total": sale_total,
        "paid_amount": paid_amount,
    }

    return render(request, "deposit_receipt.html", context)

   
@login_required
def deposit_list(request):
    all_deposits = Deposit.objects.select_related("customer_name", "sale").order_by("-date", "-pk")
    deposits = all_deposits
    query = request.GET.get("q", "").strip()
    method = request.GET.get("method", "").strip()
    date_from = request.GET.get("date_from", "").strip()
    date_to = request.GET.get("date_to", "").strip()

    if query:
        deposits = deposits.filter(customer_name__name__icontains=query)
    valid_methods = dict(Deposit.PAYMENT_METHOD_CHOICES)
    if method in valid_methods:
        deposits = deposits.filter(payment_method=method)
    parsed_from = parse_date(date_from) if date_from else None
    parsed_to = parse_date(date_to) if date_to else None
    if date_from and parsed_from is None:
        messages.error(request, "Enter a valid start date.")
        date_from = ""
    if date_to and parsed_to is None:
        messages.error(request, "Enter a valid end date.")
        date_to = ""
    if parsed_from and parsed_to and parsed_from > parsed_to:
        messages.error(request, "The start date must be on or before the end date.")
        parsed_from = parsed_to = None
        date_from = date_to = ""
    if parsed_from:
        deposits = deposits.filter(date__date__gte=parsed_from)
    if parsed_to:
        deposits = deposits.filter(date__date__lte=parsed_to)

    total_amount = all_deposits.aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
    customer_count = all_deposits.values("customer_name_id").distinct().count()
    context = {
        "deposits": deposits,
        "deposit_count": all_deposits.count(),
        "result_count": deposits.count(),
        "total_amount": total_amount,
        "customer_count": customer_count,
        "query": query,
        "selected_method": method,
        "date_from": date_from,
        "date_to": date_to,
        "payment_methods": Deposit.PAYMENT_METHOD_CHOICES,
    }

    return render(
        request,
        "deposit_list.html",
        context
    )


@login_required
@require_POST
def delete_deposit(request, pk):
    """Delete a deposit and its explicitly linked payment as one ledger operation."""
    with transaction.atomic():
        deposit = get_object_or_404(Deposit.objects.select_for_update(), pk=pk)
        if not deposit.payment_id:
            messages.error(
                request,
                "This deposit has no safely linked payment record, so it was kept to protect the financial history.",
            )
            return redirect("deposit_list")
        payment = Payment.objects.select_for_update().get(pk=deposit.payment_id)
        sale = Sale.objects.select_for_update().get(pk=deposit.sale_id)
        if payment.sale_id != sale.pk or payment.amount != deposit.amount or payment.method != deposit.payment_method:
            messages.error(request, "The linked payment does not match this deposit, so neither record was changed.")
            return redirect("deposit_list")
        deposit.delete()
        payment.delete()
        apply_payment_deltas_to_sales({sale.pk: -payment.amount})

    messages.success(request, "Deposit deleted successfully.")
    return redirect("deposit_list")


@login_required
def edit_deposit(request, pk):
    def page_context(deposit, form, *, payment_link_missing=False):
        sale_options = list(
            Sale.objects.select_related("product").order_by("-sale_date", "-pk").values(
                "id", "customer_id", "product__product_name", "balance_due"
            )
        )
        for option in sale_options:
            option["label"] = (
                f"Sale #{option['id']} - {option['product__product_name']} - "
                f"Balance UGX {option['balance_due']:,.2f}"
            )
        return {
            "deposit": deposit,
            "form": form,
            "sale_options": sale_options,
            "payment_link_missing": payment_link_missing,
        }

    if request.method == "GET":
        deposit = get_object_or_404(
            Deposit.objects.select_related("customer_name", "sale", "payment"), pk=pk
        )
        return render(
            request,
            "edit_deposit.html",
            page_context(deposit, DepositEditForm(instance=deposit), payment_link_missing=not deposit.payment_id),
        )

    with transaction.atomic():
        deposit = get_object_or_404(Deposit.objects.select_for_update(), pk=pk)
        payment = None
        if deposit.payment_id:
            payment = Payment.objects.select_for_update().filter(pk=deposit.payment_id).first()

        requested_sale_id = request.POST.get("sale", "")
        try:
            requested_sale_id = int(requested_sale_id)
        except (TypeError, ValueError):
            requested_sale_id = None
        sale_ids = {deposit.sale_id}
        if requested_sale_id:
            sale_ids.add(requested_sale_id)
        locked_sales = {
            sale.pk: sale
            for sale in Sale.objects.select_for_update().filter(pk__in=sale_ids).order_by("pk")
        }
        old_sale = locked_sales.get(deposit.sale_id)
        form = DepositEditForm(request.POST, instance=deposit)

        if payment is None:
            form.add_error(None, "This deposit has no safely linked payment record and cannot be edited.")
        elif old_sale is None:
            form.add_error(None, "The sale attached to this deposit could not be found.")
        elif (
            payment.sale_id != deposit.sale_id
            or payment.amount != deposit.amount
            or payment.method != deposit.payment_method
        ):
            form.add_error(None, "The linked payment does not match this deposit. No changes were made.")
        elif form.is_valid():
            target_sale = locked_sales.get(form.cleaned_data["sale"].pk)
            if target_sale is None:
                form.add_error("sale", "The selected sale is no longer available. Please try again.")
            else:
                old_amount = payment.amount
                new_amount = form.cleaned_data["amount"]

                Payment.objects.filter(pk=payment.pk).update(
                    sale=target_sale,
                    amount=new_amount,
                    method=form.cleaned_data["payment_method"],
                )
                deposit.customer_name = form.cleaned_data["customer_name"]
                deposit.sale = target_sale
                deposit.amount = new_amount
                deposit.payment_method = form.cleaned_data["payment_method"]
                deposit.save(update_fields=["customer_name", "sale", "amount", "payment_method"])

                deltas = {old_sale.pk: -old_amount}
                deltas[target_sale.pk] = deltas.get(
                    target_sale.pk, Decimal("0.00")
                ) + new_amount
                apply_payment_deltas_to_sales(deltas)
                messages.success(request, "Deposit updated successfully.")
                return redirect("deposit_list")

    return render(
        request,
        "edit_deposit.html",
        page_context(deposit, form, payment_link_missing=not deposit.payment_id),
    )


@login_required
def admin_dashboard(request):
    kampala = ZoneInfo("Africa/Kampala")
    today = timezone.localdate(timezone=kampala)
    query = request.GET.get("q", "").strip()
    sales = Sale.objects.select_related("customer", "product")
    customers = Customer.objects.all()
    deposits = Deposit.objects.select_related("customer_name", "sale")
    if query:
        sale_match = Q(customer__name__icontains=query)
        deposit_match = Q(customer_name__name__icontains=query)
        if query.isdigit():
            sale_match |= Q(id=int(query))
            deposit_match |= Q(sale__id=int(query))
        sales = sales.filter(sale_match)
        deposits = deposits.filter(deposit_match)
        customers = customers.filter(Q(name__icontains=query) | Q(contact__icontains=query) | Q(email__icontains=query))

    first_day = datetime.datetime.combine(today - timedelta(days=6), datetime.time.min, tzinfo=kampala)
    tomorrow = datetime.datetime.combine(today + timedelta(days=1), datetime.time.min, tzinfo=kampala)
    daily_rows = (Sale.objects.filter(sale_date__gte=first_day, sale_date__lt=tomorrow)
                  .annotate(day=TruncDate("sale_date", tzinfo=kampala))
                  .values("day").annotate(total=Sum("final_total")))
    daily_totals = {row["day"]: row["total"] for row in daily_rows}
    chart_days = [today - timedelta(days=offset) for offset in reversed(range(7))]
    sales_chart = {"labels": [day.strftime("%a") for day in chart_days],
                   "dates": [day.strftime("%d %b %Y") for day in chart_days],
                   "values": [float(daily_totals.get(day, 0) or 0) for day in chart_days]}

    method_rows = (Sale.objects.values("payment_method")
                   .annotate(total=Sum("final_total"))
                   .order_by("payment_method"))
    method_labels = {"cash": "Cash", "mobile_money": "Mobile money", "credit": "Credit",
                     "bank_transfer": "Bank transfer"}
    method_colors = {"cash": "#ff8c00", "mobile_money": "#0d6efd", "credit": "#1a1a2e",
                     "bank_transfer": "#64748b"}
    payment_chart = {"labels": [], "values": [], "colors": []}
    for row in method_rows:
        key = row["payment_method"]
        label = method_labels.get(key, "Not recorded")
        color = method_colors.get(key, "#94a3b8")
        if label in payment_chart["labels"]:
            index = payment_chart["labels"].index(label)
            payment_chart["values"][index] += float(row["total"] or 0)
        else:
            payment_chart["labels"].append(label)
            payment_chart["values"].append(float(row["total"] or 0))
            payment_chart["colors"].append(color)

    low_stock = Stock.objects.filter(quantity__lt=30).order_by("quantity", "product_name")
    top_products = (Stock.objects.annotate(sales_amount=Sum("sale__final_total"))
                    .filter(sales_amount__isnull=False).order_by("-sales_amount", "product_name")[:3])
    top_amount = top_products[0].sales_amount if top_products else 0
    context = {
        "total_sales": Sale.objects.aggregate(total=Sum("final_total"))["total"] or 0,
        "total_deposits": Deposit.objects.aggregate(total=Sum("amount"))["total"] or 0,
        "customer_count": Customer.objects.count(),
        "low_stock_count": low_stock.count(),
        "low_stock_items": low_stock[:8], "top_products": top_products,
        "top_amount": top_amount or 1,
        "recent_sales": sales.order_by("-sale_date")[:5],
        "recent_deposits": deposits.order_by("-date")[:5],
        "sales_chart": sales_chart, "payment_chart": payment_chart,
        "today": today, "query": query, "matching_customers": customers[:8],
        "user_display_name": request.user.get_full_name() or request.user.get_username(),
        "active_admin_nav": "admin_dashboard",
    }

    return render(request, "admin_dashboard.html", context)


@login_required
def reports_dashboard(request):
    period = request.GET.get("period", "30")
    if period not in {"7", "30", "90"}:
        period = "30"
    days = int(period)
    kampala = ZoneInfo("Africa/Kampala")
    today = timezone.localdate(timezone=kampala)
    start_day = today - timedelta(days=days - 1)
    start_at = datetime.datetime.combine(start_day, datetime.time.min, tzinfo=kampala)
    end_at = datetime.datetime.combine(today + timedelta(days=1), datetime.time.min, tzinfo=kampala)

    sales = Sale.objects.filter(sale_date__gte=start_at, sale_date__lt=end_at)
    total_sales = sales.aggregate(total=Sum("final_total"))["total"] or 0
    total_transactions = sales.count()
    daily_rows = (sales.annotate(day=TruncDate("sale_date", tzinfo=kampala))
                  .values("day").annotate(total=Sum("final_total")).order_by("day"))
    daily_totals = {row["day"]: row["total"] for row in daily_rows}
    report_days = [start_day + timedelta(days=offset) for offset in range(days)]
    sales_chart = {
        "labels": [day.strftime("%d %b") for day in report_days],
        "values": [float(daily_totals.get(day, 0) or 0) for day in report_days],
    }

    low_stock_items = Stock.objects.filter(quantity__lte=10).order_by("quantity", "product_name")
    open_credit = SupplierCredit.objects.filter(amount_paid__lt=F("amount_owed")).select_related("supplier", "stock").annotate(
        outstanding_balance=ExpressionWrapper(F("amount_owed") - F("amount_paid"), output_field=DecimalField(max_digits=12, decimal_places=2))
    ).order_by("due_date", "supplier__name")
    supplier_credit = (Supplier.objects.annotate(credit_balance=Sum(
        ExpressionWrapper(F("suppliercredit__amount_owed") - F("suppliercredit__amount_paid"), output_field=DecimalField(max_digits=12, decimal_places=2))
    )).filter(credit_balance__gt=0).order_by("-credit_balance", "name"))
    supplier_chart = {"labels": [supplier.name for supplier in supplier_credit],
                      "values": [float(supplier.credit_balance) for supplier in supplier_credit]}
    total_credit = open_credit.aggregate(total=Sum("outstanding_balance"))["total"] or 0
    overdue_credit_count = sum(1 for credit in open_credit if credit.due_date < today)
    for credit in open_credit:
        credit.days_overdue = max((today - credit.due_date).days, 0)

    total_deposits = Deposit.objects.aggregate(total=Sum("amount"))["total"] or 0
    active_depositors = Deposit.objects.values("customer_name").distinct().count()
    context = {
        "period": period,
        "total_sales": total_sales,
        "total_transactions": total_transactions,
        "sales_by_day": daily_rows,
        "sales_chart": sales_chart,
        "has_sales": total_transactions > 0,
        "low_stock_items": low_stock_items,
        "low_stock_count": low_stock_items.count(),
        "total_credit": total_credit,
        "overdue_credit_count": overdue_credit_count,
        "supplier_credit": open_credit,
        "supplier_chart": supplier_chart,
        "total_deposits": total_deposits,
        "active_depositors": active_depositors,
        "today": today,
        "active_admin_nav": "reports_dashboard",
    }
    return render(request, "reports_dashboard.html", context)
