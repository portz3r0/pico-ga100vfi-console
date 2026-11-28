#!/usr/bin/env python3
"""InfoROM flash API tests (offline; nvflash + card identity faked).

Cases:
  a. no confirm -> error, nothing touched;
  b. device-id mismatch WITHOUT patch_ids -> refusal naming the mismatch;
  c. mismatch WITH patch_ids -> patched copy flashed (byte 136 low byte +
     u16 @140 from the fake card), byte-identical readback -> ok;
  d. readback differs -> ok False even though nvflash exited 0;
  e. nvidia modules loaded -> refusal;
  f. backup api -> saved + sane.
"""
from __future__ import annotations

import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from ga100vfi.console import service as S                                  # noqa: E402

TMP = tempfile.mkdtemp(prefix="inforom-")
S.CFG["mock"] = False
S.CFG["state_dir"] = TMP
S.CFG["bdf"] = "0000:00:01.0"

# an image carrying the CMP identity (0x20C2 / 0x1585)
IFR = os.path.join(TMP, "cmp-identity.ifr")
blob = bytearray(b"\x55" * 1024)
blob[136:138] = (0x20C2).to_bytes(2, "little")
blob[140:142] = (0x1585).to_bytes(2, "little")
with open(IFR, "wb") as f:
    f.write(blob)

CARD = {"dev": 0x20B5, "sub": 0x1533}
state = {"card_ifr": bytes(blob), "flashed": None, "loaded": []}

S.CFG["rom_dir"] = TMP
S.nvidia_modules_loaded = lambda: state["loaded"]
S.driver_of = lambda bdf: None
S.nvflash_bin = lambda: "/bin/true"
S.nvflash_info = lambda: {"found": True, "path": "/bin/true", "version": "t"}
S.resolve_target = lambda bdf: (bdf or "0000:00:01.0", None)
S.card_serial = lambda bdf: ("SER1", "fake")
S._journal_path = lambda: os.path.join(TMP, "journal.jsonl")
S._card_ids = lambda bdf: (CARD["dev"], CARD["sub"])


def fake_nvflash(argv, timeout):
    if "--dry-run" in argv:
        state.setdefault("ecc", {})["dry"] = argv
        return "dry-run: backup + patch staged", 0
    if "--enable-ecc" in argv:
        state.setdefault("ecc", {})["apply"] = argv
        return "ECC object flashed", 0
    if "--saveinfo" in argv:
        with open(argv[argv.index("--saveinfo") + 1], "wb") as f:
            f.write(state["card_ifr"])
        return "saved", 0
    if "--flashinforom" in argv:
        p = argv[argv.index("--flashinforom") + 1]
        state["flashed"] = p
        with open(p, "rb") as f:
            state["card_ifr"] = f.read()      # card now holds the image
        return "InfoROM flashed", 0
    return "ok", 0


S._nvflash_run = fake_nvflash

# ---- a. no confirm -----------------------------------------------------------
r = S.inforom_flash_api({"file": IFR})
assert "error" in r and "confirm" in r["error"], r
assert state["flashed"] is None
print("a no-confirm refused: OK")

# ---- b. mismatch, no patch_ids -----------------------------------------------
r = S.inforom_flash_api({"file": IFR, "confirm": True})
assert "error" in r and "mismatch" in r["error"] and "0x20c2" in r["error"], r
assert state["flashed"] is None
print("b mismatch refused without patch_ids: OK")

# ---- c. mismatch + patch_ids -> patched copy, identical readback -------------
r = S.inforom_flash_api({"file": IFR, "confirm": True, "patch_ids": True})
assert r.get("ok") is True, r
assert r["verify"]["identical"] is True, r
assert state["flashed"].endswith("-0000000001-patched.ifr") or \
    "patched" in os.path.basename(state["flashed"]), state["flashed"]
with open(state["flashed"], "rb") as f:
    p = f.read()
assert p[136] == 0xB5 and p[137] == 0x20, (hex(p[136]), hex(p[137]))
assert int.from_bytes(p[140:142], "little") == 0x1533, hex(
    int.from_bytes(p[140:142], "little"))
assert p[138:140] == blob[138:140]      # nothing else touched
print("c patched copy flashed + byte-identical readback: OK")

