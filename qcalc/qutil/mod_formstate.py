# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha
# Responsibility: Track input, output and navigation state across form submissions.

import json
from dataclasses import dataclass, field
from typing import Any, Dict, List

from .mod_commands import CalcCommand


class FormFlowState:
    """Mutable state of the calculator form flow of one request. Created once as request.fs by initialize_qcalc_request().

    cmd and extra come from the 'qcalc_action' payload posted by an action button, or the
    'extra' json posted by the form (or sent in the url).
    success turns False when the form is invalid or a command fails, and stays False.
    recall and remember tell if the input is read from / saved to the user's memory.
    cid, input_id, variant, var_owner and var_title tell which form and which saved input (variant) is opened.
    """
    __slots__ = ('cmd', 'extra', 'form_extra', 'extra_posted', 'success', 'validation_error', 'recall', 'remember',
                 'cid', 'input_id', 'variant', 'var_owner', 'var_title')

    def __init__(self, cmd='', extra=None, extra_posted=False, recall=False, remember=False,
                 cid='', input_id=0, variant=0, var_owner='', var_title=''):
        self.cmd = cmd
        self.extra = extra or {}
        self.form_extra = {}
        self.extra_posted = extra_posted
        self.success = True
        self.validation_error = None
        self.recall = recall
        self.remember = remember
        self.cid = cid
        self.input_id = input_id
        self.variant = variant
        self.var_owner = var_owner
        self.var_title = var_title

    @staticmethod
    def _parse_payload(raw):
        try:
            payload = json.loads(raw or '{}')
        except (TypeError, ValueError):
            return {}
        return payload if isinstance(payload, dict) else {}

    @classmethod
    def from_request(cls, request):
        data = request.POST if request.method == 'POST' else request.GET
        key = 'qcalc_action' if 'qcalc_action' in data else 'extra'
        if key not in data:
            return cls(cmd=CalcCommand.CALCULATE if request.method == 'POST' else '')
        extra = cls._parse_payload(data.get(key))
        cmd = str(extra.get('cmd', '')).lower()
        if request.method == 'POST' and not cmd:
            cmd = CalcCommand.CALCULATE
        state = cls(cmd=cmd, extra=extra, extra_posted=True)
        # Schema processing clears both POST fields. Retain form preferences separately
        # so stale form commands cannot become part of the action passed to hooks.
        if request.method == 'POST' and key == 'qcalc_action' and 'extra' in data:
            state.form_extra = cls._parse_payload(data.get('extra'))
        return state

    def default_cmd(self, cmd):
        """Sets the command given by the url. A posted command payload always wins."""
        if not self.extra_posted:
            self.cmd = cmd

    def mark_failed(self):
        self.success = False


@dataclass
class InputFormState:
    """Schema, values, and function mappings for one calculator input form."""

    schema: List[Dict[str, Any]] = field(default_factory=list)
    data: Dict[str, Any] = field(default_factory=dict)
    schema_to_function: List[Dict[str, Any]] = field(default_factory=list)
    composite_to_function: Dict[str, Any] = field(default_factory=dict)


@dataclass
class OutputFormState:
    """Schema, values, types, and document metadata for one calculator output form."""

    schema: List[Dict[str, Any]] = field(default_factory=list)
    data: Dict[str, Any] = field(default_factory=dict)
    data_type: List[str] = field(default_factory=list)
    doc: Dict[str, Any] = field(default_factory=dict)
