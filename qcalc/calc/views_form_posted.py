# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha
"""Posted-value parsing, preservation, and reload-trigger helpers."""

import json
import logging
from typing import get_args

from django.core.exceptions import ValidationError
from django.forms import CheckboxInput, forms
from qconst import TOK_INDEX_SEP, TOK_PART_UOM, TOK_UOM
from qcore import QFile, QFieldHandler, convert_to_type, qerror, qinfo, qmap, qtable, qtbl, qwarn, qlist_types, csv2df
from qutil import fchoices
from calc import QKeep
from .mod_hookctx import ButtonAction
from .mod_mfunc import call_meta_function
from .qcatalog.mod_qcals import QCals

logger = logging.getLogger(__name__)


def process_posted_modifications(request, func_id, fargs, fanns):
    """Run one modify hook for all fields targeted by the callback button."""
    if request.method != 'POST' or request.fs.cmd != 'modify_input':
        return {}

    action = ButtonAction(request.hook_ctx.cmd, request.hook_ctx.extra)
    targets = action.targets
    if not targets:
        return {}

    modify_meta_func = func_id + '__modify'
    if not QCals.func_exists(modify_meta_func):
        return {}

    values = {}
    for arg_name in targets:
        if arg_name not in fargs:
            continue
        sig_type = fanns.get(arg_name, '')
        if sig_type in qlist_types:
            item_types = get_args(sig_type)
            item_type = item_types[0] if item_types else qlist_types[sig_type][1]
            values[arg_name] = [
                _convert_posted_list_item(value, item_type)
                for value in _posted_list_values(request.POST, arg_name)
            ]
            continue
        raw = request.POST.get(arg_name)
        if raw is None:
            values[arg_name] = convert_to_type(raw, sig_type)
        else:
            # | Keep the explicit type as a fallback for contexts constructed outside the request builder.
            values[arg_name] = request.hook_ctx.posted_value(arg_name, sig_type, raw)

    if not values:
        return {}

    try:
        callback = QCals.addr(modify_meta_func)
        result = call_meta_function(modify_meta_func, callback, request.hook_ctx, action, dict(values))
    except Exception as exc:
        request._modify_message = qerror(f'Error (MOD): {exc}')
        return values

    if isinstance(result, (qerror, qwarn, qinfo)):
        request._modify_message = result
        return values
    if not isinstance(result, dict):
        message = f'{modify_meta_func} must return a field-value dictionary or a message'
        logger.error("Meta function contract violation: %s", message)
        request._modify_message = qerror(message)
        return values

    unexpected = set(result) - set(values)
    if unexpected:
        names = ', '.join(sorted((repr(name) for name in unexpected)))
        message = f'{modify_meta_func} returned values for untargeted fields: {names}'
        logger.error("Meta function contract violation: %s", message)
        request._modify_message = qerror(message)
        return values

    invalid_lists = [name for name, value in result.items()
                     if fanns.get(name, '') in qlist_types and not isinstance(value, (list, tuple))]
    if invalid_lists:
        names = ', '.join(sorted((repr(name) for name in invalid_lists)))
        message = f'{modify_meta_func} must return a list for list fields: {names}'
        logger.error("Meta function contract violation: %s", message)
        request._modify_message = qerror(message)
        return values

    result = {name: list(value) if fanns.get(name, '') in qlist_types and isinstance(value, tuple) else value
              for name, value in result.items()}
    values.update(result)
    return values


def _posted_list_values(post_data, arg_name):
    """Return a dynamic list field's posted items in numeric field order."""
    indexed_names = []
    prefix = arg_name + TOK_INDEX_SEP
    for name in post_data.keys():
        if name == arg_name:
            indexed_names.append((-1, name))
        elif name.startswith(prefix):
            index = name[len(prefix):]
            if index.isdigit():
                indexed_names.append((int(index), name))
    return [post_data.get(name) for _, name in sorted(indexed_names)]


def _convert_posted_list_item(value, item_type):
    try:
        return convert_to_type(value, item_type, strict=True)
    except Exception:
        return value


