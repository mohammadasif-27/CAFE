from datetime import datetime, time, timedelta
from decimal import Decimal

from django.db.models import (
    Avg,
    Count,
    F,
    IntegerField,
    Max,
    Min,
    OuterRef,
    Q,
    Subquery,
    Sum,
    Value,
)
from django.db.models.functions import Coalesce, ExtractHour, ExtractWeekDay
from django.utils import timezone

from accounts.models import Profile
from core.models import Review
from menu.models import Favorite, Food
from orders.models import Order, OrderItem

from .models import CustomerActivity, CustomerVisit


def _start_of_day(day):
    return timezone.make_aware(
        datetime.combine(day, time.min),
        timezone.get_current_timezone(),
    )


def _food_popularity():
    view_counts = CustomerActivity.objects.filter(
        food_id=OuterRef('pk'),
        activity_type=CustomerActivity.FOOD_VIEW,
    ).order_by().values('food_id').annotate(
        total=Count('id'),
    ).values('total')[:1]
    ordered_quantities = OrderItem.objects.filter(
        food_id=OuterRef('pk'),
    ).order_by().values('food_id').annotate(
        total=Sum('quantity'),
    ).values('total')[:1]
    return Food.objects.annotate(
        view_count=Coalesce(
            Subquery(view_counts, output_field=IntegerField()),
            Value(0),
        ),
        ordered_quantity=Coalesce(
            Subquery(ordered_quantities, output_field=IntegerField()),
            Value(0),
        ),
    )


def _weekly_sales_by_category(start, end):
    return list(
        OrderItem.objects.filter(
            order__status=Order.STATUS_COMPLETED,
            order__created_at__gte=start,
            order__created_at__lt=end,
        ).values(
            'food__category',
        ).annotate(
            sales=Sum('subtotal'),
        ).order_by(
            '-sales',
            'food__category',
        )
    )


def _analytics_insights(
    most_viewed_weekly,
    peak_weekday,
    most_ordered_customer,
    inactive_customers,
    current_category_sales,
    previous_category_sales,
):
    insights = []
    if most_viewed_weekly:
        insights.append(
            f"{most_viewed_weekly['food__name']} is the most viewed food this week "
            f"({most_viewed_weekly['views']} views)."
        )
    if peak_weekday:
        weekday_names = [
            '',
            'Sunday',
            'Monday',
            'Tuesday',
            'Wednesday',
            'Thursday',
            'Friday',
            'Saturday',
        ]
        insights.append(
            f"{weekday_names[peak_weekday['weekday']]} has the most orders "
            f"({peak_weekday['orders']})."
        )
    if most_ordered_customer:
        insights.append(
            f"{most_ordered_customer['user__username']} has placed "
            f"{most_ordered_customer['order_count']} orders."
        )
    if inactive_customers:
        insights.append(
            f"{inactive_customers} customers have not ordered in the last 30 days."
        )

    previous_sales = {
        row['food__category']: row['sales'] or Decimal('0.00')
        for row in previous_category_sales
    }
    for row in current_category_sales:
        category = row['food__category']
        current = row['sales'] or Decimal('0.00')
        previous = previous_sales.get(category, Decimal('0.00'))
        if previous > 0 and current > previous:
            percentage = round((current - previous) * 100 / previous)
            insights.append(
                f"{category} sales increased {percentage}% compared with the previous week."
            )
            break
    return insights


