from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import F, Sum
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme

from activity_tracking.models import CustomerActivity
from activity_tracking.services import record_activity
from menu.models import Food
from .forms import DeliveryForm
from .models import MAX_CART_QUANTITY, CartItem, Order, OrderItem
from .services import add_food_to_cart

DELIVERY_FEE = Decimal('40.00')


def _generate_order_number(order_id):
    return f"CAF-{order_id:04d}"


def _safe_referer(request):
    referer = request.META.get('HTTP_REFERER')
    if referer and url_has_allowed_host_and_scheme(
        referer,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return referer
    return reverse('home')


def add_to_cart(request, food_id):
    if request.method != 'POST':
        return redirect(_safe_referer(request))

    food = get_object_or_404(Food, id=food_id, available=True)
    if not request.user.is_authenticated:
        request.session['pending_cart_action'] = {
            'food_id': food.pk,
            'action': 'add',
        }
        messages.info(request, "Sign in to add this item; it will be added after you log in.")
        return redirect('accounts:login')

    add_food_to_cart(request.user, food, request=request)

    message = f"Added {food.name} to your cart."
    if request.headers.get('x-requested-with') == 'XMLHttpRequest':
        quantity = request.user.cart_items.aggregate(quantity=Sum('quantity'))['quantity'] or 0
        return JsonResponse({
            'success': True,
            'message': message,
            'cart_quantity': quantity,
        })

    messages.success(request, message)
    return redirect(_safe_referer(request))


def order_now(request, food_id):
    if request.method != 'POST':
        return redirect(_safe_referer(request))

    food = get_object_or_404(Food, id=food_id, available=True)
    if not request.user.is_authenticated:
        request.session['pending_cart_action'] = {
            'food_id': food.pk,
            'action': 'order_now',
        }
        messages.info(request, "Sign in to order this item; it will be added after you log in.")
        return redirect('accounts:login')

    add_food_to_cart(request.user, food, request=request)

    messages.success(request, f"{food.name} is now in your cart. Proceed to checkout.")
    return redirect('orders:cart')


@login_required(login_url='accounts:login')
def cart(request):
    cart_items = CartItem.objects.filter(user=request.user).select_related('food')
    total = sum(item.subtotal for item in cart_items)
    return render(request, 'orders/cart.html', {
        'cart_items': cart_items,
        'total': total,
    })


@login_required(login_url='accounts:login')
def update_cart_item(request, item_id):
    if request.method != 'POST':
        return redirect('orders:cart')

    cart_item = get_object_or_404(CartItem, id=item_id, user=request.user)
    action = request.POST.get('action')

    if action == 'increment':
        updated = CartItem.objects.filter(
            pk=cart_item.pk,
            quantity__lt=MAX_CART_QUANTITY,
        ).update(quantity=F('quantity') + 1, updated_at=timezone.now())
        if updated:
            cart_item.refresh_from_db()
            messages.success(request, f"Increased quantity for {cart_item.food.name}.")
        else:
            messages.error(request, f"You can add up to {MAX_CART_QUANTITY} of each food item.")
    elif action == 'decrement':
        if cart_item.quantity > 1:
            CartItem.objects.filter(
                pk=cart_item.pk,
                quantity__gt=1,
            ).update(quantity=F('quantity') - 1, updated_at=timezone.now())
            messages.success(request, f"Decreased quantity for {cart_item.food.name}.")
        else:
            with transaction.atomic():
                cart_item.delete()
                record_activity(
                    request,
                    CustomerActivity.CART_REMOVE,
                    page='Cart',
                    food=cart_item.food,
                )
            messages.success(request, f"Removed {cart_item.food.name} from your cart.")
    elif action == 'remove':
        with transaction.atomic():
            cart_item.delete()
            record_activity(
                request,
                CustomerActivity.CART_REMOVE,
                page='Cart',
                food=cart_item.food,
            )
        messages.success(request, f"Removed {cart_item.food.name} from your cart.")
    else:
        messages.error(request, "Choose a valid cart action.")

    return redirect('orders:cart')


@login_required(login_url='accounts:login')
def checkout(request):
    cart_items = CartItem.objects.filter(user=request.user).select_related('food')
    if not cart_items.exists():
        messages.info(request, 'Your cart is empty. Add items before checking out.')
        return redirect('orders:cart')

    form = DeliveryForm()
    subtotal = sum(item.subtotal for item in cart_items)
    total = subtotal + DELIVERY_FEE
    return render(request, 'orders/checkout.html', {
        'cart_items': cart_items,
        'subtotal': subtotal,
        'delivery_fee': DELIVERY_FEE,
        'total': total,
        'form': form,
    })


@login_required(login_url='accounts:login')
def place_order(request):
    if request.method != 'POST':
        return redirect('orders:checkout')

    cart_items = CartItem.objects.filter(user=request.user).select_related('food')
    if not cart_items.exists():
        messages.error(request, 'Your cart is empty. Please add items before placing an order.')
        return redirect('orders:cart')

    for item in cart_items:
        if not item.food.available:
            messages.error(request, f"{item.food.name} is no longer available.")
            return redirect('orders:cart')

    subtotal = sum(item.subtotal for item in cart_items)
    total = subtotal + DELIVERY_FEE

    form = DeliveryForm(request.POST)
    if not form.is_valid():
        subtotal = sum(item.subtotal for item in cart_items)
        return render(request, 'orders/checkout.html', {
            'cart_items': cart_items,
            'subtotal': subtotal,
            'delivery_fee': DELIVERY_FEE,
            'total': subtotal + DELIVERY_FEE,
            'form': form,
        })

    delivery = form.cleaned_data
    with transaction.atomic():
        order = Order.objects.create(
            user=request.user,
            order_number='TEMP',
            customer_name=delivery['name'],
            phone=delivery['phone'],
            address=delivery['address'],
            city=delivery['city'],
            pincode=delivery['pincode'],
            subtotal=subtotal,
            delivery_fee=DELIVERY_FEE,
            total=total,
        )
        order.order_number = _generate_order_number(order.id)
        order.save(update_fields=['order_number'])

        order_items = []
        for item in cart_items:
            order_items.append(OrderItem(
                order=order,
                food=item.food,
                quantity=item.quantity,
                price=item.food.price,
                subtotal=item.subtotal,
            ))
        OrderItem.objects.bulk_create(order_items)
        record_activity(
            request,
            CustomerActivity.ORDER_PLACED,
            page='Orders',
            order=order,
        )
        cart_items.delete()

    messages.success(request, f"Your order {order.order_number} has been placed successfully.")
    return redirect('orders:order_success', order_number=order.order_number)


@login_required(login_url='accounts:login')
def order_success(request, order_number):
    order = get_object_or_404(Order, order_number=order_number, user=request.user)
    return render(request, 'orders/order_success.html', {'order': order})


@login_required(login_url='accounts:login')
def my_orders(request):
    orders = Order.objects.filter(user=request.user).prefetch_related('items__food')
    return render(request, 'orders/my_orders.html', {'orders': orders})
