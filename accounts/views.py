from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.shortcuts import redirect, render

from orders.models import Order

from .models import CustomerUser
from .utils import load_db_cart_to_session, merge_session_cart_to_db


def user_login(request):
    if request.user.is_authenticated:
        return redirect("store:store_home")

    if request.method == "POST":
        email = request.POST.get("email", "").strip()
        password = request.POST.get("password")
        guest_session_key = request.session.session_key

        user = authenticate(request, email=email, password=password)

        if user is not None:
            login(request, user)
            merge_session_cart_to_db(request, guest_session_key=guest_session_key)
            load_db_cart_to_session(request)

            messages.success(request, f"Welcome back, {user.email}!")
            next_url = request.POST.get("next") or request.GET.get("next")
            if next_url:
                return redirect(next_url)
            if user.is_staff:
                return redirect("dashboard:overview")
            return redirect("store:store_home")

        messages.error(request, "Invalid email or password.")

    return render(request, "accounts/login.html")


def register(request):
    if request.user.is_authenticated:
        return redirect("orders:checkout")

    if request.method == "POST":
        email = request.POST.get("email", "").strip()
        password = request.POST.get("password", "").strip()
        first_name = request.POST.get("first_name", "").strip()
        last_name = request.POST.get("last_name", "").strip()
        phone_number = request.POST.get("phone_number", "").strip()
        guest_session_key = request.session.session_key
        has_errors = False

        if not email:
            messages.error(request, "Email is required")
            has_errors = True
        else:
            try:
                validate_email(email)
            except ValidationError:
                messages.error(request, "Enter a valid email address")
                has_errors = True

        if not password:
            messages.error(request, "Password is required")
            has_errors = True
        else:
            try:
                validate_password(password)
            except ValidationError as exc:
                for error in exc.messages:
                    messages.error(request, error)
                has_errors = True

        if not phone_number:
            messages.error(request, "Phone number is required")
            has_errors = True
        elif not phone_number.lstrip("+").isdigit():
            messages.error(request, "Enter a valid phone number (digits only)")
            has_errors = True
        elif len(phone_number) < 10 or len(phone_number) > 15:
            messages.error(request, "Phone number must be between 10 and 15 digits")
            has_errors = True
        elif CustomerUser.objects.filter(email=email).exists():
            messages.error(request, "Email already exists")
            has_errors = True
        elif CustomerUser.objects.filter(phone_number=phone_number).exists():
            messages.error(request, "Phone number already linked to an account")
            has_errors = True

        if not has_errors:
            user = CustomerUser.objects.create_user(
                email=email,
                password=password,
                first_name=first_name,
                last_name=last_name,
                phone_number=phone_number,
            )
            login(request, user)
            merge_session_cart_to_db(request, guest_session_key=guest_session_key)
            load_db_cart_to_session(request)
            messages.success(request, "Account created successfully")
            return redirect("orders:checkout")

    return render(request, "accounts/register.html")


@login_required
def user_logout(request):
    logout(request)
    messages.success(request, "Logged out successfully")
    return redirect("accounts:login")


@login_required
def profile(request):
    orders = Order.objects.filter(user=request.user).prefetch_related("items__product").order_by("-created")
    return render(
        request,
        "accounts/profile.html",
        {
            "user": request.user,
            "orders": orders,
        },
    )
