# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha

import json
import math
import numbers
import re
from datetime import date, datetime, time as dt_time
from .qd_datetime import QDateTime


def to_bool(value) -> bool:
    """Convert common truthy/falsey forms into ``bool``.

    Supports bool, numbers, and strings like ``yes/no``, ``true/false``,
    ``on/off``, ``1/0``.
    """
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    if isinstance(value, (int, float)):
        return value != 0
    text = str(value).strip().lower()
    if text in ('1', 'true', 'yes', 'y', 'on'):
        return True
    if text in ('0', 'false', 'no', 'n', 'off', ''):
        return False
    return bool(value)


def is_blank(value) -> bool:
    """Return ``True`` for blank-like values e.g. (None, '', 'none', 'null', 'nan', 'na')."""
    if value is None:
        return True
    text = str(value).strip().lower()
    return text in {'', 'none', 'null', 'nan', 'na'}


def is_empty_cell(value) -> bool:
    """Return ``True`` for an empty table cell: None, NaN or an empty/whitespace-only string.

    Unlike ``is_blank`` this does not treat the text 'NA', 'null' or 'none' as empty, so a
    code such as a location called 'NA' is kept.
    """
    return (value is None or (isinstance(value, float) and value != value)
            or (isinstance(value, str) and not value.strip()))


def to_float(value, field_name="value", required=True) -> None | float:
    """Parse a numeric string input to float.

    Accepts commas/percent symbols and extracts the first numeric token from
    text. Raises a descriptive error when parsing fails or when required input
    is blank.
    """
    if is_blank(value):
        if required:
            raise Exception(f"{field_name} cannot be blank")
        else:
            return None

    if isinstance(value, (int, float)):
        return float(value)

    text = str(value).strip()
    text = text.replace(',', '')
    text = text.replace('%', '')
    match = re.search(r'[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?', text)
    if not match:
        raise Exception(f"Invalid numeric value for {field_name}: {value}")
    return float(match.group(0))


def to_cast(value, field_name="value", cast=float, required=False) -> None | float:
    """Parse optional scalar number, returning None for blank input.

    `cast` can be `float`, `int`, or any callable that accepts one value.

    Example:
        to_cast("123.45", "amount", cast=float, required=True)  # returns 123.45
        to_cast("", "amount", cast=float, required=False)       # returns None
    """
    if is_blank(value):
        if required:
            raise Exception(f"{field_name} cannot be blank")
        else:
            return None
    try:
        return cast(value)
    except Exception as e:
        raise Exception(f"Invalid numeric value for {field_name}: {value}")


def to_number(
    value,
    default: float | None = None,
    field_name: str = "value",
    required: bool = False,
    allow_qty: bool = True,
    strip_commas: bool = False,
) -> None | float:
    """Coerce a given ``value`` to ``float``.

    Returns ``default`` for blank, boolean, or non-numeric input. When
    ``required=True`` and the input is missing or invalid, raises an error
    naming ``field_name``.

    Args:
        value: Anything to coerce — number, numeric text, ``Qty``, etc.
        default: Value returned for blank/invalid input when ``required`` is
            False (default ``None``).
        field_name: Name used in the error raised when ``required=True``.
        required: Raise instead of returning ``default`` for bad input.
        allow_qty: When True, a ``Qty`` yields ``float(value.val)``.
        strip_commas: When True, commas are removed from text before parsing.

    Examples:
        ``to_number('12.5')``            -> ``12.5``
        ``to_number(None, default=0.0)`` -> ``0.0``
        ``to_number('not available')``   -> ``None``
        ``to_number('', required=True)`` -> raises ``"value must be numeric"``
    """
    if allow_qty:
        from .qc_qty import Qty  # lazy: qc_qty imports qd_data via qd_basic

    number = None
    if isinstance(value, bool):
        pass
    elif allow_qty and isinstance(value, Qty):
        number = float(value.val)
    elif isinstance(value, numbers.Real):
        number = None if (isinstance(value, float) and math.isnan(value)) else float(value)
    elif value is None:
        pass
    elif isinstance(value, str):
        text = value.strip()
        if text == "":
            pass
        else:
            if strip_commas:
                text = text.replace(",", "")
            try:
                number = float(text)
            except Exception:
                pass
    else:
        pass

    if number is None:
        if required:
            raise Exception(f"{field_name} must be numeric")
        return default
    return number


def as_float(value, field_name='value', required=False) -> None | float:
    """Convert a number or numeric text to ``float`` when possible.

    Return ``None`` for blank, non-numeric, boolean, or unsupported values.
    With ``required=True``, raise an error instead; ``field_name`` is used in
    that error to identify the input.

    Examples: ``as_float('12.5')`` returns ``12.5`` and
    ``as_float('not available')`` returns ``None``.
    """
    return to_number(value, default=None, field_name=field_name,
                     required=required, allow_qty=True)


