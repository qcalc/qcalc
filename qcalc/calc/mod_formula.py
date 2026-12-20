"""Declarative input-field formulas.

Formula declarations live in ``__info__()['schema'][field]['formula']``.  They
are evaluated while the input form is built, so the result is available both
to a reload response and to the eventual calculator call.
"""

import ast

from qutil import safe_eval

from .qcatalog.mod_qcals import QCals


def _formula_dependencies(formula):
    if isinstance(formula, str):
        tree = ast.parse(formula, mode='eval')
        function_names = {
            node.func.id
            for node in ast.walk(tree)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
        }
        attribute_roots = {
            node.value.id
            for node in ast.walk(tree)
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
        }
        return {
            node.id
            for node in ast.walk(tree)
            if isinstance(node, ast.Name)
               and node.id not in function_names
               and node.id not in attribute_roots
        }
    if isinstance(formula, dict):
        depends = formula.get('depends', ())
        if not isinstance(depends, (list, tuple)) or not all(isinstance(name, str) for name in depends):
            raise TypeError("formula 'depends' must be a list of field names")
        return set(depends)
    if callable(formula):
        raise ValueError("callable formulas must declare dependencies with {'callback': ..., 'depends': [...]}")
    raise TypeError("formula must be an expression string or a callback specification")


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


def formula_fields(schema):
    """Return ``{field: formula}`` for the formula declarations in a schema."""
    return {
        name: spec['formula']
        for name, spec in (schema or {}).items()
        if isinstance(spec, dict) and 'formula' in spec
    }


def formula_order(formulas):
    """Return formula fields in dependency order, rejecting cycles."""
    dependencies = {name: _formula_dependencies(formula) & set(formulas) for name, formula in formulas.items()}
    result, visiting, visited = [], [], set()

    def visit(name):
        if name in visiting:
            cycle = visiting[visiting.index(name):] + [name]
            raise ValueError(f"Circular formula dependency: {' -> '.join(cycle)}")
        if name in visited:
            return
        visiting.append(name)
        for dependency in dependencies[name]:
            visit(dependency)
        visiting.pop()
        visited.add(name)
        result.append(name)

    for name in formulas:
        visit(name)
    return result


def formula_reload(schema, reload):
    """Add formula dependencies to the existing reload metadata."""
    formulas = formula_fields(schema)
    result = {name: dict(value) for name, value in (reload or {}).items()}
    for name, value in result.items():
        value['fields'] = list(value.get('fields', ()))

    def dependents(field, seen=None):
        seen = set() if seen is None else seen
        for target, formula in formulas.items():
            if field in _formula_dependencies(formula) and target not in seen:
                seen.add(target)
                yield target
                yield from dependents(target, seen)

    for dependency in {dep for formula in formulas.values() for dep in _formula_dependencies(formula)}:
        fields = result.setdefault(dependency, {}).setdefault('fields', [])
        for target in dependents(dependency):
            if target not in fields:
                fields.append(target)
    return result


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
