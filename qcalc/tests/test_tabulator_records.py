import json
from unittest.mock import Mock

import pytest
import qsett
from django.test import RequestFactory

qsett.init()

from calc import views_tabulator as views


@pytest.mark.parametrize('table, model_name', [('input', 'MyInput'), ('stuff', 'MyStuff')])
def test_record_operations(monkeypatch, table, model_name):
    rf = RequestFactory()
    model = Mock(DoesNotExist=LookupError)
    lookup = Mock(return_value=model)
    monkeypatch.setattr(views, 'apps', Mock(get_model=lookup))
    item = model.objects.get.return_value
    item.pk = 7
    update = getattr(views, 'update_' + table)
    delete = getattr(views, 'delete_' + table)

    response = update(rf.post('/', {'title': 'New'}, content_type='application/json'), 7)
    lookup.assert_called_once_with('calc', model_name)
    model.objects.get.assert_called_once_with(pk=7)
    assert item.title == 'New'
    item.save.assert_called_once_with()
    assert json.loads(response.content) == {'success': True, 'item': 7}

    assert delete(rf.delete('/'), 7).status_code == 200
    item.delete.assert_called_once_with()
    model.objects.get.side_effect = LookupError
    response = delete(rf.delete('/'), 7)
    assert response.status_code == 404
    assert json.loads(response.content)['success'] is False
