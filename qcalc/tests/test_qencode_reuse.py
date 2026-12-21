# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha
# Tests generated with AI assistance. Reviewed and validated by the author.

import datetime
import decimal

import pandas as pd
import pytest
import qsett

qsett.init()

from calc import views_step2
from qcore import Qty, QDateTime
from qcore import mod_qencode as enc


def test_qencoderbase_default_uses_shared_serialize_value(monkeypatch):
    marker = object()

    def _fake_serialize(_obj, profile='json', _seen=None):
        assert profile == 'json'
        return marker

    monkeypatch.setattr(enc, 'serialize_value', _fake_serialize)

    out = enc.QEncoderBase().default(object())
    assert out is marker


def test_serialize_value_step2_profile_matches_step2_packer():
    assert enc.serialize_value({'x': Qty('2 kg')}, profile='step2') == enc.step2_pack_value({'x': Qty('2 kg')})
    assert enc.QSerializer('step2').serialize({'x': 1}) == {'x': 1}


def test_qserializer_rejects_unknown_profile():
    with pytest.raises(ValueError, match='Unsupported profile'):
        enc.QSerializer('nope')


def test_frame_profile_round_trips_dataframes_only():
    df = pd.DataFrame({'B': ['2026-01-02'], 'A': ['x']})
    serializer = enc.QSerializer('frame')

    packed = serializer.serialize(df)
    restored = serializer.deserialize(packed)

    assert packed == {'__qcalc_type': 'table', 'columns': ['B', 'A'], 'data': [['2026-01-02', 'x']]}
    assert restored.equals(df)
    assert serializer.serialize({'columns': ['A'], 'data': [[1]]}) == {'columns': ['A'], 'data': [[1]]}
    assert serializer.deserialize({'columns': ['A'], 'data': [[1]]}) == {'columns': ['A'], 'data': [[1]]}


def test_frame_profile_reads_legacy_shared_kind_tag():
    legacy = {'__shared_kind': 'dataframe', 'columns': ['A'], 'data': [[1]]}

    assert enc.QSerializer('frame').deserialize(legacy).equals(pd.DataFrame({'A': [1]}))


def test_step2_pack_value_handles_qty_datetime_and_dataframe():
    packed_qty = enc.step2_pack_value(Qty('2 kg'))
    assert packed_qty['__qcalc_type'] == 'qty'
    assert packed_qty['value'].endswith(' kg')

    packed_dt = enc.step2_pack_value(datetime.date(2026, 1, 2))
    assert isinstance(packed_dt, str)
    assert '2026' in packed_dt

    df = pd.DataFrame({'A': [1, 2], 'B': [3, 4]})
    packed_df = enc.step2_pack_value(df)
    assert packed_df['__qcalc_type'] == 'table'
    assert packed_df['columns'] == ['A', 'B']
    assert packed_df['data'] == [[1, 3], [2, 4]]


def test_step2_pack_table_packs_qty_cells_and_round_trips():
    df = pd.DataFrame({'a': [Qty('1234567.5 kg'), 2]})

    packed = enc.step2_pack_value(df)

    assert packed['data'][0][0] == {'__qcalc_type': 'qty', 'value': '1234567.5 kg'}
    assert enc.step2_unpack_for_run(packed)['data'] == [['1234567.5 kg'], [2]]


def test_step2_pack_value_shared_references_are_not_dropped():
    shared_list = [1, 2]
    shared_dict = {'k': 'v'}
    payload = {'a': shared_list, 'b': shared_list, 'c': shared_dict, 'd': [shared_dict, shared_dict]}

    packed = enc.step2_pack_value(payload)

    assert packed['a'] == [1, 2]
    assert packed['b'] == [1, 2]
    assert packed['c'] == {'k': 'v'}
    assert packed['d'] == [{'k': 'v'}, {'k': 'v'}]


def test_step2_pack_value_shared_chart_is_packed_each_time():
    from qcore import QChart

    chart = QChart()
    chart.save_data({'xvals': [1, 2], 'labels': ['s1']}, 'lines')

    packed = enc.step2_pack_value({'first': chart, 'second': chart})

    for key in ('first', 'second'):
        assert packed[key]['__qcalc_type'] == 'chart'
        assert packed[key]['data'] == {'xvals': [1, 2], 'labels': ['s1']}


