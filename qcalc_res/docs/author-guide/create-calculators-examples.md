# Create Calculators - Learn by Examples
<!-- TOC -->
* [Create Calculators - Learn by Examples](#create-calculators---learn-by-examples)
  * [Example 1: Dealing with quantities with `Qty()` or `q()`](#example-1-dealing-with-quantities-with-qty-or-q)
  * [Example 2: Normalize, calculate, and return quantities](#example-2-normalize-calculate-and-return-quantities)
  * [Example 3: Input and output table, `qtable` and `QTable.to_qdf()`](#example-3-input-and-output-table-qtable-and-qtableto_qdf)
  * [Example 4: Nested calculator, `qfunc`](#example-4-nested-calculator-qfunc)
  * [Example 5: Dynamic metadata with `__info`](#example-5-dynamic-metadata-with-__info)
  * [Example 6: Autofill fields from a `choice` selection](#example-6-autofill-fields-from-a-choice-selection)
  * [Final tips](#final-tips)
<!-- TOC -->
This companion document provides worked examples you can adapt directly to create qCalc calculators 
from within the front end using `mycal`.

Learning by example is often the quickest way to get started. You can study a working calculator, 
understand how its parts fit together, and then modify or combine the examples to create your own calculators.

## Example 1: Dealing with quantities with `Qty()` or `q()`

```python
def wall_area__info():
    return {
        'title': 'Wall area',
    }


def wall_area(width='12 ft', height='8 ft'):
    area_q = q(width) * q(height)
    return {'Area': area_q.to('ft^2')}
```
* You can use either `q()` or `Qty()` to convert a string into a quantity.
* `'Area': area_q.to('ft^2')` — The result is assigned the label `'Area'`.
* You can also simply return the value without a label: `area_q.to('ft^2')`. It will then be assigned the default label `'Result'`.


## Example 2: Normalize, calculate, and return quantities

```python
def rebar_weight__info():
    return {
        "title": "Rebar Weight",
        "calculate": "Estimate",
    }


def rebar_weight(diameter="12 mm", length="6 m", count=10,
                 steel_density="7850 kg/m^3"):
    
    diameter_q = q(diameter, "m")
    length_q = q(length, "m")
    density_q = q(steel_density, "kg/m^3")

    bar_area_q = pi / 4.0 * diameter_q * diameter_q  # m^2
    bar_weight_q = bar_area_q * length_q * density_q  # kg

    total_weight_q = bar_weight_q * count

    return {
        "Single Bar Weight": bar_weight_q.to("kg"),
        "Total Weight": total_weight_q.to("kg"),
    }
```
* Normalize all input quantities to known units.
* Base your calculations on normalized quantities.
* Return the results in the expected units.
* Change the **Calculate** button caption to **"Estimate"** using `"calculate": "Estimate"`.
* `count=10` (a number without a decimal point) makes the field an integer field. Try entering a fractional value—it will not be accepted.

## Example 3: Input and output table, `qtable` and `QTable.to_qdf()`

```python
def item_costs__info():
    return {
        "title": "Item Cost Rollup",
    }


def item_costs(items: qtable = {
    "columns": ["Item", "Quantity", "Unit Cost"],
    "data": [
        ["Brick", "3650 nos", "0.01 USD/nos"],
        ["Sand", "100 cft", "3.5 USD/cft"],
        ["Cement", "20 bag", "7.2 USD/bag"],
    ]
}):
    df = QTable(items).to_qdf()
    cost = QList(df["Quantity"]).mul(df["Unit Cost"])
    df["cost"] = cost
    total_cost = cost.sum()

    return {
        "Item Costs": df.to_dict(),
        "Total Cost": total_cost,
    }
```

* Use a dict with `"columns"` and `"data"` to represent an input data table using the `qtable` annotation.
* `QTable.to_qdf()` provides safe and lightweight DataFrame-like functionality in Python.
* `.to_dict()` displays a table in the output.
* `QList()` is a list of values in which strings such as `"3650 nos"` are converted to quantities; `.mul()` multiplies two columns element-wise with units.
* `QList.sum()` totals a list of quantities with units.
* To lock columns of an input table, set `attrs` in the `__info` schema (`"schema": {"items": {"attrs": {...}}}`):
  * `'readonly_cols': ['Item']` locks the header and the values of those columns; rows can then not be added or deleted.
  * `'fixed_headers': ['Quantity']` locks only the header, the values remain editable. Use `True` to lock every column.
  * Column names match ignoring case and any `|unit` suffix. The default table in the function signature is the reference, and the server restores any locked header or value that is changed.
  * Tables with locked columns cannot be replaced by pasting or by loading a CSV/JSON file.
* To limit or widen columns of an input table, add `'col_widths'` to the same `attrs`:
  * `'col_widths': {'Group': 150, 'Label': {'max': 320, 'wrap': True}, 'Value': {'min': 90}}`.
  * A whole number is the maximum width of that column in pixels. A dict may hold `min`, `max` and `width` (pixels) and `wrap` (`True` shows long text on several lines instead of cutting it off). Columns that are not listed keep the default of 60 to 320 pixels.
  * Column names match like the lock options: ignoring case and any `|unit` suffix; a name that is not a column is ignored.
  * Widths are display only: they do not lock anything and can be combined with `readonly_cols` and `fixed_headers`. A value that is not a positive whole number, or `min` greater than `max`, raises an error.
* `'align': {'Value': 'right'}` in the same `attrs` aligns a column and its header (`left`, `center` or `right`).
* To format output tables, add `out_schema` to `__info`, keyed by the result name:
  * `'out_schema': {'Method Comparison': {'attrs': {'col_widths': {'Note': {'max': 260, 'wrap': True}}, 'align': {'Quantity': 'right'}, 'page_all': True}}}`.
  * `col_widths` and `align` work as for input tables. `page_all` shows every row of that table without paging and overrides the calculator-wide `table_out_all` for it (`False` keeps paging although `table_out_all` is on).
  * Numeric output columns are right-aligned automatically, header included: int/float columns, `|unit` columns, and columns where every non-empty cell is a number or number with a unit (`'399.6 bag'`, `'+39 %'`). Text, dates and booleans stay left. Use `'align': {'Year': 'left'}` to opt a column out. Input tables are not auto-aligned.
  * The key is the result name as returned, for example `'Method Comparison'`; a nested result uses its joined title. Names of columns that are not in the table are ignored, so one entry can serve results whose columns vary. Any other `attrs` key raises an error.


## Example 4: Nested calculator, `qfunc`

Use the `circle` calculator to find the area, then multiply it by the pressure to get the total load.

```python
def total_load__info():
    return {"title": "Total Load on a circular area"}


def total_load(area_calc: qfunc = "circle", pressure="5 kN/m^2"):
    area_calc = QFunc(area_calc)
    area_q = area_calc.outputs["Area"]
    pr_q = q(pressure)
    force_q = area_q * pr_q
    return {"Total Load": force_q.to("kN")}
```

qCalc shows the circle fields alongside the pressure field. Inside the parent, wrap the raw
argument with `QFunc`. Reading `inputs` does not run the child. Reading `outputs` runs it
once and caches its result on that instance.

* `area_calc.inputs["radius"]` is the value passed to the child's `radius` parameter.
* `area_calc.outputs["Radius"]` is the radius returned by `circle`.

Try entering only a diameter. The radius input has no numeric value, but the radius output
is half the diameter. Use the exact parameter names for inputs and the exact return keys for outputs.

## Example 5: Dynamic metadata with `__schema()`

```python
def unit_converter__info():
    return {
        'title': 'Unit Converter',
        'schema': {
            'quantity': {
                'type': 'choice',
                'choices': ['length', 'weight'],
                'initial': 'length',
            },
            'from_unit': {'type': 'choice', 'choices': ['m', 'ft']},
            'to_unit': {'type': 'choice', 'choices': ['m', 'ft']},
        },
        'reload': {
            'quantity': {'fields': ['from_unit', 'to_unit']},
        },
    }


def unit_converter__schema(ctx):
    quantity = ctx.current_value('quantity', str, 'length')
    units = (
        ['m', 'cm', 'ft', 'in']
        if quantity == 'length'
        else ['kg', 'g', 'lb', 'oz']
    )
    return {
        'from_unit': {'choices': units},
        'to_unit': {'choices': units},
    }


def unit_converter__input(ctx):
    quantity = ctx.current_value('quantity', str, 'length')
    units = ['m', 'ft'] if quantity == 'length' else ['kg', 'lb']
    return {'from_unit': units[0], 'to_unit': units[1]}


def unit_converter(value=10.0, quantity='length', from_unit='m', to_unit='ft'):
    result_q = q(f"{value} {from_unit}")
    return {'Result': result_q.to(to_unit)}
```
* `__info()` provides the static form structure and a `reload` trigger.
* `__schema(ctx)` runs when the form is built and supplies request-dependent choices.
* `__input(ctx)` supplies defaults that are valid for the newly selected category.
* On a reload, use `ctx.posted_raw()` or `ctx.current_value()` to read the selected trigger value.

## Example 6: Autofill fields from a `choice` selection

```python
def wall_paint2__info():
    return {
        'title': 'Paint Required for a Wall v2',
        'calculate': 'Estimate',
        'schema': {
            'brand': {
                'type': 'choice',
                'choices': ['standard', 'premium'],
                'initial': 'standard',
            },
            'coverage': {'attrs': {'readonly': True}},
            'tin_size': {'attrs': {'readonly': True}},
            'coats': {
                'type': 'choice',
                'choices': [1, 2],
                'initial': 2,
            },
        },
        'autofill': {
            'brand': {
                'fields': ['coverage', 'tin_size'],
                'values': {
                    'standard': ['350', '1.0'],
                    'premium': ['600', '1.5'],
                },
            },
        },
        'tags': 'home, painting, estimation',
    }


def wall_paint2(
    width='12 ft',
    height='8 ft',
    brand='standard',
    coverage='350 sqft/gal',
    tin_size='1 gal',
    coats=2
):

    width_q = Qty(width, 'ft')
    height_q = Qty(height, 'ft')
    coverage_q = Qty(coverage, 'sqft/gal')
    tin_size_q = Qty(tin_size)

    area = width_q * height_q * int(coats)
    paint = area / coverage_q
    tins = paint / tin_size_q

    return {
        'Paint needed': Qty(paint, 'gal'),
        'Tins to buy': tins
    }
```
* `'autofill'` links the `brand` choice field to other fields (`coverage`, `tin_size`), filling them in automatically whenever the user picks a different brand.
* The `autofill` mapping under `brand` lists the target `fields` in order, then supplies one value list per `choices` key (`standard`, `premium`) matching that order.
* The user cannot edit `coverage` or `tin_size`; the fields are locked with `{'attrs': {'readonly': True}}`.
* Use this pattern whenever picking one option (a brand, a material, a preset) should reasonably populate several related numeric or unit fields at once.

## Final tips

- Keep your core function pure: normalize, calculate, return.
- Keep UI behavior in `__info` and other optional hooks.
- Prefer explicit output unit conversion.
