# qCalc Author Guide: QTable

**Purpose:** A practical guide for qCalc calculator authors who need to
create, inspect, select, aggregate, validate, and transform tabular data
with `QTable`.

`QTable` is qCalc's small in-memory table model. It stores ordinary
Python lists and dictionaries in **qtable** form. `qdf` is a separate,
restricted pandas computation facade; use `QTable.to_qdf()` when a
calculator needs that interface.

> The examples use the public `QTable` API and the qtable payload shape
> supported by the current `QTable` implementation.

------------------------------------------------------------------------

## 1. The qtable data structure

`qtable` is an input annotation, not a dictionary constructor. The editor exchanges a table payload with two required entries:

``` python
payload = {
    'columns': ['ID', 'Name', 'Department', 'Salary'],
    'data': [
        [101, 'Alice', 'IT', 65000],
        [102, 'Bob', 'HR', 48000],
        [103, 'Carol', 'IT', 72000],
    ],
}
```

-   `columns` is an ordered list of column names.
-   `data` is a list of rows.
-   Each row is a list whose values follow the order in `columns`.
-   The number of values in each row must match the number of columns.
-   A qtable may also carry optional `schema`, `primary_key`, and `unique`
    metadata.

Create a table:

``` python
employees = QTable(payload, primary_key='ID', name='Employees')
```

The examples below use this table unless another qtable is shown.

### Employee table

``` python
employee_data = {
    'columns': ['ID', 'Name', 'Department', 'Salary', 'Active'],
    'data': [
        [101, 'Alice', 'IT', 65000, True],
        [102, 'Bob', 'HR', 48000, True],
        [103, 'Carol', 'IT', 72000, True],
        [104, 'David', 'Finance', 58000, False],
        [105, 'Eva', 'HR', 52000, True],
    ],
}

employees = QTable(
    employee_data,
    primary_key='ID',
    name='Employees',
)
```

------------------------------------------------------------------------

## 2. Initializing a QTable

`QTable` accepts several input formats. For calculator authors, qtable is
usually the clearest format because its column order is explicit.

### 2.1 From qtable data (recommended)

``` python
employee_data = {
    'columns': ['ID', 'Name', 'Department', 'Salary'],
    'data': [
        [101, 'Alice', 'IT', 65000],
        [102, 'Bob', 'HR', 48000],
        [103, 'Carol', 'IT', 72000],
    ],
}

employees = QTable(employee_data, primary_key='ID')
```

You can select and reorder columns during initialization:

``` python
salary_view = QTable(
    employee_data,
    columns=['Name', 'Salary'],
)
```

### 2.2 From a list of row dictionaries

Column names are inferred from the union of dictionary keys, in
first-seen order. Missing keys become `None`.

``` python
employee_rows = [
    {'ID': 101, 'Name': 'Alice', 'Department': 'IT'},
    {'ID': 102, 'Name': 'Bob', 'Salary': 48000},
    {'ID': 103, 'Name': 'Carol', 'Department': 'IT', 'Salary': 72000},
]

employees = QTable(employee_rows, primary_key='ID')
```

Specify columns to control order and projection:

``` python
employees = QTable(
    employee_rows,
    columns=['ID', 'Name', 'Department', 'Salary'],
)
```

### 2.3 From a list of row lists

Supply the column names separately:

``` python
employee_rows = [
    [101, 'Alice', 'IT', 65000],
    [102, 'Bob', 'HR', 48000],
    [103, 'Carol', 'IT', 72000],
]

employees = QTable(
    employee_rows,
    columns=['ID', 'Name', 'Department', 'Salary'],
    primary_key='ID',
)
```

Short rows are padded with `None`; rows longer than the first row are
rejected.

### 2.4 From a column dictionary

Each dictionary value is a column sequence. All selected columns must
have equal lengths.

``` python
employee_columns = {
    'ID': [101, 102, 103],
    'Name': ['Alice', 'Bob', 'Carol'],
    'Department': ['IT', 'HR', 'IT'],
    'Salary': [65000, 48000, 72000],
}

employees = QTable(employee_columns, primary_key='ID')
```

### 2.5 From a pandas DataFrame

``` python
import pandas as pd

df = pd.DataFrame(employee_columns)
employees = QTable(df, primary_key='ID')
```

### 2.6 Create an empty table

An empty table can still have predefined columns:

``` python
employees = QTable(columns=['ID', 'Name', 'Department', 'Salary'])
```

Schema keys can also provide the column names when no data columns are
supplied:

``` python
employee_schema = {
    'ID': {'type': int},
    'Name': {'type': str},
    'Department': {'type': str},
    'Salary': {'type': float, 'min': 0},
}

employees = QTable(schema=employee_schema)
```

### 2.7 Initialize with schema and constraints

``` python
employee_data = {
    'columns': ['ID', 'Name', 'Department', 'Salary'],
    'data': [
        [101, 'Alice', 'IT', 65000],
        [102, 'Bob', 'HR', 48000],
        [103, 'Carol', 'IT', 72000],
    ],
}

employee_schema = {
    'ID': {'type': int, 'min': 1},
    'Name': {'type': str, 'required': True, 'max_length': 80},
    'Department': {
        'type': str,
        'choices': ['IT', 'HR', 'Finance'],
    },
    'Salary': {'type': float, 'min': 0},
}

employees = QTable(
    employee_data,
    schema=employee_schema,
    primary_key='ID',
    unique=['Name'],
)
```

