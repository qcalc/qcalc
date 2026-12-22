# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha
# Tests generated with AI assistance. Reviewed and validated by the author.

import qsett

qsett.init()

from calc import QSearch, SearchScope, search_result_nodes, QCals, PubCals, QtyCatalog


def setup_module():
    QSearch('m', True)


def test_search_filters_by_node_type_before_limiting():
    results = QSearch.perform_search(
        'mass',
        limit=5,
        node_types={'c'},
    )

    assert results
    assert len(results) <= 5
    assert all(result['node_type'] == 'c' for result in results)


def test_search_accepts_single_node_type_string():
    results = QSearch.perform_search(
        'mass',
        limit=5,
        node_types='u',
    )

    assert results
    assert all(result['node_type'] == 'u' for result in results)


def test_search_respects_custom_limit():
    results = QSearch.perform_search('interest', limit=3)

    assert len(results) <= 3


def test_body_mass_index_ranks_bmi_first():
    results = QSearch.perform_search(
        'body mass index height weight',
        node_types='c',
    )

    assert results[0]['id'] == 'bmi'


def test_search_handles_query_punctuation():
    results = QSearch.perform_search(
        'loan (payment: monthly)',
        node_types='c',
    )

    assert isinstance(results, list)


def test_search_rejects_non_positive_limit():
    try:
        QSearch.perform_search('mass', limit=0)
    except ValueError as error:
        assert str(error) == 'Search limit must be at least 1'
    else:
        raise AssertionError('Expected ValueError')


def test_search_scope_filters_mixed_hits(monkeypatch):
    from types import SimpleNamespace

    for catalog, attr, ids in [(QCals, 'calc_root', ['std']), (PubCals, 'root', ['pub']),
                               (QtyCatalog, 'root', ['unit', 'qty'])]:
        nodes = {key: key for key in ids}
        monkeypatch.setattr(catalog, attr, SimpleNamespace(get_node_by_id=nodes.get), raising=False)

    hits = [{'id': key, 'node_type': kind} for key, kind in
            [('std', 'c'), ('pub', 'c'), ('unit', 'u'), ('qty', 'q')]]
    assert search_result_nodes(hits) == (['std'], ['pub'], ['unit', 'qty'])
    assert search_result_nodes(hits, SearchScope.CALCULATORS) == (['std'], ['pub'], [])
    assert search_result_nodes(hits, SearchScope.UNITS_AND_QUANTITIES) == ([], [], ['unit', 'qty'])
    assert search_result_nodes(hits, SearchScope.NONE) == ([], [], [])
