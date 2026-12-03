
import json
import logging
import re
import secrets
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP, InvalidOperation

from django.shortcuts import render, get_object_or_404, redirect
from django.conf import settings
from django.contrib.auth import login
from django.contrib import messages
from PIL import Image, UnidentifiedImageError
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.contrib.auth.models import User
from django.contrib.auth.decorators import login_required, user_passes_test
from django.db.models import Sum, Avg, Count, F
from django.db import models, transaction
from django.core.mail import send_mail
from django.http import JsonResponse
from django.views.decorators.http import require_POST
from django.utils import timezone

from .models import (
    Product,
    ProductImage,
    Order,
    SiteVisitor,
    ReturnRequest,
    Review,
    BankDetails,
    LoyaltyProfile,
    LoyaltyOrderCredit,
    LoyaltyGiftConfig,
    LoyaltyReward,
)
from .bank_security import (
    encrypt_bank_value,
    decrypt_bank_value,
)


logger = logging.getLogger(__name__)


# â”€â”€ Email helper â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€





def send_admin_new_order_email(order):
    """Send a short new-order alert to Glow Cart admin."""

    try:
        try:
            parsed_items = json.loads(order.items)
            total_items = sum(
                int(item.get('qty', 1))
                for item in parsed_items
            )
        except (ValueError, TypeError, AttributeError):
            total_items = 0

        subject = f"New Order Received - Glow Cart #{order.id}"

        body = (
            "Hello Admin,\n\n"
            "A new order has been successfully placed on Glow Cart.\n\n"
            f"Order ID: #{order.id}\n"
            f"Customer Name: {order.name}\n"
            f"Phone: {order.phone}\n"
            f"Order Value: Rs. {order.total}\n"
            f"Total Items: {total_items}\n"
            f"Order Status: {order.status}\n\n"
            "Please log in to your Glow Cart admin dashboard "
            "to view the complete order details and process it.\n\n"
            "Glow Cart Admin Notification"
        )

        send_mail(
            subject=subject,
            message=body,
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[settings.ADMIN_NOTIFICATION_EMAIL],
            fail_silently=False,
        )

        logger.info("Admin notification sent for Order #%s", order.id)

    except Exception:
        logger.exception(
            "Admin notification failed for Order #%s",
            order.id
        )


def send_order_email(order, recipient, event='confirmed', tracking_id=''):
    """Send customer order status emails."""

    try:
        parsed_items = json.loads(order.items)
        item_lines = '\n'.join(
            f"  - {item.get('name')} x{item.get('qty', 1)} "
            f"Rs. {item.get('price')}"
            for item in parsed_items
        )
    except (ValueError, TypeError):
        item_lines = order.items

    divider = '-' * 42

    if event == 'confirmed':
        subject = f"Order Confirmed - Glow Cart (Order #{order.id})"
        body = (
            f"Dear {order.name},\n\n"
            "Thank you for shopping with Glow Cart!\n"
            "Your order has been confirmed and is being processed.\n\n"
            f"{'=' * 42}\n"
            f"ORDER #{order.id} - CONFIRMED\n"
            f"{'=' * 42}\n"
            f"{item_lines}\n"
            f"{divider}\n"
            f"Total Payable: Rs. {order.total}\n"
            "Payment Mode: Cash on Delivery (COD)\n"
            f"{'=' * 42}\n\n"
            f"Delivery Address: {order.address}\n"
            f"Phone: {order.phone}\n\n"
            "We will notify you once your order is shipped.\n\n"
        )

    elif event == 'pending':
        subject = f"Order Received - Glow Cart (Order #{order.id})"
        body = (
            f"Dear {order.name},\n\n"
            "We have received your order and it is currently pending review.\n\n"
            f"Order ID: #{order.id}\n"
            f"Total: Rs. {order.total}\n"
            "Status: Pending\n\n"
            "You will receive another email once your order is confirmed.\n\n"
        )

    elif event == 'shipped':
        subject = f"Your Order is Shipped - Glow Cart (Order #{order.id})"

        xpressbees_url = (
            f"https://www.xpressbees.com/shipment/tracking?awb={tracking_id}"
            if tracking_id else ""
        )

        tracking_section = (
            f"\nCourier Partner: Xpressbees\n"
            f"Tracking ID: {tracking_id}\n"
            f"Track Here: {xpressbees_url}\n"
            if tracking_id else
            "\nTracking details will be updated shortly.\n"
        )

        body = (
            f"Dear {order.name},\n\n"
            "Great news! Your order has been shipped.\n\n"
            f"{'=' * 42}\n"
            f"ORDER #{order.id} - SHIPPED\n"
            f"{'=' * 42}\n"
            f"{item_lines}\n"
            f"{divider}\n"
            f"Total: Rs. {order.total}\n"
            f"{'=' * 42}\n"
            f"{tracking_section}\n"
            f"Delivery Address: {order.address}\n\n"
            "Expected delivery in 3-5 business days.\n\n"
        )

    elif event == 'delivered':
        subject = f"Order Delivered - Glow Cart (Order #{order.id})"
        body = (
            f"Dear {order.name},\n\n"
            "Your order has been delivered successfully!\n\n"
            f"Order ID: #{order.id}\n"
            f"Total: Rs. {order.total}\n\n"
            "We hope you love your purchase!\n"
            "Please leave a review - it helps us grow.\n\n"
        )

    elif event == 'cancelled':
        reason = (getattr(order, 'cancellation_reason', '') or '').strip()
        reason_section = f"Cancellation reason: {reason}\n\n" if reason else ''
        subject = f"Order Cancelled - Glow Cart (Order #{order.id})"
        body = (
            f"Dear {order.name},\n\n"
            "Your order has been cancelled successfully.\n\n"
            f"Order ID: #{order.id}\n"
            f"Total: Rs. {order.total}\n"
            f"{reason_section}"
            "If you did not request this cancellation or need help, please contact our support team.\n\n"
        )

    else:
        return

    footer = (
        f"{divider}\n"
        "Thank you for shopping with Glow Cart\n"
        "Where Trends Light Up Your Life\n"
        f"{divider}\n"
        "Support: glowcart0811@gmail.com\n"
    )

    try:
        send_mail(
            subject=subject,
            message=body + footer,
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[recipient],
            fail_silently=False,
        )

        logger.info(
            "Email sent to %s for order #%s event=%s",
            recipient, order.id, event
        )

    except Exception as error:
        logger.error(
            "Email failed for order #%s event=%s: %s",
            order.id, event, str(error)
        )


# Visitor tracking helper

def track_visitor(request):
    if not request.session.session_key:
        request.session.create()

    SiteVisitor.objects.update_or_create(
        session_key=request.session.session_key,
        defaults={
            'page': request.path,
            'is_logged_in': request.user.is_authenticated,
        }
    )


#  Public views

def home(request):
    track_visitor(request)
    products = Product.objects.filter(is_active=True)
    return render(request, 'home.html', {'products': products})


def cart(request):
    track_visitor(request)
    return render(request, 'cart.html')


def product_detail(request, id):
    track_visitor(request)

    product = get_object_or_404(
        Product.objects.prefetch_related('additional_images'),
        id=id,
        is_active=True
    )

    product_reviews = Review.objects.filter(
        product=product,
        is_visible=True
    ).select_related('user').order_by('-created_at')

    rating_stats = product_reviews.aggregate(
        average=Avg('rating'),
        count=Count('id')
    )

    return render(request, 'product.html', {
        'product': product,
        'product_reviews': product_reviews,
        'average_rating': rating_stats['average'],
        'review_count': rating_stats['count'],
    })


