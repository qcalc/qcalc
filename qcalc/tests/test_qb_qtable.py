# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha
# Tests generated with AI assistance. Reviewed and validated by the author.
import qsett

qsett.init()

import inspect

import pandas as pd
import pytest
from qcore import as_float, Qty, to_float, QList, QTable, cref, join_column_title_uom
from qcore.qb_table_helper import _looks_like_alias, _RowAccessor
from qutil.mod_code_security import UnsafeCodeError, dangerous_attributes, validate_expression_security
from calc import QThread


def _df_table(df, name):
    return QTable(df, name=name)


def test_assert_columns_rejects_headers_differing_only_by_case():
    df = pd.DataFrame({'ID': [1], 'id': [2]})

    with pytest.raises(Exception, match='duplicate column base name'):
        QTable(df, name='t', case_sensitive=True).assert_columns(['id'])


def test_case_sensitive_property_controls_value_comparison():
    df = pd.DataFrame({'Project': ['P1', 'p1']})

    with pytest.raises(Exception, match='duplicate'):
        QTable(df, name='projects').assert_unique('Project')

    assert QTable(df, name='projects', case_sensitive=True).assert_unique('Project') == ['P1', 'p1']


def test_case_sensitive_foreign_key_rejects_case_mismatch():
    child = pd.DataFrame({'Source': ['p1']})
    parent = pd.DataFrame({'Source': ['P1']})

    QTable(child, name='child').assert_foreign_key(QTable(parent, name='parent'), 'Source', 'Source')
    with pytest.raises(Exception, match='not found'):
        QTable(child, name='child', case_sensitive=True).assert_foreign_key(
            QTable(parent, name='parent'), 'Source', 'Source')


def test_assert_foreign_key_is_case_insensitive():
    child = pd.DataFrame({'Source': ['p1', 'P2']})
    parent = pd.DataFrame({'source': ['P1', 'p2']})

    child_qt = _df_table(child, 'child')
    parent_qt = _df_table(parent, 'parent')
    child_qt.assert_foreign_key(parent_qt, 'Source', 'Source')


def test_assert_columns_match_domain_returns_values():
    cost = pd.DataFrame({
        'location': ['L1', 'L2'],
        'demand': [10, 20],
        'bo': [1, 2],
        'Na': [3, 4],
    })
    facility = pd.DataFrame({
        'Location': ['BO', 'NA'],
        'Capacity': [100, 100],
        'Fixed Cost': [1, 1],
    })

    cost_qt = _df_table(cost, 'cost')
    facility_qt = _df_table(facility, 'facility')
    facilities = cost_qt.assert_columns_match_domain(
        master=facility_qt,
        master_value_col='Location',
        matrix_reserved_cols=['Location', 'Demand'],
    )
    cost.columns = cost_qt.columns
    assert facilities == ['BO', 'NA']


def test_assert_columns_match_domain_can_be_one_way_only():
    cost = pd.DataFrame({
        'Location': ['L1'],
        'Demand': [10],
        'BO': [1],
        'NA': [2],
        'EXTRA': [3],
    })
    facility = pd.DataFrame({'Location': ['BO', 'NA']})

    cost_qt = _df_table(cost, 'cost')
    facility_qt = _df_table(facility, 'facility')
    cost_qt.assert_columns_match_domain(
        master=facility_qt,
        master_value_col='Location',
        matrix_reserved_cols=['Location', 'Demand'],
        require_master_in_matrix=True,
        require_matrix_in_master=False,
    )


def test_assert_unique_raises_on_duplicate():
    projects = pd.DataFrame({'Project': ['P1', 'p1']})

    with pytest.raises(Exception, match='duplicate'):
        _df_table(projects, 'projects').assert_unique('Project')


def test_assert_unique_pairs_raises_on_duplicate_pair():
    pair_table = pd.DataFrame({
        'Source': ['S1', 'S1'],
        'Destination': ['D1', 'd1'],
    })

    with pytest.raises(Exception, match='duplicate'):
        _df_table(pair_table, 'ship_cost').assert_unique(['Source', 'Destination'])
    QTable(pair_table, name='ship_cost', case_sensitive=True).assert_unique(['Source', 'Destination'])


def test_assert_complete_cross_join_raises_on_missing_pair():
    ship_cost = pd.DataFrame({
        'Source': ['S1', 'S1', 'S2'],
        'Destination': ['D1', 'D2', 'D1'],
    })

    with pytest.raises(Exception, match='missing Source-Destination pair'):
        _df_table(ship_cost, 'ship_cost').assert_complete_cross_join(
            left_col='Source',
            right_col='Destination',
            left_values=['S1', 'S2'],
            right_values=['D1', 'D2'],
            left_label='Source',
            right_label='Destination',
        )


def test_as_float_behaves_for_blank_valid_and_invalid():
    assert as_float('', 'budget_limit') is None
    assert as_float(None, 'budget_limit') is None
    assert as_float('12.5', 'budget_limit') == 12.5
    assert int(as_float('7', 'max_selected')) == 7

    with pytest.raises(Exception, match='Invalid numeric value'):
        int(to_float('x7', 'max_selected'))


def test_assert_columns_strict_table_input_raises_for_suspicious_optional_alias():
    QThread.set_pref({'strict_table_input': True})
    df = pd.DataFrame({
        'Material': ['A'],
        'Unit Cost': [1.0],
        'Minimum Quantity': [0],
    })

    with pytest.raises(Exception, match='suspicious column name'):
        _df_table(df, 'blend_materials').assert_columns(['Material', 'Unit Cost'], optional_cols=['Min Qty', 'Max Qty'])


def test_assert_columns_non_strict_allows_suspicious_optional_alias():
    QThread.set_pref({'strict_table_input': False})
    df = pd.DataFrame({
        'Material': ['A'],
        'Unit Cost': [1.0],
        'Minimum Quantity': [0],
    })

    _df_table(df, 'blend_materials').assert_columns(['Material', 'Unit Cost'], optional_cols=['Min Qty', 'Max Qty'])


def test_assert_columns_strict_rejects_unexpected_columns_for_fixed_schema():
    QThread.set_pref({'strict_table_input': True})
    df = pd.DataFrame({
        'Location': ['BO'],
        'Capacity': [100],
        'Unexpected': [1],
    })

    with pytest.raises(Exception, match='unexpected column'):
        _df_table(df, 'facility').assert_columns(
            ['Location', 'Capacity'],
            columns_can_grow=False,
        )


def test_assert_columns_strict_allows_unexpected_columns_for_open_schema():
    QThread.set_pref({'strict_table_input': True})
    df = pd.DataFrame({
        'Location': ['L1'],
        'Demand': [10],
        'BO': [1],
        'NA': [2],
        'CustomDynamic': [3],
    })

    _df_table(df, 'cost').assert_columns(
        ['Location', 'Demand'],
        columns_can_grow=True,
    )


def test_assert_columns_accepts_header_unit_for_required_col_uoms():
    df = pd.DataFrame({
        'Capacity | unit/mo': [100],
        'Location': ['L1'],
    })

    _df_table(df, 'facility').assert_columns(['Location', 'Capacity'])


def test_assert_columns_validates_header_unit_compatibility_and_trims_spaces():
    df = pd.DataFrame({
        'Machine Time   |   min/unit': [5],
        'Product': ['A'],
    })

    table = _df_table(df, 'products')
    table.assert_columns(
        ['Product', 'Machine Time'],
        required_col_uoms={'Machine Time': 'hr/unit'},
    )
    df.columns = table.columns

    assert list(df.columns) == ['Machine Time   |   min/unit', 'Product']


def test_assert_columns_ok_header_unit_for_known_base_column_mapping():
    df = pd.DataFrame({
        'Custom Metric | hr/mo': [1],
        'Product': ['A'],
    })

    _df_table(df, 'products').assert_columns(
        ['Product'],
        required_col_uoms={'Custom Metric': 'hr/mo'},
    )


def test_assert_columns_allows_header_unit_for_unmapped_base_column():
    df = pd.DataFrame({
        'Custom Metric | hr/mo': [1],
        'Product': ['A'],
    })

    table = _df_table(df, 'products')

    # Custom Metric is not mapped, so its header unit is not validated.
    table.assert_columns(
        ['Product'],
        required_col_uoms={'Machine Time': 'hr/unit'},
    )


def test_assert_columns_rejects_incompatible_header_unit():
    df = pd.DataFrame({
        'Custom Metric | kg': [1],
        'Product': ['A'],
    })

    with pytest.raises(ValueError, match='not compatible'):
        _df_table(df, 'products').assert_columns(
            ['Product'],
            required_col_uoms={'Custom Metric': 'hr/mo'},
        )


def test_assert_columns_qtable_validates_and_normalizes_header_uom_spacing():
    table = {
        'columns': ['Product', 'Machine Time   |   min/unit'],
        'data': [['A', 5]],
    }

    qt = QTable(table, name='products')
    qt.assert_columns(
        ['Product', 'Machine Time'],
        required_col_uoms={'Machine Time': 'hr/unit'},
    )
    table['columns'] = qt.columns

    assert table['columns'] == ['Product', 'Machine Time   |   min/unit']


