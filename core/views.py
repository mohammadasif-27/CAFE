from django.contrib import messages
from django.db import transaction
from django.db.models import Avg, Count, Q
from django.shortcuts import render, redirect
from django.urls import reverse
from accounts.models import Profile
from activity_tracking.models import CustomerActivity
from activity_tracking.recommendations import get_recommendations_for_user
from activity_tracking.services import record_activity
from menu.models import Favorite, Food
from .forms import ContactForm, ReviewForm
from .models import ContactMessage, Review


def home(request):
    if request.user.is_authenticated and (
        request.user.is_staff
        or Profile.objects.filter(
            user=request.user,
            account_type="owner",
        ).exists()
    ):
        return redirect("dashboard")

    contact_form = ContactForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and contact_form.is_valid():
        with transaction.atomic():
            ContactMessage.objects.create(**contact_form.cleaned_data)
            record_activity(
                request,
                CustomerActivity.CONTACT,
                page='Contact',
            )
        messages.success(request, "Your message has been sent to CafeHub.")
        return redirect(f"{reverse('home')}#contact")

    search_query = request.GET.get('q', '').strip()[:100]
    foods = Food.objects.filter(available=True)
    if search_query:
        foods = foods.filter(name__icontains=search_query)
        record_activity(
            request,
            CustomerActivity.SEARCH,
            page='Menu',
            search_query=search_query,
        )
    foods = foods.annotate(
        average_rating=Avg(
            'reviews__rating',
            filter=Q(reviews__is_approved=True),
        ),
        rating_count=Count(
            'reviews',
            filter=Q(reviews__is_approved=True),
        ),
    )
    is_customer = (
        request.user.is_authenticated
        and not request.user.is_staff
        and Profile.objects.filter(
            user=request.user,
            account_type='customer',
        ).exists()
    )
    favorite_food_ids = list(
        Favorite.objects.filter(user=request.user).values_list('food_id', flat=True)
    ) if is_customer else []
    recommendations = get_recommendations_for_user(request.user) if is_customer else []
    reviews = Review.objects.filter(
        is_approved=True,
        order__isnull=True,
    ).select_related("user")
    categories = list(
        Food.objects.filter(available=True)
        .order_by('category')
        .values_list('category', flat=True)
        .distinct()
    )

    return render(request, "home.html", {
        "foods": foods,
        "reviews": reviews,
        "contact_form": contact_form,
        "search_query": search_query,
        "categories": categories,
        "favorite_food_ids": favorite_food_ids,
        "is_customer": is_customer,
        "recommendations": recommendations,
    })


def add_review(request):
    if request.method == "POST" and request.user.is_authenticated:
        form = ReviewForm(request.POST)
        if form.is_valid():
            Review.objects.create(
                user=request.user,
                rating=form.cleaned_data["rating"],
                message=form.cleaned_data["message"],
            )
            messages.success(request, "Thank you for your review.")
        else:
            messages.error(request, "Please provide a rating from 1 to 5 and a valid review.")

    return redirect("home")