# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha
# Tests generated with AI assistance. Reviewed and validated by the author.

from types import SimpleNamespace

import qsett
qsett.init()

import json
import pandas as pd
import pytest
from qconst import TOK_INDEX_SEP, TOK_PART_UOM, TOK_UOM

import calc.views_action_phase as vfa
import calc.views_form_data as vfd
from calc.mod_hookctx import HookContext
from calc.views_input_phase import InputPhase
from calc.views_form_data import saved_io_response
from calc.views_action_phase import (
    ActionPhase,
)
from qcore import qerror, qinfo, qwarn
from qutil import FormFlowState, InputFormState
from qutil.mod_commands import CalcCommand, PREPARED_INPUT_COMMANDS, STRUCTURAL_COMMANDS


def test_command_wire_values_and_structural_binding():
    assert json.dumps(CalcCommand.RUN_STEP) == '"run_step"'
    assert PREPARED_INPUT_COMMANDS == {'load_input', 'load_table', 'modify_input'}
    assert STRUCTURAL_COMMANDS - PREPARED_INPUT_COMMANDS == {'edit_table', 'display_table', 'resize_table'}


@pytest.mark.parametrize('method,cmd,mode,valid', [
    ('GET', 'calculate', 0, None),
    ('POST', 'calculate', 1, None),
    ('POST', 'modify_input', 0, None),
    ('POST', 'load_table', 0, None),
    ('POST', 'load_input', 0, None),
    ('POST', 'edit_table', 0, True),
    ('POST', 'calculate', 0, False),
    ('POST', 'calculate', 0, True),
])
def test_form_binding_policy(monkeypatch, method, cmd, mode, valid):
    from django.http import QueryDict
    from unittest.mock import Mock

    request = SimpleNamespace(method=method, fs=FormFlowState(cmd=cmd),
                              POST=QueryDict('x=1'), FILES={'upload': object()})
    doc = {'name': 'f', 'info': {'proper': {}}}
    initial = {'x': 0}
    form_class = Mock()
    form_class.return_value.is_valid.return_value = valid
    form_class.return_value.cleaned_data = {'x': 1}
    monkeypatch.setattr(vfd, 'create_dynamic_form_class', lambda *args: form_class)
    monkeypatch.setattr(vfd.FileInput, 'from_upload', lambda name, upload: 'wrapped')
    context = vfd.build_dynamic_form_context(request, [], initial, [], doc, 'card', mode)
    if valid is None:
        form_class.assert_called_once_with(initial)
        form_class.return_value.is_valid.assert_not_called()
        assert 'clean' not in doc
    else:
        form_class.assert_called_once_with(request.POST, request.FILES)
        assert doc['clean'] is valid
    assert context['data'] == ({'x': 1, 'upload': 'wrapped'} if valid else initial)


def test_hook_availability_is_per_request_and_full_hook_name(monkeypatch):
    from calc.mod_mfunc import hook_available

    calls = []

    def exists(name):
        calls.append(name)
        return name == 'f__input'

    monkeypatch.setattr(vfa.QCals, 'func_exists', exists)
    request = SimpleNamespace()
    for _ in range(2):
        assert hook_available(request, 'f__input')
        assert not hook_available(request, 'f__schema')
        assert not hook_available(request, 'g__input')
    assert hook_available(SimpleNamespace(), 'f__input')
    assert calls == ['f__input', 'f__schema', 'g__input', 'f__input']


def get_quantity_unit_fields(request, name):
    phase = InputPhase.__new__(InputPhase)
    phase.request = request
    return phase.get_quantity_unit_fields(name)


def _has_large_dataframe(data_dict, max_cells):
    return ActionPhase._has_large_dataframe(data_dict, max_cells)


def build_calculator_arguments(request):
    return ActionPhase(request, '', '')._build_calculator_arguments()


def execute_calculator(request, func_id, arg_dict=None):
    return ActionPhase(request, func_id, '')._execute_calculator(arg_dict)


# large dataframe guard -------------------------------------------------------------------------------------------

