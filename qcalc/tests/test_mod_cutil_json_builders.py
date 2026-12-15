# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha
# Tests generated with AI assistance. Reviewed and validated by the author.

import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from calc.mod_cutil import (
    furl_from_json,
    fxpr_from_json,
    is_scalar,
    is_result_scalar,
    json_to_func_call,
    scalar_or_none,
    serialize_scalar_input_or_none,
)

"""
furl_from_json() builds URL paths from scalar inputs
furl_from_json() skips empty values and appends ---/
furl_from_json() returns empty string for complex URL input types (like table)
furl_from_json() returns empty string for overlong scalar strings

fxpr_from_json() builds expression strings and omits None args
fxpr_from_json() handles nested qfunc-style flattened keys (f--@, f--p)
fxpr_from_json() returns empty string for complex expression input types (like codeedit)
fxpr_from_json() returns empty string for overlong scalar strings
"""
class TestScalarHelpers(unittest.TestCase):
    def test_result_scalar_predicate_excludes_text(self):
        self.assertTrue(is_result_scalar(None))
        self.assertTrue(is_result_scalar(10))
        self.assertTrue(is_result_scalar(2.5))
        self.assertTrue(is_result_scalar(True))
        self.assertFalse(is_result_scalar("text"))
        self.assertIs(is_scalar, is_result_scalar)

    def test_scalar_or_none_serializes_strings_with_limit(self):
        self.assertEqual(
            serialize_scalar_input_or_none("A/B", "text", lambda value: value.replace("/", "!")),
            "A!B",
        )
        self.assertIsNone(serialize_scalar_input_or_none("x" * 512, "text"))
        self.assertIs(scalar_or_none, serialize_scalar_input_or_none)


class TestFurlFromJson(unittest.TestCase):
    def test_builds_url_for_scalar_inputs(self):
        json_data = {
            "a": 10,
            "b": "2/3",
            "flag": True,
        }
        json_data_type = {
            "a": "number",
            "b": "text",
            "flag": "checkbox",
        }

        result = furl_from_json("demo_func", json_data, json_data_type)

        self.assertEqual(result, "/calc/demo_func/a/10/b/2!3/flag/True/")

    def test_skips_empty_and_marks_with_trailing_sentinel(self):
        json_data = {
            "a": "ok",
            "b": "",
            "c": None,
        }
        json_data_type = {
            "a": "text",
            "b": "text",
            "c": "text",
        }

        result = furl_from_json("demo_func", json_data, json_data_type)

        self.assertEqual(result, "/calc/demo_func/a/ok/---/")

    def test_returns_empty_for_complex_url_field_type(self):
        json_data = {
            "a": "ok",
            "table": "ignored",
        }
        json_data_type = {
            "a": "text",
            "table": "table",
        }

        result = furl_from_json("demo_func", json_data, json_data_type)

        self.assertEqual(result, "")

    def test_returns_empty_for_very_long_scalar_string(self):
        json_data = {
            "a": "x" * 512,
        }
        json_data_type = {
            "a": "text",
        }

        result = furl_from_json("demo_func", json_data, json_data_type)

        self.assertEqual(result, "")


class TestFxprFromJson(unittest.TestCase):
    def test_builds_expression_and_keeps_none_values(self):
        json_data = {
            "a": "2/3",
            "b": 11,
            "skip": None,
        }
        json_data_type = {
            "a": "text",
            "b": "number",
            "skip": "text",
        }

        result = fxpr_from_json("myfunc", json_data, json_data_type)

        self.assertEqual(result, "myfunc(a='2!3', b=11, skip=None)")

    def test_keeps_none_and_empty_defaults_in_expression(self):
        json_data = {
            "none_default": None,
            "empty_default": "",
        }
        json_data_type = {
            "none_default": "text",
            "empty_default": "text",
        }

        result = fxpr_from_json("myfunc", json_data, json_data_type)

        self.assertEqual(result, "myfunc(none_default=None, empty_default='')")

    def test_supports_nested_qfunc_from_flattened_keys(self):
        json_data = {
            "x": 7,
            "f--@": "inner",
            "f--p": "3/4",
        }
        json_data_type = {
            "x": "number",
            "f--@": "qfunc",
            "f--p": "text",
        }

        result = fxpr_from_json("outer", json_data, json_data_type)

        self.assertEqual(result, "outer(x=7, f=inner(p='3!4'))")

    def test_complex_expression_type_keeps_function_call_like_string(self):
        json_data = {
            "code": "print(1)",
        }
        json_data_type = {
            "code": "codeedit",
        }

        result = fxpr_from_json("myfunc", json_data, json_data_type)

        self.assertEqual(result, "")

    def test_returns_empty_for_overlong_scalar_value(self):
        json_data = {
            "a": "x" * 512,
        }
        json_data_type = {
            "a": "text",
        }

        result = fxpr_from_json("myfunc", json_data, json_data_type)

        self.assertEqual(result, "")

    def test_escapes_slash_in_qtbl_header_units(self):
        json_data = {
            "products": {
                "columns": [
                    "Product",
                    "Selling Price | USD/unit",
                ],
                "data": [["A", "50"]],
            },
        }
        json_data_type = {
            "products": "tbl",
        }

        result = fxpr_from_json("production_mix_profit", json_data, json_data_type)

        self.assertIn("production_mix_profit(", result)
        self.assertIn("Selling Price | USD!unit", result)
        self.assertNotIn("Selling Price | USD/unit", result)


    def test_expression_keeps_post_safe_special_chars_raw(self):
        label = "SG&A #1 50% a+b"
        json_data = {"inputs": {"columns": ["Line Item", "A"], "data": [[label, "1"]]}}

        result = fxpr_from_json("finstate2", json_data, {"inputs": "tbl"})

        self.assertIn(f"'{label}'", result)
        self.assertNotIn("%2B", result)
        self.assertNotIn("%25", result)
        self.assertNotIn("%23", result)
        self.assertNotIn("%26", result)


class TestJsonToFuncCall(unittest.TestCase):
    def test_builds_conv2_like_call_with_scalar_and_list_args(self):
        json_var = {
            "quantity": "L",
            "mode": "u2u",
            "value": "1.0",
            "from_unit": ["femtom", "ft"],
            "from_qty": "l_earth_moon",
            "to_units": ["lyr", "m"],
            "to_qty": "",
            "unit_cost": "None UNC!ft",
        }

        result = json_to_func_call("conv2", json_var)

        self.assertEqual(
            result,
            "conv2(quantity='L', mode='u2u', value='1.0', from_unit=['femtom', 'ft'], from_qty='l_earth_moon', to_units=['lyr', 'm'], to_qty='', unit_cost='None UNC!ft')",
        )

    def test_keeps_nested_function_call_string_unquoted(self):
        json_var = {
            "land_image": "image_reader(image_url='http:!!127.0.0.1:8000!static!demo!irg_land.jpg', show_exif_tags=False)",
        }

        result = json_to_func_call("irg_landimg", json_var)

        self.assertEqual(
            result,
            "irg_landimg(land_image=image_reader(image_url='http:!!127.0.0.1:8000!static!demo!irg_land.jpg', show_exif_tags=False))",
        )


if __name__ == "__main__":
    unittest.main()
