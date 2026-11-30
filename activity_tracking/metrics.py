from datetime import timedelta
from decimal import Decimal

from django.db.models import Avg, Count, Max, Min, Sum
from django.utils import timezone

from core.models import Review
from menu.models import Favorite
from orders.models import Order, OrderItem

from .models import CustomerActivity, CustomerVisit


def get_customer_metrics(user, at=None):
    at = at or timezone.now()
    customer_orders = Order.objects.filter(user=user).exclude(
        status=Order.STATUS_CANCELLED,
    )
    order_summary = customer_orders.aggregate(
        order_count=Count('id'),
        first_order=Min('created_at'),
        last_order=Max('created_at'),
    )
    completed_orders = customer_orders.filter(status=Order.STATUS_COMPLETED)
    completed_summary = completed_orders.aggregate(
        lifetime_value=Sum('total'),
        average_order_value=Avg('total'),
    )
    last_order = order_summary['last_order']
    first_order = order_summary['first_order']
    order_count = order_summary['order_count']

    favorite_food = OrderItem.objects.filter(
        order__user=user,
    ).exclude(
        order__status=Order.STATUS_CANCELLED,
    ).values(
        'food_id',
        'food__name',
    ).annotate(
        ordered_quantity=Sum('quantity'),
    ).order_by(
        '-ordered_quantity',
        'food__name',
    ).first()
    if favorite_food is None:
        favorite = Favorite.objects.filter(user=user).select_related('food').first()
        if favorite:
            favorite_food = {
                'food_id': favorite.food_id,
                'food__name': favorite.food.name,
                'ordered_quantity': 0,
            }

    visit_summary = CustomerVisit.objects.filter(user=user).aggregate(
        visit_count=Count('id'),
        first_visit=Min('started_at'),
        last_visit=Max('last_activity_at'),
        total_session_seconds=Sum('duration_seconds'),
    )
    visits_last_30_days = CustomerVisit.objects.filter(
        user=user,
        started_at__gte=at - timedelta(days=30),
    ).count()
    last_visit = visit_summary['last_visit']
    days_since_last_order = (at - last_order).days if last_order else None
    days_since_last_visit = (at - last_visit).days if last_visit else None
    elapsed_order_days = (
        max((at - first_order).total_seconds() / 86400, 1)
        if first_order
        else None
    )

    return {
        'order_count': order_count,
        'completed_order_count': completed_orders.count(),
        'lifetime_value': completed_summary['lifetime_value'] or Decimal('0.00'),
        'average_order_value': completed_summary['average_order_value'] or Decimal('0.00'),
        'purchase_frequency_per_30_days': (
            round(order_count * 30 / elapsed_order_days, 2)
            if elapsed_order_days
            else 0
        ),
        'favorite_food': favorite_food,
        'first_order': first_order,
        'last_order': last_order,
        'days_since_last_order': days_since_last_order,
        'never_ordered': order_count == 0,
        'visit_count': visit_summary['visit_count'],
        'visits_last_30_days': visits_last_30_days,
        'first_visit': visit_summary['first_visit'],
        'last_visit': last_visit,
        'days_since_last_visit': days_since_last_visit,
        'total_session_seconds': visit_summary['total_session_seconds'] or 0,
        'is_inactive_30_days': (
            days_since_last_order is None or days_since_last_order >= 30
        ),
    }


def get_historical_repeat_order_probability():
    customer_order_counts = Order.objects.exclude(
        status=Order.STATUS_CANCELLED,
    ).values(
        'user_id',
    ).annotate(
        order_count=Count('id'),
    )
    ordering_customers = customer_order_counts.count()
    if not ordering_customers:
        return Decimal('0.00')

    repeat_customers = customer_order_counts.filter(order_count__gt=1).count()
    return Decimal(repeat_customers) / Decimal(ordering_customers)


def get_food_popularity(food):
    food_id = getattr(food, 'pk', food)
    completed_order_items = OrderItem.objects.filter(
        food_id=food_id,
        order__status=Order.STATUS_COMPLETED,
    )
    return {
        'view_count': CustomerActivity.objects.filter(
            food_id=food_id,
            activity_type=CustomerActivity.FOOD_VIEW,
        ).count(),
        'favorite_count': Favorite.objects.filter(food_id=food_id).count(),
        'ordered_quantity': completed_order_items.aggregate(
            total=Sum('quantity'),
        )['total'] or 0,
        'average_rating': Review.objects.filter(
            food_id=food_id,
            is_approved=True,
        ).aggregate(
            average=Avg('rating'),
        )['average'],
    }