@login_required
def checkout(request):
    track_visitor(request)

    if request.method == 'POST':
        name = request.POST.get('name', '').strip()
        street = request.POST.get('street', '').strip()
        city = request.POST.get('city', '').strip()
        state = request.POST.get('state', '').strip()
        pincode = request.POST.get('pincode', '').strip()
        phone = request.POST.get('phone', '').strip()
        email = request.POST.get('email', '').strip()
        promo = request.POST.get('promo', '').strip().upper()
        reward_coupon = request.POST.get(
            'reward_coupon', ''
        ).strip().upper()


        def checkout_error(message):
            return render(request, 'checkout.html', {
                'is_first_order': not Order.objects.filter(
                    user=request.user
                ).exists(),
                'error': message,
                'reward_coupon': reward_coupon,
            })

        if request.POST.get('terms_accepted') != 'on':
            return checkout_error(
                'Please accept the Terms & Conditions before placing your order.'
            )

        if promo:
            return checkout_error(
                'Promo codes are no longer available.'
            )


        if not all([name, street, city, state, pincode, phone]):
            return checkout_error(
                'Please complete all required delivery details.'
            )

        try:
            cart_items = json.loads(request.POST.get('items', ''))
            if not isinstance(cart_items, list) or not cart_items:
                raise ValueError
        except (ValueError, TypeError):
            return checkout_error(
                'Your cart is invalid. Please refresh it and try again.'
            )

        quantities = {}

        try:
            for item in cart_items:
                product_id = int(item['id'])
                qty = int(item['qty'])

                if product_id <= 0 or qty <= 0 or qty > 100:
                    raise ValueError

                quantities[product_id] = (
                    quantities.get(product_id, 0) + qty
                )

            if not quantities:
                raise ValueError

        except (KeyError, TypeError, ValueError):
            return checkout_error(
                'Your cart contains invalid items. Please update your cart.'
            )

        try:
            with transaction.atomic():
                products = list(
                    Product.objects.select_for_update()
                    .filter(
                        id__in=quantities.keys(),
                        is_active=True
                    )
                    .order_by('id')
                )

                if len(products) != len(quantities):
                    raise ValueError(
                        'A product in your cart is no longer available.'
                    )

                order_items = []
                subtotal = Decimal('0')

                for product in products:
                    qty = quantities[product.id]

                    if product.stock is None:
                        raise ValueError(
                            f'{product.name} has availability on request '
                            f'and cannot be ordered yet.'
                        )

                    if product.stock < qty:
                        raise ValueError(
                            f'Only {product.stock} unit(s) of '
                            f'{product.name} are currently available.'
                        )

                    price = Decimal(str(product.price))
                    subtotal += price * qty

                    order_items.append({
                        'id': product.id,
                        'name': product.name,
                        'price': product.price,
                        'qty': qty,
                    })

                reward = None

                if reward_coupon:
                    if request.user.is_staff:
                        raise ValueError(
                            'Staff accounts cannot redeem Rewards Club gifts.'
                        )

                    reward = (
                        LoyaltyReward.objects.select_for_update()
                        .filter(
                            user=request.user,
                            coupon_code=reward_coupon,
                            status='Claimed',
                            milestone_credit__status__in=[
                                'Provisional',
                                'Confirmed',
                            ],
                        )
                        .first()
                    )

                    if not reward:
                        raise ValueError(
                            'This Rewards Club coupon is invalid, already used, '
                            'or currently not eligible.'
                        )

                discount = Decimal('0')
                shipping = Decimal('0')

                total = int(
                    subtotal.quantize(
                        Decimal('1'),
                        rounding=ROUND_HALF_UP
                    )
                )

                address = f'{street}, {city}, {state} - {pincode}'

                if email and not request.user.email:
                    request.user.email = email
                    request.user.save(update_fields=['email'])

                order = Order.objects.create(
                    user=request.user,
                    name=name,
                    address=address,
                    street=street,
                    city=city,
                    state=state,
                    pincode=pincode,
                    phone=phone,
                    email=email or request.user.email,
                    items=json.dumps(order_items),
                    total=total,
                    status='Confirmed',
                )

                if reward:
                    reward.status = 'Assigned'
                    reward.assigned_order = order
                    reward.redeemed_at = timezone.now()
                    reward.save(update_fields=[
                        'status',
                        'assigned_order',
                        'redeemed_at',
                        'updated_at',
                    ])

                for product in products:
                    product.stock -= quantities[product.id]
                    product.save(update_fields=['stock'])

                transaction.on_commit(
                    lambda order=order: send_admin_new_order_email(order)
                )

                recipient = request.user.email or email
                if recipient:
                    send_order_email(order, recipient, event='confirmed')
            request.session['clear_cart_after_order'] = True
            return redirect('/review/order/')

        except ValueError as error:
            return checkout_error(str(error))

    return render(request, 'checkout.html', {
        'is_first_order': not Order.objects.filter(
            user=request.user
        ).exists()
    })


def success(request):
    return render(request, 'success.html')


def policy(request):
    return render(request, 'policy.html')


def cancellation_policy(request):
    return render(request, 'cancellation_policy.html')

def terms_and_conditions(request):
    return render(request, 'terms.html')


def faq(request):
    return render(request, 'faq.html')


def rewards_club_rules(request):
    track_visitor(request)
    return render(request, 'rewards_club_rules.html')


def signup(request):
    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        password = request.POST.get('password')
        password2 = request.POST.get('password2')
        email = request.POST.get('email', '').strip()

        if not username or not password or not email:
            return render(request, 'signup.html', {
                'error': 'All fields are required.'
            })


        if password != password2:
            return render(request, 'signup.html', {
                'error': 'Passwords do not match.'
            })

        try:
            validate_password(password)
        except ValidationError as error:
            return render(request, 'signup.html', {
                'error': ' '.join(error.messages)
            })

        if User.objects.filter(username=username).exists():
            return render(request, 'signup.html', {
                'error': 'Username already taken.'
            })


        if User.objects.filter(username=username).exists():
            return render(request, 'signup.html', {
                'error': 'Username already taken.'
            })

        if User.objects.filter(email=email).exists():
            return render(request, 'signup.html', {
                'error': 'Email already registered.'
            })

        user = User.objects.create_user(
            username=username,
            password=password,
            email=email
        )
        login(request, user)
        return redirect('/')

    return render(request, 'signup.html')



def forgot_username(request):
    submitted = False

    if request.method == 'POST':
        email = request.POST.get('email', '').strip()
        submitted = True

        if email:
            usernames = list(
                User.objects.filter(
                    email__iexact=email,
                    is_active=True
                ).exclude(username='').values_list('username', flat=True)
            )

            if usernames:
                username_list = '\n'.join(
                    f'- {username}' for username in usernames
                )
                body = (
                    "Hello,\n\n"
                    "A username recovery request was made for your Glow Cart account.\n\n"
                    f"Your username(s):\n{username_list}\n\n"
                    "If you did not request this, you can ignore this email.\n\n"
                    "Glow Cart Support\n"
                    "glowcart0811@gmail.com"
                )
                try:
                    send_mail(
                        'Your Glow Cart username recovery',
                        body,
                        settings.DEFAULT_FROM_EMAIL,
                        [email],
                        fail_silently=False,
                    )
                except Exception:
                    logger.exception(
                        "Username recovery email could not be sent."
                    )

    return render(
        request,
        'forgot_username.html',
        {'submitted': submitted}
    )


@login_required
def my_orders(request):
    raw_orders = Order.objects.filter(
        user=request.user
    ).order_by('-id')

    orders = []

    for order in raw_orders:
        try:
            items = json.loads(order.items)
        except (ValueError, TypeError):
            items = []

        orders.append({
            'id': order.id,
            'items': items,
            'address': order.address,
            'phone': order.phone,
            'total': order.total,
            'status': order.status,
            'tracking_id': order.tracking_id,
            'can_cancel': (
    order.status in ('Pending', 'Confirmed')
    and not order.tracking_id
),
        })

    return render(request, 'orders.html', {'orders': orders})



@login_required
@require_POST
def cancel_order(request, order_id):
    with transaction.atomic():
        order = get_object_or_404(
            Order.objects.select_for_update(),
            id=order_id,
            user=request.user
        )

        if order.status not in ('Pending', 'Confirmed'):
            messages.error(
                request,
                'This order can no longer be cancelled.'
            )
            return redirect('orders')

        if order.tracking_id:
            messages.error(
                request,
                'This order cannot be cancelled because tracking has been assigned.'
            )
            return redirect('orders')

        reason = request.POST.get(
            'cancellation_reason', ''
        ).strip()[:1000]

        if not reason:
            messages.error(
                request,
                'Please provide a cancellation reason before cancelling your order.'
            )
            return redirect('orders')

        try:
            items = json.loads(order.items)

            if not isinstance(items, list) or not items:
                raise ValueError

            product_quantities = {}

            for item in items:
                if not isinstance(item, dict):
                    raise ValueError

                product_id = item.get('id')
                qty = item.get('qty')

                if (
                    not isinstance(product_id, int)
                    or isinstance(product_id, bool)
                    or product_id <= 0
                    or not isinstance(qty, int)
                    or isinstance(qty, bool)
                    or not 0 < qty <= 100
                ):
                    raise ValueError

                product_quantities[product_id] = (
                    product_quantities.get(product_id, 0) + qty
                )

        except (ValueError, TypeError):
            messages.error(
                request,
                'Order items could not be verified. Please contact support.'
            )
            return redirect('orders')

        products = list(
            Product.objects.select_for_update().filter(
                id__in=product_quantities.keys()
            )
        )

        # Do not cancel or restore partial stock if any product is missing.
        if len(products) != len(product_quantities):
            messages.error(
                request,
                'Some order products could not be found. Please contact support.'
            )
            return redirect('orders')

        for product in products:
            if product.stock is not None:
                product.stock += product_quantities[product.id]
                product.save(update_fields=['stock'])

        # Restore any gift assigned to this order when it is
        # cancelled before dispatch, so the customer can use it again.
        assigned_rewards = LoyaltyReward.objects.select_for_update().filter(
            assigned_order=order,
            status='Assigned',
        )

        for reward in assigned_rewards:
            reward.status = 'Claimed'
            reward.assigned_order = None
            reward.redeemed_at = None
            reward.save(update_fields=[
                'status',
                'assigned_order',
                'redeemed_at',
                'updated_at',
            ])

        order.status = 'Cancelled'
        order.cancelled_at = timezone.now()
        order.cancellation_reason = reason

        order.save(update_fields=[
            'status',
            'cancelled_at',
            'cancellation_reason',
        ])

    recipient = order.email or request.user.email
    if recipient:
        send_order_email(order, recipient, event='cancelled')

    messages.success(
        request,
        f'Order #{order.id} has been cancelled successfully.'
    )

    return redirect('orders')