def test_a_dataframe_above_the_limit_is_large_and_one_at_the_limit_is_not():
    df = pd.DataFrame({'a': [1, 2], 'b': [3, 4]})  # 4 cells

    assert _has_large_dataframe({'t': df}, 3)
    assert not _has_large_dataframe({'t': df}, 4)


def test_a_qtbl_dict_counts_its_data_cells():
    table = {'columns': ['a', 'b'], 'data': [[1, 2], [3, 4], [5, 6]]}

    assert _has_large_dataframe({'t': table}, 5)
    assert not _has_large_dataframe({'t': table}, 6)


def test_tables_nested_in_dicts_and_lists_are_found():
    df = pd.DataFrame({'a': range(10)})

    assert _has_large_dataframe({'x': {'y': [1, {'z': df}]}}, 5)
    assert _has_large_dataframe([(1, df)], 5)


def test_data_without_tables_is_never_large():
    assert not _has_large_dataframe({'a': 1, 'b': 'text', 'c': [1, 2, 3], 'd': {}}, 0)


# quantity unit fields --------------------------------------------------------------------------------------------

def test_unit_fields_of_a_quantity_are_found_by_name():
    schema = [
        {'name': 'mass', 'type': 'float'},
        {'name': 'mass' + TOK_UOM, 'type': 'uom'},
        {'name': 'mass' + TOK_INDEX_SEP + '2' + TOK_PART_UOM, 'type': 'uomx'},
        {'name': 'masses' + TOK_UOM, 'type': 'uom'},  # | other field that merely starts with the name
        {'name': 'mass_other', 'type': 'text'},
    ]
    request = SimpleNamespace(input_form=InputFormState(schema=schema))

    names = [f['name'] for f in get_quantity_unit_fields(request, 'mass')]

    assert 'mass' + TOK_UOM in names
    assert 'mass' + TOK_INDEX_SEP + '2' + TOK_PART_UOM in names
    assert 'mass_other' not in names
    assert 'mass' not in names


def test_a_field_without_unit_fields_gives_an_empty_list():
    request = SimpleNamespace(input_form=InputFormState(schema=[{'name': 'a', 'type': 'text'}]))

    assert get_quantity_unit_fields(request, 'a') == []


# data for function -----------------------------------------------------------------------------------------------

def _d4f_request(data, s2f, schema=None):
    return SimpleNamespace(input_form=InputFormState(
        data=data,
        schema_to_function=s2f,
        schema=schema or [{'type': s['type']} for s in s2f],
    ))


def test_plain_fields_are_copied_to_the_function_data():
    request = _d4f_request({'a': 1, 'b': 'x'}, [{'type': ''}, {'type': ''}])

    build_calculator_arguments(request)

    assert request.json_d4f == {'a': 1, 'b': 'x'}


def test_a_quantity_is_joined_with_its_unit():
    request = _d4f_request({'mass': 3, 'mass_uom': 'kg'}, [{'type': 'qty', 'parts': 1}, {'type': 'uom'}])

    build_calculator_arguments(request)

    assert request.json_d4f == {'mass': '3 kg'}


def test_a_multi_part_quantity_is_joined_in_all_parts():
    data = {'t': 1, 't_uom': 'hr', 't2': 30, 't2_uom': 'min'}
    s2f = [{'type': 'qty', 'parts': 2}, {'type': 'uom'}, {'type': 'qty'}, {'type': 'uom'}]
    request = _d4f_request(data, s2f)

    build_calculator_arguments(request)

    assert request.json_d4f == {'t': '1 hr, 30 min'}


def test_a_composite_quantity_is_joined_pair_by_pair():
    request = _d4f_request({'q': [1, 'm', 2, 'cm']}, [{'type': 'c'}], schema=[{'type': 'qty'}])

    build_calculator_arguments(request)

    assert request.json_d4f == {'q': '1 m, 2 cm'}


def test_list_items_are_gathered_under_the_list_name():
    sep = TOK_INDEX_SEP
    data = {'items': 1, f'items{sep}2': 2, f'items{sep}3': 3, 'after': 'x'}
    s2f = [{'type': 'qlist'}, {'type': 'x'}, {'type': 'x'}, {'type': ''}]
    request = _d4f_request(data, s2f)

    build_calculator_arguments(request)

    assert request.json_d4f == {'items': [1, 2, 3], 'after': 'x'}


