# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha
# Tests generated with AI assistance. Reviewed and validated by the author.

import json
from types import SimpleNamespace

import qsett

qsett.init()

import pytest
from django.http import QueryDict

from calc.mod_hookctx import HookContext
from calc.views_input_phase import InputPhase
from calc.views_posted_input import PostedInputProcessor
from calculators.all.general.author.mod_mycal_validation import INFO_VALIDATOR
from qutil import FormFlowState, InputFormState


def _input_phase(request, func_id='', var_url_kwargs=None):
    phase = InputPhase.__new__(InputPhase)
    phase.request = request
    phase.func_id = func_id
    phase.var_url_kwargs = var_url_kwargs or {}
    return phase


def add_input_reload_triggers(request, func_id):
    return _input_phase(request, func_id).add_reload_triggers()


def consume_posted_action_payload(request):
    return PostedInputProcessor(request, '', '', {}).consume_action_payload()


def preserve_posted_form_values(request):
    return PostedInputProcessor(request, '', '', {}).preserve_values()


def _fld(name, ftype, initial=None, **extra):
    return {'name': name, 'type': ftype, 'initial': initial, 'attrs': {'class': 'inp'}, **extra}


def _post(fields):
    data = QueryDict(mutable=True)
    for key, value in fields.items():
        data.setlist(key, value if isinstance(value, list) else [value])
    return data


def _reload_request(reload, schema):
    return SimpleNamespace(input_form=InputFormState(schema=schema), json_doc={'info': {'reload': reload}})


# trigger attributes ----------------------------------------------------------------------------------------------

def _trigger_attrs(fields):
    fld = _fld('quantity', 'choice', 'L')
    request = _reload_request({'quantity': {'fields': fields}}, [fld, _fld('other', 'text')])

    add_input_reload_triggers(request, 'conv2')

    return fld['attrs'], request.input_form.schema[1]['attrs']


def test_a_field_in_the_reload_section_gets_the_trigger_attributes():
    attrs, other = _trigger_attrs(['from_unit', 'to_units'])

    assert attrs['hx-post'] == '/calc/conv2/?part=2'
    assert attrs['hx-trigger'] == 'change'
    assert attrs['hx-target'] == 'closest form'
    assert attrs['hx-swap'] == 'innerHTML'
    assert attrs['data-interactive-ignore'] == 'true'
    assert attrs['class'] == 'inp'  # existing attributes are kept
    assert other == {'class': 'inp'}  # other fields are not touched


def test_the_trigger_posts_a_structural_modify_command_with_the_fields_to_reset():
    attrs, _ = _trigger_attrs(['from_unit', 'to_units'])

    vals = json.loads(attrs['hx-vals'])

    assert vals['qcalc_structural_cmd'] == '1'
    assert json.loads(vals['qcalc_action']) == {
        'cmd': 'modify_input', 'args': [], 'kwargs': {}, 'reload': True, 'reset': ['from_unit', 'to_units']
    }


def test_an_empty_fields_list_resets_nothing_and_a_field_outside_the_section_has_no_trigger():
    attrs, other = _trigger_attrs([])
    assert json.loads(json.loads(attrs['hx-vals'])['qcalc_action'])['reset'] == []
    assert 'hx-post' not in other

    request = _reload_request({}, [_fld('quantity', 'choice', 'L')])
    add_input_reload_triggers(request, 'conv2')
    assert 'hx-post' not in request.input_form.schema[0]['attrs']


def test_the_unit_input_of_a_quantity_gets_the_same_trigger_as_its_value_input():
    value = _fld('mass', 'float', 2.0)
    unit = _fld('mass_uom', 'uom2-q', 'kg')
    other_unit = _fld('weight_uom', 'uom2-q', 'kg')
    other = _fld('massive', 'float', 1.0)
    request = _reload_request({'mass': {'fields': ['total']}}, [value, unit, other_unit, other])

    add_input_reload_triggers(request, 'conv2')

    assert unit['attrs']['hx-vals'] == value['attrs']['hx-vals']
    assert unit['attrs']['hx-trigger'] == 'change'
    assert 'hx-post' not in other_unit['attrs'] and 'hx-post' not in other['attrs']


def test_a_quantity_in_the_fields_list_resets_its_value_and_all_its_unit_inputs():
    trigger = _fld('width', 'float', 1.0)
    schema = [trigger, _fld('total', 'float', 1.0), _fld('total_uom', 'uom2-q', 'kg'),
              _fld('total__2_part_uom', 'uom2-q', 'g'), _fld('total_cost', 'float', 0.0),
              _fld('total_other_uom', 'uom2-q', 'g')]
    request = _reload_request({'width': {'fields': ['total']}}, schema)

    add_input_reload_triggers(request, 'conv2')

    reset = json.loads(json.loads(trigger['attrs']['hx-vals'])['qcalc_action'])['reset']
    assert reset == ['total', 'total_uom', 'total__2_part_uom']


