from openai.types.realtime import client_secret_create_params

client_secret_create_params# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha

import os

from .dev import *  # noqa: F403

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': os.environ['QCALC_BROWSER_TEST_DB'],
        'ATOMIC_REQUESTS': True,
    }
}

DEFAULT_CACHE_ALIAS = 'locmem'
CACHES['default'] = CACHES[DEFAULT_CACHE_ALIAS]
SESSION_CACHE_ALIAS = DEFAULT_CACHE_ALIAS
QSCHEMA_CACHE_ALIAS = 'locmem_schema'
SELECT2_CACHE_BACKEND = DEFAULT_CACHE_ALIAS
REDIS_PUBSUB = '0'
MEDIA_ROOT = os.environ['QCALC_BROWSER_TEST_MEDIA']
EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'
