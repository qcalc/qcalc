"""Calculator definition and per-request input state.

This module keeps calculator metadata/type resolution separate from Django form
construction.  The form layer consumes these objects; it does not decide what
type a calculator argument is.
"""

import copy
from dataclasses import dataclass

from qcore import QJField, qlist_types, qt, qt2, qtx, qtc, qtc2, Qty
from qvars import qc_gpref as gs

from .mod_formula import evaluate_formulas, formula_fields, formula_reload
from .mod_cache import QCache
from .mod_mfunc import func_meta

_CONVERTER_TYPES = {
    'float': float,
    'integer': int,
    'checkbox': bool,
    'boolean': bool,
    'text': str,
    'char': str,
    'email': str,
    'read': str,
    'textarea': str,
    'textedit': str,
    'codeedit': str,
    'url': str,
    'qty': qt,
    'qt': qt,
    'qt2': qt2,
    'qtx': qtx,
    'qtc': qtc,
    'qtc2': qtc2,
}


@dataclass(frozen=True)
class QFieldDefinition:
    name: str
    annotation: object
    default_value: object
    schema_type: object
    initial: object
    css_class: str
    metadata: dict

    def effective_type(self, value=None):
        """Return only the declared type used to construct the input field."""
        return self.annotation or self.schema_type

    def effective_value(self, value=None):
        """Return the declared value used to construct the calculator input field."""
        if value is None:
            value = self.default_value if self.default_value is not None else self.initial
        return value

    def inferred_type(self, value=None):
        """Infer the field type from its effective value."""
        eff_value = self.effective_value(value)
        field = QJField(self.name, None, eff_value)
        if field.s2f.get('type') == 'qty' or isinstance(eff_value, Qty):
            return qt
        return field.jf.get('type')

    def converter_type(self, value=None):
        """Return the type HookContext should use to convert this field."""
        explicit = self.effective_type()
        if explicit is not None:
            return _CONVERTER_TYPES.get(explicit, explicit)
        inferred = self.inferred_type(value)
        return _CONVERTER_TYPES.get(inferred, inferred)


class QDefinition:
    """Static calculator metadata and effective field definitions."""

    def __init__(self, func_id, func_addr=None):
        if func_addr is None:
            # Import lazily because the catalog imports calculator metadata helpers.
            from .qcatalog.mod_qcals import QCals

            func_addr = QCals.addr(func_id)
        self.func_id = func_id
        self.func_addr = func_addr
        self.fargs, self.fanns, self.finfs = self._load_metadata()
        self.default_values = copy.deepcopy(self.fargs)
        self.set_schema(self.finfs.get('schema', {}))

    @classmethod
    def from_parts(cls, fargs, fanns, schema):
        """Build a definition from explicit parts for isolated unit tests."""
        obj = cls.__new__(cls)
        obj.func_id = ''
        obj.func_addr = None
        obj.fargs = copy.deepcopy(fargs)
        obj.fanns = copy.deepcopy(fanns)
        obj.finfs = {'schema': copy.deepcopy(schema or {})}
        obj.default_values = copy.deepcopy(obj.fargs)
        obj.set_schema(schema)
        return obj

    def _load_metadata(self):
        cache_def = QCache.get_data(self.func_id) if gs['schema_cache'] else None
        if cache_def is None:
            metadata = func_meta(self.func_addr, self.func_id)
            cache_def = {'fargs': metadata[0], 'fanns': metadata[1], 'finfs': metadata[2]}
            if gs['schema_cache']:
                QCache.set_data(self.func_id, cache_def)
        return (
            copy.deepcopy(cache_def['fargs']),
            copy.deepcopy(cache_def['fanns']),
            copy.deepcopy(cache_def['finfs']),
        )

    def set_schema(self, schema):
        """Set the effective schema, including request-local __schema overrides."""
        self.schema = copy.deepcopy(schema or {})
        self.fields = {
            name: QFieldDefinition(
                name=name,
                annotation=self.fanns.get(name),
                default_value=self.fargs.get(name),
                schema_type=self.schema.get(name, {}).get('type'),
                initial=self.schema.get(name, {}).get('initial'),
                css_class=self.schema.get(name, {}).get('attrs', {}).get('class', ''),
                metadata=copy.deepcopy(self.schema.get(name, {})),
            )
            for name in self.fargs
        }

    def apply_schema_overrides(self, overrides):
        """Merge request-local schema overrides and rebuild effective fields."""
        schema = copy.deepcopy(self.schema)
        for name, metadata in (overrides or {}).items():
            current = schema.get(name, {})
            schema[name] = {**current, **copy.deepcopy(metadata)}
        self.set_schema(schema)
        return self.schema

    @property
    def formulas(self):
        return formula_fields(self.schema)

    def field(self, name, value=None):
        return self.fields[name]

    def field_metadata(self, name, value=None):
        """Return form-facing metadata resolved from annotation and schema."""
        field = self.field(name, value)
        return {
            'type': field.effective_type(value),
            'initial': field.initial,
            'class': field.css_class,
        }

    def converter_types(self, resolved):
        return {
            name: field.converter_type(resolved.get(name))
            for name, field in self.fields.items()
        }

    def modification_types(self, resolved):
        """Return types required to convert values passed to ``__modify``.

        ``qlist[T]`` annotations are retained because the modify path uses
        ``T`` to convert each posted list item.
        """
        result = self.converter_types(resolved)
        for name, field in self.fields.items():
            if field.annotation in qlist_types:
                result[name] = field.annotation
        return result

    def reload(self, reload):
        return formula_reload(self.schema, reload)


class QRequest:
    """Per-request calculator state derived from a :class:`QDefinition`."""

    def __init__(self, definition, context, resolved):
        self.definition = definition
        self.context = context
        self.resolved = dict(resolved)

    def evaluate_formulas(self):
        values = evaluate_formulas(
            self.definition.schema,
            self.definition.converter_types(self.resolved),
            self.context,
        )
        if values:
            self.resolved.update(values)
            self.context = self.context.with_resolved(self.resolved)
        return values
