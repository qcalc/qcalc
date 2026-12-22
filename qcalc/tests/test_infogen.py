# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha
# Tests generated with AI assistance. Reviewed and validated by the author.

import html
import inspect
import re

import pandas as pd
import pytest

import qsett

qsett.init()

from calc import QCals
from calculators.all.general.author.cal_infogen import infogen, infogen__info, _code_block


def _code(result):
    assert isinstance(result, dict), result
    block = result['Info Code']
    assert block.startswith('<div class="md-content">')
    match = re.search(r'<code[^>]*>(.*?)</code>', block, re.S)
    return html.unescape(match.group(1))


def test_code_block_fence_outgrows_backticks_in_code():
    block = _code_block("x = '```'\ny = '`'")

    assert block.startswith('````python\n')
    assert block.endswith('\n````')
    assert _code_block('x = 1').startswith('```python\n')


def test_infogen_output_is_escaped_markdown_code_block():
    block = infogen(source="def calc(a_type='<b>&', price=1.0):\n    '''Cost is $5 and $6.'''")['Info Code']

    assert '<pre>' in block and 'language-python' in block
    assert '<b>' not in block  # raw HTML is escaped inside the code block
    assert '$5' in block and 'math/tex' not in block


def test_infogen_default_example_generates_valid_code():
    code = _code(infogen())

    compile(code, '<infogen>', 'exec')
    assert 'def my_calc__info():' in code
    assert "'rate_pct'" in code


def test_infogen_fields_table_is_applied():
    fields = pd.DataFrame({
        'Argument': ['objective'],
        'Label': [''],
        'Help': ['Main goal'],
        'Choices': ['cost=Minimize Cost, service'],
        'Tab': [''],
        'Show When': [''],
    })
    code = _code(infogen(fields=fields))

    assert "'Main goal'" in code
    assert "'cost': 'Minimize Cost'" in code


def test_infogen_reports_notes_and_errors():
    result = infogen(source='def calc(unknown_type):', fields=pd.DataFrame())

    assert 'Notes' in result
    assert str(infogen(source='def (:')).startswith('Error (CIF)')


def test_infogen_resolves_standard_calculator_by_name(monkeypatch):
    from calculators.all.business.planning import cal_sop

    monkeypatch.setattr(QCals, 'quick_find_func', classmethod(lambda cls, name, scope='qpots': 'optima_sop'))
    monkeypatch.setattr(QCals, 'addr', classmethod(lambda cls, fid, scope='qpots': cal_sop.optima_sop))

    code = _code(infogen(source='optima_sop'))

    assert 'def optima_sop__info():' in code
    assert "'stability_enabled'" in code
    assert "table_sop_demand('sop_demand')" in code


def test_infogen_proper_words_are_applied_and_written():
    code = _code(infogen(source='def sop_plan(x=1.0)', proper='SOP'))

    assert "'title': 'SOP Plan'" in code
    assert "'proper': 'SOP'" in code


def test_infogen_public_keys_from_the_form():
    code = _code(infogen(
        source='def calc(a=1.0, b=2.0, c=3.0)',
        calculate='Solve', kins='eva, mycal', layout='lr', interactive=True, remember=False,
        table_out_all=True, anyof='a, b\nb, c', images_top='x/a.png, x/b.png',
        onsubmit='alert(1)', script='function f(v){\n    return v;\n}',
        extra="{'step2': [{'step': 'chart', 'caption': 'Chart', 'spec': {'field': 'Chart'}}]}",
    ))
    namespace = {}
    exec(code, namespace)
    info = namespace['calc__info']()

    assert info['calculate'] == 'Solve' and info['layout'] == 'lr'
    assert info['kins'] == 'eva, mycal'
    assert info['interactive'] is True and info['remember'] is False and info['table_out_all'] is True
    assert info['anyof'] == {'1': {'fields': ['a', 'b']}, '2': {'fields': ['b', 'c']}}
    assert info['images'] == {'top': ['x/a.png', 'x/b.png']}
    assert info['onsubmit'] == 'alert(1)'
    assert 'function f(v){' in info['script']
    assert info['step2'][0]['step'] == 'chart'


def test_infogen_defaults_add_no_optional_keys():
    code = _code(infogen(source='def calc(a=1.0)'))

    for key in ('interactive', 'remember', 'table_out_all', 'images', 'onsubmit', 'script', 'kins', 'anyof'):
        assert f"'{key}'" not in code


def test_infogen_own_info_is_consistent():
    info = infogen__info()
    schema = info['schema']
    tabs = {t['title']: t['fields'] for t in info['input_blocks'][0]['tabs']}

    assert tabs['Details'] == ['title', 'desc', 'calculate', 'tags', 'kins', 'proper', 'outputs']
    assert list(tabs) == ['Source', 'Details', 'Layout', 'Behavior', 'Script', 'Advanced']
    assert sorted(sum(tabs.values(), [])) == sorted(inspect.signature(infogen).parameters)
    assert info['calculate'] == 'Generate' and info['tags']
    assert schema['input_tabs']['initial'] == schema['output_tabs']['initial'] == 'auto'
    assert schema['scan_body']['initial'] is True


@pytest.mark.parametrize('inputs,outputs,mode_in,mode_out,expected', [
    (3, 4, 'auto', 'auto', (False, True)),
    (4, 3, 'auto', 'auto', (True, False)),
    (3, 4, 'yes', 'no', (True, False)),
    (4, 3, 'no', 'yes', (False, True)),
    (4, 4, 'no', 'no', (False, False)),
    (4, 4, 'auto', 'auto', (True, True)),
])
def test_independent_tabs(inputs, outputs, mode_in, mode_out, expected):
    args = ', '.join(f'x{i}=1.0' for i in range(inputs))
    code = _code(infogen(source=f'def calc({args})', outputs=', '.join('ABCD'[:outputs]),
                         input_tabs=mode_in, output_tabs=mode_out))
    namespace = {}
    exec(code, namespace)
    info = namespace['calc__info']()
    assert ('input_blocks' in info, 'output_blocks' in info) == expected
    assert info.get('layout') == ('tb' if any(expected) else None)
