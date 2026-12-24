# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha
# Responsibility: Resolve catalog ancestry and help paths and build calculator navigation URLs.
from .qcatalog.mod_qcals import QCals
from .qcatalog.mod_qty_catalog import QtyCatalog
from django.conf import settings
from qutil import fid2help_file
from pathlib import Path
from qcore import complex_input_url, serialize_scalar_input_or_none


def ancestors(page_id, page_type='c'):
    aids = []
    if page_type == 'c':
        node = QCals.calc_root.get_node_by_id(page_id)  # unique id
        if node: aids = node.get_ancestor_ids()
    elif page_type == 'q':
        node = QtyCatalog.root.get_node_by_id(page_id)  # unique id
        if node: aids = node.get_ancestor_ids()
    return aids


def get_help_path(func_id, qty=False):
    help_file, help_file_opt = fid2help_file(func_id, qty)  # considers user catalog name and demo function

    def check_help_file(help_file):
        help_path = Path(settings.HELP_FILES_DIR) / help_file
        # | if .html help does not exist check also .md file
        # | if .md file exists then returns it otherwise return the non-existent .html file path
        # | currently .html help file can be edited online by 'super' user
        if not help_path.exists():  # which is a .html file
            help_path_md = help_path.with_suffix('.md')
            help_path = help_path_md if help_path_md.exists() else None
        return help_path

    help_path = check_help_file(help_file)
    if not help_path:
        help_path = check_help_file(help_file_opt)

    # Return the primary HTML path even if it does not exist.
    return help_path or Path(settings.HELP_FILES_DIR) / help_file


def furl_from_json(func_id, json_data, json_data_type):
    # print(json_data)
    json_data_copy = json_data
    furl = f'/calc/{func_id}/'
    args_str = ''
    empties = 0
    for name in json_data_copy:
        val = json_data_copy[name]
        if json_data_type[name] in complex_input_url:
            empties += 1
            return ''
            # continue
        if isinstance(val, (list, tuple)):
            return ''
        elif val == '' or val is None:
            empties += 1
            continue
        else:
            sc_val = serialize_scalar_input_or_none(val, json_data_type[name])
            if sc_val is None:
                empties += 1
                return ''
                # continue
            val = sc_val
        args_str += f'{name}/{val}/'

    furl += args_str
    if empties > 0: furl += '---/'
    return furl


def xpr2loop(xpr: str):
    return xpr + "/varx_start/1/varx_stop/1/varx_step/1/step_round/2"
