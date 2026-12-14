# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha

from types import SimpleNamespace

import qsett

qsett.init()

from calc import views


def _run_lifecycle(monkeypatch, request, action_result):
    events = []
    cached_inputs = []
    output_results = []

    def build_input(_request, _func_id, _cid, _url_kwargs):
        events.append('input')

    def process_action(_request, _func_id):
        events.append('action')
        return action_result

    def cache_input(*args):
        cached_inputs.append(args)

    def build_output(_request, _func_id, _cid, result):
        events.append('output')
        output_results.append(result)

    monkeypatch.setattr(views, 'phase_build_input', build_input)
    monkeypatch.setattr(views, 'process_form_action', process_action)
    monkeypatch.setattr(views, 'cache_step2_input', cache_input)
    monkeypatch.setattr(views, 'phase_build_output', build_output)

    views.run_calculator_lifecycle(request, 'calc', 'card-1', {})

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