Schema types may be Python types (`int`, `float`, `str`, `bool`) or the
JSON-friendly names `'integer'`, `'number'`, `'string'`, and
`'boolean'`.

Supported schema options include `type`, `required`, `nullable`,
`default`, `cast`, `strip`, `min`, `max`, `max_length`, `choices`, and
`validator`. A custom `cast` or `validator` is Python code and is not
serialized in `schema_dict()`.

### 2.8 Composite primary key and unique constraints

A composite key is supplied as a list of column names:

``` python
assignment_data = {
    'columns': ['EmployeeID', 'Project', 'Hours'],
    'data': [
        [101, 'ERP', 12],
        [101, 'CRM', 8],
        [102, 'ERP', 10],
    ],
}

assignments = QTable(
    assignment_data,
    primary_key=['EmployeeID', 'Project'],
)
```

`unique` accepts a single column, a list of individually unique columns,
or a list of composite column groups:

``` python
employees = QTable(
    employee_data,
    primary_key='ID',
    unique=['Name', ['Department', 'Name']],
)
```

### 2.9 Restore a previously serialized table

``` python
saved = employees.to_dict(full=True)
restored = QTable(saved)
```

`full=True` includes the JSON-friendly schema, primary key, and
unique-key definitions.

### 2.10 Initialization options

``` python
employees = QTable(
    employee_data,
    primary_key='ID',
    name='Employees',
    validate=True,
    case_sensitive=False,
    deep=False,
)
```

  -----------------------------------------------------------------------
  Argument                            Purpose
  ----------------------------------- -----------------------------------
  `data`                              Input data in one of the supported
                                      formats

  `columns`                           Select/reorder columns during
                                      initialization

  `schema`                            Column validation and coercion
                                      rules

  `primary_key`                       One column or a composite primary
                                      key

  `unique`                            Additional unique constraints

  `name`                              Table name used in representations
                                      and error messages

  `validate`                          Validate schema and keys during
                                      initialization

  `case_sensitive`                    Controls value comparisons in
                                      `assert_*` checks

  `deep`                              Deep-copy cell values when `True`;
                                      default `False` shares cell objects
  -----------------------------------------------------------------------

Column names are matched case-insensitively when selecting source
columns. `case_sensitive` applies to value comparisons in the assertion
methods; it does not change the general column-name matching policy.

------------------------------------------------------------------------

## 3. Basic table information

### 3.1 `columns`

Returns a list of column names:

``` python
columns = employees.columns
# ['ID', 'Name', 'Department', 'Salary', 'Active']
```

### 3.2 Row data

Use `raw()` or `to_dict()` to export row data. `raw()` copies row
lists, and `to_dict()` returns a detached qtable-compatible payload:

``` python
rows = employees.raw()
payload = employees.to_dict()
```

Changing the exported row structure does not change the table:

``` python
rows[0][1] = 'Changed'
# employees remains unchanged
```

### 3.3 `shape`, `nrows`, and `ncols`

``` python
shape = employees.shape
row_count = employees.nrows
column_count = employees.ncols

# shape: (5, 5)
# row_count: 5
# column_count: 5
```

### 3.4 `len(table)`

Returns the number of rows:

``` python
count = len(employees)
```

### 3.5 Iteration

Iteration yields column-aware row accessors:

``` python
for employee in employees:
    print(employee['Name'], employee['Salary'])
```

Iteration includes raw rows; it does not apply the blank-row or
repeated-header filtering used by the default `select()` call.

### 3.6 String representation

``` python
print(employees)
print(repr(employees))
```

`str(table)` displays its qtable-compatible dictionary representation.
`repr(table)` displays the table name and shape.

------------------------------------------------------------------------

## 4. Reading rows and columns

### 4.1 `row(index)`

Returns one row as a list. The index follows normal Python list
indexing.

``` python
first_row = employees.row(0)
# [101, 'Alice', 'IT', 65000, True]
```

### 4.2 `column(name)`

Returns all values in a column:

``` python
names = employees.column('Name')
salaries = employees.column('Salary')
```

Column lookup through `column()` is case-insensitive; the stored column
name may differ from the name used for lookup.

### 4.3 `find(**criteria)`

Returns the first matching row dictionary, or `None`:

``` python
employee = employees.find(Name='Carol')
it_employee = employees.find(Department='IT')
missing = employees.find(Name='Nobody')
```

Criteria use exact equality and are combined with AND.

### 4.4 Square-Bracket Access

`QTable` supports square-bracket notation (`[]`) for convenient access to rows and columns.

Three forms of access are supported:

| Syntax | Description | Returns        |
|---|---|----------------|
| `table['Name']` | Retrieve a column by name | QList of values |
| `table[0]` | Retrieve a row by index | List of values |
| `table[['Name', 'Salary']]` | Select multiple columns | List of row accessors |
| `table[('ID', 'Department')]` | Select multiple columns using a tuple | List of row accessors |

**Examples:**

```python
# Retrieve a column
names = employees['Name']
# QList(['Alice', 'Bob', 'Carol']) (QList is list-like)
# same as: employees.column('Name')

# Retrieve a row by index (zero-based)
first_employee = employees[0]
# [101, 'Alice', 'IT', 65000, True]

# Select multiple columns
summary = employees[['Name', 'Salary']]
# same as: employees.select(['Name','Salary'])

# Tuple notation is also supported
departments = employees[('ID', 'Department')]
```
------------------------------------------------------------------------

