# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha

from calc import QMem, QPref, QCache, QKeep, QSave, QInput
from .mod_cutil import *
from qutil import HtmxHttpRequest, user_name, is_loggedin, user_ip, fchoices
from qcore import csv2df, cell_count
from qcore import qhidex, qtable, qtbl, qmap, qtbl_to_dict, QFile, qlist_types, QFieldHandler, QEncoderBase, QJField, \
    convert_to_type, \
    qinfo, qerror, qwarn
import json
from .mod_mfunc import func_meta, COMBINE_FINF, qfunc, q0164_execute_qfunc, QFuncArgs
from .mod_hookctx import HookContext
import pandas as pd
from qvars import qc_gpref as gs
from .mod_prefs import apply_persistent_request_prefs, serialize_persistent_request_prefs
from qconst import TOK_UOM, TOK_PART_UOM, TOK_ID_PREFIX, TOK_FIELD_SEP, TOK_INDEX_SEP
from django.conf import settings
from django.forms import forms, CheckboxInput
from django.http import JsonResponse
import time
import logging
import traceback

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


def q11429_func_to_form_schema(request: HtmxHttpRequest, func_addr, func_id, cid, var_url_kwargs):  # req
    cache_def = QCache.get_data(func_id) if gs['schema_cache'] else None

    if cache_def is None:
        fargs, fanns, finfs = func_meta(func_addr, func_id)
        cache_def = {'fargs': fargs, 'fanns': fanns, 'finfs': finfs}
        if gs['schema_cache']:
            QCache.set_data(func_id, cache_def)  # | save only if form elements data are static
            if 'upload_image' in fargs:
                assert fargs['upload_image'] is None
    else:
        fargs = cache_def['fargs']
        fanns = cache_def['fanns']
        finfs = cache_def['finfs']
        if 'upload_image' in fargs:
            assert fargs['upload_image'] is None

    # | __info() 'recall': False turns the recall off, before the context is built so that ctx.recall agrees
    request.fs.recall = bool(request.fs.recall and request.json_doc['info'].get('recall', True))
    # | one read-only context for all per-request hooks, built before q11421 blanks POST['extra']
    ctx = HookContext.from_request(request, func_id, cid, var_url_kwargs)
    remembered = {}
    if request.fs.recall and QPref.getp1('memory') > 0:  # | recall and request is not None
        # | the fields a 'reload' trigger resets take their default values, not the remembered ones
        reset = ctx.extra.get('reset') or []
        remembered = {k: v for k, v in (QMem.getf(func_id) or {}).items() if k not in reset and k in fargs}

    # | start callback point __input (q11429, views_form_data.py, line 37)
    # | func__input(ctx)
    # | modify initial input values
    # | ctx.resolved() does not contain the values __input() returns, they are the layer 3 below
    input_meta_func = func_id + '__input'
    if QCals.func_exists(input_meta_func):
        input_meta_callback = QCals.addr(input_meta_func)  # (ctx)
        defa_input = input_meta_callback(
            ctx.with_resolved(q11425_form_data_resolve_layers(fargs, remembered, var_url_kwargs)))
        if defa_input:  # | precedence: 1. __info < 2 .json (q1141_read_func_meta) < 3. __input
            fargs.update(defa_input)
    # | end exit point

    if remembered:
        # | precedence: 1. __info < 2 .json < 3. __input < 4. memory
        fargs.update(remembered)  # | user's previous input from memory

    # | precedence: ... < 4. memory < (5. var_kwargs < 6. url_kwargs) i.e. var_url_kwargs, the other hooks see it all
    # | resolved again, not reused from the __input call above: fargs now holds the values __input() returned (layer 3),
    # | which __input() itself must not see, so the two results differ whenever __input() returns something
    resolved = q11425_form_data_resolve_layers(fargs, {}, var_url_kwargs)
    request.hook_ctx = ctx.with_resolved(resolved)

    for key in COMBINE_FINF:
        if key in finfs:
            if key in request.json_doc['info']:
                if isinstance(request.json_doc['info'][key], dict):
                    request.json_doc['info'][key].update(finfs[key])
                else:
                    request.json_doc['info'][key] = finfs[key]
            else:
                request.json_doc['info'][key] = finfs[key]

    # | start callback point __schema (q11429, views_form_data.py)
    # | func__schema(ctx)
    # | per-request override of schema properties e.g. choices, evaluated on every form build (not cached)
    schema_meta_func = func_id + '__schema'
    if QCals.func_exists(schema_meta_func):
        schema_meta_callback = QCals.addr(schema_meta_func)  # (ctx)
        info_schema = request.json_doc['info']['schema']
        for name, meta in (schema_meta_callback(request.hook_ctx) or {}).items():
            # | new dict, so that the (cached) __info dicts are never mutated
            info_schema[name] = {**info_schema.get(name, {}), **meta}
    # | end exit point

    # print(fargs, fanns, finfs,request.json_doc['info'])
    request.json_schema = []  # schema for form
    request.json_data = {}  # data for form
    request.json_s2f = []  # schema to function

    q11421_get_extra_form_data_posted(request)

    id_prefix = f'{TOK_ID_PREFIX}{cid}{TOK_FIELD_SEP}'
    i = 0  # | field, can be greater than argument
    iarg = 0  # | argument
    for arg_name, arg_value in fargs.items():
        # | arg_name by default has the default value
        # | name = arg_name
        # | --------------------------------------------
        # | static initial value or initial empty value, precedence: see above
        arg_value = resolved[arg_name]
        # | --------------------------------------------
        # sig_type = params[iarg].annotation
        if arg_name.endswith('--@'):
            sig_type = qfunc  # | qhide w/o s2f='x' don't ignore - has to run func()
        elif arg_name.endswith('--#'):
            sig_type = qhidex  # | qhide but s2f='x' ignore
        else:
            sig_type = fanns.get(arg_name, '')
        # | --------------------------------------------
        arg_value = q11422_form_data_modify_after_post(
            request, func_id, sig_type, arg_name, arg_value)
        # | assign type to determine the behavior
        inf_type, inf_initial, inf_class = schema_type_initial_class(request, arg_name)
        # | __info/initial gets less precedence
        # | precedence: 1. __info < 2 .json < 3. __input < 4. memory < (5. var_kwargs < 6. url_kwargs) i.e. var_url_kwargs < 7. posted value
        arg_type = sig_type if sig_type else inf_type
        arg_value = arg_value if arg_value is not None else inf_initial
        if arg_type in [qtable, 'qtable', qtbl, 'qtbl', qmap]:
            if request.fs.cmd == 'edit':
                inf_class = 'table-in'
            elif request.fs.cmd == 'display':
                inf_class = 'table-out'
        parent_index = i
        qjf = QJField(arg_name, arg_type, arg_value, id_prefix, False, inf_class)
        if qjf.s2f['type'] != 'c':  # not composite field
            request.json_schema.append(qjf.jf)
            request.json_s2f.append(qjf.s2f)
            request.json_c4f.update(qjf.c4f)
            request.json_doc['info'].update(qjf.doc_info)
            request.json_data[qjf.name] = request.json_schema[i]['initial']  # same as qjf.jf['initial']
            for qjf in qjf.jf_ex:
                i += 1
                request.json_schema.append(qjf.jf)
                request.json_s2f.append(qjf.s2f)
                request.json_doc['info'].update(qjf.doc_info)
                request.json_data[qjf.name] = request.json_schema[i]['initial']
        else:
            qjc = {}
            request.json_schema.append(qjf.jf)
            request.json_s2f.append(qjf.s2f)
            request.json_c4f.update(qjf.c4f)
            request.json_doc['info'].update(qjf.doc_info)
            request.json_data[qjf.name] = qjf.jf['initial']
            for qjf in qjf.jf_ex:
                qjc[qjf.name] = qjf.jf
            request.json_schema[parent_index]['comp'] = qjc

        if arg_name in request.json_doc['info']['schema']:
            for key in request.json_doc['info']['schema'][arg_name]:
                if key not in ['attrs', 'type', 'initial']:
                    request.json_schema[parent_index][key] = request.json_doc['info']['schema'][arg_name][key]
                elif key == 'attrs':
                    for attr in request.json_doc['info']['schema'][arg_name]['attrs']:
                        if attr != 'class':  # class already handled
                            request.json_schema[parent_index]['attrs'][attr] = \
                                request.json_doc['info']['schema'][arg_name]['attrs'][attr]
                # | else:
                # |    # 'type' and 'initial' are already considered
                # |    pass
            if 'button' in request.json_schema[parent_index]:  # | the button posts to this calculator
                request.json_schema[parent_index]['button_func'] = func_id

        # | propagate readonly from a qty parent to generated child fields, whether they are
        # | nested under comp or emitted as sibling schema entries such as tin_size_uom
        parent_attrs = request.json_schema[parent_index].get('attrs', {})
        if parent_attrs.get('readonly', False):
            parent_name = request.json_schema[parent_index].get('name')
            for child_meta in request.json_schema:
                child_name = child_meta.get('name')
                if not child_name or child_name == parent_name:
                    continue
                if child_name.startswith(parent_name + TOK_INDEX_SEP) and (
                    TOK_UOM in child_name or TOK_PART_UOM in child_name):
                    child_meta.setdefault('attrs', {})
                    child_meta['attrs']['readonly'] = True
                elif child_name.endswith(TOK_UOM) and child_name.startswith(parent_name):
                    child_meta.setdefault('attrs', {})
                    child_meta['attrs']['readonly'] = True

            if 'comp' in request.json_schema[parent_index]:
                for child_name, child_meta in request.json_schema[parent_index]['comp'].items():
                    if child_name.endswith(TOK_UOM) or child_name.endswith(TOK_PART_UOM) or TOK_PART_UOM in child_name:
                        child_meta.setdefault('attrs', {})
                        child_meta['attrs']['readonly'] = True

        # related - initial values
        for key in request.json_doc['info']['related']:
            rdata = request.json_doc['info']['related'][key]
            if 'fields' in rdata:
                if arg_name in rdata['fields']:
                    request.json_schema[parent_index]['type'] = 'rchoice'
                    rdata['fields'][arg_name] = request.json_data[arg_name]

        i += 1  # field
        iarg += 1  # argument
    q11423_form_data_apply_posted(request)
    q11424_form_data_add_reload_triggers(request, func_id)
    return