def test_a_table_json_text_becomes_a_dataframe():
    payload = json.dumps({'columns': ['a', 'b'], 'data': [[1, 2], [3, 4]]})
    request = _d4f_request({'t': payload}, [{'type': 'table'}])

    build_calculator_arguments(request)

    df = request.json_d4f['t']
    assert list(df.columns) == ['a', 'b']
    assert df.values.tolist() == [[1, 2], [3, 4]]


def test_a_dataframe_is_kept_as_it_is():
    df = pd.DataFrame({'a': [1]})
    request = _d4f_request({'t': df}, [{'type': 'table'}])

    build_calculator_arguments(request)

    assert request.json_d4f['t'] is df


@pytest.mark.parametrize('value', ['', 'null', 'None', '  ', 'not json'])
def test_an_empty_or_invalid_table_text_becomes_an_empty_dataframe(value):
    request = _d4f_request({'t': value}, [{'type': 'table'}])

    build_calculator_arguments(request)

    assert request.json_d4f['t'].empty


def test_a_missing_table_stays_none():
    request = _d4f_request({'t': None}, [{'type': 'table'}])

    build_calculator_arguments(request)

    assert request.json_d4f['t'] is None


def test_a_qtbl_stays_a_plain_dict():
    table = {'columns': ['a'], 'data': [[1]]}
    request = _d4f_request({'t': json.dumps(table), 'u': table, 'v': None}, [{'type': 'tbl'}] * 3)

    build_calculator_arguments(request)

    assert request.json_d4f['t'] == table
    assert request.json_d4f['u'] is table
    assert request.json_d4f['v'] is None


def test_a_key_value_table_becomes_a_dict_and_blank_rows_are_dropped():
    table = {'columns': ['Key', 'Value'], 'data': [['a', 1], ['', ''], ['b', 'x']]}
    request = _d4f_request({'m': json.dumps(table), 'n': None}, [{'type': 'kv'}] * 2)

    build_calculator_arguments(request)

    assert request.json_d4f == {'m': {'a': 1, 'b': 'x'}, 'n': None}


def test_a_key_value_row_without_a_key_is_an_error():
    request = _d4f_request({'m': {'columns': ['Key', 'Value'], 'data': [['', 5]]}}, [{'type': 'kv'}])

    with pytest.raises(ValueError, match='needs a key'):
        build_calculator_arguments(request)


@pytest.mark.parametrize('value', ['', 'null', 'bad json', '[1, 2]'])
def test_an_empty_invalid_or_non_dict_qtbl_text_becomes_an_empty_table_dict(value):
    request = _d4f_request({'t': value}, [{'type': 'tbl'}])

    build_calculator_arguments(request)

    assert request.json_d4f['t'] == {'columns': [], 'data': []}


def test_file_fields_are_passed_on_and_unknown_types_are_omitted():
    request = _d4f_request({'f': 'file-obj', 'i': 'img-obj', 'z': 1}, [{'type': 'file'}, {'type': 'image'}, {'type': 'zzz'}])

    build_calculator_arguments(request)

    assert request.json_d4f == {'f': 'file-obj', 'i': 'img-obj'}


# post-processing and run -----------------------------------------------------------------------------------------

class _Form:
    def __init__(self, errors):
        self.errors = errors


def _post_request(cmd='', method='POST', clean=True, data=None, info=None, **extra):
    base_info = {'related': {}, 'xpr': False, 'url': False, 'loop': False}
    base_info.update(info or {})
    request = SimpleNamespace(
        method=method, fs=FormFlowState(cmd=cmd or ('calculate' if method == 'POST' else '')), FILES={},
        json_doc={'clean': clean, 'info': base_info},
        input_form=InputFormState(), json_d4f={},
        context={'input': {'data': data if data is not None else {}, 'form': None}},
        pref={}, token=None, token_state=False, times={})
    for key, value in extra.items():
        setattr(request, key, value)
    return request


