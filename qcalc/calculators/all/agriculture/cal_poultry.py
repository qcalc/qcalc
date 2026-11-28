# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha

import pandas as pd
import pulp

from qcore import qtable, QTable, Qty
from qcore import validate_schema_if_needed, as_float

from calc import POULTRY_INGREDIENTS_SCHEMA, POULTRY_NUTRIENT_SPECS_SCHEMA
from calc import field_show_zero, table_poultry_ingredients, table_poultry_nutrients
from calc import safe_objective_value, solver, slack_table

_TOL = 1e-7


def _val(value):
    """Return a Qty value, preserving None."""
    return value.val if isinstance(value, Qty) else value


def _key(value):
    """Normalize a nutrient or column name."""
    return QTable.base_name(value).strip().casefold()


def _constraint_name(value):
    return _key(value).replace(' ', '_')


def optima_poultry(
    ingredients: qtable,
    nutrients: qtable,
    basis_quantity,
    quantity_unit,
    currency,
    show_zero,
):
    validate_schema_if_needed('optima_poultry')

    ingr = QTable(
        ingredients, name='ingredients', schema=POULTRY_INGREDIENTS_SCHEMA
    )
    nutr = QTable(
        nutrients, name='nutrients', schema=POULTRY_NUTRIENT_SPECS_SCHEMA
    )

    ingr.assert_unique('Ingredient')
    nutr.assert_unique('Nutrient')
    nutr.assert_columns(['Nutrient', 'Unit', 'Min', 'Max'])
    ingr.assert_columns_match_domain(
        nutr,
        'Nutrient',
        matrix_reserved_cols=['Ingredient', 'Price', 'Min Qty', 'Max Qty'],
        require_master_in_matrix=True,
        require_matrix_in_master=False,
    )

    basis = as_float(basis_quantity, 0.0)
    if basis <= 0:
        raise ValueError('Basis quantity must be greater than zero')
    if not ingr.nrows:
        raise ValueError('Ingredients must contain at least one ingredient')
    if not nutr.nrows:
        raise ValueError('Nutrient specifications must contain at least one nutrient')

    qty_u = Qty(1, quantity_unit).uom
    cur_u = Qty(1, currency).uom

    # Use raw rows with ColumnInfo indexes. Dictionary records from select()
    # use full headers (e.g. 'Price | USD/kg'), not schema base names.
    ingredient_col = ingr.col_info('Ingredient')
    price_col = ingr.col_info('Price')
    min_qty_col = ingr.col_info('Min Qty')
    max_qty_col = ingr.col_info('Max Qty')

    ingredient_names = [
        ingr[row_idx][ingredient_col.index]
        for row_idx in range(ingr.nrows)
    ]

    product_columns = {'ingredient', 'price', 'min qty', 'max qty'}
    content_cols = {
        _key(info.base_name): info
        for info in (ingr.col_info(col) for col in ingr.columns)
        if _key(info.base_name) not in product_columns
    }

    # The domain check above guarantees that each specified nutrient has a
    # corresponding ingredient-content column, regardless of its header unit.

    # Nutrient targets use the explicit Unit column (pct, kcal/kg, etc.).
    nutr.modify_column(
        'Min',
        lambda row, unit: None if row['Min'] is None else Qty(row['Min'], unit),
        unit=nutr['Unit'],
    )
    nutr.modify_column(
        'Max',
        lambda row, unit: None if row['Max'] is None else Qty(row['Max'], unit),
        unit=nutr['Unit'],
    )
    nutrient_rows = nutr.select()

    # Prepare numeric ingredient data for the linear program. ColumnInfo
    # resolves the actual header and converts its cell value using its unit.
    price, lower, upper, content = {}, {}, {}, {}
    for row_idx in range(ingr.nrows):
        name = ingr[row_idx][ingredient_col.index]
        price[name] = as_float(
            _val(price_col.convert(ingr[row_idx][price_col.index])), 0.0
        )
        lower[name] = as_float(
            _val(min_qty_col.convert(ingr[row_idx][min_qty_col.index])), 0.0
        )
        max_qty = _val(max_qty_col.convert(ingr[row_idx][max_qty_col.index]))
        upper[name] = None if max_qty is None else as_float(max_qty, 0.0)

        if price[name] < 0:
            raise ValueError(f'Price cannot be negative for ingredient: {name}')
        if lower[name] < 0:
            raise ValueError(f'Min Qty cannot be negative for ingredient: {name}')
        if upper[name] is not None and lower[name] > upper[name]:
            raise ValueError(f'Min Qty cannot exceed Max Qty for ingredient: {name}')

        content[name] = {}
        for key, info in content_cols.items():
            value = as_float(_val(info.convert(ingr[row_idx][info.index])), 0.0)
            if value < 0:
                raise ValueError(f'Nutrient content cannot be negative for ingredient: {name}')
            if info.uom == 'pct' and value > 100:
                raise ValueError(
                    f'Nutrient content cannot exceed 100% for ingredient: {name}'
                )
            if info.uom == 'pct':
                value = value / 100
            content[name][key] = value

    # Build the least-cost fixed-batch linear program.
    prob = pulp.LpProblem('optima_poultry', pulp.LpMinimize)
    qty_vars = {
        name: pulp.LpVariable(
            f'Qty_{i}', lowBound=lower[name], upBound=upper[name]
        )
        for i, name in enumerate(ingredient_names)
    }

    prob += pulp.lpSum(price[name] * qty_vars[name] for name in ingredient_names)
    prob += pulp.lpSum(qty_vars.values()) == basis, 'Total Mix'

    supplied = {
        key: pulp.lpSum(
            content[name][key] * qty_vars[name] for name in ingredient_names
        )
        for key in content_cols
    }

    need = {}
    for row in nutrient_rows:
        name = row['Nutrient']
        key = _key(name)
        minimum = _val(row['Min'])
        maximum = _val(row['Max'])

        if minimum is not None:
            minimum = as_float(minimum, 0.0)
        if maximum is not None:
            maximum = as_float(maximum, 0.0)

        if minimum is not None and maximum is not None and minimum > maximum:
            raise ValueError(f'Min cannot exceed Max for nutrient: {name}')

        if row['Unit'] == 'pct':
            minimum = minimum / 100
            maximum = maximum / 100

        need[key] = {
            'name': name,
            'unit': row['Unit'],
            'min': minimum,
            'max': maximum,
        }

        if minimum is not None:
            prob += (
                supplied[key] >= minimum * basis,
                f'min_{_constraint_name(name)}',
            )
        if maximum is not None:
            prob += (
                supplied[key] <= maximum * basis,
                f'max_{_constraint_name(name)}',
            )

    prob.solve(solver())
    status = pulp.LpStatus[prob.status]
    objective = safe_objective_value(prob)

    # Return status and diagnostics without presenting unsolved variables as zero.
    if status != 'Optimal':
        return {
            'Summary': pd.DataFrame([{
                'Model': 'Poultry Feed Formulation',
                'Status': status,
                'Objective': objective,
                f'Cost ({cur_u}/batch)': None,
                f'Cost ({cur_u}/{qty_u})': None,
                f'Basis ({qty_u})': round(basis, 4),
                'Ingredients Used': None,
            }]),
            'Decision Table': pd.DataFrame(),
            'Nutrient Balance': pd.DataFrame(),
            'Price Sensitivity': pd.DataFrame(),
            'Constraint Slack': slack_table(prob),
        }

    qty = {name: float(qty_vars[name].value() or 0) for name in ingredient_names}
    cost_batch = sum(price[name] * qty[name] for name in ingredient_names)
    totals = {
        key: float(pulp.value(expression) or 0)
        for key, expression in supplied.items()
    }

    # Ingredient quantities and nutrient contributions.
    plan_rows = []
    for name in ingredient_names:
        if not show_zero and qty[name] <= _TOL:
            continue

        row = {
            'Ingredient': name,
            f'Qty ({qty_u})': round(qty[name], 4),
            '% of Mix': round(qty[name] / basis * 100, 4),
            f'Price ({cur_u}/{qty_u})': round(price[name], 6),
            f'Cost ({cur_u})': round(price[name] * qty[name], 4),
        }
        row.update({
            f'{info.base_name} Supplied': round(content[name][key] * qty[name], 4)
            for key, info in content_cols.items()
        })
        plan_rows.append(row)

    # Nutrient requirements and actual batch supply.
    balance_rows = []
    for key, spec in need.items():
        minimum, maximum = spec['min'], spec['max']
        got = totals[key]
        required = None if minimum is None else minimum * basis
        constraint = prob.constraints.get(
            f"min_{_constraint_name(spec['name'])}"
        )
        shadow_price = (
            None if constraint is None or constraint.pi is None
            else round(float(constraint.pi), 6)
        )

        balance_rows.append({
            'Nutrient': spec['name'],
            f'Min ({spec["unit"]})': (
                None if minimum is None else round(minimum, 6)
            ),
            f'Max ({spec["unit"]})': (
                None if maximum is None else round(maximum, 6)
            ),
            f'Required ({spec["unit"]} in batch)': (
                None if required is None else round(required, 4)
            ),
            f'Supplied ({spec["unit"]} in batch)': round(got, 4),
            f'Surplus ({spec["unit"]} in batch)': (
                None if required is None else round(max(0, got - required), 4)
            ),
            f'Actual ({spec["unit"]})': round(got / basis, 6),
            f'Shadow Price ({cur_u} per {spec["unit"]})': shadow_price,
        })

    # Nutrients not included in the target table are still reported.
    extra_rows = []
    for key, info in content_cols.items():
        if key in need:
            continue
        unit = info.uom or qty_u
        extra_rows.append({
            'Nutrient': info.base_name,
            f'Supplied ({unit} in batch)': round(totals[key], 4),
        })

    # Reduced costs show the price reduction required for an unused ingredient
    # to enter the current optimal solution.
    sensitivity_rows = []
    for name in ingredient_names:
        used = qty[name] > _TOL
        reduced_cost = qty_vars[name].dj
        price_drop = (
            None if used or reduced_cost is None
            else max(0, float(reduced_cost))
        )
        sensitivity_rows.append({
            'Ingredient': name,
            f'Price ({cur_u}/{qty_u})': round(price[name], 6),
            'Used': 'Yes' if used else 'No',
            'Price Drop to Enter': (
                None if price_drop is None else round(price_drop, 6)
            ),
            'Break-even Price': (
                None if price_drop is None
                else round(price[name] - price_drop, 6)
            ),
        })

    out = {
        'Summary': pd.DataFrame([{
            'Model': 'Poultry Feed Formulation',
            'Status': status,
            'Objective': objective,
            f'Cost ({cur_u}/batch)': round(cost_batch, 4),
            f'Cost ({cur_u}/{qty_u})': round(cost_batch / basis, 6),
            f'Basis ({qty_u})': round(basis, 4),
            'Ingredients Used': sum(qty[name] > _TOL for name in ingredient_names),
        }]),
        'Decision Table': pd.DataFrame(plan_rows),
        'Nutrient Balance': pd.DataFrame(balance_rows),
    }

    if extra_rows:
        out['Other Nutrients'] = pd.DataFrame(extra_rows)

    out['Price Sensitivity'] = pd.DataFrame(sensitivity_rows)
    out['Constraint Slack'] = slack_table(prob)
    return out


