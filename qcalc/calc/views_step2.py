# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha
# Responsibility: Map arguments and cache results between steps of a calculator workflow.
"""Step2 pipeline and IO helpers.

This module owns:
- compacting calculator IO for Step2 persistence,
- Step2 request handling (run, open and chart),
- selector parsing (`specified_args` syntax) and dict mapping support.
"""

import json
from django.http import JsonResponse, QueryDict
import qutil as ut
from qcore import QChart, step2_pack_value, step2_unpack_for_run
from qutil import HtmxHttpRequest
from calc import QIO
from .qcatalog.mod_qcals import QCals
from qcore import QEncoderBase


class Step2Cache:
    """Read and write packed Step2 data for one calculator card."""

    def __init__(self, cid):
        self.cid = cid

    def load(self):
        payload = QIO.getp1(self.cid, {}) if self.cid else {}
        return payload if isinstance(payload, dict) else {}

    def clear(self):
        return QIO.delp1(self.cid) if self.cid else False

    @staticmethod
    def compact_payload(func_id, input_map, output_map, *, pack_value=step2_pack_value):
        """Build compact Step2 payload from function input/output maps."""
        return {
            'function': func_id,
            'input': pack_value(input_map or {}),
            'output': pack_value(output_map or {}),
        }

    def save_io(self, func_id, input_map, output_map, *, pack_value=step2_pack_value):
        """Pack and store Step2 IO payload for one calculator card (`cid`)."""
        payload = self.compact_payload(
            func_id, input_map, output_map, pack_value=pack_value
        )
        QIO.setp1(self.cid, payload)
        return payload

    def save_input(self, func_id, input_map, *, pack_value=step2_pack_value):
        """Replace the cached input of a card (its output is kept) with the values of the live form."""
        payload = self.load()
        payload = {**payload, 'function': func_id,
                   'input': pack_value(input_map or {})}
        QIO.setp1(self.cid, payload)
        return payload

    @staticmethod
    def is_required(info):
        """True when any step2 entry (info list or button field binding) reads the calculated result."""
        entries = list(info.get('step2') or [])
        entries += [m['button'] for m in (info.get('schema') or {}).values()
                    if isinstance(m, dict) and isinstance(m.get('button'), dict) and 'step' in m['button']]
        return any(e.get('source') != 'input' for e in entries)


class Step2ArgumentMapper:
    """Cross-calculator action helpers for mapping input/output data and dispatching actions."""

    @staticmethod
    def parse_spec(spec_raw):
        text = (spec_raw or '').strip()
        if text == '':
            return ''
        try:
            return json.loads(text)
        except Exception:
            return text

    @staticmethod
    def select_keys(mapping, spec, *, empty_spec='*'):
        if not isinstance(mapping, dict):
            return []
        if isinstance(spec, dict):
            return list(mapping.keys())
        return ut.specified_args(list(mapping.keys()), spec, empty_spec=empty_spec)

    @staticmethod
    def source_map(step2_io, source='both'):
        source = (source or 'both').strip().lower()
        step2_io = step2_io if isinstance(step2_io, dict) else {}
        input_ = step2_io.get('input', {})
        output = step2_io.get('output', {})
        input_ = input_ if isinstance(input_, dict) else {}
        output = output if isinstance(output, dict) else {}
        run_input = {key: step2_unpack_for_run(val) for key, val in input_.items()}
        run_output = {key: step2_unpack_for_run(val) for key, val in output.items()}
        if source == 'input':
            return run_input
        if source == 'output':
            return run_output
        return {**run_input, **run_output}

    @staticmethod
    def map_args(mapping, spec):
        if not isinstance(mapping, dict):
            return {}
        fargs = {}
        if isinstance(spec, dict):
            for arg_key, src_key in spec.items():
                if not isinstance(arg_key, str) or not isinstance(src_key, str):
                    continue
                arg_name = arg_key.strip()
                src_name = src_key.strip()
                if arg_name and src_name in mapping:
                    fargs[arg_name] = mapping[src_name]
            return fargs

        selected_keys = Step2ArgumentMapper.select_keys(mapping, spec, empty_spec='')
        mapped_from = {}
        for src_key in selected_keys:
            arg_key = ut.title_to_variable(src_key)
            if arg_key in fargs and mapped_from[arg_key] != src_key:
                raise Exception(
                    f"Error (S2): Ambiguous selector maps both '{mapped_from[arg_key]}' and "
                    f"'{src_key}' to argument '{arg_key}'"
                )
            fargs[arg_key] = mapping[src_key]
            mapped_from[arg_key] = src_key
        return fargs