def _run_action(request, func_id='f'):
    return ActionPhase(request, func_id, '').run()


@pytest.mark.parametrize('cmd', ['calculate', 'save_io', 'save_input', 'save_variant', 'create_variant', 'run_step'])
def test_an_invalid_post_reports_the_form_errors_and_fails(cmd, monkeypatch):
    from calc.views_output_phase import OutputPhase

    request = _post_request(cmd=cmd, clean=False)
    monkeypatch.setattr(ActionPhase, 'prepare', lambda self: pytest.fail('invalid input reached preparation'))
    request.context['input']['form'] = _Form({'a': ['Required'], '__all__': ['Bad combination']})

    result = _run_action(request)

    assert result.startswith('Error (VLD): Input validation failed: ')
    assert 'a: Required' in result
    assert 'Form: Bad combination' in result
    assert request.fs.success is False
    assert request.fs.validation_error == result
    if cmd == 'run_step':
        assert ActionPhase(request, 'f', 'card').handle_step2_handoff(result)
        assert request.step2_status == result
    else:
        monkeypatch.setattr(vfd.QSave, 'clear', lambda: pytest.fail('cleared saved IO'))
        monkeypatch.setattr(OutputPhase, 'transfer_calculator_result', lambda self: pytest.fail('transferred result'))
        OutputPhase(request, 'f', 'card', result)._publish_result()


def test_invalid_save_io_returns_validation_error_not_previous_download(monkeypatch):
    from calc import views

    request = _post_request(cmd='save_io', clean=False)
    monkeypatch.setattr(views.CalculatorRequestProcessor, 'prepare', lambda self: _run_action(self.request))
    monkeypatch.setattr(views.QSave, 'getp', lambda: pytest.fail('read stale saved IO'))
    response = views.run_calculator_json_view(request, fname='f')
    assert response.status_code == 400
    assert json.loads(response.content)['error'].startswith('Error (VLD):')


@pytest.mark.parametrize('cmd', ['calculate', 'save_io'])
def test_get_execution_does_not_require_a_bound_post(cmd, monkeypatch):
    request = _post_request(cmd=cmd, method='GET', clean=False)
    monkeypatch.setattr(ActionPhase, '_run_calculation', lambda self: 'executed')
    assert _run_action(request) == 'executed'
    assert request.fs.success


def test_an_invalid_post_without_form_errors_gets_the_generic_message():
    request = _post_request(cmd='calculate', clean=False)

    result = _run_action(request)

    assert result == 'Error (VLD): Input validation failed. Please review the highlighted input fields.'
    assert request.fs.success is False


def test_a_get_without_command_does_nothing():
    request = _post_request(method='GET', clean=False)

    assert _run_action(request) == ''
    assert request.fs.success is True


def test_a_clean_post_without_command_runs_the_function(monkeypatch):
    calls = []

    def fake_execute(self, arg_dict):
        calls.append((self.func_id, dict(arg_dict)))
        return arg_dict, 'RESULT'

    monkeypatch.setattr(ActionPhase, '_execute_calculator', fake_execute)
    monkeypatch.setattr(vfa, 'user_name', lambda request: 'tester')
    monkeypatch.setattr(vfa, 'user_ip', lambda request: '127.0.0.1')
    request = _post_request(data={'a': 1})
    request.input_form.schema_to_function = [{'type': ''}]

    result = _run_action(request)

    assert result == 'RESULT'
    assert calls == [('f', {'a': 1})]
    assert request.json_doc['fxpr'] == ''
    assert request.fs.success is True


def test_the_related_fields_take_the_cleaned_values():
    request = _post_request(
        cmd='open_input', data={'a': 5}, info={'related': {'r': {'fields': {'a': None}}}})

    _run_action(request)

    assert request.json_doc['info']['related']['r']['fields']['a'] == 5


@pytest.mark.parametrize('cmd,text', [
    ('open_input', 'Input data is entered from file'),
    ('display_variant', 'Input data is entered from variant'),
    ('display_example', 'Input data is entered from example'),
    ('modify_input', 'Input section updated'),
    ('unknown', 'Input section updated'),
])
def test_informational_commands_return_an_info_message(cmd, text):
    request = _post_request(cmd=cmd)

    result = _run_action(request)

    assert isinstance(result, qinfo)
    assert text in str(result)