def q11422_form_data_modify_after_post(request, func_id, sig_type, arg_name, arg_value):
    fs = request.fs
    if request.method == 'POST':
        # | process qlist fields data into an array
        # | number of list items will determine number of fields required
        if sig_type in qlist_types and fs.cmd not in ['load']:
            # | not loading list from json input file
            new_arg_value = []
            for arg in request.POST.keys():
                if arg.startswith(arg_name + TOK_INDEX_SEP) or arg == arg_name:
                    new_arg_value.append(request.POST.get(arg))
            arg_value = new_arg_value
            if func_id == 'collect':
                QKeep.setp1('count', len(arg_value))
        elif sig_type in (qtable, qtbl, qmap) and fs.cmd == 'load' and arg_name == fs.extra.get('to', ''):
            # | loading table from csv file
            from_fld = fs.extra['from']
            delimiter_fld = fs.extra.get('delimiter', 'delimeter')
            quoting_fld = fs.extra.get('quoting', 'quoting')
            url_fld = fs.extra.get('url', 'url')
            delimiter = request.POST.get(delimiter_fld, ',')
            quoting = request.POST.get(quoting_fld, '1')
            url = request.POST.get(url_fld, ',')
            if request.FILES and from_fld in request.FILES:
                fdata = request.FILES[from_fld]
                qf = QFile(from_fld, fdata)
                df = csv2df(qf.txt_buf(), delimiter, quoting)
            elif url:
                df = csv2df(url, delimiter, quoting)
            else:
                df = None
            if df is not None:
                # | qtbl never receives the DataFrame itself, only plain column/data
                arg_value = df if sig_type == qtable else {'columns': df.columns.tolist(), 'data': df.values.tolist()}
        elif fs.cmd == '__modify' and (
            arg_name in fs.extra.get('args', []) or arg_name in fs.extra.get('kwargs', {})):
            # | start callback point __modify (q11422, views_form_data.py, line 197)
            # | func__modify(ctx, arg_name, arg_value, action)
            # | modify input value of a specific argument after posting
            modify_meta_func = func_id + '__modify'
            if QCals.func_exists(modify_meta_func):
                modify_meta_callback = QCals.addr(modify_meta_func)  # (ctx, arg_name, new_arg_value, action)
                raw = request.POST.get(arg_name)
                if raw is None:  # | not posted, e.g. an unchecked box: keep the plain conversion
                    new_arg_value = convert_to_type(raw, sig_type)
                else:  # | a quantity is joined from its value and unit inputs, a bad value stays the posted text
                    new_arg_value = request.hook_ctx.posted_as(arg_name, sig_type, raw)
                action = fs.extra.get('kwargs', {}).get(arg_name, '')
                try:
                    result = modify_meta_callback(request.hook_ctx, arg_name, new_arg_value, action)
                    if isinstance(result, (qerror, qwarn, qinfo)):
                        request._modify_message = result
                        return new_arg_value
                    arg_value = result
                except Exception as e:
                    logger.error(f">>> FDM: {e}")
                    arg_value = new_arg_value
                    # | end exit point
    # return modified arg_value
    return arg_value