class Step2Processor:
    """Dispatch a Step2 action from an output button or a converted form."""

    def __init__(self, request, open_func):
        self.request = request
        self.open_func = open_func

    def from_request(self):
        data = self.request.POST if self.request.method == 'POST' else self.request.GET
        cid = (data.get('src_cid', '') or data.get('cid', '')).strip()
        return self.run(data, cid)

    def from_form(self):
        if not self.request.fs.success:
            return ut.show_modal(self.request, "Next Step", str(self.request.step2_status))
        return self.run(self.request.fs.extra, self.request.fs.cid)

    def run(self, data, cid):
        step = data.get('step', '').strip().lower()
        spec = Step2ArgumentMapper.parse_spec(data.get('spec', ''))
        # The POST belongs to the source card. Open the destination without calculating it.
        if self.request.method == 'POST':
            self.request.GET = QueryDict(mutable=True)
            self.request.method = 'GET'

        payload = Step2Cache(cid).load()
        if step in ('run', 'open'):
            return self._open_calculator(data, payload, spec)

        output = payload.get('output')
        if not isinstance(output, dict) or not output:
            return self._error('Output not found, please recalculate')
        if step == 'chart':
            return self._open_chart(output, spec)
        return self._error(f'Unknown step2 step [{step}]')

    def _open_calculator(self, data, payload, spec):
        fname = QCals.quick_find_func(data.get('func', '').strip().lower())
        source = Step2ArgumentMapper.source_map(payload, source=data.get('source', 'both'))
        args = Step2ArgumentMapper.map_args(source, spec)
        return self.open_func(self.request, fname=fname, fargs=args, part='1')

    def _open_chart(self, output, fspec):
        if isinstance(fspec, dict) and 'field' in fspec and isinstance(fspec.get('field'), str):
            selected_keys = ut.specified_args(list(output.keys()), fspec.get('field', ''), empty_spec='')
        else:
            selected_keys = Step2ArgumentMapper.select_keys(output, fspec, empty_spec='*')
        for key in selected_keys:
            if key not in output:
                continue
            if isinstance(output[key], QChart):
                return self.open_func(self.request, fname=output[key].chtype, fargs=output[key].data, part='1')
            if isinstance(output[key], dict) and output[key].get('__qcalc_type') == 'chart':
                chtype = output[key].get('chtype', '')
                cdata = output[key].get('data', {})
                if chtype and isinstance(cdata, dict):
                    return self.open_func(self.request, fname=chtype, fargs=cdata, part='1')
        return self._error('No data found for Chart')

    def _error(self, message):
        return ut.show_modal(self.request, "Next Step", f'Error (S2): {message}')


def handle_step2_request(request: HtmxHttpRequest, open_func=None):
    """Execute Step2 action on the cached result of a calculator card (output buttons)."""
    if open_func is None:
        from .views import calculator_form_view
        open_func = calculator_form_view
    return Step2Processor(request, open_func).from_request()


def calc_io(_request: HtmxHttpRequest):
    """Return all session-scoped Step2 IO payloads for the active request."""
    io_dict = QIO.getp()
    return JsonResponse(io_dict, encoder=QEncoderBase)


def calc_io_clear(_request: HtmxHttpRequest, cid: str):
    """Delete one Step2 IO payload by calculator id (cid)."""
    cid = (cid or '').strip()
    removed = Step2Cache(cid).clear()
    return JsonResponse({'ok': True, 'cid': cid, 'removed': removed}, encoder=QEncoderBase)
