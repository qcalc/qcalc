# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha

from .base import *  # noqa
from .base import env

print(f"Reading {__file__} ...")

ACCOUNT_EMAIL_VERIFICATION = "none"
ACCOUNT_EMAIL_REQUIRED = False
ACCOUNT_PASSWORD_RESET_ENABLED = False

QCALC_PROFILING = env("QCALC_PROFILING", default='none')  # silk
if QCALC_PROFILING == 'toolbar':
    # pip install django-debug-toolbar==4.2.0
    INSTALLED_APPS += ["debug_toolbar"]  # noqa F405
    MIDDLEWARE += ["debug_toolbar.middleware.DebugToolbarMiddleware"]  # noqa F405
    # https://django-debug-toolbar.readthedocs.io/en/latest/configuration.html#debug-toolbar-config
    DEBUG_TOOLBAR_CONFIG = {
        "DISABLE_PANELS": ["debug_toolbar.panels.redirects.RedirectsPanel"],
        "SHOW_TEMPLATE_CONTEXT": True,
    }
    # https://django-debug-toolbar.readthedocs.io/en/latest/installation.html#internal-ips
    INTERNAL_IPS = ["127.0.0.1", "10.0.2.2"]
elif QCALC_PROFILING == 'pyinst':
    # pip install pyinstrument==4.6.2
    MIDDLEWARE += ["pyinstrument.middleware.ProfilerMiddleware"]  # noqa F405
elif QCALC_PROFILING == 'cprofile':
    # pip install django-cprofile-middleware==1.0.5
    MIDDLEWARE += ["django_cprofile_middleware.middleware.ProfilerMiddleware"]  # noqa F405
    DJANGO_CPROFILE_MIDDLEWARE_REQUIRE_STAFF = False
elif QCALC_PROFILING == 'silk':
    # pip install django-silk==5.1.0
    INSTALLED_APPS += ["silk"]  # noqa F405
    MIDDLEWARE += ["silk.middleware.SilkyMiddleware"]
    SILKY_PYTHON_PROFILER = True
    # SILKY_PYTHON_PROFILER_BINARY = True
    SILKY_META = True
    SILKY_DYNAMIC_PROFILING = [
        # {'module': 'calc.views_form_posted', 'function': 'consume_posted_action_payload'},
        # {'module': 'calc.views_form_posted', 'function': 'process_posted_argument'},
        # {'module': 'calc.views_form_data', 'function': 'build_input_form_schema'},
        # {'module': 'calc.views_form_data', 'function': 'saved_io_response'},
        # {'module': 'calc.views_form_actions', 'function': 'build_calculator_arguments'},
        # {'module': 'calc.views_form_actions', 'function': 'execute_calculator'},
        # {'module': 'calc.views_form_actions', 'function': 'process_form_action'},
        # {'module': 'calc.views_form_posted', 'function': 'create_dynamic_form_class'},
        # {'module': 'calc.views_form_data', 'function': 'build_dynamic_form_context'},
        # {'module': 'calc.views_form_data', 'function': 'schema_type_initial_class'},
        # {'module': 'calc.views', 'function': 'add_calculator_view'},
        # {'module': 'calc.views', 'function': 'calculator_help_view'},
        # {'module': 'calc.views', 'function': 'calculator_core_view'},
        # {'module': 'calc.views', 'function': 'open_calculator_input_view'},
        # {'module': 'calc.views', 'function': 'render_calculator_template'},
        # {'module': 'calc.views', 'function': 'run_calculator_json_view'},
        # {'module': 'calc.views_step2', 'function': 'handle_step2_request'},
        # {'module': 'calc.views', 'function': 'resolve_calculator_route'},
        # {'module': 'calc.views', 'function': 'is_calculator_authorized'},
        # {'module': 'calc.views_info_meta', 'function': 'read_calculator_metadata'},
        # {'module': 'calc.views_result', 'function': 'build_output_form_schema'},
        # {'module': 'calc.views_result', 'function': 'transfer_calculator_result'},
        # {'module': 'calc.views', 'function': 'run_calculator_lifecycle'},
        # {'module': 'calc.views', 'function': 'prepare_calculator_request'},
        # {'module': 'calc.views', 'function': 'calculator_form_view'},
        {'module': 'qcore.PhysicalQuantities', 'function': 'MeasureQuantity.__init__'},
        {'module': 'qcore.PhysicalQuantities', 'function': 'MeasureUnit.__init__'},
    ]

# https://docs.djangoproject.com/en/dev/ref/settings/#auth-password-validators
AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        'OPTIONS': {
            'min_length': 4,
        },
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"
    },
]

ALLOWED_HOSTS += ["*"]