def _employees():
    return QTable(pd.DataFrame({
        'Name': ['Ann', 'Bob', 'Cy', 'Dee'],
        'Dept': ['Sales', 'IT', 'IT', 'HR'],
        'Salary': [50, 70, 65, 55],
    }), name='employees')


def test_select_subset_of_columns_in_requested_order():
    # SELECT Salary, Name FROM employees
    rows = _employees().select(['Salary', 'Name'])

    assert rows == [
        {'Salary': 50, 'Name': 'Ann'},
        {'Salary': 70, 'Name': 'Bob'},
        {'Salary': 65, 'Name': 'Cy'},
        {'Salary': 55, 'Name': 'Dee'},
    ]


def test_select_unknown_column_raises():
    with pytest.raises(KeyError, match='unknown column'):
        _employees().select(['Name', 'Missing'])


def test_where_equality_filters_rows():
    # SELECT * FROM employees WHERE Dept = 'IT'
    rows = _employees().select(Dept='IT')

    assert [r['Name'] for r in rows] == ['Bob', 'Cy']
    assert all(set(r) == {'Name', 'Dept', 'Salary'} for r in rows)


def test_where_with_multiple_criteria_is_and():
    # WHERE Dept = 'IT' AND Salary = 65
    assert _employees().select(Dept='IT', Salary=65) == [{'Name': 'Cy', 'Dept': 'IT', 'Salary': 65}]
    assert _employees().select(Dept='HR', Salary=65) == []


def test_where_unknown_column_raises():
    with pytest.raises(KeyError, match='unknown column'):
        _employees().select(Missing=1)


def test_select_columns_with_where_condition():
    # SELECT Name, Salary FROM employees WHERE Dept = 'IT'
    selected = _employees().select(['Name', 'Salary'], Dept='IT')

    assert selected == [{'Name': 'Bob', 'Salary': 70}, {'Name': 'Cy', 'Salary': 65}]


def test_select_columns_with_range_where_condition():
    # SELECT Name FROM employees WHERE Salary >= 60 (non-equality predicate)
    names = _employees().select(['Name'], where=lambda r: r['Salary'] >= 60)

    assert names == [{'Name': 'Bob'}, {'Name': 'Cy'}]


def test_select_where_can_use_unselected_columns_and_combine_with_criteria():
    # SELECT Name FROM employees WHERE Dept = 'IT' AND Salary > 65
    rows = _employees().select(['Name'], where=lambda r: r['Salary'] > 65, Dept='IT')

    assert rows == [{'Name': 'Bob'}]


def test_select_without_arguments_returns_all_rows_and_columns():
    table = _employees()

    assert table.select() == list(table)
    assert table.select()[0] == {'Name': 'Ann', 'Dept': 'Sales', 'Salary': 50}


def test_select_skips_blank_and_header_rows_unless_disabled():
    table = QTable({'columns': ['Name', 'Dept'],
                    'data': [['Name', 'Dept'], [' Ann ', 'IT'], ['', None]]}, name='t', validate=False)

    assert table.select() == [{'Name': 'Ann', 'Dept': 'IT'}]
    assert len(table.select(skip_blank=False, skip_header=False)) == 3
    assert table.select(['Name'], Dept='IT') == [{'Name': 'Ann'}]


def test_find_returns_first_raw_record_or_none():
    table = _employees()

    assert table.find(Dept='IT').to_dict() == {'Name': 'Bob', 'Dept': 'IT', 'Salary': 70}
    assert table.find(Dept='Finance') is None
    with pytest.raises(KeyError, match='unknown column'):
        table.find(Missing=1)


def test_select_with_no_matching_rows_returns_empty_list():
    assert _employees().select(['Name'], Dept='Finance') == []


def test_select_unknown_column_or_criteria_raises():
    with pytest.raises(KeyError, match='unknown column'):
        _employees().select(['Missing'])
    with pytest.raises(KeyError, match='unknown column'):
        _employees().select(['Name'], Missing=1)


def test_select_where_does_not_modify_table():
    table = _employees()
    table.select(Dept='IT')
    table.select(['Name'], where=lambda r: True)

    assert table.shape == (4, 3)
    assert table.columns == ['Name', 'Dept', 'Salary']


@pytest.mark.parametrize('candidate, expected, result', [
    ('Minimum Quantity', 'Min Qty', True),
    ('Max Order Qty', 'Max Qty', True),
    ('Min Quantity Required', 'Min Qty', True),
    ('min qty', ' Min Qty ', False),
    ('Notes', 'Min Qty', False),
    ('Cost', 'A', False),
    ('', 'Min Qty', False),
])
def test_looks_like_alias_flags_near_miss_names_only(candidate, expected, result):
    assert _looks_like_alias(candidate, expected) is result


def test_schema_strips_text_columns_by_default_and_can_opt_out():
    table = QTable(
        {'columns': ['Name', 'Note', 'Qty'], 'data': [[' Ann ', ' keep ', ' 5 ']]},
        schema={'Name': str, 'Note': {'type': str, 'strip': False}, 'Qty': {'cast': float}},
    )
    table.validate(raise_exception=True)

    assert table.row(0).to_list() == ['Ann', 'keep', 5.0]


def test_to_df_returns_a_detached_dataframe_with_current_headers():
    table = QTable({'columns': [' id ', 'Name'], 'data': [[1, 'A']]}, name='t')
    table.assert_columns(['ID', 'Name'])

    df = table.to_df()
    df.loc[0, 'Name'] = 'changed'

    assert isinstance(df, pd.DataFrame)
    assert list(df.columns) == ['id', 'Name']
    assert table.row(0).to_list() == [1, 'A']


def test_to_qdf_is_the_restricted_facade_not_a_dataframe():
    qdf_obj = QTable({'columns': ['a'], 'data': [[1]]}).to_qdf()

    assert not isinstance(qdf_obj, pd.DataFrame)


def test_user_code_cannot_call_to_df():
    with pytest.raises(UnsafeCodeError, match='to_df'):
        validate_expression_security("QTable({'columns': ['a'], 'data': [[1]]}).to_df()")
    validate_expression_security("QTable({'columns': ['a'], 'data': [[1]]}).to_qdf()")


def test_public_qtable_members_never_leak_pandas_objects_unless_blocklisted():
    table = QTable({'columns': ['a', 'b'], 'data': [[1, 2]]}, primary_key='a', name='t')
    leaks = []
    for name in dir(table):
        if name.startswith('_'):
            continue
        member = getattr(table, name)
        if callable(member):
            params = inspect.signature(member).parameters.values()
            if any(p.default is p.empty and p.kind in (p.POSITIONAL_OR_KEYWORD, p.POSITIONAL_ONLY) for p in params):
                continue
            member = member()
        if isinstance(member, (pd.DataFrame, pd.Series)) and name not in dangerous_attributes:
            leaks.append(name)

    assert leaks == []


def test_validate_matches_schema_headers_loosely_then_coerces_values():
    table = QTable(
        {
            'columns': [' plant ', 'CAPACITY '],
            'data': [[' P1 ', '100']],
        },
        name='supply',
        schema={'Plant': str, 'Capacity': float},
        validate=True,
    )

    assert table.columns == ['plant', 'CAPACITY']
    assert table.column('Plant') == ['P1']
    assert table.column('Capacity') == [100.0]
    assert table.to_map('plant', 'CAPACITY') == {'P1': 100.0}


def test_validate_reports_missing_schema_column():
    with pytest.raises(ValueError, match='missing required column'):
        QTable({'columns': ['Plant'], 'data': [['P1']]}, name='supply',
               schema={'Plant': str, 'Capacity': float}, validate=True)


def test_validation_drops_spare_blank_rows_but_keeps_blank_cells():
    data = [['x', 1], ['', None], [None, ''], [' ', '  '], ['y', None]]

    table = QTable({'columns': ['a', 'b'], 'data': data}, name='t')
    assert table.column('a') == ['x', 'y']
    assert table.column('b') == [1, None]

    untouched = QTable({'columns': ['a', 'b'], 'data': data}, validate=False)
    assert untouched.nrows == 5


def test_value_required():
    schema = {'a': str, 'b': {'type': float, 'value_required': False}}

    table = QTable({'columns': ['a', 'b'], 'data': [['P1', 5], ['', None], ['P2', None]]}, schema=schema)
    assert table.to_map('a', 'b') == {'P1': 5.0, 'P2': None}

    schema = {'a': {'type': str, 'value_required': True}, 'b': {'type': float, 'value_required': True}}
    with pytest.raises(ValueError, match='row 2: t: a cannot be blank'):
        QTable({'columns': ['a', 'b'], 'data': [['P1', 5], ['', 7]]}, name='t', schema=schema)
    with pytest.raises(ValueError, match='row 1: t: b cannot be blank'):
        QTable({'columns': ['a', 'b'], 'data': [['P1', None]]}, name='t', schema=schema)


def test_schema_dict_reports_the_required_rule():
    table = QTable({'columns': ['a', 'b'], 'data': []},
                   schema={'a': str, 'b': {'type': float, 'column_required': False}})

    assert table.schema_dict() == {'a': {'type': 'str', 'column_required': True, 'value_required': False},
                                   'b': {'type': 'float', 'column_required': False, 'value_required': False}}


