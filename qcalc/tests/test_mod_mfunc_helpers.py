# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha
# Tests moved from qcalc/calc/mod_mfunc.py — improved assertions based on original examples

import logging

import qsett
import pytest
from qcore import qfunc, QFunc, QFuncArgs
from calc import QCals
from qcalc.calc import mod_mfunc
from qcalc.calc.mod_mfunc import call_meta_mapping, func_meta, get_fdef, get_fhelp
# from qvars import qfunc_info
from calculators.all.health import bodyfat
from calculators.all.family import gold
DO_PRINT = False


@pytest.mark.parametrize('output', [{'total': 10}, 10, 'gold', [1, 2], None])
def test_chained_result(monkeypatch, output):
    tag = mod_mfunc.DICT_CLASS_FUNC
    calls = []

    def child(values):
        calls.append('child')
        values.append(2)
        return output

    def parent(x):
        x = QFunc(x)
        assert x.inputs == {'values': [1]}
        assert not calls
        assert x.outputs is output
        assert x.outputs is output
        assert calls == ['child']
        assert x.inputs == {'values': [1]}
        return 'done'

    def root(y):
        assert y[tag] == 'parent'
        y = QFunc(y)
        assert y.inputs['x']['values'] == [1]
        assert y.outputs == 'done'
        return y.outputs

    functions = {'root': root, 'parent': parent, 'child': child}
    monkeypatch.setattr(QCals, 'addr', functions.__getitem__)
    monkeypatch.setattr(mod_mfunc.QCals, 'addr', functions.__getitem__)
    monkeypatch.setattr(mod_mfunc, 'gs', {'execution_mode': '0'})
    monkeypatch.setattr(mod_mfunc.QThread, 'set_pref', lambda pref: None)
    args = {'y': {tag: 'parent', 'x': {tag: 'child', 'values': [1]}}}
    assert mod_mfunc.execute_calculator_function('root', args, 0, None, None) == 'done'
    assert args['y']['x']['values'] == [1]


def test_qfunc_callable_defaults_and_overrides():
    def area(width=3, height=4):
        return width * height

    result = QFunc(area, width=5)
    assert result.inputs == {'width': 5, 'height': 4}
    assert result.outputs == 20


def test_unused_qfunc_is_not_resolved(monkeypatch):
    def parent(x):
        return x['@']

    monkeypatch.setattr(mod_mfunc.QCals, 'addr', {'parent': parent}.__getitem__)
    monkeypatch.setattr(mod_mfunc, 'gs', {'execution_mode': '0'})
    monkeypatch.setattr(mod_mfunc.QThread, 'set_pref', lambda pref: None)
    args = {'x': {'@': 'unused'}}
    assert mod_mfunc.execute_calculator_function('parent', args, 0, None, None) == 'unused'


def test_flatten_and_dictify_roundtrip_simple():
    # simple nested function-reference structure (mirrors original examples)
    fa = {'a': 1, 'b': 2, 'c': 3}
    ff = QFuncArgs(fa).flat
    uf = QFuncArgs(flat=ff).nested
    assert fa == uf

    fb = {'x': 11, 'y': 12, 'z': 13, 'f1': {'func': 'fa', 'args': fa}}
    fc = {'u': 21, 'f2': {'func': 'fb', 'args': fb}, 'v': 22, 'w': 23}
    fd = {
        'xx': 31,
        'f3': {'func': 'fc', 'args': fc},
        'yy': 32,
        'zz': 33,
        'f2': {'func': 'fb', 'args': fb},
        'tt': 34,
    }

    flat = QFuncArgs(fd).flat
    unflat = QFuncArgs(flat=flat).nested
    flat2 = QFuncArgs(unflat).flat
    unflat2 = QFuncArgs(flat=flat2).nested
    # round-trip should preserve the flattened mapping
    assert flat2 == flat
    assert unflat2 == unflat


def test_flatten_and_dictify_roundtrip_simple_minimal():
    fa = {'a': 1, 'b': 2}
    flat = QFuncArgs(fa).flat
    unflat = QFuncArgs(flat=flat).nested
    flat2 = QFuncArgs(unflat).flat
    assert flat2 == flat


