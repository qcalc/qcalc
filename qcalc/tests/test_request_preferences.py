# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha
# Tests generated with AI assistance. Reviewed and validated by the author.

import json
from types import SimpleNamespace

import pytest
import qsett

qsett.init()

from django.http import QueryDict
from calc.views_input_phase import InputPhase
from calc.views_info_meta import CalculatorMetadata
from calc.views_output_phase import OutputPhase
from calc.mod_prefs import (
    resolve_effective_prefs,
    apply_persistent_request_prefs,
)
from calc.views_posted_input import PostedInputProcessor
from calc.views_form_data import (
    load_user_preferences,
)
from calc import QPref
from qutil import FormFlowState


def test_reload_preserves_local_preferences_without_merging_commands():
    action = {'cmd': 'modify_input', 'reload': True, 'slider_enabled': '1'}
    saved = {'interactive_enabled': '0', 'slider_enabled': '0', 'cmd': 'calculate'}
    post = QueryDict(mutable=True)
    post.update({'qcalc_action': json.dumps(action), 'extra': json.dumps(saved)})
    request = SimpleNamespace(method='POST', pref={}, POST=post, json_doc=CalculatorMetadata._defaults('bmi'))
    request.fs = FormFlowState.from_request(request)

    # InputPhase builds the schema and clears transport fields before resolving preferences.
    PostedInputProcessor(request, '', '', {}).consume_action_payload()
    assert post['extra'] == post['qcalc_action'] == ''
    phase = InputPhase.__new__(InputPhase)
    phase.request = request
    phase.apply_effective_prefs()

    assert request.fs.extra == action
    assert request.pref['interactive_enabled'] is False
    assert request.pref['slider_enabled'] is True
    assert json.loads(OutputPhase(request, '', '', None).serialize_persistent_request_prefs()) == {
        'interactive_enabled': '0', 'slider_enabled': '1',
    }


def test_persistent_request_preferences_round_trip_without_commands():
    request = SimpleNamespace(
        fs=FormFlowState(extra={
            'ignoredec': '1',
            'layout': 'tb',
            'interactive_enabled': '0',
            'slider_enabled': '0',
            'cmd': 'resize_table',
            'args': ['rows'],
        }),
        pref={'interactive': True},
    )

    apply_persistent_request_prefs(request)
    serialized = json.loads(OutputPhase(request, '', '', None).serialize_persistent_request_prefs())

    assert request.pref == {
        'interactive': True,
        'ignore_decimal_format': True,
        'layout': 'tb',
        'interactive_enabled': False,
        'slider_enabled': False,
    }
    assert serialized == {
        'ignoredec': '1',
        'layout': 'tb',
        'interactive_enabled': '0',
        'slider_enabled': '0',
    }


def test_user_preference_initializes_per_card_interactive_state(monkeypatch):
    monkeypatch.setattr(QPref, 'getp', lambda: {'interactive': False})
    request = SimpleNamespace(pref={}, json_doc=CalculatorMetadata._defaults('bmi'))

    load_user_preferences(request)
    resolve_effective_prefs(request)

    assert request.pref == {
        'interactive': False,
        'interactive_enabled': True,
        'slider_enabled': True,
        'layout': 'lr',
    }


@pytest.mark.parametrize('user_pref, expected', [
    ({}, True),
    ({'slider': True}, True),
    ({'slider': False}, False),
])
def test_user_preference_initializes_per_card_slider_state(monkeypatch, user_pref, expected):
    monkeypatch.setattr(QPref, 'getp', lambda: dict(user_pref))
    request = SimpleNamespace(pref={}, json_doc=CalculatorMetadata._defaults('bmi'))

    load_user_preferences(request)
    resolve_effective_prefs(request)

    assert request.pref['slider_enabled'] is expected


def test_card_slider_state_overrides_user_preference(monkeypatch):
    monkeypatch.setattr(QPref, 'getp', lambda: {'slider': False})
    request = SimpleNamespace(pref={}, fs=FormFlowState(extra={'slider_enabled': '1'}),
                              json_doc=CalculatorMetadata._defaults('bmi'))

    load_user_preferences(request)
    apply_persistent_request_prefs(request)
    resolve_effective_prefs(request)

    assert request.pref['slider'] is False
    assert request.pref['slider_enabled'] is True


def test_invalid_slider_state_is_rejected():
    request = SimpleNamespace(fs=FormFlowState(extra={'slider_enabled': 'yes'}), pref={})

    with pytest.raises(ValueError, match='Invalid boolean request preference'):
        apply_persistent_request_prefs(request)


def test_refresh_get_imports_persistent_request_preferences():
    request = SimpleNamespace(
        method='GET',
        GET={'extra': '{"ignoredec":"1","layout":"tb","interactive_enabled":"0","slider_enabled":"0"}'},
        POST={},
        pref={},
    )
    request.fs = FormFlowState.from_request(request)

    PostedInputProcessor(request, '', '', {}).consume_action_payload()
    apply_persistent_request_prefs(request)

    assert request.fs.extra == {
        'ignoredec': '1',
        'layout': 'tb',
        'interactive_enabled': '0',
        'slider_enabled': '0',
    }
    assert request.pref == {
        'ignore_decimal_format': True,
        'layout': 'tb',
        'interactive_enabled': False,
        'slider_enabled': False,
    }


@pytest.mark.parametrize('layout', ['', 'horizontal', None])
def test_invalid_request_layout_is_rejected(layout):
    request = SimpleNamespace(fs=FormFlowState(extra={'layout': layout}), pref={})

    with pytest.raises(ValueError, match='Invalid calculator layout'):
        apply_persistent_request_prefs(request)


def test_request_layout_selects_static_template():
    request = SimpleNamespace(
        pref={},
        fs=FormFlowState(extra={'layout': 'tb'}),
        json_doc={
            'info': {
                **CalculatorMetadata._defaults('bmi')['info'],
                'layout': 'lr',
                'template': 'lr',
                'inp1': '*',
                'out1': ['result'],
                'input_blocks': [],
                'output_blocks': [],
            }
        },
    )

    phase = InputPhase.__new__(InputPhase)
    phase.request = request
    phase.apply_effective_prefs()

    assert request.json_doc['info']['layout'] == 'tb'
    assert request.json_doc['info']['template'] == 'tb2'


def test_request_layout_preserves_dynamic_template():
    request = SimpleNamespace(
        pref={},
        fs=FormFlowState(extra={'layout': 'tb'}),
        json_doc={
            'info': {
                **CalculatorMetadata._defaults('bmi')['info'],
                'layout': 'lr',
                'template': 'dynamic',
                'inp1': '*',
                'out1': '*',
                'input_blocks': [{'fields': ['value']}],
                'output_blocks': [],
            }
        },
    )

    phase = InputPhase.__new__(InputPhase)
    phase.request = request
    phase.apply_effective_prefs()

    assert request.json_doc['info']['layout'] == 'tb'
    assert request.json_doc['info']['template'] == 'dynamic'