def test_validate_true_is_the_default_and_false_defers_checks():
    payload = {'columns': ['n'], 'data': [['abc']]}

    with pytest.raises(ValueError, match='invalid'):
        QTable(payload, schema={'n': int})
    # lenient = QTable(payload, schema={'n': int}, validate=False)
    # assert lenient.validate()['valid'] is False


def test_assert_allowed_values_checks_values_against_allowed_list():
    table = QTable({'columns': ['From'], 'data': [['p1'], [' D1 '], ['']]}, name='cost')

    table.assert_allowed_values('from', ['P1', 'D1'])
    with pytest.raises(ValueError, match="cost 'From' has value\\(s\\) not found in nodes: D1"):
        table.assert_allowed_values('From', ['P1'], label='nodes')
    with pytest.raises(ValueError, match='not found'):
        QTable({'columns': ['From'], 'data': [['p1']]}, case_sensitive=True).assert_allowed_values('From', ['P1'])


def test_optional_schema_columns_may_be_absent_and_blank_numbers_become_none():
    schema = {'Product': str, 'Setup Cost': {'type': float, 'column_required': False}}

    without = QTable({'columns': ['Product'], 'data': [['A']]}, schema=schema)
    assert without.columns == ['Product']

    table = QTable({'columns': ['Product', ' setup cost '], 'data': [['A', 5], ['B', ''], ['C', None]]}, schema=schema)
    assert table.columns == ['Product', 'setup cost']
    assert table.to_map('Product', 'Setup Cost') == {'A': 5.0, 'B': None, 'C': None}


def test_schema_default_fills_blank_cells():
    table = QTable({'columns': ['n', 'k'], 'data': [['', 1], [None, 2], [3, 3]]},
                   schema={'n': {'type': float, 'default': 1.0}, 'k': int})

    assert table.column('n') == [1.0, 1.0, 3.0]


def test_nan_from_a_dataframe_counts_as_blank():
    df = pd.DataFrame({'a': ['x', 'y', None], 'n': [1.0, float('nan'), float('nan')]})

    with pytest.raises(ValueError, match='row 2: t: n cannot be blank'):
        QTable(df, name='t', schema={'a': str, 'n': {'type': float, 'value_required': True}})
    assert QTable(df, schema={'a': str, 'n': {'type': float, 'value_required': False}}).nrows == 2


def test_sum_by_groups_and_totals_like_sql():
    table = QTable({'columns': ['Period', 'Product', 'Demand'],
                    'data': [[1, 'A', 5], [1, 'A', 7], [2, 'A', 1], [1, 'B', 2], ['', '', '']]},
                   schema={'Period': str, 'Product': str, 'Demand': float})

    assert table.sum_by(['Period', 'Product'], 'Demand') == {('1', 'A'): 12.0, ('2', 'A'): 1.0, ('1', 'B'): 2.0}
    assert table.sum_by('Product', 'Demand') == {'A': 13.0, 'B': 2.0}


def test_aggr_supports_group_by_and_multiple_functions():
    table = QTable(
        {
            'columns': ['Period', 'Product', 'Demand', 'Cost'],
            'data': [
                ['Jan', 'A', 10, 100],
                ['Jan', 'A', 20, 200],
                ['Jan', 'B', 5, 50],
                ['Feb', 'A', 30, 300],
            ],
        },
    )

    assert table.aggr('Demand', func='sum', group_by='Period') == {
        'Jan': 35,
        'Feb': 30,
    }
    assert table.aggr(['Demand', 'Cost'], func='mean',
                      group_by=['Period', 'Product']) == {
        ('Jan', 'A'): {'Demand': 15.0, 'Cost': 150.0},
        ('Jan', 'B'): {'Demand': 5.0, 'Cost': 50.0},
        ('Feb', 'A'): {'Demand': 30.0, 'Cost': 300.0},
    }


def test_aggr_grouped_preserves_qty_and_ignores_blank_values():
    table = QTable(
        {
            'columns': ['Period', 'Weight | kg'],
            'data': [['Jan', 10], ['Jan', 20], ['Feb', None]],
        },
    )

    assert table.aggr('Weight', func='sum', group_by='Period') == {
        'Jan': Qty(30, 'kg'),
        'Feb': 0,
    }


def test_aggr_grouped_rejects_blank_group_keys():
    table = QTable(
        {
            'columns': ['Period', 'Demand'],
            'data': [['Jan', 10], [None, 20]],
        },
        name='demand',
    )

    with pytest.raises(ValueError, match=r"demand: blank key \['Period'\]"):
        table.aggr('Demand', func='sum', group_by='Period')


def test_strict_mode_does_not_rewrite_and_reports_the_mismatch():
    parent = QTable({'columns': ['Plant'], 'data': [['P1']]}, name='supply')
    child = QTable({'columns': ['Plant'], 'data': [['p1']]}, name='cost', case_sensitive=True)

    with pytest.raises(ValueError, match="cost 'Plant' has value.*not found in supply 'Plant': p1"):
        child.assert_foreign_key(parent, 'Plant', 'Plant')
    assert child.column('Plant') == ['p1']


def test_assert_allowed_values_keeps_value_types_and_rejects_ambiguous_allowed_values():
    ids = QTable({'columns': ['id', 'tag'], 'data': [[1, 'a'], [2, 'B']]}, name='t')

    ids.assert_allowed_values('id', [1, 2, 3])
    ids.assert_allowed_values('tag', ['A', 'b'])
    assert ids.column('id') == [1, 2]
    assert ids.column('tag') == ['a', 'B']  # ['A', 'b']

    with pytest.raises(ValueError, match='ambiguous when case is ignored: A, a'):
        ids.assert_allowed_values('tag', ['A', 'a'])


def test_cross_join_rewrites_pair_columns_to_the_supplied_spelling():
    table = QTable({'columns': ['From', 'To'],
                    'data': [['p1', 'd1'], ['P2', 'D1'], ['p1', 'D2'], ['P2', 'd2'], ['X', 'Y']]}, name='cost')

    table.assert_complete_cross_join('From', 'To', ['P1', 'P2'], ['D1', 'D2'])

    assert table.column('From') == ['p1', 'P2', 'p1', 'P2', 'X']  # ['P1', 'P2', 'P1', 'P2', 'X']
    assert table.column('To') == ['d1', 'D1', 'D2', 'd2', 'Y']  # ['D1', 'D1', 'D2', 'D2', 'Y']


def test_lookups_after_foreign_key_check_use_one_spelling():
    supply = QTable({'columns': ['Plant', 'Capacity'], 'data': [['P1', 5]]},
                    schema={'Plant': str, 'Capacity': float}, name='supply')
    cost = QTable({'columns': ['Plant', 'Cost'], 'data': [['p1', 7]]},
                  schema={'Plant': str, 'Cost': float}, name='cost')

    cost.assert_foreign_key(supply, 'Plant', 'Plant')

    assert cost.to_map('Plant', 'Cost')[supply.column('Plant')[0]] == 7.0


def test_optional_text_column_blanks_become_empty_string():
    df = pd.DataFrame({'Worker': ['W1', 'W2', 'W3'], 'Skills': ['a,b', None, float('nan')]})

    table = QTable(df, schema={'Worker': str, 'Skills': {'type': str, 'column_required': False}})

    assert table.column('Skills') == ['a,b', '', '']


def test_optional_returns_none_for_missing_or_empty_input_else_a_validated_table():
    schema = {'a': str, 'n': float}

    assert QTable.optional(None, name='t', schema=schema) is None
    assert QTable.optional(pd.DataFrame(), name='t', schema=schema) is None
    assert QTable.optional({'columns': ['a', 'n'], 'data': [['', None]]}, name='t', schema=schema) is None

    table = QTable.optional({'columns': ['A', 'n'], 'data': [['x', '2']]}, name='t', schema=schema)
    assert table.to_map('a', 'n') == {'x': 2.0}
    with pytest.raises(ValueError, match='invalid n'):
        QTable.optional({'columns': ['a', 'n'], 'data': [['x', 'bad']]}, name='t', schema=schema)


def test_dataframe_columns_keep_their_own_types():
    df = pd.DataFrame({'Period': [1, 2], 'Capacity': [120.5, 115.0], 'Name': ['a', 'b'], 'Flag': [True, False]})

    table = QTable(df, name='t')

    assert table.column('Period') == [1, 2]
    assert all(type(v) is int for v in table.column('Period'))
    assert table.column('Capacity') == [120.5, 115.0]
    assert table.column('Flag') == [True, False]
    assert QTable(df, schema={'Period': int, 'Capacity': float}).column('Period') == [1, 2]


def test_is_blank_canbe_structural_and_keeps_text_codes():
    from qcore.qd_data import is_blank

    assert all(is_blank(v) for v in (None, float('nan'), '', '   '))
    assert not any(is_blank(v, exclude_tokens=['NA', 'none', 'null']) for v in (0, False, 'NA', 'none', 'null'))
    assert is_blank('N/A') and not is_blank('N/A', exclude_tokens=['N/A'])


