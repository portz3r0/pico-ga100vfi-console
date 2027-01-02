#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Inspect/program GA100 CMP 170HX FF, native columns and P2P IFF retargeting.

See ga100_ff.md for the hardware prerequisites and remaining mapping limits.
Only the exact interactive answer PROCEED permits programming. No auto-confirm.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import mmap
import os
from pathlib import Path
import re
import signal
import struct
import sys
import time
import uuid

try:
    from ..barwindow import check_open
except ImportError:                 # run as a single file
    def check_open():
        pass


class Refusal(RuntimeError):
    """Evidence, mapping, or controller state is insufficient to continue."""


CTRL, ADDR, RDATA, WDATA = 0x820000, 0x820004, 0x820008, 0x82000C
EN, IFF, DEBUG, SWIFF = 0x820040, 0x820050, 0x820060, 0x820088
DSOV, SBFE, WDATA_SECURE = 0x820084, 0x821108, 0x82048C
CRC, PROGRAM_EN, PROGRAM_DIS = 0x820070, 0x820078, 0x82007C
CTRL_PLM, OPT_PLM, WDATA_PLM = 0x8200F8, 0x8200FC, 0x8200F4
GPIO19, GPIO_TRIGGER = 0xD65C, 0xD604
FF_START, ROW_COUNT = 222, 512
# User-confirmed working Gen3 mapping: chain 2, offset 39, payload bit 9.
GEN3_BIT = 9
CMP_DEVICE, A100_DEVICE = 0x20C2, 0x20B5
FEATURES = ("sms", "vram", "nvlink", "pcie", "devid", "sm_speed",
            "mig", "nvdec", "nvjpg", "ofa", "ecc", "opengl", "vgx", "p2p",
            "ss_override")
FEATURE_NAMES = {"sms": "SMs", "vram": "VRAM partitions", "nvlink": "NVLink",
                 "pcie": "PCIe speed", "devid": "DEVID (A100 PCIe 80GB identity)",
                 "sm_speed": "SM instruction speed (native FF + FP64 column)",
                 "mig": "MIG system pipes", "nvdec": "NVDEC video decoding",
                 "nvjpg": "NVJPG JPEG decoding", "ofa": "OFA optical flow",
                 "ecc": "Native ECC + row remapping + poison (column fuses)",
                 "opengl": "OpenGL (native column)", "vgx": "VGX/vGPU (native column)",
                 "p2p": "P2P privileges (retarget existing trap-13 IFF)",
                 # task 182 (177 §1): display label verbatim.
                 "ss_override": "Compute override (permanent)"}
DP, OPENGL, VGX = 0x820224, 0x820200, 0x820510
SPEED_REGISTERS = {"speed_ffma": 0x82059C, "speed_fmla16": 0x8207D4,
                   "speed_fmla32": 0x8207D8,
                   **{f"speed_imla{i}": 0x8207DC + i * 4 for i in range(5)}}
P2P_PLM, TRAP13_ACTION = 0x13AFFC, 0x122634
P2P_HEADER, TRAP13_HEADER = (P2P_PLM << 4) | 0x3D, (TRAP13_ACTION << 4) | 0x3D
TRAP13_DATA = 8  # FORCE_ERROR_RETURN. Retarget ACTION so its reset value stays zero.
ECC_EN, SM_TTU_EN, ROW_REMAPPER_EN = 0x820228, 0x820168, 0x82102C
# Post-ECO GA100 uses inverted SM_TTU as global poison-disable. These are
# ordinary option shadows, unlike SS0/SS1. Cold-boot acceptance is unverified.
ECC_IFF_TARGETS = {ECC_EN: (1, 1), SM_TTU_EN: (0, 1)}
# Retain the decoder and historical image checks, but stop consuming OTP for
# the recipe that failed the user's verified 2026-11-15 c2 cold-boot trial.
ECC_IFF_RETIRED_REASON = (
    "ECC shadow recipe retired: the verified c2 cold-boot trial left ECC and poison disabled. "
    "Additional ECC IFF programming is disabled; use the separate native column option.")
# task 182 (177 §1, values GPU2-verified — 180 §1): the SS0/SS1
# boot-instruction tuple, the PERMANENT compute override. The four words
# are byte-identical on every burned dump reachable (five serials, zero
# variance); the SS1 write value is the single constant 0x00000008 (the
# ALLSPARK :482-483 parentheticals are stock READOUTS the override
# replaces, not per-die targets — 180 §1). Decode (decode_iff):
# 0x082381FD = WRITE_DW to 0x0082381C (FEAT_OVR_SM_SPD SS0) data
# 0x88888888; 0x0823823D = WRITE_DW to 0x00823820 (SS1) data 0x00000008.
# make_plan's encoder ((addr>>2)<<6)|0x3D reproduces both headers
# byte-for-byte — no new placement math; the append lands at
# snapshot.end - 2*N (rows 484-487 on a virgin card with end 488).
SS0_ADDR, SS1_ADDR = 0x82381C, 0x823820
SS0_VALUE, SS1_VALUE = 0x88888888, 0x00000008
SS01_ROWS = {484: 0x082381FD, 485: 0x88888888,
             486: 0x0823823D, 487: 0x00000008}
# task 182: the value-equality replay hook (make_plan's IFF_FEATURE_TARGETS
# loop) — after planning, the new stream must leave SS0/SS1 at the
# verified values (belt-and-braces on top of word equality, 177 §1).
IFF_FEATURE_TARGETS = {"ss_override": {SS0_ADDR: (SS0_VALUE, 0xFFFFFFFF),
                                       SS1_ADDR: (SS1_VALUE, 0xFFFFFFFF)}}
IFF_COUNTS = {0: 1, 0x1C: 3, 0x1D: 2, 0x1E: 1, 0x1F: 1}


@dataclass(frozen=True)
class ColumnField:
    name: str
    register_key: str
    address: int
    row: int  # primary; redundant copy is row + 1
    data_bit: int
    undo_bit: int | None
    target: int
    burn_bit: int


# Exact GA100 dev_fuse.h aliases for the ECC bundle and other native options.
# ECC's undo bit and legacy GLOBAL_POISON_DIS are deliberately absent.
COLUMN_FIELDS = (
    ColumnField("OPT_ECC_EN", "ecc_enable", ECC_EN, 6, 28, 29, 1, 28),
    ColumnField("OPT_ROW_REMAPPER_EN", "row_remapper", ROW_REMAPPER_EN, 48, 5, None, 1, 5),
    ColumnField("OPT_SM_TTU_EN_CONTROL", "sm_ttu", SM_TTU_EN, 2, 20, 21, 0, 21),
)
DP_COLUMN = ColumnField("OPT_SM_SPEED_SELECT_DP_CONTROL", "speed_dp", DP, 6, 26, 27, 0, 27)
OPENGL_COLUMN = ColumnField("OPT_OPENGL_EN", "opengl_enable", OPENGL, 6, 18, 19, 1, 18)
VGX_COLUMN = ColumnField("OPT_VGX_EN", "vgx_enable", VGX, 22, 19, 20, 1, 19)
COLUMN_FEATURES = {"ecc": COLUMN_FIELDS, "sm_speed": (DP_COLUMN,),
                   "opengl": (OPENGL_COLUMN,), "vgx": (VGX_COLUMN,)}
ALL_COLUMN_FIELDS = (*COLUMN_FIELDS, DP_COLUMN, OPENGL_COLUMN, VGX_COLUMN)
COLUMN_ALLOWLIST = {(s.row + copy, s.burn_bit): s.name
                    for s in ALL_COLUMN_FIELDS for copy in (0, 1)}
# task-161: PLAIN display names for the column fields. Inventory notes render
# VERBATIM from the payload (p46 A4 verbatim contract; notesHtml unwrapped),
# so a note may not carry the raw OPT_* register name (OLD150 OPT_ rule).
# Wording mirrors gui.py's PLAIN150 OPT_ map / 151-blessed copy; .get() falls
# back to the raw name for any future field until a plain name is added here.
COLUMN_PLAIN = {
    "OPT_ECC_EN": "the error-correction switch",
    "OPT_ROW_REMAPPER_EN": "the bad-row repair switch",
    "OPT_SM_TTU_EN_CONTROL": "the SM_TTU control",
    "OPT_SM_SPEED_SELECT_DP_CONTROL": "the double-precision speed-control switch",
    "OPT_OPENGL_EN": "the OpenGL switch",
    "OPT_VGX_EN": "the VGX/vGPU switch",
}


def column_specs(features):
    return tuple(s for name in features for s in COLUMN_FEATURES.get(name, ()))


# A burn can stop after any record, so parts are released before the group
# that contains them, and the A100 ID comes last.
BURN_ORDER_CHAIN1 = (11, 12, 13, 14, 15, 16, 17, 24, 25, 26, 27, 28, 8, 5, 6, 7, 20, 21, 19)
DEVID_BLOCKS = (37, 38)


def burn_rank(chain, block):
    if chain == 1 and block in BURN_ORDER_CHAIN1:
        return (0, BURN_ORDER_CHAIN1.index(block), 0)
    if chain == 2 and block in DEVID_BLOCKS:
        return (2, chain, block)
    return (1, chain, block)


def burn_order_error(words):
    seen_gpc = seen_fbp = seen_id = False
    for word in words:
        chain = word & 31
        block = (word >> 6) & 1023
        if chain == 1 and block in (11, 12, 13, 14, 15, 16, 17, 24, 25, 26, 27, 28) and seen_gpc:
            return "burn order: a core group would be switched on before its cores are ready"
        if chain == 1 and block in (8, 5, 6, 7, 20, 21) and seen_fbp:
            return "burn order: a memory partition would be switched on before its parts are ready"
        if chain == 2 and block in DEVID_BLOCKS:
            seen_id = True
        elif seen_id:
            return "burn order: the A100 ID must be the last fuse record"
        if chain == 1 and block == 8:
            seen_gpc = True
        if chain == 1 and block == 19:
            seen_fbp = True
    return None


@dataclass(frozen=True)
class FuseField:
    name: str
    chain: int
    start: int
    width: int
    register: int
    # (primary row, low bit, width), low-order slices first; redundant row is +1.
    defect_slices: tuple[tuple[int, int, int], ...] = ()
    defect_register: int | None = None


FIELDS = {
    "fbio": FuseField("fbio", 1, 83, 24, 0x82036C, ((28, 20, 12), (30, 0, 12)), 0x8205D4),
    "fbpa": FuseField("fbpa", 1, 107, 24, 0x820368, ((26, 28, 4), (28, 0, 20)), 0x8205D0),
    "gpc": FuseField("gpc", 1, 131, 8, 0x820350, ((26, 0, 8),), 0x8205C4),
    # Reconstructed TOP_FS layout; see ga100_media_ff_mapping_evidence.json.
    # Exact live OPT agreement is required, including these inferred fields.
    "nvdec": FuseField("nvdec", 1, 139, 5, 0x820378, ((30, 15, 5),), 0x8205E0),
    "nvjpg": FuseField("nvjpg", 1, 146, 1, 0x820370, ((24, 31, 1),), 0x8205BC),
    "pes": FuseField("pes", 1, 251, 24, 0x820690, ((34, 20, 12), (36, 0, 12)), 0x820698),
    "fbp": FuseField("fbp", 1, 307, 12, 0x820364, ((26, 16, 12),), 0x8205CC),
    "rop": FuseField("rop", 1, 319, 24, 0x8202C4, ((30, 22, 10), (32, 0, 14)), 0x8205E8),
    "nvlink": FuseField("nvlink", 1, 368, 3, 0x820684, ((34, 17, 3),), 0x82068C),
    "ofa": FuseField("ofa", 1, 371, 1, 0x8202D8, ((16, 11, 1),), 0x8202F0),
    "sys_pipe": FuseField("sys_pipe", 1, 372, 8, 0x8203A4, ((18, 11, 8),), 0x8203AC),
    "gen4": FuseField("gen4", 2, 47 * 16 + 3, 1, 0),
    "boot_gen23": FuseField("boot_gen23", 2, 49 * 16 + 6, 1, 0x82057C),
    "boot_gen3": FuseField("boot_gen3", 2, 49 * 16 + 7, 1, 0x820580),
    "devida": FuseField("devida", 2, 593, 16, 0x8204D8),
    "devidb": FuseField("devidb", 2, 609, 16, 0x82056C),
    "speed_select": FuseField("speed_select", 2, 1248, 24, 0),
}
for _i, (_row, _lo, _reg) in enumerate((
    (26, 8, 0x8205C8), (22, 3, 0x820508), (22, 11, 0x82050C),
    (22, 21, 0x820514), (24, 3, 0x820564), (24, 21, 0x8205AC),
    (46, 9, 0x820B84), (46, 1, 0x820B80),
)):
    FIELDS[f"tpc{_i}"] = FuseField(f"tpc{_i}", 1, 187 + 8 * _i, 8,
                                   0x820760 + 4 * _i, ((_row, _lo, 8),), _reg)
    # RECONFIG is distinct from DISABLE/DEFECTIVE. GPC6/7 readouts are
    # noncontiguous and reversed; chain fields still follow physical GPC order.
    _reconfig_reg = 0x820788 + 4 * _i if _i < 6 else (0x820B94 if _i == 6 else 0x820B90)
    FIELDS[f"reconfig{_i}"] = FuseField(f"reconfig{_i}", 1, 392 + 8 * _i, 8,
                                        _reconfig_reg)

# Read-only neighbors that constrain the reconstructed media layout. They are
# never unlock targets; an unexpected OPT value refuses this layout/state.
LAYOUT_GUARDS = (
    FuseField("layout_nvenc", 1, 144, 2, 0x820414),
    FuseField("layout_sec", 1, 147, 1, 0x8204FC),
    FuseField("layout_pcie_lanes", 1, 148, 2, 0x820394),
    FuseField("layout_gc6", 1, 150, 1, 0x820568),
    FuseField("layout_spare_fs", 1, 151, 32, 0x820398),
    FuseField("layout_fb_config", 1, 183, 4, 0x820328),
    FuseField("layout_perlink", 1, 380, 12, 0x8207F0),
)
READ_FIELDS = (*FIELDS.values(), *LAYOUT_GUARDS)

