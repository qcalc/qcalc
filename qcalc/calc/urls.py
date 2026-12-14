# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha

from django.urls import path, re_path
from calc import views, views_tabulator, views_step2, views_api, views_form_data
from qsite.views import show_docs

urlpatterns = [
    path('', views.clear_calcs, name='clear-calc'),
    path('search-calculators/', views.q2cal_search, name='calc-search-calculators'),
    path('theme/', views.set_theme, name='calc-set-theme'),
    path('core/<str:fname>/', views.calculator_core_view, name='calc-core-func'),
    re_path(r'^core/(?P<path>([^/]+/)*)$', views.calculator_core_view, name='calc-core-func-args'),

    path('run/<str:fname>/', views.run_calculator_json_view, name='calc-run-func'),
    re_path(r'^run/(?P<path>([^/]+/)*)$', views.run_calculator_json_view, name='calc-run-func-args'),
    path('add/', views.add_calculator_view, name='calc-add-func'),
    path('step2/', views_step2.handle_step2_request, name='calc-step2'),
    path('open/', views.open_calculator_input_view, name='calc-open-func'),
    path('help/', show_docs, name='show-docs'),
    path('help/<str:fname>/', views.calculator_help_view, name='calc-add-func-help'),
    path('dump/', views.dump, name='calc-dump'),
    path('io/', views_step2.calc_io, name='calc-io'),
    path('io/clear/<str:cid>/', views_step2.calc_io_clear, name='calc-io-clear'),
    path('mems/', views.mems, name='calc-mems'),
    path('jcache/', views.jcache, name='calc-jcache'),
    path('cart/', views.add_to_cart, name='calc-cart'),
    path('save/', views_form_data.saved_io_response, name='calc-save'),
]

# | must stay above the catch-all '<str:fname>/' routes at the bottom
urlpatterns += [
    path('api/v1/', views_api.api_index, name='calc-api-index'),
    path('api/v1/<str:fid>/schema/', views_api.api_schema, name='calc-api-schema'),
    path('api/v1/<str:fid>/run/', views_api.api_run, name='calc-api-run'),
]

urlpatterns += [
    path('fill_input_data/<str:scope>/<str:fname>/<str:varid>/', views.fill_input_data, name='fill_input_data'),
    path('scroll_input/<str:scope>/<str:item_id>/<str:cid>/', views_tabulator.scroll_input, name='scroll_input'),

    path('tabulate_input/<str:scope>/<str:item_id>/<str:cid>/', views_tabulator.tabulate_input, name='tabulate_input'),
    path('get_input_data/<str:scope>/<str:item_id>/', views_tabulator.get_input_data, name='get_input_data'),  # used
    path('update_input/<int:id>/', views_tabulator.update_input, name='update_input'),  # used in tabulator
    path('delete_input/<int:id>/', views_tabulator.delete_input, name='delete_input'),  # used in tabulator

    path('tabulate_stuff/<str:scope>/<str:item_id>/<str:cid>/', views_tabulator.tabulate_stuff, name='tabulate_stuff'),
    path('get_stuff_data/<str:scope>/<str:item_id>/', views_tabulator.get_stuff_data, name='get_stuff_data'),  # used
    path('update_stuff/<int:id>/', views_tabulator.update_stuff, name='update_stuff'),  # used in tabulator
    path('delete_stuff/<int:id>/', views_tabulator.delete_stuff, name='delete_stuff'),  # used in tabulator
]

urlpatterns += [
    # | follwoing must be the last
    path('<str:fname>/', views.calculator_form_view, name='calc-func'),
    re_path(r'^(?P<path>([^/]+/)*)$', views.calculator_form_view, name='calc-func-args'),
]