def process_posted_argument(request, func_id, sig_type, arg_name, arg_value):
    if request.method != 'POST':
        return arg_value

    fs = request.fs

    # | process qlist fields data into an array
    # | number of list items will determine number of fields required
    if sig_type in qlist_types and fs.cmd != 'load_input':
        # | not loading list from json input file
        arg_value = _posted_list_values(request.POST, arg_name)
        if func_id == 'collect':
            QKeep.setp1('count', len(arg_value))
    elif sig_type in (qtable, qtbl, qmap) and fs.cmd == 'load_table' and arg_name == fs.extra.get('to', ''):
        # | loading table from csv file
        from_fld = fs.extra.get('from', 'from')
        mode_fld = fs.extra.get('mode', 'mode')
        delimiter_fld = fs.extra.get('delimiter', 'delimeter')
        quoting_fld = fs.extra.get('quoting', 'quoting')
        url_fld = fs.extra.get('url', 'url')
        mode = request.POST.get(mode_fld, 'URL')
        delimiter = request.POST.get(delimiter_fld, ',')
        quoting = request.POST.get(quoting_fld, '1')
        url = request.POST.get(url_fld, '').strip()
        if mode == 'File':
            qf = QFile.from_request(request, from_fld)
            df = csv2df(qf.txt_buf(), delimiter, quoting) if qf else None
        elif mode == 'URL' and url:
            df = csv2df(url, delimiter, quoting)
        else:
            df = None
        if df is not None:
            # | qtbl never receives the DataFrame itself, only plain column/data
            arg_value = df if sig_type == qtable else {'columns': df.columns.tolist(), 'data': df.values.tolist()}
        else:
            arg_value = {'columns': [], 'data': [[]]}
    # | return modified arg_value
    return arg_value


# | simple field types whose posted value can be shown again after a modify_input post
_POSTED_TEXT_TYPES = frozenset({'text', 'char', 'textarea', 'textedit', 'codeedit', 'url', 'uom', 'uomx'})

_POSTED_NUMBER_TYPES = {'integer': int, 'float': float}


def preserve_posted_form_values(request, cid=''):
    # | a modify_input or load_* button post rebuilds the form from the default values, so what the user has typed
    # | in the fields not modified by the command would be lost. Show the posted value of simple fields again.
    # | tables, lists and select2 fields are not covered (select2 already shows its posted value)
    # | extra['cmd'] tells a button post from opening a saved input file, which is also a load_input post
    extra = request.fs.extra
    if request.method != 'POST' or request.fs.cmd not in ('modify_input', 'load_input', 'load_table') or not extra.get(
        'cmd'):
        return
    modified = (set(extra.get('args', [])) | set(extra.get('kwargs', {})) |
                set(extra.get('reset', [])) | {extra.get('to')})
    file_fields = None
    for fld in request.input_form.schema:
        name, ftype = fld['name'], fld['type']
        if name in modified or fld.get('disabled'):
            continue
        if ftype in ('checkbox', 'boolean'):  # | an unchecked box is not posted at all
            value = CheckboxInput().value_from_datadict(request.POST, request.FILES, name)
        elif ftype in ('choice', 'radio', 'multiplechoice'):
            offered = [str(v) for v, _ in
                       fchoices(fld.get('choices'))]  # | values that are no longer offered are dropped
            picked = [v for v in request.POST.getlist(name) if v in offered]
            if ftype == 'multiplechoice':  # | nothing selected is not posted at all
                value = picked
            elif picked:
                value = picked[-1]
            elif offered and str(fld['initial']) not in offered:  # | the current value (e.g. remembered) is gone too
                value = offered[0]  # | what a select shows when nothing valid is selected
            else:
                continue
        elif ftype in ('file', 'image'):
            uploaded_file = request.FILES.get(name)
            if uploaded_file is None:
                continue
            if file_fields is None:
                form_class = create_dynamic_form_class(
                    request.json_doc['name'],
                    request.input_form.schema,
                    cid,
                    request.input_form.schema_to_function,
                    request.POST.dict(),
                    request.json_doc['info']['proper'],
                )
                file_fields = form_class.base_fields
            try:
                uploaded_file.seek(0)
                file_fields[name].clean(uploaded_file)
            except ValidationError as exc:
                errors = getattr(request, '_posted_file_errors', {})
                errors[name] = exc.messages
                request._posted_file_errors = errors
                continue
            finally:
                uploaded_file.seek(0)
            value = QFile(name, uploaded_file)
        elif name not in request.POST:
            continue
        elif ftype in _POSTED_TEXT_TYPES:
            value = request.POST[name]
        elif ftype in _POSTED_NUMBER_TYPES:
            try:
                value = _POSTED_NUMBER_TYPES[ftype](request.POST[name]) if request.POST[name].strip() else None
            except ValueError:
                continue  # | keep the current value
        else:
            continue
        fld['initial'] = value
        request.input_form.data[name] = value


