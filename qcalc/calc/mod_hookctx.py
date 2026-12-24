# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha
# Responsibility: Provide calculator hooks with field values, resolved arguments and button actions.

import json

from qconst import TOK_UOM, TOK_PART, TOK_PART_UOM, TOK_INDEX_SEP
from qcore import convert_to_type, qt, qt2, qtx, qtc, qtc2
from qutil.mod_commands import CalcCommand
from qutil import user_name, is_loggedin

# | posted keys that are transport details, not calculator fields
_TRANSPORT_KEYS = frozenset({'csrfmiddlewaretoken', 'extra', 'qcalc_action', 'qcalc_structural_cmd', 'cid', 'input_id'})

# | quantity types are posted as value and unit inputs, not as one text
_QTY_TYPES = (qt, qt2, qtx, qtc, qtc2)


class ButtonAction:
    """Normalized callback-button data passed to modify and command hooks."""

    __slots__ = ('_cmd', '_args', '_kwargs')

    def __init__(self, cmd, extra):
        self._cmd = str(cmd or '').lower()
        raw_args = (extra or {}).get('args') or []
        raw_kwargs = (extra or {}).get('kwargs') or {}
        self._args = tuple(json.loads(json.dumps(raw_args))) if isinstance(raw_args, (list, tuple)) else ()
        self._kwargs = json.loads(json.dumps(raw_kwargs)) if isinstance(raw_kwargs, dict) else {}

    @property
    def args(self):
        return tuple(json.loads(json.dumps(self._args)))

    @property
    def kwargs(self):
        return json.loads(json.dumps(self._kwargs))

    @property
    def command(self):
        """Command name for a command hook; callback args are modify targets otherwise."""
        if self._cmd == CalcCommand.COMMAND_HOOK and self._args and isinstance(self._args[0], str):
            return self._args[0]
        return None

    @property
    def targets(self):
        """Ordered field targets for a modify hook."""
        if self._cmd != CalcCommand.MODIFY_INPUT:
            return ()
        targets = [name for name in self._args if isinstance(name, str)]
        targets.extend(name for name in self._kwargs if isinstance(name, str))
        return tuple(dict.fromkeys(targets))

    def for_field(self, name, default=None):
        """Action assigned to a modify target through callback kwargs."""
        value = self._kwargs.get(name, default)
        return json.loads(json.dumps(value)) if isinstance(value, (dict, list)) else value