REGISTERS = {"iff": IFF, "dsov": DSOV, "crc": CRC, "sbfe": SBFE,
             "en": EN, "program_en": PROGRAM_EN, "program_dis": PROGRAM_DIS,
             "ctrl_plm": CTRL_PLM, "opt_plm": OPT_PLM, "wdata_plm": WDATA_PLM,
             "ring": 0x120060, "nvlink_cp": 0x820688,
             "pcie_magic_d": 0x820520, "gen3": 0x820250,
             "lane_disable": 0x820394, "lane_defective": 0x8205E4,
             "ecc_enable": ECC_EN, "sm_ttu": SM_TTU_EN, "subrevision": 0x82033C,
             "row_remapper": ROW_REMAPPER_EN}
CP_REGISTERS = {"sys_pipe": 0x8203A8, "nvdec": 0x820458,
                "nvjpg": 0x820488, "ofa": 0x8202EC}
REGISTERS.update({name + "_cp": addr for name, addr in CP_REGISTERS.items()})
REGISTERS.update(SPEED_REGISTERS)
REGISTERS.update({s.register_key: s.address for s in ALL_COLUMN_FIELDS})
for _f in READ_FIELDS:
    if _f.register:
        REGISTERS[_f.name] = _f.register
    if _f.defect_register:
        REGISTERS[_f.name + "_defective"] = _f.defect_register
for _i in range(8):
    REGISTERS[f"tpc_extend{_i}"] = 0x822800 + 4 * _i


def require(condition, message):
    if not condition:
        raise Refusal(message)


def word(value):
    require(type(value) is int and 0 <= value <= 0xFFFFFFFF, "Invalid 32-bit word")
    return value


def mask(width):
    return (1 << width) - 1


def bits(value):
    return ",".join(str(i) for i in range(value.bit_length()) if value >> i & 1) or "none"


def digest_rows(rows):
    return hashlib.sha256(struct.pack("<512I", *rows)).hexdigest()


def decode(rows, end):
    blocks = {}
    for row in range(FF_START, end):
        value = rows[row]
        if value == 0xFFFFFFFF:  # fully invalidated row, not an IFF boundary
            continue
        require(not value & 32, f"Unexpected IFF record in FF region at row {row}")
        chain = value & 31
        if chain in (0, 31):
            continue
        blocks[chain, (value >> 6) & 1023] = value >> 16
    return blocks


@dataclass(frozen=True)
class IffCommand:
    row: int
    opcode: int
    words: tuple[int, ...]
    address: int | None = None


def iff_boundary(rows):
    return next((i for i in range(FF_START, len(rows))
                 if rows[i] != 0xFFFFFFFF and rows[i] & 32), len(rows))


def decode_iff(rows, start):
    """Consume operands as data, never mistake them for independent commands."""
    result = []
    row = start
    while row < len(rows):
        opcode = rows[row] & 31
        require(opcode in IFF_COUNTS, f"Unknown IFF opcode at row {row}: {opcode:#x}")
        count = IFF_COUNTS[opcode]
        require(row + count <= len(rows), f"Truncated IFF command at row {row}")
        address = (((rows[row] >> 6) & 0x3FFFFF) << 2
                   if opcode in (0x1C, 0x1D) else None)
        result.append(IffCommand(row, opcode, tuple(rows[row:row + count]), address))
        row += count
    return result


def iff_register_state(commands, targets, initial=None):
    """Known bits after the entire IFF stream, independent of runtime readouts.

    WRITE replaces the state; MODIFY propagates known bits through AND/OR.
    All callers target NV_FUSE; GA100 SET_FIELD spaces do not include it.
    """
    state = {a: (0, 0) for a in targets}
    if initial:
        state.update({a: (0xFFFFFFFF, v) for a, v in initial.items()})
    for cmd in commands:
        if cmd.address not in state:
            continue
        if cmd.opcode == 0x1D:
            state[cmd.address] = 0xFFFFFFFF, cmd.words[1]
        elif cmd.opcode == 0x1C:
            known, value = state[cmd.address]
            and_mask, or_mask = cmd.words[1:]
            state[cmd.address] = (((known & and_mask) | (~and_mask & 0xFFFFFFFF) | or_mask),
                                  (value & and_mask) | or_mask)
    return state


def iff_register_matches(state, address, target, relevant):
    known, value = state[address]
    return (known & relevant) == relevant and ((value ^ target) & relevant) == 0


def physical_subrevision(rows):
    return ((((rows[16] | rows[17]) >> 31) & 1) |
            (((rows[18] | rows[19]) & 7) << 1))


def legacy_ecc_feature(snapshot):
    state = iff_register_state(snapshot.iff_commands, ECC_IFF_TARGETS)
    missing = {a: value for a, (value, relevant) in ECC_IFF_TARGETS.items()
               if not iff_register_matches(state, a, value, relevant)}
    proposed = iff_register_state(snapshot.iff_commands, ECC_IFF_TARGETS, missing)
    names = {ECC_EN: "OPT_ECC_EN", SM_TTU_EN: "OPT_SM_TTU_EN"}
    conflicts = [names[a] for a, (value, relevant) in ECC_IFF_TARGETS.items()
                 if not iff_register_matches(proposed, a, value, relevant)]
    subrevision = snapshot.registers.get("subrevision")
    blocked = ""
    if (type(subrevision) is not int or not 0 <= subrevision <= 15 or
            any(snapshot.registers.get(k) not in (0, 1) for k in ("ecc_enable", "sm_ttu"))):
        blocked = "Missing or invalid ECC/subrevision option readouts; take a fresh capture."
    elif subrevision != physical_subrevision(snapshot.rows):
        blocked = "Physical/live subrevision mismatch; refusing the post-ECO poison mapping."
    elif subrevision < 1:
        blocked = "ECC+poison option requires post-ECO GA100 (subrevision >= 1); pre-ECO routing is unsupported."
    elif conflicts:
        blocked = "Later existing IFF defeats the proposed ECC default for " + ", ".join(conflicts)
    elif missing and ECC_IFF_RETIRED_REASON:
        blocked = ECC_IFF_RETIRED_REASON
    feature = Feature(
        "ecc", {},
        "; ".join(f"{names[a]}={value}: " +
                  ("IFF already recorded" if a not in missing else "needs IFF write")
                  for a, (value, _) in ECC_IFF_TARGETS.items()),
        "No floorsweep, physical defect, permission or InfoROM fields changed",
        blocked=blocked,
        notes=[f"Needs {2 * len(missing)} pool rows for {len(missing)} WRITE_DW commands.",
               "RETIRED: ordinary option-shadow IFF writes did not enable ECC in the verified cold-boot trial.",
               "Known c2 cold-boot trial: IFF completed without errors, but ECC_EN stayed 0 and SM_TTU_EN stayed 1.",
               "Production retention, all 18 effective ECC fields, native initialization and containment require verification.",
               "Requires compatible A100 firmware and saved EEN enabled; preserves normal saved ECC policy.",
               "OPT_SM_TTU_EN=0 enables post-ECO poison; no direct HBM/cache controls or scrub triggers are added.",
               "Detection uses physical IFF command effects, including pending prefixes, not live software settings.",
               f"Current OPT readouts: ECC_EN={snapshot.registers.get('ecc_enable', 'unknown')}; "
               f"SM_TTU_EN={snapshot.registers.get('sm_ttu', 'unknown')}; subrevision={subrevision}."],
        iff_targets=missing)
    if (not missing and snapshot.end == snapshot.live_iff_start and
            (snapshot.registers.get("ecc_enable"), snapshot.registers.get("sm_ttu")) != (1, 0)):
        feature.notes.append("IFF targets are recorded and included by the live pointer, but current OPT "
                             "readouts do not match. Diagnose replay/retention; duplicate records are skipped.")
    if snapshot.registers.get("_offline_ecc_unknown"):
        feature.notes.append("Legacy offline archive lacks ECC/subrevision readouts; preview infers "
                             "missing values from regular fuse data/undo aliases. Fresh live capture "
                             "is required for programming.")
    return feature


def ss_override_feature(snapshot):
    """task 182 (177 §1): the SS0/SS1 boot-instruction tuple — the
    PERMANENT compute override, proposed as iff_targets so make_plan
    appends the two WRITE_DW pairs at snapshot.end - 4..end - 1 (rows
    484-487 on a virgin card with the factory end 488). Detection
    mirrors the legacy-ECC path above: iff_register_state over the
    card's OWN IFF stream decides missing vs already-burned (a burned
    card empties iff_targets — the records are existing boot
    instructions; there is no 1->0). A foreign word in a macro slot, a
    half-present tuple, or a boundary that is not the verified 4-row
    window is BLOCKED — fail-closed, never auto-repaired (177 §1)."""
    rows = snapshot.rows
    targets = IFF_FEATURE_TARGETS["ss_override"]
    state = iff_register_state(snapshot.iff_commands, targets)
    missing = {a: value for a, (value, relevant) in targets.items()
               if not iff_register_matches(state, a, value, relevant)}
    blocked = ""
    # foreign-word check FIRST: the most specific refusal (and the one
    # the OCCUPIED fixture must surface — /macro slot 486/).
    for row in sorted(SS01_ROWS):
        cur = rows[row]
        if cur != 0 and cur != SS01_ROWS[row]:
            blocked = (f"macro slot {row} holds a foreign word — only the "
                       "GPU2-verified SS0/SS1 tuple may occupy the macro "
                       "slots; manual diagnosis required, no auto-repair")
            break
    if not blocked:
        # half-tuple: one macro pair's rows carry a word while the other
        # pair is blank — the boundary situation the verified append
        # cannot serve (177 §1 half-present rule).
        occupied = [any(rows[r] != 0 for r in (484, 485)),
                    any(rows[r] != 0 for r in (486, 487))]
        if sum(occupied) == 1:
            blocked = ("SS0/SS1 stream is half-present; appending under a "
                       "moved boundary would need a new command slot "
                       "outside the macro slots — manual diagnosis required")
        elif missing and snapshot.end != 488:
            # some other bit5 stream start exists with the tuple missing:
            # the append slots are not the verified 4-row window (this is
            # how a bench-shape card with a moved boundary blocks by
            # design — 185 HIT-C's p4-mock case).
            blocked = ("the card's IFF boundary is row " + str(snapshot.end) +
                       ", not the verified 4-row window (rows 484-487) — "
                       "the SS0/SS1 append slots are not this card's; "
                       "manual diagnosis required")
    burned = not missing
    feature = Feature(
        "ss_override", {},
        ("Boot-instruction records already burned (SS0/SS1) — the speed "
         "override is permanent; nothing left to propose" if burned else
         "Permanent compute override: the two GPU2-verified "
         "boot-instruction writes (SS0/SS1) that keep full speed after a "
         "restart"),
        "No floorsweep or column bits changed",
        blocked=blocked,
        notes=[
            # 180 HIT-3 verbatim (185 CORRECTED WRITER TEXT): the
            # verified-count line — never quote the brick card
            # 1000000000006 inside a verified-count line.
            "burned on four bench cards (burn journal); OTP readback "
            "verified on three post-burn dumps (\u20261000000000001, "
            "\u20261000000000002, \u20261000000000003); one further "
            "archived card carries the identical four words; one burned "
            "card (\u20261000000000007) is journal-only.",
            # 177 §4 first caveat, honest: never claim A100 compute
            # verified (169: the post dumps are driver_bound=false).
            "A100-VBIOS compute after these burns is NOT verified "
            "cold-boot with a live driver (the post-burn dumps are "
            "driver_bound=false — behavior UNKNOWN); this is a verified "
            "burn, not a verified cold boot.",
            # 177 §4 second caveat: the tuple's provenance.
            "The tuple is NOT in the ALLSPARK Part-4 record stream; it "
            "is the Part-6 FEAT_OVR pair landed as boot instructions. "
            "Source says 'verified burn', which is exactly what it is.",
            # 177 §4 third caveat: the FEAT_OVR neighbours stay out.
            # (The sheet's NEVER line names FEAT_OVR_QUADRO 0x823808 +
            # FUSE_QUADRO_WR_SEC per 185; FUSE_QUADRO_WR_SEC is read
            # nowhere and gated never — 180 §2.)
            "Never bundle FEAT_OVR_QUADRO 0x823808 nor the FEAT_OVR_PLM "
            "word; both stay outside the allowlist by construction.",
            # 177 §3: the tuple burns as one campaign tail, IFF last.
            "Burns as one campaign tail: the four records queue in tuple "
            "order (484-487) and burn after the FF records — IFF last, "
            "like the GPU2 journals show.",
        ],
        iff_targets=missing)
    if burned:
        feature.notes.append(
            "The records are existing boot instructions — left untouched; "
            "nothing is re-proposed (there is no 1->0).")
    else:
        feature.notes.append(
            f"Needs {2 * len(missing)} pool rows for {len(missing)} "
            "WRITE_DW commands.")
    return feature


def column_value(rows, spec):
    combined = rows[spec.row] | rows[spec.row + 1]
    data = (combined >> spec.data_bit) & 1
    return data if spec.undo_bit is None else data & ~((combined >> spec.undo_bit) & 1)


