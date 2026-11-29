#!/usr/bin/env python3
"""Poison-flap handling in the campaign worker (2026-11-29 fix).

Evidence: on the HP bench, card sn-...9272 flapped FUSECTRL/DSOV to
0xBADFxxxx after glitch shots and recovered with NO power cycle. Our
worker aborted on the FIRST flap (ten campaigns dead today); the
poison-blind dalzy code kept firing on the same card minutes later and
hit Goldilocks at attempt 45. The worker must therefore treat a single
poisoned verdict as a transient flap and keep shooting, stopping only
on a streak of CONSECUTIVE poisons (a truly dead controller poisons
every read).

Plain stdlib — run directly or under pytest. No hardware, no pico.
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from ga100vfi.console import service                          # noqa: E402
import ga100vfi.glitch as G                                   # noqa: E402
import ga100vfi.bar0 as B                                     # noqa: E402
import ga100vfi.classify as C                                 # noqa: E402
S = service

TEST_BDF = "0000:03:00.0"


class FakeRep:
    writes_failed = 0


class FakeCard:
    last = None

    def __init__(self, port):
        self.attempts = 0
        FakeCard.last = self

    def cmd(self, c, t=0.0):
        return "fake-fw"

    def attempt(self, att):
        self.attempts += 1
        return FakeRep()

    def revert(self):
        pass

    def close(self):
        pass


class FakeBarCtx:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def rd32(self, off):
        return 0x170000A1          # alive, not 0xFFFFFFFF, not poisoned

    @property
    def mm(self):
        return None


def _poison():
    return C.Verdict(0, 0xFFFFFFFF, 0, 0, 0,
                     {"FUSECTRL_POISONED": 0xBADF010E}, {},
                     dsov_written=False)


def _under():
    # fpf_row must NOT be 0xFFFFFFFF (that is the unreadable-bus sentinel)
    return C.Verdict(1, 0x00010020, 1, 0xFFFFFFFF, 0x55, {}, {},
                     dsov_written=False)


def _gold():
    return C.Verdict(0, 0x00010020, 1, 0xFFFFFFFF, 0x55, {}, {},
                     dsov_written=False)


def _run(monkey, script, poison_stop=5, max_attempts=20):
    """Drive campaign_worker with classify() returning `script` in order."""
    monkey.setattr(S, "burn_window",
                   lambda rd, plm_cmd_bits=True:
                   (False, [{"name": "DSOV", "value": 1, "want": 0,
                             "ok": False}]))
    monkey.setattr(S, "CFG", {**S.CFG, "mock": False, "bdf": TEST_BDF})
    monkey.setattr(G, "Card", FakeCard)
    monkey.setattr(B, "Bar0", lambda bdf: FakeBarCtx())
    monkey.setattr(B, "restore", lambda bdf, wait_s=0, settle_s=0: True)
    monkey.setattr(S, "vrm_unlock", lambda card, retries=15: True)
    monkey.setattr(S, "_log_goldilocks", lambda *a, **k: None)
    seq = list(script)

    def fake_classify(bar, baseline=None, write=None):
        return seq.pop(0) if seq else _under()

    monkey.setattr(C, "classify", fake_classify)
    S.glitch_stop.clear()
    params = {"port": "/dev/null", "bdf": TEST_BDF,
              "max_attempts": max_attempts, "cooldown_s": 0,
              "poison_stop": poison_stop}
    S.campaign_worker(params, [])
    return S.GLITCH["stats"], list(S.GLITCH["log"])


def test_single_flap_does_not_kill_the_campaign(monkeypatch):
    """poison, under, poison, gold -> must REACH goldilocks (old code
    broke on the first poison and never got there)."""
    stats, log = _run(monkeypatch, [_poison(), _under(), _poison(), _gold()])
    assert stats["goldilocks"], log
    assert stats["poisoned"] == 2
    assert FakeCard.last.attempts == 4
    assert any("transient flap" in l for l in log), log


def test_consecutive_poison_streak_stops_the_boot(monkeypatch):
    """A truly dead controller poisons every read: stop after the streak."""
    stats, log = _run(monkeypatch, [_poison()] * 10, poison_stop=5,
                      max_attempts=20)
    assert not stats["goldilocks"]
    assert stats["poisoned"] == 5, "must stop exactly at the streak limit"
    assert FakeCard.last.attempts == 5
    assert any("truly dead" in l for l in log), log


def test_streak_resets_on_clean_verdict(monkeypatch):
    """p,p,u,p,p with poison_stop=3: without a reset the streak would hit
    3 at attempt 5 and stop; with the reset it must keep going to gold."""
    stats, log = _run(monkeypatch,
                      [_poison(), _poison(), _under(), _poison(), _poison(),
                       _gold()],
                      poison_stop=3)
    assert stats["goldilocks"], log
    assert FakeCard.last.attempts == 6


def test_poison_never_reaches_the_planner(monkeypatch):
    """Source-level: the poisoned branch continues before any
    planner.record call."""
    import inspect
    src = inspect.getsource(S.campaign_worker)
    poison_block = src.split('if outcome == "poisoned":')[1]
    first_branch = poison_block.split("poison_streak = 0")[0]
    assert "planner.record" not in first_branch


if __name__ == "__main__":
    import pytest
    sys.exit(pytest.main([__file__, "-q"]))
