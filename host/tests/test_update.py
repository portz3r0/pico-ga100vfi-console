#!/usr/bin/env python3
"""Self-update: /api/update/check + /api/update/apply.

Contract:
  a. check compares the deployed sha (.git_sha artifact wins) against
     the GitHub branch tip via ls-remote; equal -> up to date,
     different -> update_available, unreachable -> error (never a
     crash, never 'up to date' on a failed check);
  b. check caches 60 s; force=1 bypasses;
  c. apply refuses: non-git tree, running campaign, dirty tree WITHOUT
     the .git_sha deploy artifact (dev checkout protection); force
     overrides the dirty guard;
  d. apply happy path (fake git): fetch -> reset -> .git_sha rewritten
     -> journal event -> restart scheduled (execv stubbed);
  e. GUI markers: header pill, update button, polling JS.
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

REMOTE_SHA = "deadbeef1234567890" * 2 + "abcd"


class FakeGit:
    """Monkeypatch target for S.sh: canned outputs per git subcommand."""

    def __init__(self, ls_remote=None, dirty="", head="abc1234"):
        self.calls = []
        self.ls_remote = ls_remote
        self.dirty = dirty
        self.head = head

    def __call__(self, argv, timeout=15):
        self.calls.append(list(argv))
        sub = " ".join(argv)
        if "ls-remote" in sub:
            return self.ls_remote if self.ls_remote is not None \
                else f"{REMOTE_SHA}\trefs/heads/main"
        if "status --porcelain" in sub:
            return self.dirty
        if "rev-parse --short=7 HEAD" in sub:
            return self.head
        if "rev-parse --short=7 FETCH_HEAD" in sub:
            return "fff9999"
        if "fetch" in sub:
            return ""
        if "reset --hard" in sub:
            self.head = "fff9999"
            return ""
        return ""


class UpdateTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.mkdtemp(prefix="upd-")
        self._repo = os.path.join(self._tmp, "repo")
        self._host = os.path.join(self._repo, "host")
        os.makedirs(os.path.join(self._repo, ".git"))
        os.makedirs(self._host)
        self._save_code_root = S._code_root
        S._code_root = lambda: self._host
        self._save_upd = (S.UPDATE["ts"], S.UPDATE["res"],
                          S.CFG["update_url"],
                          S.CFG["update_branch"], S.GLITCH["running"],
                          S.CFG["state_dir"])
        S.UPDATE["ts"], S.UPDATE["res"] = 0.0, None
        S.CFG["update_branch"] = "main"
        S.GLITCH["running"] = False
        S.CFG["state_dir"] = os.path.join(self._tmp, "state")
        os.makedirs(S.CFG["state_dir"])
        # NEVER let a test fire the real restart: the Timer's execv would
        # replace this very test process mid-suite (observed: suite printed
        # OK, then the Timer re-exec'd python as the console and argparse
        # died on unittest's argv). Stub globally; happy path re-stubs.
        self.restarted = []
        real_timer = S.threading.Timer

        def fake_timer(delay, fn):
            self.restarted.append(delay)
            return type("T", (), {"start": lambda s: None})()
        self.addCleanup(setattr, S.threading, "Timer", real_timer)
        S.threading.Timer = fake_timer

    def tearDown(self):
        S._code_root = self._save_code_root
        (S.UPDATE["ts"], S.UPDATE["res"], S.CFG["update_url"],
         S.CFG["update_branch"], S.GLITCH["running"],
         S.CFG["state_dir"]) = self._save_upd

    def _artifact(self, sha):
        with open(os.path.join(self._host, ".git_sha"), "w") as f:
            f.write(sha + "\n")

    def _git(self, **kw):
        g = FakeGit(**kw)
        self.addCleanup(setattr, S, "sh", S.sh)
        S.sh = g
        return g

    # ---- check ----
    def test_check_update_available(self):
        self._artifact("abc1234")
        self._git()
        j = S.update_check_api()
        self.assertTrue(j["update_available"], j)
        self.assertEqual(j["current"], "abc1234")
        self.assertEqual(j["remote"], REMOTE_SHA[:12])

    def test_check_up_to_date(self):
        self._artifact(REMOTE_SHA[:12])
        self._git()
        j = S.update_check_api()
        self.assertFalse(j["update_available"], j)

    def test_check_unreachable_is_error_not_uptodate(self):
        self._artifact("abc1234")
        self._git(ls_remote="<<['git', 'ls-remote']: timeout>>")
        j = S.update_check_api()
        self.assertIn("error", j)
        self.assertNotIn("update_available", j)

    def test_check_cache_and_force(self):
        self._artifact("abc1234")
        g = self._git()
        S.update_check_api()
        S.update_check_api()
        n1 = len([c for c in g.calls if "ls-remote" in " ".join(c)])
        self.assertEqual(n1, 1, "second call must hit the cache")
        S.update_check_api(force=True)
        n2 = len([c for c in g.calls if "ls-remote" in " ".join(c)])
        self.assertEqual(n2, 2, "force must bypass the cache")

    # ---- apply guards ----
    def test_apply_refuses_non_git(self):
        os.rmdir(os.path.join(self._repo, ".git"))
        j = S.update_apply_api({})
        self.assertIn("not a git checkout", j["error"])

    def test_apply_refuses_running_campaign(self):
        self._artifact("abc1234")
        self._git()
        S.GLITCH["running"] = True
        j = S.update_apply_api({})
        self.assertIn("campaign running", j["error"])

    def test_apply_refuses_dirty_dev_checkout(self):
        # dirty AND no .git_sha artifact -> dev checkout, protect it
        self._git(dirty=" M host/ga100vfi/console/service.py")
        j = S.update_apply_api({})
        self.assertIn("dev", j["error"])
        j2 = S.update_apply_api({"force": True})   # force proceeds
        self.assertTrue(j2.get("ok"), j2)

    # ---- apply happy path ----
    def test_apply_happy(self):
        self._artifact("abc1234")
        g = self._git()
        # stub the restart: execv must NOT run in tests
        restarted = []
        real_timer = S.threading.Timer

        def fake_timer(delay, fn):
            restarted.append(delay)
            return type("T", (), {"start": lambda s: None})()
        self.addCleanup(setattr, S.threading, "Timer", real_timer)
        S.threading.Timer = fake_timer
        j = S.update_apply_api({})
        self.assertTrue(j.get("ok"), j)
        self.assertEqual(j["sha"], "fff9999")
        self.assertEqual(j["previous"], "abc1234")
        self.assertEqual(open(os.path.join(self._host, ".git_sha")
                              ).read().strip(), "fff9999")
        self.assertTrue(any("fetch" in " ".join(c) for c in g.calls))
        self.assertTrue(any("reset --hard FETCH_HEAD" in " ".join(c)
                            for c in g.calls))
        self.assertEqual(restarted, [1.5], "restart must be scheduled")
        with open(os.path.join(S.CFG["state_dir"], "burn_journal.jsonl")) as f:
            self.assertIn("console_update", f.read())

    def test_apply_fetch_failure_reports(self):
        self._artifact("abc1234")

        def git(argv, timeout=15):
            sub = " ".join(argv)
            if "rev-parse --short=7 FETCH_HEAD" in sub:
                return "<<fetch died>>"
            if "rev-parse --short=7 HEAD" in sub:
                return "abc1234"
            if "status --porcelain" in sub:
                return ""
            if "ls-remote" in sub:
                return f"{REMOTE_SHA}\trefs/heads/main"
            return "fatal: could not read"
        self.addCleanup(setattr, S, "sh", S.sh)
        S.sh = git
        j = S.update_apply_api({})
        self.assertIn("fetch failed", j["error"])


class GuiMarkersTest(unittest.TestCase):
    def test_markers(self):
        with open(GUI_SRC) as f:
            src = f.read()
        self.assertIn('id="upd-pill"', src)
        self.assertIn('id="upd-apply"', src)
        self.assertIn("/api/update/check", src)
        self.assertIn("/api/update/apply", src)
        self.assertIn("up to date", src)
        self.assertIn("location.reload()", src)


if __name__ == "__main__":
    unittest.main(verbosity=1)
