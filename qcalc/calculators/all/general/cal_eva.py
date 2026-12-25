# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha

from qcore import QScreen, qcode
from calc import CalcSandbox
from asteval import Interpreter
from qvars import qc_gpref as gs
from qutil import to_python_expr, callback_button, format_py_code, validate_expression_security
from copy import deepcopy

def eva__modify(_ctx, button_action, field_values):
    if button_action.for_field('code') == 'format':
        return {'code': format_py_code(field_values['code'])}
    return field_values


def eva__info():
    return {
        'title': 'Simple Expression Evaluator',
        'desc': 'Evaluate arbitrary expressions and functions',
        'interactive': False,
        'kins': 'mycal, mycal2, ai_chat',
        'inserts': {
            'form_top': callback_button('eva', 'Format Code', 'modify_input', kwargs={'code': 'format'})
        },
        'layout': 'tb',
    }


def eva(code: qcode = '''print('Example Calculation')
x = q('5 ft') + q('3 m')
x = x.to('inch')
show(x)

price = q('75 usd/inch')
cost = x*price
show(cost)

y = 1*ft + 3*m
show(y)
'''):
    calout = []

    rlimit = gs['range_limit']

    def show(*args):
        if len(calout) > rlimit:
            raise Exception(f'Error (EVR): Range limit [{rlimit}] for show() exceeded')
        n = len(args)
        calout.append(deepcopy(args if n>1 else args[0]))

    out = QScreen()
    syms = CalcSandbox.symbols.copy()
    syms.update({"show": show})

    aeval = Interpreter(
        # nested_symtable requires an asteval Group-based symtable (built via
        # user_symbols=), not a plain dict, or calls to user-defined functions
        # break name lookup (AttributeError: 'dict' object has no attribute
        # '__getattr__').
        user_symbols=syms,
        # strict_assign is commented out, so evaluator code can be used/shared freely.
        # readonly_symbols=reserved_syms if strict_assign else None,
        nested_symtable=True,
        writer=out.out,
        # err_writer=out.out,
        # builtins_readonly=True,
    )

    expr = to_python_expr(code)
    try:
        validate_expression_security(expr)
    except Exception as e:
        return {'result': f'{e}'}

    res = aeval(expr, show_errors=False)
    if aeval.error:
        return {'result': format_eval_error(aeval.error[0])}

    if res is not None:
        show(res)
    stdout = out.flush()
    toret = {}
    if calout:
        n = len(calout)
        toret = {'': calout} if n > 1 else calout[0]

    if stdout:
        toret = {'':toret, 'console': stdout}

    # | Don't return this message, as output can be 0 or None too
    # if not toret:
    #     toret = {'result': 'Output is empty'}
    return toret

def format_eval_error(error):
    exc_info = getattr(error, 'exc_info', None)
    detail = str(error.msg or '')

    # asteval may record a handler lookup KeyError for unsupported syntax.
    if getattr(error, 'exc', None) is NotImplementedError:
        message = 'This feature is not supported by the expression evaluator.'
        if detail:
            message += f' Details: {detail}'
    elif exc_info and len(exc_info) >= 2 and exc_info[1] is not None:
        exc = exc_info[1]
        message = f'{type(exc).__name__}: {exc}'
        if detail and detail not in message:
            message += f'\n{detail}'
    else:
        message = detail

    line_no = getattr(error.node, 'lineno', None)

    result = (
        f'Error at line {line_no}: {message}'
        if line_no
        else f'Error: {message}'
    )

    expr = getattr(error, 'expr', '')

    if expr and line_no:
        lines = expr.splitlines()

        if 0 < line_no <= len(lines):
            source_line = lines[line_no - 1].strip()

            if len(source_line) > 120:
                if '(' in source_line:
                    source_line = source_line[:source_line.index('(') + 1] + '...)'
                else:
                    source_line = source_line[:117] + '...'

            result += f'\n\n>> {source_line}'

    return result
