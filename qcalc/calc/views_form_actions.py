# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha
"""Calculator action validation, dispatch, argument conversion, and execution."""

import json
import logging
import time
import traceback

import pandas as pd
import qconst
from calc import QInput, QMem, QSave
from django.conf import settings
from qconst import TOK_INDEX_SEP
from qcore import cell_count, qerror, qinfo, qtbl_to_dict, qwarn
from qutil import HtmxHttpRequest, is_loggedin, user_ip, user_name
from qvars import qc_gpref as gs

from .mod_cutil import fxpr_from_json, furl_from_json, xpr2loop
from .mod_hookctx import ButtonAction
from .mod_mfunc import QFuncArgs, call_meta_function, execute_calculator_function
from .mod_prefs import apply_persistent_request_prefs
from .qcatalog.mod_qcals import QCals

logger = logging.getLogger(__name__)


def _has_large_dataframe(data_dict, max_cells):
    stack = [data_dict]
    while stack:
        current = stack.pop()
        if isinstance(current, dict):
            for value in current.values():
                if cell_count(value) > max_cells:
                    return True
                if isinstance(value, (dict, list, tuple)):
                    stack.append(value)
        elif isinstance(current, (list, tuple)):
            for value in current:
                if cell_count(value) > max_cells:
                    return True
                if isinstance(value, (dict, list, tuple)):
                    stack.append(value)
    return False


def get_action_validation_error(request):
    """Return a validation error message for invalid posted data."""
    fs = request.fs
    posted_file_errors = getattr(request, '_posted_file_errors', {})
    if posted_file_errors:
        fs.mark_failed()
        details = ' | '.join(
            f"{name}: {'; '.join(messages)}"
            for name, messages in posted_file_errors.items()
        )
        return f'Error (VLD): Uploaded file validation failed: {details}'

    if not (
        request.method == 'POST'
        and fs.cmd in ['calculate', 'run_step']
        and not request.json_doc['clean']
    ):
        return None

    fs.mark_failed()
    form = request.context.get('input', {}).get('form')
    if form is not None and form.errors:
        error_chunks = []
        for field, errors in form.errors.items():
            field_label = 'Form' if field == '__all__' else field
            joined = '; '.join(str(err) for err in errors)
            error_chunks.append(f"{field_label}: {joined}")

        return 'Error (VLD): Input validation failed: ' + ' | '.join(error_chunks)
    return 'Error (VLD): Input validation failed. Please review the highlighted input fields.'


def prepare_posted_input_data(request):
    """Prepare cleaned input data and uploaded files for command processing."""
    request.input_form.data = request.context['input']['data']

    # | Update related fields from the cleaned input
    for key in request.json_doc['info']['related']:
        rdata = request.json_doc['info']['related'][key]
        for name in rdata['fields']:
            rdata['fields'][name] = request.input_form.data[name]


def should_process_action(request):
    fs = request.fs
    return (
        (request.method == 'POST' and request.json_doc['clean'])
        or fs.cmd in [
            'calculate', 'save_io', 'modify_input',
            'save_input', 'save_variant', 'create_variant',
            'display_variant', 'display_example'
        ]
    )


def process_form_action(request, func_id):
    """Validate, gate, prepare, and dispatch one calculator action.

    ```mermaid
    flowchart TD
        start[Start] --> validate{Validation error?}
        validate -->|yes| invalid[Return validation error]
        validate -->|no| gate{Process action?}
        gate -->|no| noop[Return empty result]
        gate -->|yes| prepare[Prepare posted input]
        prepare --> dispatch[Dispatch command]
        dispatch --> status[Mark unclean POST failed]
        prepare -. exception .-> failure[Mark failed; return POST error]
        dispatch -. exception .-> failure
    ```
    """
    result = ''
    validation_error = get_action_validation_error(request)
    if validation_error is not None:
        return validation_error

    if not should_process_action(request):
        return result

    try:
        prepare_posted_input_data(request)
        result = dispatch_form_action(request, func_id)
        if request.method == 'POST' and not request.json_doc['clean']:
            request.fs.mark_failed()

    except Exception as e:
        request.fs.mark_failed()
        result = qerror(f'Error (POSTP): {e}')

    return result


def prepare_expression(request, func_id, json_data_type):
    request.json_doc['fxpr'] = ''
    if request.json_doc['info']['xpr']:
        max_table_cells = request.pref.get('xpr_max_table_cells', qconst.TABLE_MAX_CELLS_XPR)
        if _has_large_dataframe(request.json_d4f, max_table_cells):
            request.json_doc['fxpr'] = ''
            request.json_doc['info']['xpr'] = False
        else:
            request.json_doc['fxpr'] = fxpr_from_json(func_id, request.json_d4f, json_data_type)
        if request.json_doc['fxpr'] == '':
            request.json_doc['info']['xpr'] = False
        # if request.json_doc['info']['loop']: it will be true or false depending on
        # if output has any scalar items or not i.e. number (float, int) or qty
        # accordingly the icon will be placed during template preparation
    if request.json_doc['fxpr']:
        request.json_doc['floop'] = xpr2loop(request.json_doc['fxpr'])
    if request.json_doc['info']['url']:
        request.json_doc['furl'] = furl_from_json(func_id, request.json_d4f, json_data_type)
        if request.json_doc['furl'] == '':
            request.json_doc['info']['url'] = False

    logger.note("CAL: Calculate clicked | user=%s | ip=%s | func=%s", user_name(request),
                user_ip(request), func_id)