#  Admin views


@user_passes_test(lambda u: u.is_staff, login_url='/login/')
def dashboard(request):
    cutoff = timezone.now() - timedelta(minutes=5)
    SiteVisitor.objects.filter(last_seen__lt=cutoff).delete()

    live_count = SiteVisitor.objects.count()
    live_visitors = SiteVisitor.objects.order_by('-last_seen')[:20]

    # Exclude cancelled orders from all sales analytics.
    sales_orders = Order.objects.exclude(
        status='Cancelled'
    ).order_by('-created_at')

    total_orders = sales_orders.count()

    total_revenue = Order.objects.exclude(
    status='Cancelled'
).aggregate(
    rev=Sum('total')
)['rev'] or 0

    total_units_sold = 0
    product_stats = {}

    # Include all products so unsold products can appear
    # in the slowest-selling products list.
    for product in Product.objects.all():
        product_stats[product.id] = {
            'product_id': product.id,
            'name': product.name,
            'units_sold': 0,
            'revenue': Decimal('0'),
            'order_count': 0,
        }

    # Monthly sales: current month and previous five months.
    now = timezone.localtime(timezone.now())
    current_month_index = now.year * 12 + now.month - 1

    monthly_sales = []

    for offset in range(5, -1, -1):
        month_index = current_month_index - offset
        year = month_index // 12
        month = month_index % 12 + 1

        monthly_sales.append({
            'year': year,
            'month': month,
            'label': timezone.datetime(
                year, month, 1
            ).strftime('%b %Y'),
            'revenue': 0,
            'orders': 0,
        })

    monthly_lookup = {
        (item['year'], item['month']): item
        for item in monthly_sales
    }

    # Parse historical order item snapshots.
    for order in sales_orders:
        try:
            items = json.loads(order.items)

            if not isinstance(items, list):
                continue

        except (ValueError, TypeError):
            continue

        order_product_ids = set()

        for item in items:
            if not isinstance(item, dict):
                continue

            product_id = item.get('id')
            qty = item.get('qty')
            price = item.get('price')

            if (
                not isinstance(product_id, int)
                or isinstance(product_id, bool)
                or not isinstance(qty, int)
                or isinstance(qty, bool)
                or qty <= 0
                or qty > 100
            ):
                continue

            try:
                item_revenue = Decimal(str(price)) * qty
            except (InvalidOperation, TypeError, ValueError):
                continue

            if not item_revenue.is_finite():
                continue

            if product_id not in product_stats:
                product_stats[product_id] = {
                    'product_id': product_id,
                    'name': str(item.get('name') or 'Unknown Product'),
                    'units_sold': 0,
                    'revenue': Decimal('0'),
                    'order_count': 0,
                }

            stats = product_stats[product_id]
            stats['units_sold'] += qty
            stats['revenue'] += item_revenue

            total_units_sold += qty
            order_product_ids.add(product_id)

        for product_id in order_product_ids:
            product_stats[product_id]['order_count'] += 1

        # Monthly figures use order totals, not product subtotals.
        if order.created_at:
            order_date = timezone.localtime(order.created_at)
            month_data = monthly_lookup.get(
                (order_date.year, order_date.month)
            )

            if month_data:
                month_data['revenue'] += order.total
                month_data['orders'] += 1

    # Best-selling: highest units sold first.
    best_selling_products = sorted(
        product_stats.values(),
        key=lambda item: (
            -item['units_sold'],
            -item['revenue']
        )
    )[:5]

    # Slowest-selling: lowest units sold first.
    slowest_selling_products = sorted(
        product_stats.values(),
        key=lambda item: (
            item['units_sold'],
            item['revenue'],
            item['name'].lower()
        )
    )[:5]

    for item in best_selling_products + slowest_selling_products:
        item['revenue'] = round(item['revenue'], 2)

    max_monthly_revenue = max(
        (item['revenue'] for item in monthly_sales),
        default=0
    )

    for item in monthly_sales:
        item['bar_height'] = (
            round(item['revenue'] / max_monthly_revenue * 100)
            if max_monthly_revenue else 0
        )

    total_users = User.objects.count()
    total_products = Product.objects.count()
        # Product-wise sales analytics. Cancelled orders are excluded.
    sales_by_product = {}

    for product in Product.objects.all():
        sales_by_product[product.name] = {
            'name': product.name,
            'units_sold': 0,
            'revenue': Decimal('0'),
            'order_ids': set(),
        }

    sales_orders = Order.objects.exclude(
        status='Cancelled'
    ).order_by('-created_at')

    # Last 7 days, including today.
    today = timezone.localdate()
    daily_sales = {}

    for offset in range(6, -1, -1):
        day = today - timedelta(days=offset)
        daily_sales[day] = {
            'date': day.strftime('%d %b'),
            'orders': 0,
            'revenue': Decimal('0'),
        }

    for order in sales_orders:
        try:
            items = json.loads(order.items)
            if not isinstance(items, list):
                continue
        except (ValueError, TypeError):
            continue

        order_has_valid_item = False

        for item in items:
            if not isinstance(item, dict):
                continue

            name = str(item.get('name', '')).strip()
            try:
                qty = int(item.get('qty', 0))
                price = Decimal(str(item.get('price', 0)))
            except (ValueError, TypeError, InvalidOperation):
                continue

            if not name or qty <= 0 or price < 0:
                continue

            if name not in sales_by_product:
                sales_by_product[name] = {
                    'name': name,
                    'units_sold': 0,
                    'revenue': Decimal('0'),
                    'order_ids': set(),
                }

            product_sales = sales_by_product[name]
            product_sales['units_sold'] += qty
            product_sales['revenue'] += price * qty
            product_sales['order_ids'].add(order.id)
            order_has_valid_item = True

        if (
            order_has_valid_item
            and order.created_at
            and timezone.localtime(order.created_at).date() in daily_sales
        ):
            order_day = timezone.localtime(order.created_at).date()
            daily_sales[order_day]['orders'] += 1
            daily_sales[order_day]['revenue'] += Decimal(str(order.total or 0))

    product_sales_list = [
        {
            'name': data['name'],
            'units_sold': data['units_sold'],
            'revenue': data['revenue'],
            'order_count': len(data['order_ids']),
        }
        for data in sales_by_product.values()
    ]

    top_selling_products = sorted(
        product_sales_list,
        key=lambda item: (item['units_sold'], item['revenue']),
        reverse=True
    )[:5]

    bottom_selling_products = sorted(
        product_sales_list,
        key=lambda item: (item['units_sold'], item['revenue'])
    )[:5]

    daily_sales_list = [
        {
            **data,
            'revenue': data['revenue'],
        }
        for data in daily_sales.values()
    ]

    sales_summary = {
        'units_sold': sum(
            item['units_sold'] for item in product_sales_list
        ),
        'revenue': sum(
            (item['revenue'] for item in product_sales_list),
            Decimal('0')
        ),
        'products_sold': sum(
            1 for item in product_sales_list if item['units_sold'] > 0
        ),
    }

    status_counts = {
        'Pending': Order.objects.filter(status='Pending').count(),
        'Confirmed': Order.objects.filter(status='Confirmed').count(),
        'Shipped': Order.objects.filter(status='Shipped').count(),
        'Delivered': Order.objects.filter(status='Delivered').count(),
    }

    latest_orders = Order.objects.select_related(
        'user'
    ).order_by('-id')[:10]

    pending_returns = ReturnRequest.objects.filter(
        status='Pending'
    ).count()

    pending_refunds = ReturnRequest.objects.filter(
        request_type='Return',
        status__in=['Approved', 'Completed'],
        refund_status='Pending'
    ).exclude(
        refund_account_number_encrypted=''
    ).count()

    return_counts = {
        'Return': ReturnRequest.objects.filter(
            request_type='Return',
            status='Pending'
        ).count(),
        'Exchange': ReturnRequest.objects.filter(
            request_type='Exchange',
            status='Pending'
        ).count(),
        'Replace': ReturnRequest.objects.filter(
            request_type='Replace',
            status='Pending'
        ).count(),
    }

    latest_returns = ReturnRequest.objects.select_related(
        'order', 'user'
    ).order_by('-created_at')[:5]

    return render(request, 'dashboard.html', {
        'total_orders': total_orders,
        'total_revenue': total_revenue,
        'total_units_sold': total_units_sold,
        'best_selling_products': best_selling_products,
        'slowest_selling_products': slowest_selling_products,
        'monthly_sales': monthly_sales,
        'total_users': total_users,
        'total_products': total_products,
        'sales_summary': sales_summary,
        'top_selling_products': top_selling_products,
        'bottom_selling_products': bottom_selling_products,
        'daily_sales': daily_sales_list,
        'pending_refunds': pending_refunds,
        'status_counts': status_counts,
        'latest_orders': latest_orders,
        'live_count': live_count,
        'live_visitors': live_visitors,
        'pending_returns': pending_returns,
        'return_counts': return_counts,
        'latest_returns': latest_returns,
    })



