from itertools import chain

from django.db.models import Count

from menu.models import Food
from orders.models import Order, OrderItem

from .models import CustomerActivity


def get_recommendations_for_user(user, limit=4):
    if not getattr(user, 'is_authenticated', False) or limit < 1:
        return []

    ordered_ids = list(
        OrderItem.objects.filter(
            order__user=user,
        ).exclude(
            order__status=Order.STATUS_CANCELLED,
        ).order_by(
            '-order__created_at',
        ).values_list(
            'food_id',
            flat=True,
        )[:20]
    )
    viewed_ids = list(
        CustomerActivity.objects.filter(
            user=user,
            activity_type=CustomerActivity.FOOD_VIEW,
            food__isnull=False,
        ).order_by(
            '-timestamp',
        ).values_list(
            'food_id',
            flat=True,
        )[:20]
    )
    favorite_ids = list(
        user.food_favorites.order_by(
            '-created_at',
        ).values_list(
            'food_id',
            flat=True,
        )[:20]
    )
    seed_ids = list(dict.fromkeys(chain(ordered_ids, favorite_ids, viewed_ids)))[:10]
    if not seed_ids:
        return []

    seed_foods = list(Food.objects.filter(pk__in=seed_ids))
    seed_by_id = {food.pk: food for food in seed_foods}
    seed_food = next((seed_by_id[food_id] for food_id in seed_ids if food_id in seed_by_id), None)
    if seed_food is None:
        return []

    related_orders = OrderItem.objects.filter(
        food_id__in=seed_ids,
    ).exclude(
        order__status=Order.STATUS_CANCELLED,
    ).values(
        'order_id',
    )
    co_ordered_foods = list(
        OrderItem.objects.filter(
            order_id__in=related_orders,
            food__available=True,
        ).exclude(
            food_id__in=seed_ids,
        ).values(
            'food_id',
        ).annotate(
            order_count=Count('order_id', distinct=True),
        ).order_by(
            '-order_count',
            'food_id',
        )[:limit]
    )
    candidate_ids = [item['food_id'] for item in co_ordered_foods]
    reasons = {
        food_id: f'Commonly ordered alongside foods like {seed_food.name}.'
        for food_id in candidate_ids
    }

    if len(candidate_ids) < limit:
        candidate_query = Food.objects.filter(
            available=True,
            category__in={food.category for food in seed_foods},
        ).exclude(
            pk__in=seed_ids + candidate_ids,
        ).order_by(
            'name',
        )
        for food in candidate_query[:limit - len(candidate_ids)]:
            candidate_ids.append(food.pk)
            reasons[food.pk] = f'Same category as {seed_food.name}.'

    foods_by_id = Food.objects.in_bulk(candidate_ids)
    return [
        {
            'food': foods_by_id[food_id],
            'reason': reasons[food_id],
        }
        for food_id in candidate_ids
        if food_id in foods_by_id and foods_by_id[food_id].available
    ]