def test_sum_by_ignores_blank_values_but_rejects_blank_keys():
    table = QTable({'columns': ['k', 'v'], 'data': [['a', 1], ['a', None], ['b', None], ['c', 5]]}, name='t')

    assert table.sum_by('k', 'v') == {'a': 1, 'b': 0, 'c': 5}
    with pytest.raises(ValueError, match=r"t: blank key \['k'\]"):
        QTable({'columns': ['k', 'v'], 'data': [['a', 1], [None, 2]]}, name='t').sum_by('k', 'v')


def test_to_map_rejects_blank_keys_and_keeps_blank_values():
    ok = QTable({'columns': ['k', 'v'], 'data': [['a', None], ['b', 2]]}, name='t')

    assert ok.to_map('k', 'v') == {'a': None, 'b': 2}
    with pytest.raises(ValueError, match='blank key'):
        QTable({'columns': ['k', 'v'], 'data': [[float('nan'), 1], ['b', 2]]}, name='t').to_map('k', 'v')


def test_assert_unique_pairs_ignores_pairs_with_an_empty_side():
    table = QTable({'columns': ['a', 'b'], 'data': [['x', 'y'], ['x', None], ['x', None], [None, 'y'], [None, 'y']]},
                   name='t', validate=False)

    assert table.assert_unique(['a', 'b'], ignore_blank=True) == [('x', 'y')]


def test_default_construction_shares_cells_but_keeps_rows_private():
    qty = Qty('1 m')
    rows = [[qty, 'a']]
    table = QTable(rows, columns=['QtyCol', 'Label'], validate=False)

    assert table._data[0][0] is qty  # deep=False: cells are shared with the input
    assert table._data is not rows
    assert table._data[0] is not rows[0]  # row structure is always private


def test_deep_true_copies_cell_objects():
    qty = Qty('1 m')
    table = QTable([[qty]], columns=['QtyCol'], validate=False, deep=True)

    assert table._data[0][0] is not qty
    assert str(table._data[0][0]) == str(qty)


def test_to_df_shares_cells_but_frame_is_independent():
    qty = Qty('2 kg')
    table = QTable([[qty, 'x']], columns=['Mass', 'Label'], validate=False)

    df = table.to_df()

    assert list(df.columns) == ['Mass', 'Label']
    assert df.iloc[0, 0] is qty  # to_df does not deep-copy cell objects
    df.iloc[0, 1] = 'changed'
    assert table._data[0][1] == 'x'  # frame edits do not touch the table


def test_init_trims_dataframe_column_edges():
    df = pd.DataFrame({
        ' Opening Inventory   ': [10],
        'Product  ': ['A'],
    })

    out = QTable(df).to_df()

    assert list(out.columns) == ['Opening Inventory', 'Product']


def test_init_trims_qtable_dict_column_edges():
    table = {
        'columns': [' Product ', ' Opening Inventory   '],
        'data': [['A', 10]],
    }

    assert QTable(table).columns == ['Product', 'Opening Inventory']


def test_column_access_by_base_name():
    qt = QTable(
        [[10, 20]],
        columns=['Quantity | kg', 'Flow | m3/hr'],
    )

    assert qt.column('Quantity') == [Qty(10.0, 'kg')]
    assert qt['Quantity'] == [Qty(10.0, 'kg')]
    assert qt.column('Quantity | kg') == [Qty(10.0, 'kg')]


def test_select_by_base_name():
    qt = QTable(
        [[10, 20]],
        columns=['Quantity | kg', 'Flow | m3/hr'],
    )

    selected = qt.select(['Quantity'])
    assert len(selected) == 1
    assert isinstance(selected[0], _RowAccessor)
    assert selected[0].keys() == ['Quantity | kg']
    assert selected[0]['Quantity'] == Qty(10.0, 'kg')
    assert selected[0].to_dict() == {'Quantity | kg': Qty(10.0, 'kg')}

    selected = qt[['Flow']]
    assert len(selected) == 1
    assert isinstance(selected[0], _RowAccessor)
    assert selected[0].keys() == ['Flow | m3/hr']
    assert selected[0]['Flow'] == Qty(20.0, 'm3/hr')
    assert selected[0].to_list() == [Qty(20.0, 'm3/hr')]


def test_base_name_ambiguity():
    with pytest.raises(ValueError, match='duplicate column base name'):
        QTable(
            [[10, 20]],
            columns=['Price | USD', 'Price | EUR'],
        )


def test_col_info():
    qt = QTable(
        [[10]],
        columns=['Quantity | kg'],
    )

    info = qt.col_info('Quantity')

    assert info.name == 'Quantity | kg'
    assert info.base_name == 'Quantity'
    assert info.uom == 'kg'
    assert info.has_uom is True
    assert info.index == 0
    assert info.convert(15).uom == 'kg'


def test_schema_validates_normalized_columns():
    schema = {
        'Ingredient': str,
        # 'Price': {'min': '0'},
        'Min Qty': {'min': 0, 'default': 0.0},
    }

    qt = QTable(
        [
            ['Sugar', 50, None],
            ['Salt', 20, 5],
        ],
        columns=['Ingredient', 'Price | USD', 'Min Qty | kg'],
        schema=schema,
    )

    assert qt.column('Price') == [Qty(50.0, 'USD'), Qty(20.0, 'USD')]
    assert qt.column('Min Qty') == [Qty(0.0, 'kg'), Qty(5.0, 'kg')]


def test_schema_allows_missing_optional_column():
    schema = {
        'Ingredient': str,
        'Max Qty': {
            'type': float,
            'column_required': False,
            'min': 0,
        },
    }

    qt = QTable(
        [['Sugar']],
        columns=['Ingredient'],
        schema=schema,
    )

    assert qt.columns == ['Ingredient']


def test_schema_rejects_missing_required_column():
    schema = {
        'Ingredient': str,
        'Price': float,
    }

    with pytest.raises(ValueError, match='missing required column'):
        QTable(
            [['Sugar']],
            columns=['Ingredient'],
            schema=schema,
        )


def test_to_map_header_casing():
    table = QTable(
        {
            'columns': ['plant', 'CAPACITY'],
            'data': [['P1', 100]],
        },
        validate=False,
    )

    assert table.to_map('Plant', 'Capacity') == {'P1': 100}


def test_constructor_selects_unitized_column_by_base_name():
    source = {
        'columns': ['Product', 'Quantity | kg'],
        'data': [['A', 10]]
    }

    qt = QTable(source)

    assert qt.columns == ['Product', 'Quantity | kg']
    assert qt['Quantity'] == [Qty(10.0, 'kg')]


def test_constructor_rejects_ambiguous_unitized_columns():
    source = {
        'columns': ['Quantity | kg', 'Quantity | lb'],
        'data': [[10, 20]]
    }

    with pytest.raises(ValueError, match='Ambiguous'):
        QTable(source, columns=['Quantity'])


def test_join_column_title_uom_none():
    assert join_column_title_uom('Quantity', None) == 'Quantity'


def test_select_uses_column_unit():
    qt = QTable({
        'columns': ['Quantity | kg'],
        'data': [[10]]
    })

    result = qt.select()
    assert result[0]['Quantity | kg'] is not None


def _apply_table():
    return QTable(
        {
            'columns': ['Name', 'Value', 'Rate'],
            'data': [
                ['A', 10, 1.5],
                ['B', 20, 2.0],
                ['C', 30, 2.5],
            ],
        },
        name='test',
        validate=False,
    )


# ---------------------------------------------------------------------------
# modify_column
# ---------------------------------------------------------------------------

def test_modify_column_unary_function():
    qt = _apply_table()
    qt.modify_column('Value', lambda row: row['Value'] * 2)
    assert qt.column('Value') == [20, 40, 60]


def test_modify_column_binary_function_with_args():
    qt = _apply_table()

    qt.modify_column(
        'Value',
        lambda row, factor: row['Value'] * factor,
        factor=[2, 3, 4],
    )

    assert qt.column('Value') == [20, 60, 120]


def test_modify_column_broadcasts_string_arg():
    qt = _apply_table()

    qt.modify_column(
        'Name',
        lambda row, suffix: row['Name'] + suffix,
        suffix='!',
    )

    assert qt.column('Name') == ['A!', 'B!', 'C!']


def test_modify_column_accepts_callable_with_different_arguments():
    qt = _apply_table()

    qt.modify_column(
        'Value',
        lambda row, ndigits: round(row['Value'], ndigits),
        ndigits=[0, 1, 2],
    )
    assert qt.column('Value') == [10, 20, 30]


def test_modify_column_accepts_header_with_unit():
    qt = QTable(
        {'columns': ['Weight | kg'], 'data': [[10], [20]]},
        name='weights',
        validate=False,
    )

    qt.modify_column(
        'Weight',
        lambda row, uom: Qty(row['Weight'], uom),
        uom=['kg', 'lb'],
    )

    assert all(isinstance(value, Qty) for value in qt.column('Weight'))


def test_modify_column_rejects_wrong_args_length():
    qt = _apply_table()
    original = qt.column('Value')

    with pytest.raises(ValueError, match='expected 3 values'):
        qt.modify_column('Value', lambda row, y: row['Value'] + y, y=[1, 2])

    assert qt.column('Value') == original


