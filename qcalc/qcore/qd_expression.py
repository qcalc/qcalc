# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha
# Responsibility: Transform nested calculator arguments and serialize input values into call expressions.
from dataclasses import dataclass
from datetime import date, datetime, time as dt_time
from typing import Any

import pandas as pd

import qconst
from qconst import DICT_CLASS_FUNC, DICT_CLASS_PLAIN, DICT_KEY_SEP
from .qd_datetime import QDateTime
from .qf_anno import complex_input_xpr


@dataclass
class QFuncResult:
    """Inputs supplied to a chained calculator and its unmodified return value."""

    inputs: dict
    outputs: Any

    def __getitem__(self, key):
        return self.outputs[key]


class QFuncArgs:
    """A function's arguments in both shapes: `.nested` (chained qfunc/qdict args as sub-dicts)
    and `.flat` (one level, keys joined by DICT_KEY_SEP). Each is derived lazily from the other."""

    def __init__(self, nested: dict = None, *, flat: dict = None):
        self._nested = nested
        self._flat = flat

    @property
    def nested(self) -> dict:
        if self._nested is None:
            self._nested = self._unflatten(self._flat)
        return self._nested

    @property
    def flat(self) -> dict:
        if self._flat is None:
            self._flat = self._flatten(self._nested)
        return self._flat

    @staticmethod
    def _unflatten(flat: dict) -> dict:
        nested = {}
        for arg, val in flat.items():
            *parents, name = arg.split(DICT_KEY_SEP)
            node = nested
            for parent in parents:
                node = node.setdefault(parent, {})
            node[name] = val
        return nested

    def _flatten(self, nested: dict, prefix='') -> dict:
        flat = {}
        for arg, val in nested.items():
            # | only qfunc/qdict chained args are sentinel-tagged by get_fdef() and
            # | meant to be split into subfields here - a plain dict (e.g. a qtbl default) must
            # | stay a single opaque field value
            if isinstance(val, dict) and next(iter(val), None) in (DICT_CLASS_FUNC, DICT_CLASS_PLAIN):
                flat.update(self._flatten(val, prefix=prefix + arg + DICT_KEY_SEP))
            else:
                flat[prefix + arg] = val
        return flat


def val_de_quote(val):
    # | '%' first, '&' and '#' would otherwise cut the value short inside a query string or url
    val = val.replace('%', '%25').replace('/', '!').replace('"', '%22').replace("'", '%27').replace('+', '%2B')
    val = val.replace('&', '%26').replace('#', '%23')
    return val


def val_expression_path(val):
    # return val_de_quote(val)  # Old GET transport required percent-encoding reserved URL characters.
    return val.replace('/', '!')  # Slash remains reserved by the internal calculator path grammar.


def serialize_scalar_input_or_none(val, jdata_type: str, serializer=val_de_quote):
    """Prepare a scalar form value for URL or expression transport.

    Strings are included because text is a valid calculator input and must be
    serialized with the caller's transport format.  The 512-character limit
    prevents overlong values from entering the calculator expression.  None
    rejects complex input types or values that cannot be safely transported.

    This helper is for submitted input values; it does not define whether a
    text value returned by a calculation is scalar result data.  See
    is_result_scalar() for that result-filtering distinction.
    """
    if isinstance(val, int) or isinstance(val, float):
        return val
    elif isinstance(val, str):
        if len(val) < qconst.SCALAR_LENGTH:
            return serializer(val)
        else:
            return None
    elif isinstance(val, (date, datetime, dt_time)):
        return serializer(str(QDateTime(val)))  # can have +
    elif jdata_type in complex_input_xpr:
        return None
    else:
        return val  # bool
    # return None


