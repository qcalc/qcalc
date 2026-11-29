# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha

import operator
from .qc_qty import Qty
from .qd_data import str2val

__all__ = ['QList', 'qconvert']


def qconvert(x, uom=None, data_type=None):
    """Convert recognizable text into a calculator value.

    Numeric, quantity, date, and time text is converted to the corresponding
    value. Other text is returned with surrounding whitespace removed, and
    non-text input is returned unchanged.
    """
    if data_type == str:  # 2 -> '2'
        return str(x)
    if data_type == Qty:
        return Qty(x) if uom is None else Qty(x, uom)

    if uom is None:
        if not isinstance(x, str):  # 5 or Qty or date or bool
            return x

        q = Qty.parse(x)  # '5ft'
        if q is not None:
            return q

        return str2val(x, data_type=data_type)  # date string, val string
    else:
        q = Qty.parse(f'{x} {uom}')  # '5', 'ft' or 5, 'ft'
        if q is not None:
            return q

        q = Qty.parse(x, uom)  # '5ft', 'inch'
        if q is not None:
            return q
        else:
            raise TypeError(f"Error (QC): Can't convert '{x}' to '{uom}'")


class QList(list):
    """Create a list whose items can be used in calculator expressions.

    Numeric, quantity, date, and time strings are converted when the list is
    created. Operations return a new ``QList`` and leave the original unchanged.
    Apply an operation to every item, or supply another list or tuple of the
    same length to combine corresponding items.

    Examples:
        ``QList(['2 m', '30 cm']).sum()``
        ``QList([1, 2]).add(10)``
    """

    def __init__(self, values=(), uom=None):
        if isinstance(values, (str, bytes, dict)):
            raise TypeError("QList expects a list, tuple or other iterable of values")
        if uom is not None:
            if not all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in values):
                raise TypeError("All elements must be numbers")

        super().__init__(qconvert(x, uom) for x in values)

    def sum(self):
        """Sum the items. Returns ``0`` for an empty list."""
        if not self:
            return 0

        total = self[0]
        for value in self[1:]:
            total = total + value
        return total

    def apply(self, op):
        """Apply a unary function to every item."""
        if not callable(op):
            raise TypeError("apply() expects a callable operator function")
        return QList(op(x) for x in self)

    def binary(self, other, op, reverse=False):
        """Apply ``op(item, other)`` element-wise (``op(other, item)`` if ``reverse``).

        ``other`` is either a list/tuple with the same length or a single value.
        """
        if not callable(op):
            raise TypeError("binary() expects a callable operator function")

        if isinstance(other, (list, tuple)):
            if len(other) != len(self):
                raise ValueError("Operands must have the same length.")
            others = [qconvert(y) for y in other]
        else:
            others = [qconvert(other)] * len(self)

        if reverse:
            return QList(op(y, x) for x, y in zip(self, others))
        return QList(op(x, y) for x, y in zip(self, others))

    def add(self, other):
        """Add a value or a list element-wise."""
        return self.binary(other, operator.add)

    def sub(self, other):
        """Subtract a value or a list element-wise."""
        return self.binary(other, operator.sub)

    def mul(self, other):
        """Multiply by a value or a list element-wise."""
        return self.binary(other, operator.mul)

    def div(self, other):
        """Divide by a value or a list element-wise."""
        return self.binary(other, operator.truediv)
