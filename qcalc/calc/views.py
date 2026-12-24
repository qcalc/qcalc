# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha
# Responsibility: Route calculator requests and handle authorization, search, help and user actions.

import qvars
from qutil.mod_commands import CalcCommand
from calc import QTemp, QJson, QPref, QKeep, QMem, QSave, StdJson
from django.shortcuts import render
from django.http import HttpResponse, JsonResponse
from django.utils.html import format_html
from django.views.decorators.http import require_POST
from .qcatalog.mod_qcals import QCals
from .qcatalog.mod_scope import SearchScope
from .qcatalog.mod_ucals import get_uc_list
from .mod_cutil import get_help_path
from .views_request import CalculatorRequestProcessor
from .views_navigation import CalculatorNavigation
from .views_calculator import (
    calculator_form_view,
    calculator_core_view,
    render_calculator_template,
)
from .views_info_meta import CalculatorMetadata
from qutil import HtmxHttpRequest, url_to_user_expr
from qcore import QFile, QEncoderBase
import qutil as ut
import json
import logging

logger = logging.getLogger(__name__)


@require_POST
def q2cal_search(request: HtmxHttpRequest):
    from calculators.all.general.user.cal_chat import q2cal

    query = request.POST.get('query', '').strip()
    if not query:
        return HttpResponse(format_html(
            '<div class="alert alert-danger" role="alert">{}</div>',
            'Enter a calculation to search for.',
        ))

    try:
        result = q2cal(query, request.POST.get('n', 3))
    except ValueError as error:
        return HttpResponse(format_html(
            '<div class="alert alert-danger" role="alert">{}</div>',
            error,
        ))
    return HttpResponse(result)


@require_POST
def set_theme(request: HtmxHttpRequest):
    theme = (request.POST.get('theme') or '').strip().lower()
    valid_themes = StdJson.themes.get('choices', []) if isinstance(StdJson.themes, dict) else []
    if valid_themes and theme not in valid_themes:
        return JsonResponse({'ok': False, 'error': 'Invalid theme'}, status=400)
    QPref.setp1('theme', theme)
    if request.headers.get('HX-Request') == 'true':
        response = render(request, 'insert-navbar-theme-toggle.html', {'theme': theme})
        response['HX-Trigger'] = json.dumps({'qcalc:theme-changed': {'theme': theme}})
        return response
    return JsonResponse({'ok': True, 'theme': theme})


def clear_calcs(request: HtmxHttpRequest):
    template = 'clear.html'
    return render(request, template, {})


def resolve_calculator_route(request, dictf):
    kwargs = {}
    sfunc = ''
    fs = request.fs
    if 'fname' in dictf:
        fs.recall = True
        fs.remember = True
        sfunc = dictf['fname']
    elif 'path' in dictf:
        fs.recall = False
        fs.remember = True
        spath = dictf['path']
        sfunc = spath.split('/')[0]
        sargs = spath.replace(sfunc + '/', '', 1)
        kwargs = ut.key_val(sargs)

    skip_precheck = False
    if 'fargs' in dictf:
        fs.recall = False
        fs.remember = True
        fs.default_cmd(CalcCommand.LOAD_INPUT)
        skip_precheck = True
        kwargs = dictf['fargs']

    if 'cmd' in dictf:
        request.fs.default_cmd(dictf['cmd'])

    if not is_calculator_authorized(request, sfunc):
        raise Exception(f'Error (FTFC): Function ({sfunc}) can be run by an Authorised user only.')

    faddr = QCals.addr(sfunc)
    if not faddr:
        raise Exception(f'Error (FTFC): Function ({sfunc}) not found or you may not be authorised to run the function.')

    # check if any value need to be erased e.g circle()
    if skip_precheck:
        return sfunc, kwargs

    for key in kwargs:
        kwargs[key] = url_to_user_expr(kwargs[key].strip())
    return sfunc, kwargs


def is_calculator_authorized(request: HtmxHttpRequest, sfunc):
    node = QCals.calc_root.get_node_by_id(sfunc)
    if sfunc in QCals.qc_user_list:
        return True
    elif node and node.flags != '':
        return node.is_visible(request)
    elif sfunc in get_uc_list():
        return True
    elif request.token:
        return True
    else:
        return True


def calculator_help_view(request: HtmxHttpRequest, **kwargs):
    ut.initialize_qcalc_request(request)
    request.is_public = True
    request.token = request.token or request.GET.get('token', '')

    func_id = kwargs.get('fname', '').strip()
    template = 'calculator-help-partial.html'

    try:
        context = CalculatorMetadata.build(func_id)
        dyn_html = ''
        context['dyn_html'] = dyn_html
        help_path = get_help_path(func_id)
        help_exists = help_path.exists()
        doc_context = ut.read_doc_content(help_path)
        if doc_context:
            if help_path.suffix == '.md':
                context['help_html'] = ""
                context['dyn_html'] += doc_context['dyn_html']
            else:
                context['help_html'] = doc_context['help_html']
        else:
            context['help_html'] = "" if dyn_html else 'nohelp.html'

        current_user = request.user
        if current_user.is_active and current_user.is_staff:
            context['editable'] = help_exists and help_path.suffix == '.html'
            context['createable'] = not help_exists
    except Exception as e:
        logger.error(f">>> AFH: Unexpected error in calculator_help_view for function '{func_id}': {e}")
        return ut.show_modal("", f"The function '{func_id}' not be found.")
    context["help_path"] = help_path.as_posix()
    return ut.get_page(request, template, context, page=f'{func_id}_help', as_card=True)


def run_calculator_json_view(request: HtmxHttpRequest, **dictf):
    dictf.update({'cmd': CalcCommand.SAVE_IO})  # | or 'save'
    CalculatorRequestProcessor(request, dictf).prepare()
    if request.fs.validation_error is not None:
        return JsonResponse({'error': request.fs.validation_error}, status=400)
    result = QSave.getp()
    return JsonResponse(result, encoder=QEncoderBase)


def add_to_cart(request):
    keep = request.GET.get('keep', None)
    ut.initialize_qcalc_request(request)
    cnt = 0
    if keep:
        cnt = QKeep.getp1('count', 0) + 1
        QKeep.setp1(cnt, keep)
        QKeep.setp1('count', cnt)
    return HttpResponse(
        f'<span id="cart-count" hx-swap-oob="true" class="badge bg-primary badge-pill ml-auto">'
        f'{cnt}</span>#{cnt} Collected')


def dump(_request: HtmxHttpRequest):
    return JsonResponse(qvars.last_dump, safe=False, encoder=QEncoderBase)


def mems(_request: HtmxHttpRequest):
    return JsonResponse(QMem.getp(), encoder=QEncoderBase)


def jcache(_request: HtmxHttpRequest):
    return JsonResponse({'stat': QJson.json_cache_stat, 'jcache': QJson.json_cache})


def render_opened_calculator(request: HtmxHttpRequest, json_str: str, part='1'):
    return CalculatorNavigation(request).render_opened_calculator(json_str, part)


def open_calculator_input_view(request: HtmxHttpRequest):
    return CalculatorNavigation(request).open_input()


def seek_cal_help(request, sfname, part="1"):
    return CalculatorNavigation(request).seek_cal_help(sfname, part)


def seek_help(request, sname, scope: SearchScope = SearchScope.ALL, idonly=False, part="1"):
    return CalculatorNavigation(request).seek_help(sname, scope, idonly, part)


def add_calculator_view(request: HtmxHttpRequest):
    return CalculatorNavigation(request).add()
