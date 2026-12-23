from django.core.management.base import BaseCommand

from payments.services import renew_due


class Command(BaseCommand):
    help = "Charge subscriptions that are due. Run it hourly from cron."

    def handle(self, *args, **options):
        renewed, ended = renew_due()
        self.stdout.write(f"{renewed} renewed, {ended} ended.")