@user_passes_test(lambda u: u.is_staff, login_url='/login/')
def live_visitors_api(request):
    """JSON endpoint polled every 30s by dashboard JS."""
    cutoff = timezone.now() - timedelta(minutes=5)
    SiteVisitor.objects.filter(last_seen__lt=cutoff).delete()

    visitors = list(
        SiteVisitor.objects.values(
            'page', 'is_logged_in', 'last_seen'
        )
    )

    for visitor in visitors:
        visitor['last_seen'] = visitor['last_seen'].strftime('%H:%M:%S')

    return JsonResponse({
        'count': len(visitors),
        'visitors': visitors
    })


@user_passes_test(lambda u: u.is_staff, login_url='/login/')
def manage_orders(request):
    all_orders = Order.objects.select_related(
        'user'
    ).order_by('-created_at', '-id')

    search_query = request.GET.get('q', '').strip()

    if search_query:
        all_orders = all_orders.filter(
            models.Q(name__icontains=search_query) |
            models.Q(phone__icontains=search_query) |
            models.Q(email__icontains=search_query) |
            models.Q(user__username__icontains=search_query) |
            models.Q(id__icontains=search_query)
        )

    status_filter = request.GET.get('status', '').strip()
    valid_statuses = [
        'Pending', 'Confirmed', 'Shipped', 'Delivered'
    ]

    if status_filter in valid_statuses:
        all_orders = all_orders.filter(status=status_filter)

    total_orders = Order.objects.count()
    pending_orders = Order.objects.filter(status='Pending').count()
    confirmed_orders = Order.objects.filter(status='Confirmed').count()
    shipped_orders = Order.objects.filter(status='Shipped').count()
    delivered_orders = Order.objects.filter(status='Delivered').count()

    return render(request, 'manage_orders.html', {
        'orders': all_orders,
        'search_query': search_query,
        'status_filter': status_filter,
        'status_choices': Order.STATUS_CHOICES,
        'total_orders': total_orders,
        'pending_orders': pending_orders,
        'confirmed_orders': confirmed_orders,
        'shipped_orders': shipped_orders,
        'delivered_orders': delivered_orders,
    })


@user_passes_test(lambda u: u.is_staff, login_url='/login/')
def order_details(request, order_id):
    order = get_object_or_404(
        Order.objects.select_related('user'),
        id=order_id
    )

    try:
        order_items = json.loads(order.items)
    except (ValueError, TypeError):
        order_items = []

    return render(request, 'order_details.html', {
        'order': order,
        'order_items': order_items,
    })


# â”€â”€ Rewards Club logic â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

def recover_loyalty_milestones(user):
    """Recover missing rewards from eligible delivered-order credits."""
    if not user or user.is_staff:
        return 0

    created_count = 0
    milestones = [(1, 5), (2, 10), (3, 15), (4, 20)]

    with transaction.atomic():
        eligible_credits = list(
            LoyaltyOrderCredit.objects
            .select_for_update()
            .filter(
                user=user,
                status__in=["Provisional", "Confirmed"],
            )
            .exclude(order__status__in=["Cancelled", "Canceled"])
            .order_by("delivered_at", "created_at", "pk")
        )

        qualifying_count = len(eligible_credits)

        if qualifying_count >= 20:
            profile, _ = LoyaltyProfile.objects.get_or_create(user=user)
            if not profile.level_four_permanent:
                profile.level_four_permanent = True
                profile.level_four_achieved_at = timezone.now()
                profile.save(update_fields=[
                    "level_four_permanent",
                    "level_four_achieved_at",
                ])

        for level, required_orders in milestones:
            if qualifying_count < required_orders:
                continue

            gift_config = LoyaltyGiftConfig.objects.filter(
                level=level,
                milestone_orders=required_orders,
                is_active=True,
            ).first()

            if not gift_config:
                continue

            milestone_credit = eligible_credits[required_orders - 1]

            if LoyaltyReward.objects.select_for_update().filter(
                milestone_credit=milestone_credit
            ).exists():
                continue

            active_reward_exists = (
                LoyaltyReward.objects
                .select_for_update()
                .filter(user=user, milestone_level=level)
                .exclude(status__in=["Revoked", "Expired"])
                .exists()
            )
            if active_reward_exists:
                continue

            coupon_code = None
            for _ in range(20):
                candidate = secrets.token_hex(4).upper()
                if not LoyaltyReward.objects.filter(
                    coupon_code=candidate
                ).exists():
                    coupon_code = candidate
                    break

            if not coupon_code:
                raise RuntimeError(
                    "Could not generate a unique Rewards Club coupon."
                )

            LoyaltyReward.objects.create(
                user=user,
                milestone_credit=milestone_credit,
                milestone_level=level,
                milestone_orders=required_orders,
                coupon_code=coupon_code,
                gift_name_snapshot=(
                    gift_config.gift_name
                    if gift_config.gift_name
                    else "Surprise Gift"
                ),
                gift_description_snapshot=gift_config.description or "",
                gift_image_snapshot=(
                    gift_config.image.name if gift_config.image else ""
                ),
                status="Available",
                stock_reserved=False,
            )
            created_count += 1

    return created_count


def recover_all_loyalty_milestones():
    """Recheck all customers after an admin saves gift configuration."""
    customer_ids = (
        LoyaltyOrderCredit.objects
        .filter(status__in=["Provisional", "Confirmed"])
        .exclude(order__status__in=["Cancelled", "Canceled"])
        .values_list("user_id", flat=True)
        .distinct()
    )

    total_created = 0
    for customer_id in customer_ids:
        credit = (
            LoyaltyOrderCredit.objects
            .filter(user_id=customer_id)
            .select_related("user")
            .first()
        )
        if credit:
            total_created += recover_loyalty_milestones(credit.user)

    return total_created

@transaction.atomic
def unlock_loyalty_milestone(user):
    recover_loyalty_milestones(user)
    """Unlock a reward when a customer reaches an exact milestone."""

    # Staff/admin accounts are never eligible for Rewards Club.
    if user.is_staff:
        return []

    milestones = {
        5: 1,
        10: 2,
        15: 3,
        20: 4,
    }

    profile, _ = LoyaltyProfile.objects.get_or_create(user=user)

    profile = LoyaltyProfile.objects.select_for_update().get(
        pk=profile.pk
    )

    credits = list(
        LoyaltyOrderCredit.objects.filter(
            user=user,
            user__is_staff=False,
            status__in=['Provisional', 'Confirmed']
        ).order_by('delivered_at', 'id')
    )

    qualifying_count = len(credits)
    created_rewards = []

    # Level 4 becomes permanent at 20 qualifying delivered orders.
    if qualifying_count >= 20 and not profile.level_four_permanent:
        profile.level_four_permanent = True
        profile.level_four_achieved_at = timezone.now()
        profile.save(update_fields=[
            'level_four_permanent',
            'level_four_achieved_at',
        ])

    # Unlock only at the exact milestone count.
    if qualifying_count not in milestones:
        return created_rewards

    level = milestones[qualifying_count]
    milestone_credit = credits[qualifying_count - 1]

    if LoyaltyReward.objects.filter(
        milestone_credit=milestone_credit
    ).exists():
        return created_rewards

    gift_config = (
        LoyaltyGiftConfig.objects
        .filter(level=level)
        .first()
    )

    coupon_code = None

    for _ in range(10):
        candidate = f"GLOW-{secrets.token_hex(4).upper()}"

        if not LoyaltyReward.objects.filter(
            coupon_code=candidate
        ).exists():
            coupon_code = candidate
            break

    if not coupon_code:
        raise ValueError(
            'Could not generate a unique Rewards Club coupon.'
        )

    reward = LoyaltyReward.objects.create(
        user=user,
        milestone_credit=milestone_credit,
        milestone_level=level,
        milestone_orders=qualifying_count,
        coupon_code=coupon_code,
        gift_name_snapshot=(
            gift_config.gift_name
            if gift_config and gift_config.gift_name
            else 'Surprise Gift'
        ),
        gift_description_snapshot=(
            gift_config.description
            if gift_config and gift_config.description
            else ''
        ),
        gift_image_snapshot=(
            gift_config.image.name
            if gift_config and gift_config.image
            else ''
        ),
        status='Available',
        stock_reserved=False,
    )


    created_rewards.append(reward)

    return created_rewards



