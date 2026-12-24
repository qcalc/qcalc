# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha
# Responsibility: Build navigation for the current calculator.
"""Calculator opening, adding, and help-navigation workflows."""

import json
from django.http import QueryDict

import catalog.views
from calc import QCalAlias
from qcore import QFile
from qutil import HtmxHttpRequest
import qutil as ut

from .qcatalog.mod_qcals import QCals
from .qcatalog.mod_scope import SearchScope
from .views_calculator import calculator_form_view


class CalculatorNavigation:
    """Own request-local calculator opening, adding, and help navigation."""

    def __init__(self, request: HtmxHttpRequest):
        self.request = request

    def render_opened_calculator(self, json_str: str, part='1'):
        try:
            json_data = json.loads(json_str)
            sfname = json_data['function']
            ff = QCals.quick_find_func(sfname)
            if ff is not None:
                return calculator_form_view(
                    self.request, fname=ff, fargs=json_data['input'], part=part)
            return self.seek_cal_help(sfname, part)
        except Exception as e:
            return ut.show_modal(self.request, '', str(e), part)

    def open_input(self):
        json_str = self.request.GET.get('json', '')
        if json_str:
            return self.render_opened_calculator(
                json_str, self.request.GET.get('part', '0'))

        qf = QFile.from_request(self.request, 'io')
        if qf:
            return self.render_opened_calculator(qf.text())
        return ut.show_modal(
            self.request, '', 'Error (OPENF): Browse and select a calculator input file first')

    def seek_cal_help(self, sfname, part='1'):
        pattern = sfname if '*' in sfname else f'*{sfname}*'
        return self.seek_help(pattern, scope=SearchScope.CALCULATORS, idonly=True, part=part)

    def seek_help(self, sname, scope: SearchScope = SearchScope.ALL, idonly=False, part='1'):
        self.request.GET = self.request.GET.copy()
        self.request.GET['part'] = part
        self.request.GET['q'] = sname
        return catalog.views.search_catalog(self.request, scope, idonly)

    def add(self):
        request = self.request
        if request.method == 'POST':
            request.GET = QueryDict(mutable=True)
            for key in ('fname', 'path', 'fargs'):
                if key in request.POST:
                    request.GET[key] = request.POST[key]
            request.method = 'GET'

        sfname = request.GET.get('fname', '').strip().lower()
        spath = request.GET.get('path', '').strip()
        try:
            if sfname:
                ff = QCals.quick_find_func(sfname)
                if ff is None:
                    alias_target = QCalAlias.getp1(sfname, '')
                    alias_target = alias_target.strip().lower() if isinstance(alias_target, str) else ''
                    if alias_target:
                        ff = QCals.quick_find_func(alias_target)
                        if ff is None:
                            raise Exception(
                                f"Error (AF): Alias '{sfname}' points to missing calculator '{alias_target}'")
                if ff is not None:
                    args = request.GET.get('fargs', '').strip()
                    if not args:
                        return calculator_form_view(request, fname=ff, part='1')
                    return calculator_form_view(
                        request, fname=ff, fargs=json.loads(args), part='1')
                return self.seek_cal_help(sfname, part='1')
            if spath:
                return calculator_form_view(request, path=spath, part='1')
            return self.seek_cal_help(sfname, part='1')
        except Exception as e:
            return ut.show_modal(request, 'Add Calculator', f'Error (AF): {e}')
