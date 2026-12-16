# qCalc Author Guide: `Qty`

`Qty` represents a numeric value together with a unit. Use it to parse
quantity inputs, perform dimension-aware calculations, convert results,
and return values with clear units.

For table columns with unitized headers, see the
[QTable author guide](qcalc-qtable-guide.md). For element-wise operations
and aggregates over sequences, see the [QList author guide](qcalc-qlist-guide.md).

## 1. Importing and creating quantities

In a Python calculator, import `Qty` from `qcore`:

```python
from qcore import Qty

distance = Qty('2.5 km')
```

`Qty` accepts a quantity string, a number and a unit, or another `Qty`:

```python
Qty('2.5 kg')
Qty(2.5, 'kg')
Qty(Qty('2.5 kg'))
```

You can request a target unit at construction:

```python
Qty(1, 'yd', 'ft')       # 3 ft
Qty('1 yd', 'ft')        # 3 ft
Qty(Qty('1 yd'), 'ft')   # 3 ft
```

In qCalc calculator expressions, `q` is an alias for `Qty`:

```python
q('2 m') + q('30 cm')
```

In ordinary Python code, prefer the explicit `Qty(...)` name unless you
have defined the `q` alias yourself.

## 2. Reading a quantity

Use `.val` for the numeric value and `.uom` for its unit name:

```python
length = Qty('2.5 m')

length.val   # 2.5
length.uom   # 'm'
str(length)  # '2.5 m'
```

Use `.category()` for its dimension code and readable category:

```python
Qty('2.5 m').category()
```

