# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha

import sys
import os
import logging
from pathlib import Path

# Ensure qcalc package root is importable when running this file directly.
QCALC_ROOT = Path(__file__).resolve().parents[2]
if str(QCALC_ROOT) not in sys.path:
    sys.path.insert(0, str(QCALC_ROOT))

from tests.tools.tutils import run_calculator_with_defaults, suppress_console_noise

QCals = None

# Add calculator names here to skip special cases (file/network/manual workflows).
SKIP_FUNCTIONS = [
    "demo_darg1",
    "demo_text2list",
    "api_keys", # require login
    "api_access", # require login
    "demo_autofill",
    "demo_autofill2_tabbed",
    "demo_autofill_tabbed",
    "demo_chkl",
    "demo_circle0",
    "demo_date",
    "demo_dict",
    "demo_fxpr",
    "demo_input",
    "demo_layout_tabbed",
    "demo_qt2",
    "demo_qty",
    "demo_texta",
    "demo_ximage",
    "demo_xtable",
    "email_send",
    "file_reader",
    "irg_land",
    "mesh",
    "rates",
    "sd_mesh",
    "std_mesh",
    "transport_opt",
    "transship_opt",
    "weather",
]


def _bootstrap_environment():
    global QCals
    # Keep runtime paths stable regardless of caller working directory.
    os.chdir(str(QCALC_ROOT))
    import qsett
    from calc import QCals as _QCals

    QCals = _QCals
    qsett.init()


def check_all():
    failed = []
    skipped = []
    skip_set = set(SKIP_FUNCTIONS)
    prev_disable = logging.root.manager.disable
    logging.disable(logging.CRITICAL)
    try:
        with suppress_console_noise():
            _bootstrap_environment()

        dots = 0
        for i, sfunc in enumerate(QCals.qc_list):
            if sfunc in skip_set:
                skipped.append((i, sfunc))
                continue

            with suppress_console_noise():
                ok = run_calculator_with_defaults(sfunc)
            if ok:
                print('.', end='', flush=True) if dots % 100 != 0 else print('.')
                dots += 1
            else:
                print(f"\n[{i}] {sfunc}: FAIL", flush=True)
                failed.append((i, sfunc))
    finally:
        logging.disable(prev_disable)

    print('', flush=True)
    print(
        f"Checked: {len(QCals.qc_list)}, Skipped: {len(skipped)}, Failed: {len(failed)}",
        flush=True,
    )
    return failed


if __name__ == '__main__':
    failed = check_all()
    raise SystemExit(1 if failed else 0)
