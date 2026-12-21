# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha

from types import SimpleNamespace

import qsett

qsett.init()

from calc.views_request import CalculatorRequestProcessor


def _request(print_mode):
    input_doc = {'info': {'template': 'dynamic'}}
    output_doc = {'info': {'template': 'dynamic'}}
    return SimpleNamespace(
        print_mode=print_mode,
        context={
            'input': {'doc': input_doc},
            'output': {'doc': output_doc},
        },
        json_doc={'info': {'template': 'dynamic', 'input_blocks': [{'kind': 'fields'}]}},
    )


def test_flat_print_mode_uses_single_column_static_contexts():
    request = _request('flat')

    CalculatorRequestProcessor(request).prepare_render_context()

    info = request.json_doc['info']
    assert request.context['print_mode'] == 'flat'
    assert request.context['tabulator_print_all'] is True
    assert info['layout'] == 'tb'
    assert info['input_columns'] == info['output_columns'] == 1
    assert info['input_blocks'] == info['output_blocks'] == []
    assert info['inp1'] == info['out1'] == '*'
    assert info['tabulator_print_all'] is True
    assert info['template'] == 'tb'
    assert request.context['input']['doc']['info'] is info
    assert request.context['output']['doc']['info'] is info


def test_other_print_modes_are_propagated_without_changing_layout():
    request = _request('layout')
    original_info = dict(request.json_doc['info'])

    CalculatorRequestProcessor(request).prepare_render_context()

    assert request.context['print_mode'] == 'layout'
    assert request.json_doc['info']['print_mode'] == 'layout'
    assert request.json_doc['info'] == {**original_info, 'print_mode': 'layout'}
    assert 'tabulator_print_all' not in request.context
