# Responsibility: Build conditions that control when calculator fields are visible.
import qconst
from .mod_basic import js_string


def _as_list(item) -> list:
    return list(item) if isinstance(item, (list, tuple)) else [item]


def showhide_condition(op: str, values: list) -> str:
    """Build an inline JavaScript condition for a show/hide callback.

    ``op`` must be ``'=='``, ``'!='``, ``'in'``, or ``'not in'``. Boolean
    values use the controlling field directly; other values are escaped as
    JavaScript strings.
    """
    if op not in ('==', '!=', 'in', 'not in'):
        raise ValueError(f'unsupported showhide operator: {op}')
    if not values:
        raise ValueError('showhide values cannot be empty')

    var = qconst.SCRIPT_RUNTIME_VAR
    if all(isinstance(v, bool) for v in values):
        return var if values[0] == (op in ('==', 'in')) else '!' + var
    if any(isinstance(v, bool) for v in values):
        raise ValueError(f'showhide values cannot mix booleans and strings: {values}')

    values = [str(v) for v in values]
    if any(var in v for v in values):
        raise ValueError(f"showhide values cannot contain '{var}': {values}")

    literals = [js_string(v) for v in values]
    if op in ('==', '!='):
        js_op = '===' if op == '==' else '!=='
        return f'{var}{js_op}{literals[0]}'
    return f"[{', '.join(literals)}].indexOf({var}) {'< 0' if op == 'not in' else '>= 0'}"


def _showhide_condition(values: list) -> str:
    op = '==' if len(values) == 1 else 'in'
    return showhide_condition(op, values)


def _showhide_entry(fields: list, conditions: list) -> dict:
    callback = conditions[0] if len(conditions) == 1 else '[' + ', '.join(conditions) + ']'
    return {'fields': fields, 'callback': callback}


def when_show(by_value: dict) -> dict:
    """Choose which fields to show for each value of a controlling field.

    ``'mode': when_show({'File': 'upload', 'URL': 'url', ('A', 'B'): ['x', 'y']})``
    shows ``upload`` for File, ``url`` for URL, and both ``x`` and ``y`` for A
    or B. A tuple key groups several controlling values. Checkbox values can be
    ``True`` or ``False``. Unlisted values hide the fields named here.

    Use ``show_when`` when several values should show the same fields.

    Example:
    'showhide': {
        'action': when_show({
            ('status', 'delete'): 'provider',
            'set': ['provider', 'api_key'],
        }),
    },
    """
    shown = {}  # field -> values showing it, in the order of the first appearance
    for key, fields in by_value.items():
        for field in _as_list(fields):
            shown.setdefault(field, []).extend(_as_list(key))
    return _showhide_entry(list(shown), [_showhide_condition(v) for v in shown.values()])


def show_when(by_field: dict) -> dict:
    """Show fields when a controlling field has selected values.

    ``'method': show_when({'base': '1', 'angle': ['1', '2']})`` shows ``base``
    when method is 1, and ``angle`` when method is 1 or 2. A list or tuple
    groups acceptable values, and checkbox values can be ``True`` or ``False``.

    Use ``when_show`` when each controlling value shows a different set of fields.

    Example:
    'showhide': {
        'action': show_when({
            'provider':['status', 'set', 'delete'],
            'api_key':'set',
        }),
    },
    """
    return _showhide_entry(list(by_field), [_showhide_condition(_as_list(v)) for v in by_field.values()])


def show_fields(by_field: dict) -> dict:
    """
    Define conditional visibility from the target field's perspective.

    Each target field must have exactly one controlling field.
    The controlling field may have one or multiple acceptable values.

    Example:
    'showhide': show_fields({
        'provider': {'action': ['status', 'set', 'delete']},
        'api_key': {'action': 'set'},
    }),
    """
    by_controller = {}
    for field, condition in by_field.items():
        if len(condition) != 1:
            raise ValueError(
                f'{field}: exactly one controlling field is required'
            )

        for controller, values in condition.items():
            by_controller.setdefault(controller, {})[field] = values

    return {
        controller: show_when(fields)
        for controller, fields in by_controller.items()
    }