# | simple field types whose posted value can be shown again after a '__modify' post
_POSTED_TEXT_TYPES = frozenset({'text', 'char', 'textarea', 'textedit', 'codeedit', 'url', 'uom', 'uomx'})
_POSTED_NUMBER_TYPES = {'integer': int, 'float': float}


def q11423_form_data_apply_posted(request):
    # | a '__modify' or 'load' button post rebuilds the form from the default values, so what the user has typed
    # | in the fields not modified by the command would be lost. Show the posted value of simple fields again.
    # | tables, files, lists and select2 fields are not covered (select2 already shows its posted value)
    # | extra['cmd'] tells a button post from opening a saved input file, which is also a 'load' post
    extra = request.fs.extra
    if request.method != 'POST' or request.fs.cmd not in ('__modify', 'load') or not extra.get('cmd'):
        return
    modified = (set(extra.get('args', [])) | set(extra.get('kwargs', {})) |
                set(extra.get('reset', [])) | {extra.get('to')})
    for fld in request.json_schema:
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
        request.json_data[name] = value


def q11425_form_data_resolve_layers(fargs, remembered, var_url_kwargs):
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


def q11424_form_data_add_reload_triggers(request, func_id):
    # | a field named in the 'reload' section of __info rebuilds the input section when its value changes.
    # | {'field': {'fields': [...]}}: the listed fields are reset to their default values, the other fields keep
    # | what the user has typed. A quantity in the list stands for all its inputs (value and unit parts).
    # | The post is the same as the one of a callback_button(), see q11423 and q11421 for what the server does.
    # | A quantity is posted as a value and a unit input, so the unit input gets the same trigger.
    reload = request.json_doc['info'].get('reload') or {}
    for fld in request.json_schema:
        rdata = reload.get(fld.get('name'))
        if rdata is None:
            continue
        reset = []
        for name in rdata.get('fields', []):
            for item in [name, *(u.get('name') for u in q11426_form_data_qty_unit_fields(request, name))]:
                if item not in reset:
                    reset.append(item)
        extra = {'cmd': '__modify', 'args': [], 'kwargs': {}, 'reload': True, 'reset': reset}
        trigger = {
            'hx-post': f'/calc/{func_id}/?part=2',
            'hx-trigger': 'change',
            'hx-target': 'closest form',
            'hx-swap': 'innerHTML',  # | must be explicit, the form itself has hx-swap="outerHTML"
            'hx-vals': json.dumps({'extra': extra, 'qcalc_structural_cmd': '1'}),
            'data-interactive-ignore': 'true',  # | no automatic calculation while the form is rebuilt
        }
        for target in [fld, *q11426_form_data_qty_unit_fields(request, fld.get('name', ''))]:
            target.setdefault('attrs', {}).update(trigger)