def _run_calculation_action(request, func_id):
    build_calculator_arguments(request)
    _, result = execute_calculator(request, func_id, request.json_d4f)
    json_data_type = {fld['name']: fld['type'] for fld in request.input_form.schema}
    if request.fs.cmd == 'calculate':
        prepare_expression(request, func_id, json_data_type)
    return result


def _save_input_action(request, func_id):
    build_calculator_arguments(request)
    QSave.clear()
    QSave.setp({'function': func_id, 'input': request.json_d4f})
    return qinfo('Input data can be saved to file now')


def _save_variant_action(request, func_id):
    fs = request.fs
    build_calculator_arguments(request)
    data = {'function': func_id, 'input': request.json_d4f, 'description': fs.var_title}
    cur_user_name = user_name(request)
    var_id = fs.variant if fs.cmd == 'save_variant' and cur_user_name == fs.var_owner else 0
    if is_loggedin(request) and request.token and cur_user_name != fs.var_owner:
        if not request.token_state:
            QInput.save_shared_cal(func_id, request.token, check_only=False)
    fs.variant = QInput.set_variant(func_id, var_id, data)
    outcome = 'saved' if var_id > 0 else 'created, refresh and click on [Display variants] to see'
    return qinfo(f"Input variant #{fs.variant} is {outcome}")


def _run_command_hook(request, func_id):
    command_meta_func = func_id + '__command'
    if not QCals.func_exists(command_meta_func):
        request.fs.mark_failed()
        return qerror(f'{command_meta_func}: not found')

    command_meta_callback = QCals.addr(command_meta_func)
    build_calculator_arguments(request)
    func_kwargs = QFuncArgs(flat=request.json_d4f.copy()).nested
    button_action = ButtonAction(request.hook_ctx.cmd, request.hook_ctx.extra)
    return call_meta_function(command_meta_func, command_meta_callback, request.hook_ctx, button_action, func_kwargs)


def _modify_input_action(request):
    modify_message = getattr(request, '_modify_message', None)
    if isinstance(modify_message, (qerror, qwarn, qinfo)):
        return modify_message
    if request.fs.extra.get('reload'):
        return ''
    return qinfo('Input section updated')


def dispatch_form_action(request, func_id):
    """Dispatch an action; every branch reaches the shared POST status check.

    | Command | Behavior |
    | --- | --- |
    | `calculate` | Execute calculator and prepare expression/URL data. |
    | `save_io` | Execute calculator without preparing expression/URL data. |
    | `save_input` | Build arguments and stage them for file download. |
    | `save_variant`, `create_variant` | Save an owned variant or create a new one. |
    | `command_hook` | Build arguments and call the calculator's command hook. |
    | `run_step` | Build arguments without executing; hand off to Step2. |
    | `modify_input` | Return hook feedback, or stay quiet on reload. |
    | `open_input`, `display_variant`, `display_example` | Return an informational result. |
    | Other | Report that the input section was updated. |
    """
    fs = request.fs
    if fs.cmd in ['calculate', 'save_io']:
        result = _run_calculation_action(request, func_id)
    elif fs.cmd == 'save_input':
        result = _save_input_action(request, func_id)
    elif fs.cmd in ['save_variant', 'create_variant']:
        result = _save_variant_action(request, func_id)
    elif fs.cmd == 'open_input':
        # | POST: data from file
        result = qinfo('Input data is entered from file')
    elif fs.cmd == 'display_variant':
        # | GET: data from variant
        result = qinfo('Input data is entered from variant')
    elif fs.cmd == 'display_example':
        # | GET: data from example
        result = qinfo('Input data is entered from example')
    elif fs.cmd == 'command_hook':
        result = _run_command_hook(request, func_id)
    elif fs.cmd == 'run_step':
        build_calculator_arguments(request)  # | the values Calculate would pass, the function is not run
        result = qinfo('Next step')
    elif fs.cmd == 'modify_input':
        result = _modify_input_action(request)
    else:
        # | POST: Update input section
        result = qinfo('Input section updated')

    if request.method == 'POST' and not request.json_doc['clean']:
        fs.mark_failed()

    return result


