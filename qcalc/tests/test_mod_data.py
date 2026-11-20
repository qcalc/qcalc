# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha
# Tests generated with AI assistance. Reviewed and validated by the author.

import unittest
import sys
from pathlib import Path
from datetime import time as dt_time

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from qcore.qd_data import as_float, time2float, to_number
from qcore.qc_qty import Qty


class TestModData(unittest.TestCase):
    def test_time2float_seconds_milliseconds_microseconds(self):
        t = dt_time(1, 30, 15, 500000)
        self.assertEqual(time2float(t, 's'), 5415.5)
        self.assertEqual(time2float(t, 'ms'), 5415500)
        self.assertEqual(time2float(t, 'mics'), 5415500000)

    def test_to_number_numeric_inputs(self):
        self.assertEqual(to_number(12), 12.0)
        self.assertEqual(to_number(12.5), 12.5)
        self.assertEqual(to_number('12.5'), 12.5)
        self.assertEqual(to_number(' 12.5 '), 12.5)
        self.assertEqual(to_number('1,234', strip_commas=True), 1234.0)
        self.assertEqual(to_number(Qty('3 kg')), 3.0)

    def test_to_number_blank_defaults(self):
        self.assertIsNone(to_number(None))
        self.assertIsNone(to_number(''))
        self.assertIsNone(to_number('   '))
        self.assertIsNone(to_number(float('nan')))
        self.assertEqual(to_number(None, default=0.0), 0.0)
        self.assertEqual(to_number('', default=9.0), 9.0)
        self.assertIsNone(to_number('not a number'))
        self.assertIsNone(to_number(True))  # bool is not a number
        self.assertIsNone(to_number(Qty('3 kg'), allow_qty=False))

    def test_to_number_required_raises(self):
        with self.assertRaises(Exception):
            to_number('', required=True)
        with self.assertRaises(Exception):
            to_number('abc', required=True)
        self.assertEqual(to_number('7', required=True), 7.0)

    def test_as_float_wrapper(self):
        self.assertEqual(as_float('12.5'), 12.5)
        self.assertIsNone(as_float(None))
        self.assertIsNone(as_float('not available'))
        self.assertEqual(as_float(Qty('3 kg')), 3.0)
        with self.assertRaises(Exception):
            as_float('', required=True)


if __name__ == '__main__':
    unittest.main()
