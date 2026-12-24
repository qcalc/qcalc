# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha
# Responsibility: Coordinate the phases of a calculator request.
"""Request-owned calculator preparation and lifecycle orchestration."""

import time
import traceback
from urllib.parse import parse_qs, urlparse

from qutil.mod_commands import CalcCommand
import qutil as ut
import qvars
from calc import QInput
from django.conf import settings
from qutil import HtmxHttpRequest, fid2owner, user_name

from .mod_layout_dynamic import has_dynamic_layout
from .views_action_phase import ActionPhase
from .views_form_data import load_user_preferences
from .views_input_phase import InputPhase
from .views_output_phase import OutputPhase


class CalculatorRequestProcessor:
    """Own the request-local calculator preparation pipeline."""

    def __init__(
        self,
        request: HtmxHttpRequest,
        route_args=None,
    ):
        self.request = request
        self.route_args = dict(route_args or {})

    def prepare(self):
        request = self.request
        dictf = self.route_args
        ut.initialize_qcalc_request(request)

        cid = ''
        input_id: int = 0
        var_owner = ''
        variant: int = 0
        token = ''
        execute = None
        example = 0
        if request.method == 'GET':
            cid = request.GET.get('cid')
            token = request.GET.get('token', '')
            if token == '': example = int(request.GET.get('example', 0))
            if example == 0:
                variant = int(request.GET.get('variant', dictf.get('variant', 0)))
                var_owner = request.GET.get('var_owner', dictf.get('var_owner', user_name(request)))
            else:
                variant = example
                var_owner = '?'  # wait to determine
            execute = request.GET.get('action')
            request.print_mode = (request.GET.get('print') or '').strip().lower()
        elif request.method == 'POST':
            request.print_mode = ''
            cid = request.POST.get('cid')
            input_id = int(request.POST.get('input_id', 0))
            var_info = QInput.get_var_info(input_id)
            var_owner = var_info.user.username if var_info else qvars.super_user.username
            variant = var_info.variant_id if var_info else 0
            token = var_info.access_token if var_info else ''

        embed_query = request.GET if request.method == 'GET' else parse_qs(
            urlparse(request.headers.get('HX-Current-URL', '')).query, keep_blank_values=True)
        request.embed = 'embed' in embed_query

        variant = int(variant)
        request.fs.variant = variant
        request.token = token
        if execute == CalcCommand.CALCULATE:
            request.fs.default_cmd(CalcCommand.CALCULATE)

        # Import lazily: views.py imports this module for the processor, while
        # the route resolver remains a compatibility-level view helper.
        from .views import resolve_calculator_route
        sfunc, url_kwargs = resolve_calculator_route(request, dictf)

        if token == '' and var_owner == '?':
            var_owner = sfunc.split('-')[-1] if '-' in sfunc else qvars.super_user.username

        request.fs.var_owner = var_owner
        if cid == '' or cid is None: cid = sfunc + '__' + ut.makeid()
        request.fs.cid = cid

        var_url_kwargs = url_kwargs
        if request.method == 'GET':
            var_data = None
            if token:
                var_data = QInput.get_variant_from_token(sfunc, token)
                if var_data:
                    variant = var_data.variant_id
                    request.fs.variant = variant
                    var_owner = var_data.user.username
                    request.fs.var_owner = var_owner
                    checked = QInput.save_shared_cal(sfunc, token, check_only=True)
                    request.token_state = (checked != "0")
            elif variant > 0:
                var_data = QInput.get_variant(sfunc, variant, var_owner)
            elif variant == 0:
                cal_id, cal_name, cal_owner = fid2owner(sfunc)
                cur_user_name = user_name(request)
                if cal_owner and cal_owner != cur_user_name:
                    request.token_state = QInput.is_shared_cal(sfunc)

            if var_data:
                var_kwargs = var_data.item.get('input', {})
                var_kwargs.update(url_kwargs)
                var_url_kwargs = var_kwargs
                request.fs.var_title = var_data.description
                input_id = var_data.id
            elif token:
                request.fs.mark_failed()
                raise Exception(f"Error (FTFC): Incorrect Access Token for {sfunc}")
            elif variant > 0:
                request.fs.mark_failed()
                raise Exception(f"Error (FTFC): Incorrect Variant ({variant}) or Variant Owner {var_owner}")

        request.fs.input_id = input_id
        load_user_preferences(request)
        request.times['common starts'] = time.time()

        try:
            self.run_lifecycle(sfunc, cid, var_url_kwargs)
            self.prepare_render_context()
        except Exception as e:
            request.fs.mark_failed()
            if settings.DEBUG:
                traceback.print_exc()
            e.args = (f"Error (FTFC): {str(e)}",)
            raise e

        request.times['common (ms)'] = int((time.time() - request.times['common starts']) * 1000)

    def run_lifecycle(self, func_id, cid, var_url_kwargs):
        request = self.request
        InputPhase(request, func_id, cid, var_url_kwargs).run()
        action_phase = ActionPhase(request, func_id, cid)
        result = action_phase.run()
        if action_phase.handle_step2_handoff(result):
            return
        OutputPhase(request, func_id, cid, result).run()

    def prepare_render_context(self):
        request = self.request
        print_mode = getattr(request, 'print_mode', '')
        request.context['print_mode'] = print_mode
        request.json_doc.setdefault('info', {})['print_mode'] = print_mode
        if print_mode != 'flat':
            return

        info = request.json_doc['info']
        info.update({
            'layout': 'tb', 'input_columns': 1, 'output_columns': 1,
            'input_blocks': [], 'output_blocks': [], 'inp1': '*', 'out1': '*',
            'tabulator_print_all': True,
        })
        request.context['tabulator_print_all'] = True
        info['template'] = 'dynamic' if has_dynamic_layout(info) else 'tb'
        for section in ('input', 'output'):
            section_context = request.context.get(section)
            if isinstance(section_context, dict):
                doc = section_context.get('doc')
                if isinstance(doc, dict):
                    doc['info'] = info
