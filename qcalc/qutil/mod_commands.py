# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha
# Responsibility: Define calculator command names and the policies that govern them.
"""Calculator wire commands and the independent policies that use them."""

from enum import StrEnum


class CalcCommand(StrEnum):
    CALCULATE = 'calculate'
    SAVE_IO = 'save_io'
    SAVE_INPUT = 'save_input'
    SAVE_VARIANT = 'save_variant'
    CREATE_VARIANT = 'create_variant'
    OPEN_INPUT = 'open_input'
    DISPLAY_VARIANT = 'display_variant'
    DISPLAY_EXAMPLE = 'display_example'
    COMMAND_HOOK = 'command_hook'
    RUN_STEP = 'run_step'
    MODIFY_INPUT = 'modify_input'
    LOAD_INPUT = 'load_input'
    LOAD_TABLE = 'load_table'
    RESIZE_TABLE = 'resize_table'
    EDIT_TABLE = 'edit_table'
    DISPLAY_TABLE = 'display_table'


EXECUTION_COMMANDS = frozenset({CalcCommand.CALCULATE, CalcCommand.SAVE_IO})
VALID_INPUT_COMMANDS = EXECUTION_COMMANDS | {
    CalcCommand.SAVE_INPUT, CalcCommand.SAVE_VARIANT, CalcCommand.CREATE_VARIANT,
    CalcCommand.RUN_STEP,
}
PREPARED_INPUT_COMMANDS = frozenset({
    CalcCommand.LOAD_INPUT, CalcCommand.LOAD_TABLE, CalcCommand.MODIFY_INPUT,
})
# Table controls rebuild the UI but still bind submitted fields.
STRUCTURAL_COMMANDS = PREPARED_INPUT_COMMANDS | {
    CalcCommand.RESIZE_TABLE, CalcCommand.EDIT_TABLE, CalcCommand.DISPLAY_TABLE,
}
# These commands can dispatch without a clean POST, subject to ActionPhase.validate().
EXPLICIT_ACTION_COMMANDS = EXECUTION_COMMANDS | {
    CalcCommand.MODIFY_INPUT, CalcCommand.SAVE_INPUT, CalcCommand.SAVE_VARIANT,
    CalcCommand.CREATE_VARIANT, CalcCommand.DISPLAY_VARIANT, CalcCommand.DISPLAY_EXAMPLE,
}
