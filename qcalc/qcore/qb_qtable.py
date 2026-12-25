# SPDX-License-Identifier: MIT
# Copyright (c) 2026
# Responsibility: Validate and manipulate tabular calculator data.
"""Small in-memory, unit-aware table model for qCalc.

QTable provides case-insensitive column access, unit-aware value handling,
and flexible data manipulation using ordinary Python lists and dictionaries
in qtable shape. qdf remains the separate, restricted pandas computation facade.
"""
from collections.abc import Mapping
from qutil import safe_eval, QThread
import qconst
import json
import ast
from copy import deepcopy
import pandas as pd
from .qd_data import is_blank
from .qb_df_proxy import _Df
from .qf_anno import KV_COLUMNS, is_table_payload, is_row_based, is_row_lists, is_column_based, is_empty_data
from .qc_units import UnitRegistry as ur
from .qc_qty import Qty
from .qb_qlist import QList
from .qb_table_helper import (
    ColID, cref, join_column_title_uom, split_column_title_uom,
    _trimmed, _fields, _unique_specs, _pack_key, _looks_like_alias,
    _RowAccessor, ColumnInfo, _CaseAwareMap, ColumnRef,
    _col_spec, _col_spec_check, _col_spec_type, _TYPE_LABELS
)
from .qd_datetime import QDateTime
import math
from .mod_qchart import QChart

__all__ = ['QTable', 'cref']


