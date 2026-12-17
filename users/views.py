from django.contrib.auth import authenticate, login
from django.shortcuts import render, redirect
from .forms import RegistrationForm
from django.contrib.auth import logout
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from web.models import Stock

# Create your views here

@login_required
def register_user(request):
    profile = getattr(request.user, "profile", None)
    if not request.user.is_superuser and getattr(profile, "role", None) != "admin":
        raise PermissionDenied

    if request.method == "POST":
        form = RegistrationForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, "Staff account created successfully.")
            return redirect("register_user")

    else:
        form = RegistrationForm()
    return render(request, "registration/register.html", {
        "form": form,
        "active_admin_nav": "register_user",
        "low_stock_count": Stock.objects.filter(quantity__lt=30).count(),
    })


def login_user(request):
    error_message = None

    if request.method == "POST":
        username = request.POST.get("username", "").strip()
        password = request.POST.get("password", "").strip()

        if not username or not password:
            error_message = "Please enter both username and password."
        else:
            user = authenticate(request, username=username, password=password)
            if user is not None:
                login(request, user)

                role = user.profile.role
                if role == "admin":
                    return redirect('admin_dashboard')
                elif role == "store_manager":
                    return redirect('stock_dashboard')
                elif role == "sales_attendant":
                    return redirect('sale_dashboard')
                else:
                    return redirect('stock_dashboard')
            else:
                error_message = "Invalid username or password. Please login with the correct credentials."

    return render(request, "registration/login.html", {"error_message": error_message})


def user_logout(request):
    logout(request)
    return redirect("login")
