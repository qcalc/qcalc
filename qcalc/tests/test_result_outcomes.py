# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha
# Tests generated with AI assistance. Reviewed and validated by the author.

from datetime import datetime
from types import SimpleNamespace

import pytest

import qsett

qsett.init()

from calc.views_output_phase import OutputPhase
from qcore import Qty, qchat, QTable
from qutil import FormFlowState, OutputFormState


def test_qchat_renders_as_scrollable_html_output():
    request = SimpleNamespace(
        pref={},
        fs=FormFlowState(),
        token='',
        output_form=OutputFormState(),
        ojson_d4f={},
        json_doc={'info': {'out1': '', 'output_blocks': []}},
    )

    OutputPhase(request, 'ai_chat', 'chat1', {'Conversation': qchat('<p>Hello</p>')}).build_output_form_schema()

    assert request.output_form.schema[0]['type'] == 'html'
    rendered = str(request.output_form.schema[0]['initial'])
    assert 'class="elem-wrapper chat-wrap"' in rendered
    assert 'class="qchat"' in rendered
    assert 'class="fullscreen-square"' in rendered
    assert 'toggleFullscreen' in rendered
    assert 'role="log"' in rendered
    assert '<p>Hello</p>' in rendered
    assert 'scrollHeight' in rendered


def _render_table(table=None, **info):
    request = SimpleNamespace(
        pref={},
        fs=FormFlowState(),
        token='',
        output_form=OutputFormState(),
        ojson_d4f={}, json_doc={'info': {'out1': '', 'output_blocks': [], **info}},
    )
    table = table or {'columns': ['Material', 'Quantity'], 'data': [['Cement', 5], ['Sand', 7]]}
    OutputPhase(request, 'x', 'c1', {'Method Comparison': table}).build_output_form_schema()
    return str(request.output_form.schema[0]['initial'])


RIGHT = 'tabulator-hozalign="right" tabulator-headerhozalign="right"'


def test_out_schema_formats_the_output_table_header_and_paging():
    rendered = _render_table(out_schema={'Method Comparison': {'attrs': {
        'col_widths': {'Material': {'max': 140, 'wrap': True}}, 'page_all': True}}})

    assert '<th tabulator-maxwidth="140" tabulator-formatter="textarea">Material</th>' in rendered
    assert f'<th {RIGHT}>Quantity</th>' in rendered
    assert 'data-page-all="true"' in rendered


def test_out_schema_page_all_overrides_table_out_all_for_one_table():
    schema = {'Method Comparison': {'attrs': {'page_all': False}}}

    assert 'data-page-all' not in _render_table(table_out_all=True, out_schema=schema)
    assert 'data-page-all="true"' in _render_table(table_out_all=True)


def test_numeric_output_columns_are_right_aligned_and_the_author_can_override():
    table = {'columns': ['Item', 'Note', 'Qty', 'Price'],
             'data': [['a', 'x', Qty(1000, 'kg'), '3 %'], ['b', 'y', Qty(2, 'kg'), '-']]}

    rendered = _render_table(table)
    assert f'<th {RIGHT}>Qty | kg</th>' in rendered
    assert f'<th {RIGHT}>Price</th>' in rendered
    assert '<th>Item</th>' in rendered and '<th>Note</th>' in rendered

    left = _render_table(table, out_schema={'Method Comparison': {'attrs': {'align': {'Qty': 'left', 'Price': 'left'}}}})
    assert RIGHT not in left
    assert '<th tabulator-hozalign="left" tabulator-headerhozalign="left">Qty | kg</th>' in left


def _titles(result, out_schema):
    request = SimpleNamespace(
        pref={}, fs=FormFlowState(), token='',
        output_form=OutputFormState(),
        ojson_d4f={}, json_doc={'info': {'out1': '', 'output_blocks': [], 'out_schema': out_schema}},
    )
    OutputPhase(request, 'x', 'c1', result).build_output_form_schema()
    return [s['name'] for s in request.output_form.schema], request


def test_out_schema_type_map_shows_a_dict_as_a_key_value_table():
    names, request = _titles({'Spices': {'Cumin': '5 g', 'Salt': '12 g'}, 'Total': 5},
                             {'Spices': {'type': 'kv', 'attrs': {'page_all': True}}})

    assert names == ['spices__r', 'total__r']
    assert '<th>Key</th>' in str(request.output_form.schema[0]['initial'])
    assert 'data-page-all="true"' in str(request.output_form.schema[0]['initial'])

    names, request = _titles({'Cumin': '5 g', 'Salt': '12 g'}, {'result': {'type': 'kv'}})  # a top-level dict
    assert names == ['result__r']
    assert 'Cumin' in str(request.output_form.schema[0]['initial'])


def test_out_schema_rejects_an_unknown_type():
    with pytest.raises(ValueError, match="type 'mapp' is not supported"):
        _titles({'Spices': {'a': 1}}, {'Spices': {'type': 'mapp'}})


def test_from_kv_is_one_key_value_table_while_a_plain_dict_is_one_result_per_key():
    rendered = _render_table(QTable.from_kv({'Cement': 5, 'Sand': '7 kg'}))

    assert '<th>Key</th>' in rendered and 'Value</th>' in rendered
    assert 'Cement' in rendered and 'Sand' in rendered

    request = SimpleNamespace(
        pref={}, fs=FormFlowState(), token='',
        output_form=OutputFormState(),
        ojson_d4f={}, json_doc={'info': {'out1': '', 'output_blocks': []}},
    )
    OutputPhase(request, 'x', 'c1', {'Cement': 5, 'Sand': '7 kg'}).build_output_form_schema()
    assert [s['name'] for s in request.output_form.schema] == ['cement__r', 'sand__r']


@pytest.mark.parametrize('value', [True, False])
def test_boolean_output_uses_a_readonly_checkbox(value):
    request = SimpleNamespace(
        pref={}, fs=FormFlowState(), token='',
        output_form=OutputFormState(),
        ojson_d4f={}, json_doc={'info': {'out1': '', 'output_blocks': []}},
    )

    OutputPhase(request, 'x', 'c1', {'Enabled': value}).build_output_form_schema()

    schema = request.output_form.schema[0]
    assert schema['type'] == 'checkbox'
    assert schema['initial'] is value
    assert schema['attrs'] == {'disabled': True}


def test_datetime_output_uses_a_space_between_date_and_time():
    request = SimpleNamespace(
        pref={}, fs=FormFlowState(), token='',
        output_form=OutputFormState(),
        ojson_d4f={}, json_doc={'info': {'out1': '', 'output_blocks': []}},
    )

    OutputPhase(request, 'x', 'c1', {
        'Run At': datetime(2026, 12, 24, 15, 30, 45),
    }).build_output_form_schema()

    assert request.output_form.schema[0]['initial'] == '2026-12-24 15:30:45'


def test_boolean_table_column_emits_column_metadata():
    table = {'columns': ['Enabled'], 'data': [[True], [False]]}

    rendered = _render_table(table)

    assert 'data-qcalc-type="boolean"' in rendered
    assert 'data-qcalc-key="Enabled"' in rendered


def test_mixed_table_emits_metadata_for_object_boolean_column():
    table = {'columns': ['Name', 'Enabled'], 'data': [['A', True], ['B', False]]}

    rendered = _render_table(table)

    assert rendered.count('data-qcalc-type="boolean"') == 1