def q11426_form_data_qty_unit_fields(request, name):
    # | the unit inputs generated for a quantity field: name_uom, name_part_uom, name__2_part_uom
    units = []
    for fld in request.json_schema:
        child = fld.get('name', '')
        if child == name or not str(fld.get('type', '')).startswith('uom') or not child.startswith(name):
            continue
        rest = child[len(name):]
        if rest in (TOK_UOM, TOK_PART_UOM) or (
            rest.startswith(TOK_INDEX_SEP) and rest.endswith((TOK_UOM, TOK_PART_UOM))):
            units.append(fld)
    return units


def q11421_get_extra_form_data_posted(request):
    fs = request.fs  # | cmd and extra were read from the request by FormState.from_request()
    if request.method == 'POST' and fs.extra_posted:
        request.POST._mutable = True
        request.POST['extra'] = ""  # reset the extras
        for name in fs.extra.get('reset', []):  # | fields reset by a 'reload' trigger show their defaults
            request.POST.pop(name, None)
    return


def q11440b_get_saved_io(_request):
    result = QSave.getp()  # Saving: STEP 2 of 2 (return json_d4f to javascript)
    return JsonResponse(result, encoder=QEncoderBase)


def q11449_form_data_postprocess_and_run(request, func_id):  # cid
    result = ''
    fs = request.fs

    # For calculate/run, surface form validation errors immediately.
    # Without this early guard, cmd='' invalid posts bypass processing and
    # silently return an empty result.
    if request.method == 'POST' and fs.cmd in ['', 'run', 'step2'] and not request.json_doc['clean']:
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

    if ((request.method == 'POST' and request.json_doc['clean']) or
        fs.cmd in ['run', 'save_io', '__modify',
                   'save_input', 'save_var', 'create_var', 'display_var', 'display_xmp']):
        try:
            # replace json_data with cleaned data
            request.json_data = request.context['input']['data']

            # related - update values from input
            for key in request.json_doc['info']['related']:
                rdata = request.json_doc['info']['related'][key]
                for name in rdata['fields']:
                    rdata['fields'][name] = request.json_data[name]

            # at this point context data and json_data both are same cleaned data
            if request.FILES:
                for ffld, fdata in request.FILES.items():
                    request.json_data[ffld] = QFile(ffld, fdata)

            if fs.cmd in ['', 'run', 'save_io']:  # | POST: Usually excute the function and calculate
                q11441_data_for_function(request)
                # ic('before', request.json_d4f)
                arg_dict, result = q11442_func_call_by_name(request, func_id, request.json_d4f)
                json_data_type = {fld['name']: fld['type'] for fld in request.json_schema}
                # print('json_data_type', json_data_type)
                if fs.cmd in ['', 'run']:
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
            elif fs.cmd == 'save_input':
                # | POST/GET: Save input
                q11441_data_for_function(request)
                QSave.clear()
                QSave.setp({'function': func_id, 'input': request.json_d4f})
                # | Saving: STEP 1 of 2 (save json_d4f to server)
                result = qinfo('Input data can be saved to file now')
            elif fs.cmd in ['save_var', 'create_var']:
                # | POST/GET: Save input in DB
                q11441_data_for_function(request)
                # | Saving: STEP 1 of 2 (save json_d4f to server)
                json = {'function': func_id, 'input': request.json_d4f, 'description': fs.var_title}
                # | if current variant is owned by the current user then save to same variant
                # | else create a new variant even if cmd is 'save_var'
                cur_user_name = user_name(request)
                var_id = fs.variant if fs.cmd == 'save_var' and cur_user_name == fs.var_owner else 0
                if is_loggedin(request) and request.token and cur_user_name != fs.var_owner:
                    if not request.token_state:
                        QInput.save_shared_cal(func_id, request.token, check_only=False)
                fs.variant = QInput.set_variant(func_id, var_id, json)
                result = qinfo(
                    f"Input variant #{fs.variant} is "
                    f"{'saved' if var_id > 0 else 'created, refresh and click on [Display variants] to see'}"
                )
            elif fs.cmd == 'open':
                # | POST: data from file
                result = qinfo('Input data is entered from file')
            elif fs.cmd == 'display_var':
                # | GET: data from variant
                result = qinfo('Input data is entered from variant')
            elif fs.cmd == 'display_xmp':
                # | GET: data from example
                result = qinfo('Input data is entered from example')
            elif fs.cmd == '__command':
                # | start callback point __command (q11449, views_form_data.py, line 279)
                # | func__command(ctx, func_kwargs)
                # | perform action or validate input values after posting
                command_meta_func = func_id + '__command'
                if QCals.func_exists(command_meta_func):
                    command_meta_callback = QCals.addr(command_meta_func)  # (ctx, func_kwargs)
                    q11441_data_for_function(request)
                    arg_dict2run = request.json_d4f.copy()
                    func_kwargs = QFuncArgs(flat=arg_dict2run).nested
                    result = command_meta_callback(request.hook_ctx, func_kwargs)
                else:
                    result = qerror(f'{command_meta_func}: not found')
                    fs.mark_failed()
            elif fs.cmd == 'step2':
                q11441_data_for_function(request)  # | the values Calculate would pass, the function is not run
                result = qinfo('Next step')
            elif fs.cmd == '__modify':
                modify_message = getattr(request, '_modify_message', None)
                if isinstance(modify_message, (qerror, qwarn, qinfo)):
                    result = modify_message
                elif fs.extra.get('reload'):
                    result = ''  # | a 'reload' trigger only rebuilds the input section, nothing to report
                else:
                    result = qinfo('Input section updated')
            else:
                # | POST: Update input section
                result = qinfo('Input section updated')

            if request.method == 'POST' and not request.json_doc['clean']:
                fs.mark_failed()
        except Exception as e:
            fs.mark_failed()
            result = qerror(f'Error (POSTP): {e}')
    else:  # | GET and no cmd
        pass
    return result