def pct2fraction(value, field_name="value", required=True):
    """Convert a percentage with a ``%`` suffix to its fractional value.

    ``pct2fraction('12.5%')`` returns ``0.125``. A number or numeric text
    without ``%`` is returned as a float without dividing it by 100, so
    ``pct2fraction('12.5')`` returns ``12.5``. Blank input returns ``None``
    only when ``required=False``; invalid input raises an error containing
    ``field_name``.
    """
    has_percent_suffix = False
    parse_value = value
    if isinstance(value, str):
        trimmed = value.strip()
        if trimmed.endswith('%'):
            has_percent_suffix = True
            parse_value = trimmed[:-1].strip()
    raw = to_float(parse_value, field_name, required=required)
    if raw is None:
        return None
    if has_percent_suffix:
        return raw / 100.0
    return raw


def val2fraction(value, field_name="value", required=True):
    """Parse numeric input and return fractional form (value / 100)."""
    raw = to_float(value, field_name, required=required)
    if raw is None:
        return None
    return raw / 100.0


def normalize_name(name):
    """Normalize labels for matching: lowercase, no ``%``, compact spaces."""
    text = str(name).strip().lower()
    text = text.replace('%', '')
    text = text.replace('_', ' ')
    return ' '.join(text.split())


def pretty_json(json_data):
    """Return JSON text with four-space indentation for easy reading.

    Dictionary keys remain in their supplied order. The input must contain
    values supported by Python's standard JSON encoder.
    """
    return json.dumps(json_data, indent=4, sort_keys=False)


def val2type(arg_value):
    if isinstance(arg_value, float):
        return float
    elif type(arg_value) is int:
        # | isinstance(True, int) = True!
        return int
    elif isinstance(arg_value, date) and not isinstance(arg_value, datetime):
        return date
    elif isinstance(arg_value, dt_time):
        return dt_time
    elif isinstance(arg_value, datetime):
        return datetime
    elif isinstance(arg_value, QDateTime):
        if arg_value.is_date:
            return date
        elif arg_value.is_datetime:
            return datetime
        elif arg_value.is_time:
            return dt_time
    elif isinstance(arg_value, str):
        return str
    return float


def str2type(value):
    def num_type(value: str):
        try:
            _ = int(value)
            return int
        except ValueError:
            pass

        try:
            _ = float(value)
            return float
        except ValueError:
            pass

        return str

    value = value.strip()
    # | if string length is >32 it will quickly return as a non-qty/date string
    if not (5 <= len(value) <= 32):
        return num_type(value)
    else:
        # | a potential iso datetime string can be between 5-32 characters
        qdate = QDateTime(value)
        if qdate.dt_value is None:
            return num_type(value)
        elif qdate.is_date:
            return date
        elif qdate.is_time:
            return dt_time
        elif qdate.is_datetime:
            return datetime
    # | check again
    return num_type(value)


def str2val(text: str, data_type=None, time2val: str = ''):
    """Parse one string into a value of ``data_type`` (inferred with ``str2type`` when None).

    Supported types are float, int, date, datetime, time and str. A time value is
    returned as ``datetime.time`` when ``time2val == ''``, otherwise as a float in
    ``time2val`` units ('hr', 'min', 's', 'ms' or 'mics') via ``time2float``.
    Raises ValueError when the text does not match ``data_type``.
    """
    text = text.strip()
    if data_type is None:
        data_type = str2type(text)
    if data_type == float:
        return float(text)
    if data_type == int:
        return int(text)
    if data_type == str:
        return text

    parsed = QDateTime(text).val
    if data_type == date:
        if not (isinstance(parsed, date) and not isinstance(parsed, datetime)):
            raise ValueError(f"Error (S2V): Invalid date value: {text}")
        return parsed
    if data_type == datetime:
        if not isinstance(parsed, datetime):
            raise ValueError(f"Error (S2V): Invalid datetime value: {text}")
        return parsed
    if data_type == dt_time:
        if not isinstance(parsed, dt_time):
            raise ValueError(f"Error (S2V): Invalid time value: {text}")
        return parsed if time2val == '' else time2float(parsed, time2val)
    return text


def time2float(tm: dt_time, time2val: str) -> float:
    """Convert a datetime-time value to a float based on specified units.

    Args:
        tm (time): The datetime-time object to convert.
        time2val (str): The unit for conversion ('hr','min','s', 'ms', or 'mics').

    Returns:
        float: The converted time value.
    """
    # Get total seconds, milliseconds, or microseconds from the time object
    total_seconds = tm.hour * 3600 + tm.minute * 60 + tm.second + tm.microsecond / 1_000_000

    if time2val == 'hr':
        return total_seconds / 3600  # Return in hours
    elif time2val == 'min':
        return total_seconds / 60  # Return in minutes
    elif time2val == 's':
        return total_seconds  # Return in seconds
    elif time2val == 'ms':
        return total_seconds * 1000  # Convert to milliseconds
    elif time2val == 'mics':
        return total_seconds * 1_000_000  # Convert to microseconds
    else:
        raise ValueError("Invalid time2val argument. Use 's', 'ms', or 'mics'.")