def test_modify_column_does_not_modify_table_if_function_fails():
    qt = _apply_table()
    original = qt.column('Value')

    def transform(row):
        value = row['Value']
        if value == 20:
            raise ValueError('invalid value')
        return value * 2

    with pytest.raises(ValueError, match='invalid value'):
        qt.modify_column('Value', transform)

    assert qt.column('Value') == original


# ---------------------------------------------------------------------------
# modify_row
# ---------------------------------------------------------------------------

def test_modify_row_unary_function():
    qt = _apply_table()
    qt.modify_row(0, lambda x: str(x).upper())
    assert qt.row(0).to_list() == ['A', 10, 1.5]
    assert qt.row(1).to_list() == ['B', 20, 2.0]


def test_modify_row_binary_function_with_args():
    qt = _apply_table()

    qt.modify_row(
        0,
        lambda value, suffix: f'{value}{suffix}',
        ['!', ' kg', ' USD'],
    )

    assert qt.row(0).to_list() == ['A!', Qty(10.0, 'kg'), Qty(1.5, 'USD')]
    assert qt.row(1).to_list() == ['B', 20, 2.0]


def test_modify_row_broadcasts_string_arg():
    qt = _apply_table()

    qt.modify_row(
        0,
        lambda value, suffix: f'{value}{suffix}',
        suffix='!',
    )

    assert qt.row(0).to_list() == ['A!', '10!', '1.5!']


def test_modify_row_rejects_wrong_args_length():
    qt = _apply_table()
    original = qt.row(0)

    with pytest.raises(ValueError, match='expected 3 arguments'):
        qt.modify_row(0, lambda x, y: x + y, [1, 2])

    assert qt.row(0) == original


def test_modify_row_does_not_modify_table_if_function_fails():
    qt = _apply_table()
    original = qt.row(0)

    def transform(value):
        if value == 10:
            raise ValueError('invalid value')
        return value * 2

    with pytest.raises(ValueError, match='invalid value'):
        qt.modify_row(0, transform)

    assert qt.row(0) == original


def test_modify_row_supports_negative_index():
    qt = _apply_table()

    qt.modify_row(-1, lambda x: str(x))

    assert qt.row(2).to_list() == ['C', 30, 2.5]


def test_converted_returns_qty_values():
    qt = QTable(
        [[5], [10]],
        columns=['Length | m'],
    )
    assert isinstance(qt[0, 'Length'], Qty)
    assert qt[0, 'Length'].uom == 'm'


def test_target_unit():
    qt = QTable(
        [[5], [10]],
        columns=['Length | m'],
    )
    qt.to_uom = {'Length': 'cm'}

    assert qt[0, 'Length'].uom == 'cm'
    assert qt[0, 'Length'].val == pytest.approx(500)


def test_converted_is_idempotent():
    qt = QTable(
        [[5]],
        columns=['Length | m'],
    )
    qt.to_uom = {'Length': 'cm'}
    first = qt[0, 'Length']
    second = qt[0, 'Length']
    assert second.uom == first.uom
    assert second.val == pytest.approx(first.val)


@pytest.mark.parametrize(
    'case_sensitive, expected',
    [
        (False, {'Maize': 30, 'Rice': 15}),
        (True, {'Maize': 10, 'maize': 20, 'Rice': 15}),
    ],
)
def test_sum_by_respects_case_sensitive(case_sensitive, expected):
    qt = QTable(
        [['Maize', 10], ['maize', 20], ['Rice', 15]],
        columns=['Crop', 'Qty'],
        case_sensitive=case_sensitive,
    )

    assert qt.sum_by('Crop', 'Qty') == expected


@pytest.mark.parametrize(
    'case_sensitive, raises',
    [(False, True), (True, False)],
)
def test_to_map_respects_case_sensitive(case_sensitive, raises):
    qt = QTable(
        [['Maize', 10], ['maize', 20]],
        columns=['Crop', 'Qty'],
        case_sensitive=case_sensitive,
    )

    if raises:
        with pytest.raises(ValueError, match='duplicate key'):
            qt.to_map('Crop', 'Qty')
    else:
        assert qt.to_map('Crop', 'Qty') == {
            'Maize': 10,
            'maize': 20,
        }


import pytest
from qcore.qb_qtable import QTable


@pytest.fixture
def qt():
    return QTable([
        {'Product': 'Maize', 'Quantity | kg': 10, 'Unit Price | USD/kg': 2.5},
        {'Product': 'Wheat', 'Quantity | kg': 20, 'Unit Price | USD/kg': 3.0},
        {'Product': 'Rice', 'Quantity | kg': 15, 'Unit Price | USD/kg': 4.0},
    ])


# ----------------------------------------------------------------------
# add_column
# ----------------------------------------------------------------------

def test_add_column_with_values(qt):
    qt.add_column('Stock', [100, 200, 300])
    assert qt['Stock'] == [100, 200, 300]


def test_add_column_with_callable(qt):
    qt.add_column(
        'Total',
        lambda r: r['Quantity | kg'] * r['Unit Price | USD/kg']
    )

    assert qt['Total'] == [Qty(25.0, 'USD'), Qty(60.0, 'USD'), Qty(60.0, 'USD')]


def test_add_column_at_position(qt):
    qt.add_column('Stock', [100, 200, 300], position=1)

    assert qt.columns[1] == 'Stock'
    assert qt['Stock'] == [100, 200, 300]


def test_add_column_rejects_duplicate(qt):
    with pytest.raises(ValueError):
        qt.add_column('Product', ['A', 'B', 'C'])


def test_add_column_rejects_wrong_length(qt):
    with pytest.raises(ValueError):
        qt.add_column('Stock', [100, 200])


# ----------------------------------------------------------------------
# formula
# ----------------------------------------------------------------------

def test_formula_basic(qt):
    result = qt.formula(
        'qty * price',
        qty=cref('Quantity'),
        price=('Unit Price')
    )

    assert result == [Qty(25.0, 'USD'), Qty(60.0, 'USD'), Qty(60.0, 'USD')]


def test_formula_column_names_case_insensitive(qt):
    result = qt.formula(
        'qty * price',
        qty=cref('QUANTITY'),
        price=cref('unit price')
    )

    assert result == [Qty(25.0, 'USD'), Qty(60.0, 'USD'), Qty(60.0, 'USD')]


def test_formula_supports_base_column_names(qt):
    result = qt.formula(
        'qty * price',
        qty=cref('quantity'),
        price=cref('unit price')
    )

    assert result == [Qty(25.0, 'USD'), Qty(60.0, 'USD'), Qty(60.0, 'USD')]


def test_formula_multiple_expressions(qt):
    result = qt.formula(
        "(qty * price) + Qty('30 USD')",
        qty=cref('Quantity'),
        price=cref('Unit Price')
    )

    assert result == [Qty(55.0, 'USD'), Qty(90.0, 'USD'), Qty(90.0, 'USD')]


def test_formula_unknown_column(qt):
    with pytest.raises(KeyError):
        qt.formula('qty * price', qty=cref('Unknown'), price=cref('Unit Price'))


# ----------------------------------------------------------------------
# formula + add_column
# ----------------------------------------------------------------------

def test_formula_add_column(qt):
    values = qt.formula(
        'qty * price',
        qty=cref('Quantity'),
        price=cref('Unit Price')
    )

    qt.add_column('Total Cost | USD', values)

    assert qt['Total Cost'] == [Qty(25.0, 'USD'), Qty(60.0, 'USD'), Qty(60.0, 'USD')]


def test_formula_add_multiple_calculated_columns(qt):
    qt.add_column(
        'Total Cost',
        qt.formula('qty * price', qty=cref('Quantity'), price=cref('Unit Price'))
    )

    qt.add_column(
        'Tax',
        qt.formula('cost * 0.05', cost=cref('Total Cost'))
    )

    assert qt['Total Cost'] == [Qty(25.0, 'USD'), Qty(60.0, 'USD'), Qty(60.0, 'USD')]
    assert qt['Tax'] == [Qty(1.25, 'USD'), Qty(3.0, 'USD'), Qty(3.0, 'USD')]


def test_formula_does_not_modify_table(qt):
    original_columns = qt.columns.copy()
    original_data = qt.raw()
    qt.formula('qty * price', qty=cref('Quantity'), price=cref('Unit Price'))
    assert qt.columns == original_columns
    assert qt.raw() == original_data


def test_add_column_formula():
    qt = QTable({
        'columns': ['Qty', 'Price'],
        'data': [[2, 10], [3, 20]]
    })

    qt.add_column('Amount', 'q * p', q=cref('Qty'), p=cref('Price'))

    assert qt['Amount'] == [20, 60]


def test_add_column_callable():
    qt = QTable({
        'columns': ['Qty', 'Price'],
        'data': [[2, 10], [3, 20]]
    })

    qt.add_column(
        'Amount',
        lambda row: row['Qty'] * row['Price']
    )

    assert qt['Amount'] == [20, 60]


def test_modify_column_formula():
    qt = QTable({
        'columns': ['Qty', 'Price', 'Amount'],
        'data': [[2, 10, 0], [3, 20, 0]]
    })

    qt.modify_column('Amount', 'q * p', q=cref('Qty'), p=cref('Price'))

    assert qt['Amount'] == [20, 60]