# ---- d. readback differs ------------------------------------------------------
orig = fake_nvflash


def nvflash_lies(argv, timeout):
    if "--flashinforom" in argv:
        state["card_ifr"] = b"\xAA" * 1024   # card writes back garbage
        return "InfoROM flashed", 0
    return orig(argv, timeout)


S._nvflash_run = nvflash_lies
r = S.inforom_flash_api({"file": IFR, "confirm": True, "patch_ids": True})
assert r.get("ok") is False and r["verify"]["identical"] is False, r
print("d readback mismatch -> ok False despite rc 0: OK")
S._nvflash_run = orig

# ---- e. modules loaded ---------------------------------------------------------
state["loaded"] = ["nvidia"]
r = S.inforom_flash_api({"file": IFR, "confirm": True, "patch_ids": True})
assert "error" in r and "UNLOADED" in r["error"], r
state["loaded"] = []
print("e loaded modules refuse the flash: OK")

# ---- f. backup api --------------------------------------------------------------
r = S.inforom_backup_api({})
assert r.get("ok") is True and os.path.isfile(r["path"]), r
assert r["path"].endswith(".ifr") and r["path"].startswith(
    os.path.join(TMP, "inforom-backups"))
print("f backup saved + verified: OK")

# ---- g. list api shape -----------------------------------------------------------
r = S.inforom_list_api("0000:00:01.0")
assert r["card"]["device"] == "0x20b5" and r["card"]["subsystem"] == "0x1533", r["card"]
assert any(i["name"].endswith(".ifr") for i in r["ifrs"]), r["ifrs"]
assert r["backups"], r["backups"]
print("g list api exposes card ids + ifrs + backups: OK")

# ---- h. ECC: no confirm --------------------------------------------------------
S._patch_inforom_script = lambda: "/bin/true"
r = S.inforom_ecc_api({})
assert "error" in r and "confirm" in r["error"], r
print("h ecc no-confirm refused: OK")

# ---- i. ECC dry-run: only the dry-run step runs --------------------------------
r = S.inforom_ecc_api({"dry_run": True, "backup_dir": os.path.join(TMP, "bk")})
assert r.get("ok") is True and r.get("dry_run") is True, r
assert [s["step"] for s in r["steps"]] == ["dry-run"], r["steps"]
argv = state["ecc"]["dry"]
assert "--dry-run" in argv and "--enable-ecc" not in argv, argv
assert argv[argv.index("--backup-dir") + 1] == os.path.join(TMP, "bk"), argv
assert os.path.isdir(os.path.join(TMP, "bk"))
print("i ecc dry-run: only dry-run step, backup_dir honoured: OK")

# ---- j. ECC apply: dry-run THEN apply, backup_dir passed to both ---------------
r = S.inforom_ecc_api({"confirm": True, "backup_dir": os.path.join(TMP, "bk")})
assert r.get("ok") is True, r
assert [s["step"] for s in r["steps"]] == ["dry-run", "apply"], r["steps"]
a = state["ecc"]["apply"]
assert "--enable-ecc" in a and "--dry-run" not in a, a
assert a[a.index("--backup-dir") + 1] == os.path.join(TMP, "bk"), a
assert a[a.index("--nvflash") + 1] == "/bin/true", a
print("j ecc apply: dry-run gates apply, flags correct: OK")

# ---- k. ECC: failing dry-run blocks the apply ----------------------------------
def dry_fails(argv, timeout):
    if "--dry-run" in argv:
        return "no EEN slot", 3
    return fake_nvflash(argv, timeout)
S._nvflash_run = dry_fails
r = S.inforom_ecc_api({"confirm": True})
assert r.get("ok") is False and "dry-run failed" in r["error"], r
assert [s["step"] for s in r["steps"]] == ["dry-run"], r["steps"]
S._nvflash_run = orig
print("k failing dry-run blocks apply: OK")

# ---- l. ECC: loaded modules refuse ---------------------------------------------
state["loaded"] = ["nvidia"]
r = S.inforom_ecc_api({"dry_run": True})
assert "error" in r and "UNLOADED" in r["error"], r
state["loaded"] = []
print("l ecc refuses with modules loaded: OK")

print("\nALL INFOROM TESTS PASSED")
