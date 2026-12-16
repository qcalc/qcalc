# qCalc Author Guide: `QDateTime`

`QDateTime` parses and represents a date, a time, or a combined
date-time. It provides consistent display, comparisons, day-based
arithmetic, timezone helpers, and date/time utilities.

For quantity arithmetic, see the [Qty author guide](qcalc-qty-guide.md).
For sequence operations, see the [QList author guide](qcalc-qlist-guide.md).

## 1. Importing and creating values

Import `QDateTime` from `qcore`:

```python
from qcore import QDateTime

date_value = QDateTime('2026-11-18')
time_value = QDateTime('18:30')
datetime_value = QDateTime('2026-11-18 18:30 UTC+06:00')
```

`QDateTime` also accepts Python `date`, `datetime`, and `time` objects.
In qCalc calculator expressions, `qdt` is an alias for `QDateTime`.

The parser recognizes date-only strings, time-only strings, and strings
with both a date and time. Numeric strings are not treated as dates;
ambiguous or invalid input should be rejected rather than inferred from
a number.

## 2. Reading and formatting values

`.val` returns the underlying Python `date`, `datetime`, or `time`.
Check `.is_date`, `.is_time`, and `.is_datetime` to identify the value
kind:

```python
value = QDateTime('2026-11-18')

value.val          # datetime.date(2026, 11, 18)
value.is_date      # True
value.is_datetime  # False
value.is_time      # False
```

`str(value)` formats dates as `YYYY-MM-DD`, times in ISO time form, and
datetimes as `YYYY-MM-DD HH:MM:SS`. Aware datetimes include their UTC
offset, such as `+0600`.

Use `.date_time` to get a Python `datetime` where possible:

- A date becomes a datetime at midnight.
- A time becomes a datetime on today's date.
- An existing datetime is returned as-is.
- An invalid value returns `None`.

Use `.spell()` for a longer display sentence and `.day_name(short=False)`
to get a weekday name for a date or datetime. `day_name(short=True)`
returns an abbreviation. Time-only and invalid values have no weekday
and return `None`.

## 3. Parsing safely

The constructor raises `ValueError` for invalid input. Use `.parse()` if
invalid input should be represented by `None` instead:

```python
QDateTime('2026-11-18')       # valid QDateTime
QDateTime.parse('not a date') # None
```

`QDateTime.is_str_date(text)` checks whether text is a date without a
time component. `qc_str_to_datetime(text)` returns the parsed Python
date, time, or datetime value. `qc_str_to_date_and_time(text)` returns a
Python datetime where possible, using midnight for dates and today's
date for time-only values.

## 4. Timezones

Timezone-aware values retain their timezone information; naive values
remain naive. Inputs may include `UTC`, an explicit numeric offset, or a
UTC-prefixed offset:

```python
QDateTime('2026-11-18 18:30 UTC')
QDateTime('2026-11-18 18:30 +06:00')
QDateTime('2026-11-18T18:30:00+0600')
QDateTime('2026-11-18 18:30 UTC-05:30')
```

Use `QTimezone` to resolve timezone names, offsets, or geographic
coordinates:

```python
from qcore import QTimezone

QTimezone.from_offset('UTC+06:00')
QTimezone.from_name('Asia/Dhaka')
QTimezone.from_latlng(23.81, 90.41)
```

`from_offset()` accepts `UTC`, `+HH:MM`, `-HH:MM`, `+HHMM`,
`-HHMM`, and `UTC`-prefixed offset forms. `from_name()` accepts IANA
timezone names such as `Asia/Dhaka`. These lookup helpers return `None`
for unrecognized values.

`now(tz)` accepts only `UTC` or a fixed numeric offset, not an IANA
timezone name. It raises `ValueError` for invalid timezone text.

## 5. Arithmetic and comparison

Adding or subtracting a number treats it as a number of days. A
`timedelta` may be used for precise day or sub-day offsets:

```python
from datetime import timedelta

date_value = QDateTime('2026-11-18')
tomorrow = date_value + 1
previous_day = date_value - timedelta(days=1)
half_day_later = date_value + 0.5
```

Adding a fractional day to a date produces a datetime. Time-only values
do not support arithmetic.

Subtracting one `QDateTime` from another returns the elapsed difference
in days as a float:

```python
days = QDateTime('2026-11-18') - QDateTime('2026-11-15')
# 3.0
```

Date-only and datetime values compare as datetimes; time-only values
compare only with other time-only values. Comparing a time-only value
with a date or datetime raises `TypeError`. As with Python datetimes,
comparing naive and timezone-aware values is not valid. Invalid
`QDateTime` values cannot be compared.

## 6. Current date and time

Import the convenience functions from `qcore`:

```python
from qcore import today, now, spellnow

today()             # local date as QDateTime
now()               # local, timezone-naive datetime as QDateTime
now('UTC')          # UTC-aware datetime
now('+06:00')       # fixed-offset aware datetime
spellnow('UTC')     # readable sentence for the current time
```

`today()` returns the current local date. `now()` without an argument
returns the local time without timezone information. Pass `UTC` or a
fixed offset such as `+0600`, `+06:00`, or `UTC-05:30` for an
offset-aware value.

## 7. Date and timestamp utilities

`QDateTime` includes helpers for Julian dates and Unix timestamps:

```python
from datetime import date, timezone
from qcore import QDateTime

julian_day = QDateTime.julian_date(date(1967, 7, 1))
timestamp = QDateTime.j2ts(julian_day)
text = QDateTime.j2iso(julian_day, timezone.utc)
```

Other helpers include:

- `timestamp_to_dt(timestamp)`: UTC datetime text.
- `timestamp_to_date(timestamp)`: UTC date text.
- `ts2iso(timestamp, tz)`: datetime text in the supplied timezone.
- `is_obsolete(past_timestamp, delta_secs=86400)`: whether a timestamp
  is older than the allowed age.
- For a date-only value, `.age()` returns the difference from today's
  date in days; it does not calculate age in years.

## 8. Quick reference

| API | Purpose |
|---|---|
| `QDateTime(value)` | Parse text or wrap a Python date/time value |
| `QDateTime.parse(value)` | Parse safely; return `None` for invalid input |
| `.val` | Read the underlying Python date, time, or datetime |
| `.is_date`, `.is_time`, `.is_datetime` | Identify the parsed value kind |
| `.date_time` | Get a Python datetime where possible |
| `str(value)`, `.spell()` | Format for display |
| `.day_name(short=False)` | Get the weekday for a date or datetime |
| `value + days`, `value - days` | Shift by a day count or `timedelta` |
| `value1 - value2` | Difference in days as a float |
| `today()`, `now(tz=None)`, `spellnow(tz=None)` | Current date/time helpers |
| `QTimezone.from_offset(...)` | Resolve a fixed timezone offset |
| `QTimezone.from_name(...)` | Resolve an IANA timezone name |
| `QTimezone.from_latlng(lat, lng)` | Find a timezone name from coordinates |
| `julian_date()`, `j2ts()`, `j2iso()` | Convert Julian dates and timestamps |
| `timestamp_to_dt()`, `timestamp_to_date()`, `ts2iso()` | Format timestamps |
