# Responsibility: Measure response performance for repeated requests to a URL.
from django.core.management.base import BaseCommand
import gzip
import statistics
import time
from qutil import measure_url, qaddr

from django.test import Client


class Command(BaseCommand):
    """Custom management command to measure request performance for a given URL.
    How to issue: python manage.py measure [url] [repeats]
    Example: python manage.py measure /calc/stock_chart/ 50
    """

    def add_arguments(self, parser):
        parser.add_argument('url', nargs='?', default='/page/about/')
        parser.add_argument('repeats', nargs='?', type=int, default=30)

    def handle(self, *args, **options):
        url = options['url']
        repeats = options['repeats']

        # msg = self.measure(url, repeats=repeats)
        # self.stdout.write(
        #     self.style.SUCCESS(f"Measurement complete: {msg}")
        # )
        msg2 = measure_url(f'{qaddr()}/{url}', repeats=repeats)
        self.stdout.write(
            self.style.SUCCESS(f"Measurement complete: {msg2}")
        )

    # def measure(self, url, repeats=30):
    #     client = Client()
    #
    #     # Warm template, calculation, and data caches.
    #     response = client.get(url)
    #     assert response.status_code == 200
    #
    #     samples = []
    #     for _ in range(repeats):
    #         started = time.perf_counter()
    #         response = client.get(url)
    #         body = response.content
    #         samples.append(time.perf_counter() - started)
    #
    #     return {
    #         "median_request_ms": round(
    #             statistics.median(samples) * 1000, 3
    #         ),
    #         "raw_bytes": len(body),
    #         # Nginx defaults to gzip_comp_level 1 unless configured otherwise.
    #         "gzip_bytes_approx": len(
    #             gzip.compress(body, compresslevel=1, mtime=0)
    #         ),
    #     }
