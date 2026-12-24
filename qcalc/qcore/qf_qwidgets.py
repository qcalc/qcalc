# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha
# Responsibility: Render custom input controls for quantities, tables, code and other calculator fields.

from django import forms
from django.templatetags.static import static as _static
from qutil.mod_links import button_attrs as _button_attrs
from django.utils.html import escape
from django.utils.safestring import mark_safe
from django.forms import Widget
import pandas as pd
import json
from itertools import count
from functools import cached_property
from .qd_df import resize_df
from .qb_qtable import QTable
from .qf_anno import is_qtbl, wrap_actions, fullscreen_button
from qconst import TOK_ROW, TOK_COL, TOK_TABLE_RESIZE, TOK_TABLE_ED, TOK_TABLE_UPDATE, TOK_ID_PREFIX, TOK_FIELD_SEP
import re

_COL_WIDTH_OPTIONS = {'min': 'tabulator-minwidth', 'max': 'tabulator-maxwidth', 'width': 'tabulator-width'}
_ALIGNS = ('left', 'center', 'right')
_OUT_ATTRS = ('col_widths', 'align', 'page_all')
_OUT_TYPES = ('kv',)  # 'kv': a dict result shown as one Key/Value table


class TableAttrs:
    """The author ``attrs`` of a table (locks, column widths and alignment, output options) over its columns.

    Column names in ``attrs`` match on the base name, ignoring case and the ``|uom`` header suffix; a name that
    is not a column is ignored.
    """

    def __init__(self, attrs, columns):
        self.attrs = attrs or {}
        self.bases = [self._base(c) for c in columns]
        self._first = {b: i for i, b in reversed(list(enumerate(self.bases)))}

    @staticmethod
    def _base(name):
        return QTable.base_name(name).strip().casefold()

    @staticmethod
    def _out_entry(out_schema, names):
        entry = next((out_schema[n] for n in names if n in (out_schema or {})), None) or {}
        if entry.get('type') not in (None, *_OUT_TYPES):
            raise ValueError(f"out_schema type '{entry['type']}' is not supported; use {', '.join(_OUT_TYPES)}.")
        return entry

    @classmethod
    def out_type(cls, out_schema, names):
        """The ``type`` of the first of ``names`` found in ``out_schema``, or None."""
        return cls._out_entry(out_schema, names).get('type')

    @classmethod
    def for_output(cls, out_schema, names, columns):
        """The validated attrs of the first of ``names`` found in ``out_schema`` ({result: {'attrs': {...}}})."""
        return cls(cls._out_entry(out_schema, names).get('attrs'), columns).validate_out()

    def validate_out(self):
        """Raise ValueError for an attrs key that output tables do not support or a page_all that is not a bool."""
        unknown = set(self.attrs) - set(_OUT_ATTRS)
        if unknown:
            raise ValueError(f"out_schema attrs {sorted(unknown)} are not supported; use {', '.join(_OUT_ATTRS)}.")
        if 'page_all' in self.attrs and not isinstance(self.attrs['page_all'], bool):
            raise ValueError("out_schema attrs['page_all'] must be True or False.")
        return self

    @cached_property
    def locks(self):
        """(header_locked, value_locked) column index sets of an input table.

        ``attrs['readonly_cols']`` locks header and values, ``attrs['fixed_headers']`` locks only the header;
        either may be a list of column names or True for every column. Locked values also fix the rows.
        """

        def pick(spec):
            if spec is True:
                return set(range(len(self.bases)))
            names = {self._base(n) for n in (spec or [])}
            return {i for i, b in enumerate(self.bases) if b in names}

        values = pick(self.attrs.get('readonly_cols'))
        return values | pick(self.attrs.get('fixed_headers')), values

    def column_options(self, numeric=()):
        """Return ``{column index: ' tabulator-... attributes'}`` for ``attrs['col_widths']`` and ``attrs['align']``.

        ``col_widths={'Label': {'max': 360, 'wrap': True}, 'Value': {'min': 90}, 'Group': 150}``: a whole number is
        the maximum width in pixels, a dict may hold ``min``, ``max`` and ``width`` (pixels) and ``wrap`` (show long
        text on several lines). ``align={'Value': 'right'}`` sets the alignment (left, center or right) of the
        values and the header. The positions in ``numeric`` are right-aligned unless ``align`` says otherwise.
        Columns that are not listed keep the table default. Raises ValueError for a value that is not valid.
        """
        options = self._width_options(self.attrs.get('col_widths'))
        aligns = self.attrs.get('align')
        if aligns and not isinstance(aligns, dict):
            raise ValueError("attrs['align'] must be a dict of column name to left, center or right.")
        by_index = {i: 'right' for i in numeric}
        for name, align in (aligns or {}).items():
            if align not in _ALIGNS:
                raise ValueError(f"align['{name}'] must be one of {', '.join(_ALIGNS)}.")
            if self._base(name) in self._first:
                by_index[self._first[self._base(name)]] = align
        for i, align in by_index.items():
            options[i] = options.get(i, '') + f' tabulator-hozalign="{align}" tabulator-headerhozalign="{align}"'
        return options

    def style_headers(self, html, numeric=()):
        """Add the ``column_options`` attributes to the header cells of a pandas table; the only ``<th>``."""
        options = self.column_options(numeric)
        if not options:
            return html
        counter = count()
        return re.sub(r'<th>', lambda _m: f'<th{options.get(next(counter), "")}>', html)

    @staticmethod
    def add_column_metadata(html, df):
        """Add qCalc semantic metadata to pandas table headers for client renderers."""
        metadata = []
        for column in df.columns:
            series = df[column]
            values = series.dropna()
            if pd.api.types.is_bool_dtype(series):
                type_name = 'boolean'
            elif not values.empty and all(isinstance(value, bool) for value in values):
                type_name = 'boolean'
            elif pd.api.types.is_datetime64_any_dtype(series):
                type_name = 'datetime'
            elif pd.api.types.is_numeric_dtype(series):
                type_name = 'number'
            elif not values.empty and all(isinstance(value, pd.Timestamp) for value in values):
                type_name = 'datetime'
            else:
                type_name = 'text'
            # Keep the full type classification ready for future client-side
            # formatting; currently only boolean metadata is emitted because
            # it is the type consumed by the table checkbox renderer.
            metadata.append({
                'type': type_name,
                'key': str(column),
                'nullable': str(bool(series.isna().any())).lower(),
            } if type_name == 'boolean' else None)

        counter = count()

        def annotate(match):
            index = next(counter)
            if index >= len(metadata) or metadata[index] is None:
                return match.group(0)
            attrs = match.group(1) or ''
            for key, value in metadata[index].items():
                attrs += f' data-qcalc-{key}="{escape(value)}"'
            return f'<th{attrs}>'

        return re.sub(r'<th(\s[^>]*)?>', annotate, html)

    def _width_options(self, specs):
        if not specs:
            return {}
        if not isinstance(specs, dict):
            raise ValueError("attrs['col_widths'] must be a dict of column name to width.")
        options = {}
        for name, spec in specs.items():
            spec = {'max': spec} if isinstance(spec, int) and not isinstance(spec, bool) else spec
            if not isinstance(spec, dict) or not set(spec) <= {*_COL_WIDTH_OPTIONS, 'wrap'}:
                raise ValueError(f"col_widths['{name}'] must be a whole number or a dict with min, max, width, wrap.")
            for key in _COL_WIDTH_OPTIONS:
                if key in spec and (not isinstance(spec[key], int) or isinstance(spec[key], bool) or spec[key] <= 0):
                    raise ValueError(f"col_widths['{name}']['{key}'] must be a positive whole number of pixels.")
            if spec.get('min', 0) > spec.get('max', float('inf')):
                raise ValueError(f"col_widths['{name}']: min cannot be greater than max.")
            if self._base(name) not in self._first:
                continue
            text = ''.join(f' {attr}="{spec[key]}"' for key, attr in _COL_WIDTH_OPTIONS.items() if key in spec)
            if spec.get('wrap'):
                text += ' tabulator-formatter="textarea"'
            options[self._first[self._base(name)]] = text
        return options

    def enforce(self, posted, baseline):
        """Restore locked headers and values of a posted table from its baseline (the field's initial table).

        The columns of this object must be the baseline's. Raises ValueError when a locked column was removed,
        or rows were added or deleted while values are locked.
        """
        headers, values = self.locks
        if not headers:
            return posted
        columns = list(posted['columns'])
        data = [list(r) for r in posted['data']]
        if max(headers) >= len(columns):
            raise ValueError('Locked columns cannot be removed.')
        if values and len(data) != len(baseline['data']):
            raise ValueError('Rows cannot be added or deleted in a table with locked values.')
        for i in headers:
            columns[i] = baseline['columns'][i]
        for i in values:
            for row, base_row in zip(data, baseline['data']):
                row.extend([""] * (i + 1 - len(row)))
                row[i] = base_row[i]
        return dict(posted, columns=columns, data=data)


