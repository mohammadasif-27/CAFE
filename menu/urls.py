from django.urls import path

from . import views

app_name = 'menu'

urlpatterns = [
    path('foods/<int:food_id>/', views.food_detail, name='food_detail'),
    path('favorites/', views.favorites, name='favorites'),
    path('favorites/toggle/<int:food_id>/', views.toggle_favorite, name='toggle_favorite'),
    path('foods/<int:food_id>/review/', views.add_food_review, name='add_food_review'),
]
