# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha
# Responsibility: Configure the CBC solver using application debug settings.
import pulp
from qutil import is_debug


def solver():
    return pulp.PULP_CBC_CMD(msg=is_debug())
