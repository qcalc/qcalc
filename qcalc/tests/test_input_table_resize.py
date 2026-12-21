# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha
# Tests generated with AI assistance. Reviewed and validated by the author.

import qsett

qsett.init()

import json
import re
from types import SimpleNamespace

import pandas as pd
import pytest

from qcore.qd_df import resize_df
from qcore.qf_qwidgets import TabulatorWidget
from qutil import FormFlowState
from calc import views as calc_views
from calc import views_calculator
from calc import views_posted_input


# --- resize_df: pure-function regression coverage for the 0-row/0-col crash ---

def test_resize_df_zero_shape_does_not_raise_and_clamps_to_one():
    df = pd.DataFrame({"A": [1, 2, 3]})

    result = resize_df(df, 0, 0)

    assert len(result) == 1
    assert len(result.columns) == 1


def test_resize_df_zero_col_with_keep_last_col_does_not_raise():
    df = pd.DataFrame({"A": [1, 2, 3]})

    result = resize_df(df, 0, 0, 1)

    assert len(result) == 1
    assert len(result.columns) >= 1


def test_resize_df_negative_shape_clamps_to_one():
    df = pd.DataFrame({"A": [1, 2, 3]})

    result = resize_df(df, -5, -5)

    assert len(result) == 1
    assert len(result.columns) == 1


def test_resize_df_new_cells_are_blank_not_none_text():
    # na_rep='None' (used by df.to_html for redo/chart compatibility) must
    # only affect genuine missing values, not cells added by a resize.
    df = pd.DataFrame({"A": [1, None], "B": [3, 4]})

    grown = resize_df(df, 4, 3)
    html = grown.to_html(na_rep="None", index=False)

    assert html.count("None") == 1  # only the pre-existing NaN in column A
    assert "<td></td>" in html  # resized cells render blank


def test_resize_df_grows_rows_and_cols():
    df = pd.DataFrame({"A": [1, 2], "B": [3, 4]})

    result = resize_df(df, 4, 3)

    assert len(result) == 4
    assert len(result.columns) == 3


def test_resize_df_shrinks_rows_and_cols():
    df = pd.DataFrame({"A": [1, 2, 3], "B": [4, 5, 6], "C": [7, 8, 9]})

    result = resize_df(df, 1, 1)

    assert len(result) == 1
    assert len(result.columns) == 1


def test_resize_df_ncol_clamped_to_125():
    df = pd.DataFrame({"A": [1]})

    result = resize_df(df, 1, 500)

    assert len(result.columns) == 125


# --- TabulatorWidget: end-to-end resize/update through the actual input-table widget ---

def _resize_value(data, columns, row, col, mode="edit"):
    return json.dumps({
        "data": data,
        "columns": columns,
        "shape": [row, col],
        "mode": mode,
    })


def test_tabulator_widget_resize_to_zero_does_not_crash():
    widget = TabulatorWidget(cid="cid1", class_="table-in")

    html = widget.render(
        "mytable",
        _resize_value(data=[[1, 2]], columns=["A", "B"], row=0, col=0),
        attrs=None,
    )

    assert html  # rendered without raising, table degraded to 1x1 rather than exploding


def test_tabulator_widget_update_preserves_data_without_resize():
    widget = TabulatorWidget(cid="cid1", class_="table-in")
    value = json.dumps({
        "data": [[1, 2], [3, 4]],
        "columns": ["A", "B"],
        "shape": [],
        "mode": "edit",
    })

    html = widget.render("mytable", value, attrs=None)

    assert "table-in" in html
    assert "cid1_mytable" in html


def test_tabulator_widget_resize_grows_table():
    widget = TabulatorWidget(cid="cid1", class_="table-in")

    html = widget.render(
        "mytable",
        _resize_value(data=[[1, 2]], columns=["A", "B"], row=5, col=4),
        attrs=None,
    )

    assert 'value="5" id="id_cid1_mytable_row"' in html


# --- calculator_form_view: server-side routing - ordinary POSTs always get the
# output-fragment (partial refresh by default, interactive or not); only
# structural submits (structural cmd set, header, or posted marker) get the
# full form re-render ---

def _make_view_request(monkeypatch, cmd, interactive_pref=True, interactive_info=True,
                       table_cmd_header=None, structural_post_field=None):
    rendered = {}

    def fake_common(request, **dictf):
        pass  # request already carries the pref/json_doc/cmd needed by the branch under test

    def fake_render(request, template_name, context):
        rendered["template"] = template_name
        return SimpleNamespace(status_code=200)

    monkeypatch.setattr(
        calc_views.CalculatorRequestProcessor,
        "prepare",
        lambda processor: fake_common(processor.request, **processor.route_args),
    )
    monkeypatch.setattr(views_calculator, "render_calculator_template", fake_render)

    headers = {}
    if table_cmd_header:
        headers["X-QCalc-Structural-Cmd"] = table_cmd_header
    post = {}
    if structural_post_field:
        post["qcalc_structural_cmd"] = structural_post_field
    request = SimpleNamespace(
        method="POST",
        GET={},
        pref={"interactive": interactive_pref},
        json_doc={"info": {"interactive": interactive_info, "layout": ""}},
        fs=FormFlowState(cmd=cmd),
        context={},
        headers=headers,
        POST=post,
    )
    calc_views.calculator_form_view(request)
    return rendered["template"]


