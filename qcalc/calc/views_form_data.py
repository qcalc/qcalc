# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha
# Responsibility: Build dynamic form classes and template context from saved values and user preferences.
"""Dynamic form contexts and request preference loading."""

from qutil.mod_commands import PREPARED_INPUT_COMMANDS
from calc import QPref, QSave
from django.forms import forms
from django.http import JsonResponse
from qcore import FileInput, QEncoderBase, QFieldHandler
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
    if mode == 0 and request.method == 'POST' and request.fs.cmd not in PREPARED_INPUT_COMMANDS:
        form = form_class(request.POST, request.FILES)
        json_doc['clean'] = form.is_valid()
        if json_doc['clean']:
            data = form.cleaned_data
            for name, upload in request.FILES.items():
                data[name] = FileInput.from_upload(name, upload)
    else:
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
    # | Anonymous users: Reads from the session and returns a copy.
    # | Authenticated users: Executes a database query on every call.
    # | Keeping request.session_pref avoids repeating database query during preference resolution.
    us = QPref.getp().copy()  # | User Session Preference, Defaults for the user
    request.session_pref = us
    request.pref.update(us)  # | effective values are computed later by resolve_effective_prefs()
