# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha
# Tests generated with AI assistance. Reviewed and validated by the author.

import logging
from types import SimpleNamespace

import qsett

qsett.init()

import pytest
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.http import QueryDict

import calc.views_posted_input as vfd
from calc.mod_hookctx import HookContext
from calc.views_posted_input import PostedInputProcessor
from calc.views_action_phase import ActionPhase
from qcore import FileInput, Qty, qlist, qt, qerror, qwarn
from qcore.qf_anno import convert_to_type, qlist_types, quom, quom2, quomx
from qutil import FormFlowState, InputFormState


def process_posted_modifications(request, func_id, fargs, fanns):
    return PostedInputProcessor(request, func_id, '', {}).process_modifications(fargs, fanns)


def preserve_posted_form_values(request, cid=''):
    return PostedInputProcessor(request, '', cid, {}).preserve_values()


def _fld(name, ftype, initial=None, **extra):
    return {'name': name, 'type': ftype, 'initial': initial, **extra}


def _request(post, schema, method='POST', cmd='modify_input', extra=None, files=None):
    data = QueryDict(mutable=True)
    for key, value in post.items():
        data.setlist(key, value if isinstance(value, list) else [value])
    if extra is None:  # | a button post carries its command in extra
        extra = {'cmd': cmd} if cmd else {}
    return SimpleNamespace(
        method=method, fs=FormFlowState(cmd=cmd, extra=extra), POST=data, FILES=files or {},
        json_doc={'name': 'test', 'info': {'proper': {}}},
        input_form=InputFormState(
            schema=schema,
            schema_to_function=[{'type': ''} for _ in schema],
            data={f['name']: f['initial'] for f in schema},
        ))


def _initial(request, name):
    fld = next(f for f in request.input_form.schema if f['name'] == name)
    assert request.input_form.data[name] == fld['initial']
    return fld['initial']


# the typed target values passed to the __modify() hook ------------------------------------------------------------

def _modify(monkeypatch, post, arg_name, sig_type):
    # | runs a modify_input callback targeting arg_name and returns its typed field value
    seen = []

    def hook(ctx, button_action, field_values):
        seen.append((button_action, field_values))
        return field_values

    monkeypatch.setattr(vfd.QCals, 'func_exists', lambda name: name == 'f__modify')
    monkeypatch.setattr(vfd.QCals, 'addr', lambda name: hook)
    data = QueryDict(mutable=True)
    for key, value in post.items():
        data.setlist(key, [value])
    extra = {'cmd': 'modify_input', 'args': [arg_name], 'kwargs': {}}
    ctx = HookContext(func_id='f', cmd='modify_input', extra=extra,
                      posted={key: [value] for key, value in post.items()})
    request = SimpleNamespace(method='POST', POST=data, hook_ctx=ctx,
                              fs=FormFlowState(cmd='modify_input', extra=extra))

    values = PostedInputProcessor(request, 'f', '', {}).process_modifications(
        {arg_name: None}, {arg_name: sig_type})

    assert len(seen) == 1
    return values[arg_name]


@pytest.mark.parametrize('annotation', [quom, quom2, quomx])
def test_unit_only_fields_preserve_strings_and_missing_values(annotation):
    assert convert_to_type('kg', annotation, strict=True) == 'kg'
    assert convert_to_type(None, annotation, strict=True) is None


@pytest.mark.parametrize('annotation', [list[int], qlist[int]])
def test_integer_list_uses_integer_fields_for_every_item(annotation):
    assert qlist_types[annotation][:2] == ('integer', int)


def test_modify_gets_a_quantity_joined_from_its_value_and_unit(monkeypatch):
    value = _modify(monkeypatch, {'mass': '3', 'mass_uom': 'kg'}, 'mass', qt)

    assert value == Qty('3 kg')


def test_modify_gets_a_multi_part_quantity(monkeypatch):
    post = {'t': '1', 't_part_uom': 'hr', 't__2_part': '30', 't__2_part_uom': 'min'}

    assert _modify(monkeypatch, post, 't', qt) == Qty('1 hr, 30 min')


