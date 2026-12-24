# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha
# Responsibility: Dispatch calculator form actions and prepare arguments for execution.
"""Calculator action validation, dispatch, argument conversion, and execution."""

import json
import logging
import time
import traceback

import pandas as pd
import qconst
from qutil.mod_commands import CalcCommand, EXECUTION_COMMANDS, EXPLICIT_ACTION_COMMANDS, VALID_INPUT_COMMANDS
from calc import QInput, QMem, QSave
from django.conf import settings
from qconst import TOK_INDEX_SEP
from qcore import cell_count, qerror, qinfo, qtbl_to_dict, qwarn, fxpr_from_json, QFuncArgs
from qutil import is_loggedin, user_ip, user_name
from qvars import qc_gpref as gs

from .mod_cutil import furl_from_json, xpr2loop
from .mod_hookctx import ButtonAction
from .mod_mfunc import hook_available, call_meta_function, execute_calculator_function
from .mod_prefs import apply_persistent_request_prefs
from .qcatalog.mod_qcals import QCals
from .views_step2 import Step2Cache

logger = logging.getLogger(__name__)


class ActionPhase:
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
    The instance is request-local and owns the complete action-phase workflow.
    """

    def __init__(self, request, func_id, cid):
        self.request = request
        self.func_id = func_id
        self.cid = cid

    @staticmethod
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

    def run(self):
        result = ''
        fs = self.request.fs
        fs.validation_error = self.validate()
        if fs.validation_error is not None:
            return fs.validation_error

        if not self.should_process():
            return result

        try:
            self.prepare()
            result = self.dispatch()
            if self.request.method == 'POST' and not self.request.json_doc['clean']:
                self.request.fs.mark_failed()

        except Exception as e:
            self.request.fs.mark_failed()
            result = qerror(f'Error (POSTP): {e}')

        return result

    def handle_step2_handoff(self, result):
        """Handle the run-step result before the lifecycle proceeds to output."""
        request = self.request
        if request.fs.cmd != CalcCommand.RUN_STEP:
            return False

        request.step2_status = result
        if request.fs.success:
            Step2Cache(self.cid).save_input(self.func_id, request.json_d4f)
        return True

    def validate(self):
        request = self.request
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
            and fs.cmd in VALID_INPUT_COMMANDS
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

    def should_process(self):
        request = self.request
        fs = request.fs
        return (
            (request.method == 'POST' and request.json_doc['clean'])
            or fs.cmd in EXPLICIT_ACTION_COMMANDS
        )

    def prepare(self):
        request = self.request
        request.input_form.data = request.context['input']['data']

        for key in request.json_doc['info']['related']:
            rdata = request.json_doc['info']['related'][key]
            for name in rdata['fields']:
                rdata['fields'][name] = request.input_form.data[name]

    def dispatch(self):
        request = self.request
        fs = request.fs
        if fs.cmd in EXECUTION_COMMANDS:
            result = self._run_calculation()
        elif fs.cmd == CalcCommand.SAVE_INPUT:
            result = self._save_input()
        elif fs.cmd in [CalcCommand.SAVE_VARIANT, CalcCommand.CREATE_VARIANT]:
            result = self._save_variant()
        elif fs.cmd == CalcCommand.OPEN_INPUT:
            result = qinfo('Input data is entered from file')
        elif fs.cmd == CalcCommand.DISPLAY_VARIANT:
            result = qinfo('Input data is entered from variant')
        elif fs.cmd == CalcCommand.DISPLAY_EXAMPLE:
            result = qinfo('Input data is entered from example')
        elif fs.cmd == CalcCommand.COMMAND_HOOK:
            result = self._run_command_hook()
        elif fs.cmd == CalcCommand.RUN_STEP:
            self._build_calculator_arguments()
            result = qinfo('Next step')
        elif fs.cmd == CalcCommand.MODIFY_INPUT:
            result = self._modify_input()
        else:
            result = qinfo('Input section updated')

        return result

    def _build_calculator_arguments(self):
        request = self.request
        request.json_d4f = {}
        json_data_list = [(key, value) for key, value in request.input_form.data.items()]
        i = 0

        while i < len(json_data_list):
            name = json_data_list[i][0]
            value = json_data_list[i][1]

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
            elif request.input_form.schema_to_function[i]['type'] in ('tbl', 'kv'):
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
                                request.json_d4f[name] = parsed if isinstance(parsed, dict) else {'columns': [],
                                                                                                  'data': []}
                            except Exception:
                                logger.warning("Invalid posted qtbl payload for %s; using empty table dict", name)
                                request.json_d4f[name] = {'columns': [], 'data': []}
                else:
                    request.json_d4f[name] = None
                if request.input_form.schema_to_function[i]['type'] == 'kv' and request.json_d4f[name] is not None:
                    request.json_d4f[name] = qtbl_to_dict(request.json_d4f[name])
            elif request.input_form.schema_to_function[i]['type'] == 'c' and request.input_form.schema[i][
                'type'] == 'qty':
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
                'parts'] > 1:
                skip_to = i + request.input_form.schema_to_function[i]['parts'] * 2 - 1
                strq = f'{json_data_list[i][1]} {json_data_list[i + 1][1]}'
                for j in range(i + 2, skip_to + 1, 2):
                    strq += f', {json_data_list[j][1]} {json_data_list[j + 1][1]}'
                request.json_d4f[name] = strq
                i = skip_to
            elif request.input_form.schema_to_function[i]['type'] in ['file', 'image']:
                request.json_d4f[name] = value
            i += 1

        return request.json_d4f

    def _execute_calculator(self, arg_dict=None):
        request = self.request
        request.times['execution mode'] = gs['execution_mode']
        request.times['func starts'] = time.time()
        if arg_dict is None:
            arg_dict = {}
        arg_dict2run = arg_dict.copy()

        try:
            unflat_args = QFuncArgs(flat=arg_dict2run).nested
            apply_persistent_request_prefs(request)
            pref = request.pref
            timeout = pref.get('execution_timeout', 60)
            try:
                timeout = float(timeout)
            except (TypeError, ValueError):
                timeout = 60
            timeout = min(900, max(1, int(timeout)))
            result = execute_calculator_function(
                self.func_id, unflat_args, timeout=timeout, pref=pref, request=request)

            fs = request.fs
            fs.remember = fs.remember and request.json_doc['info']['remember']
            if fs.remember and pref.get('memory', 7) > 0:
                QMem.setf(self.func_id, arg_dict)
        except Exception as e:
            request.fs.mark_failed()
            if settings.DEBUG:
                traceback.print_exc()
            result = qerror(f'Error (FCBN): {e}')
        request.times['func (ms)'] = int((time.time() - request.times['func starts']) * 1000)
        return arg_dict, result

    def _prepare_expression(self, json_data_type):
        request = self.request
        request.json_doc['fxpr'] = ''
        if request.json_doc['info']['xpr']:
            max_table_cells = request.pref.get('xpr_max_table_cells', qconst.TABLE_MAX_CELLS_XPR)
            if self._has_large_dataframe(request.json_d4f, max_table_cells):
                request.json_doc['fxpr'] = ''
                request.json_doc['info']['xpr'] = False
            else:
                request.json_doc['fxpr'] = fxpr_from_json(self.func_id, request.json_d4f, json_data_type)
            if request.json_doc['fxpr'] == '':
                request.json_doc['info']['xpr'] = False
        if request.json_doc['fxpr']:
            request.json_doc['floop'] = xpr2loop(request.json_doc['fxpr'])
        if request.json_doc['info']['url']:
            request.json_doc['furl'] = furl_from_json(self.func_id, request.json_d4f, json_data_type)
            if request.json_doc['furl'] == '':
                request.json_doc['info']['url'] = False

        logger.note("CAL: Calculate clicked | user=%s | ip=%s | func=%s", user_name(request),
                    user_ip(request), self.func_id)

    def _run_calculation(self):
        request = self.request
        self._build_calculator_arguments()
        _, result = self._execute_calculator(request.json_d4f)
        json_data_type = {fld['name']: fld['type'] for fld in request.input_form.schema}
        if request.fs.cmd == CalcCommand.CALCULATE:
            self._prepare_expression(json_data_type)
        return result

    def _save_input(self):
        request = self.request
        self._build_calculator_arguments()
        QSave.clear()
        QSave.setp({'function': self.func_id, 'input': request.json_d4f})
        return qinfo('Input data can be saved to file now')

    def _save_variant(self):
        request = self.request
        fs = request.fs
        self._build_calculator_arguments()
        data = {'function': self.func_id, 'input': request.json_d4f, 'description': fs.var_title}
        cur_user_name = user_name(request)
        var_id = fs.variant if fs.cmd == CalcCommand.SAVE_VARIANT and cur_user_name == fs.var_owner else 0
        if is_loggedin(request) and request.token and cur_user_name != fs.var_owner:
            if not request.token_state:
                QInput.save_shared_cal(self.func_id, request.token, check_only=False)
        fs.variant = QInput.set_variant(self.func_id, var_id, data)
        outcome = 'saved' if var_id > 0 else 'created, refresh and click on [Display variants] to see'
        return qinfo(f"Input variant #{fs.variant} is {outcome}")

    def _run_command_hook(self):
        request = self.request
        command_meta_func = self.func_id + '__command'
        if not hook_available(request, command_meta_func):
            request.fs.mark_failed()
            return qerror(f'{command_meta_func}: not found')

        command_meta_callback = QCals.addr(command_meta_func)
        self._build_calculator_arguments()
        func_kwargs = QFuncArgs(flat=request.json_d4f.copy()).nested
        button_action = ButtonAction(request.hook_ctx.cmd, request.hook_ctx.extra)
        return call_meta_function(command_meta_func, command_meta_callback, request.hook_ctx, button_action,
                                  func_kwargs)

    def _modify_input(self):
        request = self.request
        modify_message = getattr(request, '_modify_message', None)
        if isinstance(modify_message, (qerror, qwarn, qinfo)):
            return modify_message
        if request.fs.extra.get('reload'):
            return ''
        return qinfo('Input section updated')
