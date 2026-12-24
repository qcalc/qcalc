# SPDX-License-Identifier: MIT
# Copyright (c) 2026
# Responsibility: Resolve column references, row lookups and unit-aware table headings.

import re
import qconst
from datetime import date, datetime, time as dt_time
from .qd_datetime import QDateTime
from collections.abc import Mapping
from dataclasses import dataclass
from .qd_data import qconvert
from .qc_qty import Qty
from .qb_qlist import QList

type ColID = str | int
_TYPE_NAMES = {'int': int, 'float': float, 'str': str, 'bool': bool,
               'date': date, 'datetime': datetime, 'time': dt_time, 'qty': Qty, 'qdt': QDateTime}
_TYPE_LABELS = {int: 'int', float: 'float', str: 'str', bool: 'bool',
                date: 'date', datetime: 'datetime', dt_time: 'time', Qty: 'qty', QDateTime: 'qdt'}
_SPEC_SET = {'type', 'cast', 'column_required', 'value_required', 'max', 'min', 'choices',
             'default', 'max_length', 'validator', 'strip'}  # set
_NAME_ALIASES = {'minimum': 'min', 'maximum': 'max', 'quantity': 'qty'}


@dataclass(frozen=True)
class ColumnRef:
    name: str


def cref(name):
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

    def __init__(self, table, row, indexes=None):
        self._table = table
        self._row = tuple(row)
        self._indexes = (
            list(range(table.ncols)) if indexes is None else list(indexes)
        )
        self._index_set = set(self._indexes)

    def __getitem__(self, col: ColID):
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

        return self._row[idx]

    def keys(self):
        columns = self._table._columns
        return [columns[i] for i in self._indexes]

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
        return QList.from_converted(self.values())


@dataclass
class ColumnInfo:
    """Metadata for a resolved column name with unit awareness.

    This dataclass is returned by ``col_info()`` method and provides
    type-safe access to column metadata including name, base name,
    unit, and column index.

    Example:
        >>  qt.col_info('Quantity')

    Typical output:
        ColumnInfo(name='Quantity | kg', base_name='Quantity', uom='kg', index=0)
    """
    name: str  # actual column name in the table
    base_name: str  # base name after stripping UOM
    col_schema: dict  # column schema
    data_type: type | None = None
    uom: str | None = None  # unit string, None if no unit
    index: int = 0  # column index

    def __repr__(self):
        return f"ColumnInfo(name={self.name!r}, base={self.base_name!r}, uom={self.uom!r})"

    def to_dict(self):
        """Return column metadata as a dictionary."""
        return {
            'name': self.name,
            'base_name': self.base_name,
            'col_schema': dict(self.col_schema),
            'data_type': self.data_type,
            'uom': self.uom,
            'index': self.index,
        }

    @property
    def has_uom(self):
        return bool(self.uom)

    def convert(self, value, to_uom=None, data_type=None):
        """Convert a value using the column unit and optional target unit."""
        if isinstance(value, Qty):
            qc = value
        else:
            typ = self.data_type if data_type is None else data_type
            qc = qconvert(value, self.uom, data_type=typ)

        if to_uom and isinstance(qc, Qty):
            qc = Qty(qc, to_uom)

        return qc

    def with_name(self, base_name):
        """Return the canonical header, preserving the existing unit."""
        if self.has_uom:
            return join_column_title_uom(base_name, self.uom)
        return base_name


def join_column_title_uom(base_name, uom):
    base = str(base_name).strip()
    unit = str(uom or '').strip()
    return f'{base} {qconst.TBL_UOM_SEP} {unit}' if unit else base


def split_column_title_uom(column_name):
    base, sep, uom = str(column_name).partition(qconst.TBL_UOM_SEP)
    return base.strip(), uom.strip() or None


def _pack_key(values):
    """Return a scalar for one value or a tuple for multiple values."""
    return values[0] if len(values) == 1 else tuple(values)


def _col_spec(raw):
    return {'type': raw} if not isinstance(raw, dict) else dict(raw)


def _col_spec_type(spec, name='table', col=''):
    """Return the Python type of schema spec (``type`` may be a JSON type name)."""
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


def _fields(value: ColID | list[ColID]):
    """Normalize a column or list of columns into a list."""
    return [value] if isinstance(value, ColID.__value__) else list(value)


def _trimmed(fields):
    """Strip padding from column-name references so they match trimmed table headers."""
    return [f.strip() if isinstance(f, str) else f for f in fields]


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
