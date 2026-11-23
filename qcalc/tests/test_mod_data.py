# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha
# Tests generated with AI assistance. Reviewed and validated by the author.

import unittest
import sys
from pathlib import Path
from datetime import time as dt_time

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from qcore.qd_data import as_float, time2float, to_float
from qcore.qc_qty import Qty


class TestModData(unittest.TestCase):
    def test_time2float_seconds_milliseconds_microseconds(self):
        t = dt_time(1, 30, 15, 500000)
        self.assertEqual(time2float(t, 's'), 5415.5)
        self.assertEqual(time2float(t, 'ms'), 5415500)
        self.assertEqual(time2float(t, 'mics'), 5415500000)

    def test_as_float_numeric_inputs(self):
        self.assertEqual(as_float(12), 12.0)
        self.assertEqual(as_float(12.5), 12.5)
        self.assertEqual(as_float('12.5'), 12.5)
        self.assertEqual(as_float(' 12.5 '), 12.5)
        self.assertEqual(as_float('1,234', strip_commas=True), 1234.0)
        self.assertEqual(as_float(Qty('3 kg')), 3.0)

    def test_as_float_blank_defaults(self):
        self.assertIsNone(as_float(None))
        self.assertIsNone(as_float(''))
        self.assertIsNone(as_float('   '))
        self.assertIsNone(as_float(float('nan')))
        self.assertEqual(as_float(None, default=0.0), 0.0)
        self.assertEqual(as_float('', default=9.0), 9.0)
        self.assertIsNone(as_float('not a number'))
        self.assertIsNone(as_float(True))  # bool is not a number
        self.assertIsNone(as_float(Qty('3 kg'), allow_qty=False))

    def test_to_float_required_raises(self):
        with self.assertRaises(Exception):
            to_float('')
        with self.assertRaises(Exception):
            to_float('abc')
        self.assertEqual(to_float('7'), 7.0)

    def test_as_float_wrapper(self):
        self.assertEqual(as_float('12.5'), 12.5)
        self.assertIsNone(as_float(None))
        self.assertIsNone(as_float('not available'))
        self.assertEqual(as_float(Qty('3 kg')), 3.0)
        with self.assertRaises(Exception):
            to_float('')


if __name__ == '__main__':
    unittest.main()