@user_passes_test(lambda u: u.is_staff, login_url='/login/')
@require_POST
def update_order_status(request, order_id):
    with transaction.atomic():
        order = get_object_or_404(
            Order.objects.select_for_update(),
            id=order_id
        )

        if request.method == 'POST':
            new_status = request.POST.get('status')
            tracking_id = request.POST.get(
                'tracking_id', ''
            ).strip()

            # Cancelled orders can never be reactivated.
            if order.status == 'Cancelled':
                messages.error(
                    request,
                    'Cancelled orders cannot be reactivated.'
                )
                return redirect('manage_orders')

            allowed_statuses = [
                'Pending',
                'Confirmed',
                'Accepted',
                'Pickup Scheduled',
                'Shipped',
                'Delivered',
            ]

            if new_status not in allowed_statuses:
                messages.error(
                    request,
                    'Invalid order status.'
                )
                return redirect('manage_orders')

            # Prevent moving an order backwards in fulfilment.
            status_order = {
                'Pending': 0,
                'Confirmed': 1,
                'Accepted': 2,
                'Pickup Scheduled': 3,
                'Shipped': 4,
                'Delivered': 5,
            }

            old_status = order.status

            if (
                old_status in status_order
                and status_order[new_status] < status_order[old_status]
            ):
                messages.error(
                    request,
                    'Order status cannot be moved backwards.'
                )
                return redirect('manage_orders')

            order.status = new_status

            if tracking_id:
                order.tracking_id = tracking_id

            # Record the actual first delivery time only once.
            if new_status == 'Delivered' and order.delivered_at is None:
                order.delivered_at = timezone.now()

            order.save()

            # Preserve existing Rewards Club delivery credit behaviour.
            if (
                new_status == 'Delivered'
                and old_status != 'Delivered'
                and order.user_id
                and not order.user.is_staff
                and order.delivered_at
            ):
                LoyaltyOrderCredit.objects.get_or_create(
                    order=order,
                    defaults={
                        'user': order.user,
                        'status': 'Provisional',
                        'delivered_at': order.delivered_at,
                    }
                )

                LoyaltyProfile.objects.get_or_create(
                    user=order.user
                )

                unlock_loyalty_milestone(order.user)

            # Preserve existing order-status email behaviour.
            if new_status != old_status:
                recipient = order.user.email if order.user else ''

                if recipient:
                    send_order_email(
                        order,
                        recipient,
                        event=new_status.lower(),
                        tracking_id=order.tracking_id
                    )

    return redirect('manage_orders')


@login_required
@require_POST
def claim_loyalty_reward(request, reward_id):
    if request.user.is_staff:
        messages.error(
            request,
            'Staff accounts are not eligible for Rewards Club.'
        )
        return redirect('user_dashboard')

    with transaction.atomic():
        reward = get_object_or_404(
            LoyaltyReward.objects.select_for_update().select_related(
                'milestone_credit'
            ),
            id=reward_id,
            user=request.user,
        )

        if reward.status == 'Claimed':
            messages.info(
                request,
                'You have already claimed this reward.'
            )

        elif (
            reward.status != 'Available'
            or reward.milestone_credit.status not in (
                'Provisional',
                'Confirmed'
            )
        ):
            messages.error(
                request,
                'This reward is currently not eligible for claiming.'
            )

        else:
            reward.status = 'Claimed'
            reward.claimed_at = timezone.now()
            reward.save(update_fields=[
                'status',
                'claimed_at',
                'updated_at',
            ])

            messages.success(
                request,
                'Your surprise gift has been successfully claimed!'
            )

    return redirect('user_dashboard')


def validate_uploaded_image(uploaded_file):
    if uploaded_file.size > 5 * 1024 * 1024:
        raise ValueError('Each image must be 5 MB or smaller.')

    try:
        uploaded_file.seek(0)

        with Image.open(uploaded_file) as img:
            if img.format not in ('JPEG', 'PNG', 'WEBP'):
                raise ValueError(
                    'Only JPG, PNG and WEBP images are allowed.'
                )
            img.verify()

        uploaded_file.seek(0)

    except (UnidentifiedImageError, OSError):
        raise ValueError('The uploaded file is not a valid image.')


@user_passes_test(lambda u: u.is_staff, login_url='/login/')
def manage_products(request):
    products = Product.objects.all().order_by('-id')
    error = ''
    editing_product = None

    if request.method == 'POST':
        product_id = request.POST.get('product_id', '').strip()

        if product_id:
            editing_product = get_object_or_404(
                Product,
                id=product_id
            )

        name = request.POST.get('name', '').strip()
        price = request.POST.get('price', '').strip()
        sku = request.POST.get('sku', '').strip() or None
        stock_value = request.POST.get('stock', '').strip()
        description = request.POST.get('description', '').strip()
        is_active = request.POST.get('is_active') == 'on'
        image = request.FILES.get('image')
        additional_images = request.FILES.getlist('additional_images')[:4]

        try:
            if image:
                validate_uploaded_image(image)

            for extra_image in additional_images:
                validate_uploaded_image(extra_image)

        except ValueError as validation_error:
            error = str(validation_error)

        if error:
            pass
        elif not name or not price:
            error = 'Product name and price are required.'
        else:
            try:
                price = int(price)
                stock = int(stock_value) if stock_value else None

                if price < 0 or (stock is not None and stock < 0):
                    raise ValueError

                duplicate_sku = (
                    Product.objects.filter(sku=sku).exclude(
                        id=editing_product.id if editing_product else None
                    ).exists()
                    if sku else False
                )

                if duplicate_sku:
                    error = 'This SKU is already assigned to another product.'

                elif not editing_product and not image:
                    error = 'Please upload a product image.'

                else:
                    product = editing_product or Product()

                    product.name = name
                    product.price = price
                    product.sku = sku
                    product.stock = stock
                    product.description = description
                    product.is_active = is_active

                    if image:
                        product.image = image

                    product.save()

                    for extra_image in additional_images:
                        ProductImage.objects.create(
                            product=product,
                            image=extra_image
                        )

                    return redirect('manage_products')

            except ValueError:
                error = 'Enter a valid price and stock quantity.'

    products = Product.objects.all().order_by('-id')

    return render(request, 'manage_products.html', {
        'products': products,
        'error': error,
        'editing_product': editing_product,
    })



@user_passes_test(lambda u: u.is_staff, login_url='/login/')
@require_POST
def delete_product(request, product_id):
    product = get_object_or_404(Product, id=product_id)
    product.delete()
    return redirect('manage_products')


@user_passes_test(lambda u: u.is_staff, login_url='/login/')
def manage_customers(request):
    customers = User.objects.filter(
        is_staff=False
    ).order_by('-date_joined')

    customer_data = []

    for customer in customers:
        customer_data.append({
            'username': customer.username,
            'email': customer.email,
            'joined': customer.date_joined.strftime('%d %b %Y'),
            'order_count': Order.objects.filter(user=customer).count(),
            'total_spent': Order.objects.filter(
                user=customer
            ).aggregate(t=Sum('total'))['t'] or 0,
        })

    return render(
        request,
        'manage_customers.html',
        {'customers': customer_data}
    )


@user_passes_test(lambda u: u.is_staff, login_url='/login/')
def manage_rewards(request):
    if request.method == 'POST':
        initialize_gift_levels = request.POST.get('initialize_gift_levels')
        if initialize_gift_levels:
            created_count = 0
            with transaction.atomic():
                for level, milestone_orders in [(1, 5), (2, 10), (3, 15), (4, 20)]:
                    _, created = LoyaltyGiftConfig.objects.get_or_create(
                        level=level,
                        defaults={
                            'milestone_orders': milestone_orders,
                            'gift_name': '',
                            'description': '',
                            'stock': 0,
                            'is_active': False,
                        }
                    )
                    if created:
                        created_count += 1

            if created_count:
                messages.success(
                    request,
                    f'{created_count} missing gift level(s) initialized. '
                    'Add gift details and activate them when ready.'
                )
            else:
                messages.info(
                    request,
                    'All four gift levels already exist. No changes were needed.'
                )
            return redirect('manage_rewards')

        reward_action = request.POST.get('reward_action', '').strip()
        if reward_action:
            reward_id = request.POST.get('reward_id')
            if reward_action not in ['fulfilled', 'revoke']:
                messages.error(request, 'Invalid reward review action.')
                return redirect('manage_rewards')

            with transaction.atomic():
                reward = get_object_or_404(
                    LoyaltyReward.objects.select_for_update(),
                    id=reward_id,
                    status='Review Required',
                )

                if reward_action == 'fulfilled':
                    reward.status = 'Fulfilled'
                    reward.admin_note = (
                        'Admin reviewed and confirmed that the gift was fulfilled.'
                    )
                    success_message = 'Reward marked as fulfilled.'
                else:
                    reward.status = 'Revoked'
                    reward.admin_note = (
                        'Admin reviewed and revoked this reward.'
                    )
                    success_message = 'Reward revoked successfully.'

                reward.save(update_fields=[
                    'status',
                    'admin_note',
                    'updated_at',
                ])

            messages.success(request, success_message)
            return redirect('manage_rewards')

        config_id = request.POST.get('config_id')

        gift_config = get_object_or_404(
            LoyaltyGiftConfig,
            id=config_id
        )

        gift_name = request.POST.get('gift_name', '').strip()
        description = request.POST.get('description', '').strip()
        image = request.FILES.get('image')

        if image:
            try:
                validate_uploaded_image(image)
            except ValueError as error:
                messages.error(request, str(error))
                return redirect('manage_rewards')

        gift_config.gift_name = gift_name
        gift_config.description = description
        gift_config.is_active = (
            request.POST.get('is_active') == 'on'
        )

        if image:
            gift_config.image = image
        recover_all_loyalty_milestones()

        gift_config.save()

        messages.success(
            request,
            f'Level {gift_config.level} gift updated successfully.'
        )

        return redirect('manage_rewards')

        try:
            stock = int(stock_value)
            if stock < 0:
                raise ValueError

            gift_config.gift_name = gift_name
            gift_config.description = description
            gift_config.is_active = (
                request.POST.get('is_active') == 'on'
            )

            if image:
                gift_config.image = image
            recover_all_loyalty_milestones()

            gift_config.save()

            messages.success(
                request,
                f'Level {gift_config.level} gift updated successfully.'
            )

        except ValueError:
            messages.error(
                request,
                'Please enter a valid non-negative stock quantity.'
            )

        return redirect('manage_rewards')

    search = request.GET.get('search', '').strip()

    customers = User.objects.filter(
        is_staff=False
    ).order_by('-date_joined')

    if search:
        customers = (
            customers.filter(username__icontains=search)
            | User.objects.filter(
                is_staff=False,
                email__icontains=search
            )
        ).order_by('-date_joined')

    customer_data = []

    for customer in customers:
        credits = LoyaltyOrderCredit.objects.filter(
            user=customer,
            user__is_staff=False,
            status__in=['Provisional', 'Confirmed']
        )

        customer_data.append({
            'customer': customer,
            'qualifying_orders': credits.count(),
            'provisional_orders': credits.filter(
                status='Provisional'
            ).count(),
            'confirmed_orders': credits.filter(
                status='Confirmed'
            ).count(),
            'rewards': LoyaltyReward.objects.filter(
                user=customer
            ).order_by('-created_at'),
        })

    context = {
        'gift_configs': LoyaltyGiftConfig.objects.all().order_by('level'),
        'customers': customer_data,
        'search': search,
        'total_customers': User.objects.filter(
            is_staff=False
        ).count(),
        'total_credits': LoyaltyOrderCredit.objects.filter(
            user__is_staff=False,
            status__in=['Provisional', 'Confirmed']
        ).count(),
        'provisional_credits': LoyaltyOrderCredit.objects.filter(
            user__is_staff=False,
            status='Provisional'
        ).count(),
        'confirmed_credits': LoyaltyOrderCredit.objects.filter(
            user__is_staff=False,
            status='Confirmed'
        ).count(),
        'total_rewards': LoyaltyReward.objects.filter(
            user__is_staff=False
        ).count(),
        'review_required': LoyaltyReward.objects.filter(
            user__is_staff=False,
            status='Review Required'
        ).count(),
    }

    return render(
        request,
        'manage_rewards.html',
        context
    )


