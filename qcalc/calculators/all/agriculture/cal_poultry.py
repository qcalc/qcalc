# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha

import pandas as pd
import pulp
from qcore import qtable, QTable, Qty
from qcore import validate_schema_if_needed
from qcore import normalize_name, as_float, to_float, val2fraction

from calc import POULTRY_INGREDIENTS_SCHEMA, POULTRY_NUTRIENT_SPECS_SCHEMA
from calc import field_show_zero, table_poultry_ingredients, table_poultry_nutrients
from calc import safe_objective_value, solver, slack_table

_PRODUCT_COLUMNS = {'ingredient', 'price', 'min qty', 'max qty'}
_TOL = 1e-7


def _match_content_column(key, content_cols):
    """Match a nutrient name to an ingredient content column.

    Exact normalized match wins; otherwise the first column whose normalized
    name is a prefix/suffix match of the nutrient name (in either direction)
    is returned, e.g. nutrient "Calcium" matches column "Calcium %".
    """
    if key in content_cols:
        return content_cols[key]
    for norm, orig in content_cols.items():
        if norm.startswith(key) or key.startswith(norm):
            return orig
    return None


def optima_poultry(
    ingredients: qtable,
    nutrients: qtable,
    basis_quantity,
    quantity_unit,
    currency,
    show_zero,
):
    validate_schema_if_needed('optima_poultry')
    feeds = QTable(ingredients, name='ingredients', schema=POULTRY_INGREDIENTS_SCHEMA)
    specs = QTable(nutrients, name='nutrients', schema=POULTRY_NUTRIENT_SPECS_SCHEMA)
    # units are labels only: every table value is already in these units, so nothing is converted
    qty_u = Qty(1, quantity_unit).uom
    cur_u = Qty(1, currency).uom
    basis = as_float(basis_quantity, 0.0)
    if basis <= 0:
        raise Exception('basis quantity must be greater than zero')
    if not feeds.nrows:
        raise Exception('ingredients must contain at least one ingredient row')

    names = feeds.assert_unique('Ingredient')
    rows = {row['Ingredient']: row for row in feeds.select()}
    content_cols = {normalize_name(c): c for c in feeds.columns
                    if normalize_name(c) not in _PRODUCT_COLUMNS}
    if not content_cols:
        raise Exception('ingredients must contain at least one nutrient content column')

    nutrient_names = specs.assert_unique('Nutrient')
    need = {}
    for row in specs.select():
        name = row['Nutrient']
        # Schema coerces Min/Max to floats at load: blank/NaN Min -> 0.0, blank/NaN Max -> None.
        mn = row.get('Min', 0.0)
        mx = row.get('Max')
        if mx is not None and mx < mn:
            raise Exception(f'Max cannot be below Min for nutrient: {name}')
        col = _match_content_column(normalize_name(name), content_cols)
        if col is None:
            raise Exception(f"No nutrient content column for '{name}' found in ingredients "
                            f"({', '.join(content_cols.values())})")
        need[name] = {'min': mn, 'max': mx, 'col': col}

    content = {}
    for f in names:
        by_col = {}
        for col in content_cols.values():
            v = as_float(rows[f].get(col), 0.0)
            # Values in % columns (e.g. 'Crude Protein | pct') are stored as percentages
            # (e.g. 9.0 = 9%); convert to fraction only when uom is 'pct'.
            info = feeds.col_info(col)
            if info.uom == 'pct':
                v = v / 100.0  # convert % to fraction
                if v < 0 or v > 1:
                    raise Exception(f'Nutrient content must be between 0% and 100% for ingredient: {f}')
                elif v < 0:
                    raise Exception(f'Nutrient content cannot be negative for ingredient: {f} ({col})')
            by_col[col] = v
        content[f] = by_col

    # Price/Min Qty/Max Qty are schema columns, already coerced at load: Price is a
    # required float, blank Min Qty -> 0.0, blank/NaN Max Qty -> None.
    price = {f: rows[f]['Price'] for f in names}
    lo = {f: rows[f].get('Min Qty', 0.0) for f in names}
    hi = {f: rows[f].get('Max Qty') for f in names}
    for f in names:
        if hi[f] is not None and lo[f] > hi[f]:
            raise Exception(f'Min Qty cannot exceed Max Qty for ingredient: {f}')

    prob = pulp.LpProblem('optima_poultry', pulp.LpMinimize)
    x = {f: pulp.LpVariable(f'Qty_{f}', lowBound=lo[f], upBound=hi[f]) for f in names}
    prob += pulp.lpSum(price[f] * x[f] for f in names)
    # Fixed-size batch: the decision variables must sum to the basis quantity.
    prob += pulp.lpSum(x[f] for f in names) == basis, 'Total Mix'

    def supplied(col):
        return pulp.lpSum(content[f][col] * x[f] for f in names)

    for n in nutrient_names:
        key = n.replace(' ', '_')
        info = need[n]
        col = info['col']
        # Nutrient mins/maxes in % columns are stored as percentages
        per_unit = info['min'] / 100.0
        per_unit_max = info['max'] / 100.0 if info['max'] is not None else None
        prob += supplied(col) >= per_unit * basis, f'min_{key}'
        if per_unit_max is not None:
            prob += supplied(col) <= per_unit_max * basis, f'max_{key}'

    prob.solve(solver())
    status = pulp.LpStatus[prob.status]

    qty = {f: float(x[f].value() or 0.0) for f in names}
    cost_batch = sum(price[f] * qty[f] for f in names)

    plan_rows = []
    for f in names:
        if not (show_zero or qty[f] > _TOL):
            continue
        row = {
            'Ingredient': f,
            f'Qty ({qty_u})': round(qty[f], 4),
            '% of Mix': round(qty[f] / basis * 100, 4),
            f'Price ({cur_u}/{qty_u})': round(price[f], 6),
            f'Cost ({cur_u})': round(price[f] * qty[f], 4),
        }
        for col in content_cols.values():
            row[f'{col} Supplied'] = round(content[f][col] * qty[f], 4)
        plan_rows.append(row)

    balance_rows = []
    for n in nutrient_names:
        info = need[n]
        col = info['col']
        got = sum(content[f][col] * qty[f] for f in names)
        # % column: min is a percentage of the basis quantity
        required = info['min'] / 100.0 * basis
        amt_unit = f'{qty_u} in batch'
        actual = got / basis * 100
        n_unit = '%'
        con = prob.constraints.get(f"min_{n.replace(' ', '_')}")
        balance_rows.append({
            'Nutrient': n,
            f'Min ({n_unit})': round(info['min'], 6),
            f'Max ({n_unit})': round(info['max'], 6) if info['max'] is not None else None,
            f'Required ({amt_unit})': round(required, 4),
            f'Supplied ({amt_unit})': round(got, 4),
            f'Surplus ({amt_unit})': round(max(0.0, got - required), 4),
            f'Actual ({n_unit})': round(actual, 6),
            f'Cost of 1 More {qty_u} ({cur_u})': None if con is None or con.pi is None else round(float(con.pi), 6),
        })

    constrained_cols = {info['col'] for info in need.values()}
    extra_rows = []
    for col in content_cols.values():
        if col in constrained_cols:
            continue
        amt_unit = 'kcal in batch' if 'kcal' in col.lower() else f'{qty_u} in batch'
        extra_rows.append({
            'Nutrient': col,
            f'Supplied ({amt_unit})': round(sum(content[f][col] * qty[f] for f in names), 4),
        })

    sensitivity_rows = []
    for f in names:
        used = qty[f] > _TOL
        drop = None if used or x[f].dj is None else max(0.0, float(x[f].dj))
        sensitivity_rows.append({
            'Ingredient': f,
            f'Price ({cur_u}/{qty_u})': round(price[f], 6),
            'Used': 'Yes' if used else 'No',
            'Price Drop to Enter': None if drop is None else round(drop, 6),
            'Break-even Price': None if drop is None else round(price[f] - drop, 6),
        })

    out = {
        'Summary': pd.DataFrame([{
            'Model': 'Poultry Feed Formulation',
            'Status': status,
            'Objective': safe_objective_value(prob),
            f'Cost ({cur_u}/batch)': round(cost_batch, 4),
            f'Cost ({cur_u}/{qty_u})': round(cost_batch / basis, 6),
            f'Basis ({qty_u})': round(basis, 4),
            'Ingredients Used': sum(qty[f] > _TOL for f in names),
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
                'help_text': ('Total quantity of feed to formulate. The ingredient decision '
                              'variables must sum to this quantity.'),
            },
            'quantity_unit': {
                'initial': 'kg',
                'help_text': ('Quantity unit of ingredients and of the basis. It only labels '
                              'the results; no values are converted.'),
            },
            'currency': {
                'initial': 'usd',
                'help_text': 'Currency of the ingredient Price (price per quantity unit).',
            },
            'show_zero': field_show_zero(),
        },
        'layout': 'lr',
        'tags': 'poultry, feed formulation, least cost, livestock, nutrition, linear programming, cost',
    }