@pytest.mark.parametrize(
    "cmd",
    ["load_input", "load_table", "resize_table", "edit_table", "display_table", "modify_input"],
)
def test_structural_table_commands_get_full_form(monkeypatch, cmd):
    template = _make_view_request(monkeypatch, cmd=cmd)

    assert template != "layout-output-1-section.html"


@pytest.mark.parametrize("pref_on,info_on", [(True, True), (True, False), (False, True), (False, False)])
def test_plain_field_change_always_uses_output_fragment(monkeypatch, pref_on, info_on):
    # the whole point of the refactor: partial refresh is the default for ALL
    # calculators, not gated on interactive pref / calculator interactive flag
    template = _make_view_request(monkeypatch, cmd="",
                                  interactive_pref=pref_on, interactive_info=info_on)

    assert template == "layout-output-1-section.html"


def test_table_cmd_header_forces_full_form_response(monkeypatch):
    # X-QCalc-Structural-Cmd is set by qcalc_FullFormSubmit for Resize/Edit
    # structural submits; the server must answer with the full form so the
    # resized input table actually reaches the DOM even when interactive mode
    # is on.
    template = _make_view_request(monkeypatch, cmd="", table_cmd_header="1")

    assert template != "layout-output-1-section.html"


def test_structural_cmd_post_field_forces_full_form_response(monkeypatch):
    # qcalc_FullFormSubmit also tags the request body via hx-vals
    # (qcalc_structural_cmd=1) so non-interactive forms - which never load
    # interactive.js and thus never get the configRequest listener - still
    # get a full-form response from the server.
    template = _make_view_request(monkeypatch, cmd="", structural_post_field="1")

    assert template != "layout-output-1-section.html"


# --- callback_button(): input-updating command buttons (Format Code, Load Code,
# Validate Code, ...) must also request a full-form response, since they target
# "closest form" directly and the server's default response is now the
# output-only fragment ---

def test_callback_button_marks_request_as_structural():
    from qutil.mod_links import callback_button

    html = callback_button("mycal", "Validate Code", "command_hook", args=["validate"])
    vals = json.loads(re.search(r"hx-vals='([^']*)'", html).group(1))

    assert 'hx-target="closest form"' in html
    assert '"qcalc_structural_cmd": "1"' in html
    assert json.loads(vals['qcalc_action']) == {'cmd': 'command_hook', 'args': ['validate'], 'kwargs': {}}


def test_callback_button_sets_explicit_inner_swap():
    # hx-swap is inheritable in htmx; the calculator form itself carries
    # hx-swap="outerHTML" for its own #output-part target, so without an
    # explicit hx-swap="innerHTML" here a callback_button's swap would
    # delete the <form> element itself instead of just its contents.
    from qutil.mod_links import callback_button

    html = callback_button("mycal", "Format Code", "modify_input", kwargs={"code": "format"})

    assert 'hx-swap="innerHTML"' in html


def test_action_button_posts_the_command_to_the_calculator_and_escapes_values():
    from qutil.mod_links import action_button

    html = action_button('apply"rate', '<Apply>', 'modify_input', args=['items'],
                         kwargs={'items': {'dataset_type': 'item_rates'}}, sync_table=True,
                         update_after_swap=True, button_class='custom" class')
    vals = json.loads(re.search(r'hx-vals="([^"]*)"', html).group(1).replace('&quot;', '"'))

    assert 'hx-post="/calc/apply&quot;rate/?part=2"' in html
    assert 'class="btn btn-info btncmd custom&quot; class"' in html and '&lt;Apply&gt;' in html
    assert 'data-qcalc-action="1" data-qcalc-sync-table="1" data-qcalc-update-after-swap="1"' in html
    assert json.loads(vals['qcalc_action']) == {
        'cmd': 'modify_input', 'args': ['items'], 'kwargs': {'items': {'dataset_type': 'item_rates'}}
    }
    assert vals['qcalc_structural_cmd'] == '1'
    assert 'data-qcalc-sync-table' not in action_button('f', 'Go', 'load_table')


