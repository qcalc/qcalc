# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha
# Responsibility: Serve and update tabular views of saved inputs, user data and favorites.

from enum import StrEnum

from django.http import JsonResponse
from django.shortcuts import render
from django.apps import apps
import json
from django.views.decorators.http import require_POST
from django.views.decorators.http import require_http_methods
from qutil import is_loggedin, fid2owner, user_name
from django.views.decorators.cache import never_cache


class TabulatorScope(StrEnum):
    EXAMPLES = 'examples'
    VARIANTS = 'variants'
    UPDATE = 'update'
    MYCAL = 'mycal'


@never_cache
def scroll_input(request, scope, item_id, cid):
    qryset = get_input_data(request, scope, item_id, jresp=False)
    return render(request, 'input_scroller.html',
                  {'scope': scope, 'item_id': item_id, 'qryset': qryset, 'cid': cid})


def tabulate_input(request, scope, item_id, cid):
    cal_id, cal_name, cal_owner = fid2owner(item_id)
    is_owner = (user_name(request) == cal_owner)
    return render(request, 'input_tabulator.html',
                  {'scope': scope, 'item_id': item_id, 'cid': cid, 'is_owner': is_owner})


def tabulate_stuff(request, scope, item_id, cid):
    # is_staff is used to restrict creating public calculator only to staff users.
    # restriction is here: function stuff_columns() in stuff_tabulator.html
    # Non-staff users can only create private calculator.
    # All users can share their private calculators with others by sharing the access_token.
    is_staff = 'y' if request.user.is_staff else 'n'
    can_publish = 'y' if request.user.can_publish else 'n'
    return render(request, 'stuff_tabulator.html',
                  {'scope': scope, 'item_id': item_id, 'cid': cid, 'is_staff': is_staff, 'can_publish': can_publish})


def get_input_data(request, scope, item_id, jresp=True):  # used in input_tabulator
    # | get the variant or example 'input' records of an item_id (cal_id) from MyInput
    myinputs = apps.get_model('calc', 'MyInput').objects
    item_data = []
    items = []
    if scope == TabulatorScope.EXAMPLES:
        # | Apply explicit ordering to avoid Paginator warning
        if item_id == '-all-':
            items = myinputs.filter(object_id='input', is_example=True).order_by('id')
        else:
            items = myinputs.filter(object_id='input', item_id=item_id, is_example=True).order_by('id')
    elif scope == TabulatorScope.VARIANTS and is_loggedin(request):
        if item_id == '-all-':
            items = myinputs.filter(user=request.user, object_id='input', is_example=False).order_by('id')
        else:
            items = myinputs.filter(user=request.user, object_id='input', item_id=item_id,
                                    is_example=False).order_by('id')
    elif scope == TabulatorScope.UPDATE and is_loggedin(request):
        if item_id == '-all-':
            items = myinputs.filter(user=request.user, object_id='input').order_by('id')
        else:
            items = myinputs.filter(user=request.user, object_id='input', item_id=item_id).order_by('id')

    for item in items:
        i_data = {
            'id': item.id,
            'owner': item.user.username,
            'object_id': item.object_id,
            'item_id': item.item_id,
            'variant_id': item.variant_id,
            'description': item.description,
            'is_shared': item.is_shared,
            'is_example': item.is_example,
            'access_token': item.access_token,
        }
        if item_id == '-all-':
            i_data.update({
                'item': item.item,  # JSONField
                'changed_on': item.changed_on,
            })
        item_data.append(i_data)
    if not jresp: return item_data
    return JsonResponse({
        'items': item_data,
    })


def get_stuff_data(request, scope, item_id, jresp=True):  # used in stuff_tabulator
    # | get the 'input' records of an item_id (cal_id) from MyStuff
    mystuffs = apps.get_model('calc', 'MyStuff').objects

    # Apply explicit ordering to avoid Paginator warning
    item_data = []
    if scope == TabulatorScope.MYCAL and is_loggedin(request):
        user = request.user

        if item_id == '-all-':
            items = mystuffs.filter(user=user, object_id='mycal').order_by('id')
        else:
            items = mystuffs.filter(user=user, object_id='mycal', item_id=item_id).order_by('id')

        for item in items:
            i_data = {
                'id': item.id,
                'owner': item.user.username,
                'object_id': item.object_id,
                'item_id': item.item_id,
                'is_public': item.is_public,
                'is_staff': 'y' if item.user.is_staff else 'n',
            }
            if item_id == '-all-':
                i_data.update({
                    'changed_on': item.changed_on,
                })
            item_data.append(i_data)
    if not jresp: return item_data
    return JsonResponse({
        'items': item_data,
    })


def get_fav_data(fav_dict: dict) -> dict:  # , jresp=True
    # | get 'input' records of all favorites in fav_dict from MyInput
    myinputs = apps.get_model('calc', 'MyInput').objects
    funcs_by_input = {}  # input id -> favorite func ids that list it
    for func_id, input_ids in fav_dict.items():
        for input_id in input_ids:
            funcs_by_input.setdefault(input_id, []).append(func_id)

    item_data = {func_id: [] for func_id in fav_dict}
    if not funcs_by_input:
        return item_data

    # | one query for all favorites; values() joins the user so no per-row query is needed
    rows = myinputs.filter(object_id='input', id__in=list(funcs_by_input)).values(
        'id', 'user__username', 'object_id', 'item_id', 'variant_id', 'description', 'is_shared', 'access_token')
    for row in rows:  # id's are unique
        i_data = {
            'id': row['id'],
            'owner': row['user__username'],
            'object_id': row['object_id'],
            'item_id': row['item_id'],
            'variant_id': row['variant_id'],
            'description': row['description'],
            'is_shared': row['is_shared'],
            'access_token': row['access_token'],
        }
        for func_id in funcs_by_input[row['id']]:
            item_data[func_id].append(i_data)

    # if jresp: return JsonResponse(item_data)
    return item_data


class TabulatorRecords:
    """Shared record operations for the input and stuff tables."""

    def __init__(self, model_name):
        self.model = apps.get_model('calc', model_name)

    def update(self, record_id, data):
        item = self.model.objects.get(pk=record_id)
        for field, value in data.items():
            setattr(item, field, value)
        item.save()
        return JsonResponse({"success": True, "item": item.pk})

    def delete(self, record_id):
        try:
            item = self.model.objects.get(pk=record_id)
        except self.model.DoesNotExist:
            return JsonResponse({"success": False, "error": "Record not found"}, status=404)
        item.delete()
        return JsonResponse({"success": True})


@require_POST
def update_input(request, id):
    return TabulatorRecords('MyInput').update(id, json.loads(request.body))


@require_http_methods(["DELETE"])
def delete_input(_request, id):
    return TabulatorRecords('MyInput').delete(id)


@require_POST
def update_stuff(request, id):
    return TabulatorRecords('MyStuff').update(id, json.loads(request.body))


@require_http_methods(["DELETE"])
def delete_stuff(_request, id):
    return TabulatorRecords('MyStuff').delete(id)