def get_analytics_summary(at=None):
    at = at or timezone.now()
    close_inactive_visits(at=at)
    local_today = timezone.localdate(at)
    today_start = _start_of_day(local_today)
    tomorrow_start = _start_of_day(local_today + timedelta(days=1))
    week_start = _start_of_day(local_today - timedelta(days=6))
    previous_week_start = _start_of_day(local_today - timedelta(days=13))
    thirty_days_ago = _start_of_day(local_today - timedelta(days=29))
    completed_orders = Order.objects.filter(status=Order.STATUS_COMPLETED)
    customers = Profile.objects.filter(account_type='customer')

    customer_order_stats = get_customer_order_stats()
    repeat_customers = customer_order_stats.filter(order_count__gt=1).count()
    total_spent = completed_orders.aggregate(total=Sum('total'))['total'] or Decimal('0.00')
    average_order_value = completed_orders.aggregate(average=Avg('total'))['average']
    total_session_seconds = CustomerVisit.objects.aggregate(
        total=Sum('duration_seconds'),
    )['total'] or 0
    total_visits = CustomerVisit.objects.count()
    average_session_seconds = CustomerVisit.objects.filter(
        duration_seconds__gt=0,
    ).aggregate(
        average=Avg('duration_seconds'),
    )['average'] or 0

    most_viewed_foods = CustomerActivity.objects.filter(
        activity_type=CustomerActivity.FOOD_VIEW,
        food__isnull=False,
    ).values(
        'food__name',
    ).annotate(
        views=Count('id'),
    ).order_by(
        '-views',
        'food__name',
    )[:5]
    most_viewed_weekly = CustomerActivity.objects.filter(
        activity_type=CustomerActivity.FOOD_VIEW,
        food__isnull=False,
        timestamp__gte=week_start,
    ).values(
        'food__name',
    ).annotate(
        views=Count('id'),
    ).order_by(
        '-views',
        'food__name',
    ).first()
    most_viewed_categories = CustomerActivity.objects.filter(
        activity_type=CustomerActivity.FOOD_VIEW,
        food__isnull=False,
    ).values(
        'food__category',
    ).annotate(
        views=Count('id'),
    ).order_by(
        '-views',
        'food__category',
    )[:5]
    most_searched_foods = CustomerActivity.objects.filter(
        activity_type=CustomerActivity.SEARCH,
        search_query__gt='',
    ).values(
        'search_query',
    ).annotate(
        searches=Count('id'),
    ).order_by(
        '-searches',
        'search_query',
    )[:5]
    most_ordered_foods = OrderItem.objects.filter(
        order__status=Order.STATUS_COMPLETED,
    ).values(
        'food__name',
    ).annotate(
        quantity=Sum('quantity'),
    ).order_by(
        '-quantity',
        'food__name',
    )[:5]
    most_favorited_foods = Favorite.objects.values(
        'food__name',
    ).annotate(
        favorites=Count('id'),
    ).order_by(
        '-favorites',
        'food__name',
    )[:5]
    highest_rated_foods = Food.objects.annotate(
        average_rating=Avg(
            'reviews__rating',
            filter=Q(reviews__is_approved=True),
        ),
        review_count=Count(
            'reviews',
            filter=Q(reviews__is_approved=True),
        ),
    ).filter(
        review_count__gt=0,
    ).order_by(
        '-average_rating',
        '-review_count',
        'name',
    )[:5]
    least_popular_foods = _food_popularity().order_by(
        'ordered_quantity',
        'view_count',
        'name',
    )[:5]

    most_active_customers = CustomerActivity.objects.filter(
        user__isnull=False,
    ).values(
        'user__username',
    ).annotate(
        activity_count=Count('id'),
    ).order_by(
        '-activity_count',
        'user__username',
    )[:5]
    customer_visit_stats = get_customer_visit_stats()
    returning_customers = CustomerVisit.objects.filter(
        user__isnull=False,
    ).values(
        'user_id',
    ).annotate(
        visit_count=Count('id'),
    ).filter(
        visit_count__gt=1,
    ).count()
    visitors_with_multiple_visits = CustomerVisit.objects.values(
        'visitor_id',
    ).annotate(
        visit_count=Count('id'),
    ).filter(
        visit_count__gt=1,
    ).count()

    most_ordered_customer = customer_order_stats.order_by(
        '-order_count',
        'user__username',
    ).first()
    customers_without_recent_orders_qs = customers_without_recent_orders(at=at)
    inactive_customer_count = customers_without_recent_orders_qs.count()
    current_category_sales = _weekly_sales_by_category(week_start, tomorrow_start)
    previous_category_sales = _weekly_sales_by_category(
        previous_week_start,
        week_start,
    )
    peak_weekday = Order.objects.filter(
        created_at__gte=thirty_days_ago,
    ).exclude(
        status=Order.STATUS_CANCELLED,
    ).annotate(
        weekday=ExtractWeekDay(
            'created_at',
            tzinfo=timezone.get_current_timezone(),
        ),
    ).values(
        'weekday',
    ).annotate(
        orders=Count('id'),
    ).order_by(
        '-orders',
        'weekday',
    ).first()

    return {
        'total_customers': customers.count(),
        'new_customers': customers.filter(
            user__date_joined__gte=thirty_days_ago,
        ).count(),
        'returning_customers': returning_customers,
        'returning_visitors': visitors_with_multiple_visits,
        'total_visits': total_visits,
        'total_visitors': CustomerVisit.objects.values('visitor_id').distinct().count(),
        'total_orders': Order.objects.count(),
        'today_orders': Order.objects.filter(
            created_at__gte=today_start,
            created_at__lt=tomorrow_start,
        ).count(),
        'pending_orders': Order.objects.filter(status=Order.STATUS_PENDING).count(),
        'completed_orders': completed_orders.count(),
        'cancelled_orders': Order.objects.filter(status=Order.STATUS_CANCELLED).count(),
        'repeat_customers': repeat_customers,
        'today_sales': completed_orders.filter(
            created_at__gte=today_start,
            created_at__lt=tomorrow_start,
        ).aggregate(total=Sum('total'))['total'] or Decimal('0.00'),
        'weekly_sales': completed_orders.filter(
            created_at__gte=week_start,
            created_at__lt=tomorrow_start,
        ).aggregate(total=Sum('total'))['total'] or Decimal('0.00'),
        'monthly_sales': completed_orders.filter(
            created_at__gte=thirty_days_ago,
            created_at__lt=tomorrow_start,
        ).aggregate(total=Sum('total'))['total'] or Decimal('0.00'),
        'total_revenue': total_spent,
        'average_order_value': average_order_value or Decimal('0.00'),
        'total_session_seconds': total_session_seconds,
        'average_session_seconds': round(average_session_seconds),
        'total_food_views': CustomerActivity.objects.filter(
            activity_type=CustomerActivity.FOOD_VIEW,
        ).count(),
        'most_viewed_foods': most_viewed_foods,
        'most_viewed_weekly': most_viewed_weekly,
        'most_viewed_categories': most_viewed_categories,
        'most_searched_foods': most_searched_foods,
        'most_ordered_foods': most_ordered_foods,
        'most_favorited_foods': most_favorited_foods,
        'highest_rated_foods': highest_rated_foods,
        'least_popular_foods': least_popular_foods,
        'most_active_customers': most_active_customers,
        'customer_visit_stats': customer_visit_stats,
        'customer_order_stats': customer_order_stats,
        'customers_without_recent_orders': customers_without_recent_orders_qs,
        'inactive_customer_count': inactive_customer_count,
        'peak_weekday': peak_weekday,
        'insights': _analytics_insights(
            most_viewed_weekly,
            peak_weekday,
            most_ordered_customer,
            inactive_customer_count,
            current_category_sales,
            previous_category_sales,
        ),
    }


