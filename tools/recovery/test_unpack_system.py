# SPDX-License-Identifier: MIT
# Copyright (c) 2026 KontikiOS contributors

import unittest

from unpack_system import transfers


class TransfersTest(unittest.TestCase):
    def test_full_list_and_rejections(self):
        header = ["4", "3", "0", "0"]
        self.assertEqual(transfers(header + ["erase 2,10,12", "new 2,0,2", "zero 2,2,3"]),
                         [("erase", 10, 12), ("new", 0, 2), ("zero", 2, 3)])
        with self.assertRaisesRegex(ValueError, "overlapping"):
            transfers(header + ["new 2,0,2", "zero 2,1,2"])
        with self.assertRaisesRegex(ValueError, "unsupported"):
            transfers(header + ["move 2,0,3"])
        with self.assertRaisesRegex(ValueError, "outside"):
            transfers(header + ["new 2,-1,2"])
