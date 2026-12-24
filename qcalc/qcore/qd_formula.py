# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha
# Responsibility: Identify formula dependencies, reject cycles and determine field reload order.
import ast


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