def test_modify_returns_the_message_of_the_hook():
    message = qwarn('check the value')
    request = _post_request(cmd='modify_input', _modify_message=message)

    assert _run_action(request) is message


def test_a_reload_trigger_reports_nothing():
    request = _post_request(cmd='modify_input')
    request.fs.extra = {'reload': True}

    assert _run_action(request) == ''


def test_a_post_that_is_not_clean_fails_the_request_even_for_modify():
    request = _post_request(cmd='modify_input', clean=False)

    _run_action(request)

    assert request.fs.success is False


def test_save_input_stores_the_input_for_download(monkeypatch):
    saved = {}
    monkeypatch.setattr(vfd.QSave, 'clear', lambda: saved.clear())
    monkeypatch.setattr(vfd.QSave, 'setp', lambda value: saved.update(value))
    request = _post_request(cmd='save_input', data={'a': 1})
    request.input_form.data = {'a': 1}
    request.input_form.schema_to_function = [{'type': ''}]

    result = _run_action(request)

    assert saved == {'function': 'f', 'input': {'a': 1}}
    assert isinstance(result, qinfo)


def test_saving_an_owned_variant_updates_that_variant(monkeypatch):
    saved = []
    monkeypatch.setattr(vfa, 'user_name', lambda request: 'tester')
    monkeypatch.setattr(vfa, 'is_loggedin', lambda request: False)
    monkeypatch.setattr(vfa.QInput, 'set_variant', lambda *args: saved.append(args) or 7)
    request = _post_request(cmd='save_variant', data={'a': 1})
    request.input_form.schema_to_function = [{'type': ''}]
    request.fs.variant = 7
    request.fs.var_owner = 'tester'
    request.fs.var_title = 'My variant'

    result = _run_action(request)

    assert saved == [('f', 7, {'function': 'f', 'input': {'a': 1}, 'description': 'My variant'})]
    assert request.fs.variant == 7
    assert 'saved' in str(result)


def test_saving_a_shared_variant_as_another_user_creates_a_copy(monkeypatch):
    saved = []
    shared = []
    monkeypatch.setattr(vfa, 'user_name', lambda request: 'tester')
    monkeypatch.setattr(vfa, 'is_loggedin', lambda request: True)
    monkeypatch.setattr(vfa.QInput, 'set_variant', lambda *args: saved.append(args) or 9)
    monkeypatch.setattr(
        vfa.QInput,
        'save_shared_cal',
        lambda *args, **kwargs: shared.append((args, kwargs)),
    )
    request = _post_request(cmd='save_variant', data={'a': 1}, token='shared-token')
    request.input_form.schema_to_function = [{'type': ''}]
    request.fs.variant = 7
    request.fs.var_owner = 'owner'
    request.fs.var_title = 'Shared variant'
    request.token_state = False

    result = _run_action(request)

    assert saved == [('f', 0, {'function': 'f', 'input': {'a': 1}, 'description': 'Shared variant'})]
    assert shared == [(('f', 'shared-token'), {'check_only': False})]
    assert request.fs.variant == 9
    assert 'created' in str(result)


def test_command_hook_receives_the_context_and_the_function_kwargs(monkeypatch):
    seen = []

    def hook(ctx, button_action, kwargs):
        seen.append((ctx, button_action.command, kwargs))
        return 'DONE'

    monkeypatch.setattr(vfa.QCals, 'func_exists', lambda name: name == 'f__command')
    monkeypatch.setattr(vfa.QCals, 'addr', lambda name: hook)
    hook_ctx = HookContext(
        func_id='f', cmd='command_hook',
        extra={'cmd': 'command_hook', 'args': ['validate'], 'kwargs': {}},
    )
    request = _post_request(cmd='command_hook', data={'a': 1}, hook_ctx=hook_ctx)
    request.input_form.data = {'a': 1}
    request.input_form.schema_to_function = [{'type': ''}]

    result = _run_action(request)

    assert result == 'DONE'
    assert seen == [(hook_ctx, 'validate', {'a': 1})]


