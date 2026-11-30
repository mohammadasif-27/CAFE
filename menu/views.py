from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Avg, Count, Q
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme

from activity_tracking.models import CustomerActivity
from activity_tracking.services import record_activity
from accounts.models import Profile
from core.forms import FoodReviewForm
from core.models import Review
from menu.models import Favorite, Food
from orders.models import Order


def food_detail(request, food_id):
    food = get_object_or_404(
        Food.objects.annotate(
            average_rating=Avg(
                'reviews__rating',
                filter=Q(reviews__is_approved=True),
            ),
            rating_count=Count(
                'reviews',
                filter=Q(reviews__is_approved=True),
            ),
        ),
        pk=food_id,
        available=True,
    )
    is_customer = (
        request.user.is_authenticated
        and not request.user.is_staff
        and Profile.objects.filter(
            user=request.user,
            account_type='customer',
        ).exists()
    )
    eligible_orders = Order.objects.none()
    is_favorite = False
    if is_customer:
        eligible_orders = Order.objects.filter(
            user=request.user,
            items__food=food,
        ).exclude(
            food_reviews__user=request.user,
            food_reviews__food=food,
        ).distinct().prefetch_related('items__food')
        is_favorite = Favorite.objects.filter(
            user=request.user,
            food=food,
        ).exists()

    reviews = Review.objects.filter(
        food=food,
        is_approved=True,
    ).select_related('user').order_by('-created_at')[:10]
    response = render(request, 'menu/food_detail.html', {
        'food': food,
        'reviews': reviews,
        'eligible_orders': eligible_orders,
        'is_customer': is_customer,
        'is_favorite': is_favorite,
    })
    record_activity(
        request,
        CustomerActivity.FOOD_VIEW,
        page='Food Details',
        food=food,
    )
    return response


@login_required(login_url='accounts:login')
def toggle_favorite(request, food_id):
    if request.method != 'POST':
        return redirect('home')

    is_customer = (
        not request.user.is_staff
        and Profile.objects.filter(
            user=request.user,
            account_type='customer',
        ).exists()
    )
    if not is_customer:
        return HttpResponseForbidden()

    food = get_object_or_404(Food, pk=food_id)
    favorite = Favorite.objects.filter(user=request.user, food=food).first()
    if favorite:
        favorite.delete()
        record_activity(
            request,
            CustomerActivity.FAVORITE_REMOVED,
            page='Favorites',
            food=food,
        )
        messages.success(request, f"Removed {food.name} from your favorites.")
    elif food.available:
        Favorite.objects.get_or_create(user=request.user, food=food)
        record_activity(
            request,
            CustomerActivity.FAVORITE_ADDED,
            page='Favorites',
            food=food,
        )
        messages.success(request, f"Added {food.name} to your favorites.")
    else:
        messages.error(request, "Unavailable food cannot be added to favorites.")

    next_url = request.POST.get('next', '')
    if next_url and url_has_allowed_host_and_scheme(
        next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return redirect(next_url)
    return redirect('home')


@login_required(login_url='accounts:login')
def favorites(request):
    is_customer = (
        not request.user.is_staff
        and Profile.objects.filter(
            user=request.user,
            account_type='customer',
        ).exists()
    )
    if not is_customer:
        return HttpResponseForbidden()
    favorite_foods = Food.objects.filter(
        favorites__user=request.user,
    ).annotate(
        average_rating=Avg(
            'reviews__rating',
            filter=Q(reviews__is_approved=True),
        ),
        rating_count=Count(
            'reviews',
            filter=Q(reviews__is_approved=True),
        ),
    )
    return render(request, 'menu/favorites.html', {
        'foods': favorite_foods,
        'favorite_food_ids': list(favorite_foods.values_list('id', flat=True)),
        'is_customer': True,
    })


@login_required(login_url='accounts:login')
def add_food_review(request, food_id):
    if request.method != 'POST':
        return redirect('menu:food_detail', food_id=food_id)

    is_customer = (
        not request.user.is_staff
        and Profile.objects.filter(
            user=request.user,
            account_type='customer',
        ).exists()
    )
    if not is_customer:
        return HttpResponseForbidden()

    food = get_object_or_404(Food, pk=food_id)
    form = FoodReviewForm(request.POST)
    if not form.is_valid():
        messages.error(request, 'Choose a rating from 1 to 5 and enter a valid review.')
        return redirect('menu:food_detail', food_id=food.pk)

    eligible_order = Order.objects.filter(
        pk=request.POST.get('order_id'),
        user=request.user,
        items__food=food,
    ).first()
    if eligible_order is None:
        return HttpResponseForbidden('You can only review food from your own orders.')

    with transaction.atomic():
        _, created = Review.objects.get_or_create(
            user=request.user,
            food=food,
            order=eligible_order,
            defaults={
                'rating': form.cleaned_data['rating'],
                'message': form.cleaned_data['message'],
                'is_approved': False,
            },
        )
        if created:
            record_activity(
                request,
                CustomerActivity.REVIEW_SUBMITTED,
                page='Food Details',
                food=food,
                order=eligible_order,
            )
    if not created:
        messages.info(request, 'You have already reviewed this food for that order.')
        return redirect('menu:food_detail', food_id=food.pk)
    messages.success(request, 'Thank you. Your food review is awaiting approval.')
    return redirect('menu:food_detail', food_id=food.pk)