## 5. Selecting and filtering records

### 5.1 `select()`

`select()` is the main row-reading method. It returns a list of
dictionaries.

``` python
all_employees = employees.select()
```

Select only specific columns:

``` python
names_and_salaries = employees.select(['Name', 'Salary'])
```

Filter with equality criteria:

``` python
it_employees = employees.select(
    ['ID', 'Name', 'Salary'],
    Department='IT',
)
```

Multiple criteria are combined with AND:

``` python
active_hr = employees.select(
    ['Name', 'Salary'],
    Department='HR',
    Active=True,
)
```

Filter with a predicate:

``` python
high_earners = employees.select(
    ['Name', 'Department', 'Salary'],
    where=lambda row: row['Salary'] >= 60000,
)
```

The `where` predicate receives the **full row dictionary**, even when
`cols` requests only a subset of columns.

Combine equality criteria and a predicate:

``` python
it_high_earners = employees.select(
    ['Name', 'Salary'],
    Department='IT',
    where=lambda row: row['Salary'] >= 70000,
)
```

### 5.2 `select()` options

``` python
records = employees.select(
    cols=['Name', 'Department'],
    skip_blank=True,
    skip_header=True,
    strip=True,
)
```

  ------------------------------------------------------------------------
  Option                                     Default Behavior
  --------------------- ---------------------------- ---------------------
  `cols`                                 All columns Columns to return, in
                                                     the requested order

  `where`                                     `None` Predicate called with
                                                     each full row
                                                     dictionary

  `skip_blank`                                `True` Skip rows whose
                                                     selected values are
                                                     all blank

  `skip_header`                               `True` Skip repeated header
                                                     rows

  `strip`                                     `True` Strip
                                                     leading/trailing
                                                     whitespace from
                                                     string values

  `**criteria`                                   --- Exact equality
                                                     filters, combined
                                                     with AND
  ------------------------------------------------------------------------

For example, if a pasted input grid contains spare blank rows and a
repeated header row, the default `select()` behavior omits them.

Use `skip_blank=False`, `skip_header=False`, or `strip=False` when raw
input rows must be retained.

------------------------------------------------------------------------

## 6. Converting rows into dictionaries and grouped results

### 6.1 `to_map(key, value, unique=True)`

Builds a dictionary from table columns. Multiple key or value columns
are represented as tuples.

``` python
department_by_id = employees.to_map('ID', 'Department')
# {101: 'IT', 102: 'HR', ...}

salary_by_name = employees.to_map('Name', 'Salary')
```

Multiple key and value columns:

``` python
employee_lookup = employees.to_map(
    key=['Department', 'Name'],
    value=['ID', 'Salary'],
)
# {('IT', 'Alice'): (101, 65000), ...}
```

A blank key raises `ValueError`. With `unique=True`, duplicate keys
raise `ValueError`. Set `unique=False` to allow later rows to overwrite
earlier values:

``` python
salary_by_department = employees.to_map(
    'Department',
    'Salary',
    unique=False,
)
```

### 6.2 `sum_by(key, value)`

Sums a numeric column for each key:

``` python
salary_by_department = employees.sum_by(
    key='Department',
    value='Salary',
)
# {'IT': 137000, 'HR': 100000, 'Finance': 58000}
```

Multiple grouping columns produce tuple keys:

``` python
assignment_data = {
    'columns': ['Period', 'Product', 'Demand'],
    'data': [
        ['Jan', 'A', 100],
        ['Jan', 'B', 80],
        ['Feb', 'A', 120],
        ['Feb', 'B', 90],
        ['Jan', 'A', 30],
    ],
}

demand = QTable(assignment_data)

totals = demand.sum_by(
    key=['Period', 'Product'],
    value='Demand',
)
# {('Jan', 'A'): 130, ('Jan', 'B'): 80, ...}
```

Blank keys raise `ValueError`; blank values contribute zero.

------------------------------------------------------------------------

## 7. Primary-key lookup

### `get(key)`

`get()` requires a primary key to have been defined when the table was
created.

Single-column primary key:

``` python
employee = employees.get(103)
# {'ID': 103, 'Name': 'Carol', ...}
```

If no matching record exists, it returns `None`.

Composite primary key:

``` python
assignment_data = {
    'columns': ['EmployeeID', 'Project', 'Hours'],
    'data': [
        [101, 'ERP', 12],
        [101, 'CRM', 8],
        [102, 'ERP', 10],
    ],
}

assignments = QTable(
    assignment_data,
    primary_key=['EmployeeID', 'Project'],
)

assignment = assignments.get([101, 'CRM'])
```

For a composite key, pass a list or tuple with one value per primary-key
column.

------------------------------------------------------------------------

## 8. Exporting and serializing

### 8.1 `to_dict(full=False)`

Returns a detached qtable-compatible dictionary:

``` python
payload = employees.to_dict()
```

The basic result has this shape:

``` python
{
    'columns': ['ID', 'Name', 'Department', 'Salary', 'Active'],
    'data': [
        [101, 'Alice', 'IT', 65000, True],
        # ...
    ],
}
```

Include schema and key metadata:

``` python
full_payload = employees.to_dict(full=True)
```