def test_a_missing_command_hook_is_an_error(monkeypatch):
    monkeypatch.setattr(vfa.QCals, 'func_exists', lambda name: False)
    request = _post_request(cmd='command_hook')

    result = _run_action(request)

    assert isinstance(result, qerror)
    assert 'f__command: not found' in str(result)
    assert request.fs.success is False


def test_an_exception_while_processing_becomes_an_error():
    request = _post_request(cmd='open_input')
    request.context = {}  # | no 'input' key

    result = _run_action(request)

    assert isinstance(result, qerror)
    assert 'Error (POSTP)' in str(result)
    assert request.fs.success is False


# function call ---------------------------------------------------------------------------------------------------

def _call_request(memory_allowed=True, remember=True):
    return SimpleNamespace(
        times={}, pref={'memory': 7 if memory_allowed else 0}, fs=FormFlowState(remember=remember),
        json_doc={'info': {'remember': True}})


@pytest.fixture
def func_env(monkeypatch):
    env = SimpleNamespace(executed=[], remembered=[])
    monkeypatch.setattr(vfa, 'apply_persistent_request_prefs', lambda request: None)

    def execute(func_id, args, timeout, pref, request):
        env.executed.append((func_id, args, timeout))
        return 'OK'

    monkeypatch.setattr(vfa, 'execute_calculator_function', execute)
    monkeypatch.setattr(vfa.QMem, 'setf', lambda func_id, data: env.remembered.append((func_id, data)))
    return env


def test_the_function_is_executed_with_the_unflattened_arguments(func_env):
    request = _call_request()

    arg_dict, result = execute_calculator(request, 'f', {'a': 1, 'b__c': 2})

    assert result == 'OK'
    assert arg_dict == {'a': 1, 'b__c': 2}
    assert func_env.executed[0][0] == 'f'
    assert 'func (ms)' in request.times


def test_the_input_is_remembered_after_a_run(func_env):
    request = _call_request()

    execute_calculator(request, 'f', {'a': 1})

    assert func_env.remembered == [('f', {'a': 1})]


def test_the_input_is_not_remembered_when_memory_is_off_or_the_calculator_opts_out(func_env):
    off = _call_request(memory_allowed=False)
    opted_out = _call_request()
    opted_out.json_doc['info']['remember'] = False
    not_asked = _call_request(remember=False)

    for request in (off, opted_out, not_asked):
        execute_calculator(request, 'f', {'a': 1})

    assert func_env.remembered == []


@pytest.mark.parametrize('configured,expected', [
    (5000, 900), (0, 1), (-3, 1), ('30', 30), ('bad', 60), (None, 60), (12.7, 12)])
def test_the_execution_timeout_is_clamped_to_a_valid_range(func_env, configured, expected):
    request = _call_request()
    request.pref['execution_timeout'] = configured

    execute_calculator(request, 'f', {})

    assert func_env.executed[0][2] == expected


def test_a_failing_function_call_becomes_an_error_result(monkeypatch, func_env):
    def boom(*args, **kwargs):
        raise RuntimeError('boom')

    monkeypatch.setattr(vfa, 'execute_calculator_function', boom)
    request = _call_request()

    arg_dict, result = execute_calculator(request, 'f', {'a': 1})

    assert isinstance(result, qerror)
    assert 'Error (FCBN): boom' in str(result)
    assert request.fs.success is False
    assert arg_dict == {'a': 1}


def test_missing_arguments_are_treated_as_empty(func_env):
    request = _call_request()

    arg_dict, result = execute_calculator(request, 'f')

    assert arg_dict == {}
    assert result == 'OK'


# saved input -----------------------------------------------------------------------------------------------------

def test_the_saved_input_is_returned_as_json(monkeypatch):
    monkeypatch.setattr(vfd.QSave, 'getp', lambda: {'function': 'f', 'input': {'a': 1}})

    response = saved_io_response(None)

    assert json.loads(response.content) == {'function': 'f', 'input': {'a': 1}}