def get_customer_visit_stats():
    return CustomerVisit.objects.filter(
        user__isnull=False,
    ).values(
        'user_id',
        'user__username',
    ).annotate(
        visit_count=Count('id'),
        first_visit=Min('started_at'),
        last_visit=Max('last_activity_at'),
        total_session_seconds=Sum('duration_seconds'),
    ).order_by(
        '-visit_count',
        'user__username',
    )


def get_customer_order_stats():
    return Order.objects.exclude(
        status=Order.STATUS_CANCELLED,
    ).values(
        'user_id',
        'user__username',
    ).annotate(
        order_count=Count('id'),
        completed_orders=Count(
            'id',
            filter=Q(status=Order.STATUS_COMPLETED),
        ),
        total_spent=Sum(
            'total',
            filter=Q(status=Order.STATUS_COMPLETED),
        ),
        average_order_value=Avg(
            'total',
            filter=Q(status=Order.STATUS_COMPLETED),
        ),
        last_order=Max('created_at'),
    ).order_by(
        '-order_count',
        'user__username',
    )


def close_inactive_visits(at=None):
    at = at or timezone.now()
    cutoff = at - timedelta(minutes=30)
    CustomerVisit.objects.filter(
        ended_at__isnull=True,
        last_activity_at__lte=cutoff,
    ).update(ended_at=F('last_activity_at'))


def customers_without_recent_orders(days=30, at=None):
    at = at or timezone.now()
    cutoff = at - timedelta(days=days)
    recent_customer_ids = Order.objects.filter(
        created_at__gte=cutoff,
    ).values('user_id')
    return Profile.objects.filter(
        account_type='customer',
    ).exclude(
        user_id__in=recent_customer_ids,
    ).select_related(
        'user',
    ).order_by(
        'user__username',
    )