def q11469_form_data_create_dynaform_and_fill(request, json_schema, json_data, json_s2f, json_doc, cid, mode=0):
    # | Generate html form for the created "DynaForm" from json_schema
    # | mode 0=input,1=output
    sname = json_doc['name']
    post_data = request.POST.dict() if request.method == 'POST' and mode == 0 else {}
    proper_dict = json_doc['info']['proper']
    # print('json_schema, cid, json_data', json_schema, cid, json_data)
    form_class = q11461_create_dynaform_class(sname, json_schema, cid, json_s2f, post_data, proper_dict)
    # form_class.required_css_class = 'required'
    data = json_data
    form = None
    if request.method == 'POST' and request.fs.cmd not in ['load', '__modify']:
        # ['', 'resize', 'display', 'edit', 'save']:
        if mode == 0:  # post, input
            form = form_class(request.POST)
            if form.is_valid():
                data = form.cleaned_data
                json_doc['clean'] = True
                # ic(json_data, data, request.POST.dict())
            else:  # deb@13.09.23
                # | calculation will continue with previous cleaned data
                json_doc['clean'] = False
        elif mode == 1:  # post, output
            form = form_class(data)
    elif request.method == 'POST' and request.fs.cmd in ['load', '__modify']:
        form = form_class(data)
    else:  # get, input
        form = form_class(data)
    # # print(form)
    context = {
        'data': data,
        'form': form,
        'doc': json_doc,
        'cid': cid,
        'extra': {},  # json.dumps(extra)
    }
    return context