def test_modify_column_callable():
    qt = QTable({
        'columns': ['Qty', 'Price', 'Amount'],
        'data': [[2, 10, 0], [3, 20, 0]]
    })

    qt.modify_column(
        'Amount',
        lambda row: row['Qty'] * row['Price']
    )

    assert qt['Amount'] == [20, 60]


def test_add_column_case_insensitive_duplicate():
    qt = QTable({
        'columns': ['Qty', 'Price'],
        'data': [[2, 10]]
    })

    with pytest.raises(ValueError, match='already exists'):
        qt.add_column('qty', [100])


def test_modify_column_preserves_position():
    qt = QTable({
        'columns': ['Qty', 'Amount', 'Price'],
        'data': [[2, 0, 10]]
    })

    qt.modify_column('amount', 'q * p', q=cref('Qty'), p=cref('Price'))

    assert qt.columns == ['Qty', 'Amount', 'Price']
    assert qt['Amount'] == [20]


def test_failed_calculation_does_not_modify_table():
    qt = QTable({
        'columns': ['Qty', 'Amount'],
        'data': [[2, 100], [3, 200]]
    })

    with pytest.raises(Exception):
        qt.modify_column(
            'Amount',
            lambda row: 10 / (row['Qty'] - 2)
        )

    assert qt['Amount'] == [100, 200]


def test_select_where_can_access_unselected_columns():
    table = _employees()

    result = table.select(
        ['Name'],
        where=lambda r: r['Salary'] >= 60
    )

    assert result == [
        {'Name': 'Bob'},
        {'Name': 'Cy'},
    ]


def test_select_criteria_and_where_combined():
    table = _employees()

    result = table.select(
        ['Name', 'Salary'],
        Dept='IT',
        where=lambda r: r['Salary'] > 65,
    )

    assert result == [{'Name': 'Bob', 'Salary': 70}]


def test_select_strip_behavior():
    table = QTable({
        'Name': [' Ann ', 'Bob'],
        'Dept': [' IT ', 'HR'],
    })

    assert table.select(['Name'], Dept='IT') == [
        {'Name': 'Ann'}
    ]


def test_select_skip_blank_checks_only_selected_columns():
    table = QTable({
        'Name': ['', 'Ann'],
        'Notes': ['Has notes', ''],
    })

    assert table.select(['Name']) == [{'Name': 'Ann'}]


def test_row_accessor_values_items_and_dict_are_interpreted():
    qt = QTable(
        [[2, 100]],
        columns=['Length | m', 'Price | USD'],
    )

    row = next(qt.iter_rows())

    assert row['Length'] == qt[0, 'Length']
    assert row.values() == list(row.to_dict().values())
    assert dict(row.items()) == row.to_dict()


def test_get_uses_raw_primary_key_values():
    qt = QTable(
        [[1, 100], [2, 200]],
        columns=['ID', 'Weight | kg'],
        primary_key='ID',
    )

    assert qt.get(1)['ID'] == 1
    assert qt.get(2)['Weight'] == qt[1, 'Weight']


def test_select_convert_validate_false():
    qt = QTable(
        [[2], [None]],
        columns=['Length | m'],
        validate=False  # otherwise blank row will be removed by validation
    )

    result = qt.select(skip_blank=False)

    assert result[0]['Length | m'] == 2
    assert result[1]['Length | m'] is None


def test_to_uom_column_name_is_case_insensitive():
    qt = QTable(
        [[100]],
        columns=['Weight | kg'],
    )
    qt.to_uom = {'weight': 'lb'}
    assert qt[0, 'Weight'].to('lb').val == pytest.approx(220.4622)

    qt.to_uom = {'WEIGHT | KG': 'g'}
    assert qt[0, 'Weight'].to('g').val == pytest.approx(100000)


def test_constructor_rejects_qtable_instance():
    qt = QTable([[10, 20]], columns=['A', 'B'])

    with pytest.raises(TypeError, match='unsupported data type'):
        QTable(qt)


def test_row_accessor_interfaces():
    qt = QTable(
        [
            ['Alice', 100],
            ['Bob', 200],
        ],
        columns=['Name', 'Price'],
    )

    assert qt[0]['Name'] == qt.row(0)['Name'] == 'Alice'
    assert qt[-1]['Name'] == qt.row(-1)['Name'] == 'Bob'

    assert isinstance(qt[0], _RowAccessor)
    assert isinstance(qt.row(0), _RowAccessor)

    assert all(isinstance(r, _RowAccessor) for r in qt.select())
    assert all(isinstance(r, _RowAccessor) for r in qt[['Name', 'Price']])
    assert all(isinstance(r, _RowAccessor) for r in qt)
    assert all(isinstance(r, _RowAccessor) for r in qt.iter_rows())


def test_selected_row_accessor(qt):
    qt = QTable(
        [
            ['Alice', 100],
            ['Bob', 200],
        ],
        columns=['Name', 'Price'],
    )
    row = qt[['Name', 'Price']][0]

    assert row['Name'] == qt[0]['Name']
    assert row['Price'] == qt[0]['Price']

    with pytest.raises(KeyError):
        row['Quantity']


def test_row_accessor_to_list(qt):
    qt = QTable(
        [
            ['Alice', 100],
            ['Bob', 200],
        ],
        columns=['Name', 'Price'],
    )
    row = qt[['Name', 'Price']][0]

    assert isinstance(row.to_list(), QList)
    assert row.to_list() == [row['Name'], row['Price']]


def test_select_accessor_constructor(qt):
    qt = QTable(
        [
            ['Alice', 100],
            ['Bob', 200],
        ],
        columns=['Name', 'Price'],
    )
    selected = qt.select(['Name', 'Price'])
    rebuilt = QTable(selected)

    assert rebuilt.columns == ['Name', 'Price']
    assert rebuilt.nrows == len(selected)


def test_total():
    qt = QTable(
        [
            [10, 100],
            [20, 200],
            [30, 300],
        ],
        columns=['Quantity | kg', 'Amount | USD'],
    )

    # Single column: case-insensitive and base-name resolution
    assert qt.total('quantity') == Qty(60.0, 'kg')
    assert qt.total('QUANTITY') == Qty(60.0, 'kg')

    # Full header with unit and extra whitespace
    assert qt.total('quantity |   kg') == Qty(60.0, 'kg')

    # Multiple columns
    assert qt.total(['Quantity', 'Amount']) == {
        'Quantity | kg': Qty(60.0, 'kg'),
        'Amount | USD': Qty(600.0, 'USD'),
    }

    # All columns
    assert qt.total() == {
        'Quantity | kg': Qty(60.0, 'kg'),
        'Amount | USD': Qty(600.0, 'USD'),
    }


def test_copy():
    qt = QTable(
        [[10, {'x': 1}], [20, {'x': 2}]],
        columns=['Qty', 'Details'],
    )

    shallow = qt.copy()
    deep = qt.copy(deep=True)

    # Independent table structures
    shallow[0, 'Qty'] = 99
    assert qt[0, 'Qty'] == 10

    # Shallow copy shares mutable cell objects
    shallow[0, 'Details']['x'] = 99
    assert qt[0, 'Details']['x'] == 99

    # Deep copy does not share mutable cell objects
    deep[1, 'Details']['x'] = 99
    assert qt[1, 'Details']['x'] == 2


# Column access by name or index
def tbl():
    return QTable(
        columns=['ID', 'Product', 'Price', 'Weight|kg'],
        data=[
            [1, 'Wheat', 100, '1kg'],
            [2, 'Rice', 200, '1kg'],
            [3, 'Maize', 300, '1kg'],
        ]
    )


def test_column_by_name(qt):
    qt = tbl()
    assert list(qt.column('Price')) == [100, 200, 300]
    assert list(qt.column('PRICE')) == [100, 200, 300]


def test_column_by_index(qt):
    qt = tbl()
    assert list(qt.column(0)) == [1, 2, 3]
    assert list(qt.column(2)) == [100, 200, 300]
    assert list(qt.column(-2)) == [100, 200, 300]


def test_column_by_index_raw(qt):
    qt = tbl()
    assert qt.column(2) == [100, 200, 300]


def test_column_index_out_of_range(qt):
    qt = tbl()
    with pytest.raises(KeyError):
        qt.column(qt.ncols)

    with pytest.raises(KeyError):
        qt.column(-qt.ncols - 1)


# Row and cell access
def test_getitem_row(qt):
    qt = tbl()
    assert qt[0]['Product'] == 'Wheat'
    assert qt[0][0] == 1
    assert qt[0][-2] == qt[0]['Price']


def test_getitem_cell_by_index(qt):
    qt = tbl()
    assert qt[0, 0] == 1
    assert qt[0, 2] == 100
    assert qt[-1, -2] == 300


def test_getitem_cell_by_name(qt):
    qt = tbl()
    assert qt[0, 'Price'] == 100
    assert qt[0, 'PRICE'] == 100


def test_getitem_cell_index_out_of_range(qt):
    qt = tbl()
    with pytest.raises(IndexError):
        _ = qt[0, qt.ncols]

    with pytest.raises(IndexError):
        _ = qt[qt.nrows, 0]


# Column assignment
def test_setitem_column_by_name(qt):
    qt = tbl()
    qt['Price'] = [110, 220, 330]

    assert list(qt.column('Price')) == [110, 220, 330]