# â”€â”€ Return / Exchange / Replace â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

@login_required
@require_POST
def submit_return_request(request, order_id):
    order = get_object_or_404(
        Order,
        id=order_id,
        user=request.user
    )

    if order.status != 'Delivered':
        return redirect('orders')

    existing = ReturnRequest.objects.filter(
        order=order,
        user=request.user
    ).first()

    bank_details = BankDetails.objects.filter(
        user=request.user
    ).first()

    if request.method == 'POST':

        request_type = request.POST.get('request_type')
        reason = request.POST.get('reason', '').strip()

        if existing:
            return redirect('orders')

        if request_type not in ['Return', 'Exchange', 'Replace']:
            return render(request, 'return_request.html', {
                'order': order,
                'existing': existing,
                'bank_details': bank_details,
                'error': 'Please select a valid request type.'
            })

        if not reason:
            return render(request, 'return_request.html', {
                'order': order,
                'existing': existing,
                'bank_details': bank_details,
                'error': 'Please enter a reason for your request.'
            })

        refund_values = {}

        # Bank details are required only for Return requests.
        if request_type == 'Return':

            account_choice = request.POST.get(
                'refund_account_choice',
                'saved' if bank_details else 'new'
            )

            if account_choice == 'saved' and bank_details:

                # Copy encrypted saved details into this return request.
                refund_values = {
                    'refund_account_holder_encrypted':
                        bank_details.account_holder_encrypted,

                    'refund_account_number_encrypted':
                        bank_details.account_number_encrypted,

                    'refund_ifsc_encrypted':
                        bank_details.ifsc_encrypted,

                    'refund_bank_name_encrypted':
                        bank_details.bank_name_encrypted,

                    'refund_account_last4':
                        bank_details.account_last4,
                }

            elif account_choice == 'new':

                account_holder = request.POST.get(
                    'refund_account_holder', ''
                ).strip()

                account_number = request.POST.get(
                    'refund_account_number', ''
                ).strip().replace(' ', '').replace('-', '')

                confirm_account_number = request.POST.get(
                    'confirm_refund_account_number', ''
                ).strip().replace(' ', '').replace('-', '')

                ifsc = request.POST.get(
                    'refund_ifsc', ''
                ).strip().upper()

                bank_name = request.POST.get(
                    'refund_bank_name', ''
                ).strip()

                error = None

                if not 2 <= len(account_holder) <= 100:
                    error = 'Please enter a valid account holder name.'

                elif not re.fullmatch(r'[0-9]{6,18}', account_number):
                    error = 'Account number must contain 6 to 18 digits.'

                elif account_number != confirm_account_number:
                    error = 'Account numbers do not match.'

                elif not re.fullmatch(r'[A-Z]{4}0[A-Z0-9]{6}', ifsc):
                    error = 'Please enter a valid 11-character IFSC code.'

                elif len(bank_name) > 100:
                    error = 'Bank name must be 100 characters or fewer.'

                if error:
                    return render(request, 'return_request.html', {
                        'order': order,
                        'existing': existing,
                        'bank_details': bank_details,
                        'error': error
                    })

                # Encrypt refund details before saving the request.
                refund_values = {
                    'refund_account_holder_encrypted':
                        encrypt_bank_value(account_holder),

                    'refund_account_number_encrypted':
                        encrypt_bank_value(account_number),

                    'refund_ifsc_encrypted':
                        encrypt_bank_value(ifsc),

                    'refund_bank_name_encrypted':
                        encrypt_bank_value(bank_name),

                    'refund_account_last4':
                        account_number[-4:],
                }

                # Save first-time bank details to the customer's profile.
                # Never overwrite an existing saved account.
                if not bank_details:
                    BankDetails.objects.get_or_create(
                        user=request.user,
                        defaults={
                            'account_holder_encrypted':
                                refund_values['refund_account_holder_encrypted'],
                            'account_number_encrypted':
                                refund_values['refund_account_number_encrypted'],
                            'ifsc_encrypted':
                                refund_values['refund_ifsc_encrypted'],
                            'bank_name_encrypted':
                                refund_values['refund_bank_name_encrypted'],
                            'account_last4':
                                refund_values['refund_account_last4'],
                        }
                    )

            else:
                return render(request, 'return_request.html', {
                    'order': order,
                    'existing': existing,
                    'bank_details': bank_details,
                    'error': 'Please select a valid refund account.'
                })

        # Create the request with its own encrypted refund snapshot.
        rr = ReturnRequest.objects.create(
            order=order,
            user=request.user,
            request_type=request_type,
            reason=reason,
            **refund_values
        )

        # Hold the loyalty credit while a Return request is pending.
        # Exchange and Replace requests do not affect rewards.
        if request_type == 'Return':
            LoyaltyOrderCredit.objects.filter(
                order=order,
                status__in=['Provisional', 'Confirmed']
            ).update(status='On Hold')

        recipient = request.user.email

        if recipient:
            send_return_email(
                rr,
                recipient,
                event='submitted'
            )

        return redirect('orders')

    return render(request, 'return_request.html', {
        'order': order,
        'existing': existing,
        'bank_details': bank_details
    })


@user_passes_test(lambda u: u.is_staff, login_url='/login/')
def manage_returns(request):
    requests = ReturnRequest.objects.select_related(
        'order', 'user'
    ).order_by('-created_at')

    return render(request, 'manage_returns.html', {
        'requests': requests
    })


@user_passes_test(lambda u: u.is_staff, login_url='/login/')
def manage_refunds(request):
    refunds = ReturnRequest.objects.filter(
        request_type='Return',
        status__in=['Approved', 'Completed'],
    ).exclude(
        refund_account_number_encrypted=''
    ).select_related(
        'order', 'user'
    ).order_by('-created_at')

    pending_refunds = refunds.filter(
        refund_status='Pending'
    ).count()

    return render(request, 'manage_refunds.html', {
        'refunds': refunds,
        'pending_refunds': pending_refunds,
    })


@user_passes_test(lambda u: u.is_staff, login_url='/login/')
def refund_details(request, rr_id):
    rr = get_object_or_404(
        ReturnRequest.objects.select_related('order', 'user'),
        id=rr_id,
        request_type='Return',
        status__in=['Approved', 'Completed'],
    )

    if not rr.refund_account_number_encrypted:
        messages.error(request, 'Bank details are not available for this request.')
        return redirect('manage_refunds')

    # Record access without logging any sensitive bank information.
    logger.info(
        'Refund bank details accessed by staff user_id=%s for return_request_id=%s',
        request.user.id,
        rr.id,
    )

    try:
        bank_details = {
            'account_holder': decrypt_bank_value(
                rr.refund_account_holder_encrypted
            ),
            'account_number': decrypt_bank_value(
                rr.refund_account_number_encrypted
            ),
            'ifsc': decrypt_bank_value(
                rr.refund_ifsc_encrypted
            ),
            'bank_name': decrypt_bank_value(
                rr.refund_bank_name_encrypted
            ),
        }
    except Exception:
        logger.exception(
            'Unable to decrypt refund details for return_request_id=%s',
            rr.id,
        )
        messages.error(
            request,
            'Unable to read bank details. Please check the encryption configuration.'
        )
        return redirect('manage_refunds')

    return render(request, 'refund_details.html', {
        'rr': rr,
        'bank_details': bank_details,
    })


