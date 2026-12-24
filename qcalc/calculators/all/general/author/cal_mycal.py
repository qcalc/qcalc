# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha

from qcore import qcode, qhtml, qinfo, qerror, qwarn, br, qpage, qsymhelp, qsymbols
from calc import UCals
from qutil import callback_button, page_link, format_py_code, ensure_calculator_info, extract_calculator_name, \
    get_functions, addcal_button, md2html

from .mod_mycal_validation import (
    format_calculator_validation_report,
    get_calculator_validation_report,
)


def validate_calculator_code(user_code):
    report = get_calculator_validation_report(user_code)
    message = format_calculator_validation_report(report)
    return qinfo(message) if report['valid'] else qerror(message)


def mycal__command(ctx, button_action, func_kwargs):
    result = ''
    if button_action.command == 'validate':
        result = validate_calculator_code(func_kwargs['code'])
    return result


def mycal__modify(ctx, button_action, field_values):
    uc = UCals()
    if button_action.for_field('code') == 'load':
        cal_name = ctx.posted_raw('cal_name', '').strip()
        if cal_name:
            user_code, cal_id = uc.get_code(cal_name)
            return {'code': user_code} if user_code else qerror(f"User calculator '{cal_id}' not found")
        return qinfo('Enter a calculator name')
    elif button_action.for_field('cal_name') == 'delete':
        cal_name = field_values['cal_name'].strip()
        if cal_name:
            result = uc.del_cal(cal_name)
            return result if isinstance(result, (qerror, qinfo, qwarn)) else {'cal_name': result}
        return qinfo('Enter a calculator name')
    elif button_action.for_field('code') == 'format':
        cal_name = ctx.posted_raw('cal_name', '').strip()
        user_code = field_values['code']
        user_code, functions = ensure_calculator_info(user_code, cal_name)
        user_code = format_py_code(user_code)
        return {'code': user_code}
    return field_values


def mycal__input(ctx):
    uc = UCals()
    user_code, cal_id = uc.get_code(ctx.var_url('cal_name', ''))
    if user_code:
        return {
            'code': user_code,
        }
    else:
        return {'cal_name': ''}


def mycal__info():
    return {
        'title': 'Create My Calculator',
        'interactive': False,
        'kins': 'eva, mycal2, infogen, ai_chat, q2cal',
        'tags': 'create calculator, developer, author',
        'inserts': {
            'form_bottom':
                callback_button('mycal', 'Format Code', 'modify_input', kwargs={'code': 'format'}) +
                callback_button('mycal', 'Validate Code', 'command_hook', args=['validate']) +
                page_link('/catalog/user/', 'My Catalog', 'btn btnurl', 'icon-tree5'),
        },
        'calculate': 'Save',
        'layout': 'tb',
    }


def mycal(cal_name='',
          _cal_buttons=qhtml(br(
              callback_button('mycal', 'Load Code', 'modify_input', kwargs={'code': 'load'}) +
              callback_button('mycal', 'Delete Code', 'modify_input', kwargs={'cal_name': 'delete'}))),
          code: qcode = """
def addlen(x='7 ft',y='8 m'):
    z=Qty(x)+Qty(y)
    return z.to('m')

def addlen__info():
    return {
        'title':'Add Two Lengths'
    }
"""
          ):
    try:
        uc = UCals()
        res = uc.edit_cal(cal_name, code)
        # | clear input memory
        cal_name = extract_calculator_name(get_functions(code))
        # | a calculator can exist with same name either in qcalc or in another user account
        cal_id = f"{cal_name}-{uc.cal_owner}"
        open_button = qhtml(addcal_button(cal_id, f'Open {cal_name}'))
        return {
            'Remarks': res,
            'Open': open_button
        }
    except Exception as e:
        return f'Error (MC): {e}'


def qhelp(symbol="QTable"):
    text = qsymhelp(symbol)
    # | return qhtml(md2html(text.lstrip('\ufeff'), in_container=True))
    return qpage(text),


def qhelp__info():
    return {
        'title': 'Help on qCalc Symbols',
        'layout': 'tb',
        'calculate': 'Show Help',
        'interactive': True,
        'schema': {
            'symbol': {'type': 'select2', 'choices': qsymbols(include_members=True)}
        }
    }