def column_feature(snapshot, name, fields):
    """Physical copies determine completion, never volatile option/IFF writes.

    task-172 (173 HIT-2): per-field un-burnability is GRANULAR. Only the
    three field-level findings (primary/redundant mismatch, undo already
    set, burn bit already set) move to `column_refused` — the field cannot
    burn while its siblings still can. Card-wide states (the subrevision
    guards, a missing readout, an IFF conflict, a physical/live mismatch)
    stay bundle-level `problems`: the whole feature fails closed.

    The row remapper is also refused when the ECC undo bit is set (rows 6/7
    bit 29: the fuses keep ECC off) or ECC is not on. It cannot be undone and
    was reported to break driver-forced ECC on such a card."""
    pending, notes, problems, summaries, refused = [], [], [], [], []
    if name == "ecc":
        subrevision = snapshot.registers.get("subrevision")
        if type(subrevision) is not int or not 0 <= subrevision <= 15:
            problems.append("Missing or invalid ECC/subrevision readout")
        elif subrevision != physical_subrevision(snapshot.rows):
            problems.append("Physical/live subrevision mismatch")
        elif subrevision < 1:
            problems.append("Native poison requires post-ECO GA100 (subrevision >= 1)")
    desired = {s.address: (s.target, 1) for s in fields}
    # Existing failed shadow writes matching these targets are harmless to the
    # plan. A conflicting stream is not assumed to remain ineffective forever.
    state = iff_register_state(snapshot.iff_commands, desired,
                               {s.address: s.target for s in fields})
    for spec in fields:
        live = snapshot.registers.get(spec.register_key)
        if type(live) is not int or live not in (0, 1):
            problems.append(f"Missing or invalid column option readout: {spec.register_key}")
        physical = column_value(snapshot.rows, spec)
        relevant = (1 << spec.data_bit) | (0 if spec.undo_bit is None else 1 << spec.undo_bit)
        copies = [snapshot.rows[spec.row + c] & relevant for c in (0, 1)]
        if copies[0] != copies[1]:
            # task-172: field-level refusal (173 HIT-2) — un-burnable,
            # siblings unaffected; the sheet already renders this row's
            # mismatch segment, so NO extra summary segment here.
            refused.append((spec.name, "primary/redundant mismatch — "
                                       "possible partial burn, no retry"))
            summaries.append(f"{spec.name}: mismatched copies")
            notes.append(f"{COLUMN_PLAIN.get(spec.name, spec.name)}: not "
                         "burnable — the primary and redundant copies "
                         "disagree, no retry.")
            continue
        if not iff_register_matches(state, spec.address, spec.target, 1):
            problems.append(f"Existing IFF conflicts with native target for {spec.name}")
        if physical == spec.target:
            summaries.append(f"{spec.name}: already at native target (skipped)")
            if live != physical:
                # task-161: plain field name (COLUMN_PLAIN) — notes render
                # verbatim, so the raw OPT_* name must not surface here.
                notes.append(f"{COLUMN_PLAIN.get(spec.name, spec.name)}: physical target "
                             "is present but live option differs; "
                             "power-cycle/replay must be checked, never reburn these copies.")
            continue
        if live != physical:
            problems.append(f"Physical/live mismatch for {spec.name}")
        if spec.target == 1 and spec.undo_bit is not None and copies[0] & (1 << spec.undo_bit):
            refused.append((spec.name, "undo is already set, ordinary "
                                       "writes cannot enable it"))
            summaries.append(f"{spec.name}: refused — undo is already set, "
                             "ordinary writes cannot enable it")
            # task-171: plain field name (COLUMN_PLAIN) — notes render
            # verbatim, so the raw OPT_* name must not surface here.
            notes.append(f"{COLUMN_PLAIN.get(spec.name, spec.name)}: not "
                         "burnable — its undo is already set, ordinary "
                         "writes cannot enable it.")
            continue
        for copy in (0, 1):
            row = spec.row + copy
            before = snapshot.rows[row]
            if before & (1 << spec.burn_bit):
                # 173 HIT-2: the copies agree on the relevant mask, so this
                # refusal describes the FIELD — append it once, not per copy.
                if copy == 0:
                    refused.append((spec.name, "already written without the "
                                               "requested effect, no retry"))
                    summaries.append(f"{spec.name}: refused — already "
                                     "written without the requested "
                                     "effect, no retry")
                    notes.append(f"{COLUMN_PLAIN.get(spec.name, spec.name)}: "
                                 "not burnable — already written without "
                                 "the requested effect, no retry.")
                continue
            pending.append(ColumnRecord(row, spec.burn_bit, before,
                                        before | (1 << spec.burn_bit), spec.name))
        summaries.append(f"{spec.name}: {physical} -> {spec.target}, two copies")
    if name == "ecc" and any(r.name == "OPT_ROW_REMAPPER_EN" for r in pending):
        locked = bool(snapshot.rows[6] & (1 << 29)) or bool(snapshot.rows[7] & (1 << 29))
        ecc_ready = (bool(snapshot.rows[6] & (1 << 28)) and bool(snapshot.rows[7] & (1 << 28))) or any(r.name == "OPT_ECC_EN" for r in pending)
        if locked:
            why = ("error correction is permanently switched off in this card's fuses, "
                   "and burning this could stop drivers from forcing it on")
        elif not ecc_ready:
            why = "error correction has to be on first"
        if locked or not ecc_ready:
            pending = [r for r in pending if r.name != "OPT_ROW_REMAPPER_EN"]
            refused.append(("OPT_ROW_REMAPPER_EN", why))
            summaries = [s for s in summaries if not s.startswith("OPT_ROW_REMAPPER_EN: ")]
            summaries.append(f"OPT_ROW_REMAPPER_EN: refused — {why}")
            notes.append(f"{COLUMN_PLAIN['OPT_ROW_REMAPPER_EN']}: not burnable — {why}.")
    if name == "ecc":
        # task-172 (173 HIT-5): the note claiming all three switches are
        # set may only print when ECC_EN itself burns or is already at
        # target; when the planner refused it, the honest note says so.
        # (Plain words only — notes render verbatim, OLD150 OPT_ rule.)
        ecc_refused = any(n == "OPT_ECC_EN" for n, _ in refused)
        remap_refused = any(n == "OPT_ROW_REMAPPER_EN" for n, _ in refused)
        notes.extend([
            "Normal one-time memory columns: no record slots are used, and no old-style bad-row or error-correction-undo records are written.",
            # task-161: 152 HIT-5..7 restores — 151-blessed PLAIN150 wording,
            # byte for byte (notes render verbatim from here on).
            ("Error correction cannot be changed on this card, so bad-row repair stays off; the newer (post-ECO) bad-row marking scheme spends the one and only undo bit of the SM_TTU unit."
             if remap_refused else
             "Bad-row repair is enabled; the newer (post-ECO) bad-row marking scheme spends the one and only undo bit of the SM_TTU unit; error correction cannot be enabled on this card."
             if ecc_refused else
             "Error-correction and bad-row repair are enabled; the newer (post-ECO) bad-row marking scheme spends the one and only undo bit of the SM_TTU unit."),
            "There is no known list of memory areas already faulty at the factory; earlier testing hasn't proven every area is healthy.",
            "Needs firmware and the card's own stored settings (InfoROM) that support it; how the card starts up and handles errors on its own isn't verified yet.",
            "The column writes were verified to take effect after a full power-off (cold) restart on the c2 trial (2026-11-15); actual error correction and containment still need functional testing.",
        ])
    if snapshot.registers.get("_offline_ecc_unknown") or snapshot.registers.get("_offline_native_unknown"):
        notes.append("Offline option readouts inferred from the array; fresh live capture is required to program.")
    return Feature(name, {}, "; ".join(summaries),
                   "Existing floorsweep/repair fields are preserved",
                   blocked="; ".join(problems), notes=notes,
                   column_records=pending, column_refused=refused)


def ecc_feature(snapshot):
    return column_feature(snapshot, "ecc", COLUMN_FIELDS)


