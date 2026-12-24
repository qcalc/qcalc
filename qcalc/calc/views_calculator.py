# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha
# Responsibility: Coordinate calculator form processing and render the selected template.
"""Calculator form/core views and shared calculator rendering."""

import time
import traceback
from django.shortcuts import render
from qutil.mod_commands import CalcCommand, STRUCTURAL_COMMANDS
from qutil import HtmxHttpRequest
import qutil as ut

from .views_request import CalculatorRequestProcessor
from .views_step2 import Step2Processor


def calculator_form_view(request: HtmxHttpRequest, **dictf):
    def get_template(part):
        return {
            '0': 'gen-calculator.html',
            '1': 'gen-calculator-partial.html',
            '2': 'insert-calculator-form-partial.html',
        }.get(part, 'gen-calculator-partial.html')

    part = '1'
    if request.method == 'GET':
        part = request.GET.get('part', dictf.get('part', '0'))
    elif request.method == 'POST':
        part = request.GET.get('part', dictf.get('part', '2'))

    try:
        CalculatorRequestProcessor(request, dictf).prepare()
        if request.fs.cmd == CalcCommand.RUN_STEP:
            return Step2Processor(request, calculator_form_view).from_form()

        structural = (
            request.fs.cmd in STRUCTURAL_COMMANDS
            or request.headers.get('X-QCalc-Structural-Cmd') == '1'
            or request.POST.get('qcalc_structural_cmd') == '1'
        )
        if request.method == 'POST' and not structural:
            template = request.json_doc['info'].get('template', '')
            if template == 'dynamic':
                template = 'layout-output-dynamic-section.html'
            elif template == '' or template in ['l2r', 'lr', 't2b', 'tb']:
                template = 'layout-output-1-section.html'
            else:
                template = 'layout-output-2-section.html'
        else:
            template = get_template(part)

        return render_calculator_template(request, template, request.context)
    except Exception as e:
        return ut.show_modal(request, '', str(e), part)


def calculator_core_view(request: HtmxHttpRequest, **dictf):
    try:
        CalculatorRequestProcessor(request, dictf).prepare()
        return render_calculator_template(request, 'gen-calculator-core.html', request.context)
    except Exception as e:
        return ut.show_modal(request, '', str(e))


def render_calculator_template(request, template, context):
    request.times['render starts'] = time.time()
    try:
        ret = render(request, template, context)
    except Exception as e:
        traceback.print_exc()
        ret = ut.show_modal(request, 'Render', f'Error (R): {e}')
    request.times['render (ms)'] = int((time.time() - request.times['render starts']) * 1000)
    return ret
