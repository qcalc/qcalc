# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha
# Responsibility: Define calculator visibility and search scopes.

from enum import Flag, auto


class CalScope(Flag):
    '''Eligible calculator sources. Lookup order is independent of flag order.'''

    NONE = 0
    STANDARD = auto()
    PUBLIC = auto()
    OWN = auto()
    TOKEN = auto()
    SHARED = auto()

    ALL = STANDARD | PUBLIC | OWN | TOKEN | SHARED


class SearchScope(Flag):
    '''Catalog result groups, independent of calculator lookup sources.'''

    NONE = 0
    CALCULATORS = auto()
    UNITS_AND_QUANTITIES = auto()
    ALL = CALCULATORS | UNITS_AND_QUANTITIES

    @property
    def node_types(self) -> set[str]:
        types = set()
        if SearchScope.CALCULATORS in self:
            types.add('c')
        if SearchScope.UNITS_AND_QUANTITIES in self:
            types.update(('u', 'q'))
        return types
