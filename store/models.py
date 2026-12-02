from django.db import models
from django.contrib.auth.models import User



class Product(models.Model):
    name = models.CharField(max_length=100)
    price = models.IntegerField()
    image = models.ImageField(upload_to='images/')
    description = models.TextField(blank=True, default='')

    # Inventory and product management
    sku = models.CharField(
        max_length=50,
        unique=True,
        null=True,
        blank=True
    )
    stock = models.PositiveIntegerField(
        null=True,
        blank=True,
        default=None
    )
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return self.name

class ProductImage(models.Model):
    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name='additional_images'
    )
    image = models.ImageField(upload_to='images/products/')
    alt_text = models.CharField(max_length=150, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Image for {self.product.name}"




class Order(models.Model):
    created_at = models.DateTimeField(auto_now_add=True, null=True, blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True)
    STATUS_CHOICES = [
    ('Pending',          'Pending'),
    ('Confirmed',        'Confirmed'),
    ('Accepted',         'Accepted'),
    ('Pickup Scheduled', 'Pickup Scheduled'),
    ('Shipped',          'Shipped'),
    ('Delivered',        'Delivered'),
    ('Cancelled',        'Cancelled'),
]

    user = models.ForeignKey(User, on_delete=models.CASCADE, null=True)
    name        = models.CharField(max_length=100)
    address     = models.TextField()
    street      = models.CharField(max_length=200, blank=True, default='')
    city        = models.CharField(max_length=100, blank=True, default='')
    state       = models.CharField(max_length=100, blank=True, default='')
    pincode     = models.CharField(max_length=10,  blank=True, default='')
    phone       = models.CharField(max_length=15)
    email       = models.EmailField(blank=True, default='')
    items       = models.TextField()
    total       = models.IntegerField()
    status      = models.CharField(max_length=20, choices=STATUS_CHOICES, default='Confirmed')
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancellation_reason = models.TextField(blank=True, default='')
    tracking_id = models.CharField(max_length=100, blank=True, default='')
    def __str__(self):
        return f"Order #{self.id} — {self.name}"


class ReturnRequest(models.Model):
    TYPE_CHOICES = [
        ('Return',   'Return'),
        ('Exchange', 'Exchange'),
        ('Replace',  'Replace'),
    ]
    STATUS_CHOICES = [
        ('Pending',   'Pending'),
        ('Approved',  'Approved'),
        ('Rejected',  'Rejected'),
        ('Completed', 'Completed'),
    ]
    order       = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='return_requests')
    user        = models.ForeignKey(User, on_delete=models.CASCADE)
    request_type = models.CharField(max_length=10, choices=TYPE_CHOICES)
    reason      = models.TextField()
    status      = models.CharField(max_length=10, choices=STATUS_CHOICES, default='Pending')
    created_at  = models.DateTimeField(auto_now_add=True)
    admin_note  = models.TextField(blank=True, default='')
        # Encrypted snapshot of the refund destination selected for this request
    refund_account_holder_encrypted = models.TextField(blank=True, default='')
    refund_account_number_encrypted = models.TextField(blank=True, default='')
    refund_ifsc_encrypted = models.TextField(blank=True, default='')
    refund_bank_name_encrypted = models.TextField(blank=True, default='')
    refund_account_last4 = models.CharField(max_length=4, blank=True, default='')
        # Separate refund payment tracking
    REFUND_STATUS_CHOICES = [
        ('Not Applicable', 'Not Applicable'),
        ('Pending', 'Pending'),
        ('Processing', 'Processing'),
        ('Completed', 'Completed'),
        ('Failed', 'Failed'),
    ]

    refund_status = models.CharField(
        max_length=20,
        choices=REFUND_STATUS_CHOICES,
        default='Not Applicable'
    )

    refund_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True
    )

    refund_transaction_reference = models.CharField(
        max_length=100,
        blank=True,
        default=''
    )

    refund_processed_at = models.DateTimeField(
        null=True,
        blank=True
    )

    refund_admin_note = models.TextField(
        blank=True,
        default=''
    )

    refund_updated_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='updated_refunds'
    )

    def __str__(self):
        return f"{self.request_type} for Order #{self.order.id} — {self.status}"


class Review(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name='reviews',
        null=True,
        blank=True
    )
    rating = models.IntegerField(default=5)  # 1-5
    comment = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    is_visible = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.user.username} - {self.rating} stars"

