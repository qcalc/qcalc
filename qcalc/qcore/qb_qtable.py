# SPDX-License-Identifier: MIT
# Copyright (c) 2026
"""Small in-memory, unit-aware table model for qCalc.

QTable provides case-insensitive column access, unit-aware value handling,
and flexible data manipulation using ordinary Python lists and dictionaries
in qtbl shape. qdf remains the separate, restricted pandas computation facade.
"""

from dataclasses import dataclass
from .qd_data import is_blank, qconvert
from .qb_df_proxy import qdf
from .qc_qty import Qty
from .qd_datetime import QDateTime
from .qb_qlist import QList
from .qf_anno import is_qtbl
from qutil import safe_eval
import qconst
import json
import re
from copy import deepcopy
import pandas as pd
from collections.abc import Mapping
from datetime import date, datetime, time as dt_time

__all__ = ['QTable', 'col']

_TYPE_NAMES = {'int': int, 'float': float, 'str': str, 'bool': bool,
               'date': date, 'datetime': datetime, 'time': dt_time, 'qty': Qty, 'qdt': QDateTime}
_TYPE_LABELS = {int: 'int', float: 'float', str: 'str', bool: 'bool',
                date: 'date', datetime: 'datetime', dt_time: 'time', Qty: 'qty', QDateTime: 'qdt'}
_SPEC_SET = {'type', 'cast', 'required', 'nullable', 'max', 'min', 'choices',
             'default', 'max_length', 'validator', 'strip'}  # set
_NAME_ALIASES = {'minimum': 'min', 'maximum': 'max', 'quantity': 'qty'}


def _pack_key(values):
    """Return a scalar for one value or a tuple for multiple values."""
    return values[0] if len(values) == 1 else tuple(values)


def _col_spec(raw):
    return {'type': raw} if not isinstance(raw, dict) else dict(raw)


def _col_spec_type(spec, name='table', col=''):
    """Return the Python type of a schema spec (``type`` may be a JSON type name)."""
    typ = spec.get('type')
    if isinstance(typ, str):
        if typ not in _TYPE_NAMES:
            raise ValueError(f'{name}: unknown schema type for {col}: {typ!r}')
        return _TYPE_NAMES[typ]
    return typ


def _col_spec_check(spec, name='table', col=''):
    """Check column schema specification"""
    _col_spec_type(spec, name, col)
    spec_set = set(spec.keys())
    invalid = spec_set - _SPEC_SET
    if invalid:
        raise ValueError(f"Invalid table schema keys: {', '.join(invalid)}")


def _fields(value):
    """Normalize a column or list of columns into a list of strings."""
    return [value] if isinstance(value, str) else list(value)


def _trimmed(fields):
    """Strip padding from column-name references so they match trimmed table headers."""
    return [f.strip() if isinstance(f, str) else f for f in fields]


@dataclass(frozen=True)
class ColumnRef:
    name: str


def col(name):
    return ColumnRef(name)


class _CaseAwareMap(Mapping):
    """Dictionary-like mapping with configurable case-aware key lookup."""

    def __init__(self, items=(), key_func=None):
        self._key_func = key_func or (lambda x: x)
        self._data = {}

        for key, value in items:
            normalized = self._key_func(key)

            if normalized in self._data:
                # Preserve the original key spelling, update its value.
                original, _ = self._data[normalized]
                self._data[normalized] = (original, value)
            else:
                self._data[normalized] = (key, value)

    def __getitem__(self, key):
        normalized = self._key_func(key)
        try:
            return self._data[normalized][1]
        except KeyError:
            raise KeyError(key) from None

    def __iter__(self):
        return (original for original, value in self._data.values())

    def __len__(self):
        return len(self._data)

    def __repr__(self):
        return repr(dict(self.items()))


class _RowAccessor(Mapping):
    """Dictionary-like row accessor using QTable column resolution."""

    def __init__(self, table, row, indexes=None, convert=True):
        self._table = table
        self._row = tuple(row)
        self._indexes = (
            list(range(table.ncols)) if indexes is None else list(indexes)
        )
        self._index_set = set(self._indexes)
        self._convert = convert

    def __getitem__(self, col):
        if isinstance(col, int):
            try:
                idx = self._indexes[col]
            except IndexError:
                raise IndexError(
                    f'{self._table.name}: row column index out of range: {col}'
                ) from None
        else:
            idx = self._table._index(col)

            if idx not in self._index_set:
                raise KeyError(
                    f'{self._table.name}: column not selected: {col}'
                )

        value = self._row[idx]
        return self._table._value(idx, value) if self._convert else value

    def get(self, col, default=None):
        try:
            return self[col]
        except KeyError:
            return default

    def keys(self):
        return [self._table.columns[i] for i in self._indexes]

    def values(self):
        return [self[col] for col in self.keys()]

    def items(self):
        return [(col, self[col]) for col in self.keys()]

    def __iter__(self):
        return iter(self.keys())

    def __len__(self):
        return len(self._indexes)

    def __repr__(self):
        return repr(self.to_dict())

    def to_dict(self):
        """Return the row as a regular dictionary."""
        return dict(self.items())

    def to_list(self):
        """Return the row values as a QList."""
        return QList(self.values())


