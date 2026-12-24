import qsett

qsett.init()

import pytest

from qcore import formula_order, formula_reload, Qty, qt
from calc.mod_formula import evaluate_formulas
from calc.mod_calculator import CalculatorDefinition
from calc.mod_hookctx import HookContext


def _ctx(values):
    return HookContext(resolved=values)


def test_definition_uses_schema_type_when_annotation_is_missing():
    definition = CalculatorDefinition.from_parts(
        {'mass': '2 kg'}, {}, {'mass': {'type': 'qt'}})

    assert definition.converter_types({'mass': '3 kg'})['mass'] is qt


def test_definition_infers_quantity_type_from_initial_value():
    definition = CalculatorDefinition.from_parts({'mass': '2 kg'}, {}, {'mass': {}})

    assert definition.converter_types({'mass': '3 kg'})['mass'] is qt


def test_definition_uses_effective_types_for_modify_values():
    definition = CalculatorDefinition.from_parts(
        {'count': 1, 'mass': '2 kg'},
        {},
        {'count': {'type': 'integer'}, 'mass': {'type': 'qt'}},
    )

    assert definition.modification_types({'count': 2, 'mass': '3 kg'}) == {
        'count': int,
        'mass': qt,
    }


def test_expression_formula_is_evaluated_with_typed_values():
    schema = {'total': {'formula': 'mass1 + mass2'}}
    assert evaluate_formulas(schema, {'mass1': qt, 'mass2': qt}, _ctx({'mass1': '2 kg', 'mass2': '500 g'})) == {
        'total': Qty('2.5 kg')}

def test_expression_formula_is_evaluated_with_typed_values2():
    schema = {'total': {'formula': 'Qty(mass1) + Qty(mass2)'}}
    assert evaluate_formulas(schema, {}, _ctx({'mass1': '2 kg', 'mass2': '500 g'})) == {
        'total': Qty('2.5 kg')}

def test_callback_formula_receives_context_and_can_use_previous_formula():
    seen = []

    def callback(ctx):
        seen.append(ctx.current_value('subtotal', qt))
        return ctx.current_value('subtotal', qt) + ctx.current_value('packaging', qt)

    schema = {
        'subtotal': {'formula': 'mass1 + mass2'},
        'total': {'formula': {'callback': callback, 'depends': ['subtotal', 'packaging']}},
    }
    result = evaluate_formulas(
        schema,
        {'mass1': qt, 'mass2': qt, 'packaging': qt},
        _ctx({'mass1': '2 kg', 'mass2': '500 g', 'packaging': '100 g'}),
    )
    assert result['total'] == Qty('2.6 kg')
    assert seen == [Qty('2.5 kg')]


def test_formula_reload_includes_transitive_dependencies():
    schema = {
        'subtotal': {'formula': 'mass1 + mass2'},
        'total': {'formula': {'callback': lambda ctx: None, 'depends': ['subtotal', 'packaging']}},
    }
    assert formula_reload(schema, {}) == {
        'mass1': {'fields': ['subtotal', 'total']},
        'mass2': {'fields': ['subtotal', 'total']},
        'packaging': {'fields': ['total']},
        'subtotal': {'fields': ['total']},
    }


def test_formula_order_rejects_cycles():
    with pytest.raises(ValueError, match='Circular formula dependency: a -> b -> a'):
        formula_order({'a': 'b + 1', 'b': 'a + 1'})
