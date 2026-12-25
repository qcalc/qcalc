# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha
# Responsibility: Define calculator field annotations and recognize and convert table input shapes.

import io
import json
import logging
from collections.abc import Mapping
import pandas as pd
from .qc_qty import Qty
from .qd_data import to_bool

logger = logging.getLogger(__name__)


class qchar(str):
    """Short text field. Default maximum length: 50 characters."""


class qfl(float):
    """Compact floating-point field."""


class qin(int):
    """Compact integer field."""


class qdate(str):
    """Date field. Use QDateTime(value) for date operations."""


class qtime(str):
    """Time field. Use QDateTime(value) for time operations."""


class qdatetime(str):
    """Date and time field. Use QDateTime(value) for date and time operations."""


class qemail(str):
    """Email address field."""


class qfile:
    """File field. Use QFile(value) inside the calculator. The max_mb field option overrides QCALC_MAX_FILE_MB."""


class qimage:
    """Image field. Use QFile(value) or qf2img(value) inside the calculator. The max_mb field option overrides QCALC_MAX_FILE_MB."""


class qfunc:
    """Nested calculator field. Use QFunc(value) to access inputs and lazy outputs."""


class qhide(str):
    """Hidden field passed to the calculator."""


class qhidex(str):
    """Hidden field omitted from the calculator call."""


class qread(str):
    """Read-only text field. Default maximum length: 50 characters."""


class qregex(str):
    """Regular-expression field."""


class qtext(str):
    """Text field. Default maximum length: 255 characters."""


class qtexta(str):
    """Multi-line text field. Default maximum length: 65,536 characters."""


class qtexte(str):
    """Rich text editor. Default maximum length: 65,536 characters."""


class qcode(str):
    """Source editor. Set data-lang to python (default), html, markdown or javascript."""


class quom(str):
    """Compatible unit field. The uom_v2 preference selects the interface. Use quantity.to(value)."""


class quomx(str):
    """Any valid unit. Use quantity.to(value) for conversion."""


class qurl(str):
    """URL input field."""


class qsel2(str):
    """Searchable text selection field."""


class quom2(str):
    """Compatible unit field with Select2. Use quantity.to(value) for conversion."""


class qtx(str):
    """Quantity with any valid unit. Use Qty(value) for arithmetic."""


class qt(str):
    """Quantity field. The uom_v2 preference selects the interface. Use Qty(value) for arithmetic."""


class qt2(str):
    """Quantity field with Select2. Use Qty(value) for arithmetic."""


class qtc(str):
    """Experimental composite quantity. Prefer qt. Use Qty(value) for arithmetic."""


class qtc2(str):
    """Experimental composite quantity with Select2. Prefer qt2. Use Qty(value) for arithmetic."""


# Dynamic list input allowing item addition and deletion.
# List values can be of type float, int, str, qtexta, or qchar.
class qlist(list):  # dynamic addition/deletion possible
    """List field. Use the list directly or wrap it with QList(value) for list helpers."""


qlist_types = {
    qlist: ('float', float, 'val'),
    qlist[float]: ('float', float, 'val'),
    qlist[int]: ('integer', int, 'val'),
    qlist[str]: ('char', qchar, 'inp'),
    qlist[qtexta]: ('textarea', qtexta, 'texta'),
    qlist[qchar]: ('char', qchar, 'chr'),
    list: ('char', qchar, 'chr'),  # | ('float', float, 'val'), to allow for qcalc() receiving lib functions
    list[float]: ('float', float, 'val'),
    list[int]: ('integer', int, 'val'),
    list[str]: ('char', qchar, 'inp'),
    list[qtexta]: ('textarea', qtexta, 'texta'),
    list[qchar]: ('char', qchar, 'chr'),
}


# Fixed dictionary field whose items cannot be added or deleted.
# for specified layout use output name as: name_key1, name_key2
class qdict(dict):  # dynamic addition/deletion not possible
    """Fixed fields. Access values directly with value[key]; no wrapper is needed."""


# Backend only; use qtbl in front-end calculators.
class qtable(pd.DataFrame):  # pd.DataFrame
    """DataFrame field. Use the frame directly or QTable(value) for table operations."""


# Safe table field represented by columns and row data without exposing the DataFrame API.
class qtbl(dict):  # {'columns': [...], 'data': [[...]]} - safe table, no DataFrame API exposed
    """Safe table field. Use QTable(value) inside the calculator for table operations."""


# Key/Value table input that gives the function a plain dict; a dict or dict[K, V] annotation becomes this.
class qkv(dict):
    """Key/value table. Use the resulting dictionary directly; no wrapper is needed."""


KV_COLUMNS = ['Key', 'Value']


def qkv_to_qtbl(value):
    # a dict becomes Key/Value rows; a table (already shaped or posted JSON) is left as is
    if isinstance(value, dict) and not is_qtbl(value):
        return {'columns': KV_COLUMNS.copy(), 'data': [[k, v] for k, v in value.items()]}
    return value if value is not None else {'columns': KV_COLUMNS.copy(), 'data': []}


def qtbl_to_dict(value):
    result = {}
    for key, val in (row[:2] for row in value['data']):
        if key in ('', None):
            if val in ('', None):
                continue  # a blank row from Add Row
            raise ValueError('Error (QMP): every value needs a key')
        result[key] = val
    return result


