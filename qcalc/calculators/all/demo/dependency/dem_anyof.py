# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha

from qcore import QFunc
from qcore import Qty, qfunc


def demo_any__info():
    return {
        'title': 'Anyof Testing',
        'anyof': {'1': {'fields': ['x', 'y', 'z']}},
    }


def demo_any(x='1 ft, 6inch', y='50 kg, 250g, 100 mg', z=120.50, t=12):
    '''any of x,y,z'''
    return x, y, z, t


def demo_any2__info():
    return {
        'title': 'Calling Anyof'
    }


def demo_any2(any: qfunc = demo_any):
    '''any of any--x,any--y,any--z'''
    return QFunc(any).outputs


def demo_anyof__info():
    return {
        'title': 'Testing AnyOf',
        'anyof':
            {
                '1': {'fields': ['x', 'y', 'z']},
                '2': {'fields': ['a', 'b']}
            },
        'showhide':
            {
                'x': {'fields': ['c'], 'callback': '@==100'}
            },
    }


def demo_anyof(x: int, y: int, z: int, a: int, b: int, c: int):
    return x, y, z, a, b, c
