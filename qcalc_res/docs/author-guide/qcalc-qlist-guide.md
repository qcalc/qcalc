# qCalc Author Guide: `QList`

`QList` is a list-like container for calculator values. It converts
recognizable strings to numeric values, quantities, dates, or times, and
provides element-wise operations, formulas, and blank-aware aggregation.

For unit-bearing scalar values, see the [Qty author guide](qcalc-qty-guide.md).
For tabular calculations, see the [QTable author guide](qcalc-qtable-guide.md).

## 1. Creating a QList

Import `QList` from `qcore`:

```python
from qcore import QList

values = QList(['2', '3', '4'])
# QList behaves like [2, 3, 4]
```

The constructor accepts an iterable. Recognizable strings are converted;
other text is retained as trimmed text:

```python
QList(['2', '3.5', '2 m', '2025-01-01', 'note'])
```

You can provide a unit to interpret numeric values as quantities:

```python
weights = QList([2, 3, 4], uom='kg')
```

With `uom=...`, every input item must be a number (not a boolean). A
string, bytes value, or dictionary cannot be passed as the values
iterable. Use a list or tuple for a sequence.

## 2. Element-wise arithmetic

Use `.add()`, `.sub()`, `.mul()`, or `.div()` to apply an operation to
each value. The second operand can be a scalar or a same-length list or
tuple:

```python
values = QList([1, 2, 3])

values.add(10)          # [11, 12, 13]
values.mul([2, 3, 4])   # [2, 6, 12]
values.div(2)           # [0.5, 1.0, 1.5]
```

The original list is not changed. Results are returned as `QList`.
Unequal operand lengths raise `ValueError`.

Quantity values retain unit-aware arithmetic:

```python
lengths = QList(['2 m', '30 cm'])
lengths.add('1 m')  # [3 m, 1.3 m]
```

## 3. Formulas

`.formula(expression, ...)` evaluates a string expression or callable
for every item and returns a new `QList`.

For a string expression, `x` is the current item:

```python
values = QList([1, 2, 3])

values.formula('x * 10')  # [10, 20, 30]
values.formula('x + offset', offset=5)  # [6, 7, 8]
```

Keyword arguments may be constants or row-wise lists/tuples. Row-wise
arguments must have the same length as the `QList`:

```python
values.formula(
    'x * factor',
    factor=[2, 3, 4],
)
```

A callable receives the current value first. Additional positional and
keyword arguments are supported:

```python
values.formula(lambda x, factor: x * factor, 10)
values.formula(lambda x, factor=1: x * factor, factor=2)
```

With the default `skip_blank=True`, blank items produce `None` without
calling the expression. Set `skip_blank=False` to evaluate them:

```python
values = QList([2, None, 4])
values.formula('x * 2')  # [4, None, 8]
values.formula('x or 0', skip_blank=False)  # [4, 0, 8]
```

Use `.modify()` to replace the contents in place with formula results:

```python
values.modify('x + 1')
values.modify(lambda x: x * 2)
```

`.modify()` returns `None`; the `QList` itself is updated. Formula
failures raise an error with the item index, and invalid input is not
silently treated as a successful result.

## 4. Aggregation and summary methods

Aggregates ignore blank values unless otherwise noted:

```python
values = QList([1, 2, None, 3])

values.sum()            # 6
values.mean()           # 2.0
values.median()         # 2
values.min()            # 1
values.max()            # 3
values.product()        # 6
values.stdev()          # sample standard deviation
values.pstdev()         # population standard deviation
```

Empty-input results differ by method:

- `sum()` returns `0`; `product()` returns `1`.
- `mean()`, `median()`, `min()`, `max()`, `first()`, and `last()` return
  `None` when there is no nonblank value.
- `stdev()` returns `None` with fewer than two nonblank values;
  `pstdev()` returns `None` when there are no nonblank values.

Use `count_nonblank()` and `count_all()` to count values:

```python
values.count_nonblank()
values.count_all()
```

`unique()` returns the first occurrence of each nonblank value, in order:

```python
QList(['A', 'B', 'A', None, '']).unique()  # ['A', 'B']
```

## 5. Indexing and list behavior

`QList` inherits Python list behavior for iteration and indexing:

```python
values = QList([10, 20, 30])

values[0]
values[-1]
for value in values:
    ...
```

The constructor converts input values, but ordinary list mutation
methods inherited from `list` do not automatically convert values added
later. Use `.add()` or `.formula()` when you need value conversion or
element-wise calculation.

## 6. Unit-aware sequences

`QList` can contain `Qty` values. Element-wise arithmetic delegates to
the quantity operations, so compatible units convert as needed and
incompatible operations raise errors:

```python
lengths = QList(['1 m', '50 cm', '2 m'])

lengths.sum()  # 3.5 m
lengths.mean() # average length
```

For numeric inputs with one shared unit, provide `uom` when constructing
the list:

```python
weights = QList([10, 20, 30], uom='kg')
weights.sum()  # Qty sum in kg
```

## 7. Quick reference

| API | Purpose |
|---|---|
| `QList(values, uom=None, data_type=None)` | Convert and store values from an iterable |
| `.add(other)` | Element-wise addition |
| `.sub(other)` | Element-wise subtraction |
| `.mul(other)` | Element-wise multiplication |
| `.div(other)` | Element-wise division |
| `.binary(other, op, reverse=False)` | Apply a custom element-wise operator |
| `.formula(expression, ..., skip_blank=True)` | Evaluate a string formula or callable for each item |
| `.modify(expression, ...)` | Replace values in place using a formula or callable |
| `.sum()`, `.product()` | Sum or multiply nonblank values |
| `.mean()`, `.median()` | Compute mean or median of nonblank values |
| `.min()`, `.max()` | Find minimum or maximum nonblank value |
| `.stdev()`, `.pstdev()` | Sample or population standard deviation |
| `.count_nonblank()`, `.count_all()` | Count nonblank values or all items |
| `.first()`, `.last()` | Get first or last nonblank value |
| `.unique()` | Return unique nonblank values in first-seen order |