The full representation includes `schema`, `primary_key`, and `unique`.
Custom `cast` and `validator` callables are not serialized.

### 8.2 `schema_dict()`

Returns JSON-friendly schema metadata:

``` python
schema = employees.schema_dict()
```

Python types are represented by labels such as `'integer'`, `'number'`,
`'string'`, and `'boolean'`. `cast` and `validator` entries are omitted.

### 8.3 `payload(value)`, `from_kv(mapping)` and `to_kv()`

Declare a table with `qtable` and construct `QTable` inside the calculator.
The editor normalizes column dictionaries, row dictionaries, row lists,
table payloads, and trusted DataFrame or QTable defaults. Unnamed columns
are numbered from zero. JSON is decoded before normalization. Missing
defaults yield an empty editor; invalid shapes raise an error.

```python
def totals(rows: qtable = [{'Amount': 10}, {'Amount': 20}]):
    table = QTable(rows)
    return sum(table.column('Amount'))

payload = QTable.payload({'Amount': [10, 20]})
```

Use `qkv` for a mapping. The calculator receives a dictionary, not a table.
Convert explicitly when table operations or key/value output are needed:

```python
def properties(values: qkv = {'Density': 7850}):
    table = QTable.from_kv(values)
    assert table.to_kv() == values
    return table
```

### 8.4 `to_qdf()`

Returns qCalc's restricted `qdf` facade, not a raw pandas DataFrame:

``` python
frame = employees.to_qdf()
```

Use this when a calculator needs the qdf interface. It is the intended
conversion for user calculators.

### 8.5 `to_df()`

Returns a pandas DataFrame:

``` python
df = employees.to_df()
```

This method is intended for trusted built-in calculators. User
calculators should use `to_qdf()` instead. The returned DataFrame is
new, but its cells refer to the table's cell objects; do not mutate
mutable cell objects through the DataFrame.

------------------------------------------------------------------------

## 9. Schema validation and coercion

### 9.1 `validate(raise_exception=False)`

Validates table structure, schema, and primary/unique keys.

``` python
result = employees.validate()

if not result['valid']:
    errors = result['errors']
```

Raise an exception instead of returning an error result:

``` python
employees.validate(raise_exception=True)
```

Validation prepares and coerces values according to the schema, removes
fully blank rows, and checks primary/unique key constraints. When
`raise_exception=True`, validation raises `ValueError` with joined error
messages instead of returning an error dictionary.

### 9.2 Schema example

``` python
employee_data = {
    'columns': ['ID', 'Name', 'Department', 'Salary'],
    'data': [
        ['101', ' Alice ', 'IT', '65000'],
        ['102', 'Bob', 'HR', '48000'],
    ],
}

employee_schema = {
    'ID': {'type': int, 'min': 1},
    'Name': {'type': str, 'required': True, 'max_length': 80},
    'Department': {
        'type': str,
        'choices': ['IT', 'HR', 'Finance'],
    },
    'Salary': {'type': float, 'min': 0},
}

employees = QTable(
    employee_data,
    schema=employee_schema,
    primary_key='ID',
)
```

The default validation coerces compatible values, strips strings by
default for string fields, checks required values and configured limits,
and checks key uniqueness.

### 9.3 `optional(value, **kwargs)`

Use `QTable.optional()` for an optional table input. It returns `None`
when the input is `None` or when the resulting table has no selectable
rows. Otherwise, it returns a validated table.

``` python
optional_table = QTable.optional(
    user_input,
    name='Optional Employees',
    primary_key='ID',
)
```

This is useful when a calculator accepts an optional detail table.

------------------------------------------------------------------------

## 10. Column and value assertions

The assertion methods are useful when calculator inputs represent
related tables, domains, or matrices. Column-name matching is
case-insensitive. Value comparisons use the table's `case_sensitive`
setting.

### 10.1 `assert_columns(required_cols, optional_cols=None, ...)`

Checks required headers and returns a mapping from expected names to
resolved names. It may rename headers in-place to canonical names.

``` python
payload = {
    'columns': ['employee id', 'employee name', 'department'],
    'data': [
        [101, 'Alice', 'IT'],
        [102, 'Bob', 'HR'],
    ],
}

table = QTable(payload)

resolved = table.assert_columns(
    required_cols=['Employee ID', 'Employee Name'],
    optional_cols=['Department', 'Salary'],
)
```

Use `required_col_uoms` when unitized column headers are intentionally
supported:

``` python
payload = {
    'columns': ['Flow | m3/hr', 'Pressure | bar'],
    'data': [[120, 2.5], [150, 2.8]],
}

process = QTable(payload)

resolved = process.assert_columns(
    required_cols=['Flow', 'Pressure'],
    required_col_uoms={
        'Flow': 'm3/hr',
        'Pressure': 'bar',
    },
)
```

When a header contains a unit, the corresponding base column must be
configured in `required_col_uoms`, and the header unit must be
compatible with the expected unit.

`columns_can_grow` and strict-input behavior are relevant to qCalc's
Strict Table Input preference. When strict mode is enabled,
`columns_can_grow=False` rejects unexpected columns.

### 10.2 `assert_unique(column_name, ignore_blank=True)`

Checks that values in one column are unique and returns the first-seen
canonical values.

``` python
project_data = {
    'columns': ['Project', 'Budget'],
    'data': [
        ['ERP', 100000],
        ['CRM', 50000],
        ['WMS', 75000],
    ],
}

projects = QTable(project_data)

project_names = projects.assert_unique('Project')
```