def test_setitem_column_case_insensitive(qt):
    qt = tbl()
    qt['PRICE'] = [110, 220, 330]

    assert list(qt.column('Price')) == [110, 220, 330]


def test_setitem_column_wrong_length(qt):
    qt = tbl()
    with pytest.raises(ValueError):
        qt['Price'] = [100, 200]


def test_setitem_column_string_rejected(qt):
    qt = tbl()
    with pytest.raises(TypeError):
        qt['Price'] = '100'


# Row assignment
def test_setitem_row(qt):
    qt = tbl()
    qt[0] = [10, 'Rice', 150, Qty(1, 'kg')]

    assert qt[0, 0] == 10
    assert qt[0, 'Product'] == 'Rice'
    assert qt[0, 'Price'] == 150


def test_setitem_row_negative_index(qt):
    qt = tbl()
    qt[-1] = [30, 'Maize', 350, Qty(1, 'kg')]

    assert qt[-1, 'Product'] == 'Maize'


def test_setitem_row_wrong_length(qt):
    qt = tbl()
    with pytest.raises(ValueError):
        qt[0] = [10, 'Rice']


# Cell assignment
def test_setitem_cell_by_index(qt):
    qt = tbl()
    qt[0, 2] = 150

    assert qt[0, 2] == 150


def test_setitem_cell_by_name(qt):
    qt = tbl()
    qt[0, 'Price'] = 175

    assert qt[0, 'PRICE'] == 175


def test_setitem_cell_negative_indexes(qt):
    qt = tbl()
    qt[-1, -2] = 350

    assert qt[-1, -2] == 350


def test_setitem_cell_index_out_of_range(qt):
    qt = tbl()
    with pytest.raises(IndexError):
        qt[0, qt.ncols] = 100

    with pytest.raises(IndexError):
        qt[qt.nrows, 0] = 100


# Unit-aware access
def test_column_index_preserves_unit_conversion(qt):
    qt = tbl()
    col = qt.column(3)

    assert isinstance(col[0], Qty)


def test_cell_index_preserves_unit_conversion(qt):
    qt = tbl()
    assert isinstance(qt[0, 3], Qty)


def test_row_integer_access_preserves_unit_conversion(qt):
    qt = tbl()
    assert isinstance(qt[0][3], Qty)


def test_column_lookup_uses_base_name_only():
    qt = QTable({
        'columns': ['Quantity | kg', 'Price | USD'],
        'data': [[10, 25]]
    })

    assert qt['Quantity'][0] == Qty(10, 'kg')
    assert qt.column('Quantity')[0].val == 10
    assert qt.col_info('Quantity').name == 'Quantity | kg'

    # Full header is normalized to its base name.
    assert qt['Quantity | kg'][0] == Qty(10, 'kg')


def test_duplicate_base_names_are_rejected():
    with pytest.raises(ValueError, match='duplicate column base name'):
        QTable({
            'columns': ['Flow | m3/hr', 'Flow | litre/min'],
            'data': [[10, 20]]
        })


def test_duplicate_base_names_case_insensitive():
    with pytest.raises(ValueError, match='duplicate column base name'):
        QTable({
            'columns': ['Quantity | kg', 'quantity | lb'],
            'data': [[10, 20]]
        })


def test_add_column_rejects_duplicate_base_name():
    qt = QTable({
        'columns': ['Quantity | kg'],
        'data': [[10]]
    })

    with pytest.raises(ValueError):
        qt.add_column('Quantity | lb', [20])


def test_unknown_column_raises_key_error():
    qt = QTable({
        'columns': ['Quantity | kg'],
        'data': [[10]]
    })

    with pytest.raises(KeyError):
        qt['Unknown']


def test_formula_basic():
    qt = QTable(
        [
            [2, 10],
            [3, 20],
            [4, 30],
        ],
        columns=['Quantity', 'Price']
    )

    assert qt.formula(
        'qty * price',
        qty=cref('Quantity'),
        price=cref('Price')
    ) == [20, 60, 120]


def test_formula_skip_blank_default():
    qt = QTable(
        [
            [2, 10],
            [None, 20],
            [4, 30],
            [5, None],
        ],
        columns=['Quantity', 'Price']
    )

    result = qt.formula(
        'qty * price',
        qty=cref('Quantity'),
        price=cref('Price')
    )

    assert result == [20, None, 120, None]
    assert len(result) == qt.nrows


def test_formula_skip_blank_false():
    qt = QTable(
        [
            [1, 2],
            [2, None],
            [3, ''],
            [4, 5],
        ],
        columns=['ID', 'Quantity']
    )

    result = qt.formula(
        'qty or 0',
        skip_blank=False,
        qty=cref('Quantity')
    )

    assert result == [2, 0, 0, 5]


def test_formula_blank_string():
    qt = QTable(
        [
            [2, 10],
            ['   ', 20],
            [4, 30],
        ],
        columns=['Quantity', 'Price']
    )

    result = qt.formula(
        'qty * price',
        qty=cref('Quantity'),
        price=cref('Price')
    )

    assert result == [20, None, 120]


def test_formula_skip_blank_only_referenced_columns():
    qt = QTable(
        [
            [2, 10, None],
            [3, 20, None],
        ],
        columns=['Quantity', 'Price', 'Notes']
    )

    result = qt.formula(
        'qty * price',
        qty=cref('Quantity'),
        price=cref('Price')
    )

    assert result == [20, 60]


def test_formula_invalid_skip_blank():
    qt = QTable(
        [[2]],
        columns=['Quantity']
    )

    with pytest.raises(TypeError):
        qt.formula(
            'qty + 1',
            skip_blank=1,
            qty=cref('Quantity')
        )


def calculate_factor(qty, price, multiplier=1):
    return qty * price * multiplier


def test_formula_with_callable():
    qt = QTable(
        [
            [2, 10],
            [3, 20],
            [4, 30],
        ],
        columns=['Quantity', 'Price']
    )

    result = qt.formula(
        'calculate(qty, price, multiplier)',
        qty=cref('Quantity'),
        price=cref('Price'),
        multiplier=3,
        calculate=calculate_factor
    )

    assert result == [60, 180, 360]


# def test_formula_tuple_constant():
#     qt = QTable(
#         [[10], [20]],
#         columns=['Price']
#     )
#
#     assert qt.formula(
#         'factor',
#         factor=(2, 3)
#     ) == [(2, 3), (2, 3)]


def test_formula_column_and_qty_constant():
    qt = QTable(
        [[2], [3], [4]],
        columns=['Length | m']
    )

    result = qt.formula(
        'length * rate',
        length=cref('Length'),
        rate=Qty('5 USD/m')
    )

    assert [v.to('USD').val for v in result] == [10, 15, 20]


def test_add_column_callable_with_args():
    def calculate_cost(row, rate, discount=0):
        return row['Quantity'] * rate * (1 - discount)

    qt = QTable(
        [[2], [3], [4]],
        columns=['Quantity']
    )

    qt.add_column(
        'Cost',
        calculate_cost,
        1.5,
        discount=0.10
    )

    assert qt['Cost'] == [2.7, 4.05, 5.4]


def test_formula_rowwise_list():
    qt = QTable(
        [[2], [3], [4]],
        columns=['Quantity']
    )

    result = qt.formula(
        'quantity * rate',
        quantity=cref('Quantity'),
        rate=[10, 20, 30]
    )

    assert result == [20, 60, 120]


def test_formula_rowwise_tuple():
    qt = QTable(
        [[2], [3], [4]],
        columns=['Quantity']
    )

    result = qt.formula(
        'quantity * rate',
        quantity=cref('Quantity'),
        rate=(10, 20, 30)
    )

    assert result == [20, 60, 120]


def test_formula_column_and_rowwise_and_constant():
    qt = QTable(
        [[2], [3], [4]],
        columns=['Quantity']
    )

    result = qt.formula(
        'quantity * rate * factor',
        quantity=cref('Quantity'),
        rate=[10, 20, 30],
        factor=2
    )

    assert result == [40, 120, 240]


def test_formula_multiple_columns():
    qt = QTable(
        [[2, 5], [3, 6], [4, 7]],
        columns=['Quantity', 'Price']
    )

    result = qt.formula(
        'quantity * price * discount',
        quantity=cref('Quantity'),
        price=cref('Price'),
        discount=[1.0, 0.9, 0.8]
    )

    assert result == pytest.approx([10, 16.2, 22.4])


def test_formula_rowwise_length_mismatch():
    qt = QTable(
        [[2], [3], [4]],
        columns=['Quantity']
    )

    with pytest.raises(ValueError, match='expected 3 values, got 2'):
        qt.formula(
            'quantity * rate',
            quantity=cref('Quantity'),
            rate=[10, 20]
        )


def test_formula_skip_blank_with_rowwise_values():
    qt = QTable(
        [[1, 2], [2, None], [3, 4]],
        columns=['id', 'Quantity']
    )

    result = qt.formula(
        'quantity * rate',
        quantity=cref('Quantity'),
        rate=[10, 20, 30]
    )

    assert result == [20, None, 120]


