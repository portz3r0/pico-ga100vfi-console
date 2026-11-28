#!/usr/bin/env python3
"""FF DECODER BOUNDARY — the …075 brick class (2026-11-28).

The FF decoder consumes rows 222..(first bit5-set row - 1); rows from the
bit5 row up execute as IFF boot-stream INSTRUCTIONS (evidence/105-107).
The …075 card's canary at 303 moved its boundary to 302; the console's
allocator searched to 487, found blanks at 313/314, burned the DEVID
pair there — arming two pre-firmware instructions — and the card stopped
enumerating. Contract under test:

  a. ff_layout derives ff_dec_end from the card's OWN rows (canary at 303
     -> 302; no bit5 row -> stock 487);
  b. burn_zone never extends above the boundary;
  c. ff_policy hard-flags any record row above the boundary, naming the
     IFF stream (this is the ONE universal gate every burn path calls);
  d. rebrand_plan on a …075-shaped card (222-302 full, canary 303)
     ERRORS with the decoder-window message — never plans 313/314;
  e. a stock card (no canary) still places normally up to 487;
  f. the GUI reads the boundary: ffDecEnd(), the IFF region branch, the
     queue-row clamp, and the allocator bound exist in gui.py.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from ga100vfi.console import service as S                                  # noqa: E402

GUI_SRC = os.path.join(os.path.dirname(__file__), "..",
                       "ga100vfi", "console", "gui.py")

CANARY = 0x00010020            # bit5 set — the …075 row-303 terminator
DEVIDA = 0x416A0942            # chain 2, block 37, bit5 clear
DEVIDB = 0x416A0982            # chain 2, block 38, bit5 clear


def mk_rows(occupied):
    rows = {str(r): 0 for r in range(0, 488)}
    for r, v in occupied.items():
        rows[str(r)] = v
    return rows


def filler(r):
    """Occupied-looking record word with bit5 CLEAR (a bit5 word would BE
    the canary and move the boundary — that is the very mechanism here)."""
    return 0x00080000 | ((r & 0x3F) << 6) | 1


def o75_rows():
    """…075 shape: every FF row 222-302 occupied, canary at 303, blanks
    304+ (the trap: first-free to 487 lands inside the IFF stream)."""
    occ = {r: filler(r) for r in range(222, 303)}       # filler records
    occ[303] = CANARY
    occ[304] = 0x420004C1                                # FBP above boundary
    occ[305] = 0x00100201                                # GPC above boundary
    return occ


class LayoutBoundaryTest(unittest.TestCase):
    def test_canary_moves_boundary_to_302(self):
        L = S.ff_layout_from_rows(mk_rows(o75_rows()))
        self.assertEqual(L["ff_dec_end"], 302)

    def test_stock_card_keeps_487(self):
        L = S.ff_layout_from_rows(mk_rows({250: 0x00080000}))
        self.assertEqual(L["ff_dec_end"], 487)

    def test_burn_zone_clamped_to_boundary(self):
        # occupied only below the canary: zone must end at 302, not 487-ish
        occ = {r: filler(r) for r in range(222, 280)}
        occ[303] = CANARY
        L = S.ff_layout_from_rows(mk_rows(occ))
        self.assertEqual(L["ff_dec_end"], 302)
        self.assertLessEqual(L["burn_zone"][1], 302)
        self.assertLessEqual(L["free_in_zone"], 302 - S.FF_START + 1)

    def test_layout_without_values_falls_back(self):
        # occupancy alone cannot prove a canary exists: boundary unknown
        # -> stock window (live scans and dump embeds always carry values)
        L = S.ff_layout_from_occupied([250, 303])   # no values -> unknown
        self.assertEqual(L["ff_dec_end"], S.FF_END)


class PolicyGateTest(unittest.TestCase):
    def setUp(self):
        self.L = S.ff_layout_from_rows(mk_rows(o75_rows()))

    def test_record_row_above_boundary_flagged(self):
        issues = S.ff_policy(self.L, 313, False, DEVIDA)
        self.assertTrue(any("IFF instruction stream" in i for i in issues),
                        issues)
        self.assertTrue(any("302" in i for i in issues),
                        "message must name the card's boundary")

    def test_row_303_itself_flagged(self):
        self.assertTrue(S.ff_policy(self.L, 303, False, DEVIDA))

    def test_stock_layout_still_accepts_high_rows(self):
        L = S.ff_layout_from_rows(mk_rows({250: 0x00080000}))
        self.assertEqual(S.ff_policy(L, 400, False, DEVIDA), [])

    def test_legacy_layout_without_ff_dec_end_uses_fallback(self):
        L = dict(self.L)
        del L["ff_dec_end"]
        self.assertTrue(any("IFF instruction stream" in i
                            for i in S.ff_policy(L, 313, False, DEVIDA)))


class RebrandPlanTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.mkdtemp(prefix="ffb-")
        self._mock = os.path.join(self._tmp, "mock.json")
        self._save = (S.CFG["mock"],)

    def tearDown(self):
        (S.CFG["mock"],) = self._save

    def _set_rows(self, occupied):
        with open(self._mock, "w") as f:
            json.dump({"rows": mk_rows(occupied)}, f)
        S.CFG["mock"] = self._mock

    def test_o75_card_refuses_plan_naming_decoder_window(self):
        # THE brick scenario: 222-302 full, canary 303, blanks at 313/314.
        self._set_rows(o75_rows())
        plan = S.rebrand_plan("80")
        self.assertIn("error", plan)
        self.assertIn("decoder window", plan["error"])
        self.assertIn("bricks", plan["error"])

    def test_stock_card_still_plans(self):
        self._set_rows({250: 0x00080000})
        plan = S.rebrand_plan("80")
        self.assertNotIn("error", plan)
        self.assertEqual([r["value"] for r in plan["records"]],
                         [DEVIDA, DEVIDB])
        for r in plan["records"]:
            self.assertLessEqual(r["row"], 487)

    def test_room_below_canary_still_plans(self):
        # boundary 302 but blanks below it: placement must stay <= 302
        occ = {r: filler(r) for r in range(222, 290)}
        occ[303] = CANARY
        self._set_rows(occ)
        plan = S.rebrand_plan("80")
        self.assertNotIn("error", plan)
        for r in plan["records"]:
            self.assertLessEqual(r["row"], 302)


class GuiMarkersTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(GUI_SRC) as f:
            cls.src = f.read()

    def test_gui_reads_the_boundary(self):
        self.assertIn("function ffDecEnd()", self.src)
        self.assertIn('name: "IFF"', self.src)
        self.assertIn("L.ff_dec_end", self.src)          # hint + allocator
        self.assertIn('cq.max = de', self.src)           # queue row clamp
        self.assertIn("burn = brick", self.src)          # FF map segment


if __name__ == "__main__":
    unittest.main(verbosity=2)
