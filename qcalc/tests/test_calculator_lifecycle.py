# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha

from types import SimpleNamespace

import qsett

qsett.init()

from calc import views
import calc.views_request as vfr
import calc.views_input_phase as vfa


def _run_lifecycle(monkeypatch, request, action_result):
    events = []
    cached_inputs = []
    output_results = []

    def build_input(_request, _func_id, _cid, _url_kwargs):
        events.append('input')

    class FakeActionPhase:
        def __init__(self, cid):
            self.cid = cid

        def run(self):
            events.append('action')
            return action_result

        def handle_step2_handoff(self, result):
            if request.fs.cmd != 'run_step':
                return False
            request.step2_status = result
            if request.fs.success:
                cached_inputs.append((self.cid, 'calc', request.json_d4f))
            return True

    def build_output(_request, _func_id, _cid, result):
        events.append('output')
        output_results.append(result)

    monkeypatch.setattr(
        vfr,
        'InputPhase',
        lambda request, func_id, cid, var_url_kwargs: SimpleNamespace(
            run=lambda: build_input(request, func_id, cid, var_url_kwargs)),
    )
    monkeypatch.setattr(
        vfr,
        'ActionPhase',
        lambda request, func_id, cid: FakeActionPhase(cid),
    )
    monkeypatch.setattr(
        vfr,
        'OutputPhase',
        lambda request, func_id, cid, result: SimpleNamespace(
            run=lambda: build_output(request, func_id, cid, result)),
    )

    vfr.CalculatorRequestProcessor(request).run_lifecycle('calc', 'card-1', {})

    return events, cached_inputs, output_results


def test_regular_action_builds_input_processes_action_then_builds_output(monkeypatch):
    request = SimpleNamespace(
        fs=SimpleNamespace(cmd='calculate', success=True),
        json_d4f={'value': 3},
    )

    events, cached_inputs, output_results = _run_lifecycle(monkeypatch, request, 'result')

    assert events == ['input', 'action', 'output']
    assert cached_inputs == []
    assert output_results == ['result']


def test_successful_run_step_caches_input_and_skips_output(monkeypatch):
    request = SimpleNamespace(
        fs=SimpleNamespace(cmd='run_step', success=True),
        json_d4f={'value': 3},
    )

    events, cached_inputs, output_results = _run_lifecycle(monkeypatch, request, 'step status')

    assert events == ['input', 'action']
    assert cached_inputs == [('card-1', 'calc', {'value': 3})]
    assert output_results == []
    assert request.step2_status == 'step status'


def test_failed_run_step_skips_cache_and_output(monkeypatch):
    request = SimpleNamespace(
        fs=SimpleNamespace(cmd='run_step', success=False),
        json_d4f={'value': 3},
    )

    events, cached_inputs, output_results = _run_lifecycle(monkeypatch, request, 'validation error')

    assert events == ['input', 'action']
    assert cached_inputs == []
    assert output_results == []
    assert request.step2_status == 'validation error'


def test_input_phase_builds_metadata_form_preferences_and_context(monkeypatch):
    events = []
    request = SimpleNamespace(
        method='GET',
        context={},
        fs=SimpleNamespace(),
        input_form=SimpleNamespace(),
    )

    monkeypatch.setattr(vfa.QCals, 'addr', lambda func_id: events.append(('addr', func_id)) or 'ADDR')
    monkeypatch.setattr(
        vfa,
        'read_calculator_metadata',
        lambda func_id: events.append(('metadata', func_id)) or {
            'clean': True,
            'info': {'inp1': '*', 'input_blocks': []},
        },
    )
    monkeypatch.setattr(vfa, 'get_fhelp', lambda func_id: events.append(('help', func_id)) or 'HELP')
    monkeypatch.setattr(
        vfa.ut,
        'specified_args',
        lambda source, spec, empty_spec='': events.append(('specified', spec)) or ['field'],
    )
    monkeypatch.setattr(vfa, 'normalize_layout_blocks', lambda blocks, source: blocks)
    monkeypatch.setattr(vfa, 'has_dynamic_layout', lambda info: True)

    def build_form(phase):
        events.append(('form', phase.func_id, phase.cid, phase.var_url_kwargs))
        phase.request.input_form.schema = []
        phase.request.input_form.data = {}
        phase.request.input_form.schema_to_function = []

    monkeypatch.setattr(vfa.InputPhase, 'build_input_form_schema', build_form)
    monkeypatch.setattr(
        vfa.InputPhase,
        'apply_effective_prefs',
        lambda self: events.append('prefs'),
    )
    monkeypatch.setattr(
        vfa,
        'build_dynamic_form_context',
        lambda *args: events.append('context') or {'form': None},
    )

    vfa.InputPhase(request, 'calc', 'card-1', {'field': 1}).run()

    assert events == [
        ('addr', 'calc'),
        ('metadata', 'calc'),
        ('help', 'calc'),
        ('specified', '*'),
        ('form', 'calc', 'card-1', {'field': 1}),
        'prefs',
        'context',
    ]
    assert request.json_doc['info']['help'] == 'HELP'
    assert request.context['input'] == {'form': None}
