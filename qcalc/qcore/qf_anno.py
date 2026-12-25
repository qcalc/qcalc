# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha
# Responsibility: Define calculator field annotations and recognize and convert table input shapes.

import io
import json
import logging
from collections.abc import Mapping
import pandas as pd
from .mod_qfile import QFile
from .qc_qty import Qty
from .qd_data import to_bool

logger = logging.getLogger(__name__)


# Short character input field up to 50 characters.
class qchar(str):  # char 50
    def __init__(self):
        pass


# Floating-point short input field
class qfl(float):  # float short field width
    def __init__(self):
        pass


# Integer short input field
class qin(int):  # int short field width
    def __init__(self):
        pass


# Date input field.
class qdate(str):
    def __init__(self):
        pass


# Date-and-time input field.
class qdatetime(str):
    def __init__(self):
        pass


# Email address input field.
class qemail(str):
    def __init__(self):
        pass


# File upload field; per-file limit is QCALC_MAX_FILE_MB (a field's 'max_mb' overrides it).
class qfile(QFile):
    pass


# Image upload field; per-file limit is QCALC_MAX_FILE_MB (a field's 'max_mb' overrides it).
class qimage(QFile):
    pass


# qCalc function field.
# for specified layout use output name as: qfunc_result_filed1, qfunc_result_field2 ..
class qfunc(str):  # qcalc function
    """QCALC passes a QFuncResult with .inputs and .outputs to the parent."""

    def __init__(self):
        pass


# Hidden field, pass the value to function call but do not display the field, e.g. func, __info
class qhide(str):
    def __init__(self):
        pass


# Hidden field whose value is omitted from the function call.
# Do not pass the value to function call and do not display the field, e.g. --#
class qhidex(str):
    def __init__(self):
        pass


# Read-only text input field up to 50 characters.
class qread(str):  # read 50
    def __init__(self):
        pass


# Regular-expression input field.
class qregex(str):
    def __init__(self):
        pass


# Text input field with a 255-character limit.
class qtext(str):  # text 255
    def __init__(self):
        pass


# Multi-line text input field with a 65535-character limit.
class qtexta(str):  # textarea 65535
    def __init__(self):
        pass


# Rich text editor input field with a 65535-character limit.
class qtexte(str):  # textedit 65535
    def __init__(self):
        pass


# Source-code editor input field.
# Language can be set with schema attrs, e.g. {"attrs": {"data-lang": "markdown"}}.
# Supported values: python (default), html, markdown, javascript.
class qcode(str):
    def __init__(self):
        pass


# Time input field.
class qtime(str):
    def __init__(self):
        pass


# Compatible unit input for a specific dimension such as length, weight, or pressure.
# No search and select drop-down is provided; the unit must be entered manually.
class quom(str):  # ft
    def __init__(self):
        pass


# Unit input accepting any valid unit such as ft, kg, or m2.
# No search and select drop-down is provided; the unit must be entered manually.
class quomx(str):
    def __init__(self):
        pass


# URL input field up to 255 characters.
class qurl(str):  # read 255
    def __init__(self):
        pass


# Text input field, search and select from drop-down
class qsel2(str):
    def __init__(self):
        pass


# Unit input field, search and select from drop-down
# Only compatible units for a specific dimension such as length, weight, or pressure are displayed in the drop-down.
class quom2(str):
    def __init__(self):
        pass


# Quantity input accepting value and any valid unit.
class qtx(str):  # val+any uom
    def __init__(self):
        pass


# Quantity input containing a value and a valid unit using simple interface.
# Could be single or multipart quantity input.
# If explicitly not specified, the default unit selection interface is select2 (improved selection) unless otherwise changed by the global preference setting uom_v2
class qt(str):  # val+uom
    def __init__(self):
        pass


# Quantity input using the select2 (improved selection) unit interface.
# Could be single or multipart quantity input.
# If explicitly not specified, the default unit selection interface is select2 (improved selection) unless otherwise changed by the global preference setting uom_v2
class qt2(str):  # val+uom2
    def __init__(self):
        pass


# Composite quantity input containing a value and a valid unit.
# Could be single or multipart quantity input.
# Experimental, use the 'qt' type instead.
class qtc(str):  # composite qty field with choice widget
    def __init__(self):
        pass


# Composite quantity input using select2 (improved selection) interface.
# Experimental, use the 'qt2' type instead.
class qtc2(str):  # composite qty field with select2 widget
    def __init__(self):
        pass


# Dynamic list input allowing item addition and deletion.
# List values can be of type float, int, str, qtexta, or qchar.
class qlist(list):  # dynamic addition/deletion possible
    pass
    # def __init__(self):
    #     pass