def q11461_create_dynaform_class(sname, json_schema, cid, json_s2f, post_data, proper_dict):
    # | Create "DynaForm" from database stored json_schema
    fh = QFieldHandler(sname, json_schema, cid, json_s2f, post_data, proper_dict)
    return type('DynaForm', (forms.Form,), fh.formfields)


def schema_type_initial_class(request, arg_name):
    type_ = None
    initial = None
    class_ = ''
    if arg_name in request.json_doc['info']['schema']:
        type_ = request.json_doc['info']['schema'][arg_name].get('type', None)
        initial = request.json_doc['info']['schema'][arg_name].get('initial', None)
        class_ = request.json_doc['info']['schema'][arg_name].get('attrs', {}).get('class', '')
    return type_, initial, class_


def q11441_data_for_function(request: HtmxHttpRequest):  # , kwargs):
    """
    Prepare function kwargs from json_data() dict of field values
    In particular it combines data from qty and unit from single and multilevel
    quanity fields to form function parameter value
    """
    request.json_d4f = {}
    json_data_list = [(key, value) for key, value in request.json_data.items()]
    # print('json_data_list', json_data_list)
    i = 0

    while i < len(json_data_list):
        name = json_data_list[i][0]
        # print(name, request.json_s2f[i]['type'])
        value = json_data_list[i][1]  # take default value

        if request.json_s2f[i]['type'] == '':
            request.json_d4f[name] = value
        elif request.json_s2f[i]['type'] == 'qlist':
            arr = [value]
            fname = name
            for name, value in json_data_list:
                if name.startswith(fname + TOK_INDEX_SEP):
                    i += 1
                    arr.append(value)
            request.json_d4f[fname] = arr
        elif request.json_s2f[i]['type'] == 'table':
            # print('value', value)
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
                            # print('d4f value', value['data'], value['columns'])
                            request.json_d4f[name] = pd.DataFrame(data=value.get('data', []),
                                                                  columns=value.get('columns', []))
                        except Exception:
                            logger.warning("Invalid posted table payload for %s; using empty DataFrame", name)
                            request.json_d4f[name] = pd.DataFrame()
            else:
                request.json_d4f[name] = None
        elif request.json_s2f[i]['type'] in ('tbl', 'map'):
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
            if request.json_s2f[i]['type'] == 'map' and request.json_d4f[name] is not None:
                request.json_d4f[name] = qtbl_to_dict(request.json_d4f[name])
        elif request.json_s2f[i]['type'] == 'c' and request.json_schema[i]['type'] == 'qty':
            ln = len(value)
            parts = []
            for j in range(0, ln, 2):
                parts.append(f"{value[j]} {value[j + 1]}")
            request.json_d4f[name] = ', '.join(parts)
        elif request.json_s2f[i]['type'] == 'qty' and request.json_s2f[i]['parts'] == 1:
            value = str(value) + ' ' + json_data_list[i + 1][1]
            request.json_d4f[name] = str(value)
            i += 1
        elif request.json_s2f[i]['type'] == 'qty' and request.json_s2f[i]['parts'] > 1:  # multi part qty, e.g. hr min s
            skip_to = i + request.json_s2f[i]['parts'] * 2 - 1
            # print('data_list_i',i,json_data_list[i])
            strq = f'{json_data_list[i][1]} {json_data_list[i + 1][1]}'
            for j in range(i + 2, skip_to + 1, 2):
                strq += f', {json_data_list[j][1]} {json_data_list[j + 1][1]}'
            request.json_d4f[name] = strq  # str(valq)
            i = skip_to
        elif request.json_s2f[i]['type'] in ['file', 'image']:
            # get_file(request, sfunc, name, value)
            request.json_d4f[name] = value
            # print('type-file', value)
        else:  # x ommit
            pass
        i += 1
    # print(json_d4f)
    return