def test_the_fields_of_a_nested_calculator_are_prefixed_by_the_info_flattening():
    from calc.mod_mfunc import QFuncInfo
    from qconst import DICT_CLASS_FUNC

    info = {'child': {DICT_CLASS_FUNC: 'child', 'reload': {'quantity': {'fields': ['total']}}}}

    assert QFuncInfo(info).flat['reload'] == {'child--quantity': {'fields': ['child--total']}} == {'child--quantity': {'fields': ['child--total']}}


# what the server does with the posted command ----------------------------------------------------------------------

def _request(fields, extra):
    post = _post({**fields, 'extra': json.dumps(extra)})
    request = SimpleNamespace(method='POST', GET=QueryDict(), POST=post)
    request.fs = FormFlowState.from_request(request)
    return request


def test_posted_values_of_the_reset_fields_are_dropped_and_the_others_are_kept():
    request = _request({'quantity': 'M', 'from_unit': 'ft', 'to_units': 'm', 'value': '99'},
                       {'cmd': 'modify_input', 'args': [], 'kwargs': {}, 'reload': True, 'reset': ['from_unit', 'to_units']})

    consume_posted_action_payload(request)

    assert request.fs.cmd == 'modify_input'
    assert 'from_unit' not in request.POST and 'to_units' not in request.POST
    assert request.POST['quantity'] == 'M' and request.POST['value'] == '99'


def test_a_post_without_a_reset_list_keeps_all_posted_values():
    request = _request({'from_unit': 'ft'}, {'cmd': 'modify_input', 'args': ['x'], 'kwargs': {}})

    consume_posted_action_payload(request)

    assert request.POST['from_unit'] == 'ft'


def test_posted_values_of_the_reset_fields_are_not_seen_by_the_hooks():
    request = SimpleNamespace(
        method='POST', GET=QueryDict(), user=SimpleNamespace(is_authenticated=False),
        session={'hash': 'h'},
        POST=_post({'quantity': 'M', 'value': '7',
                    'extra': json.dumps({'cmd': 'modify_input', 'reload': True, 'reset': ['quantity']})}))
    request.fs = FormFlowState.from_request(request)

    ctx = HookContext.from_request(request, 'conv2', 'c1', {})

    assert ctx.posted_kwargs == {'value': '7'}


def test_the_fields_to_reset_are_not_replaced_by_their_posted_value():
    schema = [_fld('quantity', 'choice', 'L', choices={'L': 'Length', 'M': 'Mass'}),
              _fld('value', 'float', 1.0), _fld('from_unit', 'text', 'amu')]
    request = SimpleNamespace(
        method='POST', POST=_post({'quantity': 'M', 'value': '99', 'from_unit': 'ft'}), FILES={},
        fs=FormFlowState(cmd='modify_input', extra={'cmd': 'modify_input', 'args': [], 'kwargs': {}, 'reload': True,
                                                'reset': ['from_unit']}),
        input_form=InputFormState(
            schema=schema,
            data={f['name']: f['initial'] for f in schema},
        ))

    preserve_posted_form_values(request)

    assert request.input_form.data == {'quantity': 'M', 'value': 99.0, 'from_unit': 'amu'}


# frontend calculator validation ---------------------------------------------------------------------------------

def _info_errors(reload=None, schema_reload=None):
    info = {'title': 'T', 'schema': {'quantity': {'type': 'choice'}}}
    if reload is not None:
        info['reload'] = reload
    if schema_reload is not None:
        info['schema']['quantity']['reload'] = schema_reload
    return list(INFO_VALIDATOR.iter_errors(info))


@pytest.mark.parametrize('reload', [{'quantity': {'fields': ['from_unit', 'to_units']}}, {'quantity': {'fields': []}}, {}])
def test_the_validation_of_frontend_calculators_accepts_a_reload_section(reload):
    assert _info_errors(reload) == []


@pytest.mark.parametrize('reload', [
    ['from_unit'], {'quantity': ['from_unit']}, {'quantity': {}}, {'quantity': {'fields': 'from_unit'}},
    {'quantity': {'fields': [1, 2]}}, {'quantity': {'fields': 0.5}},
])
def test_the_validation_of_frontend_calculators_rejects_a_malformed_reload_section(reload):
    assert _info_errors(reload)


@pytest.mark.parametrize('schema_reload', [['from_unit'], True])
def test_the_validation_of_frontend_calculators_rejects_reload_inside_a_schema_entry(schema_reload):
    assert _info_errors(schema_reload=schema_reload)