class ButtonWidget(Widget):
    def __init__(self, field_meta, variant, **kwargs):
        super().__init__(**kwargs)
        self.caption = field_meta['initial']
        # self.caption = field_meta['label']
        self.btnid = field_meta['attrs']['id']
        self.variant = variant
        self.button = field_meta.get('button')
        self.func = field_meta.get('button_func', '')

    def get_variant(self):
        v = {
            "type": "button",
            "onclick": "",
            "class": "btn btnimg",
            "icon": "",  # warning: icon if defined can be event.target
            "xdef": "",
            "xcap": ""
        }
        # if self.variant == '+':
        #     v.update({"class": "btn btn-t imgbtn", "icon": "icon-plus3", "xcap": None})
        # elif self.variant == '-':
        #     v.update({"class": "btn btn-t imgbtn", "icon": "icon-minus3", "xcap": None})
        if self.variant == '0':
            v.update({"class": "btn btn-info btncmd", "xcap": ""})
        return v

    def render(self, name, value, attrs=None, renderer=None):
        v = self.get_variant()
        if self.button:
            v['xdef'] = _button_attrs(self.button, self.func)
        clk = f' onclick="{v['onclick']}"' if v['onclick'] else ""
        ico = f'<i class="{v['icon']}"></i>' if v['icon'] else ""
        button_html = (f'<button type="{v['type']}" name="{name}" id="{self.btnid}" '
                       f'class="{v['class']}"{clk} {v['xdef']}>{ico}{self.caption}</button>')  #
        return mark_safe(button_html)


