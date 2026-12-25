# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha

import os

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

import pytest

import qapi
from qutil import safe_execute
from qutil.mod_code_security import dangerous_keywords, UnsafeCodeError

# helpers that reach network, threads, request/settings, or hand out raw pandas objects
NEVER_EXPORT = [
    'QThread', 'fetch_url', 'url2text', 'url2html', 'soup2text', 'qaddr', 'qdomain', 'is_loggedin',
    'local_ip', 'user_process',
    'run_input_validators', 'list2table', 'qtbl', 'qdf', 'csv2df', 'np2df',
]


def test_exported_names_resolve_and_are_unique():
    assert len(qapi.__all__) == len(set(qapi.__all__))
    assert [name for name in qapi.__all__ if not hasattr(qapi, name)] == []
    assert not set(qapi.__qtypes__) & set(qapi.__evacon__)


def test_table_annotation_and_restricted_analysis_in_sandbox():
    code = """
def amounts(rows: qtable):
    return QTable(rows).to_qdf()['Amount']

r = amounts([{'Amount': 5}])
"""
    assert safe_execute(code)['r'] == [5]


def test_unsafe_helpers_are_not_exported():
    assert not set(NEVER_EXPORT) & set(qapi.__all__)
    assert not set(dangerous_keywords) & set(qapi.__all__)


def test_exported_helpers_run_in_sandbox():
    code = (
        "r = (nzv(None), nzs(None), truncate('abcdef', 3), word_count('a b c')[0],\n"
        "     to_python_expr('2x^2'), xpr_coeffs('3x-2y'), step2_spec('f', 'Go')['step'],\n"
        "     QTimezone.from_offset('+06:00') is not None)"
    )
    result = safe_execute(code)['r']
    assert result == (0, '', 'abc... Truncated', 3, '2*x**2', [3.0, -2.0], 'run', True)


def test_output_types_run_in_sandbox():
    result = safe_execute("r = qwarn('careful')")['r']
    assert str(result) == "careful"


@pytest.mark.parametrize("name", ['QThread', 'fetch_url', 'as_qtable'])
def test_unsafe_helpers_are_unavailable_in_sandbox(name):
    with pytest.raises((UnsafeCodeError, NameError)):
        safe_execute(f"{name}")



def test_core_helpers_in_sandbox():
    result = safe_execute("""
opts = {'initial': 1}
updated = dict2options(opts, initial=2)
data = {'zero': 0, 'amount': '1,200'}
r = (opts['initial'], updated['initial'], keep_format(data), QTable.from_kv(data).to_kv(),
     formula_order({'b': 'a + 1', 'a': '2'}), is_result_scalar(0))
""")['r']
    assert result == (1, 2, {'zero': 0, 'amount': 1200.0}, {'zero': 0, 'amount': '1,200'}, ['a', 'b'], True)


def test_results_and_table_headers_are_not_shared():
    source = {'result': 5, 'table': [], 'chart': None}
    assert qapi.result_values(source) == ({'result': 5}, {})
    assert source == {'result': 5, 'table': [], 'chart': None}
    table = qapi.QTable.from_kv({'a': 1}).to_dict()
    table['columns'][0] = 'Changed'
    assert qapi.QTable.from_kv().to_dict()['columns'] == ['Key', 'Value']


@pytest.mark.parametrize('values', [[], [float('nan')], [float('inf')]])
def test_chart_limits_reject_invalid_data(values):
    with pytest.raises(ValueError):
        qapi.auto_limit_bounds(values)