def test_call_f_with_simple_function():
    def simple(a=1, b=2):
        return a + b

    # call_f should call the function using its default args
    assert call_f(simple) == 3


def call_f(fadr):
    def call_func(fadr, fk, fa):
        for arg in fa:
            # print(arg, fa[arg], type(fa[arg]), type(fa[arg]) == dict)
            if isinstance(fa[arg], dict):
                # print(fk)
                res = call_func(fk[arg]['func'], fk[arg]['args'], fa[arg])
                # print(res)
                fk[arg] = res
                fa[arg] = None
        # print(fk)
        # res = f(**fk)
        res = fadr(**fk)
        return res

    fk, fa, fi = get_fdef(fadr, fadr.__name__)
    res = call_func(fadr, fk, fa)
    return res

def tst_func(faddr, func_id):
    flat_fargs, flat_fanns, flat_finfs = func_meta(faddr, func_id)
    unflat_flat_fargs = QFuncArgs(flat=flat_fargs).nested
    flat_unflat_flat_fargs = QFuncArgs(unflat_flat_fargs).flat
    if DO_PRINT:
        print('flat_fargs: ', flat_fargs)
        print('unflat_flat_fargs: ', unflat_flat_fargs)
        print('flat_unflat_flat_fargs', flat_unflat_flat_fargs)
        print('---')
    assert (flat_unflat_flat_fargs == flat_fargs)


def test_flat_unflat_flat():
    tst_func(callf1, 'callf1')
    tst_func(callf2, 'callf2')
    tst_func(callf3, 'callf3')
    tst_func(callf4, 'callf4')


def callf1(x=10, bf: qfunc = bodyfat, y='3ft'):
    # args={'age': 35, 'sex': 'F'}
    # res = call_f(f) #, args)
    return bf['Body Fat Average (%)']


def callf2__info():
    return {
        'title': 'callf2',
        'schema': {
            'age': {'label': 'Age in years'},
            'sex': {'label': 'Gender'}
        }
    }


def callf2(age: float = 35.0, sex='F'):
    kwargs = {'age': 35, 'sex': 'F'}
    return bodyfat(**kwargs)


def callf3__info():
    return {
        'title': 'callf3',
        'schema': {
            'x': {'label': 'Mars'},
            'y': {'label': 'Venus'}
        },
        'autofill': {
            'fill': {
                'fields': ['x', 'email'],
                'autofill': {'1': [10, 'hello@there.com'], '2': [20, 'hi@there.net']}
            }
        },
        'showhide': {'__': {'fields': ['fg--making_charge_pct']}},
    }


def callf3(fill=1, x=100, email='', f1: qfunc = callf1, fg: qfunc = gold):
    # res3 = call_func(f3) > call_f1, gold > bodyfat
    # print(res3)
    # res2 = call_f(f2)
    return fg['Gold Weight'], f1


def callf4__info():
    return {
        'title': 'callf4',
        'schema': {
            'x': {'label': 'Factor'},
            'y': {'label': 'Multiplier'}
        }
    }


def callf4(f3: qfunc = callf3, f1: qfunc = callf1, x='5 ft', y='100.0'):
    return f3, f1


def tst1():
    res = get_fdef(bodyfat, 'bodyfat')
    print(res)
    res = get_fdef(gold, 'gold')
    print(res)
    res = get_fdef(callf1, 'calf1')
    print(res)
    print(callf2())
    print(call_f(callf2))  # no qfunc - still works
    res = get_fdef(callf2, 'callf2')
    print(res)
    # print(callf)  # has qfunc - hence don't work
    print(call_f(callf1))  # has qfunc - works
    print(call_f(callf3))  # has qfunc - works
    print(call_f(callf4))


def test_dict_annotations_and_unannotated_dict_defaults_asitis():
    from qcore import qkv, qtable

    def f(a: dict = None, b: dict[str, str] = None, c={'k': 1}, d: qtable = None, e={'columns': [], 'data': []}, g=1):
        pass

    _, fanns, _ = get_fdef(f, 'f')

    assert [fanns[n] for n in 'abc'] == [dict, dict[str, str], None]
    assert fanns['d'] is qtable
    assert fanns['e'] is None and fanns['g'] is None