def resolve_input_value_layers(fargs, remembered, var_url_kwargs):
    # | the starting value of each field: the function arguments (which already hold the layers below), then the
    # | remembered input, then the saved variant or url values. A new dict, the arguments are not changed.
    resolved = {**fargs, **remembered}
    for name in list(resolved):
        if name in var_url_kwargs:
            v = var_url_kwargs[name]
            if isinstance(v, str) and v == '-':
                pass  # | value is - so keep the value of the lower layers
            elif isinstance(v, str) and v == '--':
                resolved[name] = ''  # | value is -- so assign empty value
            else:
                resolved[name] = v  # | value is specified in url (or in a saved variant)
        elif '---' in var_url_kwargs:
            resolved[name] = ''  # | if a key is --- in url, assign empty value instead of the value of the lower layers
    return resolved


def add_input_reload_triggers(request, func_id):
    # | a field named in the 'reload' section of __info rebuilds the input section when its value changes.
    # | {'field': {'fields': [...]}}: the listed fields are reset to their default values, the other fields keep
    # | what the user has typed. A quantity in the list stands for all its inputs (value and unit parts).
    # | The post is the same as the one of a callback_button(), see q11423 and q11421 for what the server does.
    # | A quantity is posted as a value and a unit input, so the unit input gets the same trigger.
    reload = request.json_doc['info'].get('reload') or {}
    for fld in request.input_form.schema:
        rdata = reload.get(fld.get('name'))
        if rdata is None:
            continue
        reset = []
        for name in rdata.get('fields', []):
            for item in [name, *(u.get('name') for u in get_quantity_unit_fields(request, name))]:
                if item not in reset:
                    reset.append(item)
        extra = {'cmd': 'modify_input', 'args': [], 'kwargs': {}, 'reload': True, 'reset': reset}
        trigger = {
            'hx-post': f'/calc/{func_id}/?part=2',
            'hx-trigger': 'change',
            'hx-target': 'closest form',
            'hx-swap': 'innerHTML',  # | must be explicit, the form itself has hx-swap="outerHTML"
            'hx-vals': json.dumps({
                'qcalc_action': json.dumps(extra, separators=(',', ':')),
                'qcalc_structural_cmd': '1',
            }),
            'data-interactive-ignore': 'true',  # | no automatic calculation while the form is rebuilt
        }
        for target in [fld, *get_quantity_unit_fields(request, fld.get('name', ''))]:
            target.setdefault('attrs', {}).update(trigger)


def get_quantity_unit_fields(request, name):
    # | the unit inputs generated for a quantity field: name_uom, name_part_uom, name__2_part_uom
    units = []
    for fld in request.input_form.schema:
        child = fld.get('name', '')
        if child == name or not str(fld.get('type', '')).startswith('uom') or not child.startswith(name):
            continue
        rest = child[len(name):]
        if rest in (TOK_UOM, TOK_PART_UOM) or (
            rest.startswith(TOK_INDEX_SEP) and rest.endswith((TOK_UOM, TOK_PART_UOM))):
            units.append(fld)
    return units


def consume_posted_action_payload(request):
    fs = request.fs  # | the command payload was read by FormFlowState.from_request()
    if request.method == 'POST' and fs.extra_posted:
        request.POST._mutable = True
        request.POST['extra'] = ""  # reset the extras
        if 'qcalc_action' in request.POST:
            request.POST['qcalc_action'] = ""
        for name in fs.extra.get('reset', []):  # | fields reset by a 'reload' trigger show their defaults
            request.POST.pop(name, None)
    return


def create_dynamic_form_class(sname, json_schema, cid, json_s2f, post_data, proper_dict):
    # | Create "DynaForm" from database stored json_schema
    fh = QFieldHandler(sname, json_schema, cid, json_s2f, post_data, proper_dict)
    return type('DynaForm', (forms.Form,), fh.formfields)