def test_modify_gets_the_posted_text_for_a_quantity_without_a_unit_instead_of_failing(monkeypatch):
    assert _modify(monkeypatch, {'mass': '3'}, 'mass', qt) == '3'
    assert _modify(monkeypatch, {'mass': '', 'mass_uom': 'kg'}, 'mass', qt) == ''


def test_modify_gets_numbers_converted_and_invalid_numbers_as_text(monkeypatch):
    assert _modify(monkeypatch, {'n': '5'}, 'n', int) == 5
    assert _modify(monkeypatch, {'x': '2.5'}, 'x', float) == 2.5
    assert _modify(monkeypatch, {'x': 'abc'}, 'x', float) == 'abc'


def test_modify_gets_false_for_a_checkbox_that_was_not_posted(monkeypatch):
    assert _modify(monkeypatch, {'other': 'x'}, 'flag', bool) is False


def test_modify_runs_once_with_all_target_values_and_actions(monkeypatch):
    seen = []

    def hook(ctx, button_action, field_values):
        seen.append((button_action.targets, button_action.for_field('x'), button_action.for_field('y'),
                     field_values.copy()))
        return {'x': field_values['y'], 'y': field_values['x']}

    monkeypatch.setattr(vfd.QCals, 'func_exists', lambda name: name == 'f__modify')
    monkeypatch.setattr(vfd.QCals, 'addr', lambda name: hook)
    data = QueryDict('x=2&y=5')
    extra = {'cmd': 'modify_input', 'args': [], 'kwargs': {'x': 'swap-left', 'y': 'swap-right'}}
    ctx = HookContext(func_id='f', cmd='modify_input', extra=extra, posted={'x': ['2'], 'y': ['5']})
    request = SimpleNamespace(method='POST', POST=data, hook_ctx=ctx, fs=FormFlowState(cmd='modify_input', extra=extra))

    result = process_posted_modifications(request, 'f', {'x': None, 'y': None}, {'x': int, 'y': int})

    assert result == {'x': 5, 'y': 2}
    assert seen == [(('x', 'y'), 'swap-left', 'swap-right', {'x': 2, 'y': 5})]


def test_modify_receives_typed_list_targets_in_numeric_index_order(monkeypatch):
    seen = []

    def hook(_ctx, _button_action, field_values):
        seen.append(field_values)
        return {'values': [value * 2 for value in field_values['values']]}

    monkeypatch.setattr(vfd.QCals, 'func_exists', lambda name: name == 'f__modify')
    monkeypatch.setattr(vfd.QCals, 'addr', lambda name: hook)
    extra = {'cmd': 'modify_input', 'args': ['values'], 'kwargs': {}}
    ctx = HookContext(
        func_id='f', cmd='modify_input', extra=extra,
        posted={'values': ['1.5'], 'values__10': ['10.0'], 'values__2': ['2.5']},
    )
    request = SimpleNamespace(
        method='POST',
        POST=QueryDict('values=1.5&values__10=10.0&values__2=2.5'),
        hook_ctx=ctx,
        fs=FormFlowState(cmd='modify_input', extra=extra),
    )

    result = process_posted_modifications(
        request, 'f', {'values': []}, {'values': qlist[float]},
    )

    assert seen == [{'values': [1.5, 2.5, 10.0]}]
    assert result == {'values': [3.0, 5.0, 20.0]}


def test_modify_converts_integer_list_items_and_accepts_tuple_replacement(monkeypatch):
    seen = []

    def hook(_ctx, _button_action, field_values):
        seen.append(field_values)
        return {'values': tuple(value + 1 for value in field_values['values'])}

    monkeypatch.setattr(vfd.QCals, 'func_exists', lambda name: name == 'f__modify')
    monkeypatch.setattr(vfd.QCals, 'addr', lambda name: hook)
    extra = {'cmd': 'modify_input', 'args': ['values'], 'kwargs': {}}
    ctx = HookContext(
        func_id='f', cmd='modify_input', extra=extra,
        posted={'values': ['2'], 'values__1': ['10']},
    )
    request = SimpleNamespace(
        method='POST', POST=QueryDict('values=2&values__1=10'), hook_ctx=ctx,
        fs=FormFlowState(cmd='modify_input', extra=extra),
    )

    result = process_posted_modifications(request, 'f', {'values': []}, {'values': qlist[int]})

    assert seen == [{'values': [2, 10]}]
    assert result == {'values': [3, 11]}