By default, blank values are ignored (`ignore_blank=True`). Pass
`ignore_blank=False` to include blank values in the uniqueness check:

``` python
project_names = projects.assert_unique(
    'Project',
    ignore_blank=False,
)
```

### 10.3 Composite uniqueness: `assert_unique(['Left', 'Right'])`

Checks that each pair of values occurs at most once. Pairs with either
side blank are ignored by default. The return value is a list of tuples
of the canonical, stripped values.

``` python
route_data = {
    'columns': ['From', 'To', 'Cost'],
    'data': [
        ['Plant A', 'DC 1', 100],
        ['Plant A', 'DC 2', 120],
        ['Plant B', 'DC 1', 110],
        ['Plant B', 'DC 2', 90],
    ],
}

routes = QTable(route_data)

route_pairs = routes.assert_unique(['From', 'To'])
```

### 10.4 `assert_primary_key(columns=None)`

Validates that the configured primary key, or an explicitly supplied set
of columns, contains no blanks and has no duplicate values. A composite
key is a list of column names.

``` python
assignments = QTable(
    assignment_data,
    primary_key=['EmployeeID', 'Project'],
)

assignments.assert_primary_key()
```

Calling `assert_primary_key()` does not add or replace a primary-key
configuration; it validates the existing or supplied columns.

### 10.5 `assert_allowed_values(column_name, allowed, label=None)`

Checks that every nonblank value in a column belongs to an allowed set.

``` python
facility_data = {
    'columns': ['Location', 'Capacity'],
    'data': [
        ['Plant A', 1000],
        ['Plant B', 1500],
    ],
}

facilities = QTable(facility_data)

shipment_data = {
    'columns': ['Origin', 'Destination', 'Quantity'],
    'data': [
        ['Plant A', 'DC 1', 100],
        ['Plant B', 'DC 2', 150],
    ],
}

shipments = QTable(shipment_data)

shipments.assert_allowed_values(
    'Origin',
    facilities.column('Location'),
    label='valid plant locations',
)
```

When case-insensitive matching is used, matching cells are rewritten to
the spelling in `allowed`.

### 10.6 `assert_foreign_key(parent, child_col, parent_col)`

Checks that each nonblank child value exists in a parent table's column.
In tolerant (case-insensitive) mode, child values are rewritten to the
parent's spelling. The parent table is not changed.

``` python
department_data = {
    'columns': ['Department', 'Manager'],
    'data': [
        ['IT', 'Alice'],
        ['HR', 'Bob'],
        ['Finance', 'Carol'],
    ],
}

employee_data = {
    'columns': ['ID', 'Name', 'Department'],
    'data': [
        [101, 'David', 'it'],
        [102, 'Eva', 'HR'],
    ],
}

departments = QTable(department_data)
employees = QTable(employee_data)

employees.assert_foreign_key(
    parent=departments,
    child_col='Department',
    parent_col='Department',
)
```

### 10.7 `assert_complete_cross_join(...)`

Checks that a pair table contains every combination in the Cartesian
product of two supplied value lists, exactly once.

``` python
matrix_data = {
    'columns': ['Source', 'Destination', 'Cost'],
    'data': [
        ['Plant A', 'DC 1', 100],
        ['Plant A', 'DC 2', 120],
        ['Plant B', 'DC 1', 110],
        ['Plant B', 'DC 2', 90],
    ],
}

routes = QTable(matrix_data)

routes.assert_complete_cross_join(
    left_col='Source',
    right_col='Destination',
    left_values=['Plant A', 'Plant B'],
    right_values=['DC 1', 'DC 2'],
)
```

The method first checks pair uniqueness, then verifies that every
required pair exists. In case-insensitive mode, matched cells are
rewritten to the spelling in the supplied value lists.

### 10.8 `assert_columns_match_domain(...)`

Useful for matrix tables where dynamic column names must match values in
a master table. Reserved columns are excluded from the domain
comparison.

``` python
facility_data = {
    'columns': ['Location'],
    'data': [
        ['Plant A'],
        ['Plant B'],
    ],
}

cost_matrix_data = {
    'columns': ['Location', 'plant a', 'Plant B'],
    'data': [
        ['DC 1', 100, 120],
        ['DC 2', 130, 110],
    ],
}

facilities = QTable(facility_data)
cost_matrix = QTable(cost_matrix_data)

result = cost_matrix.assert_columns_match_domain(
    master=facilities,
    master_value_col='Location',
    matrix_reserved_cols=['Location'],
)
```

The result contains: - `master_values`: canonical values from the master
column; - `renamed_columns`: any matrix column headers renamed to match
the master spelling.

By default, the method requires every master value to appear as a matrix
column and every non-reserved matrix column to exist in the master
domain. Set `require_master_in_matrix=False` or
`require_matrix_in_master=False` to relax either direction.

------------------------------------------------------------------------

## 11. Column titles and units

QTable provides helpers for column titles that include a unit-of-measure
suffix. The separator is qCalc's configured `qconst.TBL_UOM_SEP`.

### 11.1 `split_column_title_uom(column_name)`

``` python
base, uom = QTable.split_column_title_uom('Flow | m3/hr')
# base: 'Flow'
# uom: 'm3/hr'
```

If there is no unit separator, the unit is `None`:

``` python
base, uom = QTable.split_column_title_uom('Employee')
# base: 'Employee'
# uom: None
```

### 11.2 `join_column_title_uom(base_name, uom)`

``` python
title = QTable.join_column_title_uom('Flow', 'm3/hr')
# 'Flow | m3/hr' (using the configured qCalc separator)
```

An empty unit returns the base name without a suffix:

``` python
title = QTable.join_column_title_uom('Employee', '')
```

### 11.3 `base_name(column_name)`

Returns the base title without its unit suffix:

``` python
name = QTable.base_name('Flow | m3/hr')
# 'Flow'
```

### 11.4 Unit-aware cells and column metadata

When a column title contains a unit suffix, unit-bearing values are
interpreted as `Qty` objects. Column lookup and formula variables can use
either the base name or the full unitized title.

``` python
inventory = QTable({
    'columns': ['Material', 'Weight | kg', 'Price | USD/kg'],
    'data': [
        ['A', 10, 2.5],
        ['B', 20, 3.0],
    ],
})

inventory['Weight']       # QList of Qty(10, 'kg'), Qty(20, 'kg')
inventory[0, 'Weight']    # Qty(10, 'kg')
inventory.col_info('Weight')
# ColumnInfo(name='Weight | kg', base='Weight', uom='kg', index=1)
```

Set `to_uom` to present values from one or more columns in target units.
It accepts a column-name dictionary or a unit list/tuple aligned with
column positions. Dict keys may be base names or full headers.

``` python
inventory.to_uom = {'Weight': 'lb', 'Price': 'USD/lb'}

inventory[0, 'Weight'].to('lb')  # or inventory[0, 'Weight'] after conversion
```

Setting `to_uom` updates unit-aware reads, formula references, and column
normalization. It converts affected `Qty` values for subsequent
interpreted access and may convert the stored values in those columns.

Use `raw()` to obtain the original, unconverted values:

``` python
inventory.raw(0, 'Weight')
inventory.raw()
```

When constructing `assert_columns()`, `required_col_uoms` validates unit
compatibility:

``` python
inventory.assert_columns(
    ['Material', 'Weight', 'Price'],
    required_col_uoms={
        'Weight': 'kg',
        'Price': 'USD/kg',
    },
)
```

------------------------------------------------------------------------

## 12. Formatting and normalizing quantity columns

### `formatted(formatter=None, proper_case=True)`

Updates the table in place. Eligible quantity columns are converted to
scalar values and their units are moved into the column titles.

A column is converted only when every nonblank cell is a `Qty` or a
parseable quantity string and all its values share one unit. Blank cells
are retained. Other columns pass through unchanged.

``` python
from qc_qty import Qty

quantity_data = {
    'columns': ['Material', 'Length', 'Weight'],
    'data': [
        ['Pipe A', Qty(2.5, 'm'), Qty(10, 'kg')],
        ['Pipe B', Qty(3.0, 'm'), Qty(12, 'kg')],
        ['Pipe C', None, Qty(8, 'kg')],
    ],
}

materials = QTable(quantity_data)

materials.formatted()
```

The resulting headers include the units (for example, `Length | m` and
`Weight | kg`), and the quantity cells become scalar values.

Quantity strings are also recognized:

``` python
quantity_data = {
    'columns': ['Item', 'Length'],
    'data': [
        ['Pipe A', '2.5 m'],
        ['Pipe B', '3 m'],
    ],
}

materials = QTable(quantity_data)
materials.formatted()
```

Supply a formatter to produce display-oriented values:

``` python
materials.formatted(
    formatter=lambda value, **kwargs: f'{value:g}'
)
```

For converted quantity values, the formatter receives `unit_hint=<unit>`
and `val_only=True`. For other nonblank cells, it receives the value as
its only positional argument.

`formatted()` mutates the table and does not preserve the original
schema or key definitions because column names and value types may change.

------------------------------------------------------------------------

## 13. Calculated columns, formulas, and aggregation

### 13.1 `cref()` and unit-aware formulas

Use `cref('Column')` to pass an interpreted table column into a formula.
The resolved value is unit-aware and uses `to_uom` when a target unit has
been configured.

``` python
from qcore import cref

cost = inventory.formula(
    'weight * price',
    weight=cref('Weight'),
    price=cref('Price'),
)

inventory.add_column('Inventory Cost | USD', cost)
```

Formula expressions support column references via `cref()`, lists or
tuples for row-wise constants, constant values, and callable functions.
By default, a formula returns `None` for a row when a referenced column
is blank. Set `skip_blank=False` to evaluate blank cells instead.

``` python
adjusted = inventory.formula(
    'weight * 1.10',
    weight=cref('Weight'),
)
```

Use a callable for row access or more complex Python logic:

``` python
costs = inventory.formula(
    lambda row: row['Weight'] * row['Price']
)
```

Callable formulas receive a column-aware row accessor. Positional and
keyword arguments are also supported.

### 13.2 `add_column()` and `modify_column()`

`add_column()` accepts a formula, callable, or iterable of exactly
`nrows` values. `position` controls insertion location.

``` python
inventory.add_column(
    'Cost | USD',
    'weight * price',
    weight=cref('Weight'),
    price=cref('Price'),
)

inventory.add_column(
    'Stock',
    lambda row: row['Weight'].to('kg').val,
)
```

`modify_column()` replaces an existing column in place and preserves its
position:

``` python
inventory.modify_column(
    'Cost',
    lambda row: row['Weight'] * row['Price'],
)
```

Both methods use `skip_blank=True` by default. Callable arguments can be
constants or lists/tuples with one value per row.

### 13.3 `modify_row()`

`modify_row(index, expression, ...)` replaces one row. Formula expressions
receive `value` for the current cell; callables receive the current cell
as their first argument.

``` python
inventory.modify_row(0, lambda value: value * 2)
inventory.modify_row(0, 'value + 1')
```

### 13.4 `total()` and `aggr()`

`total()` sums one or more interpreted columns. Unit-aware columns return
a `Qty` sum.

``` python
inventory.total('Weight')
inventory.total(['Weight', 'Cost'])
inventory.total()
```

`aggr()` selects an aggregation method explicitly:

``` python
inventory.aggr('Weight', 'sum')
inventory.aggr(['Weight', 'Cost'], 'sum')
```

Pass `group_by` to calculate an aggregate for each group. One grouping
column produces scalar keys; multiple grouping columns produce tuple keys.
For multiple value columns, grouped results contain a dictionary of
aggregated values.

``` python
totals = inventory.aggr(
    'Weight',
    func='sum',
    group_by='Material',
)

period_totals = inventory.aggr(
    ['Weight', 'Cost'],
    func='sum',
    group_by=['Period', 'Material'],
)
```

Blank grouping keys raise `ValueError`. Blank value cells are handled by
the selected `QList` aggregation method. `sum_by()` remains available as
the sum-specific convenience wrapper:

``` python
inventory.sum_by('Material', 'Weight')
```

### 13.5 `transpose()`, `copy()`, and assignment

`transpose(max_rows=10)` converts rows into columns using the first column
as the transposed header.

``` python
transposed = inventory.transpose(max_rows=inventory.nrows)
```

`copy(deep=False)` returns an independent table structure. Mutable cell
objects are shared unless `deep=True`.

`[]` also supports assignment:

``` python
inventory['Weight'] = [11, 22]
inventory[0] = ['C', Qty(12, 'kg'), Qty(3, 'USD/kg')]
inventory[0, 'Weight'] = Qty(12, 'kg')
```

Column assignment requires exactly `nrows` values, and row assignment
requires exactly `ncols` values.

### 13.6 `chart()`

Create a chart directly from table columns:

``` python
chart = inventory.chart(
    chart_type='bars',
    x='Material',
    y=['Weight'],
    chart_title='Inventory Weight',
)
```

Supported chart types include `lines`, `bars`, `hbars`, `stack`, `pie`,
`scatter`, `pareto`, and `histo`. `y` may be a column name or a list of
columns. `Qty` and datetime values are converted to chart scalar values.

------------------------------------------------------------------------

## 14. Practical qCalc author patterns

### 14.1 Accept a table input and validate it

``` python
def calculate_payroll(employee_input):
    employees = QTable(
        employee_input,
        name='Employees',
        schema={
            'ID': {'type': int, 'min': 1},
            'Name': {'type': str},
            'Department': {'type': str},
            'Salary': {'type': float, 'min': 0},
        },
        primary_key='ID',
    )

    return employees.sum_by('Department', 'Salary')
```

The caller can pass qtable data directly:

``` python
employee_input = {
    'columns': ['ID', 'Name', 'Department', 'Salary'],
    'data': [
        [101, 'Alice', 'IT', 65000],
        [102, 'Bob', 'HR', 48000],
        [103, 'Carol', 'IT', 72000],
    ],
}

result = calculate_payroll(employee_input)
```

### 14.2 Handle an optional detail table

``` python
def calculate_project_cost(project_input, detail_input=None):
    projects = QTable(project_input, primary_key='ProjectID')

    details = QTable.optional(
        detail_input,
        name='Project Details',
    )

    if details is None:
        return projects

    details.assert_foreign_key(
        parent=projects,
        child_col='ProjectID',
        parent_col='ProjectID',
    )

    return details
```

### 14.3 Use master and transaction tables together

``` python
project_data = {
    'columns': ['ProjectID', 'Project'],
    'data': [
        [1, 'ERP'],
        [2, 'CRM'],
    ],
}

expense_data = {
    'columns': ['ProjectID', 'Category', 'Amount'],
    'data': [
        [1, 'Software', 12000],
        [1, 'Consulting', 8000],
        [2, 'Software', 5000],
    ],
}

projects = QTable(project_data, primary_key='ProjectID')
expenses = QTable(expense_data)

expenses.assert_foreign_key(
    parent=projects,
    child_col='ProjectID',
    parent_col='ProjectID',
)

totals = expenses.sum_by('ProjectID', 'Amount')
```

### 14.4 Return qtable data from a calculator

``` python
def department_summary(employee_input):
    employees = QTable(employee_input)

    totals = employees.sum_by('Department', 'Salary')

    result = {
        'columns': ['Department', 'Total Salary'],
        'data': [
            [department, total]
            for department, total in totals.items()
        ],
    }

    return result
```

Or return a QTable's detached qtable representation:

``` python
summary_table = QTable({
    'columns': ['Department', 'Total Salary'],
    'data': [
        ['IT', 137000],
        ['HR', 100000],
    ],
})

return summary_table.to_dict()
```

------------------------------------------------------------------------

## 15. Important behavior and author notes