qlist_types = {
    qlist: ('float', float, 'val'),
    qlist[float]: ('float', float, 'val'),
    qlist[int]: ('integer', float, 'val'),
    qlist[str]: ('char', qchar, 'inp'),
    qlist[qtexta]: ('textarea', qtexta, 'texta'),
    qlist[qchar]: ('char', qchar, 'chr'),
    list: ('char', qchar, 'chr'),  # | ('float', float, 'val'), to allow for qcalc() receiving lib functions
    list[float]: ('float', float, 'val'),
    list[int]: ('integer', float, 'val'),
    list[str]: ('char', qchar, 'inp'),
    list[qtexta]: ('textarea', qtexta, 'texta'),
    list[qchar]: ('char', qchar, 'chr'),
}


# Fixed dictionary field whose items cannot be added or deleted.
# for specified layout use output name as: name_key1, name_key2
class qdict(dict):  # dynamic addition/deletion not possible
    pass
    # def __init__(self):
    #     pass


# Editable table input backed by a DataFrame. Not available for front-end calculator

class qtable(pd.DataFrame):  # pd.DataFrame
    pass
    # def __init__(self):
    #     pass


# Safe table field represented by columns and row data without exposing the DataFrame API.
class qtbl(dict):  # {'columns': [...], 'data': [[...]]} - safe table, no DataFrame API exposed
    pass


# Key/Value table input that gives the function a plain dict; a dict or dict[K, V] annotation becomes this.
class qkv(dict):
    pass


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
    Check if the given data is a non-empty mapping (dictionary) with list or tuple values.
    Example: {'a': [1, 2], 'b': [3, 4]}
    """
    return isinstance(data, Mapping) and bool(data) and isinstance(next(iter(data.values())), (list, tuple))


def is_row_based(data: list[dict]):
    """
    Check if the given data is a non-empty list or tuple of mappings (dictionaries).
    Example: [{'a': 1}, {'b': 2}]
    """
    return isinstance(data, (list, tuple)) and bool(data) and isinstance(data[0], Mapping)


def is_row_lists(data: list[list]):
    """
    Check if the given data is a non-empty list or tuple of sequences (lists or tuples).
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
        elif target_type in [
            quom, quomx, quom2, qtx, qt, qt2, qtc, qtc2
        ]:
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

"""
anno_ostrings = ['html', 'qhtml', 'qvstr', 'qpage', 'qinfo', 'qwarn',
                 'qerror']  # anno_ostrings var not used yet
anno_otypes = [qhtml, qvstr, qpage, qinfo, qwarn, qerror]  # anno_otypes var not used yet

anno_strings = [  # anno_strings var not used yet
    'bool', 'float', 'int', 'qchar', 'qcode', 'qdate', 'qdatetime', 'qdict', 'qemail', 'qfile',
    'qfl', 'qfunc', 'qimage', 'qin', 'qlist', 'qread', 'qregex', 'qsel2', 'qt', 'qt2', 'qtable',
    'qtbl', 'qtc', 'qtc2', 'qtext', 'qtexta', 'qtime', 'qtx', 'quom', 'quom2', 'quomx', 'qurl',
    'str', 'checkbox', 'checkboxselectmultiple', 'choice', 'decimal', 'duration',
    'multiplechoice', 'nullboolean', 'radio', 'range', 'rchoice', 'slug', 'textarea',
    'typedmultiplechoice', 'uuid', 'typedchoice', 'combo', 'multivalue',
    # alternative names
    'boolean', 'char', 'date', 'time', 'datetime', 'email', 'file', 'image', 'integer',
    'regex', 'text', 'select2', 'textarea', 'codeedit', 'uom', 'uomx', 'uom2', 'url'
]

anno_types = [  # anno_types not used yet
    bool, float, int, qchar, qcode, qdate, qdatetime, qdict, qemail, qfile,
    qfl, qfunc, qimage, qin, qlist, qread, qregex, qsel2, qt, qt2, qtable,
    qtbl, qtc, qtc2, qtext, qtexta, qtime, qtx, quom, quom2, quomx, qurl,
    str, range,
]


def _test():
    x = qhtml(2)
    print(type(x) is qhtml)
    print(type(x), isinstance(x, qhtml))
    print(x + '2')

    x = qpage('hello')
    print(type(x) is qpage)
    print(type(x), isinstance(x, qpage))
    print(x)


if __name__ == '__main__':
    _test()
"""


def dict2options(options, **kwargs):
    """Return a shallow copy of field options with the given overrides."""
    return {**options, **kwargs}


def field_show_zero():
    return {
        'type': 'checkbox',
        'initial': False,
        'help_text': 'Show zero-valued decisions in output',
    }
