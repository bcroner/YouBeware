from django.core.management.base import BaseCommand, CommandError

from payments.services import audit


class Command(BaseCommand):
    help = "Check that every balance, payment and the vault agree."

    def handle(self, *args, **options):
        if problems := audit():
            raise CommandError("\n".join(problems))
        self.stdout.write("The books balance.")
