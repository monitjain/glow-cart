from django.core.management.base import BaseCommand, CommandError
from django.contrib.auth.models import User
import os


class Command(BaseCommand):
    help = 'Create admin if missing without resetting existing passwords'

    def handle(self, *args, **kwargs):
        username = os.environ.get('ADMIN_USERNAME', 'MonitJain')
        email = os.environ.get('ADMIN_EMAIL', 'glowcart0811@gmail.com')
        password = os.environ.get('ADMIN_PASSWORD')

        user = User.objects.filter(username=username).first()

        if user is None:
            if not password:
                raise CommandError(
                    'ADMIN_PASSWORD must be configured to create the admin.'
                )

            User.objects.create_superuser(
                username=username,
                email=email,
                password=password,
            )
            self.stdout.write(
                self.style.SUCCESS(f'Superuser "{username}" created.')
            )
            return

        user.email = email
        user.is_staff = True
        user.is_superuser = True
        user.save(update_fields=['email', 'is_staff', 'is_superuser'])

        self.stdout.write(
            self.style.SUCCESS(
                f'Superuser "{username}" verified. Existing password preserved.'
            )
        )
