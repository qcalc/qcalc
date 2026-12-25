# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha

from django.test import Client
from qcore import Qty
import copy
import io
import os
from contextlib import redirect_stderr, redirect_stdout, contextmanager

success_check_list = ['age', 'cur', 'curx', 'explain', 'food', 'qchat', 'io',
                      'upcur', 'timec', 'timex', 'xtime']


def is_val_ok(arg, actual, expected, digit):
    res = False
    dec = ''
    if actual is None and expected is None:
        res = True
    elif isinstance(expected, float):
        actual = float(actual)
        expected = float(expected)
        res = (abs(actual - expected) < 10 ** (-digit))
        dec = f", Checked {digit} decimals"
    elif isinstance(expected, int):
        res = ((actual - expected) == 0)
    elif isinstance(expected, str):
        qex = Qty.parse(expected)
        if qex is not None:
            qac = Qty(actual)
            if qex.is_compatible(qac.unit):
                qex = qex.to(qac.uom)
                res = (abs(qac.val - qex.value) < 10 ** (-digit))
                dec = f", Checked {digit} decimals"
            else:
                res = False
        else:
            res = actual == expected

    pf = "PASSED" if res else "*** FAILED"
    if not res:
        print(f"{pf}:: Arg: {arg}, Actual: {actual}, Expected: {expected}{dec}")
    # assert res
    return res


def is_cal_ok(func_inp_out: dict, test_id: str='', digit: int=3):
    def dict_none_to_empty(d1: dict):
        for k, v in d1.items():
            if isinstance(v, dict):
                d1[k] = dict_none_to_empty(v)
            else:
                if v is None:
                    d1[k] = ''
        return d1

    def check_dict(d1: dict, d2: dict, digit):
        res = True
        for k, v in d1.items():
            if k in d2:
                if isinstance(v, dict) and isinstance(d2[k], dict):
                    res = res and check_dict(v, d2[k], digit)
                elif isinstance(v, list) and isinstance(d2[k], list):
                    res = res and check_list(v, d2[k], digit)
                else:
                    res = res and is_val_ok(k, v, d2[k], digit)
        return res

    def check_list(l1: list, l2: list, digit):
        res = True
        for i, v1 in enumerate(l1):
            v2 = l2[i]
            if isinstance(v1, dict) and isinstance(v2, dict):
                res = res and check_dict(v1, v2, digit)
            elif isinstance(v1, list) and isinstance(v2, list):
                res = res and check_list(v1, v2, digit)
            else:
                res = res and is_val_ok(f'index {i}', v1, v2, digit)
        return res

    c = Client()
    sfunc = func_inp_out.get('function', '')
    inp: dict = func_inp_out.get('input', {})
    out: dict = func_inp_out.get('output', {})
    # ic(sfunc,inp,out)
    inp = dict_none_to_empty(inp)
    url = f"/calc/run/{sfunc}/"

    res = False
    try:
        response = c.get(url, inp)
        print(f'TEST {test_id}:', sfunc, url, response.status_code)
        rjson = response.json()

        res = rjson['status']['success']
        pf = "PASSED" if res else "*** FAILED"
        if not res:
            print(f"{pf}:: Success = False")
        elif sfunc in success_check_list:
            # print(f"{pf}:: Success = True")
            pass
        else:
            res = check_dict(rjson['output'], out, digit)
    except Exception as e:
        print(f'Error (ICO): {str(e)}')
    return res


def check_cal_status(sfunc):
    c = Client()
    url = f"/calc/{sfunc}/"
    response = c.get(url)
    print(url, response.status_code)
    return response.status_code

@contextmanager
def suppress_console_noise():
    """Silence both Python-level and child-process console output temporarily."""
    null_fd = os.open(os.devnull, os.O_WRONLY)
    saved_out_fd = os.dup(1)
    saved_err_fd = os.dup(2)
    try:
        os.dup2(null_fd, 1)
        os.dup2(null_fd, 2)
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            yield
    finally:
        os.dup2(saved_out_fd, 1)
        os.dup2(saved_err_fd, 2)
        os.close(saved_out_fd)
        os.close(saved_err_fd)
        os.close(null_fd)

def run_calculator_with_defaults(sfunc: str) -> bool:
    def _first_choice_value(spec: dict):
        choices = spec.get('choices', {})
        if isinstance(choices, dict) and choices:
            return next(iter(choices.keys()))
        if isinstance(choices, list) and choices:
            item = choices[0]
            if isinstance(item, dict):
                return item.get('value', item.get('name'))
            return item
        return None

    def _payload_from_info(func_id: str) -> dict:
        try:
            from calc import QCals
            from calc.mod_mfunc import func_meta

            func_addr = QCals.addr(func_id)
            fargs, _, finfs = func_meta(func_addr, func_id)
            payload = copy.deepcopy(fargs)
            schema = finfs.get('schema', {}) if isinstance(finfs, dict) else {}

            if isinstance(schema, dict):
                for arg_name, spec in schema.items():
                    if not isinstance(spec, dict):
                        continue

                    if arg_name in payload and payload[arg_name] is None and 'initial' in spec:
                        payload[arg_name] = copy.deepcopy(spec.get('initial'))

                    if arg_name in payload and payload[arg_name] is None:
                        first_choice = _first_choice_value(spec)
                        if first_choice is not None:
                            payload[arg_name] = first_choice

            return payload
        except Exception:
            return {}

    c = Client()
    url = f"/calc/run/{sfunc}/"
    payload = _payload_from_info(sfunc)

    try:
        def _is_ok(response_obj) -> bool:
            if response_obj.status_code != 200:
                return False

            rjson = response_obj.json()
            status = rjson.get('status', {})
            success = bool(status.get('success', False))
            message_only = bool(status.get('message_only', False))
            message_kind = str(status.get('message_kind', '')).strip().lower()
            message_text = str(status.get('message_text', '')).strip()

            # Some calculators may keep success=True but still return explicit error messages.
            has_error_message = (
                message_kind == 'error' or
                message_text.startswith('Error (') or
                (message_only and message_text != '' and message_kind not in ['info', 'warning'])
            )

            return success and not has_error_message

        # Fast path: plain defaults as served by the calculator itself.
        response = c.get(url, {})
        if _is_ok(response):
            return True

        # Retry path: post metadata-derived payload via normal form processing.
        if payload:
            post_payload = {**payload, 'extra': '{}'}
            response2 = c.post(url + '?part=2', post_payload)
            return _is_ok(response2)

        return False
    except Exception:
        return False
