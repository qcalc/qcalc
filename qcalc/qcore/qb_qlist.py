# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha
# Responsibility: Provide list operations and unit conversion for calculator values.

import operator
from .qd_data import qconvert, is_blank
from qutil import safe_eval

__all__ = ['QList', 'qconvert']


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

    def __init__(self, values=(), uom=None, data_type=None):
        if isinstance(values, (str, bytes, dict)):
            raise TypeError("QList expects a list, tuple or other iterable of values")

        if uom is not None:
            if not all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in values):
                raise TypeError("All elements must be numbers")

        super().__init__(qconvert(x, uom=uom, data_type=data_type) for x in values)

    @classmethod
    def from_converted(cls, values):
        """Create a QList from already converted values."""
        obj = cls.__new__(cls)
        list.__init__(obj, values)
        return obj

    def modify(self, expression, *args, skip_blank=True, **kwargs) -> None:
        """Modify each item using a formula or callable."""
        values = self.formula(
            expression, *args, skip_blank=skip_blank, **kwargs
        )
        self[:] = values

    def formula(self, expression, *args, skip_blank=True, **kwargs) -> list:
        """Evaluate a formula or callable for each item.

        For string expressions, ``x`` represents the current item.
        For callables, the current item is passed as the first argument.

        Keyword arguments can contain lists/tuples of row-wise values or
        constant values. Positional arguments are passed to callables.

        Blank items are skipped when ``skip_blank=True``, producing None.
        """
        if type(skip_blank) is not bool:
            raise TypeError('skip_blank must be a bool')

        if not isinstance(expression, str) and not callable(expression):
            raise TypeError('expression must be a string or callable')

        if isinstance(expression, str) and args:
            raise TypeError('Positional arguments are only supported with callables')

        row_values = {}
        constants = {}

        for var, value in kwargs.items():
            if not isinstance(var, str) or not var.isidentifier() or var == 'x':
                raise ValueError(f'Invalid or reserved variable name: {var}')

            if isinstance(value, (list, tuple)):
                if len(value) != len(self):
                    raise ValueError(
                        f'Argument "{var}" expected '
                        f'{len(self)} values, got {len(value)}'
                    )
                row_values[var] = value
            else:
                constants[var] = value

        results = []

        for i, x in enumerate(self):
            if skip_blank and is_blank(x):
                results.append(None)
                continue

            local_kwargs = constants.copy()
            local_kwargs.update({
                var: values[i]
                for var, values in row_values.items()
            })

            try:
                if callable(expression):
                    result = expression(x, *args, **local_kwargs)
                else:
                    local_vars = {'x': x, **local_kwargs}
                    result = safe_eval(expression, safe_locals=local_vars)

            except Exception as exc:
                raise type(exc)(
                    f'Error evaluating formula at index {i}: {exc}'
                ) from exc

            results.append(result)

        return QList.from_converted(results)

    # Binary methods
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
            return QList.from_converted(
                op(y, x) if not (is_blank(x) and is_blank(x)) else None
                for x, y in zip(self, others))
        return QList.from_converted(
            op(x, y) if not (is_blank(x) and is_blank(x)) else None
            for x, y in zip(self, others))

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

    def _nonblank(self):
        return [x for x in self if not is_blank(x)]

    # Aggregate methods
    def sum(self):
        """Sum non-blank values. Returns 0 for an empty list."""
        values = self._nonblank()
        if not values:
            return 0

        total = values[0]
        for value in values[1:]:
            total = total + value
        return total

    def count_nonblank(self):
        """Count non-blank values."""
        return sum(not is_blank(x) for x in self)

    def count_all(self):
        """Count all items, including blanks."""
        return len(self)

    def mean(self):
        """Return arithmetic mean of non-blank values."""
        values = self._nonblank()
        return sum(values) / len(values) if values else None

    def min(self):
        """Return minimum non-blank value."""
        values = self._nonblank()
        return min(values) if values else None

    def max(self):
        """Return maximum non-blank value."""
        values = self._nonblank()
        return max(values) if values else None

    def first(self):
        """Return first non-blank value."""
        return next((x for x in self if not is_blank(x)), None)

    def last(self):
        """Return last non-blank value."""
        return next(
            (x for x in reversed(self) if not is_blank(x)), None
        )

    def median(self):
        """Return median of non-blank values."""
        values = sorted(self._nonblank())
        n = len(values)

        if not n:
            return None

        mid = n // 2
        if n % 2:
            return values[mid]

        return (values[mid - 1] + values[mid]) / 2

    def unique(self):
        """Return unique non-blank values, preserving order."""
        values = []

        for x in self:
            if not is_blank(x) and x not in values:
                values.append(x)

        return QList.from_converted(values)

    def product(self):
        """Multiply non-blank values. Returns 1 for an empty list."""
        result = 1
        for x in self._nonblank():
            result *= x
        return result

    def stdev(self):
        """Return sample standard deviation of non-blank values.

        Returns None when fewer than two non-blank values exist.
        """
        values = self._nonblank()
        n = len(values)

        if n < 2:
            return None

        avg = sum(values) / n
        variance = sum((x - avg) ** 2 for x in values) / (n - 1)

        return variance ** 0.5

    def pstdev(self):
        """Return population standard deviation of non-blank values."""
        values = self._nonblank()
        n = len(values)

        if not n:
            return None

        avg = sum(values) / n
        variance = sum((x - avg) ** 2 for x in values) / n

        return variance ** 0.5