def _plain_fxpr_value(value):
    """Serialize nested expression values without URL percent-encoding."""
    if isinstance(value, str):
        # return val_de_quote(value)  # Old GET transport encoded %, +, quotes, #, and &.
        return val_expression_path(value)
    if isinstance(value, list):
        return [_plain_fxpr_value(v) for v in value]
    if isinstance(value, tuple):
        return tuple(_plain_fxpr_value(v) for v in value)
    if isinstance(value, dict):
        return {k: _plain_fxpr_value(v) for k, v in value.items()}
    return value


def fxpr_from_json(func_id, json_data, json_data_type, forced=False):
    json_data_copy = QFuncArgs(flat=json_data).nested
    json_data_type_copy = QFuncArgs(flat=json_data_type).nested

    # scalar = serialize_scalar_input_or_none  # Old GET transport used the URL serializer by default.
    scalar = lambda value, value_type: serialize_scalar_input_or_none(value, value_type, val_expression_path)
    plain_value = _plain_fxpr_value
    complex_types = complex_input_xpr

    for name, val in json_data_copy.items():
        jdata_type = json_data_type_copy[name]
        if isinstance(val, (list, tuple)):
            json_data_copy[name] = [
                scalar(list_val, jdata_type)
                for list_val in val
            ]
        elif isinstance(val, pd.DataFrame):
            # json_data_copy[name] = val
            json_data_copy[name] = plain_value({
                'columns': [str(col) for col in val.columns],
                'data': val.to_numpy().tolist(),
            })
        elif isinstance(val, dict):
            if qconst.DICT_CLASS_FUNC in val:
                nested = dict(val)
                cfname = nested.pop(qconst.DICT_CLASS_FUNC)
                json_data_copy[name] = fxpr_from_json(cfname, nested, jdata_type)
            elif qconst.DICT_CLASS_PLAIN in val:
                nested = dict(val)
                cfname = nested.pop(qconst.DICT_CLASS_PLAIN)
                json_data_copy[name] = fxpr_from_json(cfname, nested, jdata_type)
            else:
                json_data_copy[name] = plain_value(val)
        elif jdata_type in complex_types:
            return ''
        elif val is None:
            json_data_copy[name] = None
        else:
            sc_val = scalar(val, jdata_type)
            if sc_val is None:
                return ''
            json_data_copy[name] = sc_val

    func_call_str = json_to_func_call(func_id, json_data_copy)
    return func_call_str


def is_function_call(call_str):
    """
    Detect call-shaped text, not syntax validity or execution safety.
    - Starts with a valid identifier (function name).
    - Has balanced parentheses.
    """
    # Fast rejects avoid regex and parenthesis scan in the common case.
    if '(' not in call_str or not call_str.endswith(')'):
        return False

    # Ensure the string starts with a valid function name.
    if not qconst.FUNC_CALL_PATTERN.match(call_str):
        return False

    # Check if parentheses are balanced to allow for nested calls
    paren_count = 0
    for char in call_str:
        if char == '(':
            paren_count += 1
        elif char == ')':
            paren_count -= 1
        if paren_count < 0:  # More closing than opening
            return False

    return paren_count == 0  # Must end with balanced parentheses


def json_to_func_call(func_id, json_var):
    # List of key-value pairs to transform into arguments
    args_list = []

    for key, value in json_var.items():
        # Convert lists to strings with brackets, otherwise use str(value)
        if (
            isinstance(value, str)
            and '(' in value
            and value.endswith(')')
            and is_function_call(value)
        ):
            value_str = value  # Use the function call directly
        elif isinstance(value, list):
            value_str = f"[{', '.join(map(repr, value))}]"
        else:
            value_str = repr(value)  # Use repr to ensure proper string formatting

        # Append key=value format
        args_list.append(f"{key}={value_str}")

    # Join all arguments with a comma
    args_str = ", ".join(args_list)

    # Form the final function call string
    if '-' not in func_id and not func_id.startswith('demo_'):
        func_call_str = f"{func_id}({args_str})"
    else:
        func_call_str = f"call('{func_id}')({args_str})"

    return func_call_str
