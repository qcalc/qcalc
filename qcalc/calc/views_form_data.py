# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha
"""Input schema construction and dynamic form contexts.

Posted-value and action helpers are re-exported here for compatibility; their implementations live in
``views_form_posted`` and ``views_form_actions``.
"""

from calc import QCache, QMem, QPref, QSave
from django.http import JsonResponse
from qconst import TOK_UOM, TOK_PART_UOM, TOK_ID_PREFIX, TOK_FIELD_SEP, TOK_INDEX_SEP
from qcore import QFile, QEncoderBase, QJField, qhidex, qmap, qtable, qtbl
from qutil import HtmxHttpRequest
from qvars import qc_gpref as gs

from .mod_hookctx import HookContext
from .mod_mfunc import COMBINE_FINF, call_meta_mapping, func_meta, qfunc
from .qcatalog.mod_qcals import QCals
from .views_form_posted import (
    add_input_reload_triggers,
    consume_posted_action_payload,
    create_dynamic_form_class,
    preserve_posted_form_values,
    process_posted_modifications,
    process_posted_argument,
    resolve_input_value_layers,
)


def build_input_form_schema(request: HtmxHttpRequest, func_addr, func_id, cid, var_url_kwargs):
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
    # | ctx.resolved_value() does not contain the values __input() returns, they are the layer 3 below
    input_meta_func = func_id + '__input'
    if QCals.func_exists(input_meta_func):
        input_meta_callback = QCals.addr(input_meta_func)  # (ctx)
        defa_input = call_meta_mapping(
            input_meta_func,
            input_meta_callback,
            ctx.with_resolved(resolve_input_value_layers(fargs, remembered, var_url_kwargs)),
            allowed_fields=fargs,
        )
        fargs.update(defa_input)  # | precedence: 1. __info < 2 .json (read_calculator_metadata) < 3. __input
    # | end exit point

    if remembered:
        # | precedence: 1. __info < 2 .json < 3. __input < 4. memory
        fargs.update(remembered)  # | user's previous input from memory

    # | precedence: ... < 4. memory < (5. var_kwargs < 6. url_kwargs) i.e. var_url_kwargs, the other hooks see it all
    # | resolved again, not reused from the __input call above: fargs now holds the values __input() returned (layer 3),
    # | which __input() itself must not see, so the two results differ whenever __input() returns something
    resolved = resolve_input_value_layers(fargs, {}, var_url_kwargs)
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
        schema_overrides = call_meta_mapping(
            schema_meta_func,
            schema_meta_callback,
            request.hook_ctx,
            allowed_fields=fargs,
            values_must_be_mappings=True,
        )
        for name, meta in schema_overrides.items():
            # | new dict, so that the (cached) __info dicts are never mutated
            info_schema[name] = {**info_schema.get(name, {}), **meta}
    # | end exit point

    input_form = request.input_form
    input_form.schema = []
    input_form.data = {}
    input_form.schema_to_function = []
    input_form.composite_to_function = {}

    consume_posted_action_payload(request)
    modify_values = process_posted_modifications(request, func_id, fargs, fanns)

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
        if arg_name.endswith('--@'):
            sig_type = qfunc  # | qhide w/o s2f='x' don't ignore - has to run func()
        elif arg_name.endswith('--#'):
            sig_type = qhidex  # | qhide but s2f='x' ignore
        else:
            sig_type = fanns.get(arg_name, '')
        # | --------------------------------------------
        arg_value = process_posted_argument(
            request, func_id, sig_type, arg_name, arg_value)
        if arg_name in modify_values:
            arg_value = modify_values[arg_name]
        # | assign type to determine the behavior
        inf_type, inf_initial, inf_class = schema_type_initial_class(request, arg_name)
        # | __info/initial gets less precedence
        # | precedence: 1. __info < 2 .json < 3. __input < 4. memory < (5. var_kwargs < 6. url_kwargs) i.e. var_url_kwargs < 7. posted value
        arg_type = sig_type if sig_type else inf_type
        arg_value = arg_value if arg_value is not None else inf_initial
        if arg_type in [qtable, 'qtable', qtbl, 'qtbl', qmap]:
            if request.fs.cmd == 'edit_table':
                inf_class = 'table-in'
            elif request.fs.cmd == 'display_table':
                inf_class = 'table-out'
        parent_index = i
        qjf = QJField(arg_name, arg_type, arg_value, id_prefix, False, inf_class)
        if qjf.s2f['type'] != 'c':  # not composite field
            input_form.schema.append(qjf.jf)
            input_form.schema_to_function.append(qjf.s2f)
            input_form.composite_to_function.update(qjf.c4f)
            request.json_doc['info'].update(qjf.doc_info)
            input_form.data[qjf.name] = input_form.schema[i]['initial']  # same as qjf.jf['initial']
            for qjf in qjf.jf_ex:
                i += 1
                input_form.schema.append(qjf.jf)
                input_form.schema_to_function.append(qjf.s2f)
                request.json_doc['info'].update(qjf.doc_info)
                input_form.data[qjf.name] = input_form.schema[i]['initial']
        else:
            qjc = {}
            input_form.schema.append(qjf.jf)
            input_form.schema_to_function.append(qjf.s2f)
            input_form.composite_to_function.update(qjf.c4f)
            request.json_doc['info'].update(qjf.doc_info)
            input_form.data[qjf.name] = qjf.jf['initial']
            for qjf in qjf.jf_ex:
                qjc[qjf.name] = qjf.jf
            input_form.schema[parent_index]['comp'] = qjc

        if arg_name in request.json_doc['info']['schema']:
            for key in request.json_doc['info']['schema'][arg_name]:
                if key not in ['attrs', 'type', 'initial']:
                    input_form.schema[parent_index][key] = request.json_doc['info']['schema'][arg_name][key]
                elif key == 'attrs':
                    for attr in request.json_doc['info']['schema'][arg_name]['attrs']:
                        if attr != 'class':  # class already handled
                            input_form.schema[parent_index]['attrs'][attr] = \
                                request.json_doc['info']['schema'][arg_name]['attrs'][attr]
                # | else:
                # |    # 'type' and 'initial' are already considered
                # |    pass
            if 'button' in input_form.schema[parent_index]:  # | the button posts to this calculator
                input_form.schema[parent_index]['button_func'] = func_id

        # | propagate readonly from a qty parent to generated child fields, whether they are
        # | nested under comp or emitted as sibling schema entries such as tin_size_uom
        parent_attrs = input_form.schema[parent_index].get('attrs', {})
        if parent_attrs.get('readonly', False):
            parent_name = input_form.schema[parent_index].get('name')
            for child_meta in input_form.schema:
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

            if 'comp' in input_form.schema[parent_index]:
                for child_name, child_meta in input_form.schema[parent_index]['comp'].items():
                    if child_name.endswith(TOK_UOM) or child_name.endswith(TOK_PART_UOM) or TOK_PART_UOM in child_name:
                        child_meta.setdefault('attrs', {})
                        child_meta['attrs']['readonly'] = True

        # | related - initial values
        for key in request.json_doc['info']['related']:
            rdata = request.json_doc['info']['related'][key]
            if 'fields' in rdata:
                if arg_name in rdata['fields']:
                    request.input_form.schema[parent_index]['type'] = 'rchoice'
                    rdata['fields'][arg_name] = input_form.data[arg_name]

        i += 1  # field
        iarg += 1  # argument
    preserve_posted_form_values(request, cid)
    add_input_reload_triggers(request, func_id)
    # print('|', info_schema, request.json_doc['info']['schema'], input_form.schema)
    return