def q11441a_get_user_pref(request: HtmxHttpRequest):
    # | session level: import user preferences into the current request
    us = QPref.getp().copy()  # User Session Preference, Defaults for the user
    request.session_pref = us
    request.pref.update(us)  # effective values are computed later by resolve_effective_prefs()


def q11441b_update_req_pref(request: HtmxHttpRequest):
    # | update current request preferences with user's request specific values posted
    apply_persistent_request_prefs(request)


def q11442_func_call_by_name(request: HtmxHttpRequest, func_id, arg_dict=None):  # req
    request.times['execution mode'] = gs['execution_mode']
    request.times['func starts'] = time.time()
    if arg_dict is None:
        arg_dict = {}
    # arg_dict = kwargs
    # | https://yizhiyue.me/2022/03/27/call-functions-with-dynamic-parameters-in-python
    # | check if first argument is a request or not
    arg_dict2run = arg_dict.copy()

    try:
        unflat_args = QFuncArgs(flat=arg_dict2run).nested
        # *******
        q11441b_update_req_pref(request)
        # QPref.getp() is Session Pref
        pref = request.pref  # Request Pref
        # *******
        timeout = pref.get('execution_timeout', 60)
        try:
            timeout = float(timeout)
        except (TypeError, ValueError):
            timeout = 60
        timeout = min(900, max(1, int(timeout)))
        result = q0164_execute_qfunc(func_id, unflat_args, timeout=timeout, pref=pref, request=request)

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