def build_calculator_arguments(request: HtmxHttpRequest):
    """
    Prepare function kwargs from json_data() dict of field values
    In particular it combines data from qty and unit from single and multilevel
    quantity fields to form function parameter value
    """
    request.json_d4f = {}
    json_data_list = [(key, value) for key, value in request.input_form.data.items()]
    i = 0

    while i < len(json_data_list):
        name = json_data_list[i][0]
        value = json_data_list[i][1]  # take default value

        if request.input_form.schema_to_function[i]['type'] == '':
            request.json_d4f[name] = value
        elif request.input_form.schema_to_function[i]['type'] == 'qlist':
            arr = [value]
            fname = name
            for name, value in json_data_list:
                if name.startswith(fname + TOK_INDEX_SEP):
                    i += 1
                    arr.append(value)
            request.json_d4f[fname] = arr
        elif request.input_form.schema_to_function[i]['type'] == 'table':
            if value is not None:
                if isinstance(value, pd.DataFrame):
                    request.json_d4f[name] = value
                else:
                    sval = value.strip() if isinstance(value, str) else value
                    if sval in ['', 'null', 'None']:
                        request.json_d4f[name] = pd.DataFrame()
                    else:
                        try:
                            value = json.loads(sval)
                            request.json_d4f[name] = pd.DataFrame(data=value.get('data', []),
                                                                  columns=value.get('columns', []))
                        except Exception:
                            logger.warning("Invalid posted table payload for %s; using empty DataFrame", name)
                            request.json_d4f[name] = pd.DataFrame()
            else:
                request.json_d4f[name] = None
        elif request.input_form.schema_to_function[i]['type'] in ('tbl', 'map'):
            # | qtbl: keep as plain dict, never build a DataFrame; a map is turned into a dict of its Key/Value rows
            if value is not None:
                if isinstance(value, dict):
                    request.json_d4f[name] = value
                else:
                    sval = value.strip() if isinstance(value, str) else value
                    if sval in ['', 'null', 'None']:
                        request.json_d4f[name] = {'columns': [], 'data': []}
                    else:
                        try:
                            parsed = json.loads(sval)
                            request.json_d4f[name] = parsed if isinstance(parsed, dict) else {'columns': [], 'data': []}
                        except Exception:
                            logger.warning("Invalid posted qtbl payload for %s; using empty table dict", name)
                            request.json_d4f[name] = {'columns': [], 'data': []}
            else:
                request.json_d4f[name] = None
            if request.input_form.schema_to_function[i]['type'] == 'map' and request.json_d4f[name] is not None:
                request.json_d4f[name] = qtbl_to_dict(request.json_d4f[name])
        elif request.input_form.schema_to_function[i]['type'] == 'c' and request.input_form.schema[i]['type'] == 'qty':
            ln = len(value)
            parts = []
            for j in range(0, ln, 2):
                parts.append(f"{value[j]} {value[j + 1]}")
            request.json_d4f[name] = ', '.join(parts)
        elif request.input_form.schema_to_function[i]['type'] == 'qty' and request.input_form.schema_to_function[i][
            'parts'] == 1:
            value = str(value) + ' ' + json_data_list[i + 1][1]
            request.json_d4f[name] = str(value)
            i += 1
        elif request.input_form.schema_to_function[i]['type'] == 'qty' and request.input_form.schema_to_function[i][
            'parts'] > 1:  # | multi part qty, e.g. hr min s
            skip_to = i + request.input_form.schema_to_function[i]['parts'] * 2 - 1
            strq = f'{json_data_list[i][1]} {json_data_list[i + 1][1]}'
            for j in range(i + 2, skip_to + 1, 2):
                strq += f', {json_data_list[j][1]} {json_data_list[j + 1][1]}'
            request.json_d4f[name] = strq  # str(valq)
            i = skip_to
        elif request.input_form.schema_to_function[i]['type'] in ['file', 'image']:
            # get_file(request, sfunc, name, value)
            request.json_d4f[name] = value
        else:  # x omit
            pass
        i += 1
    return


def apply_posted_request_preferences(request: HtmxHttpRequest):
    # | update current request preferences with user's request specific values posted
    apply_persistent_request_prefs(request)


def execute_calculator(request: HtmxHttpRequest, func_id, arg_dict=None):
    request.times['execution mode'] = gs['execution_mode']
    request.times['func starts'] = time.time()
    if arg_dict is None:
        arg_dict = {}
    # | https://yizhiyue.me/2022/03/27/call-functions-with-dynamic-parameters-in-python
    # | check if first argument is a request or not
    arg_dict2run = arg_dict.copy()

    try:
        unflat_args = QFuncArgs(flat=arg_dict2run).nested
        # *******
        apply_posted_request_preferences(request)
        # | QPref.getp() is Session Pref
        pref = request.pref  # Request Pref
        # *******
        timeout = pref.get('execution_timeout', 60)
        try:
            timeout = float(timeout)
        except (TypeError, ValueError):
            timeout = 60
        timeout = min(900, max(1, int(timeout)))
        result = execute_calculator_function(func_id, unflat_args, timeout=timeout, pref=pref, request=request)

        fs = request.fs
        fs.remember = fs.remember and request.json_doc['info']['remember']
        if fs.remember and pref.get('memory', 7) > 0:
            QMem.setf(func_id, arg_dict)  # save to memory
    except Exception as e:
        request.fs.mark_failed()
        if settings.DEBUG:
            traceback.print_exc()
        result = qerror(f'Error (FCBN): {e}')
    request.times['func (ms)'] = int((time.time() - request.times['func starts']) * 1000)
    return arg_dict, result  # better deb@17.10.2023