def get_field(blocks, spec):
    return sum(((blocks.get((spec.chain, (spec.start + i) // 16), 0)
                 >> ((spec.start + i) % 16)) & 1) << i for i in range(spec.width))


def put_field(blocks, spec, value):
    require(0 <= value <= mask(spec.width), f"Out-of-range target for {spec.name}")
    for i in range(spec.width):
        key = spec.chain, (spec.start + i) // 16
        bit = 1 << ((spec.start + i) % 16)
        blocks[key] = (blocks.get(key, 0) & ~bit) | (((value >> i) & 1) * bit)


def physical_defect(rows, spec):
    result, shift = 0, 0
    for row, low, width in spec.defect_slices:
        # Union both copies: never discard a defect because one copy disagrees.
        result |= (((rows[row] | rows[row + 1]) >> low) & mask(width)) << shift
        shift += width
    require(shift == spec.width, f"Incomplete defect mapping for {spec.name}")
    return result


@dataclass
class Snapshot:
    bdf: str
    rows: list[int]
    registers: dict[str, int]
    boot_id: str = "offline"
    pci_device: int = 0x20C2
    captured_utc: str = ""
    rir_rows: list[int] | None = None
    card_id: str = ""

    @property
    def live_iff_start(self):
        boundary = self.registers["iff"] & 511
        last = (self.registers["iff"] >> 16) & 511
        require(FF_START < boundary <= 488 and boundary <= last < ROW_COUNT,
                "IFF bounds are missing, changed, or outside the supported GA100 layout")
        return boundary

    @property
    def live_iff_last(self):
        self.live_iff_start  # Validate both fields before exposing the bound.
        return (self.registers["iff"] >> 16) & 511

    @property
    def end(self):
        # A completed append is already in OTP before the next power cycle
        # updates IFF_RECORD. Recognize that pending prefix without reapplying.
        live = self.live_iff_start
        boundary = iff_boundary(self.rows)
        require(FF_START < boundary <= live,
                "IFF register does not match a physical IFF boundary")
        return boundary

    @property
    def iff_commands(self):
        return decode_iff(self.rows, self.end)

    @property
    def blocks(self):
        return decode(self.rows, self.end)

    @property
    def free_rows(self):
        # Append AFTER the final occupied row; holes before it cannot supersede it.
        occupied = [i for i in range(FF_START, self.end) if self.rows[i]]
        return list(range(max(occupied, default=FF_START - 1) + 1, self.end))

    def validate(self):
        require(self.pci_device in (CMP_DEVICE, A100_DEVICE),
                "Only GA100 CMP 170HX 8GB (10de:20c2) and A100 80GB (10de:20b5) are supported")
        require(len(self.rows) == ROW_COUNT, "A complete 512-row image is required")
        for value in self.rows:
            word(value)
        require(bool(self.rows[self.end] & 32), "IFF start does not point at a physical IFF record")
        require(any(c.row == self.live_iff_start for c in self.iff_commands),
                "Live IFF start falls inside a physical instruction operand")
        self.blocks
        if self.pci_device == A100_DEVICE:
            # Firmware can select either identity. An A-only conversion and a
            # native A100 need not retain a historical CMP identity stream.
            require(any(get_field(self.blocks, FIELDS[k]) == self.pci_device
                        for k in ("devida", "devidb")),
                    "A100 PCI identity does not match either decoded DEVID field")
        # FF-to-live agreement is checked before writing: a broad/bad glitch must
        # not turn a corrupt live option into an apparently promising unlock.
        differ = []
        for spec in READ_FIELDS:
            if spec.register:
                require(spec.name in self.registers, f"Missing option readout: {spec.name}")
                differ.append((spec.name, get_field(self.blocks, spec),
                               self.registers[spec.name]))
        differ.append(("gen4", get_field(self.blocks, FIELDS["gen4"]),
                       self.registers["pcie_magic_d"] >> 25 & 1))
        differ = [f"{name}: fuses {burned:#x}, in use {live:#x}"
                  for name, burned, live in differ if burned != live]
        require(not differ,
                "The settings the card is using do not match its fuses ("
                + "; ".join(differ[:4])
                + (f"; and {len(differ) - 4} more" if len(differ) > 4 else "")
                + "). This is normal after a hunt shot or a burn. Shut the "
                "computer down, switch the power supply off for a minute, "
                "start again and check the plan before you start a hunt")
        for spec in READ_FIELDS:
            if spec.defect_slices:
                raw = physical_defect(self.rows, spec)
                require(self.registers.get(spec.name + "_defective") == raw,
                        f"Physical/live defect mismatch for {spec.name}")
        require(self.registers["gen3"] in (0, 1), "Invalid Gen3 restriction readout")
        require(0 <= self.registers["nvlink_cp"] <= 7, "Invalid NVLink CP readout")
        for name in CP_REGISTERS:
            cp = self.registers.get(name + "_cp")
            require(type(cp) is int and 0 <= cp <= mask(FIELDS[name].width),
                    f"Missing or invalid {name} CP readout; take a fresh capture")
        require(0 <= self.registers["lane_disable"] <= 3 and
                0 <= self.registers["lane_defective"] <= 3, "Invalid PCIe lane mask")


@dataclass
class Feature:
    name: str
    targets: dict[str, int]
    summary: str
    defects: str
    blocked: str = ""
    notes: list[str] = field(default_factory=list)
    iff_targets: dict[int, int] = field(default_factory=dict)
    column_records: list[ColumnRecord] = field(default_factory=list)
    # task-172 (171 G2 / 173 HIT-2): per-field refusals that do NOT block
    # the whole bundle — entries (spec.name, reason). A field listed here
    # is un-burnable on this card while its sibling fields stay burnable.
    column_refused: list = field(default_factory=list)
    iff_patches: list[IffPatch] = field(default_factory=list)
    # task-220 (owner: "why are some listed as per-die value when its not
    # for example devid is not a per-die value is the same for all a100"):
    # True ONLY when this feature's burn target is COMPUTED FROM THIS CARD'S
    # OWN defect readouts (so it differs card-to-card). Fixed-constant targets
    # (devid 0x20B5 on every A100, ecc/opengl/vgx enable bits, ss_override
    # tuple, p2p retarget, sm_speed rate=0) stay False — the picker's
    # PER-DIE VALUES tag keys on this, never on the prose `defects` string
    # (which every feature carries a description for).
    per_die: bool = False


def p2p_feature(snapshot):
    """Reuse trap-13 ACTION; leave its error action disabled at reset zero."""
    commands = snapshot.iff_commands
    source = [c for c in commands if c.address == TRAP13_ACTION]
    existing = [c for c in commands if c.address == P2P_PLM]
    def in_live_window(cmd):
        return snapshot.live_iff_start <= cmd.row and cmd.row + len(cmd.words) - 1 <= snapshot.live_iff_last
    feature = Feature("p2p", {}, "Retarget trap-13 ACTION to NV_P2P_PRIV_LEVEL_MASK=0xffffffff",
                      "No floorsweep or column bits changed", notes=[
                          "Reuses two of the card's boot-instruction rows; no new slots used.",
                          "Added to your burn plan only if you tick it. It has not been proven on a real card yet, and it cannot be undone.",
                          "Drops the trap-13 'force error return' boot instruction and keeps its MATCH, MASK and MATCH_CFG setup writes intact.",
                          "Each record's header is written before its contents; anything interrupted or unrecognized is refused.",
                          "Boot replay and functional peer access require hardware validation."])
    if (not source and len(existing) == 1 and in_live_window(existing[0]) and
            existing[0].words == (P2P_HEADER, 0xFFFFFFFF)):
        feature.summary = "P2P privilege retarget already recorded (skipped)"
        return feature
    if (len(source) != 1 or existing or
            source[0].words != (TRAP13_HEADER, TRAP13_DATA) or
            not in_live_window(source[0])):
        feature.blocked = "P2P requires one exact factory trap-13 ACTION WRITE_DW (0x122634=8); unknown/partial retarget refused"
        return feature
    cmd = source[0]
    feature.iff_patches = [
        IffPatch(cmd.row, TRAP13_HEADER, P2P_HEADER, P2P_PLM, "header"),
        IffPatch(cmd.row + 1, TRAP13_DATA, 0xFFFFFFFF, P2P_PLM, "data"),
    ]
    return feature


def inventory(snapshot):
    snapshot.validate()
    blocks = snapshot.blocks
    defects = {s.name: physical_defect(snapshot.rows, s)
               for s in FIELDS.values() if s.defect_slices}
    # A PES defect's TPC coverage is not independently mapped here. Keep that
    # entire GPC off rather than guessing which of its eight TPCs is safe.
    bad_gpcs = defects["gpc"]
    for i in range(8):
        if (defects["pes"] >> (3 * i)) & 7:
            bad_gpcs |= 1 << i
    sms = {"gpc": bad_gpcs, "pes": defects["pes"]}
    for i in range(8):
        sms[f"tpc{i}"] = 255 if bad_gpcs >> i & 1 else defects[f"tpc{i}"]
        # Only release RECONFIG on eligible TPCs. Preserve its existing bits
        # on defective TPCs and in GPCs excluded by GPC/PES defect handling.
        sms[f"reconfig{i}"] = (get_field(blocks, FIELDS[f"reconfig{i}"]) &
                                  sms[f"tpc{i}"])
        if bad_gpcs >> i & 1:
            sms["pes"] |= 7 << (3 * i)

    def sm_count(values):
        return 2 * sum(8 - (values[f"tpc{i}"] | values[f"reconfig{i}"]).bit_count()
                       for i in range(8)
                       if not values["gpc"] >> i & 1)

    current = {k: get_field(blocks, FIELDS[k]) for k in sms}
    repair_masks = [snapshot.registers.get(f"tpc_extend{i}") for i in range(8)]
    require(all(type(v) is int and 0 <= v <= 255 for v in repair_masks),
            "Missing or invalid TPC DISABLE_EXTEND repair readouts; take a fresh capture")
    # These can represent InfoROM TPC repairs, not just factory defects. Do
    # not consume a potentially allocated repair reserve without its mapping.
    repair_reason = ("Active TPC DISABLE_EXTEND repair masks; SM changes require a repair-aware plan."
                     if any(repair_masks) else "")
    sm_defects = (f"GPCs: {bits(defects['gpc'])}; PES bits: {bits(defects['pes'])}; " +
                  "; ".join(f"GPC{i} TPCs: {bits(defects[f'tpc{i}'])}"
                            for i in range(8) if defects[f"tpc{i}"]) )
    # task-161: keep the released list as (gpc-index, tpc-bits) pairs so the
    # note can render in the 151-blessed plain dynamic form (152 HIT-1
    # restore) instead of the raw 'RECONFIG restrictions to clear: GPC3 TPCs:
    # 0; ...' planner string — notes render VERBATIM from the payload now.
    released = [(i, bits(current[f"reconfig{i}"] & ~sms[f"reconfig{i}"]))
                for i in range(8) if current[f"reconfig{i}"] & ~sms[f"reconfig{i}"]]
    sm_feature = Feature("sms", sms,
                         f"FF topology {sm_count(current)} -> {sm_count(sms)} SMs (includes RECONFIG)",
                         sm_defects, blocked=repair_reason, per_die=True, notes=[
                             # task-161: 'GPCs' -> 'core-groups' (OLD150 GPC
                             # rule); the recoverable bit list is unchanged.
                             f"Recoverable whole core-groups: {bits(current['gpc'] & ~bad_gpcs)}.",
                             # gui.py plain150() rc-branch wording, byte for
                             # byte; the mock face's empty list renders the
                             # 'none' variant (152's blind-spot case).
                             ("Extra fuse locks still to release: none." if not released else
                              "Extra fuse locks still to release: " +
                              "; ".join(f"core-group {i} keeps core-pair (TPC) {b} switched off"
                                        for i, b in released) +
                              " (2 cores per core-pair)."),
                             "Counts come from the card's built-in off-switches and reconfiguration fuses; through runtime overrides the card can already show more cores.",
                             "Core groups that contain factory-defective processing units stay switched off."])
    if snapshot.registers.get("_offline_repair_unknown"):
        sm_feature.notes.append("Legacy offline archive lacks repair readouts; preview assumes no "
                                "DISABLE_EXTEND repairs. A fresh live capture is required for programming.")

    # Close dependencies conservatively: a defective subpartition/IO/L2 keeps
    # its complete FBP disabled, and a bad FBP keeps its two subpartitions off.
    bad_fbp = defects["fbp"]
    sub_defects = defects["fbpa"] | defects["fbio"] | defects["rop"]
    for i in range(12):
        if (sub_defects >> (2 * i)) & 3:
            bad_fbp |= 1 << i
    bad_sub = sum(3 << (2 * i) for i in range(12) if bad_fbp >> i & 1)
    memory = {"fbp": bad_fbp, "fbpa": bad_sub, "fbio": bad_sub, "rop": bad_sub}
    old_fbp = get_field(blocks, FIELDS["fbp"])
    mem_feature = Feature("vram", memory,
                          f"{12 - old_fbp.bit_count()} -> {12 - bad_fbp.bit_count()} available FBPs",
                          f"FBP: {bits(defects['fbp'])}; FBPA: {bits(defects['fbpa'])}; "
                          f"FBIO: {bits(defects['fbio'])}; ROP/L2: {bits(defects['rop'])}",
                          per_die=True, notes=[f"Recoverable FBPs: {bits(old_fbp & ~bad_fbp)}.",
                                 "Only the partition switch changes; how many GB you can actually use depends on which memory (HBM) is fitted, the memory geometry, and passing the memory tests."])
    nv_target = defects["nvlink"] | snapshot.registers["nvlink_cp"]
    nv_feature = Feature("nvlink", {"nvlink": nv_target},
                         f"{3 - (get_field(blocks, FIELDS['nvlink']) | snapshot.registers['nvlink_cp']).bit_count()}"
                         f" -> {3 - nv_target.bit_count()} available groups",
                         f"groups: {bits(defects['nvlink'])}; CP-disabled groups: {bits(snapshot.registers['nvlink_cp'])}",
                         per_die=True, notes=["Working NVLink also requires board/bridge and firmware setup."])

    gen3 = snapshot.registers["gen3"]
    require(((blocks.get((2, 39), 0) >> GEN3_BIT) & 1) == gen3,
            "Confirmed Gen3 mapping contradicts the live readout")
    pcie_targets = {"gen3": 0, "gen4": 0, "boot_gen23": 0, "boot_gen3": 0}
    pcie_notes = ["The Gen3 switch sits at fuse-array position chain 2 / block 39, bit 9 (overall position 633) — a user has confirmed this works.",
                  # task-161: 152 HIT-2 restore — 151-blessed PLAIN150 wording.
                  "Removes speed limits; it does not repair the link lanes, add PCB capacitors, or renegotiate (train) the link."]
    pcie_feature = Feature("pcie", pcie_targets,
                           f"Gen3 restriction={gen3}, Gen4 restriction={get_field(blocks, FIELDS['gen4'])}, "
                           f"boot restrictions={get_field(blocks, FIELDS['boot_gen23'])}/{get_field(blocks, FIELDS['boot_gen3'])}",
                           f"lane-group defects: {bits(snapshot.registers['lane_defective'])} (left unchanged)",
                           notes=pcie_notes)
    devid_feature = Feature("devid", {"devida": A100_DEVICE, "devidb": A100_DEVICE},
                           f"DEVIDA={get_field(blocks, FIELDS['devida']):04x}, "
                           f"DEVIDB={get_field(blocks, FIELDS['devidb']):04x} -> both 20b5",
                           "Identity change; no defect masks are changed",
                           # task-161: 'FF identities' -> 'fuse identities'
                           # (OLD150 bare-FF rule); identity value and the
                           # DEVID_SEL condition kept exactly.
                           notes=["Sets both fuse identities to A100 PCIe 80GB (10de:20b5), regardless of DEVID_SEL.",
                                  "Does not flash VBIOS, change HBM geometry or establish firmware compatibility."])
    speed_feature = column_feature(snapshot, "sm_speed", (DP_COLUMN,))
    speed_feature.targets = {"speed_select": 0}
    packed = get_field(blocks, FIELDS["speed_select"])
    values = [snapshot.registers.get(k) for k in SPEED_REGISTERS]
    if not all(type(v) is int and 0 <= v <= 7 for v in values):
        speed_feature.blocked += "; Missing or invalid native speed readouts"
    elif len(set(values)) != 1:
        speed_feature.blocked += "; Unequal speed selectors require an independently mapped field order"
    elif packed != sum(values[0] << (3 * i) for i in range(8)):
        speed_feature.blocked += "; Native speed FF/live mismatch"
    # Native FF defaults load before IFF. A later ordinary option write can
    # defeat them even when the present live readouts still match the array.
    # SS0/SS1 override writes are a separate proposal (ss_override),
    # deliberately outside this check. (177 §G5 — the exclusion is now
    # load-bearing for coexistence: the two mechanisms are independent
    # and both may be selected.)
    rate_targets = {address: (0, 7) for address in SPEED_REGISTERS.values()}
    rate_state = iff_register_state(snapshot.iff_commands, rate_targets,
                                    dict.fromkeys(rate_targets, 0))
    conflicts = [name for name, address in SPEED_REGISTERS.items()
                 if not iff_register_matches(rate_state, address, 0, 7)]
    if conflicts:
        speed_feature.blocked += "; Existing IFF conflicts with native speed targets: " + ", ".join(conflicts)
    speed_feature.blocked = speed_feature.blocked.lstrip("; ")
    speed_feature.summary = f"24-bit native rate selectors {packed:#08x} -> 0; " + speed_feature.summary
    speed_feature.notes.extend([
        # task-161: 152 HIT-3/HIT-4 restores — 151-blessed PLAIN150 wording,
        # byte for byte (C2/O78, O79[15:8], rows 6/7 bit 27 all kept).
        "Clears the speed fields in C2/O78 and the lower half of O79, leaving O79[15:8] alone; the double-precision (FP64) restore uses rows 6/7 bit 27's undo bit.",
        "The console works the eight speed switches out from the card's stored readings; their exact order isn't certain.",
        "Boot-instruction records already burned (SS0/SS1) are left untouched and don't count toward proving the speed unlock finished."])
    extra_features = []
    for feature_name, key, count, unit, note in (
        ("mig", "sys_pipe", 8, "system pipes",
         "Unlocks the hardware paths; running multi-instance (MIG) partitions still needs driver/firmware that supports it."),
        ("nvdec", "nvdec", 5, "video decoders",
         "Unlocks the video decoders; video still needs the right firmware and PC-side video software."),
        ("nvjpg", "nvjpg", 1, "JPEG engines",
         "Releases the dedicated JPEG decoder; application/library support is still required."),
        ("ofa", "ofa", 1, "optical-flow engines",
         "Releases the optical-flow accelerator; application/driver support is still required."),
    ):
        cp = snapshot.registers[key + "_cp"]
        target = defects[key] | cp
        current_mask = get_field(blocks, FIELDS[key]) | target
        f = Feature(feature_name, {key: target},
                    f"{count - current_mask.bit_count()} -> {count - target.bit_count()} available {unit}",
                    f"physical defects: {bits(defects[key])}; CP-disabled: {bits(cp)}",
                    per_die=True, notes=[f"Recoverable: {bits(get_field(blocks, FIELDS[key]) & ~target)}.",
                           f"Location worked out from the card's stored readings (first chain, bits {FIELDS[key].start}"
                           + (f"-{FIELDS[key].start + FIELDS[key].width - 1}" if FIELDS[key].width > 1 else "")
                           + "): checks against saved data passed, but a real unlock has never been verified on hardware.", note])
        if snapshot.registers.get("_offline_cp_unknown", 0) & (1 << list(CP_REGISTERS).index(key)):
            f.notes.append("Legacy offline archive lacks this CP readout; preview assumes zero. "
                           "A fresh live capture is required for programming.")
        extra_features.append(f)
    specs = dict(FIELDS)
    specs["gen3"] = FuseField("gen3", 2, 39 * 16 + GEN3_BIT, 1, 0x820250)
    # task 182 (177 §4 devid prerequisite note, resolves 170 finding 1):
    # when the SS0/SS1 tuple is ABSENT and propable, the devid sheet
    # carries the flash prerequisite. The inventory is selection-free, so
    # the condition is the tuple's absence, not the selection — the note
    # stays true as advice either way ("before flashing").
    ss_feature = ss_override_feature(snapshot)
    if ss_feature.iff_targets and not ss_feature.blocked:
        devid_feature.notes.append(
            "An A100 VBIOS will not run compute unless the speed override "
            "is burned too (ALLSPARK:462-465) — turn on \"Compute override "
            "(permanent)\" before flashing.")
    return {f.name: f for f in (sm_feature, mem_feature, nv_feature, pcie_feature,
                                devid_feature, speed_feature, *extra_features,
                                ecc_feature(snapshot),
                                column_feature(snapshot, "opengl", (OPENGL_COLUMN,)),
                                column_feature(snapshot, "vgx", (VGX_COLUMN,)),
                                p2p_feature(snapshot), ss_feature)}, specs


@dataclass(frozen=True)
class Record:
    row: int
    chain: int
    block: int
    before: int
    after: int

    @property
    def word(self):
        return (self.after << 16) | (self.block << 6) | self.chain


@dataclass(frozen=True)
class IffRecord:
    row: int
    word: int
    address: int
    role: str


@dataclass(frozen=True)
class IffPatch:
    row: int
    before: int
    after: int
    address: int
    role: str

    @property
    def delta(self):
        return self.after & ~self.before


def validate_iff_patch(rec):
    require(type(rec) is IffPatch and rec.address == P2P_PLM and
            (rec.role, rec.before, rec.after) in (
                ("data", TRAP13_DATA, 0xFFFFFFFF), ("header", TRAP13_HEADER, P2P_HEADER)),
            "IFF rework is outside the P2P retarget allowlist")
    require(0 <= rec.row < ROW_COUNT and rec.delta and rec.before & ~rec.after == 0,
            "IFF retarget must be a strict OTP addition")


@dataclass(frozen=True)
class ColumnRecord:
    row: int
    bit: int
    before: int
    after: int
    name: str

    @property
    def delta(self):
        return 1 << self.bit


def validate_column_record(rec):
    require(type(rec) is ColumnRecord and
            COLUMN_ALLOWLIST.get((rec.row, rec.bit)) == rec.name,
            "Column target is outside the native column allowlist")
    word(rec.before)
    word(rec.after)
    require(not rec.before & rec.delta and rec.after == rec.before | rec.delta,
            "Column write must add exactly one previously clear allowlisted bit")


@dataclass
class Plan:
    bdf: str
    boot_id: str
    source_sha256: str
    features: list[str]
    targets: dict[str, int]
    records: list[Record]
    free_before: int
    gen3_bit: int | None
    iff_records: list[IffRecord] = field(default_factory=list)
    iff_start_after: int = 0
    column_records: list[ColumnRecord] = field(default_factory=list)
    iff_patches: list[IffPatch] = field(default_factory=list)

    @property
    def rows_consumed(self):
        return len(self.records) + len(self.iff_records)

    @property
    def has_writes(self):
        return bool(self.rows_consumed or self.column_records or self.iff_patches)


def make_plan(snapshot, selected):
    require(bool(selected) and set(selected) <= set(FEATURES), "Select at least one recognized feature")
    features, specs = inventory(snapshot)
    before = snapshot.blocks
    after = dict(before)
    targets = {}
    iff_targets = {}
    column_records = []
    column_refused = []
    iff_patches = []
    for name in FEATURES:
        if name not in selected:
            continue
        feature = features[name]
        require(not feature.blocked, feature.blocked)
        iff_targets.update(feature.iff_targets)
        column_records.extend(feature.column_records)
        column_refused.extend(getattr(feature, "column_refused", ()))
        iff_patches.extend(feature.iff_patches)
        for key, value in feature.targets.items():
            targets[key] = value
            put_field(after, specs[key], value)
    changes = [(key, value) for key, value in sorted(after.items(), key=lambda item: burn_rank(*item[0])) if value != before.get(key, 0)]
    free = snapshot.free_rows
    cost = len(changes) + 2 * len(iff_targets)
    require(cost <= len(free), f"Need {cost} pool rows but only {len(free)} append slots remain")
    records = [Record(row, key[0], key[1], before.get(key, 0), value)
               for row, (key, value) in zip(free, changes)]
    iff_start = snapshot.end - 2 * len(iff_targets)
    iff_records = []
    # Preserve feature/target order: ECC capability first, then poison-enable.
    for i, (address, value) in enumerate(iff_targets.items()):
        row = iff_start + 2 * i
        header = ((address >> 2) << 6) | 0x3D
        iff_records.extend((IffRecord(row, header, address, "WRITE_DW header"),
                            IffRecord(row + 1, value, address, "data")))
    # Independently replay the exact record words and check the entire chain
    # state, including every unselected/adjacent field.
    image = snapshot.rows.copy()
    rebased_columns = []
    for rec in column_records:
        validate_column_record(rec)
        require(snapshot.rows[rec.row] == rec.before, "Column baseline changed")
        rec = replace(rec, before=image[rec.row], after=image[rec.row] | rec.delta)
        rebased_columns.append(rec)
        image[rec.row] = rec.after
    column_records = rebased_columns
    if column_records:
        # task-172 (171 G2): the completion check still covers EVERY
        # burnable or already-at-target field — it can only ever demand
        # what the planner itself deemed physically possible. Fields the
        # planner refused (their undo/spend makes the target unreachable
        # by any ordinary write) are excluded here, mirroring the exact
        # refusals column_feature recorded; no guard is weakened.
        refused_names = {n for n, _ in column_refused}
        require(all(column_value(image, spec) == spec.target
                    for spec in column_specs(selected)
                    if spec.name not in refused_names),
                "Planned column image does not establish the selected native targets")
    original_iff = snapshot.rows.copy()
    for rec in iff_patches:
        validate_iff_patch(rec)
        require(snapshot.live_iff_start <= rec.row <= snapshot.live_iff_last and image[rec.row] == rec.before,
                "IFF retarget baseline/window differs from plan")
        image[rec.row] = original_iff[rec.row] = rec.after
    for rec in [*records, *iff_records]:
        require(image[rec.row] == 0, "Append target must be blank")
        require(rec.word != 0 or isinstance(rec, IffRecord) and rec.role == "data",
                "Only an IFF data operand may remain zero")
        image[rec.row] = rec.word
    require(iff_boundary(image) == iff_start, "Unexpected planned FF/IFF boundary")
    planned_iff = decode_iff(image, iff_start)
    require(planned_iff[len(iff_targets):] == decode_iff(original_iff, snapshot.end),
            "Plan changes the original IFF commands or operand order")
    require(image[snapshot.end:] == original_iff[snapshot.end:], "Plan changes unselected existing IFF rows")
    if "p2p" in selected:
        desired = {P2P_PLM: (0xFFFFFFFF, 0xFFFFFFFF)}
        state = iff_register_state(planned_iff, desired)
        require(iff_register_matches(state, P2P_PLM, 0xFFFFFFFF, 0xFFFFFFFF),
                "Planned IFF does not establish P2P privileges")
    for name in selected:
        if name in IFF_FEATURE_TARGETS:
            desired = IFF_FEATURE_TARGETS[name]
            state = iff_register_state(planned_iff, desired)
            require(all(iff_register_matches(state, a, value, relevant)
                        for a, (value, relevant) in desired.items()),
                    f"Planned IFF does not leave {name} at its requested targets")
    if "sm_speed" in selected:
        rates = {address: (0, 7) for address in SPEED_REGISTERS.values()}
        state = iff_register_state(planned_iff, rates, dict.fromkeys(rates, 0))
        require(all(iff_register_matches(state, address, 0, 7) for address in rates),
                "Planned IFF defeats native speed defaults")
    replay = decode(image, iff_start)
    require(all(replay.get(k, 0) == after.get(k, 0) for k in replay.keys() | after.keys()),
            "Record replay differs from the requested chain image")
    for spec in FIELDS.values():
        if spec.defect_slices and spec.name in targets:
            require((get_field(after, spec) & physical_defect(snapshot.rows, spec)) ==
                    physical_defect(snapshot.rows, spec), f"Plan would enable defective {spec.name}")
    for name in CP_REGISTERS:
        if name in targets:
            cp = snapshot.registers[name + "_cp"]
            require(targets[name] & cp == cp, f"Plan would enable CP-disabled {name}")
    effective_gen3 = None if "gen3" not in targets else specs["gen3"].start % 16
    plan = Plan(snapshot.bdf, snapshot.boot_id, digest_rows(snapshot.rows),
                [x for x in FEATURES if x in selected], targets, records, len(free), effective_gen3,
                iff_records, iff_start, column_records, iff_patches)
    # task-172: carry the per-field refusals so show_plan/report text can
    # state exactly which native switches did NOT burn. Deliberately an
    # attached attribute, not a dataclass field: asdict(plan) — the wire
    # payload — stays byte-identical for plans without refusals.
    plan.column_refused = column_refused
    return plan


def has_changes(snapshot, feature, specs):
    return bool(feature.iff_targets or feature.column_records or feature.iff_patches) or any(get_field(snapshot.blocks, specs[k]) != v
                                           for k, v in feature.targets.items())


def show_inventory(snapshot, features, specs, output=print):
    output(f"Card {snapshot.bdf} (10de:{snapshot.pci_device:04x})")
    if snapshot.card_id:
        output(f"Card state ID: {snapshot.card_id}")
    if snapshot.registers.get("_offline_sparse_readouts"):
        output("Sparse offline archive: omitted named readouts are assumed zero; not independently verified.")
    output(f"FF append slots: {len(snapshot.free_rows)}; IFF starts at row {snapshot.end}.")
    if snapshot.end != snapshot.live_iff_start:
        output(f"Physical IFF prefix is recorded; live IFF start is {snapshot.live_iff_start} "
               "(prefix replay not confirmed).")
    crc = snapshot.registers.get("crc")
    output(f"DSOV={snapshot.registers.get('dsov', 'unknown')}; CRC={hex(crc) if crc is not None else 'not captured'}")
    for i, name in enumerate(FEATURES, 1):
        feature = features[name]
        status = "BLOCKED" if feature.blocked else ("available" if has_changes(snapshot, feature, specs)
                    else ("already recorded in IFF" if name in IFF_FEATURE_TARGETS
                          else "already at native target" if name in COLUMN_FEATURES or name == "p2p"
                          else "already at defect-preserving target"))
        output(f"\n{i}. {FEATURE_NAMES[name]}: {status}; {feature.summary}")
        output(f"   Defective/restricted: {feature.defects}")
        if feature.blocked:
            output(f"   {feature.blocked}")
        for note in feature.notes:
            output(f"   {note}")
    output("\nSM counts are topology estimates, not workload validation.")


def select_features(snapshot, features, specs, reader=input):
    answer = reader("\nSelect numbers/names separated by spaces, 'all' available features (includes DEVID, native columns and P2P IFF retarget), or Enter to abort: ")
    tokens = answer.lower().replace(",", " ").split()
    if not tokens:
        return []
    allowed = {n for n, f in features.items() if not f.blocked and has_changes(snapshot, f, specs)}
    if tokens == ["all"]:
        return [x for x in FEATURES if x in allowed]
    aliases = {str(i): name for i, name in enumerate(FEATURES, 1)}
    aliases.update({"ss": "sm_speed", "speeds": "sm_speed", "vgpu": "vgx"})
    aliases.update({"jpeg": "nvjpg", "sys_pipe": "mig", "video": "nvdec", "optical_flow": "ofa"})
    aliases.update({"ecc_poison": "ecc"})
    selected = {aliases.get(t, t) for t in tokens}
    require(selected <= allowed, "Selection includes an unknown, blocked, or already completed feature")
    return [x for x in FEATURES if x in selected]


def show_plan(plan, output=print):
    output("\nSelected: " + ", ".join(FEATURE_NAMES[x] for x in plan.features))
    if "ecc" in plan.features:
        # task-172 (171 step 4 / 173 HIT-1): derive the claim from what the
        # plan ACTUALLY carries — never a blanket "ECC_EN=1" when the
        # planner refused that field on this card.
        burned = {r.name for r in plan.column_records}
        refused_map = dict(getattr(plan, "column_refused", ()) or ())
        parts = []
        for spec in COLUMN_FIELDS:
            short = spec.name.removeprefix("OPT_").removesuffix("_CONTROL")
            if spec.name in refused_map:
                parts.append(f"{short} refused — {refused_map[spec.name]}")
            elif spec.name in burned:
                parts.append(f"{short}={spec.target}")
            else:
                parts.append(f"{short} already at native target")
        line = "Native column targets: " + ", ".join(parts)
        if burned >= {s.name for s in COLUMN_FIELDS}:
            line += " (post-ECO poison)"
        output(line + ".")
        output("Irreversible physical additions; ECC undo remains untouched, poison undo is consumed. "
               "Legacy GLOBAL_POISON_DIS is untouched. Native boot operation still requires verification.")
    for rec in plan.column_records:
        output(f"  column row {rec.row}, bit {rec.bit}: {rec.name}; "
               f"{rec.before:08x} -> {rec.after:08x}; program delta {rec.delta:08x}")
    for rec in plan.records:
        output(f"  row {rec.row}: chain {rec.chain} block {rec.block}: "
               f"{rec.before:04x} -> {rec.after:04x}; OTP word {rec.word:08x}")
    for rec in plan.iff_records:
        blank = " (reserved blank operand; no burn)" if rec.role == "data" and rec.word == 0 else ""
        output(f"  row {rec.row}: IFF {rec.role}, target {rec.address:#010x}; OTP word {rec.word:08x}{blank}")
    for rec in plan.iff_patches:
        output(f"  IFF retarget row {rec.row} ({rec.role}), target {rec.address:#010x}: "
               f"{rec.before:08x} -> {rec.after:08x}; program delta {rec.delta:08x}")
    if plan.iff_patches:
        output(f"Existing IFF rows reworked: {len(plan.iff_patches)}; 0 append slots consumed.")
    if plan.iff_records:
        output(f"IFF boundary after replay: row {plan.iff_start_after}; existing IFF words are preserved.")
    output(f"Pool rows consumed: {plan.rows_consumed} (FF {len(plan.records)}, IFF {len(plan.iff_records)}); "
           f"remaining: {plan.free_before - plan.rows_consumed} "
           f"(before: {plan.free_before}).")
    if plan.column_records:
        output(f"Column bits to burn: {len(plan.column_records)} in {len({r.row for r in plan.column_records})} existing rows; "
               "0 FF/IFF slots consumed by these bits.")


def checked_read(bar, offset):
    value = bar.read32(offset)
    # All bit patterns ARE valid in raw fuse rows; only control/option reads use
    # this helper. PLMs legitimately read ffffffff.
    require(value >> 16 != 0xBADF and (value != 0xFFFFFFFF or offset in (CTRL_PLM, OPT_PLM, WDATA_PLM)),
            f"Inaccessible register {offset:#x}: {value:#010x}")
    return value


def write_checked(bar, offset, value, compare_mask=0xFFFFFFFF):
    bar.write32(offset, value)
    actual = checked_read(bar, offset)
    require((actual & compare_mask) == (value & compare_mask),
            f"Write did not latch at {offset:#x}: wrote {value:#010x}, "
            f"read {actual:#010x}, mask {compare_mask:#010x}")


def wait_idle(bar, timeout=0.5):
    deadline = time.monotonic() + timeout
    while True:
        value = checked_read(bar, CTRL)
        if ((value >> 16) & 31) == 4:
            return value
        require(time.monotonic() < deadline, f"Fuse controller timeout: {value:#010x}")
        time.sleep(0.0001)


def command(bar, cmd):
    wait_idle(bar)
    bar.write32(CTRL, cmd)
    checked_read(bar, CTRL)  # flush the posted BAR0 write before the sampling delay
    # IDLE can remain visible briefly before the command is sampled.
    time.sleep(0.001)
    wait_idle(bar)


@contextmanager
def physical_mode(bar):
    wait_idle(bar)
    require(checked_read(bar, DEBUG) == 0, "DEBUGCTRL must be zero (no RIR, margin or resense mode)")
    require(checked_read(bar, SWIFF) == 0 and checked_read(bar, 0x820028) == 0,
            "Fuse loader/software-IFF operation pending")
    enabled = checked_read(bar, EN)
    require(enabled in (0, 1), "Invalid EN_SW_OVERRIDE")
    saved_addr = checked_read(bar, ADDR)
    require(saved_addr < ROW_COUNT, "Noncanonical FUSEADDR")
    try:
        if enabled:
            write_checked(bar, EN, 0)
        yield
    finally:
        # Do not issue a second command if a command's outcome is uncertain.
        if ((checked_read(bar, CTRL) >> 16) & 31) == 4:
            write_checked(bar, ADDR, saved_addr)
            if enabled:
                write_checked(bar, EN, enabled)


def read_row(bar, row):
    require(0 <= row < ROW_COUNT, "Invalid physical row")
    require(checked_read(bar, EN) == 0, "Physical row read attempted with software override enabled")
    write_checked(bar, ADDR, row)
    command(bar, 1)
    return word(bar.read32(RDATA))


def read_rir(bar):
    """Read the separate eight-row GA100 RIR macro; never program it."""
    with physical_mode(bar):
        try:
            write_checked(bar, DEBUG, 2)  # RWL selects the RIR read macro.
            passes = [[read_row(bar, i) for i in range(8)] for _ in range(2)]
        finally:
            # RWL must be cleared even on a failed read, before any burn path.
            write_checked(bar, DEBUG, 0)
    require(passes[0] == passes[1], "RIR read passes disagree")
    return passes[0]


def check_column_rir(rows, fields=ALL_COLUMN_FIELDS):
    protected = {(s.row + copy) * 32 + bit for s in fields
                 for copy in (0, 1) for bit in (s.data_bit, s.undo_bit) if bit is not None}
    require(len(rows) == 8, "Incomplete GA100 RIR macro")
    for row in rows:
        for shift in (0, 16):
            rec = (word(row) >> shift) & 0xFFFF
            require(not (rec & 1 and rec >> 2 in protected),
                    "RIR targets a selected native data/control bit; column programming is unsupported")


def open_ctrl_mask(rd, wr):
    """Open the fuse controller's access mask (CTRL_PLM) where the card lets
    us, and return what it reads afterwards. The mask is a plain register, not
    a fuse: a power cycle resets it. Bit 4 is our own write permission; without
    it the card would drop the write. wr must be a single 32-bit store."""
    mask = rd(CTRL_PLM)
    if mask == 0xFFFFFFFF or mask >> 16 == 0xBADF or not mask & 0x10:
        return mask
    wr(CTRL_PLM, 0xFFFFFFFF)
    return rd(CTRL_PLM)


def require_read_access(bar):
    """Refuse a row read only when the fuse controller really is closed to us.

    One mask (CTRL_PLM) guards FUSECTRL, FUSEADDR and EN_SW_OVERRIDE. Open it
    if the card allows that. Some cards stay below 0xFFFFFFFF and still take
    commands, so what is left is settled by a test, never by the mask bits: put
    another row number in FUSEADDR, read it back, restore it. No command is
    issued.
    """
    checked_read(bar, CTRL_PLM)
    mask = open_ctrl_mask(bar.read32, bar.write32)
    if mask == 0xFFFFFFFF:
        return
    closed = (f"The card is not accepting fuse reads (access mask {mask:#010x}). "
              "Shut the computer down, switch the power supply off for a minute, "
              "then start again: a restart alone does not reset the card")
    try:
        wait_idle(bar)
        saved = checked_read(bar, ADDR)
    except Refusal as error:
        raise Refusal(f"{closed} ({error})") from error
    require(saved < ROW_COUNT, "Noncanonical FUSEADDR")
    bar.write32(ADDR, saved ^ 1)
    latched = checked_read(bar, ADDR) == saved ^ 1
    bar.write32(ADDR, saved)
    require(latched and checked_read(bar, ADDR) == saved, closed)


def capture(bar, journal=None, label="initial"):
    before, after, passes = {}, {}, []
    stage = "identity"
    if journal is not None:
        journal.event("capture_started", label=label, bdf=bar.bdf)
    try:
        bar.check_identity()
        stage = "controller_access"
        require_read_access(bar)
        boot_id = bar.boot_id()
        stage = "physical_mode"
        with physical_mode(bar):
            for name, address in REGISTERS.items():
                stage = f"before.{name}@{address:#x}"
                before[name] = checked_read(bar, address)
            if journal is not None:
                journal.event("capture_options", label=label, position="before", registers=before)
            for index in range(2):
                values = []
                passes.append(values)
                for row in range(ROW_COUNT):
                    stage = f"physical_pass_{index + 1}.row_{row}"
                    values.append(read_row(bar, row))
                if journal is not None:
                    journal.event("capture_rows", label=label, pass_number=index + 1,
                                  rows=values, rows_sha256=digest_rows(values))
            for name, address in REGISTERS.items():
                stage = f"after.{name}@{address:#x}"
                after[name] = checked_read(bar, address)
            stage = "restore_physical_mode"
        stage = "capture_consistency"
        require(before == after, "Options/controller changed during capture")
        if passes[0] != passes[1]:
            d = [(i, passes[0][i], passes[1][i])
                 for i in range(len(passes[0])) if passes[0][i] != passes[1][i]]
            detail = "; ".join(f"row {i}: {a:08X} vs {b:08X}"
                               for i, a, b in d[:8])
            require(False, f"Physical fuse read passes disagree — {len(d)} "
                    f"row(s) flip between the two read passes ({detail}"
                    f"{' ...' if len(d) > 8 else ''}) — the unlock frame is "
                    "unstable: re-hunt the goldilocks window (and reseat "
                    "power/riser if it persists) before burning")
        require(bar.boot_id() == boot_id, "Host boot changed during capture")
        result = Snapshot(bar.bdf, passes[0], before, boot_id, bar.pci_device,
                          datetime.now(timezone.utc).isoformat())
        stage = "snapshot_validation"
        result.validate()
        if journal is not None:
            journal.event("capture_complete", label=label, snapshot=asdict(result))
        return result
    except BaseException as error:
        if journal is not None:
            # Use only values already collected. Never perform extra hardware
            # reads or retry the failed command while reporting an error.
            journal.event("capture_failed", label=label, stage=stage,
                          error=str(error) or type(error).__name__, before=before, after=after,
                          partial_passes=passes,
                          option_differences={k: {"before": before.get(k), "after": after.get(k)}
                                              for k in before.keys() & after.keys()
                                              if before[k] != after[k]},
                          row_differences=[{"row": i, "first": a, "second": b}
                                           for i, (a, b) in enumerate(zip(*passes)) if a != b]
                          if len(passes) == 2 else [])
        raise


def enable_translated_pci_memory(device, cfg, journal=None):
    """Use Linux's enable reference when a 32-bit BAR maps above 4 GiB on the CPU.

    That allocation proves CPU and PCI bus addresses differ (e.g. CM5).
    Never copy the CPU address into PCI configuration in this case.
    Return whether the caller owns a reference it must release on close.
    """
    command_before = struct.unpack_from("<H", cfg, 4)[0]
    require(struct.unpack_from("<I", cfg, 16)[0] & 0xFFFFFFF0,
            "BAR0 has no PCI bus address; restore normal PCI allocation first")
    if command_before & 2:
        return False
    require(not (device / "driver").exists(),
            "PCI access needs restoration on a bound card; refusing to change its configuration")
    require(int((device / "enable").read_text()) == 0,
            "PCI memory decoding is off despite an existing Linux enable reference")
    if journal is not None:
        journal.event("pci_linux_enable_intent", command=command_before)
    (device / "enable").write_text("1\n")
    try:
        with (device / "config").open("rb") as stream:
            fresh = stream.read(64)
        require(len(fresh) == 64 and fresh[:4] == cfg[:4], "PCI identity changed during Linux enable")
        actual = struct.unpack_from("<H", fresh, 4)[0]
        if journal is not None:
            journal.event("pci_linux_enable_readback", command=actual)
        require(actual & 2, "Linux PCI enable did not turn on memory decoding")
        require(fresh[16:40] == cfg[16:40], "PCI BAR addresses changed during Linux enable")
    except BaseException:
        (device / "enable").write_text("0\n")
        raise
    print("Enabled normal PCI memory access through Linux (translated host addresses).")
    return True


def prepare_pci_memory(device, pci_device, journal=None):
    """Restore reset BARs from Linux allocations, then enable only COMMAND.MEM.

    Configuration changes require an unbound card. BAR writes additionally
    require decoding already off. No allocation, sizing probe, bus-master
    enable, driver operation, GPU-register write or reset is performed.
    """
    resources = [tuple(int(x, 16) for x in line.split()[:3])
                 for line in (device / "resource").read_text().splitlines()[:6]]
    require(len(resources) == 6, "Incomplete PCI resource table")
    start, end, flags = resources[0]
    require(start != 0 and end >= start and flags & 0x200 and end - start + 1 >= 0x826000,
            "BAR0 must have an allocated memory aperture large enough for GA100")

    def read_config(fd):
        cfg = os.pread(fd, 64, 0)
        require(len(cfg) == 64, "PCI configuration read is incomplete")
        vendor, actual_device, command = struct.unpack_from("<HHH", cfg)
        require(vendor == 0x10DE and actual_device == pci_device and
                pci_device in (CMP_DEVICE, A100_DEVICE) and cfg[14] & 0x7F == 0,
                "PCI configuration identity changed or header is unsupported while restoring memory decoding")
        return cfg, command

    def bar_plan(cfg):
        changes = []
        index = 0
        while index < 6:
            base, limit, resource_flags = resources[index]
            offset = 16 + 4 * index
            low = struct.unpack_from("<I", cfg, offset)[0]
            if resource_flags == 0:
                require(base == limit == low == 0,
                        f"BAR{index} has no Linux allocation; refusing to enable decoding")
                index += 1
                continue
            if resource_flags & 0x100:
                # An I/O port BAR (a card with the A100 ID has one). Only
                # memory decoding is ever enabled here, so it stays untouched.
                index += 1
                continue
            bar_type = (low >> 1) & 3
            require(resource_flags & 0x200 and not low & 1 and bar_type in (0, 2),
                    f"BAR{index} is not a supported memory BAR")
            require((resource_flags & 15) == (low & 15), f"BAR{index} type differs from Linux resource")
            require(0 < base <= limit < (1 << 64), f"BAR{index} is unallocated or out of range")
            is64 = bar_type == 2
            require(is64 or limit <= 0xFFFFFFFF, f"BAR{index} exceeds its 32-bit address range")
            desired = [(offset, (base & 0xFFFFFFF0) | (low & 15))]
            if is64:
                require(index < 5 and resources[index + 1] == (0, 0, 0),
                        f"BAR{index} has an invalid 64-bit resource pairing")
                desired.append((offset + 4, base >> 32))
            for address, wanted in desired:
                actual = struct.unpack_from("<I", cfg, address)[0]
                if actual != wanted:
                    changes.append({"bar": index, "offset": address,
                                    "before": actual, "after": wanted})
            index += 2 if is64 else 1
        return changes

    fd = os.open(device / "config", os.O_RDONLY)
    try:
        cfg, command_before = read_config(fd)
        bar0 = struct.unpack_from("<I", cfg, 16)[0]
        if start > 0xFFFFFFFF and bar0 & 7 == 0:
            return enable_translated_pci_memory(device, cfg, journal)
        changes = bar_plan(cfg)
    finally:
        os.close(fd)
    if journal is not None:
        journal.event("pci_access", command=command_before, resources=resources,
                      bar_changes=changes, driver_bound=(device / "driver").exists())
    if command_before & 2 and not changes:
        return
    require(not (device / "driver").exists(),
            "PCI access needs restoration on a bound card; refusing to change its configuration")
    require(not changes or not command_before & 2,
            "PCI BAR addresses differ while decoding is enabled; refusing live BAR relocation")
    fd = os.open(device / "config", os.O_RDWR)
    try:
        fresh, command_now = read_config(fd)
        require(fresh == cfg, "PCI configuration changed while preparing access restoration")
        require(not (device / "driver").exists(), "Driver bound while restoring PCI memory decoding")
        for change in changes:
            if journal is not None:
                journal.event("pci_bar_restore_intent", **change)
            require(os.pwrite(fd, struct.pack("<I", change["after"]), change["offset"]) == 4,
                    "PCI BAR restore write was incomplete")
            readback = os.pread(fd, 4, change["offset"])
            require(len(readback) == 4 and struct.unpack("<I", readback)[0] == change["after"],
                    f"PCI BAR{change['bar']} address did not latch; memory decoding stays off")
            if journal is not None:
                journal.event("pci_bar_restored", **change)
        fresh, actual_command = read_config(fd)
        require(not bar_plan(fresh) and actual_command == command_now,
                "PCI configuration changed during BAR restoration")
        wanted = command_now | 2
        if journal is not None:
            journal.event("pci_memory_enable_intent", before=command_now, after=wanted)
        # Exactly two bytes at COMMAND, never adjacent write-one-to-clear STATUS.
        require(os.pwrite(fd, struct.pack("<H", wanted), 4) == 2,
                "PCI memory-enable write was incomplete")
        _, actual = read_config(fd)
        if journal is not None:
            journal.event("pci_memory_enable_readback", expected=wanted, actual=actual)
        require(actual == wanted,
                f"PCI memory decoding did not latch: expected {wanted:#06x}, read {actual:#06x}")
        restored = sorted({c["bar"] for c in changes})
        if restored:
            print("Restored Linux-assigned PCI BAR addresses: " + ", ".join(map(str, restored)))
        print(f"Restored PCI memory decoding: COMMAND {command_now:#06x} -> {actual:#06x}")
    finally:
        os.close(fd)


class LinuxBar:
    def __init__(self, bdf, journal=None):
        require(bool(re.fullmatch(r"[0-9a-fA-F]{4}:[0-9a-fA-F]{2}:[01][0-9a-fA-F]\.[0-7]", bdf)),
                "Use a complete PCI BDF such as 0000:c2:00.0")
        self.bdf = bdf.lower()
        self.device = Path("/sys/bus/pci/devices") / self.bdf
        self.pci_device = int((self.device / "device").read_text(), 16)
        self.lock_fd = self.fd = None
        self.mm = None
        self.enabled_here = False
        try:
            self.lock_fd = os.open(f"/tmp/ga100-ff-{self.bdf}.lock",
                                   os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
            # task 226 F3: the flock is deliberately LOCK_NB (a burn must
            # never queue behind a stale holder), but a bare
            # BlockingIOError [Errno 11] escaping through the API's generic
            # handler rendered raw errno in the plan face. Translate it at
            # the source into the planner's own Refusal vocabulary — every
            # caller already renders Refusals as human-readable reasons.
            try:
                fcntl.flock(self.lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise Refusal(
                    "the card is locked by another fuse operation "
                    "(a dump, hunt or burn holds it right now) — wait for "
                    "it to finish, then try again")
            self.check_identity()
            self.enabled_here = bool(prepare_pci_memory(self.device, self.pci_device, journal))
            check_open()
            self.fd = os.open(self.device / "resource0", os.O_RDWR | os.O_SYNC)
            self.mm = mmap.mmap(self.fd, 0x826000, mmap.MAP_SHARED, mmap.PROT_READ | mmap.PROT_WRITE)
            require((checked_read(self, 0) >> 20) & 0x1FF == 0x170, "PMC_BOOT_0 is not GA100")
        except BaseException:
            self.close()
            raise

    def check_identity(self):
        require(int((self.device / "vendor").read_text(), 16) == 0x10DE and
                int((self.device / "device").read_text(), 16) == self.pci_device and
                self.pci_device in (CMP_DEVICE, A100_DEVICE),
                "Device identity changed or is not a GA100 CMP 170HX 8GB / A100 80GB")

    def boot_id(self):
        return Path("/proc/sys/kernel/random/boot_id").read_text().strip()

    def require_unbound(self):
        require(not (self.device / "driver").exists(),
                "Programming requires the selected card unbound from its driver before starting; "
                "this tool does not unbind/reset a card")

    def read32(self, offset):
        return struct.unpack_from("<I", self.mm, offset)[0]

    def write32(self, offset, value):
        # One aligned store. struct.pack_into writes a zero first, and a zero
        # in a privilege mask closes it until the next power cycle.
        require(offset % 4 == 0, "Unaligned register write")
        with memoryview(self.mm) as raw, raw.cast("I") as regs:
            regs[offset // 4] = word(value)

    def close(self):
        try:
            if self.mm is not None:
                self.mm.close()
                self.mm = None
        finally:
            try:
                if self.enabled_here:
                    (self.device / "enable").write_text("0\n")
                    self.enabled_here = False
            finally:
                for attr in ("fd", "lock_fd"):
                    fd = getattr(self, attr)
                    if fd is not None:
                        os.close(fd)
                        setattr(self, attr, None)


class Journal:
    def __init__(self, path):
        self.path = Path(path)
        fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        try:
            # A sudo-created diagnostic must remain readable by the invoking
            # user, without making the device/array dump world-readable.
            sudo_uid = os.environ.get("SUDO_UID", "")
            if os.geteuid() == 0 and sudo_uid.isdecimal() and int(sudo_uid) > 0:
                os.fchown(fd, int(sudo_uid), -1)
            self.file = os.fdopen(fd, "w")
        except BaseException:
            os.close(fd)
            raise

    def event(self, kind, **data):
        self.file.write(json.dumps({"event": kind, "utc": datetime.now(timezone.utc).isoformat(), **data}) + "\n")
        self.file.flush()
        os.fsync(self.file.fileno())

    def close(self):
        self.file.close()


def check_window(bar):
    require(checked_read(bar, DSOV) == 0, "DSOV is set; a successful glitch is required")
    require(checked_read(bar, CRC) == 0x55, "Fuse CRC must be 0x55")
    require(checked_read(bar, 0x120060) == 0, "PRI ring is held in reset")
    require(checked_read(bar, CTRL_PLM) == 0xFFFFFFFF and checked_read(bar, OPT_PLM) == 0xFFFFFFFF,
            "FUSECTRL and FUSEOPT privilege masks must already be open")
    require(checked_read(bar, DEBUG) == 0 and checked_read(bar, SWIFF) == 0,
            "Noncanonical fuse debug/software-IFF state")
    wait_idle(bar)


def arm(bar):
    check_window(bar)
    if checked_read(bar, PROGRAM_EN) != 1:
        command(bar, 3)  # SENSE_CTRL, only after PROCEED.
        check_window(bar)  # DSOV must remain zero.
    require(checked_read(bar, PROGRAM_EN) == 1 and checked_read(bar, PROGRAM_DIS) == 0,
            "Fuse programming is not enabled")
    write_checked(bar, EN, 1)
    write_checked(bar, SBFE, 0)
    write_checked(bar, WDATA_SECURE, 0)
    require(checked_read(bar, WDATA_PLM) == 0xFFFFFFFF, "FUSEWDATA privilege mask did not open")


def gpio(bar, saved, high):
    # GPIO19 FUSE_EN, normal mux, output direction. Preserve other fields.
    value = ((saved & ~0x30FF) | 0x2000 | (0x1000 if high else 0))
    write_checked(bar, GPIO19, value, 0x30FF)
    bar.write32(GPIO_TRIGGER, 1)
    deadline = time.monotonic() + 0.5
    while checked_read(bar, GPIO_TRIGGER) & 1:
        require(time.monotonic() < deadline, "GPIO update timed out")
        time.sleep(0.0001)


def program(bar, snapshot, plan, journal):
    """Called exclusively after exact interactive confirmation. No retries."""
    require(not ECC_IFF_RETIRED_REASON or
            not any(r.address in ECC_IFF_TARGETS for r in plan.iff_records),
            ECC_IFF_RETIRED_REASON)
    require(plan.has_writes, "Nothing to program")
    for rec in plan.column_records:
        validate_column_record(rec)
    for rec in plan.iff_patches:
        validate_iff_patch(rec)
    require(not snapshot.registers.get("_offline_repair_unknown"),
            "Offline-inferred repair state cannot authorize programming")
    require(not snapshot.registers.get("_offline_sparse_readouts"),
            "Sparse offline readouts cannot authorize programming")
    require(not snapshot.registers.get("_offline_cp_unknown"),
            "Offline-inferred CP state cannot authorize programming")
    require(not snapshot.registers.get("_offline_ecc_unknown"),
            "Offline-inferred ECC readouts cannot authorize programming")
    require(not snapshot.registers.get("_offline_native_unknown"),
            "Offline-inferred native readouts cannot authorize programming")
    bar.require_unbound()
    bar.check_identity()
    require(bar.boot_id() == plan.boot_id, "Host boot changed after planning")
    fresh = capture(bar, journal=journal, label="pre_program")
    require(fresh.rows == snapshot.rows and fresh.registers == snapshot.registers,
            "Card changed after preview; abort and make a new plan")
    rebuilt = make_plan(fresh, plan.features)
    require(asdict(rebuilt) == asdict(plan), "Plan no longer matches the live card")
    check_window(bar)
    rir = None
    if plan.column_records:
        # Do this only before arming. The c2 2026-11-16 trial read RIR here
        # successfully, then lost DEBUGCTRL write access on the first repeated
        # read after arm(). No OTP command had been issued. Do not depend on
        # RWL remaining writable after SENSE_CTRL/security setup.
        rir = read_rir(bar)
        check_column_rir(rir, column_specs(plan.features))
    saved_gpio = checked_read(bar, GPIO19)
    # Never take over an already asserted programming signal or another mux.
    require(saved_gpio & 0xFF == 0 and not saved_gpio & (0x1000 | 0x8000 | 0x40000),
            "GPIO19 must use the normal mux, non-inverted push-pull output, and a low output latch")
    saved_en = checked_read(bar, EN)
    saved_addr = checked_read(bar, ADDR)
    gpio_touched = False
    expected = snapshot.rows.copy()
    journal.event("authorized", snapshot=asdict(snapshot), plan=asdict(plan),
                  rir_rows=rir,
                  rir_scope="Two pre-arm reads only; no post-arm RWL writes or RIR programming",
                  timing={hex(a): checked_read(bar, a) for a in (0x820018, 0x82001C)})
    try:
        arm(bar)
        for rec in [*plan.column_records, *plan.records, *plan.iff_records, *plan.iff_patches]:
            if isinstance(rec, ColumnRecord):
                validate_column_record(rec)
                require(expected[rec.row] == rec.before, "Column baseline differs from plan")
                phases = (("column", rec.delta, rec.after),)
            elif isinstance(rec, IffPatch):
                validate_iff_patch(rec)
                require(snapshot.live_iff_start <= rec.row <= snapshot.live_iff_last and expected[rec.row] == rec.before,
                        "IFF retarget baseline/window differs from plan")
                phases = (("iff_retarget", rec.delta, rec.after),)
            else:
                require(FF_START <= rec.row < snapshot.end and expected[rec.row] == 0,
                        "Refusing a nonblank target or a row outside the free record pool")
            # Chain zero is a null record in the selected Ampere FF decoder.
            # Stage payload/address while inert; activate only after exact
            # readback. Chains 1 and 2 each require ONE activation bit. A partial
            # payload must never be a live replacement that loses defect bits.
            if isinstance(rec, Record):
                require(rec.chain in (1, 2), "Only single-bit-activation chains 1 and 2 are supported")
                staged = rec.word & ~31
                require(staged != 0, "Cannot stage an empty null record")
                phases = (("stage", staged, staged), ("activate", rec.chain, rec.word))
            elif isinstance(rec, IffRecord):
                # IFF is not a chain record. Program each complete word in
                # ascending order, header then operand, as in the MODS path.
                # Do not try the FF chain-zero/single-bit activation sequence.
                phases = (("iff", rec.word, rec.word),)
            for phase, delta, wanted in phases:
                bar.require_unbound()
                bar.check_identity()
                require(bar.boot_id() == plan.boot_id, "Host boot changed")
                with physical_mode(bar):
                    require([read_row(bar, i) for i in range(ROW_COUNT)] == expected,
                            "Fuse image changed or target is no longer blank")
                if isinstance(rec, IffRecord) and delta == 0:
                    # A WRITE_DW zero operand consumes an IFF row, but its
                    # correct OTP representation is the existing blank word.
                    # Verify it with the complete image; never CMD_WRITE zero.
                    require(rec.role == "data" and wanted == 0, "Invalid zero IFF word")
                    actual = 0
                    journal.event("verified", row=rec.row, phase="iff_blank_operand", word=0,
                                  no_program_command=True)
                    continue
                arm(bar)
                require(checked_read(bar, DEBUG) == 0,
                        "DEBUGCTRL must be zero before every programming command")
                require((expected[rec.row] | delta) == wanted,
                        "Programming delta does not match the expected row")
                journal.event("program_intent", row=rec.row, phase=phase, delta=delta, expected=wanted)
                # Flush all disk I/O before raising FUSE_EN. From here a crash
                # is ambiguous even if GPIO/WDATA setup did not complete.
                journal.event("command_may_be_issued", row=rec.row, phase=phase)
                gpio_touched = True
                try:
                    gpio(bar, saved_gpio, True)
                    write_checked(bar, ADDR, rec.row)
                    bar.write32(WDATA, delta)
                    command(bar, 2)
                finally:
                    gpio(bar, saved_gpio, False)
                with physical_mode(bar):
                    actual = read_row(bar, rec.row)
                    require(actual == wanted,
                            f"Row {rec.row} misprogrammed during {phase}: expected {wanted:08x}, got {actual:08x}; STOP")
                expected[rec.row] = wanted
                journal.event("verified", row=rec.row, phase=phase, word=actual)
            kind = ("column " if isinstance(rec, ColumnRecord) else
                    "IFF retarget " if isinstance(rec, IffPatch) else
                    "IFF " if isinstance(rec, IffRecord) else "")
            print(f"Verified {kind}row {rec.row}: {actual:08x}")
        with physical_mode(bar):
            final = [[read_row(bar, i) for i in range(ROW_COUNT)] for _ in range(2)]
        require(final[0] == final[1] == expected, "Final full-array verification failed")
        journal.event("complete", rows_sha256=digest_rows(expected), rows=expected)
    except BaseException as error:
        journal.event("stopped", error=str(error) or type(error).__name__,
                      instruction="No retry. Diagnose the journal and physical image; mismatched column copies are blocked.")
        raise
    finally:
        if gpio_touched:
            # Keep FUSE_EN low even when a program command times out.
            gpio(bar, saved_gpio, False)
            write_checked(bar, GPIO19, saved_gpio, 0x30FF)
            bar.write32(GPIO_TRIGGER, 1)
        if ((checked_read(bar, CTRL) >> 16) & 31) == 4:
            write_checked(bar, ADDR, saved_addr)
            write_checked(bar, EN, saved_en)
    print("OTP readback verified. Power-cycle later to load column fuses and replay FF/IFF records; functional validation is still required.")


def load_binary_dump(path, archive_bdf=None, archive_id=None):
    """Private interpretation of the standalone collector's raw binary data."""
    import ga100_dump as dump

    try:
        metadata, cards, _ = dump.load_dump(path)
        require(not (archive_bdf and archive_id), "Choose a card by fingerprint or BDF, not both")
        if archive_id is not None:
            cards = [dump.select_card(cards, archive_id)]
        if archive_bdf is not None:
            cards = [c for c in cards if c[b"BDF "].decode("ascii") == archive_bdf.lower()]
        require(len(cards) == 1, "Choose exactly one dumped GPU using --archive-id or --archive-bdf")
        card = cards[0]
        require(card[b"STAT"] == b"OK", "Selected card capture failed: " +
                card.get(b"ERR ", b"unknown error").decode("utf-8"))
        rows, second = (dump.unpack_words(card[tag]) for tag in (b"ROW0", b"ROW1"))
        require(len(rows) == ROW_COUNT and rows == second, "Incomplete/inconsistent physical fuse passes")
        before, after = (dump.register_values(card[tag]) for tag in (b"REGB", b"REGA"))
        registers = {}
        for name, address in REGISTERS.items():
            require(address in before and address in after, f"Dump lacks required readout: {name}")
            require(before[address] == after[address], f"Dump readout changed during capture: {name}")
            registers[name] = before[address]
        device, = struct.unpack("<I", card[b"DEVI"])
        config = card[b"PCIC"]
        require(len(config) >= 64 and struct.unpack_from("<HH", config) == (0x10DE, device),
                "Dump PCI configuration/identity disagree")
        result = Snapshot(card[b"BDF "].decode("ascii"), rows, registers,
                          metadata[b"BOOT"].decode("ascii"), device,
                          card[b"TIME"].decode("ascii"), card_id=dump.card_id(card).hex())
        result.validate()
        # RIR is captured and checked by the executor, not by the collector or
        # private offline planner. Legacy dump RIR bytes are not trusted here.
        return result
    except (dump.CaptureError, struct.error, UnicodeError) as error:
        raise Refusal(str(error)) from error


def load_offline(path, archive_bdf=None, archive_id=None):
    with Path(path).open("rb") as source:
        if source.read(8) == b"GA100DMP":
            return load_binary_dump(path, archive_bdf, archive_id)
    require(archive_id is None, "--archive-id requires a binary collector dump")
    data = json.loads(Path(path).read_text())
    if "gpus" in data:
        gpus = data["gpus"]
        if archive_bdf is not None:
            gpus = [g for g in gpus if g["bdf"].lower() == archive_bdf.lower()]
        require(len(gpus) == 1, "Choose exactly one archived GPU using --archive-bdf")
        gpu = gpus[0]
        raw_device = gpu["device_id"]
        device = int(raw_device, 0) if isinstance(raw_device, str) else raw_device
        require(device in (CMP_DEVICE, A100_DEVICE),
                "Only GA100 CMP 170HX 8GB (10de:20c2) and A100 80GB (10de:20b5) are supported")
        validation = gpu.get("validation", {})
        require(validation.get("mismatch", 0) == 0 and not validation.get("failures"),
                "Archive collector reports raw/live validation failures; refusing this capture")
        aperture = gpu["apertures"]["820000-826000"]
        require(len(aperture) == 0x6000 // 4, "Archive fuse aperture is incomplete")
        registers = {k: aperture[(a - 0x820000) // 4] for k, a in REGISTERS.items()
                     if 0x820000 <= a < 0x826000}
        # The PRI-ring register is outside the archive's fuse aperture. Do not
        # invent a live value; offline input can never be used by the writer.
        result = Snapshot(gpu["bdf"], gpu["fuse_rows"], registers, pci_device=device)
    elif data.get("tool") == "fuse_read_v6 (read-only, GA100)":
        require(not data["array"]["failed_rows"], "Archive has failed physical fuse reads")
        rows = data["array"]["words"]
        entries = data["registers"]["nonzero"]
        require(len(entries) == data["registers"]["nonzero_count"],
                "Sparse register list is incomplete")
        by_address = {}
        for entry in entries:
            address, value = entry["offset"], word(entry["value"])
            require(address not in by_address, "Duplicate sparse register address")
            by_address[address] = value
        # v6 emits only nonzero named readouts. Missing values are an explicit
        # offline zero assumption, never evidence suitable for programming.
        registers = {k: by_address.get(a, 0) for k, a in REGISTERS.items()
                     if 0x820000 <= a < 0x826000}
        require(registers["iff"] == data["gates"]["IFF_RECORD"]["value"],
                "Sparse IFF readouts disagree")
        registers["_offline_sparse_readouts"] = 1
        result = Snapshot(data["bdf"], rows, registers, pci_device=data["devid"],
                          captured_utc=data.get("ts", ""))
    elif "passes" in data:
        passes = data["passes"]
        require(len(passes) == 2 and passes[0] == passes[1], "Archive requires two identical read passes")
        rows = passes[0]
        require(len(rows) == ROW_COUNT, "Archive is incomplete")
        for v in rows:
            word(v)
        require(digest_rows(rows) == data.get("rows_sha256"), "Archive row checksum mismatch")
        raw = data["snapshots"]["before"]
        registers = {k: int(v, 0) if isinstance(v, str) else v for k, v in raw.items()}
        # Legacy archives lack many named readouts. Derive them from the raw
        # image ONLY for offline preview; this format can never authorize burns.
        registers["iff"] = registers.get("iff", 0)
        blocks = decode(rows, registers["iff"] & 511)
        for spec in READ_FIELDS:
            if spec.register:
                registers.setdefault(spec.name, get_field(blocks, spec))
            if spec.defect_slices:
                registers.setdefault(spec.name + "_defective", physical_defect(rows, spec))
        registers.setdefault("nvlink_cp", 0)
        registers.setdefault("pcie_magic_d", get_field(blocks, FIELDS["gen4"]) << 25)
        registers.setdefault("gen3", registers.get("gen3_disable", 1))
        registers.setdefault("lane_disable", 0)
        registers.setdefault("lane_defective", ((rows[30] | rows[31]) >> 20) & 3)
        result = Snapshot(data["bdf"], rows, registers, data.get("boot_id", "offline"),
                          captured_utc=data.get("captured_utc", ""))
    else:
        result = Snapshot(**data)
    require(len(result.rows) == ROW_COUNT, "A complete 512-row image is required")
    for value in result.rows:
        word(value)
    # Older offline archives did not capture these registers. Keep their
    # previews usable, explicitly mark that assumption, and forbid using it
    # as a programming snapshot. Live capture always reads all eight masks.
    if any(f"tpc_extend{i}" not in result.registers for i in range(8)):
        result.registers["_offline_repair_unknown"] = 1
        for i in range(8):
            result.registers.setdefault(f"tpc_extend{i}", 0)
    missing_cp = [name for name in CP_REGISTERS if name + "_cp" not in result.registers]
    if missing_cp:
        result.registers["_offline_cp_unknown"] = sum(1 << list(CP_REGISTERS).index(n) for n in missing_cp)
        for name in missing_cp:
            result.registers[name + "_cp"] = 0
    missing_ecc = [k for k in ("ecc_enable", "sm_ttu", "subrevision", "row_remapper") if k not in result.registers]
    if missing_ecc:
        result.registers["_offline_ecc_unknown"] = 1
        ecc_row, ttu_row = result.rows[6] | result.rows[7], result.rows[2] | result.rows[3]
        inferred = {"ecc_enable": ((ecc_row >> 28) & 1) & ~((ecc_row >> 29) & 1),
                    "sm_ttu": ((ttu_row >> 20) & 1) & ~((ttu_row >> 21) & 1),
                    "row_remapper": ((result.rows[48] | result.rows[49]) >> 5) & 1,
                    "subrevision": physical_subrevision(result.rows)}
        for name in missing_ecc:
            result.registers[name] = inferred[name]
    missing_native = [k for k in (*SPEED_REGISTERS, "speed_dp", "opengl_enable", "vgx_enable")
                      if k not in result.registers]
    if missing_native:
        result.registers["_offline_native_unknown"] = 1
        packed = get_field(result.blocks, FIELDS["speed_select"])
        inferred = {k: (packed >> (3 * i)) & 7 for i, k in enumerate(SPEED_REGISTERS)}
        inferred.update({s.register_key: column_value(result.rows, s)
                         for s in (DP_COLUMN, OPENGL_COLUMN, VGX_COLUMN)})
        for name in missing_native:
            result.registers[name] = inferred[name]
    result.validate()
    return result


def interactive(snapshot, offline=False, reader=input, execute=None,
                preflight=None, journal=None):
    features, specs = inventory(snapshot)
    if journal is not None:
        journal.event("inventory", features={name: asdict(f) for name, f in features.items()})
    show_inventory(snapshot, features, specs)
    selected = select_features(snapshot, features, specs, reader)
    if not selected:
        if journal is not None:
            journal.event("aborted", reason="No features selected")
        print("Aborted; no programming performed.")
        return
    plan = make_plan(snapshot, selected)
    if journal is not None:
        journal.event("preview", plan=asdict(plan))
    show_plan(plan)
    if not plan.has_writes:
        print("Nothing to program.")
        return
    if offline:
        print("OFFLINE PREVIEW: archived readouts may be reconstructed; no hardware opened or programming permitted.")
        return
    if preflight is not None:
        preflight()
    print("\nThis permanently programs the listed OTP bits/records. A partial write is permanent; there are no automatic retries.")
    answer = reader("Type exactly PROCEED to program this plan; anything else aborts: ")
    if answer != "PROCEED":
        if journal is not None:
            journal.event("aborted", reason="Exact PROCEED confirmation not supplied")
        print("Aborted; no programming performed.")
        return
    require(execute is not None, "No live writer attached")
    execute(plan)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--bdf", help="explicit selected card, e.g. 0000:c2:00.0")
    source.add_argument("--offline", type=Path, help="preview an archive; never opens hardware or writes OTP")
    selector = parser.add_mutually_exclusive_group()
    selector.add_argument("--archive-bdf", help="select one GPU from a multi-GPU archive or binary dump (offline only)")
    selector.add_argument("--archive-id", help="select a binary-dump GPU by its PCI-independent state fingerprint")
    parser.add_argument("--journal", type=Path, help="new, exclusive JSONL path; live logging starts before opening BAR0")
    args = parser.parse_args(argv)
    if args.archive_bdf and not args.offline:
        parser.error("--archive-bdf requires --offline")
    if args.archive_id and not args.offline:
        parser.error("--archive-id requires --offline")
    bar = None
    journal = None
    stage = "journal_creation"

    def log_stop(error):
        if journal is not None:
            try:
                journal.event("session_stopped", stage=stage,
                              error=str(error) or type(error).__name__)
            except OSError as logging_error:
                print(f"Could not append failure to journal: {logging_error}", file=sys.stderr)

    try:
        if args.offline:
            interactive(load_offline(args.offline, args.archive_bdf, args.archive_id), offline=True)
        else:
            label = args.bdf.lower() if re.fullmatch(r"[0-9a-fA-F:.]+", args.bdf) else "invalid-bdf"
            path = args.journal or Path(f"ga100-ff-{label}-{uuid.uuid4().hex[:12]}.jsonl")
            journal = Journal(path)
            print(f"Journal: {path.resolve()}", flush=True)
            journal.event("session_started", bdf=args.bdf,
                          writer_path=str(Path(__file__).resolve()),
                          writer_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
            stage = "bar_open"
            bar = LinuxBar(args.bdf, journal=journal)
            stage = "initial_capture"
            snapshot = capture(bar, journal=journal)

            def execute(plan):
                nonlocal stage
                stage = "program"
                program(bar, snapshot, plan, journal)

            def preflight():
                nonlocal stage
                stage = "preflight"
                bar.require_unbound()
                check_window(bar)

            stage = "interactive"
            interactive(snapshot, execute=execute,
                        preflight=preflight, journal=journal)
            journal.event("session_finished")
        return 0
    except (EOFError, KeyboardInterrupt) as error:
        log_stop(error)
        print("\nAborted. If programming had started, inspect the journal and physical rows before further action.", file=sys.stderr)
        return 130
    except (Refusal, OSError, ValueError, KeyError, TypeError) as error:
        log_stop(error)
        print(f"Stopped: {error}", file=sys.stderr)
        return 1
    except BaseException as error:
        log_stop(error)
        raise
    finally:
        try:
            if bar is not None:
                bar.close()
        finally:
            if journal is not None:
                journal.close()


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
    sys.exit(main())