class HookContext:
    """Read-only request level data passed as the first argument of the per-request hooks
    (__input, __schema, __modify, __command).

    It holds no reference to the request or session, so it is safe to give to frontend calculators.
    Hook-specific action and value data is passed as separate arguments.
    """
    __slots__ = ('func_id', 'cid', 'user', 'is_loggedin', 'is_post', 'recall', 'cmd',
                 '_var_url_kwargs', '_posted', '_resolved', '_extra', '_field_types')

    def __init__(self, func_id='', cid='', var_url_kwargs=None, posted=None, resolved=None,
                 cmd='', extra=None, is_post=False, recall=False, user='', is_loggedin=False,
                 field_types=None):
        self.func_id = func_id
        self.cid = cid
        self.user = user
        self.is_loggedin = bool(is_loggedin)
        self.is_post = bool(is_post)
        self.recall = bool(recall)
        self.cmd = str(cmd or '').lower()
        self._var_url_kwargs = dict(var_url_kwargs or {})
        self._posted = {name: tuple(values) for name, values in (posted or {}).items()}
        self._resolved = dict(resolved or {})
        self._extra = json.loads(json.dumps(extra or {}))
        self._field_types = dict(field_types or {})

    def to_dict(self):
        return {
            'func_id': self.func_id,
            'cid': self.cid,
            'user': self.user,
            'is_loggedin': self.is_loggedin,
            'is_post': self.is_post,
            'recall': self.recall,
            'cmd': self.cmd,
            'var_url_kwargs': dict(self._var_url_kwargs),
            'posted': dict(self._posted),
            'resolved': dict(self._resolved),
            'extra': dict(self._extra),
        }

    @classmethod
    def from_request(cls, request, func_id, cid, var_url_kwargs, field_types=None):
        is_post = request.method == 'POST'
        data = request.POST if is_post else request.GET
        fs = request.fs
        posted = {}
        if is_post:
            posted = {name: data.getlist(name) for name in data if name not in _TRANSPORT_KEYS}
        # | the fields a 'reload' trigger resets take their default values, not the posted ones
        reset = fs.extra.get('reset') or []
        # | q11421 drops the same fields from POST, so the hooks must not see them either
        posted = {name: values for name, values in posted.items() if name not in reset}
        return cls(func_id=func_id, cid=cid, var_url_kwargs=var_url_kwargs, posted=posted,
                   cmd=fs.cmd, extra=fs.extra, is_post=is_post,
                   recall=request.fs.recall,
                   user=user_name(request), is_loggedin=is_loggedin(request),
                   field_types=field_types)

    def with_resolved(self, resolved):
        """A copy of this context holding the given resolved values. The context itself is never changed."""
        return HookContext(func_id=self.func_id, cid=self.cid, var_url_kwargs=self._var_url_kwargs,
                           posted=self._posted, resolved=resolved, cmd=self.cmd, extra=self._extra,
                           is_post=self.is_post, recall=self.recall, user=self.user,
                           is_loggedin=self.is_loggedin, field_types=self._field_types)

    # | field values come from three sources. For each source, name(field, default) returns one value
    # | and name_kwargs returns a new dict of all fields (a copy, so the context cannot be changed)

    @property
    def var_url_kwargs(self):
        """Values of a saved variant, example or shared input, overlaid by the values given in the url.
        Empty on a posted form, except when a saved input file is opened. Values are not always text (e.g. DataFrame)."""
        return dict(self._var_url_kwargs)

    def var_url(self, name, default=None):
        """One value of var_url_kwargs."""
        return self._var_url_kwargs.get(name, default)

    @property
    def resolved_kwargs(self):
        """The value each field starts with in this request: function defaults, __info() and qfunc_info.json values,
        __input() values, remembered input, then the saved variant or url values, merged in that order (a url value
        of '-' keeps the lower layers, '--' empties the field). Posted values are not part of it.
        Keyed by the argument names of the calculator function. Values keep their own type, they are not always text.
        For __input() the values returned by __input() itself are not included yet.
        A post has no variant or url layer, except when a saved input file is opened."""
        return dict(self._resolved)

    def resolved_value(self, name, default=None):
        """One value of resolved_kwargs. The default is used only when the calculator has no such field."""
        return self._resolved.get(name, default)

    @property
    def posted_kwargs(self):
        """Posted values of all fields as received (text, never converted). The last one for a repeated field."""
        return {name: values[-1] for name, values in self._posted.items() if values}

    def posted_raw(self, name, default=None):
        """Posted value of a field as received (text, never converted). The last one for a repeated field."""
        values = self._posted.get(name)
        return values[-1] if values else default

    def posted_raw_list(self, name):
        """All posted values of a field as received (text), e.g. a multiple select."""
        return list(self._posted.get(name, ()))

    def field_type(self, name, default=None):
        """The static converter type of a calculator field, if known."""
        return self._field_types.get(name, default)

    def posted_value(self, name, target_type=None, default=None):
        """Posted value of a field converted to target_type, a type of the calculator function (float, int, str,
        bool, qt ...). If target_type is omitted, the field type supplied during context construction is used.
        The default is returned when the field was not posted or its value cannot be converted, e.g. an empty or
        invalid number. A quantity (qt, qt2, qtx) is joined from its value and unit inputs."""
        target_type = self.field_type(name, target_type)
        if target_type is None:
            return default
        text = self._posted_qty(name) if target_type in _QTY_TYPES else self.posted_raw(name)
        if text is None:
            return default
        try:
            return convert_to_type(text, target_type, strict=True)
        except Exception:  # | converters raise different errors, e.g. a quantity with no unit is a SyntaxError
            return default

    def current_value(self, name, target_type=None, default=None):
        """The value a field has in this request, converted to target_type (see posted_value): the posted value when
        it converts, else the resolved value, else the default. If target_type is omitted, the field type supplied
        during context construction is used. A resolved value that is not text (a number, a quantity, a table)
        already has a type and is returned as it is."""
        target_type = self.field_type(name, target_type)
        missing = object()
        posted = self.posted_value(name, target_type, missing)
        if posted is not missing:
            return posted
        resolved = self._resolved.get(name)
        if resolved is None:
            return default
        if not isinstance(resolved, str):
            return resolved
        try:
            return convert_to_type(resolved, target_type, strict=True)
        except Exception:  # | e.g. an empty value, set by a url '--', is not a number
            return default

    def _posted_qty(self, name):
        # | the inputs of a quantity: name + name_uom, or name + name_part_uom for several parts, then
        # | name__2_part + name__2_part_uom and so on. An empty part makes the whole quantity unknown.
        value = self.posted_raw(name)
        unit = self.posted_raw(name + TOK_UOM)
        if unit is None:
            unit = self.posted_raw(name + TOK_PART_UOM)
        parts, index = [], 1
        while unit is not None:
            if not value or not unit:
                return None
            parts.append(f'{value} {unit}')
            index += 1
            prefix = f'{name}{TOK_INDEX_SEP}{index}'
            value, unit = self.posted_raw(prefix + TOK_PART), self.posted_raw(prefix + TOK_PART_UOM)
        return ', '.join(parts) if parts else value  # | no unit input: the quantity was posted as one text

    @property
    def extra(self):
        """Data sent by a callback button: {cmd, args, kwargs}. kwargs maps field name to action."""
        return json.loads(json.dumps(self._extra))