def test_modify_rejects_non_list_replacement_for_list_target(monkeypatch):
    def hook(_ctx, _button_action, _field_values):
        return {'values': 'not a list'}

    monkeypatch.setattr(vfd.QCals, 'func_exists', lambda name: name == 'f__modify')
    monkeypatch.setattr(vfd.QCals, 'addr', lambda name: hook)
    extra = {'cmd': 'modify_input', 'args': ['values'], 'kwargs': {}}
    ctx = HookContext(func_id='f', cmd='modify_input', extra=extra, posted={'values': ['1']})
    request = SimpleNamespace(
        method='POST', POST=QueryDict('values=1'), hook_ctx=ctx,
        fs=FormFlowState(cmd='modify_input', extra=extra),
    )

    result = process_posted_modifications(request, 'f', {'values': []}, {'values': qlist[float]})

    assert result == {'values': [1.0]}
    assert isinstance(request._modify_message, qerror)
    assert 'must return a list for list fields' in str(request._modify_message)


def test_modify_message_keeps_all_posted_target_values(monkeypatch):
    def hook(_ctx, _button_action, _field_values):
        return qwarn('No changes made')

    monkeypatch.setattr(vfd.QCals, 'func_exists', lambda name: name == 'f__modify')
    monkeypatch.setattr(vfd.QCals, 'addr', lambda name: hook)
    data = QueryDict('x=2&y=5')
    extra = {'cmd': 'modify_input', 'args': ['x', 'y'], 'kwargs': {}}
    ctx = HookContext(func_id='f', cmd='modify_input', extra=extra, posted={'x': ['2'], 'y': ['5']})
    request = SimpleNamespace(method='POST', POST=data, hook_ctx=ctx, fs=FormFlowState(cmd='modify_input', extra=extra))

    result = process_posted_modifications(request, 'f', {'x': None, 'y': None}, {'x': int, 'y': int})

    assert result == {'x': 2, 'y': 5}
    assert isinstance(request._modify_message, qwarn)
    assert str(request._modify_message) == str(qwarn('No changes made'))


def test_invalid_modify_return_is_logged_and_shown(monkeypatch, caplog):
    def hook(_ctx, _button_action, _field_values):
        return ['not', 'a', 'mapping']

    monkeypatch.setattr(vfd.QCals, 'func_exists', lambda name: name == 'f__modify')
    monkeypatch.setattr(vfd.QCals, 'addr', lambda name: hook)
    extra = {'cmd': 'modify_input', 'args': ['x'], 'kwargs': {}}
    ctx = HookContext(func_id='f', cmd='modify_input', extra=extra, posted={'x': ['2']})
    request = SimpleNamespace(
        method='POST', POST=QueryDict('x=2'), hook_ctx=ctx,
        fs=FormFlowState(cmd='modify_input', extra=extra),
    )

    with caplog.at_level(logging.ERROR):
        result = process_posted_modifications(request, 'f', {'x': None}, {'x': int})

    assert result == {'x': 2}
    assert isinstance(request._modify_message, qerror)
    assert 'Meta function contract violation: f__modify must return a field-value dictionary or a message' in caplog.text


def test_posted_text_and_number_values_replace_the_defaults():
    req = _request({'x': '99', 'y': '2.5', 'note': 'hello', 'code': 'a = 1', 'n': ''},
                   [_fld('x', 'integer', 3), _fld('y', 'float', 1.0), _fld('note', 'text', 'Hi'),
                    _fld('code', 'codeedit', ''), _fld('n', 'integer', 7)])

    preserve_posted_form_values(req)

    assert _initial(req, 'x') == 99
    assert _initial(req, 'y') == 2.5
    assert _initial(req, 'note') == 'hello'
    assert _initial(req, 'code') == 'a = 1'
    assert _initial(req, 'n') is None  # cleared by the user