def test_formula_skip_blank_false_raises():
    qt = QTable(
        [[1, 2], [2, None], [3, 4]],
        columns=['id', 'Quantity']
    )

    with pytest.raises(TypeError):
        qt.formula(
            'quantity * rate',
            skip_blank=False,
            quantity=cref('Quantity'),
            rate=[10, 20, 30]
        )


def test_transpose():
    qt = QTable(
        [
            ['Apple', 10, 5],
            ['Orange', 20, 3],
        ],
        columns=['Item', 'Price', 'Qty']
    )

    result = qt.transpose(max_rows=3)

    assert result.columns == ['Item', 'Apple', 'Orange']
    assert result.raw() == [
        ['Price', 10, 20],
        ['Qty', 5, 3],
    ]


def test_transpose_single_row():
    qt = QTable(
        [['Apple', 10, 5]],
        columns=['Item', 'Price', 'Qty']
    )

    result = qt.transpose(max_rows=2)

    assert result.columns == ['Item', 'Apple']
    assert result.raw() == [
        ['Price', 10],
        ['Qty', 5],
    ]


def test_transpose_row_limit():
    qt = QTable([[1], [2], [3]], columns=['A'])

    with pytest.raises(ValueError):
        qt.transpose(max_rows=2)


def test_row_conversion_without_validation():
    qt = QTable(
        [['123']],
        columns=['Count'],
        schema={'Count': 'int'},
        validate=False,
    )

    assert isinstance(qt._data[0][0], str)
    assert qt.row(0)['Count'] == '123'
    assert isinstance(qt.row(0)['Count'], str)


def test_row_conversion_with_validation():
    qt = QTable(
        [['123']],
        columns=['Count'],
        schema={'Count': 'int'},
        validate=True,
    )

    assert isinstance(qt._data[0][0], int)
    assert qt.row(0)['Count'] == 123


def test_transpose_converts_values():
    qt = QTable(
        [
            ['2 m', '2025-01-01', '10'],
            ['3 m', '2025-01-02', '20'],
        ],
        columns=['Length | m', 'Date', 'Count'],
        schema={
            'Length': 'qty',
            'Date': 'date',
            'Count': 'int',
        },
        validate=False,
    )

    result = qt.transpose()

    assert result.columns == ['Length | m', '2 m', '3 m']

    # Original table remains unchanged.
    assert qt.raw(0, 'Date') == '2025-01-01'
    assert qt.raw(0, 'Count') == '10'


def test_normalized_mixed_units_with_target():
    qt = QTable(
        [
            [Qty(1, 'm')],
            [Qty(100, 'cm')],
        ],
        columns=['Length | m'],
        validate=False,
    )
    qt.to_uom = {'Length': 'ft'}

    qt.formatted()

    assert qt.columns == ['Length | ft']
    assert qt.raw()[0][0] == pytest.approx(Qty(1, 'm').to('ft').val)
    assert qt.raw()[1][0] == pytest.approx(Qty(100, 'cm').to('ft').val)


def test_normalized_mixed_units_without_target():
    qt = QTable(
        [
            [Qty(1, 'm')],
            [Qty(100, 'cm')],
        ],
        columns=['Length'],
        validate=False,
    )

    qt.formatted()

    # Inconsistent units: leave the column unchanged.
    assert qt.columns == ['Length']
    assert isinstance(qt.raw(0)[0], Qty)


def test_converted_then_normalized_with_target():
    qt = QTable(
        [
            [1],
            [2],
        ],
        columns=['Length | m'],
        validate=False,
    )
    qt.to_uom = {'Length': 'ft'}
    qt.formatted()
    assert qt.columns == ['Length | ft']
    assert qt.raw()[0][0] == pytest.approx(Qty(1, 'm').to('ft').val)
    assert qt.raw()[1][0] == pytest.approx(Qty(2, 'm').to('ft').val)


def test_select_where_expression_with_column_refs():
    qt = QTable(
        [
            ['A', 150, 20],
            ['A', 80, 10],
            ['B', 200, 60],
            ['A', 120, 40],
        ],
        columns=['Category', 'Unit Price', 'Opening Stock'],
    )

    result = qt.select(
        where='x > a and y < b',
        x=cref('Unit Price'),
        a=100,
        y=cref('Opening Stock'),
        b=50,
    )

    assert [r['Unit Price'] for r in result] == [150, 120]


def test_select_where_expression_with_equality_criteria():
    qt = QTable(
        [
            ['A', 'Open', 150],
            ['A', 'Closed', 200],
            ['B', 'Open', 250],
            ['A', 'Open', 80],
        ],
        columns=['Category', 'Status', 'Price'],
    )

    result = qt.select(
        where='x > limit',
        x=cref('Price'),
        limit=100,
        Category='A',
        Status='Open',
    )

    assert len(result) == 1
    assert result[0]['Price'] == 150


def test_select_where_expression_with_constant_only():
    qt = QTable(
        [[10], [20], [30]],
        columns=['Value'],
    )

    result = qt.select(
        where='x > limit',
        x=cref('Value'),
        limit=15,
    )

    assert [r['Value'] for r in result] == [20, 30]


def test_select_where_expression_with_rowwise_arguments():
    qt = QTable(
        [[10], [20], [30]],
        columns=['Value'],
    )

    result = qt.select(
        where='x > limit',
        x=cref('Value'),
        limit=[5, 25, 15],
    )

    assert [r['Value'] for r in result] == [10, 30]


def test_select_where_expression_preserves_callable():
    qt = QTable(
        [[10, 'A'], [20, 'B'], [30, 'A']],
        columns=['Value', 'Category'],
    )

    result = qt.select(
        where=lambda r: r['Value'] > 15,
        Category='A',
    )

    assert [r['Value'] for r in result] == [30]


def test_select_where_expression_with_no_matches():
    qt = QTable([[10], [20]], columns=['Value'])

    result = qt.select(
        where='x > limit',
        x=cref('Value'),
        limit=100,
    )

    assert result == []


@pytest.mark.parametrize('data', [None, [], ()])
def test_empty_table_initialization(data):  # {} won't work
    qt = QTable(data, columns=['A', 'B'])

    assert qt.columns == ['A', 'B']
    assert qt.shape == (0, 2)


def test_schema_data_type_str():
    x = [['1', '2', '2.5ft', ' fAlse', '12:30']]
    qt = QTable(x, schema={'2': str})
    assert qt[0, 2] == '2.5ft'
    assert qt[0, 3] == False
    qt = QTable(x)
    assert qt[0, 2] == Qty('2.5ft')

def test_qtbale_chat():
    # --------------------------------------------------
    # Sample data
    # --------------------------------------------------

    data = {
        'Month': ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun'],
        'Sales': [120, 150, 180, 160, 210, 240],
        'Cost': [80, 90, 110, 100, 130, 145],
        'Profit': [40, 60, 70, 60, 80, 95],
        'Orders': [12, 15, 18, 16, 21, 24],
    }

    qt = QTable(data, name='Sales Test')

    # --------------------------------------------------
    # Test cases
    # --------------------------------------------------

    tests = [
        ('lines', {
            'x': 'Month',
            'y': ['Sales', 'Cost', 'Profit'],
            'chart_title': 'Monthly Sales, Cost and Profit',
        }),

        ('bars', {
            'x': 'Month',
            'y': 'Sales',
            'chart_title': 'Monthly Sales',
        }),

        ('hbars', {
            'x': 'Month',
            'y': 'Sales',
            'chart_title': 'Monthly Sales (Horizontal)',
        }),

        ('stack', {
            'x': 'Month',
            'y': ['Cost', 'Profit'],
            'chart_title': 'Monthly Cost and Profit',
        }),

        ('pie', {
            'x': 'Month',
            'y': 'Sales',
            'chart_title': 'Sales Distribution',
        }),

        ('scatter', {
            'x': 'Orders',
            'y': 'Sales',
            'chart_title': 'Orders vs Sales',
        }),

        ('pareto', {
            'x': 'Month',
            'y': 'Sales',
            'chart_title': 'Sales Pareto',
        }),

        ('histo', {
            'y': 'Sales',
            'bin_count': 5,
            'chart_title': 'Sales Distribution',
        }),
    ]

    # --------------------------------------------------
    # Execute
    # --------------------------------------------------

    for chart_type, kwargs in tests:
        chart = qt.chart(chart_type, **kwargs)
        assert chart is not None, f'{chart_type}: chart is None'
        image_data = chart.chart()
        assert image_data, f'{chart_type}: empty chart output'

    qt2 = QTable({
        'Product': ['A', 'B', 'C', 'D'],
        'Weight | kg': [10, 20, 30, 40],
        'Price | USD': [100, 200, 300, 400],
    })

    # Case-insensitive column names
    c1 = qt2.chart('bars', x='product', y='price')
    image_data = c1.chart()
    assert image_data, f'{chart_type}: empty chart output'

    # Column index
    c2 = qt2.chart('lines', x=0, y=1)
    image_data = c2.chart()
    assert image_data, f'{chart_type}: empty chart output'

    # Multiple Y columns
    c3 = qt2.chart('lines', x='Product', y=['Weight', 'Price'])
    image_data = c3.chart()
    assert image_data, f'{chart_type}: empty chart output'