@user_passes_test(lambda u: u.is_staff, login_url='/login/')
@require_POST
def update_refund(request, rr_id):
    if request.method != 'POST':
        return redirect('manage_refunds')

    with transaction.atomic():
        rr = get_object_or_404(
            ReturnRequest.objects.select_for_update().select_related('order'),
            id=rr_id,
            request_type='Return',
            status__in=['Approved', 'Completed'],
        )

        if rr.refund_status == 'Completed':
            messages.error(request, 'This refund is already marked as completed.')
            return redirect('refund_details', rr_id=rr.id)

        new_status = request.POST.get('refund_status', '').strip()
        amount_input = request.POST.get('refund_amount', '').strip()
        transaction_reference = request.POST.get(
            'refund_transaction_reference', ''
        ).strip()
        admin_note = request.POST.get('refund_admin_note', '').strip()
        if len(admin_note) > 1000:
            messages.error(request, 'Admin note cannot exceed 1000 characters.')
            return redirect('refund_details', rr_id=rr.id)

        if len(transaction_reference) > 100:
            messages.error(request, 'Transaction reference cannot exceed 100 characters.')
            return redirect('refund_details', rr_id=rr.id)

        if new_status not in ['Pending', 'Processing', 'Completed', 'Failed']:
            messages.error(request, 'Invalid refund status.')
            return redirect('refund_details', rr_id=rr.id)

        refund_amount = None

        if amount_input:
            try:
                refund_amount = Decimal(amount_input).quantize(
                    Decimal('0.01'),
                    rounding=ROUND_HALF_UP,
                )
            except InvalidOperation:
                messages.error(request, 'Please enter a valid refund amount.')
                return redirect('refund_details', rr_id=rr.id)

            if refund_amount <= 0:
                messages.error(request, 'Refund amount must be greater than zero.')
                return redirect('refund_details', rr_id=rr.id)

            if refund_amount > rr.order.total:
                messages.error(
                    request,
                    'Refund amount cannot exceed the order total.'
                )
                return redirect('refund_details', rr_id=rr.id)

        if new_status in ['Processing', 'Completed'] and refund_amount is None:
            messages.error(
                request,
                'Enter the refund amount before processing the refund.'
            )
            return redirect('refund_details', rr_id=rr.id)

        if new_status == 'Completed':
            if not transaction_reference:
                messages.error(
                    request,
                    'Enter the bank/payment transaction reference before completing the refund.'
                )
                return redirect('refund_details', rr_id=rr.id)

            if len(transaction_reference) > 100:
                messages.error(
                    request,
                    'Transaction reference cannot exceed 100 characters.'
                )
                return redirect('refund_details', rr_id=rr.id)

        rr.refund_status = new_status
        rr.refund_amount = refund_amount
        rr.refund_transaction_reference = transaction_reference
        rr.refund_admin_note = admin_note
        rr.refund_updated_by = request.user
        rr.refund_processed_at = (
            timezone.now() if new_status == 'Completed' else None
        )

        rr.save(update_fields=[
            'refund_status',
            'refund_amount',
            'refund_transaction_reference',
            'refund_admin_note',
            'refund_updated_by',
            'refund_processed_at',
        ])

    messages.success(request, 'Refund information updated successfully.')
    return redirect('refund_details', rr_id=rr.id)


@user_passes_test(lambda u: u.is_staff, login_url='/login/')
@require_POST
def update_return_status(request, rr_id):
    rr = get_object_or_404(ReturnRequest, id=rr_id)

    if request.method == 'POST':
        new_status = request.POST.get('status')
        admin_note = request.POST.get('admin_note', '').strip()

        if new_status in [
            'Pending', 'Approved', 'Rejected', 'Completed'
        ]:
            old_status = rr.status

            with transaction.atomic():
                rr.status = new_status
                rr.admin_note = admin_note

                # Preserve existing refund tracking behaviour.
                if (
                    new_status == 'Approved'
                    and rr.request_type == 'Return'
                    and rr.refund_account_number_encrypted
                    and rr.refund_status == 'Not Applicable'
                ):
                    rr.refund_status = 'Pending'

                if (
                    new_status == 'Rejected'
                    and rr.request_type == 'Return'
                    and rr.refund_status == 'Pending'
                ):
                    rr.refund_status = 'Not Applicable'

                rr.save()

                # Loyalty processing applies only to actual Returns.
                if rr.request_type == 'Return':
                    credit = (
                        LoyaltyOrderCredit.objects
                        .select_for_update()
                        .filter(order=rr.order)
                        .first()
                    )

                    if credit:
                        reward = (
                            LoyaltyReward.objects
                            .select_for_update()
                            .filter(milestone_credit=credit)
                            .first()
                        )

                        # Approved or completed Return:
                        # revoke the credit and unredeemed reward.
                        if new_status in ['Approved', 'Completed']:
                            credit.status = 'Revoked'
                            credit.revoked_at = timezone.now()
                            credit.revocation_reason = 'Return approved'
                            credit.save(update_fields=[
                                'status',
                                'revoked_at',
                                'revocation_reason',
                            ])

                            if reward:
                                if (
                                    reward.redeemed_at
                                    or reward.assigned_order_id
                                ):
                                    reward.status = 'Review Required'
                                    reward.admin_note = (
                                        'Return approved after reward '
                                        'coupon redemption or order '
                                        'assignment. Admin review required.'
                                    )
                                else:
                                    reward.status = 'Revoked'

                                    # Gift eligibility is independent of stock.
                                    reward.stock_reserved = False

                                reward.save()

                        # Rejected Return:
                        # restore eligibility if no completed refund exists.
                        elif (
                            new_status == 'Rejected'
                            and credit.status in ['On Hold', 'Revoked']
                            and rr.refund_status != 'Completed'
                            and (
                                credit.status == 'On Hold'
                                or credit.revocation_reason == 'Return approved'
                            )
                        ):
                            confirmation_time = (
                                credit.delivered_at + timedelta(days=7)
                            )

                            if timezone.now() >= confirmation_time:
                                credit.status = 'Confirmed'
                                credit.confirmed_at = confirmation_time
                            else:
                                credit.status = 'Provisional'
                                credit.confirmed_at = None

                            credit.revoked_at = None
                            credit.revocation_reason = ''
                            credit.save(update_fields=[
                                'status',
                                'confirmed_at',
                                'revoked_at',
                                'revocation_reason',
                            ])

                            # Restore an unredeemed revoked reward.
                            if (
                                reward
                                and reward.status == 'Revoked'
                                and not reward.redeemed_at
                                and not reward.assigned_order_id
                            ):
                                # Restore the original reward without stock checks.
                                reward.stock_reserved = False
                                if reward.coupon_code:
                                    reward.status = 'Claimed'
                                else:
                                    reward.claimed_at = None
                                    reward.status = 'Available'

                                reward.admin_note = (
                                    'Return rejected. Reward eligibility restored.'
                                )
                                reward.save()

                # Also review gifts assigned to the order being returned.
                # This is separate from the milestone-credit reward check above.
                if new_status in ['Approved', 'Completed']:
                    assigned_rewards = (
                        LoyaltyReward.objects
                        .select_for_update()
                        .filter(assigned_order=rr.order)
                        .exclude(status__in=['Revoked', 'Expired'])
                    )

                    for assigned_reward in assigned_rewards:
                        assigned_reward.status = 'Review Required'
                        assigned_reward.admin_note = (
                            'Return approved after this gift was assigned '
                            'to the order. Admin review required.'
                        )
                        assigned_reward.save(update_fields=[
                            'status',
                            'admin_note',
                            'updated_at',
                        ])

                elif new_status == 'Rejected':
                    # Restore only gifts placed under review by this return.
                    assigned_rewards = (
                        LoyaltyReward.objects
                        .select_for_update()
                        .filter(
                            assigned_order=rr.order,
                            status='Review Required',
                            admin_note=(
                                'Return approved after this gift was assigned '
                                'to the order. Admin review required.'
                            ),
                        )
                    )

                    for assigned_reward in assigned_rewards:
                        assigned_reward.status = 'Assigned'
                        assigned_reward.admin_note = (
                            'Return rejected. Gift assignment remains active.'
                        )
                        assigned_reward.save(update_fields=[
                            'status',
                            'admin_note',
                            'updated_at',
                        ])

            # Preserve existing return-status email behaviour.
            if new_status != old_status:
                recipient = rr.user.email

                if recipient:
                    send_return_email(
                        rr,
                        recipient,
                        event=new_status.lower()
                    )

    return redirect('manage_returns')