def test_invalid_number_keeps_the_current_value():
    req = _request({'x': 'abc'}, [_fld('x', 'integer', 3)])

    preserve_posted_form_values(req)

    assert _initial(req, 'x') == 3


def test_fields_missing_from_the_post_keep_their_values():
    req = _request({'x': '5'}, [_fld('x', 'integer', 3), _fld('note', 'text', 'Hi')])

    preserve_posted_form_values(req)

    assert _initial(req, 'x') == 5
    assert _initial(req, 'note') == 'Hi'


@pytest.mark.parametrize('ftype', ['checkbox', 'boolean'])
def test_unchecked_checkbox_is_false_because_browsers_do_not_post_it(ftype):
    unchecked = _request({'other': '1'}, [_fld('flag', ftype, True)])
    checked = _request({'flag': 'on'}, [_fld('flag', ftype, False)])

    preserve_posted_form_values(unchecked)
    preserve_posted_form_values(checked)

    assert _initial(unchecked, 'flag') is False
    assert _initial(checked, 'flag') is True


def test_multiple_select_keeps_offered_values_only_and_empty_means_nothing_selected():
    schema = [_fld('units', 'multiplechoice', ['ft'], choices=[('m', 'meter'), ('km', 'kilometer')])]
    some = _request({'units': ['m', 'ft', 'km']}, schema)
    none = _request({'other': '1'}, [dict(schema[0])])

    preserve_posted_form_values(some)
    preserve_posted_form_values(none)

    assert _initial(some, 'units') == ['m', 'km']
    assert _initial(none, 'units') == []


@pytest.mark.parametrize('ftype', ['choice', 'radio'])
def test_single_choice_uses_posted_value_only_when_still_offered(ftype):
    choices = {'u2u': 'Unit', 'q2u': 'Quantity'}
    offered = _request({'mode': 'q2u'}, [_fld('mode', ftype, 'u2u', choices=choices)])
    stale = _request({'mode': 'q2q'}, [_fld('mode', ftype, 'u2u', choices=choices)])

    preserve_posted_form_values(offered)
    preserve_posted_form_values(stale)

    assert _initial(offered, 'mode') == 'q2u'
    assert _initial(stale, 'mode') == 'u2u'


@pytest.mark.parametrize('ftype', ['choice', 'radio'])
@pytest.mark.parametrize('current', ['q2q', None, ''])
def test_single_choice_falls_back_to_the_first_offered_when_posted_and_current_values_are_gone(ftype, current):
    # | e.g. the posted mode and the remembered mode are both 'q2q', but the new quantity offers 'u2u' only
    req = _request({'mode': 'q2q'}, [_fld('mode', ftype, current, choices={'u2u': 'Unit'})])

    preserve_posted_form_values(req)

    assert _initial(req, 'mode') == 'u2u'


def test_a_choice_without_offered_values_is_left_alone():
    req = _request({'mode': 'q2q'}, [_fld('mode', 'choice', 'q2q', choices=[])])

    preserve_posted_form_values(req)

    assert _initial(req, 'mode') == 'q2q'


def test_fields_modified_by_the_command_are_left_to_the_hook():
    req = _request({'y': '10', 'code': 'typed', 'x': '5'},
                   [_fld('y', 'integer', 100), _fld('code', 'codeedit', 'formatted'), _fld('x', 'integer', 3)],
                   extra={'cmd': 'modify_input', 'args': ['y'], 'kwargs': {'code': 'format'}})

    preserve_posted_form_values(req)

    assert _initial(req, 'y') == 100
    assert _initial(req, 'code') == 'formatted'
    assert _initial(req, 'x') == 5


def test_disabled_and_complex_fields_are_not_touched():
    req = _request({'locked': 'new', 'tbl': '{"columns": []}', 'upload': 'x', 'q': 'M', 'flag': 'on'},
                   [_fld('locked', 'text', 'old', disabled=True), _fld('tbl', 'table', 'old'),
                    _fld('upload', 'file', None), _fld('q', 'select2', 'L')])

    preserve_posted_form_values(req)

    assert _initial(req, 'locked') == 'old'
    assert _initial(req, 'tbl') == 'old'
    assert _initial(req, 'upload') is None
    assert _initial(req, 'q') == 'L'


