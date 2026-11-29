
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from store.models import LoyaltyOrderCredit


class Command(BaseCommand):
    help = (
        'Confirm provisional loyalty credits after seven days '
        'when no Return request is pending.'
    )

    def handle(self, *args, **options):
        cutoff = timezone.now() - timedelta(days=7)

        eligible_credits = (
            LoyaltyOrderCredit.objects
            .filter(
                status='Provisional',
                delivered_at__lte=cutoff,
            )
            .exclude(
                order__return_requests__request_type='Return',
                order__return_requests__status='Pending',
            )
            .distinct()
        )

        confirmed_count = 0

        for credit in eligible_credits:
            credit.status = 'Confirmed'
            credit.confirmed_at = credit.delivered_at + timedelta(days=7)
            credit.save(update_fields=['status', 'confirmed_at'])
            confirmed_count += 1

        self.stdout.write(
            self.style.SUCCESS(
                f'Successfully confirmed {confirmed_count} loyalty credit(s).'
            )
        )
