# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha

import json
import math
import numbers
import re
from typing import Any

from .qc_qty import Qty
from .qd_datetime import QDateTime
from datetime import date, datetime, time as dt_time
from qutil import css2strs


def to_bool(value, *,
            true_tokens={'1', 'true', 'yes', 'on'},
            false_tokens={'0', 'false', 'no', 'off'},  # | do not include '', None, 'y'/'n'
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

    # return bool(value) if default is None else default
    raise ValueError(f"Invalid boolean value: {value}")


def is_blank(value, *, null_tokens={'none', 'null', 'nan', 'n/a'},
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


def _coerce_float(value, *, allow_qty=True, strip_commas=False,
                  extract=False, finite=False):
    """Return a float, or None when the value cannot be converted."""
    if is_blank(value) or isinstance(value, bool):
        return None

    if allow_qty:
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


def val2type(arg_value):  # not used
    # see also _val2type in qf_qjfield.py
    if arg_value is None:
        return float, arg_value  # DEFAULT_ARG_TYPE
    elif isinstance(arg_value, float):
        return float, arg_value
    elif type(arg_value) is bool:  # check before int
        # | isinstance(True, bool) = True, isinstance(True, int) = True!
        return bool, arg_value
    elif type(arg_value) is int:
        # | isinstance(True, int) = True!
        return int, arg_value
    elif isinstance(arg_value, date) and not isinstance(arg_value, datetime):
        return date, arg_value
    elif isinstance(arg_value, dt_time):
        return dt_time, arg_value
    elif isinstance(arg_value, datetime):
        return datetime, arg_value
    elif isinstance(arg_value, QDateTime):
        if arg_value.is_date:
            return date, arg_value
        elif arg_value.is_datetime:
            return datetime, arg_value
        elif arg_value.is_time:
            return dt_time, arg_value
    elif isinstance(arg_value, str):
        t, v = str2type(arg_value)
        return t, v
    elif isinstance(arg_value, Qty):
        return Qty, arg_value
    elif isinstance(arg_value, QDateTime):
        return QDateTime, arg_value
    return float, arg_value


def str2type(text: str):
    def num_type(text: str):
        try:
            v = int(text)
            return int, v
        except ValueError:
            pass

        try:
            v = float(text)
            return float, v
        except ValueError:
            pass

        try:  # should be after int/float so that numbers convert first
            v = to_bool(text)
            return bool, v
        except ValueError:
            pass

        qt = Qty.parse(text)
        if qt:
            return Qty, qt

        if is_blank(text):
            return None, None

        return str, text

    text = text.strip()
    # | if string length is >32 it will quickly return as a non-qty/date string
    if not (5 <= len(text) <= 32):
        t, v = num_type(text)
        return t, v
    else:
        qt = Qty.parse(text)
        if qt:
            return Qty, qt

        # | a potential iso datetime string can be between 5-32 characters
        qdate = QDateTime.parse(text)
        if qdate is None:
            t, v = num_type(text)
            return t, v
        elif qdate.is_date:
            return date, qdate.val
        elif qdate.is_time:
            return dt_time, qdate.val
        elif qdate.is_datetime:
            return datetime, qdate.val
    # | check again
    t, v = num_type(text)
    return t, v


def qconvert(x, uom=None, data_type=None):
    """Convert recognizable text or value into a calculator value.

    Numeric, quantity, date, and time text is converted to the corresponding
    value. Other text is returned with surrounding whitespace removed, and
    non-text input is returned unchanged.
    """
    if x is None:
        return '' if data_type == str else None
    if uom is None:
        if isinstance(x, str):  # must be first check
            t, v = str2val(x, data_type=data_type)  # date string, val string
            return v
        if data_type is None:
            return x
        # 5 or Qty or date or bool
        if isinstance(x, data_type):
            return x
        if data_type == str:  # 2 -> '2'
            return str(x)
        if data_type == Qty:
            raise TypeError(f"Error (QC): Can't convert '{x}' to unknown uom")
        # data_type in (float, int, bool):
        return data_type(x)
    else:
        if data_type == Qty or data_type is None:
            q = Qty.parse(f'{x} {uom}')  # '5', 'ft' or 5, 'ft'
            if q is not None: return q  # | do not use if q as q can be 0 ft

            q = Qty.parse(x, uom)  # '5ft', 'inch'
            if q is not None: return q

            raise TypeError(f"Error (QC): Can't convert {x} to '{uom}'")
        else:
            raise ValueError(f"Error (QC): Mismatch of data type {data_type.__name__} and uom '{uom}'")


def str2val(text: str, data_type=None, time2val: str = ''):
    """Parse one string into a value of ``data_type`` (inferred with ``str2type`` when None).

    Supported types are float, int, date, datetime, time and str. A time value is
    returned as ``datetime.time`` when ``time2val == ''``, otherwise as a float in
    ``time2val`` units ('hr', 'min', 's', 'ms' or 'mics') via ``time2float``.
    Raises ValueError when the text does not match ``data_type``.
    """
    text = text.strip()
    if data_type is None:
        data_type, data_val = str2type(text)
        return data_type, data_val

    if data_type == float:
        return data_type, float(text)
    if data_type == int:
        return data_type, int(text)
    if data_type == str:
        return data_type, text
    if data_type == bool:
        return data_type, to_bool(text)

    if data_type == Qty:
        return data_type, Qty(text)

    if data_type in (date, datetime, dt_time, QDateTime):
        qdate_time = QDateTime.parse(text)
        if not qdate_time:
            raise ValueError(f"Error (S2V): Invalid date/datetime/time value: {text}")

        parsed = qdate_time.val
        if data_type == date:
            if not (isinstance(parsed, date) and not isinstance(parsed, datetime)):
                raise ValueError(f"Error (S2V): Invalid date value: {text}")
            return data_type, parsed
        if data_type == datetime:
            if not isinstance(parsed, datetime):
                raise ValueError(f"Error (S2V): Invalid datetime value: {text}")
            return data_type, parsed
        if data_type == dt_time:
            if not isinstance(parsed, dt_time):
                raise ValueError(f"Error (S2V): Invalid time value: {text}")
            if time2val:
                return float, time2float(parsed, time2val)
            else:
                return data_type, parsed

        return QDateTime, qdate_time

    return str, text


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


def nzv(nval):
    """Return ``0`` when ``nval`` is ``None``; otherwise return ``nval`` unchanged."""
    return 0 if nval is None else nval


def vals2css(vals: list, separator=', '):
    """Serialize iterable values into a separated string."""
    return separator.join(map(str, vals))


def css2values(cs_string, separator=',',
               time2val='hr', data_type: Any = 0):  # '', ('hr','min','s', 'ms', or 'mics')
    """
    Parse separated values and return ``(values, data_type)``.

    Supported inferred types are float, int, date, datetime, time, and str.
    Time values return ``datetime.time`` objects when ``time2val == ''``,
    otherwise they are converted to float using ``time2float`` with
    ``time2val`` units ('hr', 'min', 's', 'ms', or 'mics').
    """
    if isinstance(cs_string, list): return cs_string, type(cs_string[0]) if len(cs_string) > 0 else float
    cs_string = cs_string.strip()
    if cs_string == '': return [], float
    try:
        list_strings = [x.strip() for x in cs_string.split(separator)]
        if data_type == 0:
            data_type, data_val = str2type(list_strings[0])
        # else data_type: None, int, float, bool, date, datettime, time, 'qdt', 'qty', str, QDateTime, Qty
        list_values = [v for x in list_strings for _, v in [str2val(x, data_type, time2val)]]
        if data_type == dt_time and time2val != '':
            data_type = float
    except ValueError as e:
        raise ValueError(f"Error (C2V): Input issue: {e}")
    return list_values, data_type


def css2list(cs_string, separator=','):
    """Tolerant ``css2strs``: separated text, or a list/tuple, to a list of non-empty stripped strings.

    Unlike ``css2strs`` it returns ``[]`` for blank-like input (None, nan, 'none', ...), also splits on
    newlines, skips empty items (``'a, ,b'`` gives ``['a', 'b']``) and converts list items to ``str``.
    """
    if is_blank(cs_string): return []
    if isinstance(cs_string, str):
        items = css2strs(cs_string.replace('\n', separator), separator)
    else:
        items = cs_string
    return [text for text in (str(item).strip() for item in items) if text]


def css2dict(cs_string, separator=',', pair_separator='='):
    """Parse ``"key=value,key2=value2"`` text into a dict of stripped strings.

    Empty items and items with an empty key are skipped; an item without ``pair_separator`` maps to ``''``.
    A later duplicate key overrides an earlier one. Returns the input as-is when a dict is provided
    and ``{}`` for blank/None input.
    """
    if isinstance(cs_string, dict): return cs_string
    if cs_string is None: return {}
    result = {}
    for item in str(cs_string).split(separator):
        key, _, value = item.partition(pair_separator)
        key = key.strip()
        if key == '': continue
        result[key] = value.strip()
    return result


def css2set(cs_string, separator=','):
    """Convert separated text to a normalized lowercase string set.

    Empty-like tokens (``'', none, null, nan, na``) produce an empty set.
    """
    if cs_string is None:
        return set()
    text = str(cs_string).strip().lower()
    if text in {'', 'none', 'null', 'nan', 'na'}:
        return set()
    if isinstance(cs_string, set):
        return {str(item).strip().lower() for item in cs_string if str(item).strip()}
    return {item.strip().lower() for item in css2strs(cs_string, separator) if item.strip()}


def css2floats(cs_string, separator=','):
    """Parse separated numeric text into a list of floats.

    Returns ``[]`` for blank input and passes through a provided list.
    """
    if isinstance(cs_string, list): return cs_string
    cs_string = cs_string.strip()
    if cs_string == '': return []
    list_floats = [float(x.strip()) for x in cs_string.split(separator)]
    return list_floats


def css2ints(cs_string, separator=','):
    """Parse separated numeric text into a list of ints.

    Each token is converted via ``int(float(token))`` to accept values such as
    ``"2.0"``.
    """
    if isinstance(cs_string, list): return cs_string
    cs_string = cs_string.strip()
    if cs_string == '': return []
    list_ints = [int(float(x.strip())) for x in cs_string.split(separator)]
    return list_ints