def send_return_email(rr, recipient, event='submitted'):
    if not recipient:
        return

    order_id = rr.order.id
    type_label = rr.request_type

    if event == 'submitted':
        subject = (
            f"{type_label} Request Received - "
            f"Glow Cart (Order #{order_id})"
        )
        message = (
            f"Hello,\n\n"
            f"Your {type_label.lower()} request for Order #{order_id} "
            f"has been received successfully.\n\n"
            f"Our team will review your request and update you shortly.\n"
        )

    elif event == 'approved':
        subject = (
            f"{type_label} Request Approved - "
            f"Glow Cart (Order #{order_id})"
        )
        message = (
            f"Hello,\n\n"
            f"Your {type_label.lower()} request for Order #{order_id} "
            f"has been approved.\n\n"
            f"We will share further updates with you.\n"
        )

    elif event == 'rejected':
        subject = (
            f"{type_label} Request Update - "
            f"Glow Cart (Order #{order_id})"
        )
        message = (
            f"Hello,\n\n"
            f"Your {type_label.lower()} request for Order #{order_id} "
            f"could not be approved.\n\n"
            f"For assistance, please contact our support team.\n"
        )

    elif event == 'completed':
        subject = (
            f"{type_label} Completed - "
            f"Glow Cart (Order #{order_id})"
        )
        message = (
            f"Hello,\n\n"
            f"Your {type_label.lower()} request for Order #{order_id} "
            f"has been completed successfully.\n"
        )

    else:
        return

    footer = (
        "\n------------------------------------------\n"
        "Glow Cart - Where Trends Light Up Your Life\n"
        "Support: glowcart0811@gmail.com\n"
    )

    message += footer

    try:
        send_mail(
            subject,
            message,
            settings.DEFAULT_FROM_EMAIL,
            [recipient],
            fail_silently=False,
        )
    except Exception:
        logger.exception(
            "Failed to send return email for Order #%s",
            order_id
        )

# â”€â”€ Reviews â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

@login_required
def order_review(request):
    if request.method == 'POST':
        try:
            rating = int(request.POST.get('rating', 5))
        except (TypeError, ValueError):
            rating = 0

        comment = request.POST.get('comment', '').strip()
        skip = request.POST.get('skip', '')

        if not skip and comment and 1 <= rating <= 5:
            Review.objects.create(
                user=request.user,
                product=None,
                rating=rating,
                comment=comment,
                is_visible=True
            )

        return redirect('/success/')

    clear_cart_after_order = request.session.pop(
        'clear_cart_after_order', False
    )
    return render(request, 'order_review.html', {
        'clear_cart_after_order': clear_cart_after_order,
    })


@login_required
def submit_review(request):
    if request.method == 'POST':
        try:
            rating = int(request.POST.get('rating', 5))
        except (TypeError, ValueError):
            rating = 0

        comment = request.POST.get('comment', '').strip()

        if comment and 1 <= rating <= 5:
            Review.objects.update_or_create(
                user=request.user,
                product=None,
                defaults={
                    'rating': rating,
                    'comment': comment,
                    'is_visible': True
                }
            )

    return redirect('/')


@login_required
def submit_product_review(request, id):
    product = get_object_or_404(
        Product,
        id=id,
        is_active=True
    )

    if request.method == 'POST':
        try:
            rating = int(request.POST.get('rating', 0))
        except (TypeError, ValueError):
            rating = 0

        comment = request.POST.get('comment', '').strip()

        if 1 <= rating <= 5 and comment:
            Review.objects.update_or_create(
                user=request.user,
                product=product,
                defaults={
                    'rating': rating,
                    'comment': comment,
                    'is_visible': True
                }
            )

    return redirect(f'/product/{product.id}/')


def reviews_api(request):
    reviews = Review.objects.filter(
        is_visible=True
    ).select_related('user').order_by(
        '-rating',
        '-created_at'
    )[:10]

    data = [{
        'username': r.user.username,
        'rating': r.rating,
        'comment': r.comment,
        'date': r.created_at.strftime('%d %b %Y'),
    } for r in reviews]

    return JsonResponse({'reviews': data})


#  User Dashboard

@login_required
def user_dashboard(request):
    orders = Order.objects.filter(
        user=request.user
    ).order_by('-id')

    parsed_orders = []

    for order in orders:
        try:
            items = json.loads(order.items)
        except (ValueError, TypeError):
            items = []

        parsed_orders.append({
            'id': order.id,
            'items': items,
            'total': order.total,
            'status': order.status,
            'address': order.address,
            'tracking_id': order.tracking_id,
            'can_cancel': (
    order.status in ('Pending', 'Confirmed')
    and not order.tracking_id
),
        })

    return_requests = ReturnRequest.objects.filter(
        user=request.user
    ).select_related('order').order_by('-created_at')

    bank_details = BankDetails.objects.filter(
        user=request.user
    ).first()

    reviews = Review.objects.filter(
        user=request.user
    ).order_by('-created_at')

    total_spent = orders.aggregate(
        t=Sum('total')
    )['t'] or 0

    # Rewards Club data
    loyalty_profile, _ = LoyaltyProfile.objects.get_or_create(
        user=request.user
    )

    # Staff accounts do not participate in Rewards Club.
    if request.user.is_staff:
        qualifying_orders = 0
    else:
        qualifying_orders = LoyaltyOrderCredit.objects.filter(
            user=request.user,
            user__is_staff=False,
            status__in=['Provisional', 'Confirmed']
        ).count()

    if qualifying_orders >= 20:
        reward_level = 4
        reward_level_name = 'Glow VIP'
        next_milestone = None
        reward_progress = 100

    elif qualifying_orders >= 15:
        reward_level = 3
        reward_level_name = 'Glow Elite'
        next_milestone = 20
        reward_progress = (qualifying_orders - 15) * 20

    elif qualifying_orders >= 10:
        reward_level = 2
        reward_level_name = 'Glow Insider'
        next_milestone = 15
        reward_progress = (qualifying_orders - 10) * 20

    elif qualifying_orders >= 5:
        reward_level = 1
        reward_level_name = 'Glow Starter'
        next_milestone = 10
        reward_progress = (qualifying_orders - 5) * 20

    else:
        reward_level = 0
        reward_level_name = 'Glow Member'
        next_milestone = 5
        reward_progress = qualifying_orders * 20

    if request.user.is_staff:
        customer_rewards = LoyaltyReward.objects.none()
    else:
        customer_rewards = LoyaltyReward.objects.filter(
            user=request.user
        ).order_by('-created_at')

    return render(request, 'user_dashboard.html', {
        'orders': parsed_orders,
        'return_requests': return_requests,
        'bank_details': bank_details,
        'reviews': reviews,
        'total_spent': total_spent,
        'total_orders': orders.count(),

        # Rewards Club
        'loyalty_profile': loyalty_profile,
        'qualifying_orders': qualifying_orders,
        'reward_level': reward_level,
        'reward_level_name': reward_level_name,
        'next_milestone': next_milestone,
        'reward_progress': reward_progress,
        'customer_rewards': customer_rewards,
    })


@login_required
def manage_bank_details(request):
    if request.method != 'POST':
        return redirect('user_dashboard')

    action = request.POST.get('action', 'save')

    bank_details = BankDetails.objects.filter(
        user=request.user
    ).first()

    if action == 'delete':
        if bank_details:
            bank_details.delete()
            messages.success(
                request,
                'Your saved bank details have been deleted.'
            )
        return redirect('user_dashboard')

    account_holder = request.POST.get(
        'account_holder', ''
    ).strip()

    account_number = request.POST.get(
        'account_number', ''
    ).strip().replace(' ', '').replace('-', '')

    confirm_account_number = request.POST.get(
        'confirm_account_number', ''
    ).strip().replace(' ', '').replace('-', '')

    ifsc = request.POST.get('ifsc', '').strip().upper()
    bank_name = request.POST.get('bank_name', '').strip()

    if not 2 <= len(account_holder) <= 100:
        messages.error(
            request,
            'Please enter a valid account holder name.'
        )
        return redirect('user_dashboard')

    if not re.fullmatch(r'[A-Z]{4}0[A-Z0-9]{6}', ifsc):
        messages.error(
            request,
            'Please enter a valid 11-character IFSC code.'
        )
        return redirect('user_dashboard')

    if bank_name and len(bank_name) > 100:
        messages.error(
            request,
            'Bank name must be 100 characters or fewer.'
        )
        return redirect('user_dashboard')

    if account_number:
        if not re.fullmatch(r'[0-9]{6,18}', account_number):
            messages.error(
                request,
                'Account number must contain 6 to 18 digits.'
            )
            return redirect('user_dashboard')

        if account_number != confirm_account_number:
            messages.error(
                request,
                'Account numbers do not match.'
            )
            return redirect('user_dashboard')

    elif not bank_details:
        messages.error(
            request,
            'Please enter your bank account number.'
        )
        return redirect('user_dashboard')

    encrypted_values = {
        'account_holder_encrypted': encrypt_bank_value(account_holder),
        'ifsc_encrypted': encrypt_bank_value(ifsc),
        'bank_name_encrypted': encrypt_bank_value(bank_name),
    }

    if account_number:
        encrypted_values['account_number_encrypted'] = (
            encrypt_bank_value(account_number)
        )
        encrypted_values['account_last4'] = account_number[-4:]

    if bank_details:
        for field, value in encrypted_values.items():
            setattr(bank_details, field, value)

        bank_details.save()

        messages.success(
            request,
            'Your bank details have been updated securely.'
        )
    else:
        BankDetails.objects.create(
            user=request.user,
            **encrypted_values
        )

        messages.success(
            request,
            'Your bank details have been saved securely.'
        )

    return redirect('user_dashboard')