def test_missing_info_hook_uses_json_metadata_without_lookup(monkeypatch):
    def f(x=1):
        pass

    monkeypatch.setattr(mod_mfunc.QCals, 'qfunc_dict', {}, raising=False)
    monkeypatch.setattr(mod_mfunc.QCals, 'func_exists', lambda _name: False)
    monkeypatch.setattr(mod_mfunc.QCals, 'addr', lambda _name: pytest.fail('unexpected metadata lookup'))
    monkeypatch.setattr(mod_mfunc, 'qfunc_info', {'missing_info_hook': {'schema': {'x': {'label': 'X'}}}})

    _, _, info = get_fdef(f, 'missing_info_hook')

    assert info == {'schema': {'x': {'label': 'X'}}}


def test_info_hook_exception_is_logged_and_propagated(monkeypatch, caplog):
    def f(x=1):
        pass

    def broken_info():
        raise RuntimeError('metadata failed')

    monkeypatch.setattr(mod_mfunc.QCals, 'qfunc_dict', {}, raising=False)
    monkeypatch.setattr(mod_mfunc.QCals, 'func_exists', lambda _name: True)
    monkeypatch.setattr(mod_mfunc.QCals, 'addr', lambda _name: broken_info)

    with caplog.at_level(logging.ERROR), pytest.raises(RuntimeError, match='metadata failed'):
        get_fdef(f, 'broken')

    assert 'Meta function broken__info failed' in caplog.text


def test_meta_hook_mapping_contract_checks_return_type_and_field_names():
    assert call_meta_mapping(
        'f__input', lambda: {'x': 3}, allowed_fields={'x'},
    ) == {'x': 3}

    with pytest.raises(TypeError, match=r'f__input must return a dictionary'):
        call_meta_mapping('f__input', lambda: None, allowed_fields={'x'})

    with pytest.raises(ValueError, match=r'f__input returned unknown calculator fields: .y.'):
        call_meta_mapping('f__input', lambda: {'y': 3}, allowed_fields={'x'})


def test_schema_hook_requires_a_schema_dictionary_for_each_known_field():
    with pytest.raises(TypeError, match='must map each field to a schema dictionary'):
        call_meta_mapping(
            'f__schema',
            lambda: {'x': ['not', 'a', 'dict']},
            allowed_fields={'x'},
            values_must_be_mappings=True,
        )

    with pytest.raises(ValueError, match='returned unknown calculator fields'):
        call_meta_mapping(
            'f__schema',
            lambda: {'y': {'choices': []}},
            allowed_fields={'x'},
            values_must_be_mappings=True,
        )


def test_help_hook_is_called_lazily_and_returns_its_content(monkeypatch):
    calls = []

    def help_hook():
        calls.append(True)
        return '<p>Help</p>'

    monkeypatch.setattr(mod_mfunc.QCals, 'addr', lambda _name: help_hook)

    help_callback = get_fhelp('f')

    assert calls == []
    assert help_callback() == '<p>Help</p>'
    assert calls == [True]


def test_help_hook_exception_is_logged_and_propagated(monkeypatch, caplog):
    def broken_help():
        raise RuntimeError('help failed')

    monkeypatch.setattr(mod_mfunc.QCals, 'addr', lambda _name: broken_help)
    help_callback = get_fhelp('f')

    with caplog.at_level(logging.ERROR), pytest.raises(RuntimeError, match='help failed'):
        help_callback()

    assert 'Meta function f__help failed' in caplog.text


