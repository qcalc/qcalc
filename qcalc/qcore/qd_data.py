# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha

import json
import math
import numbers
import re
from datetime import date, datetime, time as dt_time
from .qd_datetime import QDateTime


def to_bool(value, *,
            true_tokens={'1', 'true', 'yes', 'y', 'on'},
            false_tokens={'0', 'false', 'no', 'n', 'off', ''},
            default=None) -> bool:
    """Convert common truthy/falsey forms into bool.

    Supports bool, numbers and configurable string tokens.
    Returns `default` for unrecognized values.
    """
    if isinstance(value, bool):
        return value

    if value is None:
        return False if default is None else default

    if isinstance(value, (int, float)):
        return value != 0

    text = str(value).strip().casefold()

    if text in {t.casefold() for t in true_tokens}:
        return True

    if text in {t.casefold() for t in false_tokens}:
        return False

    return bool(value) if default is None else default


def is_blank(value, *, null_tokens={'none', 'null', 'nan', 'na', 'n/a'},
             exclude_tokens=()) -> bool:
    """Return True for None, NaN, empty strings and null-like tokens."""
    if value is None:
        return True

    if isinstance(value, float) and value != value:
        return True

    if isinstance(value, str):
        text = value.strip().casefold()
        tokens = {t.casefold() for t in null_tokens}
        tokens -= {t.casefold() for t in exclude_tokens}
        return not text or text in tokens

    return False


# Numeric conversion API
#
# Migration from the previous API:
#   to_float(value, field_name, required=True)
#       -> to_float(value, field_name=field_name)
#   to_float(value, field_name, required=False)
#       -> as_float(value, field_name=field_name)
#   as_float(value, field_name, required=False)
#       -> as_float(value, field_name=field_name)
#   as_float(value, field_name, required=True)
#       -> to_float(value, field_name=field_name)
#   to_number(value, default=..., field_name=..., required=False,
#             allow_qty=..., strip_commas=...)
#       -> as_float(value, default=..., field_name=...,
#                   allow_qty=..., strip_commas=...)
#   to_number(..., required=True)
#       -> to_float(value, field_name=..., allow_qty=...,
#                   strip_commas=...)
#   to_cast(value, field_name, cast=float, required=False)
#       -> as_float(value, field_name=field_name)
#   to_cast(value, field_name, cast=float, required=True)
#       -> to_float(value, field_name=field_name)
#   to_cast(..., cast=int)
#       -> int(to_float(...)) or int(as_float(...)) as appropriate.
#
# Parsing behavior changes intentionally:
#   * to_float() is strict by default: "12.5 kg" is invalid.
#   * Use extract=True to retain first-number extraction behavior.
#   * Use strip_commas=True to accept thousands separators.
#   * Both functions reject bool and treat blank/null-like values as missing.


def _coerce_float(value, *, allow_qty=True, strip_commas=False,
                  extract=False, finite=False):
    """Return a float, or None when the value cannot be converted."""
    if is_blank(value) or isinstance(value, bool):
        return None

    if allow_qty:
        from .qc_qty import Qty  # lazy: qc_qty imports qd_data via qd_basic
        if isinstance(value, Qty):
            try:
                number = float(value.val)
            except (TypeError, ValueError, OverflowError):
                return None
            return None if math.isnan(number) else number

    if isinstance(value, numbers.Real):
        try:
            number = float(value)
        except (TypeError, ValueError, OverflowError):
            return None
        return None if math.isnan(number) else number

    if not isinstance(value, str):
        return None

    text = value.strip()
    if strip_commas:
        text = text.replace(",", "")

    if extract:
        match = re.search(
            r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?",
            text,
        )
        if match is None:
            return None
        text = match.group(0)

    try:
        number = float(text)
    except (TypeError, ValueError, OverflowError):
        return None

    if math.isnan(number) or (finite and not math.isfinite(number)):
        return None
    return number


def to_float(value, field_name="value", *, allow_qty=True,
             strip_commas=False, extract=False, finite=False) -> float:
    """Strictly convert a value to float; raise ValueError on blank or invalid input.

    Args:
        value: Number, numeric string, or (when enabled) a qCalc Qty.
        field_name: Name included in the conversion error.
        allow_qty: Accept Qty values by converting their ``.val``.
        strip_commas: Remove commas before parsing (e.g. ``"1,250.5"``).
        extract: Extract the first numeric token from surrounding text.

    Examples:
        to_float("12.5")                         -> 12.5
        to_float("1,250.5", strip_commas=True)  -> 1250.5
        to_float("12.5 kg", extract=True)       -> 12.5
        to_float("not available")               -> raises ValueError
    """
    number = _coerce_float(
        value, allow_qty=allow_qty, strip_commas=strip_commas,
        extract=extract, finite=finite,
    )
    if finite:
        try:
            if not math.isfinite(float(value)):
                raise ValueError(f"{field_name} must be finite")
        except (TypeError, ValueError, OverflowError):
            pass
    if number is None:
        if is_blank(value):
            raise ValueError(f"{field_name} cannot be blank")
        raise ValueError(f"Invalid numeric value for {field_name}: {value}")
    return number


def as_float(value, field_name="value", *, default=None, allow_qty=True,
             strip_commas=False, extract=False, finite=False) -> float | None:
    """Forgivingly convert a value to float; return ``default`` on failure.

    Args:
        value: Number, numeric string, or (when enabled) a qCalc Qty.
        default: Value returned for blank or invalid input.
        field_name: Retained for API symmetry; errors are not raised.
        allow_qty: Accept Qty values by converting their ``.val``.
        strip_commas: Remove commas before parsing.
        extract: Extract the first numeric token from surrounding text.

    Examples:
        as_float("12.5")                       -> 12.5
        as_float("not available")              -> None
        as_float("not available", default=0)   -> 0
    """
    number = _coerce_float(
        value, allow_qty=allow_qty, strip_commas=strip_commas,
        extract=extract, finite=finite,
    )
    return default if number is None else number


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
    if is_blank(parse_value):
        if required:
            raise ValueError(f"{field_name} cannot be blank")
        return None
    raw = to_float(parse_value, field_name=field_name)
    if has_percent_suffix:
        return raw / 100.0
    return raw


def val2fraction(value, field_name="value", required=True):
    """Parse numeric input and return fractional form (value / 100)."""
    if is_blank(value):
        if required:
            raise ValueError(f"{field_name} cannot be blank")
        return None
    # Preserve legacy acceptance of a trailing percent sign.
    parse_value = (
        value.strip()[:-1].strip()
        if isinstance(value, str) and value.strip().endswith('%')
        else value
    )
    raw = to_float(parse_value, field_name=field_name)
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