def optima_poultry__info():
    return {
        'title': 'Optimization: Poultry Feed Formulation',
        'desc': (
            'Find the least-cost combination of feed ingredients that meets the nutrient '
            'specification for a fixed batch of feed (for example a broiler starter ration). '
            'Ingredient content may be entered as percentages (columns ending in %) or as '
            'absolute amounts per quantity unit (for example ME kcal/kg). Results show the '
            'ingredient quantities, nutrient balance with shadow prices, and the price at '
            'which an unused ingredient would enter the mix.'
        ),
        'calculate': 'Solve',
        'schema': {
            'ingredients': table_poultry_ingredients('ingredients'),
            'nutrients': table_poultry_nutrients('nutrients'),
            'basis_quantity': {
                'initial': 100,
                'help_text': (
                    'Total quantity of feed to formulate. The ingredient decision '
                    'variables must sum to this quantity.'
                ),
            },
            'quantity_unit': {
                'initial': 'kg',
                'help_text': (
                    'Quantity unit of ingredients and of the basis. It labels the '
                    'results; input values are not converted to another batch unit.'
                ),
            },
            'currency': {
                'initial': 'usd',
                'help_text': 'Currency of the ingredient Price (price per quantity unit).',
            },
            'show_zero': field_show_zero(),
        },
        'layout': 'lr',
        'tags': (
            'poultry, feed formulation, least cost, livestock, nutrition, '
            'linear programming, cost'
        ),
    }
