
from django.contrib import admin
from django.urls import path
from django.contrib.auth import views as auth_views
from django.conf import settings
from django.conf.urls.static import static
from store import views
from django.contrib.sitemaps.views import sitemap
from store.seo import sitemaps, robots_txt


urlpatterns = [
    path('sitemap.xml', sitemap, {'sitemaps': sitemaps}, name='sitemap'),
    path('robots.txt', robots_txt, name='robots_txt'),
    path('admin/', admin.site.urls),
    path('', views.home, name='home'),
    path('cart/', views.cart),
    path('product/<int:id>/', views.product_detail, name='product_detail'),
    path('checkout/', views.checkout, name='checkout'),
    path('success/', views.success, name='success'),
    path('policy/', views.policy, name='policy'),
    path('cancellation-policy/', views.cancellation_policy, name='cancellation_policy'),
    path('terms/', views.terms_and_conditions, name='terms'),
    path('faq/', views.faq, name='faq'),

    path(
        'login/',
        auth_views.LoginView.as_view(
            template_name='login.html',
            next_page='/'
        ),

        name='login'
    ),
    path(
        'logout/',
        auth_views.LogoutView.as_view(next_page='/'),
        name='logout'
    ),

    path('signup/', views.signup, name='signup'),
    path('forgot-username/', views.forgot_username, name='forgot_username'),
    path(
        'password-reset/',
        auth_views.PasswordResetView.as_view(
            template_name='password_reset_form.html',
            email_template_name='password_reset_email.html',
            subject_template_name='password_reset_subject.txt',
            success_url='/password-reset/done/',
        ),
        name='password_reset'
    ),
    path(
        'password-reset/done/',
        auth_views.PasswordResetDoneView.as_view(
            template_name='password_reset_done.html'
        ),
        name='password_reset_done'
    ),
    path(
        'password-reset/<uidb64>/<token>/',
        auth_views.PasswordResetConfirmView.as_view(
            template_name='password_reset_confirm.html',
            success_url='/password-reset/complete/',
        ),
        name='password_reset_confirm'
    ),
    path(
        'password-reset/complete/',
        auth_views.PasswordResetCompleteView.as_view(
            template_name='password_reset_complete.html'
        ),
        name='password_reset_complete'
    ),
    path('orders/', views.my_orders, name='orders'),
    path(
    'orders/cancel/<int:order_id>/',
    views.cancel_order,
    name='cancel_order'
),
    path('my-dashboard/', views.user_dashboard, name='user_dashboard'),
    path(
    'my-dashboard/rewards/<int:reward_id>/claim/',
    views.claim_loyalty_reward,
    name='claim_loyalty_reward'
),

    path(
        'my-dashboard/bank-details/',
        views.manage_bank_details,
        name='manage_bank_details'
    ),

    path('dashboard/', views.dashboard, name='dashboard'),
    path('dashboard/live/', views.live_visitors_api, name='live_visitors_api'),
    path('dashboard/orders/', views.manage_orders, name='manage_orders'),

    path(
        'dashboard/orders/<int:order_id>/',
        views.order_details,
        name='order_details'
    ),
    path(
        'dashboard/orders/<int:order_id>/status/',
        views.update_order_status,
        name='update_order_status'
    ),

    path(
        'dashboard/products/',
        views.manage_products,
        name='manage_products'
    ),
    path(
        'dashboard/products/<int:product_id>/delete/',
        views.delete_product,
        name='delete_product'
    ),

    path(
        'dashboard/customers/',
        views.manage_customers,
        name='manage_customers'
    ),
    path(
        'dashboard/rewards/',
        views.manage_rewards,
        name='manage_rewards'
    ),

    # Rewards Club Rules & Regulations
    path(
        'rewards-club/rules/',
        views.rewards_club_rules,
        name='rewards_club_rules'
    ),

    path(
        'orders/return/<int:order_id>/',
        views.submit_return_request,
        name='submit_return_request'
    ),
    path(
        'dashboard/returns/',
        views.manage_returns,
        name='manage_returns'
    ),

    path(
        'dashboard/refunds/',
        views.manage_refunds,
        name='manage_refunds'
    ),
    path(
        'dashboard/refunds/<int:rr_id>/',
        views.refund_details,
        name='refund_details'
    ),
    path(
        'dashboard/refunds/<int:rr_id>/update/',
        views.update_refund,
        name='update_refund'
    ),

    path(
        'dashboard/returns/<int:rr_id>/status/',
        views.update_return_status,
        name='update_return_status'
    ),

    path(
        'product/<int:id>/review/',
        views.submit_product_review,
        name='submit_product_review'
    ),
    path('review/submit/', views.submit_review, name='submit_review'),
    path('review/order/', views.order_review, name='order_review'),
    path('api/reviews/', views.reviews_api, name='reviews_api'),
]


if settings.DEBUG:
    urlpatterns += static(
        settings.STATIC_URL,
        document_root=settings.BASE_DIR / 'store' / 'static'
    )

    urlpatterns += static(
        settings.MEDIA_URL,
        document_root=settings.MEDIA_ROOT
    )