@dataclass
class ColumnInfo:
    """Metadata for a resolved column name with unit awareness.

    This dataclass is returned by ``col_info()`` method and provides
    type-safe access to column metadata including name, base name,
    unit, and column index.

    Example:
        >>  qt.col_info('Quantity')

    Typical output:
        ColumnInfo(name='Quantity | kg', base_name='Quantity', uom='kg', has_uom=True, index=0)
    """
    name: str  # actual column name in the table
    base_name: str  # base name after stripping UOM
    col_schema: dict  # column schema
    data_type: type | None = None
    uom: str | None = None  # unit string, None if no unit
    has_uom: bool = False  # whether unit was present
    index: int = 0  # column index

    def __repr__(self):
        return f"ColumnInfo(name={self.name!r}, base={self.base_name!r}, uom={self.uom!r})"

    def convert(self, value, to_uom=None, data_type=None):
        """Convert a value using the column unit and optional target unit."""
        if isinstance(value, Qty):
            qc = value if to_uom is None else Qty(value, to_uom)
        else:
            typ = self.data_type if data_type is None else data_type
            qc = qconvert(value, self.uom, data_type=typ)
            if to_uom and self.uom:
                qc = Qty(qc, to_uom)
        return qc

    def with_name(self, base_name):
        """Return the canonical header, preserving the existing unit."""
        if self.has_uom:
            return QTable.join_column_title_uom(base_name, self.uom)
        return base_name


def _name_words(value):
    """Split a column name into lowercase words, mapping common long forms to short ones."""
    return [_NAME_ALIASES.get(w, w) for w in re.findall(r'[a-z0-9]+', str(value).casefold())]


def _looks_like_alias(candidate, expected):
    """Return True if ``candidate`` is a near-miss spelling of ``expected`` (not an exact match)."""
    if str(candidate).strip().casefold() == str(expected).strip().casefold():
        return False
    c_words, e_words = _name_words(candidate), _name_words(expected)
    c_text, e_text = ''.join(c_words), ''.join(e_words)
    if not c_text or not e_text:
        return False
    key_words = [w for w in e_words if len(w) >= 2]
    return (c_text.startswith(e_text) or e_text.startswith(c_text)
            or bool(key_words) and all(w in c_words for w in key_words))


def _unique_specs(unique):
    """Normalize the unique constraint specification into a list of lists of column names."""
    if unique is None:
        return []
    if isinstance(unique, str):
        return [[unique]]
    values = list(unique)
    if not values:
        return []
    if all(isinstance(v, str) for v in values):
        return [[v] for v in values]
    return [_fields(v) for v in values]


