# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha
# Responsibility: Prepare calculator inputs and forms for the current request.
"""Request-local input lifecycle orchestration."""

import copy
import json

from qutil.mod_commands import CalcCommand
from calc import QMem, QPref
from qconst import TOK_UOM, TOK_PART_UOM, TOK_ID_PREFIX, TOK_FIELD_SEP, TOK_INDEX_SEP
from qcore import QJField, qhidex, qkv, qtable, qtbl
import qutil as ut

from .mod_calculator import CalculatorDefinition
from .mod_hookctx import HookContext
from .mod_layout_dynamic import has_dynamic_layout
from .mod_mfunc import hook_available, COMBINE_FINF, call_meta_mapping, get_fhelp, qfunc
from .mod_prefs import apply_persistent_request_prefs, resolve_effective_prefs
from .qcatalog.mod_qcals import QCals
from .views_form_data import build_dynamic_form_context
from .views_posted_input import PostedInputProcessor
from .views_info_meta import (
    normalize_layout_blocks,
    CalculatorMetadata,
    refresh_template,
    resolve_static_side,
)


class InputPhase:
    """Build the request-local calculator metadata, input form, and context."""

    def __init__(self, request, func_id, cid, var_url_kwargs):
        self.request = request
        self.func_id = func_id
        self.cid = cid
        self.var_url_kwargs = var_url_kwargs
        self.func_addr = QCals.addr(func_id)
        self.posted_input = PostedInputProcessor(request, func_id, cid, var_url_kwargs)

    def run(self):
        request = self.request
        func_addr = self.func_addr

        request.json_doc = CalculatorMetadata.build(self.func_id)
        request.json_doc['info']['help'] = get_fhelp(self.func_id)
        request.json_doc['info']['inp1'] = ut.specified_args(func_addr, request.json_doc['info']['inp1'], empty_spec='')
        request.json_doc['info']['input_blocks'] = normalize_layout_blocks(
            request.json_doc['info'].get('input_blocks', []), func_addr)

        if not has_dynamic_layout(request.json_doc['info']):
            resolve_static_side(
                request.json_doc['info'],
                'input',
                ut.specified_args(func_addr, '*', empty_spec=''),
            )

        self.build_input_form_schema()
        self.apply_effective_prefs()

        request.context['input'] = build_dynamic_form_context(
            request,
            request.input_form.schema,
            request.input_form.data,
            request.input_form.schema_to_function,
            request.json_doc,
            self.cid, 0)

        if request.method == 'POST' and not request.json_doc['clean']:
            request.fs.mark_failed()

    def build_input_form_schema(self):
        request = self.request
        func_addr = self.func_addr
        func_id = self.func_id
        cid = self.cid
        var_url_kwargs = self.var_url_kwargs
        definition = CalculatorDefinition(func_id, func_addr)
        fargs, finfs = copy.deepcopy(definition.default_values), definition.finfs
        if 'upload_image' in fargs:
            assert fargs['upload_image'] is None

        request.fs.recall = bool(request.fs.recall and request.json_doc['info'].get('recall', True))
        ctx = HookContext.from_request(
            request, func_id, cid, var_url_kwargs,
            field_types=definition.converter_types(definition.default_values),
        )
        remembered = {}
        if request.fs.recall and QPref.getp1('memory') > 0:
            reset = ctx.extra.get('reset') or []
            remembered = {k: v for k, v in (QMem.getf(func_id) or {}).items() if k not in reset and k in fargs}

        input_meta_func = func_id + '__input'
        if hook_available(request, input_meta_func):
            input_meta_callback = QCals.addr(input_meta_func)
            defa_input = call_meta_mapping(
                input_meta_func,
                input_meta_callback,
                ctx.with_resolved(self.resolve_value_layers(fargs, remembered)),
                allowed_fields=fargs,
            )
            fargs.update(defa_input)

        if remembered:
            fargs.update(remembered)

        resolved = self.resolve_value_layers(fargs, {})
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

        schema_meta_func = func_id + '__schema'
        info_schema = request.json_doc['info']['schema']
        if hook_available(request, schema_meta_func):
            schema_meta_callback = QCals.addr(schema_meta_func)
            schema_overrides = call_meta_mapping(
                schema_meta_func,
                schema_meta_callback,
                request.hook_ctx,
                allowed_fields=fargs,
                values_must_be_mappings=True,
            )
            definition.apply_schema_overrides(schema_overrides)
            info_schema = definition.schema
            request.json_doc['info']['schema'] = info_schema

        definition.set_schema(info_schema)
        resolved, request.hook_ctx = definition.apply_formulas(request.hook_ctx, resolved)
        request.json_doc['info']['reload'] = definition.reload(request.json_doc['info'].get('reload'))
        input_form = request.input_form
        input_form.schema = []
        input_form.data = {}
        input_form.schema_to_function = []
        input_form.composite_to_function = {}

        self.posted_input.consume_action_payload()
        modify_values = self.posted_input.process_modifications(
            fargs, definition.modification_types(resolved))

        id_prefix = f'{TOK_ID_PREFIX}{cid}{TOK_FIELD_SEP}'
        i = 0
        for arg_name, arg_value in fargs.items():
            arg_value = resolved[arg_name]
            if arg_name.endswith('--@'):
                sig_type = qfunc
            elif arg_name.endswith('--#'):
                sig_type = qhidex
            else:
                sig_type = definition.field(arg_name).effective_type() or ''

            arg_value = self.posted_input.process_argument(sig_type, arg_name, arg_value)
            if arg_name in modify_values:
                arg_value = modify_values[arg_name]

            field_metadata = definition.field_metadata(arg_name, arg_value)
            inf_type = field_metadata['type']
            inf_initial = field_metadata['initial']
            inf_class = field_metadata['class']
            arg_type = sig_type if sig_type else inf_type
            arg_value = arg_value if arg_value is not None else inf_initial
            if arg_type in [qtable, 'qtable', qtbl, 'qtbl', qkv, 'qkv']:
                if request.fs.cmd == CalcCommand.EDIT_TABLE:
                    inf_class = 'table-in'
                elif request.fs.cmd == CalcCommand.DISPLAY_TABLE:
                    inf_class = 'table-out'

            parent_index = i
            qjf = QJField(arg_name, arg_type, arg_value, id_prefix, False, inf_class)
            if qjf.s2f['type'] != 'c':
                input_form.schema.append(qjf.jf)
                input_form.schema_to_function.append(qjf.s2f)
                input_form.composite_to_function.update(qjf.c4f)
                request.json_doc['info'].update(qjf.doc_info)
                input_form.data[qjf.name] = input_form.schema[i]['initial']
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
                            if attr != 'class':
                                input_form.schema[parent_index]['attrs'][attr] = \
                                    request.json_doc['info']['schema'][arg_name]['attrs'][attr]
                if 'button' in input_form.schema[parent_index]:
                    input_form.schema[parent_index]['button_func'] = func_id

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
                        if child_name.endswith(TOK_UOM) or child_name.endswith(
                            TOK_PART_UOM) or TOK_PART_UOM in child_name:
                            child_meta.setdefault('attrs', {})
                            child_meta['attrs']['readonly'] = True

            for key in request.json_doc['info']['related']:
                rdata = request.json_doc['info']['related'][key]
                if 'fields' in rdata and arg_name in rdata['fields']:
                    input_form.schema[parent_index]['type'] = 'rchoice'
                    rdata['fields'][arg_name] = input_form.data[arg_name]

            i += 1

        self.posted_input.preserve_values()
        self.add_reload_triggers()

    def get_quantity_unit_fields(self, name):
        request = self.request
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

    def resolve_value_layers(self, fargs, remembered):
        var_url_kwargs = self.var_url_kwargs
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

    def add_reload_triggers(self):
        request = self.request
        func_id = self.func_id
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
                for item in [name, *(u.get('name') for u in self.get_quantity_unit_fields(name))]:
                    if item not in reset:
                        reset.append(item)
            extra = {'cmd': CalcCommand.MODIFY_INPUT, 'args': [], 'kwargs': {}, 'reload': True, 'reset': reset}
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
            for target in [fld, *self.get_quantity_unit_fields(fld.get('name', ''))]:
                target.setdefault('attrs', {}).update(trigger)

    def apply_effective_prefs(self):
        apply_persistent_request_prefs(self.request)
        resolve_effective_prefs(self.request)
        refresh_template(self.request.json_doc['info'])
