# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha

from calc.mod_mfunc import func_meta
from calc.qcatalog.mod_scope import CalScope
from calc import QCals
from qcore import qhtml, QScreen, qpretty_json
from calc import get_code


# https://docs.python.org/2/howto/doanddont.html#from-module-import

def code__info():
    return {
        'title': 'Show Code',
        'calculate': 'Show',
        'kins': 'meta',
    }


def code(func_id: str = 'gold', show_meta=True):
    return {'code': qhtml(get_code(func_id, show_meta))}


def meta__info():
    return {
        'title': 'Function Meta',
        'kins': 'code',
    }


def meta(func_id: str = 'gold'):
    func_addr = QCals.addr(func_id, CalScope.STANDARD | CalScope.PUBLIC | CalScope.OWN)

    if func_addr:
        fargs, fanns, finfs = func_meta(func_addr, func_id)
        resp = qpretty_json({'fargs': fargs, 'fanns': fanns, 'finfs': finfs})
    else:
        resp = f"Function {func_id} not found"

    out = QScreen()
    out.write(resp)
    return out.flush()