class SiteVisitor(models.Model):
    session_key  = models.CharField(max_length=40, unique=True)
    last_seen    = models.DateTimeField(auto_now=True)
    page         = models.CharField(max_length=200, default='/')
    is_logged_in = models.BooleanField(default=False)

    def __str__(self):
        return f"{self.session_key} — {self.last_seen}"
class BankDetails(models.Model):
    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name='bank_details'
    )

    # Sensitive information is stored only as encrypted text
    account_holder_encrypted = models.TextField()
    account_number_encrypted = models.TextField()
    ifsc_encrypted = models.TextField()
    bank_name_encrypted = models.TextField(blank=True, default='')

    # Safe to use for displaying a masked account number
    account_last4 = models.CharField(max_length=4)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Bank details for user #{self.user_id}"

class LoyaltyProfile(models.Model):
    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name='loyalty_profile'
    )
    joined_at = models.DateTimeField(auto_now_add=True)
    level_four_permanent = models.BooleanField(default=False)
    level_four_achieved_at = models.DateTimeField(
        null=True,
        blank=True
    )

    def __str__(self):
        return f"Rewards Profile - {self.user.username}"


class LoyaltyOrderCredit(models.Model):
    STATUS_CHOICES = [
        ('Provisional', 'Provisional'),
        ('Confirmed', 'Confirmed'),
        ('On Hold', 'On Hold'),
        ('Revoked', 'Revoked'),
    ]

    order = models.OneToOneField(
        Order,
        on_delete=models.CASCADE,
        related_name='loyalty_credit'
    )
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='loyalty_order_credits'
    )
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='Provisional'
    )
    delivered_at = models.DateTimeField()
    confirmed_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    revocation_reason = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Order #{self.order_id} - {self.status}"


class LoyaltyGiftConfig(models.Model):
    LEVEL_CHOICES = [
        (1, 'Level 1 - Glow Starter'),
        (2, 'Level 2 - Glow Insider'),
        (3, 'Level 3 - Glow Elite'),
        (4, 'Level 4 - Glow VIP'),
    ]

    MILESTONE_CHOICES = [
        (5, '5 Orders'),
        (10, '10 Orders'),
        (15, '15 Orders'),
        (20, '20 Orders'),
    ]

    level = models.PositiveSmallIntegerField(
        choices=LEVEL_CHOICES,
        unique=True
    )
    milestone_orders = models.PositiveSmallIntegerField(
        choices=MILESTONE_CHOICES,
        unique=True
    )
    gift_name = models.CharField(max_length=150, blank=True, default='')
    description = models.TextField(blank=True, default='')
    image = models.ImageField(
        upload_to='rewards/gifts/',
        blank=True,
        null=True
    )
    stock = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Level {self.level} - {self.gift_name or 'Gift not configured'}"


class LoyaltyReward(models.Model):
    STATUS_CHOICES = [
        ('Available', 'Available'),
        ('Claimed', 'Claimed'),
        ('Assigned', 'Assigned to Order'),
        ('Packed', 'Packed'),
        ('Fulfilled', 'Fulfilled'),
        ('Revoked', 'Revoked'),
        ('Expired', 'Expired'),
        ('Review Required', 'Review Required'),
    ]

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='loyalty_rewards'
    )
    milestone_credit = models.OneToOneField(
        LoyaltyOrderCredit,
        on_delete=models.CASCADE,
        related_name='reward'
    )
    milestone_level = models.PositiveSmallIntegerField(
        choices=LoyaltyGiftConfig.LEVEL_CHOICES
    )
    milestone_orders = models.PositiveSmallIntegerField(
        choices=LoyaltyGiftConfig.MILESTONE_CHOICES
    )
    coupon_code = models.CharField(
        max_length=32,
        unique=True,
        null=True,
        blank=True
    )
    gift_name_snapshot = models.CharField(
        max_length=150,
        blank=True,
        default=''
    )
    gift_description_snapshot = models.TextField(
        blank=True,
        default=''
    )
    gift_image_snapshot = models.CharField(
        max_length=255,
        blank=True,
        default=''
    )
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='Available'
    )
    stock_reserved = models.BooleanField(default=False)
    assigned_order = models.ForeignKey(
        Order,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='loyalty_rewards'
    )
    claimed_at = models.DateTimeField(null=True, blank=True)
    redeemed_at = models.DateTimeField(null=True, blank=True)
    admin_note = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return (
            f"{self.user.username} - "
            f"Level {self.milestone_level} Reward"
        )