@pytest.mark.parametrize('calculator, caption, cmd', [
    ('csv_editor', 'Load CSV', 'load_table'),
    ('stock_chart', 'Load CSV', 'load_table'),
    ('cost', 'Apply Rates', 'modify_input'),
    ('scenario', 'Apply Compare', 'modify_input'),
])
def test_calculator_action_buttons_post_the_command_without_a_script(calculator, caption, cmd):
    from django.test import Client

    html = Client(HTTP_HOST='localhost').get(f'/calc/core/{calculator}/').content.decode()
    button = re.search(rf'<button[^>]*data-qcalc-action[^>]*>{caption}</button>', html).group(0)
    vals = json.loads(re.search(r'hx-vals="([^"]*)"', button).group(1).replace('&quot;', '"'))

    assert f'hx-post="/calc/{calculator}/?part=2"' in button
    assert json.loads(vals['qcalc_action'])['cmd'] == cmd
    assert 'button[name=' not in html


def test_csv_editor_load_button_sends_the_field_names():
    from django.test import Client

    html = Client(HTTP_HOST='localhost').get('/calc/core/csv_editor/').content.decode()
    button = re.search(r'<button[^>]*name="load"[^>]*>Load CSV</button>', html).group(0)
    vals = json.loads(re.search(r'hx-vals="([^"]*)"', button).group(1).replace('&quot;', '"'))

    assert json.loads(vals['qcalc_action']) == {
        'cmd': 'load_table', 'from': 'upload_csv', 'to': 'csv_table', 'delimiter': 'delimiter',
        'quoting': 'quoting', 'url': 'csv_url', 'mode': 'mode',
    }


def test_opening_saved_input_builds_the_form_with_saved_values():
    from django.test import Client

    saved_input = {
        'function': 'bmi',
        'input': {'weight': '70 kg', 'height': '1.75 m'},
    }

    response = Client(HTTP_HOST='localhost').get(
        '/calc/open/',
        {'json': json.dumps(saved_input), 'part': '1'},
    )
    html = response.content.decode()

    assert response.status_code == 200
    assert re.search(r'name="weight"[^>]*value="70(?:\.0)?"', html)
    assert re.search(r'name="height"[^>]*value="1\.75"', html)
    assert 'data-default="kg"' in html
    assert 'data-default="m"' in html


def test_csv_load_post_preserves_other_typed_values_and_rebuilds_the_form(monkeypatch):
    from django.test import Client

    loaded = pd.DataFrame({'Loaded column': ['loaded value']})
    calls = []

    def fake_csv2df(source, delimiter, quoting):
        calls.append((source, delimiter, quoting))
        return loaded

    monkeypatch.setattr(views_posted_input, 'csv2df', fake_csv2df)
    action = {
        'cmd': 'load_table',
        'from': 'upload_csv',
        'to': 'csv_table',
        'delimiter': 'delimiter',
        'quoting': 'quoting',
        'url': 'csv_url',
        'mode': 'mode',
    }
    response = Client(HTTP_HOST='localhost').post(
        '/calc/csv_editor/?part=2',
        {
            'cid': 'csv_editor__load-test',
            'input_id': '0',
            'mode': 'URL',
            'csv_url': 'https://example.test/data.csv',
            'delimiter': '|',
            'quoting': '1',
            'extra': json.dumps(action),
            'qcalc_action': json.dumps(action),
            'qcalc_structural_cmd': '1',
        },
        HTTP_HX_REQUEST='true',
    )
    html = response.content.decode()

    assert response.status_code == 200
    assert calls == [('https://example.test/data.csv', '|', '1')]
    assert re.search(r'name="delimiter"[^>]*value="\|"', html)
    assert 'Loaded column' in html
    assert 'loaded value' in html


def test_csv_file_load_remembers_the_uploaded_file_after_rebuilding_the_form(monkeypatch):
    from django.core.files.uploadedfile import SimpleUploadedFile
    from django.test import Client

    content = b'Name,Value\nAda,1\n'
    loaded = pd.DataFrame({'Loaded column': ['loaded value']})
    parsed = []

    def fake_csv2df(source, delimiter, quoting):
        parsed.append((source.read(), delimiter, quoting))
        return loaded

    monkeypatch.setattr(views_posted_input, 'csv2df', fake_csv2df)
    action = {
        'cmd': 'load_table',
        'from': 'upload_csv',
        'to': 'csv_table',
        'delimiter': 'delimiter',
        'quoting': 'quoting',
        'url': 'csv_url',
        'mode': 'mode',
    }
    response = Client(HTTP_HOST='localhost').post(
        '/calc/csv_editor/?part=2',
        {
            'cid': 'csv_editor__file-load-test',
            'input_id': '0',
            'mode': 'File',
            'upload_csv': SimpleUploadedFile('data.csv', content, content_type='text/csv'),
            'delimiter': ',',
            'quoting': '1',
            'extra': json.dumps(action),
            'qcalc_action': json.dumps(action),
            'qcalc_structural_cmd': '1',
        },
        HTTP_HX_REQUEST='true',
    )
    html = response.content.decode()

    assert response.status_code == 200
    assert parsed == [(content.decode(), ',', '1')]
    assert 'Loaded column' in html
    assert 'Remembered: data.csv' in html