def is_qtbl(value):
    """
    Check if the given value is a safe table (qtbl) dictionary with 'columns' and 'data' keys.
    Example: {'columns': ['a', 'b'], 'data': [[1, 2], [3, 4]]}
    """
    return isinstance(value, dict) and {"columns", "data"} <= value.keys()


def is_column_based(data: dict[str, list]):
    """
    Infer column-based format from the first value of a non-empty mapping.
    Only that value is checked for a list or tuple; other columns are not validated.
    Example: {'a': [1, 2], 'b': [3, 4]}
    """
    return isinstance(data, Mapping) and bool(data) and isinstance(next(iter(data.values())), (list, tuple))


def is_row_based(data: list[dict]):
    """
    Infer mapping-based rows from the first item of a non-empty list or tuple.
    Only the first row is checked for a mapping; other rows are not validated.
    Example: [{'a': 1}, {'b': 2}]
    """
    return isinstance(data, (list, tuple)) and bool(data) and isinstance(data[0], Mapping)


def is_row_lists(data: list[list]):
    """
    Infer sequence-based rows from the first item of a non-empty list or tuple.
    Only the first row is checked for a list or tuple; other rows are not validated.
    Example: [[1, 2], [3, 4]]
    """
    return isinstance(data, (list, tuple)) and bool(data) and isinstance(data[0], (list, tuple))


def is_empty_data(data):
    """
    Check if the given data is empty or None.
    Example: None, [], (), {}, or any empty list/tuple/dict.
    """
    return data is None or (isinstance(data, (list, tuple, dict)) and not data)


# Display output field containing HTML markup.
class qhtml(str):
    def __init__(self, _html):
        pass


# Display output field containing scrollable conversation HTML.
# Content must be escaped or otherwise made safe before constructing qchat.
class qchat(str):
    def __init__(self, _html):
        pass


# Display output field containing a loop-safe value string.
class qvstr(str):  # value string, loop ok
    def __init__(self, _vstr):
        pass


# Display output field containing a page of text.
class qpage(str):  # page of text
    def __init__(self, _txt):
        pass


# Display output as an informational message banner.
class qinfo(str):
    def __init__(self, _txt):
        pass


# Display output as a warning message banner.
class qwarn(str):
    def __init__(self, _txt):
        pass


# Display output as an error message banner.
class qerror(str):
    def __init__(self, _txt):
        pass


class QScreen:
    """Collect printed text and return it as a page of calculator output.

    Call ``write()`` with the values you would otherwise pass to ``print()``.
    Call ``flush()`` once to finish and return the collected page; flushing
    closes the buffer, so create a new ``QScreen`` for further output.

    Example:
        ``screen = QScreen(); screen.write('Hello'); result = screen.flush()``
    """

    def __init__(self):
        self.out = io.StringIO()

    def write(self, *args):
        """Append values and a newline to the output page, using ``print()`` spacing."""
        print(*args, file=self.out)

    def flush(self):
        """Return the collected output as a ``qpage`` and close the screen buffer."""
        contents = qpage(self.out.getvalue())
        self.out.close()
        return contents


def convert_to_type(value, target_type, strict=False):
    # | strict=True raises when the value cannot be converted, instead of returning the value unchanged
    try:
        if target_type is None:
            return float(value)
        elif target_type in [int, qin]:
            return int(value)
        elif target_type in [float, qfl]:
            return float(value)
        elif target_type == bool:
            return to_bool(value)
        elif target_type == qtable:
            try:
                value = json.loads(value)
                return pd.DataFrame(data=value['data'], columns=value['columns'])
            except Exception as e:
                e.args = (f'Error (C2T): Invalid value for table',)
                raise e
        elif target_type == qtbl:
            try:
                return json.loads(value)
            except Exception as e:
                e.args = (f'Error (C2T): Invalid value for tbl',)
                raise e
        elif target_type in [
            str, qchar, qemail, qtext, qtexta, qtexte,
            qread, qcode, qurl, qsel2
        ]:
            return str(value)
        elif target_type in (quom, quomx, quom2):
            return str(value) if value is not None else None
        elif target_type in (qtx, qt, qt2, qtc, qtc2):
            return Qty(value)
        else:
            return value
    except (ValueError, TypeError) as e:
        if strict:
            raise
        logger.warning(
            "convert_to_type fallback: value=%r target_type=%r error=%s",
            value, target_type, e
        )
        return value


def fullscreen_button():
    return ('<button type="button" class="fullscreen-square" title="Maximize" aria-label="Maximize" '
            'onclick="toggleFullscreen(this.closest(\'.elem-wrapper\'))"></button>')


def wrap_actions(html_element, wrapper_class=''):
    cls = f"elem-wrapper {wrapper_class}".strip()
    return f"""<div class="{cls}">{html_element}
    <div class="wrap-actions">{fullscreen_button()}</div></div>"""


# json data type doesn't have q-prfix, refer to qf_qjfield.py
complex_input_xpr = ['codeedit', 'file', 'image', 'regex', 'duration', 'decimal', 'uuid']  #
complex_input_url = complex_input_xpr + ['table']  # +list


def dict2options(options, **kwargs):
    """Return a shallow copy of field options with the given overrides."""
    return {**options, **kwargs}


def field_show_zero():
    return {
        'type': 'checkbox',
        'initial': False,
        'help_text': 'Show zero-valued decisions in output',
    }