class HtmlWidget(Widget):
    def __init__(self, *args, **kwargs):
        super(Widget, self).__init__(*args, **kwargs)
        self.attrs = {}

    def render(self, name, value, attrs=None, renderer=None):
        return mark_safe(value)


class CodeWidget_codemirror(Widget):
    @property
    def media(self):
        return forms.Media(
            css={'all': [
                _static("vendor/codemirror/5.65.5/codemirror.min.css"),
                _static("vendor/codemirror/5.65.5/dracula.min.css"),
                _static("vendor/codemirror/5.65.5/dialog.min.css"),
            ]},
            js=[_static("vendor/codemirror/5.65.5/codemirror.min.js"),
                _static("vendor/codemirror/5.65.5/mode/python.min.js"),
                _static("vendor/codemirror/5.65.5/mode/xml.js"),
                _static("vendor/codemirror/5.65.5/mode/javascript.js"),
                _static("vendor/codemirror/5.65.5/mode/css.js"),
                _static("vendor/codemirror/5.65.5/mode/htmlmixed.js"),
                _static("vendor/codemirror/5.65.5/mode/markdown.js"),
                _static("vendor/codemirror/5.65.5/matchbrackets.min.js"),
                _static("vendor/codemirror/5.65.5/closebrackets.min.js"),
                _static("vendor/codemirror/5.65.5/dialog.min.js"),
                _static("vendor/codemirror/5.65.5/searchcursor.min.js"),
                _static("vendor/codemirror/5.65.5/search.min.js"),
                ]
        )

    def __init__(self, id_, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.id = id_

    def render(self, name, value, attrs=None, renderer=None):
        merged_attrs = dict(self.attrs)
        if attrs:
            merged_attrs.update(attrs)
        merged_attrs.setdefault('data-lang', 'python')

        disabled = bool(merged_attrs.pop('disabled', False))
        readonly = bool(merged_attrs.pop('readonly', False))
        merged_attrs.pop('id', None)
        merged_attrs.pop('name', None)

        extra_attrs = []
        for key, attr_value in merged_attrs.items():
            if attr_value is None or attr_value is False:
                continue
            if attr_value is True:
                extra_attrs.append(f' {key}')
            else:
                extra_attrs.append(f' {key}="{escape(str(attr_value))}"')
        extra_attrs_str = ''.join(extra_attrs)

        ret = str(self.media)
        ret += '''
        <style>
            .CodeMirror {
                border: 1px solid #ccc;
                height: 250px;
                min-height: 100px;
                resize: vertical;
                font-family: 'IBM Plex Mono', Consolas, monospace !important;
            }
            .CodeMirror pre,
            .CodeMirror textarea,
            .CodeMirror .CodeMirror-line,
            .CodeMirror .CodeMirror-line-like,
            .CodeMirror .CodeMirror-code {
                font-family: 'IBM Plex Mono', Consolas, monospace !important;
            }
            .CodeMirror-lines {
                position: relative;
            }
            .CodeMirror-lines::after {
                border-left: 1px solid rgba(255, 255, 255, 0.18);
                content: "";
                height: 100%;
                left: 100ch;
                pointer-events: none;
                position: absolute;
                top: 0;
            }
            .CodeMirror-dialog input {
                background-color: transparent !important;
                caret-color: currentColor;
                color: inherit !important;
            }
            .elem-wrapper.fullscreen-local .CodeMirror {
                height: calc(100vh - 16px);
                height: calc(100dvh - 16px);
            }
            .code-widget-menu {
                position: relative;
            }
            .code-widget-menu-panel {
                min-width: 180px;
                position: absolute;
                right: 0;
                top: calc(100% + 6px);
                z-index: 30;
            }
            .code-widget-menu-panel .dropdown-item {
                cursor: pointer;
            }
        </style>
        '''
        ret += f'''
        <div class="elem-wrapper block-wrap dark-surface">
        <textarea id="{self.id}" name="{name}"{extra_attrs_str}{' disabled' if disabled else ''}{' readonly' if readonly else ''}>{escape(value) if value else ""}</textarea>
        <div class="wrap-actions">
            <div class="code-widget-menu">
                <button type="button" class="wrap-actions-btn" title="Code actions"
                        aria-label="Code actions" onclick="toggleCodeMirrorWidgetMenu(this, '{self.id}_menu')">
                    <i class="icon-menu"></i>
                </button>
                <div id="{self.id}_menu" class="dropdown-menu cal-menu dropdown-menu-right code-widget-menu-panel">
                    <button type="button" class="dropdown-item" onclick="codeMirrorWidgetMenuAction('{self.id}', 'find')">Find (Ctrl+F)</button>
                    <button type="button" class="dropdown-item" onclick="codeMirrorWidgetMenuAction('{self.id}', 'replace')">Replace (Ctrl+Shift+F)</button>
                    <div class="dropdown-divider"></div>
                    <button type="button" class="dropdown-item" onclick="codeMirrorWidgetMenuAction('{self.id}', 'copy')">Copy all</button>
                    <button type="button" class="dropdown-item" onclick="codeMirrorWidgetMenuAction('{self.id}', 'paste')">Paste (replace)</button>
                    <button type="button" class="dropdown-item" onclick="codeMirrorWidgetMenuAction('{self.id}', 'clear')">Clear</button>
                    <div class="dropdown-divider"></div>
                    <button type="button" class="dropdown-item" onclick="codeMirrorWidgetMenuAction('{self.id}', 'upload')">Upload from file</button>
                    <button type="button" class="dropdown-item" onclick="codeMirrorWidgetMenuAction('{self.id}', 'save')">Save to file</button>
                </div>
            </div>
            {fullscreen_button()}
        </div>
         <input type="file" id="{self.id}_upload" accept=".py,text/x-python" class="inputfile"
             onchange="uploadCodeMirrorWidget(this, '{self.id}')">
        </div>
        <script>initializeCodeMirrorWidget("{self.id}");</script>
        '''
        # background-color: #282a36; is dracula theme background
        return mark_safe(ret)


class TextDataListWidget(forms.TextInput):
    def __init__(self, list_id, list_exists, data_list, name, *args, **kwargs):
        super(TextDataListWidget, self).__init__(*args, **kwargs)
        self._name = name
        self._list = data_list
        self.list_id = list_id
        self.list_exists = list_exists
        self.attrs.update({'list': 'list__%s' % self.list_id})

    def render(self, name, value, attrs=None, renderer=None):
        text_html = super(TextDataListWidget, self).render(name, value, attrs=attrs)
        result = text_html
        if not self.list_exists:
            data_list = '<datalist id="list__%s">' % self.list_id
            for item in self._list:
                data_list += f'<option value="{item[0]}">{item[1]}</option>'
            data_list += '</datalist>'
            result += data_list
        return mark_safe(result)  # dj5


class SelectDataListWidget(forms.Select):
    def __init__(self, list_id, list_exists, data_list, name, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._name = name
        self._list = data_list
        self.list_id = list_id
        self.list_exists = list_exists
        self.attrs.update({'data-list': 'list__%s' % self.list_id})

    def render(self, name, value, attrs=None, renderer=None):
        original_attrs = dict(self.attrs)
        merged = dict(self.attrs)
        if attrs:
            merged.update(attrs)

        if merged.get('readonly'):
            self.attrs = {k: v for k, v in self.attrs.items() if k != 'readonly'}
            merged.pop('readonly', None)
            merged['disabled'] = True
            hidden = f'<input type="hidden" name="{name}" value="{escape(value)}">'
            try:
                text_html = super().render(name, value, attrs=merged)
            finally:
                self.attrs = original_attrs
            result = hidden + text_html
        else:
            try:
                text_html = super().render(name, value, attrs=merged)
            finally:
                self.attrs = original_attrs
            result = text_html
        if not self.list_exists:
            data_list = '<datalist id="list__%s">' % self.list_id
            for item in self._list:
                data_list += f'<option value="{item[0]}">{item[1]}</option>'
            data_list += '</datalist>'
            result += data_list
        return mark_safe(result)  # dj5


class QtyWidget(forms.MultiWidget):
    # template_name = 'qty.html'

    def __init__(self, widgets, fnames, fvalues):
        super(QtyWidget, self).__init__(widgets)
        self.fnames = fnames
        self.fvalues = fvalues
        self.readonly = False

    def render(self, name, value, attrs=None, renderer=None):
        html = ''
        if all(x is None for x in value):
            value = self.fvalues

        parent_attrs = dict(getattr(self, 'attrs', {}) or {})
        if attrs is not None:
            parent_attrs.update(attrs)
        self.readonly = bool(parent_attrs.get('readonly', False))

        for w, n, v in zip(self.widgets, self.fnames, value):
            child_attrs = dict(getattr(w, 'attrs', {}) or {})
            if attrs is not None:
                child_attrs.update(attrs)

            if self.readonly:
                if isinstance(w, forms.Select):
                    child_attrs.pop('readonly', None)
                    child_attrs['disabled'] = True
                    html += f'<input type="hidden" name="{n}" value="{escape(v)}">'
                    html += w.render(n, v, attrs=child_attrs or None)
                else:
                    child_attrs['readonly'] = True
                    html += w.render(n, v, attrs=child_attrs or None)
            else:
                html += w.render(n, v, attrs=child_attrs or None)
        return mark_safe(html)

    def value_from_datadict(self, data, files, name):
        # Django MultiWidget defaults to "<parent>_<suffix>" keys during extraction,
        # but QtyWidget renders children with explicit field names (self.fnames),
        # which may include TOK_INDEX_SEP ('__'). Read using those exact names so
        # multipart qty inputs (qtc/qtc2) don't lose unit values on POST.
        values = []
        for widget, field_name in zip(self.widgets, self.fnames):
            values.append(widget.value_from_datadict(data, files, field_name))
        return values


class TabulatorWidget(Widget):
    def __init__(self, cid, class_, *args, **kwargs):
        super(Widget, self).__init__(*args, **kwargs)
        self.attrs = {}
        self.cid = cid
        self.class_ = class_

    def render(self, name, value, attrs=None, renderer=None):
        defa_mode = "edit"
        if isinstance(value, pd.DataFrame):  # data from django
            df = value
            resize = []
            mode = defa_mode  # default
        elif isinstance(value, dict):  # input from json file
            if is_qtbl(value):
                # | {'data': [1, 2], 'columns': ['a']}
                df = pd.DataFrame(
                    data=value["data"],
                    columns=value["columns"],
                    index=value.get("index"),
                )
            else:
                # | {'a': [1, 2], 'b': [3, 4]} - is_column_based
                # | ordinary dict (dict of lists, etc.)
                df = pd.DataFrame(value)
            resize = value.get('shape', [])
            mode = defa_mode
        elif isinstance(value, list):
            # | [{'a': 1}, {'b': 2}] - is_row_based
            # | [[1, 2], [3, 4]] - is_row_lists
            # | [1, 2, 3, 4] - pure list
            # | orient="records"
            df = pd.DataFrame(value)
            resize = []
            mode = defa_mode
        else:  # data from JS (JSON string)
            try:
                value = json.loads(value)
                # df = pd.DataFrame(data=value['data'], columns=value['columns'])
                if isinstance(value, list):
                    # | is_row_based, is_row_lists, pure list
                    # | orient="records"
                    df = pd.DataFrame(value)

                elif isinstance(value, dict):
                    if is_qtbl(value):
                        # orient="split"
                        df = pd.DataFrame(
                            data=value["data"],
                            columns=value["columns"],
                            index=value.get("index"),
                        )
                    else:  # | is_column_based(value)
                        # | ordinary dict
                        df = pd.DataFrame(value)
                else:
                    raise ValueError(f"Error (TEW2): Unsupported DataFrame format for table {name}")
            except Exception as e:
                # e.args = (f'Error (TEW2): Invalid value {value} for table {name}',)
                e.args = (f'Error (TEW2): Invalid value for table {name}',)
                raise e
            resize = value.get('shape', [])
            mode = value.get('mode', '')  # edit, display

        mode = mode if self.class_ == '' else ('edit' if self.class_ == 'table-in' else 'display')
        table_attrs = TableAttrs(self.attrs, df.columns)
        lock_headers, lock_values = table_attrs.locks
        extra_cols = 0  # if "Edit" in df.columns else 0  # before resizing
        cur_nrow = len(df)
        cur_ncol = len(df.columns) - extra_cols
        if len(resize) == 0 and cur_nrow == 0 and cur_ncol > 0:
            nrow = 1
            ncol = cur_ncol
            if nrow != cur_nrow or ncol != cur_ncol:
                df = resize_df(df, nrow, ncol, extra_cols)
                extra_cols = 0  # if "Edit" in df.columns else 0  # after resizing
        elif len(resize) > 0:  # or cur_nrow == 0 or cur_ncol <= 0:
            nrow = max(int(resize[0]), 0)
            ncol = max(int(resize[1]), 0)
            if lock_values:
                nrow = cur_nrow
            if lock_headers:
                ncol = max(ncol, max(lock_headers) + 1)
            if nrow != cur_nrow or ncol != cur_ncol:
                df = resize_df(df, nrow, ncol, extra_cols)
                extra_cols = 0  # if "Edit" in df.columns else 0  # after resizing

        # | making it 0 based row index
        # df.index = range(1, len(df) + 1)
        row = len(df)
        col = len(df.columns) - extra_cols

        # df = df.apply(lambda col: col.map(QFormatter().df))  # | dont apply format for table-in
        html = df.to_html(
            table_id=f"{self.cid}_{name}",
            classes=f'table table-responsive table-in {self.cid}',  # display, class=hidden
            na_rep='None',
            # float_format=qformatter().format,
            index=False,
        )
        lock_attrs = (' data-lock-headers="true"' if lock_headers else '') + \
                     (' data-lock-rows="true"' if lock_values else '')
        html = html.replace(
            '<table ',
            f'<table data-interactive-ignore="true"{lock_attrs} ',
            1,
        )
        widths = table_attrs.column_options()
        if lock_headers or widths:
            # | Tabulator reads tabulator-* attributes of <th> as column options; the header cells are the only <th>
            th_index = iter(range(len(df.columns)))

            def lock_th(_match):
                i = next(th_index, -1)
                opts = ' tabulator-editabletitle="false"' if i in lock_headers else ''
                if i in lock_values:
                    # | a fully locked table needs no tint: nothing editable is left to tell it apart from
                    cls = 'q-col-locked' + (' q-col-all' if len(lock_values) == len(df.columns) else '')
                    opts += f' tabulator-editor="false" tabulator-cssclass="{cls}"'
                elif i in lock_headers:
                    opts += ' tabulator-cssclass="q-col-fixed-head"'
                return f'<th{opts}{widths.get(i, "")}>'

            html = re.sub(r'<th>', lock_th, html)

        html = TableAttrs.add_column_metadata(html, df)

        # if mode == 'edit' and extra_cols == 0:
        #     html = html

        id_base = f'{TOK_ID_PREFIX}{self.cid}{TOK_FIELD_SEP}{name}'
        row_name = f'{name}{TOK_ROW}'
        col_name = f'{name}{TOK_COL}'
        row_id = f'{id_base}{TOK_ROW}'
        col_id = f'{id_base}{TOK_COL}'
        resize_name = f'{name}{TOK_TABLE_RESIZE}'
        resize_id = f'{id_base}{TOK_TABLE_RESIZE}'
        ed_name = f'{name}{TOK_TABLE_ED}'
        ed_id = f'{id_base}{TOK_TABLE_ED}'
        update_name = f'{name}{TOK_TABLE_UPDATE}'
        update_id = f'{id_base}{TOK_TABLE_UPDATE}'

        ed = 'Display' if mode == 'edit' else 'Edit'
        row_ro = ' readonly' if lock_values else ''
        row_inp = f'<label for="{row_id}">Row:</label>' + \
                  f'<input type="text" name="{row_name}" value="{row}" id="{row_id}" class="vt mr-2"{row_ro} data-interactive-ignore="true">'
        col_inp = f'<label for="{col_id}">Col:</label>' + \
                  f'<input type="text" name="{col_name}" value="{col}" id="{col_id}" class="vt mr-2" data-interactive-ignore="true">'
        rsz_btn = f'<button type="button" name="{resize_name}" id="{resize_id}" ' + \
                  f'class="btn btn-info btncmd mr-2" data-interactive-ignore="true">Resize</button>'
        ed_btn = f'<button type="button" name="{ed_name}" id="{ed_id}" ' + \
                 f'class="btn btn-info btncmd tbl-ed" data-interactive-ignore="true">{ed}</button>'

        if mode == 'edit':
            upd_btn = f'<button type="button" name="{update_name}" id="{update_id}" ' + \
                      f'class="btn btn-info btncmd mr-2" data-interactive-ignore="true" disabled>Update</button>'
            html += f'<span>{upd_btn}{row_inp}{col_inp}{rsz_btn}{ed_btn}</span>'
        else:
            html += f'<span>{row_inp}{col_inp}{rsz_btn}{ed_btn}</span>'

        # Seed the hidden table payload on first render so POST already has
        # a valid table value even before tabulator-in.js runs its sync step.
        payload = {
            "data": [
                ["" if pd.isna(cell) else cell for cell in row_vals]
                for row_vals in df.values.tolist()
            ],
            "columns": [str(col_name) for col_name in df.columns.tolist()],
            "shape": [str(row), str(col)],
            "mode": mode,
        }
        # Keep JSON serialization tolerant of numpy/pandas scalar objects.
        payload_json = json.dumps(
            payload,
            default=lambda value: value.item() if hasattr(value, "item") else str(value),
        )
        # HTML-escape JSON because it is embedded inside an attribute value.
        hidden_field = f'<input type="hidden" name="{name}" value="{escape(payload_json)}" id="{id_base}">'
        html = hidden_field + wrap_actions(html, 'table-wrap')
        return mark_safe(html)
