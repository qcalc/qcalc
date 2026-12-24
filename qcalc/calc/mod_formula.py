# Responsibility: Evaluate dependent field formulas and resolve calculator callbacks in the current context.
"""Declarative input-field formulas.

Formula declarations live in ``__info__()['schema'][field]['formula']``.  They
are evaluated while the input form is built, so the result is available both
to a reload response and to the eventual calculator call.
"""

from qcore.qd_formula import _formula_dependencies, formula_fields, formula_order

from qutil import safe_eval

from .qcatalog.mod_qcals import QCals


def _callback(formula):
    if callable(formula):
        return formula
    if not isinstance(formula, dict):
        return None
    callback = formula.get('callback')
    if callable(callback):
        return callback
    if isinstance(callback, str) and callback:
        callback = QCals.addr(callback)
        if callback is None:
            raise ValueError(f"formula callback not found: {formula['callback']}")
        return callback
    raise TypeError("formula callback must be a callable or calculator function name")


def evaluate_formulas(schema, annotations, ctx):
    """Evaluate all formula fields and return typed/serializable initial values."""
    formulas = formula_fields(schema)
    values = {}
    order = formula_order(formulas)
    context = ctx

    for name in order:
        formula = formulas[name]
        spec = schema[name]
        locals_ = dict(values)
        for dependency in _formula_dependencies(formula) - values.keys():
            # | Normal request contexts carry this map. Keep the annotation/schema fallback for
            # | standalone formula evaluation and older contexts constructed by callers/tests.
            target_type = context.field_type(dependency) or annotations.get(dependency) or spec.get('type')
            locals_[dependency] = context.current_value(
                dependency, target_type, context.resolved_value(dependency))

        callback = _callback(formula)
        if callback is not None:
            values[name] = callback(context.with_resolved({**context.resolved_kwargs, **values}))
        else:
            values[name] = safe_eval(formula, safe_locals=locals_)
        context = context.with_resolved({**context.resolved_kwargs, **values})
    return values
