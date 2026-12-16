# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha
"""Playwright checks against an isolated local QCalc server."""

import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.request import urlopen

import pytest
from playwright.sync_api import Browser, Page, expect, sync_playwright


def _available_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


@pytest.fixture(scope='session')
def qcalc_browser_server(tmp_path_factory):
    app_root = Path(__file__).resolve().parents[1]
    test_root = tmp_path_factory.mktemp('qcalc-browser')
    env = os.environ.copy()
    env.update({
        'DJANGO_SETTINGS_MODULE': 'config.settings.browser_test',
        'QCALC_BROWSER_TEST_DB': str(test_root / 'qcalc.sqlite3'),
        'QCALC_BROWSER_TEST_MEDIA': str(test_root / 'media'),
        'PIP_INSTALL': '',
        'PIP_UNINSTALL': '',
    })

    subprocess.run(
        [sys.executable, 'manage.py', 'migrate', '--noinput'],
        cwd=app_root,
        env=env,
        check=True,
        capture_output=True,
        text=True,
        timeout=120,
    )
    subprocess.run(
        [
            sys.executable,
            'manage.py',
            'shell',
            '-c',
            "from django.contrib.auth import get_user_model; "
            "get_user_model().objects.create_superuser('super', 'super@example.test', None)",
        ],
        cwd=app_root,
        env=env,
        check=True,
        capture_output=True,
        text=True,
        timeout=120,
    )

    port = _available_port()
    base_url = f'http://127.0.0.1:{port}'
    log_file = (test_root / 'runserver.log').open('w', encoding='utf-8')
    server = subprocess.Popen(
        [sys.executable, 'manage.py', 'runserver', f'127.0.0.1:{port}', '--noreload'],
        cwd=app_root,
        env=env,
        stdout=log_file,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            if server.poll() is not None:
                break
            try:
                with urlopen(f'{base_url}/calc/conv2/', timeout=1) as response:
                    if response.status == 200:
                        break
            except (OSError, URLError):
                time.sleep(0.25)
        else:
            raise RuntimeError(
                f'QCalc browser-test server did not start:\n'
                f'{(test_root / "runserver.log").read_text(encoding="utf-8")}'
            )

        if server.poll() is not None:
            raise RuntimeError(
                f'QCalc browser-test server exited during startup:\n'
                f'{(test_root / "runserver.log").read_text(encoding="utf-8")}'
            )

        yield base_url
    finally:
        if server.poll() is None:
            server.terminate()
            server.wait(timeout=10)
        log_file.close()


@pytest.fixture
def browser():
    with sync_playwright() as playwright:
        instance = playwright.chromium.launch()
        yield instance
        instance.close()


@pytest.fixture
def page(browser: Browser):
    context = browser.new_context()
    page = context.new_page()
    yield page
    context.close()


def test_conv2_short_catalog_shows_units_on_initial_load(page: Page, qcalc_browser_server: str):
    page.goto(f'{qcalc_browser_server}/calc/conv2/')

    expect(page.locator('[name="catalog"]')).to_have_value('short')
    expect(page.locator('[name="from_unit"]')).to_be_visible()
    expect(page.locator('[name="to_units"]')).to_be_visible()


def test_bee_feeding_initial_and_changed_feed_type_visibility(page: Page, qcalc_browser_server: str):
    page.goto(f'{qcalc_browser_server}/calc/bee_feeding/')

    syrup_fields = ('syrup_rate_per_colony', 'sugar_concentration', 'syrup_density', 'batch_size')
    dry_field = page.locator('[name="dry_rate_per_colony"]')

    expect(page.locator('[name="feed_type"][value="syrup"]')).to_be_checked()
    for field in syrup_fields:
        expect(page.locator(f'[name="{field}"]')).to_be_visible()
    expect(dry_field).to_be_hidden()

    page.locator('[name="feed_type"][value="dry"]').check()
    expect(dry_field).to_be_visible()
    for field in syrup_fields:
        expect(page.locator(f'[name="{field}"]')).to_be_hidden()

    page.locator('[name="feed_type"][value="syrup"]').check()
    expect(dry_field).to_be_hidden()
    for field in syrup_fields:
        expect(page.locator(f'[name="{field}"]')).to_be_visible()
