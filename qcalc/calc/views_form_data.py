# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha
"""Dynamic form contexts and request preference loading."""

from calc import QPref, QSave
from django.forms import forms
from django.http import JsonResponse
from qcore import QFile, QEncoderBase, QFieldHandler
from qutil import HtmxHttpRequest


def create_dynamic_form_class(sname, json_schema, cid, json_s2f, post_data, proper_dict):
    # | Create "DynaForm" from database stored json_schema
    fh = QFieldHandler(sname, json_schema, cid, json_s2f, post_data, proper_dict)
    return type('DynaForm', (forms.Form,), fh.formfields)


def saved_io_response(_request):
    result = QSave.getp()  # Saving: STEP 2 of 2 (return json_d4f to JavaScript)
    return JsonResponse(result, encoder=QEncoderBase)


def build_dynamic_form_context(request, json_schema, json_data, json_s2f, json_doc, cid, mode=0):
    # | Generate html form for the created "DynaForm" from json_schema
    # | mode 0=input,1=output
    sname = json_doc['name']
    post_data = request.POST.dict() if request.method == 'POST' and mode == 0 else {}
    proper_dict = json_doc['info']['proper']
    form_class = create_dynamic_form_class(sname, json_schema, cid, json_s2f, post_data, proper_dict)
    data = json_data
    form = None
    if request.method == 'POST' and request.fs.cmd not in ['load_input', 'load_table', 'modify_input']:
        # [calculate, resize_table, display_table, edit_table, save]:
        if mode == 0:  # post, input
            form = form_class(request.POST, request.FILES)
            if form.is_valid():
                data = form.cleaned_data
                if request.FILES:
                    for ffld, fdata in request.FILES.items():
                        data[ffld] = QFile(ffld, fdata)
                json_doc['clean'] = True
            else:  # deb@13.09.23
                # | calculation will continue with previous cleaned data
                json_doc['clean'] = False
        elif mode == 1:  # post, output
            form = form_class(data)
    elif request.method == 'POST' and request.fs.cmd in ['load_input', 'load_table', 'modify_input']:
        form = form_class(data)
    else:  # get, input
        form = form_class(data)
    context = {
        'data': data,
        'form': form,
        'doc': json_doc,
        'cid': cid,
        'extra': {},  # json.dumps(extra)
    }
    return context


def load_user_preferences(request: HtmxHttpRequest):
    # | session level: import user preferences into the current request
    us = QPref.getp().copy()  # | User Session Preference, Defaults for the user
    request.session_pref = us
    request.pref.update(us)  # | effective values are computed later by resolve_effective_prefs()
