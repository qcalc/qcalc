# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha
import qconst
from .mod_mfunc import QFuncArgs
from .qcatalog.mod_qcals import QCals
from .qcatalog.mod_qty_catalog import QtyCatalog
from django.conf import settings
from qcore import Qty, complex_input_xpr, complex_input_url, QDateTime
from qutil import fid2help_file
from datetime import date, datetime, time as dt_time
from pathlib import Path
import pandas as pd
import logging

logger = logging.getLogger(__name__)


def ancestors(page_id, page_type='c'):
    aids = []
    if page_type == 'c':
        node = QCals.calc_root.get_node_by_id(page_id)  # unique id
        if node: aids = node.get_ancestor_ids()
    elif page_type == 'q':
        node = QtyCatalog.root.get_node_by_id(page_id)  # unique id
        if node: aids = node.get_ancestor_ids()
    return aids


def get_help_path(func_id, qty=False):
    help_file, help_file_opt = fid2help_file(func_id, qty)  # considers user catalog name and demo function

    def check_help_file(help_file):
        help_path = Path(settings.HELP_FILES_DIR) / help_file
        # | if .html help does not exist check also .md file
        # | if .md file exists then returns it otherwise return the non-existent .html file path
        # | currently .html help file can be edited online by 'super' user
        if not help_path.exists():  # which is a .html file
            help_path_md = help_path.with_suffix('.md')
            help_path = help_path_md if help_path_md.exists() else None
        return help_path

    help_path = check_help_file(help_file)
    if not help_path:
        help_path = check_help_file(help_file_opt)

    # Return the primary HTML path even if it does not exist.
    return help_path or Path(settings.HELP_FILES_DIR) / help_file


def val_de_quote(val):
    # | '%' first, '&' and '#' would otherwise cut the value short inside a query string or url
    val = val.replace('%', '%25').replace('/', '!').replace('"', '%22').replace("'", '%27').replace('+', '%2B')
    val = val.replace('&', '%26').replace('#', '%23')
    return val


def val_expression_path(val):
    # return val_de_quote(val)  # Old GET transport required percent-encoding reserved URL characters.
    return val.replace('/', '!')  # Slash remains reserved by the internal calculator path grammar.


def furl_from_json(func_id, json_data, json_data_type):
    # print(json_data)
    json_data_copy = json_data
    furl = f'/calc/{func_id}/'
    args_str = ''
    empties = 0
    for name in json_data_copy:
        val = json_data_copy[name]
        if json_data_type[name] in complex_input_url:
            empties += 1
            return ''
            # continue
        if isinstance(val, (list, tuple)):
            return ''
        elif val == '' or val is None:
            empties += 1
            continue
        else:
            sc_val = serialize_scalar_input_or_none(val, json_data_type[name])
            if sc_val is None:
                empties += 1
                return ''
                # continue
            val = sc_val
        args_str += f'{name}/{val}/'

    furl += args_str
    if empties > 0: furl += '---/'
    return furl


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


def is_result_scalar(value):
    """Check whether a value is scalar for result collection and tabulation.

    Strings are intentionally excluded: they may be valid serialized input
    values, but scalar_results() must continue to treat text results as
    non-scalar output rather than chart or simulation data.
    """
    return value is None or isinstance(value, (
        Qty,
        int,
        float,
        QDateTime,
        date,
        datetime,
        dt_time,
    ))


# Compatibility aliases for existing external imports.
scalar_or_none = serialize_scalar_input_or_none
is_scalar = is_result_scalar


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
    Check if a string is a valid function call, possibly with nested function calls.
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


def xpr2loop(xpr: str):
    return xpr + "/varx_start/1/varx_stop/1/varx_step/1/step_round/2"


def valid_numq(val, is_print=False):
    if isinstance(val, (float, int)):
        return val
    elif isinstance(val, Qty):
        return str(val) if is_print else val
    elif isinstance(val, str):
        try:
            return float(val.replace(',', ''))
        except ValueError:
            pass

        try:
            q = Qty(val)
            return str(q) if is_print else q
        except:
            pass

    elif isinstance(val, list):
        return [valid_numq(item, is_print) for item in val] if val else val

    return None


def keep_format(result):
    to_be_kept = {}
    if not isinstance(result, dict):
        result = {"Result": result}
    for key, val in result.items():
        v = valid_numq(val, True)
        if v:
            to_be_kept[key] = v
    return to_be_kept