class QTable():
    """Small in-memory, unit-aware table model for qCalc.

    QTable provides case-insensitive column access, unit-aware value handling,
    and flexible data manipulation using ordinary Python lists and dictionaries
    in qtbl shape. qdf remains the separate, restricted pandas computation facade.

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
        pass ``deep=True`` when the caller may mutate mutable cell objects afterwards.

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

            # 5. Create a table from a qtbl dictionary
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
                'Product': {'type': str, 'required': True},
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
        self._data = []
        self._columns = []
        self._to_uom: dict | list | tuple = {}

        _missing_cols = []  # local

        # | Match column names case-insensitively while preserving their original names.
        def _col_index(col, available):
            key = QTable._normalize_name(col)
            matches = [
                i for i, item in enumerate(available)
                if QTable._normalize_name(item) == key
            ]
            if len(matches) > 1:
                raise ValueError(f'Ambiguous column selection: {col}')
            return matches[0] if matches else None

        if isinstance(data, dict) and is_qtbl(data):
            schema = data.get('schema') if schema is None else schema
            primary_key = data.get('primary_key') if primary_key is None else primary_key
            unique = data.get('unique') if unique is None else unique

        if is_qtbl(data):
            # | If the data is a dictionary, it should represent a qtbl with 'columns' and 'data' keys.
            # | The dictionary should have 'columns' and 'data' keys, and may optionally include 'schema', 'primary_key', and 'unique'.
            # | If columns are supplied, select and reorder the corresponding data.
            # | Example: {'columns': ['a', 'b'], 'data': [[1, 2], [3, 4]]}
            source_columns = data['columns']

            if columns is None:
                _columns = source_columns
                _data = data['data']
            else:
                indices = [_col_index(col, source_columns) for col in columns]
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
                indices = [_col_index(col, source_columns) for col in columns]
                _missing_cols = [
                    col for col, idx in zip(columns, indices) if idx is None
                ]
                if not _missing_cols:
                    _columns = [source_columns[i] for i in indices]
                    _data = data[_columns].astype(object).values.tolist()

        # elif isinstance(data, (list, tuple)) and data and isinstance(data[0], dict):
        elif isinstance(data, (list, tuple)) and data and isinstance(data[0], Mapping):
            # | Convert a list of row dictionaries into a list of row lists.
            # | Infer columns from the union of keys across all rows when not supplied.
            # | Match dictionary keys case-insensitively when columns are specified.
            # | Example: [{'a': 1, 'b': 2}, {'a': 3}] with columns ['a', 'b'] becomes [[1, 2], [3, None]]
            if columns is None:
                _columns = list(dict.fromkeys(k for row in data for k in row))
                _data = [[row.get(col) for col in _columns] for row in data]
            else:
                source_columns = list(dict.fromkeys(k for row in data for k in row))
                indices = [_col_index(col, source_columns) for col in columns]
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
                            _col_index(col, row_keys) for col in _columns
                        ]
                        _data.append([
                            row_values[i] if i is not None else None
                            for i in row_indices
                        ])

        elif isinstance(data, dict):
            # | Convert a column dictionary into a list of row lists.
            # | Match column names case-insensitively when columns are specified.
            # | All selected columns must have equal lengths to avoid silently losing data.
            # | Example: {'a': [1, 3], 'b': [2, 4]} becomes [[1, 2], [3, 4]]
            if columns is None:
                _columns = list(data.keys())
                values = list(data.values())
            else:
                source_columns = list(data.keys())
                indices = [_col_index(col, source_columns) for col in columns]
                _missing_cols = [
                    col for col, idx in zip(columns, indices) if idx is None
                ]
                if not _missing_cols:
                    _columns = [source_columns[i] for i in indices]
                    values = [data[col] for col in _columns]

            if not _missing_cols:
                lengths = {len(col) for col in values}
                if len(lengths) > 1:
                    raise ValueError(
                        f"{name or 'table'}: all selected columns must have equal lengths"
                    )
                _data = list(zip(*values)) if values else []

        elif isinstance(data, (list, tuple)) and data and isinstance(data[0], (list, tuple)):
            # | Convert a list of row lists or tuples into a list of row lists.
            # | Shorter rows are padded with None; longer rows are rejected.
            # | If columns are supplied, their count must match the row width.
            # | Example: [[1, 2], [3]] with columns ['a', 'b'] becomes [[1, 2], [3, None]]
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

        elif data is None or (isinstance(data, (list, tuple, dict)) and not data):
            # | Empty input creates an empty table.
            # | Supplied columns or schema keys can still define its structure.
            _columns = list(columns) if columns is not None else []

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
        # self.normalized()
        if validate:
            self.validate(raise_exception=True)
        else:
            self._check_structure()

    def _row_accessor(self, row, indexes=None, convert=True):
        return _RowAccessor(self, row, indexes=indexes, convert=convert)

    @classmethod
    def optional(cls, value, **kwargs):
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

    def _check_structure(self):
        """Check the table's structure for consistency, including column names, row lengths, and key constraints."""
        if not all(isinstance(c, str) and c.strip() for c in self._columns):
            raise TypeError(f'{self.name}: column names must be non-empty strings')

        # Column names must be unique, ignoring case and surrounding whitespace.
        keys = [self._column_key(c) for c in self._columns]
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
    def to_uom(self):
        return self._to_uom

    @to_uom.setter
    def to_uom(self, value):
        if value is None:
            value = {}
        if not isinstance(value, (dict, list, tuple)):
            raise TypeError('to_uom must be a dict, list, or tuple')
        self._to_uom = value

    def _target_uom(self, info):
        """Resolve target unit by column name or column position."""

        if isinstance(self.to_uom, (list, tuple)):
            index = info.index
            return self.to_uom[index] if index < len(self.to_uom) else None

        if isinstance(self.to_uom, dict):
            key = self._column_key(info.base_name)
            for col, uom in self.to_uom.items():
                if isinstance(col, str) and self._column_key(col) == key:
                    return uom

        return None

    def _value(self, index, value):
        """Return the interpreted value of a cell."""
        if is_blank(value):
            return value
        info = self.col_info(self._columns[index])
        target = self._target_uom(info)
        return info.convert(value, target)

    def _comparison_value(self, value, col):
        """Return an interpreted value for schema min/max comparisons."""
        if is_blank(value):
            return value
        info = self.col_info(col)
        # | to_uom not used at this point
        return info.convert(value)

    def _column_key(self, name):
        base, uom = self.split_column_title_uom(name)
        return self.join_column_title_uom(base, uom).casefold()  # | column matching always case-insensitive

    def _rebuild_column_index(self):
        """Build a case-insensitive index using column base names."""
        self._base_column_index = {}

        for i, name in enumerate(self._columns):
            key = self._normalize_name(name)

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

    def _find_index(self, col):
        """Return the column index by base name, or None if not found."""
        return self._base_column_index.get(self._normalize_name(col))

    def _index(self, col):
        """Resolve a column by its case-insensitive base name."""
        idx = self._find_index(col)
        if idx is None:
            raise KeyError(f'{self.name}: unknown column: {col}')
        return idx

    @property
    def columns(self) -> list[str]:
        """Return the list of column names in the table."""
        return list(self._columns)

    def raw(self, index=None, col=None):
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

    def __len__(self):
        """Return the number of rows in the table."""
        return self.nrows

    def __iter__(self):
        """Iterate over interpreted rows as row accessors."""
        return iter(self.select(skip_blank=False, skip_header=False, strip=False, convert=True))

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

            self._refresh_column_info(idx)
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
            self._refresh_column_infos()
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
                self._refresh_column_info(idx)
                return

        raise TypeError(f'{self.name}: invalid assignment key: {key!r}')

    def to_dict(self, full=False) -> dict:
        """Return a detached qtbl-compatible {columns, data} payload."""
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
            spec.setdefault('required', True)
            spec.pop('cast', None)
            spec.pop('validator', None)
            out[col] = spec
        return out

    def row(self, index, convert=True):
        """Return the row at the given index as a row accessor."""
        return self._row_accessor(
            self._data[index],
            convert=convert,
        )

    def column(self, name, convert=True):
        """Return a column by name or index as a QList."""
        if type(name) is int:
            try:
                name = self._columns[name]
            except IndexError:
                raise IndexError(
                    f'{self.name}: column index out of range: {name}'
                ) from None

        idx = self._index(name)
        values = [row[idx] for row in self._data]

        if not convert:
            return values

        return QList([self._value(idx, value) for value in values])

    def col_info(self, name) -> ColumnInfo:
        """Return the persistent metadata object for a column."""
        return self._col_infos[self._index(name)]

    def _column_info_values(self, index):
        """Resolve metadata values for a column."""
        actual = self._columns[index]
        base, uom = self.split_column_title_uom(actual)

        col_schema = next(
            (spec for col, spec in self.schema.items()
             if self._normalize_name(col) == self._normalize_name(actual)),
            {}
        )
        col_schema = _col_spec(col_schema)
        data_type = _col_spec_type(col_schema, self.name, actual)

        if not uom:
            qty_data = self._column_qty_data(index)
            if qty_data:
                uom = qty_data[0]

        return actual, base, col_schema, data_type, uom

    def _new_column_info(self, index):
        """Create the ColumnInfo object for a column."""
        actual, base, schema, data_type, uom = self._column_info_values(index)

        return ColumnInfo(
            name=actual,
            base_name=base,
            col_schema=schema,
            data_type=data_type,
            uom=uom,
            has_uom=bool(uom),
            index=index,
        )

    def _refresh_column_info(self, index):
        """Update an existing ColumnInfo object in place."""
        actual, base, schema, data_type, uom = self._column_info_values(index)
        info = self._col_infos[index]

        info.name = actual
        info.base_name = base
        info.col_schema = schema
        info.data_type = data_type
        info.uom = uom
        info.has_uom = bool(uom)
        info.index = index

        return info

    def _refresh_column_infos(self):
        """Refresh all existing column metadata objects."""
        for index in range(self.ncols):
            self._refresh_column_info(index)

    def select(self, cols: None | list = None, where=None, convert=True, *,
               skip_blank=True, skip_header=True, strip=True, **criteria) -> list[_RowAccessor]:
        """Return selected records with optional filtering and conversion.

        Args:
            cols: Columns to return, in the given order. Defaults to all columns.
            where: Optional predicate receiving a column-aware row accessor.
                It can access columns that are not included in ``cols``.
            convert: Convert selected values using column units and ``to_uom``.
            skip_blank: Skip rows where all selected values are blank.
            skip_header: Skip repeated header rows.
            strip: Trim leading/trailing spaces from string cell values.
            **criteria: Equality conditions combined with AND.
        """
        # Resolve column indexes once.
        if cols is None:
            cols = self._columns
            col_indexes = list(range(len(cols)))
        else:
            col_indexes = [self._index(col) for col in cols]
            cols = [self._columns[i] for i in col_indexes]

        # Resolve criteria once.
        checks = [
            (self._index(col), value)
            for col, value in criteria.items()
        ]

        def cell(value):
            return value.strip() if strip and isinstance(value, str) else value

        result = []

        for row in self._data:
            # Apply equality criteria directly against the row.
            if any(cell(row[idx]) != value for idx, value in checks):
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

            # Only build a row accessor when the predicate is needed.
            if where is not None:
                if not where(self._row_accessor([cell(v) for v in row], convert=convert)):
                    continue

            # Build the result only for accepted rows.
            result.append(
                self._row_accessor(
                    [cell(v) for v in row],
                    indexes=col_indexes,
                    convert=convert,
                )
            )

        return result

    def to_map(self, key, value, unique=True):
        key_fields = [self._columns[self._index(c)] for c in _fields(key)]
        value_fields = [self._columns[self._index(c)] for c in _fields(value)]
        value_indexes = [self._index(c) for c in value_fields]

        out = []
        seen = set()

        for rec in self.select(key_fields + value_fields, convert=True):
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
                else self._row_accessor(
                    rec._row,
                    indexes=value_indexes,
                    convert=True,
                )
            )

            out.append((map_key, map_value))

        return _CaseAwareMap(out, key_func=self._key)

    def _check_key_filled(self, rec, key_fields):
        """Raise when any key cell of a record is empty."""
        if any(is_blank(rec[c]) for c in key_fields):
            raise ValueError(f'{self.name}: blank key {key_fields} in row {rec}')

    def sum_by(self, key, value) -> dict:
        """Return ``{key: total}`` summing a column per key (SQL ``SUM ... GROUP BY``).

        Rows are read like ``select``; multiple key fields form tuple keys. A blank key
        raises ``ValueError``; blank values add nothing, as in SQL ``SUM``.

        Example:
            demand.sum_by(['Period', 'Product'], 'Demand')
        """
        key_fields = [
            self._columns[self._index(col)]
            for col in _fields(key)
        ]
        value = self._columns[self._index(value)]

        out = {}
        groups = {}

        for rec in self.select(key_fields + [value], convert=True):
            self._check_key_filled(rec, key_fields)

            values = [rec[c] for c in key_fields]
            lookup_key = self._key(values)
            result_key = groups.setdefault(lookup_key, _pack_key(values))
            # | Skip blank values, as in SQL SUM; add only non-blank values.
            # | if value is a Qty, handle it appropriately (Qty+0 is ok)
            out[result_key] = out.get(result_key, 0) + (
                0 if is_blank(rec[value]) else rec[value]
            )

        return out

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

    def _schema_columns(self, check_required=True):
        """Resolve schema column names to actual table headers."""
        resolved = {}

        for col, raw in self.schema.items():
            spec = _col_spec(raw)
            idx = self._find_index(col)

            if idx is None:
                if check_required and spec.get('required', True):
                    raise ValueError(
                        f'{self.name}: missing required column: {col}'
                    )
                continue

            resolved[col] = self._columns[idx]

        return resolved

    def _prepare(self, record, schema_columns=None, check=True):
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
                    value = rec[actual_col] = deepcopy(spec['default'])
                if check:
                    if spec.get('required', True) and is_blank(value):
                        raise ValueError(f'{self.name}: {col} is required')
                    if not spec.get('nullable', True) and is_blank(value):
                        raise ValueError(f'{self.name}: {col} cannot be blank')
                if is_blank(value):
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

            if not check:
                continue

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

    def validate(self, coerce=True, raise_exception=False) -> dict:
        """Validate the table's structure, schema, and keys; return ``{'valid', 'errors'}``.

        Schema columns are required headers (unless the column is declared
        ``required: False``): they are matched case/space-insensitively
        and renamed to the schema's spelling before values are coerced and checked.
        Fully blank rows (the spare rows added in the input grid) are ignored, and
        with ``coerce=True`` they are removed from the table.
        """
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
                    rows.append(self._prepare(raw, schema_columns, check=True))
                except Exception as exc:
                    raise ValueError(f'row {i + 1}: {exc}') from exc

            if coerce:
                self._data = [[r[c] for c in self._columns] for r in rows]
                self._refresh_column_infos()

            if self.primary_key:
                self.assert_primary_key()
            if self.unique:  # list of list
                for spec in self.unique:
                    self.assert_unique(spec, ignore_blank=True)

        except Exception as exc:
            errors.append(str(exc))
        if errors and raise_exception:
            raise ValueError('; '.join(errors))
        return {'valid': not errors, 'errors': errors}

    @staticmethod
    def _normalize_name(name):
        return QTable.base_name(name).strip().casefold()

    def _vkey(self, value):
        """Return a scalar for one value or a tuple for multiple values."""
        if isinstance(value, str):
            value = value.strip()
            return value if self.case_sensitive else value.casefold()
        return value

    def _key(self, values):
        """Return a normalized scalar or composite comparison key."""
        return _pack_key([self._vkey(v) for v in values])

    @staticmethod
    def _strict_table_input_enabled():
        try:
            from qutil import QThread
            return bool(QThread.get_pref('strict_table_input', False))
        except Exception:
            return False

    @staticmethod
    def split_column_title_uom(column_name):
        text = str(column_name).strip()
        if qconst.TBL_UOM_SEP not in text:
            return text, None

        base, uom = text.split(qconst.TBL_UOM_SEP, 1)
        return base.strip(), uom.strip() or None

    @staticmethod
    def join_column_title_uom(base_name, uom):
        base_name = str(base_name).strip()
        uom = str(uom or '').strip()
        if not uom:
            return base_name
        return f'{base_name} {qconst.TBL_UOM_SEP} {uom}'

    @staticmethod
    def base_name(column_name):
        base, _ = QTable.split_column_title_uom(column_name)
        return base

    def _modify_column_renames(self, rename_map):
        """Rename columns and keep the schema and key definitions in sync."""
        if not rename_map:
            return
        rename = lambda cols: [rename_map.get(c, c) for c in cols]
        self._columns = rename(self._columns)
        self.schema = {rename_map.get(col, col): spec for col, spec in self.schema.items()}
        self.primary_key = rename(self.primary_key)
        self.unique = [rename(spec) for spec in self.unique]
        self._rebuild_column_index()

    def assert_columns(self, required_cols, optional_cols=None,
                       columns_can_grow=True, required_col_uoms=None) -> dict:
        """Validate table headers against a required/optional schema.

        Column names are matched case-insensitively. Unit suffixes are ignored during base-name matching
        and preserved during canonical renaming. Optional unit compatibility checks are performed when
        expected units are supplied.

        Args:
            required_cols: Column names that must exist.
            optional_cols: Additional allowed columns (not mandatory).
            columns_can_grow: When False (with Strict Table Input mode enabled),
                unknown columns are rejected.
            required_col_uoms: Optional ``{column: expected_uom}`` map to allow
                unitized headers like ``"Flow :: m3/hr"`` and verify unit
                compatibility.

        Returns:
            Mapping of canonical expected names to actual/resolved column names.

        Example:
            a) table.assert_columns(['Customer', 'Demand'])

            b) table.assert_columns(
                required_cols=['Project', 'Budget'],
                optional_cols=['Manager'],
                columns_can_grow=True,
                required_col_uoms={'Budget': 'USD'},
            )

        Notes:
            The method may rename columns in-place to canonical names (for
            example fixing case/spacing or preserving a validated header unit).
        """
        required_cols = _fields(required_cols)
        optional_cols = _fields(optional_cols) if optional_cols is not None else []

        required_keys = {self._normalize_name(c) for c in required_cols}
        expected_cols = required_cols + [
            c for c in optional_cols
            if self._normalize_name(c) not in required_keys
        ]
        expected_keys = {self._normalize_name(c) for c in expected_cols}

        # Resolve all headers into ColumnInfo.
        actual_meta = [
            (self.col_info(col), self._normalize_name(col))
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
            self._normalize_name(col): str(uom).strip()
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
            if self._normalize_name(col) not in lookup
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

        # Rename matched headers to canonical expected names.
        # Preserve the original header unit.
        rename_map = {}
        resolved = {}

        for col in expected_cols:
            info = lookup.get(self._normalize_name(col))
            if info is None:
                continue

            canonical = info.with_name(self.base_name(col))
            resolved[col] = canonical
            if info.name != canonical:
                rename_map[info.name] = canonical

        self._modify_column_renames(rename_map)
        return resolved

    def assert_unique(self, columns, ignore_blank=False):
        """Assert that values or combinations of values are unique.

        Values are compared per the table's ``case_sensitive`` setting.
        By default, blank values are considered as non-unique and will raise
        an error unless ``ignore_blank`` is set to True.

        Supports a single column name or multiple column names.

        Example:
            a) assert_unique('Project', ignore_blank=True)
            b) assert_unique('Item')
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

    def assert_primary_key(self):
        indexes = [self._index(col) for col in self.primary_key]

        for row_num, row in enumerate(self._data, start=1):
            values = [row[i] for i in indexes]

            if any(is_blank(v) for v in values):
                raise ValueError(
                    f'{self.name}: blank primary key '
                    f'{self.primary_key} at row {row_num}'
                )

        return self.assert_unique(self.primary_key)

    def assert_unique_pairs(self, left_col, right_col):
        """Ensure each ``(left_col, right_col)`` combination appears at most once.

        A pair with an empty side is ignored, like a unique key containing NULL.

        Returns:
            Set of normalized pair keys suitable for downstream membership checks.

        Example:
            table.assert_unique_pairs('From', 'To')
        """
        # Use assert_unique with 2 columns and ignore_blank=True to skip blank pairs
        keys = self.assert_unique([left_col, right_col], ignore_blank=True)

        # Convert list of tuples to set of tuples, case-folding the keys
        # (using _vkey for normalization, matching the old assert_unique_pairs behavior)
        normalized_keys = set()
        for key in keys:
            # key is a tuple of stripped values; case-fold for normalization
            normalized_key = tuple(self._vkey(k) for k in key)
            normalized_keys.add(normalized_key)

        return normalized_keys

    def _canonical_values(self, values, label):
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

    # def _use_canonical_spelling(self, col, canonical):
    #     """Rewrite cells that differ only by case to the canonical spelling (tolerant mode only)."""
    #     if self.case_sensitive:
    #         return
    #     idx = self._index(col)
    #     for row in self._data:
    #         if is_blank(row[idx]):
    #             continue
    #         spelling = canonical.get(self._vkey(row[idx]))
    #         if spelling is not None and str(row[idx]).strip() != str(spelling).strip():
    #             row[idx] = spelling

    def assert_allowed_values(self, column_name, allowed, label=None) -> None:
        """Ensure each non-blank value of a column is one of the ``allowed`` values.

        Use it like SQL ``column IN (...)``. Values are compared per the table's
        ``case_sensitive`` setting. When case is ignored, matching cells are
        rewritten to the spelling used in ``allowed`` so later exact lookups work.

        Example:
            cost.assert_in('From', plants + dcs, label='plants or DCs')
        """
        col = self.assert_columns([column_name]).get(column_name, column_name)
        canonical = self._canonical_values(allowed, label or 'the allowed values')
        found = {self._vkey(v): str(v).strip() for v in self.column(col) if not is_blank(v)}
        unknown = sorted(key for key in found if key not in canonical)
        if unknown:
            raise ValueError(
                f"{self.name} '{col}' has value(s) not found in {label or 'the allowed values'}: "
                f"{', '.join(found[key] for key in unknown[:10])}"
            )
        # self._use_canonical_spelling(col, canonical)

    def assert_foreign_key(self, parent, child_col, parent_col):
        """Ensure each non-blank child value exists in the parent value set.

        Use this for foreign-key style checks between two input tables.
        Values are compared per this (child) table's ``case_sensitive`` setting.
        When case is ignored, the child column is rewritten to the parent's
        spelling (the parent table is never changed).

        Example:
            child_table.assert_foreign_key(
                parent=parent_table,
                child_col='Project',
                parent_col='Project',
            )
        """
        parent_col = parent.assert_columns([parent_col]).get(parent_col, parent_col)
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
                right_values=destinations,
            )
        """
        observed_pairs = self.assert_unique_pairs(left_col, right_col)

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

        resolved = self.assert_columns([left_col, right_col])
        # self._use_canonical_spelling(resolved.get(left_col, left_col), left_lookup)
        # self._use_canonical_spelling(resolved.get(right_col, right_col), right_lookup)

    def assert_columns_match_domain(self, master, master_value_col,
                                    matrix_reserved_cols=None,
                                    require_master_in_matrix=True,
                                    require_matrix_in_master=True) -> dict:
        """Validate matrix value-columns against a master key list.

        Typical use: matrix table where dynamic columns represent entities listed
        as row values in a master table key column (for example cost matrix
        columns vs facility master Location values). Column headers are compared
        to the master values per this table's ``case_sensitive`` setting;
        ``matrix_reserved_cols`` are fixed column names, matched case-insensitively.

        Returns:
            Dict containing canonical ``master_values`` and ``renamed_columns``
            applied to the matrix table.

        Example:
            matched = matrix.assert_columns_match_domain(
                master=facility,
                master_value_col='Location',
                matrix_reserved_cols=['Location', 'Demand'],
            )
        """
        matrix_reserved_cols = matrix_reserved_cols or []
        master_resolved = master.assert_columns([master_value_col])
        master_col_name = master_resolved.get(master_value_col, master_value_col)

        # Master domain values.
        master_values = [
            str(value).strip()
            for value in master.column(master_col_name)
            if not is_blank(value)
        ]

        master_lookup = {}

        for value in master_values:
            key = self._vkey(value)

            if key in master_lookup:
                raise ValueError(
                    f"Duplicate values in {master.name} '{master_col_name}': "
                    f"{master_lookup[key]}, {value}"
                )

            master_lookup[key] = value

        # Resolve matrix headers, excluding reserved columns.
        reserved_keys = {
            self._normalize_name(col)
            for col in _fields(matrix_reserved_cols)
        } if matrix_reserved_cols else set()

        matrix_lookup = {}

        for col in self.columns:
            info = self.col_info(col)

            if self._normalize_name(info.base_name) in reserved_keys:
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
                    f"Values from {master.name} '{master_col_name}' must exist as columns in "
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
                    f"{master.name} '{master_col_name}'. Unknown column(s): {', '.join(unknown)}"
                )

        rename_map = {}

        for key, info in matrix_lookup.items():
            if key not in master_lookup:
                continue

            canonical = info.with_name(master_lookup[key])
            if info.name != canonical:
                rename_map[info.name] = canonical

        self._modify_column_renames(rename_map)

        return {
            'master_values': list(master_lookup.values()),
            'renamed_columns': rename_map,
        }

    def to_qdf(self):
        """Return qCalc's restricted qdf facade (never a raw DataFrame); safe for user calculators."""
        return qdf(self.to_dict())

    def to_df(self):
        """Return a new pandas DataFrame of the table (trusted, built-in calculators only).

        The method name is on the ``dangerous_attributes`` blocklist, so user
        calculators cannot call it; they use ``to_qdf()`` instead.

        Unlike ``data`` and ``to_dict()``, the frame's cells are the table's own
        objects (no deep copy); do not mutate cell objects of the returned frame.
        """
        return pd.DataFrame(self._data, columns=self._columns)

    def copy(self, deep=False):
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
        obj.to_uom = deepcopy(self.to_uom)
        obj._rebuild_column_index()

        return obj

    def _converters(self, columns=None):
        """Return (ColumnInfo, target unit) pairs for selected columns."""
        columns = self._columns if columns is None else columns

        result = []
        for col in columns:
            info = self.col_info(col)
            result.append((info, self._target_uom(info)))

        return result

    def converted(self) -> 'QTable':
        """Convert table values to unit-aware Qty objects in place.

        Date/time and numeric strings are also converted.

        Column units are used by default. Optional target units specified
        through ``to_uom`` are applied during conversion.

        Column headers remain unchanged.
        """
        converters = self._converters()
        data = [
            [
                info.convert(value, target) if not is_blank(value) else value
                for (info, target), value in zip(converters, row)
            ]
            for row in self._data
        ]
        self._data = data
        self._refresh_column_infos()
        return self

    def _column_qty_data(self, index, unit_hint=None):
        """Return (unit, parsed Qty values) if the column contains consistent quantities."""
        unit = unit_hint or ''
        qtys = [None] * self.nrows
        has_qty = False

        for i, row in enumerate(self._data):
            value = row[index]

            if is_blank(value):
                continue

            try:
                qty = value if isinstance(value, Qty) else (
                    Qty.parse(value.strip()) if isinstance(value, str) else None
                )
            except (ValueError, TypeError):
                return None

            if qty is None:
                return None

            qtys[i] = qty
            has_qty = True

            uom = str(qty.uom).strip()
            if uom:
                if not unit:
                    unit = uom
                elif uom != unit:
                    return None

        return (unit, qtys) if has_qty else None

    def normalized(self, formatter=None) -> 'QTable':
        """Normalize table values and headers in place.
        Qty columns become scalar values with units in their titles.

        A column converts only when every non-blank cell is a ``Qty`` or a qty
        string such as ``'2 m'`` (parsed with ``Qty.parse``) and all its values
        share one unit; the column is then replaced by its scalar values and
        renamed to ``'<name> | <unit>'``. Blank cells (None, NaN, whitespace-only
        strings) are ignored and kept as they are; other columns pass through
        unchanged.

        With ``formatter`` (a callable such as ``QFormatter().df``), every
        non-blank cell is string-formatted for display, converted values using
        ``formatter(value, unit_hint=<unit>, val_only=True)``.
        """
        qty_cols = {}  # column index -> (unit, [Qty | None] per row)
        for j, col in enumerate(self._columns):
            _, header_uom = self.split_column_title_uom(col)
            qty_data = self._column_qty_data(j, unit_hint=header_uom)

            if qty_data:
                qty_cols[j] = qty_data

        if not qty_cols and formatter is None:
            return self

        columns = []
        for j, col in enumerate(self._columns):
            entry = qty_cols.get(j)
            if entry and entry[0]:
                columns.append(
                    QTable.join_column_title_uom(self.base_name(col), entry[0])
                )
            else:
                columns.append(col)

        rows = []
        for i, row in enumerate(self._data):
            out_row = []
            for j, value in enumerate(row):
                entry = qty_cols.get(j)
                if entry:
                    qty = entry[1][i]
                    if qty is None:
                        out_row.append(value)
                    elif formatter is not None:
                        out_row.append(formatter(qty.val, unit_hint=entry[0], val_only=True))
                    else:
                        out_row.append(qty.val)
                elif formatter is None or is_blank(value):
                    out_row.append(value)
                else:
                    out_row.append(formatter(value))
            rows.append(out_row)

        keys = [self._column_key(col) for col in columns]
        if len(keys) != len(set(keys)):
            raise ValueError(
                f'{self.name}: normalization produces duplicate column names'
            )
        self._columns = columns
        self._data = rows
        self._rebuild_column_index()
        return self

    @staticmethod
    def payload(value) -> dict | None:
        """Return a ``{'columns', 'data', ...}`` dict from a posted JSON string, DataFrame or qtbl, else None."""
        if isinstance(value, str):
            try:
                value = json.loads(value)
            except ValueError:
                return None
        if isinstance(value, list) and value and all(isinstance(r, dict) for r in value):
            value = pd.DataFrame(value)
        if isinstance(value, pd.DataFrame):
            return {'columns': [str(c) for c in value.columns],
                    'data': [["" if pd.isna(c) else c for c in row] for row in value.values.tolist()]}
        if is_qtbl(value):
            return dict(value, columns=list(value['columns']), data=[list(r) for r in value['data']])
        return None

    def _apply(self, func, values, args=None):
        if args is None:
            return [func(value) for value in values]

        if isinstance(args, str):
            args = [args] * len(values)
        else:
            args = list(args)

        if len(args) != len(values):
            raise ValueError(
                f'{self.name}: expected {len(values)} arguments, got {len(args)}'
            )

        return [
            func(value, arg)
            for value, arg in zip(values, args)
        ]

    def apply_row(self, index, func, args=None):
        results = self._apply(func, self._data[index], args)
        self._data[index] = results
        self._refresh_column_infos()
        return self

    def _column_values(self, expression, *args, **kwargs):
        """Calculate column values from a formula, callable, or iterable."""

        if isinstance(expression, str):
            if args:
                raise TypeError('Formula expressions do not accept positional arguments')
            return self.formula(expression, **kwargs)

        if callable(expression):
            results = []

            # Validate row-wise arguments first.
            for key, value in kwargs.items():
                if isinstance(value, (list, tuple)) and len(value) != self.nrows:
                    raise ValueError(
                        f'{self.name}: argument "{key}" expected '
                        f'{self.nrows} values, got {len(value)}'
                    )

            for i, row in enumerate(self._data):
                record = self._row_accessor(row)

                row_kwargs = {
                    key: value[i] if isinstance(value, (list, tuple)) else value
                    for key, value in kwargs.items()
                }

                results.append(expression(record, *args, **row_kwargs))

            return results

        if args or kwargs:
            raise TypeError('Arguments are only supported with formulas or callables')

        if isinstance(expression, (str, bytes, bytearray)):
            raise TypeError('Expected a formula, callable, or iterable of values')

        try:
            return list(expression)
        except TypeError:
            raise TypeError(
                'Expected a formula, callable, or iterable of values'
            ) from None

    def add_column(self, name, expression, *args, position=None, **kwargs):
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
        key = self._normalize_name(name)
        if key in self._base_column_index:
            raise ValueError(f'{self.name}: column already exists: {name}')

        if position is None:
            position = self.ncols

        if type(position) is not int:
            raise TypeError('position must be an integer or None')
        position = max(0, min(position, self.ncols))

        # Calculate before modifying the table.
        new_values = self._column_values(expression, *args, **kwargs)

        if len(new_values) != self.nrows:
            raise ValueError(
                f'{self.name}: expected {self.nrows} values, '
                f'got {len(new_values)}'
            )

        self._columns.insert(position, name)

        for row, value in zip(self._data, new_values):
            row.insert(position, value)

        # Create metadata for the new column.
        new_info = self._new_column_info(position)

        # Insert it while preserving existing ColumnInfo objects.
        self._col_infos.insert(position, new_info)

        # Update indexes of columns following the insertion.
        for i in range(position + 1, self.ncols):
            self._col_infos[i].index = i

        # Rebuild only the name-to-index lookup.
        self._base_column_index = {
            self._normalize_name(col): i
            for i, col in enumerate(self._columns)
        }

        return self

    def modify_column(self, name, expression, *args, **kwargs):
        """Recalculate an existing column using a formula or callable.

        Args:
            name: Existing column name.
            expression: Formula string, callable, or iterable of values.
            *args: Positional arguments passed to a callable.
            **kwargs:
                Formula: Variable-to-column mappings.
                Callable: Keyword arguments passed to the function.

        Returns:
            self
        """
        idx = self._index(name)

        # Calculate before modifying the table.
        new_values = self._column_values(expression, *args, **kwargs)

        if len(new_values) != self.nrows:
            raise ValueError(
                f'{self.name}: expected {self.nrows} values, '
                f'got {len(new_values)}'
            )

        for row, value in zip(self._data, new_values):
            row[idx] = value
        self._refresh_column_info(idx)
        return self

    def formula(self, expression, skip_blank=True, **variables):
        """Evaluate an expression for each row and return a list of results.

        Variables can reference columns using col(), contain row-wise
        lists/tuples, or contain constant values.
        """
        if type(skip_blank) is not bool:
            raise TypeError('skip_blank must be a bool')

        columns = {}
        row_values = {}
        constants = {}

        for var, value in variables.items():
            if isinstance(value, ColumnRef):
                info, target = self._converters([value.name])[0]
                columns[var] = (info.index, info, target)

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
                local_vars[var] = (
                    info.convert(cell, target)
                    if not is_blank(cell) else cell
                )

            results.append(
                safe_eval(expression, safe_locals=local_vars)
            )

        return results

    def total(self, cols=None):
        """Return totals for one or more columns."""
        single = isinstance(cols, str)

        if single:
            cols = [cols]
        elif cols is None:
            cols = self.columns
        else:
            cols = list(cols)

        result = {}

        for col in cols:
            idx = self._index(col)
            name = self.columns[idx]

            values = [
                self._value(idx, row[idx])
                for row in self._data
                if not is_blank(row[idx])
            ]

            try:
                result[name] = sum(values)
            except TypeError:
                continue

        if single:
            return next(iter(result.values()), 0)

        return result

    def transpose(self, col_title="Attribute", row_title="Record", max_rows=10):
        """Transpose rows into columns, using title as the first column header.

        The number of rows must be less than max_rows.
        """
        max_rows = min(max_rows, len(self._data), qconst.TABLE_MAX_COLS - 1)
        max_rows = max(max_rows, 0)
        if type(max_rows) is not int or max_rows < 0:
            raise ValueError('max_rows must be a positive integer')

        if self.nrows > max_rows:
            raise ValueError(
                f'{self.name}: cannot transpose {self.nrows} rows; '
                f'must be <= {max_rows}'
            )

        # Work on a detached copy so the original table remains unchanged.
        source = QTable(
            self.to_dict(),
            schema=self.schema,
            name=self.name,
            validate=False,
            case_sensitive=self.case_sensitive,
        )
        source.to_uom = deepcopy(self.to_uom)
        source.converted()

        columns = (
            [col_title] + ([row_title] if source.nrows == 1
                           else [f'{row_title} {i}' for i in range(1, self.nrows + 1)])
        )

        data = [
            [source.col_info(col).base_name] + list(source.column(i))
            for i, col in enumerate(source.columns)
        ]

        return QTable(
            {'columns': columns, 'data': data},
            name=self.name,
            validate=False,
            case_sensitive=self.case_sensitive,
        )
