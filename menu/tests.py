from pathlib import Path
from decimal import Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse

from accounts.models import Profile
from activity_tracking.models import CustomerActivity
from core.models import Review
from orders.models import Order, OrderItem
from .models import Favorite, Food


class FoodImageTests(TestCase):
    def test_seeded_menu_photos_exist_and_render(self):
        foods = list(Food.objects.all())
        self.assertTrue(foods)

        page = self.client.get(reverse('home'))
        self.assertEqual(page.status_code, 200)

        for food in foods:
            with self.subTest(food=food.name):
                self.assertTrue(food.image)
                self.assertTrue(Path(settings.MEDIA_ROOT, food.image.name).is_file())
                self.assertContains(page, food.image.url)

    def test_menu_without_an_image_uses_the_photo_fallback(self):
        Food.objects.create(
            name='Image-less test item',
            category='Test',
            price='1.00',
            available=True,
        )

        page = self.client.get(reverse('home'))
        self.assertContains(page, '/static/images/default-food.jpg')
        self.assertTrue(
            Path(settings.BASE_DIR, 'static', 'images', 'default-food.jpg').is_file()
        )


class CustomerMenuFeatureTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.customer = user_model.objects.create_user(
            username='menu-customer',
            password='test-password',
        )
        Profile.objects.create(user=self.customer, account_type='customer')
        self.other_customer = user_model.objects.create_user(
            username='other-customer',
            password='test-password',
        )
        Profile.objects.create(user=self.other_customer, account_type='customer')
        self.owner = user_model.objects.create_user(
            username='menu-owner',
            password='test-password',
        )
        Profile.objects.create(user=self.owner, account_type='owner')
        self.food = Food.objects.create(
            name='Honey Latte',
            category='Coffee',
            price=Decimal('5.00'),
        )
        self.order = Order.objects.create(
            user=self.customer,
            order_number='CAF-MENU-ORDER',
            customer_name='Menu Customer',
            phone='1234567890',
            address='1 Main Street',
            city='Sandur',
            pincode='583119',
            subtotal=Decimal('5.00'),
            delivery_fee=Decimal('40.00'),
            total=Decimal('45.00'),
        )
        OrderItem.objects.create(
            order=self.order,
            food=self.food,
            quantity=1,
            price=self.food.price,
            subtotal=self.food.price,
        )

    def test_food_search_matches_name_and_records_query(self):
        response = self.client.get(reverse('home'), {'q': 'honey'})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Honey Latte')
        self.assertTrue(CustomerActivity.objects.filter(
            activity_type=CustomerActivity.SEARCH,
            search_query='honey',
        ).exists())

    def test_food_search_has_friendly_empty_state(self):
        response = self.client.get(reverse('home'), {'q': 'not-on-menu'})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'No food found')

    def test_category_filters_are_built_from_existing_food_categories(self):
        response = self.client.get(reverse('home'))

        self.assertContains(response, 'data-filter="coffee"')
        self.assertContains(response, 'Coffee')

    def test_customer_can_add_remove_and_view_favorites(self):
        self.client.force_login(self.customer)

        response = self.client.post(
            reverse('menu:toggle_favorite', args=[self.food.pk]),
            {'next': reverse('home')},
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Favorite.objects.filter(user=self.customer, food=self.food).count(), 1)
        self.assertTrue(CustomerActivity.objects.filter(
            user=self.customer,
            food=self.food,
            activity_type=CustomerActivity.FAVORITE_ADDED,
        ).exists())

        favorites_response = self.client.get(reverse('menu:favorites'))
        self.assertContains(favorites_response, 'Honey Latte')

        self.client.post(
            reverse('menu:toggle_favorite', args=[self.food.pk]),
            {'next': reverse('home')},
        )
        self.assertFalse(Favorite.objects.filter(user=self.customer, food=self.food).exists())
        self.assertTrue(CustomerActivity.objects.filter(
            user=self.customer,
            food=self.food,
            activity_type=CustomerActivity.FAVORITE_REMOVED,
        ).exists())

    def test_favorite_database_constraint_prevents_duplicate_rows(self):
        Favorite.objects.create(user=self.customer, food=self.food)

        with self.assertRaises(IntegrityError), transaction.atomic():
            Favorite.objects.create(user=self.customer, food=self.food)

    def test_unavailable_food_cannot_be_added_to_favorites(self):
        self.food.available = False
        self.food.save(update_fields=['available'])
        self.client.force_login(self.customer)

        self.client.post(reverse('menu:toggle_favorite', args=[self.food.pk]))

        self.assertFalse(Favorite.objects.filter(user=self.customer, food=self.food).exists())

    def test_owner_cannot_use_customer_favorites_page(self):
        self.client.force_login(self.owner)

        self.assertEqual(self.client.get(reverse('menu:favorites')).status_code, 403)

    def test_only_customer_who_ordered_food_can_review_it_once_per_order(self):
        self.client.force_login(self.customer)
        response = self.client.post(
            reverse('menu:add_food_review', args=[self.food.pk]),
            {
                'order_id': self.order.pk,
                'rating': '5',
                'message': 'Excellent coffee.',
            },
        )

        self.assertEqual(response.status_code, 302)
        review = Review.objects.get()
        self.assertEqual(review.order, self.order)
        self.assertFalse(review.is_approved)
        self.assertTrue(CustomerActivity.objects.filter(
            user=self.customer,
            food=self.food,
            order=self.order,
            activity_type=CustomerActivity.REVIEW_SUBMITTED,
        ).exists())

        response = self.client.post(
            reverse('menu:add_food_review', args=[self.food.pk]),
            {
                'order_id': self.order.pk,
                'rating': '4',
                'message': 'Duplicate review.',
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Review.objects.filter(order=self.order, food=self.food).count(), 1)

    def test_customer_cannot_review_food_from_another_customers_order(self):
        other_order = Order.objects.create(
            user=self.other_customer,
            order_number='CAF-OTHER-ORDER',
            customer_name='Other Customer',
            phone='1234567890',
            address='2 Main Street',
            city='Sandur',
            pincode='583119',
            subtotal=Decimal('5.00'),
            delivery_fee=Decimal('40.00'),
            total=Decimal('45.00'),
        )
        OrderItem.objects.create(
            order=other_order,
            food=self.food,
            quantity=1,
            price=self.food.price,
            subtotal=self.food.price,
        )
        self.client.force_login(self.customer)

        response = self.client.post(
            reverse('menu:add_food_review', args=[self.food.pk]),
            {
                'order_id': other_order.pk,
                'rating': '5',
                'message': 'This is not my order.',
            },
        )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(Review.objects.filter(order=other_order).exists())

    def test_unapproved_food_review_does_not_change_card_rating(self):
        Review.objects.create(
            user=self.customer,
            food=self.food,
            order=self.order,
            rating=1,
            message='Awaiting moderation.',
            is_approved=False,
        )
        response = self.client.get(reverse('home'))

        self.assertContains(response, 'Not rated yet')