def test_step2_pack_value_still_breaks_real_cycles():
    cyclic = {'name': 'x'}
    cyclic['self'] = cyclic

    packed = enc.step2_pack_value(cyclic)

    assert packed == {'name': 'x', 'self': None}


def test_step2_unpack_for_run_unpacks_compact_markers():
    payload = {
        'mass': {'__qcalc_type': 'qty', 'value': '2 kg'},
        'tbl': {'__qcalc_type': 'table', 'columns': ['A'], 'data': [[1], [2]]},
        'chart': {
            '__qcalc_type': 'chart',
            'chtype': 'lines',
            'data': {'xvals': [1, 2], 'yvals2d': [[3, 4]], 'labels': ['s1']},
        },
    }

    out = enc.step2_unpack_for_run(payload)
    assert out['mass'] == '2 kg'
    assert out['tbl'] == {'columns': ['A'], 'data': [[1], [2]]}
    assert out['chart'] == {'xvals': [1, 2], 'yvals2d': [[3, 4]], 'labels': ['s1']}


def test_views_step2_compact_payload_uses_direct_shared_helpers(monkeypatch):
    out = views_step2.Step2Cache.compact_payload(
        'demo', {'a': 1}, {'b': 2}, pack_value=lambda value, _seen=None: {'packed': value}
    )
    assert out == {
        'function': 'demo',
        'input': {'packed': {'a': 1}},
        'output': {'packed': {'b': 2}},
    }


def test_prepare_for_json_uses_variant_profile(monkeypatch):
    marker = {'ok': 1}

    def _fake_serialize(value, profile='json', _seen=None):
        assert value == {'x': 1}
        assert profile == 'variant'
        return marker

    monkeypatch.setattr(enc, 'serialize_value', _fake_serialize)

    assert enc.prepare_for_json({'x': 1}) is marker


def test_prepare_for_json_variant_common_conversions():
    payload = {
        'when': datetime.date(2026, 1, 2),
        'qdt': QDateTime('2026-01-02 03:04:05'),
        'price': decimal.Decimal('2.5'),
        'elapsed': datetime.timedelta(minutes=2),
        'qty': Qty('2 kg'),
        'table': pd.DataFrame({'A': [1], 'B': [2]}),
        'items': [decimal.Decimal('3.5')],
    }

    out = enc.prepare_for_json(payload)
    assert isinstance(out['when'], str)
    assert isinstance(out['qdt'], str)
    assert '2026' in out['qdt']
    assert out['price'] == 2.5
    assert out['elapsed'] == 120.0
    assert isinstance(out['qty'], str)
    assert out['qty'].endswith(' kg')
    assert out['table'] == {
        '__qcalc_type': 'table',
        'columns': ['A', 'B'],
        'data': [[1, 2]],
    }
    assert out['items'] == [3.5]


def test_prepare_and_reverse_variant_preserve_dataframe_column_order():
    df = pd.DataFrame({'B': [1, 2], 'A': [3, 4]})

    packed = enc.prepare_for_json({'table': df})
    restored = enc.reverse_prepare_for_json(packed)

    assert list(restored['table'].columns) == ['B', 'A']
    assert restored['table'].values.tolist() == [[1, 3], [2, 4]]


def test_reverse_prepare_for_json_uses_variant_deserialize(monkeypatch):
    marker = {'ok': 1}

    def _fake_deserialize(value, profile='variant'):
        assert value == {'x': 1}
        assert profile == 'variant'
        return marker

    monkeypatch.setattr(enc, 'deserialize_value', _fake_deserialize)

    assert enc.reverse_prepare_for_json({'x': 1}) is marker


def test_deserialize_value_step2_profile_unpacks_tagged_values():
    out = enc.deserialize_value({'x': {'__qcalc_type': 'qty', 'value': '2 kg'}}, profile='step2')
    assert out == {'x': '2 kg'}


def test_prepare_for_json_variant_detects_cycles():
    payload = {}
    payload['self'] = payload

    with pytest.raises(ValueError, match='Cyclic reference detected'):
        enc.prepare_for_json(payload)


def test_reverse_prepare_for_json_does_not_coerce_nested_list_dicts_to_dataframe():
    payload = [{'row': {'a': 1}}, {'row': {'a': 2}}]
    out = enc.reverse_prepare_for_json(payload)

    assert isinstance(out, list)
    assert out == payload
