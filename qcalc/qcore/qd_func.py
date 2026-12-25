# SPDX-License-Identifier: MIT
"""Runtime values for nested calculator fields."""

import inspect
from copy import deepcopy
from functools import cached_property

from qconst import DICT_CLASS_FUNC, DICT_CLASS_PLAIN


def prepare_arguments(values):
    """Unpack qdict fields, leaving qfunc payloads intact for their owner."""
    result = {}
    for name, value in values.items():
        if isinstance(value, dict) and next(iter(value), None) == DICT_CLASS_PLAIN:
            value = prepare_arguments({k: v for k, v in value.items() if k != DICT_CLASS_PLAIN})
        result[name] = value
    return result


class QFunc:
    """Resolve a calculator ID, function or submitted field; run on first output access."""

    def __init__(self, source, /, **overrides):
        values = {}
        if isinstance(source, dict):
            values = source.copy()
            source = values.pop(DICT_CLASS_FUNC, None)
        if isinstance(source, str):
            # Import only at lookup time: the catalog itself imports qcore.
            from calc.qcatalog.mod_qcals import QCals
            from qutil import QThread

            request = QThread.get_req()
            parent_public = getattr(request, 'is_public', True)
            try:
                function = QCals.addr(source)
            finally:
                if request is not None:
                    request.is_public = parent_public
            if not callable(function):
                raise ValueError(f"Calculator '{source}' was not found or is not accessible.")
        elif callable(source):
            function = source
        else:
            raise TypeError("QFunc expects a calculator ID, function or tagged input dictionary.")

        values.update(overrides)
        self._signature = inspect.signature(function)
        bound = self._signature.bind(**prepare_arguments(values))
        bound.apply_defaults()
        self.inputs = deepcopy(bound.arguments)
        self._function = function

    @cached_property
    def outputs(self):
        # Stay inside the parent's timeout and request context. Do not start a
        # second signal timer or pass mutable input objects to the child by reference.
        bound = inspect.BoundArguments(self._signature, deepcopy(self.inputs))
        return self._function(*bound.args, **bound.kwargs)
