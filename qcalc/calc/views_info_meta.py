# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha

import qconst
import qutil as ut
from qvars import qfunc_dict_layout

from .mod_cutil import get_help_path
from .qcatalog.mod_scope import CalScope
from .mod_layout_dynamic import has_dynamic_layout
from .mod_prefs import declared_prefs
from .qcatalog.mod_qcals import QCals
from qcore.mod_info_keys import INFO_OVERRIDE_KEYS

_STATIC_SIDES = {
    'input': ('input_columns', 'inp1'),
    'output': ('output_columns', 'out1'),
}


def refresh_template(info):
    # | derive the template from the effective layout and columns
    info['template'] = 'dynamic' if has_dynamic_layout(info) else CalculatorMetadata.static_template_name(info)


def resolve_static_side(info, side, all_fields):
    """Fix the column count of a side of a static template once its resolved field list is known.

    info['inp1'] / info['out1'] must already hold the resolved field list. Two explicit columns
    with a group that covers every field get the fields split in half, so column 2 is not empty.
    """
    columns_key, group_key = _STATIC_SIDES[side]
    group1 = list(info.get(group_key) or [])
    columns = CalculatorMetadata.side_columns(info.get(columns_key), group1, all_fields)
    if columns == 2 and not set(all_fields) - set(group1):
        info[group_key] = list(all_fields)[:(len(all_fields) + 1) // 2]
    info[columns_key] = columns
    info['template'] = CalculatorMetadata.static_template_name(info)


def normalize_layout_blocks(blocks, spec_source):
    if not isinstance(blocks, list):
        return blocks

    result = []
    for block in blocks:
        if not isinstance(block, dict):
            continue

        block = dict(block)
        kind_value = block.get('kind')
        if kind_value is None:
            kind_value = 'tabs' if block.get('tabs') else 'fields'
        kind = str(kind_value).strip().lower()

        if kind == 'tabs':
            block['kind'] = 'tabs'
            block['tabs'] = [
                {**tab, 'fields': ut.specified_args(spec_source, tab.get('fields', []), empty_spec='')}
                for tab in block.get('tabs', [])
                if isinstance(tab, dict)
            ]
        else:
            block['kind'] = 'fields'
            block['fields'] = ut.specified_args(spec_source, block.get('fields', []), empty_spec='')

        result.append(block)

    return result


class CalculatorMetadata:
    """Build a fresh metadata document for one calculator."""

    def __init__(self, func_id, scope: CalScope = CalScope.ALL):
        self.func_id = func_id
        self.scope = scope

    @staticmethod
    def _template_name(layout, input_columns, output_columns):
        icol = '2' if input_columns == 2 else ''
        ocol = '2' if output_columns == 2 else ''
        return f't{icol}b{ocol}' if layout == 'tb' else f'l{icol}r{ocol}'

    @staticmethod
    def side_columns(columns, group1, all_fields=None):
        """Return the column count for one side of a static template."""
        if columns in (1, 2):
            return columns
        if all_fields is None or isinstance(group1, str):
            return 1 if group1 == '*' else 2
        return 2 if set(all_fields) - set(group1 or []) else 1

    @classmethod
    def static_template_name(cls, info):
        return cls._template_name(
            info.get('layout', 'lr'),
            cls.side_columns(info.get('input_columns'), info.get('inp1', '*')),
            cls.side_columns(info.get('output_columns'), info.get('out1', '*')),
        )

    def build(self):
        doc = self._defaults()
        info = doc['info']
        func_info = QCals.run_func_info(self.func_id, self.scope)
        for key in INFO_OVERRIDE_KEYS:
            if key in func_info:
                info[key] = func_info[key]
        self._step2_into_inserts(info)
        doc['declared'] = self._resolve_layout(info, func_info)
        doc['name'] = self.func_id
        for side in ('top', 'bottom'):
            if side in func_info.get('images', {}):
                info['images'][side] = func_info['images'][side]
        self._normalize_fields(info)
        return doc

    def _defaults(self):
        func_id = self.func_id
        json_doc = {}
        json_doc['help'] = 'y' if get_help_path(func_id).exists() else 'nohelp.html'  # internal
        json_doc['clean'] = False  # if form has clean_data or not # internal

        json_doc['info'] = {  # func__info() should return following dict
            'name': func_id,  # internal, string, auto
            'title': 'Calculate ' + ut.variable_to_title(func_id),  # string
            'desc': '',  # string
            'calculate': 'Calculate',  # calculate button caption
            'schema': {},  # {"arg1":{props}, "arg2":{props}, ... }
            # where props are 'type', 'initial', 'choices', 'attr', 'widget', 'required', 'disabled',
            # 'label', 'label_suffix', 'help_text', 'error_messages', 'validators', 'localize'
            # 'attr':{'size':n, 'readonly':True, ...}
            'out_schema': {},
            # {"Result Name":{'type':'map', 'attrs':{'col_widths':{}, 'align':{}, 'page_all':bool}}, ...} output tables; 'map' shows a dict as a Key/Value table ('result' = a top-level dict)
            # input interaction patterns
            'interactive': False,  # effective value is resolved per request (mod_prefs.resolve_effective_prefs)
            'autofill': {},  # {"arg1":{"fields":["autof1","autof2",...], "autofill":{"arg1v1":[v1,v2,...],...}}, ...}
            'related': {},  # v4.21 {"1":{"fields":{"arg1":i1,"arg2":i2,...},"relation":{}},"2":...}
            'showhide': {},
            # v4.21 {"arg1":{"fields":['shf1','shf2',...], "callback":'fname' or '@ condn' or not mentioned/'' },...}
            'anyof': {},  # v4.21 {"1":{"fields":['aof1','aof2',...]},...}
            'reload': {},
            # {"arg1":{"fields":['rf1','rf2',...]},...} rebuild the form when arg1 changes, reset the fields
            # visual aids
            'images': {},  # {'top':['img1',...],'bottom':['img1',...],left and right not supported}
            # layout
            'layout': 'lr',  # 'lr' or 'tb', effective value is resolved per request (mod_prefs)
            'inp1': '*',  # array or css string, parameter filtering
            'out1': '*',  # array or css string, parameter filtering
            'input_columns': None,  # 1 or 2; the explicit count is authoritative for both dynamic and static
            # templates. None: dynamic infers it from blocks, static from whether inp1 covers all fields
            'output_columns': None,  # 1 or 2, same rules as input_columns, using out1
            'input_blocks': [],  # ordered block layout for input side
            'output_blocks': [],  # ordered block layout for output side
            'template': 'lr',  # internal
            # extra front end logic
            'onsubmit': '',
            'script': '',  # string e.g. 'function cfn(v){return v>100;}'
            'qsel2': False,  # internal
            'qlist': False,  # internal
            'table_out': False,  # internal - auto calculated if it is an output table
            'table_in': False,  # internal - auto calculated if it is an input table
            'kins': '',  # comma separated cal list meant to be sepcified through qfunc_info.json
            'tags': '',  # comma separated tag list meant to be specified through qfunc_info.json
            'xpr': True,  # internal
            'url': True,  # internal
            'loop': False,  # internal, True,
            'step2': [],
            'cost': False,  # internal
            'single_instance': False,  # internal
            'single_instance_key': '',  # internal
            'provides_data': {},
            'consumes_data': {},
            'rate_domain': '',
            'inserts': {},
            'table_out_all': False,  # True shows all rows of output tables (no pagination)
            # comma separated list of words with proper case that needs to be unchanged
            # during title case conversion for this calculator function
            'proper': '',
            'remember': True,
            'recall': True,  # False: do not recall the remembered input
        }
        return json_doc

    def _step2_into_inserts(self, info):
        """Input-source entries (and any entry with place) render in an insert slot, available before Calculate."""
        inserts = dict(info['inserts'])
        for entry in info['step2']:
            slot = entry.get('place') or ('form_bottom' if entry.get('source') == 'input' else '')
            if slot:
                inserts[slot] = inserts.get(slot, '') + ut.step2_html(entry, self.func_id)
        info['inserts'] = inserts

    def _resolve_layout(self, info, func_info):
        declared = set(declared_prefs(func_info))
        if info['layout'] not in qconst.QCALC_LAYOUTS:
            info['layout'] = 'lr'
            declared.discard('layout')

        if has_dynamic_layout(info):
            info['template'] = 'dynamic'
        else:
            info['template'] = self.static_template_name(info)

        tmpl = qfunc_dict_layout.get(self.func_id, '')
        if tmpl != '':
            info['layout'] = tmpl
            declared.add('layout')
        if info['layout'] == '':
            tmpl = qfunc_dict_layout.get('default', '')
            if tmpl != '':
                info['layout'] = tmpl
        return sorted(declared)

    @staticmethod
    def _normalize_fields(info):
        info['tags'] = ut.css2strs(info['tags']) if info['tags'] else []
        kins = ut.css2strs(info['kins']) if info['kins'] else []
        info['kins'] = [(cal, QCals.calc_root.get_node_by_id(cal).title) for cal in kins]
        info['proper'] = ut.css2proper_dict(info['proper'])


def read_calculator_metadata(func_id, scope: CalScope = CalScope.ALL):
    return CalculatorMetadata(func_id, scope).build()