@pytest.mark.parametrize(
    'method, cmd',
    [('GET', 'modify_input'), ('POST', ''), ('POST', 'command_hook'), ('POST', 'calculate')],
)
def test_only_a_posted_modify_or_load_button_is_affected(method, cmd):
    req = _request({'x': '99'}, [_fld('x', 'integer', 3)], method=method, cmd=cmd)

    preserve_posted_form_values(req)

    assert _initial(req, 'x') == 3


LOAD_EXTRA = {'cmd': 'load_table', 'from': 'upload_csv', 'to': 'csv_table', 'url': 'csv_url',
              'delimiter': 'delimiter', 'quoting': 'quoting'}


def test_load_button_keeps_the_other_typed_values_and_leaves_the_loaded_table_alone():
    schema = [_fld('delimiter', 'char', ','), _fld('csv_url', 'url', 'http://default'),
              _fld('normalize_units', 'checkbox', True), _fld('csv_table', 'table', 'loaded table'),
              _fld('upload_csv', 'file', None)]
    req = _request({'delimiter': '|', 'csv_url': '', 'csv_table': 'old text', 'other': '1'}, schema,
                   cmd='load_table', extra=dict(LOAD_EXTRA))

    preserve_posted_form_values(req)

    assert _initial(req, 'delimiter') == '|'
    assert _initial(req, 'csv_url') == ''
    assert _initial(req, 'normalize_units') is False  # unchecked by the user
    assert _initial(req, 'csv_table') == 'loaded table'
    assert _initial(req, 'upload_csv') is None


def test_the_target_field_of_a_load_is_never_replaced_by_the_posted_value():
    req = _request({'data': 'posted text'}, [_fld('data', 'text', 'loaded')], cmd='load_table',
                   extra={'cmd': 'load_table', 'from': 'data', 'to': 'data'})

    preserve_posted_form_values(req)

    assert _initial(req, 'data') == 'loaded'


def test_opening_a_saved_input_file_is_not_affected():
    # | the open-file post is a load_input post without any button data, the loaded values must stay
    schema = [_fld('normalize_units', 'checkbox', True), _fld('units', 'multiplechoice', ['m'], choices=['m', 'ft']),
              _fld('delimiter', 'char', ';')]
    req = _request({}, schema, cmd='load_input', extra={})

    preserve_posted_form_values(req)

    assert _initial(req, 'normalize_units') is True
    assert _initial(req, 'units') == ['m']
    assert _initial(req, 'delimiter') == ';'


@pytest.mark.parametrize(
    'cmd, extra',
    [
        ('modify_input', {'cmd': 'modify_input'}),
        ('load_table', {'cmd': 'load_table', 'from': 'upload', 'to': 'table'}),
    ],
)
def test_structural_actions_remember_a_new_upload(cmd, extra):
    upload = SimpleUploadedFile('fresh.txt', b'fresh contents', content_type='text/plain')
    req = _request(
        {'other': 'typed'},
        [_fld('upload', 'file'), _fld('table', 'table', 'loaded')],
        cmd=cmd,
        extra=extra,
        files={'upload': upload},
    )
    if cmd == 'load_table':
        upload.read()  # The CSV loader may already have consumed this stream.

    preserve_posted_form_values(req)

    remembered = _initial(req, 'upload')
    assert isinstance(remembered, FileInput)
    assert remembered.file_name == 'fresh.txt'
    assert remembered.file_bytes == b'fresh contents'


def test_invalid_structural_upload_is_reported_and_not_remembered():
    def reject_upload(_uploaded_file):
        raise ValidationError('This upload is rejected')

    req = _request(
        {},
        [_fld('upload', 'file', validators=[reject_upload])],
        files={'upload': SimpleUploadedFile('bad.txt', b'bad contents')},
    )
    req.fs.success = True

    preserve_posted_form_values(req)
    error = ActionPhase(req, '', '').validate()

    assert error == 'Error (VLD): Uploaded file validation failed: upload: This upload is rejected'
    assert req.fs.success is False
    assert _initial(req, 'upload') is None