1.  **Prefer qtable for calculator inputs and outputs.** Its explicit
    `columns` and `data` make the row structure unambiguous.
2.  **Column order matters.** Each row's values correspond positionally
    to the `columns` list.
3.  **Column names are normalized at initialization.** Leading and
    trailing spaces are stripped.
4.  **Column matching is case-insensitive in initialization projections
    and `assert_columns()`.** The assertion methods may rename headers
    to canonical names.
5.  **Value comparison sensitivity is separate.** `case_sensitive`
    controls value comparisons in assertion methods.
6.  **`select()` filters by exact equality.** Multiple criteria are
    combined with AND; use `where` for more complex conditions.
7.  **`select()` skips fully blank rows and repeated header rows by
    default.** Turn off those options when raw rows are needed.
8.  **`get()` requires a primary key.** Use `find()` for a first-match
    lookup without a primary key.
9.  **Blank aggregation keys are rejected.** Blank values in `sum_by()`
    contribute zero.
10. **`to_dict()` returns detached data.** It is suitable for returning
    or serializing a qtable payload.
11. **Use `raw()` or `to_dict()` for detached row data.** Neither export
    changes the table's internal rows.
12. **`deep=True` copies input cell values.** With the default
    `deep=False`, the row structure becomes private, but cell objects
    may be shared with the input.
13. **Validation can change the table.** `validate()` coerces schema
    values and removes fully blank rows.
14. **Assertions can change headers or cell spelling.** In particular,
    `assert_columns()` may canonicalize headers and allowed-value /
    foreign-key methods may canonicalize values when case is ignored.
15. **`to_df()` is for trusted built-in calculators.** User calculators
    should use the restricted `to_qdf()` facade.
16. **`formatted()` mutates the table.** It does not preserve schema
    or key constraints.

------------------------------------------------------------------------

## 16. Public API quick reference

  ------------------------------------------------------------------------
  API                                  Purpose
  ------------------------------------ -----------------------------------
  `QTable(data, ...)`                  Construct a table from qtable, row
                                       dictionaries, row lists, column
                                       dictionaries, DataFrame, or empty
                                       input

  `QTable.optional(value, ...)`        Return `None` for missing/empty
                                       optional input; otherwise return a
                                       validated table

  `columns`                            Column names

  `raw()`                              Export copied rows or one raw column

  `shape`                              `(nrows, ncols)`

  `nrows`, `ncols`                     Row and column counts

  `len(table)`                         Row count

  `row(index)`                         Row as a list

  `column(name)`                       Column values

  `select(...)`                        Filter and project rows as
                                       dictionaries

  `find(**criteria)`                   First matching raw record or `None`

  `get(key)`                           Primary-key lookup

  `to_map(key, value)`                 Build a dictionary from columns

  `sum_by(key, value)`                 Group and sum a value column

  `to_dict(full=False)`                Export qtable data, optionally with
                                       metadata

  `schema_dict()`                      JSON-friendly schema metadata

  `validate(...)`                      Validate structure, schema, and
                                       keys

  `assert_columns(...)`                Validate and resolve headers

  `assert_unique(...)`                 Validate unique values in one
                                       column or a composite group

  `assert_primary_key(...)`            Validate configured or supplied
                                       primary-key columns

  `assert_allowed_values(...)`         Validate values against an allowed
                                       set

  `assert_foreign_key(...)`            Validate child values against a
                                       parent table

  `assert_complete_cross_join(...)`    Validate a complete Cartesian pair
                                       grid

  `assert_columns_match_domain(...)`   Validate matrix columns against a
                                       master domain

  `split_column_title_uom(...)`        Split a column title and unit

  `join_column_title_uom(...)`         Join a column title and unit

  `base_name(...)`                     Get the base column title

  `proper_name(...)`                   Format a base title and unit

  `col_info(...)`                      Read resolved name, base, unit,
                                       schema, and index metadata

  `to_uom`                             Dict/list/tuple target units

  `cref(...)`                          Create a formula column reference

  `formula(...)`                       Evaluate an expression or callable
                                       for each row

  `add_column(...)`                    Add a formula, callable, or iterable
                                       column

  `modify_column(...)`                 Replace a column using a formula,
                                       callable, or iterable

  `modify_row(...)`                    Replace one row using a formula or
                                       callable

  `total(...)`, `aggr(...)`            Sum or aggregate interpreted columns,
                                       optionally with `group_by`

  `copy(deep=False)`                   Copy table structure and optionally
                                       deep-copy cell objects

  `transpose(...)`                     Transpose rows into columns

  `chart(...)`                         Build a chart from table columns

  `formatted(...)`                     Normalize eligible Qty columns to
                                       scalar values and unitized headers

  `to_qdf()`                           Convert to restricted qdf facade

  `to_df()`                            Convert to pandas DataFrame
                                       (trusted built-ins)

  `from_kv(mapping)`, `to_kv()`        Convert between mappings and Key/Value rows

  `payload(value)`                     Normalize supported posted values
                                       into qtable payload

  `str(table)`, `repr(table)`,         String representation and
  iteration                            row-dictionary iteration
  ------------------------------------------------------------------------

------------------------------------------------------------------------

**Authoring principle:** Use `QTable` to make tabular input explicit,
validate it at the calculator boundary, use its selection and
aggregation methods for ordinary table work, and return qtable
dictionaries when a calculator needs to expose tabular results.
