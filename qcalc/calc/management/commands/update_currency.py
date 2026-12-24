# Responsibility: Refresh exchange rates from the command line.
from django.core.management.base import BaseCommand

from calc import cur_loader, redis_publish_action


class Command(BaseCommand):
    """Custom management command to update currency rates.
    How to issue: python manage.py update_currency
    """
    help = "Update currency rates"

    def handle(self, *args, **options):
        update_msg = cur_loader.update_currency(update_now=True)
        redis_publish_action(
            channel="qcalc_channel",
            action="update_currency",
            update_now=False  # update_now False=already downloaded, upload only
        )
        self.stdout.write(self.style.SUCCESS(update_msg))