class QTable():
    """Small in-memory, unit-aware table model for qCalc.

    QTable provides case-insensitive column access, unit-aware value handling,
    and flexible data manipulation using ordinary Python lists and dictionaries
    in qtable shape. qdf remains the separate, restricted pandas computation facade.

    ``data`` can be a dictionary with ``'columns'`` and ``'data'`` entries, a
    list of row dictionaries, a column dictionary, or a list of row lists
    with ``columns`` supplied. A dictionary saved by ``to_dict(full=True)``
    also restores its column rules and key definitions. Use ``schema`` for
    column rules, and ``primary_key`` or ``unique`` for keys and uniqueness
    checks.

    Column names are matched case-insensitively. ``case_sensitive`` controls
    how *values* are compared by the ``assert_*`` checks.
    """

    def __init__(self, data=None, columns=None, schema=None, primary_key=None,
                 unique=None, name=None, validate=True, case_sensitive=False, deep=False):
        """Initialize a QTable instance with the given data, columns, schema, and constraints.

        ``deep=True`` deep-copies the input's cell values. The default ``deep=False``
        shares cell objects with the input (the row structure always becomes private);
        pass ``deep=True`` when the caller may mutate mutable cell objects afterward.

        Example (copy-paste in eva):
        x=QTable(demo_table())
        show(x)

        show(x.column('name'))
        show(x['name'])

        show(QTable(x.select(['name', 'Dob'])))
        show(x[['name', 'Dob']])

        More Examples:
            # 1. Create a table from a list of row dictionaries
            data = [
                {'Product': 'Laptop', 'Price': 850, 'Stock': 12},
                {'Product': 'Monitor', 'Price': 250, 'Stock': 20},
                {'Product': 'Keyboard', 'Price': 45, 'Stock': 50},
            ]
            qt = QTable(data)

            # 2. Create a table from a list of row lists with column names
            data = [
                ['Laptop', 850, 12],
                ['Monitor', 250, 20],
                ['Keyboard', 45, 50],
            ]
            qt = QTable(data, columns=['Product', 'Price', 'Stock'])

            # 3. Create a table from a column dictionary
            data = {
                'Product': ['Laptop', 'Monitor', 'Keyboard'],
                'Price': [850, 250, 45],
                'Stock': [12, 20, 50],
            }
            qt = QTable(data)

            # 4. Create a table from a pandas DataFrame
            import pandas as pd
            df = pd.DataFrame(data)
            qt = QTable(df)

            # 5. Create a table from a qtable dictionary
            data = {
                'columns': ['Product', 'Price', 'Stock'],
                'data': [
                    ['Laptop', 850, 12],
                    ['Monitor', 250, 20],
                    ['Keyboard', 45, 50],
                ],
            }
            qt = QTable(data)

            # 6. Select and reorder columns during initialization
            qt = QTable(data, columns=['Stock', 'Product'])

            # 7. Define a schema with column rules
            schema = {
                'Product': {'type': str, 'column_required': True},
                'Price': {'type': float, 'min': 0},
                'Stock': {'type': int, 'min': 0},
            }
            qt = QTable(data, schema=schema)

            # 8. Define a primary key
            qt = QTable(data, primary_key='Product')

            # 9. Define unique constraints (single or composite columns)
            qt = QTable(
                data,
                primary_key='Product',
                unique=['Product', ['Product', 'Stock']]
            )

            # 10. Restore a table from a full dictionary representation
            saved = qt.to_dict(full=True)
            restored = QTable(saved)

            # 11. Create an empty table with predefined columns
            qt = QTable(columns=['Product', 'Price', 'Stock'])

            # 12. Control case sensitivity of value comparisons
            qt = QTable(data, case_sensitive=False)

            # 13. Control copying of mutable cell values
            qt = QTable(data, deep=True)

            # 14. Skip schema and constraint validation (structure is still checked)
            qt = QTable(data, validate=False)

            # 15. Access table data
            print(qt.columns)
            print(qt.data)
            print(qt.to_dict())
        """
        self._base_column_index = None
        self._data = []
        self._columns = []
        self._to_uom: dict | list | tuple = {}

        _missing_cols = []  # local

        if is_table_payload(data):
            schema = data.get('schema') if schema is None else schema
            primary_key = data.get('primary_key') if primary_key is None else primary_key
            unique = data.get('unique') if unique is None else unique

            # | If the data is a dictionary, it should represent a qtable with 'columns' and 'data' keys.
            # | The dictionary should have 'columns' and 'data' keys, and may optionally include 'schema', 'primary_key', and 'unique'.
            # | If columns are supplied, select and reorder the corresponding data.
            # | Example: {'columns': ['a', 'b'], 'data': [[1, 2], [3, 4]]}
            source_columns = data['columns']

            if columns is None:
                _columns = source_columns
                _data = data['data']
            else:
                indices = [self._find_in_columns(col, source_columns) for col in columns]
                _missing_cols = [
                    col for col, idx in zip(columns, indices) if idx is None
                ]
                if not _missing_cols:
                    _columns = [source_columns[i] for i in indices]
                    _data = [[row[i] for i in indices] for row in data['data']]

        elif isinstance(data, pd.DataFrame):
            # | If the data is a pandas DataFrame, ensure the specified columns (if any) exist and convert to a list of lists.
            # | If columns are not specified, use the DataFrame's columns.
            # | If columns are specified, match them case-insensitively and preserve the original DataFrame column names.
            # | astype(object) keeps each column's own type (an int column must not become float).
            if columns is None:
                _columns = list(data.columns)
                _data = data.astype(object).values.tolist()
            else:
                source_columns = list(data.columns)
                indices = [self._find_in_columns(col, source_columns) for col in columns]
                _missing_cols = [
                    col for col, idx in zip(columns, indices) if idx is None
                ]
                if not _missing_cols:
                    _columns = [source_columns[i] for i in indices]
                    _data = data[_columns].astype(object).values.tolist()

        # elif isinstance(data, (list, tuple)) and data and isinstance(data[0], dict):
        elif is_row_based(data):
            if not all(isinstance(row, Mapping) for row in data):
                raise TypeError('Expected a mapping for every table row')
            # | Convert a list of row dictionaries into a list of row lists.
            # | Infer columns from the union of keys across all rows when not supplied.
            # | Match dictionary keys case-insensitively when columns are specified.
            # | Example: [{'a': 1, 'b': 2}, {'a': 3}] with columns ['a', 'b'] becomes [[1, 2], [3, None]]
            if columns is None:
                _columns = list(dict.fromkeys(k for row in data for k in row))
                _data = [[row.get(col) for col in _columns] for row in data]
            else:
                source_columns = list(dict.fromkeys(k for row in data for k in row))
                indices = [self._find_in_columns(col, source_columns) for col in columns]
                _missing_cols = [
                    col for col, idx in zip(columns, indices) if idx is None
                ]
                if not _missing_cols:
                    _columns = [source_columns[i] for i in indices]
                    _data = []
                    for row in data:
                        row_keys = list(row.keys())
                        row_values = list(row.values())
                        row_indices = [
                            self._find_in_columns(col, row_keys) for col in _columns
                        ]
                        _data.append([
                            row_values[i] if i is not None else None
                            for i in row_indices
                        ])

        elif is_column_based(data):
            # | Convert a column dictionary into a list of row lists.
            # | Match column names case-insensitively when columns are specified.
            # | All selected columns must have equal lengths to avoid silently losing data.
            # | Example: {'a': [1, 3], 'b': [2, 4]} becomes [[1, 2], [3, 4]]
            if columns is None:
                _columns = list(data.keys())
                values = list(data.values())
            else:
                source_columns = list(data.keys())
                indices = [self._find_in_columns(col, source_columns) for col in columns]
                _missing_cols = [
                    col for col, idx in zip(columns, indices) if idx is None
                ]
                if not _missing_cols:
                    _columns = [source_columns[i] for i in indices]
                    values = [data[col] for col in _columns]

            if not _missing_cols:
                if not all(isinstance(col, (list, tuple)) for col in values):
                    raise TypeError('Expected a sequence for every table column')
                lengths = {len(col) for col in values}
                if len(lengths) > 1:
                    raise ValueError(
                        f"{name or 'table'}: all selected columns must have equal lengths"
                    )
                _data = list(zip(*values)) if values else []

        elif is_row_lists(data):
            # | Convert a list of row lists or tuples into a list of row lists.
            # | Shorter rows are padded with None; longer rows are rejected.
            # | If columns are supplied, their count must match the row width.
            # | Example: [[1, 2], [3]] with columns ['a', 'b'] becomes [[1, 2], [3, None]]
            if not all(isinstance(row, (list, tuple)) for row in data):
                raise TypeError('Expected a sequence for every table row')
            width = len(data[0])
            _columns = list(range(width)) if columns is None else list(columns)

            if len(_columns) != width:
                raise ValueError(
                    f"{name or 'table'}: number of columns ({len(_columns)}) "
                    f"does not match row width ({width})"
                )

            if any(len(row) > width for row in data):
                raise ValueError(
                    f"{name or 'table'}: row length cannot exceed the first row width ({width})"
                )

            _data = [
                list(row) + [None] * (width - len(row))
                for row in data
            ]

        elif is_empty_data(data):
            # | Empty input creates an empty table.
            # | Supplied columns or schema keys can still define its structure.
            _columns = list(columns) if columns is not None else []
            _data = []
        else:
            raise TypeError(
                f"{name or 'table'}: unsupported data type: {type(data).__name__}"
            )

        if _missing_cols:
            table_name = name or 'table'
            raise ValueError(
                f"{table_name}: column(s) not found in data: "
                f"{', '.join(map(str, _missing_cols))}"
            )

        # | If columns are integers (DataFrame/array without named columns), make them strings.
        if all(isinstance(x, int) for x in _columns):
            _columns = list(map(str, _columns))

        self.name = name or 'table'
        self.case_sensitive = bool(case_sensitive)
        self.schema = deepcopy(schema or {})
        self.primary_key = _trimmed(_fields(primary_key)) if primary_key is not None else []
        self.unique = [_trimmed(spec) for spec in _unique_specs(unique)]

        # | Header text is normalized at the door: a padded name like ' Opening Inventory '
        # | is stored in its stripped form, matching schema/assert_columns/join lookups.
        self._columns = _trimmed(_columns or self.schema.keys())

        # | deep=False shares cell objects with the input; _check_structure re-lists
        # | every row, so only cells are shared, never the row structure. QTable
        # | methods must replace cells wholesale and never mutate them in place.
        self._data = deepcopy(list(_data)) if deep else list(_data)
        self._rebuild_column_index()
        if validate:
            self.validate(raise_exception=True)
        else:
            self._check_structure()
        # _normalize_columns() handles conversion and inference.
        # _prepare() handles schema coercion and constraints.
        # validate() handles full-table validation.

    def _row_accessor(self, row, indexes=None) -> _RowAccessor:
        return _RowAccessor(self, row, indexes=indexes)

    @classmethod
    def optional(cls, value, **kwargs) -> 'QTable | None':
        """Build a validated table, or return None when the input is missing or has no rows.

        Use it for optional table inputs; ``kwargs`` are the usual ``QTable`` arguments.
        """
        if value is None:
            return None
        table = cls(value, validate=False, **kwargs)
        if not table.select():
            return None
        table.validate(raise_exception=True)
        return table

    def _check_structure(self) -> None:
        """Check the table's structure for consistency, including column names, row lengths, and key constraints."""
        if not all(isinstance(c, str) and c.strip() for c in self._columns):
            raise TypeError(f'{self.name}: column names must be non-empty strings')

        # Column names must be unique, ignoring case and surrounding whitespace.
        keys = [self._col_key(c) for c in self._columns]
        if len(keys) != len(set(keys)):
            raise ValueError(
                f'{self.name}: column names must be unique (case-insensitive)'
            )

        if not isinstance(self._data, list):
            raise TypeError(f'{self.name}: data must be a list')

        for i, row in enumerate(self._data):
            if not isinstance(row, (list, tuple)) or len(row) != len(self._columns):
                raise ValueError(
                    f'{self.name}: row {i + 1} must contain {len(self._columns)} values'
                )
            self._data[i] = list(row)

        self.primary_key = [
            self._columns[self._index(col)]
            for col in self.primary_key
        ]

        self.unique = [
            [self._columns[self._index(col)] for col in spec]
            for spec in self.unique
        ]

        for raw_col, raw_spec in self.schema.items():
            idx = self._find_index(raw_col)
            col = self._columns[idx] if idx is not None else raw_col
            _col_spec_check(_col_spec(raw_spec), self.name, col)

    @property
    def to_uom(self) -> dict | list | tuple:
        return self._to_uom

    @to_uom.setter
    def to_uom(self, value: dict | list | tuple | None) -> None:
        if value is None:
            value = {}
        if not isinstance(value, (dict, list, tuple)):
            raise TypeError('to_uom must be a dict, list, or tuple')
        self._to_uom = value
        for index in range(len(self._columns)):
            if self._to_uom_by_index(index):
                self._normalize_columns(index)

    def _to_uom_by_index(self, index: int) -> str | None:
        """Resolve target unit without triggering column metadata inference."""
        if isinstance(self.to_uom, (list, tuple)):
            return self.to_uom[index] if index < len(self.to_uom) else None

        if isinstance(self.to_uom, dict):
            key = self._col_key(self._columns[index])

            for col, uom in self.to_uom.items():
                if isinstance(col, str) and self._col_key(col) == key:
                    return uom

        return None

    def _comparison_value(self, value, col: ColID):
        """Normalize an external value for comparison with stored data."""
        idx = self._index(col)
        info = self._col_infos[idx]
        to_uom = self._to_uom_by_index(idx)
        return info.convert(value, to_uom)

    def _rebuild_column_index(self) -> None:
        """Build a case-insensitive index using column base names."""
        self._base_column_index = {}

        for i, name in enumerate(self._columns):
            key = self._col_key(name)
            if key in self._base_column_index:
                raise ValueError(
                    f'{self.name}: duplicate column base name: '
                    f'{self.base_name(name)}'
                )
            self._base_column_index[key] = i

        # Create metadata objects only when needed or when column count changes.
        if not hasattr(self, '_col_infos') or len(self._col_infos) != self.ncols:
            self._col_infos = [self._new_column_info(i) for i in range(self.ncols)]
        else:
            self._refresh_column_infos()

    def _col_key(self, name: str) -> str:
        return self.base_name(name).casefold()

    def _find_in_columns(self, name: str, available: list[str]) -> int | None:
        # | Match column names case-insensitively while preserving their original names.
        key = self._col_key(name)
        matches = [
            i for i, item in enumerate(available)
            if self._col_key(item) == key
        ]
        if len(matches) > 1:
            raise ValueError(f'Ambiguous column selection: {name}')
        return matches[0] if matches else None

    def _find_index(self, col: ColID) -> int | None:
        """Return the column index by base name, or None if not found."""
        if isinstance(col, int):
            return col if -self.ncols <= col < self.ncols else None
        return self._base_column_index.get(self._col_key(col))

    def _index(self, col: ColID) -> int:
        """Resolve a column by its case-insensitive base name."""
        idx = self._find_index(col)
        if idx is None:
            raise KeyError(f'{self.name}: unknown column name or invalid index: {col}')
        return idx

    @property
    def columns(self) -> list[str]:
        """Return the list of column names in the table."""
        return list(self._columns)

    def raw(self, index=None, col: None | ColID = None) -> list | None:
        """Return original, unconverted table data."""
        if index is None:
            return [row.copy() for row in self._data]

        if col is not None:
            return self._data[index][self._index(col)]

        if isinstance(index, str):
            idx = self._index(index)
            return [row[idx] for row in self._data]

        return self._data[index].copy()

    @property
    def shape(self) -> tuple[int, int]:
        """Return a tuple (nrows, ncols) representing the table's dimensions."""
        return len(self._data), len(self._columns)

    @property
    def nrows(self) -> int:
        """Return the number of rows in the table."""
        return len(self._data)

    @property
    def ncols(self) -> int:
        """Return the number of columns in the table."""
        return len(self._columns)

    def __len__(self) -> int:
        """Return the number of rows in the table."""
        return self.nrows

    def __iter__(self):
        """Iterate over interpreted rows as row accessors."""
        return iter(self.select(skip_blank=False, skip_header=False))

    def iter_rows(self):
        """Iterate over rows using column-aware access."""
        return (self._row_accessor(row) for row in self._data)

    def __str__(self):
        return str(self.to_dict())

    def __repr__(self):
        """Return a string representation of the table."""
        return f'QTable(name={self.name!r}, shape={self.shape})'

    def __getitem__(self, key):
        """Access table data using square-bracket notation.

        qt[0]           -> Row accessor
        qt['Price']     -> Column QList
        qt[0, 2]        -> Cell value
        qt[0, 'Price']  -> Cell value
        qt[['A', 'B']]  -> Selected rows with selected columns
        """

        if isinstance(key, str):
            return self.column(key)

        if type(key) is int:
            return self.row(key)

        if isinstance(key, tuple) and len(key) == 2:
            row, col = key

            if type(row) is int and type(col) is int:
                return self.row(row)[col]

            if type(row) is int and isinstance(col, str):
                return self.row(row)[col]

        if isinstance(key, (list, tuple)):
            indexes = [self._index(col) for col in key]

            return [
                self._row_accessor(row, indexes)
                for row in self._data
            ]

        raise TypeError(
            f'{self.name}: invalid index type: {type(key).__name__}'
        )

    def __setitem__(self, key, value):
        if isinstance(key, str):  # column assignment
            idx = self._index(key)

            if isinstance(value, (str, bytes)):
                raise TypeError('Expected an iterable of values, not a string')

            values = list(value)
            if len(values) != self.nrows:
                raise ValueError(
                    f'{self.name}: expected {self.nrows} values, got {len(values)}'
                )

            for row, val in zip(self._data, values):
                row[idx] = val

            self._normalize_columns(idx)
            return

        if type(key) is int:  # row assignment
            if isinstance(value, (str, bytes)):
                raise TypeError('Expected an iterable of values, not a string')

            values = list(value)
            if len(values) != self.ncols:
                raise ValueError(
                    f'{self.name}: expected {self.ncols} values, got {len(values)}'
                )

            self._data[key] = values
            self._normalize_columns()
            return

        if isinstance(key, tuple) and len(key) == 2:  # cell assignment
            row, col = key

            if type(row) is int:
                if type(col) is int:
                    idx = col
                elif isinstance(col, str):
                    idx = self._index(col)
                else:
                    raise TypeError('Column must be an integer index or name')

                self._data[row][idx] = value
                self._normalize_columns(idx)
                return

        raise TypeError(f'{self.name}: invalid assignment key: {key!r}')

    def to_dict(self, full=False) -> dict:
        """Return a detached qtable-compatible {columns, data} payload."""
        out = {
            'columns': self.columns,
            'data': deepcopy(self._data),
        }
        if full:
            out.update(
                schema=self.schema_dict(),
                primary_key=list(self.primary_key),
                unique=deepcopy(self.unique),
            )
        return out

    def schema_dict(self) -> dict:
        """Return JSON-friendly schema metadata for a frontend editor."""
        out = {}
        for col, raw in self.schema.items():
            spec = _col_spec(raw)
            typ = _col_spec_type(spec, self.name, col) or str
            spec['type'] = _TYPE_LABELS.get(typ, 'string')
            spec.setdefault('column_required', True)
            spec.setdefault('value_required', False)
            spec.pop('cast', None)
            spec.pop('validator', None)
            out[col] = spec
        return out

    def row(self, index) -> _RowAccessor:
        """Return the row at the given index as a row accessor."""
        return self._row_accessor(self._data[index])

    def column(self, col: ColID) -> QList:
        """Return a column by name or index as a QList."""
        idx = self._index(col)
        return QList.from_converted([row[idx] for row in self._data])

    def col_info(self, col: ColID) -> ColumnInfo:
        """Return the persistent metadata object for a column."""
        return self._col_infos[self._index(col)]

    def _column_info_values(self, index):
        """Resolve declared metadata values for a column."""
        actual = self._columns[index]
        base, uom = split_column_title_uom(actual)

        col_schema = next(
            (spec for col, spec in self.schema.items()
             if self._col_key(col) == self._col_key(actual)),
            {}
        )
        col_schema = _col_spec(col_schema)
        data_type = _col_spec_type(col_schema, self.name, actual)
        return actual, base, col_schema, data_type, uom

    def _new_column_info(self, index) -> ColumnInfo:
        """Create the ColumnInfo object for a column."""
        actual, base, schema, data_type, uom = self._column_info_values(index)

        return ColumnInfo(
            name=actual,
            base_name=base,
            col_schema=schema,
            data_type=data_type,
            uom=uom,
            index=index,
        )

    def _refresh_column_info(self, index) -> ColumnInfo:
        """Update an existing ColumnInfo object in place."""
        actual, base, schema, data_type, uom = self._column_info_values(index)
        info = self._col_infos[index]

        info.name = actual
        info.base_name = base
        info.col_schema = schema
        info.data_type = data_type
        info.uom = uom
        info.index = index

        return info

    def _refresh_column_infos(self) -> None:
        """Refresh all existing column metadata objects."""
        for index in range(self.ncols):
            self._refresh_column_info(index)

    def select(self, cols: None | ColID | list[ColID] = None, where=None, *,
               skip_blank: bool = True, skip_header: bool = True, **criteria) -> list[_RowAccessor]:
        """Return selected records with optional filtering and conversion.

        Args:
            cols: Columns to return, in the given order. Defaults to all columns.
            where: Optional callable or expression string. Expression variables
                follow formula() conventions and can reference columns using col().
                Callable predicates receive a column-aware row accessor.
            skip_blank: Skip rows where all selected values are blank.
            skip_header: Skip repeated header rows.
            **criteria: Equality conditions combined with AND. When where is
                an expression, keyword arguments referenced in it are expression
                variables; remaining arguments are equality criteria.
        """
        # Resolve column indexes once.
        if cols is None:
            cols = self._columns
            col_indexes = list(range(len(cols)))
        else:
            col_indexes = [self._index(col) for col in _fields(cols)]
            cols = [self._columns[i] for i in col_indexes]

        # Separate expression variables from filtering criteria.
        expr_results = None
        if isinstance(where, str):
            names = {
                node.id
                for node in ast.walk(ast.parse(where, mode='eval'))
                if isinstance(node, ast.Name)
            }

            expr_vars = {
                key: value
                for key, value in criteria.items()
                if key in names
            }

            criteria = {
                key: value
                for key, value in criteria.items()
                if key not in expr_vars
            }

            expr_results = self.formula(where, **expr_vars)
            where = None

        # Resolve remaining equality criteria once.
        checks = []
        for col, value in criteria.items():
            idx = self._index(col)
            expected = self._comparison_value(value, col)
            checks.append((idx, expected))

        def cell(value):
            return value.strip() if isinstance(value, str) else value

        result = []

        for i, row in enumerate(self._data):
            # Apply expression condition.
            if expr_results is not None and not expr_results[i]:
                continue

            # Apply equality criteria directly against the row.
            if any(row[idx] != expected for idx, expected in checks):
                continue
            # Check selected values without building a dictionary.
            values = [cell(row[idx]) for idx in col_indexes]

            if skip_blank and all(is_blank(v) for v in values):
                continue

            if skip_header and all(
                str(v).strip().casefold() == str(col).strip().casefold()
                for col, v in zip(cols, values)
            ):
                continue

            row_values = [cell(v) for v in row]
            # Only build a row accessor when the predicate is needed.
            if where is not None:
                if not where(self._row_accessor(row_values)):
                    continue

            # Build the result only for accepted rows.
            result.append(self._row_accessor(row_values, indexes=col_indexes))
        return result

    def to_map(self, key: ColID | list[ColID], value: ColID | list[ColID], unique=True) -> _CaseAwareMap:
        key_fields = [self._columns[self._index(c)] for c in _fields(key)]
        value_fields = [self._columns[self._index(c)] for c in _fields(value)]
        value_indexes = [self._index(c) for c in value_fields]

        out = []
        seen = set()

        for rec in self.select(key_fields + value_fields):
            self._check_key_filled(rec, key_fields)

            values = [rec[k] for k in key_fields]
            map_key = _pack_key(values)
            lookup_key = self._key(values)

            if unique and lookup_key in seen:
                raise ValueError(f'{self.name}: duplicate key: {map_key}')

            seen.add(lookup_key)
            map_value = (
                rec[value_fields[0]]
                if len(value_fields) == 1
                else self._row_accessor(rec._row, indexes=value_indexes)
            )
            out.append((map_key, map_value))

        return _CaseAwareMap(out, key_func=self._key)

    def _check_key_filled(self, rec, key_fields) -> None:
        """Raise when any key cell of a record is empty."""
        if any(is_blank(rec[c]) for c in key_fields):
            raise ValueError(f'{self.name}: blank key {key_fields} in row {rec}')

    def sum_by(self, key: ColID | list[ColID], value: ColID) -> dict:
        """Return ``{key: total}`` summing a column per key (SQL ``SUM ... GROUP BY``).

        Rows are read like ``select``; multiple key fields form tuple keys. A blank key
        raises ``ValueError``; blank values add nothing, as in SQL ``SUM``.

        Example:
            demand.sum_by(['Period', 'Product'], 'Demand')
        """
        return self.aggr(value, func='sum', group_by=key)

    def get(self, key) -> _RowAccessor | None:
        """Return the row matching the primary key, or None if not found."""
        if not self.primary_key:
            raise ValueError(f'{self.name}: no primary key is defined')

        wanted = _fields(key) if len(self.primary_key) > 1 else [key]
        if len(wanted) != len(self.primary_key):
            raise ValueError('Incorrect primary-key value')

        indexes = [self._index(col) for col in self.primary_key]
        wanted_key = self._key(wanted)

        for row in self._data:
            if self._key([row[i] for i in indexes]) == wanted_key:
                return self._row_accessor(row)

        return None

    def find(self, **criteria) -> _RowAccessor | None:
        """Return the first row matching the given raw-value criteria, or None."""
        checks = [
            (self._index(col), value)
            for col, value in criteria.items()
        ]
        for row in self._data:
            if all(row[idx] == value for idx, value in checks):
                return self._row_accessor(row)

        return None

    def _schema_columns(self) -> dict:
        """Resolve schema column names to actual table headers."""
        resolved = {}

        for col, raw in self.schema.items():
            spec = _col_spec(raw)
            idx = self._find_index(col)

            if idx is None:
                if spec.get('column_required', True):
                    raise ValueError(f'{self.name}: missing required column: {col}')
                continue

            resolved[col] = self._columns[idx]

        return resolved

    def _prepare(self, record, schema_columns=None) -> dict:
        """Coerce and check one record against the schema; return the prepared record."""
        if not isinstance(record, dict):
            raise TypeError('A row must be a dictionary')
        unknown = set(record) - set(self._columns)
        if unknown:
            raise KeyError(f'{self.name}: unknown column(s): {", ".join(map(str, unknown))}')
        rec = dict.fromkeys(self._columns)
        rec.update(record)
        schema_columns = schema_columns or {}

        for col, raw_spec in self.schema.items():
            actual_col = schema_columns.get(col)

            # Optional schema column not present in the table.
            if actual_col is None:
                continue

            spec = _col_spec(raw_spec)
            value = rec.get(actual_col)
            typ = _col_spec_type(spec, self.name, col)
            if is_blank(value):
                if 'default' in spec:
                    rec[actual_col] = deepcopy(spec['default'])
                    continue
                if spec.get('value_required', False):
                    raise ValueError(f'{self.name}: {col} cannot be blank')

                rec[actual_col] = '' if typ is str else None
                continue

            caster = spec.get('cast')
            try:
                if caster:
                    value = caster(value)
                value = self.col_info(actual_col).convert(value, data_type=typ)
            except Exception as exc:
                raise ValueError(f'{self.name}: invalid {col}: {value!r} ({exc})') from exc
            rec[actual_col] = value
            if spec.get('strip', typ is str) and isinstance(value, str):
                value = rec[actual_col] = value.strip()

            if 'min' in spec or 'max' in spec:
                actual = self._comparison_value(value, actual_col)

                if 'min' in spec:
                    minimum = self._comparison_value(spec['min'], actual_col)
                    if actual < minimum:
                        raise ValueError(
                            f'{self.name}: {col} must be at least {spec["min"]}'
                        )

                if 'max' in spec:
                    maximum = self._comparison_value(spec['max'], actual_col)
                    if actual > maximum:
                        raise ValueError(
                            f'{self.name}: {col} must be at most {spec["max"]}'
                        )
            if 'max_length' in spec and len(value) > spec['max_length']:
                raise ValueError(f'{self.name}: {col} exceeds {spec["max_length"]} characters')
            if 'choices' in spec and value not in spec['choices']:
                raise ValueError(f'{self.name}: invalid {col}: {value!r}')
            if spec.get('validator') and spec['validator'](value) is False:
                raise ValueError(f'{self.name}: invalid value for {col}: {value!r}')
        return rec

    def validate(self, raise_exception=False) -> dict:
        """Validate and normalize table data."""
        errors = []

        try:
            self._check_structure()
            schema_columns = self._schema_columns()

            rows = []

            for i, values in enumerate(self._data):
                if all(is_blank(v) for v in values):
                    continue

                raw = dict(zip(self._columns, values))

                try:
                    rows.append(self._prepare(raw, schema_columns))
                except Exception as exc:
                    raise ValueError(f'row {i + 1}: {exc}') from exc

            self._data = [
                [row[col] for col in self._columns]
                for row in rows
            ]

            # Normalize schema-less and schema-defined columns.
            self._normalize_columns()

            if self.primary_key:
                self.assert_primary_key()

            if self.unique:
                for spec in self.unique:
                    self.assert_unique(spec)

        except Exception as exc:
            errors.append(str(exc))

        if errors and raise_exception:
            raise ValueError('; '.join(errors))

        return {'valid': not errors, 'errors': errors}

    def _vkey(self, value):
        """Return a scalar for one value or a tuple for multiple values."""
        if isinstance(value, str):
            value = value.strip()
            return value if self.case_sensitive else value.casefold()
        return value

    def _key(self, values) -> tuple:
        """Return a normalized scalar or composite comparison key."""
        return _pack_key([self._vkey(v) for v in values])

    @staticmethod
    def _strict_table_input_enabled() -> bool:
        try:
            return bool(QThread.get_pref('strict_table_input', False))
        except Exception:
            return False

    @staticmethod
    def base_name(column_name) -> str:
        base, _ = split_column_title_uom(column_name)
        return base

    @staticmethod
    def proper_name(column_name) -> str:
        base, uom = split_column_title_uom(column_name)
        if uom:  # proper uom name
            uom = ur.find(uom).name()
        return join_column_title_uom(base.title(), uom)

    def format_column_names(self, rename_map=None, proper_case=True) -> None:
        """Rename columns and keep the schema and key definitions in sync."""
        if not rename_map:
            rename_map = {}
        if proper_case:
            rename = lambda cols: [QTable.proper_name(rename_map.get(c, c)) for c in cols]
        else:
            rename = lambda cols: [rename_map.get(c, c) for c in cols]
        self._columns = rename(self._columns)
        self.schema = {rename_map.get(col, col): spec for col, spec in self.schema.items()}
        self.primary_key = rename(self.primary_key)
        self.unique = [rename(spec) for spec in self.unique]
        self._rebuild_column_index()

    def assert_columns(self, required_cols: str | list[str], optional_cols: str | list[str] | None = None,
                       columns_can_grow: bool = True, required_col_uoms: dict | None = None) -> None:
        """Validate table headers against a required/optional schema.

        Column names are matched case-insensitively. Unit suffixes are ignored
        during base-name matching. Optional unit compatibility checks are
        performed when expected units are supplied.

        Args:
            required_cols: Column names that must exist.
            optional_cols: Additional allowed columns (not mandatory).
            columns_can_grow: When False (with Strict Table Input mode enabled),
                unknown columns are rejected.
            required_col_uoms: Optional ``{column: expected_uom}`` map to allow
                unitized headers like ``"Flow :: m3/hr"`` and verify unit
                compatibility.

        Example:
            a) table.assert_columns(['Customer', 'Demand'])

            b) table.assert_columns(
                required_cols=['Project', 'Budget'],
                optional_cols=['Manager'],
                columns_can_grow=True,
                required_col_uoms={'Budget': 'USD'}
            )

        Notes:
            This method validates column names and optional unit compatibility.
            It does not rename or modify columns.
        """
        required_cols = _fields(required_cols)
        optional_cols = _fields(optional_cols) if optional_cols is not None else []

        required_keys = {self._col_key(c) for c in required_cols}
        expected_cols = required_cols + [
            c for c in optional_cols
            if self._col_key(c) not in required_keys
        ]
        expected_keys = {self._col_key(c) for c in expected_cols}

        # Resolve all headers into ColumnInfo.
        actual_meta = [
            (self.col_info(col), self._col_key(col))
            for col in self._columns
        ]

        # Reject multiple headers with the same base name.
        base_seen = {}
        duplicate_bases = []

        for info, key in actual_meta:
            if key in base_seen:
                duplicate_bases.append((base_seen[key], info.name))
            else:
                base_seen[key] = info.name

        if duplicate_bases:
            pairs = ', '.join(f"'{a}' vs '{b}'" for a, b in duplicate_bases)
            raise ValueError(
                f"Ambiguous column names detected "
                f"(same base name after trimming/unit split): {pairs}. "
                "Please keep one canonical version."
            )

        # Validate explicitly requested units.
        canonical_required_uoms = {
            self._col_key(col): str(uom).strip()
            for col, uom in (required_col_uoms or {}).items()
        }

        for info, key in actual_meta:
            expected_uom = canonical_required_uoms.get(key)
            if expected_uom and info.has_uom:
                try:
                    Qty(1.0, info.uom, str(expected_uom).strip())
                except Exception as exc:
                    raise ValueError(
                        f"{self.name} column '{info.name}' unit "
                        f"'{info.uom}' is not compatible with expected "
                        f"unit '{expected_uom}' for '{info.base_name}'."
                    ) from exc

        # Map normalized base names to ColumnInfo.
        lookup = {key: info for info, key in actual_meta}

        # Check required columns.
        missing = [
            col for col in required_cols
            if self._col_key(col) not in lookup
        ]

        if missing:
            expected = ', '.join(expected_cols)
            raise ValueError(
                f"{self.name} missing required column(s): "
                f"{', '.join(missing)}. Expected columns: {expected}."
            )

        strict_mode = self._strict_table_input_enabled()

        # Detect likely misspellings of optional columns.
        if optional_cols and strict_mode:
            suspicious = []

            for info, key in actual_meta:
                if key in expected_keys:
                    continue

                for opt_col in optional_cols:
                    if _looks_like_alias(info.base_name, opt_col):
                        suspicious.append((info.name, opt_col))
                        break

            if suspicious:
                preview = ', '.join(
                    f"'{actual}' ~ '{expected}'"
                    for actual, expected in suspicious[:10]
                )
                expected = ', '.join(expected_cols)

                raise ValueError(
                    f"{self.name} has suspicious column name(s) under "
                    f"Strict Table Input mode: {preview}. "
                    f"Rename these columns to the expected canonical names. "
                    f"Expected columns: {expected}."
                )

        # Reject unexpected columns when strict mode disallows growth.
        if strict_mode and not columns_can_grow:
            unexpected = [
                info.name for info, key in actual_meta
                if key not in expected_keys
            ]

            if unexpected:
                allowed = ', '.join(expected_cols)
                found = ', '.join(unexpected[:10])

                raise ValueError(
                    f"{self.name} has unexpected column(s) under "
                    f"Strict Table Input mode: {found}. Allowed columns: {allowed}."
                )

    def assert_unique(self, columns: str | list[str], ignore_blank=True) -> list:
        """Assert that values or combinations of values are unique.

        Values are compared per the table's ``case_sensitive`` setting.
        By default, rows with blank values in any selected column are ignored.
        Set ``ignore_blank=False`` to include blank values in uniqueness checks.

        Supports a single column name or multiple column names.

        Example:
            a) assert_unique('Project')
            b) assert_unique('Item', ignore_blank=False)
            c) assert_unique(['Column A', 'Column B'])

        Args:
            columns: A single column name (string) or a list of column names.
            ignore_blank: If True, blank values are ignored.

        Returns:
            For a single column: list of canonical (stripped) values.
            For multiple columns: list of tuples, each tuple containing
                the stripped values for that row.

        Raises:
            ValueError: If duplicate values are found.
        """
        # Normalize single column name to list
        columns = [columns] if isinstance(columns, str) else list(columns)

        if not columns:
            raise ValueError("At least one column must be specified.")

        # Resolve column indices
        indexes = [self._index(col) for col in columns]
        actual_columns = [self._columns[i] for i in indexes]

        # seen stores _vkey'd keys for duplicate detection (handles case sensitivity)
        seen = set()
        # keys stores the return values (stripped, like old assert_unique)
        keys = []

        for row_num, row in enumerate(self._data, start=1):
            values = tuple(row[i] for i in indexes)

            if ignore_blank and any(is_blank(v) for v in values):
                continue

            # Get stripped values for return (always stripped, not case-folded)
            stripped_values = tuple(str(v).strip() if isinstance(v, str) else v for v in values)

            # Get key for duplicate detection using _vkey (handles case sensitivity and stripping)
            key = tuple(self._vkey(v) for v in values)

            if key in seen:
                raise ValueError(
                    f"{self.name}: duplicate value for unique column(s) "
                    f"{', '.join(actual_columns)} at row {row_num}: {values}"
                )

            seen.add(key)

            # For single column, return the stripped value; for multiple, return tuple of stripped values
            if len(columns) == 1:
                keys.append(stripped_values[0])
            else:
                keys.append(stripped_values)

        return keys

    def assert_primary_key(self, columns: str | list[str] | None = None) -> list:
        """Assert that the specified columns form a valid primary key.

        If columns is omitted, use the configured primary_key.
        This method does not modify the configured primary_key.
        """
        if columns is None:
            columns = self.primary_key
        else:
            columns = [columns] if isinstance(columns, str) else list(columns)

        if not columns:
            raise ValueError(f'{self.name}: no primary key columns specified')

        indexes = [self._index(col) for col in columns]
        actual_columns = [self._columns[i] for i in indexes]

        for row_num, row in enumerate(self._data, start=1):
            values = [row[i] for i in indexes]

            if any(is_blank(v) for v in values):
                raise ValueError(
                    f'{self.name}: blank primary key '
                    f'{actual_columns} at row {row_num}'
                )

        return self.assert_unique(actual_columns, ignore_blank=False)

    def _canonical_values(self, values, label) -> dict:
        """Map each comparison key to the first-seen spelling; reject spellings that differ only by case."""
        canonical = {}
        for value in values:
            if is_blank(value):
                continue
            first = canonical.setdefault(self._vkey(value), value)
            if str(first).strip() != str(value).strip():
                raise ValueError(
                    f"{self.name}: {label} are ambiguous when case is ignored: {first}, {value}"
                )
        return canonical

    def assert_allowed_values(self, column_name, allowed, label=None) -> None:
        """Ensure each non-blank value of a column is one of the ``allowed`` values.

        Use it like SQL ``column IN (...)``. Values are compared per the table's
        ``case_sensitive`` setting.

        Example:
            cost.assert_in('From', plants + dcs, label='plants or DCs')
        """
        self.assert_columns([column_name])
        canonical = self._canonical_values(allowed, label or 'the allowed values')
        found = {self._vkey(v): str(v).strip() for v in self.column(column_name) if not is_blank(v)}
        unknown = sorted(key for key in found if key not in canonical)
        if unknown:
            raise ValueError(
                f"{self.name} '{column_name}' has value(s) not found in {label or 'the allowed values'}: "
                f"{', '.join(found[key] for key in unknown[:10])}"
            )

    def assert_foreign_key(self, parent, child_col, parent_col) -> None:
        """Ensure each non-blank child value exists in the parent value set.

        Use this for foreign-key style checks between two input tables.
        Values are compared per this (child) table's ``case_sensitive`` setting.

        Example:
            child_table.assert_foreign_key(
                parent=parent_table,
                child_col='Project',
                parent_col='Project'
            )
        """
        parent.assert_columns([parent_col])
        self.assert_allowed_values(child_col, parent.column(parent_col), label=f"{parent.name} '{parent_col}'")

    def assert_complete_cross_join(self, left_col, right_col, left_values,
                                   right_values, left_label=None,
                                   right_label=None) -> None:
        """Ensure the pair table contains the full Cartesian grid.

        Specifically, every combination from ``left_values x right_values`` must
        exist exactly once in ``(left_col, right_col)``. When case is ignored, the
        pair columns are rewritten to the spelling used in the supplied values.

        Example:
            table.assert_complete_cross_join(
                left_col='Source',
                right_col='Destination',
                left_values=sources,
                right_values=destinations
            )
        """
        self.assert_columns([left_col, right_col])
        observed_pairs = {
            self._key(pair)
            for pair in self.assert_unique([left_col, right_col], ignore_blank=True)
        }
        left_lookup = self._canonical_values(left_values, f'{left_label or left_col} values')
        right_lookup = self._canonical_values(right_values, f'{right_label or right_col} values')

        missing = []
        for left_key, left_value in left_lookup.items():
            for right_key, right_value in right_lookup.items():
                if (left_key, right_key) not in observed_pairs:
                    missing.append(f'{str(left_value).strip()}-{str(right_value).strip()}')

        if missing:
            preview = ', '.join(missing[:10])
            left_title = left_label or left_col
            right_title = right_label or right_col
            raise ValueError(
                f"{self.name} missing {left_title}-{right_title} pair(s): {preview}"
            )

    def assert_columns_match_domain(self, master, master_value_col,
                                    matrix_reserved_cols=None,
                                    require_master_in_matrix=True,
                                    require_matrix_in_master=True) -> list:
        """Validate matrix value-columns against a master key list.

        Typical use: matrix table where dynamic columns represent entities listed
        as row values in a master table key column (for example cost matrix
        columns vs facility master Location values). Column headers are compared
        to the master values per this table's ``case_sensitive`` setting;
        ``matrix_reserved_cols`` are fixed column names, matched case-insensitively.

        Returns:
            List containing canonical ``master_values``

        Example:
            matched = matrix.assert_columns_match_domain(
                master=facility,
                master_value_col='Location',
                matrix_reserved_cols=['Location', 'Demand']
            )
        """
        matrix_reserved_cols = matrix_reserved_cols or []
        master.assert_columns([master_value_col])

        # Master domain values.
        master_values = [
            str(value).strip()
            for value in master.column(master_value_col)
            if not is_blank(value)
        ]

        master_lookup = {}

        for value in master_values:
            key = self._vkey(value)

            if key in master_lookup:
                raise ValueError(
                    f"Duplicate values in {master.name} '{master_value_col}': "
                    f"{master_lookup[key]}, {value}"
                )

            master_lookup[key] = value

        # Resolve matrix headers, excluding reserved columns.
        reserved_keys = {
            self._col_key(col)
            for col in _fields(matrix_reserved_cols)
        } if matrix_reserved_cols else set()

        matrix_lookup = {}

        for col in self.columns:
            info = self.col_info(col)

            if self._col_key(info.base_name) in reserved_keys:
                continue

            key = self._vkey(info.base_name)

            if key in matrix_lookup:
                raise ValueError(
                    f"Duplicate value columns in {self.name}: "
                    f"{matrix_lookup[key].name}, {info.name}"
                )

            matrix_lookup[key] = info

        if require_master_in_matrix:
            missing = [
                master_lookup[key]
                for key in master_lookup
                if key not in matrix_lookup
            ]
            if missing:
                raise ValueError(
                    f"Values from {master.name} '{master_value_col}' must exist as columns in "
                    f"{self.name}. Missing column(s): {', '.join(missing)}"
                )

        if require_matrix_in_master:
            unknown = [
                info.name
                for key, info in matrix_lookup.items()
                if key not in master_lookup
            ]
            if unknown:
                raise ValueError(
                    f"Value column(s) in {self.name} must exist in "
                    f"{master.name} '{master_value_col}'. Unknown column(s): {', '.join(unknown)}"
                )

        return list(master_lookup.values())

    def to_qdf(self) -> _Df:
        """Return qCalc's restricted qdf facade (never a raw DataFrame); safe for user calculators."""
        return _Df(deepcopy(self._data), self.columns)

    def to_df(self) -> pd.DataFrame:
        """Return a new pandas DataFrame of the table (trusted, built-in calculators only).

        The method name is on the ``dangerous_attributes`` blocklist, so user
        calculators cannot call it; they use ``to_qdf()`` instead.

        Unlike ``data`` and ``to_dict()``, the frame's cells are the table's own
        objects (no deep copy); do not mutate cell objects of the returned frame.
        """
        return pd.DataFrame(self._data, columns=self._columns)

    def copy(self, deep=False) -> 'QTable':
        """Return an independent copy of the table.

        By default, row structures and metadata are copied, but cell objects
        are shared. Use deep=True to copy cell objects as well.
        """
        obj = self.__class__.__new__(self.__class__)
        obj.name = self.name
        obj.case_sensitive = self.case_sensitive
        obj.schema = deepcopy(self.schema)
        obj.primary_key = list(self.primary_key)
        obj.unique = deepcopy(self.unique)
        obj._columns = list(self._columns)
        obj._data = (
            deepcopy(self._data)
            if deep else [row.copy() for row in self._data]
        )
        obj._to_uom = deepcopy(self._to_uom)
        obj._rebuild_column_index()

        return obj

    def _normalize_columns(self, indexes=None):
        """Normalize selected columns, or all columns."""
        if indexes is None:
            indexes = range(self.ncols)
            self._refresh_column_infos()
        else:
            indexes = (indexes,) if isinstance(indexes, int) else tuple(indexes)

            for index in indexes:
                self._refresh_column_info(index)

        for j in indexes:
            to_uom = self._to_uom_by_index(j)
            data_type, uom, values = self._column_data(
                j, to_uom=to_uom, collect=True
            )

            for row, value in zip(self._data, values):
                row[j] = value

            info = self._col_infos[j]
            info.uom = uom
            info.data_type = data_type

    def _column_data(self, index, to_uom=None, *, collect=False):
        """Scan a column using qconvert's type inference."""
        actual, base, col_schema, data_type, head_uom = self._column_info_values(index)
        info = ColumnInfo(
            name=actual,
            base_name=base,
            col_schema=col_schema,
            data_type=data_type,
            uom=head_uom,
        )
        value_types = set()
        qty_units = set()
        values = [None] * self.nrows if collect else None
        has_value = False

        for i, row in enumerate(self._data):
            raw = row[index]
            try:
                value = info.convert(raw, to_uom, data_type=data_type)
            except (ValueError, TypeError):
                if collect:
                    values = [r[index] for r in self._data]
                return None, None, values

            has_value = True
            if collect:
                values[i] = value
            if value is None:
                continue
            if isinstance(value, Qty):
                value_types.add(Qty)
                qty_units.add(value.uom)
            else:
                value_types.add(type(value))

        if not has_value:
            return None, None, values

        # All values are quantities.
        if value_types == {Qty}:
            if to_uom:
                uom = to_uom
            elif len(qty_units) == 1:
                uom = next(iter(qty_units))
            else:
                uom = None

            return None, uom, values

        # Different inferred types
        if len(value_types) != 1:
            return None, None, values

        data_type = next(iter(value_types))
        return data_type, None, values

    def formatted(self, formatter=None, proper_case=True) -> 'QTable':
        """Normalize table values and headers in place.

        Quantity columns become scalar values with units in their titles.
        An optional formatter formats individual cell values for display.
        """
        col_data = {}
        # Analyze columns and collect inferred values.
        for j, col in enumerate(self._columns):
            col_data[j] = self._column_data(
                j,
                to_uom=self._to_uom_by_index(j),
                collect=True,
            )

        # Identify homogeneous quantity columns.
        qty_cols = {
            j: (uom, values)
            for j, (data_type, uom, values) in col_data.items() if uom
        }

        # if not qty_cols and formatter is None:
        #     return self

        # Update headers to reflect quantity units.
        columns = []
        for j, col in enumerate(self._columns):
            name = self.base_name(col)
            if j in qty_cols:
                name = join_column_title_uom(name, qty_cols[j][0])
            columns.append(name)

        # Extract quantity values and optionally format all cells.
        rows = []

        for i, row in enumerate(self._data):
            out_row = []

            for j, raw in enumerate(row):
                if j in qty_cols:
                    uom, values = qty_cols[j]
                    value = values[i].val if values[i] is not None else None

                    if formatter is not None:
                        value = formatter(value, unit_hint=uom, val_only=True)

                elif formatter is not None:
                    value = formatter(raw)
                else:
                    value = raw

                out_row.append(value)
            rows.append(out_row)

        # Check for duplicate headers before modifying the table.
        keys = [self._col_key(col) for col in columns]
        if len(keys) != len(set(keys)):
            raise ValueError(f'{self.name}: normalization produces duplicate column names')

        self._columns = columns
        self._data = rows
        self.format_column_names(proper_case=proper_case)
        return self

    @classmethod
    def from_kv(cls, mapping=None) -> 'QTable':
        """Build a two-column table without interpreting mapping keys as headers."""
        if mapping is not None and not isinstance(mapping, Mapping):
            raise TypeError('Expected a key/value mapping')
        return cls(list((mapping or {}).items()), columns=KV_COLUMNS, validate=False)

    def to_kv(self) -> dict:
        """Read key/value pairs, ignoring completely blank editor rows."""
        if len(self._columns) != 2:
            raise ValueError('Expected exactly two columns for key/value data')
        result = {}
        for key, value in self._data:
            if key in ('', None):
                if value in ('', None):
                    continue
                raise ValueError('Error (QMP): every value needs a key')
            result[key] = value
        return result

    @classmethod
    def payload(cls, value) -> dict:
        """Normalize table defaults and posted JSON without coercing cell values."""
        if isinstance(value, str):
            value = None if value.strip() in ('', 'None') else json.loads(value)
        if isinstance(value, cls):
            return value.to_dict(full=True)
        if isinstance(value, pd.DataFrame):
            value = value.astype(object).where(value.notna(), '')
        if is_table_payload(value):
            if not all(isinstance(value[k], (list, tuple)) for k in ('columns', 'data')):
                raise TypeError('Table columns and data must be sequences')
            # Keep editor metadata separate from domain validation.
            table = cls({'columns': value['columns'], 'data': value['data']}, validate=False)
            return {**value, **table.to_dict()}
        return cls(value, validate=False).to_dict()

    def modify_row(self, index, expression, *args, skip_blank: bool = True, **kwargs) -> None:
        """Modify each cell in a row using a formula or callable.

        For formula expressions, ``value`` represents the current cell value.
        For callables, the current cell value is passed as the first argument.

        Positional and keyword arguments are passed to callables.
        Formula expressions accept keyword variables only.

        Blank cells are preserved when ``skip_blank=True``.
        """
        if type(skip_blank) is not bool:
            raise TypeError('skip_blank must be a bool')

        if not isinstance(expression, str) and not callable(expression):
            raise TypeError('expression must be a string or callable')

        if isinstance(expression, str) and args:
            raise TypeError(
                'Positional arguments are only supported with callables'
            )

        row = self._data[index]
        results = []
        # Validate positional arguments
        for arg in args:
            if isinstance(arg, (list, tuple)) and len(arg) != self.ncols:
                raise ValueError(
                    f'{self.name}: expected {self.ncols} arguments, got {len(arg)}'
                )
        for i, value in enumerate(row):
            if skip_blank and is_blank(value):
                results.append(None)
                continue

            try:
                if callable(expression):
                    call_args = [
                        arg[i] if isinstance(arg, (list, tuple)) else arg
                        for arg in args
                    ]
                    result = expression(value, *call_args, **kwargs)
                else:
                    if 'value' in kwargs:
                        raise ValueError('"value" is a reserved variable name')

                    result = safe_eval(
                        expression,
                        safe_locals={**kwargs, 'value': value},
                    )

            except Exception as exc:
                raise type(exc)(
                    f'Error modifying row {index}: {exc}'
                ) from exc

            results.append(result)

        self._data[index] = results
        self._normalize_columns()

    def _column_values(self, expression, *args, skip_blank: bool = True, **kwargs) -> list:
        """Calculate column values from a formula, callable, or iterable."""

        if isinstance(expression, str) or callable(expression):
            return self.formula(expression, *args, skip_blank=skip_blank, **kwargs)

        if args or kwargs:
            raise TypeError('Arguments are only supported with formulas or callables')

        if isinstance(expression, (bytes, bytearray)):
            raise TypeError('Expected a formula, callable, or iterable of values')

        try:
            return list(expression)
        except TypeError:
            raise TypeError(
                'Expected a formula, callable, or iterable of values'
            ) from None

    def add_column(self, name: str, expression, *args, skip_blank: bool = True, position=None, **kwargs) -> None:
        """Add a new column using a formula, callable, or iterable of values.

        Args:
            name: New column name, including optional unit.
            expression: Formula string, callable, or iterable of values.
            *args: Positional arguments passed to a callable.
            position: Optional insertion position.
            **kwargs:
                Formula: Variable-to-column mappings.
                Callable: Keyword arguments passed to the function.

        Returns:
            self
        """
        if not isinstance(name, str) or not name.strip():
            raise ValueError(
                f'{self.name}: column name must be a non-empty string'
            )

        name = name.strip()
        key = self._col_key(name)
        if key in self._base_column_index:
            raise ValueError(f'{self.name}: column already exists: {name}')

        if position is None:
            position = self.ncols

        if type(position) is not int:
            raise TypeError('position must be an integer or None')
        position = max(0, min(position, self.ncols))

        # Calculate before modifying the table.
        new_values = self._column_values(expression, *args, skip_blank=skip_blank, **kwargs)
        self._check_column_length(new_values)
        self._columns.insert(position, name)

        for row, value in zip(self._data, new_values):
            row.insert(position, value)

        # Create metadata for the new column.
        new_info = self._new_column_info(position)

        # Insert it while preserving existing ColumnInfo objects.
        self._col_infos.insert(position, new_info)
        self._normalize_columns(position)

        # Update indexes of columns following the insertion.
        for i in range(position + 1, self.ncols):
            self._col_infos[i].index = i

        # Rebuild only the name-to-index lookup.
        self._base_column_index = {
            self._col_key(col): i
            for i, col in enumerate(self._columns)
        }

    def _check_column_length(self, values):
        if len(values) != self.nrows:
            raise ValueError(
                f'{self.name}: expected {self.nrows} values, got {len(values)}'
            )

    def modify_column(self, col: ColID, expression, *args, skip_blank: bool = True, **kwargs) -> None:
        """Recalculate an existing column using a formula or callable.

        Args:
            col: Existing column name or index.
            expression: Formula string, callable, or iterable of values.
            *args: Positional arguments passed to a callable.
            **kwargs:
                Formula: Variable-to-column mappings.
                Callable: Keyword arguments passed to the function.
        """
        idx = self._index(col)

        # Calculate before modifying the table.
        new_values = self._column_values(expression, *args, skip_blank=skip_blank, **kwargs)
        self._check_column_length(new_values)
        for row, value in zip(self._data, new_values):
            row[idx] = value
        self._normalize_columns(idx)

    def formula(self, expression, *args, skip_blank: bool = True, **kwargs) -> QList:
        """Evaluate a formula or callable for each row.

        Formula variables can reference columns using cref(), contain
        row-wise lists/tuples, or contain constant values.

        A callable receives a row accessor as its first argument.
        Additional positional and keyword arguments are supported.
        Lists/tuples supplied as keyword arguments are row-wise.
        """
        if type(skip_blank) is not bool:
            raise TypeError('skip_blank must be a bool')

        if isinstance(expression, str):
            if args:
                raise TypeError('Formula expressions do not accept positional arguments')

            columns = {}
            row_values = {}
            constants = {}

            for var, value in kwargs.items():
                if isinstance(value, ColumnRef):
                    info = self.col_info(value.name)
                    to_uom = self._to_uom_by_index(self._index(value.name))
                    columns[var] = (info.index, info, to_uom)

                elif isinstance(value, (list, tuple)):
                    if len(value) != self.nrows:
                        raise ValueError(
                            f'{self.name}: argument "{var}" expected '
                            f'{self.nrows} values, got {len(value)}'
                        )
                    row_values[var] = value

                else:
                    constants[var] = value

            results = []

            for i, row in enumerate(self._data):
                if skip_blank and (
                    any(is_blank(row[idx]) for idx, info, target in columns.values())
                    or any(is_blank(values[i]) for values in row_values.values())
                ):
                    results.append(None)
                    continue

                local_vars = constants.copy()

                for var, values in row_values.items():
                    local_vars[var] = values[i]

                for var, (idx, info, target) in columns.items():
                    cell = row[idx]
                    local_vars[var] = (info.convert(cell, target))
                results.append(safe_eval(expression, safe_locals=local_vars))

            return QList.from_converted(results)

        if callable(expression):
            for key, value in kwargs.items():
                if isinstance(value, (list, tuple)) and len(value) != self.nrows:
                    raise ValueError(
                        f'{self.name}: argument "{key}" expected '
                        f'{self.nrows} values, got {len(value)}'
                    )

            results = []

            for i, row in enumerate(self._data):
                if skip_blank and all(is_blank(v) for v in row):
                    results.append(None)
                    continue

                row_kwargs = {
                    key: value[i] if isinstance(value, (list, tuple)) else value
                    for key, value in kwargs.items()
                }

                results.append(
                    expression(self._row_accessor(row), *args, **row_kwargs)
                )

            return QList.from_converted(results)

        raise TypeError('Expected a formula string or callable')

    def total(self, cols: ColID | list[ColID] = None) -> float | dict:
        return self.aggr(cols, 'sum')

    def aggr(self, cols: ColID | list[ColID] = None, func='sum',
             group_by: ColID | list[ColID] = None) -> float | dict:
        """Return totals for one or more columns, optionally grouped by columns.

        With ``group_by=None``, the result is the aggregate for the entire table.
        With ``group_by`` supplied, multiple group columns form tuple keys.
        """
        single = isinstance(cols, ColID.__value__)

        if single:
            cols = [cols]
        elif cols is None:
            cols = self.columns
        else:
            cols = list(cols)

        resolved_cols = []
        for col in cols:
            idx = self._index(col)
            resolved_cols.append((idx, self.columns[idx]))

        if group_by is None:
            result = {}
            for idx, name in resolved_cols:
                values = self.column(idx)
                try:
                    method = getattr(values, func)
                    result[name] = method()
                except (TypeError, AttributeError):
                    continue

            if single:
                return next(iter(result.values()), 0)

            return result

        group_fields = [
            self._columns[self._index(col)]
            for col in _fields(group_by)
        ]

        selected_fields = list(dict.fromkeys(
            group_fields + [name for _, name in resolved_cols]
        ))

        groups = {}
        for rec in self.select(selected_fields):
            self._check_key_filled(rec, group_fields)

            group_values = [rec[col] for col in group_fields]
            lookup_key = self._key(group_values)
            group = groups.setdefault(
                lookup_key,
                {
                    'key': _pack_key(group_values),
                    'values': {name: [] for _, name in resolved_cols},
                },
            )

            for _, name in resolved_cols:
                group['values'][name].append(rec[name])

        result = {}
        for group in groups.values():
            result_key = group['key']
            aggregates = {}

            for _, name in resolved_cols:
                values = QList.from_converted(group['values'][name])
                try:
                    method = getattr(values, func)
                    aggregates[name] = method()
                except (TypeError, AttributeError):
                    continue

            if single:
                result[result_key] = next(iter(aggregates.values()), 0)
            else:
                result[result_key] = aggregates

        return result

    def transpose(self, max_rows=10) -> 'QTable':
        """Transpose rows into columns, using the first column as headers.

        The number of rows must not exceed max_rows.
        """

        if type(max_rows) is not int or max_rows < 0:
            raise ValueError('max_rows must be a non-negative integer')

        if self.nrows > max_rows:
            raise ValueError(
                f'{self.name}: cannot transpose {self.nrows} rows; '
                f'must be <= {max_rows}'
            )

        if self.nrows > qconst.TABLE_MAX_COLS:
            raise ValueError(
                f'{self.name}: transposed table would exceed maximum columns'
            )

        source = QTable(
            self.to_dict(),
            schema=self.schema,
            name=self.name,
            validate=False,
            case_sensitive=self.case_sensitive,
        )
        if not source.ncols:
            raise ValueError(f'{self.name}: cannot transpose a table without columns')
        source.to_uom = deepcopy(self.to_uom)
        source.assert_unique(source.columns[0], ignore_blank=False)

        # First column values become new column headers.
        columns = [source.columns[0]] + list(source.column(0).formula(str))
        # Original column names become the first column's values.
        data = [
            [source.col_info(col).base_name] + list(source.column(col))
            for col in source.columns[1:]
        ]

        return QTable(
            {'columns': columns, 'data': data},
            name=self.name,
            validate=False,
            case_sensitive=self.case_sensitive,
        )

    def chart(self, chart_type='lines', x: ColID | None = None, y: ColID | None = None,
              ylabel='y', chart_title='', bin_count=20, density=False,
              width=None, aspect=0.0, color_scheme=None, **chart_options):
        """Create a QChart from table columns.

        Args:
            chart_type: 'lines', 'bars', 'hbars', 'stack', 'pie',
                        'scatter', 'pareto' or 'histo'.
            x: X-axis column name or index. None uses the row index.
            y: Y column name/index or a list of columns.
               None selects all columns except x.
            ylabel: Y-axis label.
            chart_title: Chart title.
            bin_count: Number of bins for a histogram.
            density: Plot histogram density and normal distribution curve.
            width, aspect, color_scheme: QChart constructor options.
            **chart_options: Additional options passed to the renderer.

        Returns:
            A QChart instance, or None if no chartable data exists.
        """
        chart_type = str(chart_type).lower()
        chart_types = {
            'lines', 'bars', 'hbars', 'stack',
            'pie', 'scatter', 'pareto', 'histo'
        }
        if chart_type not in chart_types:
            raise ValueError(
                f"Unknown chart type: {chart_type!r}. "
                f"Expected one of {sorted(chart_types)}"
            )

        def scalar(value):
            if value is None or is_blank(value):
                return None
            if isinstance(value, Qty):
                return value.val
            if isinstance(value, QDateTime):
                return value.val
            if isinstance(value, (list, tuple)):
                return scalar(value[0]) if len(value) == 1 else None
            return value

        def numeric(value):
            value = scalar(value)

            if isinstance(value, bool) or value is None:
                return math.nan

            try:
                return float(value)
            except (TypeError, ValueError):
                return math.nan

        # X-axis
        if x is None:
            xvals = list(range(len(self._data)))
            xlabel = 'Index'
            x_name = None
        else:
            x_info = self.col_info(x)
            xvals = self.column(x)
            xvals = [scalar(v) for v in xvals]
            xlabel = x_info.name
            x_name = x_info.name

        # Y-axis columns
        if y is None:
            y_columns = [col for col in self.columns if col != x_name]
        elif isinstance(y, (str, int)):
            y_columns = [y]
        else:
            y_columns = list(y)

        if not y_columns:
            return None

        series = []
        ylabels = []

        for col in y_columns:
            info = self.col_info(col)
            values = self.column(col)

            # Exclude the X column from the Y series.
            if info.name == x_name:
                continue

            series.append([numeric(v) for v in values])
            ylabels.append(info.name)

        if not series:
            return None

        # A single Y series is required for these chart types.
        single_series = {
            'pie', 'scatter', 'pareto', 'histo'
        }

        if chart_type in single_series and len(series) != 1:
            raise ValueError(
                f"{chart_type} requires exactly one Y column."
            )

        chart = QChart(
            width=width,
            aspect=aspect,
            color_scheme=color_scheme
        )

        # Default chart titles
        if not chart_title:
            chart_title = {
                'lines': 'Line Chart',
                'bars': 'Bar Chart',
                'hbars': 'Bar Chart',
                'stack': 'Stacked Chart',
                'pie': 'Pie Chart',
                'scatter': 'Scatter Plot',
                'pareto': 'Pareto Chart',
                'histo': 'Histogram',
            }[chart_type]

        if chart_type == 'lines':
            chart.render_lines(
                xvals=xvals,
                yvalsm=series,
                xlabel=xlabel,
                ylabels=ylabels,
                ylabel=ylabel,
                title=chart_title,
                **chart_options
            )

        elif chart_type in ('bars', 'hbars'):
            chart.render_bars(
                xvals=xvals,
                yvalsm=series,
                xlabel=xlabel,
                ylabels=ylabels,
                ylabel=ylabel,
                title=chart_title,
                vertical=(chart_type == 'bars'),
                **chart_options
            )

        elif chart_type == 'stack':
            chart.render_stack(
                xvals=xvals,
                yvalsm=series,
                xlabel=xlabel,
                ylabels=ylabels,
                ylabel=ylabel,
                title=chart_title,
                **chart_options
            )

        elif chart_type == 'pie':
            vals = series[0]
            pairs = [
                (label, value)
                for label, value in zip(xvals, vals)
                if math.isfinite(value)
            ]

            if not pairs:
                return None

            labels, vals = zip(*pairs)

            if any(v < 0 for v in vals) or sum(vals) <= 0:
                raise ValueError("Pie chart values must be non-negative and have a positive total.")

            chart.render_pie(
                labels=list(labels),
                vals=list(vals),
                title=chart_title,
                **chart_options
            )

        elif chart_type == 'scatter':
            x_numeric = [numeric(v) for v in xvals]
            y_numeric = series[0]

            pairs = [
                (xv, yv)
                for xv, yv in zip(x_numeric, y_numeric)
                if math.isfinite(xv) and math.isfinite(yv)
            ]

            if not pairs:
                return None

            xv, yv = zip(*pairs)

            chart.render_scatter(
                xvals=list(xv),
                yvals=list(yv),
                names=[],
                xlabel=xlabel,
                ylabel=ylabel,
                title=chart_title,
                **chart_options
            )

        elif chart_type == 'pareto':
            vals = series[0]
            pairs = [
                (label, value)
                for label, value in zip(xvals, vals)
                if math.isfinite(value)
            ]

            if not pairs:
                return None

            labels, vals = zip(*pairs)

            if any(v < 0 for v in vals) or sum(vals) <= 0:
                raise ValueError("Pareto values must be non-negative and have a positive total.")

            chart.render_pareto(
                x=list(labels),
                y=list(vals),
                ylabel=ylabel,
                title=chart_title,
                **chart_options
            )

        elif chart_type == 'histo':
            values = [
                v for v in series[0]
                if math.isfinite(v)
            ]

            if len(values) < 2:
                raise ValueError("Histogram requires at least two numeric values.")

            if density and len(set(values)) == 1:
                raise ValueError("Density curve requires non-constant data.")

            chart.render_histogram(
                values=values,
                bin_count=bin_count,
                density=density,
                xlabel=ylabels[0],
                ylabel=ylabel if ylabel != 'y' else 'Frequency',
                title=chart_title,
                **chart_options
            )

        return chart