def saved_io_response(_request):
    result = QSave.getp()  # Saving: STEP 2 of 2 (return json_d4f to javascript)
    return JsonResponse(result, encoder=QEncoderBase)


def build_dynamic_form_context(request, json_schema, json_data, json_s2f, json_doc, cid, mode=0):
    # | Generate html form for the created "DynaForm" from json_schema
    # | mode 0=input,1=output
    sname = json_doc['name']
    post_data = request.POST.dict() if request.method == 'POST' and mode == 0 else {}
    proper_dict = json_doc['info']['proper']
    form_class = create_dynamic_form_class(sname, json_schema, cid, json_s2f, post_data, proper_dict)
    data = json_data
    form = None
    if request.method == 'POST' and request.fs.cmd not in ['load_input', 'load_table', 'modify_input']:
        # [calculate, resize_table, display_table, edit_table, save]:
        if mode == 0:  # post, input
            form = form_class(request.POST, request.FILES)
            if form.is_valid():
                data = form.cleaned_data
                if request.FILES:
                    for ffld, fdata in request.FILES.items():
                        data[ffld] = QFile(ffld, fdata)
                json_doc['clean'] = True
            else:  # deb@13.09.23
                # | calculation will continue with previous cleaned data
                json_doc['clean'] = False
        elif mode == 1:  # post, output
            form = form_class(data)
    elif request.method == 'POST' and request.fs.cmd in ['load_input', 'load_table', 'modify_input']:
        form = form_class(data)
    else:  # get, input
        form = form_class(data)
    context = {
        'data': data,
        'form': form,
        'doc': json_doc,
        'cid': cid,
        'extra': {},  # json.dumps(extra)
    }
    return context


def schema_type_initial_class(request, arg_name):
    type_ = None
    initial = None
    class_ = ''
    if arg_name in request.json_doc['info']['schema']:
        type_ = request.json_doc['info']['schema'][arg_name].get('type', None)
        initial = request.json_doc['info']['schema'][arg_name].get('initial', None)
        class_ = request.json_doc['info']['schema'][arg_name].get('attrs', {}).get('class', '')
    return type_, initial, class_


def load_user_preferences(request: HtmxHttpRequest):
    # | session level: import user preferences into the current request
    us = QPref.getp().copy()  # | User Session Preference, Defaults for the user
    request.session_pref = us
    request.pref.update(us)  # | effective values are computed later by resolve_effective_prefs()