def test_func():
    faddr = callf3
    func_id = "callf3"
    flat_fargs, flat_fanns, flat_finfs = func_meta(faddr, func_id)

    if DO_PRINT:
        print('flat_fargs: ', flat_fargs)
        print('unflat_fargs: ', QFuncArgs(flat=flat_fargs).nested)
        print('flat_fanns: ', flat_fanns)
        print('unflat_fanns: ', QFuncArgs(flat=flat_fanns).nested)
        print('flat_finfs: ', flat_finfs)
        print('unflat_finfs: ', QFuncArgs(flat=flat_finfs).nested)

    assert flat_fargs == {'fill': 1, 'x': 100, 'email': '', 'f1--@': 'callf1', 'f1--x': 10, 'f1--bf--@': 'bodyfat', 'f1--bf--age': '30.0 yr', 'f1--bf--sex': 'M', 'f1--bf--triceps': '7 mm', 'f1--bf--biceps': '5 mm', 'f1--bf--chest': '8 mm', 'f1--bf--subscapular': '4 mm', 'f1--bf--abdominal': '6 mm', 'f1--bf--suprailiac': '10 mm', 'f1--bf--thigh': '8 mm', 'f1--bf--axilla': '3 mm', 'f1--bf--show_details': False, 'f1--y': '3ft', 'fg--@': 'gold', 'fg--gold_weight_intl': '10.0 g', 'fg--gold_weight_india': '@vori, @anna, @roti, @point', 'fg--gold_price': '150 USD', 'fg--gold_price_per': 'g', 'fg--vat_pct': 5.0, 'fg--making_charge_pct': 6.0}
    assert flat_fanns == {'fill': None, 'x': None, 'email': None, 'f1--@': 'callf1', 'f1--x': None, 'f1--bf--@': 'bodyfat', 'f1--bf--age': None, 'f1--bf--sex': None, 'f1--bf--triceps': None, 'f1--bf--biceps': None, 'f1--bf--chest': None, 'f1--bf--subscapular': None, 'f1--bf--abdominal': None, 'f1--bf--suprailiac': None, 'f1--bf--thigh': None, 'f1--bf--axilla': None, 'f1--bf--show_details': None, 'f1--y': None, 'fg--@': 'gold', 'fg--gold_weight_intl': None, 'fg--gold_weight_india': None, 'fg--gold_price': None, 'fg--gold_price_per': None, 'fg--vat_pct': None, 'fg--making_charge_pct': None}
    # assert flat_finfs == {'schema': {'f1--bf--sex': {'type': 'radio', 'initial': 'M', 'choices': {'M': 'Male', 'F': 'Female'}}, 'fg--vat_pct': {'label': 'VAT %'}, 'fg--making_charge_pct': {'label': 'Making Charge %'}}, 'anyof': {'fg--1': {'fields': ['fg--gold_weight_intl', 'fg--gold_weight_india']}}}

    unflat_fargs = {'fill': 1, 'x': 100, 'email': '', 'f1': {'@': 'callf1', 'x': 10, 'bf': {'@': 'bodyfat', 'age': '30.0 yr', 'sex': 'M', 'triceps': '7 mm', 'biceps': '5 mm', 'chest': '8 mm', 'subscapular': '4 mm', 'abdominal': '6 mm', 'suprailiac': '10 mm', 'thigh': '8 mm', 'axilla': '3 mm', 'show_details': False}, 'y': '3ft'}, 'fg': {'@': 'gold', 'gold_weight_intl': '10.0 g', 'gold_weight_india': '@vori, @anna, @roti, @point', 'gold_price': '150 USD', 'gold_price_per': 'g', 'vat_pct': 5.0, 'making_charge_pct': 6.0}}
    unflat_fanns = {'fill': None, 'x': None, 'email': None, 'f1': {'@': 'callf1', 'x': None, 'bf': {'@': 'bodyfat', 'age': None, 'sex': None, 'triceps': None, 'biceps': None, 'chest': None, 'subscapular': None, 'abdominal': None, 'suprailiac': None, 'thigh': None, 'axilla': None, 'show_details': None}, 'y': None}, 'fg': {'@': 'gold', 'gold_weight_intl': None, 'gold_weight_india': None, 'gold_price': None, 'gold_price_per': None, 'vat_pct': None, 'making_charge_pct': None}}
    unflat_finfs = {'f1': {'@': 'callf1', 'bf': {'@': 'bodyfat', 'schema': {'sex': {'type': 'radio', 'initial': 'M', 'choices': {'M': 'Male', 'F': 'Female'}}}}}, 'fg': {'@': 'gold', 'schema': {'vat_pct': {'label': 'VAT %'}, 'making_charge_pct': {'label': 'Making Charge %'}}, 'anyof': {'1': {'fields': ['gold_weight_intl', 'gold_weight_india']}}}}

    assert QFuncArgs(flat=flat_fargs).nested == unflat_fargs
    assert QFuncArgs(flat=flat_fanns).nested == unflat_fanns
    # assert QFuncArgs(flat=flat_finfs).nested == unflat_finfs