The numeric value may be `None` for a unit-bearing placeholder; see
[Missing values](#7-missing-values).

## 3. Unit-aware arithmetic and comparisons

Addition and subtraction require compatible units. The result uses a
compatible unit, typically the left operand's unit:

```python
distance = Qty('10 m') + Qty('50 cm')  # 10.5 m
remaining = Qty('2 km') - Qty('300 m') # 1.7 km
```

Multiplication and division combine units. Multiplication or division by
a plain number scales the quantity:

```python
area = Qty('3 m') * Qty('4 m')  # 12 m^2
speed = Qty('100 m') / Qty('10 s')  # 10 m/s
double = Qty('5 kg') * 2  # 10 kg
```

When the resulting unit is dimensionless, arithmetic returns a plain
number:

```python
fraction = Qty('50 cm') / Qty('1 m')  # 0.5
```

Powers and square roots adjust the unit as well as the value:

```python
area = Qty('3 m') ** 2
length = area.sqrt()
```

Comparisons work across compatible units:

```python
Qty('1 m') == Qty('100 cm')  # True
Qty('2 km') > Qty('500 m')   # True
```

Arithmetic and ordered comparisons between incompatible dimensions raise
an error. Equality with an incompatible quantity returns `False`.

Temperature units with offsets receive special handling. Adding or
subtracting a zero-offset temperature interval to or from a temperature
point preserves the point's unit; subtracting two offset temperature
points produces an interval in the corresponding base temperature unit.
Use explicit conversion and domain rules when doing temperature
calculations.

## 4. Converting units

`.to(unit)` returns a converted quantity and leaves the original
unchanged:

```python
distance = Qty('1.5 km')
distance_m = distance.to('m')  # 1500 m
```

The conversion unit may be a unit name or a unit object. `.is_compatible()`
checks whether conversion is possible:

```python
distance.is_compatible('ft')  # True
distance.is_compatible('s')   # False
```

Use `.in_units_of()` to convert to one unit or split a quantity across
several units:

```python
Qty('1 yd').in_units_of('ft')          # Qty in feet
Qty('1 ft, 6 inch').in_units_of('ft', 'inch')
```

For a readable string representation, use `.as_units()` (or its alias
`.as_()`). For a list of independent `Qty` conversions, use
`.to_units()`:

```python
Qty('12 ft/s').as_units('yd/s')             # Qty in yd/s
Qty('12 ft/s').as_units('yd/s, inch/s')     # readable text
Qty('12 ft/s').to_units('yd/s, inch/s')     # list of Qty objects
```

Other unit-system helpers return new quantities:

```python
q = Qty('12 ft/s')

q.si()
q.mks()  # equivalent to si()
q.fps()
q.cgs()
q.in_base_units()
```

`.base` returns the numeric value expressed in qCalc base units.

## 5. Parsing and classifying input

Use `.parse()` when invalid text should produce `None`, and `.is_valid()`
to check whether input can be parsed:

```python
Qty.parse('3.5 ft')       # Qty
Qty.parse('3.5', 'ft')    # Qty
Qty.parse('not a length') # None

Qty.is_valid('3.5 ft')    # True
Qty.is_valid('ft')        # False: a unit, not a quantity
```

Use `.compose()` or `.compose2()` to combine comma-separated compatible
quantities:

```python
Qty.compose('1 ft, 6 inch')   # ('1.5 ft', 2)
Qty.compose2('1 ft, 6 inch')  # combined text and part count
```

`.kind(text)` classifies a string as `'uom'`, `'qty'`, or `'text'` and
returns the normalized text and part count:

```python
Qty.kind('ft')                 # ('uom', 'ft', 0)
Qty.kind('1 ft, 6 inch')       # ('qty', combined quantity text, count)
Qty.kind('shipping address')   # ('text', original text, 0)
```

## 6. Named reference quantities

`QtyRegistry` stores named reference quantities. In Python, import it
from `qcore` and retrieve quantities with `.get()`:

```python
from qcore import QtyRegistry

earth_mass = QtyRegistry.get('m_earth')
```

Names are matched without regard to case. `.entry(name)` returns registry
metadata, `.by_dimension(code)` lists reference quantities for a
dimension, and `.search(text)` finds unit and quantity descriptions.

In qCalc calculator expressions, `qreg` refers to `QtyRegistry`; named
reference quantities may also be exposed as calculator symbols.

## 7. Missing values

Create a quantity with a known unit but no numeric value using `None` or
`@` notation:

```python
missing_length = Qty('@ft')
another_missing = Qty('None ft')

missing_length.val  # None
bool(missing_length)  # False
```

`.nzq()` replaces a missing value with `0.0` in place. It returns
`None`, not the updated quantity:

```python
missing_length.nzq()
# missing_length.val is now 0.0
```

Arithmetic involving `None` operands may propagate `None`. Ordered
comparisons to `None` are invalid; check `.val` before comparing when a
quantity may be missing.

## 8. Rounding and serialization

`.roundoff(decimal_places)` rounds the numeric value in place and returns
the same quantity:

```python
price = Qty('12.3456 USD').roundoff(2)
```

`.to_json()` serializes a quantity to JSON text, and `load_qty()` restores
it:

```python
from qcore import load_qty

saved = price.to_json()
restored = load_qty(saved)
```

## 9. Quick reference

| API | Purpose |
|---|---|
| `Qty(value, unit)` | Create a unit-bearing value |
| `Qty(text)` | Parse a quantity string |
| `.val`, `.uom` | Read numeric value and unit |
| `.to(unit)` | Convert to one compatible unit |
| `.in_units_of(...)` | Convert or split across units |
| `.as_units(...)`, `.as_(...)` | Return unit conversion or readable multi-unit text |
| `.to_units(...)` | Return a list of converted `Qty` objects |
| `.si()`, `.mks()`, `.fps()`, `.cgs()` | Convert to a unit system |
| `.in_base_units()`, `.base` | Express quantity in qCalc base units |
| `.is_compatible(unit)` | Test dimensional compatibility |
| `.parse(...)`, `.is_valid(...)` | Parse or validate input |
| `.compose(...)`, `.compose2(...)` | Combine comma-separated quantities |
| `.kind(text)` | Classify a unit, quantity, or text |
| `.category()` | Read dimension/category information |
| `.roundoff(n)` | Round in place |
| `.nzq()` | Replace missing numeric value with zero in place |
| `.to_json()`, `load_qty(text)` | Serialize and restore |
| `QtyRegistry.get(name)` | Get a named reference quantity |
